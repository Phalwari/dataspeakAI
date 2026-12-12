"""Service for Business Glossary & Approved Metrics (NR-4.1-A)."""
import re
from typing import Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
import models


def _tokenize_glossary(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(tok) > 1}


def _score_glossary_term(term_obj: models.GlossaryTerm, q_lower: str, q_tokens: set[str]) -> int:
    score = 0
    term_lower = (term_obj.term or "").lower().strip()
    if term_lower and re.search(rf"\b{re.escape(term_lower)}\b", q_lower):
        score += 10
    term_tokens = _tokenize_glossary(term_lower)
    score += 4 * len(term_tokens & q_tokens)

    for syn in term_obj.synonyms or []:
        syn_lower = str(syn).lower().strip()
        if syn_lower and re.search(rf"\b{re.escape(syn_lower)}\b", q_lower):
            score += 8
        score += 3 * len(_tokenize_glossary(syn_lower) & q_tokens)

    def_tokens = {t for t in _tokenize_glossary(term_obj.definition or "") if len(t) > 2}
    score += len(def_tokens & q_tokens)
    return score


def get_approved_glossary_context(
    db: Optional[Session],
    tenant_id: Optional[int],
    connection_id: Optional[int] = None,
    user_question: Optional[str] = None,
    include_sql_expressions: bool = True,
    limit: int = 25,
) -> str:
    """
    Fetch approved business glossary terms for a tenant (and optionally a specific
    database connection) and format them as a compact prompt context block.
    When user_question is provided, rank approved terms by token overlap before
    applying limit. When include_sql_expressions is False (e.g. MongoDB), omit
    SQL expression snippets.
    Returns empty string if no approved terms exist or db/tenant_id is unavailable.
    """
    if db is None or tenant_id is None:
        return ""

    query = db.query(models.GlossaryTerm).filter(
        models.GlossaryTerm.tenant_id == tenant_id,
        models.GlossaryTerm.status == "approved",
    )
    if connection_id is not None:
        query = query.filter(
            or_(
                models.GlossaryTerm.connection_id == connection_id,
                models.GlossaryTerm.connection_id.is_(None),
            )
        )

    terms = query.order_by(models.GlossaryTerm.term.asc()).all()
    if not terms:
        return ""

    q_lower = (user_question or "").lower().strip()
    if q_lower:
        q_tokens = _tokenize_glossary(q_lower)
        terms.sort(
            key=lambda t: (-_score_glossary_term(t, q_lower, q_tokens), (t.term or "").lower())
        )

    terms = terms[:limit]
    lines = ["Approved Business Glossary (use these official tenant definitions):"]
    for t in terms:
        entry = f"- {t.term}: {t.definition}"
        if t.synonyms:
            entry += f" (Aliases: {', '.join(str(s) for s in t.synonyms)})"
        if include_sql_expressions and t.sql_expression:
            entry += f" [Expression: {t.sql_expression}]"
        lines.append(entry)
    return "\n".join(lines)
