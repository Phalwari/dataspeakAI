"""Uploaded widget images (logos, avatars).

Files are content-addressed (``<sha256[:32]>.<ext>``) so the public URL carries no tenant id
and identical uploads share one object. Only raster formats are accepted, detected from the
file's magic bytes rather than its name or declared type; SVG is refused because it can carry
script when opened directly.
"""

from __future__ import annotations

import hashlib
from typing import Optional, Tuple

from services.storage import get_storage_service

MAX_ASSET_BYTES = 1024 * 1024  # 1 MB
_PREFIX = "widget_assets/"

_CONTENT_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}


class AssetRejected(ValueError):
    """The upload is not an accepted image."""


def sniff_image_type(data: bytes) -> Optional[str]:
    """Return the extension for a PNG, JPEG, WebP or GIF payload, else None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def content_type_for(asset_id: str) -> str:
    ext = asset_id.rsplit(".", 1)[-1].lower()
    return _CONTENT_TYPES.get(ext, "application/octet-stream")


def store_asset(data: bytes) -> Tuple[str, str]:
    """Validate, re-encode via Pillow, and store an image. Returns ``(asset_id, public_path)``."""
    from services.upload_security import UploadSecurityError, verify_and_reencode_image

    try:
        clean_bytes, ext, content_type = verify_and_reencode_image(data, max_bytes=MAX_ASSET_BYTES)
    except UploadSecurityError as exc:
        raise AssetRejected(str(exc)) from exc
    asset_id = f"{hashlib.sha256(clean_bytes).hexdigest()[:32]}.{ext}"
    get_storage_service().put_bytes(_PREFIX + asset_id, clean_bytes, content_type=content_type)
    return asset_id, f"/api/widget/assets/{asset_id}"


def load_asset(asset_id: str) -> Optional[bytes]:
    return get_storage_service().get_bytes(_PREFIX + asset_id)
