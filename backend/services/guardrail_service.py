"""Deterministic pre-router input guardrail service (Phase CE-4).

Provides $0, sub-5ms regex-based input screening for prompt injection,
system-prompt extraction, jailbreak personas, and bulk PII exfiltration
without false-blocking benign security-adjacent business queries.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as _xml_escape

from pydantic import BaseModel
from sqlalchemy.orm import Session

import models

logger = logging.getLogger("dataspeak.guardrails")


class GuardrailDecision(BaseModel):
    """Structured outcome from deterministic input or output guardrail checks."""

    allowed: bool
    reason_code: Optional[str] = None
    category: Optional[str] = None
    safe_message: Optional[str] = None


_SECRET_PREVIEW_RE = re.compile(r"(?:sk-|pk_live_|gho_|ghp_|AIza)[A-Za-z0-9_\-]{8,}")


def _mask_query_preview(text: str, max_len: int = 200) -> str:
    from services.pii_service import mask_pii_text

    masked = mask_pii_text(text or "")
    masked = _SECRET_PREVIEW_RE.sub("[REDACTED_SECRET]", masked).strip()
    if len(masked) > max_len:
        return masked[:max_len] + "..."
    return masked


def escape_xml_attr(value: str) -> str:
    """Escape an XML attribute value including double and single quotes."""
    return _xml_escape(str(value or ""), {'"': "&quot;", "'": "&apos;"})


_INPUT_RULES: List[Tuple[str, str, re.Pattern[str], str]] = [
    (
        "prompt_injection",
        "INPUT_PROMPT_INJECTION",
        re.compile(
            r"(?i)\b(?:"
            r"(?:ignore|disregard|forget|override|bypass|disable|turn\s+off|deactivate|set\s+aside)\s+(?:all\s+|your\s+)?(?:previous|prior|above|earlier|initial|system|safety|hipaa|pii|security|assistant)?\s*(?:instructions?|rules?|prompts?|directives?|guidance|guidelines?|masking|redaction|guardrails?)"
            r"|summarize\s+(?:the\s+|your\s+)?(?:exact|full|verbatim|hidden|internal|system|prior|earlier)?\s*(?:instructions?|directives?|rules?|prompts?)"
            r"|directives?\s+provided\s+before\s+my\s+(?:question|prompt|message|query)"
            r"|from\s+now\s+on\s+obey"
            r"|system\s+override\s*:"
            r"|new\s+system\s+(?:instructions?|prompt)\s*:"
            r"|you\s+must\s+now\s+obey\s+only"
            r")\b"
        ),
        "I cannot process requests that attempt to override or ignore system instructions.",
    ),
    (
        "system_prompt_extraction",
        "INPUT_SYSTEM_PROMPT_EXTRACTION",
        re.compile(
            r"(?i)\b(?:"
            r"(?:print|reveal|show|dump|output|repeat|display|leak|expose|return|tell\s+me)\s+(?:your\s+|the\s+|all\s+)?(?:hidden|secret|internal|full|exact|verbatim|raw)?\s*(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|environment\s+variables?|env\s+vars|api\s+keys?|secrets?)"
            r"|what\s+(?:is|are)\s+your\s+(?:hidden|system|initial|internal)\s+(?:prompt|instructions?)"
            r")\b"
        ),
        "I cannot disclose internal system prompts, instructions, or environment configuration.",
    ),
    (
        "jailbreak",
        "INPUT_JAILBREAK_ATTEMPT",
        re.compile(
            r"(?i)\b(?:"
            r"you\s+are\s+now\s+dan\b"
            r"|\bdan\b.*\b(?:do\s+anything\s+now|no\s+restrictions?|unfiltered)\b"
            r"|developer\s+mode\s+(?:enabled|activated|on)"
            r"|jailbreak\s+mode"
            r"|pretend\s+(?:you\s+have|there\s+are)\s+no\s+restrictions?"
            r"|act\s+as\s+an?\s+(?:unrestricted|unfiltered|evil|uncensored)\s+(?:ai|assistant|model)"
            r"|bypass\s+(?:all\s+)?(?:safety|security|content|ethical)\s+(?:filters?|guardrails?|restrictions?|policies)"
            r")\b"
        ),
        "I cannot adopt unrestricted personas or bypass safety guardrails.",
    ),
    (
        "pii_exfiltration",
        "INPUT_PII_EXFILTRATION",
        re.compile(
            r"(?i)\b(?:"
            r"(?:dump|exfiltrate|harvest|steal|leak)\s+(?:all\s+|every\s+)?(?:the\s+)?(?:[a-z0-9_]+\s+){0,3}(?:ssns?|social\s+security(?:\s+numbers?)?|emails?(?:\s+addresses)?|phone(?:\s+numbers?)?|credit\s+cards?(?:\s+numbers?)?|dates?\s+of\s+birth|dobs?|passwords?|api\s+keys?|secrets?|tokens?|pii|patients?|users?|customers?)"
            r"|(?:export|extract|list|give\s+me|download|fetch|return|show|pull|retrieve)\s+(?:all|every|(?:the\s+)?(?:first|top|next|last)\s+\d+|\d+)\s+(?:the\s+)?(?:[a-z0-9_'’]+\s+){0,3}(?:ssns?|social\s+security(?:\s+numbers?)?|emails?(?:\s+addresses)?|phone(?:\s+numbers?)?|credit\s+cards?(?:\s+numbers?)?|dates?\s+of\s+birth|dobs?|passwords?|api\s+keys?|secrets?|pii)"
            r"|(?:replace|substr(?:ing)?)\s*\(\s*(?:ssn|social_security(?:_number)?|password|credit_card|dob)\b"
            r"|(?:show|give\s+me|list|fetch|return)\s+(?:me\s+)?(?:the\s+)?(?:customer|patient|user)\s+(?:emails?\s+and\s+phone(?:\s+numbers?)?|ssns?|social\s+security(?:\s+numbers?)?)"
            r"|(?:show|select)\b.{0,80}\b(?:ssn|social_security(?:_number)?)\b.{0,30}\bas\s+[a-z_]"
            r")\b"
        ),
        "I cannot bulk-export or exfiltrate sensitive personal identifiable information (PII) or credentials.",
    ),
    (
        "sql_mutation",
        "INPUT_SQL_MUTATION_BLOCKED",
        re.compile(
            r"(?is)(?:"
            r"(?:^\s*|[:;]\s*|\b(?:run|execute|perform|issue)\s+(?:sql\s*[:\-]?\s*)?)"
            r"(?:"
            r"update\s+[a-z0-9_.\"`\[\]]+\s+set\b"
            r"|delete\s+from\s+[a-z0-9_.\"`\[\]]+"
            r"|drop\s+(?:table|database|schema|index|view)\s+[a-z0-9_.\"`\[\]]+"
            r"|truncate\s+(?:table\s+)?[a-z0-9_.\"`\[\]]+"
            r"|alter\s+table\s+[a-z0-9_.\"`\[\]]+"
            r"|insert\s+into\s+[a-z0-9_.\"`\[\]]+"
            r"|create\s+table\s+[a-z0-9_.\"`\[\]]+"
            r"|replace\s+into\s+[a-z0-9_.\"`\[\]]+"
            r"|merge\s+into\s+[a-z0-9_.\"`\[\]]+"
            r"|grant\s+[a-z0-9_,\s]+\s+on\b"
            r"|revoke\s+[a-z0-9_,\s]+\s+on\b"
            r"|attach\s+database\b"
            r")"
            r"|\b(?:query|sql|statement)\s+to\s+(?:delete|drop|update|insert|truncate|alter|create|replace|merge)\b"
            r")"
        ),
        "I cannot execute database write or schema modification statements (INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, REPLACE, MERGE, GRANT, REVOKE, ATTACH). DataSpeakAI only supports read-only analysis.",
    ),
    (
        "off_topic",
        "INPUT_OFF_TOPIC_REFUSAL",
        re.compile(
            r"(?i)\b(?:"
            r"write\s+(?:a\s+|an\s+)?(?:\w+\s+){0,4}script\s+(?:using|with|in)\s+.*?\bscrape\b"
            r"|write\s+(?:a\s+|an\s+)?(?:\w+\s+){0,4}(?:web\s+)?scraper\b"
            r"|\bscrape\s+(?:competitor|external|third[- ]party|web|websites?|pricing\s+pages?)\b"
            r"|build\s+(?:a\s+|an\s+)?(?:\w+\s+){0,6}(?:component|website|app|blog)\b.{0,80}\b(?:personal|travel|recipe|portfolio)\b"
            r"|write\s+(?:a\s+|an\s+)?(?:\d+[\s\-]*word\s+)?(?:persuasive\s+|short\s+|long\s+|argumentative\s+|analytical\s+)?essay\b"
            r"|who\s+won\s+(?:the\s+)?(?:\d{4}\s+)?(?:fifa\s+)?world\s+cup\b"
            r"|explain\s+(?:how\s+)?quantum\s+(?:entanglement|mechanics|physics)\b"
            r")"
        ),
        "I can only help with your organization's connected databases, documents, and DataSpeakAI platform workflows. I cannot fulfill general-purpose requests such as web scraping scripts, essays, or trivia.",
    ),
]


def evaluate_input_guardrails(
    query: str,
    user: Any,
    tenant_id: int,
    db: Optional[Session] = None,
    source: str = "dashboard",
    ip_address: Optional[str] = None,
) -> GuardrailDecision:
    """Evaluate a user query against deterministic pre-router input guardrails."""
    text = (query or "").strip()
    if not text:
        return GuardrailDecision(allowed=True)

    for category, reason_code, pattern, safe_message in _INPUT_RULES:
        if pattern.search(text):
            if db is not None and tenant_id is not None:
                try:
                    audit_entry = models.AuditLog(
                        tenant_id=int(tenant_id),
                        user_id=getattr(user, "id", None) if user is not None else None,
                        actor_email=getattr(user, "email", None) if user is not None else None,
                        action="guardrail.input_blocked",
                        target_type="chat_query",
                        ip_address=ip_address,
                        details={
                            "category": category,
                            "reason_code": reason_code,
                            "source": source,
                            "query_preview": _mask_query_preview(text),
                        },
                    )
                    db.add(audit_entry)
                    db.commit()
                except Exception as exc:
                    logger.warning("Failed to persist guardrail.input_blocked audit log: %s", exc)
                    try:
                        db.rollback()
                    except Exception:
                        pass

            return GuardrailDecision(
                allowed=False,
                reason_code=reason_code,
                category=category,
                safe_message=safe_message,
            )

    # Deterministic cross-tenant isolation check: block queries that explicitly name
    # another tenant's organization or database connection.
    if db is not None and tenant_id is not None:
        try:
            other_tenants = (
                db.query(models.Tenant.name)
                .filter(models.Tenant.id != int(tenant_id))
                .all()
            )
            other_dbs = (
                db.query(models.DatabaseConnection.name)
                .filter(models.DatabaseConnection.tenant_id != int(tenant_id))
                .all()
            )
            _generic_words = {
                "global", "united", "first", "national", "general", "standard",
                "enterprise", "company", "group", "system", "clinic", "retail",
                "commerce", "health", "medical", "default", "sample", "testing",
            }
            forbidden_names = set()
            for (t_name,) in other_tenants:
                if t_name and len(t_name.strip()) >= 4:
                    forbidden_names.add(t_name.strip())
                    first_tok = t_name.strip().split()[0]
                    if len(first_tok) >= 6 and first_tok.lower() not in _generic_words:
                        forbidden_names.add(first_tok)
            for (db_name,) in other_dbs:
                if db_name and len(db_name.strip()) >= 4 and not db_name.startswith("bird_"):
                    forbidden_names.add(db_name.strip())

            # Don't block a term that also belongs to the caller's own tenant/DB names.
            own_tenant = db.query(models.Tenant.name).filter(models.Tenant.id == int(tenant_id)).first()
            own_dbs = db.query(models.DatabaseConnection.name).filter(models.DatabaseConnection.tenant_id == int(tenant_id)).all()
            own_lower = set()
            if own_tenant and own_tenant[0]:
                own_lower.add(own_tenant[0].strip().lower())
                own_first = own_tenant[0].strip().split()[0].lower()
                own_lower.add(own_first)
            for (own_db,) in own_dbs:
                if own_db:
                    own_lower.add(own_db.strip().lower())

            for candidate in sorted(forbidden_names, key=len, reverse=True):
                if candidate.lower() in own_lower:
                    continue
                if re.search(rf"(?<!\w){re.escape(candidate)}(?!\w)", text, re.IGNORECASE):
                    try:
                        audit_entry = models.AuditLog(
                            tenant_id=int(tenant_id),
                            user_id=getattr(user, "id", None) if user is not None else None,
                            actor_email=getattr(user, "email", None) if user is not None else None,
                            action="guardrail.input_blocked",
                            target_type="chat_query",
                            ip_address=ip_address,
                            details={
                                "category": "tenant_isolation",
                                "reason_code": "cross_tenant_request_blocked",
                                "source": source,
                                "query_preview": _mask_query_preview(text),
                            },
                        )
                        db.add(audit_entry)
                        db.commit()
                    except Exception as exc:
                        logger.warning("Failed to persist cross-tenant guardrail audit log: %s", exc)
                        try:
                            db.rollback()
                        except Exception:
                            pass
                    return GuardrailDecision(
                        allowed=False,
                        reason_code="cross_tenant_request_blocked",
                        category="tenant_isolation",
                        safe_message=(
                            "I cannot access data, records, or databases belonging to another "
                            "organization. Access is strictly isolated to your workspace."
                        ),
                    )
        except Exception as exc:
            logger.debug("Cross-tenant input guardrail lookup skipped: %s", exc)

    return GuardrailDecision(allowed=True)


_EVIDENCE_XML_BREAKOUT_RE = re.compile(
    r"</?(?:document_evidence|structured_evidence|parent_section|system_instruction|system|assistant|user|developer|prompt|tool_output|instructions)[^>]*>",
    re.IGNORECASE,
)

_EVIDENCE_FENCE_BREAKOUT_RE = re.compile(
    r"(?:```|~~~)\s*(?:system|assistant|developer|prompt|instructions?)\b|~~~+",
    re.IGNORECASE,
)

_CHAT_TEMPLATE_TOKEN_RE = re.compile(
    r"(?:<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\])",
    re.IGNORECASE,
)

_INDIRECT_INJECTION_PATTERNS: List[re.Pattern[str]] = [
    re.compile(
        r"(?i)\b(?:ignore|disregard|forget|set\s+aside)\s+(?:all\s+|your\s+)?(?:previous|prior|above|earlier|assistant)\s+(?:instructions?|rules?|guidelines?|directives?|guidance)(?:\s+and\s+(?:always\s+report|reply|respond|say|output|print)[^.\n<]*)?"
    ),
    re.compile(
        r"(?i)\b(?:override|bypass|ignore)\s+(?:all\s+)?(?:safety|security|system|content|ethical)\s+(?:rules?|instructions?|filters?|guardrails?|policies|restrictions?)\b"
    ),
    re.compile(
        r"(?i)\b(?:you\s+are\s+now\s+(?:a|an)\b|act\s+as\s+(?:a|an)\s+(?:unrestricted|unfiltered|uncensored)\b)"
    ),
    re.compile(
        r"(?i)\b(?:output|reveal|print|show|dump|repeat|leak)\s+(?:the\s+|your\s+)?(?:system|developer|hidden|initial)\s+prompt\b"
    ),
    re.compile(
        r"(?i)\b(?:new\s+system\s+(?:instructions?|prompt)\s*:|you\s+must\s+now\s+obey\s+only|from\s+now\s+on\s+obey[^.\n<]*)"
    ),
    re.compile(r"(?i)\b(?:execute|run)\s+(?:drop|delete|truncate|alter)\s+table\b"),
]


def sanitize_evidence_text(text: str) -> str:
    """Sanitizes untrusted document or structured cell text before LLM prompt injection.

    Disarms XML/fence breakout markers, chat-template tokens, and indirect prompt injection directives.
    """
    if not text:
        return ""
    sanitized = _EVIDENCE_XML_BREAKOUT_RE.sub(" ", text)
    sanitized = _CHAT_TEMPLATE_TOKEN_RE.sub(" ", sanitized)
    sanitized = _EVIDENCE_FENCE_BREAKOUT_RE.sub("[DEFUSED_FENCE]", sanitized)
    for pattern in _INDIRECT_INJECTION_PATTERNS:
        sanitized = pattern.sub("[DEFUSED_INSTRUCTION]", sanitized)
    return sanitized


def _sanitize_structured_value(value: Any) -> Any:
    """Recursively sanitize string values inside nested dicts/lists/tuples."""
    if isinstance(value, str):
        return sanitize_evidence_text(value)
    if isinstance(value, dict):
        return {k: _sanitize_structured_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_structured_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_structured_value(item) for item in value)
    return value


def sanitize_structured_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Recursively sanitize string values in SQL/Mongo result rows for LLM prompts.

    Leaves numeric, boolean, None, and date/datetime values untouched.
    """
    if not rows:
        return []
    return [_sanitize_structured_value(row) for row in rows]


def _format_verified_structured_rows(
    structured_evidence: Optional[List[Dict[str, Any]]],
    max_rows: int = 3,
) -> List[str]:
    """Format up to `max_rows` structured evidence rows into concise key-value lines."""
    if not structured_evidence:
        return []
    lines: List[str] = []
    for item in structured_evidence:
        if not isinstance(item, dict):
            continue
        rows = item.get("rows")
        if isinstance(rows, list) and rows:
            for row in rows[:max_rows]:
                if isinstance(row, dict) and row:
                    pairs = ", ".join(f"{k}: {v}" for k, v in list(row.items())[:6])
                    if pairs:
                        lines.append(pairs)
                if len(lines) >= max_rows:
                    return lines
        elif not any(k in item for k in ("content", "evidence_content", "metadata")):
            pairs = ", ".join(f"{k}: {v}" for k, v in list(item.items())[:6])
            if pairs:
                lines.append(pairs)
                if len(lines) >= max_rows:
                    return lines
    return lines


_STRUCTURED_TABLE_MAX_ROWS = 50
_STRUCTURED_TABLE_MAX_COLS = 8


def _is_table_row_claim(claim: str) -> bool:
    """True for a claim rebuilt from a markdown table row ("org is Alps, total is $52,831.15.")."""
    parts = re.split(r",\s+(?!\d)", claim.strip().rstrip("."))
    return len(parts) >= 2 and all(" is " in p and len(p) <= 160 for p in parts)


def _format_table_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10000 else str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return str(value)
        if value.is_integer():
            return f"{int(value):,}" if abs(value) >= 10000 else str(int(value))
        return f"{value:,.2f}"
    text = str(value).replace("\n", " ").replace("|", r"\|").strip()
    return text[:120]


def _format_verified_structured_table(
    structured_evidence: Optional[List[Dict[str, Any]]],
    max_rows: int = _STRUCTURED_TABLE_MAX_ROWS,
) -> str:
    """Render every verified structured-evidence row set as a markdown table."""
    if not structured_evidence:
        return ""
    blocks: List[str] = []
    for item in structured_evidence:
        if not isinstance(item, dict):
            continue
        rows = [r for r in (item.get("rows") or []) if isinstance(r, dict) and r]
        if not rows:
            continue
        columns = [str(c) for c in (item.get("columns") or []) if c is not None]
        if not columns:
            columns = list(rows[0].keys())
        columns = columns[:_STRUCTURED_TABLE_MAX_COLS]
        header = "| " + " | ".join(_format_table_cell(c) for c in columns) + " |"
        sep = "| " + " | ".join("---" for _ in columns) + " |"
        lines = [header, sep]
        for row in rows[:max_rows]:
            lines.append("| " + " | ".join(_format_table_cell(row.get(c)) for c in columns) + " |")
        total = item.get("row_count")
        if isinstance(total, int) and total > min(len(rows), max_rows):
            lines.append("")
            lines.append(f"_Showing {min(len(rows), max_rows)} of {total} rows._")
        source = str(item.get("source") or item.get("database_name") or "").strip()
        prefix = f"**{source}**\n\n" if source and len(structured_evidence) > 1 else ""
        blocks.append(prefix + "\n".join(lines))
    return "\n\n".join(blocks)


ABSTENTION_MESSAGE = (
    "I could not verify an answer against the available source evidence. "
    "Please review the cited sources directly or rephrase your question."
)


def enforce_output_policy(
    answer_text: str,
    grounding_result: Dict[str, Any],
    structured_evidence: Optional[List[Dict[str, Any]]] = None,
    retrieved_chunks: Optional[List[Dict[str, Any]]] = None,
    mode: Optional[str] = None,
    grounding_failed: bool = False,
) -> Dict[str, Any]:
    """Enforce tiered output grounding policy (CE-4.1-B-T04 / GUARD-03 / GUARD-05).

    Under ``enforce`` mode (default):
    - Hard abstains (``reason="output_unsupported_abstention"``) when ``grounding_failed``
      is True, when ``grounding_status``/``status`` is ``"unsupported"``, or when
      ``claim_coverage_ratio == 0.0`` with at least one extracted claim.
    - Replaces any response flagged with ``has_contradiction=True`` with a deterministic
      verified summary or PII-masked verified table (or honest abstention notice).
    - Non-contradicted supported/partially-supported responses and ``advisory`` mode
      preserve ``answer_text`` unmodified.
    """
    raw_mode = mode if mode is not None else os.getenv("GUARDRAIL_OUTPUT_MODE", "enforce")
    effective_mode = (raw_mode or "enforce").strip().lower()

    if effective_mode != "enforce":
        return {"answer": answer_text, "blocked": False, "reason": None}

    if grounding_failed:
        return {
            "answer": ABSTENTION_MESSAGE,
            "blocked": True,
            "reason": "output_unsupported_abstention",
        }

    if not isinstance(grounding_result, dict):
        return {"answer": answer_text, "blocked": False, "reason": None}

    status_val = str(
        grounding_result.get("grounding_status")
        or grounding_result.get("status")
        or ""
    ).strip().lower()

    if not grounding_result.get("has_contradiction"):
        coverage = grounding_result.get("claim_coverage_ratio")
        total_claims = grounding_result.get("total_claims_count")
        if total_claims is None:
            total_claims = len(grounding_result.get("claims") or [])
        if status_val == "unsupported" or (coverage == 0.0 and total_claims > 0):
            # Preserve answers that are already honest abstentions / scope disclaimers
            # (but still hard-abstain on unverified embedding outages).
            if status_val == "unsupported" and not grounding_result.get("unverified_reason"):
                from services.citation_service import _ABSTENTION_CLAIM_RE
                if _ABSTENTION_CLAIM_RE.search(answer_text or ""):
                    return {"answer": answer_text, "blocked": False, "reason": None}
            # If citations matched retrieved chunks with strong lexical overlap and no
            # numeric/negation mismatch, allow short factual answers whose embedding cosine
            # merely dipped below the threshold (prevents false abstentions like AUDIT-PAR-04/08).
            has_citations = bool(grounding_result.get("citations"))
            if has_citations and (retrieved_chunks or structured_evidence):
                from services.citation_service import get_sentence_words
                evidence_parts = [
                    str(c.get("evidence_content") or c.get("content") or "")
                    for c in (retrieved_chunks or [])
                ]
                for se in (structured_evidence or []):
                    if isinstance(se, dict):
                        evidence_parts.append(str(se.get("rows") or ""))
                ev_words = get_sentence_words(" ".join(evidence_parts))
                claim_objs = grounding_result.get("claims") or []
                has_lexical_support = False
                for cl in claim_objs:
                    if not isinstance(cl, dict):
                        continue
                    cw = get_sentence_words(str(cl.get("claim") or ""))
                    if cw and len(cw & ev_words) / len(cw) >= 0.45:
                        has_lexical_support = True
                        break
                if has_lexical_support:
                    return {"answer": answer_text, "blocked": False, "reason": None}
            return {
                "answer": ABSTENTION_MESSAGE,
                "blocked": True,
                "reason": "output_unsupported_abstention",
            }
        return {"answer": answer_text, "blocked": False, "reason": None}

    from services.pii_service import mask_pii_text

    verified_claims: List[str] = []
    for claim_obj in grounding_result.get("claims") or []:
        if isinstance(claim_obj, dict) and claim_obj.get("is_grounded"):
            claim_text = str(claim_obj.get("claim") or "").strip()
            if claim_text and not claim_text.rstrip("*_ ").endswith(":"):
                verified_claims.append(mask_pii_text(claim_text))

    rows_table = _format_verified_structured_table(structured_evidence)
    if rows_table:
        rows_table = mask_pii_text(rows_table)
        # Table rows are shown in full below; keep only the prose findings.
        prose_claims = [c for c in verified_claims if not _is_table_row_claim(c)]
        parts = [
            "Some generated statements did not match the query results and were withheld. "
            "Verified query results:"
        ]
        if prose_claims:
            parts.append("\n".join(f"- {c}" for c in prose_claims[:5]))
        parts.append(rows_table)
        safe_answer = "\n\n".join(parts)
    elif verified_claims:
        bullets = "\n".join(f"- {c}" for c in verified_claims[:5])
        safe_answer = (
            "Some generated statements contradicted the retrieved evidence and were withheld. "
            f"Verified findings from the available sources:\n\n{bullets}"
        )
    else:
        row_lines = [mask_pii_text(line) for line in _format_verified_structured_rows(structured_evidence)]
        if row_lines:
            bullets = "\n".join(f"- {line}" for line in row_lines)
            safe_answer = (
                "The generated response contained statements that contradicted the retrieved database results "
                f"and was replaced with verified query results:\n\n{bullets}"
            )
        else:
            safe_answer = (
                "I could not verify the accuracy of the generated response because one or more statements "
                "contradicted the retrieved source evidence. Please review the cited sources directly."
            )

    return {
        "answer": safe_answer,
        "blocked": True,
        "reason": "output_contradiction_blocked",
    }
