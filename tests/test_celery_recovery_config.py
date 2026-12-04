import importlib
from pathlib import Path
from typing import Any

import yaml

import celery_app as celery_app_module


def _parse_env(env_block: Any) -> dict[str, str]:
    """Normalize docker-compose environment list or mapping into a dict."""
    if isinstance(env_block, dict):
        return {str(k): "" if v is None else str(v) for k, v in env_block.items()}
    if isinstance(env_block, list):
        parsed: dict[str, str] = {}
        for item in env_block:
            if isinstance(item, str) and "=" in item:
                key, value = item.split("=", 1)
                parsed[key.strip()] = value.strip()
        return parsed
    return {}


def test_celery_recovery_settings_and_visibility_timeout_override(monkeypatch):
    try:
        monkeypatch.delenv("CELERY_VISIBILITY_TIMEOUT", raising=False)
        reloaded = importlib.reload(celery_app_module)
        conf = reloaded.celery_app.conf

        assert conf.task_acks_late is True
        assert conf.task_reject_on_worker_lost is True
        assert conf.task_time_limit == 900
        assert conf.broker_transport_options["visibility_timeout"] == 1200
        assert conf.broker_transport_options["visibility_timeout"] > conf.task_time_limit

        monkeypatch.setenv("CELERY_VISIBILITY_TIMEOUT", "15")
        reloaded = importlib.reload(celery_app_module)
        assert reloaded.celery_app.conf.broker_transport_options["visibility_timeout"] == 15
    finally:
        monkeypatch.delenv("CELERY_VISIBILITY_TIMEOUT", raising=False)
        importlib.reload(celery_app_module)


def test_docker_compose_has_no_shared_storage_volumes():
    repo_root = Path(__file__).resolve().parent.parent
    compose_path = repo_root / "docker-compose.yml"
    assert compose_path.is_file(), "docker-compose.yml must exist at repository root"

    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose.get("services") or {}
    for required in ("postgres", "redis", "minio", "minio-init", "api", "worker"):
        assert required in services, f"Missing required service: {required}"

    top_volumes = compose.get("volumes") or {}
    assert "hf_cache" in top_volumes

    for service_name in ("api", "worker"):
        svc = services[service_name]
        env = _parse_env(svc.get("environment"))
        assert env.get("STORAGE_BACKEND") == "s3", f"{service_name} must set STORAGE_BACKEND=s3"

        volumes = svc.get("volumes") or []
        for vol in volumes:
            vol_str = str(vol).lower()
            assert "storage" not in vol_str, f"{service_name} must not mount shared storage volume: {vol}"
            assert "vector_store" not in vol_str, f"{service_name} must not mount shared vector_store volume: {vol}"

        assert volumes == ["hf_cache:/home/appuser/.cache/huggingface"]

    api_health = services["api"].get("healthcheck") or {}
    health_test = " ".join(api_health.get("test") or []) if isinstance(api_health.get("test"), list) else str(api_health.get("test") or "")
    assert "/health/ready" in health_test

    worker_env = _parse_env(services["worker"].get("environment"))
    assert "CELERY_VISIBILITY_TIMEOUT" in worker_env


def test_celery_rediss_auto_configures_tls_and_override(monkeypatch):
    import ssl
    try:
        monkeypatch.setenv("CELERY_BROKER_URL", "rediss://default:tok@upstash.io:6379/0")
        monkeypatch.setenv("CELERY_RESULT_BACKEND", "rediss://default:tok@upstash.io:6379/0")
        monkeypatch.delenv("CELERY_REDIS_SSL_CERT_REQS", raising=False)
        reloaded = importlib.reload(celery_app_module)
        assert reloaded.celery_app.conf.broker_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}
        assert reloaded.celery_app.conf.redis_backend_use_ssl == {"ssl_cert_reqs": ssl.CERT_REQUIRED}

        monkeypatch.setenv("CELERY_REDIS_SSL_CERT_REQS", "CERT_NONE")
        reloaded = importlib.reload(celery_app_module)
        assert reloaded.celery_app.conf.broker_use_ssl == {"ssl_cert_reqs": ssl.CERT_NONE}
    finally:
        monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
        monkeypatch.delenv("CELERY_RESULT_BACKEND", raising=False)
        monkeypatch.delenv("CELERY_REDIS_SSL_CERT_REQS", raising=False)
        importlib.reload(celery_app_module)
