import hashlib
import io
import os
import shutil
import sys
import types
from unittest.mock import patch

import pytest

import auth
import models
from services.storage import get_storage_service, storage_service


class _InMemoryS3Client:
    """Minimal in-memory boto3 S3 client stub for offline router storage tests."""

    def __init__(self):
        self.objects: dict[tuple[str, str], dict] = {}

    def head_bucket(self, Bucket: str):
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def put_object(self, Bucket: str, Key: str, Body, ContentType: str = "application/octet-stream"):
        data = Body.read() if hasattr(Body, "read") else bytes(Body)
        self.objects[(Bucket, Key)] = {"Body": data, "ContentType": ContentType}
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_object(self, Bucket: str, Key: str):
        item = self.objects.get((Bucket, Key))
        if item is None:
            raise FileNotFoundError(f"NoSuchKey: {Key}")
        return {"Body": io.BytesIO(item["Body"]), "ContentType": item["ContentType"]}

    def list_objects_v2(self, Bucket: str, Prefix: str = "", Delimiter: str = "", ContinuationToken: str = None):
        keys = sorted(k for (b, k) in self.objects.keys() if b == Bucket and k.startswith(Prefix))
        return {
            "Contents": [{"Key": k, "Size": len(self.objects[(Bucket, k)]["Body"])} for k in keys],
            "IsTruncated": False,
        }

    def delete_object(self, Bucket: str, Key: str):
        self.objects.pop((Bucket, Key), None)
        return {"ResponseMetadata": {"HTTPStatusCode": 204}}

    def delete_objects(self, Bucket: str, Delete: dict):
        deleted = []
        for obj in Delete.get("Objects", []):
            key = obj["Key"]
            if (Bucket, key) in self.objects:
                del self.objects[(Bucket, key)]
                deleted.append({"Key": key})
        return {"Deleted": deleted}


def _create_tenant_and_headers(db, email: str = "storage_user@example.com"):
    tenant = models.Tenant(name="Storage Router Corp")
    db.add(tenant)
    db.commit()
    db.refresh(tenant)

    user = models.User(
        email=email,
        hashed_password=auth.get_password_hash("Password123!"),
        tenant_id=tenant.id,
        role="admin",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = auth.create_access_token(data={"sub": user.email, "tenant_id": tenant.id, "role": "admin"})
    return tenant, user, {"Authorization": f"Bearer {token}"}


def _enable_s3_stub(monkeypatch, tmp_path):
    fake_client = _InMemoryS3Client()
    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.client = lambda service_name, **kwargs: fake_client
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    cache_dir = tmp_path / "s3_cache"
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://minio:9000")
    monkeypatch.setenv("S3_BUCKET", "dataspeak-test")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "minioadmin")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "minioadmin")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.setenv("STORAGE_CACHE_DIR", str(cache_dir))

    adapter = get_storage_service(reset=True)
    return fake_client, cache_dir, adapter


def test_dataset_router_legacy_local_path(isolated_app, isolated_db, tmp_path, monkeypatch):
    """Dataset with legacy local UPLOAD_DIR file_path still returns rows via materialize_dataset_file."""
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    get_storage_service(reset=True)

    tenant, user, headers = _create_tenant_and_headers(isolated_db, "legacy_ds@example.com")

    legacy_dir = tmp_path / "legacy_uploads"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy_csv = legacy_dir / f"{tenant.id}_1234_legacy.csv"
    legacy_csv.write_text("product,revenue\nWidget,100\nGadget,250\n", encoding="utf-8")

    dataset = models.Dataset(
        tenant_id=tenant.id,
        user_id=user.id,
        name="legacy.csv",
        file_type="csv",
        file_path=str(legacy_csv),
        file_size="1 KB",
        columns=["product", "revenue"],
        row_count=2,
        indexing_status="ready",
    )
    isolated_db.add(dataset)
    isolated_db.commit()
    isolated_db.refresh(dataset)

    adapter = get_storage_service()
    with patch.object(adapter, "materialize_dataset_file", wraps=adapter.materialize_dataset_file) as spy_mat:
        resp = isolated_app.get(f"/api/files/{dataset.id}/data", headers=headers)
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 2
        assert rows[0]["product"] == "Widget"
        assert spy_mat.called


def test_dataset_upload_and_read_via_s3_adapter(isolated_app, isolated_db, tmp_path, monkeypatch):
    """Upload CSV with S3StorageAdapter stub -> local temp deleted, dataset rows & quick-stats succeed after local temp removal."""
    fake_client, cache_dir, _ = _enable_s3_stub(monkeypatch, tmp_path)
    try:
        tenant, user, headers = _create_tenant_and_headers(isolated_db, "s3_ds@example.com")

        csv_bytes = b"region,sales\nNorth,400\nSouth,600\n"
        upload_resp = isolated_app.post(
            "/api/files/upload-dataset",
            files={"file": ("regional_sales.csv", io.BytesIO(csv_bytes), "text/csv")},
            headers=headers,
        )
        assert upload_resp.status_code == 200, upload_resp.text
        dataset_id = upload_resp.json()["id"]

        dataset = isolated_db.query(models.Dataset).filter(models.Dataset.id == dataset_id).first()
        assert dataset is not None
        assert dataset.file_path.startswith(f"datasets/{tenant.id}/")
        assert ("dataspeak-test", dataset.file_path) in fake_client.objects

        # Simulate stateless container restart / separate worker: wipe local S3 cache
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)

        rows_resp = isolated_app.get(f"/api/files/{dataset_id}/data", headers=headers)
        assert rows_resp.status_code == 200, rows_resp.text
        rows = rows_resp.json()
        assert len(rows) == 2
        assert rows[1]["region"] == "South"

        # Wipe local S3 cache again before quick-stats
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)

        stats_resp = isolated_app.get(f"/api/file-insights/quick-stats/{dataset_id}", headers=headers)
        assert stats_resp.status_code == 200, stats_resp.text
        stats_data = stats_resp.json()
        assert stats_data["success"] is True
        assert stats_data["df_stats"]["total_rows"] == 2

        del_resp = isolated_app.delete(f"/api/files/datasets/{dataset_id}", headers=headers)
        assert del_resp.status_code == 200
        assert ("dataspeak-test", dataset.file_path) not in fake_client.objects
    finally:
        monkeypatch.setenv("STORAGE_BACKEND", "local")
        get_storage_service(reset=True)


def test_process_document_missing_s3_object_no_infinite_retry(isolated_db, tmp_path, monkeypatch):
    """Calling _process_document when doc is soft-deleted or materialize_file returns None marks Failed (or exits cleanly) without raising."""
    from routers.documents import _process_document

    _enable_s3_stub(monkeypatch, tmp_path)
    try:
        tenant = models.Tenant(name="Missing Object Corp")
        isolated_db.add(tenant)
        isolated_db.commit()
        isolated_db.refresh(tenant)

        missing_hash = hashlib.sha256(b"missing").hexdigest()
        doc = models.Document(
            tenant_id=tenant.id,
            name="missing.txt",
            file_type="TXT",
            size=10,
            status="Processing",
            progress_step="queued",
            content_sha256=missing_hash,
            storage_key=f"documents/{tenant.id}/999_{missing_hash}.txt",
            is_deleted=False,
        )
        isolated_db.add(doc)
        isolated_db.commit()
        isolated_db.refresh(doc)

        # Should not raise transient retry error; should mark Failed cleanly
        _process_document(doc.id, doc.storage_key, tenant.id, db=isolated_db)
        isolated_db.refresh(doc)
        assert doc.status == "Failed"
        assert doc.error_message == "Original document file not found in storage."

        # Soft-deleted document should exit cleanly without raising or marking Failed
        deleted_doc = models.Document(
            tenant_id=tenant.id,
            name="deleted.txt",
            file_type="TXT",
            size=10,
            status="Deleted",
            progress_step="queued",
            content_sha256=missing_hash,
            storage_key=f"documents/{tenant.id}/1000_{missing_hash}.txt",
            is_deleted=True,
        )
        isolated_db.add(deleted_doc)
        isolated_db.commit()
        isolated_db.refresh(deleted_doc)

        _process_document(deleted_doc.id, deleted_doc.storage_key, tenant.id, db=isolated_db)
        isolated_db.refresh(deleted_doc)
        assert deleted_doc.status == "Deleted"
    finally:
        monkeypatch.setenv("STORAGE_BACKEND", "local")
        get_storage_service(reset=True)
