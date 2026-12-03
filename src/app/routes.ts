import { createBrowserRouter } from "react-router";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { EmailVerificationPage } from "./pages/EmailVerificationPage";
import { DashboardLayout } from "./components/DashboardLayout";
import { DashboardOverview } from "./pages/dashboard/DashboardOverview";
import { DatabasesPage } from "./pages/dashboard/DatabasesPage";
import { KnowledgeBasePage } from "./pages/dashboard/KnowledgeBasePage";
import { UploadDocumentsPage } from "./pages/dashboard/UploadDocumentsPage";
import { AIInsightsPage } from "./pages/dashboard/AIInsightsPage";
import { ApiKeysPage } from "./pages/dashboard/ApiKeysPage";
import { ChatbotWidgetPage } from "./pages/dashboard/ChatbotWidgetPage";
import { ChatPage } from "./pages/dashboard/ChatPage";
import { UsagePage } from "./pages/dashboard/UsagePage";
import { LogsPage } from "./pages/dashboard/LogsPage";
import { SettingsPage } from "./pages/dashboard/SettingsPage";
import { BusinessInsightsPage } from "./pages/dashboard/BusinessInsightsPage";
import { CsvAnalyticsPage } from "./pages/dashboard/CsvAnalyticsPage";
import { AdminPanel } from "./pages/admin/AdminPanel";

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
        Component: DashboardOverview,
      },
      {
        path: "chat",
        Component: ChatPage,
      },
      {
        path: "databases",
        Component: DatabasesPage,
      },
      {
        path: "databases/:id/erd",
        lazy: async () => {
          const mod = await import("./pages/dashboard/DatabaseErdPage");
          return { Component: mod.DatabaseErdPage };
        },
      },
      {
        path: "knowledge-base",
        Component: KnowledgeBasePage,
      },
      {
        path: "knowledge",
        Component: KnowledgeBasePage,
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
        Component: UploadDocumentsPage,
      },
      {
        path: "insights",
        Component: BusinessInsightsPage,
      },
      {
        path: "csv-analytics",
        Component: CsvAnalyticsPage,
      },
      {
        path: "ai-insights",
        Component: AIInsightsPage,
      },
      {
        path: "api-keys",
        Component: ApiKeysPage,
      },
      {
        path: "chatbot",
        Component: ChatbotWidgetPage,
      },
      {
        path: "widget",
        Component: ChatbotWidgetPage,
      },
      {
        path: "usage",
        Component: UsagePage,
      },
      {
        path: "logs",
        Component: LogsPage,
      },
      {
        path: "settings",
        Component: SettingsPage,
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
    Component: AdminPanel,
  },
]);

