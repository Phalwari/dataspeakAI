import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402
from dependencies import get_current_user, require_tenant_admin  # noqa: E402
from services.crypto_service import decrypt_secret, encrypt_secret  # noqa: E402
from services.llm_generation_service import LLMFailure, LLMGateway, _key_cooldowns, _provider_counters  # noqa: E402
from services.llm_metrics import llm_metrics  # noqa: E402
from services.tenant_llm_config_service import (  # noqa: E402
    TenantBYOKProviderConfig,
    TenantLLMRuntimeConfig,
    clear_tenant_llm_config_cache,
)


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _key_cooldowns.clear()
    _provider_counters.clear()
    llm_metrics.reset()
    clear_tenant_llm_config_cache()
    monkeypatch.setenv("SECRET_KEY", "test_jwt_secret_key_32_chars_minimum")
    monkeypatch.setenv("ENVIRONMENT", "development")
    for var in ("DATA_ENCRYPTION_KEY", "ENCRYPTION_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    yield
    _key_cooldowns.clear()
    _provider_counters.clear()
    clear_tenant_llm_config_cache()


def test_encryption_key_decoupled_from_secret_key_with_legacy_fallback(monkeypatch):
    # Legacy ciphertext encrypted with SECRET_KEY
    legacy_ct = encrypt_secret("sk-legacy-secret")
    assert legacy_ct.startswith("v1:")

    # Introduce dedicated ENCRYPTION_KEY (separate from SECRET_KEY)
    monkeypatch.setenv("ENCRYPTION_KEY", "dedicated-fernet-key-material-2026")
    new_ct = encrypt_secret("sk-new-secret")
    assert new_ct != legacy_ct

    # MultiFernet decrypts BOTH new and legacy ciphertexts seamlessly
    assert decrypt_secret(new_ct) == "sk-new-secret"
    assert decrypt_secret(legacy_ct) == "sk-legacy-secret"


def test_tenant_byok_crud_ssrf_and_rbac(tmp_path, monkeypatch):
    monkeypatch.setenv("ENCRYPTION_KEY", "tenant-byok-test-key-material")
    db_path = tmp_path / "byok_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    tenant = models.Tenant(name="Acme Corp")
    db.add(tenant)
    db.flush()
    admin_user = models.User(
        email="admin@acme.com",
        hashed_password="x",
        role="Admin",
        tenant_id=tenant.id,
        is_active=True,
        is_verified=True,
    )
    viewer_user = models.User(
        email="viewer@acme.com",
        hashed_password="x",
        role="Viewer",
        tenant_id=tenant.id,
        is_active=True,
        is_verified=True,
    )
    db.add_all([admin_user, viewer_user])
    db.commit()
    db.refresh(admin_user)
    db.refresh(viewer_user)

    def _override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    active_user = {"user": admin_user}
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: active_user["user"]
    app.dependency_overrides[require_tenant_admin] = lambda: (
        active_user["user"]
        if active_user["user"].role == "Admin"
        else (_ for _ in ()).throw(__import__("fastapi").HTTPException(status_code=403, detail="Forbidden"))
    )

    try:
        client = TestClient(app)

        # 1. Non-admin cannot mutate
        active_user["user"] = viewer_user
        r_forbid = client.put("/api/tenant/llm-config", json={"strict_privacy_mode": True})
        assert r_forbid.status_code == 403

        # 2. Admin updates policy
        active_user["user"] = admin_user
        r_pol = client.put(
            "/api/tenant/llm-config",
            json={"strict_privacy_mode": True, "byok_fallback_to_system": False},
        )
        assert r_pol.status_code == 200
        assert r_pol.json()["strict_privacy_mode"] is True
        assert r_pol.json()["byok_fallback_to_system"] is False

        # 3. SSRF custom base_url blocked
        r_ssrf = client.post(
            "/api/tenant/llm-config/providers",
            json={
                "provider": "custom",
                "api_key": "sk-test",
                "base_url": "https://169.254.169.254/latest/meta-data/",
                "priority": 1,
            },
        )
        assert r_ssrf.status_code == 400

        # 4. Add OpenAI BYOK provider -> masked in response, encrypted in DB
        r_add = client.post(
            "/api/tenant/llm-config/providers",
            json={
                "provider": "openai",
                "label": "Prod OpenAI",
                "api_key": "sk-live-secret-9876",
                "model": "gpt-4o-mini",
                "priority": 1,
            },
        )
        assert r_add.status_code == 201
        body = r_add.json()
        assert body["api_key_masked"] == "...9876"
        assert "sk-live-secret-9876" not in str(body)

        row = db.query(models.TenantLLMProvider).filter_by(id=body["id"]).first()
        assert row.api_key_encrypted.startswith("v1:")
        assert decrypt_secret(row.api_key_encrypted) == "sk-live-secret-9876"

        # 5. Delete provider
        r_del = client.delete(f"/api/tenant/llm-config/providers/{body['id']}")
        assert r_del.status_code == 200
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_gateway_multi_provider_byok_priority_and_no_system_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "sys_gem_key")
    monkeypatch.setenv("GROQ_API_KEY", "sys_groq_key")

    cfg = TenantLLMRuntimeConfig(
        tenant_id=42,
        strict_privacy_mode=True,
        byok_fallback_to_system=False,
        key_mode="own",  # AI Credentials: the organization chose its own keys
        providers=(
            TenantBYOKProviderConfig(
                id=1, provider="openai", label="P1", api_key="sk-byok-1",
                base_url=None, model="gpt-4o-mini", priority=1, is_enabled=True,
            ),
            TenantBYOKProviderConfig(
                id=2, provider="groq", label="P2", api_key="gsk-byok-2",
                base_url=None, model="llama-3.3-70b-versatile", priority=2, is_enabled=True,
            ),
        ),
    )

    resp_429 = MagicMock()
    resp_429.status_code = 429
    resp_429.json.return_value = {}

    resp_ok = MagicMock()
    resp_ok.status_code = 200
    resp_ok.json.return_value = {"choices": [{"message": {"content": "BYOK #2 answered"}}]}

    async def _run():
        gateway = LLMGateway()
        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "httpx.AsyncClient.post", new_callable=AsyncMock
        ) as mock_post:
            mock_post.side_effect = [resp_429, resp_ok]
            out = await gateway.generate(prompt="Hi", tenant_id=42, purpose="nl_to_sql")

        assert out == "BYOK #2 answered"
        assert mock_post.call_count == 2
        assert mock_post.call_args_list[0].args[0] == "https://api.openai.com/v1/chat/completions"
        assert mock_post.call_args_list[1].args[0] == "https://api.groq.com/openai/v1/chat/completions"
        assert mock_post.call_args_list[1].kwargs["headers"]["Authorization"] == "Bearer gsk-byok-2"
        assert llm_metrics.get_summary()["requests_by_provider"]["byok:groq"] == 1

        # Verify fail-closed when both BYOK providers fail and byok_fallback_to_system=False
        _key_cooldowns.clear()
        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "httpx.AsyncClient.post", new_callable=AsyncMock, return_value=resp_429
        ) as mock_post_fail, patch(
            "services.llm_generation_service.generate_with_ollama",
            side_effect=RuntimeError("should not be called"),
        ):
            with pytest.raises(LLMFailure):
                await gateway.generate(prompt="Hi", tenant_id=42)
            # Only the 2 BYOK keys were tried, never sys_gem_key or sys_groq_key
            assert mock_post_fail.call_count == 2

    asyncio.run(_run())
