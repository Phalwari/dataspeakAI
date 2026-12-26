"""AI Credentials (BYOK) contract tests.

System keys are the default. An organization can switch to its own keys, and a
member can choose to use personal keys for their own requests. Keys can be
validated, paused and resumed; unhealthy keys are skipped.

Run: python -m pytest tests/test_ai_credentials.py -q  (-k chain|gateway|api|usage|migration)
"""
import asyncio
import os
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

import models
from dependencies import get_current_user
from services import byok_service
from services.crypto_service import encrypt_secret
from services.llm_generation_service import LLMFailure, LLMGateway, _key_cooldowns, _provider_counters
from services.llm_scope import clear_llm_scope, set_llm_scope
from services.tenant_llm_config_service import (
    TenantBYOKProviderConfig,
    TenantLLMRuntimeConfig,
    clear_tenant_llm_config_cache,
    get_tenant_llm_config,
    naive_utc_now,
    resolve_key_chain,
)

BACKEND_DIR = Path(__file__).parent.parent / "backend"
RAW_KEYS = ["gsk_org_key_AAAA1111", "gsk_personal_BBBB2222", "AIza_gemini_CCCC3333"]


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _key_cooldowns.clear()
    _provider_counters.clear()
    clear_tenant_llm_config_cache()
    clear_llm_scope()
    monkeypatch.setenv("ENCRYPTION_KEY", "ai-credentials-test-key-material")
    yield
    _key_cooldowns.clear()
    _provider_counters.clear()
    clear_tenant_llm_config_cache()
    clear_llm_scope()


def _key(id, provider="groq", user_id=None, priority=1, **kw):
    return TenantBYOKProviderConfig(
        id=id, provider=provider, label=f"k{id}", api_key=f"secret-{id}", base_url=None,
        model=None, priority=priority, is_enabled=kw.pop("is_enabled", True), user_id=user_id, **kw,
    )


def _cfg(providers, key_mode="system", fallback=False, personal=()):
    return TenantLLMRuntimeConfig(
        tenant_id=1, strict_privacy_mode=False, byok_fallback_to_system=fallback,
        providers=tuple(providers), key_mode=key_mode, personal_key_users=frozenset(personal),
    )


# ---------------------------------------------------------------------------
# Key chain rules
# ---------------------------------------------------------------------------

def test_chain_default_system_mode_ignores_customer_keys():
    chain = resolve_key_chain(_cfg([_key(1), _key(2, user_id=7)]), user_id=7)
    assert chain.keys == () and chain.system_allowed is True
    assert resolve_key_chain(None).system_allowed is True


def test_chain_org_own_uses_org_keys_and_system_only_with_fallback():
    keys = [_key(1, priority=2), _key(2, priority=1), _key(3, user_id=9)]
    chain = resolve_key_chain(_cfg(keys, key_mode="own"))
    assert [k.id for k, _ in chain.keys] == [2, 1]
    assert {src for _, src in chain.keys} == {"organization"}
    assert chain.system_allowed is False
    assert resolve_key_chain(_cfg(keys, key_mode="own", fallback=True)).system_allowed is True


def test_chain_org_own_without_any_enabled_key_uses_system():
    chain = resolve_key_chain(_cfg([_key(1, is_enabled=False)], key_mode="own"))
    assert chain.keys == () and chain.system_allowed is True


def test_chain_personal_keys_only_for_their_owner():
    keys = [_key(1), _key(5, user_id=7), _key(6, user_id=8)]
    cfg = _cfg(keys, key_mode="own", personal=(7, 8))
    chain = resolve_key_chain(cfg, user_id=7)
    assert [(k.id, s) for k, s in chain.keys] == [(5, "personal"), (1, "organization")]
    # A member who did not opt in never uses anyone's personal key.
    other = resolve_key_chain(_cfg(keys, key_mode="system", personal=(8,)), user_id=7)
    assert other.keys == () and other.system_allowed is True
    # Personal "own" on a system-mode organization falls back to system keys.
    mine = resolve_key_chain(_cfg(keys, key_mode="system", personal=(7,)), user_id=7)
    assert [k.id for k, _ in mine.keys] == [5] and mine.system_allowed is True


def test_chain_skips_paused_invalid_and_cooling_keys_and_prefers_default():
    now = naive_utc_now()
    keys = [
        _key(1, is_enabled=False),
        _key(2, status="invalid"),
        _key(3, cooldown_until=now + timedelta(seconds=30)),
        _key(4, cooldown_until=now - timedelta(seconds=30), priority=5),
        _key(5, priority=9, is_default=True),
    ]
    chain = resolve_key_chain(_cfg(keys, key_mode="own"), now=now)
    assert [k.id for k, _ in chain.keys] == [5, 4]


# ---------------------------------------------------------------------------
# Gateway routing
# ---------------------------------------------------------------------------

def _ok(text_out):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"choices": [{"message": {"content": text_out}}]}
    return resp


def test_gateway_system_mode_uses_system_keys_not_saved_keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "sys_groq_key")
    cfg = _cfg([_key(1, provider="groq")], key_mode="system")

    async def _run():
        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "services.byok_service.record_usage"
        ), patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_ok("system answer")) as post:
            out = await LLMGateway().generate(prompt="Hi", provider="groq", tenant_id=1)
        assert out == "system answer"
        assert all("secret-1" not in str(c.kwargs.get("headers")) for c in post.call_args_list)

    asyncio.run(_run())


def test_gateway_request_scope_routes_member_personal_key(monkeypatch):
    """No tenant_id argument: the request scope supplies the organization and member."""
    monkeypatch.setenv("GROQ_API_KEY", "sys_groq_key")
    cfg = _cfg([_key(1), _key(5, user_id=7)], key_mode="own", personal=(7,))

    async def _run():
        set_llm_scope(1, 7)
        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "services.byok_service.record_usage"
        ) as rec, patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_ok("personal answer")) as post:
            out = await LLMGateway().generate(prompt="Hi", provider="groq")
        assert out == "personal answer"
        assert post.call_args_list[0].kwargs["headers"]["Authorization"] == "Bearer secret-5"
        assert rec.call_args.kwargs["key_source"] == "personal"
        assert rec.call_args.kwargs["credential_id"] == 5

    asyncio.run(_run())


def test_gateway_sync_bridge_keeps_request_scope(monkeypatch):
    """generate_sync hops threads; the member's choice must survive the hop."""
    cfg = _cfg([_key(5, user_id=7)], key_mode="system", personal=(7,))
    seen = {}

    async def fake_generate_openai_compat(self, provider, prompt, model, temperature, key, *args, **kwargs):
        seen["key"] = key
        return "ok", None

    def _sync_with_loop():
        set_llm_scope(1, 7)

        async def inner():
            # A running loop forces generate_sync onto its helper-thread path.
            return LLMGateway().generate_sync(prompt="Hi", provider="groq")

        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "services.byok_service.record_usage"
        ), patch.object(LLMGateway, "_generate_openai_compat", fake_generate_openai_compat):
            return asyncio.run(inner())

    assert _sync_with_loop() == "ok"
    assert seen["key"] == "secret-5"


def test_gateway_org_own_without_fallback_fails_closed(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "sys_groq_key")
    cfg = _cfg([_key(1)], key_mode="own", fallback=False)
    resp_429 = MagicMock(status_code=429)
    resp_429.json.return_value = {}

    async def _run():
        with patch("services.tenant_llm_config_service.get_tenant_llm_config", return_value=cfg), patch(
            "services.byok_service.record_usage"
        ) as rec, patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=resp_429) as post, patch(
            "services.llm_generation_service.generate_with_ollama", side_effect=RuntimeError("no")
        ):
            with pytest.raises(LLMFailure):
                await LLMGateway().generate(prompt="Hi", provider="groq", tenant_id=1)
        assert all(c.kwargs["headers"]["Authorization"] == "Bearer secret-1" for c in post.call_args_list)
        assert rec.call_args.kwargs["http_status"] == 429
        assert rec.call_args.kwargs["status"] == "failed"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@pytest.fixture
def world(isolated_db, isolated_db_engine, monkeypatch):
    t1 = models.Tenant(name="Acme")
    t2 = models.Tenant(name="Other")
    isolated_db.add_all([t1, t2])
    isolated_db.flush()
    admin = models.User(email="admin@acme.test", hashed_password="x", role="Admin", tenant_id=t1.id, is_active=True, is_verified=True)
    member = models.User(email="dev@acme.test", hashed_password="x", role="Developer", tenant_id=t1.id, is_active=True, is_verified=True)
    member2 = models.User(email="dev2@acme.test", hashed_password="x", role="Developer", tenant_id=t1.id, is_active=True, is_verified=True)
    outsider = models.User(email="admin@other.test", hashed_password="x", role="Admin", tenant_id=t2.id, is_active=True, is_verified=True)
    isolated_db.add_all([admin, member, member2, outsider])
    isolated_db.commit()

    # Services that open their own sessions (runtime config, usage log) use the test engine.
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=isolated_db_engine)
    monkeypatch.setattr("services.tenant_llm_config_service.SessionLocal", TestSession)
    monkeypatch.setattr("services.byok_service.SessionLocal", TestSession)

    def fake_get(url, headers=None, timeout=None):
        token = (headers or {}).get("Authorization", "").removeprefix("Bearer ") or (headers or {}).get("x-goog-api-key", "")
        request = httpx.Request("GET", url)
        if "revoked" in token:
            return httpx.Response(401, request=request, json={"error": "invalid"})
        return httpx.Response(200, request=request, json={"data": [{"id": "m1"}], "models": [{"name": "models/g1"}]})

    monkeypatch.setattr("services.byok_service.httpx.get", fake_get)
    return {"t1": t1, "t2": t2, "admin": admin, "member": member, "member2": member2, "outsider": outsider}


@pytest.fixture
def act_as(isolated_app):
    from main import app

    def _as(user):
        app.dependency_overrides[get_current_user] = lambda: user
        return isolated_app

    yield _as
    app.dependency_overrides.pop(get_current_user, None)


def _add(client, key, scope="me", provider="groq", **extra):
    return client.post("/api/ai-credentials/keys", json={"scope": scope, "provider": provider, "api_key": key, "label": "Main", **extra})


def test_api_default_config_is_system(world, act_as):
    body = act_as(world["member"]).get("/api/ai-credentials/config").json()
    assert body["org_mode"] == "system"
    assert body["my_mode"] == "inherit"
    assert body["can_manage_org"] is False
    assert body["providers"] == ["azure", "gemini", "groq", "openrouter", "aws_bedrock", "vllm"]


def test_api_only_gemini_groq_openrouter_can_be_added(world, act_as):
    client = act_as(world["member"])
    for provider in ("openai", "mistral", "sambanova", "cloudflare", "custom"):
        r = _add(client, RAW_KEYS[0], provider=provider, base_url="https://llm.example.com/v1")
        assert r.status_code in (400, 422), (provider, r.text)
        validate = client.post("/api/ai-credentials/keys/validate", json={"provider": provider, "api_key": RAW_KEYS[0]})
        assert validate.status_code in (400, 422), (provider, validate.text)
    assert client.get("/api/ai-credentials/keys", params={"scope": "me"}).json()["credentials"] == []


def test_api_member_manages_personal_keys_but_not_org_keys(world, act_as):
    client = act_as(world["member"])
    assert _add(client, RAW_KEYS[0], scope="org").status_code == 403
    assert client.put("/api/ai-credentials/mode", json={"scope": "org", "mode": "own"}).status_code == 403
    assert client.get("/api/ai-credentials/keys", params={"scope": "org"}).status_code == 403
    assert client.get("/api/ai-credentials/usage", params={"scope": "org"}).status_code == 403

    r = _add(client, RAW_KEYS[1])
    assert r.status_code == 201, r.text
    cred = r.json()["credential"]
    assert cred["scope"] == "personal" and cred["is_default"] is True and cred["masked_key"].endswith("2222")
    assert client.put("/api/ai-credentials/mode", json={"scope": "me", "mode": "own"}).json()["my_mode"] == "own"


def test_api_admin_switches_org_to_own_keys_and_runtime_follows(world, act_as):
    client = act_as(world["admin"])
    assert _add(client, RAW_KEYS[0], scope="org").status_code == 201
    r = client.put("/api/ai-credentials/mode", json={"scope": "org", "mode": "own", "byok_fallback_to_system": True})
    assert r.status_code == 200 and r.json()["org_mode"] == "own"

    member_client = act_as(world["member"])
    _add(member_client, RAW_KEYS[1])
    member_client.put("/api/ai-credentials/mode", json={"scope": "me", "mode": "own"})

    cfg = get_tenant_llm_config(world["t1"].id)
    assert cfg.key_mode == "own" and cfg.byok_fallback_to_system is True
    assert cfg.personal_key_users == frozenset({world["member"].id})
    chain = resolve_key_chain(cfg, world["member"].id)
    assert [s for _, s in chain.keys] == ["personal", "organization"]
    assert [s for _, s in resolve_key_chain(cfg, world["member2"].id).keys] == ["organization"]


def test_api_rejects_duplicate_invalid_and_over_limit_keys(world, act_as, monkeypatch):
    client = act_as(world["member"])
    assert _add(client, RAW_KEYS[1]).status_code == 201
    dup = _add(client, RAW_KEYS[1])
    assert dup.status_code == 422 and "already saved" in dup.json()["detail"]
    bad = _add(client, "gsk_revoked_key_9999")
    assert bad.status_code == 400 and "rejected" in bad.json()["detail"]
    monkeypatch.setattr(byok_service, "MAX_KEYS_PER_PROVIDER", 2)
    assert _add(client, "gsk_second_key_4444").status_code == 201
    over = _add(client, "gsk_third_key_5555")
    assert over.status_code == 422 and "maximum" in over.json()["detail"]
    assert client.post("/api/ai-credentials/keys/validate", json={"provider": "groq", "api_key": "gsk_revoked_key_9999"}).status_code == 400
    assert client.post("/api/ai-credentials/keys/validate", json={"provider": "groq", "api_key": "gsk_fine_key_6666"}).json()["valid"] is True


def test_api_other_member_and_cross_tenant_keys_are_404(world, act_as):
    mine = _add(act_as(world["member"]), RAW_KEYS[1]).json()["credential"]["id"]
    org = _add(act_as(world["admin"]), RAW_KEYS[0], scope="org").json()["credential"]["id"]

    other_member = act_as(world["member2"])
    assert other_member.patch(f"/api/ai-credentials/keys/{mine}", json={"status": "paused"}).status_code == 404
    assert other_member.delete(f"/api/ai-credentials/keys/{mine}").status_code == 404
    assert other_member.delete(f"/api/ai-credentials/keys/{org}").status_code == 403
    # Even an admin cannot manage a member's personal key.
    assert act_as(world["admin"]).delete(f"/api/ai-credentials/keys/{mine}").status_code == 404
    outsider = act_as(world["outsider"])
    for cid in (mine, org):
        assert outsider.post(f"/api/ai-credentials/keys/{cid}/validate").status_code == 404
    # Legacy organization endpoint never lists personal keys.
    legacy = act_as(world["admin"]).get("/api/tenant/llm-config").json()
    assert [p["id"] for p in legacy["providers"]] == [org]


def test_api_pause_resume_and_revalidate(world, act_as, isolated_db):
    client = act_as(world["member"])
    cid = _add(client, RAW_KEYS[1]).json()["credential"]["id"]
    assert client.patch(f"/api/ai-credentials/keys/{cid}", json={"status": "paused"}).json()["credential"]["status"] == "paused"
    assert client.patch(f"/api/ai-credentials/keys/{cid}", json={"status": "active"}).json()["credential"]["status"] == "active"

    # The provider later revokes the key: re-validation marks it invalid.
    row = isolated_db.get(models.TenantLLMProvider, cid)
    row.api_key_encrypted = encrypt_secret("gsk_revoked_now_7777")
    isolated_db.commit()
    assert client.post(f"/api/ai-credentials/keys/{cid}/validate").status_code == 400
    listed = client.get("/api/ai-credentials/keys").json()["credentials"]
    assert listed[0]["status"] == "invalid"


def test_api_privacy_responses_never_contain_raw_keys(world, act_as):
    admin = act_as(world["admin"])
    _add(admin, RAW_KEYS[0], scope="org")
    _add(admin, RAW_KEYS[2], scope="me", provider="gemini")
    bodies = [
        admin.get("/api/ai-credentials/keys", params={"scope": "org"}).text,
        admin.get("/api/ai-credentials/keys").text,
        admin.get("/api/ai-credentials/config").text,
        admin.get("/api/ai-credentials/usage", params={"scope": "org"}).text,
        admin.get("/api/tenant/llm-config").text,
    ]
    for body in bodies:
        for raw in RAW_KEYS:
            assert raw not in body


# ---------------------------------------------------------------------------
# Usage log & key health
# ---------------------------------------------------------------------------

def test_usage_records_health_and_report_without_secrets(world, act_as, isolated_db):
    client = act_as(world["admin"])
    cid = _add(client, RAW_KEYS[0], scope="org").json()["credential"]["id"]
    tid = world["t1"].id

    byok_service.record_usage(tenant_id=tid, user_id=None, key_source="organization", provider="groq",
                              status="failed", credential_id=cid, http_status=429, error_code="Quota")
    isolated_db.expire_all()
    assert client.get("/api/ai-credentials/keys", params={"scope": "org"}).json()["credentials"][0]["status"] == "cooling_down"

    byok_service.record_usage(tenant_id=tid, user_id=None, key_source="organization", provider="groq",
                              status="success", credential_id=cid, input_tokens=10, output_tokens=5)
    byok_service.record_usage(tenant_id=tid, user_id=world["admin"].id, key_source="system", provider="gemini",
                              status="success", input_tokens=3, output_tokens=2)
    isolated_db.expire_all()
    assert client.get("/api/ai-credentials/keys", params={"scope": "org"}).json()["credentials"][0]["status"] == "active"

    byok_service.record_usage(tenant_id=tid, user_id=None, key_source="organization", provider="groq",
                              status="failed", credential_id=cid, http_status=401)
    isolated_db.expire_all()
    assert client.get("/api/ai-credentials/keys", params={"scope": "org"}).json()["credentials"][0]["status"] == "invalid"

    report = client.get("/api/ai-credentials/usage", params={"scope": "org"}).json()
    assert report["totals"]["requests"] == 4
    assert report["by_source"]["organization"] == 3 and report["by_source"]["system"] == 1
    mine = client.get("/api/ai-credentials/usage").json()
    assert mine["totals"]["requests"] == 1  # only the admin's own system request
    for raw in RAW_KEYS:
        assert raw not in str(report)
    cols = {c["name"] for c in inspect(isolated_db.get_bind()).get_columns("llm_request_usage")}
    assert not cols & {"prompt", "answer", "api_key", "api_key_encrypted", "secret", "content"}


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

def _alembic(*args, db_url):
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["ENVIRONMENT"] = "test"
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(BACKEND_DIR / "alembic.ini"), *args],
        cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True,
    )


def test_migration_025_backfills_existing_byok_tenants_and_roundtrips(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'ai_creds.db').as_posix()}"
    assert _alembic("upgrade", "024_platform_governance_and_knowledge_gaps", db_url=db_url).returncode == 0
    engine = create_engine(db_url)
    with engine.begin() as conn:
        # The baseline revision builds tables from current models; drop the 025 column to
        # reproduce a real pre-025 database that already holds BYOK keys.
        conn.execute(text("ALTER TABLE tenant_settings DROP COLUMN llm_key_mode"))
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (1, 'WithKeys'), (2, 'NoKeys'), (3, 'NoSettings')"))
        conn.execute(text(
            "INSERT INTO tenant_settings (tenant_id, strict_privacy_mode, byok_fallback_to_system) "
            "VALUES (1, 0, 0), (2, 0, 0)"
        ))
        conn.execute(text(
            "INSERT INTO tenant_llm_providers (tenant_id, provider, api_key_encrypted, priority, is_enabled) "
            "VALUES (1, 'groq', 'x', 1, 1), (3, 'groq', 'y', 1, 1)"
        ))
    engine.dispose()

    up = _alembic("upgrade", "head", db_url=db_url)
    assert up.returncode == 0, up.stderr
    engine = create_engine(db_url)
    with engine.connect() as conn:
        modes = dict(conn.execute(text("SELECT tenant_id, llm_key_mode FROM tenant_settings")).all())
    assert modes == {1: "own", 2: "system", 3: "own"}
    insp = inspect(engine)
    assert insp.has_table("llm_request_usage")
    assert {"user_id", "status", "cooldown_until", "suffix"} <= {c["name"] for c in insp.get_columns("tenant_llm_providers")}
    assert "llm_key_mode" in {c["name"] for c in insp.get_columns("users")}
    engine.dispose()

    down = _alembic("downgrade", "024_platform_governance_and_knowledge_gaps", db_url=db_url)
    assert down.returncode == 0, down.stderr
    engine = create_engine(db_url)
    insp = inspect(engine)
    assert not insp.has_table("llm_request_usage")
    assert "user_id" not in {c["name"] for c in insp.get_columns("tenant_llm_providers")}
    engine.dispose()
    assert _alembic("upgrade", "head", db_url=db_url).returncode == 0


# ── Own Gemini keys pick a fast model and move on when one is slow/unavailable ──

def _gemini_ok(text_out="hi"):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": text_out}]}}]}
    return resp


def _byok_gemini_chain():
    from services.tenant_llm_config_service import LLMKeyChain, TenantBYOKProviderConfig
    key = TenantBYOKProviderConfig(
        id=41, provider="gemini", label="mine", api_key="AIza-own-gemini-key-0001", base_url=None,
        model=None, priority=1, is_enabled=True, user_id=7, is_default=True,
    )
    return LLMKeyChain(keys=((key, "personal"),), system_allowed=False)


def _model_of(url: str) -> str:
    return url.split("/models/")[1].split(":")[0]


def test_gateway_byok_gemini_model_order_is_fast_first():
    from services.llm_generation_service import GEMINI_FAST_MODELS, _byok_gemini_models
    order = _byok_gemini_models(None)
    assert order[: len(GEMINI_FAST_MODELS)] == GEMINI_FAST_MODELS
    assert len(order) == len(set(order))
    assert _byok_gemini_models("gemini-custom-x")[0] == "gemini-custom-x"


def test_gateway_byok_gemini_moves_to_next_model_on_timeout_and_429():
    _key_cooldowns.clear()
    calls = []

    async def fake_post(self, url, json=None, timeout=None, **kw):
        calls.append(_model_of(url))
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow model")
        if len(calls) == 2:
            resp = MagicMock()
            resp.status_code = 429
            return resp
        return _gemini_ok("third model answered")

    async def _run():
        with patch("services.llm_generation_service._resolve_ai_credentials", AsyncMock(return_value=(1, 7, None, _byok_gemini_chain()))), \
             patch("services.llm_generation_service._record_ai_usage", AsyncMock()), \
             patch("httpx.AsyncClient.post", fake_post):
            return await LLMGateway().generate(prompt="hello", purpose="chat")

    from services.llm_generation_service import _byok_gemini_models
    assert asyncio.run(_run()) == "third model answered"
    assert calls == _byok_gemini_models(None)[:3]
    # A slow model is not the key's fault: the key is not put on cooldown.
    assert "AIza-own-gemini-key-0001" not in _key_cooldowns


def test_gateway_system_gemini_still_stops_on_timeout(monkeypatch):
    """The system key pool keeps its fail-fast timeout behaviour (stream budget)."""
    _key_cooldowns.clear()
    monkeypatch.setenv("GEMINI_API_KEY", "gem_sys_only")
    calls = []

    async def fake_post(self, url, json=None, timeout=None, **kw):
        calls.append(_model_of(url))
        raise httpx.ReadTimeout("slow")

    async def _run():
        gw = LLMGateway()
        return await gw._generate_gemini("hi", None, 0.2, None, None, None, "chat", None, 0.0, 1)

    with patch("httpx.AsyncClient.post", fake_post):
        text_out, err = asyncio.run(_run())
    assert text_out is None and err.category == "Timeout"
    assert len(calls) == 1
    _key_cooldowns.clear()


def test_gateway_byok_gemini_stream_moves_to_next_model_before_first_token():
    _key_cooldowns.clear()
    calls = []
    ok = MagicMock()
    ok.status_code = 200

    async def _lines():
        yield 'data: {"candidates": [{"content": {"parts": [{"text": "fast "}]}}]}'
        yield 'data: {"candidates": [{"content": {"parts": [{"text": "answer"}]}}]}'
    ok.aiter_lines = _lines

    def fake_stream(self, method, url, json=None, timeout=None, **kw):
        calls.append(_model_of(url))
        ctx = MagicMock()
        if len(calls) == 1:
            ctx.__aenter__ = AsyncMock(side_effect=httpx.ReadTimeout("slow model"))
        else:
            ctx.__aenter__ = AsyncMock(return_value=ok)
        ctx.__aexit__ = AsyncMock(return_value=None)
        return ctx

    async def _run():
        out = []
        with patch("services.llm_generation_service._resolve_ai_credentials", AsyncMock(return_value=(1, 7, None, _byok_gemini_chain()))), \
             patch("services.llm_generation_service._record_stream_usage", AsyncMock()), \
             patch("httpx.AsyncClient.stream", fake_stream):
            async for token in LLMGateway().generate_stream(prompt="hello", purpose="chat"):
                out.append(token)
        return out

    from services.llm_generation_service import _byok_gemini_models
    assert asyncio.run(_run()) == ["fast ", "answer"]
    assert calls == _byok_gemini_models(None)[:2]
    _key_cooldowns.clear()


def test_api_gemini_invalid_key_400_reads_as_rejected():
    """Gemini answers a bad key with 400 + API_KEY_INVALID; users should see "rejected", not a raw status."""
    from routers.ai_credentials import _provider_error
    req = httpx.Request("GET", "https://generativelanguage.googleapis.com/v1beta/models")
    invalid = httpx.Response(400, request=req, json={"error": {"status": "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}})
    err = _provider_error(httpx.HTTPStatusError("bad", request=req, response=invalid))
    assert err.status_code == 400 and err.detail == "The provider rejected this API key."
    other = httpx.Response(400, request=req, json={"error": {"message": "bad request"}})
    assert "HTTP 400" in _provider_error(httpx.HTTPStatusError("bad", request=req, response=other)).detail
