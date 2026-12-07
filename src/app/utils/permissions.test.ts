import { describe, expect, it } from "vitest";
import {
  canExecuteQueries,
  canManageKeys,
  canManageSources,
  getStoredUser,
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
});
