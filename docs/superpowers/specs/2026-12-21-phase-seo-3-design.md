# Phase `SEO-3` Design — High-Intent BoFU Content, Pricing & Security Architecture Pages

**Date:** 2026-12-21  
**Branch:** `turbo_ray_warps_21h37`  
**Release / Phase:** `SEO-R2` / `SEO-3` (`10` tasks: `SEO-3.1-A-T01` – `SEO-3.2-A-T03`)  
**Pathway Reference:** [docs/seo_organic_growth_pathway.md](../../seo_organic_growth_pathway.md#phase-seo-3)

## Intent & Why

`SEO-R1` made `https://www.dataspeak.live/` crawlable and GEO-ready, but buyers searching bottom-of-funnel queries (*"Julius AI alternative"*, *"Chatbase alternative with SQL"*, *"BlazeSQL / Draxlr alternative with RAG"*, *"AI SQL copilot for PostgreSQL"*, *"read-only AI SQL security"*, *"DataSpeakAI pricing"*) had no dedicated landing pages. Phase `SEO-3` ships 8 new pre-rendered public routes (`9` total indexable routes including `/`) backed by verifiable codebase facts and honest, date-stamped competitor comparisons.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Build a lightweight, reusable `MarketingLayout.tsx` using Precision Data Instrument tokens (`IBM Plex Sans`, `JetBrains Mono`, light/dark CSS vars) with `0 KB` Three.js, Recharts, or dashboard bundle imports.
  - Ship `/pricing` (synced to `backend/services/billing_service.py`: Starter `$0`, Pro `$49/mo`, Enterprise `$199/mo`), `/security`, `/alternatives` hub, 3 `>= 1,500`-word competitor comparison pages (`/alternatives/julius-ai`, `/alternatives/chatbase`, `/alternatives/draxlr-blazesql`), and 2 use-case pages (`/chat-with-postgresql`, `/sql-and-pdf-chatbot`).
  - Pre-render all 9 public routes into `dist/<route>/index.html`, auto-publish them in `dist/sitemap.xml`, update `LandingPage.tsx` footer and `public/llms.txt` so zero orphan pages exist, and emit valid JSON-LD with zero `FAQPage`/`HowTo` schemas.
- **Non-Goals:**
  - No `/tools/*` or `/blog/*` routes or nav/footer links yet — **explicitly omitted until `SEO-4`/`SEO-5` ship** to avoid dead links on `www.dataspeak.live` (recorded in `todo.md` and `CHANGELOG.md`).
  - No CMS database tables, Alembic migrations, or automated competitor scrapers.
- **Anti-Goals:**
  - Thin or generic comparison copy (`< 1,500` words), fabricated benchmarks, or unfair competitor framing.
  - Commercial `FAQPage` or deprecated `HowTo` JSON-LD.
  - Three.js/Recharts/dashboard chunk bleed into marketing routes, or modifying `.lx` / `.lx-header` scroll behavior on `LandingPage.tsx`.

## Constraints

- Every indexable route in `src/app/seo/routeMeta.ts` must have a unique `<title>` (`50–60` chars), `<meta name="description">` (`140–160` chars), canonical URL under `https://www.dataspeak.live`, and single `<h1>`.
- Every pillar page includes visible HTML Q&A / GEO answer blocks of `134–167` words under question-phrased `H2`/`H3` headings (no `FAQPage` JSON-LD).
- Preserve `withAppHostGuard`, `getAppHref()` cross-host auth links, `functions/assets/[[path]].ts`, and `public/_headers` caching rules (adding `/alternatives`, `/chat-with-postgresql`, and `/sql-and-pdf-chatbot` to `public/_headers`).

## Approaches Considered

| Approach | Trade-offs | Decision |
| :--- | :--- | :--- |
| **A — Typed Content Modules + Shared Templates** | Shared `MarketingLayout.tsx`, `ComparisonPageTemplate.tsx`, `UseCasePage.tsx` + typed modules in `src/app/content/comparisons/` and `src/app/content/useCases.ts`. Deterministic word-count/GEO/schema tests; matches `todo.md` file ownership. | **Selected** |
| **B — Standalone Hand-Crafted TSX per Route** | Per-page layout freedom, but duplicates comparison chrome/disclaimers and makes automated content checks brittle. | Rejected |

## Implementation Decisions

1. **Navigation & Footer (`MarketingLayout.tsx` & `LandingPage.tsx`):**
   - `MarketingLayout` top nav: `Platform` (`/`), `Pricing` (`/pricing`), `Security` (`/security`), `Compare` (`/alternatives`), plus `Sign In` / `Start Free` via `getAppHref()`. `/tools` and `/blog` are intentionally omitted until `SEO-4`/`SEO-5`.
   - `LandingPage.tsx` footer links to `/pricing`, `/security`, `/alternatives`, `/chat-with-postgresql`, `/sql-and-pdf-chatbot` (leaving `.lx` layout and `.lx-header` untouched).
2. **Pricing Sync (`/pricing` & `schemaBuilders.ts`):**
   - Synced to `backend/services/billing_service.py` `PLAN_CATALOG`: **Starter** (`$0/mo`, 500k tokens, 500 units, 2 DBs), **Pro** (`$49/mo`, 2.5M tokens, 5,000 units, 15 DBs, OIDC SSO, scheduled reports), **Enterprise** (`$199/mo`, 10M tokens, 50,000 units, 100 DBs, OIDC SSO, SCIM 2.0). Update `DEFAULT_SOFTWARE_OFFERS` Enterprise `price` from `"0"` to `"199"` and offer URLs to `/pricing`.
3. **JSON-LD Mapping (`schemaBuilders.ts`):**
   - `/pricing`: `SoftwareApplication` (with `Offer` tiers) + `BreadcrumbList`
   - `/security`: `TechArticle` (`author: DataSpeakAI Engineering Team`, `sameAs`) + `BreadcrumbList`
   - `/alternatives`: `ItemList` + `BreadcrumbList`
   - `/alternatives/:slug`, `/chat-with-postgresql`, `/sql-and-pdf-chatbot`: `SoftwareApplication` + `BreadcrumbList`
4. **Verified Competitor Facts (December 2026):**
   - **Julius AI:** Plus `$20/mo` (2k credits, 16 GB RAM), Pro `$45/mo` (5k credits, 32 GB RAM, scheduled runs), Business `$450/mo` (up to 50 seats, live Postgres/Snowflake/BigQuery connectors).
   - **Chatbase:** Free `$0` (~50–100 credits), Hobby `$40/mo` (700 credits, 1 agent), Standard `$150/mo` (4k credits), Pro `$500/mo` (15k credits); brand removal add-on `~$99/mo`.
   - **BlazeSQL & Draxlr:** BlazeSQL starts `~$150/mo` (team `~$400+/mo`; Slack/Teams/Copilot & local desktop mode); Draxlr Premium `~$75/mo`, Power `~$250/mo`, Enterprise `~$500+/mo` (visual query builder & embedded white-label BI dashboards).
5. **Routing & Prerendering:**
   - All 8 routes lazy-loaded in `src/app/routes.ts` (`lazyRoute`) and registered in `src/entry-prerender.tsx`, `src/app/seo/routeMeta.ts`, and `public/llms.txt`.

## Verification Gates

- `npm.cmd run typecheck` (0 errors)
- `npm.cmd test` (all Vitest suites pass)
- `npm.cmd run build` (pre-renders all 9 routes + `dist/sitemap.xml`, `0 KB` Three.js bleed in marketing chunks)
- `validate_schema.py` against all 9 built `dist/**/index.html` files (0 errors/warnings)
- `python -m pytest tests/test_seo_contracts.py tests/test_cloud_deployment_configs.py -q`
- `trail.cmd check`
