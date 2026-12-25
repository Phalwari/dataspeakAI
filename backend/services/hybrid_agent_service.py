"""Hybrid Agent Orchestrator with 4-step ReAct loop and 4 typed tools (Phase CE-3).

Coordinates multi-step retrieval across RAG knowledge bases, relational SQL /
MongoDB structured sources, business glossary & governed joins, and non-PII
column enum metadata using lightweight JSON tool calls via LLMGateway.
"""
from __future__ import annotations

import inspect
import json
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
from services.guardrail_service import escape_xml_attr, sanitize_evidence_text, sanitize_structured_rows

logger = logging.getLogger(__name__)

_TOOL_DESCRIPTION_LINES: Dict[str, str] = {
    "search_knowledge_base": (
        "search_knowledge_base: Search tenant documents and policies.\n"
        '   {"action": "tool", "tool": "search_knowledge_base", "args": {"query": "<search query>", "top_k": 5}, "thought": "<why>"}'
    ),
    "query_structured_source": (
        "query_structured_source: Query a connected SQL or MongoDB database using natural language.\n"
        '   {"action": "tool", "tool": "query_structured_source", "args": {"question": "<natural language data question>", "database_id": null}, "thought": "<why>"}\n'
        '   Note: "database_id" must be an integer ID or null (never a database name string).'
    ),
    "lookup_glossary_and_joins": (
        "lookup_glossary_and_joins: Look up approved business glossary terms, formulas, and governed table joins.\n"
        '   {"action": "tool", "tool": "lookup_glossary_and_joins", "args": {"terms": ["<term1>"], "database_id": null}, "thought": "<why>"}'
    ),
    "check_column_enum_values": (
        "check_column_enum_values: Inspect non-PII sample/enum values for a specific table column.\n"
        '   {"action": "tool", "tool": "check_column_enum_values", "args": {"table_name": "<table>", "column_name": "<column>", "database_id": null}, "thought": "<why>"}'
    ),
}

_ALL_TOOL_NAMES = (
    "search_knowledge_base",
    "query_structured_source",
    "lookup_glossary_and_joins",
    "check_column_enum_values",
)


def _allowed_tools_for_source_preference(source_preference: Optional[str]) -> set:
    pref = (source_preference or "auto").strip().lower()
    if pref in ("documents", "docs", "rag", "knowledge_base", "document"):
        return {"search_knowledge_base", "lookup_glossary_and_joins"}
    if pref in ("database", "db", "sql", "structured", "databases"):
        return {"query_structured_source", "lookup_glossary_and_joins", "check_column_enum_values"}
    return set(_ALL_TOOL_NAMES)


def _build_tool_descriptions(allowed_tools: Optional[set] = None) -> str:
    tools = allowed_tools if allowed_tools is not None else set(_ALL_TOOL_NAMES)
    lines = ["Available tools (respond with ONE JSON object only):"]
    idx = 1
    for name in _ALL_TOOL_NAMES:
        if name in tools:
            lines.append(f"{idx}. {_TOOL_DESCRIPTION_LINES[name]}")
            idx += 1
    lines.append(
        f"{idx}. finish: Stop gathering evidence and synthesize the final answer.\n"
        '   {"action": "finish", "thought": "<summary of gathered evidence>"}'
    )
    return "\n".join(lines)


_TOOL_DESCRIPTIONS = _build_tool_descriptions()


# ---------------------------------------------------------------------------
# Typed Tool Argument Schemas
# ---------------------------------------------------------------------------

class SearchKnowledgeBaseArgs(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class QueryStructuredSourceArgs(BaseModel):
    question: str = Field(..., min_length=1)
    database_id: Optional[int] = None


class LookupGlossaryAndJoinsArgs(BaseModel):
    terms: List[str] = Field(default_factory=list)
    database_id: Optional[int] = None


class CheckColumnEnumValuesArgs(BaseModel):
    table_name: str = Field(..., min_length=1)
    column_name: str = Field(..., min_length=1)
    database_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Orchestrator Output Contracts
# ---------------------------------------------------------------------------

class HybridAgentStep(BaseModel):
    step: int
    tool: str
    status: str
    summary: str
    duration_ms: float
    args: Dict[str, Any] = Field(default_factory=dict)
    sql_query: Optional[str] = None
    doc_hits: int = 0
    row_count: Optional[int] = None


class HybridAgentResult(BaseModel):
    steps: List[HybridAgentStep] = Field(default_factory=list)
    retrieved_chunks: List[Dict[str, Any]] = Field(default_factory=list)
    citations: List[Any] = Field(default_factory=list)
    sql_results: List[Dict[str, Any]] = Field(default_factory=list)
    all_sql_results: List[Dict[str, Any]] = Field(default_factory=list)
    last_sql_response: Optional[Any] = None
    structured_evidence_chunks: List[Dict[str, Any]] = Field(default_factory=list)
    synthesis_prompt: str = ""
    truncated: bool = False
    truncation_reason: Optional[str] = None
    fallback_answer: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_tool_args(value: Any, parent_key: Optional[str] = None) -> Any:
    if isinstance(value, str):
        stripped = re.sub(r"[^\w\s]", " ", value)
        return " ".join(stripped.split()).lower()
    if isinstance(value, dict):
        normalized: Dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k).strip().lower()
            if key_str == "top_k":
                continue
            if key_str == "preferred_database_id":
                key_str = "database_id"
            normalized[key_str] = _normalize_tool_args(v, parent_key=key_str)
        return {k: normalized[k] for k in sorted(normalized.keys())}
    if isinstance(value, (list, tuple)):
        items = [_normalize_tool_args(v, parent_key=parent_key) for v in value]
        if parent_key == "terms":
            items = sorted(items, key=lambda x: json.dumps(x, sort_keys=True, default=str))
        return items
    return value


def _canonical_tool_key(tool_name: str, args: Dict[str, Any]) -> str:
    normalized = _normalize_tool_args(args or {})
    return f"{(tool_name or '').strip().lower()}:{json.dumps(normalized, sort_keys=True, separators=(',', ':'), default=str)}"


def _coerce_tool_args(
    tool_name: str,
    raw_args: Dict[str, Any],
    conns: List[models.DatabaseConnection],
) -> Dict[str, Any]:
    """Coerce common LLM argument drift (query<->question, string database_id) before validation."""
    args = dict(raw_args or {})
    if tool_name == "query_structured_source":
        if not args.get("question") and args.get("query"):
            args["question"] = args.pop("query")
    elif tool_name == "search_knowledge_base":
        if not args.get("query") and args.get("question"):
            args["query"] = args.pop("question")
    elif tool_name == "lookup_glossary_and_joins":
        if isinstance(args.get("terms"), str):
            args["terms"] = [args["terms"]]

    if tool_name in ("query_structured_source", "lookup_glossary_and_joins", "check_column_enum_values") and "database_id" in args:
        val = args.get("database_id")
        if val is not None and not isinstance(val, int):
            if isinstance(val, bool):
                args["database_id"] = None
            else:
                s = str(val).strip()
                if s.lower() in ("", "null", "none"):
                    args["database_id"] = None
                else:
                    m = re.match(r"^(\d+)(?:\s*[:(]|$)", s)
                    if m:
                        args["database_id"] = int(m.group(1))
                    else:
                        s_low = s.lower()
                        matched_id = None
                        for c in conns:
                            cname = (getattr(c, "name", None) or "").lower()
                            if cname and (cname == s_low or s_low in cname or cname in s_low):
                                matched_id = c.id
                                break
                        args["database_id"] = matched_id
    return args


def _resolve_authorized_databases(
    db: Session,
    current_user: Any,
    tenant_id: int,
) -> List[models.DatabaseConnection]:
    import auth

    if current_user is not None and not auth.can_execute_queries(current_user):
        return []
    return auth.get_accessible_databases(db, current_user, tenant_id)


def _default_budget_guard(db: Session, tenant_id: int) -> bool:
    """Read-only check of monthly billable_units + active_reservations against tenant limit."""
    from services import usage_ledger_service

    limits = usage_ledger_service.get_tenant_plan_limits(db, tenant_id)
    limit = limits.get("billable_units_limit")
    if limit is None:
        return True
    summary = usage_ledger_service.get_usage_summary(db, tenant_id)
    used = int(summary.get("billable_units") or 0)
    reserved = int(
        summary.get("active_reservations", summary.get("active_reserved_units", 0)) or 0
    )
    return (used + reserved) < int(limit)


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _extract_first_json_object(text: str) -> Optional[str]:
    """Extract the first balanced {...} JSON object from text with optional preamble/postscript."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if escaped:
                escaped = False
                continue
            if in_string:
                if ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start : idx + 1]
                    try:
                        obj = json.loads(candidate)
                        if isinstance(obj, dict):
                            return candidate
                    except Exception:
                        break
        start = text.find("{", start + 1)
    return None


def _parse_planner_action(raw: str) -> Optional[Dict[str, Any]]:
    cleaned = _strip_json_fences(raw)
    if not cleaned or cleaned.startswith("Sorry, all AI providers"):
        return None
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    extracted = _extract_first_json_object(cleaned)
    if not extracted:
        return None
    try:
        parsed = json.loads(extracted)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def _emit_step_event(
    on_step: Optional[Callable[[Dict[str, Any]], None]],
    payload: Dict[str, Any],
) -> None:
    if on_step is None:
        return
    try:
        on_step(payload)
    except Exception as exc:
        logger.debug("on_step callback ignored error: %s", exc)


def _format_sql_evidence_summary(
    step_num: int,
    db_name: str,
    question: str,
    sql_text: str,
    exec_res: Dict[str, Any],
    pii_columns: Optional[set] = None,
) -> str:
    from services.pii_service import mask_for_llm_egress

    rows = exec_res.get("rows") or []
    columns = exec_res.get("columns") or []
    row_count = exec_res.get("row_count", len(rows))
    egress_rows = mask_for_llm_egress(rows[:25], columns, pii_columns=pii_columns)
    preview_rows = sanitize_structured_rows(egress_rows)
    lines = [
        f"[Structured Evidence Step {step_num} | Source: {db_name}]",
        f"Question: {question}",
        f"Query: {sql_text}",
        f"Columns: {', '.join(str(c) for c in columns)} | Row count: {row_count}",
    ]
    if preview_rows:
        lines.append(f"Sample rows: {json.dumps(preview_rows, default=str)[:6000]}")
    elif exec_res.get("error"):
        lines.append(f"Error: {exec_res['error']}")
    else:
        lines.append("Sample rows: [] (0 rows returned)")
    return "\n".join(lines)


def build_synthesis_prompt(
    query: str,
    rag_context_text: str,
    sql_results: List[Dict[str, Any]],
    glossary_notes: List[str],
    history_text: str = "",
    structured_context_text: str = "",
    truncated: bool = False,
    truncation_reason: Optional[str] = None,
) -> str:
    """Build the final grounded synthesis prompt from all gathered ReAct evidence."""
    sections: List[str] = [
        "You are DataSpeakAI's hybrid enterprise analyst. Answer the user's question accurately "
        "using ONLY the verified document and structured database evidence below. "
        "Cite exact numbers, document names, and any remaining data gaps honestly."
    ]
    if truncated:
        reason_label = truncation_reason or "step_or_time_limit"
        sections.append(
            f"PARTIAL EVIDENCE NOTICE: Evidence gathering was partial ({reason_label}). "
            "Synthesize clearly from the partial evidence below and explicitly note any gaps."
        )
    from services.pii_service import mask_pii_text

    if history_text:
        sections.append(f"Conversation History:\n{mask_pii_text(history_text.strip())}")
    if structured_context_text:
        sections.append(f"Active Context:\n{mask_pii_text(structured_context_text.strip())}")
    if glossary_notes:
        safe_notes = [sanitize_evidence_text(str(n)) for n in glossary_notes]
        sections.append("Glossary & Join Metadata:\n" + "\n".join(safe_notes))
    if rag_context_text:
        sections.append(f"Document Evidence:\n{rag_context_text}")
    if sql_results:
        sql_blocks: List[str] = []
        for idx, res in enumerate(sql_results, 1):
            db_name = res.get("database_name") or "database"
            sql_q = res.get("sql") or ""
            cols = res.get("columns") or []
            pii_cols = set(res.get("pii_columns") or [])
            from services.pii_service import mask_for_llm_egress
            egress_rows = mask_for_llm_egress((res.get("rows") or [])[:25], cols, pii_columns=pii_cols or None)
            rows = sanitize_structured_rows(egress_rows)
            row_count = res.get("row_count", len(rows))
            sql_blocks.append(
                f'<structured_evidence id="{idx}" source="{escape_xml_attr(db_name)}" row_count="{row_count}">\n'
                f"Question: {res.get('question', '')}\n"
                f"Query: {sql_q}\n"
                f"Columns: {', '.join(str(c) for c in cols)}\n"
                f"Rows: {json.dumps(rows, default=str)}\n"
                f"</structured_evidence>"
            )
        sections.append("Structured Database Evidence:\n" + "\n\n".join(sql_blocks))

    sections.append(f"User Question: {query}")
    return "\n\n".join(sections)


# ---------------------------------------------------------------------------
# HybridAgentOrchestrator
# ---------------------------------------------------------------------------

class HybridAgentOrchestrator:
    """Bounded 4-step ReAct orchestrator over 4 typed tools."""

    def __init__(self, max_steps: int = 4, deadline_seconds: float = 35.0):
        self.max_steps = max(1, int(max_steps))
        self.deadline_seconds = max(0.0, float(deadline_seconds))

    def _resolve_database_connection(
        self,
        db: Session,
        tenant_id: int,
        database_id: Optional[int],
        question: str,
        authorized_db_ids: Optional[set] = None,
    ) -> Optional[models.DatabaseConnection]:
        if authorized_db_ids is not None and not authorized_db_ids:
            return None
        base_q = db.query(models.DatabaseConnection).filter(
            models.DatabaseConnection.tenant_id == tenant_id
        )
        if authorized_db_ids is not None:
            base_q = base_q.filter(models.DatabaseConnection.id.in_(authorized_db_ids))
        if database_id is not None:
            if authorized_db_ids is not None and database_id not in authorized_db_ids:
                return None
            return base_q.filter(models.DatabaseConnection.id == database_id).first()

        conns = base_q.order_by(models.DatabaseConnection.id.asc()).all()
        if not conns:
            return None
        if len(conns) == 1:
            return conns[0]

        q_lower = (question or "").lower()
        for conn in conns:
            name_lower = (conn.name or "").lower()
            db_type_lower = (conn.db_type or "").lower()
            if name_lower and name_lower in q_lower:
                return conn
            if db_type_lower == "mongodb" and any(
                kw in q_lower for kw in ("mongo", "mongodb", "telemetry", "event", "ticket")
            ):
                return conn
        return conns[0]

    def _exec_search_knowledge_base(
        self,
        args: SearchKnowledgeBaseArgs,
        tenant_id: int,
        db: Session,
        retrieved_chunks: List[Dict[str, Any]],
        seen_chunk_keys: set,
        allowed_document_ids: Optional[List[int]] = None,
        caller_principals: Optional[set] = None,
        current_user: Any = None,
    ) -> Tuple[str, int]:
        from routers.chat import retrieve_rag_chunks

        rag_kwargs: Dict[str, Any] = {
            "query": args.query,
            "tenant_id": tenant_id,
            "db": db,
            "top_k": args.top_k,
        }
        if allowed_document_ids is not None:
            rag_kwargs["allowed_document_ids"] = allowed_document_ids
        if caller_principals is not None:
            rag_kwargs["caller_principals"] = caller_principals
        elif current_user is not None:
            rag_kwargs["current_user"] = current_user
        chunks = retrieve_rag_chunks(**rag_kwargs) or []
        added = 0
        snippets: List[str] = []
        for ch in chunks:
            meta = ch.get("metadata") or {}
            key = (meta.get("chunk_id") or ch.get("id"), (ch.get("content") or "")[:120])
            if key not in seen_chunk_keys:
                seen_chunk_keys.add(key)
                retrieved_chunks.append(ch)
                added += 1
            src = meta.get("source", "document")
            snippets.append(f"[{src}] {sanitize_evidence_text((ch.get('content') or '').strip()[:400])}")

        if not chunks:
            return "No matching documents found in the knowledge base.", 0
        summary = f"Found {len(chunks)} document chunk(s) ({added} new): " + " | ".join(snippets[:5])
        return summary, len(chunks)

    def _exec_query_structured_source(
        self,
        args: QueryStructuredSourceArgs,
        step_num: int,
        tenant_id: int,
        db: Session,
        preferred_database_id: Optional[int],
        allowed_tables: Optional[List[str]],
        history_text: str,
        structured_context_text: str,
        sql_results: List[Dict[str, Any]],
        structured_evidence_chunks: List[Dict[str, Any]],
        authorized_db_ids: Optional[set] = None,
        deadline_ts: Optional[float] = None,
    ) -> Tuple[str, str, Optional[str], Optional[int], Optional[Dict[str, Any]]]:
        from services.sql_engine import generate_sql_from_nl, execute_sql_with_zero_row_repair
        from services.mongo_query import execute_mongo_query

        target_db_id = args.database_id if args.database_id is not None else preferred_database_id
        db_conn = self._resolve_database_connection(
            db,
            tenant_id,
            target_db_id,
            args.question,
            authorized_db_ids=authorized_db_ids,
        )
        if db_conn is None:
            msg = "No accessible database connection found for this tenant."
            return msg, msg, None, None, None

        nl_res = generate_sql_from_nl(
            db_conn,
            args.question,
            db_session=db,
            tenant_id=tenant_id,
            allowed_tables=allowed_tables,
            conversation_history=history_text,
            structured_context_text=structured_context_text,
            deadline_ts=deadline_ts,
        )
        gen_sql = (nl_res or {}).get("sql") or ""
        if not gen_sql:
            err_msg = (nl_res or {}).get("error") or (nl_res or {}).get("explanation") or "Query generation failed."
            msg = f"Could not generate query for {db_conn.name}: {err_msg}"
            return msg, msg, None, 0, None

        remaining_timeout = 10.0
        if deadline_ts is not None:
            remaining_timeout = max(1.5, min(12.0, deadline_ts - time.monotonic()))
        is_mongo = str(getattr(db_conn, "db_type", "") or "").lower() == "mongodb"
        if is_mongo:
            exec_res = execute_mongo_query(db_conn, gen_sql, max_rows=100, timeout_ceiling=min(10.0, remaining_timeout))
        else:
            repair_kwargs: Dict[str, Any] = {
                "db_session": db,
                "allowed_tables": allowed_tables,
                "max_rows": 100,
                "timeout_ceiling": remaining_timeout,
            }
            if deadline_ts is not None:
                try:
                    sig = inspect.signature(execute_sql_with_zero_row_repair)
                    if "deadline_ts" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        repair_kwargs["deadline_ts"] = deadline_ts
                except (TypeError, ValueError):
                    pass
            exec_res, nl_res = execute_sql_with_zero_row_repair(
                db_conn,
                nl_res,
                args.question,
                **repair_kwargs,
            )
            gen_sql = (nl_res or {}).get("sql") or gen_sql

        from services.pii_service import get_pii_columns_for_database

        rows = exec_res.get("rows") or []
        cols = exec_res.get("columns") or []
        row_count = int(exec_res.get("row_count", len(rows)))
        pii_cols = get_pii_columns_for_database(db, db_conn.id)
        result_entry = {
            "step": step_num,
            "database_id": db_conn.id,
            "database_name": db_conn.name,
            "db_type": db_conn.db_type,
            "question": args.question,
            "sql": gen_sql,
            "explanation": (nl_res or {}).get("explanation", ""),
            "columns": cols,
            "rows": rows,
            "row_count": row_count,
            "pii_columns": sorted(pii_cols),
            "is_truncated": bool(exec_res.get("is_truncated", False)),
            "execution_time_ms": exec_res.get("execution_time_ms"),
            "attempts": int((nl_res or {}).get("attempts", 1)),
            "corrections_made": bool((nl_res or {}).get("corrections_made", False)),
            "error": exec_res.get("error"),
        }
        sql_results.append(result_entry)

        ev_text = _format_sql_evidence_summary(
            step_num, db_conn.name, args.question, gen_sql, exec_res, pii_columns=pii_cols
        )
        structured_evidence_chunks.append(
            {
                "id": f"structured_step_{step_num}",
                "content": ev_text,
                "evidence_content": ev_text,
                "metadata": {
                    "source": db_conn.name,
                    "content_type": "sql_result",
                    "database_id": db_conn.id,
                    "step": step_num,
                },
            }
        )
        step_summary = f"Queried {db_conn.name}: {row_count} row(s) returned across {len(cols)} column(s)."
        if exec_res.get("error"):
            step_summary = f"Queried {db_conn.name}: execution failed ({exec_res['error']})."
        return step_summary, ev_text, gen_sql, row_count, result_entry

    def _exec_lookup_glossary_and_joins(
        self,
        args: LookupGlossaryAndJoinsArgs,
        tenant_id: int,
        db: Session,
        preferred_database_id: Optional[int],
        glossary_notes: List[str],
        authorized_db_ids: Optional[set] = None,
    ) -> str:
        target_db_id = args.database_id if args.database_id is not None else preferred_database_id

        term_q = db.query(models.GlossaryTerm).filter(
            models.GlossaryTerm.tenant_id == tenant_id,
            models.GlossaryTerm.status == "approved",
        )
        if target_db_id is not None:
            term_q = term_q.filter(
                or_(
                    models.GlossaryTerm.connection_id == target_db_id,
                    models.GlossaryTerm.connection_id.is_(None),
                )
            )
        elif authorized_db_ids is not None:
            if authorized_db_ids:
                term_q = term_q.filter(
                    or_(
                        models.GlossaryTerm.connection_id.in_(authorized_db_ids),
                        models.GlossaryTerm.connection_id.is_(None),
                    )
                )
            else:
                term_q = term_q.filter(models.GlossaryTerm.connection_id.is_(None))
        all_terms = term_q.order_by(models.GlossaryTerm.term.asc()).limit(50).all()

        filter_words = [t.strip().lower() for t in (args.terms or []) if t and t.strip()]
        matched_terms = []
        for gt in all_terms:
            if not filter_words:
                matched_terms.append(gt)
                continue
            haystack = " ".join([
                gt.term or "",
                gt.definition or "",
                " ".join(str(s) for s in (gt.synonyms or [])),
            ]).lower()
            if any(w in haystack for w in filter_words):
                matched_terms.append(gt)

        join_q = db.query(models.ApprovedJoin).filter(
            models.ApprovedJoin.tenant_id == tenant_id,
            models.ApprovedJoin.status == "approved",
        )
        if target_db_id is not None:
            join_q = join_q.filter(models.ApprovedJoin.connection_id == target_db_id)
            joins = join_q.limit(30).all()
        elif authorized_db_ids is not None:
            if authorized_db_ids:
                joins = join_q.filter(models.ApprovedJoin.connection_id.in_(authorized_db_ids)).limit(30).all()
            else:
                joins = []
        else:
            joins = join_q.limit(30).all()

        parts: List[str] = []
        for gt in matched_terms[:15]:
            expr = f" [SQL: {gt.sql_expression}]" if gt.sql_expression else ""
            parts.append(f"Glossary {gt.term}: {gt.definition}{expr}")
        for j in joins[:15]:
            parts.append(
                f"Join: {j.source_table}({','.join(j.source_columns or [])}) "
                f"-> {j.target_table}({','.join(j.target_columns or [])}) [{j.cardinality}]"
            )

        if not parts:
            return "No approved glossary terms or governed joins matched."
        summary = "\n".join(parts)
        glossary_notes.append(summary)
        return summary

    def _exec_check_column_enum_values(
        self,
        args: CheckColumnEnumValuesArgs,
        tenant_id: int,
        db: Session,
        preferred_database_id: Optional[int],
        allowed_tables: Optional[List[str]] = None,
        authorized_db_ids: Optional[set] = None,
    ) -> str:
        if allowed_tables is not None:
            allowed_set = {t.strip().lower() for t in allowed_tables if t and t.strip()}
            if args.table_name.strip().lower() not in allowed_set:
                return f"Access to table '{args.table_name}' is not permitted."
        if authorized_db_ids is not None and not authorized_db_ids:
            return "No accessible database connection found for this account."
        target_db_id = args.database_id if args.database_id is not None else preferred_database_id
        if target_db_id is not None and authorized_db_ids is not None and target_db_id not in authorized_db_ids:
            return f"Access to database_id={target_db_id} is not permitted for your account."
        q = (
            db.query(models.ColumnMetadata)
            .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
            .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
            .join(models.DatabaseConnection, models.DatabaseSchema.connection_id == models.DatabaseConnection.id)
            .filter(
                models.DatabaseConnection.tenant_id == tenant_id,
                models.TableMetadata.table_name == args.table_name,
                models.ColumnMetadata.column_name == args.column_name,
            )
        )
        if authorized_db_ids is not None:
            q = q.filter(models.DatabaseConnection.id.in_(authorized_db_ids))
        if target_db_id is not None:
            q = q.filter(models.DatabaseConnection.id == target_db_id)

        col = q.first()
        if col is None:
            return f"Column '{args.table_name}.{args.column_name}' not found in catalog."
        if bool(col.is_pii):
            return f"Column '{args.table_name}.{args.column_name}' is marked PII; sample values are redacted."
        samples = col.sample_data
        if not samples:
            return f"Column '{args.table_name}.{args.column_name}' ({col.data_type}) has no recorded sample values."
        return f"Column '{args.table_name}.{args.column_name}' ({col.data_type}) sample values: {json.dumps(samples, default=str)[:500]}"

    def _build_planner_prompt(
        self,
        query: str,
        db_list_summary: str,
        history_text: str,
        structured_context_text: str,
        observations: List[str],
        step_num: int,
        allowed_tools: Optional[set] = None,
    ) -> str:
        parts = [
            "You are a ReAct planner for DataSpeakAI. Decide the next single tool call or finish.",
            _build_tool_descriptions(allowed_tools),
            f"Step {step_num} of {self.max_steps}.",
            f"Connected databases: {db_list_summary or 'None'}",
        ]
        if history_text:
            parts.append(f"Conversation history:\n{history_text.strip()}")
        if structured_context_text:
            parts.append(f"Structured context:\n{structured_context_text.strip()}")
        parts.append(f"User question: {query}")
        if observations:
            parts.append("Previous tool observations:\n" + "\n\n".join(observations))
        parts.append("Respond with ONE valid JSON object only.")
        return "\n\n".join(parts)

    def run(
        self,
        query: str,
        tenant_id: int,
        db: Session,
        current_user: Any,
        history_text: str = "",
        structured_context_text: str = "",
        preferred_database_id: Optional[int] = None,
        allowed_tables: Optional[List[str]] = None,
        on_step: Optional[Callable[[Dict[str, Any]], None]] = None,
        budget_guard: Optional[Callable[[], bool]] = None,
        cancel_event: Optional[threading.Event] = None,
        deadline_ts: Optional[float] = None,
        source_preference: Optional[str] = "auto",
        allowed_document_ids: Optional[List[int]] = None,
        allowed_database_ids: Optional[List[int]] = None,
    ) -> HybridAgentResult:
        from services.llm_generation_service import llm_gateway
        from routers.chat import build_grounded_rag_context

        deadline_ts = deadline_ts if deadline_ts is not None else (time.monotonic() + self.deadline_seconds)
        steps: List[HybridAgentStep] = []
        retrieved_chunks: List[Dict[str, Any]] = []
        seen_chunk_keys: set = set()
        seen_tool_keys: set = set()
        sql_results: List[Dict[str, Any]] = []
        structured_evidence_chunks: List[Dict[str, Any]] = []
        glossary_notes: List[str] = []
        observations: List[str] = []
        last_sql_response: Optional[Any] = None
        truncated = False
        truncation_reason: Optional[str] = None

        allowed_tools = _allowed_tools_for_source_preference(source_preference)
        if allowed_database_ids is not None and current_user is None:
            if allowed_database_ids:
                conns = (
                    db.query(models.DatabaseConnection)
                    .filter(
                        models.DatabaseConnection.tenant_id == tenant_id,
                        models.DatabaseConnection.id.in_(allowed_database_ids),
                    )
                    .all()
                )
            else:
                conns = []
        else:
            conns = _resolve_authorized_databases(db, current_user, tenant_id)
            if allowed_database_ids is not None:
                allowed_id_set = set(allowed_database_ids)
                conns = [c for c in conns if c.id in allowed_id_set]
        authorized_db_ids = {c.id for c in conns}
        effective_preferred_db_id = (
            preferred_database_id
            if (preferred_database_id is None or preferred_database_id in authorized_db_ids)
            else None
        )
        db_list_summary = ", ".join(f"{c.id}:{c.name}({c.db_type})" for c in conns)

        effective_budget_guard = (
            budget_guard
            if budget_guard is not None
            else (lambda: _default_budget_guard(db, tenant_id))
        )

        finished_cleanly = False
        finish_rejected_once = False
        parse_retry_used = False
        validation_retry_used = False
        for step_num in range(1, self.max_steps + 1):
            if cancel_event is not None and cancel_event.is_set():
                truncated = True
                truncation_reason = "cancelled"
                break
            if time.monotonic() >= deadline_ts:
                truncated = True
                truncation_reason = "deadline_exceeded"
                break
            if not effective_budget_guard():
                truncated = True
                truncation_reason = "quota_budget_exhausted"
                break

            planner_prompt = self._build_planner_prompt(
                query=query,
                db_list_summary=db_list_summary,
                history_text=history_text,
                structured_context_text=structured_context_text,
                observations=observations,
                step_num=step_num,
                allowed_tools=allowed_tools,
            )

            try:
                raw_plan = llm_gateway.generate_sync(
                    prompt=planner_prompt,
                    tenant_id=tenant_id,
                    user=current_user,
                    purpose="hybrid_react",
                    deadline=deadline_ts,
                )
            except Exception as exc:
                logger.warning("Hybrid planner call failed on step %s: %s", step_num, type(exc).__name__)
                truncated = True
                truncation_reason = f"planner_error:{type(exc).__name__}"
                break

            action_obj = _parse_planner_action(raw_plan or "")
            if action_obj is None:
                if not parse_retry_used and step_num < self.max_steps:
                    parse_retry_used = True
                    observations.append(
                        f"Step {step_num} (planner): Your previous output was not a valid JSON object. "
                        "Respond with ONE valid JSON object only."
                    )
                    continue
                truncated = True
                truncation_reason = "planner_malformed_json"
                break

            action = str(action_obj.get("action") or "").strip().lower()
            if action == "finish":
                if (
                    step_num == 1
                    and not retrieved_chunks
                    and not sql_results
                    and not finish_rejected_once
                    and step_num < self.max_steps
                ):
                    finish_rejected_once = True
                    observations.append(
                        f"Step {step_num} (finish): Cannot finish before collecting evidence. "
                        "Call an available tool to retrieve verified data first."
                    )
                    continue
                finished_cleanly = True
                break

            tool_name = str(action_obj.get("tool") or "").strip()
            raw_args = action_obj.get("args") or {}
            if not isinstance(raw_args, dict):
                if not validation_retry_used and step_num < self.max_steps:
                    validation_retry_used = True
                    observations.append(
                        f"Step {step_num} ({tool_name}): Tool 'args' must be a JSON object. Retry with valid args."
                    )
                    continue
                truncated = True
                truncation_reason = "invalid_tool_args"
                break

            if tool_name not in allowed_tools:
                blocked_summary = (
                    f"Tool '{tool_name}' is not permitted for source_preference='{source_preference or 'auto'}'."
                )
                steps.append(
                    HybridAgentStep(
                        step=step_num,
                        tool=tool_name,
                        status="blocked",
                        summary=blocked_summary,
                        duration_ms=0.0,
                        args=raw_args,
                    )
                )
                observations.append(f"Step {step_num} ({tool_name}): {blocked_summary}")
                _emit_step_event(
                    on_step,
                    {
                        "step": step_num,
                        "tool": tool_name,
                        "status": "blocked",
                        "summary": blocked_summary,
                        "duration_ms": 0.0,
                        "args": raw_args,
                    },
                )
                continue

            coerced_args = _coerce_tool_args(tool_name, raw_args, conns)
            try:
                if tool_name == "search_knowledge_base":
                    parsed_args = SearchKnowledgeBaseArgs(**coerced_args)
                elif tool_name == "query_structured_source":
                    parsed_args = QueryStructuredSourceArgs(**coerced_args)
                elif tool_name == "lookup_glossary_and_joins":
                    parsed_args = LookupGlossaryAndJoinsArgs(**coerced_args)
                elif tool_name == "check_column_enum_values":
                    parsed_args = CheckColumnEnumValuesArgs(**coerced_args)
                else:
                    truncated = True
                    truncation_reason = f"unknown_tool:{tool_name}"
                    break
            except ValidationError:
                if not validation_retry_used and step_num < self.max_steps:
                    validation_retry_used = True
                    observations.append(
                        f"Step {step_num} ({tool_name}): Invalid arguments for {tool_name}. "
                        "Provide all required typed fields as a valid JSON object."
                    )
                    continue
                truncated = True
                truncation_reason = f"invalid_args:{tool_name}"
                break

            args_dict = parsed_args.model_dump()
            canon_key = _canonical_tool_key(tool_name, args_dict)
            if canon_key in seen_tool_keys:
                dup_summary = (
                    f"Duplicate tool call blocked for {tool_name}; "
                    "choose different arguments, another tool, or 'finish'."
                )
                steps.append(
                    HybridAgentStep(
                        step=step_num,
                        tool=tool_name,
                        status="duplicate_blocked",
                        summary=dup_summary,
                        duration_ms=0.0,
                        args=args_dict,
                    )
                )
                observations.append(f"Step {step_num} ({tool_name}): {dup_summary}")
                _emit_step_event(
                    on_step,
                    {
                        "step": step_num,
                        "tool": tool_name,
                        "status": "duplicate_blocked",
                        "summary": dup_summary,
                        "duration_ms": 0.0,
                        "args": args_dict,
                    },
                )
                continue

            if tool_name in (
                "query_structured_source",
                "lookup_glossary_and_joins",
                "check_column_enum_values",
            ):
                requested_db_id = getattr(parsed_args, "database_id", None)
                if requested_db_id is not None and requested_db_id not in authorized_db_ids:
                    blocked_summary = (
                        f"Access to database_id={requested_db_id} is not permitted for your account."
                    )
                    steps.append(
                        HybridAgentStep(
                            step=step_num,
                            tool=tool_name,
                            status="blocked",
                            summary=blocked_summary,
                            duration_ms=0.0,
                            args=args_dict,
                        )
                    )
                    observations.append(f"Step {step_num} ({tool_name}): {blocked_summary}")
                    _emit_step_event(
                        on_step,
                        {
                            "step": step_num,
                            "tool": tool_name,
                            "status": "blocked",
                            "summary": blocked_summary,
                            "duration_ms": 0.0,
                            "args": args_dict,
                        },
                    )
                    continue

            if cancel_event is not None and cancel_event.is_set():
                truncated = True
                truncation_reason = "cancelled"
                break

            _emit_step_event(
                on_step,
                {"step": step_num, "tool": tool_name, "status": "running", "args": args_dict},
            )

            t0 = time.monotonic()
            sql_query: Optional[str] = None
            doc_hits = 0
            row_count: Optional[int] = None
            step_status = "completed"

            try:
                if isinstance(parsed_args, SearchKnowledgeBaseArgs):
                    summary, doc_hits = self._exec_search_knowledge_base(
                        parsed_args,
                        tenant_id,
                        db,
                        retrieved_chunks,
                        seen_chunk_keys,
                        allowed_document_ids=allowed_document_ids,
                    )
                    observation = summary
                elif isinstance(parsed_args, QueryStructuredSourceArgs):
                    summary, observation, sql_query, row_count, sql_entry = self._exec_query_structured_source(
                        parsed_args,
                        step_num,
                        tenant_id,
                        db,
                        effective_preferred_db_id,
                        allowed_tables,
                        history_text,
                        structured_context_text,
                        sql_results,
                        structured_evidence_chunks,
                        authorized_db_ids=authorized_db_ids,
                        deadline_ts=deadline_ts,
                    )
                    if sql_entry is not None:
                        last_sql_response = sql_entry
                elif isinstance(parsed_args, LookupGlossaryAndJoinsArgs):
                    summary = self._exec_lookup_glossary_and_joins(
                        parsed_args,
                        tenant_id,
                        db,
                        effective_preferred_db_id,
                        glossary_notes,
                        authorized_db_ids=authorized_db_ids,
                    )
                    observation = summary
                else:
                    summary = self._exec_check_column_enum_values(
                        parsed_args,
                        tenant_id,
                        db,
                        effective_preferred_db_id,
                        allowed_tables=allowed_tables,
                        authorized_db_ids=authorized_db_ids,
                    )
                    observation = summary
            except Exception as exc:
                step_status = "error"
                summary = f"Tool {tool_name} failed ({type(exc).__name__}): {exc}"
                observation = summary

            if step_status == "completed":
                seen_tool_keys.add(canon_key)

            duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
            step_record = HybridAgentStep(
                step=step_num,
                tool=tool_name,
                status=step_status,
                summary=summary,
                duration_ms=duration_ms,
                args=args_dict,
                sql_query=sql_query,
                doc_hits=doc_hits,
                row_count=row_count,
            )
            steps.append(step_record)
            observations.append(f"Step {step_num} ({tool_name}): {observation}")

            _emit_step_event(
                on_step,
                {
                    "step": step_num,
                    "tool": tool_name,
                    "status": step_status,
                    "summary": summary,
                    "duration_ms": duration_ms,
                    "args": args_dict,
                    "doc_hits": doc_hits,
                    "row_count": row_count,
                },
            )

        if not finished_cleanly and not truncated:
            truncated = True
            truncation_reason = "max_steps_reached"

        rag_context_text = ""
        citations: List[Any] = []
        if retrieved_chunks:
            rag_context_text, citations = build_grounded_rag_context(retrieved_chunks, db)

        synthesis_prompt = build_synthesis_prompt(
            query=query,
            rag_context_text=rag_context_text,
            sql_results=sql_results,
            glossary_notes=glossary_notes,
            history_text=history_text,
            structured_context_text=structured_context_text,
            truncated=truncated,
            truncation_reason=truncation_reason,
        )

        fallback_answer: Optional[str] = None
        if (truncated or len(steps) == 0) and not retrieved_chunks and not sql_results:
            fallback_answer = (
                "I could not complete multi-step evidence gathering for this question. "
                "Please rephrase or narrow your request to a specific document or database metric."
            )

        return HybridAgentResult(
            steps=steps,
            retrieved_chunks=retrieved_chunks,
            citations=citations,
            sql_results=sql_results,
            all_sql_results=list(sql_results),
            last_sql_response=last_sql_response,
            structured_evidence_chunks=structured_evidence_chunks,
            synthesis_prompt=synthesis_prompt,
            truncated=truncated,
            truncation_reason=truncation_reason,
            fallback_answer=fallback_answer,
        )

    def list_external_mcp_tools(self, db: Session, tenant_id: int) -> List[Dict[str, Any]]:
        """List tenant-approved external read-only MCP tools when MCP_CLIENT_TOOLS_ENABLED=true."""
        import os

        if os.getenv("MCP_CLIENT_TOOLS_ENABLED", "true").strip().lower() not in {"1", "true", "yes", "on"}:
            return []
        servers = (
            db.query(models.McpExternalServer)
            .filter(
                models.McpExternalServer.tenant_id == tenant_id,
                models.McpExternalServer.enabled.is_(True),
            )
            .order_by(models.McpExternalServer.id.asc())
            .all()
        )
        out: List[Dict[str, Any]] = []
        for srv in servers:
            for tool_name in srv.allowed_tools_json or []:
                out.append(
                    {
                        "server_id": srv.id,
                        "server_name": srv.name,
                        "tool_name": tool_name,
                    }
                )
        return out

    def call_external_mcp_tool(
        self,
        db: Session,
        *,
        tenant_id: int,
        server_id: int,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Dispatch a tenant-scoped external read-only MCP tool call with SSRF guards."""
        import os

        if os.getenv("MCP_CLIENT_TOOLS_ENABLED", "true").strip().lower() not in {"1", "true", "yes", "on"}:
            return {"ok": False, "error": "External MCP client tools are disabled."}
        srv = (
            db.query(models.McpExternalServer)
            .filter(
                models.McpExternalServer.id == server_id,
                models.McpExternalServer.tenant_id == tenant_id,
                models.McpExternalServer.enabled.is_(True),
            )
            .first()
        )
        if srv is None:
            return {"ok": False, "error": "Approved external MCP server not found for tenant."}
        from services.mcp_client_service import McpClientService
        from fastapi import HTTPException

        try:
            return McpClientService.invoke_tool(srv, tool_name, arguments or {})
        except HTTPException as exc:
            return {"ok": False, "error": str(exc.detail)}
