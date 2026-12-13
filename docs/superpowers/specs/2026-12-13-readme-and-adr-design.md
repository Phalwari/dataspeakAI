# README.md & ADR 0001 Design Spec

**Date:** 2026-12-13  
**Status:** Approved  
**Repository:** `Phalwari/dataspeakAI`

## Intent & Why

Visitors landing on the GitHub repository should be able to understand **what DataSpeakAI is, what it does, and how it works** within roughly two minutes. The previous `README.md` had drifted more than 155 commits behind `main` (still citing Alembic head `022`, `26` routers, and legacy page names) and omitted major shipped subsystems such as Insights V2, Voice Support, the Shopify connector, BYOK AI Credentials, the standalone embeddable widget, the Platform Operator Console, and the three demo websites.

## Goals

- Reflect the current shipped codebase accurately: 31 FastAPI routers, 30 Alembic migrations (`001`–`030`, head `030_widget_key_appearance`), 87 ORM models, and the full React/Vite/Widget stack.
- Explain how the system works visually via a GitHub-rendered Mermaid architecture diagram and concise runtime flow callouts.
- Provide actionable Quickstart paths (Docker Compose and local dev, including widget build) and highlight essential configuration while delegating the complete variable list to `.env.example` and `backend/.env.example`.
- Capture the documentation structure decision, tradeoffs, and maintenance rules in `docs/adr/0001-readme-as-architecture-entry-point.md`.

## Non-Goals & Anti-Goals

- Not an exhaustive API/router manual or full copy of every environment variable.
- No fabricated license claims, live demo URLs, or unverified metrics (no `LICENSE` file or public demo URL exists in the repo).
- Avoid dense prose walls that make a two-minute scan impractical.

## Constraints

- Ground every file path, count, script, service name, and environment variable in the checked-out repository (`a038580`).
- Keep all relative links pointing to files that exist on disk.
- Keep GitHub-compatible Mermaid syntax (quoted labels for special characters, no HTML tags inside node labels).

## Approaches Considered

| Approach | Shape | Tradeoffs | Decision |
| :--- | :--- | :--- | :--- |
| **A — Executive Showcase & Architecture Hub** | ~300–380 lines: badges, 5 capability pillars, Mermaid diagram, quickstart, collapsible config, CI/CD, security, `docs/` map | Best 2-minute comprehension and low drift by linking to `docs/` and `.env.example` | **Selected** |
| **B — Comprehensive Single-Page Reference** | ~650–800 lines inlining full directory tree, all 31 routers, and every env var | Self-contained, but heavy to scan and drifts quickly | Rejected |
| **C — Minimalist Landing Page** | ~120–160 lines deferring almost everything to `docs/` | Fastest to maintain, but too thin to explain *how* the platform works on the front page | Rejected |

## Approved `README.md` Structure

1. Header, Badges (`CI/CD Pipeline`, `Python 3.10+`, `FastAPI`, `React 18`, `TypeScript`, `Tailwind CSS v4`) & 2-Sentence Pitch
2. Table of Contents
3. Core Capabilities (5 scannable pillars)
4. How It Works (Mermaid Architecture Diagram + 3 concise runtime flow callouts)
5. Tech Stack (compact 4-row table)
6. Quickstart (Option 1: Docker Compose | Option 2: Local Development + Widget Build)
7. Configuration (Essential vars table + collapsible `<details>` block for optional/integration vars)
8. Repository Structure (high-level directory map)
9. Testing, CI/CD & Deployment (`pytest`, `vitest`, `tsc`, `ci-cd.yml`, Lightsail + Vercel)
10. Security & Multi-Tenancy Highlights
11. Documentation & Architecture Decisions (curated table linking into `docs/` + ADR 0001)

## Deliverables

- `README.md` (rewritten per Approach A)
- `docs/adr/0001-readme-as-architecture-entry-point.md` (ADR documenting this decision)
- `docs/superpowers/specs/2026-12-13-readme-and-adr-design.md` (this approved short spec)
