import { describe, expect, it } from 'vitest';
import { mergeWidgetConfig, type WidgetConfig } from '../api';
import { normalizeAppearance } from '../appearance';

const defaults: WidgetConfig = {
  publicKey: 'pk_live_test',
  apiBase: 'https://api.example.com',
  themeColor: '#3b82f6',
  widgetTitle: 'AI Assistant',
  greetingMessage: 'Hello! How can I help you today?',
  position: 'bottom-right',
};

describe('mergeWidgetConfig', () => {
  it('applies saved server branding over the built-in defaults', () => {
    const merged = mergeWidgetConfig(
      defaults,
      {
        themeColor: '#2563eb',
        widgetTitle: 'NorthStar Commerce Assistant',
        greetingMessage: 'Welcome to NorthStar Commerce.',
        position: 'bottom-left',
      },
      {}
    );
    expect(merged).toMatchObject({
      themeColor: '#2563eb',
      widgetTitle: 'NorthStar Commerce Assistant',
      greetingMessage: 'Welcome to NorthStar Commerce.',
      position: 'bottom-left',
    });
  });

  it('keeps values set explicitly on the script tag', () => {
    const merged = mergeWidgetConfig(
      { ...defaults, themeColor: '#ff0000' },
      { themeColor: '#2563eb', widgetTitle: 'Server title' },
      { themeColor: '#ff0000' }
    );
    expect(merged.themeColor).toBe('#ff0000');
    expect(merged.widgetTitle).toBe('Server title');
  });

  it('ignores missing or empty server values', () => {
    const merged = mergeWidgetConfig(defaults, { widgetTitle: '', themeColor: undefined }, {});
    expect(merged.widgetTitle).toBe('AI Assistant');
    expect(merged.themeColor).toBe('#3b82f6');
  });
});

describe('mergeWidgetConfig appearance', () => {
  it('uses the saved appearance and syncs themeColor/position from it', () => {
    const merged = mergeWidgetConfig(
      defaults,
      { themeColor: '#22c55e', appearance: normalizeAppearance({ colors: { primary: '#22c55e' }, shape: { position: 'bottom-left' } }) },
      {}
    );
    expect(merged.appearance?.colors.primary).toBe('#22c55e');
    expect(merged.themeColor).toBe('#22c55e');
    expect(merged.position).toBe('bottom-left');
  });

  it('lets data-theme and data-position override the saved look', () => {
    const merged = mergeWidgetConfig(
      defaults,
      { appearance: normalizeAppearance({ colors: { primary: '#22c55e' }, shape: { position: 'bottom-left' } }) },
      { themeColor: '#ff0000', position: 'bottom-right' }
    );
    expect(merged.appearance?.colors.primary).toBe('#ff0000');
    expect(merged.appearance?.colors.launcher_bg).toBe('#ff0000');
    expect(merged.appearance?.shape.position).toBe('bottom-right');
  });

  it('falls back to the legacy position when the server sends no appearance', () => {
    const merged = mergeWidgetConfig(defaults, { position: 'bottom-left', themeColor: '#2563eb' }, {});
    expect(merged.appearance?.shape.position).toBe('bottom-left');
    expect(merged.appearance?.colors.primary).toBe('#2563eb');
  });
});
