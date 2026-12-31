"""
ARCH-OFFICE-OS Headless Architectural Floorplan & Title Block Engine (v2.2.0)
Generates R2018 CAD floorplans in Meters ($INSUNITS=6) with standard office layers,
double-line walls, architectural doors/windows, overall & room dimensions, room tags,
optional site plot (garden zones + swimming pool), optional preliminary architectural
structural column grid (S-COLS with architectural-only disclaimer), multi-floor villa
support (one DXF + 200 DPI PNG per floor), A3 architectural title block + North arrow,
and reusable blank A3 template.

Works 100% standalone using ezdxf + matplotlib (Agg backend) with ZERO desktop CAD installed.

Usage:
  python engines/bridges/floorplan_generator.py <layout.json> [output.dxf]
  python engines/bridges/floorplan_generator.py --export-template
"""
import argparse
import json
import math
import os
import re
import sys
import tempfile
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf.enums import TextEntityAlignment

ROOT = Path(__file__).resolve().parent.parent.parent
BLANK_TITLE_BLOCK_PATH = ROOT / "templates" / "title_blocks" / "A3_arch_office.dxf"

# Standard architectural layers per OFFICE_MANUAL.md
STANDARD_LAYER_SPECS = [
    ("A-WALL", 7, 35),
    ("A-DOOR", 30, 25),
    ("A-WIND", 4, 25),
    ("A-DIMS", 1, 18),
    ("A-TEXT", 2, 18),
    ("A-ANNO", 2, 25),
    ("A-FLR", 9, 18),
    ("S-COLS", 1, 40),
]

# High-contrast plot colors for crisp white-paper 200 DPI PNG preview
PREVIEW_LAYER_COLORS = {
    "A-WALL": "#111827",
    "A-DOOR": "#B45309",
    "A-WIND": "#0284C7",
    "A-DIMS": "#B91C1C",
    "A-TEXT": "#0F172A",
    "A-ANNO": "#1E293B",
    "A-FLR": "#0F766E",
    "S-COLS": "#DC2626",
}

STRUCTURAL_GRID_DISCLAIMER = (
    "PRELIMINARY ARCHITECTURAL COLUMN GRID ONLY (S-COLS) - NOT FOR STRUCTURAL EXECUTION. "
    "REQUIRES LICENSED STRUCTURAL ENGINEER DESIGN."
)

EPS = 1e-6


def _setup_doc() -> ezdxf.document.Drawing:
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6  # Meters
    doc.header["$MEASUREMENT"] = 1  # Metric
    for layer_name, aci_color, lineweight in STANDARD_LAYER_SPECS:
        if layer_name not in doc.layers:
            doc.layers.add(layer_name, color=aci_color, lineweight=lineweight)
    return doc


def _parse_scale_denominator(scale_label: str) -> float:
    m = re.search(r"1\s*:\s*(\d+(?:\.\d+)?)", str(scale_label or "1:50"))
    if m:
        val = float(m.group(1))
        if val > 0:
            return val
    return 50.0


def _merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for a, b in ordered[1:]:
        pa, pb = merged[-1]
        if a <= pb + EPS:
            merged[-1] = (pa, max(pb, b))
        else:
            merged.append((a, b))
    return merged


def _interval_contains(intervals: list[tuple[float, float]], mid: float) -> bool:
    return any(a - EPS <= mid <= b + EPS for a, b in intervals)


def _add_rect_lines(msp, x0: float, y0: float, x1: float, y1: float, layer: str, lineweight: int = 25) -> None:
    attrs = {"layer": layer, "lineweight": lineweight}
    msp.add_line((x0, y0), (x1, y0), dxfattribs=attrs)
    msp.add_line((x1, y0), (x1, y1), dxfattribs=attrs)
    msp.add_line((x1, y1), (x0, y1), dxfattribs=attrs)
    msp.add_line((x0, y1), (x0, y0), dxfattribs=attrs)


def _add_centered_text(
    msp,
    text: str,
    x: float,
    y: float,
    height: float,
    layer: str,
    rotation: float = 0.0,
    align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
) -> None:
    t = msp.add_text(
        text,
        dxfattribs={
            "layer": layer,
            "height": height,
            "rotation": rotation,
        },
    )
    t.set_placement((x, y), align=align)


def _draw_arch_dim_h(
    msp,
    x1: float,
    x2: float,
    y_ref: float,
    y_dim: float,
    label: str | None = None,
    text_h: float = 0.20,
) -> None:
    if abs(x2 - x1) < EPS:
        return
    if x1 > x2:
        x1, x2 = x2, x1
    attrs = {"layer": "A-DIMS", "lineweight": 15}
    tick = text_h * 0.55
    ext_over = text_h * 0.65
    gap = 0.08
    sgn = 1.0 if y_dim >= y_ref else -1.0

    # Extension lines
    msp.add_line((x1, y_ref + sgn * gap), (x1, y_dim + sgn * ext_over), dxfattribs=attrs)
    msp.add_line((x2, y_ref + sgn * gap), (x2, y_dim + sgn * ext_over), dxfattribs=attrs)
    # Dimension line
    msp.add_line((x1 - tick * 0.6, y_dim), (x2 + tick * 0.6, y_dim), dxfattribs=attrs)
    # 45-degree architectural ticks
    msp.add_line((x1 - tick, y_dim - tick), (x1 + tick, y_dim + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 30})
    msp.add_line((x2 - tick, y_dim - tick), (x2 + tick, y_dim + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 30})

    text_val = label if label is not None else f"{(x2 - x1):.2f} m"
    txt_y = y_dim + (text_h * 0.85 if sgn > 0 else -text_h * 0.95)
    _add_centered_text(msp, text_val, (x1 + x2) / 2.0, txt_y, text_h, "A-DIMS")


def _draw_arch_dim_v(
    msp,
    y1: float,
    y2: float,
    x_ref: float,
    x_dim: float,
    label: str | None = None,
    text_h: float = 0.20,
) -> None:
    if abs(y2 - y1) < EPS:
        return
    if y1 > y2:
        y1, y2 = y2, y1
    attrs = {"layer": "A-DIMS", "lineweight": 15}
    tick = text_h * 0.55
    ext_over = text_h * 0.65
    gap = 0.08
    sgn = 1.0 if x_dim >= x_ref else -1.0

    # Extension lines
    msp.add_line((x_ref + sgn * gap, y1), (x_dim + sgn * ext_over, y1), dxfattribs=attrs)
    msp.add_line((x_ref + sgn * gap, y2), (x_dim + sgn * ext_over, y2), dxfattribs=attrs)
    # Dimension line
    msp.add_line((x_dim, y1 - tick * 0.6), (x_dim, y2 + tick * 0.6), dxfattribs=attrs)
    # 45-degree architectural ticks
    msp.add_line((x_dim - tick, y1 - tick), (x_dim + tick, y1 + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 30})
    msp.add_line((x_dim - tick, y2 - tick), (x_dim + tick, y2 + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 30})

    text_val = label if label is not None else f"{(y2 - y1):.2f} m"
    txt_x = x_dim + (text_h * 0.95 if sgn > 0 else -text_h * 0.95)
    _add_centered_text(msp, text_val, txt_x, (y1 + y2) / 2.0, text_h, "A-DIMS", rotation=90.0)


def _draw_north_arrow(msp, cx: float, cy: float, radius: float) -> None:
    attrs_thin = {"layer": "A-ANNO", "lineweight": 18}
    attrs_bold = {"layer": "A-ANNO", "lineweight": 35}

    msp.add_circle((cx, cy), radius, dxfattribs=attrs_thin)
    msp.add_circle((cx, cy), radius * 0.88, dxfattribs=attrs_thin)

    # Cardinal ticks (E, W, S)
    msp.add_line((cx - radius * 1.15, cy), (cx - radius * 0.72, cy), dxfattribs=attrs_thin)
    msp.add_line((cx + radius * 0.72, cy), (cx + radius * 1.15, cy), dxfattribs=attrs_thin)
    msp.add_line((cx, cy - radius * 1.15), (cx, cy - radius * 0.72), dxfattribs=attrs_thin)

    # Main arrow diamond: North tip, East/West wings, South tail
    tip_n = (cx, cy + radius * 0.95)
    tail_s = (cx, cy - radius * 0.82)
    wing_w = (cx - radius * 0.34, cy - radius * 0.18)
    wing_e = (cx + radius * 0.34, cy - radius * 0.18)
    center = (cx, cy)

    # Arrow outline
    msp.add_line(tip_n, wing_w, dxfattribs=attrs_bold)
    msp.add_line(wing_w, center, dxfattribs=attrs_bold)
    msp.add_line(center, wing_e, dxfattribs=attrs_bold)
    msp.add_line(wing_e, tip_n, dxfattribs=attrs_bold)
    msp.add_line(tip_n, tail_s, dxfattribs=attrs_thin)

    # Hatch shading on left (West) half of North pointer for crisp architectural graphic
    steps = 7
    for i in range(1, steps):
        t = i / steps
        px = cx - radius * 0.34 * t
        py_top = (cy + radius * 0.95) * (1.0 - t) + (cy - radius * 0.18) * t
        py_bot = cy * (1.0 - t) + (cy - radius * 0.18) * t
        msp.add_line((px, py_bot), (px, py_top), dxfattribs=attrs_thin)

    _add_centered_text(msp, "N", cx, cy + radius * 1.32, radius * 0.45, "A-ANNO")


def draw_a3_title_block(
    msp,
    sheet_x0: float,
    sheet_y0: float,
    sheet_w: float,
    sheet_h: float,
    project_title: str,
    drawing_number: str,
    scale_label: str,
    date_str: str,
    drawing_title: str = "ARCHITECTURAL FLOOR PLAN",
    total_area_m2: float | None = None,
) -> dict[str, float]:
    """
    Draw standardized A3 landscape architectural border, right-side project metadata box,
    and North arrow strictly on layer A-ANNO. Returns drawing viewport bounds.
    """
    margin = sheet_h * 0.025
    ix0 = sheet_x0 + margin
    iy0 = sheet_y0 + margin
    ix1 = sheet_x0 + sheet_w - margin
    iy1 = sheet_y0 + sheet_h - margin

    inner_w = ix1 - ix0
    inner_h = iy1 - iy0
    tb_w = inner_w * 0.205
    tb_x0 = ix1 - tb_w

    # Outer paper boundary & inner neatline frame
    _add_rect_lines(msp, sheet_x0, sheet_y0, sheet_x0 + sheet_w, sheet_y0 + sheet_h, "A-ANNO", lineweight=18)
    _add_rect_lines(msp, ix0, iy0, ix1, iy1, "A-ANNO", lineweight=40)

    # Vertical divider separating drawing area from title block strip
    msp.add_line((tb_x0, iy0), (tb_x0, iy1), dxfattribs={"layer": "A-ANNO", "lineweight": 35})

    # Title block band heights (fractions summing to 1.0 from top iy1 down to iy0)
    bands = [
        ("studio", 0.13),
        ("north", 0.19),
        ("project", 0.20),
        ("drawing", 0.14),
        ("scale_units", 0.10),
        ("date_rev", 0.10),
        ("dwg_no", 0.14),
    ]

    tb_cx = tb_x0 + tb_w * 0.5
    pad_x = tb_w * 0.07
    usable_w = tb_w - 2.0 * pad_x
    h_label = min(inner_h * 0.0125, usable_w * 0.048)
    h_val = min(inner_h * 0.0195, usable_w * 0.072)
    h_big = min(inner_h * 0.028, usable_w * 0.105)

    def _fit_h(text: str, target_h: float, width_ratio: float = 0.72) -> float:
        n = max(len(text), 1)
        return min(target_h, (usable_w * 0.94) / (n * width_ratio))

    cur_top = iy1
    for name, frac in bands:
        band_h = inner_h * frac
        cur_bot = cur_top - band_h
        if cur_bot > iy0 + EPS:
            msp.add_line((tb_x0, cur_bot), (ix1, cur_bot), dxfattribs={"layer": "A-ANNO", "lineweight": 25})

        if name == "studio":
            # Double accent underline inside studio header
            msp.add_line((tb_x0 + pad_x, cur_bot + band_h * 0.16), (ix1 - pad_x, cur_bot + band_h * 0.16), dxfattribs={"layer": "A-ANNO", "lineweight": 30})
            _add_centered_text(msp, "ARCH-OFFICE-OS", tb_cx, cur_bot + band_h * 0.64, _fit_h("ARCH-OFFICE-OS", h_big * 0.92), "A-ANNO")
            _add_centered_text(msp, "ARCHITECTURAL & BIM STUDIO", tb_cx, cur_bot + band_h * 0.34, _fit_h("ARCHITECTURAL & BIM STUDIO", h_label * 0.95), "A-ANNO")

        elif name == "north":
            r = min(tb_w * 0.22, band_h * 0.29)
            _draw_north_arrow(msp, tb_cx, cur_bot + band_h * 0.48, r)
            _add_centered_text(msp, "TRUE NORTH", tb_cx, cur_bot + band_h * 0.09, h_label * 0.85, "A-ANNO")

        elif name == "project":
            _add_centered_text(msp, "PROJECT TITLE", tb_x0 + pad_x, cur_top - band_h * 0.16, h_label, "A-ANNO", align=TextEntityAlignment.MIDDLE_LEFT)
            wrapped = textwrap.wrap(project_title or "[PROJECT TITLE]", width=22)[:3]
            line_h = min(h_val * 0.86, min(_fit_h(line, h_val * 0.86) for line in wrapped))
            line_step = line_h * 1.55
            start_y = cur_bot + band_h * 0.42 + (len(wrapped) - 1) * line_step * 0.5
            for idx, line in enumerate(wrapped):
                _add_centered_text(msp, line, tb_cx, start_y - idx * line_step, line_h, "A-ANNO")

        elif name == "drawing":
            _add_centered_text(msp, "SHEET CONTENT", tb_x0 + pad_x, cur_top - band_h * 0.18, h_label, "A-ANNO", align=TextEntityAlignment.MIDDLE_LEFT)
            dw_lines = textwrap.wrap(drawing_title, width=18)[:2]
            dw_h = min(h_val * 0.85, min(_fit_h(dl, h_val * 0.85) for dl in dw_lines))
            if len(dw_lines) == 2:
                _add_centered_text(msp, dw_lines[0], tb_cx, cur_bot + band_h * 0.60, dw_h, "A-ANNO")
                _add_centered_text(msp, dw_lines[1], tb_cx, cur_bot + band_h * 0.40, dw_h, "A-ANNO")
            else:
                _add_centered_text(msp, dw_lines[0], tb_cx, cur_bot + band_h * 0.52, dw_h, "A-ANNO")
            if total_area_m2 is not None:
                area_txt = f"NET AREA: {total_area_m2:.2f} m2"
                _add_centered_text(msp, area_txt, tb_cx, cur_bot + band_h * 0.17, _fit_h(area_txt, h_label * 1.0), "A-ANNO")

        elif name == "scale_units":
            mid_x = tb_x0 + tb_w * 0.5
            half_w = tb_w * 0.44
            msp.add_line((mid_x, cur_bot), (mid_x, cur_top), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
            _add_centered_text(msp, "SCALE", tb_x0 + tb_w * 0.25, cur_top - band_h * 0.25, h_label, "A-ANNO")
            _add_centered_text(msp, scale_label, tb_x0 + tb_w * 0.25, cur_bot + band_h * 0.34, min(h_val, half_w / max(len(scale_label) * 0.72, 1.0)), "A-ANNO")
            _add_centered_text(msp, "UNITS", tb_x0 + tb_w * 0.75, cur_top - band_h * 0.25, h_label, "A-ANNO")
            _add_centered_text(msp, "METERS", tb_x0 + tb_w * 0.75, cur_bot + band_h * 0.34, min(h_val * 0.85, half_w / (6 * 0.72)), "A-ANNO")

        elif name == "date_rev":
            mid_x = tb_x0 + tb_w * 0.5
            half_w = tb_w * 0.44
            msp.add_line((mid_x, cur_bot), (mid_x, cur_top), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
            _add_centered_text(msp, "DATE", tb_x0 + tb_w * 0.25, cur_top - band_h * 0.25, h_label, "A-ANNO")
            _add_centered_text(msp, date_str, tb_x0 + tb_w * 0.25, cur_bot + band_h * 0.34, min(h_val * 0.75, half_w / max(len(date_str) * 0.72, 1.0)), "A-ANNO")
            _add_centered_text(msp, "REV", tb_x0 + tb_w * 0.75, cur_top - band_h * 0.25, h_label, "A-ANNO")
            _add_centered_text(msp, "00", tb_x0 + tb_w * 0.75, cur_bot + band_h * 0.34, h_val, "A-ANNO")

        elif name == "dwg_no":
            _add_centered_text(msp, "DRAWING NO.", tb_x0 + pad_x, cur_top - band_h * 0.20, h_label, "A-ANNO", align=TextEntityAlignment.MIDDLE_LEFT)
            _add_centered_text(msp, drawing_number, tb_cx, cur_bot + band_h * 0.40, _fit_h(drawing_number, h_big * 1.25), "A-ANNO")

        cur_top = cur_bot

    return {
        "vp_x0": ix0,
        "vp_y0": iy0,
        "vp_x1": tb_x0,
        "vp_y1": iy1,
        "sheet_x0": sheet_x0,
        "sheet_y0": sheet_y0,
        "sheet_x1": sheet_x0 + sheet_w,
        "sheet_y1": sheet_y0 + sheet_h,
    }


def export_blank_title_block(out_path: Path = BLANK_TITLE_BLOCK_PATH) -> Path:
    """Export standardized blank A3 architectural title block template (1:50 in Meters)."""
    doc = _setup_doc()
    msp = doc.modelspace()
    # A3 landscape (420mm x 297mm) at 1:50 -> 21.0m x 14.85m
    draw_a3_title_block(
        msp,
        sheet_x0=0.0,
        sheet_y0=0.0,
        sheet_w=21.0,
        sheet_h=14.85,
        project_title="[PROJECT TITLE]",
        drawing_number="A-101",
        scale_label="1:50",
        date_str="YYYY-MM-DD",
        drawing_title="[DRAWING TITLE]",
        total_area_m2=None,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_path))
    return out_path


def _draw_door_symbol(
    msp,
    wall: str,
    pos_start: float,
    width: float,
    wall_coord: float,
    lo: float,
    hi: float,
) -> None:
    """Draw architectural door symbol (leaf + 90-deg swing arc) strictly on A-DOOR."""
    attrs_leaf = {"layer": "A-DOOR", "lineweight": 25}
    attrs_arc = {"layer": "A-DOOR", "lineweight": 15}
    wall_u = wall.upper()

    if wall_u == "S":
        # Room is above wall -> hinge on inner face y = hi, swing inward (+y)
        hx, hy = pos_start, hi
        msp.add_line((hx, hy), (hx, hy + width), dxfattribs=attrs_leaf)
        msp.add_arc((hx, hy), radius=width, start_angle=0.0, end_angle=90.0, dxfattribs=attrs_arc)
    elif wall_u == "N":
        # Room is below wall -> hinge on inner face y = lo, swing inward (-y)
        hx, hy = pos_start, lo
        msp.add_line((hx, hy), (hx, hy - width), dxfattribs=attrs_leaf)
        msp.add_arc((hx, hy), radius=width, start_angle=270.0, end_angle=360.0, dxfattribs=attrs_arc)
    elif wall_u == "W":
        # Room is to right of wall -> hinge on inner face x = hi, swing inward (+x)
        hx, hy = hi, pos_start
        msp.add_line((hx, hy), (hx + width, hy), dxfattribs=attrs_leaf)
        msp.add_arc((hx, hy), radius=width, start_angle=0.0, end_angle=90.0, dxfattribs=attrs_arc)
    elif wall_u == "E":
        # Room is to left of wall -> hinge on inner face x = lo, swing inward (-x)
        hx, hy = lo, pos_start
        msp.add_line((hx, hy), (hx - width, hy), dxfattribs=attrs_leaf)
        msp.add_arc((hx, hy), radius=width, start_angle=90.0, end_angle=180.0, dxfattribs=attrs_arc)


def _draw_window_symbol(
    msp,
    orientation: str,
    pos_start: float,
    pos_end: float,
    lo: float,
    hi: float,
) -> None:
    """Draw architectural double-line window glazing + sill lines strictly on A-WIND."""
    attrs_sill = {"layer": "A-WIND", "lineweight": 15}
    attrs_glass = {"layer": "A-WIND", "lineweight": 25}
    mid = 0.5 * (lo + hi)
    gap = min(0.035, (hi - lo) * 0.20)
    g1, g2 = mid - gap, mid + gap

    if orientation == "H":
        # Outer & inner sill lines
        msp.add_line((pos_start, lo), (pos_end, lo), dxfattribs=attrs_sill)
        msp.add_line((pos_start, hi), (pos_end, hi), dxfattribs=attrs_sill)
        # Double glazing lines
        msp.add_line((pos_start, g1), (pos_end, g1), dxfattribs=attrs_glass)
        msp.add_line((pos_start, g2), (pos_end, g2), dxfattribs=attrs_glass)
        # Frame jambs
        msp.add_line((pos_start, lo), (pos_start, hi), dxfattribs=attrs_sill)
        msp.add_line((pos_end, lo), (pos_end, hi), dxfattribs=attrs_sill)
    else:
        msp.add_line((lo, pos_start), (lo, pos_end), dxfattribs=attrs_sill)
        msp.add_line((hi, pos_start), (hi, pos_end), dxfattribs=attrs_sill)
        msp.add_line((g1, pos_start), (g1, pos_end), dxfattribs=attrs_glass)
        msp.add_line((g2, pos_start), (g2, pos_end), dxfattribs=attrs_glass)
        msp.add_line((lo, pos_start), (hi, pos_start), dxfattribs=attrs_sill)
        msp.add_line((lo, pos_end), (hi, pos_end), dxfattribs=attrs_sill)


def render_dxf_preview(
    doc: ezdxf.document.Drawing,
    preview_path: Path,
    bounds: dict[str, float],
    dpi: int = 200,
) -> Path:
    """Render DXF modelspace headlessly to a crisp 200 DPI PNG using matplotlib Agg."""
    mpl_cache = Path(tempfile.gettempdir()) / "arch_office_mpl_cache"
    mpl_cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(mpl_cache))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    sheet_w = bounds["sheet_x1"] - bounds["sheet_x0"]
    sheet_h = bounds["sheet_y1"] - bounds["sheet_y0"]
    aspect = sheet_w / max(sheet_h, 1.0)
    fig_h = 8.27  # A3-proportioned landscape figure (~2338 x 1654 px at 200 DPI)
    fig_w = fig_h * aspect

    fig = plt.figure(figsize=(fig_w, fig_h), dpi=dpi, facecolor="#FFFFFF")
    ax = fig.add_axes([0.01, 0.01, 0.98, 0.98], facecolor="#FFFFFF")

    ctx = RenderContext(doc)
    # Apply crisp print-ready colors per office layer (RenderContext keys are lowercase)
    for k, lprop in ctx.layers.items():
        hex_c = PREVIEW_LAYER_COLORS.get(k.upper())
        if hex_c:
            lprop.color = hex_c

    cfg = Configuration.defaults().with_changes(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
        min_lineweight=0.18,
        lineweight_scaling=1.6,
    )
    out = MatplotlibBackend(ax)
    frontend = Frontend(ctx, out, config=cfg)

    def _apply_plot_palette(entity, properties) -> None:
        lname = str(entity.dxf.layer).upper()
        if lname == "A-WALL" and entity.dxftype() == "LWPOLYLINE":
            properties.color = "#CBD5E1"
            return
        hex_c = PREVIEW_LAYER_COLORS.get(lname)
        if hex_c:
            properties.color = hex_c

    frontend.push_property_override_function(_apply_plot_palette)
    frontend.draw_layout(doc.modelspace(), finalize=True)

    pad_x = sheet_w * 0.015
    pad_y = sheet_h * 0.015
    ax.set_xlim(bounds["sheet_x0"] - pad_x, bounds["sheet_x1"] + pad_x)
    ax.set_ylim(bounds["sheet_y0"] - pad_y, bounds["sheet_y1"] + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")

    # Restore exact target figure size in case ezdxf finalize() rescaled it
    fig.set_size_inches(fig_w, fig_h)

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(preview_path), dpi=dpi, facecolor="#FFFFFF")
    plt.close(fig)
    return preview_path


def _draw_stair_symbol(msp, room: dict[str, Any]) -> None:
    """Draw schematic architectural stair treads and UP arrow inside stair halls on A-FLR/A-ANNO."""
    x, y, w, h = float(room["x"]), float(room["y"]), float(room["w"]), float(room["h"])
    if w < 1.8 or h < 2.2:
        return
    attrs = {"layer": "A-FLR", "lineweight": 15}
    pad = 0.14
    sx0, sy0 = x + pad, y + pad
    sx1, sy1 = x + w - pad, y + h - pad
    sw = sx1 - sx0
    sh = sy1 - sy0
    landing_d = min(1.15, sh * 0.28)
    flight_y0 = sy0 + landing_d * 0.55
    flight_y1 = sy1 - landing_d
    if flight_y1 - flight_y0 < 1.0:
        return

    mid_x = sx0 + sw * 0.5
    gap = 0.08
    # Central stair well divider
    msp.add_line((mid_x - gap * 0.5, flight_y0), (mid_x - gap * 0.5, flight_y1), dxfattribs=attrs)
    msp.add_line((mid_x + gap * 0.5, flight_y0), (mid_x + gap * 0.5, flight_y1), dxfattribs=attrs)
    # Landing edge
    msp.add_line((sx0, flight_y1), (sx1, flight_y1), dxfattribs=attrs)

    n_treads = max(5, min(11, int((flight_y1 - flight_y0) / 0.28)))
    step_y = (flight_y1 - flight_y0) / n_treads
    for i in range(n_treads + 1):
        ty = flight_y0 + i * step_y
        msp.add_line((sx0, ty), (mid_x - gap * 0.5, ty), dxfattribs=attrs)
        msp.add_line((mid_x + gap * 0.5, ty), (sx1, ty), dxfattribs=attrs)

    # Direction arrow (UP on left flight)
    ax = sx0 + (sw * 0.25)
    msp.add_line((ax, flight_y0 + 0.15), (ax, flight_y1 - 0.15), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
    msp.add_line((ax, flight_y1 - 0.15), (ax - 0.14, flight_y1 - 0.35), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
    msp.add_line((ax, flight_y1 - 0.15), (ax + 0.14, flight_y1 - 0.35), dxfattribs={"layer": "A-ANNO", "lineweight": 18})


def _draw_site_plot(msp, site_plot: dict[str, Any]) -> tuple[float, float, float, float]:
    """Draw site boundary, garden zones, and optional swimming pool on standard A-ANNO / A-FLR / A-TEXT layers."""
    sx = float(site_plot.get("x", 0.0))
    sy = float(site_plot.get("y", 0.0))
    sw = float(site_plot["w"])
    sh = float(site_plot["h"])
    sx1, sy1 = sx + sw, sy + sh

    # Outer property boundary wall (double line)
    _add_rect_lines(msp, sx, sy, sx1, sy1, "A-ANNO", lineweight=40)
    _add_rect_lines(msp, sx + 0.20, sy + 0.20, sx1 - 0.20, sy1 - 0.20, "A-FLR", lineweight=15)
    _add_centered_text(
        msp,
        f"SITE PLOT BOUNDARY ({sw:.1f}m x {sh:.1f}m = {sw * sh:.0f} m2)",
        sx + sw * 0.5,
        sy1 + 0.32,
        0.22,
        "A-ANNO",
    )

    # Garden zones
    for gz in site_plot.get("garden_zones", []):
        gx = float(gz.get("x", sx))
        gy = float(gz.get("y", sy))
        gw = float(gz.get("w", 0.0))
        gh = float(gz.get("h", 0.0))
        if gw <= 0.2 or gh <= 0.2:
            continue
        _add_rect_lines(msp, gx, gy, gx + gw, gy + gh, "A-FLR", lineweight=15)
        # Subtle landscape hatch ticks along edges
        step = 1.2
        nx = max(1, int(gw / step))
        for i in range(1, nx):
            tx = gx + i * (gw / nx)
            msp.add_line((tx - 0.12, gy + 0.25), (tx + 0.12, gy + 0.45), dxfattribs={"layer": "A-FLR", "lineweight": 9})
        gname = str(gz.get("name", "GARDEN")).upper()
        _add_centered_text(msp, gname, gx + gw * 0.5, gy + gh * 0.5, min(0.20, max(0.12, min(gw, gh) * 0.10)), "A-TEXT")

    # Optional swimming pool
    pool = site_plot.get("pool")
    if isinstance(pool, dict) and float(pool.get("w", 0)) > 0.5 and float(pool.get("h", 0)) > 0.5:
        px, py = float(pool["x"]), float(pool["y"])
        pw, ph = float(pool["w"]), float(pool["h"])
        # Coping border + inner pool basin
        _add_rect_lines(msp, px, py, px + pw, py + ph, "A-FLR", lineweight=30)
        _add_rect_lines(msp, px + 0.22, py + 0.22, px + pw - 0.22, py + ph - 0.22, "A-WIND", lineweight=18)
        # Subtle water ripple lines
        n_lines = max(3, int(ph / 0.85))
        for i in range(1, n_lines):
            wy = py + i * (ph / n_lines)
            msp.add_line(
                (px + 0.35, wy),
                (px + pw - 0.35, wy),
                dxfattribs={"layer": "A-WIND", "lineweight": 9},
            )
        _add_centered_text(msp, "SWIMMING POOL", px + pw * 0.5, py + ph * 0.5 + 0.20, 0.20, "A-TEXT")
        _add_centered_text(msp, f"{pw:.1f} x {ph:.1f} m", px + pw * 0.5, py + ph * 0.5 - 0.18, 0.16, "A-DIMS")

    # Overall site dimensions
    _draw_arch_dim_h(msp, sx, sx1, sy, sy - 0.95, f"PLOT {sw:.2f} m", text_h=0.22)
    _draw_arch_dim_v(msp, sy, sy1, sx, sx - 0.95, f"PLOT {sh:.2f} m", text_h=0.22)

    return sx, sy, sx1, sy1


def _draw_structural_grid(
    msp,
    structural_grid: dict[str, Any],
    bldg_bounds: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """
    Draw preliminary architectural column grid axes, bubbles, and column markers strictly on S-COLS.
    NOT for structural execution — architectural coordination reference only.
    """
    min_x, min_y, max_x, max_y = bldg_bounds
    x_axes = [float(v) for v in structural_grid.get("x_axes", [])]
    y_axes = [float(v) for v in structural_grid.get("y_axes", [])]
    x_labels = list(structural_grid.get("x_labels") or [chr(65 + i) for i in range(len(x_axes))])
    y_labels = list(structural_grid.get("y_labels") or [str(i + 1) for i in range(len(y_axes))])
    col_sz = float(structural_grid.get("column_size_m", 0.35))
    half = col_sz * 0.5

    ext_pad = 1.05
    bub_r = 0.28
    axis_attrs = {"layer": "S-COLS", "lineweight": 13}
    col_attrs = {"layer": "S-COLS", "lineweight": 40}

    gx0 = min(min_x, min(x_axes)) - ext_pad if x_axes else min_x
    gx1 = max(max_x, max(x_axes)) + ext_pad if x_axes else max_x
    gy0 = min(min_y, min(y_axes)) - ext_pad if y_axes else min_y
    gy1 = max(max_y, max(y_axes)) + ext_pad if y_axes else max_y

    # Vertical grid axes (labeled along North/top)
    for idx, xv in enumerate(x_axes):
        msp.add_line((xv, gy0), (xv, gy1), dxfattribs=axis_attrs)
        by = gy1 + bub_r
        msp.add_circle((xv, by), bub_r, dxfattribs={"layer": "S-COLS", "lineweight": 20})
        lbl = str(x_labels[idx]) if idx < len(x_labels) else f"X{idx + 1}"
        _add_centered_text(msp, lbl, xv, by, 0.20, "S-COLS")

    # Horizontal grid axes (labeled along East/right to stay clear of West dims)
    for idx, yv in enumerate(y_axes):
        msp.add_line((gx0, yv), (gx1, yv), dxfattribs=axis_attrs)
        bx = gx1 + bub_r
        msp.add_circle((bx, yv), bub_r, dxfattribs={"layer": "S-COLS", "lineweight": 20})
        lbl = str(y_labels[idx]) if idx < len(y_labels) else f"{idx + 1}"
        _add_centered_text(msp, lbl, bx, yv, 0.20, "S-COLS")

    # Determine column centers
    explicit_cols = structural_grid.get("columns")
    col_points: list[tuple[float, float, float, float]] = []
    if isinstance(explicit_cols, list) and explicit_cols:
        for c in explicit_cols:
            if isinstance(c, dict):
                cx = float(c["x"])
                cy = float(c["y"])
                cw = float(c.get("w", col_sz))
                ch = float(c.get("h", col_sz))
            else:
                cx, cy = float(c[0]), float(c[1])
                cw, ch = col_sz, col_sz
            col_points.append((cx, cy, cw, ch))
    else:
        tol = 0.65
        for xv in x_axes:
            for yv in y_axes:
                if (min_x - tol <= xv <= max_x + tol) and (min_y - tol <= yv <= max_y + tol):
                    col_points.append((xv, yv, col_sz, col_sz))

    # Draw architectural column markers (box + diagonal X cross) on S-COLS
    for cx, cy, cw, ch in col_points:
        hw, hh = cw * 0.5, ch * 0.5
        _add_rect_lines(msp, cx - hw, cy - hh, cx + hw, cy + hh, "S-COLS", lineweight=40)
        msp.add_line((cx - hw, cy - hh), (cx + hw, cy + hh), dxfattribs=col_attrs)
        msp.add_line((cx - hw, cy + hh), (cx + hw, cy - hh), dxfattribs=col_attrs)

    return (
        gx0 - bub_r,
        gy0 - bub_r,
        gx1 + 2.0 * bub_r + 0.2,
        gy1 + 2.0 * bub_r + 0.2,
    )


def _generate_single_floor_dxf(
    rooms: list[dict[str, Any]],
    out_dxf_path: Path,
    project_title: str,
    drawing_number: str,
    scale_label: str,
    ext_t: float,
    int_t: float,
    date_str: str,
    drawing_title: str = "ARCHITECTURAL FLOOR PLAN",
    site_plot: dict[str, Any] | None = None,
    structural_grid: dict[str, Any] | None = None,
    export_template: bool = False,
) -> dict[str, Any]:
    """Build a single floor R2018 DXF + 200 DPI PNG preview."""
    if not rooms:
        raise ValueError("Floor layout must contain at least one room in 'rooms'.")

    doc = _setup_doc()
    msp = doc.modelspace()

    # 1. Gather room footprints, overall bounds, and wall edge intervals
    min_x = min(float(r["x"]) for r in rooms)
    min_y = min(float(r["y"]) for r in rooms)
    max_x = max(float(r["x"]) + float(r["w"]) for r in rooms)
    max_y = max(float(r["y"]) + float(r["h"]) for r in rooms)
    plan_w = max_x - min_x
    plan_h = max_y - min_y
    total_area_m2 = round(sum(float(r["w"]) * float(r["h"]) for r in rooms), 2)

    # Edge registries keyed by rounded coordinate
    h_above: dict[float, list[tuple[float, float]]] = {}  # S edges (room above y)
    h_below: dict[float, list[tuple[float, float]]] = {}  # N edges (room below y)
    v_right: dict[float, list[tuple[float, float]]] = {}  # W edges (room right of x)
    v_left: dict[float, list[tuple[float, float]]] = {}   # E edges (room left of x)

    # Openings registries keyed by rounded wall line coordinate
    h_openings: dict[float, list[dict[str, Any]]] = {}
    v_openings: dict[float, list[dict[str, Any]]] = {}

    for r in rooms:
        x, y, w, h = float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"])
        ys, yn = round(y, 4), round(y + h, 4)
        xw, xe = round(x, 4), round(x + w, 4)

        h_above.setdefault(ys, []).append((x, x + w))
        h_below.setdefault(yn, []).append((x, x + w))
        v_right.setdefault(xw, []).append((y, y + h))
        v_left.setdefault(xe, []).append((y, y + h))

        # Collect doors
        for d in r.get("doors", []):
            wall = str(d.get("wall", "S")).upper()
            off = float(d.get("offset_m", 0.5))
            dw = float(d.get("width_m", 0.9))
            if wall in ("S", "N"):
                s = max(x + 0.05, min(x + off, x + w - dw - 0.05))
                e = min(x + w - 0.05, s + dw)
                if e > s + 0.1:
                    key = ys if wall == "S" else yn
                    h_openings.setdefault(key, []).append({"kind": "door", "wall": wall, "start": s, "end": e})
            elif wall in ("W", "E"):
                s = max(y + 0.05, min(y + off, y + h - dw - 0.05))
                e = min(y + h - 0.05, s + dw)
                if e > s + 0.1:
                    key = xw if wall == "W" else xe
                    v_openings.setdefault(key, []).append({"kind": "door", "wall": wall, "start": s, "end": e})

        # Collect windows
        for win in r.get("windows", []):
            wall = str(win.get("wall", "S")).upper()
            off = float(win.get("offset_m", 0.5))
            ww = float(win.get("width_m", 1.5))
            if wall in ("S", "N"):
                s = max(x + 0.05, min(x + off, x + w - ww - 0.05))
                e = min(x + w - 0.05, s + ww)
                if e > s + 0.1:
                    key = ys if wall == "S" else yn
                    h_openings.setdefault(key, []).append({"kind": "window", "wall": wall, "start": s, "end": e})
            elif wall in ("W", "E"):
                s = max(y + 0.05, min(y + off, y + h - ww - 0.05))
                e = min(y + h - 0.05, s + ww)
                if e > s + 0.1:
                    key = xw if wall == "W" else xe
                    v_openings.setdefault(key, []).append({"kind": "window", "wall": wall, "start": s, "end": e})

    # 2. Draw closed room polylines on A-WALL for exact area auditing & CAD measurement
    for r in rooms:
        x, y, w, h = float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"])
        msp.add_lwpolyline(
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
            close=True,
            dxfattribs={"layer": "A-WALL", "lineweight": 9, "color": 8},
        )

    # Helper to detect vertical/horizontal exterior presence at corners for clean corner mitering
    all_h_ys = sorted(set(h_above.keys()) | set(h_below.keys()))
    all_v_xs = sorted(set(v_right.keys()) | set(v_left.keys()))

    def _has_ext_v_at(x_coord: float, y_coord: float, side: str) -> bool:
        """Check whether an exterior vertical wall on 'W' (extends left) or 'E' (extends right) touches (x_coord, y_coord)."""
        xk = round(x_coord, 4)
        right_iv = _merge_intervals(v_right.get(xk, []))
        left_iv = _merge_intervals(v_left.get(xk, []))
        for dy in (-0.05, 0.05):
            ym = y_coord + dy
            in_r = _interval_contains(right_iv, ym)
            in_l = _interval_contains(left_iv, ym)
            if side == "W" and in_r and not in_l:
                return True
            if side == "E" and in_l and not in_r:
                return True
        return False

    def _has_ext_h_at(x_coord: float, y_coord: float, side: str) -> bool:
        """Check whether an exterior horizontal wall on 'S' (extends down) or 'N' (extends up) touches (x_coord, y_coord)."""
        yk = round(y_coord, 4)
        above_iv = _merge_intervals(h_above.get(yk, []))
        below_iv = _merge_intervals(h_below.get(yk, []))
        for dx in (-0.05, 0.05):
            xm = x_coord + dx
            in_a = _interval_contains(above_iv, xm)
            in_b = _interval_contains(below_iv, xm)
            if side == "S" and in_a and not in_b:
                return True
            if side == "N" and in_b and not in_a:
                return True
        return False

    # 3. Draw Horizontal double-line walls + openings (doors & windows)
    for yk in all_h_ys:
        above_iv = _merge_intervals(h_above.get(yk, []))
        below_iv = _merge_intervals(h_below.get(yk, []))
        ops = h_openings.get(yk, [])
        op_iv = [(op["start"], op["end"]) for op in ops]

        pts_set = set()
        for a, b in above_iv + below_iv + op_iv:
            pts_set.add(round(a, 5))
            pts_set.add(round(b, 5))
        pts = sorted(pts_set)

        # Build raw wall segments
        wall_segs: list[tuple[float, float, float, float, str]] = []
        for a, b in zip(pts[:-1], pts[1:]):
            if b - a < EPS:
                continue
            mid = 0.5 * (a + b)
            in_a = _interval_contains(above_iv, mid)
            in_b = _interval_contains(below_iv, mid)
            if not in_a and not in_b:
                continue
            if _interval_contains(op_iv, mid):
                continue
            if in_a and in_b:
                wall_segs.append((a, b, yk - int_t / 2.0, yk + int_t / 2.0, "INT"))
            elif in_a:
                wall_segs.append((a, b, yk - ext_t, yk, "EXT_S"))
            else:
                wall_segs.append((a, b, yk, yk + ext_t, "EXT_N"))

        # Merge adjacent wall segments of identical thickness & kind
        merged_segs: list[tuple[float, float, float, float, str]] = []
        for seg in wall_segs:
            if merged_segs and abs(merged_segs[-1][1] - seg[0]) < EPS and merged_segs[-1][4] == seg[4]:
                prev = merged_segs[-1]
                merged_segs[-1] = (prev[0], seg[1], prev[2], prev[3], prev[4])
            else:
                merged_segs.append(seg)

        for a, b, y_lo, y_hi, kind in merged_segs:
            lw = 50 if kind.startswith("EXT") else 35
            attrs = {"layer": "A-WALL", "lineweight": lw}
            if kind == "EXT_S":
                a_out = a - ext_t if _has_ext_v_at(a, yk, "W") else a
                b_out = b + ext_t if _has_ext_v_at(b, yk, "E") else b
                msp.add_line((a_out, y_lo), (b_out, y_lo), dxfattribs=attrs)
                msp.add_line((a, y_hi), (b, y_hi), dxfattribs=attrs)
            elif kind == "EXT_N":
                a_out = a - ext_t if _has_ext_v_at(a, yk, "W") else a
                b_out = b + ext_t if _has_ext_v_at(b, yk, "E") else b
                msp.add_line((a, y_lo), (b, y_lo), dxfattribs=attrs)
                msp.add_line((a_out, y_hi), (b_out, y_hi), dxfattribs=attrs)
            else:
                msp.add_line((a, y_lo), (b, y_lo), dxfattribs=attrs)
                msp.add_line((a, y_hi), (b, y_hi), dxfattribs=attrs)

            # Jamb end-caps where wall terminates at an opening
            if _interval_contains(op_iv, a - 0.02):
                msp.add_line((a, y_lo), (a, y_hi), dxfattribs=attrs)
            if _interval_contains(op_iv, b + 0.02):
                msp.add_line((b, y_lo), (b, y_hi), dxfattribs=attrs)

        # Draw door & window symbols along this horizontal wall
        for op in ops:
            mid = 0.5 * (op["start"] + op["end"])
            in_a = _interval_contains(above_iv, mid)
            in_b = _interval_contains(below_iv, mid)
            if in_a and in_b:
                y_lo, y_hi = yk - int_t / 2.0, yk + int_t / 2.0
            elif in_a:
                y_lo, y_hi = yk - ext_t, yk
            else:
                y_lo, y_hi = yk, yk + ext_t

            if op["kind"] == "door":
                _draw_door_symbol(msp, op["wall"], op["start"], op["end"] - op["start"], yk, y_lo, y_hi)
            else:
                _draw_window_symbol(msp, "H", op["start"], op["end"], y_lo, y_hi)

    # 4. Draw Vertical double-line walls + openings (doors & windows)
    for xk in all_v_xs:
        right_iv = _merge_intervals(v_right.get(xk, []))
        left_iv = _merge_intervals(v_left.get(xk, []))
        ops = v_openings.get(xk, [])
        op_iv = [(op["start"], op["end"]) for op in ops]

        pts_set = set()
        for a, b in right_iv + left_iv + op_iv:
            pts_set.add(round(a, 5))
            pts_set.add(round(b, 5))
        pts = sorted(pts_set)

        wall_segs = []
        for a, b in zip(pts[:-1], pts[1:]):
            if b - a < EPS:
                continue
            mid = 0.5 * (a + b)
            in_r = _interval_contains(right_iv, mid)
            in_l = _interval_contains(left_iv, mid)
            if not in_r and not in_l:
                continue
            if _interval_contains(op_iv, mid):
                continue
            if in_r and in_l:
                wall_segs.append((a, b, xk - int_t / 2.0, xk + int_t / 2.0, "INT"))
            elif in_r:
                wall_segs.append((a, b, xk - ext_t, xk, "EXT_W"))
            else:
                wall_segs.append((a, b, xk, xk + ext_t, "EXT_E"))

        merged_segs = []
        for seg in wall_segs:
            if merged_segs and abs(merged_segs[-1][1] - seg[0]) < EPS and merged_segs[-1][4] == seg[4]:
                prev = merged_segs[-1]
                merged_segs[-1] = (prev[0], seg[1], prev[2], prev[3], prev[4])
            else:
                merged_segs.append(seg)

        for a, b, x_lo, x_hi, kind in merged_segs:
            lw = 50 if kind.startswith("EXT") else 35
            attrs = {"layer": "A-WALL", "lineweight": lw}
            if kind == "EXT_W":
                a_out = a - ext_t if _has_ext_h_at(xk, a, "S") else a
                b_out = b + ext_t if _has_ext_h_at(xk, b, "N") else b
                msp.add_line((x_lo, a_out), (x_lo, b_out), dxfattribs=attrs)
                msp.add_line((x_hi, a), (x_hi, b), dxfattribs=attrs)
            elif kind == "EXT_E":
                a_out = a - ext_t if _has_ext_h_at(xk, a, "S") else a
                b_out = b + ext_t if _has_ext_h_at(xk, b, "N") else b
                msp.add_line((x_lo, a), (x_lo, b), dxfattribs=attrs)
                msp.add_line((x_hi, a_out), (x_hi, b_out), dxfattribs=attrs)
            else:
                msp.add_line((x_lo, a), (x_lo, b), dxfattribs=attrs)
                msp.add_line((x_hi, a), (x_hi, b), dxfattribs=attrs)

            if _interval_contains(op_iv, a - 0.02):
                msp.add_line((x_lo, a), (x_hi, a), dxfattribs=attrs)
            if _interval_contains(op_iv, b + 0.02):
                msp.add_line((x_lo, b), (x_hi, b), dxfattribs=attrs)

        for op in ops:
            mid = 0.5 * (op["start"] + op["end"])
            in_r = _interval_contains(right_iv, mid)
            in_l = _interval_contains(left_iv, mid)
            if in_r and in_l:
                x_lo, x_hi = xk - int_t / 2.0, xk + int_t / 2.0
            elif in_r:
                x_lo, x_hi = xk - ext_t, xk
            else:
                x_lo, x_hi = xk, xk + ext_t

            if op["kind"] == "door":
                _draw_door_symbol(msp, op["wall"], op["start"], op["end"] - op["start"], xk, x_lo, x_hi)
            else:
                _draw_window_symbol(msp, "V", op["start"], op["end"], x_lo, x_hi)

    # 5. Centered room names + computed areas (A-TEXT) & interior room dimensions (A-DIMS) + stairs
    for r in rooms:
        x, y, w, h = float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"])
        cx, cy = x + w * 0.5, y + h * 0.5
        area = w * h
        name = str(r.get("name", "Room")).strip()

        if "stair" in name.lower():
            _draw_stair_symbol(msp, r)

        # Fit text gracefully inside compact rooms (bathrooms, corridors, closets)
        max_h_by_w = (w * 0.72) / max(len(name) * 0.68, 5.5)
        max_h_by_h = h * 0.14
        h_name = max(0.11, min(0.24, max_h_by_w, max_h_by_h))
        h_area = max(0.10, h_name * 0.86)
        h_dim = max(0.09, h_name * 0.74)

        # For compact rooms, nudge label slightly away from inward-swinging door arc
        if min(w, h) <= 2.6:
            door_walls = {str(d.get("wall", "")).upper() for d in r.get("doors", [])}
            if "S" in door_walls and "N" not in door_walls:
                cy += h * 0.14
            elif "N" in door_walls and "S" not in door_walls:
                cy -= h * 0.14
            if "W" in door_walls and "E" not in door_walls:
                cx += w * 0.12
            elif "E" in door_walls and "W" not in door_walls:
                cx -= w * 0.12

        if h < 1.65:
            # Compact vertical layout for corridors
            _add_centered_text(msp, f"{name}  ({area:.2f} m2)", cx, cy + h_name * 0.58, h_name, "A-TEXT")
            _add_centered_text(msp, f"{w:.2f} x {h:.2f} m", cx, cy - h_name * 0.72, h_dim, "A-DIMS")
        else:
            step = h_name * 1.48
            _add_centered_text(msp, name, cx, cy + step, h_name, "A-TEXT")
            _add_centered_text(msp, f"{area:.2f} m2", cx, cy, h_area, "A-TEXT")
            _add_centered_text(msp, f"{w:.2f} x {h:.2f} m", cx, cy - step, h_dim, "A-DIMS")

    # 6. Clean exterior overall & room-bay chain dimensions on A-DIMS
    dim_h = max(0.16, min(0.22, max(plan_w, plan_h) * 0.015))
    off_chain = ext_t + 0.55
    off_total = ext_t + 1.15

    # Overall Width (South) & Depth (West)
    _draw_arch_dim_h(msp, min_x, max_x, min_y - ext_t, min_y - off_total, f"{plan_w:.2f} m", text_h=dim_h)
    _draw_arch_dim_v(msp, min_y, max_y, min_x - ext_t, min_x - off_total, f"{plan_h:.2f} m", text_h=dim_h)

    # South bay chain (rooms touching min_y)
    s_bays = sorted({round(float(r["x"]), 4) for r in rooms if abs(float(r["y"]) - min_y) < 0.05} |
                    {round(float(r["x"]) + float(r["w"]), 4) for r in rooms if abs(float(r["y"]) - min_y) < 0.05})
    for a, b in zip(s_bays[:-1], s_bays[1:]):
        _draw_arch_dim_h(msp, a, b, min_y - ext_t, min_y - off_chain, f"{(b - a):.2f}", text_h=dim_h * 0.88)

    # North bay chain (rooms touching max_y)
    n_bays = sorted({round(float(r["x"]), 4) for r in rooms if abs(float(r["y"]) + float(r["h"]) - max_y) < 0.05} |
                    {round(float(r["x"]) + float(r["w"]), 4) for r in rooms if abs(float(r["y"]) + float(r["h"]) - max_y) < 0.05})
    for a, b in zip(n_bays[:-1], n_bays[1:]):
        _draw_arch_dim_h(msp, a, b, max_y + ext_t, max_y + off_chain, f"{(b - a):.2f}", text_h=dim_h * 0.88)

    # West bay chain (rooms touching min_x)
    w_bays = sorted({round(float(r["y"]), 4) for r in rooms if abs(float(r["x"]) - min_x) < 0.05} |
                    {round(float(r["y"]) + float(r["h"]), 4) for r in rooms if abs(float(r["x"]) - min_x) < 0.05})
    for a, b in zip(w_bays[:-1], w_bays[1:]):
        _draw_arch_dim_v(msp, a, b, min_x - ext_t, min_x - off_chain, f"{(b - a):.2f}", text_h=dim_h * 0.88)

    # East bay chain (rooms touching max_x)
    e_bays = sorted({round(float(r["y"]), 4) for r in rooms if abs(float(r["x"]) + float(r["w"]) - max_x) < 0.05} |
                    {round(float(r["y"]) + float(r["h"]), 4) for r in rooms if abs(float(r["x"]) + float(r["w"]) - max_x) < 0.05})
    for a, b in zip(e_bays[:-1], e_bays[1:]):
        _draw_arch_dim_v(msp, a, b, max_x + ext_t, max_x + off_chain, f"{(b - a):.2f}", text_h=dim_h * 0.88)

    # 6B. Optional Site Plot (garden zones + pool) and Preliminary Structural Grid (S-COLS)
    env_min_x, env_min_y, env_max_x, env_max_y = min_x, min_y, max_x, max_y

    if isinstance(site_plot, dict) and float(site_plot.get("w", 0)) > 0 and float(site_plot.get("h", 0)) > 0:
        sp_x0, sp_y0, sp_x1, sp_y1 = _draw_site_plot(msp, site_plot)
        env_min_x = min(env_min_x, sp_x0)
        env_min_y = min(env_min_y, sp_y0)
        env_max_x = max(env_max_x, sp_x1)
        env_max_y = max(env_max_y, sp_y1)

    has_struct_grid = (
        isinstance(structural_grid, dict)
        and (structural_grid.get("x_axes") or structural_grid.get("y_axes") or structural_grid.get("columns"))
    )
    if has_struct_grid:
        sg_x0, sg_y0, sg_x1, sg_y1 = _draw_structural_grid(msp, structural_grid, (min_x, min_y, max_x, max_y))
        env_min_x = min(env_min_x, sg_x0)
        env_min_y = min(env_min_y, sg_y0)
        env_max_x = max(env_max_x, sg_x1)
        env_max_y = max(env_max_y, sg_y1)

    # 7. Standardized A3 Architectural Title Block & North Arrow on A-ANNO
    scale_denom = _parse_scale_denominator(scale_label)
    env_w = env_max_x - env_min_x
    env_h = env_max_y - env_min_y
    req_vp_w = env_w + 2.0 * off_total + 1.4
    req_vp_h = env_h + 2.0 * off_total + (2.0 if has_struct_grid else 1.2)

    # Base A3 landscape sheet dimensions in model meters at declared scale
    # Viewport occupies ~75.5% of sheet width and 94% of sheet height
    min_scale_w = req_vp_w / (0.420 * 0.755)
    min_scale_h = req_vp_h / (0.297 * 0.94)
    eff_scale = max(scale_denom, min_scale_w, min_scale_h)

    sheet_w = 0.420 * eff_scale
    sheet_h = 0.297 * eff_scale
    margin = sheet_h * 0.025
    inner_w = sheet_w - 2.0 * margin
    vp_w = inner_w * (1.0 - 0.205)

    # Center plan cleanly inside the left drawing viewport
    plan_cx = 0.5 * (env_min_x + env_max_x) - 0.25  # subtle visual centering for left overall dim
    plan_cy = 0.5 * (env_min_y + env_max_y) - 0.20  # subtle visual centering for bottom overall dim
    sheet_x0 = plan_cx - (margin + vp_w * 0.5)
    sheet_y0 = plan_cy - sheet_h * 0.5

    bounds = draw_a3_title_block(
        msp,
        sheet_x0=sheet_x0,
        sheet_y0=sheet_y0,
        sheet_w=sheet_w,
        sheet_h=sheet_h,
        project_title=project_title,
        drawing_number=drawing_number,
        scale_label=scale_label,
        date_str=date_str,
        drawing_title=drawing_title,
        total_area_m2=total_area_m2,
    )

    if has_struct_grid:
        disc_x = 0.5 * (bounds["vp_x0"] + bounds["vp_x1"])
        disc_y = bounds["vp_y0"] + sheet_h * 0.026
        disc_h = min(0.24, (bounds["vp_x1"] - bounds["vp_x0"]) / (len(STRUCTURAL_GRID_DISCLAIMER) * 0.68))
        _add_centered_text(msp, STRUCTURAL_GRID_DISCLAIMER, disc_x, disc_y, max(0.11, disc_h), "S-COLS")

    # Save DXF
    out_dxf_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_dxf_path))

    # Render 200 DPI PNG preview alongside DXF
    preview_path = out_dxf_path.with_name(f"{out_dxf_path.stem}_preview.png")
    render_dxf_preview(doc, preview_path, bounds, dpi=200)

    # Write reusable blank A3 title block ONLY when missing or explicitly requested
    template_path = None
    if export_template or not BLANK_TITLE_BLOCK_PATH.exists():
        template_path = export_blank_title_block(BLANK_TITLE_BLOCK_PATH)

    return {
        "dxf_path": str(out_dxf_path),
        "preview_png": str(preview_path),
        "title_block_template": str(template_path) if template_path else None,
        "rooms_count": len(rooms),
        "total_area_m2": total_area_m2,
        "dxf_version": doc.dxfversion,
        "insunits": doc.header.get("$INSUNITS"),
        "layers_used": sorted({e.dxf.layer for e in msp}),
        "has_structural_grid": bool(has_struct_grid),
        "has_site_plot": bool(isinstance(site_plot, dict) and float(site_plot.get("w", 0)) > 0),
    }


def generate_floorplan(layout_data: dict[str, Any], out_dxf_path: Path, export_template: bool = False) -> dict[str, Any]:
    """
    Build architectural floorplan DXF(s) + 200 DPI PNG preview(s) from layout dictionary.
    Supports BOTH:
      - Legacy single-floor schema: {"rooms": [...], ...}
      - Multi-floor villa schema: {"floors": [{"floor_id": "ground", "label": "...", "elevation_m": 0.0, "height_m": 3.2, "rooms": [...]}, ...], "site_plot": {...}, "structural_grid": {...}}
    """
    project_title = str(layout_data.get("project_title") or out_dxf_path.stem)
    base_drawing_number = str(layout_data.get("drawing_number") or "A-101")
    scale_label = str(layout_data.get("scale_label") or "1:50")
    ext_t = float(layout_data.get("exterior_wall_m", 0.25))
    int_t = float(layout_data.get("interior_wall_m", 0.12))
    date_str = str(layout_data.get("date") or datetime.now().strftime("%Y-%m-%d"))
    site_plot = layout_data.get("site_plot")
    structural_grid = layout_data.get("structural_grid")

    floors = layout_data.get("floors")
    if isinstance(floors, list) and len(floors) > 0:
        out_dir = out_dxf_path if out_dxf_path.suffix.lower() != ".dxf" else out_dxf_path.parent
        prefix = out_dxf_path.stem if out_dxf_path.suffix.lower() == ".dxf" else out_dxf_path.name
        floor_results: list[dict[str, Any]] = []
        total_area_all = 0.0
        total_rooms_all = 0

        for idx, fl in enumerate(floors):
            raw_fid = str(fl.get("floor_id") or f"floor_{idx + 1}").strip().lower()
            floor_id = re.sub(r"[^a-z0-9_-]+", "_", raw_fid).strip("_") or f"floor_{idx + 1}"
            label = str(fl.get("label") or floor_id.replace("_", " ").title())
            elev = float(fl.get("elevation_m", idx * 3.2))
            height = float(fl.get("height_m", 3.0))
            dwg_no = str(fl.get("drawing_number") or f"A-{101 + idx}")
            dwg_title = str(fl.get("drawing_title") or f"{label.upper()} PLAN (EL. {elev:+.2f}m)")
            floor_dxf = out_dir / f"{prefix}_{floor_id}.dxf"

            is_ground = floor_id == "ground" or (idx == 0 and abs(elev) < 0.05)
            fl_site = site_plot if is_ground else None
            fl_grid = fl.get("structural_grid", structural_grid)
            fl_scale = str(fl.get("scale_label") or scale_label)

            res = _generate_single_floor_dxf(
                rooms=fl.get("rooms", []),
                out_dxf_path=floor_dxf,
                project_title=project_title,
                drawing_number=dwg_no,
                scale_label=fl_scale,
                ext_t=float(fl.get("exterior_wall_m", ext_t)),
                int_t=float(fl.get("interior_wall_m", int_t)),
                date_str=date_str,
                drawing_title=dwg_title,
                site_plot=fl_site,
                structural_grid=fl_grid,
                export_template=(export_template and idx == 0),
            )
            res["floor_id"] = floor_id
            res["label"] = label
            res["elevation_m"] = elev
            res["height_m"] = height
            floor_results.append(res)
            total_area_all += float(res["total_area_m2"])
            total_rooms_all += int(res["rooms_count"])

        return {
            "multi_floor": True,
            "floors_count": len(floor_results),
            "rooms_count": total_rooms_all,
            "total_area_m2": round(total_area_all, 2),
            "dxf_version": floor_results[0]["dxf_version"],
            "insunits": floor_results[0]["insunits"],
            "dxf_paths": [r["dxf_path"] for r in floor_results],
            "preview_pngs": [r["preview_png"] for r in floor_results],
            "title_block_template": next((r["title_block_template"] for r in floor_results if r.get("title_block_template")), None),
            "floors": floor_results,
        }

    # Legacy single-floor path (100% backwards compatible)
    return _generate_single_floor_dxf(
        rooms=layout_data.get("rooms", []),
        out_dxf_path=out_dxf_path,
        project_title=project_title,
        drawing_number=base_drawing_number,
        scale_label=scale_label,
        ext_t=ext_t,
        int_t=int_t,
        date_str=date_str,
        drawing_title=str(layout_data.get("drawing_title") or "ARCHITECTURAL FLOOR PLAN"),
        site_plot=site_plot,
        structural_grid=structural_grid,
        export_template=export_template,
    )


def _resolve_default_output(layout_path: Path, is_multi_floor: bool = False) -> Path:
    parts = layout_path.resolve().parts
    if "projects" in parts:
        idx = parts.index("projects")
        if idx + 1 < len(parts):
            proj_root = Path(*parts[: idx + 2])
            stem = proj_root.name if is_multi_floor else layout_path.stem
            return proj_root / "05_working_drawings" / f"{stem}.dxf"
    return layout_path.with_suffix(".dxf")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="ARCH-OFFICE-OS Headless Architectural Floorplan & A3 Title Block DXF Engine"
    )
    parser.add_argument("layout_json", nargs="?", help="Path to JSON floorplan layout file")
    parser.add_argument("output_dxf", nargs="?", help="Optional output .dxf path (or prefix path for multi-floor)")
    parser.add_argument(
        "--export-template",
        action="store_true",
        help="Force export/overwrite blank A3_arch_office.dxf template (standalone or with floorplan)",
    )
    args = parser.parse_args()

    if args.export_template and not args.layout_json:
        tpl = export_blank_title_block(BLANK_TITLE_BLOCK_PATH)
        print(f"OK: Blank A3 title block exported to {tpl}")
        return

    if not args.layout_json:
        parser.print_help()
        sys.exit(1)

    layout_path = Path(args.layout_json).resolve()
    if not layout_path.exists():
        print(f"ERROR: Layout JSON not found: {layout_path}")
        sys.exit(1)

    layout_data = json.loads(layout_path.read_text(encoding="utf-8"))
    is_multi = isinstance(layout_data.get("floors"), list) and len(layout_data["floors"]) > 0
    out_dxf = Path(args.output_dxf).resolve() if args.output_dxf else _resolve_default_output(layout_path, is_multi_floor=is_multi)

    result = generate_floorplan(layout_data, out_dxf, export_template=bool(args.export_template))
    if result.get("multi_floor"):
        for fl in result["floors"]:
            print(f"OK: [{fl['floor_id']}] Floorplan DXF saved to {fl['dxf_path']}")
            print(f"OK: [{fl['floor_id']}] 200 DPI preview PNG saved to {fl['preview_png']}")
        if result["title_block_template"]:
            print(f"OK: Blank A3 title block saved to {result['title_block_template']}")
        print(
            f"INFO: Multi-Floor ({result['floors_count']} floors) | Version={result['dxf_version']} | "
            f"$INSUNITS={result['insunits']} | Total Rooms={result['rooms_count']} ({result['total_area_m2']} m2)"
        )
    else:
        print(f"OK: Floorplan DXF saved to {result['dxf_path']}")
        print(f"OK: 200 DPI preview PNG saved to {result['preview_png']}")
        if result["title_block_template"]:
            print(f"OK: Blank A3 title block saved to {result['title_block_template']}")
        print(
            f"INFO: Version={result['dxf_version']} | $INSUNITS={result['insunits']} | "
            f"Rooms={result['rooms_count']} ({result['total_area_m2']} m2) | Layers={result['layers_used']}"
        )


if __name__ == "__main__":
    main()
