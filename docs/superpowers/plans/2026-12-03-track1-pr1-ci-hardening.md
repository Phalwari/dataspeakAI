# Track 1 — PR 1: CI Hardening, Type Safety, Secret Fail-Close & Route Splitting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable full backend test execution and single-head Alembic checks in CI, add baseline frontend TypeScript checking, pin Python 3.11 dependencies, fail-close `SECRET_KEY` in production, and lazy-load the remaining 16 eagerly imported dashboard/admin routes.

**Architecture:** Pragmatic baseline hardening (Approach 1): keep standard `requirements.txt` + `requirements.lock` and `pytest` entrypoints, add a `strict: false` `tsconfig.json` so `tsc --noEmit` catches real compile/import bugs without a sprawling legacy refactor, enforce production `SECRET_KEY` validation in both `backend/auth.py` and `backend/main.py`, and convert eager page imports in `src/app/routes.ts` to React Router v7 `lazy()` routes.

**Tech Stack:** GitHub Actions, Python 3.11, Pytest, Alembic, Ruff, FastAPI, React 18, React Router v7, Vite 6, TypeScript 5.x, Vitest.

**Spec:** [docs/superpowers/specs/2026-12-03-track1-pr1-ci-hardening-design.md](../specs/2026-12-03-track1-pr1-ci-hardening-design.md)

---

## Global Constraints

- Never disable, skip, or delete failing tests to make CI green.
- Preserve `tests/conftest.py` isolation (`sqlite:///:memory:`, `EMBEDDING_WARMUP=false`, mocked LLM keys).
- Keep `pip install -r backend/requirements.txt` compatible with `render.yaml` and existing scripts.
- Preserve development/test fallback behavior when `ENVIRONMENT != "production"`.
- Use `backend`-relative imports (zero `from backend.` imports in `backend/` files) so CI running inside `./backend` passes.

## Review Focus

1. **Whitespace-only `SECRET_KEY` in production:** A `SECRET_KEY` like `"   "` in `ENVIRONMENT=production` must be rejected just like unset or default placeholder — pinned in Task 2 (`tests/test_secret_key_fail_close.py`).
2. **Direct `backend/auth.py` import in production:** Importing `backend/auth.py` directly (e.g. from a Celery worker or standalone script without importing `backend/main.py`) in `ENVIRONMENT=production` with missing/default `SECRET_KEY` must still raise `RuntimeError` — pinned in Task 2 (`tests/test_secret_key_fail_close.py`).
3. **Root `tests/` execution in CI:** Running `python -m pytest tests -q --ignore=tests/manual` from repo root in CI must not fail on missing `httpx` or cross-test state bleed — pinned in Task 6 (`.github/workflows/ci-cd.yml` + full local run).
4. **Lazy-loaded route aliases:** Lazy-loading `/dashboard/knowledge` and `/dashboard/widget` aliases in `src/app/routes.ts` must continue rendering `KnowledgeBasePage` and `ChatbotWidgetPage` cleanly without breaking named-export resolution — pinned in Task 4 (`npm run typecheck`, `npm test`, `npm run build`).
5. **Python 3.11 dependency pinning:** `backend/requirements.lock` and pinned `backend/requirements.txt` must not break `pip install -r` or `alembic heads` on Python 3.11 — pinned in Task 5 & Task 6.

---

### Task 1: Bootstrap Worktree & Record Pre-Change Baselines

**Files:**
- Read: `.agents/environment.json`
- Read: `package.json`
- Read: `backend/requirements.txt`

**Interfaces:**
- Produces: Installed `node_modules/` and `backend/venv/` (Python 3.11), plus recorded pre-change main JS chunk size and baseline `pytest` counts.

- [ ] **Step 1: Install frontend dependencies in the worktree**

Run: `cmd.exe /c "npm ci --no-audit --no-fund"`  
Expected: `node_modules/` installed cleanly with exit code 0.

- [ ] **Step 2: Create Python 3.11 virtual environment and install backend dependencies**

Run: `uv venv backend/venv --python 3.11 && uv pip install --python backend/venv/Scripts/python.exe -r backend/requirements.txt pytest httpx ruff` (or equivalent `python -m venv` + `pip install` if `uv` is unavailable).  
Expected: `backend/venv/Scripts/python.exe` exists with all dependencies installed.

- [ ] **Step 3: Record baseline Vite bundle size and backend test counts**

Run:
- `cmd.exe /c "npm run build"` (record main `dist/assets/index-*.js` size)
- `backend\venv\Scripts\python.exe -m pytest backend/tests -q`
- `backend\venv\Scripts\python.exe -m pytest tests -q --ignore=tests/manual`  
Expected: Baseline numbers recorded for comparison after Task 4 and Task 6.

---

### Task 2: Production `SECRET_KEY` Fail-Close (`T1-04`)

**Files:**
- Create: `tests/test_secret_key_fail_close.py`
- Modify: `backend/auth.py:1-12`
- Modify: `backend/main.py:29-42`

**Interfaces:**
- Produces:
  - `DEV_DEFAULT_SECRET_KEY = "dataspeakai-default-encryption-secret-key-32b"` in `backend/auth.py`
  - `validate_secret_key(secret: str | None, env: str | None) -> str` in `backend/auth.py` (raises `RuntimeError` when `env` is `"production"` case-insensitively and `secret` is `None`, whitespace-only, or equals `DEV_DEFAULT_SECRET_KEY`).

- [ ] **Step 1: Write the failing subprocess tests in `tests/test_secret_key_fail_close.py`**

```python
import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"


def _run_import(stmt: str, env_overrides: dict[str, str | None]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)
    for k, v in env_overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return subprocess.run(
        [sys.executable, "-c", stmt],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )


def test_auth_fails_closed_in_production_when_secret_missing():
    res = _run_import("import auth", {"ENVIRONMENT": "production", "SECRET_KEY": None})
    assert res.returncode != 0
    assert "RuntimeError" in res.stderr


def test_auth_fails_closed_in_production_when_secret_whitespace_or_default():
    for bad in ("   ", "dataspeakai-default-encryption-secret-key-32b"):
        res = _run_import("import auth", {"ENVIRONMENT": "production", "SECRET_KEY": bad})
        assert res.returncode != 0
        assert "RuntimeError" in res.stderr


def test_main_fails_closed_in_production_when_secret_missing_or_default():
    for bad in (None, "   ", "dataspeakai-default-encryption-secret-key-32b"):
        res = _run_import(
            "import main",
            {
                "ENVIRONMENT": "production",
                "WIDGET_HMAC_SECRET": "prod-widget-hmac-secret-64b-test",
                "SECRET_KEY": bad,
            },
        )
        assert res.returncode != 0
        assert "RuntimeError" in res.stderr


def test_auth_allows_fallback_in_development():
    res = _run_import(
        "import auth; assert bool(auth.SECRET_KEY)",
        {"ENVIRONMENT": "development", "SECRET_KEY": None},
    )
    assert res.returncode == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `backend\venv\Scripts\python.exe -m pytest tests/test_secret_key_fail_close.py -v`  
Expected: FAIL on production fail-close assertions (`returncode == 0` because `auth.py` generates a random key and `main.py` uses the default string).

- [ ] **Step 3: Implement `DEV_DEFAULT_SECRET_KEY` and `validate_secret_key` in `backend/auth.py` and wire into `backend/main.py`**

In `backend/auth.py`: define `DEV_DEFAULT_SECRET_KEY = "dataspeakai-default-encryption-secret-key-32b"` and `validate_secret_key(secret: str | None, env: str | None) -> str` that raises `RuntimeError` in `"production"` if `not secret or not secret.strip() or secret.strip() == DEV_DEFAULT_SECRET_KEY`, and otherwise returns `secret.strip()` or `secrets.token_hex(32)` in non-production. Set `SECRET_KEY = validate_secret_key(os.getenv("SECRET_KEY"), os.getenv("ENVIRONMENT"))`.  
In `backend/main.py`: import `validate_secret_key` from `auth` (or call it before `SECRET_KEY` usage) and validate `os.getenv("SECRET_KEY")` against `os.getenv("ENVIRONMENT")` so `ENVIRONMENT=production` fails closed on missing, blank, or default `SECRET_KEY` while non-production preserves the dev warning/fallback.

- [ ] **Step 4: Run test to verify it passes**

Run: `backend\venv\Scripts\python.exe -m pytest tests/test_secret_key_fail_close.py tests/test_nr1_platform_admin.py -v`  
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/test_secret_key_fail_close.py backend/auth.py backend/main.py
git commit -m "fix(security): fail-close SECRET_KEY in production mode (T1-04)"
```

---

### Task 3: TypeScript Baseline Gate (`T1-02`)

**Files:**
- Create: `tsconfig.json`
- Modify: `package.json`
- Modify: any `src/` files with surfaced TypeScript compile/import errors

**Interfaces:**
- Produces: `npm run typecheck` script (`tsc --noEmit`) and `tsconfig.json` (`strict: false`, `noEmit: true`, `skipLibCheck: true`, `include: ["src"]`).

- [ ] **Step 1: Install `typescript` devDependency and add `"typecheck"` script in `package.json`**

Run: `cmd.exe /c "npm install -D typescript"`  
Add `"typecheck": "tsc --noEmit"` to `package.json` `"scripts"`.

- [ ] **Step 2: Create `tsconfig.json`**

Create `tsconfig.json` with:
- `compilerOptions.target`: `"ES2022"`
- `compilerOptions.module`: `"ESNext"`
- `compilerOptions.moduleResolution`: `"bundler"`
- `compilerOptions.jsx`: `"react-jsx"`
- `compilerOptions.noEmit`: `true`
- `compilerOptions.skipLibCheck`: `true`
- `compilerOptions.strict`: `false`
- `compilerOptions.isolatedModules`: `true`
- `include`: `["src"]`

- [ ] **Step 3: Run `tsc --noEmit` and fix any surfaced real errors**

Run: `cmd.exe /c "npm run typecheck"`  
If any TypeScript compile or import errors surface, fix them cleanly in `src/` without weakening `noEmit: true` or excluding app files from `tsconfig.json`.

- [ ] **Step 4: Verify frontend typecheck, unit tests, and build pass**

Run:
- `cmd.exe /c "npm run typecheck"`
- `cmd.exe /c "npm test"`
- `cmd.exe /c "npm run build"`  
Expected: All three exit 0.

- [ ] **Step 5: Commit**

```bash
git add package.json package-lock.json tsconfig.json src/
git commit -m "chore(ci): add baseline TypeScript config and typecheck script (T1-02)"
```

---

### Task 4: Lazy-Load Remaining Dashboard & Admin Routes (`T1-05`)

**Files:**
- Modify: `src/app/routes.ts:1-185`

**Interfaces:**
- Consumes: `npm run typecheck`, `npm test`, `npm run build` from Task 3.
- Produces: Lazy-loaded React Router v7 routes for all 16 remaining dashboard/admin pages (`DashboardOverview`, `ChatPage`, `DatabasesPage`, `KnowledgeBasePage`, `/dashboard/knowledge`, `UploadDocumentsPage`, `BusinessInsightsPage`, `CsvAnalyticsPage`, `AIInsightsPage`, `ApiKeysPage`, `ChatbotWidgetPage`, `/dashboard/widget`, `UsagePage`, `LogsPage`, `SettingsPage`, `AdminPanel`).

- [ ] **Step 1: Convert the 16 remaining dashboard/admin page imports in `src/app/routes.ts` to `lazy()`**

Remove eager imports for those 14 page modules (covering 16 route entries including `/dashboard/knowledge` and `/dashboard/widget` aliases) and replace each `Component:` with:
```ts
async lazy() {
  const mod = await import("./pages/dashboard/ChatPage");
  return { Component: mod.ChatPage };
}
```
Keep `LandingPage`, `LoginPage`, `SignupPage`, `ForgotPasswordPage`, `EmailVerificationPage`, and `DashboardLayout` eagerly imported.

- [ ] **Step 2: Run typecheck, tests, and production builds; record bundle reduction**

Run:
- `cmd.exe /c "npm run typecheck"`
- `cmd.exe /c "npm test"`
- `cmd.exe /c "npm run build"`
- `cmd.exe /c "npm run build:widget"`  
Expected: All pass with 0 errors, and main `dist/assets/index-*.js` chunk size is measurably smaller than the Task 1 baseline.

- [ ] **Step 3: Commit**

```bash
git add src/app/routes.ts
git commit -m "perf(frontend): lazy-load remaining dashboard and admin routes (T1-05)"
```

---

### Task 5: Pin Python Dependencies & Generate Lockfile (`T1-03`)

**Files:**
- Modify: `backend/requirements.txt`
- Create: `backend/requirements.lock`

**Interfaces:**
- Consumes: `backend/venv` from Task 1.
- Produces: Version-pinned `backend/requirements.txt` and transitive `backend/requirements.lock` for Python 3.11.

- [ ] **Step 1: Capture verified Python 3.11 package versions from `backend/venv`**

Run: `backend\venv\Scripts\python.exe -m pip freeze` and inspect exact installed versions for every direct package listed in `backend/requirements.txt`.

- [ ] **Step 2: Pin direct dependencies in `backend/requirements.txt` and write `backend/requirements.lock`**

Pin each direct dependency in `backend/requirements.txt` to its verified version (preserving `alembic>=1.20.1` or exact pin compatible with `pip check`) and write the full transitive freeze (excluding test-only/lint-only tools if not in `requirements.txt`, or clearly documented) to `backend/requirements.lock`.

- [ ] **Step 3: Verify `pip check` and `alembic heads`**

Run:
- `backend\venv\Scripts\python.exe -m pip check`
- `pushd backend; ..\backend\venv\Scripts\python.exe -m alembic heads; popd`  
Expected: `No broken requirements found.` and single head `022_structured_conversation_context (head)`.

- [ ] **Step 4: Commit**

```bash
git add backend/requirements.txt backend/requirements.lock
git commit -m "chore(backend): pin Python 3.11 dependencies and add requirements.lock (T1-03)"
```

---

### Task 6: Wire Full CI Gate & Update Tracking Docs (`T1-01` + Handoff)

**Files:**
- Modify: `.github/workflows/ci-cd.yml:18-83`
- Modify: `CHANGELOG.md`
- Modify: `todo.md`

**Interfaces:**
- Consumes: `npm run typecheck` (Task 3), pinned `backend/requirements.txt` (Task 5), `tests/test_secret_key_fail_close.py` (Task 2).

- [ ] **Step 1: Update `.github/workflows/ci-cd.yml`**

In `backend-ci`:
- Install `httpx` alongside `ruff pip-audit pytest`.
- Add Alembic single-head check inside `./backend`: `alembic heads` must output 1 line.
- Keep `pytest tests` inside `./backend` (8 smoke tests).
- Add root full-suite step (`working-directory: .`): `python -m pytest tests -q --ignore=tests/manual`.

In `frontend-ci`:
- Add `npm run typecheck` before `npm test`.

- [ ] **Step 2: Run full local verification matching CI**

Run:
- `cmd.exe /c "npm run typecheck && npm test && npm run build && npm run build:widget"`
- `pushd backend; ..\backend\venv\Scripts\python.exe -m ruff check . --select E9,F63,F7,F82; ..\backend\venv\Scripts\python.exe -m ruff check tests/; ..\backend\venv\Scripts\python.exe -m pytest tests -q; popd`
- `backend\venv\Scripts\python.exe -m pytest tests -q --ignore=tests/manual`
- `trail.cmd check`  
Expected: All checks pass with 0 failures.

- [ ] **Step 3: Update `CHANGELOG.md` and `todo.md`**

- Add `Track 1 — PR 1 (T1-01–T1-05)` summary under `## [Unreleased]` in `CHANGELOG.md` (including measured bundle before/after sizes and test counts).
- Update `todo.md` `Selected phase work area` status to reflect `Track 1 — PR 1` completed and `Track 1 — PR 2 (T1-06, T1-07)` next.

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml CHANGELOG.md todo.md
git commit -m "ci: enable full root pytest suite, alembic head check, and typecheck gate (T1-01)"
```
