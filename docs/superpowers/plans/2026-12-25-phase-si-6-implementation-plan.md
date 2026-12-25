# Phase SI-6 Implementation Plan — Embeddable BI SDK, VPC/Helm, Open Semantics, UI Controls & Final Sign-Off

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Phase `SI-6` (`SI-R4`): guarded migration `038`, fail-closed B2B2C Embeddable BI SDK (`POST /api/embed/sessions`, `/api/embed/keys/*`, `/api/embed/kpis`, `/api/embed/ask`, Shadow-DOM `<dataspeak-kpi-dashboard>` & `<dataspeak-ask-bar>` `< 95 KB` gzip), additive Helm chart + Terraform VPC reference, pure-Python SigV4 `aws_bedrock` & `vllm` adapters in `tenant_llm_providers`, lossless Open Semantic YAML (`osi_v1`) import/export, Operate-mode dashboard UI controls (`/impeccable`), and the blocking `$0` CI gate (`run_si_evals.py`, 110 cases) + 3-vertical sign-off report.

**Architecture:** Lean co-located build (Approach A). Reuses `preact/compat` IIFE bundling from `vite.widget.config.ts`, `widget_session_service.get_widget_hmac_secret()` + `is_origin_allowed()`, `rls_cls_service.apply_rls_and_cls_ast()`, single-table `tenant_llm_providers` (`byok_service.py` + `llm_generation_service.py`), `PyYAML` `safe_load`/`safe_dump`, and `run_expansion_evals.py` CLI gate patterns.

**Tech Stack:** Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, `httpx`, `PyYAML`, `sqlglot`, Preact 11 (`preact/compat`), React 19, TypeScript, Vite, Vitest, Kubernetes Helm v3, Terraform.

**Spec:** [docs/superpowers/specs/2026-12-25-phase-si-6-design.md](../specs/2026-12-25-phase-si-6-design.md)

## Global Constraints

- Single linear Alembic head: `037_live_knowledge_sync_and_chunk_acls` → `038_embedded_bi_sdk_and_semantic_packages` (guarded with `sa.inspect(bind)` `has_table`/`has_column`/`has_index`, `sa.true()`/`sa.false()` defaults, direct `op.drop_table` in `downgrade()`).
- Single BYOK table: extend `tenant_llm_providers` only (`l-9672e62a`); never create a parallel credentials table.
- Preserve `docker-compose.prod.yml` `4 GB` Lightsail memory limits untouched; do **not** add `boto3` or `botocore` to `backend/requirements.txt`.
- Standalone embed bundle (`dist/embed.js` + `public/embed.js`) built via `npm run build:embed` must stay strictly `< 95 KB` gzipped.
- Fail-closed `rls_context` & `allowed_origins_json`: empty allowlist, missing/disallowed origin, missing/empty required RLS claims (`RLS_CONTEXT_REQUIRED`), or zero enabled `RowAccessPolicy` rows matching required claims (`RLS_POLICY_REQUIRED`) must all return `403`.
- Feature flag `EMBED_ANALYTICS_SDK_ENABLED` defaults to `true`; `false` returns `503` on `/api/embed/sessions`, `/api/embed/kpis`, and `/api/embed/ask`.
- Zero new top-level sidebar items (`HP2-4.1-B` `Focused (Core 8)` / `All (22)` toggle preserved). All UI uses `DESIGN.md` semantic tokens from `src/styles/theme.css`, `.tabular-nums`, `1px` borders, `focus-visible` rings, and `ConfirmActionDialog` for destructive actions.
- On Windows PowerShell, invoke `trail.cmd` and `npm.cmd`.

## Review Focus

1. Missing/empty/tampered `rls_context` OR zero enabled `RowAccessPolicy` rows on `database_id` must fail closed with `403` (`RLS_CONTEXT_REQUIRED` / `RLS_POLICY_REQUIRED`) on `/api/embed/sessions`, `/api/embed/kpis`, and `/api/embed/ask` — pinned in Task 2 (`tests/test_si6_embed_sdk.py`).
2. Cross-replaying a widget token (`pk_live_...`) on `/api/embed/*` or an embed token (`typ: "embed_bi"`) on `/api/widget/*` must be rejected (`401`/`403`) — pinned in Task 2 (`tests/test_si6_embed_sdk.py`).
3. Empty `allowed_origins_json` or disallowed/missing `Origin` must fail closed (`403`), and exceeding `rate_limit_per_min` must return `429` with `Retry-After` — pinned in Task 2 (`tests/test_si6_embed_sdk.py`).
4. `aws_bedrock` / `vllm` under `strict_privacy_mode=True` must route with zero external consumer API calls, reject SSRF private URLs unless `allow_private_networks()` is enabled, and accept bare AWS regions (`us-east-1`) — pinned in Task 6 (`tests/test_si6_semantic_and_helm.py`).
5. Malformed or unsafe-tag YAML submitted to `POST /api/glossary/semantic-yaml` must fail safely (`422`) without partial writes, while valid export → import round-trips are 100% lossless across `GlossaryTerm` and `ApprovedJoin` — pinned in Task 6 (`tests/test_si6_semantic_and_helm.py`).

---

### Task 1 (`SI-6.1-A-T01`): Guarded Migration `038`, ORM Models & Pydantic Schemas

**Files:**
- Create: `backend/migrations/versions/038_embedded_bi_sdk_and_semantic_packages.py`
- Modify: `backend/models.py`
- Modify: `backend/schemas.py`
- Test: `tests/test_si6_migration_038.py`

**Interfaces:**
- Consumes: Alembic head `037_live_knowledge_sync_and_chunk_acls`; `models.Tenant`, `models.User`, `models.DatabaseConnection`.
- Produces: `models.EmbedAnalyticsKey` (`embed_analytics_keys`), `models.SemanticPackageExport` (`semantic_package_exports`); schemas `EmbedKeyCreate`, `EmbedKeyUpdate`, `EmbedKeyResponse`, `EmbedSessionCreateRequest`, `EmbedSessionResponse`, `EmbedKpiQueryRequest`, `EmbedAskRequest`, `SemanticYamlImportRequest`, `SemanticYamlImportResponse`.

- [ ] **Step 1: Write the failing migration test**

In `tests/test_si6_migration_038.py`, test `upgrade` to `038_embedded_bi_sdk_and_semantic_packages`, idempotent re-upgrade, table/column presence (`embed_analytics_keys`, `semantic_package_exports`), `downgrade` to `037_live_knowledge_sync_and_chunk_acls`, and re-upgrade to `038`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_si6_migration_038.py -q`
Expected: FAIL (revision `038_embedded_bi_sdk_and_semantic_packages` not found).

- [ ] **Step 3: Implement migration `038`, ORM models, and Pydantic schemas**

Author `038_embedded_bi_sdk_and_semantic_packages.py` mirroring `037_live_knowledge_sync_and_chunk_acls.py` (`_has_table`/`_has_column`/`_has_index`, `sa.true()` default on `enabled`, direct `op.drop_table` in `downgrade()`). Add `EmbedAnalyticsKey` and `SemanticPackageExport` to `backend/models.py`, and the `SI-6` schemas to `backend/schemas.py`.

- [ ] **Step 4: Verify migration head and roundtrip**

Run: `Push-Location backend; python -m alembic heads; Pop-Location; python -m pytest tests/test_si6_migration_038.py -q`
Expected: single head `038_embedded_bi_sdk_and_semantic_packages (head)` and all tests PASS.

- [ ] **Step 5: Commit**

`git add backend/migrations/versions/038_embedded_bi_sdk_and_semantic_packages.py backend/models.py backend/schemas.py tests/test_si6_migration_038.py`

---

### Task 2 (`SI-6.1-A-T02`, `SI-6.1-A-T04`): Embed Analytics Router, Fail-Closed RLS/CLS & Security Tests

**Files:**
- Create: `backend/routers/embed_analytics.py`
- Modify: `backend/main.py` (mount `embed_analytics.router`)
- Test: `tests/test_si6_embed_sdk.py`

**Interfaces:**
- Consumes: `models.EmbedAnalyticsKey`, `models.SavedAnalysis`, `models.GlossaryTerm`, `models.RowAccessPolicy`, `widget_session_service.get_widget_hmac_secret`, `widget_session_service.is_origin_allowed`, `rls_cls_service.apply_rls_and_cls_ast`, `rls_cls_service.load_policies_for_database`, `sql_engine.validate_read_only_sql`, `pii_service.mask_for_llm_egress`.
- Produces: `/api/embed/keys` (`GET`, `POST`), `/api/embed/keys/{key_id}` (`PATCH`, `DELETE`), `POST /api/embed/sessions`, `POST /api/embed/kpis`, `POST /api/embed/ask`.

- [ ] **Step 1: Write the failing tests in `tests/test_si6_embed_sdk.py`**

Cover:
- Admin key CRUD returns plaintext `ek_live_...` once, never leaks `key_hash`.
- Empty `allowed_origins_json` rejected at creation (`422`) and at session minting (`403`).
- Disallowed/missing `Origin` returns `403`.
- Missing/empty required `rls_context` claim returns `403` (`RLS_CONTEXT_REQUIRED`).
- `database_id` with zero enabled `RowAccessPolicy` matching required claims returns `403` (`RLS_POLICY_REQUIRED`) on `/api/embed/kpis` and `/api/embed/ask`.
- Cross-replay: widget token rejected on `/api/embed/kpis`; embed token (`typ: "embed_bi"`) rejected on `/api/widget/chat`.
- Exceeding `rate_limit_per_min` returns `429` with `Retry-After`.
- `EMBED_ANALYTICS_SDK_ENABLED=false` returns `503`.
- Two customers (`acme_corp` vs `globex`) see strictly isolated rows (`0%` bleed), passing fixed `subject_role="Viewer"`.
- Body attempts to override `tenant_id`, `database_id`, or `rls_context` on runtime endpoints are ignored.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_si6_embed_sdk.py -q`
Expected: FAIL (router not mounted).

- [ ] **Step 3: Implement `backend/routers/embed_analytics.py` and mount in `backend/main.py`**

Include SHA-256 key hashing (`ek_live_<32 hex>`), constant-time HMAC session signing (`typ: "embed_bi"`, 30 min TTL), bounded in-memory sliding-window rate limiter, `SavedAnalysis` KPI extraction (falling back to approved `GlossaryTerm.sql_expression`), `allowed_dashboard_ids_json` enforcement, `subject_role="Viewer"` `apply_rls_and_cls_ast()` before `wrap_sql_with_limit()`, and `audit_service` logging on key mutations.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_si6_embed_sdk.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/routers/embed_analytics.py backend/main.py tests/test_si6_embed_sdk.py`

---

### Task 3 (`SI-6.1-A-T03`): Shadow-DOM Embeddable BI SDK Bundle & React Wrapper

**Files:**
- Create: `vite.embed.config.ts`
- Create: `src/embed/client.ts`
- Create: `src/embed/styles.ts`
- Create: `src/embed/KpiDashboard.tsx`
- Create: `src/embed/AskBar.tsx`
- Create: `src/embed/index.ts`
- Create: `src/embed/react.tsx`
- Modify: `package.json` (add `"build:embed"` script)

**Interfaces:**
- Consumes: `src/widget/appearance.ts` CSS token helpers; `POST /api/embed/kpis`, `POST /api/embed/ask`.
- Produces: `dist/embed.js` and `public/embed.js` (`< 95 KB` gzipped), Custom Elements `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>`, React wrappers `DataSpeakKpiDashboard` and `DataSpeakAskBar`.

- [ ] **Step 1: Create `vite.embed.config.ts` and add `"build:embed"` to `package.json`**

Mirror `vite.widget.config.ts` (`preact/compat`, IIFE `DataSpeakEmbedSDK`, `inlineDynamicImports: true`, `cssCodeSplit: false`, `minify: true`, copies `dist/embed.js` to `public/embed.js`).

- [ ] **Step 2: Implement `src/embed/` modules**

- `client.ts`: typed `fetchEmbedKpis` / `askEmbedQuestion` helpers using `Authorization: Bearer <sessionToken>`.
- `styles.ts`: Shadow-DOM CSS mapped to `appearance.ts` theme tokens (`.tabular-nums`, crisp 1px borders, light/dark tokens).
- `KpiDashboard.tsx` & `AskBar.tsx`: loading, error, empty, KPI grid, and concise cited answer/table views.
- `index.ts`: registers `<dataspeak-kpi-dashboard>` and `<dataspeak-ask-bar>` Custom Elements with reactive attribute/property updates.
- `react.tsx`: thin typed React wrappers syncing `apiBase`, `sessionToken`, `dashboardId`, and `theme`.

- [ ] **Step 3: Build and verify bundle size (`< 95 KB` gzip) & typecheck**

Run: `npm.cmd run typecheck; npm.cmd run build:embed`
Expected: `0` TypeScript errors and `dist/embed.js` gzip size `< 95 KB`.

- [ ] **Step 4: Commit**

`git add vite.embed.config.ts package.json src/embed/ public/embed.js`

---

### Task 4 (`SI-6.2-A-T01`): Additive Kubernetes Helm Chart & Terraform VPC Reference

**Files:**
- Create: `deploy/helm/dataspeak/Chart.yaml`
- Create: `deploy/helm/dataspeak/values.yaml`
- Create: `deploy/helm/dataspeak/templates/_helpers.tpl`
- Create: `deploy/helm/dataspeak/templates/api-deployment.yaml`
- Create: `deploy/helm/dataspeak/templates/api-service.yaml`
- Create: `deploy/helm/dataspeak/templates/worker-deployment.yaml`
- Create: `deploy/helm/dataspeak/templates/beat-deployment.yaml`
- Create: `deploy/helm/dataspeak/templates/redis-statefulset.yaml`
- Create: `deploy/helm/dataspeak/templates/postgres-statefulset.yaml`
- Create: `deploy/helm/dataspeak/templates/secrets.yaml`
- Create: `deploy/helm/dataspeak/templates/hpa.yaml`
- Create: `deploy/helm/dataspeak/templates/ingress.yaml`
- Create: `deploy/helm/dataspeak/templates/NOTES.txt`
- Create: `deploy/helm/dataspeak/README.md`
- Create: `deploy/terraform/vpc-reference/main.tf`
- Create: `deploy/terraform/vpc-reference/variables.tf`
- Create: `deploy/terraform/vpc-reference/outputs.tf`
- Create: `deploy/terraform/vpc-reference/README.md`

**Interfaces:**
- Produces: production-ready Helm v2 chart (`redis.maxmemoryPolicy: volatile-lru`, optional `postgresql.enabled`, `existingSecret`, HPA, readiness probes) and VPC Terraform module. Does **not** touch `docker-compose.prod.yml`.

- [ ] **Step 1: Author Helm chart manifests & runbook under `deploy/helm/dataspeak/`**
- [ ] **Step 2: Author Terraform VPC reference under `deploy/terraform/vpc-reference/`**
- [ ] **Step 3: Validate `docker-compose.prod.yml` is untouched and check Helm chart**

Run: `git diff --stat docker-compose.prod.yml; if (Get-Command helm -ErrorAction SilentlyContinue) { helm lint deploy/helm/dataspeak } else { Write-Output "helm CLI not installed; YAML checked in Task 6" }`
Expected: empty diff on `docker-compose.prod.yml`.

- [ ] **Step 4: Commit**

`git add deploy/helm/dataspeak/ deploy/terraform/vpc-reference/`

---

### Task 5 (`SI-6.2-A-T02`): Pure-Python SigV4 `aws_bedrock` & `vllm` BYOK Adapters

**Files:**
- Modify: `backend/services/byok_service.py` (`SUPPORTED_PROVIDERS`, `validate_provider_inputs`, `validate_provider_key`)
- Modify: `backend/schemas.py` (allow `"aws_bedrock"` and `"vllm"` in provider validation if constrained)
- Modify: `backend/services/llm_generation_service.py` (`build_sigv4_headers`, `_call_aws_bedrock`, `_call_vllm`, BYOK dispatch)

**Interfaces:**
- Consumes: `models.TenantLLMProvider`, `tenant_llm_config_service.validate_byok_base_url`, `TRAINING_FREE_TIER_PROVIDERS`.
- Produces: `build_sigv4_headers(...) -> dict[str, str]`, `_call_aws_bedrock(...) -> str`, `_call_vllm(...) -> str`; both providers excluded from `TRAINING_FREE_TIER_PROVIDERS` and eligible for `strict_privacy_mode=True`.

- [ ] **Step 1: Add `"aws_bedrock"` and `"vllm"` to `SUPPORTED_PROVIDERS` and URL/key validation in `backend/services/byok_service.py`**

`aws_bedrock` accepts bare AWS region (`^[a-z]{2}(-[a-z]+)+-\d$` → `https://bedrock-runtime.{region}.amazonaws.com`) or `https://` VPC URL validated by `validate_byok_base_url()`, with offline credential shape check (`access_key:secret_key` or JSON with `access_key_id`/`secret_access_key`). `vllm` validates `base_url` via `validate_byok_base_url()` (honoring `allow_private_networks()`) and probes `/models`.

- [ ] **Step 2: Implement stdlib SigV4 signer + `_call_aws_bedrock` + `_call_vllm` in `backend/services/llm_generation_service.py`**

Wire into `LLMGateway` BYOK dispatch (non-streaming JSON; `generate_stream()` yields the complete response as a single SSE chunk). Confirm neither provider is in `TRAINING_FREE_TIER_PROVIDERS`.

- [ ] **Step 3: Quick import sanity check**

Run: `Push-Location backend; python -c "from services.byok_service import SUPPORTED_PROVIDERS; from services.llm_generation_service import build_sigv4_headers; print('aws_bedrock' in SUPPORTED_PROVIDERS, 'vllm' in SUPPORTED_PROVIDERS)"; Pop-Location`
Expected: `True True`.

- [ ] **Step 4: Commit**

`git add backend/services/byok_service.py backend/schemas.py backend/services/llm_generation_service.py`

---

### Task 6 (`SI-6.2-A-T03`, `SI-6.2-A-T04`): Open Semantic YAML Interchange & `test_si6_semantic_and_helm.py`

**Files:**
- Create: `backend/services/semantic_interchange.py`
- Modify: `backend/routers/glossary.py` (`GET/POST /api/glossary/semantic-yaml`)
- Test: `tests/test_si6_semantic_and_helm.py`

**Interfaces:**
- Consumes: `models.GlossaryTerm`, `models.ApprovedJoin`, `models.SemanticPackageExport`, `build_sigv4_headers`, `_call_aws_bedrock`, `_call_vllm`, `deploy/helm/dataspeak/`.
- Produces: `export_semantic_yaml(db, tenant_id, connection_id=None)`, `import_semantic_yaml(db, tenant_id, yaml_content, connection_id=None, actor_user_id=None)`.

- [ ] **Step 1: Write the failing tests in `tests/test_si6_semantic_and_helm.py`**

Cover:
- Helm chart files exist, `Chart.yaml` / `values.yaml` parse cleanly, `volatile-lru` & `existingSecret` present, `docker-compose.prod.yml` untouched.
- `build_sigv4_headers` produces valid `AWS4-HMAC-SHA256` Authorization + `X-Amz-Date` headers; `_call_aws_bedrock` and `_call_vllm` succeed with mocked `httpx`.
- `strict_privacy_mode=True` keeps `aws_bedrock` and `vllm` eligible with zero calls to `TRAINING_FREE_TIER_PROVIDERS`.
- `aws_bedrock` accepts bare region `us-east-1`; `vllm` rejects SSRF private URLs when `allow_private_networks()` is disabled.
- `GET/POST /api/glossary/semantic-yaml`: malformed YAML or unsafe `!!python/object` tag returns `422` with zero DB writes; full `GlossaryTerm` + `ApprovedJoin` export → import round-trip is 100% lossless (including `cardinality`, `direction`, `source_kind`, `constraint_name`, `version`, `schema_id`) and writes `SemanticPackageExport` audit rows.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_si6_semantic_and_helm.py -q`
Expected: FAIL (`semantic_interchange` not found).

- [ ] **Step 3: Implement `backend/services/semantic_interchange.py` and routes in `backend/routers/glossary.py`**

Use `yaml.safe_load` / `yaml.safe_dump` exclusively; idempotent upsert keyed by `(tenant_id, term, connection_id)` and `(tenant_id, connection_id, source_table, target_table, source_columns, target_columns)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_si6_semantic_and_helm.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

`git add backend/services/semantic_interchange.py backend/routers/glossary.py tests/test_si6_semantic_and_helm.py`

---

### Task 7 (Operate-Mode Dashboard UI Controls `/impeccable`)

**Files:**
- Create: `src/app/pages/dashboard/embed-sdk/EmbedAnalyticsPanel.tsx`
- Modify: `src/app/pages/dashboard/ChatbotWidgetPage.tsx` (add `"Embed BI SDK"` tab mounting `EmbedAnalyticsPanel`)
- Create: `src/app/pages/dashboard/glossary/SemanticYamlBar.tsx`
- Modify: `src/app/pages/dashboard/GlossaryPage.tsx` (mount `SemanticYamlBar` in toolbar)
- Modify: `src/app/pages/dashboard/AICredentialsPage.tsx` (add `aws_bedrock` & `vllm` provider options with `Zero-Retention / Strict Privacy` pill)
- Test: `src/app/pages/dashboard/__tests__/EmbedAnalyticsAndSemanticYaml.test.tsx`

**Interfaces:**
- Consumes: `/api/embed/keys/*`, `GET/POST /api/glossary/semantic-yaml`, `/api/ai-credentials/*`, `ConfirmActionDialog`, `DESIGN.md` tokens (`src/styles/theme.css`).

- [ ] **Step 1: Read `C:\Users\Umer\.gemini\config\skills\impeccable\reference\craft-floor.md` immediately before editing UI.**
- [ ] **Step 2: Build `EmbedAnalyticsPanel.tsx` and mount in `ChatbotWidgetPage.tsx`**.
- [ ] **Step 3: Build `SemanticYamlBar.tsx` and mount in `GlossaryPage.tsx`**.
- [ ] **Step 4: Add `aws_bedrock` & `vllm` options and zero-retention badges to `AICredentialsPage.tsx`**.
- [ ] **Step 5: Write and run Vitest suite + typecheck + production build**

Run: `npm.cmd run typecheck; npx.cmd vitest run src/app/pages/dashboard/__tests__/EmbedAnalyticsAndSemanticYaml.test.tsx; npm.cmd run build`
Expected: `0` errors, all Vitest assertions PASS.

- [ ] **Step 6: Commit**

`git add src/app/pages/dashboard/embed-sdk/EmbedAnalyticsPanel.tsx src/app/pages/dashboard/ChatbotWidgetPage.tsx src/app/pages/dashboard/glossary/SemanticYamlBar.tsx src/app/pages/dashboard/GlossaryPage.tsx src/app/pages/dashboard/AICredentialsPage.tsx src/app/pages/dashboard/__tests__/EmbedAnalyticsAndSemanticYaml.test.tsx`

---

### Task 8 (`SI-6.3-A-T01`..`T03`): Blocking `$0` CI Expansion Gate, 3-Vertical Sign-Off & Docs Closure

**Files:**
- Create: `backend/scripts/run_si_evals.py`
- Modify: `.github/workflows/ci-cd.yml` (add blocking `run_si_evals.py --tier ci-offline` step + `npm run build:embed`)
- Create: `tests/test_si6_multitenant_signoff.py`
- Create: `docs/reports/si_expansion_signoff.md`
- Modify: `todo.md` (archive all 11 `SI-6` tasks & mark `SI-6` completed)
- Modify: `CHANGELOG.md` (add `## [Unreleased]` entries)

**Interfaces:**
- Consumes: `tests/fixtures/si_expansion_benchmark_v1.json` (110 cases), all `SI-1`–`SI-6` modules.
- Produces: blocking `$0` CI exit code (`0` = all gates pass) and formal `docs/reports/si_expansion_signoff.md`.

- [ ] **Step 1: Implement `backend/scripts/run_si_evals.py`**

Modeled on `backend/scripts/run_expansion_evals.py`; supports `--tier ci-offline | live-e2e`, `--benchmark`, `--json-out`; scores all 110 cases across all 8 categories and exits `0` only when all Section 12 thresholds pass.

- [ ] **Step 2: Wire `run_si_evals.py --tier ci-offline` and `npm run build:embed` into `.github/workflows/ci-cd.yml`**
- [ ] **Step 3: Write `tests/test_si6_multitenant_signoff.py` (concurrent `CloudPulse`, `NorthStar`, `MedVista` isolation stress test)**
- [ ] **Step 4: Run full verification suite**

Run:
```powershell
python backend/scripts/run_si_evals.py --tier ci-offline
python -m pytest tests/test_si6_migration_038.py tests/test_si6_embed_sdk.py tests/test_si6_semantic_and_helm.py tests/test_si6_multitenant_signoff.py tests/test_cloud_deployment_configs.py tests/test_si0_baseline_probes.py -q
trail.cmd check --base origin/main
```
Expected: exit `0` on `run_si_evals.py`, all pytest suites PASS, `0` real Trail conflicts.

- [ ] **Step 5: Publish `docs/reports/si_expansion_signoff.md` with actual measured results, archive all 11 `SI-6` tasks in `todo.md`, and update `CHANGELOG.md`**
- [ ] **Step 6: Commit**

`git add backend/scripts/run_si_evals.py .github/workflows/ci-cd.yml tests/test_si6_multitenant_signoff.py docs/reports/si_expansion_signoff.md todo.md CHANGELOG.md`
