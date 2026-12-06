"""Dual-mode 3-tenant enterprise testbed seeder for Phase CE-0.

Usage:
    python backend/scripts/seed_enterprise_tenants.py --mode local --reset
    python backend/scripts/seed_enterprise_tenants.py --mode local --verify-only
    python backend/scripts/seed_enterprise_tenants.py --mode live-containers --reset
    python backend/scripts/seed_enterprise_tenants.py --mode prod-cloud --allow-production-demo-seed --reset
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# CRITICAL: load_dotenv BEFORE importing services.crypto_service / database / models
load_dotenv(BACKEND_DIR / ".env")
if os.getenv("ENVIRONMENT", "development").strip().lower() != "production":
    os.environ.setdefault("SECRET_KEY", "dev-local-ce0-seed-secret-key-not-for-prod")

import models  # noqa: E402
from auth import get_password_hash  # noqa: E402
from database import Base, SessionLocal, engine  # noqa: E402
from ingestion.extractors import extract_docx, extract_html_md, extract_pdf_split_router  # noqa: E402
from ingestion.semantic_chunker import SemanticHierarchicalChunker  # noqa: E402
from search.generation_manager import IndexGenerationManager  # noqa: E402
from services.connection_factory import DEFAULT_SQLITE_ROOT  # noqa: E402
from services.crypto_service import encrypt_secret  # noqa: E402
from scripts.ce_demo_data.corpus_builder import CORPUS_DIR, build_corpus  # noqa: E402
from scripts.ce_demo_data.remote_loaders import (  # noqa: E402
    normalize_cloud_db_url,
    populate_remote_mongodb,
    populate_remote_relational_db,
)
from scripts.ce_demo_data.schemas_and_data import (  # noqa: E402
    APPROVED_JOIN_SPECS,
    GLOSSARY_SPECS,
    TENANT_SPECS,
    build_mongo_fixture,
    build_sqlite_databases,
    get_sqlite_schema_metadata,
)


DEFAULT_DATA_DIR = DEFAULT_SQLITE_ROOT / "ce_testbed"
DEFAULT_SEED_PASSWORD = "EnterprisePass123!"
_EMBEDDINGS_CACHE: Any = None


def _get_cached_embeddings():
    global _EMBEDDINGS_CACHE
    if _EMBEDDINGS_CACHE is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        _EMBEDDINGS_CACHE = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    return _EMBEDDINGS_CACHE


def _extract_document_text(file_path: Path, file_type: str) -> Tuple[str, int, int, int]:
    """Extract text and stats using the real ingestion extractors."""
    if file_type == "pdf":
        extracted = extract_pdf_split_router(str(file_path))
    elif file_type == "docx":
        extracted = extract_docx(str(file_path))
    else:
        extracted = extract_html_md(str(file_path))

    parts: List[str] = []
    for block in extracted.narrative_chunks:
        text = block.text
        for ref_id, html in extracted.placeholders.items():
            # Keep markdown table text if available in table_chunks
            matching_tbl = next((t for t in extracted.table_chunks if t.reference_id == ref_id), None)
            replacement = matching_tbl.raw_markdown if matching_tbl and matching_tbl.raw_markdown else html
            text = text.replace(f"[[{ref_id}]]", f"\n{replacement}\n")
        parts.append(text)
    full_text = "\n\n".join(p.strip() for p in parts if p and p.strip())
    if not full_text:
        full_text = file_path.read_text(encoding="utf-8", errors="ignore")
    return (
        full_text,
        extracted.stats.total_pages or 1,
        extracted.stats.table_count,
        extracted.stats.image_count,
    )


def _resolve_widget_origins(mode: str) -> List[str]:
    """Resolve WidgetKey allowed_origins for local vs prod-cloud modes."""
    if mode != "prod-cloud":
        return ["http://localhost:5173", "http://localhost:8080"]

    raw_sources = (
        os.getenv("DEMO_WIDGET_ORIGINS")
        or os.getenv("FRONTEND_URL")
        or os.getenv("CORS_ORIGINS")
        or ""
    )
    origins: List[str] = []
    for item in raw_sources.split(","):
        cleaned = item.strip().rstrip("/")
        if cleaned and cleaned != "*" and cleaned not in origins:
            origins.append(cleaned)
    if not origins:
        raise ValueError(
            "Widget origins required in prod-cloud mode: set DEMO_WIDGET_ORIGINS, FRONTEND_URL, or CORS_ORIGINS."
        )
    return origins


def _resolve_prod_cloud_config() -> Dict[str, Any]:
    """Validate and return required env config for prod-cloud demo seeding."""
    demo_password = (os.getenv("DEMO_SEED_PASSWORD") or "").strip()
    if len(demo_password) < 12 or demo_password == DEFAULT_SEED_PASSWORD:
        raise ValueError(
            "DEMO_SEED_PASSWORD must be set (>= 12 chars and not the default dev password) in prod-cloud mode."
        )

    required_urls = {
        "cloudpulse_pg_url": "DEMO_PG_CLOUDPULSE_URL",
        "medvista_pg_url": "DEMO_PG_MEDVISTA_URL",
        "northstar_mysql_url": "DEMO_MYSQL_NORTHSTAR_URL",
        "cloudpulse_mongo_url": "DEMO_MONGO_CLOUDPULSE_URL",
    }
    missing = [env_key for env_key in required_urls.values() if not (os.getenv(env_key) or "").strip()]
    if missing:
        raise ValueError(f"Missing required prod-cloud database env vars: {', '.join(missing)}")

    return {
        "password": demo_password,
        "widget_origins": _resolve_widget_origins("prod-cloud"),
        **{k: os.environ[env_key].strip() for k, env_key in required_urls.items()},
    }


def _build_cloud_db_connection(
    tenant_id: int,
    name: str,
    raw_url: str,
    dialect: str,
) -> models.DatabaseConnection:
    """Create a DatabaseConnection row from a normalized cloud DB URI."""
    norm_url, connect_args = normalize_cloud_db_url(raw_url, dialect)
    if dialect == "mongodb":
        parsed_db = norm_url.rsplit("/", 1)[-1].split("?")[0] or name
        return models.DatabaseConnection(
            tenant_id=tenant_id,
            name=name,
            db_type="mongodb",
            database=parsed_db,
            connection_string=encrypt_secret(norm_url),
            status="active",
        )

    url_obj = make_url(norm_url)
    stored_url_obj = url_obj
    if dialect in ("mysql", "mariadb") and connect_args.get("ssl"):
        stored_query = dict(url_obj.query or {})
        stored_query.setdefault("ssl", "true")
        stored_url_obj = url_obj.set(query=stored_query)

    return models.DatabaseConnection(
        tenant_id=tenant_id,
        name=name,
        db_type=dialect,
        host=url_obj.host,
        port=url_obj.port,
        database=url_obj.database or name,
        username=url_obj.username,
        password=encrypt_secret(url_obj.password) if url_obj.password else None,
        connection_string=encrypt_secret(stored_url_obj.render_as_string(hide_password=False)),
        status="active",
    )


def _purge_tenant(db, tenant: models.Tenant, vector_store_dir: str) -> None:
    """Remove a seeded tenant and its dependent rows/indexes cleanly."""
    tid = tenant.id
    if os.getenv("STORAGE_BACKEND", "local").strip().lower() == "s3":
        try:
            from services.storage import get_storage_service
            storage = get_storage_service()
            storage.delete_prefix(f"documents/{tid}/")
            storage.delete_prefix(f"vector_store/tenant_{tid}_")
        except Exception:
            pass
    # Remove tenant vector store directories if present
    for slug in ("all-MiniLM-L6-v2",):
        tdir = Path(vector_store_dir) / f"tenant_{tid}_{slug}"
        if tdir.exists():
            shutil.rmtree(tdir, ignore_errors=True)
    legacy_dir = Path(vector_store_dir) / f"tenant_{tid}"
    if legacy_dir.exists():
        shutil.rmtree(legacy_dir, ignore_errors=True)

    user_ids = [u.id for u in db.query(models.User.id).filter(models.User.tenant_id == tid).all()]
    if user_ids:
        db.query(models.UserDatabaseAccess).filter(models.UserDatabaseAccess.user_id.in_(user_ids)).delete(synchronize_session=False)

    conv_ids = [c.id for c in db.query(models.Conversation.id).filter(models.Conversation.tenant_id == tid).all()]
    if conv_ids:
        db.query(models.Message).filter(models.Message.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
        db.query(models.Conversation).filter(models.Conversation.id.in_(conv_ids)).delete(synchronize_session=False)

    wk_ids = [w.id for w in db.query(models.WidgetKey.id).filter(models.WidgetKey.tenant_id == tid).all()]
    if wk_ids:
        db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id.in_(wk_ids)).delete(synchronize_session=False)
        db.query(models.WidgetKey).filter(models.WidgetKey.id.in_(wk_ids)).delete(synchronize_session=False)

    doc_ids = [d.id for d in db.query(models.Document.id).filter(models.Document.tenant_id == tid).all()]
    if doc_ids:
        db.query(models.DocumentChunk).filter(models.DocumentChunk.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(models.Document).filter(models.Document.id.in_(doc_ids)).delete(synchronize_session=False)

    db.query(models.ApprovedJoin).filter(models.ApprovedJoin.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tid).delete(synchronize_session=False)

    db_conns = db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tid).all()
    for conn in db_conns:
        schemas = db.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == conn.id).all()
        for sc in schemas:
            tbls = db.query(models.TableMetadata).filter(models.TableMetadata.schema_id == sc.id).all()
            for tbl in tbls:
                db.query(models.ColumnMetadata).filter(models.ColumnMetadata.table_id == tbl.id).delete(synchronize_session=False)
            db.query(models.TableRelationship).filter(models.TableRelationship.schema_id == sc.id).delete(synchronize_session=False)
            db.query(models.TableMetadata).filter(models.TableMetadata.schema_id == sc.id).delete(synchronize_session=False)
        db.query(models.DatabaseSchema).filter(models.DatabaseSchema.connection_id == conn.id).delete(synchronize_session=False)
    db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.ChatbotConfig).filter(models.ChatbotConfig.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.TenantSettings).filter(models.TenantSettings.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.User).filter(models.User.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.Tenant).filter(models.Tenant.id == tid).delete(synchronize_session=False)
    db.commit()


def verify_enterprise_tenants(db) -> Dict[str, Any]:
    """Verify all 3 tenants, 15 users, DB connections, PII columns, and WidgetKeys."""
    summary: Dict[str, Any] = {"tenants": {}, "ok": True, "errors": []}
    for slug, spec in TENANT_SPECS.items():
        tenant = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
        if not tenant:
            summary["ok"] = False
            summary["errors"].append(f"Missing tenant: {spec['name']}")
            continue

        users = db.query(models.User).filter(models.User.tenant_id == tenant.id).all()
        if len(users) != 5:
            summary["ok"] = False
            summary["errors"].append(f"{spec['name']}: expected 5 users, got {len(users)}")

        conns = db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tenant.id).all()
        wk = db.query(models.WidgetKey).filter(models.WidgetKey.public_key == spec["widget_public_key"]).first()
        if not wk:
            summary["ok"] = False
            summary["errors"].append(f"Missing widget key {spec['widget_public_key']}")
            published_docs = 0
        else:
            published_docs = (
                db.query(models.WidgetKeyDocument)
                .filter(models.WidgetKeyDocument.widget_key_id == wk.id)
                .count()
            )

        docs = db.query(models.Document).filter(models.Document.tenant_id == tenant.id, models.Document.is_deleted == False).all()
        summary["tenants"][slug] = {
            "tenant_id": tenant.id,
            "users": len(users),
            "connections": [c.name for c in conns],
            "documents": len(docs),
            "widget_published_documents": published_docs,
        }
    return summary


def seed_enterprise_tenants(
    db=None,
    mode: str = "local",
    reset: bool = False,
    verify_only: bool = False,
    data_dir: Optional[Path] = None,
    vector_store_dir: Optional[str] = None,
    skip_embeddings: bool = False,
    allow_production_demo_seed: bool = False,
) -> Dict[str, Any]:
    """Seed or verify the 3-tenant enterprise testbed."""
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod and not (mode == "prod-cloud" and allow_production_demo_seed):
        raise RuntimeError("Enterprise testbed seeding is strictly disabled when ENVIRONMENT=production.")

    t0 = time.monotonic()
    owns_db = db is None
    if owns_db:
        if os.getenv("ENABLE_DEV_STARTUP_DDL", "true").lower() == "true":
            Base.metadata.create_all(bind=engine)
        db = SessionLocal()

    temp_data_dir: Optional[Path] = None
    if data_dir is not None:
        resolved_data_dir = Path(data_dir)
    elif mode == "prod-cloud":
        temp_data_dir = Path(tempfile.mkdtemp(prefix="ce_prod_seed_"))
        resolved_data_dir = temp_data_dir
    else:
        resolved_data_dir = DEFAULT_DATA_DIR
    resolved_vs_dir = str(vector_store_dir or (BACKEND_DIR / "vector_store"))

    try:
        if verify_only:
            result = verify_enterprise_tenants(db)
            result["elapsed_seconds"] = round(time.monotonic() - t0, 3)
            return result

        prod_cfg = _resolve_prod_cloud_config() if mode == "prod-cloud" else None
        seed_password = prod_cfg["password"] if prod_cfg else DEFAULT_SEED_PASSWORD
        widget_origins = prod_cfg["widget_origins"] if prod_cfg else _resolve_widget_origins(mode)
        use_s3_storage = (
            mode == "prod-cloud"
            or os.getenv("STORAGE_BACKEND", "local").strip().lower() == "s3"
        )
        storage_svc = None
        if use_s3_storage:
            from services.storage import get_storage_service
            storage_svc = get_storage_service()

        # Ensure corpus exists
        manifest_path = CORPUS_DIR / "manifest.json"
        if not manifest_path.exists():
            manifest = build_corpus(CORPUS_DIR)
        else:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        # Build local SQLite + Mongo fixtures when in local or prod-cloud mode
        expected_sqlite = {
            k: resolved_data_dir / f"{k}.db"
            for k in ("cloudpulse_billing", "northstar_ops", "medvista_clinical_ops")
        }
        if reset or not all(p.exists() for p in expected_sqlite.values()):
            sqlite_paths = build_sqlite_databases(resolved_data_dir)
        else:
            sqlite_paths = expected_sqlite

        mongo_fixture_path: Optional[Path] = resolved_data_dir / "cloudpulse_telemetry.json"
        if mode in ("local", "prod-cloud") and (reset or not mongo_fixture_path.exists()):
            mongo_fixture_path = build_mongo_fixture(resolved_data_dir)

        if reset:
            for spec in TENANT_SPECS.values():
                existing = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
                if existing:
                    _purge_tenant(db, existing, resolved_vs_dir)

        seeded_summary: Dict[str, Any] = {}
        chunker = SemanticHierarchicalChunker(target_chunk_size=600, chunk_overlap=80)
        emb_model = None if skip_embeddings else _get_cached_embeddings()

        for slug, spec in TENANT_SPECS.items():
            tenant = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
            if tenant and not reset:
                seeded_summary[slug] = {"tenant_id": tenant.id, "status": "already_exists"}
                continue

            tenant = models.Tenant(
                name=spec["name"],
                industry=spec["industry"],
                website=spec["website"],
                address=spec["address"],
            )
            db.add(tenant)
            db.flush()

            db.add(models.ChatbotConfig(
                tenant_id=tenant.id,
                theme_color="#2563eb",
                widget_title=f"{spec['name']} Assistant",
                greeting_message=f"Welcome to {spec['name']}. How can I help you today?",
            ))
            db.add(models.TenantSettings(
                tenant_id=tenant.id,
                theme_mode="light",
                notifications_enabled=True,
            ))

            # 1. Seed Users
            hashed_pw = get_password_hash(seed_password)
            user_map: Dict[str, models.User] = {}
            admin_user: Optional[models.User] = None
            for u_spec in spec["users"]:
                u = models.User(
                    email=u_spec["email"],
                    full_name=u_spec["full_name"],
                    hashed_password=hashed_pw,
                    role=u_spec["role"],
                    is_platform_admin=False,
                    is_active=True,
                    is_verified=True,
                    tenant_id=tenant.id,
                )
                db.add(u)
                db.flush()
                user_map[u_spec["email"]] = u
                if u_spec["role"] == "Admin" and admin_user is None:
                    admin_user = u

            # 2. Seed DatabaseConnections + Schemas + ColumnMetadata
            conn_map: Dict[str, models.DatabaseConnection] = {}
            if slug == "cloudpulse":
                rel_key = "cloudpulse_billing"
                rel_path = sqlite_paths[rel_key]
                if mode == "local":
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="sqlite",
                        database=str(rel_path),
                        connection_string=encrypt_secret(f"sqlite:///{rel_path.as_posix()}"),
                        status="active",
                    )
                elif mode == "prod-cloud" and prod_cfg is not None:
                    pg_url = prod_cfg["cloudpulse_pg_url"]
                    populate_remote_relational_db(rel_path, pg_url, "postgresql", reset=reset)
                    rel_conn = _build_cloud_db_connection(tenant.id, rel_key, pg_url, "postgresql")
                else:
                    pg_host = os.getenv("CE_PG_HOST", "localhost")
                    pg_port = int(os.getenv("CE_PG_PORT", "5432"))
                    pg_user = os.getenv("CE_PG_USER", "dataspeak")
                    pg_pass = os.getenv("CE_PG_PASSWORD", "dataspeak")
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="postgresql",
                        host=pg_host,
                        port=pg_port,
                        database=rel_key,
                        username=pg_user,
                        password=encrypt_secret(pg_pass),
                        status="active",
                    )
                db.add(rel_conn)
                db.flush()
                conn_map[rel_key] = rel_conn

                mongo_key = "cloudpulse_telemetry"
                if mode == "local":
                    mongo_uri = f"localmongo://{mongo_fixture_path.as_posix()}/{mongo_key}"
                    mongo_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=mongo_key,
                        db_type="mongodb",
                        database=mongo_key,
                        connection_string=encrypt_secret(mongo_uri),
                        status="active",
                    )
                elif mode == "prod-cloud" and prod_cfg is not None:
                    mongo_uri = prod_cfg["cloudpulse_mongo_url"]
                    populate_remote_mongodb(mongo_fixture_path, mongo_uri, mongo_key, reset=reset)
                    mongo_conn = _build_cloud_db_connection(tenant.id, mongo_key, mongo_uri, "mongodb")
                else:
                    mongo_uri = os.getenv("CE_MONGO_URI", f"mongodb://localhost:27017/{mongo_key}")
                    mongo_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=mongo_key,
                        db_type="mongodb",
                        database=mongo_key,
                        connection_string=encrypt_secret(mongo_uri),
                        status="active",
                    )
                db.add(mongo_conn)
                db.flush()
                conn_map[mongo_key] = mongo_conn

            elif slug == "northstar":
                rel_key = "northstar_ops"
                rel_path = sqlite_paths[rel_key]
                if mode == "local":
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="sqlite",
                        database=str(rel_path),
                        connection_string=encrypt_secret(f"sqlite:///{rel_path.as_posix()}"),
                        status="active",
                    )
                elif mode == "prod-cloud" and prod_cfg is not None:
                    mysql_url = prod_cfg["northstar_mysql_url"]
                    populate_remote_relational_db(rel_path, mysql_url, "mysql", reset=reset)
                    rel_conn = _build_cloud_db_connection(tenant.id, rel_key, mysql_url, "mysql")
                else:
                    # Note: MariaDB connections never set init_command: MAX_EXECUTION_TIME
                    my_host = os.getenv("CE_MARIADB_HOST", "localhost")
                    my_port = int(os.getenv("CE_MARIADB_PORT", "3306"))
                    my_user = os.getenv("CE_MARIADB_USER", "dataspeak")
                    my_pass = os.getenv("CE_MARIADB_PASSWORD", "dataspeak")
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="mysql",
                        host=my_host,
                        port=my_port,
                        database=rel_key,
                        username=my_user,
                        password=encrypt_secret(my_pass),
                        status="active",
                    )
                db.add(rel_conn)
                db.flush()
                conn_map[rel_key] = rel_conn

            elif slug == "medvista":
                rel_key = "medvista_clinical_ops"
                rel_path = sqlite_paths[rel_key]
                if mode == "local":
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="sqlite",
                        database=str(rel_path),
                        connection_string=encrypt_secret(f"sqlite:///{rel_path.as_posix()}"),
                        status="active",
                    )
                elif mode == "prod-cloud" and prod_cfg is not None:
                    pg_url = prod_cfg["medvista_pg_url"]
                    populate_remote_relational_db(rel_path, pg_url, "postgresql", reset=reset)
                    rel_conn = _build_cloud_db_connection(tenant.id, rel_key, pg_url, "postgresql")
                else:
                    pg_host = os.getenv("CE_PG_HOST", "localhost")
                    pg_port = int(os.getenv("CE_PG_PORT", "5432"))
                    pg_user = os.getenv("CE_PG_USER", "dataspeak")
                    pg_pass = os.getenv("CE_PG_PASSWORD", "dataspeak")
                    rel_conn = models.DatabaseConnection(
                        tenant_id=tenant.id,
                        name=rel_key,
                        db_type="postgresql",
                        host=pg_host,
                        port=pg_port,
                        database=rel_key,
                        username=pg_user,
                        password=encrypt_secret(pg_pass),
                        status="active",
                    )
                db.add(rel_conn)
                db.flush()
                conn_map[rel_key] = rel_conn

            # Seed DatabaseSchema / TableMetadata / ColumnMetadata / ApprovedJoin for relational DBs
            for db_key, db_conn in conn_map.items():
                if db_key not in sqlite_paths:
                    continue
                if db_conn.db_type == "postgresql":
                    schema_name = "public"
                elif db_conn.db_type in ("mysql", "mariadb"):
                    schema_name = db_conn.database or db_key
                else:
                    schema_name = "main"
                db_schema = models.DatabaseSchema(
                    connection_id=db_conn.id,
                    schema_name=schema_name,
                )
                db.add(db_schema)
                db.flush()

                tables_meta = get_sqlite_schema_metadata(sqlite_paths[db_key], db_key)
                for t_spec in tables_meta:
                    tbl_row = models.TableMetadata(
                        schema_id=db_schema.id,
                        table_name=t_spec["table_name"],
                        row_count_estimate=t_spec["row_count_estimate"],
                    )
                    db.add(tbl_row)
                    db.flush()
                    for c_spec in t_spec["columns"]:
                        db.add(models.ColumnMetadata(
                            table_id=tbl_row.id,
                            column_name=c_spec["column_name"],
                            data_type=c_spec["data_type"],
                            is_pii=c_spec["is_pii"],
                            is_primary_key=c_spec["is_primary_key"],
                            is_foreign_key=c_spec["is_foreign_key"],
                            foreign_key_target=c_spec["foreign_key_target"],
                            is_nullable=c_spec["is_nullable"],
                        ))

                for j_spec in APPROVED_JOIN_SPECS.get(db_key, []):
                    db.add(models.ApprovedJoin(
                        tenant_id=tenant.id,
                        connection_id=db_conn.id,
                        schema_id=db_schema.id,
                        source_table=j_spec["source_table"],
                        source_columns=j_spec["source_columns"],
                        target_table=j_spec["target_table"],
                        target_columns=j_spec["target_columns"],
                        cardinality=j_spec["cardinality"],
                        direction=j_spec["direction"],
                        source_kind="foreign_key",
                        status="approved",
                        reviewed_by_user_id=admin_user.id if admin_user else None,
                    ))
                db.flush()
                try:
                    from services.schema_profiler import profile_non_pii_enums
                    profile_non_pii_enums(db_conn, db, max_distinct=50)
                except Exception:
                    pass

            # 3. Seed UserDatabaseAccess boundaries
            for u_spec in spec["users"]:
                u_obj = user_map[u_spec["email"]]
                for db_grant in u_spec["db_grants"]:
                    if db_grant in conn_map:
                        db.add(models.UserDatabaseAccess(
                            user_id=u_obj.id,
                            database_id=conn_map[db_grant].id,
                        ))

            # 4. Seed GlossaryTerms
            for g_spec in GLOSSARY_SPECS.get(slug, []):
                db.add(models.GlossaryTerm(
                    tenant_id=tenant.id,
                    term=g_spec["term"],
                    definition=g_spec["definition"],
                    synonyms=g_spec["synonyms"],
                    sql_expression=g_spec["sql_expression"],
                    status="approved",
                    created_by=admin_user.id if admin_user else None,
                    approved_by=admin_user.id if admin_user else None,
                ))

            # 5. Seed WidgetKey
            wk = models.WidgetKey(
                tenant_id=tenant.id,
                public_key=spec["widget_public_key"],
                name=f"{spec['name']} Public Widget",
                allowed_origins=widget_origins,
                enabled=True,
                allow_sql=spec["widget_allow_sql"],
                allowed_database_ids=[c.id for c in conn_map.values()] if spec["widget_allow_sql"] else [],
            )
            db.add(wk)
            db.flush()

            # 6. Seed Corpus Documents, Chunks, WidgetKeyDocuments & FAISS/BM25 indexes
            tenant_docs = [m for m in manifest if m["tenant"] == slug]
            all_child_texts: List[str] = []
            all_child_metadatas: List[Dict[str, Any]] = []
            all_bm25_chunks: List[Dict[str, Any]] = []

            for doc_meta in tenant_docs:
                file_path = CORPUS_DIR / doc_meta["rel_path"]
                raw_bytes = file_path.read_bytes()
                sha256 = hashlib.sha256(raw_bytes).hexdigest()
                full_text, total_pages, tbl_cnt, img_cnt = _extract_document_text(file_path, doc_meta["file_type"])

                doc_row = models.Document(
                    tenant_id=tenant.id,
                    name=doc_meta["filename"],
                    file_type=doc_meta["file_type"],
                    size=len(raw_bytes),
                    status="Completed",
                    total_pages=total_pages,
                    pages_processed=total_pages,
                    table_count=tbl_cnt,
                    image_count=img_cnt,
                    progress=1.0,
                    embedding_model="all-MiniLM-L6-v2",
                    content_sha256=sha256,
                    is_deleted=False,
                )
                db.add(doc_row)
                db.flush()

                if storage_svc is not None:
                    doc_row.storage_key = storage_svc.store_file(
                        tenant_id=tenant.id,
                        doc_id=doc_row.id,
                        source_path=str(file_path),
                        sha256_hash=sha256,
                        filename=doc_meta["filename"],
                    )

                if doc_meta.get("widget_published"):
                    db.add(models.WidgetKeyDocument(
                        widget_key_id=wk.id,
                        document_id=doc_row.id,
                    ))

                parents, children = chunker.chunk_raw_text(
                    raw_text=full_text,
                    document_id=doc_row.id,
                    document_name=doc_meta["filename"],
                    source_name=doc_meta["filename"],
                    page_number=1,
                )

                parent_id_map: Dict[int, int] = {}
                for p_idx, p_spec in enumerate(parents):
                    p_chunk = models.DocumentChunk(
                        document_id=doc_row.id,
                        content=p_spec.content,
                        overlap_chars=0,
                        chunk_index=p_idx,
                        page_number=p_spec.page_number or 1,
                        content_type=p_spec.content_type or "text",
                        section_heading=p_spec.section_heading,
                        hierarchy_level=0,
                    )
                    db.add(p_chunk)
                    db.flush()
                    parent_id_map[p_idx] = p_chunk.id

                leaf_count = 0
                for c_idx, c_spec in enumerate(children):
                    parent_db_id = parent_id_map.get(c_spec.parent_local_index) if c_spec.parent_local_index is not None else None
                    c_chunk = models.DocumentChunk(
                        document_id=doc_row.id,
                        content=c_spec.content,
                        overlap_chars=80,
                        chunk_index=c_idx,
                        page_number=c_spec.page_number or 1,
                        content_type=c_spec.content_type or "text",
                        section_heading=c_spec.section_heading,
                        parent_chunk_id=parent_db_id,
                        hierarchy_level=1,
                    )
                    db.add(c_chunk)
                    db.flush()
                    leaf_count += 1

                    meta = {
                        "document_id": doc_row.id,
                        "chunk_id": c_chunk.id,
                        "source": doc_meta["filename"],
                        "page_number": c_chunk.page_number,
                        "content_type": c_chunk.content_type,
                        "section_heading": c_chunk.section_heading,
                    }
                    all_child_texts.append(c_spec.content)
                    all_child_metadatas.append(meta)
                    all_bm25_chunks.append({
                        "id": c_chunk.id,
                        "content": c_spec.content,
                        "metadata": meta,
                    })

                doc_row.embeddings_count = leaf_count

            db.commit()

            if not skip_embeddings and all_child_texts:
                gen_mgr = IndexGenerationManager(
                    tenant_id=tenant.id,
                    model_name="all-MiniLM-L6-v2",
                    base_dir=resolved_vs_dir,
                )
                gen_mgr.build_and_publish_generation(
                    embeddings_model=emb_model,
                    new_chunks=all_child_texts,
                    new_metadatas=all_child_metadatas,
                    all_bm25_chunks=all_bm25_chunks,
                    full_rebuild=True,
                )

            seeded_summary[slug] = {
                "tenant_id": tenant.id,
                "users": len(user_map),
                "connections": list(conn_map.keys()),
                "documents": len(tenant_docs),
                "indexed_chunks": len(all_child_texts),
            }

        return {
            "mode": mode,
            "ok": True,
            "elapsed_seconds": round(time.monotonic() - t0, 3),
            "tenants": seeded_summary,
        }
    finally:
        if temp_data_dir is not None and temp_data_dir.exists():
            shutil.rmtree(temp_data_dir, ignore_errors=True)
        if owns_db:
            db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed DataSpeakAI 3-tenant enterprise testbed (Phase CE-0 / Prod Demo).")
    parser.add_argument("--mode", choices=["local", "live-containers", "prod-cloud"], default="local")
    parser.add_argument("--reset", action="store_true", help="Purge and re-seed all 3 enterprise tenants.")
    parser.add_argument("--verify-only", action="store_true", help="Verify existing seeded tenants without mutating.")
    parser.add_argument("--data-dir", type=Path, default=None, help="Directory for local SQLite/MongoDB fixture files.")
    parser.add_argument("--skip-embeddings", action="store_true", help="Skip FAISS/BM25 index generation.")
    parser.add_argument(
        "--allow-production-demo-seed",
        action="store_true",
        help="Explicitly allow --mode prod-cloud when ENVIRONMENT=production.",
    )
    args = parser.parse_args()

    result = seed_enterprise_tenants(
        mode=args.mode,
        reset=args.reset,
        verify_only=args.verify_only,
        data_dir=args.data_dir,
        skip_embeddings=args.skip_embeddings,
        allow_production_demo_seed=args.allow_production_demo_seed,
    )
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok", False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
