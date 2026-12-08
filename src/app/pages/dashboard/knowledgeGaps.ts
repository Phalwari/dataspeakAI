// Phase FE-2 — Knowledge Gap triage contracts (pure helpers; no React).
import { API_BASE_URL } from "../../config/api";

export type KnowledgeGapChannel = "dashboard" | "widget" | "voice";
export type KnowledgeGapVisibility = "internal" | "public";
export type KnowledgeGapStatus = "open" | "resolved" | "dismissed";

export interface KnowledgeGap {
  id: number;
  tenant_id: number;
  scrubbed_question: string;
  source_channel: KnowledgeGapChannel;
  capture_reason: string;
  visibility: KnowledgeGapVisibility;
  occurrence_count: number;
  status: KnowledgeGapStatus;
  curated_answer?: string | null;
  resolved_document_id?: number | null;
  last_seen_at?: string | null;
  resolved_at?: string | null;
}

export interface KnowledgeGapPage {
  items: KnowledgeGap[];
  total: number;
  limit: number;
  offset: number;
}

export interface ResolveRequest {
  answer_markdown: string;
  visibility: KnowledgeGapVisibility;
  question_override?: string;
}

export const MAX_ANSWER_CHARS = 20000;

export function channelLabel(channel: KnowledgeGapChannel | string): string {
  if (channel === "widget") return "Widget";
  if (channel === "voice") return "Voice";
  return "Dashboard";
}

export function visibilityLabel(visibility: KnowledgeGapVisibility): string {
  return visibility === "public" ? "Public — Widget & Voice" : "Internal only";
}

/** Returns null when the answer is blank or too long: the UI never sends what it rejects. */
export function buildResolveRequest(
  answer: string,
  visibility: KnowledgeGapVisibility,
  question?: string,
): ResolveRequest | null {
  const trimmed = (answer || "").trim();
  if (!trimmed || trimmed.length > MAX_ANSWER_CHARS) return null;
  if (visibility !== "public" && visibility !== "internal") return null;
  const req: ResolveRequest = { answer_markdown: trimmed, visibility };
  const q = (question || "").trim();
  if (q) req.question_override = q;
  return req;
}

export function formatLastSeen(value?: string | null): string {
  if (!value) return "—";
  // Backend timestamps are UTC; naive ones carry no offset, so treat them as UTC.
  const hasZone = /(?:[zZ]|[+-]\d{2}:?\d{2})$/.test(value);
  const d = new Date(hasZone ? value : `${value}Z`);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
}

function headers(): Record<string, string> {
  return {
    "Content-Type": "application/json",
    Authorization: `Bearer ${localStorage.getItem("token") || ""}`,
  };
}

async function errorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    /* ignore */
  }
  return fallback;
}

export async function fetchKnowledgeGaps(status: KnowledgeGapStatus = "open"): Promise<KnowledgeGapPage> {
  const res = await fetch(`${API_BASE_URL}/api/knowledge-gaps?status=${status}&limit=100`, { headers: headers() });
  if (!res.ok) throw new Error(await errorDetail(res, "Failed to load knowledge gaps"));
  return res.json();
}

export async function resolveKnowledgeGap(id: number, body: ResolveRequest): Promise<{ index_status: string }> {
  const res = await fetch(`${API_BASE_URL}/api/knowledge-gaps/${id}/resolve`, {
    method: "POST",
    headers: headers(),
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await errorDetail(res, "Failed to add the answer to the knowledge base"));
  return res.json();
}

export async function dismissKnowledgeGap(id: number): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/knowledge-gaps/${id}/dismiss`, { method: "POST", headers: headers() });
  if (!res.ok) throw new Error(await errorDetail(res, "Failed to dismiss the knowledge gap"));
}
