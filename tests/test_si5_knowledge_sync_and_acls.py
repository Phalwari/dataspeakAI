"""Comprehensive offline test suite for Phase SI-5: Live Knowledge Sync & Source ACL Mirroring."""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import faiss
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from database import Base, get_db
from dependencies import get_current_user, require_source_manager
from main import app
from search.bm25_index import BM25IndexManager
from search.generation_manager import maybe_quantize_faiss_index
from search.pgvector_backend import PgVectorAclBackend
from services.connectors.base import KnowledgeSyncCapableConnector
from services.knowledge_sync.acl import (
    chunk_authorized,
    effective_chunk_principals,
    effective_document_principals,
    normalize_acl_principals,
    resolve_caller_principals,
)
from services.knowledge_sync.adapters import (
    ConfluenceKnowledgeAdapter,
    GoogleDriveKnowledgeAdapter,
    NotionKnowledgeAdapter,
    S3KnowledgeAdapter,
    SharePointKnowledgeAdapter,
)
from services.knowledge_sync.adapters.base_adapter import KnowledgeSyncBatch, KnowledgeSyncItem
from services.knowledge_sync.orchestrator import (
    KnowledgeSyncOrchestrator,
    encrypt_source_credentials,
)


@pytest.fixture
def si5_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        tenant = models.Tenant(name="AcmeCorp")
        db.add(tenant)
        db.flush()
        admin = models.User(
            email="admin@acme.test",
            hashed_password="x",
            role="Admin",
            tenant_id=tenant.id,
            is_verified=True,
        )
        finance = models.User(
            email="cfo@acme.test",
            hashed_password="x",
            role="Analyst",
            tenant_id=tenant.id,
            is_verified=True,
        )
        db.add_all([admin, finance])
        db.commit()
        db.refresh(tenant)
        db.refresh(admin)
        db.refresh(finance)
        yield db, tenant, admin, finance
    finally:
        db.close()
        engine.dispose()


def test_canonical_acl_normalization_and_fail_closed(si5_db):
    db, tenant, admin, finance = si5_db

    assert normalize_acl_principals(
        [" User:CFO@Acme.Test ", "GROUP:Finance Team", "tenant:all", "invalid", "user:bad"]
    ) == ["group:finance-team", "tenant:all", "user:cfo@acme.test"]

    # Synced document with empty/None ACL MUST fail closed
    synced_empty = SimpleNamespace(external_source_id="gd-1", acl_principals_json=[])
    synced_none = SimpleNamespace(external_source_id="gd-2", acl_principals_json=None)
    assert effective_document_principals(synced_empty) == []
    assert effective_document_principals(synced_none) == []

    # Legacy manual upload remains readable
    legacy_doc = SimpleNamespace(external_source_id=None, acl_principals_json=None)
    assert effective_document_principals(legacy_doc) == ["tenant:all", "widget:public"]

    # Strict ACL mirroring: Admin receives NO bypass on restricted synced doc
    hr_only = SimpleNamespace(external_source_id="sp-99", acl_principals_json=["user:hr@acme.test"])
    admin_principals = resolve_caller_principals(db, tenant_id=tenant.id, user=admin)
    assert "user:admin@acme.test" in admin_principals
    assert not chunk_authorized(effective_document_principals(hr_only), admin_principals)

    # Extra groups grant access explicitly
    fin_doc = SimpleNamespace(external_source_id="sp-100", acl_principals_json=["group:finance"])
    fin_principals = resolve_caller_principals(
        db, tenant_id=tenant.id, user=finance, extra_groups=["finance"]
    )
    assert chunk_authorized(effective_document_principals(fin_doc), fin_principals)


def test_all_five_adapters_protocol_mock_sync_and_ssrf():
    def _mock_transport(method: str, url: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if "googleapis" in url:
            return {
                "newStartPageToken": "tok-2",
                "changes": [
                    {
                        "fileId": "gd-1",
                        "file": {
                            "name": "Policy.txt",
                            "version": "v2",
                            "content": "Annual leave is 20 days.",
                            "permissions": [{"emailAddress": "hr@acme.test"}],
                        },
                    },
                    {"fileId": "gd-old", "removed": True},
                ],
            }
        if "graph.microsoft.com" in url:
            return {
                "@odata.deltaLink": "https://graph.microsoft.com/v1.0/drives/root/delta?token=abc",
                "value": [
                    {
                        "id": "sp-1",
                        "name": "Budget.docx",
                        "eTag": "e1",
                        "content": "Q4 budget approved",
                        "permissions": [{"grantedToV2": {"group": {"displayName": "finance"}}}],
                    },
                    {"id": "sp-del", "deleted": {"state": "deleted"}},
                ],
            }
        if "api.notion.com" in url:
            return {
                "results": [
                    {
                        "id": "nt-1",
                        "title": "Runbook",
                        "last_edited_time": "2026-12-24T00:00:00Z",
                        "content": "Restart steps",
                        "acl_principals": ["group:engineering"],
                    },
                    {"id": "nt-arch", "archived": True, "last_edited_time": "2026-12-24T01:00:00Z"},
                ]
            }
        if "atlassian.com" in url:
            return {
                "results": [
                    {
                        "id": "cf-1",
                        "title": "SOP",
                        "status": "current",
                        "version": {"number": 4, "when": "2026-12-24T02:00:00Z"},
                        "body": {"storage": {"value": "<p>SOP text</p>"}},
                        "restrictions": [{"group": "ops"}],
                    },
                    {"id": "cf-del", "status": "trashed"},
                ]
            }
        if url.startswith("s3://"):
            return {
                "next_continuation_token": "c2",
                "objects": [
                    {
                        "key": "docs/handbook.txt",
                        "etag": '"abc123"',
                        "content": "Handbook",
                        "acl_principals": ["tenant:all"],
                    }
                ],
                "deleted_keys": ["docs/old.txt"],
            }
        raise AssertionError(f"Unexpected URL: {url}")

    adapters = [
        GoogleDriveKnowledgeAdapter(transport=_mock_transport),
        SharePointKnowledgeAdapter(transport=_mock_transport),
        NotionKnowledgeAdapter(transport=_mock_transport),
        ConfluenceKnowledgeAdapter(transport=_mock_transport),
        S3KnowledgeAdapter(config={"bucket": "acme-kb", "prefix": "docs/"}, transport=_mock_transport),
    ]

    for adapter in adapters:
        assert isinstance(adapter, KnowledgeSyncCapableConnector)
        batch = adapter.sync_knowledge_delta(cursor=None)
        assert isinstance(batch, KnowledgeSyncBatch)
        assert batch.documents_upserted == 1
        assert batch.documents_deleted == 1
        assert len(batch.upserted_items) == 1
        assert len(batch.deleted_external_ids) == 1

    # SSRF guard blocks loopback / metadata endpoints
    with pytest.raises(ValueError):
        GoogleDriveKnowledgeAdapter(config={"base_url": "http://127.0.0.1:8080"})
    with pytest.raises(ValueError):
        ConfluenceKnowledgeAdapter(config={"base_url": "http://169.254.169.254/latest/meta-data"})


def test_orchestrator_idempotency_acl_fastpath_deletion_and_disconnect(si5_db, monkeypatch):
    db, tenant, admin, _ = si5_db
    conn = models.KnowledgeSourceConnection(
        tenant_id=tenant.id,
        provider="google_drive",
        display_name="HR Drive",
        enabled=True,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    process_calls: List[int] = []
    rebuild_calls: List[int] = []

    def _fake_process(session, doc, item):
        process_calls.append(doc.id)
        doc.status = "Completed"
        session.add(
            models.DocumentChunk(
                document_id=doc.id,
                content=item.content,
                chunk_index=0,
                acl_principals_json=item.acl_principals,
            )
        )
        session.flush()

    def _fake_rebuild(session, tid):
        rebuild_calls.append(tid)

    class _MockAdapter:
        def __init__(self, batch: KnowledgeSyncBatch):
            self._batch = batch

        def sync_knowledge_delta(self, *, cursor=None, **kwargs):
            return self._batch

    orch = KnowledgeSyncOrchestrator()

    # 1. Initial upsert
    batch1 = KnowledgeSyncBatch(
        documents_upserted=1,
        documents_deleted=0,
        cursor={"pageToken": "t1"},
        acl_principals_synced=1,
        upserted_items=[
            KnowledgeSyncItem(
                external_source_id="f1",
                external_version="v1",
                title="Finance.txt",
                content="Secret Q4 margin",
                acl_principals=["group:finance"],
            )
        ],
    )
    with patch("services.knowledge_sync.orchestrator._invalidate_tenant_rag") as mock_inv:
        res1 = orch.sync_source(
            db, conn.id, adapter=_MockAdapter(batch1), process_doc_fn=_fake_process, rebuild_index_fn=_fake_rebuild
        )
        assert res1["documents_upserted"] == 1
        assert len(process_calls) == 1
        assert mock_inv.call_count == 1

    # 2. Same version & same ACL -> idempotent skip
    res2 = orch.sync_source(
        db, conn.id, adapter=_MockAdapter(batch1), process_doc_fn=_fake_process, rebuild_index_fn=_fake_rebuild
    )
    assert res2["documents_skipped"] == 1
    assert len(process_calls) == 1

    # 3. Same version, changed ACL -> fast-path ACL update (no re-embedding!)
    batch_acl = KnowledgeSyncBatch(
        documents_upserted=1,
        documents_deleted=0,
        cursor={"pageToken": "t2"},
        acl_principals_synced=1,
        upserted_items=[
            KnowledgeSyncItem(
                external_source_id="f1",
                external_version="v1",
                title="Finance.txt",
                content="Secret Q4 margin",
                acl_principals=["user:cfo@acme.test"],
            )
        ],
    )
    with patch("services.knowledge_sync.orchestrator._invalidate_tenant_rag") as mock_inv:
        res3 = orch.sync_source(
            db, conn.id, adapter=_MockAdapter(batch_acl), process_doc_fn=_fake_process, rebuild_index_fn=_fake_rebuild
        )
        assert res3["documents_acl_updated"] == 1
        assert len(process_calls) == 1  # Zero re-ingestion!
        assert mock_inv.call_count == 1

    chunk = db.query(models.DocumentChunk).first()
    assert chunk is not None
    assert chunk.acl_principals_json == ["user:cfo@acme.test"]

    # Mid-session revocation: group:finance no longer authorized
    doc = db.query(models.Document).first()
    assert not chunk_authorized(effective_chunk_principals(chunk, doc), {"group:finance", "tenant:all"})
    assert chunk_authorized(effective_chunk_principals(chunk, doc), {"user:cfo@acme.test"})

    # 4. KNOWLEDGE_SYNC_WORKERS_ENABLED=false pauses background sync
    monkeypatch.setenv("KNOWLEDGE_SYNC_WORKERS_ENABLED", "false")
    res_paused = orch.sync_source(db, conn.id, adapter=_MockAdapter(batch_acl))
    assert res_paused["status"] == "skipped"
    assert res_paused["reason"] == "knowledge_sync_disabled"
    monkeypatch.setenv("KNOWLEDGE_SYNC_WORKERS_ENABLED", "true")

    # 5. Upstream deletion purges chunks, tombstones doc, rebuilds index & invalidates cache
    batch_del = KnowledgeSyncBatch(
        documents_upserted=0,
        documents_deleted=1,
        cursor={"pageToken": "t3"},
        deleted_external_ids=["f1"],
    )
    with patch("services.knowledge_sync.orchestrator._invalidate_tenant_rag") as mock_inv:
        res4 = orch.sync_source(
            db, conn.id, adapter=_MockAdapter(batch_del), process_doc_fn=_fake_process, rebuild_index_fn=_fake_rebuild
        )
        assert res4["documents_deleted"] == 1
        assert db.query(models.DocumentChunk).count() == 0
        assert db.query(models.Document).first().is_deleted is True
        assert rebuild_calls == [tenant.id]
        assert mock_inv.call_count == 1

    # 6. Disconnect purges synced documents & removes source connection
    batch_recreate = KnowledgeSyncBatch(
        documents_upserted=1,
        cursor={"pageToken": "t4"},
        upserted_items=[
            KnowledgeSyncItem(
                external_source_id="f1",
                external_version="v1",
                title="Finance-new.txt",
                content="New margin",
                acl_principals=["group:finance"],
            )
        ],
    )
    orch.sync_source(
        db, conn.id, adapter=_MockAdapter(batch_recreate), process_doc_fn=_fake_process, rebuild_index_fn=_fake_rebuild
    )
    assert db.query(models.Document).filter(models.Document.is_deleted == False).count() == 1  # noqa: E712

    disc = orch.disconnect_source(db, tenant.id, conn.id, rebuild_index_fn=_fake_rebuild)
    assert disc["status"] == "disconnected"
    assert disc["documents_purged"] == 1
    assert db.query(models.DocumentChunk).count() == 0
    assert db.query(models.KnowledgeSourceConnection).count() == 0


def test_bm25s_masked_search_at_2_percent_selectivity(tmp_path):
    mgr = BM25IndexManager(tenant_id=77, index_dir=str(tmp_path))
    chunks = []
    for i in range(500):
        chunks.append(
            {
                "id": i,
                "content": f"quarterly revenue guidance metrics policy document item {i}",
                "metadata": {"document_id": i},
            }
        )
    mgr.build_index(chunks)
    allowed = set(range(490, 500))  # 2% selectivity
    hits = mgr.search("quarterly revenue guidance metrics", top_k=5, allowed_chunk_ids=allowed)
    assert len(hits) == 5
    assert {h["chunk_id"] for h in hits}.issubset(allowed)


def test_sq8_quantization_ratio_and_id_selector_batch():
    rng = np.random.default_rng(42)
    dim = 64
    vectors = rng.random((1000, dim), dtype=np.float32)

    flat = faiss.IndexFlatL2(dim)
    flat.add(vectors)
    flat_bytes = len(faiss.serialize_index(flat))

    sq8, mode = maybe_quantize_faiss_index(flat, threshold=500)
    assert mode == "SQ8"
    assert isinstance(sq8, faiss.IndexScalarQuantizer)
    sq8_bytes = len(faiss.serialize_index(sq8))
    ratio = sq8_bytes / flat_bytes
    assert ratio <= 0.30, f"Expected SQ8 <= 30% of FlatL2, got {ratio:.3f}"

    # Verify IDSelectorBatch works directly on SQ8 at 2% selectivity (20 / 1000)
    allowed = np.array(list(range(980, 1000)), dtype=np.int64)
    params = faiss.SearchParameters(sel=faiss.IDSelectorBatch(allowed))
    _, indices = sq8.search(vectors[0:1], 5, params=params)
    hits = [int(i) for i in indices[0] if i != -1]
    assert len(hits) == 5
    assert set(hits).issubset(set(range(980, 1000)))


def test_pgvector_acl_backend_sql_contract():
    backend = PgVectorAclBackend()
    sql = backend.build_search_sql(has_allowed_doc_ids=True)
    assert "c.acl_principals && CAST(:principals AS text[])" in sql
    assert "d.tenant_id = :tenant_id" in sql
    assert "c.embedding <=> CAST(:qvec AS vector)" in sql

    mock_db = MagicMock()
    # Empty principals fail closed with zero DB execution
    assert (
        backend.search(
            mock_db,
            tenant_id=1,
            query_embedding=[0.1, 0.2],
            caller_principals=set(),
            top_k=5,
        )
        == []
    )
    mock_db.execute.assert_not_called()

    mock_db.execute.return_value.mappings.return_value.all.return_value = [
        {
            "chunk_id": 10,
            "document_id": 2,
            "content": "Authorized content",
            "page_number": 1,
            "content_type": "text",
            "parent_chunk_id": None,
            "hierarchy_level": 1,
            "acl_principals_json": ["group:finance"],
            "score": 0.91,
        }
    ]
    rows = backend.search(
        mock_db,
        tenant_id=1,
        query_embedding=[0.1, 0.2],
        caller_principals={"group:finance"},
        top_k=5,
    )
    assert len(rows) == 1
    assert rows[0]["metadata"]["document_id"] == 2
    mock_db.execute.assert_called_once()


def test_webhook_signature_auth_401_403(si5_db):
    db, tenant, admin, _ = si5_db
    secret = "whsec_si5_test_secret"
    conn = models.KnowledgeSourceConnection(
        tenant_id=tenant.id,
        provider="notion",
        display_name="Team Notion",
        encrypted_credentials_json=encrypt_source_credentials({"webhook_secret": secret}),
        enabled=True,
    )
    conn_no_secret = models.KnowledgeSourceConnection(
        tenant_id=tenant.id,
        provider="notion",
        display_name="Unconfigured Notion",
        enabled=True,
    )
    db.add_all([conn, conn_no_secret])
    db.commit()
    db.refresh(conn)
    db.refresh(conn_no_secret)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: admin
    app.dependency_overrides[require_source_manager] = lambda: admin
    try:
        client = TestClient(app)
        body = json.dumps({"event": "page.updated"}).encode("utf-8")

        # Unconfigured secret -> 403
        r403 = client.post(
            f"/api/knowledge-sync/webhooks/notion?source_id={conn_no_secret.id}",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert r403.status_code == 403

        # Invalid signature -> 401
        r401 = client.post(
            f"/api/knowledge-sync/webhooks/notion?source_id={conn.id}",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-DataSpeak-Webhook-Signature": "deadbeef",
            },
        )
        assert r401.status_code == 401

        # Valid signature triggers sync_source
        good_sig = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        with patch.object(
            KnowledgeSyncOrchestrator,
            "sync_source",
            return_value={"status": "completed", "source_id": conn.id},
        ) as mock_sync:
            r200 = client.post(
                f"/api/knowledge-sync/webhooks/notion?source_id={conn.id}",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-DataSpeak-Webhook-Signature": f"sha256={good_sig}",
                },
            )
            assert r200.status_code == 200
            mock_sync.assert_called_once()
    finally:
        app.dependency_overrides.clear()
