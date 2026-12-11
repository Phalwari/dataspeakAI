import type { WidgetAppearance } from './appearance';
import { defaultAppearance, fontStack } from './appearance';

// Dark-mode neutrals; the brand colors (primary, header, user bubble, launcher) stay as set.
const DARK = {
  background: '#0f172a',
  bot_bubble: '#1e293b',
  bot_text: '#e2e8f0',
  input_bg: '#111c33',
  border: '#334155',
};

function darkVars(): string {
  return `
  --ds-bg: ${DARK.background};
  --ds-bot-bubble: ${DARK.bot_bubble};
  --ds-bot-text: ${DARK.bot_text};
  --ds-input-bg: ${DARK.input_bg};
  --ds-border: ${DARK.border};`;
}

/** CSS custom properties for a (normalized) appearance, declared on :host. */
export function buildAppearanceVars(a: WidgetAppearance): string {
  const c = a.colors;
  const s = a.shape;
  const compact = s.density === 'compact';
  const panelShadow =
    s.shadow === 'none'
      ? 'none'
      : s.shadow === 'strong'
        ? '0 40px 90px rgba(15, 23, 42, 0.38), 0 10px 24px rgba(15, 23, 42, 0.16), 0 0 0 1px rgba(15, 23, 42, 0.08)'
        : '0 28px 70px rgba(15, 23, 42, 0.24), 0 6px 18px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(15, 23, 42, 0.06)';
  const launcherRadius =
    s.launcher_shape === 'circle' || s.launcher_shape === 'pill'
      ? '999px'
      : s.launcher_shape === 'rounded'
        ? `${Math.round(s.launcher_size * 0.3)}px`
        : '8px';
  const side = s.position === 'bottom-left' ? 'left' : 'right';

  return `
:host {
  --ds-primary: ${c.primary};
  --ds-header-bg: ${c.header_bg};
  --ds-header-text: ${c.header_text};
  --ds-bg: ${c.background};
  --ds-bot-bubble: ${c.bot_bubble};
  --ds-bot-text: ${c.bot_text};
  --ds-user-bubble: ${c.user_bubble};
  --ds-user-text: ${c.user_text};
  --ds-input-bg: ${c.input_bg};
  --ds-border: ${c.border};
  --ds-launcher-bg: ${c.launcher_bg};
  --ds-launcher-icon: ${c.launcher_icon};
  --ds-font: ${fontStack(a.typography.font)};
  --ds-font-size: ${a.typography.base_size}px;
  --ds-heading-weight: ${a.typography.heading_weight};
  --ds-radius-panel: ${s.panel_radius}px;
  --ds-radius-bubble: ${s.bubble_radius}px;
  --ds-panel-w: ${s.panel_width}px;
  --ds-panel-h: ${s.panel_height}px;
  --ds-launcher-size: ${s.launcher_size}px;
  --ds-launcher-radius: ${launcherRadius};
  --ds-offset-x: ${s.offset_x}px;
  --ds-offset-y: ${s.offset_y}px;
  --ds-panel-shadow: ${panelShadow};
  --ds-msg-pad: ${compact ? '12px 12px' : '18px 16px'};
  --ds-msg-gap: ${compact ? '8px' : '12px'};
  --ds-bubble-pad: ${compact ? '8px 12px' : '11px 14px'};
  --ds-side: ${side};
}
${a.mode === 'dark' ? `:host {${darkVars()}\n}` : ''}
${a.mode === 'auto' ? `@media (prefers-color-scheme: dark) {\n  :host {${darkVars()}\n  }\n}` : ''}
`;
}

function headerCss(a: WidgetAppearance): string {
  if (a.shape.header_style === 'minimal') {
    return `
.dataspeak-header {
  background: var(--ds-bg);
  color: var(--ds-bot-text);
  border-bottom: 1px solid var(--ds-border);
}
.dataspeak-icon-btn { color: var(--ds-bot-text); }
.dataspeak-icon-btn:hover { background-color: color-mix(in srgb, var(--ds-bot-text) 8%, transparent); }
.dataspeak-icon-btn:focus-visible { outline-color: var(--ds-primary); }
.dataspeak-avatar {
  background: color-mix(in srgb, var(--ds-primary) 14%, transparent);
  color: var(--ds-primary);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ds-primary) 30%, transparent);
}`;
  }
  if (a.shape.header_style === 'solid') {
    return `
.dataspeak-header { background: var(--ds-header-bg); }
.dataspeak-launcher, .dataspeak-send-btn, .dataspeak-msg-row.user .dataspeak-bubble { background-image: none !important; }`;
  }
  return '';
}

function launcherCss(a: WidgetAppearance): string {
  if (a.shape.launcher_shape !== 'pill') return '';
  return `
.dataspeak-launcher {
  width: auto;
  min-width: var(--ds-launcher-size);
  padding: 0 20px 0 16px;
  gap: 8px;
}
.dataspeak-launcher-label {
  display: inline;
  font-weight: 600;
  font-size: calc(var(--ds-font-size) + 0.5px);
  white-space: nowrap;
}`;
}

function glassCss(a: WidgetAppearance): string {
  if (a.shape.panel_style !== 'glass') return '';
  // Solid fallback stays in place where backdrop-filter is unsupported.
  return `
@supports ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .dataspeak-panel {
    background: color-mix(in srgb, var(--ds-bg) 74%, transparent);
    -webkit-backdrop-filter: blur(18px) saturate(1.4);
    backdrop-filter: blur(18px) saturate(1.4);
    border: 1px solid color-mix(in srgb, #ffffff 45%, transparent);
  }
  .dataspeak-messages { background-color: transparent; }
  .dataspeak-footer { background: color-mix(in srgb, var(--ds-bg) 55%, transparent); }
}`;
}

const MOBILE_QUERY = '(max-width: 480px)';

/**
 * Small-screen layout. The dashboard preview iframe is narrower than the breakpoint,
 * so it always gets the "fill the frame" rule and never the visitor's mobile options.
 */
function mobileCss(a: WidgetAppearance, preview: boolean, posCss: string): string {
  const fill = `
  .dataspeak-panel {
    top: 0 !important;
    bottom: 0 !important;
    left: 0 !important;
    right: 0 !important;
    width: 100vw !important;
    height: 100dvh !important;
    max-width: 100vw !important;
    max-height: 100dvh !important;
    border-radius: 0 !important;
    border: none !important;
  }
  .dataspeak-launcher {
    ${posCss}
  }`;
  if (preview) return `\n@media ${MOBILE_QUERY} {${fill}\n}`;

  const b = a.behavior;
  const layout = b.mobile_fullscreen
    ? `${fill}
  .dataspeak-header { padding-top: calc(16px + env(safe-area-inset-top, 0px)); }
  .dataspeak-footer { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }`
    : `
  .dataspeak-panel {
    top: auto !important;
    bottom: 0 !important;
    left: 0 !important;
    right: 0 !important;
    width: 100vw !important;
    max-width: 100vw !important;
    height: min(85dvh, var(--ds-panel-h)) !important;
    max-height: 85dvh !important;
    border-radius: var(--ds-radius-panel) var(--ds-radius-panel) 0 0 !important;
  }
  .dataspeak-footer { padding-bottom: calc(10px + env(safe-area-inset-bottom, 0px)); }`;
  return `
@media ${MOBILE_QUERY} {${layout}
  .dataspeak-launcher, .dataspeak-teaser {
    margin-bottom: env(safe-area-inset-bottom, 0px);
  }${b.hide_on_mobile ? `
  .dataspeak-container { display: none !important; }` : ''}
}`;
}

export interface WidgetStyleOptions {
  /** The sandboxed dashboard preview (data-preview-session). */
  preview?: boolean;
}

export function getWidgetStyles(
  appearance: WidgetAppearance = defaultAppearance(),
  options: WidgetStyleOptions = {},
): string {
  const isLeft = appearance.shape.position === "bottom-left";
  const posCss = isLeft
    ? "bottom: var(--ds-offset-y); left: var(--ds-offset-x);"
    : "bottom: var(--ds-offset-y); right: var(--ds-offset-x);";

  const panelPosCss = isLeft
    ? "bottom: calc(var(--ds-offset-y) + var(--ds-launcher-size) + 12px); left: var(--ds-offset-x);"
    : "bottom: calc(var(--ds-offset-y) + var(--ds-launcher-size) + 12px); right: var(--ds-offset-x);";

  // Brand shades derived in CSS. Browsers without color-mix keep the
  // solid background-color declared before each gradient.
  const tint = (pct: number) => `color-mix(in srgb, var(--ds-primary) ${pct}%, transparent)`;
  const lift = (v: string) => `color-mix(in srgb, var(${v}) 82%, #ffffff)`;
  const shade = (v: string) => `color-mix(in srgb, var(${v}) 78%, #000000)`;

  return buildAppearanceVars(appearance) + `
:host {
  all: initial;
  position: fixed;
  visibility: visible !important;
  z-index: 2147483647;
  font-family: var(--ds-font);
  font-size: var(--ds-font-size);
  line-height: 1.5;
  letter-spacing: normal;
  text-align: left;
  color: var(--ds-bot-text);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.dataspeak-container {
  visibility: visible !important;
}

.dataspeak-container.dataspeak-hidden {
  display: none !important;
}

*, *::before, *::after {
  box-sizing: border-box !important;
  margin: 0;
  padding: 0;
  font-family: inherit;
}

@media (prefers-reduced-motion: reduce) {
  .dataspeak-launcher:hover {
    transform: none;
  }
  .dataspeak-typing-dot,
  .dataspeak-dot,
  .dataspeak-msg-row,
  .dataspeak-launcher::after {
    animation: none !important;
  }
  .dataspeak-panel {
    transition: opacity 0.15s ease !important;
  }
  .dataspeak-window {
    transition: opacity 0.15s ease !important;
  }
}

.dataspeak-launcher {
  position: fixed;
  ${posCss}
  width: var(--ds-launcher-size);
  height: var(--ds-launcher-size);
  border-radius: var(--ds-launcher-radius);
  background-color: var(--ds-launcher-bg);
  background-image: linear-gradient(140deg, ${lift('--ds-launcher-bg')} 0%, var(--ds-launcher-bg) 45%, ${shade('--ds-launcher-bg')} 100%);
  color: var(--ds-launcher-icon);
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 10px 28px ${tint(42)}, 0 2px 6px rgba(15, 23, 42, 0.18), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  transition: transform 0.25s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.25s ease;
  z-index: 2147483647;
  outline: none;
}

/* A soft attention ring, three pulses only. */
.dataspeak-launcher::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  box-shadow: 0 0 0 0 ${tint(45)};
  animation: dataspeak-ring 2.4s ease-out 0.8s 3;
  pointer-events: none;
}

@keyframes dataspeak-ring {
  0% { box-shadow: 0 0 0 0 ${tint(45)}; }
  80%, 100% { box-shadow: 0 0 0 16px ${tint(0)}; }
}

.dataspeak-launcher:hover {
  transform: translateY(-2px) scale(1.04);
  box-shadow: 0 14px 34px ${tint(50)}, 0 3px 8px rgba(15, 23, 42, 0.2), inset 0 1px 0 rgba(255, 255, 255, 0.3);
}

.dataspeak-launcher:focus-visible {
  outline: 3px solid ${tint(45)};
  outline-offset: 3px;
}

.dataspeak-launcher-label {
  display: none;
}

.dataspeak-launcher-logo {
  width: 62%;
  height: 62%;
  object-fit: contain;
  border-radius: 6px;
}

.dataspeak-launcher svg {
  width: calc(var(--ds-launcher-size) * 0.45);
  height: calc(var(--ds-launcher-size) * 0.45);
  fill: currentColor;
  transition: transform 0.25s ease;
}

.dataspeak-panel {
  position: fixed;
  ${panelPosCss}
  width: var(--ds-panel-w);
  max-width: calc(100vw - 32px);
  height: var(--ds-panel-h);
  max-height: calc(100dvh - var(--ds-offset-y) - var(--ds-launcher-size) - 24px);
  background: var(--ds-bg);
  border-radius: var(--ds-radius-panel);
  box-shadow: var(--ds-panel-shadow);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  z-index: 2147483647;
  opacity: 0;
  visibility: hidden;
  transform: translateY(18px) scale(0.96);
  transform-origin: ${isLeft ? "bottom left" : "bottom right"};
  pointer-events: none;
  transition: opacity 0.24s ease, transform 0.32s cubic-bezier(0.16, 1, 0.3, 1), visibility 0.24s;
}

.dataspeak-panel.open {
  opacity: 1;
  visibility: visible;
  transform: translateY(0) scale(1);
  pointer-events: auto;
}

${mobileCss(appearance, Boolean(options.preview), posCss)}

.dataspeak-teaser {
  position: fixed;
  ${panelPosCss}
  max-width: min(280px, calc(100vw - 2 * var(--ds-offset-x)));
  display: flex;
  align-items: flex-start;
  gap: 4px;
  background: var(--ds-bg);
  color: var(--ds-bot-text);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble);
  box-shadow: 0 14px 36px rgba(15, 23, 42, 0.18), 0 2px 6px rgba(15, 23, 42, 0.08);
  z-index: 2147483646;
  transform-origin: ${isLeft ? "bottom left" : "bottom right"};
  animation: dataspeak-teaser-in 0.35s cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes dataspeak-teaser-in {
  from { opacity: 0; transform: translateY(10px) scale(0.96); }
  to { opacity: 1; transform: translateY(0) scale(1); }
}

.dataspeak-teaser-body {
  font: inherit;
  font-size: var(--ds-font-size);
  line-height: 1.45;
  text-align: left;
  color: inherit;
  background: transparent;
  border: none;
  cursor: pointer;
  padding: 12px 0 12px 14px;
  flex: 1;
  min-width: 0;
  word-break: break-word;
}

.dataspeak-teaser-body:focus-visible,
.dataspeak-teaser-close:focus-visible {
  outline: 2px solid var(--ds-primary);
  outline-offset: 2px;
  border-radius: 6px;
}

.dataspeak-teaser-close {
  background: transparent;
  border: none;
  color: inherit;
  opacity: 0.55;
  cursor: pointer;
  width: 26px;
  height: 26px;
  margin: 6px 6px 0 0;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.dataspeak-teaser-close:hover { opacity: 0.9; background: color-mix(in srgb, var(--ds-bot-text) 8%, transparent); }

@media (prefers-reduced-motion: reduce) {
  .dataspeak-teaser { animation: none; }
}

.dataspeak-header {
  position: relative;
  padding: 16px 14px 16px 16px;
  background-color: var(--ds-header-bg);
  background-image:
    radial-gradient(120% 160% at 100% 0%, rgba(255, 255, 255, 0.24), rgba(255, 255, 255, 0) 55%),
    linear-gradient(135deg, ${lift('--ds-header-bg')} 0%, var(--ds-header-bg) 50%, ${shade('--ds-header-bg')} 100%);
  color: var(--ds-header-text);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}

.dataspeak-header-left {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.dataspeak-avatar {
  width: 38px;
  height: 38px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.2);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.35), 0 4px 10px rgba(15, 23, 42, 0.12);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.02em;
  flex-shrink: 0;
  overflow: hidden;
}

.dataspeak-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.dataspeak-avatar img.contain {
  object-fit: contain;
  padding: 5px;
  background: #ffffff;
}

.dataspeak-header-title {
  font-weight: var(--ds-heading-weight);
  font-size: calc(var(--ds-font-size) + 1.5px);
  line-height: 1.25;
  letter-spacing: -0.01em;
}

.dataspeak-header-status {
  font-size: 11.5px;
  opacity: 0.92;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
}

.dataspeak-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 4px;
  background-color: #34d399;
  box-shadow: 0 0 0 3px rgba(52, 211, 153, 0.28);
}

.dataspeak-header-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.dataspeak-icon-btn {
  background: transparent;
  border: none;
  color: var(--ds-header-text);
  cursor: pointer;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0.9;
  transition: opacity 0.15s, background-color 0.15s;
}

.dataspeak-icon-btn:hover {
  opacity: 1;
  background-color: rgba(255, 255, 255, 0.18);
}

.dataspeak-icon-btn:focus-visible {
  outline: 2px solid rgba(255, 255, 255, 0.85);
  outline-offset: 1px;
}

.dataspeak-messages {
  flex: 1;
  overflow-y: auto;
  padding: var(--ds-msg-pad);
  display: flex;
  flex-direction: column;
  gap: var(--ds-msg-gap);
  background-color: var(--ds-bg);
  background-color: color-mix(in srgb, var(--ds-bg) 96%, var(--ds-bot-text) 4%);
  background-image: linear-gradient(180deg, ${tint(7)} 0%, transparent 140px);
  scrollbar-width: thin;
  scrollbar-color: rgba(15, 23, 42, 0.18) transparent;
}

.dataspeak-msg-row {
  display: flex;
  flex-direction: column;
  max-width: 86%;
  animation: dataspeak-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both;
}

@keyframes dataspeak-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}

.dataspeak-msg-row.user {
  align-self: flex-end;
  align-items: flex-end;
}

.dataspeak-msg-row.assistant {
  align-self: flex-start;
  align-items: flex-start;
}

.dataspeak-bubble {
  padding: var(--ds-bubble-pad);
  font-size: var(--ds-font-size);
  line-height: 1.55;
  word-break: break-word;
}

.dataspeak-msg-row.user .dataspeak-bubble {
  background-color: var(--ds-user-bubble);
  background-image: linear-gradient(135deg, ${lift('--ds-user-bubble')} 0%, var(--ds-user-bubble) 55%, ${shade('--ds-user-bubble')} 100%);
  color: var(--ds-user-text);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble)) var(--ds-radius-bubble);
  box-shadow: 0 6px 16px color-mix(in srgb, var(--ds-user-bubble) 26%, transparent);
}

.dataspeak-msg-row.assistant .dataspeak-bubble {
  background-color: var(--ds-bot-bubble);
  color: var(--ds-bot-text);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble));
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.05);
}

.dataspeak-sources {
  margin-top: 7px;
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.dataspeak-source-badge {
  font-size: 11px;
  background: #eef2ff;
  background: color-mix(in srgb, var(--ds-primary) 9%, var(--ds-bg));
  color: #3730a3;
  color: color-mix(in srgb, var(--ds-primary) 70%, var(--ds-bot-text));
  border: 1px solid ${tint(22)};
  padding: 3px 9px;
  border-radius: 999px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.dataspeak-source-badge.unverified {
  background: #fffbeb;
  color: #b45309;
  border: 1px solid #fde68a;
}

.dataspeak-typing {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 13px 16px;
  background: var(--ds-bot-bubble);
  border: 1px solid var(--ds-border);
  border-radius: var(--ds-radius-bubble) var(--ds-radius-bubble) var(--ds-radius-bubble) min(6px, var(--ds-radius-bubble));
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 6px 16px rgba(15, 23, 42, 0.05);
  width: fit-content;
}

.dataspeak-dot {
  width: 7px;
  height: 7px;
  border-radius: 4px;
  background-color: var(--ds-primary);
  opacity: 0.55;
  animation: dataspeak-bounce 1.4s infinite ease-in-out both;
}

.dataspeak-dot:nth-child(1) { animation-delay: -0.32s; }
.dataspeak-dot:nth-child(2) { animation-delay: -0.16s; }

@keyframes dataspeak-bounce {
  0%, 80%, 100% { transform: scale(0.5); opacity: 0.35; }
  40% { transform: scale(1); opacity: 0.9; }
}

.dataspeak-error-banner {
  margin: 8px 16px;
  padding: 8px 12px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
  border-radius: 10px;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.dataspeak-footer {
  padding: 12px 14px 10px;
  background: var(--ds-bg);
  border-top: 1px solid var(--ds-border);
  flex-shrink: 0;
}

.dataspeak-input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}

.dataspeak-input {
  flex: 1;
  border: 1px solid var(--ds-border);
  border-radius: min(14px, calc(var(--ds-radius-bubble) + 2px));
  padding: 10px 14px;
  font-size: var(--ds-font-size);
  line-height: 1.4;
  outline: none;
  resize: none;
  max-height: 104px;
  min-height: 42px;
  color: var(--ds-bot-text);
  background: var(--ds-input-bg);
  font-family: inherit;
  transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
}

.dataspeak-input::placeholder {
  color: color-mix(in srgb, var(--ds-bot-text) 45%, transparent);
}

.dataspeak-input:focus {
  border-color: var(--ds-primary);
  background: var(--ds-input-bg);
  box-shadow: 0 0 0 3px ${tint(16)};
}

.dataspeak-send-btn {
  width: 42px;
  height: 42px;
  border-radius: min(14px, calc(var(--ds-radius-bubble) + 2px));
  background-color: var(--ds-primary);
  background-image: linear-gradient(140deg, ${lift('--ds-primary')} 0%, var(--ds-primary) 50%, ${shade('--ds-primary')} 100%);
  color: #ffffff;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 14px ${tint(30)};
  transition: opacity 0.15s, transform 0.15s, box-shadow 0.15s;
}

.dataspeak-send-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
  transform: none;
  box-shadow: none;
}

.dataspeak-send-btn:not(:disabled):hover {
  transform: translateY(-1px);
  box-shadow: 0 8px 18px ${tint(38)};
}

.dataspeak-send-btn:focus-visible,
.dataspeak-stop-btn:focus-visible {
  outline: 3px solid ${tint(40)};
  outline-offset: 2px;
}

.dataspeak-stop-btn {
  width: 42px;
  height: 42px;
  border-radius: 14px;
  background-color: #ef4444;
  color: #ffffff;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 14px rgba(239, 68, 68, 0.3);
  transition: background-color 0.15s, transform 0.15s;
}

.dataspeak-stop-btn:hover {
  background-color: #dc2626;
  transform: translateY(-1px);
}

.dataspeak-branding {
  text-align: center;
  font-size: 10.5px;
  letter-spacing: 0.02em;
  color: color-mix(in srgb, var(--ds-bot-text) 45%, transparent);
  margin-top: 8px;
}

.dataspeak-branding a {
  color: color-mix(in srgb, var(--ds-bot-text) 65%, transparent);
  text-decoration: none;
  font-weight: 600;
}

/* Markdown styling inside assistant bubble */
.dataspeak-bubble p {
  margin-bottom: 6px;
}
.dataspeak-bubble p:last-child {
  margin-bottom: 0;
}
.dataspeak-bubble strong {
  font-weight: 600;
}
.dataspeak-bubble em {
  font-style: italic;
}
.dataspeak-bubble code {
  background: color-mix(in srgb, currentColor 10%, transparent);
  padding: 2px 4px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 12px;
}
.dataspeak-msg-row.assistant .dataspeak-bubble a {
  color: var(--ds-primary);
}
.dataspeak-bubble a {
  color: inherit;
  text-decoration: underline;
  word-break: break-all;
}
.dataspeak-bubble ul, .dataspeak-bubble ol {
  margin-left: 18px;
  margin-bottom: 6px;
}

.dataspeak-error-banner {
  background-color: #fee2e2;
  color: #991b1b;
  font-size: 12px;
  padding: 6px 12px;
  border-top: 1px solid #fecaca;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.dataspeak-countdown {
  font-weight: 600;
}

.dataspeak-retry-btn {
  background: #ffffff;
  border: 1px solid #f87171;
  color: #b91c1c;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 0.15s;
}

.dataspeak-retry-btn:hover {
  background: #fef2f2;
}

.dataspeak-starters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}

.dataspeak-chip {
  font: inherit;
  font-size: calc(var(--ds-font-size) - 1px);
  line-height: 1.3;
  text-align: left;
  padding: 7px 12px;
  border-radius: 999px;
  border: 1px solid ${tint(35)};
  background: color-mix(in srgb, var(--ds-primary) 8%, var(--ds-bg));
  color: color-mix(in srgb, var(--ds-primary) 75%, var(--ds-bot-text));
  cursor: pointer;
  transition: background-color 0.15s, border-color 0.15s;
}

.dataspeak-chip:hover {
  background: color-mix(in srgb, var(--ds-primary) 16%, var(--ds-bg));
  border-color: var(--ds-primary);
}

.dataspeak-chip:focus-visible {
  outline: 2px solid var(--ds-primary);
  outline-offset: 2px;
}
` + headerCss(appearance) + launcherCss(appearance) + glassCss(appearance);
}
