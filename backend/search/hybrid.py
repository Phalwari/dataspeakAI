from typing import List, Dict, Any, Optional, Tuple
import concurrent.futures
import hashlib
import os
import re
import time


def _chunk_key(doc: Dict[str, Any]) -> str:
    """Identify a passage, never collapse all passages of a document."""
    meta = doc.get("metadata") or {}
    if meta.get("chunk_id") is not None:
        return f"chunk:{meta['document_id'] if 'document_id' in meta else ''}:{meta['chunk_id']}"
    if meta.get("chunk_index") is not None:
        return f"index:{meta.get('document_id')}:{meta['chunk_index']}"
    digest = hashlib.sha256(doc.get("content", "").encode("utf-8")).hexdigest()
    return f"content:{meta.get('document_id')}:{digest}"

def reciprocal_rank_fusion(
    dense_results: List[Dict[str, Any]], 
    sparse_results: List[Dict[str, Any]], 
    k: int = 60,
    top_k: int = 5
) -> List[Dict[str, Any]]:
    """
    RRF_Score(d) = Σ 1 / (k + rank(d))
    """
    rrf_scores: Dict[str, float] = {}
    doc_map: Dict[str, Dict[str, Any]] = {}

    # Process Dense Results
    for rank, doc in enumerate(dense_results, 1):
        doc_key = _chunk_key(doc)
            
        doc_map[doc_key] = doc
        rrf_scores[doc_key] = rrf_scores.get(doc_key, 0.0) + (1.0 / (k + rank))

    # Process Sparse BM25 Results
    for rank, doc in enumerate(sparse_results, 1):
        doc_key = _chunk_key(doc)
            
        doc_map[doc_key] = doc
        rrf_scores[doc_key] = rrf_scores.get(doc_key, 0.0) + (1.0 / (k + rank))

    # Sort candidates by combined RRF score
    sorted_docs = sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)

    fused_results = []
    for doc_key, score in sorted_docs[:top_k]:
        res = doc_map[doc_key].copy()
        res["score"] = float(score)
        fused_results.append(res)

    return fused_results

_cached_cross_encoder = None
_reranker_pool: Optional[concurrent.futures.ThreadPoolExecutor] = None
_RERANKER_MAX_TOKENS = 512


def get_reranker_pool() -> concurrent.futures.ThreadPoolExecutor:
    """Persistent bounded worker pool for Cross-Encoder reranking (eliminates per-query thread leaks)."""
    global _reranker_pool
    if _reranker_pool is None:
        _reranker_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="si1-reranker",
        )
    return _reranker_pool


def _truncate_words(text: str, max_tokens: int = _RERANKER_MAX_TOKENS) -> str:
    words = (text or "").split()
    if len(words) <= max_tokens:
        return text or ""
    return " ".join(words[:max_tokens])


class _FastEmbedRerankerAdapter:
    """Thin adapter exposing .predict(pairs) over fastembed ONNX INT8 TextCrossEncoder."""

    def __init__(self, model_name: str = "Xenova/ms-marco-MiniLM-L-6-v2"):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name=model_name)

    def predict(self, pairs: list) -> list[float]:
        if not pairs:
            return []
        query = pairs[0][0]
        docs = [p[1] for p in pairs]
        return [float(s) for s in self._model.rerank(query, docs)]


def get_cross_encoder():
    global _cached_cross_encoder
    if _cached_cross_encoder is None:
        runtime = (os.getenv("EMBEDDING_RUNTIME_BACKEND") or "onnx_int8").strip().lower()
        if runtime != "torch":
            model_name = (os.getenv("RAG_RERANKER_MODEL") or "Xenova/ms-marco-MiniLM-L-6-v2").strip()
            _cached_cross_encoder = _FastEmbedRerankerAdapter(model_name=model_name)
        else:
            from sentence_transformers import CrossEncoder
            _cached_cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", max_length=_RERANKER_MAX_TOKENS)
    return _cached_cross_encoder


def warmup_cross_encoder() -> None:
    """Warm up the Cross-Encoder reranker at startup to avoid first-query latency spikes."""
    model = get_cross_encoder()
    model.predict([("warmup query", "warmup passage")])

def get_rag_rerank_min_score() -> float:
    raw = (os.getenv("RAG_RERANK_MIN_SCORE", "-4.0") or "-4.0").strip()
    try:
        return float(raw)
    except ValueError:
        return -4.0


def get_rag_rerank_timeout_seconds() -> float:
    raw = (os.getenv("RAG_RERANK_TIMEOUT_SECONDS", "5.0") or "5.0").strip()
    try:
        value = float(raw)
        return value if value > 0 else 5.0
    except ValueError:
        return 5.0


def cross_encoder_rerank(
    query: str,
    candidates: list,
    top_k: int = 5,
    min_score: Optional[float] = None,
    timeout: Optional[float] = None,
) -> list:
    if not candidates:
        return []
    model = get_cross_encoder()
    truncated_query = _truncate_words(query, _RERANKER_MAX_TOKENS)
    pairs = [(truncated_query, _truncate_words(c["content"], _RERANKER_MAX_TOKENS)) for c in candidates]
    effective_timeout = get_rag_rerank_timeout_seconds() if timeout is None else float(timeout)
    pool = get_reranker_pool()
    future = pool.submit(model.predict, pairs)
    try:
        scores = future.result(timeout=effective_timeout)
    except concurrent.futures.TimeoutError as exc:
        future.cancel()
        raise TimeoutError(
            f"CrossEncoder rerank timed out after {effective_timeout:.2f}s"
        ) from exc
    for i, c in enumerate(candidates):
        c["rerank_score"] = float(scores[i])
    sorted_candidates = sorted(candidates, key=lambda x: x["rerank_score"], reverse=True)
    if min_score is not None:
        sorted_candidates = [c for c in sorted_candidates if c["rerank_score"] >= min_score]
    return sorted_candidates[:top_k]


def expand_parent_context(
    hits: List[Dict[str, Any]],
    db: Any = None,
    *,
    tenant_id: Optional[int] = None,
    max_tokens: int = 2400,
) -> List[Dict[str, Any]]:
    """Small-to-Big (parent-child) RAG context assembly (SI-1.3-B-T03).

    Deduplicates matched hierarchy_level==1 child chunks sharing a parent_chunk_id
    and expands them to the hierarchy_level==0 parent section/table, scoped to the
    owning tenant's active non-deleted documents and capped at max_tokens total.
    """
    if not hits:
        return []
    enabled = (os.getenv("RAG_PARENT_CONTEXT_EXPANSION", "true") or "true").strip().lower()
    if enabled not in {"1", "true", "yes", "on"} or db is None:
        return list(hits)

    import models

    parent_ids: List[int] = []
    for h in hits:
        meta = h.get("metadata") or {}
        pid = meta.get("parent_chunk_id")
        if pid is not None:
            try:
                pid_int = int(pid)
                if pid_int not in parent_ids:
                    parent_ids.append(pid_int)
            except (TypeError, ValueError):
                pass

    parent_map: Dict[int, Any] = {}
    if parent_ids:
        q = (
            db.query(models.DocumentChunk)
            .join(models.Document, models.DocumentChunk.document_id == models.Document.id)
            .filter(
                models.DocumentChunk.id.in_(parent_ids),
                models.Document.status == "Completed",
                models.Document.is_deleted.is_(False),
            )
        )
        if tenant_id is not None:
            q = q.filter(models.Document.tenant_id == tenant_id)
        rows = q.all()
        parent_map = {int(r.id): r for r in rows}

    seen_parent_ids: set[int] = set()
    expanded: List[Dict[str, Any]] = []
    remaining_budget = max(1, int(max_tokens))
    for h in hits:
        if remaining_budget <= 0:
            break
        meta = dict(h.get("metadata") or {})
        pid_raw = meta.get("parent_chunk_id")
        pid_int: Optional[int] = None
        if pid_raw is not None:
            try:
                pid_int = int(pid_raw)
            except (TypeError, ValueError):
                pid_int = None

        if pid_int is not None and pid_int in parent_map:
            if pid_int in seen_parent_ids:
                continue
            seen_parent_ids.add(pid_int)
            parent_row = parent_map[pid_int]
            content = _truncate_words(str(parent_row.content or ""), max_tokens=remaining_budget)
            meta["expanded_from_parent_id"] = pid_int
            merged = dict(h)
            merged["content"] = content
            merged["metadata"] = meta
            expanded.append(merged)
            remaining_budget -= len(content.split())
        else:
            content = _truncate_words(str(h.get("content") or ""), max_tokens=remaining_budget)
            merged = dict(h)
            merged["content"] = content
            merged["metadata"] = meta
            expanded.append(merged)
            remaining_budget -= len(content.split())

    return expanded


_ANAPHORA_RE = re.compile(
    r"(?:\b(?:it|its|they|them|their|theirs|this|these|those|former|latter)\b"
    r"|\bthat\s+(?:policy|tier|tiers|doc|document|plan|schedule|agreement|clause|rule|table|one|report|notice|playbook|sop)\b"
    r"|\bthe\s+(?:same|above|previous)\b)",
    re.IGNORECASE,
)
_ELLIPTICAL_PREFIX_RE = re.compile(
    r"^\s*(what about|how about|and for|and what|what if|what else)\b",
    re.IGNORECASE,
)
_STOPWORDS = {
    "what", "is", "are", "the", "a", "an", "of", "for", "in", "on", "to", "and",
    "or", "about", "with", "from", "by", "as", "at", "summarize", "tell", "me",
    "explain", "show", "give", "does", "do", "did", "can", "could", "would",
    "should", "how", "when", "where", "which", "who", "its", "it", "they",
    "them", "their", "this", "that", "these", "those", "active", "topic",
    "structured", "analysis", "context", "source", "mode", "rag", "sql",
    "hybrid", "none", "entity",
}


def needs_query_rewrite(query: str) -> bool:
    """Return True when a query contains anaphoric or elliptical follow-up cues."""
    text = (query or "").strip()
    if not text:
        return False
    if _ANAPHORA_RE.search(text):
        return True
    if _ELLIPTICAL_PREFIX_RE.search(text):
        return True
    return False


def _clean_structured_context_for_rewrite(structured_context_text: str) -> str:
    if not structured_context_text:
        return ""
    lines = []
    for raw_line in structured_context_text.splitlines():
        line = raw_line.strip()
        if not line or (line.startswith("[") and line.endswith("]")):
            continue
        line = re.sub(r"^-\s*[^:]+:\s*", "", line)
        line = re.sub(r"^Active topic:\s*", "", line, flags=re.IGNORECASE)
        if line:
            lines.append(line)
    return " ".join(lines)


def _deterministic_query_rewrite(
    query: str,
    structured_context_text: str,
    recent_turns: List[Dict[str, str]],
) -> str:
    context_sources: List[str] = []
    for turn in reversed(recent_turns[-4:]):
        if (turn.get("role") or "").lower() == "user" and turn.get("content"):
            context_sources.append(turn["content"])
            break
    cleaned_ctx = _clean_structured_context_for_rewrite(structured_context_text)
    if cleaned_ctx:
        context_sources.append(cleaned_ctx)

    keywords: List[str] = []
    seen = set()
    query_lower = {w.lower() for w in re.findall(r"[A-Za-z0-9_]+", query)}
    for src in context_sources:
        for tok in re.findall(r"[A-Za-z0-9_\-\.]+", src):
            low = tok.lower()
            if len(low) < 2 or low in _STOPWORDS or low in query_lower or low in seen:
                continue
            seen.add(low)
            keywords.append(tok)
            if len(keywords) >= 8:
                break
        if len(keywords) >= 8:
            break

    if not keywords:
        return query
    return f"{query.strip()} ({' '.join(keywords)})"


def rewrite_rag_query(
    query: str,
    structured_context_text: str = "",
    recent_turns: Optional[List[Dict[str, str]]] = None,
    tenant_id: Optional[int] = None,
    use_llm: bool = True,
) -> Tuple[str, bool]:
    """Option A Gated Hybrid: rewrite only anaphoric/elliptical queries with prior context."""
    turns = [t for t in (recent_turns or []) if (t.get("content") or "").strip()]
    has_context = bool((structured_context_text or "").strip() or turns)
    if not has_context or not needs_query_rewrite(query):
        return query, False

    if use_llm:
        try:
            from services.llm_generation_service import llm_gateway

            turn_lines = "\n".join(
                f"{t.get('role', 'user')}: {t.get('content', '').strip()[:300]}"
                for t in turns[-4:]
            )
            prompt = (
                "Rewrite the follow-up search query into a single standalone search query "
                "by resolving pronouns/references from the conversation context. "
                "Return ONLY the rewritten query text, nothing else.\n\n"
                f"Structured Context: {structured_context_text or 'None'}\n"
                f"Recent Conversation:\n{turn_lines or 'None'}\n\n"
                f"Follow-up Query: {query}\n"
                "Standalone Query:"
            )
            rewritten = llm_gateway.generate_sync(
                prompt=prompt,
                tenant_id=tenant_id,
                purpose="rag_query_rewrite",
                deadline=time.monotonic() + 3.0,
            )
            if (
                rewritten
                and isinstance(rewritten, str)
                and not rewritten.startswith("Sorry, all AI providers")
                and len(rewritten.strip()) >= 3
            ):
                return rewritten.strip().splitlines()[0].strip(), True
        except Exception:
            pass

    det = _deterministic_query_rewrite(query, structured_context_text or "", turns)
    return det, det != query


_VS_SPLIT_RE = re.compile(
    r"^(?P<prefix>.*?)\s+(?:vs\.?|versus)\s+(?P<right>.+?)(?:\?|$)",
    re.IGNORECASE,
)
_COMPARE_AND_RE = re.compile(
    r"(?:compare|difference\s+between|contrast)\s+(?P<left>.+?)\s+(?:and|with)\s+(?P<right>.+?)(?:\?|$)",
    re.IGNORECASE,
)
_METRIC_SPLIT_RE = re.compile(
    r"^(?P<metric>.+?\b(?:for|between|of|in|on)\b)\s+(?P<left>.+)$",
    re.IGNORECASE,
)


def decompose_comparison_query(query: str, max_subqueries: int = 3) -> List[str]:
    """Split multi-document comparison queries into balanced per-entity sub-queries."""
    text = (query or "").strip()
    if not text:
        return [query]

    shared_prefix = ""
    left = ""
    right = ""

    vs_match = _VS_SPLIT_RE.search(text)
    if vs_match:
        raw_left = vs_match.group("prefix").strip()
        right = vs_match.group("right").strip(" .,:;\"'")
        # Strip leading comparison verb if present, or preserve shared metric prefix
        metric_match = _METRIC_SPLIT_RE.match(raw_left)
        if metric_match:
            shared_prefix = metric_match.group("metric").strip()
            left = metric_match.group("left").strip(" .,:;\"'")
        else:
            left = re.sub(
                r"^(?:compare|contrast|what\s+is\s+the\s+difference\s+between|difference\s+between)\s+",
                "",
                raw_left,
                flags=re.IGNORECASE,
            ).strip(" .,:;\"'")
    else:
        and_match = _COMPARE_AND_RE.search(text)
        if not and_match:
            return [query]
        shared_prefix = text[: and_match.start()].strip()
        left = and_match.group("left").strip(" .,:;\"'")
        right = and_match.group("right").strip(" .,:;\"'")
        if not shared_prefix:
            metric_match = _METRIC_SPLIT_RE.match(left)
            if metric_match:
                shared_prefix = metric_match.group("metric").strip()
                left = metric_match.group("left").strip(" .,:;\"'")

    if not left or not right or left.lower() == right.lower():
        return [query]

    shared_suffix = ""
    if not shared_prefix:
        suffix_match = re.match(r"^(?P<ent>.+?)\s+(?:for|on|in|of)\s+(?P<suffix>.+)$", right, re.IGNORECASE)
        if suffix_match:
            right = suffix_match.group("ent").strip(" .,:;\"'")
            shared_suffix = suffix_match.group("suffix").strip(" .,:;\"'")

    entities = [left, right][: max(2, int(max_subqueries))]
    if shared_prefix:
        return [f"{shared_prefix} {ent}".strip() for ent in entities]
    if shared_suffix:
        return [f"{ent} {shared_suffix}".strip() for ent in entities]
    return entities


def fuse_multi_query_results(
    per_query_results: List[List[Dict[str, Any]]],
    k: int = 60,
    top_k: int = 10,
) -> List[Dict[str, Any]]:
    """Generalized N-way Reciprocal Rank Fusion across multiple sub-query result lists."""
    rrf_scores: Dict[str, float] = {}
    doc_map: Dict[str, Dict[str, Any]] = {}

    for result_list in per_query_results:
        for rank, doc in enumerate(result_list or [], 1):
            doc_key = _chunk_key(doc)
            if doc_key not in doc_map:
                doc_map[doc_key] = doc
            rrf_scores[doc_key] = rrf_scores.get(doc_key, 0.0) + (1.0 / (k + rank))

    sorted_docs = sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)
    fused: List[Dict[str, Any]] = []
    for doc_key, score in sorted_docs[:top_k]:
        res = doc_map[doc_key].copy()
        res["score"] = float(score)
        fused.append(res)
    return fused

