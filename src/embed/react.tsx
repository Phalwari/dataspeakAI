import { createElement, useEffect, useRef } from 'react';

export interface DataSpeakKpiDashboardProps {
  apiBase: string;
  sessionToken: string;
  dashboardId?: number | null;
  title?: string;
  theme?: 'light' | 'dark';
  className?: string;
}

export function DataSpeakKpiDashboard({
  apiBase,
  sessionToken,
  dashboardId,
  title,
  theme = 'light',
  className,
}: DataSpeakKpiDashboardProps) {
  const ref = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.setAttribute('api-base', apiBase);
    el.setAttribute('session-token', sessionToken);
    if (dashboardId !== undefined && dashboardId !== null) {
      el.setAttribute('dashboard-id', String(dashboardId));
    } else {
      el.removeAttribute('dashboard-id');
    }
    if (title) el.setAttribute('title', title);
    el.setAttribute('theme', theme);
  }, [apiBase, sessionToken, dashboardId, title, theme]);

  return createElement('dataspeak-kpi-dashboard', { ref, class: className });
}

export interface DataSpeakAskBarProps {
  apiBase: string;
  sessionToken: string;
  placeholder?: string;
  theme?: 'light' | 'dark';
  className?: string;
}

export function DataSpeakAskBar({
  apiBase,
  sessionToken,
  placeholder,
  theme = 'light',
  className,
}: DataSpeakAskBarProps) {
  const ref = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.setAttribute('api-base', apiBase);
    el.setAttribute('session-token', sessionToken);
    if (placeholder) el.setAttribute('placeholder', placeholder);
    el.setAttribute('theme', theme);
  }, [apiBase, sessionToken, placeholder, theme]);

  return createElement('dataspeak-ask-bar', { ref, class: className });
}
