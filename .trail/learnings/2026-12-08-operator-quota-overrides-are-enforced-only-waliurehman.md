---
title: Operator quota overrides are enforced only where a value is set; plan max_databases stays unenforced
author: Waliurehman
date: 2026-12-08
branch: feat/fe1
cost: { minutes: 23, tokens: 137571 }
id: l-3930d7b9
scope: repo
status: active
replaces: l-0d3f385f
src: agent
touches:
  - src/app/pages/admin/AdminPanel.test.tsx
  - src/app/components/ui/sheet.tsx
  - CHANGELOG.md
  - src/app/components/ui/alert-dialog.tsx
  - src/app/components/ui/dialog.tsx
  - backend/services/usage_ledger_service.py
  - backend/dependencies.py
  - src/app/pages/admin/components/TenantActionDialog.tsx
  - src/app/pages/admin/components/TenantDetailSheet.tsx
  - src/app/pages/admin/components/LlmTelemetryPanel.tsx
---

## Decided
- A superadmin quota override is enforced only for the fields that are set. The monthly query limit counts query-log rows in the current UTC month (the same count the console shows) and returns 429 QUERY_QUOTA_EXCEEDED with Retry-After until next month. The max-databases value returns 403 DATABASE_LIMIT_EXCEEDED when adding a connection. Voice minutes are stored but not enforced because no voice feature exists.
- Why not the billable-unit reservation path: overrides are in queries/databases/minutes while the ledger meters tokens and billable units, so overrides got their own guard instead of being mapped onto ledger units.
- Plan-level max_databases from billing entitlements was deliberately left unenforced: Starter allows only 2, so enforcing it would change behaviour for every existing tenant and needs a product decision.

## Watch out
- Dashboard chat writes a query-log row only for SQL answers (RAG answers are not logged), so the query limit is reached through SQL, /api/query and widget traffic; once reached it blocks all chat.
- Any new endpoint that executes queries must call the query-quota guard, or overrides can be bypassed through it.
- The legacy tenant list handler keeps a tenant-scoped branch HTTP never reaches, because an NR-1 test calls the function directly; deleting it breaks that test.

In the code: backend/services/usage_ledger_service.py (enforce_query_override, enforce_database_override), backend/dependencies.py (assert_query_quota_available, assert_database_capacity), backend/routers/{chat,query,widget,databases}.py, backend/routers/analytics.py (get_admin_tenants), tests/test_fe1_superadmin_console.py (-k quota).
