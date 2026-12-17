# DataSpeakAI — Formal UML Use Case Diagram & RBAC Traceability Matrix

**Document Status:** Authoritative SRS & Re-Defense Traceability Specification (`HP2-5.1-B`)  
**Scope:** Canonical 2 Platform Actors + 5 Tenant Actors + 4 External Actors across all 7 DataSpeakAI subsystems  
**Code Sources Verified Against:** [`backend/auth.py`](../../backend/auth.py), [`backend/schemas.py`](../../backend/schemas.py), [`backend/scripts/seed_admin.py`](../../backend/scripts/seed_admin.py), [`backend/main.py`](../../backend/main.py), [`src/app/utils/permissions.ts`](../../src/app/utils/permissions.ts), [`src/app/routes.ts`](../../src/app/routes.ts)

---

## 1. Canonical Actor Catalog & Legacy Alias Normalization

DataSpeakAI strictly isolates **Platform Staff** (`tenant_id = NULL`, routed to `/platform/*`) from **Tenant Workspace Members** (`tenant_id != NULL`, routed to `/dashboard/*`) and **External Public/Integration Actors**.

### 1.1 Platform Actors (`CANONICAL_PLATFORM_ROLES`)

| Canonical Actor | Stored `platform_role` | Backend Gate (`backend/auth.py`) | Frontend Label (`permissions.ts`) | Capabilities & Boundaries |
|---|---|---|---|---|
| **Platform Superadmin** | `superadmin` | `is_platform_superadmin()` | `Platform Superadmin` | Full platform governance: tenant suspension/reactivation, quota overrides, LLM pool telemetry, operator team CRUD/password resets, and cross-tenant audit trail. Never accesses customer chat/SQL/document payloads. |
| **Platform Support** | `support` | `is_platform_staff()` | `Platform Support` | Read-only platform diagnostics across tenant metadata, LLM telemetry, team roster, and audit logs, plus approved tenant index rebuilds. Cannot suspend tenants, override quotas, or mutate staff. |

### 1.2 Tenant Actors (`CANONICAL_TENANT_ROLES`)

| Canonical Actor | Stored `role` Key | Legacy Aliases Normalized | Capabilities (`ROLE_CAPABILITIES`) | Frontend Label (`permissions.ts`) |
|---|---|---|---|---|
| **Tenant Admin** | `Admin` | `owner`, `tenant admin`, `tenant_admin` | `admin:writes`, `source:grants`, `query:execute`, `key:management`, `conv:share`, `rag:read` | `Tenant Admin` |
| **Developer** | `Developer` | — | `source:grants`, `query:execute`, `key:management`, `conv:share` (via `can_share_conversations`), `rag:read` | `Developer` |
| **Business Owner** | `Business Owner` | `business_owner` | `query:execute`, `conv:share`, `rag:read` | `Business Owner` |
| **Analyst** | `Analyst` | `member`, `business_analyst`, `business analyst` | `query:execute`, `rag:read` | `Analyst` |
| **Viewer** | `Viewer` | `team member`, `team_member` | `rag:read` | `Viewer` |

### 1.3 External Actors

| External Actor | Authentication / Boundary | Subsystems Interacted With |
|---|---|---|
| **Widget Visitor** | Origin-checked HMAC session token (`pk_live_...` → `POST /api/widget/session`) | Public Chatbot Widget chat, voice call modal, knowledge gap capture |
| **Voice Caller** | Twilio `X-Twilio-Signature` verified webhook + `<Stream>` | Inbound/outbound AI Voice Support & human escalation handoff |
| **Stripe / Payment Gateway** | `STRIPE_SECRET_KEY` + Webhook Signature (or HMAC-signed `cs_test_...` Sandbox) | Subscription checkout, return confirmation, webhooks, invoices |
| **External IdP / Shopify / Twilio** | OIDC Discovery / SCIM Bearer / Shopify HMAC / Twilio Auth | Enterprise SSO, SCIM provisioning, Shopify BI/tools sync, PSTN telephony |

---

## 2. Formal UML Actor Generalization Hierarchy

> **UML Notation:** `Child --|> Parent` indicates UML generalization where the specialized actor inherits all base use cases of the parent actor and adds privileged use cases.

### 2.1 Mermaid Actor Generalization Diagram

```mermaid
flowchart BT
    subgraph Tenant["Tenant Workspace Actors (tenant_id != NULL)"]
        Viewer["Viewer<br/>(rag:read)"]
        Analyst["Analyst<br/>(+ query:execute)"]
        BizOwner["Business Owner<br/>(+ conv:share, executive insights)"]
        Dev["Developer<br/>(+ source:grants, key:management)"]
        TAdmin["Tenant Admin<br/>(+ admin:writes, billing, SSO/SCIM)"]

        Analyst -->|inherits| Viewer
        BizOwner -->|inherits| Analyst
        Dev -->|inherits| Analyst
        TAdmin -->|inherits| BizOwner
        TAdmin -->|inherits| Dev
    end

    subgraph Platform["Platform Staff Actors (tenant_id = NULL)"]
        PSupport["Platform Support<br/>(read-only ops + index rebuild)"]
        PSuper["Platform Superadmin<br/>(+ suspend, quotas, staff CRUD)"]

        PSuper -->|inherits| PSupport
    end

    subgraph External["External & Public Actors"]
        WidgetVisitor["Widget Visitor<br/>(pk_live_ HMAC session)"]
        VoiceCaller["Voice Caller<br/>(WebRTC / Twilio PSTN)"]
        PaymentGW["Stripe / Payment Gateway"]
        ExtSys["External IdP / Shopify / Twilio"]
    end
```

### 2.2 PlantUML Actor Generalization Specification

```plantuml
@startuml DataSpeakAI_Actor_Hierarchy
left to right direction
skinparam actorStyle awesome

package "Tenant Actors" {
  actor "Viewer" as Viewer
  actor "Analyst" as Analyst
  actor "Business Owner" as BusinessOwner
  actor "Developer" as Developer
  actor "Tenant Admin" as TenantAdmin

  Viewer <|-- Analyst
  Analyst <|-- BusinessOwner
  Analyst <|-- Developer
  BusinessOwner <|-- TenantAdmin
  Developer <|-- TenantAdmin
}

package "Platform Staff Actors" {
  actor "Platform Support" as PlatformSupport
  actor "Platform Superadmin" as PlatformSuperadmin

  PlatformSupport <|-- PlatformSuperadmin
}

package "External Actors" {
  actor "Widget Visitor" as WidgetVisitor
  actor "Voice Caller" as VoiceCaller
  actor "Stripe / Payment Gateway" as PaymentGateway
  actor "External IdP / Shopify / Twilio" as ExternalIntegrations
}
@enduml
```

---

## 3. Complete Use Case Specifications Across All 7 Subsystems

### 3.1 Subsystem Overview (`S1`–`S7`)

| Subsystem | Scope |
|---|---|
| **`S1` — Identity, Auth, Enterprise OIDC/SCIM & Tenant RBAC** | Registration, OTP verification, password recovery, GitHub OAuth, Enterprise OIDC SSO, SCIM 2.0 provisioning, break-glass recovery, member invites, and audit logs. |
| **`S2` — Data Sources, Schema ERD & Pluggable Connectors** | PostgreSQL/MySQL/SQLite/MongoDB connections, per-user DB access grants, interactive schema ERD, and Shopify BI/support connector sync + webhooks. |
| **`S3` — Knowledge Base, RAG Ingestion & Evidence Grounding** | Multi-modal PDF/TXT upload, FAISS + BM25 indexing, semantic search, citation/SQL evidence explorer, and managed FAQ publishing. |
| **`S4` — Conversational AI, Insights V2 & Streaming CSV/AutoML** | Grounded hybrid NL-to-SQL/RAG assistant, structured follow-ups, Insights V2 schema-derived dashboards, AI Insights decision hub, and `<2s` quick-stats + SSE AutoML CSV analytics. |
| **`S5` — Governance, Glossary, Joins, Alerts, Monitoring & Evals** | Business glossary terms, governed cross-table joins, KPI alert rules, schema drift/data-quality monitoring, saved/scheduled analyses, and feedback/eval suites. |
| **`S6` — Commercial Billing, Quotas, Usage Ledger & BYOK AI Credentials** | Stripe Checkout + Interactive Sandbox Checkout, cancel/resume, printable receipts, usage ledger/quotas, budget policies, and org/personal BYOK LLM keys. |
| **`S7` — Support Channels & Platform Governance Console** | Embeddable chatbot widget (`pk_live_`), dual-channel AI voice support & live escalation inbox, knowledge gap triage loop, and `/platform/*` operator console. |

### 3.2 Mermaid Subsystem Use Case Map

```mermaid
flowchart LR
    Viewer((Viewer))
    Analyst((Analyst))
    BizOwner((Business Owner))
    Dev((Developer))
    TAdmin((Tenant Admin))
    PSupport((Platform Support))
    PSuper((Platform Superadmin))
    Visitor((Widget Visitor))
    Caller((Voice Caller))
    Stripe((Stripe / Sandbox GW))
    ExtIdP((IdP / Shopify / Twilio))

    subgraph S1["S1: Identity, Auth & Tenant RBAC"]
        UC1_1["UC-1.1 Sign Up, Login & OTP Verification"]
        UC1_2["UC-1.2 Manage Profile, Password & Walkthrough"]
        UC1_3["UC-1.3 Invite/Remove Members & Assign Canonical Roles"]
        UC1_4["UC-1.4 Configure OIDC SSO, SCIM 2.0 & Break-Glass"]
        UC1_5["UC-1.5 Inspect & Export Tenant Audit Logs"]
    end

    subgraph S2["S2: Data Sources, ERD & Connectors"]
        UC2_1["UC-2.1 View Accessible Databases & Schema ERD"]
        UC2_2["UC-2.2 Manage DB Connections & Access Grants"]
        UC2_3["UC-2.3 Install & Sync Pluggable Connectors (Shopify)"]
    end

    subgraph S3["S3: Knowledge Base & Evidence"]
        UC3_1["UC-3.1 Search Knowledge Base & Inspect Citations"]
        UC3_2["UC-3.2 Upload, Index & Delete Documents"]
    end

    subgraph S4["S4: Conversational AI, Insights & CSV AutoML"]
        UC4_1["UC-4.1 Run RAG Chat & View Shared Conversations"]
        UC4_2["UC-4.2 Execute SQL/Mongo Queries & Insights V2"]
        UC4_3["UC-4.3 Share Conversations & Manage AI Insights"]
        UC4_4["UC-4.4 Upload CSV, Quick-Stats & SSE AutoML Target Picker"]
    end

    subgraph S5["S5: Governance, Monitoring & Evaluations"]
        UC5_1["UC-5.1 Manage Business Glossary & Saved Analyses"]
        UC5_2["UC-5.2 Govern Joins, KPI Alerts & Schema Monitoring"]
        UC5_3["UC-5.3 Submit Feedback & Run Evaluation Suites"]
    end

    subgraph S6["S6: Commercial Billing, Quotas & BYOK"]
        UC6_1["UC-6.1 View Usage Ledger & Plan Entitlements"]
        UC6_2["UC-6.2 Upgrade/Cancel/Resume Plan & Download Receipt"]
        UC6_3["UC-6.3 Manage Organization & Personal BYOK AI Keys"]
    end

    subgraph S7["S7: Support Channels & Platform Console"]
        UC7_1["UC-7.1 Configure Chatbot Widget & Voice Agent"]
        UC7_2["UC-7.2 Triage Knowledge Gaps & Live Voice Escalations"]
        UC7_3["UC-7.3 Chat with Public Widget & Call AI Voice Support"]
        UC7_4["UC-7.4 View Platform Telemetry, Tenants & Audit Trail"]
        UC7_5["UC-7.5 Suspend Tenants, Override Quotas & Manage Staff"]
    end

    Viewer --> UC1_1 & UC1_2 & UC3_1 & UC4_1
    Analyst --> UC2_1 & UC4_2 & UC4_4 & UC5_1 & UC5_3
    BizOwner --> UC4_3 & UC5_2
    Dev --> UC2_2 & UC2_3 & UC3_2 & UC6_3 & UC7_1
    TAdmin --> UC1_3 & UC1_4 & UC1_5 & UC6_1 & UC6_2 & UC7_2

    Visitor --> UC7_3
    Caller --> UC7_3
    Stripe -.-> UC6_2
    ExtIdP -.-> UC1_4 & UC2_3 & UC7_3

    PSupport --> UC7_4
    PSuper --> UC7_5
```

### 3.3 PlantUML Complete System Use Case Specification

```plantuml
@startuml DataSpeakAI_Complete_Use_Cases
left to right direction
skinparam packageStyle rectangle

actor "Viewer" as Viewer
actor "Analyst" as Analyst
actor "Business Owner" as BizOwner
actor "Developer" as Dev
actor "Tenant Admin" as TAdmin
actor "Platform Support" as PSupport
actor "Platform Superadmin" as PSuper
actor "Widget Visitor" as Visitor
actor "Voice Caller" as Caller
actor "Stripe / Sandbox Gateway" as Stripe
actor "External IdP / Shopify / Twilio" as ExtSys

Viewer <|-- Analyst
Analyst <|-- BizOwner
Analyst <|-- Dev
BizOwner <|-- TAdmin
Developer <|-- TAdmin
PlatformSupport <|-- PlatformSuperadmin

rectangle "DataSpeakAI Platform" {
  package "S1: Identity, Auth & Tenant RBAC" {
    usecase "UC-1.1 Sign Up, Login, OAuth & OTP" as UC11
    usecase "UC-1.2 Profile & Walkthrough State" as UC12
    usecase "UC-1.3 Team Invites & Role Assignment" as UC13
    usecase "UC-1.4 OIDC SSO & SCIM 2.0" as UC14
    usecase "UC-1.5 Tenant Audit History" as UC15
  }

  package "S2: Data Sources, ERD & Connectors" {
    usecase "UC-2.1 Inspect DBs & Schema ERD" as UC21
    usecase "UC-2.2 Manage DB Connections & Grants" as UC22
    usecase "UC-2.3 Shopify Connector & Webhooks" as UC23
  }

  package "S3: Knowledge Base & Evidence" {
    usecase "UC-3.1 Search KB & Evidence Explorer" as UC31
    usecase "UC-3.2 Upload & Index Documents" as UC32
  }

  package "S4: AI Chat, Insights & CSV AutoML" {
    usecase "UC-4.1 RAG Chat & Shared Threads" as UC41
    usecase "UC-4.2 SQL/Mongo Query & Insights V2" as UC42
    usecase "UC-4.3 Share Threads & AI Insights Hub" as UC43
    usecase "UC-4.4 CSV Quick-Stats & SSE AutoML" as UC44
  }

  package "S5: Governance, Monitoring & Evals" {
    usecase "UC-5.1 Glossary & Saved Analyses" as UC51
    usecase "UC-5.2 Joins, KPI Alerts & Drift Monitor" as UC52
    usecase "UC-5.3 Feedback & Prompt Evaluations" as UC53
  }

  package "S6: Billing, Quotas & BYOK" {
    usecase "UC-6.1 Usage Ledger & Budget Quotas" as UC61
    usecase "UC-6.2 Checkout, Plan Switch & Receipts" as UC62
    usecase "UC-6.3 Org & Personal BYOK Credentials" as UC63
  }

  package "S7: Support Channels & Platform Console" {
    usecase "UC-7.1 Widget Keys & Voice Config" as UC71
    usecase "UC-7.2 Knowledge Gaps & Voice Escalations" as UC72
    usecase "UC-7.3 Public Widget & Voice Support Call" as UC73
    usecase "UC-7.4 Platform Telemetry & Tenant Inspection" as UC74
    usecase "UC-7.5 Tenant Suspension, Quotas & Staff" as UC75
  }
}

Viewer --> UC11
Viewer --> UC12
Viewer --> UC31
Viewer --> UC41

Analyst --> UC21
Analyst --> UC42
Analyst --> UC44
Analyst --> UC51
Analyst --> UC53

BizOwner --> UC43
BizOwner --> UC52

Dev --> UC22
Dev --> UC23
Dev --> UC32
Dev --> UC63
Dev --> UC71

TAdmin --> UC13
TAdmin --> UC14
TAdmin --> UC15
TAdmin --> UC61
TAdmin --> UC62
TAdmin --> UC72

Visitor --> UC73
Caller --> UC73
UC62 ..> Stripe : <<include>>
UC14 ..> ExtSys : <<extend>>
UC23 ..> ExtSys : <<extend>>
UC73 ..> ExtSys : <<extend>>

PSupport --> UC74
PSuper --> UC75
@enduml
```

---

## 4. 1-to-1 SRS Traceability Matrix (`Use Case → Actor → Backend Router → Frontend Route`)

Every mounted router in [`backend/main.py`](../../backend/main.py) (lines 218–251) and every route in [`src/app/routes.ts`](../../src/app/routes.ts) is mapped 1-to-1 below.

| UC ID | Subsystem | Use Case Name | Primary Actor(s) | Backend Router(s) (`backend/routers/`) | Frontend Route(s) (`src/app/routes.ts`) |
|---|---|---|---|---|---|
| `UC-1.1` | S1 | Sign up, login, email OTP, password recovery, GitHub OAuth | All Tenant Actors, Platform Staff | `users.py` (`/api/auth/*`) | `/`, `/login`, `/signup`, `/forgot-password`, `/verify-email` |
| `UC-1.2` | S1 | Update profile, password, and onboarding walkthrough state | All Tenant Actors | `users.py` (`/api/auth/me`, `/api/users/me/walkthrough`) | `/dashboard`, `/dashboard/settings` |
| `UC-1.3` | S1 | Invite/remove members, assign canonical roles, set DB grants | `Tenant Admin` | `tenants.py` (`/api/tenant/*`) | `/dashboard/settings` (Team tab) |
| `UC-1.4` | S1 | Configure Enterprise OIDC SSO, SCIM 2.0 tokens, break-glass recovery | `Tenant Admin`, `External IdP` | `enterprise_identity.py` (`/api/enterprise/*`, `/api/scim/v2/*`), `users.py` | `/dashboard/enterprise-identity`, `/login` |
| `UC-1.5` | S1 | Inspect, filter, export, and prune tenant audit logs | `Tenant Admin` | `enterprise_identity.py` (`/api/audit-logs/*`), `analytics.py` (`/api/*`) | `/dashboard/enterprise-identity`, `/dashboard/logs` |
| `UC-2.1` | S2 | List visible databases, inspect interactive schema ERD | `Analyst`, `Business Owner`, `Developer`, `Tenant Admin` | `databases.py` (`/api/databases/*`), `erd.py` (`/api/databases/*`) | `/dashboard/databases`, `/dashboard/databases/:id/erd` |
| `UC-2.2` | S2 | Add, test, update, and delete DB connections | `Developer`, `Tenant Admin` | `databases.py` (`/api/databases/*`), `connections.py` (`/api/connections/*`) | `/dashboard/databases` |
| `UC-2.3` | S2 | Install, sync, and verify pluggable connectors (Shopify BI & webhooks) | `Developer`, `Tenant Admin`, `External Shopify` | `connectors.py` (`/api/connectors/*`) | `/dashboard/databases` (Connectors) |
| `UC-3.1` | S3 | Search Knowledge Base and verify SQL/RAG citations | `Viewer` (+ all inherited tenant actors) | `documents.py` (`/api/documents/*`), `evidence.py` (`/api/evidence/*`) | `/dashboard/knowledge-base`, `/dashboard/knowledge`, `/dashboard/evidence` |
| `UC-3.2` | S3 | Upload, chunk, FAISS-index, and delete knowledge documents | `Developer`, `Tenant Admin` | `documents.py` (`/api/documents/*`) | `/dashboard/upload-documents`, `/dashboard/knowledge-base` |
| `UC-4.1` | S4 | Ask RAG assistant and view shared read-only conversations | `Viewer` (+ all inherited tenant actors) | `chat.py` (`/api/*`) | `/dashboard/chat` |
| `UC-4.2` | S4 | Execute natural-language SQL/Mongo queries and explore DB Insights V2 | `Analyst`, `Business Owner`, `Developer`, `Tenant Admin` | `query.py` (`/api/query/*`), `insights.py` (`/api/insights/*`), `analytics.py` (`/api/*`) | `/dashboard`, `/dashboard/chat`, `/dashboard/insights` |
| `UC-4.3` | S4 | Share conversations and generate/execute AI Insights action plans | `Business Owner`, `Developer`, `Tenant Admin` | `chat.py` (`/api/*`), `insights.py` (`/api/insights/*`) | `/dashboard/chat`, `/dashboard/ai-insights` |
| `UC-4.4` | S4 | Upload CSV/Excel, view `<2s` quick-stats, run SSE AutoML with target picker | `Analyst`, `Business Owner`, `Developer`, `Tenant Admin` | `files.py` (`/api/files/*`), `file_insights.py` (`/api/file-insights/*`) | `/dashboard/csv-analytics` |
| `UC-5.1` | S5 | Manage business glossary terms and save/schedule analyses | `Analyst`, `Business Owner`, `Developer`, `Tenant Admin` | `glossary.py` (`/api/glossary/*`), `analyses.py` (`/api/analyses/*`) | `/dashboard/glossary`, `/dashboard/analyses` |
| `UC-5.2` | S5 | Govern cross-table joins, KPI alert rules, and schema drift monitoring | `Business Owner`, `Developer`, `Tenant Admin` | `joins.py` (`/api/joins/*`), `alerts.py` (`/api/alerts/*`), `monitoring.py` (`/api/monitoring/*`) | `/dashboard/joins`, `/dashboard/alerts`, `/dashboard/monitoring` |
| `UC-5.3` | S5 | Submit message feedback and run offline/live prompt evaluations | `Analyst`, `Business Owner`, `Developer`, `Tenant Admin` | `feedback.py` (`/api/feedback/*`), `evaluations.py` (`/api/evaluations/*`) | `/dashboard/feedback` |
| `UC-6.1` | S6 | Inspect reconciled usage ledger, quotas, and tenant budget policies | `Tenant Admin`, `Business Owner` | `usage.py` (`/api/*`), `billing.py` (`/api/billing/*`) | `/dashboard/usage`, `/dashboard/billing` |
| `UC-6.2` | S6 | Upgrade/downgrade/cancel/resume plan via Stripe or Sandbox Checkout + receipts | `Tenant Admin`, `Stripe / Sandbox GW` | `billing.py` (`/api/billing/*`) | `/dashboard/billing`, `/checkout/sandbox/:sessionId` |
| `UC-6.3` | S6 | Configure organization/personal BYOK LLM keys and strict privacy mode | `Developer`, `Tenant Admin` (org); `Analyst`+ (personal) | `ai_credentials.py` (`/api/ai-credentials/*`) | `/dashboard/ai-credentials`, `/dashboard/settings` |
| `UC-7.1` | S7 | Create/rotate `pk_live_` widget keys, customize widget appearance, configure voice | `Developer`, `Tenant Admin` | `api_keys.py` (`/api/keys/*`), `chatbot_config.py` (`/api/chatbot-config/*`), `voice.py` (`/api/voice/*`) | `/dashboard/chatbot`, `/dashboard/widget`, `/dashboard/voice-support`, `/dashboard/api-keys` (redirect) |
| `UC-7.2` | S7 | Triage captured knowledge gaps into managed FAQs & claim live voice escalations | `Tenant Admin`, `Developer`, `Business Owner` | `knowledge_gaps.py` (`/api/knowledge-gaps/*`), `voice.py` (`/api/voice/*`) | `/dashboard/feedback`, `/dashboard/voice-support` |
| `UC-7.3` | S7 | Interact with public embeddable widget, WebRTC voice modal, or Twilio phone agent | `Widget Visitor`, `Voice Caller`, `External Twilio` | `widget.py` (`/api/widget/*`), `chat.py` (`/api/chat/widget`), `voice.py` (`/api/voice/*`) | Embedded Widget (`widget.js`), Twilio PSTN |
| `UC-7.4` | S7 | Monitor platform overview, tenant roster metadata, LLM pool telemetry, and audits | `Platform Support`, `Platform Superadmin` | `admin.py` (`/api/admin/*`) | `/platform`, `/platform/tenants`, `/platform/telemetry`, `/platform/team`, `/platform/audit`, `/platform/account`, `/admin` (redirect) |
| `UC-7.5` | S7 | Suspend/reactivate tenants, override quotas, and manage platform operator team | `Platform Superadmin` | `admin.py` (`/api/admin/*`) | `/platform/tenants`, `/platform/team`, `/platform/audit` |

---

## 5. Verification Checklist for Matrix Parity

1. **Zero undocumented backend roles:** `CANONICAL_PLATFORM_ROLES` (`superadmin`, `support`) and `CANONICAL_TENANT_ROLES` (`Admin`, `Developer`, `Business Owner`, `Analyst`, `Viewer`) in [`backend/auth.py`](../../backend/auth.py) match Section 1 and Section 2 1-for-1.
2. **Zero undocumented frontend roles:** `CANONICAL_PLATFORM_ROLES`, `CANONICAL_TENANT_ROLES`, `ROLE_METADATA`, and `formatRoleName()` in [`src/app/utils/permissions.ts`](../../src/app/utils/permissions.ts) match Section 1 and Section 2 1-for-1.
3. **100% router & route coverage:** Every `app.include_router(...)` in [`backend/main.py`](../../backend/main.py) and every route in [`src/app/routes.ts`](../../src/app/routes.ts) appears in Section 4.
