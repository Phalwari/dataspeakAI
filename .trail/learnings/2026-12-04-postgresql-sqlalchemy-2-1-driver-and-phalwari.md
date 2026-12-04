---
title: PostgreSQL SQLAlchemy 2.1 driver and Alembic version_num width
author: Phalwari
date: 2026-12-04
branch: trail_main_sync
touches:
  - CHANGELOG.md
  - backend/database.py
  - backend/migrations/env.py
  - backend/scripts/migrate.py
  - backend/scripts/schema_preflight.py
  - tests/test_health_probes.py
  - tests/test_track2_live_docker.py
  - todo.md
  - docs/reports/2026-12-03-qa-nr2-durable-stack-evidence.md
  - backend/requirements.txt
---

## Decided
- Normalize bare `postgres://` and `postgresql://` URLs to `postgresql+psycopg2://` via `normalize_database_url` in `backend/database.py` (and call it from `backend/migrations/env.py`, `backend/scripts/migrate.py`, and `backend/scripts/schema_preflight.py`) because `backend/requirements.txt` pins `sqlalchemy==2.1.9` and `psycopg2-binary==2.9.13`.
- Widen `alembic_version.version_num` to `VARCHAR(128)` on PostgreSQL in `backend/migrations/env.py` before `context.configure(...)` so revision IDs longer than 32 characters (starting at `006_hash_api_keys_and_encrypt_db_credentials`) apply without renaming existing revisions.

## Tried and ruled out
- Adding `psycopg[binary]` to `backend/requirements.txt`: unnecessary dependency change and full Docker `/opt/venv` rebuild when `psycopg2-binary` is already pinned and tested.
- Shortening existing Alembic revision IDs: would break existing databases already stamped with the current revision names.

## Watch out
- SQLite ignores `VARCHAR(32)` length limits on `alembic_version.version_num`, so this failure only surfaces on PostgreSQL.

## In the code
- `backend/database.py` (`normalize_database_url`)
- `backend/migrations/env.py` (`get_url`, `run_migrations_online`)
- `backend/scripts/migrate.py`, `backend/scripts/schema_preflight.py`
