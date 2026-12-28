import { normalizeAppearance, type WidgetAppearance } from '../widget/appearance';

export function buildEmbedCss(themeMode: 'light' | 'dark' = 'light', rawAppearance?: unknown): string {
  const a: WidgetAppearance = normalizeAppearance(rawAppearance);
  const dark = themeMode === 'dark';
  const bg = dark ? '#0A0D12' : '#F8F9FB';
  const card = dark ? '#11161F' : '#FFFFFF';
  const border = dark ? '#1F2737' : '#E2E6EF';
  const fg = dark ? '#EEF2F8' : '#0B0F19';
  const muted = dark ? '#94A3B8' : '#4E586D';
  const primary = a.colors?.primary || (dark ? '#38BDF8' : '#0B7285');
  const radius = `${Math.max(4, Math.min(20, a.shape?.panel_radius ?? 10))}px`;

  return `
    :host {
      display: block;
      font-family: "IBM Plex Sans", system-ui, -apple-system, sans-serif;
      color: ${fg};
      box-sizing: border-box;
    }
    *, *::before, *::after { box-sizing: border-box; }
    .ds-root {
      background: ${bg};
      border: 1px solid ${border};
      border-radius: ${radius};
      padding: 16px;
      color: ${fg};
    }
    .ds-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
    }
    .ds-title {
      font-size: 13px;
      font-weight: 600;
      letter-spacing: -0.01em;
      margin: 0;
    }
    .ds-badge {
      font-size: 11px;
      font-weight: 500;
      color: ${muted};
      border: 1px solid ${border};
      border-radius: 999px;
      padding: 2px 8px;
      background: ${card};
    }
    .ds-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
      gap: 12px;
    }
    .ds-card {
      background: ${card};
      border: 1px solid ${border};
      border-radius: ${radius};
      padding: 14px;
    }
    .ds-kpi-label {
      font-size: 12px;
      color: ${muted};
      margin: 0 0 6px;
    }
    .ds-kpi-value {
      font-size: 24px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.02em;
      margin: 0;
      color: ${fg};
    }
    .ds-kpi-unit {
      font-size: 12px;
      font-weight: 500;
      color: ${muted};
      margin-left: 4px;
    }
    .ds-form {
      display: flex;
      gap: 8px;
    }
    .ds-input {
      flex: 1;
      height: 38px;
      padding: 0 12px;
      border-radius: 8px;
      border: 1px solid ${border};
      background: ${card};
      color: ${fg};
      font-size: 13px;
      outline: none;
    }
    .ds-input:focus {
      border-color: ${primary};
      box-shadow: 0 0 0 2px color-mix(in srgb, ${primary} 22%, transparent);
    }
    .ds-btn {
      height: 38px;
      padding: 0 14px;
      border-radius: 8px;
      border: 1px solid transparent;
      background: ${primary};
      color: ${dark ? '#061018' : '#FFFFFF'};
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }
    .ds-btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .ds-state {
      font-size: 12px;
      color: ${muted};
      padding: 12px 0;
    }
    .ds-error {
      font-size: 12px;
      color: ${dark ? '#F87171' : '#C8243F'};
      background: ${dark ? 'rgba(248,113,113,0.08)' : 'rgba(200,36,63,0.06)'};
      border: 1px solid ${dark ? 'rgba(248,113,113,0.28)' : 'rgba(200,36,63,0.2)'};
      border-radius: 8px;
      padding: 10px 12px;
      margin-top: 10px;
    }
    .ds-answer {
      margin-top: 12px;
      background: ${card};
      border: 1px solid ${border};
      border-radius: ${radius};
      padding: 12px;
      font-size: 13px;
    }
    .ds-table-wrap {
      overflow-x: auto;
      margin-top: 8px;
    }
    table.ds-table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12px;
      font-family: "JetBrains Mono", ui-monospace, monospace;
    }
    table.ds-table th, table.ds-table td {
      text-align: left;
      padding: 6px 8px;
      border-bottom: 1px solid ${border};
      font-variant-numeric: tabular-nums;
    }
    table.ds-table th {
      color: ${muted};
      font-weight: 600;
    }
    .ds-footer {
      margin-top: 12px;
      padding-top: 8px;
      border-top: 1px solid ${border};
      font-size: 11px;
      color: ${muted};
      text-align: right;
    }
    .ds-footer a {
      color: inherit;
      font-weight: 600;
      text-decoration: none;
    }
    .ds-footer a:hover {
      color: ${primary};
      text-decoration: underline;
    }
  `;
}
