"""FE-5 Rich Profile Expansion Seeder (Shopify Warehouse, VoiceConfig & Sample Rows)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import models
from services.connectors.shopify_connector import (
    NorthStarFixtureTransport,
    load_northstar_fixture,
    sync_connector_installation,
)
from services.connectors.warehouse import ConnectorWarehouseManager


def _normalized_hash(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()[:32]


def seed_expansion_artifacts(
    db,
    *,
    tenants_by_slug: Dict[str, models.Tenant],
    widget_keys_by_slug: Dict[str, models.WidgetKey],
    admin_users_by_slug: Dict[str, models.User],
    superadmin_user: Optional[models.User] = None,
    sqlite_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Seed FE-1..FE-4 expansion showcase artifacts for the 3 enterprise tenants:
    - NorthStar Commerce: deterministic Shopify SQLite warehouse + allow_connector_tools=True
    - CloudPulse, NorthStar, MedVista: VoiceConfig on each widget key
    - Sample PII-masked KnowledgeGap, VoiceCallSession/Turn, SupportEscalation, PlatformAuditLog
    """
    summary: Dict[str, Any] = {
        "shopify_installation_id": None,
        "shopify_records_synced": 0,
        "voice_configs": 0,
        "knowledge_gaps": 0,
        "voice_sessions": 0,
        "support_escalations": 0,
        "platform_audit_logs": 0,
    }

    # 1. NorthStar Commerce deterministic Shopify SQLite warehouse
    northstar = tenants_by_slug.get("northstar")
    wk_ns = widget_keys_by_slug.get("northstar")
    if northstar is not None and wk_ns is not None:
        wk_ns.allow_connector_tools = True
        db.flush()

        inst = (
            db.query(models.ConnectorInstallation)
            .filter(
                models.ConnectorInstallation.tenant_id == northstar.id,
                models.ConnectorInstallation.provider == "shopify",
                models.ConnectorInstallation.external_account_id == "northstar.myshopify.com",
            )
            .first()
        )
        if inst is None:
            inst = models.ConnectorInstallation(
                tenant_id=northstar.id,
                provider="shopify",
                external_account_id="northstar.myshopify.com",
                status="active",
            )
            db.add(inst)
            db.flush()

        # Ensure ConnectorWarehouseManager uses the standard sandbox directory
        _ = ConnectorWarehouseManager()
        sync_res = sync_connector_installation(
            db,
            inst.id,
            sync_type="initial",
            graphql_transport=NorthStarFixtureTransport(load_northstar_fixture()),
        )
        summary["shopify_installation_id"] = inst.id
        summary["shopify_records_synced"] = int(sync_res.get("records_synced", 0))

    # 2. VoiceConfig on all 3 widgets
    voice_profiles = {
        "cloudpulse": {
            "greeting_text": "Welcome to CloudPulse Support. Ask about plans, SLAs, or say 'speak to an agent' anytime.",
            "voice_name": "en-US-AriaNeural",
        },
        "northstar": {
            "greeting_text": "Welcome to NorthStar Commerce. I can check product stock or look up your order status.",
            "voice_name": "en-US-GuyNeural",
        },
        "medvista": {
            "greeting_text": "Welcome to MedVista Clinical Group. Privacy-strict voice support is active.",
            "voice_name": "en-US-JennyNeural",
        },
    }
    for slug, cfg in voice_profiles.items():
        tenant = tenants_by_slug.get(slug)
        wk = widget_keys_by_slug.get(slug)
        if tenant is None or wk is None:
            continue
        existing_vc = (
            db.query(models.VoiceConfig)
            .filter(models.VoiceConfig.widget_key_id == wk.id)
            .first()
        )
        if existing_vc is None:
            db.add(
                models.VoiceConfig(
                    tenant_id=tenant.id,
                    widget_key_id=wk.id,
                    enabled=True,
                    web_voice_enabled=True,
                    twilio_enabled=False,
                    greeting_text=cfg["greeting_text"],
                    voice_name=cfg["voice_name"],
                )
            )
        else:
            existing_vc.enabled = True
            existing_vc.web_voice_enabled = True
            existing_vc.greeting_text = cfg["greeting_text"]
            existing_vc.voice_name = cfg["voice_name"]
        summary["voice_configs"] += 1

    # 3. Sample PII-masked KnowledgeGaps
    gap_specs = [
        (
            "northstar",
            "What is the return window for expedition packs purchased during winter clearance?",
            "widget",
            "abstained",
            "public",
            3,
        ),
        (
            "medvista",
            "Can [EMAIL] update insurance billing details for patient [SSN]?",
            "voice",
            "unsupported",
            "public",
            2,
        ),
    ]
    for slug, question, channel, reason, visibility, occ in gap_specs:
        tenant = tenants_by_slug.get(slug)
        if tenant is None:
            continue
        q_hash = _normalized_hash(question)
        existing_gap = (
            db.query(models.KnowledgeGap)
            .filter(
                models.KnowledgeGap.tenant_id == tenant.id,
                models.KnowledgeGap.normalized_hash == q_hash,
            )
            .first()
        )
        if existing_gap is None:
            db.add(
                models.KnowledgeGap(
                    tenant_id=tenant.id,
                    normalized_hash=q_hash,
                    scrubbed_question=question,
                    source_channel=channel,
                    capture_reason=reason,
                    visibility=visibility,
                    occurrence_count=occ,
                    status="open",
                )
            )
            summary["knowledge_gaps"] += 1

    # 4. Sample VoiceCallSessions, VoiceCallTurns, and SupportEscalation
    now_ts = datetime.now(timezone.utc)
    cloudpulse = tenants_by_slug.get("cloudpulse")
    wk_cp = widget_keys_by_slug.get("cloudpulse")
    if cloudpulse is not None and wk_cp is not None:
        cp_session = models.VoiceCallSession(
            tenant_id=cloudpulse.id,
            widget_key_id=wk_cp.id,
            channel="web",
            provider_engine="gemini_live",
            caller_identifier_masked="web-visitor-cp-01",
            status="escalated",
            duration_seconds=94,
            summary_text="Caller asked about enterprise SOC2 SLA addendum and requested a human specialist.",
            started_at=now_ts,
            ended_at=now_ts,
        )
        db.add(cp_session)
        db.flush()

        db.add_all(
            [
                models.VoiceCallTurn(
                    session_id=cp_session.id,
                    role="user",
                    transcript_masked="Can we get a custom SOC2 SLA addendum for our annual contract?",
                    grounding_status="supported",
                ),
                models.VoiceCallTurn(
                    session_id=cp_session.id,
                    role="assistant",
                    transcript_masked="I can connect you with a CloudPulse specialist to review custom SLA addenda.",
                    grounding_status="supported",
                ),
            ]
        )
        summary["voice_sessions"] += 1

        esc = models.SupportEscalation(
            tenant_id=cloudpulse.id,
            voice_session_id=cp_session.id,
            widget_session_id="demo-cp-esc-01",
            channel="web",
            status="open",
            summary_text="Enterprise SOC2 SLA addendum request escalated from CloudPulse web voice call.",
        )
        db.add(esc)
        db.flush()
        db.add(
            models.SupportEscalationMessage(
                escalation_id=esc.id,
                tenant_id=cloudpulse.id,
                sender_role="system",
                content_masked="Escalation opened from voice session: caller requested custom SOC2 SLA addendum.",
            )
        )
        summary["support_escalations"] += 1

    medvista = tenants_by_slug.get("medvista")
    wk_mv = widget_keys_by_slug.get("medvista")
    if medvista is not None:
        mv_settings = (
            db.query(models.TenantSettings)
            .filter(models.TenantSettings.tenant_id == medvista.id)
            .first()
        )
        if mv_settings is not None:
            mv_settings.strict_privacy_mode = True
            db.flush()
            try:
                from services.tenant_llm_config_service import invalidate_tenant_llm_config_cache
                invalidate_tenant_llm_config_cache(medvista.id)
            except Exception:
                pass
    if medvista is not None and wk_mv is not None:
        mv_session = models.VoiceCallSession(
            tenant_id=medvista.id,
            widget_key_id=wk_mv.id,
            channel="web",
            provider_engine="cascaded_zero_cost",
            caller_identifier_masked="web-visitor-mv-01",
            status="completed",
            duration_seconds=48,
            summary_text="Strict-privacy voice inquiry handled via cascaded non-training pipeline.",
            started_at=now_ts,
            ended_at=now_ts,
        )
        db.add(mv_session)
        db.flush()
        db.add(
            models.VoiceCallTurn(
                session_id=mv_session.id,
                role="user",
                transcript_masked="What are MedVista clinic intake hours for [EMAIL]?",
                grounding_status="supported",
            )
        )
        summary["voice_sessions"] += 1

    # 5. Sample PlatformAuditLog row (zero tenant content)
    actor = superadmin_user or admin_users_by_slug.get("cloudpulse")
    if actor is not None and cloudpulse is not None:
        db.add(
            models.PlatformAuditLog(
                actor_user_id=actor.id,
                actor_email=actor.email,
                action="demo_seed_verify",
                target_tenant_id=cloudpulse.id,
                target_resource=f"tenant:{cloudpulse.id}",
                reason="Rich expansion demo seed verification",
                metadata_json={"profile": "rich"},
            )
        )
        summary["platform_audit_logs"] += 1

    db.flush()
    return summary
