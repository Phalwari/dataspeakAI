import { useEffect, useState } from "react";
import { toast } from "sonner";
import {
  Check,
  Copy,
  Download,
  FileSearch,
  KeyRound,
  Plus,
  RefreshCw,
  Shield,
  ShieldAlert,
  Trash2,
  UserX,
  Users,
} from "lucide-react";
import { API_BASE_URL } from "../../config/api";
import { PageHeader, PageShell } from "../../components/shell/PageShell";
import {
  CANONICAL_TENANT_ROLES,
  formatRoleName,
  getRoleDescription,
} from "../../utils/permissions";

export type EnterpriseIdentityTab = "oidc" | "scim" | "audit";

export interface OIDCProvider {
  id: number;
  name: string;
  slug: string;
  issuer_url: string;
  client_id: string;
  has_client_secret: boolean;
  authorization_endpoint?: string | null;
  token_endpoint?: string | null;
  jwks_uri?: string | null;
  scopes: string;
  allowed_domains: string[];
  group_role_mapping: Record<string, string>;
  default_role: string;
  enforce_sso: boolean;
  is_enabled: boolean;
  created_at: string;
}

export interface ScimToken {
  id: number;
  name: string;
  token_prefix: string;
  created_at: string;
  last_used_at?: string | null;
  is_active?: boolean;
}

export interface TenantMember {
  id: number;
  email: string;
  full_name?: string | null;
  role: string;
  is_active: boolean;
  is_verified: boolean;
  token_version?: number;
}

export interface AuditLogItem {
  id: number;
  tenant_id: number;
  user_id?: number | null;
  actor_email?: string | null;
  action: string;
  target_type?: string | null;
  target_id?: string | null;
  ip_address?: string | null;
  details?: Record<string, unknown> | null;
  timestamp: string;
}

export interface RecoveryCodeStatus {
  unused_codes: number;
  expires_at?: string | null;
  generated_at?: string | null;
  organization_covered: boolean;
}

export interface EnterpriseIdentityPageProps {
  initialTab?: EnterpriseIdentityTab;
  initialRecoveryStatus?: RecoveryCodeStatus | null;
  initialProviders?: OIDCProvider[];
  initialScimTokens?: ScimToken[];
  initialMembers?: TenantMember[];
  initialAuditLogs?: AuditLogItem[];
  initialAuditTotal?: number;
  initialRetentionDays?: number;
  skipInitialFetch?: boolean;
}

const VALID_ROLES = CANONICAL_TENANT_ROLES;

function getAuthToken(): string | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage.getItem("token") : null;
  } catch {
    return null;
  }
}

export function EnterpriseIdentityPage({
  initialTab = "oidc",
  initialRecoveryStatus = null,
  initialProviders = [],
  initialScimTokens = [],
  initialMembers = [],
  initialAuditLogs = [],
  initialAuditTotal = 0,
  initialRetentionDays = 90,
  skipInitialFetch = false,
}: EnterpriseIdentityPageProps) {
  const [activeTab, setActiveTab] = useState<EnterpriseIdentityTab>(initialTab);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // OIDC State
  const [providers, setProviders] = useState<OIDCProvider[]>(initialProviders);
  const [oidcLoading, setOidcLoading] = useState(!skipInitialFetch);
  const [showProviderForm, setShowProviderForm] = useState(false);
  const [editingProviderId, setEditingProviderId] = useState<number | null>(null);
  const [providerName, setProviderName] = useState("");
  const [providerSlug, setProviderSlug] = useState("");
  const [issuerUrl, setIssuerUrl] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [authEndpoint, setAuthEndpoint] = useState("");
  const [tokenEndpoint, setTokenEndpoint] = useState("");
  const [jwksUri, setJwksUri] = useState("");
  const [scopes, setScopes] = useState("openid email profile");
  const [allowedDomainsText, setAllowedDomainsText] = useState("");
  const [groupRoleMappingText, setGroupRoleMappingText] = useState(
    '{\n  "admins": "Admin",\n  "analysts": "Analyst"\n}'
  );
  const [defaultRole, setDefaultRole] = useState("Viewer");
  const [enforceSso, setEnforceSso] = useState(false);
  const [isEnabled, setIsEnabled] = useState(true);
  const [savingProvider, setSavingProvider] = useState(false);

  // Break-Glass Recovery Modal State
  const [recoveryModalOpen, setRecoveryModalOpen] = useState(false);
  const [generatingRecovery, setGeneratingRecovery] = useState(false);
  const [generatedRecovery, setGeneratedRecovery] = useState<{
    recovery_codes: string[];
    expires_at: string;
  } | null>(null);
  const [recoveryStatus, setRecoveryStatus] = useState<RecoveryCodeStatus | null>(initialRecoveryStatus);

  // SCIM & Sessions State
  const [scimTokens, setScimTokens] = useState<ScimToken[]>(initialScimTokens);
  const [members, setMembers] = useState<TenantMember[]>(initialMembers);
  const [scimLoading, setScimLoading] = useState(!skipInitialFetch);
  const [newTokenName, setNewTokenName] = useState("");
  const [creatingToken, setCreatingToken] = useState(false);
  const [oneTimeScimToken, setOneTimeScimToken] = useState<string | null>(null);
  const [revokingUserId, setRevokingUserId] = useState<number | null>(null);

  // Schedule Ownership Transfer State
  const [transferScheduleId, setTransferScheduleId] = useState("");
  const [transferNewOwnerId, setTransferNewOwnerId] = useState<string>("");
  const [transferResume, setTransferResume] = useState(true);
  const [transferringOwner, setTransferringOwner] = useState(false);

  // Audit History State
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>(initialAuditLogs);
  const [auditTotal, setAuditTotal] = useState(initialAuditTotal);
  const [retentionDays, setRetentionDays] = useState(initialRetentionDays);
  const [pruneDaysInput, setPruneDaysInput] = useState(String(initialRetentionDays));
  const [auditLoading, setAuditLoading] = useState(!skipInitialFetch);
  const [pruningAudit, setPruningAudit] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<"csv" | "json" | null>(null);

  const [filterQuery, setFilterQuery] = useState("");
  const [filterAction, setFilterAction] = useState("");
  const [filterTargetType, setFilterTargetType] = useState("");
  const [filterFromDate, setFilterFromDate] = useState("");
  const [filterToDate, setFilterToDate] = useState("");
  const [auditOffset, setAuditOffset] = useState(0);
  const auditLimit = 50;

  const scimBaseUrl = `${API_BASE_URL}/api/scim/v2`;

  const copyValue = async (label: string, value: string) => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        await navigator.clipboard.writeText(value);
      }
      setCopiedKey(label);
      toast.success(`${label} copied to clipboard`);
      setTimeout(() => setCopiedKey((prev) => (prev === label ? null : prev)), 2000);
    } catch {
      toast.error("Failed to copy to clipboard");
    }
  };

  const authHeaders = () => {
    const token = getAuthToken();
    return {
      Authorization: `Bearer ${token ?? ""}`,
      "Content-Type": "application/json",
    };
  };

  const fetchProviders = async () => {
    setOidcLoading(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/providers`, {
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        setProviders(await res.json());
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to load OIDC providers");
      }
    } catch {
      toast.error("Failed to load OIDC providers");
    } finally {
      setOidcLoading(false);
    }
  };

  const fetchRecoveryStatus = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/recovery/status`, {
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) setRecoveryStatus(await res.json());
    } catch {
      // Non-fatal: the page still works; the status line just stays hidden.
    }
  };

  const fetchScimAndMembers = async () => {
    setScimLoading(true);
    try {
      const headers = { Authorization: `Bearer ${getAuthToken() ?? ""}` };
      const [tokensRes, membersRes] = await Promise.all([
        fetch(`${API_BASE_URL}/api/enterprise/scim/tokens`, { headers }),
        fetch(`${API_BASE_URL}/api/tenant/members`, { headers }),
      ]);
      if (tokensRes.ok) setScimTokens(await tokensRes.json());
      if (membersRes.ok) setMembers(await membersRes.json());
    } catch {
      toast.error("Failed to load SCIM tokens and tenant members");
    } finally {
      setScimLoading(false);
    }
  };

  const buildAuditParams = (offsetOverride?: number) => {
    const params = new URLSearchParams();
    if (filterAction.trim()) params.set("action", filterAction.trim());
    if (filterTargetType.trim()) params.set("target_type", filterTargetType.trim());
    if (filterQuery.trim()) params.set("q", filterQuery.trim());
    if (filterFromDate) params.set("from_date", filterFromDate);
    if (filterToDate) params.set("to_date", filterToDate);
    params.set("limit", String(auditLimit));
    params.set("offset", String(offsetOverride ?? auditOffset));
    return params;
  };

  const fetchAuditLogs = async (offsetOverride?: number) => {
    setAuditLoading(true);
    try {
      const params = buildAuditParams(offsetOverride);
      const res = await fetch(`${API_BASE_URL}/api/audit-logs?${params.toString()}`, {
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        const data = await res.json();
        setAuditLogs(Array.isArray(data.items) ? data.items : []);
        setAuditTotal(typeof data.total === "number" ? data.total : 0);
        if (typeof data.retention_days === "number") {
          setRetentionDays(data.retention_days);
          setPruneDaysInput(String(data.retention_days));
        }
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to load audit logs");
      }
    } catch {
      toast.error("Failed to load audit logs");
    } finally {
      setAuditLoading(false);
    }
  };

  useEffect(() => {
    if (skipInitialFetch) return;
    fetchProviders();
    fetchRecoveryStatus();
    fetchScimAndMembers();
    fetchAuditLogs(0);
  }, [skipInitialFetch]);

  const resetProviderForm = () => {
    setEditingProviderId(null);
    setProviderName("");
    setProviderSlug("");
    setIssuerUrl("");
    setClientId("");
    setClientSecret("");
    setAuthEndpoint("");
    setTokenEndpoint("");
    setJwksUri("");
    setScopes("openid email profile");
    setAllowedDomainsText("");
    setGroupRoleMappingText('{\n  "admins": "Admin",\n  "analysts": "Analyst"\n}');
    setDefaultRole("Viewer");
    setEnforceSso(false);
    setIsEnabled(true);
    setShowProviderForm(false);
  };

  const startEditProvider = (provider: OIDCProvider) => {
    setEditingProviderId(provider.id);
    setProviderName(provider.name);
    setProviderSlug(provider.slug);
    setIssuerUrl(provider.issuer_url);
    setClientId(provider.client_id);
    // Never hydrate or retain plaintext secrets
    setClientSecret("");
    setAuthEndpoint(provider.authorization_endpoint || "");
    setTokenEndpoint(provider.token_endpoint || "");
    setJwksUri(provider.jwks_uri || "");
    setScopes(provider.scopes || "openid email profile");
    setAllowedDomainsText((provider.allowed_domains || []).join(", "));
    setGroupRoleMappingText(JSON.stringify(provider.group_role_mapping || {}, null, 2));
    setDefaultRole(provider.default_role || "Viewer");
    setEnforceSso(provider.enforce_sso);
    setIsEnabled(provider.is_enabled);
    setShowProviderForm(true);
  };

  const handleSaveProvider = async (e: React.FormEvent) => {
    e.preventDefault();
    let parsedMapping: Record<string, string> = {};
    try {
      const raw = groupRoleMappingText.trim() ? JSON.parse(groupRoleMappingText) : {};
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
        toast.error("Group role mapping must be a JSON object");
        return;
      }
      parsedMapping = raw;
    } catch {
      toast.error("Invalid JSON in group role mapping");
      return;
    }

    const allowedDomains = allowedDomainsText
      .split(",")
      .map((d) => d.trim().toLowerCase())
      .filter(Boolean);

    const payload: Record<string, unknown> = {
      name: providerName.trim(),
      slug: providerSlug.trim(),
      issuer_url: issuerUrl.trim(),
      client_id: clientId.trim(),
      authorization_endpoint: authEndpoint.trim() || null,
      token_endpoint: tokenEndpoint.trim() || null,
      jwks_uri: jwksUri.trim() || null,
      scopes: scopes.trim() || "openid email profile",
      allowed_domains: allowedDomains,
      group_role_mapping: parsedMapping,
      default_role: defaultRole,
      enforce_sso: enforceSso,
      is_enabled: isEnabled,
    };

    if (clientSecret.trim()) {
      payload.client_secret = clientSecret.trim();
    }

    setSavingProvider(true);
    try {
      const isEditing = editingProviderId !== null;
      const url = isEditing
        ? `${API_BASE_URL}/api/enterprise/oidc/providers/${editingProviderId}`
        : `${API_BASE_URL}/api/enterprise/oidc/providers`;
      const res = await fetch(url, {
        method: isEditing ? "PATCH" : "POST",
        headers: authHeaders(),
        body: JSON.stringify(payload),
      });

      if (res.ok) {
        toast.success(isEditing ? "OIDC provider updated" : "OIDC provider created");
        resetProviderForm();
        fetchProviders();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to save OIDC provider");
      }
    } catch {
      toast.error("Failed to save OIDC provider");
    } finally {
      setClientSecret("");
      setSavingProvider(false);
    }
  };

  const handleToggleEnforceSso = async (provider: OIDCProvider) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/providers/${provider.id}`, {
        method: "PATCH",
        headers: authHeaders(),
        body: JSON.stringify({ enforce_sso: !provider.enforce_sso }),
      });
      if (res.ok) {
        toast.success(
          !provider.enforce_sso ? "SSO enforcement enabled" : "SSO enforcement disabled"
        );
        fetchProviders();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to update provider");
      }
    } catch {
      toast.error("Failed to update provider");
    }
  };

  const handleDeleteProvider = async (providerId: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/providers/${providerId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        toast.success("OIDC provider deleted");
        fetchProviders();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to delete OIDC provider");
      }
    } catch {
      toast.error("Failed to delete OIDC provider");
    }
  };

  const handleGenerateRecoveryCode = async () => {
    setGeneratingRecovery(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/oidc/recovery/generate`, {
        method: "POST",
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        const data = await res.json();
        setGeneratedRecovery({
          recovery_codes: Array.isArray(data.recovery_codes) ? data.recovery_codes : [data.recovery_code],
          expires_at: data.expires_at,
        });
        setRecoveryModalOpen(true);
        fetchRecoveryStatus();
        toast.success("Break-glass recovery codes generated");
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to generate recovery codes");
      }
    } catch {
      toast.error("Failed to generate recovery codes");
    } finally {
      setGeneratingRecovery(false);
    }
  };

  const downloadRecoveryCodes = () => {
    if (!generatedRecovery) return;
    const text = [
      "DataSpeakAI break-glass recovery codes",
      `Valid until: ${new Date(generatedRecovery.expires_at).toLocaleString()}`,
      "Each code works once. Use one on the login page (Enterprise SSO > Break-glass recovery)",
      "if your identity provider is down while Enforce SSO is on. Keep this file somewhere safe.",
      "",
      ...generatedRecovery.recovery_codes,
      "",
    ].join("\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "dataspeak-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  };

  const closeRecoveryModal = () => {
    setRecoveryModalOpen(false);
    setGeneratedRecovery(null);
  };

  const handleCreateScimToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTokenName.trim()) {
      toast.error("Enter a SCIM token name");
      return;
    }
    setCreatingToken(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/scim/tokens`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ name: newTokenName.trim() }),
      });
      if (res.ok) {
        const data = await res.json();
        setOneTimeScimToken(data.token || null);
        setNewTokenName("");
        toast.success("SCIM bearer token generated");
        fetchScimAndMembers();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to create SCIM token");
      }
    } catch {
      toast.error("Failed to create SCIM token");
    } finally {
      setCreatingToken(false);
    }
  };

  const handleRevokeScimToken = async (tokenId: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/scim/tokens/${tokenId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        toast.success("SCIM token revoked");
        fetchScimAndMembers();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to revoke SCIM token");
      }
    } catch {
      toast.error("Failed to revoke SCIM token");
    }
  };

  const handleRevokeUserSessions = async (userId: number) => {
    setRevokingUserId(userId);
    try {
      const res = await fetch(`${API_BASE_URL}/api/enterprise/users/${userId}/revoke-sessions`, {
        method: "POST",
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (res.ok) {
        const data = await res.json();
        setMembers((prev) =>
          prev.map((m) => (m.id === userId ? { ...m, token_version: data.token_version } : m))
        );
        toast.success(`All active sessions revoked (token v${data.token_version})`);
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to revoke sessions");
      }
    } catch {
      toast.error("Failed to revoke sessions");
    } finally {
      setRevokingUserId(null);
    }
  };

  const handleTransferScheduleOwner = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!transferScheduleId.trim() || !transferNewOwnerId) {
      toast.error("Schedule ID and new owner are required");
      return;
    }
    setTransferringOwner(true);
    try {
      const res = await fetch(
        `${API_BASE_URL}/api/enterprise/schedules/${encodeURIComponent(
          transferScheduleId.trim()
        )}/transfer-owner`,
        {
          method: "POST",
          headers: authHeaders(),
          body: JSON.stringify({
            new_owner_id: Number(transferNewOwnerId),
            resume: transferResume,
          }),
        }
      );
      if (res.ok) {
        toast.success("Schedule ownership transferred");
        setTransferScheduleId("");
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to transfer schedule ownership");
      }
    } catch {
      toast.error("Failed to transfer schedule ownership");
    } finally {
      setTransferringOwner(false);
    }
  };

  const handleAuditFilterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setAuditOffset(0);
    fetchAuditLogs(0);
  };

  const handleClearAuditFilters = () => {
    setFilterQuery("");
    setFilterAction("");
    setFilterTargetType("");
    setFilterFromDate("");
    setFilterToDate("");
    setAuditOffset(0);
    setTimeout(() => fetchAuditLogs(0), 0);
  };

  const handleExportAuditLogs = async (format: "csv" | "json") => {
    setExportingFormat(format);
    try {
      const params = buildAuditParams(0);
      params.delete("limit");
      params.delete("offset");
      params.set("format", format);
      const res = await fetch(`${API_BASE_URL}/api/audit-logs/export?${params.toString()}`, {
        headers: { Authorization: `Bearer ${getAuthToken() ?? ""}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || `Failed to export ${format.toUpperCase()}`);
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `audit-logs.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      toast.success(`Exported audit logs as ${format.toUpperCase()}`);
    } catch {
      toast.error(`Failed to export ${format.toUpperCase()}`);
    } finally {
      setExportingFormat(null);
    }
  };

  const handlePruneAuditLogs = async (e: React.FormEvent) => {
    e.preventDefault();
    const days = Number(pruneDaysInput);
    if (!Number.isFinite(days) || days < 7 || days > 3650) {
      toast.error("Retention days must be between 7 and 3650");
      return;
    }
    setPruningAudit(true);
    try {
      const res = await fetch(`${API_BASE_URL}/api/audit-logs/retention/prune`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ retention_days: days }),
      });
      if (res.ok) {
        const data = await res.json();
        setRetentionDays(days);
        toast.success(
          `Pruned ${data.deleted_count ?? 0} audit records older than ${days} days`
        );
        fetchAuditLogs(0);
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.detail || "Failed to prune audit logs");
      }
    } catch {
      toast.error("Failed to prune audit logs");
    } finally {
      setPruningAudit(false);
    }
  };

  return (
    <PageShell className="max-w-6xl">
      <PageHeader
        title="Enterprise Identity & Audit"
        subtitle="Configure OIDC Single Sign-On, SCIM 2.0 provisioning, active session revocation, and tamper-sanitized audit history."
        icon={<KeyRound className="w-5 h-5" />}
      />

      {/* Tabs Navigation */}
      <div
        role="tablist"
        aria-label="Enterprise identity sections"
        className="flex flex-wrap gap-2 border-b pb-2"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "oidc"}
          onClick={() => setActiveTab("oidc")}
          className={`inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-md transition-colors ${
            activeTab === "oidc"
              ? "bg-primary text-primary-foreground"
              : "bg-background border hover:bg-muted"
          }`}
        >
          <Shield className="w-4 h-4" />
          OIDC SSO
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "scim"}
          onClick={() => setActiveTab("scim")}
          className={`inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-md transition-colors ${
            activeTab === "scim"
              ? "bg-primary text-primary-foreground"
              : "bg-background border hover:bg-muted"
          }`}
        >
          <Users className="w-4 h-4" />
          SCIM &amp; Sessions
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "audit"}
          onClick={() => setActiveTab("audit")}
          className={`inline-flex items-center gap-2 px-4 py-2 text-sm font-medium rounded-md transition-colors ${
            activeTab === "audit"
              ? "bg-primary text-primary-foreground"
              : "bg-background border hover:bg-muted"
          }`}
        >
          <FileSearch className="w-4 h-4" />
          Audit History
        </button>
      </div>

      {/* TAB 1: OIDC SSO */}
      {activeTab === "oidc" && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-medium">OIDC Identity Providers</h2>
              <p className="text-xs text-muted-foreground">
                Secrets are encrypted at rest and never returned after creation.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={handleGenerateRecoveryCode}
                disabled={generatingRecovery}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-md border border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200 dark:hover:bg-amber-500/20 disabled:opacity-50"
              >
                <ShieldAlert className="w-4 h-4" />
                {generatingRecovery
                  ? "Generating..."
                  : recoveryStatus && recoveryStatus.unused_codes > 0
                    ? "New Break-Glass Recovery Codes"
                    : "Break-Glass Recovery Codes"}
              </button>
              <button
                type="button"
                onClick={() => {
                  if (showProviderForm) {
                    resetProviderForm();
                  } else {
                    setShowProviderForm(true);
                  }
                }}
                className="inline-flex items-center gap-1.5 px-3 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90"
              >
                <Plus className="w-4 h-4" />
                {showProviderForm ? "Cancel" : "Add OIDC Provider"}
              </button>
            </div>
          </div>

          {recoveryStatus && (
            <div
              role="status"
              className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${
                recoveryStatus.organization_covered
                  ? "border-border bg-muted/40 text-muted-foreground"
                  : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200"
              }`}
            >
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>
                {recoveryStatus.unused_codes > 0
                  ? `You hold ${recoveryStatus.unused_codes} unused break-glass code${recoveryStatus.unused_codes === 1 ? "" : "s"}${
                      recoveryStatus.expires_at
                        ? `, valid until ${new Date(recoveryStatus.expires_at).toLocaleDateString()}`
                        : ""
                    }.`
                  : "You hold no break-glass codes."}{" "}
                {recoveryStatus.organization_covered
                  ? "If your identity provider goes down while Enforce SSO is on, an admin can still sign in with one."
                  : "No admin in your organization holds codes, so Enforce SSO cannot be turned on until one generates them."}
              </span>
            </div>
          )}

          {/* Break-Glass Recovery Code Modal */}
          {recoveryModalOpen && generatedRecovery && (
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="recovery-modal-title"
              className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
            >
              <div className="w-full max-w-md rounded-lg border bg-card p-6 shadow-xl space-y-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 id="recovery-modal-title" className="text-lg font-semibold">
                      Break-Glass Recovery Codes
                    </h3>
                    <p className="text-xs text-muted-foreground mt-1">
                      If your identity provider is down while Enforce SSO is on, sign in on the login
                      page with your email and one of these codes. Each code works once. Store them in
                      a password manager or a safe place: they will not be shown again, and generating
                      a new set replaces any unused codes.
                    </p>
                  </div>
                </div>
                <ol className="grid grid-cols-1 gap-1.5 rounded-md border bg-muted/50 p-3 sm:grid-cols-2">
                  {generatedRecovery.recovery_codes.map((code) => (
                    <li key={code} className="font-mono text-xs font-semibold break-all">
                      {code}
                    </li>
                  ))}
                </ol>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => copyValue("Recovery codes", generatedRecovery.recovery_codes.join("\n"))}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded border bg-background hover:bg-muted"
                  >
                    {copiedKey === "Recovery codes" ? (
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                    Copy all
                  </button>
                  <button
                    type="button"
                    onClick={downloadRecoveryCodes}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded border bg-background hover:bg-muted"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Download .txt
                  </button>
                </div>
                <p className="text-xs text-muted-foreground">
                  Valid until: {new Date(generatedRecovery.expires_at).toLocaleString()}
                </p>
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={closeRecoveryModal}
                    className="px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90"
                  >
                    Done
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Create / Edit OIDC Provider Form */}
          {showProviderForm && (
            <form
              onSubmit={handleSaveProvider}
              className="p-5 rounded-lg border bg-card space-y-4"
            >
              <h3 className="text-base font-semibold">
                {editingProviderId !== null ? "Edit OIDC Provider" : "New OIDC Provider"}
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">Provider Name</label>
                  <input
                    required
                    placeholder="Okta Corporate"
                    value={providerName}
                    onChange={(e) => setProviderName(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Slug</label>
                  <input
                    required
                    placeholder="okta-corp"
                    value={providerSlug}
                    onChange={(e) => setProviderSlug(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Issuer URL (HTTPS)</label>
                  <input
                    required
                    type="url"
                    placeholder="https://corp.okta.com/oauth2/default"
                    value={issuerUrl}
                    onChange={(e) => setIssuerUrl(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Client ID</label>
                  <input
                    required
                    placeholder="0oa1bc2def3..."
                    value={clientId}
                    onChange={(e) => setClientId(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">
                    Client Secret{" "}
                    {editingProviderId !== null ? "(leave blank to keep existing)" : "(optional)"}
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    placeholder={
                      editingProviderId !== null
                        ? "Leave blank to keep existing secret"
                        : "Enter client secret"
                    }
                    value={clientSecret}
                    onChange={(e) => setClientSecret(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Scopes</label>
                  <input
                    placeholder="openid email profile"
                    value={scopes}
                    onChange={(e) => setScopes(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">
                    Authorization Endpoint (optional)
                  </label>
                  <input
                    placeholder="https://corp.okta.com/oauth2/default/v1/authorize"
                    value={authEndpoint}
                    onChange={(e) => setAuthEndpoint(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">
                    Token Endpoint (optional)
                  </label>
                  <input
                    placeholder="https://corp.okta.com/oauth2/default/v1/token"
                    value={tokenEndpoint}
                    onChange={(e) => setTokenEndpoint(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">JWKS URI (optional)</label>
                  <input
                    placeholder="https://corp.okta.com/oauth2/default/v1/keys"
                    value={jwksUri}
                    onChange={(e) => setJwksUri(e.target.value)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Default Role</label>
                  <select
                    value={defaultRole}
                    onChange={(e) => setDefaultRole(e.target.value)}
                    title={getRoleDescription(defaultRole)}
                    className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                  >
                    {VALID_ROLES.map((role) => (
                      <option key={role} value={role}>
                        {formatRoleName(role)}
                      </option>
                    ))}
                  </select>
                  <p className="mt-1 text-xs text-muted-foreground" data-testid="sso-role-description">
                    {getRoleDescription(defaultRole)}
                  </p>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">
                  Allowed Email Domains (comma-separated)
                </label>
                <input
                  placeholder="acme.com, acme.io"
                  value={allowedDomainsText}
                  onChange={(e) => setAllowedDomainsText(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                />
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">
                  Group-to-Role Mapping (JSON)
                </label>
                <textarea
                  rows={4}
                  value={groupRoleMappingText}
                  onChange={(e) => setGroupRoleMappingText(e.target.value)}
                  className="w-full px-3 py-2 text-xs font-mono rounded-md border bg-background"
                />
              </div>

              <div className="flex flex-wrap items-center gap-6">
                <label className="inline-flex items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={enforceSso}
                    onChange={(e) => setEnforceSso(e.target.checked)}
                  />
                  <span>
                    Enforce SSO (block password login)
                    <span className="block text-xs text-muted-foreground">
                      Needs an admin holding break-glass recovery codes first.
                    </span>
                  </span>
                </label>
                <label className="inline-flex items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isEnabled}
                    onChange={(e) => setIsEnabled(e.target.checked)}
                  />
                  <span>Provider Enabled</span>
                </label>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="submit"
                  disabled={savingProvider}
                  className="px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90 disabled:opacity-50"
                >
                  {savingProvider
                    ? "Saving..."
                    : editingProviderId !== null
                    ? "Update Provider"
                    : "Create Provider"}
                </button>
                <button
                  type="button"
                  onClick={resetProviderForm}
                  className="px-4 py-2 text-sm font-medium rounded-md border hover:bg-muted"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {/* Provider List */}
          {oidcLoading ? (
            <div className="p-6 text-sm text-muted-foreground border rounded-lg bg-card">
              Loading OIDC providers...
            </div>
          ) : providers.length === 0 ? (
            <div className="p-6 text-sm text-muted-foreground border rounded-lg bg-card">
              No OIDC providers configured yet. Add a provider to enable Enterprise SSO.
            </div>
          ) : (
            <div className="space-y-3">
              {providers.map((provider) => (
                <div
                  key={provider.id}
                  className="p-4 rounded-lg border bg-card flex flex-wrap items-start justify-between gap-4"
                >
                  <div className="space-y-1.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-base">{provider.name}</span>
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-muted">
                        {provider.slug}
                      </span>
                      <span
                        className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                          provider.is_enabled
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300"
                            : "bg-muted text-muted-foreground"
                        }`}
                      >
                        {provider.is_enabled ? "Enabled" : "Disabled"}
                      </span>
                      {provider.enforce_sso && (
                        <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-amber-100 text-amber-800">
                          SSO Enforced
                        </span>
                      )}
                      {provider.has_client_secret && (
                        <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-blue-100 text-blue-800">
                          Secret Configured
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-muted-foreground space-y-0.5">
                      <div>
                        <span className="font-medium text-foreground">Issuer:</span>{" "}
                        {provider.issuer_url}
                      </div>
                      <div>
                        <span className="font-medium text-foreground">Client ID:</span>{" "}
                        {provider.client_id} &middot;{" "}
                        <span className="font-medium text-foreground">Default role:</span>{" "}
                        {provider.default_role}
                      </div>
                      <div>
                        <span className="font-medium text-foreground">Allowed domains:</span>{" "}
                        {provider.allowed_domains?.length
                          ? provider.allowed_domains.join(", ")
                          : "Any"}
                      </div>
                      <div>
                        <span className="font-medium text-foreground">Group mapping:</span>{" "}
                        <code className="text-xs break-all">
                          {JSON.stringify(provider.group_role_mapping || {})}
                        </code>
                      </div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleToggleEnforceSso(provider)}
                      className="px-2.5 py-1.5 text-xs font-medium rounded border hover:bg-muted"
                    >
                      {provider.enforce_sso ? "Disable Enforce SSO" : "Enforce SSO"}
                    </button>
                    <button
                      type="button"
                      onClick={() => startEditProvider(provider)}
                      className="px-2.5 py-1.5 text-xs font-medium rounded border hover:bg-muted"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteProvider(provider.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded border border-rose-200 text-rose-700 hover:bg-rose-50"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: SCIM & SESSIONS */}
      {activeTab === "scim" && (
        <div className="space-y-6">
          {/* SCIM Endpoint Banner */}
          <div className="p-4 rounded-lg border bg-card flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-sm font-medium">SCIM 2.0 Base URL</div>
              <p className="text-xs text-muted-foreground">
                Configure your Identity Provider (Okta, Microsoft Entra ID, OneLogin) to push
                Users and Groups to this endpoint.
              </p>
              <code className="mt-1 inline-block text-xs font-mono px-2 py-1 rounded bg-muted">
                {scimBaseUrl}
              </code>
            </div>
            <button
              type="button"
              onClick={() => copyValue("SCIM Base URL", scimBaseUrl)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md border bg-background hover:bg-muted"
            >
              {copiedKey === "SCIM Base URL" ? (
                <Check className="w-3.5 h-3.5 text-emerald-600" />
              ) : (
                <Copy className="w-3.5 h-3.5" />
              )}
              Copy Base URL
            </button>
          </div>

          {/* One-Time Generated SCIM Token Notice */}
          {oneTimeScimToken && (
            <div className="p-4 rounded-lg border border-emerald-300 bg-emerald-50 dark:border-emerald-500/40 dark:bg-emerald-500/10 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold text-emerald-900 dark:text-emerald-200">
                  Copy your new SCIM bearer token now — it will only be shown once
                </span>
                <button
                  type="button"
                  onClick={() => setOneTimeScimToken(null)}
                  className="text-xs font-medium text-emerald-800 dark:text-emerald-300 hover:underline"
                >
                  Dismiss
                </button>
              </div>
              <div className="flex items-center justify-between gap-2 p-2.5 rounded border border-emerald-200 dark:border-emerald-500/30 bg-card">
                <code className="text-xs font-mono break-all text-foreground">
                  {oneTimeScimToken}
                </code>
                <button
                  type="button"
                  onClick={() => copyValue("SCIM token", oneTimeScimToken)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium rounded border bg-background hover:bg-muted shrink-0"
                >
                  {copiedKey === "SCIM token" ? (
                    <Check className="w-3.5 h-3.5 text-emerald-600" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  Copy
                </button>
              </div>
            </div>
          )}

          {/* Create SCIM Token */}
          <div className="p-4 rounded-lg border bg-card space-y-4">
            <h2 className="text-base font-semibold">SCIM Provisioning Tokens</h2>
            <form noValidate onSubmit={handleCreateScimToken} className="flex flex-wrap gap-2">
              <input
                required
                placeholder="Token label (e.g. Okta Production SCIM)"
                value={newTokenName}
                onChange={(e) => setNewTokenName(e.target.value)}
                className="flex-1 min-w-[220px] px-3 py-2 text-sm rounded-md border bg-background"
              />
              <button
                type="submit"
                disabled={creatingToken}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground hover:opacity-90 disabled:opacity-50"
              >
                <Plus className="w-4 h-4" />
                {creatingToken ? "Generating..." : "Create SCIM Token"}
              </button>
            </form>

            {scimLoading ? (
              <p className="text-sm text-muted-foreground">Loading SCIM tokens...</p>
            ) : scimTokens.length === 0 ? (
              <p className="text-sm text-muted-foreground">No SCIM bearer tokens created yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th className="py-2 pr-4">Name</th>
                      <th className="py-2 pr-4">Prefix</th>
                      <th className="py-2 pr-4">Created</th>
                      <th className="py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scimTokens.map((tok) => (
                      <tr key={tok.id} className="border-b last:border-b-0">
                        <td className="py-2.5 pr-4 font-medium">{tok.name}</td>
                        <td className="py-2.5 pr-4 font-mono text-xs">{tok.token_prefix}••••</td>
                        <td className="py-2.5 pr-4 text-xs text-muted-foreground">
                          {new Date(tok.created_at).toLocaleString()}
                        </td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => handleRevokeScimToken(tok.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium rounded border border-rose-200 text-rose-700 hover:bg-rose-50"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                            Revoke
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Tenant Members & Session Revocation */}
          <div className="p-4 rounded-lg border bg-card space-y-4">
            <div>
              <h2 className="text-base font-semibold">Tenant Members &amp; Active Sessions</h2>
              <p className="text-xs text-muted-foreground">
                Revoking sessions increments a user&apos;s token version and immediately
                invalidates all active JWT access tokens.
              </p>
            </div>
            {scimLoading ? (
              <p className="text-sm text-muted-foreground">Loading members...</p>
            ) : members.length === 0 ? (
              <p className="text-sm text-muted-foreground">No tenant members found.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th className="py-2 pr-4">User</th>
                      <th className="py-2 pr-4">Role</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 pr-4">Token Version</th>
                      <th className="py-2 text-right">Session Control</th>
                    </tr>
                  </thead>
                  <tbody>
                    {members.map((member) => (
                      <tr key={member.id} className="border-b last:border-b-0">
                        <td className="py-2.5 pr-4">
                          <div className="font-medium">{member.full_name || member.email}</div>
                          <div className="text-xs text-muted-foreground">{member.email}</div>
                        </td>
                        <td className="py-2.5 pr-4 text-xs">{member.role}</td>
                        <td className="py-2.5 pr-4">
                          <span
                            className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                              member.is_active
                                ? "bg-emerald-100 text-emerald-800"
                                : "bg-rose-100 text-rose-800"
                            }`}
                          >
                            {member.is_active ? "Active" : "Deactivated"}
                          </span>
                        </td>
                        <td className="py-2.5 pr-4 font-mono text-xs">
                          v{member.token_version ?? 1}
                        </td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            disabled={revokingUserId === member.id}
                            onClick={() => handleRevokeUserSessions(member.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded border border-amber-300 text-amber-900 bg-amber-50 hover:bg-amber-100 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-200 dark:hover:bg-amber-500/20 disabled:opacity-50"
                          >
                            <UserX className="w-3.5 h-3.5" />
                            {revokingUserId === member.id ? "Revoking..." : "Revoke Sessions"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Schedule Ownership Transfer */}
          <div className="p-4 rounded-lg border bg-card space-y-3">
            <div>
              <h2 className="text-base font-semibold">Transfer Schedule Ownership</h2>
              <p className="text-xs text-muted-foreground">
                Reassign paused analysis schedules from a deactivated user to an active tenant
                member.
              </p>
            </div>
            <form
              noValidate onSubmit={handleTransferScheduleOwner}
              className="flex flex-wrap items-end gap-3"
            >
              <div>
                <label className="block text-xs font-medium mb-1">Schedule ID</label>
                <input
                  required
                  type="number"
                  min={1}
                  placeholder="e.g. 12"
                  value={transferScheduleId}
                  onChange={(e) => setTransferScheduleId(e.target.value)}
                  className="w-36 px-3 py-2 text-sm rounded-md border bg-background"
                />
              </div>
              <div className="min-w-[220px]">
                <label className="block text-xs font-medium mb-1">New Owner</label>
                <select
                  required
                  value={transferNewOwnerId}
                  onChange={(e) => setTransferNewOwnerId(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-md border bg-background"
                >
                  <option value="">Select active member...</option>
                  {members
                    .filter((m) => m.is_active)
                    .map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.full_name ? `${m.full_name} (${m.email})` : m.email}
                      </option>
                    ))}
                </select>
              </div>
              <label className="inline-flex items-center gap-2 text-sm py-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={transferResume}
                  onChange={(e) => setTransferResume(e.target.checked)}
                />
                <span>Resume schedule</span>
              </label>
              <button
                type="submit"
                disabled={transferringOwner}
                className="px-4 py-2 text-sm font-medium rounded-md border bg-background hover:bg-muted disabled:opacity-50"
              >
                {transferringOwner ? "Transferring..." : "Transfer Ownership"}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* TAB 3: AUDIT HISTORY */}
      {activeTab === "audit" && (
        <div className="space-y-4">
          {/* Retention & Export Toolbar */}
          <div className="p-4 rounded-lg border bg-card flex flex-wrap items-center justify-between gap-4">
            <div className="text-sm">
              <span className="font-medium">Retention Policy:</span>{" "}
              <span className="px-2 py-0.5 rounded bg-muted font-mono text-xs">
                {retentionDays} days
              </span>
              <span className="text-xs text-muted-foreground ml-2">
                Total matching events: {auditTotal}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <form noValidate onSubmit={handlePruneAuditLogs} className="flex items-center gap-2">
                <label htmlFor="retention-days-input" className="text-xs text-muted-foreground">
                  Prune older than (days):
                </label>
                <input
                  id="retention-days-input"
                  type="number"
                  min={7}
                  max={3650}
                  value={pruneDaysInput}
                  onChange={(e) => setPruneDaysInput(e.target.value)}
                  className="w-20 px-2 py-1.5 text-xs rounded border bg-background"
                />
                <button
                  type="submit"
                  disabled={pruningAudit}
                  className="px-3 py-1.5 text-xs font-medium rounded border hover:bg-muted disabled:opacity-50"
                >
                  {pruningAudit ? "Pruning..." : "Prune Logs"}
                </button>
              </form>

              <button
                type="button"
                disabled={exportingFormat !== null}
                onClick={() => handleExportAuditLogs("csv")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border bg-background hover:bg-muted disabled:opacity-50"
              >
                <Download className="w-3.5 h-3.5" />
                {exportingFormat === "csv" ? "Exporting..." : "Export CSV"}
              </button>
              <button
                type="button"
                disabled={exportingFormat !== null}
                onClick={() => handleExportAuditLogs("json")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border bg-background hover:bg-muted disabled:opacity-50"
              >
                <Download className="w-3.5 h-3.5" />
                {exportingFormat === "json" ? "Exporting..." : "Export JSON"}
              </button>
            </div>
          </div>

          {/* Search & Filter Form */}
          <form
            onSubmit={handleAuditFilterSubmit}
            className="p-4 rounded-lg border bg-card grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end"
          >
            <div>
              <label className="block text-xs font-medium mb-1">Search</label>
              <input
                placeholder="Search actor, target, details..."
                value={filterQuery}
                onChange={(e) => setFilterQuery(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Action</label>
              <input
                placeholder="e.g. oidc.login"
                value={filterAction}
                onChange={(e) => setFilterAction(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Target Type</label>
              <input
                placeholder="e.g. user, oidc_provider"
                value={filterTargetType}
                onChange={(e) => setFilterTargetType(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">From Date</label>
              <input
                type="date"
                value={filterFromDate}
                onChange={(e) => setFilterFromDate(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">To Date</label>
              <input
                type="date"
                value={filterToDate}
                onChange={(e) => setFilterToDate(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded border bg-background"
              />
            </div>
            <div className="flex items-center gap-2">
              <button
                type="submit"
                className="inline-flex items-center gap-1 px-3 py-1.5 text-sm font-medium rounded bg-primary text-primary-foreground hover:opacity-90"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Filter
              </button>
              <button
                type="button"
                onClick={handleClearAuditFilters}
                className="px-3 py-1.5 text-sm font-medium rounded border hover:bg-muted"
              >
                Reset
              </button>
            </div>
          </form>

          {/* Audit Events Table */}
          <div className="rounded-lg border bg-card overflow-hidden">
            {auditLoading ? (
              <div className="p-6 text-sm text-muted-foreground">Loading audit history...</div>
            ) : auditLogs.length === 0 ? (
              <div className="p-6 text-sm text-muted-foreground">
                No audit events match the current filters.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted/40">
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th className="py-2.5 px-4">Timestamp</th>
                      <th className="py-2.5 px-4">Actor</th>
                      <th className="py-2.5 px-4">Action</th>
                      <th className="py-2.5 px-4">Target</th>
                      <th className="py-2.5 px-4">IP Address</th>
                      <th className="py-2.5 px-4">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditLogs.map((item) => (
                      <tr key={item.id} className="border-b last:border-b-0 align-top">
                        <td className="py-2.5 px-4 text-xs text-muted-foreground whitespace-nowrap">
                          {new Date(item.timestamp).toLocaleString()}
                        </td>
                        <td className="py-2.5 px-4 text-xs">
                          {item.actor_email || (item.user_id ? `User #${item.user_id}` : "System")}
                        </td>
                        <td className="py-2.5 px-4">
                          <span className="text-xs font-mono px-2 py-0.5 rounded bg-muted">
                            {item.action}
                          </span>
                        </td>
                        <td className="py-2.5 px-4 text-xs">
                          {item.target_type || "-"}
                          {item.target_id ? `:${item.target_id}` : ""}
                        </td>
                        <td className="py-2.5 px-4 text-xs font-mono text-muted-foreground">
                          {item.ip_address || "-"}
                        </td>
                        <td className="py-2.5 px-4 text-xs font-mono max-w-xs break-words text-muted-foreground">
                          {item.details ? JSON.stringify(item.details) : "-"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Pagination */}
            {auditTotal > auditLimit && (
              <div className="px-4 py-3 border-t flex items-center justify-between text-xs text-muted-foreground">
                <span>
                  Showing {auditOffset + 1}–{Math.min(auditOffset + auditLimit, auditTotal)} of{" "}
                  {auditTotal}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={auditOffset === 0}
                    onClick={() => {
                      const next = Math.max(0, auditOffset - auditLimit);
                      setAuditOffset(next);
                      fetchAuditLogs(next);
                    }}
                    className="px-2.5 py-1 rounded border hover:bg-muted disabled:opacity-50"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={auditOffset + auditLimit >= auditTotal}
                    onClick={() => {
                      const next = auditOffset + auditLimit;
                      setAuditOffset(next);
                      fetchAuditLogs(next);
                    }}
                    className="px-2.5 py-1 rounded border hover:bg-muted disabled:opacity-50"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </PageShell>
  );
}
