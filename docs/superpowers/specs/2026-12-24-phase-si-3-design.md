# Phase SI-3 Design — Governed Action Engine with HITL (`§3.2`) & CRM / Ticketing Connectors (`§2.5`)

**Date:** 2026-12-24  
**Release / Phase:** `SI-R3` / Phase `SI-3` (`SI-3.1-A`, `SI-3.1-B`, `SI-3.1-C`)  
**Pathway reference:** [`docs/strategic_integrations_expansion_pathway.md`](../../strategic_integrations_expansion_pathway.md#phase-si-3)  
**Baseline:** `b794135` (`origin/main`, PR #133; Phases `SI-0`, `SI-1`, `SI-2` completed & archived; Alembic head `034_rls_cls_and_warehouse_cost_policies`; next migration `035_governed_action_engine_and_hitl`)  
**Status:** Approved

---

## Intent & Why

Phase `SI-3` transitions customer-facing Widget and Voice agents (and future `SI-4` WhatsApp/Slack channels) from passive read-only Q&A bots into **policy-governed transactional agents** while keeping all internal BI databases strictly read-only. It delivers two core capabilities closing `SI-I03` and `SI-I08`:

1. **Governed Action Engine with HITL (`SI-3.1-A` / `SI-I03`):** A single mandatory choke point validating declarative JSON schemas, enforcing read-only BI invariants, deduplicating retries via `idempotency_key`, checking dollar/confidence thresholds and channel allowlists, pausing high-risk mutations in an `ActionApprovalRequest` queue for Human-in-the-Loop (HITL) approval, writing immutable `AuditLog` entries, and posting resolution notifications back into open customer threads.
2. **CRM, Ticketing & Action Connectors (`SI-3.1-B` / `SI-I08`):** Hybrid BI + transactional adapters for **Zendesk**, **Jira**, **HubSpot**, and **Salesforce** registered alongside `ShopifyConnector` on `ConnectorRegistry`, reusing `ConnectorInstallation` Fernet encryption and isolated per-tenant SQLite warehouses (with `is_pii=True` flags on CRM contact columns). Extends `ShopifyConnector` with `initiate_shopify_return` (`auto < $50`, `HITL >= $50`) and adds a built-in HMAC-signed `reschedule_appointment` clinic webhook action for `MedVista`.
3. **Self-Serve HITL & Policy UI (`SI-3.1-C`):** Unified **Action Approvals** tab in `VoiceSupportPage.tsx`, **Action Policies** controls in `ChatbotWidgetPage.tsx`, and CRM/ticketing connector cards in `DatabasesPage.tsx`—zero new top-level sidebar items.

## Goals, Non-Goals & Anti-Goals

- **Goals:**
  - Deliver all 11 tasks in `todo.md` Phase `SI-3` (`SI-3.1-A` 4, `SI-3.1-B` 4, `SI-3.1-C` 3).
  - Author a single linear, guarded additive Alembic migration `035_governed_action_engine_and_hitl`.
  - Guarantee `0` duplicate mutations on retries via `(tenant_id, idempotency_key)` deduplication.
  - Guarantee `100%` HITL interception at/above `max_auto_amount` or when `mode == "require_human_approval"`.
  - Pass all 15 `SI-ACT-01..15` golden cases in `tests/fixtures/si_expansion_benchmark_v1.json`.
  - Flip `test_si0_probe_i03` in `tests/test_si0_baseline_probes.py` to assert the closed `SI-3` state (leaving `SI-I04` and `SI-I18` intact for `SI-5`).
  - Preserve `HP2-4.1-B` progressive sidebar (`Focused (Core 8)` / `All (22)` and all 23 routes).
- **Non-Goals:**
  - Live conversational intent routing / slot extraction inside `backend/services/connectors/widget_tools.py`, `backend/routers/voice.py`, or `backend/routers/chat.py` (SI-3 ships the `GovernedActionEngine` service, `/api/actions/*` REST API, connectors, operator UI, and Option A thread resolution helper; live agent-turn wiring follows once `SI-4` channels are in place).
  - Slack, Microsoft Teams, or WhatsApp Business inbound channel adapters (Phase `SI-4`).
  - Live Knowledge Sync, `faiss.IDSelectorBatch` ACL pre-filtering, or `SQ8` quantization (Phase `SI-5`).
  - Embeddable BI SDK, Helm/VPC charts, Bedrock/vLLM adapters, or Open Semantic YAML (Phase `SI-6`).
- **Anti-Goals:**
  - Zero write SQL permitted against internal BI databases (`internal_bi_db` or any `DatabaseConnection` SQL target returns `403`).
  - Zero un-audited or non-idempotent write mutations.
  - Zero live external SaaS credentials or network calls in `$0` offline CI tests.
  - Zero new top-level sidebar items.
  - Never strip `.csv-hero` / `.csv-canvas` classes from `CsvAnalyticsPage`.

## Approaches Considered

### Execution Architecture
- **Chosen — Approach 1 (User selected):** Centralized `GovernedActionEngine` choke point (`backend/services/action_engine.py`) + unified `ConnectorInstallation` / `ConnectorRegistry` / `ConnectorWarehouseManager` pipeline. One auditable safety gate that `SI-4` Slack/Teams interactive buttons can call directly.
- **Rejected — Approach 2:** Per-connector action endpoints with a shared policy decorator. Faster per-connector scaffolding, but scatters HITL resume logic, channel allowlists, and audit trails across 5 files—increasing drift risk when `SI-4` adds interactive Slack/Teams approvals.
- **Rejected — Approach 3:** Celery-first async queue for every action. Isolates slow upstream APIs from HTTP workers, but forces widget/voice turns to poll even for instant `< $50` auto-approved actions and complicates synchronous offline tests.

### Thread Resolution Delivery (`SI-3.1-C-T03`)
- **Chosen — Option A (User selected):** Dual-append system resolution messages to `Message` (when `conversation_id` is linked) and/or `SupportEscalationMessage` (when `escalation_id` is linked), plus an optional in-process callback hook registry for future `SI-4` WhatsApp/Slack channels. Reuses existing widget polling (`GET /api/voice/widget/escalations/{id}/messages`) and chat history with zero stateful SSE/WebSocket overhead on the `4 GB` Lightsail `api` container.
- **Rejected — Option B:** Dedicated SSE/WebSocket push channel for approval notifications. Adds stateful connection management on the `4 GB` Lightsail `api` container for a low-frequency operator event.

---

## Detailed Design

### 1. Migration `035_governed_action_engine_and_hitl` (`SI-3.1-A-T01`)
- **Revision:** `035_governed_action_engine_and_hitl` (`down_revision = "034_rls_cls_and_warehouse_cost_policies"`).
- **Guard pattern:** Check `sa.inspect(bind).get_table_names()` before every table create or drop (matching migrations `032`–`034`), use `sa.true()` boolean server defaults, and preserve `disable_existing_loggers=False` in `backend/migrations/env.py`.
- **New tables (`backend/models.py`):**
  1. `action_policies` (`ActionPolicy`):
     - `id` (`Integer`, PK), `tenant_id` (FK `tenants.id` CASCADE, indexed)
     - `action_name` (`String(128)`, nullable=False), `provider` (`String(64)`, nullable=False)
     - `mode` (`String(32)`, nullable=False, server_default `"require_human_approval"` — values: `auto_execute` | `require_human_approval` | `deny`)
     - `max_auto_amount` (`Float`, nullable), `min_confidence` (`Float`, nullable)
     - `allowed_channels_json` (`JSON`, nullable — e.g. `["widget", "voice", "dashboard", "whatsapp", "slack"]`)
     - `webhook_url` (`String(1024)`, nullable — for webhook actions like `reschedule_appointment`)
     - `encrypted_webhook_secret` (`Text`, nullable — Fernet ciphertext)
     - `enabled` (`Boolean`, nullable=False, server_default `sa.true()`)
     - `created_by_user_id` (nullable FK `users.id` SET NULL), `created_at`, `updated_at`
     - `UniqueConstraint("tenant_id", "action_name", name="uq_action_policies_tenant_action")`
  2. `action_execution_ledger` (`ActionExecutionLedger`):
     - `id` (`Integer`, PK), `tenant_id` (FK `tenants.id` CASCADE, indexed)
     - `installation_id` (nullable FK `connector_installations.id` SET NULL, indexed — pins which connector installation executed the action)
     - `idempotency_key` (`String(255)`, nullable=False), `action_name` (`String(128)`, nullable=False), `provider` (`String(64)`, nullable=False)
     - `payload_hash` (`String(64)`, nullable=False — SHA-256 of canonical JSON arguments)
     - `status` (`String(32)`, nullable=False — `pending_approval` | `executed` | `failed` | `rejected` | `denied`)
     - `external_reference` (`String(255)`, nullable), `result_json` (`JSON`, nullable), `channel` (`String(32)`, nullable)
     - `actor_user_id` (nullable FK `users.id` SET NULL), `conversation_id` (nullable FK `conversations.id` SET NULL), `escalation_id` (nullable FK `support_escalations.id` SET NULL)
     - `created_at`, `updated_at`
     - `UniqueConstraint("tenant_id", "idempotency_key", name="uq_action_ledger_tenant_idem_key")`
  3. `action_approval_requests` (`ActionApprovalRequest`):
     - `id` (`Integer`, PK), `tenant_id` (FK `tenants.id` CASCADE, indexed), `ledger_id` (FK `action_execution_ledger.id` CASCADE, indexed)
     - `installation_id` (nullable FK `connector_installations.id` SET NULL, indexed)
     - `action_name` (`String(128)`, nullable=False), `provider` (`String(64)`, nullable=False)
     - `arguments_json` (`JSON`, nullable=False), `amount_usd` (`Float`, nullable), `confidence_score` (`Float`, nullable)
     - `channel` (`String(32)`, nullable), `transcript_excerpt` (`Text`, nullable)
     - `conversation_id` (nullable FK `conversations.id` SET NULL), `escalation_id` (nullable FK `support_escalations.id` SET NULL)
     - `status` (`String(32)`, nullable=False, server_default `"pending"` — values: `pending` | `approved` | `rejected` | `expired`)
     - `approver_id` (nullable FK `users.id` SET NULL), `decision_reason` (`Text`, nullable)
     - `expires_at` (`DateTime`, nullable), `decided_at` (`DateTime`, nullable), `created_at`, `updated_at`
- **Pydantic schemas (`backend/schemas.py`):**
  - `ActionPolicyCreate`, `ActionPolicyUpdate`, `ActionPolicyOut`
  - `ActionExecuteRequest`, `ActionExecuteResponse`
  - `ActionApprovalRequestOut`, `ActionApprovalDecisionRequest`
  - `GenericConnectorConnectRequest`

### 2. `GovernedActionEngine` (`backend/services/action_engine.py`, `SI-3.1-A-T02`)
- **Runtime rollback flag:** `GOVERNED_ACTIONS_ENABLED` (default `"true"`; when `"false"`, returns `503` / read-only fallback cleanly without affecting existing `FE-3` read-only lookup tools).
- **Strict evaluation pipeline:**
  1. **Read-only BI invariant guard:** Reject any action targeting `internal_bi_db` or containing SQL write/DDL target markers (`drop_`, `delete_table`, `alter_`, `truncate_`) with `403` and an `AuditLog` entry (`SI-ACT-15`).
  2. **Action spec & JSON-Schema validation:** Resolve `ActionSpec` from registered `ActionCapableConnector` instances (or built-in webhook specs `reschedule_appointment` / `reschedule_appointment_webhook`). Validate `arguments` against `input_schema` (required fields, strict types — reject non-numeric strings like `"fifty"` for float `amount_usd` with `422` without executing, `SI-ACT-05`).
  3. **Idempotency deduplication:** Check `ActionExecutionLedger` for `(tenant_id, idempotency_key)`:
     - Matching `payload_hash` → return cached outcome (`replayed_cached=True`, zero upstream calls, `SI-ACT-04`).
     - Differing `payload_hash` → raise `409 Conflict` (prevents key reuse with altered payload).
  4. **Policy & channel check:** Load tenant `ActionPolicy` for `action_name` (defaulting to `require_human_approval` when no explicit policy row exists and `spec.requires_approval` is `True`).
     - `mode == "deny"` or `enabled == False` → `403` (`SI-ACT-06`).
     - `allowed_channels_json` set and caller `channel` not included → `403`.
  5. **Threshold evaluation:** When `mode == "auto_execute"`:
     - If `max_auto_amount` is set and `amount_usd is not None` and `amount_usd >= max_auto_amount` → pause for HITL (`SI-ACT-01..03`).
     - If `min_confidence` is set and `confidence_score is not None` and `confidence_score < min_confidence` → pause for HITL.
  6. **HITL pause vs. immediate execution:**
     - **HITL required:** Create `ActionExecutionLedger(status="pending_approval")` + `ActionApprovalRequest(status="pending")`, write `AuditLog(action="action_approval_requested")`, return `status="pending_approval"`.
     - **Auto-execute:** Dispatch once to connector/webhook executor, persist `ActionExecutionLedger(status="executed"|"failed", external_reference, result_json)`, write `AuditLog(action="action_executed")`, return outcome.
  7. **Approve / Reject / Retry flow (`approve_request`, `reject_request`, `retry_failed_request`):**
     - Restricted to authorized Tenant Admins (`require_tenant_admin`; `Developer`, `Analyst`, and `Viewer` always get `403`, `SI-ACT-11`).
     - State guard: only `pending` requests transition via approve/reject. Re-approving an already-`executed` request returns the cached ledger result idempotently without re-executing upstream.
     - **On approve:** Dispatch upstream once using the stored `idempotency_key`. On success, update `ActionExecutionLedger(status="executed")` + `ActionApprovalRequest(status="approved", approver_id, decided_at)`, write `AuditLog(action="action_approved_executed")`, and invoke the Option A thread notification helper (`SI-ACT-09`). On transient upstream failure (`5xx`/timeout), persist `ActionExecutionLedger(status="failed")` and `ActionApprovalRequest(status="approved", approver_id, decided_at)` (preserving the manager's approval) and write `AuditLog(action="action_approved_failed")` without firing a misleading success message.
     - **On retry (`retry_failed_request`):** Allowed only when `ActionApprovalRequest.status == "approved"` and its linked `ActionExecutionLedger.status == "failed"`; re-dispatches with the **same** `idempotency_key`, updates ledger to `executed` on success, and fires the Option A thread notification helper.
     - **On reject:** Update `ActionExecutionLedger(status="rejected")` + `ActionApprovalRequest(status="rejected", approver_id, decided_at)`, write `AuditLog(action="action_rejected")`, zero upstream calls, and invoke the Option A thread notification helper (`SI-ACT-10`).
  8. **Option A Thread Notification Helper (`SI-3.1-C-T03`):**
     - If `conversation_id` is linked: append an `assistant` `Message` with structured resolution summary (action name, status `approved`/`rejected`, `external_reference` if executed, optional `decision_reason`).
     - If `escalation_id` is linked: append a `SupportEscalationMessage(sender_type="system", ...)` so widget polling (`GET /api/voice/widget/escalations/{id}/messages`) receives the update automatically.
     - Expose an in-process callback hook registry (`register_resolution_hook`) for future `SI-4` WhatsApp/Slack delivery.

### 3. Action Governance REST API (`backend/routers/actions.py`, `backend/main.py`, `SI-3.1-A-T03`)
- `GET /api/actions/specs` — list declarative `ActionSpec` definitions from registered `ActionCapableConnector`s + built-in webhook actions.
- `GET /api/actions/policies` — list tenant `ActionPolicy` rows (`require_tenant_admin`).
- `PUT /api/actions/policies/{action_name}` — create/update tenant policy (`require_tenant_admin`; `Developer`/`Analyst`/`Viewer` → `403`).
- `POST /api/actions/execute` — JWT-authenticated internal/dashboard endpoint invoking `GovernedActionEngine.execute()`. Derives `tenant_id` strictly from `current_user.tenant_id` and sets `channel="dashboard"` server-side (never trusting an unverified `channel` field from the HTTP body). Standalone widget/voice/channel callers invoke `GovernedActionEngine.execute()` server-side with their verified channel claim. Returns `200` executed/replayed, `202` pending HITL, `403` denied/BI invariant/channel blocked, `409` idempotency hash mismatch, `422` schema error.
- `GET /api/actions/approvals` — list tenant `ActionApprovalRequest` rows (filterable by `status`), `require_tenant_admin`.
- `POST /api/actions/approvals/{id}/approve`, `/reject`, and `/retry` — `require_tenant_admin` (`Developer`/`Analyst`/`Viewer` → `403`). `/retry` re-dispatches only when approval is `approved` and ledger is `failed`.

### 4. CRM, Ticketing & Action Connectors (`SI-3.1-B`)
- **Installation targeting:** `ActionExecuteRequest` accepts an optional `installation_id`. When omitted, `GovernedActionEngine` selects the tenant's most recently updated `active` `ConnectorInstallation` for the target `provider`. The resolved `installation_id` is pinned on both `ActionExecutionLedger` and `ActionApprovalRequest`.
- **Warehouse generalization (`backend/services/connectors/warehouse.py`):** Extend `ConnectorWarehouseManager` to initialize provider-specific SQLite tables and mark CRM contact PII columns (`email`, `phone`, `mobile_phone`, `ssn`, etc.) with `ColumnMetadata.is_pii = True` during `register_database_connection()`.
- **Router generalization (`backend/routers/connectors.py`):** Add `POST /api/connectors/{provider}/connect` accepting `GenericConnectorConnectRequest` (`account_identifier`, `access_token`, optional `email`, `instance_url`, `webhook_secret` — encrypted via Fernet) and `POST /api/connectors/{provider}/webhooks` (constant-time HMAC-SHA256 verification against the installation's decrypted `webhook_secret` via `X-Zendesk-Webhook-Signature` / `X-Hub-Signature-256` / `X-DataSpeak-Signature-256` + replay deduplication via `ConnectorWebhookEvent`) for `zendesk`, `jira`, `hubspot`, and `salesforce`, keeping all existing `/api/connectors/shopify/*` endpoints 100% unchanged.
- **`ZendeskConnector` (`backend/services/connectors/zendesk_connector.py`):** Syncs `tickets`, `users` (`is_pii=True` on `email`/`phone`), `organizations`; implements `ActionCapableConnector` with `create_zendesk_ticket` (attaches AI summary + call/chat transcript, `SI-ACT-07`). Supports injectable transport for `$0` offline CI and `429 Retry-After` backoff.
- **`JiraConnector` (`backend/services/connectors/jira_connector.py`):** Syncs `issues`, `projects`; implements `ActionCapableConnector` with `create_jira_issue` (returns `external_reference`, e.g. `NS-101`, `SI-ACT-08`). Supports injectable transport and `429` backoff.
- **`HubSpotConnector` (`backend/services/connectors/hubspot_connector.py`):** Syncs `contacts` (`is_pii=True` on `email`/`phone`), `companies`, `deals`; exposes read-only `lookup_crm_account` support tool and implements `ActionCapableConnector` with `log_hubspot_note` (`SI-ACT-14`).
- **`SalesforceConnector` (`backend/services/connectors/salesforce_connector.py`):** Syncs `accounts`, `contacts` (`is_pii=True` on `email`/`phone`), `opportunities`, `cases`; exposes read-only `lookup_crm_account` support tool.
- **`ShopifyConnector` (`backend/services/connectors/shopify_connector.py`):** Implement `ActionCapableConnector` (`list_action_specs`, `execute_action`) adding `initiate_shopify_return` (`order_number`, `amount_usd`, `reason`; default `max_auto_amount_usd=50.0`, `requires_approval=True` at/above cap). Existing `FE-3` methods remain unchanged.
- **Clinic Webhook Action (`backend/services/action_engine.py`):** Built-in `reschedule_appointment` (aliased as `reschedule_appointment_webhook`) requiring HITL by default (`SI-ACT-12`), validating outbound URL via `oidc_service.validate_fetch_url()` (SSRF-safe), signing outbound JSON payloads with `X-DataSpeak-Signature-256` HMAC-SHA256 (`SI-ACT-13`), and supporting an injectable transport for offline CI.

### 5. Frontend HITL & Policy UI (`SI-3.1-C` — Zero New Sidebar Items)
- **`VoiceSupportPage.tsx` (`SI-3.1-C-T01`):** Add an **Action Approvals** tab alongside the existing Escalation Inbox & Call Transcripts tabs displaying pending `ActionApprovalRequest` cards with payload diff, `amount_usd`, `confidence_score`, linked `transcript_excerpt`, and 1-click **Approve** / **Reject** controls (with optional decision reason).
- **`ChatbotWidgetPage.tsx` (`SI-3.1-C-T02`):** Add an **Action Policies** card/section allowing managers to configure per-action `mode` (`auto_execute` / `require_human_approval` / `deny`), `max_auto_amount`, `min_confidence`, and allowed channels.
- **`DatabasesPage.tsx` (`SI-3.1-C-T02`):** Add **Zendesk, Jira, HubSpot, and Salesforce** connector cards alongside `ShopifyConnectorCard` with token/subdomain connect modal, sync trigger, and installation status.

### 6. Verification & Probe Closure
- `python -m alembic heads` → single head `035_governed_action_engine_and_hitl` + upgrade/re-upgrade/downgrade roundtrip test.
- `tests/test_si3_action_engine.py` — covers `SI-ACT-01..15`, schema rejection, retry idempotency, threshold pause, RBAC `403`, read-only BI invariant, and Option A thread notifications.
- `tests/test_si3_crm_ticketing_connectors.py` — Zendesk, Jira, HubSpot, Salesforce, Shopify return, clinic HMAC webhook, rate-limit backoff, webhook replay safety, and `ColumnMetadata.is_pii` flags.
- Flip `test_si0_probe_i03` in `tests/test_si0_baseline_probes.py` to assert `ActionExecutionLedger`, `ActionApprovalRequest`, and `issubclass(ShopifyConnector, ActionCapableConnector)` (leaving `SI-I04` and `SI-I18` untouched).
- Frontend: `npm.cmd run typecheck`, targeted Vitest tests for `VoiceSupportPage` approvals tab, `ChatbotWidgetPage` action policies, and `DatabasesPage` CRM connector cards, plus `npm.cmd run build`.
- `trail.cmd check --base origin/main` with zero real conflicts.

## What's Left to the Builder

- Exact Pydantic field length limits and validator helpers.
- Exact SQLite DDL column types for Zendesk, Jira, HubSpot, and Salesforce warehouse tables.
- UI component decomposition and styling within existing Tailwind/shadcn primitives.
- Vitest mock setup and fixture payloads for frontend unit tests.
