from typing import List, Dict, Any, Optional, Tuple
import hashlib
import os
import re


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

def get_cross_encoder():
    global _cached_cross_encoder
    if _cached_cross_encoder is None:
        from sentence_transformers import CrossEncoder
        _cached_cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
    return _cached_cross_encoder

def get_rag_rerank_min_score() -> float:
    raw = (os.getenv("RAG_RERANK_MIN_SCORE", "-4.0") or "-4.0").strip()
    try:
        return float(raw)
    except ValueError:
        return -4.0


def cross_encoder_rerank(
    query: str,
    candidates: list,
    top_k: int = 5,
    min_score: Optional[float] = None,
) -> list:
    if not candidates:
        return []
    model = get_cross_encoder()
    pairs = [(query, c["content"]) for c in candidates]
    scores = model.predict(pairs)
    for i, c in enumerate(candidates):
        c["rerank_score"] = float(scores[i])
    sorted_candidates = sorted(candidates, key=lambda x: x["rerank_score"], reverse=True)
    if min_score is not None:
        sorted_candidates = [c for c in sorted_candidates if c["rerank_score"] >= min_score]
    return sorted_candidates[:top_k]


_ANAPHORA_RE = re.compile(
    r"\b(it|its|they|them|their|theirs|this|that|these|those|former|latter|same|above|previous)\b",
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


def _deterministic_query_rewrite(
    query: str,
    structured_context_text: str,
    recent_turns: List[Dict[str, str]],
) -> str:
    context_sources: List[str] = []
    if structured_context_text:
        context_sources.append(structured_context_text)
    for turn in reversed(recent_turns[-4:]):
        if (turn.get("role") or "").lower() == "user" and turn.get("content"):
            context_sources.append(turn["content"])
            break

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


_COMPARISON_RE = re.compile(
    r"(?:compare|difference\s+between|contrast)\s+(.+?)\s+(?:vs\.?|versus|and|with)\s+(.+?)(?:\?|$)",
    re.IGNORECASE,
)
_VS_RE = re.compile(
    r"^\s*(?:what\s+is\s+the\s+difference\s+between\s+)?(.+?)\s+(?:vs\.?|versus)\s+(.+?)(?:\?|$)",
    re.IGNORECASE,
)


def decompose_comparison_query(query: str, max_subqueries: int = 3) -> List[str]:
    """Split multi-document comparison queries into balanced per-entity sub-queries."""
    text = (query or "").strip()
    if not text:
        return [query]

    match = _COMPARISON_RE.search(text) or _VS_RE.search(text)
    if not match:
        return [query]

    prefix = text[: match.start()].strip()
    left = match.group(1).strip(" .,:;\"'")
    right = match.group(2).strip(" .,:;\"'")
    if not left or not right or left.lower() == right.lower():
        return [query]

    entities = [left, right][: max(2, int(max_subqueries))]
    if prefix and len(prefix.split()) <= 6:
        return [f"{prefix} {ent}".strip() for ent in entities]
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

