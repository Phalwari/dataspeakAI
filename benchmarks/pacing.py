"""Lightweight pacing and transient-cooldown retry helpers for live benchmark runs."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional, TypeVar

T = TypeVar("T")

_BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))


def get_query_pace_seconds(default: float = 1.0) -> float:
    raw = os.getenv("EVAL_QUERY_PACE_SECONDS", "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


def pace_between_queries(mode: str, seconds: Optional[float] = None) -> None:
    """Sleep briefly between live LLM benchmark requests to avoid RPM burst 429s."""
    if mode != "full":
        return
    delay = get_query_pace_seconds() if seconds is None else max(0.0, seconds)
    if delay > 0:
        time.sleep(delay)


def clear_llm_cooldowns() -> None:
    """Clear in-process LLMGateway key cooldowns before a paced retry."""
    try:
        from services import llm_generation_service

        llm_generation_service._key_cooldowns.clear()
    except Exception:
        pass


def retry_once_on_quota(
    fn: Callable[[], T],
    is_quota: Callable[[T], bool],
    *,
    mode: str,
    wait_s: float = 10.0,
) -> T:
    """Run fn(); in full mode, if result indicates Quota/outage, clear cooldowns, wait, and retry once."""
    result = fn()
    if mode != "full" or not is_quota(result):
        return result
    clear_llm_cooldowns()
    if wait_s > 0:
        time.sleep(wait_s)
    return fn()
