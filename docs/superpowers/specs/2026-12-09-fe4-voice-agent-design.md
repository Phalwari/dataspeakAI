# Phase FE-4 Design — `$0` Dual-Channel AI Voice Calling Customer Support Agent

**Date:** 2026-12-09  
**Release:** `FE3` — `$0` AI Voice Agent, 3-Tenant Showcase & Sign-Off  
**Phase:** `FE-4` (12 tasks across Sprints `FE-4.1-A`, `FE-4.1-B`, `FE-4.2-A` in `todo.md`)  
**Baseline:** `main` @ `3858896` (Alembic head `026_pluggable_connectors_and_shopify`)  
**Status:** Ready for User Approval (Builder Check Passed)

---

## 1. Intent & Why

Tenants using DataSpeakAI's embedded support widget and knowledge base currently only support text chat. Customers who prefer speaking—or who dial a tenant's support phone number—have no real-time conversational voice path, and existing support teams have no unified way to inspect voice transcripts, verify citations, or take over from an AI call without provisioning expensive TURN servers or paid telephony bots.

Phase `FE-4` delivers a **`$0` Dual-Channel AI Voice Calling Customer Support Agent** across two channels backed by one shared runtime:
1. **Browser `"Call Support"` (`16 kHz` PCM WebSocket):** Embedded directly inside `WidgetApp.tsx` via `VoiceCallModal.tsx`, using browser `AudioContext` capture/playback and client-side VAD barge-in.
2. **Twilio PSTN Media Streams (`8 kHz μ-law` WebSocket):** Inbound Twilio calls verified via `X-Twilio-Signature` stream `8 kHz μ-law` audio over WebSocket and support optional `<Dial>` forwarding on escalation.
3. **Dual `$0` Engine with `strict_privacy_mode` & Pragmatic Dual Handoff:** **Gemini Live Native Audio** (`bidiGenerateContent`) with automatic 429/timeout failover to **`$0` Cascaded** (`Groq/Cloudflare whisper-large-v3-turbo` STT → `LLMGateway` → keyless `edge-tts`), enforcing `strict_privacy_mode=True` (blocking free-tier Gemini Live for privacy-sensitive tenants like `MedVista`), sandboxed public RAG + Shopify live tools, and **Pragmatic Dual Handoff** (DB-backed escalation messages + short-poll takeover in the widget + `/dashboard/voice-support` inbox).

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Add Alembic migration `027_voice_sessions_and_escalations` (chained linearly onto `026_pluggable_connectors_and_shopify`, every DDL op guarded with `sa.inspect(bind)`) creating `voice_configs`, `voice_call_sessions`, `voice_call_turns`, `support_escalations`, and `support_escalation_messages`.
- Implement Python 3.14-safe `audio_codec.py` (`numpy`/stdlib `8 kHz μ-law ↔ 16/24 kHz PCM` transcoding, linear/numpy resampling, and RMS VAD) without relying on the removed `audioop` stdlib module.
- Define `VoiceProvider` ABC and implement `GeminiLiveVoiceProvider` (`bidiGenerateContent` WS with Google AI Studio key rotation and native barge-in/tool calling) and `CascadedZeroCostVoiceProvider` (Groq/Cloudflare Whisper STT → `LLMGateway` tool loop → lazy-imported `edge-tts` streaming audio), with injectable transports for 100% offline CI testing.
- Wire automatic `GeminiLive` 429/timeout failover to `CascadedZeroCostVoiceProvider`, and enforce `strict_privacy_mode=True` so strict tenants (`MedVista`) always route directly to `CascadedZeroCostVoiceProvider` using non-training LLM providers and never touch free-tier Gemini Live.
- Build a unified `VoiceSessionOrchestrator` shared by Web (`16 kHz` PCM) and Twilio (`8 kHz μ-law`) channels, providing `<= 250ms` active-stream barge-in cancellation on `speech_started` / RMS VAD (plus Twilio `clear`), `UsageReservation` / `UsageLedgerEntry(feature="voice_call")` accounting, and `TenantQuotaOverride.monthly_voice_minutes_limit` enforcement when an override is set.
- Restrict voice tool execution strictly to: (1) `search_public_kb` (filtered by `WidgetKeyDocument` allowlist + `sanitize_evidence_text`), (2) `BaseConnector.get_agent_tools()` when `allow_connector_tools=True` (passing `verified_caller_phone` from Twilio Caller-ID when available), and (3) `escalate_to_human`. Enforce `guardrail_service` + `pii_service.mask_for_display()` on every persisted `VoiceCallTurn` and auto-capture abstained/escalated turns into `KnowledgeGap(source_channel="voice")`.
- Expose unified endpoints in `backend/routers/voice.py` (registered in `backend/main.py`): Web WS `/api/voice/web/ws` (Widget HMAC session token + `assert_tenant_active` + per-key concurrent call cap), Twilio `POST /api/voice/twilio/incoming` (`X-Twilio-Signature` validation) + WS `/api/voice/twilio/ws`, widget escalation short-poll/reply endpoints, and tenant-authenticated VoiceConfig, sessions, escalations, `"Promote to Eval"`, and `"Send to Knowledge Gaps"` endpoints.
- Implement Pragmatic Dual Handoff (`escalate_to_human`): create `SupportEscalation` + initial summary in `support_escalation_messages`, email tenant admins via `email_service.send_email()`, return TwiML `<Dial>{forwarding_phone_number}</Dial>` on Twilio when configured, and emit an `escalation_started` event to `WidgetApp.tsx` for DB-backed human text-chat takeover (~2s short-poll).
- Build embedded Preact `"Call Support"` button + `VoiceCallModal.tsx` in `src/widget/ui/` (preserving `WidgetApp.tsx`'s `isOpen` `true -> false` focus-restore rule) and React `VoiceSupportPage.tsx` (`/dashboard/voice-support`, Direction B Dual-Theme, `EvidenceInspector` drawer, live human reply box, `"Promote to Eval"` / `"Send to Knowledge Gaps"`) + `VoiceConfig` settings in `ChatbotWidgetPage.tsx`.

### Non-Goals & Anti-Goals
- **No TURN/STUN/WebRTC media server** (uses WebSocket PCM + DB-backed text takeover).
- **No raw NL-to-SQL** execution from voice calls.
- **No unpublished document exposure** (`WidgetKeyDocument` allowlist strictly enforced on `search_public_kb`).
- **No raw PII persisted** in `voice_call_turns`, `support_escalations`, `support_escalation_messages`, or `knowledge_gaps`.
- **No free-tier Gemini Live routing** when `strict_privacy_mode=True`.
- **No live network calls in CI:** `tests/test_fe4_voice_agent.py` must run `$0` and 100% offline.

---

## 3. Constraints

- **Alembic:** Maintain a single linear head (`026_pluggable_connectors_and_shopify` → `027_voice_sessions_and_escalations`), preserve the full revision ID, guard all DDL operations with `sa.inspect(bind)`, and keep `disable_existing_loggers=False` in `backend/migrations/env.py`.
- **Python 3.14 Compatibility:** Do not import `audioop`; implement G.711 μ-law and resampling using `numpy` / Python stdlib.
- **Dependencies:** Add `edge-tts` to `backend/requirements.txt` and lazy-import it inside `CascadedZeroCostVoiceProvider` so offline tests and environments without `edge-tts` installed still import and pass.
- **Feature Flags:**
  - `VOICE_AGENT_ENABLED` (default `true`; when `false`, hides `"Call Support"` in widget config and returns polite fallback TwiML / rejects WS).
  - `VOICE_PRIMARY_ENGINE` (default `gemini_live`; rollback `cascaded` skips Gemini Live and routes all non-strict calls directly to `CascadedZeroCostVoiceProvider`).
  - `TWILIO_VOICE_ENABLED` (default `true`; when `false`, returns polite fallback TwiML while keeping browser `"Call Support"` active).
- **Widget Focus-Restore Invariant:** `WidgetApp.tsx` must only restore focus to `launcherRef` when `isOpen` transitions from `true` to `false` (never on initial mount).
- **Frontend Styling & Verification:** Direction B Dual-Theme semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `border-border`) only; must pass `npm run build:widget`, `npm run typecheck`, `npm test`, `npm run build`, `python -m pytest tests/test_fe4_voice_agent.py -q`, and `trail.cmd check`.

---

## 4. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **A. Unified `VoiceSessionOrchestrator` + Pluggable `VoiceProvider` Engine** | Single channel-agnostic `VoiceSessionOrchestrator` handling Web (`16 kHz` PCM) & Twilio (`8 kHz μ-law`) via `audio_codec.py`, pluggable `VoiceProvider` (`GeminiLiveVoiceProvider` + `CascadedZeroCostVoiceProvider`), one `backend/routers/voice.py`, and DB-backed escalation messages + short-poll takeover. | **Selected** — guarantees zero security/privacy drift between Web and Twilio channels, enforces `strict_privacy_mode` in one place, and keeps offline WS tests deterministic. |
| **B. Separate Web & Twilio Pipelines** | Independent WebSocket loops for Web (`PCM`) and Twilio (`μ-law`) calling providers/tools directly. | **Rejected** — duplicates barge-in, PII masking, `strict_privacy_mode`, tool sandboxing, and quota accounting across two paths. |
| **C. Cascaded-Only First (Defer Gemini Live)** | Implement only `CascadedZeroCostVoiceProvider` and stub `GeminiLiveVoiceProvider`. | **Rejected** — leaves the FE-4 primary native-audio engine and 429 failover gate incomplete. |

**Escalation Takeover Decision (Owner-Approved):** **DB-backed escalation messages + short-poll** (`support_escalation_messages` table + `POST /api/voice/escalations/{id}/reply` + `GET/POST /api/voice/widget/escalations/{id}/messages` polled every ~2s by `WidgetApp.tsx` once `escalation_started` fires) rather than Redis Pub/Sub + kept-open WS/SSE. Works identically on SQLite/single-worker and multi-worker Uvicorn without Redis pub/sub and survives visitor page refreshes.

---

## 5. Architecture & Concrete Contracts

### 5.1 Migration `027_voice_sessions_and_escalations` & ORM Models
- **`voice_configs`**:
  - `id` (PK), `tenant_id` (FK `tenants.id` ondelete CASCADE, indexed), `widget_key_id` (FK `widget_keys.id` ondelete CASCADE, unique, indexed), `enabled` (`Boolean`, default `False`), `web_voice_enabled` (`Boolean`, default `True`), `twilio_enabled` (`Boolean`, default `False`), `twilio_phone_number` (`String(32)`, nullable, indexed), `forwarding_phone_number` (`String(32)`, nullable), `greeting_text` (`Text`, nullable), `voice_name` (`String(64)`, default `"en-US-AriaNeural"`), `created_at`, `updated_at`.
- **`voice_call_sessions`**:
  - `id` (PK), `tenant_id` (FK `tenants.id` ondelete CASCADE, indexed), `widget_key_id` (FK `widget_keys.id` ondelete SET NULL, nullable, indexed), `channel` (`String(16)` — `web`|`twilio`), `provider_engine` (`String(32)` — `gemini_live`|`cascaded_zero_cost`), `external_call_sid` (`String(128)`, nullable, indexed), `caller_identifier_masked` (`String(128)`, nullable), `status` (`String(32)`, default `"active"` — `active`|`completed`|`escalated`|`failed`), `duration_seconds` (`Integer`, default `0`), `summary_text` (`Text`, nullable), `started_at` (`DateTime(timezone=True)`), `ended_at` (`DateTime(timezone=True)`, nullable).
- **`voice_call_turns`**:
  - `id` (PK), `session_id` (FK `voice_call_sessions.id` ondelete CASCADE, indexed), `role` (`String(16)` — `user`|`assistant`|`tool`), `transcript_masked` (`Text`), `citations_json` (`JSON`, nullable), `tool_calls_json` (`JSON`, nullable), `grounding_status` (`String(32)`, nullable), `created_at` (`DateTime(timezone=True)`).
- **`support_escalations`**:
  - `id` (PK), `tenant_id` (FK `tenants.id` ondelete CASCADE, indexed), `voice_session_id` (FK `voice_call_sessions.id` ondelete SET NULL, nullable, indexed), `widget_session_id` (`String(128)`, nullable, indexed), `channel` (`String(16)` — `web`|`twilio`), `status` (`String(32)`, default `"open"` — `open`|`in_progress`|`resolved`), `summary_text` (`Text`), `assigned_user_id` (FK `users.id` ondelete SET NULL, nullable), `created_at` (`DateTime(timezone=True)`), `resolved_at` (`DateTime(timezone=True)`, nullable).
- **`support_escalation_messages`**:
  - `id` (PK), `escalation_id` (FK `support_escalations.id` ondelete CASCADE, indexed), `tenant_id` (FK `tenants.id` ondelete CASCADE, indexed), `sender_role` (`String(16)` — `agent`|`visitor`|`system`), `sender_user_id` (FK `users.id` ondelete SET NULL, nullable), `content_masked` (`Text`), `created_at` (`DateTime(timezone=True)`).

### 5.2 Audio Codec & VAD (`backend/services/voice/audio_codec.py`)
- Pure `numpy` + Python stdlib implementation (zero `audioop` dependency):
  - `ulaw_to_pcm16(ulaw_bytes: bytes) -> bytes`: ITU-T G.711 μ-law 8-bit → signed 16-bit little-endian PCM.
  - `pcm16_to_ulaw(pcm_bytes: bytes) -> bytes`: signed 16-bit little-endian PCM → G.711 μ-law 8-bit.
  - `resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes`: linear interpolation resampling via `numpy.interp` supporting `8000 ↔ 16000 ↔ 24000 Hz`.
  - `compute_rms_energy(pcm_bytes: bytes) -> float` and `is_speech_rms(pcm_bytes: bytes, threshold: float = 0.015) -> bool` for server-side VAD fallback.

### 5.3 Dual-Engine `VoiceProvider` (`backend/services/voice/providers.py`)
- **Normalized Event Stream (`VoiceEvent`):** `audio_chunk` (`bytes`, `sample_rate`), `transcript_delta` (`role`, `text`), `transcript_final` (`role`, `text`, `citations`, `grounding_status`), `tool_call` (`call_id`, `name`, `args`), `speech_started`, `turn_complete`, `error` (`code`, `message`, `retryable`).
- **`VoiceProvider` ABC:** `connect(system_prompt, tools, voice_name)`, `send_audio(pcm16_16k)`, `send_tool_result(call_id, result)`, `cancel_output()`, `events() -> AsyncIterator[VoiceEvent]`, `close()`.
- **`GeminiLiveVoiceProvider`:** Connects over `websockets` to Gemini `bidiGenerateContent` using the tenant's BYOK `google`/`gemini` `TenantLLMProvider` key when `llm_key_mode="own"` (falling back to the `llm_generation_service` Google AI Studio key pool only when `byok_fallback_to_system=True` or `llm_key_mode="system"`, and failing closed if `byok_fallback_to_system=False` with no tenant key) `[Builder-Review Call]`, or an injectable WS transport for unit tests; supports native barge-in (`interrupted` → `speech_started`) and tool calling.
- **`CascadedZeroCostVoiceProvider`:** Buffers/VAD-segments incoming `16 kHz` PCM → transcribes via Groq/Cloudflare `whisper-large-v3-turbo` HTTP API (respecting tenant BYOK `groq` key + `byok_fallback_to_system` policy `[Builder-Review Call]`, or an injectable STT callable) → runs `LLMGateway` tool/text loop (respecting `strict_privacy_mode` and non-training provider filter) → streams TTS audio via lazy-imported `edge_tts` (`communicate.stream()`, permitted under `strict_privacy_mode` because it only receives PII-masked assistant text `[Builder-Review Call]`, or an injectable TTS callable), chunked into cancellable frames.
- **`VoiceProviderRouter`:**
  1. If `strict_privacy_mode` is `True` (e.g., `MedVista`), **always** selects `CascadedZeroCostVoiceProvider` with `strict_privacy=True` (never free-tier Gemini Live).
  2. If `VOICE_PRIMARY_ENGINE == "cascaded"`, selects `CascadedZeroCostVoiceProvider`.
  3. Otherwise tries `GeminiLiveVoiceProvider`; on `429`, rate-limit, or connection timeout, automatically fails over to `CascadedZeroCostVoiceProvider` and updates `VoiceCallSession.provider_engine`.

### 5.4 `VoiceSessionOrchestrator` (`backend/services/voice/orchestrator.py`)
- **Channel-Agnostic Full-Duplex Loop:** Accepts `channel` (`"web"` or `"twilio"`), normalizes inbound audio to `16 kHz` PCM (`ulaw_to_pcm16` + `resample_pcm16(8000, 16000)` for Twilio), and converts outbound audio back to the channel's wire format (`16 kHz` PCM for Web, `resample_pcm16(..., 8000)` + `pcm16_to_ulaw` for Twilio).
- **Barge-In (`<= 250ms`):** When `speech_started` arrives (from provider VAD, client WS `{type: "barge_in"}` event, or server RMS VAD during active output), immediately cancels the active outbound `asyncio.Task`, clears the outbound queue, calls `provider.cancel_output()`, and emits `{event: "clear", streamSid}` on Twilio or `{type: "clear_audio"}` on Web.
- **Sandboxed Tool Execution:**
  - `search_public_kb(query)`: queries `retrieve_rag_chunks` filtered strictly by `WidgetKeyDocument` allowlist for the session's `widget_key_id`, runs `sanitize_evidence_text()`, and records `citations_json` + `grounding_status`.
  - `BaseConnector.get_agent_tools()` (when `widget_key.allow_connector_tools` is `True` and `CONNECTORS_SHOPIFY_ENABLED` is `True`): exposes `lookup_order` (passing `verified_caller_phone` from Twilio Caller-ID when present, still gated by `LookupGuard` 3-strike lockout) and `check_product_stock`.
  - `escalate_to_human(reason)`: invokes Pragmatic Dual Handoff (§5.6).
- **Privacy & Self-Improvement:** Every persisted `VoiceCallTurn` runs `guardrail_service` + `pii_service.mask_for_display()` before DB commit. Turns with `grounding_status` in `("unverified", "abstained")` or `escalate_to_human` trigger `capture_knowledge_gap(..., source_channel="voice")` when `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED` is `True`.
- **Quota & Metering:** `1` billable unit for `feature="voice_call"` equals `1` started minute (`ceil(duration_seconds / 60)`, minimum `1`) `[Builder-Review Call]`. On session start, checks `TenantQuotaOverride.monthly_voice_minutes_limit` (if set, summing current-billing-period `UsageLedgerEntry.billable_units` where `feature="voice_call"` as an additional voice-specific cap alongside `billable_units_limit`, returning `429 VOICE_QUOTA_EXCEEDED` when exhausted) and reserves `1` unit via `usage_ledger_service.reserve_monthly_quota(..., feature="voice_call", ttl_seconds=1800)` `[Builder-Review Call]`. On session end, settles `max(1, ceil(duration_seconds / 60))` billable units into `UsageLedgerEntry(feature="voice_call")`.

### 5.5 Unified Voice & Escalation Router (`backend/routers/voice.py`)
- **Public / Widget (HMAC-verified via `verify_widget_session_token` + `assert_tenant_active`):**
  - `GET /api/voice/widget/config`: returns `{voice_enabled, web_voice_enabled, greeting_text, voice_name}` for the authenticated widget key (returns `voice_enabled: false` if `VOICE_AGENT_ENABLED=false`).
  - `WS /api/voice/web/ws?token=<widget_session_token>`: enforces `VOICE_AGENT_ENABLED`, `voice_config.enabled && voice_config.web_voice_enabled`, `assert_tenant_active`, per-key concurrent call cap, and `monthly_voice_minutes_limit` override; streams binary `16 kHz` PCM frames + JSON control/caption/escalation events.
  - `GET /api/voice/widget/escalations/{escalation_id}/messages` & `POST /api/voice/widget/escalations/{escalation_id}/messages`: visitor short-poll & text reply scoped by `(escalation_id, tenant_id, widget_session_id)` from the verified Widget HMAC token, where `widget_session_id` maps to `str(claims["conversation_id"])` (falling back to `claims["visitor_id"]`) so polling survives visitor page refreshes via `continuity_token` `[Builder-Review Call]`.
- **Twilio (`TWILIO_VOICE_ENABLED` + `X-Twilio-Signature` HMAC-SHA1 verification):**
  - `POST /api/voice/twilio/incoming`: verifies `X-Twilio-Signature` (against `TWILIO_AUTH_TOKEN`), resolves `VoiceConfig` by `To` phone number, checks `assert_tenant_active` and `twilio_enabled`, and returns `<Response><Connect action=".../api/voice/twilio/connect-action"><Stream url="wss://.../api/voice/twilio/ws">...</Stream></Connect></Response>` (or polite `<Say><Hangup/></Response>` fallback when disabled/suspended) `[Builder-Review Call]`.
  - `POST /api/voice/twilio/connect-action`: verifies `X-Twilio-Signature` and is invoked by Twilio when the `<Stream>` closes; if the session status is `"escalated"` and `voice_config.forwarding_phone_number` is set, returns `<Response><Dial>{forwarding_phone_number}</Dial></Response>`, otherwise returns `<Response><Say>Thank you for calling. A support specialist will follow up with you shortly.</Say><Hangup/></Response>` `[Builder-Review Call]`.
  - `WS /api/voice/twilio/ws`: verifies signed stream token/parameters from `/incoming`, handles Twilio Media Streams `start`/`media`/`stop`, and emits `media`/`clear`.
- **Dashboard (Tenant-scoped auth via `get_current_user` + RBAC):**
  - `GET /api/voice/config` & `PUT /api/voice/config`: read/update `VoiceConfig` per `widget_key_id` (`require_key_manager` for writes).
  - `GET /api/voice/sessions` & `GET /api/voice/sessions/{session_id}`: list/inspect tenant call sessions and masked turns.
  - `GET /api/voice/escalations`, `POST /api/voice/escalations/{id}/reply`, `POST /api/voice/escalations/{id}/resolve`: operator inbox, live human reply (persisting `sender_role="agent"` to `support_escalation_messages`), and resolution.
  - `POST /api/voice/turns/{turn_id}/promote-eval` & `POST /api/voice/turns/{turn_id}/send-to-gaps`: 1-click promotion to `EvaluationCase` or `KnowledgeGap`.

### 5.6 Pragmatic Dual Handoff (`escalate_to_human`)
1. Creates `SupportEscalation(status="open", summary_text=masked_summary, voice_session_id=..., widget_session_id=...)` and inserts an initial `system` message into `support_escalation_messages`.
2. Sends an email alert via `email_service.send_email()` to tenant admins (non-blocking / failure-logged so it never breaks the call).
3. On **Twilio**, marks `VoiceCallSession.status = "escalated"` and closes the `<Stream>` WebSocket cleanly so Twilio triggers `POST /api/voice/twilio/connect-action` and executes `<Dial>{forwarding_phone_number}</Dial>` (when configured) or speaks a polite handoff confirmation and hangs up (when no forwarding number is configured), requiring zero `TWILIO_ACCOUNT_SID` or outbound REST call `[Builder-Review Call]`.
4. On **Web**, sends `{type: "escalation_started", escalation_id, summary}` over the WebSocket so `WidgetApp.tsx` persists `activeEscalationId` in `sessionStorage`, transitions the call modal into the live human text-chat takeover banner, and starts polling `GET /api/voice/widget/escalations/{escalation_id}/messages` every ~2 seconds `[Builder-Review Call]`.

### 5.7 Frontend & Widget UI
- **Embedded Widget (`src/widget/ui/WidgetApp.tsx`, `src/widget/ui/VoiceCallModal.tsx`):**
  - Renders `"Call Support"` button in widget header when `GET /api/voice/widget/config` reports `voice_enabled && web_voice_enabled`.
  - `VoiceCallModal.tsx`: captures microphone via `AudioContext` (`ScriptProcessor`/`AudioWorklet` downsampling to `16 kHz` int16 PCM), performs client-side RMS VAD barge-in (stops local playback queue immediately and sends `{type: "barge_in"}`), displays live user/assistant captions, mute/hangup controls, and switches to a live human-takeover chat view with ~2s short-poll on `escalation_started`.
  - Preserves `WidgetApp.tsx` `isOpen` `true -> false` focus-restore invariant.
- **Dashboard (`src/app/pages/dashboard/VoiceSupportPage.tsx`, `ChatbotWidgetPage.tsx`, `EvidenceInspector.tsx`, `routes.ts`, `DashboardLayout.tsx`):**
  - `/dashboard/voice-support`: Direction B Dual-Theme workspace with Call Sessions table, Turn Transcript viewer with `EvidenceInspector` citation drawer, Escalations Inbox with live human reply box, and 1-click `"Promote to Eval"` / `"Send to Knowledge Gaps"` buttons.
  - `ChatbotWidgetPage.tsx`: adds `VoiceConfig` settings card (enable web voice, enable Twilio voice, Twilio number, forwarding number, greeting text, voice name).

---

## 6. Left to the Builder
- Exact RMS VAD threshold tuning and frame chunk size (e.g. `20ms` / `320` samples at `16 kHz`) for smooth client/server barge-in.
- Exact Tailwind/shadcn component layout inside `VoiceSupportPage.tsx` and `ChatbotWidgetPage.tsx`.
- Synthetic `PCM` and `μ-law` audio fixture payloads in `tests/test_fe4_voice_agent.py`.
