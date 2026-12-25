# Production Security Hardening & Live Audit Runbook (`SEC-PROD-1`)

This runbook finishes the operator-side edge cutover for DataSpeakAI on a **4 GB AWS Lightsail VM** + **Cloudflare Free** + **Cloudflare Pages** at **$0 extra monthly cost**.

---

## 1. Cloudflare Free Edge Shield (5 minutes)

1. Ensure your custom domain zone (`dataspeak.live`) is active on **Cloudflare Free**.
2. Add/verify DNS record `api` -> `<LIGHTSAIL_STATIC_IP>` with **Proxy status: Proxied (Orange Cloud)**.
3. **SSL/TLS → Overview:** set encryption mode to **Full (strict)**.
4. **SSL/TLS → Edge Certificates:** enable **Always Use HTTPS**, **Minimum TLS Version: 1.2**, and **Automatic HTTPS Rewrites**.
5. **Security → Bots:** enable **Bot Fight Mode**.
6. **Security → WAF → Rate limiting rules** (1 free rule):
   - Expression: `(http.request.uri.path contains "/api/auth/")`
   - Limit: `20 requests / 10 seconds` per IP -> Action: `Block` (or `Managed Challenge`) for `10 minutes`.

---

## 2. Update GitHub Actions `PROD_HEALTH_URL` Secret (1 minute)

Before locking the Lightsail firewall to Cloudflare IPs, set the repository/environment secret:

- `PROD_HEALTH_URL = https://api.dataspeak.live/health/ready`

This ensures GitHub Actions health verification routes through Cloudflare instead of hitting `<ip>.sslip.io` directly (which UFW will block in Step 3).

---

## 3. Deploy & Lock Down the Lightsail Host (3 minutes)

SSH into the Lightsail VM and run:

```bash
cd ~/dataspeakAI
git pull origin main

# 1. Install/enable fail2ban, ufw limit 22/tcp, and reload hardened Caddyfile
CADDY_DOMAIN=api.dataspeak.live sudo bash deploy/lightsail_setup.sh

# 2. Rebuild & restart Docker stack with locked --forwarded-allow-ips=127.0.0.1 and TRUSTED_PROXIES
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build --remove-orphans

# 3. Preview Cloudflare-only UFW lockdown rules before applying
sudo bash deploy/cloudflare_ufw_lockdown.sh --dry-run

# 4. Apply Cloudflare-only UFW rules for ports 80/443 (blocks direct-to-IP bypass floods)
sudo bash deploy/cloudflare_ufw_lockdown.sh --apply
```

> **Rollback:** If you ever need to temporarily re-open ports `80/443` directly:
> ```bash
> sudo bash deploy/cloudflare_ufw_lockdown.sh --rollback
> ```
> **Refresh Cloudflare CIDRs periodically:**
> ```bash
> sudo bash deploy/cloudflare_ufw_lockdown.sh --refresh
> ```

---

## 4. Verify Live Production Security & Hygiene (1 minute)

Run the non-destructive black-box verifier from any machine:

```bash
python backend/scripts/run_prod_security_audit.py \
  --api-url https://api.dataspeak.live \
  --app-url https://app.dataspeak.live
```

Expected: every check prints `[PASS]` and the command exits `0`:
- HTTPS scheme enforced on API & SPA
- `/health/live` & `/health/ready` return `200`
- `/docs` & `/openapi.json` return `404`
- `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy` (`microphone=(self)`), and `X-Frame-Options: SAMEORIGIN` present
- Cloudflare edge (`cf-ray`) active on API traffic
- Evil origin (`https://evil-attacker.invalid`) does not receive credentialed CORS reflection

For CI / local offline verification before any release:

```bash
python backend/scripts/run_prod_security_audit.py --offline
```
