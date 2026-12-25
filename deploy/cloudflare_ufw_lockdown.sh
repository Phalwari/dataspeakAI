#!/usr/bin/env bash
set -euo pipefail

# Standalone operator cutover script to lock AWS Lightsail UFW ports 80/443
# exclusively to official Cloudflare IPv4/IPv6 CIDRs.
#
# Usage:
#   sudo bash deploy/cloudflare_ufw_lockdown.sh --dry-run
#   sudo bash deploy/cloudflare_ufw_lockdown.sh --apply
#   sudo bash deploy/cloudflare_ufw_lockdown.sh --refresh
#   sudo bash deploy/cloudflare_ufw_lockdown.sh --rollback

MODE="${1:---dry-run}"

# Embedded canonical Cloudflare IPv4 (15) and IPv6 (7) CIDRs (fallback if offline).
CF_IPV4_FALLBACK=(
  "173.245.48.0/20"
  "103.21.244.0/22"
  "103.22.200.0/22"
  "103.31.4.0/22"
  "141.101.64.0/18"
  "108.162.192.0/18"
  "190.93.240.0/20"
  "188.114.96.0/20"
  "197.234.240.0/22"
  "198.41.128.0/17"
  "162.158.0.0/15"
  "104.16.0.0/13"
  "104.24.0.0/14"
  "172.64.0.0/13"
  "131.0.72.0/22"
)

CF_IPV6_FALLBACK=(
  "2400:cb00::/32"
  "2606:4700::/32"
  "2803:f800::/32"
  "2405:b500::/32"
  "2405:8100::/32"
  "2a06:98c0::/29"
  "2c0f:f248::/32"
)

IPV4_CIDR_RE='^([0-9]{1,3}\.){3}[0-9]{1,3}/([0-9]|[1-2][0-9]|3[0-2])$'
IPV6_CIDR_RE='^[0-9a-fA-F:]+/([0-9]|[1-9][0-9]|1[0-1][0-9]|12[0-8])$'

fetch_cidrs() {
  local url="$1"
  local regex="$2"
  local line
  local results=()
  if ! command -v curl >/dev/null 2>&1; then
    return 1
  fi
  while IFS= read -r line; do
    line="${line//$'\r'/}"
    line="${line// /}"
    [ -z "$line" ] && continue
    if [[ "$line" =~ $regex ]]; then
      results+=("$line")
    else
      echo "[ERROR] Rejected invalid CIDR from ${url}: ${line}" >&2
      return 1
    fi
  done < <(curl -fsSL --max-time 10 "$url")

  if [ "${#results[@]}" -eq 0 ]; then
    return 1
  fi
  printf '%s\n' "${results[@]}"
}

load_cidrs() {
  local use_live="${1:-false}"
  CF_V4=("${CF_IPV4_FALLBACK[@]}")
  CF_V6=("${CF_IPV6_FALLBACK[@]}")

  if [ "$use_live" = "true" ]; then
    if mapfile -t LIVE_V4 < <(fetch_cidrs "https://www.cloudflare.com/ips-v4" "$IPV4_CIDR_RE"); then
      if [ "${#LIVE_V4[@]}" -ge 10 ]; then
        CF_V4=("${LIVE_V4[@]}")
      fi
    else
      echo "[WARN] Failed to fetch live Cloudflare IPv4 CIDRs; using embedded fallback list." >&2
    fi
    if mapfile -t LIVE_V6 < <(fetch_cidrs "https://www.cloudflare.com/ips-v6" "$IPV6_CIDR_RE"); then
      if [ "${#LIVE_V6[@]}" -ge 5 ]; then
        CF_V6=("${LIVE_V6[@]}")
      fi
    else
      echo "[WARN] Failed to fetch live Cloudflare IPv6 CIDRs; using embedded fallback list." >&2
    fi
  fi
}

run_cmd() {
  if [ "$DRY_RUN" = "true" ]; then
    echo "[DRY-RUN] $*"
  else
    "$@"
  fi
}

remove_open_web_rules() {
  if [ "$DRY_RUN" = "true" ]; then
    echo "[DRY-RUN] ufw delete allow 80/tcp (Anywhere / Anywhere v6)"
    echo "[DRY-RUN] ufw delete allow 443/tcp (Anywhere / Anywhere v6)"
    return 0
  fi
  # Delete open 80/tcp and 443/tcp rules repeatedly until gone
  local rule
  for rule in "80/tcp" "443/tcp"; do
    while ufw delete allow "$rule" >/dev/null 2>&1; do :; done
    while ufw delete allow proto tcp to any port "${rule%/tcp}" >/dev/null 2>&1; do :; done
  done
}

apply_lockdown() {
  load_cidrs "$USE_LIVE"
  echo "[INFO] Applying Cloudflare-only UFW rules for ports 80/443 (${#CF_V4[@]} IPv4, ${#CF_V6[@]} IPv6 CIDRs)..."

  run_cmd ufw limit 22/tcp comment 'DataSpeakAI SSH rate limit'
  for cidr in "${CF_V4[@]}"; do
    [[ "$cidr" =~ $IPV4_CIDR_RE ]] || { echo "[ERROR] Invalid IPv4 CIDR: $cidr" >&2; exit 1; }
    run_cmd ufw allow from "$cidr" to any port 80 proto tcp comment 'Cloudflare IPv4 HTTP'
    run_cmd ufw allow from "$cidr" to any port 443 proto tcp comment 'Cloudflare IPv4 HTTPS'
  done
  for cidr in "${CF_V6[@]}"; do
    [[ "$cidr" =~ $IPV6_CIDR_RE ]] || { echo "[ERROR] Invalid IPv6 CIDR: $cidr" >&2; exit 1; }
    run_cmd ufw allow from "$cidr" to any port 80 proto tcp comment 'Cloudflare IPv6 HTTP'
    run_cmd ufw allow from "$cidr" to any port 443 proto tcp comment 'Cloudflare IPv6 HTTPS'
  done

  remove_open_web_rules
  run_cmd ufw --force enable
  run_cmd ufw reload
  echo "[OK] UFW 80/443 locked to Cloudflare CIDRs."
}

rollback_lockdown() {
  echo "[INFO] Rolling back UFW 80/443 to allow public HTTP/HTTPS..."
  run_cmd ufw allow 80/tcp
  run_cmd ufw allow 443/tcp
  run_cmd ufw reload
  echo "[OK] Open 80/443 restored."
}

DRY_RUN="false"
USE_LIVE="false"

case "$MODE" in
  --dry-run)
    DRY_RUN="true"
    apply_lockdown
    ;;
  --apply)
    apply_lockdown
    ;;
  --refresh)
    USE_LIVE="true"
    apply_lockdown
    ;;
  --rollback)
    rollback_lockdown
    ;;
  *)
    echo "Usage: sudo bash deploy/cloudflare_ufw_lockdown.sh [--dry-run|--apply|--refresh|--rollback]" >&2
    exit 1
    ;;
esac
