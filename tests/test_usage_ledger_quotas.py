"""Tests for NR-3.1-B: Atomic Quota Reservations, Reconciled Usage Ledger, Stream Leases & Fail-Closed Rate Limiting."""

import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

import auth
import models
from database import Base
from services import usage_ledger_service
from services.usage_ledger_service import QuotaExceededError
from services.widget_rate_limiter import EnforcementUnavailableError, WidgetRateLimiter, widget_limiter


def _seed_tenant_user(
    db,
    *,
    name: str = "Acme",
    email: str = "admin@acme.com",
    role: str = "Admin",
    plan: str = "Starter",
    is_platform_admin: bool = False,
    tenant=None,
):
    if tenant is None:
        tenant = models.Tenant(name=name, plan=plan)
        db.add(tenant)
        db.flush()

    user = models.User(
        email=email.lower(),
        full_name=email.split("@")[0].title(),
        hashed_password=auth.get_password_hash("StrongPass123!"),
        tenant_id=tenant.id,
        role=role,
        is_platform_admin=is_platform_admin,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()
    db.add(models.Membership(user_id=user.id, tenant_id=tenant.id, is_owner=(role == "Admin")))
    db.commit()
    db.refresh(tenant)
    db.refresh(user)
    return tenant, user


def _auth_header(user: models.User):
    tok = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=timedelta(minutes=30),
    )
    return {"Authorization": f"Bearer {tok}"}


def test_concurrent_quota_reservation_race_and_idempotency(tmp_path):
    """NR-3.1-B-T01: 10 concurrent threads competing for limit=3 -> 3 succeed, 7 get QuotaExceededError; idempotent on request_id."""
    db_file = tmp_path / "race.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    seed_db = SessionLocal()
    tenant, user = _seed_tenant_user(seed_db, name="RaceCo", email="race@co.com")
    seed_db.add(models.RateLimit(tenant_id=tenant.id, endpoint_group="monthly_billable_units", max_requests_per_min=3))
    seed_db.commit()
    tenant_id = tenant.id
    user_id = user.id
    seed_db.close()

    barrier = threading.Barrier(10)
    results = []
    lock = threading.Lock()

    def worker(idx: int):
        s = SessionLocal()
        try:
            barrier.wait(timeout=10)
            res = usage_ledger_service.reserve_monthly_quota(
                s,
                tenant_id=tenant_id,
                request_id=f"req-race-{idx}",
                units=1,
                feature="widget_chat",
                user_id=user_id,
                billing_period="2026-12",
            )
            with lock:
                results.append(("ok", res.id))
        except QuotaExceededError:
            with lock:
                results.append(("quota", None))
        finally:
            s.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    ok_count = sum(1 for kind, _ in results if kind == "ok")
    quota_count = sum(1 for kind, _ in results if kind == "quota")
    assert ok_count == 3
    assert quota_count == 7

    # Idempotent replay on an existing request_id succeeds without consuming extra capacity
    check_db = SessionLocal()
    existing = (
        check_db.query(models.UsageReservation)
        .filter_by(tenant_id=tenant_id, status="reserved")
        .first()
    )
    replayed = usage_ledger_service.reserve_monthly_quota(
        check_db,
        tenant_id=tenant_id,
        request_id=existing.request_id,
        units=1,
        billing_period="2026-12",
    )
    assert replayed.id == existing.id
    check_db.close()
    engine.dispose()


def test_ledger_idempotent_settlement_retries_cancelled_and_month_isolation(isolated_db):
    """NR-3.1-B-T02: Duplicate callbacks do not double count; cancelled/retry billable_units == 0; YYYY-MM isolation."""
    tenant, user = _seed_tenant_user(isolated_db, name="LedgerCo", email="ledger@co.com")
    isolated_db.add(models.RateLimit(tenant_id=tenant.id, endpoint_group="monthly_billable_units", max_requests_per_min=5))
    isolated_db.commit()

    # Reserve in 2026-11
    res_nov = usage_ledger_service.reserve_monthly_quota(
        isolated_db,
        tenant_id=tenant.id,
        request_id="req-nov-1",
        units=1,
        feature="query",
        user_id=user.id,
        billing_period="2026-11",
    )
    assert res_nov.billing_period == "2026-11"

    # Retry attempt 1 consumes operational tokens/cost but 0 customer billable units
    retry_entry = usage_ledger_service.record_attempt_consumption(
        isolated_db,
        "req-nov-1",
        attempt_number=1,
        tenant_id=tenant.id,
        user_id=user.id,
        feature="query",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=400,
        output_tokens=100,
        is_estimated=False,
        outcome="retry",
        operational_cost_usd=0.0005,
        billing_period="2026-11",
    )
    assert retry_entry.billable_units == 0
    assert retry_entry.outcome == "retry"

    # Completion attempt 2 settles the reservation once
    comp_entry = usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-nov-1",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=450,
        output_tokens=200,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        attempt_number=2,
        operational_cost_usd=0.0008,
    )
    assert comp_entry.billable_units == 1

    # Duplicate callback for (req-nov-1, attempt_number=2) is ignored idempotently
    dup_entry = usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-nov-1",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=450,
        output_tokens=200,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        attempt_number=2,
    )
    assert dup_entry.id == comp_entry.id

    # Cancelled request records operational usage with 0 billable units and releases reservation
    usage_ledger_service.reserve_monthly_quota(
        isolated_db,
        tenant_id=tenant.id,
        request_id="req-nov-cancel",
        units=1,
        feature="widget_chat",
        billing_period="2026-11",
    )
    cancel_entry = usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-nov-cancel",
        provider="gemini",
        input_tokens=300,
        output_tokens=40,
        is_estimated=True,
        billable_units=1,  # forced to 0 on cancelled!
        outcome="cancelled",
        attempt_number=1,
        operational_cost_usd=0.0002,
    )
    assert cancel_entry.billable_units == 0
    cancelled_res = isolated_db.query(models.UsageReservation).filter_by(request_id="req-nov-cancel").first()
    assert cancelled_res.status == "released"

    nov_summary = usage_ledger_service.get_usage_summary(isolated_db, tenant.id, billing_period="2026-11")
    assert nov_summary["billable_units"] == 1
    assert nov_summary["measured_tokens"] == (400 + 100) + (450 + 200)
    assert nov_summary["estimated_tokens"] == 340
    assert nov_summary["cancelled_attempts"] == 1
    assert nov_summary["retry_attempts"] == 1

    # Month boundary isolation: 2026-12 starts clean at 0
    dec_summary = usage_ledger_service.get_usage_summary(isolated_db, tenant.id, billing_period="2026-12")
    assert dec_summary["billable_units"] == 0
    assert dec_summary["measured_tokens"] == 0


def test_abandoned_reservation_reconciliation_endpoint(isolated_app, isolated_db):
    """NR-3.1-B-T03: Stale reservations past expires_at are reconciled via POST /api/usage/reconcile."""
    tenant, admin = _seed_tenant_user(isolated_db, name="ReconcileCo", email="admin@rec.com")
    _, viewer = _seed_tenant_user(isolated_db, name="ReconcileCo", email="viewer@rec.com", role="Viewer", tenant=tenant)
    isolated_db.add(models.RateLimit(tenant_id=tenant.id, endpoint_group="monthly_billable_units", max_requests_per_min=1))
    isolated_db.commit()

    past_now = datetime.now(timezone.utc) - timedelta(minutes=10)
    usage_ledger_service.reserve_monthly_quota(
        isolated_db,
        tenant_id=tenant.id,
        request_id="req-abandoned-1",
        units=1,
        ttl_seconds=60,
        now=past_now,
    )

    # Non-admin cannot reconcile
    assert isolated_app.post("/api/usage/reconcile", headers=_auth_header(viewer)).status_code == 403

    # Admin reconciles abandoned reservation
    rec_res = isolated_app.post("/api/usage/reconcile", headers=_auth_header(admin))
    assert rec_res.status_code == 200
    assert rec_res.json()["expired_reservations_released"] == 1

    # Capacity is now free for a new reservation
    new_res = usage_ledger_service.reserve_monthly_quota(
        isolated_db,
        tenant_id=tenant.id,
        request_id="req-fresh-1",
        units=1,
    )
    assert new_res.status == "reserved"


def test_stream_lease_isolation_bounded_renewal_and_expiry_reclaim(monkeypatch):
    """NR-3.1-B-T04: Unique stream leases cannot be released by another caller; expired leases auto-reclaim; renewal is bounded."""
    limiter = WidgetRateLimiter()
    limiter.redis_client = None
    pub_key = "pk_live_lease_isolation"

    fake_clock = [1000.0]
    monkeypatch.setattr(time, "time", lambda: fake_clock[0])

    lease_a = limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60)
    lease_b = limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60)
    assert lease_a is not None and lease_b is not None and lease_a != lease_b

    # Capacity full -> 3rd lease rejected
    assert limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60) is None

    # Wrong lease_id cannot release lease_b
    assert limiter.release_stream_lease(pub_key, "wrong-lease-id") is False
    assert limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60) is None

    # Releasing lease_a frees exactly 1 slot while lease_b stays active
    assert limiter.release_stream_lease(pub_key, lease_a) is True
    assert limiter.release_stream_lease(pub_key, lease_a) is False

    # Bounded renewal on lease_b (clamped to MAX_LEASE_TTL_SECONDS = 300)
    assert limiter.renew_stream_lease(pub_key, lease_b, ttl_seconds=9999) is True
    assert limiter._stream_leases[pub_key][lease_b] == pytest.approx(1000.0 + limiter.MAX_LEASE_TTL_SECONDS)
    assert limiter.renew_stream_lease(pub_key, lease_a, ttl_seconds=60) is False

    # Advance clock past MAX_LEASE_TTL_SECONDS -> lease_b expires and auto-reclaims capacity
    fake_clock[0] += limiter.MAX_LEASE_TTL_SECONDS + 1.0
    lease_c = limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60)
    lease_d = limiter.acquire_stream_lease(pub_key, max_concurrent=2, ttl_seconds=60)
    assert lease_c is not None and lease_d is not None


def test_fail_closed_503_on_redis_outage_vs_real_429_and_widget_ledger_settlement(
    isolated_app, isolated_db, monkeypatch
):
    """NR-3.1-B-T05: Production/fail-closed Redis outage returns 503; real Redis limit returns 429; widget chat reserves/settles."""
    tenant, admin = _seed_tenant_user(isolated_db, name="WidgetCo", email="admin@widget.com", plan="Pro")
    wk = models.WidgetKey(
        tenant_id=tenant.id,
        name="Prod Widget",
        public_key="pk_live_nr31b_widget",
        enabled=True,
        allowed_origins=["https://widget.example.com"],
        allow_sql=False,
        monthly_message_cap=100,
    )
    isolated_db.add(wk)
    isolated_db.commit()
    isolated_db.refresh(wk)

    orig_redis = widget_limiter.redis_client
    try:
        # 1. Fail-closed 503 when Redis is unavailable
        widget_limiter.redis_client = None
        monkeypatch.setenv("ENFORCE_REDIS_FAIL_CLOSED", "true")

        sess_503 = isolated_app.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://widget.example.com"},
        )
        assert sess_503.status_code == 503

        # 2. Normal dev/test handshake succeeds when fail-closed is off
        monkeypatch.setenv("ENFORCE_REDIS_FAIL_CLOSED", "false")
        sess_ok = isolated_app.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://widget.example.com"},
        )
        assert sess_ok.status_code == 200
        sess_token = sess_ok.json()["session_token"]

        # 3. Failing Redis with fail-closed -> HTTP 503 on /api/widget/chat
        failing_redis = MagicMock()
        failing_redis.eval.side_effect = ConnectionError("Redis down")
        failing_redis.ping.side_effect = ConnectionError("Redis down")
        widget_limiter.redis_client = failing_redis
        monkeypatch.setenv("ENFORCE_REDIS_FAIL_CLOSED", "true")

        chat_503 = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": sess_token, "query": "Hello?"},
            headers={"Origin": "https://widget.example.com"},
        )
        assert chat_503.status_code == 503

        # 4. Working Redis returning rate-limit denial -> HTTP 429 with Retry-After
        limiting_redis = MagicMock()
        limiting_redis.eval.return_value = [0, 17]
        limiting_redis.ping.return_value = True
        widget_limiter.redis_client = limiting_redis

        chat_429 = isolated_app.post(
            "/api/widget/chat",
            json={"session_token": sess_token, "query": "Hello?"},
            headers={"Origin": "https://widget.example.com"},
        )
        assert chat_429.status_code == 429
        assert chat_429.headers.get("Retry-After") == "17"

        # 5. Working Redis allowing request -> settles UsageLedgerEntry (billable_units=1)
        allowing_redis = MagicMock()
        allowing_redis.eval.return_value = [1, 0]
        allowing_redis.ping.return_value = True
        widget_limiter.redis_client = allowing_redis
        monkeypatch.setenv("ENFORCE_REDIS_FAIL_CLOSED", "false")

        with patch("routers.widget.call_gemini_api", return_value="Widget answer"):
            chat_ok = isolated_app.post(
                "/api/widget/chat",
                json={"session_token": sess_token, "query": "What is our SLA?"},
                headers={"Origin": "https://widget.example.com"},
            )
        assert chat_ok.status_code == 200
        entries = isolated_db.query(models.UsageLedgerEntry).filter_by(tenant_id=tenant.id).all()
        assert len(entries) == 1
        assert entries[0].billable_units == 1
        assert entries[0].outcome == "completed"

        # 6. Resource health endpoint reflects 503 and 429 counts (tenant-scoped >= 1, platform global >= 2)
        health_res = isolated_app.get("/api/system/resource-health", headers=_auth_header(admin))
        assert health_res.status_code == 200
        health_json = health_res.json()
        assert health_json["rejection_counts"]["enforcement_unavailable_503"] >= 1
        assert health_json["rejection_counts"]["rate_limited_429"] >= 1

        _, platform_admin = _seed_tenant_user(
            isolated_db, name="Platform", email="padmin@dataspeak.ai", role="Admin", is_platform_admin=True, tenant=tenant
        )
        global_health = isolated_app.get("/api/system/resource-health", headers=_auth_header(platform_admin))
        assert global_health.status_code == 200
        assert global_health.json()["rejection_counts"]["enforcement_unavailable_503"] >= 2
    finally:
        widget_limiter.redis_client = orig_redis
        widget_limiter._key_buckets.clear()
        widget_limiter._ip_buckets.clear()
        widget_limiter._session_buckets.clear()
        widget_limiter._stream_leases.clear()
        widget_limiter._active_streams.clear()


def test_widget_stream_cancellation_releases_lease_and_zero_billable_units(isolated_app, isolated_db):
    """NR-3.1-B: Aborted/cancelled widget stream releases its unique lease and settles billable_units == 0."""
    tenant, _ = _seed_tenant_user(isolated_db, name="StreamCo", email="admin@stream.com", plan="Starter")
    wk = models.WidgetKey(
        tenant_id=tenant.id,
        name="Stream Widget",
        public_key="pk_live_nr31b_stream",
        enabled=True,
        allowed_origins=["https://stream.example.com"],
        allow_sql=False,
        monthly_message_cap=100,
    )
    isolated_db.add(wk)
    isolated_db.commit()

    orig_redis = widget_limiter.redis_client
    widget_limiter.redis_client = None
    try:
        sess = isolated_app.post(
            "/api/widget/session",
            json={"public_key": wk.public_key},
            headers={"Origin": "https://stream.example.com"},
        ).json()

        async def failing_stream(*args, **kwargs):
            yield "partial "
            raise RuntimeError("Upstream provider aborted")

        with patch("services.llm_generation_service.llm_gateway.generate_stream", side_effect=failing_stream):
            resp = isolated_app.post(
                "/api/widget/chat",
                json={"session_token": sess["session_token"], "query": "Explain SLA", "stream": True},
                headers={"Origin": "https://stream.example.com"},
            )
        assert resp.status_code == 200
        assert "interrupted" in resp.text.lower() or "error" in resp.text.lower()

        # Stream lease released
        assert widget_limiter.active_stream_lease_count() == 0

        # Reservation released with 0 customer billable units
        entries = isolated_db.query(models.UsageLedgerEntry).filter_by(tenant_id=tenant.id).all()
        assert len(entries) == 1
        assert entries[0].outcome == "cancelled"
        assert entries[0].billable_units == 0
        res_row = isolated_db.query(models.UsageReservation).filter_by(tenant_id=tenant.id).first()
        assert res_row.status == "released"
    finally:
        widget_limiter.redis_client = orig_redis
        widget_limiter._key_buckets.clear()
        widget_limiter._ip_buckets.clear()
        widget_limiter._session_buckets.clear()
        widget_limiter._stream_leases.clear()
        widget_limiter._active_streams.clear()


def test_usage_endpoints_plan_limits_and_measured_vs_estimated_separation(isolated_app, isolated_db):
    """NR-3.1-B-T06: Plan limits replace hardcoded 500k; measured vs estimated tokens separated; ledger RBAC enforced."""
    tenant_pro, admin_pro = _seed_tenant_user(isolated_db, name="ProCorp", email="admin@pro.com", plan="Pro")
    _, analyst_pro = _seed_tenant_user(
        isolated_db, name="ProCorp", email="analyst@pro.com", role="Analyst", tenant=tenant_pro
    )

    now = datetime.now(timezone.utc)
    # Seed legacy pre-cutover QueryLog (estimated)
    isolated_db.add(
        models.QueryLog(
            tenant_id=tenant_pro.id,
            user_id=analyst_pro.id,
            source="web",
            natural_query="Legacy Q",
            status="success",
            tokens_used=1200,
            created_at=(now - timedelta(hours=2)).replace(tzinfo=None),
        )
    )
    isolated_db.commit()

    # Seed measured ledger entry for admin_pro and estimated ledger entry for analyst_pro
    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-pro-measured",
        tenant_id=tenant_pro.id,
        user_id=admin_pro.id,
        feature="query",
        provider="gemini",
        model_name="gemini-2.5-flash",
        input_tokens=2000,
        output_tokens=500,
        is_estimated=False,
        billable_units=1,
        outcome="completed",
        operational_cost_usd=0.0012,
        now=now,
    )
    usage_ledger_service.settle_usage_reservation(
        isolated_db,
        "req-pro-est",
        tenant_id=tenant_pro.id,
        user_id=analyst_pro.id,
        feature="widget_chat",
        provider="llm_gateway",
        input_tokens=300,
        output_tokens=100,
        is_estimated=True,
        billable_units=1,
        outcome="completed",
        now=now,
    )

    for path in ("/api/usage", "/api/analytics/usage"):
        usage_res = isolated_app.get(path, headers=_auth_header(admin_pro), params={"period": "7d"})
        assert usage_res.status_code == 200
        u = usage_res.json()
        assert u["plan"] == "Pro"
        assert u["token_limit"] == 2_500_000
        assert u["billable_units_limit"] == 5_000
        assert u["quota_source"] == "plan_policy"
        assert u["measured_tokens"] == 2500
        assert u["estimated_tokens"] == 1200 + 400
        assert u["tokens_used"] == 2500 + 1600
        assert u["billable_units_used"] == 2
        assert u["has_estimated_legacy_data"] is True
        assert u["accounting_cutover_at"] is not None

    # Ledger: admin sees all 2 entries; non-admin analyst sees only own 1 entry and gets 403 on resource-health
    admin_ledger = isolated_app.get("/api/usage/ledger", headers=_auth_header(admin_pro)).json()
    assert admin_ledger["total"] == 2
    assert admin_ledger["summary"]["measured_tokens"] == 2500
    assert admin_ledger["summary"]["estimated_tokens"] == 400

    analyst_ledger = isolated_app.get("/api/usage/ledger", headers=_auth_header(analyst_pro)).json()
    assert analyst_ledger["total"] == 1
    assert analyst_ledger["items"][0]["request_id"] == "req-pro-est"

    assert isolated_app.get("/api/system/resource-health", headers=_auth_header(analyst_pro)).status_code == 403


def test_alembic_020_upgrade_and_downgrade_idempotent(tmp_path):
    """NR-3.1-B-T07: Verify 020_usage_ledger_quotas upgrades from 019, downgrades cleanly, and upgrades idempotently."""
    from sqlalchemy import text

    db_file = tmp_path / "mig_020.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url)

    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE tenants (id INTEGER PRIMARY KEY, name VARCHAR NOT NULL)"))
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR NOT NULL, tenant_id INTEGER)"))

    backend_dir = Path(__file__).parent.parent / "backend"
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.stamp(cfg, "019_enterprise_identity_audit")
    command.upgrade(cfg, "head")

    insp = inspect(engine)
    assert {"usage_reservations", "usage_ledger_entries"}.issubset(set(insp.get_table_names()))
    assert "idx_usage_res_tenant_period_status" in {i["name"] for i in insp.get_indexes("usage_reservations")}
    assert "idx_usage_ledger_tenant_period" in {i["name"] for i in insp.get_indexes("usage_ledger_entries")}

    command.downgrade(cfg, "019_enterprise_identity_audit")
    tables_after_down = set(inspect(engine).get_table_names())
    assert "usage_reservations" not in tables_after_down
    assert "usage_ledger_entries" not in tables_after_down

    command.upgrade(cfg, "head")
    assert {"usage_reservations", "usage_ledger_entries"}.issubset(set(inspect(engine).get_table_names()))
    engine.dispose()


def test_chat_stream_on_abort_respects_on_complete_failure_and_static_fallback():
    """Verify chat_stream triggers on_abort when on_complete fails, and suppresses on_abort when static_fallback succeeds."""
    import asyncio
    from services.chat_stream import stream_chat_response

    async def _run():
        fake_req = MagicMock()
        async def not_disc():
            return False
        fake_req.is_disconnected = not_disc

        # 1. on_complete raises -> PERSISTENCE_FAILED -> on_abort MUST fire
        abort_calls_1 = []
        async def stream_ok(*args, **kwargs):
            yield "hello"

        gw1 = MagicMock()
        gw1.generate_stream = stream_ok

        def failing_complete(_ans):
            raise RuntimeError("DB commit failed")

        events_1 = []
        async for ev in stream_chat_response(
            request=fake_req,
            conversation_id=1,
            user_query="hi",
            prompt="hi",
            tenant_id=1,
            gateway=gw1,
            on_complete=failing_complete,
            on_abort=lambda reason: abort_calls_1.append(reason),
        ):
            events_1.append(ev)
        assert any("PERSISTENCE_FAILED" in ev for ev in events_1)
        assert abort_calls_1 == ["cancelled"]

        # 2. Pre-first-token failure with static_fallback succeeding -> on_abort MUST NOT fire
        abort_calls_2 = []
        complete_calls_2 = []
        async def stream_empty_fail(*args, **kwargs):
            if False:
                yield ""
            raise RuntimeError("Provider down")

        gw2 = MagicMock()
        gw2.generate_stream = stream_empty_fail

        events_2 = []
        async for ev in stream_chat_response(
            request=fake_req,
            conversation_id=2,
            user_query="hi",
            prompt="hi",
            tenant_id=1,
            gateway=gw2,
            on_complete=lambda ans: complete_calls_2.append(ans) or {"message_id": 99},
            static_fallback="Fallback answer",
            on_abort=lambda reason: abort_calls_2.append(reason),
        ):
            events_2.append(ev)
        assert complete_calls_2 == ["Fallback answer"]
        assert abort_calls_2 == []
        assert any('"done": true' in ev for ev in events_2)

    asyncio.run(_run())

