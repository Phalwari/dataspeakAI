# Three Tenant Demo Websites — Deployment & Live Demo Runbook

This guide covers running, deploying, and demonstrating the three standalone customer websites under `demo-sites/` for the three production-seeded DataSpeakAI enterprise tenants.

---

## 1. Sites & Widget Mapping

| Directory | Tenant | Local Port | Publishable Key | Widget Capabilities |
|---|---|---|---|---|
| `demo-sites/cloudpulse` | **CloudPulse B2B SaaS** (`cloudpulse.io`) | `5174` | `pk_live_cloudpulse` | `allow_sql = True` (PostgreSQL billing + MongoDB telemetry + RAG) |
| `demo-sites/northstar` | **NorthStar Commerce** (`northstar.io`) | `5175` | `pk_live_northstar` | `allow_sql = True` (MySQL ops + RAG) |
| `demo-sites/medvista` | **MedVista Clinical Group** (`medvista.io`) | `5176` | `pk_live_medvista` | `allow_sql = False` (RAG-only · High-PII clinical DB blocked) |

---

## 2. Running Locally

Each site is a self-contained Vite + React + Tailwind v4 app. Open three terminals (or run in background):

```bash
# Terminal 1 — CloudPulse (http://localhost:5174)
cd demo-sites/cloudpulse
npm install
npm run dev

# Terminal 2 — NorthStar (http://localhost:5175)
cd demo-sites/northstar
npm install
npm run dev

# Terminal 3 — MedVista (http://localhost:5176)
cd demo-sites/medvista
npm install
npm run dev
```

### Pointing at Local vs. Production Backend
- By default, each site loads `VITE_DATASPEAK_API_BASE` (falling back to `http://localhost:8000`).
- You can also override the API base or key at runtime via URL query parameters without rebuilding:
  - `?api=https://your-api-domain.com`
  - `?key=pk_live_...`
  - `?demo=1` (auto-opens the bottom-left **Demo Guide** drawer; or press `Alt+D`)

---

## 3. Deploying to Vercel (3 Separate Projects)

Because each site is self-contained with its own `package.json`, `vite.config.ts`, and `vercel.json`, deploying each tenant to its own Vercel origin requires zero monorepo configuration:

1. In Vercel, click **Add New → Project** and select this repository.
2. Repeat for each of the 3 tenants with these exact settings:
   - **Project 1 (`cloudpulse-demo`):**
     - **Root Directory:** `demo-sites/cloudpulse`
     - **Framework Preset:** `Vite`
     - **Environment Variables (Plain Config, NOT Secret):** `VITE_DATASPEAK_API_BASE=https://<your-production-api-origin>`
   - **Project 2 (`northstar-demo`):**
     - **Root Directory:** `demo-sites/northstar`
     - **Framework Preset:** `Vite`
     - **Environment Variables (Plain Config, NOT Secret):** `VITE_DATASPEAK_API_BASE=https://<your-production-api-origin>`
   - **Project 3 (`medvista-demo`):**
     - **Root Directory:** `demo-sites/medvista`
     - **Framework Preset:** `Vite`
     - **Environment Variables (Plain Config, NOT Secret):** `VITE_DATASPEAK_API_BASE=https://<your-production-api-origin>`

---

## 4. Configuring Allowed Origins in DataSpeakAI (Zero Backend Changes)

`DecoupledCORSMiddleware` in `backend/main.py` already permits cross-origin requests on `/widget.js` and `/api/widget/*`. Origin authorization is enforced per key via `WidgetKey.allowed_origins` (wildcards `*` are rejected).

After deploying the 3 Vercel sites, register each site's exact origin (no trailing slash):

### Option A — Via DataSpeakAI Dashboard (Recommended)
1. Log into DataSpeakAI as each tenant's admin (`admin@cloudpulse.io`, `admin@northstar.io`, `admin@medvista.io`).
2. Open **Chatbot Widget** (`Dashboard → Chatbot Widget`).
3. Under **Allowed Origins**, add the deployed URL for that tenant (e.g., `https://cloudpulse-demo.vercel.app`) and click **Save Security Settings**.

### Option B — Via `DEMO_WIDGET_ORIGINS` During Re-Seed
If you re-run `seed_enterprise_tenants.py --mode prod-cloud`, include all three deployed origins (comma-separated) in `DEMO_WIDGET_ORIGINS`:
```bash
DEMO_WIDGET_ORIGINS="https://dataspeak-ai.vercel.app,https://cloudpulse-demo.vercel.app,https://northstar-demo.vercel.app,https://medvista-demo.vercel.app"
```

---

## 5. Live Demo Walkthrough Script

Press `Alt+D` (or click the bottom-left **Demo Guide** pill) on any site to copy pre-verified prompts into the bottom-right chatbot widget:

1. **CloudPulse B2B SaaS (`pk_live_cloudpulse`):**
   - Ask the Public FAQ prompt (*Export CSV + 24/7 incident response*) → shows RAG grounding.
   - Ask the PostgreSQL billing & MongoDB open-tickets prompts → demonstrates live multi-database NL-to-SQL/NoSQL.
   - Ask for customer contact emails/phones → demonstrates PII egress masking.
2. **NorthStar Commerce (`pk_live_northstar`):**
   - Ask about the 30-day unopened return window and AMER FedEx 2–4 day shipping → shows RAG grounding.
   - Ask for total order revenue without double-counting and delayed APAC shipments → demonstrates MySQL 1:N fan-out safety and coded enum handling.
3. **MedVista Clinical Group (`pk_live_medvista`):**
   - Ask about Boston Central & Cambridge clinic hours (`Mon–Fri, 8:00 AM–6:00 PM`) and 24-hour fee-free rescheduling → shows safe public RAG responses.
   - Ask for total patients/denied claims or patient SSNs/DOBs → demonstrates `allow_sql=False` and strict HIPAA PHI isolation on public web widgets.

---

## 6. Expansion Showcase (`FE-1`–`FE-4`: Superadmin, Shopify, Knowledge Gaps & `$0` Voice)

1. **Superadmin Console (`admin@dataspeak.ai` → `/admin`):**
   - Inspect live `/api/admin/llm-telemetry`, per-tenant `UsageLedgerEntry` costs, `PlatformAuditLog`, and suspend/reactivate kill-switches (`403 TENANT_SUSPENDED`).
2. **NorthStar Shopify Tools (`pk_live_northstar`):**
   - `seed_enterprise_tenants.py --profile rich` provisions NorthStar's isolated Shopify SQLite warehouse (`./data/sqlite_dbs/shopify_t{id}_{conn}.db`) and sets `allow_connector_tools=True`.
   - Test in chat or `"Call Support"`: `"Check order #1001 for alice@northstar.example"` (dual-factor `lookup_order`, 3-strike lockout) and `"Is Trail Backpack in stock?"`.
3. **Browser `"Call Support"` & Dual Handoff (`CloudPulse` & `MedVista`):**
   - Click `"Call Support"` in the widget header: `CloudPulse` uses `GeminiLive` (`16 kHz` PCM + barge-in) and escalates to `/dashboard/voice-support` with live text takeover; `MedVista` enforces `strict_privacy_mode=True` (`CascadedZeroCostVoiceProvider`, never free-tier Gemini Live) and PII-scrubbed `KnowledgeGap` capture.
4. **Optional `$0` Twilio PSTN Testing (`twilio dev-phone`):**
   - Set `TWILIO_VOICE_ENABLED=true` and `TWILIO_AUTH_TOKEN` in `.env`, configure your Twilio number webhook (`POST https://<api>/api/voice/twilio/incoming`), and test `8 kHz μ-law` Media Streams + `<Dial>` forwarding via Twilio CLI `twilio phone-numbers:update` / `dev-phone`.
