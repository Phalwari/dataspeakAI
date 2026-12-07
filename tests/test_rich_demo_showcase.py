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


def test_extract_pdf_mixed_page_charts_skips_small_and_duplicates(tmp_path, monkeypatch):
    import fitz
    from ingestion.extractors import extract_pdf_split_router

    chart_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#1438B8"/></svg>')
    chart_png = chart_doc[0].get_pixmap().tobytes("png")
    chart_doc.close()
    icon_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#D94826"/></svg>')
    icon_png = icon_doc[0].get_pixmap().tobytes("png")
    icon_doc.close()

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((50, 50), "CloudPulse Q3 Revenue & SLA Latency Analysis. " * 6)
    page.insert_image(fitz.Rect(50, 120, 370, 300), stream=chart_png)
    page.insert_image(fitz.Rect(50, 320, 130, 400), stream=icon_png)
    pdf_path = tmp_path / "mixed_chart.pdf"
    pdf.save(str(pdf_path))
    pdf.close()

    vision_calls = []
    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: True)
    monkeypatch.setattr("services.llm_generation_service.generate_multimodal_vision", lambda prompt, image_b64_list, **kw: (vision_calls.append(len(image_b64_list)), "Bar chart: EU p99 latency peaked at 1420ms")[1])

    extracted = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert len(vision_calls) == 1
    assert len(extracted.visual_chunks) == 1
    assert extracted.visual_chunks[0].reference_id == "FIGURE_REF_001"
    assert extracted.visual_chunks[0].visual_type == "chart"
    assert "[[FIGURE_REF_001]]" in extracted.narrative_chunks[0].text
    assert "1420ms" in extracted.placeholders["FIGURE_REF_001"]


def test_extract_pdf_visual_only_page_and_offline_fallback(tmp_path, monkeypatch):
    import fitz
    from ingestion.extractors import extract_pdf_split_router

    chart_doc = fitz.open("svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220"><rect width="400" height="220" fill="#123524"/></svg>')
    chart_png = chart_doc[0].get_pixmap().tobytes("png")
    chart_doc.close()

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((50, 40), "Fig 1. Q3 APAC Delay")  # <= 100 chars
    page.insert_image(fitz.Rect(50, 80, 450, 300), stream=chart_png)
    pdf_path = tmp_path / "visual_only.pdf"
    pdf.save(str(pdf_path))
    pdf.close()

    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: False)
    offline = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert offline.stats.visual_pages == 1
    assert len(offline.narrative_chunks) == 1

    monkeypatch.setattr("services.llm_generation_service.has_any_vision_key", lambda *a, **kw: True)
    monkeypatch.setattr("services.llm_generation_service.generate_multimodal_vision", lambda *a, **kw: "APAC delayed rate 38.2%")
    online = extract_pdf_split_router(str(pdf_path), enable_vision=True)
    assert len(online.visual_chunks) == 1
    assert online.visual_chunks[0].visual_type == "scanned_page"
    assert "38.2%" in online.narrative_chunks[0].text

