# Phase HP2-0 — Baseline Reproduction, Domain-Accurate Showcase Fixtures, and Migration Control (Design Doc)

**Date:** 2026-12-15  
**Baseline:** `3b7ac4a` (`v1.8.0`, Alembic head `031_ai_insights_decision_hub`)  
**Parent Pathway:** [docs/hardening_phase2_implementation_pathway.md](../../hardening_phase2_implementation_pathway.md)  
**Tracker:** [todo.md](../../../todo.md)

## Intent & Why
Establish deterministic, offline regression probes for the `HP2` baseline defects (`HP2-I01`, `HP2-I03`, `HP2-I06`/`HP2-I07`, `HP2-I12`), replace tautological/leaky demo datasets with 3 realistic business CSV showcase datasets (`HP2-I08`), and land the additive schema foundation needed by `HP2-2` (Sandbox Checkout & invoice receipts) and `HP2-4` (persisted guided walkthrough state).

## Goals & Non-Goals
- **Goals:**
  - Reproduce baseline defects in isolated, fast (`< 5s`) offline Vitest and Pytest probes prior to `HP2-1`–`HP2-5` fixes.
  - Provide 3 non-leaky business CSV showcase fixtures (`Retail Subscription Churn`, `Clinic Appointment No-Shows`, `SaaS Expansion Pipeline`) achieving realistic `0.76–0.88` AUC/$R^2$ without leakage warnings.
  - Add nullable/defaulted columns `Subscription.checkout_mode`, `Invoice.receipt_number`, and `User.walkthrough_completed_at` via an idempotent Alembic migration.
- **Non-Goals:**
  - Do not fix `HP2-I01`–`HP2-I12` application bugs in `HP2-0` (fixes belong to `HP2-1`–`HP2-5`).
  - Do not delete `tests/fixtures/covid19_healthcare_hospital_data.csv` (preserved for existing regression tests).

## Constraints & Key Decision
- **Alembic `031` Collision:** `backend/migrations/versions/031_ai_insights_decision_hub.py` was already merged on `main` (`down_revision = "030_widget_key_appearance"`). To preserve a single linear Alembic head, `HP2-0.1-B-T02` is authored as **`032_billing_sandbox_and_walkthrough.py`** (`down_revision = "031_ai_insights_decision_hub"`).

## Approaches Considered
1. **Sequential `HP2-0.1-A` probes → `HP2-0.1-B` fixtures & migration `032` (Chosen):** Cleanly separates defect reproduction from fixture curation and schema evolution while preserving `covid19_healthcare_hospital_data.csv`.
2. **Branching a second `031` migration (Rejected):** Creates dual Alembic heads and breaks `schema_preflight.py`.
3. **Replacing `covid19_healthcare_hospital_data.csv` in-place (Rejected):** Risks breaking existing AutoML regression tests.

## Deliverables
- `src/app/__tests__/hp2_chunk_probe.test.tsx` (`HP2-0.1-A-T01`)
- `tests/test_hp2_baseline_probes.py` (`HP2-0.1-A-T02`, `HP2-0.1-A-T03`, `HP2-0.1-A-T04`)
- `backend/scripts/ce_demo_data/showcase_csvs/*.csv`, `backend/scripts/ce_demo_data/README.md`, `tests/test_hp2_showcase_csvs.py` (`HP2-0.1-B-T01`)
- `backend/models.py`, `backend/migrations/versions/032_billing_sandbox_and_walkthrough.py`, `tests/test_hp2_migration_032.py` (`HP2-0.1-B-T02`)
