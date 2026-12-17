import os
import shutil
import tempfile
from typing import Optional, Protocol, runtime_checkable


@runtime_checkable
class StorageAdapter(Protocol):
    """Durable object and directory storage contract for local and S3-compatible backends."""

    def store_file(
        self,
        tenant_id: int,
        doc_id: int,
        source_path: str,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> str: ...

    def materialize_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
        storage_key: Optional[str] = None,
    ) -> Optional[str]: ...

    def get_file_path(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> Optional[str]: ...

    def delete_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> bool: ...

    def store_dataset_file(self, tenant_id: int, safe_filename: str, source_path: str) -> str: ...

    def materialize_dataset_file(self, storage_key: str) -> Optional[str]: ...

    def dataset_file_exists(self, storage_key: str) -> bool: ...

    def delete_dataset_file(self, storage_key: str) -> bool: ...

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...

    def get_bytes(self, key: str) -> Optional[bytes]: ...

    def upload_directory(self, local_dir: str, prefix: str) -> None: ...

    def download_directory(self, prefix: str, local_dir: str) -> bool: ...

    def delete_prefix(self, prefix: str) -> int: ...

    def list_prefixes(self, prefix: str) -> list[str]: ...

    def health_check(self) -> tuple[bool, str]: ...


def _normalize_ext(filename: Optional[str]) -> str:
    if filename:
        ext = os.path.splitext(filename)[1].lower()
        if ext:
            return ext
    return ".bin"


def _normalize_prefix(prefix: str) -> str:
    cleaned = prefix.replace("\\", "/").strip("/")
    return f"{cleaned}/" if cleaned else ""


class LocalStorageAdapter:
    """
    Local filesystem storage adapter conforming to the durable object storage contract (NR-2.2-B-T01 / NR-3.1-A-T03).
    Stores uploaded document originals under content-addressed, tenant-isolated paths:
    storage/documents/{tenant_id}/{doc_id}_{content_sha256}.bin
    """

    def __init__(self, base_dir: str = "storage"):
        self.base_dir = base_dir
        os.makedirs(os.path.join(self.base_dir, "documents"), exist_ok=True)

    def _resolve_key_path(self, key: str) -> str:
        rel = key.replace("\\", "/").lstrip("/")
        return os.path.join(self.base_dir, *rel.split("/")) if rel else self.base_dir

    def get_storage_path(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> str:
        tenant_dir = os.path.join(self.base_dir, "documents", str(tenant_id))
        os.makedirs(tenant_dir, exist_ok=True)
        ext = _normalize_ext(filename)
        return os.path.join(tenant_dir, f"{doc_id}_{sha256_hash}{ext}")

    def store_file(
        self,
        tenant_id: int,
        doc_id: int,
        source_path: str,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> str:
        target_path = self.get_storage_path(tenant_id, doc_id, sha256_hash, filename)
        if os.path.abspath(source_path) != os.path.abspath(target_path):
            shutil.copy2(source_path, target_path)
        return target_path

    def get_file_path(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> Optional[str]:
        target_path = self.get_storage_path(tenant_id, doc_id, sha256_hash, filename)
        if os.path.exists(target_path):
            return target_path
        # Legacy fallback to .bin if filename-specific path doesn't exist
        legacy_path = os.path.join(
            self.base_dir, "documents", str(tenant_id), f"{doc_id}_{sha256_hash}.bin"
        )
        if os.path.exists(legacy_path):
            return legacy_path
        return None

    def materialize_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
        storage_key: Optional[str] = None,
    ) -> Optional[str]:
        if storage_key and os.path.exists(storage_key):
            return storage_key
        return self.get_file_path(tenant_id, doc_id, sha256_hash, filename=filename)

    def delete_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> bool:
        target_path = self.get_storage_path(tenant_id, doc_id, sha256_hash, filename)
        deleted = False
        if os.path.exists(target_path):
            try:
                os.remove(target_path)
                deleted = True
            except OSError:
                pass
        # Also clean up legacy .bin path if present
        legacy_path = os.path.join(
            self.base_dir, "documents", str(tenant_id), f"{doc_id}_{sha256_hash}.bin"
        )
        if os.path.exists(legacy_path) and legacy_path != target_path:
            try:
                os.remove(legacy_path)
                deleted = True
            except OSError:
                pass
        return deleted

    def store_dataset_file(self, tenant_id: int, safe_filename: str, source_path: str) -> str:
        tenant_dir = os.path.join(self.base_dir, "datasets", str(tenant_id))
        os.makedirs(tenant_dir, exist_ok=True)
        target_path = os.path.join(tenant_dir, safe_filename)
        if os.path.abspath(source_path) != os.path.abspath(target_path):
            shutil.copy2(source_path, target_path)
        return target_path

    def materialize_dataset_file(self, storage_key: str) -> Optional[str]:
        if not storage_key:
            return None
        if os.path.exists(storage_key):
            return storage_key
        resolved = self._resolve_key_path(storage_key)
        if os.path.exists(resolved):
            return resolved
        return None

    def dataset_file_exists(self, storage_key: str) -> bool:
        return self.materialize_dataset_file(storage_key) is not None

    def delete_dataset_file(self, storage_key: str) -> bool:
        if not storage_key:
            return False
        candidates = [storage_key, self._resolve_key_path(storage_key)]
        deleted = False
        for path in candidates:
            if os.path.exists(path) and os.path.isfile(path):
                try:
                    os.remove(path)
                    deleted = True
                except OSError:
                    pass
        return deleted

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        target_path = self._resolve_key_path(key)
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        with open(target_path, "wb") as f:
            f.write(data)

    def get_bytes(self, key: str) -> Optional[bytes]:
        target_path = self._resolve_key_path(key)
        if not os.path.exists(target_path) or not os.path.isfile(target_path):
            return None
        with open(target_path, "rb") as f:
            return f.read()

    def upload_directory(self, local_dir: str, prefix: str) -> None:
        if not os.path.isdir(local_dir):
            return
        norm_prefix = prefix.replace("\\", "/").strip("/")
        for root, _, files in os.walk(local_dir):
            for fname in files:
                src = os.path.join(root, fname)
                rel = os.path.relpath(src, local_dir).replace("\\", "/")
                key = f"{norm_prefix}/{rel}" if norm_prefix else rel
                dst = self._resolve_key_path(key)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.abspath(src) != os.path.abspath(dst):
                    shutil.copy2(src, dst)

    def download_directory(self, prefix: str, local_dir: str) -> bool:
        src_dir = self._resolve_key_path(prefix)
        if not os.path.isdir(src_dir):
            return False
        copied = False
        for root, _, files in os.walk(src_dir):
            for fname in files:
                src = os.path.join(root, fname)
                rel = os.path.relpath(src, src_dir)
                dst = os.path.join(local_dir, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                copied = True
        return copied

    def delete_prefix(self, prefix: str) -> int:
        target = self._resolve_key_path(prefix)
        if not os.path.exists(target):
            return 0
        if os.path.isfile(target):
            os.remove(target)
            return 1
        count = sum(len(files) for _, _, files in os.walk(target))
        shutil.rmtree(target, ignore_errors=True)
        return count

    def list_prefixes(self, prefix: str) -> list[str]:
        target = self._resolve_key_path(prefix)
        if not os.path.isdir(target):
            return []
        norm_prefix = _normalize_prefix(prefix)
        prefixes = []
        for entry in sorted(os.listdir(target)):
            if os.path.isdir(os.path.join(target, entry)):
                prefixes.append(f"{norm_prefix}{entry}/")
        return prefixes

    def health_check(self) -> tuple[bool, str]:
        try:
            os.makedirs(self.base_dir, exist_ok=True)
            return True, f"local:{os.path.abspath(self.base_dir)}"
        except OSError as exc:
            return False, f"local_error:{exc}"


class S3StorageAdapter:
    """S3/MinIO/R2 object storage adapter backed by boto3 with local materialization cache."""

    def __init__(
        self,
        endpoint_url: Optional[str] = None,
        bucket: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        region_name: Optional[str] = None,
        force_path_style: Optional[bool] = None,
        cache_dir: Optional[str] = None,
    ):
        import boto3

        self.endpoint_url = (
            endpoint_url if endpoint_url is not None else os.getenv("S3_ENDPOINT_URL")
        ) or None
        self.bucket = bucket if bucket is not None else os.getenv("S3_BUCKET", "")
        self.access_key_id = (
            access_key_id if access_key_id is not None else os.getenv("S3_ACCESS_KEY_ID")
        )
        self.secret_access_key = (
            secret_access_key
            if secret_access_key is not None
            else os.getenv("S3_SECRET_ACCESS_KEY")
        )
        self.region_name = (
            region_name if region_name is not None else os.getenv("S3_REGION", "us-east-1")
        )
        if force_path_style is None:
            force_path_style = os.getenv("S3_FORCE_PATH_STYLE", "true").lower() in (
                "1",
                "true",
                "yes",
            )
        self.cache_dir = cache_dir or os.getenv(
            "STORAGE_CACHE_DIR",
            os.path.join(tempfile.gettempdir(), "dataspeak_storage_cache"),
        )
        os.makedirs(self.cache_dir, exist_ok=True)

        client_kwargs: dict = {
            "region_name": self.region_name,
        }
        try:
            from botocore.config import Config

            s3_cfg = {"addressing_style": "path" if force_path_style else "virtual"}
            try:
                client_kwargs["config"] = Config(
                    s3=s3_cfg,
                    request_checksum_calculation="when_required",
                    response_checksum_validation="when_required",
                )
            except TypeError:
                client_kwargs["config"] = Config(s3=s3_cfg)
        except ImportError:
            pass
        if self.endpoint_url:
            client_kwargs["endpoint_url"] = self.endpoint_url
        if self.access_key_id:
            client_kwargs["aws_access_key_id"] = self.access_key_id
        if self.secret_access_key:
            client_kwargs["aws_secret_access_key"] = self.secret_access_key

        self.client = boto3.client("s3", **client_kwargs)

    def _doc_key(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> str:
        ext = _normalize_ext(filename)
        return f"documents/{tenant_id}/{doc_id}_{sha256_hash}{ext}"

    def _cache_path(self, key: str) -> str:
        rel = key.replace("\\", "/").lstrip("/")
        return os.path.join(self.cache_dir, *rel.split("/"))

    def _is_not_found(self, exc: Exception) -> bool:
        if isinstance(exc, FileNotFoundError):
            return True
        response = getattr(exc, "response", None)
        if isinstance(response, dict):
            code = str(response.get("Error", {}).get("Code", ""))
            if code in ("NoSuchKey", "404", "NotFound"):
                return True
        return "NoSuchKey" in str(exc)

    def store_file(
        self,
        tenant_id: int,
        doc_id: int,
        source_path: str,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> str:
        key = self._doc_key(tenant_id, doc_id, sha256_hash, filename)
        with open(source_path, "rb") as f:
            data = f.read()
        self.put_bytes(key, data)
        cache_path = self._cache_path(key)
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        if os.path.abspath(source_path) != os.path.abspath(cache_path):
            shutil.copy2(source_path, cache_path)
        return key

    def materialize_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
        storage_key: Optional[str] = None,
    ) -> Optional[str]:
        candidates = []
        if storage_key:
            if os.path.exists(storage_key):
                return storage_key
            candidates.append(storage_key)
        primary_key = self._doc_key(tenant_id, doc_id, sha256_hash, filename)
        if primary_key not in candidates:
            candidates.append(primary_key)
        legacy_key = f"documents/{tenant_id}/{doc_id}_{sha256_hash}.bin"
        if legacy_key not in candidates:
            candidates.append(legacy_key)

        for key in candidates:
            cache_path = self._cache_path(key)
            if os.path.exists(cache_path):
                return cache_path
            data = self.get_bytes(key)
            if data is not None:
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                with open(cache_path, "wb") as f:
                    f.write(data)
                return cache_path
        return None

    def get_file_path(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> Optional[str]:
        return self.materialize_file(tenant_id, doc_id, sha256_hash, filename=filename)

    def delete_file(
        self,
        tenant_id: int,
        doc_id: int,
        sha256_hash: str,
        filename: Optional[str] = None,
    ) -> bool:
        keys = [self._doc_key(tenant_id, doc_id, sha256_hash, filename)]
        legacy_key = f"documents/{tenant_id}/{doc_id}_{sha256_hash}.bin"
        if legacy_key not in keys:
            keys.append(legacy_key)

        existing = set()
        for key in keys:
            resp = self.client.list_objects_v2(Bucket=self.bucket, Prefix=key)
            for item in resp.get("Contents", []):
                if item.get("Key") == key:
                    existing.add(key)

        for key in keys:
            cache_path = self._cache_path(key)
            if os.path.exists(cache_path):
                try:
                    os.remove(cache_path)
                except OSError:
                    pass

        if not existing:
            return False

        self.client.delete_objects(
            Bucket=self.bucket,
            Delete={"Objects": [{"Key": k} for k in sorted(existing)]},
        )
        return True

    def store_dataset_file(self, tenant_id: int, safe_filename: str, source_path: str) -> str:
        key = f"datasets/{tenant_id}/{safe_filename}"
        with open(source_path, "rb") as f:
            self.put_bytes(key, f.read())
        cache_path = self._cache_path(key)
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        if os.path.abspath(source_path) != os.path.abspath(cache_path):
            shutil.copy2(source_path, cache_path)
        return key

    def materialize_dataset_file(self, storage_key: str) -> Optional[str]:
        if not storage_key:
            return None
        if os.path.exists(storage_key):
            return storage_key
        cache_path = self._cache_path(storage_key)
        if os.path.exists(cache_path):
            return cache_path
        data = self.get_bytes(storage_key)
        if data is None:
            return None
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path, "wb") as f:
            f.write(data)
        return cache_path

    def dataset_file_exists(self, storage_key: str) -> bool:
        if not storage_key:
            return False
        if os.path.exists(storage_key):
            return True
        if os.path.exists(self._cache_path(storage_key)):
            return True
        try:
            self.client.head_object(Bucket=self.bucket, Key=storage_key)
            return True
        except Exception:
            return False

    def delete_dataset_file(self, storage_key: str) -> bool:
        if not storage_key:
            return False
        cache_path = self._cache_path(storage_key)
        if os.path.exists(cache_path):
            try:
                os.remove(cache_path)
            except OSError:
                pass
        resp = self.client.list_objects_v2(Bucket=self.bucket, Prefix=storage_key)
        exists = any(item.get("Key") == storage_key for item in resp.get("Contents", []))
        if not exists:
            return False
        self.client.delete_objects(
            Bucket=self.bucket,
            Delete={"Objects": [{"Key": storage_key}]},
        )
        return True

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key.lstrip("/"),
            Body=data,
            ContentType=content_type,
        )

    def get_bytes(self, key: str) -> Optional[bytes]:
        try:
            resp = self.client.get_object(Bucket=self.bucket, Key=key.lstrip("/"))
            return resp["Body"].read()
        except Exception as exc:
            if self._is_not_found(exc):
                return None
            raise

    def upload_directory(self, local_dir: str, prefix: str) -> None:
        if not os.path.isdir(local_dir):
            return
        norm_prefix = prefix.replace("\\", "/").strip("/")
        for root, _, files in os.walk(local_dir):
            for fname in files:
                src = os.path.join(root, fname)
                rel = os.path.relpath(src, local_dir).replace("\\", "/")
                key = f"{norm_prefix}/{rel}" if norm_prefix else rel
                with open(src, "rb") as f:
                    self.put_bytes(key, f.read())

    def download_directory(self, prefix: str, local_dir: str) -> bool:
        norm_prefix = _normalize_prefix(prefix)
        downloaded = False
        token = None
        while True:
            kwargs: dict = {"Bucket": self.bucket, "Prefix": norm_prefix}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self.client.list_objects_v2(**kwargs)
            for item in resp.get("Contents", []):
                key = item["Key"]
                rel = key[len(norm_prefix):] if key.startswith(norm_prefix) else key
                if not rel:
                    continue
                data = self.get_bytes(key)
                if data is None:
                    continue
                dst = os.path.join(local_dir, *rel.split("/"))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as f:
                    f.write(data)
                downloaded = True
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return downloaded

    def delete_prefix(self, prefix: str) -> int:
        norm_prefix = _normalize_prefix(prefix)
        keys: list[str] = []
        token = None
        while True:
            kwargs: dict = {"Bucket": self.bucket, "Prefix": norm_prefix}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self.client.list_objects_v2(**kwargs)
            keys.extend(item["Key"] for item in resp.get("Contents", []))
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")

        deleted = 0
        for i in range(0, len(keys), 1000):
            batch = keys[i : i + 1000]
            resp = self.client.delete_objects(
                Bucket=self.bucket,
                Delete={"Objects": [{"Key": k} for k in batch]},
            )
            deleted += len(resp.get("Deleted", []))
        return deleted

    def list_prefixes(self, prefix: str) -> list[str]:
        norm_prefix = _normalize_prefix(prefix)
        prefixes: list[str] = []
        token = None
        while True:
            kwargs: dict = {"Bucket": self.bucket, "Prefix": norm_prefix, "Delimiter": "/"}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self.client.list_objects_v2(**kwargs)
            for cp in resp.get("CommonPrefixes", []):
                if cp.get("Prefix"):
                    prefixes.append(cp["Prefix"])
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return sorted(prefixes)

    def health_check(self) -> tuple[bool, str]:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True, f"s3:{self.bucket}"
        except Exception as exc:
            return False, f"s3_error:{type(exc).__name__}"


_storage_instance: Optional[StorageAdapter] = None


def get_storage_service(reset: bool = False) -> StorageAdapter:
    """Return the active StorageAdapter instance based on STORAGE_BACKEND (default: local)."""
    global _storage_instance
    if reset or _storage_instance is None:
        backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()
        if backend == "s3":
            _storage_instance = S3StorageAdapter()
        else:
            _storage_instance = LocalStorageAdapter()
    return _storage_instance


class _StorageServiceProxy:
    """Lazy proxy preserving `from services.storage import storage_service` imports."""

    def __getattr__(self, name: str):
        return getattr(get_storage_service(), name)


storage_service = _StorageServiceProxy()
