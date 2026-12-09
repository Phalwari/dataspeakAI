---
title: "Big npm upgrades need a local GitHub icon, Node 24 in CI, and a release tag to reach production"
author: Waliurehman
date: 2026-12-09
branch: feat/ai-credentials
cost: { minutes: 10, tokens: 101578 }
id: l-0f4e1f70
scope: repo
status: active
src: agent
touches:
  - vercel.json
  - src/app/components/SafeMarkdown.tsx
  - vite.widget.config.ts
  - ".github/workflows/ci-cd.yml"
---

## Decided
- The dependabot npm group (React 19, react-router 8, Vite 8, vitest 5, lucide-react 1.x) was made green with fixes that also work on the old versions, pushed onto the dependabot branch itself.
- lucide-react 1.x removed brand icons, so the GitHub mark is a small local SVG component instead of a lucide import.
- CI moved from Node 20 to Node 24, because react-router 8, jsdom 31 and vitest 5 refuse Node older than 22.22.

## Tried and ruled out
- Keeping Node 20 in CI: npm only warns (EBADENGINE), but the new majors are not supported there.

## Watch out
- A missing lucide icon shows up three ways: tsc TS2305, a Vite build "Missing export", and a vitest "Element type is invalid ... got: undefined" in the LoginPage test. Look for a removed icon first.
- Vite 8 no longer ships esbuild, so `minify: 'esbuild'` breaks the widget build; use `minify: true`.
- React 19 types have no global `JSX` namespace.
- Merging to main does NOT update https://dataspeak-ai.vercel.app: main auto-deploy is turned off in vercel.json, and the production deploy jobs run only on a `v*` tag push or a manual "Run workflow". PR preview checks passing says nothing about production.

In the code:
- src/app/components/icons/GithubIcon.tsx (used by LoginPage.tsx, SignupPage.tsx)
- src/app/components/SafeMarkdown.tsx: heading tag typed as `h${1|2|3|4|5|6}`
- vite.widget.config.ts: `minify: true`
- .github/workflows/ci-cd.yml: node-version '24'; deploy-backend / deploy-frontend `if: startsWith(github.ref, 'refs/tags/v') || github.event_name == 'workflow_dispatch'`
- vercel.json: `"git": {"deploymentEnabled": {"main": false}}`
