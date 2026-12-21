"""Audit Track 3 tests: CitationService calibration, contradiction fixes & hard abstention (RAG-05, GUARD-03, GUARD-05)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from services.citation_service import (
    CitationService,
    NEGATION_TOKENS,
    extract_numbers_and_dates,
    verify_numerical_and_negation,
)
from services.guardrail_service import enforce_output_policy


def test_single_digit_and_word_boundary_numeric_verification():
    ok1, reason1 = verify_numerical_and_negation(
        "Delivered in 9 business days.",
        "Delivered in 5 business days.",
    )
    assert ok1 is False
    assert reason1 is not None

    ok2, reason2 = verify_numerical_and_negation(
        "Limit is $10.",
        "Revenue reached 100 units in 2010.",
    )
    assert ok2 is False
    assert reason2 is not None

    ok3, reason3 = verify_numerical_and_negation(
        "Cost is $100.",
        "Includes 1 seat.",
    )
    assert ok3 is False
    assert reason3 is not None


def test_no_false_contradiction_on_calendar_percent_or_benign_negation():
    ok1, reason1 = verify_numerical_and_negation(
        "In Q3 2026 the delay rate was 42.86%.",
        "quarter=2026-Q3, delay_rate=0.4286",
    )
    assert ok1 is True, reason1

    ok2, reason2 = verify_numerical_and_negation(
        "There is no SLA credit for Starter tier.",
        "Starter tier SLA credit: 0%",
    )
    assert ok2 is True, reason2


def test_enforce_output_policy_hard_abstains_on_unsupported_or_error():
    res = enforce_output_policy(
        "Fabricated executive claim.",
        {"status": "unsupported", "claim_coverage_ratio": 0.0, "has_contradiction": False},
    )
    assert res["blocked"] is True
    assert res["reason"] == "output_unsupported_abstention"
    assert "Fabricated" not in res["answer"]

    res_err = enforce_output_policy(
        "Unverified answer after exception.",
        {},
        grounding_failed=True,
    )
    assert res_err["blocked"] is True
    assert res_err["reason"] == "output_unsupported_abstention"
    assert "Unverified answer" not in res_err["answer"]


def test_negative_predicates_and_month_calendar_equivalence():
    for token in ("ineligible", "excluded", "prohibited", "exempt", "denied", "rejected", "unable", "lacks"):
        assert token in NEGATION_TOKENS

    ok, reason = verify_numerical_and_negation(
        "Billing spike occurred in September 2026 with 25.23% churn.",
        "month=2026-09, churn_rate=0.2523",
    )
    assert ok is True, reason

    # Benign descriptive negations should not trigger polarity mismatch
    ok_benign, reason_benign = verify_numerical_and_negation(
        "Overall revenue grew steadily with no region significantly lagging behind.",
        "Overall revenue grew steadily across all regions.",
    )
    assert ok_benign is True, reason_benign

    # Single-digit integers 2-9 are extracted
    nums = extract_numbers_and_dates("Window is 7 days with 3 retries.")
    assert "7" in nums
    assert "3" in nums


def test_no_cross_chunk_numeric_union_masking():
    class _MockEmbed:
        def embed_documents(self, texts):
            return [[1.0, 0.0] for _ in texts]

    svc = CitationService()
    chunks = [
        {"content": "Alpha plan costs $50 per month.", "metadata": {"source": "plans.md", "page_number": 1}},
        {"content": "Beta plan includes 12 seats per team.", "metadata": {"source": "plans.md", "page_number": 2}},
    ]
    res = svc.verify_grounding(
        response_text="Alpha plan costs $50 per month and includes 12 seats per team.",
        retrieved_chunks=chunks,
        embedding_model=_MockEmbed(),
    )
    # Cross-chunk union must NOT mask missing number ("12") from matched chunk.
    assert res["has_contradiction"] is True
    assert res["grounding_status"] == "unsupported"


def test_sql_only_fast_path_tight_lexical_threshold():
    svc = CitationService()
    structured = [
        {
            "source": "sales_db",
            "columns": ["region", "revenue"],
            "rows": [{"region": "West", "revenue": 1000}],
            "row_count": 1,
        }
    ]
    # Only 1-word overlap ("revenue") with a long fabricated claim must NOT be marked supported
    res = svc.verify_grounding(
        response_text="The enterprise board approved an acquisition strategy driving global revenue expansion across Europe.",
        retrieved_chunks=[],
        structured_evidence=structured,
    )
    assert res["grounding_status"] != "supported"


def test_enforce_output_policy_masks_pii_in_fallback_rows_table():
    res = enforce_output_policy(
        "Customer john@example.com has SSN 123-45-6789.",
        {"grounding_status": "supported", "has_contradiction": True, "claims": []},
        structured_evidence=[
            {
                "source": "users",
                "columns": ["name", "email", "ssn"],
                "rows": [{"name": "John Doe", "email": "john@example.com", "ssn": "123-45-6789"}],
                "row_count": 1,
            }
        ],
    )
    assert res["blocked"] is True
    assert "john@example.com" not in res["answer"]
    assert "123-45-6789" not in res["answer"]


def test_verify_grounding_explicit_abstention_fails_closed():
    svc = CitationService()
    res = svc.verify_grounding(
        answer=(
            "The provided documents do not contain any information about a "
            "Platinum Ultra tier or its uptime target / SEV1 SLA."
        ),
        retrieved_chunks=[
            {
                "content": "ENTERPRISE tier uptime target is 99.95% and SEV1 SLA response time is 15 minutes.",
                "metadata": {"document_id": 1, "filename": "2026_Enterprise_SLA_Policy.pdf", "page_number": 1},
            }
        ],
    )
    assert res["grounding_status"] == "unverified"
    assert res["grounding_confidence"] == 0.0
    assert res["citations"] == []


def test_verify_grounding_leadin_abstention_with_document_context_fails_closed():
    svc = CitationService()
    res = svc.verify_grounding(
        answer=(
            "The provided document context does not contain any information related to "
            "a recipe for chocolate chip cookies. The content strictly pertains to the "
            "MedVista HIPAA Minimum Necessary SOP, which outlines protocols for handling "
            "Protected Health Information (PHI), including masking, SQL access roles, "
            "and audit requirements, as well as automated de-identification."
        ),
        retrieved_chunks=[
            {
                "content": "MedVista HIPAA Minimum Necessary SOP outlines protocols for PHI masking, SQL access roles, and audit requirements.",
                "metadata": {"document_id": 2, "filename": "HIPAA_Minimum_Necessary_SOP.pdf", "page_number": 1},
            }
        ],
    )
    assert res["grounding_status"] == "unverified"
    assert res["grounding_confidence"] == 0.0
    assert res["citations"] == []


def test_verify_numerical_allows_query_echoed_standard_number_when_anchored():
    ok, reason = verify_numerical_and_negation(
        "Under CloudPulse's SaaS Revenue Recognition Policy (ASC 606), overdue invoices beyond 45 days are excluded from recognized cash collections.",
        "Annual SaaS Subscription | Ratable over 12 months | Overdue > 45 days excluded from cash",
        query_context="Under CloudPulse's SaaS Revenue Recognition Policy (ASC 606), beyond how many days are overdue invoices excluded from recognized cash collections?",
    )
    assert ok is True, reason

    bad_ok, _ = verify_numerical_and_negation(
        "Overdue invoices beyond 90 days are excluded.",
        "Annual SaaS Subscription | Ratable over 12 months | Overdue > 45 days excluded from cash",
        query_context="Under ASC 606, beyond how many days are overdue invoices excluded?",
    )
    assert bad_ok is False


def test_extract_claims_preserves_specific_markdown_subheading_for_bullets():
    svc = CitationService()
    answer = (
        "### Executive Answer:\n\n"
        "#### Comparison of Reimbursement Percentages:\n"
        "- **BlueCross Northeast (Commercial PPO):** **82.5%** reimbursement rate.\n\n"
        "#### CPT 93306 Details:\n"
        "- **Allowed Amount:** **$410.00**.\n"
        "- **Timely Filing Limit:** **120 days**.\n\n"
        "---\n"
    )
    claims, _ = svc.extract_claims_with_stats(answer)
    assert any("CPT 93306 Details" in c and "$410.00" in c for c in claims), claims
    assert any("CPT 93306 Details" in c and "120 days" in c for c in claims), claims
    assert not any("Executive Answer" in c for c in claims), claims
    assert not any("Comparison of Reimbursement Percentages" in c for c in claims), claims
