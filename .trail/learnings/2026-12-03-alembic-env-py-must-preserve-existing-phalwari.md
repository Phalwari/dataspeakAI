---
title: Alembic env.py must preserve existing loggers and migrations must guard baseline tables
author: Phalwari
date: 2026-12-03
branch: pull_main_into_trail
touches:
  - CHANGELOG.md
  - public/widget.js
  - todo.md
  - ".superpowers/sdd/2026-12-03-track1-pr2-containers-qa-quarantine/progress.md"
  - docs/superpowers/plans/2026-12-03-track1-pr2-containers-qa-quarantine.md
  - docs/superpowers/specs/2026-12-03-track1-pr2-containers-qa-quarantine-design.md
  - backend/migrations/env.py
  - backend/models.py
---

## Decided
- Keep `disable_existing_loggers=False` on `fileConfig(config.config_file_name, ...)` in `backend/migrations/env.py` so in-process Alembic runs during pytest do not disable module-level loggers and break `caplog` assertions.
- Guard `op.create_table` and `op.create_index` in migrations `014` through `018` with `sa.inspect(bind).has_table(...)` because `001_initial_baseline` calls `models.Base.metadata.create_all(bind=bind)`.

## Tried and ruled out
- Blaming `caplog` or test ordering in `test_insights_llm_resilience.py` and `test_insights_mysql_resilience.py`: both passed in isolation and only failed after earlier tests triggered `fileConfig` without `disable_existing_loggers=False`.

## Watch out
- Any new Alembic migration adding a table already present in `backend/models.py` must check `inspector.has_table(...)` so `alembic upgrade head` from an empty DB does not fail after `001_initial_baseline`.
