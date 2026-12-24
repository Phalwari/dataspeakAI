"""SI-2.2-A-T01..T03: Subject attribute resolver & sqlglot AST RLS/CLS compiler unit tests."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.rls_cls_service import (
    ClsPolicyViolation,
    RlsPolicyViolation,
    apply_rls_and_cls_ast,
    resolve_subject_attributes,
)


def _rls(table: str, col: str, attr: str, op: str = "in", bypass_roles=None, enabled: bool = True):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        attribute_key=attr,
        operator=op,
        bypass_roles_json=bypass_roles,
        enabled=enabled,
    )


def _cls(table: str, col: str, allowed_roles=None, action: str = "deny", enabled: bool = True):
    return SimpleNamespace(
        table_name=table,
        column_name=col,
        allowed_roles_json=allowed_roles,
        action=action,
        enabled=enabled,
    )


def test_resolve_subject_attributes_precedence_and_normalization():
    user = SimpleNamespace(rls_attributes_json={"region": ["NA"], "clinic_id": "clinic_north"})
    merged = resolve_subject_attributes(
        user=user,
        oidc_claims={"region": ["NA", "EMEA"]},
    )
    assert merged["region"] == ["NA", "EMEA"]
    assert merged["clinic_id"] == ["clinic_north"]

    overridden = resolve_subject_attributes(
        user=user,
        oidc_claims={"region": "APAC"},
        rls_context={"region": "EU_WEST"},
    )
    assert overridden["region"] == ["EU_WEST"]


def test_rls_missing_attribute_fails_closed():
    with pytest.raises(RlsPolicyViolation):
        apply_rls_and_cls_ast(
            "SELECT id, amount FROM invoices",
            policies_rls=[_rls("invoices", "region", "region")],
            policies_cls=[],
            subject_attributes={},
            subject_role="Analyst",
        )


def test_rls_or_tautology_parenthesization_and_alias():
    res = apply_rls_and_cls_ast(
        "SELECT i.id FROM invoices i WHERE 1=1 OR i.amount > 0",
        policies_rls=[_rls("invoices", "region", "region", op="eq")],
        policies_cls=[],
        subject_attributes={"region": ["EMEA"]},
        subject_role="Analyst",
    )
    sql_up = res.sql.upper()
    assert "(1 = 1 OR I.AMOUNT > 0) AND" in sql_up
    assert "I.REGION = 'EMEA'" in sql_up


def test_rls_cte_shadowing_still_protects_real_base_table():
    res = apply_rls_and_cls_ast(
        "WITH invoices AS (SELECT id, amount, region FROM invoices) SELECT * FROM invoices",
        policies_rls=[_rls("invoices", "region", "region", op="eq")],
        policies_cls=[],
        subject_attributes={"region": ["NA"]},
        subject_role="Analyst",
    )
    assert "REGION = 'NA'" in res.sql.upper()


def test_rls_union_and_self_join_inject_all_branches_and_aliases():
    sql = (
        "SELECT a.id FROM invoices a JOIN invoices b ON a.id = b.id "
        "UNION ALL "
        "SELECT c.id FROM invoices c"
    )
    res = apply_rls_and_cls_ast(
        sql,
        policies_rls=[_rls("invoices", "region", "region", op="in")],
        policies_cls=[],
        subject_attributes={"region": ["NA", "EMEA"]},
        subject_role="Analyst",
    )
    sql_up = res.sql.upper()
    assert "A.REGION IN ('NA', 'EMEA')" in sql_up
    assert "B.REGION IN ('NA', 'EMEA')" in sql_up
    assert "C.REGION IN ('NA', 'EMEA')" in sql_up


def test_cls_blocks_restricted_columns_everywhere():
    policy = _cls("employees", "salary", allowed_roles=["Admin"], action="deny")
    for bad_sql in (
        "SELECT salary FROM employees",
        "SELECT id FROM employees WHERE salary > 100000",
        "SELECT dept FROM employees GROUP BY dept HAVING AVG(salary) > 90000",
        "SELECT id FROM employees ORDER BY salary DESC",
        "SELECT RANK() OVER (ORDER BY salary DESC) FROM employees",
    ):
        with pytest.raises(ClsPolicyViolation):
            apply_rls_and_cls_ast(
                bad_sql,
                policies_rls=[],
                policies_cls=[policy],
                subject_attributes={},
                subject_role="Analyst",
            )


def test_cls_select_star_expands_with_schema_and_fails_closed_without():
    policy = _cls("employees", "ssn", allowed_roles=["Admin"], action="deny")
    with pytest.raises(ClsPolicyViolation):
        apply_rls_and_cls_ast(
            "SELECT * FROM employees",
            policies_rls=[],
            policies_cls=[policy],
            subject_attributes={},
            subject_role="Analyst",
            known_schema=None,
        )

    res = apply_rls_and_cls_ast(
        "SELECT * FROM employees",
        policies_rls=[],
        policies_cls=[policy],
        subject_attributes={},
        subject_role="Analyst",
        known_schema={"employees": ["id", "name", "dept", "ssn"]},
    )
    assert "ssn" not in res.sql.lower()
    assert "id" in res.sql.lower() and "name" in res.sql.lower() and "dept" in res.sql.lower()
    assert res.expanded_wildcards


def test_cls_mask_action_records_masked_columns():
    policy = _cls("patients", "ssn", allowed_roles=["Admin"], action="mask")
    res = apply_rls_and_cls_ast(
        "SELECT id, ssn FROM patients",
        policies_rls=[],
        policies_cls=[policy],
        subject_attributes={},
        subject_role="Analyst",
    )
    assert "ssn" in res.masked_columns


def test_rls_bypass_role_skips_predicate():
    res = apply_rls_and_cls_ast(
        "SELECT id FROM invoices",
        policies_rls=[_rls("invoices", "region", "region", bypass_roles=["Admin"])],
        policies_cls=[],
        subject_attributes={},
        subject_role="Admin",
    )
    assert res.injected_predicates == []
