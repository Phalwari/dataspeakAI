# Phase FE-3 Design — Pluggable `BaseConnector` & Shopify Integration (BI Sync + Live Support Tools)

**Date:** 2026-12-09  
**Release:** `FE2` — Pluggable Connector Engine & Shopify BI + Support  
**Phase:** `FE-3` (11 tasks across Sprints `FE-3.1-A`, `FE-3.1-B`, `FE-3.1-C` in `todo.md`)  
**Baseline:** `main` @ `24d0c46` (Alembic head `025_llm_key_modes_and_usage`)  
**Status:** Draft — Pending Builder Check & User Approval

---

## 1. Intent & Why

E-commerce tenants (starting with Shopify and the `NorthStar` showcase) currently have to manually export CSVs or expose live production database credentials to get BI dashboards, and have no safe way for their public support widget to answer real-time order-status or stock-availability questions.

Phase `FE-3` delivers two capabilities in one connected flow:
1. **One-step Shopify BI Warehouse:** Connect a Shopify store (via Partner OAuth 2.0, Custom App Token `shpat_...`, or deterministic offline fixture) and sync orders, customers, products, variants, inventory, and refunds into a **physically isolated per-tenant SQLite warehouse** (`data/sqlite_dbs/`). That warehouse auto-registers as a normal `DatabaseConnection`, unlocking ERD visualization, `ApprovedJoin` governance, PII tagging, NL-to-SQL, and `ECOMMERCE_TEMPLATE` KPIs without touching the shared Neon PostgreSQL application database.
2. **Live Widget Support Tools:** Expose dual-factor `lookup_order` (with 3-strike anti-enumeration lockout) and public `check_product_stock` tools to the embedded text widget (`WidgetKey.allow_connector_tools`), built on a reusable `BaseConnector` contract that Phase `FE-4` Voice will reuse directly.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Define a reusable `BaseConnector` ABC and `ConnectorRegistry` in `backend/services/connectors/`.
- Add Alembic migration `026_pluggable_connectors_and_shopify` (chained linearly onto `025_llm_key_modes_and_usage`, every DDL op guarded with `sa.inspect(bind)`).
- Provision physically isolated per-tenant SQLite warehouses under `data/sqlite_dbs/shopify_t{tenant_id}_{installation_id}.db` with `storage.put_bytes`/`get_bytes` snapshot durability (`connectors/{tenant_id}/{installation_id}/warehouse.db`), auto-registered as `DatabaseConnection(db_type="sqlite")` after `assert_database_capacity()`.
- Run `sync_schema_catalog()`, `profile_database_schema()`, `ApprovedJoin` seeding (`orders↔order_line_items`, `orders↔customers`, `products↔product_variants`), PII tagging (`customers.email`, `customers.phone`, `customers.shipping_address` → `is_pii=True`), and achieve 100% `ECOMMERCE_TEMPLATE` KPI parity (`Total Revenue`, `Total Orders`, `AOV`, `Active Customers`).
- Support Shopify OAuth 2.0 (`GET /api/connectors/shopify/oauth/start`, `GET /api/connectors/shopify/oauth/callback`), Custom App Token (`POST /api/connectors/shopify/connect`), manual sync, run history, and disconnect (`require_source_manager`, gated by `CONNECTORS_SHOPIFY_ENABLED=true`).
- Implement cursor-paginated GraphQL Admin API initial & incremental sync (`httpx` in prod, injectable deterministic fixture transport for `NorthStar` / CI), dispatched via Celery when `CELERY_BROKER_URL` is set or FastAPI `BackgroundTasks` otherwise, skipping suspended tenants.
- Implement replay-safe HMAC-SHA256 webhooks (`POST /api/connectors/shopify/webhooks`) verifying raw request body against the installation's decrypted webhook secret, deduplicating `X-Shopify-Webhook-Id` via `connector_webhook_events`, checking `assert_tenant_active()`, and handling `orders/create`, `orders/updated`, `products/update`, `inventory_levels/update`, and `app/uninstalled`.
- Add `"Connect Shopify"` card & modal in `DatabasesPage.tsx` (OAuth button, `shpat_...` form, sync status, Sync Now, last run summary; hidden when `!canManageSources`; Direction B semantic theme tokens only).
- Implement dual-factor `lookup_order(order_number, verifier, verified_caller_phone=None)` and public `check_product_stock(query)` with 3-strike lockout (15-min TTL) across widget session, `(widget_key_id, client_ip)`, and `order_number`, uniform failure responses, and `AuditLog` security events (`connector.lookup_failed`, `connector.lookup_locked`).
- Wire deterministic intent/regex tool routing + **2-turn pending lookup** (`Conversation.context_state["pending_order_lookup"]`) into `backend/routers/widget.py` gated by `WidgetKey.allow_connector_tools` (default `False`) + toggle in `ChatbotWidgetPage.tsx`, with `LLMGateway` phrasing only masked tool output.

### Non-Goals & Anti-Goals
- **No native LLM tool/function-calling refactor** on `LLMGateway` (stays text-only in `FE-3`).
- **No syncing Shopify rows into Neon PostgreSQL** (all synced data lives in per-tenant SQLite warehouses).
- **No open-ended NL-to-SQL** for unauthenticated public widget visitors performing order lookups.
- **No customer PII disclosure** (`name`, `email`, `phone`, `shipping_address`) in public tool outputs or connector API responses (masked token suffixes only).
- **No external `ShopifyAPI` Python SDK** dependency (use `httpx` + injectable GraphQL transport).

---

## 3. Constraints

- **Alembic:** Maintain a single linear head (`025_llm_key_modes_and_usage` → `026_pluggable_connectors_and_shopify`), preserve the full revision ID, guard all DDL operations with `sa.inspect(bind)`, and keep `disable_existing_loggers=False` in `backend/migrations/env.py`.
- **SQLite Sandbox & Capacity:** Warehouse paths must pass `DatabaseConnectionFactory.validate_sqlite_path()` under `data/sqlite_dbs/`. Warehouse registration must call `assert_database_capacity(db, tenant_id)`.
- **SQL Safety:** All warehouse and application queries must be parameterized — zero f-string SQL interpolation.
- **Feature Flag:** `CONNECTORS_SHOPIFY_ENABLED` (default `true`) disables new installs, syncs, and webhook processing when `false` while keeping existing SQLite warehouses readable.
- **Offline CI:** `tests/test_fe3_shopify_connector.py` must run `$0` and 100% offline with zero network calls.
- **Frontend:** Direction B semantic tokens (`bg-background`, `bg-card`, `text-foreground`, `border-border`) only; must pass `npm run typecheck`, `npm test`, and `npm run build`.

---

## 4. Approaches Considered & Selected

| Approach | Summary | Decision |
|---|---|---|
| **1. Modular `backend/services/connectors/` package + thin router/widget hooks** | Separate `base.py`, `registry.py`, `warehouse.py`, `shopify_connector.py`, `lookup_guard.py`, `widget_tools.py`; one `routers/connectors.py`; small hooks in `widget.py`, `api_keys.py`, `DatabasesPage.tsx`, `ChatbotWidgetPage.tsx`. | **Selected** — zero new pip dependencies, clean `FE-4` Voice reuse, keeps `widget.py` maintainable, 100% offline testable. |
| **2. Consolidated `shopify_service.py` + inline `widget.py` tool branch** | Fold sync, warehouse, lockout, and intent routing into fewer files. | **Rejected** — bloats 1,300-line `widget.py` and couples text-widget routing to `FE-4` Voice tools. |
| **3. Official `ShopifyAPI` SDK + Celery-only syncs** | Add `ShopifyAPI` package and require Celery for all syncs. | **Rejected** — unnecessary dependency churn and breaks local/CI setups without a live Celery worker. |

---

## 5. Architecture & Concrete Contracts

### 5.1 Migration `026_pluggable_connectors_and_shopify` & ORM Models
- **`connector_installations`**:
  - `id` (PK), `tenant_id` (FK `tenants.id` ondelete CASCADE, indexed), `provider` (`String(50)`), `external_account_id` (`String(255)` — normalized `<shop>.myshopify.com`), `encrypted_credentials` (`Text`), `encrypted_webhook_secret` (`Text`, nullable), `status` (`String(32)`, default `"active"` — `active`|`disconnected`|`uninstalled`|`error`), `database_connection_id` (FK `database_connections.id` ondelete SET NULL, nullable), `cursor_json` (`JSON`, nullable), `last_sync_at` (`DateTime(timezone=True)`, nullable), `created_at`, `updated_at`.
  - `UniqueConstraint("tenant_id", "provider", "external_account_id")`.
- **`connector_sync_runs`**:
  - `id` (PK), `installation_id` (FK `connector_installations.id` ondelete CASCADE), `tenant_id` (FK `tenants.id` ondelete CASCADE), `sync_type` (`String(32)` — `initial`|`incremental`|`webhook`), `status` (`String(32)` — `running`|`succeeded`|`failed`|`skipped`), `records_synced` (`Integer`, default `0`), `error_detail` (`Text`, nullable), `started_at`, `finished_at`.
- **`connector_webhook_events`**:
  - `id` (PK), `provider` (`String(50)`), `external_event_id` (`String(255)`), `topic` (`String(128)`), `installation_id` (FK `connector_installations.id` ondelete SET NULL, nullable), `status` (`String(32)`), `processed_at`.
  - `UniqueConstraint("provider", "external_event_id")`.
- **`widget_keys`**:
  - Add `allow_connector_tools` (`Boolean`, `nullable=False`, `server_default=sa.false()`).

### 5.2 `BaseConnector` & `ConnectorRegistry` (`backend/services/connectors/`)
- `base.py`: `SyncResult` & `ToolResult` dataclasses + `BaseConnector` ABC with `authorize()`, `sync_initial()`, `sync_incremental()`, `handle_webhook(topic, payload)`, `get_agent_tools()`, `health_check()`.
- `registry.py`: `ConnectorRegistry` mapping provider names (e.g. `"shopify"`) to connector classes/factories; raises explicit `KeyError`/`ValueError` for unknown providers.

### 5.3 Isolated SQLite Warehouse (`warehouse.py`)
- Path: `data/sqlite_dbs/shopify_t{tenant_id}_{installation_id}.db` validated via `DatabaseConnectionFactory.validate_sqlite_path()`.
- Snapshot durability: upload to storage via `put_bytes("connectors/{tenant_id}/{installation_id}/warehouse.db", ...)` after sync; restore via `get_bytes` if local file is missing.
- Normalized tables aligned to `ECOMMERCE_TEMPLATE` aliases:
  - `customers(id TEXT PK, email TEXT, phone TEXT, shipping_address TEXT, first_name TEXT, last_name TEXT, created_at TEXT, updated_at TEXT)`
  - `orders(id TEXT PK, order_number TEXT UNIQUE, customer_id TEXT FK→customers.id, total_amount REAL, currency TEXT, order_status TEXT, fulfillment_status TEXT, tracking_url TEXT, estimated_delivery TEXT, order_date TEXT, updated_at TEXT)`
  - `order_line_items(id TEXT PK, order_id TEXT FK→orders.id, product_id TEXT FK→products.id, variant_id TEXT FK→product_variants.id, title TEXT, category TEXT, quantity INTEGER, unit_price REAL, line_total REAL)`
  - `products(id TEXT PK, title TEXT, category TEXT, status TEXT, updated_at TEXT)`
  - `product_variants(id TEXT PK, product_id TEXT FK→products.id, sku TEXT, title TEXT, price REAL, inventory_item_id TEXT)`
  - `inventory_levels(id TEXT PK, variant_id TEXT FK→product_variants.id, location_name TEXT, available INTEGER, updated_at TEXT)`
  - `refunds(id TEXT PK, order_id TEXT FK→orders.id, amount REAL, reason TEXT, created_at TEXT)`
- Registration: check `assert_database_capacity(db, tenant_id)`, create `DatabaseConnection(db_type="sqlite")`, run `sync_schema_catalog()` and `profile_database_schema()`, seed `ApprovedJoin` rows (`orders↔order_line_items`, `orders↔customers`, `products↔product_variants`, `source_kind="foreign_key"`), and force `ColumnMetadata.is_pii=True` on `customers.email`, `customers.phone`, and `customers.shipping_address`.

### 5.4 Shopify Connector, API Surface & Webhooks
- **Router (`backend/routers/connectors.py`)**:
  - `GET /api/connectors`: list tenant installations (masked token suffix, status, last sync, latest run, `database_connection_id`).
  - `GET /api/connectors/shopify/oauth/start?shop=<domain>`: validates `^[a-z0-9-]+\.myshopify\.com$`, returns Shopify authorize URL with scopes `read_orders,read_customers,read_products,read_inventory` `[Builder-Review Call]` and HMAC-signed state nonce bound to `tenant_id` + `user_id` + short TTL (`require_source_manager`).
  - `GET /api/connectors/shopify/oauth/callback`: verifies Shopify query HMAC (`hmac.compare_digest`) + signed state nonce, exchanges code for token, encrypts token + webhook secret via `encrypt_secret()`, provisions/reuses warehouse, triggers initial sync, and returns an HTTP `302` redirect to `{FRONTEND_URL}/dashboard/databases?shopify=connected` (or `?shopify=error`) `[Builder-Review Call]`. Webhooks are assumed configured in the Shopify Partner App (no extra `webhookSubscriptionCreate` mutations on install) `[Builder-Review Call]`.
  - `POST /api/connectors/shopify/connect`: connects via `shop_domain`, `access_token` (`shpat_...`), optional `webhook_secret`, optional `use_fixture: bool` (only honored when `SHOPIFY_FIXTURE_MODE=true` or non-production), validates via `shop { name }` GraphQL call, encrypts secrets, provisions/reuses warehouse, triggers initial sync (`require_source_manager`).
  - **Reconnect / Uninstall / Failed-Sync Lifecycle `[Builder-Review Call]`:** Reconnecting an existing `(tenant_id, "shopify", shop_domain)` upserts/reactivates the existing `ConnectorInstallation` row and reuses its `database_connection_id` and SQLite file. `DELETE /api/connectors/{installation_id}` and `app/uninstalled` wipe `encrypted_credentials` and `encrypted_webhook_secret` and set `status` to `"disconnected"`/`"uninstalled"`, while **preserving** the `DatabaseConnection` and SQLite warehouse so historical BI dashboards remain readable. Transient sync failures record `connector_sync_runs.status = "failed"` without flipping `connector_installations.status` away from `"active"`.
  - `POST /api/connectors/{installation_id}/sync`: triggers incremental (or initial) sync (`require_source_manager`, tenant-scoped `404`).
  - `GET /api/connectors/{installation_id}/runs`: returns recent `connector_sync_runs` (`require_source_manager`).
  - `DELETE /api/connectors/{installation_id}`: disconnects installation and wipes encrypted credentials (`require_source_manager`).
  - `POST /api/connectors/shopify/webhooks`: public endpoint reading raw request body, resolving installation by `X-Shopify-Shop-Domain`, verifying `X-Shopify-Hmac-Sha256` (`hmac.compare_digest`) against the installation's decrypted `encrypted_webhook_secret` (falling back to `SHOPIFY_API_SECRET` if unset; `401` if neither is configured) `[Builder-Review Call]`, deduplicating `X-Shopify-Webhook-Id` via `connector_webhook_events` insert-first (`IntegrityError` → `200` no-op), calling `assert_tenant_active()`, and applying `orders/create`, `orders/updated`, `products/update`, `inventory_levels/update`, `app/uninstalled` **synchronously** `[Builder-Review Call]` (single-row SQLite upsert is fast and keeps tests deterministic).

### 5.5 Dual-Factor Tools, Lockout & 2-Turn Widget Flow
- **`lookup_order(order_number, verifier, verified_caller_phone=None)`**: parameterized read-only query on the tenant's SQLite warehouse; succeeds only when `verifier` matches `customers.email` (case-insensitive) or last 4 digits of `customers.phone` (or `verified_caller_phone` in `FE-4`). Output includes only order status, line items, fulfillment ETA, and tracking URL — never customer name, email, phone, or shipping address. Unknown order and wrong verifier return the identical uniform failure message.
- **`check_product_stock(query)`**: parameterized read-only query returning public product title, variant title, and in-stock/available status.
- **`LookupGuard` (`lookup_guard.py`)**: tracks failed verifications across 3 keys (`session:{session_id}`, `key_ip:{widget_key_id}:{client_ip}`, `order:{tenant_id}:{normalized_order_number}`) in Redis (`REDIS_URL`) with in-memory fallback. 3 failures on any key locks for 15 minutes (`900s`). Lockout is checked *before* querying the warehouse so even a valid verifier is refused while locked. Writes `AuditLog` (`connector.lookup_failed`, `connector.lookup_locked`) with masked order number and zero verifier value.
- **Widget 2-Turn Pending Lookup (`widget_tools.py` + `widget.py`)**:
  - Active only when `widget_key.allow_connector_tools` is `True`, `CONNECTORS_SHOPIFY_ENABLED` is `True`, and the tenant has at least one active Shopify installation. If a tenant has multiple active Shopify installations, `widget_tools.py` queries across all active Shopify warehouses for that tenant (returning the first matching order for `lookup_order`, and aggregated matches for `check_product_stock`) `[Builder-Review Call]`.
  - Turn 1: If order-status intent has `order_number` without a verifier, save `pending_order_lookup` (`{"order_number": ..., "created_at": ...}`) in `Conversation.context_state` and ask for email or phone last-4.
  - Turn 2: If `pending_order_lookup` is present (within 15 min) and message supplies an email or 4-digit phone suffix, run `lookup_order` via `LookupGuard`: clear `pending_order_lookup` on success or 3-strike lockout, and **keep** it on strike 1 or 2 so the visitor can retry. If the Turn 2 message does **not** supply an email or 4-digit phone suffix (topic switch), clear `pending_order_lookup` without counting a strike and fall through to normal routing `[Builder-Review Call]`.
  - `LLMGateway` only phrases the masked `ToolResult` summary (falling back to the deterministic formatted string if offline/unavailable). Tool turns are recorded in `EngineTrace`.

### 5.6 Frontend UI
- **`DatabasesPage.tsx` + `shopifyConnector.ts` + `ShopifyConnector.test.tsx`**: `"Connect Shopify"` card & modal (OAuth button, `shpat_...` form, sync status, Sync Now, last run summary), hidden when `!canManageSources`, using Direction B semantic tokens.
- **`ChatbotWidgetPage.tsx`**: toggle for `WidgetKey.allow_connector_tools` (default `False`) with brief security explanation.

---

## 6. Left to the Builder
- Exact regex patterns for deterministic order-status and product-stock intent detection and parameter extraction.
- Exact NorthStar fixture JSON records (`tests/fixtures/shopify/northstar_*.json`, >= 5 customers, 6 orders, 8 line items, 4 products, 6 variants, 6 inventory levels, 1 refund).
- Exact Tailwind/shadcn modal layout inside `DatabasesPage.tsx` and helper decomposition in `shopifyConnector.ts`.
