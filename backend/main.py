import sys
import os

# Ensure backend directory is in sys.path when imported from root or elsewhere
backend_dir = os.path.dirname(os.path.abspath(__file__))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from fastapi import FastAPI, Request, Depends
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from sqlalchemy import text
from sqlalchemy.orm import Session
import models
from database import engine, get_db
from dependencies import require_platform_staff
from scripts.schema_preflight import inspect_database_layout, redact_url
from services.storage import storage_service
from routers.chat import start_embedding_warmup_async, get_embedding_warmup_status
from routers import (
    users, tenants, databases, api_keys, chatbot_config, documents,
    query, chat, analytics, connections, insights, files, file_insights,
    widget, erd, glossary, evidence, analyses, feedback, evaluations, alerts, joins, monitoring,
    enterprise_identity, usage, billing, admin, knowledge_gaps, ai_credentials, connectors, voice, public_tools, public_telemetry, mcp_server, governance_policies, actions, channels, knowledge_sync, embed_analytics,
)
from dotenv import load_dotenv

load_dotenv()

from auth import DEV_DEFAULT_SECRET_KEY, validate_secret_key

# Production security assertion
if os.getenv("ENVIRONMENT", "").lower() == "production":
    if not os.getenv("WIDGET_HMAC_SECRET"):
        raise RuntimeError(
            "CRITICAL SECURITY CONFIGURATION ERROR: WIDGET_HMAC_SECRET must be explicitly set when ENVIRONMENT=production. Application startup aborted."
        )

# Check secret key
if os.getenv("ENVIRONMENT", "").lower() == "production":
    SECRET_KEY = validate_secret_key(os.getenv("SECRET_KEY"), os.getenv("ENVIRONMENT"))
else:
    SECRET_KEY = os.getenv("SECRET_KEY", DEV_DEFAULT_SECRET_KEY)
    if not os.getenv("SECRET_KEY"):
        print("[WARNING] SECRET_KEY environment variable not set. Using fallback for development.")

# Startup database check and lifecycle control
env_mode = os.getenv("ENVIRONMENT", "development").lower()

if env_mode == "production":
    from scripts.schema_preflight import inspect_database_layout
    report = inspect_database_layout(engine)
    if report["layout"] != "LAYOUT_CURRENT":
        raise RuntimeError(
            f"Database schema preflight failed on startup: Layout '{report['layout']}' is not ready for production serving. "
            f"Details: {report.get('details', '')}. Explicitly run 'python backend/scripts/migrate.py upgrade' before starting the application."
        )
    print(f"[STARTUP] Production database preflight OK (Layout: {report['layout']}, Rev: {report['alembic_revision']})")
else:
    # Development / Test mode convenience
    if os.getenv("ENABLE_DEV_STARTUP_DDL", "true").lower() == "true":
        models.Base.metadata.create_all(bind=engine)
        try:
            from services.db_migration import run_schema_migrations
            run_schema_migrations(engine)
        except Exception as e:
            print(f"[MIGRATION] Dev startup schema sync note: {e}")
        try:
            from scripts.seed_admin import seed_superadmin
            seed_superadmin()
        except Exception as e:
            print(f"[STARTUP] Superadmin seed note: {e}")

# Startup embedding model warm-up (non-blocking background thread; controlled by WARMUP_EMBEDDINGS_ON_STARTUP / EMBEDDING_WARMUP)
try:
    start_embedding_warmup_async()
    if os.getenv("WARMUP_EMBEDDINGS_ON_STARTUP", "false").lower() == "true" or os.getenv("EMBEDDING_WARMUP", "false").lower() == "true":
        import threading as _warmup_threading
        from search.hybrid import warmup_cross_encoder as _warmup_cross_encoder
        _warmup_threading.Thread(target=_warmup_cross_encoder, daemon=True, name="cross-encoder-warmup").start()
except Exception as e:
    print(f"[EMBEDDING WARMUP] Note: {e}")

_migrations_verified: bool = False

_is_prod_startup = env_mode == "production"
app = FastAPI(
    title="DataSpeakAI Platform API",
    docs_url=None if _is_prod_startup else "/docs",
    redoc_url=None if _is_prod_startup else "/redoc",
    openapi_url=None if _is_prod_startup else "/openapi.json",
)


class SecurityHeadersMiddleware:
    """Apply route-aware security headers and hide API docs in production (SEC-PROD-1)."""

    _DOCS_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"

        if is_prod and path in self._DOCS_PATHS:
            res = JSONResponse(status_code=404, content={"detail": "Not Found"})
            await res(scope, receive, send)
            return

        is_embed = path == "/embed" or path.startswith("/embed/") or path.startswith("/api/widget/embed")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                res_headers = MutableHeaders(scope=message)
                res_headers.setdefault("X-Content-Type-Options", "nosniff")
                res_headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
                res_headers.setdefault(
                    "Permissions-Policy",
                    "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
                )
                if is_prod:
                    res_headers.setdefault(
                        "Strict-Transport-Security",
                        "max-age=31536000; includeSubDomains",
                    )
                existing_csp = (res_headers.get("content-security-policy") or "").lower()
                if not is_embed and "frame-ancestors" not in existing_csp and "default-src 'none'" not in existing_csp:
                    res_headers.setdefault("X-Frame-Options", "SAMEORIGIN")
            await send(message)

        await self.app(scope, receive, send_with_headers)


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    import traceback

    traceback.print_exc()
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})
    return JSONResponse(status_code=500, content={"detail": f"Internal server error: {exc}"})


def get_dashboard_cors_origins() -> list[str]:
    raw_cors = os.getenv("CORS_ORIGINS", "")
    if raw_cors and raw_cors.strip():
        origins = [o.strip() for o in raw_cors.split(",") if o.strip()]
    else:
        origins = [
            "http://localhost:5173",
            "http://localhost:3000",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:3000",
        ]
    # Filter out wildcard "*" to eliminate browser credential reflection risks
    filtered_origins = [o for o in origins if o != "*"]
    if os.getenv("ENVIRONMENT", "").lower() == "production" and not filtered_origins:
        raise RuntimeError(
            "CRITICAL SECURITY CONFIGURATION ERROR: CORS_ORIGINS must be explicitly configured with trusted hostnames in production. Wildcards are forbidden."
        )
    return filtered_origins


class DecoupledCORSMiddleware(CORSMiddleware):
    """
    Decoupled CORS Architecture (Task NR-1.1-A-T08):
    - Dashboard routes (/api/auth, /api/tenant, /api/conversations, /api/databases, etc.)
      strictly enforce the configured explicit dashboard origin allowlist with allow_credentials=True.
      Unauthorized origins cannot receive credentialed responses or succeed at preflights.
    - Standalone widget visitor routes (/api/widget/*, /api/chat/widget, /widget.js, /embed/*)
      support cross-origin requests from host websites without browser credentials,
      delegating origin authorization strictly to the publishable key's allowed_origins registry.
    """

    def __init__(
        self,
        app: ASGIApp,
        allow_origins: list[str],
        allow_credentials: bool = True,
        allow_methods: list[str] = None,
        allow_headers: list[str] = None,
        max_age: int = 600,
    ):
        self.max_age_val = max_age
        super().__init__(
            app=app,
            allow_origins=allow_origins,
            allow_credentials=allow_credentials,
            allow_methods=allow_methods or ["*"],
            allow_headers=allow_headers or ["*"],
            max_age=max_age,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        is_public_telemetry = path == "/api/public/telemetry/event"
        is_widget_endpoint = (
            path.startswith("/api/widget")
            or path.startswith("/api/voice/widget")
            or path == "/api/chat/widget"
            or path == "/widget.js"
            or path.startswith("/embed")
        )

        headers = Headers(scope=scope)
        origin = headers.get("origin")
        method = scope.get("method")

        if is_public_telemetry:
            normalized_origin = (origin or "").strip().rstrip("/").lower()
            allowed_telemetry = {
                (os.getenv("VITE_MARKETING_URL") or "https://www.dataspeak.live").strip().rstrip("/").lower(),
                "https://dataspeak.live",
                "https://www.dataspeak.live",
                (os.getenv("VITE_APP_URL") or "https://app.dataspeak.live").strip().rstrip("/").lower(),
            }
            origin_ok = bool(
                normalized_origin
                and (self.is_allowed_origin(origin) or normalized_origin in allowed_telemetry)
            )
            if origin is not None and method == "OPTIONS" and "access-control-request-method" in headers:
                if not origin_ok:
                    res = PlainTextResponse("Origin not allowed", status_code=403)
                    await res(scope, receive, send)
                    return
                requested_headers = headers.get("access-control-request-headers", "content-type")
                preflight_headers = {
                    "Access-Control-Allow-Origin": origin,
                    "Access-Control-Allow-Methods": "POST, OPTIONS",
                    "Access-Control-Allow-Headers": requested_headers or "content-type",
                    "Access-Control-Max-Age": str(self.max_age_val),
                    "Vary": "Origin",
                }
                res = PlainTextResponse("OK", status_code=200, headers=preflight_headers)
                await res(scope, receive, send)
                return

            async def telemetry_send_wrapper(message: Message) -> None:
                if message["type"] == "http.response.start":
                    message.setdefault("headers", [])
                    res_headers = MutableHeaders(scope=message)
                    if origin_ok and origin:
                        res_headers["Access-Control-Allow-Origin"] = origin
                        existing_vary = res_headers.getlist("Vary")
                        if "Origin" not in existing_vary:
                            res_headers["Vary"] = ", ".join([*existing_vary, "Origin"]) if existing_vary else "Origin"
                    if "access-control-allow-credentials" in res_headers:
                        del res_headers["access-control-allow-credentials"]
                await send(message)

            await self.app(scope, receive, telemetry_send_wrapper)
            return

        if not is_widget_endpoint:
            # Delegate strictly to standard CORSMiddleware with dashboard allowlist & credentials
            async def dashboard_send_wrapper(message: Message) -> None:
                if message["type"] == "http.response.start":
                    message.setdefault("headers", [])
                    res_headers = MutableHeaders(scope=message)
                    if origin and not self.is_allowed_origin(origin):
                        # Ensure unauthorized dashboard origins NEVER receive credential reflection
                        if "access-control-allow-credentials" in res_headers:
                            del res_headers["access-control-allow-credentials"]
                await send(message)

            await super().__call__(scope, receive, dashboard_send_wrapper)
            return

        # Handle widget visitor endpoints without browser credentials
        if origin is not None and method == "OPTIONS" and "access-control-request-method" in headers:
            requested_headers = headers.get("access-control-request-headers", "*")
            preflight_headers = {
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS, PATCH",
                "Access-Control-Allow-Headers": requested_headers or "*",
                "Access-Control-Max-Age": str(self.max_age_val),
                "Vary": "Origin",
            }
            res = PlainTextResponse("OK", status_code=200, headers=preflight_headers)
            await res(scope, receive, send)
            return

        async def widget_send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                res_headers = MutableHeaders(scope=message)
                if origin:
                    res_headers["Access-Control-Allow-Origin"] = origin
                    existing_vary = res_headers.getlist("Vary")
                    if "Origin" not in existing_vary:
                        res_headers["Vary"] = ", ".join([*existing_vary, "Origin"]) if existing_vary else "Origin"
                # Standalone widget visitor requests must never reflect credentials
                if "access-control-allow-credentials" in res_headers:
                    del res_headers["access-control-allow-credentials"]
            await send(message)

        await self.app(scope, receive, widget_send_wrapper)


dashboard_origins = get_dashboard_cors_origins()

# Configure Decoupled CORS: explicit dashboard origins with credentials,
# and separate credential-free origin verification for standalone widget visitors
app.add_middleware(
    DecoupledCORSMiddleware,
    allow_origins=dashboard_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)

app.include_router(users.router)
app.include_router(users.users_router)
app.include_router(tenants.router)
app.include_router(databases.router)
app.include_router(api_keys.router)
app.include_router(chatbot_config.router)
app.include_router(documents.router)
app.include_router(query.router)
app.include_router(chat.router)
# Analytics & Visualization has been retired.  Its feature router is intentionally
# not mounted; core overview, logs, usage and admin endpoints remain available.
app.include_router(analytics.core_router)
app.include_router(admin.router)  # FE-1: platform superadmin console (/api/admin/*)
app.include_router(admin.system_router)  # Global active announcements (/api/system/*)
app.include_router(connections.router)
app.include_router(insights.router)
app.include_router(files.router)
app.include_router(file_insights.router)
app.include_router(widget.router)
app.include_router(erd.router)
app.include_router(glossary.router)
app.include_router(evidence.router)
app.include_router(analyses.router)
app.include_router(feedback.router)
app.include_router(evaluations.router)
app.include_router(alerts.router)
app.include_router(joins.router)
app.include_router(monitoring.router)
app.include_router(enterprise_identity.router)
app.include_router(usage.router)
app.include_router(billing.router)
app.include_router(knowledge_gaps.router)  # FE-2: knowledge gap triage & FAQ loop
app.include_router(ai_credentials.router)  # AI Credentials: key-source choice & BYOK keys
app.include_router(connectors.router)  # FE-3: pluggable connectors & Shopify
app.include_router(voice.router)  # FE-4: dual-channel AI voice support & escalations
app.include_router(public_tools.router)  # SEO-4: stateless public micro-tool endpoints
app.include_router(public_telemetry.router)  # GR-1.1: cookie-free first-party marketing telemetry
app.include_router(mcp_server.router)  # SI-1.1: OAuth MCP server & external server management
app.include_router(governance_policies.router)  # SI-2.2: RLS/CLS policies & PHI pack toggles
app.include_router(actions.router)  # SI-3.1: Governed Action Engine & HITL approvals
app.include_router(channels.router)  # SI-4.1: Slack, Microsoft Teams & WhatsApp Business channels
app.include_router(knowledge_sync.router)  # SI-5.1: Live Knowledge Sync & Source ACL Mirroring
app.include_router(embed_analytics.router)  # SI-6.1: Embeddable BI SDK API


@app.get("/")
def read_root():
    return {"message": "Welcome to DataSpeakAI Platform API"}


@app.get("/health/live")
def health_live():
    """Liveness probe: returns 200 immediately with zero external I/O."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """Readiness probe: checks DB, cached Alembic layout, Redis (if configured), storage, and embedding warmup."""
    global _migrations_verified

    # 1. Database connectivity
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_check = {"ok": True, "detail": "ok"}
    except Exception as exc:
        _migrations_verified = False
        db_check = {"ok": False, "detail": redact_url(str(exc))}

    # 2. Migrations / schema layout (cached once LAYOUT_CURRENT is verified; invalidated on DB failure)
    if not db_check["ok"]:
        migrations_check = {"ok": False, "detail": "skipped_db_unhealthy"}
    elif _migrations_verified:
        migrations_check = {"ok": True, "detail": "LAYOUT_CURRENT (cached)"}
    else:
        try:
            report = inspect_database_layout(engine)
            layout = str(report.get("layout", "unknown"))
            if layout == "LAYOUT_CURRENT":
                _migrations_verified = True
                migrations_check = {"ok": True, "detail": "LAYOUT_CURRENT"}
            else:
                migrations_check = {"ok": False, "detail": redact_url(layout)}
        except Exception as exc:
            migrations_check = {"ok": False, "detail": redact_url(str(exc))}

    # 3. Redis (when configured via REDIS_URL or CELERY_BROKER_URL)
    redis_url = (os.getenv("REDIS_URL") or os.getenv("CELERY_BROKER_URL") or "").strip()
    if not redis_url:
        redis_check = {"ok": True, "detail": "not_configured"}
    else:
        client = None
        try:
            import redis as redis_lib
            client = redis_lib.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
            client.ping()
            redis_check = {"ok": True, "detail": "ok"}
        except Exception as exc:
            redis_check = {"ok": False, "detail": redact_url(str(exc))}
        finally:
            if client is not None:
                try:
                    client.close()
                finally:
                    pool = getattr(client, "connection_pool", None)
                    if pool is not None:
                        pool.disconnect()

    # 4. Storage backend
    try:
        storage_ok, storage_detail = storage_service.health_check()
        storage_check = {"ok": bool(storage_ok), "detail": redact_url(str(storage_detail))}
    except Exception as exc:
        storage_check = {"ok": False, "detail": redact_url(str(exc))}

    # 5. Embedding warmup status
    try:
        emb_status = get_embedding_warmup_status()
        embeddings_check = {
            "ok": bool(emb_status.get("ok", False)),
            "detail": redact_url(str(emb_status.get("detail", ""))),
        }
    except Exception as exc:
        embeddings_check = {"ok": False, "detail": redact_url(str(exc))}

    checks = {
        "database": db_check,
        "migrations": migrations_check,
        "redis": redis_check,
        "storage": storage_check,
        "embeddings": embeddings_check,
    }
    all_ok = all(item["ok"] for item in checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={
            "status": "ready" if all_ok else "not_ready",
            "checks": checks,
        },
    )


@app.get("/widget.js")
def get_widget_script():
    """
    Serves the compiled standalone widget bundle with strict caching and security headers.
    """
    candidates = [
        os.path.join(backend_dir, "..", "dist", "widget.js"),
        os.path.join(backend_dir, "..", "public", "widget.js"),
        os.path.join(backend_dir, "static", "widget.js"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return FileResponse(
                path,
                media_type="application/javascript",
                headers={
                    "Content-Type": "application/javascript",
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "public, max-age=300",
                    "Access-Control-Allow-Origin": "*"
                }
            )
    return JSONResponse(
        status_code=404,
        content={"detail": "Widget bundle not built yet. Run 'npm run build:widget' first."}
    )


@app.get("/embed/{public_key}", response_class=HTMLResponse)
def get_widget_embed_root(public_key: str, request: Request, db: Session = Depends(get_db)):
    """
    Direct root fallback iframe embed page.
    """
    return widget.get_widget_embed_page(public_key, request, db)


@app.get("/api/system/llm-metrics")
def get_system_llm_metrics(current_user: models.User = Depends(require_platform_staff)):
    """
    Returns aggregated LLM gateway telemetry and key health metrics (Admin only).
    """
    from services.llm_metrics import llm_metrics
    return llm_metrics.get_summary()

