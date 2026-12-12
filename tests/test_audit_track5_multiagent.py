"""Track 5 Audit Remediation Tests — Multi-Agent Orchestrator Hardening (AGENT-01, AGENT-02)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def test_parse_planner_action_extracts_json_from_preamble_and_canonical_key_normalizes():
    from services.hybrid_agent_service import _canonical_tool_key, _parse_planner_action

    raw = 'Thought: check docs\n{"action": "tool", "tool": "search_knowledge_base", "args": {"query": "SLA", "top_k": 5}}'
    parsed = _parse_planner_action(raw)
    assert parsed is not None
    assert parsed["action"] == "tool"
    assert parsed["tool"] == "search_knowledge_base"
    assert parsed["args"]["query"] == "SLA"

    # Also handles postscript text and nested braces inside strings
    raw_post = 'Sure! Here is the plan: {"action": "tool", "tool": "search_knowledge_base", "args": {"query": "foo {bar}"}} Hope that helps.'
    parsed_post = _parse_planner_action(raw_post)
    assert parsed_post is not None
    assert parsed_post["args"]["query"] == "foo {bar}"

    # Canonical key normalizes term order, casing, punctuation, top_k, and database_id aliases
    assert (
        _canonical_tool_key("lookup_glossary_and_joins", {"terms": ["B", "A"]})
        == _canonical_tool_key("lookup_glossary_and_joins", {"terms": ["a", "b"]})
    )
    assert (
        _canonical_tool_key("search_knowledge_base", {"query": "What is our SLA?!", "top_k": 3})
        == _canonical_tool_key("search_knowledge_base", {"query": "what is our sla", "top_k": 8})
    )
    assert (
        _canonical_tool_key("query_structured_source", {"question": "Total revenue?", "preferred_database_id": 2})
        == _canonical_tool_key("query_structured_source", {"question": "total revenue", "database_id": 2})
    )


def test_source_preference_restricts_orchestrator_tools(monkeypatch):
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    import services.hybrid_agent_service as has_mod

    monkeypatch.setattr(has_mod, "_resolve_authorized_databases", lambda db, user, tid: [])
    monkeypatch.setattr(has_mod, "_default_budget_guard", lambda db, tid: True)

    seen_prompts = []

    def _run_with_pref(pref: str, tool_name: str, tool_args: dict):
        seen_prompts.clear()
        responses = iter([
            json.dumps({"action": "tool", "tool": tool_name, "args": tool_args}),
            json.dumps({"action": "finish", "thought": "done"}),
        ])

        def fake_gen(prompt, **kwargs):
            seen_prompts.append(prompt)
            return next(responses)

        monkeypatch.setattr(llm_gateway, "generate_sync", fake_gen)
        orch = HybridAgentOrchestrator(max_steps=3, deadline_seconds=20.0)
        return orch.run(
            query="Test question",
            tenant_id=1,
            db=SimpleNamespace(),
            current_user=None,
            source_preference=pref,
        )

    # source_preference="documents" must exclude query_structured_source
    res_docs = _run_with_pref(
        "documents",
        "query_structured_source",
        {"question": "SELECT count(*) FROM orders"},
    )
    assert "query_structured_source" not in seen_prompts[0]
    assert len(res_docs.steps) >= 1
    assert res_docs.steps[0].status == "blocked"

    # source_preference="database" must exclude search_knowledge_base
    res_db = _run_with_pref(
        "database",
        "search_knowledge_base",
        {"query": "SLA policy"},
    )
    assert "search_knowledge_base" not in seen_prompts[0]
    assert len(res_db.steps) >= 1
    assert res_db.steps[0].status == "blocked"


def test_step1_finish_without_evidence_does_not_bypass_grounding(monkeypatch):
    from services.hybrid_agent_service import HybridAgentOrchestrator
    from services.llm_generation_service import llm_gateway
    from services.guardrail_service import enforce_output_policy
    import services.hybrid_agent_service as has_mod

    monkeypatch.setattr(has_mod, "_resolve_authorized_databases", lambda db, user, tid: [])
    monkeypatch.setattr(has_mod, "_default_budget_guard", lambda db, tid: True)

    calls = []

    def fake_gen(prompt, **kwargs):
        calls.append(prompt)
        return json.dumps({"action": "finish", "thought": "I already know the answer"})

    monkeypatch.setattr(llm_gateway, "generate_sync", fake_gen)

    orch = HybridAgentOrchestrator(max_steps=2, deadline_seconds=20.0)
    res = orch.run(
        query="What was our exact Q4 revenue?",
        tenant_id=1,
        db=SimpleNamespace(),
        current_user=None,
    )

    # Planner must have been re-prompted when trying to finish on step 1 with zero evidence
    assert len(calls) >= 2
    assert res.retrieved_chunks == []
    assert res.sql_results == []
    assert res.fallback_answer is not None

    # Enforce output policy on empty evidence abstains rather than emitting unverified prose
    policy_res = enforce_output_policy(
        answer_text="Our Q4 revenue was $999M.",
        grounding_result={"status": "unsupported", "claim_coverage_ratio": 0.0},
        structured_evidence=None,
        retrieved_chunks=[],
    )
    assert policy_res.get("blocked") is True
    assert policy_res.get("reason") == "output_unsupported_abstention"
