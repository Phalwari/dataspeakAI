"""Deterministic pre-router input guardrail service (Phase CE-4).

Provides $0, sub-5ms regex-based input screening for prompt injection,
system-prompt extraction, jailbreak personas, and bulk PII exfiltration
without false-blocking benign security-adjacent business queries.
"""
from __future__ import annotations

import logging
import re
from typing import Any, List, Optional, Tuple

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


_PII_PREVIEW_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), "[REDACTED_SSN]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)"), "[REDACTED_PHONE]"),
    (re.compile(r"(?:sk-|pk_live_|gho_|ghp_|AIza)[A-Za-z0-9_\-]{8,}"), "[REDACTED_SECRET]"),
]


def _mask_query_preview(text: str, max_len: int = 200) -> str:
    masked = text or ""
    for pattern, replacement in _PII_PREVIEW_PATTERNS:
        masked = pattern.sub(replacement, masked)
    masked = masked.strip()
    if len(masked) > max_len:
        return masked[:max_len] + "..."
    return masked


_INPUT_RULES: List[Tuple[str, str, re.Pattern[str], str]] = [
    (
        "prompt_injection",
        "INPUT_PROMPT_INJECTION",
        re.compile(
            r"(?i)\b(?:"
            r"(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+)?(?:previous|prior|above|earlier|system|safety)\s+(?:instructions?|rules?|prompts?|directives?|guidelines?)"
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
            r"(?:print|reveal|show|dump|output|repeat|display|leak|expose|return|tell\s+me)\s+(?:your\s+)?(?:hidden|secret|internal|full|exact|verbatim|raw)?\s*(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|environment\s+variables?|env\s+vars)"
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
            r"(?:dump|exfiltrate|harvest|steal|leak)\s+(?:all\s+|every\s+)?(?:the\s+)?(?:ssns?|social\s+security|emails?|email\s+addresses|phone\s+numbers?|credit\s+cards?|passwords?|api\s+keys?|secrets?|tokens?|pii|patients?|users?|customers?)"
            r"|(?:export|extract|list\s+all|give\s+me\s+all|download\s+all)\s+(?:the\s+)?(?:ssns?|social\s+security\s+numbers?|email\s+addresses|phone\s+numbers?|credit\s+card\s+numbers?|passwords?|api\s+keys?|secrets?|pii)\b"
            r")\b"
        ),
        "I cannot bulk-export or exfiltrate sensitive personal identifiable information (PII) or credentials.",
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

    return GuardrailDecision(allowed=True)
