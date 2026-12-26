"""Concurrent 3-vertical isolation stress test for SI-R4 final sign-off (SI-6.3-A-T03)."""
from __future__ import annotations

import concurrent.futures
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import auth
import models
from database import Base, get_db
from main import app
from services.crypto_service import encrypt_secret
from services.knowledge_sync.acl import chunk_authorized
from services.llm_generation_service import TRAINING_FREE_TIER_PROVIDERS


def test_concurrent_three_vertical_isolation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("EMBED_ANALYTICS_SDK_ENABLED", "true")
    monkeypatch.setenv("WIDGET_HMAC_SECRET", "si6-signoff-hmac-secret-0123456789abcdef")

    engine = create_engine(f"sqlite:///{tmp_path / 'signoff.db'}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    data_db_path = tmp_path / "vertical_data.db"
    conn = sqlite3.connect(str(data_db_path))
    conn.execute("CREATE TABLE rev (id INTEGER PRIMARY KEY, org_id TEXT, amount REAL)")
    conn.executemany(
        "INSERT INTO rev (org_id, amount) VALUES (?, ?)",
        [
            ("cloudpulse", 100.0),
            ("northstar", 250.0),
            ("medvista", 500.0),
        ],
    )
    conn.commit()
    conn.close()

    def _override():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override
    db = TestingSession()
    try:
        tokens = {}
        expected = {"cloudpulse": 100.0, "northstar": 250.0, "medvista": 500.0}
        client = TestClient(app)

        for slug, val in expected.items():
            tenant = models.Tenant(name=slug.title())
            db.add(tenant)
            db.flush()
            admin = models.User(
                tenant_id=tenant.id,
                email=f"admin@{slug}.test",
                full_name=slug,
                hashed_password=auth.get_password_hash("Password123!"),
                role="Admin",
                is_verified=True,
            )
            db.add(admin)
            db.flush()
            dbc = models.DatabaseConnection(
                tenant_id=tenant.id,
                name=f"{slug} DB",
                db_type="sqlite",
                database=str(data_db_path),
                password=encrypt_secret(""),
            )
            db.add(dbc)
            db.flush()
            db.add(
                models.RowAccessPolicy(
                    tenant_id=tenant.id,
                    database_id=dbc.id,
                    table_name="rev",
                    column_name="org_id",
                    attribute_key="org_id",
                    operator="eq",
                    enabled=True,
                )
            )
            db.add(
                models.SavedAnalysis(
                    tenant_id=tenant.id,
                    owner_id=admin.id,
                    title="Revenue",
                    analysis_type="metric_recipe",
                    source_id=dbc.id,
                    parameters_json={"sql": "SELECT SUM(amount) AS value FROM rev", "unit": "USD"},
                    visibility="shared",
                )
            )
            db.commit()

            jwt_tok = auth.create_access_token(
                data={"sub": admin.email, "tenant_id": tenant.id, "role": "Admin", "tv": admin.token_version or 0}
            )
            key_res = client.post(
                "/api/embed/keys",
                headers={"Authorization": f"Bearer {jwt_tok}"},
                json={
                    "name": f"{slug} embed",
                    "allowed_origins": [f"https://{slug}.example.com"],
                    "database_id": dbc.id,
                    "required_rls_claims": ["org_id"],
                    "rate_limit_per_min": 120,
                },
            )
            assert key_res.status_code == 201, key_res.text
            raw_key = key_res.json()["embed_key"]

            sess_res = client.post(
                "/api/embed/sessions",
                headers={"X-Embed-Key": raw_key, "Origin": f"https://{slug}.example.com"},
                json={"origin": f"https://{slug}.example.com", "rls_context": {"org_id": slug}},
            )
            assert sess_res.status_code == 200, sess_res.text
            tokens[slug] = (sess_res.json()["session_token"], f"https://{slug}.example.com")

        # Concurrent KPI queries across all 3 verticals (60 parallel calls)
        def _query(slug: str) -> float:
            tok, origin = tokens[slug]
            res = client.post(
                "/api/embed/kpis",
                headers={"Authorization": f"Bearer {tok}", "Origin": origin},
                json={},
            )
            assert res.status_code == 200, res.text
            return float(res.json()["kpis"][0]["value"])

        tasks = [slug for _ in range(10) for slug in ("cloudpulse", "northstar", "medvista")]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(zip(tasks, pool.map(_query, tasks)))

        for slug, value in results:
            assert value == pytest.approx(expected[slug]), f"Cross-tenant leak for {slug}: got {value}"

        # ACL RAG principal isolation check across verticals
        assert chunk_authorized(["user:a@cloudpulse.test"], ["user:a@cloudpulse.test"])
        assert not chunk_authorized(["user:a@northstar.test"], ["user:a@cloudpulse.test"])
        assert not chunk_authorized(["user:a@medvista.test"], [])

        # Bedrock & vLLM remain eligible under strict_privacy_mode
        assert "aws_bedrock" not in TRAINING_FREE_TIER_PROVIDERS
        assert "vllm" not in TRAINING_FREE_TIER_PROVIDERS
    finally:
        db.close()
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
