---
title: "Quota overrides apply only where set, and every dashboard chat (RAG included) is now query-logged and metered"
author: Waliurehman
date: 2026-12-10
branch: fix/qa-report-2026-12-10
cost: { minutes: 62, tokens: 436843 }
id: l-f7762471
scope: repo
status: active
replaces: l-3930d7b9
src: agent
touches:
  - CHANGELOG.md
  - backend/ingestion/semantic_chunker.py
  - backend/routers/analyses.py
  - backend/routers/analytics.py
  - backend/routers/chat.py
  - backend/routers/databases.py
  - backend/routers/documents.py
  - backend/routers/erd.py
  - backend/routers/evidence.py
  - backend/routers/insights.py
---

## Decided
- A superadmin quota override is enforced only for the fields that are set. The monthly query limit counts query-log rows in the current UTC month (the same count the console shows) and returns 429 QUERY_QUOTA_EXCEEDED with Retry-After until next month. The max-databases value returns 403 DATABASE_LIMIT_EXCEEDED when adding a connection. Voice minutes are stored but not enforced because no voice feature exists.
- Why not the billable-unit reservation path: overrides are in queries/databases/minutes while the ledger meters tokens and billable units, so overrides got their own guard instead of being mapped onto ledger units.
- Plan-level max_databases from billing entitlements was deliberately left unenforced: Starter allows only 2, so enforcing it would change behaviour for every existing tenant and needs a product decision.
- Since 2026-12-10 every completed dashboard chat (SQL, RAG and hybrid) writes exactly one query-log row and one settled ledger entry (1 billable unit, tokens measured from the LLM usage rows). Overview, the 90-day timeline, Usage and Billing were disagreeing because RAG chats were never logged or metered.
- Run local end-to-end checks against a throwaway database: set DATABASE_URL to a SQLite file outside the repo and start the seed script and uvicorn from that folder (PYTHONPATH=backend, --app-dir backend). Storage paths (vector_store/, data/sqlite_dbs/) are relative to the working directory, so nothing is written into the repo or over the developer's own app.db indexes.
- Seed with --data-dir pointing at <that folder>/data/sqlite_dbs. SQLite connections are only allowed under data/sqlite_dbs relative to the working directory, so any other data dir makes every SQL feature fail with "Database connection unavailable or unsupported dialect".
- The dashboard widget preview iframe has no allow-same-origin (allow-scripts plus allow-same-origin cancels the sandbox, and Chrome warns about it). The frame therefore has an opaque origin and sends "Origin: null".
- The authenticated dashboard mints a 30-minute preview session for it, only for key managers of the owning tenant. The token carries preview: true and is bound to origin "null". Widget chat, widget config and voice accept it only from that origin.
- The public visitor handshake is unchanged: it still rejects a null origin, and visitor tokens never get the exemption.
- Run the offline core eval gate locally with DATABASE_URL set to a new throwaway SQLite file. It only calls create_all, which adds missing tables but never adds missing columns. Against an older local dev database it crashes while seeding ("table users has no column named platform_role") before evaluating any case. CI starts from an empty database, so CI is not affected.

## Watch out
- Dashboard RAG chats now count toward the monthly query limit and billable units. Before 2026-12-10 only SQL answers did.
- The SQL branch used to write its own query-log row; it was removed in favour of the single completion-point helper. Don't add a second log write in a branch.
- Any new endpoint that executes queries must call the query-quota guard, or overrides can be bypassed through it.
- The legacy tenant list handler keeps a tenant-scoped branch HTTP never reaches, because an NR-1 test calls the function directly; deleting it breaks that test.

In the code: backend/services/usage_ledger_service.py (enforce_query_override, enforce_database_override, record_chat_request), backend/dependencies.py (assert_query_quota_available, assert_database_capacity), backend/routers/chat.py (_record_chat_usage at the three completion points), backend/routers/{query,widget,databases}.py, backend/routers/analytics.py (get_admin_tenants, query timeline), tests/test_fe1_superadmin_console.py (-k quota), tests/test_qa_2026_12_10_grounding_and_usage.py.
- Four backend tests fail on a Windows checkout even on untouched main: Caddyfile CRLF line endings, the secret-key fail-close test (backend/.env supplies SECRET_KEY), the prod-cloud seed Shopify schema assertion, and the hybrid ReAct stream deadline. Compare against a clean worktree of main before blaming a change.
- The Playwright MCP browser profile can stay locked by a Chrome left over from an earlier session; a headless playwright-core script with its own temporary profile (channel "chrome") works without touching it.

In the code: backend/services/connection_factory.py (DEFAULT_SQLITE_ROOT = Path("data/sqlite_dbs").resolve()), backend/scripts/seed_enterprise_tenants.py (--mode local --profile rich --data-dir), backend/database.py (DATABASE_URL; load_dotenv does not override an exported value).
- Every route that re-checks a session token's origin against the key allowlist must use the claim-aware helper. Calling the plain allowlist check breaks the preview with a 403.
- Inside the sandboxed frame, localStorage and sessionStorage throw SecurityError. The widget keeps the preview session in memory only, and every storage call must stay in try/catch.
- A preview session cannot renew itself. After 30 minutes the widget asks the user to click Reload, which mints a new one.

In the code:
- backend/services/widget_session_service.py: is_session_origin_allowed, PREVIEW_ORIGIN, PREVIEW_SESSION_MINUTES, create_widget_session_token(preview=True)
- backend/routers/api_keys.py: POST /api/keys/widget/{id}/preview-session
- backend/routers/widget.py (get_widget_config, process_widget_chat) and backend/routers/voice.py (_validate_widget_request, websocket) use the helper
- src/widget/api.ts (parsePreviewSession, setPreviewSession), src/widget/index.ts (data-preview-session), src/app/pages/dashboard/ChatbotWidgetPage.tsx
- tests/test_qa_2026_12_10_widget_preview.py
- That crash is printed in the middle of the output, and the expansion gate that runs next still ends with "gate_failures": [], so a chained run can look green. Check that the core gate printed "passed": true.

- backend/scripts/run_core_evals.py (run_ci_offline: Base.metadata.create_all, seed_enterprise_tenants); backend/database.py reads DATABASE_URL from backend/.env unless it is exported
- DATABASE_URL="sqlite:///<scratch>/core_evals.db" python backend/scripts/run_core_evals.py --tier ci-offline

## Tried and ruled out
- Seeding with --data-dir <folder>/data: ERD still works (it reads the catalog), but chat SQL, alerts and saved-analysis runs all fail, which looks like a regression and isn't one.
- Accepting "null" in the public handshake or in a key's allowlist: any page can produce a null origin (sandboxed iframes, data: URLs), so every allowlist would be bypassed.
- Loading the preview from the API's /embed/ page: that needs the API origin and the dashboard origin on the customer's allowlist, so the preview would break for most keys.
