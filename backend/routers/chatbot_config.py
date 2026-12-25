from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
import models, schemas
from database import get_db
from dependencies import get_current_user, require_key_manager
from services import net_safety, site_theme_extractor, widget_appearance_service, widget_asset_service

router = APIRouter(prefix="/api/chatbot-config", tags=["chatbot_config"])


def _config_response(db: Session, config: models.ChatbotConfig) -> schemas.ChatbotConfigResponse:
    return schemas.ChatbotConfigResponse(
        id=config.id,
        tenant_id=config.tenant_id,
        created_at=config.created_at,
        theme_color=config.theme_color or widget_appearance_service.DEFAULT_THEME_COLOR,
        widget_title=config.widget_title or "AI Assistant",
        greeting_message=config.greeting_message or "",
        position=config.position,
        welcome_delay=config.welcome_delay if config.welcome_delay is not None else 3,
        max_history=config.max_history if config.max_history is not None else 10,
        sound_enabled=bool(config.sound_enabled),
        appearance=widget_appearance_service.effective_appearance(db, config, config.tenant_id),
        can_remove_branding=widget_appearance_service.can_remove_branding(db, config.tenant_id),
    )


@router.get("", response_model=schemas.ChatbotConfigResponse)
def get_chatbot_config(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    config = db.query(models.ChatbotConfig).filter(models.ChatbotConfig.tenant_id == current_user.tenant_id).first()

    if not config:
        # Create default config if it doesn't exist
        config = models.ChatbotConfig(tenant_id=current_user.tenant_id)
        db.add(config)
        db.commit()
        db.refresh(config)

    return _config_response(db, config)

@router.put("", response_model=schemas.ChatbotConfigResponse)
def update_chatbot_config(
    config_update: schemas.ChatbotConfigCreate,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db)
):
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    appearance = config_update.appearance
    widget_appearance_service.assert_branding_allowed(db, current_user.tenant_id, appearance)

    config = db.query(models.ChatbotConfig).filter(models.ChatbotConfig.tenant_id == current_user.tenant_id).first()

    if not config:
        config = models.ChatbotConfig(tenant_id=current_user.tenant_id)
        db.add(config)

    config.theme_color = config_update.theme_color
    config.greeting_message = config_update.greeting_message
    if config_update.position:
        config.position = config_update.position
    config.welcome_delay = config_update.welcome_delay
    config.max_history = config_update.max_history
    config.widget_title = config_update.widget_title
    config.sound_enabled = config_update.sound_enabled
    if appearance is not None:
        config.appearance_json = appearance.model_dump(mode="json")
        # Old embeds and data-theme consumers read theme_color/position: keep them in step.
        config.theme_color = appearance.colors.primary
        config.position = appearance.shape.position
        # The legacy behaviour columns follow the appearance's behavior block.
        config.welcome_delay = appearance.behavior.teaser.delay_seconds
        config.sound_enabled = appearance.behavior.sound

    db.commit()
    db.refresh(config)
    return _config_response(db, config)


@router.post("/assets", response_model=schemas.WidgetAssetUploadResponse)
async def upload_widget_asset(
    request: Request,
    file: UploadFile = File(...),
    current_user: models.User = Depends(require_key_manager),
):
    """Upload a logo or avatar image for the widget (PNG, JPEG, WebP or GIF, up to 1 MB)."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")
    import os
    from services.api_rate_limiter import api_rate_limiter
    from services.client_ip import extract_client_ip

    api_rate_limiter.check_or_raise(
        "file_upload_user",
        f"user:{current_user.id}",
        limit=int(os.getenv("UPLOAD_LIMIT_USER_PER_5M", "15")),
        window_seconds=300,
    )
    api_rate_limiter.check_or_raise(
        "file_upload_ip",
        extract_client_ip(request),
        limit=int(os.getenv("UPLOAD_LIMIT_IP_PER_5M", "30")),
        window_seconds=300,
    )
    data = await file.read(widget_asset_service.MAX_ASSET_BYTES + 1)
    try:
        asset_id, url = widget_asset_service.store_asset(data)
    except widget_asset_service.AssetRejected as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return schemas.WidgetAssetUploadResponse(asset_id=asset_id, url=url)


@router.post("/sync-from-site", response_model=schemas.WidgetSiteSyncResponse)
async def sync_appearance_from_site(
    body: schemas.WidgetSiteSyncRequest,
    current_user: models.User = Depends(require_key_manager),
    db: Session = Depends(get_db),
):
    """Read one of the organization's allowed origins and return a draft appearance (not saved)."""
    tenant_id = current_user.tenant_id
    if not tenant_id:
        raise HTTPException(status_code=404, detail="User has no associated tenant")

    origin = body.origin.strip().rstrip("/")
    if origin not in widget_appearance_service.tenant_allowed_origins(db, tenant_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Choose one of your widget's allowed origins.",
        )

    remaining = widget_appearance_service.site_sync_cooldown_remaining(tenant_id)
    if remaining is not None:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": f"Please wait {remaining}s before syncing again."},
            headers={"Retry-After": str(remaining)},
        )
    widget_appearance_service.record_site_sync(tenant_id)

    try:
        result = await site_theme_extractor.sync_appearance_from_site(
            origin + "/", tenant_id=tenant_id, user_id=current_user.id
        )
    except net_safety.UnsafeUrlError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except net_safety.FetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return schemas.WidgetSiteSyncResponse(**result)
