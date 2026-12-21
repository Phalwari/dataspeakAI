# DataSpeakAI

[![Live Site](https://img.shields.io/badge/Live-www.dataspeak.live-0B7285?logo=cloudflarepages&logoColor=white)](https://www.dataspeak.live/)
[![CI/CD Pipeline](https://github.com/Phalwari/dataspeakAI/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/Phalwari/dataspeakAI/actions/workflows/ci-cd.yml)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19.3-61DAFB?logo=react&logoColor=111827)
![TypeScript](https://img.shields.io/badge/TypeScript-Frontend-3178C6?logo=typescript&logoColor=white)
![Tailwind CSS v4](https://img.shields.io/badge/Tailwind_CSS-v4-06B6D4?logo=tailwindcss&logoColor=white)
![sqlglot Read-Only](https://img.shields.io/badge/SQL_Safety-sqlglot_AST-38BDF8)

**DataSpeakAI** ([www.dataspeak.live](https://www.dataspeak.live/) · [Start Free](https://app.dataspeak.live/signup)) is a multi-tenant **Conversational AI & Business Intelligence** SaaS platform that lets teams query **PostgreSQL**, MySQL, SQLite, MongoDB, and unstructured business documents (PDF, DOCX, XLSX, CSV) in plain English. It combines read-only **NL-to-SQL** validated via **`sqlglot`** AST checks, deterministic **Insights V2**, **Hybrid RAG** (FAISS + BM25 + Cross-Encoder re-ranking) with fail-closed citation grounding, interactive **ERD** visualization, a `< 30 KB` gzipped **Embeddable Chatbot Widget**, and a dual-channel AI voice agent inside a single modular platform.

---

## Table of Contents

- [Core Capabilities](#core-capabilities)
- [How It Works](#how-it-works)
- [Tech Stack](#tech-stack)
- [Quickstart](#quickstart)
- [Configuration](#configuration)
- [Repository Structure](#repository-structure)
- [Testing, CI/CD & Deployment](#testing-cicd--deployment)
- [Security & Multi-Tenancy Highlights](#security--multi-tenancy-highlights)
- [Documentation & Architecture Decisions](#documentation--architecture-decisions)

---

## Core Capabilities

| Pillar | What It Does |
| :--- | :--- |
| **NL-to-SQL & Insights V2** | Schema introspection, parameterized read-only SQL execution, governed cross-table joins, interactive ERD (`@xyflow/react` + Dagre), deterministic schema-derived **Insights V2** planner, and CSV/Excel AutoML analytics. |
| **Hybrid RAG & Grounding** | Multi-modal ingestion (PDF, DOCX, XLSX, PPTX, HTML, images via Vision OCR), **FAISS** dense + **BM25** sparse search fused with RRF and **Cross-Encoder** re-ranking, `CitationService` grounding checks with hard abstention, and PII-scrubbed **Knowledge Gap** auto-capture. |
| **Embeddable Widget & Voice Agent** | Standalone `public/widget.js` bundle with customizable appearance and origin-checked HMAC sessions, paired with a dual-channel **AI Voice Agent** (`Azure Realtime` → `Gemini Live` → cascaded fallback), **Twilio** PSTN webhooks, and a live escalation inbox. |
| **Pluggable Connectors & Demo Sites** | Connect **PostgreSQL**, **MySQL/MariaDB**, **SQLite**, **MongoDB**, and **Shopify** (OAuth, webhooks, and fixture mode). Includes three standalone tenant demo sites under [`demo-sites/`](demo-sites/) (`cloudpulse`, `medvista`, `northstar`). |
| **Multi-Tenancy & Governance** | Tenant isolation, RBAC, **OIDC SSO** + **SCIM 2.0**, organization/personal **BYOK** (`TenantLLMProvider`), **Stripe** billing & budgets, atomic usage ledger/quotas, KPI alerts, schema drift/quality monitoring, and a dedicated **Platform Operator Console** (`/platform/*`). |

---

## Feature Comparison

| Capability | DataSpeakAI | General AI Chat | SQL-Only BI Tools | Doc-Only Chatbots |
| :--- | :---: | :---: | :---: | :---: |
| **NL-to-SQL (`sqlglot` read-only AST validation)** | ✅ Built-in | ❌ No DB guardrails | ✅ Varies | ❌ No |
| **Hybrid RAG (FAISS + BM25 + Cross-Encoder + citations)** | ✅ Built-in | ⚠️ Uncited / generic | ❌ No | ⚠️ Dense-only |
| **Interactive ERD (`@xyflow/react` + Dagre)** | ✅ Built-in | ❌ No | ⚠️ Rare | ❌ No |
| **CSV & Excel AutoML Analytics** | ✅ Built-in | ⚠️ Code sandbox | ❌ No | ❌ No |
| **Embeddable Chatbot Widget (`< 30 KB` gzipped, HMAC)** | ✅ Built-in | ❌ No | ❌ No | ✅ Often larger |
| **Multi-Tenant RBAC, OIDC SSO & SCIM 2.0** | ✅ Built-in | ⚠️ Enterprise only | ⚠️ Enterprise only | ⚠️ Limited |

---

## How It Works

```mermaid
flowchart LR
    subgraph Clients["Clients & Channels"]
        SPA["React 19 SPA (Vite 8 + TypeScript)"]
        Widget["Embeddable Widget (public/widget.js)"]
        Voice["Twilio Voice & Demo Sites"]
    end

    API["FastAPI Backend (31 Routers)"]

    subgraph Engines["Core Intelligence Engines"]
        LLM["LLMGateway (Failover + BYOK + Cache)"]
        SQL["NL-to-SQL & Insights V2"]
        RAG["Hybrid RAG (FAISS + BM25 + Re-rank)"]
        VC["Voice Agent & Pluggable Connectors"]
    end

    subgraph Data["Async & Data Layer"]
        Async["Celery + Redis + Beat"]
        DB["App DB (SQLite / PostgreSQL)"]
        Store["Vector Indexes & Object Storage (Local / S3)"]
        Ext["External DBs & Shopify API"]
    end

    SPA --> API
    Widget --> API
    Voice --> API

    API --> LLM
    API --> SQL
    API --> RAG
    API --> VC

    SQL --> Ext
    VC --> Ext
    RAG --> Store
    API --> Async
    API --> DB
    Async --> Store
    Async --> DB
```

**Primary runtime flows:**

- **NL-to-SQL & Insights V2:** User questions pass through schema context lookup and governed join policies; SQL is generated via `LLMGateway`, validated, and executed with parameterized bindings and watchdog timeouts. Insights V2 profiles connected schemas deterministically to compile KPIs and charts without silent fallbacks.
- **Hybrid RAG & Grounding:** Uploaded files are extracted (including tables and OCR/vision), chunked, and indexed into per-tenant FAISS + BM25 stores (async via Celery when enabled, or in-process `BackgroundTasks`). Queries run RRF fusion + Cross-Encoder re-ranking, then `CitationService` verifies grounded answers or abstains and logs a PII-scrubbed knowledge gap.
- **Widget & Voice:** Host websites load `public/widget.js` with a publishable key (`pk_live_...`), exchange an origin-checked request for a short-lived HMAC session token, and stream chat responses. Voice calls verify `X-Twilio-Signature` and route through `VOICE_PRIMARY_ENGINE=auto` (Azure Realtime → Gemini Live → cascaded fallback) with live escalation support.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19.3, Vite 8.4, TypeScript, React Router v8, Tailwind CSS v4, MUI v7, Radix UI, Framer Motion, Recharts, `@xyflow/react` + Dagre, Three.js (lazy landing-only), Sonner, standalone `widget.js` (`~25.7 KB` gzipped) |
| **Backend** | Python 3.10+, FastAPI, Uvicorn, SQLAlchemy 2.0 (**87 ORM models**), Alembic (**32 migrations**, head `032_billing_sandbox_and_walkthrough`), **31 API routers**, `sqlglot`, Pydantic v2, PyJWT, Passlib (bcrypt), Cryptography (Fernet) |
| **AI, RAG & Voice** | Multi-provider `LLMGateway` (Azure AI Foundry, Gemini, Groq, Cloudflare AI, OpenRouter, SambaNova, Mistral), BYOK, FAISS (`all-MiniLM-L6-v2`), `rank-bm25`, Cross-Encoder (`ms-marco-MiniLM-L-6-v2`), LangChain splitters, `PyMuPDF`, `pdfplumber`, `python-docx`, `openpyxl`, `python-pptx`, Vision APIs, Twilio Voice |
| **Data, Async & Infra** | PostgreSQL, MySQL/MariaDB, SQLite, MongoDB, Redis, Celery + Celery Beat, S3-compatible object storage, Docker Compose, GitHub Actions, AWS Lightsail, **Cloudflare Pages** |

---

## Quickstart

### Prerequisites

- **Node.js** 18+ and **npm**
- **Python** 3.10+
- **Docker & Docker Compose** (recommended for Option 1)

### Option 1: Docker Compose (Recommended)

Starts `postgres`, `redis`, `minio`, `minio-init`, `api`, and `worker` (plus optional `mongo` and `mariadb` services defined in [`docker-compose.yml`](docker-compose.yml)).

```bash
git clone https://github.com/Phalwari/dataspeakAI.git
cd dataspeakAI
cp .env.example .env
# Edit .env with your SECRET_KEY, WIDGET_HMAC_SECRET, and at least one LLM API key
docker compose up --build
```

- **FastAPI Backend & OpenAPI Docs:** `http://localhost:8000/docs`
- **Frontend:** Run `npm install && npm run dev` at the repo root (`http://localhost:5173`).

### Option 2: Local Development

**1. Backend**

```bash
cd backend
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
# macOS / Linux:      source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m uvicorn main:app --reload --port 8000
```

**2. Frontend**

```bash
# From repository root (new terminal)
cp .env.example .env
npm install
npm run dev
```

**3. Optional — Async Worker & Widget Bundle**

```bash
# Celery worker (from backend/, with Redis running; falls back to in-process tasks if omitted)
celery -A celery_app.celery_app worker --loglevel=info

# Build standalone embeddable widget -> public/widget.js (from repo root)
npm run build:widget
```

---

## Configuration

Configure the frontend in root `.env` and the backend in `backend/.env`.

### Essential Variables

| Variable | Scope | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | Frontend | `http://localhost:8000` | Base URL for FastAPI backend requests |
| `ENVIRONMENT` | Backend | `development` | Runtime mode (`production` fails closed if core secrets are unset) |
| `DATABASE_URL` | Backend | `sqlite:///./app.db` | App database connection string (SQLite, PostgreSQL, or MySQL) |
| `SECRET_KEY` | Backend | — | JWT signing secret (required in production) |
| `WIDGET_HMAC_SECRET` | Backend | — | HMAC signing secret for widget visitor sessions (required in production) |
| `REDIS_URL` | Backend | `redis://localhost:6379/0` | Caching, rate limiting, and stream lease accounting |
| `GEMINI_API_KEY` / `AZURE_OPENAI_API_KEY` | Backend | — | Primary LLM provider credentials (see failover chain below) |
| `FRONTEND_URL` | Backend | `http://localhost:5173` | Allowed frontend origin for CORS and invite links |

<details>
<summary><strong>Optional & Integration Environment Variables</strong></summary>

See [`.env.example`](.env.example) and [`backend/.env.example`](backend/.env.example) for the complete annotated list. Key groups include:

- **Multi-Provider LLM Failover & Caching:** `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `GEMINI_API_KEYS`, `GROQ_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_AI_API_TOKEN`, `OPENROUTER_API_KEY`, `SAMBANOVA_API_KEY`, `MISTRAL_API_KEY`, `LLM_PROVIDER_ORDER`, `LLM_FAST_PROVIDER_ORDER`, `VISION_PROVIDER_ORDER`, `LLM_CACHE_ENABLED`, `LLM_STRICT_PRIVACY_MODE`
- **Encryption & Storage:** `DATA_ENCRYPTION_KEY`, `ENCRYPTION_KEY`, `STORAGE_BACKEND` (`local` \| `s3`), `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
- **Celery & Beat:** `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `BEAT_ANALYSIS_POLL_SECONDS`, `BEAT_ALERT_POLL_SECONDS`
- **Auth & Email:** `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `RESEND_API_KEY`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USER`, `EMAIL_PASS`
- **Shopify Connector:** `CONNECTORS_SHOPIFY_ENABLED`, `BACKEND_PUBLIC_URL`, `SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, `SHOPIFY_API_VERSION`, `SHOPIFY_FIXTURE_MODE`
- **Voice & Twilio:** `VOICE_AGENT_ENABLED`, `VOICE_PRIMARY_ENGINE` (`auto`), `TWILIO_VOICE_ENABLED`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `PUBLIC_API_BASE_URL`
- **Feature & Rollback Flags:** `INSIGHTS_PLANNER` (`v2` \| `legacy`), `HYBRID_ENGINE_MODE`, `GUARDRAIL_OUTPUT_MODE`, `SUPERADMIN_WRITE_ACTIONS_ENABLED`, `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED`
- **Proxy & Widget Security:** `TRUSTED_PROXIES`, `WIDGET_RATE_LIMIT_KEY_PER_MIN`, `WIDGET_RATE_LIMIT_IP_PER_MIN`, `WIDGET_RATE_LIMIT_SESSION_PER_MIN`, `ALLOW_PRIVATE_DB_HOSTS`

</details>

---

## Repository Structure

```text
dataspeakAI/
├── backend/                   # FastAPI API (31 routers), 87 ORM models, services, search, ingestion, migrations (001–032)
├── src/                       # React 19 + TypeScript SPA (dashboard, platform console, auth, SEO) & standalone widget source
├── demo-sites/                # 3 standalone tenant demo websites (cloudpulse, medvista, northstar)
├── docs/                      # Architecture, ADRs, database schemas, setup, runbooks, and feature docs
├── tests/                     # Backend pytest suite (security, RAG, SQL, Insights V2, voice, connectors, QA)
├── scripts/                   # Repository utility and diff scripts
├── public/                    # Static assets and compiled standalone widget bundle (widget.js)
├── docker-compose.yml         # Local full-stack development environment
├── docker-compose.prod.yml    # Production Docker Compose topology
├── .github/workflows/         # GitHub Actions CI/CD Pipeline
├── AGENTS.md                  # Engineering standards & AI agent context guide
└── CHANGELOG.md               # Release history and change log
```

---

## Testing, CI/CD & Deployment

### Local Verification

```bash
# Backend test suite (from repo root)
pytest

# Frontend unit tests, typecheck, widget bundle & production build (from repo root)
npm run test
npm run typecheck
npm run build:widget
npm run build
```

### CI/CD Pipeline

[`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) runs on pushes and pull requests across five jobs:

- **`backend-ci`** — Python linting (`ruff`) and `pytest`
- **`frontend-ci`** — TypeScript typecheck, `vitest`, and Vite build
- **`integration-ci`** — Integration verification across services
- **`deploy-backend`** — Tag-gated (`v*`) production deployment to **AWS Lightsail** via SSH using [`docker-compose.prod.yml`](docker-compose.prod.yml)
- **`deploy-frontend`** — Production frontend deployment to **Cloudflare Pages** (`wrangler pages deploy dist`) with build-time marketing pre-rendering and post-deploy SEO smoke checks (`<h1>`, canonical, `/robots.txt`, `/sitemap.xml`, `/llms.txt`)

---

## Security & Multi-Tenancy Highlights

- **Parameterized SQL only:** All dynamic queries use SQLAlchemy `text()` parameter bindings; identifiers are validated against schema metadata before execution.
- **Encrypted credentials at rest:** External database connection passwords are encrypted with symmetric Fernet encryption (`backend/crypto.py`).
- **Fail-closed production config:** Setting `ENVIRONMENT=production` without `SECRET_KEY` or `WIDGET_HMAC_SECRET` aborts startup; dev superadmin seeding and login quick-fill are disabled in production.
- **Origin-checked HMAC widget sessions:** Standalone widgets authenticate via publishable keys (`pk_live_...`) and short-lived HMAC tokens scoped to the verified tenant and origin allowlist.
- **Enterprise governance:** Strict tenant scoping, centralized RBAC, OIDC SSO + SCIM 2.0 provisioning, Twilio webhook signature verification (`X-Twilio-Signature`), output guardrails, and PII-scrubbed knowledge gap capture.

---

## Documentation & Architecture Decisions

| Document | Description |
| :--- | :--- |
| [`AGENTS.md`](AGENTS.md) | Engineering standards, architecture map, and security conventions |
| [`CHANGELOG.md`](CHANGELOG.md) | Release notes and change history |
| [`docs/adr/0001-readme-as-architecture-entry-point.md`](docs/adr/0001-readme-as-architecture-entry-point.md) | ADR 0001: Why this README serves as an executive architecture hub |
| [`docs/architecture/RAG_SYSTEM_ARCHITECTURE.md`](docs/architecture/RAG_SYSTEM_ARCHITECTURE.md) | Hybrid RAG ingestion, retrieval, and re-ranking architecture |
| [`docs/architecture/conversational_retrieval_architecture.md`](docs/architecture/conversational_retrieval_architecture.md) | Conversational context, routing, and retrieval flow |
| [`docs/database/Full_Project_Schemas.sql`](docs/database/Full_Project_Schemas.sql) | Canonical enterprise SQL schema reference |
| [`docs/widget.md`](docs/widget.md) | Standalone embeddable widget integration and security |
| [`docs/erd.md`](docs/erd.md) | Interactive database ERD subsystem documentation |
| [`docs/streaming.md`](docs/streaming.md) | SSE streaming architecture and lease management |
| [`docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md`](docs/setup/DEPLOYMENT_LIGHTSAIL_AZURE.md) | Production deployment guide (Lightsail & Azure) |
| [`docs/setup/DEMO_TENANT_WEBSITES.md`](docs/setup/DEMO_TENANT_WEBSITES.md) | Running and configuring the 3 standalone demo sites |
| [`docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md`](docs/seo/DOMAIN_AND_SEARCH_CONSOLE_RUNBOOK.md) | Cloudflare `301` redirects, GSC, Bing Webmaster Tools & IndexNow runbook |
| [`docs/seo/DIRECTORY_AND_LAUNCH_KIT.md`](docs/seo/DIRECTORY_AND_LAUNCH_KIT.md) | Brand messaging kit, tags, assets & directory/launchpad tracker |

---

## GitHub Repository Discovery Metadata

- **About Website URL:** `https://www.dataspeak.live`
- **Discovery Topics (12):** `nl-to-sql`, `rag`, `hybrid-search`, `business-intelligence`, `sqlglot`, `conversational-ai`, `fastapi`, `react`, `postgresql`, `erd`, `chatbot-widget`, `analytics`
