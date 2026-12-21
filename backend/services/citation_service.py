"""
DataSpeakAI — Verifiable Source Citation & Grounding Engine (NR-2.2 / Tasks NR-2.2-A-T01 to T05)

Extracts atomic claims from synthesized LLM responses and computes semantic
grounding scores against retrieved chunks via cosine similarity (>0.65 threshold).
Enforces deterministic numerical/date checks, negation polarity verification,
and honest unverified states (no positive fallback confidence on embedding errors).
"""

import os
import re
import time
import logging
from typing import List, Dict, Any, Optional, Tuple, Set
import numpy as np

import schemas

logger = logging.getLogger("dataspeak.citation_service")

# Grounding threshold: Claims with cosine similarity >= 0.65 are considered grounded
GROUNDING_SIMILARITY_THRESHOLD = 0.65
# Low confidence boundary: If coverage ratio < 0.80 or confidence < 0.60, a disclaimer is triggered
LOW_CONFIDENCE_THRESHOLD = 0.60

# Negation words indicating opposite polarity
NEGATION_TOKENS = {
    "not", "never", "no", "none", "neither", "nor", "without",
    "hardly", "scarcely", "barely", "failed", "fails", "cannot", "can't",
    "won't", "didn't", "doesn't", "isn't", "aren't", "wasn't", "weren't",
    "unspecified", "undocumented", "unavailable", "unknown",
    "ineligible", "excluded", "prohibited", "exempt", "denied", "rejected",
    "unable", "lacks",
}

# Domain-noun collocations where "denied"/"rejected"/"failed" name a record/category
# (e.g., "denied billed amount", "failed webhook deliveries") rather than negating a claim.
_DOMAIN_STATUS_COLLOCATION_RE = re.compile(
    r"\b(?:denied|rejected)\s+(?:claims?|amount|amounts|billed|requests?|webhooks?|deliveries|count|counts|rate|rates|payments?|transactions?|orders?|codes?)\b"
    r"|\bfailed\s+(?:webhooks?|deliveries|payments?|transactions?|jobs?|requests?|attempts?|logins?|orders?|syncs?)\b"
    r"|(?:^|\|\s*)(?:denied|rejected|failed)(?=\s*(?:\||$))",
    re.IGNORECASE | re.MULTILINE,
)

_ABSTENTION_CLAIM_RE = re.compile(
    r"\b(?:"
    r"does\s+not\s+(?:mention|provide|contain|include|specify|list|cover|state)|"
    r"do\s+not\s+(?:mention|provide|contain|include|specify|list|cover|state)|"
    r"no\s+(?:details|information|data|excerpts?|references?|mention)\s+(?:on|about|for|regarding|to|available|in\s+the)|"
    r"no\s+conclusions?\s+can\s+be\s+drawn|"
    r"cannot\s+(?:answer|be\s+(?:assessed|validated|confirmed|determined|verified))|"
    r"lack\s+of\s+(?:relevant\s+)?data|"
    r"missing\s+[a-z0-9_\s]{0,30}data|"
    r"not\s+(?:mentioned|available|found|present|covered|specified|included|accounted\s+for|required\s+for)\s+(?:in\s+(?:the|your|this)|for\s+(?:any|the)|in\b)|"
    r"not\s+accounted\s+for|"
    r"not\s+required\s+for|"
    r"only\s+(?:covers?|includes?|contains?|pertains?\s+to|focuses?\s+on)"
    r")\b",
    re.IGNORECASE,
)

_IDIOM_NUMBER_RE = re.compile(r"\b(?:24/7|365/24|7/24)\b")
_CITATION_LABEL_RE = re.compile(
    r"\b(?:Document\s+ID|Doc\s+ID|Page|Chunk\s+ID)\s*[:#]?\s*\d+\b",
    re.IGNORECASE,
)

_MONTH_NAME_TO_NUM = {
    "jan": "01", "january": "01",
    "feb": "02", "february": "02",
    "mar": "03", "march": "03",
    "apr": "04", "april": "04",
    "may": "05",
    "jun": "06", "june": "06",
    "jul": "07", "july": "07",
    "aug": "08", "august": "08",
    "sep": "09", "september": "09",
    "oct": "10", "october": "10",
    "nov": "11", "november": "11",
    "dec": "12", "december": "12",
}

_BENIGN_NEGATION_RE = re.compile(
    r"\b(?:"
    r"no\s+region\s+significantly|"
    r"no\s+data\s+gaps|"
    r"failed\s+with\s+http\s+status"
    r")\b",
    re.IGNORECASE,
)

_ZERO_CREDIT_OR_VALUE_RE = re.compile(
    r"\b(?:0(?:\.0+)?%|0(?:\.0+)?\s*(?:usd|dollars?|days?|credits?)|:\s*0(?:\.0+)?%?|\$0(?:\.00)?)\b",
    re.IGNORECASE,
)


def extract_numbers_and_dates(text: str) -> Set[str]:
    """
    Extracts numerical amounts, currency, percentages, quarters, years, and dates.
    Normalizes them for robust substring, token, or equivalent-unit comparison.
    """
    if not text:
        return set()

    text = re.sub(r'(\d)\s+%', r'\1%', text)
    text = re.sub(r'(\d)\s*[–—]\s*(\d)', r'\1-\2', text)
    text = _IDIOM_NUMBER_RE.sub(" ", text)
    text = _CITATION_LABEL_RE.sub(" ", text)
    
    tokens = set()
    # Currency with amounts: $10M, $12.4 million, €50, $313,750, etc.
    currency_matches = re.findall(r'[\$€£]\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:million|billion|thousand|[kKmMbBtT])\b)?', text)
    for m in currency_matches:
        clean_m = re.sub(r'[\s,]+', '', m.lower())
        tokens.add(clean_m)
        num_part = re.sub(r'^[\$€£]', '', clean_m)
        tokens.add(num_part)
        if num_part.endswith('m'):
            tokens.add(num_part[:-1] + 'million')
        elif num_part.endswith('million'):
            tokens.add(num_part[:-7] + 'm')
        elif num_part.endswith('k'):
            tokens.add(num_part[:-1] + 'thousand')
        elif num_part.endswith('thousand'):
            tokens.add(num_part[:-8] + 'k')
        elif num_part.endswith('b'):
            tokens.add(num_part[:-1] + 'billion')
        elif num_part.endswith('billion'):
            tokens.add(num_part[:-7] + 'b')
    
    # Percentages: 40%, 12.5%, 2,700%
    pct_matches = re.findall(r'\b\d+(?:,\d{3})*(?:\.\d+)?%', text)
    for m in pct_matches:
        clean_p = m.replace(',', '').lower()
        tokens.add(clean_p)
        tokens.add(clean_p.rstrip('%'))
    
    # Quarters: Q1 2024, Q4 2023, 2026-Q3, 2026 Q3
    for q_num, yr in re.findall(r'\bq([1-4])[\s\-]*((?:19|20)\d{2})\b', text.lower()):
        tokens.add(f'q{q_num}{yr}')
        tokens.add(f'{yr}-q{q_num}')
        tokens.add(yr)
    for yr, q_num in re.findall(r'\b((?:19|20)\d{2})[\s\-]*q([1-4])\b', text.lower()):
        tokens.add(f'q{q_num}{yr}')
        tokens.add(f'{yr}-q{q_num}')
        tokens.add(yr)

    # ISO year-month: 2026-09 -> also add 2026-09 and year
    for yr, mo in re.findall(r'\b((?:19|20)\d{2})-(0[1-9]|1[0-2])\b', text.lower()):
        tokens.add(f'{yr}-{mo}')
        tokens.add(yr)

    # Standard numbers with decimals or commas (e.g. 10000, 12.4, 250, 313750, and single digits 0-9)
    # Uses lookahead to avoid truncating numbers followed by currency suffix letters
    raw_nums = re.findall(r'\b\d+(?:,\d{3})*(?:\.\d+)?(?=[a-zA-Z]|\b)', text)
    for m in raw_nums:
        clean_num = m.replace(',', '')
        if clean_num:
            tokens.add(clean_num)

    # Written month dates: "September 2021", "September 15, 2021", "Jan 15, 2024"
    month_year_matches = re.findall(
        r'\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember))\b(?:\s+\d{1,2},?)?\s+\b(19\d{2}|20\d{2})\b',
        text.lower()
    )
    for mon, yr in month_year_matches:
        tokens.add(f'{mon} {yr}')
        mo_num = _MONTH_NAME_TO_NUM.get(mon)
        if mo_num:
            tokens.add(f'{yr}-{mo_num}')
        tokens.add(yr)

    # Years: 1990-2099
    year_matches = re.findall(r'\b(?:19|20)\d{2}\b', text)
    for m in year_matches:
        tokens.add(m)
        
    return tokens


def _safe_int_chunk_id(val: Any) -> Optional[int]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def _display_snippet(text: str) -> str:
    """Citation snippet text without leftover [[TABLE_REF_n]] / [[FIGURE_REF_n]] anchors."""
    try:
        from ingestion.semantic_chunker import strip_ref_placeholders

        return re.sub(r"[ 	]{2,}", " ", strip_ref_placeholders(text or "")).strip()
    except Exception:
        return text or ""


def _citation_key(citation: Any) -> Tuple[str, str]:
    get = citation.get if isinstance(citation, dict) else (lambda k, d=None: getattr(citation, k, d))
    doc_id = get("document_id")
    doc = f"id:{doc_id}" if doc_id is not None else f"name:{str(get('document_name') or '').strip().lower()}"
    page = get("page_number")
    return doc, "" if page is None else str(page)


def _dedupe_citations(citations: List[Any]) -> List[Any]:
    """Keep one citation per document (id, else name) and page, preserving order."""
    seen: Set[Tuple[str, str]] = set()
    unique: List[Any] = []
    for citation in citations or []:
        key = _citation_key(citation)
        if key in seen:
            continue
        seen.add(key)
        unique.append(citation)
    return unique


def has_negation(text: str) -> bool:
    """Checks whether the text contains explicit negation tokens (excluding benign phrases and status-noun labels)."""
    cleaned = _BENIGN_NEGATION_RE.sub(" ", text or "")
    cleaned = _DOMAIN_STATUS_COLLOCATION_RE.sub(" ", cleaned)
    words = set(re.findall(r'\b\w+\b', cleaned.lower()))
    return bool(words & NEGATION_TOKENS)


def _token_in_text_word_boundary(token: str, text_lower: str) -> bool:
    """Check whether a numeric/date token appears in text at word boundaries."""
    if not token:
        return False
    return bool(re.search(rf'(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])', text_lower))


def _canonical_calendar_variants(token: str) -> Set[str]:
    """Return equivalent calendar representations for quarter and month tokens."""
    t = token.strip().lower()
    variants = {t}
    m_q = re.fullmatch(r'q([1-4])((?:19|20)\d{2})', t)
    if m_q:
        variants.add(f"{m_q.group(2)}-q{m_q.group(1)}")
    m_iso_q = re.fullmatch(r'((?:19|20)\d{2})-q([1-4])', t)
    if m_iso_q:
        variants.add(f"q{m_iso_q.group(2)}{m_iso_q.group(1)}")
    m_mon = re.fullmatch(r'([a-z]+)\s+((?:19|20)\d{2})', t)
    if m_mon and m_mon.group(1) in _MONTH_NAME_TO_NUM:
        variants.add(f"{m_mon.group(2)}-{_MONTH_NAME_TO_NUM[m_mon.group(1)]}")
    return variants


def _percent_decimal_match(
    claim_tok: str,
    ev_str: str,
    claim_nums: Optional[Set[str]] = None,
) -> bool:
    """True when a claimed percentage equals a decimal evidence value (e.g. 42.86% <-> 0.4286)."""
    ev = _parse_number(ev_str)
    if ev is None:
        return False
    ev_val, _ = ev
    if claim_tok.endswith("%"):
        if _parse_number(claim_tok) is None:
            return False
        if not (0.0 <= ev_val <= 1.0):
            return False
        return _numbers_match(claim_tok.rstrip("%"), ev_val * 100.0)
    # Only allow the paired bare number (e.g. "42.86") when "42.86%" is also in claim_nums.
    if claim_nums and f"{claim_tok}%" in claim_nums and 0.0 < ev_val < 1.0:
        return _numbers_match(claim_tok, ev_val * 100.0)
    return False


def get_sentence_words(s: str) -> Set[str]:
    """Extracts non-stopword content tokens from a sentence for alignment scoring."""
    normalized = re.sub(r'(?<=\d),(?=\d{3}\b)', '', s.lower())
    return set(re.findall(r'\b\w+\b', normalized)) - NEGATION_TOKENS - {
        "the", "a", "an", "is", "was", "are", "were", "to", "in", "on", "at",
        "for", "of", "and", "or", "it", "its", "by", "from", "as", "be", "with"
    }


def find_best_matching_sentence(claim: str, chunk: str) -> str:
    """
    Finds the single sentence within a chunk that has the highest content word overlap
    with the claim. Used to avoid false-positive negation mismatches across unrelated sentences.
    """
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', chunk) if len(s.strip()) > 5]
    if not sentences:
        return chunk
    claim_words = get_sentence_words(claim)
    if not claim_words:
        return chunk
    best_s = None
    best_score = -1
    for s in sentences:
        s_words = get_sentence_words(s)
        overlap = len(claim_words & s_words)
        if overlap > best_score:
            best_score = overlap
            best_s = s
    return best_s if (best_score > 0 and best_s) else chunk


_PLAIN_NUMBER_RE = re.compile(r'^-?\d+(?:\.\d+)?$')
_EVIDENCE_NUMBER_RE = re.compile(r'-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?')


def _parse_number(token: Any) -> Optional[Tuple[float, int]]:
    """Parse a plain numeric token ("$52,831.15", "14.25%", 52831.149999999994).

    Returns (value, decimal_places) or None for anything that is not a plain
    number (quarters, month names, unit suffixes such as "12m").
    """
    if isinstance(token, bool) or token is None:
        return None
    if isinstance(token, (int, float)):
        token = repr(token) if isinstance(token, float) else str(token)
    s = re.sub(r'[\s,\$€£%]', '', str(token))
    if not _PLAIN_NUMBER_RE.match(s):
        return None
    decimals = len(s.split('.', 1)[1]) if '.' in s else 0
    try:
        return float(s), decimals
    except ValueError:
        return None


def _numbers_match(claim_token: Any, evidence_token: Any) -> bool:
    """True when a claimed figure is the evidence value, allowing display rounding.

    The claim matches when the evidence rounded to the claim's precision equals the
    claim ("52,831.15" vs 52831.149999999994) or the two differ only by float noise
    (relative 1e-9). A one-cent difference ("52,831.16") is still a mismatch.
    """
    claim = _parse_number(claim_token)
    evidence = _parse_number(evidence_token)
    if claim is None or evidence is None:
        return False
    claim_val, claim_decimals = claim
    ev_val, _ = evidence
    if abs(claim_val - ev_val) <= 1e-9 * max(abs(claim_val), abs(ev_val), 1e-12):
        return True
    return abs(round(ev_val, claim_decimals) - claim_val) <= 1e-9 * max(1.0, abs(claim_val))


def _extract_calendar_tokens(text: str) -> Set[str]:
    """Extract normalized calendar/date tokens (quarters, years, year-months) from filter context."""
    if not text:
        return set()
    cal: Set[str] = set()
    low = text.lower()
    for q_num, yr in re.findall(r'\bq([1-4])[\s\-]*((?:19|20)\d{2})\b', low):
        cal.update({f'q{q_num}{yr}', f'{yr}-q{q_num}', yr})
    for yr, q_num in re.findall(r'\b((?:19|20)\d{2})[\s\-]*q([1-4])\b', low):
        cal.update({f'q{q_num}{yr}', f'{yr}-q{q_num}', yr})
    for yr, mo in re.findall(r'\b((?:19|20)\d{2})-(0[1-9]|1[0-2])\b', low):
        cal.update({f'{yr}-{mo}', yr})
    for mon, yr in re.findall(
        r'\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember))\b(?:\s+\d{1,2},?)?\s+\b(19\d{2}|20\d{2})\b',
        low,
    ):
        cal.add(f'{mon} {yr}')
        mo_num = _MONTH_NAME_TO_NUM.get(mon)
        if mo_num:
            cal.add(f'{yr}-{mo_num}')
        cal.add(yr)
    for yr in re.findall(r'\b(?:19|20)\d{2}\b', low):
        cal.add(yr)
    return cal


def _compute_derived_sql_numbers(structured_evidence: Optional[List[Dict[str, Any]]]) -> Set[float]:
    """Compute deterministic derived figures across returned SQL/Mongo rows.

    Includes column sums, row count, min/max/mean, row-to-column percentage shares,
    and 2-value percentage change / delta / ratio so faithful executive summaries
    of query results are not falsely flagged as numeric contradictions.
    """
    derived: Set[float] = set()
    if not structured_evidence:
        return derived
    for item in structured_evidence:
        if not isinstance(item, dict):
            continue
        rows = [r for r in (item.get("rows") or []) if isinstance(r, dict)]
        if not rows:
            continue
        rows = rows[:200]
        derived.add(float(len(rows)))
        col_values: Dict[str, List[float]] = {}
        for r in rows:
            for k, v in r.items():
                if isinstance(v, bool) or v is None:
                    continue
                if isinstance(v, (int, float)):
                    col_values.setdefault(str(k), []).append(float(v))
                elif isinstance(v, str):
                    parsed = _parse_number(v)
                    if parsed is not None:
                        col_values.setdefault(str(k), []).append(parsed[0])

        for vals in col_values.values():
            if not vals:
                continue
            total = sum(vals)
            derived.add(total)
            derived.add(min(vals))
            derived.add(max(vals))
            derived.add(total / len(vals))
            if total != 0:
                for v in vals:
                    derived.add((v / total) * 100.0)
                    derived.add(v / total)
            if 2 <= len(vals) <= 24:
                for idx in range(len(vals) - 1):
                    a, b = vals[idx], vals[idx + 1]
                    derived.add(b - a)
                    derived.add(abs(b - a))
                    if a != 0:
                        pct_chg = ((b - a) / a) * 100.0
                        derived.add(pct_chg)
                        derived.add(abs(pct_chg))
                        derived.add(b / a)
                    if b != 0:
                        derived.add(abs(((a - b) / b) * 100.0))
            if 2 <= len(vals) <= 20:
                for i in range(len(vals)):
                    for j in range(i + 1, len(vals)):
                        pair_sum = vals[i] + vals[j]
                        derived.add(pair_sum)
                        if total != 0:
                            derived.add((pair_sum / total) * 100.0)

        # Single-row horizontal pairs (e.g. q2_eu_breaches=1, q3_eu_breaches=28)
        if len(rows) == 1 and 2 <= len(col_values) <= 8:
            singles = [vals[0] for vals in col_values.values() if len(vals) == 1]
            for i in range(len(singles)):
                for j in range(len(singles)):
                    if i == j:
                        continue
                    a, b = singles[i], singles[j]
                    derived.add(b - a)
                    derived.add(abs(b - a))
                    if a != 0:
                        derived.add(((b - a) / a) * 100.0)
                        derived.add(b / a)
    return derived


def _matches_derived_number(claim_tok: str, derived_numbers: Set[float]) -> bool:
    parsed = _parse_number(claim_tok)
    if parsed is None or not derived_numbers:
        return False
    c_val, c_dec = parsed
    tol_rel = 0.015 if c_dec <= 1 else 0.005
    for d_val in derived_numbers:
        if d_val != d_val or d_val in (float("inf"), float("-inf")):
            continue
        if _numbers_match(claim_tok, d_val):
            return True
        if abs(d_val) > 0 and abs(c_val - d_val) / abs(d_val) <= tol_rel and c_dec <= 2:
            # Allow rounding of derived ratios/percentages ("35.6%" vs 35.6001, "8.5x" vs 8.45)
            return True
    return False


def verify_numerical_and_negation(
    claim: str,
    chunk_content: str,
    *,
    query_context: str = "",
    derived_numbers: Optional[Set[float]] = None,
    prior_context_text: str = "",
) -> Tuple[bool, Optional[str]]:
    """
    Deterministically verifies that numbers/dates and negation polarity in a claim
    are supported by the source chunk content.
    Returns (is_valid, failure_reason).
    """
    claim_nums = extract_numbers_and_dates(claim)
    chunk_nums = extract_numbers_and_dates(chunk_content)
    allowed_ctx_cal = _extract_calendar_tokens(query_context) if query_context else set()
    # Allow numbers echoed verbatim from the user's question (e.g. "ASC 606") only when
    # the claim is also anchored on a number directly present in the retrieved chunk.
    allowed_ctx_nums: Set[str] = (
        extract_numbers_and_dates(query_context)
        if (query_context and (claim_nums & chunk_nums))
        else set()
    )
    prior_nums: Set[str] = set()
    if prior_context_text and claim_nums:
        # Only borrow figures from prior turns when the claim is also anchored in current evidence
        # (so purely fabricated numbers still fail contradiction checks).
        has_current_anchor = bool(get_sentence_words(claim) & get_sentence_words(chunk_content)) or bool(
            claim_nums & chunk_nums
        )
        if has_current_anchor:
            prior_nums = extract_numbers_and_dates(prior_context_text)

    # If the claim asserts specific numbers/dates that don't appear in the chunk
    missing_nums = []
    chunk_lower = chunk_content.lower()
    evidence_numbers: Optional[List[str]] = None
    for num in claim_nums:
        num_clean = re.sub(r'[\$€£,]', '', num).strip()
        cal_variants = _canonical_calendar_variants(num_clean)
        num_has_match = (
            num in chunk_nums
            or num_clean in chunk_nums
            or any(v in chunk_nums for v in cal_variants)
            or (allowed_ctx_cal and (num_clean.lower() in allowed_ctx_cal or any(v in allowed_ctx_cal for v in cal_variants)))
            or (allowed_ctx_nums and (num in allowed_ctx_nums or num_clean in allowed_ctx_nums))
            or (prior_nums and (num in prior_nums or num_clean in prior_nums or any(v in prior_nums for v in cal_variants)))
            or _token_in_text_word_boundary(num.lower(), chunk_lower)
            or any(_token_in_text_word_boundary(v, chunk_lower) for v in cal_variants)
        )
        if not num_has_match and (num_clean.endswith("%") or _parse_number(num_clean) is not None):
            # Tolerate display rounding / float noise ("52,831.15" vs 52831.149999999994)
            # and decimal<->percent equivalence (0.4286 <-> 42.86%).
            if evidence_numbers is None:
                evidence_numbers = _EVIDENCE_NUMBER_RE.findall(chunk_content)
            num_has_match = any(
                _numbers_match(num_clean, ev) or _percent_decimal_match(num_clean, ev, claim_nums)
                for ev in evidence_numbers
            )
            if not num_has_match and "%" in chunk_content:
                pct_ev = re.findall(r'\b\d+(?:\.\d+)?%', chunk_content)
                for p in pct_ev:
                    p_parsed = _parse_number(p)
                    if p_parsed is not None and _numbers_match(num_clean, p_parsed[0] / 100.0):
                        num_has_match = True
                        break
            if not num_has_match and derived_numbers:
                num_has_match = _matches_derived_number(num_clean, derived_numbers)
        if not num_has_match:
            missing_nums.append(num)
            
    if missing_nums:
        return False, f"Numerical/date token mismatch: {missing_nums} not found in source evidence"
    
    # Honest abstention / scope-limitation statements ("does not mention X", "no details on Y")
    # are not factual contradictions of the retrieved chunk.
    if _ABSTENTION_CLAIM_RE.search(claim or ""):
        return True, None

    # Check negation polarity mismatch against the best matching sentence rather than entire chunk
    claim_neg = has_negation(claim)
    best_matching_sent = find_best_matching_sentence(claim, chunk_content)
    best_neg = has_negation(best_matching_sent)
    if claim_neg != best_neg:
        # "There is no SLA credit for Starter tier." matches "Starter tier SLA credit: 0%"
        if claim_neg and not best_neg and _ZERO_CREDIT_OR_VALUE_RE.search(best_matching_sent):
            return True, None
        return False, f"Negation polarity mismatch (claim negation={claim_neg}, source negation={best_neg})"
        
    return True, None


class CitationService:
    """
    Computes fine-grained semantic grounding between assistant answers and source chunks.
    Maintains distinct retrieval similarity vs claim support scores, and honest unverified states.
    """

    def __init__(self, threshold: float = GROUNDING_SIMILARITY_THRESHOLD):
        self.threshold = threshold

    def extract_claims_with_stats(
        self,
        response_text: str,
        parse_tables: bool = False
    ) -> Tuple[List[str], int]:
        """
        Extracts factual sentences and statements from response text,
        filtering out conversational pleasantries, markdown headings, and code.
        Returns (claims_list, skipped_claims_count).
        """
        if not response_text:
            return [], 0

        # Remove code blocks
        cleaned = re.sub(r'```.*?```', ' ', response_text, flags=re.DOTALL)
        cleaned = re.sub(r'(?m)^\s*\*{0,2}(?:Source|Sources|Citation):.*$', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'(?m)^\s*\*\*([^*\n]+)\*\*\s*$',
                         lambda m: m.group(0) if re.search(r'\d|\b(?:is|are|was|were|has|have|requires|allows|must|can)\b', m.group(1), re.I) else '', cleaned)
        cleaned = re.split(r'(?im)^\s*(?:#{1,6}\s*)?\*{0,2}(?:suggested follow-ups|suggested questions|suggestions)\s*:\*{0,2}', cleaned)[0]
        cleaned = re.sub(r'[\[【]Source:[^\]】]+[\]】]', '', cleaned, flags=re.IGNORECASE)
        _generic_heading_prefixes = (
            "executive answer",
            "executive summary",
            "summary",
            "overview",
            "key details",
            "key results",
            "key findings",
            "details",
            "observations",
            "conclusion",
            "comparison",
            "analysis",
            "sources",
            "references",
        )
        _annotated_lines: List[str] = []
        _active_heading: Optional[str] = None
        _saw_blank_after_bullet = False
        for _line in cleaned.splitlines():
            _stripped = _line.strip()
            _heading_match = re.match(r'^#{1,6}\s+(.+?)\s*:?\s*$', _stripped)
            if _heading_match:
                _h_text = _heading_match.group(1).replace('**', '').rstrip(':').strip()
                _h_low = _h_text.lower()
                _is_generic = any(
                    _h_low == _p or _h_low.startswith(f"{_p} of ") or _h_low.startswith(f"{_p}:")
                    for _p in _generic_heading_prefixes
                )
                _active_heading = _h_text if (_h_text and not _is_generic) else None
                _saw_blank_after_bullet = False
                continue
            if re.match(r'^-{3,}$', _stripped):
                _active_heading = None
                _saw_blank_after_bullet = False
                _annotated_lines.append(_line)
                continue
            if not _stripped:
                if _active_heading is not None:
                    _saw_blank_after_bullet = True
                _annotated_lines.append(_line)
                continue
            _bullet_match = re.match(r'^[-*•]\s+(.+)$', _stripped)
            if _bullet_match and _active_heading:
                _bullet_body = _bullet_match.group(1).strip()
                _bullet_plain = _bullet_body.replace('**', '')
                if (
                    _active_heading.lower() not in _bullet_plain.lower()
                    and (":" in _bullet_plain or len(_bullet_plain.split()) < 14)
                ):
                    _annotated_lines.append(f"- {_active_heading} — {_bullet_body}")
                else:
                    _annotated_lines.append(_line)
                _saw_blank_after_bullet = False
                continue
            if _saw_blank_after_bullet and not _stripped.startswith("|"):
                _active_heading = None
                _saw_blank_after_bullet = False
            _annotated_lines.append(_line)
        cleaned = "\n".join(_annotated_lines)
        cleaned = cleaned.replace('**', '')
        
        table_claims: List[str] = []
        skipped_count = 0
        
        # Handle markdown tables if requested
        if parse_tables:
            lines = cleaned.splitlines()
            table_rows = []
            non_table_lines = []
            headers = []
            
            for line in lines:
                sline = line.strip()
                if sline.startswith("|") and sline.endswith("|"):
                    cells = [c.strip() for c in sline.strip("|").split("|")]
                    if all(re.match(r'^:?-+:?$', c) for c in cells):
                        continue  # Separator row
                    if not headers:
                        headers = cells
                    else:
                        table_rows.append(cells)
                else:
                    non_table_lines.append(line)
                    
            for row in table_rows:
                # Pair headers with row cells if lengths match
                if headers and len(row) == len(headers):
                    facts = [(header, value) for header, value in zip(headers, row)
                             if value and header.casefold() not in {"source", "sources", "citation"}]
                    if len(facts) == 2 and facts[0][0].casefold() in {"item", "policy item", "metric", "policy", "topic", "feature", "question"}:
                        table_claims.append(f"{facts[0][1]}: {facts[1][1]}.")
                        continue
                    row_facts = [f"{headers[i]} is {row[i]}" for i in range(len(row)) if row[i] and headers[i]]
                    if row_facts:
                        table_claims.append(", ".join(row_facts) + ".")
                else:
                    valid_cells = [c for c in row if c and len(c) > 2]
                    if valid_cells:
                        table_claims.append(": ".join(valid_cells) + ".")
                        
            cleaned = "\n".join(non_table_lines)
        else:
            table_cleaned_lines = [line for line in cleaned.splitlines() if not line.strip().startswith("|")]
            cleaned = "\n".join(table_cleaned_lines)

        # Split into sentence candidates
        raw_sentences = re.split(r'(?<=[.!?])\s+|\n+', cleaned)
        claims: List[str] = []

        # Filter patterns for non-factual conversational fluff and polite abstentions
        skip_patterns = [
            r"^i (?:do not|don't) have (?:enough information|sufficient information) to answer",
            r'^(hello|hi|hey|greetings|thank you|thanks|sure|certainly|here is|here are|hope this helps)',
            r'^(in summary|in conclusion|to conclude|let me know)',
            r'^(note:|disclaimer:|warning:)',
            r'^(ai synthesis is temporarily unavailable|please review the cited documents)',
            r"^i couldn.t verify an answer",
            r'(?i)^(i searched|the indexed documents do not contain|there is no\b|no records or documents exist|i could not find|i couldn\'t find|no information is available|the provided context does not contain)',
        ]
        abstention_statement_re = re.compile(
            r'\b(?:the\s+(?:provided|cited|retrieved|available)\s+(?:context|documents?|sources?|guide|report|benchmark|faq|excerpts?|chunks?|evidence)|'
            r'these\s+(?:sources|documents|excerpts))\b.*\b(?:do\s+not|does\s+not|don\'t|doesn\'t|did\s+not|didn\'t)\s+'
            r'(?:include|contain|mention|specify|provide|cover|list|show|report|state)\b|'
            r'\b(?:is|are)\s+not\s+(?:specified|mentioned|included|provided|detailed|covered|available)\s+in\s+the\s+'
            r'(?:provided|cited|retrieved|available)\s+(?:context|documents?|sources?|guide|report|benchmark|faq|excerpts?|chunks?|evidence)\b',
            re.IGNORECASE,
        )

        for s in raw_sentences:
            s_clean = s.strip().lstrip("-*#0123456789. ")
            if len(s_clean) < 15 or len(s_clean.split()) < 3:
                skipped_count += 1
                continue
            if s_clean.endswith('?'):
                skipped_count += 1
                continue

            lower_s = s_clean.lower()
            if any(re.match(p, lower_s) for p in skip_patterns) or abstention_statement_re.search(s_clean):
                skipped_count += 1
                continue

            claims.append(s_clean)

        if parse_tables and table_claims:
            claims.extend(table_claims)

        return claims[:25], skipped_count

    def extract_claims(self, response_text: str, parse_tables: bool = False) -> List[str]:
        """
        Extracts factual sentences from the response text.
        Maintains backward compatibility with earlier callers and tests.
        """
        claims, _ = self.extract_claims_with_stats(response_text, parse_tables=parse_tables)
        return claims

    def _cosine_similarity(self, vec_a: np.ndarray, vec_b: np.ndarray) -> float:
        """Computes cosine similarity between two 1D vectors."""
        norm_a = np.linalg.norm(vec_a)
        norm_b = np.linalg.norm(vec_b)
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return float(np.dot(vec_a, vec_b) / (norm_a * norm_b))

    def _format_structured_evidence_chunks(
        self,
        structured_evidence: Optional[List[Dict[str, Any]]],
    ) -> List[Dict[str, Any]]:
        """Convert structured SQL/Mongo evidence items into synthetic evidence passages."""
        synthetic: List[Dict[str, Any]] = []
        for item in structured_evidence or []:
            if not isinstance(item, dict):
                continue
            source = str(item.get("source") or item.get("database_name") or "Structured Source")
            query_summary = str(item.get("query_summary") or item.get("sql") or item.get("explanation") or "")
            columns = item.get("columns") or []
            rows = item.get("rows") or []
            row_count = item.get("row_count", len(rows))

            header = f"[Structured Source: {source} | Query: {query_summary}]" if query_summary else f"[Structured Source: {source}]"
            lines = [header]
            if columns:
                lines.append("Columns: " + ", ".join(str(c) for c in columns))
            if row_count == 0 or not rows:
                lines.append(f"Row count: {row_count} (0 matching records)")
                lines.append("No matching records returned.")
            else:
                lines.append(f"Row count: {row_count}")
            for row in rows[:25]:
                if isinstance(row, dict):
                    row_parts = [f"{k}={v}" for k, v in row.items()]
                    lines.append("Row: " + ", ".join(row_parts))
                else:
                    lines.append(f"Row: {row}")

            content = "\n".join(lines)
            synthetic.append({
                "id": None,
                "content": content,
                "evidence_content": content,
                "score": 1.0,
                "metadata": {
                    "source": source,
                    "content_type": item.get("content_type", "sql_result"),
                    "database_id": item.get("database_id"),
                },
            })
        return synthetic

    @staticmethod
    def _evidence_label(
        retrieved_chunks: Optional[List[Dict[str, Any]]],
        structured_evidence: Optional[List[Dict[str, Any]]],
    ) -> str:
        """Name the evidence the answer was checked against, for the low-confidence notice."""
        doc_chunks = [
            c for c in (retrieved_chunks or [])
            if isinstance(c, dict) and ((c.get("metadata") or {}).get("content_type") != "sql_result")
        ]
        has_structured = bool(structured_evidence) or len(doc_chunks) < len(retrieved_chunks or [])
        if has_structured and doc_chunks:
            return "the retrieved documents and query results"
        if has_structured:
            return "the query results"
        return "the indexed source documents"

    def _citation_from_chunk(
        self,
        chunk: Dict[str, Any],
        *,
        status: str,
        is_grounded: bool,
        score: Optional[float] = None,
        claim_support: float = 0.0,
        grounding_score: Optional[float] = None,
        snippet_len: int = 320,
    ) -> schemas.SourceCitation:
        meta = chunk.get("metadata", {}) or {}
        ret_sim = round(float(chunk.get("score", score if score is not None else 0.0)), 3)
        kwargs: Dict[str, Any] = {}
        if grounding_score is not None:
            kwargs["grounding_score"] = round(grounding_score, 3)
        return schemas.SourceCitation(
            document_name=meta.get("source", "Document"),
            page_number=meta.get("page_number"),
            content_type=meta.get("content_type", "text"),
            reference_id=meta.get("reference_id"),
            snippet=_display_snippet(chunk.get("evidence_content") or chunk.get("content", ""))[:snippet_len],
            score=round(score, 3) if score is not None else ret_sim,
            retrieval_similarity=ret_sim,
            claim_support_score=round(claim_support, 3),
            document_id=meta.get("document_id"),
            chunk_id=_safe_int_chunk_id(meta.get("chunk_id") or chunk.get("id")),
            document_version=meta.get("version", 1),
            grounding_status=status,
            is_grounded=is_grounded,
            **kwargs,
        )

    def _fallback_citations(
        self,
        original_chunks: List[Dict[str, Any]],
        *,
        limit: int,
        status: str,
        snippet_len: int,
        with_grounding_score: bool = True,
    ) -> List[schemas.SourceCitation]:
        """Citations from the original retrieved chunks (not their split passages), one per document page."""
        built = [
            self._citation_from_chunk(
                ch,
                status=status,
                is_grounded=False,
                grounding_score=0.0 if with_grounding_score else None,
                snippet_len=snippet_len,
            )
            for ch in original_chunks
        ]
        return _dedupe_citations(built)[:limit]

    @staticmethod
    def _lexical_similarity(overlap: int, claim_word_count: int, strict: bool) -> float:
        if overlap <= 0:
            return 0.35
        ratio = overlap / max(1, claim_word_count)
        if (strict and ratio < 0.5) or (claim_word_count >= 4 and overlap < 2):
            return round(0.35 + 0.5 * ratio, 3)
        return min(0.95, 0.70 + 0.25 * ratio)

    def _lexical_grounding(
        self,
        claims: List[str],
        chunks: List[Dict[str, Any]],
        combined_evidence_text: str = "",
        *,
        strict: bool = False,
        drop_non_factual: bool = False,
        query_context: str = "",
        derived_numbers: Optional[Set[float]] = None,
        prior_context_text: str = "",
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[int, float], int]:
        """Deterministic word-overlap grounding with numeric and negation checks.

        Used for SQL-only answers (structured evidence) and as the fallback when the
        embedding budget is exceeded. ``strict`` requires at least half of a claim's
        content words in one passage before it counts as grounded (document evidence).
        ``drop_non_factual`` skips claims with no figures and no word overlap with
        the evidence (advice sentences), so they don't drag confidence down.
        Returns (claims, contradicted_claims, chunk_claim_scores, dropped_count).
        """
        verified_claims: List[Dict[str, Any]] = []
        contradicted_claims: List[Dict[str, Any]] = []
        chunk_claim_scores: Dict[int, float] = {}
        dropped = 0
        chunk_texts = [ch.get("evidence_content") or ch.get("content", "") for ch in chunks]
        chunk_words = [get_sentence_words(t) for t in chunk_texts]

        for claim_text in claims:
            cl_words = get_sentence_words(claim_text)
            best_score = 0.0
            best_chunk_idx = 0 if chunks else -1
            best_valid_score = -1.0
            best_valid_idx = -1
            max_overlap = 0
            for ch_idx, evidence in enumerate(chunk_texts):
                overlap = len(cl_words & chunk_words[ch_idx])
                max_overlap = max(max_overlap, overlap)
                sim = self._lexical_similarity(overlap, len(cl_words), strict)
                if sim > best_score:
                    best_score = sim
                    best_chunk_idx = ch_idx
                valid, _ = verify_numerical_and_negation(
                    claim_text,
                    evidence,
                    query_context=query_context,
                    derived_numbers=derived_numbers,
                    prior_context_text=prior_context_text,
                )
                if valid and sim > best_valid_score:
                    best_valid_score, best_valid_idx = sim, ch_idx

            if drop_non_factual and max_overlap == 0 and not extract_numbers_and_dates(claim_text):
                dropped += 1
                continue

            if best_valid_idx >= 0:
                best_score, best_chunk_idx = best_valid_score, best_valid_idx

            matched_chunk = chunks[best_chunk_idx] if best_chunk_idx >= 0 else {}
            chunk_content = chunk_texts[best_chunk_idx] if best_chunk_idx >= 0 else ""
            meta = matched_chunk.get("metadata", {}) or {}
            num_ok, num_err = verify_numerical_and_negation(
                claim_text,
                chunk_content,
                query_context=query_context,
                derived_numbers=derived_numbers,
                prior_context_text=prior_context_text,
            )

            if not num_ok and self._clauses_verified_per_chunk(
                claim_text,
                chunk_texts,
                query_context=query_context,
                derived_numbers=derived_numbers,
                prior_context_text=prior_context_text,
            ):
                num_ok, num_err = True, None

            if not num_ok:
                is_grounded = False
                effective_score = 0.0
                claim_reason = num_err
                contradicted_claims.append({
                    "claim": claim_text,
                    "reason": num_err,
                    "source": meta.get("source", "Document"),
                })
            else:
                is_grounded = best_score >= self.threshold
                effective_score = round(best_score, 3)
                claim_reason = None if is_grounded else f"Semantic similarity ({effective_score:.2f}) below grounding threshold ({self.threshold:.2f})"

            if best_chunk_idx >= 0:
                chunk_claim_scores[best_chunk_idx] = max(chunk_claim_scores.get(best_chunk_idx, 0.0), effective_score)

            verified_claims.append({
                "claim": claim_text,
                "is_grounded": is_grounded,
                "score": effective_score,
                "matched_source": meta.get("source", "Document") if best_chunk_idx >= 0 else None,
                "matched_page": meta.get("page_number") if best_chunk_idx >= 0 else None,
                "source": meta.get("source", "Document") if best_chunk_idx >= 0 else None,
                "page_number": meta.get("page_number") if best_chunk_idx >= 0 else None,
                "reason": claim_reason,
            })
        return verified_claims, contradicted_claims, chunk_claim_scores, dropped

    @staticmethod
    def _clauses_verified_per_chunk(
        claim_text: str,
        evidence_texts: List[str],
        *,
        query_context: str = "",
        derived_numbers: Optional[Set[float]] = None,
        prior_context_text: str = "",
    ) -> bool:
        if not re.search(r",\s+(?:and|while|whereas|but)\s+|;\s+", claim_text, flags=re.IGNORECASE):
            return False
        sub_clauses = [
            sc.strip()
            for sc in re.split(r",\s+(?:and|while|whereas|but)\s+|;\s+", claim_text, flags=re.IGNORECASE)
            if sc.strip()
        ]
        if len(sub_clauses) < 2:
            return False
        ev_words = [get_sentence_words(t) for t in evidence_texts]
        for sc in sub_clauses:
            sc_words = get_sentence_words(sc)
            sc_matched = False
            for idx, ev_text in enumerate(evidence_texts):
                if len(sc_words & ev_words[idx]) >= 1:
                    sc_ok, _ = verify_numerical_and_negation(
                        sc,
                        ev_text,
                        query_context=query_context,
                        derived_numbers=derived_numbers,
                        prior_context_text=prior_context_text,
                    )
                    if sc_ok:
                        sc_matched = True
                        break
            if not sc_matched:
                return False
        return True

    _EXPLICIT_ABSTENTION_RE = re.compile(
        r"\b("
        r"do\s+not\s+contain\s+(?:any\s+)?information|"
        r"does\s+not\s+contain\s+(?:any\s+)?information|"
        r"don't\s+contain\s+(?:any\s+)?information|"
        r"doesn't\s+contain\s+(?:any\s+)?information|"
        r"do\s+not\s+have\s+(?:any\s+)?information|"
        r"don't\s+have\s+(?:any\s+)?information|"
        r"does\s+not\s+(?:mention|specify|include|state|provide)|"
        r"do\s+not\s+(?:mention|specify|include|state|provide)|"
        r"not\s+mentioned\s+in\s+the\s+provided|"
        r"not\s+(?:available|present|found)\s+in\s+the\s+provided|"
        r"cannot\s+find\s+(?:any\s+)?information|"
        r"could\s+not\s+find\s+(?:any\s+)?information|"
        r"couldn't\s+find\s+(?:any\s+)?information|"
        r"no\s+information\s+available"
        r")\b",
        re.IGNORECASE,
    )

    @classmethod
    def _is_pure_abstention(cls, text: str) -> bool:
        """Return True when an answer opens with an explicit abstention without data tables."""
        stripped = (text or "").strip()
        if not stripped:
            return False
        if "|" in stripped and "\n" in stripped:
            return False
        first_line = stripped.splitlines()[0].strip()
        first_sentence = re.split(r"(?<=[.!?])\s+", first_line, maxsplit=1)[0]
        return bool(cls._EXPLICIT_ABSTENTION_RE.search(first_sentence[:280]))

    def verify_grounding(
        self,
        response_text: str = "",
        retrieved_chunks: List[Dict[str, Any]] = None,
        embedding_model: Any = None,
        answer: str = None,
        structured_evidence: Optional[List[Dict[str, Any]]] = None,
        query_context: str = "",
        prior_context_text: str = "",
        **kwargs
    ) -> Dict[str, Any]:
        """
        Extracts claims, computes cosine similarity against retrieved chunks and structured evidence,
        verifies numerical and negation constraints, and constructs verifiable citation metadata.
        Honors unverified states and never produces positive confidence on embedding failures.
        When the embedding budget is exceeded the deterministic lexical check is used instead.
        """
        actual_text = re.sub(r"[\u00a0\u202f]", " ", answer or response_text or "")
        if self._is_pure_abstention(actual_text):
            return {
                "citations": [],
                "claims": [],
                "grounding_status": schemas.GroundingStatus.UNVERIFIED.value,
                "grounding_confidence": 0.0,
                "claim_coverage_ratio": 0.0,
                "total_claims_count": 0,
                "verified_claims_count": 0,
                "skipped_claims_count": 0,
                "unverified_reason": "Answer explicitly abstains due to missing source information",
                "has_low_confidence": False,
                "disclaimer": None,
                "has_contradiction": False,
                "contradicted_claims": [],
            }
        derived_numbers = _compute_derived_sql_numbers(structured_evidence)
        effective_query_context = query_context or str(kwargs.get("sql_query") or "")
        original_chunks = list(retrieved_chunks or []) + self._format_structured_evidence_chunks(structured_evidence)
        evidence_label = self._evidence_label(retrieved_chunks, structured_evidence)
        combined_evidence_text = "\n".join(
            c.get("evidence_content") or c.get("content", "")
            for c in original_chunks
        )
        # Match atomic claims to passages, not a long chapter embedding. Each chunk is
        # kept whole (for claims spanning several sentences) plus its own sentences and
        # table rows; passages already seen in an earlier chunk are not embedded again.
        candidates = []
        seen_passages: Set[str] = set()
        for chunk in original_chunks:
            evidence = chunk.get("evidence_content") or chunk.get("content", "")
            candidates.append({**chunk, "content": evidence})
            seen_passages.add(evidence.strip())
            lines = [ln.strip() for ln in evidence.splitlines() if ln.strip()]
            table_header = next(
                (ln for ln in lines if "|" in ln and re.search(r"[A-Za-z]", ln)),
                None,
            )
            paired_rows = []
            if table_header:
                for ln in lines:
                    if "|" in ln and ln != table_header and not re.fullmatch(r"[\s|:\-]+", ln):
                        paired_rows.append(f"{table_header}\n{ln}")
            passages = [*paired_rows, *re.split(r'(?<=[.!?])\s+|\n+', evidence)]
            for passage in (p.strip() for p in passages):
                if len(passage) <= 12 or passage in seen_passages:
                    continue
                if len(candidates) >= 128:
                    break
                seen_passages.add(passage)
                meta = dict(chunk.get("metadata") or {})
                if chunk.get("evidence_parent_id") and passage not in chunk.get("content", ""):
                    meta["chunk_id"] = chunk["evidence_parent_id"]
                candidates.append({**chunk, "content":passage, "metadata":meta, "evidence_content":passage})
        chunks = candidates

        if not actual_text or not chunks:
            return {
                "citations": [],
                "claims": [],
                "grounding_status": schemas.GroundingStatus.NO_CLAIMS.value if not actual_text else schemas.GroundingStatus.UNVERIFIED.value,
                "grounding_confidence": 0.0,
                "claim_coverage_ratio": 0.0,
                "total_claims_count": 0,
                "verified_claims_count": 0,
                "skipped_claims_count": 0,
                "unverified_reason": "No response text or no retrieved chunks provided" if not chunks else None,
                "has_low_confidence": False,
                "disclaimer": None,
                "has_contradiction": False,
                "contradicted_claims": [],
            }

        def _no_claims_result(skipped: int) -> Dict[str, Any]:
            # Fallback citations directly from the original chunks if no claims could be checked
            return {
                "citations": self._fallback_citations(
                    original_chunks,
                    limit=4,
                    status=schemas.GroundingStatus.NO_CLAIMS.value,
                    snippet_len=280,
                    with_grounding_score=False,
                ),
                "claims": [],
                "grounding_status": schemas.GroundingStatus.NO_CLAIMS.value,
                "grounding_confidence": 0.0,
                "claim_coverage_ratio": 0.0,
                "total_claims_count": 0,
                "verified_claims_count": 0,
                "skipped_claims_count": skipped,
                "unverified_reason": "No factual claims identified in answer",
                "has_low_confidence": False,
                "disclaimer": None,
                "has_contradiction": False,
                "contradicted_claims": [],
            }

        claims, skipped_count = self.extract_claims_with_stats(actual_text, parse_tables=True)
        if not claims:
            return _no_claims_result(skipped_count)

        sql_only_fast_path = bool(structured_evidence) and not bool(retrieved_chunks)
        lexical_fallback = False
        chunk_embeddings: List[Any] = []
        claim_embeddings: List[Any] = []
        if not sql_only_fast_path:
            try:
                grounding_deadline = time.monotonic() + float(os.getenv("GROUNDING_DEADLINE_SECONDS", "4") or "4")
                # Initialization and inference share the same unverified failure contract.
                if embedding_model is None:
                    from routers.documents import _load_hf_embeddings
                    embedding_model = _load_hf_embeddings("all-MiniLM-L6-v2")
                chunk_texts = [c.get("evidence_content") or c.get("content", "") for c in chunks]
                unique_chunks: List[str] = []
                chunk_idx_to_unique: List[int] = []
                seen_chunk_idx: Dict[str, int] = {}
                for ct in chunk_texts:
                    if ct not in seen_chunk_idx:
                        seen_chunk_idx[ct] = len(unique_chunks)
                        unique_chunks.append(ct)
                    chunk_idx_to_unique.append(seen_chunk_idx[ct])

                claims_to_embed = claims[:25]
                if len(claims) > 25:
                    claims = claims_to_embed

                remaining_budget = max(0.01, grounding_deadline - time.monotonic())
                from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError

                executor = ThreadPoolExecutor(max_workers=1)
                future = executor.submit(embedding_model.embed_documents, unique_chunks + claims_to_embed)
                try:
                    combined_vecs = future.result(timeout=remaining_budget)
                except FuturesTimeoutError as timeout_exc:
                    future.cancel()
                    executor.shutdown(wait=False, cancel_futures=True)
                    raise TimeoutError("Grounding embedding budget exceeded") from timeout_exc
                else:
                    executor.shutdown(wait=False)

                if len(combined_vecs) == len(unique_chunks) + len(claims_to_embed):
                    unique_vecs = combined_vecs[: len(unique_chunks)]
                    chunk_embeddings = [unique_vecs[u_idx] for u_idx in chunk_idx_to_unique]
                    claim_embeddings = combined_vecs[len(unique_chunks) :]
                else:
                    # Compatibility fallback for 2-call side_effect test mocks
                    chunk_embeddings = [combined_vecs[u_idx] for u_idx in chunk_idx_to_unique] if len(combined_vecs) == len(unique_chunks) else combined_vecs
                    claim_embeddings = embedding_model.embed_documents(claims_to_embed)
            except TimeoutError as timeout_err:
                # A slow CPU batch is not an outage: fall back to the deterministic
                # lexical check instead of reporting the answer as unverified.
                logger.warning("[CitationService] Grounding embedding deadline exceeded; using lexical grounding (%s)", type(timeout_err).__name__)
                lexical_fallback = True
            except Exception as embed_err:
                logger.warning(f"[CitationService] Embedding generation failure: {embed_err}")
                unverified_msg = f"Grounding verification unavailable: {str(embed_err)}"
                contradicted_claims: List[Dict[str, Any]] = []
                offline_claims: List[Dict[str, Any]] = []
                for cl in claims:
                    cl_words = get_sentence_words(cl)
                    scored_chunks = []
                    for ch in chunks:
                        ev = ch.get("evidence_content") or ch.get("content", "")
                        overlap = len(cl_words & get_sentence_words(ev))
                        scored_chunks.append((overlap, ch, ev))
                    scored_chunks.sort(key=lambda item: item[0], reverse=True)

                    overlapping = [item for item in scored_chunks if item[0] > 0]
                    candidates_to_check = overlapping if overlapping else scored_chunks[:1]

                    best_overlap, best_chunk, best_ev = candidates_to_check[0]
                    any_valid = False
                    for _, _, ev in candidates_to_check:
                        ok, _ = verify_numerical_and_negation(cl, ev)
                        if ok:
                            any_valid = True
                            break

                    if not any_valid and self._clauses_verified_per_chunk(
                        cl, [ev for _, _, ev in candidates_to_check]
                    ):
                        any_valid = True

                    if not any_valid:
                        _, num_err = verify_numerical_and_negation(cl, best_ev)
                        meta = best_chunk.get("metadata", {}) or {}
                        contradicted_claims.append({
                            "claim": cl,
                            "reason": num_err,
                            "source": meta.get("source", "Document"),
                        })
                        offline_claims.append({
                            "claim": cl,
                            "is_grounded": False,
                            "score": 0.0,
                            "reason": num_err or unverified_msg,
                        })
                    else:
                        offline_claims.append({
                            "claim": cl,
                            "is_grounded": False,
                            "score": 0.0,
                            "reason": unverified_msg,
                        })

                citations = self._fallback_citations(
                    original_chunks,
                    limit=4,
                    status=schemas.GroundingStatus.UNVERIFIED.value,
                    snippet_len=280,
                )
                return {
                    "citations": citations,
                    "claims": offline_claims,
                    "grounding_status": schemas.GroundingStatus.UNVERIFIED.value,
                    "grounding_confidence": 0.0,
                    "claim_coverage_ratio": 0.0,
                    "total_claims_count": len(claims),
                    "verified_claims_count": 0,
                    "skipped_claims_count": skipped_count,
                    "unverified_reason": unverified_msg,
                    "has_low_confidence": True,
                    "disclaimer": "Grounding verification is currently unverified due to embedding service unavailability. Please review original sources.",
                    "has_contradiction": bool(contradicted_claims),
                    "contradicted_claims": contradicted_claims,
                }

        verified_claims = []
        contradicted_claims = []
        chunk_claim_scores: Dict[int, float] = {}

        if sql_only_fast_path or lexical_fallback:
            verified_claims, contradicted_claims, chunk_claim_scores, dropped = self._lexical_grounding(
                claims,
                chunks,
                combined_evidence_text,
                strict=lexical_fallback,
                drop_non_factual=sql_only_fast_path,
                query_context=effective_query_context,
                derived_numbers=derived_numbers,
                prior_context_text=prior_context_text,
            )
            skipped_count += dropped
            if not verified_claims:
                return _no_claims_result(skipped_count)
        else:
          for c_idx, claim_vec in enumerate(claim_embeddings):
            claim_text = claims[c_idx]
            best_score = -1.0
            best_chunk_idx = -1
            best_valid_score = -1.0
            best_valid_idx = -1

            for ch_idx, chunk_vec in enumerate(chunk_embeddings):
                sim = self._cosine_similarity(np.array(claim_vec), np.array(chunk_vec))
                if sim > best_score:
                    best_score = sim
                    best_chunk_idx = ch_idx
                evidence = chunks[ch_idx].get("evidence_content") or chunks[ch_idx].get("content", "")
                valid, _ = verify_numerical_and_negation(
                    claim_text,
                    evidence,
                    query_context=effective_query_context,
                    derived_numbers=derived_numbers,
                    prior_context_text=prior_context_text,
                )
                if valid and sim > best_valid_score:
                    best_valid_score, best_valid_idx = sim, ch_idx

            if best_valid_idx >= 0:
                if best_valid_score >= self.threshold:
                    best_score, best_chunk_idx = best_valid_score, best_valid_idx
                elif best_chunk_idx >= 0:
                    best_ev = chunks[best_chunk_idx].get("evidence_content") or chunks[best_chunk_idx].get("content", "")
                    best_ok, _ = verify_numerical_and_negation(
                        claim_text,
                        best_ev,
                        query_context=effective_query_context,
                        derived_numbers=derived_numbers,
                        prior_context_text=prior_context_text,
                    )
                    if not best_ok:
                        best_score, best_chunk_idx = best_valid_score, best_valid_idx

            matched_chunk = chunks[best_chunk_idx] if best_chunk_idx >= 0 else {}
            chunk_content = matched_chunk.get("evidence_content") or matched_chunk.get("content", "")
            meta = matched_chunk.get("metadata", {}) or {}

            # Perform deterministic numerical and negation checks (no cross-chunk union masking)
            num_ok, num_err = verify_numerical_and_negation(
                claim_text,
                chunk_content,
                query_context=effective_query_context,
                derived_numbers=derived_numbers,
                prior_context_text=prior_context_text,
            )
            
            if not num_ok and self._clauses_verified_per_chunk(
                claim_text,
                [ch.get("evidence_content") or ch.get("content", "") for ch in chunks],
                query_context=effective_query_context,
                derived_numbers=derived_numbers,
                prior_context_text=prior_context_text,
            ):
                num_ok, num_err = True, None

            if not num_ok:
                # Contradiction or hallucination detected
                is_grounded = False
                effective_score = 0.0
                claim_reason = num_err
                contradicted_claims.append({
                    "claim": claim_text,
                    "reason": num_err,
                    "source": meta.get("source", "Document"),
                })
            else:
                is_grounded = bool(best_score >= self.threshold)
                effective_score = round(best_score, 3)
                claim_reason = None

            verified_claims.append({
                "claim": claim_text,
                "is_grounded": is_grounded,
                "score": effective_score,
                "raw_similarity": round(best_score, 3),
                "source": meta.get("source", "Document"),
                "page_number": meta.get("page_number"),
                "reason": claim_reason
            })

            if best_chunk_idx >= 0 and is_grounded:
                chunk_claim_scores[best_chunk_idx] = max(
                    chunk_claim_scores.get(best_chunk_idx, 0.0),
                    effective_score
                )

        total_claims_count = len(verified_claims)
        verified_claims_count = sum(1 for cl in verified_claims if cl["is_grounded"])
        coverage_ratio = float(verified_claims_count / total_claims_count) if total_claims_count > 0 else 0.0

        # Determine overall grounding status
        if coverage_ratio >= 0.8:
            grounding_status = schemas.GroundingStatus.SUPPORTED.value
        elif coverage_ratio > 0.0:
            grounding_status = schemas.GroundingStatus.PARTIALLY_SUPPORTED.value
        else:
            grounding_status = schemas.GroundingStatus.UNSUPPORTED.value

        # Build citations ordered by claim support score
        citations_list: List[schemas.SourceCitation] = []
        sorted_hits = sorted(chunk_claim_scores.items(), key=lambda x: x[1], reverse=True)

        for ch_idx, hit_score in sorted_hits:
            citations_list.append(self._citation_from_chunk(
                chunks[ch_idx],
                status=schemas.GroundingStatus.SUPPORTED.value if hit_score >= self.threshold else schemas.GroundingStatus.PARTIALLY_SUPPORTED.value,
                is_grounded=True,
                score=hit_score,
                claim_support=hit_score,
                grounding_score=hit_score,
            ))
        citations_list = _dedupe_citations(citations_list)

        # If no chunk met full threshold, populate from top retrieved chunks
        if not citations_list:
            citations_list = self._fallback_citations(
                original_chunks,
                limit=3,
                status=schemas.GroundingStatus.UNSUPPORTED.value,
                snippet_len=320,
            )

        # Compute aggregate confidence
        scores = [cl["score"] for cl in verified_claims] if verified_claims else [0.0]
        avg_confidence = float(np.mean(scores)) if scores else 0.0
        has_low_confidence = bool(avg_confidence < LOW_CONFIDENCE_THRESHOLD or coverage_ratio < 0.8)

        disclaimer = None
        if has_low_confidence:
            disclaimer = (
                "Notice: Some claims in this response have low grounding confidence against "
                f"{evidence_label}. Please verify details with original sources."
            )

        return {
            "citations": citations_list,
            "claims": verified_claims,
            "grounding_status": grounding_status,
            "grounding_confidence": round(avg_confidence, 3),
            "claim_coverage_ratio": round(coverage_ratio, 3),
            "total_claims_count": total_claims_count,
            "verified_claims_count": verified_claims_count,
            "skipped_claims_count": skipped_count,
            "unverified_reason": None,
            "has_low_confidence": has_low_confidence,
            "disclaimer": disclaimer,
            "has_contradiction": bool(contradicted_claims),
            "contradicted_claims": contradicted_claims,
            "grounding_method": "lexical" if sql_only_fast_path else ("lexical_fallback" if lexical_fallback else "embedding"),
        }


# Global CitationService instance
citation_service = CitationService()

