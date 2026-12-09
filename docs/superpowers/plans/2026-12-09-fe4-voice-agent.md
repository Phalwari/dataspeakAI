# Phase FE-4 — `$0` Dual-Channel AI Voice Calling Customer Support Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a `$0` dual-channel AI voice support agent (Browser Widget `16 kHz` PCM WebSocket + Twilio `8 kHz μ-law` Media Streams) with Gemini Live Native Audio + `$0` Cascaded failover, `strict_privacy_mode` enforcement, sandboxed public RAG & Shopify live tools, Pragmatic Dual Handoff (DB-backed short-poll takeover + optional `<Dial>`), and a `/dashboard/voice-support` inbox.

**Architecture:** A single channel-agnostic `VoiceSessionOrchestrator` normalizes Web (`16 kHz` PCM) and Twilio (`8 kHz μ-law`) streams via `audio_codec.py`, delegates audio/LLM turns through `VoiceProviderRouter` (`GeminiLiveVoiceProvider` with 429 failover to `CascadedZeroCostVoiceProvider`), enforces `strict_privacy_mode`, `WidgetKeyDocument` allowlists, `LookupGuard` / `allow_connector_tools`, `mask_pii_text()`, `KnowledgeGap` capture, and `UsageReservation`/`UsageLedgerEntry(feature="voice_call")`, and connects to one `backend/routers/voice.py` router plus Preact `VoiceCallModal.tsx` and React `VoiceSupportPage.tsx`.

**Tech Stack:** FastAPI, SQLAlchemy 2.0, Alembic, `numpy`, `websockets`, `httpx`, `edge-tts` (lazy-imported), Preact + Web Audio API (Widget), React + Tailwind v4 + Vitest (Dashboard).

**Spec:** [docs/superpowers/specs/2026-12-09-fe4-voice-agent-design.md](file:///C:/Users/Umer/.gemini/antigravity/worktrees/Dataspeak/catch_up_main_trail/docs/superpowers/specs/2026-12-09-fe4-voice-agent-design.md)

---

## Global Constraints

- **Alembic:** Maintain a single linear head (`026_pluggable_connectors_and_shopify` → `027_voice_sessions_and_escalations`), preserve the full revision ID, guard all DDL operations with `sa.inspect(bind)`, and keep `disable_existing_loggers=False` in `backend/migrations/env.py`.
- **Python 3.14 Compatibility:** Do not import `audioop`; implement G.711 μ-law and resampling using `numpy` / Python stdlib.
- **Dependencies:** Add `edge-tts` to `backend/requirements.txt` and lazy-import it inside `CascadedZeroCostVoiceProvider` so `$0` offline tests pass without `edge-tts` installed.
- **Feature Flags:** `VOICE_AGENT_ENABLED=true`, `VOICE_PRIMARY_ENGINE=gemini_live` (rollback `cascaded`), `TWILIO_VOICE_ENABLED=true`.
- **Text PII Masking & Evidence Sanitization:** Use `pii_service.mask_pii_text()` for voice transcripts and escalation summaries, and `guardrail_service.sanitize_evidence_text()` on retrieved RAG chunks.
- **Strict Privacy:** `strict_privacy_mode=True` always routes to `CascadedZeroCostVoiceProvider` with non-training LLM providers; never free-tier Gemini Live.
- **Widget Focus-Restore Invariant:** `WidgetApp.tsx` must only restore focus to `launcherRef` when `isOpen` transitions from `true` to `false`.
- **Frontend Styling & Verification:** Direction B Dual-Theme semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `border-border`) only; must pass `npm run build:widget`, `npm run typecheck`, `npm test`, `npm run build`, `python -m pytest tests/test_fe4_voice_agent.py -q`, and `trail.cmd check`.

## Review Focus

- **Fail-closed Twilio signatures (Task 6):** Unset/invalid `X-Twilio-Signature` or missing `TWILIO_AUTH_TOKEN` on `POST /api/voice/twilio/incoming` and `POST /api/voice/twilio/connect-action` must reject with `403` rather than accepting unauthenticated requests.
- **Idempotent barge-in (Task 4):** Rapid duplicate `speech_started` / `barge_in` events while no output task is active must be an idempotent no-op without raising or tearing down the session loop.
- **Cross-visitor / cross-tenant escalation isolation (Task 6):** Polling or posting to `/api/voice/widget/escalations/{id}/messages` with a valid Widget HMAC token belonging to a different visitor/conversation or different tenant must return `404`/`403`.
- **Strict BYOK isolation (Task 3):** A tenant with `llm_key_mode="own"` and `byok_fallback_to_system=False` and no Google/Groq BYOK key must fail closed rather than silently falling back to global system env keys.
- **Suspended-tenant & voice-quota rejection (Task 4 & Task 6):** A suspended tenant (`status="suspended"`) or exhausted `TenantQuotaOverride.monthly_voice_minutes_limit` must be rejected before opening a voice session (`403`/`429` or WS policy close on Web; polite fallback TwiML on Twilio).

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/migrations/versions/027_voice_sessions_and_escalations.py` | Additive Alembic migration for 5 voice & escalation tables |
| `backend/models.py` | ORM models `VoiceConfig`, `VoiceCallSession`, `VoiceCallTurn`, `SupportEscalation`, `SupportEscalationMessage` |
| `backend/schemas.py` | Pydantic request/response schemas for voice config, sessions, turns, escalations, and escalation messages |
| `docs/database/Full_Project_Schemas.sql` | Canonical SQL DDL alignment for migration `027` tables |
| `backend/requirements.txt` & `backend/.env.example` | Add `edge-tts` dependency and voice feature/Twilio env vars |
| `backend/services/voice/__init__.py` | Package exports for voice runtime |
| `backend/services/voice/audio_codec.py` | Pure `numpy`/stdlib `8 kHz μ-law ↔ 16/24 kHz PCM`, resampling, and RMS VAD |
| `backend/services/voice/providers.py` | `VoiceEvent`, `VoiceProvider` ABC, `GeminiLiveVoiceProvider`, `CascadedZeroCostVoiceProvider`, `VoiceProviderRouter` |
| `backend/services/voice/orchestrator.py` | Channel-agnostic `VoiceSessionOrchestrator` (barge-in, tools, PII masking, gaps, usage metering, escalation) |
| `backend/services/usage_ledger_service.py` | Enforce `TenantQuotaOverride.monthly_voice_minutes_limit` when set for `feature="voice_call"` |
| `backend/routers/voice.py` | Unified Web WS, Twilio incoming/connect-action/WS, widget escalation poll/reply, and dashboard voice/inbox APIs |
| `backend/main.py` | Register `voice.router` |
| `tests/test_fe4_voice_agent.py` | `$0` offline CI test suite covering migration `027`, codec, providers, orchestrator, WS channels, handoff, and review-focus edge cases |
| `src/widget/ui/VoiceCallModal.tsx` | Preact Web Audio `16 kHz` PCM call modal, client VAD barge-in, captions, and human-takeover short-poll |
| `src/widget/ui/WidgetApp.tsx` | `"Call Support"` button, `sessionStorage` active escalation persistence, focus-restore preservation |
| `src/app/pages/dashboard/voiceSupport.ts` | Typed API client and pure formatting/action helpers for Voice Support |
| `src/app/pages/dashboard/VoiceSupportPage.tsx` | `/dashboard/voice-support` Direction B inbox, call transcripts, `EvidenceInspector` drawer, live reply, Promote/Gaps |
| `src/app/pages/dashboard/VoiceSupportPage.test.tsx` | Vitest unit/component tests for `VoiceSupportPage` & `voiceSupport.ts` |
| `src/app/pages/dashboard/ChatbotWidgetPage.tsx` | `VoiceConfig` settings card |
| `src/app/routes.ts` & `src/app/components/DashboardLayout.tsx` | Lazy route & sidebar nav entry for `/dashboard/voice-support` |

---

### Task 1 (`FE-4.1-A-T01`): Migration `027`, Voice & Escalation ORM Models, Schemas & Dependencies

**Files:**
- Create: `backend/migrations/versions/027_voice_sessions_and_escalations.py`
- Modify: `backend/models.py`, `backend/schemas.py`, `docs/database/Full_Project_Schemas.sql`, `backend/requirements.txt`, `backend/.env.example`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `026_pluggable_connectors_and_shopify` Alembic revision; `Tenant`, `WidgetKey`, `User` ORM models.
- Produces: `models.VoiceConfig`, `models.VoiceCallSession`, `models.VoiceCallTurn`, `models.SupportEscalation`, `models.SupportEscalationMessage`; `schemas.VoiceConfigUpsert`, `schemas.VoiceConfigResponse`, `schemas.VoiceCallSessionResponse`, `schemas.VoiceCallTurnResponse`, `schemas.SupportEscalationResponse`, `schemas.SupportEscalationMessageCreate`, `schemas.SupportEscalationMessageResponse`, `schemas.WidgetVoiceConfigResponse`.

- [ ] **Step 1: Write the failing migration test**

```python
# tests/test_fe4_voice_agent.py
def test_migration_027_upgrade_downgrade_upgrade_sqlite(tmp_path):
    # Run Alembic upgrade head, downgrade -1, upgrade head on a fresh SQLite DB
    # Assert single head == "027_voice_sessions_and_escalations"
    # Assert all 5 tables exist after upgrade and are removed after downgrade -1
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k migration -q`
Expected: FAIL (`027_voice_sessions_and_escalations` not found).

- [ ] **Step 3: Implement migration `027`, ORM models, schemas, SQL doc, and `edge-tts` dependency**

Create `backend/migrations/versions/027_voice_sessions_and_escalations.py` (`revision = "027_voice_sessions_and_escalations"`, `down_revision = "026_pluggable_connectors_and_shopify"`) guarding every table/index creation and drop with `sa.inspect(bind)`. Add the 5 ORM models to `backend/models.py`, matching Pydantic schemas to `backend/schemas.py`, table DDL to `docs/database/Full_Project_Schemas.sql`, `edge-tts==7.2.7` (or latest compatible pin) to `backend/requirements.txt`, and `VOICE_AGENT_ENABLED`, `VOICE_PRIMARY_ENGINE`, `TWILIO_VOICE_ENABLED`, `TWILIO_AUTH_TOKEN`, `GROQ_API_KEY` entries to `backend/.env.example`.

- [ ] **Step 4: Run migration test & Alembic head check**

Run: `Push-Location backend; python -m alembic -c alembic.ini heads; Pop-Location; python -m pytest tests/test_fe4_voice_agent.py -k migration -q`
Expected: Single head `027_voice_sessions_and_escalations (head)` and `1 passed`.

- [ ] **Step 5: Commit**

```bash
git add backend/migrations/versions/027_voice_sessions_and_escalations.py backend/models.py backend/schemas.py docs/database/Full_Project_Schemas.sql backend/requirements.txt backend/.env.example tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): add migration 027 and voice/escalation ORM models"
```

---

### Task 2 (`FE-4.1-A-T02`): Audio Codec Bridge & `VoiceProvider` Base Interface

**Files:**
- Create: `backend/services/voice/__init__.py`, `backend/services/voice/audio_codec.py`, `backend/services/voice/providers.py`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `numpy` (zero `audioop` import).
- Produces:
  - `ulaw_to_pcm16(ulaw_bytes: bytes) -> bytes`
  - `pcm16_to_ulaw(pcm_bytes: bytes) -> bytes`
  - `resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes`
  - `compute_rms_energy(pcm_bytes: bytes) -> float`
  - `is_speech_rms(pcm_bytes: bytes, threshold: float = 0.015) -> bool`
  - `VoiceEvent` dataclass/union + `VoiceProvider` ABC (`connect`, `send_audio`, `send_tool_result`, `cancel_output`, `events`, `close`).

- [ ] **Step 1: Write failing codec & VAD unit tests**

```python
def test_ulaw_pcm16_roundtrip_and_resampling():
    # Generate 20ms 440Hz sine wave at 16kHz PCM16
    # Resample 16k -> 8k -> encode ulaw -> decode ulaw -> resample 8k -> 16k
    # Assert output byte lengths, non-zero RMS correlation, and silence threshold behavior
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k codec -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.voice'`).

- [ ] **Step 3: Implement `audio_codec.py` and `VoiceProvider` ABC in `providers.py`**

Implement ITU-T G.711 μ-law companding tables/vectorized `numpy` functions, `numpy.interp` resampling, RMS energy calculation, and `VoiceEvent` + `VoiceProvider` ABC.

- [ ] **Step 4: Run codec tests**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k codec -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/voice/__init__.py backend/services/voice/audio_codec.py backend/services/voice/providers.py tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): add Python 3.14-safe audio codec bridge and VoiceProvider ABC"
```

---

### Task 3 (`FE-4.1-A-T03` + `FE-4.1-A-T04`): Dual-Engine `VoiceProvider`s, 429 Failover & `strict_privacy_mode`

**Files:**
- Modify: `backend/services/voice/providers.py`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `VoiceProvider`, `VoiceEvent`, `llm_generation_service` (Google key pool + `LLMGateway`), `TenantLLMProvider` / `Tenant` / `ai_credentials` BYOK resolution.
- Produces: `GeminiLiveVoiceProvider`, `CascadedZeroCostVoiceProvider`, `VoiceProviderRouter.open_session(db, tenant_id, strict_privacy_mode, system_prompt, tools, voice_name)`.

- [ ] **Step 1: Write failing provider, 429 failover, BYOK & strict-privacy tests**

Add tests in `tests/test_fe4_voice_agent.py` covering:
1. `test_gemini_live_provider_streams_audio_and_tool_calls`: mocked WS transport emits audio & tool_call events.
2. `test_cascaded_provider_stt_llm_tts_streaming`: mocked STT/LLM/TTS stream audio & handle tool loop without importing `edge_tts` at module load.
3. `test_voice_router_429_failover_to_cascaded`: `GeminiLive` raising 429/timeout automatically falls over to `CascadedZeroCostVoiceProvider`.
4. `test_voice_router_strict_privacy_never_uses_gemini_live`: `strict_privacy_mode=True` selects `CascadedZeroCostVoiceProvider` directly with `strict_privacy=True`.
5. `test_voice_router_byok_no_fallback_fails_closed`: *(Review Focus)* `llm_key_mode="own"` + `byok_fallback_to_system=False` with no Google/Groq key raises explicit `RuntimeError`/`ValueError` instead of using global env keys.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k "provider or failover or strict_privacy or byok" -q`
Expected: FAIL.

- [ ] **Step 3: Implement `GeminiLiveVoiceProvider`, `CascadedZeroCostVoiceProvider`, and `VoiceProviderRouter`**

Implement injectable WS/STT/TTS transports, tenant BYOK key resolution honoring `byok_fallback_to_system`, lazy `import edge_tts`, `VOICE_PRIMARY_ENGINE` flag handling, 429/timeout failover, and `strict_privacy_mode` enforcement.

- [ ] **Step 4: Run provider tests**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k "provider or failover or strict_privacy or byok" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/voice/providers.py tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): implement GeminiLive, CascadedZeroCost, 429 failover, and strict_privacy routing"
```

---

### Task 4 (`FE-4.1-B-T01` + `FE-4.1-B-T02`): `VoiceSessionOrchestrator`, Barge-In, Tool Sandbox & Voice Quota

**Files:**
- Modify: `backend/services/usage_ledger_service.py`
- Create: `backend/services/voice/orchestrator.py`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `VoiceProviderRouter`, `audio_codec`, `retrieve_rag_chunks`, `WidgetKeyDocument`, `sanitize_evidence_text`, `mask_pii_text`, `capture_knowledge_gap`, `BaseConnector.get_agent_tools()`, `usage_ledger_service.reserve_monthly_quota` & `settle_usage`.
- Produces: `VoiceSessionOrchestrator`, `check_voice_minutes_quota(db, tenant_id)`.

- [ ] **Step 1: Write failing orchestrator, barge-in, sandbox, PII & quota tests**

Add tests in `tests/test_fe4_voice_agent.py` covering:
1. `test_orchestrator_barge_in_cancels_output_within_250ms`: simulated `speech_started` cancels active TTS output task in `<= 0.25s` and emits `clear_audio` (Web) / `clear` (Twilio).
2. `test_orchestrator_idempotent_duplicate_barge_in`: *(Review Focus)* duplicate `speech_started` / `barge_in` with no active output task is a safe no-op.
3. `test_orchestrator_sandbox_blocks_unpublished_docs_and_masks_pii`: `search_public_kb` only returns `WidgetKeyDocument`-published docs; `VoiceCallTurn.transcript_masked` has zero raw email/phone/SSN; abstained turn creates `KnowledgeGap(source_channel="voice")`.
4. `test_orchestrator_shopify_lookup_order_and_voice_quota_override`: `allow_connector_tools=True` invokes `lookup_order` (passing `verified_caller_phone` on Twilio); `TenantQuotaOverride.monthly_voice_minutes_limit` blocks calls when exhausted and `UsageLedgerEntry(feature="voice_call")` settles `ceil(duration/60)`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k "orchestrator or barge_in or quota" -q`
Expected: FAIL.

- [ ] **Step 3: Implement `check_voice_minutes_quota` and `VoiceSessionOrchestrator`**

Add `check_voice_minutes_quota(db, tenant_id)` in `backend/services/usage_ledger_service.py` (summing `UsageLedgerEntry.billable_units` for `feature="voice_call"` in current billing period when `TenantQuotaOverride.monthly_voice_minutes_limit` is set). Implement `VoiceSessionOrchestrator` in `backend/services/voice/orchestrator.py` with cancellable outbound audio task, tool sandbox, PII masking, `KnowledgeGap` capture, and `UsageReservation(ttl_seconds=1800)` + settlement.

- [ ] **Step 4: Run orchestrator tests**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k "orchestrator or barge_in or quota" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/usage_ledger_service.py backend/services/voice/orchestrator.py tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): add VoiceSessionOrchestrator with barge-in, tool sandbox, PII masking, and voice quota"
```

---

### Task 5 (`FE-4.2-A-T01`): Pragmatic Dual Handoff (`escalate_to_human`)

**Files:**
- Modify: `backend/services/voice/orchestrator.py`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `models.SupportEscalation`, `models.SupportEscalationMessage`, `email_service.send_email`, `pii_service.mask_pii_text`.
- Produces: `VoiceSessionOrchestrator.execute_escalate_to_human(reason: str) -> Dict[str, Any]` (creates `SupportEscalation` + initial `SupportEscalationMessage`, emails tenant admins, sets session `status="escalated"`, emits `escalation_started` on Web or closes Twilio stream for `<Connect action>`).

- [ ] **Step 1: Write failing escalation handoff tests**

Add `test_escalate_to_human_creates_ticket_emails_admins_and_emits_takeover` asserting `SupportEscalation` + initial `SupportEscalationMessage` created with masked text, `email_service.send_email` called for tenant admins, and `escalation_started` emitted on Web WS.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k escalate -q`
Expected: FAIL.

- [ ] **Step 3: Implement `execute_escalate_to_human` in `orchestrator.py`**

Wire `SupportEscalation` + initial `SupportEscalationMessage` persistence, best-effort `email_service.send_email()` to tenant admins, `capture_knowledge_gap(..., reason="escalated", source_channel="voice")`, Web `escalation_started` payload, and Twilio stream exit flag.

- [ ] **Step 4: Run escalation tests**

Run: `python -m pytest tests/test_fe4_voice_agent.py -k escalate -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/voice/orchestrator.py tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): implement Pragmatic Dual Handoff in VoiceSessionOrchestrator"
```

---

### Task 6 (`FE-4.1-B-T03` + `FE-4.1-B-T04`): Unified Voice Router (`backend/routers/voice.py`) & Full Offline WS Suite

**Files:**
- Create: `backend/routers/voice.py`
- Modify: `backend/main.py`
- Test: `tests/test_fe4_voice_agent.py`

**Interfaces:**
- Consumes: `VoiceSessionOrchestrator`, `verify_widget_session_token`, `assert_tenant_active`, `get_current_user`, `auth.can_manage_keys`, `check_voice_minutes_quota`.
- Produces: HTTP & WebSocket routes under `/api/voice/*` mounted in `backend/main.py`.

- [ ] **Step 1: Write failing router & WebSocket integration tests**

Add `$0` offline FastAPI `TestClient` tests in `tests/test_fe4_voice_agent.py` covering:
1. `GET /api/voice/widget/config` & `WS /api/voice/web/ws` (`16 kHz` PCM round-trip, invalid token rejected, suspended tenant `403`/policy close, `VOICE_AGENT_ENABLED=false` fallback).
2. `POST /api/voice/twilio/incoming` + `POST /api/voice/twilio/connect-action` + `WS /api/voice/twilio/ws` (`8 kHz μ-law` Media Streams `start`/`media`/`clear`/`stop`, `<Dial>` on escalation when `forwarding_phone_number` set, polite `<Say><Hangup/>` when unset).
3. *(Review Focus)* Invalid/missing `X-Twilio-Signature` or unset `TWILIO_AUTH_TOKEN` returns `403`.
4. *(Review Focus)* `GET/POST /api/voice/widget/escalations/{id}/messages` cross-visitor/cross-tenant HMAC token returns `404`/`403`, while matching visitor receives operator replies from `POST /api/voice/escalations/{id}/reply`.
5. Dashboard `GET/PUT /api/voice/config`, `GET /api/voice/sessions`, `POST /api/voice/turns/{id}/promote-eval`, `POST /api/voice/turns/{id}/send-to-gaps`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe4_voice_agent.py -q`
Expected: FAIL (`voice` router not found).

- [ ] **Step 3: Implement `backend/routers/voice.py` and register in `backend/main.py`**

Implement all public/widget, Twilio (with HMAC-SHA1 `X-Twilio-Signature` helper and signed stream token), and dashboard routes with strict tenant isolation and RBAC. Register `voice.router` in `backend/main.py`.

- [ ] **Step 4: Run full FE-4 backend test suite**

Run: `python -m pytest tests/test_fe4_voice_agent.py -q`
Expected: All tests PASS (`0` network calls).

- [ ] **Step 5: Commit**

```bash
git add backend/routers/voice.py backend/main.py tests/test_fe4_voice_agent.py
git commit -m "feat(fe-4): add unified Web/Twilio voice router and offline CI test suite"
```

---

### Task 7 (`FE-4.2-A-T02`): Embedded Preact `"Call Support"` Button & `VoiceCallModal.tsx`

**Files:**
- Create: `src/widget/ui/VoiceCallModal.tsx`
- Modify: `src/widget/ui/WidgetApp.tsx`

**Interfaces:**
- Consumes: `GET /api/voice/widget/config`, `WS /api/voice/web/ws`, `GET/POST /api/voice/widget/escalations/{id}/messages`, `SessionData` (`session.token`).
- Produces: `VoiceCallModal` Preact component + `"Call Support"` launcher in `WidgetApp.tsx` (preserving `wasOpenRef` `isOpen` `true -> false` focus-restore rule and `sessionStorage` `activeEscalationId` persistence).

- [ ] **Step 1: Implement `src/widget/ui/VoiceCallModal.tsx` and wire into `src/widget/ui/WidgetApp.tsx`**

Build `VoiceCallModal.tsx` with `AudioContext` `16 kHz` PCM downsampler, client-side RMS VAD barge-in (clearing playback buffer + sending `{type: "barge_in"}`), live captions, mute/hangup buttons, and human text-takeover banner polling `GET /api/voice/widget/escalations/{id}/messages` every 2s. Wire `"Call Support"` button and `sessionStorage` `activeEscalationId` resumption into `WidgetApp.tsx` without altering the `wasOpenRef` focus-restore effect.

- [ ] **Step 2: Verify widget build & typecheck**

Run: `cmd.exe /c "npm run build:widget"` and `cmd.exe /c "npm run typecheck"`
Expected: Both exit `0` with zero errors.

- [ ] **Step 3: Commit**

```bash
git add src/widget/ui/VoiceCallModal.tsx src/widget/ui/WidgetApp.tsx
git commit -m "feat(fe-4): add Call Support button and VoiceCallModal to embedded widget"
```

---

### Task 8 (`FE-4.2-A-T03`): `VoiceSupportPage.tsx`, `ChatbotWidgetPage.tsx` VoiceConfig & Navigation

**Files:**
- Create: `src/app/pages/dashboard/voiceSupport.ts`, `src/app/pages/dashboard/VoiceSupportPage.tsx`, `src/app/pages/dashboard/VoiceSupportPage.test.tsx`
- Modify: `src/app/pages/dashboard/ChatbotWidgetPage.tsx`, `src/app/routes.ts`, `src/app/components/DashboardLayout.tsx`

**Interfaces:**
- Consumes: `/api/voice/config`, `/api/voice/sessions`, `/api/voice/escalations`, `/api/voice/turns/{id}/promote-eval`, `/api/voice/turns/{id}/send-to-gaps`, `EvidenceInspector` (`src/app/components/EvidenceInspector.tsx`).
- Produces: `/dashboard/voice-support` route & Direction B dual-theme console + `VoiceConfig` settings card in `ChatbotWidgetPage.tsx`.

- [ ] **Step 1: Write failing Vitest tests in `src/app/pages/dashboard/VoiceSupportPage.test.tsx`**

Test `voiceSupport.ts` API helpers, call session/turn rendering, citation drawer trigger, live escalation reply submission, and `"Promote to Eval"` / `"Send to Knowledge Gaps"` actions.

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/pages/dashboard/VoiceSupportPage.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `voiceSupport.ts`, `VoiceSupportPage.tsx`, `ChatbotWidgetPage.tsx` VoiceConfig card, `routes.ts`, and `DashboardLayout.tsx`**

Use Direction B semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `border-border`) only, reuse `EvidenceInspector` for turn citations, and gate `VoiceConfig` writes with `canManageKeys`.

- [ ] **Step 4: Run Vitest, typecheck & frontend build**

Run: `npx.cmd vitest run src/app/pages/dashboard/VoiceSupportPage.test.tsx` and `cmd.exe /c "npm run typecheck"`
Expected: All tests PASS, `0` typecheck errors.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/voiceSupport.ts src/app/pages/dashboard/VoiceSupportPage.tsx src/app/pages/dashboard/VoiceSupportPage.test.tsx src/app/pages/dashboard/ChatbotWidgetPage.tsx src/app/routes.ts src/app/components/DashboardLayout.tsx
git commit -m "feat(fe-4): add VoiceSupportPage inbox and ChatbotWidgetPage VoiceConfig settings"
```

---

### Task 9 (`FE-4.2-A-T04`): Full Verification, Docs (`AGENTS.md`, `CHANGELOG.md`, `todo.md`) & `trail.cmd check`

**Files:**
- Modify: `AGENTS.md`, `CHANGELOG.md`, `todo.md`

- [ ] **Step 1: Run full backend, frontend, widget & Trail verification**

Run:
- `Push-Location backend; python -m alembic -c alembic.ini heads; Pop-Location`
- `python -m pytest tests/test_fe4_voice_agent.py -q`
- `cmd.exe /c "npm run typecheck"`
- `cmd.exe /c "npm test"`
- `cmd.exe /c "npm run build"`
- `cmd.exe /c "npm run build:widget"`
- `trail.cmd check`

Expected: Single Alembic head `027_voice_sessions_and_escalations`, all tests and builds pass with `0` errors.

- [ ] **Step 2: Update `AGENTS.md`, `CHANGELOG.md`, and archive all 12 FE-4 tasks in `todo.md`**

Update `AGENTS.md` (Alembic head `027_voice_sessions_and_escalations`, `backend/services/voice/`, `backend/routers/voice.py`, `VoiceSupportPage.tsx`), log Phase FE-4 under `CHANGELOG.md` `## [Unreleased]`, mark `FE-4.1-A-T01..T04`, `FE-4.1-B-T01..T04`, and `FE-4.2-A-T01..T04` `[x]` with observed verification counts, move them to `## 📦 Archived / Completed Tasks`, and update `Selected phase work area` to `Phase FE-5` ready next.

- [ ] **Step 3: Final commit**

```bash
git add AGENTS.md CHANGELOG.md todo.md
git commit -m "docs(fe-4): archive FE-4 tasks and update AGENTS.md and CHANGELOG.md"
```
