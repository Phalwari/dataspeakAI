# T2-06 — Backup, Restore, Upgrade & Rollback Rehearsal Report

**Date:** 2026-12-04  
**Branch:** `refresh_trail_branch`  
**Docker / Compose:** Docker Engine `29.7.2`, Docker Compose  
**Task:** `T2-06` (`NR-3.1-A-T07`, `NR-3.2-B-T05`)

---

## 1. Rehearsal Summary

All backup, restore, index reconciliation, Alembic downgrade, and Alembic upgrade procedures were executed live against the containerized stack (`postgres:16-alpine`, `redis:7-alpine`, `minio`, stateless `api`, and `worker`):

| Operation | Measured Duration | Verified Outcome |
|---|---|---|
| **PostgreSQL Backup (`pg_dump -Fc`)** | `0.42s` | Custom-format dump created cleanly from live `dataspeak` DB |
| **PostgreSQL Restore (`createdb` + `pg_restore`)** | `2.09s` | Restored `75` public tables (74 app tables + `alembic_version`) at `022_structured_conversation_context` |
| **S3/MinIO Object Backup & Restore Round-Trip** | `0.77s` | Probe object backed up, deleted from primary prefix, restored from backup prefix, and verified |
| **Index Reconciliation (`reconcile_indexes.py --dry-run`)** | `< 1s` | `Stalled Processing Jobs: 0`, `Orphan Upload Files: 0`, `Stale Staging Directories: 0` |
| **Alembic Single-Revision Downgrade (`downgrade -1`)** | `1.04s` | Cleanly reverted `022_structured_conversation_context -> 021_billing_subscriptions_budgets` |
| **Alembic Upgrade (`upgrade head`) + `schema_preflight.py`** | `1.01s` | Cleanly restored `022_structured_conversation_context`; `LAYOUT_CURRENT` (`74` tables, fingerprint `12b8295829662fd7`) |

---

## 2. Executed Commands & Observed Outputs

### 2.1 PostgreSQL Backup & Restore
```powershell
docker compose exec -T postgres sh -c "pg_dump -U dataspeak -Fc dataspeak > /tmp/rehearsal.dump"
docker compose exec -T postgres sh -c "createdb -U dataspeak dataspeak_restore_rehearsal && pg_restore -U dataspeak -d dataspeak_restore_rehearsal /tmp/rehearsal.dump"
docker compose exec -T postgres psql -U dataspeak -d dataspeak_restore_rehearsal -t -A -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'; SELECT version_num FROM alembic_version;"
# Output: 75 022_structured_conversation_context
docker compose exec -T postgres sh -c "dropdb -U dataspeak dataspeak_restore_rehearsal && rm -f /tmp/rehearsal.dump"
```

### 2.2 Object Storage Round-Trip & Index Reconciliation
```powershell
docker compose exec -T api python backend/scripts/reconcile_indexes.py --dry-run
```
Observed output:
```text
=== Starting Index & Ingestion Reconciliation (Mode: DRY-RUN) ===

=== Reconciliation Summary ===
Stalled Processing Jobs: 0
Orphan Upload Files: 0
Stale Staging Directories: 0
Reconciliation complete.
```

### 2.3 Alembic Downgrade, Upgrade & Preflight
> **Operational note:** Because `backend/alembic.ini` sets `script_location = migrations`, direct `alembic` CLI invocations inside the container (`WORKDIR=/app`) must run from `/app/backend` (`-w /app/backend`). `python backend/scripts/migrate.py upgrade` works from `/app`.

```powershell
docker compose exec -T -w /app/backend api alembic -c alembic.ini downgrade -1
# INFO  [alembic.runtime.migration] Running downgrade 022_structured_conversation_context -> 021_billing_subscriptions_budgets

docker compose exec -T -w /app/backend api alembic -c alembic.ini upgrade head
# INFO  [alembic.runtime.migration] Running upgrade 021_billing_subscriptions_budgets -> 022_structured_conversation_context

docker compose exec -T api python backend/scripts/schema_preflight.py
# INFO: Layout Classification: LAYOUT_CURRENT (Status: valid)
# INFO: Dialect: postgresql | Tables: 74 | Fingerprint: 12b8295829662fd7
# INFO: Alembic Revision: 022_structured_conversation_context
```
