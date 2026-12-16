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


def test_docker_compose_prod_colocated_lightsail_contract():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    assert compose_path.is_file(), "docker-compose.prod.yml must exist at repository root"

    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose.get("services") or {}
    for required in ("postgres", "redis", "api", "worker"):
        assert required in services, f"docker-compose.prod.yml must define {required}"
    for excluded in ("minio", "minio-init"):
        assert excluded not in services, f"docker-compose.prod.yml must not bundle {excluded}"

    pg = services["postgres"]
    assert str(pg.get("mem_limit", "")).lower() == "512m"
    assert not pg.get("ports"), "postgres must stay on private Docker network (no host ports)"
    pg_cmd = " ".join(pg.get("command") or []) if isinstance(pg.get("command"), list) else str(pg.get("command") or "")
    assert "shared_buffers=128MB" in pg_cmd
    assert "max_connections=60" in pg_cmd

    rd = services["redis"]
    assert str(rd.get("mem_limit", "")).lower() == "300m"
    assert not rd.get("ports"), "redis must stay on private Docker network (no host ports)"
    rd_cmd = " ".join(rd.get("command") or []) if isinstance(rd.get("command"), list) else str(rd.get("command") or "")
    assert "volatile-lru" in rd_cmd

    assert str(services["api"].get("mem_limit", "")).lower() == "1536m"
    assert "127.0.0.1:8000:8000" in [str(p) for p in (services["api"].get("ports") or [])]
    assert str(services["worker"].get("mem_limit", "")).lower() == "1100m"
    assert "--concurrency=${CELERY_CONCURRENCY:-1}" in str(services["worker"].get("command") or "")

    for svc_name in ("api", "worker"):
        svc = services[svc_name]
        env = _parse_env(svc.get("environment"))
        assert env.get("STORAGE_BACKEND") == "s3", f"{svc_name} must set STORAGE_BACKEND=s3"
        volumes = [str(v) for v in (svc.get("volumes") or [])]
        assert "hf_cache:/home/appuser/.cache/huggingface" in volumes
        assert "storage_cache:/app/storage_cache" in volumes
        assert "sqlite_dbs:/app/data/sqlite_dbs" in volumes

    api_env = _parse_env(services["api"].get("environment"))
    assert "ALLOWED_INTERNAL_DB_TARGETS" in api_env
    for az_var in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_API_KEYS",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_OPENAI_FAST_DEPLOYMENT",
        "AZURE_OPENAI_VISION_DEPLOYMENT",
        "AZURE_OPENAI_API_VERSION",
        "OLLAMA_ENABLED",
    ):
        assert az_var in api_env, f"services.api.environment must forward {az_var}"

    top_volumes = compose.get("volumes") or {}
    for vol_name in ("postgres_data", "redis_data", "hf_cache", "storage_cache", "sqlite_dbs"):
        assert vol_name in top_volumes

    api_health = services["api"].get("healthcheck") or {}
    health_test = " ".join(api_health.get("test") or []) if isinstance(api_health.get("test"), list) else str(api_health.get("test") or "")
    assert "/health/ready" in health_test


def test_lightsail_deploy_scripts_lf_and_caddy_contract():
    required_files = (
        REPO_ROOT / "deploy" / "Caddyfile",
        REPO_ROOT / "deploy" / "init_local_pg.sql",
        REPO_ROOT / "deploy" / "lightsail_setup.sh",
        REPO_ROOT / "deploy" / "migrate_neon_to_local.sh",
        REPO_ROOT / "deploy" / "backup_db.sh",
    )
    for path in required_files:
        assert path.is_file(), f"Missing Lightsail deploy file: {path}"
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"{path.name} must use LF line endings (no CRLF)"

    caddy_text = (REPO_ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "flush_interval -1" in caddy_text
    assert "127.0.0.1:8000" in caddy_text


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


def test_docker_compose_prod_forwards_auth_and_email_env_vars():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    api_env = _parse_env(compose["services"]["api"].get("environment"))

    for var in (
        "EMAIL_USER",
        "EMAIL_PASS",
        "RESEND_API_KEY",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
        "TRUSTED_PROXIES",
    ):
        assert var in api_env, f"docker-compose.prod.yml services.api.environment must forward {var}"


def test_docker_compose_prod_forwards_multi_provider_llm_env_vars():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")

    llm_vars = (
        "DATA_ENCRYPTION_KEY",
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GEMINI_MODEL",
        "GEMINI_FAST_MODEL",
        "GEMINI_SHARED_PROJECT_KEYS",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GROQ_MODEL",
        "GROQ_FAST_MODEL",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_AI_API_TOKEN",
        "CLOUDFLARE_AI_MODEL",
        "CLOUDFLARE_AI_FAST_MODEL",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEYS",
        "OPENROUTER_MODEL",
        "SAMBANOVA_API_KEY",
        "SAMBANOVA_MODEL",
        "MISTRAL_API_KEY",
        "MISTRAL_MODEL",
        "LLM_PROVIDER_ORDER",
        "LLM_FAST_PROVIDER_ORDER",
        "LLM_WIDGET_TIER",
        "LLM_STRICT_PRIVACY_MODE",
        "LLM_REQUEST_TIMEOUT",
        "LLM_STREAM_TOTAL_TIMEOUT_SECONDS",
        "LLM_CACHE_ENABLED",
        "LLM_WIDGET_CACHE_TTL_SECONDS",
        "LLM_ROUTER_CACHE_TTL_SECONDS",
    )
    for svc_name in ("api", "worker"):
        svc_env = _parse_env(compose["services"][svc_name].get("environment"))
        for var in llm_vars:
            assert var in svc_env, f"docker-compose.prod.yml services.{svc_name}.environment must forward {var}"

    for var in llm_vars:
        assert f"{var}=" in env_example, f".env.example must document {var}"


def test_cicd_deploy_backend_uses_lightsail_ssh_and_health_check():
    workflow_path = REPO_ROOT / ".github" / "workflows" / "ci-cd.yml"
    workflow_text = workflow_path.read_text(encoding="utf-8")
    workflow = yaml.safe_load(workflow_text)

    on_block = workflow.get("on") if "on" in workflow else workflow.get(True)
    assert isinstance(on_block, dict) and "workflow_dispatch" in on_block
    assert "v*" in (on_block.get("push") or {}).get("tags", [])

    deploy_job = workflow["jobs"]["deploy-backend"]
    assert deploy_job["environment"] == "production"
    assert "refs/tags/v" in str(deploy_job.get("if", ""))
    assert "RENDER_DEPLOY_HOOK_URL" not in workflow_text

    steps_text = "\n".join(str(step) for step in deploy_job.get("steps", []))
    for token in (
        "LIGHTSAIL_HOST",
        "LIGHTSAIL_SSH_KEY",
        'APP_DIR="${LIGHTSAIL_APP_DIR:-~/dataspeakAI}"',
        "git fetch --tags",
        "docker-compose.prod.yml",
        "bash deploy/backup_db.sh </dev/null",
        "/health/ready",
    ):
        assert token in steps_text, f"deploy-backend job must reference {token}"

    fe_job = workflow["jobs"]["deploy-frontend"]
    assert fe_job["environment"] == "production"
    assert "deploy-backend" in fe_job.get("needs", [])
    assert "refs/tags/v" in str(fe_job.get("if", ""))
    fe_steps_text = "\n".join(str(step) for step in fe_job.get("steps", []))
    for token in (
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_PAGES_PROJECT",
        "wrangler@latest pages deploy dist",
    ):
        assert token in fe_steps_text, f"deploy-frontend job must reference {token}"


def test_vercel_json_disables_main_auto_deploy():
    import json

    for vercel_path in (
        REPO_ROOT / "vercel.json",
        REPO_ROOT / "demo-sites" / "cloudpulse" / "vercel.json",
        REPO_ROOT / "demo-sites" / "medvista" / "vercel.json",
        REPO_ROOT / "demo-sites" / "northstar" / "vercel.json",
    ):
        vercel_cfg = json.loads(vercel_path.read_text(encoding="utf-8"))
        assert vercel_cfg["git"]["deploymentEnabled"] is False, (
            f"{vercel_path} must disable Vercel Git auto-deploys"
        )
        assert any(
            r.get("source") == "/(.*)" and r.get("destination") == "/index.html"
            for r in vercel_cfg.get("rewrites", [])
        )


def test_docker_compose_prod_forwards_core_engine_rollback_env_vars():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")

    api_vars = (
        "HYBRID_ENGINE_MODE",
        "RAG_INDEX_CACHE_ENABLED",
        "RAG_INDEX_CACHE_MAX_TENANTS",
        "RAG_RERANK_MIN_SCORE",
        "GUARDRAIL_OUTPUT_MODE",
        "EMBEDDING_PROVIDER",
    )
    worker_vars = (
        "RAG_INDEX_CACHE_ENABLED",
        "RAG_INDEX_CACHE_MAX_TENANTS",
        "RAG_RERANK_MIN_SCORE",
        "EMBEDDING_PROVIDER",
    )

    api_env = _parse_env(compose["services"]["api"].get("environment"))
    for var in api_vars:
        assert var in api_env, f"docker-compose.prod.yml services.api.environment must forward {var}"
        assert f"{var}=" in env_example, f".env.example must document {var}"

    worker_env = _parse_env(compose["services"]["worker"].get("environment"))
    for var in worker_vars:
        assert var in worker_env, f"docker-compose.prod.yml services.worker.environment must forward {var}"


def test_docker_compose_prod_has_no_duplicate_yaml_keys():
    class _StrictSafeLoader(yaml.SafeLoader):
        pass

    def _construct_mapping_no_dups(loader, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = loader.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ValueError(f"Duplicate YAML key detected: {key!r}")
            mapping[key] = loader.construct_object(value_node, deep=deep)
        return mapping

    _StrictSafeLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
        _construct_mapping_no_dups,
    )

    for fname in ("docker-compose.prod.yml", "docker-compose.yml"):
        fpath = REPO_ROOT / fname
        if fpath.is_file():
            yaml.load(fpath.read_text(encoding="utf-8"), Loader=_StrictSafeLoader)




def test_dockerfile_builds_and_copies_widget_bundle():
    dockerfile = REPO_ROOT / "Dockerfile"
    assert dockerfile.is_file(), "Dockerfile must exist at repository root"
    df_text = dockerfile.read_text(encoding="utf-8")
    assert "AS widget-builder" in df_text
    assert "vite.widget.config.ts" in df_text
    assert "/app/backend/static/widget.js" in df_text
    assert "FROM python:3.11-slim AS runtime" in df_text


def test_docker_compose_prod_forwards_fe1_governance_and_beat_config():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")

    api_env = _parse_env(compose["services"]["api"].get("environment"))
    for var in ("SUPERADMIN_WRITE_ACTIONS_ENABLED", "KNOWLEDGE_GAP_AUTOCAPTURE_ENABLED"):
        assert var in api_env, f"docker-compose.prod.yml services.api.environment must forward {var}"
        assert f"{var}=" in env_example, f".env.example must document {var}"

    worker = compose["services"]["worker"]
    worker_cmd = worker.get("command") or ""
    assert "-B" in worker_cmd or "--beat" in worker_cmd, "worker must enable Celery Beat (-B/--beat)"
    assert "--schedule=/tmp/celerybeat-schedule" in worker_cmd

    worker_env = _parse_env(worker.get("environment"))
    for var in (
        "EMAIL_USER",
        "EMAIL_PASS",
        "RESEND_API_KEY",
        "BEAT_ANALYSIS_POLL_SECONDS",
        "BEAT_ALERT_POLL_SECONDS",
    ):
        assert var in worker_env, f"docker-compose.prod.yml services.worker.environment must forward {var}"


def test_docker_compose_prod_forwards_fe3_fe4_env_vars():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    api_env = _parse_env(compose["services"]["api"].get("environment"))
    worker_env = _parse_env(compose["services"]["worker"].get("environment"))

    for var in (
        "CONNECTORS_SHOPIFY_ENABLED",
        "BACKEND_PUBLIC_URL",
        "SHOPIFY_API_KEY",
        "SHOPIFY_API_SECRET",
        "SHOPIFY_API_VERSION",
        "SHOPIFY_FIXTURE_MODE",
        "VOICE_AGENT_ENABLED",
        "VOICE_PRIMARY_ENGINE",
        "TWILIO_VOICE_ENABLED",
        "TWILIO_AUTH_TOKEN",
    ):
        assert var in api_env, f"docker-compose.prod.yml services.api.environment must forward {var}"

    for var in (
        "CONNECTORS_SHOPIFY_ENABLED",
        "SHOPIFY_API_VERSION",
        "SHOPIFY_FIXTURE_MODE",
    ):
        assert var in worker_env, f"docker-compose.prod.yml services.worker.environment must forward {var}"


def test_dockerfile_precreates_volume_mount_dirs_before_chown():
    df_text = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "/app/storage_cache" in df_text
    assert "/app/data/sqlite_dbs" in df_text
    assert df_text.index("/app/storage_cache") < df_text.index("chown -R appuser:appuser")
    assert df_text.index("/app/data/sqlite_dbs") < df_text.index("chown -R appuser:appuser")


def test_lightsail_setup_chowns_backup_dir_for_deploy_user():
    setup_sh = (REPO_ROOT / "deploy" / "lightsail_setup.sh").read_text(encoding="utf-8")
    assert "chown" in setup_sh and "/var/backups/dataspeak" in setup_sh


def test_docker_compose_prod_forwards_stripe_billing_env_vars():
    compose_path = REPO_ROOT / "docker-compose.prod.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    api_env = _parse_env(compose["services"]["api"].get("environment"))

    for var in (
        "STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET",
        "STRIPE_PRICE_PRO",
        "STRIPE_PRICE_ENTERPRISE",
    ):
        assert var in api_env, f"docker-compose.prod.yml services.api.environment must forward {var}"
