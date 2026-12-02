# NR-5.1-B: Governed Cross-Table Analysis — Design

**Date:** 2026-12-02
**Status:** Proposed
**Scope:** Sprint `NR-5.1-B` (`NR-5.1-B-T01` through `NR-5.1-B-T07`)

## Problem
Currently, `MetricExecutor` (`backend/services/metric_executor.py`) and `RatioMetricRecipe` (`backend/services/metric_recipes.py`) reject any cross-table metric or dimension (`dim_table != target_table` or `numerator_table != denominator_table`). Meanwhile, `TableRelationship` (`backend/models.py`) stores catalog foreign keys (`kind="foreign_key"`) and inferred links (`kind="inferred"`), but there is no governed join graph, fan-out protection, or cross-table recipe execution.

## Chosen Approach
Build a **governed join graph + fan-out-safe cross-table executor** backed by `TableRelationship` and `MetricExecutor`, with API-level join governance (review/approve/reject inferred joins) and explainable path selection:

1. **Approved Join Graph (`NR-5.1-B-T01`, `T02`):**
   - New `ApprovedJoin` model (Alembic migration `017_governed_joins.py`) linked to `DatabaseConnection` / `DatabaseSchema` with `source_table`, `source_columns` (JSON, supports composite keys), `target_table`, `target_columns`, `cardinality` (`many_to_one`, `one_to_many`, `one_to_one`, `many_to_many`), `direction`, `source_kind` (`foreign_key` | `inferred` | `manual`), `status` (`approved` | `pending_review` | `rejected`), and `version`.
   - Catalog `foreign_key` constraints sync into `ApprovedJoin` as `approved` (with inferred cardinality from PK/unique constraints); `inferred` relationships sync as `pending_review` and **never** auto-execute.
   - `KpiDefinition` (or metric grain metadata) records `entity_grain` and `eligible_join_ids` so metrics declare which join paths are valid.

2. **Structured Recipe & Permission Validation (`NR-5.1-B-T03`, `T06`):**
   - Extend `MetricRequest` / `MetricRecipe` with an optional `join_path: list[int]` (ordered `ApprovedJoin.id`s). No raw SQL or arbitrary join expressions from LLMs.
   - Validate every table and column along `join_path` against `SchemaRegistry` and the user's table/column permissions.
   - Execute within `execute_safe_sql` / shared deadline & row-budget policy and record `join_path` + `join_versions` in query provenance.

3. **Fan-Out Detection & Safe Aggregation (`NR-5.1-B-T04`):**
   - Walk `join_path` cardinality from the metric's fact/grain table to the dimension/filter table:
     - `many_to_one` / `one_to_one` (fact → dimension): safe direct join.
     - `one_to_many` (dimension → fact): apply pre-aggregation CTE on the many-side before joining, or `COUNT(DISTINCT entity_pk)` when counting entities.
     - `many_to_many` (without a declared bridge pre-aggregation): reject deterministically with a clear error explaining the fan-out risk.

4. **Explainability & Ambiguity Handling (`NR-5.1-B-T05`):**
   - `GET /api/joins` & `POST /api/joins/{id}/review` (approve/reject) + `POST /api/joins/resolve-path` to inspect candidate paths between two tables.
   - When multiple valid `approved` paths exist between two tables and `join_path` is omitted, return a structured clarification payload listing the candidate paths rather than guessing.

5. **Regression Fixtures (`NR-5.1-B-T07`):**
   - `tests/test_governed_joins.py` covering composite keys, `orders -> order_items -> customers` revenue/customer count parity, repeated dimensions, missing FKs (inferred `pending_review` blocked), many-to-many rejection, and permission-restricted tables.
