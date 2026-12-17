# Phase UX-2 — Hardware-Accelerated 3D Architectural Landing Showcase

**Date:** 2026-12-17  
**Pathway Reference:** [UI/UX Design Audit & 3D Architectural Enhancement Pathway — §6](../../ui_ux_design_enhancement_pathway.md#6-release-ux2--phase-ux-2--hardware-accelerated-3d-architectural-landing-showcase)  
**Mode:** Persuade (`LandingPage.tsx`) — Interactive 3D Architectural Showcase

---

## 1. Intent & Why

Elevate `src/app/pages/LandingPage.tsx` from flat 2D canvas/SVG visuals and legacy Calm Cosmic `#3DF5FF`/`#9D5CFF` accents to a hardware-accelerated **Interactive 3D Architectural Showcase** aligned with the **Precision Data Instrument** system (`IBM Plex Sans` + `JetBrains Mono`, metallic slate + mineral teal), while eliminating the final 3 `impeccable detect` findings in `src/app/components/landing/landing.css` (`overused-font`, `gradient-text`, `codex-grid-background`).

## 2. Goals, Non-Goals & Invariants

### Goals
- Four choreographed 3D scenes under `src/app/components/landing3d/`:
  1. `HeroDataLattice3D.tsx` — lazy-loaded Three.js relational schema lattice & crystalline core behind the instant-LCP `<h1>`.
  2. `ProductStage3D.tsx` — scroll-linked `perspective(1400px)` workspace stage with separated Z-layers (`translateZ`: verified SQL query, Dual-Grounding RAG citation, live KPI telemetry).
  3. `ArchitectureStack3D.tsx` + `TiltFeatureCard3D.tsx` — 3-plane isometric hybrid engine stack + 6 GPU-composited pointer-tilt feature cards.
  4. `ConnectorOrbit3D.tsx` — depth-sorted 3D orbital rings & data streams for `#connect` with responsive source-tag layout across desktop and mobile.
- `0 KB` of `three` in `/` entry `index-*.js` and `/dashboard/*` or `/platform/*` chunks.
- `0` `impeccable detect` findings across `src/app`.
- Full resilience: `VITE_LANDING_3D_ENABLED`, `prefers-reduced-motion: reduce`, user Pause/Resume (`stopMotion`), `IntersectionObserver` `data-off="true"` offscreen rAF pause, `dpr <= 2`, WebGL context-loss/dispose, and jsdom `getContext === null` static fallback.

### Non-Goals & Preserved Invariants
- Zero backend, FastAPI, SQLAlchemy, or Alembic changes.
- Preserve instant-LCP `<h1>` (`"Your data."` + `"Beyond limits."`) with zero `lx-rise` or `animationDelay` on `<h1>` spans, and `.lx-glow-word` on `"Beyond"` and `"limits."` (`LandingPage.hero.test.tsx`).
- Preserve fixed floating `.lx-header` (no `transform` or `filter` on `.lx` or `.lx-hero` ancestors).
- Preserve `#widget` `#edeef1` light band (`WidgetPreview.tsx` Atlas/Forma/Orbit), pausing auto-rotation on user interaction.
- Preserve `"libc"` entries in `package-lock.json` when adding `three` and `@types/three`.

## 3. Approaches Considered

1. **Lazy-loaded Three.js (`React.lazy` on `/` only) + `motion/react` scroll/pointer 3D transforms (Selected):** Real-time WebGL relational lattice in the hero combined with lightweight GPU-composited CSS 3D / `motion/react` scenes below the fold. Guarantees `0 KB` Three.js in dashboard bundles and avoids multiple WebGL contexts.
2. **Pure CSS 3D only (Rejected):** Cannot render a real-time 3D relational schema lattice with instanced edge pulses and damped camera parallax.
3. **Eager Three.js / multiple WebGL canvases (Rejected):** Leaks Three.js into the root entry bundle and risks WebGL context exhaustion on mobile devices.

## 4. Verification Gates

- `impeccable.cmd detect --json src/app` → `[]` (`0` findings)
- `npm.cmd run typecheck` → `0` errors
- `npx.cmd vitest run src/app/pages/LandingPage.hero.test.tsx src/app/pages/LandingPage.3d.test.tsx` → 100% pass
- `npm.cmd test` → all Vitest suites green
- `npm.cmd run build` → `0` errors; `dist/assets/` confirms `three` is isolated in its own async chunk and absent from dashboard/entry chunks
- `trail.cmd check` → clean
