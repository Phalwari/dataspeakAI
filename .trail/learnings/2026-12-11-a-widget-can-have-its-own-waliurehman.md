---
title: "A widget can have its own look as an independent copy, the proactive greeting starts off, and page rules poll the URL instead of patching history"
author: Waliurehman
date: 2026-12-11
branch: feat/chatbot-ui-upgrade
cost: { minutes: 155, tokens: 1231534 }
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
- The open chat in the dashboard preview closes only from its close buttons (header or launcher) or Esc, because the user edits the look with the chat open and closing on every scroll or click hid the preview they were checking. The user asked for this explicitly.
- Esc still closes it, because the real widget closes on Esc and keyboard users need a way out.
- The user chose "shrink to fit" for dragging the open preview: the panel takes the room between the launcher and the screen edge (at most its saved height, at least 280 px) and flips to the other side of the launcher when its side gets shorter than 280 px. Reason: on a laptop the full-height panel plus launcher (about 750 px) filled the window, so the open widget could only move sideways.
- After a flip the panel stays on its new side until that side is too short, because flipping back as soon as the old side had room made the panel jump while dragging.
- The user rejected the shrink-to-fit panel ("I don't want it stretchable, I want a fixed width and height like premium products"). This replaces the shrink-to-fit choice recorded in the 2026-12-11 widget learning.
- The open preview is now a card with a fixed size: the saved width, and the saved height capped at 70% of the window (but at least 280 px). The height depends only on the window, never on where the card is, so it does not change while the card is dragged.
- Dragging the open preview moves the card itself, clamped 8 px inside the window. The launcher follows: it sits below the card, or above it when there is no room below. It stays on its current side while that side still fits, so it does not hop back and forth.
- Close only with × or Esc (unchanged).
- In the code: `_join_transcript_pieces()` in `backend/services/voice/providers.py`, used by `GeminiLiveVoiceProvider._flush_user_buf`.
- Gemini Live's `inputTranscription` pieces start every new word with a space (" What", " time"). A piece with no leading space continues the previous word (" o" + "pen"). So the pieces are concatenated as they are, then repeated spaces are collapsed and the space before ?!.,;: is removed.
- The voice call overlay (`VoiceCallModal.tsx`) uses classes styled in `voiceCallCss()` in `src/widget/styles.ts`, not inline colors. Every color, font and radius comes from the `--ds-*` variables, so a call matches each brand, including dark mode.
- Its header also carries the `.dataspeak-header` class, so the gradient, solid and minimal header styles apply to it with no extra rules.
- The status color is one `--ds-state` variable, set per `data-state` (listening, speaking, thinking, muted, error). The orb ring scales with the caller's mic level.
- The hang-up button keeps `aria-label="Hang up call"` in every state.
- The agent's reply pieces get a space only at a piece boundary after `.!?` (`_join_spoken_pieces`), never with a regex over the whole text, so "U.S.A" and "$4.50" inside a piece are left alone.
- `backend/services/voice/voices.py` is the single voice catalog. The stored `voice_name` stays an Edge-TTS id, because the cascaded engine speaks with it, and each entry names its Gemini Live and Azure Realtime voice. `_map_gemini_voice_name` and `_map_azure_voice_name` read the catalog first.
- `POST /api/voice/preview` opens a session through the same `VoiceProviderRouter` that calls use, then says the greeting through `trigger_greeting`. That way the sample is the voice callers really hear. A separate TTS service would not match Azure or Gemini.
- Recent samples are kept in an in-memory cache, and each organization gets 8 new samples per minute. This is because every new sample opens a realtime session.
- `_twilio_numbers()` in `backend/routers/voice.py` decides which side is ours. When `Direction` starts with "outbound" (calls placed through the REST API, such as the dashboard test call), our Twilio number is in `From` and the person called is in `To`. The incoming webhook and the connect-action both use it.
- The test call sends Twilio the same `/api/voice/twilio/incoming` URL as a real inbound call, so it exercises the real phone path. There is no separate outbound flow to keep in sync.
- `PUBLIC_API_BASE_URL` gives the address Twilio used (a tunnel or proxy). Twilio signs that public URL, not `http://localhost:8000/...`, so the signature check and the stream and action URLs are rebuilt from it.
- `services/connection_cleanup.detach_connection_dependents()` runs before deleting a `DatabaseConnection`, in both `routers/databases.py` and `routers/connections.py`.
  - Unlink: `query_logs` (the monthly quota counts these rows, so they are never deleted), `dashboard_layouts`, connector installations, and alert rules' `kpi_id`.
  - Delete: `user_database_access`, `schema_registry`, `kpi_definitions` (their `connection_id` is NOT NULL).
- The fix is in code, not a migration. Migration 001 builds the schema from `models.py`, where these FKs have no `ondelete`. Their constraint names on Postgres were never declared, so changing the constraints in place is riskier than clearing the rows.

## Tried and ruled out
- Patching the host page's `history.pushState` to notice SPA navigation: it changes a customer's page globally. The widget re-checks page rules on `popstate`, `hashchange` and a 1 s `location.pathname` poll instead. Page rules only hide the widget; they are not access control.
- One set of phone CSS for the real widget and the dashboard preview: the preview frame is narrower than 480 px and would always switch to the phone layout. Phone rules are emitted only for non-preview hosts, and the preview gets its own fill rule (`getWidgetStyles(a, {preview})`).
- Blaming the sync code for "Rules picked": a direct gateway call with purpose "widget_theme_sync" took 12-14 s on a dev machine. Gemini timed out first (~11-12 s, no request logged), then the Groq model llama-3.1-8b-instant returned 404, and only the next Groq model answered. Chat survives because its own time limit is longer.
- Closing the preview on any outside pointerdown, page scroll, or a click on the frame's transparent margin: removed because scrolling the editor closed the chat in the middle of an edit.
- Keeping the panel at full height while dragging: offered and declined, because it leaves only 50-150 px of vertical travel on a laptop screen.
- Locking dragging while the chat is open: offered and declined.
- Shrink-to-fit, where the panel took the room between the launcher and the screen edge and flipped sides: the user found the changing height cheap-looking.
- Keeping the full saved height (600 px): on a laptop, the panel plus the launcher filled the window, so the open widget could only move sideways.
- Stripping each piece and joining with " ", which is what the code did before. Live browser calls stream real-time 20 ms mic frames, Gemini then splits words across pieces, and the transcript read "What time do you o pen on Su nday ?". Sending a whole WAV in 100 ms chunks gave whole-word pieces, which hid the bug.
- Leaving the old mapping in place: every `en-*Neural` name fell back to Gemini "Aoede", so the five options in the dropdown sounded the same on Gemini Live. Measured pitch now: female voices 255–293 Hz, male voices 144–187 Hz.
- Leaving the lookup on `To` only: on a call Twilio placed, `To` is the user's phone, so no config matched and the call heard "This support number is not active."
- Testing the delete on plain SQLite: it doesn't enforce foreign keys, so the delete "worked" locally while production Postgres returned a 500 ("Failed to delete database").

## Watch out
- In `FloatingWidgetPreview.tsx` the layout message must include `teaser`. Without it the bridge sets the teaser to `visibility:hidden`, and the greeting silently never shows in the dashboard preview.
- In `ChatbotWidgetPage.tsx` the preview session is tagged with its widget key id. Without the tag, switching or creating a widget renders the frame with the new key and the previous key's token, and `/api/widget/config` returns 403 until the next fetch.
- `schemas.WidgetAppearance` and `normalizeAppearance` (src/widget/appearance.ts) still change together, and `public/widget.js` is rebuilt after any src/widget/ change.

In the code: backend/routers/api_keys.py, backend/services/widget_appearance_service.py, backend/migrations/versions/030_widget_key_appearance.py, src/widget/pageRules.ts, src/widget/styles.ts, src/widget/ui/WidgetApp.tsx, src/app/pages/dashboard/FloatingWidgetPreview.tsx, src/app/pages/dashboard/ChatbotWidgetPage.tsx.
- When sync shows "Rules picked", check the server log for "Widget theme AI pick skipped: TimeoutError" and time a plain gateway call before changing the extractor.
- A test page without a mobile viewport meta tag renders 980 px wide in phone emulation, so the widget's phone rules correctly do not apply; add the tag before judging phone layouts.

In the code: backend/services/site_theme_extractor.py (AI_PICK_TIMEOUT_SECONDS = 8.0), backend/services/llm_generation_service.py (provider order, llama-3.1-8b-instant in the fast-model lists), .env.example GROQ_FAST_MODEL.
- Do not add outside-click or scroll-to-close back to the preview or the widget, otherwise the editor goes back to hiding the chat during edits; it was the user's explicit choice.

In the code: src/app/pages/dashboard/FloatingWidgetPreview.tsx (the open-state effect listens only for Escape; the srcdoc bridge's pointerdown handler no longer calls close()).
- Playwright's mouse cannot drive drags inside the sandboxed preview frame when the dashboard host has a non-100% Chrome zoom; send the bridge's own dragStart/drag/dragEnd postMessages from inside the frame to test the dashboard layout instead.

In the code: src/app/pages/dashboard/FloatingWidgetPreview.tsx (layoutFor's open branch, MIN_PANEL_H = 280, Layout.above, and moveDrag updating the placement after a flip).
- In the code: `cardHeight()` and `PANEL_SHARE` in `src/app/pages/dashboard/FloatingWidgetPreview.tsx`. `moveDrag` returns early for the open, non-phone card, and drives `pos` (the launcher) from the card position. `layoutFor` then puts the card back on the `placement.above` side. Keep the two in agreement, or the card jumps on release.
- The bridge blocks `selectstart` while a drag is in progress, and clears the selection when a drag starts.
- To test this in Playwright, use a 512×253 context, because the saved 33% zoom gives a 1536×760 page. Drive the drag by posting `dragStart`/`drag`/`dragEnd` bridge messages from inside the frame. Synthetic mouse drags do not work under the zoom.
- Test fixtures must use realistic pieces with leading spaces. The old fixture ("What is" + "SEV1 SLA?") only passed because of the space-join.
- To test a real call without a mic, give Chrome the flags `--use-fake-device-for-media-stream` and `--use-file-for-fake-audio-capture=<wav>`, with a WAV made by Windows System.Speech. Chrome loops the file, so the question repeats.
- After changing `src/widget/`, run `npm run build:widget`. The backend serves `public/widget.js`, and the brand-site test pages load it from there.
- `VoicePicker.test.tsx` must build the fake audio body from a `Uint8Array`. A jsdom `Blob` inside Node's `Response` throws "object.stream is not a function".
- `POST /api/voice/test-call` can dial any number on the organization's Twilio account. Keep it limited to key managers and rate-limited (3 calls per 10 minutes). Keep the number masked in logs.
- Tests for delete paths need `PRAGMA foreign_keys=ON` (see `tests/test_database_delete.py`).
- A new table that points at `database_connections` needs `ondelete=` set, or an entry in the cleanup helper.
- Deleting a connector's database also disconnects the connector (status `disconnected`, secrets wiped), and the route reports `connector_disconnected`. Disconnect alone keeps the database. The user chose this so each button means one thing: an active Shopify install re-registers its warehouse on the next sync, so a deleted database would otherwise come back.
