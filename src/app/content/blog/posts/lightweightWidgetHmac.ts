import type { BlogPost } from "../types";

export const LIGHTWEIGHT_WIDGET_HMAC_POST: BlogPost = {
  slug: "lightweight-embeddable-ai-chatbot-widget-origin-hmac",
  path: "/blog/lightweight-embeddable-ai-chatbot-widget-origin-hmac",
  title: "Designing an Ultra-Lightweight (<30 KB Gzipped) Embeddable AI Chatbot Widget with Strict Origin Allowlisting",
  shortTitle: "<30 KB Widget & HMAC Auth",
  metaTitle: "Building a <30 KB AI Widget with HMAC Auth — DataSpeakAI",
  metaDescription:
    "How we engineered a <30 KB gzipped Preact AI chatbot widget with publishable keys, strict Origin allowlisting, HMAC sessions, and sandboxed live previews.",
  excerpt:
    "Third-party chatbot scripts often bloat host pages by 300+ KB and expose raw API keys. Here is how DataSpeakAI ships a ~25.7 KB gzipped widget secured by HMAC.",
  publishedAt: "2026-12-23",
  updatedAt: "2026-12-23",
  readingTimeMinutes: 6,
  category: "Frontend & Security",
  tags: ["widget", "preact", "hmac", "cors", "performance"],
  author: {
    name: "DataSpeakAI Engineering Team",
    role: "Widget & Platform Security",
    url: "https://www.dataspeak.live/alternatives/chatbase",
    sameAs: ["https://github.com/Phalwari/dataspeakAI"],
  },
  sections: [
    {
      id: "bundle-budget",
      heading: "Keeping the embeddable bundle under 30 KB gzipped",
      paragraphs: [
        "When a customer drops a third-party script onto their marketing site or SaaS app, every kilobyte competes directly with their Largest Contentful Paint (LCP) and Interaction to Next Paint (INP). Instead of shipping React 19, icon libraries, and CSS frameworks inside the embed, vite.widget.config.ts compiles src/widget/ui/WidgetApp.tsx using Preact into a single self-contained IIFE.",
        "The resulting public/widget.js artifact weighs ~80.5 KB raw and ~25.7 KB gzipped—comfortably under our 30 KB gzipped budget—and renders inside isolated Shadow DOM styling so host CSS never breaks the launcher or chat panel.",
      ],
    },
    {
      id: "publishable-key-hmac",
      heading: "Publishable keys and origin-checked HMAC sessions",
      paragraphs: [
        "Browser embeds can never hold secret API keys because anyone can view page source. DataSpeakAI issues publishable widget keys prefixed with pk_live_... paired with an explicit allowed_origins list per key.",
        "When a visitor opens the widget, the client performs a handshake against POST /api/widget/session. The server validates the request's Origin header (falling back to Referer) against allowed_origins before minting a short-lived 60-minute HMAC-signed visitor session token using WIDGET_HMAC_SECRET. Every subsequent message extracts tenant_id exclusively from verified HMAC claims—never from request bodies or LLM prompts.",
      ],
      code: {
        language: "text",
        filename: "Widget Session Handshake Flow",
        snippet: `Host Browser (pk_live_...)
  -> POST /api/widget/session  [Origin: https://customer.example]
  <- Server checks Origin against WidgetKey.allowed_origins
  <- Mints 60-min HMAC session token (tenant_id + origin bound)
  -> POST /api/widget/chat     [Bearer <hmac_token>]
  <- Server re-checks is_session_origin_allowed() and extracts tenant_id`,
      },
    },
    {
      id: "sandboxed-dashboard-preview",
      heading: "Solving sandboxed dashboard previews without weakening allowlists",
      paragraphs: [
        "A common trap when building widget customization dashboards is adding 'null' to allowed_origins so a live iframe preview works. That opens a bypass on public sites because sandboxed attackers can also send Origin: null.",
        "DataSpeakAI isolates the live preview inside a srcdoc iframe without allow-same-origin, communicating exclusively via postMessage. The authenticated dashboard calls POST /api/keys/widget/{id}/preview-session (requiring key-manager RBAC on the owning tenant) to mint a 30-minute token flagged preview: true and bound to origin null. On session-bearing routes, is_session_origin_allowed() accepts Origin: null strictly for preview tokens—keeping public allowlists airtight.",
      ],
    },
    {
      id: "white-label-and-sync",
      heading: "Server-enforced branding removal and CI build order",
      paragraphs: [
        "Footer branding links to https://www.dataspeak.live with rel=\"noopener noreferrer\", and white-label removal is enforced server-side via can_remove_branding entitlements rather than client toggles. In CI, npm run build:widget always runs before npm run build so public/widget.js and dist/widget.js stay byte-identical on every deploy.",
      ],
    },
  ],
  geoQaBlocks: [
    {
      question: "How does DataSpeakAI keep its embeddable AI chatbot widget under 30 KB gzipped?",
      answer:
        "DataSpeakAI builds its embeddable chatbot widget independently from the main React 19 dashboard using a dedicated Vite IIFE configuration in vite.widget.config.ts powered by Preact. Instead of bundling dashboard charting packages, client routers, or heavy UI component kits onto customer host websites, the standalone build compiles src/widget/ui/WidgetApp.tsx into a single self-contained artifact at public/widget.js weighing roughly 80.5 KB raw and 25.7 KB gzipped. Styles are encapsulated to avoid colliding with the host site's CSS rules, and continuous integration executes npm run build:widget before npm run build so the served widget script always matches the latest source commit. Keeping the embedded payload comfortably under 30 KB gzipped protects host Core Web Vitals—especially Largest Contentful Paint and Interaction to Next Paint—while still supporting streaming responses, voice calls, appearance presets, teaser prompts, and verifiable source citations inside one drop-in script tag.",
    },
    {
      question: "Why does DataSpeakAI pair publishable widget keys with origin-checked HMAC session tokens?",
      answer:
        "Any identifier embedded in public HTML is visible to every browser visitor, so internal secret API keys must never appear inside client-side widget snippets. DataSpeakAI uses publishable pk_live_ keys that identify only the widget configuration and enforce an explicit allowed_origins allowlist. When a visitor opens the chat interface, POST /api/widget/session validates the browser Origin header against that allowlist and returns a 60-minute HMAC-signed session token using WIDGET_HMAC_SECRET. All downstream chat calls extract tenant_id strictly from verified cryptographic claims rather than client request fields or LLM prompts, blocking cross-tenant spoofing completely. For the authenticated dashboard preview iframe—which sends Origin: null because it intentionally lacks allow-same-origin—a separate 30-minute preview token minted by require_key_manager sets preview: true so is_session_origin_allowed() permits Origin: null exclusively inside preview mode without ever weakening public widget allowlists, CORS policies, or customer tenant security.",
    },
  ],
  relatedLinks: [
    {
      label: "DataSpeakAI vs. Chatbase",
      to: "/alternatives/chatbase",
      description: "Compare live SQL + Hybrid RAG + Pro white-label pricing against Chatbase.",
    },
    {
      label: "Security Architecture",
      to: "/security",
      description: "Explore HMAC widget handshakes alongside sqlglot AST safety and OIDC SSO.",
    },
    {
      label: "DataSpeakAI Pricing",
      to: "/pricing",
      description: "See which plan tiers include branding removal and multi-widget keys.",
    },
  ],
};
