# Design Specification: Voice Agent Realtime Overhaul (Option 2)

**Date:** 2026-12-11  
**Status:** Proposed (Awaiting Approval)  
**Target Scope:** `backend/services/voice/`, `backend/routers/voice.py`, `src/widget/ui/VoiceCallModal.tsx`, `src/widget/ui/WidgetApp.tsx`, `public/widget.js`, `docker-compose.prod.yml`, `backend/.env.example`, `tests/test_fe4_voice_agent.py`

---

## 1. Intent & Why

### Live Diagnostic Findings (`https://dataspeak-ai-thj5.vercel.app/` -> `https://api.dataspeak.live`)
Testing the live CloudPulse demo widget revealed several concrete latency and UX failures that make the voice agent feel like a sluggish MVP rather than a real-time phone call:
1. **Slow call setup & dead-air start:** Clicking **Call Support** took **1.25–1.37s** in `"Connecting..."` because `web_voice_ws` blocks `websocket.accept()` until the upstream provider handshake finishes (and up to ~8–11s if Gemini Live times out and fails over to `CascadedZeroCostVoiceProvider`).
2. **Fake text greeting, zero spoken welcome:** `VoiceCallModal` immediately renders `greeting_text` from `/api/voice/widget/config` while still connecting, but never triggers spoken greeting audio — callers hear silence until they speak first.
3. **Broken mic-denied state machine:** When `navigator.mediaDevices.getUserMedia` fails, `VoiceCallModal` displays a red `"Microphone permission denied or unavailable."` banner **while simultaneously** showing a green `"Listening"` badge, ticking the call timer upward indefinitely, and keeping `"Mute Mic"` enabled, with no `"Retry Microphone"` or `"Switch to Text Chat"` recovery action.
4. **Slow backend lookups:** Text RAG on the live site showed an **8.32s** Time-To-First-Token (`TTFT`). On voice calls, `search_public_kb` and Shopify lookups run synchronously inside the async event loop with no spoken acknowledgment or UI indicator.

### Code-Level Bottlenecks Identified
- **`GeminiLiveVoiceProvider`** (`backend/services/voice/providers.py`): Uses `models/gemini-2.5-flash-native-audio-preview-12-2025` without `thinkingConfig: {"thinkingBudget": 0}` or `realtimeInputConfig.automaticActivityDetection` tuning, causing extra reasoning latency and slow end-of-speech detection.
- **`VoiceSessionOrchestrator`** (`backend/services/voice/orchestrator.py`):
  - `_execute_tool` calls synchronous `retrieve_rag_chunks`, `ShopifyConnector` tools, and `self.db.commit()` directly on the asyncio event loop, stalling audio I/O and barge-in.
  - `_record_turn` calls synchronous `self.db.commit()` on every final transcript.
  - Downsamples every 24 kHz Gemini chunk to 16 kHz on CPU via `resample_pcm16` (`np.interp`) before sending to the browser.
- **`CascadedZeroCostVoiceProvider`** (`backend/services/voice/providers.py`):
  - Fully non-streaming waterfall: fixed-RMS 12-frame silence wait -> full WAV upload to Groq Whisper -> full non-streamed `LLMGateway().generate(...)` -> full MP3 buffer from `edge_tts` -> `ffmpeg` subprocess decode -> playback (**3–6s+ per turn**).
  - No conversation history across turns (each utterance is sent standalone).
- **`VoiceCallModal`** (`src/widget/ui/VoiceCallModal.tsx`):
  - Uses deprecated main-thread `ScriptProcessorNode` and per-chunk `AudioBufferSourceNode` scheduling hardcoded to `16000` Hz.
  - Runs mic acquisition sequentially *after* `ws.onopen` instead of in parallel.
  - No `"Thinking..."` / `"Searching..."` state, no live mic audio level indicator, and `ws.onclose` discards the close reason.

---

## 2. Goals, Non-Goals, and Anti-Goals

### Goals
- **Sub-second call connect & spoken greeting:** Accept the browser WebSocket immediately, acquire mic in parallel, emit `session_ready` with negotiated engine & sample rate, and have the AI speak its greeting out loud right away.
- **Sub-second turn latency:** Use Azure OpenAI Realtime (`gpt-realtime-mini` / `gpt-4o-mini-realtime-preview`) as the primary engine when configured, and tune Gemini Live (`thinkingBudget: 0` + tighter server VAD) as the `$0` fallback.
- **Non-blocking tool execution:** Offload RAG, Shopify lookups, and DB writes off the asyncio event loop, emit `"Searching..."` UI state, and instruct the voice model to give a brief spoken acknowledgment before tool calls.
- **Streamed `$0` Cascaded fallback with memory:** Add rolling 10-turn conversation memory, persistent HTTP client for Groq STT, adaptive noise-floor VAD, and sentence-level `LLMGateway().generate_stream(...)` -> immediate TTS streaming.
- **Crisp 24 kHz web audio & `AudioWorkletNode`:** Pass native 24 kHz PCM through to the browser (no CPU downsampling for web), capture via inline `AudioWorkletNode` (with `ScriptProcessorNode` fallback), and play back at the `session_ready.sample_rate`.
- **Production-grade `VoiceCallModal` UX:** Fix the mic-denied state machine (`mic_error` state with Retry + Switch to Text), add live audio-level visualization and `"Thinking..."` / `"Searching..."` badges, and display real disconnect reasons.
- **Clear production configuration:** Document and wire `AZURE_OPENAI_REALTIME_DEPLOYMENT`, optional `AZURE_OPENAI_REALTIME_API_VERSION`, and `VOICE_PRIMARY_ENGINE=auto` in `docker-compose.prod.yml` and `backend/.env.example`.

### Non-Goals
- No paid third-party voice SaaS outside the user's Azure Student Pack and existing `$0` stack (Gemini Live, Groq Whisper, Edge-TTS).
- No Alembic database schema migrations (reuse `VoiceConfig`, `VoiceCallSession`, `VoiceCallTurn`, and `TenantLLMProvider`).
- No breaking changes to Twilio Media Streams (8 kHz μ-law resampling stays intact in `VoiceSessionOrchestrator`).

### Anti-Goals
- Never block the asyncio event loop on synchronous DB commits, FAISS/RAG retrieval, or HTTP tool calls.
- Never show a green `"Listening"` badge, active `"Mute Mic"` toggle, or ticking call timer when microphone access failed or was denied.
- Never leave callers in dead silence on call start or during multi-second tool lookups.

---

## 3. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Option 1: Turbocharge `$0` Stack** | Tune Gemini Live (`thinkingBudget: 0`, VAD), stream Cascaded fallback, non-blocking orchestrator, `AudioWorklet` + UI fixes. | Truly `$0` forever; ~0.5–1s normal turns; still exposed to Google free-tier rate limits under heavy demo traffic. | Included as automatic fallback |
| **Option 2: Azure OpenAI Realtime Primary + Option 1 Fallback** | Add `AzureRealtimeVoiceProvider` (`gpt-realtime-mini` via Azure Student Pack) as primary when configured, with tuned Gemini Live & streamed Cascaded as automatic `$0` fallbacks. | Most natural phone-call responsiveness + zero free-tier rate-limit risk for demos; uses ~$0.02–$0.05/min of Azure Student credit (~2,000+ min on $100). | **Selected** |
| **Option 3: Streaming Azure Speech F0 + Fast LLM** | Stream Azure Speech STT (5 hrs/mo free) -> streaming LLM -> Azure Neural TTS (500k chars/mo free). | Predictable voices and strict-privacy friendly, but ~0.3–0.6s slower than native speech-to-speech and less natural on barge-in. | Rejected |

---

## 4. Detailed Architecture & Design

### 4.1 `AzureRealtimeVoiceProvider` (`backend/services/voice/providers.py`)
- **Engine name:** `engine_name = "azure_realtime"`
- **WebSocket URL & Auth:**
  - Default GA/v1 endpoint: `wss://{azure_host}/openai/v1/realtime?model={deployment}` (where `deployment` defaults to `AZURE_OPENAI_REALTIME_DEPLOYMENT`, e.g., `gpt-realtime-mini` or `gpt-4o-mini-realtime-preview`).
  - Optional legacy preview override: if `AZURE_OPENAI_REALTIME_API_VERSION` is set, use `wss://{azure_host}/openai/realtime?api-version={version}&deployment={deployment}`.
  - Auth header: `api-key: {key}` (supports multiple keys via `AZURE_OPENAI_API_KEYS` / `AZURE_OPENAI_API_KEY` or tenant org-level `TenantLLMProvider` BYOK Azure keys).
  - Connect timeout: `5.0s`.
- **Session Configuration (`session.update`):**
  - `modalities`: `["audio", "text"]`
  - `instructions`: `system_prompt`
  - `voice`: mapped via `_map_azure_voice_name(voice_name)` (supports `alloy`, `ash`, `ballad`, `coral`, `echo`, `sage`, `shimmer`, `verse`; maps Edge-TTS names like `en-US-AriaNeural` -> `coral` or `alloy`).
  - `input_audio_format` / `output_audio_format`: `"pcm16"` (24 kHz mono little-endian).
  - `input_audio_transcription`: `{"model": "whisper-1"}`
  - `turn_detection`: `{"type": "server_vad", "threshold": 0.5, "prefix_padding_ms": 250, "silence_duration_ms": 400, "create_response": true, "interrupt_response": true}`
  - `tools`: converted from Gemini-style `functionDeclarations` to OpenAI Realtime tool format (`{"type": "function", "name": ..., "description": ..., "parameters": ...}`).
- **Audio & Events:**
  - `send_audio(pcm16_16k_or_24k)`: accepts `input_sample_rate` (24 kHz directly from web, or resampled 16->24 kHz for Twilio) and sends `input_audio_buffer.append` with Base64 PCM16.
  - `events()`: maps:
    - `input_audio_buffer.speech_started` -> `VoiceEvent(type="speech_started", role="user")`
    - `conversation.item.input_audio_transcription.completed` -> `VoiceEvent(type="transcript_final", role="user", text=...)`
    - `response.audio.delta` -> `VoiceEvent(type="audio_chunk", audio=..., sample_rate=24000)`
    - `response.audio_transcript.delta` -> `VoiceEvent(type="transcript_delta", role="assistant", text=...)`
    - `response.audio_transcript.done` -> `VoiceEvent(type="transcript_final", role="assistant", text=...)`
    - `response.function_call_arguments.done` -> `VoiceEvent(type="tool_call", call_id=..., tool_name=..., tool_args=...)`
    - `response.done` -> `VoiceEvent(type="turn_complete")`
    - `error` -> `VoiceEvent(type="error", ...)` (flags `rate_limit` / `429` as `retryable=True`).
  - `send_tool_result(call_id, result)`: sends `conversation.item.create` (`function_call_output`) followed by `response.create`.
  - `cancel_output()`: sends `response.cancel` + `output_audio_buffer.clear` (if applicable).
  - `trigger_greeting(greeting_text)`: sends a `response.create` (with `instructions` telling the model to greet the caller concisely with `greeting_text`) so the caller hears a real spoken welcome immediately.

### 4.2 Tuned `GeminiLiveVoiceProvider` (`backend/services/voice/providers.py`)
- Add `thinkingConfig: {"thinkingBudget": 0}` inside `setup.generationConfig` to eliminate silent reasoning delay on `gemini-2.5-flash-native-audio-preview-12-2025`.
- Add `realtimeInputConfig.automaticActivityDetection`:
  - `disabled: False`
  - `startOfSpeechSensitivity: "START_SENSITIVITY_HIGH"`
  - `endOfSpeechSensitivity: "END_SENSITIVITY_HIGH"`
  - `prefixPaddingMs: 150`
  - `silenceDurationMs: 400`
- Reduce connect timeout from `8.0s` to `4.0s` and setup ack timeout from `3.0s` to `2.0s` so failover is fast.
- Implement `trigger_greeting(greeting_text)` via `clientContent` (`turnComplete: true`) so Gemini Live speaks the welcome greeting immediately on connect.
- Expose `preferred_sample_rate = 24000` (and accept 24 kHz or 16 kHz input via `mimeType: audio/pcm;rate={rate}`).

### 4.3 Streamed `CascadedZeroCostVoiceProvider` (`backend/services/voice/providers.py`)
- **Conversation memory:** Maintain a rolling `self._history: List[Dict[str, str]]` (capped at last 10 turns) included in each turn's prompt.
- **Persistent HTTP client:** Reuse a session-scoped `httpx.AsyncClient(timeout=10.0)` for Groq Whisper STT instead of creating a new TCP/TLS connection per utterance.
- **Adaptive VAD:** Calibrate ambient noise floor on initial frames and trigger turn flush after ~350ms (`~7` frames at 2048 samples / 48 kHz or ~10 frames at 16 kHz) of post-speech silence.
- **Sentence-level streaming:** Call `LLMGateway().generate_stream(...)` (when `llm_fn` is not overridden), buffer tokens until sentence boundary (`.`, `!`, `?`, `\n` with min length), emit `transcript_delta` live, and stream each sentence to TTS immediately so first audio starts playing in ~1–1.5s instead of waiting for the entire reply + `ffmpeg`.
- **Spoken greeting:** Implement `trigger_greeting(greeting_text)` to emit `transcript_final` and stream TTS audio immediately on connect.

### 4.4 `VoiceProviderRouter` (`backend/services/voice/providers.py`)
- `VOICE_PRIMARY_ENGINE` values:
  - `auto` (new default): `azure_realtime` (if endpoint + key + `AZURE_OPENAI_REALTIME_DEPLOYMENT` are configured) -> `gemini_live` -> `cascaded_zero_cost`.
  - `azure_realtime`: force Azure Realtime first, fail over to `gemini_live` -> `cascaded_zero_cost`.
  - `gemini_live`: try Gemini Live first, fail over to `cascaded_zero_cost`.
  - `cascaded`: use `CascadedZeroCostVoiceProvider` directly.
- **Strict privacy (`strict_privacy_mode=True`):** Never use free-tier `gemini_live`. Allow `azure_realtime` if Azure Realtime is configured (enterprise Azure endpoint), otherwise use `cascaded_zero_cost` with `strict_privacy=True`.
- **BYOK (`_resolve_keys`):** Extract `byok_azure` (`provider == "azure"`) alongside `byok_gemini` and `byok_groq`, honoring `key_mode` and `byok_fallback_to_system`.

### 4.5 Fast WebSocket Handshake & Non-Blocking `VoiceSessionOrchestrator`
- **`web_voice_ws` (`backend/routers/voice.py`):**
  1. Perform fast local auth/origin/quota/config checks, **then `await websocket.accept()` immediately** and send `{"type": "session_status", "status": "connecting"}`.
  2. Open the provider session (`_voice_router.open_session(...)`) and start `VoiceSessionOrchestrator`.
  3. Send `{"type": "session_ready", "engine": provider.engine_name, "sample_rate": 24000 if web else 16000}` to the client.
  4. Kick off `provider.trigger_greeting(cfg.greeting_text)` (if configured) so the AI speaks its greeting immediately.
- **Native 24 kHz web audio (`backend/services/voice/orchestrator.py`):**
  - When `channel == "web"`, forward `evt.audio` at native `24000` Hz without CPU `np.interp` downsampling (tag or configure via `session_ready.sample_rate`), and accept inbound PCM at the negotiated rate.
  - Keep 8 kHz μ-law resampling intact for `channel == "twilio"`.
- **Non-blocking tools & DB:**
  - Before executing `_execute_tool`, send `{"type": "agent_state", "state": "searching", "tool": evt.tool_name}` to the web client.
  - Run `_execute_tool` and `_record_turn` DB work in `asyncio.to_thread(...)` (or short-lived thread-safe session helper) so the WebSocket read/write loops never stall.
  - Update `_build_voice_system_prompt` to instruct the model: *"Before calling a lookup tool, briefly tell the caller you are checking (e.g., 'One moment while I check that for you')."*
- **Latency telemetry:** Log structured, non-PII timing metrics (`connect_ms`, `first_audio_ms`, `tool_ms`, `engine`) per session.

### 4.6 Widget Audio & UX Overhaul (`src/widget/ui/VoiceCallModal.tsx`, `src/widget/ui/WidgetApp.tsx`, `public/widget.js`)
- **Parallel connect + mic capture:** Start `navigator.mediaDevices.getUserMedia(...)` immediately on modal mount in parallel with `new WebSocket(...)` instead of waiting for `ws.onopen`.
- **`AudioWorkletNode` capture + fallback:**
  - Register a lightweight inline Blob `AudioWorkletProcessor` that buffers 20ms–40ms frames and posts PCM16 (24 kHz / 16 kHz) to the main thread without UI-thread jank; fall back to `ScriptProcessorNode` if `audioWorklet` is unavailable.
- **Sample-rate-accurate playback:** Read `sample_rate` from `session_ready` (default `24000` for Realtime/Gemini Live, `16000` for Cascaded) and create `AudioBuffer` at that exact rate with a small jitter buffer.
- **Fixed state machine:**
  - Add `'mic_error'` and `'thinking' | 'searching'` UI states.
  - If `getUserMedia` fails, transition immediately to `'mic_error'`: stop the call timer, close the WebSocket cleanly, hide/disable `"Mute Mic"`, and render **"Retry Microphone"** and **"Switch to Text Chat"** buttons.
  - Do not render static `greeting_text` as a fake completed message before `session_ready`; show `"Connecting to voice agent..."` until `session_ready` arrives, then display the live greeting transcript/audio.
  - Show a live pulsing mic level ring/bar driven by RMS energy and a `"Searching knowledge base..."` / `"Thinking..."` badge when `agent_state` arrives.
  - Surface `ev.reason` / close code on `ws.onclose` instead of a generic `"Call ended"`.

### 4.7 Production Configuration (`docker-compose.prod.yml`, `backend/.env.example`)
Add and forward:
- `AZURE_OPENAI_REALTIME_DEPLOYMENT` (e.g. `gpt-realtime-mini`)
- `AZURE_OPENAI_REALTIME_API_VERSION` (optional, blank by default to use `/openai/v1/realtime`)
- `VOICE_PRIMARY_ENGINE` (default `auto`)

---

## 5. Verification Plan

1. **Backend unit & integration tests:** Expand `tests/test_fe4_voice_agent.py` to cover:
   - `AzureRealtimeVoiceProvider` URL construction (v1 vs legacy `api-version`), `session.update` payload, audio chunk streaming, tool calling, `cancel_output`, and `trigger_greeting`.
   - `GeminiLiveVoiceProvider` `thinkingBudget: 0` and `automaticActivityDetection` setup payload.
   - `CascadedZeroCostVoiceProvider` conversation memory and streamed LLM->TTS path.
   - `VoiceProviderRouter` `auto` priority (`azure_realtime` -> `gemini_live` -> `cascaded_zero_cost`) and `strict_privacy_mode` behavior.
   - `web_voice_ws` immediate accept + `session_status` / `session_ready` handshake.
2. **Frontend widget tests & build:** Add unit tests for `VoiceCallModal` state transitions (including `mic_error`, `session_ready` sample rate, `agent_state`) and run `npm run build:widget`.
3. **Live verification:** Confirm `trail.cmd check` passes before commit, and verify against the live/staging deployment once deployed.
