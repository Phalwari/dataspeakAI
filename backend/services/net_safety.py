"""Outbound HTTP safety: SSRF checks and a size-capped, redirect-checked fetcher.

Used when the server fetches a URL a customer chose (e.g. widget "Sync with website").
- Only https, unless private hosts are explicitly allowed for local development.
- Hostnames are resolved once and every resolved address must be public; the request is
  then sent to that exact address (Host header + TLS SNI keep the real name), so a DNS
  answer that changes between check and connect (rebinding) cannot reach internal hosts.
- Redirects are followed by hand, at most ``max_redirects``, and each hop is re-checked.
- Bodies are read as a stream and cut at ``max_bytes``.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass
from typing import Callable, List, Optional
from urllib.parse import urljoin, urlparse, urlunparse

import httpx

BLOCKED_HOSTNAMES = {"metadata.google.internal", "metadata", "169.254.169.254"}
USER_AGENT = "DataSpeakAI-SiteSync/1.0 (+https://dataspeak.ai)"


class UnsafeUrlError(ValueError):
    """The URL is not allowed (scheme, credentials, private or internal address)."""


class FetchError(RuntimeError):
    """The page could not be fetched (network, status, too many redirects, timeout)."""


def is_forbidden_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _resolve(hostname: str, port: int) -> List[str]:
    """All addresses for ``hostname`` (monkeypatched in tests)."""
    infos = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    return [info[4][0] for info in infos]


@dataclass
class CheckedUrl:
    url: str
    hostname: str
    port: int
    pinned_ip: Optional[str]  # None when private hosts are allowed (dev) and no pinning is done


def check_public_url(url: str, *, allow_private: bool = False) -> CheckedUrl:
    """Validate ``url`` for an outbound fetch and resolve the address to connect to."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("URL is empty")
    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise UnsafeUrlError("URL must not contain whitespace")
    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    allowed = {"https", "http"} if allow_private else {"https"}
    if scheme not in allowed:
        raise UnsafeUrlError("Only https:// websites can be read")
    if not parsed.hostname:
        raise UnsafeUrlError("URL has no host")
    if parsed.username or parsed.password or "@" in parsed.netloc:
        raise UnsafeUrlError("URL must not contain credentials")

    hostname = parsed.hostname.lower().strip("[]")
    port = parsed.port or (443 if scheme == "https" else 80)
    if hostname in BLOCKED_HOSTNAMES:
        raise UnsafeUrlError("That host is not allowed")
    if allow_private:
        return CheckedUrl(cleaned, hostname, port, None)

    if hostname in ("localhost", "0.0.0.0") or hostname.endswith(".localhost") or hostname.endswith(".internal"):
        raise UnsafeUrlError("Internal hosts cannot be read")

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        if is_forbidden_ip(literal):
            raise UnsafeUrlError("Private or internal addresses cannot be read")
        return CheckedUrl(cleaned, hostname, port, str(literal))

    try:
        addresses = _resolve(hostname, port)
    except (socket.gaierror, UnicodeError):
        raise UnsafeUrlError("Could not resolve that website's address")
    if not addresses:
        raise UnsafeUrlError("Could not resolve that website's address")
    for address in addresses:
        if is_forbidden_ip(ipaddress.ip_address(address.split("%", 1)[0])):
            raise UnsafeUrlError("That website resolves to a private or internal address")
    return CheckedUrl(cleaned, hostname, port, addresses[0].split("%", 1)[0])


@dataclass
class FetchResult:
    url: str
    status_code: int
    content_type: str
    body: bytes
    truncated: bool


def _pinned_request(checked: CheckedUrl) -> tuple[str, dict, dict]:
    """URL aimed at the checked IP, with the Host header and TLS SNI of the real name."""
    if checked.pinned_ip is None:
        return checked.url, {}, {}
    parsed = urlparse(checked.url)
    ip = checked.pinned_ip
    host_part = f"[{ip}]" if ":" in ip else ip
    netloc = f"{host_part}:{parsed.port}" if parsed.port else host_part
    target = urlunparse(parsed._replace(netloc=netloc))
    host_header = checked.hostname if not parsed.port else f"{checked.hostname}:{parsed.port}"
    extensions = {"sni_hostname": checked.hostname} if parsed.scheme.lower() == "https" else {}
    return target, {"Host": host_header}, extensions


async def safe_fetch(
    url: str,
    *,
    max_bytes: int,
    deadline: float,
    allow_private: bool = False,
    max_redirects: int = 3,
    accept: str = "*/*",
    transport: Optional[httpx.AsyncBaseTransport] = None,
    clock: Callable[[], float] = time.monotonic,
) -> FetchResult:
    """GET ``url`` safely. ``deadline`` is a ``time.monotonic()`` value for the whole fetch."""
    current = url
    async with httpx.AsyncClient(follow_redirects=False, transport=transport, verify=True) as client:
        for _hop in range(max_redirects + 1):
            remaining = deadline - clock()
            if remaining <= 0:
                raise FetchError("Timed out reading the website")
            checked = check_public_url(current, allow_private=allow_private)
            target, headers, extensions = _pinned_request(checked)
            headers.update({"User-Agent": USER_AGENT, "Accept": accept})
            request = client.build_request(
                "GET", target, headers=headers, extensions=extensions, timeout=min(remaining, 8.0)
            )
            try:
                response = await client.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise FetchError(f"Could not reach the website ({exc.__class__.__name__})")
            try:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("The website sent a redirect without a location")
                    current = urljoin(checked.url, location)
                    continue
                if response.status_code >= 400:
                    raise FetchError(f"The website answered with HTTP {response.status_code}")
                chunks: List[bytes] = []
                size = 0
                truncated = False
                async for chunk in response.aiter_bytes():
                    if clock() > deadline:
                        raise FetchError("Timed out reading the website")
                    if size + len(chunk) > max_bytes:
                        chunks.append(chunk[: max_bytes - size])
                        truncated = True
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                return FetchResult(
                    url=checked.url,
                    status_code=response.status_code,
                    content_type=(response.headers.get("content-type") or "").lower(),
                    body=b"".join(chunks),
                    truncated=truncated,
                )
            finally:
                await response.aclose()
    raise FetchError("The website redirected too many times")
