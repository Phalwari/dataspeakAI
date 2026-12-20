# DataSpeakAI System & AI Agent Evaluation Suite

Self-contained 5-pillar evaluation harness for NL-to-SQL, Hybrid RAG, Widget & Security Isolation, Deterministic Insights & AutoML, and Concurrency/TTFT.

## Quickstart

### 1. Deterministic CI / Offline Gate ($0, no LLM calls)
Runs SQLite/schema/guardrail checks, cross-tenant & widget isolation, Insights V2 reconciliation, AutoML leakage checks, and FAQ cache latency checks:

```bash
python -m benchmarks.run_benchmarks --mode deterministic
```

### 2. Full Live-LLM Evaluation (Azure OpenAI)
Requires Azure OpenAI credentials (`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`) in `backend/.env` or environment variables:

```bash
python -m benchmarks.run_benchmarks --mode full
```

### 3. Save & Compare Baselines
Save a baseline run and compare future runs against it:

```bash
python -m benchmarks.run_benchmarks --mode deterministic --save-baseline benchmarks/baseline.json
python -m benchmarks.run_benchmarks --mode deterministic --compare benchmarks/baseline.json
```

### 4. Run Specific Pillars
```bash
python -m benchmarks.run_benchmarks --mode deterministic --pillars 1,3,4
```

## Outputs
- `benchmarks/eval_scorecard.html` — Self-contained HTML scorecard (zero external CDN dependencies) with Traffic-Light status, 5 Pillar cards, 4 Audit Traps watchlist, Failed Cases table, and Baseline Diff table.
- `benchmarks/latest_run.json` — Machine-readable `BenchmarkReport` JSON.
- Exit code `0` on `GREEN`, `YELLOW`, or `DETERMINISTIC PASS (LLM checks skipped)`; exit code `1` on `RED`.
