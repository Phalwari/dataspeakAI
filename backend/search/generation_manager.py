import os
import re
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


def get_faiss_sq8_threshold() -> int:
    raw = (os.getenv("FAISS_SQ8_THRESHOLD_VECTORS", "50000") or "50000").strip()
    try:
        return int(raw)
    except ValueError:
        return 50000


def maybe_quantize_faiss_index(index: Any, threshold: Optional[int] = None) -> Tuple[Any, str]:
    """Auto-quantize flat FAISS indexes exceeding threshold into IndexScalarQuantizer (QT_8bit / SQ8)."""
    import faiss

    resolved_threshold = get_faiss_sq8_threshold() if threshold is None else int(threshold)
    if isinstance(index, faiss.IndexScalarQuantizer):
        return index, "SQ8"
    if resolved_threshold <= 0:
        return index, "Flat"
    ntotal = int(getattr(index, "ntotal", 0) or 0)
    if ntotal <= resolved_threshold:
        return index, "Flat"
    dim = int(getattr(index, "d", 0) or 0)
    if dim <= 0 or not hasattr(index, "reconstruct_n"):
        return index, "Flat"
    vectors = index.reconstruct_n(0, ntotal)
    sq_index = faiss.IndexScalarQuantizer(dim, faiss.ScalarQuantizer.QT_8bit)
    sq_index.train(vectors)
    sq_index.add(vectors)
    return sq_index, "SQ8"


class IndexGenerationManager:
    """
    Manages immutable index generations for FAISS and BM25 per tenant and embedding model.
    Enforces atomic publication, integrity verification, and zero-downtime pointer swaps (NR-2.2-B-T07).
    """
    def __init__(
        self,
        tenant_id: int,
        model_name: str = "all-MiniLM-L6-v2",
        base_dir: str = "vector_store",
        provider_name: Optional[str] = None,
    ):
        self.tenant_id = tenant_id
        self.model_name = model_name or "all-MiniLM-L6-v2"
        self.provider_name = (
            provider_name
            or os.getenv("EMBEDDING_PROVIDER", "local_minilm").strip().lower()
            or "local_minilm"
        )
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
        if not os.path.isdir(gen_path):
            return False
        base_ok = all(
            os.path.isfile(os.path.join(gen_path, fname))
            for fname in ("index.faiss", "index.pkl", "manifest.json")
        )
        if not base_ok:
            return False
        has_bm25s = os.path.isfile(os.path.join(gen_path, "bm25s", "manifest.json"))
        has_legacy = os.path.isfile(os.path.join(gen_path, "bm25.pkl"))
        return has_bm25s or has_legacy

    def _resolve_safe_gen_path(self, gen_name: Any) -> str:
        if not isinstance(gen_name, str) or not re.fullmatch(r"gen_\d+_[a-f0-9]+", gen_name):
            raise ValueError(f"Invalid generation name: {gen_name!r}")
        tenant_root = os.path.abspath(self.tenant_dir)
        gen_path = os.path.abspath(os.path.join(tenant_root, gen_name))
        if os.path.commonpath([tenant_root, gen_path]) != tenant_root or gen_path == tenant_root:
            raise ValueError(f"Unsafe generation path: {gen_name!r}")
        return gen_path

    def _hydrate_generation_from_s3(self, gen_name: str, pointer_bytes: bytes) -> Optional[str]:
        gen_path = self._resolve_safe_gen_path(gen_name)
        from services.storage import get_storage_service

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
                if os.path.exists(gen_path) and not self._is_complete_generation_dir(gen_path):
                    shutil.rmtree(gen_path, ignore_errors=True)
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

    def get_active_generation(self, strict: bool = False) -> Tuple[str, str, bool]:
        """Return (index_path, generation_id, exists) from a single atomic pointer read."""
        if _is_s3_backend():
            try:
                from services.storage import get_storage_service
                storage = get_storage_service()
                pointer_bytes = storage.get_bytes(self.s3_pointer_key)
                if pointer_bytes is None:
                    return self.tenant_dir, "none", False
                data = json.loads(pointer_bytes.decode("utf-8"))
                gen_name = data.get("active_generation")
                gen_path = self._resolve_safe_gen_path(gen_name)
                if self._is_complete_generation_dir(gen_path):
                    return gen_path, str(gen_name), True
                hydrated = self._hydrate_generation_from_s3(gen_name, pointer_bytes)
                if hydrated is None:
                    raise RuntimeError(f"Failed to hydrate active generation {gen_name} from S3")
                return hydrated, str(gen_name), True
            except Exception as e:
                print(f"[IndexGenerationManager] Failed hydrating active generation from S3: {e}")
                if strict:
                    raise
                return self.tenant_dir, "none", False

        if os.path.exists(self.pointer_file):
            try:
                with open(self.pointer_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    gen_name = data.get("active_generation")
                    if gen_name:
                        gen_path = os.path.join(self.tenant_dir, gen_name)
                        if os.path.exists(gen_path) and os.path.exists(os.path.join(gen_path, "index.faiss")):
                            return gen_path, str(gen_name), True
            except Exception as e:
                print(f"[IndexGenerationManager] Failed reading active generation pointer: {e}")

        legacy_path: Optional[str] = None
        if os.path.exists(os.path.join(self.tenant_dir, "index.faiss")):
            legacy_path = self.tenant_dir
        elif os.path.exists(os.path.join(self.legacy_dir, "index.faiss")):
            legacy_path = self.legacy_dir

        if legacy_path is not None:
            parts = [os.path.basename(os.path.abspath(legacy_path))]
            for fname in ("index.faiss", "index.pkl", "bm25.pkl", os.path.join("bm25s", "manifest.json")):
                fpath = os.path.join(legacy_path, fname)
                if os.path.exists(fpath):
                    try:
                        st = os.stat(fpath)
                        parts.append(f"{fname}:{st.st_mtime_ns}:{st.st_size}")
                    except OSError:
                        parts.append(f"{fname}:err")
            gen_id = f"legacy:{':'.join(parts)}" if len(parts) > 1 else "none"
            return legacy_path, gen_id, True

        return self.tenant_dir, "none", False

    def get_active_generation_path(self, strict: bool = False) -> Tuple[str, bool]:
        """
        Returns (path, exists).
        In S3 mode, reads active_generation.json from storage_service and hydrates locally on cache miss.
        When strict=True (write path), raises on S3 read/hydration errors or invalid pointers instead of
        returning (tenant_dir, False).
        If active_generation.json exists locally, returns the directory of the active generation.
        Falls back to tenant_dir if index.faiss exists there, then legacy_dir.
        """
        path, _, exists = self.get_active_generation(strict=strict)
        return path, exists

    def get_active_generation_id(self) -> str:
        """Return active generation ID, or a file-mtime fingerprint for unversioned legacy directories."""
        _, gen_id, _ = self.get_active_generation(strict=False)
        return gen_id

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

            gen_id = f"gen_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
            staging_gen_dir = os.path.join(staging_root, gen_id)
            os.makedirs(staging_gen_dir, exist_ok=True)

            target_gen_dir = os.path.join(self.tenant_dir, gen_id)

            try:
                if source_snapshot is not None:
                    new_chunks, new_metadatas = source_snapshot()
                    full_rebuild = True
                # 1. FAISS Build
                if not full_rebuild:
                    active_path, active_exists = self.get_active_generation_path(strict=True)
                else:
                    active_path, active_exists = self.tenant_dir, False
                # Force full_rebuild when an active SQ8 index is encountered (SI-5.1-B-T03)
                if active_exists and not full_rebuild:
                    vectorstore = FAISS.load_local(active_path, embeddings_model, allow_dangerous_deserialization=True)
                    import faiss as _faiss

                    if isinstance(getattr(vectorstore, "index", None), _faiss.IndexScalarQuantizer):
                        full_rebuild = True
                        active_exists = False
                if active_exists and not full_rebuild:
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

                quant_mode = "Flat"
                if hasattr(vectorstore, "index") and vectorstore.index is not None:
                    vectorstore.index, quant_mode = maybe_quantize_faiss_index(vectorstore.index)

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
                             "sha256": hashlib.sha256((chunk["metadata"].get("raw_content") or chunk["content"]).encode("utf-8")).hexdigest()}
                            for chunk in generation_chunks]
                with open(os.path.join(staging_gen_dir, "manifest.json"), "w", encoding="utf-8") as handle:
                    json.dump(manifest, handle)

                # 3. Integrity Probe
                probe_store = FAISS.load_local(staging_gen_dir, embeddings_model, allow_dangerous_deserialization=True)
                if probe_store.index.ntotal:
                    probe_store.similarity_search("healthcheck", k=1)
                if not os.path.exists(os.path.join(staging_gen_dir, "index.faiss")):
                    raise RuntimeError("Integrity probe failed: index.faiss not created in staging")
                from search.bm25_index import has_lexical_index_artifacts

                if not has_lexical_index_artifacts(staging_gen_dir):
                    raise RuntimeError("Integrity probe failed: lexical index (bm25s/manifest.json or bm25.pkl) not created in staging")

                # 4. Atomic Publication
                shutil.move(staging_gen_dir, target_gen_dir)

                pointer_data = {
                    "active_generation": gen_id,
                    "model_name": self.model_name,
                    "provider_name": self.provider_name,
                    "model_slug": self.model_slug,
                    "published_at": time.time(),
                    "chunk_count": len(generation_chunks),
                    "quantization": quant_mode,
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

                src_bm25s_dir = os.path.join(target_gen_dir, "bm25s")
                dst_bm25s_dir = os.path.join(self.tenant_dir, "bm25s")
                if os.path.isdir(src_bm25s_dir):
                    if os.path.isdir(dst_bm25s_dir):
                        shutil.rmtree(dst_bm25s_dir, ignore_errors=True)
                    shutil.copytree(src_bm25s_dir, dst_bm25s_dir)

                # Also sync bm25.pkl to legacy_dir for non-slugged backwards compatibility
                legacy_bm25 = os.path.join(self.legacy_dir, "bm25.pkl")
                src_bm25 = os.path.join(target_gen_dir, "bm25.pkl")
                if os.path.exists(src_bm25):
                    os.makedirs(self.legacy_dir, exist_ok=True)
                    shutil.copy2(src_bm25, legacy_bm25)

                if _is_s3_backend():
                    self._prune_old_generations(keep=3, active_gen=gen_id)

                try:
                    from search.index_cache import get_tenant_index_cache
                    get_tenant_index_cache().invalidate_tenant(self.tenant_id, self.model_name)
                except Exception:
                    pass

                # Readers can have pinned an older generation. Retention/cleanup
                # is an explicit reconciliation operation, not part of publication.

                return gen_id

            except Exception as e:
                if os.path.exists(staging_gen_dir):
                    shutil.rmtree(staging_gen_dir, ignore_errors=True)
                raise e

    @staticmethod
    def _gen_sort_key(name: str) -> Tuple[int, str]:
        parts = name.split("_", 2)
        if len(parts) >= 2 and parts[1].isdigit():
            return (int(parts[1]), name)
        return (0, name)

    @classmethod
    def _select_generations_to_prune(cls, entries: List[str], keep: int, active_gen: Optional[str]) -> List[str]:
        if keep < 1:
            return [g for g in entries if g != active_gen]
        if active_gen:
            non_active = [g for g in entries if g != active_gen]
            non_active.sort(key=cls._gen_sort_key, reverse=True)
            return non_active[keep - 1:]
        ordered = sorted(entries, key=cls._gen_sort_key, reverse=True)
        return ordered[keep:]

    def _prune_old_generations(self, keep: int = 3, active_gen: Optional[str] = None):
        try:
            if os.path.isdir(self.tenant_dir):
                entries = [
                    d for d in os.listdir(self.tenant_dir)
                    if d.startswith("gen_") and os.path.isdir(os.path.join(self.tenant_dir, d))
                ]
                for old_gen in self._select_generations_to_prune(entries, keep, active_gen):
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
                for old_gen in self._select_generations_to_prune(s3_gens, keep, active_gen):
                    storage.delete_prefix(f"{self.s3_prefix}/{old_gen}/")
        except Exception as e:
            print(f"[IndexGenerationManager] Generation prune note: {e}")
