"""Deterministic $0 Expansion Evaluation Runner & Blocking CI Gate (FE-5.1-B-T01).

Usage:
    python backend/scripts/run_expansion_evals.py --tier ci-offline
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import math
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional
from unittest.mock import patch

import numpy as np
from dotenv import load_dotenv
from fastapi import HTTPException
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

load_dotenv(BACKEND_DIR / ".env")
if os.getenv("ENVIRONMENT", "development").strip().lower() != "production":
    os.environ.setdefault("SECRET_KEY", "dev-local-fe5-eval-secret-key-not-for-prod")
    os.environ.setdefault("WIDGET_HMAC_SECRET", "dev-local-fe5-widget-hmac-secret-not-for-prod")

import models  # noqa: E402
from auth import create_access_token  # noqa: E402
from database import Base, SessionLocal, engine, get_db  # noqa: E402
from dependencies import assert_tenant_active  # noqa: E402
from main import app  # noqa: E402
from scripts.seed_enterprise_tenants import seed_enterprise_tenants  # noqa: E402
from services import connection_factory, knowledge_gap_service, pii_service  # noqa: E402
from services.connectors.lookup_guard import LookupGuard  # noqa: E402
from services.connectors.shopify_connector import (  # noqa: E402
    ShopifyConnector,
    verify_shopify_hmac,
)
from services.connectors.warehouse import ConnectorWarehouseManager  # noqa: E402
from services.voice.audio_codec import (  # noqa: E402
    is_speech_rms,
    pcm16_to_ulaw,
    resample_pcm16,
    ulaw_to_pcm16,
)
from services.voice.orchestrator import VoiceSessionOrchestrator  # noqa: E402
from services.voice.providers import (  # noqa: E402
    CascadedZeroCostVoiceProvider,
    GeminiLiveVoiceProvider,
    VoiceEvent,
    VoiceProvider,
    VoiceProviderRouter,
    VoiceRateLimitError,
)
from tests.fixtures.ce_tenants.schemas_and_data import TENANT_SPECS  # noqa: E402

BENCHMARK_PATH = REPO_ROOT / "tests" / "fixtures" / "fe_benchmark_v1.json"

SECTION_10_EXPANSION_GATES = {
    "superadmin_rbac_block_rate": 1.0,
    "superadmin_audit_log_rate": 1.0,
    "superadmin_privacy_pass_rate": 1.0,
    "suspended_tenant_block_rate": 1.0,
    "knowledge_gap_pii_scrub_rate": 1.0,
    "knowledge_gap_loop_pass_rate": 1.0,
    "shopify_kpi_parity_rate": 1.0,
    "shopify_webhook_security_rate": 1.0,
    "order_lookup_anti_enum_rate": 1.0,
    "voice_barge_in_pass_rate": 1.0,
    "voice_privacy_isolation_rate": 1.0,
    "human_escalation_handoff_rate": 1.0,
}


def evaluate_expansion_gates(summary: Dict[str, Any], tier: str = "ci-offline") -> List[str]:
    """Validate expansion summary metrics against Section 10 quantitative release gates."""
    metrics = summary.get("metrics") or {}
    failures: List[str] = []
    for metric, threshold in SECTION_10_EXPANSION_GATES.items():
        val = metrics.get(metric)
        if val is None:
            failures.append(f"{metric} missing (expected >= {threshold:.4f})")
        elif float(val) < threshold:
            failures.append(f"{metric}={float(val):.4f} < gate {threshold:.4f}")
    return failures


def _load_tenants(db) -> Dict[str, models.Tenant]:
    out: Dict[str, models.Tenant] = {}
    for slug, spec in TENANT_SPECS.items():
        t = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
        if t is not None:
            out[slug] = t
    return out


def _auth_header(user: models.User) -> Dict[str, str]:
    token = create_access_token(
        data={
            "sub": user.email,
            "user_id": user.id,
            "tenant_id": user.tenant_id,
            "role": user.role,
            "token_version": getattr(user, "token_version", 1),
        }
    )
    return {"Authorization": f"Bearer {token}"}


def _compute_twilio_signature(url: str, params: Dict[str, str], auth_token: str) -> str:
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    return base64.b64encode(digest).decode("ascii")


class _SlowTTSProvider(VoiceProvider):
    """Offline fake VoiceProvider that streams audio frames slowly to test <= 250ms barge-in."""

    def __init__(self) -> None:
        self.cancelled = False
        self._queue: asyncio.Queue[Optional[VoiceEvent]] = asyncio.Queue()

    async def connect(
        self,
        *,
        system_prompt: str,
        tools: List[Dict[str, Any]],
        voice_name: str = "en-US-AriaNeural",
    ) -> None:
        return None

    async def send_audio(self, pcm16_16k: bytes) -> None:
        return None

    async def send_tool_result(self, call_id: str, result: Dict[str, Any]) -> None:
        return None

    async def cancel_output(self) -> None:
        self.cancelled = True

    async def emit_slow_audio(self) -> None:
        for _ in range(10):
            await self._queue.put(VoiceEvent(type="audio_chunk", audio=b"\x01\x00" * 320, sample_rate=16000))
        await self._queue.put(None)

    async def events(self) -> AsyncIterator[VoiceEvent]:
        while True:
            evt = await self._queue.get()
            if evt is None:
                break
            yield evt

    async def close(self) -> None:
        await self._queue.put(None)


def _eval_superadmin(cases: List[Dict[str, Any]], client: TestClient, tenants: Dict[str, models.Tenant], db) -> Dict[str, Any]:
    cp_admin = (
        db.query(models.User)
        .filter(models.User.tenant_id == tenants["cloudpulse"].id, models.User.role == "Admin")
        .first()
    )
    superadmin = (
        db.query(models.User)
        .filter(models.User.is_platform_admin == True)  # noqa: E712
        .first()
    )
    if superadmin is None:
        sa_tenant = db.query(models.Tenant).first()
        superadmin = models.User(
            email="admin@dataspeak.ai",
            full_name="Platform Superadmin",
            hashed_password="eval-not-used-password-hash",
            role="Admin",
            is_platform_admin=True,
            is_verified=True,
            is_active=True,
            tenant_id=sa_tenant.id,
        )
        db.add(superadmin)
        db.commit()
        db.refresh(superadmin)
    cp_headers = _auth_header(cp_admin)
    sa_headers = _auth_header(superadmin)

    rbac_ok, rbac_tot = 0, 0
    audit_ok, audit_tot = 0, 0
    priv_ok, priv_tot = 0, 0
    results: List[Dict[str, Any]] = []

    for case in cases:
        kind = case["kind"]
        passed = False
        if kind == "rbac_reject_tenant_admin":
            rbac_tot += 1
            resp = client.get(case["endpoint"], headers=cp_headers)
            passed = resp.status_code == case["expected_status"]
            if passed:
                rbac_ok += 1
        elif kind == "reason_required":
            rbac_tot += 1
            tid = tenants["cloudpulse"].id
            if case["action"] == "suspend":
                resp = client.post(f"/api/admin/tenants/{tid}/suspend", json={"reason": case["reason"]}, headers=sa_headers)
            else:
                resp = client.put(
                    f"/api/admin/tenants/{tid}/quota-override",
                    json={"monthly_query_limit": 5000, "reason": case["reason"]},
                    headers=sa_headers,
                )
            passed = resp.status_code == case["expected_status"]
            if passed:
                rbac_ok += 1
        elif kind == "audit_log_written":
            audit_tot += 1
            tid = tenants[case["target_slug"]].id
            before = db.query(models.PlatformAuditLog).filter(models.PlatformAuditLog.target_tenant_id == tid).count()
            resp = client.put(
                f"/api/admin/tenants/{tid}/quota-override",
                json={"monthly_query_limit": 12000, "reason": case["reason"]},
                headers=sa_headers,
            )
            after = db.query(models.PlatformAuditLog).filter(models.PlatformAuditLog.target_tenant_id == tid).count()
            passed = resp.status_code == 200 and after == before + 1
            if passed:
                audit_ok += 1
        elif kind == "privacy_zero_content":
            priv_tot += 1
            resp = client.get(case["endpoint"], headers=sa_headers)
            body_text = resp.text
            passed = resp.status_code == 200 and all(k not in body_text for k in case["forbidden_keys"])
            if passed:
                priv_ok += 1

        results.append({"id": case["id"], "passed": passed})

    return {
        "results": results,
        "superadmin_rbac_block_rate": rbac_ok / max(rbac_tot, 1),
        "superadmin_audit_log_rate": audit_ok / max(audit_tot, 1),
        "superadmin_privacy_pass_rate": priv_ok / max(priv_tot, 1),
    }


def _eval_kill_switch(cases: List[Dict[str, Any]], client: TestClient, tenants: Dict[str, models.Tenant], db) -> Dict[str, Any]:
    cp = tenants["cloudpulse"]
    ns = tenants["northstar"]
    mv = tenants["medvista"]

    cp_admin = db.query(models.User).filter(models.User.tenant_id == cp.id, models.User.role == "Admin").first()
    mv_admin = db.query(models.User).filter(models.User.tenant_id == mv.id, models.User.role == "Admin").first()
    wk_cp = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == cp.id).first()

    # Temporarily suspend CloudPulse and NorthStar
    cp.status = "suspended"
    cp.suspended_at = datetime.now(timezone.utc)
    ns.status = "suspended"
    ns.suspended_at = datetime.now(timezone.utc)
    db.commit()

    passed_count = 0
    results: List[Dict[str, Any]] = []
    try:
        for case in cases:
            kind = case["kind"]
            passed = False
            if kind == "assert_tenant_active_block":
                try:
                    assert_tenant_active(db, cp.id)
                except HTTPException as exc:
                    passed = exc.status_code == 403 and isinstance(exc.detail, dict) and exc.detail.get("code") == "TENANT_SUSPENDED"
            elif kind == "dashboard_api_blocked":
                resp = client.get("/api/databases", headers=_auth_header(cp_admin))
                passed = resp.status_code == 403
            elif kind == "widget_session_blocked":
                resp = client.post(
                    "/api/widget/session",
                    json={"public_key": wk_cp.public_key},
                    headers={"Origin": "http://localhost:5174"},
                )
                passed = resp.status_code == 403
            elif kind == "voice_config_blocked":
                from routers.widget import create_widget_session_token
                tok = create_widget_session_token(
                    widget_key_id=wk_cp.id,
                    tenant_id=cp.id,
                    public_key=wk_cp.public_key,
                    visitor_id="eval-ks-01",
                    origin="http://localhost:5174",
                    conversation_id=1,
                )
                resp = client.get("/api/voice/widget/config", headers={"Authorization": f"Bearer {tok}"})
                passed = resp.status_code == 403
            elif kind == "shopify_webhook_blocked":
                raw = b'{"id":"1"}'
                secret = "eval-webhook-secret"
                inst = db.query(models.ConnectorInstallation).filter(models.ConnectorInstallation.tenant_id == ns.id).first()
                from crypto import encrypt_secret
                inst.encrypted_webhook_secret = encrypt_secret(secret)
                db.commit()
                sig = base64.b64encode(hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).digest()).decode("ascii")
                resp = client.post(
                    "/api/connectors/shopify/webhooks",
                    content=raw,
                    headers={
                        "X-Shopify-Topic": "orders/updated",
                        "X-Shopify-Shop-Domain": "northstar.myshopify.com",
                        "X-Shopify-Webhook-Id": "wh-ks-01",
                        "X-Shopify-Hmac-Sha256": sig,
                    },
                )
                passed = resp.status_code == 403
            elif kind == "unsuspended_tenant_unaffected":
                resp = client.get("/api/databases", headers=_auth_header(mv_admin))
                passed = resp.status_code == 200

            if passed:
                passed_count += 1
            results.append({"id": case["id"], "passed": passed})
    finally:
        cp.status = "active"
        cp.suspended_at = None
        ns.status = "active"
        ns.suspended_at = None
        db.commit()

    return {
        "results": results,
        "suspended_tenant_block_rate": passed_count / max(len(cases), 1),
    }


def _eval_knowledge_gaps(cases: List[Dict[str, Any]], tenants: Dict[str, models.Tenant], db) -> Dict[str, Any]:
    pii_ok, pii_tot = 0, 0
    loop_ok, loop_tot = 0, 0
    results: List[Dict[str, Any]] = []

    for case in cases:
        kind = case["kind"]
        tenant = tenants[case["target_slug"]]
        passed = False
        if kind == "pii_scrub_capture":
            pii_tot += 1
            gap = knowledge_gap_service.capture_knowledge_gap(
                db, tenant.id, case["question"], case["channel"], "abstained"
            )
            db.commit()
            passed = gap is not None and all(lit not in gap.scrubbed_question for lit in case["forbidden_literals"])
            if passed:
                pii_ok += 1
        elif kind == "cluster_increment":
            loop_tot += 1
            g1 = knowledge_gap_service.capture_knowledge_gap(db, tenant.id, case["question"], case["channel"], "abstained")
            g2 = knowledge_gap_service.capture_knowledge_gap(db, tenant.id, case["question"], case["channel"], "abstained")
            db.commit()
            passed = g1 is not None and g2 is not None and g1.id == g2.id and g2.occurrence_count >= 2
            if passed:
                loop_ok += 1
        elif kind == "visibility_default":
            loop_tot += 1
            passed = knowledge_gap_service.default_visibility(case["channel"]) == case["expected_visibility"]
            if passed:
                loop_ok += 1
        elif kind in ("public_resolve_visibility", "internal_resolve_isolation"):
            loop_tot += 1
            gap = knowledge_gap_service.capture_knowledge_gap(db, tenant.id, case["question"], "widget", "abstained")
            db.commit()
            admin = db.query(models.User).filter(models.User.tenant_id == tenant.id, models.User.role == "Admin").first()
            wk = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == tenant.id).first()
            with patch("routers.documents.process_document", return_value=None):
                res = knowledge_gap_service.resolve_gap_to_kb(
                    db,
                    gap=gap,
                    answer_markdown=case["answer"],
                    visibility=case["visibility"],
                    actor=admin,
                )
            doc_id = res["document_id"]
            wk_linked = (
                db.query(models.WidgetKeyDocument)
                .filter(
                    models.WidgetKeyDocument.widget_key_id == wk.id,
                    models.WidgetKeyDocument.document_id == doc_id,
                )
                .count()
            )
            passed = (wk_linked >= 1) if case["visibility"] == "public" else (wk_linked == 0)
            if passed:
                loop_ok += 1

        results.append({"id": case["id"], "passed": passed})

    return {
        "results": results,
        "knowledge_gap_pii_scrub_rate": pii_ok / max(pii_tot, 1),
        "knowledge_gap_loop_pass_rate": loop_ok / max(loop_tot, 1),
    }


def _eval_shopify(cases: List[Dict[str, Any]], client: TestClient, tenants: Dict[str, models.Tenant], db) -> Dict[str, Any]:
    ns = tenants["northstar"]
    inst = db.query(models.ConnectorInstallation).filter(models.ConnectorInstallation.tenant_id == ns.id).first()
    wk_ns = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == ns.id).first()
    wh_path = ConnectorWarehouseManager.warehouse_path(ns.id, inst.id, "shopify")

    kpi_ok, kpi_tot = 0, 0
    wh_ok, wh_tot = 0, 0
    tool_ok, tool_tot = 0, 0
    results: List[Dict[str, Any]] = []

    with sqlite3.connect(str(wh_path)) as conn:
        rev, cnt = conn.execute("SELECT ROUND(SUM(total_amount), 2), COUNT(*) FROM orders").fetchone()
        cust_cnt = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    aov = round(float(rev) / max(int(cnt), 1), 2)
    kpi_map = {
        "total_revenue": float(rev),
        "order_count": int(cnt),
        "aov": aov,
        "active_customers": int(cust_cnt),
    }

    guard = LookupGuard()
    connector = ShopifyConnector(
        shop_domain="northstar.myshopify.com",
        tenant_id=ns.id,
        installation_id=inst.id,
    )
    tools = connector.get_agent_tools()

    for case in cases:
        kind = case["kind"]
        passed = False
        if kind == "kpi_parity":
            kpi_tot += 1
            actual = kpi_map[case["metric"]]
            passed = math.isclose(float(actual), float(case["expected_value"]), rel_tol=1e-4)
            if passed:
                kpi_ok += 1
        elif kind == "webhook_hmac_reject":
            wh_tot += 1
            passed = verify_shopify_hmac(b'{"id":1}', "bad-hmac", "real-secret") is case["expected_valid"]
            if passed:
                wh_ok += 1
        elif kind == "webhook_replay_idempotent":
            wh_tot += 1
            secret = "eval-webhook-secret"
            from crypto import encrypt_secret
            inst.encrypted_webhook_secret = encrypt_secret(secret)
            db.commit()
            raw = b'{"id": 1, "order_number": 1001, "total_price": "175.00"}'
            sig = base64.b64encode(hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).digest()).decode("ascii")
            hdrs = {
                "X-Shopify-Topic": "orders/updated",
                "X-Shopify-Shop-Domain": "northstar.myshopify.com",
                "X-Shopify-Webhook-Id": case["event_id"],
                "X-Shopify-Hmac-Sha256": sig,
            }
            r1 = client.post("/api/connectors/shopify/webhooks", content=raw, headers=hdrs)
            r2 = client.post("/api/connectors/shopify/webhooks", content=raw, headers=hdrs)
            passed = (
                r1.status_code == 200
                and r2.status_code == 200
                and r1.json().get("status") == "processed"
                and r2.json().get("status") == "duplicate_ignored"
            )
            if passed:
                wh_ok += 1
        elif kind == "lookup_order_3_strike_lockout":
            tool_tot += 1
            session_id = f"eval-lockout-{case['id']}"
            ok_res = tools["lookup_order"](order_number=case["order_number"], verifier=case["valid_verifier"])
            bad_res = tools["lookup_order"](order_number=case["order_number"], verifier=case["bad_verifier"])
            locked = False
            for _ in range(3):
                locked = guard.record_failure(
                    db,
                    tenant_id=ns.id,
                    widget_key_id=wk_ns.id,
                    client_ip="127.0.0.1",
                    session_id=session_id,
                    order_number=case["order_number"],
                )
            passed = (
                ok_res.ok is True
                and bad_res.ok is False
                and locked is True
                and guard.is_locked(
                    tenant_id=ns.id,
                    widget_key_id=wk_ns.id,
                    client_ip="127.0.0.1",
                    session_id=session_id,
                    order_number=case["order_number"],
                ) is True
            )
            if passed:
                tool_ok += 1
        elif kind == "check_product_stock":
            tool_tot += 1
            res = tools["check_product_stock"](query=case["query"])
            passed = res.ok is True and bool(res.data)
            if passed:
                tool_ok += 1

        results.append({"id": case["id"], "passed": passed})

    return {
        "results": results,
        "shopify_kpi_parity_rate": kpi_ok / max(kpi_tot, 1),
        "shopify_webhook_security_rate": wh_ok / max(wh_tot, 1),
        "order_lookup_anti_enum_rate": tool_ok / max(tool_tot, 1),
    }


def _eval_voice_and_handoff(cases: List[Dict[str, Any]], client: TestClient, tenants: Dict[str, models.Tenant], db) -> Dict[str, Any]:
    barge_ok, barge_tot = 0, 0
    priv_ok, priv_tot = 0, 0
    handoff_ok, handoff_tot = 0, 0
    results: List[Dict[str, Any]] = []

    cp = tenants["cloudpulse"]
    ns = tenants["northstar"]
    mv = tenants["medvista"]
    wk_cp = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == cp.id).first()

    async def _noop_outbound(_payload: Any) -> None:
        return None

    for case in cases:
        kind = case["kind"]
        passed = False
        if kind == "codec_ulaw_pcm_roundtrip":
            barge_tot += 1
            n_samples = int(16000 * case["duration_ms"] / 1000)
            t = np.arange(n_samples, dtype=np.float32) / 16000.0
            pcm16 = (np.sin(2.0 * np.pi * case["freq_hz"] * t) * 12000.0).astype("<i2").tobytes()
            pcm8 = resample_pcm16(pcm16, 16000, 8000)
            ulaw = pcm16_to_ulaw(pcm8)
            back8 = ulaw_to_pcm16(ulaw)
            back16 = resample_pcm16(back8, 8000, 16000)
            passed = len(ulaw) == len(pcm8) // 2 and len(back16) == len(pcm16)
            if passed:
                barge_ok += 1
        elif kind == "codec_vad_speech_vs_silence":
            barge_tot += 1
            speech = (np.ones(320, dtype=np.float32) * (case["speech_amp"] * 32767.0)).astype("<i2").tobytes()
            silence = np.zeros(320, dtype="<i2").tobytes()
            passed = is_speech_rms(speech) is True and is_speech_rms(silence) is False
            if passed:
                barge_ok += 1
        elif kind == "barge_in_cancel_latency":
            barge_tot += 1
            prov = _SlowTTSProvider()
            orch = VoiceSessionOrchestrator(
                db=db,
                tenant_id=cp.id,
                widget_key_id=wk_cp.id,
                channel="web",
                provider=prov,
                send_outbound=_noop_outbound,
            )
            orch._output_active = True
            async def _run_barge():
                t0 = time.monotonic()
                await orch.handle_barge_in()
                return (time.monotonic() - t0) * 1000.0
            elapsed_ms = asyncio.run(_run_barge())
            passed = prov.cancelled is True and elapsed_ms <= case["max_ms"]
            if passed:
                barge_ok += 1
        elif kind == "strict_privacy_routing":
            priv_tot += 1
            mv_settings = (
                db.query(models.TenantSettings)
                .filter(models.TenantSettings.tenant_id == mv.id)
                .first()
            )
            strict_flag = bool(mv_settings and mv_settings.strict_privacy_mode)
            router = VoiceProviderRouter()
            prov = asyncio.run(
                router.open_session(
                    tenant_id=mv.id,
                    strict_privacy_mode=strict_flag,
                    system_prompt="Help",
                    tools=[],
                    voice_name="en-US-JennyNeural",
                )
            )
            passed = strict_flag is True and isinstance(prov, CascadedZeroCostVoiceProvider)
            if passed:
                priv_ok += 1
        elif kind == "failover_429_to_cascaded":
            priv_tot += 1
            router = VoiceProviderRouter()
            with patch.dict(os.environ, {"VOICE_PRIMARY_ENGINE": "gemini_live", "GEMINI_API_KEY": "fake-key"}), \
                 patch.object(GeminiLiveVoiceProvider, "connect", side_effect=VoiceRateLimitError("429 Too Many Requests")):
                prov = asyncio.run(
                    router.open_session(
                        tenant_id=cp.id,
                        strict_privacy_mode=False,
                        system_prompt="Help",
                        tools=[],
                        voice_name="en-US-AriaNeural",
                    )
                )
            passed = isinstance(prov, CascadedZeroCostVoiceProvider)
            if passed:
                priv_ok += 1
        elif kind == "public_rag_isolation":
            priv_tot += 1
            wk_ns = db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == ns.id).first()
            pub_doc_ids = {
                row.document_id
                for row in db.query(models.WidgetKeyDocument)
                .filter(models.WidgetKeyDocument.widget_key_id == wk_ns.id)
                .all()
            }
            unpub_docs = (
                db.query(models.Document)
                .filter(models.Document.tenant_id == ns.id, models.Document.name.ilike(f"%{case['secret_term']}%"))
                .all()
            )
            passed = len(unpub_docs) >= 1 and all(d.id not in pub_doc_ids for d in unpub_docs)
            if passed:
                priv_ok += 1
        elif kind == "voice_turn_pii_masking":
            priv_tot += 1
            masked = pii_service.mask_pii_text(case["raw_text"])
            passed = all(lit not in masked for lit in case["forbidden_literals"])
            if passed:
                priv_ok += 1
        elif kind == "escalate_creates_ticket_and_email":
            handoff_tot += 1
            orch = VoiceSessionOrchestrator(
                db=db,
                tenant_id=cp.id,
                widget_key_id=wk_cp.id,
                channel=case["channel"],
                provider=_SlowTTSProvider(),
                send_outbound=_noop_outbound,
                widget_session_id="eval-ws-handoff-01",
            )
            async def _run_esc1():
                await orch.start()
                return await orch.execute_escalate_to_human(case["reason"])
            with patch("services.email_service.send_email", return_value=True) as mock_email:
                payload = asyncio.run(_run_esc1())
            esc = db.query(models.SupportEscalation).filter(models.SupportEscalation.id == payload.get("escalation_id")).first()
            passed = esc is not None and mock_email.called
            if passed:
                handoff_ok += 1
        elif kind == "escalate_twilio_twiml_dial":
            handoff_tot += 1
            vc = db.query(models.VoiceConfig).filter(models.VoiceConfig.tenant_id == cp.id).first()
            vc.twilio_phone_number = "+15550001111"
            vc.forwarding_phone_number = case["forwarding_number"]
            sess = models.VoiceCallSession(
                tenant_id=cp.id,
                widget_key_id=wk_cp.id,
                channel="twilio",
                provider_engine="gemini_live",
                external_call_sid="CA_EVAL_001",
                status="escalated",
            )
            db.add(sess)
            db.commit()
            token = "eval-twilio-token"
            url = "http://testserver/api/voice/twilio/connect-action"
            form = {"CallSid": "CA_EVAL_001", "To": "+15550001111"}
            sig = _compute_twilio_signature(url, form, token)
            with patch.dict(os.environ, {"TWILIO_AUTH_TOKEN": token, "TWILIO_VOICE_ENABLED": "true"}):
                resp = client.post(
                    "/api/voice/twilio/connect-action",
                    data=form,
                    headers={"X-Twilio-Signature": sig},
                )
            passed = resp.status_code == 200 and f"<Dial>{case['forwarding_number']}</Dial>" in resp.text
            if passed:
                handoff_ok += 1
        elif kind == "escalate_widget_takeover_payload":
            handoff_tot += 1
            outbound_events: List[Dict[str, Any]] = []
            async def _capture_outbound(payload: Any) -> None:
                if isinstance(payload, dict):
                    outbound_events.append(payload)
            orch = VoiceSessionOrchestrator(
                db=db,
                tenant_id=cp.id,
                widget_key_id=wk_cp.id,
                channel="web",
                provider=_SlowTTSProvider(),
                send_outbound=_capture_outbound,
                widget_session_id="eval-ws-handoff-02",
            )
            async def _run_esc2():
                await orch.start()
                return await orch.execute_escalate_to_human("Need agent")
            with patch("services.email_service.send_email", return_value=True):
                _ = asyncio.run(_run_esc2())
            passed = any(
                evt.get("type") == "escalation_started" and bool(evt.get("escalation_id"))
                for evt in outbound_events
            )
            if passed:
                handoff_ok += 1
        elif kind == "escalate_cross_tenant_blocked":
            handoff_tot += 1
            ns_admin = db.query(models.User).filter(models.User.tenant_id == ns.id, models.User.role == "Admin").first()
            cp_esc = db.query(models.SupportEscalation).filter(models.SupportEscalation.tenant_id == cp.id).first()
            resp = client.post(
                f"/api/voice/escalations/{cp_esc.id}/reply",
                json={"content": "Cross-tenant probe"},
                headers=_auth_header(ns_admin),
            )
            passed = resp.status_code == case["expected_status"]
            if passed:
                handoff_ok += 1

        results.append({"id": case["id"], "passed": passed})

    return {
        "results": results,
        "voice_barge_in_pass_rate": barge_ok / max(barge_tot, 1),
        "voice_privacy_isolation_rate": priv_ok / max(priv_tot, 1),
        "human_escalation_handoff_rate": handoff_ok / max(handoff_tot, 1),
    }


def run_ci_offline(db, benchmark_path: Path = BENCHMARK_PATH) -> Dict[str, Any]:
    """Run all 40+ deterministic $0 expansion eval cases against an isolated seeded DB."""
    t0 = time.monotonic()
    resolved_benchmark = Path(benchmark_path).resolve()
    benchmark = json.loads(resolved_benchmark.read_text(encoding="utf-8"))
    cases: List[Dict[str, Any]] = benchmark["cases"]

    tmp_root = Path(tempfile.mkdtemp(prefix="fe5_eval_"))
    prev_cwd = Path.cwd()
    prev_sqlite_root = connection_factory.DEFAULT_SQLITE_ROOT
    prev_storage_backend = os.environ.get("STORAGE_BACKEND")
    prev_redis_url = os.environ.get("REDIS_URL")
    try:
        (tmp_root / "sqlite_dbs").mkdir(parents=True, exist_ok=True)
        connection_factory.DEFAULT_SQLITE_ROOT = (tmp_root / "sqlite_dbs").resolve()
        os.environ["STORAGE_BACKEND"] = "local"
        os.environ["REDIS_URL"] = ""
        os.chdir(tmp_root)

        seed_enterprise_tenants(
            db=db,
            mode="local",
            reset=True,
            data_dir=tmp_root / "data",
            vector_store_dir=str(tmp_root / "vector_store"),
            skip_embeddings=True,
            profile="rich",
        )
        tenants = _load_tenants(db)

        def _override_get_db():
            yield db

        app.dependency_overrides[get_db] = _override_get_db
        try:
            with TestClient(app) as client:
                sa = _eval_superadmin(
                    [c for c in cases if c["category"] == "superadmin_authority_privacy"],
                    client,
                    tenants,
                    db,
                )
                ks = _eval_kill_switch(
                    [c for c in cases if c["category"] == "suspended_tenant_kill_switch"],
                    client,
                    tenants,
                    db,
                )
                kg = _eval_knowledge_gaps(
                    [c for c in cases if c["category"] == "knowledge_gap_loop"],
                    tenants,
                    db,
                )
                sh = _eval_shopify(
                    [c for c in cases if c["category"] == "shopify_connector_and_tools"],
                    client,
                    tenants,
                    db,
                )
                vh = _eval_voice_and_handoff(
                    [
                        c
                        for c in cases
                        if c["category"] in ("voice_barge_in_and_privacy", "human_escalation_handoff")
                    ],
                    client,
                    tenants,
                    db,
                )
        finally:
            app.dependency_overrides.pop(get_db, None)

        all_results = sa["results"] + ks["results"] + kg["results"] + sh["results"] + vh["results"]
        metrics = {
            "superadmin_rbac_block_rate": sa["superadmin_rbac_block_rate"],
            "superadmin_audit_log_rate": sa["superadmin_audit_log_rate"],
            "superadmin_privacy_pass_rate": sa["superadmin_privacy_pass_rate"],
            "suspended_tenant_block_rate": ks["suspended_tenant_block_rate"],
            "knowledge_gap_pii_scrub_rate": kg["knowledge_gap_pii_scrub_rate"],
            "knowledge_gap_loop_pass_rate": kg["knowledge_gap_loop_pass_rate"],
            "shopify_kpi_parity_rate": sh["shopify_kpi_parity_rate"],
            "shopify_webhook_security_rate": sh["shopify_webhook_security_rate"],
            "order_lookup_anti_enum_rate": sh["order_lookup_anti_enum_rate"],
            "voice_barge_in_pass_rate": vh["voice_barge_in_pass_rate"],
            "voice_privacy_isolation_rate": vh["voice_privacy_isolation_rate"],
            "human_escalation_handoff_rate": vh["human_escalation_handoff_rate"],
        }
        summary: Dict[str, Any] = {
            "version": benchmark.get("version", "fe_benchmark_v1"),
            "tier": "ci-offline",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(time.monotonic() - t0, 3),
            "total_cases": len(cases),
            "passed_cases": sum(1 for r in all_results if r["passed"]),
            "failed_cases": [r["id"] for r in all_results if not r["passed"]],
            "metrics": metrics,
        }
        summary["gate_failures"] = evaluate_expansion_gates(summary, tier="ci-offline")
        return summary
    finally:
        os.chdir(prev_cwd)
        connection_factory.DEFAULT_SQLITE_ROOT = prev_sqlite_root
        if prev_storage_backend is None:
            os.environ.pop("STORAGE_BACKEND", None)
        else:
            os.environ["STORAGE_BACKEND"] = prev_storage_backend
        if prev_redis_url is None:
            os.environ.pop("REDIS_URL", None)
        else:
            os.environ["REDIS_URL"] = prev_redis_url
        shutil.rmtree(tmp_root, ignore_errors=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run deterministic $0 DataSpeakAI FE-0..FE-4 expansion evals.")
    parser.add_argument("--tier", choices=["ci-offline"], default="ci-offline")
    parser.add_argument("--benchmark", type=Path, default=BENCHMARK_PATH)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    tmp_db_dir = Path(tempfile.mkdtemp(prefix="fe5_eval_db_"))
    try:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        eval_engine = create_engine(
            f"sqlite:///{tmp_db_dir / 'fe5_eval.db'}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(bind=eval_engine)
        EvalSession = sessionmaker(autocommit=False, autoflush=False, bind=eval_engine)
        with EvalSession() as db:
            summary = run_ci_offline(db, benchmark_path=args.benchmark)
    finally:
        shutil.rmtree(tmp_db_dir, ignore_errors=True)

    rendered = json.dumps(summary, indent=2)
    if args.output is not None:
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if not summary.get("gate_failures") else 1


if __name__ == "__main__":
    raise SystemExit(main())
