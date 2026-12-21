# Phase `SEO-2` Design — Off-Site Domain Authority, Canonical Redirects, Search Console, and GitHub Repository SEO

**Date:** 2026-12-21  
**Branch:** `trail_main_branch_merging`  
**Release / Phase:** `SEO-R1` / `SEO-2` (`5` tasks: `SEO-2.1-A-T01` – `SEO-2.1-B-T02`)  
**Pathway Reference:** [docs/seo_organic_growth_pathway.md](../../seo_organic_growth_pathway.md#phase-seo-2)

## Intent & Why

Phase `SEO-1` made `https://www.dataspeak.live` crawlable without JavaScript, added valid JSON-LD, published `robots.txt`, `sitemap.xml`, and `llms.txt`, and fixed the widget backlink. Phase `SEO-2` closes the remaining `SEO-R1` gaps (`SEO-I05`, `SEO-I09`): optimizing the GitHub repository for developer search discovery, adding defense-in-depth `noindex` headers for the retired Vercel host, and giving the operator copy-paste runbooks for Cloudflare `301` apex→`www` redirects, Google Search Console, Bing Webmaster Tools / IndexNow, and 10–15 directory/launchpad submissions.

## Goals, Non-Goals, and Anti-Goals

- **Goals:**
  - Optimize `README.md` with canonical `https://www.dataspeak.live` links, accurate stack facts (`React 19`, `Vite 8`, `React Router v8`, `32` Alembic migrations, `Cloudflare Pages`), a feature comparison table, and documented GitHub discovery metadata.
  - Apply the live GitHub repository About URL (`https://www.dataspeak.live`), description, and 12 discovery topics directly via `gh repo edit`.
  - Add `X-Robots-Tag: noindex, nofollow` for `/(.*)` in `vercel.json` while keeping `git.deploymentEnabled: false`.
  - Deliver version-controlled, operator-ready runbooks (`docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md` and `docs/seo/DIRECTORY_AND_LAUNCH_KIT.md`) with zero secrets committed.
  - Enforce Phase `SEO-2` contracts offline in `tests/test_seo_contracts.py`.
- **Non-Goals:**
  - Automating logins/submissions to third-party accounts (Cloudflare DNS, GSC, Bing, Product Hunt, G2, AlternativeTo, LinkedIn, X, YouTube).
  - Building new marketing content pages (`SEO-3`–`SEO-5`).
- **Anti-Goals:**
  - Committing DNS tokens, IndexNow private keys, or API credentials.
  - Leaving stale `dataspeak-ai.vercel.app` or `https://dataspeak.ai` brand links in `README.md` or launch copy.

## Approaches Considered

| Approach | Trade-offs | Decision |
| :--- | :--- | :--- |
| **In-repo runbooks + direct GitHub metadata sync (`gh repo edit`)** | Repeatable, version-controlled, verifiable by pytest; updates live GitHub discovery metadata immediately since `gh` is already authenticated. Leaves DNS/GSC/directory logins safely with the human operator. | **Selected** |
| **Manual-only docs** | Misses the chance to update live GitHub About URL and 12 topics immediately. | Rejected |
| **Automated third-party account bots** | Violates scope/credentials rules and risks account bans on launchpads/directories. | Ruled out |

## Verification Gates

- `gh repo view Phalwari/dataspeakAI --json homepageUrl,description,repositoryTopics` confirms live metadata
- `python -m pytest tests/test_seo_contracts.py tests/test_cloud_deployment_configs.py -q`
- `trail.cmd check`
