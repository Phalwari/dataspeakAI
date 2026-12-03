"""
Universal Async Chat Streaming Service for DataSpeakAI.
Provides true token-level HTTP Server-Sent Events (SSE) streaming directly from
the unified async LLMGateway for both Dashboard Chat and the Standalone Chatbot Widget.

Features:
- Sub-500ms Time-To-First-Token (TTFT) streaming without artificial delays.
- Native client disconnection detection (request.is_disconnected()) to immediately abort upstream LLM calls.
- Automated stream slot lifecycle management (widget_limiter.release_stream).
- Protection against quota leakage on cancelled streams (QueryLog committed only on full answers).
- Sanitized in-flight error recovery preventing credential or stack trace leakage.
- 100% backward compatibility with existing widget and frontend SSE parsers.
"""
import asyncio
import inspect
import json
import logging
from typing import AsyncGenerator, Optional, List, Dict, Any, Callable
from starlette.requests import Request
from services.widget_rate_limiter import widget_limiter

logger = logging.getLogger("dataspeak.chat_stream")


async def stream_chat_response(
    request: Request,
    conversation_id: int,
    user_query: str,
    prompt: str,
    tenant_id: int,
    user_id: Optional[int] = None,
    gateway: Any = None,
    public_key: Optional[str] = None,
    citations: Optional[List[Any]] = None,
    sql_data: Optional[Any] = None,
    query_type: str = "rag",
    on_complete: Optional[Callable[[str], Any]] = None,
    message_id: Optional[int] = None,
    static_fallback: Optional[str] = None,
    stream_lease_id: Optional[str] = None,
    on_abort: Optional[Callable[[str], Any]] = None,
    provider: str = "auto",
    model: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Yields real-time Server-Sent Events (SSE) lines from the LLM token stream.
    Formats:
      - Token chunk:  data: {"chunk": "<token>", "done": false}\n\n
      - Final done:   data: {"chunk": "", "done": true, "conversation_id": 42, "sources": [...]}\n\n
      - Error event:  data: {"chunk": "", "done": true, "error": "...", "conversation_id": 42}\n\n
    """
    if gateway is None:
        from services.llm_generation_service import llm_gateway
        gateway = llm_gateway

    collected_tokens = []
    completed_normally = False
    slot_released = False
    token_stream = None

    try:
        sources_list = []
        if citations:
            for c in citations:
                if hasattr(c, "model_dump"):
                    sources_list.append(c.model_dump())
                elif isinstance(c, dict):
                    sources_list.append(c)

        # Check if sql_data indicates an execution failure
        is_sql_error = False
        if sql_data is not None:
            status_val = getattr(sql_data, "status", None)
            if status_val is None and isinstance(sql_data, dict):
                status_val = sql_data.get("status")
            if status_val == "failed":
                is_sql_error = True

        if is_sql_error:
            user_safe_err = "Unable to execute query on the database. An internal database error occurred."
            err_payload = {
                "chunk": "",
                "done": True,
                "error": user_safe_err,
                "conversation_id": conversation_id
            }
            if message_id is not None:
                err_payload["message_id"] = message_id
            if sql_data is not None:
                safe_sql_data = sql_data.model_dump() if hasattr(sql_data, "model_dump") else dict(sql_data)
                safe_sql_data["error_detail"] = user_safe_err
                err_payload["sql_data"] = safe_sql_data
            yield f"data: {json.dumps(err_payload)}\n\n"
            return

        # Handle pre-synthesized or non-LLM static answers
        _EXTRA_CONTEXT_KEYS = (
            "context_state",
            "context_version",
            "interpreted_context",
            "context_conflict",
            "clarification_needed",
            "clarification_options",
            "revalidation_notices",
        )
        if not prompt and static_fallback:
            chunk_payload = json.dumps({"chunk": static_fallback, "done": False})
            yield f"data: {chunk_payload}\n\n"
            returned_msg_id = message_id
            static_sources = None
            static_grounding = None
            static_sql_agent = None
            static_suggestions = None
            static_extra_fields: Dict[str, Any] = {}
            if on_complete:
                try:
                    if inspect.iscoroutinefunction(on_complete):
                        res = await on_complete(static_fallback)
                    else:
                        res = await asyncio.to_thread(on_complete, static_fallback)

                    if isinstance(res, int):
                        returned_msg_id = res
                    elif isinstance(res, dict):
                        returned_msg_id = res.get("message_id", returned_msg_id)
                        static_sources = res.get("sources")
                        static_grounding = res.get("grounding")
                        static_sql_agent = res.get("sql_agent")
                        static_suggestions = res.get("suggestions")
                        for k in _EXTRA_CONTEXT_KEYS:
                            if k in res and res[k] is not None:
                                static_extra_fields[k] = res[k]
                except Exception as cb_err:
                    logger.error(f"[ChatStream Callback Error in static fallback] {cb_err}")
                    err_payload = json.dumps({
                        "chunk": "",
                        "done": True,
                        "error": "Message could not be saved to conversation history.",
                        "code": "PERSISTENCE_FAILED",
                        "conversation_id": conversation_id
                    })
                    yield f"data: {err_payload}\n\n"
                    return

            effective_static_citations = static_sources if static_sources is not None else citations
            static_sources_list = []
            if effective_static_citations:
                for c in effective_static_citations:
                    if hasattr(c, "model_dump"):
                        static_sources_list.append(c.model_dump())
                    elif isinstance(c, dict):
                        static_sources_list.append(c)

            final_payload = {
                "chunk": "",
                "done": True,
                "conversation_id": conversation_id,
                "sources": static_sources_list
            }
            if returned_msg_id is not None:
                final_payload["message_id"] = returned_msg_id
            if sql_data is not None:
                final_payload["sql_data"] = sql_data.model_dump() if hasattr(sql_data, "model_dump") else sql_data
            if static_grounding is not None:
                final_payload["grounding"] = static_grounding
            if static_sql_agent is not None:
                final_payload["sql_agent"] = static_sql_agent
            if static_suggestions is not None:
                final_payload["suggestions"] = static_suggestions
            final_payload.update(static_extra_fields)
            completed_normally = True
            yield f"data: {json.dumps(final_payload)}\n\n"
            return

        token_stream = gateway.generate_stream(
            prompt=prompt,
            provider=provider,
            model=model,
            tenant_id=tenant_id,
            user_id=user_id,
            purpose="chat" if query_type != "sql" else "sql_summary"
        )

        async for token in token_stream:
            # Check client disconnection between tokens
            if await request.is_disconnected():
                logger.info(f"[ChatStream Cancelled] Client disconnected from conversation {conversation_id}")
                return

            if token:
                collected_tokens.append(token)
                chunk_payload = json.dumps({"chunk": token, "done": False})
                yield f"data: {chunk_payload}\n\n"

        # Check disconnection one last time before finalizing
        if await request.is_disconnected():
            logger.info(f"[ChatStream Cancelled] Client disconnected before finalization (conv {conversation_id})")
            return

        full_answer = "".join(collected_tokens)
        if not full_answer.strip():
            raise RuntimeError("AI provider returned no answer")

        # Notify completion callback (e.g. to persist assistant message & QueryLog)
        returned_msg_id = message_id
        callback_sources = None
        callback_grounding = None
        callback_sql_agent = None
        callback_suggestions = None
        callback_extra_fields: Dict[str, Any] = {}

        if on_complete:
            try:
                if inspect.iscoroutinefunction(on_complete):
                    res = await on_complete(full_answer)
                else:
                    res = await asyncio.to_thread(on_complete, full_answer)
                if isinstance(res, int):
                    returned_msg_id = res
                elif isinstance(res, dict):
                    returned_msg_id = res.get("message_id", returned_msg_id)
                    callback_sources = res.get("sources")
                    callback_grounding = res.get("grounding")
                    callback_sql_agent = res.get("sql_agent")
                    callback_suggestions = res.get("suggestions")
                    for k in _EXTRA_CONTEXT_KEYS:
                        if k in res and res[k] is not None:
                            callback_extra_fields[k] = res[k]
            except Exception as cb_err:
                logger.error(f"[ChatStream Callback Error] {cb_err}")
                err_payload = json.dumps({
                    "chunk": "",
                    "done": True,
                    "error": "Message could not be saved to conversation history.",
                    "code": "PERSISTENCE_FAILED",
                    "conversation_id": conversation_id
                })
                yield f"data: {err_payload}\n\n"
                return

        completed_normally = True

        # Construct backward-compatible done payload
        sources_list = []
        effective_citations = callback_sources if callback_sources is not None else citations
        if effective_citations:
            for c in effective_citations:
                if hasattr(c, "model_dump"):
                    sources_list.append(c.model_dump())
                elif isinstance(c, dict):
                    sources_list.append(c)

        final_payload: Dict[str, Any] = {
            "chunk": "",
            "done": True,
            "conversation_id": conversation_id,
            "sources": sources_list
        }
        if returned_msg_id is not None:
            final_payload["message_id"] = returned_msg_id
        if sql_data is not None:
            final_payload["sql_data"] = sql_data.model_dump() if hasattr(sql_data, "model_dump") else sql_data
        if callback_grounding is not None:
            final_payload["grounding"] = callback_grounding
        if callback_sql_agent is not None:
            final_payload["sql_agent"] = callback_sql_agent
        if callback_suggestions is not None:
            final_payload["suggestions"] = callback_suggestions
        final_payload.update(callback_extra_fields)

        yield f"data: {json.dumps(final_payload)}\n\n"

    except Exception as ex:
        logger.error(f"[ChatStream Error] Stream failed for conv {conversation_id}: {type(ex).__name__}")
        # If tokens were already sent, deliver sanitized error event with done=True so UI terminates cleanly
        if collected_tokens:
            sanitized_err = "AI generation was interrupted due to a temporary service error. Please try again."
            err_payload = json.dumps({
                "chunk": "",
                "done": True,
                "error": sanitized_err,
                "conversation_id": conversation_id
            })
            yield f"data: {err_payload}\n\n"
        else:
            if static_fallback:
                fallback_completed = False
                async for event in stream_chat_response(
                    request=request, conversation_id=conversation_id,
                    user_query=user_query, prompt="", tenant_id=tenant_id,
                    user_id=user_id,
                    gateway=gateway, citations=citations, sql_data=sql_data,
                    query_type=query_type, on_complete=on_complete,
                    message_id=message_id, static_fallback=static_fallback,
                ):
                    if event.startswith("data: "):
                        try:
                            ev_data = json.loads(event[6:].strip())
                            if ev_data.get("done") is True and "error" not in ev_data:
                                fallback_completed = True
                        except Exception:
                            pass
                    yield event
                if fallback_completed:
                    completed_normally = True
            else:
                # Preserve pre-first-token failover for callers without a fallback.
                raise ex

    finally:
        # async-for does not close an upstream generator when this consumer
        # returns early. Close it explicitly so its provider connection is released.
        try:
            if token_stream is not None and hasattr(token_stream, "aclose"):
                await token_stream.aclose()
        except Exception:
            logger.warning("Upstream stream cleanup failed", exc_info=False)
        # Notify abort callback if stream did not complete normally (e.g. client disconnect/error)
        if not completed_normally and on_abort is not None:
            try:
                if inspect.iscoroutinefunction(on_abort):
                    await on_abort("cancelled")
                else:
                    await asyncio.to_thread(on_abort, "cancelled")
            except Exception:
                logger.warning("Stream abort callback failed", exc_info=False)
        # Guarantee widget concurrent stream slot/lease release
        if public_key and not slot_released:
            if stream_lease_id:
                widget_limiter.release_stream_lease(public_key, stream_lease_id)
            else:
                widget_limiter.release_stream(public_key)
            slot_released = True
