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
    GEMINI_MODELS,
    GROQ_MODELS,
    OPENROUTER_MODELS,
    LLMGateway,
    _get_all_gemini_keys,
    _get_all_groq_keys,
    _get_all_openrouter_keys,
    _key_cooldowns,
    _resolve_provider_order,
    _rotate_keys,
    generate_multimodal_with_gemini,
)
from services.llm_metrics import llm_metrics  # noqa: E402
from services.multi_llm import get_openrouter_key, get_openrouter_keys  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _key_cooldowns.clear()
    llm_metrics.reset()
    for var in (
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GEMINI_MODEL",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GROQ_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEYS",
        "OPENROUTER_MODEL",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_API_TOKEN",
        "CLOUDFLARE_AI_API_TOKENS",
        "CLOUDFLARE_AI_MODEL",
        "CF_API_TOKEN",
        "CF_API_TOKENS",
        "SAMBANOVA_API_KEY",
        "SAMBANOVA_API_KEYS",
        "SAMBANOVA_MODEL",
        "MISTRAL_API_KEY",
        "MISTRAL_API_KEYS",
        "MISTRAL_MODEL",
        "GEMINI_SHARED_PROJECT_KEYS",
        "LLM_PROVIDER_ORDER",
    ):
        monkeypatch.delenv(var, raising=False)
    for i in range(1, 16):
        monkeypatch.delenv(f"GEMINI_API_KEY_{i}", raising=False)
        monkeypatch.delenv(f"GOOGLE_API_KEY_{i}", raising=False)
        monkeypatch.delenv(f"GROQ_API_KEY_{i}", raising=False)
        monkeypatch.delenv(f"OPENROUTER_API_KEY_{i}", raising=False)
    yield
    _key_cooldowns.clear()


def test_multi_key_harvesting_and_rotation(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_1, gem_2, gem_3")
    monkeypatch.setenv("GROQ_API_KEYS", "groq_1, groq_2")
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or_1, or_2, or_3")

    assert _get_all_gemini_keys() == ["gem_1", "gem_2", "gem_3"]
    assert _get_all_groq_keys() == ["groq_1", "groq_2"]
    assert _get_all_openrouter_keys() == ["or_1", "or_2", "or_3"]
    assert get_openrouter_keys() == ["or_1", "or_2", "or_3"]
    assert get_openrouter_key() == "or_1"

    or_r1 = _rotate_keys(["or_1", "or_2", "or_3"], "openrouter")
    or_r2 = _rotate_keys(["or_1", "or_2", "or_3"], "openrouter")
    or_r3 = _rotate_keys(["or_1", "or_2", "or_3"], "openrouter")
    assert {or_r1[0], or_r2[0], or_r3[0]} == {"or_1", "or_2", "or_3"}


def test_resolve_provider_order(monkeypatch):
    assert _resolve_provider_order("auto") == [
        "azure", "gemini", "groq", "cloudflare", "openrouter", "sambanova", "mistral"
    ]

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "openrouter, groq, gemini")
    assert _resolve_provider_order("auto") == [
        "openrouter", "groq", "gemini", "azure", "cloudflare", "sambanova", "mistral"
    ]

    monkeypatch.setenv("LLM_PROVIDER_ORDER", "openrouter, invalid_provider")
    assert _resolve_provider_order("auto") == [
        "openrouter", "azure", "gemini", "groq", "cloudflare", "sambanova", "mistral"
    ]

    assert _resolve_provider_order("groq") == [
        "groq", "openrouter", "azure", "gemini", "cloudflare", "sambanova", "mistral"
    ]


def test_default_models_and_multimodal_not_deprecated():
    assert GEMINI_MODELS[0] == "gemini-flash-latest"
    assert "gemini-2.5-flash" not in GEMINI_MODELS
    assert "openai/gpt-oss-120b" in GROQ_MODELS
    assert "llama-3.3-70b-versatile" in GROQ_MODELS
    assert OPENROUTER_MODELS[-1] == "openrouter/free"
    assert all(m.endswith(":free") or m == "openrouter/free" for m in OPENROUTER_MODELS)


def test_gateway_failover_gemini_to_groq_to_openrouter(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEYS", "groq_k1")
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or_k1")
    monkeypatch.setenv("FRONTEND_URL", "https://dataspeak-ai.vercel.app")

    resp_429 = MagicMock()
    resp_429.status_code = 429
    resp_429.text = "rate limited"

    resp_or_200 = MagicMock()
    resp_or_200.status_code = 200
    resp_or_200.json.return_value = {
        "choices": [{"message": {"content": "OpenRouter answered!"}}]
    }

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = [resp_429, resp_429, resp_or_200]
            out = await gateway.generate(prompt="SELECT 1;", provider="auto", purpose="sql")

        assert out == "OpenRouter answered!"
        assert mock_post.call_count == 3
        third_call = mock_post.call_args_list[2]
        assert third_call.args[0] == "https://openrouter.ai/api/v1/chat/completions"
        headers = third_call.kwargs["headers"]
        assert headers["Authorization"] == "Bearer or_k1"
        assert headers["HTTP-Referer"] == "https://dataspeak-ai.vercel.app"
        assert headers["X-Title"] == "DataSpeakAI"
        assert _key_cooldowns.get("gem_k1", 0) > time.time()
        assert _key_cooldowns.get("groq_k1", 0) > time.time()
        summary = llm_metrics.get_summary()
        assert summary["requests_by_provider"]["openrouter"] == 1

    asyncio.run(_run())


def test_gateway_respects_custom_provider_order(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_k1")
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or_k1")
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "openrouter,gemini")

    resp_or_200 = MagicMock()
    resp_or_200.status_code = 200
    resp_or_200.json.return_value = {
        "choices": [{"message": {"content": "OpenRouter first!"}}]
    }

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = resp_or_200
            out = await gateway.generate(prompt="Hi", provider="auto")

        assert out == "OpenRouter first!"
        assert mock_post.call_count == 1
        assert mock_post.call_args_list[0].args[0] == "https://openrouter.ai/api/v1/chat/completions"

    asyncio.run(_run())


def test_gateway_stream_failover_to_openrouter(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_k1")
    monkeypatch.setenv("OPENROUTER_API_KEYS", "or_k1")

    async def fake_or_lines():
        yield 'data: {"choices": [{"delta": {"content": "Hello "}}]}'
        yield 'data: {"choices": [{"delta": {"content": "OpenRouter!"}}]}'
        yield "data: [DONE]"

    resp_429 = MagicMock()
    resp_429.status_code = 429
    ctx_429 = MagicMock()
    ctx_429.__aenter__ = AsyncMock(return_value=resp_429)
    ctx_429.__aexit__ = AsyncMock(return_value=None)

    resp_or_200 = MagicMock()
    resp_or_200.status_code = 200
    resp_or_200.aiter_lines = fake_or_lines
    ctx_200 = MagicMock()
    ctx_200.__aenter__ = AsyncMock(return_value=resp_or_200)
    ctx_200.__aexit__ = AsyncMock(return_value=None)

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.stream", side_effect=[ctx_429, ctx_200]):
            chunks = []
            async for chunk in gateway.generate_stream(prompt="Stream", provider="auto"):
                chunks.append(chunk)
        assert chunks == ["Hello ", "OpenRouter!"]
        summary = llm_metrics.get_summary()
        assert summary["requests_by_provider"]["openrouter"] >= 1

    asyncio.run(_run())


def test_multimodal_defaults_to_gemini_flash_latest(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_mm_1")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": "OCR ok"}]}}]
    }

    with patch("httpx.post", return_value=mock_resp) as mock_post:
        out = generate_multimodal_with_gemini(prompt="Describe chart", image_b64_list=["abc"])

    assert out == "OCR ok"
    called_url = mock_post.call_args.args[0]
    assert "gemini-flash-latest:generateContent" in called_url
    assert "gemini-2.5-flash" not in called_url
