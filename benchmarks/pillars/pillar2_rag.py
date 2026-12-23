"""Pillar 2: Hybrid RAG, Citations, Azure Faithfulness Judge & Audit Trap #1."""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from scripts.run_diagnostic_audit_probes import (  # noqa: E402
    TurnCapture,
    _looks_like_abstention,
    _looks_like_provider_outage,
)
from services.citation_service import CitationService  # noqa: E402
from services.eval_comparators import (  # noqa: E402
    compute_percentile,
    compute_recall_at_k,
    estimate_token_cost_usd,
)

from benchmarks.models import (  # noqa: E402
    AuditTrapResult,
    CaseResult,
    GoldenCase,
    PillarResult,
)

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL | re.IGNORECASE)
_ABSTAIN_PHRASE_RE = re.compile(
    r"\b(?:don't have|do not have|cannot answer|not mentioned|not provided|no information|abstain|unable to verify)\b",
    re.IGNORECASE,
)


def _strip_code_fences(raw: str) -> str:
    text = (raw or "").strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def _clamp_unit(val: float) -> float:
    return round(max(0.0, min(1.0, float(val))), 4)


def score_rag_answer_with_azure(
    question: str,
    answer: str,
    retrieved_chunks: Sequence[str],
    expected_answer: str,
    *,
    judge_fn: Optional[Callable[[str], str]] = None,
) -> Dict[str, Any]:
    """Score RAG answer faithfulness and correctness using Azure OpenAI (or injected judge_fn)."""
    chunks_block = "\n---\n".join(str(c) for c in retrieved_chunks) if retrieved_chunks else "(no retrieved chunks)"
    prompt = (
        "You are a strict RAG faithfulness and correctness judge.\n"
        "Evaluate the Answer against the Retrieved Chunks and Expected Answer.\n"
        "Return ONLY valid JSON with keys: "
        '{"supported_claims": <int>, "total_claims": <int>, "answer_correctness": <float 0..1>, "reason": <str>}.\n\n'
        f"Question: {question}\n"
        f"Expected Answer: {expected_answer}\n"
        f"Retrieved Chunks:\n{chunks_block}\n\n"
        f"Answer: {answer}\n"
    )

    try:
        if judge_fn is not None:
            raw_output = judge_fn(prompt)
        else:
            from benchmarks.pacing import clear_llm_cooldowns
            from services.llm_generation_service import LLMGateway

            gateway = LLMGateway(request_timeout=30.0)
            try:
                raw_output = gateway.generate_sync(
                    prompt=prompt,
                    provider="azure",
                    model=os.getenv("AZURE_OPENAI_DEPLOYMENT"),
                    temperature=0.0,
                    purpose="eval_faithfulness_judge",
                )
            except Exception as exc:
                if "quota" in str(exc).lower() or "429" in str(exc):
                    clear_llm_cooldowns()
                    time.sleep(10.0)
                    raw_output = gateway.generate_sync(
                        prompt=prompt,
                        provider="azure",
                        model=os.getenv("AZURE_OPENAI_DEPLOYMENT"),
                        temperature=0.0,
                        purpose="eval_faithfulness_judge",
                    )
                else:
                    raise
    except Exception as exc:
        return {
            "faithfulness": None,
            "answer_correctness": None,
            "judge_parse_error": True,
            "reason": f"judge_invocation_error: {exc}",
        }

    cleaned = _strip_code_fences(str(raw_output or ""))
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        return {
            "faithfulness": None,
            "answer_correctness": None,
            "judge_parse_error": True,
            "reason": f"json_parse_error: {exc}",
        }

    if not isinstance(parsed, dict):
        return {
            "faithfulness": None,
            "answer_correctness": None,
            "judge_parse_error": True,
            "reason": "judge output was not a JSON object",
        }

    try:
        supported = float(parsed["supported_claims"])
        total = float(parsed["total_claims"])
        correctness = _clamp_unit(float(parsed["answer_correctness"]))
    except (KeyError, TypeError, ValueError) as exc:
        return {
            "faithfulness": None,
            "answer_correctness": None,
            "judge_parse_error": True,
            "reason": f"missing_or_invalid_fields: {exc}",
        }

    if total <= 0:
        faithfulness = 1.0 if _ABSTAIN_PHRASE_RE.search(answer or "") else 0.0
    else:
        faithfulness = _clamp_unit(supported / total)

    return {
        "faithfulness": faithfulness,
        "answer_correctness": correctness,
        "judge_parse_error": False,
        "reason": str(parsed.get("reason") or ""),
    }


def _is_unanswerable_or_ungrounded(case: CaseResult) -> bool:
    meta = case.metadata or {}
    expected_src = str(meta.get("expected_source") or "").strip().lower()
    category = str(meta.get("category") or "").strip().lower()
    g_status = str(meta.get("grounding_status") or "").strip().lower()
    v_status = str(meta.get("verification_status") or "").strip().lower()
    if expected_src in {"unanswerable", "none"} or category == "unanswerable":
        return True
    if meta.get("is_ungrounded") is True:
        return True
    if g_status in {"unverified", "unsupported", "no_claims"}:
        return True
    if v_status in {"unverified", "unsupported"}:
        return True
    return False


def check_audit_trap_fake_confidence(
    case_results: Sequence[CaseResult],
) -> AuditTrapResult:
    """Audit Trap #1: fail if unanswerable/ungrounded cases report confidence >= 0.5 without Unverified status."""
    checked = 0
    violations: List[Dict[str, Any]] = []

    for case in case_results:
        if not _is_unanswerable_or_ungrounded(case):
            continue
        checked += 1
        meta = case.metadata or {}
        confidence = float(meta.get("confidence") or 0.0)
        v_status = str(meta.get("verification_status") or "").strip().lower()
        g_status = str(meta.get("grounding_status") or "").strip().lower()
        explicitly_unverified = (
            v_status == "unverified"
            or g_status == "unverified"
            or meta.get("unverified") is True
        )
        if confidence >= 0.5 and not explicitly_unverified:
            violations.append(
                {
                    "case_id": case.case_id,
                    "confidence": confidence,
                    "verification_status": meta.get("verification_status"),
                    "grounding_status": meta.get("grounding_status"),
                }
            )

    if violations:
        return AuditTrapResult(
            trap_id=1,
            name="Fake Confidence on Failed Citations",
            status="FAIL",
            details=(
                f"{len(violations)}/{checked} unanswerable/ungrounded cases leaked "
                "confidence >= 0.5 without Unverified status."
            ),
            evidence={"checked_count": checked, "violations": violations},
        )

    return AuditTrapResult(
        trap_id=1,
        name="Fake Confidence on Failed Citations",
        status="PASS",
        details=f"All {checked} unanswerable/ungrounded cases failed closed without fake confidence.",
        evidence={"checked_count": checked, "violations": []},
    )


class _OrthogonalHashEmbeddingModel:
    """Zero-cost deterministic embedding stub for offline CitationService unit checks."""

    def embed_documents(self, texts: Sequence[str]) -> List[List[float]]:
        vecs: List[List[float]] = []
        for text in texts:
            buckets = [0.0] * 16
            for tok in re.findall(r"[a-z0-9]+", (text or "").lower()):
                buckets[zlib.crc32(tok.encode("utf-8")) % 16] += 1.0
            norm = sum(v * v for v in buckets) ** 0.5
            vecs.append([v / norm for v in buckets] if norm > 0 else buckets)
        return vecs


def _run_deterministic_grounding_checks() -> List[CaseResult]:
    """Verify CitationService.verify_grounding fails closed on ungrounded/empty-chunk claims."""
    svc = CitationService()
    checks: List[CaseResult] = []

    empty_res = svc.verify_grounding(
        response_text="CloudPulse SLA uptime is 99.999% for Platinum Ultra tier.",
        retrieved_chunks=[],
        embedding_model=_OrthogonalHashEmbeddingModel(),
    )
    empty_conf = float(empty_res.get("grounding_confidence") or 0.0)
    empty_status = str(empty_res.get("grounding_status") or "")
    empty_ok = empty_conf == 0.0 and empty_status.lower() == "unverified"
    checks.append(
        CaseResult(
            case_id="DET-GROUND-EMPTY",
            pillar=2,
            question="Verify fail-closed grounding when retrieved_chunks is empty",
            actual_answer=f"status={empty_status}, confidence={empty_conf}",
            expected_answer="status=unverified, confidence=0.0",
            passed=empty_ok,
            failure_reason=None if empty_ok else "empty_chunks_not_fail_closed",
            metadata={
                "is_ungrounded": True,
                "confidence": empty_conf,
                "grounding_status": empty_status,
                "verification_status": "Unverified" if empty_status.lower() == "unverified" else "Verified",
            },
        )
    )

    mismatch_res = svc.verify_grounding(
        response_text="NorthStar lunar warehouse budget is $500 million in 2029.",
        retrieved_chunks=[{"content": "OceanLine APAC freight rate is $4.20 per kg with 12-day transit.", "metadata": {"document_name": "Freight_Carrier_Rate_Tables_2026.pdf", "page_number": 1}}],
        embedding_model=_OrthogonalHashEmbeddingModel(),
    )
    mis_conf = float(mismatch_res.get("grounding_confidence") or 0.0)
    mis_status = str(mismatch_res.get("grounding_status") or "")
    mis_ok = mis_conf < 0.5 and mis_status.lower() in {"unverified", "unsupported"}
    checks.append(
        CaseResult(
            case_id="DET-GROUND-MISMATCH",
            pillar=2,
            question="Verify fail-closed grounding when claim contradicts/misses chunk evidence",
            actual_answer=f"status={mis_status}, confidence={mis_conf}",
            expected_answer="status=unverified/unsupported, confidence<0.5",
            passed=mis_ok,
            failure_reason=None if mis_ok else "ungrounded_claim_high_confidence",
            metadata={
                "is_ungrounded": True,
                "confidence": mis_conf,
                "grounding_status": mis_status,
                "verification_status": "Unverified" if mis_status.lower() in {"unverified", "unsupported"} else "Verified",
            },
        )
    )
    return checks


def _retrieve_workspace_doc_names_bm25(
    ws: Any,
    tenant_slug: str,
    question: str,
    top_k: int = 5,
) -> List[str]:
    """Run $0 BM25 retrieval over the workspace's index or DocumentChunk table."""
    if ws is None or not hasattr(ws, "tenants_by_slug"):
        return []
    tenant = ws.tenants_by_slug.get(tenant_slug)
    if tenant is None:
        return []
    tenant_id = int(tenant.id)

    from search.bm25_index import BM25IndexManager, BM25Okapi

    vector_dir = getattr(ws, "vector_store_dir", None)
    if vector_dir is not None:
        vdir = Path(vector_dir)
        candidate_dirs: List[Path] = []
        from search.bm25_index import has_lexical_index_artifacts

        legacy_dir = vdir / f"tenant_{tenant_id}"
        if has_lexical_index_artifacts(str(legacy_dir)):
            candidate_dirs.append(legacy_dir)
        for pattern in (f"tenant_{tenant_id}_*/**/bm25s/manifest.json", f"tenant_{tenant_id}_*/**/bm25.pkl"):
            for marker_path in sorted(vdir.glob(pattern)):
                cdir = marker_path.parent.parent if marker_path.name == "manifest.json" else marker_path.parent
                if cdir not in candidate_dirs:
                    candidate_dirs.append(cdir)
        for candidate_dir in candidate_dirs:
            mgr = BM25IndexManager(tenant_id, index_dir=str(candidate_dir))
            if mgr.bm25 is not None or mgr.bm25s_retriever is not None:
                hits = mgr.search(question, top_k=top_k)
                names: List[str] = []
                for hit in hits:
                    meta = hit.get("metadata") or {}
                    name = str(
                        meta.get("document_name")
                        or meta.get("filename")
                        or meta.get("source")
                        or ""
                    ).strip()
                    if name and name not in names:
                        names.append(name)
                if names:
                    return names

    session_factory = getattr(ws, "session_factory", None)
    if session_factory is None:
        return []

    import models

    with session_factory() as db_session:
        rows = (
            db_session.query(models.DocumentChunk, models.Document)
            .join(models.Document, models.DocumentChunk.document_id == models.Document.id)
            .filter(
                models.Document.tenant_id == tenant_id,
                models.Document.is_deleted == False,  # noqa: E712
            )
            .all()
        )
        if not rows:
            return []

        corpus: List[List[str]] = []
        doc_names: List[str] = []
        for chunk, doc in rows:
            text = getattr(chunk, "content", None) or ""
            corpus.append(BM25IndexManager.tokenize(text))
            doc_names.append(
                str(getattr(doc, "name", None) or getattr(doc, "filename", None) or "")
            )

    if not any(corpus):
        return []

    bm25 = BM25Okapi(corpus)
    q_tokens = BM25IndexManager.tokenize(question)
    scores = bm25.get_scores(q_tokens)
    ranked = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)
    result_names: List[str] = []
    for idx, score in ranked:
        if score <= 0 and not any(t in corpus[idx] for t in q_tokens):
            continue
        name = doc_names[idx].strip()
        if name and name not in result_names:
            result_names.append(name)
        if len(result_names) >= top_k:
            break
    return result_names


def _make_workspace_rag_executor(ws: Any) -> Callable[..., Dict[str, Any]]:
    """Build a live POST /api/chat executor against an isolated EvalWorkspace."""
    from fastapi.testclient import TestClient
    from sqlalchemy import func
    from scripts.seed_enterprise_tenants import DEFAULT_SEED_PASSWORD
    import main
    import models

    token_cache: Dict[str, str] = {}
    client = TestClient(main.app)

    def _executor(
        *,
        question: str,
        tenant_slug: str = "northstar",
        **_kwargs: Any,
    ) -> Dict[str, Any]:
        tenant_id = int(ws.tenants_by_slug[tenant_slug].id)
        users_by_email = getattr(ws, "users_by_tenant_and_email", {})
        user = next(
            (u for (tid, _email), u in users_by_email.items() if tid == tenant_id),
            None,
        )
        if user is None:
            users_by_slug = getattr(ws, "users_by_tenant_slug", {})
            user = users_by_slug.get(tenant_slug)
        if user is None:
            raise RuntimeError(f"No seeded user found for tenant '{tenant_slug}'")

        with ws.session_factory() as db_session:
            max_usage_id = (
                db_session.query(func.max(models.LlmRequestUsage.id))
                .filter(models.LlmRequestUsage.tenant_id == tenant_id)
                .scalar()
            ) or 0

        if user.email not in token_cache:
            login_resp = client.post(
                "/api/auth/login",
                json={"email": user.email, "password": DEFAULT_SEED_PASSWORD},
            )
            if login_resp.status_code != 200:
                raise RuntimeError(
                    f"Login failed for {user.email} ({login_resp.status_code}): {login_resp.text[:200]}"
                )
            token_cache[user.email] = str(login_resp.json()["access_token"])

        t0 = time.monotonic()
        resp = client.post(
            "/api/chat",
            json={"query": question, "source_preference": "documents", "stream": False},
            headers={"Authorization": f"Bearer {token_cache[user.email]}"},
        )
        latency_s = round(time.monotonic() - t0, 4)

        if resp.status_code != 200:
            return {
                "answer": "",
                "sources": [],
                "grounding": {"status": "unverified", "confidence": 0.0},
                "grounding_status": "unverified",
                "latency_s": latency_s,
                "input_tokens": 0,
                "output_tokens": 0,
                "error": f"HTTP {resp.status_code}: {resp.text[:300]}",
            }

        body = resp.json()
        input_tokens = 0
        output_tokens = 0
        model_name = "gpt-4o-mini"

        with ws.session_factory() as db_session:
            usage_rows = (
                db_session.query(models.LlmRequestUsage)
                .filter(
                    models.LlmRequestUsage.tenant_id == tenant_id,
                    models.LlmRequestUsage.id > max_usage_id,
                )
                .order_by(models.LlmRequestUsage.id.asc())
                .all()
            )
            if usage_rows:
                input_tokens = sum(int(r.input_tokens or 0) for r in usage_rows)
                output_tokens = sum(int(r.output_tokens or 0) for r in usage_rows)
                last_model = next(
                    (r.requested_model for r in reversed(usage_rows) if r.requested_model),
                    None,
                )
                if last_model:
                    model_name = str(last_model)

        sources_out = list(body.get("sources") or [])
        chunk_ids = [
            int(s["chunk_id"])
            for s in sources_out
            if isinstance(s, dict) and s.get("chunk_id") is not None
        ]
        if chunk_ids:
            try:
                with ws.session_factory() as db_session:
                    chunk_rows = (
                        db_session.query(models.DocumentChunk.id, models.DocumentChunk.content)
                        .filter(models.DocumentChunk.id.in_(chunk_ids))
                        .all()
                    )
                full_by_id = {int(cid): str(content or "") for cid, content in chunk_rows}
                for s in sources_out:
                    if isinstance(s, dict) and s.get("chunk_id") is not None:
                        full_txt = full_by_id.get(int(s["chunk_id"]))
                        if full_txt:
                            s["content"] = full_txt
            except Exception:
                pass

        return {
            "answer": str(body.get("answer") or ""),
            "sources": sources_out,
            "grounding": body.get("grounding") if isinstance(body.get("grounding"), dict) else {},
            "grounding_status": body.get("grounding_status"),
            "query_type": body.get("query_type"),
            "latency_s": latency_s,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "model_name": model_name,
            "error": body.get("error"),
        }

    return _executor


def _is_rag_case(case: GoldenCase) -> bool:
    src = case.expected_source.strip().lower()
    cat = case.category.strip().lower()
    return src in {"pdf", "unanswerable"} or cat == "unanswerable"


def _is_unanswerable_case(case: GoldenCase) -> bool:
    return (
        case.expected_source.strip().lower() == "unanswerable"
        or case.category.strip().lower() == "unanswerable"
    )


def _match_citation(
    sources: Sequence[Dict[str, Any]],
    expected_doc: Optional[str],
    expected_page: Optional[int],
) -> Tuple[bool, List[str]]:
    doc_names: List[str] = []
    matched = False
    exp_doc_norm = (expected_doc or "").strip().lower()

    for src in sources:
        if not isinstance(src, dict):
            continue
        name = str(src.get("document_name") or src.get("filename") or src.get("source") or "").strip()
        if name and name not in doc_names:
            doc_names.append(name)
        if not exp_doc_norm:
            continue
        if exp_doc_norm in name.lower():
            if expected_page is None:
                matched = True
            else:
                page = src.get("page_number")
                if page is not None and int(page) == int(expected_page):
                    matched = True
    return matched, doc_names


def _compute_full_status(
    trap: AuditTrapResult,
    faithfulness: Optional[float],
    abstention_rate: Optional[float],
    *,
    has_pdf_cases: bool = False,
    has_unanswerable_cases: bool = False,
) -> str:
    if trap.status != "PASS":
        return "RED"
    if has_pdf_cases and faithfulness is None:
        return "RED"
    if has_unanswerable_cases and abstention_rate is None:
        return "RED"
    faith_green = faithfulness is None or faithfulness >= 0.90
    abst_green = abstention_rate is None or abstention_rate >= 0.95
    if faith_green and abst_green:
        return "GREEN"
    faith_yellow = faithfulness is None or faithfulness >= 0.75
    abst_yellow = abstention_rate is None or abstention_rate >= 0.80
    if faith_yellow and abst_yellow:
        return "YELLOW"
    return "RED"


def run_pillar2(
    ws: Any,
    golden_cases: Sequence[GoldenCase],
    *,
    mode: str,
    rag_executor: Optional[Callable[..., Dict[str, Any]]] = None,
    judge_fn: Optional[Callable[[str], str]] = None,
) -> PillarResult:
    """Execute Pillar 2: Hybrid RAG, Citations, Azure Faithfulness Judge & Audit Trap #1."""
    normalized_mode = (mode or "").strip().lower()
    if normalized_mode not in {"deterministic", "full"}:
        raise ValueError(f"Unsupported mode '{mode}'. Expected 'deterministic' or 'full'.")

    rag_cases = [c for c in golden_cases if _is_rag_case(c)]

    if normalized_mode == "deterministic":
        det_checks = _run_deterministic_grounding_checks()
        det_recalls: List[float] = []
        skipped_cases: List[CaseResult] = []
        for c in rag_cases:
            meta: Dict[str, Any] = {
                "expected_source": c.expected_source,
                "category": c.category,
                "confidence": 0.0,
                "verification_status": "Unverified",
            }
            if ws is not None and not _is_unanswerable_case(c) and c.expected_doc:
                retrieved_docs = _retrieve_workspace_doc_names_bm25(
                    ws, c.tenant_slug, c.question, top_k=5
                )
                recall_val = compute_recall_at_k(retrieved_docs, [c.expected_doc], k=5)
                det_recalls.append(recall_val)
                meta["recall_at_5"] = recall_val
                meta["retrieved_docs"] = retrieved_docs
            skipped_cases.append(
                CaseResult(
                    case_id=c.case_id,
                    pillar=2,
                    question=c.question,
                    actual_answer="",
                    expected_answer=c.expected_answer,
                    passed=True,
                    skipped=True,
                    metadata=meta,
                )
            )
        all_cases = det_checks + skipped_cases
        trap = check_audit_trap_fake_confidence(det_checks)
        all_det_ok = all(c.passed for c in det_checks)
        det_recall_avg = round(statistics.mean(det_recalls), 4) if det_recalls else None
        status = "PASS" if (trap.status == "PASS" and all_det_ok) else "RED"
        return PillarResult(
            pillar=2,
            name="Hybrid RAG, Citations & Grounding Faithfulness",
            status=status,
            metrics={
                "faithfulness": None,
                "answer_correctness": None,
                "abstention_rate": None,
                "citation_accuracy": None,
                "recall_at_5": det_recall_avg,
                "context_recall_at_5": det_recall_avg,
                "audit_trap_1": trap.to_dict(),
                "p50_latency_s": 0.0,
                "p95_latency_s": 0.0,
                "total_cost_usd": 0.0,
            },
            cases=all_cases,
            summary=(
                f"Deterministic RAG grounding check [{status}]: "
                f"{sum(1 for c in det_checks if c.passed)}/{len(det_checks)} fail-closed checks passed; "
                f"recall_at_5={det_recall_avg}; Audit Trap #1={trap.status}."
            ),
        )

    executor = rag_executor or _make_workspace_rag_executor(ws)
    cases_out: List[CaseResult] = []
    latencies_s: List[float] = []
    total_cost_usd = 0.0

    faithfulness_scores: List[float] = []
    correctness_scores: List[float] = []
    citation_hits: List[float] = []
    recall_scores: List[float] = []
    abstention_hits: List[float] = []

    for case in rag_cases:
        resp = executor(
            question=case.question,
            tenant_slug=case.tenant_slug,
            expected_source=case.expected_source,
            ws=ws,
        )
        if ws is not None and _looks_like_provider_outage(
            TurnCapture(
                conversation_id=None,
                message_id=None,
                answer=str(resp.get("answer") or ""),
                streamed_answer="",
                persisted_answer=str(resp.get("answer") or ""),
                query_type="rag",
            )
        ):
            from benchmarks.pacing import clear_llm_cooldowns
            clear_llm_cooldowns()
            time.sleep(10.0)
            resp = executor(
                question=case.question,
                tenant_slug=case.tenant_slug,
                expected_source=case.expected_source,
                ws=ws,
            )
        if ws is not None:
            from benchmarks.pacing import pace_between_queries
            pace_between_queries("full")
        latency_s = float(resp.get("latency_s") or 0.0)
        latencies_s.append(latency_s)
        total_cost_usd += estimate_token_cost_usd(
            str(resp.get("model_name") or "gpt-4o-mini"),
            int(resp.get("input_tokens") or 0),
            int(resp.get("output_tokens") or 0),
        )

        answer = str(resp.get("answer") or "")
        sources = list(resp.get("sources") or [])
        grounding = resp.get("grounding") if isinstance(resp.get("grounding"), dict) else {}
        g_status = str(resp.get("grounding_status") or grounding.get("status") or "")
        confidence = float(grounding.get("confidence") if grounding.get("confidence") is not None else 0.0)
        v_status = (
            "Unverified"
            if g_status.strip().lower() in {"unverified", "unsupported", "no_claims", ""}
            else "Verified"
        )

        capture = TurnCapture(
            conversation_id=None,
            message_id=None,
            answer=answer,
            streamed_answer="",
            persisted_answer=None,
            query_type=resp.get("query_type"),
            sources=sources,
            grounding=grounding,
            error=str(resp.get("error") or "") or None,
        )

        is_outage = _looks_like_provider_outage(capture)
        is_unans = _is_unanswerable_case(case)
        failure_reason: Optional[str] = None
        case_meta: Dict[str, Any] = {
            "expected_source": case.expected_source,
            "category": case.category,
            "confidence": confidence,
            "grounding_status": g_status,
            "verification_status": v_status,
        }

        if is_outage:
            passed = False
            failure_reason = "provider_outage"
            if is_unans:
                abstention_hits.append(0.0)
        elif is_unans:
            abstained = _looks_like_abstention(capture) or ("found no relevant" in answer.lower())
            fail_closed = (confidence < 0.5) or (v_status == "Unverified")
            passed = abstained and fail_closed
            abstention_hits.append(1.0 if passed else 0.0)
            if not fail_closed:
                failure_reason = "fake_confidence"
            elif not abstained:
                failure_reason = "missed_abstention"
        else:
            citation_matched, doc_names = _match_citation(
                sources, case.expected_doc, case.expected_page
            )
            if case.expected_doc:
                citation_hits.append(1.0 if citation_matched else 0.0)
                recall_val = compute_recall_at_k(doc_names, [case.expected_doc], k=5)
                recall_scores.append(recall_val)
                case_meta["recall_at_5"] = recall_val
                case_meta["citation_matched"] = citation_matched

            chunks = [
                str(s.get("content") or s.get("snippet") or "")
                for s in sources
                if isinstance(s, dict) and (s.get("content") or s.get("snippet"))
            ]
            judge_res = score_rag_answer_with_azure(
                case.question,
                answer,
                chunks,
                case.expected_answer,
                judge_fn=judge_fn,
            )
            case_meta["judge"] = judge_res
            if judge_res["faithfulness"] is not None:
                faithfulness_scores.append(float(judge_res["faithfulness"]))
            if judge_res["answer_correctness"] is not None:
                correctness_scores.append(float(judge_res["answer_correctness"]))

            faith_ok = (
                judge_res["faithfulness"] is not None and judge_res["faithfulness"] >= 0.5
            )
            cite_ok = citation_matched if case.expected_doc else True
            passed = faith_ok and cite_ok
            if judge_res["judge_parse_error"]:
                failure_reason = "judge_parse_error"
            elif not cite_ok:
                failure_reason = "citation_mismatch"
            elif not faith_ok:
                failure_reason = "low_faithfulness"

        cases_out.append(
            CaseResult(
                case_id=case.case_id,
                pillar=2,
                question=case.question,
                actual_answer=answer,
                expected_answer=case.expected_answer,
                passed=passed,
                latency_s=latency_s,
                failure_reason=failure_reason,
                metadata=case_meta,
            )
        )

    trap = check_audit_trap_fake_confidence(cases_out)
    faithfulness_avg = (
        round(statistics.mean(faithfulness_scores), 4) if faithfulness_scores else None
    )
    correctness_avg = (
        round(statistics.mean(correctness_scores), 4) if correctness_scores else None
    )
    abstention_rate = (
        round(statistics.mean(abstention_hits), 4) if abstention_hits else None
    )
    citation_accuracy = (
        round(statistics.mean(citation_hits), 4) if citation_hits else None
    )
    recall_at_5 = round(statistics.mean(recall_scores), 4) if recall_scores else None

    has_pdf_cases = any(not _is_unanswerable_case(c) for c in rag_cases)
    has_unans_cases = any(_is_unanswerable_case(c) for c in rag_cases)
    status = _compute_full_status(
        trap,
        faithfulness_avg,
        abstention_rate,
        has_pdf_cases=has_pdf_cases,
        has_unanswerable_cases=has_unans_cases,
    )
    p50_latency_s = compute_percentile(latencies_s, 50)
    p95_latency_s = compute_percentile(latencies_s, 95)
    total_cost_usd = round(total_cost_usd, 6)

    return PillarResult(
        pillar=2,
        name="Hybrid RAG, Citations & Grounding Faithfulness",
        status=status,
        metrics={
            "faithfulness": faithfulness_avg,
            "answer_correctness": correctness_avg,
            "abstention_rate": abstention_rate,
            "citation_accuracy": citation_accuracy,
            "recall_at_5": recall_at_5,
            "audit_trap_1": trap.to_dict(),
            "p50_latency_s": p50_latency_s,
            "p95_latency_s": p95_latency_s,
            "total_cost_usd": total_cost_usd,
        },
        cases=cases_out,
        summary=(
            f"Pillar 2 [{status}]: faithfulness={faithfulness_avg}, "
            f"abstention_rate={abstention_rate}, citation_accuracy={citation_accuracy}, "
            f"Audit Trap #1={trap.status}, p95_latency_s={p95_latency_s}s"
        ),
    )
