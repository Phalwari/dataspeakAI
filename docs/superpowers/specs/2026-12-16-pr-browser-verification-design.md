# PR Browser Verification Workflow — Design Specification

- **Date:** 2026-12-16
- **Status:** Approved — Implemented
- **Selected Approach:** Approach 1 — Hybrid: Core Playwright Smoke Suite (Layer 1) + PR-Checklist AI Browser Agent (Layer 2)

---

## 1. Problem Statement & Goal

### Problem
Pull requests targeting `main` often include manual/human verification steps in the PR description (for example, testing chatbot responses, widget rendering, or dashboard flows). Today, those steps must be executed manually before merging. While [`.github/workflows/ci-cd.yml`](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/radiant_sol_pulses_21h04/.github/workflows/ci-cd.yml) already runs `backend-ci`, `frontend-ci`, and `integration-ci` (linting, Alembic head checks, unit/integration tests, TypeScript check, Vite/widget builds, and `$0` offline eval gates), it does not boot the full UI + API stack in a real browser or execute PR-specific verification checklists.

### Goal
Automatically boot a fresh, seeded DataSpeakAI stack (FastAPI backend + built React/Vite frontend + widget bundle) inside GitHub Actions on every PR to `main`, run deterministic Playwright smoke tests alongside an AI-driven browser agent that executes the PR description's verification steps, and post a structured pass/fail report with screenshots and console/network diagnostics as a single sticky PR comment so developers can iterate locally and merge once green.

### Non-Goals / Anti-Goals
- Replacing existing unit, lint, build, or offline eval jobs in `.github/workflows/ci-cd.yml`.
- Testing external production or staging deployments, or requiring live third-party webhooks (Twilio, Stripe, external OAuth).
- Exposing repository LLM secrets (`GEMINI_API_KEY`) to untrusted fork PRs.

---

## 2. Approaches Considered & Selection

| Approach | Summary | Tradeoff | Decision |
| --- | --- | --- | --- |
| **1. Hybrid (Playwright Smoke + AI Browser Agent)** | Layer 1 runs deterministic Playwright smoke checks on core flows; Layer 2 runs a bounded Gemini + Playwright agent over the PR's `## Verification` checklist. | Slightly more initial setup, but gives both reliable regression protection and flexible PR-specific verification. | **Selected** |
| **2. Pure AI Browser Agent** | Only run an LLM browser agent against the PR description. | Non-deterministic for core smoke checks; cannot run meaningful browser checks on fork PRs without secrets. | Rejected |
| **3. Pure Deterministic Playwright** | Require manually authored Playwright `.spec.ts` files for every PR. | Does not automatically execute ad-hoc manual verification checklists written in PR descriptions. | Rejected |

---

## 3. System Architecture & Stack Boot (`.github/workflows/pr-browser-verify.yml`)

### Triggers & Permissions
- **Triggers:**
  - `pull_request` targeting `main` with types: `[opened, synchronize, reopened, edited]`
    - Including `edited` allows updating the `## Verification` checklist in the PR description to re-run verification without pushing an empty commit.
  - `workflow_dispatch` for manual runs.
- **Concurrency:**
  - `group: pr-browser-verify-${{ github.event.pull_request.number || github.ref }}`
  - `cancel-in-progress: true`
- **Permissions:**
  - `contents: read`
  - `pull-requests: write` (required to create/update the sticky PR comment)

### Runner Environment
Matches `.github/workflows/ci-cd.yml` and repository Node/Python requirements:
- `actions/checkout@v7`
- `actions/setup-python@v7` with `python-version: '3.11'` (pip cache keyed on `backend/requirements.txt`)
- `actions/setup-node@v7` with `node-version: '24'` (npm cache; Node 24 is required by React 19 / Vite 8 / Vitest 5)
- Playwright Chromium browser (`npx playwright install --with-deps chromium`)

### Fresh Stack Boot Sequence
1. **Backend Database & Migrations:**
   - Use ephemeral runner SQLite (`DATABASE_URL=sqlite:///./app.db`) with:
     - `ENVIRONMENT=development`
     - `SECRET_KEY=ci-verify-secret`
     - `WIDGET_HMAC_SECRET=ci-verify-widget-secret`
     - `ENABLE_DEV_STARTUP_DDL=true`
   - Run `python backend/scripts/migrate.py` (or `alembic upgrade head` from `./backend`).
2. **Deterministic Demo Seeding:**
   - `seed_admin.py` auto-seeds dev platform staff on startup (`admin@dataspeak.ai` / `AdminPassword123!`).
   - Run `python backend/scripts/seed_enterprise_tenants.py --mode local --profile ci --no-vision` to seed the 3 enterprise tenants (`cloudpulse`, `northstar`, `medvista`) with `DEFAULT_SEED_PASSWORD = "EnterprisePass123!"` (including `admin@cloudpulse.io` / `EnterprisePass123!` and `pk_live_cloudpulse`).
3. **Start FastAPI Backend:**
   - Launch `uvicorn main:app --host 127.0.0.1 --port 8000` from `./backend`.
   - Poll `http://127.0.0.1:8000/health/live` (and verify `http://127.0.0.1:8000/health/ready`) until ready (60s timeout).
4. **Build & Serve Frontend + Widget:**
   - Run `VITE_API_BASE_URL=http://127.0.0.1:8000 npm run build` and `npm run build:widget`.
   - Serve via `npx vite preview --host 127.0.0.1 --port 4173` and poll `http://127.0.0.1:4173` until ready.
5. **Same-Repo vs Fork Detection:**
   - Compute `is_same_repo`: `github.event_name == 'workflow_dispatch' || github.event.pull_request.head.repo.full_name == github.repository`.
   - Inject `GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}` only when `is_same_repo` is true.

---

## 4. Layer 1: Core Playwright Smoke Suite (`e2e/smoke/`)

`playwright.config.ts` targets `baseURL: 'http://127.0.0.1:4173'` using Chromium, recording traces and screenshots on failure and emitting both JSON and HTML reports.

### Non-LLM Smoke Specs (Run on ALL PRs, including forks)
- **`auth-and-shell.spec.ts`:**
  - Visit `/login`, sign in as `admin@cloudpulse.io` / `EnterprisePass123!`, and verify redirect into the authenticated dashboard shell.
  - Navigate core routes (`/dashboard`, `/dashboard/chat`, `/dashboard/databases`, `/dashboard/chatbot`).
  - Assert zero uncaught `pageerror` events, zero `console.error` messages, and zero unexpected `5xx` network responses.
- **`widget-preview.spec.ts`:**
  - Open `/dashboard/chatbot`.
  - Verify the sandboxed floating widget preview iframe (`FloatingWidgetPreview.tsx`) mounts and toggles cleanly without console or `5xx` network errors.

### LLM Smoke Spec (Run on same-repo PRs only when `GEMINI_API_KEY` is set)
- **`chat-llm.spec.ts`:**
  - Open `/dashboard/chat`, submit a deterministic prompt against seeded CloudPulse data, and verify a non-empty AI response renders within timeout with zero `5xx` errors.

---

## 5. Layer 2: PR-Checklist AI Browser Agent (`scripts/pr-browser-agent/`)

Runs on same-repo PRs only. On fork PRs (or when `GEMINI_API_KEY` is unset), Layer 2 is skipped cleanly and the PR comment notes that only non-LLM smoke checks ran.

### Checklist Extraction (`parseChecklist.ts`)
- Parses `PR_BODY` for headings matching `## Verification`, `## Manual Verification`, or `## Test Plan` (case-insensitive) and extracts bullet, numbered, or checkbox items.
- **Missing/Empty Checklist Fallback:**
  - Derives changed routes from the PR diff (`git diff --name-only origin/main...HEAD`).
  - Visits those routes as a fallback smoke pass and sets `overall_status: "warn"` with a message noting that no `## Verification` section was found in the PR description (does not hard-fail the PR).

### Bounded Execution Loop (`agent.ts`)
- Runs a Playwright Chromium + Gemini tool-calling loop (`gemini-2.5-flash`) with strict guardrails:
  - **Max tool calls:** `25` per PR run (configurable via environment variable).
  - **Hard timeout:** `5 minutes`.
  - **Allowed browser tools:** `navigate`, `snapshot` (accessible DOM / interactive element summary), `click`, `fill`, `select`, `wait`, `screenshot`.
  - **Seeded Context:** System prompt provides `http://127.0.0.1:4173` and seeded demo credentials (`admin@cloudpulse.io` / `EnterprisePass123!`, `admin@dataspeak.ai` / `AdminPassword123!`).

### Passive Telemetry & Error Rules
- Passively records `console.error`, uncaught `pageerror`, and `4xx`/`5xx` HTTP responses per step.
- **Expected `4xx` exemption:** When a checklist step explicitly tests an error or authorization path (e.g., invalid credentials, `401`/`403`/`404`), `4xx` responses during that step are logged as informational rather than failing the step.
- Uncaught `pageerror` events and `5xx` responses always fail the step.

### Structured Report (`report.json`) & Exit Policy
- Emits `report.json`:
  - `overall_status`: `"pass" | "warn" | "fail"`
  - `steps[]`: `{ id, text, status: "pass" | "fail" | "blocked", summary, evidence, screenshot_path, console_errors[], network_errors[] }`
- **Exit / Gate Policy:**
  - Any step `fail`, agent timeout/crash, or Layer 1 failure → non-zero exit (fails the GitHub check).
  - `blocked` steps (e.g., requiring live Twilio/Stripe/external OAuth) → warning only; does not fail the check.
  - All steps `pass` (with zero or more `blocked`) → exit `0`.

---

## 6. PR Feedback & Developer Workflow

### Sticky PR Comment (`postComment.ts` / `actions/github-script`)
- Uses hidden marker `<!-- pr-browser-verify -->` to upsert a single comment per PR (avoiding comment spam across pushes).
- Comment contents:
  - Overall status badge (`PASS`, `PASS WITH WARNINGS`, `FAIL`)
  - Layer 1 Playwright smoke summary table
  - Layer 2 per-step checklist table (`Step | Status | Findings`)
  - Console / network error digest (if any)
  - Link to the workflow run and uploaded Playwright/agent screenshot artifacts (`actions/upload-artifact@v4`, 7-day retention)

### PR Template (`.github/PULL_REQUEST_TEMPLATE.md`)
- Adds a lightweight PR template with `## Summary` and `## Verification` (checkbox list) so every PR naturally feeds Layer 2.

---

## 7. Security & Cost Controls

- `GEMINI_API_KEY` is never exposed to fork PRs (`pull_request` events from forks do not receive repository secrets, and LLM steps are explicitly gated on `is_same_repo`).
- Backend runs with `ENVIRONMENT=development` strictly against an ephemeral SQLite DB inside the CI runner; never touches production or staging data.
- Tool-call cap (`25`), 5-minute timeout, and workflow concurrency cancellation prevent runaway LLM token spend.

---

## 8. Verification Plan (for Implementation Phase)

1. Run Layer 1 Playwright smoke suite locally against local backend + Vite preview.
2. Run unit tests for `parseChecklist` (valid headings, missing section fallback, expected `4xx` tagging) and sticky comment markdown formatting.
3. Validate `.github/workflows/pr-browser-verify.yml` syntax and test end-to-end on a PR with a `## Verification` checklist.
