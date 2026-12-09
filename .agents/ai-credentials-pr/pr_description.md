## In one sentence

Organizations and individual team members can now **bring their own AI keys** (Gemini, Groq, OpenAI, OpenRouter and others). By default **nothing changes**: everyone keeps using the platform's keys until they choose otherwise. This PR also brings across the refreshed dashboard and landing-page design.

---

## Why this matters

**1. The "AI keys" setting existed, but couldn't really be used.**
Settings had a small section for an organization's own AI key. It was all-or-nothing: once any key was saved, it was used automatically. It also only covered part of the assistant's work. There was no way to test, pause or monitor a key, and no way for one person to use their own key.

**2. Some customers need to pay for and control their own AI usage.**
Larger customers want AI requests to run on **their own provider account**, for billing, privacy, or higher limits. Others are happy with what we provide. Both need to work side by side.

**3. The improved design lived on an old branch.**
A refreshed look for the dashboard, chat and landing page had been built on a branch that was months behind. Merging it directly would have undone a lot of later work, so it was carried over piece by piece instead.

---

## What changes for people

### Default: exactly as today
If nobody touches the new page, the assistant keeps running on the platform's keys **exactly as it does now**. Organizations that had already saved a key in the old Settings section keep using it, so nothing changes for them on upgrade either.

### A new "AI Credentials" page (sidebar → System → AI Credentials)

**"Which keys power your AI?"**
- **Organization** (administrators only): *System keys (default)* or *Our own keys*.
  - With *Our own keys*, administrators also choose whether the assistant may **fall back to system keys** if all of the organization's keys fail.
  - The existing *strict privacy* switch moves here too.
- **Just me** (every member): *Follow organization (default)* or *My own keys*. A member's personal keys are used only for **their own** requests in the dashboard.
- The website chatbot, scheduled reports and alerts have no signed-in person, so they always follow the organization's choice.

**Managing keys**
- **Add a key:** pick the provider, paste the key, give it a name. The key is **tested with the provider before it is saved**, so a typo is caught immediately. The same key can't be added twice, and there is a limit of 10 keys per provider.
- Each key shows its status: **Active**, **Paused**, **Cooling down** (the provider said "too many requests", so it rests for a minute) or **Invalid** (the provider rejected it).
- Each key has buttons to **Test again**, **Pause / Resume**, **Make default** and **Delete** (delete asks for confirmation).
- Keys are stored **encrypted**. After saving, the page only ever shows the **last four characters**.
- Personal keys are private: no one else can see them, not even an administrator.

**Usage tab**
- How many AI requests ran on **system keys vs. your own keys**, day by day.
- Per-key results: requests, failures, tokens and average speed.
- A recent activity list.
- Prompts, answers and keys are **never** recorded here, only counts and timings.

### Settings
The old AI-key section in Settings is replaced by a link to the new page, so there is one place to manage keys.

### Refreshed design (carried over from the design branch)
- A new colour theme in light and dark.
- A richer **Dashboard Overview** with a daily query chart.
- A polished **AI Assistant** screen with prompt suggestions and a collapsible history panel.
- The new **landing page**, with integration cards and product scenes.
- Small visual updates to Billing, Usage, Logs, Glossary, Insights and the Chatbot Widget page.
- Newer features already on main were kept: Knowledge Gaps, the admin console, Deep Analysis and Viewer permissions.

---

## How the assistant picks a key (simple version)

1. If **you** chose *My own keys*, use your keys first.
2. Then, if the **organization** chose *Our own keys*, use the organization's keys.
3. Otherwise use the platform's keys. They are skipped only when the organization uses its own keys **and** has turned fallback off.

Paused, invalid or cooling-down keys are skipped automatically. The default key is tried first, then the others in priority order.

---

## Safety and privacy
- Keys are encrypted at rest and never returned in full; a test scans every response to confirm this.
- Only administrators can change organization keys or the organization's choice, and those changes are written to the audit log.
- Asking for someone else's personal key, or another organization's key, returns "not found".
- The database upgrade is careful: it only adds things, and it can be undone.

---

## Checked
- New backend tests: `tests/test_ai_credentials.py`, **18/18 passing**. They cover:
  - key routing: default system, organization keys, personal keys, fallback on/off, and skipping paused, invalid and cooling-down keys;
  - permissions;
  - duplicate and limit checks;
  - the privacy scan;
  - usage logging;
  - the database upgrade.
- The existing AI routing, privacy, failover, FE-0/FE-1/FE-2 tests still pass. The upgrade path now ends at `025`, with a single head.
- Frontend: **113/113** tests passing, including 6 new ones for the AI Credentials page. `npm run build` succeeds.
- Visual check in light and dark (mocked data): AI Credentials (keys + usage), Dashboard Overview, AI Assistant and the landing page.
- Already failing on `main`, not caused by this PR:
  - `test_ce3_hybrid_react::test_sse_steps_emits_step_frames_and_persists_trace` (confirmed on an untouched copy of `main`);
  - `test_secret_key_fail_close` (depends on the local `.env`).

## Known limits
- The short background jobs that write conversation titles and summaries still use platform keys.
- Token counts for some providers are estimates.
- The old branch's built-in daily allowance was not carried over: the FE-1 usage quotas already enforce limits.

## Notes for reviewers (`trail check`)
`trail check` reports 4 items:
- Three are keyword matches in `CHANGELOG.md` and `todo.md`. Those lines mention existing test files and widget keys; they don't change that behaviour.
- The fourth is the landing-page styling (`LandingPage.css`, `components/landing/*`), which an earlier learning said had been removed. It comes back **on purpose**, because the product owner asked for the full branch design. This decision is recorded in the new learning `.trail/learnings/2026-12-09-ai-credentials-extend-tenant-llm-providers-waliurehman.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
