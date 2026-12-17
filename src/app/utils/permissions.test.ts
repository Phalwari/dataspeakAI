import { describe, expect, it } from "vitest";
import {
  CANONICAL_PLATFORM_ROLES,
  CANONICAL_TENANT_ROLES,
  ROLE_METADATA,
  canAccessPlatformConsole,
  canExecuteQueries,
  canManageKeys,
  canManageSources,
  formatRoleName,
  getPlatformRole,
  getRoleDescription,
  getStoredUser,
  isPlatformSuperadmin,
  normalizeTenantRole,
  setStoredUser,
} from "./permissions";

describe("RBAC role helpers", () => {
  it("grants Admin, Owner, and Developer source, key, and query capabilities", () => {
    for (const role of ["Admin", "Owner", "Developer"]) {
      expect(canManageSources({ role })).toBe(true);
      expect(canManageKeys({ role })).toBe(true);
      expect(canExecuteQueries({ role })).toBe(true);
    }
  });

  it("grants platform admin all capabilities regardless of tenant role", () => {
    const platAdmin = { role: "Viewer", is_platform_admin: true };
    expect(canManageSources(platAdmin)).toBe(true);
    expect(canManageKeys(platAdmin)).toBe(true);
    expect(canExecuteQueries(platAdmin)).toBe(true);
  });

  it("grants Member, Analyst, and Business Owner query execution only", () => {
    for (const role of ["Member", "Analyst", "Business Owner", "business_analyst"]) {
      expect(canManageSources({ role })).toBe(false);
      expect(canManageKeys({ role })).toBe(false);
      expect(canExecuteQueries({ role })).toBe(true);
    }
  });

  it("denies Viewer source management, key management, and direct DB query execution", () => {
    const viewer = { role: "Viewer" };
    expect(canManageSources(viewer)).toBe(false);
    expect(canManageKeys(viewer)).toBe(false);
    expect(canExecuteQueries(viewer)).toBe(false);
    expect(canExecuteQueries(null)).toBe(false);
  });

  it("safely parses stored user from localStorage", () => {
    expect(typeof getStoredUser).toBe("function");
  });

  it("persists and clears stored user via setStoredUser and getStoredUser", () => {
    const store = new Map<string, string>();
    const prevWindow = (globalThis as { window?: unknown }).window;
    Object.defineProperty(globalThis, "window", {
      configurable: true,
      writable: true,
      value: {
        localStorage: {
          getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
          setItem: (k: string, v: string) => {
            store.set(k, v);
          },
          removeItem: (k: string) => {
            store.delete(k);
          },
        },
      },
    });

    try {
      const admin = { id: 1, email: "admin@cloudpulse.io", role: "Admin", is_platform_admin: false };
      setStoredUser(admin);
      const loaded = getStoredUser();
      expect(loaded).toEqual(admin);
      expect(canManageSources(loaded)).toBe(true);
      expect(canManageKeys(loaded)).toBe(true);
      expect(canExecuteQueries(loaded)).toBe(true);

      setStoredUser(null);
      expect(getStoredUser()).toBeNull();
    } finally {
      if (prevWindow === undefined) {
        delete (globalThis as { window?: unknown }).window;
      } else {
        Object.defineProperty(globalThis, "window", {
          configurable: true,
          writable: true,
          value: prevWindow,
        });
      }
    }
  });
});

describe("Platform console role helpers", () => {
  it("recognizes support operator role without granting superadmin", () => {
    const support = { role: "Member", is_platform_admin: false, platform_role: "support" as const };
    expect(getPlatformRole(support)).toBe("support");
    expect(canAccessPlatformConsole(support)).toBe(true);
    expect(isPlatformSuperadmin(support)).toBe(false);
  });

  it("recognizes explicit superadmin platform_role", () => {
    const superadmin = { role: "Admin", is_platform_admin: true, platform_role: "superadmin" as const };
    expect(getPlatformRole(superadmin)).toBe("superadmin");
    expect(canAccessPlatformConsole(superadmin)).toBe(true);
    expect(isPlatformSuperadmin(superadmin)).toBe(true);
  });

  it("treats legacy is_platform_admin: true without platform_role as superadmin", () => {
    const legacy = { is_platform_admin: true };
    expect(getPlatformRole(legacy)).toBe("superadmin");
    expect(canAccessPlatformConsole(legacy)).toBe(true);
    expect(isPlatformSuperadmin(legacy)).toBe(true);
  });

  it("denies customer Admin and null/undefined users from platform console", () => {
    const customerAdmin = { role: "Admin", is_platform_admin: false, platform_role: null };
    expect(getPlatformRole(customerAdmin)).toBeNull();
    expect(canAccessPlatformConsole(customerAdmin)).toBe(false);
    expect(isPlatformSuperadmin(customerAdmin)).toBe(false);

    expect(getPlatformRole(null)).toBeNull();
    expect(canAccessPlatformConsole(undefined)).toBe(false);
    expect(isPlatformSuperadmin(undefined)).toBe(false);
  });

  it("lists canonical 2 platform and 5 tenant roles with descriptions and alias normalization", () => {
    expect([...CANONICAL_PLATFORM_ROLES]).toEqual(["support", "superadmin"]);
    expect([...CANONICAL_TENANT_ROLES]).toEqual([
      "Viewer",
      "Analyst",
      "Business Owner",
      "Developer",
      "Admin",
    ]);

    expect(normalizeTenantRole("owner")).toBe("Admin");
    expect(normalizeTenantRole("member")).toBe("Analyst");
    expect(normalizeTenantRole("business_analyst")).toBe("Analyst");
    expect(normalizeTenantRole("Team Member")).toBe("Viewer");

    expect(formatRoleName("superadmin")).toBe("Platform Superadmin");
    expect(formatRoleName("support")).toBe("Platform Support");
    expect(formatRoleName("owner")).toBe("Tenant Admin");
    expect(formatRoleName("business_analyst")).toBe("Analyst");
    expect(formatRoleName("member")).toBe("Analyst");

    for (const key of [...CANONICAL_PLATFORM_ROLES, ...CANONICAL_TENANT_ROLES]) {
      expect(ROLE_METADATA[key].summary.length).toBeGreaterThan(20);
      expect(getRoleDescription(key)).toBe(ROLE_METADATA[key].summary);
    }
    expect(getRoleDescription("business_analyst")).toBe(ROLE_METADATA.Analyst.summary);
    expect(getRoleDescription("owner")).toBe(ROLE_METADATA.Admin.summary);
  });
});
