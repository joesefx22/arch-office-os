"""
ARCH-OFFICE-OS Procedural CAD Blocks & Standard Shop Drawing Details Factory

Generates:
  - 37 clean, accurately dimensioned 2D CAD blocks (.dxf, R2018, $INSUNITS=6 Meters)
    organized in vault/blocks_cad/{furniture,kitchen,bathroom,doors_windows,landscape_site}/
  - 10 architectural Shop Drawing Section/Plan Details (.dxf + 150 DPI _preview.png)
    in vault/shop_details/ with layered geometry, material hatches, dimensions, and callouts
  - Synchronizes vault/databases/shop_details_index.json with real generated file paths

Works 100% standalone using ezdxf + matplotlib (Agg headless backend).

Usage:
  python engines/bridges/cad_library_builder.py
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any

# Configure writable matplotlib cache before importing matplotlib
_MPL_CACHE = Path(tempfile.gettempdir()) / "arch_office_mpl_cache"
_MPL_CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(_MPL_CACHE))

import ezdxf
from ezdxf.enums import TextEntityAlignment

ROOT = Path(__file__).resolve().parent.parent.parent
BLOCKS_DIR = ROOT / "vault" / "blocks_cad"
DETAILS_DIR = ROOT / "vault" / "shop_details"
SHOP_INDEX_PATH = ROOT / "vault" / "databases" / "shop_details_index.json"

# Standard architectural CAD layers per OFFICE_MANUAL.md
STANDARD_LAYER_SPECS: list[tuple[str, int, int]] = [
    ("A-WALL", 7, 35),
    ("A-DOOR", 30, 25),
    ("A-WIND", 4, 25),
    ("A-FURN", 8, 20),
    ("A-DIMS", 1, 15),
    ("A-TEXT", 2, 18),
    ("A-CEIL", 6, 25),
    ("A-FLR", 9, 20),
    ("A-ELEC", 5, 20),
    ("A-PLMB", 3, 25),
    ("S-COLS", 1, 35),
    ("A-ANNO", 2, 20),
]

# Crisp architectural print palette for 150 DPI white-paper PNG previews
PREVIEW_LAYER_COLORS: dict[str, str] = {
    "A-WALL": "#1F2937",
    "A-DOOR": "#B45309",
    "A-WIND": "#0284C7",
    "A-FURN": "#475569",
    "A-DIMS": "#B91C1C",
    "A-TEXT": "#0F172A",
    "A-CEIL": "#6D28D9",
    "A-FLR": "#57534E",
    "A-ELEC": "#D97706",
    "A-PLMB": "#0F766E",
    "S-COLS": "#334155",
    "A-ANNO": "#1E293B",
}


# ---------------------------------------------------------------------------
# Core DXF & Geometry Primitives
# ---------------------------------------------------------------------------
def _new_doc() -> ezdxf.document.Drawing:
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 6       # Meters
    doc.header["$MEASUREMENT"] = 1    # Metric
    doc.header["$INSBASE"] = (0.0, 0.0, 0.0)
    doc.header["$LTSCALE"] = 0.05
    for name, color, lw in STANDARD_LAYER_SPECS:
        if name not in doc.layers:
            doc.layers.add(name, color=color, lineweight=lw)
        else:
            layer = doc.layers.get(name)
            layer.color = color
            layer.dxf.lineweight = lw
    if "DASHED" not in doc.linetypes:
        doc.linetypes.add("DASHED", pattern=[0.6, 0.4, -0.2], description="Dashed __ __ __")
    return doc


def _add_rect(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    layer: str,
    lw: int = 20,
    linetype: str = "CONTINUOUS",
    as_lines: bool = False,
) -> None:
    attrs = {"layer": layer, "lineweight": lw, "linetype": linetype}
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if as_lines or layer == "A-WALL":
        for i in range(4):
            msp.add_line(pts[i], pts[(i + 1) % 4], dxfattribs=attrs)
    else:
        msp.add_lwpolyline(pts, close=True, dxfattribs=attrs)


def _add_poly_lines(
    msp,
    pts: list[tuple[float, float]],
    layer: str,
    lw: int = 20,
    closed: bool = True,
    linetype: str = "CONTINUOUS",
) -> None:
    attrs = {"layer": layer, "lineweight": lw, "linetype": linetype}
    if closed and layer != "A-WALL":
        msp.add_lwpolyline(pts, close=True, dxfattribs=attrs)
    else:
        n = len(pts)
        limit = n if closed else n - 1
        for i in range(limit):
            msp.add_line(pts[i], pts[(i + 1) % n], dxfattribs=attrs)


def _add_round_rect(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    layer: str,
    lw: int = 20,
    segments: int = 6,
) -> None:
    r = max(0.0, min(r, w * 0.48, h * 0.48))
    if r <= 1e-5:
        _add_rect(msp, x, y, w, h, layer, lw=lw)
        return
    corners = [
        (x + w - r, y + r, -90.0, 0.0),
        (x + w - r, y + h - r, 0.0, 90.0),
        (x + r, y + h - r, 90.0, 180.0),
        (x + r, y + r, 180.0, 270.0),
    ]
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in corners:
        for i in range(segments + 1):
            ang = math.radians(a0 + (a1 - a0) * (i / segments))
            pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    _add_poly_lines(msp, pts, layer, lw=lw, closed=True)


def _add_text(
    msp,
    text: str,
    x: float,
    y: float,
    height: float,
    layer: str = "A-ANNO",
    rotation: float = 0.0,
    align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
) -> None:
    t = msp.add_text(
        text,
        dxfattribs={"layer": layer, "height": height, "rotation": rotation},
    )
    t.set_placement((x, y), align=align)


def _add_hatch_poly(
    msp,
    pts: list[tuple[float, float]],
    layer: str,
    pattern: str = "ANSI31",
    scale: float = 0.08,
    angle: float = 0.0,
    solid_color: int | None = None,
) -> None:
    hatch = msp.add_hatch(dxfattribs={"layer": layer})
    if solid_color is not None:
        hatch.set_solid_fill(color=solid_color)
    else:
        eff_scale = scale * 0.25 if pattern.upper() != "DOTS" else scale * 0.55
        hatch.set_pattern_fill(pattern, scale=eff_scale, angle=angle)
    hatch.paths.add_polyline_path(pts, is_closed=True)


def _add_hatch_rect(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    layer: str,
    pattern: str = "ANSI31",
    scale: float = 0.08,
    angle: float = 0.0,
    border_lw: int = 25,
    solid_color: int | None = None,
) -> None:
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    _add_hatch_poly(msp, pts, layer=layer, pattern=pattern, scale=scale, angle=angle, solid_color=solid_color)
    if border_lw > 0:
        _add_rect(msp, x, y, w, h, layer, lw=border_lw, as_lines=True)


def _add_insulation_batt(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    layer: str = "A-WALL",
    vertical: bool = True,
    cycles: int = 12,
) -> None:
    """Draw classic architectural zigzag insulation symbol inside a rectangle."""
    pts: list[tuple[float, float]] = []
    if vertical:
        step = h / max(cycles, 2)
        for i in range(cycles + 1):
            px = x + (w * 0.12 if i % 2 == 0 else w * 0.88)
            py = y + i * step
            pts.append((px, py))
    else:
        step = w / max(cycles, 2)
        for i in range(cycles + 1):
            px = x + i * step
            py = y + (h * 0.12 if i % 2 == 0 else h * 0.88)
            pts.append((px, py))
    msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer, "lineweight": 15})


def _add_concrete_aggregates(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    layer: str = "S-COLS",
    density: int = 14,
) -> None:
    """Draw deterministic architectural RC concrete aggregate triangles."""
    cols = max(2, int(round(math.sqrt(density * max(w / max(h, 1e-4), 0.3)))))
    rows = max(2, int(round(density / max(cols, 1))))
    sz = min(w, h) * 0.065
    sz = max(0.004, min(sz, 0.015))
    for r in range(rows):
        for c in range(cols):
            cx = x + w * ((c + 0.35 + 0.3 * ((r * 7 + c * 3) % 2)) / cols)
            cy = y + h * ((r + 0.35 + 0.3 * ((c * 5 + r * 2) % 2)) / rows)
            if x + sz < cx < x + w - sz and y + sz < cy < y + h - sz:
                tri = [
                    (cx, cy + sz * 0.7),
                    (cx - sz * 0.75, cy - sz * 0.5),
                    (cx + sz * 0.75, cy - sz * 0.5),
                ]
                msp.add_lwpolyline(tri, close=True, dxfattribs={"layer": layer, "lineweight": 13})


def _add_break_line(
    msp,
    p1: tuple[float, float],
    p2: tuple[float, float],
    layer: str = "A-ANNO",
    amp: float = 0.014,
) -> None:
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-5:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    mid_x, mid_y = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    z = min(amp * 1.4, length * 0.14)
    pts = [
        (x1, y1),
        (mid_x - ux * z, mid_y - uy * z),
        (mid_x - ux * z * 0.35 + nx * amp, mid_y - uy * z * 0.35 + ny * amp),
        (mid_x + ux * z * 0.35 - nx * amp, mid_y + uy * z * 0.35 - ny * amp),
        (mid_x + ux * z, mid_y + uy * z),
        (x2, y2),
    ]
    msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer, "lineweight": 18})


def _add_dim_h(
    msp,
    x1: float,
    x2: float,
    y_ref: float,
    y_dim: float,
    label: str,
    text_h: float = 0.018,
) -> None:
    if x1 > x2:
        x1, x2 = x2, x1
    attrs = {"layer": "A-DIMS", "lineweight": 15}
    tick = text_h * 0.45
    over = text_h * 0.55
    gap = text_h * 0.35
    sgn = 1.0 if y_dim >= y_ref else -1.0
    msp.add_line((x1, y_ref + sgn * gap), (x1, y_dim + sgn * over), dxfattribs=attrs)
    msp.add_line((x2, y_ref + sgn * gap), (x2, y_dim + sgn * over), dxfattribs=attrs)
    msp.add_line((x1 - tick, y_dim), (x2 + tick, y_dim), dxfattribs=attrs)
    msp.add_line((x1 - tick, y_dim - tick), (x1 + tick, y_dim + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 25})
    msp.add_line((x2 - tick, y_dim - tick), (x2 + tick, y_dim + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 25})
    ty = y_dim + (text_h * 0.85 if sgn > 0 else -text_h * 0.95)
    _add_text(msp, label, 0.5 * (x1 + x2), ty, text_h, "A-DIMS")


def _add_dim_v(
    msp,
    y1: float,
    y2: float,
    x_ref: float,
    x_dim: float,
    label: str,
    text_h: float = 0.018,
) -> None:
    if y1 > y2:
        y1, y2 = y2, y1
    attrs = {"layer": "A-DIMS", "lineweight": 15}
    tick = text_h * 0.45
    over = text_h * 0.55
    gap = text_h * 0.35
    sgn = 1.0 if x_dim >= x_ref else -1.0
    msp.add_line((x_ref + sgn * gap, y1), (x_dim + sgn * over, y1), dxfattribs=attrs)
    msp.add_line((x_ref + sgn * gap, y2), (x_dim + sgn * over, y2), dxfattribs=attrs)
    msp.add_line((x_dim, y1 - tick), (x_dim, y2 + tick), dxfattribs=attrs)
    msp.add_line((x_dim - tick, y1 - tick), (x_dim + tick, y1 + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 25})
    msp.add_line((x_dim - tick, y2 - tick), (x_dim + tick, y2 + tick), dxfattribs={"layer": "A-DIMS", "lineweight": 25})
    tx = x_dim + (text_h * 0.95 if sgn > 0 else -text_h * 0.95)
    _add_text(msp, label, tx, 0.5 * (y1 + y2), text_h, "A-DIMS", rotation=90.0)


def _add_leader(
    msp,
    target: tuple[float, float],
    elbow: tuple[float, float],
    label: str,
    text_h: float = 0.016,
    shelf: float = 0.035,
) -> None:
    """Draw architectural leader with dot anchor, angled pointer, landing shelf, and text."""
    tx, ty = target
    ex, ey = elbow
    go_right = ex >= tx
    end_x = ex + (shelf if go_right else -shelf)
    attrs = {"layer": "A-ANNO", "lineweight": 15}
    msp.add_circle((tx, ty), radius=text_h * 0.28, dxfattribs={"layer": "A-ANNO", "lineweight": 25})
    msp.add_line((tx, ty), (ex, ey), dxfattribs=attrs)
    msp.add_line((ex, ey), (end_x, ey), dxfattribs=attrs)
    align = TextEntityAlignment.MIDDLE_LEFT if go_right else TextEntityAlignment.MIDDLE_RIGHT
    pad = text_h * 0.45 if go_right else -text_h * 0.45
    _add_text(msp, label, end_x + pad, ey, text_h, "A-ANNO", align=align)


def _add_detail_sheet_frame(
    msp,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    code: str,
    title: str,
    scale_str: str,
    spec_note: str,
) -> dict[str, float]:
    """Draw crisp detail border + bottom architectural title banner strictly on A-ANNO."""
    w = x1 - x0
    h = y1 - y0
    banner_h = h * 0.135
    by1 = y0 + banner_h

    # Outer neatline & inner banner divider
    _add_rect(msp, x0, y0, w, h, "A-ANNO", lw=35, as_lines=True)
    msp.add_line((x0, by1), (x1, by1), dxfattribs={"layer": "A-ANNO", "lineweight": 30})

    # Code badge box on left, Scale/Units box on right
    code_w = w * 0.17
    scale_w = w * 0.17
    mid_w = w - code_w - scale_w
    msp.add_line((x0 + code_w, y0), (x0 + code_w, by1), dxfattribs={"layer": "A-ANNO", "lineweight": 25})
    msp.add_line((x1 - scale_w, y0), (x1 - scale_w, by1), dxfattribs={"layer": "A-ANNO", "lineweight": 25})

    h_code = min(banner_h * 0.24, (code_w * 0.80) / max(len(code) * 0.95, 1.0))
    h_title = min(banner_h * 0.22, (mid_w * 0.86) / max(len(title) * 0.98, 1.0))
    h_sub = min(banner_h * 0.125, (mid_w * 0.90) / max(len(spec_note) * 0.92, 1.0))
    h_meta = min(banner_h * 0.155, (scale_w * 0.82) / max(len("UNITS: METERS") * 0.95, 1.0))

    _add_text(msp, code, x0 + code_w * 0.5, y0 + banner_h * 0.62, h_code, "A-ANNO")
    _add_text(msp, "SHOP DETAIL", x0 + code_w * 0.5, y0 + banner_h * 0.25, h_meta * 0.82, "A-ANNO")

    cx_mid = x0 + code_w + mid_w * 0.5
    _add_text(msp, title.upper(), cx_mid, y0 + banner_h * 0.67, h_title, "A-ANNO")
    _add_text(msp, spec_note, cx_mid, y0 + banner_h * 0.28, h_sub, "A-TEXT")

    cx_r = x1 - scale_w * 0.5
    _add_text(msp, f"SCALE {scale_str}", cx_r, y0 + banner_h * 0.72, h_meta, "A-ANNO")
    _add_text(msp, "UNITS: METERS", cx_r, y0 + banner_h * 0.45, h_meta * 0.84, "A-ANNO")
    _add_text(msp, "ARCH-OFFICE-OS", cx_r, y0 + banner_h * 0.20, h_meta * 0.78, "A-ANNO")

    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1}


def render_dxf_preview(
    doc: ezdxf.document.Drawing,
    preview_path: Path,
    bounds: dict[str, float],
    dpi: int = 150,
) -> Path:
    """Headless 150 DPI PNG preview renderer using matplotlib Agg backend."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    w = bounds["x1"] - bounds["x0"]
    h = bounds["y1"] - bounds["y0"]
    aspect = w / max(h, 1e-4)
    fig_h = 6.2
    fig_w = max(7.0, min(11.5, fig_h * aspect))

    fig = plt.figure(figsize=(fig_w, fig_h), dpi=dpi, facecolor="#FFFFFF")
    ax = fig.add_axes([0.02, 0.02, 0.96, 0.96], facecolor="#FFFFFF")

    ctx = RenderContext(doc)
    for k, lprop in ctx.layers.items():
        hex_c = PREVIEW_LAYER_COLORS.get(k.upper())
        if hex_c:
            lprop.color = hex_c

    cfg = Configuration.defaults().with_changes(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
        min_lineweight=0.22,
        lineweight_scaling=1.5,
    )
    out = MatplotlibBackend(ax)
    frontend = Frontend(ctx, out, config=cfg)

    def _override(entity, properties) -> None:
        lname = str(entity.dxf.layer).upper()
        if entity.dxftype() == "HATCH":
            hatch_tint = {
                "S-COLS": "#94A3B8",
                "A-WALL": "#9CA3AF",
                "A-FLR": "#A8A29E",
                "A-CEIL": "#C4B5FD",
                "A-PLMB": "#5EEAD4",
                "A-WIND": "#7DD3FC",
                "A-DOOR": "#F59E0B",
                "A-ELEC": "#FBBF24",
            }.get(lname, "#94A3B8")
            properties.color = hatch_tint
            return
        hex_c = PREVIEW_LAYER_COLORS.get(lname)
        if hex_c:
            properties.color = hex_c

    frontend.push_property_override_function(_override)
    frontend.draw_layout(doc.modelspace(), finalize=True)

    pad_x = w * 0.025
    pad_y = h * 0.025
    ax.set_xlim(bounds["x0"] - pad_x, bounds["x1"] + pad_x)
    ax.set_ylim(bounds["y0"] - pad_y, bounds["y1"] + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")
    fig.set_size_inches(fig_w, fig_h)

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(preview_path), dpi=dpi, facecolor="#FFFFFF")
    plt.close(fig)
    return preview_path


# ---------------------------------------------------------------------------
# PART 1: 37 Procedural 2D Architectural CAD Blocks (Meters)
# ---------------------------------------------------------------------------
def _draw_bed(msp, w: float, l: float, pillows: int) -> None:
    # Headboard at y = l - 0.10 to l
    hb = 0.10
    _add_rect(msp, 0.0, l - hb, w, hb, "A-FURN", lw=25)
    # Bed frame / mattress
    _add_round_rect(msp, 0.0, 0.0, w, l - hb, 0.04, "A-FURN", lw=20)
    # Pillows
    p_gap = 0.08
    p_h = 0.42
    p_y = l - hb - 0.08 - p_h
    if pillows == 1:
        p_w = min(0.72, w - 0.24)
        px = 0.5 * (w - p_w)
        _add_round_rect(msp, px, p_y, p_w, p_h, 0.07, "A-FURN", lw=18)
    else:
        p_w = (w - p_gap * 3.0) * 0.5
        for i in range(2):
            px = p_gap + i * (p_w + p_gap)
            _add_round_rect(msp, px, p_y, p_w, p_h, 0.07, "A-FURN", lw=18)
            # Decorative lumbar cushion
            _add_round_rect(msp, px + 0.07, p_y - 0.18, p_w - 0.14, 0.15, 0.05, "A-FURN", lw=15)
    # Folded duvet top line + stylish corner fold
    duvet_y = l * 0.56
    msp.add_line((0.02, duvet_y), (w - 0.02, duvet_y), dxfattribs={"layer": "A-FURN", "lineweight": 18})
    msp.add_line((0.02, duvet_y - 0.14), (w * 0.72, duvet_y - 0.14), dxfattribs={"layer": "A-FURN", "lineweight": 15})
    msp.add_line((w * 0.72, duvet_y - 0.14), (w - 0.02, duvet_y), dxfattribs={"layer": "A-FURN", "lineweight": 15})


def _draw_dining_chair(msp, cx: float, cy: float, angle_deg: float) -> None:
    """Draw ergonomic 0.44 x 0.44m dining chair centered at (cx, cy) facing angle_deg."""
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def rot(lx: float, ly: float) -> tuple[float, float]:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)

    # Seat cushion (-0.21..0.21 x -0.20..0.16)
    seat = [rot(-0.21, -0.20), rot(0.21, -0.20), rot(0.19, 0.16), rot(-0.19, 0.16)]
    _add_poly_lines(msp, seat, "A-FURN", lw=18, closed=True)
    # Backrest bar at local y = -0.22..-0.15
    back = [rot(-0.22, -0.24), rot(0.22, -0.24), rot(0.22, -0.17), rot(-0.22, -0.17)]
    _add_poly_lines(msp, back, "A-FURN", lw=20, closed=True)


def _draw_nightstand(msp) -> None:
    w, d = 0.50, 0.45
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=20)
    _add_rect(msp, 0.03, 0.03, w - 0.06, d - 0.06, "A-FURN", lw=15)
    # Bedside lamp symbol
    msp.add_circle((w * 0.5, d * 0.55), 0.11, dxfattribs={"layer": "A-FURN", "lineweight": 18})
    msp.add_circle((w * 0.5, d * 0.55), 0.025, dxfattribs={"layer": "A-FURN", "lineweight": 15})
    # Drawer pull at front (y = 0)
    msp.add_line((w * 0.35, -0.02), (w * 0.65, -0.02), dxfattribs={"layer": "A-FURN", "lineweight": 18})


def _draw_wardrobe(msp) -> None:
    w, d = 2.40, 0.60
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=25)
    # Carcass thickness & 4-door partition dividers (0.60m modules)
    for i in range(1, 4):
        x = i * 0.60
        msp.add_line((x, 0.0), (x, d), dxfattribs={"layer": "A-FURN", "lineweight": 15})
    # Hanging rod centerline
    msp.add_line((0.04, d * 0.5), (w - 0.04, d * 0.5), dxfattribs={"layer": "A-FURN", "lineweight": 15, "linetype": "DASHED"})
    # Architectural hanger ticks along hanging rod
    for i in range(16):
        hx = 0.12 + i * 0.145
        tilt = 0.05 if i % 2 == 0 else -0.05
        msp.add_line((hx - tilt, d * 0.16), (hx + tilt, d * 0.84), dxfattribs={"layer": "A-FURN", "lineweight": 13})
    # Door handles on front edge (y = 0)
    for cx in (0.55, 0.65, 1.75, 1.85):
        msp.add_line((cx, -0.025), (cx, 0.0), dxfattribs={"layer": "A-FURN", "lineweight": 20})


def _draw_sofa_3seater(msp) -> None:
    w, d = 2.20, 0.95
    arm = 0.16
    back = 0.20
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.04, "A-FURN", lw=25)
    # Left & right armrests
    _add_round_rect(msp, 0.0, 0.0, arm, d, 0.03, "A-FURN", lw=20)
    _add_round_rect(msp, w - arm, 0.0, arm, d, 0.03, "A-FURN", lw=20)
    # Backrest frame
    _add_round_rect(msp, arm, d - back, w - 2 * arm, back, 0.03, "A-FURN", lw=20)
    # 3 seat cushions & 3 back pillows
    cw = (w - 2 * arm) / 3.0
    for i in range(3):
        cx = arm + i * cw
        _add_round_rect(msp, cx + 0.015, 0.02, cw - 0.03, d - back - 0.04, 0.05, "A-FURN", lw=18)
        _add_round_rect(msp, cx + 0.04, d - back - 0.18, cw - 0.08, 0.17, 0.05, "A-FURN", lw=15)


def _draw_sofa_lshape(msp) -> None:
    # 2.80m wide x 1.80m total depth (right chaise 1.00m wide x 1.80m deep, main 1.80m x 0.95m at top)
    w, d_tot, d_main, chaise_w = 2.80, 1.80, 0.95, 1.00
    arm, back = 0.16, 0.20
    y_main = d_tot - d_main
    # Outer L-shape perimeter
    outline = [
        (0.0, y_main), (w - chaise_w, y_main), (w - chaise_w, 0.0),
        (w, 0.0), (w, d_tot), (0.0, d_tot),
    ]
    _add_poly_lines(msp, outline, "A-FURN", lw=25, closed=True)
    # Armrests & continuous backrest along y = d_tot
    _add_round_rect(msp, 0.0, y_main, arm, d_main, 0.03, "A-FURN", lw=20)
    _add_round_rect(msp, w - arm, 0.0, arm, d_tot, 0.03, "A-FURN", lw=20)
    _add_round_rect(msp, arm, d_tot - back, w - 2 * arm, back, 0.03, "A-FURN", lw=20)
    # 2 main seat cushions + 1 long chaise cushion
    main_seat_w = (w - chaise_w - arm) / 2.0
    for i in range(2):
        cx = arm + i * main_seat_w
        _add_round_rect(msp, cx + 0.015, y_main + 0.02, main_seat_w - 0.03, d_main - back - 0.04, 0.05, "A-FURN", lw=18)
        _add_round_rect(msp, cx + 0.04, d_tot - back - 0.18, main_seat_w - 0.08, 0.17, 0.05, "A-FURN", lw=15)
    # Chaise cushion
    _add_round_rect(msp, w - chaise_w + 0.015, 0.02, chaise_w - arm - 0.03, d_tot - back - 0.04, 0.05, "A-FURN", lw=18)
    _add_round_rect(msp, w - chaise_w + 0.04, d_tot - back - 0.18, chaise_w - arm - 0.08, 0.17, 0.05, "A-FURN", lw=15)


def _draw_armchair(msp) -> None:
    w, d = 0.85, 0.85
    arm, back = 0.14, 0.18
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.05, "A-FURN", lw=25)
    _add_round_rect(msp, 0.0, 0.0, arm, d, 0.03, "A-FURN", lw=18)
    _add_round_rect(msp, w - arm, 0.0, arm, d, 0.03, "A-FURN", lw=18)
    _add_round_rect(msp, arm, d - back, w - 2 * arm, back, 0.03, "A-FURN", lw=18)
    _add_round_rect(msp, arm + 0.015, 0.02, w - 2 * arm - 0.03, d - back - 0.04, 0.05, "A-FURN", lw=18)
    _add_round_rect(msp, arm + 0.04, d - back - 0.16, w - 2 * arm - 0.08, 0.15, 0.05, "A-FURN", lw=15)


def _draw_coffee_table(msp) -> None:
    w, d = 1.20, 0.65
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.05, "A-FURN", lw=25)
    _add_round_rect(msp, 0.04, 0.04, w - 0.08, d - 0.08, 0.03, "A-FURN", lw=15)
    # Decorative tray & coffee book detail
    _add_round_rect(msp, 0.18, 0.16, 0.34, 0.26, 0.02, "A-FURN", lw=13)
    msp.add_circle((0.86, 0.33), 0.11, dxfattribs={"layer": "A-FURN", "lineweight": 13})


def _draw_tv_unit(msp) -> None:
    w, d = 2.20, 0.45
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=25)
    # 4 flush cabinet divisions
    for i in range(1, 4):
        x = i * (w / 4.0)
        msp.add_line((x, 0.0), (x, 0.04), dxfattribs={"layer": "A-FURN", "lineweight": 15})
    # Slim OLED TV silhouette centered toward back wall
    tv_w = 1.45
    _add_rect(msp, 0.5 * (w - tv_w), d - 0.09, tv_w, 0.045, "A-FURN", lw=25)
    _add_rect(msp, 0.5 * (w - 0.50), d - 0.16, 0.50, 0.07, "A-FURN", lw=15)


def _draw_dining_6pax(msp) -> None:
    w, d = 1.80, 0.95
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.03, "A-FURN", lw=25)
    # 3 chairs along south, 3 along north
    for x in (0.34, 0.90, 1.46):
        _draw_dining_chair(msp, x, -0.18, 0.0)
        _draw_dining_chair(msp, x, d + 0.18, 180.0)


def _draw_dining_8pax(msp) -> None:
    w, d = 2.40, 1.00
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.03, "A-FURN", lw=25)
    # 3 chairs along south, 3 along north, 1 west, 1 east
    for x in (0.50, 1.20, 1.90):
        _draw_dining_chair(msp, x, -0.18, 0.0)
        _draw_dining_chair(msp, x, d + 0.18, 180.0)
    _draw_dining_chair(msp, -0.18, d * 0.5, -90.0)
    _draw_dining_chair(msp, w + 0.18, d * 0.5, 90.0)


def _draw_dining_round(msp) -> None:
    r = 0.60  # 1.20m diameter
    msp.add_circle((0.0, 0.0), r, dxfattribs={"layer": "A-FURN", "lineweight": 25})
    msp.add_circle((0.0, 0.0), r - 0.04, dxfattribs={"layer": "A-FURN", "lineweight": 13})
    for deg in (0.0, 90.0, 180.0, 270.0):
        rad = math.radians(deg)
        dist = r + 0.18
        _draw_dining_chair(msp, dist * math.cos(rad), dist * math.sin(rad), deg + 90.0)


def _draw_office_desk(msp) -> None:
    w, d = 1.50, 0.75
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=25)
    # Side drawer pedestal (dashed under-desk)
    _add_rect(msp, w - 0.44, 0.04, 0.40, d - 0.08, "A-FURN", lw=15, linetype="DASHED")
    # Monitor + stand + keyboard + mouse
    _add_rect(msp, 0.42, d - 0.16, 0.58, 0.035, "A-FURN", lw=20)
    _add_rect(msp, 0.62, d - 0.24, 0.18, 0.08, "A-FURN", lw=15)
    _add_round_rect(msp, 0.47, 0.16, 0.42, 0.14, 0.02, "A-FURN", lw=15)
    _add_round_rect(msp, 0.94, 0.18, 0.07, 0.11, 0.03, "A-FURN", lw=15)


def _draw_office_chair(msp) -> None:
    # Centered on 0.60 x 0.60 footprint (0..0.60, 0..0.60)
    cx, cy = 0.30, 0.30
    # 5-star caster base legs (dashed)
    for i in range(5):
        ang = math.radians(90.0 + i * 72.0)
        msp.add_line((cx, cy), (cx + 0.28 * math.cos(ang), cy + 0.28 * math.sin(ang)),
                     dxfattribs={"layer": "A-FURN", "lineweight": 13, "linetype": "DASHED"})
    # Seat pan
    _add_round_rect(msp, 0.06, 0.06, 0.48, 0.46, 0.08, "A-FURN", lw=20)
    # Curved lumbar backrest
    _add_round_rect(msp, 0.07, 0.02, 0.46, 0.10, 0.04, "A-FURN", lw=25)
    # Armrests
    _add_round_rect(msp, 0.00, 0.12, 0.06, 0.32, 0.02, "A-FURN", lw=18)
    _add_round_rect(msp, 0.54, 0.12, 0.06, 0.32, 0.02, "A-FURN", lw=18)


def _draw_kitchen_sink_double(msp) -> None:
    w, d = 0.80, 0.50
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.03, "A-PLMB", lw=25)
    # Twin bowls
    bw, bh = 0.34, 0.37
    for bx in (0.04, 0.42):
        _add_round_rect(msp, bx, 0.04, bw, bh, 0.04, "A-PLMB", lw=20)
        dcx, dcy = bx + bw * 0.5, 0.04 + bh * 0.52
        msp.add_circle((dcx, dcy), 0.04, dxfattribs={"layer": "A-PLMB", "lineweight": 18})
        msp.add_line((dcx - 0.03, dcy), (dcx + 0.03, dcy), dxfattribs={"layer": "A-PLMB", "lineweight": 13})
        msp.add_line((dcx, dcy - 0.03), (dcx, dcy + 0.03), dxfattribs={"layer": "A-PLMB", "lineweight": 13})
    # Centered gooseneck faucet
    msp.add_circle((w * 0.5, d - 0.05), 0.025, dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    msp.add_line((w * 0.5, d - 0.05), (w * 0.5, d - 0.20), dxfattribs={"layer": "A-PLMB", "lineweight": 25})


def _draw_kitchen_hob(msp) -> None:
    w, d = 0.60, 0.52
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.02, "A-FURN", lw=25)
    _add_round_rect(msp, 0.02, 0.02, w - 0.04, d - 0.04, 0.015, "A-FURN", lw=15)
    burners = [
        (0.17, 0.35, 0.095),  # Large wok
        (0.43, 0.35, 0.075),  # Medium
        (0.17, 0.16, 0.075),  # Medium
        (0.43, 0.16, 0.055),  # Simmer
    ]
    for bx, by, br in burners:
        msp.add_circle((bx, by), br, dxfattribs={"layer": "A-FURN", "lineweight": 20})
        msp.add_circle((bx, by), br * 0.45, dxfattribs={"layer": "A-FURN", "lineweight": 15})
        msp.add_line((bx - br * 1.15, by), (bx + br * 1.15, by), dxfattribs={"layer": "A-FURN", "lineweight": 15})
        msp.add_line((bx, by - br * 1.15), (bx, by + br * 1.15), dxfattribs={"layer": "A-FURN", "lineweight": 15})
    # Front control knobs
    for kx in (0.16, 0.26, 0.34, 0.44):
        msp.add_circle((kx, 0.045), 0.014, dxfattribs={"layer": "A-FURN", "lineweight": 15})


def _draw_kitchen_fridge(msp) -> None:
    w, d = 0.75, 0.75
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=25)
    # Door thickness split at front (y = 0.08)
    msp.add_line((0.0, 0.08), (w, 0.08), dxfattribs={"layer": "A-FURN", "lineweight": 20})
    msp.add_line((w * 0.5, 0.0), (w * 0.5, 0.08), dxfattribs={"layer": "A-FURN", "lineweight": 18})
    # French-door pulls
    msp.add_line((w * 0.44, -0.025), (w * 0.44, 0.0), dxfattribs={"layer": "A-FURN", "lineweight": 20})
    msp.add_line((w * 0.56, -0.025), (w * 0.56, 0.0), dxfattribs={"layer": "A-FURN", "lineweight": 20})
    # Architectural tall-appliance cross lines
    msp.add_line((0.03, 0.11), (w - 0.03, d - 0.03), dxfattribs={"layer": "A-FURN", "lineweight": 13, "linetype": "DASHED"})
    msp.add_line((0.03, d - 0.03), (w - 0.03, 0.11), dxfattribs={"layer": "A-FURN", "lineweight": 13, "linetype": "DASHED"})


def _draw_kitchen_island(msp) -> None:
    w, d = 2.20, 0.90
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=25)
    # 30cm breakfast overhang line (dashed under-counter carcass at y = 0.30)
    msp.add_line((0.0, 0.30), (w, 0.30), dxfattribs={"layer": "A-FURN", "lineweight": 15, "linetype": "DASHED"})
    # 3 bar stools tucked along overhang edge
    for sx in (0.45, 1.10, 1.75):
        msp.add_circle((sx, -0.10), 0.18, dxfattribs={"layer": "A-FURN", "lineweight": 20})
        msp.add_circle((sx, -0.10), 0.14, dxfattribs={"layer": "A-FURN", "lineweight": 13})


def _draw_kitchen_base_module(msp) -> None:
    w, d = 0.60, 0.60
    _add_rect(msp, 0.0, 0.0, w, d, "A-FURN", lw=20)
    # Counter front nosing line
    msp.add_line((0.0, 0.03), (w, 0.03), dxfattribs={"layer": "A-FURN", "lineweight": 15})
    # Dashed upper cabinet (35cm deep from back wall y = d)
    msp.add_line((0.0, d - 0.35), (w, d - 0.35), dxfattribs={"layer": "A-FURN", "lineweight": 15, "linetype": "DASHED"})
    # Recessed handle indicator
    msp.add_line((0.20, -0.015), (0.40, -0.015), dxfattribs={"layer": "A-FURN", "lineweight": 18})


def _draw_wc_wall_hung(msp) -> None:
    # 0.36m wide x 0.54m projection from wall (back at y = 0.54, front bowl at y = 0.0)
    w, d = 0.36, 0.54
    r_front = w * 0.5
    # Flush plate line along back wall
    _add_rect(msp, 0.08, d - 0.02, 0.20, 0.02, "A-PLMB", lw=20)
    # Outer U-shaped bowl contour
    pts = [(0.0, d), (w, d), (w, r_front)]
    for i in range(13):
        ang = math.radians(0.0 - 180.0 * (i / 12.0))
        pts.append((w * 0.5 + r_front * math.cos(ang), r_front + r_front * math.sin(ang)))
    pts.append((0.0, d))
    _add_poly_lines(msp, pts, "A-PLMB", lw=25, closed=True)
    # Inner seat rim ellipse-like contour
    ri_x, ri_y = 0.125, 0.165
    icx, icy = w * 0.5, 0.22
    inner = [
        (icx + ri_x * math.cos(math.radians(a)), icy + ri_y * math.sin(math.radians(a)))
        for a in range(0, 360, 15)
    ]
    _add_poly_lines(msp, inner, "A-PLMB", lw=16, closed=True)
    # Water seal circle
    msp.add_circle((w * 0.5, 0.25), 0.045, dxfattribs={"layer": "A-PLMB", "lineweight": 13})


def _draw_vanity_basin(msp) -> None:
    w, d = 0.80, 0.50
    _add_rect(msp, 0.0, 0.0, w, d, "A-PLMB", lw=25)
    # Centered recessed basin
    bw, bh = 0.52, 0.34
    _add_round_rect(msp, 0.5 * (w - bw), 0.06, bw, bh, 0.10, "A-PLMB", lw=20)
    msp.add_circle((w * 0.5, 0.24), 0.025, dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    # Deck mixer faucet
    msp.add_circle((w * 0.5, d - 0.055), 0.022, dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    msp.add_line((w * 0.5, d - 0.055), (w * 0.5, d - 0.165), dxfattribs={"layer": "A-PLMB", "lineweight": 20})


def _draw_shower_enclosure(msp) -> None:
    w, d = 1.00, 1.00
    _add_rect(msp, 0.0, 0.0, w, d, "A-PLMB", lw=25)
    _add_rect(msp, 0.04, 0.04, w - 0.08, d - 0.08, "A-PLMB", lw=16)
    # Floor drain + diagonal 2% slope fall lines
    dx, dy = 0.50, 0.82
    msp.add_circle((dx, dy), 0.045, dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    for corner in ((0.04, 0.04), (w - 0.04, 0.04), (w - 0.04, d - 0.04), (0.04, d - 0.04)):
        msp.add_line(corner, (dx, dy), dxfattribs={"layer": "A-PLMB", "lineweight": 13, "linetype": "DASHED"})
    # Overhead rain shower head symbol
    msp.add_circle((0.50, 0.50), 0.12, dxfattribs={"layer": "A-PLMB", "lineweight": 15, "linetype": "DASHED"})
    # Frameless glass door swing at front (y = 0, width 0.65m)
    msp.add_line((0.0, 0.0), (0.0, -0.65), dxfattribs={"layer": "A-DOOR", "lineweight": 20})
    msp.add_arc((0.0, 0.0), radius=0.65, start_angle=270.0, end_angle=360.0, dxfattribs={"layer": "A-DOOR", "lineweight": 15})


def _draw_bathtub(msp) -> None:
    w, d = 1.70, 0.75
    _add_round_rect(msp, 0.0, 0.0, w, d, 0.03, "A-PLMB", lw=25)
    # Contoured inner tub basin with gentler radius at backrest (left)
    _add_round_rect(msp, 0.12, 0.08, w - 0.22, d - 0.16, 0.20, "A-PLMB", lw=20)
    # Drain & mixer on right end
    msp.add_circle((w - 0.26, d * 0.5), 0.03, dxfattribs={"layer": "A-PLMB", "lineweight": 18})
    msp.add_line((w - 0.04, d * 0.5), (w - 0.16, d * 0.5), dxfattribs={"layer": "A-PLMB", "lineweight": 25})
    msp.add_circle((w - 0.05, d * 0.5 - 0.08), 0.018, dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    msp.add_circle((w - 0.05, d * 0.5 + 0.08), 0.018, dxfattribs={"layer": "A-PLMB", "lineweight": 15})


def _draw_washing_machine(msp) -> None:
    w, d = 0.60, 0.60
    _add_rect(msp, 0.0, 0.0, w, d, "A-PLMB", lw=25)
    # Front control fascia line
    msp.add_line((0.0, 0.10), (w, 0.10), dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    # Soap drawer & dial
    _add_rect(msp, 0.04, 0.02, 0.14, 0.06, "A-PLMB", lw=15)
    msp.add_circle((w * 0.5, 0.05), 0.022, dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    # Front porthole door protrusion
    _add_round_rect(msp, 0.14, -0.04, 0.32, 0.04, 0.015, "A-PLMB", lw=20)
    # Dashed internal wash drum
    msp.add_circle((w * 0.5, d * 0.54), 0.21, dxfattribs={"layer": "A-PLMB", "lineweight": 15, "linetype": "DASHED"})


def _draw_door_swing(msp, clear_w: float, leaf_t: float = 0.045) -> None:
    # Jambs on left (x=0) and right (x=clear_w), hinge at (0, 0), leaf swinging +Y
    jamb_w, jamb_d = 0.05, 0.12
    _add_rect(msp, -jamb_w, -jamb_d, jamb_w, jamb_d, "A-DOOR", lw=20)
    _add_rect(msp, clear_w, -jamb_d, jamb_w, jamb_d, "A-DOOR", lw=20)
    # Door leaf open at 90 degrees
    _add_rect(msp, 0.0, 0.0, leaf_t, clear_w, "A-DOOR", lw=25)
    # 90-degree swing arc
    msp.add_arc((0.0, 0.0), radius=clear_w, start_angle=0.0, end_angle=90.0,
                dxfattribs={"layer": "A-DOOR", "lineweight": 15})


def _draw_door_double(msp, total_w: float = 1.60) -> None:
    half = total_w * 0.5
    leaf_t = 0.045
    jamb_w, jamb_d = 0.05, 0.15
    _add_rect(msp, -jamb_w, -jamb_d, jamb_w, jamb_d, "A-DOOR", lw=20)
    _add_rect(msp, total_w, -jamb_d, jamb_w, jamb_d, "A-DOOR", lw=20)
    # Left leaf + arc
    _add_rect(msp, 0.0, 0.0, leaf_t, half, "A-DOOR", lw=25)
    msp.add_arc((0.0, 0.0), radius=half, start_angle=0.0, end_angle=90.0,
                dxfattribs={"layer": "A-DOOR", "lineweight": 15})
    # Right leaf + arc
    _add_rect(msp, total_w - leaf_t, 0.0, leaf_t, half, "A-DOOR", lw=25)
    msp.add_arc((total_w, 0.0), radius=half, start_angle=90.0, end_angle=180.0,
                dxfattribs={"layer": "A-DOOR", "lineweight": 15})


def _draw_door_sliding(msp, total_w: float = 1.80) -> None:
    d = 0.14
    # Outer aluminum frame track
    _add_rect(msp, 0.0, 0.0, total_w, d, "A-DOOR", lw=20)
    # Two overlapping sliding glazed sashes
    sash_w = total_w * 0.52
    _add_rect(msp, 0.02, 0.02, sash_w, 0.045, "A-WIND", lw=25)
    _add_rect(msp, total_w - 0.02 - sash_w, 0.075, sash_w, 0.045, "A-WIND", lw=25)
    # Directional slide arrow on movable sash
    ay = d + 0.07
    msp.add_line((total_w * 0.25, ay), (total_w * 0.72, ay), dxfattribs={"layer": "A-ANNO", "lineweight": 15})
    msp.add_line((total_w * 0.66, ay + 0.03), (total_w * 0.72, ay), dxfattribs={"layer": "A-ANNO", "lineweight": 15})
    msp.add_line((total_w * 0.66, ay - 0.03), (total_w * 0.72, ay), dxfattribs={"layer": "A-ANNO", "lineweight": 15})


def _draw_window(msp, width: float, mullions: int = 1) -> None:
    d = 0.25
    # Outer & inner wall sill lines
    _add_rect(msp, 0.0, 0.0, width, d, "A-WIND", lw=16)
    # Aluminum jambs & mullions
    fw = 0.05
    _add_rect(msp, 0.0, 0.05, fw, 0.15, "A-WIND", lw=20)
    _add_rect(msp, width - fw, 0.05, fw, 0.15, "A-WIND", lw=20)
    for i in range(1, mullions + 1):
        mx = i * (width / (mullions + 1)) - fw * 0.4
        _add_rect(msp, mx, 0.06, fw * 0.8, 0.13, "A-WIND", lw=20)
    # Double-glazed IGU lines
    msp.add_line((fw, 0.11), (width - fw, 0.11), dxfattribs={"layer": "A-WIND", "lineweight": 25})
    msp.add_line((fw, 0.14), (width - fw, 0.14), dxfattribs={"layer": "A-WIND", "lineweight": 25})


def _draw_tree_plan(msp, diameter: float = 3.00) -> None:
    r = diameter * 0.5
    # Scalloped organic architectural canopy
    lobes = 16
    pts: list[tuple[float, float]] = []
    for i in range(lobes * 6):
        ang = 2.0 * math.pi * (i / (lobes * 6))
        rad = r * (0.92 + 0.08 * math.sin(lobes * ang) + 0.03 * math.cos(3 * ang))
        pts.append((rad * math.cos(ang), rad * math.sin(ang)))
    _add_poly_lines(msp, pts, "A-FURN", lw=20, closed=True)
    # Inner foliage ring & radiating branch structure
    msp.add_circle((0.0, 0.0), r * 0.58, dxfattribs={"layer": "A-FURN", "lineweight": 13, "linetype": "DASHED"})
    msp.add_circle((0.0, 0.0), r * 0.09, dxfattribs={"layer": "A-FURN", "lineweight": 25})
    for k in range(6):
        a = math.radians(k * 60.0 + 18.0)
        msp.add_line((r * 0.09 * math.cos(a), r * 0.09 * math.sin(a)),
                     (r * 0.72 * math.cos(a), r * 0.72 * math.sin(a)),
                     dxfattribs={"layer": "A-FURN", "lineweight": 15})
        # Secondary fork twig
        a2 = a + 0.28
        msp.add_line((r * 0.40 * math.cos(a), r * 0.40 * math.sin(a)),
                     (r * 0.66 * math.cos(a2), r * 0.66 * math.sin(a2)),
                     dxfattribs={"layer": "A-FURN", "lineweight": 13})


def _draw_shrub_plan(msp, diameter: float = 1.00) -> None:
    r = diameter * 0.5
    lobes = 10
    pts: list[tuple[float, float]] = []
    for i in range(lobes * 6):
        ang = 2.0 * math.pi * (i / (lobes * 6))
        rad = r * (0.86 + 0.14 * math.sin(lobes * ang))
        pts.append((rad * math.cos(ang), rad * math.sin(ang)))
    _add_poly_lines(msp, pts, "A-FURN", lw=20, closed=True)
    msp.add_circle((0.0, 0.0), r * 0.12, dxfattribs={"layer": "A-FURN", "lineweight": 18})
    for k in range(5):
        a = math.radians(k * 72.0)
        msp.add_line((0.0, 0.0), (r * 0.62 * math.cos(a), r * 0.62 * math.sin(a)),
                     dxfattribs={"layer": "A-FURN", "lineweight": 13})


def _draw_car_sedan(msp) -> None:
    # 4.70m long (X: 0..4.70, front facing +X) x 1.85m wide (Y: 0..1.85)
    L, W = 4.70, 1.85
    # Tapered aerodynamic sedan outline
    body = [
        (0.18, 0.06), (0.55, 0.00), (4.15, 0.00), (4.55, 0.10),
        (L, 0.34), (L, W - 0.34), (4.55, W - 0.10), (4.15, W),
        (0.55, W), (0.18, W - 0.06), (0.00, W - 0.28), (0.00, 0.28),
    ]
    _add_poly_lines(msp, body, "A-FURN", lw=25, closed=True)
    # Cabin roof contour
    roof = [(1.18, 0.28), (2.78, 0.28), (2.88, 0.34), (2.88, W - 0.34), (2.78, W - 0.28), (1.18, W - 0.28)]
    _add_poly_lines(msp, roof, "A-FURN", lw=18, closed=True)
    # Front windshield & rear window glass
    f_glass = [(2.88, 0.34), (3.55, 0.20), (3.55, W - 0.20), (2.88, W - 0.34)]
    r_glass = [(1.18, 0.28), (0.62, 0.22), (0.62, W - 0.22), (1.18, W - 0.28)]
    _add_poly_lines(msp, f_glass, "A-WIND", lw=16, closed=True)
    _add_poly_lines(msp, r_glass, "A-WIND", lw=16, closed=True)
    # Side mirrors
    _add_round_rect(msp, 3.12, -0.11, 0.18, 0.11, 0.03, "A-FURN", lw=18)
    _add_round_rect(msp, 3.12, W, 0.18, 0.11, 0.03, "A-FURN", lw=18)
    # Hood crease lines & wheel well markers
    msp.add_line((3.58, 0.36), (4.58, 0.42), dxfattribs={"layer": "A-FURN", "lineweight": 13})
    msp.add_line((3.58, W - 0.36), (4.58, W - 0.42), dxfattribs={"layer": "A-FURN", "lineweight": 13})
    for wx in (0.78, 3.68):
        msp.add_line((wx - 0.32, 0.05), (wx + 0.32, 0.05), dxfattribs={"layer": "A-FURN", "lineweight": 18})
        msp.add_line((wx - 0.32, W - 0.05), (wx + 0.32, W - 0.05), dxfattribs={"layer": "A-FURN", "lineweight": 18})


def _draw_north_arrow_block(msp) -> None:
    r = 0.50
    attrs_thin = {"layer": "A-ANNO", "lineweight": 18}
    attrs_bold = {"layer": "A-ANNO", "lineweight": 30}
    msp.add_circle((0.0, 0.0), r, dxfattribs=attrs_thin)
    msp.add_circle((0.0, 0.0), r * 0.88, dxfattribs=attrs_thin)
    msp.add_line((-r * 1.15, 0.0), (-r * 0.72, 0.0), dxfattribs=attrs_thin)
    msp.add_line((r * 0.72, 0.0), (r * 1.15, 0.0), dxfattribs=attrs_thin)
    msp.add_line((0.0, -r * 1.15), (0.0, -r * 0.72), dxfattribs=attrs_thin)
    tip_n = (0.0, r * 0.96)
    tail_s = (0.0, -r * 0.82)
    wing_w = (-r * 0.34, -r * 0.18)
    wing_e = (r * 0.34, -r * 0.18)
    msp.add_line(tip_n, wing_w, dxfattribs=attrs_bold)
    msp.add_line(wing_w, (0.0, 0.0), dxfattribs=attrs_bold)
    msp.add_line((0.0, 0.0), wing_e, dxfattribs=attrs_bold)
    msp.add_line(wing_e, tip_n, dxfattribs=attrs_bold)
    msp.add_line(tip_n, tail_s, dxfattribs=attrs_thin)
    # Shaded West half
    _add_hatch_poly(msp, [tip_n, wing_w, (0.0, 0.0)], layer="A-ANNO", solid_color=7)
    _add_text(msp, "N", 0.0, r * 1.32, r * 0.45, "A-ANNO")


def _draw_wheelchair_turn(msp) -> None:
    r = 0.75  # 1.50m ADA / Egyptian code turning diameter
    msp.add_circle((0.0, 0.0), r, dxfattribs={"layer": "A-ANNO", "lineweight": 20, "linetype": "DASHED"})
    # Crosshair axes
    msp.add_line((-r * 1.08, 0.0), (r * 1.08, 0.0), dxfattribs={"layer": "A-DIMS", "lineweight": 13, "linetype": "DASHED"})
    msp.add_line((0.0, -r * 1.08), (0.0, r * 1.08), dxfattribs={"layer": "A-DIMS", "lineweight": 13, "linetype": "DASHED"})
    # Two curved directional rotation arrows inside circle
    ra = r * 0.78
    msp.add_arc((0.0, 0.0), radius=ra, start_angle=25.0, end_angle=155.0, dxfattribs={"layer": "A-ANNO", "lineweight": 20})
    msp.add_arc((0.0, 0.0), radius=ra, start_angle=205.0, end_angle=335.0, dxfattribs={"layer": "A-ANNO", "lineweight": 20})
    # Arrowheads at 155 deg and 335 deg
    for deg in (155.0, 335.0):
        a = math.radians(deg)
        px, py = ra * math.cos(a), ra * math.sin(a)
        tx, ty = -math.sin(a), math.cos(a)
        nx, ny = math.cos(a), math.sin(a)
        msp.add_line((px, py), (px - tx * 0.08 + nx * 0.04, py - ty * 0.08 + ny * 0.04), dxfattribs={"layer": "A-ANNO", "lineweight": 20})
        msp.add_line((px, py), (px - tx * 0.08 - nx * 0.04, py - ty * 0.08 - ny * 0.04), dxfattribs={"layer": "A-ANNO", "lineweight": 20})
    _add_text(msp, "D = 1.50 m", 0.0, 0.10, 0.12, "A-DIMS")
    _add_text(msp, "WHEELCHAIR TURN", 0.0, -0.10, 0.085, "A-ANNO")


CAD_BLOCK_SPECS: list[tuple[str, str, Any]] = [
    # Furniture (15)
    ("furniture", "bed_king_180x200.dxf", lambda m: _draw_bed(m, 1.80, 2.00, 2)),
    ("furniture", "bed_queen_160x200.dxf", lambda m: _draw_bed(m, 1.60, 2.00, 2)),
    ("furniture", "bed_single_120x200.dxf", lambda m: _draw_bed(m, 1.20, 2.00, 1)),
    ("furniture", "nightstand_50x45.dxf", _draw_nightstand),
    ("furniture", "wardrobe_240x60.dxf", _draw_wardrobe),
    ("furniture", "sofa_3seater_220x95.dxf", _draw_sofa_3seater),
    ("furniture", "sofa_lshape_280x180.dxf", _draw_sofa_lshape),
    ("furniture", "armchair_85x85.dxf", _draw_armchair),
    ("furniture", "coffee_table_120x65.dxf", _draw_coffee_table),
    ("furniture", "tv_unit_220x45.dxf", _draw_tv_unit),
    ("furniture", "dining_table_6pax_180x95.dxf", _draw_dining_6pax),
    ("furniture", "dining_table_8pax_240x100.dxf", _draw_dining_8pax),
    ("furniture", "dining_table_round_120.dxf", _draw_dining_round),
    ("furniture", "office_desk_150x75.dxf", _draw_office_desk),
    ("furniture", "office_chair_60x60.dxf", _draw_office_chair),
    # Kitchen (5)
    ("kitchen", "kitchen_sink_double_80x50.dxf", _draw_kitchen_sink_double),
    ("kitchen", "kitchen_hob_4burner_60x52.dxf", _draw_kitchen_hob),
    ("kitchen", "kitchen_fridge_75x75.dxf", _draw_kitchen_fridge),
    ("kitchen", "kitchen_island_220x90.dxf", _draw_kitchen_island),
    ("kitchen", "kitchen_base_module_60x60.dxf", _draw_kitchen_base_module),
    # Bathroom (5)
    ("bathroom", "wc_wall_hung_36x54.dxf", _draw_wc_wall_hung),
    ("bathroom", "vanity_basin_80x50.dxf", _draw_vanity_basin),
    ("bathroom", "shower_enclosure_100x100.dxf", _draw_shower_enclosure),
    ("bathroom", "bathtub_170x75.dxf", _draw_bathtub),
    ("bathroom", "washing_machine_60x60.dxf", _draw_washing_machine),
    # Doors & Windows (7)
    ("doors_windows", "door_swing_80cm.dxf", lambda m: _draw_door_swing(m, 0.80, 0.045)),
    ("doors_windows", "door_swing_90cm.dxf", lambda m: _draw_door_swing(m, 0.90, 0.045)),
    ("doors_windows", "door_swing_100cm.dxf", lambda m: _draw_door_swing(m, 1.00, 0.050)),
    ("doors_windows", "door_double_160cm.dxf", lambda m: _draw_door_double(m, 1.60)),
    ("doors_windows", "door_sliding_180cm.dxf", lambda m: _draw_door_sliding(m, 1.80)),
    ("doors_windows", "window_150cm.dxf", lambda m: _draw_window(m, 1.50, mullions=1)),
    ("doors_windows", "window_220cm.dxf", lambda m: _draw_window(m, 2.20, mullions=2)),
    # Landscape & Site (5)
    ("landscape_site", "tree_plan_300cm.dxf", lambda m: _draw_tree_plan(m, 3.00)),
    ("landscape_site", "shrub_plan_100cm.dxf", lambda m: _draw_shrub_plan(m, 1.00)),
    ("landscape_site", "car_sedan_470x185.dxf", _draw_car_sedan),
    ("landscape_site", "north_arrow.dxf", _draw_north_arrow_block),
    ("landscape_site", "wheelchair_turn_150cm.dxf", _draw_wheelchair_turn),
]


def build_cad_blocks() -> list[Path]:
    created: list[Path] = []
    for category, filename, draw_fn in CAD_BLOCK_SPECS:
        doc = _new_doc()
        msp = doc.modelspace()
        draw_fn(msp)
        out_path = BLOCKS_DIR / category / filename
        out_path.parent.mkdir(parents=True, exist_ok=True)
        doc.saveas(str(out_path))
        created.append(out_path)
    return created


# ---------------------------------------------------------------------------
# PART 2: 10 Real Architectural Shop Drawing Section/Plan Details
# ---------------------------------------------------------------------------
def _detail_wp_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-WP-01: Bathroom Waterproofing Section (Slab + Membrane + 30cm Upturn + Slope + Porcelain)."""
    msp = doc.modelspace()
    # Sunken RC Slab: x=0.00..0.95, y=0.00..0.15
    _add_hatch_rect(msp, 0.00, 0.00, 0.95, 0.15, "S-COLS", pattern="ANSI31", scale=0.14)
    _add_concrete_aggregates(msp, 0.00, 0.00, 0.95, 0.15, "S-COLS", density=18)
    # Left Masonry Wall: x=0.00..0.12, y=0.15..0.68
    _add_hatch_rect(msp, 0.00, 0.15, 0.12, 0.53, "A-WALL", pattern="ANSI31", scale=0.10, angle=90.0)
    # Cement plaster on wall: x=0.12..0.14, y=0.15..0.68
    _add_rect(msp, 0.12, 0.15, 0.02, 0.53, "A-WALL", lw=18, as_lines=True)

    # 5x5cm Sand-cement fillet cove at wall-slab corner
    fillet = [(0.14, 0.15), (0.19, 0.15), (0.14, 0.20)]
    _add_hatch_poly(msp, fillet, "A-FLR", pattern="ANSI37", scale=0.06)
    _add_poly_lines(msp, fillet, "A-FLR", lw=18, closed=True)

    # 2-Coat Cementitious/Bitumen Waterproofing Membrane (continuous + 30cm upturn to y=0.45)
    wp_pts = [(0.145, 0.45), (0.145, 0.202), (0.192, 0.155), (0.95, 0.155)]
    msp.add_lwpolyline(wp_pts, close=False, dxfattribs={"layer": "A-PLMB", "lineweight": 40})
    wp_pts2 = [(0.151, 0.45), (0.151, 0.205), (0.195, 0.161), (0.95, 0.161)]
    msp.add_lwpolyline(wp_pts2, close=False, dxfattribs={"layer": "A-PLMB", "lineweight": 20})

    # Protective Screed & 2% Slope Mortar Bed toward floor drain (x=0.82)
    # At x=0.155 top is y=0.255; slopes 2% down to y=0.240 at x=0.82
    screed_pts = [(0.155, 0.165), (0.78, 0.165), (0.78, 0.240), (0.155, 0.255)]
    _add_hatch_poly(msp, screed_pts, "A-FLR", pattern="DOTS", scale=0.08)
    _add_poly_lines(msp, screed_pts, "A-FLR", lw=18, closed=True)

    # C2TE Adhesive + 10mm Porcelain Floor Tile
    tile_pts = [(0.165, 0.262), (0.78, 0.247), (0.78, 0.258), (0.165, 0.273)]
    _add_hatch_poly(msp, tile_pts, "A-FLR", pattern="ANSI31", scale=0.05)
    _add_poly_lines(msp, tile_pts, "A-FLR", lw=20, closed=True)
    # Porcelain continuation right of drain
    _add_hatch_rect(msp, 0.87, 0.165, 0.08, 0.075, "A-FLR", pattern="DOTS", scale=0.08)
    _add_hatch_rect(msp, 0.87, 0.247, 0.08, 0.012, "A-FLR", pattern="ANSI31", scale=0.05)

    # Wall Porcelain Cladding over upturn (x=0.155..0.172, y=0.273..0.68)
    _add_hatch_rect(msp, 0.155, 0.273, 0.016, 0.407, "A-FLR", pattern="ANSI31", scale=0.06, angle=45.0)
    # Silicone perimeter bead at floor-wall corner
    msp.add_circle((0.174, 0.276), 0.006, dxfattribs={"layer": "A-PLMB", "lineweight": 20})

    # Stainless Floor Drain Trap & UPVC 50mm Outlet Pipe
    _add_rect(msp, 0.78, 0.235, 0.09, 0.024, "A-PLMB", lw=25)
    _add_rect(msp, 0.80, 0.165, 0.05, 0.070, "A-PLMB", lw=20)
    msp.add_line((0.825, 0.165), (0.825, 0.09), dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    msp.add_line((0.825, 0.09), (0.95, 0.09), dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    msp.add_line((0.845, 0.165), (0.845, 0.115), dxfattribs={"layer": "A-PLMB", "lineweight": 20})
    msp.add_line((0.845, 0.115), (0.95, 0.115), dxfattribs={"layer": "A-PLMB", "lineweight": 20})

    # Slope arrow
    msp.add_line((0.36, 0.305), (0.64, 0.295), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
    msp.add_line((0.60, 0.308), (0.64, 0.295), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
    msp.add_line((0.60, 0.285), (0.64, 0.295), dxfattribs={"layer": "A-ANNO", "lineweight": 18})
    _add_text(msp, "SLOPE 2.0% TO DRAIN", 0.50, 0.325, 0.017, "A-ANNO")

    # Break lines
    _add_break_line(msp, (-0.02, 0.68), (0.19, 0.68), "A-ANNO")
    _add_break_line(msp, (0.95, -0.02), (0.95, 0.30), "A-ANNO")

    # Dimensions
    _add_dim_v(msp, 0.15, 0.45, 0.00, -0.09, "30 cm UPTURN", text_h=0.018)
    _add_dim_v(msp, 0.15, 0.27, 0.00, -0.17, "12 cm DROP", text_h=0.018)
    _add_dim_v(msp, 0.00, 0.15, 0.00, -0.09, "15 cm SLAB", text_h=0.018)

    # Aligned right-side leader callouts
    lx = 1.02
    _add_leader(msp, (0.163, 0.58), (lx, 0.62), "10mm PORCELAIN WALL TILE + C2TE ADHESIVE", 0.016)
    _add_leader(msp, (0.148, 0.42), (lx, 0.54), "2-COAT CEMENTITIOUS/BITUMEN WP (30cm UPTURN)", 0.016)
    _add_leader(msp, (0.174, 0.276), (lx, 0.46), "ANTI-FUNGAL NEUTRAL SILICONE SEALANT", 0.016)
    _add_leader(msp, (0.50, 0.258), (lx, 0.38), "10mm MATTE PORCELAIN FLOOR TILE (R10)", 0.016)
    _add_leader(msp, (0.50, 0.210), (lx, 0.30), "PROTECTIVE SCREED + 2% SLOPE MORTAR BED", 0.016)
    _add_leader(msp, (0.165, 0.175), (lx, 0.22), "5x5cm SAND-CEMENT FILLET COVE", 0.016)
    _add_leader(msp, (0.825, 0.245), (lx, 0.14), "SS 304 FLOOR DRAIN TRAP + UPVC 50mm OUTLET", 0.016)
    _add_leader(msp, (0.60, 0.075), (lx, 0.06), "SUNKEN RC STRUCTURAL SLAB (15cm)", 0.016)

    return _add_detail_sheet_frame(
        msp, -0.25, -0.18, 1.72, 0.78,
        "DET-WP-01",
        "Bathroom Waterproofing & Floor Drain Section",
        "1:5",
        "QA: MANDATORY 48-HR STANDING WATER FLOOD TEST PRIOR TO SCREED | CONTINUOUS 30cm WALL UPTURN",
    )


def _detail_gyp_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-GYP-01: Suspended Gypsum Board + 2cm Shadow Gap + Hidden LED Cove Lip."""
    msp = doc.modelspace()
    # Structural RC Ceiling Slab: x=0.00..0.95, y=0.58..0.72
    _add_hatch_rect(msp, 0.00, 0.58, 0.95, 0.14, "S-COLS", pattern="ANSI31", scale=0.14)
    _add_concrete_aggregates(msp, 0.00, 0.58, 0.95, 0.14, "S-COLS", density=16)
    # Left Masonry Wall + Plaster: x=0.00..0.14, y=0.08..0.58
    _add_hatch_rect(msp, 0.00, 0.08, 0.12, 0.50, "A-WALL", pattern="ANSI31", scale=0.10, angle=90.0)
    _add_rect(msp, 0.12, 0.08, 0.02, 0.50, "A-WALL", lw=18, as_lines=True)

    # Upper ceiling soffit skim coat (y=0.568..0.58)
    _add_rect(msp, 0.14, 0.568, 0.81, 0.012, "A-CEIL", lw=15)

    # Threaded suspension rods + galvanized C/U framing channels
    for rx in (0.38, 0.76):
        msp.add_line((rx, 0.58), (rx, 0.36), dxfattribs={"layer": "A-CEIL", "lineweight": 20})
        _add_rect(msp, rx - 0.02, 0.355, 0.04, 0.035, "A-CEIL", lw=20)  # C-channel
    # Horizontal carrier channel linking drop ceiling
    _add_rect(msp, 0.17, 0.335, 0.78, 0.020, "A-CEIL", lw=18)

    # 2cm Aluminum Shadow-Gap L-Bead at wall (x=0.14..0.16 gap, bead sits at x=0.16)
    shadow_bead = [(0.14, 0.36), (0.14, 0.34), (0.16, 0.34), (0.16, 0.322), (0.185, 0.322)]
    msp.add_lwpolyline(shadow_bead, close=False, dxfattribs={"layer": "A-CEIL", "lineweight": 30})

    # Suspended 12.5mm Gypsum Board Soffit (x=0.16..0.52) with 15cm drop recess
    _add_hatch_rect(msp, 0.16, 0.322, 0.36, 0.013, "A-CEIL", pattern="DOTS", scale=0.05)

    # Cove Vertical Bulkhead + 15cm Cove Pocket + 5cm Upstand Lip (x=0.52..0.67)
    # Main lowered gypsum ceiling right of cove starts at x=0.67, y=0.322..0.335
    # Recessed cove soffit at y=0.472..0.485 (15cm above lowered ceiling)
    _add_hatch_rect(msp, 0.52, 0.322, 0.013, 0.163, "A-CEIL", pattern="DOTS", scale=0.05)  # Left riser
    _add_hatch_rect(msp, 0.52, 0.472, 0.25, 0.013, "A-CEIL", pattern="DOTS", scale=0.05)   # Upper cove top
    # Lowered cove bottom shelf extending left into pocket + 5cm upstand lip
    _add_hatch_rect(msp, 0.60, 0.322, 0.35, 0.013, "A-CEIL", pattern="DOTS", scale=0.05)
    _add_hatch_rect(msp, 0.60, 0.335, 0.013, 0.050, "A-CEIL", pattern="DOTS", scale=0.05)  # 5cm LED lip!

    # Anodized Aluminum 45-deg COB LED Profile + Diffuser tucked behind 5cm lip
    _add_hatch_rect(msp, 0.625, 0.336, 0.022, 0.016, "A-ELEC", solid_color=40)
    # Indirect light wash rays (dashed)
    for lx2, ly2 in ((0.55, 0.47), (0.61, 0.47), (0.68, 0.47)):
        msp.add_line((0.636, 0.354), (lx2, ly2), dxfattribs={"layer": "A-ELEC", "lineweight": 15, "linetype": "DASHED"})

    # Break lines
    _add_break_line(msp, (-0.02, 0.08), (0.18, 0.08), "A-ANNO")
    _add_break_line(msp, (0.95, 0.28), (0.95, 0.74), "A-ANNO")

    # Dimensions
    _add_dim_h(msp, 0.14, 0.16, 0.32, 0.24, "2cm", text_h=0.016)
    _add_dim_h(msp, 0.52, 0.67, 0.32, 0.24, "15 cm COVE", text_h=0.016)
    _add_dim_v(msp, 0.322, 0.472, 0.52, 0.45, "15cm", text_h=0.015)
    _add_dim_v(msp, 0.335, 0.385, 0.60, 0.69, "5cm LIP", text_h=0.015)
    _add_dim_v(msp, 0.322, 0.580, 0.00, -0.09, "26 cm PLENUM", text_h=0.017)

    # Leader Callouts
    lx = 1.02
    _add_leader(msp, (0.65, 0.65), (lx, 0.66), "RC STRUCTURAL CEILING SLAB", 0.016)
    _add_leader(msp, (0.76, 0.50), (lx, 0.57), "M8 GALVANIZED THREADED HANGER ROD", 0.016)
    _add_leader(msp, (0.70, 0.478), (lx, 0.48), "UPPER COVE SOFFIT (12.5mm KNAUF GYPSUM)", 0.016)
    _add_leader(msp, (0.636, 0.344), (lx, 0.39), "24V COB LED STRIP IN ALUM. PROFILE (2700K)", 0.016)
    _add_leader(msp, (0.606, 0.375), (lx, 0.30), "5cm GYPSUM UPSTAND LIP (NO LED SIGHTLINE)", 0.016)
    _add_leader(msp, (0.76, 0.365), (lx, 0.21), "0.6mm GALVANIZED C/U METAL FRAMING", 0.016)
    _add_leader(msp, (0.15, 0.34), (lx, 0.12), "2cm ALUMINUM SHADOW-GAP L-BEAD REVEAL", 0.016)

    return _add_detail_sheet_frame(
        msp, -0.18, -0.14, 1.72, 0.80,
        "DET-GYP-01",
        "Gypsum Board Shadow Gap & Hidden LED Cove Section",
        "1:5",
        "QA: ZERO DIRECT LED DIODE SIGHTLINE FROM EYE LEVEL | ACCESSIBLE 24V DRIVER RECESS | Q4 SKIM FINISH",
    )


def _detail_flr_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-FLR-01: Flush Aluminum T-Profile Transition Between Porcelain & Parquet/HDF (Scale 1:2)."""
    msp = doc.modelspace()
    # Base RC Subfloor Slab: x=0.00..0.50, y=0.00..0.06
    _add_hatch_rect(msp, 0.00, 0.00, 0.50, 0.06, "S-COLS", pattern="ANSI31", scale=0.05)
    _add_concrete_aggregates(msp, 0.00, 0.00, 0.50, 0.06, "S-COLS", density=12)

    # Stepped Laser-Leveled Screed so Porcelain (10+8=18mm) & Parquet (12+3=15mm) finish FLUSH at y=0.118
    # Left screed (under porcelain): y=0.060..0.100 (40mm)
    _add_hatch_rect(msp, 0.00, 0.060, 0.246, 0.040, "A-FLR", pattern="DOTS", scale=0.04)
    # Right screed (under parquet, 3mm higher!): y=0.060..0.103 (43mm)
    _add_hatch_rect(msp, 0.254, 0.060, 0.246, 0.043, "A-FLR", pattern="DOTS", scale=0.04)

    # Left: 8mm C2TE Adhesive (0.100..0.108) + 10mm Porcelain Tile (0.108..0.118)
    _add_hatch_rect(msp, 0.00, 0.100, 0.246, 0.008, "A-WALL", pattern="ANSI37", scale=0.025)
    _add_hatch_rect(msp, 0.00, 0.108, 0.246, 0.010, "A-FLR", pattern="ANSI31", scale=0.03)

    # Right: 3mm Acoustic PE Underlay (0.103..0.106) + 12mm Engineered Oak/HDF Parquet (0.106..0.118)
    _add_rect(msp, 0.254, 0.103, 0.246, 0.003, "A-PLMB", lw=18)
    _add_hatch_rect(msp, 0.254, 0.106, 0.246, 0.012, "A-DOOR", pattern="ANSI31", scale=0.035, angle=90.0)

    # Center: 8mm Expansion Joint (x=0.246..0.254) + Flush Anodized Aluminum / Brass T-Profile
    t_prof = [
        (0.244, 0.118), (0.256, 0.118), (0.256, 0.120),
        (0.244, 0.120),
    ]
    _add_hatch_poly(msp, t_prof, "A-ANNO", solid_color=7)
    t_stem = [(0.2485, 0.102), (0.2515, 0.102), (0.2515, 0.118), (0.2485, 0.118)]
    _add_hatch_poly(msp, t_stem, "A-ANNO", solid_color=7)
    # Flexible PU sealant bed under stem
    _add_rect(msp, 0.246, 0.100, 0.008, 0.006, "A-PLMB", lw=15)

    # Reference Closed Door Leaf Centerline directly above T-profile!
    msp.add_line((0.250, 0.128), (0.250, 0.220), dxfattribs={"layer": "A-DOOR", "lineweight": 15, "linetype": "DASHED"})
    _add_rect(msp, 0.228, 0.132, 0.044, 0.075, "A-DOOR", lw=18, linetype="DASHED")
    _add_text(msp, "DOOR CL", 0.250, 0.230, 0.010, "A-DOOR")

    # Flush FFL Datum Line
    msp.add_line((-0.02, 0.118), (0.52, 0.118), dxfattribs={"layer": "A-DIMS", "lineweight": 13, "linetype": "DASHED"})
    _add_text(msp, "FFL ±0.00 (FLUSH)", 0.06, 0.130, 0.009, "A-DIMS")

    # Break lines
    _add_break_line(msp, (0.00, -0.01), (0.00, 0.13), "A-ANNO", amp=0.008)
    _add_break_line(msp, (0.50, -0.01), (0.50, 0.13), "A-ANNO", amp=0.008)

    # Dimensions
    _add_dim_h(msp, 0.246, 0.254, 0.120, 0.155, "8mm GAP", text_h=0.009)
    _add_dim_v(msp, 0.108, 0.118, 0.00, -0.04, "10mm", text_h=0.009)
    _add_dim_v(msp, 0.106, 0.118, 0.50, 0.54, "12mm", text_h=0.009)

    # Leader Callouts
    lx = 0.59
    _add_leader(msp, (0.250, 0.119), (lx, 0.210), "FLUSH ALUM./BRASS T-PROFILE (8mm CAP)", 0.009, shelf=0.02)
    _add_leader(msp, (0.370, 0.112), (lx, 0.175), "12mm ENGINEERED OAK PARQUET / HDF", 0.009, shelf=0.02)
    _add_leader(msp, (0.370, 0.104), (lx, 0.140), "3mm ACOUSTIC PE FOAM UNDERLAY", 0.009, shelf=0.02)
    _add_leader(msp, (0.120, 0.113), (lx, 0.105), "10mm PORCELAIN + 8mm C2TE ADHESIVE", 0.009, shelf=0.02)
    _add_leader(msp, (0.380, 0.082), (lx, 0.070), "STEPPED LASER-LEVELED SCREED (+3mm)", 0.009, shelf=0.02)
    _add_leader(msp, (0.300, 0.030), (lx, 0.035), "RC STRUCTURAL SUBFLOOR SLAB", 0.009, shelf=0.02)

    return _add_detail_sheet_frame(
        msp, -0.10, -0.08, 0.96, 0.27,
        "DET-FLR-01",
        "Porcelain to Parquet Flush Transition Profile",
        "1:2",
        "QA: ZERO TRIP LIP (<1mm FLUSHNESS) | JOINT ALIGNED STRICTLY UNDER CLOSED DOOR CENTERLINE",
    )


def _detail_str_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-STR-01: Marble Stair Tread & Riser Section with Anti-Slip Groove + Recessed LED Strip."""
    msp = doc.modelspace()
    # Two RC structural stair steps (tread=0.30, riser=0.165)
    rc_pts = [
        (0.00, 0.00), (0.32, 0.00), (0.62, 0.165), (0.76, 0.242),
        (0.76, 0.355), (0.60, 0.355), (0.60, 0.290), (0.32, 0.290),
        (0.32, 0.125), (0.00, 0.125),
    ]
    _add_hatch_poly(msp, rc_pts, "S-COLS", pattern="ANSI31", scale=0.12)
    _add_poly_lines(msp, rc_pts, "S-COLS", lw=30, closed=True)

    # Lower tread (y=0.150..0.180, x=0.00..0.32) + mortar bed (0.125..0.150)
    _add_hatch_rect(msp, 0.00, 0.125, 0.32, 0.025, "A-FLR", pattern="DOTS", scale=0.05)
    _add_hatch_rect(msp, 0.00, 0.150, 0.32, 0.030, "A-WALL", pattern="ANSI31", scale=0.06, angle=45.0)

    # Riser marble (20mm thick: x=0.300..0.320, y=0.180..0.315) + mortar behind (0.320..0.340)
    _add_hatch_rect(msp, 0.320, 0.180, 0.020, 0.135, "A-FLR", pattern="DOTS", scale=0.05)
    _add_hatch_rect(msp, 0.300, 0.180, 0.020, 0.135, "A-WALL", pattern="ANSI31", scale=0.06, angle=45.0)

    # Upper marble tread (30mm thick: y=0.315..0.345, x=0.275..0.600 -> 2.5cm nosing overhang past riser!)
    _add_hatch_rect(msp, 0.320, 0.290, 0.280, 0.025, "A-FLR", pattern="DOTS", scale=0.05)
    _add_hatch_rect(msp, 0.275, 0.315, 0.325, 0.030, "A-WALL", pattern="ANSI31", scale=0.06, angle=45.0)

    # Upper second riser stub
    _add_hatch_rect(msp, 0.600, 0.345, 0.020, 0.110, "A-WALL", pattern="ANSI31", scale=0.06, angle=45.0)

    # Two milled anti-slip grooves (3x3mm) near front nosing of upper tread
    for gx in (0.298, 0.312):
        _add_hatch_rect(msp, gx, 0.341, 0.004, 0.004, "A-ANNO", solid_color=7)

    # Recessed 15x10mm Aluminum LED Channel milled into underside of nosing overhang (x=0.283..0.298, y=0.308..0.318)
    _add_hatch_rect(msp, 0.283, 0.310, 0.014, 0.010, "A-ELEC", solid_color=40)
    # Downward grazing LED rays washing marble riser
    for rx, ry in ((0.295, 0.195), (0.275, 0.215), (0.255, 0.235)):
        msp.add_line((0.290, 0.309), (rx, ry), dxfattribs={"layer": "A-ELEC", "lineweight": 15, "linetype": "DASHED"})

    # Break lines
    _add_break_line(msp, (0.00, -0.02), (0.00, 0.20), "A-ANNO")
    _add_break_line(msp, (0.76, 0.22), (0.76, 0.46), "A-ANNO")

    # Dimensions
    _add_dim_h(msp, 0.275, 0.600, 0.355, 0.430, "30 cm TREAD (+2.5cm NOSING)", text_h=0.015)
    _add_dim_h(msp, 0.275, 0.300, 0.345, 0.390, "2.5cm", text_h=0.013)
    _add_dim_v(msp, 0.180, 0.345, 0.275, 0.190, "16.5 cm RISER", text_h=0.015)
    _add_dim_v(msp, 0.315, 0.345, 0.620, 0.690, "3cm", text_h=0.014)

    # Leader callouts
    lx = 0.84
    _add_leader(msp, (0.305, 0.345), (lx, 0.430), "2x3mm MILLED ANTI-SLIP GROOVES", 0.014)
    _add_leader(msp, (0.460, 0.330), (lx, 0.365), "30mm HONED MARBLE TREAD (GALALA/CALACATTA)", 0.014)
    _add_leader(msp, (0.290, 0.314), (lx, 0.300), "RECESSED 2700K DIFFUSED COB LED PROFILE", 0.014)
    _add_leader(msp, (0.310, 0.245), (lx, 0.235), "20mm MARBLE RISER + CEMENT ADHESIVE", 0.014)
    _add_leader(msp, (0.440, 0.302), (lx, 0.170), "25mm CEMENT MORTAR LEVELING BED", 0.014)
    _add_leader(msp, (0.480, 0.160), (lx, 0.105), "RC STRUCTURAL STAIR WAIST SLAB", 0.014)

    return _add_detail_sheet_frame(
        msp, -0.10, -0.13, 1.48, 0.52,
        "DET-STR-01",
        "Marble Stair Tread, Riser & Concealed LED Section",
        "1:5",
        "QA: RISER TOLERANCE +/-2mm ACROSS FLIGHT | PRE-ROUTE 24V LOW-VOLTAGE CONDUIT IN WALL",
    )


def _detail_win_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-WIN-01: Thermal-Break Double-Glazed Aluminum Window Sill & Drip Groove Section."""
    msp = doc.modelspace()
    # Exterior (left) -> Interior (right). Wall masonry: x=0.22..0.47 (25cm), y=0.00..0.28
    _add_hatch_rect(msp, 0.22, 0.00, 0.25, 0.28, "A-WALL", pattern="ANSI31", scale=0.10, angle=90.0)
    # Exterior render (2cm) & Interior plaster (2cm)
    _add_rect(msp, 0.20, 0.00, 0.02, 0.28, "A-WALL", lw=18, as_lines=True)
    _add_rect(msp, 0.47, 0.00, 0.02, 0.28, "A-WALL", lw=18, as_lines=True)

    # Sloped Natural Marble Exterior Window Sill (5% outward slope, 3cm overhang past x=0.20 -> x=0.17)
    sill_pts = [
        (0.17, 0.280), (0.185, 0.280), (0.185, 0.288), (0.195, 0.288), (0.195, 0.280),  # 1cm drip groove!
        (0.36, 0.280), (0.36, 0.312), (0.17, 0.302),
    ]
    _add_hatch_poly(msp, sill_pts, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_poly_lines(msp, sill_pts, "A-FLR", lw=20, closed=True)

    # Interior marble sill board (level, x=0.38..0.50)
    _add_hatch_rect(msp, 0.38, 0.285, 0.12, 0.025, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)

    # Waterproof EPDM sill tape + PU foam thermal seal under frame
    msp.add_lwpolyline([(0.34, 0.312), (0.36, 0.312), (0.36, 0.345)], close=False,
                       dxfattribs={"layer": "A-PLMB", "lineweight": 30})
    _add_insulation_batt(msp, 0.315, 0.285, 0.065, 0.025, "A-ANNO", vertical=False, cycles=6)

    # Thermal-Break Aluminum Frame Bottom Sill Section (x=0.305..0.385, y=0.312..0.385)
    # Outer aluminum shell + Polyamide thermal break core + Inner aluminum shell
    _add_rect(msp, 0.305, 0.312, 0.030, 0.068, "A-WIND", lw=25)
    _add_hatch_rect(msp, 0.335, 0.316, 0.018, 0.060, "A-ANNO", solid_color=8)  # Polyamide thermal break
    _add_rect(msp, 0.353, 0.312, 0.032, 0.068, "A-WIND", lw=25)
    # Sash frame above
    _add_rect(msp, 0.315, 0.380, 0.060, 0.045, "A-WIND", lw=20)

    # 24mm Double-Glazed IGU (6mm Low-E + 12mm Argon + 6mm Clear): x=0.333..0.357, y=0.415..0.64
    _add_hatch_rect(msp, 0.333, 0.415, 0.006, 0.225, "A-WIND", solid_color=4)
    _add_rect(msp, 0.339, 0.415, 0.012, 0.225, "A-WIND", lw=13)  # Argon cavity
    _add_hatch_rect(msp, 0.351, 0.415, 0.006, 0.225, "A-WIND", solid_color=4)

    # Exterior/Interior labels & Break lines
    _add_text(msp, "EXTERIOR", 0.10, 0.54, 0.018, "A-ANNO")
    _add_text(msp, "INTERIOR", 0.54, 0.54, 0.018, "A-ANNO")
    _add_break_line(msp, (0.18, 0.00), (0.51, 0.00), "A-ANNO")
    _add_break_line(msp, (0.31, 0.64), (0.38, 0.64), "A-ANNO")

    # Dimensions
    _add_dim_h(msp, 0.22, 0.47, 0.00, -0.06, "25 cm MASONRY WALL", text_h=0.015)
    _add_dim_h(msp, 0.17, 0.20, 0.28, 0.21, "3cm", text_h=0.013)
    _add_dim_h(msp, 0.333, 0.357, 0.64, 0.68, "24mm IGU", text_h=0.014)

    # Leader Callouts
    lx = 0.62
    _add_leader(msp, (0.345, 0.58), (lx, 0.60), "24mm DBL GLAZED IGU (6 LOW-E + 12 ARGON + 6)", 0.014)
    _add_leader(msp, (0.344, 0.35), (lx, 0.51), "POLYAMIDE THERMAL-BREAK ALUMINUM FRAME", 0.014)
    _add_leader(msp, (0.360, 0.32), (lx, 0.42), "EPDM SILL TAPE + PU FOAM + WEATHER SILICONE", 0.014)
    _add_leader(msp, (0.240, 0.305), (lx, 0.33), "SLOPED MARBLE SILL (5% OUTWARD FALL)", 0.014)
    _add_leader(msp, (0.190, 0.282), (lx, 0.24), "10x8mm UNDERSIDE RAINWATER DRIP GROOVE", 0.014)
    _add_leader(msp, (0.440, 0.298), (lx, 0.15), "25mm INTERIOR HONED MARBLE SILL", 0.014)
    _add_leader(msp, (0.340, 0.14), (lx, 0.06), "25cm EXTERIOR BLOCK WALL + RENDER/PLASTER", 0.014)

    return _add_detail_sheet_frame(
        msp, -0.04, -0.27, 1.48, 0.75,
        "DET-WIN-01",
        "Thermal-Break Aluminum Window Sill & Drip Section",
        "1:5",
        "QA: VERIFY UNBLOCKED WEEP SLOTS | THREE-LAYER PERIMETER SEAL (FOAM + SILICONE + ACRYLIC)",
    )


def _detail_hvac_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-HVAC-01: Concealed Ducted AC Drop (40cm) + Linear Slot Diffuser + Access Hatch (Scale 1:10)."""
    msp = doc.modelspace()
    # Structural RC Slab: x=0.00..2.10, y=1.10..1.28
    _add_hatch_rect(msp, 0.00, 1.10, 2.10, 0.18, "S-COLS", pattern="ANSI31", scale=0.22)
    _add_concrete_aggregates(msp, 0.00, 1.10, 2.10, 0.18, "S-COLS", density=20)
    # Left Corridor/Service Wall: x=0.00..0.15, y=0.20..1.10
    _add_hatch_rect(msp, 0.00, 0.20, 0.15, 0.90, "A-WALL", pattern="ANSI31", scale=0.16, angle=90.0)

    # Dropped Gypsum AC Soffit (40cm drop -> y=0.70 from slab soffit y=1.10), extends to x=1.55
    _add_hatch_rect(msp, 0.15, 0.68, 1.40, 0.02, "A-CEIL", pattern="DOTS", scale=0.08)
    # Vertical bulkhead rising to higher main room gypsum ceiling (y=0.95)
    _add_hatch_rect(msp, 1.53, 0.70, 0.02, 0.27, "A-CEIL", pattern="DOTS", scale=0.08)
    _add_hatch_rect(msp, 1.55, 0.95, 0.55, 0.02, "A-CEIL", pattern="DOTS", scale=0.08)

    # Concealed Ducted FCU Unit suspended on vibration-isolated threaded rods
    fcu_x, fcu_y, fcu_w, fcu_h = 0.28, 0.79, 0.64, 0.23
    _add_rect(msp, fcu_x, fcu_y, fcu_w, fcu_h, "A-PLMB", lw=30)
    msp.add_line((fcu_x, fcu_y), (fcu_x + fcu_w, fcu_y + fcu_h), dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    msp.add_line((fcu_x, fcu_y + fcu_h), (fcu_x + fcu_w, fcu_y), dxfattribs={"layer": "A-PLMB", "lineweight": 15})
    _add_text(msp, "FCU", fcu_x + fcu_w * 0.5, fcu_y + fcu_h * 0.5, 0.045, "A-PLMB")
    # Suspension rods with rubber vibration isolators
    for rx in (0.34, 0.86):
        msp.add_line((rx, 1.10), (rx, 1.02), dxfattribs={"layer": "A-CEIL", "lineweight": 20})
        _add_rect(msp, rx - 0.02, 1.02, 0.04, 0.02, "A-ELEC", lw=18)

    # Condensate Drain Pipe (sloped 1% left to shaft)
    msp.add_line((0.28, 0.81), (0.15, 0.79), dxfattribs={"layer": "A-PLMB", "lineweight": 25})
    msp.add_line((0.28, 0.83), (0.15, 0.81), dxfattribs={"layer": "A-PLMB", "lineweight": 25})

    # Insulated Supply Duct + Matte-Black Lined Sheet-Metal Plenum Box
    _add_rect(msp, 0.92, 0.83, 0.42, 0.14, "A-PLMB", lw=20)
    _add_insulation_batt(msp, 0.92, 0.97, 0.42, 0.03, "A-WALL", vertical=False, cycles=8)
    _add_insulation_batt(msp, 0.92, 0.80, 0.42, 0.03, "A-WALL", vertical=False, cycles=8)
    # Plenum box feeding Linear Slot Diffuser at bulkhead face (x=1.53)
    _add_rect(msp, 1.34, 0.75, 0.19, 0.22, "A-PLMB", lw=25)
    _add_hatch_rect(msp, 1.52, 0.77, 0.035, 0.12, "A-ANNO", solid_color=7)  # Linear Slot Diffuser

    # Supply Airflow Arrows into Room
    for ay in (0.80, 0.86):
        msp.add_line((1.58, ay), (1.92, ay), dxfattribs={"layer": "A-WIND", "lineweight": 20})
        msp.add_line((1.85, ay + 0.025), (1.92, ay), dxfattribs={"layer": "A-WIND", "lineweight": 20})
        msp.add_line((1.85, ay - 0.025), (1.92, ay), dxfattribs={"layer": "A-WIND", "lineweight": 20})
    _add_text(msp, "SUPPLY AIRFLOW", 1.76, 0.74, 0.030, "A-WIND")

    # 60x60cm Flush Push-Latch Gypsum-Infill Maintenance Access Hatch directly below FCU!
    _add_rect(msp, 0.30, 0.665, 0.60, 0.035, "A-DOOR", lw=25)
    msp.add_line((0.30, 0.665), (0.30, 0.46), dxfattribs={"layer": "A-DOOR", "lineweight": 15, "linetype": "DASHED"})
    msp.add_arc((0.30, 0.665), radius=0.22, start_angle=270.0, end_angle=360.0,
                dxfattribs={"layer": "A-DOOR", "lineweight": 15, "linetype": "DASHED"})
    _add_text(msp, "60x60 ACCESS HATCH", 0.60, 0.61, 0.028, "A-DOOR")

    # Break lines
    _add_break_line(msp, (-0.04, 0.20), (0.20, 0.20), "A-ANNO", amp=0.025)
    _add_break_line(msp, (2.10, 0.88), (2.10, 1.32), "A-ANNO", amp=0.025)

    # Dimensions
    _add_dim_v(msp, 0.70, 1.10, 0.00, -0.14, "40 cm SOFFIT DROP", text_h=0.034)
    _add_dim_h(msp, 0.30, 0.90, 0.665, 0.40, "60 cm HATCH", text_h=0.032)
    _add_dim_v(msp, 0.97, 1.10, 2.10, 2.22, "13cm", text_h=0.030)

    # Leader Callouts
    lx = 2.34
    _add_leader(msp, (1.40, 1.19), (lx, 1.22), "RC STRUCTURAL SLAB", 0.030, shelf=0.06)
    _add_leader(msp, (0.86, 1.04), (lx, 1.07), "VIBRATION-ISOLATED HANGER RODS", 0.030, shelf=0.06)
    _add_leader(msp, (1.12, 0.98), (lx, 0.92), "INSULATED SUPPLY DUCT + PLENUM", 0.030, shelf=0.06)
    _add_leader(msp, (1.54, 0.83), (lx, 0.77), "FRAMELESS LINEAR SLOT DIFFUSER", 0.030, shelf=0.06)
    _add_leader(msp, (0.60, 0.88), (lx, 0.62), "CONCEALED DUCTED AC FCU UNIT", 0.030, shelf=0.06)
    _add_leader(msp, (0.22, 0.80), (lx, 0.47), "SLOPED CONDENSATE DRAIN PIPE", 0.030, shelf=0.06)
    _add_leader(msp, (0.72, 0.68), (lx, 0.32), "60x60 FLUSH MAINTENANCE HATCH", 0.030, shelf=0.06)

    return _add_detail_sheet_frame(
        msp, -0.28, -0.05, 3.60, 1.42,
        "DET-HVAC-01",
        "Concealed Ducted AC Soffit, Linear Diffuser & Hatch",
        "1:10",
        "QA: WATER-TEST CONDENSATE DRAIN BEFORE CLOSING CEILING | LINE PLENUM MATTE BLACK",
    )


def _detail_cur_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-CUR-01: Recessed Double Curtain Pelmet Box (20x15cm) with Indirect LED Strip."""
    msp = doc.modelspace()
    # Structural RC Ceiling Slab: x=0.00..0.85, y=0.55..0.68
    _add_hatch_rect(msp, 0.00, 0.55, 0.85, 0.13, "S-COLS", pattern="ANSI31", scale=0.12)
    _add_concrete_aggregates(msp, 0.00, 0.55, 0.85, 0.13, "S-COLS", density=14)
    # Exterior Wall & Window Head on left: x=0.00..0.14
    _add_hatch_rect(msp, 0.00, 0.36, 0.14, 0.19, "A-WALL", pattern="ANSI31", scale=0.09, angle=90.0)
    # Window head frame & glazing below y=0.36
    _add_rect(msp, 0.03, 0.31, 0.08, 0.05, "A-WIND", lw=20)
    _add_rect(msp, 0.058, 0.08, 0.024, 0.23, "A-WIND", lw=18)

    # 18mm Solid Plywood Backing Strip anchored to RC slab soffit (x=0.14..0.34, y=0.532..0.550)
    _add_hatch_rect(msp, 0.14, 0.532, 0.20, 0.018, "A-DOOR", pattern="ANSI31", scale=0.05, angle=45.0)

    # Dual Curtain Tracks (Blackout track @ x=0.19, Sheer track @ x=0.29)
    for tx, lbl in ((0.19, "BLACKOUT"), (0.29, "SHEER")):
        _add_hatch_rect(msp, tx - 0.012, 0.514, 0.024, 0.018, "A-ANNO", solid_color=7)
        # Schematic wavy curtain fabric hanging down
        c_pts = [(tx + 0.010 * math.sin(i * 1.4), 0.514 - i * 0.035) for i in range(13)]
        msp.add_lwpolyline(c_pts, close=False, dxfattribs={"layer": "A-FURN", "lineweight": 18})

    # Gypsum Ceiling Drop (15cm deep pelmet box: y=0.400 from slab y=0.550; box width 20cm: x=0.14..0.34)
    _add_hatch_rect(msp, 0.34, 0.400, 0.013, 0.150, "A-CEIL", pattern="DOTS", scale=0.05)  # Vertical pelmet fascia
    _add_hatch_rect(msp, 0.34, 0.387, 0.51, 0.013, "A-CEIL", pattern="DOTS", scale=0.05)   # Horizontal ceiling
    # Galvanized C/U framing & rod
    _add_rect(msp, 0.355, 0.400, 0.035, 0.045, "A-CEIL", lw=20)
    _add_rect(msp, 0.62, 0.400, 0.040, 0.035, "A-CEIL", lw=20)
    msp.add_line((0.64, 0.435), (0.64, 0.550), dxfattribs={"layer": "A-CEIL", "lineweight": 18})

    # Indirect LED Aluminum Profile tucked inside pelmet box (offset 5cm from fascia lip)
    _add_hatch_rect(msp, 0.315, 0.425, 0.022, 0.016, "A-ELEC", solid_color=40)
    for dy_t in (0.34, 0.25, 0.16):
        msp.add_line((0.320, 0.425), (0.295, dy_t), dxfattribs={"layer": "A-ELEC", "lineweight": 15, "linetype": "DASHED"})

    # Break lines
    _add_break_line(msp, (-0.02, 0.08), (0.12, 0.08), "A-ANNO")
    _add_break_line(msp, (0.85, 0.35), (0.85, 0.70), "A-ANNO")

    # Dimensions
    _add_dim_h(msp, 0.14, 0.34, 0.55, 0.73, "20 cm BOX WIDTH", text_h=0.016)
    _add_dim_v(msp, 0.400, 0.550, 0.34, 0.44, "15 cm DEPTH", text_h=0.015)

    # Leader Callouts
    lx = 0.92
    _add_leader(msp, (0.50, 0.61), (lx, 0.64), "RC STRUCTURAL CEILING SLAB", 0.015)
    _add_leader(msp, (0.24, 0.541), (lx, 0.55), "18mm SOLID PLYWOOD TRACK BACKING", 0.015)
    _add_leader(msp, (0.29, 0.522), (lx, 0.46), "DOUBLE MOTORIZED CURTAIN TRACKS", 0.015)
    _add_leader(msp, (0.326, 0.433), (lx, 0.37), "RECESSED 2700K LED GRAZING SHEER", 0.015)
    _add_leader(msp, (0.55, 0.394), (lx, 0.28), "12.5mm GYPSUM CEILING + C/U FRAMING", 0.015)
    _add_leader(msp, (0.29, 0.24), (lx, 0.19), "SHEER + 100% BLACKOUT WAVE CURTAINS", 0.015)
    _add_leader(msp, (0.07, 0.22), (lx, 0.10), "EXTERIOR DOUBLE-GLAZED WINDOW HEAD", 0.015)

    return _add_detail_sheet_frame(
        msp, -0.08, -0.08, 1.56, 0.80,
        "DET-CUR-01",
        "Recessed Double Curtain Box (20x15cm) & LED Strip",
        "1:5",
        "QA: VERIFY WINDOW SASH CLEARANCE | SOLID WOOD BLOCKING FOR HEAVY TRACKS | 220V MOTOR SOCKET",
    )


def _detail_dr_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-DR-01: Concealed Aluminum Frame Flush Hidden Door Jamb (Horizontal Plan Section, Scale 1:2)."""
    msp = doc.modelspace()
    # Horizontal wall section on left (x=0.00..0.22, masonry y=0.015..0.135 = 12cm, total w/ plaster = 15cm)
    _add_hatch_rect(msp, 0.00, 0.015, 0.22, 0.120, "A-WALL", pattern="ANSI31", scale=0.045, angle=90.0)
    # 15mm Cement Plaster both faces
    _add_rect(msp, 0.00, 0.000, 0.22, 0.015, "A-WALL", lw=16, as_lines=True)
    _add_rect(msp, 0.00, 0.135, 0.22, 0.015, "A-WALL", lw=16, as_lines=True)

    # Fiberglass Anti-Crack Mesh Tape lapping frame flange into plaster (x=0.14..0.23)
    msp.add_line((0.14, 0.007), (0.235, 0.007), dxfattribs={"layer": "A-PLMB", "lineweight": 20, "linetype": "DASHED"})
    msp.add_line((0.14, 0.143), (0.235, 0.143), dxfattribs={"layer": "A-PLMB", "lineweight": 20, "linetype": "DASHED"})

    # Extruded Concealed Aluminum Sub-Frame (x=0.220..0.258)
    frame_pts = [
        (0.200, 0.002), (0.258, 0.002), (0.258, 0.048), (0.244, 0.048),
        (0.244, 0.148), (0.200, 0.148), (0.200, 0.138), (0.222, 0.138),
        (0.222, 0.012), (0.200, 0.012),
    ]
    _add_hatch_poly(msp, frame_pts, "A-ANNO", solid_color=8)
    _add_poly_lines(msp, frame_pts, "A-ANNO", lw=20, closed=True)

    # EPDM Acoustic Perimeter Gasket
    msp.add_circle((0.258, 0.048), 0.004, dxfattribs={"layer": "A-PLMB", "lineweight": 20})

    # 3mm Precision Shadow Reveal Gap: x=0.258..0.261!
    # 45mm Acoustic Solid-Core Flush Door Leaf (x=0.261..0.480, y=0.000..0.045 — 100% FLUSH with wall face y=0.000!)
    _add_hatch_rect(msp, 0.261, 0.000, 0.220, 0.045, "A-DOOR", pattern="ANSI31", scale=0.04, angle=45.0)
    # 3D Concealed Tectus Hinge Mortise Pocket
    _add_rect(msp, 0.246, 0.012, 0.036, 0.022, "A-ELEC", lw=20)

    # Flush Wall-to-Door Coplanar Datum Line
    msp.add_line((-0.02, 0.000), (0.50, 0.000), dxfattribs={"layer": "A-DIMS", "lineweight": 13, "linetype": "DASHED"})
    _add_text(msp, "COPLANAR FLUSH FACE", 0.36, -0.014, 0.009, "A-DIMS")

    # Door Swing Arc Hint (outward -Y)
    msp.add_arc((0.261, 0.000), radius=0.075, start_angle=270.0, end_angle=360.0,
                dxfattribs={"layer": "A-DOOR", "lineweight": 15, "linetype": "DASHED"})

    # Break lines
    _add_break_line(msp, (0.00, -0.01), (0.00, 0.16), "A-ANNO", amp=0.007)
    _add_break_line(msp, (0.481, -0.01), (0.481, 0.06), "A-ANNO", amp=0.007)

    # Dimensions
    _add_dim_v(msp, 0.000, 0.150, 0.00, -0.055, "15 cm WALL", text_h=0.009)
    _add_dim_v(msp, 0.000, 0.045, 0.481, 0.525, "45mm LEAF", text_h=0.009)
    _add_dim_h(msp, 0.258, 0.261, 0.045, 0.095, "3mm GAP", text_h=0.009)

    # Leader Callouts
    lx = 0.57
    _add_leader(msp, (0.180, 0.143), (lx, 0.195), "ALKALI-RESISTANT FIBERGLASS MESH TAPE", 0.009, shelf=0.02)
    _add_leader(msp, (0.232, 0.115), (lx, 0.160), "CONCEALED EXTRUDED ALUMINUM SUB-FRAME", 0.009, shelf=0.02)
    _add_leader(msp, (0.258, 0.048), (lx, 0.125), "EPDM ACOUSTIC PERIMETER SEAL", 0.009, shelf=0.02)
    _add_leader(msp, (0.264, 0.023), (lx, 0.090), "3D CONCEALED HINGE (TECTUS / SIMONSWERK)", 0.009, shelf=0.02)
    _add_leader(msp, (0.370, 0.022), (lx, 0.055), "45mm ACOUSTIC SOLID-CORE FLUSH LEAF", 0.009, shelf=0.02)
    _add_leader(msp, (0.110, 0.075), (lx, 0.020), "12cm MASONRY + 15mm PLASTER EACH SIDE", 0.009, shelf=0.02)

    return _add_detail_sheet_frame(
        msp, -0.10, -0.16, 0.96, 0.24,
        "DET-DR-01",
        "Concealed Aluminum Frame Flush Door Plan Section",
        "1:2",
        "QA: LASER-PLUMB SUB-FRAME PRIOR TO PLASTERING | UNIFORM 3mm PERIMETER SHADOW REVEAL",
    )


def _detail_bth_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-BTH-01: Waterproofed Recessed Shower Wall Niche with 2% Slope & IP67 LED Strip."""
    msp = doc.modelspace()
    # 25cm Masonry Wet Wall on left (x=0.00..0.25, y=0.00..0.85) with recessed pocket (x=0.13..0.25, y=0.25..0.60)
    # Draw lower, back, and upper wall sections around the 35cm high x 12cm deep niche
    _add_hatch_rect(msp, 0.00, 0.00, 0.25, 0.25, "A-WALL", pattern="ANSI31", scale=0.09, angle=90.0)
    _add_hatch_rect(msp, 0.00, 0.25, 0.13, 0.35, "A-WALL", pattern="ANSI31", scale=0.09, angle=90.0)
    _add_hatch_rect(msp, 0.00, 0.60, 0.25, 0.25, "A-WALL", pattern="ANSI31", scale=0.09, angle=90.0)

    # Continuous 2-Coat Waterproofing Membrane wrapping front wall + entire niche cavity!
    wp = [
        (0.255, 0.00), (0.255, 0.255), (0.135, 0.258), (0.135, 0.595), (0.255, 0.595), (0.255, 0.85),
    ]
    msp.add_lwpolyline(wp, close=False, dxfattribs={"layer": "A-PLMB", "lineweight": 35})

    # Front Wall 10mm Porcelain Cladding (lower & upper) with 45-deg Jolly Mitered edges
    low_wall = [(0.262, 0.00), (0.274, 0.00), (0.274, 0.258), (0.262, 0.270)]
    _add_hatch_poly(msp, low_wall, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_poly_lines(msp, low_wall, "A-FLR", lw=20, closed=True)

    up_wall = [(0.262, 0.580), (0.274, 0.592), (0.274, 0.85), (0.262, 0.85)]
    _add_hatch_poly(msp, up_wall, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_poly_lines(msp, up_wall, "A-FLR", lw=20, closed=True)

    # Back Niche Porcelain Slab
    _add_hatch_rect(msp, 0.142, 0.272, 0.012, 0.310, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)

    # Bottom Niche Shelf Porcelain with MANDATORY 2% OUTWARD SLOPE (y=0.276 at back -> y=0.270 at front!)
    bot_shelf = [(0.142, 0.264), (0.262, 0.258), (0.274, 0.258), (0.262, 0.270), (0.142, 0.276)]
    _add_hatch_poly(msp, bot_shelf, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_poly_lines(msp, bot_shelf, "A-FLR", lw=20, closed=True)

    # Top Niche Soffit Porcelain + Recessed IP67 Aluminum LED Channel at front lip
    top_soffit = [(0.142, 0.580), (0.232, 0.580), (0.232, 0.592), (0.142, 0.592)]
    _add_hatch_poly(msp, top_soffit, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_poly_lines(msp, top_soffit, "A-FLR", lw=20, closed=True)
    # IP67 LED Profile tucked at x=0.234..0.258, y=0.578..0.592
    _add_hatch_rect(msp, 0.235, 0.578, 0.022, 0.014, "A-ELEC", solid_color=40)
    # Downward LED light wash inside niche
    for nx in (0.17, 0.21, 0.24):
        msp.add_line((0.246, 0.576), (nx, 0.40), dxfattribs={"layer": "A-ELEC", "lineweight": 13, "linetype": "DASHED"})

    # 2% Slope Arrow above shelf
    msp.add_line((0.165, 0.305), (0.245, 0.298), dxfattribs={"layer": "A-ANNO", "lineweight": 16})
    msp.add_line((0.225, 0.308), (0.245, 0.298), dxfattribs={"layer": "A-ANNO", "lineweight": 16})
    msp.add_line((0.225, 0.292), (0.245, 0.298), dxfattribs={"layer": "A-ANNO", "lineweight": 16})
    _add_text(msp, "2% SLOPE", 0.205, 0.332, 0.014, "A-ANNO")

    # Break lines
    _add_break_line(msp, (-0.02, 0.00), (0.29, 0.00), "A-ANNO")
    _add_break_line(msp, (-0.02, 0.85), (0.29, 0.85), "A-ANNO")

    # Dimensions
    _add_dim_v(msp, 0.270, 0.580, 0.274, 0.365, "31 cm CLEAR", text_h=0.016)
    _add_dim_h(msp, 0.142, 0.262, 0.60, 0.72, "12 cm DEPTH", text_h=0.015)
    _add_dim_h(msp, 0.00, 0.25, 0.00, -0.06, "25 cm WALL", text_h=0.015)

    # Leader Callouts
    lx = 0.48
    _add_leader(msp, (0.255, 0.74), (lx, 0.77), "2-COAT CEMENTITIOUS WP MEMBRANE (CONTINUOUS)", 0.015)
    _add_leader(msp, (0.246, 0.585), (lx, 0.66), "IP67 12V/24V RECESSED ALUM. LED PROFILE (2700K)", 0.015)
    _add_leader(msp, (0.268, 0.586), (lx, 0.55), "45-DEG MITERED (JOLLY-CUT) PORCELAIN EDGE", 0.015)
    _add_leader(msp, (0.148, 0.44), (lx, 0.44), "10mm PORCELAIN BACKING + C2TE S1 ADHESIVE", 0.015)
    _add_leader(msp, (0.205, 0.268), (lx, 0.33), "BOTTOM SHELF SLOPED 2% OUTWARD (NO POOLING)", 0.015)
    _add_leader(msp, (0.268, 0.14), (lx, 0.22), "EPOXY GROUTED PORCELAIN SHOWER WALL", 0.015)
    _add_leader(msp, (0.08, 0.12), (lx, 0.11), "25cm SOLID MASONRY / CEMENT-BOARD WET WALL", 0.015)

    return _add_detail_sheet_frame(
        msp, -0.10, -0.30, 1.50, 0.90,
        "DET-BTH-01",
        "Waterproofed Recessed Shower Wall Niche & LED",
        "1:5",
        "QA: MANDATORY 2% SHELF DRAINAGE SLOPE | IP67 LOW-VOLTAGE LED + REMOTE DRY DRIVER",
    )


def _detail_fac_01(doc: ezdxf.document.Drawing) -> dict[str, float]:
    """DET-FAC-01: Mechanical Dry-Fix Exterior Stone Cladding + Thermal Insulation Cavity."""
    msp = doc.modelspace()
    # Exterior (left) -> Interior (right)
    # 25cm RC/Masonry Structural Wall: x=0.22..0.47, y=0.00..0.85
    _add_hatch_rect(msp, 0.22, 0.00, 0.25, 0.85, "S-COLS", pattern="ANSI31", scale=0.11)
    _add_concrete_aggregates(msp, 0.22, 0.00, 0.25, 0.85, "S-COLS", density=16)
    # Interior 2cm plaster (x=0.47..0.49)
    _add_rect(msp, 0.47, 0.00, 0.02, 0.85, "A-WALL", lw=18, as_lines=True)

    # 5cm High-Density XPS / Rockwool Thermal Insulation Board (x=0.17..0.22)
    _add_rect(msp, 0.17, 0.00, 0.05, 0.85, "A-WALL", lw=18, as_lines=True)
    _add_insulation_batt(msp, 0.17, 0.01, 0.05, 0.83, "A-WALL", vertical=True, cycles=18)

    # 4cm Ventilated Air Cavity (x=0.13..0.17)
    # Airflow vertical dashed arrow inside ventilated cavity
    msp.add_line((0.15, 0.14), (0.15, 0.34), dxfattribs={"layer": "A-WIND", "lineweight": 15, "linetype": "DASHED"})
    msp.add_line((0.142, 0.31), (0.15, 0.34), dxfattribs={"layer": "A-WIND", "lineweight": 15})
    msp.add_line((0.158, 0.31), (0.15, 0.34), dxfattribs={"layer": "A-WIND", "lineweight": 15})

    # Two courses of 30mm Hashemi/Galala Natural Stone Cladding (x=0.10..0.13) with 4mm joint @ y=0.42..0.424
    _add_hatch_rect(msp, 0.10, 0.00, 0.03, 0.420, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)
    _add_hatch_rect(msp, 0.10, 0.424, 0.03, 0.426, "A-FLR", pattern="ANSI31", scale=0.05, angle=45.0)

    # Stainless Steel 304/316 Mechanical Dry-Fix L-Bracket + Anchor Bolt + Vertical Dowel Pin @ joint y=0.422
    # Anchor bolt embedded into RC wall (x=0.22..0.32, y=0.455)
    _add_hatch_rect(msp, 0.22, 0.450, 0.10, 0.010, "A-ANNO", solid_color=7)
    # SS L-Bracket bridging insulation + cavity to stone joint
    bracket = [
        (0.212, 0.475), (0.222, 0.475), (0.222, 0.418),
        (0.112, 0.418), (0.112, 0.426), (0.212, 0.426),
    ]
    _add_hatch_poly(msp, bracket, "A-ANNO", solid_color=8)
    _add_poly_lines(msp, bracket, "A-ANNO", lw=20, closed=True)
    # Vertical SS dowel pin engaging top & bottom stone kerf slots (x=0.115, y=0.390..0.455)
    _add_hatch_rect(msp, 0.113, 0.390, 0.004, 0.065, "A-ELEC", solid_color=1)

    # Second bracket near bottom (y=0.06) to show repetitive fixing
    _add_hatch_rect(msp, 0.22, 0.080, 0.08, 0.010, "A-ANNO", solid_color=7)
    msp.add_line((0.22, 0.055), (0.115, 0.055), dxfattribs={"layer": "A-ANNO", "lineweight": 25})

    # Exterior / Interior tags & Break lines
    _add_text(msp, "EXTERIOR", 0.02, 0.72, 0.018, "A-ANNO")
    _add_text(msp, "INTERIOR", 0.56, 0.72, 0.018, "A-ANNO")
    _add_break_line(msp, (0.08, 0.00), (0.51, 0.00), "A-ANNO")
    _add_break_line(msp, (0.08, 0.85), (0.51, 0.85), "A-ANNO")

    # Dimensions (staggered narrow cavity dims so labels never touch)
    _add_dim_h(msp, 0.10, 0.13, 0.85, 0.90, "3", text_h=0.014)
    _add_dim_h(msp, 0.13, 0.17, 0.85, 0.94, "4cm", text_h=0.014)
    _add_dim_h(msp, 0.17, 0.22, 0.85, 0.90, "5cm", text_h=0.014)
    _add_dim_h(msp, 0.22, 0.47, 0.85, 0.90, "25 cm RC/WALL", text_h=0.015)

    # Leader Callouts
    lx = 0.60
    _add_leader(msp, (0.115, 0.65), (lx, 0.76), "30mm HASHEMI / GALALA NATURAL STONE CLADDING", 0.015)
    _add_leader(msp, (0.195, 0.60), (lx, 0.65), "50mm HIGH-DENSITY XPS / ROCKWOOL INSULATION", 0.015)
    _add_leader(msp, (0.270, 0.455), (lx, 0.54), "SS 304/316 EXPANSION ANCHOR BOLT IN RC WALL", 0.015)
    _add_leader(msp, (0.165, 0.422), (lx, 0.43), "MECHANICAL DRY-FIX SS L-BRACKET + KERF DOWEL", 0.015)
    _add_leader(msp, (0.105, 0.422), (lx, 0.32), "4mm SHADOW / EXPANSION JOINT (WEATHER SEAL)", 0.015)
    _add_leader(msp, (0.150, 0.25), (lx, 0.21), "40mm VENTILATED AIR CAVITY (THERMAL BREAK)", 0.015)
    _add_leader(msp, (0.350, 0.20), (lx, 0.10), "25cm STRUCTURAL RC / SOLID MASONRY BACKUP WALL", 0.015)

    return _add_detail_sheet_frame(
        msp, -0.10, -0.26, 1.56, 1.02,
        "DET-FAC-01",
        "Mechanical Dry-Fix Exterior Stone Cladding Section",
        "1:5",
        "QA: MECHANICAL FIXING MANDATORY ABOVE 3m HEIGHT | EXPANSION JOINTS EVERY 6m | SS 316 COASTAL",
    )


SHOP_DETAIL_SPECS: list[dict[str, Any]] = [
    {
        "stem": "DET-WP-01_bathroom_waterproofing",
        "index_id": "DET-WP-01",
        "detail_code": "DET-WP-01",
        "builder": _detail_wp_01,
    },
    {
        "stem": "DET-GYP-01_gypsum_shadow_gap_cove",
        "index_id": "DET-GYP-01",
        "detail_code": "DET-GYP-01",
        "builder": _detail_gyp_01,
    },
    {
        "stem": "DET-FLR-01_porcelain_parquet_transition",
        "index_id": "DET-FLR-01",
        "detail_code": "DET-FLR-01",
        "builder": _detail_flr_01,
    },
    {
        "stem": "DET-STR-01_marble_stair_led",
        "index_id": "DET-STR-01",
        "detail_code": "DET-STR-01",
        "builder": _detail_str_01,
    },
    {
        "stem": "DET-WIN-01_thermal_aluminum_sill",
        "index_id": "DET-WIN-01",
        "detail_code": "DET-WIN-01",
        "builder": _detail_win_01,
    },
    {
        "stem": "DET-HVAC-01_concealed_ac_soffit",
        "index_id": "DET-GYP-03",
        "detail_code": "DET-HVAC-01",
        "builder": _detail_hvac_01,
    },
    {
        "stem": "DET-CUR-01_double_curtain_box",
        "index_id": "DET-GYP-04",
        "detail_code": "DET-CUR-01",
        "builder": _detail_cur_01,
    },
    {
        "stem": "DET-DR-01_flush_hidden_door_jamb",
        "index_id": "DET-DOR-01",
        "detail_code": "DET-DR-01",
        "builder": _detail_dr_01,
    },
    {
        "stem": "DET-BTH-01_shower_wall_niche",
        "index_id": "DET-BTH-01",
        "detail_code": "DET-BTH-01",
        "builder": _detail_bth_01,
        "new_index_entry": {
            "id": "DET-BTH-01",
            "category": "Waterproofing & Bathroom",
            "name": "Waterproofed Recessed Shower Wall Niche with 2% Slope & IP67 LED Strip",
            "scale": "1:5",
            "layers_cad": ["A-WALL", "A-FLR", "A-PLMB", "A-ELEC", "A-DIMS", "A-ANNO"],
            "key_dimensions_cm": {
                "clear_height": 31,
                "recess_depth": 12,
                "bottom_shelf_slope_pct": 2.0,
                "wall_thickness": 25,
            },
            "materials_spec": "Continuous 2-coat cementitious waterproofing wrapping entire niche cavity + 45-deg Jolly-mitered 10mm porcelain slabs in C2TE S1 adhesive + epoxy grout + recessed IP67 2700K LED aluminum profile with remote dry-zone driver.",
            "qa_checkpoints": [
                "Bottom niche shelf sloped 2% outward so shower water never pools",
                "Continuous waterproofing behind all mitered joints before tiling",
                "IP67 12V/24V LED driver mounted in dry accessible zone outside shower",
            ],
        },
    },
    {
        "stem": "DET-FAC-01_exterior_stone_cladding",
        "index_id": "DET-EXT-01",
        "detail_code": "DET-FAC-01",
        "builder": _detail_fac_01,
    },
]


def build_shop_details() -> list[tuple[Path, Path]]:
    DETAILS_DIR.mkdir(parents=True, exist_ok=True)
    outputs: list[tuple[Path, Path]] = []
    for spec in SHOP_DETAIL_SPECS:
        doc = _new_doc()
        bounds = spec["builder"](doc)
        dxf_path = DETAILS_DIR / f"{spec['stem']}.dxf"
        png_path = DETAILS_DIR / f"{spec['stem']}_preview.png"
        doc.saveas(str(dxf_path))
        render_dxf_preview(doc, png_path, bounds, dpi=150)
        outputs.append((dxf_path, png_path))
    return outputs


def update_shop_details_index() -> int:
    if not SHOP_INDEX_PATH.exists():
        data: dict[str, Any] = {"version": "2.1", "details": []}
    else:
        data = json.loads(SHOP_INDEX_PATH.read_text(encoding="utf-8"))

    details: list[dict[str, Any]] = data.get("details", [])
    by_id = {d.get("id"): d for d in details}
    linked = 0

    for spec in SHOP_DETAIL_SPECS:
        rel_dxf = f"vault/shop_details/{spec['stem']}.dxf"
        rel_png = f"vault/shop_details/{spec['stem']}_preview.png"
        idx_id = spec["index_id"]

        if idx_id in by_id:
            entry = by_id[idx_id]
            entry["detail_code"] = spec["detail_code"]
            entry["file"] = rel_dxf
            entry["preview_png"] = rel_png
            linked += 1
        elif "new_index_entry" in spec:
            entry = dict(spec["new_index_entry"])
            entry["detail_code"] = spec["detail_code"]
            entry["file"] = rel_dxf
            entry["preview_png"] = rel_png
            details.append(entry)
            by_id[idx_id] = entry
            linked += 1

    data["version"] = "2.1"
    data["details"] = details
    SHOP_INDEX_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return linked


def main() -> None:
    blocks = build_cad_blocks()
    details = build_shop_details()
    linked = update_shop_details_index()
    print(f"OK: Generated {len(blocks)} procedural 2D CAD blocks in {BLOCKS_DIR.relative_to(ROOT)}/")
    print(f"OK: Generated {len(details)} Shop Drawing Details (.dxf + 150 DPI _preview.png) in {DETAILS_DIR.relative_to(ROOT)}/")
    print(f"OK: Linked {linked} generated details in {SHOP_INDEX_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
