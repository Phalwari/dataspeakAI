# Release Acceptance Evidence Matrix (`I-01` – `I-18`)

**Date:** 2026-12-03  
**Track:** Track 3 — `T3-04` (`NR-3.2-B-T04`)  
**Source Roadmap:** [Next Release Implementation Pathway](../next_release_implementation_pathway.md#issues)  
**Alembic Head:** `022_structured_conversation_context`

This matrix maps every defect and release-readiness issue (`I-01` through `I-18`) defined in `docs/next_release_implementation_pathway.md` to its implementing modules, reproducible automated verification commands, and current verification status. Items that require Track 2 (`NR-3.1-A`) containerization, shared S3/R2 storage, or multi-worker Celery execution are explicitly marked as open for Track 2 rather than overstated as production-verified.

---

## Summary Matrix

| ID / Priority | Issue Summary | Implementing Area | Reproducible Verification Command(s) | Status |
|---|---|---|---|---|
| **I-01 / P0** | Tenant Admin and platform administrator shared the same role check | `backend/dependencies.py`, `backend/auth.py`, `backend/routers/analytics.py` | `python -m pytest tests/test_nr1_platform_admin.py -q` | **Verified (Local/CI)** |
| **I-02 / P0** | Widget conversation selection lacked visitor ownership; request ID could override signed session | `backend/routers/widget.py`, `backend/routers/chat.py` | `python -m pytest tests/test_nr1_widget_isolation.py tests/test_phase2_widget_keys_sessions.py -q` | **Verified (Local/CI)** |
| **I-03 / P0** | Development superadmin seeding at startup could run or reset credentials in production | `backend/main.py`, `backend/scripts/seed_admin.py` | `python -m pytest tests/test_nr1_platform_admin.py tests/test_secret_key_fail_close.py -q` | **Verified (Local/CI)** |
| **I-04 / P0** | Legacy execution used a denylist instead of read-only AST/policy validation | `backend/services/sql_engine.py`, `backend/services/database_connection_service.py` | `python -m pytest tests/test_nr1_query_safety.py tests/test_phase1_5a_security_and_integrity.py -q` | **Verified (Local/CI)** |
| **I-05 / P0** | Host restrictions were feature-specific; SQLite paths lacked a common approved-root boundary | `backend/services/db_utils.py`, `backend/services/connection_factory.py` | `python -m pytest tests/test_nr1_connection_security.py tests/test_database_connection_security.py -q` | **Verified (Local/CI)** |
| **I-06 / P1** | Role, account-status, invitation, and database-access checks varied by endpoint | `backend/auth.py`, `backend/dependencies.py`, `backend/routers/tenants.py`, `backend/routers/connections.py` | `python -m pytest tests/test_nr1_permissions.py tests/test_phase1_dashboard_wiring_regression.py -q` | **Verified (Local/CI)** |
| **I-07 / P1** | Secret protection differed between passwords, connection URIs, and API keys | `backend/crypto.py`, `backend/routers/databases.py`, `backend/routers/api_keys.py`, `backend/schemas.py` | `python -m pytest tests/test_nr1_connection_security.py tests/test_phase2_security_qa_followups.py -q` | **Verified (Local/CI)** |
| **I-08 / P1** | Inner `LIMIT` suppressed outer row cap; caller timeout did not cancel running DB work | `backend/services/sql_engine.py` | `python -m pytest tests/test_nr1_query_safety.py tests/test_phase2c1_execution_boundary.py -q` | **Verified (Local/CI)** |
| **I-09 / P1** | KPI trend compared aggregate to row mean; sampling and deduplication altered totals | `backend/services/automl_service.py`, `backend/services/metric_recipes.py`, `backend/services/insights/` | `python -m pytest tests/test_nr2_metric_parity.py tests/test_phase2b1_recipe_semantics.py tests/test_insights_generic_fixtures.py -q` | **Verified (Local/CI)** |
| **I-10 / P1** | AutoML preprocessing learned from data before train/test splitting | `backend/services/automl_service.py` | `python -m pytest tests/test_automl_service.py tests/test_nr2_eval_benchmark.py -q` | **Verified (Local/CI)** |
| **I-11 / P1** | Citation verification errors became a positive grounding score | `backend/services/citation_service.py` | `python -m pytest tests/test_nr2_grounding_verification.py tests/test_phase7_2_3_citation_grounding.py -q` | **Verified (Local/CI)** |
| **I-12 / P1** | Index writes, chunk metadata, deletion, source retention, and task retries were uncoordinated | `backend/routers/documents.py`, `backend/ingestion/`, `backend/search/` | `python -m pytest tests/test_nr2_2_b_ingestion_lifecycle.py tests/test_phase7_2_4_vector_versioning.py -q` | **Local Verified / Prod Gate Open (`NR-3.1-A`)** |
| **I-13 / P1** | Tenant membership substituted for public publication policy during widget retrieval | `backend/routers/widget.py`, `backend/models.py` (`WidgetKeyDocument`) | `python -m pytest tests/test_nr1_widget_isolation.py tests/test_phase2_stage_b_chat_widget.py -q` | **Verified (Local/CI)** |
| **I-14 / P1** | Duplicate answer generation occurred across response-mode selection; completion errors swallowed | `backend/routers/widget.py`, `backend/services/chat_stream.py` | `python -m pytest tests/test_phase7_1_2_streaming_backend.py tests/test_phase2_stage_b_chat_widget.py -q` | **Verified (Local/CI)** |
| **I-15 / P1** | Redis errors allowed traffic; quota checks raced; usage was absent/estimated on some paths | `backend/services/widget_rate_limiter.py`, `backend/services/usage_ledger_service.py`, `backend/routers/usage.py` | `python -m pytest tests/test_usage_ledger_quotas.py tests/test_redis_live_integration.py -q` | **Verified (Local/CI + Live Redis CI)** |
| **I-16 / P1** | Connection builders differed; unsupported execution could return simulated rows | `backend/services/db_utils.py`, `backend/services/connection_factory.py`, `backend/services/sql_engine.py` | `python -m pytest tests/test_phase1_5d1_silent_fallback_removal.py tests/test_nr1_connection_security.py -q` | **Verified (Local/CI)** |
| **I-17 / P1** | Production durability undeclared; startup schema updates; ephemeral disk/local SQLite | `backend/migrations/`, `backend/scripts/schema_preflight.py` (Track 2: `Dockerfile`, `docker-compose.yml`, S3/R2 adapter) | `python -m pytest tests/test_nr0_migrations.py -q` & `alembic -c backend/alembic.ini heads` | **Migrations Verified / Durability Open (`Track 2`)** |
| **I-18 / P2** | CI omitted root tests/type checks; deps unpinned; heavy routes; stale docs | `.github/workflows/ci-cd.yml`, `backend/requirements.lock`, `src/app/routes.ts`, `AGENTS.md`, `docs/` | `python -m pytest tests -q`, `python -m pytest backend/tests -q`, `npm run typecheck`, `npm test`, `npm run build` | **Verified (Track 1 + Track 3)** |

---

## Open Production Gates (Deferred to Track 2)

- **`QA-NR2-20261019-EVIDENCE` & `NR-3.1-A` (`I-12`, `I-17`):** Multi-worker Celery ingestion, worker restart recovery, durable S3/R2 object storage (`StorageAdapter`), `/health/live` & `/health/ready`, and `$0` containerized deployment (`Dockerfile` + `docker-compose.yml`) are scoped to **Track 2 (`T2-01`–`T2-07`)**.
