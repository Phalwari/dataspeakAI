---
title: "App redesign keeps the original sidebar and page content, theme only"
author: Waliurehman
date: 2026-12-10
branch: chore/sync-main-2026-12-10
cost: { minutes: 227, tokens: 1892425 }
id: l-a62d382f
scope: repo
status: active
src: agent
touches:
  - src/app/components/AuthShell.tsx
  - src/app/components/auth/PasswordInput.tsx
  - src/app/components/auth/auth.css
  - src/app/components/auth/useResendCooldown.ts
  - src/app/pages/EmailVerificationPage.tsx
  - src/app/pages/ForgotPasswordPage.tsx
  - src/app/pages/LoginPage.tsx
  - src/app/pages/SignupPage.tsx
  - src/app/pages/dashboard/EnterpriseIdentityPage.test.tsx
  - src/app/utils/passwordStrength.test.ts
---

## Decided
- The Calm Cosmic app redesign keeps the original six-group sidebar (Workspace, Data Sources, Insights, Quality & Ops, Platform, System) with every page listed, the original header (breadcrumb, Quick jump, org chip, role badge, theme toggle, bell, avatar menu) and every page's existing content. Only colours, fonts, tokens and layout styling change. The user asked for this after seeing a 7-hub sidebar with tab bars.
- In the code: `src/app/components/shell/navigation.ts` (`navigationGroups`, `findBreadcrumb`) feeds the sidebar, breadcrumb and Quick jump palette in `DashboardLayout.tsx`; active item styling is `.nav-item-active` in `src/styles/theme.css`.
- Widget branding precedence is built-in defaults < saved server branding (`/api/widget/config`) < attributes on the embed script tag or `DataSpeakAI.init()`. The old `config.themeColor || serverCfg.themeColor` always kept the default, so saved colour, title and greeting never showed on any site.
- The widget auto-scroll moves only its own message list. `scrollIntoView` also scrolls every scrollable ancestor, including the customer's page and the dashboard `<main>`, on first render.
- The dashboard preview column is 500px wide above 1360px, because the widget switches to its full-screen mobile layout at a viewport of 480px or less; a narrower frame never shows the real desktop panel.
- In the code: `mergeWidgetConfig` in `src/widget/api.ts`, used by `initWidget` in `src/widget/index.ts`; `WidgetApp` re-adopts `initialConfig` on prop change; `.widget-layout` in `src/styles/theme.css`. `PUT /api/chatbot-config` must assign every field it accepts (it was dropping `widget_title` and `sound_enabled`).
- The dashboard preview does not open the chat by itself: opening focuses the widget input, which moves keyboard focus into the sandboxed frame on every page load. A "Try your assistant" callout beside the launcher invites a click instead.
- Widget styling derives every accent from the customer's theme colour via color-mix (tint/lift/shade), with a solid colour declared first as the fallback, because the widget is white-label.
- Go-live status lives on the existing tabs, not in a separate card row; the user found the card row a duplicate of the tabs.
- In the code: `tint`, `lift`, `shade` in `src/widget/styles.ts`; the callout script in the preview srcdoc in `ChatbotWidgetPage.tsx` finds the launcher and positions itself from its rect.
- The user asked for the preview column to go: the real widget now floats in the page's bottom-right corner and closes on a click elsewhere, a page scroll or Esc. It stays a sandboxed srcdoc iframe (no allow-same-origin) that is launcher-sized while closed and grows while open, rather than loading widget.js into the dashboard page, so the widget never shares the logged-in dashboard's origin or storage.
- The dashboard and the frame only exchange postMessage: the srcdoc bridge reports open/closed; the dashboard sends a close request. Messages are accepted only when event.source is the frame's contentWindow.
- In the code: `FloatingWidgetPreview` and `PREVIEW_BRIDGE_SCRIPT` in `src/app/pages/dashboard/FloatingWidgetPreview.tsx`; the preview script tag sets `data-position="bottom-right"`.
- The user wanted to drag the preview launcher and the open chat (by its header) anywhere, with the chat opening into free space. The dashboard owns all geometry (`layoutFor`, `placementFor` in `src/app/pages/dashboard/FloatingWidgetPreview.tsx`) and sends the frame a `layout` message; the srcdoc bridge writes it into the widget's shadow root as a style, so widget.js itself is unchanged.
- Drag positions are absolute screen coordinates (`screenX/screenY`). The frame reports them while the pointer is over it; once a drag starts the dashboard also lays a full-page overlay and tracks the pointer itself. Both give the same answer, so nothing is double counted.
- The user asked to remove the API Keys feature from the frontend and backend (2026-12-11). The dashboard page, its nav item and the secret-key endpoints are gone. `/dashboard/api-keys` redirects to `/dashboard/chatbot` so old links still land somewhere.
- The `X-API-Key` dependency was removed with it because no route ever depended on it: the "external API" it authenticated never existed. Only tests called it.
- The `api_keys` table and `ApiKey` model are kept on purpose. Dropping them needs a data-destroying migration, and platform revoke-keys and tenant resource counts still read legacy rows.
- The widget Position control was removed from the Appearance tab, because the live preview is now dragged anywhere. `position` stays optional on the config so stored values survive. Sites can still set `data-position` on the script tag.
- The user asked to replace the "Everything connects" hub (DATASPEAK orb + six source cards) with the ringed planet scene, and to bring back the pre-redesign Atlas/Forma/Orbit sample-website preview in the widget section (2026-12-11).
- The planet was moved out of the hero, not copied. Copying would show it twice, and in the hero it was half cut off below the fold at 1440x900. The hero now ends at its call-to-action buttons.
- The old preview's "Copy embed template" button was not brought back, because the snippet with its Copy button sits right beside it. Brand pills replace it.
- The user asked for the landing "Your website. Now with answers." section to look exactly like it does on the main-branch landing page (2026-12-11). That layout is:
  - a full-width light band (#edeef1) with dark ink text inside the otherwise dark cosmic page;
  - a centred heading using main's wording;
  - the "01 / MAKE IT YOURS" row, with the Atlas/Forma/Orbit pill switch and the "Edit widget design / Preview on website" toggle;
  - the full-width sample website;
  - the "Copy embed template" footer with the placeholder note.
- This replaces the first port, which had a small preview on the left, the dark snippet block on the right and brand pills under it. The user rejected that in favour of main's layout. This supersedes the earlier note on this branch that the copy-template button was intentionally left out.
- Sizes, colours and spacing come straight from main's LandingPage.css (`lp-widget-*`, `lp-website*`, `lp-embed-footer`), renamed to `lx-wsec`/`lx-wdemo-*`/`lx-site-*`.
- One deliberate difference: the launcher stays visible while the chat is closed. On main it was hidden in installed mode, which left no way to reopen the chat.
- The landing header is a fixed, rounded floating bar. It is narrower at the top of the page and widens and turns frosted after 24px of scroll (`is-scrolled`, set by a passive scroll listener). This copies the EdFleet site header the user pointed to (2026-12-11).
- It is `position: fixed`, not sticky. The header lives inside `.lx-hero`, which has `overflow: hidden` for the starfield canvas, so sticky would stop at the end of the hero. Taking the header out of the hero would break the hero's pointer parallax wrapper.
- The landing page pauses everything off screen: an IntersectionObserver in LandingPage sets data-off on each section (CSS animation-play-state paused, svg.pauseAnimations for SMIL packets), and demo timers stop via useInView. Before this, ~40 infinite animations plus a 40 ms React typewriter ran all over the page, and scroll frames took 33-50 ms on an Intel UHD 620.
- Section reveal is one-shot (data-in set once, CSS transition), not animation-timeline: view(). The scroll-linked reveal with scale re-rasterised whole sections every scroll frame and was the biggest single cost.
- Infinite animations animate only opacity or transform. Glows pulse by fading a pseudo-element that carries the box-shadow; the pulse bar moves with translateX.

## Tried and ruled out
- Seven hub items plus `HubTabs`/`PageHeader` tab bars and rewritten page content (e.g. dropping the Overview donut or subscription card): rejected by the user. Restyle pages by swapping colour utilities for tokens; do not remove cards, sections or copy.
- Tailwind arbitrary breakpoint `min-[1360px]:grid-cols-[...]` on the page grid: the class was not generated, so the layout stayed 7/5. A named CSS rule with a media query is used instead.
- Sending only deltas from the frame and relying on `setPointerCapture` inside the iframe: Chrome stops delivering pointer events to the small frame once the pointer leaves it, so a fast drag moved about 50px and stopped.
- Observing comets and nebulas for off-screen pausing: they move by transform, so one that slides out sideways reads as not intersecting and would freeze there. They are cheap compositor layers once the blur filter is gone, so they keep running.
- Measuring with Playwright mouse.wheel alone: each synthetic wheel event shows a long frame even on fast pages. Compare in-page scrollBy rAF loops and a reduced-motion floor instead; the machine (OneDrive at 100% CPU) makes single runs noisy.

## Watch out
- Landing and auth stay forced-dark (`dark cosmic` root class); the app is light by default with the dark toggle.
- After changing `src/widget/*`, run `npm run build:widget`: the preview and customer sites load the built `public/widget.js` served by the backend, not the source.
- Playwright `addInitScript` also runs inside the sandboxed preview iframe (no `allow-same-origin`), so a bare `localStorage` call there throws SecurityError. Wrap it in try/catch, or it looks like a widget bug.
- `.dark .premium-page [data-state="active"]` matched tab panels as well as tab buttons; keep theme rules for active tabs scoped to `[role="tab"]`.
- Don't put unsaved form state (theme colour, position) in the preview srcdoc's memo deps: the iframe reloads on every keystroke and closes any open chat.
- The open frame must be wider than 480px or the widget switches to its full-screen phone layout; on phones the frame takes the whole viewport on purpose.
- Set `color-scheme: normal` on the iframe: in dark mode a mismatched color scheme makes the browser paint an opaque backdrop behind the transparent frame.
- The frame shrinks only after the panel's close animation (about 280ms), or the closing panel is clipped.
- The frame padding (`PAD`) must contain the panel and launcher shadows; the preview overrides the panel shadow to a tighter one, or a faint clipped rectangle shows around the open chat.
- `/api/keys` is still the router prefix for every widget key route (`/api/keys/widget*`, including preview-session). Removing the secret keys must never take the router or that prefix with it.
- Do not bring back the suspended-tenant check for API keys in AGENTS.md §4.12 unless a real `X-API-Key` route is added again. If one is, it must call `assert_tenant_active()` and `assert_query_quota_available()`.

In the code: backend/routers/api_keys.py (widget routes only now), backend/dependencies.py, backend/schemas.py (ChatbotConfigBase.position optional), backend/routers/chatbot_config.py, src/app/routes.ts (api-keys redirect), src/app/components/shell/navigation.ts, src/app/pages/dashboard/ChatbotWidgetPage.tsx.
- The orbit stage is a fixed 1240px scene placed with top/left offsets and scaled per breakpoint with transform-origin 50% 0. `.lx-orbit-wrap` heights at each breakpoint must be updated by hand when the offset or scale changes. Do not put overflow:hidden on the wrapper: it clips the MYSQL and CSV · EXCEL labels. The page root already clips sideways overflow.
- Screenshots of sections below the hero can come out blank or offset. The `.lx-reveal` scroll-timeline animation is one cause: emulate reduced motion first. Another is a browser zoom other than 100%: take fullPage screenshots with a clip, scaling the coordinates by the page zoom.

In the code: src/app/pages/LandingPage.tsx (ORBIT_STREAMS, ORBIT_TAGS, #connect), src/app/components/landing/WidgetPreview.tsx, src/app/components/landing/landing.css (.lx-orbit-wrap, .lx-site-*).
- Keep the band light even though the rest of the landing page is dark: that is what the user asked for. Do not re-theme it to cosmic tokens.

In the code: src/app/components/landing/WidgetPreview.tsx, src/app/components/landing/landing.css (.lx-wsec, .lx-wdemo-*, .lx-site-*), src/app/pages/LandingPage.tsx (#widget).
- Because the bar is out of flow, the hero copy carries the space it used to take: `.lx-hero-copy` has 200px top padding on desktop and 132px on phones. Every `section[id]` needs `scroll-margin-top` so menu links don't land under the bar.
- Do not put a transform or filter on an ancestor of the header (`.lx`, `.lx-hero`). That would turn `fixed` into "fixed to that ancestor" and the bar would scroll away.

In the code: src/app/pages/LandingPage.tsx (scrolled state, header className), src/app/components/landing/landing.css (.lx-header, .is-scrolled, .is-menu, .lx section[id]).
- In-file: src/app/pages/LandingPage.tsx (off-screen and reveal observers), src/app/components/landing/landing.css (off-screen pause rules, reveal, lx-step::after, lx-planet-wrap::before), src/app/components/landing/useInView.ts.
- A new infinite animation that changes box-shadow, filter, background-position, stroke-dashoffset or left/top repaints every frame; use an opacity or transform layer instead.
