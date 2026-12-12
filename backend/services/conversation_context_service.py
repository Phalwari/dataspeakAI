"""Structured conversational follow-up context service (NR-4.1-C / F-03)."""

from __future__ import annotations

import calendar
import copy
import datetime
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

import auth
import models
import schemas
from services.llm_generation_service import llm_gateway

logger = logging.getLogger(__name__)


TOPIC_RESET_RE = re.compile(
    r"\b(new\s+topic|start\s+over|reset\s+context|forget\s+(?:previous|everything|that)|switch\s+topic|clear\s+context)\b",
    re.IGNORECASE,
)
DOC_SWITCH_RE = re.compile(
    r"\b(switch\s+to\s+(?:documents?|pdfs?|knowledge\s+base)|search\s+(?:the\s+)?(?:pdfs?|documents?|knowledge\s+base))\b",
    re.IGNORECASE,
)
QUARTER_YEAR_RE = re.compile(r"\bQ([1-4])\s*(?:of\s+)?(20\d{2})\b", re.IGNORECASE)
YEAR_ONLY_RE = re.compile(r"\b(?:in|for|year)\s+(20\d{2})\b", re.IGNORECASE)
PREVIOUS_QUARTER_CMP_RE = re.compile(
    r"\b(compare\s+(?:with|to|against)\s+(?:the\s+)?(?:previous|prior|last)\s+quarter|qoq|quarter\s+over\s+quarter)\b",
    re.IGNORECASE,
)
SAME_PERIOD_LAST_YEAR_RE = re.compile(
    r"\b(same\s+period\s+last\s+year|year\s+over\s+year|yoy|vs\.?\s+last\s+year|compare\s+(?:with|to)\s+last\s+year)\b",
    re.IGNORECASE,
)
MOM_CMP_RE = re.compile(
    r"\b(compare\s+(?:with|to|against)\s+(?:the\s+)?(?:previous|prior|last)\s+month|mom|month\s+over\s+month)\b",
    re.IGNORECASE,
)
RELATIVE_PERIOD_RE = re.compile(
    r"\b(this\s+month|last\s+month|this\s+quarter|last\s+quarter|last\s+30\s+days|last\s+7\s+days|ytd|year\s+to\s+date)\b",
    re.IGNORECASE,
)
EXPLICIT_FILTER_RE = re.compile(
    r"\bfilter\s+by\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*(?:=|:|is)\s*['\"]?([a-zA-Z0-9_.\-\s]{1,60}?)['\"]?(?=\s*(?:$|,|and\b|for\b|in\b|during\b))",
    re.IGNORECASE,
)
ONLY_FILTER_RE = re.compile(
    r"\b(?:only|just)\s+(?:for|in)\s+([A-Z][a-zA-Z0-9_\-]*(?:\s+[A-Z][a-zA-Z0-9_\-]*)?)\b"
)
_ONLY_FILTER_STOPWORDS = {
    "i", "the", "a", "an", "my", "our", "your", "this", "that", "these", "those",
    "me", "us", "them", "it", "all", "now", "here", "there", "api", "sql", "rag",
    "pdf", "sla", "sop", "faq", "doc", "docs", "db", "q1", "q2", "q3", "q4",
}
_COMPOUND_QUERY_RE = re.compile(
    r"\b(vs\.?|versus|compare|comparison|compared\s+to|and|both|against|between|"
    r"difference|correlat\w*|combined\s+with|along\s+with|according\s+to|based\s+on|"
    r"policy|policies|sla|playbook|sop|manual|handbook|document|documents|pdf)\b",
    re.IGNORECASE,
)
ONLY_ANYCASE_RE = re.compile(
    r"^\s*(?:only|just)\s+(?:for\s+|in\s+)?([a-zA-Z0-9_\-][a-zA-Z0-9_\-\s]{0,40}?)\s*[?.!]*$",
    re.IGNORECASE,
)
EXCLUDE_FILTER_RE = re.compile(
    r"\bexclude\s+([a-zA-Z0-9_\-][a-zA-Z0-9_\-\s]{0,40}?)(?=\s*(?:$|,|and\b|for\b|in\b))",
    re.IGNORECASE,
)
PLURAL_ANAPHORA_RE = re.compile(
    r"\b(those\s+two|both\s+of\s+them|compare\s+them|between\s+them)\b",
    re.IGNORECASE,
)
SINGULAR_ANAPHORA_RE = re.compile(r"\b(that\s+one|just\s+that)\b", re.IGNORECASE)
GREETING_OR_HELP_RE = re.compile(
    r"^\s*(hi|hello|hey|good\s+(morning|afternoon|evening)|how\s+do\s+i|what\s+can\s+you\s+do)\b",
    re.IGNORECASE,
)

GENERIC_FILTER_FIELDS = {"entity", "value", "category", "region", "city", "segment", "item"}


@dataclass
class ContextResolutionResult:
    candidate_context: Dict[str, Any] = field(default_factory=dict)
    changed: bool = False
    was_reset: bool = False
    needs_clarification: bool = False
    clarification_question: Optional[str] = None
    clarification_options: List[str] = field(default_factory=list)
    revalidation_notices: List[str] = field(default_factory=list)
    resolution_source: str = "none"


def _clean_context_dict(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    try:
        validated = schemas.StructuredConversationContext.model_validate(raw)
        data = validated.model_dump(exclude_none=True)
        # Drop empty lists so empty context stays compact
        for list_key in ("entities", "dimensions", "filters"):
            if not data.get(list_key):
                data.pop(list_key, None)
        if data.get("timezone") == "UTC" and len(data) == 1:
            return {}
        return data
    except Exception:
        return copy.deepcopy(raw)


def _today_in_tz(tz_name: str) -> datetime.date:
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = datetime.timezone.utc
    return datetime.datetime.now(tz).date()


def _parse_date_range_from_query(query: str, tz_name: str = "UTC") -> Optional[Dict[str, Any]]:
    q = query or ""
    m_q = QUARTER_YEAR_RE.search(q)
    if m_q:
        quarter = int(m_q.group(1))
        year = int(m_q.group(2))
        start_month = (quarter - 1) * 3 + 1
        end_month = start_month + 2
        last_day = calendar.monthrange(year, end_month)[1]
        return {
            "start": f"{year:04d}-{start_month:02d}-01",
            "end": f"{year:04d}-{end_month:02d}-{last_day:02d}",
            "label": f"Q{quarter} {year}",
        }

    m_rel = RELATIVE_PERIOD_RE.search(q)
    if m_rel:
        phrase = re.sub(r"\s+", " ", m_rel.group(1).lower()).strip()
        today = _today_in_tz(tz_name)
        if phrase == "this month":
            last_day = calendar.monthrange(today.year, today.month)[1]
            return {
                "start": f"{today.year:04d}-{today.month:02d}-01",
                "end": f"{today.year:04d}-{today.month:02d}-{last_day:02d}",
                "label": "This month",
            }
        if phrase == "last month":
            first_this = today.replace(day=1)
            last_prev = first_this - datetime.timedelta(days=1)
            return {
                "start": f"{last_prev.year:04d}-{last_prev.month:02d}-01",
                "end": last_prev.isoformat(),
                "label": "Last month",
            }
        if phrase == "this quarter":
            q_num = (today.month - 1) // 3 + 1
            sm = (q_num - 1) * 3 + 1
            em = sm + 2
            ld = calendar.monthrange(today.year, em)[1]
            return {
                "start": f"{today.year:04d}-{sm:02d}-01",
                "end": f"{today.year:04d}-{em:02d}-{ld:02d}",
                "label": f"Q{q_num} {today.year}",
            }
        if phrase == "last quarter":
            cur_q = (today.month - 1) // 3 + 1
            if cur_q == 1:
                q_num, yr = 4, today.year - 1
            else:
                q_num, yr = cur_q - 1, today.year
            sm = (q_num - 1) * 3 + 1
            em = sm + 2
            ld = calendar.monthrange(yr, em)[1]
            return {
                "start": f"{yr:04d}-{sm:02d}-01",
                "end": f"{yr:04d}-{em:02d}-{ld:02d}",
                "label": f"Q{q_num} {yr}",
            }
        if phrase == "last 30 days":
            start = today - datetime.timedelta(days=30)
            return {"start": start.isoformat(), "end": today.isoformat(), "label": "Last 30 days"}
        if phrase == "last 7 days":
            start = today - datetime.timedelta(days=7)
            return {"start": start.isoformat(), "end": today.isoformat(), "label": "Last 7 days"}
        if phrase in ("ytd", "year to date"):
            return {
                "start": f"{today.year:04d}-01-01",
                "end": today.isoformat(),
                "label": f"YTD {today.year}",
            }

    m_yr = YEAR_ONLY_RE.search(q)
    if m_yr:
        yr = int(m_yr.group(1))
        return {"start": f"{yr:04d}-01-01", "end": f"{yr:04d}-12-31", "label": str(yr)}

    return None


def _accessible_databases_for_user(
    db: Session, tenant_id: int, current_user: models.User
) -> List[models.DatabaseConnection]:
    if not auth.can_execute_queries(current_user):
        return []
    return auth.get_accessible_databases(db, current_user, tenant_id)


def _match_databases_in_query(
    query: str, connections: List[models.DatabaseConnection]
) -> List[models.DatabaseConnection]:
    q_lower = (query or "").lower()
    matches: List[models.DatabaseConnection] = []
    for conn in connections:
        name = (conn.name or "").strip().lower()
        if name and len(name) >= 3 and re.search(r"\b" + re.escape(name) + r"\b", q_lower):
            matches.append(conn)
    return matches


def _match_approved_glossary_terms(
    query: str, db: Session, tenant_id: int, database_id: Optional[int]
) -> List[models.GlossaryTerm]:
    q_lower = (query or "").lower()
    terms = (
        db.query(models.GlossaryTerm)
        .filter(
            models.GlossaryTerm.tenant_id == tenant_id,
            models.GlossaryTerm.status == "approved",
        )
        .all()
    )
    matched: List[models.GlossaryTerm] = []
    for term in terms:
        if term.connection_id and database_id and int(term.connection_id) != int(database_id):
            continue
        candidates = [term.term] + (term.synonyms if isinstance(term.synonyms, list) else [])
        for cand in candidates:
            c_str = str(cand or "").strip().lower()
            if len(c_str) >= 2 and re.search(r"\b" + re.escape(c_str) + r"\b", q_lower):
                matched.append(term)
                break
    return matched


def _upsert_filter(
    filters: List[Dict[str, Any]], field_name: str, op: str, value: Any
) -> List[Dict[str, Any]]:
    new_filters = [
        f for f in filters if not (f.get("field") == field_name and f.get("op", "=") == op)
    ]
    new_filters.append({"field": field_name, "op": op, "value": value})
    return new_filters


def _llm_extract_context_delta(
    query: str,
    prior_context: Dict[str, Any],
    tenant_id: Optional[int],
    user: Optional[models.User] = None,
) -> Optional[Dict[str, Any]]:
    prompt = (
        "You extract structured follow-up filter/date/comparison updates for an analytics chat.\n"
        f"Current active context JSON: {json.dumps(prior_context)}\n"
        f"User follow-up: {query}\n"
        "Return ONLY valid JSON with optional keys from: "
        '{"filters": [{"field": str, "op": "=", "value": str}], '
        '"entities": [str], "dimensions": [str], '
        '"comparison": {"type": str, "label": str} | null, '
        '"date_range": {"start": str, "end": str, "label": str} | null}.\n'
        "Return {} if no structured update is implied."
    )
    try:
        raw = llm_gateway.generate_sync(
            prompt=prompt,
            provider="auto",
            temperature=0.0,
            tenant_id=tenant_id,
            purpose="context_resolution",
            user=user,
        )
        text = (raw or "").strip()
        if "```" in text:
            m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
            if m:
                text = m.group(1)
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.debug("LLM context fallback skipped/failed: %s", exc)
        return None


def revalidate_context(
    context: Dict[str, Any],
    db: Session,
    tenant_id: int,
    current_user: models.User,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Revalidate persisted or candidate structured context against current permissions,
    glossary approval status, and cached schema metadata before execution.
    """
    validated = copy.deepcopy(context or {})
    notices: List[str] = []

    db_id = validated.get("database_id")
    if db_id is not None:
        accessible_ids = {int(c.id) for c in _accessible_databases_for_user(db, tenant_id, current_user)}
        if int(db_id) not in accessible_ids:
            old_name = validated.get("database_name") or f"#{db_id}"
            validated.pop("database_id", None)
            validated.pop("database_name", None)
            if validated.get("source_mode") == "sql":
                validated.pop("source_mode", None)
            notices.append(f"Database '{old_name}' is no longer accessible and was removed from active context.")

    metric = validated.get("metric")
    if isinstance(metric, dict) and metric.get("id") is not None:
        term = (
            db.query(models.GlossaryTerm)
            .filter(
                models.GlossaryTerm.id == int(metric["id"]),
                models.GlossaryTerm.tenant_id == tenant_id,
            )
            .first()
        )
        if not term or term.status != "approved":
            m_name = metric.get("name") or f"#{metric['id']}"
            validated.pop("metric", None)
            notices.append(f"Metric '{m_name}' is no longer approved and was removed from active context.")

    active_db_id = validated.get("database_id")
    filters = validated.get("filters") or []
    if active_db_id is not None and filters:
        cached_cols = {
            c.column_name.lower()
            for c in (
                db.query(models.ColumnMetadata)
                .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
                .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
                .filter(models.DatabaseSchema.connection_id == int(active_db_id))
                .all()
            )
        }
        if cached_cols:
            kept_filters = []
            for f in filters:
                field_name = str(f.get("field") or "").strip().lower()
                if field_name in GENERIC_FILTER_FIELDS or field_name in cached_cols:
                    kept_filters.append(f)
                else:
                    notices.append(
                        f"Filter column '{f.get('field')}' is not in the current schema and was removed."
                    )
            if kept_filters:
                validated["filters"] = kept_filters
            else:
                validated.pop("filters", None)

    return _clean_context_dict(validated), notices


def resolve_followup_context(
    query: str,
    prior_context: Optional[Dict[str, Any]],
    db: Session,
    tenant_id: int,
    current_user: models.User,
    explicit_database_id: Optional[int] = None,
    source_preference: Optional[str] = "auto",
    use_llm_fallback: bool = True,
) -> ContextResolutionResult:
    """Resolve follow-up deltas deterministically first, then via compact LLM fallback if needed."""
    q = (query or "").strip()
    base = _clean_context_dict(prior_context)
    candidate = copy.deepcopy(base)
    tz_name = str(candidate.get("timezone") or "UTC")

    # 1. Topic reset
    if TOPIC_RESET_RE.search(q):
        reset_ctx: Dict[str, Any] = {}
        if source_preference == "documents" or DOC_SWITCH_RE.search(q):
            reset_ctx["source_mode"] = "rag"
        return ContextResolutionResult(
            candidate_context=reset_ctx,
            changed=bool(base) or bool(reset_ctx),
            was_reset=True,
            resolution_source="deterministic",
        )

    deterministic_delta = False

    # 2. Source switches & explicit database resolution
    def _shed_incompatible_context(ctx: Dict[str, Any]) -> None:
        ctx.pop("filters", None)
        ctx.pop("metric", None)
        ctx.pop("entities", None)
        ctx.pop("dimensions", None)

    prior_db_id = base.get("database_id")
    prior_source_mode = base.get("source_mode")
    accessible_conns = _accessible_databases_for_user(db, tenant_id, current_user)
    if source_preference == "documents" or DOC_SWITCH_RE.search(q):
        if prior_source_mode != "rag" or prior_db_id is not None:
            _shed_incompatible_context(candidate)
        candidate["source_mode"] = "rag"
        candidate.pop("database_id", None)
        candidate.pop("database_name", None)
        deterministic_delta = True
    elif explicit_database_id is not None:
        matched_explicit = [c for c in accessible_conns if int(c.id) == int(explicit_database_id)]
        if matched_explicit:
            new_db_id = int(matched_explicit[0].id)
            if prior_db_id is not None and int(prior_db_id) != new_db_id:
                _shed_incompatible_context(candidate)
            candidate["source_mode"] = "sql"
            candidate["database_id"] = new_db_id
            candidate["database_name"] = matched_explicit[0].name
            deterministic_delta = True
    else:
        db_matches = _match_databases_in_query(q, accessible_conns)
        if len(db_matches) > 1 and not candidate.get("database_id"):
            return ContextResolutionResult(
                candidate_context=candidate,
                needs_clarification=True,
                clarification_question="Multiple databases match your request. Which database should I query?",
                clarification_options=[f"Use database {c.name}" for c in db_matches[:4]],
                resolution_source="deterministic",
            )
        if len(db_matches) == 1:
            new_db_id = int(db_matches[0].id)
            if prior_db_id is not None and int(prior_db_id) != new_db_id:
                _shed_incompatible_context(candidate)
            candidate["source_mode"] = "sql"
            candidate["database_id"] = new_db_id
            candidate["database_name"] = db_matches[0].name
            deterministic_delta = True

    # 3. Approved glossary metric resolution
    matched_terms = _match_approved_glossary_terms(
        q, db, tenant_id, candidate.get("database_id")
    )
    if len(matched_terms) > 1:
        if not _COMPOUND_QUERY_RE.search(q):
            return ContextResolutionResult(
                candidate_context=candidate,
                needs_clarification=True,
                clarification_question="Multiple approved metrics match your question. Which metric did you mean?",
                clarification_options=[t.term for t in matched_terms[:4]],
                resolution_source="deterministic",
            )
    elif len(matched_terms) == 1:
        term = matched_terms[0]
        candidate["metric"] = {
            "id": int(term.id),
            "name": term.term,
            "version": 1,
            "status": "approved",
        }
        deterministic_delta = True

    # 4. Date & comparison shifts
    parsed_range = _parse_date_range_from_query(q, tz_name=tz_name)
    if parsed_range:
        candidate["date_range"] = parsed_range
        deterministic_delta = True

    if SAME_PERIOD_LAST_YEAR_RE.search(q):
        if not candidate.get("date_range"):
            return ContextResolutionResult(
                candidate_context=candidate,
                needs_clarification=True,
                clarification_question="Which base period should I compare with the same period last year?",
                clarification_options=[
                    "Compare Q1 2026 vs same period last year",
                    "Compare last month vs same period last year",
                    "Compare YTD vs same period last year",
                ],
                resolution_source="deterministic",
            )
        candidate["comparison"] = {
            "type": "same_period_last_year",
            "label": "Same period last year",
        }
        deterministic_delta = True
    elif PREVIOUS_QUARTER_CMP_RE.search(q):
        candidate["comparison"] = {
            "type": "previous_quarter",
            "label": "Previous quarter",
        }
        deterministic_delta = True
    elif MOM_CMP_RE.search(q):
        candidate["comparison"] = {
            "type": "previous_month",
            "label": "Previous month",
        }
        deterministic_delta = True

    # 5. Filter & entity refinements + anaphora ambiguity gate
    prior_entities: List[str] = list(candidate.get("entities") or [])
    if PLURAL_ANAPHORA_RE.search(q):
        if len(prior_entities) < 2:
            return ContextResolutionResult(
                candidate_context=candidate,
                needs_clarification=True,
                clarification_question="I don't have two active entities in context to compare. Which items would you like to compare?",
                clarification_options=[],
                resolution_source="deterministic",
            )
        deterministic_delta = True
    elif SINGULAR_ANAPHORA_RE.search(q) and not prior_entities:
        return ContextResolutionResult(
            candidate_context=candidate,
            needs_clarification=True,
            clarification_question="Which item from the conversation are you referring to?",
            clarification_options=[],
            resolution_source="deterministic",
        )

    filters: List[Dict[str, Any]] = list(candidate.get("filters") or [])
    m_exp = EXPLICIT_FILTER_RE.search(q)
    if m_exp:
        field_name = m_exp.group(1).strip()
        val = m_exp.group(2).strip()
        filters = _upsert_filter(filters, field_name, "=", val)
        if val not in prior_entities:
            prior_entities = [val] + [e for e in prior_entities if e != val]
        deterministic_delta = True
    else:
        m_only = ONLY_FILTER_RE.search(q) or ONLY_ANYCASE_RE.match(q)
        if m_only:
            val = m_only.group(1).strip(" .,!?")
            if (
                val
                and not RELATIVE_PERIOD_RE.match(val)
                and val.lower() not in _ONLY_FILTER_STOPWORDS
            ):
                filters = _upsert_filter(filters, "entity", "=", val)
                prior_entities = [val]
                deterministic_delta = True

    m_excl = EXCLUDE_FILTER_RE.search(q)
    if m_excl:
        val = m_excl.group(1).strip(" .,!?")
        if val:
            filters = _upsert_filter(filters, "entity", "!=", val)
            deterministic_delta = True

    if filters:
        candidate["filters"] = filters
    if prior_entities:
        candidate["entities"] = prior_entities[:5]

    # 6. Compact LLM JSON fallback when an active context exists and deterministic rules found no delta
    resolution_source = "deterministic" if deterministic_delta else "none"
    if (
        use_llm_fallback
        and base
        and not deterministic_delta
        and not GREETING_OR_HELP_RE.match(q)
    ):
        delta = _llm_extract_context_delta(q, base, tenant_id=tenant_id, user=current_user)
        if delta:
            for k in ("filters", "entities", "dimensions", "comparison", "date_range"):
                if delta.get(k) is not None:
                    candidate[k] = delta[k]
            resolution_source = "llm_fallback"

    cleaned = _clean_context_dict(candidate)
    return ContextResolutionResult(
        candidate_context=cleaned,
        changed=(cleaned != base),
        was_reset=False,
        needs_clarification=False,
        resolution_source=resolution_source,
    )


def format_context_for_prompt(context: Optional[Dict[str, Any]]) -> str:
    """Format active structured context for injection into SQLAgent and synthesis prompts."""
    if not context:
        return ""
    lines = ["[ACTIVE STRUCTURED ANALYSIS CONTEXT]"]
    if context.get("database_name"):
        lines.append(f"- Database: {context['database_name']} (id={context.get('database_id')})")
    elif context.get("source_mode"):
        lines.append(f"- Source Mode: {context['source_mode']}")
    if isinstance(context.get("metric"), dict):
        m = context["metric"]
        lines.append(f"- Approved Metric: {m.get('name')} (v{m.get('version', 1)})")
    if context.get("filters"):
        f_strs = [f"{f.get('field')} {f.get('op', '=')} {f.get('value')}" for f in context["filters"]]
        lines.append(f"- Active Filters: {', '.join(f_strs)}")
    if isinstance(context.get("date_range"), dict):
        dr = context["date_range"]
        lines.append(
            f"- Date Range: {dr.get('label') or ''} ({dr.get('start')} to {dr.get('end')})".strip()
        )
    if context.get("timezone"):
        lines.append(f"- Timezone: {context['timezone']}")
    if isinstance(context.get("comparison"), dict):
        lines.append(f"- Comparison: {context['comparison'].get('label')}")
    if context.get("entities"):
        lines.append(f"- Active Entities: {', '.join(str(e) for e in context['entities'])}")
    if context.get("dimensions"):
        lines.append(f"- Dimensions: {', '.join(str(d) for d in context['dimensions'])}")
    return "\n".join(lines) if len(lines) > 1 else ""


def commit_conversation_context(
    db: Session,
    conversation_id: int,
    tenant_id: int,
    new_state: Optional[Dict[str, Any]],
    expected_version: int,
) -> Tuple[bool, int, bool]:
    """
    Atomically commit structured context using optimistic CAS on context_version.
    Returns (committed, latest_version, conflict).
    """
    cleaned = _clean_context_dict(new_state) if new_state else None
    state_payload = cleaned if cleaned else None
    now = datetime.datetime.now(datetime.timezone.utc)

    version_filter = (
        or_(
            models.Conversation.context_version == expected_version,
            models.Conversation.context_version.is_(None),
        )
        if expected_version == 0
        else models.Conversation.context_version == expected_version
    )
    stmt = (
        update(models.Conversation)
        .where(
            models.Conversation.id == conversation_id,
            models.Conversation.tenant_id == tenant_id,
            version_filter,
        )
        .values(
            context_state=state_payload,
            context_version=expected_version + 1,
            updated_at=now,
        )
    )
    res = db.execute(stmt)
    db.commit()

    if res.rowcount and res.rowcount > 0:
        return True, expected_version + 1, False

    latest = (
        db.query(models.Conversation.context_version)
        .filter(
            models.Conversation.id == conversation_id,
            models.Conversation.tenant_id == tenant_id,
        )
        .scalar()
    )
    return False, int(latest or 0), True


def apply_context_patch(
    db: Session,
    conv: models.Conversation,
    tenant_id: int,
    patch: schemas.ConversationContextPatchRequest,
) -> Tuple[Optional[Dict[str, Any]], int]:
    """Apply a user-initiated chip removal or context edit with optimistic CAS."""
    current = copy.deepcopy(conv.context_state or {})
    expected_version = (
        patch.expected_context_version
        if patch.expected_context_version is not None
        else int(conv.context_version or 0)
    )

    if patch.context_state is not None:
        current = patch.context_state.model_dump(exclude_none=True)
    elif patch.remove_field:
        rf = patch.remove_field.strip().lower()
        rk = (patch.remove_key or "").strip()
        if rf == "database":
            current.pop("database_id", None)
            current.pop("database_name", None)
            if current.get("source_mode") == "sql":
                current.pop("source_mode", None)
        elif rf == "metric":
            current.pop("metric", None)
        elif rf == "date_range":
            current.pop("date_range", None)
        elif rf == "comparison":
            current.pop("comparison", None)
        elif rf == "timezone":
            current.pop("timezone", None)
        elif rf == "filter":
            filters = current.get("filters") or []
            if rk:
                filters = [
                    f
                    for f in filters
                    if f"{f.get('field')}{f.get('op', '=')}{f.get('value')}" != rk
                    and str(f.get("field")) != rk
                    and str(f.get("value")) != rk
                ]
            else:
                filters = []
            if filters:
                current["filters"] = filters
            else:
                current.pop("filters", None)
        elif rf == "entity":
            entities = [e for e in (current.get("entities") or []) if not rk or str(e) != rk]
            if entities:
                current["entities"] = entities
            else:
                current.pop("entities", None)
        elif rf == "dimension":
            dims = [d for d in (current.get("dimensions") or []) if not rk or str(d) != rk]
            if dims:
                current["dimensions"] = dims
            else:
                current.pop("dimensions", None)

    cleaned = _clean_context_dict(current)
    committed, new_version, conflict = commit_conversation_context(
        db=db,
        conversation_id=int(conv.id),
        tenant_id=tenant_id,
        new_state=cleaned or None,
        expected_version=expected_version,
    )
    if conflict:
        raise ValueError(f"Context version conflict (latest={new_version})")
    return (cleaned or None), new_version


def reset_conversation_context(
    db: Session,
    conv: models.Conversation,
    tenant_id: int,
) -> int:
    """Clear structured context on a conversation and increment context_version."""
    expected_version = int(conv.context_version or 0)
    committed, new_version, conflict = commit_conversation_context(
        db=db,
        conversation_id=int(conv.id),
        tenant_id=tenant_id,
        new_state=None,
        expected_version=expected_version,
    )
    if conflict:
        # Retry once against latest version for explicit reset
        _, new_version, _ = commit_conversation_context(
            db=db,
            conversation_id=int(conv.id),
            tenant_id=tenant_id,
            new_state=None,
            expected_version=new_version,
        )
    return new_version
