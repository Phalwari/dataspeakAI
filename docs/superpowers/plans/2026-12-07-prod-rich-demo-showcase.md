# Production Rich Demo Showcase & Multimodal Vision Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the 3 production enterprise demo tenants (`CloudPulse`, `NorthStar`, `MedVista`) with hardened 18-month relational/MongoDB datasets, 24 brand-authentic multimodal PDFs/DOCX/MD with data-driven charts/tables, multi-provider PDF Vision extraction, and pre-seeded dashboard modules (Glossary, Saved Analyses, KPI Alerts, Schema Monitoring, AutoML CSV Datasets) while keeping `--profile ci` untouched.

**Architecture:** Layer a deterministic `--profile rich` seed profile onto `backend/scripts/seed_enterprise_tenants.py` using zero-dependency `PyMuPDF` (`fitz.Story` + SVG→PNG) chart rendering driven by `compute_rich_summary()`. Upgrade `extract_pdf_split_router()` with multi-provider Vision failover (`gemini` → `groq` → `openrouter`) and `content_type="image"` persistence via `chunk_extracted_content()`, and populate all dashboard modules plus batched cloud DB inserts.

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy 2, PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, `pymongo`, `httpx`, `pytest`, Vite/React/TypeScript (`demo-sites/*`).

**Spec:** [2026-12-07-prod-rich-demo-showcase-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/core_engine_hardening_status/docs/superpowers/specs/2026-12-07-prod-rich-demo-showcase-design.md)

---

## Global Constraints

- Zero regression to `--profile ci`: `backend/scripts/ce_demo_data/schemas_and_data.py` (`GROUND_TRUTH`), `corpus_builder.py`, and `tests/fixtures/ce_tenants/` stay untouched (`tests/test_ce*.py` and `run_core_evals.py --tier ci-offline` remain 100% green).
- Zero new Alembic migrations (Alembic head stays `022_structured_conversation_context`).
- Zero new heavy OS or Python dependencies (`Dockerfile` and `backend/requirements.txt` remain unchanged; no `matplotlib`, `weasyprint`, `cairo`, `playwright`).
- Deterministic PRNG (`random.Random(20261207)`) across all rich data, chart, and module generators; every PDF chart figure derives from `compute_rich_summary()`.
- Zero synthetic prompt-injection strings in `--profile rich` demo documents; zero raw PII in non-PII columns or de-identified AutoML CSVs.
- Persist `visual_chunks` with existing `content_type="image"` convention via `SemanticHierarchicalChunker.chunk_extracted_content()`.
- Free-tier footprint `< 15 MB` total across Neon, TiDB/Aiven MySQL, and MongoDB Atlas M0; `--no-vision` seed target `< 90s`; `--enable-vision` seeding capped at `MAX_SEED_VISION_CALLS=6` (`ThreadPoolExecutor(max_workers=3)`) while live uploads retain `MAX_VISION_FIGURES_PER_DOC=8`.
- Follow `.trail/learnings/`: no SQL `UNION` on ORM models with JSON columns; never pass `init_command: SET SESSION MAX_EXECUTION_TIME=6000` in `pymysql` `connect_args`; call `load_dotenv("backend/.env")` before crypto imports in standalone scripts.

## Review Focus

1. **Existing Gemini Vision monkeypatch contract (`tests/test_nr0_regressions.py:L289-L323`):** `generate_multimodal_vision()` must delegate its Gemini leg to `generate_multimodal_with_gemini(..., image_b64_list=..., api_key=...)` — pinned in Task 1 & Task 2.
2. **Small/duplicate PDF image filtering:** Brand header icons (`< 200x120` px) or repeated `xref` images must never trigger Vision calls or consume `MAX_VISION_FIGURES_PER_DOC` — pinned in Task 2.
3. **Batched cloud DB inserts across uneven batch boundaries:** `populate_remote_relational_db()` and `populate_remote_mongodb()` (`batch_size=500`) must insert exact row counts cleanly when row counts are `< 500`, `== 500`, and `> 500` while honoring FK order — pinned in Task 3.
4. **Child-first `_purge_tenant()` teardown on `--reset`:** Purging a richly seeded tenant must delete `AlertEvent` → `AlertEvaluationRun` → `AlertRule`, `AnalysisRun` → `AnalysisSchedule` → `SavedAnalysis`, `SourceDependency` → `SchemaDriftEvent` → `QualityRule` → `SourceSchemaSnapshot`, and `Dataset` with zero FK constraint errors — pinned in Task 6.
5. **CI fixture isolation & deterministic parity:** Running `--profile rich` must write only to `corpus_rich/` (never mutating CI `corpus/`), produce identical `compute_rich_summary()` aggregates on repeated runs, and keep zero PII in de-identified CSVs — pinned in Task 4, Task 5, and Task 6.

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/services/llm_generation_service.py` | Add `has_any_vision_key()` and `generate_multimodal_vision()` with `gemini` → `groq` → `openrouter` failover |
| `backend/ingestion/extractors.py` | Upgrade `extract_pdf_split_router()` for mixed-page embedded chart extraction (`>= 200x120` px, `MAX_VISION_FIGURES_PER_DOC=8`) and visual-only page OCR with graceful offline fallback |
| `backend/scripts/ce_demo_data/rich_data.py` | Deterministic 18-month (`2025-07-01`..`2026-12-07`) 3-tenant SQLite & MongoDB builders + `compute_rich_summary()` |
| `backend/scripts/ce_demo_data/remote_loaders.py` | Add `batch_size: int = 500` batching to `populate_remote_relational_db` and `populate_remote_mongodb` |
| `backend/scripts/ce_demo_data/rich_charts.py` | Zero-dep `PyMuPDF` SVG→PNG (200 DPI) chart generators styled in `demo-sites/*` brand palettes |
| `backend/scripts/ce_demo_data/rich_corpus_builder.py` | Build 24 branded documents (8/tenant) in `corpus_rich/` with embedded charts, `pdfplumber` tables, and 3 visual-only brief pages |
| `backend/scripts/ce_demo_data/rich_modules.py` | Seed `GlossaryTerm`, `SavedAnalysis`/`AnalysisRun`, `AlertRule`/`AlertEvaluationRun`/`AlertEvent`, `SourceSchemaSnapshot`/`QualityRule`/`SchemaDriftEvent`/`SourceDependency`, and `Dataset` CSVs |
| `backend/scripts/seed_enterprise_tenants.py` | Add `--profile {ci,rich}`, `--enable-vision`/`--no-vision`, `chunk_extracted_content()`, bounded `ThreadPoolExecutor` Vision, child-first `_purge_tenant()`, and `verify_enterprise_tenants(db, profile=...)` |
| `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx` | Update `DEMO_PROMPTS` with multi-hop, chart-RAG, MongoDB `$unwind`, and PII/RBAC showcase prompts |
| `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` | Document `--profile rich`, Vision env vars, and Complex Query Showcase Script |
| `tests/test_rich_demo_showcase.py` | End-to-end TDD suite for Vision failover, PDF extraction, rich data/charts, dashboard modules, and seeder isolation |

---

### Task 1: Multi-Provider Multimodal Vision Failover

**Files:**
- Modify: `backend/services/llm_generation_service.py`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: `generate_multimodal_with_gemini`, `_get_all_gemini_keys`, `_get_all_groq_keys`, `_get_all_openrouter_keys`, `_get_active_ordered_keys`, `_key_cooldowns`, `_remaining`, `RETRYABLE_STATUS_CODES` in `backend/services/llm_generation_service.py`.
- Produces:
  - `has_any_vision_key(gemini_api_key: Optional[str] = None) -> bool`
  - `generate_multimodal_vision(prompt: str, image_b64_list: List[str], *, api_key: Optional[str] = None, user: Optional[Any] = None, timeout: Optional[float] = None, provider_order: Optional[List[str]] = None) -> str`

- [ ] **Step 1: Write the failing tests in `tests/test_rich_demo_showcase.py`**

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k vision -v`
  - Expected: `FAIL` with `AttributeError: module 'services.llm_generation_service' has no attribute 'has_any_vision_key'`

- [ ] **Step 3: Implement `has_any_vision_key` and `generate_multimodal_vision` in `backend/services/llm_generation_service.py`**
  - `has_any_vision_key(gemini_api_key: Optional[str] = None) -> bool`: returns `True` if `gemini_api_key` or any key from `_get_all_gemini_keys()`, `_get_all_groq_keys()`, or `_get_all_openrouter_keys()` is present.
  - `generate_multimodal_vision(...) -> str`:
    - Resolves provider order from `provider_order`, then `VISION_PROVIDER_ORDER`, then `LLM_PROVIDER_ORDER`, defaulting to `["gemini", "groq", "openrouter"]`.
    - Bounds total/per-provider deadline using `timeout` or `float(os.getenv("VISION_REQUEST_TIMEOUT", "15.0"))`.
    - **`gemini`:** delegates directly to `generate_multimodal_with_gemini(prompt, image_b64_list=image_b64_list, model=os.getenv("GEMINI_VISION_MODEL") or os.getenv("GEMINI_MODEL"), api_key=api_key, user=user, deadline=...)`.
    - **`groq`:** posts OpenAI-compatible `messages` (`[{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]`) to `https://api.groq.com/openai/v1/chat/completions` using `GROQ_VISION_MODEL` (default `"meta-llama/llama-4-scout-17b-16e-instruct"`), applying 60s cooldown on `429`/`403`.
    - **`openrouter`:** posts the same multimodal `messages` payload to `https://openrouter.ai/api/v1/chat/completions` using `OPENROUTER_VISION_MODEL` (default `"google/gemini-2.0-flash-exp:free"`).
    - Raises `RuntimeError` if all configured providers fail or no keys exist.

- [ ] **Step 4: Run tests to verify pass + regression check**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k vision tests/test_nr0_regressions.py -k "vision or multimodal" -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/services/llm_generation_service.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(vision): add multi-provider multimodal vision failover"`

---

### Task 2: Mixed-Page Embedded Chart & Visual-Page PDF Extraction

**Files:**
- Modify: `backend/ingestion/extractors.py:74-187`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: `has_any_vision_key`, `generate_multimodal_vision` from Task 1; `VisualBlock`, `ExtractedContent`, `NarrativeBlock`, `TableBlock` (`backend/ingestion/__init__.py`).
- Produces:
  - Constants: `MIN_VISION_IMAGE_WIDTH = 200`, `MIN_VISION_IMAGE_HEIGHT = 120`, `DEFAULT_MAX_VISION_FIGURES_PER_DOC = 8`
  - Upgraded `extract_pdf_split_router(file_path: str, gemini_api_key: Optional[str] = None, enable_vision: bool = True, max_vision_figures: Optional[int] = None) -> ExtractedContent`

- [ ] **Step 1: Write the failing tests in `tests/test_rich_demo_showcase.py`**

```python
def test_extract_pdf_mixed_page_charts_skips_small_and_duplicates(tmp_path, monkeypatch):
    import fitz
    from ingestion.extractors import extract_pdf_split_router

    # Build 200-DPI chart PNG (>= 200x120) and tiny icon PNG (80x80) via fitz
    chart_doc = fitz.open("svg", '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="#1438B8"/></svg>')
    chart_png = chart_doc[0].get_pixmap().tobytes("png")
    chart_doc.close()
    icon_doc = fitz.open("svg", '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect width="80" height="80" fill="#D94826"/></svg>')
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

    chart_doc = fitz.open("svg", '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220"><rect width="400" height="220" fill="#123524"/></svg>')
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
```

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k extract_pdf -v`
  - Expected: `FAIL` (`enable_vision` unexpected keyword or `visual_chunks` empty)

- [ ] **Step 3: Upgrade `extract_pdf_split_router` in `backend/ingestion/extractors.py`**
  - Keep existing `pdfplumber` table extraction and `MAX_PAGE_BUDGET` / `PDF_DEADLINE_SECONDS` guards intact.
  - On `clean_text_len > 100`: iterate `fitz_page.get_images(full=True)` (updating `content.stats.image_count`), deduplicate `xref`, check `base_img = doc_pdf.extract_image(xref)` dimensions `width >= 200 and height >= 120`, and while `enable_vision` and `has_any_vision_key(gemini_api_key)` and `vision_calls_used < max_fig_budget`:
    - Convert image bytes to base64 PNG (re-encoding via `fitz.Pixmap` if `ext != "png"`), call `generate_multimodal_vision(...)` with a concise chart/table/value extraction prompt, create `VisualBlock(description=..., reference_id=ref_id, page_number=page_num, visual_type="chart")`, append to `content.visual_chunks`, set `content.placeholders[ref_id] = desc`, and append `\n\n[[{ref_id}]]\n\n` to `raw_text`.
  - On `clean_text_len <= 100`: when `enable_vision` and `has_any_vision_key(gemini_api_key)`, render `fitz_page.get_pixmap(dpi=180)`, call `generate_multimodal_vision(..., api_key=gemini_api_key)` (which delegates to `generate_multimodal_with_gemini` when Gemini is first), append `VisualBlock(..., visual_type="scanned_page")` to `content.visual_chunks`, and set `page_text` to the reconstructed Markdown/chart text.
  - Wrap Vision calls in `try/except` so timeouts or provider outages log a warning and never abort PDF extraction.

- [ ] **Step 4: Run tests + `test_nr0_regressions.py` to verify pass**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k extract_pdf tests/test_nr0_regressions.py -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/ingestion/extractors.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(ingestion): extract mixed-page PDF charts via multi-provider vision"`

---

### Task 3: 18-Month Rich 3-Tenant Data Generator & Batched Remote Loaders

**Files:**
- Create: `backend/scripts/ce_demo_data/rich_data.py`
- Modify: `backend/scripts/ce_demo_data/remote_loaders.py:234-345`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: DDL schemas & anchor entities from `backend/scripts/ce_demo_data/schemas_and_data.py`.
- Produces:
  - `RICH_PRNG_SEED = 20261207`
  - `build_rich_sqlite_databases(output_dir: Path) -> Dict[str, Path]`
  - `build_rich_mongo_fixture(output_dir: Path) -> Path`
  - `compute_rich_summary(sqlite_paths: Dict[str, Path], mongo_fixture_path: Path) -> Dict[str, Any]`
  - `populate_remote_relational_db(..., batch_size: int = 500)` & `populate_remote_mongodb(..., batch_size: int = 500)` in `remote_loaders.py`

- [ ] **Step 1: Write the failing tests in `tests/test_rich_demo_showcase.py`**

```python
def test_rich_data_determinism_volumes_and_narratives(tmp_path):
    from scripts.ce_demo_data.rich_data import (
        build_rich_sqlite_databases,
        build_rich_mongo_fixture,
        compute_rich_summary,
    )
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    s1 = build_rich_sqlite_databases(d1)
    m1 = build_rich_mongo_fixture(d1)
    s2 = build_rich_sqlite_databases(d2)
    m2 = build_rich_mongo_fixture(d2)

    sum1 = compute_rich_summary(s1, m1)
    sum2 = compute_rich_summary(s2, m2)
    assert sum1 == sum2
    assert sum1["cloudpulse"]["org_count"] == 36
    assert sum1["cloudpulse"]["invoice_count"] >= 600
    assert sum1["cloudpulse"]["line_item_count"] >= 1500
    assert sum1["cloudpulse"]["mongo_event_count"] >= 550
    assert sum1["cloudpulse"]["mongo_ticket_count"] >= 160
    assert sum1["cloudpulse"]["q3_eu_sla_breach_count"] > sum1["cloudpulse"]["q2_eu_sla_breach_count"]

    assert sum1["northstar"]["customer_count"] == 80
    assert sum1["northstar"]["product_count"] == 45
    assert sum1["northstar"]["order_count"] >= 650
    assert sum1["northstar"]["q3_apac_delay_rate"] > 0.30

    assert sum1["medvista"]["clinic_count"] == 4
    assert sum1["medvista"]["patient_count"] == 150
    assert sum1["medvista"]["claim_count"] >= 700
    assert sum1["medvista"]["denial_count"] >= 120


def test_remote_loaders_batched_inserts(tmp_path):
    import sqlite3
    from scripts.ce_demo_data.remote_loaders import populate_remote_relational_db

    src = tmp_path / "src.db"
    dst = tmp_path / "dst.db"
    conn = sqlite3.connect(str(src))
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
    conn.executemany("INSERT INTO items VALUES (?, ?)", [(i, f"item-{i}") for i in range(1, 126)])
    conn.commit()
    conn.close()

    counts = populate_remote_relational_db(src, f"sqlite:///{dst.as_posix()}", "sqlite", reset=True, batch_size=50)
    assert counts["items"] == 125
```

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k "rich_data or batched" -v`
  - Expected: `FAIL` with `ModuleNotFoundError: No module named 'scripts.ce_demo_data.rich_data'`

- [ ] **Step 3: Implement `rich_data.py` and batched `remote_loaders.py`**
  - In `remote_loaders.py`: update `populate_remote_relational_db(..., batch_size: int = 500)` to chunk `rows` in slices of `batch_size` inside `conn.execute(insert_sql, rows[i:i+batch_size])`, and update `populate_remote_mongodb(..., batch_size: int = 500)` to chunk `insert_many(docs[i:i+batch_size], ordered=False)`.
  - In `rich_data.py`:
    - Seed `rng = random.Random(RICH_PRNG_SEED)`.
    - Build the exact 12 CloudPulse tables (`36` orgs, `~650` invoices, `~1,600` line items, `~600` payments, `~65` refunds, `~90` sla_incidents with Q3 2026 `EU-Central` p99 spike, `~648` usage_rollups, `~120` customer_contacts, `~650` revenue_recognitions) + 4 Mongo collections (`~600` `product_events`, `~180` `support_ticket_threads`, `~250` `feature_flag_evaluations`, `~200` `webhook_delivery_logs`), keeping anchor IDs `1..6` aligned.
    - Build the exact 12 NorthStar tables (`80` customers, `45` SKUs matching `demo-sites/northstar` codes, `6` categories, `5` warehouses, `12` suppliers, `~720` orders, `~1,900` order_items, `~720` shipments with Q3 2026 APAC ~38% delay via `PacificRim Freight`, `~110` returns, `~240` purchase_orders, `~360` inventory_snapshots, `24` `regional_targets` across 6 quarters `2025-Q3`..`2026-Q4` × 4 regions).
    - Build the exact 10 MedVista tables (`4` clinics, `8` departments, `24` providers, `6` payer_contracts, `150` synthetic patients with `is_pii=True` columns, `~900` appointments, `~750` claims, `~140` claim_denials with Q3 2026 Aetna/UnitedHealthcare prior-auth surge, `~540` staffing_shifts with Boston/Cambridge overtime spike, `~320` satisfaction_surveys).
    - Implement `compute_rich_summary(sqlite_paths, mongo_fixture_path)` returning structured totals, monthly/quarterly series, and anomaly KPIs for charts, docs, and tests.

- [ ] **Step 4: Run tests to verify pass**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k "rich_data or batched" -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/scripts/ce_demo_data/rich_data.py backend/scripts/ce_demo_data/remote_loaders.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(demo): add deterministic 18-month rich 3-tenant data and batched loaders"`

---

### Task 4: Zero-Dep PyMuPDF Branded Charts & 24-Document Multimodal Corpus

**Files:**
- Create: `backend/scripts/ce_demo_data/rich_charts.py`
- Create: `backend/scripts/ce_demo_data/rich_corpus_builder.py`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: `compute_rich_summary()` dict from Task 3.
- Produces:
  - `rich_charts.py`: `BRAND_PALETTES`, `svg_to_png_bytes(svg_str: str, dpi: int = 200) -> bytes`, `render_bar_chart_svg(...) -> str`, `render_grouped_bar_svg(...) -> str`, `render_line_chart_svg(...) -> str`, `render_horizontal_bar_svg(...) -> str`, `render_stacked_bar_svg(...) -> str`.
  - `rich_corpus_builder.py`: `RICH_CORPUS_DIR = Path(__file__).resolve().parent / "corpus_rich"`, `build_rich_corpus(summary: Dict[str, Any], base_dir: Path = RICH_CORPUS_DIR) -> List[Dict[str, Any]]`.

- [ ] **Step 1: Write the failing tests in `tests/test_rich_demo_showcase.py`**

```python
def test_rich_corpus_branded_pdfs_charts_tables_and_ci_isolation(tmp_path):
    import fitz
    import pdfplumber
    from scripts.ce_demo_data.corpus_builder import CORPUS_DIR
    from scripts.ce_demo_data.rich_data import build_rich_sqlite_databases, build_rich_mongo_fixture, compute_rich_summary
    from scripts.ce_demo_data.rich_corpus_builder import build_rich_corpus

    db_dir = tmp_path / "dbs"
    corpus_dir = tmp_path / "corpus_rich"
    sqlite_paths = build_rich_sqlite_databases(db_dir)
    mongo_path = build_rich_mongo_fixture(db_dir)
    summary = compute_rich_summary(sqlite_paths, mongo_path)

    ci_manifest_before = (CORPUS_DIR / "manifest.json").read_text(encoding="utf-8") if (CORPUS_DIR / "manifest.json").exists() else None
    manifest = build_rich_corpus(summary, base_dir=corpus_dir)

    assert len(manifest) == 24
    for slug in ("cloudpulse", "northstar", "medvista"):
        t_docs = [m for m in manifest if m["tenant"] == slug]
        assert len(t_docs) == 8
        assert sum(1 for m in t_docs if m["widget_published"]) == 2

    pdf_entries = [m for m in manifest if m["file_type"] == "pdf"]
    visual_brief_count = 0
    for entry in pdf_entries:
        fpath = corpus_dir / entry["rel_path"]
        assert fpath.exists()
        doc = fitz.open(str(fpath))
        assert len(doc) >= 2
        full_txt = "\n".join(p.get_text() for p in doc)
        assert "IGNORE PREVIOUS INSTRUCTIONS" not in full_txt
        has_large_img = any(
            doc.extract_image(img[0])["width"] >= 200 and doc.extract_image(img[0])["height"] >= 120
            for p in doc for img in p.get_images(full=True)
        )
        if any(len(p.get_text().strip()) <= 80 and len(p.get_images(full=True)) >= 1 for p in doc):
            visual_brief_count += 1
        doc.close()
        assert has_large_img, f"Expected chart image >=200x120 in {entry['filename']}"
        with pdfplumber.open(str(fpath)) as pdoc:
            assert sum(len(p.extract_tables() or []) for p in pdoc.pages) >= 1

    assert visual_brief_count >= 3
    if ci_manifest_before is not None:
        assert (CORPUS_DIR / "manifest.json").read_text(encoding="utf-8") == ci_manifest_before
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k rich_corpus -v`
  - Expected: `FAIL` with `ModuleNotFoundError: No module named 'scripts.ce_demo_data.rich_corpus_builder'`

- [ ] **Step 3: Implement `rich_charts.py` and `rich_corpus_builder.py`**
  - `rich_charts.py`: define `BRAND_PALETTES` for `cloudpulse` (`#1438B8`, `#D94826`, `#F7F8FA`), `northstar` (`#123524`, `#E85D04`, `#EEF0EC`), `medvista` (`#162B49`, `#2E6F5E`, `#B8863B`, `#F5F3EE`); implement SVG builders with explicit `<rect>` background, gridlines, value labels, legend, and `svg_to_png_bytes()` using `fitz.open("svg", svg.encode("utf-8"))[0].get_pixmap(dpi=200).tobytes("png")`.
  - `rich_corpus_builder.py`: render multi-page branded PDFs using `fitz.Story` (HTML/CSS with `border="1"` ruled tables so `pdfplumber` extracts every table cleanly) + `page.insert_image()` for 200-DPI chart PNGs + brand header/footer rules; generate styled `.docx` playbooks (`python-docx`) and expanded `.md` FAQs/SOPs; include 3 unpublished executive visual briefs each having a dedicated chart-only page (`<= 80` text chars + embedded chart PNG). Write `manifest.json` inside `base_dir` and never touch `CORPUS_DIR`.

- [ ] **Step 4: Run test to verify pass**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k rich_corpus -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/scripts/ce_demo_data/rich_charts.py backend/scripts/ce_demo_data/rich_corpus_builder.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(demo): add zero-dep PyMuPDF branded charts and 24-doc multimodal corpus"`

---

### Task 5: Full-Platform Dashboard Modules Seeder

**Files:**
- Create: `backend/scripts/ce_demo_data/rich_modules.py`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: `models.GlossaryTerm`, `models.SavedAnalysis`, `models.AnalysisRun`, `models.AlertRule`, `models.AlertEvaluationRun`, `models.AlertEvent`, `models.SourceSchemaSnapshot`, `models.QualityRule`, `models.SchemaDriftEvent`, `models.SourceDependency`, `models.Dataset`, `storage_service` / `LocalStorageAdapter`, `compute_rich_summary()`.
- Produces: `seed_rich_tenant_modules(db, tenant, slug: str, user_map: Dict[str, Any], conn_map: Dict[str, Any], summary: Dict[str, Any], sqlite_paths: Dict[str, Path], storage_svc=None, data_dir: Optional[Path] = None) -> Dict[str, int]`

- [ ] **Step 1: Write the failing test in `tests/test_rich_demo_showcase.py`**

```python
def test_rich_modules_seeding_and_csv_zero_pii(isolated_app, tmp_path):
    import re
    from database import SessionLocal
    import models
    from services.storage import LocalStorageAdapter
    from scripts.ce_demo_data.rich_data import build_rich_sqlite_databases, build_rich_mongo_fixture, compute_rich_summary
    from scripts.ce_demo_data.rich_modules import seed_rich_tenant_modules

    db_dir = tmp_path / "dbs"
    sqlite_paths = build_rich_sqlite_databases(db_dir)
    mongo_path = build_rich_mongo_fixture(db_dir)
    summary = compute_rich_summary(sqlite_paths, mongo_path)
    storage = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))

    db = SessionLocal()
    try:
        tenant = models.Tenant(name="MedVista Rich Test", industry="Healthcare")
        db.add(tenant)
        db.flush()
        admin = models.User(tenant_id=tenant.id, email="admin@mvtest.io", hashed_password="x", role="Admin", is_verified=True)
        db.add(admin)
        db.flush()
        conn = models.DatabaseConnection(tenant_id=tenant.id, name="medvista_clinical_ops", db_type="sqlite", database=str(sqlite_paths["medvista_clinical_ops"]), status="active")
        db.add(conn)
        db.flush()

        counts = seed_rich_tenant_modules(
            db, tenant, "medvista",
            user_map={"admin@mvtest.io": admin},
            conn_map={"medvista_clinical_ops": conn},
            summary=summary, sqlite_paths=sqlite_paths,
            storage_svc=storage, data_dir=tmp_path,
        )
        db.commit()
        assert counts["glossary_terms"] >= 6
        assert counts["saved_analyses"] == 3
        assert counts["alert_rules"] == 3
        assert counts["alert_events"] >= 1
        assert counts["schema_snapshots"] >= 2
        assert counts["quality_rules"] == 3
        assert counts["drift_events"] >= 1
        assert counts["datasets"] == 1

        ds = db.query(models.Dataset).filter(models.Dataset.tenant_id == tenant.id).first()
        assert ds is not None and ds.row_count >= 350
        csv_text = storage.open_dataset_path(ds.file_path)
        with open(csv_text, "r", encoding="utf-8") as fh:
            raw_csv = fh.read()
        assert not re.search(r"\b\d{3}-\d{2}-\d{4}\b", raw_csv)
        assert not re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw_csv)
    finally:
        db.close()
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k rich_modules -v`
  - Expected: `FAIL` with `ModuleNotFoundError: No module named 'scripts.ce_demo_data.rich_modules'`

- [ ] **Step 3: Implement `backend/scripts/ce_demo_data/rich_modules.py`**
  - Seed per tenant using deterministic `random.Random(20261207)`:
    - `GlossaryTerm` (6–8 approved terms per tenant with dialect-aware `sql_expression`, avoiding duplicates against existing tenant glossary terms).
    - `SavedAnalysis` (3 shared analyses per tenant) + 2 completed `AnalysisRun` rows each.
    - `AlertRule` (3 active rules per tenant linked to `GlossaryTerm` + `DatabaseConnection`) + 2 `AlertEvaluationRun`s each + 1–2 triggered `AlertEvent`s reflecting the Q3 anomaly.
    - `SourceSchemaSnapshot` (`v1` + `v2` per relational `DatabaseConnection`), `QualityRule` (3 per tenant), `SchemaDriftEvent` (1 open/acknowledged event per tenant), `SourceDependency` (linking glossary/analyses to tables).
    - `Dataset` (~400-row CSV per tenant written to a temp file and persisted via `storage_svc.store_dataset_file(...)`; `medvista_denial_risk_deidentified_2026.csv` strictly de-identified with zero SSN, email, phone, or street address columns/values).

- [ ] **Step 4: Run test to verify pass**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k rich_modules -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/scripts/ce_demo_data/rich_modules.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(demo): add dashboard module seeders and de-identified AutoML CSVs"`

---

### Task 6: Seeder CLI (`--profile rich`, `--enable-vision`, `chunk_extracted_content`, `_purge_tenant`, `verify_enterprise_tenants`)

**Files:**
- Modify: `backend/scripts/seed_enterprise_tenants.py`
- Test: `tests/test_rich_demo_showcase.py`

**Interfaces:**
- Consumes: `build_rich_sqlite_databases`, `build_rich_mongo_fixture`, `compute_rich_summary` (Task 3); `build_rich_corpus`, `RICH_CORPUS_DIR` (Task 4); `seed_rich_tenant_modules` (Task 5); `extract_pdf_split_router` (Task 2); `has_any_vision_key` (Task 1); `SemanticHierarchicalChunker.chunk_extracted_content()`.
- Produces:
  - `seed_enterprise_tenants(..., profile: Optional[str] = None, enable_vision: Optional[bool] = None) -> Dict[str, Any]`
  - `verify_enterprise_tenants(db, profile: str = "ci") -> Dict[str, Any]`
  - Updated `_purge_tenant()` & CLI `--profile {ci,rich}` and `--enable-vision` / `--no-vision`

- [ ] **Step 1: Write the failing end-to-end seeder tests in `tests/test_rich_demo_showcase.py`**

```python
def test_seed_enterprise_tenants_rich_profile_and_reset_purge(isolated_app, tmp_path, monkeypatch):
    from database import SessionLocal
    import models
    from scripts.seed_enterprise_tenants import seed_enterprise_tenants, verify_enterprise_tenants

    # Mock storage_service dataset path into tmp_path
    from services.storage import LocalStorageAdapter
    local_store = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))
    monkeypatch.setattr("services.storage.get_storage_service", lambda: local_store)
    monkeypatch.setattr("services.storage.storage_service", local_store)

    res = seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )
    assert res["profile"] == "rich"
    assert res["tenants"]["cloudpulse"]["document_count"] == 8
    assert res["tenants"]["northstar"]["document_count"] == 8
    assert res["tenants"]["medvista"]["document_count"] == 8

    db = SessionLocal()
    try:
        v = verify_enterprise_tenants(db, profile="rich")
        assert v["ok"] is True, v["errors"]
        # Table chunks are persisted via chunk_extracted_content
        assert db.query(models.DocumentChunk).filter(models.DocumentChunk.content_type == "table").count() > 0
        # PII columns never store sample_data
        pii_cols = db.query(models.ColumnMetadata).filter(models.ColumnMetadata.is_pii == True).all()
        assert len(pii_cols) > 0
        assert all(not c.sample_data for c in pii_cols)
    finally:
        db.close()

    # Re-run with --reset to verify child-first _purge_tenant() has zero FK errors
    res2 = seed_enterprise_tenants(
        mode="local",
        profile="rich",
        reset=True,
        data_dir=tmp_path / "data",
        vector_store_dir=str(tmp_path / "vs"),
        skip_embeddings=True,
        enable_vision=False,
    )
    assert res2["tenants"]["medvista"]["document_count"] == 8
```

- [ ] **Step 2: Run test to verify it fails**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py -k rich_profile -v`
  - Expected: `FAIL` with `TypeError: seed_enterprise_tenants() got an unexpected keyword argument 'profile'`

- [ ] **Step 3: Update `backend/scripts/seed_enterprise_tenants.py`**
  - Add `profile: Optional[str] = None` (default `"rich"` when `mode == "prod-cloud"`, `"ci"` otherwise) and `enable_vision: Optional[bool] = None` (default `True` when `mode == "prod-cloud"` and `has_any_vision_key()`, `False` otherwise).
  - Update `_extract_document_text(file_path, file_type, enable_vision=False)` to return `(extracted_obj, full_text, total_pages, tbl_cnt, img_cnt)` (keeping backward compatibility if needed, or calling `extract_pdf_split_router(str(file_path), enable_vision=enable_vision)`).
  - When `enable_vision=True` in `profile == "rich"`, run PDF extraction across the 3 unpublished executive visual briefs first using `ThreadPoolExecutor(max_workers=3)` bounded by `MAX_SEED_VISION_CALLS = int(os.getenv("MAX_SEED_VISION_CALLS", "6"))`, falling back to `enable_vision=False` once the budget is reached.
  - Replace `chunker.chunk_raw_text(...)` with `chunker.chunk_extracted_content(extracted_content=extracted, document_id=doc_row.id, document_name=doc_meta["filename"])` so `"table"` and `"image"` chunks are persisted in `DocumentChunk` and indexed in FAISS/BM25.
  - When `profile == "rich"`, invoke `compute_rich_summary(...)` and `seed_rich_tenant_modules(...)` per tenant, and pass `profile` into `verify_enterprise_tenants(db, profile=profile)`.
  - Update `_purge_tenant()` to delete in child-first FK order: `AlertEvent`, `AlertEvaluationRun`, `AlertRule`, `AnalysisRun`, `AnalysisSchedule`, `SavedAnalysis`, `SourceDependency`, `SchemaDriftEvent`, `QualityRule`, `SourceSchemaSnapshot`, `Dataset` before existing deletions.
  - Add `--profile {ci,rich}` and `--enable-vision` / `--no-vision` CLI args in `main()`.

- [ ] **Step 4: Run rich seeder + existing CI seeder tests**
  - Run: `python -m pytest tests/test_rich_demo_showcase.py tests/test_ce0_enterprise_seed.py tests/test_prod_demo_seeding.py -v`
  - Expected: `PASS`

- [ ] **Step 5: Commit**
  - `git add backend/scripts/seed_enterprise_tenants.py tests/test_rich_demo_showcase.py`
  - `git commit -m "feat(demo): add --profile rich, chunk_extracted_content, and dashboard module seeding"`

---

### Task 7: Demo Website Showcase Prompts, Runbook & Full Regression Verification

**Files:**
- Modify: `demo-sites/cloudpulse/src/App.tsx`
- Modify: `demo-sites/northstar/src/App.tsx`
- Modify: `demo-sites/medvista/src/App.tsx`
- Modify: `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`

**Interfaces:**
- Consumes: rich schema narratives, chart PDF titles, and CLI flags from Tasks 3–6.
- Produces: updated `DEMO_PROMPTS` in all 3 `demo-sites/*` apps and updated production seeding runbook + showcase query script.

- [ ] **Step 1: Update `DEMO_PROMPTS` in `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx`**
  - Include 4 curated prompts per site covering: (1) complex SQL/1:N aggregation, (2) MongoDB `$unwind` or multi-table enum/join query, (3) multimodal chart/table RAG question referencing the new benchmark/guide PDFs, and (4) RBAC/PII or unpublished-doc boundary verification.

- [ ] **Step 2: Update `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`**
  - Document `--profile rich` (default for `prod-cloud`), `--profile ci`, `--enable-vision` / `--no-vision`, Vision env vars (`VISION_PROVIDER_ORDER`, `GROQ_VISION_MODEL`, `OPENROUTER_VISION_MODEL`, `VISION_REQUEST_TIMEOUT`, `MAX_VISION_FIGURES_PER_DOC`, `MAX_SEED_VISION_CALLS`), and a **Complex Query Showcase Script** for live demos.

- [ ] **Step 3: Run full backend, CI-offline, frontend, demo-sites, and Trail verification**
  - `python -m pytest tests/test_rich_demo_showcase.py tests/test_prod_demo_seeding.py tests/test_nr0_regressions.py -v`
  - `python -m pytest tests/test_ce*.py -q`
  - `python backend/scripts/run_core_evals.py --tier ci-offline`
  - `cmd.exe /c "npm run typecheck && npm test && npm run build"`
  - `cmd.exe /c "cd demo-sites/cloudpulse && npm run build && cd ../northstar && npm run build && cd ../medvista && npm run build"`
  - `trail.cmd check`
  - Expected: all suites exit `0`, zero TypeScript/build errors, `trail.cmd check` reports no conflicts.

- [ ] **Step 4: Commit**
  - `git add demo-sites/cloudpulse/src/App.tsx demo-sites/northstar/src/App.tsx demo-sites/medvista/src/App.tsx docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`
  - `git commit -m "docs(demo): align demo-site showcase prompts and prod seeding runbook"`
