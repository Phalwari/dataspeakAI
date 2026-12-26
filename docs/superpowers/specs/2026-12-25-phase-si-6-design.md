# Phase SI-6 Design Spec — Embeddable BI SDK (`§3.3`), VPC / Helm + Open Semantic Standards (`§3.5`), Dashboard UI Controls & Final Sign-Off

**Date:** 2026-12-25  
**Release / Phase:** `SI-R4` / Phase `SI-6` (`SI-6.1-A`, `SI-6.2-A`, `SI-6.3-A`) + Operate-Mode Dashboard UI Controls (`/impeccable`)  
**Source Pathway:** [docs/strategic_integrations_expansion_pathway.md](../../strategic_integrations_expansion_pathway.md#phase-si-6) (§11, §12, §13, §14)  
**Baseline:** `f4d96ec` (`origin/main`, PR #137; Alembic head `037_live_knowledge_sync_and_chunk_acls`; next migration `038_embedded_bi_sdk_and_semantic_packages`)  
**Issues Addressed:** `SI-I12`, `SI-I13`, `SI-I14`, and final sign-off across `SI-I01`–`SI-I19`  
**Status:** Approved (2026-12-25) — Ready for Implementation

---

## 1. Intent & Why

Phase `SI-6` completes Release `SI-R4` and closes the Strategic Integrations expansion pathway (`SI-0`–`SI-6`). It delivers four capabilities:

1. **White-label B2B2C Embeddable BI SDK (`SI-I12`, `§3.3`):** B2B SaaS customers embed Shadow-DOM `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` Web Components (plus thin typed React wrappers) inside their own products, bound to short-lived HMAC embed sessions minted server-to-server from an `EmbedAnalyticsKey` (`ek_live_...`) with mandatory, fail-closed `rls_context` claims.
2. **Sovereign VPC / Helm Portability, Zero-Retention LLM Routing & Open Semantic YAML (`SI-I13`, `SI-I14`, `§3.5`):** Regulated enterprises deploy DataSpeakAI inside their own Kubernetes VPC via an additive Helm chart + Terraform VPC reference (leaving the `4 GB` Lightsail `docker-compose.prod.yml` untouched), route `strict_privacy_mode` traffic to AWS Bedrock (Converse API / SigV4) or self-hosted authenticated vLLM with zero consumer API calls, and export/import `GlossaryTerm` + `ApprovedJoin` definitions losslessly via Open Semantic YAML (`dbt MetricFlow` / `OSI` v1 subset).
3. **Operate-Mode Dashboard UI Controls (`/impeccable`):** Admins manage `ek_live_...` keys inside `ChatbotWidgetPage.tsx`, import/export Open Semantic YAML inside `GlossaryPage.tsx`, and configure `aws_bedrock` / `vllm` zero-retention BYOK keys inside `AICredentialsPage.tsx`—all adhering to `DESIGN.md` Precision Data Instrument tokens with zero new top-level sidebar items.
4. **Blocking `$0` CI Expansion Gate & 3-Vertical Sign-Off (`SI-6.3-A`):** `backend/scripts/run_si_evals.py` scores all 110 cases of `tests/fixtures/si_expansion_benchmark_v1.json` in `.github/workflows/ci-cd.yml`, paired with a concurrent 3-vertical (`CloudPulse`, `NorthStar`, `MedVista`) isolation stress test and formal `docs/reports/si_expansion_signoff.md`.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- Complete all 11 mapped `SI-6` tasks in `todo.md` (`SI-6.1-A-T01`..`T04`, `SI-6.2-A-T01`..`T04`, `SI-6.3-A-T01`..`T03`) plus the 3 Operate-mode UI hubs.
- Single linear Alembic migration `038_embedded_bi_sdk_and_semantic_packages` passing upgrade, idempotent re-upgrade, and downgrade roundtrip on SQLite.
- Standalone Shadow-DOM embed bundle (`dist/embed.js` + `public/embed.js`) built via `npm run build:embed` strictly `< 95 KB` gzipped.
- `0%` cross-customer `rls_context` bleed; missing, empty, or tampered required RLS claims and disallowed origins fail closed with `403`.
- `strict_privacy_mode=True` routes cleanly to `aws_bedrock` / `vllm` with zero external consumer API calls.
- `100%` lossless Open Semantic YAML export → import round-trip for a tenant's glossary terms and governed joins, audited in `semantic_package_exports`.
- Helm chart (`deploy/helm/dataspeak/`) passes `helm lint` (when `helm` is installed) and deterministic YAML/template assertions in `$0` CI without modifying `docker-compose.prod.yml`.
- `python backend/scripts/run_si_evals.py --tier ci-offline` exits `0` scoring all 110 cases of `tests/fixtures/si_expansion_benchmark_v1.json` and is wired as a blocking step in `.github/workflows/ci-cd.yml`.
- Concurrent 3-vertical isolation stress test (`tests/test_si6_multitenant_signoff.py`) passes and `docs/reports/si_expansion_signoff.md` compares `v1.10.3` baseline against Section 12 gates.

### Non-Goals
- Altering `docker-compose.prod.yml` `4 GB` Lightsail memory limits (`api` 1536m, `worker` 1100m, `postgres` 512m, `redis` 300m `volatile-lru`).
- Adding `boto3` / `botocore` to `backend/requirements.txt` (pure-Python stdlib SigV4 over `httpx` keeps containers lean).
- Adding new top-level sidebar items or routes (preserve `HP2-4.1-B` `Focused (Core 8)` / `All (22)` toggle).
- Making live AWS Bedrock, vLLM, or Kubernetes cluster network calls inside `$0` CI.

### Anti-Goals
- **Fail-open `rls_context`:** Never mint an embed session or execute `/api/embed/*` queries when a key's `required_rls_claims_json` claim is missing, null, or empty, and never trust `rls_context`, `tenant_id`, or `database_id` from client query bodies.
- **Cross-replaying widget & embed tokens:** Widget session tokens (`pk_live_...`) must never be accepted by `/api/embed/*`, and embed session tokens (`typ: "embed_bi"`) must never be accepted by `/api/widget/*`.
- **Parallel BYOK credentials table:** Never create a second credentials table; `aws_bedrock` and `vllm` must extend `tenant_llm_providers` (per `l-9672e62a`).
- **Write SQL through embed endpoints:** Embed SDK endpoints remain strictly read-only (`validate_read_only_sql` + `apply_rls_and_cls_ast`).
- **Hardcoded UI styling:** Never use hardcoded `bg-white`, `text-gray-*`, purple gradients, or neon glow in dashboard UI controls; follow `DESIGN.md` semantic tokens.

---

## 3. Constraints & Preserved Trail Learnings

- **Linear Alembic head:** `037_live_knowledge_sync_and_chunk_acls` → `038_embedded_bi_sdk_and_semantic_packages`. Guard every table/column/index addition with `sa.inspect(bind)` `has_table`/`has_column`/`has_index`, use `sa.true()`/`sa.false()` server defaults, and use direct `op.drop_table` in `downgrade()`.
- **Single BYOK table & request scope (`l-9672e62a`):** Extend `tenant_llm_providers`, `backend/services/byok_service.py` (`SUPPORTED_PROVIDERS`), and `backend/services/llm_generation_service.py`. Keep `services/llm_scope.py` propagation intact.
- **Widget appearance & token parity:** Reuse `src/widget/appearance.ts` tokens for Shadow-DOM embed theming and `backend/services/widget_session_service.py` (`get_widget_hmac_secret()`, origin normalization helpers) for HMAC signing.
- **CTE hoisting ordering:** `apply_rls_and_cls_ast()` executes **before** `wrap_sql_with_limit()` hoists top-level CTEs.
- **Feature flag:** `EMBED_ANALYTICS_SDK_ENABLED` (default `true`; setting `false` returns `503` on `POST /api/embed/sessions` and runtime `/api/embed/kpis` / `/api/embed/ask`).
- **Operate-mode UI standards (`DESIGN.md`):** Semantic tokens from `src/styles/theme.css`, `.tabular-nums` on counts/rates/latencies, `1px` hairline borders, `ConfirmActionDialog` for key revocation/deletion, `focus-visible` rings, `Esc` modal dismissal.
- **Windows PowerShell host commands:** Invoke `trail.cmd` and `npm.cmd` in PowerShell scripts and verification.

---

## 4. Approaches Considered

| Approach | Summary | Tradeoffs | Decision |
|---|---|---|---|
| **Approach A — Lean Co-Located Build** | `preact/compat` IIFE `vite.embed.config.ts` (`dist/embed.js` + `public/embed.js`) registering Shadow-DOM `<dataspeak-kpi-dashboard>` & `<dataspeak-ask-bar>` plus thin typed React wrapper (`src/embed/react.tsx`); pure-Python stdlib AWS SigV4 over `httpx` for Bedrock Converse API + authenticated `httpx` for vLLM; modular Operate-mode UI panels inside existing hubs; deterministic Helm YAML/template validation + `helm lint` when installed. | Zero new heavy dependencies, tiny bundle (~30–45 KB gzip), zero `4 GB` Lightsail RAM impact, reuses proven `vite.widget.config.ts` & `run_expansion_evals.py` patterns. React wrapper delegates rendering to the custom elements rather than a separate React DOM tree. | **Selected** |
| **Approach B — Dual-Format SDK Library + `boto3` Bedrock Adapter** | Dual-output Vite build (`embed.js` IIFE + `embed.es.js` ESM with externalized React peer deps) and `boto3`/`botocore` in `backend/requirements.txt`. | Native ESM React tree and standard AWS SDK, but adds build complexity and `boto3`/`botocore` image/RAM overhead on `4 GB` Lightsail. | Rejected |

---

## 5. Component Design

### 5.1 Migration `038_embedded_bi_sdk_and_semantic_packages`, Models & Schemas (`SI-6.1-A-T01`)

**New table: `embed_analytics_keys`** (`models.EmbedAnalyticsKey`):
- `id`: Integer PK autoincrement
- `tenant_id`: Integer FK `tenants.id` (`ON DELETE CASCADE`), not null, indexed
- `name`: String(128), not null
- `key_prefix`: String(24), not null (e.g. `ek_live_abcd1234`)
- `key_hash`: String(128), not null, unique, indexed (SHA-256 hex digest of full `ek_live_...` key)
- `allowed_origins_json`: JSON, not null (list of normalized origin strings)
- `database_id`: Integer FK `database_connections.id` (`ON DELETE SET NULL`), nullable
- `allowed_dashboard_ids_json`: JSON, nullable (optional allowlist of saved dashboard/analysis IDs)
- `required_rls_claims_json`: JSON, not null (list of required `rls_context` claim names, e.g. `["customer_org_id"]`)
- `appearance_json`: JSON, nullable (reuses `WidgetAppearance` subset / theme overrides)
- `enabled`: Boolean, not null, `server_default=sa.true()`
- `rate_limit_per_min`: Integer, not null, `server_default="60"`
- `created_by_user_id`: Integer FK `users.id` (`ON DELETE SET NULL`), nullable
- `last_used_at`: DateTime, nullable
- `created_at`: DateTime, not null
- `updated_at`: DateTime, not null

**New table: `semantic_package_exports`** (`models.SemanticPackageExport`):
- `id`: Integer PK autoincrement
- `tenant_id`: Integer FK `tenants.id` (`ON DELETE CASCADE`), not null, indexed
- `direction`: String(16), not null (`"export"` | `"import"`)
- `format`: String(32), not null, `server_default="osi_v1"`
- `connection_id`: Integer FK `database_connections.id` (`ON DELETE SET NULL`), nullable
- `term_count`: Integer, not null, `server_default="0"`
- `join_count`: Integer, not null, `server_default="0"`
- `sha256_digest`: String(64), not null
- `actor_user_id`: Integer FK `users.id` (`ON DELETE SET NULL`), nullable
- `metadata_json`: JSON, nullable
- `created_at`: DateTime, not null

**Pydantic schemas (`backend/schemas.py`):**
- `EmbedKeyCreate`, `EmbedKeyUpdate`, `EmbedKeyResponse` (plaintext `embed_key` returned **only once** at creation)
- `EmbedSessionCreateRequest`, `EmbedSessionResponse`
- `EmbedKpiQueryRequest`, `EmbedAskRequest`
- `SemanticYamlImportRequest`, `SemanticYamlImportResponse`

---

### 5.2 Embed Analytics Router, HMAC Sessions, Origin & Rate Limits (`SI-6.1-A-T02`, `SI-6.1-A-T04`)

**File:** `backend/routers/embed_analytics.py` (mounted in `backend/main.py`)

**Admin Key CRUD (gated by `require_key_manager` / tenant admin, audited via `audit_service`):**
- `GET /api/embed/keys` — lists tenant keys (never returns hashes or secrets)
- `POST /api/embed/keys` — creates `ek_live_<32 hex>` key, stores SHA-256 hash, returns plaintext once
- `PATCH /api/embed/keys/{key_id}` — updates `name`, `allowed_origins`, `database_id`, `allowed_dashboard_ids`, `required_rls_claims`, `appearance`, `enabled`, `rate_limit_per_min`
- `DELETE /api/embed/keys/{key_id}` — revokes/deletes key (tenant-scoped)

**Server-to-Server Session Exchange:**
- `POST /api/embed/sessions`
  - Checks `EMBED_ANALYTICS_SDK_ENABLED` (if `false`, returns `503`).
  - Authenticates via `X-Embed-Key: ek_live_...` header (fallback: body `embed_key`). Computes SHA-256 hash and looks up `EmbedAnalyticsKey` with `enabled=True`. Unknown/disabled key → `403`.
  - Calls `assert_tenant_active(db, key.tenant_id)`.
  - Origin check: requires non-empty `allowed_origins_json` (validated at key creation too, matching `widget_session_service.is_origin_allowed()`). Server-to-server callers pass `origin` in the request body (or `Origin` header), validated against `key.allowed_origins_json`. Empty allowlist, missing origin, or disallowed origin → `403`.
  - Rate limit: bounded in-memory sliding window per `key.id` using `key.rate_limit_per_min` (`429` + `Retry-After`).
  - **Fail-closed RLS claim check:** For every claim name in `key.required_rls_claims_json`, verifies `claim in rls_context` and `rls_context[claim]` is non-null and non-empty string/int/list (rejects blank strings and empty lists). Missing/empty → `403` (`RLS_CONTEXT_REQUIRED`).
  - Mints short-lived HMAC-SHA256 embed session token (TTL: 30 min, signed with `get_widget_hmac_secret()`) with payload `{ "typ": "embed_bi", "key_id": ..., "tenant_id": ..., "database_id": ..., "allowed_dashboard_ids": ..., "origin": ..., "rls_context": ..., "exp": ... }`. Updates `last_used_at`.

**Runtime Endpoints (`Authorization: Bearer <embed_session_token>`):**
- `POST /api/embed/kpis` — returns KPI card values (`id`, `label`, `value`, `unit`, `sql_preview`) derived from `SavedAnalysis` rows (`sql_text` / `parameters_json.sql`) on `database_id` (falling back to approved `GlossaryTerm` entries with `sql_expression` when no `SavedAnalysis` matches). When `allowed_dashboard_ids_json` is non-empty, restricts strictly to those `SavedAnalysis.id` values (rejecting any other `dashboard_id` with `403`); when `null`/empty, allows all approved KPI definitions on `database_id`.
- `POST /api/embed/ask` — answers natural-language BI question scoped strictly to verified token claims; enforces `validate_read_only_sql()` + `apply_rls_and_cls_ast()` + `pii_service.mask_for_llm_egress()`.
- **Least-privilege & fail-closed RLS/CLS contract:** Both runtime endpoints pass `subject_role="Viewer"` to `apply_rls_and_cls_ast()`. If the key's `required_rls_claims_json` is non-empty and `database_id` has zero enabled `RowAccessPolicy` rows matching those claims, both endpoints **fail closed (`403` `RLS_POLICY_REQUIRED`)** rather than executing unfiltered SQL.
- Both endpoints verify HMAC signature (constant-time `hmac.compare_digest`), expiry, `typ == "embed_bi"`, key still `enabled` in DB, `Origin` against `allowed_origins_json`, and per-key rate limit. Any body attempt to pass `tenant_id`, `database_id`, or `rls_context` is ignored/rejected.

---

### 5.3 Shadow-DOM Web Components & React Wrapper (`SI-6.1-A-T03`)

- **Build config:** `vite.embed.config.ts` mirroring `vite.widget.config.ts` (`preact/compat` alias, IIFE format, `inlineDynamicImports: true`, `cssCodeSplit: false`, `minify: true`, outputs `dist/embed.js`).
- **npm script (`package.json`):** `"build:embed"` builds `dist/embed.js` and copies it to `public/embed.js`.
- **Source modules (`src/embed/`):**
  - `client.ts` — typed API client calling `POST /api/embed/kpis` and `POST /api/embed/ask` with `Authorization: Bearer <sessionToken>`.
  - `styles.ts` — Shadow-DOM stylesheet mapped to `src/widget/appearance.ts` CSS custom properties (light/dark tokens, `.tabular-nums`, crisp 1px borders).
  - `KpiDashboard.tsx` — Preact KPI grid component displaying loading, error, empty, and KPI card states.
  - `AskBar.tsx` — Preact natural-language question input + concise cited answer / table preview panel.
  - `index.ts` — registers `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` Custom Elements (`shadowRoot` encapsulated, reactive attribute/property updates).
  - `react.tsx` — thin typed React wrappers (`DataSpeakKpiDashboard`, `DataSpeakAskBar`) mounting the custom elements and syncing `apiBase`, `sessionToken`, `dashboardId`, and `theme` props.
- **Bundle budget:** Strictly `< 95 KB` gzipped.

---

### 5.4 VPC / Helm Chart & Terraform Reference (`SI-6.2-A-T01`)

- **`deploy/helm/dataspeak/`:**
  - `Chart.yaml` (`apiVersion: v2`, `name: dataspeak`, `version: 0.1.0`, `appVersion: "1.10.4"`)
  - `values.yaml` (resource limits aligned with `4 GB` baseline, `postgresql.enabled: true`, `redis.maxmemoryPolicy: volatile-lru`, `existingSecret`, `hpa`, `ingress`, `env` flags including `EMBED_ANALYTICS_SDK_ENABLED`)
  - `templates/_helpers.tpl`, `api-deployment.yaml`, `api-service.yaml`, `worker-deployment.yaml`, `beat-deployment.yaml`, `redis-statefulset.yaml`, `postgres-statefulset.yaml`, `secrets.yaml`, `hpa.yaml`, `ingress.yaml`, `NOTES.txt`
  - `README.md` (install, upgrade, rollback, secret rotation runbook)
- **`deploy/terraform/vpc-reference/`:**
  - `main.tf`, `variables.tf`, `outputs.tf`, `README.md` (private/public subnets, NAT gateway, security groups for EKS + RDS Postgres + ElastiCache Redis)
- **Constraint:** `docker-compose.prod.yml` is **not** modified.

---

### 5.5 AWS Bedrock (Converse/SigV4) & Self-Hosted vLLM Adapters (`SI-6.2-A-T02`)

- **Single BYOK table (`tenant_llm_providers`):** Extend `SUPPORTED_PROVIDERS` in `backend/services/byok_service.py` and `backend/schemas.py` with `"aws_bedrock"` and `"vllm"`.
- **Credential mapping (reusing existing columns):**
  - `aws_bedrock`: `api_key_encrypted` holds `<access_key_id>:<secret_access_key>` (or JSON `{"access_key_id": "...", "secret_access_key": "...", "session_token": "..."}`); `base_url` holds AWS region (e.g. `us-east-1`) or custom VPC endpoint URL (`https://bedrock-runtime.us-east-1.amazonaws.com`); `model` holds Bedrock model ID (e.g. `anthropic.claude-3-5-sonnet-20241022-v2:0`).
  - `vllm`: `api_key_encrypted` holds bearer token; `base_url` holds OpenAI-compatible endpoint URL (e.g. `https://vllm.internal/v1`); `model` holds served model name.
- **Pure-Python stdlib SigV4 (`backend/services/llm_generation_service.py`):**
  - `build_sigv4_headers(...)` signs `POST /model/{model_id}/converse` for service `bedrock` using stdlib `hmac` + `hashlib` + `datetime`.
  - `_call_aws_bedrock(...)` and `_call_vllm(...)` call via existing `httpx` with explicit timeouts (non-streaming JSON; `generate_stream()` yields the full response as a single SSE chunk rather than implementing AWS binary `eventstream` decoding in `SI-6`; vision routing stays out of scope for `SI-6`).
  - Both `"aws_bedrock"` and `"vllm"` are **excluded** from `TRAINING_FREE_TIER_PROVIDERS`, so `strict_privacy_mode=True` routes cleanly to them with zero external consumer API calls.
  - **SSRF & validation policy:** `aws_bedrock` accepts either a bare AWS region matching `^[a-z]{2}(-[a-z]+)+-\d$` (expands to `https://bedrock-runtime.{region}.amazonaws.com`) or an `https://` VPC endpoint validated by `validate_byok_base_url()`. `vllm` validates `base_url` via existing `validate_byok_base_url()` (honoring `allow_private_networks()` for VPC/internal hosts). `byok_service.validate_provider_key()` checks credential shape and endpoint URL offline for `aws_bedrock` and probes `/models` via `httpx` for `vllm`.

---

### 5.6 Open Semantic YAML Interchange (`SI-6.2-A-T03`)

- **Service (`backend/services/semantic_interchange.py`):**
  - Uses `yaml.safe_load` / `yaml.safe_dump` (`PyYAML`, no unsafe constructors).
  - Canonical `osi_v1` / `dbt MetricFlow` compatible YAML structure:
    ```yaml
    version: "osi_v1"
    semantic_models:
      - name: "<table_or_connection_label>"
        connection_id: 1
        entities: []
    approved_joins:
      - source_table: "orders"
        target_table: "customers"
        source_columns: ["customer_id"]
        target_columns: ["id"]
        cardinality: "many_to_one"
        direction: "inner"
        status: "approved"
        source_kind: "manual"
        constraint_name: null
        version: 1
        schema_id: null
    metrics:
      - term: "Monthly Recurring Revenue"
        definition: "..."
        synonyms: ["MRR"]
        sql_expression: "SUM(amount)"
        status: "approved"
        connection_id: 1
    ```
  - `export_semantic_yaml(db, tenant_id, connection_id=None)` returns `(yaml_text, sha256_digest, term_count, join_count)` and writes a `SemanticPackageExport(direction="export")` row.
  - `import_semantic_yaml(db, tenant_id, yaml_text, connection_id=None, actor_user_id=None)` validates schema cleanly (raises `ValueError` on malformed YAML or missing required fields), idempotently upserts `GlossaryTerm` (matched on `(tenant_id, term, connection_id)`) and `ApprovedJoin` (matched on `(tenant_id, connection_id, source_table, target_table, source_columns, target_columns)`), writes a `SemanticPackageExport(direction="import")` row, and returns `{ term_count, join_count, created_terms, updated_terms, created_joins, updated_joins, sha256_digest }`.
- **Router (`backend/routers/glossary.py`):**
  - `GET /api/glossary/semantic-yaml` (authenticated tenant user, optional `connection_id` query param) returns `text/yaml` with `X-Semantic-SHA256` header.
  - `POST /api/glossary/semantic-yaml` (`require_tenant_admin`) accepts `SemanticYamlImportRequest` (`yaml_content`, optional `connection_id`) and returns `SemanticYamlImportResponse`.

---

### 5.7 Operate-Mode Dashboard UI Controls (`/impeccable`)

All UI additions follow `DESIGN.md` (semantic CSS variables from `src/styles/theme.css`, `.tabular-nums`, `1px` borders, `focus-visible` rings, `ConfirmActionDialog` for destructive actions) and add **zero** top-level sidebar items:

1. **`src/app/pages/dashboard/embed-sdk/EmbedAnalyticsPanel.tsx`** — mounted as an **"Embed BI SDK"** tab inside `ChatbotWidgetPage.tsx`:
   - Key roster table (`name`, `key_prefix`, `allowed_origins`, `required_rls_claims`, `rate_limit_per_min`, `enabled` badge, `last_used_at`, Copy Snippet, Enable/Disable, Revoke via `ConfirmActionDialog`).
   - Create Key modal: name, database selector, origin chips (`https://app.customer.com`), required RLS claim chips (e.g. `customer_org_id`), rate limit; displays plaintext `ek_live_...` secret **once** with copy button and warning banner.
   - Snippet drawer: server-to-server `POST /api/embed/sessions` `cURL`, `<dataspeak-kpi-dashboard>` / `<dataspeak-ask-bar>` HTML snippet, and React wrapper snippet.
2. **`src/app/pages/dashboard/glossary/SemanticYamlBar.tsx`** — mounted in `GlossaryPage.tsx` toolbar:
   - **Export YAML** button (fetches `GET /api/glossary/semantic-yaml`, triggers file download or copy).
   - **Import YAML** modal (paste YAML or upload `.yml`/`.yaml` file, submits to `POST /api/glossary/semantic-yaml`, shows created/updated term & join counts with `.tabular-nums`).
3. **`src/app/pages/dashboard/AICredentialsPage.tsx`** — extend provider options:
   - Add `AWS Bedrock (Converse / SigV4)` (`aws_bedrock`) and `Self-Hosted vLLM` (`vllm`) options with region/VPC endpoint helper copy and a `Zero-Retention / Strict Privacy` pill badge.
- **Vitest coverage:** Add `src/app/pages/dashboard/__tests__/EmbedAnalyticsAndSemanticYaml.test.tsx`.

---

### 5.8 Blocking `$0` CI Expansion Gate & 3-Vertical Sign-Off (`SI-6.3-A-T01`..`T03`)

- **`backend/scripts/run_si_evals.py`:** Modeled on `backend/scripts/run_expansion_evals.py`. Accepts `--tier ci-offline | live-e2e`, `--benchmark` (default `tests/fixtures/si_expansion_benchmark_v1.json`), and `--json-out`. Scores all **110 cases** across all 8 categories:
  1. `mcp_oauth_rbac` (15)
  2. `warehouse_cost_guard` (15)
  3. `rls_cls_ast_bypass` (20)
  4. `governed_action_hitl` (15)
  5. `channel_hmac_replay` (10)
  6. `source_acl_rag` (15)
  7. `long_table_parent_child_rag` (10)
  8. `abbreviated_warehouse_schema_linker` (10)
  Evaluates Section 12 thresholds; exits `0` when all gates pass, `1` otherwise.
- **`.github/workflows/ci-cd.yml`:** Add blocking `python backend/scripts/run_si_evals.py --tier ci-offline` step alongside `run_core_evals.py` and `run_expansion_evals.py`, plus `npm run build:embed` verification.
- **`tests/test_si6_multitenant_signoff.py`:** Concurrent 3-vertical (`CloudPulse`, `NorthStar`, `MedVista`) isolation stress test verifying Embed SDK `rls_context` isolation, RLS/CLS enforcement, ACL RAG separation, and Bedrock/vLLM `strict_privacy_mode` routing under parallel requests.
- **`docs/reports/si_expansion_signoff.md`:** Final `SI-R1`–`SI-R4` sign-off report comparing the `v1.10.3` baseline against measured Section 12 scorecard values.

---

## 6. Verification Plan & Definition of Done

```powershell
# 1. Single linear Alembic head + migration 038 roundtrip
Push-Location backend; python -m alembic heads; Pop-Location
python -m pytest tests/test_si6_embed_sdk.py tests/test_si6_semantic_and_helm.py tests/test_si6_multitenant_signoff.py -q

# 2. Blocking $0 CI expansion gate (all 110 cases)
python backend/scripts/run_si_evals.py --tier ci-offline

# 3. Existing config & regression checks
python -m pytest tests/test_cloud_deployment_configs.py tests/test_si0_baseline_probes.py -q

# 4. Frontend typecheck, Embed SDK bundle (< 95 KB gzip), Vitest, and production build
npm.cmd run typecheck
npm.cmd run build:embed
npx.cmd vitest run src/app/pages/dashboard/__tests__/EmbedAnalyticsAndSemanticYaml.test.tsx
npm.cmd run build

# 5. Helm lint (when helm CLI available) & Trail compliance check
helm lint deploy/helm/dataspeak
trail.cmd check --base origin/main
```

### Calls Made (Design Defaults for Builder Review)
- **Embed token secret:** Reuses `get_widget_hmac_secret()` with a distinct `"typ": "embed_bi"` claim so widget and embed tokens cannot cross-authenticate.
- **Embed key format & prefix:** `ek_live_` prefix followed by 32 random hex chars; SHA-256 hash stored in `embed_analytics_keys.key_hash`.
- **Rate limiter:** Bounded in-memory per-key sliding window matching `public_tools.py` (no Redis hard dependency in `$0` offline tests).
- **Bedrock credential packing:** Reuses `tenant_llm_providers.api_key_encrypted` (`access_key:secret_key` or JSON payload with optional `session_token`) and `base_url` (AWS region or custom VPC endpoint URL) to keep the single-table rule intact.
- **Semantic YAML format:** `osi_v1` / `dbt MetricFlow` subset using `PyYAML` `safe_load`/`safe_dump` mapped 1:1 to existing `GlossaryTerm` and `ApprovedJoin` columns (no new columns added to `approved_joins`; `direction` stores `"inner"`/`"left"`), with idempotent upsert keyed by `(tenant_id, term, connection_id)` and `(tenant_id, connection_id, source_table, target_table, source_columns, target_columns)`.
- **Embed KPI source & RLS policy safety (builder check calls):** `POST /api/embed/kpis` reads `SavedAnalysis` (`sql_text` / `parameters_json.sql`) filtered by `allowed_dashboard_ids_json` (falling back to approved `GlossaryTerm` `sql_expression` entries), runs with fixed `subject_role="Viewer"`, and fails closed (`403` `RLS_POLICY_REQUIRED`) if `required_rls_claims_json` is non-empty and `database_id` has no enabled `RowAccessPolicy` matching those claims.
- **Embed origin allowlist fail-closed (builder check call):** `allowed_origins_json` must be non-empty; empty allowlists or missing origins return `403`, matching `widget_session_service.is_origin_allowed()`.
- **Bedrock / vLLM SSRF & streaming scope (builder check calls):** `aws_bedrock` accepts bare AWS regions (`https://bedrock-runtime.{region}.amazonaws.com`) or `https://` VPC URLs checked by `validate_byok_base_url()`; `vllm` reuses `validate_byok_base_url()` and `allow_private_networks()`. Both ship non-streaming JSON calls (wrapped as a single SSE chunk in `generate_stream()`); vision routing is out of scope for `SI-6`.
