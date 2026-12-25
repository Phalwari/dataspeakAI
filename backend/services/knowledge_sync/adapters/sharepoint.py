"""Microsoft SharePoint / OneDrive KnowledgeSyncCapableConnector adapter (Graph delta, SI-5.1-A-T03)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from services.knowledge_sync.acl import normalize_acl_principals
from services.knowledge_sync.adapters.base_adapter import (
    KnowledgeSyncBatch,
    KnowledgeSyncItem,
    TransportFn,
    validate_adapter_url,
)

DEFAULT_GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"


def _extract_graph_permissions(permissions: List[Dict[str, Any]]) -> List[str]:
    principals: List[str] = []
    for perm in permissions or []:
        if not isinstance(perm, dict):
            continue
        identities: List[Dict[str, Any]] = []
        if isinstance(perm.get("grantedToV2"), dict):
            identities.append(perm["grantedToV2"])
        for g in perm.get("grantedToIdentitiesV2") or []:
            if isinstance(g, dict):
                identities.append(g)
        for ident in identities:
            user = ident.get("user") or {}
            if user.get("email"):
                principals.append(f"user:{str(user['email']).strip().lower()}")
            grp = ident.get("group") or {}
            if grp.get("displayName") or grp.get("id"):
                principals.append(f"group:{str(grp.get('displayName') or grp.get('id')).strip().lower()}")
        link = perm.get("link") or {}
        if link.get("scope") == "organization":
            principals.append("tenant:all")
        elif link.get("scope") == "anonymous":
            principals.append("widget:public")
    return normalize_acl_principals(principals)


class SharePointKnowledgeAdapter:
    provider = "sharepoint"

    def __init__(
        self,
        credentials: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
        transport: Optional[TransportFn] = None,
    ) -> None:
        self.credentials = credentials or {}
        self.config = config or {}
        self.transport = transport
        self.base_url = validate_adapter_url(
            self.config.get("base_url") or DEFAULT_GRAPH_BASE_URL
        )

    def _call(self, method: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = path if path.startswith("http") else f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        validate_adapter_url(url)
        if self.transport is None:
            raise RuntimeError("No HTTP transport configured for SharePointKnowledgeAdapter.")
        return self.transport(method, url, params)

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeSyncBatch:
        drive_id = self.config.get("drive_id") or "root"
        delta_link = (cursor or {}).get("deltaLink")
        path = delta_link or f"/drives/{drive_id}/root/delta"
        payload = self._call("GET", path, {})

        upserted: List[KnowledgeSyncItem] = []
        deleted: List[str] = []
        all_principals: List[str] = []

        for item in payload.get("value") or []:
            item_id = str(item.get("id") or "").strip()
            if not item_id:
                continue
            if item.get("deleted"):
                deleted.append(item_id)
                continue
            principals = _extract_graph_permissions(item.get("permissions") or [])
            all_principals.extend(principals)
            file_meta = item.get("file") or {}
            upserted.append(
                KnowledgeSyncItem(
                    external_source_id=item_id,
                    external_version=str(item.get("eTag") or item.get("cTag") or "1"),
                    title=str(item.get("name") or f"sharepoint-{item_id}"),
                    content=str(item.get("content") or ""),
                    mime_type=str(file_meta.get("mimeType") or "text/plain"),
                    acl_principals=principals,
                    metadata={"provider": self.provider},
                )
            )

        next_link = payload.get("@odata.deltaLink") or delta_link
        next_cursor = {"deltaLink": next_link} if next_link else (cursor or {})
        unique_principals = normalize_acl_principals(all_principals)
        return KnowledgeSyncBatch(
            documents_upserted=len(upserted),
            documents_deleted=len(deleted),
            cursor=next_cursor,
            acl_principals_synced=len(unique_principals),
            detail=f"Synced {len(upserted)} upserts, {len(deleted)} deletions from SharePoint",
            upserted_items=upserted,
            deleted_external_ids=deleted,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        drive_id = self.config.get("drive_id") or "root"
        item_id = kwargs.get("item_id") or ""
        payload = self._call("GET", f"/drives/{drive_id}/items/{item_id}/permissions", {})
        return _extract_graph_permissions(payload.get("value") or [])
