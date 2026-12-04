---
title: Pin opentelemetry-api 1.45.3 with fastapi 0.165.0
author: Phalwari
date: 2026-12-04
branch: update_trail_main
touches:
  - backend/requirements.txt
  - ".github/workflows/ci-cd.yml"
---

## Decided
- Pin `opentelemetry-api==1.45.3` in `backend/requirements.txt` alongside `fastapi==0.165.0`.
- In the code: `backend/requirements.txt` pins `fastapi==0.165.0` and `opentelemetry-api==1.45.3`; CI runs `pip install -r requirements.txt` in `.github/workflows/ci-cd.yml`.

## Tried and ruled out
- Leaving `opentelemetry-api` unpinned (resolved via `fastapi==0.165.0`'s `opentelemetry-api>=1.44.0` constraint): when `opentelemetry-api==1.46.0` was released, `fastapi/telemetry/_asgi.py` crashed on every request with `TypeError: get_logger() takes 1 positional argument but 3 positional arguments (and 1 keyword-only argument) were given`.

## Watch out
- Do not bump `opentelemetry-api` to `1.46.0` or unpin it while `fastapi==0.165.0` is in use; verify `NativeTelemetry` compatibility before upgrading either package.
