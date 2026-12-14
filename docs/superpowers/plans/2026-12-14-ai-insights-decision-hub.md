# AI Insights Decision Hub Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform `/dashboard/ai-insights` into DataSpeakAI's cross-source executive decision hub combining Insights V2 database metrics, chat/voice/knowledge-gap intelligence, inline charts, provenance, one-click action execution, and fixes for all 16 production audit bugs.

**Architecture:** A bounded multi-source fact collector (`insights_fact_collector.py`) gathers real KPIs, trends, chat topics, open knowledge gaps, and alert/quality signals into `FactPacket` items keyed by `fact_id`. `InsightsEngine` (`insights_engine.py`) synthesizes narratives via tenant-aware `LLMGateway` (`provider="auto"`) with a data-grounded deterministic fallback, attaches deterministic `chart_json`/`sources_json`/`evidence_json`, and archives prior active insights non-destructively; `insights_action_executor.py` executes typed in-app actions (`create_alert`, `save_analysis`, `resolve_knowledge_gap`) and `AIInsightsPage.tsx` renders the compact Decision Hub UI with Recharts mini-charts and confirmation modals.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic (`031`), Pydantic v2, `LLMGateway`, React 19, TypeScript, Tailwind CSS v4, Recharts 3, Vitest, Pytest.

**Spec:** [2026-12-14-ai-insights-decision-hub-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/pull_main_into_trail_v2/docs/superpowers/specs/2026-12-14-ai-insights-decision-hub-design.md)

## Global Constraints

- Linear Alembic migration `031_ai_insights_decision_hub` (`down_revision = "030_widget_key_appearance"`), additive and idempotent for SQLite and PostgreSQL.
- Strictly read-only parameterized SQL (`execute_safe_sql`, `validate_read_only_sql`, or SQLAlchemy `text()` with bound parameters) against customer databases.
- Preserve existing response keys (`summary`, `insights`, `available_categories`, `has_connected_sources`, `message`, `refreshed_count`) and `ie.generate` patchability for backward compatibility with Phase 3 & Dec 10 QA suites.
- Whitelist `action_url` against `src/app/routes.ts` paths (`/dashboard/insights`, `/dashboard/chat`, `/dashboard/alerts`, `/dashboard/analyses`, `/dashboard/knowledge-base`, `/dashboard/evidence`, `/dashboard/logs`, `/dashboard/databases`, `/dashboard/monitoring`), remapping `/dashboard/analytics` to `/dashboard/insights`.
- RBAC: `resolve_knowledge_gap` enforces `can_manage_sources` (`403` otherwise); `refresh`, `create_alert`, and `save_analysis` use `get_current_user`.

## Review Focus

1. **SQLite path redaction across OS formats (Task 1):** `sqlite:////app/data/sqlite_dbs/shopify_t21_5.db` and `sqlite:///C:/Users/app/demo.db` must redact directory prefixes to `sqlite:///.../shopify_t21_5.db` and `sqlite:///.../demo.db`, while leaving `sqlite:///:memory:` unchanged.
2. **Offline/slow DB & MongoDB `tables_count=None` handling (Task 2):** An unreachable Postgres or MongoDB connection must fail closed within the per-connection budget without crashing collection or emitting `"0 Tables Mapped"`, while healthy sources and chat/gap facts still populate `FactPacket`.
3. **LLM hallucinated `fact_ids` / legacy routes / `ie.generate` compatibility (Task 3):** Unknown `fact_ids` or malformed JSON fall back safely, valid `fact_ids` overwrite `chart_json`/`sources_json`/`evidence_json` deterministically, `/dashboard/analytics` remaps to `/dashboard/insights`, and `patch.object(ie, "generate", ...)` returning `str` works unmodified.
4. **Idempotent double-execution & RBAC denial on actions (Task 4):** Calling `POST /api/insights/recommendations/{id}/execute` twice returns the existing resource without creating duplicate `AlertRule`/`SavedAnalysis`/FAQ entries; a member without `can_manage_sources` calling `resolve_knowledge_gap` gets HTTP `403` with `rec.status` remaining `"pending"`.
5. **Initial `0` KPI flash, empty-DB filter behavior & Chat prompt deep-link (Task 5):** Initial load shows skeletons instead of `0`s; selecting a DB with 0 insights renders an empty-state CTA without auto-triggering generation; `ChatPage` pre-fills `inputText` from `?prompt=...`.

---

### Task 1: Additive Schema, Alembic Migration `031`, & SQLite Path Redaction

**Files:**
- Create: `backend/migrations/versions/031_ai_insights_decision_hub.py`
- Modify: `backend/models.py:699-731`
- Modify: `backend/schemas.py:207-225,1293-1350`
- Test: `tests/test_ai_insights_decision_hub_schema.py`

**Interfaces:**
- Produces ORM columns on `GeneratedInsight` (`batch_id`, `chart_json`, `sources_json`, `evidence_json`, `generation_mode`, `llm_provider`, `helpful_vote`) and `Recommendation` (`action_payload_json`, `executed_resource_type`, `executed_resource_id`, `executed_resource_url`, `executed_at`).
- Produces Pydantic schemas: `InsightChartPayload`, `InsightSourceChip`, `InsightEvidencePayload`, `RecommendationExecuteRequest`, `RecommendationExecuteResponse`, `InsightFeedbackRequest`, plus updated `RecommendationItem`, `GeneratedInsightItem`, and `DatabaseConnectionResponse.redact_credentials`.

- [ ] **Step 1: Write the failing schema & redaction tests**

```python
def test_sqlite_path_redaction_across_os_formats():
    from schemas import DatabaseConnectionResponse
    posix = DatabaseConnectionResponse(id=1, name="Shopify", db_type="sqlite", status="connected", connection_string="sqlite:////app/data/sqlite_dbs/shopify_t21_5.db")
    win = DatabaseConnectionResponse(id=2, name="Win", db_type="sqlite", status="connected", connection_string="sqlite:///C:/Users/app/demo.db")
    mem = DatabaseConnectionResponse(id=3, name="Mem", db_type="sqlite", status="connected", connection_string="sqlite:///:memory:")
    assert posix.connection_string == "sqlite:///.../shopify_t21_5.db"
    assert win.connection_string == "sqlite:///.../demo.db"
    assert mem.connection_string == "sqlite:///:memory:"

def test_generated_insight_and_recommendation_decision_hub_columns(db_session):
    from models import GeneratedInsight, Recommendation
    assert hasattr(GeneratedInsight, "batch_id") and hasattr(GeneratedInsight, "chart_json")
    assert hasattr(GeneratedInsight, "sources_json") and hasattr(GeneratedInsight, "evidence_json")
    assert hasattr(GeneratedInsight, "generation_mode") and hasattr(GeneratedInsight, "llm_provider")
    assert hasattr(GeneratedInsight, "helpful_vote")
    assert hasattr(Recommendation, "action_payload_json") and hasattr(Recommendation, "executed_resource_url")
    assert hasattr(Recommendation, "executed_resource_type") and hasattr(Recommendation, "executed_at")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_ai_insights_decision_hub_schema.py -v`
Expected: FAIL (`AssertionError` on unredacted SQLite paths and missing ORM attributes).

- [ ] **Step 3: Add ORM columns, Alembic migration `031`, Pydantic schemas, and SQLite redaction**

- In `backend/models.py`, add nullable columns to `GeneratedInsight` (`batch_id: String(64) index=True`, `chart_json: JSON`, `sources_json: JSON`, `evidence_json: JSON`, `generation_mode: String(32)`, `llm_provider: String(64)`, `helpful_vote: Integer`) and `Recommendation` (`action_payload_json: JSON`, `executed_resource_type: String(50)`, `executed_resource_id: Integer`, `executed_resource_url: String(255)`, `executed_at: DateTime`).
- Create `backend/migrations/versions/031_ai_insights_decision_hub.py` (`revision = "031_ai_insights_decision_hub"`, `down_revision = "030_widget_key_appearance"`) checking `inspector.get_columns(...)` before adding columns and creating `ix_generated_insights_batch_id` idempotently.
- In `backend/schemas.py`, add `InsightChartPayload`, `InsightSourceChip`, `InsightEvidencePayload`, `RecommendationExecuteRequest`, `RecommendationExecuteResponse`, `InsightFeedbackRequest`; extend `RecommendationItem` and `GeneratedInsightItem` with optional defaults (`None` / `[]`); update `DatabaseConnectionResponse.redact_credentials` to normalize `sqlite:///` file paths (preserving `:memory:`) to `sqlite:///.../<basename>`.

- [ ] **Step 4: Run schema & migration tests to verify they pass**

Run: `pytest tests/test_ai_insights_decision_hub_schema.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/models.py backend/schemas.py backend/migrations/versions/031_ai_insights_decision_hub.py tests/test_ai_insights_decision_hub_schema.py
git commit -m "feat(insights): add decision hub schema, migration 031, and sqlite path redaction"
```

---

### Task 2: Multi-Source Fact Collector (`insights_fact_collector.py`)

**Files:**
- Create: `backend/services/insights_fact_collector.py`
- Test: `tests/test_insights_fact_collector.py`

**Interfaces:**
- Consumes: `db_pipeline_service.run_db_pipeline`, `models.DatabaseConnection`, `models.Conversation`, `models.Message`, `models.MessageFeedback`, `models.KnowledgeGap`, `models.AlertEvent`, `models.SchemaDriftEvent`, `models.DataQualityIssue`, `models.QueryLog`, `knowledge_gap_service.scrub_question`.
- Produces: `collect_fact_packet(db: Session, tenant_id: int, database_id: Optional[int] = None, *, budget_seconds: float = 3.5, progress_cb: Optional[Callable[[str, str], None]] = None) -> Dict[str, Any]` returning `{"tenant_name": str, "database_id": Optional[int], "has_data": bool, "facts": List[Dict[str, Any]], "telemetry": Dict[str, Any]}`.

- [ ] **Step 1: Write the failing fact-collector tests**

```python
def test_collect_fact_packet_combines_db_v2_chats_and_gaps(fact_env, monkeypatch):
    from services.insights_fact_collector import collect_fact_packet
    # Mock db_pipeline_service.run_db_pipeline to return revenue KPI + trend chart for Shopify (SQLite)
    # Seed 14d web/widget Conversations, negative MessageFeedback, and open KnowledgeGap ("refund policy for Shopify")
    packet = collect_fact_packet(fact_env["db"], fact_env["tenant"].id, None)
    assert packet["tenant_name"] == "CloudPulse B2B SaaS"
    assert packet["has_data"] is True
    fact_ids = {f["fact_id"] for f in packet["facts"]}
    assert any(fid.startswith("db_") for fid in fact_ids)
    assert any(fid.startswith("gap_") or fid.startswith("chat_") for fid in fact_ids)
    assert any(f["category"] == "cross_source" or any(s["type"] == "chat" for s in f["sources_json"]) for f in packet["facts"])
    # SQL fact offers create_alert + save_analysis; gap fact offers resolve_knowledge_gap (draft_answer=None when uncorroborated)
    sql_fact = next(f for f in packet["facts"] if f["fact_id"].startswith("db_"))
    assert {"create_alert", "save_analysis"} <= {a["action_kind"] for a in sql_fact["available_actions"]}

def test_collect_fact_packet_mongo_and_offline_db_resilience(fact_env, monkeypatch):
    from services.insights_fact_collector import collect_fact_packet
    # Seed offline Postgres (run_db_pipeline raises TimeoutError) and MongoDB (metric_recipe only, no create_alert)
    packet = collect_fact_packet(fact_env["db"], fact_env["tenant"].id, None, budget_seconds=1.0)
    assert not any("0 Tables Mapped" in f["headline"] for f in packet["facts"])
    mongo_facts = [f for f in packet["facts"] if f.get("db_type") == "mongodb"]
    for mf in mongo_facts:
        assert "create_alert" not in {a["action_kind"] for a in mf["available_actions"]}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_insights_fact_collector.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.insights_fact_collector'`).

- [ ] **Step 3: Implement `collect_fact_packet` in `backend/services/insights_fact_collector.py`**

Implement bounded collection (`time.monotonic()` deadline):
- Invoke `progress_cb("collecting_databases", ...)` and collect Insights V2 `key_metrics`, `charts` (`kind in ("trend", "bar")`, capped at 12 points), and `narrative_highlights` across up to 6 tenant `DatabaseConnection`s (each capped by remaining budget; catch exceptions into `source_warnings` so one offline DB never breaks collection).
- Invoke `progress_cb("collecting_chats", ...)` and aggregate last-14d `Conversation` (`web`, `widget`, `voice`), `MessageFeedback` negative counts, and top 5 open `KnowledgeGap` clusters (`scrub_question` / already scrubbed), plus `AlertEvent`, `SchemaDriftEvent`, `DataQualityIssue`, and `QueryLog` (emitted only when `failure_rate_pct >= 5.0` or `avg_latency_ms >= 1200.0`).
- Pair overlapping keywords between open gaps / chat topics and DB/table/KPI names into `cross_source` fact candidates; populate `available_actions` per the spec's source rules (`create_alert` SQL-only, `save_analysis` SQL + MongoDB `metric_recipe`, `resolve_knowledge_gap` with `draft_answer` only when corroborated, plus `ask_chat` / `open_db_insights` / `open_logs`).

- [ ] **Step 4: Run fact-collector tests to verify they pass**

Run: `pytest tests/test_insights_fact_collector.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/insights_fact_collector.py tests/test_insights_fact_collector.py
git commit -m "feat(insights): add bounded multi-source FactPacket collector"
```

---

### Task 3: Grounded `LLMGateway` Synthesis, Fallback & Non-Destructive Archival (`insights_engine.py`)

**Files:**
- Modify: `backend/services/insights_engine.py:1-630`
- Modify: `tests/test_phase3_ai_insights_regression.py:448-464`
- Test: `tests/test_insights_engine_grounded.py`

**Interfaces:**
- Consumes: `collect_fact_packet` from Task 2, `LLMGateway` from `backend/services/llm_generation_service.py`, Task 1 ORM columns.
- Produces:
  - Module-level `generate(prompt: str, *, provider: str = "auto", temperature: float = 0.2, tenant_id: Optional[int] = None, user: Optional[Any] = None, deadline: Optional[float] = None) -> str` (wraps `LLMGateway().generate_sync(...)`, returning `str` so `patch.object(ie, "generate", ...)` in `test_qa_2026_12_10_analytics_insights.py` continues passing).
  - `InsightsEngine.refresh_tenant_insights(cls, tenant_id: int, database_id: Optional[int], db: Session, *, user: Optional[models.User] = None, progress_cb: Optional[Callable[[str, str], None]] = None) -> List[models.GeneratedInsight]`.
  - `InsightsEngine.persist_tenant_insights(...)` archiving prior `active` insights (`status = "archived"`) with `batch_id` instead of deleting them, and preserving `database_id` per single-DB fact (`None` for cross-source/chat).

- [ ] **Step 1: Write the failing grounded synthesis & archival tests**

```python
def test_grounded_llm_synthesis_attaches_fact_charts_and_remaps_analytics(engine_env, monkeypatch):
    from services import insights_engine as ie
    # Mock ie.generate to return JSON referencing fact_id "db_1_kpi_0" with action_url "/dashboard/analytics"
    # Assert persisted insight gets chart_json/sources_json/evidence_json from fact "db_1_kpi_0",
    # action_url is remapped to "/dashboard/insights", and generation_mode == "llm".

def test_unknown_fact_ids_trigger_data_grounded_fallback(engine_env, monkeypatch):
    from services import insights_engine as ie
    # Mock ie.generate to return [{"title": "Fake", "fact_ids": ["nonexistent_99"], "summary": "999% growth"}]
    # Assert fallback emits grounded cards from FactPacket with generation_mode == "deterministic".

def test_refresh_archives_prior_active_insights_without_orphans(engine_env):
    from services.insights_engine import InsightsEngine
    first = InsightsEngine.refresh_tenant_insights(1, None, engine_env["db"])
    second = InsightsEngine.refresh_tenant_insights(1, None, engine_env["db"])
    archived = engine_env["db"].query(models.GeneratedInsight).filter_by(tenant_id=1, status="archived").all()
    assert len(archived) == len(first)
    assert all(i.batch_id != archived[0].batch_id for i in second)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_insights_engine_grounded.py -v`
Expected: FAIL (`AttributeError` / old delete behavior / missing `chart_json`).

- [ ] **Step 3: Update `backend/services/insights_engine.py` and `tests/test_phase3_ai_insights_regression.py`**

- Replace legacy `from services.llm_generation_service import generate` with module-level `generate(...)` delegating to `LLMGateway().generate_sync(provider=provider, tenant_id=tenant_id, user=user, purpose="insights", deadline=deadline)` and tracking last resolved provider via a thread-local / contextvar helper `_last_llm_provider` so `ie.generate` still returns `str`.
- Update `InsightsEngine.synthesize_insights_with_ai` to accept `fact_packet` (or legacy `(telemetry, anomalies, database_id)` for backward-compatible unit tests like `test_insights_prompt_has_no_internal_ids_and_output_is_scrubbed`), enforce `fact_ids` validation, attach `chart_json`, `sources_json`, `evidence_json`, `action_payload_json`, and validate `action_url` against `VALID_INSIGHT_ROUTES` (remapping `/dashboard/analytics` -> `/dashboard/insights`).
- Update `generate_deterministic_fallback` to synthesize rich business + chat/gap cards from `FactPacket["facts"]` when available (keeping legacy `telemetry` fallback signature intact).
- Update `persist_tenant_insights` to set `status = "archived"` on prior `active` insights in scope (Global archives all tenant active rows; DB-scoped archives `database_id == X`), generate a UUID `batch_id`, and store `database_id` from each insight's source fact (`None` for cross-source/chat).
- Update `test_child_recommendations_not_orphaned_on_refresh` in `tests/test_phase3_ai_insights_regression.py` to verify prior insights are `archived` and active recommendation count matches `persisted_2` with zero orphaned recommendations.

- [ ] **Step 4: Run engine & regression tests**

Run: `pytest tests/test_insights_engine_grounded.py tests/test_phase3_ai_insights_regression.py tests/test_qa_2026_12_10_analytics_insights.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/insights_engine.py tests/test_insights_engine_grounded.py tests/test_phase3_ai_insights_regression.py
git commit -m "feat(insights): ground synthesis via LLMGateway and archive prior batches"
```

---

### Task 4: Insights Router Overhaul, SSE Stream, Feedback & One-Click Action Executor

**Files:**
- Create: `backend/services/insights_action_executor.py`
- Modify: `backend/routers/insights.py:89-345`
- Test: `tests/test_insights_router_and_executor.py`

**Interfaces:**
- Consumes: Task 1 schemas/models, Task 3 `insights_engine.refresh_tenant_insights`, `alert_service.evaluate_alert_rule`, `analysis_scheduler.build_analysis_snapshot`, `knowledge_gap_service.resolve_gap_to_kb`, `sql_engine.validate_read_only_sql`, `auth.can_manage_sources`.
- Produces:
  - `execute_recommendation_action(db: Session, current_user: models.User, recommendation_id: int, overrides: schemas.RecommendationExecuteRequest) -> schemas.RecommendationExecuteResponse`
  - Updated `GET /api/insights` (`include_global: bool = False`, one-time empty-tenant bootstrap only when `database_id is None` and total tenant `GeneratedInsight` count == 0, `critical_count` counting `critical|warning|alert`, `status` supporting `active|dismissed|archived|all`).
  - `GET /api/insights/refresh/stream` (SSE progress events) & updated `POST /api/insights/refresh` (passes `user=current_user`).
  - `POST /api/insights/recommendations/{recommendation_id}/execute` & `POST /api/insights/{insight_id}/feedback`.

- [ ] **Step 1: Write the failing router & action-executor tests**

```python
def test_get_insights_does_not_generate_on_db_filter_and_counts_alerts(router_env):
    # Filtering by database_id=2 with 0 insights returns 200 and [] without calling refresh_tenant_insights
    # Active insight with severity="alert" increments summary.critical_count

def test_execute_create_alert_and_idempotency(router_env):
    # POST /api/insights/recommendations/{rec_id}/execute with action_kind="create_alert"
    # Creates approved GlossaryTerm + AlertRule, marks rec completed, returns executed_resource_url="/dashboard/alerts"
    # Second POST returns same executed_resource_id without creating a second AlertRule

def test_execute_resolve_knowledge_gap_enforces_rbac_and_publishes_faq(router_env):
    # Member without can_manage_sources gets 403 and rec.status stays "pending"
    # Admin/source manager resolves gap synchronously -> returns "/dashboard/knowledge-base"

def test_execute_save_analysis_and_insight_feedback(router_env):
    # POST /api/insights/recommendations/{rec_id}/execute with action_kind="save_analysis" -> creates SavedAnalysis + snapshot
    # POST /api/insights/{id}/feedback with {"helpful_vote": 1} persists vote
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_insights_router_and_executor.py -v`
Expected: FAIL (`404 Not Found` on `/execute` and `/feedback`, and old `GET /api/insights` behavior).

- [ ] **Step 3: Implement `insights_action_executor.py` and update `backend/routers/insights.py`**

- In `backend/services/insights_action_executor.py`: implement `execute_recommendation_action` with tenant ownership check, idempotency check (`rec.status == "completed"` and `rec.executed_resource_url`), and typed handlers:
  - `create_alert`: validate `glossary_sql` via `validate_read_only_sql(sql, dialect=conn.db_type)`, create/reuse approved `GlossaryTerm`, create `AlertRule`, call `alert_service.evaluate_alert_rule(db, rule, preview_only=False)`.
  - `save_analysis`: create `SavedAnalysis` (`query_template` or `metric_recipe`), call `analysis_scheduler.build_analysis_snapshot(db, analysis)` and persist `AnalysisSnapshot`.
  - `resolve_knowledge_gap`: enforce `auth.can_manage_sources(current_user)` (`403` if false), load tenant `KnowledgeGap`, call `knowledge_gap_service.resolve_gap_to_kb(...)`.
  - Update `rec.status = "completed"`, `executed_resource_type`, `executed_resource_id`, `executed_resource_url`, `executed_at`, and log `AuditLog`.
- In `backend/routers/insights.py`:
  - Update `_serialize_insight` to include `chart_json`, `sources_json`, `evidence_json`, `generation_mode`, `llm_provider`, `helpful_vote`, and recommendation execution fields.
  - Update `get_ai_insights` (`include_global: bool = Query(False)`, one-time bootstrap only when `database_id is None` and total tenant insights == 0, `critical_count` including `"alert"`).
  - Add `GET /api/insights/refresh/stream` emitting SSE `data: {"stage": ..., "message": ...}` events and `POST /api/insights/{insight_id}/feedback` + `POST /api/insights/recommendations/{recommendation_id}/execute`.

- [ ] **Step 4: Run router & existing insights regression tests**

Run: `pytest tests/test_insights_router_and_executor.py tests/test_insights_audit.py tests/test_insights_cache_version.py tests/test_phase3_ai_insights_regression.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/services/insights_action_executor.py backend/routers/insights.py tests/test_insights_router_and_executor.py
git commit -m "feat(insights): add one-click action executor, SSE refresh stream, and strict scoping"
```

---

### Task 5: Frontend Decision Hub UI, Mini-Charts, Modals, `ChatPage` Prompt & `DashboardLayout` Fix

**Files:**
- Create: `src/app/pages/dashboard/ai-insights/InsightMiniChart.tsx`
- Create: `src/app/pages/dashboard/ai-insights/ActionExecuteModal.tsx`
- Modify: `src/app/pages/dashboard/AIInsightsPage.tsx:1-657`
- Modify: `src/app/pages/dashboard/ChatPage.tsx:109-125,360-368`
- Modify: `src/app/components/DashboardLayout.tsx:53-58,149-160`
- Test: `src/app/pages/dashboard/AIInsightsPage.test.tsx`

**Interfaces:**
- Consumes: `GET /api/insights`, `GET /api/insights/refresh/stream` (fallback `POST /api/insights/refresh`), `POST /api/insights/recommendations/{id}/execute`, `POST /api/insights/{id}/feedback`, `GET /api/databases`.
- Produces: `InsightMiniChart`, `ActionExecuteModal`, updated `AIInsightsPage`, `parseChatLaunchParams` returning `{ databaseId, source, prompt }`, and non-blocking `DashboardLayout` user/org hydration.

- [ ] **Step 1: Write the failing frontend Vitest suite**

```tsx
// src/app/pages/dashboard/AIInsightsPage.test.tsx
it("renders KPI skeletons during initial load instead of literal zeros", async () => {
  // Pending fetch -> asserts skeleton elements present and "0" KPI counters are not flashed
});

it("does not trigger generation when switching to a DB with zero insights and shows CTA", async () => {
  // Mock GET /api/insights?database_id=25 -> empty insights; asserts empty state + "Generate for Shopify" CTA
});

it("executes a recommendation via confirmation modal and renders Executed link", async () => {
  // Click "Create Alert" -> confirm modal -> POST .../execute -> renders "Executed · View" linking to /dashboard/alerts
});

it("parseChatLaunchParams extracts prompt for AI Chat pre-fill", () => {
  // parseChatLaunchParams(new URLSearchParams("database_id=18&prompt=Why+did+MRR+drop")) -> prompt === "Why did MRR drop"
});
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx vitest run src/app/pages/dashboard/AIInsightsPage.test.tsx`
Expected: FAIL (missing `InsightMiniChart`, `ActionExecuteModal`, `prompt` field in `parseChatLaunchParams`, old KPI `0` flash).

- [ ] **Step 3: Implement frontend components & fixes**

- Create `InsightMiniChart.tsx` using Recharts (`AreaChart` for `trend`, `BarChart` for `bar`, delta badge for `kpi_delta`, `ResponsiveContainer`).
- Create `ActionExecuteModal.tsx` supporting pre-filled editable inputs for `create_alert`, `save_analysis`, and `resolve_knowledge_gap` (disabling `resolve_knowledge_gap` with tooltip when `!canManageSources(currentUser)`).
- Update `AIInsightsPage.tsx`: compact 4-column KPI bar (`grid-cols-2 lg:grid-cols-4`) with loading skeletons; `Active / Dismissed / History` tabs + filter loading indicator; confirmation dialog before destructive refresh + SSE progress banner; source chips + collapsible `Evidence & Provenance` drawer; accessible `aria-label` on checkboxes/selects; honest engine badge + thumbs up/down feedback; non-occluding `top-right` toast options.
- Update `ChatPage.tsx`: extend `parseChatLaunchParams` to parse `prompt` and initialize `inputText` from `launchParams.prompt ?? ""`.
- Update `DashboardLayout.tsx`: initialize `userName`/`userRole` from `getStoredUser()`, fall back `organizationName` to `"Workspace"` if `/api/tenant/current` fails or returns empty.

- [ ] **Step 4: Run Vitest & TypeScript check**

Run: `npx vitest run src/app/pages/dashboard/AIInsightsPage.test.tsx`
Run: `npm run typecheck`
Expected: PASS with 0 TypeScript errors.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/ai-insights/ src/app/pages/dashboard/AIInsightsPage.tsx src/app/pages/dashboard/AIInsightsPage.test.tsx src/app/pages/dashboard/ChatPage.tsx src/app/components/DashboardLayout.tsx
git commit -m "feat(ui): upgrade AI Insights Decision Hub with charts, 1-click actions, and UX fixes"
```
