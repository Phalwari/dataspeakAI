/**
 * Platform Superadmin console contracts and pure helpers (Phase FE-1).
 * Mirrors backend/schemas.py FE-1.1-A models. Kept free of React so it can be
 * unit-tested directly.
 */

export const MIN_REASON_LENGTH = 3;
export const MAX_REASON_LENGTH = 2000;

export type TenantStatus = "active" | "suspended";

export interface TenantItem {
  id: number;
  company: string;
  email: string;
  plan: string;
  queries: number;
  databases: number;
  users_count: number;
  status: string;
  joined: string;
  usage: number;
  suspended_at?: string | null;
  period_tokens?: number;
  period_cost_usd?: number;
  quota_source?: string;
  subscription_status?: string | null;
  cancel_at_period_end?: boolean;
  current_period_end?: string | null;
  widgets_count?: number;
  voice_enabled?: boolean;
  connectors_count?: number;
  billing_attention_30d?: boolean;
  period_queries?: number;
  monthly_query_limit?: number | null;
  queries_remaining?: number | null;
  billable_units_used?: number;
  billable_units_limit?: number;
  billable_units_remaining?: number;
  voice_minutes_used?: number;
}

export type TenantFilterKey =
  | "all"
  | "trialing"
  | "billing_attention"
  | "near_limit"
  | "suspended_cancelled";

export interface PlatformOverview {
  tenants: {
    total: number;
    active: number;
    trialing: number;
    suspended: number;
  };
  capabilities: {
    total_enabled: number;
    databases: number;
    widgets: number;
    voice_configs: number;
    connectors: number;
  };
  new_this_month: { count: number };
  billing_attention_30d: { count: number };
  near_quota_limit: { count: number };
  operational_alerts: {
    total: number;
    llm_keys_in_cooldown: number;
    failed_connector_syncs: number;
  };
  suspended_or_cancelled: {
    total: number;
    suspended: number;
    cancelled: number;
  };
}

export interface PlatformTeamMember {
  id: number;
  email: string;
  full_name: string | null;
  platform_role: "superadmin" | "support";
  is_active: boolean;
  created_at: string | null;
}

export interface PlatformTeamCreateResponse {
  member: PlatformTeamMember;
  temporary_password: string | null;
  email_sent: boolean;
}

export interface TenantLimits {
  plan: string | null;
  token_limit: number;
  billable_units_limit: number;
  monthly_query_limit: number | null;
  monthly_voice_minutes_limit: number | null;
  max_databases: number | null;
  quota_source: string;
}

export interface TenantDetail {
  id: number;
  company: string;
  status: TenantStatus;
  suspended_at: string | null;
  suspended_reason: string | null;
  created_at: string | null;
  billing_period: string;
  limits: TenantLimits;
  period_usage: {
    tokens: number;
    billable_units: number;
    cost_usd: number;
    queries: number;
    voice_minutes?: number;
  };
  quota_remaining?: {
    queries_remaining: number | null;
    billable_units_remaining: number;
    tokens_remaining: number;
    databases_remaining: number | null;
    voice_minutes_remaining: number | null;
  };
  usage_percent: number;
  counts: {
    users: number;
    databases: number;
    documents: number;
    active_api_keys: number;
    enabled_widget_keys: number;
    total_queries: number;
  };
  acquisition_source?: string | null;
  acquisition_medium?: string | null;
  acquisition_campaign?: string | null;
  acquisition_referrer?: string | null;
  acquisition_landing_path?: string | null;
}

export interface AcquisitionTelemetryTotals {
  unique_visitors: number;
  pageviews: number;
  tool_runs: number;
  cta_clicks: number;
  signups: number;
  visitor_to_signup_rate_pct: number;
}

export interface AcquisitionDailyPoint {
  date: string;
  unique_visitors: number;
  pageviews: number;
  signups: number;
}

export interface AcquisitionSourceRow {
  source: string;
  visitors: number;
  pageviews: number;
  signups: number;
}

export interface AcquisitionPathRow {
  path: string;
  visitors: number;
  pageviews: number;
}

export interface AcquisitionRecentSignup {
  tenant_id: number;
  tenant_name: string;
  created_at: string | null;
  source: string | null;
  medium: string | null;
  campaign: string | null;
  referrer: string | null;
  landing_path: string | null;
}

export interface AcquisitionTelemetry {
  days: number;
  totals: AcquisitionTelemetryTotals;
  daily_series: AcquisitionDailyPoint[];
  top_sources: AcquisitionSourceRow[];
  top_paths: AcquisitionPathRow[];
  recent_signups: AcquisitionRecentSignup[];
}

export interface AdminTenantUser {
  id: number;
  email: string;
  full_name: string | null;
  role: string | null;
  is_active: boolean;
  is_verified: boolean;
  created_at: string | null;
}

export interface AdminTenantBilling {
  tenant_id: number;
  plan_tier: string;
  plan_display_name: string;
  subscription_status: string | null;
  current_period_end: string | null;
  grace_period_ends_at: string | null;
  cancel_at_period_end: boolean;
  checkout_mode: string | null;
  quota_source: string;
  billing_period: string;
  period_cost_usd: number;
  period_tokens: number;
  period_billable_units: number;
}

export interface AdminTenantDiagnostics {
  failed_connector_syncs_7d: number;
  recent_connector_failures: {
    sync_run_id: number;
    installation_id: number;
    provider: string;
    status: string;
    error_summary: string | null;
    started_at: string | null;
  }[];
  failed_queries_7d: number;
  open_voice_escalations: number;
  active_databases: number;
  total_documents: number;
}

export interface PlatformAnnouncement {
  id: number;
  title: string;
  message: string;
  severity: "info" | "warning" | "maintenance";
  is_active: boolean;
  starts_at: string | null;
  ends_at: string | null;
  created_by_user_id: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface LlmKeyHealth {
  masked_key: string;
  provider: string | null;
  success: number;
  rate_limited: number;
  failures: number;
  in_cooldown: boolean;
  cooldown_remaining_sec: number;
}

export interface LlmTelemetry {
  gateway: {
    total_requests: number;
    total_tokens: Record<string, number>;
    latency_ms: Record<string, number>;
    ttft_ms: Record<string, number>;
    error_count: number;
    error_rate: number;
    errors_by_status: Record<string, number>;
    requests_by_tier: Record<string, number>;
    requests_by_provider: Record<string, number>;
    keys: { total_tracked: number; active: number; in_cooldown: number; details: LlmKeyHealth[] };
  };
  daily_usage: { date: string; tokens: number; cost_usd: number }[];
  period_cost_usd: number;
  period_tokens: number;
  billing_period: string;
}

export type PlatformAdminAction =
  | "tenant.suspend"
  | "tenant.reactivate"
  | "tenant.quota_override"
  | "tenant.revoke_keys"
  | "tenant.rebuild_index"
  | "tenant.user_revoke_sessions"
  | "tenant.plan_update"
  | "team.member_created"
  | "team.role_updated"
  | "team.deactivated"
  | "team.reactivated"
  | "team.password_reset"
  | "team.revoke_sessions"
  | "platform.announcement_create"
  | "platform.announcement_update";

export const ADMIN_ACTIONS: PlatformAdminAction[] = [
  "tenant.suspend",
  "tenant.reactivate",
  "tenant.quota_override",
  "tenant.revoke_keys",
  "tenant.rebuild_index",
  "tenant.user_revoke_sessions",
  "tenant.plan_update",
  "team.member_created",
  "team.role_updated",
  "team.deactivated",
  "team.reactivated",
  "team.password_reset",
  "team.revoke_sessions",
  "platform.announcement_create",
  "platform.announcement_update",
];

export interface AuditLogItem {
  id: number;
  actor_user_id: number | null;
  actor_email: string | null;
  action: string;
  target_tenant_id: number | null;
  target_resource: string | null;
  reason: string;
  metadata_json: Record<string, unknown> | null;
  created_at: string | null;
}

export interface AuditLogPage {
  items: AuditLogItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface QuotaOverrideInput {
  monthly_query_limit: number | null;
  monthly_voice_minutes_limit: number | null;
  max_databases: number | null;
}

export interface AdminActionRequest {
  path: string;
  method: "POST" | "PUT";
  body: Record<string, unknown>;
}

export const ACTION_LABELS: Record<PlatformAdminAction, string> = {
  "tenant.suspend": "Suspend tenant",
  "tenant.reactivate": "Reactivate tenant",
  "tenant.quota_override": "Quota override",
  "tenant.revoke_keys": "Revoke all keys",
  "tenant.rebuild_index": "Rebuild index",
  "tenant.user_revoke_sessions": "Force logout user",
  "tenant.plan_update": "Plan / trial updated",
  "team.member_created": "Team member created",
  "team.role_updated": "Team role updated",
  "team.deactivated": "Team member deactivated",
  "team.reactivated": "Team member reactivated",
  "team.password_reset": "Team password reset",
  "team.revoke_sessions": "Force logout staff",
  "platform.announcement_create": "Announcement created",
  "platform.announcement_update": "Announcement updated",
};

/** Same rule as the backend `AdminActionRequest` validator. */
export function isValidReason(reason: string | null | undefined): boolean {
  const trimmed = (reason ?? "").trim();
  return trimmed.length >= MIN_REASON_LENGTH && trimmed.length <= MAX_REASON_LENGTH;
}

/** Parse an optional non-negative integer limit; blank means "no override". Returns NaN when invalid. */
export function parseLimit(value: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  if (!/^\d+$/.test(trimmed)) return Number.NaN;
  return Number(trimmed);
}

/**
 * Build the HTTP request for a superadmin mutation, or `null` when the input is
 * invalid (blank reason or malformed quota). The UI never sends a request that
 * this function rejects.
 */
export function buildAdminActionRequest(
  action: PlatformAdminAction,
  tenantId: number,
  reason: string,
  quota?: QuotaOverrideInput,
): AdminActionRequest | null {
  if (!Number.isInteger(tenantId) || tenantId <= 0 || !isValidReason(reason)) return null;
  const base = `/api/admin/tenants/${tenantId}`;
  const cleanReason = reason.trim();
  switch (action) {
    case "tenant.suspend":
      return { path: `${base}/suspend`, method: "POST", body: { reason: cleanReason } };
    case "tenant.reactivate":
      return { path: `${base}/reactivate`, method: "POST", body: { reason: cleanReason } };
    case "tenant.revoke_keys":
      return { path: `${base}/revoke-keys`, method: "POST", body: { reason: cleanReason } };
    case "tenant.rebuild_index":
      return { path: `${base}/rebuild-index`, method: "POST", body: { reason: cleanReason } };
    case "tenant.quota_override": {
      if (!quota) return null;
      const values = [quota.monthly_query_limit, quota.monthly_voice_minutes_limit, quota.max_databases];
      if (values.some((v) => v !== null && (!Number.isInteger(v) || v < 0))) return null;
      return {
        path: `${base}/quota-override`,
        method: "PUT",
        body: { ...quota, reason: cleanReason },
      };
    }
    default:
      return null;
  }
}

/** Builds the audit-log query string; omits empty filters. */
export function buildAuditLogQuery(params: {
  limit: number;
  offset: number;
  action?: string;
  targetTenantId?: number | null;
  actorEmail?: string;
  fromDate?: string;
  toDate?: string;
}): string {
  const qs = new URLSearchParams();
  qs.set("limit", String(params.limit));
  qs.set("offset", String(Math.max(0, params.offset)));
  if (params.action) qs.set("action", params.action);
  if (params.targetTenantId) qs.set("target_tenant_id", String(params.targetTenantId));
  if (params.actorEmail?.trim()) qs.set("actor_email", params.actorEmail.trim());
  if (params.fromDate?.trim()) qs.set("from_date", params.fromDate.trim());
  if (params.toDate?.trim()) qs.set("to_date", params.toDate.trim());
  return `/api/admin/audit-logs?${qs.toString()}`;
}

/** Builds the authenticated audit-log export path (CSV or JSON). */
export function buildAuditExportUrl(params: {
  format: "csv" | "json";
  action?: string;
  targetTenantId?: number | null;
  actorEmail?: string;
  fromDate?: string;
  toDate?: string;
}): string {
  const qs = new URLSearchParams();
  qs.set("format", params.format);
  if (params.action) qs.set("action", params.action);
  if (params.targetTenantId) qs.set("target_tenant_id", String(params.targetTenantId));
  if (params.actorEmail?.trim()) qs.set("actor_email", params.actorEmail.trim());
  if (params.fromDate?.trim()) qs.set("from_date", params.fromDate.trim());
  if (params.toDate?.trim()) qs.set("to_date", params.toDate.trim());
  return `/api/admin/audit-logs/export?${qs.toString()}`;
}

export function formatUsd(value: number | null | undefined): string {
  const v = Number(value ?? 0);
  const digits = v !== 0 && Math.abs(v) < 1 ? 4 : 2;
  return `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: digits })}`;
}

export function formatNumber(value: number | null | undefined): string {
  return Number(value ?? 0).toLocaleString("en-US");
}

export function formatPercent(rate: number | null | undefined): string {
  return `${(Number(rate ?? 0) * 100).toFixed(1)}%`;
}

/** Extracts a human message from a FastAPI error body (string, {code,message}, or 422 list). */
export function apiErrorMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string };
    return first?.msg || fallback;
  }
  if (detail && typeof detail === "object") {
    const d = detail as { message?: string; code?: string };
    return d.message || d.code || fallback;
  }
  return fallback;
}

export function isWritesDisabledError(body: unknown): boolean {
  const detail = (body as { detail?: unknown } | null)?.detail;
  return !!detail && typeof detail === "object" && (detail as { code?: string }).code === "SUPERADMIN_WRITES_DISABLED";
}
