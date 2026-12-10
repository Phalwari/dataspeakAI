import { Outlet, Link, useNavigate, useLocation } from "react-router";
import { useState, useEffect, useMemo } from "react";
import { useTheme } from "next-themes";
import { API_BASE_URL } from "../config/api";
import { PermissionUser, canAccessPlatformConsole, getStoredUser, setStoredUser } from "../utils/permissions";
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Menu,
  X,
  Search,
  Sun,
  Moon,
  Sparkles,
  CornerDownLeft,
} from "lucide-react";
import { Button } from "./ui/button";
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
import { HUBS, findActiveNav, resolveTabHref } from "./shell/navigation";
import { BrandMark } from "./cosmic/BrandMark";
import { cn } from "./ui/utils";

export interface DashboardOutletContext {
  currentUser: PermissionUser | null;
}

interface UsageMeter {
  used: number;
  limit: number;
  plan?: string;
}

function initialsOf(name: string): string {
  const parts = name.trim().split(/[\s@._-]+/).filter(Boolean);
  if (parts.length === 0) return "A";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}

function avatarSrc(url: string): string {
  if (!url) return "";
  return url.startsWith("http") ? url : `${API_BASE_URL}${url}`;
}

export function DashboardLayout() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { resolvedTheme, setTheme } = useTheme();
  const isDark = resolvedTheme === "dark";
  const isChatRoute = pathname.replace(/\/$/, "") === "/dashboard/chat";

  const [userName, setUserName] = useState("Loading...");
  const [userRole, setUserRole] = useState("Member");
  const [userAvatar, setUserAvatar] = useState("");
  const [currentUser, setCurrentUser] = useState<PermissionUser | null>(() => getStoredUser());
  const [organizationName, setOrganizationName] = useState("");
  const [usage, setUsage] = useState<UsageMeter | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [isCollapsed, setIsCollapsed] = useState(() => {
    try {
      return localStorage.getItem("dataspeak_sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });

  const active = useMemo(() => findActiveNav(pathname), [pathname]);
  const breadcrumb = useMemo(() => {
    const clean = pathname.replace(/\/$/, "");
    const page = clean === "/dashboard/upload-documents" ? "Upload documents" : active.tab.label;
    return { section: active.hub.key === "overview" ? "Workspace" : active.hub.label, page };
  }, [active, pathname]);

  // One place sets the tab title for every dashboard page (L14).
  useEffect(() => {
    document.title = `${breadcrumb.page} | DataSpeakAI`;
  }, [breadcrumb.page]);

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

        if (canAccessPlatformConsole(userData) && !userData.tenant_id) {
          navigate("/platform", { replace: true });
          return;
        }

        setUserName(userData.full_name || userData.email);
        setUserRole(userData.role || "Member");
        setUserAvatar(userData.avatar_url || "");

        const headers = { Authorization: `Bearer ${token}` };
        const [tenantRes, usageRes] = await Promise.all([
          fetch(`${API_BASE_URL}/api/tenant/current`, { headers }),
          fetch(`${API_BASE_URL}/api/usage?period=30d`, { headers }).catch(() => null),
        ]);
        if (tenantRes.ok) {
          const tenantData = await tenantRes.json();
          setOrganizationName(tenantData.name);
        }
        if (usageRes && usageRes.ok) {
          const u = await usageRes.json();
          const used = Number(u.billable_units_used);
          const limit = Number(u.billable_units_limit);
          // Only show the meter when the API reports a real limit.
          setUsage(Number.isFinite(used) && Number.isFinite(limit) && limit > 0 ? { used, limit, plan: u.plan } : null);
        }
      } catch (err) {
        console.error("Failed to fetch profile", err);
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

  const runCommand = (href: string) => {
    navigate(href);
    setCommandOpen(false);
    setCommandQuery("");
  };

  const usagePct = usage ? Math.min(100, Math.round((usage.used / usage.limit) * 100)) : 0;
  const displayName = userName === "Loading..." ? "" : userName;

  const renderSidebarContent = (collapsed: boolean, isMobile = false) => (
    <div className={cn("flex h-full flex-col gap-5", collapsed ? "px-2.5 py-5" : "px-3.5 pb-[18px] pt-5")}>
      {/* Brand */}
      <div className={cn("flex items-center", collapsed ? "justify-center" : "justify-between gap-2 px-2")}>
        <Link
          to="/dashboard"
          aria-label="DataSpeakAI overview"
          className="rounded-lg text-sidebar-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <BrandMark compact={collapsed} />
        </Link>
        {isMobile && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Close navigation menu"
            onClick={() => setMobileMenuOpen(false)}
            className="h-10 w-10 md:hidden"
          >
            <X className="w-4 h-4" />
          </Button>
        )}
      </div>

      {/* Workspace card (single workspace per account: no switcher) */}
      {!collapsed && organizationName && (
        <div className="flex h-12 items-center gap-2.5 rounded-xl border border-border bg-card px-2.5">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-segment font-bold text-xs text-violet dark:text-violet-soft">
            {initialsOf(organizationName)}
          </span>
          <span className="flex min-w-0 flex-col">
            <span className="truncate text-sm font-medium">{organizationName}</span>
            {usage?.plan && (
              <span className="truncate text-[11px] capitalize text-muted-foreground">{usage.plan} plan</span>
            )}
          </span>
        </div>
      )}

      {/* Hubs */}
      <nav
        aria-label="Primary navigation"
        className="-mx-1 flex flex-col gap-1 overflow-y-auto overflow-x-hidden px-1 custom-sidebar-scroll"
      >
        {HUBS.map((hub) => {
          const isActive = hub === active.hub;
          const Icon = hub.icon;
          return (
            <Link
              key={hub.key}
              to={resolveTabHref(hub.tabs[0])}
              aria-current={isActive ? "page" : undefined}
              title={collapsed ? hub.label : undefined}
              aria-label={collapsed ? hub.label : undefined}
              className={cn(
                "group flex h-11 shrink-0 items-center rounded-[10px] text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                collapsed ? "mx-auto w-11 justify-center" : "gap-3 px-3",
                isActive
                  ? "text-sidebar-foreground shadow-[inset_2px_0_0_var(--primary)]"
                  : "text-subtle-foreground hover:bg-muted/70 hover:text-sidebar-foreground",
              )}
              style={
                isActive
                  ? {
                      background:
                        "linear-gradient(90deg, color-mix(in srgb, var(--primary) 16%, transparent), color-mix(in srgb, var(--primary) 3%, transparent))",
                    }
                  : undefined
              }
            >
              <Icon className={cn("size-[18px] shrink-0", isActive && "text-primary")} strokeWidth={1.7} aria-hidden="true" />
              {!collapsed && <span className="flex-1 truncate">{hub.label}</span>}
            </Link>
          );
        })}
      </nav>

      <div className="flex-1" />

      {/* Usage meter: real billable units for this billing period */}
      {!collapsed && usage && (
        <div className="flex flex-col gap-2 rounded-xl border border-border bg-card p-3.5">
          <div className="flex justify-between text-xs">
            <span className="text-subtle-foreground">Usage this month</span>
            <span className="font-mono text-foreground">{usagePct}%</span>
          </div>
          <div
            className="h-1.5 overflow-hidden rounded-full bg-border"
            role="progressbar"
            aria-label="Usage this month"
            aria-valuenow={usagePct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="h-1.5 rounded-full"
              style={{ width: `${usagePct}%`, background: "linear-gradient(90deg, var(--primary), var(--violet))" }}
            />
          </div>
          <span className="font-mono text-[11px] text-muted-foreground">
            {usage.used.toLocaleString()} / {usage.limit.toLocaleString()} units
          </span>
        </div>
      )}

      {/* User row */}
      <div className={cn("flex items-center gap-2.5", collapsed ? "flex-col" : "px-1.5")}>
        <button
          type="button"
          onClick={() => navigate("/dashboard/settings")}
          aria-label="Open account settings"
          title="Settings"
          className="flex min-w-0 flex-1 items-center gap-2.5 rounded-lg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Avatar className="size-[34px] shrink-0">
            <AvatarImage src={avatarSrc(userAvatar)} />
            <AvatarFallback
              className="font-bold text-[13px] text-[#02030A]"
              style={{ background: "linear-gradient(135deg, #3DF5FF, #9D5CFF)" }}
            >
              {initialsOf(displayName || "A")}
            </AvatarFallback>
          </Avatar>
          {!collapsed && (
            <span className="flex min-w-0 flex-col">
              <span className="truncate text-sm font-medium text-sidebar-foreground">{displayName || "Account"}</span>
              <span className="truncate text-xs text-muted-foreground">{formatRoleName(userRole)}</span>
            </span>
          )}
        </button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={handleLogout}
          aria-label="Log out"
          title="Log out"
          className="size-9 shrink-0 text-subtle-foreground hover:text-destructive"
        >
          <LogOut className="size-[17px]" />
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen bg-background text-foreground font-sans">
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
        className={cn(
          "hidden md:flex relative bg-sidebar border-r border-sidebar-border flex-col transition-[width] duration-300 ease-in-out shrink-0 select-none z-20",
          isCollapsed ? "w-[72px]" : "w-[248px]",
        )}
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

        {/* Top Bar */}
        <header className="relative z-10 flex shrink-0 items-center gap-3 border-b border-hairline bg-background/70 px-3 py-3 backdrop-blur-md sm:px-8 sm:py-3.5">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Open navigation menu"
            onClick={() => setMobileMenuOpen(true)}
            className="h-11 w-11 md:hidden shrink-0"
          >
            <Menu className="w-5 h-5" />
          </Button>

          <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
            <ol className="flex min-w-0 items-center gap-2 font-mono text-xs text-muted-foreground">
              <li className="truncate">{breadcrumb.section}</li>
              <li aria-hidden="true" className="text-border">/</li>
              <li className="truncate text-subtle-foreground" aria-current="page">
                {breadcrumb.page}
              </li>
            </ol>
          </nav>

          <button
            type="button"
            onClick={() => setCommandOpen(true)}
            className="hidden h-10 w-[280px] items-center gap-2.5 rounded-[10px] border border-border bg-input-background px-3.5 text-sm text-muted-foreground transition-colors hover:border-primary/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:flex"
          >
            <Search className="size-4" aria-hidden="true" />
            <span className="flex-1 text-left">Ask or jump to…</span>
            <kbd className="rounded-[5px] border border-input px-1.5 py-0.5 font-mono text-[11px]">⌘K</kbd>
          </button>
          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={() => setCommandOpen(true)}
            aria-label="Ask or jump to"
            className="sm:hidden"
          >
            <Search className="size-4" />
          </Button>

          <Button
            type="button"
            variant="outline"
            size="icon"
            aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
            onClick={() => setTheme(isDark ? "light" : "dark")}
          >
            {isDark ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
          </Button>

          <Button asChild variant="outline" size="icon">
            <Link to="/dashboard/alerts" aria-label="View alerts">
              <Bell className="size-[18px]" />
            </Link>
          </Button>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                aria-label="Your account"
                className="rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Avatar className="size-10">
                  <AvatarImage src={avatarSrc(userAvatar)} />
                  <AvatarFallback
                    className="font-bold text-sm text-[#02030A]"
                    style={{ background: "linear-gradient(135deg, #3DF5FF, #9D5CFF)" }}
                  >
                    {initialsOf(displayName || "A")}
                  </AvatarFallback>
                </Avatar>
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
              <DropdownMenuLabel className="flex flex-col gap-0.5">
                <span className="truncate text-sm">{displayName || "My account"}</span>
                <span className="truncate text-xs font-normal text-muted-foreground">
                  {formatRoleName(userRole)}
                  {organizationName ? ` · ${organizationName}` : ""}
                </span>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => navigate("/dashboard/settings?tab=profile")} className="cursor-pointer">
                Profile
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigate("/dashboard/billing")} className="cursor-pointer">
                Billing
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => navigate("/dashboard/settings?tab=team")} className="cursor-pointer">
                Team
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={handleLogout} className="text-destructive cursor-pointer">
                Log out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </header>

        {/* Page Content */}
        <main
          className={cn(
            "premium-dashboard premium-page relative flex-1 min-h-0",
            isChatRoute ? "overflow-hidden p-0" : "overflow-auto px-4 py-6 sm:px-8 sm:py-7",
          )}
        >
          <Outlet context={{ currentUser } satisfies DashboardOutletContext} />
        </main>
      </div>

      {/* Cmd+K: ask a question or jump to any hub tab */}
      <CommandDialog
        open={commandOpen}
        onOpenChange={(open) => {
          setCommandOpen(open);
          if (!open) setCommandQuery("");
        }}
      >
        <CommandInput
          placeholder="Ask a question or jump to a page…"
          value={commandQuery}
          onValueChange={setCommandQuery}
        />
        <CommandList>
          <CommandEmpty>No matching pages.</CommandEmpty>
          {commandQuery.trim().length > 0 && (
            <CommandGroup heading="Ask AI" forceMount>
              <CommandItem
                value={`ask ${commandQuery}`}
                forceMount
                onSelect={() => runCommand(`/dashboard/chat?q=${encodeURIComponent(commandQuery.trim())}`)}
              >
                <Sparkles className="mr-2 h-4 w-4 text-primary" />
                <span className="truncate">Ask: “{commandQuery.trim()}”</span>
                <CornerDownLeft className="ml-auto h-3.5 w-3.5 text-muted-foreground" />
              </CommandItem>
            </CommandGroup>
          )}
          {HUBS.map((hub) => (
            <CommandGroup key={hub.key} heading={hub.label}>
              {hub.tabs.map((tab) => (
                <CommandItem
                  key={`${hub.key}-${tab.label}`}
                  value={`${hub.label} ${tab.label} ${tab.keywords ?? ""}`}
                  onSelect={() => runCommand(resolveTabHref(tab))}
                >
                  <hub.icon className="mr-2 h-4 w-4" />
                  <span>{tab.label}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          ))}
        </CommandList>
      </CommandDialog>
    </div>
  );
}
