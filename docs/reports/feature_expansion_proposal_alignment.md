# DataSpeakAI — Feature Expansion Proposal Alignment & Feasibility Report

**Document Date:** 2026-12-08  
**Baseline Revision:** `67ba436` (`v1.3.1`, PR #69 merged; Alembic head `023_tenant_llm_byok_and_privacy`)  
**Completed Prior Pathways:** [`docs/next_release_implementation_pathway.md`](../next_release_implementation_pathway.md) (`NR1`–`NR3`) and [`docs/core_engine_hardening_pathway.md`](../core_engine_hardening_pathway.md) (`CE1`–`CE3`, 49/49 tasks closed)  
**Proposal Audited:** *DataSpeakAI · University Final Year Project — Feature Expansion & Feasibility Proposal* (4 Prerequisite Security Boundaries + 9 Proposed Features)  
**Target Expansion Pathway:** [`docs/feature_expansion_pathway.md`](../feature_expansion_pathway.md) (`FE-0` – `FE-5`)

---

## 1. Executive Summary & Codebase Reality

This report audits the 5-page *Feature Expansion & Feasibility Proposal* against the verified DataSpeakAI codebase at revision `67ba436` (`v1.3.1`). Rather than rebuilding capabilities that have already shipped and passed production QA across `NR-0`–`NR-5` and `CE-0`–`CE-5`, this alignment establishes an exact **Skip / Enhance / Build** disposition so engineering effort focuses exclusively on net-new and partially implemented capabilities.

### 1.1 Key Findings
1. **4/4 Prerequisite Security Boundaries (`P-01`–`P-04`) Are Already Complete:** Platform superadmin separation (`User.is_platform_admin`), visitor-bound widget HMAC sessions + `WidgetKeyDocument` publication allowlists, `DATA_ENCRYPTION_KEY` decoupling (`MultiFernet` fallback), and durable PostgreSQL + S3/R2 + versioned FAISS/BM25 storage are already implemented and test-verified.
2. **4/9 Proposed Features (`#5`, `#6`, `#7`, `#9`) Are Already Implemented:** Business Glossary (`#5`), Citation & Evidence Explorer (`#6`), Scheduled Reports & KPI Alerts (`#7`), and Structured Conversational Follow-Ups & Real-Pipeline Evaluations (`#9`) are already live. Only thin cross-feature hooks are needed (e.g., Celery Beat schedule registration + alert email dispatch for `#7`, and linking voice transcripts into `#4`/`#6`/`#9`).
3. **2/9 Proposed Features (`#1`, `#4`) Are Partially Implemented (~35–45%):**
   - **DataSpeak Team Dashboard (`#1`):** `AdminPanel.tsx` and read-only `/api/admin/*` routes exist, but `AdminPanel.tsx` still renders a `"Simulated Resource Telemetry"` chart with legacy light-only styling, ignores `/api/system/llm-metrics` and `UsageLedgerEntry` token/cost data, hardcodes `"status": "active"` and static `500000`/`50000` quotas, and lacks write endpoints or a nullable-tenant `PlatformAuditLog`.
   - **Knowledge Gap & Self-Improving Support Loop (`#4`):** `CitationService` grounding flags, `EngineTrace.abstained`, `feedback.py`, and atomic `IndexGenerationManager` + Redis `doc_epoch` invalidation exist, but there is no PII-scrubbed auto-capture queue, duplicate clustering, or 1-click `"Add to Knowledge Base"` publishing flow.
4. **3/9 Proposed Features (`#8`, `#3`, `#2`) Are Net-New (0% Implemented):** Pluggable `BaseConnector` architecture (`#8`), Shopify OAuth/`shpat_...` BI Sync + Live Support Tools (`#3`, plugging into existing `ECOMMERCE_TEMPLATE`), and the Dual-Channel AI Voice Calling Customer Support Agent (`#2`).

---

## 2. Prerequisite Security Boundary Audit Matrix (`P-01` – `P-04`)

All four P0 prerequisites listed in Part 4 of the proposal are **100% resolved and verified** in the current codebase:

| Proposal ID | Priority | PDF Requirement | Verified Implementation & Files | Owning Prior Sprint | Status |
|---|---|---|---|---|---|
| **P-01** | **P0** | Split `is_superadmin` from tenant `"Admin"` in `get_current_admin_user()` | `User.is_platform_admin` boolean (`backend/models.py`); `get_current_admin_user` strictly enforces `is_platform_admin` (`backend/dependencies.py`); frontend `canAccessPlatformAdmin()` (`src/app/utils/permissions.ts`) | `NR-1.1-A` (`I-01`) | **RESOLVED & VERIFIED** (`tests/test_nr1_platform_admin.py`) |
| **P-02** | **P0** | Enforce visitor conversation ownership & public-vs-internal document boundaries | Signed HMAC visitor session claims (`WIDGET_HMAC_SECRET`) + `WidgetKeyDocument` allowlist (`backend/migrations/versions/005_widget_key_documents.py`, `backend/routers/widget.py`) | `NR-1.1-B` (`I-02`, `I-13`), `CE-4` | **RESOLVED & VERIFIED** (`tests/test_nr1_widget_isolation.py`, `tests/test_ce5_multitenant_e2e.py`) |
| **P-03** | **P0** | Separate `ENCRYPTION_KEY` from JWT `SECRET_KEY` in crypto layer | `DATA_ENCRYPTION_KEY` / `ENCRYPTION_KEY` decoupled from `SECRET_KEY` with `MultiFernet` legacy decryption fallback (`backend/services/crypto_service.py`, `023_tenant_llm_byok_and_privacy.py`) | `PR #68` (`v1.3.0`) | **RESOLVED & VERIFIED** (`tests/test_tenant_byok.py`) |
| **P-04** | **P0** | Configure persistent storage for DB, originals, FAISS & BM25 indexes | PostgreSQL app DB + `S3StorageAdapter` (Cloudflare R2 / MinIO) + immutable `IndexGenerationManager` (`backend/services/storage.py`, `backend/search/generation_manager.py`) | `NR-3.1-A`, `T2-05`, `T2-06` | **RESOLVED & VERIFIED** (`tests/test_s3_generation_manager.py`) |

---

## 3. Feature-by-Feature Codebase Audit & Disposition Matrix (`#1` – `#9`)

| # | Feature | Origin | Current State | Disposition | Verified Codebase Evidence & Target `FE-*` Scope |
|---|---|---|---|---|---|
| **1** | **DataSpeak Team Dashboard (Platform Superadmin Console)** | Requested | **Partial (~45%)** | **COMPLETE (`FE-1`)** | `AdminPanel.tsx` (`L105–L617`) enforces `canAccessPlatformAdmin()`, and `/api/admin/stats`, `/api/admin/tenants` (`analytics.py:L2010–L2151`), `/api/admin/system-health` (`L491`), and `/api/system/llm-metrics` (`main.py:L378`) exist. Gaps: `AdminPanel.tsx:L387` renders `"Simulated Resource Telemetry"` with light-only CSS (`bg-gray-50`/`bg-white`), ignores `/api/system/llm-metrics` and `UsageLedgerEntry` (`models.py:L1364`), `analytics.py:L2146` hardcodes `"status": "active"` and static `500000`/`50000` quotas (`L2136`), `Tenant` (`models.py:L9–L36`) lacks `status`, `AuditLog.tenant_id` (`models.py:L797`) is `NOT NULL` (needs `PlatformAuditLog`), and no write endpoints exist. |
| **2** | **AI Voice Calling Customer Support Agent (Phone & Web Voice)** | Requested | **Net-New (0%)** | **BUILD (`FE-4`)** | No voice WebSocket, audio codec, or Twilio handler exists. Build Dual-Channel FastAPI WebSocket bridge (`/api/voice/web/ws` `16 kHz` PCM + `/api/voice/twilio/ws` `8 kHz μ-law`), Gemini Live Native Audio primary + `` `$0` `` Cascaded `Groq/Cloudflare whisper-large-v3-turbo` + `LLMGateway` + keyless `edge-tts` fallback/strict-privacy engine, public `WidgetKeyDocument` RAG + safe connector tools, PII-masked transcripts, and Pragmatic Dual Handoff (TwiML `<Dial>` + Dashboard Escalation Ticket + email alert + live widget text takeover). |
| **3** | **Shopify Integration (BI Sync + Live Support Tools)** | Requested | **Net-New (0%)** | **BUILD (`FE-3`)** | No Shopify code exists, though `ECOMMERCE_TEMPLATE` (`backend/services/domain_templates.py:L71`) is ready. Build OAuth 2.0 + Custom App Token (`shpat_...`) + deterministic NorthStar demo fixture, GraphQL Admin sync into physically isolated `./data/sqlite_dbs/shopify_t{tenant_id}_{conn_id}.db` (+ S3/R2 snapshot) registered as `DatabaseConnection` with FKs, `ApprovedJoin`, and `ColumnMetadata.is_pii`, HMAC-SHA256 replay-safe webhooks, and dual-factor `lookup_order` (3-strike lock) + `check_product_stock` for Voice & Text Widget. |
| **4** | **Knowledge Gap & Self-Improving Support Loop** | Suggested | **Partial (~35%)** | **COMPLETE (`FE-2`)** | `CitationService` grounding flags, `EngineTrace.abstained`, `feedback.py`, `IndexGenerationManager`, and Redis `doc_epoch` exist. Build PII-scrubbed auto-capture of abstained/low-grounding/human-escalated queries, duplicate clustering, `"Knowledge Gaps"` tab in `FeedbackWorkspacePage.tsx`, source-aware visibility (`Public Widget & Voice` vs `Internal Only`), managed `Verified_Support_FAQ.md` append, atomic FAISS+BM25 publish, and Redis cache invalidation. |
| **5** | **Business Glossary & Approved Metric Definitions** | Suggested | **Implemented (100%)** | **SKIP (VERIFIED)** | Shipped in `NR-4.1-A`, `CE-1`, `CE-3`: `backend/routers/glossary.py`, `GlossaryPage.tsx`, `HybridAgentOrchestrator.lookup_glossary_and_joins`, `metric_semantics.py`. |
| **6** | **Interactive Citation & Evidence Explorer** | Suggested | **Implemented (100%)** | **SKIP + THIN HOOK (`FE-4.2-A`)** | Shipped in `NR-4.1-B`, `CE-3`, `CE-4`: `backend/routers/evidence.py`, `EvidenceExplorerPage.tsx`, `EvidenceInspector.tsx:L147–L606`. Add thin linkage so voice call turns expose RAG chunk citations and tool traces in `EvidenceInspector`. |
| **7** | **Scheduled AI Reports & Proactive KPI Alerts** | Suggested | **Implemented (95%)** | **SKIP + THIN HOOK (`FE-0.1-B`)** | Shipped in `NR-4.2-A` (`analyses.py`, `analysis_scheduler.py:L19–L162` with `send_email`) and `NR-5.1-A` (`alerts.py`, `AlertsPage.tsx`). Add thin Celery Beat schedule entries in `celery_app.py` and `email_service.send_email()` dispatch on triggered `AlertEvent` in `alerts.py`. |
| **8** | **Pluggable Connector Architecture (Adapter Pattern)** | Suggested | **Net-New (0%)** | **BUILD (`FE-3.1-A`)** | No connector abstraction exists. Build `BaseConnector` ABC (`authorize`, `sync_initial`, `sync_incremental`, `handle_webhook`, `get_agent_tools`, `health_check`) + `ConnectorRegistry` wrapping Shopify cleanly for future WooCommerce, Stripe, and HubSpot adapters. |
| **9** | **Structured Conversational Follow-Ups & Evaluation Workspace** | Suggested | **Implemented (100%)** | **SKIP + THIN HOOK (`FE-4.2-A`, `FE-5.1-B`)** | Shipped in `NR-4.1-C` (`022_structured_conversation_context`), `NR-4.2-B`, `CE-5.1-A` (`evaluation_service.py`, `run_core_evals.py`, `FeedbackWorkspacePage.tsx`). Add 1-click promotion of flagged voice turns into `EvaluationCase` and deterministic expansion evals (`run_expansion_evals.py`). |

---

## 4. `` `$0.00` `` Zero-Cost Architecture & Operational Feasibility Proof

Every net-new capability in `FE-0`–`FE-5` is architected to operate at **strictly `` `$0.00` ``** across production hosting, AI inference, telephony testing, and e-commerce sandboxing:

| Subsystem | `` `$0.00` `` Runtime & Testing Architecture | Why It Fits Existing Infrastructure |
|---|---|---|
| **Compute & WebSockets** | FastAPI WebSocket endpoints (`/api/voice/web/ws`, `/api/voice/twilio/ws`) proxied via existing Caddy HTTPS (`wss://`) on the `4 GB` AWS Lightsail instance | Zero extra Docker containers (no LiveKit SFU or TURN relay servers) |
| **Connector BI Storage** | Physically isolated per-tenant SQLite warehouse (`./data/sqlite_dbs/shopify_t{tenant_id}_{conn_id}.db`) + S3/R2 snapshot backup | Protects Neon PostgreSQL's `0.5 GB` free-tier limit while guaranteeing 100% tenant physical isolation inside the `NR-1.2-A` SQLite sandbox |
| **AI Voice (Primary)** | **Gemini Live API** (`bidiGenerateContent`) native audio + barge-in + tool calling via rotated Google AI Studio free-tier keys | Native low-latency full-duplex audio at `` `$0.00` `` within free-tier quotas |
| **AI Voice (Failover & Strict Privacy)** | **Groq / Cloudflare free-tier `whisper-large-v3-turbo`** STT → existing `LLMGateway` (`groq`/`cloudflare`/`sambanova`) → keyless **`edge-tts`** streaming neural TTS | Zero-cost resilience when Gemini keys hit 429/timeout, and mandatory non-training compliance for `strict_privacy_mode=True` (`MedVista`) |
| **Phone Telephony (PSTN)** | Twilio Free Trial (1 free number + `` `$15.50` `` credit, no credit card) tested over IP via **Twilio CLI `dev-phone`** / free SIP client + offline pytest `μ-law` WebSocket harness | Eliminates international SIM/carrier calling charges during development and FYP demos |
| **Shopify Integration** | **Shopify Partner Development Store** (OAuth 2.0 + `shpat_...` token) + deterministic **NorthStar** offline GraphQL fixture | Full end-to-end OAuth, Bulk/Admin GraphQL, and HMAC webhook demos without Shopify App Store fees or paid store plans |

---

## 5. Staged Release Crosswalk (`FE1` → `FE2` → `FE3`)

| Release | Phases | Proposal Features Covered | Key Deliverables |
|---|---|---|---|
| **`FE1` — Platform Governance & Self-Improving Support** | `FE-0`, `FE-1`, `FE-2` | `#1` (Team Dashboard), `#4` (Knowledge Gap Loop), `#7` thin Beat/email hook | Migration `024`, `assert_tenant_active`, `PlatformAuditLog`, live `AdminPanel.tsx` (Direction B Dual-Theme), PII-scrubbed Knowledge Gaps tab + `Verified_Support_FAQ.md` live re-indexing |
| **`FE2` — Pluggable Connector Engine & Shopify BI + Support** | `FE-3` | `#8` (`BaseConnector`), `#3` (Shopify BI + Live Tools) | Migration `025`, `BaseConnector` + `ConnectorRegistry`, per-tenant SQLite warehouse + R2 snapshot, Shopify OAuth/`shpat_...` + GraphQL sync + replay-safe webhooks, dual-factor `lookup_order` (3-strike lock) & `check_product_stock` |
| **`FE3` — `` `$0` `` AI Voice Agent, 3-Tenant Showcase & Sign-Off** | `FE-4`, `FE-5` | `#2` (AI Voice Agent), `#6`/`#9` thin voice hooks | Migration `026`, Dual-Channel Web + Twilio WebSockets, Gemini Live + Cascaded Whisper/`LLMGateway`/`edge-tts`, Widget `"Call Support"` + Pragmatic Dual Handoff, all 3 `demo-sites/` wired, blocking `` `$0` `` `run_expansion_evals.py` CI gate & sign-off |
