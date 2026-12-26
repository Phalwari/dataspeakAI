import { Outlet, NavLink, Link, useNavigate, useLocation } from "react-router";
import { useState, useEffect, useMemo } from "react";
import { useTheme } from "next-themes";
import { API_BASE_URL } from "../config/api";
import { PermissionUser, canAccessPlatformConsole, getStoredUser, setStoredUser } from "../utils/permissions";
import {
  Bell,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Building2,
  Compass,
  LogOut,
  Menu,
  X,
  Search,
  Sun,
  Moon,
} from "lucide-react";
import { Button } from "./ui/button";
import { Badge } from "./ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "./ui/command";
import { Avatar, AvatarFallback, AvatarImage } from "./ui/avatar";
import { formatRoleName } from "../utils/permissions";
import {
  navigationGroups,
  findBreadcrumb,
  getVisibleNavigationGroups,
  type NavMode,
} from "./shell/navigation";
import { prefetchDashboardRoute } from "../routes";
import { BrandMark } from "./cosmic/BrandMark";
import { WalkthroughTour } from "./walkthrough/WalkthroughTour";
import { readLocalWalkthroughCompletedAt } from "./walkthrough/walkthroughSteps";

const NAV_MODE_STORAGE_KEY = "dataspeak_nav_mode";
const COLLAPSED_GROUPS_STORAGE_KEY = "dataspeak_nav_collapsed_groups";

export interface DashboardOutletContext {
  currentUser: PermissionUser | null;
  startWalkthrough?: () => void;
  walkthroughCompletedAt?: string | null;
  isWalkthroughOpen?: boolean;
}

export function DashboardLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { resolvedTheme, setTheme } = useTheme();
  const isDark = resolvedTheme === "dark";
  const isChatRoute = pathname.replace(/\/$/, "") === "/dashboard/chat";

  const [currentUser, setCurrentUser] = useState<PermissionUser | null>(() => getStoredUser());
  const [userName, setUserName] = useState(
    () => currentUser?.full_name || currentUser?.email || "User"
  );
  const [userRole, setUserRole] = useState(() => currentUser?.role || "Member");
  const [userAvatar, setUserAvatar] = useState("");
  const [organizationName, setOrganizationName] = useState("Workspace");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(() => {
    try {
      return localStorage.getItem("dataspeak_sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });
  const [navMode, setNavMode] = useState<NavMode>(() => {
    try {
      return localStorage.getItem(NAV_MODE_STORAGE_KEY) === "all" ? "all" : "focused";
    } catch {
      return "focused";
    }
  });
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>(() => {
    try {
      const raw = localStorage.getItem(COLLAPSED_GROUPS_STORAGE_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  });
  const [walkthroughOpen, setWalkthroughOpen] = useState(false);
  const [walkthroughCompletedAt, setWalkthroughCompletedAt] = useState<string | null>(() =>
    readLocalWalkthroughCompletedAt()
  );
  const [announcements, setAnnouncements] = useState<
    { id: number; title: string; message: string; severity: "info" | "warning" | "maintenance" }[]
  >([]);
  const [dismissedAnnouncementIds, setDismissedAnnouncementIds] = useState<number[]>(() => {
    try {
      const raw = sessionStorage.getItem("dataspeak_dismissed_announcements");
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });

  useEffect(() => {
    const token = localStorage.getItem("token");
    if (!token) return;
    let active = true;
    fetch(`${API_BASE_URL}/api/system/announcements/active`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((res) => (res.ok ? res.json() : []))
      .then((rows) => {
        if (active && Array.isArray(rows)) setAnnouncements(rows);
      })
      .catch(() => {
        // Non-fatal: dashboard continues without announcement banner.
      });
    return () => {
      active = false;
    };
  }, []);

  const visibleAnnouncements = announcements.filter(
    (a) => a.severity === "maintenance" || !dismissedAnnouncementIds.includes(a.id)
  );

  const dismissAnnouncement = (id: number) => {
    setDismissedAnnouncementIds((prev) => {
      const next = prev.includes(id) ? prev : [...prev, id];
      try {
        sessionStorage.setItem("dataspeak_dismissed_announcements", JSON.stringify(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  };

  const visibleNavigationGroups = useMemo(
    () => getVisibleNavigationGroups(navMode, pathname),
    [navMode, pathname]
  );

  const handleSetNavMode = (mode: NavMode) => {
    setNavMode(mode);
    try {
      localStorage.setItem(NAV_MODE_STORAGE_KEY, mode);
    } catch {
      // Ignore storage errors
    }
  };

  const toggleGroupCollapsed = (groupTitle: string) => {
    setCollapsedGroups((prev) => {
      const next = { ...prev, [groupTitle]: !prev[groupTitle] };
      try {
        localStorage.setItem(COLLAPSED_GROUPS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  };

  const startWalkthrough = () => {
    setWalkthroughOpen(true);
  };

  const activeBreadcrumb = useMemo(() => findBreadcrumb(pathname), [pathname]);

  // One place sets the tab title for every dashboard page (L14).
  useEffect(() => {
    document.title = `${activeBreadcrumb.page} | DataSpeakAI`;
  }, [activeBreadcrumb.page]);

  // Idle-prefetch the top sidebar routes so initial clicks don't stall on cold chunk fetches.
  useEffect(() => {
    const topRoutes = [
      "/dashboard/chat",
      "/dashboard/databases",
      "/dashboard/insights",
      "/dashboard/csv-analytics",
      "/dashboard/billing",
    ];
    const runPrefetch = () => {
      for (const href of topRoutes) {
        prefetchDashboardRoute(href);
      }
    };
    const win = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    if (typeof win.requestIdleCallback === "function") {
      const idleId = win.requestIdleCallback(runPrefetch, { timeout: 2500 });
      return () => {
        win.cancelIdleCallback?.(idleId);
      };
    }
    const timer = window.setTimeout(runPrefetch, 1500);
    return () => window.clearTimeout(timer);
  }, []);

  // Close mobile drawer on navigation
  useEffect(() => {
    setMobileMenuOpen(false);
  }, [pathname]);

  // Close mobile drawer on Escape; open Cmd+K palette on Cmd/Ctrl+K
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && mobileMenuOpen) {
        setMobileMenuOpen(false);
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileMenuOpen]);

  const toggleSidebar = () => {
    setIsCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("dataspeak_sidebar_collapsed", String(next));
      } catch {}
      return next;
    });
  };

  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth < 768) {
        setIsCollapsed(true);
      }
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    const fetchProfile = async () => {
      try {
        const token = localStorage.getItem("token");
        if (!token) {
          navigate("/login");
          return;
        }

        const userRes = await fetch(`${API_BASE_URL}/api/auth/me`, {
          headers: { Authorization: `Bearer ${token}` },
        });

        if (!userRes.ok) {
          localStorage.removeItem("token");
          setStoredUser(null);
          setCurrentUser(null);
          navigate("/login");
          return;
        }

        const userData = await userRes.json();
        setCurrentUser(userData);
        setStoredUser(userData);
        if (typeof userData.walkthrough_completed_at === "string") {
          setWalkthroughCompletedAt(userData.walkthrough_completed_at);
        }

        if (canAccessPlatformConsole(userData) && !userData.tenant_id) {
          navigate("/platform", { replace: true });
          return;
        }

        setUserName(userData.full_name || userData.email);
        setUserRole(userData.role || "Member");
        setUserAvatar(userData.avatar_url || "");

        const tenantRes = await fetch(`${API_BASE_URL}/api/tenant/current`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (tenantRes.ok) {
          const tenantData = await tenantRes.json();
          setOrganizationName(tenantData?.name?.trim() || "Workspace");
        } else {
          setOrganizationName("Workspace");
        }
      } catch (err) {
        console.error("Failed to fetch profile", err);
        setOrganizationName((prev) => (!prev || prev === "Loading..." ? "Workspace" : prev));
      }
    };
    fetchProfile();

    window.addEventListener("profileUpdated", fetchProfile);
    return () => window.removeEventListener("profileUpdated", fetchProfile);
  }, [navigate]);

  const handleLogout = () => {
    localStorage.removeItem("token");
    setStoredUser(null);
    setCurrentUser(null);
    navigate("/login");
  };

  const renderSidebarContent = (collapsed: boolean, isMobile = false) => (
    <>
      {/* Sidebar Brand Header */}
      <div
        className={`px-4 py-4 flex items-center ${
          collapsed ? "justify-center px-2" : "justify-between gap-2.5"
        }`}
      >
        <Link
          to="/dashboard"
          className="flex items-center gap-2.5 min-w-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg"
        >
          {collapsed ? (
            <BrandMark compact />
          ) : (
            <div className="flex flex-col overflow-hidden">
              <BrandMark className="text-sidebar-foreground text-base leading-none" />
              <span className="mono text-xs uppercase tracking-[0.12em] text-muted-foreground mt-1.5 pl-[32px]">
                Enterprise BI
              </span>
            </div>
          )}
        </Link>

        {isMobile && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Close navigation menu"
            onClick={() => setMobileMenuOpen(false)}
            className="h-11 w-11 md:hidden focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X className="w-4 h-4" />
          </Button>
        )}
      </div>

      {/* Workspace View Mode Switch (Focused Core 8 vs All Features 22) */}
      {!collapsed && (
        <div className="px-3 pb-2">
          <div
            role="group"
            aria-label="Sidebar view mode"
            className="grid grid-cols-2 gap-1 rounded-xl border border-border bg-muted/60 p-1"
          >
            <button
              type="button"
              aria-pressed={navMode === "focused"}
              onClick={() => handleSetNavMode("focused")}
              className={`rounded-lg px-2 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                navMode === "focused"
                  ? "bg-card text-foreground border border-border/80 shadow-xs"
                  : "text-muted-foreground hover:text-foreground border border-transparent"
              }`}
            >
              Focused (8)
            </button>
            <button
              type="button"
              aria-pressed={navMode === "all"}
              onClick={() => handleSetNavMode("all")}
              className={`rounded-lg px-2 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                navMode === "all"
                  ? "bg-card text-foreground border border-border/80 shadow-xs"
                  : "text-muted-foreground hover:text-foreground border border-transparent"
              }`}
            >
              All (22)
            </button>
          </div>
        </div>
      )}

      {/* Navigation Sections */}
      <nav
        aria-label="Primary navigation"
        className="flex-1 px-3 py-2 space-y-4 overflow-y-auto overflow-x-hidden custom-sidebar-scroll"
      >
        {visibleNavigationGroups.map((group, gIdx) => {
          const isGroupCollapsed = navMode === "all" && Boolean(collapsedGroups[group.title]);
          return (
            <div key={group.title} className="space-y-1">
              {!collapsed ? (
                navMode === "all" ? (
                  <button
                    type="button"
                    aria-expanded={!isGroupCollapsed}
                    onClick={() => toggleGroupCollapsed(group.title)}
                    className="w-full flex items-center justify-between mono text-xs font-normal text-muted-foreground hover:text-foreground tracking-[0.1em] uppercase px-3 pt-1 pb-1 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span>{group.title}</span>
                    <ChevronDown
                      className={`w-3.5 h-3.5 transition-transform ${
                        isGroupCollapsed ? "-rotate-90" : ""
                      }`}
                    />
                  </button>
                ) : (
                  <div className="mono text-xs font-normal text-muted-foreground tracking-[0.1em] uppercase px-3 pt-1 pb-1">
                    {group.title}
                  </div>
                )
              ) : (
                gIdx > 0 && <div className="border-t border-hairline my-2 mx-1" />
              )}

              {(!isGroupCollapsed || collapsed) &&
                group.items.map((item) => (
                  <NavLink
                    key={item.href}
                    to={item.href}
                    end={item.href === "/dashboard"}
                    onMouseEnter={() => prefetchDashboardRoute(item.href)}
                    onFocus={() => prefetchDashboardRoute(item.href)}
                    title={collapsed ? item.name : undefined}
                    aria-label={collapsed ? item.name : undefined}
                    className={({ isActive }) =>
                      `group flex items-center rounded-[10px] text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        collapsed
                          ? "justify-center h-10 w-10 mx-auto"
                          : "gap-3 px-3 py-2 w-full"
                      } ${
                        isActive
                          ? "nav-item-active text-sidebar-foreground"
                          : "text-subtle-foreground hover:text-sidebar-foreground hover:bg-muted/70"
                      }`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <item.icon
                          strokeWidth={1.8}
                          className={`w-4 h-4 shrink-0 transition-colors ${
                            isActive
                              ? "text-primary"
                              : "text-muted-foreground group-hover:text-sidebar-foreground"
                          }`}
                        />
                        {!collapsed && <span className="truncate">{item.name}</span>}
                      </>
                    )}
                  </NavLink>
                ))}
            </div>
          );
        })}

      </nav>

      {/* Bottom Profile Footer */}
      <div className="p-3 border-t border-hairline mt-auto">
        <div className={`flex items-center ${collapsed ? "justify-center" : "justify-between"} gap-1 p-1 rounded-lg`}>
          <button
            type="button"
            onClick={() => navigate("/dashboard/settings")}
            aria-label="Open account settings"
            className="flex items-center gap-2.5 overflow-hidden cursor-pointer flex-1 min-w-0 text-left rounded-lg p-1 hover:bg-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            title="Settings"
          >
            <Avatar className="w-8 h-8 rounded-full ring-1 ring-border shrink-0">
              <AvatarImage
                src={
                  userAvatar
                    ? userAvatar.startsWith("http")
                      ? userAvatar
                      : `${API_BASE_URL}${userAvatar}`
                    : ""
                }
              />
              <AvatarFallback className="avatar-gradient font-bold text-xs">
                {userName ? userName.charAt(0).toUpperCase() : "A"}
              </AvatarFallback>
            </Avatar>
            {!collapsed && (
              <div className="flex flex-col overflow-hidden text-left min-w-0">
                <span className="text-sm font-medium text-sidebar-foreground truncate leading-tight">
                  {userName || "Administrator"}
                </span>
                <span className="text-xs text-muted-foreground truncate leading-tight mt-0.5">
                  {organizationName || userRole || "admin"}
                </span>
              </div>
            )}
          </button>
          {!collapsed && (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={handleLogout}
              aria-label="Log out"
              title="Log out"
              className="h-9 w-9 text-muted-foreground hover:text-destructive shrink-0"
            >
              <LogOut className="w-4 h-4" />
            </Button>
          )}
        </div>
      </div>
    </>
  );

  return (
    <div className="dashboard-shell-enter flex h-screen bg-background text-foreground font-sans">
      {/* Mobile Overlay Drawer (< 768px) */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div
            className="fixed inset-0 bg-[#02030A]/60 backdrop-blur-xs"
            aria-hidden="true"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] bg-sidebar border-r border-sidebar-border flex flex-col shadow-xl">
            {renderSidebarContent(false, true)}
          </aside>
        </div>
      )}

      {/* Desktop Collapsible Rail (>= 768px) */}
      <aside
        className={`hidden md:flex relative bg-sidebar border-r border-sidebar-border flex-col transition-all duration-300 ease-in-out shrink-0 select-none z-20 ${
          isCollapsed ? "w-16" : "w-64"
        }`}
      >
        <div className="absolute top-1/2 -translate-y-1/2 right-0 translate-x-1/2 z-30 group">
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="w-7 h-7 rounded-full bg-card border border-border hover:border-primary flex items-center justify-center transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {isCollapsed ? (
              <ChevronRight className="w-3.5 h-3.5 text-muted-foreground group-hover:text-primary" />
            ) : (
              <ChevronLeft className="w-3.5 h-3.5 text-muted-foreground group-hover:text-primary" />
            )}
          </button>
        </div>

        {renderSidebarContent(isCollapsed, false)}
      </aside>

      {/* Main Content Area */}
      <div className="relative flex-1 min-w-0 flex flex-col overflow-hidden">
        <div aria-hidden="true" className="app-stars pointer-events-none absolute inset-0" />
        {/* Top Bar Header */}
        <header className="relative z-10 border-b border-border bg-background/95 backdrop-blur-sm px-3 sm:px-6 py-2.5 sm:py-3 shrink-0">
          <div className="flex items-center justify-between gap-2 sm:gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="Open navigation menu"
                onClick={() => setMobileMenuOpen(true)}
                className="h-11 w-11 md:hidden shrink-0 focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Menu className="w-5 h-5" />
              </Button>

              <nav aria-label="Breadcrumb" className="min-w-0">
                <div className="mono flex items-center gap-1.5 text-xs uppercase tracking-[0.08em] text-muted-foreground">
                  <span className="truncate">{activeBreadcrumb.section}</span>
                  <span>/</span>
                </div>
                <div className="text-sm sm:text-base font-semibold text-foreground tracking-tight truncate">
                  {activeBreadcrumb.page}
                </div>
              </nav>
            </div>

            <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCommandOpen(true)}
                className="hidden sm:inline-flex items-center gap-2 h-9 px-3 text-xs text-muted-foreground bg-input-background dark:bg-input-background focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Search className="w-3.5 h-3.5" />
                <span>Quick jump…</span>
                <kbd className="px-1.5 py-0.5 rounded-[5px] border border-input text-muted-foreground font-mono text-xs">
                  ⌘K
                </kbd>
              </Button>

              <div className="hidden lg:inline-flex items-center gap-2 h-9 px-3 rounded-[10px] border border-border bg-card text-xs font-medium text-foreground">
                <Building2 className="w-3.5 h-3.5 text-muted-foreground" />
                <span className="truncate max-w-[160px]">{organizationName}</span>
              </div>

              <Badge variant="outline" className="text-xs font-medium hidden xl:inline-flex">
                {formatRoleName(userRole)}
              </Badge>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={startWalkthrough}
                aria-label="Start System Walkthrough"
                className="gap-1.5 h-9 px-2.5 sm:px-3 text-xs"
              >
                <Compass className="w-3.5 h-3.5 text-primary" />
                <span className="hidden md:inline">Start System Walkthrough</span>
              </Button>

              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
                onClick={() => setTheme(isDark ? "light" : "dark")}
                className="h-9 w-9"
              >
                {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </Button>

              <Button asChild variant="ghost" size="icon" className="h-9 w-9">
                <Link to="/dashboard/alerts" aria-label="View alerts">
                  <Bell className="w-4 h-4" />
                </Link>
              </Button>

              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="ghost" className="gap-2 h-9 pl-1 pr-2">
                    <Avatar className="w-7 h-7">
                      <AvatarImage
                        src={
                          userAvatar
                            ? userAvatar.startsWith("http")
                              ? userAvatar
                              : `${API_BASE_URL}${userAvatar}`
                            : ""
                        }
                      />
                      <AvatarFallback className="avatar-gradient text-xs font-bold">
                        {userName ? userName.charAt(0).toUpperCase() : "A"}
                      </AvatarFallback>
                    </Avatar>
                    <span className="hidden sm:inline text-xs font-medium text-foreground max-w-[140px] truncate">
                      {userName}
                    </span>
                    <ChevronDown className="w-3.5 h-3.5 text-muted-foreground" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-56 text-xs">
                  <DropdownMenuLabel>My Account</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    onClick={() => navigate("/dashboard/settings?tab=profile")}
                    className="cursor-pointer"
                  >
                    Profile
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => navigate("/dashboard/settings?tab=billing")}
                    className="cursor-pointer"
                  >
                    Billing
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => navigate("/dashboard/settings?tab=team")}
                    className="cursor-pointer"
                  >
                    Team
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={handleLogout} className="text-destructive cursor-pointer">
                    Log out
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>
        </header>

        {visibleAnnouncements.length > 0 && (
          <div className="space-y-1 border-b border-border bg-muted/40 px-3 py-2 sm:px-6" role="status" aria-live="polite">
            {visibleAnnouncements.map((a) => (
              <div
                key={a.id}
                className={`flex items-start justify-between gap-3 rounded-md border px-3 py-2 text-xs ${
                  a.severity === "maintenance"
                    ? "border-destructive/40 bg-destructive/10 text-destructive"
                    : a.severity === "warning"
                      ? "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300"
                      : "border-primary/30 bg-primary/10 text-foreground"
                }`}
              >
                <div className="min-w-0">
                  <span className="font-semibold">{a.title}:</span>{" "}
                  <span>{a.message}</span>
                </div>
                {a.severity !== "maintenance" && (
                  <button
                    type="button"
                    onClick={() => dismissAnnouncement(a.id)}
                    className="shrink-0 rounded p-0.5 hover:bg-background/50"
                    aria-label={`Dismiss announcement ${a.title}`}
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Page Content */}
        <main
          className={`premium-dashboard premium-page relative flex-1 min-h-0 ${
            isChatRoute ? "overflow-hidden p-0" : "overflow-auto p-3 sm:p-6"
          }`}
        >
          <Outlet
            context={{
              currentUser,
              startWalkthrough,
              walkthroughCompletedAt,
              isWalkthroughOpen: walkthroughOpen,
            } satisfies DashboardOutletContext}
          />
        </main>
      </div>

      <WalkthroughTour
        open={walkthroughOpen}
        onOpenChange={setWalkthroughOpen}
        completedAt={walkthroughCompletedAt}
        onCompletedAtChange={setWalkthroughCompletedAt}
      />

      {/* Cmd+K Quick-Jump Command Palette */}
      <CommandDialog open={commandOpen} onOpenChange={setCommandOpen}>
        <CommandInput placeholder="Jump to any workspace page..." />
        <CommandList>
          <CommandEmpty>No matching pages found.</CommandEmpty>
          {navigationGroups.map((group) => (
            <CommandGroup key={group.title} heading={group.title}>
              {group.items.map((item) => (
                <CommandItem
                  key={item.href}
                  value={`${group.title} ${item.name}`}
                  onSelect={() => {
                    navigate(item.href);
                    setCommandOpen(false);
                  }}
                >
                  <item.icon className="mr-2 h-4 w-4" />
                  <span>{item.name}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          ))}
        </CommandList>
      </CommandDialog>
    </div>
  );
}
