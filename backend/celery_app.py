from celery import Celery
from celery.schedules import crontab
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
    include=["ingestion.task_queue", "services.analysis_scheduler", "services.alert_service", "services.knowledge_sync.orchestrator"],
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
    # FE-0.1-B-T01: Periodic dispatchers (run with `celery -A celery_app beat`).
    # Dispatchers skip suspended tenants and are idempotent per schedule slot.
    "beat_schedule": {
        "dispatch-due-analysis-schedules": {
            "task": "services.analysis_scheduler.dispatch_due_analysis_schedules",
            "schedule": float(os.getenv("BEAT_ANALYSIS_POLL_SECONDS", "60")),
        },
        "dispatch-due-alert-evaluations": {
            "task": "services.alert_service.dispatch_due_alert_evaluations",
            "schedule": float(os.getenv("BEAT_ALERT_POLL_SECONDS", "300")),
        },
        "cleanup-expired-analysis-runs": {
            "task": "services.analysis_scheduler.cleanup_expired_analysis_runs",
            "schedule": crontab(hour=3, minute=15),
        },
        "sync-due-knowledge-sources": {
            "task": "services.knowledge_sync.orchestrator.sync_all_due_sources",
            "schedule": float(os.getenv("BEAT_KNOWLEDGE_SYNC_POLL_SECONDS", "900")),
        },
    },
}

_broker_ssl = _build_redis_ssl_options(_broker_url)
if _broker_ssl is not None:
    _conf_updates["broker_use_ssl"] = _broker_ssl

_backend_ssl = _build_redis_ssl_options(_result_backend)
if _backend_ssl is not None:
    _conf_updates["redis_backend_use_ssl"] = _backend_ssl

celery_app.conf.update(**_conf_updates)
