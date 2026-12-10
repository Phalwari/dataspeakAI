import { h, render } from 'preact';
import { WidgetConfig, fetchWidgetConfig, parsePreviewSession, setPreviewSession, mergeWidgetConfig } from './api';
import { createWidgetHost } from './host';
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
  let welcomeDelay = 1;
  let soundEnabled = false;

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
      welcomeDelay,
      soundEnabled,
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

  const hostInstance = createWidgetHost(config.themeColor, config.position);

  // Mount UI immediately
  render(h(WidgetApp, { initialConfig: config }), hostInstance.mountContainer);

  // Asynchronously apply the saved server branding (colour, position, title,
  // greeting, delay, sound); script-tag attributes still take precedence.
  fetchWidgetConfig(config.apiBase, config.publicKey)
    .then((serverCfg) => {
      const merged = mergeWidgetConfig(config, serverCfg, explicitConfig);
      hostInstance.updateStyles(merged.themeColor, merged.position);
      render(h(WidgetApp, { initialConfig: merged }), hostInstance.mountContainer);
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
