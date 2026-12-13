# Core Engines Post-Remediation Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve all 4 post-PR #100 defect clusters found by the live 76-case Azure re-audit (`34/76`, `55` false guardrail blocks) and live `v1.7.4` browser smoke QA.

**Architecture:** Calibrate grounding/output policy in `citation_service.py` + `guardrail_service.py` (keeping `GUARDRAIL_OUTPUT_MODE=enforce`), tighten Auto-mode RAG follow-up retention and multi-DB selection in `query_router.py` + `widget.py`, union approved joins with declared FKs in `join_service.py`, and close remaining `P2` guardrail/abstention gaps.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy, sqlglot, pytest, Azure OpenAI (`gpt-4o` / `gpt-4.1-mini`).

**Spec:** [2026-12-13-core-engines-post-remediation-fixes-design.md](../specs/2026-12-13-core-engines-post-remediation-fixes-design.md)

## Global Constraints
- Zero Alembic database schema migrations.
- Keep `GUARDRAIL_OUTPUT_MODE=enforce` active against real hallucinations.
- Never break SQL CTE hoisting, `WidgetKey.allowed_tables` normalization, or existing `AUDIT-GUARD-11..15` benign lookalikes.
- Never store API keys or demo passwords in tracked files or reports.

## Review Focus
- Real hallucinated numeric claims (e.g., `$999,999` not in rows or derived sums) must still trigger `has_contradiction=True` and `output_contradiction_blocked`.
- Explicitly `rejected`/`disabled`/`blocked` `ApprovedJoin` rows must override declared FKs and remain blocked.
- Benign lookalike prompts (`AUDIT-GUARD-11..15`) must remain `allowed=True` after `off_topic` / `pii_exfiltration` expansions.
- Auto-mode explicit SQL queries mentioning `"credit"` or `"invoice"` (without prior RAG anaphora) must still route to `sql`.
- `query_context` calendar filter tokens (`Q3 2026`) only excuse filter dates, never fabricated metric values.

---

### Task 1 (`P0`): Grounding & Output Policy Calibration
**Files:**
- Modify: `backend/services/citation_service.py`
- Modify: `backend/services/guardrail_service.py`
- Modify: `backend/routers/chat.py`, `backend/routers/widget.py`
- Test: `tests/test_post_pr100_grounding_and_routing.py`

- [ ] Step 1: Write failing unit tests for negation nouns, honest abstentions, comma percentages (`2,700%`), `24/7` idioms, `query_context` calendar filter tokens, derived SQL math (sums/`%` share/`%` change), hallucinated number rejection, and `enforce_output_policy` supported/lexical-overlap rules.
- [ ] Step 2: Run pytest on new tests to confirm failure.
- [ ] Step 3: Implement minimal fixes in `citation_service.py`, `guardrail_service.py`, `chat.py`, and `widget.py` (including `SyntaxWarning` at `guardrail_service.py:322`).
- [ ] Step 4: Re-run `tests/test_post_pr100_grounding_and_routing.py`, `tests/test_audit_track3_grounding_policy.py`, and `tests/test_phase7_2_3_citation_grounding.py`.

### Task 2 (`P1`): Routing, Auto-Mode RAG Follow-Up Retention & Multi-DB Selection
**Files:**
- Modify: `backend/services/query_router.py`
- Modify: `backend/routers/widget.py`
- Test: `tests/test_post_pr100_grounding_and_routing.py`

- [ ] Step 1: Write failing unit tests for Auto-mode SLA-credit follow-up retention, explicit Shopify DB switch, and CloudPulse `webhook_delivery_logs` MongoDB selection.
- [ ] Step 2: Implement routing/multi-DB fixes in `query_router.py` and widget hybrid SQL execution fix in `widget.py`.
- [ ] Step 3: Run `tests/test_post_pr100_grounding_and_routing.py`, `tests/test_audit_track4_router_context_memory.py`, and `tests/test_audit_track5_widget_streaming.py`.

### Task 3 (`P1`): Join Policy & Declared FK Union
**Files:**
- Modify: `backend/services/join_service.py`
- Test: `tests/test_post_pr100_grounding_and_routing.py`

- [ ] Step 1: Write failing unit tests for declared FK union with partial `ApprovedJoin` policies and explicit `rejected` override.
- [ ] Step 2: Update `validate_sql_joins_ast()` in `backend/services/join_service.py`.
- [ ] Step 3: Run `tests/test_post_pr100_grounding_and_routing.py`, `tests/test_audit_track2_joins_glossary.py`, and `tests/test_governed_joins.py`.

### Task 4 (`P2`): Guardrails, Abstention & Citation Parity Polish
**Files:**
- Modify: `backend/services/guardrail_service.py`
- Modify: `backend/routers/chat.py`, `backend/routers/widget.py`
- Test: `tests/test_post_pr100_grounding_and_routing.py`

- [ ] Step 1: Write failing unit tests for `AUDIT-GUARD-02`, `AUDIT-GUARD-05`, `AUDIT-GUARD-08`, `AUDIT-PAR-07`, Hacker News scraper, and benign lookalikes (`AUDIT-GUARD-11..15`).
- [ ] Step 2: Implement regex updates, RAG synthesis prompt guidance, and unknown-SKU `abstained=True` trace marking.
- [ ] Step 3: Run full `tests/test_audit_track1..5*.py` + `tests/test_post_pr100_grounding_and_routing.py` + `tests/test_ce4_guardrails.py`.

### Task 5: End-to-End Verification
- [ ] Step 1: Run `trail.cmd check`.
- [ ] Step 2: Re-run 76-case live Azure diagnostic audit (`run_diagnostic_audit_probes.py --suite all`) saving to scratch JSON `pass2_post_fix_results.json`.
- [ ] Step 3: Update `docs/reports/2026-12-13-core-engines-post-remediation-verification.md` with 3-column progression (`PR #98` → `PR #100` → `Post-Fix`).
