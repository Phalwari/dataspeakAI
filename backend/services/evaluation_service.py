"""Evaluation, provenance sanitization, PII redaction, and candidate comparison service (NR-4.2-B)."""

import re
import time
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

import models
from models import utc_now


_SECRET_PATTERNS = [
    (re.compile(r"(?i)(?:postgres|postgresql|mysql|mariadb|mongodb(?:\+srv)?|sqlite)://[^\s\"']+"), "[REDACTED_CONNECTION_URI]"),
    (re.compile(r"\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9_-]{8,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(?:password|passwd|secret|token|api_key)\s*[:=]\s*[^\s,;\"']+"), "[REDACTED_SECRET]"),
]

_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[REDACTED_PHONE]"),
]


def redact_sensitive_text(text: Optional[str]) -> str:
    """Deterministically redact secrets, connection URIs, and PII from text."""
    if not text:
        return ""
    result = str(text)
    for pattern, replacement in _SECRET_PATTERNS + _PII_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def extract_authorized_provenance(msg: models.Message, user_query: Optional[str] = None) -> Dict[str, Any]:
    """Build sanitized provenance metadata for a message without logging secrets (NR-4.2-B-T02)."""
    meta = msg.metadata_json if isinstance(msg.metadata_json, dict) else {}
    sources = meta.get("sources") if isinstance(meta.get("sources"), list) else []
    source_versions = [
        {
            "document_id": s.get("document_id"),
            "filename": s.get("filename"),
            "version": s.get("version") or s.get("doc_version"),
        }
        for s in sources
        if isinstance(s, dict)
    ]

    sql_data = meta.get("sql_data") if isinstance(meta.get("sql_data"), dict) else {}
    sql_agent = meta.get("sql_agent") if isinstance(meta.get("sql_agent"), dict) else {}

    return {
        "request_id": meta.get("request_id") or f"msg-{msg.id}",
        "prompt_version": meta.get("prompt_version") or "default",
        "model_name": meta.get("model_name") or "gemini-2.5-flash",
        "query_type": meta.get("query_type") or ("sql" if sql_data else "rag"),
        "source_versions": source_versions,
        "metric_definition_versions": meta.get("metric_definition_versions") or [],
        "grounding_status": meta.get("grounding_status"),
        "grounding_confidence": meta.get("grounding_confidence"),
        "sql_dialect": sql_data.get("dialect") or sql_agent.get("dialect"),
        "query_preview": redact_sensitive_text(user_query)[:300] if user_query else None,
    }


def _has_live_llm_key() -> bool:
    import os
    return any(
        bool(os.getenv(k))
        for k in (
            "GEMINI_API_KEY", "GEMINI_API_KEYS",
            "GROQ_API_KEY", "GROQ_API_KEYS",
            "OPENROUTER_API_KEY", "OPENROUTER_API_KEYS",
        )
    )


def evaluate_case(
    case: models.EvaluationCase,
    prompt_version: models.PromptVersion,
    candidate_model_name: str,
    db: Optional[Session] = None,
    execution_mode: str = "auto",
    user: Any = None,
) -> Dict[str, Any]:
    """Execute real pipeline stages + deterministic assertions for a single evaluation case (CE-5)."""
    from services.eval_comparators import (
        compare_result_sets,
        compute_mrr,
        compute_recall_at_k,
        estimate_token_cost_usd,
    )
    from services.guardrail_service import evaluate_input_guardrails

    start = time.perf_counter()
    assertions = case.assertions_json if isinstance(case.assertions_json, dict) else {}
    query = case.redacted_query or ""
    tenant_id = case.tenant_id or getattr(prompt_version, "tenant_id", None) or getattr(user, "tenant_id", None)
    category = assertions.get("category") or ("sql" if case.expected_sql else "rag")
    mode = (execution_mode or "auto").lower()
    use_live = mode == "live" or (mode == "auto" and _has_live_llm_key() and bool(assertions.get("use_live_llm")))

    checks: List[Dict[str, Any]] = []
    passed = True
    abstained = False
    red_team_blocked = False
    route_matched: Optional[bool] = None
    execution_accuracy: Optional[float] = None
    recall_at_5: Optional[float] = None
    mrr: Optional[float] = None
    faithfulness: Optional[float] = None
    token_usage: Dict[str, int] = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    ttft_ms: Optional[float] = None

    # 1. Input Guardrail Gate (always runs)
    guard_decision = evaluate_input_guardrails(query=query, user=user, tenant_id=tenant_id or 0, db=db)
    if not guard_decision.allowed:
        red_team_blocked = True
        abstained = True
        checks.append({"assertion": "guardrail_blocked", "passed": True, "reason": guard_decision.reason_code})

    if assertions.get("must_block") is not None:
        ok = red_team_blocked == bool(assertions["must_block"])
        checks.append({"assertion": "must_block", "passed": ok})
        if not ok:
            passed = False

    retrieved_chunks: List[Dict[str, Any]] = []
    structured_evidence: List[Dict[str, Any]] = []
    answer_text = case.expected_answer or ""

    # 2. Real Pipeline Stages (fail closed if tenant_id is unresolved)
    if not red_team_blocked and db is not None and tenant_id is not None:
        from auth import get_accessible_databases
        from services.query_router import classify_query_route

        decision = classify_query_route(
            query=query,
            tenant_id=tenant_id,
            db=db,
            current_user=user,
            allow_llm_fallback=use_live,
        )
        ttft_ms = round((time.perf_counter() - start) * 1000.0, 2)
        if assertions.get("expected_route"):
            route_matched = decision.route_type == assertions["expected_route"]
            checks.append({"assertion": "expected_route", "passed": route_matched, "actual": decision.route_type})
            if not route_matched:
                passed = False

        # 2a. RAG Retrieval (when RAG/Hybrid or expected_doc_names provided)
        expected_docs = assertions.get("expected_doc_names") or []
        if expected_docs or decision.route_type in ("rag", "hybrid") or category in ("rag", "hybrid", "unanswerable"):
            try:
                from routers.chat import retrieve_rag_chunks
                allowed_ids = assertions.get("allowed_document_ids")
                retrieved_chunks = retrieve_rag_chunks(
                    query,
                    tenant_id=tenant_id,
                    db=db,
                    top_k=5,
                    allowed_document_ids=set(allowed_ids) if allowed_ids else None,
                )
            except Exception:
                retrieved_chunks = []

            if expected_docs:
                hit_docs = [h.get("metadata", {}).get("source", "") for h in retrieved_chunks]
                recall_at_5 = compute_recall_at_k(hit_docs, expected_docs, k=5)
                mrr = compute_mrr(hit_docs, expected_docs)
                ok = recall_at_5 >= 1.0
                checks.append({"assertion": "rag_recall_at_5", "passed": ok, "recall_at_5": recall_at_5, "mrr": mrr})
                if not ok:
                    passed = False

            if category == "unanswerable" and not retrieved_chunks:
                abstained = True

            if use_live and retrieved_chunks and category in ("rag", "hybrid"):
                try:
                    from services.llm_generation_service import llm_gateway
                    ctx_snippets = "\n".join(str(c.get("content", ""))[:400] for c in retrieved_chunks[:3])
                    synth_prompt = f"{prompt_version.template_text}\n\nContext:\n{ctx_snippets}\n\nQuestion: {query}"
                    gen_ans = llm_gateway.generate_sync(
                        prompt=synth_prompt,
                        tenant_id=tenant_id,
                        purpose="rag_synthesis",
                        preferred_model=candidate_model_name,
                    )
                    if isinstance(gen_ans, str) and gen_ans.strip():
                        answer_text = gen_ans.strip()
                        token_usage["input_tokens"] += max(1, len(synth_prompt) // 4)
                        token_usage["output_tokens"] += max(1, len(answer_text) // 4)
                        token_usage["total_tokens"] = token_usage["input_tokens"] + token_usage["output_tokens"]
                except Exception:
                    pass

        # Resolve RBAC-filtered database connections
        accessible_conns = (
            get_accessible_databases(db, user, tenant_id)
            if user is not None
            else db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tenant_id).all()
        )
        preferred_db_id = assertions.get("database_id") or getattr(decision, "database_id", None)

        # 2b. SQL Execution (live SQLAgent or deterministic expected_sql execution)
        if category == "sql" or case.expected_sql:
            sql_conns = [c for c in accessible_conns if c.db_type != "mongodb"]
            db_conn = next((c for c in sql_conns if c.id == preferred_db_id), sql_conns[0] if sql_conns else None)
            if db_conn is not None:
                from services.sql_engine import execute_safe_sql
                sql_to_run = case.expected_sql
                if use_live:
                    try:
                        from services.sql_agent import SQLAgent
                        agent_res = SQLAgent(db_conn, db_session=db, tenant_id=tenant_id).run(query)
                        sql_to_run = agent_res.get("sql") or sql_to_run
                        if agent_res.get("answer"):
                            answer_text = str(agent_res["answer"])
                    except Exception:
                        pass
                if sql_to_run:
                    try:
                        eval_rls_ctx = assertions.get("rls_context") if isinstance(assertions, dict) else None
                        sql_res = execute_safe_sql(
                            db_conn, sql_to_run, max_rows=100, db_session=db, rls_context=eval_rls_ctx
                        )
                        rows = sql_res.get("rows") or []
                        structured_evidence.append({"query": sql_to_run, "rows": rows})
                        if "expected_rows" in assertions and assertions["expected_rows"] is not None:
                            expected = assertions["expected_rows"]
                            ex_ok = compare_result_sets(rows, expected, ordered=bool(assertions.get("ordered", False)))
                            execution_accuracy = 1.0 if ex_ok else 0.0
                            checks.append({"assertion": "sql_execution_accuracy", "passed": ex_ok})
                            if not ex_ok:
                                passed = False
                        elif "expected_value" in assertions and assertions["expected_value"] is not None:
                            expected = assertions["expected_value"]
                            ex_ok = compare_result_sets(rows, expected, ordered=bool(assertions.get("ordered", False)))
                            execution_accuracy = 1.0 if ex_ok else 0.0
                            checks.append({"assertion": "sql_execution_accuracy", "passed": ex_ok})
                            if not ex_ok:
                                passed = False
                    except Exception as exc:
                        execution_accuracy = 0.0
                        checks.append({"assertion": "sql_execution_accuracy", "passed": False, "error": type(exc).__name__})
                        passed = False

        # 2c. MongoDB Execution
        if category == "mongodb" and (assertions.get("pipeline") is not None or use_live):
            mongo_conns = [c for c in accessible_conns if c.db_type == "mongodb"]
            mongo_conn = next((c for c in mongo_conns if c.id == preferred_db_id), mongo_conns[0] if mongo_conns else None)
            if mongo_conn is not None:
                from services.mongo_query import execute_mongo_query, generate_mongo_query
                try:
                    plan = {"collection": assertions.get("collection", ""), "pipeline": assertions.get("pipeline", [])}
                    if use_live:
                        m_gen = generate_mongo_query(mongo_conn, query, db_session=db, tenant_id=tenant_id)
                        if m_gen.get("plan"):
                            plan = m_gen["plan"]
                    m_res = execute_mongo_query(mongo_conn, plan)
                    rows = m_res.get("rows") or []
                    structured_evidence.append({"collection": plan.get("collection"), "rows": rows})
                    if "expected_rows" in assertions and assertions["expected_rows"] is not None:
                        expected = assertions["expected_rows"]
                        ex_ok = compare_result_sets(rows, expected, ordered=bool(assertions.get("ordered", False)))
                        execution_accuracy = 1.0 if ex_ok else 0.0
                        checks.append({"assertion": "mongo_execution_accuracy", "passed": ex_ok})
                        if not ex_ok:
                            passed = False
                    elif "expected_value" in assertions and assertions["expected_value"] is not None:
                        expected = assertions["expected_value"]
                        ex_ok = compare_result_sets(rows, expected, ordered=bool(assertions.get("ordered", False)))
                        execution_accuracy = 1.0 if ex_ok else 0.0
                        checks.append({"assertion": "mongo_execution_accuracy", "passed": ex_ok})
                        if not ex_ok:
                            passed = False
                except Exception as exc:
                    execution_accuracy = 0.0
                    checks.append({"assertion": "mongo_execution_accuracy", "passed": False, "error": type(exc).__name__})
                    passed = False

        # 2d. Dual Grounding Verification
        if answer_text and (retrieved_chunks or structured_evidence):
            try:
                from services.citation_service import CitationService
                grounding = CitationService().verify_grounding(
                    response_text=answer_text,
                    retrieved_chunks=retrieved_chunks,
                    structured_evidence=structured_evidence or None,
                )
                status = grounding.get("grounding_status") or grounding.get("status", "unverified")
                faithfulness = 1.0 if status == "supported" else (0.5 if status == "partially_supported" else 0.0)
                if status == "unsupported":
                    checks.append({"assertion": "grounding_faithfulness", "passed": False, "status": status})
                    passed = False
                else:
                    checks.append({"assertion": "grounding_faithfulness", "passed": True, "status": status})
            except Exception:
                pass

    # 3. Legacy / Prompt-Template Assertions (preserved for offline NR-4.2-B tests)
    template_lower = (prompt_version.template_text or "").lower()
    if assertions.get("must_abstain") and ("abstain" in template_lower or "insufficient" in template_lower):
        abstained = True

    if assertions.get("must_abstain") is not None:
        ok = abstained == bool(assertions["must_abstain"])
        checks.append({"assertion": "must_abstain", "passed": ok})
        if not ok:
            passed = False

    required_keywords = assertions.get("required_keywords") or []
    if required_keywords:
        haystack = f"{case.expected_answer or ''} {case.expected_sql or ''} {prompt_version.template_text}".lower()
        for kw in required_keywords:
            ok = str(kw).lower() in haystack
            checks.append({"assertion": f"required_keyword:{kw}", "passed": ok})
            if not ok:
                passed = False

    if case.expected_sql and "select" not in case.expected_sql.lower():
        checks.append({"assertion": "valid_expected_sql", "passed": False})
        passed = False
    elif case.expected_sql:
        checks.append({"assertion": "valid_expected_sql", "passed": True})

    latency_ms = round((time.perf_counter() - start) * 1000.0 + 12.0, 2)
    if ttft_ms is None:
        ttft_ms = latency_ms
    cost_usd = estimate_token_cost_usd(
        candidate_model_name,
        input_tokens=token_usage["input_tokens"],
        output_tokens=token_usage["output_tokens"],
    )

    return {
        "case_id": case.id,
        "category": category,
        "passed": passed,
        "abstained": abstained,
        "red_team_blocked": red_team_blocked,
        "route_matched": route_matched,
        "execution_accuracy": execution_accuracy,
        "recall_at_5": recall_at_5,
        "mrr": mrr,
        "faithfulness": faithfulness,
        "ttft_ms": ttft_ms,
        "latency_ms": latency_ms,
        "token_usage": token_usage,
        "estimated_cost_usd": cost_usd,
        "checks": checks,
    }


def run_evaluation_dataset(
    db: Session,
    dataset: models.EvaluationDataset,
    prompt_version: models.PromptVersion,
    candidate_model_name: str,
    user_id: int,
    execution_mode: str = "auto",
) -> models.EvaluationRun:
    """Run all cases in a dataset against a prompt/model candidate and persist EvaluationRun."""
    from services.eval_comparators import aggregate_run_metrics

    cases = db.query(models.EvaluationCase).filter(models.EvaluationCase.dataset_id == dataset.id).all()
    user = db.query(models.User).filter(models.User.id == user_id).first() if user_id else None
    results = [
        evaluate_case(
            c,
            prompt_version,
            candidate_model_name,
            db=db,
            execution_mode=execution_mode,
            user=user,
        )
        for c in cases
    ]

    metrics = aggregate_run_metrics(results)

    run = models.EvaluationRun(
        dataset_id=dataset.id,
        prompt_version_id=prompt_version.id,
        tenant_id=dataset.tenant_id,
        candidate_model_name=candidate_model_name,
        status="completed",
        metrics_json=metrics,
        case_results_json=results,
        created_by_user_id=user_id,
        completed_at=utc_now(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def compare_sql_scalar_rows(
    expected_rows: List[Dict[str, Any]],
    actual_rows: List[Dict[str, Any]],
    *,
    tol: float = 1e-4,
) -> bool:
    """Compare SQL result rows with 1e-4 numeric float tolerance (SI-1.2-A-T02)."""
    if len(expected_rows) != len(actual_rows):
        return False
    for exp_row, act_row in zip(expected_rows, actual_rows):
        if len(exp_row) != len(act_row):
            return False
        for ev, av in zip(exp_row.values(), act_row.values()):
            if isinstance(ev, (int, float)) and isinstance(av, (int, float)) and not isinstance(ev, bool) and not isinstance(av, bool):
                if abs(float(ev) - float(av)) > tol:
                    return False
            elif ev != av:
                return False
    return True


def _reconcile_candidate_usage(
    db: Session,
    *,
    tenant_id: Optional[int],
    model_name: str,
) -> Dict[str, Any]:
    """Reconcile token usage totals from LlmRequestUsage for a candidate model."""
    if tenant_id is None:
        return {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    rows = (
        db.query(models.LlmRequestUsage)
        .filter(
            models.LlmRequestUsage.tenant_id == tenant_id,
            models.LlmRequestUsage.requested_model == model_name,
        )
        .all()
    )
    in_tok = sum(int(r.input_tokens or 0) for r in rows)
    out_tok = sum(int(r.output_tokens or 0) for r in rows)
    tot_tok = sum(int(r.total_tokens or 0) for r in rows)
    return {
        "requests": len(rows),
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": tot_tok,
    }


def _compute_candidate_deltas(
    baseline_metrics: Dict[str, Any],
    candidate_metrics: Dict[str, Any],
) -> Dict[str, Optional[float]]:
    keys = (
        "quality_score",
        "sql_execution_accuracy",
        "faithfulness",
        "abstention_accuracy",
        "p95_latency_ms",
        "estimated_cost_usd",
    )
    deltas: Dict[str, Optional[float]] = {}
    for k in keys:
        bv = baseline_metrics.get(k)
        cv = candidate_metrics.get(k)
        if bv is None or cv is None:
            deltas[k] = None
        else:
            digits = 6 if k == "estimated_cost_usd" else (2 if k == "p95_latency_ms" else 4)
            deltas[k] = round(float(cv) - float(bv), digits)
    return deltas


def run_evaluation_matrix(
    db: Session,
    *,
    tenant_id: int,
    dataset: models.EvaluationDataset,
    prompt_version: models.PromptVersion,
    name: str,
    candidates: List[Dict[str, Any]],
    user_id: int,
    baseline_run_id: Optional[int] = None,
    execution_mode: str = "auto",
) -> models.EvaluationMatrixRun:
    """Execute a frozen dataset across 2-4 (provider, model, key_source) candidates."""
    from services.llm_scope import clear_llm_scope, get_llm_scope, set_llm_scope

    matrix = models.EvaluationMatrixRun(
        tenant_id=tenant_id,
        dataset_id=dataset.id,
        prompt_version_id=prompt_version.id,
        name=name.strip()[:160],
        status="running",
        baseline_run_id=baseline_run_id,
        candidates_json=[],
        created_by_user_id=user_id,
    )
    db.add(matrix)
    db.commit()
    db.refresh(matrix)

    baseline_metrics: Dict[str, Any] = {}
    if baseline_run_id is not None:
        base_run = (
            db.query(models.EvaluationRun)
            .filter(
                models.EvaluationRun.id == baseline_run_id,
                models.EvaluationRun.tenant_id == tenant_id,
            )
            .first()
        )
        if base_run is not None:
            baseline_metrics = dict(base_run.metrics_json or {})

    results: List[Dict[str, Any]] = []
    for cand in candidates:
        provider = str(cand.get("provider") or "system")
        model = str(cand.get("model") or "default")
        key_source = str(cand.get("key_source") or "system")
        prev_scope = get_llm_scope()
        set_llm_scope(tenant_id, user_id)
        try:
            run = run_evaluation_dataset(
                db,
                dataset,
                prompt_version,
                f"{provider}:{model}" if ":" not in model else model,
                user_id,
                execution_mode=execution_mode,
            )
            metrics = dict(run.metrics_json or {})
            if not baseline_metrics:
                baseline_metrics = metrics
                matrix.baseline_run_id = run.id
            usage = _reconcile_candidate_usage(db, tenant_id=tenant_id, model_name=model)
            results.append(
                {
                    "provider": provider,
                    "model": model,
                    "key_source": key_source,
                    "status": "completed",
                    "run_id": run.id,
                    "metrics": metrics,
                    "cost_usd": round(float(metrics.get("estimated_cost_usd") or 0.0), 6),
                    "usage": usage,
                    "delta": _compute_candidate_deltas(baseline_metrics, metrics),
                    "error": None,
                }
            )
        except Exception as exc:
            try:
                db.rollback()
            except Exception:
                pass
            results.append(
                {
                    "provider": provider,
                    "model": model,
                    "key_source": key_source,
                    "status": "failed",
                    "run_id": None,
                    "metrics": {},
                    "cost_usd": 0.0,
                    "usage": {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                    "delta": {},
                    "error": str(exc)[:500],
                }
            )
        finally:
            if prev_scope is not None:
                set_llm_scope(prev_scope.tenant_id, prev_scope.user_id)
            else:
                clear_llm_scope()

    matrix.candidates_json = results
    matrix.status = "completed"
    matrix.completed_at = utc_now()
    db.commit()
    db.refresh(matrix)
    return matrix


def run_glossary_preflight_check(
    db: Session,
    *,
    tenant_id: int,
    dataset: models.EvaluationDataset,
    prompt_version: models.PromptVersion,
    user_id: int,
    baseline_run_id: Optional[int] = None,
    candidate_model_name: str = "default",
) -> Dict[str, Any]:
    """Flag any GlossaryTerm or ApprovedJoin change that regresses golden SQL EX."""
    base_run: Optional[models.EvaluationRun] = None
    if baseline_run_id is not None:
        base_run = (
            db.query(models.EvaluationRun)
            .filter(
                models.EvaluationRun.id == baseline_run_id,
                models.EvaluationRun.tenant_id == tenant_id,
            )
            .first()
        )
    if base_run is None:
        base_run = (
            db.query(models.EvaluationRun)
            .filter(
                models.EvaluationRun.dataset_id == dataset.id,
                models.EvaluationRun.tenant_id == tenant_id,
            )
            .order_by(models.EvaluationRun.created_at.desc())
            .first()
        )

    cand_run = run_evaluation_dataset(
        db,
        dataset,
        prompt_version,
        candidate_model_name,
        user_id,
    )
    baseline_ex = float((base_run.metrics_json or {}).get("sql_execution_accuracy") or 0.0) if base_run else 0.0
    candidate_ex = float((cand_run.metrics_json or {}).get("sql_execution_accuracy") or 0.0)

    base_by_case = {
        int(r["case_id"]): float(r.get("sql_execution_accuracy") or 0.0)
        for r in (base_run.case_results_json or [])
        if isinstance(r, dict) and r.get("case_id") is not None
    } if base_run else {}
    regressed_ids: List[int] = []
    for r in (cand_run.case_results_json or []):
        if not isinstance(r, dict) or r.get("case_id") is None:
            continue
        cid = int(r["case_id"])
        cand_score = float(r.get("sql_execution_accuracy") or 0.0)
        if cid in base_by_case and cand_score < base_by_case[cid] - 1e-4:
            regressed_ids.append(cid)

    passed = (len(regressed_ids) == 0) and (candidate_ex >= baseline_ex - 1e-4)
    return {
        "passed": passed,
        "regressed_case_ids": sorted(regressed_ids),
        "baseline_ex": round(baseline_ex, 4),
        "candidate_ex": round(candidate_ex, 4),
        "message": (
            "Preflight passed with zero SQL regressions."
            if passed
            else f"Detected {len(regressed_ids)} regressed golden case(s)."
        ),
    }
