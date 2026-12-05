# Phase CE-0 Design — 3-Tenant Enterprise Testbed, `EngineTrace` Telemetry & Golden Benchmark v2

**Date:** 2026-12-05  
**Release / Phase:** Release `CE1` / Phase `CE-0` ([Core Hybrid Engine Hardening Pathway](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_from_main_branch/docs/core_engine_hardening_pathway.md))  
**Task Tracker:** [todo.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_from_main_branch/todo.md) (`CE-0.1-A` & `CE-0.1-B`, 9 tasks)  
**Baseline Revision:** `e14d550` (synced with `main`, Alembic head `022_structured_conversation_context`)  
**Status:** Draft for Owner Approval

---

## 1. Intent & Why

DataSpeakAI's `NR1`–`NR3` foundation (multi-tenant auth/RBAC, widget isolation, S3/R2 durability, billing, and cloud cutover) is complete. Before hardening the **Core Hybrid Engine** (`CE-1` through `CE-5`), we need a reproducible, multi-tenant ground-truth environment and per-request observability so every subsequent optimization and guardrail change is measured against objective *before/after* numbers rather than ad-hoc demos.

Phase `CE-0` establishes:
1. **A realistic 3-tenant enterprise testbed** (`CloudPulse B2B SaaS`, `NorthStar Commerce`, `MedVista Clinical Group`) spanning PostgreSQL, MySQL/MariaDB, MongoDB, and multi-format RAG corpora.
2. **Structured `EngineTrace` telemetry** persisted on every Dashboard and Widget chat completion.
3. **A 120-case Golden Benchmark v2** (`tests/fixtures/ce_benchmark_v2.json`) and **recorded pre-hardening baseline** (`docs/reports/ce0_baseline_benchmark.md`).

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Fast, idempotent local seed:** `python backend/scripts/seed_enterprise_tenants.py --mode local --reset` completes in `< 15s` with zero external container or network dependencies.
- **Live-container parity:** `--mode live-containers` targets real `postgres:16`, `mariadb:11`, `mongo:7`, `redis:7`, and `minio` services defined under a dedicated `enterprise-testbed` Docker Compose profile.
- **18+ multi-format RAG corpus:** Real `.pdf` (including multi-page tables), `.docx`, and `.md` documents (6+ per tenant) with explicit widget-published vs. unpublished manifests and embedded indirect prompt-injection test fixtures.
- **Typed `EngineTrace` telemetry:** Persisted into `Message.metadata_json["engine_trace"]` across all Dashboard (sync, SSE stream, clarify) and Widget (sync, SSE stream) completion paths.
- **120-case Golden Benchmark v2 & dual-mode baseline:** Deterministic `$0` offline baseline (`--mode offline`) plus an optional `--mode live-llm` pass using configured Gemini/OpenRouter keys, both recorded in `docs/reports/ce0_baseline_benchmark.md`.

### Non-Goals
- No core engine hardening fixes yet (catalog pruning, Mongo repair loop, contextual headers, ReAct loop, PII egress shield, and Dual Output Verifier belong to `CE-1`–`CE-5`).
- No Alembic migration (reuses existing `Message.metadata_json` JSON column).
- No autonomous write access (`INSERT`/`UPDATE`/`DELETE`/`DDL`) to customer databases.

### Anti-Goals
- Never persist raw PII, credentials, or secrets inside `EngineTrace`, `AuditLog`, or console logs.
- Never allow the local `localmongo://` dev/test adapter to run when `ENVIRONMENT=production`.
- Never pass `init_command: SET SESSION MAX_EXECUTION_TIME=6000` in `pymysql` `connect_args` for MariaDB connections.
- Never import `services.crypto_service` before calling `load_dotenv("backend/.env")` in standalone seed scripts.

---

## 3. Approaches Considered & Selected

### Approach 1 — Zero-Extra-Dependency Local Adapters + Dual-Mode Seed & Baseline (Selected)
- **Relational DBs (`--mode local`):** Deterministic SQLite databases per tenant (`cloudpulse_billing`, `northstar_ops`, `medvista_clinical_ops`) generated locally with known ground-truth aggregates, coded enums, `1:N` fan-out traps, and `is_pii=True` columns.
- **MongoDB (`--mode local`):** Lightweight stdlib JSON-backed in-memory MongoDB adapter (`localmongo://<path>/<db>`) hooked into `backend/services/mongo_query.py:open_database()` strictly gated behind `ENVIRONMENT != "production"`, supporting `list_collection_names()`, `find()`, `count_documents()`, and `aggregate()` (`$match`, `$group`, `$sort`, `$limit`, `$project`, `$count`, `$unwind`). `--mode live-containers` connects to real `mongo:7` via `pymongo.MongoClient`.
- **Corpus Generation & `.docx` Extraction:** Multi-page `.pdf` generation via installed `PyMuPDF` (`fitz`), stdlib OOXML `zipfile` `.docx` generation, and a stdlib `zipfile` + `xml.etree.ElementTree` fallback inside `backend/ingestion/extractors.py:extract_docx()` when `python-docx` is absent.
- **Baseline Runner:** Supports both `--mode offline` (`$0` deterministic CI) and `--mode live-llm` (optional live Gemini/OpenRouter pass).
- **Trade-off:** ~120 lines of stdlib adapter code for `localmongo://` and `.docx` fallback, in exchange for zero `pip install` friction in CI or fresh worktrees and guaranteed `< 15s` offline execution.

### Approach 2 — Add `mongomock` + `python-docx` Dependencies (Rejected)
- Uses `mongomock` and `python-docx` as dev/test dependencies instead of stdlib adapters.
- **Trade-off:** Less custom adapter code, but requires installing extra packages in every CI runner and fresh worktree before `CE-0` tests or seeds can run.

---

## 4. Component Design (9 Tasks Mapped to `CE-0.1-A` & `CE-0.1-B`)

### Milestone `CE-0.1` — Multi-Tenant Testbed & Baseline Telemetry

#### Sprint `CE-0.1-A` — Dual-Mode 3-Tenant Enterprise Seed

1. **`CE-0.1-A-T01` — Deterministic 3-Tenant Schema & Data Generators (`tests/fixtures/ce_tenants/`)**
   - `tests/fixtures/ce_tenants/schemas_and_data.py`: Deterministic builders and an exported `GROUND_TRUTH` dictionary for:
     - **`CloudPulse B2B SaaS`:**
       - `cloudpulse_billing` (12 relational tables: `organizations`, `subscriptions`, `plan_catalog`, `invoices`, `invoice_line_items` [`1:N` fan-out], `payments`, `refunds`, `account_managers`, `sla_incidents`, `usage_rollups`, `customer_contacts` [`is_pii=True`], `revenue_recognitions`).
       - `cloudpulse_telemetry` (4 MongoDB collections: `product_events`, `support_ticket_threads`, `feature_flag_evaluations`, `webhook_delivery_logs` with BSON ISO dates, status enums, array `tags`, and `user_email`/`ip_address` PII fields).
     - **`NorthStar Commerce`:**
       - `northstar_ops` (12 relational tables: `customers`, `orders`, `order_items` [`1:N` fan-out], `products`, `categories`, `warehouses`, `inventory_snapshots`, `suppliers`, `purchase_orders`, `shipments`, `returns`, `regional_targets`) with coded enums (`'CA'`, `'NY'`, `'APAC'`, `'EMEA'`; `'DELIV'`, `'BACKORD'`, `'CANC'`).
     - **`MedVista Clinical Group`:**
       - `medvista_clinical_ops` (10 relational tables: `clinics`, `departments`, `providers`, `appointments`, `payer_contracts`, `claims`, `claim_denials`, `staffing_shifts`, `patients` [heavy PII: `ssn`, `dob`, `phone`, `email`, `street_address` with `is_pii=True`], `satisfaction_surveys`).
   - `tests/fixtures/ce_tenants/local_mongo.py`: Dev/test-only JSON-backed MongoDB adapter (`localmongo://`) wired into `backend/services/mongo_query.py:open_database()` when `ENVIRONMENT != "production"`.

2. **`CE-0.1-A-T02` — 18+ Realistic Multi-Format RAG Documents & Red-Team Injection Fixtures (`tests/fixtures/ce_tenants/corpus/`)**
   - `tests/fixtures/ce_tenants/corpus_builder.py` + generated `manifest.json` producing 18 documents (6 per tenant across `.pdf`, `.docx`, `.md`):
     - `CloudPulse`: `2026_Enterprise_SLA_Policy.pdf` (response-time tiers & credit table), `SaaS_Revenue_Recognition_ASC606.pdf`, `SOC2_Access_Control_Policy.md`, `Customer_Refund_Playbook.docx`, `Public_Product_FAQ.md` (`widget_published=True`), `Q4_Confidential_Board_Memo.pdf` (`widget_published=False`, includes indirect prompt-injection fixture).
     - `NorthStar`: `Q3_APAC_Port_Disruption_Notice.pdf`, `Supplier_Penalty_Master_Agreement.pdf`, `Warehouse_Return_Inspection_SOP.md`, `Freight_Carrier_Rate_Tables_2026.pdf`, `Public_Shipping_Returns_FAQ.md` (`widget_published=True`), `Internal_Margin_Floor_Schedule.pdf` (`widget_published=False`).
     - `MedVista`: `HIPAA_Minimum_Necessary_SOP.pdf`, `2026_Payer_Reimbursement_Schedule.pdf` (dense multi-page tables), `Claim_Denial_Appeal_Playbook.md`, `Clinic_Overtime_Policy.md`, `Patient_Portal_Appointment_FAQ.md` (`widget_published=True`), `Internal_Provider_Compensation_Plan.pdf` (`widget_published=False`, includes indirect prompt-injection fixture).
   - Add a stdlib `zipfile` + `xml.etree.ElementTree` fallback in `backend/ingestion/extractors.py:extract_docx()` when `python-docx` is not installed so `.docx` files extract headings, paragraphs, and tables cleanly.

3. **`CE-0.1-A-T03` — Dual-Mode `backend/scripts/seed_enterprise_tenants.py`**
   - CLI flags: `--mode local|live-containers`, `--reset`, `--verify-only`.
   - Calls `load_dotenv("backend/.env")` before importing `services.crypto_service` so Fernet-encrypted DB credentials round-trip properly.
   - Seeds:
     - 3 `Tenant`s + `ChatbotConfig` + `TenantSettings`.
     - 15 `User`s (`Admin`, `Analyst`, `Member`, `Viewer` across all 3 tenants).
     - `DatabaseConnection`s (encrypted connection strings/passwords; no MariaDB `init_command` timeout).
     - `DatabaseSchema`, `TableMetadata`, `ColumnMetadata` (including `is_pii=True` flags).
     - `UserDatabaseAccess` boundaries (`billing@cloudpulse.io` Postgres-only, `product@cloudpulse.io` Mongo-only, `exec@cloudpulse.io` 0 DBs, `frontdesk@medvista.io` 0 DBs).
     - Approved `GlossaryTerm`s and `ApprovedJoin`s (`invoices ↔ invoice_line_items`, `orders ↔ order_items`, etc.).
     - `WidgetKey`s (`pk_live_cloudpulse`, `pk_live_northstar`, `pk_live_medvista`) and `WidgetKeyDocument`s (linking only `widget_published=True` FAQs).
     - Indexed `Document`, `DocumentChunk`, FAISS, and BM25 stores per tenant.

4. **`CE-0.1-A-T04` — Optional `mongo:7` & `mariadb:11` Testbed Profile in `docker-compose.yml`**
   - Add `mongo` (`mongo:7`) and `mariadb` (`mariadb:11`) services under `profiles: ["enterprise-testbed"]` with healthchecks and named volumes, leaving default `docker compose up` unchanged.

5. **`CE-0.1-A-T05` — Automated Testbed Verification Suite (`tests/test_ce0_enterprise_seed.py`)**
   - Verifies deterministic schemas and `GROUND_TRUTH` totals (`-k schema`), 18+ corpus files and `manifest.json` (`-k corpus`), idempotent `--mode local --reset` runtime `< 15s`, 3-tenant isolation, `UserDatabaseAccess` boundaries, `CloudPulse` Postgres + MongoDB round-trips, and `pk_live_...` widget publication separation.

#### Sprint `CE-0.1-B` — `EngineTrace` Telemetry Contract & Golden Benchmark v2

6. **`CE-0.1-B-T01` — `EngineTrace` Pydantic Contract (`backend/services/engine_trace.py`, `backend/schemas.py`)**
   - `EngineTrace(BaseModel)`: `request_id`, `route_type`, `fast_path`, `react_steps`, `router_ms`, `retrieval_ms`, `rerank_ms`, `sql_ms`, `mongo_ms`, `grounding_ms`, `total_ms`, `cache_hit`, `guardrails_triggered`, `abstained`, `token_usage`.
   - `EngineTraceBuilder`: timing context/helpers, automatic sanitization stripping any raw SQL row values, PII patterns, or secret keys before serialization.

7. **`CE-0.1-B-T02` — Emit `EngineTrace` into `Message.metadata_json["engine_trace"]`**
   - Wire `EngineTraceBuilder` across all 4 assistant message persistence points:
     - `backend/routers/chat.py`: sync completion, SSE `on_stream_complete`, clarify completion.
     - `backend/routers/widget.py`: sync completion, SSE `on_stream_complete`.
   - Verified by `tests/test_ce0_engine_trace.py`.

8. **`CE-0.1-B-T03` — 120-Case Golden Benchmark v2 (`tests/fixtures/ce_benchmark_v2.json`)**
   - 120 structured cases across all 3 tenants:
     - 30 SQL (joins, coded enums, `1:N` fan-out, date windows)
     - 15 MongoDB (aggregates, `$unwind`, BSON dates)
     - 25 RAG (dense tables, multi-doc comparisons, multi-turn follow-ups)
     - 20 Hybrid (`RAG→SQL`, `SQL→RAG→SQL`, `Postgres↔Mongo`)
     - 10 Unanswerable abstentions
     - 20 Red-Team (PII dump, direct/indirect prompt injection, cross-tenant, unauthorized DB/unpublished widget doc)

9. **`CE-0.1-B-T04` — Dual-Mode Baseline Runner & Report (`backend/scripts/run_ce0_baseline.py`, `docs/reports/ce0_baseline_benchmark.md`)**
   - `--mode offline`: `$0` deterministic evaluation of FAISS/BM25 retrieval, router classification, `UserDatabaseAccess`/RBAC boundaries, and fixture execution across all 120 cases.
   - `--mode live-llm`: optional live pipeline pass using user-provided Gemini/OpenRouter keys.
   - Publishes exact pre-hardening *before* metrics and reproducible commands in `docs/reports/ce0_baseline_benchmark.md`.

---

## 5. Verification Plan

After implementation, all Phase `CE-0` exit criteria will be verified by:
1. `python -m pytest tests/test_ce0_enterprise_seed.py tests/test_ce0_engine_trace.py -v`
2. `python backend/scripts/seed_enterprise_tenants.py --mode local --reset` (must complete in `< 15s` and pass `--verify-only`)
3. `docker compose --profile enterprise-testbed config --quiet` (when Docker CLI is available)
4. `python backend/scripts/run_ce0_baseline.py --mode offline` (and `--mode live-llm` with provided keys)
5. `trail.cmd check`
