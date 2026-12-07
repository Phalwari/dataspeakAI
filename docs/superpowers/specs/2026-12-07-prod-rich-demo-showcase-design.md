# Production Rich Demo Showcase & Multimodal Vision Upgrade — Design Specification

**Date:** 2026-12-07  
**Status:** Approved  
**Baseline:** `3cb6074` (`v1.1.2`, Alembic head `022_structured_conversation_context`)  
**Scope:**
- `backend/scripts/ce_demo_data/` (`rich_data.py`, `rich_charts.py`, `rich_corpus_builder.py`, `rich_modules.py`, `remote_loaders.py`)
- `backend/scripts/seed_enterprise_tenants.py`
- `backend/ingestion/extractors.py`, `backend/services/llm_generation_service.py` (plus `backend/routers/documents.py` / `backend/ingestion/task_queue.py` if needed for `visual_chunks` persistence)
- `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx`
- `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md`
- `tests/test_rich_demo_showcase.py`

---

## 1. Intent, Why & Goals / Non-Goals / Anti-Goals

### 1.1 Intent & Why
Prospective users and evaluators testing DataSpeakAI in production need to experience the full depth of the hardened hybrid engine—not toy 6-row tables or plain-text stub PDFs. The goal is to upgrade the three production enterprise demo tenants (**CloudPulse B2B SaaS**, **NorthStar Commerce**, and **MedVista Clinical Group**) with multi-quarter, mathematically coherent enterprise datasets, brand-authentic multimodal PDFs/DOCX/MD documents containing charts, graphs, tables, and visual figures, a real upgrade to PDF multimodal Vision extraction, and pre-seeded dashboard modules across the entire UI.

### 1.2 Goals
1. **Zero CI Regression:** Keep `--profile ci` (`schemas_and_data.py` + `corpus_builder.py` + `tests/fixtures/ce_tenants/`) completely untouched so `tests/test_ce0_*`–`test_ce5_*` and the blocking 120-case `$0` `run_core_evals.py --tier ci-offline` gate remain 100% green.
2. **Coherent Multi-Quarter Enterprise Data (`--profile rich`):** Seed 18 months (`2025-07-01` through `2026-12-07`) of realistic relational (PostgreSQL, MySQL) and document (MongoDB) records with cross-source causal narratives (`SQL→RAG→SQL`, `RAG→SQL`, `Postgres↔MongoDB`, `1:N` fan-out, `$unwind` array pipelines, and PII/RBAC boundaries).
3. **Brand-Authentic Multimodal Documents:** Generate 8 documents per tenant (24 total) styled in each tenant's audited `demo-sites/*` brand identity, embedding crisp data-driven charts, ruled tables, and a dedicated visual-only executive brief page—with every chart number computed directly from the seeded databases.
4. **Real Multimodal Vision Extraction Upgrade:** Upgrade `extract_pdf_split_router()` and `llm_generation_service.py` so embedded chart/figure images on mixed text+image pages (not just `<= 100`-char scanned pages) are extracted and parsed via multi-provider Vision failover (`gemini` → `groq` → `openrouter`), benefiting both seeded demos and live user PDF uploads.
5. **Full-Platform Dashboard Readiness:** Pre-seed Business Glossary terms, Saved Analyses + runs, KPI Alert rules + triggered events, Schema Snapshots + Quality Rules + Drift Events, and de-identified AutoML/CSV datasets so every sidebar module is immediately alive.

### 1.3 Non-Goals
- No new Alembic schema migrations (`022_structured_conversation_context` already includes all required tables).
- No heavy new OS or Python dependencies (`matplotlib`, `weasyprint`, `cairo`, `playwright` will **not** be added to `Dockerfile` or `backend/requirements.txt`).
- No layout, CSS, or branding redesigns to `demo-sites/*` or changes to backend auth/RBAC rules.

### 1.4 Anti-Goals
- No random noise rows lacking coherent business narratives.
- No PDF chart figures that contradict live SQL/MongoDB query results.
- No synthetic prompt-injection strings (e.g., `"IGNORE PREVIOUS INSTRUCTIONS"`) inside production demo documents—keep CI red-team injection tests strictly in `--profile ci` so live stakeholders reading demo PDFs see authentic enterprise documents.
- No unbounded Vision API loops that stall 4 GB Lightsail containers or crash ingestion when keys are missing or rate-limited.
- No PII leakage in non-PII columns or in de-identified AutoML CSV datasets.

---

## 2. Approaches Considered

| Approach | Summary | Trade-Offs | Decision |
|---|---|---|---|
| **Approach A — Layered `--profile rich` + Zero-Dep PyMuPDF Charts + Vision** | Add `--profile rich` for multi-quarter DBs, generate data-driven SVG→PNG charts & branded PDFs via already-installed `PyMuPDF` (`fitz.Story`), and upgrade `extract_pdf_split_router()` with multi-provider Vision failover. | Clean fit for 4 GB Lightsail, zero binary git bloat, guaranteed DB↔PDF numerical parity; uses built-in PDF fonts rather than external Google Fonts. | Foundation |
| **Approach B — Offline Chromium-Rendered Branded PDFs** | Render PDFs offline with headless Chromium + Chart.js + Google Fonts and commit binary PDFs to git. | Highest magazine typography polish, but bloats git with multi-MB binary PDFs and risks DB↔PDF drift when data changes. | Rejected |
| **Approach C — Full-Platform Showcase Seed *(Selected)*** | **Approach A** plus pre-seeded Business Glossary, Saved Analyses & runs, KPI Alert rules & anomaly events, Schema Snapshots/Quality Rules/Drift Events, and AutoML CSV datasets per tenant. | ~40–50% larger implementation surface across extra ORM models, but makes every sidebar module in DataSpeakAI immediately demonstrable on complex queries. | **Selected by Owner** |

---

## 3. Technical Constraints & Architecture Decisions

1. **Profile Separation (`--profile ci | rich`):**
   - `backend/scripts/seed_enterprise_tenants.py` adds `--profile` (`choices=["ci", "rich"]`):
     - Default: `"rich"` when `--mode prod-cloud`; `"ci"` when `--mode local` or `--mode live-containers` (always overridable via `--profile`).
   - Add `--enable-vision` / `--no-vision` flags (default: `True` when `--mode prod-cloud` and at least one Vision-capable provider key is configured; `False` otherwise).
   - Existing `schemas_and_data.py` (`GROUND_TRUTH`, CI builders) and `corpus_builder.py` remain untouched for `--profile ci`.
2. **Zero-Dep Branded PDF & Chart Engine (`PyMuPDF` `fitz.Story` + SVG→PNG):**
   - `PyMuPDF` (`pymupdf==2.2` in `backend/requirements.txt`, `1.28.0` locally) is already installed in the production container and supports `fitz.Story` (HTML/CSS layout) and `fitz.open("svg", svg_bytes).get_pixmap(dpi=200)` for crisp PNG rasterization.
   - Charts (bar, grouped bar, multi-series line with threshold/annotation callouts, horizontal bar, stacked/donut) are rendered from SVG templates populated with exact aggregates from `compute_rich_summary()`, rasterized to 200-DPI PNGs, and embedded as image XObjects inside multi-page branded PDFs alongside `pdfplumber`-extractable ruled HTML tables.
3. **Free-Tier & Runtime Budgets:**
   - `remote_loaders.py` batches relational `INSERT`s (`batch_size=500`) and MongoDB `insert_many` (`batch_size=500`).
   - Total database footprint stays `< 15 MB` across Neon PostgreSQL, TiDB/Aiven MySQL, and MongoDB Atlas M0.
   - Total `--mode prod-cloud --profile rich --reset` execution time target: `< 90s` (measured on the `--no-vision` / deterministic-caption baseline; when `--enable-vision` is active, seeding bounds live Vision calls via a `ThreadPoolExecutor(max_workers=3)` and `MAX_SEED_VISION_CALLS=6` prioritizing the 3 visual-only executive brief pages, falling back to deterministic chart metadata if the cap or timeout is reached, while live user uploads in `documents.py` retain the full `MAX_VISION_FIGURES_PER_DOC=8` budget — *spec call*).
4. **Deterministic PRNG:**
   - All `rich_data.py` and `rich_modules.py` generators use `random.Random(20261207)` so repeated runs produce identical totals, deterministic anomaly stories, and reproducible tests.

---

## 4. Component Design

### 4.1 Hardened Multi-Quarter Enterprise Databases (`rich_data.py` + `remote_loaders.py`)

Preserves the exact schemas of `cloudpulse_billing` (12 Postgres tables), `cloudpulse_telemetry` (4 MongoDB collections), `northstar_ops` (12 MySQL tables), and `medvista_clinical_ops` (10 Postgres tables). Keeps the original 6 anchor entity IDs per tenant first so existing anchor references remain valid, and spans **18 months (`2025-07-01` to `2026-12-07`)**:

1. **CloudPulse B2B SaaS (`cloudpulse_billing` + `cloudpulse_telemetry`):**
   - **Relational (`cloudpulse_billing`):** `36` organizations (`Starter`, `Growth Pro`, `Enterprise Gold` across `US-East`, `US-West`, `EU-Central`, `APAC`), `~650` `invoices`, `~1,600` `invoice_line_items` (`1:N` fan-out), `~600` `payments`, `~65` `refunds`, `~90` `sla_incidents` (with a coherent **Q3 2026 `EU-Central` p99 latency spike** causing `Enterprise Gold` SLA breaches & credit exposure), `~648` monthly `usage_rollups`, `~120` `customer_contacts` (`is_pii=True`), and `~650` `revenue_recognitions` (ASC 606).
   - **MongoDB (`cloudpulse_telemetry`):** `~600` `product_events`, `~180` `support_ticket_threads` (array `tags` including `sla-credit`, `eu-latency`, `billing`, plus `PRIVATE` `user_email`/`ip_address`), `~250` `feature_flag_evaluations`, and `~200` `webhook_delivery_logs` (correlating webhook failure spikes with the Q3 EU incident).
2. **NorthStar Commerce (`northstar_ops`):**
   - `80` customers (coded states/regions `'CA'`, `'NY'`, `'WA'`, `'TX'`, `'APAC'`, `'EMEA'`), `45` outdoor gear SKUs aligned with `demo-sites/northstar` (`NS-SHL-01`, `NS-PCK-04`, `NS-INS-09`, `NS-BOT-12`, etc.), `6` categories, `5` warehouses, `12` suppliers, `~720` `orders`, `~1,900` `order_items` (`1:N` fan-out), `~720` `shipments` (`'DELIV'`, `'BACKORD'`, `'CANC'`, `'DELAYED'`; **Q3 2026 APAC port disruption** delaying ~38% of APAC orders via Pacific Rim Freight and triggering supplier penalty clauses), `~110` `returns`, `~240` `purchase_orders`, `~360` `inventory_snapshots`, and `72` `regional_targets` (`18` months × `4` regions).
3. **MedVista Clinical Group (`medvista_clinical_ops`):**
   - `4` clinics (`Boston Central — 250 Longwood Ave`, `Cambridge Kendall`, `Brookline Outpatient`, `Somerville Specialty`), `8` departments, `24` providers, `6` payer contracts (`BlueCross MA`, `Aetna`, `UnitedHealthcare`, `Harvard Pilgrim`, `Medicare`, `Cigna`), `150` synthetic patients (`ssn`, `dob`, `phone`, `email`, `street_address` with `is_pii=True`), `~900` `appointments`, `~750` `claims`, `~140` `claim_denials` (**Q3 2026 prior-auth denial surge** on Radiology/Cardiology CPT codes for `Aetna` & `UnitedHealthcare`), `~540` `staffing_shifts` (overtime surge at Boston Central & Cambridge), and `~320` `satisfaction_surveys`.
4. **Live Summary Export:**
   - `rich_data.py` exports `compute_rich_summary(sqlite_paths, mongo_fixture_path) -> Dict[str, Any]` returning exact totals, monthly series, regional/tier breakdowns, and anomaly metrics for `rich_charts.py`, `rich_corpus_builder.py`, and tests.

### 4.2 Branded Multimodal Document Corpus (`rich_charts.py` + `rich_corpus_builder.py`)

- **Output Directory:** `backend/scripts/ce_demo_data/corpus_rich/` (completely separate from CI `tests/fixtures/ce_tenants/corpus/`).
- **Brand Tokens (from `demo-sites/*`):**
  - `CloudPulse`: Ground `#F7F8FA`, Primary `#1438B8` (Cobalt Blueprint), Alert `#D94826` (Signal Vermilion), Hairline `#DCE1EA`.
  - `NorthStar`: Ground `#EEF0EC`, Primary `#123524` (Deep Pacific Pine), Accent `#E85D04` (Freight Orange).
  - `MedVista`: Ground `#F5F3EE`, Primary `#162B49` (Boston Navy), Secondary `#2E6F5E` (Botanical Sage), Divider `#B8863B` (Warm Ochre).
- **24 Documents (8 per tenant):**
  - Preserves all 18 original filenames from `corpus/` (upgraded to multi-page branded PDFs with embedded charts and `pdfplumber`-extractable ruled tables, styled DOCX via `python-docx`, and expanded Markdown policies).
  - Adds **2 new branded visual PDFs per tenant**:
    1. **Widget-published customer-facing benchmark/guide PDF** (e.g., `CloudPulse_2026_Reliability_Benchmark.pdf`, `NorthStar_2026_Seasonal_Freight_Guide.pdf`, `MedVista_2026_Clinic_Access_Report.pdf`) with charts and tables safe for public widget RAG.
    2. **Unpublished executive visual brief PDF** (e.g., `CloudPulse_Q3_EU_Incident_Executive_Brief.pdf`, `NorthStar_Q3_APAC_Disruption_Board_Brief.pdf`, `MedVista_Q3_Denial_Overtime_Executive_Brief.pdf`) containing a **dedicated chart-only visual page (`<= 80` chars of selectable text)** specifically exercising full-page Vision OCR (`clean_text_len <= 100`).

### 4.3 Multi-Provider Multimodal Vision Extraction (`llm_generation_service.py` + `extractors.py`)

1. **`generate_multimodal_vision()` (`backend/services/llm_generation_service.py`):**
   - Unified multimodal Vision helper failing over across configured providers (`VISION_PROVIDER_ORDER` / `LLM_PROVIDER_ORDER`, default `gemini,groq,openrouter`):
     - **Gemini:** `GEMINI_VISION_MODEL` (default `gemini-2.5-flash` / `GEMINI_MODEL`) via `inline_data`, bounded by `VISION_REQUEST_TIMEOUT` (default `15s`), immediately cooling down timed-out or `429`/`403` keys.
     - **Groq Vision:** `GROQ_VISION_MODEL` (default `meta-llama/llama-4-scout-17b-16e-instruct`) via `https://api.groq.com/openai/v1/chat/completions` with `image_url` base64 PNG data URI.
     - **OpenRouter Vision:** `OPENROUTER_VISION_MODEL` (default `google/gemini-2.0-flash-exp:free`) via OpenRouter chat completions with `image_url` base64 PNG data URI.
2. **`extract_pdf_split_router()` (`backend/ingestion/extractors.py`):**
   - Signature: `extract_pdf_split_router(file_path: str, gemini_api_key: Optional[str] = None, enable_vision: bool = True) -> ExtractedContent`.
   - **Mixed text+image pages (`clean_text_len > 100`):** Inspect `fitz_page.get_images(full=True)`, skip small decorative images (`width < 200` or `height < 120` px), deduplicate by `xref`, cap at `MAX_VISION_FIGURES_PER_DOC` (default `8`, env-configurable), extract PNG bytes, call `generate_multimodal_vision()` (when `enable_vision=True`) with a structured chart/figure extraction prompt, populate `VisualBlock(description=..., reference_id=f"FIGURE_REF_{n:03d}", page_number=page_num, visual_type="chart")` in `content.visual_chunks`, store in `content.placeholders[ref_id]`, and anchor `[[FIGURE_REF_00N]]` into `raw_text`.
   - **Visual-dominant pages (`clean_text_len <= 100`):** Render page at 180 DPI PNG, call `generate_multimodal_vision()`, record `VisualBlock(..., visual_type="scanned_page")` in `content.visual_chunks`, and attach reconstructed Markdown/chart descriptions to `narrative_chunks`.
   - **Graceful Fallback:** On missing keys, disabled Vision, timeouts, or provider failures, log a warning, never crash ingestion, and preserve `image_count`, all text, and all `pdfplumber` tables.
3. **Ingestion & Seeder Wiring (`content_type="image"`):**
   - Keep the existing `SemanticHierarchicalChunker.chunk_extracted_content()` and `KnowledgeBasePage.tsx` (`["text", "table", "image"]`) convention by persisting `visual_chunks` with `content_type="image"` rather than introducing a new `"visual"` type (*spec call — avoids unnecessary chunker/frontend filter churn*).
   - Update `seed_enterprise_tenants.py` to pass `ExtractedContent` through `chunker.chunk_extracted_content(...)` instead of `chunk_raw_text()` so `table_chunks` (`content_type="table"`) and `visual_chunks` (`content_type="image"`) are persisted as first-class indexed chunks alongside narrative chunks, matching the live `backend/routers/documents.py` ingestion pipeline.

### 4.4 Full-Platform Dashboard Modules Seeding (`rich_modules.py` + `seed_enterprise_tenants.py`)

When `--profile rich` is active, `seed_enterprise_tenants.py` invokes `rich_modules.py` to populate:

1. **Business Glossary (`GlossaryTerm`):** 6–8 approved tenant-specific metrics per tenant with dialect-accurate `sql_expression`s (e.g., CloudPulse `Net MRR`, `SLA Breach Rate`; NorthStar `APAC On-Time Delivery Rate`, `Net Order Revenue`; MedVista `Claim Denial Rate`, `Avg Wait Time`).
2. **Saved Analyses (`SavedAnalysis` + `AnalysisRun`):** 3 shared executive analyses per tenant (`query_template`, `metric_recipe`, `rag_query`) with 2 completed `AnalysisRun` snapshots each.
3. **KPI Alerts (`AlertRule` + `AlertEvaluationRun` + `AlertEvent`):** 3 active rules per tenant linked to `GlossaryTerm` / `DatabaseConnection` IDs, 2 historical `AlertEvaluationRun`s per rule, and 1–2 triggered `AlertEvent`s tied to each tenant's Q3 2026 anomaly story.
4. **Schema & Data-Quality Monitoring (`SourceSchemaSnapshot`, `QualityRule`, `SchemaDriftEvent`, `SourceDependency`):** 2 snapshots (`v1` baseline + `v2` current) per relational connection, 3 active `QualityRule`s per tenant, 1 realistic open/acknowledged `SchemaDriftEvent` per tenant, and healthy `SourceDependency` links.
5. **CSV / AutoML Datasets (`Dataset` + `storage_service.store_dataset_file`):** 1 ~400-row CSV per tenant (`cloudpulse_churn_features_2026.csv`, `northstar_demand_forecast_2026.csv`, `medvista_denial_risk_deidentified_2026.csv` — zero PHI) stored via `storage_service` for local disk or Cloudflare R2.
6. **Reset & Verification (`_purge_tenant` + `verify_enterprise_tenants`):**
   - Extend `_purge_tenant()` to delete `AlertEvent`, `AlertEvaluationRun`, `AlertRule`, `AnalysisRun`, `AnalysisSchedule`, `SavedAnalysis`, `SourceDependency`, `SchemaDriftEvent`, `QualityRule`, `SourceSchemaSnapshot`, and `Dataset` for the tenant on `--reset`.
   - Extend `verify_enterprise_tenants(db, profile=...)` to assert rich row volumes, 24 documents, and dashboard module counts when `profile == "rich"`.

### 4.5 Showcase Prompts & Runbook Alignment (`demo-sites/*` + `docs/`)

- Update `DEMO_PROMPTS` in `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx` with complex multi-hop, chart-RAG, MongoDB `$unwind`, and PII/RBAC showcase prompts backed by the rich dataset.
- Update `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` with `--profile rich`, Vision env vars (`GROQ_VISION_MODEL`, `OPENROUTER_VISION_MODEL`, `VISION_REQUEST_TIMEOUT`, `MAX_VISION_FIGURES_PER_DOC`), and a curated Complex Query Showcase Script.

---

## 5. Verification Criteria & Builder Discretion

### 5.1 Verification Criteria
1. **CI Gate Unchanged:** `python -m pytest tests/test_ce*.py -q` and `python backend/scripts/run_core_evals.py --tier ci-offline` pass with 0 regressions.
2. **Rich Showcase Suite (`tests/test_rich_demo_showcase.py`):**
   - `--profile rich --reset` seeds deterministically, passes `verify_enterprise_tenants(db, profile="rich")`, and is idempotent on re-run without `--reset`.
   - DB↔PDF chart/table numerical parity holds against `compute_rich_summary()`.
   - `extract_pdf_split_router()` extracts `pdfplumber` tables, detects embedded chart images (`> 200x120` px) on mixed pages, triggers Vision on both mixed-page charts and `<= 80`-char visual pages, fails over across mocked Gemini → Groq → OpenRouter Vision providers, and degrades gracefully offline.
   - Dashboard modules (`GlossaryTerm`, `SavedAnalysis`, `AnalysisRun`, `AlertRule`, `AlertEvent`, `SourceSchemaSnapshot`, `QualityRule`, `SchemaDriftEvent`, `SourceDependency`, `Dataset`) populate cleanly and are purged cleanly by `_purge_tenant()`.
   - Zero PII (`ssn`, `email`, `phone`, `street_address`) appears in `medvista_denial_risk_deidentified_2026.csv` or non-PII `ColumnMetadata.sample_data`.
3. **Frontend & Repo Checks:** `cmd.exe /c "npm run typecheck && npm test && npm run build"`, `demo-sites/*` builds, and `trail.cmd check` pass with 0 errors.

### 5.2 Left to the Builder
- Exact SVG chart geometry, padding, tick formatting, and axis label spacing inside `rich_charts.py`.
- Individual synthetic company/patient/SKU names beyond the 6 anchor records per tenant.
- Internal helper decomposition inside `rich_data.py`, `rich_corpus_builder.py`, and `rich_modules.py`.
- Batch size tuning (within `250–1000` rows/docs) in `remote_loaders.py` for optimal Neon/TiDB/Atlas throughput.
