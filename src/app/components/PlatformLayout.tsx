import { useCallback, useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate, useOutletContext } from "react-router";
import { useTheme } from "next-themes";
import { toast } from "sonner";
import {
  Activity,
  ArrowLeft,
  Building2,
  LayoutDashboard,
  Loader2,
  LogOut,
  Menu,
  Moon,
  ScrollText,
  Shield,
  ShieldAlert,
  Sun,
  UserCircle,
  Users,
  X,
} from "lucide-react";
import { API_BASE_URL } from "../config/api";
import {
  canAccessPlatformConsole,
  formatRoleName,
  getPlatformRole,
  setStoredUser,
  type PermissionUser,
  type PlatformRole,
} from "../utils/permissions";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";

export interface PlatformOutletContext {
  platformUser: PermissionUser;
  platformRole: PlatformRole;
  refreshPlatformUser: () => Promise<void>;
}

export function usePlatformContext(): PlatformOutletContext {
  return useOutletContext<PlatformOutletContext>();
}

const PLATFORM_NAV_ITEMS = [
  { label: "Overview", to: "/platform", end: true, icon: LayoutDashboard },
  { label: "Tenants", to: "/platform/tenants", end: false, icon: Building2 },
  { label: "Telemetry", to: "/platform/telemetry", end: false, icon: Activity },
  { label: "Team", to: "/platform/team", end: false, icon: Users },
  { label: "Audit", to: "/platform/audit", end: false, icon: ScrollText },
  { label: "Account", to: "/platform/account", end: false, icon: UserCircle },
] as const;

export function PlatformLayout() {
  const navigate = useNavigate();
  const { resolvedTheme, setTheme } = useTheme();
  const isDark = resolvedTheme === "dark";

  const [authChecking, setAuthChecking] = useState(true);
  const [authorized, setAuthorized] = useState(false);
  const [platformUser, setPlatformUser] = useState<PermissionUser | null>(null);
  const [platformRole, setPlatformRole] = useState<PlatformRole | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const verifyPlatformAccess = useCallback(async () => {
    const token = localStorage.getItem("token");
    if (!token) {
      toast.error("Please sign in to access the Platform Console");
      navigate("/login", { replace: true });
      return;
    }

    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
        headers: { Authorization: `Bearer ${token}` },
      });

      if (!res.ok) {
        localStorage.removeItem("token");
        setStoredUser(null);
        setAuthorized(false);
        setPlatformUser(null);
        setPlatformRole(null);
        setPermissionError("Session expired or invalid credentials. Please sign in again.");
        return;
      }

      const user: PermissionUser = await res.json();
      setStoredUser(user);

      if (!canAccessPlatformConsole(user)) {
        setAuthorized(false);
        setPlatformUser(user);
        setPlatformRole(null);
        setPermissionError(
          `Your account is authenticated with tenant role "${formatRoleName(
            user.role
          )}", which is restricted to organization resources and does not have platform operator authority.`
        );
        return;
      }

      const resolvedRole = getPlatformRole(user) ?? "support";
      setPlatformUser(user);
      setPlatformRole(resolvedRole);
      setAuthorized(true);
      setPermissionError(null);
    } catch {
      setAuthorized(false);
      setPermissionError("Network error while verifying platform operator authority.");
    } finally {
      setAuthChecking(false);
    }
  }, [navigate]);

  useEffect(() => {
    void verifyPlatformAccess();
  }, [verifyPlatformAccess]);

  const handleSignOut = () => {
    localStorage.removeItem("token");
    setStoredUser(null);
    toast.success("Signed out");
    navigate("/login", { replace: true });
  };

  if (authChecking) {
    return (
      <div className="platform-console min-h-screen bg-background text-foreground flex items-center justify-center p-6">
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          <Loader2 className="w-5 h-5 animate-spin text-primary" />
          <span>Verifying platform operator authority...</span>
        </div>
      </div>
    );
  }

  if (!authorized || !platformUser || !platformRole) {
    return (
      <div className="platform-console min-h-screen bg-background text-foreground flex items-center justify-center p-6">
        <div className="max-w-lg w-full rounded-2xl border border-border bg-card p-8 shadow-sm space-y-5">
          <div className="flex items-center gap-3">
            <div className="w-11 h-11 rounded-xl bg-destructive/10 text-destructive flex items-center justify-center shrink-0">
              <ShieldAlert className="w-6 h-6" />
            </div>
            <div>
              <Badge variant="destructive" className="mb-1 text-xs font-semibold">
                HTTP 403 Forbidden
              </Badge>
              <h1 className="text-xl font-semibold tracking-tight text-foreground">
                Platform Permission Boundary
              </h1>
            </div>
          </div>

          <p className="text-sm text-muted-foreground leading-relaxed">
            {permissionError ||
              "Platform operator privileges are required to access the DataSpeak Platform Console."}
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            {platformUser && (
              <Button
                type="button"
                variant="outline"
                onClick={() => navigate("/dashboard", { replace: true })}
                className="gap-2"
              >
                <ArrowLeft className="w-4 h-4" />
                Back to Workspace
              </Button>
            )}
            <Button type="button" variant="default" onClick={handleSignOut} className="gap-2">
              <LogOut className="w-4 h-4" />
              Sign out
            </Button>
          </div>
        </div>
      </div>
    );
  }

  const operatorName = platformUser.full_name || platformUser.email || "Platform Operator";
  const roleLabel = platformRole === "superadmin" ? "Superadmin" : "Support";

  const outletContext: PlatformOutletContext = {
    platformUser,
    platformRole,
    refreshPlatformUser: verifyPlatformAccess,
  };

  return (
    <div className="platform-console min-h-screen bg-background text-foreground flex flex-col">
      <header className="sticky top-0 z-30 border-b border-border bg-card/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          {/* Left: Brand */}
          <div className="flex items-center gap-3 shrink-0">
            <NavLink
              to="/platform"
              end
              className="flex items-center gap-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg px-1 py-1"
            >
              <div className="w-8 h-8 rounded-lg bg-primary text-primary-foreground flex items-center justify-center shadow-xs">
                <Shield className="w-4 h-4" />
              </div>
              <span className="font-semibold text-base tracking-tight text-foreground">
                DataSpeak
              </span>
              <Badge
                variant="secondary"
                className="bg-accent text-accent-foreground border border-primary/20 text-xs font-semibold"
              >
                Platform
              </Badge>
            </NavLink>
          </div>

          {/* Center: 6 Navigation Links (Desktop) */}
          <nav
            aria-label="Platform Console Navigation"
            className="hidden md:flex items-center gap-1 overflow-x-auto"
          >
            {PLATFORM_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                      isActive
                        ? "bg-accent text-accent-foreground font-semibold"
                        : "text-muted-foreground hover:text-foreground hover:bg-muted"
                    }`
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>

          {/* Right: Operator Identity, Theme Toggle, Sign Out */}
          <div className="flex items-center gap-2 shrink-0">
            <div className="hidden sm:flex items-center gap-2 pr-2 border-r border-border">
              <span className="text-sm font-medium text-foreground max-w-[160px] truncate">
                {operatorName}
              </span>
              <Badge
                variant={platformRole === "superadmin" ? "default" : "secondary"}
                className="text-xs font-semibold"
              >
                {roleLabel}
              </Badge>
            </div>

            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Toggle theme"
              title="Toggle theme"
              onClick={() => setTheme(isDark ? "light" : "dark")}
              className="h-9 w-9 text-muted-foreground hover:text-foreground"
            >
              {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </Button>

            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleSignOut}
              className="gap-1.5 text-xs font-medium"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Sign out</span>
            </Button>

            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              className="md:hidden h-9 w-9"
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </Button>
          </div>
        </div>

        {/* Mobile Navigation Drawer */}
        {mobileMenuOpen && (
          <nav
            aria-label="Mobile Platform Navigation"
            className="md:hidden border-t border-border bg-card px-4 py-3 space-y-1"
          >
            <div className="flex items-center justify-between pb-2 mb-2 border-b border-border sm:hidden">
              <span className="text-sm font-medium text-foreground truncate">{operatorName}</span>
              <Badge
                variant={platformRole === "superadmin" ? "default" : "secondary"}
                className="text-xs font-semibold"
              >
                {roleLabel}
              </Badge>
            </div>
            {PLATFORM_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-accent text-accent-foreground font-semibold"
                        : "text-muted-foreground hover:text-foreground hover:bg-muted"
                    }`
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        )}
      </header>

      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
        <Outlet context={outletContext} />
      </main>
    </div>
  );
}
