# ADR 0001: README as Executive Showcase and Architecture Entry Point

- **Status:** Accepted
- **Date:** 2026-12-13
- **Deciders:** Repository Maintainers
- **Related Spec:** [2026-12-13-readme-and-adr-design.md](../superpowers/specs/2026-12-13-readme-and-adr-design.md)

## Summary

We will structure the root [`README.md`](../../README.md) as a concise (~300–380 line) **Executive Showcase & Architecture Hub** featuring a Mermaid system diagram, five capability pillars, dual quickstart paths, essential configuration with a collapsible advanced block, and a curated documentation map pointing into `docs/` and `.env.example`. Deep implementation details, full router listings, and complete environment variable catalogs remain in their canonical files rather than being duplicated in the root README.

## Context & Drivers

1. **Documentation drift:** Before this update, `README.md` lagged more than 155 commits behind `main`. It still cited Alembic head `022`, `26` backend routers, and legacy frontend page names (`AnalyticsPage.tsx`), while omitting major shipped systems including Insights V2, dual-channel Voice Support, the Shopify connector, BYOK AI Credentials, the standalone embeddable widget (`public/widget.js`), the Platform Operator Console, and the three standalone demo websites (`demo-sites/`).
2. **Primary audience & goal:** People landing on the GitHub repository need a clear, high-level understanding of **what DataSpeakAI is, what it does, and how its subsystems fit together** within roughly two minutes.
3. **System breadth:** DataSpeakAI now spans 31 FastAPI routers, 30 Alembic migrations (`001`–`030`), 87 SQLAlchemy ORM models, hybrid RAG (FAISS + BM25 + Cross-Encoder), multi-provider LLM failover, Celery/Redis workers, Twilio/Shopify integrations, and a React/Vite SPA plus embeddable widget bundle.
4. **Maintenance cost:** Duplicating every router, file, and environment variable in `README.md` virtually guarantees rapid drift in a fast-moving monorepo.

## Findings or Proposal (Decision)

Adopt **Approach A — Executive Showcase & Architecture Hub** for [`README.md`](../../README.md):

- **Lead with positioning and capabilities:** Badges, a two-sentence pitch, and five scannable capability pillars covering the entire shipped platform.
- **Explain the architecture visually:** A single GitHub-rendered Mermaid `flowchart LR` diagram showing clients, the FastAPI API boundary, core AI/RAG/SQL/voice engines, and the async/data layer, paired with three concise runtime flow descriptions.
- **Keep onboarding fast:** Docker Compose and local development quickstarts plus a short table of required environment variables; optional/integration variables sit inside a collapsible `<details>` block pointing to [`.env.example`](../../.env.example) and [`backend/.env.example`](../../backend/.env.example).
- **Act as a hub, not a duplicate:** Link directly to canonical docs (`AGENTS.md`, `CHANGELOG.md`, `docs/architecture/*`, `docs/database/*`, `docs/setup/*`, `docs/widget.md`, `docs/erd.md`, `docs/streaming.md`).
- **Maintain factual accuracy:** Do not include fabricated `LICENSE` badges, unverified performance claims, or unhosted demo URLs.

## Options Considered & Tradeoffs

| Option | Description | Pros | Cons | Outcome |
| :--- | :--- | :--- | :--- | :--- |
| **A — Executive Showcase & Architecture Hub** | ~300–380 lines with diagram, 5 capability pillars, quickstart, collapsible config, and `docs/` map | Hits 2-minute comprehension target; balances depth with low drift; keeps GitHub landing page scannable | Requires clicking into `docs/` or `.env.example` for exhaustive reference | **Accepted** |
| **B — Comprehensive Single-Page Reference** | ~650–800 lines inlining the full file tree, all 31 routers, and every environment variable | Fully self-contained on one page | Too dense for a 2-minute overview; duplicates `AGENTS.md` and `.env.example`; drifts rapidly | Rejected |
| **C — Minimalist Landing Page** | ~120–160 lines with brief bullets, one diagram, and links to `docs/` | Lowest maintenance burden; fastest skim | Too thin to explain *how* NL-to-SQL, Hybrid RAG, Voice, and security layers actually work | Rejected |

## Evidence vs Assumptions

**Verified evidence (from repository `a038580`):**
- `backend/routers/` contains 31 endpoint router modules (excluding `__init__.py`).
- `backend/migrations/versions/` contains 30 Alembic migrations (`001`–`030`, head `030_widget_key_appearance`).
- `docker-compose.yml` defines `postgres`, `redis`, `minio`, `minio-init`, `api`, `worker`, `mongo`, and `mariadb`.
- `.github/workflows/ci-cd.yml` (`CI/CD Pipeline`) defines `backend-ci`, `frontend-ci`, `integration-ci`, `deploy-backend`, and `deploy-frontend`.
- `package.json` defines `dev`, `build`, `build:widget`, `test`, and `typecheck`.
- No `LICENSE` file exists at the repository root, and no public live URL is configured in repo metadata.

**Assumptions:**
- Most first-time GitHub visitors (engineers, evaluators, reviewers, or contributors) prefer a scannable overview with an architecture diagram before diving into subsystem docs.
- Maintainers will continue treating `AGENTS.md`, `.env.example`, `backend/.env.example`, and `docs/` as the authoritative deep references.

## Risks or Tradeoffs

- **Diagram & count drift:** High-level counts (e.g., 31 routers, 30 migrations) and the Mermaid diagram can still go stale after major releases. *Mitigation:* Update the summary counts and diagram only at major architectural milestones or when adding a new top-level subsystem.
- **Link rot:** Moving or renaming files inside `docs/` could break links from `README.md`. *Mitigation:* Validate relative markdown links in `README.md` during doc updates and PR reviews.
- **Missing OSS/release metadata:** Because no `LICENSE` file or screenshots are currently committed, external evaluators may ask about licensing or want visual previews. *Mitigation:* Tracked in follow-up actions below.

## Follow-up Actions

- [ ] Decide on a software license and add a root `LICENSE` file (then add a license badge and section to `README.md`).
- [ ] Add product screenshots or a short demo GIF/video once public demo assets are approved.
- [ ] Update `README.md` counts and architecture diagram whenever a new top-level subsystem (e.g., new connector family or major service tier) ships.

## Recommended Next Skill

- `deployment-view-writer` — to document a dedicated production deployment topology view (`Vercel` + `AWS Lightsail` + managed DB/Redis/object storage + `Twilio`) under `docs/architecture/`.
- `runtime-view-writer` — if you want sequence-level runtime flows for NL-to-SQL, Hybrid RAG grounding, or real-time voice escalation.
