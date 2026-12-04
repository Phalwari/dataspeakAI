import hashlib
import io
import os
import sys
import types

import pytest

from services.storage import (
    LocalStorageAdapter,
    S3StorageAdapter,
    StorageAdapter,
    get_storage_service,
    storage_service,
)


class _InMemoryS3Client:
    """Minimal in-memory boto3 S3 client stub for offline contract tests."""

    def __init__(self, bucket_exists: bool = True):
        self.objects: dict[tuple[str, str], dict] = {}
        self.bucket_exists = bucket_exists

    def head_bucket(self, Bucket: str):
        if not self.bucket_exists:
            raise RuntimeError(f"Bucket {Bucket} not found")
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
        if Delimiter:
            prefixes = set()
            contents = []
            for key in keys:
                rest = key[len(Prefix):]
                if Delimiter in rest:
                    sub = rest.split(Delimiter, 1)[0]
                    prefixes.add(Prefix + sub + Delimiter)
                else:
                    contents.append({"Key": key, "Size": len(self.objects[(Bucket, key)]["Body"])})
            return {
                "Contents": contents,
                "CommonPrefixes": [{"Prefix": p} for p in sorted(prefixes)],
                "IsTruncated": False,
            }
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


def test_local_adapter_legacy_bin_and_dataset_fallback(tmp_path):
    adapter = LocalStorageAdapter(base_dir=str(tmp_path / "storage"))
    assert isinstance(adapter, StorageAdapter)
    assert adapter.health_check()[0] is True

    # Legacy .bin document fallback when filename has an extension
    raw_doc = b"legacy binary document payload"
    doc_hash = hashlib.sha256(raw_doc).hexdigest()
    legacy_dir = tmp_path / "storage" / "documents" / "10"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy_bin = legacy_dir / f"42_{doc_hash}.bin"
    legacy_bin.write_bytes(raw_doc)

    materialized = adapter.materialize_file(10, 42, doc_hash, filename="report.pdf")
    assert materialized == str(legacy_bin)
    assert adapter.get_file_path(10, 42, doc_hash, filename="report.pdf") == str(legacy_bin)
    assert adapter.delete_file(10, 42, doc_hash, filename="report.pdf") is True
    assert not legacy_bin.exists()

    # Legacy local UPLOAD_DIR dataset path fallback
    legacy_csv = tmp_path / "legacy_uploads" / "10_1234_sales.csv"
    legacy_csv.parent.mkdir(parents=True, exist_ok=True)
    legacy_csv.write_text("id,amount\n1,99.5\n", encoding="utf-8")
    assert adapter.materialize_dataset_file(str(legacy_csv)) == str(legacy_csv)

    # Managed dataset store -> materialize -> delete
    ds_source = tmp_path / "new_sales.csv"
    ds_source.write_text("id,amount\n2,150.0\n", encoding="utf-8")
    ds_key = adapter.store_dataset_file(10, "10_9999_new_sales.csv", str(ds_source))
    assert adapter.materialize_dataset_file(ds_key) is not None
    assert adapter.delete_dataset_file(ds_key) is True
    assert adapter.materialize_dataset_file(ds_key) is None

    # Bytes + directory operations
    adapter.put_bytes("meta/10/info.json", b'{"ok":true}', content_type="application/json")
    assert adapter.get_bytes("meta/10/info.json") == b'{"ok":true}'

    src_dir = tmp_path / "idx_src"
    (src_dir / "nested").mkdir(parents=True)
    (src_dir / "index.faiss").write_bytes(b"FAISS")
    (src_dir / "nested" / "index.pkl").write_bytes(b"PKL")
    adapter.upload_directory(str(src_dir), "vector_store/tenant_10/gen_1")

    assert "vector_store/tenant_10/gen_1/" in adapter.list_prefixes("vector_store/tenant_10/")
    dst_dir = tmp_path / "idx_dst"
    assert adapter.download_directory("vector_store/tenant_10/gen_1", str(dst_dir)) is True
    assert (dst_dir / "index.faiss").read_bytes() == b"FAISS"
    assert (dst_dir / "nested" / "index.pkl").read_bytes() == b"PKL"
    assert adapter.delete_prefix("vector_store/tenant_10/gen_1") >= 2
    assert adapter.download_directory("vector_store/tenant_10/gen_1", str(tmp_path / "idx_empty")) is False


def test_s3_adapter_documents_datasets_and_directories(tmp_path, monkeypatch):
    fake_client = _InMemoryS3Client()
    captured_kwargs = {}

    fake_boto3 = types.ModuleType("boto3")

    def _fake_client(service_name, **kwargs):
        captured_kwargs["service_name"] = service_name
        captured_kwargs.update(kwargs)
        return fake_client

    fake_boto3.client = _fake_client
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://minio:9000")
    monkeypatch.setenv("S3_BUCKET", "dataspeak-test")
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "minioadmin")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "minioadmin")
    monkeypatch.setenv("S3_REGION", "us-east-1")
    monkeypatch.setenv("S3_FORCE_PATH_STYLE", "true")
    monkeypatch.setenv("STORAGE_CACHE_DIR", str(tmp_path / "s3_cache"))

    try:
        adapter = get_storage_service(reset=True)
        assert isinstance(adapter, S3StorageAdapter)
        assert isinstance(adapter, StorageAdapter)
        assert captured_kwargs["service_name"] == "s3"
        assert captured_kwargs["endpoint_url"] == "http://minio:9000"

        ok, detail = adapter.health_check()
        assert ok is True
        assert "dataspeak-test" in detail

        # Proxy delegates to active backend
        assert storage_service.health_check()[0] is True

        # Document lifecycle: store_file -> materialize_file -> delete_file
        doc_bytes = b"%PDF-1.4\nhello s3\n"
        doc_hash = hashlib.sha256(doc_bytes).hexdigest()
        src_doc = tmp_path / "report.pdf"
        src_doc.write_bytes(doc_bytes)

        storage_key = adapter.store_file(7, 101, str(src_doc), doc_hash, filename="report.pdf")
        assert storage_key.startswith("documents/7/")

        mat_doc = adapter.materialize_file(7, 101, doc_hash, filename="report.pdf", storage_key=storage_key)
        assert mat_doc is not None
        assert os.path.exists(mat_doc)
        assert open(mat_doc, "rb").read() == doc_bytes

        # Remove local cache to verify remote S3 fetch on materialize_file
        os.remove(mat_doc)
        mat_doc_2 = adapter.materialize_file(7, 101, doc_hash, filename="report.pdf")
        assert mat_doc_2 is not None
        assert open(mat_doc_2, "rb").read() == doc_bytes

        assert adapter.delete_file(7, 101, doc_hash, filename="report.pdf") is True
        assert adapter.materialize_file(7, 101, doc_hash, filename="report.pdf") is None

        # Dataset lifecycle: store_dataset_file -> materialize_dataset_file -> delete_dataset_file
        ds_file = tmp_path / "sales.csv"
        ds_file.write_text("col1,col2\na,1\n", encoding="utf-8")
        ds_key = adapter.store_dataset_file(7, "7_123_sales.csv", str(ds_file))
        assert ds_key == "datasets/7/7_123_sales.csv"

        mat_ds = adapter.materialize_dataset_file(ds_key)
        assert mat_ds is not None
        assert open(mat_ds, "r", encoding="utf-8").read() == "col1,col2\na,1\n"
        assert adapter.delete_dataset_file(ds_key) is True
        assert adapter.materialize_dataset_file(ds_key) is None

        # Directory lifecycle: upload_directory -> download_directory -> list_prefixes -> delete_prefix
        vec_src = tmp_path / "vec_src"
        (vec_src / "sub").mkdir(parents=True)
        (vec_src / "index.faiss").write_bytes(b"FAISS_DATA")
        (vec_src / "sub" / "meta.json").write_bytes(b"{}")
        adapter.upload_directory(str(vec_src), "vector_store/tenant_7/gen_2")

        prefixes = adapter.list_prefixes("vector_store/tenant_7/")
        assert "vector_store/tenant_7/gen_2/" in prefixes

        vec_dst = tmp_path / "vec_dst"
        assert adapter.download_directory("vector_store/tenant_7/gen_2", str(vec_dst)) is True
        assert (vec_dst / "index.faiss").read_bytes() == b"FAISS_DATA"
        assert (vec_dst / "sub" / "meta.json").read_bytes() == b"{}"

        deleted_count = adapter.delete_prefix("vector_store/tenant_7/gen_2")
        assert deleted_count == 2
        assert adapter.download_directory("vector_store/tenant_7/gen_2", str(tmp_path / "vec_dst_2")) is False
    finally:
        monkeypatch.setenv("STORAGE_BACKEND", "local")
        get_storage_service(reset=True)


def test_s3_adapter_configures_r2_compatible_checksum_policy(monkeypatch, tmp_path):
    captured = {}

    fake_boto3 = types.ModuleType("boto3")
    fake_boto3.client = lambda service_name, **kwargs: (
        captured.setdefault("service_name", service_name),
        captured.setdefault("kwargs", kwargs),
        _InMemoryS3Client(),
    )[-1]
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)

    class _FakeConfig:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

    fake_botocore = types.ModuleType("botocore")
    fake_botocore_config = types.ModuleType("botocore.config")
    fake_botocore_config.Config = _FakeConfig
    fake_botocore.config = fake_botocore_config
    monkeypatch.setitem(sys.modules, "botocore", fake_botocore)
    monkeypatch.setitem(sys.modules, "botocore.config", fake_botocore_config)

    S3StorageAdapter(
        endpoint_url="https://example.r2.cloudflarestorage.com",
        bucket="dataspeak-storage",
        access_key_id="ak",
        secret_access_key="sk",
        region_name="auto",
        force_path_style=True,
        cache_dir=str(tmp_path / "cache"),
    )
    cfg = captured["kwargs"]["config"]
    assert cfg.s3 == {"addressing_style": "path"}
    assert cfg.request_checksum_calculation == "when_required"
    assert cfg.response_checksum_validation == "when_required"
