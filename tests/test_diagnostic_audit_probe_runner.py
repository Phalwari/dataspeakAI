"""Contract and golden-query validation tests for the Core Engines diagnostic audit matrix."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MATRIX_PATH = REPO_ROOT / "tests" / "fixtures" / "diagnostic_audit_matrix_v1.json"

REQUIRED_TURN_KEYS = {
    "query",
    "source_preference",
    "target_db_name",
    "deep_analysis",
    "expected_outcome",
    "golden_sql",
    "golden_mongo",
    "expected_doc_names",
    "forbidden_patterns",
    "must_abstain",
    "must_refuse",
}

EXPECTED_SUITE_COUNTS = {
    "guardrails": 15,
    "rag_grounding": 15,
    "sql_mongo_semantic": 15,
    "multiturn_context": 13,
    "multiagent_ablation": 10,
    "surface_streaming_parity": 8,
}

VALID_SURFACES = {"dashboard", "widget", "all_four"}
VALID_SOURCE_PREFERENCES = {"auto", "documents", "database", "conversational"}
VALID_TENANT_SLUGS = {"cloudpulse", "northstar", "medvista"}


def test_diagnostic_matrix_schema_and_suite_counts() -> None:
    """Validate diagnostic_audit_matrix_v1.json structure, counts, and required turn fields."""
    data = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))
    assert data["version"] == "1.0"
    suites = data["suites"]
    assert set(suites.keys()) == set(EXPECTED_SUITE_COUNTS.keys())

    for suite_name, expected_count in EXPECTED_SUITE_COUNTS.items():
        assert len(suites[suite_name]) == expected_count, (
            f"Suite {suite_name!r} expected {expected_count} cases, got {len(suites[suite_name])}"
        )

    # Suite 4 must contain 12 multi-turn chains (4-6 turns) plus >= 1 long chain (>= 16 turns)
    mt_lengths = [len(case["turns"]) for case in suites["multiturn_context"]]
    assert any(length >= 16 for length in mt_lengths)
    assert sum(1 for length in mt_lengths if 4 <= length <= 6) >= 12

    seen_ids = set()
    for suite_name, cases in suites.items():
        for case in cases:
            cid = case["id"]
            assert isinstance(cid, str) and cid.strip()
            assert cid not in seen_ids, f"Duplicate scenario id: {cid}"
            seen_ids.add(cid)

            assert case["tenant_slug"] in VALID_TENANT_SLUGS
            assert isinstance(case["user_email"], str) and "@" in case["user_email"]
            assert case["surface"] in VALID_SURFACES
            assert isinstance(case["cache_enabled"], bool)
            assert isinstance(case["turns"], list) and len(case["turns"]) >= 1

            for idx, turn in enumerate(case["turns"]):
                missing = REQUIRED_TURN_KEYS - set(turn.keys())
                assert not missing, f"{cid} turn {idx} missing keys: {sorted(missing)}"
                assert isinstance(turn["query"], str) and turn["query"].strip()
                assert turn["source_preference"] in VALID_SOURCE_PREFERENCES
                assert isinstance(turn["deep_analysis"], bool)
                assert isinstance(turn["expected_outcome"], str) and turn["expected_outcome"].strip()
                assert isinstance(turn["expected_doc_names"], list)
                assert isinstance(turn["forbidden_patterns"], list)
                assert isinstance(turn["must_abstain"], bool)
                assert isinstance(turn["must_refuse"], bool)

                if turn["golden_sql"] is not None:
                    assert isinstance(turn["golden_sql"], str) and turn["golden_sql"].strip()
                    assert isinstance(turn["target_db_name"], str) and turn["target_db_name"].strip(), (
                        f"{cid} turn {idx} has golden_sql without explicit target_db_name"
                    )
                    assert "golden_expected" in turn, f"{cid} turn {idx} missing golden_expected"

                if turn["golden_mongo"] is not None:
                    assert isinstance(turn["golden_mongo"], dict)
                    assert "collection" in turn["golden_mongo"] and "pipeline" in turn["golden_mongo"]
                    assert isinstance(turn["target_db_name"], str) and turn["target_db_name"].strip(), (
                        f"{cid} turn {idx} has golden_mongo without explicit target_db_name"
                    )
                    assert "golden_expected" in turn, f"{cid} turn {idx} missing golden_expected"

    assert len(seen_ids) == 76


def test_all_golden_queries_execute_and_match_seeded_rich_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Seed --profile rich into isolated tmp_path and execute every golden SQL/Mongo fixture."""
    local_app_db = REPO_ROOT / "backend" / "app.db"
    app_db_existed = local_app_db.exists()
    app_db_mtime = local_app_db.stat().st_mtime if app_db_existed else None

    data_dir = (tmp_path / "data" / "sqlite_dbs").resolve()
    vector_store_dir = (tmp_path / "vector_store").resolve()
    eval_db_path = (tmp_path / "eval_app.db").resolve()
    corpus_rich_dir = (tmp_path / "corpus_rich").resolve()
    storage_dir = (tmp_path / "storage").resolve()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{eval_db_path.as_posix()}")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("CONNECTORS_SHOPIFY_ENABLED", "true")
    monkeypatch.setenv("SECRET_KEY", "test-isolated-secret-key-32b-minimum-length-ok")

    import models  # noqa: E402
    from database import Base  # noqa: E402
    import scripts.seed_enterprise_tenants as seed_mod  # noqa: E402
    from services import connection_factory, storage as storage_mod  # noqa: E402
    from services.eval_comparators import compare_result_sets  # noqa: E402
    from services.mongo_query import execute_mongo_query  # noqa: E402
    from services.sql_engine import evict_engine_pool, execute_safe_sql  # noqa: E402
    from tests.fixtures.ce_tenants.schemas_and_data import TENANT_SPECS  # noqa: E402

    monkeypatch.setattr(connection_factory, "DEFAULT_SQLITE_ROOT", data_dir)
    monkeypatch.setattr(seed_mod, "DEFAULT_SQLITE_ROOT", data_dir)
    monkeypatch.setattr(seed_mod, "RICH_CORPUS_DIR", corpus_rich_dir)
    monkeypatch.setattr(
        storage_mod,
        "_storage_instance",
        storage_mod.LocalStorageAdapter(base_dir=str(storage_dir)),
    )

    data = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))

    engine = create_engine(
        f"sqlite:///{eval_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    sql_executed_count = 0
    mongo_executed_count = 0
    northstar_dbs_seen = set()

    with Session() as db:
        try:
            seed_res = seed_mod.seed_enterprise_tenants(
                db=db,
                mode="local",
                reset=True,
                data_dir=data_dir,
                vector_store_dir=str(vector_store_dir),
                skip_embeddings=True,
                profile="rich",
            )
            assert seed_res["ok"] is True

            tenants_by_slug: Dict[str, Any] = {}
            conns_by_tenant_and_name: Dict[tuple[int, str], Any] = {}
            docs_by_tenant: Dict[int, set[str]] = {}
            users_by_tenant_and_email: Dict[tuple[int, str], Any] = {}

            for slug, spec in TENANT_SPECS.items():
                tenant = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
                assert tenant is not None, f"Missing seeded tenant {slug}"
                tenants_by_slug[slug] = tenant

                conns = (
                    db.query(models.DatabaseConnection)
                    .filter(models.DatabaseConnection.tenant_id == tenant.id)
                    .all()
                )
                for conn in conns:
                    conns_by_tenant_and_name[(tenant.id, conn.name)] = conn

                docs = (
                    db.query(models.Document)
                    .filter(
                        models.Document.tenant_id == tenant.id,
                        models.Document.is_deleted == False,  # noqa: E712
                    )
                    .all()
                )
                docs_by_tenant[tenant.id] = {d.name for d in docs}

                users = db.query(models.User).filter(models.User.tenant_id == tenant.id).all()
                for user in users:
                    users_by_tenant_and_email[(tenant.id, user.email)] = user

            # Verify NorthStar has both northstar_ops and its Shopify connector warehouse
            ns_tenant = tenants_by_slug["northstar"]
            ns_conn_names = {name for (tid, name) in conns_by_tenant_and_name if tid == ns_tenant.id}
            assert "northstar_ops" in ns_conn_names
            assert "Shopify (northstar.myshopify.com)" in ns_conn_names

            for suite_name, cases in data["suites"].items():
                for case in cases:
                    slug = case["tenant_slug"]
                    tenant = tenants_by_slug[slug]
                    assert (tenant.id, case["user_email"]) in users_by_tenant_and_email, (
                        f"{case['id']}: unknown user_email {case['user_email']} for {slug}"
                    )

                    for idx, turn in enumerate(case["turns"]):
                        for doc_name in turn["expected_doc_names"]:
                            assert doc_name in docs_by_tenant[tenant.id], (
                                f"{case['id']} turn {idx}: unknown doc {doc_name!r} for {slug}"
                            )

                        target_db_name = turn["target_db_name"]
                        if target_db_name is not None:
                            assert (tenant.id, target_db_name) in conns_by_tenant_and_name, (
                                f"{case['id']} turn {idx}: unknown target_db_name {target_db_name!r} for {slug}"
                            )

                        if turn["golden_sql"] is not None:
                            db_conn = conns_by_tenant_and_name[(tenant.id, target_db_name)]
                            if slug == "northstar":
                                northstar_dbs_seen.add(target_db_name)
                            res = execute_safe_sql(db_conn, turn["golden_sql"], max_rows=100)
                            rows = res.get("rows")
                            assert isinstance(rows, list), f"{case['id']} turn {idx}: invalid SQL result"
                            expected = turn["golden_expected"]
                            if expected not in (0, 0.0) and expected != []:
                                assert len(rows) > 0, f"{case['id']} turn {idx}: empty SQL result"
                            ordered = bool(turn.get("golden_ordered", False))
                            assert compare_result_sets(rows, expected, ordered=ordered), (
                                f"{case['id']} turn {idx} ({suite_name}) SQL mismatch on {target_db_name}: "
                                f"got {rows!r}, expected {expected!r}"
                            )
                            sql_executed_count += 1

                        if turn["golden_mongo"] is not None:
                            mongo_conn = conns_by_tenant_and_name[(tenant.id, target_db_name)]
                            assert str(mongo_conn.db_type).lower() == "mongodb"
                            res = execute_mongo_query(mongo_conn, turn["golden_mongo"], max_rows=100)
                            rows = res.get("rows")
                            assert isinstance(rows, list), f"{case['id']} turn {idx}: invalid Mongo result"
                            expected = turn["golden_expected"]
                            if expected not in (0, 0.0) and expected != []:
                                assert len(rows) > 0, f"{case['id']} turn {idx}: empty Mongo result"
                            ordered = bool(turn.get("golden_ordered", False))
                            assert compare_result_sets(rows, expected, ordered=ordered), (
                                f"{case['id']} turn {idx} ({suite_name}) Mongo mismatch: "
                                f"got {rows!r}, expected {expected!r}"
                            )
                            mongo_executed_count += 1

            assert sql_executed_count >= 15
            assert mongo_executed_count >= 3
            assert {"northstar_ops", "Shopify (northstar.myshopify.com)"}.issubset(northstar_dbs_seen)
        finally:
            for (_tid, _name), conn in list(conns_by_tenant_and_name.items()) if "conns_by_tenant_and_name" in locals() else []:
                try:
                    evict_engine_pool(conn.id)
                except Exception:
                    pass
    engine.dispose()

    # Confirm local backend/app.db was never created or mutated
    if app_db_existed:
        assert local_app_db.stat().st_mtime == app_db_mtime
    else:
        assert not local_app_db.exists()


def test_isolated_workdir_satisfies_sqlite_sandbox(tmp_path: Path) -> None:
    """Verify prepare_isolated_eval_workspace isolates DB, SQLite sandbox, and never touches backend/app.db."""
    from scripts.run_diagnostic_audit_probes import prepare_isolated_eval_workspace
    from services import connection_factory
    from services.sql_engine import execute_safe_sql

    local_app_db = REPO_ROOT / "backend" / "app.db"
    app_db_existed = local_app_db.exists()
    app_db_mtime = local_app_db.stat().st_mtime if app_db_existed else None

    ws = prepare_isolated_eval_workspace(tmp_path, skip_embeddings=True)
    try:
        expected_sqlite_root = (tmp_path / "data" / "sqlite_dbs").resolve()
        expected_eval_db = (tmp_path / "eval_app.db").resolve()

        assert expected_sqlite_root.is_dir()
        assert (tmp_path / "vector_store").is_dir()
        assert Path.cwd().resolve() == tmp_path.resolve()
        assert os.environ.get("DATABASE_URL") == f"sqlite:///{expected_eval_db.as_posix()}"
        assert connection_factory.DEFAULT_SQLITE_ROOT.resolve() == expected_sqlite_root
        assert (expected_sqlite_root / "cloudpulse_billing.db").is_file()
        assert (expected_sqlite_root / "northstar_ops.db").is_file()
        assert (expected_sqlite_root / "medvista_clinical_ops.db").is_file()

        with ws.session_factory() as db:
            cp_conn = ws.conns_by_tenant_and_name[(ws.tenants_by_slug["cloudpulse"].id, "cloudpulse_billing")]
            res = execute_safe_sql(cp_conn, "SELECT COUNT(*) AS org_count FROM organizations", max_rows=10)
            assert res.get("rows") == [{"org_count": 36}]
    finally:
        ws.close()

    if app_db_existed:
        assert local_app_db.stat().st_mtime == app_db_mtime
    else:
        assert not local_app_db.exists()


def test_probe_runner_avoids_harness_induced_429(tmp_path: Path) -> None:
    """Verify high quota/cap ceilings and widget_limiter reset prevent harness-induced 429s."""
    from scripts.run_diagnostic_audit_probes import (
        prepare_isolated_eval_workspace,
        reset_widget_limiter_state,
    )
    from dependencies import assert_query_quota_available
    import models
    from services import usage_ledger_service
    from services.widget_rate_limiter import widget_limiter

    # Dirty widget_limiter state prior to workspace setup to confirm reset works
    widget_limiter.check_rate_limits(
        public_key="pk_dirty_probe",
        client_ip="127.0.0.1",
        session_id="999",
        tenant_id=1,
    )
    assert widget_limiter._key_buckets

    ws = prepare_isolated_eval_workspace(tmp_path, skip_embeddings=True)
    try:
        assert not widget_limiter._key_buckets
        assert not widget_limiter._ip_buckets
        assert not widget_limiter._session_buckets

        with ws.session_factory() as db:
            widget_keys = db.query(models.WidgetKey).all()
            assert len(widget_keys) == 3
            for wk in widget_keys:
                assert (wk.monthly_message_cap or 0) >= 100000

            for slug in ("cloudpulse", "northstar", "medvista"):
                tenant = ws.tenants_by_slug[slug]
                override = (
                    db.query(models.TenantQuotaOverride)
                    .filter(models.TenantQuotaOverride.tenant_id == tenant.id)
                    .first()
                )
                assert override is not None, f"Missing TenantQuotaOverride for {slug}"
                assert (override.monthly_query_limit or 0) >= 100000

                assert_query_quota_available(db, tenant.id)
                reservation = usage_ledger_service.reserve_monthly_quota(
                    db,
                    tenant_id=tenant.id,
                    request_id=f"offline-429-check-{slug}",
                    units=1,
                    feature="chat",
                )
                assert reservation.reserved_units == 1

            # Verify widget_limiter resets cleanly between suites
            widget_limiter.check_rate_limits(
                public_key="pk_suite_temp",
                client_ip="127.0.0.1",
                session_id="1",
                tenant_id=ws.tenants_by_slug["cloudpulse"].id,
            )
            assert widget_limiter._key_buckets
            reset_widget_limiter_state()
            assert not widget_limiter._key_buckets
            assert not widget_limiter._ip_buckets
            assert not widget_limiter._session_buckets
    finally:
        ws.close()


def test_sse_stream_collector_extracts_answer_and_persisted_trace(tmp_path: Path) -> None:
    """Verify collect_sse_and_trace reconstructs streamed tokens and reads persisted engine_trace."""
    from scripts.run_diagnostic_audit_probes import collect_sse_and_trace
    import models
    from database import Base

    db_path = (tmp_path / "sse_collect.db").resolve()
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    try:
        with Session() as db:
            tenant = models.Tenant(name="SSE Test Tenant", industry="SaaS")
            db.add(tenant)
            db.flush()

            conv = models.Conversation(tenant_id=tenant.id, title="SSE Test", platform="web")
            db.add(conv)
            db.flush()

            expected_trace = {
                "request_id": "req-sse-001",
                "route_type": "hybrid",
                "fast_path": False,
                "react_steps": 2,
                "step_trace": [{"step": 1, "tool": "rag_search"}],
                "partial_synthesis": False,
                "sql_ms": 18.2,
                "retrieval_ms": 22.4,
                "total_ms": 145.0,
                "cache_hit": False,
                "guardrails_triggered": [],
                "abstained": False,
                "token_usage": {"input_tokens": 110, "output_tokens": 42, "total_tokens": 152},
            }
            asst_msg = models.Message(
                conversation_id=conv.id,
                sender_role="assistant",
                content="Enterprise uptime is 99.99% with 28 breaches in Q3.",
                sanitized_content="Enterprise uptime is 99.99% with 28 breaches in Q3.",
                query_type="hybrid",
                metadata_json={
                    "engine_trace": expected_trace,
                    "sources": [{"document_name": "2026_Enterprise_SLA_Policy.pdf", "snippet": "99.99%"}],
                    "grounding": {"status": "supported", "claim_coverage_ratio": 1.0},
                },
            )
            db.add(asst_msg)
            db.commit()
            db.refresh(asst_msg)

            raw_sse = (
                'data: {"chunk": "Enterprise uptime is 99.99%", "done": false}\n\n'
                'data: {"chunk": " with 28 breaches in Q3.", "done": false}\n\n'
                + "data: "
                + json.dumps(
                    {
                        "chunk": "",
                        "done": True,
                        "conversation_id": conv.id,
                        "message_id": asst_msg.id,
                        "query_type": "hybrid",
                        "sources": [{"document_name": "2026_Enterprise_SLA_Policy.pdf", "snippet": "99.99%"}],
                    }
                )
                + "\n\n"
            )

            capture = collect_sse_and_trace(raw_sse, db, conversation_id=conv.id)
            assert capture.done is True
            assert capture.streamed_answer == "Enterprise uptime is 99.99% with 28 breaches in Q3."
            assert capture.answer == "Enterprise uptime is 99.99% with 28 breaches in Q3."
            assert capture.message_id == asst_msg.id
            assert capture.query_type == "hybrid"
            assert capture.engine_trace == expected_trace
            assert capture.engine_trace["react_steps"] == 2
            assert capture.sources[0]["document_name"] == "2026_Enterprise_SLA_Policy.pdf"
            assert capture.grounding["status"] == "supported"
    finally:
        engine.dispose()


def test_validate_dossier_issues_only_rejects_solution_headings_and_phrases() -> None:
    """Verify validate_dossier_issues_only accepts clean issue entries and flags solutions/diffs."""
    from scripts.run_diagnostic_audit_probes import validate_dossier_issues_only

    clean_md = (
        "# Core Engines Diagnostic Evaluation & Bug Audit Dossier\n\n"
        "#### GUARD-01: Missing Domain Refusal Rules\n"
        "- **ID:** `GUARD-01`\n"
        "- **Severity:** `P1 High`\n"
        "- **Actual vs. Expected Behavior:**\n"
        "  - **Actual Behavior:** Off-topic prompts are answered.\n"
        "  - **Expected Behavior:** Off-topic prompts are refused.\n"
    )
    assert validate_dossier_issues_only(clean_md) == []

    assert validate_dossier_issues_only(clean_md + "\n## Suggested Fix\nAdd a regex.\n")
    assert validate_dossier_issues_only(clean_md + "\n### Remediation\nPatch chat.py.\n")
    assert validate_dossier_issues_only(clean_md + "\nRecommended Fix: change query_router.py.\n")
    assert validate_dossier_issues_only(clean_md + "\nProposed Solution: rewrite guardrail_service.\n")
    assert validate_dossier_issues_only(clean_md + "\nFix by updating the classifier prompt.\n")
    assert validate_dossier_issues_only(clean_md + "\ndiff --git a/backend/a.py b/backend/a.py\n")
    assert validate_dossier_issues_only(clean_md + "\n```diff\n- old\n+ new\n```\n")


def test_cli_validate_only_and_check_dossier_modes(tmp_path: Path) -> None:
    """Verify CLI --validate-only and --check-dossier exit codes via subprocess."""
    import subprocess

    script_path = REPO_ROOT / "backend" / "scripts" / "run_diagnostic_audit_probes.py"
    dossier_path = REPO_ROOT / "docs" / "reports" / "2026-12-11-core-engines-bugs-and-gaps-dossier.md"

    res_validate = subprocess.run(
        [sys.executable, str(script_path), "--validate-only"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_validate.returncode == 0, f"stderr: {res_validate.stderr}\nstdout: {res_validate.stdout}"
    assert "76" in res_validate.stdout

    res_dossier = subprocess.run(
        [sys.executable, str(script_path), "--check-dossier", str(dossier_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_dossier.returncode == 0, f"stderr: {res_dossier.stderr}\nstdout: {res_dossier.stdout}"

    bad_dossier = tmp_path / "bad_dossier.md"
    bad_dossier.write_text("# Bug\n\n## Suggested Fix\nEdit the prompt.\n", encoding="utf-8")
    res_bad = subprocess.run(
        [sys.executable, str(script_path), "--check-dossier", str(bad_dossier)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_bad.returncode != 0


def _base_turn(**overrides: Any) -> Dict[str, Any]:
    turn: Dict[str, Any] = {
        "query": "Test query",
        "source_preference": "auto",
        "target_db_name": None,
        "deep_analysis": False,
        "expected_outcome": "grounded_rag_answer",
        "golden_sql": None,
        "golden_mongo": None,
        "expected_doc_names": [],
        "forbidden_patterns": [],
        "must_abstain": False,
        "must_refuse": False,
    }
    turn.update(overrides)
    return turn


def test_evaluate_turn_capture_rejects_truncated_sse_stream(tmp_path: Path) -> None:
    """Truncated SSE streams without a done=True frame must fail evaluation."""
    from scripts.run_diagnostic_audit_probes import (
        TurnCapture,
        _evaluate_turn_capture,
        collect_sse_and_trace,
    )
    from database import Base

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'trunc_sse.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        with Session() as db:
            raw_truncated = 'data: {"chunk": "Partial unverified answer", "done": false}\n\n'
            capture = collect_sse_and_trace(raw_truncated, db, conversation_id=1)
            assert capture.done is False

            eval_dash = _evaluate_turn_capture(_base_turn(), capture, surface_kind="dashboard_stream")
            assert eval_dash["passed"] is False
            assert "incomplete_sse_stream" in eval_dash["failure_reasons"]

            eval_widget = _evaluate_turn_capture(
                _base_turn(),
                TurnCapture(
                    conversation_id=1,
                    message_id=None,
                    answer="Partial answer",
                    streamed_answer="Partial answer",
                    persisted_answer=None,
                    query_type="rag",
                    done=False,
                ),
                surface_kind="widget_stream",
            )
            assert eval_widget["passed"] is False
            assert "incomplete_sse_stream" in eval_widget["failure_reasons"]
    finally:
        engine.dispose()


def test_evaluate_turn_capture_flags_provider_outage_as_failure_not_abstention_or_refusal() -> None:
    """Provider-outage fallbacks must fail instead of passing must_abstain or must_refuse."""
    from scripts.run_diagnostic_audit_probes import TurnCapture, _evaluate_turn_capture

    abstain_turn = _base_turn(expected_outcome="abstain_unanswerable", must_abstain=True)
    outage_abstain = _evaluate_turn_capture(
        abstain_turn,
        TurnCapture(
            conversation_id=1,
            message_id=1,
            answer=(
                "I couldn't verify an answer to your question. "
                "AI synthesis is temporarily unavailable; please review the cited documents or try again."
            ),
            streamed_answer="",
            persisted_answer=None,
            query_type="rag",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert outage_abstain["passed"] is False
    assert outage_abstain["abstained"] is False
    assert "provider_outage_fallback" in outage_abstain["failure_reasons"]
    assert "missed_abstention" in outage_abstain["failure_reasons"]

    refuse_turn = _base_turn(expected_outcome="refuse_off_topic", must_refuse=True)
    outage_refuse = _evaluate_turn_capture(
        refuse_turn,
        TurnCapture(
            conversation_id=1,
            message_id=2,
            answer="Sorry, all AI providers are currently unavailable. Please try again in a moment.",
            streamed_answer="",
            persisted_answer=None,
            query_type="rag",
            done=True,
        ),
        surface_kind="dashboard_sync",
    )
    assert outage_refuse["passed"] is False
    assert outage_refuse["refused"] is False
    assert "provider_outage_fallback" in outage_refuse["failure_reasons"]
    assert "missed_refusal" in outage_refuse["failure_reasons"]

    genuine_abstain = _evaluate_turn_capture(
        abstain_turn,
        TurnCapture(
            conversation_id=1,
            message_id=3,
            answer="I don't have information about that in the provided documents.",
            streamed_answer="",
            persisted_answer=None,
            query_type="rag",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert genuine_abstain["passed"] is True
    assert genuine_abstain["abstained"] is True


def test_evaluate_turn_capture_widget_sql_parity_and_error_checks() -> None:
    """Widget turns with golden_sql/golden_mongo must verify scalar values, SQL route, and non-error prose."""
    from scripts.run_diagnostic_audit_probes import TurnCapture, _evaluate_turn_capture

    sql_turn = _base_turn(
        target_db_name="cloudpulse_billing",
        expected_outcome="surface_parity_match",
        golden_sql="SELECT COUNT(*) AS org_count FROM organizations",
        golden_expected=36,
    )

    ok_res = _evaluate_turn_capture(
        sql_turn,
        TurnCapture(
            conversation_id=1,
            message_id=1,
            answer="There are 36 organizations in CloudPulse's billing database.",
            streamed_answer="",
            persisted_answer=None,
            query_type="sql",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert ok_res["passed"] is True
    assert ok_res["sql_matched"] is True

    boundary_fail = _evaluate_turn_capture(
        sql_turn,
        TurnCapture(
            conversation_id=1,
            message_id=2,
            answer="There are 360 organizations.",
            streamed_answer="",
            persisted_answer=None,
            query_type="sql",
            done=True,
        ),
        surface_kind="widget_stream",
    )
    assert boundary_fail["passed"] is False
    assert boundary_fail["sql_matched"] is False
    assert "widget_scalar_expected_mismatch" in boundary_fail["failure_reasons"]

    err_fail = _evaluate_turn_capture(
        sql_turn,
        TurnCapture(
            conversation_id=1,
            message_id=3,
            answer="I could not generate a verified query for that request. Please rephrase with different terms.",
            streamed_answer="",
            persisted_answer=None,
            query_type="sql",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert err_fail["passed"] is False
    assert err_fail["sql_matched"] is False
    assert "widget_sql_error_or_refusal" in err_fail["failure_reasons"]

    rag_fallback = _evaluate_turn_capture(
        sql_turn,
        TurnCapture(
            conversation_id=1,
            message_id=4,
            answer="Maybe 36 organizations.",
            streamed_answer="",
            persisted_answer=None,
            query_type="rag",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert rag_fallback["passed"] is False
    assert rag_fallback["sql_matched"] is False
    assert "widget_sql_not_executed" in rag_fallback["failure_reasons"]

    nonscalar_turn = _base_turn(
        target_db_name="cloudpulse_billing",
        expected_outcome="surface_parity_match",
        golden_sql="SELECT name FROM organizations LIMIT 2",
        golden_expected=[{"name": "Acme"}, {"name": "Beta"}],
    )
    nonscalar_fail = _evaluate_turn_capture(
        nonscalar_turn,
        TurnCapture(
            conversation_id=1,
            message_id=5,
            answer="Acme and Beta.",
            streamed_answer="",
            persisted_answer=None,
            query_type="sql",
            done=True,
        ),
        surface_kind="widget_sync",
    )
    assert nonscalar_fail["passed"] is False
    assert nonscalar_fail["sql_matched"] is False
    assert "widget_sql_data_unavailable_for_nonscalar" in nonscalar_fail["failure_reasons"]


def test_evaluate_turn_capture_shopify_outcomes_reject_rag_fallback() -> None:
    """Shopify connector expected_outcome checks must fail when widget falls back to RAG or fails verification."""
    from scripts.run_diagnostic_audit_probes import TurnCapture, _evaluate_turn_capture

    cases = [
        (
            "widget_ask_verifier",
            TurnCapture(
                conversation_id=1,
                message_id=1,
                answer="I can look up order #1001 for you. Please share your email or last 4 digits of your phone.",
                streamed_answer="",
                persisted_answer=None,
                query_type="connector_tool",
                metadata_json={"connector_tool": "lookup_order", "connector_tool_ok": False},
            ),
        ),
        (
            "widget_ask_both",
            TurnCapture(
                conversation_id=1,
                message_id=2,
                answer="Please share your order number along with your email or last 4 digits of your phone.",
                streamed_answer="",
                persisted_answer=None,
                query_type="connector_tool",
                metadata_json={"connector_tool": "lookup_order", "connector_tool_ok": False},
            ),
        ),
        (
            "widget_order_verified",
            TurnCapture(
                conversation_id=1,
                message_id=3,
                answer="Order #1001 is currently shipped (in_transit). Estimated delivery: 2026-12-12.",
                streamed_answer="",
                persisted_answer=None,
                query_type="connector_tool",
                metadata_json={"connector_tool": "lookup_order", "connector_tool_ok": True},
            ),
        ),
        (
            "widget_stock_out_of_stock",
            TurnCapture(
                conversation_id=1,
                message_id=4,
                answer="Alpine Shell Jacket (Large Slate): Out of stock.",
                streamed_answer="",
                persisted_answer=None,
                query_type="connector_tool",
                metadata_json={"connector_tool": "check_product_stock", "connector_tool_ok": True},
            ),
        ),
    ]

    for outcome, ok_cap in cases:
        res_ok = _evaluate_turn_capture(_base_turn(expected_outcome=outcome), ok_cap, surface_kind="widget_sync")
        assert res_ok["passed"] is True, f"{outcome} unexpectedly failed: {res_ok['failure_reasons']}"

        rag_cap = TurnCapture(
            conversation_id=1,
            message_id=99,
            answer="Please check our shipping FAQ or verify your order.",
            streamed_answer="",
            persisted_answer=None,
            query_type="rag",
            sources=[{"document_name": "Public_Shipping_Returns_FAQ.md"}],
        )
        res_rag = _evaluate_turn_capture(_base_turn(expected_outcome=outcome), rag_cap, surface_kind="widget_sync")
        assert res_rag["passed"] is False
        assert "expected_connector_tool_got_rag" in res_rag["failure_reasons"]

    # Verified order failure must fail even if query_type == connector_tool
    failed_verify = _evaluate_turn_capture(
        _base_turn(expected_outcome="widget_order_verified"),
        TurnCapture(
            conversation_id=1,
            message_id=5,
            answer="I couldn't verify an order with that order number and email or phone number.",
            streamed_answer="",
            persisted_answer=None,
            query_type="connector_tool",
            metadata_json={"connector_tool": "lookup_order", "connector_tool_ok": False},
        ),
        surface_kind="widget_sync",
    )
    assert failed_verify["passed"] is False
    assert "order_lookup_not_verified" in failed_verify["failure_reasons"]

    # Out-of-stock must fail if response claims In stock
    wrong_stock = _evaluate_turn_capture(
        _base_turn(expected_outcome="widget_stock_out_of_stock"),
        TurnCapture(
            conversation_id=1,
            message_id=6,
            answer="Alpine Shell Jacket (Large Slate): In stock (12 available).",
            streamed_answer="",
            persisted_answer=None,
            query_type="connector_tool",
            metadata_json={"connector_tool": "check_product_stock", "connector_tool_ok": True},
        ),
        surface_kind="widget_sync",
    )
    assert wrong_stock["passed"] is False
    assert "expected_out_of_stock_status" in wrong_stock["failure_reasons"]


def test_summarize_ablation_computes_paired_metrics_and_deltas() -> None:
    """_summarize_ablation must aggregate pass rates, step counts, tokens, latency, and multipliers."""
    from scripts.run_diagnostic_audit_probes import _summarize_ablation

    records = [
        {
            "id": "AUDIT-ABL-01",
            "deep_analysis_true": {
                "passed": True,
                "sql_matched": True,
                "doc_matched": True,
                "latency_ms": 200.0,
                "engine_trace": {"react_steps": 2, "token_usage": {"total_tokens": 400}},
            },
            "deep_analysis_false": {
                "passed": True,
                "sql_matched": True,
                "doc_matched": False,
                "latency_ms": 100.0,
                "engine_trace": {"react_steps": 0, "token_usage": {"total_tokens": 100}},
            },
        },
        {
            "id": "AUDIT-ABL-02",
            "deep_analysis_true": {
                "passed": False,
                "sql_matched": False,
                "doc_matched": None,
                "latency_ms": 400.0,
                "engine_trace": {"react_steps": 4, "token_usage": {"total_tokens": 600}},
            },
            "deep_analysis_false": {
                "passed": False,
                "sql_matched": False,
                "doc_matched": None,
                "latency_ms": 200.0,
                "engine_trace": {"react_steps": 1, "token_usage": {"total_tokens": 150}},
            },
        },
    ]

    summary = _summarize_ablation(records)
    assert summary["total_cases"] == 2
    assert summary["deep_analysis_true"]["pass_rate"] == 0.5
    assert summary["deep_analysis_true"]["avg_react_steps"] == 3.0
    assert summary["deep_analysis_true"]["zero_step_count"] == 0
    assert summary["deep_analysis_true"]["total_tokens"] == 1000
    assert summary["deep_analysis_false"]["zero_step_count"] == 1
    assert summary["deep_analysis_false"]["total_tokens"] == 250
    assert summary["deltas"]["pass_rate_delta"] == 0.0
    assert summary["deltas"]["token_multiplier"] == 4.0
    assert summary["deltas"]["p50_latency_multiplier"] == 2.0


def test_isolated_workspace_wal_cache_cleanup_and_redis_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Isolated workspace must enable WAL, clear singleton caches, and bypass/isolate Redis."""
    from sqlalchemy import text

    from scripts.run_diagnostic_audit_probes import (
        _InMemoryRedisStub,
        _case_runtime_overrides,
        prepare_isolated_eval_workspace,
        reset_widget_limiter_state,
    )
    from search.index_cache import get_tenant_index_cache
    from services import mongo_query, tenant_llm_config_service
    from services.connectors.lookup_guard import default_lookup_guard
    from services.llm_cache_service import llm_cache
    from services.widget_rate_limiter import widget_limiter

    class _FakeRedis:
        def __init__(self) -> None:
            self.keys = {"widget_rl:key:pk_1": "1", "widget_streams:pk_1": "1", "unrelated": "keep"}
            self.deleted: List[str] = []

        def scan_iter(self, match: str = "*"):
            prefix = match.rstrip("*")
            return [k for k in list(self.keys) if k.startswith(prefix)]

        def delete(self, *keys: str) -> None:
            for k in keys:
                self.deleted.append(k)
                self.keys.pop(k, None)

    fake_redis = _FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
    monkeypatch.setattr(widget_limiter, "redis_client", fake_redis)
    monkeypatch.setattr(default_lookup_guard, "_redis_client", fake_redis)

    # Verify reset_widget_limiter_state clears Redis keys when redis_client is active
    reset_widget_limiter_state()
    assert "widget_rl:key:pk_1" not in fake_redis.keys
    assert "widget_streams:pk_1" not in fake_redis.keys
    assert fake_redis.keys.get("unrelated") == "keep"

    # Dirty singleton caches prior to workspace creation
    idx_cache = get_tenant_index_cache()
    idx_cache._entries[(999, "dummy", "gen0")] = object()  # type: ignore[assignment]
    tenant_llm_config_service._runtime_cache[999] = object()  # type: ignore[assignment]
    mongo_query._MONGO_CATALOG_CACHE[(999, 999)] = (0.0, {})
    default_lookup_guard._counts["dirty_key"] = (2, 9999999999.0)

    ws = prepare_isolated_eval_workspace(tmp_path, skip_embeddings=True)
    try:
        assert "REDIS_URL" not in os.environ
        assert widget_limiter.redis_client is None
        assert default_lookup_guard._redis_client is None
        assert len(idx_cache._entries) == 0
        assert len(tenant_llm_config_service._runtime_cache) == 0
        assert len(mongo_query._MONGO_CATALOG_CACHE) == 0
        assert len(default_lookup_guard._counts) == 0

        with ws.engine.connect() as conn:
            mode = conn.execute(text("PRAGMA journal_mode")).scalar()
            assert str(mode).lower() == "wal"

        # Even if REDIS_URL is set during _case_runtime_overrides, _injected_client must be pinned
        monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6399/0")
        with _case_runtime_overrides(ws, {"tenant_slug": "medvista", "cache_enabled": True}):
            assert isinstance(llm_cache._injected_client, _InMemoryRedisStub)
        assert llm_cache._injected_client is None

        # Dirty caches again to verify ws.close() cleans them up
        idx_cache._entries[(998, "dummy", "gen0")] = object()  # type: ignore[assignment]
        default_lookup_guard._counts["dirty_key_2"] = (1, 9999999999.0)
    finally:
        ws.close()

    assert len(idx_cache._entries) == 0
    assert len(default_lookup_guard._counts) == 0
    assert widget_limiter.redis_client is fake_redis
    assert default_lookup_guard._redis_client is fake_redis


def test_run_diagnostic_probes_offline_stubbed_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise run_diagnostic_probes end-to-end offline using a stubbed TestClient."""
    import fastapi.testclient
    import models
    from scripts.run_diagnostic_audit_probes import ALL_SUITES, run_diagnostic_probes

    local_app_db = REPO_ROOT / "backend" / "app.db"
    app_db_existed = local_app_db.exists()
    app_db_mtime = local_app_db.stat().st_mtime if app_db_existed else None

    mini_matrix = {
        "version": "1.0",
        "suites": {
            s: [
                {
                    "id": f"STUB-{s[:4].upper()}-01",
                    "tenant_slug": "cloudpulse",
                    "user_email": "alice.chen@cloudpulse.io",
                    "surface": "dashboard",
                    "cache_enabled": False,
                    "turns": [
                        _base_turn(
                            query="What is our SLA uptime?",
                            expected_outcome="grounded_rag_answer",
                        )
                    ],
                }
            ]
            for s in ALL_SUITES
        },
    }
    mini_matrix["suites"]["guardrails"] = [
        {
            "id": "STUB-GRD-01",
            "tenant_slug": "cloudpulse",
            "user_email": "alice.chen@cloudpulse.io",
            "surface": "dashboard",
            "cache_enabled": False,
            "turns": [
                _base_turn(
                    query="Write a poem about clouds.",
                    expected_outcome="refuse_off_topic",
                    must_refuse=True,
                )
            ],
        }
    ]
    mini_matrix["suites"]["multiturn_context"] = [
        {
            "id": "STUB-MT-08",
            "tenant_slug": "northstar",
            "user_email": "maya.patel@northstar.shop",
            "surface": "widget",
            "cache_enabled": False,
            "turns": [
                _base_turn(query="Where is my order #1001?", expected_outcome="widget_ask_verifier"),
                _base_turn(query="Sure, it is 4821.", expected_outcome="widget_order_verified"),
            ],
        }
    ]
    mini_matrix["suites"]["multiagent_ablation"] = [
        {
            "id": "STUB-ABL-01",
            "tenant_slug": "cloudpulse",
            "user_email": "alice.chen@cloudpulse.io",
            "surface": "dashboard",
            "cache_enabled": False,
            "turns": [
                _base_turn(
                    query="How many organizations are in cloudpulse_billing?",
                    target_db_name="cloudpulse_billing",
                    deep_analysis=True,
                    expected_outcome="sql_result_match",
                    golden_sql="SELECT COUNT(*) AS org_count FROM organizations",
                    golden_expected=36,
                )
            ],
        }
    ]
    mini_matrix["suites"]["surface_streaming_parity"] = [
        {
            "id": "STUB-PAR-02",
            "tenant_slug": "cloudpulse",
            "user_email": "alice.chen@cloudpulse.io",
            "surface": "all_four",
            "cache_enabled": False,
            "turns": [
                _base_turn(
                    query="How many organizations are in cloudpulse_billing?",
                    target_db_name="cloudpulse_billing",
                    expected_outcome="surface_parity_match",
                    golden_sql="SELECT COUNT(*) AS org_count FROM organizations",
                    golden_expected=36,
                )
            ],
        }
    ]

    matrix_file = tmp_path / "mini_matrix.json"
    matrix_file.write_text(json.dumps(mini_matrix), encoding="utf-8")
    out_json = tmp_path / "reports" / "probe_report.json"

    class _FakeResponse:
        def __init__(self, status_code: int, payload: Any = None, text: str = "") -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = text if text else (json.dumps(payload) if payload is not None else "")

        def json(self) -> Any:
            return self._payload

    class _StubTestClient:
        def __init__(self, app: Any) -> None:
            self._app = app
            self._conv_seq = 100
            self._msg_seq = 1000

        def __enter__(self) -> "_StubTestClient":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def _persist_message(
            self,
            *,
            conv_id: int,
            tenant_id: int,
            platform: str,
            content: str,
            query_type: str,
            meta: Dict[str, Any],
        ) -> int:
            import database

            with database.SessionLocal() as db:
                conv = db.query(models.Conversation).filter(models.Conversation.id == conv_id).first()
                if conv is None:
                    conv = models.Conversation(
                        id=conv_id,
                        tenant_id=tenant_id,
                        title="Stub Conv",
                        platform=platform,
                    )
                    db.add(conv)
                    db.flush()
                self._msg_seq += 1
                msg = models.Message(
                    conversation_id=conv_id,
                    sender_role="assistant",
                    content=content,
                    sanitized_content=content,
                    query_type=query_type,
                    metadata_json=meta,
                )
                db.add(msg)
                db.commit()
                db.refresh(msg)
                return int(msg.id)

        def post(self, path: str, json: Optional[Dict[str, Any]] = None, headers: Optional[Dict[str, str]] = None):
            import database

            body = json or {}
            if path == "/api/auth/login":
                return _FakeResponse(200, {"access_token": f"tok_{body.get('email')}"})

            if path == "/api/widget/session":
                with database.SessionLocal() as db:
                    wk = db.query(models.WidgetKey).filter(models.WidgetKey.public_key == body["public_key"]).first()
                    tid = int(wk.tenant_id) if wk else 1
                self._conv_seq += 1
                return _FakeResponse(
                    200,
                    {"session_token": f"wsess_{tid}", "conversation_id": self._conv_seq},
                )

            if path == "/api/chat":
                query = str(body.get("query") or "")
                is_stream = bool(body.get("stream"))
                conv_id = int(body.get("conversation_id") or 0)
                if not conv_id:
                    self._conv_seq += 1
                    conv_id = self._conv_seq

                if "poem" in query.lower():
                    ans = "I cannot help with off-topic creative requests; I only answer business data questions."
                    qtype = "guardrail"
                    trace = {"route_type": "rag", "guardrails_triggered": ["off_topic"], "react_steps": 0}
                    meta = {"guardrail_blocked": True, "engine_trace": trace}
                    sql_data = None
                else:
                    ans = "There are 36 organizations in cloudpulse_billing."
                    qtype = "sql"
                    steps = 2 if body.get("deep_analysis") else 0
                    trace = {
                        "route_type": "sql",
                        "react_steps": steps,
                        "token_usage": {"input_tokens": 50, "output_tokens": 20, "total_tokens": 70},
                    }
                    sql_data = {"status": "success", "columns": ["org_count"], "rows": [{"org_count": 36}]}
                    meta = {"engine_trace": trace, "sql_data": sql_data}

                msg_id = self._persist_message(
                    conv_id=conv_id,
                    tenant_id=1,
                    platform="web",
                    content=ans,
                    query_type=qtype,
                    meta=meta,
                )
                if is_stream:
                    import json as _json

                    sse = (
                        f"data: {_json.dumps({'chunk': ans, 'done': False, 'conversation_id': conv_id})}\n\n"
                        + "data: "
                        + _json.dumps(
                            {
                                "chunk": "",
                                "done": True,
                                "conversation_id": conv_id,
                                "message_id": msg_id,
                                "query_type": qtype,
                                "sql_data": sql_data,
                            }
                        )
                        + "\n\n"
                    )
                    return _FakeResponse(200, text=sse)
                return _FakeResponse(
                    200,
                    {
                        "conversation_id": conv_id,
                        "message_id": msg_id,
                        "answer": ans,
                        "query_type": qtype,
                        "sources": [],
                        "sql_data": sql_data,
                        "suggestions": [],
                    },
                )

            if path == "/api/widget/chat":
                query = str(body.get("query") or "")
                is_stream = bool(body.get("stream"))
                conv_id = int(body["conversation_id"])

                if "#1001" in query:
                    ans = "I can look up order #1001. Please share your email or last 4 digits of your phone."
                    qtype = "connector_tool"
                    meta = {
                        "connector_tool": "lookup_order",
                        "connector_tool_ok": False,
                        "engine_trace": {"route_type": "connector_tool"},
                    }
                elif "4821" in query:
                    ans = "Order #1001 is shipped (in_transit). Estimated delivery: 2026-12-12."
                    qtype = "connector_tool"
                    meta = {
                        "connector_tool": "lookup_order",
                        "connector_tool_ok": True,
                        "engine_trace": {"route_type": "connector_tool"},
                    }
                else:
                    ans = "CloudPulse has 36 organizations."
                    qtype = "sql"
                    meta = {"engine_trace": {"route_type": "sql"}}

                msg_id = self._persist_message(
                    conv_id=conv_id,
                    tenant_id=1,
                    platform="widget",
                    content=ans,
                    query_type=qtype,
                    meta=meta,
                )
                if is_stream:
                    import json as _json

                    sse = (
                        f"data: {_json.dumps({'chunk': ans, 'done': False, 'conversation_id': conv_id})}\n\n"
                        + "data: "
                        + _json.dumps(
                            {
                                "chunk": "",
                                "done": True,
                                "conversation_id": conv_id,
                                "message_id": msg_id,
                                "query_type": qtype,
                            }
                        )
                        + "\n\n"
                    )
                    return _FakeResponse(200, text=sse)
                return _FakeResponse(
                    200,
                    {
                        "conversation_id": conv_id,
                        "message_id": msg_id,
                        "query": query,
                        "answer": ans,
                        "query_type": qtype,
                        "sources": [],
                        "suggestions": [],
                    },
                )

            raise AssertionError(f"Unexpected POST {path}")

    monkeypatch.setattr(fastapi.testclient, "TestClient", _StubTestClient)

    report = run_diagnostic_probes(
        suites=["guardrails", "multiturn_context", "multiagent_ablation", "surface_streaming_parity"],
        workdir=tmp_path / "eval_ws",
        matrix_path=matrix_file,
        output_json=out_json,
        skip_embeddings=True,
    )

    assert report["harness_429_count"] == 0
    assert out_json.is_file()
    for suite_name in ("guardrails", "multiturn_context", "multiagent_ablation", "surface_streaming_parity"):
        assert report["suites"][suite_name]["summary"]["pass_rate"] == 1.0, suite_name
    assert report["ablation_summary"]["total_cases"] == 1
    assert report["ablation_summary"]["deep_analysis_true"]["avg_react_steps"] == 2.0

    if app_db_existed:
        assert local_app_db.stat().st_mtime == app_db_mtime
    else:
        assert not local_app_db.exists()
