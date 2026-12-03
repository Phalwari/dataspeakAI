# Manual Test Plan — Recently Merged Features (PRs #22–#34)

| | |
|---|---|
| **Date** | 2026-12-03 |
| **Build under test** | `main` @ `5001383` (includes PRs #22–#35; Alembic head `022_structured_conversation_context`) |
| **Out of scope** | Live Stripe hosted Checkout/Portal redirects when sandbox keys are unconfigured (verified via local signed-webhook simulation) |
| **Audience** | Non-technical tester (UI steps) + technical helper (🛠 steps, Appendix A) |

---

## 0. How to Use This Plan

1. A **technical helper** completes [Section 1 — Setup](#1-one-time-setup-technical-helper) once.
2. The **tester** works through Sections 3–10 top to bottom, ticking **Pass / Fail / Blocked** in each table.
3. Rows marked **🛠** need a command from [Appendix A](#appendix-a--technical-helper-commands). The tester asks the helper to run it, then checks the result in the UI.
4. When something fails, record it in [Section 12 — Bug Log](#12-bug-log): what you clicked, what you expected, what happened, and a screenshot.

**Legend**

| Mark | Meaning |
|---|---|
| ✅ | Pass — behaved exactly as "Expected" says |
| ❌ | Fail — anything different (wrong text, error toast, blank screen, wrong data) |
| ⛔ | Blocked — could not run (setup missing, earlier step failed) |
| 🛠 | Needs the technical helper (Appendix A) |
| ⚠️ | Pre-identified risk — code review suggests this may fail; please confirm (see Section 2) |

**Tip for the tester:** green pop-ups in the bottom corner are *success toasts*; red ones are *error toasts*. Always note the exact toast text.

---

## 1. One-Time Setup (Technical Helper)

### 1.1 Start the app

```bash
# From the repo root
npm ci && (cd backend && pip install -r requirements.txt)
cd backend && python -m alembic upgrade head    # expect head = 019_enterprise_identity_audit
uvicorn main:app --reload --port 8000           # wait ~10 s: embeddings load before port binds
# new terminal, repo root
npm run dev                                     # frontend (Vite)
```

> [!NOTE]
> The backend takes about 10 seconds to start because it loads the HuggingFace embedding model first. Don't treat "connection refused" in that window as a failure.

### 1.2 Demo databases

Use the containerized demo databases (PostgreSQL `dataspeak_ecommerce`, MariaDB `retail_inventory`). Make sure `backend/.env` has `ALLOW_PRIVATE_DB_HOSTS=true` so local Docker hosts are not blocked by SSRF protection.

### 1.3 Test accounts & data to prepare

| ID | Account | Tenant | Role | How |
|---|---|---|---|---|
| **A1** | `admin@dataspeak.ai` / `AdminPassword123!` | Tenant A | Admin | Auto-seeded in dev; "quick-fill" button on Login page |
| **A2** | a second, verified member of Tenant A | Tenant A | non-admin (e.g. Team Member / Viewer) | Invite from Settings → Members, accept invite |
| **B1** | an admin of a *separate* tenant | Tenant B | Admin | Sign up a fresh organization |

Also prepare, in **Tenant A**:
- At least **one database connection** to the PostgreSQL demo DB (Databases page).
- At least **3 chat conversations** in AI Assistant: one SQL question ("total revenue by month"), one document/RAG question, and one that should be unanswerable. These feed Evidence Explorer and Feedback.

Record IDs here as you go (the helper will need them):

| Item | Value |
|---|---|
| Tenant A connection ID | |
| A2 user ID | |
| A chat message ID (assistant reply) | |
| Alert rule ID | |
| Saved analysis ID / schedule ID | |

---

## 2. Pre-Identified Risks From Code Review (please confirm)

While preparing this plan, the code was cross-checked against the PR descriptions. These items look likely to fail or behave unexpectedly. **Test them deliberately** and log the outcome; they are not assumed bugs until you confirm them.

| # | Area | What to watch | Why it's suspected |
|---|---|---|---|
| R1 | Governed Joins (PR #28) | Clicking **Deprecate** on a join shows *"Failed to update join status"* | Page sends `status: "deprecated"`; backend only accepts `approved` or `rejected` (`backend/routers/joins.py` `JoinReviewRequest`) |
| R2 | Governed Joins | Choosing **RIGHT JOIN** or **INNER JOIN** when creating a join is ignored; the "Join type" column shows blank | Page sends `join_type`; backend expects `direction` (`left`/`inner`) and returns `direction`, so the table reads a missing field |
| R3 | Governed Joins | Status filter **Pending** / **Deprecated** always shows an empty list | Page filters by `pending` / `deprecated`; backend stores `pending_review` / `rejected` |
| R4 | Governed Joins | **Test Join Path Resolution** never shows a result, even for linked tables | Page reads `data.paths`; backend returns `steps` (resolved) or `candidate_paths` (ambiguous) |
| R5 | Feedback (PR #24) | There is **no "Report issue" button** on chat answers; feedback can only be created via API | No frontend code calls `POST /api/feedback` |
| R6 | KPI Alerts (PR #25) | No button evaluates a rule; the Events list stays empty unless the helper runs an evaluation 🛠 | No frontend code calls `/api/alerts/rules/{id}/evaluate` |
| R7 | KPI Alerts | Evaluation uses numbers **sent by the caller**, not the live database | `AlertEvaluateRequest` takes `series`, `observed_value`, `source_healthy` from the request body |
| R8 | Schema Monitoring (PR #27) | No "Scan now" button; the page stays empty until the helper runs a scan 🛠 | No frontend code calls `/api/monitoring/databases/{id}/scan` |
| R9 | Schema Monitoring | A scan records the schema **sent by the caller**, not a live introspection of the database | `ScanRequest` takes `tables_json` / `profile_json` in the request body |

> [!IMPORTANT]
> R7 and R9 are product questions as much as bugs. If they're confirmed, the product owner needs to decide whether "watch your metrics automatically" and "takes regular snapshots of your database" are met by the current behaviour.

---

## 3. Evidence Explorer — PR #22 (NR-4.1-B)

**Where:** Sidebar → **Evidence Explorer** (`/dashboard/evidence`), and the **Inspect Evidence** link under chat answers.

| ID | Steps | Expected | Result |
|---|---|---|---|
| EV-01 | As A1, open **Evidence Explorer** | Page loads with a list of past AI answers from your chats; no error toast | |
| EV-02 | Type a word from one of your questions into **"Search questions, answers, or conversations..."** | List narrows to matching items only | |
| EV-03 | Use the **Query type** filter: pick **SQL**, then **RAG**, then **Hybrid** | Only answers of that type show each time; "All Query Types" restores the full list | |
| EV-04 | Use the **Grounding status** filter: **Supported / Partially Supported / Unsupported / Unverified / No Claims** | Each filter shows only matching items (some may legitimately be empty) | |
| EV-05 | Click an item to open its detail | Shows the question, the answer, the sources (tables/documents) used, and for SQL answers the query that ran | |
| EV-06 | Go to **AI Assistant (Chat)**, find an answer, click **Inspect Evidence** | A side drawer titled **Evidence Explorer** slides in with the same evidence detail; closing it returns you to the chat | |
| EV-07 | Look at an answer whose evidence was weak | A warning badge like **"⚠️ Unverified Evidence"** or **"Evidence Not Supported"** shows next to it | |
| EV-08 | In any evidence detail, scan the text | No database passwords, connection strings, or API keys are visible anywhere | |
| EV-09 | Log in as **B1** (Tenant B) and open Evidence Explorer | None of Tenant A's questions or answers appear | |

---

## 4. Saved Analyses & Scheduled Reports — PR #23 (NR-4.2-A)

**Where:** Sidebar → **Saved Analyses** (`/dashboard/analyses`).

| ID | Steps | Expected | Result |
|---|---|---|---|
| SA-01 | As A1, click **New Saved Analysis**. Enter a title and description, pick type **Query Template**, leave visibility **Private (default)**, save | Toast **"Saved analysis created"**; it appears in the list as version 1 | |
| SA-02 | Create one each of **Metric Recipe**, **Dashboard**, **RAG Query**, **Report Snapshot** | All five types can be created and show their type label | |
| SA-03 | Edit SA-01 (change the description) and save | Version number goes up by one (v1 → v2) | |
| SA-04 | Click **Rerun** on SA-01 | Toast **"Run #N completed"**; a new entry appears in its run history | |
| SA-05 | Open a run's **Snapshot** | Shows when it ran, the filters used, and links to supporting evidence | |
| SA-06 | Start a run and click **Cancel** while it is running (if it finishes too fast, mark ⛔) | Toast **"Run cancelled"**; run shows a cancelled status | |
| SA-07 | Open the **Schedule** drawer on SA-01. Timezone `America/New_York`, **Weekly**, recipient = A2's email. Save | Toast **"Schedule saved"**; a preview of the **next 5 run times** shows, in New York time | |
| SA-08 | Change the timezone to `Asia/Karachi`, save, reopen | The 5 preview times shift to match the new timezone | |
| SA-09 | Set recipients to an email that is **not** a member of your organization (e.g. `stranger@example.com`). Save | Save is refused with a clear error; outsiders can't receive reports | |
| SA-10 | Enter an invalid timezone, e.g. `Mars/Base`. Save | Clear error; schedule not saved | |
| SA-11 | Click **Pause**, then **Resume** on the schedule | Toasts **"Schedule paused"** / **"Schedule resumed"**; status updates each time | |
| SA-12 | **Archive** SA-02's item | It leaves the active list (or moves to an archived view) | |
| SA-13 | Log in as **A2**. Open Saved Analyses | A1's **Private** analyses are **not** visible | |
| SA-14 | As A1, change SA-01's visibility to **Shared**. Log in as A2 | A2 can now see SA-01 | |
| SA-15 | 🛠 Delete the database connection that a scheduled analysis uses (use a throwaway connection), then let the helper trigger the scheduler | Schedule shows **paused** with a reason about the missing source, instead of repeatedly failing | |
| SA-16 | Log in as **B1** | None of Tenant A's analyses are visible | |

---

## 5. Feedback & Evaluation Workspace — PR #24 (NR-4.2-B)

**Where:** Sidebar → **Feedback & Eval** (`/dashboard/feedback`).

> [!WARNING]
> See risk **R5**: there may be no in-chat button to report an issue. If you can't find one, mark FB-01 ❌ and ask the helper to create feedback with 🛠 **A.3** so you can continue.

| ID | Steps | Expected | Result |
|---|---|---|---|
| FB-01 | In **AI Assistant (Chat)**, look for a way to report a problem on an answer (flag / thumbs-down / "Report issue") | A control exists, offering categories: wrong calculation, wrong source, missing answer, unsafe access, unclear response | |
| FB-02 | 🛠 Create feedback with category **wrong calculation**, a comment that includes a fake password `password=Hunter2` and an email `jane@acme.com` (A.3) | Feedback item appears in **Feedback & Eval** with status **New** | |
| FB-03 | Open the FB-02 item | It shows the AI model, prompt version, and data sources used. The text `Hunter2` does **not** appear anywhere | |
| FB-04 | Use the status filter (**New / Triaged / Accepted / Duplicate / Promoted**) | List filters correctly | |
| FB-05 | Mark the item **Triaged**, then **Accepted** | Toast **"Feedback #N marked …"** each time; status updates | |
| FB-06 | Create a second feedback item (🛠 A.3) and mark it **Duplicate** of the first | Shows as duplicate, linked to the original | |
| FB-07 | Create an evaluation dataset: enter a name in **"New evaluation dataset name..."**, create | Toast **"Evaluation dataset created"** | |
| FB-08 | **Promote** the accepted feedback item into that dataset | Toast **"Promoted feedback #N to <dataset> (PII redacted)"** | |
| FB-09 | Open the dataset's cases | The promoted case shows `jane@acme.com` and the password as **redacted** placeholders, not the real values | |
| FB-10 | **Freeze** the dataset | Toast **"Dataset frozen for reproducible comparisons"**; you can no longer add cases or promote into it | |
| FB-11 | Click **Create Draft Prompt Version**: prompt name, template text, version tag `v2.1` | Toast **"Draft prompt version created"**; status = draft (not active) | |
| FB-12 | Pick the frozen dataset + the draft prompt + a model name, start an evaluation run | Toast **"Evaluation run completed"**; shows quality score, abstention rate, speed, estimated cost | |
| FB-13 | Run a second evaluation with a different prompt or model, then compare **Baseline Run** vs **Candidate Run** | Side-by-side comparison of the four metrics | |
| FB-14 | Try to start a run without picking a dataset or prompt | Toast **"Select both a dataset and a prompt version"** | |
| FB-15 | As A1 (admin), **promote** the draft prompt to active | Toast **"Prompt version promoted to active"** | |
| FB-16 | **Rollback** | Toast **"Rolled back to previous prompt version"**; the previous version is active again | |
| FB-17 | As **A2** (non-admin), try to promote a prompt version | Refused (error toast or button hidden), because promotion needs reviewer/admin approval | |
| FB-18 | As **B1** | None of Tenant A's feedback, datasets, or prompts are visible | |

---

## 6. KPI Alerts & Anomaly Investigation — PR #25 (NR-5.1-A)

**Where:** Sidebar → **KPI Alerts** (`/dashboard/alerts`).

| ID | Steps | Expected | Result |
|---|---|---|---|
| AL-01 | As A1, create a rule: name "Error Rate High", type **Threshold**, **> Greater than**, threshold `50`, cadence **Daily** | Toast **"Alert rule created in preview mode"**; status shows **preview** | |
| AL-02 | Create a second rule: "Revenue Anomaly", type **Seasonal Anomaly**, cadence **Daily** | Created in **preview** mode | |
| AL-03 | Try to create a rule with no name | Error toast **"Could not create alert rule"** (or the form blocks it) | |
| AL-04 | 🛠 Evaluate AL-01 in **preview** with value `75` (A.4a) | Result says it *would* trigger, but **no event** is added to the Events list (preview never notifies) | |
| AL-05 | Click **Activate** on AL-01 | Toast **"Rule updated to active"** | |
| AL-06 | 🛠 Evaluate AL-01 with value `75` (A.4b) | A new alert **event** appears in the Events list for "Error Rate High" | |
| AL-07 | 🛠 Evaluate AL-01 with value `30` (A.4b) | Status **ok**; **no** new event | |
| AL-08 | 🛠 Evaluate AL-01 with value `90` again within 60 minutes (A.4b) | **No duplicate** event: the run is recorded as **suppressed** (cooldown) | |
| AL-09 | 🛠 Evaluate AL-01 reporting the source as unhealthy (A.4c) | Run status **source_unhealthy**; **no** alert event (no false alarm) | |
| AL-10 | 🛠 Evaluate AL-02 with only 3 data points (A.4d) | Run status **insufficient_data**; no alert | |
| AL-11 | 🛠 Evaluate AL-02 with a long series ending in a big spike plus a segment breakdown (A.4e) | Event created; opening it lists the **top contributing segments** (e.g. "North" region) with numbers | |
| AL-12 | On an event, click **Acknowledge** | Toast **"Alert acknowledged"**; event shows acknowledged | |
| AL-13 | On an event, click **False Positive** | Toast **"False-positive feedback recorded"** | |
| AL-14 | Click **Mute** on a rule | Rule status → **muted**; further triggering evaluations do not create events | |
| AL-15 | As **B1** | Tenant A's rules and events are not visible | |

---

## 7. Governed Joins — PRs #26 + #28 (NR-5.1-B)

**Where:** Sidebar → **Governed Joins** (`/dashboard/joins`). Use the **PostgreSQL demo** connection (`orders`, `order_items`, `customers`, `products`).

| ID | Steps | Expected | Result |
|---|---|---|---|
| GJ-01 | Pick the demo connection from the connection dropdown | Joins list loads (possibly empty) | |
| GJ-02 | Click **Sync from Catalog** | Toast **"Synced N new joins (M existing)"**; real foreign keys (e.g. `orders → customers`) appear as **Approved** | |
| GJ-03 | Click Sync again | Toast says **0 new**; nothing is duplicated | |
| GJ-04 | Click **Create Governed Join**: source `orders` / `customer_id`, target `customers` / `id`, choose **LEFT JOIN** | Toast **"Governed join created"** | |
| GJ-05 ⚠️R2 | Create a join choosing **INNER JOIN** or **RIGHT JOIN** | INNER is saved as inner and shown in the list; RIGHT is either refused clearly or not offered. The "Join type" column is filled in | |
| GJ-06 | Look at the new manual join's status | Starts as **Pending** (needs review), not auto-approved | |
| GJ-07 | Click **Approve** on a pending join | Toast **"Join approved"**; status → Approved | |
| GJ-08 ⚠️R1 | Click **Deprecate** on an approved join | Toast **"Join deprecated"**; status updates | |
| GJ-09 ⚠️R3 | Status filter → **Pending**, then **Approved**, then **Deprecated** | Each filter shows the right joins | |
| GJ-10 ⚠️R4 | **Test Join Path Resolution**: from `order_items` to `customers` | Shows the path step by step (`order_items → orders → customers`) | |
| GJ-11 ⚠️R4 | Test a path between two tables with **two** possible routes (helper: create a second approved join, e.g. a billing and a shipping address link) | The page says clarification is needed and lists the options, instead of guessing | |
| GJ-12 | Test a path between two unrelated tables | Clear "no approved path" message | |
| GJ-13 | Test a path that would need a **pending** (unapproved) join | Pending joins are **not** used; path is refused or not found | |
| GJ-14 | Test a path through a many-to-many link | Refused with a fan-out/double-counting warning, or flagged as needing pre-aggregation | |
| GJ-15 | As **A2** (if A2 has no access to some tables), test a path through a restricted table | Refused: permissions apply on every table in the path | |
| GJ-16 | As **B1** | Tenant A's joins are not visible | |

---

## 8. Schema & Data-Quality Monitoring — PR #27 (NR-5.1-C)

**Where:** Sidebar → **Schema Monitoring** (`/dashboard/monitoring`).

> [!NOTE]
> See risks **R8 / R9**: the helper creates snapshots with 🛠 **A.5**, which sends a "before" and an "after" schema. You then verify the results in the UI.

| ID | Steps | Expected | Result |
|---|---|---|---|
| SM-01 | Open Schema Monitoring before any scan | Page loads with an empty state; no error toast | |
| SM-02 | 🛠 Run baseline scan (A.5a) | No drift events (first snapshot). Helper confirms a snapshot exists via A.5e | |
| SM-03 | 🛠 Run scan with a **new column added** (A.5b) | Event with severity **Info** in **Drift & Quality Events** | |
| SM-04 | 🛠 Run scan with a **column removed** (`customers.email` gone) (A.5c) | Event with severity **Breaking** | |
| SM-05 | 🛠 Run scan with a **null spike** (null rate jumps above 20 points) and **stale data** (over 24h old) (A.5d) | Two **Warning** events: a null spike and a freshness gap | |
| SM-06 | Filter by severity: **Info / Warning / Breaking** | Only matching events show | |
| SM-07 | Open **Dependent Definitions** | Saved analyses, metrics, or joins that use `customers.email` are marked **stale** or **invalid** | |
| SM-08 | **Acknowledge** an event | Toast **"Event acknowledged"** | |
| SM-09 | On the "column removed" event, open **Repair Column Mapping**, enter a new column name (e.g. `email_address`), click **Preview** | Lists which definitions would be updated, without changing anything yet | |
| SM-10 | Apply the repair | Toast **"Mapping repaired; run revalidation to mark dependents healthy"** | |
| SM-11 | Click **Revalidate Connection** | Toast **"Revalidated: X healthy, Y invalid"**; repaired dependents turn healthy | |
| SM-12 | As **B1** | No Tenant A snapshots or events visible | |

---

## 9. Enterprise SSO, SCIM & Audit — PR #29 (NR-5.2-A)

**Where:** Sidebar → **Identity & Audit** (`/dashboard/enterprise-identity`), and the **Login** page.

> [!CAUTION]
> Setting **Enforce SSO** blocks password login for everyone in the tenant. Run section 9.2 on a **throwaway tenant**, or generate a recovery code (ID-10) **before** enforcing.

### 9.1 OIDC provider configuration

| ID | Steps | Expected | Result |
|---|---|---|---|
| ID-01 | As A1, open **Identity & Audit** | Sections visible: **OIDC Identity Providers**, **SCIM Provisioning Tokens**, **Tenant Members & Active Sessions**, **Transfer Schedule Ownership**, audit log | |
| ID-02 | Add a provider: Provider Name "Okta Corporate", Slug `okta-corp`, Issuer URL `https://corp.okta.com/oauth2/default`, Client ID, Scopes `openid email profile`, domains `acme.com`, **Default Role** = Viewer. Save | Provider saved and listed | |
| ID-03 | Try an **http://** (not https) issuer URL | Refused: issuer must be HTTPS | |
| ID-04 | Group role mapping: enter invalid JSON, e.g. `{admins: Admin` | Toast **"Invalid JSON in group role mapping"** | |
| ID-05 | Group role mapping that tries to grant platform super-admin, e.g. `{"it-admins": "superadmin"}` | Either refused, or saved but harmless: a user signing in through SSO **never** gets platform-wide super-admin rights (the Admin Panel stays inaccessible). Combine with ID-08 if a real IdP is available | |
| ID-06 | After saving, view the provider again | The client secret is **not** shown in plain text | |
| ID-07 | Log out. On Login, open **Sign in with Enterprise SSO**, type `user@acme.com` | The page finds the "Okta Corporate" provider for that domain | |
| ID-08 | 🛠 (optional; needs a real IdP test app) Complete a full SSO login | Logged in; role follows the group mapping / default role; audit shows `oidc.login` | |
| ID-09 | Delete the provider | Toast **"OIDC provider deleted"** | |

### 9.2 Break-glass recovery & SSO enforcement (throwaway tenant)

| ID | Steps | Expected | Result |
|---|---|---|---|
| ID-10 | As admin, generate a **break-glass recovery code** | Toast **"Break-glass recovery code generated"**; code shown **once**, with an expiry time. Copy it | |
| ID-11 | Turn on **Enforce SSO** for the provider. Log out and log in with email + password | Refused with: *"SSO is enforced for your organization. Sign in with Enterprise SSO or use a break-glass recovery code."* | |
| ID-12 | On Login → Enterprise SSO → recovery option, enter the admin email + the recovery code | Logged in successfully | |
| ID-13 | Log out and try the **same code** again | Refused: *"Invalid, expired, or already used recovery code"* | |
| ID-14 | As a **non-admin** member, try to redeem a code | Refused: recovery is for active tenant administrators only | |
| ID-15 | Turn **Enforce SSO** off; log in with a password | Works again | |

### 9.3 SCIM provisioning & offboarding

| ID | Steps | Expected | Result |
|---|---|---|---|
| ID-16 | Under **SCIM Provisioning Tokens**, enter a label "Okta Production SCIM" and generate | Toast **"SCIM bearer token generated"**; full token shown **once** (starts with `scim_`). Give it to the helper | |
| ID-17 | Generate with an empty label | Toast **"Enter a SCIM token name"** | |
| ID-18 | 🛠 Helper creates user `new.hire@acme.com` via SCIM (A.6a) | The user appears under **Tenant Members** | |
| ID-19 | 🛠 Helper calls SCIM with a wrong token (A.6d) | Refused (401); nothing created | |
| ID-20 | Give A2 a scheduled report (Section 4) and a KPI alert rule. Then 🛠 the helper deactivates A2 via SCIM (A.6b) | A2 shows inactive. A2's open browser session is signed out on the next click. A2's scheduled reports and active alerts show **paused** | |
| ID-21 | Try to log in as A2 | Refused: *"User account is inactive or disabled"* | |
| ID-22 | **Transfer Schedule Ownership**: enter A2's paused schedule ID, pick A1 as **New Owner** | Toast **"Schedule ownership transferred"** | |
| ID-23 | Leave Schedule ID empty and transfer | Toast **"Schedule ID and new owner are required"** | |
| ID-24 | Under **Tenant Members & Active Sessions**, **Revoke sessions** for an active member who is logged in elsewhere | Toast **"All active sessions revoked (token vN)"**; that member's other browser is signed out on the next action | |
| ID-25 | **Revoke** the SCIM token, then 🛠 the helper retries A.6a | Toast **"SCIM token revoked"**; the helper's call now fails with 401 | |
| ID-26 | 🛠 Using a Tenant A SCIM token, the helper tries to read a Tenant B user ID (A.6c) | Not found (404); tenants are isolated | |

### 9.4 Audit log

| ID | Steps | Expected | Result |
|---|---|---|---|
| ID-27 | Open the audit log | Shows recent events: logins, failed logins, SSO-blocked logins, recovery redeemed, SCIM changes, session revokes, invites, role changes | |
| ID-28 | Search for `oidc` in **"Search actor, target, details..."** | Only OIDC-related entries | |
| ID-29 | Filter by **Action**, **Target Type**, **From Date / To Date** | Results match the filters | |
| ID-30 | Export **CSV**, then **JSON** | Toast **"Exported audit logs as CSV/JSON"**; files download and open | |
| ID-31 | Open the exports and search for: the test password, `scim_`, `Hunter2`, chat message text | None of these secrets appear | |
| ID-32 | Prune with retention `3` days | Toast **"Retention days must be between 7 and 3650"** | |
| ID-33 | As **A2** (non-admin), open Identity & Audit | Access denied or admin-only sections hidden; API calls return 403 | |
| ID-34 | As **B1** | Tenant A's providers, tokens, members, and audit entries are not visible | |

### 9.5 CI fix (PR #29)

| ID | Steps | Expected | Result |
|---|---|---|---|
| CI-01 | 🛠 On GitHub → Actions, open the latest `main` run of `ci-cd.yml` | Green. The Render deploy step is **skipped** (not failed) when `RENDER_DEPLOY_HOOK_URL` isn't set | |

---

## 10. Cross-Cutting & Regression Checks

| ID | Steps | Expected | Result |
|---|---|---|---|
| X-01 | Click every new sidebar link: **Evidence Explorer, Saved Analyses, Feedback & Eval, KPI Alerts, Governed Joins, Schema Monitoring, Identity & Audit** | Each page opens; the right link is highlighted; no blank screen or red toast | |
| X-02 | Refresh the browser (F5) on each of those pages | Page reloads on the same screen; you stay logged in | |
| X-03 | Log out, then paste `/dashboard/alerts` into the address bar | Redirected to Login | |
| X-04 | Narrow the window to phone width on 2–3 new pages | Layout stays usable; nothing cut off without a way to scroll | |
| X-05 | Switch dark mode on (if available) and open the new pages | Text is readable; status badges have contrast | |
| X-06 | **Smoke:** Login, Databases (connect + preview), AI Assistant (ask a SQL question), Knowledge Base, Chatbot Widget, API Keys | All still work as before | |
| X-07 | 🛠 Helper runs the automated suites (A.7) | All pass; record counts | |

---

## 11. Sign-Off

| Section | Tester | Date | Pass | Fail | Blocked | Notes |
|---|---|---|---|---|---|---|
| 3 Evidence Explorer | | | | | | |
| 4 Saved Analyses | | | | | | |
| 5 Feedback & Eval | | | | | | |
| 6 KPI Alerts | | | | | | |
| 7 Governed Joins | | | | | | |
| 8 Schema Monitoring | | | | | | |
| 9 Enterprise Identity | | | | | | |
| 10 Cross-cutting | | | | | | |

**Release decision:** ☐ Ship ☐ Ship with known issues ☐ Hold — Signed: ________

---

## 12. Bug Log

| Bug # | Test ID | What I did | What I expected | What happened | Screenshot | Severity (Blocker / Major / Minor) |
|---|---|---|---|---|---|---|
| | | | | | | |

---

## Appendix A — Technical Helper Commands

Set these first:

```bash
API=http://localhost:8000
TOKEN=$(curl -s -X POST $API/api/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@dataspeak.ai","password":"AdminPassword123!"}' | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"
CONN_ID=<tenant A connection id>
```

(Alternatively, copy the token from the browser: DevTools → Application → Local Storage → `token`.)

### A.3 Create feedback (for FB-01/FB-02/FB-06)

```bash
# Find an assistant message ID
curl -s -H "$AUTH" "$API/api/evidence" | jq '.items[0:5][] | {message_id, query}'
MSG_ID=<id>
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' $API/api/feedback -d "{
  \"message_id\": $MSG_ID, \"category\": \"wrong_calculation\",
  \"comment\": \"Total is off. password=Hunter2, contact jane@acme.com\",
  \"user_correction\": \"Should be 12,400\" }" | jq
```

### A.4 Evaluate alert rules (AL-04 … AL-11)

```bash
RULE=<rule id>
# a) preview, would trigger
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/alerts/rules/$RULE/evaluate?preview=true" -d '{"observed_value": 75}' | jq
# b) real evaluation (repeat with 75, 30, 90)
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/alerts/rules/$RULE/evaluate" -d '{"observed_value": 75}' | jq
# c) unhealthy source
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/alerts/rules/$RULE/evaluate" -d '{"source_healthy": false, "source_error": "timeout"}' | jq
# d) anomaly, insufficient data
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/alerts/rules/$ANOMALY_RULE/evaluate" -d '{"series": [100, 102, 98]}' | jq
# e) anomaly with spike + contributors
curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/alerts/rules/$ANOMALY_RULE/evaluate" -d '{
  "series": [100,101,99,102,100,98,101,100,102,99,101,100,98,101,100,99,102,100,101,99,100,250],
  "segment_breakdown": [
    {"segment":"North","current_value":180,"baseline_value":40},
    {"segment":"South","current_value":40,"baseline_value":35},
    {"segment":"West","current_value":30,"baseline_value":25}]}' | jq
```

### A.5 Schema monitoring scans (SM-02 … SM-05)

```bash
scan () { curl -s -X POST -H "$AUTH" -H 'Content-Type: application/json' \
  "$API/api/monitoring/databases/$CONN_ID/scan" -d "$1" | jq; }

# a) baseline
scan '{"tables_json":{"customers":{"columns":[{"name":"id","type":"INTEGER","nullable":false},{"name":"email","type":"VARCHAR","nullable":true}],"fks":[]}},
       "profile_json":{"customers":{"null_rates":{"email":0.01},"freshness_age_hours":1}}}'
# b) column added (info)
scan '{"tables_json":{"customers":{"columns":[{"name":"id","type":"INTEGER","nullable":false},{"name":"email","type":"VARCHAR","nullable":true},{"name":"phone","type":"VARCHAR","nullable":true}],"fks":[]}},
       "profile_json":{"customers":{"null_rates":{"email":0.01},"freshness_age_hours":1}}}'
# c) column removed (breaking)
scan '{"tables_json":{"customers":{"columns":[{"name":"id","type":"INTEGER","nullable":false},{"name":"phone","type":"VARCHAR","nullable":true}],"fks":[]}},
       "profile_json":{"customers":{"null_rates":{},"freshness_age_hours":1}}}'
# d) null spike + freshness gap (warning)
scan '{"tables_json":{"customers":{"columns":[{"name":"id","type":"INTEGER","nullable":false},{"name":"phone","type":"VARCHAR","nullable":true}],"fks":[]}},
       "profile_json":{"customers":{"null_rates":{"phone":0.65},"freshness_age_hours":48}}}'
# e) list snapshots
curl -s -H "$AUTH" "$API/api/monitoring/databases/$CONN_ID/snapshots" | jq
```

### A.6 SCIM (ID-18 … ID-26)

```bash
SCIM=<token from ID-16>
# a) create user
curl -s -X POST -H "Authorization: Bearer $SCIM" -H 'Content-Type: application/scim+json' \
  $API/api/scim/v2/Users -d '{
  "schemas":["urn:ietf:params:scim:schemas:core:2.0:User"],
  "userName":"new.hire@acme.com","externalId":"okta-001","active":true,
  "name":{"givenName":"New","familyName":"Hire"},
  "emails":[{"value":"new.hire@acme.com","primary":true}]}' | jq
# b) deactivate A2
A2_ID=<user id>
curl -s -X PATCH -H "Authorization: Bearer $SCIM" -H 'Content-Type: application/scim+json' \
  $API/api/scim/v2/Users/$A2_ID -d '{
  "schemas":["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
  "Operations":[{"op":"replace","value":{"active":false}}]}' | jq
# c) cross-tenant read (expect 404)
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $SCIM" $API/api/scim/v2/Users/<tenant B user id>
# d) bad token (expect 401)
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer scim_wrong" $API/api/scim/v2/Users
```

### A.7 Automated suites (X-07)

```bash
python -m pytest tests/test_evidence_explorer.py tests/test_saved_analyses.py \
  tests/test_feedback_evaluation.py tests/test_kpi_alerts.py tests/test_governed_joins.py \
  tests/test_schema_quality_monitoring.py tests/test_enterprise_identity.py -v
npm test && npm run build && npm run build:widget
```

### A.8 Role / tenant isolation spot checks (supports *-B1 and *-A2 rows)

```bash
# Log in as B1 → TOKEN_B; each call should return an empty list or 404 for Tenant A IDs
for p in alerts/rules analyses feedback "joins?connection_id=$CONN_ID" monitoring/events audit-logs; do
  echo "$p: $(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $TOKEN_B" "$API/api/$p")"
done
curl -s -H "Authorization: Bearer $TOKEN_B" "$API/api/analyses/<tenant A analysis id>" -o /dev/null -w '%{http_code}\n'  # expect 404
```

---

## 11. PR #31 — Stripe Billing, Plan Catalog & Tenant Budgets (`/dashboard/billing`)

| ID | Step | Expected | Result |
|---|---|---|---|
| **BL-01** | Open **Billing** (`/dashboard/billing`) as **A1** (Admin). | Page renders current plan (`free` or tenant plan), plan catalog (`Starter`, `Pro`, `Enterprise`), usage/budget summary, and invoices list with no blank screen or console errors. | ✅ |
| **BL-02** | Click **Upgrade / Checkout** on a paid plan when `STRIPE_SECRET_KEY` is unconfigured. | `billing_service.py` falls back to `mode: "test"` simulated checkout (`cs_test_...`) and returns `200` without crashing; UI handles response cleanly. | ✅ |
| **BL-03** | Configure **Monthly Budget** (e.g. `$10.00`, warning `80%`, hard-limit action `alert_only` or `block`) and save. | Success toast appears; reloading `/dashboard/billing` persists the saved budget policy (`GET /api/billing/budget`). | ✅ |
| **BL-04** | Log in as **A2** (non-admin) and open `/dashboard/billing` or call `PUT /api/billing/budget`. | Non-admin cannot mutate billing/budget settings (`403 Forbidden` on admin-only endpoints). | ✅ |
| **BL-05** | 🛠 Run local signed-webhook simulation (Appendix A.9) for `checkout.session.completed` and `invoice.paid`. | `GET /api/billing/overview` reflects upgraded `plan_tier` (`pro`), `status: active`, and duplicate `event_id` returns `duplicate`. | ✅ |

---

## 12. PR #34 — Structured Conversational Follow-ups (`/dashboard/chat`)

| ID | Step | Expected | Result |
|---|---|---|---|
| **CF-01** | Open **AI Assistant** (`/dashboard/chat`) as **A1**, select a connected database, and ask an initial analytical question (e.g. `"Show total revenue by status"`). | Assistant responds; conversation is created and structured context state can be initialized (`POST /api/chat`). | ✅ |
| **CF-02** | Update or apply structured follow-up context (`PATCH /api/conversations/{id}/context` or follow-up turn). | Assistant/API preserves prior dataset/metric/dimension context across turns. | ✅ |
| **CF-03** | Reload the browser page and reopen the same conversation. | Prior messages and structured context state remain intact (`GET /api/conversations/{id}` returns `context_state`). | ✅ |
| **CF-04** | Clear/reset structured context (`DELETE /api/conversations/{id}/context`) and ask an unrelated question. | Context resets cleanly (`context_state: null`); subsequent query does not carry stale filters from the previous topic. | ✅ |

### A.9 Local Signed-Webhook Simulation (BL-05)

```bash
# Compute HMAC-SHA256 Stripe-Signature header using STRIPE_WEBHOOK_SECRET and POST checkout.session.completed + invoice.paid to /api/billing/webhooks/stripe
python -c "
import hmac, hashlib, json, time, urllib.request, os
secret = os.getenv('STRIPE_WEBHOOK_SECRET', 'whsec_test_local')
ts = int(time.time())
for evt_id, evt_type, obj in [
  ('evt_manual_qa_1', 'checkout.session.completed', {'customer': 'cus_qa_1', 'subscription': 'sub_qa_1', 'metadata': {'tenant_id': '1', 'plan_tier': 'pro'}}),
  ('evt_manual_qa_2', 'invoice.paid', {'id': 'in_qa_1', 'customer': 'cus_qa_1', 'subscription': 'sub_qa_1', 'amount_due': 4900, 'amount_paid': 4900, 'currency': 'usd'}),
]:
  payload = json.dumps({'id': evt_id, 'type': evt_type, 'created': ts, 'data': {'object': obj}}).encode()
  sig = hmac.new(secret.encode(), f'{ts}.'.encode() + payload, hashlib.sha256).hexdigest()
  req = urllib.request.Request('http://localhost:8000/api/billing/webhooks/stripe', data=payload, headers={'Content-Type': 'application/json', 'Stripe-Signature': f't={ts},v1={sig}'})
  print(urllib.request.urlopen(req).read().decode())
"
```
