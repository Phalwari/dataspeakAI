"""Tests for stateless S3 IndexGenerationManager sync and RedisTenantLock."""
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from langchain_core.embeddings import Embeddings

from services.storage import LocalStorageAdapter


class OfflineEmbeddings(Embeddings):
    def embed_query(self, text: str):
        return [0.2, 0.4, 0.6, 0.8]

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]


def _setup_s3_stub(tmp_path, monkeypatch):
    """Configure STORAGE_BACKEND=s3 backed by a LocalStorageAdapter in tmp_path."""
    s3_root = tmp_path / "s3_bucket"
    stub_adapter = LocalStorageAdapter(base_dir=str(s3_root))
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)

    import services.storage as storage_mod
    monkeypatch.setattr(storage_mod, "_storage_instance", stub_adapter)
    monkeypatch.setattr(storage_mod, "get_storage_service", lambda reset=False: stub_adapter)
    return stub_adapter


def test_s3_generation_publish_and_cold_api_hydration(tmp_path, monkeypatch):
    from search.generation_manager import IndexGenerationManager

    stub_s3 = _setup_s3_stub(tmp_path, monkeypatch)
    emb = OfflineEmbeddings()

    worker_cache = tmp_path / "worker_cache"
    api_cache = tmp_path / "api_cache"

    worker_mgr = IndexGenerationManager(tenant_id=101, model_name="offline", base_dir=str(worker_cache))
    gen_id = worker_mgr.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Revenue grew 20% in Q4."],
        new_metadatas=[{"document_id": 1, "chunk_id": 10, "source": "q4.txt"}],
        all_bm25_chunks=[],
    )
    assert gen_id.startswith("gen_")

    # Verify S3 has active_generation.json and generation directory artifacts
    pointer_bytes = stub_s3.get_bytes("indexes/tenant_101_offline/active_generation.json")
    assert pointer_bytes is not None
    pointer_data = json.loads(pointer_bytes.decode("utf-8"))
    assert pointer_data["active_generation"] == gen_id

    # Cold API container has empty api_cache
    assert not api_cache.exists()
    api_mgr = IndexGenerationManager(tenant_id=101, model_name="offline", base_dir=str(api_cache))
    active_path, exists = api_mgr.get_active_generation_path()

    assert exists is True
    assert os.path.commonpath([os.path.abspath(str(api_cache)), os.path.abspath(active_path)]) == os.path.abspath(str(api_cache))
    for fname in ("index.faiss", "index.pkl", "bm25.pkl", "manifest.json"):
        fpath = os.path.join(active_path, fname)
        assert os.path.isfile(fpath), f"Missing hydrated artifact: {fpath}"
        assert os.path.getsize(fpath) > 0


def test_s3_generation_atomic_hydration_under_concurrency(tmp_path, monkeypatch):
    from search.generation_manager import IndexGenerationManager

    _setup_s3_stub(tmp_path, monkeypatch)
    emb = OfflineEmbeddings()

    worker_mgr = IndexGenerationManager(tenant_id=202, model_name="offline", base_dir=str(tmp_path / "worker_cache"))
    worker_mgr.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Concurrent hydration test document."],
        new_metadatas=[{"document_id": 2, "chunk_id": 20, "source": "doc.txt"}],
        all_bm25_chunks=[],
    )

    api_cache = tmp_path / "api_cache"
    barrier = threading.Barrier(8)

    def hydrate_call(_idx: int):
        mgr = IndexGenerationManager(tenant_id=202, model_name="offline", base_dir=str(api_cache))
        barrier.wait(timeout=10)
        path, exists = mgr.get_active_generation_path()
        assert exists is True
        for fname in ("index.faiss", "index.pkl", "bm25.pkl", "manifest.json"):
            fpath = os.path.join(path, fname)
            assert os.path.isfile(fpath), f"Missing {fname} in {path}"
            assert os.path.getsize(fpath) > 0
        return path

    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(hydrate_call, range(8)))

    assert len(set(paths)) == 1


def test_redis_tenant_lock_used_when_configured_and_fallback_when_absent(tmp_path, monkeypatch):
    from search.generation_manager import ProcessTenantLock, RedisTenantLock, acquire_tenant_lock

    events = []

    class FakeRedisLock:
        def __init__(self, name, timeout, blocking_timeout):
            self.name = name
            self.timeout = timeout
            self.blocking_timeout = blocking_timeout

        def acquire(self, blocking=True):
            events.append(("acquire", self.name, self.timeout, self.blocking_timeout, blocking))
            return True

        def release(self):
            events.append(("release", self.name))

    class FakeRedisClient:
        def lock(self, name, timeout=None, blocking_timeout=None):
            return FakeRedisLock(name, timeout, blocking_timeout)

    fake_redis_mod = SimpleNamespace(from_url=lambda url: FakeRedisClient())
    monkeypatch.setitem(sys.modules, "redis", fake_redis_mod)
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")

    lock_path = str(tmp_path / ".generation.lock")
    lock = acquire_tenant_lock(tenant_id=42, model_slug="all-MiniLM-L6-v2", lock_path=lock_path, timeout=15.0)
    assert isinstance(lock, RedisTenantLock)

    with lock:
        events.append(("inside",))

    assert events == [
        ("acquire", "dataspeak:gen_lock:42:all-MiniLM-L6-v2", 120, 15.0, True),
        ("inside",),
        ("release", "dataspeak:gen_lock:42:all-MiniLM-L6-v2"),
    ]

    # Fallback to ProcessTenantLock when REDIS_URL and CELERY_BROKER_URL are absent
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    fallback_lock = acquire_tenant_lock(tenant_id=42, model_slug="all-MiniLM-L6-v2", lock_path=lock_path, timeout=5.0)
    assert isinstance(fallback_lock, ProcessTenantLock)
    with fallback_lock:
        assert os.path.exists(lock_path)


def test_s3_reconcile_indexes_and_pruning(isolated_db, tmp_path, monkeypatch):
    import models
    from routers import documents
    from scripts.reconcile_indexes import reconcile_indexes
    from search.generation_manager import IndexGenerationManager

    stub_s3 = _setup_s3_stub(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(documents, "_document_embeddings", lambda model: OfflineEmbeddings())

    tenant = models.Tenant(name="S3 Reconcile")
    isolated_db.add(tenant)
    isolated_db.flush()
    doc = models.Document(tenant_id=tenant.id, name="s3_doc.txt", file_type="TXT", status="Completed")
    isolated_db.add(doc)
    isolated_db.flush()
    chunk = models.DocumentChunk(document_id=doc.id, chunk_index=0, content="S3 reconciliation content.")
    isolated_db.add(chunk)
    isolated_db.commit()

    # Dry-run detects missing generation in S3
    dry_report = reconcile_indexes(dry_run=True, db=isolated_db)
    assert dry_report["generation_reports"][0]["issues"] == ["missing_or_invalid_generation"]

    # Fix repairs and publishes to S3
    fix_report = reconcile_indexes(dry_run=False, db=isolated_db)
    assert fix_report["generation_reports"][0]["repaired"] is True

    # Subsequent dry-run sees no issues
    clean_report = reconcile_indexes(dry_run=True, db=isolated_db)
    assert clean_report["generation_reports"][0]["issues"] == []

    # Verify S3 pruning keeps at most 3 generations
    mgr = IndexGenerationManager(tenant.id, "all-MiniLM-L6-v2")
    emb = OfflineEmbeddings()
    for i in range(4):
        mgr.build_and_publish_generation(
            embeddings_model=emb,
            new_chunks=[f"Chunk {i}"],
            new_metadatas=[{"document_id": doc.id, "chunk_id": chunk.id}],
            all_bm25_chunks=[],
            full_rebuild=True,
        )
    s3_prefixes = stub_s3.list_prefixes(f"indexes/tenant_{tenant.id}_all-MiniLM-L6-v2/")
    gen_prefixes = [p for p in s3_prefixes if p.rstrip("/").split("/")[-1].startswith("gen_")]
    assert len(gen_prefixes) <= 3

