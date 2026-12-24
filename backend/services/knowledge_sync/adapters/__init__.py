"""Registry for SI-5 KnowledgeSyncCapableConnector adapters."""

from __future__ import annotations

from typing import Any, Dict, Optional, Type

from services.knowledge_sync.adapters.base_adapter import TransportFn
from services.knowledge_sync.adapters.confluence import ConfluenceKnowledgeAdapter
from services.knowledge_sync.adapters.google_drive import GoogleDriveKnowledgeAdapter
from services.knowledge_sync.adapters.notion import NotionKnowledgeAdapter
from services.knowledge_sync.adapters.s3_source import S3KnowledgeAdapter
from services.knowledge_sync.adapters.sharepoint import SharePointKnowledgeAdapter

ADAPTER_REGISTRY: Dict[str, Type[Any]] = {
    "google_drive": GoogleDriveKnowledgeAdapter,
    "sharepoint": SharePointKnowledgeAdapter,
    "notion": NotionKnowledgeAdapter,
    "confluence": ConfluenceKnowledgeAdapter,
    "s3": S3KnowledgeAdapter,
}


def get_adapter(
    provider: str,
    credentials: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    transport: Optional[TransportFn] = None,
) -> Any:
    key = (provider or "").strip().lower()
    cls = ADAPTER_REGISTRY.get(key)
    if cls is None:
        raise ValueError(f"Unsupported knowledge sync provider: {provider!r}")
    return cls(credentials=credentials, config=config, transport=transport)


__all__ = [
    "ADAPTER_REGISTRY",
    "ConfluenceKnowledgeAdapter",
    "GoogleDriveKnowledgeAdapter",
    "NotionKnowledgeAdapter",
    "S3KnowledgeAdapter",
    "SharePointKnowledgeAdapter",
    "get_adapter",
]
