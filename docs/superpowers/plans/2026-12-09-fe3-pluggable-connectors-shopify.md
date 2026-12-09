# Phase FE-3: Pluggable BaseConnector & Shopify Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement all 11 tasks of Phase FE-3 — reusable `BaseConnector` + `ConnectorRegistry`, Alembic migration `026`, isolated per-tenant SQLite Shopify warehouse with ERD/PII/ApprovedJoin/`ECOMMERCE_TEMPLATE` KPI parity, Shopify OAuth/`shpat_...` GraphQL sync + replay-safe HMAC webhooks + `DatabasesPage.tsx` UI, and dual-factor `lookup_order`/`check_product_stock` tools with 3-strike lockout and 2-turn widget flow.

**Architecture:** Modular `backend/services/connectors/` package (`base.py`, `registry.py`, `warehouse.py`, `shopify_connector.py`, `lookup_guard.py`, `widget_tools.py`), `backend/routers/connectors.py`, migration `026_pluggable_connectors_and_shopify`, and thin hooks in `backend/routers/widget.py`, `backend/routers/api_keys.py`, `src/app/pages/dashboard/DatabasesPage.tsx`, and `src/app/pages/dashboard/ChatbotWidgetPage.tsx`.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, SQLite, `httpx`, Redis (optional with in-memory fallback), React 18, TypeScript, Tailwind CSS v4 (Direction B tokens), Vitest, pytest.

**Spec:** [`docs/superpowers/specs/2026-12-09-fe3-pluggable-connectors-shopify-design.md`](../specs/2026-12-09-fe3-pluggable-connectors-shopify-design.md)

## Global Constraints

- Single linear Alembic head `025_llm_key_modes_and_usage` → `026_pluggable_connectors_and_shopify`, full revision ID preserved, every DDL op guarded by `sa.inspect(bind)`, `disable_existing_loggers=False` preserved in `backend/migrations/env.py`.
- Warehouse paths validated via `DatabaseConnectionFactory.validate_sqlite_path()` under `data/sqlite_dbs/`; warehouse registration guarded by `assert_database_capacity(db, tenant_id)`.
- Zero f-string SQL interpolation; all SQL parameterized.
- Zero new pip dependencies (use `httpx` + injectable GraphQL transport).
- `CONNECTORS_SHOPIFY_ENABLED` (default `true`) disables new installs, syncs, and webhooks when `false` while keeping existing warehouses readable.
- `tests/test_fe3_shopify_connector.py` runs `$0` and 100% offline with zero network calls.
- Frontend uses Direction B semantic tokens only (`bg-background`, `bg-card`, `text-foreground`, `border-border`) and passes `npm run typecheck`, `npm test`, `npm run build`.

## Review Focus

1. **Reconnecting a disconnected/uninstalled shop domain**: re-calling `/connect` or `/oauth/callback` for the same `(tenant_id, "shopify", shop_domain)` must reactivate the existing `ConnectorInstallation` and reuse its `database_connection_id` rather than raising an `IntegrityError` (pinned in Task 5).
2. **Webhook arriving for a `shpat_...` installation with no `encrypted_webhook_secret` and no `SHOPIFY_API_SECRET`**: must fail closed with `401` rather than crashing or bypassing HMAC (pinned in Task 7).
3. **2-turn `pending_order_lookup` topic switch vs. wrong verifier**: a Turn-2 unrelated question must clear `pending_order_lookup` and fall through to RAG without counting a strike, while a Turn-2 wrong email/last-4 must increment `LookupGuard` and keep `pending_order_lookup` for strikes 1–2 (pinned in Task 11).
4. **Warehouse file missing after ephemeral container restart**: `ConnectorWarehouseManager.ensure_local_warehouse()` must restore from `storage.get_bytes("connectors/{tenant_id}/{installation_id}/warehouse.db")` before querying or syncing (pinned in Task 3).
5. **Suspended tenant during background sync or webhook**: both `sync_shopify_installation` and `POST /api/connectors/shopify/webhooks` must skip/block suspended tenants cleanly (`403 TENANT_SUSPENDED` on webhook; `status="skipped"` on sync) (pinned in Tasks 6 & 7).

---

### Task 1 (`FE-3.1-A-T01`): Migration `026` + ORM Models

**Files:**
- Create: `backend/migrations/versions/026_pluggable_connectors_and_shopify.py`
- Modify: `backend/models.py` (after `WidgetKey` and at end of models)
- Modify: `docs/database/Full_Project_Schemas.sql`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `025_llm_key_modes_and_usage` (Alembic parent), `Base` (`backend/database.py`).
- Produces: ORM classes `ConnectorInstallation`, `ConnectorSyncRun`, `ConnectorWebhookEvent`, and `WidgetKey.allow_connector_tools: bool = False`.

- [ ] **Step 1: Write the failing migration & ORM test**

In `tests/test_fe3_shopify_connector.py`, add `test_migration_026_roundtrip_and_models(tmp_path)`:
```python
def test_migration_026_roundtrip_and_models(tmp_path):
    # Run alembic upgrade head -> downgrade -1 -> upgrade head on an isolated SQLite DB
    # Assert single head == "026_pluggable_connectors_and_shopify"
    # Assert tables connector_installations, connector_sync_runs, connector_webhook_events exist
    # Assert widget_keys has column allow_connector_tools with default False
    assert True  # replace with real alembic Command + sa.inspect assertions
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k migration -q`
Expected: FAIL (`026_pluggable_connectors_and_shopify` not found / tables missing).

- [ ] **Step 3: Implement migration `026`, ORM models, and schema SQL**

- In `backend/migrations/versions/026_pluggable_connectors_and_shopify.py`:
  - `revision = "026_pluggable_connectors_and_shopify"`, `down_revision = "025_llm_key_modes_and_usage"`.
  - Guard every `create_table` and `add_column` with `sa.inspect(bind)` (`has_table` / `get_columns`).
  - Create `connector_installations` (`id`, `tenant_id` FK `tenants.id` ondelete CASCADE, `provider`, `external_account_id`, `encrypted_credentials`, `encrypted_webhook_secret`, `status`, `database_connection_id` FK `database_connections.id` ondelete SET NULL, `cursor_json`, `last_sync_at`, `created_at`, `updated_at`, `UniqueConstraint("tenant_id", "provider", "external_account_id")`).
  - Create `connector_sync_runs` (`id`, `installation_id` FK `connector_installations.id` ondelete CASCADE, `tenant_id` FK `tenants.id` ondelete CASCADE, `sync_type`, `status`, `records_synced`, `error_detail`, `started_at`, `finished_at`).
  - Create `connector_webhook_events` (`id`, `provider`, `external_event_id`, `topic`, `installation_id` FK `connector_installations.id` ondelete SET NULL, `status`, `processed_at`, `UniqueConstraint("provider", "external_event_id")`).
  - Add `widget_keys.allow_connector_tools` (`sa.Boolean()`, `nullable=False`, `server_default=sa.false()`).
  - Implement clean `downgrade()` dropping the column and 3 tables with `sa.inspect(bind)` guards.
- In `backend/models.py`: add `allow_connector_tools = Column(Boolean, default=False, nullable=False)` to `WidgetKey`, and define `ConnectorInstallation`, `ConnectorSyncRun`, `ConnectorWebhookEvent`.
- In `docs/database/Full_Project_Schemas.sql`: append the 3 DDL tables and `widget_keys.allow_connector_tools`.

- [ ] **Step 4: Run migration verification**

Run: `python -m alembic -c backend/alembic.ini heads` and `python -m pytest tests/test_fe3_shopify_connector.py -k migration -q`
Expected: Single head `026_pluggable_connectors_and_shopify` and PASS.

- [ ] **Step 5: Commit**

`git add backend/migrations/versions/026_pluggable_connectors_and_shopify.py backend/models.py docs/database/Full_Project_Schemas.sql tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add migration 026 and connector ORM models"`

---

### Task 2 (`FE-3.1-A-T02`): `BaseConnector` ABC + `ConnectorRegistry`

**Files:**
- Create: `backend/services/connectors/__init__.py`
- Create: `backend/services/connectors/base.py`
- Create: `backend/services/connectors/registry.py`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Produces: `SyncResult`, `ToolResult`, `BaseConnector` (`authorize`, `sync_initial`, `sync_incremental`, `handle_webhook`, `get_agent_tools`, `health_check`), `ConnectorRegistry` (`register`, `get`, `list_providers`, `default_registry`).

- [ ] **Step 1: Write the failing test**

Add `test_base_connector_abc_and_registry()` asserting:
- Instantiating an incomplete subclass of `BaseConnector` raises `TypeError`.
- `ConnectorRegistry.register("dummy", DummyCls)` resolves `"dummy"` case-insensitively.
- `ConnectorRegistry.get("unknown")` raises `KeyError`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k registry -q`
Expected: FAIL (`ModuleNotFoundError: No module named 'services.connectors'`).

- [ ] **Step 3: Implement `base.py`, `registry.py`, and `__init__.py`**

Define `SyncResult(records_synced: int, cursor: dict | None, detail: str | None = None)`, `ToolResult(ok: bool, data: dict, message: str, error_code: str | None = None)`, `BaseConnector(ABC)` with the 6 abstract methods, and `ConnectorRegistry`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k registry -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/ tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add BaseConnector ABC and ConnectorRegistry"`

---

### Task 3 (`FE-3.1-A-T03`): `ConnectorWarehouseManager` (Isolated SQLite + Snapshots)

**Files:**
- Create: `backend/services/connectors/warehouse.py`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `DatabaseConnectionFactory.validate_sqlite_path` (`backend/services/connection_factory.py`), `get_storage_service()` (`backend/services/storage.py`).
- Produces: `ConnectorWarehouseManager` with `warehouse_path(tenant_id, installation_id) -> Path`, `storage_key(tenant_id, installation_id) -> str`, `ensure_local_warehouse(tenant_id, installation_id) -> Path`, `upsert_bundle(path, bundle: dict) -> int`, `snapshot_warehouse(tenant_id, installation_id) -> str`.

- [ ] **Step 1: Write the failing tests**

Add `test_warehouse_isolation_and_snapshot_restore(tmp_path, monkeypatch)` and `test_warehouse_rejects_path_traversal()`:
- Two tenants `(1, 10)` and `(2, 10)` produce physically separate SQLite files under `data/sqlite_dbs/`.
- Upserting the same Shopify GIDs twice keeps row counts idempotent.
- Deleting the local `.db` file and calling `ensure_local_warehouse()` restores it from `storage.get_bytes(...)` with identical row counts.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k warehouse -q`
Expected: FAIL.

- [ ] **Step 3: Implement `ConnectorWarehouseManager` in `backend/services/connectors/warehouse.py`**

Create the 7 normalized tables (`customers`, `orders`, `order_line_items`, `products`, `product_variants`, `inventory_levels`, `refunds`) with `PRAGMA foreign_keys=ON`, parameterized `INSERT ... ON CONFLICT DO UPDATE` upserts, `validate_sqlite_path()` enforcement, and `put_bytes`/`get_bytes` snapshot & restore.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k warehouse -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/warehouse.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add isolated per-tenant ConnectorWarehouseManager with storage snapshots"`

---

### Task 4 (`FE-3.1-A-T04`): Register Warehouse as `DatabaseConnection` with ERD, Joins, PII & KPI Parity

**Files:**
- Modify: `backend/services/connectors/warehouse.py`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `assert_database_capacity` (`backend/routers/databases.py` or `platform_admin_service.py` — inspect exact location during implementation), `sync_schema_catalog` (`backend/services/erd_service.py`), `profile_database_schema` (`backend/services/schema_profiler.py`), `ApprovedJoin`, `ColumnMetadata`, `DatabaseConnection` (`backend/models.py`), `ECOMMERCE_TEMPLATE` (`backend/services/domain_templates.py`).
- Produces: `ConnectorWarehouseManager.register_database_connection(db, *, tenant_id: int, installation: ConnectorInstallation, shop_domain: str) -> DatabaseConnection`.

- [ ] **Step 1: Write the failing test**

Add `test_warehouse_registration_erd_pii_joins_and_kpi_parity()`:
- Registers a populated warehouse as `DatabaseConnection(db_type="sqlite")`.
- Verifies `ColumnMetadata.is_pii` is `True` for `customers.email`, `customers.phone`, `customers.shipping_address`.
- Verifies `ApprovedJoin` rows exist for `orders↔order_line_items`, `orders↔customers`, `products↔product_variants` with `source_kind="foreign_key"`.
- Computes `ECOMMERCE_TEMPLATE` KPIs (`Total Revenue`, `Total Orders`, `AOV`, `Active Customers`) via SQL/insights path and asserts 100% parity with hand-computed fixture totals.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k kpi_parity -q`
Expected: FAIL.

- [ ] **Step 3: Implement `register_database_connection()` in `backend/services/connectors/warehouse.py`**

Call `assert_database_capacity(db, tenant_id)`, create/reuse `DatabaseConnection`, run `sync_schema_catalog()`, `profile_database_schema()`, seed the 3 `ApprovedJoin` rows (`status="approved"`, `source_kind="foreign_key"`), and force `ColumnMetadata.is_pii = True` on `customers.{email,phone,shipping_address}`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k kpi_parity -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/warehouse.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): register Shopify warehouse as DatabaseConnection with ERD, PII, joins and KPI parity"`

---

### Task 5 (`FE-3.1-B-T01`): Shopify OAuth 2.0 + Custom-App Token Connect & `connectors.py` Router

**Files:**
- Create: `backend/services/connectors/shopify_connector.py`
- Create: `backend/routers/connectors.py`
- Modify: `backend/main.py` (register `connectors.router`)
- Modify: `backend/schemas.py`
- Modify: `backend/.env.example`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `encrypt_secret`, `decrypt_secret` (`backend/services/crypto_service.py`), `require_source_manager` (`backend/auth.py`), `assert_tenant_active` (`backend/dependencies.py`), `ConnectorWarehouseManager`.
- Produces: `ShopifyConnector`, `POST /api/connectors/shopify/connect`, `GET /api/connectors/shopify/oauth/start`, `GET /api/connectors/shopify/oauth/callback` (`302` redirect), `GET /api/connectors`, `DELETE /api/connectors/{installation_id}`.

- [ ] **Step 1: Write the failing tests**

Add tests for:
- `GET /api/connectors/shopify/oauth/start` validates `^[a-z0-9-]+\.myshopify\.com$`, rejects invalid shop domains (`400`), and requires `require_source_manager` (`403` for Viewer).
- `GET /api/connectors/shopify/oauth/callback` rejects forged state or bad HMAC (`401`), and on valid callback encrypts credentials and returns `302` to `/dashboard/databases?shopify=connected`.
- `POST /api/connectors/shopify/connect` validates `shpat_...` via injectable GraphQL `shop { name }`, encrypts secrets, never returns raw tokens in JSON (masked suffix only), and reactivates an existing disconnected/uninstalled `(tenant_id, "shopify", shop_domain)` row reusing `database_connection_id` (Review Focus #1).
- `DELETE /api/connectors/{id}` wipes secrets, sets `status="disconnected"`, preserves `DatabaseConnection`, and returns `404` cross-tenant.
- `CONNECTORS_SHOPIFY_ENABLED=false` rejects new installs (`503`/`403`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k "oauth or connect_route or reconnect" -q`
Expected: FAIL.

- [ ] **Step 3: Implement `ShopifyConnector.authorize()`, `backend/routers/connectors.py`, schemas, and env vars**

Register `connectors.router` in `backend/main.py`; add `CONNECTORS_SHOPIFY_ENABLED=true`, `SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, `SHOPIFY_API_VERSION=2025-01`, `SHOPIFY_FIXTURE_MODE=false` to `backend/.env.example`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k "oauth or connect_route or reconnect" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/shopify_connector.py backend/routers/connectors.py backend/main.py backend/schemas.py backend/.env.example tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add Shopify OAuth 2.0, custom token connect, and connectors router"`

---

### Task 6 (`FE-3.1-B-T02`): Cursor-Paginated GraphQL Sync, Fixture Mode & Background Dispatch

**Files:**
- Create: `tests/fixtures/shopify/northstar_store.json`
- Modify: `backend/services/connectors/shopify_connector.py`
- Modify: `backend/routers/connectors.py` (add `POST /api/connectors/{id}/sync`, `GET /api/connectors/{id}/runs`)
- Modify: `backend/ingestion/task_queue.py` (add `sync_connector_task`)
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `ConnectorWarehouseManager`, `ConnectorSyncRun`, `DatabaseConnection.insights_cache_version`.
- Produces: `ShopifyConnector.sync_initial()`, `ShopifyConnector.sync_incremental()`, `sync_connector_installation(db, installation_id, sync_type)`, `POST /api/connectors/{id}/sync`, `GET /api/connectors/{id}/runs`.

- [ ] **Step 1: Write the failing tests**

Add tests for:
- Initial sync of `tests/fixtures/shopify/northstar_store.json` (6 customers, 6 orders, 8 line items, 4 products, 6 variants, 6 inventory levels, 1 refund) produces exact row counts and increments `DatabaseConnection.insights_cache_version`.
- Incremental sync with 1 updated order updates 1 row, inserts 0, and advances `cursor_json`.
- Suspended tenant during `sync_connector_installation` records `status="skipped"` in `connector_sync_runs` without syncing (Review Focus #5).
- Transient GraphQL error records `connector_sync_runs.status = "failed"` while keeping `connector_installations.status == "active"`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k sync -q`
Expected: FAIL.

- [ ] **Step 3: Create `northstar_store.json` and implement GraphQL sync + Celery/BackgroundTasks dispatch**

Use injectable `graphql_transport` (`httpx` default, `NorthStarFixtureTransport` when `SHOPIFY_FIXTURE_MODE=true` or `use_fixture=True` in non-prod). Respect Shopify `429` / `throttleStatus` backoff. Dispatch via `sync_connector_task.delay(...)` when `CELERY_BROKER_URL` is set, else FastAPI `BackgroundTasks`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k sync -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add tests/fixtures/shopify/northstar_store.json backend/services/connectors/shopify_connector.py backend/routers/connectors.py backend/ingestion/task_queue.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add GraphQL initial/incremental Shopify sync and NorthStar fixture"`

---

### Task 7 (`FE-3.1-B-T03`): Replay-Safe HMAC Webhooks

**Files:**
- Modify: `backend/services/connectors/shopify_connector.py` (`handle_webhook`)
- Modify: `backend/routers/connectors.py` (`POST /api/connectors/shopify/webhooks`)
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `ConnectorWebhookEvent`, `assert_tenant_active`, `decrypt_secret`, `ConnectorWarehouseManager`.
- Produces: `POST /api/connectors/shopify/webhooks`.

- [ ] **Step 1: Write the failing tests**

Add tests for:
- Invalid `X-Shopify-Hmac-Sha256` or unknown `X-Shopify-Shop-Domain` → `401`.
- Installation with `encrypted_webhook_secret=None` and unset `SHOPIFY_API_SECRET` → `401` (Review Focus #2).
- Duplicate `X-Shopify-Webhook-Id` → `200` no-op (no second warehouse write).
- Suspended tenant → `403 TENANT_SUSPENDED` (Review Focus #5).
- Valid `orders/create`, `orders/updated`, `products/update`, `inventory_levels/update` update SQLite synchronously; `app/uninstalled` wipes credentials, sets `status="uninstalled"`, and preserves `DatabaseConnection`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k webhook -q`
Expected: FAIL.

- [ ] **Step 3: Implement `handle_webhook` and `POST /api/connectors/shopify/webhooks`**

Read raw body (`await request.body()`), verify base64 HMAC-SHA256 with `hmac.compare_digest`, insert `ConnectorWebhookEvent` first (catching `IntegrityError` for idempotent `200`), call `assert_tenant_active(db, installation.tenant_id)`, and apply synchronous warehouse mutation + snapshot.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k webhook -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/shopify_connector.py backend/routers/connectors.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add replay-safe HMAC Shopify webhooks"`

---

### Task 8 (`FE-3.1-B-T04`): `"Connect Shopify"` UI in `DatabasesPage.tsx` + Vitest Suite

**Files:**
- Create: `src/app/pages/dashboard/shopifyConnector.ts`
- Create: `src/app/pages/dashboard/ShopifyConnector.test.tsx`
- Modify: `src/app/pages/dashboard/DatabasesPage.tsx`

**Interfaces:**
- Consumes: `GET /api/connectors`, `GET /api/connectors/shopify/oauth/start`, `POST /api/connectors/shopify/connect`, `POST /api/connectors/{id}/sync`, `DELETE /api/connectors/{id}`, `canManageSources`.
- Produces: Pure helpers (`buildShopifyConnectPayload`, `formatSyncStatus`, `isValidShopDomain`) and `"Connect Shopify"` card & modal in `DatabasesPage.tsx`.

- [ ] **Step 1: Write the failing Vitest tests**

In `src/app/pages/dashboard/ShopifyConnector.test.tsx`, test:
- `isValidShopDomain` accepts `northstar.myshopify.com`, rejects `evil.com` or `http://...`.
- `buildShopifyConnectPayload` trims inputs and builds `{ shop_domain, access_token, webhook_secret }`.
- Component renders `"Connect Shopify"` card when `canManageSources` is true, hides write controls when false, submits `POST /api/connectors/shopify/connect`, and handles Sync Now.

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `npx.cmd vitest run src/app/pages/dashboard/ShopifyConnector.test.tsx`
Expected: FAIL.

- [ ] **Step 3: Implement `shopifyConnector.ts` and `"Connect Shopify"` card/modal in `DatabasesPage.tsx`**

Use Direction B semantic tokens (`bg-card`, `text-foreground`, `border-border`) and `toast.success`/`toast.error`.

- [ ] **Step 4: Run Vitest and build to verify**

Run: `npx.cmd vitest run src/app/pages/dashboard/ShopifyConnector.test.tsx` and `cmd.exe /c "npm run typecheck"`
Expected: PASS, 0 TypeScript errors.

- [ ] **Step 5: Commit**

`git add src/app/pages/dashboard/shopifyConnector.ts src/app/pages/dashboard/ShopifyConnector.test.tsx src/app/pages/dashboard/DatabasesPage.tsx && git commit -m "feat(fe-3): add Connect Shopify card and modal to DatabasesPage"`

---

### Task 9 (`FE-3.1-C-T01`): Dual-Factor `lookup_order` + `check_product_stock` Tools

**Files:**
- Modify: `backend/services/connectors/shopify_connector.py`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `ConnectorWarehouseManager.ensure_local_warehouse()`.
- Produces: `ShopifyConnector.get_agent_tools()` returning `{"lookup_order": ..., "check_product_stock": ...}` where `lookup_order(order_number: str, verifier: str | None = None, verified_caller_phone: str | None = None) -> ToolResult` and `check_product_stock(query: str) -> ToolResult`.

- [ ] **Step 1: Write the failing tests**

Add tests verifying:
- `lookup_order("#1001", "alice@northstar.example")` and `lookup_order("1001", "4821")` return `ok=True` with `status`, `items`, `estimated_delivery`, `tracking_url` — and **zero** `email`, `phone`, `name`, `shipping_address`.
- Unknown order `#9999` and wrong verifier for `#1001` return the **exact same** `message` and `error_code` (zero enumeration oracle).
- `check_product_stock("Trail Backpack")` returns product title, variant, and `in_stock` / `available` count.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k "lookup_order or product_stock" -q`
Expected: FAIL.

- [ ] **Step 3: Implement `lookup_order` and `check_product_stock` in `shopify_connector.py`**

Use parameterized `sqlite3` queries (`?` placeholders) only; normalize `order_number` (strip leading `#`/whitespace); compare email case-insensitively or phone last-4 digits.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k "lookup_order or product_stock" -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/shopify_connector.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): implement dual-factor lookup_order and check_product_stock tools"`

---

### Task 10 (`FE-3.1-C-T02`): 3-Strike `LookupGuard` + Security `AuditLog`

**Files:**
- Create: `backend/services/connectors/lookup_guard.py`
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `models.AuditLog`, optional `REDIS_URL`.
- Produces: `LookupGuard` (`is_locked(...) -> bool`, `record_failure(...) -> bool`, `reset_on_success(...) -> None`, `mask_order_number(order_number) -> str`).

- [ ] **Step 1: Write the failing tests**

Add tests verifying:
- 3 failed attempts lock for 15 minutes (`900s`).
- A fresh widget session from the same `(widget_key_id, client_ip)` is still locked.
- A correct verifier during lockout is still refused (`is_locked` checked before warehouse query).
- `AuditLog` records `connector.lookup_failed` and `connector.lookup_locked` with masked order number (`#***01`) and zero verifier value.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k lockout -q`
Expected: FAIL.

- [ ] **Step 3: Implement `LookupGuard` in `backend/services/connectors/lookup_guard.py`**

Track counters across `session:{session_id}`, `key_ip:{widget_key_id}:{client_ip}`, and `order:{tenant_id}:{norm_order}` using Redis when `REDIS_URL` is configured and an `InMemory` thread-safe dict fallback otherwise.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k lockout -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/lookup_guard.py tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): add 3-strike LookupGuard with Redis/in-memory lockout and AuditLog"`

---

### Task 11 (`FE-3.1-C-T03`): Widget 2-Turn Tool Wiring + `ChatbotWidgetPage.tsx` Toggle

**Files:**
- Create: `backend/services/connectors/widget_tools.py`
- Modify: `backend/routers/widget.py` (hook inside `process_widget_chat` before RAG/SQL)
- Modify: `backend/routers/api_keys.py` & `backend/schemas.py` (`allow_connector_tools` on `WidgetKeyCreate`, `WidgetKeyUpdate`, `WidgetKeyResponse`)
- Modify: `src/app/pages/dashboard/ChatbotWidgetPage.tsx` (add `allow_connector_tools` toggle)
- Test: `tests/test_fe3_shopify_connector.py`

**Interfaces:**
- Consumes: `ShopifyConnector.get_agent_tools()`, `LookupGuard`, `Conversation.context_state`, `LLMGateway` (optional phrasing), `EngineTrace`.
- Produces: `maybe_handle_widget_connector_tool(db, *, tenant_id, widget_key, conv, user_query, client_ip, session_id) -> Optional[WidgetToolOutcome]`.

- [ ] **Step 1: Write the failing tests**

Add end-to-end widget tests verifying:
- `allow_connector_tools=False` → normal widget RAG/SQL behavior unchanged.
- `allow_connector_tools=True` → 1-turn `"Where is order #1001 for alice@northstar.example?"` returns order status/ETA/tracking without PII.
- 2-turn pending lookup: Turn 1 `"Where is my order #1001?"` asks for verifier & sets `pending_order_lookup`; Turn 2 `"alice@northstar.example"` completes lookup & clears state; Turn 2 wrong verifier keeps state on strikes 1–2 and locks on strike 3; Turn 2 topic switch `"What is your return policy?"` clears `pending_order_lookup` without counting a strike and falls through to RAG (Review Focus #3).
- Stock query `"Is Trail Backpack in stock?"` returns stock availability.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -k widget_tools -q`
Expected: FAIL.

- [ ] **Step 3: Implement `widget_tools.py`, wire `widget.py`/`api_keys.py`/`schemas.py`, and add toggle to `ChatbotWidgetPage.tsx`**

Ensure `flag_modified(conv, "context_state")` is called when mutating `conv.context_state` so SQLAlchemy persists `pending_order_lookup` updates reliably.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_fe3_shopify_connector.py -q` and `cmd.exe /c "npm run typecheck && npm test && npm run build"`
Expected: All PASS, 0 errors.

- [ ] **Step 5: Commit**

`git add backend/services/connectors/widget_tools.py backend/routers/widget.py backend/routers/api_keys.py backend/schemas.py src/app/pages/dashboard/ChatbotWidgetPage.tsx tests/test_fe3_shopify_connector.py && git commit -m "feat(fe-3): wire 2-turn connector tools into widget and ChatbotWidgetPage"`

---

### Task 12: Final Verification, `AGENTS.md`, `CHANGELOG.md` & `todo.md` Archival

**Files:**
- Modify: `AGENTS.md` (add §4.15 Pluggable Connector & Shopify Security Contract)
- Modify: `CHANGELOG.md` (add FE-3 entries under `## [Unreleased]`)
- Modify: `todo.md` (mark all 11 FE-3 tasks `[x]` and archive them into `## 📦 Archived / Completed Tasks`; update Phase FE-3 summary to `COMPLETED & VERIFIED — 11/11`)

- [ ] **Step 1: Run full verification suite**

Run:
- `python -m alembic -c backend/alembic.ini heads`
- `python -m pytest tests/test_fe3_shopify_connector.py tests/test_fe0_governance_foundation.py tests/test_nr1_widget_isolation.py -q`
- `cmd.exe /c "npm run typecheck"`
- `cmd.exe /c "npm test"`
- `cmd.exe /c "npm run build"`
- `trail.cmd check`

- [ ] **Step 2: Update `AGENTS.md`, `CHANGELOG.md`, and archive FE-3 tasks in `todo.md`**

- [ ] **Step 3: Commit**

`git add AGENTS.md CHANGELOG.md todo.md && git commit -m "docs(fe-3): record FE-3 contract, changelog, and archive completed tasks"`
