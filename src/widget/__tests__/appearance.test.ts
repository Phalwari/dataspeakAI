import { describe, expect, it } from 'vitest';
import {
  applyPrimaryOverride,
  contrastRatio,
  contrastWarnings,
  defaultAppearance,
  fontStack,
  googleFontHref,
  normalizeAppearance,
  readableTextOn,
  resolveImageUrl,
  safeImageUrl,
} from '../appearance';
import { getWidgetStyles } from '../styles';

describe('normalizeAppearance', () => {
  it('returns defaults tinted with the primary for missing input', () => {
    const a = normalizeAppearance(undefined, '#7c3aed');
    expect(a.colors.primary).toBe('#7c3aed');
    expect(a.colors.launcher_bg).toBe('#7c3aed');
    expect(a.branding.show_branding).toBe(true);
  });

  it('clamps numbers and rejects bad enums, colors and fonts', () => {
    const a = normalizeAppearance({
      colors: { primary: 'red', header_bg: '#ABCDEF' },
      typography: { font: 'google:Comic Sans', base_size: 40 },
      shape: { panel_radius: -5, panel_width: 9999, launcher_shape: 'blob', position: 'top-left' },
      mode: 'neon',
    });
    expect(a.colors.primary).toBe('#3b82f6');
    expect(a.colors.header_bg).toBe('#abcdef');
    expect(a.typography.font).toBe('system-sans');
    expect(a.typography.base_size).toBe(17);
    expect(a.shape.panel_radius).toBe(0);
    expect(a.shape.panel_width).toBe(480);
    expect(a.shape.launcher_shape).toBe('circle');
    expect(a.shape.position).toBe('bottom-right');
    expect(a.mode).toBe('light');
  });

  it('keeps at most four trimmed starter questions', () => {
    const a = normalizeAppearance({ branding: { starter_questions: [' a ', '', 'b', 'c', 'd', 'e', 5] } });
    expect(a.branding.starter_questions).toEqual(['a', 'b', 'c', 'd']);
  });

  it('accepts valid site and google fonts only', () => {
    expect(normalizeAppearance({ typography: { font: 'site:Brand Sans' } }).typography.font).toBe('site:Brand Sans');
    expect(normalizeAppearance({ typography: { font: 'site:Evil"; }' } }).typography.font).toBe('system-sans');
    expect(normalizeAppearance({ typography: { font: 'google:Inter' } }).typography.font).toBe('google:Inter');
  });
});

describe('image urls', () => {
  it('rejects scripts, data urls and quote-bearing urls', () => {
    expect(safeImageUrl('javascript:alert(1)')).toBeNull();
    expect(safeImageUrl('data:image/png;base64,AAA')).toBeNull();
    expect(safeImageUrl('https://x.example/a.png" onerror="1')).toBeNull();
    expect(safeImageUrl('https://x.example/logo.png')).toBe('https://x.example/logo.png');
  });

  it('resolves uploaded assets against the widget API', () => {
    const path = `/api/widget/assets/${'a'.repeat(32)}.png`;
    expect(safeImageUrl(path)).toBe(path);
    expect(resolveImageUrl(path, 'https://api.example.com/')).toBe(`https://api.example.com${path}`);
    expect(resolveImageUrl('https://cdn.example/l.png', 'https://api.example.com')).toBe('https://cdn.example/l.png');
  });
});

describe('fonts', () => {
  it('builds quoted stacks and Google Fonts links', () => {
    expect(fontStack('google:Open Sans')).toMatch(/^"Open Sans", /);
    expect(fontStack('system-serif')).toContain('Georgia');
    expect(googleFontHref('google:Open Sans')).toContain('family=Open+Sans');
    expect(googleFontHref('site:Brand')).toBeNull();
  });
});

describe('contrast', () => {
  it('computes WCAG ratios and picks readable text', () => {
    expect(contrastRatio('#ffffff', '#000000')).toBeCloseTo(21, 0);
    expect(readableTextOn('#fef08a')).toBe('#111827');
    expect(readableTextOn('#1e3a8a')).toBe('#ffffff');
  });

  it('flags hard-to-read pairs', () => {
    const a = defaultAppearance('#3b82f6');
    a.colors.header_text = '#60a5fa';
    expect(contrastWarnings(a)).toContain('Header text');
  });
});

describe('applyPrimaryOverride', () => {
  it('replaces the brand color wherever it was used, keeping other colors', () => {
    const a = defaultAppearance('#3b82f6');
    a.colors.user_bubble = '#111111';
    const b = applyPrimaryOverride(a, '#ff0000');
    expect(b.colors.primary).toBe('#ff0000');
    expect(b.colors.header_bg).toBe('#ff0000');
    expect(b.colors.user_bubble).toBe('#111111');
  });
});

describe('getWidgetStyles', () => {
  it('declares the appearance as CSS variables', () => {
    const a = normalizeAppearance({
      colors: { primary: '#123456' },
      shape: { panel_radius: 4, position: 'bottom-left', launcher_shape: 'pill' },
      typography: { font: 'google:Inter' },
      mode: 'auto',
    });
    const css = getWidgetStyles(a);
    expect(css).toContain('--ds-primary: #123456;');
    expect(css).toContain('--ds-radius-panel: 4px;');
    expect(css).toContain('--ds-font: "Inter"');
    expect(css).toContain('left: var(--ds-offset-x)');
    expect(css).toContain('@media (prefers-color-scheme: dark)');
    expect(css).toContain('.dataspeak-launcher-label');
    expect(css).not.toContain('undefined');
  });
});

describe('behavior (phase 2)', () => {
  it('defaults change nothing on existing sites', () => {
    const b = normalizeAppearance({}).behavior;
    expect(b.teaser.enabled).toBe(false);
    expect(b.sound).toBe(false);
    expect(b.mobile_fullscreen).toBe(true);
    expect(b.hide_on_mobile).toBe(false);
    expect(b.page_rules).toEqual({ mode: 'all', paths: [] });
    expect(normalizeAppearance({}).shape.panel_style).toBe('solid');
  });

  it('clamps the teaser and drops invalid page paths', () => {
    const b = normalizeAppearance({
      behavior: {
        teaser: { enabled: true, delay_seconds: 999, text: '  Hi!  ', frequency: 'hourly' },
        sound: 'yes',
        page_rules: {
          mode: 'except',
          paths: ['/checkout*', 'checkout', '/a b', 'javascript:alert(1)', '/checkout*', 42, ...Array.from({ length: 30 }, (_, i) => `/p${i}`)],
        },
      },
    }).behavior;
    expect(b.teaser).toEqual({ enabled: true, delay_seconds: 60, text: 'Hi!', frequency: 'session' });
    expect(b.sound).toBe(false);
    expect(b.page_rules.mode).toBe('except');
    expect(b.page_rules.paths[0]).toBe('/checkout*');
    expect(b.page_rules.paths).not.toContain('checkout');
    expect(b.page_rules.paths).not.toContain('/a b');
    expect(b.page_rules.paths.length).toBe(20);
  });

  it('is stable under re-normalization (what the dashboard exports and imports)', () => {
    const a = normalizeAppearance({
      shape: { panel_style: 'glass' },
      behavior: { teaser: { enabled: true, delay_seconds: 3 }, hide_on_mobile: true, page_rules: { mode: 'only', paths: ['/'] } },
    });
    expect(normalizeAppearance(JSON.parse(JSON.stringify(a)))).toEqual(a);
  });
});

describe('getWidgetStyles mobile and glass (phase 2)', () => {
  it('hides the widget on phones only when asked, and never in the preview', () => {
    const a = normalizeAppearance({ behavior: { hide_on_mobile: true } });
    expect(getWidgetStyles(a)).toContain('.dataspeak-container { display: none !important; }');
    expect(getWidgetStyles(a, { preview: true })).not.toContain('.dataspeak-container { display: none !important; }');
    expect(getWidgetStyles(normalizeAppearance({}))).not.toContain('.dataspeak-container { display: none !important; }');
  });

  it('uses a bottom sheet instead of full screen when full screen is off', () => {
    const full = getWidgetStyles(normalizeAppearance({}));
    const sheet = getWidgetStyles(normalizeAppearance({ behavior: { mobile_fullscreen: false } }));
    expect(full).toContain('height: 100dvh !important');
    expect(full).toContain('safe-area-inset-top');
    expect(sheet).toContain('max-height: 85dvh !important');
  });

  it('adds the glass panel only for the glass style', () => {
    expect(getWidgetStyles(normalizeAppearance({ shape: { panel_style: 'glass' } }))).toContain('backdrop-filter: blur(18px)');
    expect(getWidgetStyles(normalizeAppearance({}))).not.toContain('backdrop-filter');
  });
});
