"""Shared contract and SSRF guard for SI-5 KnowledgeSyncCapableConnector adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from services.connectors.base import KnowledgeDeltaResult
from services.knowledge_sync.acl import normalize_acl_principals

TransportFn = Callable[[str, str, Dict[str, Any]], Dict[str, Any]]


@dataclass
class KnowledgeSyncItem:
    """A single document/page/object returned by a delta sync adapter."""

    external_source_id: str
    external_version: str
    title: str
    content: str = ""
    file_bytes: Optional[bytes] = None
    mime_type: str = "text/plain"
    acl_principals: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class KnowledgeSyncBatch(KnowledgeDeltaResult):
    """Extended delta result carrying items to upsert and external IDs to purge."""

    upserted_items: List[KnowledgeSyncItem] = field(default_factory=list)
    deleted_external_ids: List[str] = field(default_factory=list)


def validate_adapter_url(url: str) -> str:
    """Validate outbound external connector URLs through the existing OIDC SSRF guard."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Outbound adapter URL is required.")
    from services import oidc_service

    if hasattr(oidc_service, "validate_fetch_url"):
        try:
            return oidc_service.validate_fetch_url(cleaned)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(str(getattr(exc, "detail", exc))) from exc
    return cleaned


def _extract_email_or_group_principals(entries: List[Any]) -> List[str]:
    principals: List[str] = []
    for entry in entries or []:
        if isinstance(entry, str):
            norm = entry.strip().lower()
            if norm.startswith(("user:", "group:", "tenant:", "widget:")):
                principals.append(norm)
            elif "@" in norm:
                principals.append(f"user:{norm}")
            else:
                principals.append(f"group:{norm}")
            continue
        if not isinstance(entry, dict):
            continue
        email = entry.get("emailAddress") or entry.get("email")
        if email:
            principals.append(f"user:{str(email).strip().lower()}")
        group = entry.get("group") or entry.get("groupName")
        if group:
            principals.append(f"group:{str(group).strip().lower()}")
        if entry.get("type") == "anyone":
            principals.append("widget:public")
        elif entry.get("type") == "domain":
            principals.append("tenant:all")
    return normalize_acl_principals(principals)
