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

# 2. SSH brute-force protection (fail2ban)
if ! command -v fail2ban-client >/dev/null 2>&1; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq fail2ban
fi
cat > /etc/fail2ban/jail.d/dataspeak-sshd.local << 'EOF'
[sshd]
enabled = true
port = ssh
maxretry = 5
findtime = 600
bantime = 3600
EOF
systemctl enable --now fail2ban >/dev/null 2>&1 || systemctl restart fail2ban >/dev/null 2>&1 || true

# 3. Firewall (UFW rate-limited 22, open 80/443 until cloudflare_ufw_lockdown.sh --apply)
if command -v ufw >/dev/null 2>&1; then
  ufw limit 22/tcp >/dev/null || true
  ufw allow 80/tcp >/dev/null || true
  ufw allow 443/tcp >/dev/null || true
  ufw --force enable >/dev/null || true
fi

# 4. Backup directory
mkdir -p /var/backups/dataspeak
chown "${SUDO_USER:-ubuntu}:${SUDO_USER:-ubuntu}" /var/backups/dataspeak
chmod 750 /var/backups/dataspeak

# 5. Render & reload host systemd Caddy (preserves existing Let's Encrypt cert)
sed "s|{\$CADDY_DOMAIN}|${CADDY_DOMAIN}|g" "$REPO_ROOT/deploy/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl reload caddy

echo "[OK] Lightsail host setup complete (2GB swap, fail2ban, UFW limit 22 + 80/443, Caddy reloaded for ${CADDY_DOMAIN})."
