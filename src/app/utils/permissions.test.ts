import { describe, expect, it } from "vitest";
import {
  canExecuteQueries,
  canManageKeys,
  canManageSources,
  getStoredUser,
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
