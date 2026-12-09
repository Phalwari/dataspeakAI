#!/usr/bin/env bash
set -euo pipefail

# Daily compressed pg_dump backup (dataspeak + cloudpulse_billing)
# Stored both locally (/var/backups/dataspeak, 7-day retention) and in Cloudflare R2 (db-backups/).
ENV_FILE="${ENV_FILE:-.env.production}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/dataspeak}"
PG_USER="${POSTGRES_USER:-dataspeak}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

mkdir -p "$BACKUP_DIR"

for DB_NAME in dataspeak cloudpulse_billing; do
  OUT_FILE="${BACKUP_DIR}/${DB_NAME}_${STAMP}.sql.gz"
  docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T postgres pg_dump -U "$PG_USER" --no-owner --no-acl "$DB_NAME" | gzip -9 > "$OUT_FILE"
  echo "[BACKUP] Local dump written: $OUT_FILE"

  # Upload to Cloudflare R2 using boto3 inside api container (zero extra host CLI needed)
  if docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps -q api >/dev/null 2>&1; then
    docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T api python -c "
import os, sys, boto3
from datetime import datetime, timezone, timedelta
endpoint = os.getenv('S3_ENDPOINT_URL') or None
bucket = os.environ['S3_BUCKET']
s3 = boto3.client('s3', endpoint_url=endpoint, aws_access_key_id=os.environ['S3_ACCESS_KEY_ID'], aws_secret_access_key=os.environ['S3_SECRET_ACCESS_KEY'], region_name=os.getenv('S3_REGION', 'auto'))
key = f'db-backups/{sys.argv[1]}'
s3.put_object(Bucket=bucket, Key=key, Body=sys.stdin.buffer.read())
cutoff = datetime.now(timezone.utc) - timedelta(days=int(sys.argv[2]))
resp = s3.list_objects_v2(Bucket=bucket, Prefix='db-backups/')
for obj in resp.get('Contents', []):
    if obj['LastModified'] < cutoff:
        s3.delete_object(Bucket=bucket, Key=obj['Key'])
" "${DB_NAME}_${STAMP}.sql.gz" "$RETENTION_DAYS" < "$OUT_FILE" || echo "[WARN] R2 upload skipped/failed for $DB_NAME"
  fi
done

find "$BACKUP_DIR" -name "*.sql.gz" -type f -mtime +"$RETENTION_DAYS" -delete
echo "[OK] Backup cycle complete (${RETENTION_DAYS}-day local + R2 retention)."
