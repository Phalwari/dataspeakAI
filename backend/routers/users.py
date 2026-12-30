from fastapi import APIRouter, Depends, HTTPException, Request, status, UploadFile, File
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast
import models, schemas, auth
from database import get_db
from services import audit_service, oidc_service
from services.api_rate_limiter import api_rate_limiter
from services.client_ip import extract_client_ip
from google.oauth2 import id_token
from google.auth.transport import requests
import hashlib
import hmac
import secrets
import uuid
import os
import resend

OTP_PURPOSE_VERIFY_EMAIL = "verify_email"
OTP_PURPOSE_RESET_PASSWORD = "reset_password"
OTP_TTL_MINUTES = 10
OTP_MAX_STRIKES = 5
OTP_STRIKE_WINDOW_SECONDS = 600


def _otp_signing_secret(secret_key: str | None = None) -> bytes:
    if secret_key:
        return secret_key.encode("utf-8")
    resolved = os.getenv("SECRET_KEY") or getattr(auth, "SECRET_KEY", None) or auth.DEV_DEFAULT_SECRET_KEY
    return str(resolved).encode("utf-8")


def generate_secure_otp_code() -> str:
    """Generate a cryptographically random 6-digit OTP code."""
    return f"{secrets.randbelow(900_000) + 100_000:06d}"


def build_otp_record_code(
    purpose: str,
    email: str,
    otp_code: str,
    secret_key: str | None = None,
) -> str:
    """Return a purpose-bound HMAC-SHA256 OTP digest formatted as ``v2:{purpose}:{hex}``."""
    norm_purpose = purpose.strip().lower()
    norm_email = email.strip().lower()
    norm_code = otp_code.strip()
    message = f"{norm_purpose}:{norm_email}:{norm_code}".encode("utf-8")
    digest = hmac.new(_otp_signing_secret(secret_key), message, hashlib.sha256).hexdigest()
    return f"v2:{norm_purpose}:{digest}"


def verify_otp_record_code(
    stored_value: str,
    *,
    purpose: str,
    email: str,
    candidate_code: str,
    secret_key: str | None = None,
) -> bool:
    """Verify a candidate OTP against a stored ``v2:{purpose}:{hex}`` HMAC digest."""
    norm_purpose = purpose.strip().lower()
    prefix = f"v2:{norm_purpose}:"
    if not stored_value or not isinstance(stored_value, str) or not stored_value.startswith(prefix):
        return False
    expected = build_otp_record_code(norm_purpose, email, candidate_code, secret_key=secret_key)
    return hmac.compare_digest(stored_value, expected)


def _issue_otp(db: Session, *, email: str, purpose: str) -> str:
    """Delete any prior OTP for (email, purpose), persist a new hashed OTP, and return the raw code."""
    norm_email = email.strip().lower()
    prefix = f"v2:{purpose.strip().lower()}:"
    prior_rows = (
        db.query(models.PasswordResetOTP)
        .filter(models.PasswordResetOTP.email == norm_email)
        .all()
    )
    for row in prior_rows:
        if row.otp_code and row.otp_code.startswith(prefix):
            db.delete(row)

    otp_code = generate_secure_otp_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_TTL_MINUTES)
    otp_entry = models.PasswordResetOTP(
        email=norm_email,
        otp_code=build_otp_record_code(purpose, norm_email, otp_code),
        expires_at=expires_at,
    )
    db.add(otp_entry)
    db.commit()
    api_rate_limiter.clear_failures("otp_fail", f"{purpose}:{norm_email}")
    return otp_code


def _verify_and_get_otp_entry(
    db: Session,
    *,
    email: str,
    candidate_code: str,
    purpose: str,
) -> models.PasswordResetOTP | None:
    """Find a valid unexpired purpose-scoped OTP entry; enforce 5-strike deletion."""
    norm_email = email.strip().lower()
    strike_key = f"{purpose}:{norm_email}"
    prefix = f"v2:{purpose.strip().lower()}:"
    now = datetime.now(timezone.utc)

    rows = (
        db.query(models.PasswordResetOTP)
        .filter(models.PasswordResetOTP.email == norm_email)
        .all()
    )
    active_rows = [
        r for r in rows if r.otp_code and r.otp_code.startswith(prefix) and _as_utc(r.expires_at) > now
    ]
    for row in active_rows:
        if verify_otp_record_code(row.otp_code, purpose=purpose, email=norm_email, candidate_code=candidate_code):
            api_rate_limiter.clear_failures("otp_fail", strike_key)
            return row

    strikes = api_rate_limiter.record_failure("otp_fail", strike_key, window_seconds=OTP_STRIKE_WINDOW_SECONDS)
    if strikes >= OTP_MAX_STRIKES:
        for row in active_rows:
            db.delete(row)
        db.commit()
    return None


def _is_production() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() == "production"

router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

AVATARS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads", "avatars")
os.makedirs(AVATARS_DIR, exist_ok=True)
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}


def _as_utc(value: datetime) -> datetime:
    """Normalize database datetimes before comparing them with UTC now."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _apply_signup_attribution(
    db: Session,
    request: Optional[Request],
    tenant: models.Tenant,
    attribution: Optional[schemas.SignupAttributionIn],
    method: str,
) -> None:
    """Persist first-touch acquisition metadata on a newly created tenant and log signup_completed."""
    from services.marketing_telemetry_service import (
        compute_visitor_day_hash,
        normalize_telemetry_path,
        record_marketing_event,
        sanitize_referrer_host,
    )

    utm_source = attribution.utm_source.strip()[:120] if attribution and attribution.utm_source else None
    utm_medium = attribution.utm_medium.strip()[:120] if attribution and attribution.utm_medium else None
    utm_campaign = attribution.utm_campaign.strip()[:160] if attribution and attribution.utm_campaign else None
    utm_content = attribution.utm_content.strip()[:160] if attribution and attribution.utm_content else None
    utm_term = attribution.utm_term.strip()[:160] if attribution and attribution.utm_term else None
    referrer_host = sanitize_referrer_host(attribution.referrer_host) if attribution else None
    landing_path = (
        normalize_telemetry_path(attribution.landing_path)
        if attribution and attribution.landing_path
        else None
    )

    tenant.acquisition_source = utm_source or None
    tenant.acquisition_medium = utm_medium or None
    tenant.acquisition_campaign = utm_campaign or None
    tenant.acquisition_referrer = referrer_host
    tenant.acquisition_landing_path = landing_path

    client_ip = extract_client_ip(request) if request is not None else ""
    user_agent = (request.headers.get("user-agent") or "") if request is not None else ""
    record_marketing_event(
        db,
        event_type="signup_completed",
        path="/signup",
        visitor_day_hash=compute_visitor_day_hash(client_ip, user_agent),
        utm_source=utm_source,
        utm_medium=utm_medium,
        utm_campaign=utm_campaign,
        utm_content=utm_content,
        utm_term=utm_term,
        referrer_host=referrer_host,
        tenant_id=tenant.id,
        metadata={"method": method},
        commit=False,
    )


def _init_trial_subscription(db: Session, tenant_id: int) -> models.Subscription:
    """Initialize a 14-day free trialing subscription for a newly created tenant."""
    subscription = models.Subscription(
        tenant_id=tenant_id,
        plan_tier="free",
        plan_version=1,
        status="trialing",
        currency="usd",
        unit_amount_minor=0,
        current_period_end=datetime.now(timezone.utc) + timedelta(days=14),
    )
    db.add(subscription)
    return subscription



@router.post("/register", response_model=schemas.UserResponse)
def register_user(user: schemas.UserCreate, request: Request = None, db: Session = Depends(get_db)):
    if request is not None:
        client_ip = extract_client_ip(request)
        api_rate_limiter.check_or_raise(
            "auth_register",
            client_ip,
            limit=int(os.getenv("AUTH_REGISTER_LIMIT_PER_10M", "5")),
            window_seconds=600,
            detail="Too many registration attempts. Please try again later.",
        )
    # Check if user already exists
    user_email = user.email.strip().lower()
    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    tenant_id = None
    role = "Admin"

    try:
        if user.invite_token:
            invite = db.query(models.TenantInvite).filter(models.TenantInvite.token == user.invite_token).first()
            if not invite or invite.is_accepted:
                raise HTTPException(status_code=400, detail="Invalid or expired invite token")
            
            # Security Check: Ensure email matches the invitation
            if invite.email.lower() != user.email.lower():
                raise HTTPException(status_code=400, detail="This invite was sent to a different email address")
            
            # Security Check: Ensure invite hasn't expired
            if _as_utc(invite.expires_at) < datetime.now(timezone.utc):
                raise HTTPException(status_code=400, detail="This invitation has expired")

            tenant_id = invite.tenant_id
            role = invite.role
            invite.is_accepted = True
        else:
            if not user.company_name:
                raise HTTPException(status_code=400, detail="Company name is required")
            new_tenant = models.Tenant(name=user.company_name)
            db.add(new_tenant)
            db.flush()
            tenant_id = new_tenant.id

            # Initialize default TenantSettings (Stage 4A)
            tenant_settings = models.TenantSettings(
                tenant_id=tenant_id,
                theme_mode="light",
                notifications_enabled=True
            )
            db.add(tenant_settings)
            _init_trial_subscription(db, tenant_id)
            _apply_signup_attribution(db, request, new_tenant, getattr(user, "attribution", None), method="email")

        hashed_password = auth.get_password_hash(user.password)
        new_user = models.User(
            email=user_email,
            full_name=user.full_name,
            hashed_password=hashed_password,
            tenant_id=tenant_id,
            role=role,
            platform_role=None,
            is_platform_admin=False
        )
        db.add(new_user)
        db.flush() # Populate new_user.id
        
        # Initialize Membership record (Stage 4A)
        matched_role = db.query(models.Role).filter(models.Role.name == role).first()
        membership = models.Membership(
            user_id=new_user.id,
            tenant_id=tenant_id,
            role_id=matched_role.id if matched_role else None,
            is_owner=(not bool(user.invite_token))
        )
        db.add(membership)
        
        # Populate database access if this was an invite
        if user.invite_token:
            invite = db.query(models.TenantInvite).filter(models.TenantInvite.token == user.invite_token).first()
            if invite and invite.database_ids:
                db_ids = [int(id_str) for id_str in invite.database_ids.split(",") if id_str]
                for db_id in db_ids:
                    access = models.UserDatabaseAccess(user_id=new_user.id, database_id=db_id)
                    db.add(access)

        db.commit()
        
        # After commit, new_user.id is populated. 
        
        # Generate and send verification OTP
        otp_code = _issue_otp(db, email=user_email, purpose=OTP_PURPOSE_VERIFY_EMAIL)

        send_otp_email(user_email, otp_code, "Verify your email", "Your verification code is")

        return {
            "id": new_user.id,
            "email": new_user.email,
            "full_name": new_user.full_name,
            "role": new_user.role,
            "is_platform_admin": getattr(new_user, "is_platform_admin", False),
            "is_active": new_user.is_active,
            "is_verified": new_user.is_verified,
            "tenant_id": new_user.tenant_id
        }

    except Exception as e:
        db.rollback()
        print(f"Registration error: {str(e)}")
        if isinstance(e, HTTPException):
            raise e
        detail = "Registration failed. Please try again." if _is_production() else f"Registration failed: {str(e)}"
        raise HTTPException(status_code=500, detail=detail)

@router.post("/login", response_model=schemas.Token)
def login_user(user: schemas.UserLogin, request: Request, db: Session = Depends(get_db)):
    user_email = user.email.strip().lower()
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_login",
        client_ip,
        limit=int(os.getenv("AUTH_LOGIN_LIMIT_PER_MIN", "15")),
        window_seconds=60,
        detail="Too many login attempts. Please wait a minute and try again.",
    )
    fail_key = f"{client_ip}:{user_email}"
    if api_rate_limiter.get_failures("auth_login_fail", fail_key, window_seconds=900) >= int(
        os.getenv("AUTH_LOGIN_MAX_FAILS", "5")
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts for this account. Please try again in 15 minutes.",
            headers={"Retry-After": "900"},
        )
    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not db_user or not auth.verify_password(user.password, db_user.hashed_password):
        api_rate_limiter.record_failure("auth_login_fail", fail_key, window_seconds=900)
        if db_user and db_user.tenant_id:
            audit_service.record_audit_event(
                db=db,
                tenant_id=db_user.tenant_id,
                actor_user_id=db_user.id,
                actor_email=db_user.email,
                action="auth.login_failed",
                target_type="user",
                target_id=str(db_user.id),
                ip_address=client_ip,
                details={"reason": "invalid_credentials"},
                commit=True,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    api_rate_limiter.clear_failures("auth_login_fail", fail_key)
    
    if not getattr(db_user, "is_active", True):
        raise HTTPException(status_code=403, detail="User account is inactive or disabled")

    enforcing_provider = oidc_service.tenant_enforces_sso(db, db_user.tenant_id)
    if enforcing_provider:
        audit_service.record_audit_event(
            db=db,
            tenant_id=db_user.tenant_id,
            actor_user_id=db_user.id,
            actor_email=db_user.email,
            action="auth.login_blocked_sso_enforced",
            target_type="user",
            target_id=str(db_user.id),
            ip_address=client_ip,
            details={"provider_id": enforcing_provider.id, "slug": enforcing_provider.slug},
            commit=True,
        )
        raise HTTPException(
            status_code=403,
            detail="SSO is enforced for your organization. Sign in with Enterprise SSO or use a break-glass recovery code.",
        )

    if not db_user.is_verified:
        raise HTTPException(status_code=403, detail="Please verify your email before logging in.")
    
    access_token_expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = auth.create_access_token(
        data={"sub": db_user.email, "tv": getattr(db_user, "token_version", 1)}, expires_delta=access_token_expires
    )

    audit_service.record_audit_event(
        db=db,
        tenant_id=db_user.tenant_id,
        actor_user_id=db_user.id,
        actor_email=db_user.email,
        action="auth.login",
        target_type="user",
        target_id=str(db_user.id),
        ip_address=client_ip,
        details={"method": "password"},
        commit=True,
    )
    
    return {"access_token": access_token, "token_type": "bearer", "user": db_user}

import requests as sync_requests
import os

@router.post("/github-login", response_model=schemas.Token)
def github_login(data: schemas.GithubLoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_login",
        client_ip,
        limit=int(os.getenv("AUTH_LOGIN_LIMIT_PER_MIN", "15")),
        window_seconds=60,
        detail="Too many login attempts. Please wait a minute and try again.",
    )
    try:
        client_id = os.getenv("GITHUB_CLIENT_ID")
        client_secret = os.getenv("GITHUB_CLIENT_SECRET")
        if not client_id or not client_secret:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="GitHub OAuth credentials (GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET) are not configured."
            )
        
        token_response = sync_requests.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": data.code
            },
            headers={"Accept": "application/json"}
        )
        token_json = token_response.json()
        
        if "error" in token_json:
            raise HTTPException(status_code=400, detail=token_json.get("error_description", "Invalid GitHub code"))
            
        access_token_github = token_json.get("access_token")
        
        # Get user info
        user_response = sync_requests.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {access_token_github}"}
        )
        user_data = user_response.json()
        
        # GitHub might not return email if it's private, we need to fetch emails
        email = user_data.get("email")
        if not email:
            emails_response = sync_requests.get(
                "https://api.github.com/user/emails",
                headers={"Authorization": f"Bearer {access_token_github}"}
            )
            emails = emails_response.json()
            primary_email = next((e["email"] for e in emails if e.get("primary")), None)
            email = primary_email or emails[0]["email"]
            
        name = user_data.get("name") or user_data.get("login")
        normalized_email = str(email).strip().lower()
        
        # Check if user exists
        db_user = db.query(models.User).filter(models.User.email == normalized_email).first()
        
        if not db_user:
            new_tenant = models.Tenant(name=f"{name}'s Company")
            db.add(new_tenant)
            db.flush()
            _init_trial_subscription(db, new_tenant.id)
            _apply_signup_attribution(db, request, new_tenant, getattr(data, "attribution", None), method="github")
            
            import secrets
            dummy_password = auth.get_password_hash(secrets.token_urlsafe(32))
            
            db_user = models.User(
                email=normalized_email,
                full_name=name,
                hashed_password=dummy_password,
                tenant_id=new_tenant.id,
                role="Admin",
                platform_role=None,
                is_platform_admin=False,
                is_verified=True
            )
            db.add(db_user)
            db.commit()
            db.refresh(db_user)
            
        if not getattr(db_user, "is_active", True):
            raise HTTPException(status_code=403, detail="User account is inactive or disabled")

        enforcing_provider = oidc_service.tenant_enforces_sso(db, db_user.tenant_id)
        if enforcing_provider:
            audit_service.record_audit_event(
                db=db,
                tenant_id=db_user.tenant_id,
                actor_user_id=db_user.id,
                actor_email=db_user.email,
                action="auth.login_blocked_sso_enforced",
                target_type="user",
                target_id=str(db_user.id),
                ip_address=client_ip,
                details={"method": "github", "provider_id": enforcing_provider.id, "slug": enforcing_provider.slug},
                commit=True,
            )
            raise HTTPException(
                status_code=403,
                detail="SSO is enforced for your organization. Sign in with Enterprise SSO or use a break-glass recovery code.",
            )

        access_token_expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = auth.create_access_token(
            data={"sub": db_user.email, "tv": getattr(db_user, "token_version", 1)}, expires_delta=access_token_expires
        )

        audit_service.record_audit_event(
            db=db,
            tenant_id=db_user.tenant_id,
            actor_user_id=db_user.id,
            actor_email=db_user.email,
            action="auth.login",
            target_type="user",
            target_id=str(db_user.id),
            ip_address=client_ip,
            details={"method": "github"},
            commit=True,
        )
        
        return {"access_token": access_token, "token_type": "bearer", "user": db_user}
        
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

from dependencies import get_current_user

@router.post("/change-password")
def change_password(data: schemas.UserChangePassword, request: Request, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    current_hash = str(current_user.hashed_password or "")
    if not auth.verify_password(data.current_password, current_hash):
        raise HTTPException(status_code=400, detail="Incorrect current password")
    
    setattr(current_user, "hashed_password", auth.get_password_hash(data.new_password))
    # Bump token version to invalidate all other active sessions (Task NR-1.1-A-T05)
    current_user.token_version = getattr(current_user, "token_version", 1) + 1
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="auth.password_changed",
        target_type="user",
        target_id=str(current_user.id),
        ip_address=request.client.host if request.client else None,
        details={"token_version": current_user.token_version},
        commit=False,
    )
    db.commit()
    access_token_expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    new_token = auth.create_access_token(
        data={"sub": current_user.email, "tv": current_user.token_version},
        expires_delta=access_token_expires,
    )
    return {
        "message": "Password updated successfully",
        "access_token": new_token,
        "token_type": "bearer",
    }


@router.get("/me", response_model=schemas.UserResponse)
def get_user_me(current_user: models.User = Depends(get_current_user)):
    return current_user


@users_router.patch("/me/walkthrough", response_model=schemas.UserResponse)
def update_user_walkthrough_state(
    payload: schemas.WalkthroughStateUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Persist or reset the authenticated user's guided system walkthrough timestamp."""
    current_user.walkthrough_completed_at = (
        datetime.now(timezone.utc) if payload.completed else None
    )
    db.commit()
    db.refresh(current_user)
    return current_user


@router.put("/me", response_model=schemas.UserResponse)
def update_user_me(
    profile_data: schemas.UserProfileUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Update profile information (full_name, email, phone, avatar_url)."""
    if profile_data.full_name is not None:
        name_clean = profile_data.full_name.strip()
        if not name_clean:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        current_user.full_name = name_clean

    if profile_data.email is not None:
        new_email = str(profile_data.email).lower().strip()
        if not new_email:
            raise HTTPException(status_code=400, detail="Email cannot be empty")
        if new_email != current_user.email:
            existing = db.query(models.User).filter(models.User.email == new_email).first()
            if existing and existing.id != current_user.id:
                raise HTTPException(status_code=400, detail="This email is already in use by another account")
            current_user.email = new_email

    if profile_data.phone is not None:
        current_user.phone = profile_data.phone.strip()

    if profile_data.avatar_url is not None:
        current_user.avatar_url = profile_data.avatar_url.strip() if profile_data.avatar_url else None

    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/upload-avatar")
async def upload_user_avatar(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """
    Upload and save user profile picture.
    Enforces strict 5MB streaming limit, Pillow image verification/re-encoding, and durable storage.
    """
    from services.storage import storage_service
    from services.upload_security import (
        MAX_AVATAR_BYTES,
        UploadSecurityError,
        read_upload_bytes_bounded,
        verify_and_reencode_image,
    )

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

    filename = file.filename or "avatar.png"
    ext = os.path.splitext(filename)[1].lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file extension '{ext}'. Only JPG, PNG, WEBP, and GIF images are supported."
        )

    # Check content type if provided
    if file.content_type and file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid image content type '{file.content_type}'."
        )

    max_avatar = int(os.getenv("MAX_AVATAR_BYTES", str(MAX_AVATAR_BYTES)))
    raw_bytes = await read_upload_bytes_bounded(file, max_bytes=max_avatar)
    try:
        clean_bytes, canon_ext, content_type = verify_and_reencode_image(raw_bytes, max_bytes=max_avatar)
    except UploadSecurityError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    # Clean previous uploaded custom avatar file if present
    if current_user.avatar_url and current_user.avatar_url.startswith("/api/auth/avatar/"):
        old_filename = current_user.avatar_url.replace("/api/auth/avatar/", "").strip()
        if old_filename and ".." not in old_filename and "/" not in old_filename and "\\" not in old_filename:
            try:
                storage_service.delete_dataset_file(f"avatars/{old_filename}")
            except Exception as ex:
                print(f"[AVATAR] Old avatar storage cleanup note: {ex}")
            old_path = os.path.join(AVATARS_DIR, old_filename)
            if os.path.isfile(old_path):
                try:
                    os.remove(old_path)
                except Exception as ex:
                    print(f"[AVATAR] Old avatar cleanup note: {ex}")

    unique_filename = f"avatar_u{current_user.id}_{uuid.uuid4().hex[:10]}.{canon_ext}"
    storage_service.put_bytes(f"avatars/{unique_filename}", clean_bytes, content_type=content_type)

    avatar_url = f"/api/auth/avatar/{unique_filename}"
    current_user.avatar_url = avatar_url
    db.commit()
    db.refresh(current_user)

    return {
        "message": "Avatar uploaded successfully",
        "avatar_url": avatar_url,
        "user": current_user
    }


@router.delete("/avatar")
def remove_user_avatar(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    """Remove user custom profile picture and reset to initials."""
    from services.storage import storage_service

    if current_user.avatar_url and current_user.avatar_url.startswith("/api/auth/avatar/"):
        old_filename = current_user.avatar_url.replace("/api/auth/avatar/", "").strip()
        if old_filename and ".." not in old_filename and "/" not in old_filename and "\\" not in old_filename:
            try:
                storage_service.delete_dataset_file(f"avatars/{old_filename}")
            except Exception:
                pass
            old_path = os.path.join(AVATARS_DIR, old_filename)
            if os.path.isfile(old_path):
                try:
                    os.remove(old_path)
                except Exception:
                    pass

    current_user.avatar_url = None
    db.commit()
    db.refresh(current_user)
    return {"message": "Avatar removed successfully", "avatar_url": None}


@router.get("/avatar/{filename}")
def get_avatar_image(filename: str):
    """Serve uploaded user avatar images with strict nosniff and sandbox CSP headers."""
    from services.storage import storage_service

    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Invalid avatar path")

    ext = os.path.splitext(filename)[1].lower()
    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif"
    }
    media_type = media_types.get(ext, "application/octet-stream")
    headers = {
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "inline",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }

    stored_bytes = storage_service.get_bytes(f"avatars/{filename}")
    if stored_bytes is not None:
        return Response(content=stored_bytes, media_type=media_type, headers=headers)

    file_path = os.path.join(AVATARS_DIR, filename)
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="Avatar not found")

    return FileResponse(file_path, media_type=media_type, headers=headers)




import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

def send_otp_email(email: str, otp_code: str, subject: str, message: str):
    if not _is_production():
        print(f"DEBUG: Starting send_otp_email for {email}", flush=True)
    # Try SMTP first (Gmail, etc.)
    smtp_user = os.getenv("EMAIL_USER")
    smtp_pass = os.getenv("EMAIL_PASS")
    smtp_host = os.getenv("EMAIL_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("EMAIL_PORT", 587))

    if smtp_user and smtp_pass:
        if not _is_production():
            print(f"DEBUG: Attempting SMTP with user: {smtp_user}", flush=True)
        try:
            msg = MIMEMultipart()
            msg['From'] = f"DataSpeakAI <{smtp_user}>"
            msg['To'] = email
            msg['Subject'] = subject
            
            body = f"{message}: {otp_code}. It expires in 10 minutes."
            msg.attach(MIMEText(body, 'plain'))
            
            # HTML version
            html = f"<p>{message}: <strong>{otp_code}</strong>. It expires in 10 minutes.</p>"
            msg.attach(MIMEText(html, 'html'))

            server = smtplib.SMTP(smtp_host, smtp_port, timeout=15)
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            server.quit()
            if not _is_production():
                print(f"SUCCESS: Email sent to {email} via SMTP", flush=True)
            return
        except Exception as e:
            print(f"ERROR: SMTP Failed: {str(e)}", flush=True)

    # Fallback to Resend if SMTP fails or isn't configured
    api_key = os.getenv("RESEND_API_KEY")
    if api_key:
        if not _is_production():
            print("DEBUG: Falling back to Resend API", flush=True)
        try:
            resend.api_key = api_key
            resend_payload: Any = {
                "from": "DataSpeakAI <onboarding@resend.dev>",
                "to": email,
                "subject": subject,
                "html": f"<p>{message}: <strong>{otp_code}</strong>. It expires in 10 minutes.</p>"
            }
            resend.Emails.send(resend_payload)
            if not _is_production():
                print(f"SUCCESS: Email sent to {email} via Resend", flush=True)
        except Exception as e:
            print(f"ERROR: Resend Failed: {str(e)}", flush=True)
    else:
        if not _is_production():
            print(f"DEV NOTE: No email provider configured! Development OTP for {email} is: {otp_code}", flush=True)
        else:
            print(f"CRITICAL: No email provider configured! Failed to deliver OTP to {email}", flush=True)


@router.post("/forgot-password")
def forgot_password(data: schemas.ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    user_email = data.email.strip().lower()
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_otp_send_ip",
        client_ip,
        limit=int(os.getenv("AUTH_OTP_SEND_IP_LIMIT_PER_10M", "10")),
        window_seconds=600,
        detail="Too many OTP requests from this IP. Please try again later.",
    )
    api_rate_limiter.check_or_raise(
        "auth_otp_send_email",
        f"{OTP_PURPOSE_RESET_PASSWORD}:{user_email}",
        limit=int(os.getenv("AUTH_OTP_SEND_EMAIL_LIMIT_PER_10M", "3")),
        window_seconds=600,
        detail="Too many password reset requests for this email. Please wait before trying again.",
    )
    if not _is_production():
        print(f"DEBUG: Forgot Password request received for '{user_email}'", flush=True)
    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not db_user:
        # We don't want to reveal if a user exists or not for security
        return {"message": "If an account exists with that email, an OTP has been sent."}

    # Save purpose-scoped HMAC OTP to database (replaces any prior reset OTP for this email)
    try:
        otp_code = _issue_otp(db, email=user_email, purpose=OTP_PURPOSE_RESET_PASSWORD)
    except Exception as e:
        db.rollback()
        print(f"ERROR: Database error saving OTP: {str(e)}", flush=True)
        raise HTTPException(status_code=500, detail="Unable to process request right now.")

    # Send Email via SMTP / Resend
    send_otp_email(user_email, otp_code, "Your Password Reset OTP", "Your OTP for password reset is")

    return {"message": "If an account exists with that email, an OTP has been sent."}


@router.post("/verify-otp")
def verify_otp(data: schemas.VerifyOTPRequest, request: Request, db: Session = Depends(get_db)):
    user_email = data.email.strip().lower()
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_otp_verify",
        client_ip,
        limit=int(os.getenv("AUTH_OTP_VERIFY_IP_LIMIT_PER_10M", "10")),
        window_seconds=600,
        detail="Too many verification attempts. Please try again later.",
    )
    otp_entry = _verify_and_get_otp_entry(
        db,
        email=user_email,
        candidate_code=data.otp_code,
        purpose=OTP_PURPOSE_RESET_PASSWORD,
    )
    if not otp_entry:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    return {"message": "OTP verified successfully"}


@router.post("/reset-password")
def reset_password(data: schemas.ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    user_email = data.email.strip().lower()
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_otp_verify",
        client_ip,
        limit=int(os.getenv("AUTH_OTP_VERIFY_IP_LIMIT_PER_10M", "10")),
        window_seconds=600,
        detail="Too many verification attempts. Please try again later.",
    )
    # Re-verify purpose-scoped HMAC OTP for security during reset
    otp_entry = _verify_and_get_otp_entry(
        db,
        email=user_email,
        candidate_code=data.otp_code,
        purpose=OTP_PURPOSE_RESET_PASSWORD,
    )
    if not otp_entry:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP session")

    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_user.hashed_password = auth.get_password_hash(data.new_password)
    # Bump token version to invalidate all active sessions upon password reset (Task NR-1.1-A-T05)
    db_user.token_version = getattr(db_user, "token_version", 1) + 1

    # Clean up OTP after use
    db.delete(otp_entry)
    audit_service.record_audit_event(
        db=db,
        tenant_id=db_user.tenant_id,
        actor_user_id=db_user.id,
        actor_email=db_user.email,
        action="auth.password_reset",
        target_type="user",
        target_id=str(db_user.id),
        ip_address=client_ip,
        details={"token_version": db_user.token_version},
        commit=False,
    )
    db.commit()

    return {"message": "Password reset successfully"}


@router.post("/verify-email")
def verify_email(data: schemas.EmailVerificationRequest, request: Request, db: Session = Depends(get_db)):
    user_email = data.email.strip().lower()
    client_ip = extract_client_ip(request)
    api_rate_limiter.check_or_raise(
        "auth_otp_verify",
        client_ip,
        limit=int(os.getenv("AUTH_OTP_VERIFY_IP_LIMIT_PER_10M", "10")),
        window_seconds=600,
        detail="Too many verification attempts. Please try again later.",
    )
    otp_entry = _verify_and_get_otp_entry(
        db,
        email=user_email,
        candidate_code=data.otp_code,
        purpose=OTP_PURPOSE_VERIFY_EMAIL,
    )
    if not otp_entry:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")

    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="User not found")

    db_user.is_verified = True
    db.delete(otp_entry)
    db.commit()

    return {"message": "Email verified successfully"}


@router.post("/resend-verification")
def resend_verification(data: schemas.ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    user_email = data.email.strip().lower()
    client_ip = extract_client_ip(request)
    uniform_msg = {"message": "If an unverified account exists with that email, a verification code has been sent."}

    api_rate_limiter.check_or_raise(
        "auth_otp_send_ip",
        client_ip,
        limit=int(os.getenv("AUTH_OTP_SEND_IP_LIMIT_PER_10M", "10")),
        window_seconds=600,
        detail="Too many OTP requests from this IP. Please try again later.",
    )
    api_rate_limiter.check_or_raise(
        "auth_otp_send_email",
        f"{OTP_PURPOSE_VERIFY_EMAIL}:{user_email}",
        limit=int(os.getenv("AUTH_OTP_SEND_EMAIL_LIMIT_PER_10M", "3")),
        window_seconds=600,
        detail="Too many verification email requests. Please wait before trying again.",
    )

    db_user = db.query(models.User).filter(models.User.email == user_email).first()
    if not db_user or db_user.is_verified:
        return uniform_msg

    # Generate and send new purpose-scoped verification OTP
    otp_code = _issue_otp(db, email=user_email, purpose=OTP_PURPOSE_VERIFY_EMAIL)
    send_otp_email(user_email, otp_code, "Verify your email", "Your verification code is")

    return uniform_msg
