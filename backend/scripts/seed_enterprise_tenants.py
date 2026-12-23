"""Dual-mode 3-tenant enterprise testbed seeder for Phase CE-0.

Usage:
    python backend/scripts/seed_enterprise_tenants.py --mode local --reset
    python backend/scripts/seed_enterprise_tenants.py --mode local --verify-only
    python backend/scripts/seed_enterprise_tenants.py --mode live-containers --reset
    python backend/scripts/seed_enterprise_tenants.py --mode prod-cloud --allow-production-demo-seed --reset
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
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
from services.sql_engine import evict_engine_pool  # noqa: E402
from services.crypto_service import encrypt_secret  # noqa: E402
from services.llm_generation_service import has_any_vision_key  # noqa: E402
from scripts.ce_demo_data.corpus_builder import CORPUS_DIR, build_corpus  # noqa: E402
from scripts.ce_demo_data.rich_corpus_builder import RICH_CORPUS_DIR, build_rich_corpus  # noqa: E402
from scripts.ce_demo_data.rich_data import (  # noqa: E402
    build_rich_mongo_fixture,
    build_rich_sqlite_databases,
    compute_rich_summary,
)
from scripts.ce_demo_data.rich_modules import seed_rich_tenant_modules  # noqa: E402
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
logger = logging.getLogger(__name__)


def _get_cached_embeddings():
    global _EMBEDDINGS_CACHE
    if _EMBEDDINGS_CACHE is None:
        from langchain_huggingface import HuggingFaceEmbeddings
        _EMBEDDINGS_CACHE = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
    return _EMBEDDINGS_CACHE


def _extract_document_text(
    file_path: Path,
    file_type: str,
    enable_vision: bool = False,
) -> Tuple[Any, str, int, int, int]:
    """Extract structured content, text, and stats using the real ingestion extractors."""
    if file_type == "pdf":
        extracted = extract_pdf_split_router(str(file_path), enable_vision=enable_vision)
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
        extracted,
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
            storage.delete_prefix(f"connectors/{tid}/")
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

    # Delete rich-profile dashboard module rows in child-first FK order
    db.query(models.AlertFeedback).filter(models.AlertFeedback.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.AlertEvent).filter(models.AlertEvent.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.AlertEvaluationRun).filter(models.AlertEvaluationRun.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.AlertRule).filter(models.AlertRule.tenant_id == tid).delete(synchronize_session=False)

    db.query(models.AnalysisRun).filter(models.AnalysisRun.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.AnalysisSchedule).filter(models.AnalysisSchedule.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.SavedAnalysis).filter(models.SavedAnalysis.tenant_id == tid).delete(synchronize_session=False)

    db.query(models.SourceDependency).filter(models.SourceDependency.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.SchemaDriftEvent).filter(models.SchemaDriftEvent.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.QualityRule).filter(models.QualityRule.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.SourceSchemaSnapshot).filter(models.SourceSchemaSnapshot.tenant_id == tid).delete(synchronize_session=False)

    datasets = db.query(models.Dataset).filter(models.Dataset.tenant_id == tid).all()
    if datasets:
        try:
            from services.storage import get_storage_service
            storage = get_storage_service()
            for ds in datasets:
                if ds.file_path:
                    storage.delete_dataset_file(ds.file_path)
        except Exception as exc:
            logger.warning("Failed to delete dataset file during tenant purge (tenant_id=%s): %s", tid, exc)
        db.query(models.Dataset).filter(models.Dataset.tenant_id == tid).delete(synchronize_session=False)

    user_ids = [u.id for u in db.query(models.User.id).filter(models.User.tenant_id == tid).all()]
    conn_ids = [c.id for c in db.query(models.DatabaseConnection.id).filter(models.DatabaseConnection.tenant_id == tid).all()]
    doc_ids = [d.id for d in db.query(models.Document.id).filter(models.Document.tenant_id == tid).all()]
    wk_ids = [w.id for w in db.query(models.WidgetKey.id).filter(models.WidgetKey.tenant_id == tid).all()]

    # Delete non-CASCADE child tables referencing users/connections/documents/widget_keys/tenant
    db.query(models.QueryLog).filter(models.QueryLog.tenant_id == tid).delete(synchronize_session=False)
    if conn_ids:
        db.query(models.QueryLog).filter(models.QueryLog.database_id.in_(conn_ids)).delete(synchronize_session=False)
    if user_ids:
        db.query(models.QueryLog).filter(models.QueryLog.user_id.in_(user_ids)).delete(synchronize_session=False)
    if wk_ids:
        db.query(models.QueryLog).filter(models.QueryLog.widget_key_id.in_(wk_ids)).delete(synchronize_session=False)

    db.query(models.DashboardLayout).filter(models.DashboardLayout.tenant_id == tid).delete(synchronize_session=False)
    if conn_ids:
        db.query(models.DashboardLayout).filter(models.DashboardLayout.connection_id.in_(conn_ids)).delete(synchronize_session=False)
    if doc_ids:
        db.query(models.DashboardLayout).filter(models.DashboardLayout.document_id.in_(doc_ids)).delete(synchronize_session=False)

    db.query(models.KpiDefinition).filter(models.KpiDefinition.tenant_id == tid).delete(synchronize_session=False)
    if conn_ids:
        db.query(models.KpiDefinition).filter(models.KpiDefinition.connection_id.in_(conn_ids)).delete(synchronize_session=False)
        db.query(models.SchemaRegistry).filter(models.SchemaRegistry.connection_id.in_(conn_ids)).delete(synchronize_session=False)

    db.query(models.AiInsight).filter(models.AiInsight.tenant_id == tid).delete(synchronize_session=False)
    # FE-0..FE-4 expansion rows (Voice, Escalations, Connectors, Governance)
    db.query(models.SupportEscalationMessage).filter(models.SupportEscalationMessage.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.SupportEscalation).filter(models.SupportEscalation.tenant_id == tid).delete(synchronize_session=False)
    voice_session_ids = [
        vs.id for vs in db.query(models.VoiceCallSession.id).filter(models.VoiceCallSession.tenant_id == tid).all()
    ]
    if voice_session_ids:
        db.query(models.VoiceCallTurn).filter(models.VoiceCallTurn.session_id.in_(voice_session_ids)).delete(synchronize_session=False)
    db.query(models.VoiceCallSession).filter(models.VoiceCallSession.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.VoiceConfig).filter(models.VoiceConfig.tenant_id == tid).delete(synchronize_session=False)

    inst_ids = [
        ci.id for ci in db.query(models.ConnectorInstallation.id).filter(models.ConnectorInstallation.tenant_id == tid).all()
    ]
    if inst_ids:
        db.query(models.ConnectorWebhookEvent).filter(models.ConnectorWebhookEvent.installation_id.in_(inst_ids)).delete(synchronize_session=False)
        db.query(models.ConnectorSyncRun).filter(models.ConnectorSyncRun.installation_id.in_(inst_ids)).delete(synchronize_session=False)
    db.query(models.ConnectorSyncRun).filter(models.ConnectorSyncRun.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.ConnectorInstallation).filter(models.ConnectorInstallation.tenant_id == tid).delete(synchronize_session=False)
    try:
        from services.connection_factory import DEFAULT_SQLITE_ROOT
        for wh_file in DEFAULT_SQLITE_ROOT.glob(f"shopify_t{tid}_*.db"):
            try:
                wh_file.unlink()
            except Exception:
                pass
    except Exception:
        pass

    # FE-0.1-A-T01 governance rows (PlatformAuditLog keeps operator history via SET NULL, or clears target_tenant_id)
    db.query(models.PlatformAuditLog).filter(models.PlatformAuditLog.target_tenant_id == tid).delete(synchronize_session=False)
    db.query(models.KnowledgeGap).filter(models.KnowledgeGap.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.TenantQuotaOverride).filter(models.TenantQuotaOverride.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.ApiKey).filter(models.ApiKey.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.TenantInvite).filter(models.TenantInvite.tenant_id == tid).delete(synchronize_session=False)

    if user_ids:
        db.query(models.UserDatabaseAccess).filter(models.UserDatabaseAccess.user_id.in_(user_ids)).delete(synchronize_session=False)

    conv_ids = [c.id for c in db.query(models.Conversation.id).filter(models.Conversation.tenant_id == tid).all()]
    if conv_ids:
        db.query(models.Message).filter(models.Message.conversation_id.in_(conv_ids)).delete(synchronize_session=False)
        db.query(models.Conversation).filter(models.Conversation.id.in_(conv_ids)).delete(synchronize_session=False)

    if wk_ids:
        db.query(models.WidgetKeyDocument).filter(models.WidgetKeyDocument.widget_key_id.in_(wk_ids)).delete(synchronize_session=False)
        db.query(models.WidgetKey).filter(models.WidgetKey.id.in_(wk_ids)).delete(synchronize_session=False)

    if doc_ids:
        db.query(models.DocumentChunk).filter(models.DocumentChunk.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(models.Document).filter(models.Document.id.in_(doc_ids)).delete(synchronize_session=False)

    db.query(models.ApprovedJoin).filter(models.ApprovedJoin.tenant_id == tid).delete(synchronize_session=False)
    db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tid).delete(synchronize_session=False)

    db_conns = db.query(models.DatabaseConnection).filter(models.DatabaseConnection.tenant_id == tid).all()
    for conn in db_conns:
        try:
            evict_engine_pool(conn.id)
        except Exception:
            pass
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


def verify_enterprise_tenants(
    db,
    profile: str = "ci",
    data_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify all 3 tenants, 15 users, DB connections, PII columns, WidgetKeys, and profile artifacts."""
    resolved_profile = (profile or "ci").strip().lower()
    expected_docs = 8 if resolved_profile == "rich" else 6
    expected_published = 2 if resolved_profile == "rich" else 1
    resolved_data_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR

    summary: Dict[str, Any] = {"profile": resolved_profile, "tenants": {}, "ok": True, "errors": []}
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
            if published_docs != expected_published:
                summary["ok"] = False
                summary["errors"].append(
                    f"{spec['name']}: expected {expected_published} widget-published docs, got {published_docs}"
                )

        docs = db.query(models.Document).filter(models.Document.tenant_id == tenant.id, models.Document.is_deleted == False).all()
        if len(docs) != expected_docs:
            summary["ok"] = False
            summary["errors"].append(
                f"{spec['name']}: expected {expected_docs} documents, got {len(docs)}"
            )

        tenant_info: Dict[str, Any] = {
            "tenant_id": tenant.id,
            "users": len(users),
            "connections": [c.name for c in conns],
            "documents": len(docs),
            "widget_published_documents": published_docs,
        }

        if resolved_profile == "rich":
            doc_ids = [d.id for d in docs]
            table_chunk_count = (
                db.query(models.DocumentChunk)
                .filter(
                    models.DocumentChunk.document_id.in_(doc_ids),
                    models.DocumentChunk.content_type == "table",
                )
                .count()
                if doc_ids
                else 0
            )
            if table_chunk_count <= 0:
                summary["ok"] = False
                summary["errors"].append(f"{spec['name']}: expected > 0 table DocumentChunks")

            glossary_count = db.query(models.GlossaryTerm).filter(models.GlossaryTerm.tenant_id == tenant.id).count()
            analyses_count = db.query(models.SavedAnalysis).filter(models.SavedAnalysis.tenant_id == tenant.id).count()
            analysis_runs_count = db.query(models.AnalysisRun).filter(models.AnalysisRun.tenant_id == tenant.id).count()
            alerts_count = db.query(models.AlertRule).filter(models.AlertRule.tenant_id == tenant.id).count()
            alert_events_count = db.query(models.AlertEvent).filter(models.AlertEvent.tenant_id == tenant.id).count()
            quality_count = db.query(models.QualityRule).filter(models.QualityRule.tenant_id == tenant.id).count()
            snapshot_count = db.query(models.SourceSchemaSnapshot).filter(models.SourceSchemaSnapshot.tenant_id == tenant.id).count()
            drift_events_count = db.query(models.SchemaDriftEvent).filter(models.SchemaDriftEvent.tenant_id == tenant.id).count()
            dataset_count = db.query(models.Dataset).filter(models.Dataset.tenant_id == tenant.id).count()

            for label, cnt, minimum in (
                ("glossary_terms", glossary_count, 6),
                ("saved_analyses", analyses_count, 3),
                ("analysis_runs", analysis_runs_count, 1),
                ("alert_rules", alerts_count, 3),
                ("alert_events", alert_events_count, 1),
                ("quality_rules", quality_count, 3),
                ("schema_snapshots", snapshot_count, 2),
                ("drift_events", drift_events_count, 1),
                ("datasets", dataset_count, 1),
            ):
                if cnt < minimum:
                    summary["ok"] = False
                    summary["errors"].append(f"{spec['name']}: expected >= {minimum} {label}, got {cnt}")

            tenant_info.update({
                "table_chunks": table_chunk_count,
                "glossary_terms": glossary_count,
                "saved_analyses": analyses_count,
                "analysis_runs": analysis_runs_count,
                "alert_rules": alerts_count,
                "alert_events": alert_events_count,
                "quality_rules": quality_count,
                "schema_snapshots": snapshot_count,
                "drift_events": drift_events_count,
                "datasets": dataset_count,
            })

        summary["tenants"][slug] = tenant_info

    if resolved_profile == "rich":
        for slug, spec in TENANT_SPECS.items():
            tenant = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
            if tenant is None:
                continue
            vc_count = db.query(models.VoiceConfig).filter(models.VoiceConfig.tenant_id == tenant.id).count()
            if vc_count < 1:
                summary["ok"] = False
                summary["errors"].append(f"{spec['name']}: expected >= 1 VoiceConfig, got {vc_count}")
            if slug == "northstar":
                wk = db.query(models.WidgetKey).filter(models.WidgetKey.public_key == spec["widget_public_key"]).first()
                if not wk or not wk.allow_connector_tools:
                    summary["ok"] = False
                    summary["errors"].append("NorthStar Commerce: expected WidgetKey.allow_connector_tools=True")
                inst_count = (
                    db.query(models.ConnectorInstallation)
                    .filter(
                        models.ConnectorInstallation.tenant_id == tenant.id,
                        models.ConnectorInstallation.provider == "shopify",
                        models.ConnectorInstallation.status == "active",
                    )
                    .count()
                )
                if inst_count < 1:
                    summary["ok"] = False
                    summary["errors"].append("NorthStar Commerce: expected active Shopify ConnectorInstallation")

        for label, cnt, minimum in (
            ("knowledge_gaps", db.query(models.KnowledgeGap).count(), 2),
            ("voice_sessions", db.query(models.VoiceCallSession).count(), 2),
            ("support_escalations", db.query(models.SupportEscalation).count(), 1),
            ("platform_audit_logs", db.query(models.PlatformAuditLog).count(), 1),
        ):
            if cnt < minimum:
                summary["ok"] = False
                summary["errors"].append(f"expansion: expected >= {minimum} {label}, got {cnt}")

    if resolved_profile == "si-expansion":
        from scripts.ce_demo_data.si_expansion_seed import verify_si_expansion_fixtures

        si_check = verify_si_expansion_fixtures(resolved_data_dir)
        summary["si_expansion"] = si_check
        if not si_check.get("ok", False):
            summary["ok"] = False
            summary["errors"].extend(si_check.get("errors", []))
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
    profile: Optional[str] = None,
    enable_vision: Optional[bool] = None,
) -> Dict[str, Any]:
    """Seed or verify the 3-tenant enterprise testbed."""
    is_prod = os.getenv("ENVIRONMENT", "development").strip().lower() == "production"
    if is_prod and not (mode == "prod-cloud" and allow_production_demo_seed):
        raise RuntimeError("Enterprise testbed seeding is strictly disabled when ENVIRONMENT=production.")

    resolved_profile = ("rich" if mode == "prod-cloud" else "ci") if profile is None else profile.strip().lower()
    if resolved_profile not in ("ci", "rich", "si-expansion"):
        raise ValueError(f"Unsupported profile '{profile}'. Expected 'ci', 'rich', or 'si-expansion'.")

    resolved_enable_vision = (
        (mode == "prod-cloud" and has_any_vision_key())
        if enable_vision is None
        else bool(enable_vision)
    )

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
            result = verify_enterprise_tenants(db, profile=resolved_profile, data_dir=resolved_data_dir)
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

        if reset:
            for spec in TENANT_SPECS.values():
                existing = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
                if existing:
                    _purge_tenant(db, existing, resolved_vs_dir)

        # Build local SQLite + Mongo fixtures and ensure corpus exists
        expected_sqlite = {
            k: resolved_data_dir / f"{k}.db"
            for k in ("cloudpulse_billing", "northstar_ops", "medvista_clinical_ops")
        }
        mongo_fixture_path: Optional[Path] = resolved_data_dir / "cloudpulse_telemetry.json"
        rich_summary: Optional[Dict[str, Any]] = None

        if resolved_profile == "rich":
            if reset or not all(p.exists() for p in expected_sqlite.values()):
                sqlite_paths = build_rich_sqlite_databases(resolved_data_dir)
            else:
                sqlite_paths = expected_sqlite
            if reset or not mongo_fixture_path.exists():
                mongo_fixture_path = build_rich_mongo_fixture(resolved_data_dir)
            rich_summary = compute_rich_summary(sqlite_paths, mongo_fixture_path)
            active_corpus_dir = RICH_CORPUS_DIR
            manifest_path = active_corpus_dir / "manifest.json"
            if reset or not manifest_path.exists():
                manifest = build_rich_corpus(rich_summary, active_corpus_dir)
            else:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        else:
            if reset or not all(p.exists() for p in expected_sqlite.values()):
                sqlite_paths = build_sqlite_databases(resolved_data_dir)
            else:
                sqlite_paths = expected_sqlite
            if mode in ("local", "prod-cloud") and (reset or not mongo_fixture_path.exists()):
                mongo_fixture_path = build_mongo_fixture(resolved_data_dir)
            active_corpus_dir = CORPUS_DIR
            manifest_path = active_corpus_dir / "manifest.json"
            if not manifest_path.exists():
                manifest = build_corpus(active_corpus_dir)
            else:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        # Determine which tenants actually need seeding before spending Vision budget
        tenants_to_seed = {
            slug
            for slug, spec in TENANT_SPECS.items()
            if reset or db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first() is None
        }

        # Pre-extract PDFs with vision budget when enabled (prioritizing executive visual briefs)
        pre_extracted: Dict[str, Tuple[Any, str, int, int, int]] = {}
        vision_budget = int(os.getenv("MAX_SEED_VISION_CALLS", "6"))
        if resolved_enable_vision and vision_budget > 0 and tenants_to_seed:
            pdf_entries = [
                m for m in manifest
                if m["file_type"] == "pdf" and m["tenant"] in tenants_to_seed
            ]
            if resolved_profile == "rich":
                pdf_entries.sort(
                    key=lambda m: (
                        0
                        if (
                            "Executive_Visual_Brief" in m["filename"]
                            or (not m.get("widget_published") and "visual" in m["filename"].lower())
                        )
                        else 1
                    )
                )
            vision_targets = pdf_entries[:vision_budget]
            if vision_targets:
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futures = {
                        m["rel_path"]: pool.submit(
                            _extract_document_text,
                            active_corpus_dir / m["rel_path"],
                            m["file_type"],
                            True,
                        )
                        for m in vision_targets
                    }
                    for rel_path, fut in futures.items():
                        pre_extracted[rel_path] = fut.result()

        seeded_summary: Dict[str, Any] = {}
        tenants_by_slug: Dict[str, models.Tenant] = {}
        widget_keys_by_slug: Dict[str, models.WidgetKey] = {}
        admin_users_by_slug: Dict[str, models.User] = {}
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
                    print(f"[SEED] Populating remote PostgreSQL: {rel_key}...", flush=True)
                    populate_remote_relational_db(rel_path, pg_url, "postgresql", reset=reset)
                    print(f"[SEED] Finished remote PostgreSQL: {rel_key}.", flush=True)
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
                    print(f"[SEED] Populating remote MongoDB: {mongo_key}...", flush=True)
                    populate_remote_mongodb(mongo_fixture_path, mongo_uri, mongo_key, reset=reset)
                    print(f"[SEED] Finished remote MongoDB: {mongo_key}.", flush=True)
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
                    print(f"[SEED] Populating remote MySQL: {rel_key}...", flush=True)
                    populate_remote_relational_db(rel_path, mysql_url, "mysql", reset=reset)
                    print(f"[SEED] Finished remote MySQL: {rel_key}.", flush=True)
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
                    print(f"[SEED] Populating remote PostgreSQL: {rel_key}...", flush=True)
                    populate_remote_relational_db(rel_path, pg_url, "postgresql", reset=reset)
                    print(f"[SEED] Finished remote PostgreSQL: {rel_key}.", flush=True)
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

            # 4. Seed GlossaryTerms (rich profile seeds executable terms via seed_rich_tenant_modules)
            if resolved_profile != "rich":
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
                file_path = active_corpus_dir / doc_meta["rel_path"]
                raw_bytes = file_path.read_bytes()
                sha256 = hashlib.sha256(raw_bytes).hexdigest()
                if doc_meta["rel_path"] in pre_extracted:
                    extracted, full_text, total_pages, tbl_cnt, img_cnt = pre_extracted[doc_meta["rel_path"]]
                else:
                    extracted, full_text, total_pages, tbl_cnt, img_cnt = _extract_document_text(
                        file_path,
                        doc_meta["file_type"],
                        enable_vision=False,
                    )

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

                parents, children = chunker.chunk_extracted_content(
                    extracted_content=extracted,
                    document_id=doc_row.id,
                    document_name=doc_meta["filename"],
                )
                if not parents and not children and full_text:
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
                        reference_id=getattr(p_spec, "reference_id", None),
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
                        reference_id=getattr(c_spec, "reference_id", None),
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
                        "reference_id": c_chunk.reference_id,
                    }
                    indexed_text = c_spec.indexed_content or c_spec.content
                    all_child_texts.append(indexed_text)
                    all_child_metadatas.append(meta)
                    all_bm25_chunks.append({
                        "id": c_chunk.id,
                        "content": indexed_text,
                        "metadata": meta,
                    })

                doc_row.embeddings_count = leaf_count

            module_counts: Optional[Dict[str, int]] = None
            if resolved_profile == "rich" and rich_summary is not None:
                module_counts = seed_rich_tenant_modules(
                    db,
                    tenant,
                    slug,
                    user_map=user_map,
                    conn_map=conn_map,
                    summary=rich_summary,
                    sqlite_paths=sqlite_paths,
                    storage_svc=storage_svc,
                    data_dir=resolved_data_dir,
                )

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

            tenant_summary: Dict[str, Any] = {
                "tenant_id": tenant.id,
                "users": len(user_map),
                "connections": list(conn_map.keys()),
                "documents": len(tenant_docs),
                "document_count": len(tenant_docs),
                "indexed_chunks": len(all_child_texts),
            }
            if module_counts is not None:
                tenant_summary["modules"] = module_counts
            seeded_summary[slug] = tenant_summary
            tenants_by_slug[slug] = tenant
            wk_row = db.query(models.WidgetKey).filter(models.WidgetKey.public_key == spec["widget_public_key"]).first()
            if wk_row is not None:
                widget_keys_by_slug[slug] = wk_row
            if admin_user is not None:
                admin_users_by_slug[slug] = admin_user

        expansion_summary: Optional[Dict[str, Any]] = None
        if resolved_profile == "rich" and tenants_by_slug:
            from scripts.ce_demo_data.expansion_seed import seed_expansion_artifacts

            superadmin_user = (
                db.query(models.User)
                .filter(models.User.is_platform_admin == True)  # noqa: E712
                .first()
            )
            expansion_summary = seed_expansion_artifacts(
                db,
                tenants_by_slug=tenants_by_slug,
                widget_keys_by_slug=widget_keys_by_slug,
                admin_users_by_slug=admin_users_by_slug,
                superadmin_user=superadmin_user,
            )
            db.commit()

        si_expansion_summary: Optional[Dict[str, Any]] = None
        if resolved_profile == "si-expansion":
            from scripts.ce_demo_data.si_expansion_seed import seed_si_expansion_fixtures

            if not tenants_by_slug:
                for slug, spec in TENANT_SPECS.items():
                    existing = db.query(models.Tenant).filter(models.Tenant.name == spec["name"]).first()
                    if existing is not None:
                        tenants_by_slug[slug] = existing
            si_expansion_summary = seed_si_expansion_fixtures(resolved_data_dir, tenants_by_slug)

        out_payload: Dict[str, Any] = {
            "mode": mode,
            "profile": resolved_profile,
            "ok": True,
            "elapsed_seconds": round(time.monotonic() - t0, 3),
            "tenants": seeded_summary,
        }
        if expansion_summary is not None:
            out_payload["expansion"] = expansion_summary
        if si_expansion_summary is not None:
            out_payload["si_expansion"] = si_expansion_summary
        return out_payload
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
        "--profile",
        choices=["ci", "rich", "si-expansion"],
        default=None,
        help="Seed profile ('ci', 'rich', or 'si-expansion'). Defaults to 'rich' for prod-cloud, 'ci' otherwise.",
    )
    vision_group = parser.add_mutually_exclusive_group()
    vision_group.add_argument(
        "--enable-vision",
        dest="enable_vision",
        action="store_true",
        default=None,
        help="Enable multimodal vision captioning during PDF extraction (subject to MAX_SEED_VISION_CALLS).",
    )
    vision_group.add_argument(
        "--no-vision",
        dest="enable_vision",
        action="store_false",
        help="Disable multimodal vision captioning during PDF extraction.",
    )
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
        profile=args.profile,
        enable_vision=args.enable_vision,
    )
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok", False) else 1


if __name__ == "__main__":
    raise SystemExit(main())
