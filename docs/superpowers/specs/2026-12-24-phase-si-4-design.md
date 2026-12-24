# Phase SI-4 Design — Workplace & Messaging Channels: Slack, Microsoft Teams & WhatsApp Business (`§2.4`)

**Date:** 2026-12-24  
**Release / Phase:** `SI-R3` / Phase `SI-4` (`SI-4.1-A`, `SI-4.1-B`, `SI-4.1-C`)  
**Pathway reference:** [`docs/strategic_integrations_expansion_pathway.md`](../../strategic_integrations_expansion_pathway.md#phase-si-4)  
**Baseline:** `09392f5` (`origin/main`, PR #134; Phases `SI-0`, `SI-1`, `SI-2`, `SI-3` completed & archived; Alembic head `035_governed_action_engine_and_hitl`; next migration `036_workplace_messaging_channels`)  
**Status:** Approved

---

## Intent & Why

Phase `SI-4` delivers signed, replay-safe **Slack**, **Microsoft Teams**, and **WhatsApp Business** adapters on top of Phase `SI-2`'s RLS/CLS data plane and Phase `SI-3`'s `GovernedActionEngine`, completing Release `SI-R3` (`SI-I09`). Internal teams consume RBAC/RLS-enforced conversational BI, scheduled `SavedAnalysis` digests, `AlertRule` anomalies, and interactive HITL approvals directly inside Slack and Teams. Customers receive mobile-concise public-knowledge support, dual-factor `lookup_order`, governed actions, and 2-way human handoff over WhatsApp Business.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Single linear, guarded Alembic migration `036_workplace_messaging_channels`.
  - `100%` rejection (`401`) of spoofed or replayed Slack, Teams, and WhatsApp webhooks; `403` drop for suspended tenants (`SI-CH-01`–`SI-CH-10`).
  - Full RBAC + `UserDatabaseAccess` + `apply_rls_and_cls_ast` + `pii_service` parity in Slack and Teams via **explicit `ChannelUserBinding` + verified-email auto-binding** (fail-closed otherwise).
  - Idempotent HITL `ActionApprovalRequest` approve/reject + `SupportEscalation` claim/reply from Slack Block Kit & Teams Adaptive Cards.
  - WhatsApp strict `publish_to_widgets` document isolation, restart-safe `wamid` deduplication, and 2-way human replies from `VoiceSupportPage.tsx`.
- **Non-Goals:**
  - Self-serve channel-onboarding UI wizard in `ChatbotWidgetPage.tsx` (Tenant Admin CRUD is exposed via REST API in `/api/channels/*`).
  - Live external Slack/Teams/Meta API calls in `$0` CI tests (all outbound transports and JWKS loaders are injectable).
- **Anti-Goals:**
  - Zero new top-level sidebar items (preserve `HP2-4.1-B` Focused/All toggle).
  - Zero write SQL against internal BI DBs.
  - Zero unmasked PII or unpublished internal docs leaking to WhatsApp.

## Approaches Considered

- **Chosen — Approach A:** Shared `backend/services/channels/base.py` governance core + thin protocol adapters (`slack_adapter.py`, `teams_adapter.py`, `whatsapp_adapter.py`) + Tenant Admin CRUD in `backend/routers/channels.py` + minimal `VoiceSupportPage.tsx` WhatsApp channel badge and reply delivery feedback.
- **Rejected — Approach B:** Approach A + self-serve channel-onboarding tab in `ChatbotWidgetPage.tsx` (adds extra frontend scope beyond the 10 mapped SI-4 tasks).
- **Rejected — Approach C:** Independent per-channel adapters (duplicates RBAC/RLS/PII/suspension/HITL security logic across Slack and Teams).

## Detailed Design

### 1. Migration `036_workplace_messaging_channels` (`SI-4.1-A-T01`)
Guarded with `sa.inspect(bind)` table/column checks and `sa.true()` defaults (`down_revision = "035_governed_action_engine_and_hitl"`):
1. **`channel_installations` (`ChannelInstallation`):** `id`, `tenant_id` (FK CASCADE), `provider` (`slack` | `teams` | `whatsapp`), `display_name`, `workspace_id`, `bot_app_id`, `encrypted_bot_token` (Fernet), `encrypted_signing_secret` (Fernet), `verify_token`, `default_channel_id`, `default_widget_key_id` (FK `widget_keys.id` SET NULL), `service_url`, `config_json`, `enabled`, `created_by_user_id`, timestamps. Unique `(tenant_id, provider, workspace_id)`.
2. **`channel_user_bindings` (`ChannelUserBinding`):** `id`, `tenant_id`, `installation_id` (FK CASCADE), `provider`, `external_user_id`, `external_email`, `user_id` (FK `users.id` CASCADE), `verified_via` (`admin` | `verified_email` | `oauth`), `is_active`, timestamps. Unique `(tenant_id, provider, external_user_id)`.
3. **`channel_webhook_events` (`ChannelWebhookEvent`):** `id`, `tenant_id`, `provider`, `external_event_id`, `status`, `created_at`. Unique `(tenant_id, provider, external_event_id)` for restart-safe deduplication.
4. **`support_escalations.external_thread_id` (nullable `String(191)`):** Stores WhatsApp recipient/thread metadata (`wa:<installation_id>:<customer_wa_id>`) without overloading `widget_session_id`.

### 2. Shared Governance Core (`backend/services/channels/base.py`)
- `MESSAGING_CHANNELS_ENABLED` kill-switch (`503` when disabled) and `is_tenant_suspended()` gate (`403` when suspended).
- Fernet secret encryption/decryption reusing `backend/crypto.py`.
- Restart-safe `record_or_check_webhook_event()` deduplication using savepoints.
- `resolve_bound_user()`: active `ChannelUserBinding` first; if absent and `verified_email` matches an active, verified `User` in the tenant, auto-creates `ChannelUserBinding(verified_via="verified_email")`; otherwise raises `403` (fail-closed).
- `run_governed_channel_bi()`: enforces `UserDatabaseAccess`, executes SQL through `sql_engine.execute_safe_sql(..., current_user=user)` (automatically compiling RLS/CLS AST policies), and masks output via `pii_service`.
- `resolve_channel_approval()` & `claim_or_reply_escalation()`: Tenant Admin RBAC + idempotent `GovernedActionEngine` calls and `SupportEscalation` thread updates.
- `register_channel_resolution_hooks()`: registers an idempotent callback with `action_engine.register_resolution_hook()`.

### 3. Slack App Adapter (`backend/services/channels/slack_adapter.py`, `SI-4.1-A-T02..T04`)
- `POST /api/channels/slack/events` and `POST /api/channels/slack/interactions` with constant-time `X-Slack-Signature` HMAC-SHA256 verification and `<= 300s` replay window (`401` on invalid/stale).
- Async Celery task dispatch (`channels.process_slack_turn` in `celery_app.py`) with inline fallback when Celery is unavailable or in eager tests (`< 3s` Slack ack).
- Block Kit formatters for BI answers with citations, `SavedAnalysis` digests (best-effort hook in `analysis_scheduler.py`), `AlertRule` anomalies (best-effort hook in `alert_service.py`), and interactive **Approve / Reject / Claim Escalation** buttons.

### 4. Microsoft Teams Bot Adapter (`backend/services/channels/teams_adapter.py`, `SI-4.1-B-T01..T03`)
- `POST /api/channels/teams/messages` verifying Bot Framework `Authorization: Bearer <jwt>` against JWKS (with injectable `jwks_loader` for `$0` offline CI tests; `401` on invalid/expired/mismatched `aud`/issuer).
- Adaptive Card v1.5 formatters for BI answers, digests, alerts, and HITL approvals with `Action.Execute` verbs (`approve_action`, `reject_action`, `claim_escalation`, `reply_escalation`).

### 5. WhatsApp Business Cloud API Adapter (`backend/services/channels/whatsapp_adapter.py`, `SI-4.1-C-T01..T03`)
- `GET /api/channels/whatsapp/webhook` Meta challenge verification and `POST /api/channels/whatsapp/webhook` constant-time `X-Hub-Signature-256` verification (`401` on tamper).
- `wamid` deduplication via `ChannelWebhookEvent` (`200 {"deduplicated": true}` on replay).
- Strict `publish_to_widgets == True` document isolation under `installation.default_widget_key_id`; mobile-concise PII-masked replies; `lookup_order` & `GovernedActionEngine` tool support (`channel="whatsapp"`).
- 2-way human replies from `VoiceSupportPage.tsx` via `POST /api/voice/escalations/{id}/reply` calling `whatsapp_adapter.deliver_escalation_reply()` best-effort.

### 6. Unified Router (`backend/routers/channels.py`) & `main.py`
- Signed webhook routes plus Tenant Admin CRUD (`/api/channels/installations`, `/api/channels/bindings`) never returning plaintext secrets.

### 7. Builder-Check Calls Made
- Added `channel_webhook_events` table in migration `036` for restart-safe `wamid` / `event_id` deduplication without requiring Redis.
- Added nullable `support_escalations.external_thread_id` in migration `036` so WhatsApp threads never overload `widget_session_id`.
- Used injectable HTTP/JWKS/Celery hooks on all 3 adapters so the entire `SI-4` pytest suite runs `$0` offline in CI.
