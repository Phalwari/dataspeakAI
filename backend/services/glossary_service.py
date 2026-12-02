"""Service for Business Glossary & Approved Metrics (NR-4.1-A)."""
from typing import Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
import models


def get_approved_glossary_context(
    db: Optional[Session],
    tenant_id: Optional[int],
    connection_id: Optional[int] = None,
    limit: int = 25,
) -> str:
    """
    Fetch approved business glossary terms for a tenant (and optionally a specific
    database connection) and format them as a compact prompt context block.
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

    terms = query.order_by(models.GlossaryTerm.term.asc()).limit(limit).all()
    if not terms:
        return ""

    lines = ["Approved Business Glossary (use these official tenant definitions):"]
    for t in terms:
        entry = f"- {t.term}: {t.definition}"
        if t.synonyms:
            entry += f" (Aliases: {', '.join(str(s) for s in t.synonyms)})"
        if t.sql_expression:
            entry += f" [Expression: {t.sql_expression}]"
        lines.append(entry)
    return "\n".join(lines)
