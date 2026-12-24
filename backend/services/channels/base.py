"""Shared governance core for Slack, Microsoft Teams, and WhatsApp Business (SI-4).

Centralizes:
- MESSAGING_CHANNELS_ENABLED kill-switch (503)
- Tenant suspension drop (403)
- Fernet secret encryption / decryption helpers
- Restart-safe webhook event/message deduplication (channel_webhook_events)
- Explicit ChannelUserBinding + verified-email auto-binding (fail-closed otherwise)
- Governed BI execution enforcing UserDatabaseAccess + RLS/CLS AST + PII masking
- HITL ActionApprovalRequest resolution (Tenant Admin RBAC + idempotent)
- SupportEscalation claim / reply routing + resolution hook registration
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from crypto import decrypt_password, encrypt_password
from dependencies import is_tenant_suspended
from services import pii_service
from services.action_engine import (
    ActionEngineError,
    GovernedActionEngine,
    register_resolution_hook,
)

logger = logging.getLogger(__name__)

_ADMIN_ROLES = {"admin", "superadmin"}
_channel_resolution_hook_registered = False
_outbound_notification_hooks: List[Callable[[Dict[str, Any]], None]] = []


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ChannelError(Exception):
    """Structured error raised by messaging channel governance checks."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


def is_messaging_channels_enabled() -> bool:
    return os.getenv("MESSAGING_CHANNELS_ENABLED", "true").strip().lower() in ("1", "true", "yes")


def ensure_channels_enabled_and_tenant_active(db: Session, tenant_id: Optional[int]) -> None:
    if not is_messaging_channels_enabled():
        raise ChannelError(503, "channels_disabled", "Messaging channels are currently disabled.")
    if not tenant_id:
        raise ChannelError(403, "tenant_required", "Tenant context is required.")
    if is_tenant_suspended(db, tenant_id):
        raise ChannelError(403, "tenant_suspended", "Tenant is suspended; channel request dropped.")


def encrypt_channel_secret(raw: Optional[str]) -> Optional[str]:
    if raw is None or raw == "":
        return None
    return encrypt_password(raw)


def decrypt_channel_secret(ciphertext: Optional[str]) -> Optional[str]:
    if not ciphertext:
        return None
    return decrypt_password(ciphertext)


def mask_text(text: str) -> str:
    masked = pii_service.mask_pii_text(text or "")
    if isinstance(masked, tuple):
        masked = masked[0]
    return str(masked)


def record_or_check_webhook_event(
    db: Session,
    *,
    tenant_id: int,
    provider: str,
    external_event_id: str,
) -> bool:
    """Persist an external event/message ID atomically.

    Returns True if newly recorded, False if it was already processed (duplicate/replay).
    Uses a savepoint so IntegrityError never rolls back unrelated session work.
    """
    event_id = (external_event_id or "").strip()
    if not event_id:
        return True
    try:
        with db.begin_nested():
            db.add(
                models.ChannelWebhookEvent(
                    tenant_id=tenant_id,
                    provider=provider,
                    external_event_id=event_id[:191],
                    status="processed",
                    created_at=_utc_now_naive(),
                )
            )
            db.flush()
        db.commit()
        return True
    except IntegrityError:
        return False


def resolve_bound_user(
    db: Session,
    *,
    installation: models.ChannelInstallation,
    external_user_id: str,
    verified_email: Optional[str] = None,
) -> models.User:
    """Resolve an external Slack/Teams user to an active tenant User.

    Policy (approved in SI-4 design):
    1. Active explicit ChannelUserBinding wins.
    2. If missing and verified_email matches an active, verified User in the same tenant,
       auto-create ChannelUserBinding(verified_via='verified_email').
    3. Otherwise fail closed with 403.
    """
    ext_uid = (external_user_id or "").strip()
    if not ext_uid:
        raise ChannelError(403, "user_not_bound", "External user identity is missing.")

    binding = (
        db.query(models.ChannelUserBinding)
        .filter(
            models.ChannelUserBinding.tenant_id == installation.tenant_id,
            models.ChannelUserBinding.provider == installation.provider,
            models.ChannelUserBinding.external_user_id == ext_uid,
            models.ChannelUserBinding.is_active.is_(True),
        )
        .first()
    )
    if binding is not None:
        user = (
            db.query(models.User)
            .filter(
                models.User.id == binding.user_id,
                models.User.tenant_id == installation.tenant_id,
                models.User.is_active.is_(True),
            )
            .first()
        )
        if user is not None:
            return user
        raise ChannelError(403, "bound_user_inactive", "Linked DataSpeakAI user is inactive.")

    email_norm = (verified_email or "").strip().lower()
    if email_norm:
        user = (
            db.query(models.User)
            .filter(
                models.User.tenant_id == installation.tenant_id,
                func.lower(models.User.email) == email_norm,
                models.User.is_active.is_(True),
                models.User.is_verified.is_(True),
            )
            .first()
        )
        if user is not None:
            try:
                with db.begin_nested():
                    db.add(
                        models.ChannelUserBinding(
                            tenant_id=installation.tenant_id,
                            installation_id=installation.id,
                            provider=installation.provider,
                            external_user_id=ext_uid,
                            external_email=email_norm,
                            user_id=user.id,
                            verified_via="verified_email",
                            is_active=True,
                            created_at=_utc_now_naive(),
                            updated_at=_utc_now_naive(),
                        )
                    )
                    db.flush()
                db.commit()
            except IntegrityError:
                pass
            return user

    raise ChannelError(
        403,
        "user_not_bound",
        "Your account is not linked to an active DataSpeakAI user in this workspace.",
    )


def _is_tenant_admin(user: models.User) -> bool:
    return (user.role or "").strip().lower() in _ADMIN_ROLES


def _resolve_authorized_connection(
    db: Session,
    *,
    user: models.User,
    connection_id: Optional[int] = None,
) -> Optional[models.DatabaseConnection]:
    q = db.query(models.DatabaseConnection).filter(
        models.DatabaseConnection.tenant_id == user.tenant_id
    )
    if connection_id is not None:
        conn = q.filter(models.DatabaseConnection.id == connection_id).first()
        if conn is None:
            raise ChannelError(404, "db_not_found", "Database connection not found.")
        if not _is_tenant_admin(user):
            has_access = (
                db.query(models.UserDatabaseAccess)
                .filter(
                    models.UserDatabaseAccess.user_id == user.id,
                    models.UserDatabaseAccess.connection_id == conn.id,
                )
                .first()
            )
            if has_access is None:
                raise ChannelError(403, "db_access_denied", "You do not have access to this database.")
        return conn

    if _is_tenant_admin(user):
        return q.order_by(models.DatabaseConnection.id.asc()).first()

    access = (
        db.query(models.UserDatabaseAccess)
        .filter(models.UserDatabaseAccess.user_id == user.id)
        .order_by(models.UserDatabaseAccess.connection_id.asc())
        .first()
    )
    if access is None:
        return None
    return q.filter(models.DatabaseConnection.id == access.connection_id).first()


def _mask_rows_for_egress(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    masked_rows: List[Dict[str, Any]] = []
    for row in rows:
        masked_row: Dict[str, Any] = {}
        for k, v in row.items():
            if isinstance(v, str):
                masked_row[k] = mask_text(v)
            else:
                masked_row[k] = v
        masked_rows.append(masked_row)
    return masked_rows


def run_governed_channel_bi(
    db: Session,
    *,
    user: models.User,
    question: str,
    connection_id: Optional[int] = None,
    sql_override: Optional[str] = None,
    bi_runner: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute a conversational BI query under the bound user's RBAC, RLS/CLS, and PII masking."""
    ensure_channels_enabled_and_tenant_active(db, user.tenant_id)
    if bi_runner is not None:
        raw = bi_runner(db=db, user=user, question=question, connection_id=connection_id)
        rows = _mask_rows_for_egress(raw.get("rows") or [])
        answer = mask_text(str(raw.get("answer") or ""))
        return {
            "answer": answer,
            "rows": rows,
            "columns": list(raw.get("columns") or []),
            "sql": raw.get("sql"),
            "citations": list(raw.get("citations") or []),
            "rls_enforced": bool(raw.get("rls_enforced", True)),
        }

    conn = _resolve_authorized_connection(db, user=user, connection_id=connection_id)
    if sql_override:
        if conn is None:
            raise ChannelError(403, "db_access_denied", "No authorized database connection available.")
        from services.sql_engine import execute_safe_sql

        res = execute_safe_sql(
            conn,
            sql_override,
            db_session=db,
            current_user=user,
        )
        rows = _mask_rows_for_egress(res.get("rows") or [])
        columns = list(res.get("columns") or [])
        count = int(res.get("count", len(rows)))
        if rows:
            preview = "; ".join(
                ", ".join(f"{k}={v}" for k, v in row.items()) for row in rows[:5]
            )
            answer = f"Returned {count} row(s): {preview}"
        else:
            answer = "Query executed with 0 matching rows."
        return {
            "answer": mask_text(answer),
            "rows": rows,
            "columns": columns,
            "sql": sql_override,
            "citations": [{"source": conn.name, "type": "database"}],
            "rls_enforced": True,
        }

    # Knowledge-base fallback (tenant-scoped documents, PII masked)
    q_terms = {t.lower() for t in (question or "").split() if len(t) >= 3}
    docs = (
        db.query(models.Document)
        .filter(models.Document.tenant_id == user.tenant_id)
        .order_by(models.Document.id.desc())
        .limit(20)
        .all()
    )
    citations: List[Dict[str, Any]] = []
    snippets: List[str] = []
    for doc in docs:
        if getattr(doc, "is_deleted", False):
            continue
        name = getattr(doc, "name", None) or getattr(doc, "filename", None) or f"Doc #{doc.id}"
        if not q_terms or any(t in name.lower() for t in q_terms):
            citations.append({"document_id": doc.id, "filename": name, "type": "document"})
            if len(citations) <= 3:
                snippets.append(name)
    if snippets:
        answer = f"Found matching knowledge sources: {', '.join(snippets)}."
    else:
        answer = (
            f"Processed governed BI request on '{conn.name}'."
            if conn is not None
            else "No authorized database or matching knowledge source found."
        )
        if conn is not None:
            citations.append({"source": conn.name, "type": "database"})
    return {
        "answer": mask_text(answer),
        "rows": [],
        "columns": [],
        "sql": None,
        "citations": citations,
        "rls_enforced": True,
    }


def resolve_channel_approval(
    db: Session,
    *,
    user: models.User,
    approval_id: int,
    decision: str,
    decision_reason: Optional[str] = None,
    engine: Optional[GovernedActionEngine] = None,
) -> Dict[str, Any]:
    """Approve or reject an ActionApprovalRequest from Slack/Teams with Admin RBAC + idempotency."""
    ensure_channels_enabled_and_tenant_active(db, user.tenant_id)
    if not _is_tenant_admin(user):
        raise ChannelError(403, "admin_required", "Tenant Admin privileges are required to decide approvals.")
    action_engine = engine or GovernedActionEngine()
    try:
        if decision == "approve":
            return action_engine.approve_request(
                db,
                tenant_id=user.tenant_id,
                approval_id=approval_id,
                approver=user,
                decision_reason=decision_reason,
            )
        if decision == "reject":
            return action_engine.reject_request(
                db,
                tenant_id=user.tenant_id,
                approval_id=approval_id,
                approver=user,
                decision_reason=decision_reason,
            )
    except ActionEngineError as exc:
        raise ChannelError(exc.status_code, exc.code, exc.detail) from exc
    raise ChannelError(400, "invalid_decision", f"Unsupported approval decision: {decision}")


def claim_or_reply_escalation(
    db: Session,
    *,
    user: models.User,
    escalation_id: int,
    action: str,
    content: Optional[str] = None,
) -> Dict[str, Any]:
    """Claim or reply to a SupportEscalation from Slack/Teams."""
    ensure_channels_enabled_and_tenant_active(db, user.tenant_id)
    esc = (
        db.query(models.SupportEscalation)
        .filter(
            models.SupportEscalation.id == escalation_id,
            models.SupportEscalation.tenant_id == user.tenant_id,
        )
        .first()
    )
    if esc is None:
        raise ChannelError(404, "escalation_not_found", "Support escalation not found.")

    if action == "claim":
        if esc.status == "open":
            esc.status = "in_progress"
        esc.assigned_user_id = user.id
        msg = models.SupportEscalationMessage(
            escalation_id=esc.id,
            tenant_id=user.tenant_id,
            sender_role="system",
            sender_user_id=user.id,
            content_masked=mask_text(f"Escalation #{esc.id} claimed by {user.email}."),
        )
        db.add(msg)
        db.commit()
        db.refresh(esc)
        return {"ok": True, "escalation_id": esc.id, "status": esc.status, "assigned_user_id": esc.assigned_user_id}

    if action == "reply":
        reply_body = (content or "").strip()
        if not reply_body:
            raise ChannelError(400, "empty_reply", "Reply content cannot be empty.")
        if esc.status == "open":
            esc.status = "in_progress"
            esc.assigned_user_id = user.id
        msg = models.SupportEscalationMessage(
            escalation_id=esc.id,
            tenant_id=user.tenant_id,
            sender_role="agent",
            sender_user_id=user.id,
            content_masked=mask_text(reply_body),
        )
        db.add(msg)
        db.commit()
        db.refresh(msg)
        delivery_status: Optional[str] = None
        if esc.channel == "whatsapp":
            from services.channels import whatsapp_adapter

            delivery = whatsapp_adapter.deliver_escalation_reply(db, esc, msg)
            delivery_status = "delivered" if delivery.get("delivered") else "failed"
        return {
            "ok": True,
            "escalation_id": esc.id,
            "message_id": msg.id,
            "status": esc.status,
            "delivery_status": delivery_status,
        }

    raise ChannelError(400, "invalid_action", f"Unsupported escalation action: {action}")


def register_outbound_notification_hook(hook: Callable[[Dict[str, Any]], None]) -> None:
    if hook not in _outbound_notification_hooks:
        _outbound_notification_hooks.append(hook)


def _on_action_resolution(payload: Dict[str, Any]) -> None:
    for hook in list(_outbound_notification_hooks):
        try:
            hook(payload)
        except Exception as exc:
            logger.warning("Channel resolution hook error: %s", exc)


def register_channel_resolution_hooks() -> None:
    """Idempotently attach SI-4 channel notification dispatch to GovernedActionEngine."""
    global _channel_resolution_hook_registered
    if not _channel_resolution_hook_registered:
        register_resolution_hook(_on_action_resolution)
        _channel_resolution_hook_registered = True


def execute_channel_rag_search(
    db: Session,
    *,
    tenant_id: int,
    user: Optional[models.User],
    query: str,
    top_k: int = 5,
    extra_groups: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Execute Hybrid RAG for Slack/Teams channels enforcing source ACL parity (SI-5.1-B-T02)."""
    from routers.chat import retrieve_rag_chunks
    from services.knowledge_sync.acl import resolve_caller_principals

    principals = resolve_caller_principals(
        db,
        tenant_id=tenant_id,
        user=user,
        is_widget=(user is None),
        extra_groups=extra_groups,
    )
    return retrieve_rag_chunks(
        query=query,
        tenant_id=tenant_id,
        db=db,
        top_k=top_k,
        caller_principals=principals,
    ) or []
