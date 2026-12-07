# Production QA Remediation (`v1.1.1`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all 9 live production QA bugs uncovered on CloudPulse B2B SaaS (`https://dataspeak-ai.vercel.app/`) so PostgreSQL ERD/SQL chat, streaming LLM failover, standalone widget embedding, `Viewer` read-only RAG/KB access, scoped dashboard overview, and dark-mode UI all work end-to-end in `v1.1.1`.

**Architecture:** Five self-contained workstreams aligned with existing service boundaries: (1) decrypt/preserve `connection_string` + SSL in `erd_service.py` and replace PostgreSQL startup `options="-c statement_timeout=..."` with transaction-scoped `SET LOCAL statement_timeout`; (2) cap per-provider timeout attempts to 1 key with a `35s` streaming budget in `LLMGateway`, persist `is_sql_error` messages + `engine_trace` in `chat_stream.py`/`chat.py`, and normalize underscore/breakdown follow-ups in `query_router.py`; (3) compile `dist/widget.js` via a `node:20-slim` build stage in `Dockerfile` and resolve HTTPS origin in `widget.py`; (4) add `CAP_RAG_READ` (`can_read_rag`) for `Viewer` while keeping `can_execute_queries == False`, gate `PUT /api/chatbot-config`, and scope `/api/overview`; (5) centralize frontend role capability checks in `permissions.ts`, preserve streamed error bubbles, hide unpermitted mutation buttons, and fix dark-mode contrast/layout bugs across 4 dashboard pages.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Pydantic v2, `httpx`, Pytest, React 18, TypeScript, Vite 6, Tailwind CSS v4, Vitest, Docker multi-stage build.

**Spec:** `docs/superpowers/specs/2026-12-06-prod-qa-v111-remediation-design.md`

## Global Constraints

- `can_execute_queries(viewer)` MUST remain `False` for `Viewer` roles (`tests/test_ce5_multitenant_e2e.py` contract).
- `build_erd_connection_url` MUST still enforce `validate_db_host_security(..., allow_private=allow_private)` and `validate_sqlite_path_security` even when `db_conn.connection_string` is used (AGENTS.md §4.7 D5).
- Final `runtime` stage in `Dockerfile` MUST remain `python:3.11-slim` without Node.js installed.
- Never use SQLAlchemy `.union()` on ORM models with JSON columns; run `trail.cmd check` before committing or opening a PR.
- Zero Alembic schema migrations are added or required.

## Review Focus

1. **Fernet-encrypted `DatabaseConnection.connection_string` in `build_erd_connection_url`:** Production seeders store encrypted URIs (`gAAAA...`); `build_erd_connection_url` must decrypt via `decrypt_password` before `make_url`, validate SSRF host safety on the parsed host, and preserve `?sslmode=require` (tested in Task 1).
2. **Multi-key primary provider timeouts starving secondary providers:** When `GEMINI_API_KEYS` has multiple keys and Gemini's endpoint hangs, `LLMGateway.generate` and `generate_stream` must break out of the outer per-provider key loop on the first `Timeout` (after cooling down that key) so Groq/OpenRouter runs immediately within the `35s` stream deadline (tested in Task 2).
3. **Streamed SQL failure on a brand-new conversation (`conversation_id=None`):** `stream_chat_response` must call `on_complete` on `is_sql_error` so an assistant message + `engine_trace` are persisted in the DB before `ChatPage.tsx` calls `setActiveConvId` and fetches messages (tested in Task 2).
4. **Comma-separated `X-Forwarded-Proto` (`"https, http"`) behind chained proxies on `/embed/{public_key}`:** `_resolve_public_api_origin` must take the first forwarded scheme/host token and emit `https://` for both `<script src>` and `data-api` without breaking CSP headers (tested in Task 3).
5. **`Viewer` holding a `UserDatabaseAccess` row (`auditor@northstar.io` / `compliance@medvista.io`) sending `"auto"` vs `"database"` chat requests:** `"auto"` must return `[]` from `_get_router_accessible_databases` and `_resolve_authorized_databases` when `not can_execute_queries(user)` (routing to `rag` `200` with zero SQL queries), while `source_preference="database"` fails closed with `403` before creating orphan `Conversation` rows (tested in Task 4).

---

## File Map

- **Create:**
  - `tests/test_prod_qa_v111_fixes.py` — Backend regression suite covering Tasks 1–4 and all 5 Review Focus cases.
  - `src/app/utils/permissions.test.ts` — Frontend unit tests for centralized RBAC capability helpers (`canManageSources`, `canManageKeys`, `canExecuteQueries`, `getStoredUser`).
- **Modify:**
  - `backend/services/erd_service.py` — Decrypt & honor `db_conn.connection_string` + preserve/default SSL for cloud PostgreSQL while enforcing SSRF host validation.
  - `backend/services/sql_engine.py` — Drop PostgreSQL startup `options="-c ..."` in `connect_args`; use `SET LOCAL statement_timeout` inside `_apply_dialect_guardrails`.
  - `backend/services/sql_agent.py` — Drop PostgreSQL startup `options="-c statement_timeout=6000"` in `execute_dry_run_rollback`; run `SET LOCAL statement_timeout = 6000` inside the nested transaction.
  - `backend/services/connection_factory.py` — Drop PostgreSQL startup `options` in `create_engine_instance`; apply `SET LOCAL statement_timeout` inside `test_connection`.
  - `backend/services/llm_generation_service.py` — Default `LLM_REQUEST_TIMEOUT=10.0`, `LLM_STREAM_TOTAL_TIMEOUT_SECONDS=35.0`, and break outer per-provider key loop on `Timeout` in `generate` & `generate_stream`.
  - `backend/services/chat_stream.py` — Persist assistant error message via `on_complete` on `is_sql_error` and attach `message_id` + `engine_trace` to `err_payload`.
  - `backend/routers/chat.py` — Include `engine_trace` in `on_stream_complete` `complete_payload`, switch route entry to `require_rag_reader` with pre-creation `403` guard on `database` preference/`database_id`, and recover `prior_database_id` from hybrid `sql_agent` metadata.
  - `backend/services/query_router.py` — Gate `_get_router_accessible_databases` on `can_execute_queries`, normalize `_` vs whitespace in catalog table/column matching, and recognize `break ... down by` / `grouped by` cues.
  - `backend/services/hybrid_agent_service.py` — Gate `_resolve_authorized_databases` on `can_execute_queries`.
  - `Dockerfile`, `docker-compose.prod.yml`, `.env.example` — Add `node:20-slim` `widget-builder` stage outputting `/app/backend/static/widget.js`, add `--proxy-headers --forwarded-allow-ips=*`, and set `LLM_REQUEST_TIMEOUT` default to `10`.
  - `backend/routers/widget.py` — Add `_resolve_public_api_origin(request)` honoring `PUBLIC_API_URL` / `X-Forwarded-Proto` / `X-Forwarded-Host`.
  - `backend/auth.py` & `backend/dependencies.py` — Add `CAP_RAG_READ`, `can_read_rag`, `get_visible_databases`, and `require_rag_reader`.
  - `backend/routers/documents.py` — Use `Depends(require_rag_reader)` on `POST /api/documents/search`.
  - `backend/routers/chatbot_config.py` — Use `Depends(require_key_manager)` on `PUT /api/chatbot-config`.
  - `backend/routers/databases.py` & `backend/routers/analytics.py` — Share `auth.get_visible_databases` and scope non-admin `QueryLog` metrics/recent queries in `get_analytics_overview` to `user_id == current_user.id`.
  - `src/app/utils/permissions.ts` — Add `getStoredUser`, `canManageSources`, `canManageKeys`, `canExecuteQueries`.
  - `src/app/pages/dashboard/DatabasesPage.tsx`, `KnowledgeBasePage.tsx`, `ChatPage.tsx`, `ChatbotWidgetPage.tsx` — Gate mutation controls by role, keep streamed error bubbles visible, surface `403` search details, and fix dark-mode contrast/overflow issues.

---

### Task 1: Neon PostgreSQL ERD SSL & Transaction-Scoped `statement_timeout`

**Files:**
- Modify: `backend/services/erd_service.py:106-150`
- Modify: `backend/services/sql_engine.py:673-700`
- Modify: `backend/services/sql_agent.py:536-566`
- Modify: `backend/services/connection_factory.py:316-398`
- Create: `tests/test_prod_qa_v111_fixes.py`

**Interfaces:**
- Produces:
  - `erd_service.build_erd_connection_url(db_conn: models.DatabaseConnection) -> str` (decrypts `db_conn.connection_string` when present, validates host via `validate_db_host_security`, preserves query params, and ensures `sslmode=require` on Neon/Supabase/RDS PostgreSQL hosts).
  - PostgreSQL `connect_args` across `sql_engine.py`, `sql_agent.py`, and `connection_factory.py` containing `{"connect_timeout": ...}` with **no** `"options"` startup parameter, enforcing `SET LOCAL statement_timeout = <ms>` inside the transaction instead.

- [ ] **Step 1: Write failing tests in `tests/test_prod_qa_v111_fixes.py` for encrypted Neon ERD URLs, SSRF preservation, and zero startup `options`**

```python
from services.crypto import encrypt_password
from services.erd_service import build_erd_connection_url
from services.connection_factory import DatabaseConnectionFactory
import services.sql_engine as sql_engine_mod
import services.sql_agent as sql_agent_mod


def test_build_erd_connection_url_decrypts_connection_string_and_preserves_sslmode(monkeypatch):
    monkeypatch.setattr("services.erd_service.validate_db_host_security", lambda host, allow_private=False: None)
    enc = encrypt_password("postgresql://neondb_owner:sec!ret@ep-cool-sky-123.us-east-2.aws.neon.tech/cloudpulse_billing?sslmode=require")
    conn = models.DatabaseConnection(
        db_type="postgresql",
        host="ep-cool-sky-123.us-east-2.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        connection_string=enc,
    )
    built = build_erd_connection_url(conn)
    assert "sslmode=require" in built
    assert "ep-cool-sky-123.us-east-2.aws.neon.tech" in built
    assert "sec%21ret" in built or "sec!ret" in built


def test_build_erd_connection_url_blocks_loopback_inside_connection_string():
    enc = encrypt_password("postgresql://u:p@127.0.0.1:5432/secret_db?sslmode=require")
    conn = models.DatabaseConnection(db_type="postgresql", host="8.8.8.8", connection_string=enc)
    with pytest.raises(ValueError, match="loopback|private|not permitted"):
        build_erd_connection_url(conn)


def test_postgres_engines_never_pass_startup_statement_timeout_options(monkeypatch):
    captured_kwargs = []
    real_create_engine = sql_engine_mod.create_engine

    def _spy_create_engine(url, **kwargs):
        captured_kwargs.append(kwargs)
        return real_create_engine("sqlite:///:memory:")

    monkeypatch.setattr("services.connection_factory.create_engine", _spy_create_engine)
    DatabaseConnectionFactory.create_engine_instance(
        db_type="postgresql",
        host="ep-cool-sky-123.aws.neon.tech",
        port=5432,
        database="cloudpulse_billing",
        username="u",
        password="p",
        statement_timeout_ms=5000,
    )
    assert captured_kwargs
    assert "options" not in captured_kwargs[0].get("connect_args", {})
```

Also add a test spying on `sql_agent_mod.SQLAgent.execute_dry_run_rollback` and `sql_engine_mod.execute_safe_sql` with a mock `postgresql` `DatabaseConnection` (`host="ep-cool.aws.neon.tech"`), asserting `connect_args` has no `"options"` key and `SET LOCAL statement_timeout` is executed on the connection handle.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py -v`
Expected: FAIL (`sslmode=require` missing from `build_erd_connection_url`, `"options"` present in `connect_args`).

- [ ] **Step 3: Update `erd_service.py`, `sql_engine.py`, `sql_agent.py`, and `connection_factory.py`**

- In `backend/services/erd_service.py` (`build_erd_connection_url`):
  - If `db_conn.connection_string` is set, decrypt via `decrypt_password(db_conn.connection_string) or db_conn.connection_string`, parse via `sqlalchemy.engine.url.make_url`, validate `parsed_url.host` (and `db_conn.host` if present) with `validate_db_host_security(..., allow_private=allow_private)` for non-SQLite dialects, normalize `postgres://` -> `postgresql+psycopg2://`, strip MySQL `ssl-mode` query params if `mysql`/`mariadb`, and for `postgresql` on non-local hosts add `sslmode=require` if `sslmode` is absent.
  - When `db_conn.connection_string` is empty and discrete fields are used for `postgresql`, append `?sslmode=require` if `any(h in host_str.lower() for h in (".neon.tech", ".supabase.co", ".rds.amazonaws.com"))`.
- In `backend/services/sql_engine.py`: set `connect_args = {"connect_timeout": 10}` for all `"postgres" in db_type` (no `"options"`), and in `_apply_dialect_guardrails` execute `SET LOCAL statement_timeout = 10000;` before `SET TRANSACTION READ ONLY;`.
- In `backend/services/sql_agent.py` (`execute_dry_run_rollback`): set `connect_args = {"connect_timeout": 6}` for `postgresql`, and inside the nested transaction execute `conn.execute(text("SET LOCAL statement_timeout = 6000"))` (catching `Exception` with debug log so mock connections without dialect state still work).
- In `backend/services/connection_factory.py` (`create_engine_instance` & `test_connection`): remove `connect_args["options"]` in `create_engine_instance`, and in `test_connection` run `conn.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}"))` inside `with engine.begin() as conn:` for `postgresql` before `SELECT 1`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py tests/test_nr1_query_safety.py tests/test_phase2_security_qa_followups.py tests/test_databases_connection_and_preview.py -v`
Expected: PASS.

- [ ] **Step 5: Commit Task 1**

Run `trail.cmd check`, then commit:
```powershell
git add backend/services/erd_service.py backend/services/sql_engine.py backend/services/sql_agent.py backend/services/connection_factory.py tests/test_prod_qa_v111_fixes.py
git commit -m "fix(postgres): preserve Neon SSL in ERD and use SET LOCAL statement_timeout"
```

---

### Task 2: LLM Streaming Failover Budget, Streamed Error/Trace Persistence & Breakdown Follow-Up Routing

**Files:**
- Modify: `backend/services/llm_generation_service.py:259-270,545-575,645-765,835-875`
- Modify: `backend/services/chat_stream.py:79-96`
- Modify: `backend/routers/chat.py:1310-1350,2595-2636`
- Modify: `backend/services/query_router.py:420-615`
- Modify: `docker-compose.prod.yml:34-38,91-96`
- Modify: `.env.example:57-63`
- Test: `tests/test_prod_qa_v111_fixes.py`

**Interfaces:**
- Produces:
  - `LLMGateway(request_timeout=None)` defaulting to `LLM_REQUEST_TIMEOUT=10.0`s and `LLM_STREAM_TOTAL_TIMEOUT_SECONDS=35.0`s, breaking out of the outer per-provider key loop on `Timeout` in both `generate` and `generate_stream`.
  - `stream_chat_response` on `is_sql_error` invoking `on_complete(f"*(Error: {user_safe_err})*")` and emitting `message_id` + `engine_trace` in the final SSE error payload; `chat.py` `on_stream_complete` returning `"engine_trace": msg_metadata.get("engine_trace")` in `complete_payload`.
  - `classify_query_route` matching underscore catalog tables/columns against space-separated user phrases (`account_managers` ↔ `"account manager"`) and routing `"Break that down by account manager"` to `sql`.

- [ ] **Step 1: Add failing tests in `tests/test_prod_qa_v111_fixes.py` for multi-key Gemini timeout failover, `is_sql_error` persistence + `engine_trace`, and breakdown follow-up routing**

```python
def test_generate_stream_breaks_outer_provider_key_loop_on_first_timeout(monkeypatch):
    _key_cooldowns.clear()
    monkeypatch.setenv("LLM_PROVIDER_ORDER", "gemini,groq")
    monkeypatch.setenv("GEMINI_API_KEYS", "gem_k1,gem_k2,gem_k3")
    monkeypatch.setenv("GROQ_API_KEY", "groq_k1")
    monkeypatch.setenv("LLM_STREAM_TOTAL_TIMEOUT_SECONDS", "35")

    gemini_attempts = []

    class _FakeStreamCtx:
        def __init__(self, url):
            self.url = url
            self.status_code = 200

        async def __aenter__(self):
            if "generativelanguage.googleapis.com" in self.url:
                gemini_attempts.append(self.url)
                raise httpx.ReadTimeout("Gemini hung")
            return self

        async def __aexit__(self, *args):
            return False

        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"Groq failover ok"}}]}'
            yield "data: [DONE]"

    # Patch httpx.AsyncClient.stream to return _FakeStreamCtx(url), run gateway.generate_stream(...)
    # Assert len(gemini_attempts) == 1 and "".join(chunks) == "Groq failover ok"
```

Also add:
- `test_stream_sql_error_persists_assistant_message_and_emits_engine_trace`: call `stream_chat_response` with `sql_data={"status": "failed"}` and an `on_complete` callback returning `{"message_id": 99, "engine_trace": {"route_type": "sql"}}`; assert `on_complete` was called once, and the yielded SSE JSON includes `"error"`, `"message_id": 99`, and `"engine_trace": {"route_type": "sql"}`.
- `test_breakdown_followup_matches_underscore_catalog_table_without_llm`: seed a tenant with 1 `Document` (`status="Completed"`) and `cloudpulse_billing` `DatabaseConnection` + `TableMetadata(table_name="account_managers")`, call `classify_query_route("Break that down by account manager", ..., allow_llm_fallback=False)`, and assert `decision.route == "sql"` and `decision.database_id == cloudpulse_billing.id`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py -k "outer_provider_key_loop or stream_sql_error or breakdown_followup" -v`
Expected: FAIL (`len(gemini_attempts) > 1`, `on_complete` not called on `is_sql_error`, follow-up routes to `rag`).

- [ ] **Step 3: Implement Workstream 2 changes**

- `backend/services/llm_generation_service.py`:
  - Default `LLM_REQUEST_TIMEOUT` to `"10.0"` in `LLMGateway.__init__`, and default `LLM_STREAM_TOTAL_TIMEOUT_SECONDS` to `35.0` in `generate_stream`.
  - In `generate` (lines ~545–575) and `generate_stream` (Gemini loop lines ~665–765 and OpenAI-compatible loop lines ~775–875), track `provider_timed_out = False`; when `failure.category == "Timeout"`, record the 60s key cooldown, set `provider_timed_out = True`, `break` out of the inner model loop, and `if provider_timed_out: break` out of the outer `for key in ...:` loop so the next provider in `provider_order` starts immediately.
  - Update `docker-compose.prod.yml` (`${LLM_REQUEST_TIMEOUT:-10}`) and `.env.example` (`LLM_REQUEST_TIMEOUT=10`, `LLM_STREAM_TOTAL_TIMEOUT_SECONDS=35`).
- `backend/services/chat_stream.py` (`is_sql_error` block, lines ~79–95):
  - When `is_sql_error` is `True`, invoke `on_complete(f"*(Error: {user_safe_err})*")` (supporting async/sync just like lines 120–135), extract `returned_msg_id` and `_EXTRA_CONTEXT_KEYS` (including `"engine_trace"`), set `completed_normally = True`, and include them in `err_payload`.
- `backend/routers/chat.py`:
  - In `on_stream_complete` (`complete_payload`, line ~2602), add `"engine_trace": msg_metadata.get("engine_trace")`.
  - Also in `chat.py` where `prior_database_id` is recovered from `past_messages` (lines ~1315–1345), if `sql_data.database_id` is absent on a prior `hybrid` message, check `pm.metadata_json.get("sql_agent", {}).get("database_id")` or `step_trace` `args.database_id`.
- `backend/services/query_router.py`:
  - Add breakdown phrases (`r"break\s+(?:that|it|this|them)\s+down(?:\s+by)?|breakdown\s+by|group(?:ed)?\s+by|split\s+(?:that|it|this|them)\s+by"`) to `ANAPHORA_PATTERNS`, `has_raw_count_or_agg`, and `has_agg_cue`.
  - In `classify_query_route` (lines ~570–580) and `auto_select_database`, match catalog `table` and `col` names with underscores normalized to `[_\s]+` (including singularized `table[:-1]` when `table.endswith("s")`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py tests/test_prod_qa_fixes.py tests/test_demo_qa_remediation.py tests/test_ce3_hybrid_react.py -v`
Expected: PASS.

- [ ] **Step 5: Commit Task 2**

Run `trail.cmd check`, then commit:
```powershell
git add backend/services/llm_generation_service.py backend/services/chat_stream.py backend/routers/chat.py backend/services/query_router.py docker-compose.prod.yml .env.example tests/test_prod_qa_v111_fixes.py
git commit -m "fix(chat): fast multi-provider stream failover, error trace persistence & breakdown routing"
```

---

### Task 3: Multi-Stage Docker Widget Bundle & Proxy-Aware HTTPS `/embed`

**Files:**
- Modify: `Dockerfile:1-40`
- Modify: `docker-compose.prod.yml:74-78`
- Modify: `backend/routers/widget.py:1182-1249`
- Modify: `tests/test_cloud_deployment_configs.py`
- Test: `tests/test_prod_qa_v111_fixes.py`

**Interfaces:**
- Produces:
  - `_resolve_public_api_origin(request: Request) -> str` in `backend/routers/widget.py`.
  - `/app/backend/static/widget.js` built in `Dockerfile` stage `widget-builder` (`node:20-slim`) and copied into `runtime` (`python:3.11-slim`).

- [ ] **Step 1: Add failing tests in `tests/test_prod_qa_v111_fixes.py` and `tests/test_cloud_deployment_configs.py`**

```python
def test_widget_embed_page_uses_https_from_forwarded_proto_chain(in_memory_db):
    from fastapi import Request
    from routers.widget import get_widget_embed_page

    tenant = models.Tenant(name="EmbedCo")
    in_memory_db.add(tenant)
    in_memory_db.flush()
    wk = models.WidgetKey(
        tenant_id=tenant.id,
        name="Embed Key",
        public_key="pk_live_embed_test_12345",
        key_prefix="pk_live_embe",
        allowed_origins=["https://dataspeak-ai.vercel.app"],
        enabled=True,
    )
    in_memory_db.add(wk)
    in_memory_db.commit()

    scope = {
        "type": "http",
        "scheme": "http",
        "server": ("13.237.205.10.sslip.io", 8000),
        "path": "/embed/pk_live_embed_test_12345",
        "headers": [
            (b"host", b"13.237.205.10.sslip.io"),
            (b"x-forwarded-proto", b"https, http"),
            (b"x-forwarded-host", b"13.237.205.10.sslip.io"),
        ],
    }
    req = Request(scope)
    resp = get_widget_embed_page("pk_live_embed_test_12345", req, in_memory_db)
    body = resp.body.decode("utf-8")
    assert 'src="https://13.237.205.10.sslip.io/widget.js"' in body
    assert 'data-api="https://13.237.205.10.sslip.io"' in body
    assert "http://13.237.205.10.sslip.io/widget.js" not in body
```

In `tests/test_cloud_deployment_configs.py`, add `test_dockerfile_builds_and_copies_widget_bundle` asserting `Dockerfile` contains `AS widget-builder`, runs `vite.widget.config.ts`, copies `/app/backend/static/widget.js`, and keeps `FROM python:3.11-slim AS runtime`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py tests/test_cloud_deployment_configs.py -k "embed_page_uses_https or widget_bundle" -v`
Expected: FAIL (`http://13.237.205.10.sslip.io/widget.js` emitted; `Dockerfile` lacks `widget-builder`).

- [ ] **Step 3: Implement `Dockerfile`, `docker-compose.prod.yml`, and `backend/routers/widget.py` updates**

- In `Dockerfile`:
  - Prepend stage `FROM node:20-slim AS widget-builder` (`WORKDIR /frontend`, copy `package.json`, `package-lock.json`, `vite.widget.config.ts`, `tsconfig*.json` if present, and `src/`, run `npm ci --ignore-scripts && npx vite build --config vite.widget.config.ts`).
  - In `runtime` stage (`FROM python:3.11-slim AS runtime`), add `COPY --from=widget-builder --chown=appuser:appuser /frontend/dist/widget.js /app/backend/static/widget.js`, and append `"--proxy-headers", "--forwarded-allow-ips=*"` to `CMD`.
  - In `docker-compose.prod.yml`, add `--proxy-headers --forwarded-allow-ips=*` to the `api` uvicorn command if overridden there.
- In `backend/routers/widget.py`:
  - Implement `_resolve_public_api_origin(request: Request) -> str`:
    1. If `os.getenv("PUBLIC_API_URL", "").strip()` is set, strip trailing `/` and return it.
    2. Extract first token of `request.headers.get("x-forwarded-proto", "")` (`scheme = proto_hdr.split(",")[0].strip().lower()`) validated against `{"http", "https"}` (falling back to `request.url.scheme`).
    3. Extract first token of `request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc` (`host = raw_host.split(",")[0].strip()`).
    4. If `os.getenv("ENVIRONMENT", "").lower() == "production"` and not `host.startswith(("localhost", "127.0.0.1", "[::1]"))`: force `scheme = "https"`.
    5. Return `f"{scheme}://{host}"`.
  - Use `api_origin = _resolve_public_api_origin(request)` in `get_widget_embed_page`.

- [ ] **Step 4: Build widget locally & run tests to verify they pass**

Run: `npm run build:widget; if ($?) { python -m pytest tests/test_prod_qa_v111_fixes.py tests/test_cloud_deployment_configs.py tests/test_phase2_stage_b_chat_widget.py -v }`
Expected: `dist/widget.js` built cleanly and all pytest suites PASS.

- [ ] **Step 5: Commit Task 3**

Run `trail.cmd check`, then commit:
```powershell
git add Dockerfile docker-compose.prod.yml backend/routers/widget.py tests/test_prod_qa_v111_fixes.py tests/test_cloud_deployment_configs.py
git commit -m "fix(widget): build widget.js in Dockerfile and enforce HTTPS origin on /embed"
```

---

### Task 4: `Viewer` Read-Only RAG Capability, `PUT /api/chatbot-config` Guard & Scoped `/api/overview`

**Files:**
- Modify: `backend/auth.py:55-90,130-145,193-225`
- Modify: `backend/dependencies.py:86-110`
- Modify: `backend/routers/documents.py:796-805`
- Modify: `backend/routers/chat.py:1120-1145,1555-1570`
- Modify: `backend/routers/chatbot_config.py:1-51`
- Modify: `backend/routers/databases.py:51-72`
- Modify: `backend/routers/analytics.py:1562-1653`
- Modify: `backend/services/query_router.py:269-278`
- Modify: `backend/services/hybrid_agent_service.py:157-165`
- Test: `tests/test_prod_qa_v111_fixes.py`

**Interfaces:**
- Produces:
  - `auth.CAP_RAG_READ = "rag:read"`
  - `auth.can_read_rag(user) -> bool` (`True` for all active roles including `Viewer`; `False` for inactive/`None`)
  - `auth.get_visible_databases(db: Session, current_user: Any) -> List[models.DatabaseConnection]` (`can_manage_sources` -> all tenant DBs; else -> `UserDatabaseAccess` rows for `current_user.id`)
  - `dependencies.require_rag_reader(current_user: models.User = Depends(get_current_user)) -> models.User`

- [ ] **Step 1: Add failing RBAC & Overview tests in `tests/test_prod_qa_v111_fixes.py`**

Write tests verifying:
1. `can_read_rag(viewer)` is `True` while `can_execute_queries(viewer)` remains `False`.
2. A `Viewer` **with** a `UserDatabaseAccess` row (`compliance_viewer`) calling `chat_endpoint` with `source_preference="auto"` and query `"How many invoices were paid?"` gets HTTP `200` routed to `rag` (0 SQL queries executed), whereas calling `chat_endpoint` with `source_preference="database"` (or `database_id=db_conn.id`) raises `HTTPException(403, "Insufficient permissions to execute queries")` and creates **zero** `Conversation` rows in DB.
3. `search_documents` allows `Viewer` (`HTTP 200` / results).
4. `update_chatbot_config` (`PUT /api/chatbot-config`) rejects `Viewer` and `Member` with `HTTPException(403)`.
5. `get_analytics_overview`:
   - For `exec@cloudpulse.io` (`Viewer`, 0 grants): `connected_databases == 0`, and `recent_queries` excludes `admin@cloudpulse.io`'s `QueryLog` rows.
   - For `billing@cloudpulse.io` (`Member`, 1 grant): `connected_databases == 1`, and `recent_queries` shows only `billing@`'s own `QueryLog` rows.
   - For `admin@cloudpulse.io` (`Admin`): `connected_databases == 2` and sees all tenant `QueryLog` rows.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py -k "viewer or chatbot_config or overview" -v`
Expected: FAIL (`can_read_rag` missing, `403` on Viewer RAG, `PUT /api/chatbot-config` allows Viewer, `/api/overview` leaks tenant-wide DB count & recent queries).

- [ ] **Step 3: Implement Workstream 4 changes**

- `backend/auth.py`:
  - Add `CAP_RAG_READ = "rag:read"` to all 6 roles in `ROLE_CAPABILITIES` (`Admin`, `Developer`, `Business Owner`, `Analyst`, `Member`, `Viewer`). Keep `CAP_QUERY_EXECUTE` off `Viewer`.
  - Add `can_read_rag(user) -> bool` checking `has_capability(user, CAP_RAG_READ)`.
  - Add `get_visible_databases(db: Session, current_user: Any) -> List[models.DatabaseConnection]` matching `databases.py:59-70` (`can_manage_sources` -> all tenant DBs; else -> `UserDatabaseAccess` join for `current_user.id`).
- `backend/dependencies.py`: add `require_rag_reader`.
- `backend/routers/documents.py`: change `search_documents` dependency from `require_query_executor` to `require_rag_reader`.
- `backend/routers/chatbot_config.py`: change `update_chatbot_config` dependency from `get_current_user` to `require_key_manager` (imported from `dependencies`).
- `backend/services/query_router.py` (`_get_router_accessible_databases`) & `backend/services/hybrid_agent_service.py` (`_resolve_authorized_databases`): return `[]` immediately when `current_user is not None and not auth.can_execute_queries(current_user)`.
- `backend/routers/chat.py` (`chat_endpoint`):
  - Change dependency from `Depends(require_query_executor)` to `Depends(require_rag_reader)`.
  - Immediately after validating `user_query` (before `Conversation` or `Message` creation at line ~1142), check:
    ```python
    if (req.source_preference == "database" or req.database_id is not None) and not auth.can_execute_queries(current_user):
        raise HTTPException(status_code=403, detail="Insufficient permissions to execute queries")
    ```
  - Also at the start of Branch B (`elif route_type == "sql":`), keep a defense-in-depth `if not auth.can_execute_queries(current_user): raise HTTPException(status_code=403, detail="Insufficient permissions to execute queries")`.
- `backend/routers/databases.py` (`get_databases`) & `backend/routers/analytics.py` (`get_analytics_overview`):
  - Use `visible_dbs = auth.get_visible_databases(db, current_user)` in both `get_databases` and `get_analytics_overview` (`connected_databases = len(visible_dbs)` and `database_activity` iterated over `visible_dbs`).
  - In `get_analytics_overview`, build `log_base = db.query(models.QueryLog).filter(models.QueryLog.tenant_id == tenant_id)` and if `not auth.can_manage_tenant(current_user)`: `log_base = log_base.filter(models.QueryLog.user_id == current_user.id)` — use `log_base` for `total_queries`, `api_calls_today`, 7-day `query_data`, and `recent_logs`.

- [ ] **Step 4: Run tests (including CE-5 RBAC & E2E gates) to verify they pass**

Run: `python -m pytest tests/test_prod_qa_v111_fixes.py tests/test_ce5_multitenant_e2e.py tests/test_ce4_guardrails.py -v`
Expected: PASS (all 15 personas in `test_ce5_multitenant_e2e.py` + new Viewer RAG/Overview tests pass).

- [ ] **Step 5: Commit Task 4**

Run `trail.cmd check`, then commit:
```powershell
git add backend/auth.py backend/dependencies.py backend/routers/documents.py backend/routers/chat.py backend/routers/chatbot_config.py backend/routers/databases.py backend/routers/analytics.py backend/services/query_router.py backend/services/hybrid_agent_service.py tests/test_prod_qa_v111_fixes.py
git commit -m "fix(rbac): enable read-only RAG for Viewer, guard chatbot-config PUT & scope overview"
```

---

### Task 5: Frontend Role-Gated Controls, Stream Error Persistence & Dark-Mode UI Fixes

**Files:**
- Modify: `src/app/utils/permissions.ts`
- Create: `src/app/utils/permissions.test.ts`
- Modify: `src/app/pages/dashboard/DatabasesPage.tsx`
- Modify: `src/app/pages/dashboard/KnowledgeBasePage.tsx`
- Modify: `src/app/pages/dashboard/ChatPage.tsx`
- Modify: `src/app/pages/dashboard/ChatbotWidgetPage.tsx`

**Interfaces:**
- Produces in `src/app/utils/permissions.ts`:
  - `getStoredUser(): PermissionUser | null`
  - `canManageSources(user: PermissionUser | null | undefined): boolean` (`true` for `admin`, `owner`, `superadmin`, `developer`, or `is_platform_admin`)
  - `canManageKeys(user: PermissionUser | null | undefined): boolean` (`true` for `admin`, `owner`, `superadmin`, `developer`, or `is_platform_admin`)
  - `canExecuteQueries(user: PermissionUser | null | undefined): boolean` (`true` for `admin`, `owner`, `superadmin`, `developer`, `business owner`, `business_owner`, `analyst`, `business_analyst`, `business analyst`, `member`, or `is_platform_admin`; `false` for `viewer` or `null`)

- [ ] **Step 1: Write failing unit tests in `src/app/utils/permissions.test.ts`**

```typescript
import { describe, expect, it } from "vitest";
import { canExecuteQueries, canManageKeys, canManageSources } from "./permissions";

describe("RBAC role helpers", () => {
  it("grants Admin and Developer source, key, and query capabilities", () => {
    for (const role of ["Admin", "Developer"]) {
      expect(canManageSources({ role })).toBe(true);
      expect(canManageKeys({ role })).toBe(true);
      expect(canExecuteQueries({ role })).toBe(true);
    }
  });

  it("grants Member and Analyst query execution only", () => {
    for (const role of ["Member", "Analyst", "Business Owner"]) {
      expect(canManageSources({ role })).toBe(false);
      expect(canManageKeys({ role })).toBe(false);
      expect(canExecuteQueries({ role })).toBe(true);
    }
  });

  it("denies Viewer source management, key management, and direct DB query execution", () => {
    const viewer = { role: "Viewer" };
    expect(canManageSources(viewer)).toBe(false);
    expect(canManageKeys(viewer)).toBe(false);
    expect(canExecuteQueries(viewer)).toBe(false);
  });
});
```

- [ ] **Step 2: Run Vitest to verify `permissions.test.ts` fails**

Run: `npx vitest run src/app/utils/permissions.test.ts`
Expected: FAIL (`canManageSources` / `canManageKeys` / `canExecuteQueries` not exported).

- [ ] **Step 3: Implement `permissions.ts`, RBAC gating, SSE error preservation, and dark-mode fixes**

1. **`src/app/utils/permissions.ts`:** Implement and export `getStoredUser`, `canManageSources`, `canManageKeys`, and `canExecuteQueries`.
2. **`src/app/pages/dashboard/DatabasesPage.tsx`:**
   - Gate `"Add Database"` header button, empty-state `"Add Database"` button, and Delete database action behind `canManageSources(currentUser)`. When `!canManageSources(currentUser)` and `databases.length === 0`, show `"No databases are assigned to your account."`
   - Fix dark-mode contrast: replace hardcoded `bg-white` / `text-gray-900` on the `TABLES / ROWS` stats badge (`bg-muted/60 text-foreground shrink-0`, `truncate` on DB title so `"ROWS"` never clips or overlaps `cloudpulse_telemetry`), and replace `bg-white` in the Data Explorer modal header/sidebar/footer with `bg-card` / `bg-muted/40` and `text-foreground` / `text-muted-foreground`.
3. **`src/app/pages/dashboard/KnowledgeBasePage.tsx`:**
   - Gate `"Upload Documents"` button and per-row Delete / Reindex / Retry mutation controls behind `canManageSources(currentUser)`.
   - In `handleTestQuery`, if `!res.ok`, parse `(await res.json()).detail` and show `toast.error(detail)` instead of silently showing `"No matching results found"`.
   - Fix `Test AI Query` modal dark-mode & layout: give `DialogContent` explicit `bg-background text-foreground border-border max-h-[85vh] overflow-y-auto`, replace `bg-white` on `Search Filters` and result chunk cards with `bg-card` / `bg-muted/40`, and fix `Image` checkbox overlapping the `Min` Page Range input using clean flex/grid spacing.
4. **`src/app/pages/dashboard/ChatPage.tsx`:**
   - If `!canExecuteQueries(currentUser)` (`Viewer`), disable the `"Database (SQL)"` pill (with `title="Your Viewer role has read-only Knowledge Base access"`) and coerce `"database"` preference to `"documents"`.
   - In `handleSendMessage`: track `let streamHadError = false;` when `parsed.error` arrives, ensure `parsed.done` keeps `m.content || *(Error: ${parsed.error})*`, and if `initialConvId === null` when `setActiveConvId(parsed.conversation_id)` fires after completion, prevent the `activeConvId` `useEffect` from wiping in-memory messages if the server list has fewer messages than local state (or skip the redundant immediate re-fetch via a `justCreatedConvIdRef` since local state already has the user + assistant messages with `message_id` and `metadata_json`!).
   - Fix dark-mode contrast: replace `bg-white` / `bg-gray-50` / `text-gray-900` on the Source Engine pill bar (and remove horizontal scrollbar via `flex-wrap`), loading indicator bubble, active conversation sidebar item, and suggested follow-up chips with `bg-card`, `bg-muted`, `text-foreground`, and `text-muted-foreground`.
5. **`src/app/pages/dashboard/ChatbotWidgetPage.tsx`:**
   - When `!canManageKeys(currentUser)`, display a read-only banner (`"Read-only view: Tenant Admin or Developer privileges are required to modify widget keys and configuration."`), skip/gracefully handle `403` on `/api/keys/widget` without showing fake editable key actions, and hide/disable `"Generate Publishable Key"`, `"Add Current Origin"`, rotate/revoke/delete, and Save buttons.
   - Fix dark-mode contrast: replace `text-gray-900` on `"Standalone Chatbot Widget"` heading with `text-foreground`, fix `"Add Current Origin"` button contrast (`variant="secondary"` / `bg-secondary text-secondary-foreground`), and replace `bg-white` on `Zero Secret Leakage` / `CSS Isolation` cards with `bg-card text-card-foreground`.

- [ ] **Step 4: Run frontend typecheck, tests, and production builds**

Run: `npm run typecheck; if ($?) { npm test }; if ($?) { npm run build }; if ($?) { npm run build:widget }`
Expected: Zero TypeScript errors, all Vitest suites (`permissions.test.ts`, `EvidenceInspector.test.tsx`, `FeedbackWorkspacePage.test.tsx`, etc.) PASS, and both `dist/` and `dist/widget.js` build cleanly.

- [ ] **Step 5: Save Trail learning (if applicable), run full verification & commit Task 5**

 Save a Trail learning via `trail.cmd note` documenting the Neon `SET LOCAL statement_timeout` + `LLM_STREAM_TOTAL_TIMEOUT_SECONDS` outer-loop timeout break decisions, run `trail.cmd check`, and commit:
```powershell
git add src/app/utils/permissions.ts src/app/utils/permissions.test.ts src/app/pages/dashboard/DatabasesPage.tsx src/app/pages/dashboard/KnowledgeBasePage.tsx src/app/pages/dashboard/ChatPage.tsx src/app/pages/dashboard/ChatbotWidgetPage.tsx .trail/learnings/
git commit -m "fix(ui): gate mutation controls by role, preserve stream error bubbles & fix dark-mode contrast"
```
