"""KnowledgeSyncOrchestrator: incremental delta sync, ACL-only fast-path, deletion purge & Celery Beat (SI-5.1-A-T02/T04)."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set

from sqlalchemy.orm import Session

import models
from crypto import decrypt_password, encrypt_password
from dependencies import is_tenant_suspended
from services.knowledge_sync.acl import normalize_acl_principals
from services.knowledge_sync.adapters import get_adapter
from services.knowledge_sync.adapters.base_adapter import KnowledgeSyncBatch, KnowledgeSyncItem
from services.llm_cache_service import llm_cache

logger = logging.getLogger(__name__)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def is_knowledge_sync_workers_enabled() -> bool:
    raw = (os.getenv("KNOWLEDGE_SYNC_WORKERS_ENABLED", "true") or "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


def encrypt_source_credentials(creds: Optional[Dict[str, Any]]) -> Optional[str]:
    if not creds:
        return None
    return encrypt_password(json.dumps(creds))


def decrypt_source_credentials(ciphertext: Optional[str]) -> Dict[str, Any]:
    if not ciphertext:
        return {}
    raw = decrypt_password(ciphertext)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _invalidate_tenant_rag(tenant_id: int) -> None:
    try:
        from search.index_cache import get_tenant_index_cache

        get_tenant_index_cache().invalidate_tenant(tenant_id)
    except Exception as exc:
        logger.debug("TenantIndexCache invalidation note for tenant %s: %s", tenant_id, exc)
    try:
        llm_cache.bump_tenant_doc_epoch(tenant_id)
    except Exception as exc:
        logger.debug("doc_epoch bump note for tenant %s: %s", tenant_id, exc)


def _default_rebuild_tenant_index(db: Session, tenant_id: int) -> None:
    """Rebuild FAISS + bm25s atomically from currently live (non-deleted) tenant chunks."""
    try:
        from search.generation_manager import IndexGenerationManager
        from services.embedding_provider import get_active_embedding_model_name, get_embeddings

        model_name = get_active_embedding_model_name()
        embeddings = get_embeddings()

        live_rows = (
            db.query(models.DocumentChunk, models.Document)
            .join(models.Document, models.DocumentChunk.document_id == models.Document.id)
            .filter(
                models.Document.tenant_id == tenant_id,
                models.Document.is_deleted == False,  # noqa: E712
                models.Document.status == "Completed",
            )
            .all()
        )
        texts: List[str] = []
        metadatas: List[Dict[str, Any]] = []
        bm25_chunks: List[Dict[str, Any]] = []
        live_doc_ids: Set[int] = set()
        for chunk, doc in live_rows:
            live_doc_ids.add(doc.id)
            meta = {
                "chunk_id": chunk.id,
                "document_id": chunk.document_id,
                "document_name": doc.name,
                "source": doc.name,
                "page_number": chunk.page_number,
                "content_type": chunk.content_type,
                "parent_chunk_id": chunk.parent_chunk_id,
                "hierarchy_level": chunk.hierarchy_level,
                "raw_content": chunk.content,
            }
            texts.append(chunk.content)
            metadatas.append(meta)
            bm25_chunks.append({"id": chunk.id, "content": chunk.content, "metadata": meta})

        mgr = IndexGenerationManager(tenant_id=tenant_id, model_name=model_name)
        mgr.build_and_publish_generation(
            embeddings_model=embeddings,
            new_chunks=texts,
            new_metadatas=metadatas,
            all_bm25_chunks=bm25_chunks,
            full_rebuild=True,
            live_document_ids=lambda: live_doc_ids,
        )
    except Exception as exc:
        logger.warning("Index rebuild after knowledge sync purge failed for tenant %s: %s", tenant_id, exc)


def _default_process_document(db: Session, doc: models.Document, item: KnowledgeSyncItem) -> None:
    """Persist synced content to a temporary file and invoke existing documents._process_document."""
    from routers.documents import _process_document

    suffix = ".md" if "markdown" in (item.mime_type or "") else ".html" if "html" in (item.mime_type or "") else ".txt"
    payload_bytes = item.file_bytes if item.file_bytes is not None else (item.content or "").encode("utf-8")
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(payload_bytes)
            tmp_path = handle.name
        _process_document(
            document_id=doc.id,
            file_path=tmp_path,
            tenant_id=doc.tenant_id,
            db=db,
        )
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class KnowledgeSyncOrchestrator:
    """Coordinates incremental delta sync, ACL updates, and deletion/unshare purges."""

    def sync_source(
        self,
        db: Session,
        connection_id: int,
        *,
        adapter: Any = None,
        webhook_payload: Optional[Dict[str, Any]] = None,
        process_doc_fn: Optional[Callable[[Session, models.Document, KnowledgeSyncItem], None]] = None,
        rebuild_index_fn: Optional[Callable[[Session, int], None]] = None,
    ) -> Dict[str, Any]:
        if not is_knowledge_sync_workers_enabled():
            return {
                "status": "skipped",
                "source_id": connection_id,
                "reason": "knowledge_sync_disabled",
            }

        conn = (
            db.query(models.KnowledgeSourceConnection)
            .filter(models.KnowledgeSourceConnection.id == connection_id)
            .first()
        )
        if conn is None:
            return {"status": "failed", "source_id": connection_id, "error": "Source connection not found"}
        if not conn.enabled:
            return {"status": "skipped", "source_id": conn.id, "reason": "source_disabled"}
        if is_tenant_suspended(db, conn.tenant_id):
            return {"status": "skipped", "source_id": conn.id, "reason": "tenant_suspended"}

        conn.sync_status = "syncing"
        db.commit()

        upserted_count = 0
        acl_updated_count = 0
        deleted_count = 0
        skipped_count = 0
        acl_principals_synced = 0
        index_dirty = False
        needs_full_rebuild = False

        try:
            creds = decrypt_source_credentials(conn.encrypted_credentials_json)
            active_adapter = adapter or get_adapter(
                conn.provider,
                credentials=creds,
                config=conn.config_json or {},
            )
            batch: KnowledgeSyncBatch = active_adapter.sync_knowledge_delta(
                cursor=conn.delta_cursor,
                webhook_payload=webhook_payload,
            )
            acl_principals_synced = int(getattr(batch, "acl_principals_synced", 0) or 0)

            process_fn = process_doc_fn or _default_process_document
            rebuild_fn = rebuild_index_fn or _default_rebuild_tenant_index

            for item in getattr(batch, "upserted_items", []) or []:
                ext_id = str(item.external_source_id or "").strip()
                if not ext_id:
                    continue
                norm_acls = normalize_acl_principals(item.acl_principals)
                existing = (
                    db.query(models.Document)
                    .filter(
                        models.Document.tenant_id == conn.tenant_id,
                        models.Document.source_connection_id == conn.id,
                        models.Document.external_source_id == ext_id,
                        models.Document.is_deleted == False,  # noqa: E712
                    )
                    .first()
                )
                if existing is not None:
                    same_version = str(existing.external_version or "") == str(item.external_version or "")
                    existing_acls = normalize_acl_principals(existing.acl_principals_json)
                    if same_version and existing_acls == norm_acls:
                        skipped_count += 1
                        continue
                    if same_version and existing_acls != norm_acls:
                        # Fast-path ACL-only update: zero re-embedding needed.
                        existing.acl_principals_json = norm_acls
                        db.query(models.DocumentChunk).filter(
                            models.DocumentChunk.document_id == existing.id
                        ).update({"acl_principals_json": norm_acls}, synchronize_session=False)
                        acl_updated_count += 1
                        index_dirty = True
                        continue

                    existing.name = item.title or existing.name
                    existing.external_version = str(item.external_version or "")
                    existing.acl_principals_json = norm_acls
                    existing.version = int(existing.version or 1) + 1
                    existing.status = "Processing"
                    db.flush()
                    process_fn(db, existing, item)
                    db.query(models.DocumentChunk).filter(
                        models.DocumentChunk.document_id == existing.id
                    ).update({"acl_principals_json": norm_acls}, synchronize_session=False)
                    upserted_count += 1
                    index_dirty = True
                else:
                    content_bytes = item.file_bytes if item.file_bytes is not None else (item.content or "").encode("utf-8")
                    doc = models.Document(
                        tenant_id=conn.tenant_id,
                        name=item.title or f"{conn.provider}-{ext_id}",
                        file_type=item.mime_type or "text/plain",
                        size=len(content_bytes),
                        status="Processing",
                        source_connection_id=conn.id,
                        external_source_id=ext_id,
                        external_version=str(item.external_version or "1"),
                        acl_principals_json=norm_acls,
                        is_deleted=False,
                    )
                    db.add(doc)
                    db.flush()
                    process_fn(db, doc, item)
                    db.query(models.DocumentChunk).filter(
                        models.DocumentChunk.document_id == doc.id
                    ).update({"acl_principals_json": norm_acls}, synchronize_session=False)
                    upserted_count += 1
                    index_dirty = True

            # Deletion & unshare reconciliation (SI-5.1-A-T04)
            for ext_id in getattr(batch, "deleted_external_ids", []) or []:
                ext_clean = str(ext_id or "").strip()
                if not ext_clean:
                    continue
                docs_to_purge = (
                    db.query(models.Document)
                    .filter(
                        models.Document.tenant_id == conn.tenant_id,
                        models.Document.source_connection_id == conn.id,
                        models.Document.external_source_id == ext_clean,
                        models.Document.is_deleted == False,  # noqa: E712
                    )
                    .all()
                )
                for doc in docs_to_purge:
                    db.query(models.DocumentChunk).filter(
                        models.DocumentChunk.document_id == doc.id
                    ).delete(synchronize_session=False)
                    doc.is_deleted = True
                    doc.acl_principals_json = []
                    deleted_count += 1
                    needs_full_rebuild = True
                    index_dirty = True

            conn.delta_cursor = batch.cursor
            conn.last_synced_at = _utc_now_naive()
            conn.sync_status = "idle"
            conn.last_error = None
            conn.documents_synced_count = (
                db.query(models.Document)
                .filter(
                    models.Document.tenant_id == conn.tenant_id,
                    models.Document.source_connection_id == conn.id,
                    models.Document.is_deleted == False,  # noqa: E712
                )
                .count()
            )
            db.commit()

            if needs_full_rebuild:
                rebuild_fn(db, conn.tenant_id)
            if index_dirty:
                _invalidate_tenant_rag(conn.tenant_id)

            return {
                "status": "completed",
                "source_id": conn.id,
                "documents_upserted": upserted_count,
                "documents_acl_updated": acl_updated_count,
                "documents_deleted": deleted_count,
                "documents_skipped": skipped_count,
                "acl_principals_synced": acl_principals_synced,
            }
        except Exception as exc:
            db.rollback()
            conn = (
                db.query(models.KnowledgeSourceConnection)
                .filter(models.KnowledgeSourceConnection.id == connection_id)
                .first()
            )
            if conn is not None:
                conn.sync_status = "error"
                conn.last_error = str(exc)[:1000]
                db.commit()
            return {"status": "failed", "source_id": connection_id, "error": str(exc)[:500]}

    def disconnect_source(
        self,
        db: Session,
        tenant_id: int,
        connection_id: int,
        *,
        rebuild_index_fn: Optional[Callable[[Session, int], None]] = None,
    ) -> Dict[str, Any]:
        """Disconnect a Live Source and purge all synced documents/chunks (approved SI-5 decision)."""
        conn = (
            db.query(models.KnowledgeSourceConnection)
            .filter(
                models.KnowledgeSourceConnection.id == connection_id,
                models.KnowledgeSourceConnection.tenant_id == tenant_id,
            )
            .first()
        )
        if conn is None:
            return {"status": "not_found", "documents_purged": 0}

        docs = (
            db.query(models.Document)
            .filter(
                models.Document.tenant_id == tenant_id,
                models.Document.source_connection_id == conn.id,
                models.Document.is_deleted == False,  # noqa: E712
            )
            .all()
        )
        purged = 0
        for doc in docs:
            db.query(models.DocumentChunk).filter(
                models.DocumentChunk.document_id == doc.id
            ).delete(synchronize_session=False)
            doc.is_deleted = True
            doc.acl_principals_json = []
            purged += 1

        db.delete(conn)
        db.commit()

        rebuild_fn = rebuild_index_fn or _default_rebuild_tenant_index
        if purged > 0:
            rebuild_fn(db, tenant_id)
        _invalidate_tenant_rag(tenant_id)
        return {"status": "disconnected", "documents_purged": purged}


def sync_all_due_sources_impl(db: Session) -> Dict[str, Any]:
    """Run incremental delta sync across all enabled sources for active tenants."""
    if not is_knowledge_sync_workers_enabled():
        return {"status": "skipped", "reason": "knowledge_sync_disabled", "processed": 0}
    orchestrator = KnowledgeSyncOrchestrator()
    sources = (
        db.query(models.KnowledgeSourceConnection)
        .filter(models.KnowledgeSourceConnection.enabled == True)  # noqa: E712
        .all()
    )
    results = []
    for src in sources:
        if is_tenant_suspended(db, src.tenant_id):
            continue
        results.append(orchestrator.sync_source(db, src.id))
    return {"status": "ok", "processed": len(results), "results": results}


try:
    from celery_app import celery_app

    @celery_app.task(name="services.knowledge_sync.orchestrator.sync_all_due_sources")
    def sync_all_due_sources() -> Dict[str, Any]:
        from database import SessionLocal

        db = SessionLocal()
        try:
            return sync_all_due_sources_impl(db)
        finally:
            db.close()
except Exception:  # pragma: no cover - celery optional in minimal test envs
    pass
