export interface EmbedKpiItem {
  id: number;
  label: string;
  value: number | string | null;
  unit?: string | null;
  sql_preview?: string;
}

export interface EmbedKpiResponse {
  kpis: EmbedKpiItem[];
  count: number;
  appearance?: Record<string, unknown> | null;
}

export interface EmbedAskResponse {
  question: string;
  answer: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  sql_preview?: string;
}

function buildUrl(apiBase: string, path: string): string {
  const base = (apiBase || '').trim().replace(/\/+$/, '');
  return `${base}${path}`;
}

export async function fetchEmbedKpis(
  apiBase: string,
  sessionToken: string,
  dashboardId?: number | null,
  limit = 12,
): Promise<EmbedKpiResponse> {
  const res = await fetch(buildUrl(apiBase, '/api/embed/kpis'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${sessionToken}`,
    },
    body: JSON.stringify({
      dashboard_id: dashboardId ?? null,
      limit,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(err?.detail || `Failed to load KPIs (${res.status})`);
  }
  return res.json();
}

export async function askEmbedQuestion(
  apiBase: string,
  sessionToken: string,
  question: string,
): Promise<EmbedAskResponse> {
  const res = await fetch(buildUrl(apiBase, '/api/embed/ask'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${sessionToken}`,
    },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: `HTTP ${res.status}` }));
    throw new Error(err?.detail || `Query failed (${res.status})`);
  }
  return res.json();
}
