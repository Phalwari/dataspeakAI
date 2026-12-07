# Production QA Remediation (`v1.1.1`) — Design Specification

- **Date:** 2026-12-06
- **Branch:** `prod_test_pr_sync`
- **Status:** Draft (Pending Approval)

---

## 1. Intent & Why

During live end-to-end browser QA of **CloudPulse B2B SaaS** on `https://dataspeak-ai.vercel.app/` (API: `https://13.237.205.10.sslip.io`, release `v1.1.0`), 9 real-world issues were uncovered spanning Neon PostgreSQL connectivity, LLM streaming failover timeouts, standalone widget bundling/HTTPS embedding, `Viewer` role RBAC & overview scoping, SSE error/trace rendering, multi-turn follow-up routing, and dark-mode UI contrast.

The goal of `v1.1.1` is to resolve all 9 issues in one cohesive release so that every CloudPulse persona (`admin@`, `billing@`, `product@`, `exec@`) and the standalone widget (`pk_live_cloudpulse`) pass live production browser QA end-to-end.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
1. **Unblock Neon PostgreSQL ERD & SQL Chat (P0):** Preserve SSL query parameters (`sslmode=require` / `connection_string`) in ERD connections and replace PostgreSQL startup `options="-c statement_timeout=..."` with in-transaction `SET LOCAL statement_timeout` so Neon, PgBouncer, and standard PostgreSQL all work reliably.
2. **Unblock Streaming LLM Failover & Multi-Step Synthesis (P0):** Ensure slow/dead primary provider keys (e.g., Gemini REST timeouts) never exhaust `LLMGateway.generate_stream`'s total timeout budget before secondary providers (Groq / OpenRouter) can execute.
3. **Ship Built `/widget.js` in Docker & HTTPS `/embed` Origin (P0):** Compile `dist/widget.js` inside `Dockerfile` into `/app/backend/static/widget.js`, and resolve external `https://` origin via `PUBLIC_API_URL` / `X-Forwarded-Proto` in `/embed/{public_key}` to eliminate Mixed Content blocks.
4. **Enable Read-Only RAG for `Viewer` While Blocking Direct DB Execution (P1):** Allow `Viewer` (`exec@cloudpulse.io`) to search the Knowledge Base (`/api/documents/search`) and run RAG/conversational `/api/chat` queries while continuing to block direct SQL/MongoDB execution (`403`) and preserving `can_execute_queries(viewer) == False`.
5. **Scope `/api/overview` to User Grants & History (P1):** Filter `connected_databases` and `database_activity` by `auth.filter_accessible_databases`, and scope non-admin query counts/timeline/`recent_queries` to `QueryLog.user_id == current_user.id`.
6. **Persist & Render Streamed SQL Errors and `engine_trace` (P1/P2):** Persist assistant error messages on `is_sql_error` in `chat_stream.py` so `ChatPage.tsx` does not lose the error bubble when `setActiveConvId` reloads conversation messages, and include `engine_trace` in streaming `complete_payload` and fallback/error events.
7. **Fix Multi-Turn Breakdown Follow-Up Routing (P1):** Normalize underscores vs. spaces in catalog table/column matching (`account_managers` ↔ `"account manager"`) and treat anaphoric breakdown cues (`break that down`, `break it down`, `grouped by`, `breakdown by`) as operational aggregation cues in `query_router.py`.
8. **Hide Unauthorized Mutation Controls & Fix Dark-Mode UI Bugs (P2/P3):** Gate mutation buttons in the UI using centralized role helpers in `src/app/utils/permissions.ts`, and replace hardcoded light backgrounds/low-contrast colors across `DatabasesPage.tsx`, `KnowledgeBasePage.tsx`, `ChatPage.tsx`, and `ChatbotWidgetPage.tsx`.

### Non-Goals
- Redesigning the Alembic schema (zero DB migrations required).
- Changing tenant demo seed data or re-seeding Neon / MongoDB Atlas / Cloudflare R2.
- Altering widget HMAC handshake or PII masking policies (already verified in CE-4 / CE-5).

### Anti-Goals (Failure Conditions Even If Tests Pass)
- Breaking existing offline CI gates (`tests/test_ce5_multitenant_e2e.py`, `tests/test_ce4_guardrails.py`, `tests/test_nr1_query_safety.py`, `tests/test_prod_qa_fixes.py`).
- Weakening SSRF host validation in `erd_service.py` when preserving `connection_string` / SSL parameters.
- Allowing `Viewer` to execute SQL or MongoDB queries via `source_preference="auto"` or `"hybrid"` routing.
- Relying on hidden frontend buttons alone for security without backend `403` enforcement.

---

## 3. Constraints

- **Existing CE-5 Test Contract:** `tests/test_ce5_multitenant_e2e.py` explicitly asserts `can_execute_queries(users[viewer_email]) is False` for `exec@cloudpulse.io`, `auditor@northstar.io`, and `compliance@medvista.io`. `can_execute_queries` MUST remain `False` for `Viewer`.
- **ERD SSRF Guardrail (AGENTS.md §4.7 D5):** `build_erd_connection_url` must still validate `host` via `validate_db_host_security` (and SQLite path via `validate_sqlite_path_security`) even when `db_conn.connection_string` is present.
- **Docker Image Footprint:** Node.js is only needed at build time to produce `dist/widget.js`; the final `runtime` image must remain `python:3.11-slim` without Node.js installed.
- **Trail Learning Compliance:** Never introduce `.union()` on ORM models with JSON columns; run `trail.cmd check` before committing/opening PR.

---

## 4. Approaches Considered

1. **Approach 1 — Single Cohesive `v1.1.1` Remediation Release (Chosen):**
   Ship all 5 workstreams together in atomic commits on one PR, run full backend + frontend CI checks, tag `v1.1.1` to deploy Lightsail + Vercel in lockstep, and re-verify all 19 CloudPulse checks in one browser QA pass.
2. **Approach 2 — Two-PR Split (Backend Hotfix `v1.1.1` + Frontend Polish `v1.1.2`):**
   Smaller per-PR diff, but doubles CI/CD + Lightsail/Vercel deployment cycles and leaves frontend error bubbles, RBAC buttons, and dark-mode contrast broken during intermediate QA.

**Decision:** User selected **Approach 1**.

---

## 5. Technical Design by Workstream

### Workstream 1: Neon PostgreSQL ERD & SQL Execution Compatibility (Bug #1)

1. **`backend/services/erd_service.py` (`build_erd_connection_url`):**
   - If `db_conn.connection_string` is populated (decrypting if encrypted via `DatabaseConnectionFactory.get_connection_url` or parsing with SQLAlchemy `make_url`):
     - Extract `url_obj = make_url(...)`.
     - For network DBs, validate `url_obj.host or db_conn.host` via `validate_db_host_security(..., allow_private=allow_private)`.
     - For `postgresql`, normalize driver to `postgresql+psycopg2` (or `postgresql`) and if `host` is non-local (`not in ("localhost", "127.0.0.1", "::1")`) and `"sslmode"` is absent from `url_obj.query`, default `sslmode=require` (matching `remote_loaders.normalize_cloud_db_url`).
     - When building from discrete fields (`host`, `port`, `database`, `username`, `password`) for `postgresql`, also append `?sslmode=prefer` (or `?sslmode=require` for known cloud hosts like `.neon.tech`, `.supabase.co`, `.rds.amazonaws.com` so local non-SSL Docker Postgres in CI continues to connect cleanly while Neon always uses SSL). *Engineering Call:* Use `?sslmode=require` when `"neon.tech"` / `"supabase"` / `"aws"` is in `host_str.lower()` and preserve any explicit query params on `connection_string`; otherwise omit forced `sslmode=require` on bare discrete fields so non-SSL test containers never break.
   - For `mysql`/`mariadb` with `connection_string`, strip unsupported URL `ssl-mode` query params in `create_erd_engine` or delegate SSL `connect_args` cleanly via `certifi` when needed.

2. **PostgreSQL `statement_timeout` Without Startup `options`:**
   - **`backend/services/sql_engine.py` (`execute_safe_sql`):**
     - Remove `"options": "-c default_transaction_read_only=on -c statement_timeout=10000"` from `connect_args` for PostgreSQL (keep `{"connect_timeout": 10}`).
     - `_apply_dialect_guardrails` already runs on every checked-out connection inside the transaction: update `SET statement_timeout = 10000;` to `SET LOCAL statement_timeout = 10000;` (using `SafeExecutionRequest.statement_timeout_ms` if provided, default `10000`) alongside `SET TRANSACTION READ ONLY;`.
   - **`backend/services/sql_agent.py` (`execute_dry_run_rollback`):**
     - Replace `connect_args = {"options": "-c statement_timeout=6000"}` with `connect_args = {"connect_timeout": 6}`.
     - Inside the nested transaction block (`with engine.connect() as conn:`), execute `conn.execute(text("SET LOCAL statement_timeout = 6000"))` for `postgresql` (wrapped in a `try/except` with savepoint/warning fallback so mock engines in unit tests remain unaffected).
   - **`backend/services/connection_factory.py` (`create_engine_instance`):**
     - Remove `connect_args["options"] = f"-c statement_timeout={statement_timeout_ms}"` for `postgresql` (keep `connect_args["connect_timeout"] = timeout_sec`), and attach a SQLAlchemy `connect` / `begin` usage or run `SET LOCAL statement_timeout` in `test_connection` (`SELECT 1`).

---

### Workstream 2: LLM Streaming Failover, Trace Completeness & Follow-Up Routing (Bugs #2, #5, #6, #8)

1. **`backend/services/llm_generation_service.py` (`LLMGateway`):**
   - Change default per-attempt `LLM_REQUEST_TIMEOUT` fallback from `15.0`s to `10.0`s (still overridable via `LLM_REQUEST_TIMEOUT` env var; update `docker-compose.prod.yml` default `${LLM_REQUEST_TIMEOUT:-10}` and `.env.example` to `10`).
   - Increase default `LLM_STREAM_TOTAL_TIMEOUT_SECONDS` from `18.0`s to `35.0`s (matching/exceeding `LLM_TOTAL_TIMEOUT_SECONDS=30.0` in `generate`) so even if `LLM_REQUEST_TIMEOUT=15` is set in Lightsail `.env`, a primary timeout (15s) still leaves 20s for Groq / OpenRouter failover!
   - **Provider-Level Timeout Cooldown in `generate` & `generate_stream`:** When a key fails with `Timeout` (network/provider hang rather than per-key 429 quota), cool down that key for 60s **and** cap per-provider timeout attempts to at most **1 key** per request before failing over immediately to the next provider in `provider_order` (`break` out of the `for key in gemini_keys:` loop on `Timeout`!). Currently `break` only exits the inner `for m in gemini_models:` loop, so if `GEMINI_API_KEYS` has 3 keys, it wastes `3 × 15s = 45s` timing out on Gemini before ever trying Groq! Breaking out of the outer key loop on `Timeout` cuts failover time from `N × timeout` to `1 × timeout` (~10–15s max) and immediately streams from Groq!

2. **`backend/routers/chat.py` & `backend/services/chat_stream.py` (Bugs #5 & #8):**
   - **Missing `engine_trace` on Stream Completion (Bug #8):** In `backend/routers/chat.py` (`on_stream_complete`, line ~2602), add `"engine_trace": msg_metadata.get("engine_trace")` to `complete_payload`! That ensures both live streamed responses AND `static_fallback` ("AI synthesis is temporarily unavailable") responses receive `engine_trace` in the final SSE `done: true` frame immediately without requiring a page reload.
   - **Disappearing Assistant Bubble on SQL Error (Bug #5):** In `backend/services/chat_stream.py` (`is_sql_error` block, line ~79):
     - Call `on_complete(f"*(Error: {user_safe_err})*")` (if `on_complete` is provided) before yielding the `err_payload`, and include `"message_id": returned_msg_id` and any `callback_extra_fields` (such as `"engine_trace"`) in `err_payload`.
     - In `src/app/pages/dashboard/ChatPage.tsx`: when `parsed.error` is received, ensure `parsed.done` preserves the non-empty error content (`m.content || *(Error: ${parsed.error})*`) and sets a ` skipNextFetchRef` or lets the persisted `assistant_msg` load cleanly when `setActiveConvId` updates on a new conversation.

3. **`backend/services/query_router.py` (Bug #6 — Multi-Turn Breakdown Follow-Up):**
   - Normalize table/column matching in `classify_query_route` and `auto_select_database`: match both underscore and space forms of catalog identifiers (`account_managers` matches `"account manager"` and `"account managers"`, `invoice_line_items` matches `"invoice line item"`).
   - Expand `has_raw_count_or_agg` / `has_agg_cue` and `ANAPHORA_PATTERNS` to include breakdown/grouping phrases: `break\s+(?:that|it|this|them)\s+down\s+by`, `breakdown\s+by`, `group(?:ed)?\s+by`, `split\s+(?:that|it|by)`.
   - In `chat.py`, when extracting `prior_database_id` from `past_messages`, if the prior assistant turn was `hybrid` and touched an accessible SQL/Mongo database in `sql_agent` / `engine_trace.step_trace` (or if `prior_database_id` is `None` and the user asks an anaphoric breakdown matching a single accessible DB's table/column catalog), resolve to that database instead of falling back to `rag`.

---

### Workstream 3: Standalone Widget Build in Docker & HTTPS `/embed` (Bug #3)

1. **`Dockerfile` Multi-Stage Widget Asset Build:**
   - Add stage 1: `FROM node:20-slim AS widget-builder`, `WORKDIR /frontend`, copy `package.json`, `package-lock.json`, `vite.widget.config.ts`, `tsconfig*.json`, and `src/widget/` (plus any shared imports referenced by `src/widget/`), run `npm ci --ignore-scripts` and `npx vite build --config vite.widget.config.ts`.
   - In the final `runtime` stage, copy `--from=widget-builder --chown=appuser:appuser /frontend/dist/widget.js /app/backend/static/widget.js` (which matches candidate #3 `os.path.join(backend_dir, "static", "widget.js")` in `backend/main.py:349`).
   - Also check `.dockerignore` (if present) so `package.json`, `package-lock.json`, `vite.widget.config.ts`, and `src/widget/` are NOT excluded from Docker build context!

2. **`backend/routers/widget.py` (`get_widget_embed_page` HTTPS Origin):**
   - Create helper `_resolve_public_api_origin(request: Request) -> str`:
     1. Check `os.getenv("PUBLIC_API_URL", "").strip()` first if configured.
     2. Otherwise inspect `X-Forwarded-Proto` (taking first comma-separated value, e.g. `"https"`) and `X-Forwarded-Host` / `Host` headers; also upgrade `http://` to `https://` automatically when `ENVIRONMENT == "production"` and host is not `localhost` / `127.0.0.1`.
   - Use `_resolve_public_api_origin(request)` for `api_origin` in `get_widget_embed_page` so `<script src="https://.../widget.js" data-api="https://...">` and CSP headers always use `https://` behind Nginx/Caddy/Lightsail load balancers.
   - Also add `--proxy-headers --forwarded-allow-ips=*` to `Dockerfile` / `docker-compose.prod.yml` `uvicorn` command as defense-in-depth.

---

### Workstream 4: `Viewer` Read-Only RAG Capability & Scoped `/api/overview` (Bugs #4 & #6b)

1. **Read-Only RAG Capability (`backend/auth.py` & `backend/dependencies.py`):**
   - Add `CAP_RAG_READ = "rag:read"` to `ROLE_CAPABILITIES` for `"Admin"`, `"Developer"`, `"Business Owner"`, `"Analyst"`, `"Member"`, and `"Viewer"`.
   - Add `can_read_rag(user) -> bool` in `backend/auth.py` (returns `True` for active users with `CAP_RAG_READ` or platform admins). **Keep `can_execute_queries(user)` unchanged (`False` for `"Viewer"`).**
   - Add `require_rag_reader` dependency in `backend/dependencies.py`.
   - **`backend/routers/documents.py` (`search_documents`):** Change `Depends(require_query_executor)` to `Depends(require_rag_reader)` so `Viewer` can run Knowledge Base semantic search & synthesis.
   - **`backend/routers/chat.py` (`chat_endpoint`):**
     - Change route dependency from `Depends(require_query_executor)` to `Depends(require_rag_reader)`.
     - Enforce `can_execute_queries(current_user)` strictly whenever DB execution is requested or selected:
       - **Pre-creation check:** At the very top of `chat_endpoint` (before creating `Conversation` or `Message` rows), if `req.source_preference == "database"` or `req.database_id is not None`, check `if not auth.can_execute_queries(current_user): raise HTTPException(status_code=403, detail="Insufficient permissions to execute queries")`.
       - **Router & ReAct gating (`Engineering Call`):** Gate both `query_router._get_router_accessible_databases` (`backend/services/query_router.py`) and `hybrid_agent_service._resolve_authorized_databases` (`backend/services/hybrid_agent_service.py`) on `if not auth.can_execute_queries(current_user): return []`. This ensures that even `Viewer` personas who hold read-only `UserDatabaseAccess` rows (such as `auditor@northstar.io` and `compliance@medvista.io`) can **never** trigger SQL or MongoDB execution via `source_preference="auto"` or `"hybrid"` ReAct — `"auto"` safely routes `Viewer` turns to `conversational` or `rag` (`HTTP 200`), while explicit DB requests fail closed with `HTTP 403`.
       - Also guard Branch B (`route_type == "sql"`) in `chat_endpoint` with `if not auth.can_execute_queries(current_user): raise HTTPException(403, ...)` as defense-in-depth.
   - **`backend/routers/chatbot_config.py` (`PUT /api/chatbot-config` — `Engineering Call`):** Change `PUT /api/chatbot-config` from `Depends(get_current_user)` to `Depends(require_key_manager)` (keeping `GET /api/chatbot-config` on `Depends(get_current_user)`) so backend `403` enforcement matches `canManageKeys` on `ChatbotWidgetPage.tsx` and satisfies Anti-Goal #4.

2. **Scoped `/api/overview` (`backend/routers/analytics.py` — `get_analytics_overview`):**
   - **Accessible Databases (`Engineering Call`):** Match the exact visibility rule of `GET /api/databases` (`backend/routers/databases.py:59-70`) via a shared helper `auth.get_visible_databases(db, current_user)`: if `auth.can_manage_sources(current_user)` (`Admin`, `Developer`, `Owner`), return all tenant `DatabaseConnection`s; otherwise return only connections linked in `UserDatabaseAccess` for `current_user.id`. Set `connected_databases = len(visible_dbs)` and build `database_activity` strictly over `visible_dbs` (`exec@cloudpulse.io` sees `0`, `billing@` sees `1`, `product@` sees `1`, `admin@` sees `2`, and `/dashboard` Overview always matches `/dashboard/databases`).
   - **Scoped Query Telemetry & Recent Queries:** If `auth.can_manage_tenant(current_user)` is `True` (`Admin`), show tenant-wide `QueryLog` metrics and `recent_queries` as today. Otherwise (`Member`, `Analyst`, `Viewer`), filter `QueryLog` queries (`total_queries`, `api_calls_today`, 7-day `query_data`, and `recent_queries`) by `models.QueryLog.user_id == current_user.id` so users never see another user's natural-language questions on their Overview dashboard.

---

### Workstream 5: Frontend Role Gating & Dark-Mode UI Fixes (Bugs #7 & #9)

1. **Centralized Role Helpers (`src/app/utils/permissions.ts`):**
   - Add pure helpers matching `backend/auth.py`:
     - `getStoredUser(): PermissionUser | null` (safely parses `localStorage.getItem("user")`)
     - `canManageSources(user)` (`Admin`, `Developer`, or `is_platform_admin`)
     - `canManageKeys(user)` (`Admin`, `Developer`, or `is_platform_admin`)
     - `canExecuteQueries(user)` (`Admin`, `Developer`, `Business Owner`, `Analyst`, `Member`, or `is_platform_admin` — `false` for `Viewer`)

2. **Role-Gated Mutation Controls (Bug #7):**
   - **`DatabasesPage.tsx`:** Hide `"Add Database"` button (and empty-state CTA) when `!canManageSources(currentUser)` (so `Viewer` and `Member` don't see an unpermitted `"Add Database"` button; for `Viewer` with 0 DBs, show clear read-only empty state `"No databases assigned to your role"`).
   - **`KnowledgeBasePage.tsx`:** Hide `"Upload Documents"` button and per-row Delete / destructive action controls when `!canManageSources(currentUser)`. Also surface HTTP `403` error detail in `Test AI Query` modal instead of misleading `"No matching results found"`.
   - **`ChatbotWidgetPage.tsx`:** When `!canManageKeys(currentUser)` (e.g., `Viewer`), render a clean read-only notice banner and disable/hide `"Generate Publishable Key"`, `"Add Current Origin"`, key rotate/revoke/delete, and save buttons instead of rendering broken placeholder controls after the `403`.
   - **`ChatPage.tsx`:** If `!canExecuteQueries(currentUser)` (`Viewer`), default `sourcePreference` to `"documents"` (if `"database"` was selected) and disable the `"Database (SQL)"` source pill with tooltip `"Your Viewer role has read-only Knowledge Base access"`.

3. **Dark-Mode Contrast & Layout Fixes (Bug #9):**
   - **`DatabasesPage.tsx`:** Fix the `TABLES / ROWS` stats badge container (`bg-white` -> `bg-muted/60 text-foreground`, prevent `"ROWS"` clipping and DB name overlap with `shrink-0` / `truncate`), and fix the Data Explorer modal header/footer/sidebar (`bg-white` -> `bg-card` / `bg-muted/40`, `text-foreground` / `text-muted-foreground`).
   - **`KnowledgeBasePage.tsx`:** Fix `Test AI Query` (`DialogContent`) transparent background (`bg-background text-foreground border-border`), constrain modal height with `max-h-[85vh] overflow-y-auto` so the header/close button never clips off-screen, fix `Image` checkbox overlapping `Min` Page Range input (responsive grid/flex gap), and replace hardcoded `bg-white` on `Search Filters` & chunk cards with `bg-card` / `bg-muted/40`.
   - **`ChatPage.tsx`:** Replace hardcoded `bg-white` / `bg-gray-50` on the Source Engine pill container, loading bubble, active conversation sidebar row, and suggested follow-up chips with theme-aware `bg-card` / `bg-muted` / `text-foreground` tokens and remove horizontal scrollbar on the pill bar.
   - **`ChatbotWidgetPage.tsx`:** Fix `"Standalone Chatbot Widget"` heading (`text-gray-900` -> `text-foreground`), `"Add Current Origin"` button contrast, and `Zero Secret Leakage` / `CSS Isolation` info cards (`bg-white` -> `bg-card text-card-foreground`).

---

## 6. Verification & Release Plan

1. **Automated Unit & Integration Tests:**
   - Extend `tests/test_prod_qa_fixes.py` (or `tests/test_prod_qa_v111_fixes.py`) covering all backend fixes (Neon `connection_string` + SSL ERD URL, Postgres `SET LOCAL statement_timeout` without startup `options`, `LLMGateway` outer-key-loop `Timeout` break + 35s stream deadline, `engine_trace` in `on_stream_complete` + `is_sql_error` persistence, `account_manager` breakdown follow-up routing, `/embed` `X-Forwarded-Proto: https` origin, `Viewer` RAG chat + KB search `200` vs SQL `403`, and scoped `/api/overview`).
   - Run existing regression suites (`test_ce5_multitenant_e2e.py`, `test_ce4_guardrails.py`, `test_nr1_query_safety.py`, `test_phase2_stage_b_chat_widget.py`, `test_cloud_deployment_configs.py`).
   - Run frontend `npm run typecheck`, `npm test`, `npm run build`, and `npm run build:widget`.
   - Run `trail.cmd check`.
2. **Release & Live Browser QA:**
   - Open PR to `main`, verify GitHub Actions CI passes, merge, and tag `v1.1.1` to trigger Lightsail + Vercel production deployments.
   - Re-run the CloudPulse browser QA pass across Phases 1–7 to verify every fix live in production.
