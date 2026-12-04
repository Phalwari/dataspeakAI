---
title: "Cloud cutover: HF Docker Spaces paid gate, AWS Lightsail + Caddy, and Vercel VITE Config"
author: Phalwari
date: 2026-12-04
branch: docs/track2-pr2-rc-signoff-cloud-cutover
touches:
  - CHANGELOG.md
  - docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md
  - todo.md
  - docs/reports/2026-12-04-rc-signoff-nr1-nr2-nr3.md
  - docker-compose.prod.yml
  - tests/test_cloud_deployment_configs.py
---

## Decided
- Deployed production compute (`api` + `worker` via `docker-compose.prod.yml`) on a 4 GB AWS Lightsail Ubuntu VM behind Caddy automatic Let's Encrypt HTTPS (`<static-ip>.sslip.io`), wired to Neon PostgreSQL 16, Upstash Serverless Redis (`rediss://.../0`), Cloudflare R2 (`dataspeak-storage`), and Vercel SPA.
- Saved `VITE_API_BASE_URL` in Vercel as type `Config` (not `Secret`) and triggered a production redeploy so Vite baked the HTTPS backend URL into the client bundle.
- Kept `CORS_ORIGINS` and `FRONTEND_URL` exact (no trailing slash, no `*`) in `.env.production` on the VM and recreated `api`.

## Tried and ruled out
- Hugging Face Docker Spaces free tier: HF now gates Docker and Gradio Spaces behind a paid plan (`Static` only on free accounts), so free HF Docker Spaces are no longer available without upgrading.
- Storing `VITE_API_BASE_URL` as a Vercel `Secret`: Vercel rejects `VITE_*` prefixes on Secret variables because Vite inlines them into browser bundles.

## Watch out
- Always recreate `api` (`up -d --force-recreate api`) and ensure `worker` is started (`up -d`) after editing `.env.production`; `api` takes ~30–60s to warm up embeddings before `/health/ready` stops returning 502/503.
- Do not mount shared `storage/` or `vector_store/` volumes in `docker-compose.prod.yml` (`tests/test_cloud_deployment_configs.py` enforces `volumes == ["hf_cache:/home/appuser/.cache/huggingface"]`).
