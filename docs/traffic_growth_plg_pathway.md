# DataSpeakAI — Traffic, Attribution & Product-Led Growth Pathway (`GR-1` – `GR-4`)

**Document date:** 2026-12-28  
**Baseline revision:** `635044a` (`v1.11.2`, single linear Alembic head `039_platform_announcements`)  
**Prerequisite pathways (Closed):**
- `SEO-0` – `SEO-5` (`50/50` tasks, weighted `/seo` score **`95/100`** — see [seo_organic_growth_signoff.md](reports/seo_organic_growth_signoff.md))
- `SI-0` – `SI-6` (`110/110 ok=True` — see [si_expansion_signoff.md](reports/si_expansion_signoff.md))

**Task namespace:** `GR-` (`GR-1` – `GR-4`), zero collision with `NR-`, `CE-`, `FE-`, `HP2-`, `UX-`, `SEO-`, or `SI-`.  
**Execution hierarchy:** Pathway → Phase → Milestone → Sprint → Task → Verification.

---

## 1. Strategic Objective

The technical SEO foundation (`SEO-0`–`SEO-5`) and enterprise interoperability suite (`SI-1`–`SI-6`) are built and deployed, but traffic acquisition currently has three gaps:
1. **Attribution blind spot:** No first-party telemetry captures which landing pages, free tools, blog posts, or embed referrals drive signups across `www.dataspeak.live` → `app.dataspeak.live` and GitHub OAuth.
2. **Unmarketed `SI-1`–`SI-6` differentiators:** `public/llms.txt`, `index.html`, `routeMeta.ts`, and `DIRECTORY_AND_LAUNCH_KIT.md` predate the OAuth 2.1 MCP Server, cloud warehouses + Cost Guard + RLS/CLS, Embeddable BI SDK, Slack/Teams/WhatsApp BI, and Live Knowledge Sync.
3. **Cold conversion & unshipped distribution:** Visitors hit `/signup` without a live no-signup sandbox, `/tools/sql-to-erd` lacks shareable permalinks, and directory/MCP registry submissions still need visual assets and a 90-second launch demo video.

---

## 2. Phase Overview (`GR-1` → `GR-4`)

| Phase | Name | Primary Outcome | Migration | Status |
| :--- | :--- | :--- | :---: | :--- |
| **`GR-1`** | **Self-Hosted First-Party Telemetry, Cross-Host Attribution & Embed Referral Loop** | Cookie-free append-only event ledger (`marketing_telemetry_events`), `Tenant` first-touch acquisition columns, cross-host + GitHub OAuth `utm_*`/referrer handoff, plan-gated referral badges on `widget.js` (`?utm_source=widget`) and `embed.js` (`?utm_source=embed_bi`), `/platform/telemetry` + `/platform/tenants` Acquisition Funnel UI, and optional env-gated `VITE_CF_BEACON_TOKEN` snippet. | `040_marketing_attribution_and_telemetry` | **Completed & Verified (`6/6`)** ([spec](superpowers/specs/2026-12-28-phase-gr-1-design.md)) |
| **`GR-2`** | **SEO & GEO Wave 2 (`SI-1`–`SI-6` Surfaces)** | Refresh `public/llms.txt`, fix `index.html` static JSON-LD Enterprise offer drift (`"199"`), update `LandingPage.tsx` connector inventory and `DIRECTORY_AND_LAUNCH_KIT.md`; add 5 pre-rendered marketing pages (`/mcp-server`, `/warehouse-bi`, `/embeddable-analytics`, `/slack-teams-bi`, `/live-knowledge-sync`), 2 `SI`-grounded engineering blog posts (AST RLS rewriting in `sqlglot` & pre-flight FAISS `IDSelectorBatch` ACL filtering), and regenerate `sitemap.xml`, `rss.xml`, and syndication drafts. | None | Planned |
| **`GR-3`** | **1-Click Interactive Demo Sandbox & Viral Developer `/tools`** | No-signup read-only guest sandbox / live vertical switcher from `/` (bridging `MedVista`, `CloudPulse`, and `NorthStar`), URL-hash shareable schema permalinks + Markdown/HTML embed snippets on `/tools/sql-to-erd`, and a stateless **Free SQL RLS Policy AST Rewriter** micro-tool (`/tools/sql-rls-rewriter` backed by `POST /api/public/tools/sql-rls-preview`). | None | Planned |
| **`GR-4`** | **Launch Kit Assets, MCP Registry Manifests & 90s Remotion Demo Video** | Automated Playwright `1440×900` dark/light product screenshots + `512×512` app icon export, MCP registry manifests (`mcp-manifest.json`, Smithery, `mcp.so`, `awesome-mcp-servers` submission bundle), and a 90-second Remotion demo video project/render pipeline. | None | Planned |

```mermaid
flowchart LR
    GR1["GR-1: Telemetry, Attribution & Embed Referrals"] --> GR2["GR-2: SEO & GEO Wave 2 (SI-1..SI-6)"]
    GR2 --> GR3["GR-3: Live Sandbox & Viral /tools"]
    GR3 --> GR4["GR-4: Screenshots, MCP Manifests & 90s Video"]
```

---

## 3. Cross-Phase Constraints

- **No third-party tracking cookies or raw IPs stored:** First-party telemetry uses a daily-salted HMAC `visitor_day_hash` rotated every UTC day.
- **Additive migrations only:** Linear Alembic chain continues from `039_platform_announcements` → `040_marketing_attribution_and_telemetry`.
- **Bundle budgets & isolation:** `public/widget.js` stays `< 30 KB` gzipped, `dist/embed.js` stays `< 15 KB` gzipped, and marketing pages keep `0 KB` of dashboard/Three.js/`@xyflow` bleed outside their dedicated lazy islands.
- **Design system fidelity:** Operate surfaces (`/platform/telemetry`, `/platform/tenants`) follow `DESIGN.md` Precision Data Instrument rules (`>= 12px` text, `.tabular-nums`, zero banned indigo/neon hex tokens).
- **No fabricated claims:** All marketing copy, comparisons, and launch kit descriptions stay grounded in verified shipped modules.
