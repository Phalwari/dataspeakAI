"""Read a customer's website once and propose a widget appearance from it.

Pipeline (``sync_appearance_from_site``):
1. Fetch the page, up to 4 stylesheets and the web manifest through ``net_safety.safe_fetch``.
2. Extract *candidates* with deterministic rules: brand colors (theme-color meta, manifest,
   CSS custom properties, button/link/header colors), page background and text, fonts
   (CSS font-family, Google Fonts links) and logos (header logo img, og:image, icons).
3. Rules pick a draft. Then an LLM may re-pick among the numbered candidates. It only
   returns indices, never values, so page content cannot inject colors, fonts or URLs.
4. Text colors are chosen for contrast (WCAG 4.5:1) and the result is validated by
   ``schemas.WidgetAppearance``.

Nothing is saved here; the dashboard shows the draft and the user saves it.
"""

from __future__ import annotations

import asyncio
import colorsys
import json
import logging
import os
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

import schemas
from services import net_safety

logger = logging.getLogger(__name__)

MAX_HTML_BYTES = 1_500_000
MAX_CSS_BYTES = 400_000
MAX_MANIFEST_BYTES = 50_000
MAX_STYLESHEETS = 4
SYNC_BUDGET_SECONDS = 12.0
AI_PICK_TIMEOUT_SECONDS = 8.0

GENERIC_FONTS = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif",
    "ui-serif", "ui-monospace", "ui-rounded", "-apple-system", "blinkmacsystemfont", "inherit",
    "initial", "unset", "segoe ui", "helvetica", "helvetica neue", "arial", "roboto fallback",
    "apple color emoji", "segoe ui emoji", "segoe ui symbol", "noto color emoji", "emoji", "math",
}
_SITE_FONT_RE = re.compile(r"^[A-Za-z0-9 \-]{1,40}$")


def allow_private_hosts() -> bool:
    return os.getenv("ALLOW_PRIVATE_SITE_SYNC_HOSTS", "").strip().lower() == "true"


# ----------------------------------------------------------------------------- colors


def _clamp_byte(v: float) -> int:
    return max(0, min(255, int(round(v))))


def _hex(r: float, g: float, b: float) -> str:
    return f"#{_clamp_byte(r):02x}{_clamp_byte(g):02x}{_clamp_byte(b):02x}"


_HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})\b")
_RGB_RE = re.compile(r"rgba?\(\s*([\d.]+%?)[\s,]+([\d.]+%?)[\s,]+([\d.]+%?)(?:[\s,/]+([\d.]+%?))?\s*\)", re.I)
_HSL_RE = re.compile(r"hsla?\(\s*([\d.]+)(?:deg)?[\s,]+([\d.]+)%[\s,]+([\d.]+)%(?:[\s,/]+([\d.]+%?))?\s*\)", re.I)


def _alpha(raw: Optional[str]) -> float:
    if not raw:
        return 1.0
    try:
        return float(raw[:-1]) / 100 if raw.endswith("%") else float(raw)
    except ValueError:
        return 1.0


def _channel(raw: str) -> float:
    return float(raw[:-1]) * 2.55 if raw.endswith("%") else float(raw)


def parse_colors(value: str) -> List[str]:
    """Every opaque-enough color in a CSS value, as lowercase #rrggbb."""
    found: List[str] = []
    for m in _HEX_RE.finditer(value):
        h = m.group(1)
        if len(h) in (3, 4):
            if len(h) == 4 and int(h[3], 16) < 8:
                continue
            found.append("#" + "".join(c * 2 for c in h[:3]).lower())
        elif len(h) in (6, 8):
            if len(h) == 8 and int(h[6:8], 16) < 128:
                continue
            found.append("#" + h[:6].lower())
    for m in _RGB_RE.finditer(value):
        try:
            if _alpha(m.group(4)) < 0.5:
                continue
            found.append(_hex(_channel(m.group(1)), _channel(m.group(2)), _channel(m.group(3))))
        except ValueError:
            continue
    for m in _HSL_RE.finditer(value):
        try:
            if _alpha(m.group(4)) < 0.5:
                continue
            r, g, b = colorsys.hls_to_rgb(float(m.group(1)) % 360 / 360, float(m.group(3)) / 100, float(m.group(2)) / 100)
            found.append(_hex(r * 255, g * 255, b * 255))
        except ValueError:
            continue
    return found


def _rgb(hex_color: str) -> Tuple[int, int, int]:
    return int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)


def luminance(hex_color: str) -> float:
    def ch(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = _rgb(hex_color)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def readable_on(background: str) -> str:
    return "#ffffff" if contrast(background, "#ffffff") >= contrast(background, "#111827") else "#111827"


def mix(a: str, b: str, weight_a: float) -> str:
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    w = max(0.0, min(1.0, weight_a))
    return _hex(ra * w + rb * (1 - w), ga * w + gb * (1 - w), ba * w + bb * (1 - w))


def is_brandish(hex_color: str) -> bool:
    """Saturated enough and neither near-white nor near-black: usable as an accent."""
    r, g, b = (c / 255 for c in _rgb(hex_color))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return s >= 0.25 and 0.12 <= l <= 0.85


def _hue(hex_color: str) -> float:
    r, g, b = (c / 255 for c in _rgb(hex_color))
    return colorsys.rgb_to_hls(r, g, b)[0] * 360


# ----------------------------------------------------------------------------- signals


@dataclass
class SiteSignals:
    color_scores: Dict[str, float] = field(default_factory=lambda: defaultdict(float))
    color_sources: Dict[str, set] = field(default_factory=lambda: defaultdict(set))
    background: Optional[str] = None
    text: Optional[str] = None
    fonts: List[str] = field(default_factory=list)
    logos: List[Tuple[str, str, float]] = field(default_factory=list)  # (url, source, score)
    stylesheets: List[str] = field(default_factory=list)
    manifest_url: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    def add_color(self, color: str, weight: float, source: str) -> None:
        self.color_scores[color] += weight
        self.color_sources[color].add(source)

    def add_font(self, name: str) -> None:
        if name and name not in self.fonts:
            self.fonts.append(name)

    def add_logo(self, url: str, source: str, score: float) -> None:
        if url and all(u != url for u, _, _ in self.logos):
            self.logos.append((url, source, score))


_BRAND_PROP_RE = re.compile(r"--[\w-]*(primary|brand|accent|main|theme|highlight|cta)[\w-]*", re.I)
_FONT_PROP_RE = re.compile(r"--[\w-]*(font|family|typeface)[\w-]*", re.I)
_RULE_RE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


def first_font_family(value: str) -> Optional[str]:
    for part in value.split(","):
        name = part.strip().strip("'\"").strip()
        if not name or name.lower() in GENERIC_FONTS or name.startswith("var(") or name.startswith("--"):
            continue
        return name
    return None


def _declarations(block: str) -> List[Tuple[str, str]]:
    out = []
    for decl in block.split(";"):
        if ":" not in decl:
            continue
        prop, value = decl.split(":", 1)
        out.append((prop.strip().lower() if not prop.strip().startswith("--") else prop.strip(), value.strip()))
    return out


def extract_css(css: str, signals: SiteSignals) -> None:
    """Collect brand colors, background/text and fonts from a stylesheet."""
    css = _COMMENT_RE.sub("", css or "")
    for selector_raw, block in _RULE_RE.findall(css):
        selector = selector_raw.strip().lower()
        if selector.startswith("@font-face"):
            continue
        is_root = any(s.strip() in (":root", "html", "body", ":host") for s in selector.split(","))
        is_button = any(k in selector for k in ("button", ".btn", "[type=submit]", ".cta", ".button"))
        is_link = bool(re.search(r"(^|[\s,>])a([:\s.,]|$)", selector))
        is_chrome = any(k in selector for k in ("header", "nav", ".navbar", ".topbar"))
        is_heading = bool(re.search(r"(^|[\s,])h[1-3]([:\s.,]|$)", selector))
        for prop, value in _declarations(block):
            if prop.startswith("--"):
                if _BRAND_PROP_RE.fullmatch(prop):
                    for c in parse_colors(value):
                        signals.add_color(c, 6.0, f"css variable {prop}")
                elif _FONT_PROP_RE.fullmatch(prop):
                    name = first_font_family(value)
                    if name:
                        signals.add_font(name)
                continue
            if prop in ("font-family", "font"):
                if is_root or is_heading:
                    name = first_font_family(value if prop == "font-family" else value.split(" ")[-1])
                    if name:
                        signals.add_font(name)
                continue
            colors = parse_colors(value)
            if not colors:
                continue
            color = colors[0]
            if prop in ("background", "background-color"):
                if is_root and signals.background is None:
                    signals.background = color
                elif is_button:
                    signals.add_color(color, 4.0, "button background")
                elif is_chrome:
                    signals.add_color(color, 2.0, "header background")
                else:
                    signals.add_color(color, 0.5, "background")
            elif prop == "color":
                if is_root and signals.text is None:
                    signals.text = color
                elif is_link:
                    signals.add_color(color, 2.5, "link color")
                elif is_button:
                    signals.add_color(color, 1.0, "button text")
                else:
                    signals.add_color(color, 0.3, "text color")
            elif prop in ("border-color", "border", "outline-color", "fill"):
                signals.add_color(color, 0.4, prop)


def extract_html(html: str, base_url: str, signals: SiteSignals) -> None:
    """Collect signals from the page markup (meta, links, logos, inline styles)."""
    soup = BeautifulSoup(html or "", "html.parser")

    for meta in soup.find_all("meta"):
        name = (meta.get("name") or meta.get("property") or "").lower()
        content = (meta.get("content") or "").strip()
        if name in ("theme-color", "msapplication-tilecolor"):
            for c in parse_colors(content):
                signals.add_color(c, 8.0, "theme-color meta")
        elif name in ("og:image", "twitter:image"):
            signals.add_logo(urljoin(base_url, content), name, 1.0)

    for link in soup.find_all("link"):
        rel = " ".join(link.get("rel") or []).lower()
        href = (link.get("href") or "").strip()
        if not href:
            continue
        absolute = urljoin(base_url, href)
        if "stylesheet" in rel:
            host = urlparse(absolute).hostname or ""
            if host.endswith("fonts.googleapis.com"):
                for fam in parse_qs(urlparse(absolute).query).get("family", []):
                    signals.add_font(fam.split(":")[0].replace("+", " ").strip())
            elif len(signals.stylesheets) < MAX_STYLESHEETS:
                signals.stylesheets.append(absolute)
        elif "manifest" in rel:
            signals.manifest_url = absolute
        elif "apple-touch-icon" in rel:
            signals.add_logo(absolute, "apple-touch-icon", 2.0)
        elif "icon" in rel:
            sizes = (link.get("sizes") or "").lower()
            m = re.match(r"(\d+)x", sizes)
            size = int(m.group(1)) if m else 32
            signals.add_logo(absolute, "favicon", 0.5 + min(size, 512) / 256)

    for img in soup.find_all("img"):
        hay = " ".join(
            str(img.get(attr) or "") for attr in ("class", "id", "alt", "src")
        ).lower()
        if "logo" not in hay:
            continue
        src = (img.get("src") or img.get("data-src") or "").strip()
        if not src or src.startswith("data:"):
            continue
        in_header = img.find_parent(["header", "nav"]) is not None
        signals.add_logo(urljoin(base_url, src), "header logo" if in_header else "logo image", 5.0 if in_header else 3.5)

    for style in soup.find_all("style"):
        extract_css(style.get_text() or "", signals)
    for tag in soup.find_all(["body", "header", "nav", "button", "a"], style=True)[:50]:
        extract_css(f"{tag.name} {{{tag.get('style')}}}", signals)


def apply_manifest(raw: bytes, signals: SiteSignals) -> None:
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except (ValueError, UnicodeDecodeError):
        return
    if not isinstance(data, dict):
        return
    for c in parse_colors(str(data.get("theme_color") or "")):
        signals.add_color(c, 6.0, "manifest theme_color")
    for c in parse_colors(str(data.get("background_color") or "")):
        if signals.background is None:
            signals.background = c


# ----------------------------------------------------------------------------- candidates


@dataclass
class Candidates:
    colors: List[str]
    fonts: List[str]
    logos: List[str]
    background: str
    text: str
    is_dark: bool


def build_candidates(signals: SiteSignals) -> Candidates:
    ranked = sorted(signals.color_scores.items(), key=lambda kv: kv[1], reverse=True)
    colors: List[str] = []
    for color, _score in ranked:
        if not is_brandish(color):
            continue
        # Skip near-duplicates of a stronger color (same hue family and similar lightness).
        if any(abs(_hue(color) - _hue(c)) < 8 and abs(luminance(color) - luminance(c)) < 0.05 for c in colors):
            continue
        colors.append(color)
        if len(colors) >= 8:
            break
    background = signals.background or "#ffffff"
    text = signals.text or readable_on(background)
    logos = [url for url, _src, _score in sorted(signals.logos, key=lambda t: t[2], reverse=True)]
    logos = [u for u in logos if u.lower().startswith(("https://", "http://"))][:5]
    return Candidates(
        colors=colors,
        fonts=[f for f in signals.fonts if _SITE_FONT_RE.match(f)][:6],
        logos=logos,
        background=background,
        text=text,
        is_dark=luminance(background) < 0.18,
    )


def font_setting(name: Optional[str]) -> str:
    if not name:
        return "system-sans"
    for g in schemas.WIDGET_GOOGLE_FONTS:
        if g.lower() == name.lower():
            return f"google:{g}"
    lowered = name.lower()
    if lowered in ("georgia", "times new roman", "times"):
        return "system-serif"
    if _SITE_FONT_RE.match(name):
        return f"site:{name}"
    return "system-sans"


@dataclass
class Picks:
    primary: Optional[int]
    header_bg: Optional[int]
    launcher_bg: Optional[int]
    font: Optional[int]
    logo: Optional[int]
    mode: str


def rules_pick(c: Candidates) -> Picks:
    return Picks(
        primary=0 if c.colors else None,
        header_bg=0 if c.colors else None,
        launcher_bg=0 if c.colors else None,
        font=0 if c.fonts else None,
        logo=0 if c.logos else None,
        mode="dark" if c.is_dark else "light",
    )


def build_appearance(c: Candidates, p: Picks) -> schemas.WidgetAppearance:
    def color_at(i: Optional[int], fallback: str) -> str:
        return c.colors[i] if i is not None and 0 <= i < len(c.colors) else fallback

    primary = color_at(p.primary, "#3b82f6")
    header_bg = color_at(p.header_bg, primary)
    launcher_bg = color_at(p.launcher_bg, primary)
    font_name = c.fonts[p.font] if p.font is not None and 0 <= p.font < len(c.fonts) else None
    logo = c.logos[p.logo] if p.logo is not None and 0 <= p.logo < len(c.logos) else None

    appearance = schemas.WidgetAppearance()
    appearance.preset = "site-sync"
    appearance.mode = "dark" if p.mode == "dark" else "light"
    col = appearance.colors
    col.primary = primary
    col.header_bg = header_bg
    col.header_text = readable_on(header_bg)
    col.user_bubble = primary
    col.user_text = readable_on(primary)
    col.launcher_bg = launcher_bg
    col.launcher_icon = readable_on(launcher_bg)
    if appearance.mode == "light":
        bg = c.background if luminance(c.background) > 0.8 else "#ffffff"
        col.background = bg
        col.bot_bubble = mix(primary, bg, 0.07)
        col.bot_text = c.text if contrast(c.text, col.bot_bubble) >= 4.5 else readable_on(col.bot_bubble)
        col.input_bg = bg
        col.border = mix(primary, bg, 0.14)
    appearance.typography.font = font_setting(font_name)
    if logo:
        try:
            appearance.branding.logo_url = schemas._validate_widget_image_url(logo)
        except ValueError:
            appearance.branding.logo_url = None
    # Round-trip through validation so every bound holds.
    return schemas.WidgetAppearance.model_validate(appearance.model_dump(mode="json"))


# ----------------------------------------------------------------------------- AI pick


def ai_prompt(c: Candidates) -> str:
    colors = "\n".join(f"{i}: {hex_}" for i, hex_ in enumerate(c.colors)) or "(none)"
    fonts = "\n".join(f"{i}: {name}" for i, name in enumerate(c.fonts)) or "(none)"
    # Paths only, stripped to safe characters: page-controlled text never reaches the prompt raw.
    logos = "\n".join(
        f"{i}: {re.sub(r'[^A-Za-z0-9._/-]', '', urlparse(u).path)[-60:] or '/'}" for i, u in enumerate(c.logos)
    ) or "(none)"
    return (
        "You are choosing a chat widget theme that matches a company's website.\n"
        "Pick ONLY by index from the numbered candidates. Candidates were extracted from the site "
        "and ranked by how prominently they appear.\n\n"
        f"Brand color candidates:\n{colors}\n\n"
        f"Page background: {c.background} (dark page: {str(c.is_dark).lower()})\n\n"
        f"Font candidates:\n{fonts}\n\n"
        f"Logo candidates (file paths):\n{logos}\n\n"
        "Choose: the main brand/accent color, the color for the widget header, the color for the "
        "launcher button, the body font, the best logo (prefer a wordmark or icon over a photo), and "
        "light or dark mode.\n"
        'Respond with JSON only: {"primary": <int|null>, "header_bg": <int|null>, '
        '"launcher_bg": <int|null>, "font": <int|null>, "logo": <int|null>, "mode": "light"|"dark"}'
    )


def parse_ai_picks(raw: str, c: Candidates, fallback: Picks) -> Optional[Picks]:
    """Indices only; anything outside the candidate lists falls back to the rules pick."""
    if not raw:
        return None
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None

    def idx(key: str, size: int, default: Optional[int]) -> Optional[int]:
        v = data.get(key)
        if isinstance(v, bool) or not isinstance(v, int):
            return default
        return v if 0 <= v < size else default

    mode = data.get("mode")
    return Picks(
        primary=idx("primary", len(c.colors), fallback.primary),
        header_bg=idx("header_bg", len(c.colors), fallback.header_bg),
        launcher_bg=idx("launcher_bg", len(c.colors), fallback.launcher_bg),
        font=idx("font", len(c.fonts), fallback.font),
        logo=idx("logo", len(c.logos), fallback.logo),
        mode=mode if mode in ("light", "dark") else fallback.mode,
    )


async def ai_pick(c: Candidates, fallback: Picks, gateway: Any, tenant_id: int, user_id: Optional[int]) -> Optional[Picks]:
    if not c.colors and not c.fonts and not c.logos:
        return None
    try:
        from services.llm_scope import set_llm_scope

        set_llm_scope(tenant_id, user_id)
        raw = await asyncio.wait_for(
            gateway.generate(prompt=ai_prompt(c), tenant_id=tenant_id, purpose="widget_theme_sync", temperature=0.1),
            timeout=AI_PICK_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # no keys, quota, timeout, provider error: rules result stands
        logger.info("Widget theme AI pick skipped: %s", exc.__class__.__name__)
        return None
    return parse_ai_picks(raw if isinstance(raw, str) else "", c, fallback)


# ----------------------------------------------------------------------------- orchestration


def _decode(body: bytes, content_type: str) -> str:
    m = re.search(r"charset=([\w-]+)", content_type or "")
    try:
        return body.decode(m.group(1) if m else "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


async def sync_appearance_from_site(
    origin: str,
    *,
    tenant_id: int,
    user_id: Optional[int] = None,
    gateway: Any = None,
    transport: Any = None,
    use_ai: bool = True,
) -> Dict[str, Any]:
    """Fetch ``origin`` and return ``{"appearance": dict, "report": dict}``.

    Raises ``net_safety.UnsafeUrlError`` / ``net_safety.FetchError`` when the page itself
    cannot be read; stylesheet and manifest failures only add notes.
    """
    allow_private = allow_private_hosts()
    deadline = time.monotonic() + SYNC_BUDGET_SECONDS
    page = await net_safety.safe_fetch(
        origin,
        max_bytes=MAX_HTML_BYTES,
        deadline=deadline,
        allow_private=allow_private,
        accept="text/html,application/xhtml+xml",
        transport=transport,
    )
    if "html" not in page.content_type and not page.body.lstrip().startswith(b"<"):
        raise net_safety.FetchError("That address did not return a web page")

    signals = SiteSignals()
    extract_html(_decode(page.body, page.content_type), page.url, signals)

    async def fetch_text(url: str, limit: int, accept: str) -> Optional[str]:
        try:
            res = await net_safety.safe_fetch(
                url, max_bytes=limit, deadline=deadline, allow_private=allow_private, accept=accept, transport=transport
            )
            return _decode(res.body, res.content_type)
        except (net_safety.UnsafeUrlError, net_safety.FetchError):
            return None

    css_results = await asyncio.gather(
        *(fetch_text(url, MAX_CSS_BYTES, "text/css,*/*;q=0.1") for url in signals.stylesheets)
    )
    skipped = sum(1 for r in css_results if r is None)
    for css in css_results:
        if css:
            extract_css(css, signals)
    if skipped:
        signals.notes.append(f"{skipped} stylesheet(s) could not be read")
    if signals.manifest_url:
        manifest = await fetch_text(signals.manifest_url, MAX_MANIFEST_BYTES, "application/manifest+json,application/json")
        if manifest:
            apply_manifest(manifest.encode("utf-8"), signals)

    candidates = build_candidates(signals)
    picks = rules_pick(candidates)
    ai_used = False
    if use_ai:
        if gateway is None:
            from services.llm_generation_service import llm_gateway

            gateway = llm_gateway
        ai_picks = await ai_pick(candidates, picks, gateway, tenant_id, user_id)
        if ai_picks is not None:
            picks = ai_picks
            ai_used = True

    appearance = build_appearance(candidates, picks)
    if not candidates.colors:
        signals.notes.append("No brand color found; kept the default blue")
    return {
        "appearance": appearance.model_dump(mode="json"),
        "report": {
            "colors_found": len(candidates.colors),
            "fonts_found": candidates.fonts,
            "logo": appearance.branding.logo_url,
            "ai_used": ai_used,
            "notes": signals.notes,
        },
    }
