"""Core benchmark dataclasses, golden CSV loader, and Azure OpenAI preflight checks."""
from __future__ import annotations

import csv
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import dotenv_values


AZURE_REQUIRED_KEYS = (
    "AZURE_OPENAI_ENDPOINT",
    "AZURE_OPENAI_API_KEY",
    "AZURE_OPENAI_DEPLOYMENT",
    "AZURE_OPENAI_FAST_DEPLOYMENT",
    "AZURE_OPENAI_API_VERSION",
)

REQUIRED_CSV_COLUMNS = (
    "Category",
    "Question",
    "Expected Correct Answer",
    "Expected Source",
)


@dataclass
class GoldenCase:
    """Single golden benchmark evaluation case loaded from CSV."""

    case_id: str
    category: str
    question: str
    expected_answer: str
    expected_source: str
    tenant_slug: str = "northstar"
    target_db: Optional[str] = None
    golden_sql: Optional[str] = None
    expected_doc: Optional[str] = None
    expected_page: Optional[int] = None


@dataclass
class CaseResult:
    """Outcome of executing a single evaluation case inside a pillar."""

    case_id: str
    pillar: int
    question: str
    actual_answer: str
    expected_answer: str
    passed: bool
    skipped: bool = False
    latency_s: float = 0.0
    failure_reason: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize this case result into a JSON-compatible dictionary."""
        return asdict(self)


@dataclass
class AuditTrapResult:
    """Result of an architectural audit trap check."""

    trap_id: int
    name: str
    status: str
    details: str
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize this audit trap result into a JSON-compatible dictionary."""
        return asdict(self)


@dataclass
class PillarResult:
    """Aggregated evaluation outcome for a single benchmark pillar."""

    pillar: int
    name: str
    status: str
    metrics: Dict[str, Any]
    cases: List[CaseResult]
    summary: str

    def to_dict(self) -> Dict[str, Any]:
        """Serialize this pillar result into a JSON-compatible dictionary."""
        return {
            "pillar": self.pillar,
            "name": self.name,
            "status": self.status,
            "metrics": self.metrics,
            "cases": [case.to_dict() for case in self.cases],
            "summary": self.summary,
        }


@dataclass
class BenchmarkReport:
    """Top-level report combining all pillar and audit-trap results."""

    version: str
    mode: str
    timestamp_utc: str
    model_name: str
    overall_status: str
    pillars: List[PillarResult]
    audit_traps: List[AuditTrapResult]

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the full benchmark report into a JSON-compatible dictionary."""
        return {
            "version": self.version,
            "mode": self.mode,
            "timestamp_utc": self.timestamp_utc,
            "model_name": self.model_name,
            "overall_status": self.overall_status,
            "pillars": [pillar.to_dict() for pillar in self.pillars],
            "audit_traps": [trap.to_dict() for trap in self.audit_traps],
        }


def _optional_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def load_golden_csv(path: Path) -> List[GoldenCase]:
    """Load and validate a 4-column or extended golden evaluation CSV."""
    csv_path = Path(path)
    cases: List[GoldenCase] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Empty CSV or missing header row: {csv_path}")

        stripped_headers = [h.strip() for h in reader.fieldnames]
        reader.fieldnames = stripped_headers
        missing_cols = [col for col in REQUIRED_CSV_COLUMNS if col not in stripped_headers]
        if missing_cols:
            raise ValueError(f"Missing required CSV column(s): {', '.join(missing_cols)}")

        for raw_row in reader:
            cleaned_row = {
                k.strip(): (v.strip() if v is not None else "")
                for k, v in raw_row.items()
                if k is not None
            }
            if not any(cleaned_row.values()):
                continue

            for req_col in REQUIRED_CSV_COLUMNS:
                if not cleaned_row.get(req_col):
                    raise ValueError(
                        f"Row {len(cases) + 1} in {csv_path} is missing value for '{req_col}'"
                    )

            idx = len(cases) + 1
            case_id = _optional_str(cleaned_row.get("Case_ID")) or f"GOLDEN-{idx:02d}"
            tenant_slug = _optional_str(cleaned_row.get("Tenant_Slug")) or "northstar"
            page_raw = _optional_str(cleaned_row.get("Expected_Page"))
            expected_page = int(page_raw) if page_raw is not None else None

            cases.append(
                GoldenCase(
                    case_id=case_id,
                    category=cleaned_row["Category"],
                    question=cleaned_row["Question"],
                    expected_answer=cleaned_row["Expected Correct Answer"],
                    expected_source=cleaned_row["Expected Source"],
                    tenant_slug=tenant_slug,
                    target_db=_optional_str(cleaned_row.get("Target_DB")),
                    golden_sql=_optional_str(cleaned_row.get("Golden_SQL")),
                    expected_doc=_optional_str(cleaned_row.get("Expected_Doc")),
                    expected_page=expected_page,
                )
            )
    return cases


def preflight_azure_env(mode: str, env_file: Optional[Path] = None) -> Dict[str, str]:
    """Validate Azure OpenAI credentials in 'full' mode without mutating os.environ."""
    normalized_mode = mode.strip().lower()
    if normalized_mode == "deterministic":
        return {}
    if normalized_mode != "full":
        raise ValueError(f"Unsupported benchmark mode '{mode}'. Expected 'deterministic' or 'full'.")

    target_env_file = Path("backend/.env") if env_file is None else Path(env_file)
    file_values = dotenv_values(target_env_file) if target_env_file.exists() else {}

    resolved: Dict[str, str] = {}
    missing: List[str] = []
    for key in AZURE_REQUIRED_KEYS:
        env_val = os.environ.get(key)
        if env_val is not None and env_val.strip():
            resolved[key] = env_val.strip()
            continue

        file_val = file_values.get(key)
        if file_val is not None and str(file_val).strip():
            resolved[key] = str(file_val).strip()
            continue

        missing.append(key)

    if missing:
        raise RuntimeError(
            "Missing required Azure OpenAI credentials for --mode full: "
            + ", ".join(missing)
        )

    return resolved
