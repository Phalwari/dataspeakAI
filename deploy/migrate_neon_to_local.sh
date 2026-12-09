#!/usr/bin/env bash
set -euo pipefail

# Migrate Neon app DB (dataspeak) and CloudPulse demo DB (cloudpulse_billing)
# into co-located Lightsail PostgreSQL 16. MedVista stays on Neon Free.
ENV_FILE="${ENV_FILE:-.env.production}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

: "${NEON_APP_DATABASE_URL:?NEON_APP_DATABASE_URL must be set}"
: "${NEON_CLOUDPULSE_DATABASE_URL:?NEON_CLOUDPULSE_DATABASE_URL must be set}"

PG_USER="${POSTGRES_USER:-dataspeak}"
DEMO_RO_PASS="${DEMO_READONLY_PASSWORD:-demo_readonly_change_me}"

docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d postgres redis
echo "Waiting for local postgres..."
until docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_isready -U "$PG_USER" -d dataspeak >/dev/null 2>&1; do
  sleep 2
done

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Dumping Neon app DB..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_dump "$NEON_APP_DATABASE_URL" --no-owner --no-acl -Fc > "$TMP_DIR/dataspeak.dump"
echo "Dumping Neon CloudPulse DB..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_dump "$NEON_CLOUDPULSE_DATABASE_URL" --no-owner --no-acl -Fc > "$TMP_DIR/cloudpulse_billing.dump"

echo "Restoring dataspeak..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_restore -U "$PG_USER" -d dataspeak --clean --if-exists --no-owner --no-acl < "$TMP_DIR/dataspeak.dump" || true

echo "Restoring cloudpulse_billing..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" -d postgres -c "SELECT 'CREATE DATABASE cloudpulse_billing' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'cloudpulse_billing')\gexec"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_restore -U "$PG_USER" -d cloudpulse_billing --clean --if-exists --no-owner --no-acl < "$TMP_DIR/cloudpulse_billing.dump" || true

echo "Applying demo_readonly least-privilege grants..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" -d postgres -c "ALTER ROLE demo_readonly WITH PASSWORD '${DEMO_RO_PASS}'; REVOKE CONNECT ON DATABASE dataspeak FROM PUBLIC, demo_readonly; GRANT CONNECT ON DATABASE cloudpulse_billing TO demo_readonly;"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" -d cloudpulse_billing -c "GRANT USAGE ON SCHEMA public TO demo_readonly; GRANT SELECT ON ALL TABLES IN SCHEMA public TO demo_readonly; ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO demo_readonly;"

echo "Row-count verification (dataspeak users & cloudpulse_billing tables):"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" -d dataspeak -c "SELECT COUNT(*) AS users_count FROM users;"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres psql -U "$PG_USER" -d cloudpulse_billing -c "SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY relname;"

echo "[OK] Neon -> local Lightsail Postgres migration complete."
