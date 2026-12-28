/** @jsxImportSource preact */
import { useEffect, useState } from 'preact/hooks';
import { fetchEmbedKpis, readShowBrandingClaim, type EmbedKpiItem } from './client';

export interface KpiDashboardProps {
  apiBase: string;
  sessionToken: string;
  dashboardId?: number | null;
  title?: string;
}

function formatValue(val: number | string | null): string {
  if (val === null || val === undefined) return '—';
  if (typeof val === 'number') {
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(val);
  }
  return String(val);
}

export function KpiDashboard({ apiBase, sessionToken, dashboardId, title = 'KPI Overview' }: KpiDashboardProps) {
  const [kpis, setKpis] = useState<EmbedKpiItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showBranding, setShowBranding] = useState<boolean | null>(() => readShowBrandingClaim(sessionToken));

  useEffect(() => {
    setShowBranding(readShowBrandingClaim(sessionToken));
  }, [sessionToken]);

  useEffect(() => {
    if (!apiBase || !sessionToken) return;
    let active = true;
    setLoading(true);
    setError(null);
    fetchEmbedKpis(apiBase, sessionToken, dashboardId)
      .then((data) => {
        if (active) {
          setKpis(data.kpis || []);
          if (typeof data.show_branding === 'boolean') {
            setShowBranding(data.show_branding);
          }
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [apiBase, sessionToken, dashboardId]);

  return (
    <div className="ds-root">
      <div className="ds-header">
        <h3 className="ds-title">{title}</h3>
        <span className="ds-badge">RLS-Scoped</span>
      </div>
      {!sessionToken && <div className="ds-state">Waiting for verified embed session token.</div>}
      {loading && <div className="ds-state">Loading metrics…</div>}
      {error && <div className="ds-error">{error}</div>}
      {!loading && !error && sessionToken && kpis.length === 0 && (
        <div className="ds-state">No KPIs available for this scope.</div>
      )}
      {!loading && !error && kpis.length > 0 && (
        <div className="ds-grid">
          {kpis.map((item) => (
            <div className="ds-card" key={item.id}>
              <p className="ds-kpi-label">{item.label}</p>
              <p className="ds-kpi-value">
                {formatValue(item.value)}
                {item.unit ? <span className="ds-kpi-unit">{item.unit}</span> : null}
              </p>
            </div>
          ))}
        </div>
      )}
      {showBranding === true && (
        <div className="ds-footer">
          Powered by{' '}
          <a
            href="https://www.dataspeak.live/?utm_source=embed_bi&utm_medium=powered_by"
            target="_blank"
            rel="noopener noreferrer"
          >
            DataSpeakAI
          </a>
        </div>
      )}
    </div>
  );
}
