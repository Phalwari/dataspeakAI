# Production QA Polish Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the four production QA issues (Overview vs Knowledge Base soft-deleted document count, Knowledge Base narrow-viewport toolbar/filename layout, Chat suggested-question Markdown markers, and Landing Page hero `<h1>` first-paint delay).

**Architecture:** Four small, independent, in-place fixes across `backend/routers/analytics.py`, `src/app/pages/dashboard/ChatPage.tsx`, `src/app/pages/dashboard/KnowledgeBasePage.tsx`, and `src/app/pages/LandingPage.tsx`, each pinned by a focused regression test in `tests/` or `src/app/`.

**Tech Stack:** Python 3 / FastAPI / SQLAlchemy / Pytest; React 18 / TypeScript / Tailwind CSS v4 / Vitest + Testing Library.

**Spec:** [2026-12-16-prod-qa-polish-fixes-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/update_trail_main_branch_v2/docs/superpowers/specs/2026-12-16-prod-qa-polish-fixes-design.md)

## Global Constraints
- Preserve existing tenant isolation and `AnalyticsOverviewResponse` schema.
- Keep `KnowledgeBasePage` table fitting inside its card without unwanted horizontal scroll.
- Keep `LandingPage` reduced-motion (`data-still`) and accessibility attributes intact.
- Use `python -m pytest` (not bare `pytest`) and `npx vitest run` for test verification; run `trail.cmd check` before committing.

## Review Focus
- Soft-deleted documents with `is_deleted=True` must not inflate `uploaded_documents` in `/api/overview`, while active documents (`is_deleted=False`) still count.
- Chat suggestions containing inline `**bold**`, `__bold__`, `*italic*`, or `` `code` `` markers — as well as snake_case identifiers like `total_revenue` or arithmetic `2 * 3` — must strip Markdown formatting without mangling underscores inside identifiers or spaces around `*`.
- `KnowledgeBasePage` must keep `+ Upload Documents` inside a wrapping flex toolbar and render the `Private` / `Widget Published` badge stacked beneath the filename rather than inline.
- `LandingPage` hero `<h1>` must not apply staggered `.lx-rise` opacity-0 animation delays to its headline words while keeping `.lx-glow-word` styling intact.
- Existing `KpiCards.pages.test.tsx` and `test_phase1_dashboard_wiring_regression.py` suites must remain green.

---

### Task 1: Exclude soft-deleted documents from Overview count

**Files:**
- Modify: `backend/routers/analytics.py:1600-1610`
- Test: `tests/test_phase1_dashboard_wiring_regression.py`

**Interfaces:**
- Consumes: `models.Document.is_deleted` (SQLAlchemy Boolean column)
- Produces: `GET /api/overview` returning `uploaded_documents` counting only `is_deleted == False` rows for `tenant_id`

- [ ] **Step 1: Write the failing test**

Add `test_analytics_overview_excludes_soft_deleted_documents(test_environment)` to `tests/test_phase1_dashboard_wiring_regression.py` that inserts a `models.Document` with `is_deleted=True` for Tenant 1, calls `GET /api/overview`, and asserts `data["uploaded_documents"] == 1` (the active doc only, not 2).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_phase1_dashboard_wiring_regression.py -k test_analytics_overview_excludes_soft_deleted_documents -v`
Expected: FAIL with `assert 2 == 1`

- [ ] **Step 3: Filter `models.Document.is_deleted == False` in `get_analytics_overview`**

In `backend/routers/analytics.py:1604`, add `models.Document.is_deleted == False` to the `db.query(models.Document).filter(...)` query.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_phase1_dashboard_wiring_regression.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/routers/analytics.py tests/test_phase1_dashboard_wiring_regression.py
git commit -m "fix(analytics): exclude soft-deleted documents from overview count"
```

---

### Task 2: Strip inline Markdown from Chat suggested follow-up chips

**Files:**
- Modify: `src/app/pages/dashboard/ChatPage.tsx:454-486`
- Test: `src/app/pages/dashboard/ChatPage.suggestions.test.ts`

**Interfaces:**
- Produces: exported `stripSuggestionMarkdown(text: string): string` in `src/app/pages/dashboard/ChatPage.tsx`, applied to all suggestions returned by `getMessageSuggestions`

- [ ] **Step 1: Write the failing test**

Create `src/app/pages/dashboard/ChatPage.suggestions.test.ts` importing `stripSuggestionMarkdown` and asserting:
- `"What are the **monthly sales trends** within each year?"` → `"What are the monthly sales trends within each year?"`
- `` "Compare __net_revenue__ and `avg_order_value` for *Q4*?" `` → `"Compare net_revenue and avg_order_value for Q4?"`
- `"How does total_revenue compare for 2 * 3 regions?"` → `"How does total_revenue compare for 2 * 3 regions?"` (preserves snake_case underscores and spaced multiplication)

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/app/pages/dashboard/ChatPage.suggestions.test.ts`
Expected: FAIL (`stripSuggestionMarkdown` not exported)

- [ ] **Step 3: Implement `stripSuggestionMarkdown(text: string): string` and apply in `getMessageSuggestions`**

Export `stripSuggestionMarkdown` from `src/app/pages/dashboard/ChatPage.tsx` (stripping `**...**`, `__...__`, `` `...` ``, and non-space-bounded `*...*` / `_..._` pairs, collapsing extra spaces) and map every return branch in `getMessageSuggestions` through it.

- [ ] **Step 4: Run test to verify it passes**

Run: `npx vitest run src/app/pages/dashboard/ChatPage.suggestions.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/ChatPage.tsx src/app/pages/dashboard/ChatPage.suggestions.test.ts
git commit -m "fix(chat): strip inline markdown markers from suggested follow-up chips"
```

---

### Task 3: Fix Knowledge Base toolbar overflow and stacked visibility badge

**Files:**
- Modify: `src/app/pages/dashboard/KnowledgeBasePage.tsx:386-462`
- Test: `src/app/pages/dashboard/KnowledgeBasePage.layout.test.tsx`

**Interfaces:**
- Modifies: `KnowledgeBasePage` JSX layout for the `Documents` card header toolbar and `File Name` table cell

- [ ] **Step 1: Write the failing test**

Create `src/app/pages/dashboard/KnowledgeBasePage.layout.test.tsx` rendering `KnowledgeBasePage` with mocked `/api/documents` and `/api/keys/widget` responses (one published doc with a long filename, one private doc) and asserting:
- The toolbar container wrapping `Search documents...` and `Upload Documents` has `flex-wrap`.
- The `Widget Published` / `Private` badge is rendered in a sibling container below the filename row (not inline inside the filename `flex items-center` row), and the `File Name` cell keeps a readable `min-w-[180px]`.

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/app/pages/dashboard/KnowledgeBasePage.layout.test.tsx`
Expected: FAIL

- [ ] **Step 3: Update toolbar and `File Name` cell in `KnowledgeBasePage.tsx`**

In `src/app/pages/dashboard/KnowledgeBasePage.tsx`:
- Change header row to `flex flex-wrap items-center justify-between gap-3` and the controls container to `flex flex-wrap items-center gap-2 sm:gap-3` with a responsive search input (`w-full sm:w-56 md:w-64`).
- In the `File Name` `<TableCell>`, give it `font-medium min-w-[180px] max-w-[320px]`, keep the icon + `<span className="min-w-0 truncate" title={doc.name}>{doc.name}</span>` on line 1, and render the `Widget Published` / `Private` badge on line 2 (`mt-1 flex items-center gap-1.5`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `npx vitest run src/app/pages/dashboard/KnowledgeBasePage.layout.test.tsx src/app/pages/dashboard/KpiCards.pages.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/KnowledgeBasePage.tsx src/app/pages/dashboard/KnowledgeBasePage.layout.test.tsx
git commit -m "fix(kb): prevent toolbar clipping and stack visibility badges below filenames"
```

---

### Task 4: Render Landing Page hero `<h1>` immediately on first paint

**Files:**
- Modify: `src/app/pages/LandingPage.tsx:300-316`
- Test: `src/app/pages/LandingPage.hero.test.tsx`

**Interfaces:**
- Modifies: `LandingPage` hero `<h1>` markup (removes `.lx-rise` staggered opacity-0 delays on headline words while preserving `.lx-glitch` and `.lx-glow-word`)

- [ ] **Step 1: Write the failing test**

Create `src/app/pages/LandingPage.hero.test.tsx` rendering `LandingPage` inside `MemoryRouter` and asserting:
- `getByRole("heading", { level: 1 })` contains `"Your data."` and `"Beyond limits."`.
- None of the spans inside `<h1>` carry the `lx-rise` class or an inline `animationDelay` style.
- The `Beyond` and `limits.` spans preserve `lx-glow-word`.

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/app/pages/LandingPage.hero.test.tsx`
Expected: FAIL (`lx-rise` / `animationDelay` present on `<h1>` spans)

- [ ] **Step 3: Remove `.lx-rise` and `animationDelay` from hero `<h1>` spans in `LandingPage.tsx`**

Update `src/app/pages/LandingPage.tsx:302-308` so the `<h1>` words render immediately on first paint while retaining `className="lx-glitch"` and `className="lx-glow-word"` on `"Beyond"` and `"limits."`. Tighten the eyebrow/lead `.lx-rise` delay (`animationDelay: '.15s'` on `.lx-hero-lead`) so the hero settles smoothly without a blank gap.

- [ ] **Step 4: Run tests and Trail check**

Run:
- `npx vitest run src/app/pages/LandingPage.hero.test.tsx`
- `trail.cmd check`
Expected: PASS and 0 Trail conflicts.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/LandingPage.tsx src/app/pages/LandingPage.hero.test.tsx
git commit -m "fix(landing): render hero headline immediately on first paint"
```
