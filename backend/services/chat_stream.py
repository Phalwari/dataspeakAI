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
import re
import threading
from typing import AsyncGenerator, Optional, List, Dict, Any, Callable, Tuple
from services.llm_scope import set_llm_scope
from starlette.requests import Request
from services.widget_rate_limiter import widget_limiter

logger = logging.getLogger("dataspeak.chat_stream")


async def stream_chat_response(
    request: Request,
    conversation_id: int,
    user_query: str,
    prompt: str,
    tenant_id: int,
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
    user_id: Optional[int] = None,
    purpose: Optional[str] = None,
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
    # AI Credentials: streams run outside the handler's context, so bind the scope here.
    set_llm_scope(tenant_id, user_id)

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

        _EXTRA_CONTEXT_KEYS = (
            "context_state",
            "context_version",
            "interpreted_context",
            "context_conflict",
            "clarification_needed",
            "clarification_options",
            "revalidation_notices",
            "engine_trace",
            "replaced_answer",
            "guardrail_blocked",
        )

        if is_sql_error:
            raw_err_detail = str(getattr(sql_data, "error_detail", "") or "").strip() if sql_data is not None else ""
            raw_static = static_fallback.strip() if isinstance(static_fallback, str) and static_fallback.strip() else ""
            has_leaked_raw_err = bool(
                raw_static
                and (
                    (raw_err_detail and raw_err_detail in raw_static)
                    or re.search(r"(?:no such table:|syntax error|sqlalchemy|traceback)", raw_static, re.IGNORECASE)
                )
            )
            has_safe_fallback = bool(raw_static and not has_leaked_raw_err)
            user_safe_err = (
                raw_static
                if has_safe_fallback
                else "Unable to execute query on the database. An internal database error occurred."
            )
            returned_msg_id = message_id
            err_extra_fields: Dict[str, Any] = {}
            if has_safe_fallback:
                yield f"data: {json.dumps({'chunk': user_safe_err, 'done': False})}\n\n"
            if on_complete:
                try:
                    err_text = user_safe_err if has_safe_fallback else f"*(Error: {user_safe_err})*"
                    if inspect.iscoroutinefunction(on_complete):
                        res = await on_complete(err_text)
                    else:
                        res = await asyncio.to_thread(on_complete, err_text)
                    if isinstance(res, int):
                        returned_msg_id = res
                    elif isinstance(res, dict):
                        returned_msg_id = res.get("message_id", returned_msg_id)
                        if res.get("sql_agent") is not None:
                            err_extra_fields["sql_agent"] = res["sql_agent"]
                        if res.get("suggestions") is not None:
                            err_extra_fields["suggestions"] = res["suggestions"]
                        for k in _EXTRA_CONTEXT_KEYS:
                            if k in res and res[k] is not None:
                                err_extra_fields[k] = res[k]
                    completed_normally = True
                except Exception as cb_err:
                    logger.error(f"[ChatStream Callback Error in SQL error fallback] {cb_err}")

            err_payload: Dict[str, Any] = {
                "chunk": "",
                "done": True,
                "error": user_safe_err,
                "conversation_id": conversation_id
            }
            if returned_msg_id is not None:
                err_payload["message_id"] = returned_msg_id
            if sql_data is not None:
                safe_sql_data = sql_data.model_dump() if hasattr(sql_data, "model_dump") else dict(sql_data)
                safe_sql_data["error_detail"] = user_safe_err
                err_payload["sql_data"] = safe_sql_data
            err_payload.update(err_extra_fields)
            yield f"data: {json.dumps(err_payload)}\n\n"
            return

        # Handle pre-synthesized or non-LLM static answers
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
                "query_type": query_type,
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
            if static_extra_fields.get("guardrail_blocked") and static_extra_fields.get("replaced_answer"):
                yield f"data: {json.dumps({'event': 'replace', 'replaced_answer': static_extra_fields['replaced_answer'], 'guardrail_blocked': True, 'conversation_id': conversation_id, 'done': False})}\n\n"
            yield f"data: {json.dumps(final_payload)}\n\n"
            return

        effective_purpose = purpose or ("sql_summary" if query_type == "sql" else "chat")
        token_stream = gateway.generate_stream(
            prompt=prompt,
            provider=provider,
            model=model,
            tenant_id=tenant_id,
            purpose=effective_purpose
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
            "query_type": query_type,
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

        if callback_extra_fields.get("guardrail_blocked") and callback_extra_fields.get("replaced_answer"):
            yield f"data: {json.dumps({'event': 'replace', 'replaced_answer': callback_extra_fields['replaced_answer'], 'guardrail_blocked': True, 'conversation_id': conversation_id, 'done': False})}\n\n"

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


async def stream_hybrid_agent_response(
    request: Request,
    conversation_id: int,
    user_query: str,
    tenant_id: int,
    db: Any,
    current_user: Any,
    orchestrator: Any = None,
    gateway: Any = None,
    history_text: str = "",
    structured_context_text: str = "",
    preferred_database_id: Optional[int] = None,
    allowed_tables: Optional[List[str]] = None,
    query_type: str = "hybrid",
    on_complete: Optional[Callable[[str, Any], Any]] = None,
    public_key: Optional[str] = None,
    message_id: Optional[int] = None,
    stream_lease_id: Optional[str] = None,
    on_abort: Optional[Callable[[str], Any]] = None,
    provider: str = "auto",
    model: Optional[str] = None,
    budget_guard: Optional[Callable[[], bool]] = None,
    reveal_pii: bool = False,
    source_preference: Optional[str] = "auto",
) -> AsyncGenerator[str, None]:
    """
    Runs HybridAgentOrchestrator in a worker thread while streaming live
    `event: step` SSE frames via an asyncio.Queue, then streams synthesis
    tokens via stream_chat_response.
    """
    if orchestrator is None:
        from services.hybrid_agent_service import HybridAgentOrchestrator
        orchestrator = HybridAgentOrchestrator()
    hybrid_user_id = getattr(current_user, "id", None)
    set_llm_scope(tenant_id, hybrid_user_id if isinstance(hybrid_user_id, int) else None)

    step_queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    cancel_event = threading.Event()

    def _on_step(payload: Dict[str, Any]) -> None:
        try:
            loop.call_soon_threadsafe(step_queue.put_nowait, payload)
        except RuntimeError:
            pass

    def _open_worker_db() -> Tuple[Any, bool]:
        """Open a thread-local SQLAlchemy Session bound to the same engine to avoid sharing request db across threads."""
        try:
            from sqlalchemy.orm import Session as _SASession
            if isinstance(db, _SASession):
                bind = db.get_bind()
                if bind is not None:
                    return _SASession(bind=bind), True
        except Exception:
            pass
        return db, False

    def _run_agent() -> Any:
        worker_db, owns_db = _open_worker_db()
        worker_user = current_user
        if owns_db and hybrid_user_id is not None and isinstance(hybrid_user_id, int):
            try:
                import models as _models
                refreshed = worker_db.query(_models.User).filter(_models.User.id == hybrid_user_id).first()
                if refreshed is not None:
                    worker_user = refreshed
            except Exception:
                worker_user = current_user
        try:
            run_kwargs: Dict[str, Any] = {
                "query": user_query,
                "tenant_id": tenant_id,
                "db": worker_db,
                "current_user": worker_user,
                "history_text": history_text,
                "structured_context_text": structured_context_text,
                "preferred_database_id": preferred_database_id,
                "allowed_tables": allowed_tables,
                "on_step": _on_step,
                "budget_guard": budget_guard,
            }
            try:
                sig = inspect.signature(orchestrator.run)
                accepts_var_kw = any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
                if "cancel_event" in sig.parameters or accepts_var_kw:
                    run_kwargs["cancel_event"] = cancel_event
                if "source_preference" in sig.parameters or accepts_var_kw:
                    run_kwargs["source_preference"] = source_preference
            except (TypeError, ValueError):
                pass
            return orchestrator.run(**run_kwargs)
        finally:
            if owns_db:
                try:
                    worker_db.close()
                except Exception:
                    pass
            try:
                loop.call_soon_threadsafe(step_queue.put_nowait, None)
            except RuntimeError:
                pass

    agent_task = asyncio.create_task(asyncio.to_thread(_run_agent))

    handed_off = False
    abort_reason = "cancelled"
    try:
        while True:
            if await request.is_disconnected():
                logger.info(f"[HybridStream Cancelled] Client disconnected during steps (conv {conversation_id})")
                cancel_event.set()
                return
            try:
                payload = await asyncio.wait_for(step_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if payload is None:
                break
            yield f"event: step\ndata: {json.dumps(payload)}\n\n"

        agent_res = await agent_task
        handed_off = True
    except Exception as ex:
        abort_reason = "failed"
        logger.error(f"[HybridStream Agent Error] {type(ex).__name__}: {ex}")
        err_payload = {
            "chunk": "",
            "done": True,
            "error": "Unable to gather evidence for this question right now. Please try again.",
            "conversation_id": conversation_id,
        }
        yield f"data: {json.dumps(err_payload)}\n\n"
        return
    finally:
        if not handed_off:
            cancel_event.set()
            if not agent_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(agent_task), timeout=2.0)
                except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                    pass
                if not agent_task.done():
                    agent_task.cancel()
            if on_abort is not None:
                try:
                    if inspect.iscoroutinefunction(on_abort):
                        await on_abort(abort_reason)
                    else:
                        await asyncio.to_thread(on_abort, abort_reason)
                except Exception:
                    logger.warning("Hybrid stream abort callback failed", exc_info=False)
            if public_key:
                if stream_lease_id:
                    widget_limiter.release_stream_lease(public_key, stream_lease_id)
                else:
                    widget_limiter.release_stream(public_key)

    sql_data_obj: Optional[Dict[str, Any]] = None
    last_sql = getattr(agent_res, "last_sql_response", None)
    if isinstance(last_sql, dict) and not last_sql.get("error"):
        from services.pii_service import mask_for_display

        raw_rows = last_sql.get("rows", [])
        cols = last_sql.get("columns", [])
        pii_cols = set(last_sql.get("pii_columns") or []) or None
        display_rows = mask_for_display(
            raw_rows,
            cols,
            pii_columns=pii_cols,
            user=current_user,
            reveal_pii=bool(reveal_pii),
            db=db,
            tenant_id=tenant_id,
            database_id=last_sql.get("database_id"),
        )
        sql_data_obj = {
            "query": user_query,
            "generated_sql": last_sql.get("sql", ""),
            "explanation": last_sql.get("explanation", ""),
            "columns": cols,
            "rows": display_rows,
            "row_count": last_sql.get("row_count", 0),
            "execution_time_ms": last_sql.get("execution_time_ms"),
            "status": "success",
        }

    async def _wrapped_on_complete(full_answer: str) -> Any:
        if on_complete is None:
            return None
        if inspect.iscoroutinefunction(on_complete):
            return await on_complete(full_answer, agent_res)
        return await asyncio.to_thread(on_complete, full_answer, agent_res)

    prompt = agent_res.synthesis_prompt if not agent_res.fallback_answer else ""
    static_fallback = agent_res.fallback_answer
    if not prompt and not static_fallback:
        static_fallback = "Unable to gather sufficient evidence to answer this question."

    async for event in stream_chat_response(
        request=request,
        conversation_id=conversation_id,
        user_query=user_query,
        prompt=prompt,
        tenant_id=tenant_id,
        gateway=gateway,
        public_key=public_key,
        citations=agent_res.citations,
        sql_data=sql_data_obj,
        query_type=query_type,
        on_complete=_wrapped_on_complete if on_complete is not None else None,
        message_id=message_id,
        static_fallback=static_fallback,
        stream_lease_id=stream_lease_id,
        user_id=hybrid_user_id if isinstance(hybrid_user_id, int) else None,
        on_abort=on_abort,
        provider=provider,
        model=model,
    ):
        yield event
