import { createElement, useEffect, type ComponentType } from "react";
import { createBrowserRouter, Navigate } from "react-router";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { EmailVerificationPage } from "./pages/EmailVerificationPage";
import { DashboardLayout } from "./components/DashboardLayout";
import { PlatformLayout } from "./components/PlatformLayout";
import { NotFoundPage, RouteErrorBoundary, RouteHydrateFallback } from "./pages/NotFoundPage";
import {
  getAppRootRedirect,
  getMarketingRedirectForAppRoute,
} from "./config/domains";
import { canAccessPlatformConsole, getStoredUser } from "./utils/permissions";
import { lazyWithRetry } from "./utils/lazyWithRetry";

function lazyRoute<T extends Record<string, unknown>, K extends keyof T>(
  importer: () => Promise<T>,
  exportName: K
) {
  const load = lazyWithRetry(importer);
  return async () => {
    const mod = await load();
    return { Component: mod[exportName] as ComponentType };
  };
}

const DASHBOARD_PREFETCH_IMPORTERS: Record<string, () => Promise<unknown>> = {
  "/dashboard": () => import("./pages/dashboard/DashboardOverview"),
  "/dashboard/chat": () => import("./pages/dashboard/ChatPage"),
  "/dashboard/databases": () => import("./pages/dashboard/DatabasesPage"),
  "/dashboard/knowledge-base": () => import("./pages/dashboard/KnowledgeBasePage"),
  "/dashboard/knowledge": () => import("./pages/dashboard/KnowledgeBasePage"),
  "/dashboard/glossary": () => import("./pages/dashboard/GlossaryPage"),
  "/dashboard/evidence": () => import("./pages/dashboard/EvidenceExplorerPage"),
  "/dashboard/analyses": () => import("./pages/dashboard/SavedAnalysesPage"),
  "/dashboard/feedback": () => import("./pages/dashboard/FeedbackWorkspacePage"),
  "/dashboard/alerts": () => import("./pages/dashboard/AlertsPage"),
  "/dashboard/monitoring": () => import("./pages/dashboard/MonitoringPage"),
  "/dashboard/governance-policies": () => import("./pages/dashboard/RlsClsPoliciesPanel"),
  "/dashboard/joins": () => import("./pages/dashboard/JoinsPage"),
  "/dashboard/upload-documents": () => import("./pages/dashboard/UploadDocumentsPage"),
  "/dashboard/insights": () => import("./pages/dashboard/BusinessInsightsPage"),
  "/dashboard/csv-analytics": () => import("./pages/dashboard/CsvAnalyticsPage"),
  "/dashboard/ai-insights": () => import("./pages/dashboard/AIInsightsPage"),
  "/dashboard/ai-credentials": () => import("./pages/dashboard/AICredentialsPage"),
  "/dashboard/chatbot": () => import("./pages/dashboard/ChatbotWidgetPage"),
  "/dashboard/widget": () => import("./pages/dashboard/ChatbotWidgetPage"),
  "/dashboard/voice-support": () => import("./pages/dashboard/VoiceSupportPage"),
  "/dashboard/usage": () => import("./pages/dashboard/UsagePage"),
  "/dashboard/logs": () => import("./pages/dashboard/LogsPage"),
  "/dashboard/settings": () => import("./pages/dashboard/SettingsPage"),
  "/dashboard/enterprise-identity": () => import("./pages/dashboard/EnterpriseIdentityPage"),
  "/dashboard/billing": () => import("./pages/dashboard/BillingPage"),
};

const prefetchedRoutes = new Set<string>();

/** Warms the JS chunk for a dashboard route once on hover/focus/idle without triggering reloads. */
export function prefetchDashboardRoute(href: string): void {
  const clean = href.replace(/\/$/, "");
  if (prefetchedRoutes.has(clean)) return;
  const importer = DASHBOARD_PREFETCH_IMPORTERS[clean];
  if (!importer) return;
  prefetchedRoutes.add(clean);
  const load = lazyWithRetry(importer, {
    retries: 1,
    baseDelayMs: 250,
    reloadOnChunkError: false,
  });
  void load().catch(() => {
    prefetchedRoutes.delete(clean);
  });
}

function getBrowserLocationLike() {
  return {
    hostname: window.location.hostname,
    origin: window.location.origin,
    pathname: window.location.pathname,
    search: window.location.search,
    hash: window.location.hash,
  };
}

function RootRoute() {
  const loc = typeof window !== "undefined" ? getBrowserLocationLike() : null;
  const marketingRedirect = loc ? getMarketingRedirectForAppRoute(loc) : null;

  useEffect(() => {
    if (marketingRedirect) {
      window.location.replace(marketingRedirect);
    }
  }, [marketingRedirect]);

  if (marketingRedirect) return null;

  if (loc) {
    const appRootRedirect = getAppRootRedirect(
      loc,
      Boolean(localStorage.getItem("token")),
      canAccessPlatformConsole(getStoredUser())
    );
    if (appRootRedirect) {
      return createElement(Navigate, { to: appRootRedirect, replace: true });
    }
  }

  return createElement(LandingPage);
}

function withAppHostGuard<P extends object>(Wrapped: ComponentType<P>): ComponentType<P> {
  return function GuardedAppRoute(props: P) {
    const loc = typeof window !== "undefined" ? getBrowserLocationLike() : null;
    const redirectTarget = loc ? getMarketingRedirectForAppRoute(loc) : null;

    useEffect(() => {
      if (redirectTarget) {
        window.location.replace(redirectTarget);
      }
    }, [redirectTarget]);

    if (redirectTarget) return null;
    return createElement(Wrapped, props);
  };
}

const GuardedLoginPage = withAppHostGuard(LoginPage);
const GuardedSignupPage = withAppHostGuard(SignupPage);
const GuardedForgotPasswordPage = withAppHostGuard(ForgotPasswordPage);
const GuardedEmailVerificationPage = withAppHostGuard(EmailVerificationPage);
const GuardedDashboardLayout = withAppHostGuard(DashboardLayout);
const GuardedPlatformLayout = withAppHostGuard(PlatformLayout);

function AdminToPlatformRedirect() {
  const loc = typeof window !== "undefined" ? getBrowserLocationLike() : null;
  const redirectTarget = loc ? getMarketingRedirectForAppRoute(loc) : null;

  useEffect(() => {
    if (redirectTarget) {
      window.location.replace(redirectTarget);
    }
  }, [redirectTarget]);

  if (redirectTarget) return null;
  return createElement(Navigate, { to: "/platform", replace: true });
}

export const router = createBrowserRouter([
  {
    path: "/",
    Component: RootRoute,
    ErrorBoundary: RouteErrorBoundary,
  },
  {
    path: "/pricing",
    lazy: lazyRoute(() => import("./pages/marketing/PricingMarketingPage"), "PricingMarketingPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/security",
    lazy: lazyRoute(() => import("./pages/marketing/SecurityMarketingPage"), "SecurityMarketingPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/alternatives",
    lazy: lazyRoute(() => import("./pages/marketing/AlternativesHubPage"), "AlternativesHubPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/alternatives/julius-ai",
    lazy: lazyRoute(() => import("./pages/marketing/ComparisonPage"), "JuliusAiComparisonPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/alternatives/chatbase",
    lazy: lazyRoute(() => import("./pages/marketing/ComparisonPage"), "ChatbaseComparisonPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/alternatives/draxlr-blazesql",
    lazy: lazyRoute(() => import("./pages/marketing/ComparisonPage"), "DraxlrBlazeSqlComparisonPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/chat-with-postgresql",
    lazy: lazyRoute(() => import("./pages/marketing/UseCasePage"), "ChatWithPostgresqlPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/sql-and-pdf-chatbot",
    lazy: lazyRoute(() => import("./pages/marketing/UseCasePage"), "SqlAndPdfChatbotPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/tools",
    lazy: lazyRoute(() => import("./pages/marketing/ToolsHubPage"), "ToolsHubPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/tools/sql-safety-checker",
    lazy: lazyRoute(() => import("./pages/marketing/SqlSafetyCheckerPage"), "SqlSafetyCheckerPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/tools/sql-to-erd",
    lazy: lazyRoute(() => import("./pages/marketing/SqlToErdToolPage"), "SqlToErdToolPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/blog",
    lazy: lazyRoute(() => import("./pages/marketing/BlogIndexPage"), "BlogIndexPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/blog/sqlglot-ast-sql-injection-prevention",
    lazy: lazyRoute(() => import("./pages/marketing/BlogArticlePage"), "SqlglotAstBlogPostPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/blog/hybrid-faiss-bm25-rrf-cross-encoder-rag",
    lazy: lazyRoute(() => import("./pages/marketing/BlogArticlePage"), "HybridRagBlogPostPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/blog/lightweight-embeddable-ai-chatbot-widget-origin-hmac",
    lazy: lazyRoute(() => import("./pages/marketing/BlogArticlePage"), "LightweightWidgetBlogPostPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/blog/fail-closed-citation-grounding-sql-rag",
    lazy: lazyRoute(() => import("./pages/marketing/BlogArticlePage"), "CitationGroundingBlogPostPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/login",
    Component: GuardedLoginPage,
  },
  {
    path: "/signup",
    Component: GuardedSignupPage,
  },
  {
    path: "/forgot-password",
    Component: GuardedForgotPasswordPage,
  },
  {
    path: "/verify-email",
    Component: GuardedEmailVerificationPage,
  },
  {
    path: "/checkout/sandbox/:sessionId",
    lazy: lazyRoute(() => import("./pages/checkout/SandboxCheckoutPage"), "SandboxCheckoutPage"),
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
  },
  {
    path: "/dashboard",
    Component: GuardedDashboardLayout,
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
    children: [
      {
        index: true,
        lazy: lazyRoute(() => import("./pages/dashboard/DashboardOverview"), "DashboardOverview"),
      },
      {
        path: "chat",
        lazy: lazyRoute(() => import("./pages/dashboard/ChatPage"), "ChatPage"),
      },
      {
        path: "databases",
        lazy: lazyRoute(() => import("./pages/dashboard/DatabasesPage"), "DatabasesPage"),
      },
      {
        path: "databases/:id/erd",
        lazy: lazyRoute(() => import("./pages/dashboard/DatabaseErdPage"), "DatabaseErdPage"),
      },
      {
        path: "knowledge-base",
        lazy: lazyRoute(() => import("./pages/dashboard/KnowledgeBasePage"), "KnowledgeBasePage"),
      },
      {
        path: "knowledge",
        lazy: lazyRoute(() => import("./pages/dashboard/KnowledgeBasePage"), "KnowledgeBasePage"),
      },
      {
        path: "glossary",
        lazy: lazyRoute(() => import("./pages/dashboard/GlossaryPage"), "GlossaryPage"),
      },
      {
        path: "evidence",
        lazy: lazyRoute(() => import("./pages/dashboard/EvidenceExplorerPage"), "EvidenceExplorerPage"),
      },
      {
        path: "analyses",
        lazy: lazyRoute(() => import("./pages/dashboard/SavedAnalysesPage"), "SavedAnalysesPage"),
      },
      {
        path: "feedback",
        lazy: lazyRoute(() => import("./pages/dashboard/FeedbackWorkspacePage"), "FeedbackWorkspacePage"),
      },
      {
        path: "alerts",
        lazy: lazyRoute(() => import("./pages/dashboard/AlertsPage"), "AlertsPage"),
      },
      {
        path: "monitoring",
        lazy: lazyRoute(() => import("./pages/dashboard/MonitoringPage"), "MonitoringPage"),
      },
      {
        path: "governance-policies",
        lazy: lazyRoute(() => import("./pages/dashboard/RlsClsPoliciesPanel"), "RlsClsPoliciesPanel"),
      },
      {
        path: "joins",
        lazy: lazyRoute(() => import("./pages/dashboard/JoinsPage"), "JoinsPage"),
      },
      {
        path: "upload-documents",
        lazy: lazyRoute(() => import("./pages/dashboard/UploadDocumentsPage"), "UploadDocumentsPage"),
      },
      {
        path: "insights",
        lazy: lazyRoute(() => import("./pages/dashboard/BusinessInsightsPage"), "BusinessInsightsPage"),
      },
      {
        path: "csv-analytics",
        lazy: lazyRoute(() => import("./pages/dashboard/CsvAnalyticsPage"), "CsvAnalyticsPage"),
      },
      {
        path: "ai-insights",
        lazy: lazyRoute(() => import("./pages/dashboard/AIInsightsPage"), "AIInsightsPage"),
      },
      {
        // The API Keys feature was removed; old links land on the Chatbot Widget page.
        path: "api-keys",
        element: createElement(Navigate, { to: "/dashboard/chatbot", replace: true }),
      },
      {
        path: "ai-credentials",
        lazy: lazyRoute(() => import("./pages/dashboard/AICredentialsPage"), "AICredentialsPage"),
      },
      {
        path: "chatbot",
        lazy: lazyRoute(() => import("./pages/dashboard/ChatbotWidgetPage"), "ChatbotWidgetPage"),
      },
      {
        path: "widget",
        lazy: lazyRoute(() => import("./pages/dashboard/ChatbotWidgetPage"), "ChatbotWidgetPage"),
      },
      {
        path: "voice-support",
        lazy: lazyRoute(() => import("./pages/dashboard/VoiceSupportPage"), "VoiceSupportPage"),
      },
      {
        path: "usage",
        lazy: lazyRoute(() => import("./pages/dashboard/UsagePage"), "UsagePage"),
      },
      {
        path: "logs",
        lazy: lazyRoute(() => import("./pages/dashboard/LogsPage"), "LogsPage"),
      },
      {
        path: "settings",
        lazy: lazyRoute(() => import("./pages/dashboard/SettingsPage"), "SettingsPage"),
      },
      {
        path: "enterprise-identity",
        lazy: lazyRoute(() => import("./pages/dashboard/EnterpriseIdentityPage"), "EnterpriseIdentityPage"),
      },
      {
        path: "billing",
        lazy: lazyRoute(() => import("./pages/dashboard/BillingPage"), "BillingPage"),
      },
      {
        path: "*",
        Component: NotFoundPage,
      },
    ],
  },
  {
    path: "/platform",
    Component: GuardedPlatformLayout,
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
    children: [
      {
        index: true,
        lazy: lazyRoute(() => import("./pages/platform/PlatformOverviewPage"), "PlatformOverviewPage"),
      },
      {
        path: "tenants",
        lazy: lazyRoute(() => import("./pages/platform/PlatformTenantsPage"), "PlatformTenantsPage"),
      },
      {
        path: "telemetry",
        lazy: lazyRoute(() => import("./pages/platform/PlatformTelemetryPage"), "PlatformTelemetryPage"),
      },
      {
        path: "team",
        lazy: lazyRoute(() => import("./pages/platform/PlatformTeamPage"), "PlatformTeamPage"),
      },
      {
        path: "audit",
        lazy: lazyRoute(() => import("./pages/platform/PlatformAuditPage"), "PlatformAuditPage"),
      },
      {
        path: "account",
        lazy: lazyRoute(() => import("./pages/platform/PlatformAccountPage"), "PlatformAccountPage"),
      },
      {
        path: "*",
        Component: NotFoundPage,
      },
    ],
  },
  {
    path: "/admin",
    Component: AdminToPlatformRedirect,
  },
  {
    path: "*",
    Component: NotFoundPage,
    ErrorBoundary: RouteErrorBoundary,
  },
]);
