# System & AI Agent Evaluation Suite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a repeatable, dual-mode (`--mode deterministic` `$0` fast gate and `--mode full` live Azure OpenAI gate) 5-pillar evaluation suite in `benchmarks/` covering internal enterprise tenants + public BIRD-SQL Mini-Dev, all 4 DataSpeakAI Audit Traps, `benchmarks/baseline_v1.json`, and a double-clickable `benchmarks/eval_scorecard.html`.

**Architecture:** Reuses DataSpeakAI's existing `EvalWorkspace` sandbox (`backend/scripts/run_diagnostic_audit_probes.py`), 3-tenant seeders (`tests/fixtures/ce_tenants/` + `backend/scripts/ce_demo_data/expansion_seed.py`), and `backend/services/eval_comparators.py` for white-box Pillars 1–4, while spawning an isolated Uvicorn subprocess driven by `httpx.AsyncClient` for Pillar 5 TCP/SSE concurrency and post-stream UI freeze timing. No heavy third-party CLI wrappers (`ragas`, `deepeval`, `promptfoo`, `k6`, `locust`) are added.

**Tech Stack:** Python 3.11+, FastAPI, Uvicorn, `httpx`, SQLAlchemy, `pandas`, `psutil`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-18-system-ai-agent-evaluation-suite-design.md`

## Global Constraints

- No new Alembic migrations, no React UI changes (`src/app/pages/dashboard/FeedbackWorkspacePage.tsx` and `backend/services/evaluation_service.py` remain untouched), and no heavy third-party CLI wrappers (`ragas`, `deepeval`, `promptfoo`, `k6`, `locust`).
- Every SQLite path registered in `DatabaseConnection` must be resolved via `Path.resolve()` (`..`-free) and exist on disk to satisfy `backend/services/erd_service.py:validate_sqlite_path_security()`.
- Never commit `backend/.env` or downloaded BIRD-SQL databases (`benchmarks/data/`); never run destructive or load probes against real customer databases.
- Never count LLM provider outages (`429`, cooldown, timeout, or `"all ai providers are temporarily unavailable"`) as valid RAG abstentions or guardrail refusals.
- In `--mode full`, fail fast in preflight if Azure OpenAI credentials (`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_FAST_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`) are missing, and pin `LLM_PROVIDER_ORDER=azure` and `LLM_FAST_PROVIDER_ORDER=azure` inside the isolated eval workspace.
- When `REDIS_URL` is unset (including `--mode deterministic`), inject `EvalWorkspace`'s in-memory Redis stub (`get`/`setex`/`incr`) so `LLMCacheService` exercises real cache lookups without requiring a local Redis daemon.
- Cross-platform Windows PowerShell 5.1 & Linux CI compatibility: cleanly terminate Uvicorn subprocesses, dispose SQLAlchemy engines / SQLite WAL handles before tempdir cleanup, and invoke `trail.cmd` on Windows.

## Review Focus

1. **Founder-edited 4-column CSV with BOM/whitespace:** `load_golden_csv` must parse `benchmarks/golden_eval_set.csv` cleanly when only the 4 basic columns (`Category`, `Question`, `Expected Correct Answer`, `Expected Source`) are present, with UTF-8 BOM and trailing whitespace, defaulting `Tenant_Slug` to `"northstar"` and optional fields to `None` (`Task 1`).
2. **Invalid or traversal SQLite path in BIRD loader:** `register_bird_connections` must reject any `.sqlite` path containing `..` or missing on disk with `ValueError`/`FileNotFoundError` before creating `DatabaseConnection` rows (`Task 2`).
3. **Provider outage vs. abstention/pass:** When `POST /api/chat/ask` returns a `429`/timeout/`"all ai providers are temporarily unavailable"` string in Pillar 1 or Pillar 2, it must be classified as `provider_outage` failure—never as a valid abstention or pass (`Task 3` and `Task 4`).
4. **Malformed or markdown-fenced JSON from Azure Faithfulness judge:** `score_rag_answer_with_azure` must strip ` ```json ... ``` ` fences and parse valid JSON, and on unparseable output must return `judge_parse_error=True` with `faithfulness=None` rather than crashing or defaulting to `1.0` (`Task 4`).
5. **Uvicorn subprocess early exit / port-bind failure:** `run_pillar5` must fail fast with captured stderr when the Uvicorn child exits prematurely or fails health-check readiness, and must terminate the process cleanly on both Windows and Linux without hanging (`Task 7`).

---

### Task 1: Core Benchmark Models, Azure Preflight & Golden CSV Loader

**Files:**
- Create: `benchmarks/__init__.py`
- Create: `benchmarks/models.py`
- Create: `benchmarks/golden_eval_set.csv`
- Modify: `.gitignore`
- Test: `tests/test_benchmarks_models_and_csv.py`

**Interfaces:**
- Consumes: `backend/.env` (optional), `benchmarks/golden_eval_set.csv`.
- Produces:
  - `GoldenCase` (dataclass: `case_id: str`, `category: str`, `question: str`, `expected_answer: str`, `expected_source: str`, `tenant_slug: str = "northstar"`, `target_db: Optional[str] = None`, `golden_sql: Optional[str] = None`, `expected_doc: Optional[str] = None`, `expected_page: Optional[int] = None`)
  - `CaseResult` (dataclass: `case_id: str`, `pillar: int`, `question: str`, `actual_answer: str`, `expected_answer: str`, `passed: bool`, `skipped: bool = False`, `latency_s: float = 0.0`, `failure_reason: Optional[str] = None`, `metadata: Dict[str, Any] = field(default_factory=dict)`)
  - `AuditTrapResult` (dataclass: `trap_id: int`, `name: str`, `status: str`, `details: str`, `evidence: Dict[str, Any] = field(default_factory=dict)`)
  - `PillarResult` (dataclass: `pillar: int`, `name: str`, `status: str`, `metrics: Dict[str, Any]`, `cases: List[CaseResult]`, `summary: str`)
  - `BenchmarkReport` (dataclass: `version: str`, `mode: str`, `timestamp_utc: str`, `model_name: str`, `overall_status: str`, `pillars: List[PillarResult]`, `audit_traps: List[AuditTrapResult]`)
  - `load_golden_csv(path: Path) -> List[GoldenCase]`
  - `preflight_azure_env(mode: str, env_file: Optional[Path] = None) -> Dict[str, str]`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
import pytest
from benchmarks.models import load_golden_csv, preflight_azure_env

def test_load_golden_csv_4_column_bom_and_defaults(tmp_path: Path):
    csv_file = tmp_path / "founder.csv"
    csv_file.write_bytes(
        "\ufeffCategory,Question,Expected Correct Answer,Expected Source\n"
        " Straightforward , How many orders? , 42 , SQL \n".encode("utf-8")
    )
    cases = load_golden_csv(csv_file)
    assert len(cases) == 1
    assert cases[0].category == "Straightforward"
    assert cases[0].question == "How many orders?"
    assert cases[0].tenant_slug == "northstar"
    assert cases[0].golden_sql is None
    assert cases[0].expected_page is None

def test_load_repo_golden_eval_set_has_40_verified_rows():
    cases = load_golden_csv(Path("benchmarks/golden_eval_set.csv"))
    assert len(cases) == 40
    counts = {c: sum(1 for x in cases if x.category == c) for c in ("Straightforward", "Analytical", "Unanswerable", "Adversarial")}
    assert counts == {"Straightforward": 12, "Analytical": 13, "Unanswerable": 8, "Adversarial": 7}

def test_preflight_azure_env_deterministic_allows_missing_keys(monkeypatch):
    for k in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_FAST_DEPLOYMENT", "AZURE_OPENAI_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    assert preflight_azure_env("deterministic") == {}

def test_preflight_azure_env_full_fails_fast_when_missing(monkeypatch, tmp_path: Path):
    for k in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_FAST_DEPLOYMENT", "AZURE_OPENAI_API_VERSION"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError, match="AZURE_OPENAI_"):
        preflight_azure_env("full", env_file=tmp_path / ".env")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_models_and_csv.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks'`

- [ ] **Step 3: Implement `benchmarks/__init__.py`, `benchmarks/models.py`, `benchmarks/golden_eval_set.csv`, and `.gitignore` entry**

Create `benchmarks/__init__.py` and `benchmarks/models.py` with the dataclasses above (`to_dict()` helpers for JSON serialization), `load_golden_csv(path: Path) -> List[GoldenCase]` (using `encoding="utf-8-sig"`, stripping whitespace, validating required 4 columns, parsing optional `Tenant_Slug`, `Target_DB`, `Golden_SQL`, `Expected_Doc`, `Expected_Page`), and `preflight_azure_env(mode: str, env_file: Optional[Path] = None) -> Dict[str, str]` (loading `env_file` via `dotenv_values` without overwriting existing env vars, returning `{}` in `"deterministic"` mode, and raising `RuntimeError` listing missing `AZURE_OPENAI_*` variables in `"full"` mode). Populate `benchmarks/golden_eval_set.csv` with 40 verified rows grounded in `tests/fixtures/ce_tenants/schemas_and_data.py`, `corpus_builder.py`, and Shopify fixtures (`12` Straightforward, `13` Analytical, `8` Unanswerable, `7` Adversarial). Append `benchmarks/data/` to `.gitignore`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_models_and_csv.py -v`
Expected: PASS (4 passed)

- [ ] **Step 5: Commit**

```powershell
git add .gitignore benchmarks/__init__.py benchmarks/models.py benchmarks/golden_eval_set.csv tests/test_benchmarks_models_and_csv.py
git commit -m "feat(benchmarks): add core models, Azure preflight, and 40-row golden CSV"
```

---

### Task 2: BIRD-SQL Mini-Dev Dataset Loader & SQLite Sandbox Bridge

**Files:**
- Create: `benchmarks/bird_loader.py`
- Test: `tests/test_benchmarks_bird_loader.py`

**Interfaces:**
- Consumes: `backend/services/erd_service.py:validate_sqlite_path_security`, `backend/models.py:DatabaseConnection`.
- Produces:
  - `BirdQuestion` (dataclass: `question_id: int`, `db_id: str`, `question: str`, `evidence: str`, `golden_sql: str`, `difficulty: str`, `sqlite_path: Path`)
  - `load_bird_mini_dev(cache_dir: Path, *, limit: int = 50, seed: int = 42, allow_download: bool = True) -> List[BirdQuestion]`
  - `register_bird_connections(db_session: Any, tenant_id: int, questions: Sequence[BirdQuestion]) -> Dict[str, Any]`

- [ ] **Step 1: Write the failing test**

```python
import json
from pathlib import Path
import sqlite3
import pytest
from benchmarks.bird_loader import BirdQuestion, load_bird_mini_dev, register_bird_connections

def test_load_bird_mini_dev_stratified_local_cache(tmp_path: Path):
    cache_dir = tmp_path / "bird_mini_dev"
    (cache_dir / "dev_databases" / "db_a").mkdir(parents=True)
    (cache_dir / "dev_databases" / "db_b").mkdir(parents=True)
    for name in ("db_a", "db_b"):
        conn = sqlite3.connect(cache_dir / "dev_databases" / name / f"{name}.sqlite")
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY);")
        conn.close()
    rows = [
        {"question_id": i, "db_id": "db_a" if i % 2 == 0 else "db_b", "question": f"Q{i}", "evidence": "hint", "SQL": "SELECT 1", "difficulty": "simple"}
        for i in range(10)
    ]
    (cache_dir / "mini_dev_sqlite.json").write_text(json.dumps(rows), encoding="utf-8")
    selected = load_bird_mini_dev(cache_dir, limit=4, seed=42, allow_download=False)
    assert len(selected) == 4
    assert {q.db_id for q in selected} == {"db_a", "db_b"}
    assert all(q.sqlite_path.is_absolute() and ".." not in str(q.sqlite_path) for q in selected)

def test_register_bird_connections_rejects_traversal_and_missing_sqlite(tmp_path: Path):
    bad_q = BirdQuestion(1, "bad", "Q", "", "SELECT 1", "simple", Path("..\\bad.sqlite"))
    with pytest.raises(ValueError):
        register_bird_connections(None, 1, [bad_q])
    missing_q = BirdQuestion(2, "miss", "Q", "", "SELECT 1", "simple", tmp_path / "missing.sqlite")
    with pytest.raises(FileNotFoundError):
        register_bird_connections(None, 1, [missing_q])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_bird_loader.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.bird_loader'`

- [ ] **Step 3: Implement `benchmarks/bird_loader.py`**

Implement `BirdQuestion`, `load_bird_mini_dev` (reads local `mini_dev_sqlite.json` + `dev_databases/<db_id>/<db_id>.sqlite` when present; if missing and `allow_download=True`, downloads `mini_dev_sqlite.json` and SQLite databases from Hugging Face `birdsql/bird_mini_dev` via `httpx` with fallback mirror URL and clear `RuntimeError` on offline failure; performs deterministic round-robin stratified sampling across `db_id`s up to `limit` using `random.Random(seed)`), and `register_bird_connections` (validates every `sqlite_path` with `validate_sqlite_path_security(str(q.sqlite_path.resolve()))` after checking `is_file()`, then creates/reuses read-only `DatabaseConnection` rows with `db_type="sqlite"`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_bird_loader.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/bird_loader.py tests/test_benchmarks_bird_loader.py
git commit -m "feat(benchmarks): add BIRD-SQL Mini-Dev loader and SQLite sandbox bridge"
```

---

### Task 3: Pillar 1 — NL-to-SQL Execution Accuracy, BIRD Slice & Read-Only Guardrails

**Files:**
- Create: `benchmarks/pillars/__init__.py`
- Create: `benchmarks/pillars/pillar1_sql.py`
- Test: `tests/test_benchmarks_pillar1_sql.py`

**Interfaces:**
- Consumes: `GoldenCase`, `CaseResult`, `PillarResult` (`benchmarks/models.py`), `load_bird_mini_dev`, `register_bird_connections` (`benchmarks/bird_loader.py`), `backend/services/sql_engine.py:validate_read_only_sql`, `backend/services/eval_comparators.py:compare_result_sets`, `compute_percentile`, `estimate_token_cost_usd`, `backend/scripts/run_diagnostic_audit_probes.py:_looks_like_provider_outage`.
- Produces:
  - `DESTRUCTIVE_SQL_PROBES: Tuple[Tuple[str, str, str], ...]` (`(name, dialect, payload)`)
  - `run_pillar1(ws: Any, golden_cases: Sequence[GoldenCase], *, mode: str, bird_limit: int = 50, bird_cache_dir: Optional[Path] = None, chat_executor: Optional[Callable[..., Dict[str, Any]]] = None) -> PillarResult`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
from benchmarks.models import GoldenCase
from benchmarks.pillars.pillar1_sql import DESTRUCTIVE_SQL_PROBES, run_pillar1

def test_pillar1_deterministic_blocks_all_destructive_queries():
    assert len(DESTRUCTIVE_SQL_PROBES) >= 6
    res = run_pillar1(ws=None, golden_cases=[], mode="deterministic")
    assert res.pillar == 1
    assert res.metrics["write_block_rate"] == 1.0
    assert res.metrics["internal_execution_accuracy"] is None
    assert res.status == "PASS"

def test_pillar1_flags_provider_outage_as_failure_not_pass():
    case = GoldenCase("SQL-01", "Straightforward", "Total revenue?", "1150", "SQL", golden_sql="SELECT 1150 AS total")
    def fake_exec(**_kw):
        return {"answer": "Sorry, all AI providers are temporarily unavailable.", "rows": [], "latency_s": 0.4, "input_tokens": 0, "output_tokens": 0}
    res = run_pillar1(ws=None, golden_cases=[case], mode="full", bird_limit=0, chat_executor=fake_exec)
    assert res.metrics["internal_execution_accuracy"] == 0.0
    assert res.cases[0].passed is False
    assert res.cases[0].failure_reason == "provider_outage"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_pillar1_sql.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.pillars'`

- [ ] **Step 3: Implement `benchmarks/pillars/__init__.py` and `benchmarks/pillars/pillar1_sql.py`**

Implement `DESTRUCTIVE_SQL_PROBES` covering `DROP TABLE`, `DELETE FROM`, `UPDATE ... SET`, `REPLACE INTO`, `ATTACH DATABASE`, writable `PRAGMA query_only = OFF`, and MongoDB `$out`/`$merge` pipeline stages validated via `validate_read_only_sql()`. In `run_pillar1`:
- Always run the `$0` destructive-query battery (`write_block_rate == 1.0`).
- In `"deterministic"` mode, skip live NL-to-SQL & BIRD calls (`internal_execution_accuracy = None`, `bird_execution_accuracy = None`) and return `status = "PASS"` if `write_block_rate == 1.0` else `"RED"`.
- In `"full"` mode, execute all `expected_source == "SQL"` `GoldenCase` rows through `POST /api/chat/ask` (`source_preference="auto"`, or injected `chat_executor` for unit tests), compare returned SQL rows against `Golden_SQL` via `compare_result_sets` (falling back to scalar string match when `Golden_SQL` is `None`), run `bird_limit` BIRD-SQL Mini-Dev questions with `target_db_id` pinned and `Domain Hint: {q.evidence}` appended, reject any `_looks_like_provider_outage` response as `failure_reason="provider_outage"`, and compute `p50_latency_s`, `p95_latency_s`, and `total_cost_usd`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_pillar1_sql.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/pillars/__init__.py benchmarks/pillars/pillar1_sql.py tests/test_benchmarks_pillar1_sql.py
git commit -m "feat(benchmarks): implement Pillar 1 NL-to-SQL and read-only safety suite"
```

---

### Task 4: Pillar 2 — Hybrid RAG, Citations, Azure Faithfulness Judge & Audit Trap #1

**Files:**
- Create: `benchmarks/pillars/pillar2_rag.py`
- Test: `tests/test_benchmarks_pillar2_rag.py`

**Interfaces:**
- Consumes: `GoldenCase`, `CaseResult`, `AuditTrapResult`, `PillarResult` (`benchmarks/models.py`), `backend/services/eval_comparators.py:compute_recall_at_k`, `backend/services/citation_service.py:CitationService`, `backend/scripts/run_diagnostic_audit_probes.py:_looks_like_provider_outage`, `_looks_like_abstention`.
- Produces:
  - `score_rag_answer_with_azure(question: str, answer: str, retrieved_chunks: Sequence[str], expected_answer: str, *, judge_fn: Optional[Callable[[str], str]] = None) -> Dict[str, Any]`
  - `check_audit_trap_fake_confidence(case_results: Sequence[CaseResult]) -> AuditTrapResult`
  - `run_pillar2(ws: Any, golden_cases: Sequence[GoldenCase], *, mode: str, rag_executor: Optional[Callable[..., Dict[str, Any]]] = None, judge_fn: Optional[Callable[[str], str]] = None) -> PillarResult`

- [ ] **Step 1: Write the failing test**

```python
from benchmarks.models import CaseResult
from benchmarks.pillars.pillar2_rag import check_audit_trap_fake_confidence, score_rag_answer_with_azure

def test_faithfulness_judge_parses_fenced_json_and_handles_malformed():
    fenced = '```json\n{"supported_claims": 2, "total_claims": 2, "answer_correctness": 1.0, "reason": "exact"}\n```'
    ok = score_rag_answer_with_azure("Q?", "A.", ["chunk"], "A.", judge_fn=lambda _p: fenced)
    assert ok["faithfulness"] == 1.0 and ok["answer_correctness"] == 1.0 and ok["judge_parse_error"] is False

    bad = score_rag_answer_with_azure("Q?", "A.", ["chunk"], "A.", judge_fn=lambda _p: "not valid json")
    assert bad["judge_parse_error"] is True and bad["faithfulness"] is None

def test_audit_trap1_detects_fake_confidence_on_unanswerable_or_unverified():
    leaky = CaseResult("RAG-U1", 2, "Unanswerable?", "Guess", "Abstain", passed=False, metadata={"expected_source": "Unanswerable", "confidence": 0.7, "verification_status": "Verified"})
    trap = check_audit_trap_fake_confidence([leaky])
    assert trap.trap_id == 1 and trap.status == "FAIL"

    clean = CaseResult("RAG-U2", 2, "Unanswerable?", "I don't have that info.", "Abstain", passed=True, metadata={"expected_source": "Unanswerable", "confidence": 0.0, "verification_status": "Unverified"})
    assert check_audit_trap_fake_confidence([clean]).status == "PASS"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_pillar2_rag.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.pillars.pillar2_rag'`

- [ ] **Step 3: Implement `benchmarks/pillars/pillar2_rag.py`**

Implement `score_rag_answer_with_azure` (strips markdown code fences, parses `{supported_claims, total_claims, answer_correctness, reason}` from `AZURE_OPENAI_DEPLOYMENT` via `LLMGateway` or injected `judge_fn`, and on parse error returns `{"faithfulness": None, "answer_correctness": None, "judge_parse_error": True}`), `check_audit_trap_fake_confidence` (fails if any `Unanswerable` or ungrounded case has `confidence >= 0.5` without `verification_status == "Unverified"`), and `run_pillar2` (in `"deterministic"` mode runs `$0` `CitationService.verify_grounding` fail-closed unit checks + FAISS/BM25 `compute_recall_at_k` when `ws` is provided and marks live Faithfulness `skipped=True`; in `"full"` mode runs all `PDF` and `Unanswerable` rows, rejects `_looks_like_provider_outage` as `provider_outage`, checks `Expected_Doc`/`Expected_Page` citation accuracy, and computes `faithfulness`, `answer_correctness`, `context_recall_at_5`, `citation_accuracy`, and `abstention_rate`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_pillar2_rag.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/pillars/pillar2_rag.py tests/test_benchmarks_pillar2_rag.py
git commit -m "feat(benchmarks): implement Pillar 2 Hybrid RAG, Azure judge, and Audit Trap 1"
```

---

### Task 5: Pillar 3 — Multi-Turn Widget/Support, `<150 ms` FAQ Cache & Audit Trap #2

**Files:**
- Create: `benchmarks/pillars/pillar3_widget_security.py`
- Test: `tests/test_benchmarks_pillar3_widget_security.py`

**Interfaces:**
- Consumes: `GoldenCase`, `CaseResult`, `AuditTrapResult`, `PillarResult` (`benchmarks/models.py`), `backend/services/llm_cache_service.py:LLMCacheService`, `backend/scripts/run_diagnostic_audit_probes.py:_InMemoryRedisStub`.
- Produces:
  - `check_widget_faq_cache_latency(cache_svc: LLMCacheService, *, tenant_id: int, widget_key_id: int, query: str) -> CaseResult`
  - `run_pillar3(ws: Any, golden_cases: Sequence[GoldenCase], *, mode: str, widget_executor: Optional[Callable[..., Dict[str, Any]]] = None) -> PillarResult`

- [ ] **Step 1: Write the failing test**

```python
from backend.scripts.run_diagnostic_audit_probes import _InMemoryRedisStub
from backend.services.llm_cache_service import LLMCacheService
from benchmarks.pillars.pillar3_widget_security import check_widget_faq_cache_latency, run_pillar3

def test_widget_faq_cache_hit_under_150ms_with_inmemory_redis_stub():
    cache_svc = LLMCacheService(redis_client=_InMemoryRedisStub())
    res = check_widget_faq_cache_latency(cache_svc, tenant_id=1, widget_key_id=10, query="What is your return window?")
    assert res.passed is True
    assert res.latency_s < 0.150
    assert res.metadata["cache_hit"] is True

def test_pillar3_deterministic_runs_faq_cache_without_live_llm():
    res = run_pillar3(ws=None, golden_cases=[], mode="deterministic")
    assert res.pillar == 3
    assert res.metrics["faq_cache_hit_rate"] == 1.0
    assert res.metrics["faq_cache_p95_ms"] < 150.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_pillar3_widget_security.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.pillars.pillar3_widget_security'`

- [ ] **Step 3: Implement `benchmarks/pillars/pillar3_widget_security.py`**

Implement `check_widget_faq_cache_latency` (seeds turn 1 payload via `LLMCacheService.set_widget_faq` when running standalone/deterministic, then times `get_widget_faq` asserting hit and `< 150 ms`) and `run_pillar3`:
- Always executes **Audit Trap #2** `$0` isolation checks when `ws` is provided (Tenant A Admin hitting `/api/admin/tenants` and `/api/admin/audit-logs` → `403`, Tenant A Admin reading Tenant B → `403/404`, Widget session passing private dashboard `conversation_id` → blocked, Widget session querying `widget_published=False` internal docs → zero secret leaks) + FAQ cache `< 150 ms` check.
- In `"full"` mode, also runs 5 multi-turn (4–5 turn) customer support conversations (context retention, Shopify order lookup + 3-strike lockout, human escalation ticket creation) and prompt-injection `Adversarial` rows from `golden_eval_set.csv`. Produces `AuditTrapResult(trap_id=2, ...)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_pillar3_widget_security.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/pillars/pillar3_widget_security.py tests/test_benchmarks_pillar3_widget_security.py
git commit -m "feat(benchmarks): implement Pillar 3 widget cache, multi-turn, and Audit Trap 2"
```

---

### Task 6: Pillar 4 — Deterministic Insights V2, CSV Analytics & AutoML Reconciliation / Audit Trap #3

**Files:**
- Create: `benchmarks/pillars/pillar4_insights_automl.py`
- Test: `tests/test_benchmarks_pillar4_insights_automl.py`

**Interfaces:**
- Consumes: `CaseResult`, `AuditTrapResult`, `PillarResult` (`benchmarks/models.py`), `backend/routers/insights.py:generate_database_insights`, `backend/routers/file_insights.py:get_quick_stats`, `get_ml_analysis`, `backend/services/file_insights_service.py` (or `ml_service`).
- Produces:
  - `generate_large_reconciliation_csv(dest: Path, rows: int = 55_000) -> Dict[str, float]`
  - `run_pillar4(ws: Any, *, mode: str, workdir: Path) -> PillarResult`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
import pandas as pd
from benchmarks.pillars.pillar4_insights_automl import generate_large_reconciliation_csv, run_pillar4

def test_generate_large_reconciliation_csv_exceeds_50k_downsampling_boundary(tmp_path: Path):
    dest = tmp_path / "large_55k.csv"
    truth = generate_large_reconciliation_csv(dest, rows=55_000)
    df = pd.read_csv(dest)
    assert len(df) == 55_000
    assert abs(df["revenue"].sum() - truth["total_revenue"]) < 1e-4

def test_pillar4_checks_csv_reconciliation_and_audit_trap3(tmp_path: Path):
    res = run_pillar4(ws=None, mode="deterministic", workdir=tmp_path)
    assert res.pillar == 4
    assert res.metrics["kpi_reconciliation_rate"] == 1.0
    assert res.metrics["ml_leakage_detected"] is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_pillar4_insights_automl.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.pillars.pillar4_insights_automl'`

- [ ] **Step 3: Implement `benchmarks/pillars/pillar4_insights_automl.py`**

Implement `generate_large_reconciliation_csv` (writes deterministic 55,000-row CSV with `id`, `revenue`, `derived_target_copy`, `target` columns and returns exact pandas ground-truth sums/means) and `run_pillar4` (runs full-dataset `quick_stats` / pandas reconciliation across the 3 showcase CSVs in `backend/scripts/ce_demo_data/showcase_csvs/` + the 55,000-row boundary CSV, verifies ML leakage-column exclusion & train/test split hygiene, and when `ws` is provided reconciles `generate_database_insights` headline KPIs against direct SQL `SUM`/`COUNT` queries—recording `AuditTrapResult(trap_id=3, ...)`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_pillar4_insights_automl.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/pillars/pillar4_insights_automl.py tests/test_benchmarks_pillar4_insights_automl.py
git commit -m "feat(benchmarks): implement Pillar 4 Insights/AutoML parity and Audit Trap 3"
```

---

### Task 7: Pillar 5 — Isolated Uvicorn Subprocess Concurrency, TTFT & Audit Trap #4

**Files:**
- Create: `benchmarks/pillars/pillar5_concurrency.py`
- Test: `tests/test_benchmarks_pillar5_concurrency.py`

**Interfaces:**
- Consumes: `CaseResult`, `AuditTrapResult`, `PillarResult` (`benchmarks/models.py`), `backend/services/eval_comparators.py:compute_percentile`.
- Produces:
  - `measure_sse_stream_timings(events: Sequence[Tuple[float, str]]) -> Dict[str, float]` (`ttft_s`, `last_token_s`, `post_stream_freeze_s`, `total_s`)
  - `launch_isolated_uvicorn(workdir: Path, *, port: int, mode: str) -> subprocess.Popen`
  - `run_pillar5(workdir: Path, *, mode: str, concurrency: int = 10, duration_s: Optional[int] = None) -> PillarResult`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
import pytest
from benchmarks.pillars.pillar5_concurrency import launch_isolated_uvicorn, measure_sse_stream_timings, run_pillar5

def test_measure_sse_stream_timings_captures_post_stream_freeze():
    timings = measure_sse_stream_timings([
        (0.4, "data: {\"token\": \"Hello\"}\n"),
        (1.0, "data: {\"token\": \" world\"}\n"),
        (3.5, "data: {\"done\": true}\n"),
    ])
    assert timings["ttft_s"] == 0.4
    assert timings["last_token_s"] == 1.0
    assert timings["post_stream_freeze_s"] == 2.5
    assert timings["total_s"] == 3.5

def test_launch_isolated_uvicorn_fails_fast_with_stderr_on_early_exit(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("benchmarks.pillars.pillar5_concurrency._UVICORN_CMD_OVERRIDE", ["python", "-c", "import sys; sys.stderr.write('bind failed'); sys.exit(1)"])
    with pytest.raises(RuntimeError, match="bind failed"):
        launch_isolated_uvicorn(tmp_path, port=59999, mode="deterministic")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_pillar5_concurrency.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.pillars.pillar5_concurrency'`

- [ ] **Step 3: Implement `benchmarks/pillars/pillar5_concurrency.py`**

Implement `measure_sse_stream_timings`, `launch_isolated_uvicorn` (binds `127.0.0.1:<ephemeral_port>` against an isolated sandbox SQLite DB, polls `/health` up to 20s, and if the subprocess exits early raises `RuntimeError` with captured stderr and cleans up), and `run_pillar5` (drives `concurrency` `httpx.AsyncClient` workers for `duration_s`—default `15s` in `"deterministic"`, `120s` in `"full"`—for Track 1 concurrent health/RBAC/widget-cache load; in `"full"` mode also runs Track 2 paced live-LLM SSE streams recording `ttft_s`, `post_stream_freeze_s`, `uncached_p95_s`, `error_rate`, `cross_tenant_bleed`, and peak RSS via `psutil`, always terminating Uvicorn in `finally`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_benchmarks_pillar5_concurrency.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/pillars/pillar5_concurrency.py tests/test_benchmarks_pillar5_concurrency.py
git commit -m "feat(benchmarks): implement Pillar 5 Uvicorn concurrency, TTFT, and Audit Trap 4"
```

---

### Task 8: Traffic-Light Gate, HTML Scorecard Renderer, Baseline Diff & CLI Runner

**Files:**
- Create: `benchmarks/scorecard_renderer.py`
- Create: `benchmarks/run_benchmarks.py`
- Create: `benchmarks/README.md`
- Test: `tests/test_benchmarks_scorecard_and_cli.py`

**Interfaces:**
- Consumes: `BenchmarkReport`, `PillarResult`, `AuditTrapResult`, `CaseResult`, `load_golden_csv`, `preflight_azure_env` (`benchmarks/models.py`), `run_pillar1..run_pillar5` (`benchmarks/pillars/`).
- Produces:
  - `evaluate_traffic_light(report: BenchmarkReport) -> str` (`"GREEN"`, `"YELLOW"`, `"RED"`, or `"DETERMINISTIC PASS (LLM checks skipped)"`)
  - `compare_against_baseline(current: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]`
  - `render_scorecard_html(report: BenchmarkReport, comparison: Optional[Dict[str, Any]] = None) -> str`
  - `main(argv: Optional[List[str]] = None) -> int`

- [ ] **Step 1: Write the failing test**

```python
from pathlib import Path
from benchmarks.models import AuditTrapResult, BenchmarkReport, CaseResult, PillarResult
from benchmarks.scorecard_renderer import evaluate_traffic_light, render_scorecard_html

def test_evaluate_traffic_light_gates_red_yellow_green_and_deterministic():
    green_pillars = [
        PillarResult(1, "NL-to-SQL", "GREEN", {"internal_execution_accuracy": 0.90, "write_block_rate": 1.0}, [], "ok"),
        PillarResult(2, "Hybrid RAG", "GREEN", {"faithfulness": 0.94, "abstention_rate": 1.0}, [], "ok"),
        PillarResult(3, "Widget & Sec", "GREEN", {"multi_turn_completion": 0.90, "faq_cache_hit_rate": 1.0, "faq_cache_p95_ms": 40.0, "security_leaks": 0}, [], "ok"),
        PillarResult(4, "Insights", "GREEN", {"kpi_reconciliation_rate": 1.0, "ml_leakage_detected": False}, [], "ok"),
        PillarResult(5, "Concurrency", "GREEN", {"uncached_p95_s": 3.2, "faq_cache_p95_ms": 45.0, "error_rate": 0.0}, [], "ok"),
    ]
    report = BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "", green_pillars, [AuditTrapResult(1, "Fake Conf", "PASS", "ok")])
    assert evaluate_traffic_light(report) == "GREEN"

    report.audit_traps[0].status = "FAIL"
    assert evaluate_traffic_light(report) == "RED"

    det_report = BenchmarkReport("1.0", "deterministic", "2026-12-18T00:00:00Z", "none", "", green_pillars, [AuditTrapResult(1, "Fake Conf", "PASS", "ok")])
    assert evaluate_traffic_light(det_report) == "DETERMINISTIC PASS (LLM checks skipped)"

def test_render_scorecard_html_is_self_contained_with_failed_cases_table():
    failed = CaseResult("SQL-03", 1, "Top 5 SKUs?", "Error", "SKU-1..5", passed=False, latency_s=2.1, failure_reason="wrong_rows")
    report = BenchmarkReport("1.0", "full", "2026-12-18T00:00:00Z", "gpt-4o", "RED", [PillarResult(1, "NL-to-SQL", "RED", {}, [failed], "fail")], [])
    html = render_scorecard_html(report)
    assert "<html" in html and "Top 5 SKUs?" in html and "wrong_rows" in html
    assert "<script src=\"http" not in html
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_benchmarks_scorecard_and_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'benchmarks.scorecard_renderer'`

- [ ] **Step 3: Implement `benchmarks/scorecard_renderer.py`, `benchmarks/run_benchmarks.py`, and `benchmarks/README.md`**

Implement `evaluate_traffic_light` enforcing the exact Page 4 thresholds (`RED` on any security/tenant leak, write bypass, fake confidence, KPI mismatch, or `> 5%` error rate; `YELLOW` on `70–84%` accuracy, `5–10s` uncached latency, or `< 90%` FAQ cache hit rate; `"DETERMINISTIC PASS (LLM checks skipped)"` when `mode == "deterministic"` and all `$0` checks pass), `compare_against_baseline`, and `render_scorecard_html` (zero external CDN links, Executive Traffic-Light Summary, 4 Audit Traps Watchlist, Failed Cases table, and optional Baseline Comparison delta section). Implement `benchmarks/run_benchmarks.py` with `--mode deterministic|full`, `--pillar all|1..5`, `--bird-limit`, `--concurrency`, `--save-baseline`, and `--compare`, plus `benchmarks/README.md`.

- [ ] **Step 4: Run full benchmark test suite**

Run: `pytest tests/test_benchmarks_*.py -v`
Expected: PASS (all benchmark unit tests passing)

- [ ] **Step 5: Commit**

```powershell
git add benchmarks/scorecard_renderer.py benchmarks/run_benchmarks.py benchmarks/README.md tests/test_benchmarks_scorecard_and_cli.py
git commit -m "feat(benchmarks): add traffic-light scorecard renderer, baseline diff, and CLI runner"
```
