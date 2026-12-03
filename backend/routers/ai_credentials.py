"""BYOK (Bring Your Own Key) credential management and usage reporting."""
from datetime import datetime
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models
from database import get_db
from dependencies import get_current_user
from services.byok_service import (
    MAX_KEYS_PER_PROVIDER,
    SUPPORTED_PROVIDERS,
    create_credential,
    decrypt_credential,
    mask_credential,
    usage_report,
    user_credentials,
    validate_provider_key,
)

router = APIRouter(prefix="/api/ai-credentials", tags=["ai_credentials"])


class ByokCredentialCreate(BaseModel):
    provider: str
    label: str = Field(min_length=1, max_length=100)
    api_key: str = Field(min_length=8, max_length=500)
    priority: int = Field(default=100, ge=1, le=1000)
    make_default: bool = False


class ByokCredentialUpdate(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=100)
    status: Optional[str] = None
    priority: Optional[int] = Field(default=None, ge=1, le=1000)
    is_default: Optional[bool] = None


class ByokValidateRequest(BaseModel):
    provider: str
    api_key: str = Field(min_length=8, max_length=500)


def _provider_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        detail = (
            "Provider rejected this API key."
            if code in {401, 403}
            else f"Provider validation failed (HTTP {code})."
        )
        return HTTPException(status_code=400, detail=detail)
    if isinstance(exc, httpx.HTTPError):
        return HTTPException(status_code=502, detail="Could not reach the provider to validate this key.")
    return HTTPException(status_code=400, detail="Could not validate this credential.")


@router.get("/config")
def key_config(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = user_credentials(db, current_user.id)
    providers = {}
    for provider in SUPPORTED_PROVIDERS:
        providers[provider] = {
            "configured": any(row.provider == provider for row in rows),
            "key_count": sum(1 for row in rows if row.provider == provider),
        }
    return {"max_keys_per_provider": MAX_KEYS_PER_PROVIDER, "providers": providers}


@router.get("/byok")
def list_byok_credentials(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = user_credentials(db, current_user.id)
    return {
        "providers": sorted(SUPPORTED_PROVIDERS),
        "credentials": [mask_credential(row) for row in rows],
    }


@router.post("/byok/validate")
def validate_byok_credential(
    payload: ByokValidateRequest,
    current_user: models.User = Depends(get_current_user),
):
    try:
        return validate_provider_key(payload.provider, payload.api_key)
    except Exception as exc:
        raise _provider_error(exc) from exc


@router.post("/byok", status_code=201)
def add_byok_credential(
    payload: ByokCredentialCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        row, validation = create_credential(
            db,
            user_id=current_user.id,
            provider=payload.provider,
            label=payload.label,
            secret=payload.api_key,
            priority=payload.priority,
            make_default=payload.make_default,
            validate=True,
        )
        return {"credential": mask_credential(row), "validation": validation}
    except Exception as exc:
        raise _provider_error(exc) from exc


@router.patch("/byok/{credential_id}")
def update_byok_credential(
    credential_id: int,
    payload: ByokCredentialUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(models.LlmCredential).filter_by(id=credential_id, user_id=current_user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Credential not found.")
    if payload.label is not None:
        row.label = payload.label.strip()
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.status is not None:
        if payload.status not in {"active", "paused"}:
            raise HTTPException(status_code=422, detail="Status must be active or paused.")
        row.status = payload.status
        if payload.status == "active":
            row.last_error = None
    if payload.is_default:
        db.query(models.LlmCredential).filter_by(user_id=current_user.id, provider=row.provider).update(
            {models.LlmCredential.is_default: False}, synchronize_session=False
        )
        row.is_default = True
    db.commit()
    db.refresh(row)
    return mask_credential(row)


@router.post("/byok/{credential_id}/validate")
def revalidate_byok_credential(
    credential_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(models.LlmCredential).filter_by(id=credential_id, user_id=current_user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Credential not found.")
    try:
        result = validate_provider_key(row.provider, decrypt_credential(row))
        row.status = "active"
        row.last_error = None
        row.last_validated_at = datetime.utcnow()
        db.commit()
        return {"credential": mask_credential(row), "validation": result}
    except Exception as exc:
        row.status = "invalid"
        row.last_error = "Provider validation failed"
        row.last_validated_at = datetime.utcnow()
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Provider rejected this credential or could not be reached.",
        ) from exc


@router.delete("/byok/{credential_id}")
def delete_byok_credential(
    credential_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(models.LlmCredential).filter_by(id=credential_id, user_id=current_user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Credential not found.")
    provider = row.provider
    was_default = bool(row.is_default)
    db.delete(row)
    db.commit()
    if was_default:
        replacement = user_credentials(db, current_user.id, provider, include_paused=False)
        if replacement:
            replacement[0].is_default = True
            db.commit()
    return {"message": "Credential deleted securely."}


@router.get("/usage")
def get_byok_usage(
    days: int = 30,
    credential_id: Optional[int] = None,
    provider: Optional[str] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return usage_report(
            db,
            user_id=current_user.id,
            days=days,
            credential_id=credential_id,
            provider=provider,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/model-status")
def model_status(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return configured provider key counts without exposing any secret."""
    result = {}
    for provider in sorted(SUPPORTED_PROVIDERS):
        values = []
        for row in user_credentials(db, current_user.id, provider, include_paused=False):
            try:
                values.append(decrypt_credential(row))
            except Exception:
                continue
        result[provider] = {"byok_keys": len(values), "configured": bool(values)}
    return result
