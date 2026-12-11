import { h, render } from 'preact';
import { WidgetConfig, fetchWidgetConfig, parsePreviewSession, setPreviewSession, mergeWidgetConfig } from './api';
import { createWidgetHost } from './host';
import { normalizeAppearance } from './appearance';
import { isAllowedOnPage } from './pageRules';
import { WidgetApp } from './ui/WidgetApp';

/**
 * Synchronously capture script element and data attributes at module evaluation time.
 * document.currentScript is null if deferred or accessed later!
 */
const currentScript = (document.currentScript as HTMLScriptElement) || null;

/** The defaults plus a record of which values the script tag set explicitly. */
function parseScriptConfig(): { config: WidgetConfig; explicit: Partial<WidgetConfig> } {
  const explicit: Partial<WidgetConfig> = {};
  let publicKey = '';
  let apiBase = window.location.origin;
  let themeColor = '#3b82f6';
  let widgetTitle = 'AI Assistant';
  let greetingMessage = 'Hello! How can I help you today?';
  let position = 'bottom-right';

  if (currentScript) {
    publicKey = currentScript.getAttribute('data-key') || '';
    const scriptSrc = currentScript.src;
    if (scriptSrc) {
      try {
        apiBase = new URL(scriptSrc).origin;
      } catch {
        // Fallback to location origin
      }
    }
    const apiAttr = currentScript.getAttribute('data-api');
    if (apiAttr) {
      apiBase = apiAttr;
    }

    if (currentScript.getAttribute('data-theme')) {
      themeColor = currentScript.getAttribute('data-theme')!;
      explicit.themeColor = themeColor;
    }
    if (currentScript.getAttribute('data-title')) {
      widgetTitle = currentScript.getAttribute('data-title')!;
      explicit.widgetTitle = widgetTitle;
    }
    if (currentScript.getAttribute('data-position')) {
      position = currentScript.getAttribute('data-position')!;
      explicit.position = position;
    }
    if (currentScript.getAttribute('data-welcome')) {
      greetingMessage = currentScript.getAttribute('data-welcome')!;
      explicit.greetingMessage = greetingMessage;
    }
  }

  return {
    config: {
      publicKey,
      apiBase,
      themeColor,
      widgetTitle,
      greetingMessage,
      position,
    },
    explicit,
  };
}

// Top-level bootstrap
export function initWidget(overrideConfig?: Partial<WidgetConfig>) {
  const { config: baseConfig, explicit } = parseScriptConfig();
  const config: WidgetConfig = {
    ...baseConfig,
    ...overrideConfig,
  };
  const explicitConfig: Partial<WidgetConfig> = { ...explicit, ...overrideConfig };

  if (!config.publicKey) {
    console.warn('[DataSpeakAI] Missing data-key on widget script. Widget initialization aborted.');
    return;
  }

  // Dashboard live preview only: a session minted by the authenticated dashboard.
  const previewSession = parsePreviewSession(currentScript?.getAttribute('data-preview-session'));
  if (previewSession) {
    setPreviewSession(config.publicKey, previewSession);
  }

  // Prevent multiple mountings
  if (document.getElementById('dataspeak-chatbot-widget-root')) {
    return;
  }

  const preview = Boolean(previewSession);
  const initial = mergeWidgetConfig(config, {}, explicitConfig);
  const hostInstance = createWidgetHost(initial.appearance, { preview });

  let serverCfg: Partial<WidgetConfig> = {};
  // The saved behavior (teaser, page rules) is only known once the server config arrives.
  let configReady = false;
  let teaserPreviewNonce = 0;
  let current: WidgetConfig = initial;

  const pageAllowed = () =>
    // Page rules never apply in the dashboard preview (its page is an about:srcdoc frame).
    preview || isAllowedOnPage(current.appearance?.behavior.page_rules, window.location.pathname);

  const renderApp = () => {
    render(
      h(WidgetApp, {
        initialConfig: current,
        configReady,
        hiddenOnPage: !pageAllowed(),
        preview,
        teaserPreviewNonce,
      }),
      hostInstance.mountContainer,
    );
  };

  const apply = () => {
    current = mergeWidgetConfig(config, serverCfg, explicitConfig);
    if (current.appearance) hostInstance.updateStyles(current.appearance);
    renderApp();
  };

  // Mount UI immediately
  renderApp();

  // Page rules: re-check on navigation. A light pathname poll covers single-page apps
  // without patching the host page's history.pushState.
  if (!preview) {
    let lastPath = window.location.pathname;
    let lastAllowed = pageAllowed();
    const recheck = () => {
      const path = window.location.pathname;
      const allowed = pageAllowed();
      if (path === lastPath && allowed === lastAllowed) return;
      lastPath = path;
      lastAllowed = allowed;
      renderApp();
    };
    window.addEventListener('popstate', recheck);
    window.addEventListener('hashchange', recheck);
    window.setInterval(recheck, 1000);
  }

  // Dashboard live preview only: the parent dashboard pushes unsaved appearance edits.
  // Never registered on customer sites (they have no preview session).
  if (preview) {
    window.addEventListener('message', (event: MessageEvent) => {
      if (event.source !== window.parent) return;
      const data = event.data as Record<string, unknown> | null;
      if (!data) return;
      if (data.action === 'teaser-preview') {
        teaserPreviewNonce += 1;
        renderApp();
        return;
      }
      if (data.action !== 'appearance') return;
      const next: Partial<WidgetConfig> = { ...serverCfg, appearance: normalizeAppearance(data.appearance) };
      if (typeof data.widgetTitle === 'string') next.widgetTitle = data.widgetTitle.slice(0, 80);
      if (typeof data.greetingMessage === 'string') next.greetingMessage = data.greetingMessage.slice(0, 500);
      serverCfg = next;
      apply();
    });
  }

  // Asynchronously apply the saved server branding (look, title, greeting, behavior);
  // script-tag attributes still take precedence.
  fetchWidgetConfig(config.apiBase, config.publicKey)
    .then((fetched) => {
      // A preview edit that arrived first wins over the saved look.
      serverCfg = { ...fetched, ...serverCfg };
      configReady = true;
      apply();
    })
    .catch(() => {
      // Offline / network failure graceful fallback
    });

  return hostInstance;
}

// Auto-initialize when loaded via <script> tag
if (typeof window !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => initWidget());
  } else {
    initWidget();
  }

  // Expose global API
  (window as any).DataSpeakAI = {
    init: initWidget,
    version: '1.0.0',
  };
}
