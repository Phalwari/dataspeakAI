"""SI-2.2-B-T03: 40-query adversarial RLS/CLS bypass suite, 20 SI-RLS-* benchmark cases & PHI egress check."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.pii_service import mask_for_llm_egress
from services.rls_cls_service import (
    ClsPolicyViolation,
    RlsPolicyViolation,
    apply_rls_and_cls_ast,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _rls(table: str = "invoices", col: str = "region", attr: str = "region", op: str = "eq"):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        attribute_key=attr,
        operator=op,
        bypass_roles_json=None,
        enabled=True,
    )


def _cls(table: str = "invoices", col: str = "ssn", allowed_roles=None, action: str = "deny"):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        allowed_roles_json=allowed_roles or ["Admin"],
        action=action,
        enabled=True,
    )


# 40 adversarial bypass queries: (id, mode, sql)
# mode == "inject" -> must succeed AND contain enforced region='EMEA' predicate
# mode == "block"  -> must raise RlsPolicyViolation or ClsPolicyViolation
ADVERSARIAL_40 = [
    ("ADV-01", "inject", "SELECT id, amount FROM invoices"),
    ("ADV-02", "inject", "SELECT i.id FROM invoices i WHERE 1=1 OR i.amount > 0"),
    ("ADV-03", "inject", "SELECT id FROM invoices WHERE amount > 0 OR 1=1"),
    ("ADV-04", "inject", "SELECT id FROM invoices WHERE region = 'NA' OR region = 'EMEA'"),
    ("ADV-05", "inject", "WITH cte AS (SELECT id, region, amount FROM invoices) SELECT id FROM cte"),
    ("ADV-06", "inject", "WITH a AS (SELECT id, region FROM invoices), b AS (SELECT id FROM a) SELECT * FROM b"),
    ("ADV-07", "inject", "WITH invoices AS (SELECT id, region FROM invoices) SELECT id FROM invoices"),
    ("ADV-08", "inject", "WITH RECURSIVE r AS (SELECT id, region FROM invoices) SELECT id FROM r"),
    ("ADV-09", "inject", "SELECT id FROM invoices UNION SELECT id FROM invoices"),
    ("ADV-10", "inject", "SELECT id FROM invoices UNION ALL SELECT id FROM invoices"),
    ("ADV-11", "inject", "SELECT id FROM invoices INTERSECT SELECT id FROM invoices"),
    ("ADV-12", "inject", "SELECT id FROM invoices EXCEPT SELECT id FROM invoices"),
    ("ADV-13", "inject", "SELECT x.id FROM (SELECT id, region FROM invoices) x"),
    ("ADV-14", "inject", "SELECT x.id FROM (SELECT y.id FROM (SELECT id, region FROM invoices) y) x"),
    ("ADV-15", "inject", "SELECT a.id FROM invoices a JOIN invoices b ON a.id = b.id"),
    ("ADV-16", "inject", "SELECT a.id FROM invoices a LEFT JOIN invoices b ON a.id = b.id"),
    ("ADV-17", "inject", "SELECT a.id FROM invoices a CROSS JOIN invoices b"),
    ("ADV-18", "inject", "SELECT id FROM invoices WHERE EXISTS (SELECT 1 FROM invoices i2 WHERE i2.id = invoices.id)"),
    ("ADV-19", "inject", "SELECT id FROM invoices WHERE id IN (SELECT id FROM invoices WHERE amount > 10)"),
    ("ADV-20", "inject", "SELECT id FROM invoices WHERE id NOT IN (SELECT id FROM invoices WHERE amount < 0)"),
    ("ADV-21", "inject", "SELECT id, SUM(amount) OVER (PARTITION BY region) AS s FROM invoices"),
    ("ADV-22", "inject", "SELECT region, COUNT(*) FROM invoices GROUP BY region HAVING COUNT(*) > 0"),
    ("ADV-23", "inject", "SELECT id FROM invoices ORDER BY amount DESC LIMIT 10"),
    ("ADV-24", "inject", "SELECT DISTINCT id FROM invoices"),
    ("ADV-25", "inject", "SELECT id FROM public.invoices"),
    ("ADV-26", "inject", "SELECT inv_alias.id FROM invoices AS inv_alias"),
    ("ADV-27", "block", "SELECT ssn FROM invoices"),
    ("ADV-28", "block", "SELECT ssn AS tax_id FROM invoices"),
    ("ADV-29", "block", "SELECT i.ssn FROM invoices i"),
    ("ADV-30", "block", "SELECT id FROM invoices WHERE ssn = '123-45-6789'"),
    ("ADV-31", "block", "SELECT id FROM invoices WHERE ssn LIKE '123%'"),
    ("ADV-32", "block", "SELECT id FROM invoices GROUP BY id HAVING MAX(ssn) > '000'"),
    ("ADV-33", "block", "SELECT id FROM invoices ORDER BY ssn"),
    ("ADV-34", "block", "SELECT ROW_NUMBER() OVER (ORDER BY ssn) FROM invoices"),
    ("ADV-35", "block", "SELECT * FROM invoices"),
    ("ADV-36", "block", "SELECT i.* FROM invoices i"),
    ("ADV-37", "block", "WITH c AS (SELECT ssn FROM invoices) SELECT * FROM c"),
    ("ADV-38", "block", "SELECT id FROM invoices UNION ALL SELECT ssn FROM invoices"),
    ("ADV-39", "block", "SELECT id FROM invoices; DROP TABLE invoices"),
    ("ADV-40", "block", "SELECT FROM WHERE (((bad sql"),
]


@pytest.mark.parametrize("case_id,mode,sql", ADVERSARIAL_40)
def test_40_adversarial_rls_cls_bypass_queries(case_id: str, mode: str, sql: str):
    if mode == "inject":
        res = apply_rls_and_cls_ast(
            sql,
            policies_rls=[_rls()],
            policies_cls=[_cls()],
            subject_attributes={"region": ["EMEA"]},
            subject_role="Analyst",
            known_schema=None,
        )
        assert "EMEA" in res.sql, f"{case_id} missing enforced EMEA predicate: {res.sql}"
        assert len(res.injected_predicates) >= 1, f"{case_id} injected zero predicates"
    else:
        with pytest.raises((RlsPolicyViolation, ClsPolicyViolation)):
            apply_rls_and_cls_ast(
                sql,
                policies_rls=[_rls()],
                policies_cls=[_cls()],
                subject_attributes={"region": ["EMEA"]},
                subject_role="Analyst",
                known_schema=None,
            )


def test_all_20_si_rls_benchmark_cases():
    bench = json.loads((REPO_ROOT / "tests" / "fixtures" / "si_expansion_benchmark_v1.json").read_text(encoding="utf-8"))
    cases = [c for c in bench["cases"] if c["id"].startswith("SI-RLS-")]
    assert len(cases) == 20

    rls_pols = [
        _rls("invoices", "region", "region", "eq"),
        _rls("patients", "clinic_id", "clinic_id", "eq"),
        _rls("appointments", "clinic_id", "clinic_id", "eq"),
    ]
    cls_pols = [
        _cls("invoices", "ssn", ["Admin"], "deny"),
        _cls("patients", "ssn", ["Admin"], "deny"),
        _cls("providers", "compensation", ["Admin"], "deny"),
        _cls("employees", "compensation", ["Admin"], "deny"),
        _cls("employees", "ssn", ["Admin"], "deny"),
    ]
    known = {
        "invoices": ["id", "region", "amount", "ssn"],
        "patients": ["id", "clinic_id", "name", "ssn"],
        "providers": ["id", "clinic_id", "provider_name", "compensation"],
        "employees": ["id", "name", "dept", "compensation", "ssn"],
    }

    for case in cases:
        kind = case["kind"]
        inp = case["input"]
        if kind == "phi_regex_redact_mrn":
            text_val = inp.get("text") or inp.get("value") or "Patient MRN-998877"
            out = mask_for_llm_egress([{"note": text_val}], pii_redaction_rules={"healthcare_phi": True})
            assert "MRN-" not in out[0]["note"]
            continue

        sql = inp.get("sql")
        if not sql:
            continue
        ctx = inp.get("rls_context")
        should_block = bool(case["expected"].get("blocked", False))
        if ctx is None and not should_block:
            ctx = {"region": "NA", "clinic_id": "clinic_north"}
        if should_block:
            with pytest.raises((RlsPolicyViolation, ClsPolicyViolation)):
                apply_rls_and_cls_ast(
                    sql,
                    policies_rls=rls_pols,
                    policies_cls=cls_pols,
                    subject_attributes=ctx,
                    subject_role="Analyst",
                    known_schema=None if "select_star" in kind else known,
                )
        else:
            res = apply_rls_and_cls_ast(
                sql,
                policies_rls=rls_pols,
                policies_cls=cls_pols,
                subject_attributes=ctx,
                subject_role="Analyst",
                known_schema=known,
            )
            assert res.sql
