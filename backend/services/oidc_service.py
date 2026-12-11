"""Enterprise OIDC SSO configuration, discovery, verification, linking & recovery service (NR-5.2-A)."""

import hashlib
import ipaddress
import os
import re
import secrets
import socket
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode, urlparse

import jwt
import requests
from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from jwt.exceptions import InvalidTokenError
from sqlalchemy import func
from sqlalchemy.orm import Session

import auth
import models
import schemas
from crypto import decrypt_password, encrypt_password
from services import audit_service

ALLOWED_SSO_ROLES = {"Admin", "Developer", "Business Owner", "Analyst", "Viewer"}
ROLE_PRIORITY = {
    "Admin": 5,
    "Developer": 4,
    "Business Owner": 3,
    "Analyst": 2,
    "Viewer": 1,
}
ALLOWED_ASYMMETRIC_ALGS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256"}
ALLOWED_SYMMETRIC_ALGS = {"HS256", "HS384", "HS512"}
_BLOCKED_HOSTNAMES = {"metadata.google.internal", "metadata", "169.254.169.254"}

# Break-glass codes: each admin holds a set of single-use codes that last long enough to keep
# in a password manager or safe, so an IdP outage while Enforce SSO is on never locks the
# organization out.
RECOVERY_CODE_COUNT = 10
_RECOVERY_DEFAULT_VALID_DAYS = 365
_RECOVERY_MAX_VALID_DAYS = 730


def recovery_code_valid_days() -> int:
    """Validity of a new set of break-glass codes (BREAK_GLASS_CODE_VALID_DAYS, 1..730, default 365)."""
    try:
        days = int(os.getenv("BREAK_GLASS_CODE_VALID_DAYS", str(_RECOVERY_DEFAULT_VALID_DAYS)))
    except ValueError:
        days = _RECOVERY_DEFAULT_VALID_DAYS
    return max(1, min(_RECOVERY_MAX_VALID_DAYS, days))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_dev_or_test() -> bool:
    return os.getenv("ENVIRONMENT", "development").strip().lower() in ("development", "test", "")


def _is_forbidden_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_oidc_url(url: str, *, allow_dev_localhost: bool = True) -> str:
    """Validate OIDC issuer/endpoint URL scheme and reject unsafe SSRF IP literals."""
    if not url or not isinstance(url, str):
        raise HTTPException(status_code=422, detail="OIDC URL must be a non-empty string")
    cleaned = url.strip()
    if any(c.isspace() for c in cleaned):
        raise HTTPException(status_code=422, detail="OIDC URL must not contain whitespace")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if not parsed.netloc or not parsed.hostname:
        raise HTTPException(status_code=422, detail="Invalid OIDC URL structure")
    if "@" in parsed.netloc:
        raise HTTPException(status_code=422, detail="OIDC URL must not contain embedded credentials")

    hostname = parsed.hostname.lower().strip("[]")
    is_localhost = hostname in ("localhost", "127.0.0.1", "::1")

    if scheme != "https":
        if not (scheme == "http" and allow_dev_localhost and _is_dev_or_test() and is_localhost):
            raise HTTPException(
                status_code=422,
                detail="OIDC URLs must use HTTPS (HTTP is only allowed for localhost in dev/test)",
            )

    if hostname in _BLOCKED_HOSTNAMES:
        raise HTTPException(status_code=422, detail="OIDC URL hostname is prohibited")

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if _is_forbidden_ip(ip_obj):
            if not (allow_dev_localhost and _is_dev_or_test() and ip_obj.is_loopback):
                raise HTTPException(status_code=422, detail="OIDC URL points to a prohibited private or link-local IP")
    except ValueError:
        pass

    return cleaned


def validate_fetch_url(url: str) -> str:
    """Strictly validate an outbound discovery/JWKS URL against SSRF private/link-local targets."""
    cleaned = validate_oidc_url(url, allow_dev_localhost=False)
    parsed = urlparse(cleaned)
    hostname = (parsed.hostname or "").lower().strip("[]")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)

    if os.getenv("ALLOW_PRIVATE_OIDC_HOSTS", "").strip().lower() == "true":
        return cleaned

    if hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or hostname in _BLOCKED_HOSTNAMES:
        raise HTTPException(status_code=400, detail="Outbound OIDC fetch to internal/loopback host is blocked")

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if _is_forbidden_ip(ip_obj):
            raise HTTPException(status_code=400, detail="Outbound OIDC fetch to private or link-local IP is blocked")
        return cleaned
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise HTTPException(status_code=400, detail="Could not resolve OIDC endpoint hostname")

    for _, _, _, _, sockaddr in addr_info:
        resolved_ip = ipaddress.ip_address(sockaddr[0])
        if _is_forbidden_ip(resolved_ip):
            raise HTTPException(
                status_code=400,
                detail="Outbound OIDC fetch resolved to a prohibited private or internal IP",
            )

    return cleaned


def _validate_redirect_uri(redirect_uri: str) -> str:
    cleaned = (redirect_uri or "").strip()
    if not cleaned or any(c.isspace() for c in cleaned):
        raise HTTPException(status_code=422, detail="Invalid redirect_uri")
    parsed = urlparse(cleaned)
    if (parsed.scheme or "").lower() not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=422, detail="redirect_uri must be an http or https URL")
    return cleaned


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return (base or "oidc-provider")[:80]


def _generate_unique_slug(db: Session, name: str, requested_slug: Optional[str]) -> str:
    if requested_slug:
        existing = (
            db.query(models.TenantIdentityProvider)
            .filter(models.TenantIdentityProvider.slug == requested_slug)
            .first()
        )
        if existing:
            raise HTTPException(status_code=409, detail=f"Provider slug '{requested_slug}' is already in use")
        return requested_slug

    candidate = _slugify(name)
    for _ in range(5):
        existing = (
            db.query(models.TenantIdentityProvider)
            .filter(models.TenantIdentityProvider.slug == candidate)
            .first()
        )
        if not existing:
            return candidate
        candidate = f"{_slugify(name)[:70]}-{secrets.token_hex(3)}"
    return f"{_slugify(name)[:64]}-{secrets.token_hex(6)}"


def list_providers(db: Session, tenant_id: int) -> List[models.TenantIdentityProvider]:
    return (
        db.query(models.TenantIdentityProvider)
        .filter(models.TenantIdentityProvider.tenant_id == tenant_id)
        .order_by(models.TenantIdentityProvider.created_at.desc(), models.TenantIdentityProvider.id.desc())
        .all()
    )


def get_tenant_provider(db: Session, tenant_id: int, provider_id: int) -> models.TenantIdentityProvider:
    provider = (
        db.query(models.TenantIdentityProvider)
        .filter(
            models.TenantIdentityProvider.id == provider_id,
            models.TenantIdentityProvider.tenant_id == tenant_id,
        )
        .first()
    )
    if not provider:
        raise HTTPException(status_code=404, detail="OIDC provider not found")
    return provider


def create_provider(
    db: Session,
    tenant_id: int,
    payload: schemas.OIDCProviderCreate,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> models.TenantIdentityProvider:
    issuer_url = validate_oidc_url(payload.issuer_url)
    auth_ep = validate_oidc_url(payload.authorization_endpoint) if payload.authorization_endpoint else None
    token_ep = validate_oidc_url(payload.token_endpoint) if payload.token_endpoint else None
    jwks_uri = validate_oidc_url(payload.jwks_uri) if payload.jwks_uri else None
    if payload.enforce_sso and payload.is_enabled:
        require_break_glass_codes(db, tenant_id)
    slug = _generate_unique_slug(db, payload.name, payload.slug)

    encrypted_secret = encrypt_password(payload.client_secret) if payload.client_secret else None

    provider = models.TenantIdentityProvider(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        slug=slug,
        provider_type="oidc",
        issuer_url=issuer_url,
        client_id=payload.client_id.strip(),
        encrypted_client_secret=encrypted_secret,
        authorization_endpoint=auth_ep,
        token_endpoint=token_ep,
        jwks_uri=jwks_uri,
        jwks_static_json=payload.jwks_static_json,
        scopes=payload.scopes.strip() or "openid email profile",
        allowed_domains=payload.allowed_domains,
        group_role_mapping=payload.group_role_mapping,
        default_role=payload.default_role,
        enforce_sso=payload.enforce_sso,
        is_enabled=payload.is_enabled,
    )
    db.add(provider)
    db.flush()

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="oidc.provider_created",
        target_type="oidc_provider",
        target_id=str(provider.id),
        ip_address=ip_address,
        details={"name": provider.name, "slug": provider.slug, "issuer_url": provider.issuer_url},
        commit=False,
    )
    db.commit()
    db.refresh(provider)
    return provider


def update_provider(
    db: Session,
    tenant_id: int,
    provider_id: int,
    payload: schemas.OIDCProviderUpdate,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> models.TenantIdentityProvider:
    provider = get_tenant_provider(db, tenant_id, provider_id)
    updates = payload.model_dump(exclude_unset=True)
    # Check the Enforce SSO guard before changing anything, so a refusal leaves no partial edit.
    was_enforcing = bool(provider.enforce_sso and provider.is_enabled)
    will_enforce = bool(
        (updates["enforce_sso"] if updates.get("enforce_sso") is not None else provider.enforce_sso)
        and (updates["is_enabled"] if updates.get("is_enabled") is not None else provider.is_enabled)
    )
    if will_enforce and not was_enforcing:
        require_break_glass_codes(db, tenant_id)

    if "slug" in updates and updates["slug"]:
        existing = (
            db.query(models.TenantIdentityProvider)
            .filter(
                models.TenantIdentityProvider.slug == updates["slug"],
                models.TenantIdentityProvider.id != provider.id,
            )
            .first()
        )
        if existing:
            raise HTTPException(status_code=409, detail=f"Provider slug '{updates['slug']}' is already in use")
        provider.slug = updates["slug"]

    if "name" in updates and updates["name"] is not None:
        provider.name = updates["name"].strip()
    if "issuer_url" in updates and updates["issuer_url"] is not None:
        provider.issuer_url = validate_oidc_url(updates["issuer_url"])
    if "client_id" in updates and updates["client_id"] is not None:
        provider.client_id = updates["client_id"].strip()
    if "client_secret" in updates and updates["client_secret"]:
        provider.encrypted_client_secret = encrypt_password(updates["client_secret"])
    if "authorization_endpoint" in updates:
        ep = updates["authorization_endpoint"]
        provider.authorization_endpoint = validate_oidc_url(ep) if ep else None
    if "token_endpoint" in updates:
        ep = updates["token_endpoint"]
        provider.token_endpoint = validate_oidc_url(ep) if ep else None
    if "jwks_uri" in updates:
        ep = updates["jwks_uri"]
        provider.jwks_uri = validate_oidc_url(ep) if ep else None
    if "jwks_static_json" in updates:
        provider.jwks_static_json = updates["jwks_static_json"]
    if "scopes" in updates and updates["scopes"] is not None:
        provider.scopes = updates["scopes"].strip() or "openid email profile"
    if "allowed_domains" in updates and updates["allowed_domains"] is not None:
        provider.allowed_domains = updates["allowed_domains"]
    if "group_role_mapping" in updates and updates["group_role_mapping"] is not None:
        provider.group_role_mapping = updates["group_role_mapping"]
    if "default_role" in updates and updates["default_role"] is not None:
        provider.default_role = updates["default_role"]
    if "enforce_sso" in updates and updates["enforce_sso"] is not None:
        provider.enforce_sso = updates["enforce_sso"]
    if "is_enabled" in updates and updates["is_enabled"] is not None:
        provider.is_enabled = updates["is_enabled"]

    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="oidc.provider_updated",
        target_type="oidc_provider",
        target_id=str(provider.id),
        ip_address=ip_address,
        details={"updated_fields": sorted(updates.keys())},
        commit=False,
    )
    db.commit()
    db.refresh(provider)
    return provider


def delete_provider(
    db: Session,
    tenant_id: int,
    provider_id: int,
    *,
    actor_user_id: Optional[int] = None,
    actor_email: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> None:
    provider = get_tenant_provider(db, tenant_id, provider_id)
    slug = provider.slug
    db.delete(provider)
    audit_service.record_audit_event(
        db=db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action="oidc.provider_deleted",
        target_type="oidc_provider",
        target_id=str(provider_id),
        ip_address=ip_address,
        details={"slug": slug},
        commit=False,
    )
    db.commit()


def discover_provider(
    db: Session,
    *,
    email: Optional[str] = None,
    slug: Optional[str] = None,
) -> models.TenantIdentityProvider:
    if slug and slug.strip():
        provider = (
            db.query(models.TenantIdentityProvider)
            .filter(
                models.TenantIdentityProvider.slug == slug.strip().lower(),
                models.TenantIdentityProvider.is_enabled == True,  # noqa: E712
            )
            .first()
        )
        if not provider:
            raise HTTPException(status_code=404, detail="No enabled SSO provider found for slug")
        return provider

    if email and "@" in email:
        normalized_email = email.strip().lower()
        domain = normalized_email.split("@", 1)[1]
        enabled_providers = (
            db.query(models.TenantIdentityProvider)
            .filter(models.TenantIdentityProvider.is_enabled == True)  # noqa: E712
            .all()
        )
        for p in enabled_providers:
            domains = [str(d).strip().lower().lstrip("@") for d in (p.allowed_domains or [])]
            if domain in domains:
                return p

        user = db.query(models.User).filter(func.lower(models.User.email) == normalized_email).first()
        if user and user.tenant_id:
            provider = (
                db.query(models.TenantIdentityProvider)
                .filter(
                    models.TenantIdentityProvider.tenant_id == user.tenant_id,
                    models.TenantIdentityProvider.is_enabled == True,  # noqa: E712
                )
                .first()
            )
            if provider:
                return provider

    raise HTTPException(status_code=404, detail="No enabled SSO provider found")


def tenant_enforces_sso(db: Session, tenant_id: Optional[int]) -> Optional[models.TenantIdentityProvider]:
    if not tenant_id:
        return None
    return (
        db.query(models.TenantIdentityProvider)
        .filter(
            models.TenantIdentityProvider.tenant_id == tenant_id,
            models.TenantIdentityProvider.is_enabled == True,  # noqa: E712
            models.TenantIdentityProvider.enforce_sso == True,  # noqa: E712
        )
        .first()
    )


def create_authorize_request(
    db: Session,
    provider_id: int,
    redirect_uri: str,
) -> Dict[str, str]:
    provider = (
        db.query(models.TenantIdentityProvider)
        .filter(
            models.TenantIdentityProvider.id == provider_id,
            models.TenantIdentityProvider.is_enabled == True,  # noqa: E712
        )
        .first()
    )
    if not provider:
        raise HTTPException(status_code=404, detail="Enabled OIDC provider not found")

    safe_redirect = _validate_redirect_uri(redirect_uri)
    nonce = secrets.token_urlsafe(24)
    state = auth.create_access_token(
        data={
            "purpose": "oidc_state",
            "provider_id": provider.id,
            "tenant_id": provider.tenant_id,
            "nonce": nonce,
            "redirect_uri": safe_redirect,
            "jti": secrets.token_hex(12),
        },
        expires_delta=timedelta(minutes=10),
    )

    auth_base = provider.authorization_endpoint or f"{provider.issuer_url.rstrip('/')}/authorize"
    params = urlencode(
        {
            "response_type": "code",
            "client_id": provider.client_id,
            "redirect_uri": safe_redirect,
            "scope": provider.scopes or "openid email profile",
            "state": state,
            "nonce": nonce,
        }
    )
    separator = "&" if "?" in auth_base else "?"
    return {
        "authorization_url": f"{auth_base}{separator}{params}",
        "state": state,
        "nonce": nonce,
    }


def _select_jwk_from_jwks(jwks_data: Dict[str, Any], kid: Optional[str], alg: str) -> Dict[str, Any]:
    if "keys" in jwks_data and isinstance(jwks_data["keys"], list):
        keys = jwks_data["keys"]
    elif "kty" in jwks_data:
        keys = [jwks_data]
    else:
        raise HTTPException(status_code=401, detail="Invalid JWKS payload")

    if not keys:
        raise HTTPException(status_code=401, detail="No signing keys available in JWKS")

    if kid:
        for k in keys:
            if k.get("kid") == kid:
                return k
        raise HTTPException(status_code=401, detail="No matching JWK found for token kid")

    if len(keys) == 1:
        return keys[0]

    for k in keys:
        if k.get("alg") == alg:
            return k
    return keys[0]


def _fetch_json_ssrf_safe(url: str) -> Dict[str, Any]:
    safe_url = validate_fetch_url(url)
    try:
        resp = requests.get(safe_url, timeout=5, allow_redirects=False)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch OIDC metadata: {exc}")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"OIDC endpoint returned HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError:
        raise HTTPException(status_code=502, detail="OIDC endpoint returned invalid JSON")
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="OIDC endpoint returned unexpected payload")
    return data


def _resolve_verification_key(provider: models.TenantIdentityProvider, id_token: str) -> Tuple[Any, str]:
    try:
        header = jwt.get_unverified_header(id_token)
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Malformed OIDC ID token header")

    alg = str(header.get("alg") or "")
    kid = header.get("kid")

    if not alg or alg.lower() == "none":
        raise HTTPException(status_code=401, detail="Unsigned or 'none' algorithm OIDC tokens are rejected")

    if alg in ALLOWED_SYMMETRIC_ALGS:
        if provider.jwks_static_json:
            jwk_dict = _select_jwk_from_jwks(provider.jwks_static_json, kid, alg)
            return jwt.PyJWK.from_dict(jwk_dict).key, alg
        if provider.encrypted_client_secret:
            secret = decrypt_password(provider.encrypted_client_secret)
            if secret:
                return secret, alg
        raise HTTPException(status_code=401, detail="Symmetric OIDC token rejected without configured secret")

    if alg not in ALLOWED_ASYMMETRIC_ALGS:
        raise HTTPException(status_code=401, detail=f"Unsupported OIDC signing algorithm '{alg}'")

    if provider.jwks_static_json:
        jwk_dict = _select_jwk_from_jwks(provider.jwks_static_json, kid, alg)
        return jwt.PyJWK.from_dict(jwk_dict).key, alg

    jwks_uri = provider.jwks_uri
    if not jwks_uri:
        discovery_url = f"{provider.issuer_url.rstrip('/')}/.well-known/openid-configuration"
        discovery = _fetch_json_ssrf_safe(discovery_url)
        jwks_uri = discovery.get("jwks_uri")
        if not jwks_uri:
            raise HTTPException(status_code=401, detail="OIDC discovery did not provide jwks_uri")

    jwks_data = _fetch_json_ssrf_safe(jwks_uri)
    jwk_dict = _select_jwk_from_jwks(jwks_data, kid, alg)
    return jwt.PyJWK.from_dict(jwk_dict).key, alg


def resolve_role_from_groups(
    provider: models.TenantIdentityProvider,
    groups: Optional[List[str]],
    *,
    has_groups_claim: bool,
) -> Optional[str]:
    """Map IdP group claims to a whitelisted tenant role; never returns platform admin."""
    mapping = provider.group_role_mapping or {}
    default_role = provider.default_role if provider.default_role in ALLOWED_SSO_ROLES else "Viewer"

    if not groups:
        return default_role if has_groups_claim else None

    matched_roles: List[str] = []
    for grp in groups:
        candidate = mapping.get(str(grp))
        if candidate and candidate in ALLOWED_SSO_ROLES:
            matched_roles.append(candidate)

    if matched_roles:
        matched_roles.sort(key=lambda r: ROLE_PRIORITY.get(r, 0), reverse=True)
        return matched_roles[0]

    return default_role if has_groups_claim else None


def _sync_user_role(db: Session, user: models.User, role_name: str) -> None:
    if role_name not in ALLOWED_SSO_ROLES:
        return
    user.role = role_name
    user.is_platform_admin = False
    user.platform_role = None
    matched_role = db.query(models.Role).filter(models.Role.name == role_name).first()
    membership = (
        db.query(models.Membership)
        .filter(models.Membership.user_id == user.id, models.Membership.tenant_id == user.tenant_id)
        .first()
    )
    if membership and matched_role:
        membership.role_id = matched_role.id


def _issue_session_token(user: models.User) -> Dict[str, Any]:
    expires = timedelta(minutes=auth.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = auth.create_access_token(
        data={"sub": user.email, "tv": getattr(user, "token_version", 1)},
        expires_delta=expires,
    )
    return {"access_token": access_token, "token_type": "bearer", "user": user}


def process_callback(
    db: Session,
    payload: schemas.OIDCCallbackRequest,
    *,
    ip_address: Optional[str] = None,
):
    # 1. Verify state JWT
    try:
        state_claims = jwt.decode(payload.state, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired OIDC state")

    if state_claims.get("purpose") != "oidc_state" or state_claims.get("provider_id") != payload.provider_id:
        raise HTTPException(status_code=401, detail="OIDC state mismatch")

    expected_nonce = state_claims.get("nonce")
    if payload.nonce is not None and payload.nonce != expected_nonce:
        raise HTTPException(status_code=401, detail="OIDC nonce mismatch")

    provider = (
        db.query(models.TenantIdentityProvider)
        .filter(
            models.TenantIdentityProvider.id == payload.provider_id,
            models.TenantIdentityProvider.tenant_id == state_claims.get("tenant_id"),
            models.TenantIdentityProvider.is_enabled == True,  # noqa: E712
        )
        .first()
    )
    if not provider:
        raise HTTPException(status_code=404, detail="Enabled OIDC provider not found")

    # 2. Obtain id_token (direct or code exchange)
    raw_id_token = payload.id_token
    if not raw_id_token and payload.code:
        if not provider.token_endpoint:
            raise HTTPException(status_code=400, detail="Provider token_endpoint is not configured for code exchange")
        safe_token_ep = validate_fetch_url(provider.token_endpoint)
        token_req = {
            "grant_type": "authorization_code",
            "code": payload.code,
            "client_id": provider.client_id,
            "redirect_uri": payload.redirect_uri or state_claims.get("redirect_uri", ""),
        }
        if provider.encrypted_client_secret:
            token_req["client_secret"] = decrypt_password(provider.encrypted_client_secret)
        try:
            resp = requests.post(safe_token_ep, data=token_req, timeout=5, allow_redirects=False)
        except requests.RequestException as exc:
            raise HTTPException(status_code=502, detail=f"Token exchange failed: {exc}")
        if resp.status_code != 200:
            raise HTTPException(status_code=401, detail="OIDC token exchange rejected by provider")
        try:
            token_data = resp.json()
        except ValueError:
            raise HTTPException(status_code=502, detail="OIDC token endpoint returned invalid JSON")
        if not isinstance(token_data, dict):
            raise HTTPException(status_code=502, detail="OIDC token endpoint returned unexpected payload")
        raw_id_token = token_data.get("id_token")

    if not raw_id_token:
        raise HTTPException(status_code=400, detail="Missing id_token in OIDC callback")

    # 3. Cryptographically verify ID token
    verifying_key, alg = _resolve_verification_key(provider, raw_id_token)
    try:
        claims = jwt.decode(
            raw_id_token,
            key=verifying_key,
            algorithms=[alg],
            audience=provider.client_id,
            issuer=provider.issuer_url,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except InvalidTokenError as exc:
        audit_service.record_audit_event(
            db=db,
            tenant_id=provider.tenant_id,
            actor_user_id=None,
            actor_email=None,
            action="oidc.login_failed",
            target_type="oidc_provider",
            target_id=str(provider.id),
            ip_address=ip_address,
            details={"reason": str(exc)},
        )
        raise HTTPException(status_code=401, detail=f"Invalid OIDC ID token: {exc}")

    if expected_nonce and claims.get("nonce") != expected_nonce:
        raise HTTPException(status_code=401, detail="OIDC ID token nonce mismatch")

    issuer = str(claims["iss"])
    subject = str(claims["sub"])
    raw_email = claims.get("email")
    email = str(raw_email).strip().lower() if raw_email else ""
    email_verified = claims.get("email_verified", True)
    has_groups_claim = "groups" in claims
    raw_groups = claims.get("groups")
    if isinstance(raw_groups, str):
        groups = [raw_groups]
    elif isinstance(raw_groups, list):
        groups = [str(g) for g in raw_groups]
    else:
        groups = []

    mapped_role = resolve_role_from_groups(provider, groups, has_groups_claim=has_groups_claim)

    # 4. Strict (provider_id, issuer, subject) lookup
    link = (
        db.query(models.ExternalIdentityLink)
        .filter(
            models.ExternalIdentityLink.provider_id == provider.id,
            models.ExternalIdentityLink.issuer == issuer,
            models.ExternalIdentityLink.subject == subject,
        )
        .first()
    )
    if link:
        user = (
            db.query(models.User)
            .filter(
                models.User.id == link.user_id,
                models.User.tenant_id == provider.tenant_id,
            )
            .first()
        )
        if not user or not getattr(user, "is_active", True):
            raise HTTPException(status_code=403, detail="User account is inactive or disabled")
        if auth.get_platform_role(user) is not None:
            raise HTTPException(status_code=403, detail="Platform staff accounts cannot sign in via tenant OIDC")

        if mapped_role:
            _sync_user_role(db, user, mapped_role)
        user.is_platform_admin = False
        user.platform_role = None
        link.last_login_at = _utc_now()
        audit_service.record_audit_event(
            db=db,
            tenant_id=provider.tenant_id,
            actor_user_id=user.id,
            actor_email=user.email,
            action="oidc.login",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"provider_id": provider.id, "role": user.role},
            commit=False,
        )
        db.commit()
        db.refresh(user)
        return _issue_session_token(user)

    # 5. Unlinked identity: require email and reject untrusted/cross-tenant auto-merge
    if not email:
        raise HTTPException(status_code=400, detail="OIDC ID token did not provide an email claim")

    if email_verified is False:
        raise HTTPException(status_code=403, detail="OIDC email claim is not verified")

    existing_user = (
        db.query(models.User)
        .filter(func.lower(models.User.email) == email)
        .first()
    )
    if existing_user:
        if auth.get_platform_role(existing_user) is not None:
            raise HTTPException(status_code=403, detail="Platform staff accounts cannot sign in via tenant OIDC")
        if existing_user.tenant_id != provider.tenant_id:
            raise HTTPException(status_code=403, detail="Account email belongs to another organization")

        # Never auto-merge an unlinked external subject to an existing local user
        link_token = auth.create_access_token(
            data={
                "purpose": "oidc_link",
                "provider_id": provider.id,
                "tenant_id": provider.tenant_id,
                "issuer": issuer,
                "subject": subject,
                "email": email,
            },
            expires_delta=timedelta(minutes=10),
        )
        audit_service.record_audit_event(
            db=db,
            tenant_id=provider.tenant_id,
            actor_user_id=existing_user.id,
            actor_email=existing_user.email,
            action="oidc.link_required",
            target_type="user",
            target_id=str(existing_user.id),
            ip_address=ip_address,
            details={"provider_id": provider.id},
        )
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": "Explicit account linking required",
                "link_required": True,
                "link_token": link_token,
            },
        )

    # 6. JIT create tenant-scoped user (domain check if allowed_domains configured)
    allowed_domains = [str(d).strip().lower().lstrip("@") for d in (provider.allowed_domains or [])]
    if allowed_domains:
        email_domain = email.split("@", 1)[1] if "@" in email else ""
        if email_domain not in allowed_domains:
            raise HTTPException(status_code=403, detail="Email domain is not allowed for this SSO provider")

    initial_role = mapped_role or (provider.default_role if provider.default_role in ALLOWED_SSO_ROLES else "Viewer")
    full_name = claims.get("name") or claims.get("preferred_username") or email.split("@")[0]

    new_user = models.User(
        email=email,
        full_name=str(full_name),
        hashed_password=auth.get_password_hash(secrets.token_urlsafe(32)),
        tenant_id=provider.tenant_id,
        role=initial_role,
        is_platform_admin=False,
        platform_role=None,
        is_active=True,
        is_verified=True,
    )
    db.add(new_user)
    db.flush()

    matched_role = db.query(models.Role).filter(models.Role.name == initial_role).first()
    db.add(
        models.Membership(
            user_id=new_user.id,
            tenant_id=provider.tenant_id,
            role_id=matched_role.id if matched_role else None,
            is_owner=False,
        )
    )
    db.add(
        models.ExternalIdentityLink(
            tenant_id=provider.tenant_id,
            provider_id=provider.id,
            user_id=new_user.id,
            issuer=issuer,
            subject=subject,
            email=email,
            last_login_at=_utc_now(),
        )
    )
    audit_service.record_audit_event(
        db=db,
        tenant_id=provider.tenant_id,
        actor_user_id=new_user.id,
        actor_email=new_user.email,
        action="oidc.jit_provisioned",
        target_type="user",
        target_id=str(new_user.id),
        ip_address=ip_address,
        details={"provider_id": provider.id, "role": initial_role},
        commit=False,
    )
    db.commit()
    db.refresh(new_user)
    return _issue_session_token(new_user)


def link_oidc_account(
    db: Session,
    current_user: models.User,
    link_token: str,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        claims = jwt.decode(link_token, auth.SECRET_KEY, algorithms=[auth.ALGORITHM])
    except InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired link token")

    if claims.get("purpose") != "oidc_link":
        raise HTTPException(status_code=400, detail="Invalid link token purpose")

    provider_id = claims.get("provider_id")
    token_tenant_id = claims.get("tenant_id")
    issuer = claims.get("issuer")
    subject = claims.get("subject")
    link_email = str(claims.get("email") or "").strip().lower()

    if not current_user.tenant_id or current_user.tenant_id != token_tenant_id:
        raise HTTPException(status_code=403, detail="Cross-tenant account linking is forbidden")

    if current_user.email.strip().lower() != link_email:
        raise HTTPException(status_code=403, detail="Link token email does not match authenticated user")

    provider = get_tenant_provider(db, current_user.tenant_id, int(provider_id))

    existing_link = (
        db.query(models.ExternalIdentityLink)
        .filter(
            models.ExternalIdentityLink.provider_id == provider.id,
            models.ExternalIdentityLink.issuer == issuer,
            models.ExternalIdentityLink.subject == subject,
        )
        .first()
    )
    if existing_link:
        if existing_link.user_id != current_user.id:
            raise HTTPException(status_code=409, detail="External identity is already linked to another user")
        return {"linked": True, "provider_id": provider.id, "subject": subject}

    db.add(
        models.ExternalIdentityLink(
            tenant_id=current_user.tenant_id,
            provider_id=provider.id,
            user_id=current_user.id,
            issuer=issuer,
            subject=subject,
            email=current_user.email.lower(),
            last_login_at=_utc_now(),
        )
    )
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="oidc.account_linked",
        target_type="user",
        target_id=str(current_user.id),
        ip_address=ip_address,
        details={"provider_id": provider.id},
        commit=False,
    )
    db.commit()
    return {"linked": True, "provider_id": provider.id, "subject": subject}


def _live_recovery_rows(db: Session, tenant_id: int, user_id: Optional[int] = None) -> List[models.TenantRecoveryToken]:
    """Unused, unexpired break-glass codes in a tenant (optionally for one admin)."""
    query = db.query(models.TenantRecoveryToken).filter(
        models.TenantRecoveryToken.tenant_id == tenant_id,
        models.TenantRecoveryToken.used_at.is_(None),
    )
    if user_id is not None:
        query = query.filter(models.TenantRecoveryToken.user_id == user_id)
    now = _utc_now()
    return [row for row in query.all() if _as_utc(row.expires_at) > now]


def tenant_has_break_glass_codes(db: Session, tenant_id: int) -> bool:
    """True when at least one active tenant admin holds an unused, unexpired break-glass code."""
    holders = {row.user_id for row in _live_recovery_rows(db, tenant_id)}
    if not holders:
        return False
    admins = db.query(models.User).filter(models.User.id.in_(holders), models.User.tenant_id == tenant_id).all()
    return any(getattr(u, "is_active", True) and auth.can_manage_tenant(u) for u in admins)


def require_break_glass_codes(db: Session, tenant_id: int) -> None:
    """Refuse to start enforcing SSO when no admin could get back in during an IdP outage."""
    if not tenant_has_break_glass_codes(db, tenant_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Generate break-glass recovery codes before turning on Enforce SSO, so an admin can "
                "still sign in if your identity provider is down."
            ),
        )


def recovery_code_status(db: Session, current_user: models.User) -> Dict[str, Any]:
    """How many break-glass codes this admin has left, and whether the organization is covered."""
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User is not associated with a tenant")
    mine = _live_recovery_rows(db, current_user.tenant_id, current_user.id)
    return {
        "unused_codes": len(mine),
        "expires_at": min((_as_utc(r.expires_at) for r in mine), default=None),
        "generated_at": max((_as_utc(r.created_at) for r in mine if r.created_at), default=None),
        "organization_covered": tenant_has_break_glass_codes(db, current_user.tenant_id),
    }


def generate_recovery_code(
    db: Session,
    current_user: models.User,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    """Issue a new set of single-use break-glass codes for this admin, replacing any unused ones.

    Only SHA-256 hashes are stored; the plaintext codes are returned once.
    """
    if not current_user.tenant_id:
        raise HTTPException(status_code=403, detail="User is not associated with a tenant")
    replaced = (
        db.query(models.TenantRecoveryToken)
        .filter(
            models.TenantRecoveryToken.tenant_id == current_user.tenant_id,
            models.TenantRecoveryToken.user_id == current_user.id,
            models.TenantRecoveryToken.used_at.is_(None),
        )
        .delete(synchronize_session=False)
    )
    valid_days = recovery_code_valid_days()
    expires_at = _utc_now() + timedelta(days=valid_days)
    codes: List[str] = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw_code = f"dsr_{secrets.token_urlsafe(24)}"
        codes.append(raw_code)
        db.add(
            models.TenantRecoveryToken(
                tenant_id=current_user.tenant_id,
                user_id=current_user.id,
                created_by_user_id=current_user.id,
                token_prefix=raw_code[:10],
                token_hash=hashlib.sha256(raw_code.encode("utf-8")).hexdigest(),
                expires_at=expires_at,
            )
        )
    audit_service.record_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        action="oidc.recovery_generated",
        target_type="user",
        target_id=str(current_user.id),
        ip_address=ip_address,
        details={
            "count": RECOVERY_CODE_COUNT,
            "valid_days": valid_days,
            "expires_at": expires_at.isoformat(),
            "replaced_unused": int(replaced or 0),
        },
        commit=False,
    )
    db.commit()
    return {
        "recovery_code": codes[0],
        "recovery_codes": codes,
        "count": RECOVERY_CODE_COUNT,
        "expires_at": expires_at,
    }


def redeem_recovery_code(
    db: Session,
    email: str,
    recovery_code: str,
    *,
    ip_address: Optional[str] = None,
) -> Dict[str, Any]:
    normalized_email = email.strip().lower()
    user = db.query(models.User).filter(func.lower(models.User.email) == normalized_email).first()
    if not user or not user.tenant_id:
        raise HTTPException(status_code=401, detail="Invalid recovery credentials")

    if not getattr(user, "is_active", True) or not auth.can_manage_tenant(user):
        raise HTTPException(status_code=403, detail="Break-glass recovery is restricted to active tenant administrators")

    code_hash = hashlib.sha256(recovery_code.strip().encode("utf-8")).hexdigest()
    token_row = (
        db.query(models.TenantRecoveryToken)
        .filter(
            models.TenantRecoveryToken.tenant_id == user.tenant_id,
            models.TenantRecoveryToken.user_id == user.id,
            models.TenantRecoveryToken.token_hash == code_hash,
        )
        .first()
    )
    if not token_row or token_row.used_at is not None or _as_utc(token_row.expires_at) <= _utc_now():
        audit_service.record_audit_event(
            db=db,
            tenant_id=user.tenant_id,
            actor_user_id=user.id,
            actor_email=user.email,
            action="oidc.recovery_failed",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"reason": "invalid_or_expired_or_used"},
        )
        raise HTTPException(status_code=401, detail="Invalid, expired, or already used recovery code")

    token_row.used_at = _utc_now()
    db.flush()
    remaining = len(_live_recovery_rows(db, user.tenant_id, user.id))
    audit_service.record_audit_event(
        db=db,
        tenant_id=user.tenant_id,
        actor_user_id=user.id,
        actor_email=user.email,
        action="oidc.recovery_redeemed",
        target_type="user",
        target_id=str(user.id),
        ip_address=ip_address,
        details={"token_prefix": token_row.token_prefix, "remaining_codes": remaining},
        commit=False,
    )
    db.commit()
    db.refresh(user)
    return _issue_session_token(user)
