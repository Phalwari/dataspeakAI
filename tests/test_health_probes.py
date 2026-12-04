from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import main
from routers import chat as chat_router


@pytest.fixture(autouse=True)
def _reset_health_cache(monkeypatch):
    monkeypatch.setattr(main, "_migrations_verified", False, raising=False)


def test_health_live_always_200():
    client = TestClient(main.app)
    resp = client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "alive"}


def test_health_ready_503_redacts_secrets_while_live_200():
    client = TestClient(main.app)
    with (
        patch("main.inspect_database_layout", return_value={"layout": "LAYOUT_CURRENT"}),
        patch("main.storage_service.health_check", return_value=(False, "postgresql://user:supersecret@db:5432/app failed")),
        patch("main.get_embedding_warmup_status", return_value={"ok": True, "detail": "ready"}),
    ):
        live_resp = client.get("/health/live")
        assert live_resp.status_code == 200
        assert live_resp.json() == {"status": "alive"}

        ready_resp = client.get("/health/ready")
        assert ready_resp.status_code == 503
        assert "supersecret" not in ready_resp.text
        body = ready_resp.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["storage"]["ok"] is False
        assert "***@" in body["checks"]["storage"]["detail"]


def test_health_ready_migration_drift_and_recovery():
    client = TestClient(main.app)
    mock_inspect = MagicMock(
        side_effect=[
            {"layout": "LAYOUT_LEGACY"},
            {"layout": "LAYOUT_CURRENT"},
        ]
    )
    with (
        patch("main.inspect_database_layout", mock_inspect),
        patch("main.storage_service.health_check", return_value=(True, "local:storage")),
        patch("main.get_embedding_warmup_status", return_value={"ok": True, "detail": "ready"}),
    ):
        r1 = client.get("/health/ready")
        assert r1.status_code == 503
        assert r1.json()["checks"]["migrations"]["ok"] is False

        r2 = client.get("/health/ready")
        assert r2.status_code == 200
        assert r2.json()["checks"]["migrations"]["ok"] is True

        # Subsequent call uses cached LAYOUT_CURRENT result without re-calling inspect_database_layout
        r3 = client.get("/health/ready")
        assert r3.status_code == 200
        assert r3.json()["checks"]["migrations"]["ok"] is True
        assert mock_inspect.call_count == 2


def test_health_ready_respects_embedding_warmup_state():
    client = TestClient(main.app)
    warmup_mock = MagicMock(
        side_effect=[
            {"ok": False, "detail": "warming"},
            {"ok": True, "detail": "ready"},
        ]
    )
    with (
        patch("main.inspect_database_layout", return_value={"layout": "LAYOUT_CURRENT"}),
        patch("main.storage_service.health_check", return_value=(True, "local:storage")),
        patch("main.get_embedding_warmup_status", warmup_mock),
    ):
        r1 = client.get("/health/ready")
        assert r1.status_code == 503
        assert r1.json()["checks"]["embeddings"] == {"ok": False, "detail": "warming"}

        r2 = client.get("/health/ready")
        assert r2.status_code == 200
        assert r2.json()["checks"]["embeddings"] == {"ok": True, "detail": "ready"}


def test_async_embedding_warmup_transitions_to_ready(monkeypatch):
    import threading

    gate = threading.Event()
    monkeypatch.setattr(chat_router, "_warmup_state", "not_required")
    monkeypatch.setattr(chat_router, "_warmup_error", None)
    monkeypatch.setattr(chat_router, "_warmup_thread", None)
    monkeypatch.setenv("WARMUP_EMBEDDINGS_ON_STARTUP", "true")

    def _slow_embeddings():
        gate.wait(timeout=2.0)
        return object()

    with patch.object(chat_router, "get_embeddings", side_effect=_slow_embeddings):
        chat_router.start_embedding_warmup_async()
        # Non-blocking: immediately in warming state before gate is released
        status_during = chat_router.get_embedding_warmup_status()
        assert status_during == {"ok": False, "detail": "warming"}

        gate.set()
        if chat_router._warmup_thread is not None:
            chat_router._warmup_thread.join(timeout=2.0)

        status_after = chat_router.get_embedding_warmup_status()
        assert status_after == {"ok": True, "detail": "ready"}


def test_health_ready_db_failure_invalidates_migration_cache():
    client = TestClient(main.app)
    mock_inspect = MagicMock(return_value={"layout": "LAYOUT_CURRENT"})
    with (
        patch("main.inspect_database_layout", mock_inspect),
        patch("main.storage_service.health_check", return_value=(True, "local:storage")),
        patch("main.get_embedding_warmup_status", return_value={"ok": True, "detail": "ready"}),
    ):
        # First verify LAYOUT_CURRENT gets cached
        assert client.get("/health/ready").status_code == 200
        assert main._migrations_verified is True

        # Simulate DB failure -> cache invalidated
        with patch.object(main.engine, "connect", side_effect=RuntimeError("postgresql://u:secretpw@db:5432/app down")):
            resp = client.get("/health/ready")
            assert resp.status_code == 503
            assert "secretpw" not in resp.text
            assert main._migrations_verified is False
            assert resp.json()["checks"]["migrations"]["ok"] is False

        # Recovery re-runs inspect_database_layout
        assert client.get("/health/ready").status_code == 200
        assert mock_inspect.call_count == 2


def test_health_ready_closes_redis_client_and_pool(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://:secret@localhost:6379/0")
    mock_redis_client = MagicMock()
    mock_redis_client.ping.return_value = True

    client = TestClient(main.app)
    with (
        patch("main.inspect_database_layout", return_value={"layout": "LAYOUT_CURRENT"}),
        patch("main.storage_service.health_check", return_value=(True, "local:storage")),
        patch("main.get_embedding_warmup_status", return_value={"ok": True, "detail": "ready"}),
        patch("redis.from_url", return_value=mock_redis_client) as mock_from_url,
    ):
        resp = client.get("/health/ready")
        assert resp.status_code == 200
        assert resp.json()["checks"]["redis"] == {"ok": True, "detail": "ok"}
        mock_from_url.assert_called_once()
        mock_redis_client.ping.assert_called_once()
        mock_redis_client.close.assert_called_once()
        mock_redis_client.connection_pool.disconnect.assert_called_once()


def test_normalize_database_url_for_sqlalchemy_21():
    from database import normalize_database_url

    assert (
        normalize_database_url("postgresql://user:pass@postgres:5432/dataspeak")
        == "postgresql+psycopg2://user:pass@postgres:5432/dataspeak"
    )
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg2://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert normalize_database_url("sqlite:///./app.db") == "sqlite:///./app.db"
