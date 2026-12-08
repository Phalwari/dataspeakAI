## In one sentence

The assistant now **learns from the questions it couldn't answer**: every unanswered question is saved (with personal details removed) to a "Knowledge Gaps" list, a team member writes the answer once, and the assistant gives that answer correctly the very next time anyone asks.

---

## Why this matters

**1. Unanswered questions were lost.**
When a customer asked the website chatbot something the company's documents didn't cover, the assistant said it couldn't help, and that was the end of it. Nobody could see which questions kept failing, so the same customers kept hitting the same dead ends.

**2. Fixing a missing answer was slow and manual.**
To teach the assistant something new, someone had to write a document, upload it, wait for it to be processed, and remember to make it visible to the website chatbot. Most people never did.

**3. Customer questions can contain private information.**
People type things like "my email is jane@example.com" or a phone number into the chat. Any list of unanswered questions must never store those details.

---

## What changes for people

### For the customer's team (in the dashboard)

**A new "Knowledge Gaps" tab** in the Feedback & Evaluation Workspace:
- It lists the questions the assistant could not answer, **most-asked first**.
- Each question shows **where it was asked** (website chatbot, dashboard, or later voice), **how many times** ("asked 12 times") and **when it was last asked**.
- The same question asked in slightly different ways ("How do I reset my password?" / "how do i reset my password??") is **counted as one**.

**Answering a gap takes one step:**
1. Click a question.
2. Type the answer (you can also tidy the question wording, which becomes the FAQ heading).
3. Choose who can use it:
   - **Public — Widget & Voice:** the website chatbot (and staff) can use this answer.
   - **Internal only:** only signed-in staff can use it; **the website chatbot never sees it**.
4. Click **Add to Knowledge Base**.

The answer is added to a managed FAQ document and made searchable **straight away**: the very next person who asks gets the right answer. If a question isn't worth answering, click **Dismiss**.

Only administrators and developers can answer or dismiss gaps. Other staff can see the list but not change it.

### For website visitors
- Nothing changes in how the chatbot looks or responds.
- Over time, they simply get **more correct answers**, because the gaps their questions reveal get filled.

### For the DataSpeak team
- A deployment setting, `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED=false`, switches off the collection of new gaps without affecting any chat answers. The list and the answer buttons keep working.

---

## Safety and privacy

- **Personal details are removed before anything is saved.** Email addresses, social security numbers, card numbers and phone numbers are blanked out *before* a question is stored, counted or logged. An automated test checks every saved row for leftover personal data.
- **Internal answers never reach the public chatbot.** This is enforced in three places:
  - Internal answers go into a separate internal FAQ document that is never linked to any website chatbot.
  - Even an administrator cannot manually publish the internal FAQ to a chatbot; the system refuses.
  - A customer's own uploaded file that happens to have the same name is never mistaken for the managed FAQ.
- **Collecting a gap can never break or slow an answer.** It happens after the answer is saved, separately from the conversation, and any failure is silently skipped.
- **Safety refusals are not treated as gaps.** When the assistant refuses an unsafe request (for example, someone trying to extract private data), that is not counted as a missing answer.
- **Each organization only sees its own gaps.** Trying to open another organization's gap behaves as if it doesn't exist.
- **No database changes.** The storage for this feature was already added in an earlier phase, so there is nothing to migrate.

---

## Testing

- **26 new backend tests**, all passing. They cover:
  - personal details removed and repeated questions counted once;
  - organizations kept apart;
  - unanswered chatbot and dashboard questions are collected, while good answers and safety refusals are not;
  - the "off" switch;
  - who may answer or dismiss;
  - answers added to one FAQ document and made searchable;
  - **the full loop**: a chatbot question containing an email address is unanswered, saved with the email removed, asked again (count goes to 2), answered as Public, and then **found on the very next chatbot question**;
  - an Internal answer can be found from the dashboard but **never** from the chatbot;
  - the fixes below.
- **9 new screen tests** click through the Knowledge Gaps tab: the list, the disabled button until an answer is typed, the exact request sent, dismissing, and hidden buttons for staff without permission. All **106** screen tests in the app pass.
- **Related existing test suites** (chatbot security, safety refusals, chatbot document publishing, FE-1 admin console): **142 passed**.
- **Full backend test suite** (run before the review fixes below): **1,189 passed, 9 skipped, 4 failed**. None of the failures is caused by this change:
  - One is the long-known failure on the developer's computer, caused by a local configuration file. It fails the same way on `main`.
  - Three only fail when the suite is run from the `backend/` folder; they pass when run from the project root, as they are meant to be.
  - After the review fixes, the 26 new tests and the related suites above were run again and all pass.
- **Visual check:** the new tab was opened in a real browser in **light and dark mode**; everything is readable. Screenshots are in `.agents/fe2-visual-check/`.
- The production build passes.

### Problems found and fixed during review
While reviewing this work we found and fixed four problems before they could reach anyone:
- A customer-uploaded file with the same name as the internal FAQ could have received internal answers (and that file is visible to the chatbot). **Fixed**: the managed FAQ is now recognized by the gaps answered into it, never by its name.
- An administrator could have manually published the internal FAQ to a chatbot. **Fixed**: the system now refuses.
- Two people answering the same question at the same moment could have added it twice. **Fixed**: answers are now handled one at a time per organization.
- A newly created website chatbot didn't receive the public answers already written. **Fixed**: new chatbots get them automatically.

---

## Also in this PR (planning only, no code)

The task list (`todo.md`) now contains the full plan for the **next phase, FE-3: connecting Shopify stores**. Nothing in FE-3 is built yet.

**What FE-3 will do, in plain terms:**
1. **Connect a Shopify store** in a few clicks, either by signing in to Shopify or by pasting a store access key.
2. **Copy the store's data** (orders, products, customers, stock) into a private database that belongs only to that organization, and keep it up to date automatically when Shopify reports changes.
3. **Instant reports**: the usual store numbers (total revenue, number of orders, average order value, active customers) and the ability to ask questions about sales in plain English.
4. **"Where's my order?" in the website chatbot**: a customer can check an order's status, but **only** if they also give the email or the last 4 digits of the phone number on that order. After 3 wrong attempts, lookups are locked for a while, so nobody can guess their way through other people's orders. Answers never reveal names, addresses or contact details.

While planning, we checked the plan against the current code and corrected several details. The most important: the lockout must also count by device and by order number, because a visitor can simply start a new chat session to reset a per-session counter.

---

## What's needed to switch it on in production

1. **Nothing to migrate.** Deploy as usual.
2. Collecting gaps is **on by default**. To stop collecting new ones, set `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED=false`.
3. Answering a gap makes the person who clicks wait a few seconds while the answer is indexed. This is deliberate, so that the very next question finds the answer.

## Note for reviewers: `trail check`

`trail check` flags 6 items. All are false word matches on **planning text**: the CHANGELOG line and the FE-3 block in `todo.md`, which mention widget keys, test order, API base URLs and the backend. None is a real conflict:
- `CHANGELOG.md:21` (×3): matched learnings about the Mongo query generator's `allowed_tables`, test-ordering/logging in Alembic `env.py`, and Vercel `VITE_API_BASE_URL` secrets. This PR touches none of those.
- `todo.md:138`, `:144`, `:146`: the FE-3 plan text matched learnings about the PostgreSQL driver and Vercel variables. FE-3 is planning only; no dependency or deployment setting changes.

## Known limitations (not changed here)

- The "asked by a human agent" reason (`escalated_to_human`) is reserved but not collected yet, because there is no hand-off-to-a-human feature yet (planned for Phase FE-4).
- When answering a Public gap, the public FAQ is linked to **every** enabled website chatbot again, including one where an administrator had unpublished it.

---

<details>
<summary>Technical details for reviewers</summary>

- **Service** `backend/services/knowledge_gap_service.py`:
  - `capture_knowledge_gap()` → `mask_pii_text()` first, then normalise (lowercase, strip punctuation, collapse whitespace) and `sha256`. Upserts on the existing unique `(tenant_id, normalized_hash)` with a `begin_nested()` savepoint and an IntegrityError retry-as-increment. A `resolved` row reopens; a `dismissed` row stays dismissed. It never raises and logs only the exception class.
  - `should_capture(abstained, grounding_status, had_rag_evidence)`: `abstained`, or `unsupported`/`unverified` with RAG evidence; it skips `supported`, `partially_supported`, `no_claims` and SQL-only answers. Gated by `KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED`.
  - `schedule_gap_capture()` dispatches through `BackgroundTasks`, the running loop's executor (streams), or inline. The capture session is bound to the request engine (`bind=db.get_bind()`).
  - `resolve_gap_to_kb()` runs under a per-tenant lock (`get_tenant_generation_lock` + `ProcessTenantLock`) and re-checks `gap.status`. It appends `## <question>` + the answer to `Verified_Support_FAQ.md` / `Verified_Internal_FAQ.md`, which are created directly and never via `upload_document`. It stores through `storage_service.store_file`, syncs `WidgetKeyDocument` (public: every enabled key; internal: none), and resolves the gap in the same commit. It then runs `process_document()` synchronously on the request session, then `llm_cache.bump_tenant_doc_epoch()`. `curated_answer` stores a `mask_pii_text` copy; the FAQ keeps the staff text.
  - `managed_faq_document()` identifies a managed FAQ by name **and** a `KnowledgeGap.resolved_document_id` reference.
- **Hooks**: `routers/chat.py` (sync, stream `on_stream_complete`, hybrid stream) and `routers/widget.py` (sync, stream). Each runs after the assistant `Message` commit and uses the main `trace_builder` (guardrail refusals use a separate trace).
- **Router** `backend/routers/knowledge_gaps.py` (`/api/knowledge-gaps`):
  - `GET` (filters `status`/`source_channel`/`visibility`, `limit` 1–200, `offset`).
  - `POST /{id}/dismiss`, `PATCH /{id}/visibility`, `POST /{id}/resolve`, all behind `require_source_manager`.
  - A cross-tenant id returns `404`, a non-open gap `409`, a blank answer `422`.
- **`routers/api_keys.py`**: `create_widget_key` binds the managed public FAQ; `assign_widget_key_documents` rejects the managed internal FAQ with `400`.
- **Schemas**: `KnowledgeGapListResponse`, `KnowledgeGapResolveRequest`, `KnowledgeGapVisibilityUpdate`, `KnowledgeGapResolveResponse`.
- **Frontend**:
  - `src/app/pages/dashboard/knowledgeGaps.ts` holds the pure helpers. `buildResolveRequest()` returns `null` for invalid input, and `formatLastSeen()` treats naive timestamps as UTC.
  - The panel is `components/KnowledgeGapsPanel.tsx`, the 4th tab in `FeedbackWorkspacePage.tsx`. The active tab gains `dark:text-indigo-300`.
- **Tests**: `tests/test_fe2_knowledge_gap_loop.py` (26; `-k capture|hook|api|resolve|e2e|privacy`), `src/app/pages/dashboard/KnowledgeGapsPanel.test.tsx` (9).
- **Docs**: AGENTS.md §4.14 (FE-2 contract) and the router count (28); `todo.md` archives FE-2 (7/7) and maps FE-3 (11 tasks); CHANGELOG.
- **Learnings**: `.trail/learnings/2026-12-08-managed-faq-documents-are-found-through-waliurehman.md` replaces the earlier note in the same folder, which is kept as the record.
</details>

🤖 Generated with [Claude Code](https://claude.com/claude-code)
