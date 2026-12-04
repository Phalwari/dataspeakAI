from celery import Celery
import os
import ssl
from typing import Any, Dict, Optional


def _build_redis_ssl_options(url: str) -> Optional[Dict[str, Any]]:
    """Return Celery Redis SSL options when using a TLS (rediss://) URL."""
    if not (url or "").strip().lower().startswith("rediss://"):
        return None
    raw_reqs = os.getenv("CELERY_REDIS_SSL_CERT_REQS", "CERT_REQUIRED").strip().upper()
    cert_reqs_map = {
        "CERT_REQUIRED": ssl.CERT_REQUIRED,
        "CERT_OPTIONAL": ssl.CERT_OPTIONAL,
        "CERT_NONE": ssl.CERT_NONE,
    }
    return {"ssl_cert_reqs": cert_reqs_map.get(raw_reqs, ssl.CERT_REQUIRED)}


_broker_url = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
_result_backend = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")

celery_app = Celery(
    "dataspeak",
    broker=_broker_url,
    backend=_result_backend,
    include=["ingestion.task_queue", "services.analysis_scheduler"],
)

_conf_updates: Dict[str, Any] = {
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "timezone": "UTC",
    "task_track_started": True,
    "task_acks_late": True,
    "task_reject_on_worker_lost": True,
    "worker_prefetch_multiplier": 1,
    "task_soft_time_limit": 600,
    "task_time_limit": 900,
    "task_default_retry_delay": 30,
    "task_max_retries": 3,
    "broker_transport_options": {
        "visibility_timeout": int(os.getenv("CELERY_VISIBILITY_TIMEOUT", "1200")),
    },
}

_broker_ssl = _build_redis_ssl_options(_broker_url)
if _broker_ssl is not None:
    _conf_updates["broker_use_ssl"] = _broker_ssl

_backend_ssl = _build_redis_ssl_options(_result_backend)
if _backend_ssl is not None:
    _conf_updates["redis_backend_use_ssl"] = _backend_ssl

celery_app.conf.update(**_conf_updates)
