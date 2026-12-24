"""Canonical source ACL normalization & caller principal resolution (SI-5.1-B-T01).

Security invariants:
- Synced documents (``external_source_id`` set) with empty/None/invalid ACLs **fail closed** (``[]``).
- Legacy manual uploads (``external_source_id`` empty/None AND ``acl_principals_json is None``)
  remain readable as ``["tenant:all", "widget:public"]`` (widget access stays gated by WidgetKeyDocument).
- Strict source ACL mirroring: Tenant Admin / superadmin users receive **no bypass** on synced ACLs.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, List, Optional, Sequence, Set

from sqlalchemy.orm import Session

CANONICAL_TENANT_ALL = "tenant:all"
CANONICAL_WIDGET_PUBLIC = "widget:public"

_SLUG_RE = re.compile(r"[^a-z0-9._-]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("-", (value or "").strip().lower()).strip("-")


def normalize_principal(raw: Any) -> Optional[str]:
    """Normalize a single ACL principal into canonical form, or None if invalid."""
    if not isinstance(raw, str):
        return None
    val = raw.strip().lower()
    if not val:
        return None
    if val in (CANONICAL_TENANT_ALL, CANONICAL_WIDGET_PUBLIC):
        return val
    if val.startswith("user:"):
        email = val[5:].strip()
        if not email or "@" not in email:
            return None
        return f"user:{email}"
    if val.startswith("group:"):
        slug = _slugify(val[6:])
        if not slug:
            return None
        return f"group:{slug}"
    return None


def normalize_acl_principals(raw: Optional[Sequence[Any]]) -> List[str]:
    """Normalize, deduplicate, sort, and drop invalid/empty ACL principals."""
    if raw is None or isinstance(raw, (str, bytes)):
        return []
    out: Set[str] = set()
    for item in raw:
        norm = normalize_principal(item)
        if norm:
            out.add(norm)
    return sorted(out)


def is_synced_document(doc: Any) -> bool:
    ext_id = getattr(doc, "external_source_id", None)
    return bool(isinstance(ext_id, str) and ext_id.strip())


def effective_document_principals(doc: Any) -> List[str]:
    """Return canonical effective ACL principals for a Document."""
    raw_acl = getattr(doc, "acl_principals_json", None)
    if is_synced_document(doc):
        # Synced documents ALWAYS fail closed on empty/None/invalid ACLs.
        return normalize_acl_principals(raw_acl)
    if raw_acl is not None:
        return normalize_acl_principals(raw_acl)
    # Legacy manual uploads remain readable to tenant members and WidgetKeyDocument-scoped widgets.
    return [CANONICAL_TENANT_ALL, CANONICAL_WIDGET_PUBLIC]


def effective_chunk_principals(chunk: Any, doc: Any) -> List[str]:
    """Return canonical effective ACL principals for a DocumentChunk."""
    chunk_acl = getattr(chunk, "acl_principals_json", None)
    if chunk_acl is not None:
        return normalize_acl_principals(chunk_acl)
    return effective_document_principals(doc)


def resolve_caller_principals(
    db: Optional[Session],
    *,
    tenant_id: int,
    user: Any = None,
    is_widget: bool = False,
    extra_groups: Optional[Iterable[str]] = None,
) -> Set[str]:
    """Resolve canonical ACL principals for the active caller.

    Strictly NO Admin/superadmin bypass on synced source ACLs.
    """
    if is_widget or user is None:
        return {CANONICAL_WIDGET_PUBLIC}

    principals: Set[str] = {CANONICAL_TENANT_ALL}

    email = getattr(user, "email", None)
    if isinstance(email, str) and email.strip() and "@" in email:
        principals.add(f"user:{email.strip().lower()}")

    role = getattr(user, "role", None)
    role_slug = _slugify(str(role)) if role else ""
    if role_slug:
        principals.add(f"group:{role_slug}")

    # Include any tenant OIDC group_role_mapping names that map to the user's role.
    if db is not None and role:
        try:
            import models

            configs = (
                db.query(models.OIDCProviderConfig)
                .filter(models.OIDCProviderConfig.tenant_id == tenant_id)
                .all()
            )
            role_lower = str(role).strip().lower()
            for cfg in configs:
                mapping = getattr(cfg, "group_role_mapping", None) or {}
                if not isinstance(mapping, dict):
                    continue
                for group_name, mapped_role in mapping.items():
                    if str(mapped_role or "").strip().lower() == role_lower:
                        g_slug = _slugify(str(group_name))
                        if g_slug:
                            principals.add(f"group:{g_slug}")
        except Exception:
            pass

    if extra_groups:
        for grp in extra_groups:
            if not isinstance(grp, str):
                continue
            cleaned = grp.strip().lower()
            if cleaned.startswith("group:"):
                norm = normalize_principal(cleaned)
            else:
                norm = normalize_principal(f"group:{cleaned}")
            if norm:
                principals.add(norm)

    return principals


def chunk_authorized(
    chunk_principals: Sequence[str],
    caller_principals: Set[str],
) -> bool:
    """Return True iff the caller holds at least one canonical principal on the chunk."""
    if not chunk_principals or not caller_principals:
        return False
    return bool(set(chunk_principals).intersection(caller_principals))
