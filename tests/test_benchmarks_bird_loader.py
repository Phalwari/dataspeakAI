import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from benchmarks.bird_loader import (
    BirdQuestion,
    load_bird_mini_dev,
    register_bird_connections,
)


def _create_dummy_sqlite(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY);")
        conn.commit()
    finally:
        conn.close()


def test_load_bird_mini_dev_stratified_local_cache(tmp_path: Path):
    cache_dir = tmp_path / "bird_mini_dev"
    (cache_dir / "dev_databases" / "db_a").mkdir(parents=True)
    (cache_dir / "dev_databases" / "db_b").mkdir(parents=True)
    for name in ("db_a", "db_b"):
        _create_dummy_sqlite(cache_dir / "dev_databases" / name / f"{name}.sqlite")
    rows = [
        {
            "question_id": i,
            "db_id": "db_a" if i % 2 == 0 else "db_b",
            "question": f"Q{i}",
            "evidence": "hint",
            "SQL": "SELECT 1",
            "difficulty": "simple",
        }
        for i in range(10)
    ]
    (cache_dir / "mini_dev_sqlite.json").write_text(json.dumps(rows), encoding="utf-8")

    selected = load_bird_mini_dev(cache_dir, limit=4, seed=42, allow_download=False)

    assert len(selected) == 4
    assert {q.db_id for q in selected} == {"db_a", "db_b"}
    assert all(q.sqlite_path.is_absolute() and ".." not in str(q.sqlite_path) for q in selected)
    assert all(isinstance(q, BirdQuestion) for q in selected)


def test_load_bird_mini_dev_deterministic_round_robin_stratification(tmp_path: Path):
    cache_dir = tmp_path / "bird_mini_dev"
    for name in ("alpha", "beta", "gamma"):
        _create_dummy_sqlite(cache_dir / "dev_databases" / name / f"{name}.sqlite")
    rows = []
    qid = 1
    for name in ("alpha", "beta", "gamma"):
        for _ in range(4):
            rows.append(
                {
                    "question_id": qid,
                    "db_id": name,
                    "question": f"Question {qid} on {name}",
                    "evidence": "",
                    "SQL": f"SELECT {qid}",
                    "difficulty": "moderate",
                }
            )
            qid += 1
    (cache_dir / "mini_dev_sqlite.json").write_text(json.dumps(rows), encoding="utf-8")

    first = load_bird_mini_dev(cache_dir, limit=6, seed=42, allow_download=False)
    second = load_bird_mini_dev(cache_dir, limit=6, seed=42, allow_download=False)

    assert first == second
    assert len(first) == 6
    counts = {db: sum(1 for q in first if q.db_id == db) for db in ("alpha", "beta", "gamma")}
    assert counts == {"alpha": 2, "beta": 2, "gamma": 2}


def test_load_bird_mini_dev_missing_cache_allow_download_false_raises(tmp_path: Path):
    cache_dir = tmp_path / "missing_bird"
    with pytest.raises(FileNotFoundError):
        load_bird_mini_dev(cache_dir, limit=5, seed=42, allow_download=False)


def test_load_bird_mini_dev_offline_download_raises_clear_runtime_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def _failing_get(*args, **kwargs):
        raise httpx.ConnectError("Network unreachable")

    monkeypatch.setattr(httpx, "get", _failing_get)
    cache_dir = tmp_path / "offline_bird"
    with pytest.raises(RuntimeError, match="offline|download|birdsql/bird_mini_dev"):
        load_bird_mini_dev(cache_dir, limit=2, seed=42, allow_download=True)


def test_load_bird_mini_dev_downloads_missing_files_via_httpx(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src_sqlite = tmp_path / "src.sqlite"
    _create_dummy_sqlite(src_sqlite)
    sqlite_bytes = src_sqlite.read_bytes()
    rows = [
        {
            "question_id": 10,
            "db_id": "school",
            "question": "Count rows?",
            "evidence": "table t",
            "SQL": "SELECT COUNT(*) FROM t",
            "difficulty": "simple",
        }
    ]

    def _mock_get(url: str, *args, **kwargs):
        req = httpx.Request("GET", url)
        if url.endswith("mini_dev_sqlite.json"):
            return httpx.Response(200, json=rows, request=req)
        if url.endswith("dev_databases/school/school.sqlite"):
            return httpx.Response(200, content=sqlite_bytes, request=req)
        return httpx.Response(404, request=req)

    monkeypatch.setattr(httpx, "get", _mock_get)
    cache_dir = tmp_path / "downloaded_bird"
    selected = load_bird_mini_dev(cache_dir, limit=5, seed=42, allow_download=True)

    assert len(selected) == 1
    assert selected[0].db_id == "school"
    assert selected[0].sqlite_path == (cache_dir / "dev_databases" / "school" / "school.sqlite").resolve()
    assert selected[0].sqlite_path.is_file()


def test_register_bird_connections_rejects_traversal_and_missing_sqlite(tmp_path: Path):
    bad_q = BirdQuestion(1, "bad", "Q", "", "SELECT 1", "simple", Path("..\\bad.sqlite"))
    with pytest.raises(ValueError):
        register_bird_connections(None, 1, [bad_q])
    missing_q = BirdQuestion(2, "miss", "Q", "", "SELECT 1", "simple", tmp_path / "missing.sqlite")
    with pytest.raises(FileNotFoundError):
        register_bird_connections(None, 1, [missing_q])


def test_register_bird_connections_validates_all_before_touching_session(tmp_path: Path):
    valid_sqlite = tmp_path / "ok.sqlite"
    _create_dummy_sqlite(valid_sqlite)
    mock_db = MagicMock()
    questions = [
        BirdQuestion(1, "ok", "Q1", "", "SELECT 1", "simple", valid_sqlite),
        BirdQuestion(2, "bad", "Q2", "", "SELECT 1", "simple", Path("../escape.sqlite")),
    ]
    with pytest.raises(ValueError):
        register_bird_connections(mock_db, 1, questions)
    mock_db.query.assert_not_called()
    mock_db.add.assert_not_called()
    mock_db.commit.assert_not_called()


def test_register_bird_connections_creates_and_reuses_rows(isolated_db, tmp_path: Path):
    import models
    from services.erd_service import build_erd_connection_url

    tenant = models.Tenant(name="BIRD Eval Tenant")
    isolated_db.add(tenant)
    isolated_db.commit()
    isolated_db.refresh(tenant)

    db_a_path = tmp_path / "dev_databases" / "db_a" / "db_a.sqlite"
    db_b_path = tmp_path / "dev_databases" / "db_b" / "db_b.sqlite"
    _create_dummy_sqlite(db_a_path)
    _create_dummy_sqlite(db_b_path)

    questions = [
        BirdQuestion(1, "db_a", "Q1", "", "SELECT 1", "simple", db_a_path),
        BirdQuestion(2, "db_a", "Q2", "", "SELECT 2", "simple", db_a_path),
        BirdQuestion(3, "db_b", "Q3", "", "SELECT 3", "moderate", db_b_path),
    ]

    first_map = register_bird_connections(isolated_db, tenant.id, questions)
    assert set(first_map.keys()) == {"db_a", "db_b"}
    assert first_map["db_a"].db_type == "sqlite"
    assert first_map["db_a"].tenant_id == tenant.id
    assert first_map["db_a"].name == "bird_db_a"
    assert first_map["db_a"].database == str(db_a_path.resolve())
    assert first_map["db_b"].name == "bird_db_b"
    assert first_map["db_b"].database == str(db_b_path.resolve())
    assert build_erd_connection_url(first_map["db_a"]).startswith("sqlite:///")

    # Second call reuses existing rows instead of duplicating
    second_map = register_bird_connections(isolated_db, tenant.id, questions)
    assert second_map["db_a"].id == first_map["db_a"].id
    assert second_map["db_b"].id == first_map["db_b"].id
    total = (
        isolated_db.query(models.DatabaseConnection)
        .filter(models.DatabaseConnection.tenant_id == tenant.id)
        .count()
    )
    assert total == 2



def test_extract_minidev_zip_safely_extracts_and_rejects_zip_slip(tmp_path: Path):
    import zipfile
    from benchmarks.bird_loader import _extract_minidev_zip

    src_sqlite = tmp_path / "src.sqlite"
    _create_dummy_sqlite(src_sqlite)
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("minidev/MINIDEV/mini_dev_sqlite.json", json.dumps([{"question_id": 1, "db_id": "school", "question": "Q", "SQL": "SELECT 1"}]))
        zf.write(src_sqlite, arcname="minidev/MINIDEV/dev_databases/school/school.sqlite")
        zf.writestr("minidev/MINIDEV/readme.txt", "ignored")

    dest = tmp_path / "out"
    _extract_minidev_zip(good_zip, dest)
    assert (dest / "mini_dev_sqlite.json").is_file()
    assert (dest / "dev_databases" / "school" / "school.sqlite").is_file()
    assert not (dest / "readme.txt").exists()

    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.sqlite", "bad")
    with pytest.raises(ValueError, match="Unsafe zip member"):
        _extract_minidev_zip(bad_zip, tmp_path / "out_bad")
