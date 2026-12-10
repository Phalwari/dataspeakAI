# Cloudflare Pages Domain Split & Vercel Rate-Limit Fix Design

**Date:** 2026-12-10  
**Status:** Approved

## Intent & Why
Vercel's Hobby plan caps deployments at 100 per 24 hours across an account. With three Vercel projects linked to the same repository and auto-deploying on every PR/branch push (including backend, test, and docs commits), active development hit the 24-hour rate limit and blocked PR checks.

Moving the main DataSpeakAI frontend to **Cloudflare Pages** (global CDN, free tier, release-gated via GitHub Actions) eliminates the Vercel rate limit while adopting a clean SaaS domain layout:
- `https://dataspeak.live` (and `www.dataspeak.live` redirect) — marketing landing page
- `https://app.dataspeak.live` — authenticated application (`/login`, `/signup`, `/dashboard/*`, `/platform/*`)
- `https://api.dataspeak.live` — FastAPI backend behind existing host Caddy on AWS Lightsail
- Demo sites (`demo-sites/{cloudpulse,medvista,northstar}`) — remain on Vercel with Git auto-deploys disabled

## Goals
- Serve `dataspeak.live` and `app.dataspeak.live` from a single Cloudflare Pages project and a single Vite build.
- Keep local development (`localhost:5173`) working unchanged when `VITE_APP_URL` and `VITE_MARKETING_URL` are unset.
- Route Login / Sign-up CTAs and GitHub OAuth callbacks to `app.dataspeak.live` so `localStorage` auth tokens always live on the app origin.
- Deploy the frontend via GitHub Actions (`wrangler pages deploy dist`) only on `v*` tags or `workflow_dispatch`, synchronized with `deploy-backend`.
- Disable automatic Git deployments in root `vercel.json` and all 3 `demo-sites/*/vercel.json` files.

## Non-Goals
- Splitting the frontend into two separate Vite apps/packages.
- Migrating the 3 static demo sites off Vercel.
- Serving frontend static files from Lightsail Caddy.

## Approaches Considered
1. **One Cloudflare Pages project serving both `dataspeak.live` and `app.dataspeak.live` + Lightsail `api.dataspeak.live` (Chosen)** — Clean SaaS subdomain split, single build, global CDN, and zero extra load on Lightsail's 4 GB instance.
2. **Single domain `dataspeak.live` on Cloudflare Pages** — Fewer routing tweaks, but places `/dashboard` under `dataspeak.live/dashboard` instead of `app.dataspeak.live`.
3. **Lightsail Caddy serves `app.dataspeak.live` + Cloudflare Pages serves `dataspeak.live`** — Requires shipping frontend artifacts to Lightsail on every release and loses Cloudflare's global CDN for the app.

## Architecture & Changes
1. **Host-Aware Frontend Routing (`src/app/config/domains.ts`, `src/app/routes.ts`, `src/app/pages/LandingPage.tsx`)**:
   - Optional build-time env vars: `VITE_APP_URL` and `VITE_MARKETING_URL`.
   - When both are configured with distinct hostnames:
     - Marketing host (`dataspeak.live`, `www.dataspeak.live`): `/` renders `LandingPage` with Login/Sign-up links pointing to `${VITE_APP_URL}/login` and `${VITE_APP_URL}/signup`; direct hits to app paths (`/login`, `/signup`, `/forgot-password`, `/verify-email`, `/dashboard/*`, `/platform/*`, `/admin`) or `/?code=...` redirect to `app.dataspeak.live`.
     - App host (`app.dataspeak.live`): `/` redirects to `/dashboard` (or `/platform` for platform staff) when a token is stored, `/login?code=...` on OAuth callback, or `/login` otherwise.
   - When env vars are unset (local dev), routing behaves identically to single-origin mode.
2. **Vercel Auto-Deploy Disablement (`vercel.json`, `demo-sites/*/vercel.json`)**:
   - Set `"git": { "deploymentEnabled": false }` in root and all 3 demo-site `vercel.json` files.
3. **GitHub Actions CD (`.github/workflows/ci-cd.yml`)**:
   - `deploy-frontend` (`Deploy Frontend (Cloudflare Pages)`) builds `dist/` (`npm run build` + `npm run build:widget`) with `VITE_API_BASE_URL`, `VITE_APP_URL`, and `VITE_MARKETING_URL` and deploys via `npx --yes wrangler@latest pages deploy dist --project-name="$CLOUDFLARE_PAGES_PROJECT" --branch=main`.

## One-Time Operator Setup Checklist
1. **Cloudflare DNS** (`dataspeak.live` zone):
   - `A` record `api` → Lightsail public IP (Proxied or DNS-only; DNS-only recommended initially so Caddy manages TLS cleanly, or Full Strict if proxied).
   - Cloudflare Pages will automatically manage `CNAME` records for `dataspeak.live` and `app.dataspeak.live` when added as custom domains (and `www.dataspeak.live` can redirect to `dataspeak.live` via Cloudflare Redirect Rule).
2. **Cloudflare Pages Project**:
   - Create a Pages project (e.g. `dataspeak-ai`) with **Direct Upload** (no Git auto-build needed since GitHub Actions deploys it) and add custom domains `dataspeak.live` and `app.dataspeak.live`.
3. **GitHub Repository Secrets**:
   - `CLOUDFLARE_API_TOKEN` (Account: Cloudflare Pages Edit)
   - `CLOUDFLARE_ACCOUNT_ID`
   - `CLOUDFLARE_PAGES_PROJECT` (e.g. `dataspeak-ai`)
   - Optional overrides: `VITE_API_BASE_URL` (defaults to `https://api.dataspeak.live`), `VITE_APP_URL` (defaults to `https://app.dataspeak.live`), `VITE_MARKETING_URL` (defaults to `https://dataspeak.live`).
4. **Lightsail `.env.production`**:
   - `CADDY_DOMAIN=api.dataspeak.live`
   - `FRONTEND_URL=https://app.dataspeak.live`
   - `CORS_ORIGINS=https://dataspeak.live,https://app.dataspeak.live`
   - `BACKEND_PUBLIC_URL=https://api.dataspeak.live`
5. **GitHub OAuth App**:
   - Update Authorization callback URL to `https://app.dataspeak.live/login`.
6. **Vercel Cleanup**:
   - Delete or unlink unused duplicate projects (`dataspeak-ai-9fr9`, `dataspeak-ai-thj5`) and disconnect Git auto-deploys on the main project.
