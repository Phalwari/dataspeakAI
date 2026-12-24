# Phase SI-3 — Governed Action Engine with HITL & CRM / Ticketing Connectors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver DataSpeakAI Phase `SI-3` (`SI-R3`): the centralized `GovernedActionEngine` with idempotency and Human-in-the-Loop (HITL) approvals, hybrid Zendesk/Jira/HubSpot/Salesforce connectors, Shopify returns, an HMAC-signed clinic reschedule webhook, and self-serve HITL/policy UI inside existing dashboard hubs.

**Architecture:** All mutating actions route through a single `GovernedActionEngine` choke point (`backend/services/action_engine.py`) backed by guarded migration `035_governed_action_engine_and_hitl` (`action_policies`, `action_execution_ledger`, `action_approval_requests`). Connectors reuse `BaseConnector` + `ActionCapableConnector`, `ConnectorRegistry`, `ConnectorInstallation` Fernet encryption, `ConnectorWebhookEvent` replay dedup, and isolated per-tenant SQLite warehouses (`is_pii=True` on CRM contact columns). Resolution updates dual-append to `Message` and/or `SupportEscalationMessage` (Option A) with an in-process hook registry for future `SI-4` channels.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, `httpx`, SQLite, React 19, TypeScript, Vite, Tailwind CSS v4, Vitest, Pytest.

**Spec:** [`docs/superpowers/specs/2026-12-24-phase-si-3-design.md`](../specs/2026-12-24-phase-si-3-design.md)

## Global Constraints

- Single linear guarded Alembic head `035_governed_action_engine_and_hitl` (`down_revision = "034_rls_cls_and_warehouse_cost_policies"`), using `sa.inspect(bind)` guards and `sa.true()` boolean server defaults; preserve `disable_existing_loggers=False` in `backend/migrations/env.py`.
- Internal BI databases remain 100% read-only (`internal_bi_db` / SQL write/DDL target markers return `403` + `AuditLog`).
- `GOVERNED_ACTIONS_ENABLED` rollback flag defaults to `"true"`; when `"false"`, action execution returns `503` without affecting `FE-3` read-only lookup tools.
- `require_tenant_admin` gates all `ActionPolicy` reads/writes and all `ActionApprovalRequest` list/approve/reject/retry endpoints (`Developer`, `Analyst`, and `Viewer` receive `403`).
- `POST /api/actions/execute` derives `tenant_id` strictly from `current_user.tenant_id` and hardcodes `channel="dashboard"` server-side (never trusting a client-supplied `channel` field).
- Zero live external SaaS credentials or network calls in `$0` offline CI tests; every connector and webhook executor accepts an injectable transport.
- Zero new top-level sidebar items (`HP2-4.1-B` `Focused (Core 8)` / `All (22)` and all 23 routes preserved; never strip `.csv-hero`/`.csv-canvas` from `CsvAnalyticsPage`).
- Live conversational intent routing / slot extraction inside `widget_tools.py`, `voice.py`, and `chat.py` is explicitly out of scope for `SI-3`.

## Review Focus

1. **Idempotency key reuse with a mutated payload** (`same idempotency_key`, different `arguments`) → must return `409 Conflict` and never execute or silently replay the old result. *(Pinned in Task 2 / Task 4.)*
2. **Transient upstream failure (`5xx` / timeout) during HITL approval** → approval stays `approved`, ledger records `failed` (no misleading customer success message posted), and `POST /api/actions/approvals/{id}/retry` safely re-dispatches with the exact same `idempotency_key`. *(Pinned in Task 2 / Task 3 / Task 4.)*
3. **Cross-tenant approval / policy / installation access** → Tenant B admin trying to approve/reject/retry Tenant A's `ActionApprovalRequest` or execute against Tenant A's `installation_id` must return `404` with zero cross-tenant mutation. *(Pinned in Task 3 / Task 4.)*
4. **SSRF attempt via clinic webhook URL (`reschedule_appointment`)** → private/link-local URLs (`http://169.254.169.254/...`, `http://127.0.0.1/...`) must be rejected via `oidc_service.validate_fetch_url()` before any HTTP dispatch. *(Pinned in Task 7 / Task 8.)*
5. **Type coercion smuggling in JSON-Schema validation** → passing `amount_usd: "50"` (string) or `amount_usd: true` (`bool` subclasses `int` in Python) must be rejected with `422` and zero execution. *(Pinned in Task 2 / Task 4.)*

## File Structure

| File | Responsibility |
|---|---|
| `backend/migrations/versions/035_governed_action_engine_and_hitl.py` | Guarded additive migration for `action_policies`, `action_execution_ledger`, `action_approval_requests` |
| `backend/models.py` | ORM models `ActionPolicy`, `ActionExecutionLedger`, `ActionApprovalRequest` |
| `backend/schemas.py` | Pydantic schemas for action policies, execute requests/responses, approvals, generic connector connect |
| `backend/services/action_engine.py` | `GovernedActionEngine`, strict schema validator, built-in `reschedule_appointment` webhook executor, Option A thread resolution helper & hook registry |
| `backend/routers/actions.py` | REST endpoints under `/api/actions/*` with `require_tenant_admin` RBAC |
| `backend/main.py` | Mount `actions` router |
| `backend/services/connectors/warehouse.py` | Provider-specific SQLite warehouse tables + `ColumnMetadata.is_pii = True` tagging |
| `backend/routers/connectors.py` | Generalized `POST /api/connectors/{provider}/connect` & `/webhooks` for `zendesk`, `jira`, `hubspot`, `salesforce` |
| `backend/services/connectors/zendesk_connector.py` | `ZendeskConnector` (`BaseConnector` + `ActionCapableConnector`: `create_zendesk_ticket`) |
| `backend/services/connectors/jira_connector.py` | `JiraConnector` (`BaseConnector` + `ActionCapableConnector`: `create_jira_issue`) |
| `backend/services/connectors/hubspot_connector.py` | `HubSpotConnector` (`BaseConnector` + `ActionCapableConnector`: `lookup_crm_account`, `log_hubspot_note`) |
| `backend/services/connectors/salesforce_connector.py` | `SalesforceConnector` (`BaseConnector`: `lookup_crm_account`) |
| `backend/services/connectors/shopify_connector.py` | Implement `ActionCapableConnector` (`initiate_shopify_return`) on `ShopifyConnector` |
| `backend/services/connectors/registry.py` | Register `zendesk`, `jira`, `hubspot`, `salesforce` alongside `shopify` |
| `src/app/pages/dashboard/VoiceSupportPage.tsx` | **Action Approvals** tab alongside Escalation Inbox & Call Transcripts |
| `src/app/pages/dashboard/ActionPoliciesPanel.tsx` | Self-serve Action Policies editor card (`mode`, `max_auto_amount`, `min_confidence`, `allowed_channels`) |
| `src/app/pages/dashboard/ChatbotWidgetPage.tsx` | Mount `ActionPoliciesPanel` |
| `src/app/pages/dashboard/CrmTicketingConnectorsCard.tsx` | Zendesk, Jira, HubSpot, Salesforce connect/sync cards |
| `src/app/pages/dashboard/DatabasesPage.tsx` | Mount `CrmTicketingConnectorsCard` alongside `ShopifyConnectorCard` |
| `tests/test_si3_migration_035.py` | Migration `035` upgrade/re-upgrade/downgrade roundtrip test |
| `tests/test_si3_action_engine.py` | `SI-ACT-01..15`, Review Focus 1–3 & 5, rollback flag, Option A thread notification E2E |
| `tests/test_si3_crm_ticketing_connectors.py` | Offline connector suite (429 backoff, HMAC webhook + replay, PII flags, registry parity, SSRF) |
| `tests/test_si0_baseline_probes.py` | Flip `test_si0_probe_i03` to assert closed `SI-3` state |
| `src/app/__tests__/VoiceSupportApprovalsTab.test.tsx` | Vitest test for Action Approvals tab |
| `src/app/__tests__/ActionPoliciesAndConnectors.test.tsx` | Vitest test for `ActionPoliciesPanel` and `CrmTicketingConnectorsCard` |

---

### Task 1 (`SI-3.1-A-T01`): Migration `035`, ORM Models & Pydantic Schemas

**Files:**
- Create: `backend/migrations/versions/035_governed_action_engine_and_hitl.py`
- Modify: `backend/models.py`
- Modify: `backend/schemas.py`
- Test: `tests/test_si3_migration_035.py`

**Interfaces:**
- Consumes: `034_rls_cls_and_warehouse_cost_policies`, `tenants.id`, `users.id`, `connector_installations.id`, `conversations.id`, `support_escalations.id`.
- Produces:
  - ORM classes: `models.ActionPolicy` (`action_policies`), `models.ActionExecutionLedger` (`action_execution_ledger`), `models.ActionApprovalRequest` (`action_approval_requests`) — ledger & approval both include nullable `installation_id` FK `connector_installations.id` (`ON DELETE SET NULL`).
  - Pydantic schemas in `backend/schemas.py`: `ActionPolicyCreate`, `ActionPolicyUpdate`, `ActionPolicyOut`, `ActionExecuteRequest`, `ActionExecuteResponse`, `ActionApprovalRequestOut`, `ActionApprovalDecisionRequest`, `GenericConnectorConnectRequest`.

- [ ] **Step 1: Write the failing migration test**

In `tests/test_si3_migration_035.py`, add `test_migration_035_roundtrip(tmp_path)`: run `alembic upgrade head`, verify single head `035_governed_action_engine_and_hitl`, verify all 3 tables exist with expected columns (including `installation_id` on `action_execution_ledger` and `action_approval_requests`) and unique constraints (`uq_action_policies_tenant_action`, `uq_action_ledger_tenant_idem_key`), re-run `upgrade 035_governed_action_engine_and_hitl` (idempotency), then `downgrade 034_rls_cls_and_warehouse_cost_policies` and verify all 3 tables are dropped cleanly.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_si3_migration_035.py -v`
Expected: FAIL (revision `035_governed_action_engine_and_hitl` not found).

- [ ] **Step 3: Implement migration `035`, ORM models, and Pydantic schemas**

Follow the exact `_has_table()` guard pattern in `backend/migrations/versions/034_rls_cls_and_warehouse_cost_policies.py`. Use `server_default=sa.true()` for `ActionPolicy.enabled`, `server_default="require_human_approval"` for `ActionPolicy.mode`, and `server_default="pending"` for `ActionApprovalRequest.status`. Add matching ORM models to `backend/models.py` and Pydantic schemas to `backend/schemas.py`. Never return `encrypted_webhook_secret` in `ActionPolicyOut`.

- [ ] **Step 4: Verify migration head and roundtrip test pass**

Run: `python -m alembic heads; python -m pytest tests/test_si3_migration_035.py -v`
Expected: single head `035_governed_action_engine_and_hitl (head)` and `1 passed`.

- [ ] **Step 5: Commit**

```bash
git add backend/migrations/versions/035_governed_action_engine_and_hitl.py backend/models.py backend/schemas.py tests/test_si3_migration_035.py
git commit -m "feat(si-3): add guarded migration 035, action governance models, and schemas"
```

---

### Task 2 (`SI-3.1-A-T02`): `GovernedActionEngine`, Clinic Webhook Executor & Option A Thread Helper

**Files:**
- Create: `backend/services/action_engine.py`
- Test: `tests/test_si3_action_engine.py` (initial unit tests; expanded in Tasks 4 & 11)

**Interfaces:**
- Consumes: `models.ActionPolicy`, `models.ActionExecutionLedger`, `models.ActionApprovalRequest`, `models.ConnectorInstallation`, `models.Message`, `models.SupportEscalationMessage`, `services.audit_service.record_audit_event`, `services.crypto_service.decrypt_secret`, `services.oidc_service.validate_fetch_url`, `services.connectors.base.ActionCapableConnector`, `services.connectors.base.ActionSpec`, `services.connectors.base.ActionExecutionOutcome`, `services.connectors.registry.default_registry`.
- Produces:
  - `class ActionEngineError(Exception)` (with `.status_code: int`, `.code: str`, `.detail: str`)
  - `is_governed_actions_enabled() -> bool` (reads `GOVERNED_ACTIONS_ENABLED`, default `"true"`)
  - `register_resolution_hook(hook: Callable[[Dict[str, Any]], None]) -> None` and `clear_resolution_hooks() -> None`
  - `get_builtin_action_specs() -> List[ActionSpec]` (includes `reschedule_appointment` and alias `reschedule_appointment_webhook`, `requires_approval=True`)
  - `list_all_action_specs() -> List[ActionSpec]`
  - `class GovernedActionEngine`:
    - `__init__(self, *, webhook_transport: Optional[Callable[[str, bytes, Dict[str, str]], Dict[str, Any]]] = None, connector_factory: Optional[Callable[[models.ConnectorInstallation, Session], Any]] = None)`
    - `execute(self, db: Session, *, tenant_id: int, action_name: str, arguments: Dict[str, Any], idempotency_key: str, channel: str, actor_user_id: Optional[int] = None, actor_email: Optional[str] = None, installation_id: Optional[int] = None, confidence_score: Optional[float] = None, transcript_excerpt: Optional[str] = None, conversation_id: Optional[int] = None, escalation_id: Optional[int] = None) -> Dict[str, Any]`
    - `approve_request(self, db: Session, *, tenant_id: int, approval_id: int, approver: models.User, decision_reason: Optional[str] = None) -> Dict[str, Any]`
    - `reject_request(self, db: Session, *, tenant_id: int, approval_id: int, approver: models.User, decision_reason: Optional[str] = None) -> Dict[str, Any]`
    - `retry_failed_request(self, db: Session, *, tenant_id: int, approval_id: int, approver: models.User) -> Dict[str, Any]`

- [ ] **Step 1: Write failing unit tests in `tests/test_si3_action_engine.py`**

Add tests for:
- `test_schema_rejects_string_and_bool_for_numeric_amount` (`"50"` and `True` both raise `ActionEngineError` with `status_code=422`, zero ledger execution) — *Review Focus #5*.
- `test_readonly_bi_invariant_blocks_sql_write_targets` (`target="internal_bi_db"` or `action_name="drop_customer_table"` raises `403`, writes `AuditLog`).
- `test_idempotency_dedup_and_hash_mismatch_conflict` (identical retry returns `replayed_cached=True` with `executions == 1`; mutated payload with same `idempotency_key` raises `409 Conflict`) — *Review Focus #1*.
- `test_threshold_auto_under_cap_hitl_at_and_above_cap` (`35.0 < 50.0` executes; `50.0 >= 50.0` and `240.0 >= 50.0` pause as `pending_approval`).
- `test_transient_failure_on_approve_allows_retry_same_idem_key` (first upstream call raises `RuntimeError("503")` → approval stays `approved`, ledger `failed`, zero customer success message; `retry_failed_request` succeeds with exact same `idempotency_key` and notifies thread) — *Review Focus #2*.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_si3_action_engine.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.action_engine'`).

- [ ] **Step 3: Implement `backend/services/action_engine.py`**

Enforce strict pipeline order in `execute()`:
1. `is_governed_actions_enabled()` → `503` if disabled.
2. Read-only BI invariant guard (`internal_bi_db`, `drop_`, `delete_table`, `alter_`, `truncate_`) → `403` + `record_audit_event`.
3. Resolve `ActionSpec` (registered `ActionCapableConnector`s + built-in webhook specs). Validate `arguments` strictly against `input_schema` (check `isinstance(val, bool)` explicitly before `isinstance(val, (int, float))`).
4. Canonical SHA-256 `payload_hash`. Check `ActionExecutionLedger` by `(tenant_id, idempotency_key)` → replay cached on match, `409` on mismatch.
5. Resolve `installation_id` if provided (verify `tenant_id` ownership → `404` if cross-tenant); otherwise pick latest `active` installation for `provider`.
6. Policy (`mode`, `enabled`, `allowed_channels_json`) + threshold checks (`amount_usd >= max_auto_amount` or `confidence_score < min_confidence` → HITL).
7. Built-in `reschedule_appointment` executor validates `policy.webhook_url` via `oidc_service.validate_fetch_url()` (raising `403` on SSRF block) and signs canonical JSON body with `X-DataSpeak-Signature-256: sha256=<hex>`.
8. Option A notification helper appends `Message(role="assistant", ...)` when `conversation_id` is set and `SupportEscalationMessage(sender_type="system", ...)` when `escalation_id` is set, then invokes registered resolution hooks.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_si3_action_engine.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/action_engine.py tests/test_si3_action_engine.py
git commit -m "feat(si-3): implement GovernedActionEngine with HITL, idempotency, and Option A thread notifications"
```

---

### Task 3 (`SI-3.1-A-T03`): Action Governance REST API (`backend/routers/actions.py`)

**Files:**
- Create: `backend/routers/actions.py`
- Modify: `backend/main.py` (include `actions.router`)
- Test: `tests/test_si3_action_engine.py`

**Interfaces:**
- Consumes: `GovernedActionEngine`, `ActionEngineError`, `list_all_action_specs`, `dependencies.get_current_user`, `dependencies.require_tenant_admin`, `schemas.ActionPolicyUpdate`, `schemas.ActionPolicyOut`, `schemas.ActionExecuteRequest`, `schemas.ActionExecuteResponse`, `schemas.ActionApprovalRequestOut`, `schemas.ActionApprovalDecisionRequest`.
- Produces:
  - `GET /api/actions/specs` (authenticated tenant user)
  - `GET /api/actions/policies` (`require_tenant_admin`)
  - `PUT /api/actions/policies/{action_name}` (`require_tenant_admin`)
  - `POST /api/actions/execute` (`get_current_user`; derives `tenant_id` from `current_user.tenant_id`, hardcodes `channel="dashboard"`)
  - `GET /api/actions/approvals` (`require_tenant_admin`; optional `?status=`)
  - `POST /api/actions/approvals/{approval_id}/approve` (`require_tenant_admin`)
  - `POST /api/actions/approvals/{approval_id}/reject` (`require_tenant_admin`)
  - `POST /api/actions/approvals/{approval_id}/retry` (`require_tenant_admin`)

- [ ] **Step 1: Write failing API RBAC & cross-tenant tests in `tests/test_si3_action_engine.py`**

Add tests asserting:
- `Developer`, `Analyst`, and `Viewer` receive `403` on `GET/PUT /api/actions/policies`, `GET /api/actions/approvals`, and `POST /api/actions/approvals/{id}/{approve|reject|retry}`.
- Tenant B `Admin` receives `404` when approving/rejecting/retrying Tenant A's approval request or executing against Tenant A's `installation_id` — *Review Focus #3*.
- `POST /api/actions/execute` ignores any `channel` field in the JSON body and always enforces `channel="dashboard"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_si3_action_engine.py -k "api or rbac or cross_tenant" -v`
Expected: FAIL (`404 Not Found` for `/api/actions/*`).

- [ ] **Step 3: Implement `backend/routers/actions.py` and mount in `backend/main.py`**

Translate `ActionEngineError` into `HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.detail})`. Encrypt `webhook_secret` via `services.crypto_service.encrypt_secret` on `PUT /api/actions/policies/{action_name}`. Return `202` when `status == "pending_approval"` and `200` when executed/replayed on `POST /api/actions/execute`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_si3_action_engine.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/routers/actions.py backend/main.py tests/test_si3_action_engine.py
git commit -m "feat(si-3): expose /api/actions REST API with Tenant Admin RBAC"
```

---

### Task 4 (`SI-3.1-A-T04`): Complete `SI-ACT-01..15` Mutation Safety Suite

**Files:**
- Modify: `tests/test_si3_action_engine.py`

**Interfaces:**
- Consumes: `tests/fixtures/si_expansion_benchmark_v1.json` (`governed_action_hitl` cases `SI-ACT-01..15`), `GovernedActionEngine`, `/api/actions/*`.
- Produces: Deterministic offline suite proving `0` duplicate mutations, `100%` HITL interception, `100%` audit coverage, `GOVERNED_ACTIONS_ENABLED=false` rollback returning `503`.

- [ ] **Step 1: Add parametrized/explicit tests covering all 15 `SI-ACT-01..15` scenarios plus `GOVERNED_ACTIONS_ENABLED=false` rollback**

Explicitly verify `SI-ACT-01` (`$35` auto), `SI-ACT-02` (`$50` HITL), `SI-ACT-03` (`$240` HITL), `SI-ACT-04` (3 attempts → 1 execution), `SI-ACT-05` (`"fifty"` → `422`), `SI-ACT-06` (`deny` → `403`), `SI-ACT-09` (approve → executed + `AuditLog`), `SI-ACT-10` (reject → `rejected`, 0 upstream calls), `SI-ACT-11` (Viewer → `403`), `SI-ACT-12` (`reschedule_appointment` HITL), `SI-ACT-13` (`X-DataSpeak-Signature-256` header present), `SI-ACT-15` (`drop_customer_table` / `internal_bi_db` → `403`), plus `allowed_channels_json` denial (`403`) and `GOVERNED_ACTIONS_ENABLED=false` (`503`).

- [ ] **Step 2: Run full `test_si3_action_engine.py`**

Run: `python -m pytest tests/test_si3_action_engine.py -v`
Expected: PASS (0 failures).

- [ ] **Step 3: Commit**

```bash
git add tests/test_si3_action_engine.py
git commit -m "test(si-3): add SI-ACT mutation safety and rollback suite"
```

---

### Task 5 (`SI-3.1-B-T01`): Warehouse/Router Generalization + `ZendeskConnector` & `JiraConnector`

**Files:**
- Modify: `backend/services/connectors/warehouse.py`
- Modify: `backend/routers/connectors.py`
- Create: `backend/services/connectors/zendesk_connector.py`
- Create: `backend/services/connectors/jira_connector.py`
- Modify: `backend/services/connectors/registry.py`

**Interfaces:**
- Consumes: `BaseConnector`, `ActionCapableConnector`, `ActionSpec`, `ActionExecutionOutcome`, `SyncResult`, `ToolResult`, `ConnectorWarehouseManager`, `ConnectorWebhookEvent`, `schemas.GenericConnectorConnectRequest`.
- Produces:
  - `ConnectorWarehouseManager.upsert_provider_bundle(provider: str, path: Path, bundle: Dict[str, list[Dict[str, Any]]]) -> int`
  - `ConnectorWarehouseManager.register_database_connection(..., provider: str = "shopify", display_label: Optional[str] = None)` (backward-compatible default; tags CRM/ticketing contact PII columns `email`, `phone`, `mobile_phone`, `ssn` with `ColumnMetadata.is_pii = True`).
  - `POST /api/connectors/{provider}/connect` and `POST /api/connectors/{provider}/webhooks` in `backend/routers/connectors.py` supporting `zendesk`, `jira`, `hubspot`, `salesforce` (keeping `/api/connectors/shopify/*` untouched).
  - `ZendeskConnector` (`provider_name = "zendesk"`, `create_zendesk_ticket` attaching `summary` + `transcript`) and `JiraConnector` (`provider_name = "jira"`, `create_jira_issue` returning key e.g. `NS-101`), both with injectable `transport` and `429 Retry-After` backoff (max 3 attempts).

- [ ] **Step 1: Extend `ConnectorWarehouseManager` with provider-specific SQLite DDL & PII column tagging**

Keep `upsert_bundle()` for `shopify` intact; add `upsert_provider_bundle()` for:
- `zendesk`: `tickets`, `users` (`email`, `phone` PII), `organizations`
- `jira`: `issues`, `projects`
- `hubspot`: `contacts` (`email`, `phone` PII), `companies`, `deals`
- `salesforce`: `accounts`, `contacts` (`email`, `phone`, `mobile_phone` PII), `opportunities`, `cases`
During `register_database_connection()`, mark matching PII column names with `ColumnMetadata.is_pii = True` and `pii_type` (`"email"` / `"phone"` / `"ssn"`).

- [ ] **Step 2: Implement `ZendeskConnector` and `JiraConnector` and register both in `registry.py`**

Both subclass `BaseConnector` and satisfy `ActionCapableConnector`. Implement constant-time webhook HMAC verification helpers and `429 Retry-After` backoff with injectable `sleep_fn` (so tests run in `< 0.1s`).

- [ ] **Step 3: Generalize `backend/routers/connectors.py`**

Add `POST /api/connectors/{provider}/connect` (`require_source_manager`, Fernet-encrypts credentials + optional `webhook_secret`) and `POST /api/connectors/{provider}/webhooks` (constant-time HMAC verification against `X-Zendesk-Webhook-Signature` / `X-Hub-Signature-256` / `X-DataSpeak-Signature-256` + `ConnectorWebhookEvent` replay dedup). Keep all existing `/api/connectors/shopify/*` routes unchanged.

- [ ] **Step 4: Run existing Shopify tests to confirm zero regressions**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/services/connectors/warehouse.py backend/routers/connectors.py backend/services/connectors/zendesk_connector.py backend/services/connectors/jira_connector.py backend/services/connectors/registry.py
git commit -m "feat(si-3): add Zendesk and Jira connectors with generalized warehouse and webhook routes"
```

---

### Task 6 (`SI-3.1-B-T02`): `HubSpotConnector` & `SalesforceConnector`

**Files:**
- Create: `backend/services/connectors/hubspot_connector.py`
- Create: `backend/services/connectors/salesforce_connector.py`
- Modify: `backend/services/connectors/registry.py`

**Interfaces:**
- Consumes: `BaseConnector`, `ActionCapableConnector`, `ConnectorWarehouseManager.upsert_provider_bundle`, `ToolResult`.
- Produces:
  - `HubSpotConnector` (`provider_name = "hubspot"`): syncs `contacts`, `companies`, `deals`; exposes read-only `lookup_crm_account` tool in `get_agent_tools()`; implements `ActionCapableConnector` with `log_hubspot_note` (`SI-ACT-14`).
  - `SalesforceConnector` (`provider_name = "salesforce"`): syncs `accounts`, `contacts`, `opportunities`, `cases`; exposes read-only `lookup_crm_account` tool in `get_agent_tools()`.
  - Registered in `default_registry` alongside `shopify`, `zendesk`, `jira`.

- [ ] **Step 1: Implement `HubSpotConnector` and `SalesforceConnector`**

Both use parameterized SQLite queries in `lookup_crm_account` (no f-string SQL), injectable HTTP transports, and `429 Retry-After` backoff.

- [ ] **Step 2: Register `hubspot` and `salesforce` in `backend/services/connectors/registry.py`**

Verify `sorted(default_registry.list_providers())` includes `["hubspot", "jira", "salesforce", "shopify", "zendesk"]`.

- [ ] **Step 3: Quick import & registry smoke check**

Run: `python -c "import sys; sys.path.insert(0, 'backend'); from services.connectors.registry import default_registry; print(sorted(default_registry.list_providers()))"`
Expected: `['hubspot', 'jira', 'salesforce', 'shopify', 'zendesk']`.

- [ ] **Step 4: Commit**

```bash
git add backend/services/connectors/hubspot_connector.py backend/services/connectors/salesforce_connector.py backend/services/connectors/registry.py
git commit -m "feat(si-3): add HubSpot and Salesforce hybrid CRM connectors"
```

---

### Task 7 (`SI-3.1-B-T03`): `ShopifyConnector` Action Mixin & Close `SI-I03` Probe

**Files:**
- Modify: `backend/services/connectors/shopify_connector.py`
- Modify: `tests/test_si0_baseline_probes.py`

**Interfaces:**
- Consumes: `ActionCapableConnector`, `ActionSpec`, `ActionExecutionOutcome`.
- Produces: `ShopifyConnector.list_action_specs()` returning `initiate_shopify_return` (`order_number: string`, `amount_usd: number`, `reason: string`; `requires_approval=True`, `max_auto_amount_usd=50.0`), and `ShopifyConnector.execute_action()` using an injectable `action_transport` (never making live network calls in offline mode).

- [ ] **Step 1: Implement `list_action_specs()` and `execute_action()` on `ShopifyConnector`**

Do not modify any existing `FE-3` abstract method implementations or `get_agent_tools()` behavior.

- [ ] **Step 2: Flip `test_si0_probe_i03` in `tests/test_si0_baseline_probes.py`**

Rename to `test_si0_probe_i03_action_engine_present_after_si3()` and assert `hasattr(models, "ActionExecutionLedger")`, `hasattr(models, "ActionApprovalRequest")`, and `issubclass(ShopifyConnector, ActionCapableConnector)`. Leave `SI-I04` and `SI-I18` untouched.

- [ ] **Step 3: Run baseline probes and FE-3 Shopify tests**

Run: `python -m pytest tests/test_si0_baseline_probes.py tests/test_fe3_shopify_connector.py -v`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add backend/services/connectors/shopify_connector.py tests/test_si0_baseline_probes.py
git commit -m "feat(si-3): implement ActionCapableConnector on ShopifyConnector and close SI-I03 probe"
```

---

### Task 8 (`SI-3.1-B-T04`): Offline CRM/Ticketing Connector Test Suite

**Files:**
- Create: `tests/test_si3_crm_ticketing_connectors.py`

**Interfaces:**
- Consumes: `ZendeskConnector`, `JiraConnector`, `HubSpotConnector`, `SalesforceConnector`, `ShopifyConnector`, `GovernedActionEngine`, `default_registry`, `/api/connectors/{provider}/{connect|webhooks}`.
- Produces: Complete `$0` offline verification for all 4 new connectors, `ShopifyConnector` return action, and clinic webhook HMAC + SSRF guard.

- [ ] **Step 1: Write `tests/test_si3_crm_ticketing_connectors.py`**

Test cases:
- `test_registry_parity_all_five_providers` (`hubspot`, `jira`, `salesforce`, `shopify`, `zendesk`).
- `test_zendesk_sync_pii_flags_and_create_ticket_with_transcript` (`SI-ACT-07`).
- `test_jira_sync_and_create_issue_external_reference` (`SI-ACT-08`).
- `test_hubspot_sync_pii_flags_lookup_and_log_note_idempotent` (`SI-ACT-14`).
- `test_salesforce_sync_pii_flags_and_lookup_crm_account`.
- `test_shopify_return_action_spec_and_execution`.
- `test_connector_429_retry_after_backoff` (injectable transport returns `429` then `200`).
- `test_webhook_hmac_verification_and_replay_dedup` (bad HMAC → `401`; valid HMAC twice → `processed` then `duplicate_ignored`).
- `test_clinic_reschedule_webhook_blocks_ssrf_and_signs_hmac` (`169.254.169.254` & `127.0.0.1` → `403`; public HTTPS URL → `X-DataSpeak-Signature-256` verified) — *Review Focus #4*.

- [ ] **Step 2: Run the connector suite**

Run: `python -m pytest tests/test_si3_crm_ticketing_connectors.py -v`
Expected: PASS.

- [ ] **Step 3: Commit**

```bash
git add tests/test_si3_crm_ticketing_connectors.py
git commit -m "test(si-3): add offline CRM, ticketing, webhook, and SSRF connector suite"
```

---

### Task 9 (`SI-3.1-C-T01`): Action Approvals Tab in `VoiceSupportPage.tsx`

**Files:**
- Modify: `src/app/pages/dashboard/VoiceSupportPage.tsx`
- Create: `src/app/__tests__/VoiceSupportApprovalsTab.test.tsx`

**Interfaces:**
- Consumes: `GET /api/actions/approvals`, `POST /api/actions/approvals/{id}/approve`, `/reject`, `/retry`.
- Produces: **Action Approvals** tab alongside existing Escalation Inbox & Call Transcripts tabs showing status filter, `action_name`, `provider`, `amount_usd`, `confidence_score`, `transcript_excerpt`, formatted JSON `arguments_json` payload, optional decision reason input, and 1-click **Approve** / **Reject** (and **Retry** when `status === "approved"` & ledger failed).

- [ ] **Step 1: Write failing Vitest test `src/app/__tests__/VoiceSupportApprovalsTab.test.tsx`**

Verify tab renders pending approval card with amount/confidence/transcript, clicking **Approve** calls `POST /api/actions/approvals/{id}/approve`, clicking **Reject** calls `POST /api/actions/approvals/{id}/reject`, and `403` displays a clear permission message without crashing.

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/__tests__/VoiceSupportApprovalsTab.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Add Action Approvals tab to `VoiceSupportPage.tsx`**

Reuse existing `VoiceSupportPage.tsx` styling tokens, Lucide icons, and Sonner `toast` feedback. Keep zero new top-level sidebar entries.

- [ ] **Step 4: Run Vitest and typecheck**

Run: `npx.cmd vitest run src/app/__tests__/VoiceSupportApprovalsTab.test.tsx; npm.cmd run typecheck`
Expected: PASS, 0 TS errors.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/VoiceSupportPage.tsx src/app/__tests__/VoiceSupportApprovalsTab.test.tsx
git commit -m "feat(si-3): add HITL Action Approvals tab to VoiceSupportPage"
```

---

### Task 10 (`SI-3.1-C-T02`): Action Policies Panel & CRM/Ticketing Connector Cards

**Files:**
- Create: `src/app/pages/dashboard/ActionPoliciesPanel.tsx`
- Modify: `src/app/pages/dashboard/ChatbotWidgetPage.tsx`
- Create: `src/app/pages/dashboard/CrmTicketingConnectorsCard.tsx`
- Modify: `src/app/pages/dashboard/DatabasesPage.tsx`
- Create: `src/app/__tests__/ActionPoliciesAndConnectors.test.tsx`

**Interfaces:**
- Consumes: `GET /api/actions/specs`, `GET /api/actions/policies`, `PUT /api/actions/policies/{action_name}`, `GET /api/connectors`, `POST /api/connectors/{provider}/connect`, `POST /api/connectors/{id}/sync`.
- Produces:
  - `ActionPoliciesPanel` mounted inside `ChatbotWidgetPage.tsx` (configure `mode`, `max_auto_amount`, `min_confidence`, `allowed_channels_json`, optional `webhook_url` / `webhook_secret`).
  - `CrmTicketingConnectorsCard` mounted inside `DatabasesPage.tsx` alongside `ShopifyConnectorCard` (cards for Zendesk, Jira, HubSpot, Salesforce with connect modal, sync trigger, and active status badge).

- [ ] **Step 1: Write failing Vitest test `src/app/__tests__/ActionPoliciesAndConnectors.test.tsx`**

Verify `ActionPoliciesPanel` loads specs/policies and saves updated `mode` / `max_auto_amount` via `PUT /api/actions/policies/{action_name}`; verify `CrmTicketingConnectorsCard` renders Zendesk, Jira, HubSpot, Salesforce cards and calls `POST /api/connectors/zendesk/connect` on submit.

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/__tests__/ActionPoliciesAndConnectors.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `ActionPoliciesPanel.tsx`, `CrmTicketingConnectorsCard.tsx`, and mount both**

Mount `ActionPoliciesPanel` inside `ChatbotWidgetPage.tsx` and `CrmTicketingConnectorsCard` inside `DatabasesPage.tsx` right next to `ShopifyConnectorCard`. Zero new top-level sidebar items; never touch `.csv-hero`/`.csv-canvas`.

- [ ] **Step 4: Run Vitest, typecheck, and existing DatabasesPage test**

Run: `npx.cmd vitest run src/app/__tests__/ActionPoliciesAndConnectors.test.tsx src/app/__tests__/DatabasesPageWarehouse.test.tsx; npm.cmd run typecheck`
Expected: PASS, 0 TS errors.

- [ ] **Step 5: Commit**

```bash
git add src/app/pages/dashboard/ActionPoliciesPanel.tsx src/app/pages/dashboard/ChatbotWidgetPage.tsx src/app/pages/dashboard/CrmTicketingConnectorsCard.tsx src/app/pages/dashboard/DatabasesPage.tsx src/app/__tests__/ActionPoliciesAndConnectors.test.tsx
git commit -m "feat(si-3): add ActionPoliciesPanel in ChatbotWidgetPage and CRM/ticketing cards in DatabasesPage"
```

---

### Task 11 (`SI-3.1-C-T03`): End-to-End Resolution Notification Verification & Phase Archive

**Files:**
- Modify: `tests/test_si3_action_engine.py`
- Modify: `todo.md`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: All Phase `SI-3` services, routers, connectors, and UI components.
- Produces: Full E2E proof of `$75` return → `pending_approval` → Admin approve → single upstream execution → Option A dual-append to `Message` and `SupportEscalationMessage` → visible via `GET /api/voice/widget/escalations/{id}/messages`, plus archived `todo.md` and updated `CHANGELOG.md`.

- [ ] **Step 1: Add `test_e2e_approve_75_return_notifies_conversation_and_escalation` to `tests/test_si3_action_engine.py`**

Create a linked `Conversation` and `SupportEscalation`, execute a `$75` `initiate_shopify_return` (`max_auto_amount=50.0`), assert `pending_approval`, approve via `POST /api/actions/approvals/{id}/approve` as Tenant Admin, assert upstream executed exactly **once**, assert a new `Message(role="assistant")` and `SupportEscalationMessage(sender_type="system")` were appended, and assert a second approve call returns cached result with upstream count still `1`.

- [ ] **Step 2: Run full Phase SI-3 backend & frontend verification**

Run:
```powershell
python -m alembic heads
python -m pytest tests/test_si3_migration_035.py tests/test_si3_action_engine.py tests/test_si3_crm_ticketing_connectors.py tests/test_si0_baseline_probes.py tests/test_fe3_shopify_connector.py -v
npm.cmd run typecheck
npx.cmd vitest run src/app/__tests__/VoiceSupportApprovalsTab.test.tsx src/app/__tests__/ActionPoliciesAndConnectors.test.tsx src/app/__tests__/DatabasesPageWarehouse.test.tsx
npm.cmd run build
trail.cmd check --base origin/main
```
Expected: All pass with 0 failures, 0 TS/build errors, single Alembic head `035_governed_action_engine_and_hitl`, and 0 real `trail` conflicts.

- [ ] **Step 3: Archive Phase `SI-3` (`11/11`) in `todo.md` and log summary in `CHANGELOG.md`**

Move all 11 completed `SI-3.1-*` task blocks to `todo.md` `## 📦 Archived / Completed Tasks` with `[Completed: YYYY-MM-DD | ...]` metadata and update `CHANGELOG.md` `## [Unreleased]`.

- [ ] **Step 4: Commit**

```bash
git add tests/test_si3_action_engine.py todo.md CHANGELOG.md
git commit -m "docs(si-3): add E2E thread notification test and archive completed Phase SI-3 (11/11)"
```
