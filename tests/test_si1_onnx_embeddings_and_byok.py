"""SI-1.3-A-T01..T04: ONNX INT8 bge-small embeddings, prefixes, L2 norm, Gemini 001 & Azure BYOK."""
from __future__ import annotations

import math
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import crypto
import models
from database import Base


def _l2_norm(vec: list[float]) -> float:
    return math.sqrt(sum(x * x for x in vec))


def test_default_models_are_upgraded():
    from services import embedding_provider

    assert embedding_provider.DEFAULT_LOCAL_MODEL == "BAAI/bge-small-en-v1.5"
    assert embedding_provider.DEFAULT_GEMINI_MODEL == "gemini-embedding-001"


def test_onnx_fastembed_prefixes_512_tokens_and_l2_norm():
    from services.embedding_provider import OnnxFastEmbedProvider

    captured_inputs: list[str] = []

    class _FakeModel:
        def embed(self, texts):
            captured_inputs.extend(list(texts))
            return [[3.0, 4.0] for _ in texts]

    prov = OnnxFastEmbedProvider(model_name="BAAI/bge-small-en-v1.5")
    prov._model = _FakeModel()

    q_vec = prov.embed_query("Q4 ARR revenue?")
    assert abs(_l2_norm(q_vec) - 1.0) < 1e-5
    assert "Represent this sentence for searching relevant passages:" in captured_inputs[0]

    # Breadcrumb-prefixed markdown table exceeding 256 tokens is passed through intact
    rows = [f"| r{i} | NA | {i * 100} |" for i in range(95)]
    long_table = "# Finance > Q4\n| id | region | arr |\n" + "\n".join(rows)
    assert len(long_table.split()) > 300
    d_vecs = prov.embed_documents([long_table])
    assert len(d_vecs) == 1
    assert abs(_l2_norm(d_vecs[0]) - 1.0) < 1e-5
    assert captured_inputs[1] == long_table

    # E5 asymmetric prefixes
    e5_inputs: list[str] = []

    class _FakeE5:
        def embed(self, texts):
            e5_inputs.extend(list(texts))
            return [[1.0, 0.0] for _ in texts]

    e5 = OnnxFastEmbedProvider(model_name="intfloat/multilingual-e5-small")
    e5._model = _FakeE5()
    e5.embed_query("hola mundo")
    e5.embed_documents(["documento"])
    assert e5_inputs[0].startswith("query: ")
    assert e5_inputs[1].startswith("passage: ")


def test_gemini_embedding_001_uses_task_type_and_l2_norm():
    from services.embedding_provider import GeminiEmbeddingProvider

    captured = []

    def _fake_post(url, json=None, headers=None, timeout=30):
        captured.append((url, json))
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        if "batchEmbedContents" in url:
            resp.json.return_value = {"embeddings": [{"values": [3.0, 4.0]}]}
        else:
            resp.json.return_value = {"embedding": {"values": [3.0, 4.0]}}
        return resp

    prov = GeminiEmbeddingProvider(api_key="fake-key")
    with patch("services.embedding_provider.requests.post", side_effect=_fake_post):
        qv = prov.embed_query("what is revenue")
        dv = prov.embed_documents(["revenue doc"])

    assert "gemini-embedding-001" in captured[0][0]
    assert captured[0][1]["taskType"] == "RETRIEVAL_QUERY"
    assert abs(_l2_norm(qv) - 1.0) < 1e-5
    assert captured[1][1]["requests"][0]["taskType"] == "RETRIEVAL_DOCUMENT"
    assert abs(_l2_norm(dv[0]) - 1.0) < 1e-5


def test_azure_openai_byok_routing_and_dimensions_512():
    from services.embedding_provider import (
        AzureOpenAIEmbeddingProvider,
        resolve_tenant_embedding_provider,
    )

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()
    try:
        t = models.Tenant(id=1, name="MedVista", status="active")
        ts = models.TenantSettings(
            tenant_id=1,
            strict_privacy_mode=True,
            embedding_provider_override="azure_openai",
            embedding_model_override="text-embedding-3-small",
            embedding_dimensions=512,
        )
        key_row = models.TenantLLMProvider(
            tenant_id=1,
            user_id=None,
            provider="azure",
            api_key_encrypted=crypto.encrypt_password("azure-tenant-key-123"),
            base_url="https://medvista.openai.azure.com",
            model="text-embedding-3-small",
            priority=1,
            is_enabled=True,
            status="active",
        )
        db.add_all([t, ts, key_row])
        db.commit()

        prov = resolve_tenant_embedding_provider(db, tenant_id=1)
        assert isinstance(prov, AzureOpenAIEmbeddingProvider)
        assert prov.dimensions == 512

        captured_payload = {}

        def _fake_post(url, headers=None, json=None, timeout=60):
            captured_payload["url"] = url
            captured_payload["json"] = json
            captured_payload["api_key"] = (headers or {}).get("api-key")
            resp = MagicMock()
            resp.raise_for_status.return_value = None
            resp.json.return_value = {"data": [{"index": 0, "embedding": [3.0, 4.0]}]}
            return resp

        with patch("services.embedding_provider.requests.post", side_effect=_fake_post):
            vec = prov.embed_query("HIPAA retention policy")

        assert captured_payload["api_key"] == "azure-tenant-key-123"
        assert captured_payload["json"]["dimensions"] == 512
        assert abs(_l2_norm(vec) - 1.0) < 1e-5
    finally:
        db.close()
        engine.dispose()


def test_get_embedding_provider_respects_torch_rollback(monkeypatch):
    from services.embedding_provider import (
        LocalMiniLMProvider,
        OnnxFastEmbedProvider,
        get_embedding_provider,
    )

    monkeypatch.setenv("EMBEDDING_RUNTIME_BACKEND", "onnx_int8")
    p_onnx = get_embedding_provider(provider_name="local_minilm", force_reload=True)
    assert isinstance(p_onnx, OnnxFastEmbedProvider)

    monkeypatch.setenv("EMBEDDING_RUNTIME_BACKEND", "torch")
    p_torch = get_embedding_provider(provider_name="local_minilm", force_reload=True)
    assert isinstance(p_torch, LocalMiniLMProvider)
