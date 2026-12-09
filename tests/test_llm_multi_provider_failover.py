import asyncio
import os
import sys
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.llm_generation_service import (  # noqa: E402
    CLOUDFLARE_MODELS,
    MISTRAL_MODELS,
    OPENAI_COMPAT_PROVIDERS,
    SAMBANOVA_MODELS,
    LLMGateway,
    _get_provider_keys,
    _key_cooldowns,
    _provider_counters,
    _resolve_vision_provider_order,
    _rotate_keys,
)
from services.llm_metrics import llm_metrics  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _key_cooldowns.clear()
    _provider_counters.clear()
    llm_metrics.reset()
    for var in (
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GOOGLE_API_KEY",
        "GOOGLE_API_KEYS",
        "GEMINI_MODEL",
        "GEMINI_SHARED_PROJECT_KEYS",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GROQ_MODEL",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_API_TOKEN",
        "CLOUDFLARE_AI_API_TOKENS",
        "CLOUDFLARE_AI_MODEL",
        "CF_API_TOKEN",
        "CF_API_TOKENS",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEYS",
        "OPENROUTER_MODEL",
        "SAMBANOVA_API_KEY",
        "SAMBANOVA_API_KEYS",
        "SAMBANOVA_MODEL",
        "MISTRAL_API_KEY",
        "MISTRAL_API_KEYS",
        "MISTRAL_MODEL",
        "LLM_PROVIDER_ORDER",
        "VISION_PROVIDER_ORDER",
    ):
        monkeypatch.delenv(var, raising=False)
    for i in range(1, 16):
        for prefix in (
            "GEMINI_API_KEY",
            "GOOGLE_API_KEY",
            "GROQ_API_KEY",
            "CLOUDFLARE_AI_API_TOKEN",
            "CF_API_TOKEN",
            "OPENROUTER_API_KEY",
            "SAMBANOVA_API_KEY",
            "MISTRAL_API_KEY",
        ):
            monkeypatch.delenv(f"{prefix}_{i}", raising=False)
    yield
    _key_cooldowns.clear()
    _provider_counters.clear()


def _make_json_response(status_code: int, payload=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload or {}
    return resp


def _make_stream_ctx(status_code: int, lines=None):
    resp = MagicMock()
    resp.status_code = status_code
    if lines is not None:
        async def _iter():
            for line in lines:
                yield line
        resp.aiter_lines = _iter
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=resp)
    ctx.__aexit__ = AsyncMock(return_value=None)
    return ctx


def test_provider_registry_and_vision_scope():
    assert {"groq", "cloudflare", "openrouter", "sambanova", "mistral"}.issubset(
        OPENAI_COMPAT_PROVIDERS.keys()
    )
    assert "@cf/openai/gpt-oss-120b" in CLOUDFLARE_MODELS
    assert "gpt-oss-120b" in SAMBANOVA_MODELS
    assert "mistral-small-latest" in MISTRAL_MODELS
    assert _resolve_vision_provider_order() == ["azure", "gemini", "groq", "openrouter"]


def test_failover_chain_gemini_groq_cloudflare_generate(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "cf_acct_123")
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_tok_1")

    resp_429 = _make_json_response(429)
    resp_cf_200 = _make_json_response(
        200, {"choices": [{"message": {"content": "Cloudflare answered!"}}]}
    )

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = [resp_429, resp_429, resp_cf_200]
            out = await gateway.generate(prompt="Explain revenue", provider="auto", purpose="nl_to_sql")

        assert out == "Cloudflare answered!"
        assert mock_post.call_count == 3
        cf_call = mock_post.call_args_list[2]
        assert cf_call.args[0] == (
            "https://api.cloudflare.com/client/v4/accounts/cf_acct_123/ai/v1/chat/completions"
        )
        assert cf_call.kwargs["headers"]["Authorization"] == "Bearer cf_tok_1"
        assert _key_cooldowns.get("gem_k1", 0) > time.time()
        assert _key_cooldowns.get("groq_k1", 0) > time.time()
        summary = llm_metrics.get_summary()
        assert summary["requests_by_provider"]["cloudflare"] == 1
        assert summary["errors_by_status"][429] == 2

    asyncio.run(_run())


def test_failover_chain_cloudflare_openrouter_sambanova_mistral_5xx_and_402(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "cf_acct_123")
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_tok_1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_tok_1")
    monkeypatch.setenv("SAMBANOVA_API_KEY", "sn_tok_1")
    monkeypatch.setenv("MISTRAL_API_KEY", "mis_tok_1")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "cloudflare,openrouter,sambanova,mistral")

    # 3 Cloudflare models -> 503, OpenRouter -> 402 (breaks model loop),
    # 2 SambaNova models -> 502, Mistral -> 200
    side_effects = [
        _make_json_response(503),
        _make_json_response(503),
        _make_json_response(503),
        _make_json_response(402),
        _make_json_response(502),
        _make_json_response(502),
        _make_json_response(200, {"choices": [{"message": {"content": "Mistral saved it!"}}]}),
    ]

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = side_effects
            out = await gateway.generate(prompt="Test failover", provider="auto")

        assert out == "Mistral saved it!"
        assert _key_cooldowns.get("or_tok_1", 0) > time.time()
        summary = llm_metrics.get_summary()
        assert summary["errors_by_status"][503] == 3
        assert summary["errors_by_status"][402] == 1
        assert summary["errors_by_status"][502] == 2
        assert summary["requests_by_provider"]["mistral"] == 1

    asyncio.run(_run())


def test_cloudflare_skipped_cleanly_when_account_id_missing(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_tok_without_acct")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_tok_1")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "cloudflare,openrouter")

    resp_or_200 = _make_json_response(
        200, {"choices": [{"message": {"content": "OpenRouter after CF skip"}}]}
    )

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = resp_or_200
            out = await gateway.generate(prompt="Hi", provider="auto")

        assert out == "OpenRouter after CF skip"
        assert mock_post.call_count == 1
        assert mock_post.call_args_list[0].args[0] == "https://openrouter.ai/api/v1/chat/completions"

    asyncio.run(_run())


def test_stream_failover_to_cloudflare_and_sambanova(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_s1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_s1")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "cf_acct_stream")
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_tok_s1")

    ctx_429_gem = _make_stream_ctx(429)
    ctx_429_groq = _make_stream_ctx(429)
    ctx_cf_200 = _make_stream_ctx(
        200,
        [
            'data: {"choices": [{"delta": {"content": "Edge "}}]}',
            'data: {"choices": [{"delta": {"content": "stream!"}}]}',
            "data: [DONE]",
        ],
    )

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.stream", side_effect=[ctx_429_gem, ctx_429_groq, ctx_cf_200]):
            chunks = []
            async for chunk in gateway.generate_stream(prompt="Stream", provider="auto"):
                chunks.append(chunk)
        assert chunks == ["Edge ", "stream!"]
        summary = llm_metrics.get_summary()
        assert summary["requests_by_provider"]["cloudflare"] >= 1
        assert summary["errors_by_status"][429] == 2

    asyncio.run(_run())


def test_gemini_shared_project_keys_fast_fail(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_proj_1,gem_proj_2")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("GEMINI_SHARED_PROJECT_KEYS", "true")

    resp_429 = _make_json_response(429)
    resp_groq_200 = _make_json_response(
        200, {"choices": [{"message": {"content": "Groq fast-fail"}}]}
    )

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = [resp_429, resp_groq_200]
            out = await gateway.generate(prompt="Test", provider="auto")

        assert out == "Groq fast-fail"
        # Only 1 Gemini call (skipped gem_proj_2) + 1 Groq call
        assert mock_post.call_count == 2
        assert _key_cooldowns.get("gem_proj_1", 0) > time.time()
        assert _key_cooldowns.get("gem_proj_2", 0) > time.time()

    asyncio.run(_run())


def test_provider_key_rotation_for_new_providers(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_1, cf_2")
    monkeypatch.setenv("SAMBANOVA_API_KEY_1", "sn_1")
    monkeypatch.setenv("SAMBANOVA_API_KEY_2", "sn_2")
    monkeypatch.setenv("MISTRAL_API_KEYS", "mis_1, mis_2")

    assert _get_provider_keys("cloudflare") == ["cf_1", "cf_2"]
    assert _get_provider_keys("sambanova") == ["sn_1", "sn_2"]
    assert _get_provider_keys("mistral") == ["mis_1", "mis_2"]

    cf_r1 = _rotate_keys(["cf_1", "cf_2"], "cloudflare")
    cf_r2 = _rotate_keys(["cf_1", "cf_2"], "cloudflare")
    assert {cf_r1[0], cf_r2[0]} == {"cf_1", "cf_2"}

    mis_r1 = _rotate_keys(["mis_1", "mis_2"], "mistral")
    mis_r2 = _rotate_keys(["mis_1", "mis_2"], "mistral")
    assert {mis_r1[0], mis_r2[0]} == {"mis_1", "mis_2"}
