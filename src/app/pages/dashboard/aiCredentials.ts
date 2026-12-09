/**
 * AI Credentials helpers: types, labels and request builders.
 *
 * System keys are the default. An organization can switch to its own keys and a
 * member can use personal keys for their own requests. Builders return `null`
 * for input the UI must not send (same contract as FE-1/FE-2 helpers).
 */
import type { ByokProvider } from "../../components/ProviderLogo";

export type KeyScope = "org" | "me";
export type OrgKeyMode = "system" | "own";
export type MemberKeyMode = "inherit" | "own";
export type KeyStatus = "active" | "paused" | "cooling_down" | "invalid";

export interface AICredential {
  id: number;
  scope: "organization" | "personal";
  provider: ByokProvider;
  label: string | null;
  masked_key: string;
  base_url: string | null;
  model: string | null;
  status: KeyStatus;
  priority: number;
  is_default: boolean;
  last_validated_at: string | null;
  last_used_at: string | null;
  cooldown_until: string | null;
  last_error: string | null;
  created_at: string | null;
}

export interface AICredentialConfig {
  org_mode: OrgKeyMode;
  byok_fallback_to_system: boolean;
  strict_privacy_mode: boolean;
  my_mode: MemberKeyMode;
  can_manage_org: boolean;
  providers: ByokProvider[];
  max_keys_per_provider: number;
  org_key_count: number;
  org_active_key_count: number;
  my_key_count: number;
  my_active_key_count: number;
}

export interface UsageReport {
  period_days: number;
  totals: {
    requests: number;
    successful_requests: number;
    failed_requests: number;
    total_tokens: number;
    average_latency_ms: number;
    success_rate: number;
  };
  by_source: { system: number; organization: number; personal: number };
  daily: { date: string; requests: number; tokens: number; errors: number; own_key_requests: number }[];
  by_key: {
    credential_id: number | null;
    key_source: string;
    provider: string;
    label: string;
    masked_key: string;
    requests: number;
    tokens: number;
    errors: number;
  }[];
}

export const STATUS_META: Record<KeyStatus, { label: string; className: string; dot: string }> = {
  active: {
    label: "Active",
    className: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    dot: "bg-emerald-500",
  },
  paused: {
    label: "Paused",
    className: "bg-muted text-muted-foreground border-border",
    dot: "bg-muted-foreground",
  },
  cooling_down: {
    label: "Cooling down",
    className: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30",
    dot: "bg-amber-500",
  },
  invalid: {
    label: "Invalid",
    className: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30",
    dot: "bg-rose-500",
  },
};

export const KEY_SOURCE_LABELS: Record<string, string> = {
  system: "DataSpeakAI system keys",
  organization: "Organization keys",
  personal: "Personal keys",
};

/** Plain-language summary of which keys answer a member's own requests. */
export function describeKeySource(config: Pick<AICredentialConfig, "org_mode" | "my_mode" | "byok_fallback_to_system">): string {
  const org =
    config.org_mode === "own"
      ? config.byok_fallback_to_system
        ? "your organization's keys (system keys if they all fail)"
        : "your organization's keys only"
      : "DataSpeakAI system keys";
  if (config.my_mode === "own") return `Your requests use your personal keys first, then ${org}.`;
  return `Your requests use ${org}.`;
}

export interface AddKeyInput {
  scope: KeyScope;
  provider: ByokProvider;
  apiKey: string;
  label?: string;
  baseUrl?: string;
  model?: string;
  makeDefault?: boolean;
}

/** Build the POST /keys body, or null when the input must not be sent. */
export function buildAddKeyRequest(input: AddKeyInput): Record<string, unknown> | null {
  const apiKey = input.apiKey.trim();
  if (apiKey.length < 8) return null;
  const baseUrl = (input.baseUrl ?? "").trim();
  if (input.provider === "custom" && !/^https?:\/\//i.test(baseUrl)) return null;
  const model = (input.model ?? "").trim();
  if (input.provider === "azure" && (!/^https:\/\//i.test(baseUrl) || !model)) return null;
  const body: Record<string, unknown> = {
    scope: input.scope,
    provider: input.provider,
    api_key: apiKey,
    label: (input.label ?? "").trim() || null,
    make_default: Boolean(input.makeDefault),
  };
  if (baseUrl) body.base_url = baseUrl;
  if (model) body.model = model;
  return body;
}

/** Build the PUT /mode body, or null for a mode that does not belong to the scope. */
export function buildModeRequest(
  scope: KeyScope,
  mode: OrgKeyMode | MemberKeyMode,
  extra: { byok_fallback_to_system?: boolean; strict_privacy_mode?: boolean } = {},
): Record<string, unknown> | null {
  const allowed = scope === "org" ? ["system", "own"] : ["inherit", "own"];
  if (!allowed.includes(mode)) return null;
  return { scope, mode, ...extra };
}

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem("token");
  return { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* keep default */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function createAICredentialsApi(baseUrl: string) {
  const url = (path: string) => `${baseUrl}/api/ai-credentials${path}`;
  return {
    config: () => fetch(url("/config"), { headers: authHeaders() }).then((r) => parse<AICredentialConfig>(r)),
    setMode: (body: Record<string, unknown>) =>
      fetch(url("/mode"), { method: "PUT", headers: authHeaders(), body: JSON.stringify(body) }).then((r) =>
        parse<AICredentialConfig>(r),
      ),
    keys: (scope: KeyScope) =>
      fetch(url(`/keys?scope=${scope}`), { headers: authHeaders() }).then((r) =>
        parse<{ credentials: AICredential[] }>(r),
      ),
    addKey: (body: Record<string, unknown>) =>
      fetch(url("/keys"), { method: "POST", headers: authHeaders(), body: JSON.stringify(body) }).then((r) =>
        parse<{ credential: AICredential }>(r),
      ),
    updateKey: (id: number, body: Record<string, unknown>) =>
      fetch(url(`/keys/${id}`), { method: "PATCH", headers: authHeaders(), body: JSON.stringify(body) }).then((r) =>
        parse<{ credential: AICredential }>(r),
      ),
    validateKey: (id: number) =>
      fetch(url(`/keys/${id}/validate`), { method: "POST", headers: authHeaders() }).then((r) =>
        parse<{ credential: AICredential }>(r),
      ),
    deleteKey: (id: number) =>
      fetch(url(`/keys/${id}`), { method: "DELETE", headers: authHeaders() }).then((r) => parse<{ message: string }>(r)),
    usage: (scope: KeyScope, days: number) =>
      fetch(url(`/usage?scope=${scope}&days=${days}`), { headers: authHeaders() }).then((r) => parse<UsageReport>(r)),
  };
}
