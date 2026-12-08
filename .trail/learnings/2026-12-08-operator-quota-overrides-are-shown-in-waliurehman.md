---
title: Operator quota overrides are shown in the superadmin console but not enforced at request time
author: Waliurehman
date: 2026-12-08
branch: feat/fe1
cost: { minutes: 1, tokens: 1756 }
id: l-0d3f385f
scope: repo
status: active
src: agent
touches:
  - backend/services/usage_ledger_service.py
  - backend/routers/analytics.py
  - tests/test_nr1_platform_admin.py
---

## Decided
- The operator quota override record (monthly query limit, max databases, voice minutes) is overlaid onto the plan limits for display in the superadmin console. The tenant list "usage" percent uses period queries / override query limit when an override exists, otherwise period billable units / plan billable-unit limit.
- Why display-only: the override uses different units (queries, databases, minutes) from the metering ledger (tokens, billable units), and mapping one onto the other was out of FE-1 scope, so the quota reservation path was deliberately left untouched.

## Watch out
- Enforcing an override means adding a check in the usage ledger reservation path; the console overlay alone does not block requests.
- The legacy tenant list handler keeps a tenant-scoped branch that HTTP never reaches (the platform-admin dependency rejects first), because an NR-1 test calls the function directly; deleting it breaks that test.

In the code: backend/services/platform_admin_service.py (effective_limits, usage_percent), backend/services/usage_ledger_service.py (get_tenant_plan_limits), backend/routers/analytics.py (get_admin_tenants), tests/test_nr1_platform_admin.py.
