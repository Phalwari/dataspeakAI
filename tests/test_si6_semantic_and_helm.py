"""Tests for Phase SI-6 Open Semantic YAML, Helm chart, and Bedrock/vLLM adapters (SI-6.2-A-T04)."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import auth
import models
from database import Base, get_db
from main import app
from services.byok_service import CredentialError, SUPPORTED_PROVIDERS, validate_provider_inputs, validate_provider_key
from services.crypto_service import encrypt_secret
from services.llm_generation_service import (
    TRAINING_FREE_TIER_PROVIDERS,
    _call_aws_bedrock,
    _call_vllm,
    build_sigv4_headers,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_helm_chart_and_terraform_reference_valid():
    chart_dir = REPO_ROOT / "deploy" / "helm" / "dataspeak"
    assert (chart_dir / "Chart.yaml").exists()
    assert (chart_dir / "values.yaml").exists()
    assert (chart_dir / "templates" / "api-deployment.yaml").exists()
    assert (chart_dir / "templates" / "worker-deployment.yaml").exists()
    assert (chart_dir / "templates" / "beat-deployment.yaml").exists()
    assert (chart_dir / "templates" / "redis-statefulset.yaml").exists()
    assert (chart_dir / "templates" / "hpa.yaml").exists()
    assert (chart_dir / "templates" / "secrets.yaml").exists()

    chart = yaml.safe_load((chart_dir / "Chart.yaml").read_text(encoding="utf-8"))
    values = yaml.safe_load((chart_dir / "values.yaml").read_text(encoding="utf-8"))
    assert chart["name"] == "dataspeak"
    assert values["redis"]["maxmemoryPolicy"] == "volatile-lru"
    assert "existingSecret" in values
    assert values["postgresql"]["enabled"] is True

    tf_dir = REPO_ROOT / "deploy" / "terraform" / "vpc-reference"
    assert (tf_dir / "main.tf").exists()
    assert (tf_dir / "variables.tf").exists()
    assert (tf_dir / "outputs.tf").exists()


def test_bedrock_sigv4_vllm_and_strict_privacy(monkeypatch):
    assert "aws_bedrock" in SUPPORTED_PROVIDERS
    assert "vllm" in SUPPORTED_PROVIDERS
    assert "aws_bedrock" not in TRAINING_FREE_TIER_PROVIDERS
    assert "vllm" not in TRAINING_FREE_TIER_PROVIDERS

    # Bare AWS region expands cleanly without SSRF failure
    endpoint = validate_provider_inputs("aws_bedrock", base_url="us-east-1", model="anthropic.claude-3-5-sonnet-20241022-v2:0")
    assert endpoint == "https://bedrock-runtime.us-east-1.amazonaws.com"

    # Offline Bedrock credential shape check
    ok = validate_provider_key(
        "aws_bedrock",
        "AKIAIOSFODNN7EXAMPLE:wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        base_url="us-east-1",
        model="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    assert ok["valid"] is True

    # vLLM rejects private IP when allow_private_networks is disabled
    monkeypatch.setenv("ALLOW_PRIVATE_DB_HOSTS", "false")
    with pytest.raises(CredentialError):
        validate_provider_inputs("vllm", base_url="http://127.0.0.1:8000/v1", model="llama-3")

    # Deterministic SigV4 header check
    hdrs = build_sigv4_headers(
        method="POST",
        url="https://bedrock-runtime.us-east-1.amazonaws.com/model/anthropic.claude-3-5-sonnet-20241022-v2:0/converse",
        body=b'{"messages":[]}',
        access_key_id="AKIAIOSFODNN7EXAMPLE",
        secret_access_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        region="us-east-1",
        service="bedrock",
        amz_date="20261225T120000Z",
    )
    assert hdrs["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20261225/us-east-1/bedrock/aws4_request")
    assert hdrs["X-Amz-Date"] == "20261225T120000Z"

    # Non-us-east-1 expanded URL must sign with eu-west-1 (I2)
    mock_eu_resp = MagicMock()
    mock_eu_resp.raise_for_status.return_value = None
    mock_eu_resp.json.return_value = {"output": {"message": {"content": [{"text": "eu-ok"}]}}}
    mock_eu_client = AsyncMock()
    mock_eu_client.__aenter__.return_value.post.return_value = mock_eu_resp
    with patch("services.llm_generation_service.httpx.AsyncClient", return_value=mock_eu_client):
        out_eu = asyncio.run(
            _call_aws_bedrock(
                prompt="ping",
                api_key="AKIA:SECRET",
                model="anthropic.claude-3-5-sonnet-20241022-v2:0",
                base_url="https://bedrock-runtime.eu-west-1.amazonaws.com",
            )
        )
    assert out_eu == "eu-ok"
    sent_auth = mock_eu_client.__aenter__.return_value.post.call_args.kwargs["headers"]["Authorization"]
    assert "/eu-west-1/bedrock/aws4_request" in sent_auth

    # Mocked httpx call for Bedrock Converse
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"output": {"message": {"content": [{"text": "bedrock-ok"}]}}}
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value.post.return_value = mock_resp
    with patch("services.llm_generation_service.httpx.AsyncClient", return_value=mock_client):
        out = asyncio.run(
            _call_aws_bedrock(
                prompt="ping",
                api_key="AKIA:SECRET",
                model="anthropic.claude-3-5-sonnet-20241022-v2:0",
                base_url="us-east-1",
            )
        )
    assert out == "bedrock-ok"

    # Mocked httpx call for vLLM (public URL to pass SSRF check)
    mock_vllm_resp = MagicMock()
    mock_vllm_resp.raise_for_status.return_value = None
    mock_vllm_resp.json.return_value = {"choices": [{"message": {"content": "vllm-ok"}}]}
    mock_vllm_client = AsyncMock()
    mock_vllm_client.__aenter__.return_value.post.return_value = mock_vllm_resp
    with (
        patch("services.llm_generation_service.httpx.AsyncClient", return_value=mock_vllm_client),
        patch("services.connection_factory.DatabaseConnectionFactory.validate_host_ssrf", return_value="93.184.216.34"),
    ):
        out_v = asyncio.run(
            _call_vllm(
                prompt="ping",
                api_key="vllm-token",
                model="meta-llama/Llama-3.1-8B-Instruct",
                base_url="https://vllm.example.com/v1",
            )
        )
    assert out_v == "vllm-ok"


@pytest.fixture()
def semantic_env(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sem.db'}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def _override():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override
    db = TestingSession()
    tenant = models.Tenant(name="MedVista Semantic")
    db.add(tenant)
    db.flush()
    admin = models.User(
        tenant_id=tenant.id,
        email="admin@medvista.test",
        full_name="Admin",
        hashed_password=auth.get_password_hash("Password123!"),
        role="Admin",
        is_verified=True,
    )
    db.add(admin)
    db.flush()
    conn = models.DatabaseConnection(
        tenant_id=tenant.id,
        name="Clinical DW",
        db_type="sqlite",
        database=":memory:",
        password=encrypt_secret(""),
    )
    db.add(conn)
    db.flush()

    term = models.GlossaryTerm(
        tenant_id=tenant.id,
        connection_id=conn.id,
        term="Net Patient Revenue",
        definition="Gross collections minus adjustments",
        synonyms=["NPR", "Net Rev"],
        sql_expression="SUM(paid_amount - adjustment_amount)",
        status="approved",
        created_by=admin.id,
    )
    join = models.ApprovedJoin(
        tenant_id=tenant.id,
        connection_id=conn.id,
        source_table="claims",
        target_table="patients",
        source_columns=["patient_id"],
        target_columns=["id"],
        cardinality="many_to_one",
        direction="inner",
        status="approved",
        source_kind="manual",
        constraint_name="fk_claims_patient",
        version=2,
        schema_id=None,
    )
    db.add_all([term, join])
    db.commit()

    token = auth.create_access_token(
        data={"sub": admin.email, "tenant_id": tenant.id, "role": "Admin", "tv": admin.token_version or 0}
    )
    client = TestClient(app)
    try:
        yield {"client": client, "db": db, "tenant": tenant, "conn": conn, "headers": {"Authorization": f"Bearer {token}"}}
    finally:
        db.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_semantic_yaml_roundtrip_and_unsafe_reject(semantic_env):
    client = semantic_env["client"]
    headers = semantic_env["headers"]
    conn_id = semantic_env["conn"].id

    # Unsafe Python YAML tag rejected with 422
    bad = client.post(
        "/api/glossary/semantic-yaml",
        headers=headers,
        json={"yaml_content": "!!python/object/apply:os.system ['echo pwn']"},
    )
    assert bad.status_code == 422

    # Malformed non-list synonyms and null ApprovedJoin.connection_id return 422 (I6)
    bad_syn = client.post(
        "/api/glossary/semantic-yaml",
        headers=headers,
        json={"yaml_content": 'version: "osi_v1"\nmetrics:\n  - term: "X"\n    synonyms: "MRR"\nsemantic_models: []'},
    )
    assert bad_syn.status_code == 422

    bad_join = client.post(
        "/api/glossary/semantic-yaml",
        headers=headers,
        json={
            "yaml_content": (
                'version: "osi_v1"\n'
                "metrics: []\n"
                "semantic_models:\n"
                "  - name: bad\n"
                "    connection_id: null\n"
                "    approved_joins:\n"
                "      - source_table: a\n"
                "        target_table: b\n"
            )
        },
    )
    assert bad_join.status_code == 422

    # Export YAML
    exp = client.get(f"/api/glossary/semantic-yaml?connection_id={conn_id}", headers=headers)
    assert exp.status_code == 200
    assert "X-Semantic-SHA256" in exp.headers
    yaml_text = exp.text
    parsed = yaml.safe_load(yaml_text)
    assert parsed["version"] == "osi_v1"
    assert len(parsed["metrics"]) == 1
    assert len(parsed["semantic_models"][0]["approved_joins"]) == 1

    # Delete existing rows, re-import, assert 100% lossless round-trip
    db = semantic_env["db"]
    db.query(models.GlossaryTerm).delete()
    db.query(models.ApprovedJoin).delete()
    db.commit()

    imp = client.post(
        "/api/glossary/semantic-yaml",
        headers=headers,
        json={"yaml_content": yaml_text, "connection_id": conn_id},
    )
    assert imp.status_code == 200, imp.text
    stats = imp.json()
    assert stats["created_terms"] == 1
    assert stats["created_joins"] == 1

    restored_term = db.query(models.GlossaryTerm).first()
    assert restored_term.term == "Net Patient Revenue"
    assert restored_term.synonyms == ["NPR", "Net Rev"]
    assert restored_term.sql_expression == "SUM(paid_amount - adjustment_amount)"
    assert restored_term.status == "approved"

    restored_join = db.query(models.ApprovedJoin).first()
    assert restored_join.source_table == "claims"
    assert restored_join.target_table == "patients"
    assert restored_join.cardinality == "many_to_one"
    assert restored_join.direction == "inner"
    assert restored_join.constraint_name == "fk_claims_patient"
    assert restored_join.version == 2

    # Audit rows written for both export and import
    audits = db.query(models.SemanticPackageExport).filter_by(tenant_id=semantic_env["tenant"].id).all()
    assert {a.direction for a in audits} == {"export", "import"}
