"""Typed per-request EngineTrace telemetry contract and builder (Phase CE-0).

Captures stage timings, routing decisions, cache hits, guardrail triggers,
abstentions, and token usage without persisting raw PII, SQL rows, or secrets.
"""
from __future__ import annotations

import re
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

from pydantic import BaseModel, ConfigDict, Field


_PII_SCRUB_PATTERNS = [
    (re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"), "[REDACTED_SSN]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\d)"), "[REDACTED_PHONE]"),
    (re.compile(r"(?:sk-|pk_live_|gho_|ghp_|AIza)[A-Za-z0-9_\-]{8,}"), "[REDACTED_SECRET]"),
]


def _scrub_text(value: str) -> str:
    out = value
    for pattern, repl in _PII_SCRUB_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def _scrub_value(value: Any) -> Any:
    if isinstance(value, str):
        return _scrub_text(value)
    if isinstance(value, dict):
        return {str(k): _scrub_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_value(v) for v in value]
    return value


_SAFE_STEP_FIELDS = (
    "step",
    "tool",
    "status",
    "summary",
    "duration_ms",
    "args",
    "sql_query",
    "doc_hits",
    "row_count",
)


class EngineTrace(BaseModel):
    """Structured per-request telemetry persisted in Message.metadata_json['engine_trace']."""

    model_config = ConfigDict(extra="ignore")

    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    route_type: str = "conversational"
    fast_path: bool = True
    react_steps: int = 0
    step_trace: List[Dict[str, Any]] = Field(default_factory=list)
    partial_synthesis: bool = False
    router_ms: float = 0.0
    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0
    sql_ms: float = 0.0
    mongo_ms: float = 0.0
    grounding_ms: float = 0.0
    total_ms: float = 0.0
    cache_hit: bool = False
    guardrails_triggered: List[str] = Field(default_factory=list)
    abstained: bool = False
    token_usage: Dict[str, int] = Field(
        default_factory=lambda: {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    )


class EngineTraceBuilder:
    """Mutable per-request accumulator that emits a sanitized EngineTrace."""

    _ALLOWED_STAGES = {"router_ms", "retrieval_ms", "rerank_ms", "sql_ms", "mongo_ms", "grounding_ms"}

    def __init__(self, request_id: Optional[str] = None, route_type: str = "conversational"):
        self._start = time.monotonic()
        self.request_id = request_id or str(uuid.uuid4())
        self.route_type = route_type
        self.fast_path = True
        self.react_steps = 0
        self.step_trace: List[Dict[str, Any]] = []
        self.partial_synthesis: bool = False
        self.timings: Dict[str, float] = {k: 0.0 for k in self._ALLOWED_STAGES}
        self.cache_hit = False
        self.guardrails_triggered: List[str] = []
        self.abstained = False
        self.token_usage: Dict[str, int] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }

    def set_route(self, route_type: str, fast_path: bool = True, react_steps: int = 0) -> None:
        self.route_type = _scrub_text(str(route_type or "conversational"))
        self.fast_path = bool(fast_path)
        self.react_steps = max(0, int(react_steps))

    def set_step_trace(self, steps: List[Dict[str, Any]], partial_synthesis: bool = False) -> None:
        sanitized: List[Dict[str, Any]] = []
        for raw in steps or []:
            if hasattr(raw, "model_dump"):
                raw_dict = raw.model_dump()
            elif isinstance(raw, dict):
                raw_dict = raw
            else:
                continue
            entry: Dict[str, Any] = {}
            for field in _SAFE_STEP_FIELDS:
                if field in raw_dict and raw_dict[field] is not None:
                    entry[field] = _scrub_value(raw_dict[field])
            sanitized.append(entry)
        self.step_trace = sanitized
        self.partial_synthesis = bool(partial_synthesis)

    def record_stage(self, stage_field: str, elapsed_ms: float) -> None:
        if stage_field in self._ALLOWED_STAGES:
            self.timings[stage_field] = round(max(0.0, float(elapsed_ms)), 2)

    @contextmanager
    def stage(self, stage_field: str) -> Iterator[None]:
        t0 = time.monotonic()
        try:
            yield
        finally:
            self.record_stage(stage_field, (time.monotonic() - t0) * 1000.0)

    def add_guardrail(self, code: str) -> None:
        clean = _scrub_text(str(code).strip())
        if clean and clean not in self.guardrails_triggered:
            self.guardrails_triggered.append(clean)

    def set_abstained(self, abstained: bool = True) -> None:
        self.abstained = bool(abstained)

    def set_cache_hit(self, hit: bool = True) -> None:
        self.cache_hit = bool(hit)

    def set_tokens(self, input_tokens: int = 0, output_tokens: int = 0) -> None:
        inp = max(0, int(input_tokens or 0))
        out = max(0, int(output_tokens or 0))
        self.token_usage = {
            "input_tokens": inp,
            "output_tokens": out,
            "total_tokens": inp + out,
        }

    def build(self) -> EngineTrace:
        total_ms = round(max(0.0, (time.monotonic() - self._start) * 1000.0), 2)
        return EngineTrace(
            request_id=_scrub_text(self.request_id),
            route_type=_scrub_text(self.route_type),
            fast_path=self.fast_path,
            react_steps=self.react_steps,
            step_trace=list(self.step_trace),
            partial_synthesis=self.partial_synthesis,
            router_ms=self.timings["router_ms"],
            retrieval_ms=self.timings["retrieval_ms"],
            rerank_ms=self.timings["rerank_ms"],
            sql_ms=self.timings["sql_ms"],
            mongo_ms=self.timings["mongo_ms"],
            grounding_ms=self.timings["grounding_ms"],
            total_ms=total_ms,
            cache_hit=self.cache_hit,
            guardrails_triggered=[_scrub_text(g) for g in self.guardrails_triggered],
            abstained=self.abstained,
            token_usage=dict(self.token_usage),
        )

    def to_safe_dict(self) -> Dict[str, Any]:
        return self.build().model_dump()
