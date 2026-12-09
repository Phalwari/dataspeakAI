#!/usr/bin/env bash
set -euo pipefail

# Idempotent host setup for 4 GB AWS Lightsail Ubuntu 24.04 + host systemd Caddy.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CADDY_DOMAIN="${1:-${CADDY_DOMAIN:-}}"

if [ -z "$CADDY_DOMAIN" ]; then
  echo "Usage: CADDY_DOMAIN=<ip>.sslip.io sudo bash deploy/lightsail_setup.sh"
  exit 1
fi

# 1. Configure 2 GB /swapfile with vm.swappiness=10
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
fi
swapon --show | grep -q '/swapfile' || swapon /swapfile
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
sysctl -w vm.swappiness=10 >/dev/null
grep -q '^vm.swappiness=' /etc/sysctl.conf && sed -i 's/^vm.swappiness=.*/vm.swappiness=10/' /etc/sysctl.conf || echo 'vm.swappiness=10' >> /etc/sysctl.conf

# 2. Firewall (UFW 22, 80, 443)
if command -v ufw >/dev/null 2>&1; then
  ufw allow 22/tcp >/dev/null || true
  ufw allow 80/tcp >/dev/null || true
  ufw allow 443/tcp >/dev/null || true
  ufw --force enable >/dev/null || true
fi

# 3. Backup directory
mkdir -p /var/backups/dataspeak
chown "${SUDO_USER:-ubuntu}:${SUDO_USER:-ubuntu}" /var/backups/dataspeak
chmod 750 /var/backups/dataspeak

# 4. Render & reload host systemd Caddy (preserves existing Let's Encrypt cert)
sed "s|{\$CADDY_DOMAIN}|${CADDY_DOMAIN}|g" "$REPO_ROOT/deploy/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy

echo "[OK] Lightsail host setup complete (2GB swap, UFW 22/80/443, Caddy reloaded for ${CADDY_DOMAIN})."
