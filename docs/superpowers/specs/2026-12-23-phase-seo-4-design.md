# Phase SEO-4 Design — Product-Led SEO & Free Developer Micro-Tools

**Date:** 2026-12-23  
**Release / Phase:** `SEO-R3` / Phase `SEO-4` (`SEO-4.1-A`, `SEO-4.1-B`)  
**Source:** [docs/seo_organic_growth_pathway.md](../seo_organic_growth_pathway.md#phase-seo-4) (`SEO-I12`)  
**Status:** Approved

## Intent & Why
Turn two existing core DataSpeakAI capabilities (`sqlglot` read-only AST validation and interactive React Flow ERD rendering) into free, no-signup developer micro-tools at `/tools/sql-safety-checker` and `/tools/sql-to-erd` (indexed from `/tools`). These earn organic developer backlinks and funnel high-intent database teams into the Starter Free tier.

## Goals, Non-Goals & Anti-Goals
- **Goals:**
  - Stateless `POST /api/public/tools/sql-safety-check` wrapping `backend/services/sql_engine.py` (`validate_read_only_sql`) + `sqlglot` AST inspection with zero DB connections, `<= 8,192` char payload cap, and `20 req/min/IP` rate limiting.
  - 100% client-side TypeScript DDL-to-ERD parser (`ddlToErdParser.ts`) + lazy-loaded `@xyflow/react` / `@dagrejs/dagre` / `html-to-image` PNG export with 3 sample schemas (`SaaS Billing`, `E-Commerce`, `Healthcare`).
  - Pre-rendered `/tools`, `/tools/sql-safety-checker`, and `/tools/sql-to-erd` with `SoftwareApplication` / `ItemList` + `BreadcrumbList` JSON-LD, `134–167` word GEO Q&A passages, and live `/tools` links in `MarketingLayout.tsx` and `LandingPage.tsx`.
- **Non-Goals:**
  - Zero Alembic migrations (head stays `032_billing_sandbox_and_walkthrough`).
  - Zero new npm or pip dependencies.
  - No `/blog` links until `SEO-5`.
- **Anti-Goals:**
  - Opening database connections or executing user SQL on public endpoints.
  - Leaking `@xyflow/react`, `WebGLRenderer`, `three`, `recharts`, or `DashboardLayout` into `MarketingLayout` or non-ERD marketing chunks.
  - Emitting commercial `FAQPage` or deprecated `HowTo` JSON-LD.

## Approaches Considered
1. **SQL Safety Checker:**
   - *Chosen:* Real stateless FastAPI endpoint wrapping `backend/services/sql_engine.py` + `sqlglot`, with deterministic offline fallback reports for built-in presets if the API is unreachable.
   - *Ruled out:* Pure-JS regex checker (fails to showcase the real `sqlglot` AST validator and is trivially bypassed).
2. **SQL-to-ERD Visualizer:**
   - *Chosen:* Pure client-side TypeScript DDL parser + lazy-loaded client-only `SqlToErdCanvas.tsx` reusing `TableNode`, `transformErdDataToGraph`, and `getLayoutedElements`.
   - *Ruled out:* Backend DDL parsing endpoint (adds latency and DoS surface for no gain).

## Constraints & Owned Files
- Backend: `backend/routers/public_tools.py`, `backend/main.py`, `tests/test_public_sql_safety_tool.py`
- Frontend tools & parser: `src/app/utils/ddlToErdParser.ts`, `src/app/utils/__tests__/ddlToErdParser.test.ts`, `src/app/components/marketing/SqlToErdCanvas.tsx`, `src/app/pages/marketing/ToolsHubPage.tsx`, `src/app/pages/marketing/SqlSafetyCheckerPage.tsx`, `src/app/pages/marketing/SqlToErdToolPage.tsx`
- Navigation & SEO wiring: `src/app/components/marketing/MarketingLayout.tsx`, `src/app/pages/LandingPage.tsx`, `src/app/seo/routeMeta.ts`, `src/app/seo/schemaBuilders.ts`, `src/app/routes.ts`, `src/entry-prerender.tsx`, `public/_headers`, `public/llms.txt`
- Tests: `src/app/__tests__/seo_head_and_routes.test.tsx`, `tests/test_seo_contracts.py`
