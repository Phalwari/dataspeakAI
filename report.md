# DataSpeakAI: Production QA Report

**Date:** 2026-12-10
**Environment:** https://dataspeak-ai.vercel.app (frontend), API at `13.237.205.10.sslip.io`
**Tenant tested:** CloudPulse (`admin@cloudpulse.io`, Admin role)
**Method:** Manual end-to-end testing in a real browser (Playwright). Every page's API calls, HTTP statuses, console errors and on-screen numbers were recorded. Numbers were cross-checked against the raw data where possible.
**Out of scope (as requested):** Shopify and the base connector framework, AI Voice Agent / Voice Support.
**No code was changed.**

---

## Summary

| Severity | Count | Meaning |
|---|---|---|
| 🔴 High | 7 | Wrong numbers shown to users, or a feature that does not work |
| 🟠 Medium | 10 | Feature works but is misleading, slow or inconsistent |
| 🟡 Low | 16 | Cosmetic, copy or polish |

**Works well:** login, the Databases page (table preview on PostgreSQL and MongoDB, with PII masking `[REDACTED]`), NL-to-SQL execution, Knowledge Base search (hybrid BM25 + FAISS), Glossary, Governed Joins (multi-hop path resolution), DB Insights on PostgreSQL and MongoDB, dashboard PNG export, Saved Analyses rerun and run history, Evidence Explorer, Alerts listing, Monitoring revalidation, the chatbot widget (answers public questions and correctly refuses the private board memo), Logs, Identity & Audit, Billing, Settings tabs and AI Insights generation.

The main themes:
1. **The CSV Analytics AI summary reports wrong figures.**
2. **The grounding verifier hides correct answers.** It also appears to be running without embeddings, which in turn fills Knowledge Gaps with questions that were answered.
3. **The schema catalog looks empty.** This shows up as the ERD 502, "0 introspected tables" in AI Insights and the `source_unhealthy` alert result.
4. **Query and token counts disagree** between Overview, Usage, Logs and Billing.

---

## 🔴 High severity

### H1. CSV Analytics: the AI insights and the churn KPI show wrong numbers
**Where:** CSV Analytics → `cloudpulse_churn_telemetry_2026.csv` (API `GET /api/file-insights/ml-analysis/12`)

I recomputed the figures from the raw rows (`GET /api/files/12/data`, 400 rows):

| Shown in the app | Actual value from the data |
|---|---|
| KPI "CHURN RATE **0.1%**" | **14.25%** (57 of 400 churned) |
| "Enterprise accounts suffer a **22.0%** churn rate" | **15.5%** (22 of 142). 22 is the *count* |
| "Starter accounts show a high **20.0%** churn rate" | **15.0%** (20 of 133). 20 is the count |
| "Growth tier … lowest churn rate at **15.0%**" | **12.0%** (15 of 125). 15 is the count |
| "Enterprise … MRR risk at **$602,550**" | MRR of churned Enterprise accounts = **$101,385** |
| "**180** churned accounts with ≥1 breach vs **522** with zero" | **48** vs **9**. 180 + 522 = 702 is the *sum of SLA breaches*, not accounts |

- Churned **counts** are formatted as **percentages**. The KPI appears to show a 0–1 fraction (0.1425) as "0.1%", without multiplying by 100.
- The "Churn Rate by Plan Tier" chart plots counts (y-axis 0–24, labelled `churned`) under a "rate" title.
- **Impact:** an executive reading these recommendations gets materially wrong conclusions. This is the most serious finding.

### H2. AI Assistant: the grounding verifier withholds correct SQL results and leaves broken sentences
**Where:** AI Assistant, SQL answers

- **Question:** "What is the total amount of overdue invoices, and which 5 organizations owe the most?"
  - The SQL ran correctly and returned 5 rows: Alps Insure $52,831.15, Hooli Labs $24,000, Zenith $23,041.39, Globex $21,391.58, Delta $19,652.21.
  - The answer text said: *"Some generated statements contradicted the retrieved evidence and were withheld."* It then listed **only 3 organizations and dropped the top 2**, both correct.
  - The overall total (the first half of the question) was never answered.
- **Follow-up:** "And what is the combined total of all overdue invoices?"
  - The answer gave $265,419.29, which is correct.
  - It then ended with **"The top 3 organizations with the highest overdue amounts are:"** and nothing after it. The list was withheld, leaving a dangling sentence.
- SQL answers show *"low grounding confidence against the indexed source documents"*. The SQL result rows are apparently being verified against **document** chunks instead of the SQL result itself ("Partial Grounding 3/7 claims", "1 citation").
- **Impact:** correct database answers are hidden or truncated, and users are told they are unreliable.

### H3. Grounding runs without embeddings, which fills Knowledge Gaps with answered questions
**Where:** AI Assistant (RAG), chatbot widget, Feedback & Eval → Knowledge Gaps

- RAG answers show: *"Grounding verification is currently unverified due to embedding service unavailability."* Knowledge Base search on the same documents works, so the outage is specific to the grounding path.
- All 4 widget citations are marked ⚠️ (unverified).
- **Consequence:** Knowledge Gaps lists questions that **were answered correctly with citations** as "unanswered":
  - "What uptime does CloudPulse guarantee for Enterprise customers?" (widget; answered 99.95%)
  - "According to our refund playbook and SLA policy, how are SLA credits handled…" (dashboard; answered fully)
- The gap queue fills with false positives, and staff may "resolve" questions that never needed it.

### H4. ERD fails with HTTP 502 for the PostgreSQL connection
**Where:** Databases → `cloudpulse_billing` → View ERD (`GET /api/databases/18/erd`, also with `?refresh=true`)

- Response: `502 {"detail":"Unable to establish connection to database server…"}`. This reproduced 3 times (initial load, Retry, Refresh).
- The **same connection works** for table preview (`/api/databases/18/tables/*/data`), chat SQL and DB Insights. The ERD builds its own connection (`services/erd_service.py` → `build_erd_connection_url` + `create_erd_engine`) instead of reusing the working path. The connection host is the internal name `postgres`.
- The catalog-first lookup (D1) also missed: the non-refresh call went to live reflection, so the metadata catalog is empty for this database (see H7).

### H5. DB Insights: "Ask AI Analyst" opens a page that doesn't exist (404)
**Where:** DB Insights → any dashboard → **Ask AI Analyst**

- The button navigates to `/connections?connection_id=18&view=query`, which is not a route, and shows React Router's raw **"Unexpected Application Error! 404 Not Found"** page.
- Source: `src/app/pages/dashboard/BusinessInsightsPage.tsx:1115`. It should probably point to `/dashboard/chat` with the connection preselected.

### H6. KPI alert evaluation returns `source_unhealthy` for a healthy database
**Where:** Alerts → "Invoice Collection Rate Floor" → Evaluate (preview) → `POST /api/alerts/rules/30/evaluate?preview=true`

- Toast: **"Evaluation (preview) completed: source_unhealthy"**.
- At the same moment, Monitoring → Revalidate Connection on the same database reported **"5 healthy, 0 invalid"**, and chat and Insights queries succeeded.
- In `services/alert_service.py` (around line 196–230), any exception in the live metric query becomes `source_unhealthy`. The real error is not shown anywhere in the UI, so admins can't diagnose it. Scheduled alerts are probably failing the same way.

### H7. Schema profiling or catalog looks empty, and AI Insights reports false problems
**Where:** AI Insights (`/dashboard/ai-insights`)

After "Refresh AI Insights" (Gemini), the generated insights include:
- *"Both connected databases … show **0 introspected tables**"* (ALERT, impact 8.5). The databases have 12 and 4 tables. This agrees with the ERD catalog miss (H4), so profiling into `TableMetadata` seems not to have run, or the insight reads the wrong source.
- *"8 total documents … exactly **0 documents are marked as ready**"* (WARNING). Knowledge Base shows **8/8 Completed**, 103 embeddings. The insight probably checks a `ready` status while documents use `completed`.
- The text exposes the internal ID ("**Tenant #21**") to end users.
- The insights describe platform telemetry (query latency, document counts), not the tenant's business data, which doesn't match the page's "cross-source business intelligence" promise. "Pristine Query Execution Reliability" is categorized as **Revenue**.

---

## 🟠 Medium severity

### M1. DB Insights: the AI summary and recommendations are always unavailable
- Both databases show **"AUTO-GENERATED SUMMARY (AI UNAVAILABLE)"**.
- MongoDB's summary reads "Insufficient data to generate a reliable business summary" despite 14 metrics and 8 charts.
- "Strategic Tactical Recommendations (0) — No recommendations for this scope" on both.
- The LLM works elsewhere (chat, AI Insights), so the Insights summary call is failing or timing out.

### M2. DB Insights: filters are slow, have no loading state, apply only one at a time, and drilldown ignores them
- Each filter takes **12–18 seconds** (`/api/insights/generate/18?filter_column=…`) with **no loading indicator**; the old numbers stay on screen.
- The dropdown briefly snaps back to "All" during the load, so the filter looks like it did nothing.
- **Filters don't combine.** Choosing Region = EMEA cleared Status = OVERDUE, because the API takes a single `filter_column`/`filter_value`.
- Under a Status filter, the KPI still says **"GROSS REVENUE (ALL STATUSES)"** (it shows $265,419.29, the overdue-only value).
- With Region = EMEA active, "Inspect All Records" opens the drill-down with **"Filter: All records"**: the dashboard filter is not passed through.

### M3. DB Insights: misleading period comparisons and labels
- "Revenue: **2026-12 vs 2026-11** −9.9%" compares 10 days of December with all of November. The same happens on MongoDB ("Documents 2026-12 vs 2026-11 −60%"). Partial periods should be flagged or excluded.
- "Subscriptions by month" says **"latest period still in progress"**, but its last point is **2026-03**.
- MongoDB growth rows and chart subtitles say just **"Documents"** / "Documents by month" without naming the collection.
- MongoDB "Key Metrics (3)" totals only 3 of the 4 collections (`feature_flag_evaluations` is missing).
- Generation time: 23 s for MongoDB, 12.6 s for PostgreSQL.

### M4. Query and token counts disagree across pages

| Page | Value |
|---|---|
| Overview "Total Queries (All-time)" | 0 before testing, 4 after |
| Overview "Query Analytics (90 days)" | "1 total" before, "6 total" after. **The 90-day count is higher than the all-time count** |
| Usage (7d) "Total Queries" | 2 |
| Logs | 4 |
| Usage "Tokens Used" / measured / estimated | **0 / 0 / 0**, and the "Reconciled Usage Ledger" is empty for 2026-12 |
| Billing "Estimated / Legacy Tokens" | **1,414**; "Billable units 2 / 500" (Usage shows 0 / 500) |

- **Token metering is not recording**, even though several LLM calls ran.
- Logs list widget RAG questions with database **"Database"** and "Rows 4". Dashboard RAG chats are not logged at all (that part is known and intended).

### M5. Knowledge Base polls 3 endpoints every 5 seconds, forever
- `GET /api/documents`, `/api/keys/widget` and `/api/keys/widget/14/documents` repeat every 5 s even when "0 processing" (measured: 12 requests in 20 s).
- Source: `src/app/pages/dashboard/KnowledgeBasePage.tsx:173` (`setInterval(fetchDocuments, 5000)` with no condition). It should poll only while a document is processing.

### M6. No 404 page
- Any unknown URL (e.g. `/dashboard/does-not-exist`) shows React Router's default **"Unexpected Application Error! 404 Not Found"** with no navigation back. A catch-all route or `errorElement` is needed.

### M7. Monitoring: "Dependent Definitions" point at unrelated columns
- "SLA Breach Count" → `subscriptions.mrr`
- "Net Collected Revenue" → `sla_incidents.breached`
- "Monthly Recurring Revenue (MRR)" → `invoices.total_amount`
- "Enterprise Subscription MRR & Collection Health" → `sla_incidents.breached`
- "Q3 EU SLA Breach & Latency Root-Cause" → `invoices.total_amount`

These look shuffled, either in the seed data or in the dependency mapping. Drift alerts would flag the wrong metrics.

### M8. Saved Analyses: run "Snapshot" has no results
- Run #73 shows only metadata JSON (`analysis_id`, `generated_at`, `completeness`). The row counts (`org_count`, `invoice_count`) appear under the **`filters`** key.
- There are no metric values or rendered report, so a "Board-ready synthesis" run has nothing to read.

### M9. Chatbot widget preview iframe sandbox warning
- Chrome warns: *"An iframe which has both allow-scripts and allow-same-origin for its sandbox attribute can escape its sandboxing."*
- The preview iframe sets `sandbox="allow-scripts allow-same-origin allow-forms allow-popups"`. This is a dashboard-only preview, but the combination cancels the sandbox.

### M10. Alerts: "Preview only" is unchecked by default
- Clicking Evaluate opens a dialog where **"Preview only (do not emit alert event)"** is off. A test click therefore creates a real alert event and can send emails to recipients.

---

## 🟡 Low severity / polish

| # | Area | Issue |
|---|---|---|
| L1 | KB search | Raw placeholders **`[[TABLE_REF_014]]` … `[[TABLE_REF_017]]`** shown in chunk text |
| L2 | KB search | Match #1 for an SLA question is the Revenue Recognition doc; the SLA Policy ranks second at the same score |
| L3 | Chat | SQL table shows unrounded floats: **`52831.149999999994`** |
| L4 | Chat | "Suggested" follow-ups after an overdue-invoice question are generic (`account_managers` first 5 records) |
| L5 | Chat / widget | Suggested follow-ups appear twice: inside the answer text and again as chips |
| L6 | Widget | The same citation chip (`…Reliability_Benchmark.pdf (p. 1)`) is repeated 4 times |
| L7 | Evidence Explorer | Answers show raw Markdown (`**`, `- `) instead of rendered text; status "Unknown" doesn't match the filter option "No Claims" |
| L8 | CSV Analytics | Totals row sums averages and IDs (`AVG_LATENCY_MS` 126,438.7, `TENURE_MONTHS` 10,003) and shows `0` for text columns |
| L9 | CSV Analytics | Missing region shown as the literal text `null`; numbers like "97,610,022.0 API calls", "180.0 churned accounts" |
| L10 | CSV Analytics | "Customer Tenure Breakdown" sums tenure months per tier (0–3,800), which means nothing; it should be an average or distribution |
| L11 | Glossary | "EU SLA Breach Rate" is a **count**, not a rate, and filters `region = 'EMEA'` |
| L12 | Overview | Top Data Sources: "100% ACTIVE" alongside per-type percentages (73/9/9/9) is confusing |
| L13 | Settings → Team | The signed-in admin's own row has a **Remove** button (self-lockout risk). The invite roles (Viewer / Business Owner / Developer / Admin) don't match existing members' roles (Analyst / Member) |
| L14 | Navigation | The browser tab keeps "Settings \| DataSpeakAI" after leaving Settings |
| L15 | Copy | Chatbot page says "<32 KB" and then "under 12 KB gzipped". API Keys says "Starter: 10,000 requests/month" while Billing/Usage say 500 billable units |
| L16 | Console | `No HydrateFallback element provided to render during initial hydration` warning on every full load |

---

## Test coverage

| Feature | Result | Notes |
|---|---|---|
| Login (email/password) | ✅ Pass | |
| Overview | ⚠️ Issues | M4, L12 |
| Databases: list, stats, table preview (PG + Mongo) | ✅ Pass | PII masked in the Mongo preview |
| Databases: ERD | ❌ Fail | H4. Disabled for Mongo, as designed |
| AI Assistant: SQL | ⚠️ Issues | H2, L3, L4 |
| AI Assistant: RAG | ⚠️ Issues | Correct answer and citations; H3, L5 |
| AI Assistant: follow-up context | ✅ Pass | "Active context: DB cloudpulse_billing" carried over |
| Knowledge Base: list + hybrid search | ✅ Pass | M5, L1, L2 |
| Business Glossary | ✅ Pass | L11 |
| Governed Joins: list + path resolution | ✅ Pass | 3-hop path resolved correctly |
| DB Insights (PG + Mongo) | ⚠️ Issues | M1, M2, M3 |
| DB Insights: Export Report | ✅ Pass | PNG downloaded |
| DB Insights: Ask AI Analyst | ❌ Fail | H5 |
| CSV Analytics | ❌ Wrong data | H1, L8–L10 |
| AI Insights | ⚠️ Issues | H7 |
| Saved Analyses: rerun / runs / snapshot | ⚠️ Issues | M8 |
| Evidence Explorer | ✅ Pass | L7 |
| Feedback & Eval / Knowledge Gaps | ⚠️ Issues | H3 |
| Alerts: list + preview evaluate | ❌ Fail | H6, M10 |
| Monitoring: events, snapshots, revalidate | ⚠️ Issues | M7 |
| Chatbot Widget: config + live preview chat | ✅ Pass | Private memo correctly refused; M9, L6 |
| API Keys | ✅ Pass (view only) | |
| AI Credentials | ✅ Pass (view only) | System keys by default |
| Usage | ⚠️ Issues | M4 |
| Logs | ✅ Pass | M4 |
| Identity & Audit | ✅ Pass (view only) | |
| Billing & Budgets | ✅ Pass (view only) | M4 |
| Settings (Profile, Team, Security tabs) | ✅ Pass | L13 |
| Unknown routes | ❌ Fail | M6 |

**Not tested:** actions that change production data or settings, or send messages:
- document upload and delete (an upload is auto-bound to the public widget)
- deleting databases
- generating, rotating or revoking API and widget keys
- adding BYOK keys
- OIDC/SCIM setup
- Stripe checkout
- password change
- invites
- budget changes
- creating alert rules

**Data created during testing** (safe to delete):
- 3 chat conversations
- 2 widget messages
- 3 Knowledge Gap entries (false positives, see H3)
- Saved Analysis Run #73
- 1 preview alert evaluation run
- 1 Monitoring revalidation
- 1 AI Insights refresh

---

## Fix verification (2026-12-10, branch `fix/qa-report-2026-12-10`)

All findings are fixed in code, including **M9** (see below). Results so far are from a local copy of the CloudPulse demo tenant. Production still needs a deploy and a re-test on https://www.dataspeak.live/.

### Automated checks
| Check | Result |
|---|---|
| Backend test suite (`pytest tests`) | 1364 passed, 7 failed, 9 skipped |
| The 7 failures | 3 pass when run alone (timing under full-suite load). 4 fail the same way on untouched `main` (7156f86): Windows CRLF Caddyfile, `backend/.env` supplying `SECRET_KEY`, prod-seed Shopify schema, hybrid ReAct deadline. None are caused by this branch. |
| New regression tests (4 backend files, 5 frontend files) | All pass |
| Frontend tests (`vitest`) | 28 files, 207 passed |
| Production build (`npm run build`) | OK |
| `insights_smoke.py` | 5/5 databases pass |

### Local end-to-end (rich-seeded CloudPulse, scratch database)
| Finding | Before | After |
|---|---|---|
| H1 CSV churn KPI | 0.1% | **14.25%** (mean of `churned`) |
| H1 AI insight | "Enterprise 22.0% churn" | "Enterprise … 15.49 percent churn rate" |
| H2 overdue invoices answer | Top 2 rows withheld, dangling "…are:" | All 5 rows plus the $265,419.29 total. Nothing dangling, no float noise. |
| H4 ERD | 502 | 200, 12 tables from catalog |
| H5 Ask AI Analyst | 404 | Opens `/dashboard/chat?database_id=1&source=database` |
| H6 alert preview | `source_unhealthy` | `ok` 0.92 / `triggered` 65 / `insufficient_data` (with reason) |
| H7 AI Insights | "0 introspected tables", "0 documents ready", "Tenant #21" | None of the three appear. MongoDB is no longer called "0 tables". |
| M1 DB Insights summary | "AI unavailable", 0 recommendations | AI summary shown, 2 recommendations |
| M4 counts | 90-day count > all-time count, 0 tokens | Overview 1 = 90-day 1 = Usage 1, 4,202 tokens recorded |
| M5 Knowledge Base polling | 3 calls every 5 s | 0 calls in 15 s while idle |
| M6 unknown URL | Raw router error | 404 page (dashboard and top level) |
| M8 saved analysis rerun | Metadata only | `completeness: complete` with results or metrics (3/3) |
| M10 alert dialog | Preview off | Preview on by default |
| L13 own row Remove / roles | Remove shown, no Analyst | No Remove on own row. Roles: Viewer, Analyst, Business Owner, Developer, Admin. |
| L14 tab title | Stuck on "Settings" | Follows the page |
| L16 HydrateFallback warning | On every load | None |

### Still open
- **M9 (widget preview sandbox): fixed.** The preview iframe no longer has `allow-same-origin`. Because the frame now sends `Origin: null`, the dashboard signs in to a 30-minute preview session through `POST /api/keys/widget/{id}/preview-session`. Only key managers of the owning tenant can call it. Preview tokens work only from the `null` origin. The public handshake still rejects `Origin: null`, so the visitor origin policy (AGENTS.md §4.6) is unchanged. Covered by 6 tests in `tests/test_qa_2026_12_10_widget_preview.py`. Still to do: check in a browser on production after deploy.
- **Grounding notice:** when the model writes a sentence the rows don't support, that sentence is still withheld and the notice says so. The correct rows are always shown now. Derived figures, such as a percentage computed from rows, can't be verified against the rows and may be withheld.
- **Production:** deploy, then run `backend/scripts/remediate_qa_2026_12_10.py`. It defaults to a dry run; `--apply` and `--dismiss-gap-ids` require approval. Then repeat the table above on https://www.dataspeak.live/. Add the new domain to `CORS_ORIGINS`, `FRONTEND_URL` and the widget keys' allowed origins.
- **Billing behaviour change:** every dashboard chat now writes a query log and uses 1 billable unit. RAG chats used to be free and unlogged.
