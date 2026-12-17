# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Business analysts, managers, operational teams, and software engineers who need instant insights from relational databases and unstructured business documents without writing manual SQL or sifting through PDFs.

## Product Purpose

DataSpeakAI is a conversational AI and Business Intelligence SaaS platform that bridges complex relational databases (PostgreSQL, MySQL, SQLite, MongoDB) and unstructured business documents (PDFs, text, CSV/Excel) so users can explore schemas, run safe data previews, and query knowledge bases using natural language.

## Positioning

Combines deterministic, tenant-isolated Natural Language to SQL/Mongo (with schema introspection, ERD visualization, and dual-layer query timeouts) with multi-modal RAG (FAISS + BM25 hybrid search + Gemini Vision OCR/chart comprehension), dual-channel AI voice support, and an embeddable, origin-checked chatbot widget.

## Operating Context

- **Core Surfaces:** Public 3D architectural landing & forced-dark auth flows (`src/app/pages/LandingPage.tsx`, `src/app/components/AuthShell.tsx`), protected multi-tenant dashboard (`DashboardOverview`, `ChatPage`, `DatabasesPage`, `DatabaseErdPage`, `KnowledgeBasePage`, `UploadDocumentsPage`, `BusinessInsightsPage`, `CsvAnalyticsPage`, `AIInsightsPage`, `GlossaryPage`, `EvidenceExplorerPage`, `SavedAnalysesPage`, `FeedbackWorkspacePage`, `AlertsPage`, `MonitoringPage`, `JoinsPage`, `AICredentialsPage`, `ChatbotWidgetPage`, `VoiceSupportPage`, `UsagePage`, `LogsPage`, `EnterpriseIdentityPage`, `BillingPage`, `SettingsPage` — all `[LIVE API]`), 6-page Platform Operator Console (`/platform/*`), and an embeddable standalone chatbot widget (`public/widget.js`).
- **Tech Stack:** React 18 + Vite 6 + React Router v7 + Tailwind CSS v4 + MUI v7 + Radix UI + Recharts + Motion frontend; FastAPI + SQLAlchemy 2.0 + Alembic + FAISS + HuggingFace embeddings + Gemini/Groq/Azure LLMGateway backend.

## Capabilities and Constraints

- **Multi-Tenant Isolation:** All database access, document indices, API keys, voice sessions, and widget sessions are strictly tenant-scoped.
- **SQL & Widget Security Guardrails:** Parameterized SQL only, host validation/SSRF prevention, read-only/SELECT-only widget SQL when enabled, 100-row preview caps, dual-layer query timeouts, and origin-checked HMAC session tokens for `pk_live_...` widget keys.
- **Live API Surfaces:** All 23 dashboard routes and 6 `/platform/*` operator routes are backed by live FastAPI endpoints (`SettingsPage` stores local browser notification preferences).

## Evidence on Hand

- Project architecture, database schemas (`docs/database/Full_Project_Schemas.sql`, Alembic `001`–`032`), and engineering standards are documented in `AGENTS.md`.
- No fabricated testimonials, customer logos, or pricing/SLA claims should be invented in UI copy.

## Product Principles

1. **Precision and Restraint in Operate Surfaces:** Prioritize scanability, clear hierarchy, and trustworthy data presentation over decorative flair.
2. **Security-First Transparency:** Surface tenant boundaries, read-only/preview limits, and citation/SQL grounding honestly.
3. **Zero-Friction Insight:** Make schema exploration, document indexing, and natural-language querying accessible to non-technical users without hiding technical controls from engineers.
