---
title: Cloudflare Pages redirects do not support 404 status codes
author: Phalwari
date: 2026-12-15
branch: fetch_upstream_main_trail
touches:
  - ".github/workflows/ci-cd.yml"
  - src/app/__tests__/hp2_chunk_probe.test.tsx
  - src/app/components/DashboardLayout.tsx
  - src/app/pages/NotFoundPage.tsx
  - src/app/routes.ts
  - src/main.tsx
  - "functions/assets/[[path]].ts"
  - public/_headers
  - src/app/utils/lazyWithRetry.ts
  - index.html
---

## Decided
- Use a Cloudflare Pages Function (unctions/assets/[[path]].ts) to intercept missing /assets/* requests (404 or 	ext/html fallback) and return HTTP 404, alongside public/_headers (
o-cache on / and /index.html, immutable on /assets/*).
## Tried and ruled out
- Putting /assets/* /404.html 404 in public/_redirects: Cloudflare Pages _redirects only supports 200, 301, 302, 303, 307, and 308, so 404 rules are unsupported and missing JS chunks fall through to index.html (200 text/html).
## Watch out
- In the code: unctions/assets/[[path]].ts (onRequest), public/_headers, src/app/utils/lazyWithRetry.ts, src/app/routes.ts, .github/workflows/ci-cd.yml (deploy-frontend).
