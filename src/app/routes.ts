import { createBrowserRouter } from "react-router";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { EmailVerificationPage } from "./pages/EmailVerificationPage";
import { DashboardLayout } from "./components/DashboardLayout";

export const router = createBrowserRouter([
  {
    path: "/",
    Component: LandingPage,
  },
  {
    path: "/login",
    Component: LoginPage,
  },
  {
    path: "/signup",
    Component: SignupPage,
  },
  {
    path: "/forgot-password",
    Component: ForgotPasswordPage,
  },
  {
    path: "/verify-email",
    Component: EmailVerificationPage,
  },
  {
    path: "/dashboard",
    Component: DashboardLayout,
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
        path: "api-keys",
        async lazy() {
          const mod = await import("./pages/dashboard/ApiKeysPage");
          return { Component: mod.ApiKeysPage };
        },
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
    ],
  },
  {
    path: "/admin",
    async lazy() {
      const mod = await import("./pages/admin/AdminPanel");
      return { Component: mod.AdminPanel };
    },
  },
]);
