"""SI-1.3-B-T02: Pickle-free bm25s mmap lexical index with legacy BM25Okapi rollback."""
import json
import math
import os
import pickle
import re
from typing import Any, Dict, List, Optional, Set

try:
    from rank_bm25 import BM25Okapi  # type: ignore
except ImportError:
    class BM25Okapi:
        """Pure-Python standard BM25Okapi implementation fallback."""

        def __init__(self, corpus, k1=1.5, b=0.75, epsilon=0.25):
            self.k1 = k1
            self.b = b
            self.epsilon = epsilon
            self.corpus_size = len(corpus)
            self.avgdl = sum(len(x) for x in corpus) / self.corpus_size if self.corpus_size > 0 else 0
            self.doc_freqs = []
            self.idf = {}
            self.doc_len = []
            self.nd = {}
            self._initialize(corpus)

        def _initialize(self, corpus):
            for document in corpus:
                self.doc_len.append(len(document))
                frequencies = {}
                for word in document:
                    frequencies[word] = frequencies.get(word, 0) + 1
                self.doc_freqs.append(frequencies)
                for word in frequencies.keys():
                    self.nd[word] = self.nd.get(word, 0) + 1
            for word, freq in self.nd.items():
                idf = math.log((self.corpus_size - freq + 0.5) / (freq + 0.5) + 1)
                self.idf[word] = idf

        def get_scores(self, query):
            score = [0.0] * self.corpus_size
            doc_len = self.doc_len
            for q in query:
                q_freq = [doc.get(q, 0) for doc in self.doc_freqs]
                q_idf = self.idf.get(q, 0.0)
                for i in range(self.corpus_size):
                    if q_freq[i] == 0:
                        continue
                    score[i] += (q_idf * q_freq[i] * (self.k1 + 1)) / (
                        q_freq[i] + self.k1 * (1 - self.b + self.b * doc_len[i] / (self.avgdl or 1))
                    )
            return score


def get_lexical_index_backend() -> str:
    raw = (os.getenv("LEXICAL_INDEX_BACKEND") or "bm25s").strip().lower()
    return raw or "bm25s"


def has_lexical_index_artifacts(index_dir: str) -> bool:
    """Return True if index_dir contains either a bm25s/manifest.json or legacy bm25.pkl."""
    if not index_dir or not os.path.isdir(index_dir):
        return False
    return os.path.isfile(os.path.join(index_dir, "bm25s", "manifest.json")) or os.path.isfile(
        os.path.join(index_dir, "bm25.pkl")
    )


class BM25IndexManager:
    def __init__(self, tenant_id: int, index_dir: Optional[str] = None):
        self.tenant_id = tenant_id
        self.index_dir = index_dir or f"vector_store/tenant_{tenant_id}"
        self.backend = get_lexical_index_backend()
        self.index_file = os.path.join(self.index_dir, "bm25.pkl")
        self.bm25s_dir = os.path.join(self.index_dir, "bm25s")
        self.bm25s_manifest = os.path.join(self.bm25s_dir, "manifest.json")
        os.makedirs(self.index_dir, exist_ok=True)

        self.bm25: Optional[Any] = None
        self.bm25s_retriever: Optional[Any] = None
        self.doc_ids: List[int] = []
        self.chunk_metadatas: List[Dict[str, Any]] = []
        self.corpus: List[List[str]] = []
        self.needs_rebuild: bool = False

        self.load_index()

    @staticmethod
    def tokenize(text: str) -> List[str]:
        tokens: List[str] = []
        for raw in (text or "").lower().split():
            cleaned = re.sub(r"^[^a-z0-9]+|[^a-z0-9%]+$", "", raw)
            if cleaned:
                tokens.append(cleaned)
        return tokens

    def build_index(self, chunks: List[Dict[str, Any]]):
        """chunks: List of dicts with keys 'id', 'content', 'metadata'."""
        self.doc_ids = []
        self.chunk_metadatas = []
        self.corpus = []
        self.needs_rebuild = False

        for c in chunks:
            tokens = self.tokenize(c.get("indexed_content") or c["content"])
            self.corpus.append(tokens)
            self.doc_ids.append(c["id"])
            self.chunk_metadatas.append(c.get("metadata", {}))

        if self.backend == "legacy_bm25":
            self.bm25 = BM25Okapi(self.corpus) if any(self.corpus) else None
            self.bm25s_retriever = None
        else:
            self.bm25 = None
            if any(self.corpus):
                import bm25s

                retriever = bm25s.BM25()
                retriever.index(self.corpus, show_progress=False)
                self.bm25s_retriever = retriever
            else:
                self.bm25s_retriever = None
        self.save_index()

    def search(
        self,
        query: str,
        top_k: int = 50,
        allowed_chunk_ids: Optional[Set[int]] = None,
    ) -> List[Dict[str, Any]]:
        if not self.doc_ids:
            return []
        if allowed_chunk_ids is not None and len(allowed_chunk_ids) == 0:
            return []
        query_tokens = self.tokenize(query)
        if not query_tokens:
            return []

        allowed_set = (
            {int(cid) for cid in allowed_chunk_ids if cid is not None}
            if allowed_chunk_ids is not None
            else None
        )

        def _is_allowed(idx: int) -> bool:
            if allowed_set is None:
                return True
            try:
                return int(self.doc_ids[idx]) in allowed_set
            except (TypeError, ValueError):
                return self.doc_ids[idx] in allowed_chunk_ids  # type: ignore[operator]

        if self.bm25s_retriever is not None:
            # When ACL-masked, retrieve over the full corpus (or mask before top-k)
            # so low-selectivity callers (< 2-5%) never suffer top-k starvation.
            k = min(max(1, int(top_k)), len(self.doc_ids))
            retrieve_k = len(self.doc_ids) if allowed_set is not None else k
            docs_arr, scores_arr = self.bm25s_retriever.retrieve(
                [query_tokens], k=retrieve_k, show_progress=False
            )
            results: List[Dict[str, Any]] = []
            seen_idxs = set()
            for idx_raw, score_raw in zip(docs_arr[0], scores_arr[0]):
                idx = int(idx_raw)
                score = float(score_raw)
                if idx < 0 or idx >= len(self.doc_ids) or not _is_allowed(idx):
                    continue
                token_match = (
                    any(t in self.corpus[idx] for t in query_tokens)
                    if (idx < len(self.corpus) and query_tokens)
                    else False
                )
                if score <= 0 and not token_match:
                    continue
                effective_score = score if score > 0 else 0.1
                results.append(
                    {
                        "chunk_id": self.doc_ids[idx],
                        "score": effective_score,
                        "metadata": self.chunk_metadatas[idx],
                    }
                )
                seen_idxs.add(idx)
                if len(results) >= k:
                    break
            if len(results) < k and self.corpus:
                for idx in range(len(self.doc_ids)):
                    if idx in seen_idxs or not _is_allowed(idx):
                        continue
                    if idx < len(self.corpus) and any(t in self.corpus[idx] for t in query_tokens):
                        results.append(
                            {
                                "chunk_id": self.doc_ids[idx],
                                "score": 0.1,
                                "metadata": self.chunk_metadatas[idx],
                            }
                        )
                        if len(results) >= k:
                            break
            return results

        if not self.bm25:
            return []

        scores = self.bm25.get_scores(query_tokens)
        indexed_scores = [
            (idx, score) for idx, score in enumerate(scores) if _is_allowed(idx)
        ]
        indexed_scores.sort(key=lambda x: x[1], reverse=True)

        results = []
        for idx, score in indexed_scores[:top_k]:
            token_match = (
                any(t in self.corpus[idx] for t in query_tokens)
                if (idx < len(self.corpus) and query_tokens)
                else False
            )
            if score <= 0 and not token_match:
                continue
            effective_score = float(score) if score > 0 else 0.1
            results.append(
                {
                    "chunk_id": self.doc_ids[idx],
                    "score": effective_score,
                    "metadata": self.chunk_metadatas[idx],
                }
            )
        return results

    def save_index(self):
        if self.backend == "legacy_bm25":
            with open(self.index_file, "wb") as f:
                pickle.dump(
                    {
                        "doc_ids": self.doc_ids,
                        "chunk_metadatas": self.chunk_metadatas,
                        "corpus": self.corpus,
                    },
                    f,
                )
            return

        os.makedirs(self.bm25s_dir, exist_ok=True)
        if self.bm25s_retriever is not None:
            self.bm25s_retriever.save(self.bm25s_dir)
        manifest = {
            "backend": "bm25s",
            "doc_ids": self.doc_ids,
            "chunk_metadatas": self.chunk_metadatas,
            "corpus": self.corpus,
        }
        with open(self.bm25s_manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f)

    def load_index(self):
        if self.backend != "legacy_bm25":
            if os.path.isfile(self.bm25s_manifest):
                try:
                    import bm25s

                    with open(self.bm25s_manifest, "r", encoding="utf-8") as f:
                        manifest = json.load(f)
                    self.doc_ids = list(manifest.get("doc_ids") or [])
                    self.chunk_metadatas = list(manifest.get("chunk_metadatas") or [])
                    self.corpus = list(manifest.get("corpus") or [])
                    if self.doc_ids:
                        self.bm25s_retriever = bm25s.BM25.load(self.bm25s_dir, mmap=True)
                    self.needs_rebuild = False
                except Exception as e:
                    print(f"Failed to load bm25s index for tenant {self.tenant_id}: {e}")
                    self.needs_rebuild = True
                return
            if os.path.exists(self.index_file):
                # Legacy bm25.pkl present under bm25s backend: signal clean rebuild without pickle.load
                self.needs_rebuild = True
            return

        if os.path.exists(self.index_file):
            try:
                with open(self.index_file, "rb") as f:
                    data = pickle.load(f)
                    self.doc_ids = data.get("doc_ids", [])
                    self.chunk_metadatas = data.get("chunk_metadatas", [])
                    self.corpus = data.get("corpus", [])
                    if self.corpus:
                        self.bm25 = BM25Okapi(self.corpus)
            except Exception as e:
                print(f"Failed to load BM25 index for tenant {self.tenant_id}: {e}")
