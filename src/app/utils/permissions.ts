/**
 * src/app/utils/permissions.ts
 * ----------------------------
 * Pure utility functions for user permissions, effective role indicators,
 * and conversation access boundaries without treating hidden UI controls as security.
 */

export type PlatformRole = "superadmin" | "support";
export type TenantRole = "Admin" | "Developer" | "Business Owner" | "Analyst" | "Viewer";

export const CANONICAL_PLATFORM_ROLES: readonly PlatformRole[] = [
  "support",
  "superadmin",
] as const;

export const CANONICAL_TENANT_ROLES: readonly TenantRole[] = [
  "Viewer",
  "Analyst",
  "Business Owner",
  "Developer",
  "Admin",
] as const;

export interface RoleDescriptor {
  key: PlatformRole | TenantRole;
  label: string;
  scope: "platform" | "tenant";
  summary: string;
  access: string;
  mutations: string;
}

export const ROLE_METADATA: Record<PlatformRole | TenantRole, RoleDescriptor> = {
  superadmin: {
    key: "superadmin",
    label: "Platform Superadmin",
    scope: "platform",
    summary: "Full platform control across tenants, quota overrides, LLM pool health, and operator team management.",
    access: "Platform overview, all tenant metadata, LLM telemetry, team roster, and cross-tenant audit logs.",
    mutations: "Suspend/reactivate tenants, override quotas, add/deactivate operators, reset operator passwords.",
  },
  support: {
    key: "support",
    label: "Platform Support",
    scope: "platform",
    summary: "Read-only platform diagnostics and index/troubleshooting operations without operator or tenant write access.",
    access: "Platform overview, tenant roster metadata, LLM telemetry, team list, and audit logs.",
    mutations: "Read-only diagnostics and approved support index rebuilds; cannot mutate tenants, quotas, or staff.",
  },
  Admin: {
    key: "Admin",
    label: "Tenant Admin",
    scope: "tenant",
    summary: "Full workspace administration: team invites/roles, billing, OIDC/SCIM, data sources, keys, queries, and chat.",
    access: "All workspace modules, billing, enterprise identity, audit logs, databases, documents, and insights.",
    mutations: "Manage workspace settings, invite/remove members, manage billing, OIDC/SCIM, DBs, docs, keys, and alerts.",
  },
  Developer: {
    key: "Developer",
    label: "Developer",
    scope: "tenant",
    summary: "Technical builder role with data source, connector, API/widget key, SQL query, and conversation sharing access.",
    access: "Assigned databases, ERD, knowledge base, SQL/CSV analytics, AI credentials, chatbot widget, and voice tools.",
    mutations: "Add/edit/delete DB connections and documents, create/rotate widget & API keys, run SQL/AutoML, share chats.",
  },
  "Business Owner": {
    key: "Business Owner",
    label: "Business Owner",
    scope: "tenant",
    summary: "Executive decision-maker role with SQL/insights execution, saved analyses, and conversation sharing.",
    access: "Dashboards, DB Insights V2, CSV analytics, AI insights, glossary, evidence explorer, and shared chats.",
    mutations: "Execute queries and analyses, save/schedule reports, share conversations; cannot alter DBs, keys, or team.",
  },
  Analyst: {
    key: "Analyst",
    label: "Analyst",
    scope: "tenant",
    summary: "Data practitioner role able to run SQL queries, CSV AutoML, insights exploration, and RAG chat.",
    access: "Assigned databases, DB Insights V2, CSV analytics, knowledge base, glossary, evidence, and feedback.",
    mutations: "Execute SQL/CSV queries and saved analyses; cannot add DBs, upload docs, manage keys, or invite members.",
  },
  Viewer: {
    key: "Viewer",
    label: "Viewer",
    scope: "tenant",
    summary: "Read-only stakeholder role for viewing published insights, knowledge base search, and RAG chat.",
    access: "Published dashboards, shared conversations, knowledge base search, and read-only RAG assistant.",
    mutations: "Read-only access; cannot execute direct SQL queries, manage sources, rotate keys, or alter settings.",
  },
};

const LEGACY_TENANT_ROLE_ALIASES: Record<string, TenantRole> = {
  admin: "Admin",
  owner: "Admin",
  "tenant admin": "Admin",
  tenant_admin: "Admin",
  developer: "Developer",
  "business owner": "Business Owner",
  business_owner: "Business Owner",
  analyst: "Analyst",
  member: "Analyst",
  business_analyst: "Analyst",
  "business analyst": "Analyst",
  viewer: "Viewer",
  "team member": "Viewer",
  team_member: "Viewer",
};

/**
 * Normalizes canonical and legacy tenant role strings (e.g. owner -> Admin,
 * member / business_analyst -> Analyst) to one of the 5 canonical TenantRoles.
 */
export function normalizeTenantRole(role?: string | null): TenantRole | null {
  if (!role) return null;
  const cleaned = String(role).trim().toLowerCase();
  return LEGACY_TENANT_ROLE_ALIASES[cleaned] ?? null;
}

/**
 * Returns a concise human-readable capability summary for any canonical or legacy role.
 */
export function getRoleDescription(role?: string | null): string {
  if (!role) return ROLE_METADATA.Viewer.summary;
  const cleaned = String(role).trim().toLowerCase();
  if (cleaned === "superadmin" || cleaned === "platform superadmin" || cleaned === "platform_superadmin") {
    return ROLE_METADATA.superadmin.summary;
  }
  if (cleaned === "support" || cleaned === "platform support" || cleaned === "platform_support") {
    return ROLE_METADATA.support.summary;
  }
  const canonical = normalizeTenantRole(role);
  if (canonical) {
    return ROLE_METADATA[canonical].summary;
  }
  return ROLE_METADATA.Viewer.summary;
}

export interface PermissionUser {
  id?: number;
  email?: string;
  full_name?: string;
  role?: string;
  tenant_id?: number | null;
  is_platform_admin?: boolean;
  platform_role?: PlatformRole | null;
  walkthrough_completed_at?: string | null;
}

export interface PermissionConversation {
  id?: number;
  is_owner?: boolean;
  is_shared?: boolean;
  user_id?: number | null;
}

/**
 * Resolves the normalized platform operator role ("superadmin" | "support" | null).
 * Falls back to "superadmin" for legacy sessions with `is_platform_admin: true`.
 */
export function getPlatformRole(user: PermissionUser | null | undefined): PlatformRole | null {
  if (!user) return null;
  const raw = typeof user.platform_role === "string" ? user.platform_role.trim().toLowerCase() : "";
  if (raw === "superadmin" || raw === "support") {
    return raw;
  }
  if (user.is_platform_admin === true) {
    return "superadmin";
  }
  return null;
}

/**
 * Checks whether the user can access the dedicated `/platform` operator console.
 * Tenant "Admin" role alone is insufficient for platform governance.
 */
export function canAccessPlatformConsole(user: PermissionUser | null | undefined): boolean {
  return getPlatformRole(user) !== null;
}

/**
 * Checks whether the user has full Superadmin platform authority.
 */
export function isPlatformSuperadmin(user: PermissionUser | null | undefined): boolean {
  return getPlatformRole(user) === "superadmin";
}

/**
 * Backwards-compatible alias for `canAccessPlatformConsole`.
 */
export function canAccessPlatformAdmin(user: PermissionUser | null | undefined): boolean {
  return canAccessPlatformConsole(user);
}

/**
 * Safely reads the authenticated user profile from browser localStorage.
 */
export function getStoredUser(): PermissionUser | null {
  if (typeof window === "undefined" || !window.localStorage) return null;
  try {
    const raw = window.localStorage.getItem("user");
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? (parsed as PermissionUser) : null;
  } catch {
    return null;
  }
}

/**
 * Persists or clears the authenticated user profile in browser localStorage.
 */
export function setStoredUser(user: PermissionUser | null): void {
  if (typeof window === "undefined" || !window.localStorage) return;
  try {
    if (user) {
      window.localStorage.setItem("user", JSON.stringify(user));
    } else {
      window.localStorage.removeItem("user");
    }
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

function normalizeRole(user: PermissionUser | null | undefined): string {
  return String(user?.role || "").trim().toLowerCase();
}

/**
 * Checks whether the user can add/edit/delete database connections or upload/delete documents.
 * Matches backend auth.can_manage_sources (Platform Superadmin, Tenant Admin, Developer).
 */
export function canManageSources(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  if (normalizeRole(user) === "superadmin") return true;
  const canonical = normalizeTenantRole(user.role);
  return canonical === "Admin" || canonical === "Developer";
}

/**
 * Checks whether the user can create/rotate/revoke/update API keys, widget keys, and chatbot config.
 * Matches backend auth.can_manage_keys (Platform Superadmin, Tenant Admin, Developer).
 */
export function canManageKeys(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  if (normalizeRole(user) === "superadmin") return true;
  const canonical = normalizeTenantRole(user.role);
  return canonical === "Admin" || canonical === "Developer";
}

/**
 * Checks whether the user can execute direct database queries (SQL / MongoDB) and inspect schemas.
 * Matches backend auth.can_execute_queries (false for Viewer).
 */
export function canExecuteQueries(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  if (normalizeRole(user) === "superadmin") return true;
  const canonical = normalizeTenantRole(user.role);
  return (
    canonical === "Admin" ||
    canonical === "Developer" ||
    canonical === "Business Owner" ||
    canonical === "Analyst"
  );
}

/**
 * Checks whether the user can modify (rename, delete, write messages to) a conversation.
 * Shared conversations granted to non-owners are strictly read-only.
 */
export function canModifyConversation(conv: PermissionConversation | null | undefined): boolean {
  if (!conv) return false;
  if (conv.is_shared && !conv.is_owner) {
    return false;
  }
  return conv.is_owner !== false;
}

/**
 * Derives conversation badge information for UI status reflection.
 */
export function getConversationAccessBadge(conv: PermissionConversation | null | undefined): {
  isOwner: boolean;
  isShared: boolean;
  isReadOnly: boolean;
  label: string | null;
  description: string;
} {
  if (!conv) {
    return {
      isOwner: true,
      isShared: false,
      isReadOnly: false,
      label: null,
      description: "Default conversation",
    };
  }

  const isShared = Boolean(conv.is_shared);
  const isOwner = conv.is_owner !== false;
  const isReadOnly = isShared && !isOwner;

  if (isReadOnly) {
    return {
      isOwner: false,
      isShared: true,
      isReadOnly: true,
      label: "Shared (Read-Only)",
      description: "Shared with you with read-only view privileges",
    };
  }

  if (isShared && isOwner) {
    return {
      isOwner: true,
      isShared: true,
      isReadOnly: false,
      label: "Shared by you",
      description: "Created by you and shared with other team members",
    };
  }

  return {
    isOwner: true,
    isShared: false,
    isReadOnly: false,
    label: null,
    description: "Private conversation owned by you",
  };
}

/**
 * Formats canonical and legacy platform/tenant role labels for display.
 */
export function formatRoleName(role?: string): string {
  if (!role) return "Viewer";
  const cleaned = role.trim().toLowerCase();
  if (cleaned === "superadmin" || cleaned === "platform superadmin" || cleaned === "platform_superadmin") {
    return ROLE_METADATA.superadmin.label;
  }
  if (cleaned === "support" || cleaned === "platform support" || cleaned === "platform_support") {
    return ROLE_METADATA.support.label;
  }
  const canonical = normalizeTenantRole(role);
  if (canonical) {
    return ROLE_METADATA[canonical].label;
  }
  return role.charAt(0).toUpperCase() + role.slice(1);
}
