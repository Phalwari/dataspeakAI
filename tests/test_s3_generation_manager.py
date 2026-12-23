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
    from search.bm25_index import has_lexical_index_artifacts

    for fname in ("index.faiss", "index.pkl", "manifest.json"):
        fpath = os.path.join(active_path, fname)
        assert os.path.isfile(fpath), f"Missing hydrated artifact: {fpath}"
        assert os.path.getsize(fpath) > 0
    assert has_lexical_index_artifacts(active_path), f"Missing lexical artifact in {active_path}"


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
        from search.bm25_index import has_lexical_index_artifacts

        for fname in ("index.faiss", "index.pkl", "manifest.json"):
            fpath = os.path.join(path, fname)
            assert os.path.isfile(fpath), f"Missing {fname} in {path}"
            assert os.path.getsize(fpath) > 0
        assert has_lexical_index_artifacts(path), f"Missing lexical artifact in {path}"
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
    assert len(gen_prefixes) == 3

    # Verify S3 orphan prefix detection
    stub_s3.put_bytes(
        "indexes/tenant_9999_offline/active_generation.json",
        json.dumps({"active_generation": "gen_1_deadbeef"}).encode("utf-8"),
    )
    orphan_report = reconcile_indexes(dry_run=True, db=isolated_db)
    assert "indexes/tenant_9999_offline/" in orphan_report["orphan_index_directories"]


def test_s3_incremental_publish_from_cold_second_worker(tmp_path, monkeypatch):
    from langchain_community.vectorstores import FAISS
    from search.bm25_index import BM25IndexManager
    from search.generation_manager import IndexGenerationManager

    _setup_s3_stub(tmp_path, monkeypatch)
    emb = OfflineEmbeddings()

    worker1 = IndexGenerationManager(tenant_id=303, model_name="offline", base_dir=str(tmp_path / "worker1"))
    gen1 = worker1.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Alpha quarterly earnings report."],
        new_metadatas=[{"document_id": 1, "chunk_id": 101, "source": "alpha.txt"}],
        all_bm25_chunks=[],
    )

    # Cold second worker has no local cache; incremental publish must hydrate gen1 and merge Doc 2
    worker2 = IndexGenerationManager(tenant_id=303, model_name="offline", base_dir=str(tmp_path / "worker2"))
    gen2 = worker2.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Beta annual compliance policy."],
        new_metadatas=[{"document_id": 2, "chunk_id": 202, "source": "beta.txt"}],
        all_bm25_chunks=[],
        full_rebuild=False,
    )
    assert gen2 != gen1

    api_mgr = IndexGenerationManager(tenant_id=303, model_name="offline", base_dir=str(tmp_path / "api_cache"))
    active_path, exists = api_mgr.get_active_generation_path()
    assert exists is True

    dense = FAISS.load_local(active_path, emb, allow_dangerous_deserialization=True)
    assert dense.index.ntotal == 2
    doc_ids = {entry.metadata.get("document_id") for entry in dense.docstore._dict.values()}
    assert doc_ids == {1, 2}

    bm25 = BM25IndexManager(303, active_path)
    assert {m["document_id"] for m in bm25.chunk_metadatas} == {1, 2}
    assert len(bm25.search("Alpha")) == 1
    assert len(bm25.search("Beta")) == 1


def test_s3_transient_error_or_hydration_failure_does_not_wipe_index(tmp_path, monkeypatch):
    from search.generation_manager import IndexGenerationManager

    stub_s3 = _setup_s3_stub(tmp_path, monkeypatch)
    emb = OfflineEmbeddings()

    worker1 = IndexGenerationManager(tenant_id=404, model_name="offline", base_dir=str(tmp_path / "worker1"))
    gen1 = worker1.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Preserved tenant knowledge."],
        new_metadatas=[{"document_id": 1, "chunk_id": 1, "source": "keep.txt"}],
        all_bm25_chunks=[],
    )

    # 1. Transient S3 get_bytes error on incremental publish must raise and preserve gen1
    worker2 = IndexGenerationManager(tenant_id=404, model_name="offline", base_dir=str(tmp_path / "worker2"))
    orig_get_bytes = stub_s3.get_bytes

    def failing_get_bytes(key):
        if key.endswith("active_generation.json"):
            raise RuntimeError("Transient S3 outage")
        return orig_get_bytes(key)

    monkeypatch.setattr(stub_s3, "get_bytes", failing_get_bytes)
    with pytest.raises(RuntimeError, match="Transient S3 outage"):
        worker2.build_and_publish_generation(
            embeddings_model=emb,
            new_chunks=["New doc during outage."],
            new_metadatas=[{"document_id": 2, "chunk_id": 2, "source": "new.txt"}],
            all_bm25_chunks=[],
            full_rebuild=False,
        )
    monkeypatch.setattr(stub_s3, "get_bytes", orig_get_bytes)
    pointer = json.loads(stub_s3.get_bytes("indexes/tenant_404_offline/active_generation.json").decode("utf-8"))
    assert pointer["active_generation"] == gen1

    # 2. Hydration failure (download_directory returns False) must raise and preserve gen1
    worker3 = IndexGenerationManager(tenant_id=404, model_name="offline", base_dir=str(tmp_path / "worker3"))
    monkeypatch.setattr(stub_s3, "download_directory", lambda prefix, local_dir: False)
    with pytest.raises(RuntimeError, match="Failed to hydrate"):
        worker3.build_and_publish_generation(
            embeddings_model=emb,
            new_chunks=["Another doc during partial failure."],
            new_metadatas=[{"document_id": 3, "chunk_id": 3, "source": "new2.txt"}],
            all_bm25_chunks=[],
            full_rebuild=False,
        )
    pointer_after = json.loads(stub_s3.get_bytes("indexes/tenant_404_offline/active_generation.json").decode("utf-8"))
    assert pointer_after["active_generation"] == gen1


def test_celery_broker_url_selection_and_redis_timeout(tmp_path, monkeypatch):
    from search.generation_manager import ProcessTenantLock, RedisTenantLock, acquire_tenant_lock

    class TimeoutRedisLock:
        def acquire(self, blocking=True):
            return False

        def release(self):
            pass

    class TimeoutRedisClient:
        def lock(self, name, timeout=None, blocking_timeout=None):
            return TimeoutRedisLock()

    monkeypatch.setitem(sys.modules, "redis", SimpleNamespace(from_url=lambda url: TimeoutRedisClient()))
    monkeypatch.delenv("REDIS_URL", raising=False)

    # CELERY_BROKER_URL with redis:// uses RedisTenantLock and raises TimeoutError on acquire() -> False
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://localhost:6379/1")
    lock_path = str(tmp_path / ".generation.lock")
    lock = acquire_tenant_lock(tenant_id=7, model_slug="offline", lock_path=lock_path, timeout=0.1)
    assert isinstance(lock, RedisTenantLock)
    with pytest.raises(TimeoutError, match="Index publication lock is busy"):
        with lock:
            pass

    # CELERY_BROKER_URL with memory:// falls back to ProcessTenantLock
    monkeypatch.setenv("CELERY_BROKER_URL", "memory://")
    fallback = acquire_tenant_lock(tenant_id=7, model_slug="offline", lock_path=lock_path, timeout=0.1)
    assert isinstance(fallback, ProcessTenantLock)


def test_s3_path_traversal_and_incomplete_cache_recovery(tmp_path, monkeypatch):
    from search.generation_manager import IndexGenerationManager

    stub_s3 = _setup_s3_stub(tmp_path, monkeypatch)
    emb = OfflineEmbeddings()

    worker = IndexGenerationManager(tenant_id=505, model_name="offline", base_dir=str(tmp_path / "worker"))
    gen1 = worker.build_and_publish_generation(
        embeddings_model=emb,
        new_chunks=["Recovery test chunk."],
        new_metadatas=[{"document_id": 1, "chunk_id": 1, "source": "r.txt"}],
        all_bm25_chunks=[],
    )

    api_cache = tmp_path / "api_cache"
    api_mgr = IndexGenerationManager(tenant_id=505, model_name="offline", base_dir=str(api_cache))
    path1, exists1 = api_mgr.get_active_generation_path()
    assert exists1 is True

    # Remove manifest.json to simulate an incomplete local cache; next call must re-hydrate cleanly
    os.remove(os.path.join(path1, "manifest.json"))
    path2, exists2 = api_mgr.get_active_generation_path()
    assert exists2 is True
    assert os.path.isfile(os.path.join(path2, "manifest.json"))

    # Malicious path traversal in S3 active_generation.json must be rejected
    stub_s3.put_bytes(
        "indexes/tenant_505_offline/active_generation.json",
        json.dumps({"active_generation": "../outside"}).encode("utf-8"),
    )
    with pytest.raises(ValueError, match="Invalid generation name"):
        api_mgr.get_active_generation_path(strict=True)
    assert api_mgr.get_active_generation_path(strict=False)[1] is False
    assert gen1.startswith("gen_")


