# Domain Redirects, Search Console & IndexNow Runbook

**Canonical Marketing Origin:** `https://www.dataspeak.live`  
**Application Origin:** `https://app.dataspeak.live`  
**Retired Legacy Host:** `https://dataspeak-ai.vercel.app` (disabled via `vercel.json` + `X-Robots-Tag: noindex, nofollow`)  
**Scope:** Operator steps requiring Cloudflare DNS, Google Search Console, or Bing Webmaster credentials. **Never commit DNS tokens, verification secrets, or IndexNow private keys to git.**

---

## 1. Cloudflare Apex → `www` Permanent Redirect (`301`)

Ensure every request to `https://dataspeak.live/*` permanently redirects to `https://www.dataspeak.live/*` so search engines consolidate 100% of link equity onto one host.

### Option A — Single Redirect Rule (Recommended)
1. Open **Cloudflare Dashboard** → select zone **`dataspeak.live`**.
2. Navigate to **Rules → Redirect Rules → Create rule**.
3. Configure:
   - **Rule name:** `Apex to www canonical 301`
   - **When incoming requests match:** Custom filter expression
     - **Expression:** `(http.host eq "dataspeak.live")`
   - **Then:** Dynamic redirect
     - **Expression:** `concat("https://www.dataspeak.live", http.request.uri.path)`
     - **Status code:** `301`
     - **Preserve query string:** **Enabled (checked)**
4. Click **Deploy**.

### Option B — Bulk Redirect List
- Create a Redirect List containing source `dataspeak.live/` → target `https://www.dataspeak.live/` (`301`, **Preserve query string**, **Subpath matching**).
- Attach the list in **Bulk Redirects**.

### DNS Prerequisite
- Confirm `dataspeak.live` (apex) has a **proxied** (`orange cloud`) DNS record pointing to the Cloudflare Pages target (or placeholder `AAAA 100::` proxied record) so the Redirect Rule executes at the edge.

---

## 2. Legacy Vercel Host De-Index Safeguard

`vercel.json` keeps `"git": { "deploymentEnabled": false }` and sends:

```http
X-Robots-Tag: noindex, nofollow
```

on `/(.*)` if the legacy `dataspeak-ai.vercel.app` project is ever re-enabled manually. Do not remove this header rule.

---

## 3. Google Search Console (GSC) Verification & Sitemap

1. Open [Google Search Console](https://search.google.com/search-console) → **Add property** → choose **Domain** property: `dataspeak.live`.
2. Copy the provided DNS `TXT` verification value (`google-site-verification=...`).
3. In **Cloudflare Dashboard → DNS → Records → Add record**:
   - **Type:** `TXT`
   - **Name:** `@`
   - **Content:** `<paste google-site-verification value>`
   - **TTL:** Auto
4. Return to Google Search Console and click **Verify**.
5. Open **Sitemaps** in the left sidebar and submit:
   - `https://www.dataspeak.live/sitemap.xml`
6. Open **URL Inspection**, enter `https://www.dataspeak.live/`, verify Google can fetch rendered HTML + JSON-LD, and click **Request Indexing**.
7. Schedule a bi-weekly check on:
   - **Indexing → Pages** (confirm zero `Crawled - currently not indexed` regressions on public routes and zero indexed `/dashboard/*` or `/login` pages).
   - **Experience → Core Web Vitals** (`LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1`).

---

## 4. Bing Webmaster Tools & IndexNow

1. Open [Bing Webmaster Tools](https://www.bing.com/webmasters/).
2. Choose **Import from Google Search Console** (fastest) *or* verify via DNS `TXT` record in Cloudflare.
3. Confirm `https://www.dataspeak.live/sitemap.xml` is listed under **Sitemaps** (submit manually if not imported).
4. **IndexNow setup (optional instant URL notification):**
   - Generate a random 32-character hexadecimal key locally (e.g., `openssl rand -hex 16`).
   - Host the key at `https://www.dataspeak.live/<YOUR_KEY>.txt` containing only the key string (place it in `public/` only during deliberate release setup; do not commit temporary keys).
   - After major page launches (`SEO-3`–`SEO-5`), notify Bing/IndexNow:

```bash
curl -fsS -X POST "https://api.indexnow.org/indexnow" \
  -H "Content-Type: application/json" \
  -d '{
    "host": "www.dataspeak.live",
    "key": "<YOUR_INDEXNOW_KEY>",
    "keyLocation": "https://www.dataspeak.live/<YOUR_INDEXNOW_KEY>.txt",
    "urlList": [
      "https://www.dataspeak.live/"
    ]
  }'
```

---

## 5. Post-Setup Verification Checks (`curl -I`)

Run these commands after configuring Cloudflare rules and deploying `SEO-1`:

```bash
# 1. Apex redirects 301 to www and preserves query string
curl -I https://dataspeak.live/
curl -I "https://dataspeak.live/?utm_source=seo_check"
# Expect: HTTP/2 301  and  location: https://www.dataspeak.live/?utm_source=seo_check

# 2. Canonical homepage returns 200 with pre-rendered <h1> and canonical link
curl -fsSL https://www.dataspeak.live/ | grep -iE '<h1|rel="canonical"'

# 3. Crawl & GEO endpoints return 200 + nosniff header
for p in robots.txt sitemap.xml llms.txt; do
  echo "=== /$p ==="
  curl -I -sS "https://www.dataspeak.live/$p" | grep -iE '^HTTP/|^cache-control:|^x-content-type-options:'
done

# 4. Legacy Vercel host check (if still reachable)
curl -I https://dataspeak-ai.vercel.app/
# Expect: X-Robots-Tag: noindex, nofollow (or HTTP 404/gone if deleted)
```

PowerShell equivalent:

```powershell
curl.exe -I https://dataspeak.live/
curl.exe -I "https://dataspeak.live/?utm_source=seo_check"
curl.exe -I https://www.dataspeak.live/robots.txt
curl.exe -I https://www.dataspeak.live/sitemap.xml
curl.exe -I https://www.dataspeak.live/llms.txt
```
