"""Confluence KnowledgeSyncCapableConnector adapter using page versions (SI-5.1-A-T03)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from services.knowledge_sync.acl import normalize_acl_principals
from services.knowledge_sync.adapters.base_adapter import (
    KnowledgeSyncBatch,
    KnowledgeSyncItem,
    TransportFn,
    _extract_email_or_group_principals,
    validate_adapter_url,
)

DEFAULT_CONFLUENCE_BASE_URL = "https://api.atlassian.com/ex/confluence"


class ConfluenceKnowledgeAdapter:
    provider = "confluence"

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
            self.config.get("base_url") or DEFAULT_CONFLUENCE_BASE_URL
        )

    def _call(self, method: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        validate_adapter_url(url)
        if self.transport is None:
            raise RuntimeError("No HTTP transport configured for ConfluenceKnowledgeAdapter.")
        return self.transport(method, url, params)

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeSyncBatch:
        last_modified = (cursor or {}).get("last_modified")
        space_key = self.config.get("space_key")
        params: Dict[str, Any] = {"expand": "version,body.storage,restrictions"}
        if space_key:
            params["spaceKey"] = space_key
        if last_modified:
            params["since"] = last_modified

        payload = self._call("GET", "/wiki/rest/api/content", params)
        upserted: List[KnowledgeSyncItem] = []
        deleted: List[str] = []
        all_principals: List[str] = []
        max_modified = last_modified or ""

        for page in payload.get("results") or []:
            page_id = str(page.get("id") or "").strip()
            if not page_id:
                continue
            status = str(page.get("status") or "current").lower()
            if status in ("trashed", "deleted", "archived"):
                deleted.append(page_id)
                continue
            version_obj = page.get("version") or {}
            ver_num = str(version_obj.get("number") or "1")
            ver_when = str(version_obj.get("when") or "")
            if ver_when and ver_when > max_modified:
                max_modified = ver_when
            restrictions = page.get("restrictions") or []
            principals = _extract_email_or_group_principals(restrictions)
            all_principals.extend(principals)
            body = ((page.get("body") or {}).get("storage") or {}).get("value") or page.get("content") or ""
            upserted.append(
                KnowledgeSyncItem(
                    external_source_id=page_id,
                    external_version=ver_num,
                    title=str(page.get("title") or f"confluence-{page_id}"),
                    content=str(body),
                    mime_type="text/html",
                    acl_principals=principals,
                    metadata={"provider": self.provider},
                )
            )

        next_cursor = {"last_modified": max_modified} if max_modified else (cursor or {})
        unique_principals = normalize_acl_principals(all_principals)
        return KnowledgeSyncBatch(
            documents_upserted=len(upserted),
            documents_deleted=len(deleted),
            cursor=next_cursor,
            acl_principals_synced=len(unique_principals),
            detail=f"Synced {len(upserted)} upserts, {len(deleted)} deletions from Confluence",
            upserted_items=upserted,
            deleted_external_ids=deleted,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        page_id = kwargs.get("page_id") or ""
        payload = self._call("GET", f"/wiki/rest/api/content/{page_id}/restriction", {})
        return _extract_email_or_group_principals(payload.get("results") or [])
