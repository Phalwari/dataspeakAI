import { Outlet, NavLink, Link, useNavigate, useLocation } from "react-router";
import { useState, useEffect, useMemo } from "react";
import { useTheme } from "next-themes";
import { API_BASE_URL } from "../config/api";
import { PermissionUser, getStoredUser, setStoredUser } from "../utils/permissions";
import {
  LayoutDashboard,
  Database,
  Key,
  MessageSquare,
  FileText,
  Settings,
  Bell,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  BookOpen,
  BookMarked,
  ShieldCheck,
  BookmarkCheck,
  ClipboardCheck,
  Lightbulb,
  Activity,
  Building2,
  MessageSquareCode,
  Sparkles,
  FileSpreadsheet,
  ShieldAlert,
  GitMerge,
  KeyRound,
  CreditCard,
  LogOut,
  Menu,
  X,
  Search,
  Sun,
  Moon,
  Gauge,
  PhoneCall,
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

interface NavItem {
  name: string;
  href: string;
  icon: any;
}

interface NavSection {
  title: string;
  items: NavItem[];
}

const navigationGroups: NavSection[] = [
  {
    title: "Workspace",
    items: [
      { name: "Overview", href: "/dashboard", icon: LayoutDashboard },
      { name: "AI Assistant", href: "/dashboard/chat", icon: MessageSquare },
    ],
  },
  {
    title: "Data Sources",
    items: [
      { name: "Databases", href: "/dashboard/databases", icon: Database },
      { name: "Knowledge Base", href: "/dashboard/knowledge-base", icon: BookOpen },
      { name: "Business Glossary", href: "/dashboard/glossary", icon: BookMarked },
      { name: "Governed Joins", href: "/dashboard/joins", icon: GitMerge },
    ],
  },
  {
    title: "Insights",
    items: [
      { name: "DB Insights", href: "/dashboard/insights", icon: Sparkles },
      { name: "CSV Analytics", href: "/dashboard/csv-analytics", icon: FileSpreadsheet },
      { name: "AI Insights", href: "/dashboard/ai-insights", icon: Lightbulb },
      { name: "Saved Analyses", href: "/dashboard/analyses", icon: BookmarkCheck },
    ],
  },
  {
    title: "Quality & Ops",
    items: [
      { name: "Evidence Explorer", href: "/dashboard/evidence", icon: ShieldCheck },
      { name: "Feedback & Eval", href: "/dashboard/feedback", icon: ClipboardCheck },
      { name: "Alerts", href: "/dashboard/alerts", icon: Bell },
      { name: "Monitoring", href: "/dashboard/monitoring", icon: Gauge },
    ],
  },
  {
    title: "Platform",
    items: [
      { name: "Chatbot Widget", href: "/dashboard/chatbot", icon: MessageSquareCode },
      { name: "Voice Support", href: "/dashboard/voice-support", icon: PhoneCall },
      { name: "API Keys", href: "/dashboard/api-keys", icon: Key },
      { name: "AI Credentials", href: "/dashboard/ai-credentials", icon: Sparkles },
    ],
  },
  {
    title: "System",
    items: [
      { name: "Usage", href: "/dashboard/usage", icon: Activity },
      { name: "Logs", href: "/dashboard/logs", icon: FileText },
      { name: "Identity & Audit", href: "/dashboard/enterprise-identity", icon: KeyRound },
      { name: "Billing & Budgets", href: "/dashboard/billing", icon: CreditCard },
      { name: "Settings", href: "/dashboard/settings", icon: Settings },
    ],
  },
];

export interface DashboardOutletContext {
  currentUser: PermissionUser | null;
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
  const [isPlatformAdmin, setIsPlatformAdmin] = useState(false);
  const [currentUser, setCurrentUser] = useState<PermissionUser | null>(() => getStoredUser());
  const [organizationName, setOrganizationName] = useState("Loading...");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [isCollapsed, setIsCollapsed] = useState(() => {
    try {
      return localStorage.getItem("dataspeak_sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });

  const activeBreadcrumb = useMemo(() => {
    const clean = pathname.replace(/\/$/, "");
    if (clean.endsWith("/erd")) {
      return { section: "Data Sources", page: "Schema ERD" };
    }
    if (clean === "/dashboard/upload-documents") {
      return { section: "Data Sources", page: "Upload Documents" };
    }
    for (const group of navigationGroups) {
      for (const item of group.items) {
        if (item.href === clean) {
          return { section: group.title, page: item.name };
        }
      }
    }
    return { section: "Workspace", page: "Overview" };
  }, [pathname]);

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
        setUserName(userData.full_name || userData.email);
        setUserRole(userData.role || "Member");
        setUserAvatar(userData.avatar_url || "");
        setIsPlatformAdmin(Boolean(userData.is_platform_admin));

        const tenantRes = await fetch(`${API_BASE_URL}/api/tenant/current`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (tenantRes.ok) {
          const tenantData = await tenantRes.json();
          setOrganizationName(tenantData.name);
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

  const renderSidebarContent = (collapsed: boolean, isMobile = false) => (
    <>
      {/* Sidebar Brand Header */}
      <div
        className={`p-4 border-b border-sidebar-border flex items-center ${
          collapsed ? "justify-center px-2" : "justify-between gap-2.5"
        }`}
      >
        <Link
          to="/dashboard"
          className="flex items-center gap-2.5 min-w-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg"
        >
          <div className="w-8 h-8 rounded-lg bg-primary text-primary-foreground flex items-center justify-center shrink-0">
            <MessageSquareCode className="w-4 h-4" />
          </div>
          {!collapsed && (
            <div className="flex flex-col overflow-hidden">
              <span className="font-bold text-base text-sidebar-foreground tracking-tight leading-none">
                DataSpeak<span className="text-primary">AI</span>
              </span>
              <span className="text-xs text-muted-foreground font-medium mt-1">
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
            className="h-10 w-10 md:hidden"
          >
            <X className="w-4 h-4" />
          </Button>
        )}
      </div>

      {/* Navigation Sections */}
      <nav
        aria-label="Primary navigation"
        className="flex-1 px-3 py-3 space-y-4 overflow-y-auto overflow-x-hidden custom-sidebar-scroll"
      >
        {navigationGroups.map((group, gIdx) => (
          <div key={group.title} className="space-y-1">
            {!collapsed ? (
              <div className="text-xs font-semibold text-muted-foreground tracking-wider uppercase px-2.5 pt-1 pb-0.5">
                {group.title}
              </div>
            ) : (
              gIdx > 0 && <div className="border-t border-sidebar-border my-2 mx-1" />
            )}

            {group.items.map((item) => (
              <NavLink
                key={item.href}
                to={item.href}
                end={item.href === "/dashboard"}
                title={collapsed ? item.name : undefined}
                aria-label={collapsed ? item.name : undefined}
                className={({ isActive }) =>
                  `group flex items-center rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    collapsed
                      ? "justify-center h-10 w-10 mx-auto"
                      : "gap-3 px-3 py-2 w-full"
                  } ${
                    isActive
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-muted-foreground hover:text-sidebar-foreground hover:bg-muted"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <item.icon
                      className={`w-4 h-4 shrink-0 transition-colors ${
                        isActive
                          ? "text-primary-foreground"
                          : "text-muted-foreground group-hover:text-sidebar-foreground"
                      }`}
                    />
                    {!collapsed && <span className="truncate">{item.name}</span>}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        ))}

        {/* Conditional Platform Admin Navigation */}
        {isPlatformAdmin && (
          <div className="pt-2 mt-2 border-t border-sidebar-border">
            {!collapsed && (
              <div className="px-2.5 mb-1 text-xs font-semibold tracking-wider text-primary uppercase">
                Platform Operations
              </div>
            )}
            <NavLink
              to="/admin"
              title={collapsed ? "Platform Admin" : undefined}
              aria-label={collapsed ? "Platform Admin" : undefined}
              className={({ isActive }) =>
                `group flex items-center rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                  collapsed
                    ? "justify-center h-10 w-10 mx-auto"
                    : "justify-between px-3 py-2 w-full"
                } ${
                  isActive
                    ? "bg-primary text-primary-foreground shadow-xs font-semibold"
                    : "text-primary hover:bg-accent"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <div className="flex items-center gap-2.5">
                    <ShieldAlert
                      className={`w-4 h-4 shrink-0 ${
                        isActive ? "text-primary-foreground" : "text-primary"
                      }`}
                    />
                    {!collapsed && <span>Platform Admin</span>}
                  </div>
                  {!collapsed && (
                    <Badge variant="secondary" className="text-xs px-1.5 py-0 font-semibold">
                      Root
                    </Badge>
                  )}
                </>
              )}
            </NavLink>
          </div>
        )}
      </nav>

      {/* Bottom Profile Footer */}
      <div className="p-3 border-t border-sidebar-border mt-auto bg-muted/30">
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
              <AvatarFallback className="bg-primary text-primary-foreground font-semibold text-xs">
                {userName ? userName.charAt(0).toUpperCase() : "A"}
              </AvatarFallback>
            </Avatar>
            {!collapsed && (
              <div className="flex flex-col overflow-hidden text-left min-w-0">
                <span className="text-xs font-semibold text-sidebar-foreground truncate leading-tight">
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
    <div className="flex h-screen bg-background text-foreground font-sans">
      {/* Mobile Overlay Drawer (< 768px) */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-40 md:hidden">
          <div
            className="fixed inset-0 bg-black/50 backdrop-blur-xs"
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
            className="w-7 h-7 rounded-full bg-card border border-border shadow-xs hover:border-primary flex items-center justify-center transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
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
      <div className="flex-1 min-w-0 flex flex-col overflow-hidden">
        {/* Top Bar Header */}
        <header className="bg-card border-b border-border px-3 sm:px-6 py-2.5 sm:py-3 shrink-0">
          <div className="flex items-center justify-between gap-2 sm:gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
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

              <nav aria-label="Breadcrumb" className="min-w-0">
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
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
                className="hidden sm:inline-flex items-center gap-2 h-9 px-3 text-xs text-muted-foreground"
              >
                <Search className="w-3.5 h-3.5" />
                <span>Quick jump…</span>
                <kbd className="px-1.5 py-0.5 rounded bg-muted text-foreground font-mono text-xs">
                  ⌘K
                </kbd>
              </Button>

              <div className="hidden lg:inline-flex items-center gap-2 h-9 px-3 rounded-md border border-border bg-muted/40 text-xs font-medium text-foreground">
                <Building2 className="w-3.5 h-3.5 text-muted-foreground" />
                <span className="truncate max-w-[160px]">{organizationName}</span>
              </div>

              <Badge variant="outline" className="text-xs font-medium hidden xl:inline-flex">
                {formatRoleName(userRole)}
              </Badge>

              {isPlatformAdmin && (
                <Badge className="bg-accent text-accent-foreground border border-border text-xs font-semibold gap-1 hidden lg:inline-flex">
                  <ShieldAlert className="w-3.5 h-3.5" />
                  Platform Admin
                </Badge>
              )}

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
                      <AvatarFallback className="text-xs font-semibold bg-muted text-foreground">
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
                  {isPlatformAdmin && (
                    <>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem
                        onClick={() => navigate("/admin")}
                        className="cursor-pointer text-primary font-semibold"
                      >
                        <ShieldAlert className="w-4 h-4 mr-2 text-primary" />
                        Platform Admin Control
                      </DropdownMenuItem>
                    </>
                  )}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={handleLogout} className="text-destructive cursor-pointer">
                    Log out
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>
        </header>

        {/* Page Content */}
        <main
          className={`premium-dashboard premium-page flex-1 min-h-0 bg-background ${
            isChatRoute ? "overflow-hidden p-0" : "overflow-auto p-3 sm:p-6"
          }`}
        >
          <Outlet context={{ currentUser } satisfies DashboardOutletContext} />
        </main>
      </div>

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
