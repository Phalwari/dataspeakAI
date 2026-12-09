import logging
from celery_app import celery_app
from database import SessionLocal

logger = logging.getLogger(__name__)


def _retry_transient(task, exc, db, document_id):
    """Retry transport/lock failures; malformed documents need user correction."""
    from sqlalchemy.exc import OperationalError
    import httpx
    import requests
    import models
    transient = isinstance(exc, (TimeoutError, ConnectionError, OperationalError,
                                 httpx.TransportError, requests.ConnectionError,
                                 requests.Timeout))
    if transient and task.request.retries < task.max_retries:
        db.rollback()
        doc = db.get(models.Document, document_id)
        if doc and not doc.is_deleted:
            doc.progress_step = "retrying"
            db.commit()
            raise task.retry(exc=exc, countdown=30 * (2 ** task.request.retries))
    raise exc

@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def process_document_task(self, document_id: int, file_path: str, tenant_id: int, chunk_size: int, chunk_overlap: int, strategy: str):
    """
    Celery background task wrapper for processing document uploads.
    """
    import os
    import models
    from services.storage import storage_service

    db = SessionLocal()
    try:
        resolved_path = file_path
        if not resolved_path or not os.path.exists(resolved_path):
            doc = db.query(models.Document).filter(
                models.Document.id == document_id,
                models.Document.tenant_id == tenant_id,
                models.Document.is_deleted == False,
            ).first()
            if doc:
                materialized = storage_service.materialize_file(
                    tenant_id,
                    doc.id,
                    doc.content_sha256 or "",
                    filename=doc.name,
                    storage_key=file_path or doc.storage_key,
                )
                if materialized:
                    resolved_path = materialized

        from routers.documents import process_document
        process_document(document_id, resolved_path, tenant_id, chunk_size, chunk_overlap, strategy, db)
    except Exception as exc:
        logger.error("Document %s ingestion failed (%s)", document_id, type(exc).__name__)
        _retry_transient(self, exc, db, document_id)
    finally:
        db.close()

@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def reindex_document_task(self, document_id: int, tenant_id: int):
    """
    Celery background task wrapper for re-embedding stored document chunks.
    """
    db = SessionLocal()
    try:
        from routers.documents import reembed_stored_chunks
        reembed_stored_chunks(document_id, tenant_id, db)
    except Exception as exc:
        logger.error("Document %s reindex failed (%s)", document_id, type(exc).__name__)
        _retry_transient(self, exc, db, document_id)
    finally:
        db.close()


@celery_app.task(bind=True, max_retries=2, default_retry_delay=30)
def sync_connector_task(self, installation_id: int, sync_type: str = "incremental"):
    """Celery background task wrapper for connector syncs (FE-3)."""
    db = SessionLocal()
    try:
        from services.connectors.shopify_connector import sync_connector_installation
        return sync_connector_installation(db, installation_id, sync_type=sync_type)
    finally:
        db.close()
