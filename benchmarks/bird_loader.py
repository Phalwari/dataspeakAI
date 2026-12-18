"""BIRD-SQL Mini-Dev dataset loader and read-only SQLite sandbox bridge."""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Sequence

import httpx

_BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

import models  # noqa: E402
from services.erd_service import validate_sqlite_path_security  # noqa: E402

HF_DATASET_REPO = "birdsql/bird_mini_dev"
HF_BASE_URL = f"https://huggingface.co/datasets/{HF_DATASET_REPO}/resolve/main"
_JSON_CANDIDATE_PATHS = (
    "mini_dev_sqlite.json",
    "minidev/MINIDEV/mini_dev_sqlite.json",
)
_SQLITE_CANDIDATE_TEMPLATES = (
    "dev_databases/{db_id}/{db_id}.sqlite",
    "minidev/MINIDEV/dev_databases/{db_id}/{db_id}.sqlite",
)


@dataclass
class BirdQuestion:
    """Single BIRD-SQL Mini-Dev evaluation question bound to a local SQLite file."""

    question_id: int
    db_id: str
    question: str
    evidence: str
    golden_sql: str
    difficulty: str
    sqlite_path: Path


def _validate_safe_db_id(db_id: str) -> str:
    cleaned = str(db_id or "").strip()
    if not cleaned or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValueError(f"Unsafe or empty BIRD db_id: {db_id!r}")
    return cleaned


def _validate_sqlite_file_before_session(sqlite_path: Path) -> Path:
    raw_str = str(sqlite_path)
    normalized_parts = raw_str.replace("\\", "/").split("/")
    if not raw_str.strip() or ".." in raw_str or ".." in sqlite_path.parts or ".." in normalized_parts:
        raise ValueError(f"Directory traversal ('..') is strictly prohibited in SQLite path: {raw_str!r}")
    if not sqlite_path.is_file():
        raise FileNotFoundError(f"SQLite database file not found at path: {sqlite_path}")
    resolved = sqlite_path.resolve()
    if ".." in str(resolved):
        raise ValueError(f"Resolved SQLite path contains '..': {resolved}")
    validate_sqlite_path_security(str(resolved))
    return resolved


def _download_first_available(urls: Sequence[str], target_path: Path, description: str) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    last_status: int | None = None
    for url in urls:
        try:
            response = httpx.get(url, follow_redirects=True, timeout=60.0)
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Failed to download {description} from Hugging Face ({HF_DATASET_REPO}) "
                f"while offline or unreachable: {exc}. Populate {target_path} manually or pass allow_download=False."
            ) from exc

        if response.status_code == 200:
            target_path.write_bytes(response.content)
            return
        last_status = response.status_code

    raise RuntimeError(
        f"Failed to download {description} from Hugging Face ({HF_DATASET_REPO}): "
        f"HTTP {last_status}. Populate {target_path} manually."
    )


def _ensure_mini_dev_json(cache_root: Path, *, allow_download: bool) -> List[Dict[str, Any]]:
    json_path = cache_root / "mini_dev_sqlite.json"
    if not json_path.is_file():
        if not allow_download:
            raise FileNotFoundError(
                f"BIRD Mini-Dev metadata not found at {json_path} and allow_download=False."
            )
        urls = [f"{HF_BASE_URL}/{rel}" for rel in _JSON_CANDIDATE_PATHS]
        _download_first_available(urls, json_path, "mini_dev_sqlite.json")

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError(f"Expected JSON list in {json_path}, got {type(payload).__name__}")
    return payload


def _ensure_sqlite_db(cache_root: Path, db_id: str, *, allow_download: bool) -> Path:
    safe_db_id = _validate_safe_db_id(db_id)
    sqlite_path = cache_root / "dev_databases" / safe_db_id / f"{safe_db_id}.sqlite"
    if not sqlite_path.is_file():
        if not allow_download:
            raise FileNotFoundError(
                f"BIRD Mini-Dev SQLite file not found at {sqlite_path} and allow_download=False."
            )
        urls = [f"{HF_BASE_URL}/{tpl.format(db_id=safe_db_id)}" for tpl in _SQLITE_CANDIDATE_TEMPLATES]
        _download_first_available(urls, sqlite_path, f"SQLite database '{safe_db_id}'")

    return sqlite_path.resolve()


def _stratified_sample(
    rows: Sequence[Dict[str, Any]],
    *,
    limit: int,
    seed: int,
) -> List[Dict[str, Any]]:
    if limit < 0:
        raise ValueError("limit must be non-negative")
    if limit == 0 or not rows:
        return []

    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        db_id = _validate_safe_db_id(str(row.get("db_id", "")))
        buckets[db_id].append(row)

    rng = random.Random(seed)
    db_ids = sorted(buckets.keys())
    rng.shuffle(db_ids)

    for db_id in db_ids:
        buckets[db_id].sort(
            key=lambda item: (
                int(item["question_id"]) if item.get("question_id") is not None else 0,
                str(item.get("question", "")),
            )
        )
        rng.shuffle(buckets[db_id])

    selected: List[Dict[str, Any]] = []
    round_idx = 0
    while len(selected) < limit:
        added_in_round = False
        for db_id in db_ids:
            if round_idx < len(buckets[db_id]):
                selected.append(buckets[db_id][round_idx])
                added_in_round = True
                if len(selected) >= limit:
                    break
        if not added_in_round:
            break
        round_idx += 1

    return selected


def load_bird_mini_dev(
    cache_dir: Path,
    *,
    limit: int = 50,
    seed: int = 42,
    allow_download: bool = True,
) -> List[BirdQuestion]:
    """Load a deterministic stratified sample of BIRD-SQL Mini-Dev SQLite questions."""
    cache_root = Path(cache_dir)
    rows = _ensure_mini_dev_json(cache_root, allow_download=allow_download)
    sampled_rows = _stratified_sample(rows, limit=limit, seed=seed)

    resolved_dbs: Dict[str, Path] = {}
    questions: List[BirdQuestion] = []
    for idx, row in enumerate(sampled_rows):
        db_id = _validate_safe_db_id(str(row.get("db_id", "")))
        if db_id not in resolved_dbs:
            resolved_dbs[db_id] = _ensure_sqlite_db(
                cache_root, db_id, allow_download=allow_download
            )

        questions.append(
            BirdQuestion(
                question_id=int(row["question_id"]) if row.get("question_id") is not None else idx,
                db_id=db_id,
                question=str(row.get("question", "")),
                evidence=str(row.get("evidence") or ""),
                golden_sql=str(row.get("SQL") or row.get("sql") or ""),
                difficulty=str(row.get("difficulty") or "unknown"),
                sqlite_path=resolved_dbs[db_id],
            )
        )
    return questions


def register_bird_connections(
    db_session: Any,
    tenant_id: int,
    questions: Sequence[BirdQuestion],
) -> Dict[str, Any]:
    """Validate SQLite paths strictly before registering/reusing read-only DatabaseConnection rows."""
    validated_paths: Dict[str, Path] = {}
    for q in questions:
        safe_db_id = _validate_safe_db_id(q.db_id)
        resolved = _validate_sqlite_file_before_session(Path(q.sqlite_path))
        existing_path = validated_paths.get(safe_db_id)
        if existing_path is not None and existing_path != resolved:
            raise ValueError(
                f"Conflicting SQLite paths for db_id '{safe_db_id}': {existing_path} vs {resolved}"
            )
        validated_paths[safe_db_id] = resolved

    if not validated_paths:
        return {}

    connections: Dict[str, Any] = {}
    for db_id, resolved_path in validated_paths.items():
        conn_name = f"bird_{db_id}"
        conn = (
            db_session.query(models.DatabaseConnection)
            .filter(
                models.DatabaseConnection.tenant_id == tenant_id,
                models.DatabaseConnection.name == conn_name,
                models.DatabaseConnection.db_type == "sqlite",
            )
            .first()
        )
        if conn is None:
            conn = models.DatabaseConnection(
                tenant_id=tenant_id,
                name=conn_name,
                db_type="sqlite",
                database=str(resolved_path),
                description=f"BIRD-SQL Mini-Dev read-only SQLite benchmark database ({db_id})",
                status="connected",
            )
            db_session.add(conn)
        else:
            conn.database = str(resolved_path)
            conn.status = "connected"
        connections[db_id] = conn

    db_session.commit()
    for conn in connections.values():
        db_session.refresh(conn)
    return connections
