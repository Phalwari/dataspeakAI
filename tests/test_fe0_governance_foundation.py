"""
tests/test_fe0_governance_foundation.py
---------------------------------------
Phase FE-0 — Governance Schema Foundation & Thin Scheduler/Alert Hooks.

Covers:
- FE-0.1-A-T01: migration 024 (single head, upgrade/downgrade/upgrade) and ORM contracts.
- FE-0.1-A-T02: 403 TENANT_SUSPENDED across JWT, X-API-Key, and widget session/chat,
  with the is_platform_admin bypass.
- FE-0.1-A-T03: suspended tenants execute zero scheduled analyses or alert evaluations.
- FE-0.1-B-T01: Celery Beat entries + dispatchers (selected with `-k beat`).
- FE-0.1-B-T02: KPI alert email dispatch on non-preview triggered events.
"""

import hashlib
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, inspect

import models
from auth import create_access_token
from dependencies import assert_tenant_active, get_authenticated_api_key, get_current_user

BACKEND_DIR = Path(__file__).parent.parent / "backend"
FE0_REVISION = "024_platform_governance_and_knowledge_gaps"
FE0_PARENT_REVISION = "023_tenant_llm_byok_and_privacy"


def _suspend(db, tenant, reason="Abuse investigation"):
    tenant.status = "suspended"
    tenant.suspended_at = datetime.now(timezone.utc).replace(tzinfo=None)
    tenant.suspended_reason = reason
    db.commit()


def _bearer(user):
    token = create_access_token({"sub": user.email, "tv": user.token_version, "tenant_id": user.tenant_id})
    return {"Authorization": f"Bearer {token}"}


def _assert_suspended_response(resp):
    assert resp.status_code == 403, resp.text
    detail = resp.json()["detail"]
    assert detail["code"] == "TENANT_SUSPENDED"


def _alembic(*args, db_url):
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["ENVIRONMENT"] = "test"
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(BACKEND_DIR / "alembic.ini"), *args],
        cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True,
    )


# ---------------------------------------------------------------------------
# FE-0.1-A-T01 — Migration 024 & ORM contracts
# ---------------------------------------------------------------------------

def test_fe0_single_alembic_head_is_024():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    # Later phases add revisions on top; FE-0's 024 must stay on the single linear chain.
    assert len(heads) == 1
    assert FE0_REVISION in {rev.revision for rev in script.walk_revisions("base", heads[0])}


def test_fe0_migration_024_upgrade_downgrade_roundtrip(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'fe0.db').as_posix()}"

    up = _alembic("upgrade", "head", db_url=db_url)
    assert up.returncode == 0, up.stderr
    engine = create_engine(db_url)
    insp = inspect(engine)
    tenant_cols = {c["name"] for c in insp.get_columns("tenants")}
    assert {"status", "suspended_at", "suspended_reason"} <= tenant_cols
    for table in ("tenant_quota_overrides", "platform_audit_logs", "knowledge_gaps"):
        assert insp.has_table(table)
    audit_cols = {c["name"] for c in insp.get_columns("platform_audit_logs")}
    engine.dispose()

    # Privacy boundary: no tenant-content columns on the operator audit log
    forbidden = {"message", "content", "query", "sql", "sql_query", "rows", "result", "api_key", "api_key_encrypted", "secret"}
    assert not (audit_cols & forbidden)

    down = _alembic("downgrade", FE0_PARENT_REVISION, db_url=db_url)
    assert down.returncode == 0, down.stderr
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert "status" not in {c["name"] for c in insp.get_columns("tenants")}
    assert not insp.has_table("platform_audit_logs")
    engine.dispose()

    again = _alembic("upgrade", "head", db_url=db_url)
    assert again.returncode == 0, again.stderr


def test_fe0_tenant_defaults_active_and_governance_models_persist(nr0_scenario, isolated_db):
    t1 = nr0_scenario["tenants"]["t1"]
    superadmin = nr0_scenario["users"]["u0_superadmin"]
    assert t1.status == "active"

    isolated_db.add_all([
        models.TenantQuotaOverride(tenant_id=t1.id, monthly_query_limit=1000, reason="Pilot uplift", updated_by_user_id=superadmin.id),
        models.PlatformAuditLog(
            actor_user_id=superadmin.id, actor_email=superadmin.email, action="tenant.suspend",
            target_tenant_id=t1.id, reason="Abuse investigation", metadata_json={"previous_status": "active"},
        ),
        models.KnowledgeGap(
            tenant_id=t1.id, normalized_hash=hashlib.sha256(b"return window").hexdigest(),
            scrubbed_question="What is the return window?", capture_reason="abstained",
        ),
    ])
    isolated_db.commit()

    gap = isolated_db.query(models.KnowledgeGap).one()
    assert (gap.status, gap.visibility, gap.occurrence_count, gap.source_channel) == ("open", "internal", 1, "dashboard")
    assert isolated_db.query(models.PlatformAuditLog).one().target_tenant_id == t1.id


def test_fe0_admin_tenants_reports_real_status(isolated_app, nr0_scenario, isolated_db):
    t2 = nr0_scenario["tenants"]["t2"]
    _suspend(isolated_db, t2)
    resp = isolated_app.get("/api/admin/tenants", headers=_bearer(nr0_scenario["users"]["u0_superadmin"]))
    assert resp.status_code == 200, resp.text
    statuses = {row["id"]: row["status"] for row in resp.json()}
    assert statuses[t2.id] == "suspended"
    assert statuses[nr0_scenario["tenants"]["t1"].id] == "active"


# ---------------------------------------------------------------------------
# FE-0.1-A-T02 — Kill-switch across JWT, API key, and widget entrypoints
# ---------------------------------------------------------------------------

def test_fe0_assert_tenant_active_raises_only_when_suspended(nr0_scenario, isolated_db):
    t1 = nr0_scenario["tenants"]["t1"]
    assert_tenant_active(isolated_db, t1.id)
    assert_tenant_active(isolated_db, None)
    _suspend(isolated_db, t1)
    with pytest.raises(HTTPException) as exc:
        assert_tenant_active(isolated_db, t1.id)
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "TENANT_SUSPENDED"


def test_fe0_jwt_requests_blocked_for_suspended_tenant(isolated_app, nr0_scenario, isolated_db):
    admin = nr0_scenario["users"]["u1_admin"]
    assert isolated_app.get("/api/auth/me", headers=_bearer(admin)).status_code == 200

    _suspend(isolated_db, nr0_scenario["tenants"]["t1"])
    _assert_suspended_response(isolated_app.get("/api/auth/me", headers=_bearer(admin)))

    # Other tenants are unaffected
    globex = nr0_scenario["users"]["u5_globex_admin"]
    assert isolated_app.get("/api/auth/me", headers=_bearer(globex)).status_code == 200


def test_fe0_get_current_user_bypasses_kill_switch_for_platform_admin(nr0_scenario, isolated_db):
    superadmin = nr0_scenario["users"]["u0_superadmin"]
    t1 = nr0_scenario["tenants"]["t1"]
    # Even a platform admin attached to a suspended tenant is never locked out
    superadmin.tenant_id = t1.id
    isolated_db.commit()
    _suspend(isolated_db, t1)

    token = create_access_token({"sub": superadmin.email, "tv": superadmin.token_version})
    user = get_current_user(token=token, db=isolated_db)
    assert user.id == superadmin.id


def test_fe0_platform_admin_retains_admin_api_access(isolated_app, nr0_scenario, isolated_db):
    _suspend(isolated_db, nr0_scenario["tenants"]["t1"])
    _suspend(isolated_db, nr0_scenario["tenants"]["t2"])
    resp = isolated_app.get("/api/admin/tenants", headers=_bearer(nr0_scenario["users"]["u0_superadmin"]))
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) >= 2


def test_fe0_api_key_blocked_for_suspended_tenant(nr0_scenario, isolated_db):
    t1 = nr0_scenario["tenants"]["t1"]
    raw = "omq_live_fe0_governance_test_key_0001"
    key = models.ApiKey(
        tenant_id=t1.id,
        name="FE-0 key",
        hashed_key=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
        key_prefix=raw[:12],
        status="active",
    )
    isolated_db.add(key)
    isolated_db.commit()

    assert get_authenticated_api_key(raw_api_key=raw, db=isolated_db).id == key.id
    requests_before = key.total_requests

    _suspend(isolated_db, t1)
    with pytest.raises(HTTPException) as exc:
        get_authenticated_api_key(raw_api_key=raw, db=isolated_db)
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "TENANT_SUSPENDED"
    isolated_db.refresh(key)
    assert key.total_requests == requests_before  # rejected before usage is recorded


def test_fe0_widget_session_blocked_for_suspended_tenant(isolated_app, nr0_scenario, isolated_db):
    wk1 = nr0_scenario["widget_keys"]["wk1"]
    _suspend(isolated_db, nr0_scenario["tenants"]["t1"])
    resp = isolated_app.post(
        "/api/widget/session", json={"public_key": wk1.public_key}, headers={"Origin": "https://acme.com"},
    )
    _assert_suspended_response(resp)


@pytest.mark.parametrize("path", ["/api/widget/chat", "/api/chat/widget"])
def test_fe0_existing_widget_session_blocked_after_suspension(path, isolated_app, nr0_scenario, isolated_db):
    wk1 = nr0_scenario["widget_keys"]["wk1"]
    session = isolated_app.post(
        "/api/widget/session", json={"public_key": wk1.public_key}, headers={"Origin": "https://acme.com"},
    )
    assert session.status_code == 200, session.text
    token = session.json()["session_token"]

    _suspend(isolated_db, nr0_scenario["tenants"]["t1"])
    resp = isolated_app.post(
        path, json={"session_token": token, "query": "hello"}, headers={"Origin": "https://acme.com"},
    )
    _assert_suspended_response(resp)


# ---------------------------------------------------------------------------
# FE-0.1-A-T03 — Background jobs skip suspended tenants
# ---------------------------------------------------------------------------

def _make_schedule(db, tenant, owner, next_run_at=None, recipients=None):
    analysis = models.SavedAnalysis(
        tenant_id=tenant.id, owner_id=owner.id, title="Weekly Revenue", analysis_type="chat_answer",
    )
    db.add(analysis)
    db.commit()
    schedule = models.AnalysisSchedule(
        analysis_id=analysis.id, tenant_id=tenant.id, owner_id=owner.id, timezone="UTC",
        recurrence="daily", recipients_json=recipients or [], retention_days=30, next_run_at=next_run_at,
    )
    db.add(schedule)
    db.commit()
    return analysis, schedule


def _make_rule(db, tenant, owner, **overrides):
    values = dict(
        tenant_id=tenant.id, created_by_user_id=owner.id, name="Refund Spike", rule_type="threshold",
        comparison_op="gt", threshold_value=50.0, cooldown_minutes=0,
        recipient_user_ids_json=[owner.id], status="active",
    )
    values.update(overrides)
    rule = models.AlertRule(**values)
    db.add(rule)
    db.commit()
    return rule


def test_fe0_scheduled_run_skipped_for_suspended_tenant(nr0_scenario, isolated_db):
    from services.analysis_scheduler import execute_scheduled_run

    t1 = nr0_scenario["tenants"]["t1"]
    admin = nr0_scenario["users"]["u1_admin"]
    _, schedule = _make_schedule(isolated_db, t1, admin, recipients=[admin.email])
    _suspend(isolated_db, t1)

    with patch("services.analysis_scheduler.send_email") as mock_send, \
         patch("services.billing_service.evaluate_tenant_budget") as mock_budget:
        assert execute_scheduled_run(isolated_db, schedule.id, "fe0-suspended-1") is None
    mock_send.assert_not_called()
    mock_budget.assert_not_called()
    assert isolated_db.query(models.AnalysisRun).count() == 0


def test_fe0_alert_evaluation_skipped_for_suspended_tenant(nr0_scenario, isolated_db):
    from services.alert_service import evaluate_alert_rule

    t1 = nr0_scenario["tenants"]["t1"]
    rule = _make_rule(isolated_db, t1, nr0_scenario["users"]["u1_admin"])
    _suspend(isolated_db, t1)

    with patch("services.alert_service.email_service.send_email") as mock_send:
        result = evaluate_alert_rule(isolated_db, rule, observed_value=99.0)
    assert result["skipped_reason"] == "tenant_suspended"
    assert result["run"] is None and result["event"] is None
    mock_send.assert_not_called()
    assert isolated_db.query(models.AlertEvaluationRun).count() == 0
    assert isolated_db.query(models.AlertEvent).count() == 0


# ---------------------------------------------------------------------------
# FE-0.1-B-T01 — Celery Beat schedule & dispatchers
# ---------------------------------------------------------------------------

def test_fe0_beat_schedule_registers_dispatcher_tasks():
    from celery_app import celery_app
    import services.analysis_scheduler  # noqa: F401  (registers tasks)
    import services.alert_service  # noqa: F401

    beat = celery_app.conf.beat_schedule
    expected = {
        "dispatch-due-analysis-schedules": "services.analysis_scheduler.dispatch_due_analysis_schedules",
        "dispatch-due-alert-evaluations": "services.alert_service.dispatch_due_alert_evaluations",
        "cleanup-expired-analysis-runs": "services.analysis_scheduler.cleanup_expired_analysis_runs",
    }
    for name, task in expected.items():
        assert beat[name]["task"] == task
        assert task in celery_app.tasks


def test_fe0_beat_schedule_dispatcher_skips_suspended_and_is_idempotent(nr0_scenario, isolated_db):
    from services.analysis_scheduler import dispatch_due_schedules

    t1, t2 = nr0_scenario["tenants"]["t1"], nr0_scenario["tenants"]["t2"]
    now = datetime(2026, 12, 9, 12, 0)
    due_slot = now - timedelta(minutes=5)
    _, s_active = _make_schedule(isolated_db, t2, nr0_scenario["users"]["u5_globex_admin"], next_run_at=due_slot)
    _, s_suspended = _make_schedule(isolated_db, t1, nr0_scenario["users"]["u1_admin"], next_run_at=due_slot)
    _, s_future = _make_schedule(isolated_db, t2, nr0_scenario["users"]["u5_globex_admin"], next_run_at=now + timedelta(hours=2))
    _suspend(isolated_db, t1)

    enqueued = []
    result = dispatch_due_schedules(isolated_db, now=now.replace(tzinfo=timezone.utc), enqueue=lambda sid, rk: enqueued.append((sid, rk)))

    assert [sid for sid, _ in enqueued] == [s_active.id]
    assert result == {"due": 1, "dispatched": 1, "failed": 0}
    isolated_db.refresh(s_active)
    isolated_db.refresh(s_suspended)
    assert s_active.next_run_at > now  # advanced past the dispatched slot
    assert s_suspended.next_run_at == due_slot  # untouched while suspended

    # Second tick in the same window dispatches nothing (slot already advanced)
    enqueued.clear()
    dispatch_due_schedules(isolated_db, now=now.replace(tzinfo=timezone.utc), enqueue=lambda sid, rk: enqueued.append((sid, rk)))
    assert enqueued == []


def test_fe0_beat_schedule_dispatcher_retries_after_enqueue_failure(nr0_scenario, isolated_db):
    from services.analysis_scheduler import dispatch_due_schedules

    t2 = nr0_scenario["tenants"]["t2"]
    now = datetime(2026, 12, 9, 12, 0)
    due_slot = now - timedelta(minutes=1)
    _, schedule = _make_schedule(isolated_db, t2, nr0_scenario["users"]["u5_globex_admin"], next_run_at=due_slot)

    def broken_enqueue(sid, rk):
        raise ConnectionError("broker unavailable")

    result = dispatch_due_schedules(isolated_db, now=now, enqueue=broken_enqueue)
    assert result["failed"] == 1
    isolated_db.refresh(schedule)
    assert schedule.next_run_at == due_slot  # not advanced, retried next tick


def test_fe0_beat_alert_dispatcher_evaluates_due_live_rules_only(nr0_scenario, isolated_db):
    from services import alert_service

    t1, t2 = nr0_scenario["tenants"]["t1"], nr0_scenario["tenants"]["t2"]
    dbc1, dbc2 = nr0_scenario["db_connections"]["dbc1"], nr0_scenario["db_connections"]["dbc2"]
    globex_admin = nr0_scenario["users"]["u5_globex_admin"]
    now = datetime(2026, 12, 9, 12, 0)

    def _kpi(tenant, conn):
        kpi = models.KpiDefinition(tenant_id=tenant.id, connection_id=conn.id, kpi_title="Refunds", target_column="refund_total")
        isolated_db.add(kpi)
        isolated_db.commit()
        return kpi

    k1, k2 = _kpi(t1, dbc1), _kpi(t2, dbc2)
    due_rule = _make_rule(isolated_db, t2, globex_admin, connection_id=dbc2.id, kpi_id=k2.id)
    recent_rule = _make_rule(
        isolated_db, t2, globex_admin, connection_id=dbc2.id, kpi_id=k2.id,
        cadence="daily", last_evaluated_at=now - timedelta(hours=1),
    )
    _make_rule(isolated_db, t2, globex_admin)  # no live source -> never polled
    _make_rule(isolated_db, t2, globex_admin, connection_id=dbc2.id, kpi_id=k2.id, status="paused")
    _make_rule(isolated_db, t1, nr0_scenario["users"]["u1_admin"], connection_id=dbc1.id, kpi_id=k1.id)
    _suspend(isolated_db, t1)

    evaluated = []
    with patch.object(alert_service, "evaluate_alert_rule", side_effect=lambda db, rule: evaluated.append(rule.id)):
        result = alert_service.dispatch_due_alert_rules(isolated_db, now=now)

    assert evaluated == [due_rule.id]
    assert recent_rule.id not in evaluated
    assert result["candidates"] == 2 and result["evaluated"] == 1


# ---------------------------------------------------------------------------
# FE-0.1-B-T02 — KPI alert email dispatch
# ---------------------------------------------------------------------------

def test_fe0_triggered_alert_sends_email_to_verified_recipients(nr0_scenario, isolated_db):
    from services.alert_service import evaluate_alert_rule

    t1 = nr0_scenario["tenants"]["t1"]
    admin = nr0_scenario["users"]["u1_admin"]
    unverified = nr0_scenario["users"]["u4_unverified"]
    rule = _make_rule(isolated_db, t1, admin, recipient_user_ids_json=[admin.id, unverified.id])

    with patch("services.alert_service.email_service.send_email", return_value=True) as mock_send:
        result = evaluate_alert_rule(isolated_db, rule, observed_value=75.0)

    assert result["event"] is not None
    assert [c.kwargs["to"] for c in mock_send.call_args_list] == [admin.email]
    assert "Refund Spike" in mock_send.call_args.kwargs["subject"]


def test_fe0_preview_and_untriggered_alerts_send_no_email(nr0_scenario, isolated_db):
    from services.alert_service import evaluate_alert_rule

    t1 = nr0_scenario["tenants"]["t1"]
    rule = _make_rule(isolated_db, t1, nr0_scenario["users"]["u1_admin"])

    with patch("services.alert_service.email_service.send_email") as mock_send:
        preview = evaluate_alert_rule(isolated_db, rule, observed_value=75.0, preview_only=True)
        ok = evaluate_alert_rule(isolated_db, rule, observed_value=10.0)
    assert preview["event"] is None and ok["event"] is None
    mock_send.assert_not_called()


def test_fe0_alert_email_failure_never_breaks_event_persistence(nr0_scenario, isolated_db):
    from services.alert_service import evaluate_alert_rule

    t1 = nr0_scenario["tenants"]["t1"]
    rule = _make_rule(isolated_db, t1, nr0_scenario["users"]["u1_admin"])

    with patch("services.alert_service.email_service.send_email", side_effect=RuntimeError("SMTP down")):
        result = evaluate_alert_rule(isolated_db, rule, observed_value=75.0)

    assert result["event"] is not None
    assert isolated_db.query(models.AlertEvent).filter(models.AlertEvent.id == result["event"].id).count() == 1


def test_fe0_alert_recipients_resolve_legacy_email_strings_within_tenant(nr0_scenario, isolated_db):
    from services.alert_service import resolve_alert_recipient_emails

    t1 = nr0_scenario["tenants"]["t1"]
    analyst = nr0_scenario["users"]["u2_analyst"]
    globex = nr0_scenario["users"]["u5_globex_admin"]
    emails = resolve_alert_recipient_emails(isolated_db, t1.id, [analyst.email.upper(), globex.email, globex.id])
    assert emails == [analyst.email]
