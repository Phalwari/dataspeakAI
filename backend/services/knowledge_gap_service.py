"""Knowledge Gap capture, clustering and closed-loop FAQ publishing (Phase FE-2).

Privacy contract: a question is passed through ``mask_pii_text`` before it is
hashed, stored or logged. Nothing in this module ever logs question text or
answers; failures are logged by exception class only.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from services.pii_service import mask_pii_text

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 2000
PUBLIC_CHANNELS = {"widget", "voice"}
VALID_CHANNELS = {"dashboard", "widget", "voice"}
CAPTURE_STATUSES = {"unsupported", "unverified"}

FAQ_DOCUMENT_NAMES = {
    "public": "Verified_Support_FAQ.md",
    "internal": "Verified_Internal_FAQ.md",
}
FAQ_TITLES = {
    "public": "# Verified Support FAQ\n",
    "internal": "# Verified Internal FAQ\n",
}

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def autocapture_enabled() -> bool:
    return os.getenv("KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}


def scrub_question(question: str) -> str:
    """PII-mask, trim and bound a raw question. Always the first step."""
    scrubbed = mask_pii_text(question or "").strip()
    return scrubbed[:MAX_QUESTION_CHARS]


def normalize_question(scrubbed: str) -> str:
    lowered = (scrubbed or "").lower()
    no_punct = _PUNCT_RE.sub(" ", lowered)
    return _SPACE_RE.sub(" ", no_punct).strip()


def question_hash(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def default_visibility(source_channel: str) -> str:
    return "public" if source_channel in PUBLIC_CHANNELS else "internal"


# ``unverified`` reasons that describe our own infrastructure (embedding timeout or
# outage), not a knowledge gap: the answer may be fully correct and cited.
_INFRA_UNVERIFIED_PREFIXES = (
    "grounding verification unavailable",
    "grounding embedding budget exceeded",
    "no response text or no retrieved chunks",
)
_INFRA_UNVERIFIED_MARKERS = ("timeout", "timed out", "deadline", "budget exceeded", "unavailable", "connection")


def is_infra_unverified_reason(unverified_reason: Optional[str]) -> bool:
    """True when an ``unverified`` grounding status was caused by infrastructure."""
    reason = (unverified_reason or "").strip().lower()
    if not reason:
        return False
    return reason.startswith(_INFRA_UNVERIFIED_PREFIXES) or any(m in reason for m in _INFRA_UNVERIFIED_MARKERS)


def should_capture(
    abstained: bool,
    grounding_status: Optional[str],
    had_rag_evidence: bool,
    unverified_reason: Optional[str] = None,
) -> Optional[str]:
    """Return the capture reason for a finished answer, or ``None`` to skip.

    Only knowledge abstentions and unsupported/unverified answers that were built
    on retrieved documents count. Guardrail refusals use a separate trace and never
    reach here; SQL-only answers and supported answers are skipped so the queue is
    not flooded. ``unverified`` answers whose reason is an infrastructure failure
    (embedding timeout/outage) are skipped too: they say nothing about the KB.
    """
    if not autocapture_enabled():
        return None
    if abstained:
        return "abstained"
    status = (grounding_status or "").strip().lower()
    if had_rag_evidence and status in CAPTURE_STATUSES:
        if status == "unverified" and is_infra_unverified_reason(unverified_reason):
            return None
        return status
    return None


def _increment(gap: models.KnowledgeGap) -> None:
    gap.occurrence_count = (gap.occurrence_count or 0) + 1
    gap.last_seen_at = _utc_now()
    if gap.status == "resolved":
        # The published answer did not satisfy a new asker: reopen for review.
        gap.status = "open"


def capture_knowledge_gap(
    db: Session,
    tenant_id: int,
    question: str,
    source_channel: str,
    reason: str,
) -> Optional[models.KnowledgeGap]:
    """Upsert a PII-scrubbed gap clustered on ``(tenant_id, normalized_hash)``.

    Never raises: capture must not affect the answer path.
    """
    try:
        if not tenant_id or source_channel not in VALID_CHANNELS:
            return None
        scrubbed = scrub_question(question)
        normalized = normalize_question(scrubbed)
        if not normalized:
            return None
        digest = question_hash(normalized)

        def _existing() -> Optional[models.KnowledgeGap]:
            return db.query(models.KnowledgeGap).filter(
                models.KnowledgeGap.tenant_id == tenant_id,
                models.KnowledgeGap.normalized_hash == digest,
            ).first()

        gap = _existing()
        if gap is not None:
            _increment(gap)
            db.flush()
            return gap

        try:
            with db.begin_nested():
                gap = models.KnowledgeGap(
                    tenant_id=tenant_id,
                    normalized_hash=digest,
                    scrubbed_question=scrubbed,
                    source_channel=source_channel,
                    capture_reason=reason,
                    visibility=default_visibility(source_channel),
                    occurrence_count=1,
                    status="open",
                    last_seen_at=_utc_now(),
                )
                db.add(gap)
                db.flush()
            return gap
        except IntegrityError:
            # A concurrent capture inserted the same cluster first: count this one.
            gap = _existing()
            if gap is None:
                return None
            _increment(gap)
            db.flush()
            return gap
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("knowledge gap capture failed: %s", type(exc).__name__)
        return None


def run_capture_in_new_session(tenant_id: int, question: str, source_channel: str, reason: str, bind=None) -> None:
    """Background entry point used by chat/widget hooks; owns its own session.

    ``bind`` is the request session's engine/connection so capture lands in the
    same database as the answer (identical to ``SessionLocal`` in production).
    """
    if bind is not None:
        db = Session(bind=bind)
    else:
        from database import SessionLocal

        db = SessionLocal()
    try:
        gap = capture_knowledge_gap(db, tenant_id, question, source_channel, reason)
        if gap is not None:
            db.commit()
        else:
            db.rollback()
    except Exception as exc:
        db.rollback()
        logger.warning("knowledge gap capture commit failed: %s", type(exc).__name__)
    finally:
        db.close()


def schedule_gap_capture(
    *,
    tenant_id: Optional[int],
    question: str,
    source_channel: str,
    abstained: bool,
    grounding_status: Optional[str],
    had_rag_evidence: bool,
    background_tasks=None,
    bind=None,
    unverified_reason: Optional[str] = None,
) -> Optional[str]:
    """Decide and schedule a capture after an answer has been committed.

    Runs off the request session: via ``BackgroundTasks`` when available, else on
    the running event loop's executor (streaming completions), else inline in a
    fresh session (sync paths without ``BackgroundTasks``; one small upsert).
    Never raises. Returns the capture reason when one was scheduled.
    """
    try:
        if not tenant_id or not question:
            return None
        reason = should_capture(abstained, grounding_status, had_rag_evidence, unverified_reason)
        if not reason:
            return None
        args = (tenant_id, question, source_channel, reason, bind)
        if background_tasks is not None:
            background_tasks.add_task(run_capture_in_new_session, *args)
            return reason
        try:
            import asyncio

            loop = asyncio.get_running_loop()
            loop.run_in_executor(None, run_capture_in_new_session, *args)
        except RuntimeError:
            run_capture_in_new_session(*args)
        return reason
    except Exception as exc:
        logger.warning("knowledge gap scheduling failed: %s", type(exc).__name__)
        return None


# ---------------------------------------------------------------------------
# Closed loop: resolve a gap into a managed FAQ document
# ---------------------------------------------------------------------------

class GapAlreadyClosed(Exception):
    pass


def _faq_lock(tenant_id: int) -> ExitStack:
    """Serialize FAQ appends and gap resolution per tenant, in-process and cross-process.

    One lock for both FAQ documents so two resolves of the same gap with different
    visibilities cannot both publish.
    """
    from search.generation_manager import ProcessTenantLock, get_tenant_generation_lock

    stack = ExitStack()
    try:
        stack.enter_context(get_tenant_generation_lock(tenant_id, "managed_faq"))
        stack.enter_context(ProcessTenantLock(
            os.path.join("vector_store", f"tenant_{tenant_id}", ".managed_faq.lock")
        ))
        return stack
    except BaseException:
        stack.close()
        raise


def managed_faq_document(db: Session, tenant_id: int, visibility: str) -> Optional[models.Document]:
    """The tenant's live managed FAQ for ``visibility``, or ``None``.

    A managed FAQ is identified by being the resolution target of a knowledge gap,
    not by its file name alone: a user-uploaded file with the same name (which the
    upload path auto-publishes to every widget key) must never receive answers.
    """
    referenced = db.query(models.KnowledgeGap.resolved_document_id).filter(
        models.KnowledgeGap.tenant_id == tenant_id,
        models.KnowledgeGap.resolved_document_id.isnot(None),
    )
    return db.query(models.Document).filter(
        models.Document.tenant_id == tenant_id,
        models.Document.name == FAQ_DOCUMENT_NAMES[visibility],
        models.Document.is_deleted == False,  # noqa: E712
        models.Document.id.in_(referenced),
    ).order_by(models.Document.id.asc()).first()


def is_managed_internal_faq(db: Session, tenant_id: int, document_id: int) -> bool:
    doc = managed_faq_document(db, tenant_id, "internal")
    return doc is not None and doc.id == document_id


def bind_public_faq_to_widget_key(db: Session, widget_key: models.WidgetKey) -> bool:
    """Publish the tenant's managed public FAQ to a newly created widget key (no commit)."""
    doc = managed_faq_document(db, widget_key.tenant_id, "public")
    if doc is None:
        return False
    exists = db.query(models.WidgetKeyDocument).filter(
        models.WidgetKeyDocument.widget_key_id == widget_key.id,
        models.WidgetKeyDocument.document_id == doc.id,
    ).first()
    if exists is None:
        db.add(models.WidgetKeyDocument(widget_key_id=widget_key.id, document_id=doc.id))
    return True


def _find_or_create_faq_document(db: Session, tenant_id: int, visibility: str) -> models.Document:
    doc = managed_faq_document(db, tenant_id, visibility)
    if doc is not None:
        return doc
    name = FAQ_DOCUMENT_NAMES[visibility]

    from services.embedding_provider import get_active_embedding_model_name

    doc = models.Document(
        tenant_id=tenant_id,
        name=name,
        file_type="MD",
        size=0,
        status="Processing",
        progress_step="queued",
        embedding_model=get_active_embedding_model_name(),
        version=0,
        embeddings_count=0,
        progress=0.05,
        last_heartbeat_at=datetime.utcnow(),
        is_deleted=False,
    )
    db.add(doc)
    db.flush()
    return doc


def _read_current_faq(doc: models.Document, visibility: str) -> str:
    if not doc.storage_key and not doc.content_sha256:
        return FAQ_TITLES[visibility]
    from services.storage import storage_service

    path = storage_service.materialize_file(
        doc.tenant_id,
        doc.id,
        doc.content_sha256 or "",
        filename=doc.name,
        storage_key=doc.storage_key,
    )
    if not path or not os.path.exists(path):
        # Never silently drop earlier answers: refuse rather than overwrite.
        raise RuntimeError("Managed FAQ original is missing from storage")
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _sync_widget_bindings(db: Session, doc: models.Document, visibility: str) -> None:
    if visibility == "public":
        bound = {
            row[0]
            for row in db.query(models.WidgetKeyDocument.widget_key_id)
            .filter(models.WidgetKeyDocument.document_id == doc.id)
            .all()
        }
        keys = db.query(models.WidgetKey).filter(
            models.WidgetKey.tenant_id == doc.tenant_id,
            models.WidgetKey.enabled == True,  # noqa: E712
        ).all()
        for wk in keys:
            if wk.id not in bound:
                db.add(models.WidgetKeyDocument(widget_key_id=wk.id, document_id=doc.id))
    else:
        db.query(models.WidgetKeyDocument).filter(
            models.WidgetKeyDocument.document_id == doc.id
        ).delete(synchronize_session=False)


def _format_section(question: str, answer: str) -> str:
    heading = " ".join(question.split())
    return f"\n## {heading}\n\n{answer.strip()}\n"


def resolve_gap_to_kb(
    db: Session,
    gap: models.KnowledgeGap,
    answer_markdown: str,
    visibility: str,
    actor: models.User,
    question_override: Optional[str] = None,
) -> dict:
    """Append a curated answer to the tenant's managed FAQ and re-index it.

    The FAQ metadata, widget bindings and gap resolution are committed together;
    indexing then runs synchronously so the very next question can retrieve it.
    Returns ``{"document_id", "index_status"}``.
    """
    if gap.status != "open":
        raise GapAlreadyClosed(gap.status)
    if visibility not in FAQ_DOCUMENT_NAMES:
        raise ValueError("invalid visibility")

    from services.storage import storage_service

    question = scrub_question(question_override) if question_override and question_override.strip() else gap.scrubbed_question
    # The answer is staff-authored and is published as written (it may carry
    # intentional contact details); the copy kept on the gap row is scrubbed so
    # ``knowledge_gaps`` never holds raw PII.
    answer = (answer_markdown or "").strip()
    if not answer or not question:
        raise ValueError("answer and question are required")

    tenant_id = gap.tenant_id
    with _faq_lock(tenant_id):
        # Re-check under the lock: a concurrent resolve of the same gap may have won.
        db.refresh(gap)
        if gap.status != "open":
            raise GapAlreadyClosed(gap.status)
        doc = _find_or_create_faq_document(db, tenant_id, visibility)
        content = _read_current_faq(doc, visibility) + _format_section(question, answer)
        data = content.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()

        fd, tmp_path = tempfile.mkstemp(suffix=".md")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            stored_path = storage_service.store_file(tenant_id, doc.id, tmp_path, digest, filename=doc.name)
        finally:
            # store_file copies/uploads to a content-addressed key, never the temp path.
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

        doc.storage_key = stored_path
        doc.content_sha256 = digest
        doc.size = len(data)
        doc.version = (doc.version or 0) + 1
        doc.status = "Processing"
        doc.progress_step = "queued"
        doc.error_message = None
        doc.progress = 0.05
        doc.last_heartbeat_at = datetime.utcnow()

        _sync_widget_bindings(db, doc, visibility)

        gap.status = "resolved"
        gap.visibility = visibility
        gap.curated_answer = mask_pii_text(answer)
        gap.resolved_document_id = doc.id
        gap.resolved_by_user_id = actor.id
        gap.resolved_at = _utc_now()
        db.commit()
        doc_id = doc.id

        # Synchronous indexing: the next turn must retrieve the answer (phase gate).
        from routers.documents import process_document

        index_status = "Failed"
        try:
            process_document(doc_id, stored_path, tenant_id, 512, 50, "fixed", db)
        except Exception as exc:
            logger.warning("managed FAQ indexing failed: %s", type(exc).__name__)

    db.expire_all()
    refreshed = db.query(models.Document).filter(models.Document.id == doc_id).first()
    if refreshed is not None:
        index_status = refreshed.status or index_status

    try:
        from services.llm_cache_service import llm_cache
        llm_cache.bump_tenant_doc_epoch(tenant_id)
    except Exception:
        pass

    return {"document_id": doc_id, "index_status": index_status}
