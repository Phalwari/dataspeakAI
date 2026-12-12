"""Widget appearance: effective settings, plan gating and legacy fallback.

The appearance lives in ``chatbot_configs.appearance_json`` (one per organization) and is
validated by ``schemas.WidgetAppearance``. Rows saved before the upgrade have no appearance:
their look is derived from the legacy ``theme_color`` so existing widgets render unchanged.

Hiding the "Powered by" footer is a paid-plan feature. It is enforced when saving *and* when
serving, so an organization that downgrades gets the footer back without re-saving.
"""

from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Dict, Optional

from pydantic import ValidationError
from sqlalchemy.orm import Session

import models
import schemas

logger = logging.getLogger(__name__)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_THEME_COLOR = "#3b82f6"


def _safe_primary(theme_color: Optional[str]) -> str:
    color = (theme_color or "").strip()
    return color.lower() if _HEX_RE.match(color) else DEFAULT_THEME_COLOR


def default_appearance(theme_color: Optional[str] = None) -> schemas.WidgetAppearance:
    """Defaults matching the pre-upgrade widget, tinted with the legacy theme color."""
    primary = _safe_primary(theme_color)
    appearance = schemas.WidgetAppearance()
    colors = appearance.colors
    colors.primary = primary
    colors.header_bg = primary
    colors.user_bubble = primary
    colors.launcher_bg = primary
    return appearance


def parse_appearance(raw: Any, theme_color: Optional[str] = None) -> schemas.WidgetAppearance:
    """Validate a stored appearance; fall back to defaults if it is missing or no longer valid."""
    if isinstance(raw, dict) and raw:
        try:
            return schemas.WidgetAppearance.model_validate(raw)
        except ValidationError as exc:
            # Stored JSON predates a bound change: never break the public widget over it.
            logger.warning("Stored widget appearance failed validation (%d errors); using defaults", len(exc.errors()))
    return default_appearance(theme_color)


def can_remove_branding(db: Session, tenant_id: int) -> bool:
    """Paid plans (pro, enterprise) may hide the "Powered by" footer."""
    try:
        from services import billing_service

        entitlements = billing_service.get_effective_entitlements(db, tenant_id)
        return str(entitlements.get("plan_tier") or "free").lower() != "free"
    except Exception as exc:  # billing must never break widget rendering
        logger.warning("Could not resolve plan for branding gate: %s", exc.__class__.__name__)
        return False


BRANDING_REMOVAL_ERROR = {
    "code": "BRANDING_REMOVAL_REQUIRES_PAID_PLAN",
    "message": "Hiding the \"Powered by DataSpeakAI\" footer requires a paid plan.",
}


def assert_branding_allowed(db: Session, tenant_id: int, appearance: Optional[schemas.WidgetAppearance]) -> None:
    """Refuse to save a look that hides the footer unless the organization is on a paid plan."""
    if appearance is not None and not appearance.branding.show_branding and not can_remove_branding(db, tenant_id):
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail=BRANDING_REMOVAL_ERROR)


def effective_appearance(
    db: Session,
    cfg: Optional[models.ChatbotConfig],
    tenant_id: int,
    widget_key: Optional[models.WidgetKey] = None,
) -> Dict[str, Any]:
    """The appearance to render, with the branding gate applied.

    A widget key with its own look (``widget_keys.appearance_json``) uses that full copy;
    otherwise the organization's stored or legacy-derived look is used.
    """
    theme_color = getattr(cfg, "theme_color", None) if cfg else None
    raw = getattr(widget_key, "appearance_json", None) if widget_key is not None else None
    if raw is None:
        raw = getattr(cfg, "appearance_json", None) if cfg else None
    appearance = parse_appearance(raw, theme_color)
    if not appearance.branding.show_branding and not can_remove_branding(db, tenant_id):
        appearance.branding.show_branding = True
    return appearance.model_dump(mode="json")


def effective_texts(
    cfg: Optional[models.ChatbotConfig], widget_key: Optional[models.WidgetKey] = None
) -> Dict[str, str]:
    """Header title and greeting: the widget's own while it has its own look, else the organization's."""
    title = getattr(cfg, "widget_title", None) or "AI Assistant"
    greeting = getattr(cfg, "greeting_message", None) or "Hello! How can I help you today?"
    if widget_key is not None and getattr(widget_key, "appearance_json", None) is not None:
        title = widget_key.widget_title or title
        greeting = widget_key.greeting_message or greeting
    return {"widget_title": title, "greeting_message": greeting}


# ----------------------------------------------------------------------------- site sync cooldown

SITE_SYNC_COOLDOWN_SECONDS = int(os.getenv("WIDGET_SITE_SYNC_COOLDOWN_SECONDS", "30"))
_site_sync_last: Dict[int, float] = {}


def site_sync_cooldown_remaining(tenant_id: int) -> Optional[int]:
    """Seconds until this organization may sync again, or None."""
    last = _site_sync_last.get(tenant_id)
    if last is None:
        return None
    elapsed = time.time() - last
    if elapsed < SITE_SYNC_COOLDOWN_SECONDS:
        return max(1, int(SITE_SYNC_COOLDOWN_SECONDS - elapsed))
    return None


def record_site_sync(tenant_id: int) -> None:
    _site_sync_last[tenant_id] = time.time()


def clear_site_sync_cooldowns_for_testing() -> None:
    _site_sync_last.clear()


def tenant_allowed_origins(db: Session, tenant_id: int) -> set:
    """Concrete origins (no wildcards) across the organization's widget keys."""
    origins = set()
    for key in db.query(models.WidgetKey).filter(models.WidgetKey.tenant_id == tenant_id).all():
        for origin in key.allowed_origins or []:
            if isinstance(origin, str) and origin.strip() and "*" not in origin:
                origins.add(origin.strip().rstrip("/"))
    return origins
