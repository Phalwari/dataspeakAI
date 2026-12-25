"""Canonical reverse-proxy-aware client IP extraction (SEC-PROD-1 / SEC-03)."""

from __future__ import annotations

import ipaddress
import os
import re
from typing import Optional

from fastapi import Request

_IPV4_WITH_PORT_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$")
_BRACKETED_IPV6_RE = re.compile(r"^\[([^\]]+)\](?::\d{1,5})?$")


def _normalize_ip_token(raw: str) -> str:
    """Normalize an IP token by stripping whitespace, brackets, and optional IPv4/IPv6 :port."""
    token = (raw or "").strip()
    if not token:
        return ""
    m_v6 = _BRACKETED_IPV6_RE.match(token)
    if m_v6:
        return m_v6.group(1).strip()
    m_v4 = _IPV4_WITH_PORT_RE.match(token)
    if m_v4:
        return m_v4.group(1).strip()
    return token


def _parse_ip_address(raw: str) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    normalized = _normalize_ip_token(raw)
    if not normalized:
        return None
    try:
        return ipaddress.ip_address(normalized)
    except ValueError:
        return None


def is_ip_in_trusted_proxies(ip_str: str, trusted_proxies_cfg: Optional[str] = None) -> bool:
    """Return True if ``ip_str`` matches an entry in ``TRUSTED_PROXIES``.

    The literal token ``"testclient"`` is honored ONLY when explicitly present in
    ``trusted_proxies_cfg`` / ``TRUSTED_PROXIES`` AND ``ENVIRONMENT != "production"``.
    """
    cfg = trusted_proxies_cfg if trusted_proxies_cfg is not None else os.getenv("TRUSTED_PROXIES", "")
    if not cfg or not cfg.strip():
        return False

    candidate = _normalize_ip_token(ip_str)
    if not candidate:
        return False

    env_mode = os.getenv("ENVIRONMENT", "development").strip().lower()
    tokens = [item.strip() for item in cfg.split(",") if item.strip()]

    if candidate.lower() == "testclient":
        if env_mode == "production":
            return False
        return any(tok.lower() == "testclient" for tok in tokens)

    target_ip = _parse_ip_address(candidate)
    if target_ip is None:
        return False

    for token in tokens:
        if token.lower() == "testclient":
            continue
        try:
            if "/" in token:
                net = ipaddress.ip_network(token, strict=False)
                if target_ip in net:
                    return True
            else:
                trusted_ip = ipaddress.ip_address(token)
                if target_ip == trusted_ip:
                    return True
        except ValueError:
            continue
    return False


def extract_client_ip(request: Request, trusted_proxies_cfg: Optional[str] = None) -> str:
    """Extract the client IP safely against ``X-Forwarded-For`` / ``X-Real-IP`` spoofing.

    - If ``request.client`` is None, defaults to ``"127.0.0.1"``.
    - If ``request.client.host`` is NOT in ``TRUSTED_PROXIES`` (or unset),
      returns ``request.client.host`` directly and ignores proxy headers.
    - If ``request.client.host`` IS trusted, walks ``X-Forwarded-For`` from right to left
      and returns the right-most untrusted valid IP address (stripping optional ``:port``).
    - If ``X-Forwarded-For`` is absent, accepts a valid ``X-Real-IP`` header from the trusted proxy.
    """
    direct_host = _normalize_ip_token(request.client.host) if request and getattr(request, "client", None) and request.client.host else "127.0.0.1"

    if not is_ip_in_trusted_proxies(direct_host, trusted_proxies_cfg):
        return direct_host

    headers = getattr(request, "headers", None)
    if headers is None:
        return direct_host

    forwarded = headers.get("x-forwarded-for")
    if forwarded:
        entries = [_normalize_ip_token(x) for x in forwarded.split(",") if x.strip()]
        for entry in reversed(entries):
            if not entry:
                continue
            if not is_ip_in_trusted_proxies(entry, trusted_proxies_cfg):
                parsed = _parse_ip_address(entry)
                if parsed is not None:
                    return str(parsed)
        for entry in entries:
            parsed = _parse_ip_address(entry)
            if parsed is not None:
                return str(parsed)

    real_ip = headers.get("x-real-ip")
    if real_ip:
        parsed_real = _parse_ip_address(real_ip)
        if parsed_real is not None:
            return str(parsed_real)

    return direct_host


_VALID_PUBLIC_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


def resolve_public_base_url(
    request: Request,
    *,
    env_vars: tuple[str, ...] = ("PUBLIC_API_BASE_URL", "PUBLIC_API_URL"),
) -> str:
    """Resolve external HTTPS-safe base URL behind trusted reverse proxies."""
    from urllib.parse import urlsplit

    for env_name in env_vars:
        explicit = (os.getenv(env_name) or "").strip().rstrip("/")
        if explicit:
            return explicit

    peer_ip = request.client.host if request and getattr(request, "client", None) else None
    trusted_proxy = bool(peer_ip and is_ip_in_trusted_proxies(peer_ip))
    headers = getattr(request, "headers", None)

    proto_hdr = headers.get("x-forwarded-proto", "") if (headers and trusted_proxy) else ""
    forwarded_scheme = proto_hdr.split(",")[0].strip().lower() if proto_hdr else ""
    url_scheme = (getattr(getattr(request, "url", None), "scheme", None) or "http").lower()
    scheme = forwarded_scheme if forwarded_scheme in {"http", "https"} else url_scheme
    if scheme not in {"http", "https"}:
        scheme = "http"

    candidates: list[str] = []
    if headers and trusted_proxy:
        xfh = headers.get("x-forwarded-host", "")
        if xfh:
            candidates.append(xfh.split(",")[0].strip())
    if headers:
        host_hdr = headers.get("host", "")
        if host_hdr:
            candidates.append(host_hdr.split(",")[0].strip())
    url_netloc = getattr(getattr(request, "url", None), "netloc", None)
    if url_netloc:
        candidates.append(str(url_netloc).strip())

    host = "localhost:8000"
    for cand in candidates:
        if cand and _VALID_PUBLIC_HOST_RE.match(cand):
            host = cand
            break

    parsed_hostname = (urlsplit(f"{scheme}://{host}").hostname or "").lower()
    is_local = parsed_hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production" and not is_local:
        scheme = "https"

    return f"{scheme}://{host}".rstrip("/")
