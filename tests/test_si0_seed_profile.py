"""SI-0.1-B-T03 Verification of --profile si-expansion seed idempotency & 110-case benchmark schema."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from scripts.seed_enterprise_tenants import seed_enterprise_tenants, verify_enterprise_tenants

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCHMARK_PATH = REPO_ROOT / "tests" / "fixtures" / "si_expansion_benchmark_v1.json"

EXPECTED_CATEGORY_COUNTS = {
    "mcp_oauth_rbac": 15,
    "warehouse_cost_guard": 15,
    "rls_cls_ast_bypass": 20,
    "governed_action_hitl": 15,
    "channel_hmac_replay": 10,
    "source_acl_rag": 15,
    "long_table_parent_child_rag": 10,
    "abbreviated_warehouse_schema_linker": 10,
}


def test_si0_seed_profile_idempotent_and_isolated(isolated_db, tmp_path: Path):
    data_dir = tmp_path / "data"
    vs_dir = str(tmp_path / "vs")

    first = seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        profile="si-expansion",
        reset=True,
        data_dir=data_dir,
        vector_store_dir=vs_dir,
        skip_embeddings=True,
    )
    assert first["ok"] is True
    assert first["profile"] == "si-expansion"
    assert first["elapsed_seconds"] < 15.0
    assert set(first["tenants"].keys()) == {"cloudpulse", "northstar", "medvista"}
    assert first["si_expansion"]["snowflake_catalog_tables"] == 250
    assert first["si_expansion"]["acl_total_chunks"] == 500
    assert first["si_expansion"]["acl_restricted_chunks"] == 10
    assert first["si_expansion"]["acl_selectivity_pct"] == 2.0

    # Strict 3-tenant isolation (unique tenant IDs)
    tenant_ids = [info["tenant_id"] for info in first["tenants"].values()]
    assert len(set(tenant_ids)) == 3

    # Second run is idempotent
    second = seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        profile="si-expansion",
        reset=False,
        data_dir=data_dir,
        vector_store_dir=vs_dir,
        skip_embeddings=True,
    )
    assert second["ok"] is True
    assert second["si_expansion"]["snowflake_catalog_tables"] == 250

    verified = verify_enterprise_tenants(isolated_db, profile="si-expansion", data_dir=data_dir)
    assert verified["ok"] is True, verified["errors"]
    assert verified["si_expansion"]["ok"] is True
    assert verified["si_expansion"]["snowflake_catalog_tables"] == 250
    assert verified["si_expansion"]["acl_selectivity_pct"] == 2.0


def test_si0_default_ci_profile_unchanged(isolated_db, tmp_path: Path):
    res = seed_enterprise_tenants(
        db=isolated_db,
        mode="local",
        profile="ci",
        reset=True,
        data_dir=tmp_path / "ci_data",
        vector_store_dir=str(tmp_path / "ci_vs"),
        skip_embeddings=True,
    )
    assert res["ok"] is True
    assert res["profile"] == "ci"
    assert "si_expansion" not in res

    verified = verify_enterprise_tenants(isolated_db, profile="ci")
    assert verified["ok"] is True, verified["errors"]
    assert "si_expansion" not in verified


def test_si0_benchmark_v1_schema_and_counts():
    data = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    assert data["version"] == "si_expansion_benchmark_v1"
    cases = data["cases"]
    assert len(cases) == 110

    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 110

    valid_tenants = {"cloudpulse", "northstar", "medvista"}
    counts = Counter()
    for case in cases:
        assert case["tenant_slug"] in valid_tenants
        assert case["category"] in EXPECTED_CATEGORY_COUNTS
        assert case["kind"]
        assert isinstance(case["input"], dict) and len(case["input"]) > 0
        assert isinstance(case["expected"], dict) and len(case["expected"]) > 0
        counts[case["category"]] += 1

    assert dict(counts) == EXPECTED_CATEGORY_COUNTS
    assert data["category_counts"] == EXPECTED_CATEGORY_COUNTS
