"""Notion KnowledgeSyncCapableConnector adapter using last_edited_time cursor (SI-5.1-A-T03)."""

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

DEFAULT_NOTION_BASE_URL = "https://api.notion.com/v1"


class NotionKnowledgeAdapter:
    provider = "notion"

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
            self.config.get("base_url") or DEFAULT_NOTION_BASE_URL
        )

    def _call(self, method: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        validate_adapter_url(url)
        if self.transport is None:
            raise RuntimeError("No HTTP transport configured for NotionKnowledgeAdapter.")
        return self.transport(method, url, params)

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeSyncBatch:
        since = (cursor or {}).get("last_edited_time")
        payload = self._call(
            "POST",
            "/search",
            {"filter": {"property": "object", "value": "page"}, "since": since},
        )
        upserted: List[KnowledgeSyncItem] = []
        deleted: List[str] = []
        all_principals: List[str] = []
        max_edited = since or ""

        for page in payload.get("results") or []:
            page_id = str(page.get("id") or "").strip()
            if not page_id:
                continue
            edited = str(page.get("last_edited_time") or "")
            if edited and edited > max_edited:
                max_edited = edited
            if page.get("archived") or page.get("in_trash"):
                deleted.append(page_id)
                continue
            principals = _extract_email_or_group_principals(page.get("acl_principals") or [])
            all_principals.extend(principals)
            blocks_text = page.get("content") or "\n".join(
                str(b.get("text") or "") for b in (page.get("blocks") or []) if isinstance(b, dict)
            )
            upserted.append(
                KnowledgeSyncItem(
                    external_source_id=page_id,
                    external_version=edited or "1",
                    title=str(page.get("title") or f"notion-{page_id}"),
                    content=str(blocks_text),
                    mime_type="text/markdown",
                    acl_principals=principals,
                    metadata={"provider": self.provider},
                )
            )

        next_cursor = {"last_edited_time": max_edited} if max_edited else (cursor or {})
        unique_principals = normalize_acl_principals(all_principals)
        return KnowledgeSyncBatch(
            documents_upserted=len(upserted),
            documents_deleted=len(deleted),
            cursor=next_cursor,
            acl_principals_synced=len(unique_principals),
            detail=f"Synced {len(upserted)} upserts, {len(deleted)} deletions from Notion",
            upserted_items=upserted,
            deleted_external_ids=deleted,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        payload = self._call("GET", "/users", {})
        return _extract_email_or_group_principals(payload.get("results") or [])
