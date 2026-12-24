# Phase SI-4 Implementation Plan — Workplace & Messaging Channels: Slack, Microsoft Teams & WhatsApp Business (`§2.4`)

**Date:** 2026-12-24  
**Design spec:** [`docs/superpowers/specs/2026-12-24-phase-si-4-design.md`](../specs/2026-12-24-phase-si-4-design.md)  
**Baseline:** `09392f5` (`origin/main`, PR #134; Alembic head `035_governed_action_engine_and_hitl`)

## Execution Steps
1. **Migration `036_workplace_messaging_channels`, models & schemas (`SI-4.1-A-T01`):**
   - `backend/migrations/versions/036_workplace_messaging_channels.py`
   - `backend/models.py` (`ChannelInstallation`, `ChannelUserBinding`, `ChannelWebhookEvent`, `SupportEscalation.external_thread_id`)
   - `backend/schemas.py` (Channel installation/binding schemas + `external_thread_id` / `delivery_status`)
   - `tests/test_si4_migration_036.py`
2. **Shared governance core:**
   - `backend/services/channels/__init__.py`
   - `backend/services/channels/base.py`
3. **Slack App adapter & Beat/alert hooks (`SI-4.1-A-T02..T04`):**
   - `backend/services/channels/slack_adapter.py`
   - `backend/services/analysis_scheduler.py` (best-effort digest delivery)
   - `backend/services/alert_service.py` (best-effort alert delivery)
   - `backend/celery_app.py` (optional `channels.process_slack_turn` task)
4. **Microsoft Teams Bot adapter (`SI-4.1-B-T01..T03`):**
   - `backend/services/channels/teams_adapter.py`
5. **WhatsApp Business Cloud API adapter & 2-way escalation reply (`SI-4.1-C-T01..T03`):**
   - `backend/services/channels/whatsapp_adapter.py`
   - `backend/routers/voice.py` (dispatch outbound WhatsApp replies on `POST /api/voice/escalations/{id}/reply`)
   - `src/app/pages/dashboard/VoiceSupportPage.tsx` (+ `src/app/services/voiceService.ts` types if needed)
6. **Unified router & app mounting:**
   - `backend/routers/channels.py`
   - `backend/main.py`
7. **Offline test suites & frontend verification:**
   - `tests/test_si4_channels_security.py`
   - `tests/test_si4_teams_adapter.py`
   - Vitest check for `VoiceSupportPage.tsx`
8. **Verification, archiving & Trail check:**
   - `alembic heads`, `pytest`, `npm.cmd run typecheck`, `npx.cmd vitest run`, `npm.cmd run build`, `trail.cmd check --base origin/main`
   - Archive all 10 `SI-4` tasks in `todo.md` and record summary in `CHANGELOG.md`.
