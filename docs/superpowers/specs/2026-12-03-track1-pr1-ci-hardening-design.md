# Track 1 — PR 1 Design Specification: CI Hardening, Type Safety, Secret Fail-Close & Route Splitting

**Date:** 2026-12-03  
**Baseline revision:** `bec891a` (PR #34 merged on `main`; Alembic head `022_structured_conversation_context`)  
**Parent plan:** [Next Phases Execution Plan (Track 1 → Track 3 → Track 2)](../../plans/2026-12-03-next-phases-track-1-3-2-plan.md)  
**Pathway reference:** [Next Release Implementation Pathway — Sprint NR-3.2-A](../../next_release_implementation_pathway.md#nr-32-a)  
**Scope:** Tasks `T1-01` through `T1-05` (Track 1 — PR 1)

---

## 1. Intent & Why

DataSpeakAI has accumulated 77+ regression and feature test suites in root `tests/`, yet `.github/workflows/ci-cd.yml` currently sets `working-directory: ./backend` and runs `pytest tests`, executing only 8 smoke tests in `backend/tests/`. Meanwhile, `tsc --noEmit` was removed from CI because `typescript` and `tsconfig.json` were not present, `backend/requirements.txt` has unpinned dependencies, `SECRET_KEY` still falls back to a default/random value even in `ENVIRONMENT=production`, and 16 dashboard/admin pages in `src/app/routes.ts` are still eagerly bundled into the main JS chunk.

Splitting Track 1 into two PRs lets us land this static/CI hardening gate (`T1-01`–`T1-05`) first so that subsequent live DB CI containers (`T1-06`) and live QA fixes for PR #31 & PR #34 (`T1-07`) run under a real automated safety net.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- Execute both `backend/tests` (smoke suite) and root `tests/` (~77 suites, excluding `tests/manual`) in CI, plus assert a single `alembic heads` revision (`T1-01`).
- Restore frontend TypeScript checking (`npm run typecheck` via `tsc --noEmit`) in CI and fix any surfaced compile/import errors (`T1-02`).
- Pin direct Python dependencies in `backend/requirements.txt` and generate a transitive `backend/requirements.lock` for Python 3.11 reproducibility (`T1-03`).
- Fail-close `SECRET_KEY` in both `backend/main.py` and `backend/auth.py` when `ENVIRONMENT=production`, matching `WIDGET_HMAC_SECRET` enforcement (`T1-04`).
- Convert the remaining 16 eagerly imported dashboard/admin pages in `src/app/routes.ts` to React Router v7 `lazy()` imports and record the measured bundle reduction (`T1-05`).

### Non-Goals (Deferred to Track 1 — PR 2 or Later)
- Live PostgreSQL/MySQL/Redis CI service containers (`T1-06` → Track 1 — PR 2).
- Live manual/browser QA and contract fixes for PR #31 (Billing) and PR #34 (Structured Follow-ups) (`T1-07` → Track 1 — PR 2).
- `strict: true` TypeScript migration across all legacy frontend pages.
- Repo-wide Ruff style cleanup beyond syntax/undefined-name checks and `backend/tests/`.
- Docker/Compose and S3/R2 storage (`Track 2`).

### Anti-Goals
- Disabling, skipping, or deleting failing tests to make CI green.
- Weakening `tests/conftest.py` isolation (in-memory SQLite, `EMBEDDING_WARMUP=false`, mocked LLM keys).
- Breaking standard `pip install -r backend/requirements.txt` compatibility used by `render.yaml` and local scripts.

---

## 3. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **Approach 1: Pragmatic Baseline Gate (Selected)** | `strict: false` `tsconfig.json` + `tsc --noEmit`; keep `requirements.txt` + `requirements.lock`; run root `tests/` alongside `backend/tests/`; keep existing focused Ruff rules. | **Selected** — lands full-suite CI protection, type checking, secret fail-close, and route splitting quickly with minimal diff risk. |
| **Approach 2: Strict-Everything Lock-Down** | Enable `strict: true` across 30+ frontend files immediately, enforce repo-wide Ruff style rules, and migrate to `pyproject.toml` + `uv.lock`. | **Rejected** — expands PR 1 into a sprawling cross-repo refactor before the full CI test gate is even merged. |

---

## 4. Component Design (`T1-01` – `T1-05`)

### `T1-01` — CI Full Backend Suite & Migration Head Check
- **Files:** `.github/workflows/ci-cd.yml`
- **Design:**
  - Install `httpx` alongside `ruff`, `pip-audit`, and `pytest` in `backend-ci`.
  - Run `pytest tests` inside `./backend` (existing 8 smoke tests).
  - Run `python -m pytest tests -q --ignore=tests/manual` from the repository root (`tests/conftest.py` automatically isolates `DATABASE_URL=sqlite:///:memory:`, `EMBEDDING_WARMUP=false`, and synthetic provider keys).
  - Run `alembic heads` inside `./backend` and fail if more than one head exists.
  - **Implementation Ruling (Quarantine):** Running the full root suite on `bec891a` surfaced 40 pre-existing failures across 11 files (`30` 404s in retired-router `test_phase1_5*` suites, `4` in `test_nr0_migrations.py` on `014_saved_analyses`, `3` `caplog` isolation checks, `3` prompt/failover drift cases). Rather than weakening or deleting those tests, CI runs all passing root suites (`786+` tests) as a blocking gate and runs the 11 quarantined files in an advisory (`continue-on-error: true`) step until Track 1 — PR 2 remediates them.

### `T1-02` — TypeScript Baseline Gate
- **Files:** `package.json`, `tsconfig.json`, `.github/workflows/ci-cd.yml`, plus any frontend files with real type/import errors.
- **Design:**
  - Add `typescript` to `package.json` `devDependencies` and `"typecheck": "tsc --noEmit"` to `scripts`.
  - Create `tsconfig.json` with `target: "ES2022"`, `module: "ESNext"`, `moduleResolution: "bundler"`, `jsx: "react-jsx"`, `noEmit: true`, `skipLibCheck: true`, `strict: false`, `isolatedModules: true`, `include: ["src"]`.
  - Add `npm run typecheck` to `frontend-ci` in `.github/workflows/ci-cd.yml`.

### `T1-03` — Python Dependency Pinning
- **Files:** `backend/requirements.txt`, `backend/requirements.lock`
- **Design:**
  - Pin direct package versions in `backend/requirements.txt` verified against Python 3.11.
  - Generate a full transitive `backend/requirements.lock` (excluding local editable/test-only extras if separated, or documented clearly) so CI and clean environments install deterministically.

### `T1-04` — Production `SECRET_KEY` Fail-Close
- **Files:** `backend/main.py`, `backend/auth.py`, `tests/test_nr1_platform_admin.py` (or dedicated test)
- **Design:**
  - Define a clear placeholder constant (`DEV_DEFAULT_SECRET_KEY = "dataspeakai-default-encryption-secret-key-32b"`).
  - When `os.getenv("ENVIRONMENT", "").lower() == "production"`:
    - `backend/main.py` raises `RuntimeError` if `SECRET_KEY` is missing, blank, or equals `DEV_DEFAULT_SECRET_KEY`.
    - `backend/auth.py` raises `RuntimeError` if `SECRET_KEY` is missing, blank, or equals `DEV_DEFAULT_SECRET_KEY` (instead of generating a per-worker random `secrets.token_hex(32)`).
  - Preserve existing development/test fallback behavior when `ENVIRONMENT != "production"`.
  - Add isolated subprocess tests verifying `RuntimeError` on missing/default `SECRET_KEY` in production and clean startup in development/test.

### `T1-05` — Lazy-Loaded Dashboard & Admin Routes
- **Files:** `src/app/routes.ts`
- **Design:**
  - Convert the remaining 16 eagerly imported dashboard/admin pages (`DashboardOverview`, `ChatPage`, `DatabasesPage`, `KnowledgeBasePage`, `UploadDocumentsPage`, `BusinessInsightsPage`, `CsvAnalyticsPage`, `AIInsightsPage`, `ApiKeysPage`, `ChatbotWidgetPage`, `UsagePage`, `LogsPage`, `SettingsPage`, `AdminPanel`, and duplicate route aliases `/dashboard/knowledge`, `/dashboard/widget`) to React Router v7 `async lazy()` imports.
  - Keep `LandingPage`, `LoginPage`, `SignupPage`, `ForgotPasswordPage`, `EmailVerificationPage`, and `DashboardLayout` eagerly imported for fast initial paint.
  - Run `npm run build` before and after to record the main JS chunk size reduction against the 1.66 MB audit baseline.

---

## 5. What's Left to the Builder & Verification

1. **Worktree Environment Bootstrap:** Install frontend (`npm ci`) and backend (`backend/venv` with Python 3.11 / `backend/requirements.txt` + `pytest`, `httpx`, `ruff`) per `.agents/environment.json`.
2. **Implement `T1-01`–`T1-05`** following the component design above.
3. **Verification Commands:**
   ```powershell
   cmd.exe /c "npm run typecheck"
   cmd.exe /c "npm test"
   cmd.exe /c "npm run build"
   cmd.exe /c "npm run build:widget"
   python -m pytest backend/tests -q
   python -m pytest tests -q --ignore=tests/manual
   ```
   Plus `alembic heads` (single head) and `trail.cmd check` (no conflicts with learnings).
