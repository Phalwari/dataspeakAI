"""Task GR-1.1-A-T02: Marketing telemetry service, public ingress & non-credentialed CORS."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from services import api_rate_limiter as limiter_mod  # noqa: E402
from services.marketing_telemetry_service import (  # noqa: E402
    compute_visitor_day_hash,
    normalize_telemetry_path,
    prune_old_marketing_telemetry,
    record_marketing_event,
    sanitize_referrer_host,
)


@pytest.fixture()
def telemetry_client(monkeypatch):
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
    monkeypatch.setenv("MARKETING_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("TELEMETRY_INGEST_LIMIT_PER_MIN", "60")
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def test_public_telemetry_records_event_without_raw_ip_or_ua(telemetry_client) -> None:
    client, SessionLocal = telemetry_client
    raw_ip = "203.0.113.42"
    raw_ua = "Mozilla/5.0 UniqueAgent/9.9"

    resp = client.post(
        "/api/public/telemetry/event",
        json={
            "event_type": "pageview",
            "path": "/tools/sql-to-erd?debug=1#top",
            "utm_source": "hackernews",
            "utm_medium": "social",
            "utm_campaign": "launch",
            "referrer": "https://news.ycombinator.com/item?id=99999",
            "metadata": {"tool": "sql_to_erd"},
        },
        headers={
            "X-Forwarded-For": raw_ip,
            "User-Agent": raw_ua,
        },
    )
    assert resp.status_code == 202
    assert resp.json() == {"recorded": True}

    with SessionLocal() as db:
        rows = db.query(models.MarketingTelemetryEvent).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.event_type == "pageview"
        assert row.path == "/tools/sql-to-erd"
        assert row.utm_source == "hackernews"
        assert row.utm_medium == "social"
        assert row.utm_campaign == "launch"
        assert row.referrer_host == "news.ycombinator.com"
        assert len(row.visitor_day_hash) == 32
        assert raw_ip not in row.visitor_day_hash
        assert raw_ua not in row.visitor_day_hash

    day1 = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    day2 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
    h1a = compute_visitor_day_hash(raw_ip, raw_ua, now=day1)
    h1b = compute_visitor_day_hash(raw_ip, raw_ua, now=day1 + timedelta(hours=5))
    h2 = compute_visitor_day_hash(raw_ip, raw_ua, now=day2)
    assert h1a == h1b
    assert h1a != h2


def test_sanitize_referrer_host_strips_tokens_and_self_hosts() -> None:
    assert sanitize_referrer_host("https://partner.io/cb?token=secret") == "partner.io"
    assert sanitize_referrer_host("https://www.news.ycombinator.com:8443/item?id=1") == "news.ycombinator.com"
    assert sanitize_referrer_host("https://app.dataspeak.live/verify-email?email=a@b.com") is None
    assert sanitize_referrer_host("https://dataspeak.live/") is None
    assert sanitize_referrer_host("https://www.dataspeak.live/pricing") is None
    assert sanitize_referrer_host("http://localhost:5173/") is None
    assert sanitize_referrer_host("http://127.0.0.1:8000/docs") is None
    assert sanitize_referrer_host("") is None
    assert sanitize_referrer_host(None) is None
    assert normalize_telemetry_path("pricing?ref=x#plan") == "/pricing"


def test_public_telemetry_rejects_signup_completed_with_422(telemetry_client) -> None:
    client, _SessionLocal = telemetry_client
    resp = client.post(
        "/api/public/telemetry/event",
        json={"event_type": "signup_completed", "path": "/signup"},
    )
    assert resp.status_code == 422


def test_public_telemetry_kill_switch_and_rate_limit(telemetry_client, monkeypatch) -> None:
    client, SessionLocal = telemetry_client

    monkeypatch.setenv("MARKETING_TELEMETRY_ENABLED", "false")
    disabled_resp = client.post(
        "/api/public/telemetry/event",
        json={"event_type": "pageview", "path": "/"},
    )
    assert disabled_resp.status_code == 202
    assert disabled_resp.json() == {"recorded": False}
    with SessionLocal() as db:
        assert db.query(models.MarketingTelemetryEvent).count() == 0

    monkeypatch.setenv("MARKETING_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("TELEMETRY_INGEST_LIMIT_PER_MIN", "2")
    limiter_mod.api_rate_limiter._hits.clear()

    r1 = client.post("/api/public/telemetry/event", json={"event_type": "pageview", "path": "/a"})
    r2 = client.post("/api/public/telemetry/event", json={"event_type": "pageview", "path": "/b"})
    r3 = client.post("/api/public/telemetry/event", json={"event_type": "pageview", "path": "/c"})
    assert r1.status_code == 202
    assert r2.status_code == 202
    assert r3.status_code == 429


def test_public_telemetry_cors_allows_marketing_origin_without_credentials(telemetry_client) -> None:
    client, _SessionLocal = telemetry_client
    preflight = client.options(
        "/api/public/telemetry/event",
        headers={
            "Origin": "https://www.dataspeak.live",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "https://www.dataspeak.live"
    assert "access-control-allow-credentials" not in {k.lower() for k in preflight.headers.keys()}

    post_resp = client.post(
        "/api/public/telemetry/event",
        json={"event_type": "pageview", "path": "/pricing"},
        headers={"Origin": "https://www.dataspeak.live"},
    )
    assert post_resp.status_code == 202
    assert post_resp.headers.get("access-control-allow-origin") == "https://www.dataspeak.live"
    assert "access-control-allow-credentials" not in {k.lower() for k in post_resp.headers.keys()}


def test_prune_old_marketing_telemetry_deletes_rows_older_than_90_days(telemetry_client) -> None:
    _client, SessionLocal = telemetry_client
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        old_ev = record_marketing_event(
            db,
            event_type="pageview",
            path="/old",
            visitor_day_hash="a" * 32,
            commit=False,
        )
        old_ev.created_at = now - timedelta(days=95)
        recent_ev = record_marketing_event(
            db,
            event_type="pageview",
            path="/recent",
            visitor_day_hash="b" * 32,
            commit=False,
        )
        recent_ev.created_at = now - timedelta(days=10)
        db.commit()

        deleted = prune_old_marketing_telemetry(db, retention_days=90)
        assert deleted == 1
        remaining = db.query(models.MarketingTelemetryEvent).all()
        assert [r.path for r in remaining] == ["/recent"]
