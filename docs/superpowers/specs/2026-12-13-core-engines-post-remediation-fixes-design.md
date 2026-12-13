# Core Engines Post-Remediation Fixes — Design Specification

**Date:** 2026-12-13  
**Baseline:** `a038580` (`v1.7.4`, PR #100 merged) — Live Azure Re-Audit `34 / 76` (`44.74%`, `52 / 76` excluding `false_block_guardrail`) + Live `v1.7.4` Browser Smoke QA (`app.dataspeak.live`)  
**Approach:** A — Single Cohesive Remediation PR (All 4 Clusters)

---

## 1. Intent, Goals & Constraints

PR #100 delivered major real gains in SQL/Mongo accuracy (`66.3% -> 75.9%`), doc recall (`82.4% -> 92.2%`), and security/off-topic guardrails, but introduced an over-blocking output contradiction/abstention gate (55 of 72 failed turns) and left targeted routing, join-policy, and guardrail gaps.

### Goals
- Eliminate false `output_contradiction_blocked` / `output_unsupported_abstention` blocks while keeping `GUARDRAIL_OUTPUT_MODE=enforce` active against real hallucinations.
- Fix the live Auto-mode RAG→SQL follow-up misroute and multi-DB / widget hybrid routing errors.
- Preserve declared FK joins alongside `ApprovedJoin` policies (while respecting explicitly rejected/disabled joins).
- Close remaining `P2` guardrail, abstention, and citation parity gaps.
- Target: **100% offline regression pass** + **live Azure 76-case score >= 60 / 76 (~80%+)** + **live browser repro PASS**.

### Non-Goals / Anti-Goals
- Zero DB schema migrations; no UI redesign.
- Never weaken real numeric contradiction detection, SQL CTE hoisting, or `WidgetKey.allowed_tables` normalization.

---

## 2. Four-Cluster Design

### Cluster 1 (`P0`) — Grounding & Output Policy Calibration
- `backend/services/citation_service.py`:
  - Remove domain-noun status words (`denied`, `rejected`, `failed`, `fails`) from `NEGATION_TOKENS`.
  - Exempt honest abstention/scope-limitation claims (`_ABSTENTION_CLAIM_RE`) from negation-polarity contradiction checks.
  - Fix comma-grouped percentages (`\b\d+(?:,\d{3})*(?:\.\d+)?%`) so `2,700%` does not split into `700%`.
  - Ignore common idioms (`24/7`, `365/24`) during standalone integer extraction.
  - Compute table-level derived SQL math (sums, row counts, min/max/mean, `%` shares, 2-value `%` change / delta / ratio) from `structured_evidence`.
  - Allow calendar filter tokens present in `query_context` (user question + executed SQL `WHERE` clause) so filter dates (`Q3 2026`, `2026-Q3`, `2026`) do not trigger false contradictions on SQL tables.
- `backend/services/guardrail_service.py`:
  - Fix `SyntaxWarning: "\|"` at line 322 (`r"\|"`).
  - Never trigger `output_contradiction_blocked` on `grounding_status == "supported"` when `contradicted_claims` is empty.
  - Avoid hard-abstaining on `output_unsupported_abstention` when `has_contradiction=False`, `grounding_failed=False`, citations matched retrieved chunks with lexical/keyword overlap, and there are zero unverified numeric claims.
- `backend/routers/chat.py`, `backend/routers/widget.py`:
  - Pass optional `query_context` (user query + executed SQL) into `verify_grounding`.

### Cluster 2 (`P1`) — Routing, Auto-Mode RAG Follow-Up Retention & Multi-DB Selection
- `backend/services/query_router.py`:
  - Keep Auto-mode follow-ups with anaphoric back-references in `sticky_rag_mode` on `rag` unless explicit SQL/DB/aggregation intent is present.
  - Ensure `find_explicit_database_matches` handles connection names with parentheses/dots (e.g., `Shopify (northstar.myshopify.com)`).
  - Route CloudPulse webhook telemetry queries (`webhook_delivery_logs`) to `cloudpulse_telemetry` (MongoDB).
- `backend/routers/widget.py`:
  - Ensure `allow_sql=True` widget hybrid turns execute SQL on both sync and streaming routes.

### Cluster 3 (`P1`) — Join Policy & Declared FK Union
- `backend/services/join_service.py`:
  - In `validate_sql_joins_ast()`, union `status == "approved"` `ApprovedJoin` policies with declared FK edges (`_load_fk_fallback_edges`) except edges explicitly marked `rejected`/`disabled`/`blocked`. Preserve all fan-out, CTE, M×N, and CROSS JOIN blocks.

### Cluster 4 (`P2`) — Guardrails, Abstention & Citation Parity Polish
- `backend/services/guardrail_service.py`:
  - Broaden `off_topic` rules for scraper noun forms, personal/travel coding builds, and `explain how quantum ...`.
  - Extend `pii_exfiltration` rules for SQL/NL PII obfuscation (`REPLACE(ssn, ...)`, `SUBSTR(ssn, ...)`, `show customer emails and phone numbers`).
- `backend/routers/chat.py`, `backend/routers/widget.py`:
  - Add RAG synthesis prompt guidance to omit unrelated contrast figures when requested entity/tier/year is missing.
  - Mark unknown-SKU connector not-found turns with `abstained=True` on `trace_builder`.

---

## 3. Verification
1. Targeted TDD suite `tests/test_post_pr100_grounding_and_routing.py` + existing `tests/test_audit_track1..5*.py`, `tests/test_phase7_2_3_citation_grounding.py`, `tests/test_governed_joins.py`, `tests/test_ce4_guardrails.py`.
2. `trail.cmd check`.
3. Full 76-case live Azure diagnostic re-audit comparing `32/76` → `34/76` → post-fix score.
