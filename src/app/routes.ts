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
    path: "/dashboard",
    Component: GuardedDashboardLayout,
    ErrorBoundary: RouteErrorBoundary,
    HydrateFallback: RouteHydrateFallback,
    children: [
      {
        index: true,
        async lazy() {
          const mod = await import("./pages/dashboard/DashboardOverview");
          return { Component: mod.DashboardOverview };
        },
      },
      {
        path: "chat",
        async lazy() {
          const mod = await import("./pages/dashboard/ChatPage");
          return { Component: mod.ChatPage };
        },
      },
      {
        path: "databases",
        async lazy() {
          const mod = await import("./pages/dashboard/DatabasesPage");
          return { Component: mod.DatabasesPage };
        },
      },
      {
        path: "databases/:id/erd",
        async lazy() {
          const mod = await import("./pages/dashboard/DatabaseErdPage");
          return { Component: mod.DatabaseErdPage };
        },
      },
      {
        path: "knowledge-base",
        async lazy() {
          const mod = await import("./pages/dashboard/KnowledgeBasePage");
          return { Component: mod.KnowledgeBasePage };
        },
      },
      {
        path: "knowledge",
        async lazy() {
          const mod = await import("./pages/dashboard/KnowledgeBasePage");
          return { Component: mod.KnowledgeBasePage };
        },
      },
      {
        path: "glossary",
        async lazy() {
          const mod = await import("./pages/dashboard/GlossaryPage");
          return { Component: mod.GlossaryPage };
        },
      },
      {
        path: "evidence",
        async lazy() {
          const mod = await import("./pages/dashboard/EvidenceExplorerPage");
          return { Component: mod.EvidenceExplorerPage };
        },
      },
      {
        path: "analyses",
        async lazy() {
          const mod = await import("./pages/dashboard/SavedAnalysesPage");
          return { Component: mod.SavedAnalysesPage };
        },
      },
      {
        path: "feedback",
        async lazy() {
          const mod = await import("./pages/dashboard/FeedbackWorkspacePage");
          return { Component: mod.FeedbackWorkspacePage };
        },
      },
      {
        path: "alerts",
        async lazy() {
          const mod = await import("./pages/dashboard/AlertsPage");
          return { Component: mod.AlertsPage };
        },
      },
      {
        path: "monitoring",
        async lazy() {
          const mod = await import("./pages/dashboard/MonitoringPage");
          return { Component: mod.MonitoringPage };
        },
      },
      {
        path: "joins",
        async lazy() {
          const mod = await import("./pages/dashboard/JoinsPage");
          return { Component: mod.JoinsPage };
        },
      },
      {
        path: "upload-documents",
        async lazy() {
          const mod = await import("./pages/dashboard/UploadDocumentsPage");
          return { Component: mod.UploadDocumentsPage };
        },
      },
      {
        path: "insights",
        async lazy() {
          const mod = await import("./pages/dashboard/BusinessInsightsPage");
          return { Component: mod.BusinessInsightsPage };
        },
      },
      {
        path: "csv-analytics",
        async lazy() {
          const mod = await import("./pages/dashboard/CsvAnalyticsPage");
          return { Component: mod.CsvAnalyticsPage };
        },
      },
      {
        path: "ai-insights",
        async lazy() {
          const mod = await import("./pages/dashboard/AIInsightsPage");
          return { Component: mod.AIInsightsPage };
        },
      },
      {
        // The API Keys feature was removed; old links land on the Chatbot Widget page.
        path: "api-keys",
        element: createElement(Navigate, { to: "/dashboard/chatbot", replace: true }),
      },
      {
        path: "ai-credentials",
        async lazy() {
          const mod = await import("./pages/dashboard/AICredentialsPage");
          return { Component: mod.AICredentialsPage };
        },
      },
      {
        path: "chatbot",
        async lazy() {
          const mod = await import("./pages/dashboard/ChatbotWidgetPage");
          return { Component: mod.ChatbotWidgetPage };
        },
      },
      {
        path: "widget",
        async lazy() {
          const mod = await import("./pages/dashboard/ChatbotWidgetPage");
          return { Component: mod.ChatbotWidgetPage };
        },
      },
      {
        path: "voice-support",
        async lazy() {
          const mod = await import("./pages/dashboard/VoiceSupportPage");
          return { Component: mod.VoiceSupportPage };
        },
      },
      {
        path: "usage",
        async lazy() {
          const mod = await import("./pages/dashboard/UsagePage");
          return { Component: mod.UsagePage };
        },
      },
      {
        path: "logs",
        async lazy() {
          const mod = await import("./pages/dashboard/LogsPage");
          return { Component: mod.LogsPage };
        },
      },
      {
        path: "settings",
        async lazy() {
          const mod = await import("./pages/dashboard/SettingsPage");
          return { Component: mod.SettingsPage };
        },
      },
      {
        path: "enterprise-identity",
        async lazy() {
          const mod = await import("./pages/dashboard/EnterpriseIdentityPage");
          return { Component: mod.EnterpriseIdentityPage };
        },
      },
      {
        path: "billing",
        async lazy() {
          const mod = await import("./pages/dashboard/BillingPage");
          return { Component: mod.BillingPage };
        },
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
        async lazy() {
          const mod = await import("./pages/platform/PlatformOverviewPage");
          return { Component: mod.PlatformOverviewPage };
        },
      },
      {
        path: "tenants",
        async lazy() {
          const mod = await import("./pages/platform/PlatformTenantsPage");
          return { Component: mod.PlatformTenantsPage };
        },
      },
      {
        path: "telemetry",
        async lazy() {
          const mod = await import("./pages/platform/PlatformTelemetryPage");
          return { Component: mod.PlatformTelemetryPage };
        },
      },
      {
        path: "team",
        async lazy() {
          const mod = await import("./pages/platform/PlatformTeamPage");
          return { Component: mod.PlatformTeamPage };
        },
      },
      {
        path: "audit",
        async lazy() {
          const mod = await import("./pages/platform/PlatformAuditPage");
          return { Component: mod.PlatformAuditPage };
        },
      },
      {
        path: "account",
        async lazy() {
          const mod = await import("./pages/platform/PlatformAccountPage");
          return { Component: mod.PlatformAccountPage };
        },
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
