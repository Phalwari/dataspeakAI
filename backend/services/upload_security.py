"""Zero-RAM upload security, bomb/macro/XXE guards, PDF active-content checks & image re-encoding (SEC-PROD-1)."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import tempfile
import threading
import zipfile
from typing import Any, Callable, Iterator, Optional, Tuple

from fastapi import HTTPException, UploadFile, status

CHUNK_SIZE_BYTES = 65_536
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_DATASET_BYTES = 25 * 1024 * 1024
MAX_XLS_BYTES = 15 * 1024 * 1024
MAX_AVATAR_BYTES = 5 * 1024 * 1024
MAX_WIDGET_ASSET_BYTES = 1 * 1024 * 1024

MAX_XLSX_ENTRIES = 250
MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 50.0
MAX_XLSX_XML_COMPRESSION_RATIO = 200.0
MAX_XLSX_RATIO_MIN_UNCOMPRESSED = 10 * 1024 * 1024  # 10 MB threshold before ratio triggers

DEFAULT_MAX_DATASET_ROWS = 200_000
DEFAULT_MAX_DATASET_COLS = 250
MAX_IMAGE_PIXELS = 16_000_000

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_DANGEROUS_BIN_PREFIXES = (b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"#!")
_XML_BOMB_RE = re.compile(rb"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_PDF_ACTIVE_NAMES = {b"JavaScript", b"JS", b"Launch", b"RichMedia", b"EmbeddedFiles"}
_PDF_NAME_RE = re.compile(rb"/([^\s/<>\[\]()%]+)")
_PDF_NAME_HEX_RE = re.compile(rb"#([0-9A-Fa-f]{2})")
_PDF_HEX_STRING_RE = re.compile(rb"(?<!<)<[0-9A-Fa-f\s]*>(?!>)")
_SIGNED_NUMERIC_RE = re.compile(r"^[+-]?(?:\$?\d[\d,]*(?:\.\d+)?|\.\d+)%?$")
_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_PIL_PIXEL_LOCK = threading.Lock()

_IMAGE_FORMAT_MAP = {
    "png": ("PNG", "image/png"),
    "jpg": ("JPEG", "image/jpeg"),
    "webp": ("WEBP", "image/webp"),
    "gif": ("GIF", "image/gif"),
}


class UploadSecurityError(ValueError):
    """Raised when an uploaded file fails security validation."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST) -> None:
        super().__init__(message)
        self.status_code = status_code


def sanitize_upload_filename(raw_name: Optional[str], default_name: str = "upload.bin") -> str:
    """Strip directory traversal, path separators, quotes, semicolons, and control chars."""
    cleaned = (raw_name or "").replace("\\", "/")
    cleaned = os.path.basename(cleaned)
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = cleaned.replace('"', "").replace(";", "").strip().strip(".")
    if not cleaned:
        return default_name
    return cleaned[:180]


def sniff_raster_image_type(data: bytes) -> Optional[str]:
    """Return canonical extension (png/jpg/webp/gif) from magic bytes, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


async def read_upload_bytes_bounded(upload_file: UploadFile, *, max_bytes: int) -> bytes:
    """Read an UploadFile in 64 KB chunks, aborting immediately with HTTP 413 above max_bytes."""
    limit = max(1, int(max_bytes))
    chunks: list[bytes] = []
    total = 0
    while chunk := await upload_file.read(CHUNK_SIZE_BYTES):
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {max(1, limit // (1024 * 1024))}MB.",
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
    return b"".join(chunks)


async def stream_upload_to_tempfile(
    upload_file: UploadFile,
    *,
    max_bytes: int,
    suffix: str = "",
    first_chunk_validator: Optional[Callable[[bytes], None]] = None,
) -> Tuple[str, int, str]:
    """Stream an UploadFile to a temp file in 64 KB chunks with byte cap & incremental SHA-256."""
    limit = max(1, int(max_bytes))
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    sha256 = hashlib.sha256()
    total = 0
    first_chunk = True

    try:
        with open(tmp_path, "wb") as out_f:
            while chunk := await upload_file.read(CHUNK_SIZE_BYTES):
                if first_chunk:
                    if first_chunk_validator is not None:
                        first_chunk_validator(chunk)
                    first_chunk = False
                total += len(chunk)
                if total > limit:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {max(1, limit // (1024 * 1024))}MB.",
                    )
                sha256.update(chunk)
                out_f.write(chunk)
        if total == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
        return tmp_path, total, sha256.hexdigest()
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


def inspect_tabular_upload_safety(file_path: str, ext: str) -> None:
    """Validate CSV, XLSX, and XLS uploads against zip bombs, macros, XXE, and spoofed binaries."""
    norm_ext = (ext or "").lower().strip()
    if not norm_ext.startswith("."):
        norm_ext = f".{norm_ext}"

    if not os.path.isfile(file_path):
        raise UploadSecurityError("Uploaded file could not be read.")

    with open(file_path, "rb") as fh:
        header = fh.read(4096)

    if not header:
        raise UploadSecurityError("Uploaded file is empty.")

    if header.startswith(_DANGEROUS_BIN_PREFIXES):
        raise UploadSecurityError("Executable or script files are not permitted as datasets.")

    if norm_ext == ".csv":
        if b"\x00" in header:
            raise UploadSecurityError("CSV file appears to contain binary data.")
        return

    if norm_ext == ".xls":
        if not header.startswith(_OLE2_MAGIC):
            raise UploadSecurityError("File with .xls extension is not a valid legacy Excel workbook.")
        return

    if norm_ext == ".xlsx":
        if not header.startswith(b"PK\x03\x04"):
            raise UploadSecurityError("File with .xlsx extension is not a valid Excel zip container.")
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                infos = zf.infolist()
                if len(infos) > MAX_XLSX_ENTRIES:
                    raise UploadSecurityError(
                        f"Excel archive contains too many entries ({len(infos)} > {MAX_XLSX_ENTRIES})."
                    )

                total_uncompressed = 0
                total_compressed = 0
                for info in infos:
                    lower_name = info.filename.lower().replace("\\", "/")
                    if lower_name.endswith("vbaproject.bin") or "vbaproject" in lower_name:
                        raise UploadSecurityError("Macro-enabled Excel workbooks (vbaProject.bin) are not permitted.")

                    uncomp = max(0, int(info.file_size))
                    comp = max(0, int(info.compress_size))
                    total_uncompressed += uncomp
                    total_compressed += comp

                    if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                        raise UploadSecurityError("Excel workbook exceeds maximum uncompressed size limit.")

                    if uncomp > MAX_XLSX_RATIO_MIN_UNCOMPRESSED:
                        ratio = uncomp / max(1, comp)
                        max_ratio = (
                            MAX_XLSX_XML_COMPRESSION_RATIO
                            if lower_name.endswith((".xml", ".rels"))
                            else MAX_XLSX_COMPRESSION_RATIO
                        )
                        if ratio > max_ratio:
                            raise UploadSecurityError(
                                f"Excel archive rejected due to unsafe compression ratio ({ratio:.1f}:1 zip bomb check)."
                            )

                if total_uncompressed > MAX_XLSX_RATIO_MIN_UNCOMPRESSED:
                    overall_ratio = total_uncompressed / max(1, total_compressed)
                    if overall_ratio > MAX_XLSX_XML_COMPRESSION_RATIO:
                        raise UploadSecurityError(
                            f"Excel archive rejected due to unsafe overall compression ratio ({overall_ratio:.1f}:1 zip bomb check)."
                        )

                # Stream-scan XML entries with small overlap to catch DOCTYPE/ENTITY without blowing RAM
                for info in infos:
                    lower_name = info.filename.lower()
                    if not (lower_name.endswith(".xml") or lower_name.endswith(".rels")):
                        continue
                    overlap = b""
                    with zf.open(info, "r") as entry_fh:
                        while True:
                            chunk = entry_fh.read(CHUNK_SIZE_BYTES)
                            if not chunk:
                                break
                            window = overlap + chunk
                            if _XML_BOMB_RE.search(window):
                                raise UploadSecurityError(
                                    "Excel XML entry contains forbidden DOCTYPE/ENTITY declaration."
                                )
                            overlap = window[-32:]
        except UploadSecurityError:
            raise
        except zipfile.BadZipFile as exc:
            raise UploadSecurityError(f"Invalid .xlsx archive: {exc}") from exc
        return

    raise UploadSecurityError(f"Unsupported dataset extension '{norm_ext}'.")


def enforce_dataframe_bounds(
    df: Any,
    *,
    max_rows: Optional[int] = None,
    max_cols: Optional[int] = None,
) -> None:
    """Reject DataFrames exceeding safe row/column bounds for the 4 GB production VM."""
    row_cap = int(max_rows if max_rows is not None else os.getenv("MAX_DATASET_ROWS", str(DEFAULT_MAX_DATASET_ROWS)))
    col_cap = int(max_cols if max_cols is not None else os.getenv("MAX_DATASET_COLS", str(DEFAULT_MAX_DATASET_COLS)))
    num_rows, num_cols = df.shape
    if num_cols > col_cap:
        raise UploadSecurityError(f"Dataset exceeds maximum allowed column count ({num_cols} > {col_cap}).")
    if num_rows > row_cap:
        raise UploadSecurityError(f"Dataset exceeds maximum allowed row count ({num_rows} > {row_cap}).")


def neutralize_csv_cell(value: Any) -> Any:
    """Prefix spreadsheet formula triggers with ``'`` while preserving signed numeric/currency/pct literals."""
    if not isinstance(value, str) or not value:
        return value
    if value[0] in ("\t", "\r", "\n"):
        return "'" + value
    lstripped = value.lstrip(" ")
    if lstripped and lstripped[0] in _FORMULA_TRIGGER_CHARS:
        if value == lstripped and _SIGNED_NUMERIC_RE.match(value):
            return value
        return "'" + value
    return value


def sanitize_csv_file_for_download(file_path: str) -> Iterator[bytes]:
    """Stream a CSV file from disk with delimiter detection and formula-injection neutralization."""
    from services.tabular_reader import _detect_delimiter

    encodings = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
    chosen_enc = "utf-8"
    with open(file_path, "rb") as raw_fh:
        sample_bytes = raw_fh.read(32_768)
    sample_text = ""
    for enc in encodings:
        try:
            sample_text = sample_bytes.decode(enc)
            chosen_enc = enc
            break
        except UnicodeDecodeError:
            continue
    if not sample_text:
        sample_text = sample_bytes.decode("utf-8", errors="replace")
    delim = _detect_delimiter(sample_text)

    with open(file_path, "r", encoding=chosen_enc, newline="", errors="replace") as fh:
        reader = csv.reader(fh, delimiter=delim)
        for row in reader:
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=delim, lineterminator="\r\n")
            writer.writerow([neutralize_csv_cell(cell) for cell in row])
            yield buf.getvalue().encode("utf-8")


def _strip_pdf_literal_strings(data: bytes) -> bytes:
    """Remove PDF parenthesized literal strings ``(...)`` respecting escapes and nesting."""
    out = bytearray()
    depth = 0
    escaped = False
    for b in data:
        if depth > 0:
            if escaped:
                escaped = False
            elif b == ord("\\"):
                escaped = True
            elif b == ord("("):
                depth += 1
            elif b == ord(")"):
                depth -= 1
            continue
        if b == ord("("):
            depth = 1
            out.append(ord(" "))
        else:
            out.append(b)
    return bytes(out)


def _scan_pdf_dict_for_active_names(raw_dict_bytes: bytes) -> Optional[str]:
    """Decode PDF Name ``#XX`` hex escapes outside literal/hex strings and flag active-content names."""
    stripped = _PDF_HEX_STRING_RE.sub(b" ", _strip_pdf_literal_strings(raw_dict_bytes))
    for match in _PDF_NAME_RE.finditer(stripped):
        raw_name = match.group(1)
        decoded = _PDF_NAME_HEX_RE.sub(lambda m: bytes([int(m.group(1), 16)]), raw_name)
        if decoded in _PDF_ACTIVE_NAMES:
            return "/" + decoded.decode("ascii", errors="ignore")
    return None


def inspect_pdf_active_content(file_path: str) -> None:
    """Reject PDFs carrying executable/active content (/JavaScript, /JS, /Launch, /RichMedia, /EmbeddedFiles).

    Uses PyMuPDF xref object headers with PDF Name ``#XX`` decoding and literal-string stripping
    so prose text and ``/URI (https://.../JS/...)`` links are NOT falsely rejected.
    """
    if not os.path.isfile(file_path):
        raise UploadSecurityError("PDF file not found.")

    try:
        import fitz

        doc = fitz.open(file_path)
        try:
            if getattr(doc, "embfile_count", None) and doc.embfile_count() > 0:
                raise UploadSecurityError("PDF contains active content (/EmbeddedFiles) and is not permitted.")
            for xref in range(1, doc.xref_length()):
                try:
                    obj_str = doc.xref_object(xref, compressed=False) or ""
                except Exception:
                    continue
                hit = _scan_pdf_dict_for_active_names(obj_str.encode("latin-1", errors="ignore"))
                if hit:
                    raise UploadSecurityError(
                        f"PDF contains disallowed active content ({hit}) and cannot be uploaded."
                    )
        finally:
            doc.close()
    except UploadSecurityError:
        raise
    except Exception:
        # Bounded streaming fallback (never loads full file into RAM)
        overlap = b""
        with open(file_path, "rb") as fh:
            while chunk := fh.read(CHUNK_SIZE_BYTES):
                window = overlap + chunk
                hit = _scan_pdf_dict_for_active_names(window)
                if hit:
                    raise UploadSecurityError(
                        f"PDF contains disallowed active content ({hit}) and cannot be uploaded."
                    )
                overlap = window[-128:]


def verify_and_reencode_image(
    data: bytes,
    *,
    max_bytes: int,
    max_pixels: int = MAX_IMAGE_PIXELS,
) -> Tuple[bytes, str, str]:
    """Verify raster magic bytes, pixel bounds, and re-encode via Pillow to strip EXIF & polyglot tails."""
    if not data:
        raise UploadSecurityError("The file is empty.")
    if len(data) > max_bytes:
        raise UploadSecurityError(
            f"Images must be {max(1, max_bytes // (1024 * 1024))} MB or smaller.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )

    ext = sniff_raster_image_type(data)
    if ext is None:
        raise UploadSecurityError("Only PNG, JPEG, WebP or GIF images are accepted.")

    pil_format, content_type = _IMAGE_FORMAT_MAP[ext]

    from PIL import Image, ImageOps

    # Restrict strictly to raster plugins so vulnerable TIFF/MIC/etc. decoders are never invoked
    allowed_formats = ["PNG", "JPEG", "WEBP", "GIF"]
    with _PIL_PIXEL_LOCK:
        prev_max_pixels = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = max_pixels
        try:
            with Image.open(io.BytesIO(data), formats=allowed_formats) as im:
                width, height = im.size
                if width <= 0 or height <= 0 or (width * height) > max_pixels:
                    raise UploadSecurityError("Image dimensions exceed maximum allowed pixel limit.")
                im.load()

                if ext == "gif":
                    out_buf = io.BytesIO()
                    # Re-encode first frame safely to avoid pathological animated GIF n_frames loops
                    frame = im.convert("P", palette=Image.Palette.ADAPTIVE) if im.mode not in {"P", "L", "RGB"} else im.copy()
                    frame.save(out_buf, format="GIF")
                    clean_bytes = out_buf.getvalue()
                else:
                    transposed = ImageOps.exif_transpose(im)
                    if pil_format == "JPEG" and transposed.mode not in {"RGB", "L"}:
                        transposed = transposed.convert("RGB")
                    out_buf = io.BytesIO()
                    save_kwargs: dict[str, Any] = {}
                    if pil_format == "JPEG":
                        save_kwargs["quality"] = 90
                    elif pil_format == "WEBP":
                        save_kwargs["quality"] = 90
                    transposed.save(out_buf, format=pil_format, **save_kwargs)
                    clean_bytes = out_buf.getvalue()
        except UploadSecurityError:
            raise
        except Exception as exc:
            raise UploadSecurityError(f"Invalid or corrupted image file: {exc}") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_max_pixels

    if len(clean_bytes) > max_bytes:
        raise UploadSecurityError(
            f"Processed image exceeds {max(1, max_bytes // (1024 * 1024))} MB limit.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    return clean_bytes, ext, content_type
