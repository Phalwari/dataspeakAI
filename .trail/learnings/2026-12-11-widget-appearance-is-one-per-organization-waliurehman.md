---
title: "Widget appearance is one per organization, and website sync is a one-time draft where the AI only picks indices"
author: Waliurehman
date: 2026-12-11
branch: feat/chatbot-ui-upgrade
cost: { minutes: 48, tokens: 511669 }
id: l-5341cf20
scope: repo
status: active
src: agent
touches:
  - backend/schemas.py
  - backend/models.py
  - backend/migrations/versions/029_widget_appearance.py
  - backend/services/db_migration.py
  - tests/test_platform_console.py
  - backend/services/widget_appearance_service.py
  - backend/routers/widget.py
  - backend/services/widget_asset_service.py
  - backend/routers/chatbot_config.py
  - tests/test_widget_appearance.py
---

## Decided
- One widget appearance per organization (`chatbot_configs.appearance_json`, migration 029), not per widget key. The user chose this; per-key looks were left out of scope.
- "Sync with website" is a one-time import that returns a draft and saves nothing. It is not a live link to the site's styles. The user reviews, tweaks and saves.
- Sync = rules first, then an AI pick. The LLM sees only numbered candidate lists (hex colors, sanitized font names, logo paths stripped to safe characters), never page text, and answers with indices. Indices outside the lists are ignored, so a hostile page cannot inject values. Any AI failure (no keys, timeout, bad JSON) falls back to the rules pick, so sync never fails because of the AI.
- The site fetch pins the request to the IP it checked (Host header + SNI) and re-checks every redirect by hand. Checking the URL and then letting httpx resolve it again would leave a DNS-rebinding gap.
- Hiding "Powered by" needs a paid plan. This is enforced at write time (403 BRANDING_REMOVAL_REQUIRES_PAID_PLAN) and again at read time in `effective_appearance()`, so a downgrade brings the footer back without anyone re-saving.
- No custom CSS, only presets plus bounded fields. Every value is validated (hex colors, numeric ranges, a font allowlist, https or uploaded-asset image URLs), because the look is served to third-party sites.

## Tried and ruled out
- Loading Google Fonts with @font-face inside the widget's shadow root: it doesn't apply there. The font <link> goes in the host page's <head> instead (`ensureFont`).
- Normalizing the appearance on every keystroke in the editor: it trimmed spaces while the user typed. Normalization now runs only for the preview and on save.

## Watch out
- `schemas.WidgetAppearance` (backend) and `normalizeAppearance` in src/widget/appearance.ts must change together.
- After any change under src/widget/, rebuild and commit public/widget.js (`npm run build:widget`).
- `ALLOW_PRIVATE_SITE_SYNC_HOSTS=true` is only for local demo sites. It allows http and private IPs.

In the code: backend/services/widget_appearance_service.py, backend/services/site_theme_extractor.py, backend/services/net_safety.py, backend/routers/chatbot_config.py, src/widget/appearance.ts, src/widget/styles.ts.
