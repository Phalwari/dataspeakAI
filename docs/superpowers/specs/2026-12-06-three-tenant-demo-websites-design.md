# Three Tenant Demo Websites — Design Specification

**Date:** 2026-12-06
**Status:** Approved
**Scope:** `demo-sites/cloudpulse`, `demo-sites/northstar`, `demo-sites/medvista`, `docs/setup/DEMO_TENANT_WEBSITES.md`

---

## 1. Intent & Goals

Provide three authentic, distinct external customer websites representing the three production-seeded DataSpeakAI enterprise tenants so the team can demonstrate the embeddable DataSpeakAI chatbot widget (`widget.js`) live on real external origins:

1. **CloudPulse B2B SaaS** (`cloudpulse.io`, San Francisco) — Widget key `pk_live_cloudpulse` (`allow_sql=True`, PostgreSQL billing + MongoDB telemetry + RAG docs).
2. **NorthStar Commerce** (`northstar.io`, Seattle) — Widget key `pk_live_northstar` (`allow_sql=True`, MySQL operations + RAG freight/returns docs).
3. **MedVista Clinical Group** (`medvista.io`, Boston) — Widget key `pk_live_medvista` (`allow_sql=False`, RAG-only patient portal & HIPAA privacy guardrails).

### Constraints
- **Zero backend changes:** `DecoupledCORSMiddleware` in `backend/main.py` already permits cross-origin widget traffic (`/widget.js`, `/api/widget/*`, `/api/chat/widget`). Each deployed Vercel origin simply needs to be added to the corresponding tenant's `WidgetKey.allowed_origins` list in the DataSpeakAI dashboard (or `DEMO_WIDGET_ORIGINS`).
- **Strict widget attribute contract:** `src/widget/index.ts` reads `data-key`, `data-api`, `data-theme`, `data-title`, `data-welcome`, and `data-position`.
- **Non-goals:** No backend code or seeder modifications, no Lightsail redeploy, no real checkout/auth/appointment submission backends.
- **Anti-goals:** Sites must not look like identical clones with swapped logos; demo helper UI must never intrude on the authentic customer experience.

---

## 2. Approaches Considered

| Approach | Summary | Trade-offs | Decision |
|---|---|---|---|
| **Approach A (Selected)** | Three completely self-contained Vite + React + Tailwind v4 projects under `demo-sites/<tenant>/` | Minor duplication of widget loader & demo drawer (~120 lines per site) in exchange for zero-friction Vercel Root Directory deploys | **Selected** |
| **Approach B** | Shared `demo-sites/shared/` module imported by 3 Vite apps | DRYer helper code, but requires Vercel "Include files outside root directory" and extra Vite/Tailwind path config across all 3 projects | Rejected |

---

## 3. Per-Tenant Brand Worlds (Impeccable-Audited)

### 3.1 CloudPulse B2B SaaS (`demo-sites/cloudpulse`, Dev Port `5174`)
- **Cultural World:** Committed Daylight Engineering — Swiss technical manuals & daylight FinOps/SRE precision. Avoids dark-mode neon SaaS clichés.
- **Palette & Typography:** Ground `#F7F8FA`, crisp `#FFFFFF` surfaces, 1px structural hairlines `#DCE1EA`, committed Cobalt Blueprint (`#1438B8`) SLA governance band, Signal Vermilion (`#D94826`) strictly for SLA breach/incident telemetry. Fonts: `Bricolage Grotesque` (display), `Public Sans` (body), `JetBrains Mono` (`tabular-nums`).
- **First Viewport & Signature Interactions:** Split thesis pairing CloudPulse's billing/SLA value prop with an interactive **Billing & SLA Telemetry Inspector** (org tier filter, SVG telemetry chart, working **Export CSV** download matching `Public_Product_FAQ.md`), followed by a Monthly/Annual plan comparator (**Starter**, **Growth Pro**, **Enterprise Gold** with 24/7 incident response) and SOC 2 / ASC 606 compliance ledger.
- **Widget:** `pk_live_cloudpulse`, `data-theme="#1438B8"`.

### 3.2 NorthStar Commerce (`demo-sites/northstar`, Dev Port `5175`)
- **Cultural World:** Pacific Northwest Outfitter & Freight Manifest — Seattle technical outfitters and maritime cargo waybills. Avoids warm-cream + serif + terracotta clichés.
- **Palette & Typography:** Overcast stone `#EEF0EC`, crisp `#FFFFFF` cards, Deep Pacific Pine (`#123524`) owning header, merchandising hero, and footer, International Freight Orange (`#E85D04`) strictly for shipping cutoffs, FedEx AMER badges, and primary bag actions. Fonts: `Barlow Condensed` (display), `Source Sans 3` (body), `Fira Code` (SKU & tracking codes).
- **First Viewport & Signature Interactions:** Full-bleed Pacific Pine merchandising hero with bespoke SVG technical gear plates and SKU codes, interactive category-filterable product catalog + slide-over Shopping Bag drawer (quantity controls, subtotal, AMER FedEx 2–4 business day delivery estimate), and a waybill-style Freight & 30-Day Unopened Returns Matrix (`Public_Shipping_Returns_FAQ.md`).
- **Widget:** `pk_live_northstar`, `data-theme="#123524"`.

### 3.3 MedVista Clinical Group (`demo-sites/medvista`, Dev Port `5176`)
- **Cultural World:** New England Academic-Corridor Clinic — Longwood Medical Area institutional wayfinding. Avoids generic hospital teal clichés.
- **Palette & Typography:** Warm Limestone `#F5F3EE`, `#FFFFFF` clinical cards, Boston Navy (`#162B49`) owning header and HIPAA assurance band, Botanical Sage (`#2E6F5E`) for open-clinic status and patient actions, Warm Ochre (`#B8863B`) dividers. Fonts: `Source Serif 4` (headings), `Source Sans 3` (WCAG AAA patient readability).
- **First Viewport & Signature Interactions:** Patient Wayfinding Split with immediate portal/hours pathways and a live Boston Central (`250 Longwood Ave, Boston, MA`) & Cambridge Clinic Board (Mon–Fri, 8:00 AM–6:00 PM), interactive Clinic & Specialty Directory, 24-hour fee-free Patient Portal Rescheduling checklist (`Patient_Portal_Appointment_FAQ.md`), and a Boston Navy HIPAA Minimum-Necessary Privacy Band framing why the public assistant is RAG-only (`allow_sql=False`).
- **Widget:** `pk_live_medvista`, `data-theme="#162B49"`.

---

## 4. Shared Demo & Widget Architecture

- **`useDataSpeakWidget` hook:** Idempotently injects `<script id="dataspeak-widget-loader">` (React StrictMode-safe, not removed on dev cleanup), reading `VITE_DATASPEAK_API_BASE` and `VITE_DATASPEAK_WIDGET_KEY` with runtime `?api=...&key=...` query overrides.
- **`DemoGuideDrawer`:** Discreet bottom-left `Demo Guide` pill (`Alt+D` shortcut, auto-opened with `?demo=1`) surfacing active API/key state, capability badge, and copy-to-clipboard test prompts grounded in each tenant's seeded corpus and guardrails.

---

## 5. Verification Criteria

1. `npm install` and `npm run build` succeed with zero TypeScript or Vite errors in all 3 `demo-sites/*` projects.
2. `impeccable detect` runs cleanly against `demo-sites/*/src` with mechanical issues resolved.
3. Visual and interactive verification at desktop (`1440px`) and mobile (`390px`) viewports confirms zero console errors, proper `<script id="dataspeak-widget-loader">` injection, and working interactive controls on all 3 sites.
4. `trail check` passes cleanly.
