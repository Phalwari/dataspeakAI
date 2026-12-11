---
title: "A widget can have its own look as an independent copy, the proactive greeting starts off, and page rules poll the URL instead of patching history"
author: Waliurehman
date: 2026-12-11
branch: feat/chatbot-ui-upgrade
cost: { minutes: 59, tokens: 586732 }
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

## Tried and ruled out
- Patching the host page's `history.pushState` to notice SPA navigation: it changes a customer's page globally. The widget re-checks page rules on `popstate`, `hashchange` and a 1 s `location.pathname` poll instead. Page rules only hide the widget; they are not access control.
- One set of phone CSS for the real widget and the dashboard preview: the preview frame is narrower than 480 px and would always switch to the phone layout. Phone rules are emitted only for non-preview hosts, and the preview gets its own fill rule (`getWidgetStyles(a, {preview})`).

## Watch out
- In `FloatingWidgetPreview.tsx` the layout message must include `teaser`. Without it the bridge sets the teaser to `visibility:hidden`, and the greeting silently never shows in the dashboard preview.
- In `ChatbotWidgetPage.tsx` the preview session is tagged with its widget key id. Without the tag, switching or creating a widget renders the frame with the new key and the previous key's token, and `/api/widget/config` returns 403 until the next fetch.
- `schemas.WidgetAppearance` and `normalizeAppearance` (src/widget/appearance.ts) still change together, and `public/widget.js` is rebuilt after any src/widget/ change.

In the code: backend/routers/api_keys.py, backend/services/widget_appearance_service.py, backend/migrations/versions/030_widget_key_appearance.py, src/widget/pageRules.ts, src/widget/styles.ts, src/widget/ui/WidgetApp.tsx, src/app/pages/dashboard/FloatingWidgetPreview.tsx, src/app/pages/dashboard/ChatbotWidgetPage.tsx.
