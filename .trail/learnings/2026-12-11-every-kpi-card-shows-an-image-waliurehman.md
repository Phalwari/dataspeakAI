---
title: "Every KPI card shows an image: real logos where the workspace has them, drawn illustrations otherwise"
author: Waliurehman
date: 2026-12-11
branch: chore/sync-main-2026-12-10
cost: { minutes: 166, tokens: 1456118 }
id: l-ecccff5c
scope: repo
status: active
replaces: l-9aea5342
src: agent
touches:
  - src/app/components/cosmic/StatCard.tsx
  - src/styles/theme.css
  - backend/services/oidc_service.py
  - backend/dependencies.py
  - backend/routers/users.py
  - backend/services/scim_service.py
  - backend/schemas.py
  - src/app/pages/dashboard/LogsPage.tsx
  - tests/test_phase1_dashboard_wiring_regression.py
  - tests/test_enterprise_identity.py
---

## Decided
- The user wants an image on every KPI card, not a plain icon tile. Cards that count real sources show the real logos of what the workspace has (database engines, document file types), most common first and overlapped. Every other card (queries, tokens, cost, latency, success and failure, insights, keys) shows a drawn, colourful illustration in the same white tile.
- When a card could show real logos but has none (nothing connected, or only types without a logo such as MariaDB), it falls back to its illustration, never a guessed brand logo.
- The illustrations are self-drawn SVGs, not brand marks, and are decorative (empty alt), because the card label already names the number. Real logos keep their name as alt text and tooltip.
- Layout stays compact: image tile and label on one row, then the value and a short note (the user found the stacked version too tall).
- To check that files under public/ exist from a frontend test, load them with Vite's `import.meta.glob("/public/assets/**/*.svg", { query: "?raw", import: "default", eager: true })`. The app's TypeScript setup has no Node types, so `node:fs`, `node:path` and `__dirname` pass in vitest but fail `npx tsc --noEmit`.
- A test that renders with `renderToStaticMarkup` and writes the result into `document.body.innerHTML` must clear the body in `afterEach`. Testing Library's `cleanup()` removes only what `render()` mounted, so leftover markup leaks into the next test (here it doubled the KPI card count).
- To test the OIDC sign-in without a real identity provider, create the provider with `jwks_static_json` holding your own RSA public key, sign ID tokens with the matching private key (RS256, a `kid`, iss/aud/sub/exp/nonce), and post them to the callback with the `state` and `nonce` from `/api/enterprise/oidc/authorize`. The backend never fetches discovery or JWKS from localhost or private addresses, even in development, so a local mock IdP server cannot work.
- Run live tests against a copy of the database on a second backend port, so the UI test database stays untouched, and give IdP subjects a per-run suffix so the script can be re-run on the same copy.
- Break-glass recovery codes are a set of 10 single-use codes valid for a year (`BREAK_GLASS_CODE_VALID_DAYS`, default 365, clamped 1..730), not one code valid for one hour. A one-hour code could only be made by a signed-in admin, so an identity-provider outage under Enforce SSO locked the organization out.
- Turning Enforce SSO on (create or update) returns 409 until an active admin of that organization holds unused, unexpired codes. The check runs before any field is changed, so a refused update leaves the provider untouched. Editing a provider that already enforces SSO is not blocked.
- Generating a new set deletes that admin's unused codes. Only hashes are stored, and the audit log records counts, never codes.
- `QueryLogItem.rows` is `Optional[int]`. Document/RAG, widget and non-SQL chat answers write `rows_returned` as SQL NULL on purpose (`record_chat_request` uses `null()`), and a required int made `GET /api/logs` return 500 for any organization that had asked a document question. The Logs page shows "—" for these rows.
- Scrollbar styling uses `::-webkit-scrollbar` for Chromium/Safari. The standard `scrollbar-width` / `scrollbar-color` are set only inside `@supports not selector(::-webkit-scrollbar)` (Firefox). Chromium 121+ ignores all `::-webkit-scrollbar` rules on an element that sets the standard properties and draws its native bar with up/down arrows, which is what the user saw in the sidebar.
- Admin conversation list (`list_conversations` in `backend/routers/chat.py`): ownerless conversations are shown only when `platform` is NULL or not `widget`. `create_widget_preview_session` (`backend/routers/api_keys.py`) creates an ownerless `platform="widget"` "Widget Preview" conversation on every dashboard preview, and website visitor chats are ownerless too. Neither belongs in the admin's AI Assistant history.

## Watch out
- The Overview API returns only a document count, so the Overview page fetches the document list separately for file types; if that fails the card shows the documents illustration.
- The Usage page test checks the wording "Out of 500K monthly limit", so the token card's note must keep that phrase.

In the code: src/app/utils/sourceLogos.ts (`engineLogos`, `fileTypeLogos`, `KPI_ART`, `logosOr`), src/app/components/cosmic/StatCard.tsx (`logos` prop, `kpi-card-logo-art` for illustrations), `.kpi-card*` rules in src/styles/theme.css, images in public/assets/kpi/ plus public/assets/landing and public/assets/logos.
- Run both `npx vitest run` and `npx tsc --noEmit -p .` after adding a test: vitest alone did not catch the Node-types problem.
- Some vendor SVGs (the Excel logo) start with an XML header, so check for `<svg ... viewBox=` anywhere in the file, not at the start.

In the code: src/app/utils/sourceLogos.test.ts (image-file checks), src/app/pages/dashboard/KpiCards.pages.test.tsx (`afterEach` clears `document.body`).
- A deactivated user's old session is refused with 403 "account inactive", because the active check runs before the token-version check (401 "session revoked"). Revoking sessions of an active user gives 401. After reactivation the old session stays dead (token version was bumped).
- Enforce SSO blocks password login for everyone in the organization, admins included. The only way back in is a break-glass recovery code, which expires one hour after it is generated and can only be generated by a signed-in admin, so it cannot be kept in reserve for an IdP outage.

In the code: backend/services/oidc_service.py (`_resolve_verification_key`, `validate_fetch_url`, `generate_recovery_code`), backend/dependencies.py (`get_current_user` active then token-version checks), backend/routers/users.py (`tenant_enforces_sso` on login), backend/services/scim_service.py (`deprovision_or_deactivate_user`).
- `GET /api/enterprise/oidc/recovery/status` reports `organization_covered`. Codes held by another organization or by a deactivated admin do not count.

In the code: `backend/services/oidc_service.py` (`require_break_glass_codes`, `recovery_code_status`, `generate_recovery_code`), `EnterpriseIdentityPage.tsx`, `tests/test_enterprise_identity.py`.
- `QueryLog.rows_returned` has `default=0`, so `rows_returned=None` in the ORM stores 0, not NULL. A test that needs NULL must pass `sqlalchemy.null()`, as `test_query_logs_accepts_answers_without_row_counts` does.

In the code: `backend/schemas.py` QueryLogItem, `backend/routers/analytics.py` get_query_logs, `src/app/pages/dashboard/LogsPage.tsx`.
- The preview conversations are still written to the database, only hidden from the list. Cleaning them up or reusing one per key is a separate change.
- Hourly usage is sent as `hourly_utc` (24 UTC counts) and the browser shifts it to local time, so do not bucket by hour on the server in local time.

In the code: `src/styles/theme.css` (scrollbar block), `backend/routers/chat.py` list_conversations, `backend/routers/analytics.py` get_tenant_usage, `src/app/utils/hourlyActivity.ts`.
