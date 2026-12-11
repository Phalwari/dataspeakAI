# Voice Agent End-to-End Hardening (Approach A)

**Date:** 2026-12-11
**Status:** Approved

## Intent & Why
Make live browser voice calls reliable, responsive, visually clean, and completely recorded on CloudPulse and all tenants following QA testing on `https://dataspeak-ai-thj5.vercel.app/` and `https://app.dataspeak.live`.

## Goals
- Reliable Gemini Live and Cascaded voice audio & transcript persistence (no dropped initial audio, no fragmented 1-word user turns, no lost interrupted assistant text).
- Eliminate speaker-echo self-barge-in in the browser widget.
- Instant **Call Support** button visibility without duplicate aborted requests on widget open.
- Opaque, informative `VoiceCallModal` with live streaming captions, call timer, and listening/speaking status.
- Complete `VoiceCallSession` metadata (`caller_identifier_masked` and deterministic `summary_text`) on normal hang-up.
- Expose the **Voice** selector in the dashboard under **Data & SQL -> AI Voice Support (Web & Twilio)**.

## Non-Goals & Constraints
- No new database migrations.
- No new npm or pip dependencies.
- No `blob:` `AudioWorklet` (preserves strict enterprise CSP compatibility and keeps `public/widget.js` ~15 KB gzipped).
- Preserve existing sandboxed dashboard preview behavior (`Origin: null`).

## Approaches Considered
- **Approach A (Selected):** Surgical hardening of `backend/services/voice/providers.py`, `backend/services/voice/orchestrator.py`, `src/widget/ui/WidgetApp.tsx`, `src/widget/ui/VoiceCallModal.tsx` (+ rebuilt `public/widget.js`), and `src/app/pages/dashboard/ChatbotWidgetPage.tsx`. Zero new dependencies, CSP-safe, and covers all four areas.
- **Approach B (Rejected):** `AudioWorklet` + canvas waveform + post-call LLM summary. Risks CSP blocks on host pages, increases bundle size, and adds per-call LLM latency/cost.
- **Approach C (Rejected):** Backend-only fixes. Leaves echo self-barge-in, blank live captions, modal bleed-through, delayed Call Support button, and missing dashboard selector unresolved.

## Design Summary
1. **Backend (`providers.py`, `orchestrator.py`):**
   - `GeminiLiveVoiceProvider.connect()` awaits `setupComplete` (3s timeout) and prefetches any non-`setupComplete` frame so mock sockets in unit tests remain unaffected.
   - `GeminiLiveVoiceProvider.events()` buffers `inputTranscription` fragments into one `user` turn flushed before assistant output, tool calls, `turnComplete`, or loop exit; flushes partial `_assistant_text_buf` on `interrupted`.
   - `VoiceSessionOrchestrator` sets `caller_identifier_masked` (`web-<short_id>`) on web session start and writes a deterministic `summary_text` on normal `finish()`.
2. **Widget (`WidgetApp.tsx`, `VoiceCallModal.tsx`):**
   - Pre-fetch session + `/api/voice/widget/config` on mount with in-flight deduplication (`voiceProbeKeyRef`).
   - Enable `echoCancellation`, `noiseSuppression`, `autoGainControl`, `await ctx.resume()`, and 2-frame `0.08` RMS barge-in debounce.
   - Render live `transcript_delta` streaming captions, solid `#0f172a` modal background, `mm:ss` call timer, and `Speaking` / `Listening` / `Muted` pill; rebuild `public/widget.js`.
3. **Dashboard (`ChatbotWidgetPage.tsx`):**
   - Add a **Voice** selector bound to `voiceName` under **Data & SQL -> AI Voice Support (Web & Twilio)**.
