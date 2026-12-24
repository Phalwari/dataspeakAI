"""Unified PII detection and masking service (Phase CE-4, CE-4.1-B-T01).

Single source of truth combining:
1. Catalog metadata flags (``ColumnMetadata.is_pii == True``).
2. Canonical column/field-name patterns (``schema_profiler.is_pii_column_name``,
   ``mongo_query.PRIVATE``, and legacy ``sql_engine`` / ``widget`` field names).
3. Recursive value-level regex redaction for SSNs, emails, credit cards, and phones
   across top-level strings and nested MongoDB dicts/lists.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

import auth
import models
from services.mongo_query import PRIVATE as MONGO_PRIVATE_PATTERN
from services.schema_profiler import is_pii_column_name

# Extra legacy field-name hints from widget/sql_engine not already covered by
# is_pii_column_name or MONGO_PRIVATE_PATTERN.
_EXTRA_PII_FIELD_PATTERN = re.compile(
    r"(?:^|_)(?:salt|card_number|credit_card|auth_token|hashed_password)(?:$|_)",
    re.IGNORECASE,
)

# Ordered carefully: credit card BEFORE phone so 16-digit card numbers are not
# partially consumed by the phone pattern.
_VALUE_PII_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), "[REDACTED_SSN]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)"), "[REDACTED_CARD]"),
    (re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)"), "[REDACTED_PHONE]"),
]


def get_pii_columns_for_database(db: Session, database_id: int) -> Set[str]:
    """Return all column names marked ``is_pii=True`` for ``database_id``."""
    if db is None or not database_id:
        return set()
    rows = (
        db.query(models.ColumnMetadata.column_name)
        .join(models.TableMetadata, models.ColumnMetadata.table_id == models.TableMetadata.id)
        .join(models.DatabaseSchema, models.TableMetadata.schema_id == models.DatabaseSchema.id)
        .filter(
            models.DatabaseSchema.connection_id == database_id,
            models.ColumnMetadata.is_pii.is_(True),
        )
        .all()
    )
    return {str(row[0]) for row in rows if row and row[0]}


def is_pii_field_name(
    field_name: str,
    pii_columns_lower: Optional[Set[str]] = None,
    *,
    mask_emails: bool = True,
) -> bool:
    """Return True if ``field_name`` matches metadata PII columns or canonical patterns."""
    name = str(field_name or "")
    if not name:
        return False
    if pii_columns_lower and name.lower() in pii_columns_lower:
        return True
    if not mask_emails and re.fullmatch(r"e.?mail", name.strip(), re.IGNORECASE):
        return False
    if is_pii_column_name(name):
        return True
    if MONGO_PRIVATE_PATTERN.search(name):
        return True
    if _EXTRA_PII_FIELD_PATTERN.search(name):
        return True
    return False


def _normalize_sqlglot_dialect(dialect: Optional[str]) -> Optional[str]:
    d = (dialect or "").lower()
    if "postgres" in d:
        return "postgres"
    if "mysql" in d or "mariadb" in d:
        return "mysql"
    if "sqlite" in d:
        return "sqlite"
    return None


def extract_pii_output_columns(
    sql: str,
    known_pii_columns: Optional[Set[str]] = None,
    dialect: Optional[str] = None,
) -> Set[str]:
    """Return output column names/aliases in ``sql`` derived from PII columns.

    Uses ``sqlglot`` AST walking over SELECT projections (including aliases and
    function/transform expressions such as ``REPLACE(ssn, '-', '') AS raw_code``).
    Propagates derived PII aliases bottom-up across CTEs and subqueries.
    """
    if not sql or not sql.strip():
        return set()

    import sqlglot
    from sqlglot import exp

    clean_sql = sql.strip().rstrip(";").strip()
    glot_dialect = _normalize_sqlglot_dialect(dialect)
    parsed = None
    for candidate in (glot_dialect, None, "postgres", "mysql", "sqlite"):
        try:
            parsed = sqlglot.parse_one(clean_sql, read=candidate)
            if parsed is not None:
                break
        except Exception:
            continue

    if parsed is None:
        return set()

    known_lower: Set[str] = {str(c).lower().strip() for c in (known_pii_columns or set()) if c}
    flagged: Set[str] = set()

    root_selects: Set[int] = set()
    if isinstance(parsed, exp.Select):
        root_selects.add(id(parsed))
    elif isinstance(parsed, exp.Union):
        for branch in (parsed.this, parsed.expression):
            if isinstance(branch, exp.Select):
                root_selects.add(id(branch))

    # Walk inner SELECTs (CTEs/subqueries) before outer SELECTs so aliases propagate.
    all_selects = list(reversed(list(parsed.find_all(exp.Select))))
    if not root_selects and all_selects:
        root_selects.add(id(all_selects[-1]))

    derived_pii_aliases: Set[str] = set()
    for select_node in all_selects:
        is_root = id(select_node) in root_selects
        for proj in select_node.expressions:
            if isinstance(proj, exp.Star):
                if is_root and derived_pii_aliases:
                    flagged.update(derived_pii_aliases)
                continue
            if isinstance(proj, exp.Alias):
                out_name = proj.alias
            elif isinstance(proj, exp.Column):
                out_name = proj.name
            else:
                out_name = proj.alias_or_name or ""

            references_pii = False
            for col in proj.find_all(exp.Column):
                if col.name and is_pii_field_name(col.name, known_lower):
                    references_pii = True
                    break

            if references_pii and out_name:
                known_lower.add(out_name.lower().strip())
                derived_pii_aliases.add(out_name)
                if is_root:
                    flagged.add(out_name)

    return flagged


_HEALTHCARE_PHI_PATTERNS = (
    (re.compile(r"\bMRN[-:\s#]*[A-Z0-9]{4,16}\b", re.IGNORECASE), "[REDACTED_MRN]"),
    (re.compile(r"\bNPI[-:\s#]*\d{10}\b", re.IGNORECASE), "[REDACTED_NPI]"),
    (re.compile(r"\bDEA[-:\s#]*[A-Z]{2}\d{7}\b", re.IGNORECASE), "[REDACTED_DEA]"),
    (
        re.compile(
            r"\b(?:DOB|date\s+of\s+birth)[-:\s]*"
            r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b",
            re.IGNORECASE,
        ),
        "[REDACTED_DOB]",
    ),
    (re.compile(r"\bPatient\s+ID[-:\s#]*[A-Z0-9_-]{3,20}\b", re.IGNORECASE), "[REDACTED_PATIENT_ID]"),
)

_FINTECH_PATTERNS = (
    (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "[REDACTED_IBAN]"),
    (re.compile(r"\b(?:ABA\s+)?Routing[-:\s#]*\d{9}\b", re.IGNORECASE), "[REDACTED_ROUTING]"),
    (re.compile(r"\bAccount\s+Token[-:\s#]*[A-Za-z0-9_-]{4,40}\b", re.IGNORECASE), "[REDACTED_ACCOUNT_TOKEN]"),
)


def get_tenant_pii_redaction_rules(db_session: Optional[Session], tenant_id: Optional[int]) -> Dict[str, Any]:
    """Load SecurityPolicy.pii_redaction_rules for a tenant (defaults to {} / opt-in off)."""
    if db_session is None or not tenant_id:
        return {}
    try:
        policy = (
            db_session.query(models.SecurityPolicy)
            .filter(models.SecurityPolicy.tenant_id == int(tenant_id))
            .first()
        )
        rules = getattr(policy, "pii_redaction_rules", None) if policy is not None else None
        return dict(rules) if isinstance(rules, dict) else {}
    except Exception:
        return {}


def mask_pii_text(
    text: str,
    *,
    mask_emails: bool = True,
    pii_redaction_rules: Optional[Dict[str, Any]] = None,
) -> str:
    """Redact SSN, email, credit card, phone, and opt-in Healthcare PHI / Fintech patterns inside free-form text."""
    if not isinstance(text, str) or not text:
        return "" if text is None else str(text)
    masked = text
    for pattern, replacement in _VALUE_PII_PATTERNS:
        if not mask_emails and replacement == "[REDACTED_EMAIL]":
            continue
        masked = pattern.sub(replacement, masked)
    if isinstance(pii_redaction_rules, dict):
        if pii_redaction_rules.get("healthcare_phi"):
            for pattern, replacement in _HEALTHCARE_PHI_PATTERNS:
                masked = pattern.sub(replacement, masked)
        if pii_redaction_rules.get("fintech"):
            for pattern, replacement in _FINTECH_PATTERNS:
                masked = pattern.sub(replacement, masked)
    return masked


def _mask_value(
    value: Any,
    pii_columns_lower: Set[str],
    *,
    mask_emails: bool = True,
    pii_redaction_rules: Optional[Dict[str, Any]] = None,
) -> Any:
    """Recursively mask PII in strings, dicts, lists, and tuples without mutating input."""
    if isinstance(value, str):
        return mask_pii_text(value, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules)
    if isinstance(value, dict):
        masked_dict: Dict[Any, Any] = {}
        for k, v in value.items():
            if is_pii_field_name(str(k), pii_columns_lower, mask_emails=mask_emails):
                masked_dict[k] = "[REDACTED]"
            else:
                masked_dict[k] = _mask_value(v, pii_columns_lower, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules)
        return masked_dict
    if isinstance(value, list):
        return [_mask_value(item, pii_columns_lower, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules) for item in value]
    if isinstance(value, tuple):
        return tuple(_mask_value(item, pii_columns_lower, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules) for item in value)
    return value


def mask_pii_rows(
    columns: Any,
    rows: Optional[List[Dict[str, Any]]] = None,
    pii_columns: Optional[Set[str]] = None,
    *,
    mask_emails: bool = True,
    pii_redaction_rules: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Mask PII columns, nested fields, and value-level regexes across result rows.

    Backward-compatible with both ``mask_pii_rows(rows)`` and
    ``mask_pii_rows(columns, rows)``. Never mutates the caller's rows.
    """
    if rows is None:
        row_list = columns if isinstance(columns, list) else []
    else:
        row_list = rows if isinstance(rows, list) else []

    if not row_list:
        return []

    pii_columns_lower: Set[str] = {str(c).lower() for c in (pii_columns or set()) if c}

    masked_rows: List[Dict[str, Any]] = []
    for row in row_list:
        if not isinstance(row, dict):
            masked_rows.append(_mask_value(row, pii_columns_lower, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules))
            continue
        masked_row: Dict[str, Any] = {}
        for k, v in row.items():
            if is_pii_field_name(str(k), pii_columns_lower, mask_emails=mask_emails):
                masked_row[k] = "[REDACTED]"
            else:
                masked_row[k] = _mask_value(v, pii_columns_lower, mask_emails=mask_emails, pii_redaction_rules=pii_redaction_rules)
        masked_rows.append(masked_row)
    return masked_rows


def mask_for_llm_egress(
    rows: List[Dict[str, Any]],
    columns: Optional[List[str]] = None,
    pii_columns: Optional[Set[str]] = None,
    *,
    pii_redaction_rules: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Unconditionally mask PII before any data is included in an external LLM prompt."""
    if not rows:
        return []
    return mask_pii_rows(columns, rows, pii_columns=pii_columns, pii_redaction_rules=pii_redaction_rules)


def mask_for_display(
    rows: List[Dict[str, Any]],
    columns: Optional[List[str]] = None,
    pii_columns: Optional[Set[str]] = None,
    user: Any = None,
    reveal_pii: bool = False,
    db: Optional[Session] = None,
    tenant_id: Optional[int] = None,
    database_id: Optional[int] = None,
    *,
    audit_reveal: bool = True,
) -> List[Dict[str, Any]]:
    """Mask PII for UI/API display unless ``reveal_pii=True`` for an authorized Admin."""
    if not rows:
        return []
    if reveal_pii and user is not None and auth.can_manage_tenant(user):
        if db is not None and audit_reveal:
            resolved_tenant_id = tenant_id if tenant_id is not None else getattr(user, "tenant_id", None)
            if resolved_tenant_id is not None:
                try:
                    audit_entry = models.AuditLog(
                        tenant_id=int(resolved_tenant_id),
                        user_id=getattr(user, "id", None),
                        actor_email=getattr(user, "email", None),
                        action="pii.admin_reveal",
                        target_type="database_connection",
                        target_id=str(database_id) if database_id is not None else None,
                        details={
                            "database_id": database_id,
                            "row_count": len(rows),
                            "role": getattr(user, "role", None),
                        },
                    )
                    db.add(audit_entry)
                    db.commit()
                except Exception:
                    try:
                        db.rollback()
                    except Exception:
                        pass
        return [dict(r) if isinstance(r, dict) else r for r in rows]

    resolved_pii_columns = pii_columns
    if resolved_pii_columns is None and db is not None and database_id is not None:
        resolved_pii_columns = get_pii_columns_for_database(db, database_id)

    return mask_pii_rows(columns, rows, pii_columns=resolved_pii_columns)
