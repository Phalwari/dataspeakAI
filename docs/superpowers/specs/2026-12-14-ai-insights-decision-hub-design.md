# AI Insights Decision Hub — Design Specification

**Date:** 2026-12-14  
**Status:** Draft (Pending Approval)  
**Target Area:** `/dashboard/ai-insights` (`AIInsightsPage.tsx`), `/api/insights/*` (`backend/routers/insights.py`), `backend/services/insights_engine.py`, `ChatPage.tsx`, `DashboardLayout.tsx`

---

## 1. Intent & The Why

### Problem
In production (`https://app.dataspeak.live/dashboard/ai-insights`), **AI Insights** currently behaves as an app-telemetry stub rather than a business intelligence product:
- `InsightsEngine` (`backend/services/insights_engine.py`) never queries customer business data; it only counts `QueryLog`, `DatabaseConnection`, and `Document` rows.
- Synthesis calls a hardcoded `provider="gemini"` path (`generate(...)`), bypassing tenant BYOK/auto routing, stalling ~21.7s, and falling back to 2 static template cards (`19 Tables Mapped`, `1 of 32 queries failed`).
- Cards contain contradictory or nonsensical numbers (`"0 Tables Mapped"` at 92% confidence, `"zero total queries"` alongside `32` queries), expose internal IDs (`Tenant #21`), link to a 404 route (`/dashboard/analytics`), and have no charts, provenance, or executable actions.
- `GET /api/insights?database_id=X` triggers silent synchronous generation on empty filter results, `POST /api/insights/refresh` hard-deletes prior active insights without confirmation, `critical_count` omits `alert` severity, and `DashboardLayout` can stick on `"Loading..."`.

### Vision
Transform **AI Insights** into DataSpeakAI's **Cross-Source Executive Decision Hub**:
- **DB Insights** (`/dashboard/insights`) visualizes one database's metrics and charts at a time.
- **AI Assistant** (`/dashboard/chat`) answers one question at a time.
- **AI Insights** (`/dashboard/ai-insights`) **connects the dots across all data sources and conversational intelligence**:
  1. **Connected Databases & Connectors** (PostgreSQL, MySQL, SQLite/Shopify, MongoDB) via Insights V2's deterministic profiler and metric engine (`db_pipeline_service.py`).
  2. **Chats & Customer Intelligence** (dashboard AI Assistant conversations, widget/voice visitor questions, `KnowledgeGap` open clusters, `MessageFeedback` negative signals).
  3. **Operational & Quality Signals** (`AlertEvent` breaches, `SchemaDriftEvent` / `DataQualityIssue` monitoring, and `QueryLog` health only when genuinely anomalous).
  4. **Closed-Loop Actionability**: Every insight surfaces verified figures, an inline visual chart, expandable provenance (`Evidence & SQL`), and **one-click in-app execution + deep-dive links**.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
1. **Cross-Source Business Intelligence:** Every insight is grounded in real business metrics (revenue, orders, churn/subscriptions, latency/errors, customer questions, knowledge gaps) collected from all connected sources + chats.
2. **Inline Visual Evidence & Provenance:** Each insight carries a structured mini-chart (`chart_json`: trend line/area, horizontal category bar, or KPI delta), source badges (`sources_json`), and expandable `evidence_json` (exact metrics, time windows, read-only SQL/metric recipes, scrubbed chat/gap examples).
3. **Fast, Tenant-Aware Synthesis:** Use `LLMGateway` (`provider="auto"`, `tenant_id`, `user`, `purpose="insights"`) with strict time budgets (~3.5s fact collection, ~8s LLM synthesis) so refreshes complete in ~2–6s with live SSE stage progress (`GET /api/insights/refresh/stream`), plus a rich data-grounded deterministic fallback if all LLMs are unavailable.
4. **One-Click In-App Action Execution + Deep-Dive Links:**
   - `create_alert` -> Confirmation modal pre-filled with metric SQL + threshold -> creates/reuses an approved `GlossaryTerm` (`sql_expression`) + `AlertRule`, evaluates it, marks recommendation completed, and links to `/dashboard/alerts`.
   - `save_analysis` -> Confirmation modal pre-filled with title, connection, and SQL/metric recipe -> creates `SavedAnalysis` + initial snapshot via `analysis_scheduler.build_analysis_snapshot`, links to `/dashboard/analyses`.
   - `resolve_knowledge_gap` -> Confirmation modal pre-filled with scrubbed customer question + draft answer -> publishes synchronously via `knowledge_gap_service.resolve_gap_to_kb`, links to `/dashboard/knowledge-base`.
   - Deep-dive links: `ask_chat` (`/dashboard/chat?prompt=...&database_id=...&source=...`), `open_db_insights` (`/dashboard/insights?connection_id=...`), `open_evidence` (`/dashboard/evidence`), `open_logs` (`/dashboard/logs?status=failed`).
5. **Fix All Production Audit Bugs:**
   - No hidden generation on `GET /api/insights?database_id=X` (auto-seed only once when the entire tenant has 0 insights ever).
   - Strict `database_id` filtering (`include_global: bool = False` default); global/cross-source insights store `database_id = NULL`.
   - Non-destructive refresh: archive prior `active` insights (`status = "archived"`) with a `batch_id`, confirmation dialog before overwriting, and a `History` tab/filter.
   - Fix `critical_count` to include `critical`, `warning`, and `alert`.
   - Whitelist `action_url` routes against valid `src/app/routes.ts` paths (remap `/dashboard/analytics` -> `/dashboard/insights`).
   - Scrub internal IDs (`Tenant #21`, raw DB IDs) and show workspace `tenant.name`; display honest engine attribution (`generation_mode`, `llm_provider`).
   - Eliminate contradictory copy (`"0 Tables Mapped"`, MongoDB `tables_count=None` treated as unprofiled, `"zero queries"` when queries exist).
   - Compact 4-column KPI strip (`grid-cols-2 lg:grid-cols-4`), KPI skeletons (no `0` flash), filter loading indicators, non-occluding toast placement, `aria-label` accessibility, and fix stuck `"Loading..."` in `DashboardLayout.tsx`.
   - Ensure `GET /api/databases` (`DatabaseConnectionResponse`) never leaks local server filesystem paths (e.g. `/app/data/sqlite_dbs/...`) in `connection_string`.

### Non-Goals
- Mutating external customer databases, Shopify stores, or calling external write-back webhooks (customer sources remain strictly read-only).
- Replacing `DB Insights` (`BusinessInsightsPage.tsx`) as the per-table interactive chart explorer.
- Requiring Celery workers to be running for interactive AI Insights refresh.

### Anti-Goals
- Emitting generic app-telemetry cards (`"19 Tables Mapped"`, `"8 Documents Ready"`) under `Revenue` or `Customer Success`.
- Allowing an LLM to invent unverified percentages, dollar figures, or entity counts not present in the deterministic fact packet.
- Blocking the UI for >10s with an opaque spinner or destroying previously actioned/dismissed insights on refresh.

---

## 3. Constraints

- **Database Migrations:** Linear Alembic migration `031_ai_insights_decision_hub.py` (`down_revision = "030_widget_key_appearance"`), additive and idempotent for SQLite and PostgreSQL.
- **SQL Safety:** All queries against customer databases must use Insights V2 / `execute_safe_sql` / SQLAlchemy `text()` with bound parameters. Never interpolate user or LLM strings into SQL.
- **Backward Compatibility:** `GET /api/insights` and `POST /api/insights/refresh` must preserve existing response keys (`summary`, `insights`, `available_categories`, `has_connected_sources`, `message`, `refreshed_count`) with additive optional fields so existing Phase 3 contracts remain intact.
- **RBAC:** `resolve_knowledge_gap` enforces `require_source_manager` (`can_manage_sources`); `POST /api/insights/refresh`, `GET /api/insights/refresh/stream`, `create_alert`, and `save_analysis` use `get_current_user` (matching `/api/alerts`, `/api/analyses`, and existing Phase 3 insights tests) `[Builder Call]`. Read-only/member users without `can_manage_sources` see `resolve_knowledge_gap` disabled with an informative tooltip while deep-dive navigation remains enabled.

---

## 4. Approaches Considered

| Approach | How It Works | Trade-offs | Decision |
|---|---|---|---|
| **1. Cached/Bounded Fact-Packet + `LLMGateway` Synthesis + Typed Action Executor** | Collects verified facts from Insights V2 cache/bounded run, Chat/Widget/Voice conversations, Knowledge Gaps, and Alerts; runs 1 bounded `LLMGateway` call anchored to `fact_id`s; attaches deterministic charts/provenance; executes typed in-app actions. | ~2–6s refresh, zero hallucinated numbers, low token cost; deep ad-hoc SQL happens via 1-click *"Investigate in AI Chat"*. | **Selected** |
| **2. Multi-Turn Autonomous ReAct Agent on Refresh** | Runs an open-ended agent loop writing ad-hoc SQL across every DB on each refresh. | Can discover arbitrary joins, but takes 15–40s+, burns heavy quota, and risks fragile grounding. | Rejected |
| **3. Async Celery Worker Digest Only** | Queues refresh to Celery and polls from the UI. | Avoids HTTP timeouts on huge warehouses, but adds Celery runtime dependency in dev/Lightsail when Approach 1 finishes in seconds. | Rejected |

---

## 5. Detailed Design

### 5.1 Schema & Migration (`backend/migrations/versions/031_ai_insights_decision_hub.py`)

Additive nullable columns on `generated_insights`:
- `batch_id`: `String(64)`, nullable, indexed — groups insights produced in the same refresh run.
- `chart_json`: `JSON`, nullable — `{ "kind": "trend" | "bar" | "kpi_delta", "title": str, "unit": str | None, "x_key": str, "y_key": str, "data": [{...}], "delta_pct": float | None }`.
- `sources_json`: `JSON`, nullable — list of source chips `[{ "type": "database" | "chat" | "knowledge_gap" | "alert" | "monitoring", "id": int | None, "name": str }]`.
- `evidence_json`: `JSON`, nullable — `{ "metrics": [{ "label": str, "value": str, "source": str }], "sql": str | None, "time_window": str | None, "chat_samples": [str] }`.
- `generation_mode`: `String(32)`, nullable — `"llm"` | `"deterministic"`.
- `llm_provider`: `String(64)`, nullable — e.g. `"gemini"`, `"groq"`, `"openai"`, or `"deterministic"`.
- `helpful_vote`: `Integer`, nullable — `-1 | 0 | 1` user quality feedback.

Additive nullable columns on `recommendations`:
- `action_payload_json`: `JSON`, nullable — typed payload for one-click execution (e.g., alert rule config, saved analysis recipe/SQL, knowledge gap ID + draft answer, or chat prompt).
- `executed_resource_type`: `String(50)`, nullable — `"alert_rule"` | `"saved_analysis"` | `"knowledge_gap"`.
- `executed_resource_id`: `Integer`, nullable.
- `executed_resource_url`: `String(255)`, nullable — deep link to the created/updated resource.
- `executed_at`: `DateTime`, nullable.

Status values on `GeneratedInsight.status`: `"active"`, `"dismissed"`, `"actioned"`, `"archived"`.  
- **Lifecycle `[Builder Call]`:** Executing a recommendation marks the `Recommendation.status = "completed"` and populates `executed_resource_*`, while keeping the parent `GeneratedInsight.status = "active"` so the insight stays visible in the `Active` tab with its `Executed · View ->` badge and updated `Pending Action Items` count. `"actioned"` remains supported in `PUT /api/insights/{id}/status` for API backward compatibility.

### 5.2 Multi-Source Fact Collector (`backend/services/insights_fact_collector.py`)

Builds a bounded, tenant-scoped `FactPacket` within a **3.5-second** collection budget (`time.monotonic()` deadline):
1. **Business Database Facts (Insights V2):**
   - Queries `DatabaseConnection` for `tenant_id` (scoped to `database_id` if provided, otherwise all active connections up to 6).
   - For each connection, calls `db_pipeline_service.run_db_pipeline(..., force_refresh=False)` if cached or within remaining time budget (per-connection soft cap ~1.2s; never blocks the whole refresh on a slow/unreachable DB — records a `source_health` warning instead).
   - Extracts top `key_metrics`, `charts` (`kind == "trend"` or `"bar"`, up to 12 points), `top_performers`, and `narrative_highlights` (table, metric SQL/recipe, headline value, delta).
2. **Chat & Voice Intelligence (`Conversation` + `Message` + `MessageFeedback`):**
   - Aggregates last 14 days of `Conversation`s across `platform` (`web`, `widget`, `voice`) for `tenant_id`: total conversations, messages by channel, negative `MessageFeedback` count/categories, and top recurring user question themes (PII-scrubbed via `knowledge_gap_service.scrub_question` / `mask_pii_text`).
3. **Customer Knowledge Gaps (`KnowledgeGap`):**
   - Fetches top 5 `open` `KnowledgeGap` rows ordered by `occurrence_count DESC, last_seen_at DESC` (already PII-scrubbed in `scrubbed_question`), including `id`, `source_channel`, `occurrence_count`, and `capture_reason`.
4. **Alerts, Drift & Query Health (`AlertEvent`, `SchemaDriftEvent`, `DataQualityIssue`, `QueryLog`):**
   - Recent `open` `AlertEvent`s and unresolved `SchemaDriftEvent` / `DataQualityIssue` counts.
   - `QueryLog` stats (7d/24h counts, failure rate, avg latency) **only** emitted as an operational fact card when there is a real anomaly (`failure_rate >= 5%` or `avg_latency_ms >= 1200ms`) — never as filler.
5. **Cross-Source Pairing:**
   - Matches recurring chat/knowledge-gap keywords against connected database names/tables/KPI titles (e.g., Shopify/billing/order questions paired with `Shopify` or `cloudpulse_billing` metrics) to produce `cross_source` fact candidates.

Each fact in `FactPacket["facts"]` has a stable `fact_id` (e.g., `"db_18_kpi_0"`, `"gap_42"`, `"chat_channel_mix"`, `"cross_shopify_gaps"`), deterministic `chart_json`, `sources_json`, `evidence_json`, and pre-validated `action_payload_json` candidates.
- **Action Eligibility by Source `[Builder Call]`:**
  - `create_alert`: Emitted **only** for SQL-backed database facts (PostgreSQL, MySQL, SQLite), because `GlossaryTerm.sql_expression` and `alert_service._evaluate_live_metric` are SQL-bound.
  - `save_analysis`: Emitted for SQL-backed facts (`query_template` / `metric_recipe`) and MongoDB Insights V2 `metric_recipe` facts (supported by `analysis_scheduler._run_metric` via `MetricExecutor`).
  - `resolve_knowledge_gap`: Emitted for `KnowledgeGap` and `cross_source` facts tied to an open gap. `draft_answer` is pre-filled **only** when corroborating `FactPacket` numbers/sources directly support an answer (clearly labeled as a draft for human review); otherwise `draft_answer` is left blank with a modal placeholder so the manager authors the verified FAQ response.
  - Deep-dive links (`ask_chat`, `open_db_insights`, `open_evidence`, `open_logs`): Available across all source types.

### 5.3 Grounded Synthesis & Deterministic Fallback (`backend/services/insights_engine.py`)

1. **LLM Synthesis (`LLMGateway`):**
   - Calls `LLMGateway().generate_sync(prompt=..., provider="auto", temperature=0.2, tenant_id=tenant_id, user=user, purpose="insights", deadline=time.monotonic() + 8.0)`.
   - The prompt passes the `FactPacket` (with `tenant_name`, scrubbed facts keyed by `fact_id`, no raw IDs) and instructs the model to return 4–6 executive insights as JSON, **referencing `fact_ids: [...]`** for every insight and picking from the supplied `available_actions` per fact.
   - **Grounding & Post-Processing:**
     - Every returned insight must reference at least one valid `fact_id` from `FactPacket`; we deterministically attach `chart_json`, `sources_json`, and `evidence_json` from the referenced fact(s) so visuals and SQL/citations are 100% authentic.
     - `action_url` is validated against an explicit route whitelist (`/dashboard/insights`, `/dashboard/chat`, `/dashboard/alerts`, `/dashboard/analyses`, `/dashboard/knowledge-base`, `/dashboard/evidence`, `/dashboard/logs`, `/dashboard/databases`, `/dashboard/monitoring`); `/dashboard/analytics` is remapped to `/dashboard/insights`.
     - `scrub_internal_ids` replaces any leaked `Tenant #N` or `workspace #N` with `tenant_name`.
     - Records `generation_mode = "llm"` and `llm_provider = <resolved provider>`.
2. **Data-Grounded Deterministic Fallback:**
   - Triggered if `LLMGateway` fails or returns unparseable/ungrounded output.
   - Builds 3–6 insights directly from the highest-signal `FactPacket` items (prioritizing: 1. Cross-source / KPI anomalies, 2. Top business database trends, 3. Top open Knowledge Gaps / Chat trends, 4. Schema/Alert issues), complete with `chart_json`, `sources_json`, `evidence_json`, and executable `action_payload_json`.
   - Sets `generation_mode = "deterministic"` and `llm_provider = "deterministic"`.

### 5.4 API Endpoints & One-Click Executor (`backend/routers/insights.py`)

1. **`GET /api/insights`:**
   - Add `include_global: bool = Query(False)` parameter. When `database_id` is set and `include_global` is `False`, filter strictly to `GeneratedInsight.database_id == database_id`.
   - **DB Ownership on Global Refresh `[Builder Call]`:** During a Global refresh (`database_id=None`), insights derived from a single database fact are persisted with `database_id = <that_db_id>`, while cross-source, chat-only, or multi-DB insights are persisted with `database_id = NULL`. That way, switching the dropdown to a specific DB immediately shows its real insights without needing a separate refresh.
   - **No silent generation on filter:** Opportunistic initial generation runs **only** when `database_id is None` AND the tenant has `0` total `GeneratedInsight` rows (any status) AND `telemetry.has_data` is true.
   - `status` filter supports `"active"` (default), `"dismissed"`, `"archived"`, `"all"`.
   - Fix `critical_count = sum(1 for i in active_insights if i.severity in ("critical", "warning", "alert"))`.
2. **`POST /api/insights/refresh` & `GET /api/insights/refresh/stream`:**
   - **Archival Scope `[Builder Call]`:** A Global refresh (`database_id=None`) transitions all `active` insights for the tenant to `status = "archived"` (so `All Databases (Global)` never retains stale DB-scoped cards); a DB-scoped refresh (`database_id=X`) archives only `active` insights where `database_id == X`. Dismissed and archived history are always preserved.
   - `GET /api/insights/refresh/stream` streams SSE progress events (`stage`: `"collecting_databases"`, `"collecting_chats"`, `"synthesizing"`, `"persisting"`, `"complete"`, `"error"`) using the same token-auth pattern as `stream_database_pipeline`.
3. **`POST /api/insights/recommendations/{recommendation_id}/execute`:**
   - Accepts optional overrides from the confirmation modal (`title`, `threshold_value`, `comparison_op`, `cadence`, `answer_markdown`, `visibility`, `question_override`).
   - Idempotent: if `rec.status == "completed"` and `rec.executed_resource_url` is set, returns existing execution result without duplicating resources.
   - Dispatches by `rec.action_payload_json["action_kind"]`:
     - `"create_alert"`: Requires `glossary_sql` (complete `SELECT ...` validated via `validate_read_only_sql`) + `connection_id`. Creates or reuses an approved `GlossaryTerm`, creates `AlertRule` (`status="active"`), runs `evaluate_alert_rule(..., preview_only=False)`, and sets `executed_resource_url = "/dashboard/alerts"`.
     - `"save_analysis"`: Creates `SavedAnalysis` (`query_template` or `metric_recipe`), runs `analysis_scheduler.build_analysis_snapshot`, and sets `executed_resource_url = "/dashboard/analyses"`.
     - `"resolve_knowledge_gap"`: Enforces `can_manage_sources` (`403` otherwise); calls `knowledge_gap_service.resolve_gap_to_kb` synchronously and sets `executed_resource_url = "/dashboard/knowledge-base"`.
   - Marks `rec.status = "completed"`, records `executed_resource_type`, `executed_resource_id`, `executed_resource_url`, `executed_at`, and writes an `AuditLog` entry.
4. **`POST /api/insights/{insight_id}/feedback`:**
   - Updates `helpful_vote` (`-1`, `0`, `1`) scoped to `tenant_id`.
5. **Connection String Path Redaction (`backend/schemas.py`):**
   - In `DatabaseConnectionResponse.redact_credentials`, for `sqlite:////...` paths, redact server filesystem directories to `sqlite:///.../<basename>` so `/app/data/sqlite_dbs/...` is not exposed in `GET /api/databases`.

### 5.5 Frontend UX (`AIInsightsPage.tsx`, `ChatPage.tsx`, `DashboardLayout.tsx`)

1. **`AIInsightsPage.tsx` Layout & Card Anatomy:**
   - **Header:** Title + `All Databases (Global)` / specific DB selector + `Refresh AI Insights` button (opens confirmation modal if active insights exist, or triggers SSE stream with inline 4-step progress bar).
   - **KPI Strip:** Compact 4-column bar (`grid-cols-2 lg:grid-cols-4`). Shows skeleton loaders while `loading` (never literal `0`s). `Critical / Warnings` reflects `critical + warning + alert`.
   - **Filter Bar:** Category tabs (`All`, `Revenue`, `Performance`, `Customer Success`, `Operational`), Severity select (`All Severities`, `Critical`, `Warning`, `Alert`, `Opportunity`), Status toggle (`Active`, `Dismissed`, `History`), with subtle loading indicator during async filter fetches.
   - **Insight Card:**
     - Top row: Severity badge + Category badge + Source chips (`sources_json`, e.g., `Shopify`, `AI Chat`, `Knowledge Gaps`) + Impact/Confidence + Dismiss/Restore button.
     - Body: Title + Narrative summary + Inline Recharts mini-chart (`chart_json`: `ResponsiveContainer` with `AreaChart` for `trend` or `BarChart` for `bar`, or KPI delta pill for `kpi_delta`).
     - Collapsible **"Evidence & Provenance"** panel: verified metric table, time window, read-only SQL/recipe snippet, and scrubbed chat/gap samples.
     - **Tactical Action Playbook:** Each recommendation row has accessible `aria-label` completion toggle, priority badge, action text, and either:
       - **One-Click Execute button** (`Create Alert`, `Save Analysis`, `Publish FAQ Answer`) -> opens pre-filled confirmation modal -> transitions to `Executed · View ->` badge after completion, OR
       - **Deep-Dive Link** (`Ask AI Chat ->`, `Open DB Insights ->`, `View Failed Logs ->`).
     - Footer: Timestamp + honest engine badge (`AI · <provider>` vs `Deterministic`) + Thumbs Up / Thumbs Down feedback buttons.
   - **Toasts:** Positioned cleanly (`top-right` or offset) so they never occlude card action buttons.
2. **`ChatPage.tsx`:**
   - Extend `parseChatLaunchParams` to read `prompt` from `URLSearchParams` and initialize `inputText` when present.
3. **`DashboardLayout.tsx`:**
   - Seed `userName` / `userRole` from `getStoredUser()` on initial render and fall back to `"Workspace"` if `/api/tenant/current` fails or returns empty, eliminating stuck `"Loading..."` labels.

---

## 6. What's Left to the Builder

- Exact Tailwind/CSS token styling matching `BusinessInsightsPage.tsx` and `theme.css` (light & dark mode, mobile `390px` responsiveness).
- Specific keyword-matching weights for pairing `KnowledgeGap` / `Conversation` topics with database tables/KPIs in `insights_fact_collector.py`.
- Unit and integration test suite structure covering fact collection, `LLMGateway` synthesis + fallback, strict `database_id` filtering, non-destructive archival, one-click action execution, and frontend rendering/interaction tests.
