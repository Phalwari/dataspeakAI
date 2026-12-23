# DataSpeakAI — SEO Ranking, GEO & Organic Traffic Implementation Pathway (`SEO-0` – `SEO-5`)

**Document date:** 2026-12-21  
**Closure date:** 2026-12-23  
**Audit baseline:** Git revision `4c231ae` (`v1.9.0`, Alembic head `032_billing_sandbox_and_walkthrough`; `NR1`–`NR3`, `CE1`–`CE3`, `FE1`–`FE3`, `HP2-0`–`HP2-5`, and `UX-0`–`UX-4` completed)  
**Triggering report:** *Organic Growth & Search Strategy Report — "Roadway to SEO Ranking & Organic Traffic: A 90-Day Technical, Content, and Product-Led SEO Execution Plan for DataSpeakAI"* (`www.dataspeak.live`), upgraded with `/seo` (Technical SEO, Schema, Competitor Pages, GEO/AI Search, GitHub SEO) and `/brainstorming` trade-off analysis  
**Document status:** **Officially Closed — Completed & Signed Off (`50/50` tasks across `SEO-0`–`SEO-5` / Releases `SEO-R1`–`SEO-R3`; weighted `/seo` score `95/100`; see [SEO Organic Growth Sign-Off Report](reports/seo_organic_growth_signoff.md))**  
**Audience:** Project owner, frontend/backend engineers, growth/content owners, QA engineers, and AI coding agents  
**Planning method:** Dependency-based sprints mapped onto the 90-day post-launch horizon (Days 1–3, Week 1, Weeks 2–4, Month 2, Months 2–3, and bi-weekly GSC iteration loops)  
**Task namespace:** `SEO-` (`SEO-0` – `SEO-5`), e.g. `SEO-1.1-A-T01` (zero collision with `NR-`, `CE-`, `FE-`, `HP2-`, `UX-`, or legacy Phase 6/7 IDs in `todo.md`)  
**Execution hierarchy:** Release → Phase → Milestone → Sprint → Task → Verification

> **Closure Notice (2026-12-23):** All 3 SEO & GEO Organic Growth releases (`SEO-R1` `24/24`, `SEO-R2` `10/10`, `SEO-R3` `16/16`), all 6 phases (`SEO-0`–`SEO-5`, `50/50` tasks), and all 14 SEO/GEO findings (`SEO-I01`–`SEO-I14`) have been completed, verified (weighted `/seo` score **`95/100`**), and archived in [`todo.md`](../todo.md) and [`CHANGELOG.md`](../CHANGELOG.md). See [`docs/reports/seo_organic_growth_signoff.md`](reports/seo_organic_growth_signoff.md) for final sign-off evidence and the ongoing operator runbooks in `docs/seo/`. Active engineering roadmap execution now transitions to [`docs/strategic_integrations_expansion_pathway.md`](strategic_integrations_expansion_pathway.md) (`SI-0`–`SI-6`).
>
> Historical pathway note: Originally authored as an implementation roadmap following the repository's 4-step workflow:
> 1. **Map one `SEO-*` phase** from this document into `todo.md` (`Selected phase work area`).
> 2. **Claim & implement** ready tasks in dependency order, keeping edits scoped to owned files.
> 3. **Verify** against Vitest/Pytest suites, `/seo` schema/metadata validators, production build checks, and `trail.cmd check`.
> 4. **Archive & log:** mark `[x]` with completion metadata, move completed task blocks to `todo.md` `## 📦 Archived / Completed Tasks`, and record summaries under `CHANGELOG.md` `## [Unreleased]`.

---

## Contents

1. [Purpose, goals/non-goals/anti-goals, and release boundaries](#purpose)
2. [Current system and verified baseline](#baseline)
3. [Current issues, `/seo` report corrections, and resolution mapping (SEO-I01 – SEO-I14)](#issues)
4. [Architecture, `/brainstorming` trade-offs, and compatibility decisions](#decisions)
5. [How developers and agents work together](#coordination)
6. [SEO-R1 / Phase SEO-0 — Baseline SEO/GEO audit probes, `public/` hygiene, and canonical domain alignment](#phase-seo-0)
7. [SEO-R1 / Phase SEO-1 — Build-time SPA pre-rendering, metadata, JSON-LD schema, crawl/GEO files, and widget backlink](#phase-seo-1)
8. [SEO-R1 / Phase SEO-2 — Off-site domain authority, canonical redirects, Search Console, and GitHub repository SEO](#phase-seo-2)
9. [SEO-R2 / Phase SEO-3 — High-intent bottom-of-funnel content, pricing, and security architecture pages](#phase-seo-3)
10. [SEO-R3 / Phase SEO-4 — Product-led SEO & free developer micro-tools](#phase-seo-4)
11. [SEO-R3 / Phase SEO-5 — Engineering content engine, syndication, and 90-day iteration loop](#phase-seo-5)
12. [Public routes, API interfaces, and schema/migration register](#interfaces)
13. [Verification, `/seo` scorecard, quantitative release gates, rollout, and rollback](#verification)
14. [Existing backlog crosswalk, 90-day horizon, and first execution order](#backlog)
15. [Task dispatch and completion templates](#templates)
16. [Glossary and engineering references](#references)

---

<a id="purpose"></a>
## 1. Purpose, goals/non-goals/anti-goals, and release boundaries

Launching `www.dataspeak.live` solves deployment, not discovery. Rather than competing head-on with enterprise BI incumbents (Microsoft Power BI, ThoughtSpot, Looker, Snowflake) on broad head terms such as *"AI business intelligence"* or *"enterprise analytics"*, DataSpeakAI will execute a focused **bottom-of-funnel (BoFU), product-led SEO, and Generative Engine Optimization (GEO)** strategy built around capabilities already shipped in this repository:

- Unified **Natural Language to SQL (NL-to-SQL)** paired with **Hybrid RAG** (FAISS + BM25 + Cross-Encoder reranking).
- **Read-only `sqlglot` AST validation** with tenant isolation and fail-closed citation grounding.
- **Interactive ERD visualization** (`@xyflow/react` + `@dagrejs/dagre`).
- **Embeddable chatbot widget** (`< 30 KB` gzipped IIFE; ~81.5 KB raw) with origin-checked HMAC session security.

### 1.1 Staged releases (`SEO-R1` → `SEO-R2` → `SEO-R3`)

| Release | Intended outcome | Required phases | Horizon | Release boundary |
| :--- | :--- | :--- | :--- | :--- |
| **`SEO-R1` — Crawlability, GEO Readiness & Domain Authority Foundation** | Every public route returns complete, indexable HTML on initial HTTP `200`; `robots.txt`, `sitemap.xml`, and `llms.txt` are live on `https://www.dataspeak.live`; widget backlink points to `https://www.dataspeak.live`; `public/` dev leaks removed; Cloudflare 301 canonicals, GSC/Bing verification, GitHub SEO, and 10–15 seed directory/launchpad listings prepared or submitted | `SEO-0`, `SEO-1`, `SEO-2` | Days 1–7 | Zero empty `<div id="root"></div>` responses on public URLs; valid JSON-LD; `public/widget.js` links to `https://www.dataspeak.live`; `vercel.json` sends `noindex` if ever re-enabled; off-site runbooks published |
| **`SEO-R2` — High-Intent BoFU Conversion Pages & Pricing/Security Hub** | Indexable standalone `/pricing`, `/security`, `/alternatives` hub, 3 competitor alternative pages (`/alternatives/julius-ai`, `/alternatives/chatbase`, `/alternatives/draxlr-blazesql`), and 2 use-case pages (`/chat-with-postgresql`, `/sql-and-pdf-chatbot`) | `SEO-3` | Weeks 2–4 | Every comparison page meets `/seo` `seo-competitor-pages` standards (`>= 1,500` words, verified pricing date stamps, balanced competitor pros/cons, 134–167 word GEO answer blocks, `0 KB` dashboard/Three.js bleed) |
| **`SEO-R3` — Product-Led Free Micro-Tools, Engineering Blog & 90-Day Iteration Loop** | Two no-signup utility micro-tools (`/tools/sql-safety-checker`, `/tools/sql-to-erd`) driving developer backlinks; pre-rendered `/blog` + `/rss.xml` + 4 code-grounded architectural deep-dives with canonical syndication export; bi-weekly GSC & GEO review cadence | `SEO-4`, `SEO-5` | Months 2–3 | Stateless `sqlglot` AST endpoint hardened (`<= 8,192` chars, `20 req/min/IP`, `0` DB connections); client-side DDL→ERD parser offline-capable; `/seo` full-site audit score `>= 90/100`; CWV `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` |

### 1.2 Goals, Non-Goals, and Anti-Goals (`/brainstorming` scope contract)

- **Goals:**
  - Make every public URL on `https://www.dataspeak.live` fully readable without JavaScript for both search engines (Googlebot, Bingbot) and AI search crawlers (`GPTBot`, `OAI-SearchBot`, `ClaudeBot`, `PerplexityBot`).
  - Fix confirmed technical bugs (`index.html` bare `<head>`, wrong `https://dataspeak.ai` widget backlink, `public/` dev artifacts, apex/`www` mismatch).
  - Build durable organic acquisition assets directly from existing codebase modules (`sqlglot` safety checker, ERD viewer, and architectural engineering posts).
- **Non-Goals ("What remains outside these releases"):**
  - **No CMS database tables or paid headless CMS:** All marketing pages, comparisons, and blog articles live as typed, version-controlled modules in git (zero Alembic migrations required).
  - **No automated competitor pricing scrapers:** Competitor pricing/features are verified manually from public pages with explicit *"as of [Month Year]"* timestamps.
  - **No autonomous third-party account actions:** Submitting to G2, AlternativeTo, Product Hunt, DNS TXT records, and Google Search Console requires human operator credentials. Engineering delivers copy-paste runbooks, launch kits, and automated verification checks.
- **Anti-Goals (what makes this a failure even if it technically ships):**
  - Publishing generic, thin, or AI-generated boilerplate comparison/blog copy lacking verifiable DataSpeakAI architecture specifics or honest competitor strengths.
  - Shipping restricted `FAQPage` or deprecated `HowTo` JSON-LD on commercial pages expecting Google rich results.
  - Exposing un-rate-limited or database-executing public endpoints under `/tools/*`.
  - Breaking `app.dataspeak.live` host guards (`withAppHostGuard`), bloating authenticated dashboard chunks, or regressing Precision Data Instrument tokens (`DESIGN.md`) and `.lx-header` scroll behavior.

### 1.3 Reading the identifiers

`SEO-1.1-A-T01` means **SEO & Organic Growth**, Phase `SEO-1`, Milestone `1.1`, Sprint `A`, Task `01`. Sprint steps are executable task boundaries; any sub-split must preserve its parent ID, acceptance criteria, and dependencies.

```mermaid
flowchart TD
    S0["SEO-0: Baseline Probes, public/ Hygiene and Domain Alignment"] --> S1["SEO-1: Pre-rendering, Metadata, Schema, GEO Files and Widget Link"]
    S0 --> S2["SEO-2: Off-Site Authority Kit, Redirects, GSC and GitHub SEO"]
    S1 --> R1["SEO-R1 Release Gate (Days 1-7)"]
    S2 --> R1
    R1 --> S3["SEO-3: BoFU Pages, Pricing, Security and Comparisons"]
    S3 --> R2["SEO-R2 Release Gate (Weeks 2-4)"]
    R2 --> S4["SEO-4: Free Micro-Tools (SQL Safety Checker and SQL-to-ERD)"]
    R2 --> S5["SEO-5: Engineering Blog, Syndication and 90-Day Loop"]
    S4 --> R3["SEO-R3 Release Gate (Months 2-3)"]
    S5 --> R3
```

---

<a id="baseline"></a>
## 2. Current system and verified baseline

### 2.1 How the application currently works vs. what `SEO` preserves

| Area | Current execution path (`4c231ae` / `v1.9.0`) | What `SEO` must preserve |
| :--- | :--- | :--- |
| **Cloudflare Pages CD & Domain Split** | `.github/workflows/ci-cd.yml` deploys a single `dist/` via `wrangler pages deploy dist` with `VITE_APP_URL` (`https://app.dataspeak.live`) and `VITE_MARKETING_URL` (`https://dataspeak.live`). `src/app/config/domains.ts` and `src/app/routes.ts` enforce host-aware routing (`RootRoute`, `withAppHostGuard`). `functions/assets/[[path]].ts` returns real `404` on missing `/assets/*` files. | Single-build localhost compatibility (when `VITE_APP_URL`/`VITE_MARKETING_URL` are unset), `app.dataspeak.live` auth/dashboard guards, `public/_headers` caching rules, and `functions/assets/[[path]].ts`. |
| **Landing Page & Lazy 3D Isolation** | `src/app/pages/LandingPage.tsx` uses Precision Data Instrument tokens (`IBM Plex Sans`, `JetBrains Mono`) and isolates Three.js behind `React.lazy` + `WebGLStageGuard` (`0 KB` Three.js in dashboard chunks). | Instant-LCP `<h1>`, lazy WebGL isolation, zero `transform`/`filter` on `.lx` / `.lx-hero` ancestors in `landing.css`, and `DESIGN.md` WCAG AA contrast. |
| **Embeddable Widget Pipeline** | `src/widget/ui/WidgetApp.tsx` compiles via `npm run build:widget` (`vite.widget.config.ts`) to `dist/widget.js` and `public/widget.js` (~81.5 KB raw / ~25–30 KB gzipped), enforcing paid-plan `can_remove_branding` rules (`backend/services/widget_appearance_service.py`). | `npm run build:widget` sync rule, `can_remove_branding` server enforcement, and strict origin-checked HMAC session handshake. |
| **SQL Safety & ERD Modules** | `backend/services/sql_engine.py` (`validate_read_only_sql`) performs fail-closed read-only AST validation via `sqlglot`. `src/app/pages/dashboard/DatabaseErdPage.tsx` renders interactive ERDs using `@xyflow/react` + `@dagrejs/dagre`. | Zero modification to authenticated query execution guardrails; reuse validation/visual conventions without opening database connections for anonymous visitors. |

### 2.2 Audit evidence and limitations (`4c231ae` / `v1.9.0`)

| Area audited | Observed defect / baseline state | Code evidence |
| :--- | :--- | :--- |
| **HTML shell & `<head>`** | Contains only `<title>DataSpeakAI</title>` and an empty `<div id="root"></div>` — no meta description, canonical tag, OpenGraph, Twitter Card, JSON-LD, or pre-rendered body HTML. | [index.html](../index.html#L4-L22) |
| **Public routes** | Only `/` renders `LandingPage`; auth/app routes (`/login`, `/signup`, `/dashboard/*`, `/platform/*`, `/admin`) exist. Zero `/pricing`, `/security`, `/alternatives/*`, `/tools/*`, or `/blog/*` routes exist. | [src/app/routes.ts](../src/app/routes.ts#L149-L343) |
| **Crawl/GEO artifacts & `public/` leaks** | `public/` contains **no** `robots.txt`, **no** `sitemap.xml`, and **no** `llms.txt`. Internal/demo files (`CSV_ANALYTICS_UNIT_TESTING.md`, `dashboards-5-domains.html`, `external-website-demo.html`) sit in `public/` and deploy publicly. | `public/` directory listing |
| **Widget footer backlink & CI build order** | `"Powered by DataSpeakAI"` links to `https://dataspeak.ai` instead of `https://www.dataspeak.live`. CI runs `npm run build` *before* `npm run build:widget`, risking stale `public/widget.js` inside `dist/`. | [WidgetApp.tsx](../src/widget/ui/WidgetApp.tsx#L754-L759), [ci-cd.yml](../.github/workflows/ci-cd.yml#L309-L311) |
| **Domain split & Vercel legacy config** | CI defaults `VITE_MARKETING_URL` to apex `https://dataspeak.live`, whereas the SEO report targets `https://www.dataspeak.live`. `isMarketingHost()` only checks `current === "www." + target` (breaks apex matching if `VITE_MARKETING_URL` includes `www.`). `vercel.json` has `"deploymentEnabled": false` but no `X-Robots-Tag: noindex` header fallback. | [domains.ts](../src/app/config/domains.ts#L63-L72), [ci-cd.yml](../.github/workflows/ci-cd.yml#L305-L308), [vercel.json](../vercel.json#L1-L11) |
| **Already solved (do not redo)** | Host-aware marketing/app split (`dataspeak.live` vs `app.dataspeak.live`), Cloudflare Pages deployment, dashboard lazy-loading (`lazyRoute`), and Three.js isolation are already built. | [domains.ts](../src/app/config/domains.ts), [routes.ts](../src/app/routes.ts#L18-L74), [LandingPage.tsx](../src/app/pages/LandingPage.tsx#L23-L25) |

---

<a id="issues"></a>
## 3. Current issues, `/seo` report corrections, and resolution mapping (`SEO-I01` – `SEO-I14`)

**Severity:** `P0` blocks indexing, crawling, or canonical link equity immediately. `P1` is a major ranking, GEO, conversion, or `/seo` compliance gap. `P2` is content compounding or ongoing iteration.

| ID / Priority | Report Requirement / SEO Audit Finding | Root Cause in Codebase or Report | Target Sprint |
| :--- | :--- | :--- | :--- |
| **`SEO-I01 / P0`** | Empty SPA `<div id="root"></div>` crawlability trap for Googlebot, Bingbot, and non-JS AI crawlers (`GPTBot`, `ClaudeBot`, `PerplexityBot`) | Client-only Vite entry (`index.html`, `src/main.tsx`) and zero pre-rendered marketing HTML | [SEO-1.1-A](#seo-11-a), [SEO-1.1-B](#seo-11-b) |
| **`SEO-I02 / P0`** | Bare `<head>` metadata (`<title>DataSpeakAI</title>` only; zero description, canonical, OG, Twitter, or JSON-LD) | Static `index.html` stub with no route-level metadata or schema manager | [SEO-1.1-A](#seo-11-a) |
| **`SEO-I03 / P0`** | Missing `robots.txt`, `sitemap.xml`, and `llms.txt` | Absent from `public/` and Vite build scripts | [SEO-1.2-A](#seo-12-a) |
| **`SEO-I04 / P0`** | Widget footer backlink points to wrong domain (`https://dataspeak.ai`) and CI builds app before widget | Hardcoded `href: 'https://dataspeak.ai'` in `src/widget/ui/WidgetApp.tsx:757`; `ci-cd.yml:310-311` order | [SEO-1.2-B](#seo-12-b) |
| **`SEO-I05 / P1`** | Canonical hostname mismatch (`dataspeak.live` vs `www.dataspeak.live`), unidirectional `isMarketingHost()` check, and legacy `dataspeak-ai.vercel.app` risk | `domains.ts:69-71`, `ci-cd.yml:308`, missing `X-Robots-Tag: noindex` in `vercel.json` | [SEO-0.1-B](#seo-01-b), [SEO-2.1-A](#seo-21-a) |
| **`SEO-I06 / P1`** | Internal/demo files exposed at public root (`CSV_ANALYTICS_UNIT_TESTING.md`, `dashboards-5-domains.html`, `external-website-demo.html`) | Stored inside `public/` and copied verbatim into `dist/` on deploy | [SEO-0.1-B](#seo-01-b) |
| **`SEO-I07 / P1`** | **`/seo` Report Correction:** PDF §2.3 recommends `FAQPage` JSON-LD on commercial pricing/comparison pages for rich results and cites `<32 KB` raw widget size | Google restricted `FAQPage` rich results to gov/healthcare sites (Aug 2023); actual `public/widget.js` is ~81.5 KB raw (~25–30 KB gzipped) | [SEO-1.1-A](#seo-11-a), [SEO-3.1-A](#seo-31-a), [SEO-5.1-B](#seo-51-b) |
| **`SEO-I08 / P1`** | **`/seo` GEO Gap:** Report omits AI search readiness (`/llms.txt`, AI crawler `robots.txt` rules, 134–167 word self-contained answer passages) | Report focused only on classical Google/Bing SEO | [SEO-1.2-A](#seo-12-a), [SEO-3](#phase-seo-3), [SEO-5](#phase-seo-5) |
| **`SEO-I09 / P1`** | Zero domain authority (DR 0), unverified GSC/Bing Webmaster Tools, and unoptimized GitHub repository SEO (`seo-github`) | New domain; missing GitHub topics, canonical README links, and directory/launchpad submission kit | [SEO-2.1-A](#seo-21-a), [SEO-2.1-B](#seo-21-b) |
| **`SEO-I10 / P1`** | Missing standalone indexable `/pricing` and `/security` architecture pages | `LandingPage.tsx` has no dedicated routes for pricing/security buyer queries | [SEO-3.1-A](#seo-31-a) |
| **`SEO-I11 / P1`** | Missing BoFU competitor pages (`/alternatives`, `/alternatives/julius-ai`, `/alternatives/chatbase`, `/alternatives/draxlr-blazesql`) and use-case pages (`/chat-with-postgresql`, `/sql-and-pdf-chatbot`) | No marketing route tree or comparison page template exists | [SEO-3.1-B](#seo-31-b), [SEO-3.2-A](#seo-32-a) |
| **`SEO-I12 / P1`** | Missing product-led micro-tools (`/tools/sql-safety-checker`, `/tools/sql-to-erd`) and potential DoS/DB exposure if anonymous SQL tools hit guarded DB paths | Existing `sqlglot` and ERD modules live only behind authenticated dashboard routes | [SEO-4.1-A](#seo-41-a), [SEO-4.1-B](#seo-41-b) |
| **`SEO-I13 / P2`** | Missing `/blog` engineering content engine, `/rss.xml`, and canonical syndication workflow (Dev.to, Hashnode, Medium) | No static blog registry or syndication exporter exists | [SEO-5.1-A](#seo-51-a), [SEO-5.1-B](#seo-51-b) |
| **`SEO-I14 / P2`** | No automated CI SEO regression gate or bi-weekly GSC/GEO iteration playbook | No contract tests validating titles, descriptions, canonicals, JSON-LD, or `public/` hygiene | [SEO-0.1-A](#seo-01-a), [SEO-5.2-A](#seo-52-a) |

---

<a id="decisions"></a>
## 4. Architecture, `/brainstorming` trade-offs, and compatibility decisions

### 4.1 Approach trade-off matrix — Solving the React SPA crawlability trap (`SEO-I01`)

| Approach | How it works | Trade-offs | Recommendation |
| :--- | :--- | :--- | :--- |
| **Approach A — Build-Time Static Pre-Rendering inside Existing Vite + React 19 Monorepo** | Add `src/entry-prerender.tsx` + `scripts/prerender-marketing.mjs` invoked after `vite build`. Uses `react-dom/server` `renderToString` to emit `dist/<route>/index.html` with route-specific `<head>`, JSON-LD, and full HTML for every public marketing route. | **Pros:** Keeps single Cloudflare Pages `wrangler pages deploy dist` pipeline; shares `theme.css` / `DESIGN.md` tokens and `domains.ts` with zero duplication; delivers 100% full HTML on HTTP `200` to Googlebot and non-JS AI crawlers (`GPTBot`, `ClaudeBot`, `PerplexityBot`); hydrates cleanly for interactive `/tools/*` and `LandingPage` 3D scenes. **Cons:** SSR entry must guard `window`/`localStorage`/WebGL references during `renderToString` (`WebGLStageGuard` already falls back gracefully). | **Recommended `[Engineering Call — overridable before implementation]`** |
| **Approach B — Separate Astro Static Site on `www.dataspeak.live` + Existing Vite SPA on `app.dataspeak.live`** | Stand up a second frontend project (Astro) solely for marketing/docs/blog while deploying the existing Vite React app strictly to `app.dataspeak.live`. | **Pros:** Ships near-zero JS on text-only marketing pages. **Cons:** Splits CI/CD into two Cloudflare Pages projects, duplicates `theme.css`/fonts/header/footer across Astro and React, and still requires React islands for interactive `/tools/sql-to-erd` (`@xyflow/react`) and `LandingPage.tsx` 3D scenes. | Deferred (revisit only if marketing grows past `100+` content pages) |
| **Approach C — Edge Runtime SSR via Cloudflare Pages Functions (`functions/[[path]].ts`)** | Render React routes dynamically on every request inside a Cloudflare Pages Worker alongside `functions/assets/[[path]].ts`. | **Pros:** Dynamic per-request headers. **Cons:** Adds Worker bundle size/CPU overhead on every hit, complicates immutable/static edge caching (`public/_headers`), and adds runtime failure modes unnecessary for static marketing pages. | Ruled out |

### 4.2 Approach trade-off matrix — Product-led free micro-tools (`SEO-I12`)

| Tool | Execution model | Rationale & security boundary | Recommendation |
| :--- | :--- | :--- | :--- |
| **`/tools/sql-to-erd`** | **100% Client-Side TypeScript DDL Parser** + lazy-loaded `@xyflow/react` + `@dagrejs/dagre` | Parses `CREATE TABLE`, primary keys, column types, inline `REFERENCES`, and `ALTER TABLE ... FOREIGN KEY` directly in the browser. Zero backend calls, `< 50ms` latency, works offline, zero DoS risk, reuses `DatabaseErdPage.tsx` styling tokens. | **`[Engineering Call — overridable before implementation]`** |
| **`/tools/sql-safety-checker`** | **Stateless Public AST Endpoint (`POST /api/public/tools/sql-safety-check`)** wrapping DataSpeakAI's real `sqlglot` engine | Showcases the *exact* production validation logic (`backend/services/sql_engine.py`) instead of a weak JS regex imitation. Hardened with `<= 8,192` char payload cap, `20 req/min/IP` rate limit, **zero database connections or execution** (pure AST parse only), and deterministic sample fallbacks if the API is unreachable. | **`[Engineering Call — overridable before implementation]`** |

### 4.3 Target engineering decisions summary

| Area | Target decision | Why |
| :--- | :--- | :--- |
| **Canonical origin** | Standardize on `https://www.dataspeak.live` as the canonical marketing URL; update `isMarketingHost()` to match both apex and `www.` bidirectionally regardless of whether `VITE_MARKETING_URL` includes `www.`. | Aligns CI, sitemap, canonicals, widget backlink, and GSC verification onto one authoritative host without breaking `dataspeak.live` requests. |
| **JSON-LD schema policy (`/seo` rules)** | Use **JSON-LD only**: `Organization` + `WebSite` + `SoftwareApplication` (with `Offer` tiers) on `/`; `SoftwareApplication` + `Offer` on `/pricing`; `TechArticle` on `/security`; `ItemList` + `BreadcrumbList` on `/alternatives`; `SoftwareApplication` + `BreadcrumbList` on `/alternatives/*` and `/tools/*`; `BlogPosting` + `TechArticle` + `Person` (`sameAs`) on `/blog/:slug`. **Do NOT emit `FAQPage` or `HowTo` JSON-LD** for commercial pages; keep visible HTML Q&A passages instead. | Complies with Google's Aug 2023 `FAQPage` restriction and Sep 2023 `HowTo` deprecation while still winning Passage Indexing and AI citations. |
| **GEO & AI crawler governance** | Serve root `/llms.txt`; allow `Googlebot`, `Bingbot`, `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `PerplexityBot`, `Applebot-Extended` on public routes in `robots.txt`; disallow `/dashboard/`, `/platform/`, `/admin/`, `/login`, `/signup`, `/forgot-password`, `/verify-email`, `/checkout/`, `/api/`; write 134–167 word self-contained answer blocks under question-phrased `H2`/`H3` headings. | AI crawlers do not execute JS, and brand/passage clarity drives citation visibility across Google AI Overviews, ChatGPT Search, and Perplexity. |
| **Content storage** | Store BoFU pages, comparisons, and blog articles as typed TypeScript/MDX-free data modules in `src/app/content/`. Zero DB migrations. | Keeps builds deterministic, reviewable in PRs, fast to pre-render, and free of runtime DB failures. |
| **Bundle isolation** | Build lightweight `MarketingLayout.tsx` using Precision Data Instrument tokens with `0 KB` Three.js, Recharts, or dashboard code; lazy-load `@xyflow/react` + `@dagrejs/dagre` strictly inside `/tools/sql-to-erd`. | Protects `LCP`, `INP`, and `CLS` across every SEO landing page and preserves `UX-2` landing isolation. |

---

<a id="coordination"></a>
## 5. How developers and agents work together

### 5.1 Sources of truth & repo invariants

1. Read [AGENTS.md](../AGENTS.md), [DESIGN.md](../DESIGN.md), [CHANGELOG.md](../CHANGELOG.md), [todo.md](../todo.md), and relevant `.trail/learnings/` entries before editing.
2. Run `trail.cmd ask "<task>" --source` before raw grepping or full-file reads, and run `trail.cmd check` before committing.
3. **Cloudflare Pages rule (Phalwari's learning, 2026-12-15):** Cloudflare Pages `_redirects` does **not** support `404` status codes. Preserve `functions/assets/[[path]].ts` and `public/_headers` when updating edge cache headers for pre-rendered marketing routes.
4. **Widget & landing rule (Phalwari's learning, 2026-12-17):** Always run `npm run build:widget` whenever touching `src/widget/` so `public/widget.js` stays in sync, and never add `transform` or `filter` to `.lx` or `.lx-hero` ancestors in `landing.css` (detaches fixed `.lx-header`).
5. **No silent scope creep:** Creating this pathway doc does not start implementation; each `SEO-*` phase must be mapped into `todo.md` before code changes begin.

### 5.2 Ownership and safe parallel work

| Role | Main ownership | Shared-file rule |
| :--- | :--- | :--- |
| **Release integrator** | Dependency order, `todo.md`, `CHANGELOG.md`, release gates | Serializes edits to `src/app/routes.ts`, `package.json`, `.github/workflows/ci-cd.yml` |
| **Technical SEO & Prerender owner** | `src/app/seo/*`, `src/entry-prerender.tsx`, `scripts/prerender-marketing.mjs`, `index.html`, `public/robots.txt`, `public/llms.txt`, `public/_headers` | Coordinates route table with `MarketingLayout` and `src/app/routes.ts` |
| **Marketing & BoFU Content owner** | `MarketingLayout.tsx`, `/pricing`, `/security`, `/alternatives/*`, `/chat-with-postgresql`, `/sql-and-pdf-chatbot`, `/blog/*`, `src/app/content/*` | Keeps `0 KB` dashboard/Three.js imports in `MarketingLayout` |
| **Micro-Tools owner** | `backend/routers/public_tools.py`, `src/app/utils/ddlToErdParser.ts`, `/tools/sql-safety-checker`, `/tools/sql-to-erd` | Serializes `backend/main.py` router registration with Release integrator |
| **Off-Site Authority & DevOps owner** | `README.md`, `vercel.json`, `docs/seo/*` runbooks, widget backlink (`WidgetApp.tsx`), Cloudflare/GSC/Bing setup | Never commits DNS secrets or API tokens |
| **SEO/GEO QA verifier** | `tests/test_seo_contracts.py`, `src/app/__tests__/seo_head_and_routes.test.tsx`, `/seo` `validate_schema.py`, sign-off report | Validates rendered `dist/` HTML directly (no JS execution assumptions) |

---

<a id="phase-seo-0"></a>
## 6. `SEO-R1` / Phase `SEO-0` — Baseline SEO/GEO audit probes, `public/` hygiene, and canonical domain alignment

**Outcome:** Automated SEO/GEO contract tests lock in every gap before fixes land, internal dev files are removed from `public/`, and canonical `www.dataspeak.live` handling is aligned across code and CI.

### Milestone `SEO-0.1` — Baseline probes, `public/` cleanup & domain alignment

<a id="seo-01-a"></a>
#### Sprint `SEO-0.1-A` — Automated SEO/GEO contract test suite

**Owner:** SEO/GEO QA verifier.  
**Dependencies:** None.  
**Issues:** `SEO-I01`, `SEO-I02`, `SEO-I03`, `SEO-I04`, `SEO-I06`, `SEO-I07`, `SEO-I14`.  
**Targets:** `tests/test_seo_contracts.py`, `src/app/__tests__/seo_head_and_routes.test.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-0.1-A-T01` | Add `tests/test_seo_contracts.py` verifying `public/` contains zero dev/demo leaks, `robots.txt` allows required AI search crawlers & blocks private routes, `llms.txt` exists, `sitemap.xml` uses `https://www.dataspeak.live`, and `public/widget.js` links to `https://www.dataspeak.live` (not `https://dataspeak.ai`) | Offline Pytest SEO/GEO contract suite |
| `SEO-0.1-A-T02` | Add HTML/JSON-LD contract assertions checking built `dist/<route>/index.html` files for unique `<title>` (50–60 chars), `<meta name="description">` (140–160 chars), single `<h1>`, canonical `<link>`, OG/Twitter tags, valid JSON-LD, and **zero** `HowTo` or commercial `FAQPage` `@type` entries | Reproducible prerender & schema gate |
| `SEO-0.1-A-T03` | Add `src/app/__tests__/seo_head_and_routes.test.tsx` verifying `domains.ts` bidirectional apex/`www` matching and route meta registry completeness (no duplicate titles/descriptions/canonicals) | Vitest SEO metadata & domain suite |

**Acceptance:** Contract probes run offline in `< 5s` and clearly reproduce the baseline `SEO-I01`–`SEO-I07` gaps prior to `SEO-1` fixes.

<a id="seo-01-b"></a>
#### Sprint `SEO-0.1-B` — `public/` hygiene & canonical hostname normalization

**Owner:** Off-Site Authority & DevOps owner.  
**Dependencies:** `SEO-0.1-A`.  
**Issues:** `SEO-I05`, `SEO-I06`.  
**Targets:** `public/`, `docs/`, `src/app/config/domains.ts`, `.env.example`, `.github/workflows/ci-cd.yml`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-0.1-B-T01` | Relocate `public/CSV_ANALYTICS_UNIT_TESTING.md`, `public/dashboards-5-domains.html`, and `public/external-website-demo.html` out of `public/` into `docs/` (updating any internal references found via `trail.cmd grep`) | Clean `public/` containing only production assets |
| `SEO-0.1-B-T02` | Update `isMarketingHost()` in `src/app/config/domains.ts` to normalize both `target` and `current` by stripping a leading `www.` before comparison, so both `dataspeak.live` and `www.dataspeak.live` match regardless of `VITE_MARKETING_URL` format | Bidirectional apex/`www` host matching |
| `SEO-0.1-B-T03` | Standardize default `VITE_MARKETING_URL` to `https://www.dataspeak.live` in `.env.example` and `.github/workflows/ci-cd.yml` (`deploy-frontend`) | Consistent canonical host across CI & local docs |

**Acceptance:** Zero dev/demo markdown or HTML files remain in `public/`; `isMarketingHost()` unit tests pass for both apex and `www.` inputs in both config modes.

---

<a id="phase-seo-1"></a>
## 7. `SEO-R1` / Phase `SEO-1` — Build-time SPA pre-rendering, metadata, JSON-LD schema, crawl/GEO files, and widget backlink

**Horizon:** Days 1–3.  
**Outcome:** Every public route delivers complete, crawlable HTML + valid JSON-LD on initial HTTP `200`; `robots.txt`, `sitemap.xml`, and `llms.txt` are live; widget embeds generate permanent backlinks to `https://www.dataspeak.live`.

### Milestone `SEO-1.1` — Route metadata, JSON-LD & static HTML pre-renderer

<a id="seo-11-a"></a>
#### Sprint `SEO-1.1-A` — `<SeoHead />`, metadata registry, JSON-LD builders & base `index.html`

**Owner:** Technical SEO & Prerender owner.  
**Dependencies:** `SEO-0.1-B`.  
**Issues:** `SEO-I01`, `SEO-I02`, `SEO-I07`.  
**Targets:** `index.html`, `public/og/default.png`, `src/app/seo/routeMeta.ts`, `src/app/seo/schemaBuilders.ts`, `src/app/seo/SeoHead.tsx`, `src/app/pages/LandingPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-1.1-A-T01` | Create `src/app/seo/routeMeta.ts` exporting `CANONICAL_ORIGIN = "https://www.dataspeak.live"` and typed metadata entries (`title`, `description`, `canonicalPath`, `ogImage`, `indexable`, `priority`, `changefreq`, `lastmod`) for all public routes | Single source of truth for route meta & sitemap |
| `SEO-1.1-A-T02` | Create `src/app/seo/schemaBuilders.ts` emitting valid JSON-LD (`Organization`, `WebSite`, `SoftwareApplication` with `Offer` tiers, `BreadcrumbList`, `ItemList`, `BlogPosting`/`TechArticle` with `Person` `sameAs`). Explicitly exclude `FAQPage` and `HowTo` | `/seo`-compliant JSON-LD generator |
| `SEO-1.1-A-T03` | Create `<SeoHead />` (`src/app/seo/SeoHead.tsx`) updating `document.title`, meta description, canonical, OpenGraph, Twitter Card, robots directive, and JSON-LD `<script type="application/ld+json">` on client navigation | Runtime SPA head synchronization |
| `SEO-1.1-A-T04` | Enrich base `index.html` with fallback homepage title (50–60 chars), meta description (140–160 chars), canonical, OG/Twitter tags, and `1200×630` `public/og/default.png`; wire `<SeoHead />` into `LandingPage.tsx` and ensure widget copy states `< 30 KB gzipped` (not `< 32 KB` raw) | Crawlable baseline `index.html` + OG social card |

**Acceptance:** Homepage `index.html` passes `validate_schema.py` with zero errors; no commercial `FAQPage` or deprecated `HowTo` schema exists anywhere.

<a id="seo-11-b"></a>
#### Sprint `SEO-1.1-B` — Build-time pre-render pipeline (`renderToString`) & edge cache rules

**Owner:** Technical SEO & Prerender owner.  
**Dependencies:** `SEO-1.1-A`.  
**Issues:** `SEO-I01`, `SEO-I02`.  
**Targets:** `src/entry-prerender.tsx`, `scripts/prerender-marketing.mjs`, `package.json`, `public/_headers`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-1.1-B-T01` | Create SSR-safe `src/entry-prerender.tsx` rendering public routes via `react-dom/server` `StaticRouter`/`renderToString` while guarding browser-only APIs (`window`, `localStorage`, WebGL) so `LandingPage` renders its clean fallback HTML and all marketing routes emit full semantic `<h1>`/`<h2>`/copy | SSR-safe React prerender entry |
| `SEO-1.1-B-T02` | Create `scripts/prerender-marketing.mjs` wired into `npm run build` (`vite build && node scripts/prerender-marketing.mjs`) writing `dist/<route>/index.html` with injected `<head>` tags and JSON-LD for every indexable route, plus `<meta name="robots" content="noindex, nofollow" />` on auth shell fallbacks (`/login`, `/signup`, `/forgot-password`, `/verify-email`) | Static pre-rendered HTML for all public URLs |
| `SEO-1.1-B-T03` | Update `public/_headers` (preserving `no-cache` on `/` & `/index.html`, `immutable` on `/assets/*`, and `functions/assets/[[path]].ts`) to add `Cache-Control: public, max-age=0, must-revalidate` and security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`) on pre-rendered marketing routes | Safe Cloudflare Pages edge caching for SSG routes |

**Acceptance:** Running `curl` (zero JS) against locally served `dist/` returns full `<h1>`, copy, unique `<title>`, canonical link, and JSON-LD for every public route; `/dashboard/*` continues to work via SPA fallback.

### Milestone `SEO-1.2` — `robots.txt`, `sitemap.xml`, `llms.txt`, widget backlink & CI smoke gates

<a id="seo-12-a"></a>
#### Sprint `SEO-1.2-A` — Crawl governance (`robots.txt`), dynamic `sitemap.xml` & GEO `/llms.txt`

**Owner:** Technical SEO & Prerender owner.  
**Dependencies:** `SEO-1.1-B`.  
**Issues:** `SEO-I03`, `SEO-I08`.  
**Targets:** `public/robots.txt`, `public/llms.txt`, `scripts/prerender-marketing.mjs`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-1.2-A-T01` | Create `public/robots.txt` explicitly allowing `Googlebot`, `Bingbot`, `GPTBot`, `OAI-SearchBot`, `ChatGPT-User`, `ClaudeBot`, `PerplexityBot`, and `Applebot-Extended` on public routes; disallowing `/dashboard/`, `/platform/`, `/admin/`, `/login`, `/signup`, `/forgot-password`, `/verify-email`, `/checkout/`, `/api/`; referencing `Sitemap: https://www.dataspeak.live/sitemap.xml` | Production `robots.txt` with AI search allow-rules |
| `SEO-1.2-A-T02` | Extend `scripts/prerender-marketing.mjs` to emit `dist/sitemap.xml` automatically from `routeMeta.ts` using canonical `https://www.dataspeak.live/...` URLs and `<lastmod>` dates (excluding `noindex` routes) | Auto-generated, zero-drift `sitemap.xml` |
| `SEO-1.2-A-T03` | Create `public/llms.txt` following the `/seo` `seo-geo` specification: brand summary, core capabilities (`NL-to-SQL`, `Hybrid RAG`, `sqlglot` safety, widget), canonical links to `/pricing`, `/security`, `/alternatives/*`, `/tools/*`, `/blog/*`, and key verifiable facts | Valid root `/llms.txt` for LLM discovery |

**Acceptance:** `dist/robots.txt`, `dist/sitemap.xml`, and `dist/llms.txt` are generated on every build and pass `tests/test_seo_contracts.py`.

<a id="seo-12-b"></a>
#### Sprint `SEO-1.2-B` — Widget footer backlink fix, CI build ordering & live SEO smoke check

**Owner:** Off-Site Authority & DevOps owner.  
**Dependencies:** `SEO-1.2-A`.  
**Issues:** `SEO-I04`.  
**Targets:** `src/widget/ui/WidgetApp.tsx`, `public/widget.js`, `.github/workflows/ci-cd.yml`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-1.2-B-T01` | Update `"Powered by DataSpeakAI"` link in `src/widget/ui/WidgetApp.tsx:757` from `https://dataspeak.ai` to `https://www.dataspeak.live` (keeping `rel="noopener noreferrer"` and paid-plan `can_remove_branding` logic untouched) | Corrected permanent widget backlink source |
| `SEO-1.2-B-T02` | Run `npm run build:widget` to sync `public/widget.js` and swap `.github/workflows/ci-cd.yml:310-311` so `npm run build:widget` runs **before** `npm run build` | In-sync `dist/widget.js` and `public/widget.js` |
| `SEO-1.2-B-T03` | Extend the post-deploy Cloudflare Pages smoke check in `.github/workflows/ci-cd.yml` to verify `https://www.dataspeak.live/` returns pre-rendered `<h1>` + canonical link, and `HTTP 200` on `/robots.txt`, `/sitemap.xml`, and `/llms.txt` | Automated live SEO deployment gate |

**Acceptance:** `trail.cmd grep "dataspeak.ai"` shows zero remaining widget backlink references; `public/widget.js` contains `https://www.dataspeak.live`; widget unit tests pass.

---

<a id="phase-seo-2"></a>
## 8. `SEO-R1` / Phase `SEO-2` — Off-site domain authority, canonical redirects, Search Console, and GitHub repository SEO

**Horizon:** Week 1.  
**Outcome:** Clean 10–15 domain-authority seed backlinks, Search Console & Bing Webmaster Tools verified, apex/`www` & legacy Vercel redirects enforced, and GitHub repository optimized for developer search discovery.

### Milestone `SEO-2.1` — GitHub repository SEO (`seo-github`) & off-site execution runbooks

<a id="seo-21-a"></a>
#### Sprint `SEO-2.1-A` — GitHub SEO, Vercel `noindex` safeguard & DNS/GSC runbook

**Owner:** Off-Site Authority & DevOps owner.  
**Dependencies:** `SEO-1.2-B`.  
**Issues:** `SEO-I05`, `SEO-I09`.  
**Targets:** `README.md`, `vercel.json`, `docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-2.1-A-T01` | Optimize `README.md` per `/seo` `seo-github`: keyword-rich summary (`NL-to-SQL`, `Hybrid RAG`, `sqlglot`, `PostgreSQL`, `Embeddable Chatbot Widget`), canonical `https://www.dataspeak.live` links (removing stale `dataspeak-ai.vercel.app` references), architecture badges, feature comparison table, and documented GitHub repo About URL + 12 discovery topics (`nl-to-sql`, `rag`, `hybrid-search`, `business-intelligence`, `sqlglot`, `conversational-ai`, `fastapi`, `react`, `postgresql`, `erd`, `chatbot-widget`, `analytics`) | Optimized `README.md` + GitHub About/Topics checklist |
| `SEO-2.1-A-T02` | Add defense-in-depth `X-Robots-Tag: noindex, nofollow` header rule for all routes in `vercel.json` (keeping `"deploymentEnabled": false`) in case legacy `dataspeak-ai.vercel.app` is ever re-enabled | Zero duplicate-index risk on legacy Vercel host |
| `SEO-2.1-A-T03` | Author `docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md` with exact Cloudflare Single/Bulk Redirect rules (`dataspeak.live/*` → `301 https://www.dataspeak.live/$1`), Google Search Console DNS TXT verification + `sitemap.xml` submission steps, and Bing Webmaster Tools + IndexNow key instructions | Operator-ready DNS/GSC/Bing verification runbook |

**Acceptance:** Zero stale `dataspeak-ai.vercel.app` brand links remain in `README.md`; `vercel.json` validates as JSON; runbook includes verifiable `curl -I` checks for `301` redirect behavior.

<a id="seo-21-b"></a>
#### Sprint `SEO-2.1-B` — Directory, AI launchpad & social profile seeding kit

**Owner:** Off-Site Authority & DevOps owner.  
**Dependencies:** `SEO-2.1-A`.  
**Issues:** `SEO-I09`.  
**Targets:** `docs/seo/DIRECTORY_AND_LAUNCH_KIT.md`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-2.1-B-T01` | Create `docs/seo/DIRECTORY_AND_LAUNCH_KIT.md` with unified brand copy (60-char tagline, 160-char summary, 400-word description), exact feature tags (`NL-to-SQL`, `Hybrid RAG`, `Embeddable Widget`, `Read-Only SQL Safety`), competitor tags (Julius AI, Chatbase, Draxlr, BlazeSQL), and screenshot/demo-video checklist | Consistent NAP/brand messaging kit |
| `SEO-2.1-B-T02` | Include structured submission tracker table for **Directories** (AlternativeTo, SaaSHub, G2), **Launchpads** (Product Hunt, Peerlist, BetaList, MicroLaunch, There's An AI For That, Toolify), and **Brand Profiles** (GitHub About, LinkedIn Company Page, X/Twitter, YouTube demo description — noting YouTube/Reddit mentions correlate `~3×` higher with AI citations than backlinks alone) | Tracked 10–15 backlink & entity-seeding plan |

**Acceptance:** Every platform named in Report §3 has ready-to-submit copy, canonical `https://www.dataspeak.live` links, and status tracking columns.

---

<a id="phase-seo-3"></a>
## 9. `SEO-R2` / Phase `SEO-3` — High-intent bottom-of-funnel content, pricing, and security architecture pages

**Horizon:** Weeks 2–4.  
**Outcome:** All 6 report-specified BoFU pages plus `/pricing` and `/alternatives` hub are live, pre-rendered, internally linked, and written to `/seo` `seo-competitor-pages` + GEO citability standards.

### Milestone `SEO-3.1` — Shared `MarketingLayout`, `/pricing`, `/security`, and `/alternatives` hub

<a id="seo-31-a"></a>
#### Sprint `SEO-3.1-A` — `MarketingLayout`, `/pricing`, and `/security` architecture page

**Owner:** Marketing & BoFU Content owner.  
**Dependencies:** `SEO-1.2-B`.  
**Issues:** `SEO-I07`, `SEO-I08`, `SEO-I10`.  
**Targets:** `src/app/components/marketing/MarketingLayout.tsx`, `src/app/pages/marketing/PricingMarketingPage.tsx`, `src/app/pages/marketing/SecurityMarketingPage.tsx`, `src/app/routes.ts`, `src/app/seo/routeMeta.ts`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-3.1-A-T01` | Build lightweight `MarketingLayout.tsx` using Precision Data Instrument tokens (`IBM Plex Sans`, `JetBrains Mono`, light/dark compatible), top nav (Platform, Pricing, Security, Compare, Free Tools, Blog, Sign In / Start Free via `getAppHref()`), breadcrumb bar, and footer internal-link hub (`0 KB` Three.js/Recharts/dashboard imports) | Reusable SEO-optimized marketing shell |
| `SEO-3.1-A-T02` | Build `/pricing` (`PricingMarketingPage.tsx`) featuring transparent Free / Pro / Enterprise tier table (synced to `billing_service.py` plan facts), `SoftwareApplication` + `Offer` JSON-LD, 134–167 word HTML Q&A passages (**no** `FAQPage` JSON-LD), and Free-tier CTA | Pre-rendered `/pricing` conversion page |
| `SEO-3.1-A-T03` | Build `/security` (`SecurityMarketingPage.tsx`) targeting *"Read-only AI SQL security architecture"*: `sqlglot` AST write-blocking, multi-tenant isolation, Fernet credential encryption, origin-checked HMAC widget sessions, fail-closed citation grounding, and `TechArticle` + `BreadcrumbList` JSON-LD | Pre-rendered `/security` trust page |

**Acceptance:** `/pricing` and `/security` pre-render cleanly into `dist/`, emit valid JSON-LD with zero `FAQPage` schema, and import `0 KB` of Three.js or dashboard bundles.

<a id="seo-31-b"></a>
#### Sprint `SEO-3.1-B` — `/alternatives` hub & 3 competitor comparison pages

**Owner:** Marketing & BoFU Content owner.  
**Dependencies:** `SEO-3.1-A`.  
**Issues:** `SEO-I08`, `SEO-I11`.  
**Targets:** `src/app/components/marketing/ComparisonPageTemplate.tsx`, `src/app/content/comparisons/`, `src/app/pages/marketing/AlternativesHubPage.tsx`, `src/app/pages/marketing/ComparisonPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-3.1-B-T01` | Build `ComparisonPageTemplate.tsx` enforcing `/seo` `seo-competitor-pages` layout: above-fold summary verdict + Free-tier CTA, structured feature/pricing matrix table, *"Pricing & features verified as of [Month Year]"* disclaimer, balanced competitor strengths (nominative fair use), affiliation disclosure, 134–167 word GEO Q&A passages, related-comparisons links, and post-table/footer CTAs | Reusable, trustworthy comparison template |
| `SEO-3.1-B-T02` | Build `/alternatives` hub (`AlternativesHubPage.tsx`) indexing all comparison pages with `ItemList` + `BreadcrumbList` JSON-LD | Internal linking hub for comparison cluster |
| `SEO-3.1-B-T03` | Author typed content (`>= 1,500` words each) for `/alternatives/julius-ai` (*"Julius AI alternative for small teams"* — multi-tenant team access, PDF RAG, flat pricing vs. Business tier jump) and `/alternatives/chatbase` (*"Chatbase alternative with SQL database"* — live PostgreSQL/MySQL + Hybrid RAG vs. document-only widget) | 2 high-intent BoFU comparison pages |
| `SEO-3.1-B-T04` | Author typed content (`>= 1,500` words) for `/alternatives/draxlr-blazesql` (*"BlazeSQL / Draxlr alternative with RAG"* — structured SQL analytics + unstructured PDF/DOCX knowledge base in one workspace) | Complete initial 3-competitor cluster |

**Acceptance:** All 4 URLs (`/alternatives`, `/alternatives/julius-ai`, `/alternatives/chatbase`, `/alternatives/draxlr-blazesql`) pre-render full `>= 1,500`-word comparison content, pass `validate_schema.py`, and include verified date stamps.

### Milestone `SEO-3.2` — Database & Hybrid RAG use-case landing pages

<a id="seo-32-a"></a>
#### Sprint `SEO-3.2-A` — `/chat-with-postgresql`, `/sql-and-pdf-chatbot` & cross-site internal linking

**Owner:** Marketing & BoFU Content owner.  
**Dependencies:** `SEO-3.1-B`.  
**Issues:** `SEO-I11`.  
**Targets:** `src/app/pages/marketing/UseCasePage.tsx`, `src/app/content/useCases.ts`, `src/app/pages/LandingPage.tsx`, `src/app/seo/routeMeta.ts`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-3.2-A-T01` | Publish `/chat-with-postgresql` targeting *"AI SQL copilot for PostgreSQL & MySQL"* (`sqlglot` AST validation, automatic schema introspection, instant charts, governed joins, 134–167 word GEO answer blocks) | Pre-rendered database use-case page |
| `SEO-3.2-A-T02` | Publish `/sql-and-pdf-chatbot` targeting *"Query SQL database and PDFs with AI"* (unified structured BI + Hybrid FAISS/BM25/Cross-Encoder RAG with verifiable citations) | Pre-rendered hybrid RAG use-case page |
| `SEO-3.2-A-T03` | Update `LandingPage.tsx` footer navigation to link to `/pricing`, `/security`, `/alternatives`, `/chat-with-postgresql`, `/sql-and-pdf-chatbot`, `/tools`, and `/blog` (keeping `.lx` layout and header untouched) | Complete internal link graph from homepage |

**Acceptance:** Zero orphan marketing pages exist; all 9 `SEO-R1`/`SEO-R2` public routes appear in `dist/sitemap.xml` and `public/llms.txt`.

---

<a id="phase-seo-4"></a>
## 10. `SEO-R3` / Phase `SEO-4` — Product-led SEO & free developer micro-tools

**Horizon:** Month 2.  
**Outcome:** Two interactive, no-signup utility tools repurposed directly from existing DataSpeakAI modules earn organic developer backlinks (Reddit, Hacker News, engineering newsletters) and funnel high-intent users into the Free tier.

### Milestone `SEO-4.1` — `/tools` hub, Free SQL Read-Only Safety Checker & Free SQL-to-ERD Visualizer

<a id="seo-41-a"></a>
#### Sprint `SEO-4.1-A` — Stateless `sqlglot` AST safety API & `/tools/sql-safety-checker`

**Owner:** Micro-Tools owner.  
**Dependencies:** `SEO-3.1-A`.  
**Issues:** `SEO-I12`.  
**Targets:** `backend/routers/public_tools.py`, `backend/main.py`, `tests/test_public_sql_safety_tool.py`, `src/app/pages/marketing/ToolsHubPage.tsx`, `src/app/pages/marketing/SqlSafetyCheckerPage.tsx`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-4.1-A-T01` | Create `backend/routers/public_tools.py` exposing `POST /api/public/tools/sql-safety-check` (`dialect` in `postgres`/`mysql`/`sqlite`, `<= 8,192` char payload cap, `20 req/min/IP` rate limit, **zero DB connections/execution**). Parse via `sqlglot` and reuse read-only rules from `backend/services/sql_engine.py`, returning `is_read_only`, `statement_types`, `referenced_tables`, `blocked_reasons`, and `warnings` (e.g. missing `LIMIT`, `SELECT *`, multi-statement, comment-injection patterns) | Hardened, stateless AST validation API |
| `SEO-4.1-A-T02` | Register `public_tools` router in `backend/main.py` and add `tests/test_public_sql_safety_tool.py` covering safe `SELECT`, blocked `DROP`/`DELETE`/`INSERT`, stacked multi-statements, malformed SQL fail-closed, `> 8,192` char `413`/`422`, and `429` rate limit enforcement | Full security & regression test coverage |
| `SEO-4.1-A-T03` | Build `/tools` hub (`ToolsHubPage.tsx`) and `/tools/sql-safety-checker` UI with one-click safe/unsafe SQL examples, dialect selector, structured AST risk report card, `SoftwareApplication` + `BreadcrumbList` JSON-LD, 134–167 word educational GEO passages, and CTA: *"Connect your PostgreSQL or MySQL database safely with DataSpeakAI."* | Interactive no-signup SQL Safety Checker |

**Acceptance:** Anonymous users inspect queries in `< 300ms`; zero database connections are created; `429` triggers deterministically past `20 req/min/IP`.

<a id="seo-41-b"></a>
#### Sprint `SEO-4.1-B` — Client-side DDL parser & `/tools/sql-to-erd` visualizer

**Owner:** Micro-Tools owner.  
**Dependencies:** `SEO-4.1-A`.  
**Issues:** `SEO-I12`.  
**Targets:** `src/app/utils/ddlToErdParser.ts`, `src/app/utils/__tests__/ddlToErdParser.test.ts`, `src/app/pages/marketing/SqlToErdToolPage.tsx`, `src/app/routes.ts`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-4.1-B-T01` | Implement pure TypeScript `src/app/utils/ddlToErdParser.ts` parsing `CREATE TABLE` blocks, column types, `PRIMARY KEY`, `NOT NULL`, `UNIQUE`, inline `REFERENCES`, and `ALTER TABLE ... ADD CONSTRAINT ... FOREIGN KEY` across PostgreSQL/MySQL/SQLite DDL syntax (handling quoted identifiers & comments) | Offline-capable DDL→graph parser + Vitest suite |
| `SEO-4.1-B-T02` | Build `/tools/sql-to-erd` (`SqlToErdToolPage.tsx`) lazy-loading `@xyflow/react` + `@dagrejs/dagre` (reusing node styling tokens from `DatabaseErdPage.tsx`) with 3 sample schemas (SaaS Billing, E-Commerce, Healthcare), auto-layout toggle, PNG export, and zero backend dependency | Interactive no-signup SQL-to-ERD tool |
| `SEO-4.1-B-T03` | Add `SoftwareApplication` + `BreadcrumbList` JSON-LD, 134–167 word educational GEO passages, and CTA: *"Chat with this database in plain English using DataSpeakAI."* Register `/tools`, `/tools/sql-safety-checker`, and `/tools/sql-to-erd` in `routeMeta.ts`, `sitemap.xml`, and `llms.txt` | Indexable tool page funneling into Free tier |

**Acceptance:** Pasting a 10-table `CREATE TABLE` dump renders a clean, draggable ERD in `< 100ms` with zero network calls; `@xyflow/react` stays excluded from the landing page and main marketing chunks.

---

<a id="phase-seo-5"></a>
## 11. `SEO-R3` / Phase `SEO-5` — Engineering content engine, syndication, and 90-day iteration loop

**Horizon:** Months 2–3.  
**Outcome:** Deep, code-grounded engineering authority across Conversational BI and Hybrid RAG, syndicated canonically to developer networks, with a disciplined bi-weekly GSC/GEO optimization loop.

### Milestone `SEO-5.1` — Engineering blog engine (`/blog`), RSS feed & 4 deep-dive articles

<a id="seo-51-a"></a>
#### Sprint `SEO-5.1-A` — Typed `/blog` engine, `/rss.xml` & canonical syndication exporter

**Owner:** Marketing & BoFU Content owner.  
**Dependencies:** `SEO-3.1-A`.  
**Issues:** `SEO-I13`.  
**Targets:** `src/app/content/blog/`, `src/app/pages/marketing/BlogIndexPage.tsx`, `src/app/pages/marketing/BlogArticlePage.tsx`, `scripts/prerender-marketing.mjs`, `scripts/export-syndication.mjs`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-5.1-A-T01` | Create typed blog registry (`src/app/content/blog/index.ts`), `/blog` index page, and `/blog/:slug` article page with `BlogPosting` + `TechArticle` + `Person` author (`sameAs`) JSON-LD, published/updated dates, reading time, auto TOC, syntax-styled code blocks, and contextual internal links to `/security`, `/alternatives/*`, and `/tools/*` | Pre-rendered engineering blog architecture |
| `SEO-5.1-A-T02` | Extend `scripts/prerender-marketing.mjs` to emit `dist/rss.xml` and include every `/blog/:slug` entry in `dist/sitemap.xml` and `public/llms.txt` | Valid RSS 2.0 feed + sitemap sync |
| `SEO-5.1-A-T03` | Create `scripts/export-syndication.mjs` outputting Dev.to, Hashnode, and Medium markdown drafts containing `canonical_url: https://www.dataspeak.live/blog/<slug>` frontmatter and 48–72h post-indexing syndication checklist | One-command canonical cross-posting workflow |

**Acceptance:** Every blog article pre-renders full text, headings, code blocks, author attribution, and valid `BlogPosting` JSON-LD without JS.

<a id="seo-51-b"></a>
#### Sprint `SEO-5.1-B` — Author 4 authentic, codebase-grounded engineering deep-dives

**Owner:** Marketing & BoFU Content owner (+ engineering reviewers).  
**Dependencies:** `SEO-5.1-A`.  
**Issues:** `SEO-I07`, `SEO-I08`, `SEO-I13`.  
**Targets:** `src/app/content/blog/posts/`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-5.1-B-T01` | Write *"Stopping SQL Injection & Destructive Queries in AI Text-to-SQL Using `sqlglot` AST Validation"* grounded in `backend/services/sql_engine.py`, linking directly to `/tools/sql-safety-checker` and `/security` | Deep-dive #1 + syndication export |
| `SEO-5.1-B-T02` | Write *"Building Hybrid FAISS + BM25 RAG with Reciprocal Rank Fusion and Cross-Encoder Reranking"* grounded in DataSpeakAI's retrieval pipeline, linking to `/sql-and-pdf-chatbot` | Deep-dive #2 + syndication export |
| `SEO-5.1-B-T03` | Write *"Designing an Ultra-Lightweight (<30 KB Gzipped) Embeddable AI Chatbot Widget with Strict Origin Allowlisting"* grounded in `src/widget/ui/WidgetApp.tsx` and HMAC preview/session architecture, linking to `/alternatives/chatbase` | Deep-dive #3 + syndication export |
| `SEO-5.1-B-T04` | Write *"Fail-Closed Citation Grounding: How to Verify AI Claims Against Source Documents & SQL Rows"* grounded in DataSpeakAI's grounding checks, linking to `/security` and `/chat-with-postgresql` | Deep-dive #4 + syndication export |

**Acceptance:** Each article includes real architectural trade-offs, verified code references, 134–167 word self-contained GEO answer blocks, and zero fabricated benchmarks.

### Milestone `SEO-5.2` — Full `/seo` verification scorecard & 90-day GSC/GEO iteration loop

<a id="seo-52-a"></a>
#### Sprint `SEO-5.2-A` — Deterministic `/seo` audit, CWV check & bi-weekly iteration playbook

**Owner:** SEO/GEO QA verifier.  
**Dependencies:** `SEO-4.1-B`, `SEO-5.1-B`.  
**Issues:** `SEO-I14`.  
**Targets:** `docs/reports/seo_organic_growth_signoff.md`.

| Task | Ordered implementation step | Required output |
| :--- | :--- | :--- |
| `SEO-5.2-A-T01` | Run `validate_schema.py`, `tests/test_seo_contracts.py`, and frontend bundle audit across all pre-rendered `dist/` routes (`0 KB` Three.js/dashboard bleed on non-landing marketing routes; CWV thresholds `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1`) | Verified technical, schema & CWV evidence |
| `SEO-5.2-A-T02` | Document the bi-weekly Google Search Console & AI-citation review loop in `docs/reports/seo_organic_growth_signoff.md` covering Days 1–14 (indexing & coverage), Days 15–45 (impressions & low-CTR title/meta testing), and Days 46–90 (positions 8–25 query expansion via targeted HTML Q&A sections and internal link hub tuning) | Operational 90-day iteration playbook |
| `SEO-5.2-A-T03` | Record final weighted `/seo` audit scorecard (target `>= 90/100`) and run `trail.cmd check` | `SEO-R3` release sign-off report |

**Acceptance:** Weighted `/seo` score `>= 90/100`, all `SEO-0`–`SEO-5` gates green, and sign-off report published.

---

<a id="interfaces"></a>
## 12. Public routes, API interfaces, and schema/migration register

| Interface / Artifact | Change | Purpose |
| :--- | :--- | :--- |
| `/` (`LandingPage.tsx`) | Enhanced (`<SeoHead />`, pre-rendered) | Homepage with `Organization`, `WebSite`, `SoftwareApplication` JSON-LD |
| `/pricing` | New public route (pre-rendered) | Tier matrix with `SoftwareApplication` + `Offer` JSON-LD |
| `/security` | New public route (pre-rendered) | Read-only `sqlglot` AST security architecture (`TechArticle`) |
| `/alternatives` | New hub route (pre-rendered) | Comparison index (`ItemList` + `BreadcrumbList`) |
| `/alternatives/julius-ai`, `/chatbase`, `/draxlr-blazesql` | New BoFU routes (pre-rendered) | `>= 1,500`-word evidence-backed competitor comparisons |
| `/chat-with-postgresql`, `/sql-and-pdf-chatbot` | New use-case routes (pre-rendered) | High-intent database & Hybrid RAG landing pages |
| `/tools`, `/tools/sql-safety-checker`, `/tools/sql-to-erd` | New micro-tool routes (pre-rendered) | Free no-signup developer tools driving backlinks & signups |
| `/blog`, `/blog/:slug` (4 posts) | New content routes (pre-rendered) | Code-grounded engineering articles (`BlogPosting`/`TechArticle`) |
| `/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/rss.xml`, `/og/default.png` | New static artifacts | Crawl/GEO governance, indexing, syndication & social previews |
| `POST /api/public/tools/sql-safety-check` | New stateless API endpoint | Pure `sqlglot` AST safety check (`<= 8,192` chars, `20 req/min/IP`, `0` DB connections) |
| `src/widget/ui/WidgetApp.tsx` + `public/widget.js` | Modified link | `"Powered by DataSpeakAI"` → `https://www.dataspeak.live` |
| **Database / Alembic migrations** | **None (`0` migrations)** | Alembic head remains `032_billing_sandbox_and_walkthrough` |

---

<a id="verification"></a>
## 13. Verification, `/seo` scorecard, quantitative release gates, rollout, and rollback

### 13.1 Quantitative acceptance matrix & `/seo` weighted scorecard

Weighted `/seo` scoring target: **`>= 90 / 100`** (`Technical SEO 25%` · `Content Quality 20%` · `On-Page SEO 15%` · `Schema / Structured Data 15%` · `Performance (CWV) 10%` · `Image Optimization 10%` · `AI Search Readiness (GEO) 5%`).

| Gate | Target metric | Verification method |
| :--- | :--- | :--- |
| **Crawlability (`SEO-1`)** | `100%` of public routes pre-render non-empty `<h1>` & body text in `dist/<route>/index.html` without JS execution | `tests/test_seo_contracts.py` + `curl` on local `dist/` |
| **On-Page & Schema (`SEO-1`, `SEO-3`)** | `100%` unique `<title>` (50–60 chars) & description (140–160 chars); `0` JSON-LD syntax errors; `0` commercial `FAQPage` or `HowTo` schemas | `validate_schema.py` + `seo_head_and_routes.test.tsx` |
| **Core Web Vitals (`SEO-1`, `SEO-3`, `SEO-4`)** | `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1`; `0 KB` Three.js/dashboard bleed into `MarketingLayout` | `dist/assets/*.js` scan + PageSpeed Insights post-deploy |
| **GEO Readiness (`SEO-1`, `SEO-3`, `SEO-5`)** | Valid `/llms.txt`; AI search bots (`GPTBot`, `OAI-SearchBot`, `ClaudeBot`, `PerplexityBot`) allowed in `robots.txt`; `134–167` word answer blocks on every pillar page | `tests/test_seo_contracts.py` + manual passage audit |
| **Micro-Tool Security (`SEO-4`)** | `429` enforced past `20 req/min/IP`; `413`/`422` above `8,192` chars; `0` DB connections opened; malformed SQL fails closed | `tests/test_public_sql_safety_tool.py` |
| **Widget Sync (`SEO-1`)** | `public/widget.js` and `dist/widget.js` both point to `https://www.dataspeak.live`; `0` `https://dataspeak.ai` widget backlinks | `trail.cmd grep "dataspeak.ai"` + `tests/test_seo_contracts.py` |

### 13.2 Verification commands

```powershell
# Frontend widget sync, typecheck, tests & production build (includes prerender + sitemap + rss)
npm run build:widget
npm run typecheck
npm test
npm run build

# Backend SEO contract tests & stateless SQL safety tool tests
pytest tests/test_seo_contracts.py tests/test_public_sql_safety_tool.py

# /seo schema validation & Trail team-memory check
python C:\Users\Umer\.gemini\config\skills\seo\scripts\validate_schema.py dist/index.html
trail.cmd check
```

### 13.3 Rollout & rollback

1. Deploy `backend` first when releasing `SEO-4` (`POST /api/public/tools/sql-safety-check`); `SEO-0`–`SEO-3` and `SEO-5` require zero backend deployments or DB migrations.
2. Deploy `dist/` to Cloudflare Pages via GitHub Actions (`deploy-frontend`), running `npm run build:widget` before `npm run build`, followed by the extended live SEO smoke check on `https://www.dataspeak.live`.
3. Complete operator steps in `docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md` (Cloudflare `301` redirect, GSC DNS TXT, Bing Webmaster Tools, GitHub About/Topics) and `docs/seo/DIRECTORY_AND_LAUNCH_KIT.md`.
4. **Rollback:** Because all changes are additive public routes with zero database migrations, revert Cloudflare Pages instantaneously via `wrangler pages deployment rollback` if any prerender or layout issue appears. `/tools/sql-safety-checker` gracefully displays sample AST reports if the public endpoint is temporarily disabled or unreachable.

---

<a id="backlog"></a>
## 14. Existing backlog crosswalk, 90-day horizon, and first execution order

| Existing work / learning | `SEO` owner | Relationship |
| :--- | :--- | :--- |
| `HP2-1` (Cloudflare Pages `_headers` & `functions/assets/[[path]].ts`) | `SEO-1.1-B` | Preserves immutable `/assets/*` caching and real `404` chunk handling while adding revalidate headers for pre-rendered marketing HTML |
| `UX-1` / `UX-2` (`DESIGN.md`, Precision Data Instrument, lazy 3D landing) | `SEO-1.1-A`, `SEO-3.1-A` | Reuses `IBM Plex Sans`, `JetBrains Mono`, and WCAG AA tokens; keeps Three.js strictly isolated to `LandingPage.tsx` |
| `NR-1` / `CE-1` (`sqlglot` AST `validate_read_only_sql`) | `SEO-4.1-A` | Exposes the real read-only validator safely as a stateless, rate-limited public micro-tool |
| `FE-4` / Widget (`WidgetApp.tsx`, `can_remove_branding`) | `SEO-1.2-B` | Fixes footer backlink URL to `https://www.dataspeak.live` without altering paid-plan branding controls |
| `domains.ts` (marketing/app host split) | `SEO-0.1-B` | Extends `isMarketingHost()` for bidirectional apex/`www` matching |

### Recommended First Execution Order (90-Day Horizon)
1. **`SEO-0` (Day 1):** Lock in SEO/GEO contract tests, clean dev files from `public/`, and normalize `www.dataspeak.live` in `domains.ts` & CI.
2. **`SEO-1` (Days 1–3):** Ship `<SeoHead />`, JSON-LD builders, build-time prerender pipeline, `robots.txt`, `sitemap.xml`, `llms.txt`, and widget backlink fix (`public/widget.js`).
3. **`SEO-2` (Week 1):** Complete GitHub SEO (`README.md`, About URL, 12 topics), `vercel.json` `noindex`, Cloudflare `301` redirects, GSC/Bing verification, and 10–15 directory/launchpad listings.
4. **`SEO-3` (Weeks 2–4):** Ship `MarketingLayout`, `/pricing`, `/security`, `/alternatives` hub, 3 competitor comparisons, and 2 use-case pages (`/chat-with-postgresql`, `/sql-and-pdf-chatbot`).
5. **`SEO-4` (Month 2):** Launch `/tools/sql-safety-checker` and `/tools/sql-to-erd` free developer micro-tools.
6. **`SEO-5` (Months 2–3):** Publish `/blog`, `/rss.xml`, 4 engineering deep-dives with canonical syndication, and execute the bi-weekly GSC/GEO iteration loop.

---

<a id="templates"></a>
## 15. Task dispatch and completion templates

```text
Pathway task: <exact SEO task ID and title>
Release / milestone / sprint: <parent IDs>
Owner / reviewer: <assigned names or agent IDs>
Baseline revision: <verified current revision>
Dependencies: <completed IDs and agreed contract versions>
Owned files: <exact files the implementer may change>
Shared-file changes: <integration owner and coordinated patch requirements>
Issue / report links: <SEO-Ixx>

Current behavior and reason:
<source-backed gap or /seo finding>

Required behavior:
<specific outcome, including SEO/GEO metadata, schema, and edge cases>

Verification:
<tests, prerender HTML check, validate_schema.py, actual commands>
```

### Definition of done for implementation tasks

- [ ] Current implementation was re-read via `trail.cmd`; edits stay strictly scoped to owned files.
- [ ] Pre-rendered HTML contains full indexable content, unique title/description, canonical URL, and valid JSON-LD (zero commercial `FAQPage` or `HowTo`).
- [ ] `npm run build:widget` (when touching `src/widget/`), `npm run typecheck`, `npm test`, `npm run build`, relevant `pytest` suites, and `trail.cmd check` pass.
- [ ] `todo.md` and `CHANGELOG.md` are updated per repository protocol.

---

<a id="references"></a>
## 16. Glossary and engineering references

### 16.1 Plain-language glossary

| Term | Meaning in `SEO` |
| :--- | :--- |
| **Build-Time Pre-rendering / SSG** | Generating static `dist/<route>/index.html` files containing full rendered HTML during `vite build` so crawlers see complete content with zero JavaScript execution |
| **GEO (Generative Engine Optimization)** | Optimizing structure, facts, entity mentions, and crawler access so Google AI Overviews, ChatGPT Search, and Perplexity cite DataSpeakAI accurately |
| **`llms.txt`** | A root Markdown manifest summarizing a site's purpose, canonical URLs, and key facts for LLM crawlers |
| **Passage Citability (`134–167` words)** | Self-contained, direct-answer paragraphs under question-phrased `H2`/`H3` headings ideal for Google Passage Indexing and AI citation extraction |
| **`INP` (Interaction to Next Paint)** | Google's sole Core Web Vitals interactivity metric (replaced `FID` on September 9, 2024; target `<= 200ms`) |
| **`FAQPage` Restriction** | Google's August 2023 rule limiting `FAQPage` rich results strictly to government and healthcare authority sites — commercial SaaS sites use plain HTML Q&A instead |
| **Nominative Fair Use** | Legal principle permitting factual, non-deceptive mentions of competitor brands in balanced comparison pages without implying endorsement |
| **Client-Side DDL-to-ERD** | Parsing `CREATE TABLE` SQL entirely in the browser into an interactive React Flow diagram with zero backend calls |
| **Stateless AST Safety Check** | Inspecting SQL syntax trees via `sqlglot` without connecting to or executing against any database |

### 16.2 Repository & external references

- [AGENTS.md](../AGENTS.md) — Engineering standards, security mandates, and widget/production rules
- [DESIGN.md](../DESIGN.md) — Precision Data Instrument token system and WCAG AA standards
- [docs/hardening_phase2_implementation_pathway.md](hardening_phase2_implementation_pathway.md) — Pathway template & `HP2-1` Cloudflare Pages baseline
- [docs/ui_ux_design_enhancement_pathway.md](ui_ux_design_enhancement_pathway.md) — `UX-1`/`UX-2` token & lazy 3D landing baseline
- [Google Search Central — JavaScript SEO Basics](https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics)
- [Google Search Central — FAQPage & HowTo Changes](https://developers.google.com/search/blog/2023/08/howto-faq-changes)
- [`llms.txt` Specification](https://llmstxt.org/)
- [Cloudflare Pages Headers & Redirects](https://developers.cloudflare.com/pages/configuration/headers/)
