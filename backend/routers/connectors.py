"""Pluggable connector API router (Shopify OAuth, connect, sync, webhooks) (FE-3)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from dependencies import assert_tenant_active, require_source_manager
from services.connectors.shopify_connector import (
    ShopifyConnector,
    is_shopify_enabled,
    normalize_shop_domain,
    sync_connector_installation,
    validate_shop_domain,
    verify_shopify_hmac,
    verify_shopify_oauth_query_hmac,
)
from services.connectors.warehouse import ConnectorWarehouseManager
from services.crypto_service import decrypt_secret, encrypt_secret

router = APIRouter(prefix="/api/connectors", tags=["Connectors"])

SHOPIFY_SCOPES = "read_orders,read_customers,read_products,read_inventory"


def _require_shopify_enabled() -> None:
    if not is_shopify_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Shopify connector is currently disabled.",
        )


def _state_secret() -> str:
    return (
        os.getenv("SHOPIFY_API_SECRET")
        or os.getenv("SECRET_KEY")
        or "dev-shopify-state-secret"
    )


def _sign_oauth_state(tenant_id: int, user_id: int, shop: str) -> str:
    payload = f"{tenant_id}:{user_id}:{shop}:{int(time.time())}"
    sig = hmac.new(_state_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    import base64
    raw = f"{payload}:{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _verify_oauth_state(state: str, expected_shop: str, max_age_seconds: int = 900) -> tuple[int, int]:
    import base64
    try:
        decoded = base64.urlsafe_b64decode(state.encode("ascii")).decode("utf-8")
        tenant_s, user_s, shop, ts_s, sig = decoded.rsplit(":", 4)
        payload = f"{tenant_s}:{user_s}:{shop}:{ts_s}"
        expected_sig = hmac.new(_state_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, sig):
            raise ValueError("Invalid state signature")
        if shop != normalize_shop_domain(expected_shop):
            raise ValueError("Shop mismatch")
        if time.time() - int(ts_s) > max_age_seconds:
            raise ValueError("State expired")
        return int(tenant_s), int(user_s)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OAuth state") from exc


def _exchange_shopify_oauth_code(shop: str, code: str) -> tuple[str, str]:
    api_key = os.getenv("SHOPIFY_API_KEY", "").strip()
    api_secret = os.getenv("SHOPIFY_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise HTTPException(status_code=500, detail="Shopify OAuth credentials are not configured.")
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            f"https://{shop}/admin/oauth/access_token",
            json={"client_id": api_key, "client_secret": api_secret, "code": code},
        )
        resp.raise_for_status()
        data = resp.json()
        token = data.get("access_token")
        if not token:
            raise HTTPException(status_code=401, detail="Shopify did not return an access token.")
        return str(token), shop


def _token_suffix(encrypted_credentials: Optional[str]) -> Optional[str]:
    if not encrypted_credentials:
        return None
    try:
        raw = decrypt_secret(encrypted_credentials)
        data = json.loads(raw)
        tok = str(data.get("access_token") or "")
        return tok[-4:] if len(tok) >= 4 else tok
    except Exception:
        return None


def _serialize_installation(
    db: Session, inst: models.ConnectorInstallation
) -> schemas.ConnectorInstallationResponse:
    last_run = (
        db.query(models.ConnectorSyncRun)
        .filter(models.ConnectorSyncRun.installation_id == inst.id)
        .order_by(models.ConnectorSyncRun.id.desc())
        .first()
    )
    return schemas.ConnectorInstallationResponse(
        id=inst.id,
        tenant_id=inst.tenant_id,
        provider=inst.provider,
        external_account_id=inst.external_account_id,
        status=inst.status,
        database_connection_id=inst.database_connection_id,
        token_suffix=_token_suffix(inst.encrypted_credentials),
        last_sync_at=inst.last_sync_at,
        created_at=inst.created_at,
        last_run=schemas.ConnectorSyncRunResponse.model_validate(last_run) if last_run else None,
    )


def _upsert_shopify_installation(
    db: Session,
    *,
    tenant_id: int,
    shop_domain: str,
    access_token: str,
    webhook_secret: Optional[str] = None,
) -> models.ConnectorInstallation:
    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.tenant_id == tenant_id,
            models.ConnectorInstallation.provider == "shopify",
            models.ConnectorInstallation.external_account_id == shop_domain,
        )
        .first()
    )
    enc_creds = encrypt_secret(json.dumps({"access_token": access_token}))
    enc_wh = encrypt_secret(webhook_secret.strip()) if webhook_secret and webhook_secret.strip() else None

    if inst is None:
        inst = models.ConnectorInstallation(
            tenant_id=tenant_id,
            provider="shopify",
            external_account_id=shop_domain,
            encrypted_credentials=enc_creds,
            encrypted_webhook_secret=enc_wh,
            status="active",
        )
        db.add(inst)
        db.flush()
    else:
        inst.encrypted_credentials = enc_creds
        if enc_wh is not None:
            inst.encrypted_webhook_secret = enc_wh
        inst.status = "active"
        db.flush()

    wh_mgr = ConnectorWarehouseManager()
    wh_mgr.register_database_connection(
        db,
        tenant_id=tenant_id,
        installation=inst,
        shop_domain=shop_domain,
    )
    db.commit()
    db.refresh(inst)
    return inst


@router.get("", response_model=List[schemas.ConnectorInstallationResponse])
def list_connectors(
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(models.ConnectorInstallation)
        .filter(models.ConnectorInstallation.tenant_id == current_user.tenant_id)
        .order_by(models.ConnectorInstallation.id.desc())
        .all()
    )
    return [_serialize_installation(db, r) for r in rows]


@router.get("/shopify/oauth/start")
def shopify_oauth_start(
    shop: str = Query(..., min_length=3),
    current_user: models.User = Depends(require_source_manager),
):
    _require_shopify_enabled()
    try:
        norm_shop = validate_shop_domain(shop)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    api_key = os.getenv("SHOPIFY_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="SHOPIFY_API_KEY is not configured.")

    backend_url = (os.getenv("BACKEND_PUBLIC_URL") or "http://localhost:8000").rstrip("/")
    redirect_uri = f"{backend_url}/api/connectors/shopify/oauth/callback"
    state = _sign_oauth_state(current_user.tenant_id, current_user.id, norm_shop)
    query = urlencode(
        {
            "client_id": api_key,
            "scope": SHOPIFY_SCOPES,
            "redirect_uri": redirect_uri,
            "state": state,
        }
    )
    return {"authorize_url": f"https://{norm_shop}/admin/oauth/authorize?{query}", "shop_domain": norm_shop}


@router.get("/shopify/oauth/callback")
def shopify_oauth_callback(
    request: Request,
    background_tasks: BackgroundTasks,
    shop: str = Query(...),
    code: str = Query(...),
    state: str = Query(...),
    hmac_param: str = Query(..., alias="hmac"),
    db: Session = Depends(get_db),
):
    _require_shopify_enabled()
    try:
        norm_shop = validate_shop_domain(shop)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    api_secret = os.getenv("SHOPIFY_API_SECRET", "").strip()
    query_dict = {k: v for k, v in request.query_params.items()}
    if not verify_shopify_oauth_query_hmac(query_dict, hmac_param, api_secret):
        raise HTTPException(status_code=401, detail="Invalid Shopify OAuth HMAC.")

    tenant_id, _ = _verify_oauth_state(state, norm_shop)
    assert_tenant_active(db, tenant_id)

    access_token, _ = _exchange_shopify_oauth_code(norm_shop, code)
    inst = _upsert_shopify_installation(
        db,
        tenant_id=tenant_id,
        shop_domain=norm_shop,
        access_token=access_token,
        webhook_secret=api_secret or None,
    )
    _dispatch_sync(background_tasks, inst.id, "initial")
    frontend_url = (os.getenv("FRONTEND_URL") or "http://localhost:5173").rstrip("/")
    return RedirectResponse(url=f"{frontend_url}/dashboard/databases?shopify=connected", status_code=302)


@router.post("/shopify/connect", response_model=schemas.ConnectorInstallationResponse)
def connect_shopify_custom_token(
    req: schemas.ShopifyConnectRequest,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    _require_shopify_enabled()
    try:
        norm_shop = validate_shop_domain(req.shop_domain)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connector = ShopifyConnector(shop_domain=norm_shop, access_token=req.access_token)
    try:
        connector.authorize(use_fixture=bool(req.use_fixture))
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to verify Shopify credentials: {exc}") from exc

    inst = _upsert_shopify_installation(
        db,
        tenant_id=current_user.tenant_id,
        shop_domain=norm_shop,
        access_token=req.access_token,
        webhook_secret=req.webhook_secret,
    )
    if not req.use_fixture:
        _dispatch_sync(background_tasks, inst.id, "initial")
    return _serialize_installation(db, inst)


@router.delete("/{installation_id}")
def disconnect_connector(
    installation_id: int,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.id == installation_id,
            models.ConnectorInstallation.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail="Connector installation not found.")

    inst.status = "disconnected"
    inst.encrypted_credentials = None
    inst.encrypted_webhook_secret = None
    db.commit()
    return {"status": "disconnected", "id": inst.id}


def _run_sync_in_fresh_session(installation_id: int, sync_type: str) -> None:
    from database import SessionLocal
    from services.connectors.registry import default_registry
    from services.crypto_service import decrypt_secret

    session = SessionLocal()
    try:
        inst = session.query(models.ConnectorInstallation).filter_by(id=installation_id).first()
        if inst is None:
            return
        if (inst.provider or "").lower() == "shopify":
            sync_connector_installation(session, installation_id, sync_type=sync_type)
            return
        _ensure_si3_providers_registered()
        cls = default_registry.get(inst.provider)
        creds = {}
        if inst.encrypted_credentials:
            try:
                creds = json.loads(decrypt_secret(inst.encrypted_credentials))
            except Exception:
                creds = {}
        connector = cls(
            tenant_id=inst.tenant_id,
            installation_id=inst.id,
            account_identifier=inst.external_account_id or "",
            credentials=creds,
        )
        run = models.ConnectorSyncRun(
            installation_id=inst.id,
            tenant_id=inst.tenant_id,
            sync_type=sync_type,
            status="running",
        )
        session.add(run)
        session.commit()
        try:
            res = connector.sync_initial() if sync_type == "initial" else connector.sync_incremental()
            run.status = "completed"
            run.records_synced = res.records_synced
        except Exception as exc:
            run.status = "failed"
            run.error_detail = str(exc)[:500]
        from datetime import datetime, timezone
        run.finished_at = datetime.now(timezone.utc)
        session.commit()
    finally:
        session.close()


def _dispatch_sync(background_tasks: BackgroundTasks, installation_id: int, sync_type: str) -> None:
    if os.getenv("CELERY_BROKER_URL", "").strip():
        try:
            from ingestion.task_queue import sync_connector_task
            sync_connector_task.delay(installation_id, sync_type)
            return
        except Exception:
            pass
    background_tasks.add_task(_run_sync_in_fresh_session, installation_id, sync_type)


@router.post("/{installation_id}/sync")
def trigger_connector_sync(
    installation_id: int,
    background_tasks: BackgroundTasks,
    sync_type: str = Query("incremental", pattern="^(initial|incremental)$"),
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.id == installation_id,
            models.ConnectorInstallation.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail="Connector installation not found.")
    if (inst.provider or "").lower() == "shopify":
        _require_shopify_enabled()
    if inst.status != "active":
        raise HTTPException(status_code=400, detail="Connector installation is not active.")
    _dispatch_sync(background_tasks, inst.id, sync_type)
    return {"status": "queued", "installation_id": inst.id, "sync_type": sync_type}


@router.get("/{installation_id}/runs", response_model=List[schemas.ConnectorSyncRunResponse])
def list_connector_runs(
    installation_id: int,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.id == installation_id,
            models.ConnectorInstallation.tenant_id == current_user.tenant_id,
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail="Connector installation not found.")
    return (
        db.query(models.ConnectorSyncRun)
        .filter(models.ConnectorSyncRun.installation_id == inst.id)
        .order_by(models.ConnectorSyncRun.id.desc())
        .limit(20)
        .all()
    )


@router.post("/shopify/webhooks")
async def shopify_webhooks(
    request: Request,
    db: Session = Depends(get_db),
):
    _require_shopify_enabled()
    raw_body = await request.body()
    shop_header = request.headers.get("X-Shopify-Shop-Domain") or ""
    topic = (request.headers.get("X-Shopify-Topic") or "").strip().lower()
    webhook_id = (request.headers.get("X-Shopify-Webhook-Id") or "").strip()
    hmac_header = request.headers.get("X-Shopify-Hmac-Sha256")

    norm_shop = normalize_shop_domain(shop_header)
    if not norm_shop or not webhook_id or not topic:
        raise HTTPException(status_code=401, detail="Missing required Shopify webhook headers.")

    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.provider == "shopify",
            models.ConnectorInstallation.external_account_id == norm_shop,
            models.ConnectorInstallation.status == "active",
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=401, detail="Unknown Shopify installation.")

    secret = None
    if inst.encrypted_webhook_secret:
        try:
            secret = decrypt_secret(inst.encrypted_webhook_secret)
        except Exception:
            secret = None
    if not secret:
        secret = os.getenv("SHOPIFY_API_SECRET", "").strip() or None

    if not verify_shopify_hmac(raw_body, hmac_header, secret):
        raise HTTPException(status_code=401, detail="Invalid Shopify webhook HMAC.")

    assert_tenant_active(db, inst.tenant_id)

    evt = models.ConnectorWebhookEvent(
        provider="shopify",
        external_event_id=webhook_id,
        topic=topic,
        installation_id=inst.id,
        status="processed",
    )
    db.add(evt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate_ignored", "webhook_id": webhook_id}

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    if topic == "app/uninstalled":
        inst.status = "uninstalled"
        inst.encrypted_credentials = None
        inst.encrypted_webhook_secret = None
        db.commit()
        return {"status": "uninstalled", "installation_id": inst.id}

    connector = ShopifyConnector(
        shop_domain=inst.external_account_id,
        tenant_id=inst.tenant_id,
        installation_id=inst.id,
    )
    result = connector.handle_webhook(topic, payload)
    if inst.database_connection_id:
        db_conn = db.query(models.DatabaseConnection).filter_by(id=inst.database_connection_id).first()
        if db_conn:
            db_conn.insights_cache_version = int(db_conn.insights_cache_version or 0) + 1
            db.commit()
    return {"status": "processed", **result}


# ============================================================
# SI-3.1-B: Generalized CRM / Ticketing Connect & Webhook Routes
# ============================================================

_SI3_PROVIDERS = ("zendesk", "jira", "hubspot", "salesforce")


def _ensure_si3_providers_registered() -> None:
    from services.connectors import hubspot_connector, jira_connector, salesforce_connector, zendesk_connector  # noqa: F401


@router.post("/{provider}/connect", response_model=schemas.ConnectorInstallationResponse)
def connect_generic_provider(
    provider: str,
    req: schemas.GenericConnectorConnectRequest,
    current_user: models.User = Depends(require_source_manager),
    db: Session = Depends(get_db),
):
    prov = (provider or "").strip().lower()
    if prov not in _SI3_PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unsupported connector provider: '{provider}'.")

    _ensure_si3_providers_registered()
    from services.crypto_service import encrypt_secret
    from services.oidc_service import validate_fetch_url

    account_id = req.account_identifier.strip()
    if prov == "zendesk" and not re.match(r"^[a-z0-9-]+$", account_id.lower()):
        raise HTTPException(status_code=422, detail="Invalid Zendesk subdomain; expected alphanumeric/hyphens only.")
    if req.instance_url and req.instance_url.strip():
        try:
            validate_fetch_url(req.instance_url.strip())
        except Exception as exc:
            raise HTTPException(status_code=403, detail=f"Instance URL blocked by SSRF policy: {exc}") from exc
    cred_payload = {
        "access_token": req.access_token.strip(),
        "email": (req.email or "").strip() or None,
        "instance_url": (req.instance_url or "").strip() or None,
        "display_name": (req.display_name or "").strip() or None,
    }
    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.tenant_id == current_user.tenant_id,
            models.ConnectorInstallation.provider == prov,
            models.ConnectorInstallation.external_account_id == account_id,
        )
        .first()
    )
    if inst is None:
        inst = models.ConnectorInstallation(
            tenant_id=current_user.tenant_id,
            provider=prov,
            external_account_id=account_id,
            status="active",
        )
        db.add(inst)

    inst.encrypted_credentials = encrypt_secret(json.dumps(cred_payload))
    if req.webhook_secret is not None and req.webhook_secret.strip():
        inst.encrypted_webhook_secret = encrypt_secret(req.webhook_secret.strip())
    inst.status = "active"
    db.commit()
    db.refresh(inst)
    return _serialize_installation(db, inst)


@router.post("/{provider}/webhooks")
async def generic_provider_webhooks(
    provider: str,
    request: Request,
    db: Session = Depends(get_db),
):
    prov = (provider or "").strip().lower()
    if prov not in _SI3_PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unsupported webhook provider: '{provider}'.")

    _ensure_si3_providers_registered()
    from services.connectors.hubspot_connector import verify_hubspot_hmac
    from services.connectors.jira_connector import verify_jira_hmac
    from services.connectors.registry import default_registry
    from services.connectors.salesforce_connector import verify_salesforce_hmac
    from services.connectors.zendesk_connector import verify_zendesk_hmac
    from services.crypto_service import decrypt_secret

    raw_body = await request.body()
    account_id = (
        request.headers.get("X-DataSpeak-Account-Id")
        or request.headers.get("X-Zendesk-Account")
        or request.headers.get("X-HubSpot-Portal-Id")
        or ""
    ).strip()
    event_id = (
        request.headers.get("X-DataSpeak-Event-Id")
        or request.headers.get("X-Webhook-Id")
        or request.headers.get("X-Zendesk-Webhook-Invocation-Id")
        or ""
    ).strip()
    topic = (request.headers.get("X-DataSpeak-Topic") or request.headers.get("X-Event-Topic") or "event").strip()
    sig = (
        request.headers.get("X-DataSpeak-Signature-256")
        or request.headers.get("X-Zendesk-Webhook-Signature")
        or request.headers.get("X-Hub-Signature-256")
        or ""
    ).strip()

    if not account_id or not event_id:
        raise HTTPException(status_code=400, detail="Missing account or webhook event ID header.")

    inst = (
        db.query(models.ConnectorInstallation)
        .filter(
            models.ConnectorInstallation.provider == prov,
            models.ConnectorInstallation.external_account_id == account_id,
            models.ConnectorInstallation.status == "active",
        )
        .first()
    )
    if inst is None:
        raise HTTPException(status_code=404, detail=f"No active '{prov}' installation found for account.")

    assert_tenant_active(db, inst.tenant_id)
    try:
        secret = decrypt_secret(inst.encrypted_webhook_secret) if inst.encrypted_webhook_secret else None
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Webhook secret could not be verified.") from exc
    verifiers = {
        "zendesk": verify_zendesk_hmac,
        "jira": verify_jira_hmac,
        "hubspot": verify_hubspot_hmac,
        "salesforce": verify_salesforce_hmac,
    }
    if not verifiers[prov](raw_body, sig, secret):
        raise HTTPException(status_code=401, detail=f"Invalid {prov} webhook HMAC signature.")

    existing_evt = (
        db.query(models.ConnectorWebhookEvent)
        .filter_by(provider=prov, external_event_id=event_id)
        .first()
    )
    if existing_evt is not None:
        return {"status": "duplicate_ignored", "event_id": event_id}

    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    cls = default_registry.get(prov)
    connector = cls(
        tenant_id=inst.tenant_id,
        installation_id=inst.id,
        account_identifier=inst.external_account_id,
    )
    result = connector.handle_webhook(topic, payload)

    evt = models.ConnectorWebhookEvent(
        provider=prov,
        external_event_id=event_id,
        topic=topic,
        installation_id=inst.id,
        status="processed",
    )
    db.add(evt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate_ignored", "event_id": event_id}
    return {"status": "processed", **result}
