## In one sentence

This update turns the admin page into a **real control room for the DataSpeak team**: it shows live usage, costs and AI provider health for every customer organization, and gives administrators **safe, recorded buttons** to suspend an organization, change its limits, cut off its keys, or rebuild its search index.

---

## Why this matters

**1. The admin page showed made-up numbers.**
The "resource telemetry" chart on the admin page was hard-coded sample data, labelled "Simulated". Each organization's usage meter was based on a fixed guess (50,000 or 500,000), not its real plan. Nobody could see what an organization actually cost us, or whether our AI providers were healthy.

**2. Administrators had no buttons to act.**
Phase FE-0 added an emergency "off switch" for organizations, but the only way to use it was to edit the database by hand. There was no safe way to raise a customer's limits, cut off leaked keys, or fix a broken search index. There was also no record of who did what, and why.

**3. The admin page was unreadable in dark mode.**
It used light-only colours, so text disappeared when someone switched the app to dark mode.

---

## What changes for people

### For the DataSpeak team (platform administrators)

**A live dashboard (Overview tab):**
- **AI response speed**: typical and slowest-5% response times.
- **Error rate**: the share of AI requests that failed.
- **This month's AI spend** in dollars, plus a **30-day chart** of tokens used and cost per day.
- **Which AI models and providers** are handling traffic.
- **Health of each AI provider key.** Only the last 4 characters are ever shown. You can see which keys are healthy and which are "cooling down" after hitting a provider's rate limit.

**An organizations list (Tenants tab):**
- Each organization shows its **real** status (Active or Suspended), this month's cost, and how much of its limit it has used. The meter turns red at 90%.
- Clicking an organization opens a side panel with its usage, its limits, and how many users, databases, documents and keys it has.

**Five action buttons.** Every one requires a **written reason** before it can be confirmed.

| Button | What it does |
|---|---|
| **Suspend** | Immediately blocks the whole organization: staff, API keys, website chatbot and scheduled jobs. |
| **Reactivate** | Switches it back on. |
| **Quota override** | Sets a custom monthly question limit and a maximum number of connected databases for that one organization. |
| **Revoke all keys** | Cuts off every API key and website-chatbot key the organization has (for example, after a leak). |
| **Rebuild index** | Re-processes all of the organization's documents so search answers are fresh again. |

**An audit trail (Audit Log tab):**
- Every action is recorded with **who did it, when, to which organization, and the reason they gave**.
- It can be filtered by action and by organization, and paged through.

**Built-in protections:**
- An administrator **cannot suspend the organization their own account belongs to**, so they can't lock themselves out by accident.
- Each action and its audit record are saved **together**. Either both are saved or neither is, so the trail can never miss an action.
- A deployment setting (`SUPERADMIN_WRITE_ACTIONS_ENABLED=false`) can turn all the action buttons off while keeping the dashboard viewable. The page then hides the buttons and explains why.

### For customers
- Nothing changes unless a DataSpeak administrator sets a **custom limit** for their organization.
- If they do, and the organization reaches its **monthly question limit**, chat, data questions and the website chatbot politely refuse new questions until the next month. The response says when they can try again.
- If they reach their **database limit**, adding another database connection is refused with a clear message.
- Organizations without a custom limit are **completely unaffected**.
- Everyone gets a small fix: pop-up windows across the whole app no longer trigger a background warning in the browser console.

---

## Safety and privacy

- **The admin dashboard never shows customer content.** It shows counts, limits and dollar amounts only. It never shows chat messages, database query results, document text, or secret keys. An automated test scans every admin response to prove this.
- **Only DataSpeak platform administrators can use any of this.** A customer's own "Admin" user gets "Forbidden" on every new admin page and action. An automated test checks every one of them.
- **No database changes.** This uses the tables added in FE-0, so there is nothing to migrate.
- **Existing behaviour is preserved.** Customers' plan limits work exactly as before. The new limits only apply where an administrator has deliberately set one.

---

## Testing

- **25 new backend tests** cover:
  - admin-only access on every new page and button;
  - reason required for every action, with exactly one audit record per action;
  - suspend, blocked, then reactivate, checked across logins, API keys and the website chatbot;
  - key revocation and index rebuild;
  - the "buttons off" switch;
  - audit-log paging and filters;
  - custom limits being enforced;
  - the privacy scan.

  All pass.
- **19 automated screen tests** click through the real admin page:
  - a non-administrator sees the "Forbidden" screen;
  - live numbers appear and there is no "Simulated" data;
  - the Suspend button stays disabled until a proper reason is typed, then sends exactly that reason;
  - the quota form rejects bad numbers;
  - the buttons hide when actions are switched off.

  All pass. All **97** screen tests in the app pass.
- **Full backend test suite: 1,168 passed, 9 skipped, 2 failed.** Neither failure is caused by this change. Both fail the same way on the current `main`: one is caused by a local configuration file on the developer's computer, and the other is an older chatbot test that is known to be intermittently flaky.
- **Visual check:** the admin page was opened in a real browser in both **light and dark mode**. That covered the overview, organizations list, side panel, action windows and audit log, and everything is readable. Screenshots are in `.agents/fe1-visual-check/`.
- The production build and the type check both pass.

---

## Also in this PR (planning only, no code)

The task list (`todo.md`) now contains the full plan for the **next phase, FE-2: the "Knowledge Gap" loop**. Nothing in FE-2 is built yet. This PR only writes down the plan so the next piece of work can start straight away.

**What FE-2 will do, in plain terms:**
1. **Notice unanswered questions.** When the assistant can't answer a question (in the dashboard or the website chatbot), or isn't confident its answer is backed by the company's documents, the question is saved to a "Knowledge Gaps" list.
2. **Remove personal details first.** Before anything is saved, email addresses, social security numbers, card numbers and phone numbers are blanked out. The same question asked many times is counted once, with a running total ("asked 12 times").
3. **Let the team answer once.** A new **Knowledge Gaps** tab in the Feedback Workspace lists these questions, most-asked first. A team member writes the answer, chooses **Public** (the website chatbot can use it) or **Internal only** (only staff can use it), and clicks **Add to Knowledge Base**.
4. **Use the answer immediately.** The answer is added to a managed FAQ document and indexed straight away. The very next time anyone asks that question, the assistant answers it correctly.

**The success test for FE-2:** no personal data is ever stored in the gaps list, and a resolved public answer is found on the very next question. Internal-only answers must never reach the public website chatbot.

While planning, we checked the plan against the current code and corrected several details. The plan named some functions and fields that don't exist, or exist under different names. Those corrections are recorded in the task list.

---

## What's needed to switch it on in production

1. **Nothing to migrate.** Deploy as usual.
2. The admin actions are **on by default**. To show the dashboard while disabling every button, set `SUPERADMIN_WRITE_ACTIONS_ENABLED=false`.
3. **Rebuild index** uses the existing background worker if one is configured (`CELERY_BROKER_URL`). Otherwise it runs inside the web server, as document re-indexing already does today.

## Note for reviewers: `trail check`

`trail check` flags 2 items. Both are false word matches; neither is a real conflict:
- `CHANGELOG.md:21` mentions "widget keys" (in the FE-2 plan). That matches a past learning about passing `WidgetKey.allowed_tables=[]` to the Mongo query generator. This PR does not touch the Mongo query path.
- `todo.md:136` mentions the existing Alembic head. That matches a past learning against shortening Alembic revision IDs. This PR adds no migration and renames none; the head stays at `024`.

## Known limitations (not changed here)

- Each plan has its own **maximum number of databases** (for example, Starter allows 2). That plan limit has **never been enforced** and still isn't, because turning it on would suddenly block existing customers who already have more. This needs a product decision. Only the custom limits set by administrators are enforced.
- **Voice-minute limits** can be recorded but aren't enforced, because there is no voice feature yet (planned for Phase FE-4).
- In the dashboard chat, only **data (SQL) questions** count towards the monthly question limit; document questions are not logged as queries today. Website chatbot questions and the data-question page always count.

---

<details>
<summary>Technical details for reviewers</summary>

- **New router** `backend/routers/admin.py` (`prefix="/api/admin"`, every route `Depends(get_current_admin_user)`), registered after `analytics.core_router`. Legacy `/api/admin/stats|tenants|system-health` are unchanged in `analytics.py`.
  - Reads: `GET /tenants/{id}` (`AdminTenantDetail`), `GET /llm-telemetry` (`LlmTelemetryResponse`: `llm_metrics.get_summary()` projection without `tenant_usage`, plus a zero-filled 30-day ledger series), `GET /audit-logs` (`limit` 1–200, `offset`, `action` Literal, `target_tenant_id`).
  - Writes: `POST /tenants/{id}/suspend|reactivate|revoke-keys|rebuild-index`, `PUT /tenants/{id}/quota-override`. Each takes `AdminActionRequest.reason` (non-blank, ≥3 chars; otherwise `422`) and stages one `PlatformAuditLog` via `platform_admin_service.record_audit()` in the same commit (rollback on failure). They are gated by `require_superadmin_writes` (`SUPERADMIN_WRITE_ACTIONS_ENABLED`, default true): `403 {"code":"SUPERADMIN_WRITES_DISABLED"}`. Self-suspend returns `409`. Rebuild skips `Processing` docs and dispatches after commit (Celery or `BackgroundTasks`, mirroring `documents.py`), then calls `llm_cache.bump_tenant_doc_epoch`.
- **`backend/services/platform_admin_service.py`**: grouped aggregates (replacing the per-tenant N+1 in `get_admin_tenants`), `effective_limits()` (plan limits plus `TenantQuotaOverride`), `usage_percent()`, `daily_usage_series()` (SQLAlchemy `func.date`, no raw SQL), `llm_gateway_snapshot()`.
- **`GET /api/admin/tenants`**: the static 500000/50000 quota is removed. Additive fields: `suspended_at`, `period_tokens`, `period_cost_usd`, `quota_source`. The unreachable tenant-scoped branch is kept on purpose, because `tests/test_nr1_platform_admin.py` calls the function directly.
- **Quota override enforcement** (`usage_ledger_service.enforce_query_override` / `enforce_database_override`, mapped in `dependencies.assert_query_quota_available` / `assert_database_capacity`). Guards are on `/api/chat`, `/api/query`, `process_widget_chat` (both widget routes, before the NR-3.1-B reservation) and `POST /api/databases`. Queries are `QueryLog` rows in the current UTC month.
- **Frontend**:
  - `AdminPanel.tsx` is rewritten with Tabs and semantic tokens only (no `bg-gray-*`/`bg-white`/`text-gray-*`/`border-gray-*`, no "Simulated").
  - `adminConsole.ts` holds the pure contracts; `buildAdminActionRequest()` returns `null` for invalid input, and dialog submit is gated on it.
  - Components live in `src/app/pages/admin/components/`.
  - Re-added shadcn `ui/sheet.tsx` on the existing `@radix-ui/react-dialog`.
  - `forwardRef` overlays in `dialog.tsx`, `alert-dialog.tsx` and `sheet.tsx`.
- **Dev dependencies**: `jsdom`, `@testing-library/react`, `@testing-library/dom`, `@testing-library/user-event`, and `@testing-library/jest-dom@^6` (v8 requires vitest 5; the repo is on vitest 3). The jsdom environment is per-file (`// @vitest-environment jsdom`), so the existing node-env suites are unchanged.
- **Tests**: `tests/test_fe1_superadmin_console.py` (25), `src/app/pages/admin/AdminPanel.test.tsx` (19).
- **`trail check`**: 1 reported conflict at `CHANGELOG.md:22`, a lexical false positive. The phrase "widget key" in the revoke-keys entry matched a learning about `WidgetKey.allowed_tables=[]` filtering in the Mongo query path, which this PR does not touch.
- **Learnings added**: `.trail/learnings/2026-12-08-operator-quota-overrides-are-enforced-only-waliurehman.md`, which replaces the earlier display-only note kept as the record.
</details>

🤖 Generated with [Claude Code](https://claude.com/claude-code)
