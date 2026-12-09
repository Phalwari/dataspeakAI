import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend"))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.llm_generation_service import (  # noqa: E402
    TRAINING_FREE_TIER_PROVIDERS,
    LLMFailure,
    LLMGateway,
    _key_cooldowns,
    _provider_counters,
    _resolve_provider_order,
    _resolve_vision_provider_order,
    generate_multimodal_vision,
)
from services.llm_metrics import llm_metrics  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    _key_cooldowns.clear()
    _provider_counters.clear()
    llm_metrics.reset()
    for var in (
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_API_TOKEN",
        "OPENROUTER_API_KEY",
        "SAMBANOVA_API_KEY",
        "MISTRAL_API_KEY",
        "LLM_PROVIDER_ORDER",
        "VISION_PROVIDER_ORDER",
        "LLM_STRICT_PRIVACY_MODE",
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


def _err_resp(code: int):
    resp = MagicMock()
    resp.status_code = code
    resp.json.return_value = {}
    return resp


def test_training_providers_excluded_in_strict_privacy_mode(monkeypatch):
    assert TRAINING_FREE_TIER_PROVIDERS == frozenset({"gemini", "mistral", "openrouter"})
    order = _resolve_provider_order("auto", strict_privacy=True)
    assert order == ["azure", "groq", "cloudflare", "sambanova"]
    # Even explicit provider="gemini" is excluded when strict_privacy=True
    assert "gemini" not in _resolve_provider_order("gemini", strict_privacy=True)
    assert _resolve_vision_provider_order(strict_privacy=True) == ["azure", "groq"]


def test_strict_privacy_routes_groq_cloudflare_sambanova_only(monkeypatch):
    monkeypatch.setenv("LLM_STRICT_PRIVACY_MODE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "cf_acct_1")
    monkeypatch.setenv("CLOUDFLARE_AI_API_TOKEN", "cf_tok_1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_k1")
    monkeypatch.setenv("MISTRAL_API_KEY", "mis_k1")

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = [_err_resp(429), _ok_openai("Cloudflare private ok")]
            out = await gateway.generate(prompt="SELECT * FROM payroll", purpose="nl_to_sql")

        assert out == "Cloudflare private ok"
        called_urls = [c.args[0] for c in mock_post.call_args_list]
        assert called_urls == [
            "https://api.groq.com/openai/v1/chat/completions",
            "https://api.cloudflare.com/client/v4/accounts/cf_acct_1/ai/v1/chat/completions",
        ]

    asyncio.run(_run())


def test_strict_privacy_fails_closed_never_falls_back_to_gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_k1")

    async def _run():
        gateway = LLMGateway()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post, patch(
            "services.llm_generation_service.generate_with_ollama",
            side_effect=RuntimeError("ollama offline"),
        ):
            mock_post.return_value = _err_resp(429)
            with pytest.raises(LLMFailure):
                await gateway.generate(
                    prompt="Sensitive schema",
                    provider="gemini",
                    strict_privacy=True,
                )

        # Should only have tried groq, never gemini or openrouter
        called_urls = [c.args[0] for c in mock_post.call_args_list]
        assert called_urls == ["https://api.groq.com/openai/v1/chat/completions"]

    asyncio.run(_run())


def test_strict_privacy_vision_skips_gemini_and_openrouter(monkeypatch):
    monkeypatch.setenv("LLM_STRICT_PRIVACY_MODE", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "gem_k1")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or_k1")

    with patch("httpx.post", return_value=_ok_openai("Groq Vision OCR")) as mock_post:
        out = generate_multimodal_vision("Read chart", ["b64img"])

    assert out == "Groq Vision OCR"
    assert mock_post.call_count == 1
    assert mock_post.call_args.args[0] == "https://api.groq.com/openai/v1/chat/completions"
