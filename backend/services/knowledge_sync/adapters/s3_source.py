"""Amazon S3 KnowledgeSyncCapableConnector adapter using prefix ETag / events (SI-5.1-A-T03)."""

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


class S3KnowledgeAdapter:
    provider = "s3"

    def __init__(
        self,
        credentials: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
        transport: Optional[TransportFn] = None,
    ) -> None:
        self.credentials = credentials or {}
        self.config = config or {}
        self.transport = transport
        endpoint = self.config.get("endpoint_url")
        self.endpoint_url = validate_adapter_url(endpoint) if endpoint else None

    def _call(self, method: str, target: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if self.endpoint_url:
            validate_adapter_url(self.endpoint_url)
        if self.transport is None:
            raise RuntimeError("No transport configured for S3KnowledgeAdapter.")
        return self.transport(method, target, params)

    def sync_knowledge_delta(
        self,
        *,
        cursor: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> KnowledgeSyncBatch:
        bucket = self.config.get("bucket") or ""
        prefix = self.config.get("prefix") or ""
        continuation = (cursor or {}).get("continuation_token")
        payload = self._call(
            "LIST",
            f"s3://{bucket}/{prefix}",
            {"bucket": bucket, "prefix": prefix, "continuation_token": continuation},
        )
        default_acls = _extract_email_or_group_principals(self.config.get("default_acl_principals") or [])
        upserted: List[KnowledgeSyncItem] = []
        deleted: List[str] = []
        all_principals: List[str] = []

        for obj in payload.get("objects") or []:
            key = str(obj.get("key") or "").strip()
            if not key:
                continue
            if obj.get("deleted"):
                deleted.append(key)
                continue
            meta_acl = obj.get("acl_principals")
            principals = (
                _extract_email_or_group_principals(meta_acl)
                if meta_acl is not None
                else list(default_acls)
            )
            all_principals.extend(principals)
            upserted.append(
                KnowledgeSyncItem(
                    external_source_id=key,
                    external_version=str(obj.get("etag") or obj.get("ETag") or "1").strip('"'),
                    title=str(obj.get("title") or key.rsplit("/", 1)[-1]),
                    content=str(obj.get("content") or ""),
                    mime_type=str(obj.get("content_type") or "text/plain"),
                    acl_principals=principals,
                    metadata={"provider": self.provider, "bucket": bucket},
                )
            )

        for key in payload.get("deleted_keys") or []:
            if key:
                deleted.append(str(key))

        next_token = payload.get("next_continuation_token")
        next_cursor = {"continuation_token": next_token} if next_token else (cursor or {})
        unique_principals = normalize_acl_principals(all_principals)
        return KnowledgeSyncBatch(
            documents_upserted=len(upserted),
            documents_deleted=len(deleted),
            cursor=next_cursor,
            acl_principals_synced=len(unique_principals),
            detail=f"Synced {len(upserted)} upserts, {len(deleted)} deletions from S3",
            upserted_items=upserted,
            deleted_external_ids=deleted,
        )

    def list_acl_principals(self, **kwargs: Any) -> List[str]:
        return _extract_email_or_group_principals(self.config.get("default_acl_principals") or [])
