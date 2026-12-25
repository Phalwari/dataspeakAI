"""Google Drive KnowledgeSyncCapableConnector adapter using changes.list delta cursor (SI-5.1-A-T03)."""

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

DEFAULT_GDRIVE_BASE_URL = "https://www.googleapis.com/drive/v3"


class GoogleDriveKnowledgeAdapter:
    provider = "google_drive"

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
            self.config.get("base_url") or DEFAULT_GDRIVE_BASE_URL
        )

    def _call(self, method: str, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url.rstrip('/')}/{path.lstrip('/')}"
        validate_adapter_url(url)
        if self.transport is None:
            raise RuntimeError("No HTTP transport configured for GoogleDriveKnowledgeAdapter.")
        return self.transport(method, url, params)

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeSyncBatch:
        page_token = (cursor or {}).get("pageToken") or self.config.get("start_page_token") or "1"
        payload = self._call(
            "GET",
            "/changes",
            {"pageToken": page_token, "fields": "nextPageToken,newStartPageToken,changes"},
        )
        upserted: List[KnowledgeSyncItem] = []
        deleted: List[str] = []
        all_principals: List[str] = []

        for change in payload.get("changes") or []:
            file_id = str(change.get("fileId") or "").strip()
            if not file_id:
                continue
            file_obj = change.get("file") or {}
            if change.get("removed") or file_obj.get("trashed"):
                deleted.append(file_id)
                continue
            principals = _extract_email_or_group_principals(file_obj.get("permissions") or [])
            all_principals.extend(principals)
            upserted.append(
                KnowledgeSyncItem(
                    external_source_id=file_id,
                    external_version=str(file_obj.get("version") or file_obj.get("md5Checksum") or "1"),
                    title=str(file_obj.get("name") or f"gdrive-{file_id}"),
                    content=str(file_obj.get("content") or ""),
                    mime_type=str(file_obj.get("mimeType") or "text/plain"),
                    acl_principals=principals,
                    metadata={"provider": self.provider},
                )
            )

        next_token = payload.get("newStartPageToken") or payload.get("nextPageToken") or page_token
        next_cursor = {"pageToken": str(next_token)}
        unique_principals = normalize_acl_principals(all_principals)
        return KnowledgeSyncBatch(
            documents_upserted=len(upserted),
            documents_deleted=len(deleted),
            cursor=next_cursor,
            acl_principals_synced=len(unique_principals),
            detail=f"Synced {len(upserted)} upserts, {len(deleted)} deletions from Google Drive",
            upserted_items=upserted,
            deleted_external_ids=deleted,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        payload = self._call("GET", "/permissions", {"fileId": kwargs.get("file_id", "")})
        return _extract_email_or_group_principals(payload.get("permissions") or [])
