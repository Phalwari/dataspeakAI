# Production QA Polish Fixes — Short Design Doc

**Date:** 2026-12-16
**Scope:** Small change (4 targeted fixes surfaced during `v1.8.2` production QA on `dataspeak.live` / `app.dataspeak.live`)

## Intent & Why
Resolve four minor correctness and visual polish issues found during the `HP2-R1` production verification pass so the live workspace is consistent and readable before starting `HP2-3`.

## Goals, Non-Goals, Anti-Goals
- **Goals:**
  1. Make Dashboard Overview `uploaded_documents` match Knowledge Base's active document count (`is_deleted == False`).
  2. Prevent `+ Upload Documents` toolbar clipping and filename truncation on `/dashboard/knowledge-base` at narrower desktop/tablet widths.
  3. Strip raw Markdown formatting markers from `/dashboard/chat` suggested follow-up chips (both label and input insertion).
  4. Make the `dataspeak.live` hero `<h1>` (*"Your data. Beyond limits."*) visible immediately on first paint.
- **Non-Goals:** Full `KnowledgeBasePage` table redesign (deferred to `HP2-4`), backend LLM prompt rewrites for suggestions, or changing landing page visual aesthetic.
- **Anti-Goals:** Introducing horizontal page overflow, breaking existing KPI/chat tests, or altering soft-delete semantics in `documents.py`.

## Constraints
- Preserve existing tenant isolation and API response schemas (`AnalyticsOverviewResponse`).
- Keep `KnowledgeBasePage` table fitting inside its card without unwanted horizontal scroll.
- Keep `LandingPage` reduced-motion (`data-still`) and accessibility attributes intact.

## Approaches Considered
1. **Targeted in-place fixes + regression tests (Picked):** Minimal, low-risk edits to the 4 affected files with unit/component tests for each fix. Fits a pre-`HP2-3` polish pass without colliding with `HP2-4`.
2. **Defer UI fixes to `HP2-4` and only patch backend count:** Leaves visible UI defects in production until `HP2-4` ships.
3. **Render Markdown HTML inside suggestion chips:** Leaves literal `**...**` when clicked into the plain-text chat `<textarea>`.

## Approved Design
1. **`backend/routers/analytics.py` (`get_analytics_overview`):** Filter `models.Document.is_deleted == False` when counting `uploaded_documents`.
2. **`src/app/pages/dashboard/KnowledgeBasePage.tsx`:** Wrap the `Documents` card header toolbar (`flex-wrap gap-3`, responsive search input width) so `+ Upload Documents` never clips; stack the `Private` / `Widget Published` badge directly beneath the filename inside the `File Name` cell with a readable `min-w-[180px]` so filenames stay legible.
3. **`src/app/pages/dashboard/ChatPage.tsx`:** Add a pure `stripSuggestionMarkdown(text: string): string` helper (stripping `**`, `__`, `` ` ``, and paired `*...*` / `_..._` while preserving literal text) and apply it inside `getMessageSuggestions` so both chip display and click-to-populate text are clean plain text.
4. **`src/app/pages/LandingPage.tsx`:** Render the hero `<h1>` words visible on first paint without staggered `.lx-rise` opacity-0 delays so the headline is immediately readable above `Get started`.

## Left to the Builder
- Exact utility classes for responsive toolbar wrapping and stacked badge spacing.
- Regression tests in `tests/` (pytest) and `src/app/` (vitest).
