"""Stateless public first-party marketing telemetry ingress (GR-1.1-A-T02)."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

import schemas
from database import get_db
from services.api_rate_limiter import api_rate_limiter
from services.client_ip import extract_client_ip
from services.marketing_telemetry_service import (
    compute_visitor_day_hash,
    record_marketing_event,
    sanitize_referrer_host,
)

router = APIRouter(prefix="/api/public/telemetry", tags=["public_telemetry"])


def _telemetry_enabled() -> bool:
    return os.getenv("MARKETING_TELEMETRY_ENABLED", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


@router.post("/event", status_code=202)
def ingest_public_telemetry_event(
    payload: schemas.PublicTelemetryEventIn,
    request: Request,
    db: Session = Depends(get_db),
):
    if not _telemetry_enabled():
        return {"recorded": False}

    client_ip = extract_client_ip(request)
    limit = max(1, int(os.getenv("TELEMETRY_INGEST_LIMIT_PER_MIN", "60")))
    api_rate_limiter.check_or_raise(
        "public_telemetry",
        client_ip,
        limit=limit,
        window_seconds=60,
        detail="Too many telemetry events. Please slow down.",
    )

    user_agent = request.headers.get("user-agent") or ""
    visitor_hash = compute_visitor_day_hash(client_ip, user_agent)
    referrer_host = sanitize_referrer_host(payload.referrer)

    record_marketing_event(
        db,
        event_type=payload.event_type,
        path=payload.path,
        visitor_day_hash=visitor_hash,
        utm_source=payload.utm_source,
        utm_medium=payload.utm_medium,
        utm_campaign=payload.utm_campaign,
        utm_content=payload.utm_content,
        utm_term=payload.utm_term,
        referrer_host=referrer_host,
        metadata=payload.metadata,
        commit=True,
    )
    return {"recorded": True}
