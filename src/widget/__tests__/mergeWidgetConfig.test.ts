import { describe, expect, it } from 'vitest';
import { mergeWidgetConfig, type WidgetConfig } from '../api';

const defaults: WidgetConfig = {
  publicKey: 'pk_live_test',
  apiBase: 'https://api.example.com',
  themeColor: '#3b82f6',
  widgetTitle: 'AI Assistant',
  greetingMessage: 'Hello! How can I help you today?',
  position: 'bottom-right',
  welcomeDelay: 1,
  soundEnabled: false,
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
        welcomeDelay: 3,
        soundEnabled: true,
      },
      {}
    );
    expect(merged).toMatchObject({
      themeColor: '#2563eb',
      widgetTitle: 'NorthStar Commerce Assistant',
      greetingMessage: 'Welcome to NorthStar Commerce.',
      position: 'bottom-left',
      welcomeDelay: 3,
      soundEnabled: true,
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
