---
title: "A widget can have its own look as an independent copy, the proactive greeting starts off, and page rules poll the URL instead of patching history"
author: Waliurehman
date: 2026-12-11
branch: feat/chatbot-ui-upgrade
cost: { minutes: 86, tokens: 735440 }
id: l-fa66221b
scope: repo
status: active
replaces: l-5341cf20
src: agent
touches:
  - backend/schemas.py
  - backend/models.py
  - backend/migrations/versions/030_widget_key_appearance.py
  - backend/services/db_migration.py
  - backend/services/widget_appearance_service.py
  - backend/routers/chatbot_config.py
  - backend/routers/widget.py
  - backend/routers/api_keys.py
  - tests/test_widget_appearance.py
  - src/widget/appearance.ts
---

## Decided
- The organization look still lives in `chatbot_configs.appearance_json` (029). A widget key can now have its own look (`widget_keys.appearance_json`, `widget_title`, `greeting_message`, migration 030). The user chose an **independent full copy**: it is copied from the organization look once, and later organization edits never reach it. NULL means the widget follows the organization. A field-by-field merge was ruled out to keep "what will this site show" obvious.
- Behavior (teaser, sound, phones, page rules) sits inside the appearance JSON, so a widget's own look also carries its own page rules and greeting text. Every behavior field has a default, so phase-1 JSON without a `behavior` block still parses.
- The proactive greeting and the chime are **off until an organization turns them on**. The user chose this so existing customer sites don't suddenly change. The old `welcome_delay`/`sound_enabled` columns are only kept in step on save, for old readers.
- Website sync stays a one-time draft where the AI only picks indices from numbered candidate lists (unchanged from phase 1). Fetches stay pinned to the checked IP, with redirects re-checked by hand.
- The branding gate is shared (`assert_branding_allowed`) and applies to both the organization PUT and the per-key PUT, and again at read time in `effective_appearance()`.
- Kept the 8 s limit on the sync AI pick and its silent fall back to the rules pick. The rules result was good in live testing, and a longer wait would hold the editor's Sync button for the full provider fallback chain.

## Tried and ruled out
- Patching the host page's `history.pushState` to notice SPA navigation: it changes a customer's page globally. The widget re-checks page rules on `popstate`, `hashchange` and a 1 s `location.pathname` poll instead. Page rules only hide the widget; they are not access control.
- One set of phone CSS for the real widget and the dashboard preview: the preview frame is narrower than 480 px and would always switch to the phone layout. Phone rules are emitted only for non-preview hosts, and the preview gets its own fill rule (`getWidgetStyles(a, {preview})`).
- Blaming the sync code for "Rules picked": a direct gateway call with purpose "widget_theme_sync" took 12-14 s on a dev machine. Gemini timed out first (~11-12 s, no request logged), then the Groq model llama-3.1-8b-instant returned 404, and only the next Groq model answered. Chat survives because its own time limit is longer.

## Watch out
- In `FloatingWidgetPreview.tsx` the layout message must include `teaser`. Without it the bridge sets the teaser to `visibility:hidden`, and the greeting silently never shows in the dashboard preview.
- In `ChatbotWidgetPage.tsx` the preview session is tagged with its widget key id. Without the tag, switching or creating a widget renders the frame with the new key and the previous key's token, and `/api/widget/config` returns 403 until the next fetch.
- `schemas.WidgetAppearance` and `normalizeAppearance` (src/widget/appearance.ts) still change together, and `public/widget.js` is rebuilt after any src/widget/ change.

In the code: backend/routers/api_keys.py, backend/services/widget_appearance_service.py, backend/migrations/versions/030_widget_key_appearance.py, src/widget/pageRules.ts, src/widget/styles.ts, src/widget/ui/WidgetApp.tsx, src/app/pages/dashboard/FloatingWidgetPreview.tsx, src/app/pages/dashboard/ChatbotWidgetPage.tsx.
- When sync shows "Rules picked", check the server log for "Widget theme AI pick skipped: TimeoutError" and time a plain gateway call before changing the extractor.
- A test page without a mobile viewport meta tag renders 980 px wide in phone emulation, so the widget's phone rules correctly do not apply; add the tag before judging phone layouts.

In the code: backend/services/site_theme_extractor.py (AI_PICK_TIMEOUT_SECONDS = 8.0), backend/services/llm_generation_service.py (provider order, llama-3.1-8b-instant in the fast-model lists), .env.example GROQ_FAST_MODEL.
