"""
Tests for Production Rich Demo Showcase & Multimodal Vision Failover.
"""


def test_has_any_vision_key(monkeypatch):
    from services import llm_generation_service as lgs
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    assert lgs.has_any_vision_key() is False
    assert lgs.has_any_vision_key("explicit-key") is True
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    assert lgs.has_any_vision_key() is True


def test_generate_multimodal_vision_failover_gemini_to_groq(monkeypatch):
    from services import llm_generation_service as lgs
    monkeypatch.setenv("GEMINI_API_KEY", "gem-k1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setattr(lgs, "generate_multimodal_with_gemini", lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("timed out")))

    class FakeResp:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": "Chart shows Q3 EU latency spike to 1420ms."}}]}

    monkeypatch.setattr(lgs.httpx, "post", lambda *a, **kw: FakeResp())
    out = lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], timeout=5.0)
    assert "1420ms" in out


def test_generate_multimodal_vision_failover_groq_to_openrouter(monkeypatch):
    from services import llm_generation_service as lgs
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-k1")
    calls = []

    class FakeResp:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self._text = text
        def json(self):
            return {"choices": [{"message": {"content": self._text}}]}

    def fake_post(url, **kwargs):
        calls.append(url)
        if "groq.com" in url:
            return FakeResp(429, "")
        return FakeResp(200, "OpenRouter chart summary")

    monkeypatch.setattr(lgs.httpx, "post", fake_post)
    out = lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], provider_order=["groq", "openrouter"])
    assert "OpenRouter chart summary" in out
    assert len(calls) == 2


def test_generate_multimodal_vision_all_fail_and_cooldown(monkeypatch):
    import pytest
    import time
    from services import llm_generation_service as lgs

    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("VISION_PROVIDER_ORDER", raising=False)
    monkeypatch.delenv("LLM_PROVIDER_ORDER", raising=False)

    with pytest.raises(RuntimeError):
        lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="])

    monkeypatch.setenv("GROQ_API_KEY", "gsk-rate-limit-test")
    lgs._key_cooldowns.pop("gsk-rate-limit-test", None)

    class Fake429:
        status_code = 429
        def json(self):
            return {}

    monkeypatch.setattr(lgs.httpx, "post", lambda *a, **kw: Fake429())
    with pytest.raises(RuntimeError):
        lgs.generate_multimodal_vision("Describe chart", ["ZmFrZQ=="], provider_order=["groq"])
    assert lgs._key_cooldowns.get("gsk-rate-limit-test", 0) > time.time()
    lgs._key_cooldowns.pop("gsk-rate-limit-test", None)


def test_generate_multimodal_vision_env_order_and_gemini_model(monkeypatch):
    from services import llm_generation_service as lgs

    for k in ("GEMINI_API_KEY", "GEMINI_API_KEYS", "GROQ_API_KEY", "GROQ_API_KEYS", "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gem-k1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-k1")
    monkeypatch.setenv("VISION_PROVIDER_ORDER", "groq,gemini")
    monkeypatch.setenv("GEMINI_VISION_MODEL", "gemini-2.5-flash")

    captured = {}

    class FakeErr:
        status_code = 503
        def json(self):
            return {}

    def fake_post(url, **kwargs):
        captured["groq_payload"] = kwargs.get("json")
        return FakeErr()

    def fake_gemini(prompt, **kwargs):
        captured["gemini_kwargs"] = kwargs
        return "Gemini vision fallback ok"

    monkeypatch.setattr(lgs.httpx, "post", fake_post)
    monkeypatch.setattr(lgs, "generate_multimodal_with_gemini", fake_gemini)

    out = lgs.generate_multimodal_vision("Analyze diagram", ["QUJD"], api_key="explicit-gem", timeout=4.0)
    assert out == "Gemini vision fallback ok"
    assert captured["groq_payload"]["messages"][0]["content"][1]["image_url"]["url"] == "data:image/png;base64,QUJD"
    assert captured["gemini_kwargs"]["model"] == "gemini-2.5-flash"
    assert captured["gemini_kwargs"]["image_b64_list"] == ["QUJD"]
    assert captured["gemini_kwargs"]["api_key"] == "explicit-gem"
    assert captured["gemini_kwargs"]["deadline"] is not None
