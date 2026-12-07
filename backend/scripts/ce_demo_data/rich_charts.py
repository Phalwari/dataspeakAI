"""Zero-dependency PyMuPDF SVG-to-PNG branded chart renderers."""

from __future__ import annotations

import html
from typing import Dict, List, Sequence, Tuple

import fitz

BRAND_PALETTES: Dict[str, Dict[str, str]] = {
    "cloudpulse": {
        "name": "CloudPulse",
        "primary": "#1438B8",
        "accent": "#D94826",
        "secondary": "#3B82F6",
        "surface": "#F7F8FA",
        "card": "#FFFFFF",
        "text": "#0F172A",
        "muted": "#64748B",
        "grid": "#E2E8F0",
    },
    "northstar": {
        "name": "NorthStar Commerce",
        "primary": "#123524",
        "accent": "#E85D04",
        "secondary": "#2D6A4F",
        "surface": "#EEF0EC",
        "card": "#FFFFFF",
        "text": "#14221B",
        "muted": "#526358",
        "grid": "#D6DDD4",
    },
    "medvista": {
        "name": "MedVista Clinical Group",
        "primary": "#162B49",
        "accent": "#2E6F5E",
        "secondary": "#B8863B",
        "surface": "#F5F3EE",
        "card": "#FFFFFF",
        "text": "#162B49",
        "muted": "#5C6B7E",
        "grid": "#DFDBD2",
    },
}


def svg_to_png_bytes(svg_str: str, dpi: int = 200) -> bytes:
    """Rasterize an SVG string to PNG bytes using PyMuPDF (zero OS/C deps)."""
    doc = fitz.open("svg", svg_str.encode("utf-8"))
    try:
        pix = doc[0].get_pixmap(dpi=dpi)
        return pix.tobytes("png")
    finally:
        doc.close()


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def _fmt_val(val: float, fmt: str) -> str:
    try:
        return fmt.format(val)
    except Exception:
        return f"{val:.1f}"


def _svg_header(width: int, height: int, palette: Dict[str, str], title: str, subtitle: str) -> List[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="{palette["surface"]}" rx="8"/>',
        f'<rect x="12" y="12" width="{width - 24}" height="{height - 24}" fill="{palette["card"]}" stroke="{palette["grid"]}" stroke-width="1" rx="6"/>',
        f'<rect x="12" y="12" width="{width - 24}" height="5" fill="{palette["primary"]}" rx="2"/>',
        f'<text x="32" y="42" font-family="Helvetica, Arial, sans-serif" font-size="16" font-weight="bold" fill="{palette["text"]}">{_esc(title)}</text>',
        f'<text x="32" y="60" font-family="Helvetica, Arial, sans-serif" font-size="11" fill="{palette["muted"]}">{_esc(subtitle)}</text>',
    ]


def _series_colors(palette: Dict[str, str]) -> List[str]:
    return [
        palette["primary"],
        palette["accent"],
        palette.get("secondary", "#475569"),
        palette.get("muted", "#64748B"),
    ]


def _draw_legend(
    parts: List[str],
    names: Sequence[str],
    colors: Sequence[str],
    palette: Dict[str, str],
    x_start: int,
    y: int,
) -> None:
    cx = x_start
    for idx, name in enumerate(names):
        col = colors[idx % len(colors)]
        parts.append(f'<rect x="{cx}" y="{y - 9}" width="10" height="10" fill="{col}" rx="2"/>')
        label = _esc(name)
        parts.append(
            f'<text x="{cx + 15}" y="{y}" font-family="Helvetica, Arial, sans-serif" font-size="10.5" fill="{palette["text"]}">{label}</text>'
        )
        cx += 28 + len(str(name)) * 6


def render_bar_chart_svg(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    values: Sequence[float],
    palette: Dict[str, str],
    value_fmt: str = "{:.0f}",
    legend_label: str = "Value",
    width: int = 720,
    height: int = 360,
) -> str:
    """Render a vertical bar chart SVG with gridlines, value labels, and legend."""
    parts = _svg_header(width, height, palette, title, subtitle)
    _draw_legend(parts, [legend_label], [palette["primary"]], palette, width - 220, 42)

    left, right, top, bottom = 74, width - 32, 84, height - 48
    plot_w = right - left
    plot_h = bottom - top
    max_val = max([float(v) for v in values] + [1.0]) * 1.15

    # Horizontal gridlines
    ticks = 4
    for i in range(ticks + 1):
        frac = i / ticks
        gy = bottom - frac * plot_h
        gval = max_val * frac
        parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" stroke="{palette["grid"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(_fmt_val(gval, value_fmt))}</text>'
        )

    n = max(len(labels), 1)
    slot_w = plot_w / n
    bar_w = min(46.0, slot_w * 0.58)
    for idx, (lbl, val) in enumerate(zip(labels, values)):
        v = max(float(val), 0.0)
        bh = (v / max_val) * plot_h if max_val > 0 else 0.0
        bx = left + idx * slot_w + (slot_w - bar_w) / 2.0
        by = bottom - bh
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{palette["primary"]}" rx="3"/>')
        parts.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{by - 6:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" font-weight="bold" fill="{palette["text"]}">{_esc(_fmt_val(v, value_fmt))}</text>'
        )
        parts.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{bottom + 16}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(lbl)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_grouped_bar_svg(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float]]],
    palette: Dict[str, str],
    value_fmt: str = "{:.0f}",
    width: int = 720,
    height: int = 360,
) -> str:
    """Render a multi-series grouped bar chart SVG."""
    parts = _svg_header(width, height, palette, title, subtitle)
    colors = _series_colors(palette)
    _draw_legend(parts, [s[0] for s in series], colors, palette, 32, 78)

    left, right, top, bottom = 74, width - 32, 96, height - 48
    plot_w = right - left
    plot_h = bottom - top
    all_vals = [float(v) for _, vals in series for v in vals]
    max_val = max(all_vals + [1.0]) * 1.15

    ticks = 4
    for i in range(ticks + 1):
        frac = i / ticks
        gy = bottom - frac * plot_h
        gval = max_val * frac
        parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" stroke="{palette["grid"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(_fmt_val(gval, value_fmt))}</text>'
        )

    n = max(len(labels), 1)
    m = max(len(series), 1)
    slot_w = plot_w / n
    group_w = slot_w * 0.72
    bar_w = min(28.0, (group_w - (m - 1) * 4) / m)
    actual_group_w = m * bar_w + (m - 1) * 4

    for idx, lbl in enumerate(labels):
        gx0 = left + idx * slot_w + (slot_w - actual_group_w) / 2.0
        for s_idx, (_, vals) in enumerate(series):
            v = max(float(vals[idx]) if idx < len(vals) else 0.0, 0.0)
            bh = (v / max_val) * plot_h if max_val > 0 else 0.0
            bx = gx0 + s_idx * (bar_w + 4)
            by = bottom - bh
            col = colors[s_idx % len(colors)]
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{col}" rx="2"/>')
            parts.append(
                f'<text x="{bx + bar_w / 2:.1f}" y="{by - 5:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9" font-weight="bold" fill="{palette["text"]}">{_esc(_fmt_val(v, value_fmt))}</text>'
            )
        cx = left + idx * slot_w + slot_w / 2.0
        parts.append(
            f'<text x="{cx:.1f}" y="{bottom + 16}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(lbl)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_line_chart_svg(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float]]],
    palette: Dict[str, str],
    value_fmt: str = "{:.0f}",
    width: int = 720,
    height: int = 360,
) -> str:
    """Render a multi-series line chart SVG with data markers and value labels."""
    parts = _svg_header(width, height, palette, title, subtitle)
    colors = _series_colors(palette)
    _draw_legend(parts, [s[0] for s in series], colors, palette, 32, 78)

    left, right, top, bottom = 74, width - 36, 96, height - 48
    plot_w = right - left
    plot_h = bottom - top
    all_vals = [float(v) for _, vals in series for v in vals]
    max_val = max(all_vals + [1.0]) * 1.15

    ticks = 4
    for i in range(ticks + 1):
        frac = i / ticks
        gy = bottom - frac * plot_h
        gval = max_val * frac
        parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" stroke="{palette["grid"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(_fmt_val(gval, value_fmt))}</text>'
        )

    n = max(len(labels), 1)
    step_x = plot_w / max(n - 1, 1)
    for idx, lbl in enumerate(labels):
        px = left + (idx * step_x if n > 1 else plot_w / 2.0)
        parts.append(
            f'<text x="{px:.1f}" y="{bottom + 16}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="{palette["muted"]}">{_esc(lbl)}</text>'
        )

    for s_idx, (_, vals) in enumerate(series):
        col = colors[s_idx % len(colors)]
        pts: List[Tuple[float, float, float]] = []
        for idx in range(len(labels)):
            v = float(vals[idx]) if idx < len(vals) else 0.0
            px = left + (idx * step_x if n > 1 else plot_w / 2.0)
            py = bottom - (max(v, 0.0) / max_val) * plot_h
            pts.append((px, py, v))
        if len(pts) >= 2:
            poly = " ".join(f"{px:.1f},{py:.1f}" for px, py, _ in pts)
            parts.append(f'<polyline fill="none" stroke="{col}" stroke-width="2.5" points="{poly}"/>')
        for idx, (px, py, v) in enumerate(pts):
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="{col}" stroke="#FFFFFF" stroke-width="1.5"/>')
            y_off = -9 if s_idx % 2 == 0 else 15
            if idx == 0 or idx == len(pts) - 1 or idx % 2 == 0:
                parts.append(
                    f'<text x="{px:.1f}" y="{py + y_off:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9" font-weight="bold" fill="{col}">{_esc(_fmt_val(v, value_fmt))}</text>'
                )

    parts.append("</svg>")
    return "\n".join(parts)


def render_horizontal_bar_svg(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    values: Sequence[float],
    palette: Dict[str, str],
    value_fmt: str = "{:.0f}",
    legend_label: str = "Metric",
    width: int = 720,
    height: int = 360,
) -> str:
    """Render a horizontal bar chart SVG for ranking/comparison metrics."""
    parts = _svg_header(width, height, palette, title, subtitle)
    _draw_legend(parts, [legend_label], [palette["accent"]], palette, width - 220, 42)

    left, right, top, bottom = 160, width - 64, 84, height - 38
    plot_w = right - left
    plot_h = bottom - top
    max_val = max([float(v) for v in values] + [1.0]) * 1.15

    ticks = 4
    for i in range(ticks + 1):
        frac = i / ticks
        gx = left + frac * plot_w
        gval = max_val * frac
        parts.append(f'<line x1="{gx:.1f}" y1="{top}" x2="{gx:.1f}" y2="{bottom}" stroke="{palette["grid"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="{gx:.1f}" y="{bottom + 16}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9.5" fill="{palette["muted"]}">{_esc(_fmt_val(gval, value_fmt))}</text>'
        )

    n = max(len(labels), 1)
    slot_h = plot_h / n
    bar_h = min(28.0, slot_h * 0.62)
    for idx, (lbl, val) in enumerate(zip(labels, values)):
        v = max(float(val), 0.0)
        bw = (v / max_val) * plot_w if max_val > 0 else 0.0
        by = top + idx * slot_h + (slot_h - bar_h) / 2.0
        col = palette["accent"] if idx == 0 else palette["primary"]
        parts.append(f'<rect x="{left}" y="{by:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" fill="{col}" rx="3"/>')
        parts.append(
            f'<text x="{left - 10}" y="{by + bar_h / 2 + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="10.5" fill="{palette["text"]}">{_esc(lbl)}</text>'
        )
        parts.append(
            f'<text x="{left + bw + 8:.1f}" y="{by + bar_h / 2 + 4:.1f}" text-anchor="start" font-family="Helvetica, Arial, sans-serif" font-size="10" font-weight="bold" fill="{palette["text"]}">{_esc(_fmt_val(v, value_fmt))}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_stacked_bar_svg(
    title: str,
    subtitle: str,
    labels: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float]]],
    palette: Dict[str, str],
    value_fmt: str = "{:.0f}",
    width: int = 720,
    height: int = 360,
) -> str:
    """Render a stacked vertical bar chart SVG."""
    parts = _svg_header(width, height, palette, title, subtitle)
    colors = _series_colors(palette)
    _draw_legend(parts, [s[0] for s in series], colors, palette, 32, 78)

    left, right, top, bottom = 74, width - 32, 96, height - 48
    plot_w = right - left
    plot_h = bottom - top

    totals = [
        sum(max(float(vals[idx]) if idx < len(vals) else 0.0, 0.0) for _, vals in series)
        for idx in range(len(labels))
    ]
    max_val = max(totals + [1.0]) * 1.15

    ticks = 4
    for i in range(ticks + 1):
        frac = i / ticks
        gy = bottom - frac * plot_h
        gval = max_val * frac
        parts.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" stroke="{palette["grid"]}" stroke-width="1"/>')
        parts.append(
            f'<text x="{left - 8}" y="{gy + 4:.1f}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(_fmt_val(gval, value_fmt))}</text>'
        )

    n = max(len(labels), 1)
    slot_w = plot_w / n
    bar_w = min(46.0, slot_w * 0.56)
    for idx, lbl in enumerate(labels):
        bx = left + idx * slot_w + (slot_w - bar_w) / 2.0
        cur_y = float(bottom)
        for s_idx, (_, vals) in enumerate(series):
            v = max(float(vals[idx]) if idx < len(vals) else 0.0, 0.0)
            bh = (v / max_val) * plot_h if max_val > 0 else 0.0
            cur_y -= bh
            col = colors[s_idx % len(colors)]
            parts.append(f'<rect x="{bx:.1f}" y="{cur_y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{col}"/>')
        parts.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{cur_y - 6:.1f}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="9.5" font-weight="bold" fill="{palette["text"]}">{_esc(_fmt_val(totals[idx], value_fmt))}</text>'
        )
        parts.append(
            f'<text x="{bx + bar_w / 2:.1f}" y="{bottom + 16}" text-anchor="middle" font-family="Helvetica, Arial, sans-serif" font-size="10" fill="{palette["muted"]}">{_esc(lbl)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)
