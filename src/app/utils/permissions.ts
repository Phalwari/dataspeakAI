/**
 * src/app/utils/permissions.ts
 * ----------------------------
 * Pure utility functions for user permissions, effective role indicators,
 * and conversation access boundaries without treating hidden UI controls as security.
 */

export type PlatformRole = "superadmin" | "support";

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
 * Matches backend auth.can_manage_sources (Admin, Owner, Superadmin, Developer, or Platform Admin).
 */
export function canManageSources(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  return ["admin", "owner", "superadmin", "developer"].includes(normalizeRole(user));
}

/**
 * Checks whether the user can create/rotate/revoke/update API keys, widget keys, and chatbot config.
 * Matches backend auth.can_manage_keys (Admin, Owner, Superadmin, Developer, or Platform Admin).
 */
export function canManageKeys(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  return ["admin", "owner", "superadmin", "developer"].includes(normalizeRole(user));
}

/**
 * Checks whether the user can execute direct database queries (SQL / MongoDB) and inspect schemas.
 * Matches backend auth.can_execute_queries (false for Viewer).
 */
export function canExecuteQueries(user: PermissionUser | null | undefined): boolean {
  if (!user) return false;
  if (user.is_platform_admin === true) return true;
  return [
    "admin",
    "owner",
    "superadmin",
    "developer",
    "business owner",
    "business_owner",
    "analyst",
    "business_analyst",
    "business analyst",
    "member",
  ].includes(normalizeRole(user));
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
 * Formats user role label for display.
 */
export function formatRoleName(role?: string): string {
  if (!role) return "Member";
  switch (role.toLowerCase()) {
    case "admin":
      return "Tenant Admin";
    case "developer":
      return "Developer";
    case "business_analyst":
    case "business analyst":
      return "Business Analyst";
    case "viewer":
      return "Viewer";
    default:
      return role.charAt(0).toUpperCase() + role.slice(1);
  }
}
