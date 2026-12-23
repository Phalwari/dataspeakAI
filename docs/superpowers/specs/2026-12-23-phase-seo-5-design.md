# Phase SEO-5 Design — Engineering Content Engine, Syndication & 90-Day Iteration Loop

**Date:** 2026-12-23  
**Release / Phase:** `SEO-R3` / Phase `SEO-5` (`SEO-5.1-A`, `SEO-5.1-B`, `SEO-5.2-A`)  
**Source:** [docs/seo_organic_growth_pathway.md](../seo_organic_growth_pathway.md#phase-seo-5) (`SEO-I07`, `SEO-I08`, `SEO-I13`, `SEO-I14`)  
**Status:** Approved

## Intent & Why
Ship a typed, pre-rendered engineering blog (`/blog` + 4 deep-dive articles), valid RSS 2.0 feed (`/rss.xml`), one-command canonical syndication exporter (`scripts/export-syndication.mjs`), and the final `/seo` verification scorecard + 90-day GSC/GEO iteration playbook (`docs/reports/seo_organic_growth_signoff.md`) to complete Release `SEO-R3` and all 50 tasks of the `SEO-0`–`SEO-5` pathway.

## Goals, Non-Goals & Anti-Goals
- **Goals:**
  - Typed TypeScript blog registry in `src/app/content/blog/` (zero DB tables, zero Alembic migrations, zero new dependencies).
  - 4 authentic, code-grounded engineering deep-dives referencing real DataSpeakAI modules (`validate_read_only_sql`, `reciprocal_rank_fusion`, `BM25IndexManager`, `WidgetApp.tsx`, `is_session_origin_allowed`, `retrieve_rag_chunks`, `EvidenceExplorerPage`).
  - Pre-rendered HTML, `ItemList`/`BlogPosting`/`TechArticle`/`BreadcrumbList` JSON-LD (zero `FAQPage`/`HowTo`), `134–167`-word visible HTML GEO answer blocks, `dist/rss.xml`, and `docs/seo/syndication/` markdown drafts with `canonical_url` frontmatter.
  - Final weighted `/seo` sign-off report (`>= 90/100`) and bi-weekly GSC/GEO iteration playbook.
- **Non-Goals:** No headless CMS, no dynamic blog DB tables, no fabricated benchmarks.
- **Anti-Goals:** Leaking `WebGLRenderer`/`three`/`recharts`/`@xyflow/react` into marketing/blog chunks, omitting canonical URLs in syndication drafts, or emitting commercial `FAQPage`/`HowTo` JSON-LD.
