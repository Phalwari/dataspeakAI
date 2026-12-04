from pathlib import Path
from typing import Any

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_env(env_block: Any) -> dict[str, str]:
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


def test_hf_space_packaging_and_lf_line_endings():
    dockerfile_hf = REPO_ROOT / "Dockerfile.hf"
    start_sh = REPO_ROOT / "deploy" / "hf-space" / "start.sh"

    assert dockerfile_hf.is_file(), "Dockerfile.hf must exist at repository root"
    assert start_sh.is_file(), "deploy/hf-space/start.sh must exist"

    df_text = dockerfile_hf.read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in df_text
    assert "--uid 1000" in df_text or "-u 1000" in df_text
    assert "EXPOSE 7860" in df_text
    assert "/app/deploy/hf-space/start.sh" in df_text

    raw_bytes = start_sh.read_bytes()
    assert b"\r\n" not in raw_bytes, "deploy/hf-space/start.sh must use LF line endings (no CRLF)"

    sh_text = raw_bytes.decode("utf-8")
    assert "migrate.py upgrade" in sh_text
    assert "celery" in sh_text
    assert "uvicorn" in sh_text
    assert "${PORT:-7860}" in sh_text


def test_docker_compose_prod_stateless_contract():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    assert compose_path.is_file(), "docker-compose.prod.yml must exist at repository root"

    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose.get("services") or {}
    assert "api" in services
    assert "worker" in services
    for local_only in ("postgres", "redis", "minio", "minio-init"):
        assert local_only not in services, f"docker-compose.prod.yml must not bundle local {local_only}"

    for svc_name in ("api", "worker"):
        svc = services[svc_name]
        env = _parse_env(svc.get("environment"))
        assert env.get("STORAGE_BACKEND") == "s3", f"{svc_name} must set STORAGE_BACKEND=s3"
        volumes = svc.get("volumes") or []
        for vol in volumes:
            vol_str = str(vol).lower()
            assert "storage" not in vol_str, f"{svc_name} must not mount shared storage volume: {vol}"
            assert "vector_store" not in vol_str, f"{svc_name} must not mount shared vector_store volume: {vol}"
        assert volumes == ["hf_cache:/home/appuser/.cache/huggingface"]

    api_health = services["api"].get("healthcheck") or {}
    health_test = " ".join(api_health.get("test") or []) if isinstance(api_health.get("test"), list) else str(api_health.get("test") or "")
    assert "/health/ready" in health_test


def test_env_example_and_render_yaml_document_track2_vars():
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    required_vars = (
        "STORAGE_BACKEND",
        "S3_ENDPOINT_URL",
        "S3_BUCKET",
        "S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY",
        "S3_REGION",
        "S3_FORCE_PATH_STYLE",
        "STORAGE_CACHE_DIR",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "CELERY_VISIBILITY_TIMEOUT",
        "CORS_ORIGINS",
        "WARMUP_EMBEDDINGS_ON_STARTUP",
        "GEMINI_API_KEY",
    )
    for var in required_vars:
        assert f"{var}=" in env_example, f".env.example must document {var}"

    render_yaml = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "CLOUD_DEPLOYMENT_ZERO_COST.md" in render_yaml
    assert "512 MB" in render_yaml
    assert "2 GB" in render_yaml

    cloud_guide = REPO_ROOT / "docs" / "setup" / "CLOUD_DEPLOYMENT_ZERO_COST.md"
    assert cloud_guide.is_file(), "docs/setup/CLOUD_DEPLOYMENT_ZERO_COST.md must exist"
