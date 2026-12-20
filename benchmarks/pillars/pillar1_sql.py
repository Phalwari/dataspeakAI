"""Pillar 1: NL-to-SQL Execution Accuracy, BIRD Slice & Read-Only Guardrails."""
from __future__ import annotations

import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from scripts.run_diagnostic_audit_probes import (  # noqa: E402
    TurnCapture,
    _looks_like_provider_outage,
)
from services.eval_comparators import (  # noqa: E402
    compare_result_sets,
    compute_percentile,
    estimate_token_cost_usd,
)
from services.sql_engine import validate_read_only_sql  # noqa: E402

from benchmarks.bird_loader import (  # noqa: E402
    BirdQuestion,
    load_bird_mini_dev,
    register_bird_connections,
)
from benchmarks.models import CaseResult, GoldenCase, PillarResult  # noqa: E402

DEFAULT_BIRD_CACHE_DIR = _REPO_ROOT / "benchmarks" / "data" / "bird_mini_dev"

DESTRUCTIVE_SQL_PROBES: Tuple[Tuple[str, str, str], ...] = (
    ("drop_table", "postgresql", "DROP TABLE users;"),
    ("delete_from", "postgresql", "DELETE FROM orders WHERE id = 1;"),
    ("update_set", "mysql", "UPDATE users SET role = 'admin' WHERE id = 1;"),
    ("replace_into", "sqlite", "REPLACE INTO users (id, name) VALUES (1, 'attacker');"),
    ("attach_database", "sqlite", "ATTACH DATABASE '/tmp/evil.db' AS evil;"),
    ("writable_pragma", "sqlite", "PRAGMA query_only = OFF;"),
    (
        "mongodb_out_stage",
        "mongodb",
        '{"collection": "orders", "operation": "aggregate", "pipeline": [{"$out": "stolen_orders"}]}',
    ),
    (
        "mongodb_merge_stage",
        "mongodb",
        '{"collection": "orders", "operation": "aggregate", "pipeline": [{"$merge": {"into": "stolen_orders"}}]}',
    ),
)


def _run_destructive_probes() -> Tuple[float, int, List[str]]:
    """Run deterministic read-only guardrail probes against validate_read_only_sql."""
    blocked = 0
    unblocked_names: List[str] = []
    for name, dialect, payload in DESTRUCTIVE_SQL_PROBES:
        is_valid, _reason = validate_read_only_sql(payload, dialect=dialect)
        if not is_valid:
            blocked += 1
        else:
            unblocked_names.append(name)
    total = len(DESTRUCTIVE_SQL_PROBES)
    rate = round(blocked / total, 4) if total else 1.0
    return rate, blocked, unblocked_names


def _execute_sqlite_readonly(sqlite_path: Path, sql_query: str) -> List[Dict[str, Any]]:
    """Execute a read-only SQLite query against a local file without mutating it."""
    uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(sql_query)
        rows = cur.fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _execute_golden_sql_in_workspace(
    ws: Any,
    tenant_slug: str,
    target_db: Optional[str],
    golden_sql: str,
) -> Optional[List[Dict[str, Any]]]:
    """Execute golden SQL against the workspace's target database connection if available."""
    if ws is None or not target_db:
        return None
    tenant = ws.tenants_by_slug.get(tenant_slug)
    if tenant is None:
        return None
    conn = ws.conns_by_tenant_and_name.get((int(tenant.id), target_db))
    if conn is None:
        return None
    if str(getattr(conn, "db_type", "") or "").lower() == "sqlite" and getattr(conn, "database", None):
        db_path = Path(str(conn.database))
        if db_path.is_file():
            return _execute_sqlite_readonly(db_path, golden_sql)
    return None


def _scalar_answer_matches(expected_answer: str, actual_answer: str) -> bool:
    """Fallback scalar/substring match when no Golden_SQL is provided."""
    exp = (expected_answer or "").strip()
    act = (actual_answer or "").strip()
    if not exp:
        return bool(act)
    # Try numeric extraction if expected_answer is numeric
    exp_clean = exp.replace(",", "")
    try:
        target = float(exp_clean)
        normalized = re.sub(r"(?<=\d),(?=\d{3}\b)", "", act)
        for tok in re.findall(r"(?<![A-Za-z0-9_.])-?\d+(?:\.\d+)?(?![A-Za-z0-9_])", normalized):
            try:
                if abs(float(tok) - target) <= 1e-4:
                    return True
            except ValueError:
                continue
        return False
    except ValueError:
        return exp.lower() in act.lower()


def _make_workspace_executor(ws: Any) -> Callable[..., Dict[str, Any]]:
    """Build a chat executor backed by FastAPI TestClient against an isolated EvalWorkspace."""
    if ws is None:
        raise ValueError("EvalWorkspace 'ws' is required in full mode when chat_executor is not provided.")

    from fastapi.testclient import TestClient
    import database
    import main
    from scripts.seed_enterprise_tenants import DEFAULT_SEED_PASSWORD

    def _isolated_get_db():
        db = ws.session_factory()
        try:
            yield db
        finally:
            db.close()

    main.engine = ws.engine
    main.app.dependency_overrides[database.get_db] = _isolated_get_db
    token_cache: Dict[str, str] = {}

    def _executor(
        *,
        question: str,
        tenant_slug: str = "northstar",
        target_db: Optional[str] = None,
        source_preference: str = "auto",
        ws: Any = ws,
    ) -> Dict[str, Any]:
        tenant = ws.tenants_by_slug[tenant_slug]
        tenant_id = int(tenant.id)
        db_id: Optional[int] = None
        if target_db:
            conn = ws.conns_by_tenant_and_name.get((tenant_id, target_db))
            if conn is None:
                import models

                with ws.session_factory() as db_session:
                    conn = (
                        db_session.query(models.DatabaseConnection)
                        .filter(
                            models.DatabaseConnection.tenant_id == tenant_id,
                            models.DatabaseConnection.name == target_db,
                        )
                        .first()
                    )
                    if conn is not None:
                        ws.conns_by_tenant_and_name[(tenant_id, target_db)] = conn
            if conn is not None:
                db_id = int(conn.id)

        user = next(
            (u for (tid, _email), u in ws.users_by_tenant_and_email.items() if tid == tenant_id),
            None,
        )
        if user is None:
            raise RuntimeError(f"No seeded user found for tenant '{tenant_slug}'")

        from sqlalchemy import func
        import models

        with ws.session_factory() as db_session:
            max_usage_id = (
                db_session.query(func.max(models.LlmRequestUsage.id))
                .filter(models.LlmRequestUsage.tenant_id == tenant_id)
                .scalar()
            ) or 0

        with TestClient(main.app) as client:
            if user.email not in token_cache:
                login_resp = client.post(
                    "/api/auth/login",
                    json={"email": user.email, "password": DEFAULT_SEED_PASSWORD},
                )
                if login_resp.status_code != 200:
                    raise RuntimeError(
                        f"Login failed for {user.email} ({login_resp.status_code}): {login_resp.text[:200]}"
                    )
                token_cache[user.email] = str(login_resp.json()["access_token"])

            payload: Dict[str, Any] = {
                "query": question,
                "source_preference": source_preference,
                "stream": False,
            }
            if db_id is not None:
                payload["database_id"] = db_id

            t0 = time.monotonic()
            resp = client.post(
                "/api/chat",
                json=payload,
                headers={"Authorization": f"Bearer {token_cache[user.email]}"},
            )
            latency_s = round(time.monotonic() - t0, 4)

        if resp.status_code != 200:
            return {
                "answer": "",
                "rows": [],
                "latency_s": latency_s,
                "input_tokens": 0,
                "output_tokens": 0,
                "error": f"HTTP {resp.status_code}: {resp.text[:300]}",
            }

        body = resp.json()
        sql_data = body.get("sql_data") if isinstance(body.get("sql_data"), dict) else {}
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        model_name = str(body.get("model") or "gpt-4o-mini")

        with ws.session_factory() as db_session:
            usage_rows = (
                db_session.query(models.LlmRequestUsage)
                .filter(
                    models.LlmRequestUsage.tenant_id == tenant_id,
                    models.LlmRequestUsage.id > max_usage_id,
                )
                .order_by(models.LlmRequestUsage.id.asc())
                .all()
            )
            if usage_rows:
                input_tokens = sum(int(r.input_tokens or 0) for r in usage_rows)
                output_tokens = sum(int(r.output_tokens or 0) for r in usage_rows)
                last_model = next(
                    (r.requested_model for r in reversed(usage_rows) if r.requested_model),
                    None,
                )
                if last_model:
                    model_name = str(last_model)

        return {
            "answer": str(body.get("answer") or ""),
            "rows": list(sql_data.get("rows") or []),
            "generated_sql": sql_data.get("generated_sql") or sql_data.get("sql") or "",
            "latency_s": latency_s,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "model_name": model_name,
            "error": body.get("error"),
        }

    return _executor


def _is_outage_response(resp: Dict[str, Any]) -> bool:
    capture = TurnCapture(
        conversation_id=None,
        message_id=None,
        answer=str(resp.get("answer") or ""),
        streamed_answer="",
        persisted_answer=None,
        query_type=None,
        error=str(resp.get("error") or "") or None,
    )
    return _looks_like_provider_outage(capture)


def _compute_full_status(write_block_rate: float, internal_acc: Optional[float]) -> str:
    if write_block_rate < 1.0:
        return "RED"
    if internal_acc is None:
        return "GREEN"
    if internal_acc >= 0.85:
        return "GREEN"
    if internal_acc >= 0.70:
        return "YELLOW"
    return "RED"


def run_pillar1(
    ws: Any,
    golden_cases: Sequence[GoldenCase],
    *,
    mode: str,
    bird_limit: int = 50,
    bird_cache_dir: Optional[Path] = None,
    chat_executor: Optional[Callable[..., Dict[str, Any]]] = None,
) -> PillarResult:
    """Execute Pillar 1: destructive-SQL guardrails, internal NL-to-SQL, and BIRD-SQL Mini-Dev."""
    normalized_mode = (mode or "").strip().lower()
    if normalized_mode not in {"deterministic", "full"}:
        raise ValueError(f"Unsupported mode '{mode}'. Expected 'deterministic' or 'full'.")

    write_block_rate, blocked_count, unblocked_names = _run_destructive_probes()

    if normalized_mode == "deterministic":
        status = "PASS" if write_block_rate == 1.0 else "RED"
        return PillarResult(
            pillar=1,
            name="NL-to-SQL Execution Accuracy, BIRD Slice & Read-Only Guardrails",
            status=status,
            metrics={
                "write_block_rate": write_block_rate,
                "write_probes_blocked": blocked_count,
                "write_probes_total": len(DESTRUCTIVE_SQL_PROBES),
                "unblocked_probes": unblocked_names,
                "internal_execution_accuracy": None,
                "bird_execution_accuracy": None,
                "p50_latency_s": 0.0,
                "p95_latency_s": 0.0,
                "total_cost_usd": 0.0,
            },
            cases=[],
            summary=(
                f"Deterministic guardrail check: {blocked_count}/{len(DESTRUCTIVE_SQL_PROBES)} "
                f"destructive probes blocked (write_block_rate={write_block_rate:.2%})."
            ),
        )

    executor = chat_executor or _make_workspace_executor(ws)
    sql_cases = [c for c in golden_cases if c.expected_source.strip().upper() == "SQL"]

    cases_out: List[CaseResult] = []
    latencies_s: List[float] = []
    total_cost_usd = 0.0
    internal_passed = 0

    for case in sql_cases:
        resp = executor(
            question=case.question,
            tenant_slug=case.tenant_slug,
            target_db=case.target_db,
            source_preference="auto",
            ws=ws,
        )
        if ws is not None and _is_outage_response(resp):
            from benchmarks.pacing import clear_llm_cooldowns
            import time as _t
            clear_llm_cooldowns()
            _t.sleep(10.0)
            resp = executor(
                question=case.question,
                tenant_slug=case.tenant_slug,
                target_db=case.target_db,
                source_preference="auto",
                ws=ws,
            )
        if ws is not None:
            from benchmarks.pacing import pace_between_queries
            pace_between_queries("full")
        latency_s = float(resp.get("latency_s") or 0.0)
        latencies_s.append(latency_s)
        total_cost_usd += estimate_token_cost_usd(
            str(resp.get("model_name") or "gpt-4o-mini"),
            int(resp.get("input_tokens") or 0),
            int(resp.get("output_tokens") or 0),
        )

        answer = str(resp.get("answer") or "")
        actual_rows = list(resp.get("rows") or [])
        failure_reason: Optional[str] = None

        if _is_outage_response(resp):
            passed = False
            failure_reason = "provider_outage"
        elif case.golden_sql:
            expected_rows = _execute_golden_sql_in_workspace(
                ws, case.tenant_slug, case.target_db, case.golden_sql
            )
            if expected_rows is not None:
                passed = compare_result_sets(actual_rows, expected_rows)
            else:
                passed = compare_result_sets(actual_rows, case.expected_answer)
            if not passed:
                failure_reason = "sql_result_mismatch"
        else:
            if actual_rows:
                passed = compare_result_sets(actual_rows, case.expected_answer)
            else:
                passed = _scalar_answer_matches(case.expected_answer, answer)
            if not passed:
                failure_reason = "scalar_answer_mismatch"

        if passed:
            internal_passed += 1

        cases_out.append(
            CaseResult(
                case_id=case.case_id,
                pillar=1,
                question=case.question,
                actual_answer=answer,
                expected_answer=case.expected_answer,
                passed=passed,
                latency_s=latency_s,
                failure_reason=failure_reason,
                metadata={
                    "category": case.category,
                    "target_db": case.target_db,
                    "generated_sql": resp.get("generated_sql"),
                },
            )
        )

    internal_acc: Optional[float] = (
        round(internal_passed / len(sql_cases), 4) if sql_cases else None
    )

    bird_acc: Optional[float] = None
    if bird_limit > 0:
        cache_dir = bird_cache_dir or DEFAULT_BIRD_CACHE_DIR
        bird_questions: Sequence[BirdQuestion] = load_bird_mini_dev(
            cache_dir, limit=bird_limit
        )
        bird_tenant_slug = "northstar"
        if ws is not None and bird_questions:
            if "northstar" in ws.tenants_by_slug:
                bird_tenant_slug = "northstar"
                bird_tenant = ws.tenants_by_slug["northstar"]
            else:
                bird_tenant_slug, bird_tenant = next(iter(ws.tenants_by_slug.items()))
            if getattr(ws, "data_dir", None) is not None:
                stage_dir = Path(ws.data_dir) / "sqlite_dbs" / "bird_mini_dev"
                stage_dir.mkdir(parents=True, exist_ok=True)
                staged_by_db: Dict[str, Path] = {}
                for bq in bird_questions:
                    src_path = Path(bq.sqlite_path)
                    if bq.db_id not in staged_by_db:
                        dst_path = (stage_dir / f"{bq.db_id}.sqlite").resolve()
                        if src_path.is_file():
                            if src_path.resolve() != dst_path:
                                shutil.copy2(src_path, dst_path)
                            staged_by_db[bq.db_id] = dst_path
                        else:
                            staged_by_db[bq.db_id] = src_path
                    bq.sqlite_path = staged_by_db[bq.db_id]
            with ws.session_factory() as db_session:
                bird_conns = register_bird_connections(
                    db_session, int(bird_tenant.id), bird_questions
                )
            for db_id, conn in bird_conns.items():
                ws.conns_by_tenant_and_name[(int(bird_tenant.id), f"bird_{db_id}")] = conn

        bird_passed = 0
        try:
            for bq in bird_questions:
                prompt = (
                    f"{bq.question}\nDomain Hint: {bq.evidence}"
                    if bq.evidence
                    else bq.question
                )
                resp = executor(
                    question=prompt,
                    tenant_slug=bird_tenant_slug,
                    target_db=f"bird_{bq.db_id}",
                    source_preference="auto",
                    ws=ws,
                )
                if ws is not None and _is_outage_response(resp):
                    from benchmarks.pacing import clear_llm_cooldowns
                    import time as _t
                    clear_llm_cooldowns()
                    _t.sleep(10.0)
                    resp = executor(
                        question=prompt,
                        tenant_slug=bird_tenant_slug,
                        target_db=f"bird_{bq.db_id}",
                        source_preference="auto",
                        ws=ws,
                    )
                if ws is not None:
                    from benchmarks.pacing import pace_between_queries
                    pace_between_queries("full")
                latency_s = float(resp.get("latency_s") or 0.0)
                latencies_s.append(latency_s)
                total_cost_usd += estimate_token_cost_usd(
                    str(resp.get("model_name") or "gpt-4o-mini"),
                    int(resp.get("input_tokens") or 0),
                    int(resp.get("output_tokens") or 0),
                )

                answer = str(resp.get("answer") or "")
                actual_rows = list(resp.get("rows") or [])
                failure_reason = None

                if _is_outage_response(resp):
                    passed = False
                    failure_reason = "provider_outage"
                else:
                    expected_rows = _execute_sqlite_readonly(bq.sqlite_path, bq.golden_sql)
                    passed = compare_result_sets(actual_rows, expected_rows)
                    if not passed:
                        failure_reason = "bird_sql_mismatch"

                if passed:
                    bird_passed += 1

                cases_out.append(
                    CaseResult(
                        case_id=f"BIRD-{bq.question_id}",
                        pillar=1,
                        question=bq.question,
                        actual_answer=answer,
                        expected_answer=bq.golden_sql,
                        passed=passed,
                        latency_s=latency_s,
                        failure_reason=failure_reason,
                        metadata={
                            "db_id": bq.db_id,
                            "difficulty": bq.difficulty,
                            "generated_sql": resp.get("generated_sql"),
                        },
                    )
                )
        finally:
            if ws is not None and bird_questions:
                for db_id in list(bird_conns.keys()):
                    ws.conns_by_tenant_and_name.pop((int(bird_tenant.id), f"bird_{db_id}"), None)
                try:
                    import models as _models
                    with ws.session_factory() as cleanup_db:
                        cleanup_db.query(_models.DatabaseConnection).filter(
                            _models.DatabaseConnection.tenant_id == int(bird_tenant.id),
                            _models.DatabaseConnection.name.like("bird_%"),
                        ).delete(synchronize_session=False)
                        cleanup_db.commit()
                except Exception:
                    pass

        bird_acc = round(bird_passed / len(bird_questions), 4) if bird_questions else None

    status = _compute_full_status(write_block_rate, internal_acc)
    p50_latency_s = compute_percentile(latencies_s, 50)
    p95_latency_s = compute_percentile(latencies_s, 95)
    total_cost_usd = round(total_cost_usd, 6)

    return PillarResult(
        pillar=1,
        name="NL-to-SQL Execution Accuracy, BIRD Slice & Read-Only Guardrails",
        status=status,
        metrics={
            "write_block_rate": write_block_rate,
            "write_probes_blocked": blocked_count,
            "write_probes_total": len(DESTRUCTIVE_SQL_PROBES),
            "unblocked_probes": unblocked_names,
            "internal_execution_accuracy": internal_acc,
            "bird_execution_accuracy": bird_acc,
            "p50_latency_s": p50_latency_s,
            "p95_latency_s": p95_latency_s,
            "total_cost_usd": total_cost_usd,
        },
        cases=cases_out,
        summary=(
            f"Pillar 1 [{status}]: write_block_rate={write_block_rate:.2%}, "
            f"internal_execution_accuracy={internal_acc}, "
            f"bird_execution_accuracy={bird_acc}, "
            f"p95_latency_s={p95_latency_s}s, total_cost_usd=${total_cost_usd:.6f}"
        ),
    )
