# Phase `SEO-1` Design — Build-Time SPA Pre-Rendering, Metadata, JSON-LD, Crawl/GEO Files, and Widget Backlink

**Date:** 2026-12-21  
**Branch:** `trail_main_branch_merging`  
**Release / Phase:** `SEO-R1` / `SEO-1` (`13` tasks: `SEO-1.1-A-T01` – `SEO-1.2-B-T03`)  
**Pathway Reference:** [docs/seo_organic_growth_pathway.md](../../seo_organic_growth_pathway.md#phase-seo-1)

## Intent & Why

Launching `www.dataspeak.live` solved deployment, not crawlability or discovery. Today `index.html` is a bare `<div id="root"></div>` SPA shell with no meta description, canonical tag, OpenGraph/Twitter tags, JSON-LD schema, `robots.txt`, `sitemap.xml`, or `llms.txt`, and the embeddable widget's permanent `"Powered by DataSpeakAI"` footer link points to `https://dataspeak.ai` instead of `https://www.dataspeak.live`. Phase `SEO-1` closes `SEO-I01`–`SEO-I04`, `SEO-I07`, and `SEO-I08` so search engines and non-JS AI crawlers receive complete, indexable HTML on initial HTTP `200`.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Emit complete, pre-rendered HTML with unique `<title>` (50–60 chars), meta description (140–160 chars), canonical URL, OpenGraph/Twitter tags, single `<h1>`, and valid JSON-LD on every live public marketing route.
  - Publish `public/robots.txt` (allowing Googlebot, Bingbot, and AI search crawlers; blocking private/auth routes), dynamic `dist/sitemap.xml`, and `public/llms.txt` scoped to live URLs only.
  - Emit `noindex, nofollow` HTML shell fallbacks for auth routes (`/login`, `/signup`, `/forgot-password`, `/verify-email`).
  - Fix `WidgetApp.tsx` backlink to `https://www.dataspeak.live`, rebuild `public/widget.js`, swap CI build order (`build:widget` before `build`), and extend post-deploy smoke checks.
- **Non-Goals:**
  - No new marketing content pages (`/pricing`, `/security`, `/alternatives/*`, `/tools/*`, `/blog/*` belong to `SEO-3`–`SEO-5`).
  - No CMS database tables, Alembic migrations, or runtime SSR workers.
- **Anti-Goals:**
  - Advertising unbuilt `SEO-3`–`SEO-5` routes in `dist/sitemap.xml` or `public/llms.txt`.
  - Emitting restricted `FAQPage` or deprecated `HowTo` JSON-LD on commercial pages.
  - Switching `src/main.tsx` from `createRoot` to `hydrateRoot` (breaks single-`dist/` host routing on `app.dataspeak.live`).

## Constraints

- Preserve single-build host routing (`src/app/config/domains.ts`, `src/app/routes.ts`), `functions/assets/[[path]].ts`, and `public/_headers` caching rules (`no-cache` on `/` and `/index.html`, `immutable` on `/assets/*`).
- Preserve `LandingPage.tsx` lazy WebGL isolation (`0 KB` Three.js in dashboard chunks) and Precision Data Instrument tokens.
- Keep `tests/test_seo_contracts.py` safe in backend CI checkouts where `dist/` may not exist: always assert tracked source/public files, and assert `dist/` artifacts whenever `dist/index.html` exists.

## Approaches Considered

| Approach | Trade-offs | Decision |
| :--- | :--- | :--- |
| **A — Build-time static pre-rendering inside existing Vite + React 19 repo (`vite build --ssr`)** | Keeps single Cloudflare Pages `wrangler pages deploy dist` pipeline, shares `theme.css` / `domains.ts` with zero duplication, emits full HTML on HTTP `200`, cleans up temp SSR output. Requires guarding browser APIs during `renderToString`. | **Selected** |
| **B — Separate Astro static site for `www.dataspeak.live`** | Near-zero JS on text pages, but splits CI/CD into two Cloudflare Pages projects and duplicates tokens/header/footer/tooling. | Deferred (revisit only past `100+` content pages) |
| **C — Edge runtime SSR via Cloudflare Pages Functions** | Dynamic per-request rendering, but adds Worker CPU/bundle overhead and complicates static edge caching. | Ruled out |

## Implementation Decisions

1. **Single metadata source of truth:** `src/app/seo/routeMeta.ts` re-exports `CANONICAL_ORIGIN` (`https://www.dataspeak.live`) and drives both `<SeoHead />` and `scripts/prerender-marketing.mjs` (including `dist/sitemap.xml`).
2. **Schema compliance:** `src/app/seo/schemaBuilders.ts` generates `Organization`, `WebSite`, `SoftwareApplication` (with `Offer` tiers), `BreadcrumbList`, `ItemList`, `TechArticle`, and `BlogPosting` JSON-LD only — strictly excluding `FAQPage` and `HowTo`.
3. **Live-route scoping:** In `SEO-1`, only `/` is indexable in `dist/sitemap.xml`; `/login`, `/signup`, `/forgot-password`, and `/verify-email` emit `noindex, nofollow` shell HTML. `public/llms.txt` lists only live canonical URLs.
4. **Build pipeline:** `npm run build` runs `vite build && node scripts/prerender-marketing.mjs`; `.github/workflows/ci-cd.yml` runs `npm run build:widget` before `npm run build` and smoke-checks `$MARKETING_URL/`, `/robots.txt`, `/sitemap.xml`, and `/llms.txt`.

## Verification Gates

- `npm.cmd run typecheck`
- `npm.cmd run build:widget`
- `npm.cmd run build`
- `validate_schema.py` against `dist/index.html`
- `npm.cmd test`
- `python -m pytest tests/test_seo_contracts.py tests/test_cloud_deployment_configs.py -q`
- `trail.cmd grep "dataspeak.ai" --in src/widget/` & `public/` (0 hits)
- `trail.cmd check`
