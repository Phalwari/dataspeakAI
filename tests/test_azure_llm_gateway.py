import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import services.llm_generation_service as llm_svc  # noqa: E402
from services.llm_generation_service import LLMFailure, LLMGateway  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_gateway_state(monkeypatch):
    llm_svc._key_cooldowns.clear()
    llm_svc._provider_counters.clear()
    for var in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_API_KEYS",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_OPENAI_FAST_DEPLOYMENT",
        "AZURE_OPENAI_VISION_DEPLOYMENT",
        "AZURE_OPENAI_API_VERSION",
        "LLM_PROVIDER_ORDER",
        "LLM_FAST_PROVIDER_ORDER",
        "VISION_PROVIDER_ORDER",
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GEMINI_SHARED_PROJECT_KEYS",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "OLLAMA_ENABLED",
        "LLM_GENERATE_DEADLINE_SECONDS",
    ):
        monkeypatch.delenv(var, raising=False)
    yield
    llm_svc._key_cooldowns.clear()
    llm_svc._provider_counters.clear()


def test_build_azure_chat_url_classic_and_foundry_variants():
    from services.llm_generation_service import _build_azure_chat_url

    url1, send_model1 = _build_azure_chat_url(
        "https://my-res.openai.azure.com/", "gpt-4o-mini", "2024-10-21"
    )
    assert (
        url1
        == "https://my-res.openai.azure.com/openai/deployments/gpt-4o-mini/chat/completions?api-version=2024-10-21"
    )
    assert send_model1 is False

    url2, send_model2 = _build_azure_chat_url(
        "https://my-res.cognitiveservices.azure.com", "gpt-4o", "2024-10-21"
    )
    assert (
        url2
        == "https://my-res.cognitiveservices.azure.com/openai/deployments/gpt-4o/chat/completions?api-version=2024-10-21"
    )
    assert send_model2 is False

    url3, send_model3 = _build_azure_chat_url(
        "https://my-foundry.services.ai.azure.com/models/", "gpt-4.1-mini", "2024-05-01-preview"
    )
    assert (
        url3
        == "https://my-foundry.services.ai.azure.com/models/chat/completions?api-version=2024-05-01-preview"
    )
    assert send_model3 is True

    full_url = "https://my-res.openai.azure.com/openai/deployments/custom/chat/completions?api-version=2024-10-21"
    url4, send_model4 = _build_azure_chat_url(full_url, "ignored", "2024-10-21")
    assert url4 == full_url
    assert send_model4 is False


def test_azure_tier1_generation_and_429_failover_to_groq(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://ds-foundry.services.ai.azure.com/models")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "az-key-1")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1")
    monkeypatch.setenv("AZURE_OPENAI_FAST_DEPLOYMENT", "gpt-4.1-mini")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_1")

    gw = LLMGateway(request_timeout=5.0)
    calls = []

    async def fake_post(self, url, json=None, headers=None, timeout=None):
        calls.append((url, json, headers))
        if "azure.com" in url:
            if len(calls) == 1:
                return httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": "Azure OK"}}],
                        "usage": {"prompt_tokens": 17, "completion_tokens": 9},
                    },
                    request=httpx.Request("POST", url),
                )
            return httpx.Response(429, json={"error": "rate_limit"}, request=httpx.Request("POST", url))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Groq failover OK"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 5},
            },
            request=httpx.Request("POST", url),
        )

    recorded_usage = []
    monkeypatch.setattr(
        "services.llm_metrics.llm_metrics.record_request",
        lambda **kw: recorded_usage.append(kw),
    )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out1 = asyncio.run(gw.generate("Hello", purpose="widget_chat"))
        assert out1 == "Azure OK"
        assert calls[0][2]["api-key"] == "az-key-1"
        assert calls[0][1]["model"] == "gpt-4.1-mini"
        assert recorded_usage[-1]["provider"] == "azure"
        assert recorded_usage[-1]["prompt_tokens"] == 17
        assert recorded_usage[-1]["completion_tokens"] == 9

        # Second call hits 429 on Azure -> instant cooldown -> fails over to Groq
        out2 = asyncio.run(gw.generate("Hello again", purpose="nl_to_sql"))
        assert out2 == "Groq failover OK"
        assert "groq.com" in calls[-1][0]


def test_azure_skipped_zero_overhead_when_unconfigured(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_only")
    gw = LLMGateway(request_timeout=5.0)
    called_urls = []

    async def fake_post(self, url, json=None, headers=None, timeout=None):
        called_urls.append(url)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Groq direct"}}]},
            request=httpx.Request("POST", url),
        )

    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        out = asyncio.run(gw.generate("Ping"))
        assert out == "Groq direct"
        assert len(called_urls) == 1
        assert "groq.com" in called_urls[0]


def test_azure_multimodal_vision_payload(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://ds-res.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "az-vis-1")
    monkeypatch.setenv("AZURE_OPENAI_VISION_DEPLOYMENT", "gpt-4o")
    monkeypatch.setenv("VISION_PROVIDER_ORDER", "azure,groq")

    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Chart shows +18% revenue"}}]},
            request=httpx.Request("POST", url),
        )

    with patch("httpx.post", side_effect=fake_post):
        res = llm_svc.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="])
        assert res == "Chart shows +18% revenue"
        assert "/openai/deployments/gpt-4o/chat/completions" in captured["url"]
        assert captured["headers"]["api-key"] == "az-vis-1"
        parts = captured["json"]["messages"][0]["content"]
        assert parts[1]["type"] == "image_url"
        assert parts[1]["image_url"]["url"] == "data:image/png;base64,ZmFrZQ=="


def test_gateway_cleanup_gemini_dead_ids_shared_keys_groq_order_ollama_gate_and_deadline(monkeypatch):
    assert "gemini-3.5-flash" not in llm_svc.GEMINI_MODELS
    assert "gemini-3.6-flash" not in llm_svc.GEMINI_MODELS
    assert "gemini-3.5-flash" not in llm_svc.GEMINI_FAST_MODELS
    assert llm_svc.GROQ_MODELS[0] == "llama-3.3-70b-versatile"
    assert llm_svc.DEFAULT_PROVIDER_ORDER[0] == "azure"
    assert llm_svc.DEFAULT_FAST_PROVIDER_ORDER[0] == "azure"

    # Shared-project Gemini keys (enabled in prod compose/.env.example) -> 429 on key1 cools down key2 immediately
    monkeypatch.setenv("GEMINI_SHARED_PROJECT_KEYS", "true")
    monkeypatch.setenv("GEMINI_API_KEYS", "gem-key-1,gem-key-2")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemini")
    gemini_calls = []

    async def fake_gemini_429(self, url, json=None, headers=None, timeout=None):
        gemini_calls.append(url)
        return httpx.Response(429, json={"error": "quota"}, request=httpx.Request("POST", url))

    gw = LLMGateway(request_timeout=2.0)
    with patch.object(httpx.AsyncClient, "post", new=fake_gemini_429):
        with pytest.raises(LLMFailure):
            asyncio.run(gw.generate("test"))
    # Only key1 should be tried (across valid GEMINI_MODELS), never key2
    assert all("gem-key-2" not in u for u in gemini_calls)

    # OLLAMA_ENABLED=false by default -> never probes localhost:11434
    with patch("httpx.post") as mock_ollama_post:
        with pytest.raises(LLMFailure):
            llm_svc.generate_with_ollama("hello")
        mock_ollama_post.assert_not_called()

    # generate() enforces default 15s deadline when caller passes deadline=None
    observed_deadlines = []

    async def capture_deadline(self, provider_name, prompt, model, temperature, api_key, user, tenant_id, purpose, deadline, *args, **kwargs):
        observed_deadlines.append(deadline)
        return "ok", None

    monkeypatch.setenv("GROQ_API_KEY", "gsk_1")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "groq")
    with patch.object(LLMGateway, "_generate_openai_compat", new=capture_deadline):
        out = asyncio.run(gw.generate("deadline test"))
        assert out == "ok"
        assert observed_deadlines[0] is not None


def test_azure_byok_create_validate_and_ssrf_host_allowlist(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database import Base
    import models
    from services.byok_service import SUPPORTED_PROVIDERS, CredentialError, create_credential
    from services.tenant_llm_config_service import validate_byok_base_url

    assert "azure" in SUPPORTED_PROVIDERS

    # Host allowlist: Azure hosts pass, internal SSRF hosts fail
    assert (
        validate_byok_base_url("https://my-foundry.services.ai.azure.com/models")
        == "https://my-foundry.services.ai.azure.com/models"
    )
    assert (
        validate_byok_base_url("https://my-res.openai.azure.com")
        == "https://my-res.openai.azure.com"
    )
    with pytest.raises(ValueError):
        validate_byok_base_url("https://169.254.169.254/latest/meta-data")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        tenant = models.Tenant(name="Azure BYOK Corp")
        db.add(tenant)
        db.commit()
        db.refresh(tenant)

        # Missing base_url or model fails closed for azure
        with pytest.raises(CredentialError):
            create_credential(
                db,
                tenant_id=tenant.id,
                user_id=None,
                provider="azure",
                label="Az",
                secret="az-byok-secret-1234",
                base_url=None,
                model="gpt-4o-mini",
                validate=False,
            )
        with pytest.raises(CredentialError):
            create_credential(
                db,
                tenant_id=tenant.id,
                user_id=None,
                provider="azure",
                label="Az",
                secret="az-byok-secret-1234",
                base_url="https://my-res.openai.azure.com",
                model="",
                validate=False,
            )

        with patch("services.llm_generation_service.llm_gateway.generate_with_byok_provider", new=AsyncMock(return_value="OK")):
            row = create_credential(
                db,
                tenant_id=tenant.id,
                user_id=None,
                provider="azure",
                label="Prod Azure",
                secret="az-byok-secret-1234",
                base_url="https://my-res.openai.azure.com",
                model="gpt-4o-mini",
                validate=True,
            )
            assert row.provider == "azure"
            assert row.base_url == "https://my-res.openai.azure.com"
            assert row.model == "gpt-4o-mini"
    finally:
        db.close()


def test_azure_byok_http_routes_accept_azure_and_block_ssrf_before_outbound_call():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    import models
    from database import Base, get_db
    from dependencies import get_current_user
    from main import app

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    tenant = models.Tenant(name="Az HTTP Corp")
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    user = models.User(
        tenant_id=tenant.id,
        email="owner@az.test",
        hashed_password="x",
        role="admin",
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    def _override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        client = TestClient(app)

        # 1. Non-Azure / SSRF host on /validate must fail closed BEFORE any outbound HTTP call
        with patch(
            "services.llm_generation_service.llm_gateway.generate_with_byok_provider",
            new=AsyncMock(return_value="OK"),
        ) as mock_probe:
            bad_res = client.post(
                "/api/ai-credentials/keys/validate",
                json={
                    "provider": "azure",
                    "api_key": "az-byok-secret-1234",
                    "base_url": "https://169.254.169.254/latest/meta-data",
                    "model": "gpt-4o-mini",
                },
            )
            assert bad_res.status_code in (400, 422), bad_res.text
            mock_probe.assert_not_called()

        # 2. Valid Azure host passes /validate and /keys
        with patch(
            "services.llm_generation_service.llm_gateway.generate_with_byok_provider",
            new=AsyncMock(return_value="OK"),
        ):
            ok_val = client.post(
                "/api/ai-credentials/keys/validate",
                json={
                    "provider": "azure",
                    "api_key": "az-byok-secret-1234",
                    "base_url": "https://my-res.openai.azure.com",
                    "model": "gpt-4o-mini",
                },
            )
            assert ok_val.status_code == 200, ok_val.text

            ok_add = client.post(
                "/api/ai-credentials/keys",
                json={
                    "scope": "org",
                    "provider": "azure",
                    "api_key": "az-byok-secret-1234",
                    "base_url": "https://my-res.openai.azure.com",
                    "model": "gpt-4o-mini",
                },
            )
            assert ok_add.status_code == 201, ok_add.text
            assert ok_add.json()["credential"]["provider"] == "azure"

        # 3. /api/tenant/llm-config/providers accepts valid Azure and rejects SSRF/missing base_url
        bad_tenant_prov = client.post(
            "/api/tenant/llm-config/providers",
            json={
                "provider": "azure",
                "api_key": "az-byok-secret-1234",
                "base_url": "https://evil.example.com",
                "model": "gpt-4o-mini",
            },
        )
        assert bad_tenant_prov.status_code in (400, 422), bad_tenant_prov.text

        ok_tenant_prov = client.post(
            "/api/tenant/llm-config/providers",
            json={
                "provider": "azure",
                "api_key": "az-byok-secret-1234",
                "base_url": "https://my-res.openai.azure.com",
                "model": "gpt-4o-mini",
            },
        )
        assert ok_tenant_prov.status_code == 201, ok_tenant_prov.text
        assert ok_tenant_prov.json()["provider"] == "azure"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_gateway_persists_real_usage_tokens_for_generate_and_stream(monkeypatch):
    from services.llm_generation_service import LLMGateway

    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://test-res.openai.azure.com")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "az-secret")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "azure")

    recorded = []

    def _capture_usage(**kwargs):
        recorded.append(kwargs)

    # 1. Non-streaming generate() should persist exact prompt/completion tokens from usage
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "OK"}}],
        "usage": {"prompt_tokens": 123, "completion_tokens": 45},
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    async def _run_generate():
        gw = LLMGateway()
        with (
            patch("httpx.AsyncClient", return_value=mock_client),
            patch("services.byok_service.record_usage", side_effect=_capture_usage),
        ):
            out = await gw.generate("hi", provider="azure", tenant_id=7, purpose="chat")
            assert out == "OK"

    asyncio.run(_run_generate())
    assert recorded and recorded[-1]["input_tokens"] == 123
    assert recorded[-1]["output_tokens"] == 45

    # 2. generate_stream() must pass stream_options={"include_usage": True} and persist stream usage
    recorded.clear()
    captured_stream_payloads = []

    class _FakeStreamResp:
        status_code = 200

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"Hi"}}]}'
            yield 'data: {"choices":[],"usage":{"prompt_tokens":77,"completion_tokens":19}}'
            yield "data: [DONE]"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class _FakeStreamClient:
        def stream(self, method, url, **kwargs):
            captured_stream_payloads.append(kwargs.get("json", {}))
            return _FakeStreamResp()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    async def _run_stream():
        gw = LLMGateway()
        with (
            patch("httpx.AsyncClient", return_value=_FakeStreamClient()),
            patch("services.byok_service.record_usage", side_effect=_capture_usage),
        ):
            chunks = [c async for c in gw.generate_stream("hi", provider="azure", tenant_id=7, purpose="chat")]
            assert "".join(chunks) == "Hi"

    asyncio.run(_run_stream())
    assert captured_stream_payloads[0].get("stream_options") == {"include_usage": True}
    assert recorded and recorded[-1]["input_tokens"] == 77
    assert recorded[-1]["output_tokens"] == 19
