// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { h, render } from 'preact';
import { act } from 'preact/test-utils';
import { WidgetApp } from '../ui/WidgetApp';
import { defaultAppearance, type WidgetAppearance } from '../appearance';
import type { WidgetConfig } from '../api';
import { canShowTeaser, markTeaserShown, teaserStorageKey } from '../teaser';

function configWith(teaser: Partial<WidgetAppearance['behavior']['teaser']>): WidgetConfig {
  const appearance = defaultAppearance('#2563eb');
  appearance.behavior.teaser = { ...appearance.behavior.teaser, enabled: true, delay_seconds: 2, ...teaser };
  return {
    publicKey: 'pk_live_teaser',
    apiBase: 'https://api.example',
    themeColor: '#2563eb',
    widgetTitle: 'Helper',
    greetingMessage: 'Hello from the greeting',
    position: 'bottom-right',
    appearance,
  };
}

let root: HTMLDivElement;

function mount(props: Record<string, unknown>) {
  act(() => {
    render(h(WidgetApp, props as any), root);
  });
}

const teaserEl = () => root.querySelector('.dataspeak-teaser');

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('offline'))));
  window.sessionStorage.clear();
  window.localStorage.clear();
  root = document.createElement('div');
  document.body.appendChild(root);
});

afterEach(() => {
  act(() => {
    render(null, root);
  });
  root.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('proactive greeting (teaser)', () => {
  it('appears after the delay with its own text, and only once per session', () => {
    mount({ initialConfig: configWith({ text: 'Questions? Ask us!' }), configReady: true });
    expect(teaserEl()).toBeNull();
    act(() => {
      vi.advanceTimersByTime(1900);
    });
    expect(teaserEl()).toBeNull();
    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(teaserEl()?.textContent).toContain('Questions? Ask us!');
    expect(window.sessionStorage.getItem(teaserStorageKey('pk_live_teaser'))).not.toBeNull();

    // A new page load in the same session: not again.
    act(() => {
      render(null, root);
    });
    mount({ initialConfig: configWith({ text: 'Questions? Ask us!' }), configReady: true });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(teaserEl()).toBeNull();
  });

  it('falls back to the greeting text and opens the chat when clicked', () => {
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true });
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    const body = root.querySelector('.dataspeak-teaser-body') as HTMLButtonElement;
    expect(body.textContent).toBe('Hello from the greeting');
    act(() => {
      body.click();
    });
    expect(teaserEl()).toBeNull();
    expect(root.querySelector('.dataspeak-panel')?.classList.contains('open')).toBe(true);
  });

  it('can be dismissed', () => {
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true });
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    act(() => {
      (root.querySelector('.dataspeak-teaser-close') as HTMLButtonElement).click();
    });
    expect(teaserEl()).toBeNull();
  });

  it('never shows once the visitor has opened the chat', () => {
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true });
    act(() => {
      (root.querySelector('.dataspeak-launcher') as HTMLButtonElement).click();
    });
    act(() => {
      (root.querySelector('.dataspeak-launcher') as HTMLButtonElement).click();
    });
    act(() => {
      vi.advanceTimersByTime(10000);
    });
    expect(teaserEl()).toBeNull();
  });

  it('waits for the saved config, stays off when disabled, and is hidden by page rules', () => {
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: false });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(teaserEl()).toBeNull();

    mount({ initialConfig: configWith({ enabled: false, frequency: 'always' }), configReady: true });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(teaserEl()).toBeNull();

    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true, hiddenOnPage: true });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(teaserEl()).toBeNull();
    expect(root.querySelector('.dataspeak-container')?.classList.contains('dataspeak-hidden')).toBe(true);
  });

  it('in the dashboard preview shows only on request', () => {
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true, preview: true });
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(teaserEl()).toBeNull();
    mount({ initialConfig: configWith({ frequency: 'always' }), configReady: true, preview: true, teaserPreviewNonce: 1 });
    expect(teaserEl()).not.toBeNull();
  });
});

describe('teaser frequency storage', () => {
  it('"day" allows it again after 24 hours', () => {
    const now = 1_000_000_000_000;
    expect(canShowTeaser('pk', 'day', now)).toBe(true);
    markTeaserShown('pk', 'day', now);
    expect(canShowTeaser('pk', 'day', now + 60_000)).toBe(false);
    expect(canShowTeaser('pk', 'day', now + 24 * 60 * 60 * 1000)).toBe(true);
  });

  it('"always" never records anything', () => {
    markTeaserShown('pk', 'always');
    expect(window.localStorage.getItem(teaserStorageKey('pk'))).toBeNull();
    expect(canShowTeaser('pk', 'always')).toBe(true);
  });
});

describe('broken images', () => {
  it('falls back to the initials and the chat icon when the logo fails to load', () => {
    const config = configWith({ enabled: false });
    config.appearance!.branding.logo_url = 'https://shop.example/missing-logo.png';
    config.appearance!.branding.avatar = { ...config.appearance!.branding.avatar, kind: 'logo', initials: 'HC' };
    config.appearance!.shape.launcher_icon = 'logo';
    mount({ initialConfig: config, configReady: true });

    const imgs = () => [...root.querySelectorAll('img')].filter((i) => i.getAttribute('src')?.includes('missing-logo'));
    expect(imgs()).toHaveLength(2);
    act(() => {
      imgs()[0].dispatchEvent(new Event('error'));
    });
    expect(imgs()).toHaveLength(0);
    expect(root.querySelector('.dataspeak-avatar')?.textContent).toBe('HC');
    expect(root.querySelector('.dataspeak-launcher svg')).not.toBeNull();
  });
});
