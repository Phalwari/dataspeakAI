"""Pre-flight WarehouseCostGuard (SI-2.1-B).

Parses dialect-native EXPLAIN / dry-run estimates across BigQuery, Snowflake,
Redshift/Postgres, ClickHouse, and Databricks before execute_safe_sql() runs.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from services.connection_factory import CLOUD_WAREHOUSE_DIALECTS

DEFAULT_MAX_BYTES_SCANNED = 1_073_741_824  # 1 GiB fallback when DatabaseConnection.max_bytes_scanned is NULL


class WarehouseCostLimitExceeded(ValueError):
    """Raised when a query's estimated scan exceeds the cap or fails closed under block_all_unestimated."""

    def __init__(
        self,
        message: str,
        *,
        estimated_bytes: Optional[int],
        cap_bytes: int,
        dialect: str,
        suggestion: str = "Add a date or partition filter and select only required columns instead of SELECT *.",
    ):
        super().__init__(message)
        self.estimated_bytes = estimated_bytes
        self.cap_bytes = cap_bytes
        self.dialect = dialect
        self.suggestion = suggestion


@dataclass
class CostCheckResult:
    allowed: bool
    estimated_bytes: Optional[int]
    cap_bytes: int
    dialect: str
    mode: str
    source: str
    message: Optional[str] = None


def _resolve_default_cap_bytes() -> int:
    raw = os.getenv("WAREHOUSE_DEFAULT_MAX_BYTES_SCANNED", "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_MAX_BYTES_SCANNED


def _resolve_guard_mode(explicit_mode: Optional[str] = None) -> str:
    mode = (explicit_mode or os.getenv("WAREHOUSE_COST_GUARD_MODE", "enforce")).strip().lower()
    if mode in ("enforce", "block_all_unestimated", "disabled"):
        return mode
    return "enforce"


class WarehouseCostGuard:
    """Estimates cloud warehouse scan bytes pre-execution and enforces configured caps."""

    @classmethod
    def parse_estimate(cls, dialect: str, explain_payload: Any) -> Optional[int]:
        """Parse estimated bytes scanned from a dialect-native EXPLAIN / dry-run payload."""
        if explain_payload is None:
            return None
        d = (dialect or "").strip().lower()

        if isinstance(explain_payload, (int, float)) and not isinstance(explain_payload, bool):
            return max(0, int(explain_payload))

        if isinstance(explain_payload, str):
            text_val = explain_payload.strip()
            if not text_val:
                return None
            # Attempt JSON parse first
            if text_val.startswith("{") or text_val.startswith("["):
                try:
                    return cls.parse_estimate(d, json.loads(text_val))
                except Exception:
                    pass
            # ClickHouse EXPLAIN ESTIMATE or generic text fallback
            m_bytes = re.search(r"bytes[:=]\s*(\d+)", text_val, flags=re.IGNORECASE)
            if m_bytes:
                return int(m_bytes.group(1))
            m_est = re.search(r"estimated[_\s]?bytes[:=]\s*(\d+)", text_val, flags=re.IGNORECASE)
            if m_est:
                return int(m_est.group(1))
            return None

        if isinstance(explain_payload, list) and explain_payload:
            return cls.parse_estimate(d, explain_payload[0])

        if isinstance(explain_payload, dict):
            # Normalized keys used by tests & wrappers
            for key in ("estimated_bytes", "estimated_bytes_scanned", "estimatedBytes", "bytes_scanned"):
                if key in explain_payload and explain_payload[key] is not None:
                    return max(0, int(explain_payload[key]))
            # BigQuery dry_run=True
            if "totalBytesProcessed" in explain_payload and explain_payload["totalBytesProcessed"] is not None:
                return max(0, int(explain_payload["totalBytesProcessed"]))
            # Snowflake EXPLAIN USING JSON
            global_stats = explain_payload.get("GlobalStats")
            if isinstance(global_stats, dict) and global_stats.get("bytesAssigned") is not None:
                return max(0, int(global_stats["bytesAssigned"]))
            # Redshift / Postgres EXPLAIN (FORMAT JSON)
            plan = explain_payload.get("Plan")
            if isinstance(plan, dict):
                rows = plan.get("Plan Rows")
                width = plan.get("Plan Width")
                if rows is not None and width is not None:
                    return max(0, int(float(rows) * float(width)))

        return None

    @classmethod
    def estimate_and_check(
        cls,
        db_conn: Any,
        sql_query: str,
        *,
        dialect: Optional[str] = None,
        explain_fn: Optional[Callable[[str], Any]] = None,
        explain_payload: Any = None,
        mode: Optional[str] = None,
    ) -> CostCheckResult:
        """Evaluate query scan cost against db_conn.max_bytes_scanned (or 1 GiB fallback)."""
        resolved_dialect = str(dialect or getattr(db_conn, "db_type", "") or "").strip().lower()
        resolved_mode = _resolve_guard_mode(mode)
        raw_cap = getattr(db_conn, "max_bytes_scanned", None)
        cap_bytes = int(raw_cap) if raw_cap is not None and int(raw_cap) > 0 else _resolve_default_cap_bytes()

        if resolved_mode == "disabled":
            return CostCheckResult(
                allowed=True,
                estimated_bytes=None,
                cap_bytes=cap_bytes,
                dialect=resolved_dialect,
                mode=resolved_mode,
                source="bypassed",
            )

        is_warehouse = resolved_dialect in CLOUD_WAREHOUSE_DIALECTS
        payload = explain_payload
        explain_err: Optional[Exception] = None
        if payload is None and explain_fn is not None:
            try:
                payload = explain_fn(sql_query)
            except Exception as exc:
                explain_err = exc

        estimated_bytes = cls.parse_estimate(resolved_dialect, payload)

        if explain_err is not None or (estimated_bytes is None and is_warehouse):
            if resolved_mode == "block_all_unestimated":
                raise WarehouseCostLimitExceeded(
                    f"WarehouseCostGuard blocked unestimated {resolved_dialect} query (fail-closed mode).",
                    estimated_bytes=None,
                    cap_bytes=cap_bytes,
                    dialect=resolved_dialect,
                )
            return CostCheckResult(
                allowed=True,
                estimated_bytes=None,
                cap_bytes=cap_bytes,
                dialect=resolved_dialect,
                mode=resolved_mode,
                source="unestimated_allowed" if explain_err is None else "explain_error_allowed",
                message=str(explain_err) if explain_err else None,
            )

        if estimated_bytes is not None and estimated_bytes > cap_bytes:
            raise WarehouseCostLimitExceeded(
                f"Estimated scan {estimated_bytes:,} bytes exceeds cap of {cap_bytes:,} bytes for {resolved_dialect}.",
                estimated_bytes=estimated_bytes,
                cap_bytes=cap_bytes,
                dialect=resolved_dialect,
            )

        return CostCheckResult(
            allowed=True,
            estimated_bytes=estimated_bytes,
            cap_bytes=cap_bytes,
            dialect=resolved_dialect,
            mode=resolved_mode,
            source="estimate" if estimated_bytes is not None else "non_warehouse",
        )
