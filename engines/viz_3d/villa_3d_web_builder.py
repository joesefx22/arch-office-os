"""
ARCH-OFFICE-OS Interactive 3D Villa & Architectural Web Showcase Builder (v2.2.0)
Generates a standalone, deploy-ready Three.js r164 interactive 3D web application:
  - projects/<project>/06_boq_delivery/Villa_3D_Tour_<project>.html
  - projects/<project>/06_boq_delivery/web_3d_deploy/index.html

Features:
  - Supports BOTH multi-floor villa layouts (`floors: [...]`) and legacy single-floor `rooms`
  - Procedural 3D architecture in real meters: site plot, perimeter boundary wall, lawn,
    stone pathways, animated swimming pool, 0.25m exterior / 0.12m interior walls with real
    door & reflective glazed window cutouts, slabs, balconies, roof parapet & pergola,
    and 3D connecting U-staircase
  - Automatic bounds-safe 3D furniture placement per room (zero wall clipping)
  - Clean RTL Arabic / English Dark Glass Architectural HUD:
      * Floor Isolator (Full Villa / Ground / First / Roof cutaway)
      * Camera Presets (Exterior / Dollhouse / Walkthrough WASD+Mouse / Reset)
      * Live Jotun Paint & Floor Swapper (loaded from vault/databases/paints_colors.json)
      * Day / Golden Hour / Night Lighting Slider + warm 3000K interior lights
      * Project Specs & Live BOQ Budget Drawer + Structural Disclaimer Badge
      * One-Click Export `.glb` via Three.js GLTFExporter
  - Clean offline fallback error banner if opened without internet access to Three.js CDN.

Usage:
  python engines/viz_3d/villa_3d_web_builder.py projects/<project_name> [layout.json]
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
PAINTS_JSON = ROOT / "vault" / "databases" / "paints_colors.json"
STRUCTURAL_DISCLAIMER = "PRELIMINARY ESTIMATE ONLY — REQUIRES LICENSED STRUCTURAL ENGINEER DESIGN"

# Priority Jotun/GLC paint codes surfaced first in the Live Swapper HUD
FEATURED_PAINT_CODES = [
    "10678",  # Jotun Space
    "1622",   # Jotun Cotton Ball
    "1519",   # Jotun Vanilla Latte
    "12075",  # Jotun Soothing Beige
    "10679",  # Jotun Washed Linen
    "1024",   # Jotun Timeless
    "1140",   # Jotun Sand
    "11173",  # Jotun Jotashield Sandstone Exterior
    "12076",  # Jotun Modern Beige
    "12078",  # Jotun Comfort Grey
    "9918",   # Jotun Classic White
    "8478",   # Jotun Pale Green
    "8281",   # Jotun Pale Linden
    "5504",   # Jotun Coastal Blue
    "4477",   # Jotun Deco Blue
    "9938",   # Jotun Demure / Blackened Charcoal
]

FLOOR_AR_LABELS = {
    "ground": "الدور الأرضي",
    "first": "الدور الأول",
    "second": "الدور الثاني",
    "roof": "الروف",
    "penthouse": "الروف",
    "basement": "البدروم",
}


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> block."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _load_paint_swatches(limit: int = 16) -> list[dict[str, Any]]:
    if not PAINTS_JSON.exists():
        return [
            {"brand": "Jotun", "name": "Space", "code": "10678", "hex": "#D6CEBF", "best_kelvin": "3000K", "recommended_use": "Warm Minimalism"},
            {"brand": "Jotun", "name": "Cotton Ball", "code": "1622", "hex": "#F1ECE1", "best_kelvin": "3000K", "recommended_use": "Main walls"},
            {"brand": "Jotun", "name": "Jotashield Sandstone Exterior", "code": "11173", "hex": "#D9CEBD", "best_kelvin": "3000K", "recommended_use": "Villa facades"},
        ]

    data = json.loads(PAINTS_JSON.read_text(encoding="utf-8"))
    all_paints = data.get("local_popular_palettes", [])
    by_code = {str(p.get("code", "")): p for p in all_paints}

    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for code in FEATURED_PAINT_CODES:
        if code in by_code and code not in seen:
            p = by_code[code]
            selected.append({
                "brand": p.get("brand", "Jotun"),
                "name": p.get("name", ""),
                "code": str(p.get("code", "")),
                "hex": p.get("hex", "#E8E2D8"),
                "best_kelvin": p.get("best_kelvin", "3000K"),
                "recommended_use": p.get("recommended_use", ""),
            })
            seen.add(code)

    for p in all_paints:
        if len(selected) >= limit:
            break
        code = str(p.get("code", ""))
        if code not in seen:
            selected.append({
                "brand": p.get("brand", "Jotun"),
                "name": p.get("name", ""),
                "code": code,
                "hex": p.get("hex", "#E8E2D8"),
                "best_kelvin": p.get("best_kelvin", "3000K"),
                "recommended_use": p.get("recommended_use", ""),
            })
            seen.add(code)

    return selected[:limit]


def _discover_layout_file(project_dir: Path, explicit_path: Path | None = None) -> Path | None:
    if explicit_path is not None:
        if explicit_path.exists():
            return explicit_path.resolve()
        raise FileNotFoundError(f"Layout JSON not found: {explicit_path}")

    preferred = [
        project_dir / "02_concept" / "layout.json",
        project_dir / "02_concept" / "layout_villa.json",
        project_dir / "02_concept" / "layout_sample.json",
    ]
    for cand in preferred:
        if cand.exists():
            return cand.resolve()

    for sub in ("02_concept", "05_working_drawings", "00_inbox"):
        folder = project_dir / sub
        if folder.exists():
            matches = sorted(folder.glob("layout*.json"))
            if matches:
                return matches[0].resolve()
    return None


def _synthesize_layout_from_rooms_spec(project_dir: Path) -> dict[str, Any]:
    """Graceful fallback: pack rooms from rooms_spec.json into a clean single-floor layout."""
    spec_path = project_dir / "06_boq_delivery" / "rooms_spec.json"
    if not spec_path.exists():
        raise FileNotFoundError(
            f"No layout*.json found in {project_dir / '02_concept'} and no fallback rooms_spec.json found."
        )
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    rooms_out: list[dict[str, Any]] = []
    cur_x = 0.0
    cur_y = 0.0
    row_h = 0.0
    max_row_w = 13.0
    for idx, r in enumerate(spec.get("rooms", [])):
        w = max(1.8, float(r.get("length_m", r.get("w", 4.0))))
        h = max(1.8, float(r.get("width_m", r.get("h", 3.5))))
        if cur_x > 0.0 and cur_x + w > max_row_w:
            cur_x = 0.0
            cur_y += row_h
            row_h = 0.0
        rooms_out.append({
            "name": r.get("name", f"Room {idx + 1}"),
            "x": round(cur_x, 2),
            "y": round(cur_y, 2),
            "w": round(w, 2),
            "h": round(h, 2),
            "doors": [{"wall": "S", "offset_m": round(min(0.8, w * 0.25), 2), "width_m": 0.90}],
            "windows": [{"wall": "N", "offset_m": round(w * 0.25, 2), "width_m": round(min(2.0, w * 0.5), 2)}],
        })
        cur_x += w
        row_h = max(row_h, h)

    return {
        "project_title": spec.get("project_title", project_dir.name),
        "style": spec.get("style", "Contemporary Warm Minimalism"),
        "exterior_wall_m": 0.25,
        "interior_wall_m": 0.12,
        "rooms": rooms_out,
    }


def _normalize_layout(raw: dict[str, Any], project_name: str) -> dict[str, Any]:
    """Normalize single-floor OR multi-floor layout into a uniform multi-floor 3D scene schema."""
    ext_t = float(raw.get("exterior_wall_m", 0.25))
    int_t = float(raw.get("interior_wall_m", 0.12))
    project_title = str(raw.get("project_title") or project_name)
    style = str(raw.get("style") or "Contemporary Warm Minimalism")

    raw_floors = raw.get("floors")
    floors_norm: list[dict[str, Any]] = []
    if isinstance(raw_floors, list) and len(raw_floors) > 0:
        cur_elev = 0.0
        for idx, fl in enumerate(raw_floors):
            fid = re.sub(r"[^a-z0-9_-]+", "_", str(fl.get("floor_id") or f"floor_{idx + 1}").lower()).strip("_") or f"floor_{idx + 1}"
            label_en = str(fl.get("label") or fid.replace("_", " ").title())
            label_ar = str(fl.get("label_ar") or FLOOR_AR_LABELS.get(fid, label_en))
            elev = float(fl.get("elevation_m", cur_elev))
            height = float(fl.get("height_m", 3.1))
            cur_elev = elev + height
            floors_norm.append({
                "floor_id": fid,
                "label": label_en,
                "label_ar": label_ar,
                "elevation_m": round(elev, 3),
                "height_m": round(height, 3),
                "rooms": fl.get("rooms", []),
            })
    else:
        rooms = raw.get("rooms", [])
        if not rooms:
            raise ValueError("Layout JSON must contain 'floors' or 'rooms'.")
        floors_norm.append({
            "floor_id": "ground",
            "label": "Ground Floor",
            "label_ar": "الدور الأرضي",
            "elevation_m": 0.0,
            "height_m": float(raw.get("ceiling_height_m", 3.0)),
            "rooms": rooms,
        })

    # Compute building bounds across all floors
    all_rooms = [r for fl in floors_norm for r in fl["rooms"]]
    min_x = min(float(r["x"]) for r in all_rooms)
    min_y = min(float(r["y"]) for r in all_rooms)
    max_x = max(float(r["x"]) + float(r["w"]) for r in all_rooms)
    max_y = max(float(r["y"]) + float(r["h"]) for r in all_rooms)
    total_area = round(sum(float(r["w"]) * float(r["h"]) for r in all_rooms), 2)

    site_plot = raw.get("site_plot")
    if not isinstance(site_plot, dict) or float(site_plot.get("w", 0)) <= 0:
        # Provide a subtle clean architectural plinth around single-floor units
        pad = 2.5
        site_plot = {
            "x": round(min_x - pad, 2),
            "y": round(min_y - pad, 2),
            "w": round((max_x - min_x) + 2.0 * pad, 2),
            "h": round((max_y - min_y) + 2.0 * pad, 2),
            "garden_zones": [],
            "pool": None,
            "is_synthetic_plinth": True,
        }
    else:
        site_plot = {
            "x": float(site_plot.get("x", 0.0)),
            "y": float(site_plot.get("y", 0.0)),
            "w": float(site_plot["w"]),
            "h": float(site_plot["h"]),
            "garden_zones": site_plot.get("garden_zones", []),
            "pool": site_plot.get("pool"),
            "is_synthetic_plinth": False,
        }

    return {
        "project_name": project_name,
        "project_title": project_title,
        "style": style,
        "exterior_wall_m": ext_t,
        "interior_wall_m": int_t,
        "site_plot": site_plot,
        "structural_grid": raw.get("structural_grid"),
        "floors": floors_norm,
        "bounds": {
            "min_x": round(min_x, 3),
            "min_y": round(min_y, 3),
            "max_x": round(max_x, 3),
            "max_y": round(max_y, 3),
        },
        "computed_total_area_m2": total_area,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def _load_boq_summary(project_dir: Path, layout_norm: dict[str, Any]) -> dict[str, Any]:
    boq_path = project_dir / "06_boq_delivery" / "boq_summary.json"
    if boq_path.exists():
        try:
            data = json.loads(boq_path.read_text(encoding="utf-8"))
            data.setdefault("structural_disclaimer", STRUCTURAL_DISCLAIMER)
            return data
        except Exception:
            pass
    return {
        "project_title": layout_norm["project_title"],
        "style": layout_norm["style"],
        "floors_count": len(layout_norm["floors"]),
        "total_area_m2": layout_norm["computed_total_area_m2"],
        "direct_cost_egp": 0,
        "supervision_10pct_egp": 0,
        "grand_total_egp": 0,
        "cost_per_m2_egp": 0,
        "items_count": 0,
        "has_structural_rough_estimate": False,
        "structural_disclaimer": STRUCTURAL_DISCLAIMER,
        "items": [],
    }


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__PAGE_TITLE__ — جولة 3D تفاعلية | ARCH-OFFICE-OS</title>
<style>
  :root {
    --bg: #0c0f15;
    --glass: rgba(16, 20, 29, 0.78);
    --glass-solid: rgba(18, 22, 32, 0.94);
    --border: rgba(212, 163, 115, 0.24);
    --border-soft: rgba(255, 255, 255, 0.10);
    --accent: #d4a373;
    --accent-bright: #e9c496;
    --teal: #38bdf8;
    --ok: #3fb950;
    --warn: #f59e0b;
    --txt: #f1f5f9;
    --muted: #94a3b8;
  }
  * { box-sizing: border-box; font-family: "Segoe UI", Tahoma, Arial, sans-serif; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--txt); user-select: none;
  }
  #canvas-host {
    position: fixed; inset: 0; width: 100vw; height: 100vh; z-index: 1;
  }
  #canvas-host canvas { display: block; width: 100%; height: 100%; outline: none; }

  /* Loading & Offline Banner */
  #loadingOverlay {
    position: fixed; inset: 0; z-index: 100;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    background: radial-gradient(circle at 50% 35%, #19202e 0%, #0b0e14 100%);
    transition: opacity 0.45s ease;
  }
  #loadingOverlay.hidden { opacity: 0; pointer-events: none; }
  .spinner {
    width: 44px; height: 44px; border-radius: 50%;
    border: 3px solid rgba(212, 163, 115, 0.2); border-top-color: var(--accent);
    animation: spin 0.9s linear infinite; margin-bottom: 14px;
  }
  @keyframes spin { to { transform: rotate(360deg); } }

  #offlineBanner {
    display: none; position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
    z-index: 120; width: min(560px, 92vw); padding: 24px 26px; border-radius: 16px;
    background: var(--glass-solid); border: 1px solid rgba(245, 158, 11, 0.6);
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.72); text-align: right;
  }
  #offlineBanner.show { display: block; }
  #offlineBanner h2 { margin: 0 0 10px; color: var(--warn); font-size: 18px; }
  #offlineBanner p { margin: 6px 0; color: var(--txt); font-size: 13.5px; line-height: 1.65; }
  #offlineBanner code {
    background: rgba(255,255,255,0.08); padding: 2px 6px; border-radius: 4px;
    direction: ltr; display: inline-block; font-size: 12px; color: var(--accent-bright);
  }

  /* Top Brand Bar */
  .hud-top {
    position: fixed; top: 14px; right: 14px; left: 14px; z-index: 20;
    display: flex; justify-content: space-between; align-items: flex-start; gap: 12px;
    pointer-events: none;
  }
  .glass-card {
    background: var(--glass); backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    border: 1px solid var(--border); border-radius: 14px;
    box-shadow: 0 10px 34px rgba(0, 0, 0, 0.42); pointer-events: auto;
  }
  .brand-box {
    padding: 11px 16px; display: flex; align-items: center; gap: 12px; max-width: 520px;
  }
  .brand-emblem {
    width: 38px; height: 38px; border-radius: 10px; flex-shrink: 0;
    background: linear-gradient(135deg, #d4a373 0%, #9a6b3d 100%);
    color: #11151d; font-weight: 800; font-size: 15px;
    display: flex; align-items: center; justify-content: center;
  }
  .brand-title { font-size: 15px; font-weight: 700; color: var(--txt); margin: 0 0 2px; }
  .brand-sub { font-size: 11.5px; color: var(--muted); display: flex; gap: 8px; flex-wrap: wrap; }
  .brand-sub span.gold { color: var(--accent-bright); font-weight: 600; }

  .top-actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
  .hud-btn {
    border: 1px solid var(--border-soft); background: var(--glass);
    backdrop-filter: blur(12px); color: var(--txt); padding: 9px 13px;
    border-radius: 10px; font-size: 12.5px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px;
    transition: all 0.16s ease; pointer-events: auto;
  }
  .hud-btn:hover { border-color: var(--accent); color: var(--accent-bright); transform: translateY(-1px); }
  .hud-btn.active {
    background: linear-gradient(135deg, #d4a373 0%, #b88450 100%);
    color: #10141c; border-color: var(--accent-bright);
  }
  .hud-btn.export-btn {
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.22), rgba(212, 163, 115, 0.24));
    border-color: rgba(56, 189, 248, 0.55); color: #e0f2fe;
  }
  .hud-btn.export-btn:hover { background: rgba(56, 189, 248, 0.34); color: #fff; }

  /* Right Side Control Dock (Floor Isolator + Material Swapper + Sun Slider) */
  .hud-dock {
    position: fixed; top: 82px; right: 14px; z-index: 20;
    width: 288px; max-height: calc(100vh - 160px); overflow-y: auto;
    padding: 13px 14px; display: flex; flex-direction: column; gap: 13px;
  }
  .hud-dock::-webkit-scrollbar { width: 5px; }
  .hud-dock::-webkit-scrollbar-thumb { background: rgba(212, 163, 115, 0.35); border-radius: 99px; }
  .dock-section { border-bottom: 1px solid var(--border-soft); padding-bottom: 11px; }
  .dock-section:last-child { border-bottom: none; padding-bottom: 0; }
  .sec-title {
    font-size: 11.5px; font-weight: 700; color: var(--accent); letter-spacing: 0.2px;
    margin: 0 0 8px; display: flex; justify-content: space-between; align-items: center;
  }
  .btn-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
  .btn-grid-3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
  .pill-btn {
    border: 1px solid var(--border-soft); background: rgba(255, 255, 255, 0.05);
    color: var(--txt); padding: 7px 8px; border-radius: 8px; font-size: 11.5px;
    font-weight: 600; cursor: pointer; text-align: center; transition: all 0.14s ease;
  }
  .pill-btn:hover { border-color: var(--accent); color: var(--accent-bright); }
  .pill-btn.active {
    background: var(--accent); color: #11161f; border-color: var(--accent-bright); font-weight: 700;
  }

  /* Jotun Paint Swatches */
  .target-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px; }
  .swatch-grid { display: grid; grid-template-columns: repeat(8, 1fr); gap: 6px; }
  .swatch-dot {
    width: 100%; aspect-ratio: 1; border-radius: 7px; cursor: pointer;
    border: 2px solid rgba(255, 255, 255, 0.18); transition: transform 0.12s, border-color 0.12s;
  }
  .swatch-dot:hover { transform: scale(1.14); border-color: #fff; }
  .swatch-dot.selected { border-color: var(--accent-bright); box-shadow: 0 0 0 2px rgba(212,163,115,0.45); transform: scale(1.1); }
  .paint-readout {
    margin-top: 7px; font-size: 11px; color: var(--muted);
    display: flex; justify-content: space-between; align-items: center; gap: 6px;
  }
  .paint-readout b { color: var(--txt); font-weight: 600; direction: ltr; }

  /* Sun Slider */
  .sun-row { display: flex; align-items: center; gap: 8px; margin-top: 6px; }
  .sun-row input[type="range"] {
    flex: 1; accent-color: var(--accent); cursor: pointer; height: 5px;
  }
  .sun-badge {
    font-size: 11px; font-weight: 700; color: var(--accent-bright);
    background: rgba(212, 163, 115, 0.14); padding: 2px 7px; border-radius: 6px; direction: ltr;
  }

  /* Bottom Camera Preset Dock */
  .hud-bottom {
    position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%); z-index: 20;
    padding: 7px 9px; display: flex; gap: 6px; flex-wrap: wrap; justify-content: center;
    max-width: calc(100vw - 24px);
  }

  /* Walkthrough Toast */
  #walkHint {
    display: none; position: fixed; bottom: 76px; left: 50%; transform: translateX(-50%);
    z-index: 25; padding: 8px 16px; border-radius: 99px;
    background: rgba(15, 23, 42, 0.88); border: 1px solid var(--teal);
    color: #e0f2fe; font-size: 12px; pointer-events: none;
  }
  #walkHint.show { display: block; }

  /* Left Specs & BOQ Budget Drawer */
  #specsDrawer {
    position: fixed; top: 82px; left: 14px; bottom: 76px; z-index: 30;
    width: min(360px, calc(100vw - 28px)); padding: 16px;
    display: flex; flex-direction: column; gap: 12px;
    overflow-y: auto; transform: translateX(-115%); transition: transform 0.28s cubic-bezier(.22,.84,.36,1);
  }
  #specsDrawer.open { transform: translateX(0); }
  #specsDrawer::-webkit-scrollbar { width: 5px; }
  #specsDrawer::-webkit-scrollbar-thumb { background: rgba(212, 163, 115, 0.35); border-radius: 99px; }

  .kpi-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .kpi-box {
    background: rgba(255, 255, 255, 0.045); border: 1px solid var(--border-soft);
    border-radius: 10px; padding: 9px 10px;
  }
  .kpi-box small { display: block; font-size: 10.5px; color: var(--muted); }
  .kpi-box strong { display: block; font-size: 14.5px; color: var(--accent-bright); margin-top: 3px; }
  .kpi-box.hero { grid-column: span 2; border-color: rgba(212, 163, 115, 0.45); background: rgba(212, 163, 115, 0.10); }
  .kpi-box.hero strong { font-size: 18px; color: #fff; }

  .disclaimer-badge {
    background: rgba(245, 158, 11, 0.13); border: 1px solid rgba(245, 158, 11, 0.55);
    border-radius: 10px; padding: 9px 11px; font-size: 11px; line-height: 1.55; color: #fde68a;
  }
  .disclaimer-badge b { display: block; color: #fbbf24; margin-bottom: 2px; }

  .floor-room-group { margin-bottom: 8px; }
  .floor-room-group h4 {
    margin: 0 0 6px; font-size: 12px; color: var(--accent); border-bottom: 1px solid var(--border-soft);
    padding-bottom: 4px; display: flex; justify-content: space-between;
  }
  .room-row {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    padding: 6px 8px; border-radius: 7px; font-size: 11.5px; cursor: pointer;
    background: rgba(255, 255, 255, 0.03); margin-bottom: 4px; border: 1px solid transparent;
    transition: all 0.14s;
  }
  .room-row:hover { border-color: var(--accent); background: rgba(212, 163, 115, 0.12); }
  .room-row span.dims { color: var(--muted); direction: ltr; font-size: 11px; }

  /* Toast */
  #toast {
    position: fixed; top: 76px; left: 50%; transform: translateX(-50%); z-index: 90;
    background: rgba(15, 23, 42, 0.92); border: 1px solid var(--accent);
    color: var(--txt); padding: 8px 16px; border-radius: 99px; font-size: 12px;
    opacity: 0; pointer-events: none; transition: opacity 0.25s;
  }
  #toast.show { opacity: 1; }

  @media (max-width: 780px) {
    .hud-dock { width: 235px; top: 76px; padding: 10px; }
    .brand-box { max-width: 60vw; padding: 8px 11px; }
    .brand-title { font-size: 13px; }
    .swatch-grid { grid-template-columns: repeat(4, 1fr); }
  }
</style>
</head>
<body>
<div id="canvas-host"></div>

<!-- Loading Overlay -->
<div id="loadingOverlay">
  <div class="spinner"></div>
  <div style="font-size:15px;font-weight:700;color:#e9c496;">ARCH-OFFICE-OS 3D Engine</div>
  <div id="loadingText" style="font-size:12px;color:#94a3b8;margin-top:6px;">جاري بناء النموذج المعماري ثلاثي الأبعاد والأثاث...</div>
</div>

<!-- Offline / Three.js CDN Fallback Banner -->
<div id="offlineBanner" role="alert">
  <h2>⚠️ تعذّر تحميل محرك Three.js ثلاثي الأبعاد (وضع عدم الاتصال)</h2>
  <p>يعتمد هذا العرض التفاعلي على مكتبة <code>Three.js r164</code> عبر CDN (<code>unpkg.com</code>). يرجى التأكد من اتصالك بالإنترنت ثم إعادة تحميل الصفحة (<strong>F5</strong>).</p>
  <p style="direction:ltr;text-align:left;color:#cbd5e1;font-size:12px;">
    <strong>Offline / CDN Notice:</strong> Could not load Three.js r164 ES module from CDN. Connect to the internet and reload this page to explore the interactive 3D villa, or click "المواصفات والميزانية" to inspect the embedded room schedule and BOQ budget offline.
  </p>
  <p id="offlineErrDetail" style="direction:ltr;text-align:left;color:#fca5a5;font-size:11.5px;"></p>
  <div style="margin-top:12px;display:flex;gap:8px;justify-content:flex-end;">
    <button class="hud-btn active" onclick="document.getElementById('specsDrawer').classList.add('open');document.getElementById('offlineBanner').classList.remove('show');">📊 عرض المواصفات والمقايسة (Offline)</button>
    <button class="hud-btn" onclick="location.reload()">🔄 إعادة المحاولة</button>
  </div>
</div>

<!-- Top Brand & Quick Actions -->
<div class="hud-top">
  <div class="glass-card brand-box">
    <div class="brand-emblem">3D</div>
    <div>
      <div class="brand-title" id="hudProjectTitle">__PROJECT_TITLE__</div>
      <div class="brand-sub">
        <span>ARCH-OFFICE-OS v2.2</span>
        <span>•</span>
        <span class="gold" id="hudAreaBadge">__AREA_BADGE__</span>
        <span>•</span>
        <span id="hudBudgetBadge">__BUDGET_BADGE__</span>
      </div>
    </div>
  </div>

  <div class="top-actions">
    <button class="hud-btn" id="btnToggleSpecs" onclick="window.__toggleSpecs && window.__toggleSpecs()">📊 المواصفات والميزانية (BOQ)</button>
    <button class="hud-btn" id="btnToggleDock" onclick="window.__toggleDock && window.__toggleDock()">🎛️ التحكم</button>
    <button class="hud-btn export-btn" id="btnExportGlb">⬇️ تصدير .GLB (Blender / Colab)</button>
  </div>
</div>

<!-- Right Architectural Control Dock -->
<aside class="glass-card hud-dock" id="controlDock">
  <div class="dock-section">
    <div class="sec-title"><span>🏢 عزل الأدوار (Floor Isolator)</span></div>
    <div class="btn-grid-2" id="floorButtons"></div>
  </div>

  <div class="dock-section">
    <div class="sec-title"><span>🎨 دهانات جوتن الحية (Live Jotun)</span></div>
    <div class="target-tabs">
      <button class="pill-btn active" id="tabIntWall" data-target="interior">الجدران الداخلية</button>
      <button class="pill-btn" id="tabExtWall" data-target="exterior">الواجهات الخارجية</button>
    </div>
    <div class="swatch-grid" id="paintSwatches"></div>
    <div class="paint-readout">
      <span>اللون المختار:</span>
      <b id="activePaintLabel">Jotun 10678 Space</b>
    </div>
  </div>

  <div class="dock-section">
    <div class="sec-title"><span>🪵 خامة الأرضيات (Flooring)</span></div>
    <div class="btn-grid-3" id="floorMatButtons">
      <button class="pill-btn active" data-flr="porcelain">بورسلين</button>
      <button class="pill-btn" data-flr="parquet">باركيه بلوط</button>
      <button class="pill-btn" data-flr="marble">رخام</button>
    </div>
  </div>

  <div class="dock-section">
    <div class="sec-title">
      <span>☀️ الإضاءة والوقت (Sun & 3000K)</span>
      <span class="sun-badge" id="sunTimeLabel">14:00</span>
    </div>
    <div class="btn-grid-3">
      <button class="pill-btn active" data-sun="14.0">☀️ نهار</button>
      <button class="pill-btn" data-sun="17.6">🌅 غروب</button>
      <button class="pill-btn" data-sun="21.0">🌙 ليل</button>
    </div>
    <div class="sun-row">
      <span style="font-size:11px;color:var(--muted);">6:00</span>
      <input type="range" id="sunSlider" min="6.5" max="22.0" step="0.1" value="14.0" />
      <span style="font-size:11px;color:var(--muted);">22:00</span>
    </div>
  </div>
</aside>

<!-- Bottom Camera Presets Dock -->
<nav class="glass-card hud-bottom" id="cameraPresets">
  <button class="hud-btn active" data-cam="exterior">🏛️ منظور خارجي</button>
  <button class="hud-btn" data-cam="dollhouse">📐 مسقط علوي (Dollhouse)</button>
  <button class="hud-btn" data-cam="walkthrough">🚶 جولة داخلية (WASD + Mouse)</button>
  <button class="hud-btn" data-cam="reset">🔄 إعادة ضبط</button>
</nav>

<div id="walkHint">🚶 وضع الجولة الداخلية: تحرك بـ <b>W A S D</b> أو الأسهم • اسحب بالماوس للالتفات • اختر الدور من القائمة للانتقال بين الأدوار</div>
<div id="toast"></div>

<!-- Left Specs & BOQ Budget Drawer -->
<aside class="glass-card" id="specsDrawer">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <h3 style="margin:0;font-size:15px;color:var(--accent-bright);">📊 مواصفات المشروع والميزانية التقديرية</h3>
    <button class="pill-btn" style="padding:4px 9px;" onclick="document.getElementById('specsDrawer').classList.remove('open')">✕</button>
  </div>
  <div class="kpi-grid" id="boqKpis"></div>
  <div class="disclaimer-badge" id="disclaimerBadge">
    <b>⚠️ إخلاء مسؤولية إنشائي / Structural Disclaimer</b>
    <span id="disclaimerText">PRELIMINARY ESTIMATE ONLY — REQUIRES LICENSED STRUCTURAL ENGINEER DESIGN</span>
    <div style="margin-top:3px;color:#fef3c7;">التكلفة الإنشائية والواجهات والأعمدة المبدئية للاسترشاد المعماري فقط وتتطلب تصميم مهندس إنشائي مرخص قبل التنفيذ.</div>
  </div>
  <div>
    <div class="sec-title"><span>📋 جدول الفراغات (اضغط للانتقال للكاميرا)</span></div>
    <div id="roomListContainer"></div>
  </div>
  <div id="boqBreakdownWrap"></div>
</aside>

<!-- Embedded Project Data (100% Standalone) -->
<script>
window.__VILLA_DATA__ = __VILLA_DATA_JSON__;
window.__BOQ_DATA__ = __BOQ_DATA_JSON__;
window.__PAINTS_DATA__ = __PAINTS_DATA_JSON__;
window.__VILLA3D_READY__ = false;

window.__toggleSpecs = function() {
  document.getElementById('specsDrawer').classList.toggle('open');
};
window.__toggleDock = function() {
  const d = document.getElementById('controlDock');
  d.style.display = (d.style.display === 'none') ? 'flex' : 'none';
};

// Populate offline-safe Specs & BOQ drawer immediately so budget is readable even without CDN
(function populateSpecsDrawerImmediate() {
  const v = window.__VILLA_DATA__;
  const b = window.__BOQ_DATA__;
  const fmtEgp = (n) => Number(n || 0).toLocaleString('en-US', { maximumFractionDigits: 0 }) + ' ج.م';
  const plotArea = v.site_plot && !v.site_plot.is_synthetic_plinth
    ? Math.round(v.site_plot.w * v.site_plot.h)
    : null;

  const kpiHost = document.getElementById('boqKpis');
  kpiHost.innerHTML = `
    <div class="kpi-box hero">
      <small>الإجمالي التقديري للميزانية (شامل 10% إشراف وهالك)</small>
      <strong>${b.grand_total_egp ? fmtEgp(b.grand_total_egp) : 'لم تُولّد المقايسة بعد'}</strong>
    </div>
    <div class="kpi-box">
      <small>إجمالي المسطحات المبنية</small>
      <strong>${Number(b.total_area_m2 || v.computed_total_area_m2 || 0).toFixed(1)} م²</strong>
    </div>
    <div class="kpi-box">
      <small>${plotArea ? 'مساحة الأرض (' + v.site_plot.w + '×' + v.site_plot.h + 'م)' : 'عدد الأدوار'}</small>
      <strong>${plotArea ? plotArea + ' م²' : v.floors.length + ' دور'}</strong>
    </div>
    <div class="kpi-box">
      <small>التكلفة المباشرة</small>
      <strong>${b.direct_cost_egp ? fmtEgp(b.direct_cost_egp) : '—'}</strong>
    </div>
    <div class="kpi-box">
      <small>متوسط المتر المربع</small>
      <strong>${b.cost_per_m2_egp ? fmtEgp(b.cost_per_m2_egp) + '/م²' : '—'}</strong>
    </div>
  `;

  if (b.structural_disclaimer) {
    document.getElementById('disclaimerText').textContent = b.structural_disclaimer;
  }

  const roomHost = document.getElementById('roomListContainer');
  roomHost.innerHTML = v.floors.map((fl, fIdx) => {
    const flArea = fl.rooms.reduce((acc, r) => acc + (Number(r.w) * Number(r.h)), 0);
    const rows = fl.rooms.map((r, rIdx) => {
      const a = (Number(r.w) * Number(r.h)).toFixed(1);
      return `<div class="room-row" data-fidx="${fIdx}" data-ridx="${rIdx}" onclick="window.__focusRoom && window.__focusRoom(${fIdx},${rIdx})">
        <span>${r.name}</span>
        <span class="dims">${Number(r.w).toFixed(1)}×${Number(r.h).toFixed(1)}m (${a}m²)</span>
      </div>`;
    }).join('');
    return `<div class="floor-room-group">
      <h4><span>${fl.label_ar || fl.label}</span><span>${flArea.toFixed(1)} م²</span></h4>
      ${rows}
    </div>`;
  }).join('');

  if (Array.isArray(b.items) && b.items.length) {
    const topItems = b.items.slice(0, 12).map(it =>
      `<div class="room-row" style="cursor:default;${it.is_preliminary ? 'border-color:rgba(245,158,11,0.45);background:rgba(245,158,11,0.08);' : ''}">
        <span style="font-size:11px;"><b>${it.code}</b> — ${it.category}</span>
        <span class="dims" style="color:#e9c496;">${fmtEgp(it.total_egp)}</span>
      </div>`
    ).join('');
    document.getElementById('boqBreakdownWrap').innerHTML =
      `<div class="sec-title"><span>💰 أبرز بنود المقايسة (${b.items.length} بند)</span></div>` + topItems;
  }
})();

// Detect offline / CDN module failure cleanly
window.__showOfflineError = function(reason) {
  const ov = document.getElementById('loadingOverlay');
  if (ov) ov.classList.add('hidden');
  const bn = document.getElementById('offlineBanner');
  if (bn) bn.classList.add('show');
  if (reason) {
    const det = document.getElementById('offlineErrDetail');
    if (det) det.textContent = 'Details: ' + String(reason);
  }
};
window.addEventListener('error', function(e) {
  if (!window.__VILLA3D_READY__ && e && e.message && /three|module|import|fetch|network/i.test(e.message)) {
    window.__showOfflineError(e.message);
  }
});
setTimeout(function() {
  if (!window.__VILLA3D_READY__) {
    window.__showOfflineError('Timed out loading Three.js r164 module from unpkg.com CDN.');
  }
}, 9000);
</script>

<!-- Three.js r164 ES Module Import Map -->
<script type="importmap">
{
  "imports": {
    "three": "https://unpkg.com/three@0.164.1/build/three.module.js",
    "three/addons/": "https://unpkg.com/three@0.164.1/examples/jsm/"
  }
}
</script>

<script type="module">
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';

try {
  initVilla3D();
} catch (err) {
  console.error('Villa3D init failed:', err);
  window.__showOfflineError(err && err.message ? err.message : String(err));
}

function initVilla3D() {
  const VILLA = window.__VILLA_DATA__;
  const PAINTS = window.__PAINTS_DATA__ || [];
  const EPS = 1e-4;

  // ---------------- Toast Helper ----------------
  let toastTimer = null;
  function showToast(msg) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
  }

  // ---------------- Procedural Canvas PBR Textures (Zero External Assets) ----------------
  function makeCanvasTex(size, drawFn, repX = 4, repY = 4) {
    const c = document.createElement('canvas');
    c.width = size; c.height = size;
    const ctx = c.getContext('2d');
    drawFn(ctx, size);
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repX, repY);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    return tex;
  }

  const floorTextures = {
    porcelain: makeCanvasTex(512, (ctx, s) => {
      ctx.fillStyle = '#e7e1d6';
      ctx.fillRect(0, 0, s, s);
      // Subtle limestone/porcelain veining
      for (let i = 0; i < 65; i++) {
        ctx.strokeStyle = `rgba(175, 165, 148, ${0.06 + Math.random() * 0.08})`;
        ctx.lineWidth = 1 + Math.random() * 2;
        ctx.beginPath();
        const y0 = Math.random() * s;
        ctx.moveTo(0, y0);
        ctx.bezierCurveTo(s * 0.3, y0 + (Math.random() - 0.5) * 40, s * 0.7, y0 + (Math.random() - 0.5) * 40, s, y0 + (Math.random() - 0.5) * 30);
        ctx.stroke();
      }
      // 60x120 tile grout lines
      ctx.strokeStyle = 'rgba(130, 122, 110, 0.32)';
      ctx.lineWidth = 2;
      ctx.strokeRect(1, 1, s - 2, s / 2 - 1);
      ctx.strokeRect(1, s / 2, s - 2, s / 2 - 1);
    }, 6, 6),

    parquet: makeCanvasTex(512, (ctx, s) => {
      ctx.fillStyle = '#b98b5c';
      ctx.fillRect(0, 0, s, s);
      const planks = 8;
      const ph = s / planks;
      const shades = ['#b78756', '#c29362', '#aa7c4d', '#be8e5c', '#b18253'];
      for (let i = 0; i < planks; i++) {
        ctx.fillStyle = shades[i % shades.length];
        ctx.fillRect(0, i * ph, s, ph - 1);
        // Wood grain lines
        for (let g = 0; g < 14; g++) {
          ctx.strokeStyle = `rgba(82, 52, 24, ${0.06 + Math.random() * 0.08})`;
          ctx.lineWidth = 1;
          ctx.beginPath();
          const gy = i * ph + Math.random() * ph;
          ctx.moveTo(0, gy);
          ctx.lineTo(s, gy + (Math.random() - 0.5) * 3);
          ctx.stroke();
        }
        // Staggered plank vertical joint
        const jx = ((i * 173 + 90) % (s - 60)) + 30;
        ctx.strokeStyle = 'rgba(72, 46, 22, 0.45)';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(jx, i * ph);
        ctx.lineTo(jx, (i + 1) * ph);
        ctx.stroke();
      }
    }, 5, 5),

    marble: makeCanvasTex(512, (ctx, s) => {
      ctx.fillStyle = '#f3f2ef';
      ctx.fillRect(0, 0, s, s);
      for (let i = 0; i < 40; i++) {
        ctx.strokeStyle = `rgba(148, 152, 160, ${0.08 + Math.random() * 0.14})`;
        ctx.lineWidth = 1 + Math.random() * 3.5;
        ctx.beginPath();
        const x0 = Math.random() * s;
        ctx.moveTo(x0, 0);
        ctx.bezierCurveTo(x0 + (Math.random() - 0.5) * 140, s * 0.35, x0 + (Math.random() - 0.5) * 140, s * 0.7, x0 + (Math.random() - 0.5) * 120, s);
        ctx.stroke();
      }
      ctx.strokeStyle = 'rgba(180, 178, 172, 0.28)';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(0, 0, s / 2, s / 2);
      ctx.strokeRect(s / 2, 0, s / 2, s / 2);
      ctx.strokeRect(0, s / 2, s / 2, s / 2);
      ctx.strokeRect(s / 2, s / 2, s / 2, s / 2);
    }, 5, 5),
  };

  const grassTex = makeCanvasTex(256, (ctx, s) => {
    ctx.fillStyle = '#4e7c44';
    ctx.fillRect(0, 0, s, s);
    for (let i = 0; i < 2400; i++) {
      ctx.fillStyle = Math.random() > 0.5 ? 'rgba(105, 155, 78, 0.38)' : 'rgba(52, 90, 44, 0.38)';
      ctx.fillRect(Math.random() * s, Math.random() * s, 2, 4);
    }
  }, 10, 10);

  const poolTileTex = makeCanvasTex(256, (ctx, s) => {
    ctx.fillStyle = '#0e7490';
    ctx.fillRect(0, 0, s, s);
    const step = 16;
    for (let x = 0; x < s; x += step) {
      for (let y = 0; y < s; y += step) {
        const shade = (Math.random() - 0.5) * 26;
        ctx.fillStyle = `rgb(${18 + shade}, ${135 + shade}, ${165 + shade})`;
        ctx.fillRect(x + 1, y + 1, step - 2, step - 2);
      }
    }
  }, 6, 10);

  const paverTex = makeCanvasTex(256, (ctx, s) => {
    ctx.fillStyle = '#d4cab9';
    ctx.fillRect(0, 0, s, s);
    ctx.strokeStyle = 'rgba(115, 106, 94, 0.42)';
    ctx.lineWidth = 2;
    for (let y = 0; y < s; y += 64) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(s, y); ctx.stroke();
      const off = (y / 64) % 2 === 0 ? 0 : 64;
      for (let x = off; x < s; x += 128) {
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x, y + 64); ctx.stroke();
      }
    }
  }, 6, 6);

  // ---------------- Scene, Renderer, Camera, Controls ----------------
  const host = document.getElementById('canvas-host');
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#b8d4ec');
  scene.fog = new THREE.FogExp2('#c6dcf0', 0.0068);

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  host.appendChild(renderer.domElement);

  const camera = new THREE.PerspectiveCamera(46, window.innerWidth / window.innerHeight, 0.12, 260);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.065;
  controls.maxPolarAngle = Math.PI * 0.492;
  controls.minDistance = 2.0;
  controls.maxDistance = 85.0;

  // ---------------- Shared Live-Swappable Materials ----------------
  const extWallMat = new THREE.MeshStandardMaterial({ color: '#d9cebd', roughness: 0.84, metalness: 0.03 });
  const intWallMat = new THREE.MeshStandardMaterial({ color: '#d6cebf', roughness: 0.88, metalness: 0.02 });
  const intFloorMat = new THREE.MeshStandardMaterial({ map: floorTextures.porcelain, roughness: 0.36, metalness: 0.05 });
  const wetFloorMat = new THREE.MeshStandardMaterial({ map: floorTextures.marble, color: '#e6e8ea', roughness: 0.42, metalness: 0.04 });
  const outdoorFloorMat = new THREE.MeshStandardMaterial({ map: paverTex, roughness: 0.78, metalness: 0.02 });
  const slabEdgeMat = new THREE.MeshStandardMaterial({ color: '#cfc6b8', roughness: 0.82 });
  const ceilingMat = new THREE.MeshStandardMaterial({ color: '#f4f4f0', roughness: 0.92 });
  const darkMetalMat = new THREE.MeshStandardMaterial({ color: '#2b2f35', roughness: 0.35, metalness: 0.75 });
  const bronzeMat = new THREE.MeshStandardMaterial({ color: '#3d3635', roughness: 0.38, metalness: 0.62 });
  const brassMat = new THREE.MeshStandardMaterial({ color: '#c9a35e', roughness: 0.28, metalness: 0.85 });
  const oakMat = new THREE.MeshStandardMaterial({ color: '#b58454', roughness: 0.56, metalness: 0.04 });
  const walnutMat = new THREE.MeshStandardMaterial({ color: '#6b4a32', roughness: 0.50, metalness: 0.06 });
  const whiteLacquerMat = new THREE.MeshStandardMaterial({ color: '#ece9e2', roughness: 0.32, metalness: 0.06 });
  const marbleTopMat = new THREE.MeshStandardMaterial({ map: floorTextures.marble, roughness: 0.22, metalness: 0.08 });
  const fabricBeigeMat = new THREE.MeshStandardMaterial({ color: '#ddd4c7', roughness: 0.92 });
  const fabricTaupeMat = new THREE.MeshStandardMaterial({ color: '#9c8f80', roughness: 0.92 });
  const fabricOliveMat = new THREE.MeshStandardMaterial({ color: '#7a8770', roughness: 0.90 });
  const ceramicWhiteMat = new THREE.MeshStandardMaterial({ color: '#f8fafc', roughness: 0.18, metalness: 0.06 });
  const chromeMat = new THREE.MeshStandardMaterial({ color: '#d8dee4', roughness: 0.16, metalness: 0.92 });
  const foliageMat = new THREE.MeshStandardMaterial({ color: '#426b3c', roughness: 0.82 });
  const foliageLightMat = new THREE.MeshStandardMaterial({ color: '#5d8a4b', roughness: 0.80 });
  const windowGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#7fb5cf', transparent: true, opacity: 0.34,
    roughness: 0.08, metalness: 0.22, reflectivity: 0.88, side: THREE.DoubleSide
  });
  const balustradeGlassMat = new THREE.MeshPhysicalMaterial({
    color: '#9ecae0', transparent: true, opacity: 0.28,
    roughness: 0.06, metalness: 0.15, side: THREE.DoubleSide
  });
  const warmEmissiveMat = new THREE.MeshStandardMaterial({
    color: '#fff6e5', emissive: '#ffcf86', emissiveIntensity: 0.15, roughness: 0.3
  });

  // ---------------- Lighting Setup (Dynamic Day / Golden Hour / Night) ----------------
  const hemiLight = new THREE.HemisphereLight('#d9ecff', '#8f7d65', 0.82);
  scene.add(hemiLight);

  const sunLight = new THREE.DirectionalLight('#fff6e8', 2.2);
  sunLight.castShadow = true;
  sunLight.shadow.mapSize.set(2048, 2048);
  sunLight.shadow.camera.near = 1;
  sunLight.shadow.camera.far = 95;
  sunLight.shadow.camera.left = -28;
  sunLight.shadow.camera.right = 28;
  sunLight.shadow.camera.top = 28;
  sunLight.shadow.camera.bottom = -28;
  sunLight.shadow.bias = -0.0005;
  sunLight.shadow.normalBias = 0.03;
  scene.add(sunLight);

  const interiorPointLights = [];
  let poolGlowLight = null;
  let poolWaterMesh = null;

  // ---------------- Root Export Group (Everything exported to .glb) ----------------
  const villaExportGroup = new THREE.Group();
  villaExportGroup.name = VILLA.project_name + '_3D_Villa';
  scene.add(villaExportGroup);

  // Subtle Ground Surround Plane (outside export group or keep minimal plinth in export)
  const surroundGround = new THREE.Mesh(
    new THREE.PlaneGeometry(180, 180),
    new THREE.MeshStandardMaterial({ color: '#c8bfb0', roughness: 0.96 })
  );
  surroundGround.rotation.x = -Math.PI / 2;
  surroundGround.position.y = -0.26;
  surroundGround.receiveShadow = true;
  scene.add(surroundGround);

  // Helper: add shadow-casting box positioned by center (x, y, z)
  function addBox(parent, w, h, d, x, y, z, mat, cast = true, recv = true) {
    if (w <= 0.005 || h <= 0.005 || d <= 0.005) return null;
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    m.position.set(x, y, z);
    m.castShadow = cast;
    m.receiveShadow = recv;
    parent.add(m);
    return m;
  }

  function addTree(parent, x, z, scale = 1.0) {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.08 * scale, 0.13 * scale, 1.8 * scale, 8), walnutMat);
    trunk.position.y = 0.9 * scale;
    trunk.castShadow = true;
    g.add(trunk);
    const c1 = new THREE.Mesh(new THREE.DodecahedronGeometry(0.95 * scale, 1), foliageMat);
    c1.position.set(0, 2.25 * scale, 0); c1.castShadow = true; c1.receiveShadow = true;
    g.add(c1);
    const c2 = new THREE.Mesh(new THREE.DodecahedronGeometry(0.68 * scale, 1), foliageLightMat);
    c2.position.set(0.42 * scale, 2.55 * scale, -0.25 * scale); c2.castShadow = true;
    g.add(c2);
    const c3 = new THREE.Mesh(new THREE.DodecahedronGeometry(0.62 * scale, 1), foliageMat);
    c3.position.set(-0.38 * scale, 2.4 * scale, 0.3 * scale); c3.castShadow = true;
    g.add(c3);
    parent.add(g);
  }

  function addPlanter(parent, x, y, z, w = 0.7, d = 0.45) {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    addBox(g, w, 0.42, d, 0, 0.21, 0, slabEdgeMat);
    const bush = new THREE.Mesh(new THREE.DodecahedronGeometry(Math.min(w, d) * 0.48, 1), foliageLightMat);
    bush.position.y = 0.62; bush.scale.set(w / Math.min(w, d) * 0.85, 0.85, 0.85);
    bush.castShadow = true;
    g.add(bush);
    parent.add(g);
  }

  // ---------------- Coordinate Centering ----------------
  const sp = VILLA.site_plot;
  const siteCx = sp.x + sp.w * 0.5;
  const siteCz = -(sp.y + sp.h * 0.5);
  const bnds = VILLA.bounds;
  const bldgCx = (bnds.min_x + bnds.max_x) * 0.5;
  const bldgCz = -((bnds.min_y + bnds.max_y) * 0.5);

  // ---------------- 1. Site Plot, Garden Lawn, Boundary Wall & Swimming Pool ----------------
  const siteGroup = new THREE.Group();
  siteGroup.name = 'Site_Plot_Landscape';
  villaExportGroup.add(siteGroup);

  // Main plot concrete plinth
  addBox(siteGroup, sp.w + 0.4, 0.24, sp.h + 0.4, siteCx, -0.13, siteCz, slabEdgeMat, false, true);

  // Lawn base across full site plot (building slab sits cleanly above at y=0)
  const lawnMat = new THREE.MeshStandardMaterial({ map: grassTex, roughness: 0.94 });
  addBox(siteGroup, sp.w - 0.36, 0.03, sp.h - 0.36, siteCx, -0.005, siteCz, sp.is_synthetic_plinth ? outdoorFloorMat : lawnMat, false, true);

  // Stone paved driveway/walkway to main south entrance
  if (!sp.is_synthetic_plinth) {
    const pathW = 2.6;
    const pathLen = Math.max(1.2, bnds.min_y - sp.y);
    if (pathLen > 0.5) {
      addBox(siteGroup, pathW, 0.045, pathLen + 0.4, bldgCx - 1.5, 0.01, -(sp.y + pathLen * 0.5), outdoorFloorMat, false, true);
    }

    // Perimeter Boundary Wall (2.05m high, 0.22m thick) with South Architectural Entry Gate
    const bwH = 2.05, bwT = 0.22;
    const sx0 = sp.x, sx1 = sp.x + sp.w;
    const szN = -(sp.y + sp.h), szS = -sp.y;
    const gateW = 3.6;
    const gateCx = Math.max(sx0 + 2.4, Math.min(sx1 - 2.4, bldgCx - 1.5));
    const gateX0 = gateCx - gateW * 0.5;
    const gateX1 = gateCx + gateW * 0.5;

    // North, West, East perimeter walls
    addBox(siteGroup, sp.w, bwH, bwT, siteCx, bwH * 0.5, szN + bwT * 0.5, extWallMat);
    addBox(siteGroup, bwT, bwH, sp.h, sx0 + bwT * 0.5, bwH * 0.5, siteCz, extWallMat);
    addBox(siteGroup, bwT, bwH, sp.h, sx1 - bwT * 0.5, bwH * 0.5, siteCz, extWallMat);
    // South wall split around architectural gate
    if (gateX0 - sx0 > 0.4) {
      const lw = gateX0 - sx0;
      addBox(siteGroup, lw, bwH, bwT, sx0 + lw * 0.5, bwH * 0.5, szS - bwT * 0.5, extWallMat);
    }
    if (sx1 - gateX1 > 0.4) {
      const rw = sx1 - gateX1;
      addBox(siteGroup, rw, bwH, bwT, gateX1 + rw * 0.5, bwH * 0.5, szS - bwT * 0.5, extWallMat);
    }
    // Gate piers + bronze slatted modern villa gate
    addBox(siteGroup, 0.42, bwH + 0.25, 0.42, gateX0, (bwH + 0.25) * 0.5, szS - 0.16, bronzeMat);
    addBox(siteGroup, 0.42, bwH + 0.25, 0.42, gateX1, (bwH + 0.25) * 0.5, szS - 0.16, bronzeMat);
    addBox(siteGroup, gateW - 0.35, 0.08, 0.08, gateCx, bwH - 0.15, szS - 0.15, bronzeMat);
    addBox(siteGroup, gateW - 0.35, 0.08, 0.08, gateCx, 0.20, szS - 0.15, bronzeMat);
    const slats = 11;
    for (let s = 0; s < slats; s++) {
      const slatY = 0.34 + s * ((bwH - 0.62) / (slats - 1));
      addBox(siteGroup, gateW - 0.42, 0.075, 0.04, gateCx, slatY, szS - 0.15, oakMat);
    }
    // Gate pier warm sconces
    addBox(siteGroup, 0.16, 0.24, 0.12, gateX0, 1.55, szS + 0.08, warmEmissiveMat, false, false);
    addBox(siteGroup, 0.16, 0.24, 0.12, gateX1, 1.55, szS + 0.08, warmEmissiveMat, false, false);

    // Decorative garden trees placed safely in perimeter garden zones
    const treeCandidates = [
      [sp.x + 1.5, -(sp.y + 1.6), 0.95],
      [sp.x + sp.w - 1.5, -(sp.y + sp.h - 1.6), 1.05],
      [sp.x + 1.5, -(sp.y + sp.h - 1.6), 1.1],
      [sp.x + sp.w * 0.5, -(sp.y + sp.h - 1.2), 0.9],
    ];
    for (const [tx, tz, sc] of treeCandidates) {
      const y2d = -tz;
      const insideBldg = (tx >= bnds.min_x - 0.9 && tx <= bnds.max_x + 0.9 && y2d >= bnds.min_y - 0.9 && y2d <= bnds.max_y + 0.9);
      const pool = sp.pool;
      const insidePool = pool && (tx >= pool.x - 0.8 && tx <= pool.x + pool.w + 0.8 && y2d >= pool.y - 0.8 && y2d <= pool.y + pool.h + 0.8);
      if (!insideBldg && !insidePool) {
        addTree(siteGroup, tx, tz, sc);
      }
    }
  }

  // Swimming Pool with Travertine Deck & Animated Water Surface
  if (sp.pool && sp.pool.w > 0.5 && sp.pool.h > 0.5) {
    const p = sp.pool;
    const pcx = p.x + p.w * 0.5;
    const pcz = -(p.y + p.h * 0.5);
    // Poolside travertine sun deck
    addBox(siteGroup, p.w + 1.5, 0.06, p.h + 1.5, pcx, 0.025, pcz, outdoorFloorMat, false, true);
    // Raised travertine coping curb
    const curb = 0.24, cH = 0.12;
    addBox(siteGroup, p.w + curb * 2, cH, curb, pcx, cH * 0.5, -(p.y) + curb * 0.5, slabEdgeMat);
    addBox(siteGroup, p.w + curb * 2, cH, curb, pcx, cH * 0.5, -(p.y + p.h) - curb * 0.5, slabEdgeMat);
    addBox(siteGroup, curb, cH, p.h, p.x - curb * 0.5, cH * 0.5, pcz, slabEdgeMat);
    addBox(siteGroup, curb, cH, p.h, p.x + p.w + curb * 0.5, cH * 0.5, pcz, slabEdgeMat);
    // Mosaic pool basin floor
    const poolFloorMat = new THREE.MeshStandardMaterial({ map: poolTileTex, roughness: 0.25 });
    addBox(siteGroup, p.w, 0.04, p.h, pcx, 0.03, pcz, poolFloorMat, false, true);
    // Animated translucent water surface
    const waterGeo = new THREE.PlaneGeometry(p.w - 0.04, p.h - 0.04, 18, 24);
    waterGeo.rotateX(-Math.PI / 2);
    const waterMat = new THREE.MeshPhysicalMaterial({
      color: '#19b5d8', emissive: '#065f75', emissiveIntensity: 0.18,
      transparent: true, opacity: 0.72, roughness: 0.08, metalness: 0.12, reflectivity: 0.9
    });
    poolWaterMesh = new THREE.Mesh(waterGeo, waterMat);
    poolWaterMesh.position.set(pcx, 0.095, pcz);
    poolWaterMesh.userData.basePos = waterGeo.attributes.position.array.slice();
    siteGroup.add(poolWaterMesh);

    poolGlowLight = new THREE.PointLight('#38bdf8', 0.0, 12, 1.8);
    poolGlowLight.position.set(pcx, 0.65, pcz);
    scene.add(poolGlowLight);

    // 2 Poolside Sun Loungers along deck edge if space allows
    const loungerZ = -(p.y + p.h + 0.55);
    if (p.y + p.h + 1.0 < sp.y + sp.h) {
      for (const lx of [pcx - 0.8, pcx + 0.8]) {
        const lg = new THREE.Group();
        lg.position.set(lx, 0.06, loungerZ);
        addBox(lg, 0.70, 0.16, 1.65, 0, 0.16, 0, oakMat);
        addBox(lg, 0.64, 0.09, 1.55, 0, 0.28, 0, fabricBeigeMat);
        siteGroup.add(lg);
      }
    }
  }

  // ---------------- Wall Classification Utilities (Matching CAD Engine 1:1) ----------------
  function mergeIntervals(intervals) {
    if (!intervals.length) return [];
    const arr = intervals.slice().sort((a, b) => a[0] - b[0]);
    const out = [arr[0].slice()];
    for (let i = 1; i < arr.length; i++) {
      const [a, b] = arr[i];
      const prev = out[out.length - 1];
      if (a <= prev[1] + EPS) prev[1] = Math.max(prev[1], b);
      else out.push([a, b]);
    }
    return out;
  }

  function intervalContains(intervals, mid) {
    return intervals.some(([a, b]) => a - EPS <= mid && mid <= b + EPS);
  }

  function isOutdoorRoom(r) {
    if (r.is_outdoor) return true;
    return /balcony|terrace|pergola|garden|roof\s*deck/i.test(r.name || '');
  }

  function isWetRoom(r) {
    if (r.wet_area) return true;
    return /bath|wc|toilet|powder|shower/i.test(r.name || '');
  }

  // ---------------- 2. Procedural 3D Furniture Builder (Strict Room-Bounds Safety) ----------------
  function addFurnitureForRoom(parent, r, elevY, floorH) {
    const name = String(r.name || '').toLowerCase();
    const wallPad = 0.34;
    const x0 = r.x + wallPad, x1 = r.x + r.w - wallPad;
    const y0 = r.y + wallPad, y1 = r.y + r.h - wallPad;
    const rw = x1 - x0, rd = y1 - y0;
    if (rw < 0.7 || rd < 0.7) return;
    const cx = (x0 + x1) * 0.5;
    const cz = -((y0 + y1) * 0.5);

    // Helper: create a local group centered at (cx, elevY, cz) and auto-fit within (maxW, maxD)
    function placeFitted(fw, fd, buildFn, customCx = cx, customCz = cz, availW = rw, availD = rd) {
      const g = new THREE.Group();
      buildFn(g);
      const s = Math.min(1.0, (availW * 0.94) / fw, (availD * 0.94) / fd);
      g.scale.set(s, Math.min(1.0, s * 1.06), s);
      g.position.set(customCx, elevY, customCz);
      parent.add(g);
      return g;
    }

    // A. 3D U-Shaped Connecting Staircase
    if (/stair/.test(name)) {
      const sg = new THREE.Group();
      const sw = r.w - 0.36;
      const sd = r.h - 0.36;
      const sx0 = r.x + 0.18;
      const sy0 = r.y + 0.18;
      const landingD = Math.min(1.1, sd * 0.30);
      const runLen = Math.max(1.2, sd - landingD - 0.35);
      const flightW = Math.max(0.75, (sw - 0.16) * 0.5);
      const nSteps = 8;
      const halfH = floorH * 0.5;
      const stepRise = halfH / nSteps;
      const stepRun = runLen / nSteps;

      // Flight 1 (West side going North: +y -> -z)
      for (let i = 0; i < nSteps; i++) {
        const ty = elevY + (i + 0.5) * stepRise;
        const tz = -(sy0 + 0.25 + (i + 0.5) * stepRun);
        addBox(sg, flightW, 0.06, stepRun + 0.03, sx0 + flightW * 0.5, ty, tz, oakMat);
        addBox(sg, flightW - 0.08, stepRise, 0.05, sx0 + flightW * 0.5, ty - stepRise * 0.5, tz + stepRun * 0.45, slabEdgeMat);
      }
      // Mid-Landing (North side)
      addBox(sg, sw, 0.14, landingD, sx0 + sw * 0.5, elevY + halfH - 0.04, -(sy0 + sd - landingD * 0.5), oakMat);
      // Flight 2 (East side returning South: -y -> +z)
      for (let i = 0; i < nSteps; i++) {
        const ty = elevY + halfH + (i + 0.5) * stepRise;
        const tz = -(sy0 + 0.25 + (nSteps - 1 - i + 0.5) * stepRun);
        addBox(sg, flightW, 0.06, stepRun + 0.03, sx0 + sw - flightW * 0.5, ty, tz, oakMat);
        addBox(sg, flightW - 0.08, stepRise, 0.05, sx0 + sw - flightW * 0.5, ty - stepRise * 0.5, tz - stepRun * 0.45, slabEdgeMat);
      }
      // Central glass balustrade divider
      addBox(sg, 0.04, floorH * 0.65, runLen, sx0 + sw * 0.5, elevY + floorH * 0.48, -(sy0 + 0.25 + runLen * 0.5), balustradeGlassMat, false, false);
      addBox(sg, 0.06, 0.05, runLen, sx0 + sw * 0.5, elevY + floorH * 0.82, -(sy0 + 0.25 + runLen * 0.5), oakMat);
      parent.add(sg);
      return;
    }

    // B. Combined Reception & Dining (Split into Lounge + Dining Clusters)
    if (/reception/.test(name) && /dining/.test(name)) {
      const splitX = rw >= rd;
      if (splitX) {
        const halfW = rw * 0.48;
        buildLivingCluster(x0 + halfW * 0.5, cz, halfW, rd);
        buildDiningCluster(x1 - halfW * 0.5, cz, halfW, rd);
      } else {
        const halfD = rd * 0.48;
        buildLivingCluster(cx, -(y0 + halfD * 0.5), rw, halfD);
        buildDiningCluster(cx, -(y1 - halfD * 0.5), rw, halfD);
      }
      return;
    }

    function buildLivingCluster(lcx, lcz, lw, ld) {
      placeFitted(3.2, 2.7, (g) => {
        // Area rug
        addBox(g, 2.9, 0.018, 2.2, 0, 0.01, 0.05, fabricTaupeMat, false, true);
        // 3-Seater Sofa (facing -Z toward TV)
        addBox(g, 2.35, 0.36, 0.90, 0, 0.22, 0.68, fabricBeigeMat);
        addBox(g, 2.35, 0.44, 0.20, 0, 0.58, 1.04, fabricBeigeMat);
        addBox(g, 0.20, 0.32, 0.90, -1.08, 0.48, 0.68, fabricBeigeMat);
        addBox(g, 0.20, 0.32, 0.90, 1.08, 0.48, 0.68, fabricBeigeMat);
        // Accent Cushions
        addBox(g, 0.42, 0.36, 0.14, -0.78, 0.58, 0.86, fabricOliveMat);
        addBox(g, 0.42, 0.36, 0.14, 0.78, 0.58, 0.86, fabricTaupeMat);
        // Coffee Table (Travertine/Oak)
        addBox(g, 1.25, 0.07, 0.68, 0, 0.38, -0.18, marbleTopMat);
        addBox(g, 0.24, 0.34, 0.42, -0.35, 0.17, -0.18, oakMat);
        addBox(g, 0.24, 0.34, 0.42, 0.35, 0.17, -0.18, oakMat);
        // Accent Armchair
        addBox(g, 0.78, 0.34, 0.76, 1.15, 0.20, -0.22, fabricOliveMat);
        addBox(g, 0.20, 0.42, 0.76, 1.44, 0.52, -0.22, fabricOliveMat);
        // Floating Walnut TV Console + Flat-Screen TV
        addBox(g, 2.15, 0.38, 0.42, 0, 0.28, -1.12, walnutMat);
        addBox(g, 1.45, 0.82, 0.05, 0, 1.08, -1.24, darkMetalMat);
        // Indoor Potted Plant
        addPlanter(g, -1.32, 0, -1.06, 0.42, 0.42);
      }, lcx, lcz, lw, ld);
    }

    function buildDiningCluster(dcx, dcz, dw, dd) {
      placeFitted(2.6, 2.1, (g) => {
        // Dining Table
        addBox(g, 2.05, 0.06, 1.02, 0, 0.75, 0, marbleTopMat);
        addBox(g, 0.22, 0.72, 0.52, -0.68, 0.36, 0, walnutMat);
        addBox(g, 0.22, 0.72, 0.52, 0.68, 0.36, 0, walnutMat);
        // 6 Dining Chairs (3 North, 3 South)
        for (const ox of [-0.66, 0.0, 0.66]) {
          for (const side of [-1, 1]) {
            const czPos = side * 0.68;
            addBox(g, 0.46, 0.06, 0.46, ox, 0.45, czPos, fabricTaupeMat);
            addBox(g, 0.44, 0.42, 0.06, ox, 0.68, czPos + side * 0.20, oakMat);
            addBox(g, 0.05, 0.44, 0.05, ox - 0.18, 0.22, czPos - 0.16, walnutMat);
            addBox(g, 0.05, 0.44, 0.05, ox + 0.18, 0.22, czPos - 0.16, walnutMat);
            addBox(g, 0.05, 0.44, 0.05, ox - 0.18, 0.22, czPos + 0.16, walnutMat);
            addBox(g, 0.05, 0.44, 0.05, ox + 0.18, 0.22, czPos + 0.16, walnutMat);
          }
        }
      }, dcx, dcz, dw, dd);
    }

    // C. Living / Reception / Lounge / Penthouse Living
    if (/living|reception|lounge|nook|penthouse/.test(name)) {
      buildLivingCluster(cx, cz, rw, rd);
      return;
    }

    // D. Dining Room
    if (/dining/.test(name)) {
      buildDiningCluster(cx, cz, rw, rd);
      return;
    }

    // E. Bedrooms (Master & Standard)
    if (/bed|master\s*suite/.test(name) && !/bath|dress/.test(name)) {
      const isMaster = /master/.test(name);
      placeFitted(isMaster ? 3.5 : 2.9, 3.1, (g) => {
        const bw = isMaster ? 1.90 : 1.55;
        // Soft rug
        addBox(g, bw + 0.9, 0.016, 2.3, 0, 0.01, 0.1, fabricTaupeMat, false, true);
        // Bed frame + Headboard (on North side -Z)
        addBox(g, bw + 0.16, 0.26, 2.10, 0, 0.16, -0.15, walnutMat);
        addBox(g, bw + 0.46, 1.15, 0.14, 0, 0.62, -1.16, fabricTaupeMat);
        // Mattress + Duvet + Pillows
        addBox(g, bw, 0.24, 1.98, 0, 0.41, -0.14, ceramicWhiteMat);
        addBox(g, bw + 0.04, 0.10, 1.32, 0, 0.51, 0.18, fabricBeigeMat);
        addBox(g, bw * 0.40, 0.14, 0.44, -bw * 0.23, 0.58, -0.82, ceramicWhiteMat);
        addBox(g, bw * 0.40, 0.14, 0.44, bw * 0.23, 0.58, -0.82, ceramicWhiteMat);
        // 2 Nightstands + Warm Lamps
        for (const side of [-1, 1]) {
          const nx = side * (bw * 0.5 + 0.36);
          addBox(g, 0.48, 0.46, 0.42, nx, 0.23, -0.94, oakMat);
          addBox(g, 0.16, 0.26, 0.16, nx, 0.60, -0.94, warmEmissiveMat, false, false);
        }
        // Built-in Wardrobe along East side if room is wide
        if (!isMaster) {
          addBox(g, 0.56, 2.20, 1.70, 1.16, 1.10, 0.15, whiteLacquerMat);
          addBox(g, 0.03, 1.30, 0.04, 0.87, 1.10, -0.05, brassMat);
          addBox(g, 0.03, 1.30, 0.04, 0.87, 1.10, 0.25, brassMat);
        } else {
          // Master bed-end ottoman bench
          addBox(g, 1.40, 0.42, 0.45, 0, 0.21, 1.24, fabricOliveMat);
        }
      });
      return;
    }

    // F. Dressing / Walk-In Closet
    if (/dress|closet|wardrobe/.test(name)) {
      placeFitted(2.4, 2.2, (g) => {
        addBox(g, 0.55, 2.25, 2.0, -0.90, 1.125, 0, oakMat);
        addBox(g, 0.55, 2.25, 2.0, 0.90, 1.125, 0, oakMat);
        addBox(g, 0.72, 0.44, 0.72, 0, 0.22, 0, fabricBeigeMat);
      });
      return;
    }

    // G. Kitchen (L-Counter + Upper Cabinets + Fridge + Optional Island)
    if (/kitchen/.test(name)) {
      const hasIsland = rw >= 3.1 && rd >= 2.8;
      placeFitted(3.4, 3.0, (g) => {
        // North main counter
        addBox(g, 3.2, 0.86, 0.62, 0, 0.43, -1.16, whiteLacquerMat);
        addBox(g, 3.24, 0.05, 0.66, 0, 0.885, -1.16, marbleTopMat);
        // Sink + Faucet
        addBox(g, 0.62, 0.03, 0.44, -0.35, 0.915, -1.16, chromeMat);
        addBox(g, 0.04, 0.28, 0.04, -0.35, 1.05, -1.36, chromeMat);
        // Upper wall cabinets
        addBox(g, 2.30, 0.74, 0.36, -0.45, 1.88, -1.28, oakMat);
        // West L-return counter + Cooktop
        addBox(g, 0.62, 0.86, 2.10, -1.29, 0.43, 0.16, whiteLacquerMat);
        addBox(g, 0.66, 0.05, 2.14, -1.29, 0.885, 0.16, marbleTopMat);
        addBox(g, 0.52, 0.03, 0.72, -1.29, 0.915, 0.15, darkMetalMat);
        // Brushed Steel Double-Door Fridge (NE corner)
        addBox(g, 0.84, 1.98, 0.74, 1.18, 0.99, -1.10, chromeMat);
        // Kitchen Island + 2 Stools (when room is spacious)
        if (hasIsland) {
          addBox(g, 1.55, 0.88, 0.76, 0.45, 0.44, 0.42, oakMat);
          addBox(g, 1.64, 0.05, 0.84, 0.45, 0.905, 0.42, marbleTopMat);
          for (const sx of [0.10, 0.80]) {
            addBox(g, 0.34, 0.64, 0.34, sx, 0.32, 1.04, darkMetalMat);
            addBox(g, 0.36, 0.07, 0.36, sx, 0.67, 1.04, fabricBeigeMat);
          }
        }
      });
      return;
    }

    // H. Bathrooms / WC / Master Bath
    if (isWetRoom(r)) {
      const hasTub = (r.w * r.h) >= 5.8;
      placeFitted(hasTub ? 2.5 : 1.9, 2.0, (g) => {
        // Floating Oak Vanity + Ceramic Basin + Backlit Mirror
        addBox(g, 0.92, 0.50, 0.48, -0.35, 0.56, -0.72, oakMat);
        addBox(g, 0.96, 0.04, 0.52, -0.35, 0.83, -0.72, marbleTopMat);
        addBox(g, 0.44, 0.13, 0.34, -0.35, 0.91, -0.72, ceramicWhiteMat);
        addBox(g, 0.82, 0.76, 0.04, -0.35, 1.52, -0.94, chromeMat);
        // Wall-hung WC
        addBox(g, 0.38, 0.36, 0.54, 0.56, 0.34, -0.66, ceramicWhiteMat);
        addBox(g, 0.42, 0.12, 0.14, 0.56, 0.95, -0.92, chromeMat);
        // Walk-in Glass Shower Enclosure
        addBox(g, 0.88, 0.06, 0.88, 0.45, 0.03, 0.52, ceramicWhiteMat);
        addBox(g, 0.03, 2.05, 0.88, 0.02, 1.05, 0.52, balustradeGlassMat, false, false);
        addBox(g, 0.04, 1.85, 0.04, 0.82, 1.15, 0.52, chromeMat);
        // Freestanding Tub in Master Bath
        if (hasTub) {
          addBox(g, 1.15, 0.54, 0.70, -0.62, 0.27, 0.56, ceramicWhiteMat);
        }
      });
      return;
    }

    // I. Outdoor Terraces / Balconies / Roof Pergola Terrace
    if (isOutdoorRoom(r)) {
      placeFitted(2.8, 2.0, (g) => {
        // Outdoor Teak Lounge Sofa + Table + Planters
        addBox(g, 1.90, 0.30, 0.78, 0, 0.18, 0.46, oakMat);
        addBox(g, 1.82, 0.12, 0.72, 0, 0.38, 0.46, fabricBeigeMat);
        addBox(g, 1.90, 0.36, 0.14, 0, 0.52, 0.78, oakMat);
        addBox(g, 1.05, 0.32, 0.60, 0, 0.16, -0.34, oakMat);
        addPlanter(g, -1.16, 0, -0.68, 0.46, 0.46);
        addPlanter(g, 1.16, 0, -0.68, 0.46, 0.46);
      });
      return;
    }

    // J. Service / Laundry / Storage
    if (/service|laundry|utility|storage/.test(name)) {
      placeFitted(2.0, 1.8, (g) => {
        addBox(g, 0.65, 0.85, 0.62, -0.50, 0.425, -0.55, ceramicWhiteMat);
        addBox(g, 0.65, 0.85, 0.62, 0.22, 0.425, -0.55, ceramicWhiteMat);
        addBox(g, 1.65, 0.05, 0.66, -0.10, 0.88, -0.55, oakMat);
      });
    }
  }

  // ---------------- 3. Build Floor-by-Floor Architectural Geometry ----------------
  const floorGroups = [];
  const roofTopCapGroup = new THREE.Group();
  roofTopCapGroup.name = 'Roof_Top_Cap';
  villaExportGroup.add(roofTopCapGroup);

  const extT = VILLA.exterior_wall_m || 0.25;
  const intT = VILLA.interior_wall_m || 0.12;
  const maxLightsBudget = 9;
  let lightsPlaced = 0;

  VILLA.floors.forEach((fl, flIdx) => {
    const flGroup = new THREE.Group();
    flGroup.name = 'Floor_' + fl.floor_id;
    villaExportGroup.add(flGroup);
    floorGroups.push({
      floor_id: fl.floor_id,
      label: fl.label,
      label_ar: fl.label_ar,
      elevation_m: fl.elevation_m,
      height_m: fl.height_m,
      group: flGroup,
    });

    const elevY = fl.elevation_m;
    const flH = fl.height_m;
    const rooms = fl.rooms || [];
    if (!rooms.length) return;

    const hAbove = new Map();
    const hBelow = new Map();
    const vRight = new Map();
    const vLeft = new Map();
    const hOutdoorAbove = new Map();
    const hOutdoorBelow = new Map();
    const vOutdoorRight = new Map();
    const vOutdoorLeft = new Map();
    const hOps = new Map();
    const vOps = new Map();

    const pushMap = (map, k, val) => {
      const key = Number(k.toFixed(4));
      if (!map.has(key)) map.set(key, []);
      map.get(key).push(val);
    };

    // Floor Slabs + Ceiling Lights + Furniture + Collect Edges & Openings
    rooms.forEach((r) => {
      const x = Number(r.x), y = Number(r.y), w = Number(r.w), h = Number(r.h);
      const rcx = x + w * 0.5;
      const rcz = -(y + h * 0.5);
      const outdoor = isOutdoorRoom(r);
      const wet = isWetRoom(r);
      const isStair = /stair/i.test(r.name || '');

      // Structural Floor Slab beneath this room (thickness 0.20m)
      // Leave stairwell open on upper floors so stairs connect cleanly between floors!
      if (!(isStair && flIdx > 0)) {
        addBox(flGroup, w + 0.04, 0.18, h + 0.04, rcx, elevY - 0.10, rcz, slabEdgeMat, true, true);
        // Finished top flooring surface
        const topMat = outdoor ? outdoorFloorMat : (wet ? wetFloorMat : intFloorMat);
        addBox(flGroup, w - 0.04, 0.024, h - 0.04, rcx, elevY + 0.002, rcz, topMat, false, true);
      }

      // Ceiling Spot Puck + 3000K PointLight for key enclosed rooms
      if (!outdoor) {
        const puckParent = (flIdx === VILLA.floors.length - 1) ? roofTopCapGroup : flGroup;
        if (flIdx === VILLA.floors.length - 1) {
          // Top floor enclosed rooms get cantilevered modern roof slab + parapet inside roofTopCapGroup
          addBox(roofTopCapGroup, w + extT * 2 + 0.35, 0.24, h + extT * 2 + 0.35, rcx, elevY + flH + 0.12, rcz, slabEdgeMat, true, true);
          addBox(roofTopCapGroup, w - 0.04, 0.03, h - 0.04, rcx, elevY + flH - 0.015, rcz, ceilingMat, false, false);
        }
        // Subtle recessed warm ceiling luminaire puck
        addBox(puckParent, 0.28, 0.03, 0.28, rcx, elevY + flH - 0.05, rcz, warmEmissiveMat, false, false);

        if (lightsPlaced < maxLightsBudget && (w * h >= 14 || /living|reception|master|kitchen|penthouse/i.test(r.name || ''))) {
          const pl = new THREE.PointLight('#ffd699', 0.0, 14, 1.7);
          pl.position.set(rcx, elevY + flH - 0.35, rcz);
          pl.userData.floorIndex = flIdx;
          flGroup.add(pl);
          interiorPointLights.push(pl);
          lightsPlaced++;
        }
      }

      // Pergola overhead structure for Roof Terrace / Pergola zones
      if (/pergola|roof\s*terrace/i.test(r.name || '')) {
        const pH = Math.min(2.75, flH - 0.1);
        const px0 = x + 0.35, px1 = x + w - 0.35;
        const pz0 = -(y + 0.35), pz1 = -(y + h - 0.35);
        // 4 Dark bronze corner steel columns
        for (const cxp of [px0, px1]) {
          for (const czp of [pz0, pz1]) {
            addBox(flGroup, 0.14, pH, 0.14, cxp, elevY + pH * 0.5, czp, bronzeMat);
          }
        }
        // Perimeter header beams
        addBox(flGroup, px1 - px0 + 0.2, 0.16, 0.14, (px0 + px1) * 0.5, elevY + pH, pz0, bronzeMat);
        addBox(flGroup, px1 - px0 + 0.2, 0.16, 0.14, (px0 + px1) * 0.5, elevY + pH, pz1, bronzeMat);
        addBox(flGroup, 0.14, 0.16, Math.abs(pz1 - pz0), px0, elevY + pH, (pz0 + pz1) * 0.5, bronzeMat);
        addBox(flGroup, 0.14, 0.16, Math.abs(pz1 - pz0), px1, elevY + pH, (pz0 + pz1) * 0.5, bronzeMat);
        // Cedar wood shade slats casting realistic linear shadows
        const spanX = px1 - px0;
        const nSlats = Math.max(6, Math.floor(spanX / 0.36));
        for (let s = 1; s < nSlats; s++) {
          const sxp = px0 + s * (spanX / nSlats);
          addBox(flGroup, 0.07, 0.11, Math.abs(pz1 - pz0) - 0.1, sxp, elevY + pH + 0.02, (pz0 + pz1) * 0.5, oakMat);
        }
      }

      // Register room wall edges
      pushMap(hAbove, y, [x, x + w]);
      pushMap(hBelow, y + h, [x, x + w]);
      pushMap(vRight, x, [y, y + h]);
      pushMap(vLeft, x + w, [y, y + h]);
      if (outdoor) {
        pushMap(hOutdoorAbove, y, [x, x + w]);
        pushMap(hOutdoorBelow, y + h, [x, x + w]);
        pushMap(vOutdoorRight, x, [y, y + h]);
        pushMap(vOutdoorLeft, x + w, [y, y + h]);
      }

      // Doors
      (r.doors || []).forEach((d) => {
        const wall = String(d.wall || 'S').toUpperCase();
        const off = Number(d.offset_m || 0.5);
        const dw = Number(d.width_m || 0.9);
        if (wall === 'S' || wall === 'N') {
          const s = Math.max(x + 0.06, Math.min(x + off, x + w - dw - 0.06));
          const e = Math.min(x + w - 0.06, s + dw);
          if (e > s + 0.15) pushMap(hOps, wall === 'S' ? y : (y + h), { kind: 'door', wall, start: s, end: e });
        } else if (wall === 'W' || wall === 'E') {
          const s = Math.max(y + 0.06, Math.min(y + off, y + h - dw - 0.06));
          const e = Math.min(y + h - 0.06, s + dw);
          if (e > s + 0.15) pushMap(vOps, wall === 'W' ? x : (x + w), { kind: 'door', wall, start: s, end: e });
        }
      });

      // Windows
      (r.windows || []).forEach((win) => {
        const wall = String(win.wall || 'S').toUpperCase();
        const off = Number(win.offset_m || 0.5);
        const ww = Number(win.width_m || 1.5);
        const isHighSill = wet;
        const isFullHeight = ww >= 2.5 || /terrace|balcony|reception/i.test(r.name || '');
        if (wall === 'S' || wall === 'N') {
          const s = Math.max(x + 0.06, Math.min(x + off, x + w - ww - 0.06));
          const e = Math.min(x + w - 0.06, s + ww);
          if (e > s + 0.15) pushMap(hOps, wall === 'S' ? y : (y + h), { kind: 'window', wall, start: s, end: e, isHighSill, isFullHeight });
        } else if (wall === 'W' || wall === 'E') {
          const s = Math.max(y + 0.06, Math.min(y + off, y + h - ww - 0.06));
          const e = Math.min(y + h - 0.06, s + ww);
          if (e > s + 0.15) pushMap(vOps, wall === 'W' ? x : (x + w), { kind: 'window', wall, start: s, end: e, isHighSill, isFullHeight });
        }
      });

      // Procedural 3D Furniture
      addFurnitureForRoom(flGroup, r, elevY, flH);
    });

    // Helper: build architectural railing along exposed outdoor terrace/balcony edge
    function addBalustrade(orient, a, b, coord) {
      const len = b - a;
      if (len < 0.2) return;
      const mid = (a + b) * 0.5;
      if (orient === 'H') {
        addBox(flGroup, len, 0.16, 0.16, mid, elevY + 0.08, -coord, extWallMat);
        addBox(flGroup, len - 0.04, 0.90, 0.03, mid, elevY + 0.60, -coord, balustradeGlassMat, false, false);
        addBox(flGroup, len, 0.05, 0.06, mid, elevY + 1.06, -coord, bronzeMat);
      } else {
        addBox(flGroup, 0.16, 0.16, len, coord, elevY + 0.08, -mid, extWallMat);
        addBox(flGroup, 0.03, 0.90, len - 0.04, coord, elevY + 0.60, -mid, balustradeGlassMat, false, false);
        addBox(flGroup, 0.06, 0.05, len, coord, elevY + 1.06, -mid, bronzeMat);
      }
    }

    // Helper: build door frame + leaf inside wall cutout
    function addDoor3D(orient, a, b, cLo, cHi, matWall) {
      const dw = b - a;
      const mid = (a + b) * 0.5;
      const thick = Math.abs(cHi - cLo);
      const cMid = (cLo + cHi) * 0.5;
      const doorH = Math.min(2.15, flH - 0.15);
      const lintelH = flH - doorH;

      if (orient === 'H') {
        // Wall lintel above door
        if (lintelH > 0.04) addBox(flGroup, dw + 0.02, lintelH, thick, mid, elevY + doorH + lintelH * 0.5, -cMid, matWall);
        // Door frame jambs & head
        addBox(flGroup, 0.06, doorH, thick + 0.03, a + 0.03, elevY + doorH * 0.5, -cMid, bronzeMat);
        addBox(flGroup, 0.06, doorH, thick + 0.03, b - 0.03, elevY + doorH * 0.5, -cMid, bronzeMat);
        addBox(flGroup, dw, 0.06, thick + 0.03, mid, elevY + doorH - 0.03, -cMid, bronzeMat);
        // Wooden door leaf slightly ajar (22 deg) for clear architectural readability
        const pivot = new THREE.Group();
        pivot.position.set(a + 0.06, elevY, -cMid);
        pivot.rotation.y = 0.36;
        const leafW = Math.max(0.4, dw - 0.12);
        addBox(pivot, leafW, doorH - 0.05, 0.045, leafW * 0.5, (doorH - 0.05) * 0.5, 0, oakMat);
        addBox(pivot, 0.12, 0.03, 0.10, leafW - 0.12, 1.02, 0, brassMat);
        flGroup.add(pivot);
      } else {
        if (lintelH > 0.04) addBox(flGroup, thick, lintelH, dw + 0.02, cMid, elevY + doorH + lintelH * 0.5, -mid, matWall);
        addBox(flGroup, thick + 0.03, doorH, 0.06, cMid, elevY + doorH * 0.5, -(a + 0.03), bronzeMat);
        addBox(flGroup, thick + 0.03, doorH, 0.06, cMid, elevY + doorH * 0.5, -(b - 0.03), bronzeMat);
        addBox(flGroup, thick + 0.03, 0.06, dw, cMid, elevY + doorH - 0.03, -mid, bronzeMat);
        const pivot = new THREE.Group();
        pivot.position.set(cMid, elevY, -(a + 0.06));
        pivot.rotation.y = -0.36;
        const leafW = Math.max(0.4, dw - 0.12);
        addBox(pivot, 0.045, doorH - 0.05, leafW, 0, (doorH - 0.05) * 0.5, -leafW * 0.5, oakMat);
        addBox(pivot, 0.10, 0.03, 0.12, 0, 1.02, -(leafW - 0.12), brassMat);
        flGroup.add(pivot);
      }
    }

    // Helper: build glazed aluminum window inside wall cutout
    function addWindow3D(orient, op, cLo, cHi, matWall) {
      const a = op.start, b = op.end;
      const ww = b - a;
      const mid = (a + b) * 0.5;
      const thick = Math.abs(cHi - cLo);
      const cMid = (cLo + cHi) * 0.5;
      const sillH = op.isFullHeight ? 0.12 : (op.isHighSill ? 1.25 : 0.90);
      const headH = Math.min(2.38, flH - 0.22);
      const winH = Math.max(0.5, headH - sillH);
      const lintelH = flH - headH;
      const winCy = elevY + sillH + winH * 0.5;

      if (orient === 'H') {
        if (sillH > 0.04) addBox(flGroup, ww + 0.02, sillH, thick, mid, elevY + sillH * 0.5, -cMid, matWall);
        if (lintelH > 0.04) addBox(flGroup, ww + 0.02, lintelH, thick, mid, elevY + headH + lintelH * 0.5, -cMid, matWall);
        // Marble sill
        addBox(flGroup, ww + 0.06, 0.04, thick + 0.06, mid, elevY + sillH + 0.02, -cMid, marbleTopMat);
        // Outer aluminum frame
        addBox(flGroup, ww, 0.06, 0.08, mid, elevY + sillH + 0.05, -cMid, bronzeMat);
        addBox(flGroup, ww, 0.06, 0.08, mid, elevY + headH - 0.03, -cMid, bronzeMat);
        addBox(flGroup, 0.06, winH, 0.08, a + 0.03, winCy, -cMid, bronzeMat);
        addBox(flGroup, 0.06, winH, 0.08, b - 0.03, winCy, -cMid, bronzeMat);
        if (ww >= 1.5) addBox(flGroup, 0.045, winH, 0.07, mid, winCy, -cMid, bronzeMat);
        // Reflective tinted glazing pane
        addBox(flGroup, ww - 0.08, winH - 0.08, 0.02, mid, winCy, -cMid, windowGlassMat, false, false);
      } else {
        if (sillH > 0.04) addBox(flGroup, thick, sillH, ww + 0.02, cMid, elevY + sillH * 0.5, -mid, matWall);
        if (lintelH > 0.04) addBox(flGroup, thick, lintelH, ww + 0.02, cMid, elevY + headH + lintelH * 0.5, -mid, matWall);
        addBox(flGroup, thick + 0.06, 0.04, ww + 0.06, cMid, elevY + sillH + 0.02, -mid, marbleTopMat);
        addBox(flGroup, 0.08, 0.06, ww, cMid, elevY + sillH + 0.05, -mid, bronzeMat);
        addBox(flGroup, 0.08, 0.06, ww, cMid, elevY + headH - 0.03, -mid, bronzeMat);
        addBox(flGroup, 0.08, winH, 0.06, cMid, winCy, -(a + 0.03), bronzeMat);
        addBox(flGroup, 0.08, winH, 0.06, cMid, winCy, -(b - 0.03), bronzeMat);
        if (ww >= 1.5) addBox(flGroup, 0.07, winH, 0.045, cMid, winCy, -mid, bronzeMat);
        addBox(flGroup, 0.02, winH - 0.08, ww - 0.08, cMid, winCy, -mid, windowGlassMat, false, false);
      }
    }

    // Build Horizontal Walls (along X at constant Y -> Z = -yk)
    const allHYs = Array.from(new Set([...hAbove.keys(), ...hBelow.keys()])).sort((a, b) => a - b);
    allHYs.forEach((yk) => {
      const aboveIv = mergeIntervals(hAbove.get(yk) || []);
      const belowIv = mergeIntervals(hBelow.get(yk) || []);
      const outA = mergeIntervals(hOutdoorAbove.get(yk) || []);
      const outB = mergeIntervals(hOutdoorBelow.get(yk) || []);
      const ops = hOps.get(yk) || [];
      const opIv = ops.map(o => [o.start, o.end]);

      const ptSet = new Set();
      [...aboveIv, ...belowIv, ...opIv].forEach(([a, b]) => { ptSet.add(Number(a.toFixed(4))); ptSet.add(Number(b.toFixed(4))); });
      const pts = Array.from(ptSet).sort((a, b) => a - b);

      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        if (b - a < EPS) continue;
        const mid = (a + b) * 0.5;
        const inA = intervalContains(aboveIv, mid);
        const inB = intervalContains(belowIv, mid);
        if (!inA && !inB) continue;
        if (intervalContains(opIv, mid)) continue;

        const isOutA = intervalContains(outA, mid);
        const isOutB = intervalContains(outB, mid);
        if ((inA && !inB && isOutA) || (!inA && inB && isOutB)) {
          addBalustrade('H', a, b, yk);
          continue;
        }
        if (inA && inB && isOutA && isOutB) continue;

        let yLo, yHi, mat;
        if (inA && inB) { yLo = yk - intT * 0.5; yHi = yk + intT * 0.5; mat = (isOutA || isOutB) ? extWallMat : intWallMat; }
        else if (inA) { yLo = yk - extT; yHi = yk; mat = extWallMat; }
        else { yLo = yk; yHi = yk + extT; mat = extWallMat; }
        const cMid = (yLo + yHi) * 0.5;
        const len = (b - a) + (inA !== inB ? extT * 0.5 : 0.02);
        addBox(flGroup, len, flH, yHi - yLo, mid, elevY + flH * 0.5, -cMid, mat);
      }

      // Openings along horizontal wall
      ops.forEach((op) => {
        const mid = (op.start + op.end) * 0.5;
        const inA = intervalContains(aboveIv, mid);
        const inB = intervalContains(belowIv, mid);
        const isOutA = intervalContains(outA, mid);
        const isOutB = intervalContains(outB, mid);
        let yLo, yHi, mat;
        if (inA && inB) { yLo = yk - intT * 0.5; yHi = yk + intT * 0.5; mat = (isOutA || isOutB) ? extWallMat : intWallMat; }
        else if (inA) { yLo = yk - extT; yHi = yk; mat = extWallMat; }
        else { yLo = yk; yHi = yk + extT; mat = extWallMat; }

        if (op.kind === 'door') addDoor3D('H', op.start, op.end, yLo, yHi, mat);
        else addWindow3D('H', op, yLo, yHi, mat);
      });
    });

    // Build Vertical Walls (along Y/Z at constant X)
    const allVXs = Array.from(new Set([...vRight.keys(), ...vLeft.keys()])).sort((a, b) => a - b);
    allVXs.forEach((xk) => {
      const rightIv = mergeIntervals(vRight.get(xk) || []);
      const leftIv = mergeIntervals(vLeft.get(xk) || []);
      const outR = mergeIntervals(vOutdoorRight.get(xk) || []);
      const outL = mergeIntervals(vOutdoorLeft.get(xk) || []);
      const ops = vOps.get(xk) || [];
      const opIv = ops.map(o => [o.start, o.end]);

      const ptSet = new Set();
      [...rightIv, ...leftIv, ...opIv].forEach(([a, b]) => { ptSet.add(Number(a.toFixed(4))); ptSet.add(Number(b.toFixed(4))); });
      const pts = Array.from(ptSet).sort((a, b) => a - b);

      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        if (b - a < EPS) continue;
        const mid = (a + b) * 0.5;
        const inR = intervalContains(rightIv, mid);
        const inL = intervalContains(leftIv, mid);
        if (!inR && !inL) continue;
        if (intervalContains(opIv, mid)) continue;

        const isOutR = intervalContains(outR, mid);
        const isOutL = intervalContains(outL, mid);
        if ((inR && !inL && isOutR) || (!inR && inL && isOutL)) {
          addBalustrade('V', a, b, xk);
          continue;
        }
        if (inR && inL && isOutR && isOutL) continue;

        let xLo, xHi, mat;
        if (inR && inL) { xLo = xk - intT * 0.5; xHi = xk + intT * 0.5; mat = (isOutR || isOutL) ? extWallMat : intWallMat; }
        else if (inR) { xLo = xk - extT; xHi = xk; mat = extWallMat; }
        else { xLo = xk; xHi = xk + extT; mat = extWallMat; }
        const cMid = (xLo + xHi) * 0.5;
        const len = (b - a) + (inR !== inL ? extT * 0.5 : 0.02);
        addBox(flGroup, xHi - xLo, flH, len, cMid, elevY + flH * 0.5, -mid, mat);
      }

      ops.forEach((op) => {
        const mid = (op.start + op.end) * 0.5;
        const inR = intervalContains(rightIv, mid);
        const inL = intervalContains(leftIv, mid);
        const isOutR = intervalContains(outR, mid);
        const isOutL = intervalContains(outL, mid);
        let xLo, xHi, mat;
        if (inR && inL) { xLo = xk - intT * 0.5; xHi = xk + intT * 0.5; mat = (isOutR || isOutL) ? extWallMat : intWallMat; }
        else if (inR) { xLo = xk - extT; xHi = xk; mat = extWallMat; }
        else { xLo = xk; xHi = xk + extT; mat = extWallMat; }

        if (op.kind === 'door') addDoor3D('V', op.start, op.end, xLo, xHi, mat);
        else addWindow3D('V', op, xLo, xHi, mat);
      });
    });

    // Subtle Preliminary Structural Columns (S-COLS coordination pilasters)
    if (VILLA.structural_grid) {
      const sg = VILLA.structural_grid;
      const colSz = Number(sg.column_size_m || 0.35);
      const rMinX = Math.min(...rooms.map(r => r.x)) - 0.5;
      const rMaxX = Math.max(...rooms.map(r => r.x + r.w)) + 0.5;
      const rMinY = Math.min(...rooms.map(r => r.y)) - 0.5;
      const rMaxY = Math.max(...rooms.map(r => r.y + r.h)) + 0.5;
      const pts = [];
      if (Array.isArray(sg.columns) && sg.columns.length) {
        sg.columns.forEach(c => pts.push(Array.isArray(c) ? c : [c.x, c.y]));
      } else {
        (sg.x_axes || []).forEach(xv => (sg.y_axes || []).forEach(yv => pts.push([xv, yv])));
      }
      pts.forEach(([cxp, cyp]) => {
        if (cxp >= rMinX && cxp <= rMaxX && cyp >= rMinY && cyp <= rMaxY) {
          // Only draw columns touching enclosed rooms
          const touchesEnclosed = rooms.some(r => !isOutdoorRoom(r) && cxp >= r.x - 0.3 && cxp <= r.x + r.w + 0.3 && cyp >= r.y - 0.3 && cyp <= r.y + r.h + 0.3);
          if (touchesEnclosed) {
            addBox(flGroup, colSz, flH, colSz, cxp, elevY + flH * 0.5, -cyp, extWallMat);
          }
        }
      });
    }
  });

  // ---------------- 4. Smooth Camera Transitions & Walkthrough Controls ----------------
  const maxSpan = Math.max(sp.w, sp.h, 14);
  const totalHeight = VILLA.floors.reduce((acc, f) => Math.max(acc, f.elevation_m + f.height_m), 3.2);

  let cameraLerp = null;
  let walkMode = false;
  let currentFloorIdx = -1; // -1 = full villa
  const walkKeys = {};
  let walkYaw = 0;
  let walkPitch = 0;
  let isDraggingLook = false;
  let prevMouseX = 0, prevMouseY = 0;

  function flyTo(posVec, targetVec, durationMs = 700) {
    cameraLerp = {
      startPos: camera.position.clone(),
      endPos: posVec.clone(),
      startTarget: controls.target.clone(),
      endTarget: targetVec.clone(),
      startTime: performance.now(),
      duration: durationMs,
    };
  }

  function setCameraPreset(preset) {
    document.querySelectorAll('#cameraPresets .hud-btn').forEach(b => {
      b.classList.toggle('active', b.dataset.cam === preset);
    });
    const walkHint = document.getElementById('walkHint');

    if (preset === 'walkthrough') {
      walkMode = true;
      controls.enabled = false;
      walkHint.classList.add('show');
      const flIdx = currentFloorIdx >= 0 ? currentFloorIdx : 0;
      const fl = VILLA.floors[flIdx] || VILLA.floors[0];
      // Start eye-level inside primary living/reception room on active floor
      const startRoom = fl.rooms.find(r => /reception|living|penthouse/i.test(r.name || '')) || fl.rooms[0];
      const sx = startRoom.x + startRoom.w * 0.5;
      const sz = -(startRoom.y + startRoom.h * 0.25);
      camera.position.set(sx, fl.elevation_m + 1.62, sz);
      walkYaw = 0;
      walkPitch = -0.04;
      cameraLerp = null;
      showToast('🚶 وضع الجولة الداخلية مفعّل — تحرك بـ WASD واسحب بالماوس');
      return;
    }

    walkMode = false;
    controls.enabled = true;
    walkHint.classList.remove('show');

    if (preset === 'exterior' || preset === 'reset') {
      if (preset === 'reset') {
        isolateFloor(-1);
        updateSunByHour(14.0);
        document.getElementById('sunSlider').value = '14.0';
      }
      flyTo(
        new THREE.Vector3(siteCx + maxSpan * 0.92, totalHeight * 1.15 + 5.0, siteCz + maxSpan * 1.05),
        new THREE.Vector3(siteCx, totalHeight * 0.32, siteCz)
      );
    } else if (preset === 'dollhouse') {
      if (currentFloorIdx === -1) isolateFloor(0);
      const activeFl = VILLA.floors[Math.max(0, currentFloorIdx)] || VILLA.floors[0];
      flyTo(
        new THREE.Vector3(bldgCx, activeFl.elevation_m + maxSpan * 1.12, bldgCz + maxSpan * 0.58),
        new THREE.Vector3(bldgCx, activeFl.elevation_m + 0.5, bldgCz)
      );
    }
  }

  // Expose click-room-to-focus handler for Specs Drawer
  window.__focusRoom = function(fIdx, rIdx) {
    const fl = VILLA.floors[fIdx];
    if (!fl || !fl.rooms[rIdx]) return;
    const r = fl.rooms[rIdx];
    walkMode = false;
    controls.enabled = true;
    document.getElementById('walkHint').classList.remove('show');
    isolateFloor(fIdx);
    const rcx = r.x + r.w * 0.5;
    const rcz = -(r.y + r.h * 0.5);
    const span = Math.max(r.w, r.h, 4.0);
    flyTo(
      new THREE.Vector3(rcx + span * 0.65, fl.elevation_m + span * 1.15 + 2.2, rcz + span * 0.85),
      new THREE.Vector3(rcx, fl.elevation_m + 0.6, rcz)
    );
    showToast('📍 ' + (fl.label_ar || fl.label) + ' — ' + r.name);
  };

  // Walkthrough Keyboard + Mouse Drag Look Listeners
  window.addEventListener('keydown', (e) => { walkKeys[e.code] = true; });
  window.addEventListener('keyup', (e) => { walkKeys[e.code] = false; });
  renderer.domElement.addEventListener('pointerdown', (e) => {
    if (!walkMode) return;
    isDraggingLook = true;
    prevMouseX = e.clientX;
    prevMouseY = e.clientY;
  });
  window.addEventListener('pointermove', (e) => {
    if (!walkMode || !isDraggingLook) return;
    const dx = e.clientX - prevMouseX;
    const dy = e.clientY - prevMouseY;
    prevMouseX = e.clientX;
    prevMouseY = e.clientY;
    walkYaw -= dx * 0.0042;
    walkPitch = Math.max(-0.95, Math.min(0.95, walkPitch - dy * 0.0036));
  });
  window.addEventListener('pointerup', () => { isDraggingLook = false; });

  // ---------------- 5. Floor Isolator Controls ----------------
  function isolateFloor(flIdx) {
    currentFloorIdx = flIdx;
    document.querySelectorAll('#floorButtons .pill-btn').forEach(b => {
      b.classList.toggle('active', Number(b.dataset.fidx) === flIdx);
    });
    if (flIdx === -1) {
      floorGroups.forEach(fg => { fg.group.visible = true; });
      roofTopCapGroup.visible = true;
    } else {
      floorGroups.forEach((fg, idx) => { fg.group.visible = idx <= flIdx; });
      roofTopCapGroup.visible = false;
      if (walkMode && VILLA.floors[flIdx]) {
        camera.position.y = VILLA.floors[flIdx].elevation_m + 1.62;
      }
    }
  }

  const floorBtnHost = document.getElementById('floorButtons');
  const floorBtnDefs = [{ idx: -1, label: 'الفيلا كاملة' }];
  VILLA.floors.forEach((fl, idx) => {
    floorBtnDefs.push({ idx, label: fl.label_ar || fl.label });
  });
  floorBtnHost.innerHTML = floorBtnDefs.map(d =>
    `<button class="pill-btn ${d.idx === -1 ? 'active' : ''}" data-fidx="${d.idx}">${d.label}</button>`
  ).join('');
  floorBtnHost.addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-fidx]');
    if (!btn) return;
    isolateFloor(Number(btn.dataset.fidx));
  });

  document.getElementById('cameraPresets').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-cam]');
    if (!btn) return;
    setCameraPreset(btn.dataset.cam);
  });

  // ---------------- 6. Live Jotun Paint & Floor Material Swapper ----------------
  let activePaintTarget = 'interior';
  document.getElementById('tabIntWall').addEventListener('click', () => {
    activePaintTarget = 'interior';
    document.getElementById('tabIntWall').classList.add('active');
    document.getElementById('tabExtWall').classList.remove('active');
  });
  document.getElementById('tabExtWall').addEventListener('click', () => {
    activePaintTarget = 'exterior';
    document.getElementById('tabExtWall').classList.add('active');
    document.getElementById('tabIntWall').classList.remove('active');
  });

  const swatchHost = document.getElementById('paintSwatches');
  swatchHost.innerHTML = PAINTS.map((p, idx) =>
    `<div class="swatch-dot ${idx === 0 ? 'selected' : ''}" data-idx="${idx}" style="background:${p.hex};" title="${p.brand} ${p.code} — ${p.name} (${p.best_kelvin})"></div>`
  ).join('');
  swatchHost.addEventListener('click', (e) => {
    const dot = e.target.closest('.swatch-dot');
    if (!dot) return;
    const p = PAINTS[Number(dot.dataset.idx)];
    if (!p) return;
    document.querySelectorAll('.swatch-dot').forEach(d => d.classList.remove('selected'));
    dot.classList.add('selected');
    if (activePaintTarget === 'interior') intWallMat.color.set(p.hex);
    else extWallMat.color.set(p.hex);
    document.getElementById('activePaintLabel').textContent = `${p.brand} ${p.code} ${p.name}`;
    showToast(`🎨 ${activePaintTarget === 'interior' ? 'الجدران الداخلية' : 'الواجهات الخارجية'}: ${p.brand} ${p.code} (${p.name})`);
  });

  document.getElementById('floorMatButtons').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-flr]');
    if (!btn) return;
    const key = btn.dataset.flr;
    if (!floorTextures[key]) return;
    document.querySelectorAll('#floorMatButtons .pill-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    intFloorMat.map = floorTextures[key];
    intFloorMat.roughness = key === 'marble' ? 0.22 : (key === 'parquet' ? 0.56 : 0.36);
    intFloorMat.needsUpdate = true;
    showToast('🪵 تم تغيير خامة الأرضيات إلى: ' + btn.textContent);
  });

  // ---------------- 7. Day / Golden Hour / Night Lighting Engine ----------------
  function updateSunByHour(hour) {
    const h = Number(hour);
    const hh = Math.floor(h);
    const mm = Math.round((h - hh) * 60);
    document.getElementById('sunTimeLabel').textContent =
      String(hh).padStart(2, '0') + ':' + String(mm % 60).padStart(2, '0');

    // Solar altitude curve: peaks at 12:30, sets around 18:30
    const sunNorm = Math.max(0, Math.sin(((h - 6.0) / 12.6) * Math.PI));
    const azimuth = ((h - 6.0) / 12.6) * Math.PI - Math.PI * 0.15;
    const radius = 38;
    const elevAngle = 0.08 + sunNorm * 1.08;
    sunLight.position.set(
      siteCx + Math.cos(azimuth) * Math.cos(elevAngle) * radius,
      Math.max(2.0, Math.sin(elevAngle) * radius),
      siteCz + Math.sin(azimuth) * Math.cos(elevAngle) * radius
    );
    sunLight.target.position.set(siteCx, 1.5, siteCz);
    sunLight.target.updateMatrixWorld();

    const isNight = h >= 19.0;
    const isGolden = h >= 16.4 && h < 19.0;
    let nightFactor = 0;
    if (isNight) nightFactor = 1.0;
    else if (isGolden) nightFactor = (h - 16.4) / 2.6;

    const skyDay = new THREE.Color('#b6d4ee');
    const skyGolden = new THREE.Color('#e89968');
    const skyNight = new THREE.Color('#0c1424');
    const curSky = new THREE.Color();
    if (h < 16.4) curSky.copy(skyDay);
    else if (h < 18.0) curSky.copy(skyDay).lerp(skyGolden, (h - 16.4) / 1.6);
    else if (h < 19.6) curSky.copy(skyGolden).lerp(skyNight, (h - 18.0) / 1.6);
    else curSky.copy(skyNight);

    scene.background = curSky;
    scene.fog.color.copy(curSky);

    const sunColor = new THREE.Color('#fff7eb').lerp(new THREE.Color('#ff9d57'), Math.min(1, nightFactor * 1.3));
    sunLight.color.copy(sunColor);
    sunLight.intensity = isNight ? 0.18 : (0.45 + sunNorm * 1.95);
    hemiLight.intensity = isNight ? 0.24 : (0.42 + sunNorm * 0.45);
    hemiLight.color.copy(isNight ? new THREE.Color('#273b5c') : new THREE.Color('#dceeff'));

    // Warm 3000K interior point lights ramp up smoothly at dusk & night
    const lampStrength = Math.max(0.0, (nightFactor - 0.15) / 0.85);
    interiorPointLights.forEach((pl) => { pl.intensity = lampStrength * 14.0; });
    warmEmissiveMat.emissiveIntensity = 0.12 + lampStrength * 2.4;
    if (poolGlowLight) poolGlowLight.intensity = lampStrength * 12.0;
    if (poolWaterMesh) poolWaterMesh.material.emissiveIntensity = 0.15 + lampStrength * 0.72;
  }

  const sunSlider = document.getElementById('sunSlider');
  sunSlider.addEventListener('input', (e) => {
    updateSunByHour(e.target.value);
    document.querySelectorAll('[data-sun]').forEach(b => b.classList.remove('active'));
  });
  document.querySelectorAll('[data-sun]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const val = Number(btn.dataset.sun);
      sunSlider.value = String(val);
      updateSunByHour(val);
      document.querySelectorAll('[data-sun]').forEach(b => b.classList.toggle('active', b === btn));
    });
  });

  // ---------------- 8. One-Click .GLB Exporter (Three.js GLTFExporter) ----------------
  document.getElementById('btnExportGlb').addEventListener('click', () => {
    const btn = document.getElementById('btnExportGlb');
    btn.disabled = true;
    const prevTxt = btn.textContent;
    btn.textContent = '⏳ جاري التصدير...';
    showToast('📦 جاري تجهيز ملف .GLB ثلاثي الأبعاد...');

    // Temporarily ensure all floors visible so exported .glb contains complete villa
    const savedFloor = currentFloorIdx;
    isolateFloor(-1);

    const exporter = new GLTFExporter();
    exporter.parse(
      villaExportGroup,
      (result) => {
        isolateFloor(savedFloor);
        const blob = result instanceof ArrayBuffer
          ? new Blob([result], { type: 'model/gltf-binary' })
          : new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = VILLA.project_name + '_villa_3d.glb';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 4000);
        btn.disabled = false;
        btn.textContent = prevTxt;
        showToast('✅ تم تنزيل ' + VILLA.project_name + '_villa_3d.glb بنجاح!');
      },
      (err) => {
        isolateFloor(savedFloor);
        btn.disabled = false;
        btn.textContent = prevTxt;
        showToast('❌ فشل التصدير: ' + (err && err.message ? err.message : err));
      },
      { binary: true }
    );
  });

  // ---------------- 9. Initial Camera & Animation Loop ----------------
  updateSunByHour(14.0);
  camera.position.set(siteCx + maxSpan * 0.92, totalHeight * 1.15 + 5.0, siteCz + maxSpan * 1.05);
  controls.target.set(siteCx, totalHeight * 0.32, siteCz);
  controls.update();

  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  const clock = new THREE.Clock();
  function animate() {
    requestAnimationFrame(animate);
    const dt = Math.min(clock.getDelta(), 0.05);
    const elapsed = clock.elapsedTime;

    // Animated swimming pool gentle water ripples
    if (poolWaterMesh) {
      const posAttr = poolWaterMesh.geometry.attributes.position;
      const base = poolWaterMesh.userData.basePos;
      for (let i = 0; i < posAttr.count; i++) {
        const bx = base[i * 3];
        const bz = base[i * 3 + 2];
        posAttr.setY(i, Math.sin(bx * 2.2 + elapsed * 2.1) * 0.012 + Math.cos(bz * 2.5 + elapsed * 1.7) * 0.010);
      }
      posAttr.needsUpdate = true;
    }

    // Smooth camera preset interpolation
    if (cameraLerp && !walkMode) {
      const t = Math.min(1, (performance.now() - cameraLerp.startTime) / cameraLerp.duration);
      const ease = 1 - Math.pow(1 - t, 3);
      camera.position.lerpVectors(cameraLerp.startPos, cameraLerp.endPos, ease);
      controls.target.lerpVectors(cameraLerp.startTarget, cameraLerp.endTarget, ease);
      if (t >= 1) cameraLerp = null;
    }

    // First-person Walkthrough WASD + Mouse navigation
    if (walkMode) {
      const euler = new THREE.Euler(walkPitch, walkYaw, 0, 'YXZ');
      camera.quaternion.setFromEuler(euler);
      const speed = (walkKeys['ShiftLeft'] || walkKeys['ShiftRight']) ? 5.2 : 2.9;
      const fwd = new THREE.Vector3(0, 0, -1).applyAxisAngle(new THREE.Vector3(0, 1, 0), walkYaw);
      const right = new THREE.Vector3(1, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), walkYaw);
      if (walkKeys['KeyW'] || walkKeys['ArrowUp']) camera.position.addScaledVector(fwd, speed * dt);
      if (walkKeys['KeyS'] || walkKeys['ArrowDown']) camera.position.addScaledVector(fwd, -speed * dt);
      if (walkKeys['KeyD'] || walkKeys['ArrowRight']) camera.position.addScaledVector(right, speed * dt);
      if (walkKeys['KeyA'] || walkKeys['ArrowLeft']) camera.position.addScaledVector(right, -speed * dt);
      // Keep camera within site plot bounds
      camera.position.x = Math.max(sp.x + 0.5, Math.min(sp.x + sp.w - 0.5, camera.position.x));
      camera.position.z = Math.max(-(sp.y + sp.h - 0.5), Math.min(-(sp.y + 0.5), camera.position.z));
    } else {
      controls.update();
    }

    renderer.render(scene, camera);
  }

  // Mark Engine Ready & Fade Out Loading Overlay
  window.__VILLA3D_READY__ = true;
  const ov = document.getElementById('loadingOverlay');
  if (ov) ov.classList.add('hidden');
  animate();
}
</script>
</body>
</html>
"""


def build_3d_villa_website(project_dir: Path, layout_json_path: Path | None = None) -> dict[str, Any]:
    """Build standalone interactive Three.js 3D villa showcase HTML + deploy-ready web_3d_deploy/index.html."""
    project_dir = project_dir.resolve()
    if not project_dir.exists():
        raise FileNotFoundError(f"Project directory not found: {project_dir}")

    resolved_layout = _discover_layout_file(project_dir, layout_json_path)
    if resolved_layout is not None:
        raw_layout = json.loads(resolved_layout.read_text(encoding="utf-8"))
    else:
        raw_layout = _synthesize_layout_from_rooms_spec(project_dir)

    layout_norm = _normalize_layout(raw_layout, project_dir.name)
    boq_summary = _load_boq_summary(project_dir, layout_norm)
    paints = _load_paint_swatches(limit=16)

    total_area = boq_summary.get("total_area_m2") or layout_norm["computed_total_area_m2"]
    grand_total = boq_summary.get("grand_total_egp") or 0
    area_badge = f"{float(total_area):.1f} م² ({len(layout_norm['floors'])} أدوار)" if len(layout_norm["floors"]) > 1 else f"{float(total_area):.1f} م²"
    budget_badge = f"~{float(grand_total):,.0f} ج.م" if grand_total else "تقدير فني"

    html_out = HTML_TEMPLATE
    replacements = {
        "__PAGE_TITLE__": html_lib.escape(layout_norm["project_title"]),
        "__PROJECT_TITLE__": html_lib.escape(layout_norm["project_title"]),
        "__AREA_BADGE__": html_lib.escape(area_badge),
        "__BUDGET_BADGE__": html_lib.escape(budget_badge),
        "__VILLA_DATA_JSON__": _safe_json_for_script(layout_norm),
        "__BOQ_DATA_JSON__": _safe_json_for_script(boq_summary),
        "__PAINTS_DATA_JSON__": _safe_json_for_script(paints),
    }
    for token, val in replacements.items():
        html_out = html_out.replace(token, val)

    out_dir = project_dir / "06_boq_delivery"
    out_dir.mkdir(parents=True, exist_ok=True)
    tour_html = out_dir / f"Villa_3D_Tour_{project_dir.name}.html"
    tour_html.write_text(html_out, encoding="utf-8")

    deploy_dir = out_dir / "web_3d_deploy"
    deploy_dir.mkdir(parents=True, exist_ok=True)
    deploy_index = deploy_dir / "index.html"
    deploy_index.write_text(html_out, encoding="utf-8")

    return {
        "project": project_dir.name,
        "layout_source": str(resolved_layout) if resolved_layout else "synthesized:rooms_spec.json",
        "tour_html": str(tour_html),
        "deploy_index": str(deploy_index),
        "floors_count": len(layout_norm["floors"]),
        "rooms_count": sum(len(fl["rooms"]) for fl in layout_norm["floors"]),
        "paints_embedded": len(paints),
        "html_bytes": len(html_out.encode("utf-8")),
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="ARCH-OFFICE-OS Interactive 3D Villa & Architectural Web Showcase Builder (Three.js r164)"
    )
    parser.add_argument("project_dir", help="Path to project directory (e.g. projects/pilot_villa_320m)")
    parser.add_argument("layout_json", nargs="?", default=None, help="Optional explicit path to layout.json")
    args = parser.parse_args()

    proj = Path(args.project_dir)
    layout_p = Path(args.layout_json) if args.layout_json else None
    result = build_3d_villa_website(proj, layout_p)
    print(f"OK: Interactive 3D Villa Showcase saved to {result['tour_html']}")
    print(f"OK: Deploy-ready static site saved to {result['deploy_index']}")
    print(
        f"INFO: Floors={result['floors_count']} | Rooms={result['rooms_count']} | "
        f"Jotun Swatches={result['paints_embedded']} | Size={result['html_bytes'] // 1024} KB"
    )


if __name__ == "__main__":
    main()
