"""Regressions for the 2026-12-10 production QA report: grounding (H2, H3, L3, L5, L6),
knowledge-gap capture (H3) and usage counting (M4)."""

import time
from datetime import datetime, timedelta, timezone

import pytest

import auth
import models
from routers.chat import strip_suggested_followups, tables_used_in_sql
from services import knowledge_gap_service as kgs
from services import usage_ledger_service
from services.citation_service import (
    CitationService,
    _dedupe_citations,
    _numbers_match,
    verify_numerical_and_negation,
)
from services.database_connection_service import DatabaseConnectionService
from services.guardrail_service import enforce_output_policy


OVERDUE_ROWS = [
    {"organization": "Alps Insure", "overdue_total": 52831.149999999994},
    {"organization": "Hooli Labs", "overdue_total": 24000.0},
    {"organization": "Zenith", "overdue_total": 23041.39},
    {"organization": "Globex", "overdue_total": 21391.58},
    {"organization": "Delta", "overdue_total": 19652.21},
]
OVERDUE_EVIDENCE = [
    {
        "source": "cloudpulse_billing",
        "query_summary": "SELECT organization, SUM(amount) AS overdue_total FROM invoices ...",
        "columns": ["organization", "overdue_total"],
        "rows": OVERDUE_ROWS,
        "row_count": 5,
    }
]


# ---------------------------------------------------------------------------
# H2 / L3: numeric matching and float serialization
# ---------------------------------------------------------------------------

def test_numbers_match_accepts_display_rounding_of_float_noise():
    assert _numbers_match("52,831.15", 52831.149999999994)
    assert _numbers_match("$52,831.15", "52831.149999999994")
    assert _numbers_match("24,000", 24000.0)
    assert _numbers_match("52831.15", "52831.1500000001")


def test_numbers_match_rejects_different_values():
    assert not _numbers_match("52,831.16", 52831.149999999994)
    assert not _numbers_match("999,999", 125000)
    assert not _numbers_match("Q1 2024", 2024)


def test_numeric_claim_against_float_evidence_is_not_a_contradiction():
    ok, err = verify_numerical_and_negation(
        "Alps Insure owes **$52,831.15** in overdue invoices.",
        "Row: organization=Alps Insure, overdue_total=52831.149999999994",
    )
    assert ok, err


def test_sql_rows_serialize_without_float_noise():
    from decimal import Decimal

    assert DatabaseConnectionService._serialize_value(52831.149999999994) == 52831.15
    assert DatabaseConnectionService._serialize_value(Decimal("265419.29")) == 265419.29
    assert DatabaseConnectionService._serialize_value(float("nan")) != DatabaseConnectionService._serialize_value(1.0)


def test_sql_answer_with_rounded_figures_is_supported_and_not_withheld():
    answer = (
        "The top 5 organizations with overdue invoices are:\n\n"
        "- **Alps Insure**: $52,831.15\n"
        "- **Hooli Labs**: $24,000.00\n"
        "- **Zenith**: $23,041.39\n"
        "- **Globex**: $21,391.58\n"
        "- **Delta**: $19,652.21\n\n"
        "Consider prioritising collection outreach for these accounts."
    )
    res = CitationService().verify_grounding(
        response_text=answer, retrieved_chunks=[], structured_evidence=OVERDUE_EVIDENCE
    )
    assert res["has_contradiction"] is False, res["contradicted_claims"]
    assert res["grounding_status"] == "supported"
    # The advice sentence has no figures and no overlap with the rows: not counted.
    assert all("collection outreach" not in c["claim"] for c in res["claims"])
    policy = enforce_output_policy(answer, res, structured_evidence=OVERDUE_EVIDENCE, mode="enforce")
    assert policy["blocked"] is False


def test_sql_disclaimer_names_query_results_not_documents():
    res = CitationService().verify_grounding(
        response_text="Alps Insure owes $52,831.15 while Hooli Labs owes $11,000 in overdue invoices.",
        retrieved_chunks=[],
        structured_evidence=OVERDUE_EVIDENCE,
    )
    assert res["has_low_confidence"] is True
    assert "query results" in res["disclaimer"]
    assert "indexed source documents" not in res["disclaimer"]


# ---------------------------------------------------------------------------
# H2: output policy keeps every verified row and drops dangling lead-ins
# ---------------------------------------------------------------------------

def test_enforce_output_policy_keeps_all_rows_and_drops_dangling_lead_in():
    grounding = {
        "has_contradiction": True,
        "claims": [
            {"claim": "The combined total of all overdue invoices is $265,419.29.", "is_grounded": True},
            {"claim": "The top 3 organizations with the highest overdue amounts are:", "is_grounded": True},
            {"claim": "organization is Zenith, overdue_total is 23041.39.", "is_grounded": True},
            {"claim": "Alps Insure owes $99,999.", "is_grounded": False},
        ],
    }
    res = enforce_output_policy("ignored", grounding, structured_evidence=OVERDUE_EVIDENCE, mode="enforce")
    answer = res["answer"]
    assert res["blocked"] is True
    for row in OVERDUE_ROWS:
        assert row["organization"] in answer
    assert "52,831.15" in answer and "52831.149999999994" not in answer
    assert "$265,419.29" in answer
    assert "highest overdue amounts are:" not in answer
    assert "99,999" not in answer
    # No line (other than the table intro) ends with a dangling colon.
    dangling = [ln for ln in answer.splitlines() if ln.strip().endswith(":") and "Verified query results" not in ln]
    assert dangling == []


# ---------------------------------------------------------------------------
# H3: embedding deadline falls back to lexical grounding, not "unverified"
# ---------------------------------------------------------------------------

class _SlowEmbeddings:
    def embed_documents(self, texts):
        time.sleep(0.5)
        return [[0.1, 0.2, 0.3] for _ in texts]


def test_grounding_deadline_uses_lexical_fallback(monkeypatch):
    monkeypatch.setenv("GROUNDING_DEADLINE_SECONDS", "0.05")
    chunks = [{
        "id": 1,
        "content": "CloudPulse guarantees 99.95% monthly uptime for Enterprise customers under the SLA.",
        "score": 0.9,
        "metadata": {"source": "SLA_Policy.pdf", "page_number": 2, "document_id": 7},
    }]
    res = CitationService().verify_grounding(
        response_text="CloudPulse guarantees 99.95% monthly uptime for Enterprise customers.",
        retrieved_chunks=chunks,
        embedding_model=_SlowEmbeddings(),
    )
    assert res["grounding_status"] != "unverified"
    assert res["grounding_status"] == "supported"
    assert res["unverified_reason"] is None
    assert res["grounding_method"] == "lexical_fallback"
    assert "embedding service unavailability" not in (res["disclaimer"] or "")


def test_grounding_deadline_default_is_four_seconds(monkeypatch):
    import inspect
    from services import citation_service

    monkeypatch.delenv("GROUNDING_DEADLINE_SECONDS", raising=False)
    assert '"GROUNDING_DEADLINE_SECONDS", "4"' in inspect.getsource(citation_service.CitationService.verify_grounding)


def test_knowledge_gap_skips_infrastructure_unverified():
    assert kgs.should_capture(
        False, "unverified", True, "Grounding verification unavailable: Grounding embedding budget exceeded"
    ) is None
    assert kgs.should_capture(False, "unverified", True, "Read timed out") is None
    # Knowledge abstentions and unsupported answers are still captured.
    assert kgs.should_capture(True, "unverified", True, "Grounding verification unavailable: x") == "abstained"
    assert kgs.should_capture(False, "unsupported", True, None) == "unsupported"
    # No reason given keeps the previous behaviour.
    assert kgs.should_capture(False, "unverified", True) == "unverified"


def test_schedule_gap_capture_passes_unverified_reason(monkeypatch):
    calls = []
    monkeypatch.setattr(kgs, "run_capture_in_new_session", lambda *a, **k: calls.append(a))
    assert kgs.schedule_gap_capture(
        tenant_id=1, question="What uptime does CloudPulse guarantee?", source_channel="widget",
        abstained=False, grounding_status="unverified", had_rag_evidence=True,
        unverified_reason="Grounding verification unavailable: Grounding embedding budget exceeded",
    ) is None
    assert calls == []


# ---------------------------------------------------------------------------
# L5 / L4 / L6
# ---------------------------------------------------------------------------

def test_strip_suggested_followups_removes_block_and_keeps_answer():
    text = (
        "Total overdue is **$265,419.29**.\n\n"
        "**Suggested Follow-ups:**\n"
        "1. Which organizations owe the most?\n"
        "2. How has this changed since last month?\n\n"
        "Let me know if you need more."
    )
    stripped = strip_suggested_followups(text)
    assert "Suggested Follow-ups" not in stripped
    assert "Which organizations owe the most?" not in stripped
    assert stripped.startswith("Total overdue is **$265,419.29**.")
    assert stripped.endswith("Let me know if you need more.")
    assert strip_suggested_followups("No follow-ups here.") == "No follow-ups here."


def test_tables_used_in_sql_ignores_ctes():
    sql = (
        "WITH overdue AS (SELECT * FROM invoices WHERE status = 'OVERDUE') "
        "SELECT o.name, SUM(v.amount) FROM overdue v JOIN organizations o ON o.id = v.org_id GROUP BY o.name"
    )
    assert tables_used_in_sql(sql) == ["invoices", "organizations"]


def test_citations_are_deduped_by_document_and_page():
    chunk = {
        "id": 3,
        "content": (
            "The Reliability Benchmark reports 99.95% uptime. Enterprise customers receive SLA credits. "
            "Credits are applied to the next invoice."
        ),
        "score": 0.8,
        "metadata": {"source": "Reliability_Benchmark.pdf", "page_number": 1, "document_id": 11},
    }

    class _Boom:
        def embed_documents(self, texts):
            raise RuntimeError("offline")

    res = CitationService().verify_grounding(
        response_text="The Reliability Benchmark reports 99.95% uptime for enterprise plans.",
        retrieved_chunks=[chunk],
        embedding_model=_Boom(),
    )
    names = [(c.document_name, c.page_number) for c in res["citations"]]
    assert names == [("Reliability_Benchmark.pdf", 1)]

    dupes = [
        {"document_id": 1, "document_name": "A.pdf", "page_number": 1},
        {"document_id": 1, "document_name": "A.pdf", "page_number": 1},
        {"document_id": 1, "document_name": "A.pdf", "page_number": 2},
        {"document_id": None, "document_name": "B.pdf", "page_number": None},
        {"document_id": None, "document_name": "b.pdf", "page_number": None},
    ]
    assert len(_dedupe_citations(dupes)) == 3


# ---------------------------------------------------------------------------
# M4: record_chat_request writes one QueryLog and one settled ledger entry
# ---------------------------------------------------------------------------

def _tenant_user(db):
    tenant = models.Tenant(name="QA Usage Org", plan="starter")
    db.add(tenant)
    db.flush()
    user = models.User(
        email="qa-usage@test.io",
        full_name="QA Usage",
        hashed_password=auth.get_password_hash("StrongPass123!"),
        tenant_id=tenant.id,
        role="Admin",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    return tenant, user


def test_record_chat_request_uses_measured_tokens(isolated_db):
    tenant, user = _tenant_user(isolated_db)
    started = datetime.now(timezone.utc) - timedelta(seconds=2)
    isolated_db.add_all([
        models.LlmRequestUsage(
            request_id="llm-1", tenant_id=tenant.id, user_id=user.id, provider="gemini",
            feature="rag_chat", requested_model="gemini-2.5-flash", status="success",
            input_tokens=400, output_tokens=100, total_tokens=500,
        ),
        models.LlmRequestUsage(
            request_id="llm-2", tenant_id=tenant.id, user_id=user.id, provider="gemini",
            feature="query_rewrite", status="success", input_tokens=50, output_tokens=10, total_tokens=60,
        ),
    ])
    isolated_db.commit()

    log = usage_ledger_service.record_chat_request(
        isolated_db,
        tenant_id=tenant.id,
        user_id=user.id,
        natural_query="What uptime does CloudPulse guarantee?",
        started_at=started,
        route_type="rag",
        estimated_input_tokens=9,
        estimated_output_tokens=9,
    )
    assert log is not None
    logs = isolated_db.query(models.QueryLog).filter_by(tenant_id=tenant.id).all()
    assert len(logs) == 1
    assert logs[0].tokens_used == 560
    assert logs[0].rows_returned is None
    assert logs[0].source == "chat"

    entries = isolated_db.query(models.UsageLedgerEntry).filter_by(tenant_id=tenant.id).all()
    assert len(entries) == 1
    assert entries[0].is_estimated is False
    assert entries[0].provider_total_tokens == 560
    assert entries[0].outcome == "completed"
    assert entries[0].billable_units == 1

    summary = usage_ledger_service.get_usage_summary(isolated_db, tenant.id)
    assert summary["measured_tokens"] == 560
    assert usage_ledger_service.count_period_queries(isolated_db, tenant.id) == 1


def test_record_chat_request_falls_back_to_estimate_and_logs_sql(isolated_db):
    tenant, user = _tenant_user(isolated_db)
    usage_ledger_service.record_chat_request(
        isolated_db,
        tenant_id=tenant.id,
        user_id=user.id,
        natural_query="Total overdue invoices?",
        started_at=datetime.now(timezone.utc),
        route_type="sql",
        generated_sql="SELECT SUM(amount) FROM invoices",
        rows_returned=1,
        execution_time_ms=12.5,
        estimated_input_tokens=120,
        estimated_output_tokens=30,
    )
    log = isolated_db.query(models.QueryLog).filter_by(tenant_id=tenant.id).one()
    assert log.generated_sql.startswith("SELECT")
    assert log.rows_returned == 1
    assert log.tokens_used == 150
    entry = isolated_db.query(models.UsageLedgerEntry).filter_by(tenant_id=tenant.id).one()
    assert entry.is_estimated is True
    assert entry.provider_total_tokens == 150


def test_dashboard_chat_logs_exactly_one_query(isolated_app, isolated_db, mock_llm_gateway):
    tenant, user = _tenant_user(isolated_db)
    tok = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=timedelta(minutes=30),
    )
    res = isolated_app.post(
        "/api/chat",
        json={"query": "hello there", "stream": False},
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert res.status_code == 200, res.text
    assert isolated_db.query(models.QueryLog).filter_by(tenant_id=tenant.id).count() == 1
    assert isolated_db.query(models.UsageLedgerEntry).filter_by(tenant_id=tenant.id).count() == 1


def test_citation_snippets_hide_table_and_figure_placeholders():
    from routers.chat import build_grounded_rag_context
    from services.citation_service import _display_snippet

    assert "[[" not in _display_snippet("Uptime is 99.95% [[TABLE_REF_3]] per [[FIGURE_REF_12]] the SLA.")
    _, cits = build_grounded_rag_context(
        [{"content": "Uptime 99.95% [[TABLE_REF_1]] for Enterprise.", "score": 0.9, "metadata": {"source": "SLA.pdf"}}],
        None,
    )
    assert cits[0].snippet == "Uptime 99.95% for Enterprise."
