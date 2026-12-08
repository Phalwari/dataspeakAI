import { useEffect, useMemo } from 'react';

export interface WidgetRuntimeConfig {
  apiBase: string;
  publicKey: string;
  themeColor: string;
  widgetTitle: string;
  welcomeMessage: string;
}

const DEFAULT_API_BASE =
  (import.meta.env.VITE_DATASPEAK_API_BASE as string | undefined)?.trim() ||
  'http://localhost:8000';

const DEFAULT_WIDGET_KEY =
  (import.meta.env.VITE_DATASPEAK_WIDGET_KEY as string | undefined)?.trim() ||
  'pk_live_cloudpulse';

export function normalizeApiBase(raw: string): string {
  const trimmed = (raw || '').trim().replace(/\/+$/, '');
  if (!trimmed) return 'http://localhost:8000';
  const hasScheme = /^https?:\/\//i.test(trimmed);
  const withScheme = hasScheme
    ? trimmed
    : /^(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/i.test(trimmed)
      ? `http://${trimmed}`
      : `https://${trimmed}`;
  if (/^https?:\/\/\d{1,3}(\.\d{1,3}){3}(:\d+)?$/i.test(withScheme)) {
    console.warn(
      `[DataSpeak Widget] API base "${withScheme}" is a bare IPv4 address. For Lightsail HTTPS, use https://<ip>.sslip.io.`
    );
  }
  return withScheme;
}

export function useDataSpeakWidget(
  options: Omit<WidgetRuntimeConfig, 'apiBase' | 'publicKey'>
): WidgetRuntimeConfig {
  const config = useMemo<WidgetRuntimeConfig>(() => {
    const params = new URLSearchParams(window.location.search);
    const apiOverride = params.get('api')?.trim();
    const keyOverride = params.get('key')?.trim();

    return {
      apiBase: normalizeApiBase(apiOverride || DEFAULT_API_BASE),
      publicKey: keyOverride || DEFAULT_WIDGET_KEY,
      themeColor: options.themeColor,
      widgetTitle: options.widgetTitle,
      welcomeMessage: options.welcomeMessage,
    };
  }, [options.themeColor, options.widgetTitle, options.welcomeMessage]);

  useEffect(() => {
    if (!config.publicKey) return;

    const existing = document.getElementById('dataspeak-widget-loader');
    if (existing) return;

    const script = document.createElement('script');
    script.id = 'dataspeak-widget-loader';
    script.src = `${config.apiBase}/widget.js`;
    script.async = true;
    script.setAttribute('data-key', config.publicKey);
    script.setAttribute('data-api', config.apiBase);
    script.setAttribute('data-theme', config.themeColor);
    script.setAttribute('data-title', config.widgetTitle);
    script.setAttribute('data-welcome', config.welcomeMessage);
    script.setAttribute('data-position', 'bottom-right');

    document.body.appendChild(script);
    // Intentionally keep script mounted across React 18 StrictMode double-invocations
  }, [config]);

  return config;
}
