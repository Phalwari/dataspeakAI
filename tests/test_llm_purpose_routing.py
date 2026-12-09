import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.llm_generation_service import (  # noqa: E402
    LLMGateway,
    _key_cooldowns,
    _provider_counters,
    _resolve_provider_order,
    _resolve_tier,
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
        "GEMINI_MODEL",
        "GEMINI_FAST_MODEL",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GROQ_MODEL",
        "GROQ_FAST_MODEL",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_API_TOKEN",
        "CLOUDFLARE_FAST_MODEL",
        "LLM_PROVIDER_ORDER",
        "LLM_FAST_PROVIDER_ORDER",
        "LLM_WIDGET_TIER",
    ):
        monkeypatch.delenv(var, raising=False)
    yield
    _key_cooldowns.clear()
    _provider_counters.clear()


def _ok_openai(text: str):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"choices": [{"message": {"content": text}}]}
    return resp


def _ok_gemini(text: str):
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return resp


def test_purpose_tier_mapping_and_widget_override(monkeypatch):
    assert _resolve_tier("conversation_title") == "fast_lightweight"
    assert _resolve_tier("conversation_summary") == "fast_lightweight"
    assert _resolve_tier("intent_classification") == "fast_lightweight"
    assert _resolve_tier("intent_routing") == "fast_lightweight"
    assert _resolve_tier("rag_query_rewrite") == "fast_lightweight"
    assert _resolve_tier("context_resolution") == "fast_lightweight"
    assert _resolve_tier("widget_chat") == "fast_lightweight"

    assert _resolve_tier("nl_to_sql") == "reasoning_heavy"
    assert _resolve_tier("rag_synthesis") == "reasoning_heavy"
    assert _resolve_tier("hybrid_react") == "reasoning_heavy"
    assert _resolve_tier("ocr") == "multimodal"

    monkeypatch.setenv("LLM_WIDGET_TIER", "reasoning_heavy")
    assert _resolve_tier("widget_chat") == "reasoning_heavy"


def test_fast_purpose_routes_to_groq_fast_model_before_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")

    assert _resolve_provider_order("auto", purpose="conversation_title")[:2] == ["azure", "groq"]
    assert _resolve_provider_order("auto", purpose="nl_to_sql")[:2] == ["azure", "gemini"]

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = _ok_openai("Short Title")
            out = await gateway.generate(prompt="Title this", purpose="conversation_title")

        assert out == "Short Title"
        call = mock_post.call_args_list[0]
        assert call.args[0] == "https://api.groq.com/openai/v1/chat/completions"
        assert call.kwargs["json"]["model"] == "llama-3.1-8b-instant"
        summary = llm_metrics.get_summary()
        assert summary["requests_by_tier"]["fast_lightweight"] == 1

    asyncio.run(_run())


def test_reasoning_heavy_purpose_uses_strong_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = _ok_gemini("SELECT COUNT(*) FROM orders;")
            out = await gateway.generate(prompt="Count orders", purpose="nl_to_sql")

        assert out == "SELECT COUNT(*) FROM orders;"
        call = mock_post.call_args_list[0]
        assert "gemini-flash-latest:generateContent" in call.args[0]
        summary = llm_metrics.get_summary()
        assert summary["requests_by_tier"]["reasoning_heavy"] == 1

    asyncio.run(_run())


def test_explicit_model_overrides_tier_default(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = _ok_openai("Custom ok")
            out = await gateway.generate(
                prompt="Hi",
                provider="groq",
                model="custom-override-model",
                purpose="conversation_title",
            )

        assert out == "Custom ok"
        assert mock_post.call_args_list[0].kwargs["json"]["model"] == "custom-override-model"

    asyncio.run(_run())
