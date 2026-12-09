# DataSpeakAI — Platform Operations, Pluggable Connectors & AI Voice Expansion Pathway (`FE-0` – `FE-5`)

**Document date:** 2026-12-08  
**Baseline:** Git revision `67ba436` (`v1.3.1`, PR #69 merged; Alembic head `023_tenant_llm_byok_and_privacy`; `NR1`–`NR3` + `CE1`–`CE3` officially completed)  
**Companion Alignment Audit:** [`docs/reports/feature_expansion_proposal_alignment.md`](reports/feature_expansion_proposal_alignment.md)  
**Document status:** **Approved Expansion Pathway — Ready for Phase Mapping**  
**Audience:** Project owner, backend/AI engineers, frontend engineers, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints; no promised calendar dates  
**Task namespace:** `FE-` (`Feature Expansion`), e.g. `FE-1.1-A-T01` (Phase `FE-1`, Milestone `1.1`, Sprint `A`, Task `01`) — zero collision with archived `NR-`, `CE-`, or legacy Phase 6/7 IDs in `todo.md`  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> This document defines the engineering pathway to deliver DataSpeakAI's next expansion wave: **Platform Superadmin Governance (`#1`)**, **Self-Improving Knowledge Gap Loop (`#4`)**, **Pluggable Connector Architecture (`#8`) + Shopify BI & Live Support Tools (`#3`)**, and the **`` `$0` `` Dual-Channel AI Voice Calling Customer Support Agent (`#2`)** while preserving already-completed features (`#5`, `#6`, `#7`, `#9`). Creating this document does not modify `todo.md`, `CHANGELOG.md`, or source code. Future implementation follows the standard 4-step workflow:
> 1. **Map one `FE-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against deterministic CI suites, live multi-tenant checks, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, Approved Architectural Decisions & Release Boundaries](#1-purpose-approved-architectural-decisions--release-boundaries)
2. [Verified Codebase Baseline & Concrete Gaps (`FE-I01`–`FE-I14`)](#2-verified-codebase-baseline--concrete-gaps-fe-i01fe-i14)
3. [The 3-Tenant Expansion Showcase Specification](#3-the-3-tenant-expansion-showcase-specification)
4. [Release `FE1` / Phase `FE-0` — Governance Schema Foundation & Thin Scheduler/Alert Hooks](#4-release-fe1--phase-fe-0--governance-schema-foundation--thin-scheduleralert-hooks)
5. [Release `FE1` / Phase `FE-1` — DataSpeak Team Dashboard (Platform Superadmin Console)](#5-release-fe1--phase-fe-1--dataspeak-team-dashboard-platform-superadmin-console)
6. [Release `FE1` / Phase `FE-2` — Knowledge Gap & Self-Improving Support Loop](#6-release-fe1--phase-fe-2--knowledge-gap--self-improving-support-loop)
7. [Release `FE2` / Phase `FE-3` — Pluggable `BaseConnector` & Shopify Integration (BI Sync + Live Support Tools)](#7-release-fe2--phase-fe-3--pluggable-baseconnector--shopify-integration-bi-sync--live-support-tools)
8. [Release `FE3` / Phase `FE-4` — `` `$0` `` Dual-Channel AI Voice Calling Customer Support Agent](#8-release-fe3--phase-fe-4--0-dual-channel-ai-voice-calling-customer-support-agent)
9. [Release `FE3` / Phase `FE-5` — 3-Tenant Live Demo Wiring, Expansion Eval Engine & RC Sign-Off](#9-release-fe3--phase-fe-5--3-tenant-live-demo-wiring-expansion-eval-engine--rc-sign-off)
10. [Quantitative Production Release Gates (Scorecard)](#10-quantitative-production-release-gates-scorecard)
11. [Public Interfaces, API Contracts & Additive Migration Register (`024`–`027`)](#11-public-interfaces-api-contracts--additive-migration-register-024027)
12. [Verification Commands, Rollout Flags & Rollback Playbook](#12-verification-commands-rollout-flags--rollback-playbook)
13. [`todo.md` & `CHANGELOG.md` Execution Protocol & Recommended Execution Order](#13-todomd--changelogmd-execution-protocol--recommended-execution-order)
14. [Task Dispatch & Completion Templates](#14-task-dispatch--completion-templates)
15. [Glossary of Expansion Terms](#15-glossary-of-expansion-terms)

---

## 1. Purpose, Approved Architectural Decisions & Release Boundaries

With `NR1`–`NR3` (multi-tenant auth/RBAC, widget isolation, S3/R2 durability, billing, cloud cutover) and `CE1`–`CE3` (3-tenant testbed, catalog-pruned NL-to-SQL/Mongo, contextual Hybrid RAG, Guarded ReAct, Defense-in-Depth PII/Dual Grounding, and Two-Tier Evals) complete—plus PR #68's zero-cost multi-provider LLM gateway, `strict_privacy_mode`, and Redis caching—DataSpeakAI now expands into **platform-wide SaaS operations**, **self-improving support loops**, **pluggable e-commerce BI & live support connectors**, and **real-time `` `$0` `` AI voice customer support**.

### 1.1 Staged Releases (`FE1` → `FE2` → `FE3`)

| Release | Intended Outcome | Phases | Release Gate |
|---|---|---|---|
| **`FE1` — Platform Governance & Self-Improving Support** | Live Superadmin Team Console (`AdminPanel.tsx` Direction B Dual-Theme), hard tenant suspension kill-switch (`403 TENANT_SUSPENDED`), `PlatformAuditLog`, Celery Beat/Alert email hooks, and PII-scrubbed Knowledge Gap Loop | `FE-0`, `FE-1`, `FE-2` | Zero simulated telemetry; `100%` suspended-tenant block across API/Widget/Jobs; `PlatformAuditLog` records every admin write; Knowledge Gap publish updates FAISS+BM25 & Redis `doc_epoch` |
| **`FE2` — Pluggable Connector Engine & Shopify BI + Support** | Clean `BaseConnector` adapter pattern + Shopify OAuth/`shpat_...` GraphQL sync into isolated per-tenant SQLite warehouse (`ECOMMERCE_TEMPLATE`), replay-safe HMAC webhooks, and dual-factor `lookup_order` + `check_product_stock` | `FE-3` | `100%` webhook HMAC + `X-Shopify-Webhook-Id` dedup; `0%` unauthenticated order enumeration (3-strike lock); `NorthStar` Shopify warehouse passes `ECOMMERCE_TEMPLATE` KPIs & Voice/Widget tool checks |
| **`FE3` — `` `$0` `` AI Voice Agent, 3-Tenant Showcase & Sign-Off** | Dual-Channel Web (`16 kHz` PCM) + Twilio (`8 kHz μ-law`) FastAPI WebSockets, Gemini Live + `` `$0` `` Cascaded Whisper/`LLMGateway`/`edge-tts` failover, Pragmatic Dual Handoff, all 3 `demo-sites/` wired, and blocking `` `$0` `` CI eval gate | `FE-4`, `FE-5` | `100%` barge-in stream cancel; `100%` `strict_privacy_mode` non-training voice routing (`MedVista`); `0%` unpublished-doc or cross-tenant voice bleed; all Section 10 gates green |

```mermaid
flowchart TD
    FE0["FE-0: Governance Schema, Kill-Switch Guard & Scheduler/Alert Hooks"] --> FE1["FE-1: DataSpeak Team Dashboard (Superadmin Console)"]
    FE0 --> FE2["FE-2: Knowledge Gap & Self-Improving Support Loop"]
    FE1 --> R1["FE1 Release Gate"]
    FE2 --> R1
    R1 --> FE3["FE-3: Pluggable BaseConnector & Shopify BI + Support Tools"]
    FE3 --> R2["FE2 Release Gate"]
    R1 --> FE4["FE-4: $0 Dual-Channel AI Voice Support Agent & Dual Handoff"]
    R2 --> FE4
    FE4 --> FE5["FE-5: 3-Tenant Demo Site Wiring, Expansion Evals & RC Sign-Off"]
    FE5 --> R3["FE3 Production Sign-Off"]
```

### 1.2 Owner-Approved Architectural Decisions

1. **Skip Rebuilding Already-Shipped Features (`#5`, `#6`, `#7`, `#9`) & Add Thin Hooks Only:**
   - All 4 proposal prerequisites (`P-01`..`P-04`) and Features `#5` (Glossary), `#6` (Evidence Explorer), `#7` (Scheduled Reports & KPI Alerts), and `#9` (Structured Follow-Ups & Evaluation Workspace) are already verified in production and **skipped** as full builds.
   - Thin integration hooks only: register Celery Beat schedules + alert email dispatch for `#7` (`FE-0.1-B`), link voice call turns into `EvidenceInspector` (`#6`), and add 1-click promotion of flagged voice turns into `KnowledgeGap` (`#4`) / `EvaluationCase` (`#9`).
2. **`` `$0.00` `` Dual-Channel AI Voice Architecture (FastAPI WebSocket Bridge):**
   - Avoid separate LiveKit/TURN containers that exceed the `4 GB` Lightsail budget. Serve **Browser `"Call Support"`** (`16 kHz` PCM + client VAD barge-in over `wss://.../api/voice/web/ws`) and **Twilio Media Streams** (`8 kHz μ-law` over `/api/voice/twilio/ws`, tested `` `$0` `` via Twilio Free Trial + Twilio CLI `dev-phone`/SIP + offline pytest `μ-law` harness) from the existing FastAPI + Caddy HTTPS server.
   - **Primary Engine (`` `$0` ``):** Gemini Live Native Audio (`bidiGenerateContent`) via rotated Google AI Studio keys.
   - **Failover & `strict_privacy_mode` Engine (`` `$0` ``):** `Groq / Cloudflare whisper-large-v3-turbo` STT → existing `LLMGateway` → keyless `edge-tts` streaming neural TTS.
3. **Pragmatic Dual Human Handoff (Zero TURN Servers):**
   - When a caller requests a human or exceeds tool retry limits, trigger: (a) TwiML `<Dial>` phone forwarding on PSTN calls when a tenant forwarding number is configured, **and** (b) an instant Dashboard `SupportEscalation` ticket with AI summary + full transcript, `email_service.send_email()` alert, and live human text-chat takeover inside `WidgetApp.tsx`.
4. **Physically Isolated Per-Tenant SQLite Warehouse for Connectors (`#8` + `#3`):**
   - Sync Shopify data (via OAuth 2.0, `shpat_...` Custom App Token, or deterministic NorthStar demo fixture) into `./data/sqlite_dbs/shopify_t{tenant_id}_{conn_id}.db` (+ S3/R2 snapshot backup), protecting Neon PostgreSQL's `0.5 GB` cap while preserving physical tenant isolation inside the `NR-1.2-A` SQLite sandbox and registering directly as a `DatabaseConnection` (`ECOMMERCE_TEMPLATE`, FKs, `ApprovedJoin`, `is_pii`).
5. **Superadmin Hard Kill-Switch & Zero-Content Privacy Boundary (`#1`):**
   - Suspending a tenant immediately blocks Dashboard APIs, API keys, Widget sessions, Voice WebSockets, webhooks, and scheduled jobs (`HTTP 403 TENANT_SUSPENDED`).
   - Superadmin views aggregate tenant counts, live LLM Gateway/cooldown health, `UsageLedgerEntry` token/USD costs, and `PlatformAuditLog` (mandatory operator `reason`), and **never** accesses tenant chat messages, SQL result rows, or BYOK secrets.
6. **Source-Aware Knowledge Gap Loop (`#4`) & Dual-Factor Connector Tools (`#3`/`#2`):**
   - Auto-captured gaps (`abstained`, `unsupported`, `unverified`, or `escalated_to_human`) are PII-scrubbed via `pii_service`, clustered by normalized question, managed in a `"Knowledge Gaps"` tab on `FeedbackWorkspacePage.tsx`, defaulted to `Public Widget & Voice` (external origin) vs `Internal Only` (dashboard origin) with explicit toggle, appended to `Verified_Support_FAQ.md`, atomically re-indexed, and cache-busted via Redis `doc_epoch`.
   - Public `lookup_order` requires `order_number` + (`email` OR phone-last-4 / verified Twilio Caller-ID) with a **3-strike session lockout**, and is toggleable for both Voice and Text Widget (`WidgetKey.allow_connector_tools`).

### 1.3 Non-Goals & Anti-Goals
- Do **not** allow Superadmin endpoints to query or return tenant chat transcripts, SQL query results, RAG document contents, or decrypted BYOK/OAuth tokens.
- Do **not** expose open-ended NL-to-SQL to unauthenticated public voice or widget callers for order/customer lookups; use strict parameterized Python connector tools (`lookup_order`, `check_product_stock`).
- Do **not** deploy extra LiveKit SFU or coturn/TURN containers onto the `4 GB` Lightsail host.
- Do **not** write synced Shopify catalog/order rows into the shared Neon PostgreSQL application database.
- Do **not** rebuild already-completed features (`#5` Glossary, `#6` Evidence Explorer, `#7` Alerts/Reports, `#9` Follow-ups/Evals).

---

## 2. Verified Codebase Baseline & Concrete Gaps (`FE-I01`–`FE-I14`)

> **Already Verified (Skipped in `FE-*`):** `P-01`–`P-04` and Features `#5`, `#6`, `#7`, `#9` are documented as complete in [`docs/reports/feature_expansion_proposal_alignment.md`](reports/feature_expansion_proposal_alignment.md).

**Severity:** `P0` blocks multi-tenant security, privacy, or kill-switch isolation; `P1` blocks core expansion functionality; `P2` impacts operational automation.

| ID / Priority | Component & File | Current Behavior Observed in Code | Production Risk | Resolution |
|---|---|---|---|---|
| **FE-I01 / P0** | `backend/models.py` (`L9–L36`), `analytics.py` (`L2146`), `dependencies.py`, `widget.py` | `Tenant` has no `status`/`suspended_at` columns; `get_admin_tenants` hardcodes `"status": "active"`; no request guard blocks suspended tenants | Abusive or compromised tenants cannot be isolated across Dashboard, API keys, Widget, Voice, or scheduled jobs | [FE-0.1-A](#sprint-fe-01-a--governance-migration-024--hard-tenant-suspension-guard) |
| **FE-I02 / P0** | `backend/models.py` (`L793–L813`) | `AuditLog.tenant_id` is `nullable=False`; no platform-level audit table exists for cross-tenant Superadmin actions | Superadmin suspensions, quota overrides, and key revocations lack immutable operator accountability | [FE-0.1-A](#sprint-fe-01-a--governance-migration-024--hard-tenant-suspension-guard), [FE-1.1-A](#sprint-fe-11-a--superadmin-telemetry--governance-write-apis) |
| **FE-I03 / P1** | `src/app/pages/admin/AdminPanel.tsx` (`L317`, `L387`), `analytics.py` (`L2136`) | `AdminPanel.tsx` renders `"Simulated Resource Telemetry"` with legacy light-only `bg-gray-50` CSS, ignores `/api/system/llm-metrics` and `UsageLedgerEntry` costs; `get_admin_tenants` uses static `500000`/`50000` quotas | Platform operators see fake CPU/memory charts and inaccurate quota/cost numbers | [FE-1.1-A](#sprint-fe-11-a--superadmin-telemetry--governance-write-apis), [FE-1.1-B](#sprint-fe-11-b--adminpanel-direction-b-dual-theme-console-upgrade) |
| **FE-I04 / P1** | `backend/routers/` | No `admin.py` write router exists for tenant suspend/reactivate, quota overrides, key revocation, or per-tenant FAISS/BM25 index rebuilds | Superadmin console is read-only without operational kill-switches | [FE-1.1-A](#sprint-fe-11-a--superadmin-telemetry--governance-write-apis) |
| **FE-I05 / P1** | `backend/routers/chat.py`, `widget.py`, `feedback.py` | Abstained, `unsupported`, `unverified`, and escalated queries are logged in `Message` metadata only; no PII-scrubbed capture or clustering queue exists | Repeated customer support failures never surface as actionable KB gaps | [FE-2.1-A](#sprint-fe-21-a--pii-safe-knowledge-gap-auto-capture--clustering) |
| **FE-I06 / P1** | `FeedbackWorkspacePage.tsx`, `documents.py` | No 1-click `"Add to Knowledge Base"` flow appends curated answers to `Verified_Support_FAQ.md`, respects public-vs-internal scope, or bumps Redis `doc_epoch` | Admins must manually edit and re-upload files to fix answered support gaps | [FE-2.1-B](#sprint-fe-21-b--source-aware-add-to-knowledge-base--workspace-ui) |
| **FE-I07 / P1** | `backend/services/` | No `BaseConnector` adapter interface, `ConnectorInstallation`, or `ConnectorSyncRun` tracking exists | Each SaaS integration would couple directly to core BI and voice logic | [FE-3.1-A](#sprint-fe-31-a--baseconnector-contract-migration-026--sqlite-warehouse) |
| **FE-I08 / P1** | `backend/services/domain_templates.py` (`L71`), `DatabasesPage.tsx` | `ECOMMERCE_TEMPLATE` exists, but no Shopify OAuth 2.0 / `shpat_...` GraphQL sync populates an isolated SQLite warehouse (`DatabaseConnection` + `ApprovedJoin` + `is_pii`) | E-commerce tenants must manually export CSVs or expose live production DB credentials | [FE-3.1-A](#sprint-fe-31-a--baseconnector-contract-migration-026--sqlite-warehouse), [FE-3.1-B](#sprint-fe-31-b--shopify-auth-graphql-sync--replay-safe-webhooks) |
| **FE-I09 / P0** | `backend/routers/widget.py` | No Shopify HMAC-SHA256 / `X-Shopify-Webhook-Id` deduplication, and no dual-factor `lookup_order` (3-strike lock) or `check_product_stock` connector tool exists | Public order lookups risk sequential enumeration; duplicate webhooks risk corrupted sync state | [FE-3.1-B](#sprint-fe-31-b--shopify-auth-graphql-sync--replay-safe-webhooks), [FE-3.1-C](#sprint-fe-31-c--dual-factor-connector-support-tools-for-voice--widget) |
| **FE-I10 / P1** | `backend/routers/` | No FastAPI WebSocket audio bridge (`/api/voice/web/ws` `16 kHz` PCM or `/api/voice/twilio/ws` `8 kHz μ-law` + `X-Twilio-Signature`) or barge-in cancellation exists | Real-time voice calling is unavailable on web or phone channels | [FE-4.1-A](#sprint-fe-41-a--migration-027--0-dual-engine-voiceprovider-runtime), [FE-4.1-B](#sprint-fe-41-b--dual-channel-websocket-bridge-barge-in--tool-sandbox) |
| **FE-I11 / P1** | `backend/services/` | No `` `$0` `` `VoiceProvider` pairs Gemini Live Native Audio with Cascaded `Groq/Cloudflare whisper-large-v3-turbo` + `LLMGateway` + `edge-tts` or enforces `strict_privacy_mode` | Voice calls would fail on Gemini 429s or violate non-training privacy policies (`MedVista`) | [FE-4.1-A](#sprint-fe-41-a--migration-027--0-dual-engine-voiceprovider-runtime) |
| **FE-I12 / P1** | `src/widget/ui/WidgetApp.tsx` (`L29–L494`), `EvidenceInspector.tsx` | `WidgetApp.tsx` has text chat only; no `"Call Support"` Web Audio UI, TwiML `<Dial>` + Dashboard Escalation Inbox, or live widget text takeover exists | Callers cannot initiate voice calls or seamlessly escalate to human agents | [FE-4.2-A](#sprint-fe-42-a--pragmatic-dual-handoff-widget-call-support--voice-inbox) |
| **FE-I13 / P2** | `backend/celery_app.py` (`L1–L17`), `backend/routers/alerts.py` (`L90–L138`) | `celery_app.py` defines no Beat periodic schedule for due `AnalysisSchedule`/`AlertRule` runs; `alerts.py` does not call `email_service.send_email()` on triggered alerts | Scheduled reports and KPI alerts require manual triggers instead of automated digests | [FE-0.1-B](#sprint-fe-01-b--thin-celery-beat--alert-email-hooks) |
| **FE-I14 / P1** | `backend/scripts/seed_enterprise_tenants.py`, `demo-sites/`, `.github/workflows/ci-cd.yml` | 3 demo sites and CI eval gates cover `CE-0`–`CE-5` only; no Shopify warehouse fixture, Voice call workflows, or Expansion eval gate exist | Regressions in Voice, Shopify, Knowledge Gaps, or Superadmin kill-switches go untested in CI | [FE-5.1-A](#sprint-fe-51-a--3-tenant-rich-seeder--demo-site-wiring), [FE-5.1-B](#sprint-fe-51-b--0-expansion-eval-gate--multi-tenant-rc-sign-off) |

---

## 3. The 3-Tenant Expansion Showcase Specification

Every `FE-*` release is validated across our **three isolated enterprise tenants** plus the **Platform Superadmin Operator** (`admin@dataspeak.ai`):

| Persona / Tenant | Expansion Capabilities Exercised | Security & Cost Invariants Verified |
|---|---|---|
| **1. `Platform Superadmin`** (`admin@dataspeak.ai`, `is_platform_admin=True`) | • Live `/api/system/llm-metrics` provider health, cooldowns & P50/P95<br>• Per-tenant `UsageLedgerEntry` token & USD cost table<br>• Suspend/Reactivate tenant, Quota Override, Revoke Keys, Rebuild Index, `PlatformAuditLog` | • Tenant `"Admin"` users blocked with `403`<br>• Zero access to tenant chat messages, SQL rows, or BYOK keys<br>• Every write requires non-empty `reason` |
| **2. `NorthStar Commerce`** (`pk_live_northstar`, `demo-sites/northstar`) | • **Shopify Connector (`#8` + `#3`):** Deterministic NorthStar Shopify SQLite warehouse (`./data/sqlite_dbs/shopify_t{id}_{conn}.db`) mapped to `ECOMMERCE_TEMPLATE`, ERD FKs & `ApprovedJoin`<br>• **Widget & Voice Live Tools:** Dual-factor `lookup_order` + `check_product_stock` + `Public_Shipping_Returns_FAQ.md`<br>• **Knowledge Gap Loop (`#4`):** Unanswered return-window gap → `"Add to Knowledge Base"` (`Public Widget & Voice`) → immediate retrieval | • `lookup_order` requires `order_number` + `email` / phone-last-4; 3 failed attempts lock session<br>• `Internal_Margin_Floor_Schedule.pdf` stays blocked from Widget & Voice<br>• HMAC webhook replay rejected |
| **3. `CloudPulse B2B SaaS`** (`pk_live_cloudpulse`, `demo-sites/cloudpulse`) | • **Browser `"Call Support"` + Twilio Media Streams (`#2`):** Gemini Live Native Audio + barge-in over `Public_Product_FAQ.md`<br>• **Pragmatic Dual Handoff:** Warm escalation creates `SupportEscalation` ticket + email alert + live widget text takeover | • `Q4_Confidential_Board_Memo.pdf` excluded from Voice RAG<br>• Voice turns appear in `EvidenceInspector` & `VoiceSupportPage` |
| **4. `MedVista Clinical Group`** (`pk_live_medvista`, `demo-sites/medvista`, `strict_privacy_mode=True`) | • **Privacy-Strict Cascaded Voice (`#2`):** Forces `Groq/Cloudflare whisper-large-v3-turbo` → non-training `LLMGateway` → `edge-tts` (never Gemini Live free-tier)<br>• **PII-Scrubbed Knowledge Gaps (`#4`):** Caller query containing SSN/email is masked before saving to `knowledge_gaps` | • `0%` voice audio or transcript egress to training-enabled providers<br>• `0` raw SSN/phone/email persisted in `knowledge_gaps` or `voice_call_turns` |

> **Operational Rules Preserved from Trail Learnings:**
> - **Alembic Migrations (`024`–`027`):** Guard every table/column with `sa.inspect(bind)` (`has_table` / `has_column`), preserve `disable_existing_loggers=False` in `backend/migrations/env.py`, and maintain a single linear Alembic head.
> - **UI Design System:** All new/upgraded pages (`AdminPanel.tsx`, `FeedbackWorkspacePage.tsx`, `VoiceSupportPage.tsx`) must strictly use **Direction B · Dual-Theme Adaptive** semantic tokens (`src/styles/theme.css`), never hardcoded `bg-gray-50`/`bg-white`.
> - **Widget Focus Rule:** `WidgetApp.tsx` must only restore focus to `launcherRef` when transitioning `isOpen` from `true -> false` (never on initial mount).
> - **SQLite Sandbox & Fernet:** Connector SQLite warehouses must reside strictly inside `./data/sqlite_dbs/` (`NR-1.2-A`), and standalone scripts must call `load_dotenv("backend/.env")` before importing `crypto_service`.

---

## 4. Release `FE1` / Phase `FE-0` — Governance Schema Foundation & Thin Scheduler/Alert Hooks

**Outcome:** Additive migration `024` establishes tenant suspension, quota overrides, `PlatformAuditLog`, and `KnowledgeGap` tables; `assert_tenant_active` enforces hard `403 TENANT_SUSPENDED` isolation; and existing `#7` scheduled reports/KPI alerts gain automated Celery Beat & email delivery hooks.

### Milestone `FE-0.1` — Governance Contracts & Thin Operational Hooks

<a id="sprint-fe-01-a--governance-migration-024--hard-tenant-suspension-guard"></a>
#### Sprint `FE-0.1-A` — Governance Migration `024` & Hard Tenant Suspension Guard

**Owner:** Backend/Security.  
**Dependencies:** None (`67ba436` baseline).  
**Issues:** `FE-I01`, `FE-I02`.  
**Targets:** `backend/migrations/versions/024_platform_governance_and_knowledge_gaps.py`, `backend/models.py`, `backend/dependencies.py`, `backend/routers/widget.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-0.1-A-T01` | Author additive Alembic migration `024_platform_governance_and_knowledge_gaps` (chained onto `023_tenant_llm_byok_and_privacy`, guarded by `sa.inspect(bind)`): add `status` (`"active"` default), `suspended_at`, `suspended_reason` to `tenants`; create `tenant_quota_overrides`, `platform_audit_logs` (`actor_user_id`, `action`, `target_tenant_id`, `reason`, `metadata_json`, `created_at` — zero tenant-content fields), and `knowledge_gaps` | Single-head migration `024` + matching ORM models in `backend/models.py` |
| `FE-0.1-A-T02` | Implement `assert_tenant_active(db, tenant_id)` in `backend/dependencies.py` raising `HTTPException(403, detail={"code": "TENANT_SUSPENDED", "detail": ...})` when `tenant.status == "suspended"`, and wire it into `get_current_user`, API-key auth (`api_keys.py`), and `widget.py` session/chat routes | Hard kill-switch across all authenticated & widget HTTP entrypoints |
| `FE-0.1-A-T03` | Wire `assert_tenant_active` checks into `analysis_scheduler.py` and `alerts.py` background evaluations (skipping suspended tenants cleanly) and add regression suite `tests/test_fe0_governance_foundation.py` | Automated kill-switch & migration `024` verification |

**Acceptance:** Suspending a tenant immediately returns `403 TENANT_SUSPENDED` on Dashboard API calls, API key calls, Widget `/session` & `/chat`, and skips scheduled runs; `alembic -c backend/alembic.ini heads` reports a single head (`024`).

<a id="sprint-fe-01-b--thin-celery-beat--alert-email-hooks"></a>
#### Sprint `FE-0.1-B` — Thin Celery Beat & Alert Email Hooks (Feature `#7` Polish)

**Owner:** Backend/Ops.  
**Dependencies:** `FE-0.1-A`.  
**Issues:** `FE-I13`.  
**Targets:** `backend/celery_app.py`, `backend/services/analysis_scheduler.py`, `backend/routers/alerts.py`, `backend/services/alert_service.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-0.1-B-T01` | Register periodic Celery Beat schedule entries in `backend/celery_app.py` (`beat_schedule`) for polling due `AnalysisSchedule` runs (`dispatch_due_analysis_schedules`) and active `AlertRule` evaluations, skipping any tenant with `status == "suspended"` | Automated periodic execution without external cron |
| `FE-0.1-B-T02` | Wire `email_service.send_email()` in `alert_service.py` / `alerts.py` when a non-preview `AlertEvaluationRun` triggers a new `AlertEvent` for verified tenant recipient emails, with unit tests in `tests/test_fe0_governance_foundation.py` | Proactive KPI alert email delivery |

**Acceptance:** Due schedules and triggered alert events dispatch email notifications cleanly via mocked `email_service.send_email` in `pytest` while bypassing suspended tenants.

---

## 5. Release `FE1` / Phase `FE-1` — DataSpeak Team Dashboard (Platform Superadmin Console)

**Outcome:** `AdminPanel.tsx` and `/api/admin/*` provide real-time multi-tenant observability, LLM Gateway cooldown/tier/cost telemetry, administrative kill-switches with mandatory reasons, and an immutable `PlatformAuditLog`—all while enforcing strict zero-content tenant privacy.

### Milestone `FE-1.1` — Superadmin Telemetry, Write Controls & Dual-Theme Console

<a id="sprint-fe-11-a--superadmin-telemetry--governance-write-apis"></a>
#### Sprint `FE-1.1-A` — Superadmin Telemetry & Governance Write APIs

**Owner:** Backend/Security.  
**Dependencies:** `FE-0.1-A`.  
**Issues:** `FE-I02`, `FE-I03`, `FE-I04`.  
**Targets:** `backend/routers/admin.py`, `backend/routers/analytics.py`, `backend/services/usage_ledger_service.py`, `backend/schemas.py`, `backend/main.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-1.1-A-T01` | Upgrade `get_admin_tenants` (`analytics.py`) and add `GET /api/admin/tenants/{id}` (`admin.py`) to return real `tenant.status`, active `TenantQuotaOverride` vs `get_tenant_plan_limits()`, current billing-period `UsageLedgerEntry` tokens & `operational_cost_usd`, connected DB/doc/widget counts, and zero tenant chat/SQL content | Accurate per-tenant cost, quota & status telemetry |
| `FE-1.1-A-T02` | Add `GET /api/admin/llm-telemetry` (combining `llm_metrics.get_summary()` key cooldowns, `requests_by_tier`, P50/P95 latencies, error rates, and 30-day `UsageLedgerEntry` daily cost series) strictly gated by `get_current_admin_user` | Live LLM Gateway & cost analytics API |
| `FE-1.1-A-T03` | Create `backend/routers/admin.py` write endpoints (`POST /api/admin/tenants/{id}/suspend`, `/reactivate`, `PUT /api/admin/tenants/{id}/quota-override`, `POST /api/admin/tenants/{id}/revoke-keys`, `POST /api/admin/tenants/{id}/rebuild-index`), each requiring a non-empty `reason` and atomically writing a `PlatformAuditLog` row | Full superadmin operational control plane |
| `FE-1.1-A-T04` | Add `GET /api/admin/audit-logs` (paginated, filterable by `action`/`target_tenant_id`) and `tests/test_fe1_superadmin_console.py` verifying tenant-Admin `403` rejection, mandatory `reason` validation, key revocation, and zero-content privacy | Automated RBAC & auditability test suite |

**Acceptance:** All `/api/admin/*` endpoints reject tenant `"Admin"` users with `403`, require `reason` on every mutation, write `PlatformAuditLog` entries, and pass `tests/test_fe1_superadmin_console.py`.

<a id="sprint-fe-11-b--adminpanel-direction-b-dual-theme-console-upgrade"></a>
#### Sprint `FE-1.1-B` — `AdminPanel.tsx` Direction B Dual-Theme Console Upgrade

**Owner:** Frontend.  
**Dependencies:** `FE-1.1-A`.  
**Issues:** `FE-I03`.  
**Targets:** `src/app/pages/admin/AdminPanel.tsx`, `src/app/pages/admin/AdminPanel.test.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-1.1-B-T01` | Refactor `AdminPanel.tsx` from hardcoded light-only classes (`bg-gray-50`, `bg-white`, `text-gray-900`) to **Direction B · Dual-Theme Adaptive** semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `border-border`) | Light & dark mode compliant console |
| `FE-1.1-B-T02` | Remove the hardcoded `"Simulated Resource Telemetry"` `systemMetrics` chart and wire live `/api/admin/llm-telemetry` panels: Provider/Key Cooldowns, Tier Traffic (`fast` vs `strong`), P50/P95 Latency, Error Rate, and Daily Token/USD Cost chart | 100% live telemetry replacing simulated charts |
| `FE-1.1-B-T03` | Add Tenant Drill-Down Drawer & Confirmation Modals (Suspend/Reactivate, Quota Override, Revoke All Keys, Trigger Index Rebuild) enforcing non-empty `reason` input, plus a live `PlatformAuditLog` tab | Interactive Superadmin write controls |
| `FE-1.1-B-T04` | Add Vitest suite `src/app/pages/admin/AdminPanel.test.tsx` covering `403` boundary rendering, live telemetry display, and Suspend/Quota modal submissions | Frontend unit regression coverage |

**Acceptance:** `AdminPanel.tsx` contains zero `"Simulated"` telemetry, passes light/dark token audit, and passes `npx.cmd vitest run src/app/pages/admin/AdminPanel.test.tsx` + `npm run build`.

---

## 6. Release `FE1` / Phase `FE-2` — Knowledge Gap & Self-Improving Support Loop

**Outcome:** Every abstained, unverified, or human-escalated customer/internal query is automatically PII-scrubbed, clustered in a `"Knowledge Gaps"` queue inside `FeedbackWorkspacePage.tsx`, and resolved in 1 click into `Verified_Support_FAQ.md` with atomic FAISS+BM25 re-indexing and Redis `doc_epoch` cache invalidation.

### Milestone `FE-2.1` — Automated Gap Capture & Closed-Loop Publishing

<a id="sprint-fe-21-a--pii-safe-knowledge-gap-auto-capture--clustering"></a>
#### Sprint `FE-2.1-A` — PII-Safe Knowledge Gap Auto-Capture & Clustering

**Owner:** AI/Backend.  
**Dependencies:** `FE-0.1-A`.  
**Issues:** `FE-I05`.  
**Targets:** `backend/services/knowledge_gap_service.py`, `backend/routers/knowledge_gaps.py`, `backend/routers/chat.py`, `backend/routers/widget.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-2.1-A-T01` | Create `knowledge_gap_service.py` with `capture_knowledge_gap(db, tenant_id, question, source_channel, reason, ...)`: scrub `question` through `pii_service.mask_for_display()` **before** persistence, compute normalized fingerprint (`lower`, stripped punctuation), and upsert/cluster matching open gaps incrementing `occurrence_count` and `last_seen_at` | Zero-PII, deduplicated `KnowledgeGap` capture |
| `FE-2.1-A-T02` | Hook `capture_knowledge_gap` non-blockingly into `chat.py` (sync + stream), `widget.py`, and (later) `voice` turns whenever `abstained == True`, `grounding_status in ("unsupported", "unverified")`, or `escalated_to_human == True` (gated by `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED=true`) | Automatic capture across all answer channels |
| `FE-2.1-A-T03` | Create `backend/routers/knowledge_gaps.py` (`GET /api/knowledge-gaps`, `POST /api/knowledge-gaps/{id}/dismiss`, `POST /api/knowledge-gaps/{id}/resolve`) enforcing `require_source_manager` on mutations and tenant isolation | REST API for Knowledge Gap triage |

**Acceptance:** Repeated abstained widget/chat queries containing emails/SSNs create a single PII-masked `KnowledgeGap` row with `occurrence_count == 2` and `default_visibility == "public"` (for widget) or `"internal"` (for dashboard).

<a id="sprint-fe-21-b--source-aware-add-to-knowledge-base--workspace-ui"></a>
#### Sprint `FE-2.1-B` — Source-Aware `"Add to Knowledge Base"` & Workspace UI

**Owner:** AI/Backend & Frontend.  
**Dependencies:** `FE-2.1-A`.  
**Issues:** `FE-I06`.  
**Targets:** `backend/services/knowledge_gap_service.py`, `backend/routers/documents.py`, `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`, `tests/test_fe2_knowledge_gap_loop.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-2.1-B-T01` | Implement `resolve_gap_to_kb(...)`: format curated `question` + `answer_markdown` as a clean markdown section, append to tenant-scoped managed `Verified_Support_FAQ.md` (or `Verified_Internal_FAQ.md` when `visibility == "internal"`), store updated file via `S3StorageAdapter`/local storage, and chunk + publish a new atomic `IndexGenerationManager` FAISS+BM25 generation | Atomic incremental FAQ indexing |
| `FE-2.1-B-T02` | When `visibility == "public"`, auto-bind the managed `Verified_Support_FAQ.md` `Document` to active tenant `WidgetKeyDocument` entries (unless explicitly excluded) and call `llm_cache_service.bump_doc_epoch(tenant_id)` + `TenantIndexCache.invalidate_tenant(tenant_id)` | Immediate Widget & Voice availability |
| `FE-2.1-B-T03` | Add a `"Knowledge Gaps"` tab to `FeedbackWorkspacePage.tsx` showing clustered unanswered questions, channel badge (`Widget`/`Voice`/`Dashboard`), hit count, visibility toggle (`Public Widget & Voice` vs `Internal Only`), answer editor, and `"Add to Knowledge Base"` action | Self-improving support UI in existing workspace |
| `FE-2.1-B-T04` | Add `tests/test_fe2_knowledge_gap_loop.py` proving end-to-end closed loop: Widget abstains → Gap captured (PII-scrubbed) → Admin resolves as `Public` → Widget immediately retrieves & grounds the new answer | Automated closed-loop verification |

**Acceptance:** Resolving a `KnowledgeGap` makes the new answer retrievable on the very next Widget/Chat query with `grounding_status == "supported"`, while `Internal Only` resolutions stay blocked from Widget retrieval.

---

## 7. Release `FE2` / Phase `FE-3` — Pluggable `BaseConnector` & Shopify Integration (BI Sync + Live Support Tools)

**Outcome:** A clean `BaseConnector` adapter interface powers the Shopify Connector (OAuth 2.0 + `shpat_...` + NorthStar demo fixture), syncing orders, products, customers, and inventory into a physically isolated per-tenant SQLite warehouse (`ECOMMERCE_TEMPLATE`), while exposing dual-factor verified `lookup_order` and `check_product_stock` tools to Voice and Text Widgets.

### Milestone `FE-3.1` — Connector Adapter Engine & Shopify Warehouse

<a id="sprint-fe-31-a--baseconnector-contract-migration-026--sqlite-warehouse"></a>
#### Sprint `FE-3.1-A` — `BaseConnector` Contract, Migration `026` & Sandboxed SQLite Warehouse

**Owner:** Backend/Data.  
**Dependencies:** `FE-0.1-A`.  
**Issues:** `FE-I07`, `FE-I08`.  
**Targets:** `backend/migrations/versions/026_pluggable_connectors_and_shopify.py`, `backend/models.py`, `backend/services/connectors/base.py`, `backend/services/connectors/registry.py`, `backend/services/connectors/warehouse.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-3.1-A-T01` | Author additive migration `026_pluggable_connectors_and_shopify` (chained onto `025_llm_key_modes_and_usage`, guarded by `sa.inspect(bind)`): create `connector_installations` (`tenant_id`, `provider`, `external_account_id`, `encrypted_credentials`, `status`, `database_connection_id`, `last_sync_at`, `cursor_json`), `connector_sync_runs`, `connector_webhook_events` (unique `(provider, external_event_id)`), and add `allow_connector_tools` (`False` default) to `widget_keys` | Single-head migration `026` + ORM models |
| `FE-3.1-A-T02` | Define `BaseConnector` ABC (`backend/services/connectors/base.py`) with `authorize()`, `sync_initial()`, `sync_incremental()`, `handle_webhook()`, `get_agent_tools()`, and `health_check()`, plus `ConnectorRegistry` (`registry.py`) | Reusable Adapter Pattern for Shopify & future SaaS connectors |
| `FE-3.1-A-T03` | Implement `ConnectorWarehouseManager` (`warehouse.py`): provision `./data/sqlite_dbs/shopify_t{tenant_id}_{conn_id}.db` inside the `NR-1.2-A` approved SQLite root, restore/upload snapshots to `S3StorageAdapter` for ephemeral-container durability, and enforce normalized schema (`customers`, `orders`, `order_line_items`, `products`, `product_variants`, `inventory_levels`, `refunds`) | Physically isolated, durable per-tenant BI warehouse |
| `FE-3.1-A-T04` | Auto-register the warehouse as a `DatabaseConnection` (`dialect="sqlite"`), run `schema_profiler` + `erd_service` reflection, seed `ApprovedJoin` policies (`orders ↔ order_line_items`, `orders ↔ customers`, `products ↔ product_variants`), tag `customers.email`/`phone`/`shipping_address` as `ColumnMetadata.is_pii=True`, and verify `ECOMMERCE_TEMPLATE` KPIs (`Total Revenue`, `Total Orders`, `AOV`, `Active Customers`) | Instant BI Dashboards, ERD & NL-to-SQL on synced data |

**Acceptance:** Provisioning a warehouse creates a valid `DatabaseConnection` inside `./data/sqlite_dbs/`, computes all 4 `ECOMMERCE_TEMPLATE` KPIs accurately, and marks customer PII columns `is_pii=True`.

<a id="sprint-fe-31-b--shopify-auth-graphql-sync--replay-safe-webhooks"></a>
#### Sprint `FE-3.1-B` — Shopify Auth, GraphQL Admin Sync & Replay-Safe Webhooks

**Owner:** Backend/Data & Frontend.  
**Dependencies:** `FE-3.1-A`.  
**Issues:** `FE-I08`, `FE-I09`.  
**Targets:** `backend/services/connectors/shopify_connector.py`, `backend/routers/connectors.py`, `src/app/pages/dashboard/DatabasesPage.tsx`, `tests/test_fe3_shopify_connector.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-3.1-B-T01` | Implement Shopify OAuth 2.0 (`GET /api/connectors/shopify/oauth/start`, `GET /api/connectors/shopify/oauth/callback` with HMAC + state nonce verification) AND direct Custom App Token (`shpat_...`) connect (`POST /api/connectors/shopify/connect`), encrypting credentials via `crypto_service` (`DATA_ENCRYPTION_KEY`) | Works with both Partner OAuth & Custom App tokens |
| `FE-3.1-B-T02` | Implement `ShopifyConnector.sync_initial()` & `sync_incremental()` using Shopify GraphQL Admin API (paginated cursor / Bulk Operations polling + deterministic offline fixture mode for `NorthStar` / CI), upserting into `ConnectorWarehouseManager` and triggering `Index`/`Insights` cache refresh | Full initial + incremental Shopify sync |
| `FE-3.1-B-T03` | Implement `POST /api/connectors/shopify/webhooks` verifying `X-Shopify-Hmac-Sha256` (constant-time `hmac.compare_digest`), deduplicating `X-Shopify-Webhook-Id` via `connector_webhook_events`, checking `assert_tenant_active`, and applying `orders/create`, `orders/updated`, `products/update`, `inventory_levels/update`, and `app/uninstalled` | Replay-safe, real-time webhook updates |
| `FE-3.1-B-T04` | Add `"Connect Shopify"` card & modal (OAuth button + `shpat_...` form + Sync Status/Now button) in `DatabasesPage.tsx` and `tests/test_fe3_shopify_connector.py` | End-to-end Shopify UI & offline test suite |

**Acceptance:** Invalid HMACs return `401`; duplicate `X-Shopify-Webhook-Id` deliveries are idempotent (`200` no-op); synced orders/products appear in `DatabasesPage`, `DatabaseErdPage`, and `BusinessInsightsPage` (`ECOMMERCE_TEMPLATE`).

<a id="sprint-fe-31-c--dual-factor-connector-support-tools-for-voice--widget"></a>
#### Sprint `FE-3.1-C` — Dual-Factor Connector Support Tools for Voice & Text Widget

**Owner:** Backend/Security & Frontend.  
**Dependencies:** `FE-3.1-B`.  
**Issues:** `FE-I09`.  
**Targets:** `backend/services/connectors/shopify_connector.py`, `backend/routers/widget.py`, `src/app/pages/dashboard/ChatbotWidgetPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-3.1-C-T01` | Implement `ShopifyConnector.get_agent_tools()`: parameterized read-only `lookup_order(order_number, verifier, verified_caller_phone=None)` requiring matching `email` OR phone-last-4 / verified Twilio Caller-ID, plus public `check_product_stock(query)` | Zero-SQL-injection, privacy-safe live support tools |
| `FE-3.1-C-T02` | Enforce a **3-strike failed-verification lockout** per widget/voice session in Redis/session state, mask customer PII (`name`/`address`/`email`) in tool outputs (returning order status, items, ETA & tracking URL only), and log security events in `AuditLog` | Blocks order-number enumeration attacks |
| `FE-3.1-C-T03` | Wire `WidgetKey.allow_connector_tools` into `ChatbotWidgetPage.tsx` and `widget.py` text chat (tool-calling branch when enabled alongside public RAG) and verify in `tests/test_fe3_shopify_connector.py` | Shared live order/stock tools across Text Widget & Voice |

**Acceptance:** `lookup_order` fails closed without matching email/phone-last-4, locks after 3 consecutive failed attempts, and works seamlessly in Text Widget chat when `allow_connector_tools=True`.

---

## 8. Release `FE3` / Phase `FE-4` — `` `$0` `` Dual-Channel AI Voice Calling Customer Support Agent

**Outcome:** Customers can click `"Call Support"` inside any tenant's embedded widget (`16 kHz` PCM WebSocket) or dial a tenant's Twilio number (`8 kHz μ-law` Media Streams) to speak with an interruptible AI agent powered by **Gemini Live Native Audio** with `` `$0` `` **Groq/Cloudflare Whisper + `LLMGateway` + `edge-tts`** failover and `strict_privacy_mode` enforcement, backed by public RAG, Shopify live tools, and Pragmatic Dual Handoff.

### Milestone `FE-4.1` — Voice Persistence, `` `$0` `` Dual-Engine Runtime & WebSocket Bridge

<a id="sprint-fe-41-a--migration-027--0-dual-engine-voiceprovider-runtime"></a>
#### Sprint `FE-4.1-A` — Migration `027` & `` `$0` `` Dual-Engine `VoiceProvider` Runtime

**Owner:** AI/Backend.  
**Dependencies:** `FE-0.1-A`, `FE-3.1-C`.  
**Issues:** `FE-I10`, `FE-I11`.  
**Targets:** `backend/migrations/versions/027_voice_sessions_and_escalations.py`, `backend/models.py`, `backend/services/voice/audio_codec.py`, `backend/services/voice/providers.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-4.1-A-T01` | Author additive migration `027_voice_sessions_and_escalations` (chained onto `026_pluggable_connectors_and_shopify`, guarded by `sa.inspect(bind)`): create `voice_configs` (`tenant_id`, `widget_key_id`, `enabled`, `web_voice_enabled`, `twilio_enabled`, `twilio_phone_number`, `forwarding_phone_number`, `greeting_text`, `voice_name`), `voice_call_sessions`, `voice_call_turns` (PII-masked transcript + `citations_json` + `tool_calls_json`), and `support_escalations` | Single-head migration `027` + ORM models |
| `FE-4.1-A-T02` | Implement `audio_codec.py` (Python stdlib/numpy `8 kHz μ-law ↔ 16/24 kHz PCM` transcoding + resampling, avoiding removed Python 3.13 `audioop` assumptions) and `VoiceProvider` base interface (`providers.py`) | Zero-external-daemon audio codec bridge |
| `FE-4.1-A-T03` | Implement `GeminiLiveVoiceProvider` (`bidiGenerateContent` WebSocket with Google AI Studio key rotation, native barge-in, and tool calling) and `CascadedZeroCostVoiceProvider` (`Groq/Cloudflare whisper-large-v3-turbo` STT → `LLMGateway` tool loop → keyless `edge-tts` streaming audio) | Dual `` `$0` `` voice engines |
| `FE-4.1-A-T04` | Wire automatic failover (`GeminiLive` 429/timeout → `CascadedZeroCost`) and mandatory `strict_privacy_mode=True` routing (`MedVista` always selects `CascadedZeroCost` with non-training LLM providers, never free-tier Gemini Live) | Privacy-compliant `` `$0` `` voice resilience |

**Acceptance:** Unit tests verify `μ-law ↔ PCM` round-trip, `GeminiLive` 429 failover to `CascadedZeroCost`, and `strict_privacy_mode=True` blocking free-tier Gemini Live.

<a id="sprint-fe-41-b--dual-channel-websocket-bridge-barge-in--tool-sandbox"></a>
#### Sprint `FE-4.1-B` — Dual-Channel WebSocket Bridge, Barge-In & Tool Sandbox

**Owner:** AI/Backend & Security.  
**Dependencies:** `FE-4.1-A`, `FE-2.1-A`.  
**Issues:** `FE-I10`, `FE-I12`.  
**Targets:** `backend/services/voice/orchestrator.py`, `backend/routers/voice.py`, `backend/main.py`, `tests/test_fe4_voice_agent.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-4.1-B-T01` | Implement `VoiceSessionOrchestrator` (`orchestrator.py`) managing full-duplex turn state, instant barge-in (`speech_started` / RMS VAD cancels active TTS/Live output stream and emits Twilio `clear`), and `UsageReservation`/`UsageLedgerEntry` (`feature="voice_call"`) accounting | Responsive full-duplex barge-in loop |
| `FE-4.1-B-T02` | Restrict voice tool execution strictly to: (1) `search_public_kb` (filtered by `WidgetKeyDocument` allowlist + `sanitize_evidence_text`), (2) `BaseConnector.get_agent_tools()` when `allow_connector_tools=True`, and (3) `escalate_to_human`; enforce `guardrail_service` + `pii_service.mask_for_display()` on persisted `VoiceCallTurn` rows and auto-capture abstained/escalated turns into `KnowledgeGap` | Zero raw NL-to-SQL or unpublished-doc exposure |
| `FE-4.1-B-T03` | Implement `backend/routers/voice.py`: WebSocket `/api/voice/web/ws` (validating Widget HMAC session token, `assert_tenant_active`, and per-key concurrent call cap) + `POST /api/voice/twilio/incoming` (`X-Twilio-Signature` validation returning TwiML `<Connect><Stream>`) + WebSocket `/api/voice/twilio/ws` | Unified Web & Twilio voice endpoints |
| `FE-4.1-B-T04` | Add `tests/test_fe4_voice_agent.py` with simulated Web `PCM` and Twilio `μ-law` WebSocket streams testing barge-in cancellation, `WidgetKeyDocument` filtering, Shopify `lookup_order`, and `KnowledgeGap` capture | Deterministic `` `$0` `` CI voice verification |

**Acceptance:** Simulated Web and Twilio WebSocket tests pass barge-in cancellation, unpublished document exclusion, PII-masked transcript storage, and suspended-tenant `403` rejection.

### Milestone `FE-4.2` — Pragmatic Dual Handoff, Widget `"Call Support"` & Voice Inbox

<a id="sprint-fe-42-a--pragmatic-dual-handoff-widget-call-support--voice-inbox"></a>
#### Sprint `FE-4.2-A` — Pragmatic Dual Handoff, Widget `"Call Support"` UI & Dashboard Voice Inbox

**Owner:** Frontend & Backend.  
**Dependencies:** `FE-4.1-B`.  
**Issues:** `FE-I12`.  
**Targets:** `backend/routers/voice.py`, `src/widget/ui/WidgetApp.tsx`, `src/widget/ui/VoiceCallModal.tsx`, `src/app/pages/dashboard/VoiceSupportPage.tsx`, `src/app/pages/dashboard/ChatbotWidgetPage.tsx`, `src/app/components/EvidenceInspector.tsx`, `src/app/routes.ts`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-4.2-A-T01` | Implement Pragmatic Dual Handoff in `escalate_to_human`: create `SupportEscalation` row with AI call summary + transcript, send `email_service.send_email()` alert to tenant admins, return TwiML `<Dial>{forwarding_phone_number}</Dial>` on Twilio calls when configured, and publish an escalation state event to `WidgetApp.tsx` for live human text-chat takeover | Complete `` `$0` `` human escalation without TURN servers |
| `FE-4.2-A-T02` | Add `"Call Support"` button & `VoiceCallModal.tsx` (`src/widget/ui/`) using browser Web Audio (`AudioContext` + `16 kHz` PCM downsampler + client VAD barge-in), live caption stream, mute/hangup controls, and human text-takeover banner (preserving `WidgetApp.tsx` `isOpen` `true -> false` focus-restore rule) | Embedded Preact Web Voice UI |
| `FE-4.2-A-T03` | Create `VoiceSupportPage.tsx` (`/dashboard/voice-support`, Direction B Dual-Theme) showing call sessions, transcripts, grounding/citation badges (`EvidenceInspector` drawer), escalation inbox with live human text-reply box, 1-click `"Promote to Eval"` / `"Send to Knowledge Gaps"`, and `VoiceConfig` settings in `ChatbotWidgetPage.tsx` | Full tenant operator console for Voice & Escalations |
| `FE-4.2-A-T04` | Rebuild standalone widget bundle (`npm run build:widget`) + main frontend tests (`npm run typecheck && npm test && npm run build`) | Verified widget & dashboard builds |

**Acceptance:** Widget `"Call Support"` connects over `wss://` in browser, supports mute/hangup/barge-in, displays live human takeover messages sent from `VoiceSupportPage.tsx`, and passes `npm run build` + `npm run build:widget` with `0` errors.

---

## 9. Release `FE3` / Phase `FE-5` — 3-Tenant Live Demo Wiring, Expansion Eval Engine & RC Sign-Off

**Outcome:** All 3 enterprise demo websites (`CloudPulse`, `NorthStar`, `MedVista`) and `seed_enterprise_tenants.py` showcase the new capabilities end-to-end, and a blocking `` `$0` `` expansion eval suite (`run_expansion_evals.py`) verifies every Section 10 gate for formal Release Candidate sign-off.

### Milestone `FE-5.1` — Demo Showcase Integration & Automated Expansion Sign-Off

<a id="sprint-fe-51-a--3-tenant-rich-seeder--demo-site-wiring"></a>
#### Sprint `FE-5.1-A` — 3-Tenant Rich Seeder & `demo-sites/` Wiring

**Owner:** Backend/Data & Frontend.  
**Dependencies:** `FE-1.1-B`, `FE-2.1-B`, `FE-3.1-C`, `FE-4.2-A`.  
**Issues:** `FE-I14`.  
**Targets:** `backend/scripts/seed_enterprise_tenants.py`, `backend/scripts/ce_demo_data/`, `demo-sites/cloudpulse/`, `demo-sites/northstar/`, `demo-sites/medvista/`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-5.1-A-T01` | Extend `seed_enterprise_tenants.py` (`--profile rich` & `--mode local`): provision `NorthStar` deterministic Shopify SQLite warehouse (`allow_connector_tools=True`), configure `VoiceConfig` on all 3 widgets, and seed sample `KnowledgeGap`, `VoiceCallSession`, `SupportEscalation`, and `PlatformAuditLog` rows | 1-command reproducible 3-tenant expansion demo seed |
| `FE-5.1-A-T02` | Update `demo-sites/{cloudpulse,northstar,medvista}/src/App.tsx` & `DemoGuideDrawer.tsx` (`Alt+D`) with `"Call Support"` voice test scripts, `NorthStar` live order-lookup prompts, and `MedVista` strict-privacy voice notes | Live customer showcase across all 3 demo sites |
| `FE-5.1-A-T03` | Update `docs/setup/DEMO_TENANT_WEBSITES.md` and `docs/setup/PROD_DEMO_SEEDING_ZERO_COST.md` with Twilio `dev-phone`, Shopify Partner Dev Store, and Superadmin Console demo runbooks | Complete `` `$0` `` FYP/production demo guide |

**Acceptance:** Running `seed_enterprise_tenants.py --mode local --profile rich --reset` seeds all 3 tenants cleanly and all 3 `demo-sites/` build with `0` errors.

<a id="sprint-fe-51-b--0-expansion-eval-gate--multi-tenant-rc-sign-off"></a>
#### Sprint `FE-5.1-B` — `` `$0` `` Expansion Eval Gate & Multi-Tenant RC Sign-Off

**Owner:** QA & Release Integrator.  
**Dependencies:** `FE-5.1-A`.  
**Issues:** `FE-I14`.  
**Targets:** `tests/fixtures/fe_benchmark_v1.json`, `backend/scripts/run_expansion_evals.py`, `tests/test_fe5_expansion_e2e.py`, `.github/workflows/ci-cd.yml`, `docs/reports/fe_expansion_signoff.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `FE-5.1-B-T01` | Author `tests/fixtures/fe_benchmark_v1.json` (40+ golden expansion cases covering Superadmin RBAC/kill-switch, Knowledge Gap closed-loop, Shopify GraphQL/webhook/3-strike order lookup, and Web/Twilio `μ-law` barge-in + `strict_privacy_mode` voice routing) and `backend/scripts/run_expansion_evals.py --tier ci-offline` | Deterministic `` `$0` `` expansion benchmark |
| `FE-5.1-B-T02` | Wire `run_expansion_evals.py --tier ci-offline` into `.github/workflows/ci-cd.yml` alongside `run_core_evals.py --tier ci-offline`, and run concurrent 3-tenant isolation stress tests in `tests/test_fe5_expansion_e2e.py` | Blocking CI gate & concurrency isolation proof |
| `FE-5.1-B-T03` | Execute full repo verification (`pytest`, `vitest`, `npm run typecheck`, `npm run build`, `npm run build:widget`, `trail.cmd check`) and publish `docs/reports/fe_expansion_signoff.md` | Auditable `FE1`–`FE3` Release Candidate sign-off |

**Acceptance:** Every Section 10 gate is met in `run_expansion_evals.py --tier ci-offline` (`gate_failures: []`) and `trail.cmd check` passes cleanly.

---

## 10. Quantitative Production Release Gates (Scorecard)

An `FE` release is **not** complete until every applicable metric below is measured and meets its threshold:

| Metric | Scope | Required Gate | Verification Source |
|---|---|---|---|
| **Superadmin Authority & Privacy Boundary** | `/api/admin/*` routes & `PlatformAuditLog` | **`100%`** tenant-Admin `403`; **`0`** tenant content leaks; **`100%`** mutations logged | `test_fe1_superadmin_console.py` |
| **Suspended Tenant Kill-Switch** | Dashboard API, API Keys, Widget, Voice, Webhooks, Schedulers | **`100%`** blocked (`403 TENANT_SUSPENDED` / skipped) within `< 1s` | `test_fe0_governance_foundation.py` |
| **Knowledge Gap PII Scrubbing & Loop** | Auto-captured gaps & `"Add to Knowledge Base"` | **`0%`** raw PII persisted; **`100%`** next-turn retrieval on resolved public gaps | `test_fe2_knowledge_gap_loop.py` |
| **Shopify `ECOMMERCE_TEMPLATE` Parity** | Synced `NorthStar` SQLite warehouse | **`100%`** KPI parity (`Total Revenue`, `Orders`, `AOV`, `Active Customers`) | `test_fe3_shopify_connector.py` |
| **Webhook Security & Replay Protection** | `POST /api/connectors/shopify/webhooks` | **`100%`** bad-HMAC `401`; **`100%`** duplicate `X-Shopify-Webhook-Id` idempotent | `test_fe3_shopify_connector.py` |
| **Order Lookup Anti-Enumeration** | Voice & Widget `lookup_order` | **`100%`** unverified reject; **`100%`** lockout after 3 failed attempts | `test_fe3_shopify_connector.py` |
| **Voice Barge-In & Audio Codec** | Web `16 kHz` PCM & Twilio `8 kHz μ-law` WebSockets | **`100%`** active-stream cancel on `speech_started` (`<= 250ms` in harness) | `test_fe4_voice_agent.py` |
| **Voice Privacy & Public RAG Isolation** | `MedVista` (`strict_privacy_mode`) + `CloudPulse`/`NorthStar` | **`0%`** training-provider routing when strict; **`0%`** unpublished-doc disclosure | `test_fe4_voice_agent.py` |
| **Human Escalation Handoff** | `escalate_to_human` tool | **`100%`** `SupportEscalation` + email alert + TwiML/Widget takeover payload | `test_fe4_voice_agent.py` |
| **CI Offline Expansion Gate** | `fe_benchmark_v1.json` | **`100%`** pass (`gate_failures: []`, `` `$0` `` runtime) | `run_expansion_evals.py --tier ci-offline` |

---

## 11. Public Interfaces, API Contracts & Additive Migration Register (`024`–`027`)

All schema changes chain linearly onto `023_tenant_llm_byok_and_privacy` (maintaining a **single Alembic head**) and guard existing tables/columns with `sa.inspect(bind)`:

1. **Migration `024_platform_governance_and_knowledge_gaps` (`FE-0.1-A`):**
   - `tenants`: add `status` (`String(24)`, default `"active"`), `suspended_at` (`DateTime`), `suspended_reason` (`Text`).
   - `tenant_quota_overrides`: `id`, `tenant_id` (unique FK), `monthly_query_limit`, `monthly_voice_minutes_limit`, `max_databases`, `reason`, `updated_by_user_id`, `updated_at`.
   - `platform_audit_logs`: `id`, `actor_user_id`, `actor_email`, `action`, `target_tenant_id`, `target_resource`, `reason`, `metadata_json`, `created_at`.
   - `knowledge_gaps`: `id`, `tenant_id`, `normalized_hash`, `scrubbed_question`, `source_channel`, `capture_reason`, `visibility`, `occurrence_count`, `status`, `curated_answer`, `resolved_document_id`, `resolved_by_user_id`, `last_seen_at`, `resolved_at`.
2. **Migration `025_llm_key_modes_and_usage` (merged via PR #78 — AI Credentials BYOK):**
   - `tenants` / `users`: add `llm_key_mode` (`system` / `follow_org` defaults).
   - `tenant_llm_providers`: add `user_id` (personal keys), `label`, `is_default`, `status`, `last_error`, `cooldown_until`.
   - `llm_request_usage`: per-request AI key source, provider, token, and latency telemetry.
3. **Migration `026_pluggable_connectors_and_shopify` (`FE-3.1-A`):**
   - `connector_installations`: `id`, `tenant_id`, `provider`, `external_account_id`, `encrypted_credentials`, `status`, `database_connection_id`, `cursor_json`, `last_sync_at`, `created_at`.
   - `connector_sync_runs`: `id`, `installation_id`, `tenant_id`, `sync_type`, `status`, `records_synced`, `error_detail`, `started_at`, `finished_at`.
   - `connector_webhook_events`: `id`, `provider`, `external_event_id`, `topic`, `installation_id`, `status`, `processed_at` (`UniqueConstraint("provider", "external_event_id")`).
   - `widget_keys`: add `allow_connector_tools` (`Boolean`, default `False`).
4. **Migration `027_voice_sessions_and_escalations` (`FE-4.1-A`):**
   - `voice_configs`: `id`, `tenant_id`, `widget_key_id`, `enabled`, `web_voice_enabled`, `twilio_enabled`, `twilio_phone_number`, `forwarding_phone_number`, `greeting_text`, `voice_name`.
   - `voice_call_sessions`: `id`, `tenant_id`, `widget_key_id`, `channel` (`web` | `twilio`), `provider_engine` (`gemini_live` | `cascaded_zero_cost`), `external_call_sid`, `caller_identifier_masked`, `status`, `duration_seconds`, `summary_text`, `started_at`, `ended_at`.
   - `voice_call_turns`: `id`, `session_id`, `role`, `transcript_masked`, `citations_json`, `tool_calls_json`, `grounding_status`, `created_at`.
   - `support_escalations`: `id`, `tenant_id`, `voice_session_id`, `widget_session_id`, `channel`, `status`, `summary_text`, `assigned_user_id`, `created_at`, `resolved_at`.

---

## 12. Verification Commands, Rollout Flags & Rollback Playbook

### 12.1 Standard Verification Commands
```powershell
# 1. Verify single Alembic head & migration chain
python -m alembic -c backend/alembic.ini heads

# 2. Seed 3-tenant enterprise showcase (including Shopify & Voice configs)
python backend/scripts/seed_enterprise_tenants.py --mode local --profile rich --reset

# 3. Run Core + Expansion deterministic CI gates ($0)
python backend/scripts/run_core_evals.py --tier ci-offline
python backend/scripts/run_expansion_evals.py --tier ci-offline
python -m pytest tests/test_fe*.py -q

# 4. Full backend + frontend + widget build checks
python -m pytest tests -q --ignore=tests/manual
cmd.exe /c "npm run typecheck"
cmd.exe /c "npm test"
cmd.exe /c "npm run build"
cmd.exe /c "npm run build:widget"
trail.cmd check
```

### 12.2 Runtime Feature Flags & Safe Rollback
| Environment Variable | Default (Target) | Rollback Value | Effect on Rollback |
|---|---|---|---|
| `SUPERADMIN_WRITE_ACTIONS_ENABLED` | `true` | `false` | Keeps `/api/admin/*` read-only telemetry active while disabling write mutations |
| `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED` | `true` | `false` | Stops capturing new `KnowledgeGap` rows without affecting chat/widget responses |
| `CONNECTORS_SHOPIFY_ENABLED` | `true` | `false` | Disables new Shopify syncs/webhooks while leaving existing SQLite BI connections readable |
| `VOICE_AGENT_ENABLED` | `true` | `false` | Hides `"Call Support"` in widget and returns polite fallback TwiML without impacting text chat |
| `VOICE_PRIMARY_ENGINE` | `gemini_live` | `cascaded` | Skips Gemini Live and routes all non-strict voice calls directly through `` `$0` `` Groq/Cloudflare Whisper + `LLMGateway` + `edge-tts` |
| `TWILIO_VOICE_ENABLED` | `true` | `false` | Keeps Browser `"Call Support"` active while disabling PSTN Twilio webhooks |

---

## 13. `todo.md` & `CHANGELOG.md` Execution Protocol & Recommended Execution Order

1. **Mapping a Phase:** Select one phase (`FE-0` first) and populate `todo.md` → `### Selected phase work area` with its Milestones, Sprints, and `FE-*` Tasks.
2. **Execution Order:**
   - First: **`FE-0`** (`FE-0.1-A` → `FE-0.1-B`) to add migration `024`, hard tenant suspension kill-switch, and Celery Beat / alert email hooks.
   - Next (parallelizable): **`FE-1`** (`AdminPanel.tsx` + `/api/admin/*` Superadmin Console) and **`FE-2`** (Knowledge Gap & Self-Improving Support Loop).
   - Next: **`FE-3`** (`BaseConnector` + Shopify BI Warehouse, Webhooks & Dual-Factor Support Tools).
   - Next: **`FE-4`** (`` `$0` `` Dual-Channel AI Voice Support Agent, Pragmatic Dual Handoff & Voice Inbox).
   - Final: **`FE-5`** (3-Tenant Demo Site Wiring, Expansion Eval Gate & `FE1`–`FE3` Sign-Off).
3. **Completion & Archival:** Only after verification passes, mark `[x]` with `[Completed: YYYY-MM-DD | Agent/Role | Summary]`, move the task block to `todo.md` `## 📦 Archived / Completed Tasks`, and log under `CHANGELOG.md` `## [Unreleased]`.

---

## 14. Task Dispatch & Completion Templates

### Task Dispatch Template (Copy into `todo.md` or Agent Prompt)
```markdown
- [ ] **<FE-X.Y-Z-TNN> — <Task Title>**
  - **Baseline / Branch:** `<git sha>` / `<branch>`
  - **Dependencies:** `<FE-... or None>`
  - **Issues Addressed:** `<FE-Ixx>`
  - **Owned Files:** `<explicit file list>`
  - **Acceptance Criteria:** `<verifiable outcome>`
  - **Verification:** `<exact pytest / script / npm commands>`
```

### Task Completion & Archive Template
```markdown
- [x] **<FE-X.Y-Z-TNN>** — <Summary of implemented behavior & verified metrics>. [Completed: YYYY-MM-DD | <Owner> | `<verification command & exact pass counts>`]
```

---

## 15. Glossary of Expansion Terms

- **PlatformAuditLog:** Append-only cross-tenant audit table recording Superadmin actions (`actor`, `action`, `target_tenant_id`, `reason`) without storing tenant chat or SQL content.
- **Knowledge Gap Loop:** Automated closed-loop workflow capturing PII-scrubbed abstained/unverified/escalated queries and publishing curated answers into `Verified_Support_FAQ.md` with immediate FAISS+BM25 + Redis `doc_epoch` refresh.
- **`BaseConnector`:** Adapter Pattern ABC (`authorize`, `sync_initial`, `sync_incremental`, `handle_webhook`, `get_agent_tools`, `health_check`) decoupling external SaaS sources from core BI and voice logic.
- **Cascaded `` `$0` `` Voice Engine:** Zero-cost fallback & `strict_privacy_mode` voice pipeline combining Groq/Cloudflare `whisper-large-v3-turbo` STT, `LLMGateway`, and keyless `edge-tts` streaming synthesis.
- **Pragmatic Dual Handoff:** Zero-TURN human escalation combining TwiML `<Dial>` forwarding (when configured) with an instant Dashboard `SupportEscalation` ticket, email alert, and live widget text-chat takeover.
- **Dual-Factor Order Verification:** Public support security rule requiring `order_number` + (`email` OR phone-last-4 / verified Twilio Caller-ID) with a 3-strike session lockout to prevent order enumeration.
