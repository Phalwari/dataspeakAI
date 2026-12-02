# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Business analysts, managers, operational teams, and software engineers who need instant insights from relational databases and unstructured business documents without writing manual SQL or sifting through PDFs.

## Product Purpose

DataSpeakAI is a conversational AI and Business Intelligence SaaS platform that bridges complex relational databases (PostgreSQL, MySQL, SQLite) and unstructured business documents (PDFs, text) so users can explore schemas, run safe data previews, and query knowledge bases using natural language.

## Positioning

Combines deterministic, tenant-isolated Natural Language to SQL (with schema introspection, ERD visualization, and dual-layer query timeouts) with multi-modal RAG (FAISS vector search + Gemini Vision OCR/chart comprehension) and an embeddable, origin-checked chatbot widget.

## Operating Context

- **Core Surfaces:** Public landing & auth flows, protected multi-tenant dashboard (`DatabasesPage`, `KnowledgeBasePage`, `UploadDocumentsPage`, `ApiKeysPage`, `ChatbotWidgetPage`, `SettingsPage`, plus currently mocked `DashboardOverview`, `AnalyticsPage`, `AIInsightsPage`, `UsagePage`, `LogsPage`, `AdminPanel`), and an embeddable standalone chatbot widget (`public/widget.js`).
- **Tech Stack:** React 18 + Vite 6 + React Router v7 + Tailwind CSS v4 + MUI v7 + Radix UI + Recharts frontend; FastAPI + SQLAlchemy 2.0 + FAISS + HuggingFace embeddings + Gemini/Groq LLMGateway backend.

## Capabilities and Constraints

- **Multi-Tenant Isolation:** All database access, document indices, API keys, and widget sessions are strictly tenant-scoped.
- **SQL & Widget Security Guardrails:** Parameterized SQL only, host validation/SSRF prevention, read-only/SELECT-only widget SQL when enabled, 100-row preview caps, dual-layer query timeouts, and origin-checked HMAC session tokens for `pk_live_...` widget keys.
- **Live vs. Mocked Surfaces:** Database connections, RAG knowledge base, document upload, API keys, and chatbot widget configuration are backed by live APIs; several analytics/admin/usage/logs views remain mocked and must not be represented as live data.

## Evidence on Hand

- Project architecture, database schemas (`docs/database/Full_Project_Schemas.sql`), and engineering standards are documented in `AGENTS.md`.
- No fabricated testimonials, customer logos, or pricing/SLA claims should be invented in UI copy.

## Product Principles

1. **Precision and Restraint in Operate Surfaces:** Prioritize scanability, clear hierarchy, and trustworthy data presentation over decorative flair.
2. **Security-First Transparency:** Surface tenant boundaries, read-only/preview limits, and live-vs-mocked states honestly.
3. **Zero-Friction Insight:** Make schema exploration, document indexing, and natural-language querying accessible to non-technical users without hiding technical controls from engineers.
