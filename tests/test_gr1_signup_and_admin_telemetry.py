"""Task GR-1.1-A-T03: Signup attribution persistence & admin acquisition funnel API."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth  # noqa: E402
import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from routers import users as users_router  # noqa: E402
from services import api_rate_limiter as limiter_mod  # noqa: E402
from services.marketing_telemetry_service import record_marketing_event  # noqa: E402


@pytest.fixture()
def isolated_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    limiter_mod.api_rate_limiter._hits.clear()
    monkeypatch.setattr(users_router, "send_otp_email", lambda *a, **kw: None)
    monkeypatch.setenv("GITHUB_CLIENT_ID", "test-gh-id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "test-gh-secret")
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _auth_header(user: models.User) -> dict[str, str]:
    token = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=timedelta(minutes=30),
    )
    return {"Authorization": f"Bearer {token}"}


def test_email_register_persists_acquisition_and_emits_signup_event(isolated_client) -> None:
    client, SessionLocal = isolated_client
    resp = client.post(
        "/api/auth/register",
        json={
            "email": "founder@acme.io",
            "password": "StrongPassword123!",
            "full_name": "Ada Lovelace",
            "company_name": "Acme BI",
            "attribution": {
                "utm_source": "hackernews",
                "utm_medium": "social",
                "utm_campaign": "show_hn",
                "referrer_host": "news.ycombinator.com",
                "landing_path": "/tools/sql-to-erd?foo=1",
            },
        },
    )
    assert resp.status_code == 200, resp.text
    tenant_id = resp.json()["tenant_id"]

    with SessionLocal() as db:
        tenant = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
        assert tenant is not None
        assert tenant.acquisition_source == "hackernews"
        assert tenant.acquisition_medium == "social"
        assert tenant.acquisition_campaign == "show_hn"
        assert tenant.acquisition_referrer == "news.ycombinator.com"
        assert tenant.acquisition_landing_path == "/tools/sql-to-erd"

        events = (
            db.query(models.MarketingTelemetryEvent)
            .filter(models.MarketingTelemetryEvent.event_type == "signup_completed")
            .all()
        )
        assert len(events) == 1
        assert events[0].tenant_id == tenant_id
        assert events[0].utm_source == "hackernews"
        assert events[0].metadata_json == {"method": "email"}


def test_github_first_login_persists_acquisition_repeat_login_skips(isolated_client, monkeypatch) -> None:
    client, SessionLocal = isolated_client

    def _mock_post(*args, **kwargs):
        res = MagicMock()
        res.json.return_value = {"access_token": "gh-tok"}
        return res

    def _mock_get(url, *args, **kwargs):
        res = MagicMock()
        if "emails" in url:
            res.json.return_value = [{"email": "dev@gh.io", "primary": True}]
        else:
            res.json.return_value = {"name": "Grace Hopper", "login": "grace", "email": "dev@gh.io"}
        return res

    monkeypatch.setattr(users_router.sync_requests, "post", _mock_post)
    monkeypatch.setattr(users_router.sync_requests, "get", _mock_get)

    first = client.post(
        "/api/auth/github-login",
        json={
            "code": "code-1",
            "attribution": {
                "utm_source": "widget",
                "utm_medium": "powered_by",
                "referrer_host": "customer.example.com",
                "landing_path": "/",
            },
        },
    )
    assert first.status_code == 200, first.text

    second = client.post(
        "/api/auth/github-login",
        json={
            "code": "code-2",
            "attribution": {
                "utm_source": "should_not_record",
            },
        },
    )
    assert second.status_code == 200, second.text

    with SessionLocal() as db:
        tenant = db.query(models.Tenant).first()
        assert tenant is not None
        assert tenant.acquisition_source == "widget"
        assert tenant.acquisition_medium == "powered_by"
        assert tenant.acquisition_referrer == "customer.example.com"
        assert tenant.acquisition_landing_path == "/"

        events = (
            db.query(models.MarketingTelemetryEvent)
            .filter(models.MarketingTelemetryEvent.event_type == "signup_completed")
            .all()
        )
        assert len(events) == 1
        assert events[0].metadata_json == {"method": "github"}


def test_invite_token_register_never_overwrites_acquisition_or_emits_signup(isolated_client) -> None:
    client, SessionLocal = isolated_client
    with SessionLocal() as db:
        tenant = models.Tenant(
            name="Existing Co",
            acquisition_source="google",
            acquisition_medium="organic",
            acquisition_campaign=None,
            acquisition_referrer="google.com",
            acquisition_landing_path="/pricing",
        )
        db.add(tenant)
        db.flush()
        invite = models.TenantInvite(
            tenant_id=tenant.id,
            email="teammate@existing.co",
            role="Analyst",
            token="inv-token-123",
            is_accepted=False,
            expires_at=datetime.now(timezone.utc) + timedelta(days=3),
        )
        db.add(invite)
        db.commit()
        tenant_id = tenant.id

    resp = client.post(
        "/api/auth/register",
        json={
            "email": "teammate@existing.co",
            "password": "StrongPassword123!",
            "full_name": "Invited User",
            "invite_token": "inv-token-123",
            "attribution": {
                "utm_source": "reddit",
                "utm_medium": "social",
                "referrer_host": "reddit.com",
                "landing_path": "/blog",
            },
        },
    )
    assert resp.status_code == 200, resp.text

    with SessionLocal() as db:
        refreshed = db.query(models.Tenant).filter(models.Tenant.id == tenant_id).first()
        assert refreshed.acquisition_source == "google"
        assert refreshed.acquisition_medium == "organic"
        assert refreshed.acquisition_referrer == "google.com"
        assert refreshed.acquisition_landing_path == "/pricing"
        assert (
            db.query(models.MarketingTelemetryEvent)
            .filter(models.MarketingTelemetryEvent.event_type == "signup_completed")
            .count()
            == 0
        )


def test_admin_acquisition_telemetry_aggregates_and_enforces_rbac(isolated_client) -> None:
    client, SessionLocal = isolated_client
    with SessionLocal() as db:
        staff = models.User(
            email="staff@dataspeak.ai",
            hashed_password=auth.get_password_hash("Pass123!"),
            platform_role="superadmin",
            is_platform_admin=True,
            is_verified=True,
            tenant_id=None,
        )
        tenant = models.Tenant(
            name="Beta Org",
            acquisition_source="hackernews",
            acquisition_medium="social",
            acquisition_campaign="launch",
            acquisition_referrer="news.ycombinator.com",
            acquisition_landing_path="/tools/sql-to-erd",
        )
        db.add(staff)
        db.add(tenant)
        db.flush()
        tenant_admin = models.User(
            email="admin@beta.org",
            hashed_password=auth.get_password_hash("Pass123!"),
            role="Admin",
            is_verified=True,
            tenant_id=tenant.id,
        )
        db.add(tenant_admin)

        record_marketing_event(
            db,
            event_type="pageview",
            path="/tools/sql-to-erd",
            visitor_day_hash="v1" + "0" * 30,
            utm_source="hackernews",
            referrer_host="news.ycombinator.com",
            commit=False,
        )
        record_marketing_event(
            db,
            event_type="tool_run",
            path="/tools/sql-to-erd",
            visitor_day_hash="v1" + "0" * 30,
            utm_source="hackernews",
            commit=False,
        )
        record_marketing_event(
            db,
            event_type="cta_click",
            path="/tools/sql-to-erd",
            visitor_day_hash="v1" + "0" * 30,
            utm_source="hackernews",
            commit=False,
        )
        record_marketing_event(
            db,
            event_type="pageview",
            path="/pricing",
            visitor_day_hash="v2" + "0" * 30,
            referrer_host="perplexity.ai",
            commit=False,
        )
        record_marketing_event(
            db,
            event_type="pageview",
            path="/",
            visitor_day_hash="v3" + "0" * 30,
            commit=False,
        )
        record_marketing_event(
            db,
            event_type="signup_completed",
            path="/signup",
            visitor_day_hash="v1" + "0" * 30,
            utm_source="hackernews",
            tenant_id=tenant.id,
            metadata={"method": "email"},
            commit=False,
        )
        db.commit()
        staff_hdr = _auth_header(staff)
        tenant_hdr = _auth_header(tenant_admin)
        tenant_id = tenant.id

    forbidden = client.get("/api/admin/acquisition-telemetry?days=14", headers=tenant_hdr)
    assert forbidden.status_code == 403

    res = client.get("/api/admin/acquisition-telemetry?days=14", headers=staff_hdr)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["days"] == 14
    assert body["totals"]["unique_visitors"] == 3
    assert body["totals"]["pageviews"] == 3
    assert body["totals"]["tool_runs"] == 1
    assert body["totals"]["cta_clicks"] == 1
    assert body["totals"]["signups"] == 1
    assert body["totals"]["visitor_to_signup_rate_pct"] == pytest.approx(33.3, abs=0.2)

    sources = {row["source"]: row for row in body["top_sources"]}
    assert set(sources.keys()) == {"hackernews", "perplexity.ai", "direct"}
    assert sources["hackernews"]["signups"] == 1

    paths = {row["path"]: row for row in body["top_paths"]}
    assert "/tools/sql-to-erd" in paths
    assert len(body["recent_signups"]) == 1
    assert body["recent_signups"][0]["tenant_name"] == "Beta Org"

    detail_res = client.get(f"/api/admin/tenants/{tenant_id}", headers=staff_hdr)
    assert detail_res.status_code == 200, detail_res.text
    detail = detail_res.json()
    assert detail["acquisition_source"] == "hackernews"
    assert detail["acquisition_medium"] == "social"
    assert detail["acquisition_campaign"] == "launch"
    assert detail["acquisition_referrer"] == "news.ycombinator.com"
    assert detail["acquisition_landing_path"] == "/tools/sql-to-erd"
