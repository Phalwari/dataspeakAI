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
