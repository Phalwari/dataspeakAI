# DataSpeakAI — Strategic Integrations, Enterprise Interoperability & Valuation Expansion Pathway (`SI-0` – `SI-6`)

**Document date:** 2026-12-23  
**Verified baseline:** Git revision `2190064` (`v1.10.3`, PR #129 merged; Alembic head `032_billing_sandbox_and_walkthrough`; `NR1`–`NR3`, `CE1`–`CE3`, `FE1`–`FE3`, `HP2-R1`–`HP2-R3`, `UX1`–`UX3`, and `SEO-R1`–`SEO-R3` officially completed & signed off)  
**Triggering source:**  
1. *DataSpeakAI Product Strategy & Architecture — Strategic Integrations, Value Addition & Feasibility Report* (Sections 1–5: 5 Integration Categories `§2.1`–`§2.5`, 5 Valuation-Moving Capabilities `§3.1`–`§3.5`, Vertical Prioritization Strategy `§4`, and Phased Execution Roadmap `§5`)  
2. *Retrieval, Embeddings & SentenceTransformers Runtime Audit (`4 GB` Lightsail Memory Envelope)* — ONNX INT8 `BAAI/bge-small-en-v1.5`, persistent Cross-Encoder pool, pickle-free `bm25s`, Small-to-Big parent-child RAG, FAISS `IDSelectorBatch` / `SQ8`, and Hybrid Semantic `SchemaLinker`  
**Document status:** **Approved Expansion Pathway — Ready for Phase Mapping**  
**Audience:** Project owner, backend/AI engineers, frontend engineers, DevOps/security engineers, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints; no promised calendar dates  
**Task namespace:** `SI-` (`Strategic Integrations`), e.g. `SI-1.1-A-T01` (Phase `SI-1`, Milestone `1.1`, Sprint `A`, Task `01`) — zero collision with `NR-`, `CE-`, `FE-`, `HP2-`, `UX-`, `SEO-`, or legacy Phase 6/7 IDs in `todo.md`  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> This document defines the engineering pathway to deliver every integration category (`§2.1`–`§2.5`), valuation-moving enterprise capability (`§3.1`–`§3.5`), and vertical wedge track (`§4`–`§5`) proposed in the *Strategic Integrations, Value Addition & Feasibility Report* on top of DataSpeakAI's verified `v1.10.3` codebase. Creating this document does not modify `todo.md`, `CHANGELOG.md`, or source code. Future implementation follows the standard 4-step workflow:
> 1. **Map one `SI-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against deterministic CI suites, live multi-tenant checks, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, Staged Releases (`SI-R1` – `SI-R4`), Vertical Wedge Selector & Non-Goals](#purpose)
2. [Verified `v1.10.3` Baseline & Concrete Expansion Gaps (`SI-I01` – `SI-I19`)](#baseline)
3. [Architecture & Compatibility Decisions + Trail Learnings Preserved](#decisions)
4. [The 3-Tenant Multi-Vertical Expansion Testbed & Multi-Agent Ownership](#coordination)
5. [`SI-R1` / Phase `SI-0` — Post-`v1.10.3` Baseline Probes, `BaseConnector` v2 Contract & 3-Vertical Fixtures](#phase-si-0)
6. [`SI-R1` / Phase `SI-1` — OAuth MCP Server & Client (`§2.3`), BYOK Regression Suite (`§3.4`) & ONNX INT8 Retrieval Runtime Modernization](#phase-si-1)
7. [`SI-R2` / Phase `SI-2` — Cloud Data Warehouses with Cost Guardrails (`§2.1`) & Intra-Tenant RLS/CLS + PHI Redaction (`§3.1`)](#phase-si-2)
8. [`SI-R3` / Phase `SI-3` — Governed Action Engine with HITL (`§3.2`) & CRM / Ticketing Connectors (`§2.5`)](#phase-si-3)
9. [`SI-R3` / Phase `SI-4` — Workplace & Messaging Channels: Slack, Microsoft Teams & WhatsApp Business (`§2.4`)](#phase-si-4)
10. [`SI-R4` / Phase `SI-5` — Live Knowledge Sync (Zero-Upload RAG) & Source ACL Mirroring (`§2.2`)](#phase-si-5)
11. [`SI-R4` / Phase `SI-6` — Embeddable BI SDK (`§3.3`), VPC / Helm + Open Semantic Standards (`§3.5`) & Final Sign-Off](#phase-si-6)
12. [Quantitative Production Release Gates (Scorecard)](#verification)
13. [Public Interfaces, API Contracts & Additive Migration Register (`033` – `038`)](#interfaces)
14. [Verification Commands, Runtime Feature Flags & Rollback Playbook](#rollout)
15. [Existing Backlog & Pathway Crosswalk + Recommended Execution Order](#backlog)
16. [Task Dispatch & Completion Templates + Definition of Done](#templates)
17. [Glossary & Engineering References](#references)

---

<a id="purpose"></a>
## 1. Purpose, Staged Releases (`SI-R1` – `SI-R4`), Vertical Wedge Selector & Non-Goals

DataSpeakAI `v1.10.3` has already crossed the core platform threshold: governed NL-to-SQL/MongoDB, multi-modal Hybrid RAG, deterministic Insights V2 & streaming CSV AutoML, dual-channel Web/Twilio voice support, `BaseConnector` + Shopify GraphQL sync (`FE-3`), BYOK multi-LLM routing, OIDC SSO / SCIM 2.0, Stripe + Sandbox billing, and SEO/GEO maturity. As framed in the *Strategic Integrations, Value Addition & Feasibility Report*, adding isolated dashboard screens now yields diminishing returns. The next multipliers in **enterprise ACV, retention, and valuation** come from:

1. **Interoperability** — connecting directly to cloud data warehouses, live document repositories, workplace messaging channels, CRM/ticketing systems, and the open MCP ecosystem.
2. **Governed Action** — shifting customer-facing agents from passive Q&A to policy-checked, human-in-the-loop (HITL) write workflows while keeping internal BI strictly read-only.
3. **Enterprise Procurement Readiness** — intra-tenant Row-Level/Column-Level Security (`RLS`/`CLS`), HIPAA PHI redaction, one-click BYOK regression benchmarking, B2B2C embeddable analytics, Kubernetes Helm/VPC portability, and Open Semantic YAML interoperability.

### 1.1 Staged Releases (`SI-R1` → `SI-R4`)

| Release | Intended Outcome | Required Phases | Release Boundary |
|---|---|---|---|
| **`SI-R1` — Interoperability Foundation, OAuth MCP, BYOK Regression Bench & Retrieval Runtime** | Backward-compatible `BaseConnector` v2 mixins + 3-vertical testbed fixtures; DataSpeakAI exposed as an OAuth 2.1 / RBAC-scoped MCP Server + SSRF-safe MCP Client (`§2.3`); 1-click BYOK Model-Swap & SQL/RAG Golden-Query Regression Matrix in `FeedbackWorkspacePage.tsx` (`§3.4`); ONNX INT8 `BAAI/bge-small-en-v1.5` (`384d`, `512` tokens) + ONNX INT8 Cross-Encoder with persistent worker pool + pickle-free `bm25s` mmap + Small-to-Big (`parent_chunk_id`) assembly + per-tenant BYOK / Azure OpenAI Matryoshka (`dimensions=512`) embeddings (`SI-1.3`) | `SI-0`, `SI-1` | Claude/ChatGPT/Cursor clients query governed SQL/RAG/glossary via OAuth MCP with `0%` unmasked PII egress; tenants benchmark 2–4 BYOK models side-by-side against golden datasets; `>= 55%` model RAM reduction across `api`+`worker`, P95 rerank `<= 120ms`, `0` `pickle.load` calls, `0` `256`-token table clipping |
| **`SI-R2` — Enterprise Data Plane: Cloud Warehouses, Semantic SchemaLinker & Intra-Tenant RLS/CLS** | Snowflake, BigQuery, Databricks SQL, Amazon Redshift, and ClickHouse read-only connectors with pre-execution `EXPLAIN` / dry-run `bytes_scanned` cost caps (`§2.1`); ONNX Hybrid Semantic `SchemaLinker` (`< 15ms` top-`12` pruning across 200–1,000+ table Snowflake/BigQuery schemas); deterministic `sqlglot` AST Row-Level & Column-Level Security (`RowAccessPolicy`, `ColumnAccessPolicy`) + HIPAA/fintech PHI redaction extensions (`§3.1`) | `SI-2` | `100%` warehouse cost-cap enforcement before execution; `>= 95%` top-`12` table recall on 250-table abbreviated schemas; `40/40` adversarial join/CTE/subquery/`UNION` RLS/CLS bypass tests blocked; `0%` restricted column or PHI leakage |
| **`SI-R3` — Governed Action Engine, CRM/Ticketing & Workplace Messaging** | Declarative `GovernedActionEngine` with JSON-Schema validation, `idempotency_key` deduplication, dollar/confidence thresholds, and HITL approval queues (`§3.2`); Zendesk, Jira, HubSpot, and Salesforce hybrid BI + action connectors extending `FE-3` Shopify (`§2.5`); Slack, Microsoft Teams, and WhatsApp Business channels (`§2.4`) | `SI-3`, `SI-4` | Zero duplicate mutations on retries; `100%` HITL interception above policy thresholds; `100%` spoofed/replayed channel webhook rejection; RBAC + RLS parity on Slack/Teams |
| **`SI-R4` — Zero-Upload ACL RAG (`IDSelectorBatch` / `SQ8`), Embeddable BI SDK & Sovereign VPC/Helm Portability** | Continuous Live Knowledge Sync (SharePoint/OneDrive, Google Drive, Notion, Confluence, Amazon S3) with deletion reconciliation, query-time FAISS `IDSelectorBatch` pre-filtered ACL bitmaps (eliminating post-filter starvation) + optional `pgvector` HNSW + `IndexScalarQuantizer` (`SQ8` >50k vectors, 4× less RAM) + `api`/`worker` lazy-import memory isolation (`§2.2`); white-label Embeddable BI & "Ask Your Data" React/Web Component SDK bound to end-customer RLS claims (`§3.3`); Kubernetes Helm chart, Terraform VPC reference, AWS Bedrock & self-hosted vLLM adapters, and Open Semantic YAML (`dbt MetricFlow` / `OSI`) import/export (`§3.5`) | `SI-5`, `SI-6` | `0%` cross-principal or revoked-document chunk bleed; `Recall@5 >= 0.85` at `2%` ACL selectivity; Shadow-DOM embed SDK `< 95 KB` gzip with mandatory cryptographic `rls_context`; `helm lint` + lossless semantic YAML round-trip + blocking `$0` CI gate |

### 1.2 Vertical Wedge Execution Selector (`§4` Anti-Fragmentation Discipline)

Building 15 shallow connectors simultaneously fragments velocity and delays revenue. After completing the shared **`SI-R1` foundation (`SI-0` → `SI-1`)**, select **one primary vertical wedge** for the first 10 paying enterprise or mid-market pilots before expanding into the remaining tracks:

| Vertical Wedge Track | Pilot Archetype | Priority Sequence After `SI-R1` | Commercial Outcome |
|---|---|---|---|
| **Track A — B2B SaaS & Internal Analytics** | `CloudPulse` | `SI-0` → `SI-1` (OAuth MCP + BYOK Eval + `SI-1.3` ONNX Runtime) → `SI-2` (Snowflake/BigQuery + Semantic `SchemaLinker` `SI-2.1-A-T05` + RLS/CLS) → `SI-4.1-A/B` (Slack & Teams Bots) → `SI-5` (Notion/SharePoint/Drive ACL Sync + `IDSelectorBatch`) → `SI-6.1-A` (Embeddable BI SDK) | Captures data-driven SaaS teams and unlocks high-margin white-label B2B2C embedded analytics expansion |
| **Track B — E-Commerce & Customer Support** *(Fastest ROI head start on `FE-3`/`FE-4`)* | `NorthStar` | `SI-0` → `SI-1` (with optional `intfloat/multilingual-e5-small` `384d` / `512`-token model in `SI-1.3-A` for multilingual support) → `SI-3` (Governed Action Engine + Shopify Returns + Zendesk/Jira Transcript Escalation) → `SI-4.1-A/C` (WhatsApp Business + Slack HITL Approvals) | Fastest path to measurable labor-automation ROI combining store BI with automated chat/voice resolution |
| **Track C — Healthcare & Regulated Verticals** *(Highest enterprise ACV)* | `MedVista` | `SI-0` → `SI-1` (BYOK Eval Bench + Azure OpenAI `text-embedding-3-small` `dimensions=512` under `strict_privacy_mode` in `SI-1.3-A`) → `SI-2.2` (Intra-Tenant RLS/CLS + HIPAA PHI Redaction) → `SI-3.1` (Governed Clinic Appointment/EHR Webhook Actions with HITL) → `SI-6.2-A` (VPC Helm + Bedrock/vLLM Zero-Retention Routing + Compliance Pack) | Removes security/residency blockers and commands highest multi-year ACV in compliance-heavy markets |

```mermaid
flowchart TD
    SI0["SI-0: BaseConnector v2, Probes and 3-Vertical Fixtures"] --> SI1["SI-1: OAuth MCP, BYOK Eval Matrix and ONNX INT8 Retrieval"]
    SI1 --> R1["SI-R1 Release Gate (Shared Foundation)"]
    R1 --> SI2["SI-2: Cloud Warehouses, Cost Guard, Semantic SchemaLinker and RLS/CLS"]
    SI2 --> R2["SI-R2 Release Gate (Enterprise Data Plane)"]
    R1 --> SI3["SI-3: Governed Action Engine (HITL) and CRM/Ticketing"]
    R1 --> SI4["SI-4: Slack, MS Teams and WhatsApp Channels"]
    SI3 --> SI4
    SI3 --> R3["SI-R3 Release Gate (Actions and Channels)"]
    SI4 --> R3
    R2 --> SI5["SI-5: Live Knowledge Sync and Pre-Filtered IDSelectorBatch / SQ8 ACLs"]
    R2 --> SI6["SI-6: Embeddable BI SDK, VPC/Helm, Open Semantics and Sign-Off"]
    R3 --> SI6
    SI5 --> SI6
    SI6 --> R4["SI-R4 Final Expansion Gate"]
```

### 1.3 Non-Goals & Preserved Invariants

- **Internal BI remains 100% read-only:** Analytical queries through `ChatPage`, `BusinessInsightsPage`, `SavedAnalyses`, MCP `query_governed_sql`, Slack/Teams BI, and the Embeddable BI SDK must strictly prohibit `INSERT`/`UPDATE`/`DELETE`/`DDL` on connected databases. External write operations exist **only** as declarative, schema-validated `GovernedActionEngine` tools over third-party APIs or signed webhooks.
- **Zero top-level sidebar bloat:** Preserve `HP2-4.1-B` (`Focused (Core 8)` / `All (22)` toggle and all 23 routes). New integration settings attach inside existing hubs (`DatabasesPage`, Data Governance `PageSubNav`, `UploadDocumentsPage`, `AICredentialsPage`, `ChatbotWidgetPage`, `VoiceSupportPage`, and `FeedbackWorkspacePage`).
- **Extend shipped foundations instead of rewriting:** Reuse `BaseConnector` (`backend/services/connectors/base.py`), `ShopifyConnector`, `pii_service.py`, `evaluation_service.py`, `oidc_service.py`, and `tenant_llm_providers` in place.
- **Preserve `4 GB` Lightsail production stability:** Keep `docker-compose.prod.yml` memory caps (`api` 1536m, `worker` 1100m, `postgres` 512m, `redis` 300m `volatile-lru`) intact. Synced connector tables remain isolated in per-tenant SQLite warehouses (`./data/sqlite_dbs/`) with R2 snapshots; Kubernetes Helm/VPC lives under `deploy/helm/` as an additive deployment target.

---

<a id="baseline"></a>
## 2. Verified `v1.10.3` Baseline & Concrete Expansion Gaps (`SI-I01` – `SI-I19`)

### 2.1 Head-Start Audit: Report Proposals vs. `v1.10.3` Already Shipped

| Report Proposal | Report Est. | `v1.10.3` Verified Status | Code Evidence (Verified via `trail.cmd`) | Net-New Delta in `SI-*` |
|---|---|---|---|---|
| **Pluggable `BaseConnector` + Shopify (`§1`, `§2.5`)** | 2–3 wks | **Shipped (`FE-3`)** — `BaseConnector`, `ConnectorRegistry`, Shopify OAuth/GraphQL delta sync, HMAC webhooks, isolated SQLite warehouse, dual-factor `lookup_order` & `check_product_stock` | `backend/services/connectors/base.py` (`L26-L53`), `registry.py` (`L9-L30`), `shopify_connector.py`, `widget_tools.py` (`L225-L383`), `src/app/pages/dashboard/shopifyConnector.tsx` (`L86-L361`) | Add `BaseConnector` v2 mixins (`SI-0`) + Zendesk, Jira, HubSpot, Salesforce (`SI-3`) |
| **Eval & Golden-Query Regression Suite (`§3.4`)** | 2 wks | **~70% Built (`CE-5`, `NR-4`)** — Feedback triage, PII-redacted `EvaluationCase` promotion, baseline-vs-candidate prompt runs, 5-pillar CLI benchmark suite | `backend/services/evaluation_service.py` (`L79-L395`), `src/app/pages/dashboard/FeedbackWorkspacePage.tsx` (`L143-L690`), `benchmarks/models.py` (`L135-L185`), `benchmarks/pillars/pillar1_sql.py` (`L85-L104`) | Add 1-click multi-BYOK model-swap matrix + glossary/join regression preflight (`SI-1.2-A`) |
| **RLS/CLS + Automated PII Redaction (`§3.1`)** | 3–4 wks | **~50% Built (`CE-4`)** — AST output-column lineage, LLM egress masking, audited display masking, `SecurityPolicy` table | `backend/services/pii_service.py` (`L39-L292`), `backend/models.py` (`SecurityPolicy`, `L855-L866`), `backend/services/schema_profiler.py` (`L413-L415`) | Build intra-tenant `sqlglot` AST RLS/CLS predicate compiler + PHI/fintech regex packs (`SI-2.2`) |
| **SQL Engine & Dialect Safety (`§2.1`)** | 2–3 wks | **Core Built (`NR-1`, `CE-1`)** — Pooled read-only execution, `validate_read_only_sql`, top-level CTE hoisting (`wrap_sql_with_limit`), Postgres/MySQL/SQLite/MongoDB | `backend/services/sql_engine.py` (`L30-L50`, `L305-L408`, `L660-L754`, `L779-L997`) | Add Snowflake, BigQuery, Databricks, Redshift, ClickHouse + `WarehouseCostGuard` (`SI-2.1`) |
| **OIDC SSO, SCIM, Widget & Multi-LLM Gateway (`§2.3`, `§3.3`, `§3.5`)** | — | **Core Built (`NR-1`–`NR-5`, `FE-4`)** — SSRF-safe OIDC discovery, `pk_live_...` HMAC widget keys, Shadow-DOM widget bundle, `LLMGateway` with `tenant_llm_providers` & `strict_privacy_mode` | `backend/services/oidc_service.py` (`L76-L159`, `L191-L888`), `backend/routers/api_keys.py` (`L15-L521`), `backend/services/llm_generation_service.py` (`L451-L1757`), `backend/routers/documents.py` (`L90-L1206`) | Layer OAuth MCP Server/Client (`SI-1`), Action Engine (`SI-3`), Channels (`SI-4`), Live ACL Sync (`SI-5`), Embed BI SDK + Bedrock/vLLM + Helm (`SI-6`) |
| **Embeddings, Cross-Encoder, BM25 & `SchemaLinker` (`4 GB` Runtime)** | — | **Baseline Built (`CE-1`, `CE-2`)** — `LocalMiniLMProvider` (`all-MiniLM-L6-v2`, `256` tokens), `GeminiEmbeddingProvider` (`text-embedding-004`), `OpenAIEmbeddingProvider`, FP32 `CrossEncoder` reranker, `BM25Okapi` (`bm25.pkl`), `DocumentChunk.parent_chunk_id`, and lexical `SchemaLinker` | `backend/services/embedding_provider.py` (`L27-L222`), `backend/search/hybrid.py` (`L58-L116`), `backend/search/bm25_index.py` (`L11-L139`), `backend/models.py` (`DocumentChunk`, `L415-L432`), `backend/services/sql_agent.py` (`SchemaLinker`, `L33-L287`) | Upgrade to ONNX INT8 `bge-small-en-v1.5`, persistent reranker pool, `bm25s` mmap, parent-child expansion, BYOK embeddings (`SI-1.3`), Hybrid Semantic `SchemaLinker` (`SI-2.1-A-T05`), and `IDSelectorBatch` / `SQ8` (`SI-5.1-B`) |

### 2.2 Concrete Codebase Gaps (`SI-I01` – `SI-I19`)

**Severity:** `P0` blocks enterprise procurement security, cost safety, or mutation safety; `P1` unlocks core vertical ACV & ecosystem leverage; `P2` addresses portability and deployment packaging.

| ID / Priority | Component & File | Current Behavior Observed at `2190064` | Commercial / Production Risk | Target Sprint |
|---|---|---|---|---|
| **`SI-I01 / P0`** | `backend/services/sql_engine.py` (`L305-L408`, `L779-L997`) | `UserDatabaseAccess` grants all-or-nothing access per DB connection; no intra-tenant Row-Level or Column-Level Security (`RLS`/`CLS`) AST predicates are injected | Regional managers or clinic staff with DB access can view all tenant rows or sensitive salary/SSN columns | [SI-2.2-A](#sprint-si-22-a) |
| **`SI-I02 / P0`** | `backend/services/sql_engine.py` (`L74-L82`, `L779-L997`) | Supports Postgres, MySQL/MariaDB, SQLite, and MongoDB only; no cloud warehouse drivers or pre-flight `EXPLAIN` / dry-run `bytes_scanned` caps exist | Unbounded NL-to-SQL scans on Snowflake/BigQuery risk severe customer billing spikes | [SI-2.1-A](#sprint-si-21-a), [SI-2.1-B](#sprint-si-21-b) |
| **`SI-I03 / P0`** | `backend/services/connectors/base.py` (`L26-L53`) | `BaseConnector.get_agent_tools()` exposes read-only lookup tools only; no policy engine, JSON-Schema validator, idempotency ledger, or HITL approval queue governs writes | Unguarded agent write actions risk duplicate refunds, unauthorized edits, or un-audited side effects | [SI-3.1-A](#sprint-si-31-a), [SI-3.1-C](#sprint-si-31-c) |
| **`SI-I04 / P0`** | `backend/routers/documents.py` (`L90-L1206`) | RAG visibility uses coarse tenant scope plus `publish_to_widgets`; `Document` / `DocumentChunk` carry no source-system user/group ACL metadata | Syncing HR/Finance SharePoint or Drive docs without mirrored ACLs risks leaking restricted passages across employees | [SI-5.1-B](#sprint-si-51-b) |
| **`SI-I05 / P1`** | `backend/routers/` | No OAuth 2.1 / scoped-token MCP Server exposes governed NL-to-SQL, glossary, joins, KPIs, or Hybrid RAG to external AI hosts | Enterprise teams using Claude, ChatGPT, or Cursor cannot query DataSpeakAI's governed semantic layer directly | [SI-1.1-A](#sprint-si-11-a) |
| **`SI-I06 / P1`** | `backend/services/connectors/` & `HybridAgentOrchestrator` | No embedded SSRF-safe MCP Client allows chat/voice agents to invoke external enterprise MCP tool servers | Agents remain limited to bespoke hardcoded integrations instead of the open MCP tool ecosystem | [SI-1.1-B](#sprint-si-11-b) |
| **`SI-I07 / P1`** | `backend/services/evaluation_service.py` (`L354-L395`), `FeedbackWorkspacePage.tsx` (`L143-L690`) | Runs single-prompt/single-model evaluations only; lacks 1-click multi-BYOK model-swap comparison matrix or pre-publish glossary/join regression warning | Enterprise admins hesitate to swap BYOK models or edit glossaries due to fear of silent SQL/RAG regressions | [SI-1.2-A](#sprint-si-12-a) |
| **`SI-I08 / P1`** | `backend/services/connectors/registry.py` (`L9-L30`) | Registers only `shopify`; Zendesk, Jira, HubSpot, and Salesforce BI sync + ticket-with-transcript escalation connectors are absent | Support agents cannot file enriched tickets or pull CRM account context during live escalations | [SI-3.1-B](#sprint-si-31-b) |
| **`SI-I09 / P1`** | `backend/routers/` | No Slack, Microsoft Teams, or WhatsApp Business channel adapters exist for conversational BI, digests, KPI alerts, or 2-way escalation handoffs | Internal teams must leave Slack/Teams to query BI; SMBs/clinics lack high-volume WhatsApp support | [SI-4.1-A](#sprint-si-41-a), [SI-4.1-B](#sprint-si-41-b), [SI-4.1-C](#sprint-si-41-c) |
| **`SI-I10 / P1`** | `backend/routers/documents.py` (`L612-L749`) | Knowledge base requires manual uploads; no OAuth refresh, incremental delta cursors, or deletion reconciliation exists for SharePoint, Drive, Notion, Confluence, or S3 | Stale HR policies, SOPs, and pricing sheets erode trust in Hybrid RAG answers | [SI-5.1-A](#sprint-si-51-a) |
| **`SI-I11 / P1`** | `backend/services/pii_service.py` (`L39-L292`) | Masks standard PII (SSN, email, phone, card) but lacks healthcare/fintech PHI patterns (`MRN`, `NPI`, `DEA`, `IBAN`, prose `DOB`) wired to `SecurityPolicy.pii_redaction_rules` | Regulated healthcare/financial buyers require configurable PHI/PCI pattern enforcement before LLM egress | [SI-2.2-B](#sprint-si-22-b) |
| **`SI-I12 / P1`** | `vite.widget.config.ts`, `backend/routers/api_keys.py` (`L15-L521`) | Standalone embed bundle ships chat/voice only; no white-label KPI dashboard or RLS-scoped "Ask Your Data" SDK exists | B2B SaaS customers cannot embed DataSpeakAI analytics inside their own customer-facing products | [SI-6.1-A](#sprint-si-61-a) |
| **`SI-I13 / P1`** | `backend/services/llm_generation_service.py` (`L451-L1757`) | `LLMGateway` supports Gemini, Groq, OpenRouter, Azure AI Foundry, and Ollama, but lacks `AWS Bedrock` (Converse API / SigV4) and authenticated `vLLM` zero-retention BYOK adapters | Healthcare/enterprise security reviews often mandate VPC-local or AWS Bedrock zero-training routing | [SI-6.2-A](#sprint-si-62-a) |
| **`SI-I14 / P2`** | `docker-compose.prod.yml`, `deploy/` | Deployment covers single-host Lightsail Compose only; no Kubernetes Helm chart, Terraform VPC module, or Open Semantic YAML (`dbt MetricFlow` / `OSI`) import/export exists | Regulated buyers fail vendor lock-in and self-hosted VPC deployment reviews | [SI-6.2-A](#sprint-si-62-a) |
| **`SI-I15 / P0`** | `backend/search/bm25_index.py` (`L11-L139`) | Pure-Python `BM25Okapi` serializes `bm25.pkl` via `pickle.load` | `pickle` deserialization risk on S3/R2 hydration and slow linear lexical scoring past 25k chunks | [SI-1.3-B](#sprint-si-13-b) |
| **`SI-I16 / P1`** | `backend/services/embedding_provider.py` (`L42-L222`) | `LocalMiniLMProvider` runs FP32 PyTorch `all-MiniLM-L6-v2` (`256`-token cap truncates breadcrumb-prefixed tables/chunks >180 words; ~450–650 MB RAM per container); `GeminiEmbeddingProvider` defaults to deprecated `text-embedding-004` without `taskType`; `EMBEDDING_PROVIDER` is global-only (no per-tenant BYOK or Azure `text-embedding-3-small` Matryoshka `dimensions=512`) | Clipped table/policy recall, ~1+ GB combined PyTorch overhead on `4 GB` Lightsail, and no zero-retention BYOK embedding isolation for `strict_privacy_mode` tenants | [SI-1.3-A](#sprint-si-13-a) |
| **`SI-I17 / P1`** | `backend/search/hybrid.py` (`L58-L116`), `backend/models.py` (`L427-L428`) | `get_cross_encoder()` runs FP32 PyTorch on CPU (~350–800 ms for 20 candidates); `cross_encoder_rerank()` spins up a new `ThreadPoolExecutor(max_workers=1)` per query and leaks orphaned CPU threads on `shutdown(wait=False)` timeouts; synthesis consumes isolated leaf chunks (`hierarchy_level=1`) without expanding `parent_chunk_id` (`hierarchy_level=0`) | Burst GIL contention, slow RAG reranking, and fragmented multi-clause policy/table context | [SI-1.3-B](#sprint-si-13-b) |
| **`SI-I18 / P0`** | `backend/routers/chat.py`, `backend/routers/documents.py` | FAISS top-40 hits are post-filtered in Python, while unquantized `IndexFlat` vectors + eager ingestion/ML imports share the `1536m` `api` container | **ACL filter starvation** (`0` hits when an employee is authorized for `< 5%` of SharePoint/Drive docs) and container OOM risk past 50k chunks | [SI-1.3-B](#sprint-si-13-b), [SI-5.1-B](#sprint-si-51-b) |
| **`SI-I19 / P1`** | `backend/services/sql_agent.py` (`L166-L251`) | `SchemaLinker.select_tables()` uses lexical word-boundary matching only | Fails to link natural-language business terms to cryptic/abbreviated tables (`fct_arr_rev_v3`, `dim_cust_acct`) on 200–1,000+ table Snowflake/BigQuery schemas | [SI-2.1-A](#sprint-si-21-a) |

---

<a id="decisions"></a>
## 3. Architecture & Compatibility Decisions + Trail Learnings Preserved

| Area | Target Decision | Why |
|---|---|---|
| **`BaseConnector` v2 Compatibility** | Add optional protocol mixins (`ActionCapableConnector`, `KnowledgeSyncCapableConnector`, `WarehouseCostEstimator`) in `backend/services/connectors/base.py` rather than breaking existing abstract methods | Keeps `FE-3` `ShopifyConnector` and all existing connector tests 100% green while giving new categories typed contracts |
| **OAuth 2.1 MCP Server & SSRF-Safe Client** | Expose Streamable HTTP / JSON-RPC MCP endpoints backed by scoped `mcp_live_...` / OAuth 2.1 PKCE tokens mapped directly to user RBAC, `UserDatabaseAccess`, RLS/CLS, and `pii_service.mask_for_llm_egress`. Validate all outbound MCP Client URLs through `oidc_service.validate_fetch_url()` | Grants ecosystem distribution inside Claude/ChatGPT/Cursor without introducing an un-governed shadow API or SSRF vector |
| **Pre-Flight `WarehouseCostGuard`** | Execute dialect-native cost estimates (BigQuery `dry_run=True`, Snowflake `EXPLAIN USING JSON`, ClickHouse/Postgres `EXPLAIN (FORMAT JSON)`) **before** `execute_safe_sql()` runs any warehouse query | Neutralizes the #1 enterprise data-team objection to AI-generated SQL (runaway warehouse bills) |
| **Deterministic AST RLS/CLS Compiler** | Compile tenant-defined `RowAccessPolicy` predicates from verified user/OIDC claims or signed `EmbedAnalyticsKey` context (never from LLM prompts or user query text) into `sqlglot` AST `WHERE` clauses across base tables, CTEs, joins, and subqueries, and reject unauthorized `ColumnAccessPolicy` references anywhere in the query AST | Eliminates prompt-bypass and join/subquery leakage while composing cleanly with `wrap_sql_with_limit()` CTE hoisting |
| **Declarative `GovernedActionEngine` + HITL** | Route all mutating third-party tools through a central policy engine enforcing Pydantic JSON-Schema validation, DB/Redis `idempotency_key` deduplication, policy mode (`auto_execute`, `require_human_approval`, `deny`), and immutable `AuditLog` entries | Moves platform ROI from passive Q&A to automated resolution without granting write access to analytical databases |
| **Signed Channel Adapters & Unified Threading** | Verify `X-Slack-Signature` (5-min replay window), MS Teams Bot Framework JWKS, and WhatsApp `X-Hub-Signature-256` before queuing async Celery turns mapped to existing `Conversation`, `SavedAnalysis`, `AlertRule`, and `SupportEscalation` models | Prevents webhook spoofing and keeps Slack/Teams identity bound to per-user RBAC + RLS/CLS |
| **Delta-Cursor Sync & Chunk-Level ACLs** | Reuse `documents._process_document()` for multi-modal extraction, track upstream cursors + deletions, store normalized `acl_principals_json` on both `Document` and `DocumentChunk`, and filter pre-rerank/pre-synthesis across chat, search, MCP, and channels | Guarantees zero-upload RAG freshness while preventing permission drift across FAISS, BM25, and `TenantIndexCache` |
| **Cryptographic B2B2C Embed SDK** | Mint short-lived HMAC embed sessions from server-to-server `EmbedAnalyticsKey` (`ek_live_...`) with mandatory `rls_context` claims; render `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` inside Shadow DOM reusing `appearance.ts` theme tokens | Enables safe white-label SaaS embedding where end-customers can never tamper with tenant or row-scope claims |
| **Single-Table Bedrock & vLLM BYOK** | Extend `LLMGateway` and `tenant_llm_providers` (with `strict_privacy_mode` eligibility) rather than introducing a second credential table | Keeps credential encryption, cooldowns, metering, and UI unified across all LLM providers |
| **Additive Helm/VPC + Open Semantics** | Package K8s Helm chart (`deploy/helm/dataspeak/`) and Terraform VPC reference alongside bidirectional `dbt MetricFlow` / `OSI` YAML import/export without touching `docker-compose.prod.yml` | Clears regulated procurement and anti-lock-in objections without disrupting the `4 GB` Lightsail production deployment |
| **ONNX INT8 `bge-small-en-v1.5` + Asymmetric Prefixes + BYOK Embeddings** | Replace FP32 PyTorch `all-MiniLM-L6-v2` (`256`-token cap) default with ONNX INT8 (`fastembed` / SentenceTransformers ONNX) `BAAI/bge-small-en-v1.5` (`384d`, `512` tokens; optional `Snowflake/snowflake-arctic-embed-s` and `intfloat/multilingual-e5-small`), upgrade Gemini to `gemini-embedding-001` (`RETRIEVAL_QUERY` / `RETRIEVAL_DOCUMENT`), enforce L2 normalization, and route per-tenant BYOK embeddings (including Azure OpenAI `text-embedding-3-small` `dimensions=512`) via atomic `(tenant_id, model_name)` swaps in `generation_manager.py` | Doubles local context window for breadcrumb-prefixed tables, cuts PyTorch RAM overhead by ~60–70%, improves retrieval quality (+7–10 MTEB points), and supports zero-retention cloud embeddings |
| **ONNX INT8 Reranker Pool, `bm25s` Mmap & Parent-Child Assembly** | Run ONNX INT8 Cross-Encoder (`mxbai-rerank-xsmall-v1` / quantized `bge-reranker-base` or `ms-marco-MiniLM-L-6-v2`) inside a persistent bounded worker pool (`max_length=512`), swap `rank_bm25` + `bm25.pkl` for memory-mapped `bm25s` (~50× faster, zero `pickle`), and expand matched `hierarchy_level=1` child chunks to `hierarchy_level=0` `parent_chunk_id` sections/tables at synthesis | Eliminates per-request `ThreadPoolExecutor` leaks and `pickle` deserialization risk while keeping multi-clause policy/table context intact |
| **Pre-Filtered ACLs (`IDSelectorBatch` / `pgvector`), `SQ8` & `api`/`worker` Split** | Pass authorized chunk-ID bitmaps via `faiss.IDSelectorBatch` *into* `index.search()` (with optional `pgvector` HNSW SQL `WHERE` filtering for external Postgres VPC deployments), auto-quantize FAISS indexes `> 50,000` vectors with `IndexScalarQuantizer` (`SQ8`, 4× lower RAM), and isolate `PyMuPDF`/`pdfplumber`/`scikit-learn`/`torch` out of steady-state `api` (`1536m`) imports into Celery `worker` (`1100m`) | Prevents ACL filter starvation at `< 5%` selectivity and protects the `4 GB` Lightsail `api` container from OOM crashes |
| **Hybrid Semantic `SchemaLinker`** | Embed `TableMetadata` + `ColumnMetadata` + `GlossaryTerm` descriptions with the shared in-memory ONNX bi-encoder so `SchemaLinker.select_tables()` combines lexical + semantic cosine ranking in `< 15ms` | Accurately prunes 200–1,000+ table abbreviated Snowflake/BigQuery schemas without extra LLM round-trips |

> **Operational Rules Preserved from `.trail/learnings/`:**
> 1. **Single BYOK table & request scope (`l-9672e62a`):** All new LLM providers (`aws_bedrock`, `vllm`) extend `tenant_llm_providers` (never create a parallel credentials table) and propagate org/member context through `services/llm_scope.py` (`set_llm_scope`).
> 2. **CTE hoisting & MySQL timeouts (`2026-12-08-hoist-sql-ctes-above-limit-wrapper-phalwari.md`):** AST-level RLS/CLS rewriting must execute **before** `wrap_sql_with_limit()` hoists top-level `WITH` / `WITH RECURSIVE` CTEs; preserve `max_statement_time = 10.0` and `_apply_optional_mysql_statement_timeout`.
> 3. **Progressive sidebar & `PageShell` (`2026-12-17-hp2-4-1-b-adds-focused-umer.md`):** Keep all 22 sidebar items / 23 routes intact under the `Focused (Core 8)` / `All (22)` switch; attach new UI views inside existing hubs and `PageSubNav` bars rather than adding top-level sidebar clutter, and never strip `.csv-hero`/`.csv-canvas` from `CsvAnalyticsPage`.
> 4. **Lightsail `4 GB` caps & LF line endings (`2026-12-09-co-located-lightsail-4-gb-postgres-phalwari.md`):** Preserve `docker-compose.prod.yml` memory limits, Redis `volatile-lru`, and strict LF (`\n`) line endings on `deploy/*.sh` and `deploy/Caddyfile`.
> 5. **Guarded Alembic migrations (`2026-12-03-alembic-env-py-must-preserve-existing-phalwari.md`):** Guard every table/column addition in `033`–`038` with `sa.inspect(bind).has_table(...)` / `has_column(...)`, preserve `disable_existing_loggers=False` in `backend/migrations/env.py`, and keep `alembic heads` strictly at a single linear head.

---

<a id="coordination"></a>
## 4. The 3-Tenant Multi-Vertical Expansion Testbed & Multi-Agent Ownership

### 4.1 3-Tenant Vertical Wedge Matrix

All `SI-*` phases are validated against the established 3-tenant testbed extended via `--profile si-expansion`:

| Tenant & Wedge | New Connectors / Channels Exercised | Governance, Security & Capability Scenarios |
|---|---|---|
| **`CloudPulse` B2B SaaS** *(Track A Wedge)* | Mock Snowflake & BigQuery `EXPLAIN` plans + 250-table abbreviated catalog; OAuth MCP client persona; Slack & MS Teams BI + KPI alert bindings; Notion/Drive sync with group ACLs (`engineering`, `executive`, `2%` selectivity test) | Territory RLS (`region = 'NA'` vs `'EMEA'`); BYOK model-swap matrix (system vs org key); Hybrid Semantic `SchemaLinker`; B2B2C `<dataspeak-kpi-dashboard>` embed session scoped to `customer_org_id = 'acme_corp'` |
| **`NorthStar` Commerce** *(Track B Wedge)* | Shopify (`FE-3`) + Zendesk & Jira connectors; WhatsApp Business Cloud webhook (optional `intfloat/multilingual-e5-small` `384d`/`512`-token path); Slack `#support-approvals` interactive Block Kit cards | `GovernedActionEngine` thresholds (`initiate_shopify_return`: auto `< $50`, HITL `>= $50`); `create_zendesk_ticket` attaching full voice/chat transcript; `idempotency_key` duplicate-retry guard |
| **`MedVista` Clinical Group** *(Track C Wedge)* | Clinic appointment reschedule signed webhook action; `AWS Bedrock` / `vLLM` zero-retention BYOK stubs + Azure OpenAI `text-embedding-3-small` (`dimensions=512`) | Intra-tenant RLS (`clinic_id` per provider/staff) + CLS blocking `compensation` & raw `ssn` projections; HIPAA PHI regex redaction (`MRN`, `NPI`, `DEA`); `512`-token parent-child table assembly; Helm/VPC deployment lint & Open Semantic YAML round-trip |

### 4.2 Developer & AI Agent Ownership Table

| Role | Main Ownership | Shared-File Serialization Rule |
|---|---|---|
| **Release integrator** | Phase mapping, `todo.md`, `CHANGELOG.md`, release gates, Alembic head numbering | Serializes edits to `backend/models.py`, `backend/schemas.py`, `backend/main.py`, and `backend/migrations/versions/` |
| **Interoperability, MCP & Retrieval Runtime owner** | `mcp_service.py`, `mcp_server.py`, `mcp_client_service.py`, `embedding_provider.py`, `hybrid.py`, `bm25_index.py`, `evaluation_service.py` matrix, `FeedbackWorkspacePage.tsx` | Coordinates `AICredentialsPage.tsx` tab changes with LLM Gateway owner |
| **Data plane & Warehouse/RLS owner** | Warehouse dialects, `warehouse_cost_guard.py`, `rls_cls_service.py`, `pii_service.py` PHI packs, `DatabasesPage.tsx` | Serializes changes to `backend/services/sql_engine.py` |
| **Governed Actions & Channels owner** | `action_engine.py`, Zendesk/Jira/HubSpot/Salesforce connectors, `routers/channels.py`, `services/channels/*`, HITL queue UI | Coordinates `VoiceSupportPage.tsx` & `ChatbotWidgetPage.tsx` updates |
| **Live Knowledge Sync & ACL owner** | `services/knowledge_sync/*`, chunk ACL filtering in `hybrid.py` & `documents.py`, sync status UI | Coordinates `UploadDocumentsPage.tsx` & `KnowledgeBasePage.tsx` |
| **Embed SDK & VPC/Helm owner** | `src/embed/`, `vite.embed.config.ts`, `embed_analytics.py`, `deploy/helm/dataspeak/`, `semantic_interchange.py`, Bedrock/vLLM adapters | Preserves `docker-compose.prod.yml` and `tenant_llm_providers` single-table rule |
| **QA / Benchmark reviewer** | `tests/test_si*.py`, `si_expansion_benchmark_v1.json`, `run_si_evals.py`, CI gates | Reviews adversarial security, bypass, and negative cases in parallel |

---

<a id="phase-si-0"></a>
## 5. `SI-R1` / Phase `SI-0` — Post-`v1.10.3` Baseline Probes, `BaseConnector` v2 Contract & 3-Vertical Fixtures

**Outcome:** Typed backward-compatible `BaseConnector` v2 mixins, reproducible baseline gap probes, and 3-vertical seed fixtures + 110-case benchmark ready for `SI-1`–`SI-6`.

### Milestone `SI-0.1` — Connector v2 Protocols & Expansion Testbed

<a id="sprint-si-01-a"></a>
#### Sprint `SI-0.1-A` — `BaseConnector` v2 Protocol Mixins & Baseline Gap Probes

**Owner:** Release integrator & QA reviewer.  
**Dependencies:** None (`2190064` / `v1.10.3` baseline).  
**Issues:** `SI-I01`–`SI-I19`.  
**Targets:** `backend/services/connectors/base.py`, `tests/test_si0_baseline_probes.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-0.1-A-T01` | Add optional typing `Protocol` / mixin interfaces to `backend/services/connectors/base.py`: `ActionCapableConnector` (`list_action_specs()`, `execute_action()`), `KnowledgeSyncCapableConnector` (`sync_knowledge_delta()`, `list_acl_principals()`), and `WarehouseCostEstimator` (`estimate_query_cost()`) without modifying existing abstract methods on `BaseConnector` | Backward-compatible `BaseConnector` v2 contract (`ShopifyConnector` stays green unchanged) |
| `SI-0.1-A-T02` | Add offline pytest probes in `tests/test_si0_baseline_probes.py` documenting baseline gaps: missing intra-tenant RLS predicate injection, unestimated warehouse dialect hook, missing MCP routes, missing chunk ACL filtering, missing idempotency ledger, `256`-token embedding truncation, `bm25.pkl` pickle usage, and `2%`-selectivity ACL post-filter starvation | Reproducible `< 5s` offline baseline probe suite |
| `SI-0.1-A-T03` | Add `tests/test_si0_connector_v2_contract.py` verifying `ConnectorRegistry` continues registering and running `ShopifyConnector` plus mock v2 mixin implementations cleanly | Contract compatibility test suite |

**Acceptance:** Existing `tests/test_fe3_shopify_connector.py` passes unmodified; `SI-0` baseline probes execute offline in `< 5s`.

<a id="sprint-si-01-b"></a>
#### Sprint `SI-0.1-B` — 3-Vertical Seed Profile & `si_expansion_benchmark_v1.json`

**Owner:** Data / QA reviewer.  
**Dependencies:** `SI-0.1-A`.  
**Issues:** Testbed prep for `SI-1`–`SI-6`.  
**Targets:** `backend/scripts/seed_enterprise_tenants.py`, `tests/fixtures/si_expansion_benchmark_v1.json`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-0.1-B-T01` | Add `--profile si-expansion` to `backend/scripts/seed_enterprise_tenants.py` seeding Track A/B/C fixtures: RLS user attributes (`region`, `clinic_id`), mock warehouse cost plans, 250-table abbreviated Snowflake metadata, Zendesk/Jira/HubSpot mock stores, Drive/Notion ACL documents (`2%` selectivity fixture), and B2B2C `EmbedAnalyticsKey` sample metadata | Deterministic `< 15s` multi-vertical seed extension |
| `SI-0.1-B-T02` | Author `tests/fixtures/si_expansion_benchmark_v1.json` (**110 golden cases**): 15 MCP scope/RBAC cases, 15 warehouse cost-guard cases, 20 adversarial RLS/CLS AST bypass cases, 15 HITL/idempotency action cases, 10 channel HMAC/replay cases, 15 source-ACL RAG retrieval cases (incl. `2%`-selectivity starvation assertions), 10 long-table / multi-clause `512`-token parent-child RAG cases, and 10 250-table abbreviated warehouse `SchemaLinker` cases | Versioned 110-case expansion benchmark |
| `SI-0.1-B-T03` | Validate fixture schema and tenant isolation invariants via `tests/test_si0_seed_profile.py` | Verified testbed ready for `SI-1`–`SI-6` |

**Acceptance:** `--profile si-expansion` runs idempotently on SQLite/local mode and validates all 110 golden cases cleanly.

---

<a id="phase-si-1"></a>
## 6. `SI-R1` / Phase `SI-1` — OAuth MCP Server & Client (`§2.3`), BYOK Regression Suite (`§3.4`) & ONNX INT8 Retrieval Runtime Modernization

**Outcome:** Enterprise users query DataSpeakAI's governed semantic layer directly inside Claude, ChatGPT, or Cursor via OAuth-scoped MCP while honoring RBAC/RLS/PII rules; agents invoke external SSRF-safe MCP tools; admins benchmark BYOK model swaps in one click; and the retrieval runtime moves to `4 GB`-safe ONNX INT8 `BAAI/bge-small-en-v1.5`, persistent Cross-Encoder reranking, pickle-free `bm25s`, and Small-to-Big parent-child assembly.

### Milestone `SI-1.1` — OAuth MCP Server & Embedded MCP Client

<a id="sprint-si-11-a"></a>
#### Sprint `SI-1.1-A` — OAuth 2.1 Scoped MCP Server

**Owner:** Interoperability & MCP owner.  
**Dependencies:** `SI-0.1-A`, `SI-0.1-B`.  
**Issues:** `SI-I05`.  
**Targets:** `backend/migrations/versions/033_mcp_oauth_and_byok_eval_matrix.py`, `backend/models.py`, `backend/schemas.py`, `backend/services/mcp_service.py`, `backend/routers/mcp_server.py`, `backend/main.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-1.1-A-T01` | Author guarded additive migration `033_mcp_oauth_and_byok_eval_matrix` adding `McpAccessToken` (hashed token, `scopes_json`, `user_id`, `tenant_id`, `expires_at`, `revoked_at`), `McpExternalServer` (endpoint URL, encrypted auth header, `enabled`, `allowed_tools_json`), `EvaluationMatrixRun` (grouping multi-model run IDs + baseline metadata), and nullable `TenantSettings` embedding override columns (`embedding_provider_override`, `embedding_model_override`, `embedding_dimensions`) | Single-head migration `033` passing upgrade/downgrade |
| `SI-1.1-A-T02` | Implement OAuth 2.1 PKCE / scoped `mcp_live_...` token issuance, introspection, rotation, and revocation mapped directly to user RBAC (`mcp:sql:read`, `mcp:rag:read`, `mcp:glossary:read`, `mcp:insights:read`) | Scoped MCP authentication layer |
| `SI-1.1-A-T03` | Implement Streamable HTTP / JSON-RPC MCP Server (`POST /api/mcp`, `GET /.well-known/oauth-protected-resource`) exposing 4 governed tools: `query_governed_sql`, `search_hybrid_rag`, `list_business_glossary`, and `get_kpi_insights` | Standard MCP-compliant server endpoint |
| `SI-1.1-A-T04` | Enforce `UserDatabaseAccess`, `pii_service.mask_for_llm_egress()`, `UsageLedger` quota reservation, and `AuditLog` tracking on every MCP tool invocation; verify via `tests/test_si1_mcp_server.py` | Zero unmasked PII or unauthorized DB access via MCP |

**Acceptance:** External MCP client discovers tools, executes `query_governed_sql` and `search_hybrid_rag` under user scopes, blocks missing scopes (`403`), and masks PII before serialization.

<a id="sprint-si-11-b"></a>
#### Sprint `SI-1.1-B` — Embedded SSRF-Safe MCP Client & UI Hub

**Owner:** Interoperability & MCP owner.  
**Dependencies:** `SI-1.1-A`.  
**Issues:** `SI-I06`.  
**Targets:** `backend/services/mcp_client_service.py`, `backend/services/hybrid_agent_service.py`, `src/app/pages/dashboard/AICredentialsPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-1.1-B-T01` | Build `McpClientService` discovering and invoking external MCP server tools with `oidc_service.validate_fetch_url()` SSRF guards, strict per-call timeout (`<= 10s`), response size cap, and encrypted bearer/API headers | SSRF-safe external MCP client |
| `SI-1.1-B-T02` | Register tenant-approved external read-only MCP tools inside `HybridAgentOrchestrator` (`backend/services/hybrid_agent_service.py`) gated by `MCP_CLIENT_TOOLS_ENABLED` and `tenant_id` scope | Chat/voice agents invoke approved external MCP tools |
| `SI-1.1-B-T03` | Add an **MCP Interoperability** tab inside `AICredentialsPage.tsx` (preserving `HP2-4.1-B` sidebar) for generating/revoking `mcp_live_...` tokens, copying Claude/Cursor config snippets, and registering external MCP servers | Self-serve MCP UI inside existing hub |

**Acceptance:** Private/link-local MCP server URLs (`169.254.169.254`, `127.0.0.1`) are blocked; authorized external MCP tools execute inside `HybridAgentOrchestrator` with trace logging.

### Milestone `SI-1.2` — BYOK Model-Swap & Glossary Regression Matrix (`§3.4`)

<a id="sprint-si-12-a"></a>
#### Sprint `SI-1.2-A` — One-Click Multi-Model Comparison & Glossary Preflight

**Owner:** Interoperability & MCP owner.  
**Dependencies:** `SI-1.1-A-T01`.  
**Issues:** `SI-I07`.  
**Targets:** `backend/services/evaluation_service.py`, `backend/routers/evaluations.py`, `backend/routers/glossary.py`, `src/app/pages/dashboard/FeedbackWorkspacePage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-1.2-A-T01` | Implement `POST /api/evaluations/matrix-runs` executing any frozen `EvaluationDataset` asynchronously across 2–4 candidate `(provider, model, key_source)` tuples (system vs `tenant_llm_providers` BYOK keys) inside Celery/background workers | Side-by-side multi-model matrix runner |
| `SI-1.2-A-T02` | Compute exact per-candidate SQL Execution Accuracy (`EX`, `1e-4` float tolerance reusing `benchmarks/pillars/pillar1_sql.py` comparator), Citation Faithfulness, Abstention Accuracy, P95 latency, and USD cost delta from `LlmRequestUsage` | Quantitative model-swap scorecard |
| `SI-1.2-A-T03` | Add lightweight glossary/join regression preflight hook (`POST /api/evaluations/preflight-check`) flagging any `GlossaryTerm` or `ApprovedJoin` edit that regresses golden SQL `EX` | Safe glossary/semantic change guardrail |
| `SI-1.2-A-T04` | Upgrade `FeedbackWorkspacePage.tsx` with a **BYOK Model-Swap Matrix** panel displaying side-by-side deltas and regression badges (with Vitest coverage) | 1-click regression UI for enterprise admins |

**Acceptance:** Matrix run compares 2+ candidate models on a golden dataset, reconciles token costs accurately, and flags synthetic SQL regressions clearly in the UI.

### Milestone `SI-1.3` — ONNX INT8 Embeddings, Reranker Pool, `bm25s` & Parent-Child RAG Modernization

<a id="sprint-si-13-a"></a>
#### Sprint `SI-1.3-A` — ONNX INT8 `bge-small-en-v1.5`, Asymmetric Prefixes & Per-Tenant BYOK Cloud Embeddings

**Owner:** Interoperability, MCP & Retrieval Runtime owner.  
**Dependencies:** `SI-1.1-A-T01`.  
**Issues:** `SI-I16`.  
**Targets:** `backend/services/embedding_provider.py`, `backend/search/generation_manager.py`, `backend/scripts/migrate_embeddings.py`, `backend/requirements.txt`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-1.3-A-T01` | Add ONNX INT8 local bi-encoder runtime (`fastembed` / `onnxruntime` without loading `torch` in `api`) defaulting new indexes to `BAAI/bge-small-en-v1.5` (`384d`, `512` tokens; supporting `Snowflake/snowflake-arctic-embed-s` and `intfloat/multilingual-e5-small`), preserving legacy `all-MiniLM-L6-v2` reads and extending `backend/scripts/migrate_embeddings.py` for zero-downtime `(tenant_id, model_name)` generation swaps via `generation_manager.py` | `4 GB`-safe `512`-token ONNX INT8 default embedder + zero-downtime migration path |
| `SI-1.3-A-T02` | Add asymmetric query/document instruction prefixes + explicit L2 vector normalization across providers, and upgrade `GeminiEmbeddingProvider` (`backend/services/embedding_provider.py` `L70-L143`) from deprecated `text-embedding-004` to `gemini-embedding-001` with `taskType: "RETRIEVAL_QUERY"` vs `"RETRIEVAL_DOCUMENT"` | Higher retrieval `Recall@5` & cosine-consistent embeddings |
| `SI-1.3-A-T03` | Wire per-tenant BYOK embedding routing via `tenant_llm_providers` + `TenantSettings` (`embedding_provider_override`, `embedding_model_override`, `embedding_dimensions` from migration `033`), adding `AzureOpenAIEmbeddingProvider` (`text-embedding-3-small`, Matryoshka `dimensions=512`) for `strict_privacy_mode` enterprise tenants | Per-tenant zero-retention cloud embeddings |
| `SI-1.3-A-T04` | Verify `512`-token zero-truncation on breadcrumb-prefixed markdown tables, L2 normalization, atomic generation swap, and per-tenant BYOK embedding isolation in `tests/test_si1_onnx_embeddings_and_byok.py` | Verified embedding modernization suite |

**Acceptance:** Breadcrumb-prefixed tables up to `512` tokens embed without silent truncation; `GeminiEmbeddingProvider` uses `gemini-embedding-001` with task types; `strict_privacy_mode` tenants isolate embeddings on their Azure BYOK key cleanly.

<a id="sprint-si-13-b"></a>
#### Sprint `SI-1.3-B` — ONNX INT8 Cross-Encoder Pool, Pickle-Free `bm25s`, Parent-Child RAG & `api`/`worker` Memory Split

**Owner:** Interoperability, MCP & Retrieval Runtime owner.  
**Dependencies:** `SI-1.3-A`.  
**Issues:** `SI-I15`, `SI-I17`, `SI-I18`.  
**Targets:** `backend/search/hybrid.py`, `backend/search/bm25_index.py`, `backend/routers/chat.py`, `backend/services/mcp_service.py`, `tests/test_si1_reranker_bm25s_parent_rag.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-1.3-B-T01` | Upgrade `get_cross_encoder()` and `cross_encoder_rerank()` (`backend/search/hybrid.py` `L58-L116`) to ONNX INT8 (`mxbai-rerank-xsmall-v1` or quantized `bge-reranker-base` / `ms-marco-MiniLM-L-6-v2`) running on a **persistent bounded worker pool** with explicit `max_length=512` truncation (eliminating per-query `ThreadPoolExecutor` creation and orphaned timeout threads) | Fast (`<= 120ms` P95) leak-free CPU reranker |
| `SI-1.3-B-T02` | Replace pure-Python `BM25Okapi` + `pickle.load` (`bm25.pkl`) in `backend/search/bm25_index.py` (`L11-L139`) with **`bm25s`** memory-mapped (`mmap`) NumPy/SciPy artifacts (`0` `pickle` files; automatic rebuild fallback for legacy generations) | ~50× faster, pickle-free lexical index |
| `SI-1.3-B-T03` | Implement **Small-to-Big (Parent-Child) Context Assembly** using existing `DocumentChunk.parent_chunk_id` / `hierarchy_level` (`backend/models.py` `L427-L428`): retrieve & rerank `hierarchy_level == 1` child chunks, then deduplicate and expand to `hierarchy_level == 0` parent sections / full markdown tables within a bounded synthesis token cap across `chat.py`, `mcp_service.py`, and `channels/` | Complete multi-clause policy & table synthesis context |
| `SI-1.3-B-T04` | Enforce `api` (`1536m`) vs Celery `worker` (`1100m`) memory separation (keeping `PyMuPDF`, `pdfplumber`, `scikit-learn`, and `torch` out of `api` steady-state `sys.modules`) and verify `>= 55%` model RSS reduction + P95 rerank `<= 120ms` in `tests/test_si1_reranker_bm25s_parent_rag.py` | Production-verified `4 GB` Lightsail memory budget |

**Acceptance:** Steady-state `api` process loads zero `torch`/`fitz`/`pdfplumber`/`sklearn` modules; `bm25s` performs `0` `pickle.load` calls; 20-candidate ONNX INT8 reranking completes in `<= 120ms` P95 with zero orphaned threads.

---

<a id="phase-si-2"></a>
## 7. `SI-R2` / Phase `SI-2` — Cloud Data Warehouses with Cost Guardrails (`§2.1`) & Intra-Tenant RLS/CLS + PHI Redaction (`§3.1`)

**Outcome:** Mid-market and regulated enterprise teams connect Snowflake, BigQuery, Databricks SQL, Redshift, or ClickHouse safely with pre-flight byte-scan cost caps, enforce deterministic intra-tenant Row/Column-Level Security inside the `sqlglot` AST, and mask healthcare/fintech PHI before any LLM egress.

### Milestone `SI-2.1` — Cloud Data Warehouse Connectors & Cost Guardrails

<a id="sprint-si-21-a"></a>
#### Sprint `SI-2.1-A` — Warehouse Dialects, Auth & Catalog Profiling

**Owner:** Data plane & Warehouse/RLS owner.  
**Dependencies:** `SI-0.1-A`.  
**Issues:** `SI-I02`.  
**Targets:** `backend/migrations/versions/034_rls_cls_and_warehouse_cost_policies.py`, `backend/models.py`, `backend/services/sql_engine.py`, `backend/services/schema_profiler.py`, `backend/requirements.txt`, `src/app/pages/dashboard/DatabasesPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-2.1-A-T01` | Author guarded additive migration `034_rls_cls_and_warehouse_cost_policies` adding `DatabaseConnection.max_bytes_scanned` (nullable `BigInteger`), `DatabaseConnection.warehouse_auth_json_encrypted`, `RowAccessPolicy`, and `ColumnAccessPolicy` tables | Single-head migration `034` |
| `SI-2.1-A-T02` | Add optional lazy-imported dialect adapters and `sqlglot` dialect mappings for **Snowflake** (key-pair/OAuth), **Google BigQuery** (service account JSON), **Databricks SQL** (PAT/OAuth), **Amazon Redshift** (IAM/read-only), and **ClickHouse** (HTTPS read-only) with Fernet-encrypted credentials | 5 read-only cloud warehouse connectors |
| `SI-2.1-A-T03` | Extend `schema_profiler.py` catalog sync with warehouse-safe metadata introspection (`INFORMATION_SCHEMA` / `system.columns` without full table scans) and enum profiling guards | Low-cost schema discovery for large warehouses |
| `SI-2.1-A-T04` | Add warehouse connection type cards, key-pair/service-account inputs, and `Max Bytes Scanned` budget field to `DatabasesPage.tsx` | Self-serve warehouse onboarding UI |
| `SI-2.1-A-T05` | Upgrade `SchemaLinker.select_tables()` (`backend/services/sql_agent.py` `L166-L251`) to **Hybrid Semantic `SchemaLinker`**: embed `TableMetadata` + `ColumnMetadata` + `GlossaryTerm` descriptions with the shared ONNX INT8 bi-encoder (cached per `(connection_id, schema_hash)`), fusing lexical + cosine similarity in `< 15ms` to prune 200–1,000+ table abbreviated Snowflake/BigQuery schemas accurately | High-recall `< 15ms` semantic table pruning for enterprise warehouses |

**Acceptance:** All 5 warehouse dialect configs validate, encrypt credentials at rest, reject write SQL via `validate_read_only_sql()`, generate valid dialect-specific SQL in unit tests, and achieve `>= 95%` top-`12` recall on 250-table abbreviated schemas via Hybrid Semantic `SchemaLinker`.

<a id="sprint-si-21-b"></a>
#### Sprint `SI-2.1-B` — Pre-Flight `WarehouseCostGuard`

**Owner:** Data plane & Warehouse/RLS owner.  
**Dependencies:** `SI-2.1-A`.  
**Issues:** `SI-I02`.  
**Targets:** `backend/services/warehouse_cost_guard.py`, `backend/services/sql_engine.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-2.1-B-T01` | Implement `WarehouseCostGuard.estimate_and_check()` supporting BigQuery `dry_run=True` (`totalBytesProcessed`), Snowflake `EXPLAIN USING JSON` (partitions/bytes), Redshift/Postgres `EXPLAIN (FORMAT JSON)`, and ClickHouse `EXPLAIN ESTIMATE` | Pre-execution bytes/cost estimator |
| `SI-2.1-B-T02` | Integrate `WarehouseCostGuard` into `execute_safe_sql()` prior to query execution: block queries exceeding `DatabaseConnection.max_bytes_scanned` or `TenantBudgetPolicy` and return an actionable error suggesting date/partition filters | Zero runaway warehouse query bills |
| `SI-2.1-B-T03` | Add `tests/test_si2_warehouse_cost_guard.py` verifying dry-run caps, unestimated-query policy (`block_all_unestimated`), and CTE hoisting compatibility | Verified cost guardrail regression suite |

**Acceptance:** Any simulated warehouse query whose estimated scan exceeds `max_bytes_scanned` is blocked **before** execution with structured cost metadata in `EngineTrace`.

### Milestone `SI-2.2` — Intra-Tenant RLS/CLS AST Compiler & PHI Redaction

<a id="sprint-si-22-a"></a>
#### Sprint `SI-2.2-A` — Deterministic `sqlglot` AST RLS/CLS Compiler

**Owner:** Data plane & Warehouse/RLS owner.  
**Dependencies:** `SI-2.1-A-T01`.  
**Issues:** `SI-I01`.  
**Targets:** `backend/services/rls_cls_service.py`, `backend/services/sql_engine.py`, `backend/services/mcp_service.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-2.2-A-T01` | Implement `RowAccessPolicy` evaluation resolving trusted subject attributes strictly from authenticated user record, OIDC/SCIM group claims, or verified `EmbedAnalyticsKey.rls_context` (never from LLM prompts or raw user text) | Tamper-proof RLS attribute resolver |
| `SI-2.2-A-T02` | Build `rls_cls_service.apply_rls_and_cls_ast(sql, dialect, policies, context)` using `sqlglot` to inject parameterized `WHERE` predicates on **every** referenced base table (including CTEs, joins, subqueries, self-joins, and `UNION` branches) **before** `wrap_sql_with_limit()` hoists top-level CTEs | Fail-closed intra-tenant RLS compiler |
| `SI-2.2-A-T03` | Enforce `ColumnAccessPolicy` across `SELECT`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`, and wildcard (`SELECT *`) expansion: reject or explicitly expand authorized columns only | Inference-proof intra-tenant CLS enforcement |
| `SI-2.2-A-T04` | Wire `apply_rls_and_cls_ast()` across `execute_safe_sql()`, `ChatPage`, `BusinessInsightsPage`, `SavedAnalyses`, `mcp_service.py`, and `channels/` so zero alternate path bypasses RLS/CLS | Single mandatory RLS/CLS choke point |

**Acceptance:** Every query from a scoped user (`region = 'NA'` or `clinic_id = 7`) compiles with the enforced predicate on all aliases/subqueries, and `SELECT *` cannot leak restricted columns.

<a id="sprint-si-22-b"></a>
#### Sprint `SI-2.2-B` — Regulated PHI/Fintech Redaction & Adversarial Bypass Suite

**Owner:** Data plane & QA reviewer.  
**Dependencies:** `SI-2.2-A`.  
**Issues:** `SI-I01`, `SI-I11`.  
**Targets:** `backend/services/pii_service.py`, `backend/routers/governance_policies.py`, `src/app/pages/dashboard/RlsClsPoliciesPanel.tsx`, `tests/test_si2_rls_cls_adversarial.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-2.2-B-T01` | Extend `pii_service.py` with configurable regulated packs driven by `SecurityPolicy.pii_redaction_rules`: Healthcare PHI (`MRN`, `NPI`, `DEA`, prose `DOB`, patient IDs) and Fintech (`IBAN`, routing numbers, account tokens) applied before LLM egress | Regulated vertical PHI/PCI masking |
| `SI-2.2-B-T02` | Add CRUD API (`backend/routers/governance_policies.py`) and **RLS/CLS Policies** sub-view inside the Data Governance `PageSubNav` (keeping `HP2-4.1-B` Focused sidebar clean) with live dry-run SQL preview | Admin policy management & preview UI |
| `SI-2.2-B-T03` | Ship `tests/test_si2_rls_cls_adversarial.py` testing **40 adversarial bypass queries** (nested CTEs, `UNION ALL`, correlated subqueries, table aliases, window functions, `HAVING` inference, `SELECT *`) | `40/40` adversarial RLS/CLS test gate |

**Acceptance:** `40/40` adversarial bypass queries either receive enforced predicates or fail closed (`403`); outbound LLM prompts contain `0` unmasked PHI tokens.

---

<a id="phase-si-3"></a>
## 8. `SI-R3` / Phase `SI-3` — Governed Action Engine with HITL (`§3.2`) & CRM / Ticketing Connectors (`§2.5`)

**Outcome:** Customer-facing chat/voice/WhatsApp agents transition from passive FAQ bots into transactional support agents able to check live CRM/ticket context, file Zendesk/Jira escalations with transcripts, and execute policy-checked returns or webhook bookings with Human-in-the-Loop (HITL) approval.

### Milestone `SI-3.1` — Governed Action Engine, CRM/Ticketing Connectors & HITL Queue

<a id="sprint-si-31-a"></a>
#### Sprint `SI-3.1-A` — `GovernedActionEngine`, Policies & Idempotency Ledger

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-0.1-A`.  
**Issues:** `SI-I03`.  
**Targets:** `backend/migrations/versions/035_governed_action_engine_and_hitl.py`, `backend/models.py`, `backend/services/action_engine.py`, `backend/routers/actions.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-3.1-A-T01` | Author guarded additive migration `035_governed_action_engine_and_hitl` adding `ActionPolicy` (`action_name`, `provider`, `mode` [`auto_execute`/`require_human_approval`/`deny`], `max_auto_amount`, `min_confidence`, `allowed_channels_json`), `ActionExecutionLedger` (`idempotency_key` unique per tenant, `payload_hash`, `status`, `result_json`), and `ActionApprovalRequest` (`pending`/`approved`/`rejected`/`expired`, `approver_id`) | Single-head migration `035` |
| `SI-3.1-A-T02` | Build `GovernedActionEngine` (`backend/services/action_engine.py`) enforcing: (1) strict Pydantic/JSON-Schema parameter validation, (2) `idempotency_key` deduplication returning cached outcome on retries, (3) dollar/confidence threshold evaluation, (4) `require_human_approval` pausing into `ActionApprovalRequest`, and (5) immutable `AuditLog` entries | Safe, auditable external write boundary |
| `SI-3.1-A-T03` | Expose `GET/PUT /api/actions/policies`, `GET /api/actions/approvals`, and `POST /api/actions/approvals/{id}/{approve|reject}` (restricted to authorized managers) | Complete action governance REST API |
| `SI-3.1-A-T04` | Add `tests/test_si3_action_engine.py` verifying schema rejection, retry idempotency, threshold-based HITL pause, and denial of disallowed channels | Verified mutation safety suite |

**Acceptance:** Duplicate action calls with the same `idempotency_key` execute the upstream API **exactly once**; actions above `max_auto_amount` pause cleanly in `ActionApprovalRequest`.

<a id="sprint-si-31-b"></a>
#### Sprint `SI-3.1-B` — Zendesk, Jira, HubSpot & Salesforce Hybrid Connectors

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-3.1-A`, `SI-0.1-A`.  
**Issues:** `SI-I08`.  
**Targets:** `backend/services/connectors/zendesk_connector.py`, `jira_connector.py`, `hubspot_connector.py`, `salesforce_connector.py`, `registry.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-3.1-B-T01` | Implement `ZendeskConnector` & `JiraConnector` on `ConnectorRegistry`: sync tickets/issues into isolated per-tenant SQLite warehouses (`./data/sqlite_dbs/`) for BI dashboards + expose `create_zendesk_ticket` / `create_jira_issue` actions attaching AI summary and call/chat transcript | Hybrid BI + transcript-enriched ticketing |
| `SI-3.1-B-T02` | Implement `HubSpotConnector` & `SalesforceConnector` on `ConnectorRegistry`: sync deals/accounts/contacts (`is_pii=True` flags) into isolated SQLite warehouses + expose read-only `lookup_crm_account` support tool | Plug-and-play CRM analytics & support context |
| `SI-3.1-B-T03` | Extend `ShopifyConnector` with `initiate_shopify_return` (`ActionCapableConnector`, auto `< $50`, HITL `>= $50`) and add generic signed `reschedule_appointment_webhook` action for clinic/service tenants (`MedVista`) | Track B & Track C flagship action tools |
| `SI-3.1-B-T04` | Add deterministic offline mock tests in `tests/test_si3_crm_ticketing_connectors.py` covering rate-limit backoff, webhook replay safety, and PII masking on synced CRM contacts | Verified connector & tool suite |

**Acceptance:** All 4 new connectors register cleanly in `ConnectorRegistry` alongside `shopify`, sync into isolated SQLite warehouses, and execute governed actions through `GovernedActionEngine`.

<a id="sprint-si-31-c"></a>
#### Sprint `SI-3.1-C` — HITL Approval Queue & Policy Configuration UI

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-3.1-A`, `SI-3.1-B`.  
**Issues:** `SI-I03`, `SI-I08`.  
**Targets:** `src/app/pages/dashboard/VoiceSupportPage.tsx`, `src/app/pages/dashboard/ChatbotWidgetPage.tsx`, `src/app/pages/dashboard/DatabasesPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-3.1-C-T01` | Add an **Action Approvals** tab in `VoiceSupportPage.tsx` (alongside existing live Escalation Inbox) displaying pending `ActionApprovalRequest` cards with payload diff, confidence score, linked transcript, and 1-click Approve / Reject controls | Unified human-oversight inbox |
| `SI-3.1-C-T02` | Add Action Policy configuration cards (`auto_execute` / `HITL` / `deny`, `max_auto_amount`) inside `ChatbotWidgetPage.tsx` and connector cards in `DatabasesPage.tsx` | Self-serve action governance UI |
| `SI-3.1-C-T03` | Push live Approve/Reject resolution notifications back to open Widget/Voice/WhatsApp conversation threads | Closed-loop transactional support UX |

**Acceptance:** Operator approves a pending `$75` return request in `VoiceSupportPage.tsx`, triggering a single upstream call and updating the customer's thread cleanly.

---

<a id="phase-si-4"></a>
## 9. `SI-R3` / Phase `SI-4` — Workplace & Messaging Channels: Slack, Microsoft Teams & WhatsApp Business (`§2.4`)

**Outcome:** Teams consume conversational BI, scheduled digests, KPI anomaly alerts, and interactive HITL approvals directly inside Slack and Microsoft Teams, while customers get mobile-first cited support + order/action flows on WhatsApp Business.

### Milestone `SI-4.1` — Signed Multi-Channel Adapters

<a id="sprint-si-41-a"></a>
#### Sprint `SI-4.1-A` — Slack App Adapter (BI, Digests, Alerts & Interactive HITL)

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-2.2-A`, `SI-3.1-A`.  
**Issues:** `SI-I09`.  
**Targets:** `backend/migrations/versions/036_workplace_messaging_channels.py`, `backend/models.py`, `backend/routers/channels.py`, `backend/services/channels/slack_adapter.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-4.1-A-T01` | Author guarded additive migration `036_workplace_messaging_channels` adding `ChannelInstallation` (provider [`slack`/`teams`/`whatsapp`], encrypted bot token/signing secret, workspace/phone ID, default `widget_key_id`) and `ChannelUserBinding` (`external_user_id` ↔ internal `user_id` for RBAC/RLS inheritance) | Single-head migration `036` |
| `SI-4.1-A-T02` | Implement `POST /api/channels/slack/events` & `/interactions` with constant-time `X-Slack-Signature` HMAC-SHA256 verification and `<= 300s` timestamp replay rejection, dispatching turns asynchronously via Celery (`< 3s` Slack ack) | Replay-safe Slack webhook receiver |
| `SI-4.1-A-T03` | Bind Slack user email/ID to `ChannelUserBinding` / internal `User` so `/dataspeak` Block Kit BI answers enforce exact `UserDatabaseAccess`, RLS/CLS, and `pii_service` masking | Full RBAC + RLS parity inside Slack |
| `SI-4.1-A-T04` | Wire Celery Beat delivery of `SavedAnalysis` digests, `AlertRule` anomalies, and interactive **Approve / Reject / Claim Escalation** buttons for `ActionApprovalRequest` & `SupportEscalation` | Actionable Slack operator workflows |

**Acceptance:** Spoofed/stale Slack requests return `401`; authorized `/dataspeak` queries return cited Block Kit summaries honoring RLS/CLS; clicking Approve in Slack resolves `ActionApprovalRequest` idempotently.

<a id="sprint-si-41-b"></a>
#### Sprint `SI-4.1-B` — Microsoft Teams Bot Adapter

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-4.1-A-T01`.  
**Issues:** `SI-I09`.  
**Targets:** `backend/services/channels/teams_adapter.py`, `backend/routers/channels.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-4.1-B-T01` | Implement Bot Framework JWKS Bearer-token verification and tenant/app-id validation on `POST /api/channels/teams/messages` | Cryptographically verified Teams ingress |
| `SI-4.1-B-T02` | Format conversational BI, `SavedAnalysis` digests, and `AlertRule` payloads as Microsoft Teams Adaptive Cards with source citations and RBAC/RLS binding | Native Teams BI experience |
| `SI-4.1-B-T03` | Support Teams Adaptive Card Invoke actions for `ActionApprovalRequest` and `SupportEscalation` replies; verify via `tests/test_si4_teams_adapter.py` | Verified Teams channel adapter |

**Acceptance:** Invalid JWTs return `401`; valid Teams messages execute governed queries with Adaptive Card responses and working HITL actions.

<a id="sprint-si-41-c"></a>
#### Sprint `SI-4.1-C` — WhatsApp Business Cloud API Adapter

**Owner:** Governed Actions & Channels owner.  
**Dependencies:** `SI-4.1-A-T01`, `SI-3.1-A`.  
**Issues:** `SI-I09`.  
**Targets:** `backend/services/channels/whatsapp_adapter.py`, `backend/routers/channels.py`, `src/app/pages/dashboard/VoiceSupportPage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-4.1-C-T01` | Implement Meta webhook verification (`GET`) and `X-Hub-Signature-256` HMAC-SHA256 verification (`POST /api/channels/whatsapp/webhook`) with message-ID deduplication | Replay-safe WhatsApp ingress |
| `SI-4.1-C-T02` | Route inbound customer messages through the tenant's public `WidgetKey` policy (`publish_to_widgets` docs only, mobile-concise formatting, dual-factor `lookup_order`, and `GovernedActionEngine` tools) | Safe customer-facing WhatsApp agent |
| `SI-4.1-C-T03` | Wire 2-way human agent replies from `VoiceSupportPage.tsx` Escalation Inbox back to WhatsApp Business threads; verify via `tests/test_si4_channels_security.py` | Unified omnichannel support inbox |

**Acceptance:** Unpublished internal docs never leak over WhatsApp; duplicate webhook deliveries are deduplicated; human escalation replies deliver cleanly.

---

<a id="phase-si-5"></a>
## 10. `SI-R4` / Phase `SI-5` — Live Knowledge Sync (Zero-Upload RAG) & Source ACL Mirroring (`§2.2`)

**Outcome:** Enterprise knowledge bases stay continuously fresh via delta/webhook sync from SharePoint, Google Drive, Notion, Confluence, and S3—and employees only retrieve chunks they are authorized to view in the source system.

### Milestone `SI-5.1` — Delta Sync Engine & Query-Time Source ACL Enforcement

<a id="sprint-si-51-a"></a>
#### Sprint `SI-5.1-A` — `KnowledgeSyncOrchestrator` & 5 Source Connectors

**Owner:** Live Knowledge Sync & ACL owner.  
**Dependencies:** `SI-0.1-A`.  
**Issues:** `SI-I10`.  
**Targets:** `backend/migrations/versions/037_live_knowledge_sync_and_chunk_acls.py`, `backend/models.py`, `backend/services/knowledge_sync/`, `backend/routers/knowledge_sync.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-5.1-A-T01` | Author guarded additive migration `037_live_knowledge_sync_and_chunk_acls` adding `KnowledgeSourceConnection` (`provider`, encrypted OAuth refresh tokens, `delta_cursor`, `last_synced_at`, `sync_status`), `Document.external_source_id`, `Document.external_version`, `Document.acl_principals_json`, and `DocumentChunk.acl_principals_json` | Single-head migration `037` |
| `SI-5.1-A-T02` | Build `KnowledgeSyncOrchestrator` coordinating incremental delta sync, webhook invalidation, and existing multi-modal ingestion (`documents._process_document()`), plus periodic Celery Beat scheduling | Reusable zero-upload RAG sync engine |
| `SI-5.1-A-T03` | Implement `KnowledgeSyncCapableConnector` adapters for **Google Drive** (`changes.list`), **Microsoft SharePoint / OneDrive** (Graph `delta`), **Notion** (`last_edited_time` blocks), **Confluence** (page versions), and **Amazon S3** (prefix ETag/event notifications) | 5 live knowledge source connectors |
| `SI-5.1-A-T04` | Implement **deletion & unshare reconciliation**: removed or revoked upstream files purge `Document`/`DocumentChunk` rows, trigger atomic FAISS/BM25 generation swap, and bump Redis `doc_epoch` immediately | Zero stale or ghost documents in RAG |

**Acceptance:** Editing or deleting a mocked Drive/SharePoint file updates/purges chunks within 1 delta cycle and invalidates `TenantIndexCache` cleanly.

<a id="sprint-si-51-b"></a>
#### Sprint `SI-5.1-B` — Mandatory Chunk-Level Source ACL Filtering & UI

**Owner:** Live Knowledge Sync & ACL owner.  
**Dependencies:** `SI-5.1-A`.  
**Issues:** `SI-I04`, `SI-I10`.  
**Targets:** `backend/search/hybrid.py`, `backend/routers/documents.py`, `backend/routers/chat.py`, `backend/services/mcp_service.py`, `src/app/pages/dashboard/UploadDocumentsPage.tsx`, `src/app/pages/dashboard/KnowledgeBasePage.tsx`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-5.1-B-T01` | Normalize source ACLs into canonical principal strings (`user:<email>`, `group:<oidc_or_scim_group>`, `tenant:all`, `widget:public`) stored on both `Document` and `DocumentChunk` | Canonical principal ACL model |
| `SI-5.1-B-T02` | Enforce **pre-rerank and pre-synthesis** ACL predicate filtering across `hybrid.py`, `documents.search_documents()`, `chat.py`, `mcp_service.py`, and `channels/` by passing a **`faiss.IDSelectorBatch` bitmap** of authorized chunk IDs directly *into* `index.search()` (and masked `bm25s` scoring) rather than Python post-filtering top-40 hits—preventing **ACL filter starvation** at `< 2–5%` user document selectivity—plus an optional **`pgvector` HNSW** backend (`WHERE acl_principals && user_principals`) for external-Postgres VPC/Helm deployments (defaulting empty/unknown ACLs on synced docs to `fail_closed`, never `tenant:all`) | `0%` unauthorized chunk exposure & zero filter starvation |
| `SI-5.1-B-T03` | Auto-quantize FAISS indexes exceeding `50,000` vectors with **`faiss.IndexScalarQuantizer` (`QT_8bit` / `SQ8`, 4× lower vector RAM)** inside `generation_manager.py` and `TenantIndexCache` | Memory-bounded scaling past 50k vectors |
| `SI-5.1-B-T04` | Add **Live Sources** sync panel (Connect, Sync Now, cursor lag, last error) in `UploadDocumentsPage.tsx` and ACL principal badges/inspector in `KnowledgeBasePage.tsx` | Transparent zero-upload sync & ACL UI |
| `SI-5.1-B-T05` | Add `tests/test_si5_knowledge_sync_and_acls.py` verifying delta updates, upstream deletion purge, permission revocation mid-session, `2%`-selectivity `IDSelectorBatch` recall, `SQ8` quantization RAM ratio, and cross-principal FAISS/BM25 isolation | Verified ACL RAG regression suite |

**Acceptance:** An employee removed from a synced `group:finance` ACL loses retrieval access on the very next query across Dashboard Chat, MCP, and Slack.

---

<a id="phase-si-6"></a>
## 11. `SI-R4` / Phase `SI-6` — Embeddable BI SDK (`§3.3`), VPC / Helm + Open Semantic Standards (`§3.5`) & Final Sign-Off

**Outcome:** B2B SaaS customers embed white-label KPI dashboards and "Ask Your Data" bars inside their own apps, regulated enterprises deploy DataSpeakAI inside their own VPC via Helm with AWS Bedrock / vLLM zero-retention routing and portable Open Semantic YAML, and a blocking `$0` CI gate signs off the full `SI` expansion.

### Milestone `SI-6.1` — Embeddable BI & White-Label Analytics SDK (`§3.3`)

<a id="sprint-si-61-a"></a>
#### Sprint `SI-6.1-A` — Signed `EmbedAnalyticsKey`, Shadow-DOM Web Components & React Wrapper

**Owner:** Embed SDK & VPC/Helm owner.  
**Dependencies:** `SI-2.2-A`.  
**Issues:** `SI-I12`.  
**Targets:** `backend/migrations/versions/038_embedded_bi_sdk_and_semantic_packages.py`, `backend/models.py`, `backend/routers/embed_analytics.py`, `src/embed/`, `vite.embed.config.ts`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-6.1-A-T01` | Author guarded additive migration `038_embedded_bi_sdk_and_semantic_packages` adding `EmbedAnalyticsKey` (`ek_live_...` hash, `allowed_origins_json`, `database_id`, `allowed_dashboard_ids_json`, `required_rls_claims_json`, `appearance_json`) and `SemanticPackageExport` audit record | Single-head migration `038` |
| `SI-6.1-A-T02` | Implement server-to-server `POST /api/embed/sessions` exchanging an `EmbedAnalyticsKey` + customer-verified `rls_context` dict for a short-lived HMAC embed session token; **fail closed (`403`)** if any required RLS claim is missing or tampered | Cryptographically scoped B2B2C embed session API |
| `SI-6.1-A-T03` | Build `vite.embed.config.ts` and `src/embed/` shipping Shadow-DOM isolated `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` Web Components + thin React wrapper reusing `appearance.ts` theme tokens (bundle target `< 95 KB` gzip) | White-label embeddable BI SDK bundle |
| `SI-6.1-A-T04` | Add origin validation, rate limiting, and `tests/test_si6_embed_sdk.py` verifying cross-customer `rls_context` isolation and missing-claim rejection | Verified B2B2C embed isolation |

**Acceptance:** Host app renders themed KPI cards + NL-to-SQL bar scoped strictly to `rls_context`; altering or omitting RLS claims returns `403`.

### Milestone `SI-6.2` — VPC / Helm Portability, Zero-Retention LLM Routing & Open Semantics (`§3.5`)

<a id="sprint-si-62-a"></a>
#### Sprint `SI-6.2-A` — Kubernetes Helm Chart, Bedrock/vLLM Adapters & Open Semantic YAML

**Owner:** Embed SDK & VPC/Helm owner.  
**Dependencies:** `SI-2.2-B`.  
**Issues:** `SI-I13`, `SI-I14`.  
**Targets:** `deploy/helm/dataspeak/`, `deploy/terraform/vpc-reference/`, `backend/services/llm_generation_service.py`, `backend/services/semantic_interchange.py`, `backend/routers/glossary.py`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-6.2-A-T01` | Create `deploy/helm/dataspeak/` (`Chart.yaml`, `values.yaml`, templates for API, Celery worker/beat, Redis `volatile-lru`, optional Postgres, externalized Secrets, HPA, readiness probes) + `deploy/terraform/vpc-reference/` + upgrade/rollback runbook (without altering `docker-compose.prod.yml`) | Production-ready VPC Kubernetes deployment package |
| `SI-6.2-A-T02` | Add **AWS Bedrock** (Converse API / SigV4) and authenticated self-hosted **vLLM** OpenAI-compatible adapters to `LLMGateway` and `tenant_llm_providers` (eligible for `strict_privacy_mode=True` zero-training routing) | Enterprise zero-retention LLM routing |
| `SI-6.2-A-T03` | Build `backend/services/semantic_interchange.py` supporting bidirectional **Open Semantic YAML** (`dbt MetricFlow` / `OSI` v1 subset) import/export for `GlossaryTerm`, `ApprovedJoin`, and metric recipes via `GET/POST /api/glossary/semantic-yaml` | Portable, lock-in-free semantic layer |
| `SI-6.2-A-T04` | Validate Helm templates (`helm lint` / `helm template`), Bedrock/vLLM request builders, and lossless YAML export→import round-trips in `tests/test_si6_semantic_and_helm.py` | Verified portability & zero-retention suite |

**Acceptance:** `helm lint` passes cleanly; `strict_privacy_mode` routes cleanly to Bedrock/vLLM with zero external consumer API calls; exporting and re-importing a tenant's glossary + joins is lossless.

### Milestone `SI-6.3` — Blocking `$0` CI Expansion Gate & 3-Vertical RC Sign-Off

<a id="sprint-si-63-a"></a>
#### Sprint `SI-6.3-A` — Expansion Eval Runner & Final Sign-Off Report

**Owner:** QA & Release integrator.  
**Dependencies:** `SI-1`–`SI-6.2`.  
**Issues:** All `SI-I01`–`SI-I14`.  
**Targets:** `backend/scripts/run_si_evals.py`, `.github/workflows/ci-cd.yml`, `tests/test_si6_multitenant_signoff.py`, `docs/reports/si_expansion_signoff.md`.

| Task | Ordered Implementation Step | Required Output |
|---|---|---|
| `SI-6.3-A-T01` | Implement `backend/scripts/run_si_evals.py` (`--tier ci-offline | live-e2e`) scoring all 110 cases of `si_expansion_benchmark_v1.json` across MCP, cost guard, Semantic `SchemaLinker`, RLS/CLS, HITL actions, channels, `512`-token parent-child RAG, and source-ACL RAG | Automated expansion benchmark CLI |
| `SI-6.3-A-T02` | Wire `$0` `ci-offline` gate into `.github/workflows/ci-cd.yml` alongside existing `run_core_evals.py` and `run_expansion_evals.py` | Blocking CI regression gate on every PR |
| `SI-6.3-A-T03` | Run concurrent 3-vertical isolation stress test (`tests/test_si6_multitenant_signoff.py`) and publish `docs/reports/si_expansion_signoff.md` comparing `v1.10.3` baseline against Section 12 gates | Auditable `SI-R1`–`SI-R4` sign-off report |

**Acceptance:** Zero cross-tenant, cross-principal, or RLS/CLS leakage under concurrent load; all Section 12 release gates pass green.

---

<a id="verification"></a>
## 12. Quantitative Production Release Gates (Scorecard)

A Strategic Integrations release (`SI-R1`–`SI-R4`) is **not** complete until every metric below is measured and passes its threshold:

| Domain / Release | Gate Metric | Required Threshold | Verification Source |
|---|---|---|---|
| **MCP Server & Client (`SI-R1`)** | Unauthorized scope/DB rejection; unmasked PII egress; tool overhead | **`100%` blocked**; **`0%` PII leak**; P95 **`< 150ms`** overhead | `test_si1_mcp_server.py` + `run_si_evals.py` |
| **BYOK Regression Matrix (`SI-R1`)** | SQL `EX` comparator tolerance & token cost reconciliation | **`1e-4`** float tolerance; **`100%`** match to `LlmRequestUsage` | `test_si1_eval_matrix.py` |
| **ONNX Retrieval, Reranker & `bm25s` (`SI-R1` / `SI-1.3`)** | Model RSS drop; 20-doc rerank P95; `pickle` & thread safety; `512`-tok recall; `api` import hygiene | **`>= 55%`** RSS drop; **`<= 120ms`** P95; **`0`** `pickle.load` / orphaned threads; **`>= +5%`** `Recall@5`; **`0`** `torch`/`fitz`/`pdfplumber`/`sklearn` in `api` | `test_si1_onnx_embeddings_and_byok.py` + `test_si1_reranker_bm25s_parent_rag.py` |
| **Warehouse Cost Guard (`SI-R2`)** | Queries over `max_bytes_scanned` blocked pre-execution; write SQL | **`100%` blocked pre-exec**; **`0` writes permitted** | `test_si2_warehouse_cost_guard.py` |
| **Hybrid Semantic `SchemaLinker` (`SI-R2` / `SI-2.1`)** | Top-`12` table recall on 250-table abbreviated warehouse benchmark; latency | **`>= 95%`** top-`12` recall in **`< 15ms`** P95 | `run_si_evals.py` + `si_expansion_benchmark_v1.json` |
| **Intra-Tenant RLS/CLS & PHI (`SI-R2`)** | Adversarial bypass suite (CTEs, joins, subqueries, `UNION`, `SELECT *`) | **`40/40 (100%)` enforced**; **`0%` PHI leak** | `test_si2_rls_cls_adversarial.py` |
| **Governed Action Engine (`SI-R3`)** | Duplicate mutation rate on retries; HITL pause above threshold; audit | **`0` duplicates**; **`100%` HITL paused**; **`100%` audited** | `test_si3_action_engine.py` |
| **Messaging Channels (`SI-R3`)** | Spoofed/replayed Slack, Teams, WhatsApp webhooks; RBAC/RLS parity | **`100%` rejected (`401`/`403`)**; **`100%` parity** | `test_si4_channels_security.py` |
| **Zero-Upload ACL RAG & `SQ8` (`SI-R4` / `SI-5.1`)** | Cross-principal/revoked chunk bleed; deletion purge; `2%` selectivity `IDSelectorBatch` recall; `SQ8` RAM | **`0%` bleed**; **`<= 1`** delta cycle; **`Recall@5 >= 0.85`** at `2%` ACL; `SQ8` **`<= 30%`** of `IndexFlatL2` | `test_si5_knowledge_sync_and_acls.py` |
| **Embeddable BI SDK (`SI-R4`)** | Missing/tampered `rls_context` rejection; Shadow-DOM bundle size | **`100%` fail-closed (`403`)**; **`< 95 KB` gzip** | `test_si6_embed_sdk.py` + Vite bundle report |
| **VPC / Helm & Semantics (`SI-R4`)** | Helm validation; semantic YAML round-trip; Lightsail Compose integrity | **`0` lint errors**; **`100%` lossless YAML**; Compose tests green | `helm lint` + `test_si6_semantic_and_helm.py` |

---

<a id="interfaces"></a>
## 13. Public Interfaces, API Contracts & Additive Migration Register (`033` – `038`)

### 13.1 New API Route Families & Build Artifacts

| Route Family / Artifact | Phase | Purpose |
|---|---|---|
| `POST /api/mcp`, `GET /.well-known/oauth-protected-resource`, `/api/mcp/tokens/*`, `/api/mcp/servers/*` | `SI-1` | OAuth 2.1 / scoped-token MCP Server + external SSRF-safe MCP Client management |
| `POST /api/evaluations/matrix-runs`, `POST /api/evaluations/preflight-check` | `SI-1` | Multi-BYOK model-swap matrix runner and glossary/join SQL regression preflight |
| `GET/POST/PUT/DELETE /api/governance/rls-policies`, `/api/governance/cls-policies`, `/preview` | `SI-2` | Intra-tenant Row-Level & Column-Level Security policy CRUD and AST preview |
| `GET/PUT /api/actions/policies`, `GET /api/actions/approvals`, `POST /api/actions/approvals/{id}/{approve\|reject}` | `SI-3` | Governed Action Engine policy rules and Human-in-the-Loop approval queue |
| `POST /api/channels/slack/{events\|interactions}`, `/api/channels/teams/messages`, `GET/POST /api/channels/whatsapp/webhook` | `SI-4` | Signed workplace & messaging channel adapters with replay protection |
| `GET/POST/DELETE /api/knowledge-sync/sources`, `POST /api/knowledge-sync/sources/{id}/sync`, webhook endpoints | `SI-5` | Zero-upload live document sync and source ACL principal management |
| `POST /api/embed/sessions`, `/api/embed/keys/*`, `vite.embed.config.ts` (`src/embed/`) | `SI-6` | B2B2C signed Embed Analytics SDK (`<dataspeak-kpi-dashboard>`, `<dataspeak-ask-bar>`) |
| `GET/POST /api/glossary/semantic-yaml`, `deploy/helm/dataspeak/`, `deploy/terraform/vpc-reference/` | `SI-6` | Open Semantic YAML (`dbt MetricFlow` / `OSI`) interchange + VPC Kubernetes Helm package |

### 13.2 Linear Additive Alembic Migration Chain (`033` – `038`, from head `032_billing_sandbox_and_walkthrough`)

| Revision | Additive Tables / Columns (All Guarded with `has_table` / `has_column`) | Phase |
|---|---|---|
| `033_mcp_oauth_and_byok_eval_matrix` | `mcp_access_tokens`, `mcp_external_servers`, `evaluation_matrix_runs`, `tenant_settings.embedding_provider_override`, `embedding_model_override`, `embedding_dimensions` | `SI-1` |
| `034_rls_cls_and_warehouse_cost_policies` | `database_connections.max_bytes_scanned`, `warehouse_auth_json_encrypted`, `row_access_policies`, `column_access_policies` | `SI-2` |
| `035_governed_action_engine_and_hitl` | `action_policies`, `action_execution_ledger`, `action_approval_requests` | `SI-3` |
| `036_workplace_messaging_channels` | `channel_installations`, `channel_user_bindings` | `SI-4` |
| `037_live_knowledge_sync_and_chunk_acls` | `knowledge_source_connections`, `documents.external_source_id`, `external_version`, `acl_principals_json`, `document_chunks.acl_principals_json` | `SI-5` |
| `038_embedded_bi_sdk_and_semantic_packages` | `embed_analytics_keys`, `semantic_package_exports` | `SI-6` |

---

<a id="rollout"></a>
## 14. Verification Commands, Runtime Feature Flags & Rollback Playbook

### 14.1 Standard Verification Commands (PowerShell)

```powershell
# 1. Seed 3-vertical expansion testbed
python backend/scripts/seed_enterprise_tenants.py --mode local --profile si-expansion --reset

# 2. Strategic Integrations offline CI gate ($0) & unit suites
python backend/scripts/run_si_evals.py --tier ci-offline
python -m pytest tests/test_si*.py -q

# 3. Full regression, frontend, widget & embed SDK builds
python -m pytest tests -q --ignore=tests/manual
npm run typecheck
npm test
npm run build
npm run build:widget
npm run build:embed

# 4. Kubernetes Helm validation & Trail compliance check
helm lint deploy/helm/dataspeak
trail.cmd check
```

### 14.2 Runtime Feature Flags & `$0`-Downtime Rollback Matrix

| Environment Variable | Target Default | Safe Rollback Value | Rollback Effect |
|---|---|---|---|
| `MCP_SERVER_ENABLED` | `true` | `false` | Disables `/api/mcp` external ingress immediately (`503`) without affecting dashboard |
| `MCP_CLIENT_TOOLS_ENABLED` | `true` | `false` | Disables outbound MCP Client calls inside `HybridAgentOrchestrator` |
| `WAREHOUSE_COST_GUARD_MODE` | `enforce` | `block_all_unestimated` / `disabled` | Tightens to fail-closed on unestimated queries (or disables during calibrated staging tests) |
| `RLS_CLS_ENFORCEMENT_MODE` | `enforce` | `fail_closed` | **Safety invariant:** once a tenant enables RLS, rollback fails closed rather than exposing unfiltered rows |
| `GOVERNED_ACTIONS_ENABLED` | `true` | `false` | Reverts widget/voice agents cleanly to read-only `FE-3` lookup tools |
| `MESSAGING_CHANNELS_ENABLED` | `true` | `false` | Pauses Slack/Teams/WhatsApp inbound processing safely |
| `KNOWLEDGE_SYNC_WORKERS_ENABLED` | `true` | `false` | Pauses background delta sync while **keeping query-time ACL read filters strictly enforced** |
| `EMBED_ANALYTICS_SDK_ENABLED` | `true` | `false` | Revokes new `/api/embed/sessions` exchanges cleanly |
| `EMBEDDING_RUNTIME_BACKEND` | `onnx_int8` | `torch` | Reverts local bi-encoder & Cross-Encoder runtime back to legacy PyTorch |
| `DEFAULT_LOCAL_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | `all-MiniLM-L6-v2` | Rolls active generation pointer back to legacy `all-MiniLM-L6-v2` index |
| `LEXICAL_INDEX_BACKEND` | `bm25s` | `legacy_bm25` | Falls back from `bm25s` mmap to legacy `BM25Okapi` index loader |
| `RAG_PARENT_CONTEXT_EXPANSION` | `true` | `false` | Serves leaf child chunks directly instead of expanding `parent_chunk_id` sections/tables |
| `SCHEMA_LINKER_MODE` | `hybrid_semantic` | `lexical` | Reverts `SchemaLinker.select_tables()` to lexical word-boundary matching |
| `FAISS_SQ8_THRESHOLD_VECTORS` | `50000` | `0` | Disables automatic `IndexScalarQuantizer` (`SQ8`) compression for large indexes |

---

<a id="backlog"></a>
## 15. Existing Backlog & Pathway Crosswalk + Recommended Execution Order

| Prior Pathway / Module | `SI-*` Extension Owner | Reuse Strategy (Zero Duplicate Rewrites) |
|---|---|---|
| `FE-3` (`BaseConnector`, `ConnectorRegistry`, `ShopifyConnector`) | `SI-0.1-A`, `SI-3.1-B` | Keep existing abstract contract and SQLite warehouse pattern; add v2 mixins and register Zendesk/Jira/HubSpot/Salesforce |
| `FE-4` (Web/Twilio Voice & `SupportEscalation`) | `SI-3.1-C`, `SI-4.1-C` | Reuse `VoiceSupportPage.tsx` Escalation Inbox for HITL Action Approvals and WhatsApp 2-way handoffs |
| `CE-1` (`sql_engine.py`, `SQLAgent`, `SchemaLinker`, `wrap_sql_with_limit`) | `SI-2.1`, `SI-2.2` | Layer `WarehouseCostGuard` and `apply_rls_and_cls_ast()` **before** CTE hoisting in `wrap_sql_with_limit()`; upgrade `SchemaLinker` to Hybrid Semantic ONNX pruning (`SI-2.1-A-T05`) |
| `CE-2` (`embedding_provider.py`, `bm25_index.py`, `hybrid.py`, `DocumentChunk.parent_chunk_id`, `TenantIndexCache`) | `SI-1.3`, `SI-5.1-A`, `SI-5.1-B` | Modernize runtime to ONNX INT8 `bge-small-en-v1.5`, persistent reranker pool, `bm25s` mmap, parent-child assembly, delta cursors, `IDSelectorBatch` ACL pre-filtering, and `SQ8` quantization |
| `4 GB` Lightsail learning (`2026-12-09-co-located-lightsail-4-gb-postgres-phalwari.md`) | `SI-1.3-B`, `SI-5.1-B` | Enforce `api` (`1536m`) vs Celery `worker` (`1100m`) lazy-import memory isolation and `volatile-lru` Redis caps while replacing ~1+ GB PyTorch overhead with ONNX INT8 |
| `CE-4` (`pii_service.py`, `guardrail_service.py`) | `SI-1.1-A`, `SI-2.2-B` | Extend `pii_service.py` with PHI/fintech regex packs and apply across MCP, Channels, and Embed SDK |
| `CE-5` (`evaluation_service.py`, `FeedbackWorkspacePage.tsx`) | `SI-1.2-A`, `SI-6.3-A` | Extend existing dataset/run models with multi-BYOK matrix comparison and glossary regression preflight |
| `NR-5` (`OIDC`, `SCIM`, `Billing`, `SavedAnalyses`, `Alerts`) | `SI-1.1-A`, `SI-4.1-A`, `SI-5.1-B` | Reuse SSRF validator (`oidc_service.validate_fetch_url`), SCIM groups for ACLs, and Celery Beat alert/digest delivery |
| `HP2-4` (`PageShell`, `Focused/All` sidebar toggle) | `SI-1`–`SI-6` UI | Preserve all 23 routes and Core 8 default view; place new controls inside existing hub tabs and `PageSubNav` bars |

### Recommended First Execution Order

1. **Universal Step 1 (`SI-R1` Foundation):** Execute **`SI-0`** (`SI-0.1-A` → `SI-0.1-B`) then **`SI-1`** (`SI-1.1-A` → `SI-1.1-B` → `SI-1.2-A` → `SI-1.3-A` → `SI-1.3-B`) to ship `BaseConnector` v2, OAuth MCP Server/Client, the BYOK Model-Swap Regression Suite, and the ONNX INT8 + `bm25s` + parent-child retrieval runtime.
2. **Step 2 (Pick One Primary Vertical Wedge for First 10 Pilots):**
   - **Track B (Fastest ROI):** `SI-3` → `SI-4.1-A/C` (Action Engine + Zendesk/Jira + WhatsApp/Slack HITL).
   - **Track A (B2B SaaS Analytics):** `SI-2` → `SI-4.1-A/B` → `SI-5` → `SI-6.1-A` (Warehouses + RLS/CLS + Slack/Teams + ACL Sync + Embed SDK).
   - **Track C (Regulated Enterprise ACV):** `SI-2.2` → `SI-3.1` → `SI-6.2-A` (RLS/CLS + HIPAA PHI + Clinic HITL Actions + VPC Helm/Bedrock).
3. **Step 3 (Final Gate):** Execute `SI-6.3-A` to lock in the blocking `$0` CI expansion gate and publish `docs/reports/si_expansion_signoff.md`.

---

<a id="templates"></a>
## 16. Task Dispatch & Completion Templates + Definition of Done

### Task Dispatch Template (`todo.md` or Agent Prompt)

```markdown
- [ ] **<SI-X.Y-Z-TNN> — <Task Title>**
  - **Baseline / Branch:** `2190064` / `<branch>`
  - **Dependencies:** `<SI-... or None>`
  - **Issues Addressed:** `<SI-Ixx>`
  - **Owned Files:** `<explicit file list>`
  - **Acceptance Criteria:** `<verifiable outcome>`
  - **Verification:** `<exact pytest / npm / helm / script commands>`
```

### Task Completion & Archive Template

```markdown
- [x] **<SI-X.Y-Z-TNN>** — <Summary of implemented behavior & verified metrics>. [Completed: YYYY-MM-DD | <Owner> | `<verification command & exact pass counts>`]
```

### Definition of Done for Implementation Tasks

- [ ] Current implementation verified via `trail.cmd` before editing; changes stay minimal and scoped to owned files.
- [ ] Happy path, failure path, security/bypass edge cases, and rollback flag behavior implemented with zero silent stubs.
- [ ] Models, guarded Alembic migrations (`033`–`038`), Pydantic schemas, frontend UI, and docs agree.
- [ ] `pytest`, `npm run typecheck`, `npm test`, `npm run build`, `run_si_evals.py --tier ci-offline`, and `trail.cmd check` pass.
- [ ] `todo.md` and `CHANGELOG.md` updated per repository protocol.

---

<a id="references"></a>
## 17. Glossary & Engineering References

### 17.1 Plain-Language Glossary

| Term | Meaning in `SI-*` |
|---|---|
| **MCP Server / Client** | Open Model Context Protocol standard allowing external AI hosts (Claude, ChatGPT, Cursor) to call DataSpeakAI's governed tools over OAuth, and allowing DataSpeakAI agents to call approved external tools |
| **`WarehouseCostGuard`** | Pre-execution `EXPLAIN` / dry-run check blocking cloud warehouse queries whose estimated `bytes_scanned` exceeds tenant or connection caps |
| **AST-Compiled RLS / CLS** | Programmatically rewriting parsed `sqlglot` SQL syntax trees to inject row-filter predicates (`WHERE`) and block unauthorized column references across joins, CTEs, and subqueries |
| **Governed Action Engine / HITL** | Declarative write layer validating JSON schemas, enforcing idempotency keys, and pausing high-risk actions in a Human-in-the-Loop approval queue |
| **Idempotency Key** | Unique request identifier ensuring retried webhook or network calls execute an external side effect (e.g., refund, ticket) at most once |
| **Delta Cursor & Source ACL Mirroring** | Tracking incremental upstream changes/deletions from SharePoint/Drive/Notion and filtering retrieved RAG chunks by the caller's authorized user/group principals |
| **B2B2C Embed Token** | Short-lived HMAC session minted server-to-server from an `EmbedAnalyticsKey` that cryptographically binds an end-customer's `rls_context` |
| **Open Semantic Interchange (`OSI`) / MetricFlow YAML** | Portable YAML representation of business glossary terms, governed joins, and metric definitions preventing vendor lock-in |
| **ONNX INT8 / `FastEmbed`** | Quantized 8-bit CPU inference runtime executing embeddings and rerankers 2.5×–4× faster with ~60–70% lower RAM than FP32 PyTorch |
| **`bm25s` Mmap Lexical Index** | C/SciPy-backed memory-mapped BM25 index replacing pure-Python `BM25Okapi` and unsafe `pickle.load` (`bm25.pkl`) artifacts |
| **Small-to-Big (Parent-Child) Context Assembly** | Retrieving/reranking compact leaf chunks (`hierarchy_level=1`) for precision, then expanding to parent sections or full tables (`hierarchy_level=0`, `parent_chunk_id`) for synthesis |
| **FAISS `IDSelectorBatch` & `SQ8` Quantization** | Pre-filtering allowed ACL chunk IDs directly inside `index.search()` to prevent filter starvation, and compressing vectors `> 50k` to 8-bit scalars (4× lower RAM) |
| **Matryoshka Embeddings** | Variable-dimension embeddings (e.g., Azure OpenAI `text-embedding-3-small` truncated to `dimensions=512`) trading minimal accuracy for lower vector storage/RAM |
| **Hybrid Semantic `SchemaLinker`** | Combining lexical word-boundary matching with ONNX cosine similarity over `TableMetadata`/`ColumnMetadata`/`GlossaryTerm` to prune 200–1,000+ table warehouse schemas |

### 17.2 Repository References

- [AGENTS.md](../AGENTS.md) — Engineering standards, SQL safety, and production hardening rules
- [todo.md](../todo.md) — Authoritative backlog and task tracker
- [docs/next_release_implementation_pathway.md](next_release_implementation_pathway.md) — `NR1`–`NR3` pathway baseline
- [docs/core_engine_hardening_pathway.md](core_engine_hardening_pathway.md) — `CE-0`–`CE-5` pathway baseline
- [docs/feature_expansion_pathway.md](feature_expansion_pathway.md) — `FE-0`–`FE-5` pathway baseline
- [docs/hardening_phase2_implementation_pathway.md](hardening_phase2_implementation_pathway.md) — `HP2-0`–`HP2-5` pathway baseline
- [docs/ui_ux_design_enhancement_pathway.md](ui_ux_design_enhancement_pathway.md) — `UX-0`–`UX-4` pathway baseline
- [docs/seo_organic_growth_pathway.md](seo_organic_growth_pathway.md) — `SEO-0`–`SEO-5` pathway baseline
