"""Lightweight dev/test-only JSON-backed MongoDB adapter (`localmongo://`).

Provides a zero-dependency in-memory/JSON-backed MongoDB client for local
development and CI testbed verification (`ENVIRONMENT != "production"`).
Strictly forbidden in production environments.
"""
from __future__ import annotations

import copy
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _ensure_non_production() -> None:
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        raise ValueError("localmongo:// URIs are forbidden in production")


def _parse_localmongo_uri(uri: str) -> Tuple[Path, str]:
    if not uri.startswith("localmongo://"):
        raise ValueError("Invalid localmongo:// URI")
    raw = uri[len("localmongo://"):]
    # Support localmongo://C:/path/file.json/db_name or localmongo:///path/file.json/db_name
    # or localmongo://path/to/file.json
    if raw.endswith(".json"):
        file_part = raw
        db_name = Path(raw).stem
    elif ".json/" in raw:
        idx = raw.index(".json/") + len(".json")
        file_part = raw[:idx]
        db_name = raw[idx + 1:].strip("/") or Path(file_part).stem
    else:
        raise ValueError("localmongo:// URI must point to a .json fixture file")
    # Handle leading slash on Windows paths like /C:/...
    if len(file_part) >= 3 and file_part[0] == "/" and file_part[2] == ":":
        file_part = file_part[1:]
    return Path(file_part), db_name


def _coerce_comparable(val: Any) -> Any:
    """Normalize ISO-8601 date strings and datetime objects for comparisons."""
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day, tzinfo=timezone.utc)
    if isinstance(val, str) and len(val) >= 10 and val[4:5] == "-" and val[7:8] == "-":
        try:
            iso = val.replace("Z", "+00:00")
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return val
    return val


def _get_nested(doc: Dict[str, Any], path: str) -> Any:
    cur: Any = doc
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _eval_expr(doc: Dict[str, Any], expr: Any) -> Any:
    if isinstance(expr, str):
        if expr.startswith("$"):
            return _get_nested(doc, expr[1:])
        return expr
    if isinstance(expr, dict) and len(expr) == 1:
        op, arg = next(iter(expr.items()))
        if op == "$ifNull" and isinstance(arg, list) and len(arg) == 2:
            val = _eval_expr(doc, arg[0])
            return val if val is not None else _eval_expr(doc, arg[1])
        if op in {"$add", "$multiply"} and isinstance(arg, list):
            vals = [_eval_expr(doc, a) or 0 for a in arg]
            if op == "$add":
                return sum(vals)
            res = 1
            for v in vals:
                res *= v
            return res
        if op in {"$subtract", "$divide"} and isinstance(arg, list) and len(arg) == 2:
            a = _eval_expr(doc, arg[0]) or 0
            b = _eval_expr(doc, arg[1]) or 0
            if op == "$subtract":
                return a - b
            return (a / b) if b != 0 else None
    return expr


def _matches_condition(value: Any, cond: Any) -> bool:
    if not isinstance(cond, dict) or not any(k.startswith("$") for k in cond):
        if isinstance(value, list) and not isinstance(cond, list):
            return cond in value
        return _coerce_comparable(value) == _coerce_comparable(cond)

    for op, target in cond.items():
        if op == "$eq":
            if isinstance(value, list) and not isinstance(target, list):
                if target not in value:
                    return False
            elif _coerce_comparable(value) != _coerce_comparable(target):
                return False
        elif op == "$ne":
            if _coerce_comparable(value) == _coerce_comparable(target):
                return False
        elif op == "$gt":
            if value is None or _coerce_comparable(value) <= _coerce_comparable(target):
                return False
        elif op == "$gte":
            if value is None or _coerce_comparable(value) < _coerce_comparable(target):
                return False
        elif op == "$lt":
            if value is None or _coerce_comparable(value) >= _coerce_comparable(target):
                return False
        elif op == "$lte":
            if value is None or _coerce_comparable(value) > _coerce_comparable(target):
                return False
        elif op == "$in":
            targets = [_coerce_comparable(t) for t in (target or [])]
            if isinstance(value, list):
                if not any(_coerce_comparable(v) in targets for v in value):
                    return False
            elif _coerce_comparable(value) not in targets:
                return False
        elif op == "$nin":
            targets = [_coerce_comparable(t) for t in (target or [])]
            if isinstance(value, list):
                if any(_coerce_comparable(v) in targets for v in value):
                    return False
            elif _coerce_comparable(value) in targets:
                return False
        elif op == "$exists":
            exists = value is not None
            if bool(target) != exists:
                return False
        elif op == "$regex":
            if value is None or not re.search(str(target), str(value)):
                return False
        elif op == "$not":
            if _matches_condition(value, target):
                return False
    return True


def _matches_filter(doc: Dict[str, Any], flt: Optional[Dict[str, Any]]) -> bool:
    if not flt:
        return True
    for key, val in flt.items():
        if key == "$and":
            if not all(_matches_filter(doc, sub) for sub in (val or [])):
                return False
        elif key == "$or":
            if not any(_matches_filter(doc, sub) for sub in (val or [])):
                return False
        else:
            doc_val = _get_nested(doc, key)
            if not _matches_condition(doc_val, val):
                return False
    return True


class LocalMongoCursor:
    """Minimal pymongo-compatible cursor for find() and aggregate()."""

    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = docs
        self._limit: Optional[int] = None

    def limit(self, n: int) -> "LocalMongoCursor":
        self._limit = int(n)
        return self

    def max_time_ms(self, _ms: int) -> "LocalMongoCursor":
        return self

    def close(self) -> None:
        return None

    def __iter__(self) -> Iterable[Dict[str, Any]]:
        items = self._docs[: self._limit] if self._limit is not None else self._docs
        return iter(copy.deepcopy(items))


class LocalMongoCollection:
    """Minimal pymongo-compatible Collection."""

    def __init__(self, name: str, docs: List[Dict[str, Any]]):
        self.name = name
        self._docs = docs

    def find(self, filter: Optional[Dict[str, Any]] = None, projection: Optional[Dict[str, Any]] = None) -> LocalMongoCursor:
        matched = [copy.deepcopy(d) for d in self._docs if _matches_filter(d, filter)]
        if projection:
            include_keys = {k for k, v in projection.items() if v}
            exclude_keys = {k for k, v in projection.items() if not v}
            projected = []
            for d in matched:
                if include_keys:
                    projected.append({k: v for k, v in d.items() if k in include_keys or k == "_id"})
                elif exclude_keys:
                    projected.append({k: v for k, v in d.items() if k not in exclude_keys})
                else:
                    projected.append(d)
            matched = projected
        return LocalMongoCursor(matched)

    def find_one(self, filter: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        for d in self._docs:
            if _matches_filter(d, filter):
                return copy.deepcopy(d)
        return None

    def count_documents(self, filter: Optional[Dict[str, Any]] = None, maxTimeMS: Optional[int] = None) -> int:
        return sum(1 for d in self._docs if _matches_filter(d, filter))

    def insert_many(self, docs: List[Dict[str, Any]]) -> None:
        self._docs.extend(copy.deepcopy(docs))

    def aggregate(
        self,
        pipeline: List[Dict[str, Any]],
        maxTimeMS: Optional[int] = None,
        allowDiskUse: bool = False,
    ) -> LocalMongoCursor:
        docs: List[Dict[str, Any]] = [copy.deepcopy(d) for d in self._docs]
        for stage in pipeline:
            if len(stage) != 1:
                raise ValueError(f"Invalid pipeline stage: {stage}")
            kind, spec = next(iter(stage.items()))

            if kind == "$match":
                docs = [d for d in docs if _matches_filter(d, spec)]

            elif kind == "$unwind":
                path = spec["path"] if isinstance(spec, dict) else spec
                preserve_null = bool(spec.get("preserveNullAndEmptyArrays", False)) if isinstance(spec, dict) else False
                field = path[1:] if isinstance(path, str) and path.startswith("$") else str(path)
                unwound: List[Dict[str, Any]] = []
                for d in docs:
                    val = _get_nested(d, field)
                    if isinstance(val, list) and val:
                        for item in val:
                            nd = copy.deepcopy(d)
                            nd[field] = item
                            unwound.append(nd)
                    elif preserve_null:
                        nd = copy.deepcopy(d)
                        nd[field] = None
                        unwound.append(nd)
                docs = unwound

            elif kind == "$group":
                id_spec = spec.get("_id")
                groups: Dict[Any, List[Dict[str, Any]]] = {}
                for d in docs:
                    if isinstance(id_spec, dict):
                        key = tuple((k, _eval_expr(d, v)) for k, v in id_spec.items())
                    else:
                        key = _eval_expr(d, id_spec)
                    groups.setdefault(key, []).append(d)

                out_docs: List[Dict[str, Any]] = []
                for key, group_rows in groups.items():
                    if isinstance(id_spec, dict):
                        row_out: Dict[str, Any] = {"_id": dict(key)}
                    else:
                        row_out = {"_id": key}
                    for field_name, acc in spec.items():
                        if field_name == "_id":
                            continue
                        if isinstance(acc, dict) and len(acc) == 1:
                            acc_op, acc_arg = next(iter(acc.items()))
                            if acc_op == "$sum":
                                if acc_arg == 1:
                                    row_out[field_name] = len(group_rows)
                                else:
                                    row_out[field_name] = sum(
                                        v for v in (_eval_expr(r, acc_arg) for r in group_rows) if isinstance(v, (int, float))
                                    )
                            elif acc_op == "$avg":
                                vals = [v for v in (_eval_expr(r, acc_arg) for r in group_rows) if isinstance(v, (int, float))]
                                row_out[field_name] = (sum(vals) / len(vals)) if vals else None
                            elif acc_op == "$min":
                                vals = [v for v in (_eval_expr(r, acc_arg) for r in group_rows) if v is not None]
                                row_out[field_name] = min(vals) if vals else None
                            elif acc_op == "$max":
                                vals = [v for v in (_eval_expr(r, acc_arg) for r in group_rows) if v is not None]
                                row_out[field_name] = max(vals) if vals else None
                            elif acc_op == "$count":
                                row_out[field_name] = len(group_rows)
                    out_docs.append(row_out)
                docs = out_docs

            elif kind == "$project":
                projected: List[Dict[str, Any]] = []
                for d in docs:
                    out: Dict[str, Any] = {}
                    for k, v in spec.items():
                        if v == 1 or v is True:
                            if k in d:
                                out[k] = d[k]
                        elif v == 0 or v is False:
                            continue
                        else:
                            out[k] = _eval_expr(d, v)
                    projected.append(out)
                docs = projected

            elif kind == "$sort":
                for field_name, direction in reversed(list(spec.items())):
                    docs.sort(
                        key=lambda d, fn=field_name: (d.get(fn) is None, _coerce_comparable(d.get(fn)) or ""),
                        reverse=(int(direction) < 0),
                    )

            elif kind == "$limit":
                docs = docs[: int(spec)]

            elif kind == "$count":
                docs = [{str(spec): len(docs)}] if docs else [{str(spec): 0}]

            else:
                raise ValueError(f"Unsupported localmongo stage: {kind}")

        return LocalMongoCursor(docs)


class LocalMongoDatabase:
    """Minimal pymongo-compatible Database."""

    def __init__(self, name: str, collections: Dict[str, List[Dict[str, Any]]]):
        self.name = name
        self._collections = {
            cname: LocalMongoCollection(cname, copy.deepcopy(cdocs))
            for cname, cdocs in collections.items()
        }

    def list_collection_names(self) -> List[str]:
        return list(self._collections.keys())

    def __getitem__(self, name: str) -> LocalMongoCollection:
        if name not in self._collections:
            self._collections[name] = LocalMongoCollection(name, [])
        return self._collections[name]


class LocalMongoClient:
    """Minimal pymongo-compatible MongoClient backed by a local JSON fixture."""

    def __init__(self, uri: str):
        _ensure_non_production()
        self.file_path, self.default_db_name = _parse_localmongo_uri(uri)
        if not self.file_path.exists():
            raise FileNotFoundError(f"localmongo fixture not found: {self.file_path}")
        payload = json.loads(self.file_path.read_text(encoding="utf-8"))
        # Payload can be {"databases": {db: {coll: [...]}}} or {"collections": {coll: [...]}}
        self._databases: Dict[str, LocalMongoDatabase] = {}
        if "databases" in payload and isinstance(payload["databases"], dict):
            for db_name, colls in payload["databases"].items():
                self._databases[db_name] = LocalMongoDatabase(db_name, colls)
        else:
            colls = payload.get("collections", payload)
            self._databases[self.default_db_name] = LocalMongoDatabase(self.default_db_name, colls)

    def get_default_database(self) -> LocalMongoDatabase:
        if self.default_db_name in self._databases:
            return self._databases[self.default_db_name]
        first = next(iter(self._databases.values()))
        return first

    def __getitem__(self, name: str) -> LocalMongoDatabase:
        if name not in self._databases:
            self._databases[name] = LocalMongoDatabase(name, {})
        return self._databases[name]

    def close(self) -> None:
        return None
