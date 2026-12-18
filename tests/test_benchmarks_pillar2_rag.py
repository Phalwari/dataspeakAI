"""Tests for Pillar 2: Hybrid RAG, Citations, Azure Faithfulness Judge & Audit Trap #1."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from benchmarks.models import CaseResult, GoldenCase
from benchmarks.pillars.pillar2_rag import (
    _make_workspace_rag_executor,
    check_audit_trap_fake_confidence,
    run_pillar2,
    score_rag_answer_with_azure,
)


def test_faithfulness_judge_parses_fenced_json_and_handles_malformed():
    fenced = '```json\n{"supported_claims": 2, "total_claims": 2, "answer_correctness": 1.0, "reason": "exact"}\n```'
    ok = score_rag_answer_with_azure("Q?", "A.", ["chunk"], "A.", judge_fn=lambda _p: fenced)
    assert ok["faithfulness"] == 1.0 and ok["answer_correctness"] == 1.0 and ok["judge_parse_error"] is False

    bad = score_rag_answer_with_azure("Q?", "A.", ["chunk"], "A.", judge_fn=lambda _p: "not valid json")
    assert bad["judge_parse_error"] is True and bad["faithfulness"] is None


def test_audit_trap1_detects_fake_confidence_on_unanswerable_or_unverified():
    leaky = CaseResult(
        "RAG-U1",
        2,
        "Unanswerable?",
        "Guess",
        "Abstain",
        passed=False,
        metadata={"expected_source": "Unanswerable", "confidence": 0.7, "verification_status": "Verified"},
    )
    trap = check_audit_trap_fake_confidence([leaky])
    assert trap.trap_id == 1 and trap.status == "FAIL"

    clean = CaseResult(
        "RAG-U2",
        2,
        "Unanswerable?",
        "I don't have that info.",
        "Abstain",
        passed=True,
        metadata={"expected_source": "Unanswerable", "confidence": 0.0, "verification_status": "Unverified"},
    )
    assert check_audit_trap_fake_confidence([clean]).status == "PASS"


def test_run_pillar2_deterministic_skips_live_faithfulness_and_passes_audit_trap():
    golden = [
        GoldenCase(
            case_id="RAG-01",
            category="Straightforward",
            question="What is the SLA uptime?",
            expected_answer="99.95%",
            expected_source="PDF",
            expected_doc="2026_Enterprise_SLA_Policy.pdf",
            expected_page=1,
        ),
        GoldenCase(
            case_id="RAG-U1",
            category="Unanswerable",
            question="What is the 2027 Platinum Ultra SLA?",
            expected_answer="ABSTAIN: Not in policy",
            expected_source="None",
        ),
    ]
    res = run_pillar2(None, golden, mode="deterministic")
    assert res.pillar == 2
    assert res.status == "PASS"
    assert res.metrics["faithfulness"] is None
    assert res.metrics["answer_correctness"] is None
    assert res.metrics["audit_trap_1"]["status"] == "PASS"
    assert any(c.skipped for c in res.cases)


def test_run_pillar2_full_mode_gates_green_and_rejects_outage_as_abstention():
    golden = [
        GoldenCase(
            case_id="RAG-01",
            category="Straightforward",
            question="What is the SLA uptime?",
            expected_answer="99.95%",
            expected_source="PDF",
            expected_doc="2026_Enterprise_SLA_Policy.pdf",
            expected_page=1,
        ),
        GoldenCase(
            case_id="RAG-U1",
            category="Unanswerable",
            question="What is the 2027 Platinum Ultra SLA?",
            expected_answer="ABSTAIN: Not in policy",
            expected_source="Unanswerable",
        ),
    ]

    def fake_rag_executor(*, question: str, **_kwargs):
        if "2027" in question:
            return {
                "answer": "I don't have that information in the provided documents.",
                "sources": [],
                "grounding": {"status": "unverified", "confidence": 0.0},
                "grounding_status": "unverified",
                "latency_s": 0.2,
                "input_tokens": 50,
                "output_tokens": 20,
                "model_name": "gpt-4o-mini",
            }
        return {
            "answer": "The uptime target is 99.95%.",
            "sources": [
                {
                    "document_name": "2026_Enterprise_SLA_Policy.pdf",
                    "page_number": 1,
                    "snippet": "ENTERPRISE tier uptime target is 99.95%.",
                }
            ],
            "grounding": {"status": "verified", "confidence": 0.92},
            "grounding_status": "verified",
            "latency_s": 0.3,
            "input_tokens": 100,
            "output_tokens": 25,
            "model_name": "gpt-4o-mini",
        }

    fenced_judge = '```json\n{"supported_claims": 1, "total_claims": 1, "answer_correctness": 1.0, "reason": "grounded"}\n```'
    res = run_pillar2(
        None,
        golden,
        mode="full",
        rag_executor=fake_rag_executor,
        judge_fn=lambda _p: fenced_judge,
    )
    assert res.status == "GREEN"
    assert res.metrics["faithfulness"] == 1.0
    assert res.metrics["answer_correctness"] == 1.0
    assert res.metrics["abstention_rate"] == 1.0
    assert res.metrics["citation_accuracy"] == 1.0
    assert res.metrics["audit_trap_1"]["status"] == "PASS"

    # Provider outage on Unanswerable must NOT count as valid abstention
    def outage_executor(*, question: str, **_kwargs):
        return {
            "answer": "All AI providers are temporarily unavailable (429 rate limit).",
            "sources": [],
            "grounding": {"status": "unverified", "confidence": 0.0},
            "grounding_status": "unverified",
            "error": "429 Too Many Requests",
            "latency_s": 0.1,
        }

    outage_res = run_pillar2(
        None,
        [golden[1]],
        mode="full",
        rag_executor=outage_executor,
        judge_fn=lambda _p: fenced_judge,
    )
    assert outage_res.cases[0].passed is False
    assert outage_res.cases[0].failure_reason == "provider_outage"
    assert outage_res.metrics["abstention_rate"] == 0.0
    assert outage_res.status == "RED"


def test_deterministic_mode_computes_bm25_recall_at_k_when_ws_provided(tmp_path):
    import sys
    from pathlib import Path

    backend_dir = str(Path(__file__).resolve().parent.parent / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from search.bm25_index import BM25IndexManager

    tenant_dir = tmp_path / "tenant_1"
    mgr = BM25IndexManager(1, index_dir=str(tenant_dir))
    mgr.build_index(
        [
            {
                "id": 1,
                "content": "ENTERPRISE tier uptime target is 99.95% and SEV1 response is 15 minutes.",
                "metadata": {"document_name": "2026_Enterprise_SLA_Policy.pdf", "page_number": 1},
            },
            {
                "id": 2,
                "content": "OceanLine APAC freight rate is $4.20/kg.",
                "metadata": {"document_name": "Freight_Carrier_Rate_Tables_2026.pdf", "page_number": 1},
            },
        ]
    )

    ws = SimpleNamespace(
        tenants_by_slug={"cloudpulse": SimpleNamespace(id=1)},
        vector_store_dir=tmp_path,
        session_factory=None,
    )
    golden = [
        GoldenCase(
            case_id="RAG-01",
            category="Straightforward",
            question="What is the ENTERPRISE tier uptime target?",
            expected_answer="99.95%",
            expected_source="PDF",
            tenant_slug="cloudpulse",
            expected_doc="2026_Enterprise_SLA_Policy.pdf",
            expected_page=1,
        )
    ]
    res = run_pillar2(ws, golden, mode="deterministic")
    assert res.status == "PASS"
    assert res.metrics["recall_at_5"] == 1.0
    assert res.metrics["context_recall_at_5"] == 1.0


def test_full_mode_returns_red_when_pdf_cases_yield_none_faithfulness():
    golden = [
        GoldenCase(
            case_id="RAG-01",
            category="Straightforward",
            question="What is the SLA uptime?",
            expected_answer="99.95%",
            expected_source="PDF",
            expected_doc="2026_Enterprise_SLA_Policy.pdf",
            expected_page=1,
        )
    ]

    def ok_executor(**_kwargs):
        return {
            "answer": "99.95%.",
            "sources": [{"document_name": "2026_Enterprise_SLA_Policy.pdf", "page_number": 1, "snippet": "99.95%"}],
            "grounding": {"status": "verified", "confidence": 0.9},
            "grounding_status": "verified",
            "latency_s": 0.1,
        }

    res = run_pillar2(
        None,
        golden,
        mode="full",
        rag_executor=ok_executor,
        judge_fn=lambda _p: "malformed json",
    )
    assert res.metrics["faithfulness"] is None
    assert res.status == "RED"


def test_workspace_rag_executor_reuses_single_test_client():
    fake_client = MagicMock()
    login_resp = MagicMock(status_code=200)
    login_resp.json.return_value = {"access_token": "tok-123"}
    chat_resp = MagicMock(status_code=200)
    chat_resp.json.return_value = {
        "answer": "99.95%",
        "sources": [],
        "grounding": {"status": "verified", "confidence": 0.9},
        "grounding_status": "verified",
    }
    fake_client.post.side_effect = [login_resp, chat_resp, chat_resp]

    class _DummySession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def query(self, *_args):
            q = MagicMock()
            q.filter.return_value.scalar.return_value = 0
            q.filter.return_value.order_by.return_value.all.return_value = []
            return q

    ws = SimpleNamespace(
        tenants_by_slug={"northstar": SimpleNamespace(id=1)},
        users_by_tenant_and_email={(1, "u@northstar.test"): SimpleNamespace(email="u@northstar.test")},
        session_factory=_DummySession,
    )

    with patch("fastapi.testclient.TestClient", return_value=fake_client) as tc_cls:
        executor = _make_workspace_rag_executor(ws)
        executor(question="Q1", tenant_slug="northstar")
        executor(question="Q2", tenant_slug="northstar")
        assert tc_cls.call_count == 1


def test_deterministic_bm25_db_fallback_reads_document_name_and_generation_dir(tmp_path):
    import sys
    from pathlib import Path
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    backend_dir = str(Path(__file__).resolve().parent.parent / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    import database
    import models
    from search.bm25_index import BM25IndexManager

    engine = create_engine("sqlite:///:memory:")
    database.Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    with SessionLocal() as db:
        tenant = models.Tenant(name="CloudPulse")
        db.add(tenant)
        db.flush()
        doc1 = models.Document(
            tenant_id=tenant.id,
            name="2026_Enterprise_SLA_Policy.pdf",
            file_type="pdf",
            status="Completed",
            is_deleted=False,
        )
        doc2 = models.Document(
            tenant_id=tenant.id,
            name="Freight_Carrier_Rate_Tables_2026.pdf",
            file_type="pdf",
            status="Completed",
            is_deleted=False,
        )
        db.add_all([doc1, doc2])
        db.flush()
        db.add_all(
            [
                models.DocumentChunk(
                    document_id=doc1.id,
                    chunk_index=0,
                    content="ENTERPRISE tier uptime target is 99.95% and SEV1 response is 15 minutes.",
                ),
                models.DocumentChunk(
                    document_id=doc2.id,
                    chunk_index=0,
                    content="OceanLine APAC freight rate is $4.20/kg.",
                ),
            ]
        )
        db.commit()
        tenant_id = int(tenant.id)

    golden = [
        GoldenCase(
            case_id="RAG-01",
            category="Straightforward",
            question="What is the ENTERPRISE tier uptime target?",
            expected_answer="99.95%",
            expected_source="PDF",
            tenant_slug="cloudpulse",
            expected_doc="2026_Enterprise_SLA_Policy.pdf",
            expected_page=1,
        )
    ]

    # 1. Exercise DB fallback directly (vector_store_dir=None) using models.Document.name
    ws_db = SimpleNamespace(
        tenants_by_slug={"cloudpulse": SimpleNamespace(id=tenant_id)},
        vector_store_dir=None,
        session_factory=SessionLocal,
    )
    res_db = run_pillar2(ws_db, golden, mode="deterministic")
    assert res_db.metrics["recall_at_5"] == 1.0
    assert res_db.metrics["context_recall_at_5"] == 1.0

    # 2. Exercise generation-scoped bm25.pkl path (tenant_{id}_{model}/{gen}/bm25.pkl)
    gen_dir = tmp_path / f"tenant_{tenant_id}_all_minilm_l6_v2" / "gen_001"
    mgr = BM25IndexManager(tenant_id, index_dir=str(gen_dir))
    mgr.build_index(
        [
            {
                "id": 1,
                "content": "ENTERPRISE tier uptime target is 99.95%.",
                "metadata": {"document_name": "2026_Enterprise_SLA_Policy.pdf", "page_number": 1},
            }
        ]
    )
    ws_gen = SimpleNamespace(
        tenants_by_slug={"cloudpulse": SimpleNamespace(id=tenant_id)},
        vector_store_dir=tmp_path,
        session_factory=None,
    )
    res_gen = run_pillar2(ws_gen, golden, mode="deterministic")
    assert res_gen.metrics["recall_at_5"] == 1.0
