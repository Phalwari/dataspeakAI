/**
 * Widget appearance: the shape of the saved look, its defaults, and a defensive
 * normalizer. Mirrors backend/schemas.py WidgetAppearance; keep the bounds in step.
 *
 * Framework-free on purpose: the widget bundle (preact) and the dashboard (React)
 * both import this file.
 */

export type AppearanceMode = 'light' | 'dark' | 'auto';
export type LauncherShape = 'circle' | 'rounded' | 'square' | 'pill';
export type LauncherIcon = 'chat' | 'sparkle' | 'help' | 'headset' | 'logo';
export type HeaderStyle = 'solid' | 'gradient' | 'minimal';
export type Density = 'compact' | 'comfortable';
export type ShadowLevel = 'none' | 'soft' | 'strong';
export type WidgetPosition = 'bottom-right' | 'bottom-left';
export type AvatarKind = 'initials' | 'logo' | 'image';
export type PanelStyle = 'solid' | 'glass';
export type TeaserFrequency = 'session' | 'day' | 'always';
export type PageRuleMode = 'all' | 'only' | 'except';

export interface WidgetBehavior {
  teaser: { enabled: boolean; delay_seconds: number; text: string; frequency: TeaserFrequency };
  sound: boolean;
  mobile_fullscreen: boolean;
  hide_on_mobile: boolean;
  page_rules: { mode: PageRuleMode; paths: string[] };
}

/** Page path patterns: "/", "/pricing", "/blog/*", "/checkout*". Mirrors WIDGET_PAGE_PATH_RE. */
export const PAGE_PATH_RE = /^\/[A-Za-z0-9._~\-/%*]{0,199}$/;
export const MAX_PAGE_PATHS = 20;

export interface WidgetAppearanceColors {
  primary: string;
  header_bg: string;
  header_text: string;
  background: string;
  bot_bubble: string;
  bot_text: string;
  user_bubble: string;
  user_text: string;
  input_bg: string;
  border: string;
  launcher_bg: string;
  launcher_icon: string;
}

export interface WidgetAppearance {
  version: number;
  preset: string | null;
  mode: AppearanceMode;
  colors: WidgetAppearanceColors;
  typography: {
    font: string;
    base_size: number;
    heading_weight: number;
  };
  shape: {
    panel_radius: number;
    bubble_radius: number;
    panel_width: number;
    panel_height: number;
    position: WidgetPosition;
    offset_x: number;
    offset_y: number;
    launcher_shape: LauncherShape;
    launcher_size: number;
    launcher_icon: LauncherIcon;
    launcher_label: string;
    header_style: HeaderStyle;
    density: Density;
    shadow: ShadowLevel;
    panel_style: PanelStyle;
  };
  branding: {
    logo_url: string | null;
    avatar: { kind: AvatarKind; url: string | null; initials: string };
    subtitle: string;
    input_placeholder: string;
    starter_questions: string[];
    show_branding: boolean;
  };
  behavior: WidgetBehavior;
}

export const GOOGLE_FONTS = [
  'Inter', 'Roboto', 'Open Sans', 'Lato', 'Montserrat', 'Poppins', 'Nunito',
  'Source Sans 3', 'Raleway', 'Work Sans', 'DM Sans', 'Manrope', 'Plus Jakarta Sans',
  'Outfit', 'Rubik', 'Merriweather', 'Playfair Display', 'Lora', 'IBM Plex Sans',
  'Space Grotesk',
] as const;

export const SYSTEM_FONTS = ['system-sans', 'system-serif', 'system-mono'] as const;

const SYSTEM_SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';
const SYSTEM_STACKS: Record<string, string> = {
  'system-sans': SYSTEM_SANS,
  'system-serif': 'Georgia, "Times New Roman", Times, serif',
  'system-mono': 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
};

const HEX_RE = /^#[0-9a-fA-F]{6}$/;
const SITE_FONT_RE = /^[A-Za-z0-9 \-]{1,40}$/;
const ASSET_PATH_RE = /^\/api\/widget\/assets\/[0-9a-f]{32}\.(png|jpg|webp|gif)$/;

export const DEFAULT_PRIMARY = '#3b82f6';

export function defaultAppearance(primary: string = DEFAULT_PRIMARY): WidgetAppearance {
  const p = HEX_RE.test(primary) ? primary.toLowerCase() : DEFAULT_PRIMARY;
  return {
    version: 1,
    preset: null,
    mode: 'light',
    colors: {
      primary: p,
      header_bg: p,
      header_text: '#ffffff',
      background: '#ffffff',
      bot_bubble: '#f3f4f6',
      bot_text: '#111827',
      user_bubble: p,
      user_text: '#ffffff',
      input_bg: '#ffffff',
      border: '#e5e7eb',
      launcher_bg: p,
      launcher_icon: '#ffffff',
    },
    typography: { font: 'system-sans', base_size: 14, heading_weight: 650 },
    shape: {
      panel_radius: 22,
      bubble_radius: 16,
      panel_width: 384,
      panel_height: 600,
      position: 'bottom-right',
      offset_x: 24,
      offset_y: 24,
      launcher_shape: 'circle',
      launcher_size: 58,
      launcher_icon: 'chat',
      launcher_label: 'Chat with us',
      header_style: 'gradient',
      density: 'comfortable',
      shadow: 'soft',
      panel_style: 'solid',
    },
    branding: {
      logo_url: null,
      avatar: { kind: 'initials', url: null, initials: 'AI' },
      subtitle: 'Online',
      input_placeholder: 'Ask a question...',
      starter_questions: [],
      show_branding: true,
    },
    behavior: defaultBehavior(),
  };
}

/** Defaults change nothing on existing sites: no teaser, no sound, today's mobile layout. */
export function defaultBehavior(): WidgetBehavior {
  return {
    teaser: { enabled: false, delay_seconds: 5, text: '', frequency: 'session' },
    sound: false,
    mobile_fullscreen: true,
    hide_on_mobile: false,
    page_rules: { mode: 'all', paths: [] },
  };
}

// ------------------------------------------------------------------ normalizer helpers

function isObj(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v);
}

function hex(v: unknown, fallback: string): string {
  return typeof v === 'string' && HEX_RE.test(v.trim()) ? v.trim().toLowerCase() : fallback;
}

function int(v: unknown, min: number, max: number, fallback: number): number {
  const n = typeof v === 'number' ? v : typeof v === 'string' ? Number(v) : NaN;
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, Math.round(n)));
}

function oneOf<T extends string>(v: unknown, allowed: readonly T[], fallback: T): T {
  return typeof v === 'string' && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
}

function text(v: unknown, max: number, fallback: string): string {
  return typeof v === 'string' ? v.trim().slice(0, max) : fallback;
}

/** Accepts https/http URLs (no quotes, spaces or parentheses) and uploaded asset paths. */
export function safeImageUrl(v: unknown): string | null {
  if (typeof v !== 'string') return null;
  const url = v.trim();
  if (!url || url.length > 500) return null;
  if (ASSET_PATH_RE.test(url)) return url;
  if (/["'<>\\\s()]/.test(url)) return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') return null;
    if (parsed.username || parsed.password) return null;
    return url;
  } catch {
    return null;
  }
}

export function isValidFont(font: unknown): font is string {
  if (typeof font !== 'string') return false;
  if ((SYSTEM_FONTS as readonly string[]).includes(font)) return true;
  if (font.startsWith('google:')) return (GOOGLE_FONTS as readonly string[]).includes(font.slice(7));
  if (font.startsWith('site:')) return SITE_FONT_RE.test(font.slice(5));
  return false;
}

/**
 * Clamp anything (server JSON, postMessage payloads) into a safe appearance.
 * Unknown or invalid values fall back to the defaults for `primary`.
 */
export function normalizeAppearance(raw: unknown, primary: string = DEFAULT_PRIMARY): WidgetAppearance {
  const d = defaultAppearance(hex(isObj(raw) && isObj(raw.colors) ? raw.colors.primary : undefined, primary));
  if (!isObj(raw)) return d;

  const c = isObj(raw.colors) ? raw.colors : {};
  const t = isObj(raw.typography) ? raw.typography : {};
  const s = isObj(raw.shape) ? raw.shape : {};
  const b = isObj(raw.branding) ? raw.branding : {};
  const av = isObj(b.avatar) ? b.avatar : {};

  const colors = { ...d.colors };
  for (const key of Object.keys(colors) as (keyof WidgetAppearanceColors)[]) {
    colors[key] = hex(c[key], d.colors[key]);
  }

  const starters = Array.isArray(b.starter_questions)
    ? b.starter_questions
        .filter((q): q is string => typeof q === 'string' && q.trim() !== '')
        .map((q) => q.trim().slice(0, 100))
        .slice(0, 4)
    : [];

  return {
    version: 1,
    preset: typeof raw.preset === 'string' ? raw.preset.slice(0, 40) : null,
    mode: oneOf(raw.mode, ['light', 'dark', 'auto'] as const, d.mode),
    colors,
    typography: {
      font: isValidFont(t.font) ? t.font : d.typography.font,
      base_size: int(t.base_size, 13, 17, d.typography.base_size),
      heading_weight: int(t.heading_weight, 500, 800, d.typography.heading_weight),
    },
    shape: {
      panel_radius: int(s.panel_radius, 0, 28, d.shape.panel_radius),
      bubble_radius: int(s.bubble_radius, 0, 24, d.shape.bubble_radius),
      panel_width: int(s.panel_width, 320, 480, d.shape.panel_width),
      panel_height: int(s.panel_height, 480, 720, d.shape.panel_height),
      position: oneOf(s.position, ['bottom-right', 'bottom-left'] as const, d.shape.position),
      offset_x: int(s.offset_x, 8, 48, d.shape.offset_x),
      offset_y: int(s.offset_y, 8, 48, d.shape.offset_y),
      launcher_shape: oneOf(s.launcher_shape, ['circle', 'rounded', 'square', 'pill'] as const, d.shape.launcher_shape),
      launcher_size: int(s.launcher_size, 48, 72, d.shape.launcher_size),
      launcher_icon: oneOf(s.launcher_icon, ['chat', 'sparkle', 'help', 'headset', 'logo'] as const, d.shape.launcher_icon),
      launcher_label: text(s.launcher_label, 24, d.shape.launcher_label),
      header_style: oneOf(s.header_style, ['solid', 'gradient', 'minimal'] as const, d.shape.header_style),
      density: oneOf(s.density, ['compact', 'comfortable'] as const, d.shape.density),
      shadow: oneOf(s.shadow, ['none', 'soft', 'strong'] as const, d.shape.shadow),
      panel_style: oneOf(s.panel_style, ['solid', 'glass'] as const, d.shape.panel_style),
    },
    branding: {
      logo_url: safeImageUrl(b.logo_url),
      avatar: {
        kind: oneOf(av.kind, ['initials', 'logo', 'image'] as const, d.branding.avatar.kind),
        url: safeImageUrl(av.url),
        initials: text(av.initials, 2, d.branding.avatar.initials),
      },
      subtitle: text(b.subtitle, 60, d.branding.subtitle),
      input_placeholder: text(b.input_placeholder, 80, d.branding.input_placeholder),
      starter_questions: starters,
      show_branding: typeof b.show_branding === 'boolean' ? b.show_branding : true,
    },
    behavior: normalizeBehavior(raw.behavior),
  };
}

function bool(v: unknown, fallback: boolean): boolean {
  return typeof v === 'boolean' ? v : fallback;
}

/** Valid, de-duplicated page patterns; anything the server would reject is dropped. */
export function cleanPagePaths(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  for (const p of raw) {
    if (typeof p !== 'string') continue;
    const path = p.trim();
    if (!path || !PAGE_PATH_RE.test(path) || out.includes(path)) continue;
    out.push(path);
    if (out.length >= MAX_PAGE_PATHS) break;
  }
  return out;
}

export function normalizeBehavior(raw: unknown): WidgetBehavior {
  const d = defaultBehavior();
  if (!isObj(raw)) return d;
  const t = isObj(raw.teaser) ? raw.teaser : {};
  const r = isObj(raw.page_rules) ? raw.page_rules : {};
  return {
    teaser: {
      enabled: bool(t.enabled, d.teaser.enabled),
      delay_seconds: int(t.delay_seconds, 0, 60, d.teaser.delay_seconds),
      text: text(t.text, 140, d.teaser.text),
      frequency: oneOf(t.frequency, ['session', 'day', 'always'] as const, d.teaser.frequency),
    },
    sound: bool(raw.sound, d.sound),
    mobile_fullscreen: bool(raw.mobile_fullscreen, d.mobile_fullscreen),
    hide_on_mobile: bool(raw.hide_on_mobile, d.hide_on_mobile),
    page_rules: {
      mode: oneOf(r.mode, ['all', 'only', 'except'] as const, d.page_rules.mode),
      paths: cleanPagePaths(r.paths),
    },
  };
}

/**
 * A script-tag `data-theme` overrides the brand color wherever the saved look used it,
 * keeping every color the user set to something else.
 */
export function applyPrimaryOverride(appearance: WidgetAppearance, primary: string): WidgetAppearance {
  if (!HEX_RE.test(primary)) return appearance;
  const next = primary.toLowerCase();
  const old = appearance.colors.primary;
  const colors = { ...appearance.colors };
  for (const key of Object.keys(colors) as (keyof WidgetAppearanceColors)[]) {
    if (colors[key] === old) colors[key] = next;
  }
  colors.primary = next;
  return { ...appearance, colors };
}

// ------------------------------------------------------------------ fonts & images

export function fontStack(font: string): string {
  if (SYSTEM_STACKS[font]) return SYSTEM_STACKS[font];
  if (font.startsWith('google:') && isValidFont(font)) return `"${font.slice(7)}", ${SYSTEM_SANS}`;
  if (font.startsWith('site:') && isValidFont(font)) return `"${font.slice(5)}", ${SYSTEM_SANS}`;
  return SYSTEM_SANS;
}

export function googleFontHref(font: string): string | null {
  if (!font.startsWith('google:') || !isValidFont(font)) return null;
  const family = font.slice(7).replace(/ /g, '+');
  return `https://fonts.googleapis.com/css2?family=${family}:wght@400;500;600;700;800&display=swap`;
}

/**
 * Load a Google font into the host document. @font-face rules are ignored inside a
 * shadow root, so the stylesheet has to live in the page head. `site:` and system
 * fonts load nothing.
 */
export function ensureFont(font: string, doc: Document = document): void {
  const href = googleFontHref(font);
  if (!href || !doc.head) return;
  const id = `dataspeak-font-${font.slice(7).replace(/[^A-Za-z0-9]/g, '-').toLowerCase()}`;
  if (doc.getElementById(id)) return;
  const link = doc.createElement('link');
  link.id = id;
  link.rel = 'stylesheet';
  link.href = href;
  doc.head.appendChild(link);
}

/** Uploaded assets are stored as API-relative paths; resolve them against the widget API. */
export function resolveImageUrl(url: string | null, apiBase: string): string | null {
  if (!url) return null;
  if (url.startsWith('/api/widget/assets/')) return `${apiBase.replace(/\/+$/, '')}${url}`;
  return url;
}

// ------------------------------------------------------------------ contrast

function channel(v: number): number {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

export function relativeLuminance(color: string): number {
  const c = hex(color, '#000000');
  const r = parseInt(c.slice(1, 3), 16);
  const g = parseInt(c.slice(3, 5), 16);
  const b = parseInt(c.slice(5, 7), 16);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

export function contrastRatio(a: string, b: string): number {
  const la = relativeLuminance(a);
  const lb = relativeLuminance(b);
  const [hi, lo] = la > lb ? [la, lb] : [lb, la];
  return (hi + 0.05) / (lo + 0.05);
}

/** White or near-black, whichever reads better on `background`. */
export function readableTextOn(background: string): string {
  return contrastRatio(background, '#ffffff') >= contrastRatio(background, '#111827') ? '#ffffff' : '#111827';
}

/** Pairs a reader would struggle with (below WCAG AA 4.5:1). */
export function contrastWarnings(a: WidgetAppearance): string[] {
  const pairs: [string, string, string][] = [
    ['Header text', a.colors.header_text, a.colors.header_bg],
    ['Bot message text', a.colors.bot_text, a.colors.bot_bubble],
    ['Your message text', a.colors.user_text, a.colors.user_bubble],
    ['Launcher icon', a.colors.launcher_icon, a.colors.launcher_bg],
  ];
  return pairs.filter(([, fg, bg]) => contrastRatio(fg, bg) < 4.5).map(([label]) => label);
}
