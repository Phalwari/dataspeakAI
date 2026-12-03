import os
import json
import time
import uuid
import shutil
import threading
import hashlib
from typing import List, Dict, Any, Tuple, Optional, Callable, Set
from search.bm25_index import BM25IndexManager

# Lock registry to serialize index builds per (tenant_id, model_slug)
_generation_locks: Dict[Tuple[int, str], threading.Lock] = {}
_registry_lock = threading.Lock()

class ProcessTenantLock:
    """
    Cross-process file lock ensuring mutual exclusion for multi-worker (Uvicorn/Celery) deployments.
    """
    def __init__(self, lock_path: str, timeout: float = 60.0):
        self.lock_path = lock_path
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        start = time.time()
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        while True:
            try:
                self.fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except (BlockingIOError, PermissionError, OSError):
                if self.fd is not None:
                    try:
                        os.close(self.fd)
                    except OSError:
                        pass
                    self.fd = None
                if time.time() - start > self.timeout:
                    raise TimeoutError("Index publication lock is busy; retry the operation")
                time.sleep(0.05)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.fd is not None:
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fd, fcntl.LOCK_UN)
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None


class RedisTenantLock:
    """
    Distributed lock backed by Redis for multi-container index publication.
    """
    def __init__(self, redis_url: str, tenant_id: int, model_slug: str, timeout: float = 60.0):
        import redis
        self.redis_url = redis_url
        self.lock_name = f"dataspeak:gen_lock:{tenant_id}:{model_slug}"
        self.timeout = timeout
        self._client = redis.from_url(redis_url)
        self._lock = self._client.lock(self.lock_name, timeout=120, blocking_timeout=timeout)

    def __enter__(self):
        acquired = self._lock.acquire(blocking=True)
        if not acquired:
            raise TimeoutError("Index publication lock is busy; retry the operation")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            self._lock.release()
        except Exception:
            pass


def acquire_tenant_lock(tenant_id: int, model_slug: str, lock_path: str, timeout: float = 60.0):
    """
    Return a RedisTenantLock when Redis is configured via REDIS_URL or CELERY_BROKER_URL,
    falling back to ProcessTenantLock otherwise.
    """
    redis_url = (os.getenv("REDIS_URL") or "").strip()
    if not redis_url:
        broker_url = (os.getenv("CELERY_BROKER_URL") or "").strip()
        if broker_url.startswith(("redis://", "rediss://", "unix://")):
            redis_url = broker_url
    if redis_url:
        return RedisTenantLock(redis_url, tenant_id, model_slug, timeout=timeout)
    return ProcessTenantLock(lock_path, timeout=timeout)


def _is_s3_backend() -> bool:
    return os.getenv("STORAGE_BACKEND", "local").strip().lower() == "s3"

def get_tenant_generation_lock(tenant_id: int, model_slug: str) -> threading.Lock:
    key = (tenant_id, model_slug)
    with _registry_lock:
        if key not in _generation_locks:
            _generation_locks[key] = threading.Lock()
        return _generation_locks[key]

class IndexGenerationManager:
    """
    Manages immutable index generations for FAISS and BM25 per tenant and embedding model.
    Enforces atomic publication, integrity verification, and zero-downtime pointer swaps (NR-2.2-B-T07).
    """
    def __init__(self, tenant_id: int, model_name: str = "all-MiniLM-L6-v2", base_dir: str = "vector_store"):
        self.tenant_id = tenant_id
        self.model_name = model_name or "all-MiniLM-L6-v2"
        clean_model = "".join(c if (c.isalnum() or c in "_-.") else "_" for c in self.model_name).strip("._")
        self.model_slug = clean_model or "all-MiniLM-L6-v2"
        self.base_dir = base_dir
        self.tenant_dir = os.path.join(self.base_dir, f"tenant_{tenant_id}_{self.model_slug}")
        self.legacy_dir = os.path.join(self.base_dir, f"tenant_{tenant_id}")
        self.pointer_file = os.path.join(self.tenant_dir, "active_generation.json")
        self.lock_file = os.path.join(self.tenant_dir, ".generation.lock")
        self.s3_prefix = f"indexes/tenant_{tenant_id}_{self.model_slug}"
        self.s3_pointer_key = f"{self.s3_prefix}/active_generation.json"

    def _is_complete_generation_dir(self, gen_path: str) -> bool:
        return (
            os.path.isdir(gen_path)
            and os.path.exists(os.path.join(gen_path, "index.faiss"))
            and os.path.exists(os.path.join(gen_path, "bm25.pkl"))
        )

    def _hydrate_generation_from_s3(self, gen_name: str, pointer_bytes: bytes) -> Optional[str]:
        if not isinstance(gen_name, str) or not gen_name or "/" in gen_name or "\\" in gen_name or ".." in gen_name:
            return None
        from services.storage import get_storage_service

        gen_path = os.path.join(self.tenant_dir, gen_name)
        hydrate_lock = get_tenant_generation_lock(self.tenant_id, f"hydrate_{self.model_slug}_{gen_name}")
        with hydrate_lock:
            if self._is_complete_generation_dir(gen_path):
                return gen_path

            os.makedirs(self.tenant_dir, exist_ok=True)
            hydrating_dir = os.path.join(self.tenant_dir, f".hydrating_{uuid.uuid4().hex[:12]}")
            os.makedirs(hydrating_dir, exist_ok=True)
            try:
                storage = get_storage_service()
                ok = storage.download_directory(f"{self.s3_prefix}/{gen_name}", hydrating_dir)
                if not ok or not self._is_complete_generation_dir(hydrating_dir):
                    shutil.rmtree(hydrating_dir, ignore_errors=True)
                    return None
                try:
                    os.replace(hydrating_dir, gen_path)
                except OSError:
                    if self._is_complete_generation_dir(gen_path):
                        shutil.rmtree(hydrating_dir, ignore_errors=True)
                    else:
                        raise
                temp_pointer = os.path.join(self.tenant_dir, f"active_generation_{uuid.uuid4().hex[:8]}.tmp")
                with open(temp_pointer, "wb") as f:
                    f.write(pointer_bytes)
                os.replace(temp_pointer, self.pointer_file)
                return gen_path
            except Exception:
                shutil.rmtree(hydrating_dir, ignore_errors=True)
                raise

    def get_active_generation_path(self) -> Tuple[str, bool]:
        """
        Returns (path, exists).
        In S3 mode, reads active_generation.json from storage_service and hydrates locally on cache miss.
        If active_generation.json exists locally, returns the directory of the active generation.
        Falls back to tenant_dir if index.faiss exists there, then legacy_dir.
        """
        if _is_s3_backend():
            try:
                from services.storage import get_storage_service
                storage = get_storage_service()
                pointer_bytes = storage.get_bytes(self.s3_pointer_key)
                if pointer_bytes is not None:
                    data = json.loads(pointer_bytes.decode("utf-8"))
                    gen_name = data.get("active_generation")
                    if gen_name:
                        gen_path = os.path.join(self.tenant_dir, gen_name)
                        if self._is_complete_generation_dir(gen_path):
                            return gen_path, True
                        hydrated = self._hydrate_generation_from_s3(gen_name, pointer_bytes)
                        if hydrated is not None:
                            return hydrated, True
            except Exception as e:
                print(f"[IndexGenerationManager] Failed hydrating active generation from S3: {e}")
            return self.tenant_dir, False

        if os.path.exists(self.pointer_file):
            try:
                with open(self.pointer_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    gen_name = data.get("active_generation")
                    if gen_name:
                        gen_path = os.path.join(self.tenant_dir, gen_name)
                        if os.path.exists(gen_path) and os.path.exists(os.path.join(gen_path, "index.faiss")):
                            return gen_path, True
            except Exception as e:
                print(f"[IndexGenerationManager] Failed reading active generation pointer: {e}")

        if os.path.exists(os.path.join(self.tenant_dir, "index.faiss")):
            return self.tenant_dir, True
        if os.path.exists(os.path.join(self.legacy_dir, "index.faiss")):
            return self.legacy_dir, True
        return self.tenant_dir, False

    def build_and_publish_generation(
        self,
        embeddings_model: Any,
        new_chunks: List[str],
        new_metadatas: List[Dict[str, Any]],
        all_bm25_chunks: List[Dict[str, Any]],
        full_rebuild: bool = False,
        live_document_ids: Optional[Callable[[], Set[int]]] = None,
        source_snapshot: Optional[Callable[[], Tuple[List[str], List[Dict[str, Any]]]]] = None,
    ) -> str:
        """
        Builds a new immutable index generation in a staging area, runs integrity validation,
        and atomically swaps the active pointer upon success.
        """
        from langchain_community.vectorstores import FAISS

        thread_lock = get_tenant_generation_lock(self.tenant_id, self.model_slug)
        with thread_lock, acquire_tenant_lock(self.tenant_id, self.model_slug, self.lock_file):
            os.makedirs(self.tenant_dir, exist_ok=True)
            staging_root = os.path.join(self.tenant_dir, ".staging")
            os.makedirs(staging_root, exist_ok=True)

            gen_id = f"gen_{int(time.time())}_{uuid.uuid4().hex[:8]}"
            staging_gen_dir = os.path.join(staging_root, gen_id)
            os.makedirs(staging_gen_dir, exist_ok=True)

            target_gen_dir = os.path.join(self.tenant_dir, gen_id)

            try:
                if source_snapshot is not None:
                    new_chunks, new_metadatas = source_snapshot()
                    full_rebuild = True
                # 1. FAISS Build
                active_path, active_exists = self.get_active_generation_path()
                if active_exists and not full_rebuild:
                    vectorstore = FAISS.load_local(active_path, embeddings_model, allow_dangerous_deserialization=True)
                    # Dimension validation (T06)
                    if hasattr(vectorstore, "index") and hasattr(vectorstore.index, "d"):
                        test_vec = embeddings_model.embed_query("dimension_check")
                        if len(test_vec) != vectorstore.index.d:
                            raise ValueError(
                                f"Vector dimension mismatch: query embedding has dimension {len(test_vec)} "
                                f"but index expects {vectorstore.index.d}. Please re-index documents with the matching model."
                            )

                    # Prune pre-existing vectors for incoming document IDs to prevent duplicate vectors (F03)
                    doc_ids_to_purge = {m.get("document_id") for m in new_metadatas if m.get("document_id") is not None}
                    if hasattr(vectorstore, "docstore") and hasattr(vectorstore.docstore, "_dict"):
                        existing_ids = [
                            uid for uid, doc_entry in vectorstore.docstore._dict.items()
                            if getattr(doc_entry, "metadata", {}).get("document_id") in doc_ids_to_purge
                        ]
                        if existing_ids:
                            vectorstore.delete(existing_ids)

                    if new_chunks:
                        vectorstore.add_texts(texts=new_chunks, metadatas=new_metadatas)
                else:
                    if not new_chunks:
                        test_vec = embeddings_model.embed_query("init")
                        new_chunks = ["init_placeholder"]
                        new_metadatas = [{"document_id": -1, "source": "init", "is_placeholder": True}]
                    vectorstore = FAISS.from_texts(texts=new_chunks, embedding=embeddings_model, metadatas=new_metadatas)

                # Revalidate tombstones inside the publication lock. Never use the
                # caller's pre-lock SQL snapshot to decide which old vectors survive.
                if live_document_ids is not None:
                    live_ids = live_document_ids()
                    obsolete = [uid for uid, entry in vectorstore.docstore._dict.items()
                                if entry.metadata.get("document_id") not in live_ids]
                    if obsolete:
                        vectorstore.delete(obsolete)

                vectorstore.save_local(staging_gen_dir)

                # 2. BM25 Build strictly inside staging generation directory (F04: never mutate live in-place!)
                bm25_path = os.path.join(staging_gen_dir, "bm25.pkl")
                bm25_manager = BM25IndexManager(tenant_id=self.tenant_id, index_dir=staging_gen_dir)
                # The merged dense generation is the common manifest for both
                # indexes. Concurrent workers may have supplied stale BM25 snapshots.
                supplied_ids = {(c.get("metadata", {}).get("document_id"), c.get("content")): c.get("id")
                                for c in all_bm25_chunks}
                generation_chunks = [
                    {"id": entry.metadata.get("chunk_id") or supplied_ids.get(
                        (entry.metadata.get("document_id"), entry.page_content)) or uid,
                     "content": entry.page_content, "metadata": dict(entry.metadata)}
                    for uid, entry in vectorstore.docstore._dict.items()
                    if not entry.metadata.get("is_placeholder")
                ]
                bm25_manager.build_index(generation_chunks)
                # Compare SQL/index state without deserializing a vector-store pickle.
                manifest = [{"chunk_id": chunk["id"], "document_id": chunk["metadata"].get("document_id"),
                             "version": chunk["metadata"].get("version", 1),
                             "sha256": hashlib.sha256(chunk["content"].encode("utf-8")).hexdigest()}
                            for chunk in generation_chunks]
                with open(os.path.join(staging_gen_dir, "manifest.json"), "w", encoding="utf-8") as handle:
                    json.dump(manifest, handle)

                # 3. Integrity Probe
                probe_store = FAISS.load_local(staging_gen_dir, embeddings_model, allow_dangerous_deserialization=True)
                if probe_store.index.ntotal:
                    probe_store.similarity_search("healthcheck", k=1)
                if not os.path.exists(os.path.join(staging_gen_dir, "index.faiss")):
                    raise RuntimeError("Integrity probe failed: index.faiss not created in staging")
                if not os.path.exists(bm25_path):
                    raise RuntimeError("Integrity probe failed: bm25.pkl not created in staging")

                # 4. Atomic Publication
                shutil.move(staging_gen_dir, target_gen_dir)

                pointer_data = {
                    "active_generation": gen_id,
                    "model_name": self.model_name,
                    "model_slug": self.model_slug,
                    "published_at": time.time(),
                    "chunk_count": len(generation_chunks)
                }
                pointer_payload = json.dumps(pointer_data, indent=2).encode("utf-8")

                if _is_s3_backend():
                    from services.storage import get_storage_service
                    storage = get_storage_service()
                    storage.upload_directory(target_gen_dir, f"{self.s3_prefix}/{gen_id}")
                    storage.put_bytes(self.s3_pointer_key, pointer_payload, content_type="application/json")

                temp_pointer = os.path.join(self.tenant_dir, f"active_generation_{gen_id}.tmp")
                with open(temp_pointer, "wb") as f:
                    f.write(pointer_payload)
                os.replace(temp_pointer, self.pointer_file)

                # Sync index files into tenant_dir directly for backwards compatibility
                for fname in ["index.faiss", "index.pkl", "bm25.pkl"]:
                    src_f = os.path.join(target_gen_dir, fname)
                    dst_f = os.path.join(self.tenant_dir, fname)
                    if os.path.exists(src_f):
                        shutil.copy2(src_f, dst_f)

                # Also sync bm25.pkl to legacy_dir for non-slugged backwards compatibility
                legacy_bm25 = os.path.join(self.legacy_dir, "bm25.pkl")
                src_bm25 = os.path.join(target_gen_dir, "bm25.pkl")
                if os.path.exists(src_bm25):
                    os.makedirs(self.legacy_dir, exist_ok=True)
                    shutil.copy2(src_bm25, legacy_bm25)

                if _is_s3_backend():
                    self._prune_old_generations(keep=3, active_gen=gen_id)

                # Readers can have pinned an older generation. Retention/cleanup
                # is an explicit reconciliation operation, not part of publication.

                return gen_id

            except Exception as e:
                if os.path.exists(staging_gen_dir):
                    shutil.rmtree(staging_gen_dir, ignore_errors=True)
                raise e

    def _prune_old_generations(self, keep: int = 3, active_gen: Optional[str] = None):
        try:
            if os.path.isdir(self.tenant_dir):
                entries = [
                    d for d in os.listdir(self.tenant_dir)
                    if d.startswith("gen_") and os.path.isdir(os.path.join(self.tenant_dir, d))
                ]
                entries.sort(reverse=True)
                to_delete = entries[keep:]
                for old_gen in to_delete:
                    if old_gen != active_gen:
                        shutil.rmtree(os.path.join(self.tenant_dir, old_gen), ignore_errors=True)
            if _is_s3_backend():
                from services.storage import get_storage_service
                storage = get_storage_service()
                prefixes = storage.list_prefixes(f"{self.s3_prefix}/")
                s3_gens = [
                    p.rstrip("/").split("/")[-1]
                    for p in prefixes
                    if p.rstrip("/").split("/")[-1].startswith("gen_")
                ]
                s3_gens.sort(reverse=True)
                for old_gen in s3_gens[keep:]:
                    if old_gen != active_gen:
                        storage.delete_prefix(f"{self.s3_prefix}/{old_gen}/")
        except Exception as e:
            print(f"[IndexGenerationManager] Generation prune note: {e}")
