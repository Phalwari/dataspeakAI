---
title: Co-located Lightsail 4 GB Postgres and Redis stack replaces external Neon and Upstash compose
author: Phalwari
date: 2026-12-09
branch: superpowers_trail_sync
touches:
  - ".github/workflows/ci-cd.yml"
  - docker-compose.prod.yml
  - tests/test_cloud_deployment_configs.py
  - deploy/Caddyfile
  - deploy/backup_db.sh
  - deploy/init_local_pg.sql
  - deploy/lightsail_setup.sh
  - deploy/migrate_neon_to_local.sh
  - docs/superpowers/plans/2026-12-09-lightsail-azure-prod-migration.md
  - docs/superpowers/specs/2026-12-09-lightsail-azure-prod-migration-design.md
---

## Decided
- Co-located PostgreSQL 16 (512m, shared_buffers=128MB, max_connections=60) and Redis 7 (300m, volatile-lru) inside docker-compose.prod.yml on the 4 GB AWS Lightsail VM alongside api (1536m, 1 worker on 127.0.0.1:8000) and worker (1100m, -B --concurrency=1), with Cloudflare R2 (STORAGE_BACKEND=s3) plus local storage_cache and sqlite_dbs volumes.
- Host systemd Caddy (deploy/Caddyfile with flush_interval -1) terminates TLS on 80/443; ALLOWED_INTERNAL_DB_TARGETS=postgres:5432/cloudpulse_billing permits only the co-located demo DB via demo_readonly while keeping ALLOW_PRIVATE_DB_HOSTS=false.

## Tried and ruled out
- External Neon Free + Upstash Redis stateless compose: added 1.2s+ WAN hops and 5-minute cold-sleep wakeups on every app and demo query.
- Redis allkeys-lru: risks evicting untagged Celery broker queue lists under memory pressure (use volatile-lru instead).

## Watch out
- Keep deploy/*.sh and deploy/Caddyfile in strict LF (\n) line endings (enforced by tests/test_cloud_deployment_configs.py).
- In the code: docker-compose.prod.yml, deploy/Caddyfile, deploy/lightsail_setup.sh, deploy/migrate_neon_to_local.sh, deploy/backup_db.sh, backend/services/connection_factory.py.
