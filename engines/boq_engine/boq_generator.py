"""
ARCH-OFFICE-OS Unified BOQ & Costing Engine (v2.2.0):
Reads rooms_spec.json (single-floor rooms OR multi-floor floors, or CAD plan_data.json fallback)
+ vault/databases/boq_prices_local.csv, deducts door/window openings from wall plaster & paint,
derives waterproofing, aluminum glazing, interior doors, skirting, and HVAC pre-piping points,
optionally adds rough preliminary budget lines for reinforced concrete skeleton
(`structure_rough_estimate: true`) and exterior facade cladding (`exterior_facade_area_m2`)
clearly labeled "PRELIMINARY ESTIMATE ONLY — REQUIRES LICENSED STRUCTURAL ENGINEER DESIGN",
adds standard waste factors, and generates a multi-sheet styled Excel BOQ with 100% LIVE
Excel formulas + technical_specs.md + boq_summary.json.

Usage:
  python engines/boq_engine/boq_generator.py projects/<project_name>
"""
import csv
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent.parent
PRICES_CSV = ROOT / "vault" / "databases" / "boq_prices_local.csv"
SUPPLIERS_JSON = ROOT / "vault" / "databases" / "suppliers_catalog.json"

NON_HABITABLE_KEYWORDS = (
    "corridor", "hallway", "passage", "lobby", "foyer",
    "storage", "store", "closet", "dressing", "utility",
    "laundry", "balcony", "terrace", "pergola", "stair",
    "service", "wc", "bath", "kitchen",
)

STRUCTURAL_DISCLAIMER = "PRELIMINARY ESTIMATE ONLY — REQUIRES LICENSED STRUCTURAL ENGINEER DESIGN"

PRELIMINARY_CATALOG = {
    "STR-EST-01": {
        "category": "Structure (Preliminary)",
        "item_name": f"Reinforced Concrete Skeleton Rough Budget (Foundations, Columns, Beams & Slabs) — {STRUCTURAL_DISCLAIMER}",
        "unit": "m2",
        "material_egp": 4200.0,
        "labor_egp": 1600.0,
        "waste_pct": 5.0,
        "note": f"{STRUCTURAL_DISCLAIMER}. Architectural budget allowance per m2 built-up area; NOT for structural execution.",
        "is_preliminary": True,
    },
    "FAC-EST-01": {
        "category": "Exterior Facade (Preliminary)",
        "item_name": f"Exterior Facade Plaster, Jotashield Weatherproof Paint & Stone/Wood Cladding — {STRUCTURAL_DISCLAIMER}",
        "unit": "m2",
        "material_egp": 780.0,
        "labor_egp": 340.0,
        "waste_pct": 10.0,
        "note": f"{STRUCTURAL_DISCLAIMER} (cladding anchorage & wind loads). Preliminary exterior facade allowance.",
        "is_preliminary": True,
    },
}

DEFAULT_SAMPLE_ROOMS = {
    "project_title": "Sample Residential Finishing Project",
    "style": "Warm Minimalism",
    "ceiling_height_m": 2.9,
    "rooms": [
        {"name": "Reception & Dining", "length_m": 7.5, "width_m": 4.2, "floor_code": "FLR-01", "ceiling_code": "GYP-01", "doors_count": 2, "windows_area_m2": 4.5, "elec_points": 22, "wet_area": False},
        {"name": "Master Bedroom", "length_m": 4.5, "width_m": 4.0, "floor_code": "FLR-02", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 2.4, "elec_points": 12, "wet_area": False},
        {"name": "Bedroom 2", "length_m": 3.8, "width_m": 3.5, "floor_code": "FLR-02", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 2.0, "elec_points": 10, "wet_area": False},
        {"name": "Kitchen", "length_m": 3.5, "width_m": 2.8, "floor_code": "FLR-01", "ceiling_code": "GYP-02", "doors_count": 1, "windows_area_m2": 1.5, "elec_points": 14, "wet_area": True},
        {"name": "Main Bathroom", "length_m": 2.6, "width_m": 2.0, "floor_code": "FLR-01", "ceiling_code": "GYP-02", "doors_count": 1, "windows_area_m2": 0.6, "elec_points": 6, "wet_area": True},
    ],
    "extra_new_brick_wall_m2": 14.0,
}


def load_prices() -> dict:
    prices = {}
    with PRICES_CSV.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            prices[row["item_code"]] = {
                "category": row["category"],
                "item_name": row["item_name"],
                "unit": row["unit"],
                "material_egp": float(row["material_egp"]),
                "labor_egp": float(row["labor_egp"]),
                "waste_pct": float(row["waste_pct"]),
                "note": row["coverage_note"],
            }
    return prices


def load_or_create_rooms_spec(project_dir: Path) -> dict:
    for candidate in (project_dir / "06_boq_delivery" / "rooms_spec.json", project_dir / "02_concept" / "rooms_spec.json"):
        if candidate.exists():
            return json.loads(candidate.read_text(encoding="utf-8"))

    # Try deriving rooms from CAD plan_data.json if closed polylines exist
    plan_json = project_dir / "01_analysis" / "plan_data.json"
    if plan_json.exists():
        pdata = json.loads(plan_json.read_text(encoding="utf-8"))
        cad_files = pdata.get("cad_files", [])
        if cad_files and cad_files[0].get("closed_areas_top20"):
            rooms = []
            for idx, poly in enumerate(cad_files[0]["closed_areas_top20"][:8], 1):
                area = max(float(poly["area_units2"]), 2.0)
                side = round(math.sqrt(area), 2)
                rooms.append({
                    "name": f"Zone {idx} ({poly['layer']})",
                    "length_m": side,
                    "width_m": round(area / side, 2),
                    "floor_code": "FLR-01",
                    "ceiling_code": "GYP-01",
                    "doors_count": 1,
                    "windows_area_m2": 1.8,
                    "elec_points": max(6, int(area * 0.6)),
                    "wet_area": False,
                })
            spec = {"project_title": project_dir.name, "style": "Architectural Project", "ceiling_height_m": 2.9, "rooms": rooms, "extra_new_brick_wall_m2": 0.0}
            out = project_dir / "06_boq_delivery" / "rooms_spec.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
            return spec

    # Fallback: write editable starter rooms_spec.json
    spec = dict(DEFAULT_SAMPLE_ROOMS)
    spec["project_title"] = project_dir.name
    out = project_dir / "06_boq_delivery" / "rooms_spec.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return spec


def _normalize_rooms_list(spec: dict) -> list[dict]:
    """Flatten single-floor `rooms` or multi-floor `floors` into a uniform list of room dicts with floor height."""
    default_h = float(spec.get("ceiling_height_m", 2.9))
    raw_rooms = spec.get("rooms")
    if isinstance(raw_rooms, list) and raw_rooms:
        out = []
        for r in raw_rooms:
            nr = dict(r)
            nr.setdefault("length_m", float(nr.get("w", 3.0)))
            nr.setdefault("width_m", float(nr.get("h", 3.0)))
            nr.setdefault("ceiling_height_m", default_h)
            out.append(nr)
        return out

    floors = spec.get("floors")
    if isinstance(floors, list) and floors:
        out = []
        for fl in floors:
            fl_label = str(fl.get("label") or fl.get("floor_id") or "").strip()
            fl_h = float(fl.get("height_m", default_h))
            for r in fl.get("rooms", []):
                nr = dict(r)
                nr["length_m"] = float(nr.get("length_m", nr.get("w", 3.0)))
                nr["width_m"] = float(nr.get("width_m", nr.get("h", 3.0)))
                nr["ceiling_height_m"] = float(nr.get("ceiling_height_m", fl_h))
                if fl_label and not str(nr.get("name", "")).startswith(fl_label):
                    nr["floor_label"] = fl_label
                out.append(nr)
        return out

    return []


def _is_outdoor_room(room: dict) -> bool:
    if room.get("is_outdoor", False):
        return True
    name_l = str(room.get("name", "")).lower()
    return any(kw in name_l for kw in ("terrace", "balcony", "pergola", "garden"))


def _is_habitable_dry_room(room: dict) -> bool:
    if room.get("wet_area", False) or _is_outdoor_room(room):
        return False
    name_l = str(room.get("name", "")).lower()
    return not any(kw in name_l for kw in NON_HABITABLE_KEYWORDS)


def compute_quantities(spec: dict) -> list[tuple[str, float]]:
    default_h = float(spec.get("ceiling_height_m", 2.9))
    door_width_m = 0.95
    door_height_m = 2.15
    door_area = door_width_m * door_height_m  # standard door deduction m2
    wp_upturn_m = 0.30  # 30cm perimeter waterproofing upturn

    totals: dict[str, float] = {
        "STR-EST-01": 0.0,
        "FAC-EST-01": 0.0,
        "BLD-01": float(spec.get("extra_new_brick_wall_m2", 0.0)),
        "BLD-02": float(spec.get("exterior_brick_wall_m2", 0.0)),
        "WP-01": 0.0,
        "WP-02": float(spec.get("roof_waterproofing_area_m2", 0.0)),
        "WP-03": float(spec.get("roof_insulation_area_m2", 0.0)),
        "PLS-01": 0.0,
        "GYP-01": 0.0,
        "GYP-02": 0.0,
        "PNT-01": 0.0,
        "FLR-01": 0.0,
        "FLR-02": 0.0,
        "FLR-SK": 0.0,
        "CRP-01": 0.0,
        "ALU-01": 0.0,
        "ELC-01": 0.0,
        "PLB-01": 0.0,
        "HVAC-01": 0.0,
    }

    rooms = _normalize_rooms_list(spec)
    enclosed_area_total = 0.0

    for r in rooms:
        L, W = float(r["length_m"]), float(r["width_m"])
        h = float(r.get("ceiling_height_m", default_h))
        floor_area = L * W
        perim = 2.0 * (L + W)
        doors_cnt = int(r.get("doors_count", 1))
        win_area = float(r.get("windows_area_m2", 1.5))
        openings = doors_cnt * door_area + win_area
        net_wall_area = max(perim * h - openings, 0.0)
        is_wet = bool(r.get("wet_area", False))
        is_outdoor = _is_outdoor_room(r)

        if not is_outdoor:
            enclosed_area_total += floor_area

        # Floors
        fcode = r.get("floor_code", "FLR-01")
        totals[fcode] = totals.get(fcode, 0.0) + floor_area

        if is_outdoor:
            # Outdoor terraces/balconies: floor tile + waterproofing + exterior glazing/elec only
            totals["WP-01"] += floor_area + (perim * 0.15)
            totals["ALU-01"] += max(win_area, 0.0)
            totals["ELC-01"] += int(r.get("elec_points", 4))
            continue

        # Interior ceilings
        ccode = r.get("ceiling_code", "GYP-01")
        totals[ccode] = totals.get(ccode, 0.0) + floor_area

        # Aluminum glazing & interior wood doors
        totals["ALU-01"] += max(win_area, 0.0)
        totals["CRP-01"] += max(doors_cnt, 0)

        # Walls, waterproofing, skirting, plumbing, HVAC
        totals["PLS-01"] += net_wall_area
        if is_wet:
            totals["PNT-01"] += floor_area  # ceiling paint only for tiled wet zones
            totals["PLB-01"] += 1
            # WP-01: wet-area floor + 30cm upturn perimeter
            totals["WP-01"] += floor_area + (perim * wp_upturn_m)
        else:
            totals["PNT-01"] += net_wall_area + floor_area  # walls + ceiling
            # FLR-SK: dry-room perimeter minus door widths
            totals["FLR-SK"] += max(perim - (doors_cnt * door_width_m), 0.0)
            # HVAC-01: 1 AC pre-piping point per dry habitable room, 2 for rooms > 28 m2
            if _is_habitable_dry_room(r):
                totals["HVAC-01"] += 2 if floor_area > 28.0 else 1

        totals["ELC-01"] += int(r.get("elec_points", 8))

    # Optional rough preliminary structural skeleton & exterior facade lines (villa / core & shell)
    if bool(spec.get("structure_rough_estimate", False)):
        struct_area = float(spec.get("structural_built_up_area_m2", enclosed_area_total))
        if struct_area > 0:
            totals["STR-EST-01"] = struct_area

    facade_area = float(spec.get("exterior_facade_area_m2", 0.0))
    if facade_area > 0:
        totals["FAC-EST-01"] = facade_area

    return [(code, round(qty, 2)) for code, qty in totals.items() if qty > 0]


def generate_boq(project_dir: Path) -> Path:
    prices = {**load_prices(), **PRELIMINARY_CATALOG}
    spec = load_or_create_rooms_spec(project_dir)
    rooms = _normalize_rooms_list(spec)
    qty_rows = compute_quantities(spec)
    has_prelim = any(code in PRELIMINARY_CATALOG for code, _ in qty_rows)

    out_dir = project_dir / "06_boq_delivery"
    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = out_dir / f"BOQ_{project_dir.name}.xlsx"

    wb = Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_det = wb.create_sheet("Detailed BOQ")
    ws_rooms = wb.create_sheet("Room Schedule")

    # Styles
    dark_fill = PatternFill("solid", fgColor="1F2937")
    sub_fill = PatternFill("solid", fgColor="F3EFE7")
    accent_fill = PatternFill("solid", fgColor="D4A373")
    prelim_fill = PatternFill("solid", fgColor="FEF3C7")
    white_bold = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="1F2937")
    bold_font = Font(name="Calibri", size=11, bold=True)
    warn_font = Font(name="Calibri", size=11, bold=True, color="92400E")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # --- Sheet 2: Detailed BOQ (100% live formulas) ---
    ws_det["A1"] = f"ARCH-OFFICE-OS — Bill of Quantities ({spec.get('project_title', project_dir.name)})"
    ws_det["A1"].font = title_font
    ws_det["A2"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Style: {spec.get('style', '')} | Currency: EGP"
    if has_prelim:
        ws_det["A3"] = f"WARNING: {STRUCTURAL_DISCLAIMER}"
        ws_det["A3"].font = warn_font

    headers = [
        "Code", "Category", "Item Description", "Unit", "Net Qty",
        "Waste %", "Gross Qty", "Material/Unit", "Labor/Unit",
        "Total Cost (EGP)", "Engineering Notes",
    ]
    for col_i, h_text in enumerate(headers, 1):
        c = ws_det.cell(row=4, column=col_i, value=h_text)
        c.fill = dark_fill
        c.font = white_bold
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    start_row = 5
    row_i = start_row
    for code, net_qty in qty_rows:
        p = prices.get(code)
        if not p:
            continue
        is_prelim_row = bool(p.get("is_preliminary", False))
        ws_det.cell(row=row_i, column=1, value=code)
        ws_det.cell(row=row_i, column=2, value=p["category"])
        ws_det.cell(row=row_i, column=3, value=p["item_name"])
        ws_det.cell(row=row_i, column=4, value=p["unit"])
        ws_det.cell(row=row_i, column=5, value=net_qty)
        ws_det.cell(row=row_i, column=6, value=p["waste_pct"])
        # LIVE Excel formulas!
        ws_det.cell(row=row_i, column=7, value=f"=ROUND(E{row_i}*(1+F{row_i}/100),2)")
        ws_det.cell(row=row_i, column=8, value=p["material_egp"])
        ws_det.cell(row=row_i, column=9, value=p["labor_egp"])
        ws_det.cell(row=row_i, column=10, value=f"=ROUND(G{row_i}*(H{row_i}+I{row_i}),2)")
        ws_det.cell(row=row_i, column=11, value=p["note"])

        for col_i in range(1, 12):
            cell = ws_det.cell(row=row_i, column=col_i)
            cell.border = border
            if is_prelim_row:
                cell.fill = prelim_fill
            if col_i in (5, 7, 8, 9, 10):
                cell.number_format = "#,##0.00"
        row_i += 1

    end_row = row_i - 1
    tot_row = row_i + 1
    ws_det.cell(row=tot_row, column=9, value="SUBTOTAL (EGP)").font = bold_font
    c_sub = ws_det.cell(row=tot_row, column=10, value=f"=SUM(J{start_row}:J{end_row})")
    c_sub.font = bold_font
    c_sub.fill = sub_fill
    c_sub.number_format = "#,##0.00"
    c_sub.border = border

    sup_row = tot_row + 1
    ws_det.cell(row=sup_row, column=9, value="Supervision & Contingency (10%)").font = bold_font
    c_sup = ws_det.cell(row=sup_row, column=10, value=f"=ROUND(J{tot_row}*0.10,2)")
    c_sup.number_format = "#,##0.00"
    c_sup.border = border

    grand_row = sup_row + 1
    ws_det.cell(row=grand_row, column=9, value="GRAND TOTAL (EGP)").font = bold_font
    c_grand = ws_det.cell(row=grand_row, column=10, value=f"=J{tot_row}+J{sup_row}")
    c_grand.font = bold_font
    c_grand.fill = accent_fill
    c_grand.number_format = "#,##0.00"
    c_grand.border = border

    widths = [12, 24, 52, 8, 11, 10, 12, 14, 13, 18, 48]
    for idx, w in enumerate(widths, 1):
        ws_det.column_dimensions[get_column_letter(idx)].width = w

    # --- Sheet 3: Room Schedule (100% live area, perimeter & total formulas) ---
    ws_rooms["A1"] = "Architectural Room Schedule (Source of BOQ Quantities)"
    ws_rooms["A1"].font = title_font
    r_headers = ["Room Name", "Length (m)", "Width (m)", "Floor Area (m2)", "Perimeter (m)", "Doors", "Windows (m2)", "Elec Points", "Wet Area"]
    for ci, ht in enumerate(r_headers, 1):
        c = ws_rooms.cell(row=3, column=ci, value=ht)
        c.fill = dark_fill
        c.font = white_bold
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border

    rr = 4
    for r in rooms:
        display_name = f"[{r['floor_label']}] {r['name']}" if r.get("floor_label") else r["name"]
        ws_rooms.cell(row=rr, column=1, value=display_name)
        ws_rooms.cell(row=rr, column=2, value=r["length_m"])
        ws_rooms.cell(row=rr, column=3, value=r["width_m"])
        ws_rooms.cell(row=rr, column=4, value=f"=ROUND(B{rr}*C{rr},2)")
        ws_rooms.cell(row=rr, column=5, value=f"=ROUND(2*(B{rr}+C{rr}),2)")
        ws_rooms.cell(row=rr, column=6, value=r.get("doors_count", 1))
        ws_rooms.cell(row=rr, column=7, value=r.get("windows_area_m2", 1.5))
        ws_rooms.cell(row=rr, column=8, value=r.get("elec_points", 8))
        ws_rooms.cell(row=rr, column=9, value="Yes" if r.get("wet_area") else "No")
        for ci in range(1, 10):
            cell = ws_rooms.cell(row=rr, column=ci)
            cell.border = border
            if ci in (2, 3, 4, 5, 7):
                cell.number_format = "#,##0.00"
        rr += 1

    ws_rooms.cell(row=rr, column=3, value="TOTALS").font = bold_font
    for ci, col_let in ((4, "D"), (5, "E"), (6, "F"), (7, "G"), (8, "H")):
        tc = ws_rooms.cell(row=rr, column=ci, value=f"=SUM({col_let}4:{col_let}{rr - 1})")
        tc.font = bold_font
        tc.fill = sub_fill
        tc.border = border
        if ci in (4, 5, 7):
            tc.number_format = "#,##0.00"

    for ci, w in enumerate([30, 12, 12, 16, 14, 9, 14, 12, 10], 1):
        ws_rooms.column_dimensions[get_column_letter(ci)].width = w

    # --- Sheet 1: Executive Summary (100% Linked via Live Formulas) ---
    ws_sum["A1"] = f"Executive Cost Summary — {spec.get('project_title', project_dir.name)}"
    ws_sum["A1"].font = title_font
    summary_rows = [
        ("Total Floor Area (m2)", f"='Room Schedule'!D{rr}"),
        ("Direct Construction & Finishing Cost (EGP)", f"='Detailed BOQ'!J{tot_row}"),
        ("Supervision & Contingency 10% (EGP)", f"='Detailed BOQ'!J{sup_row}"),
        ("GRAND TOTAL ESTIMATED BUDGET (EGP)", f"='Detailed BOQ'!J{grand_row}"),
        ("Estimated Cost per m2 (EGP/m2)", "=IF(B4>0,ROUND(B7/B4,2),0)"),
    ]
    ws_sum.cell(row=3, column=1, value="Metric").fill = dark_fill
    ws_sum.cell(row=3, column=1).font = white_bold
    ws_sum.cell(row=3, column=2, value="Value").fill = dark_fill
    ws_sum.cell(row=3, column=2).font = white_bold
    for idx, (label, formula) in enumerate(summary_rows, 4):
        c1 = ws_sum.cell(row=idx, column=1, value=label)
        c2 = ws_sum.cell(row=idx, column=2, value=formula)
        c1.border = border
        c2.border = border
        c2.number_format = "#,##0.00"
        if "GRAND TOTAL" in label:
            c1.font = bold_font
            c2.font = bold_font
            c2.fill = accent_fill
    if has_prelim:
        ws_sum.cell(row=10, column=1, value=f"NOTICE: {STRUCTURAL_DISCLAIMER}").font = warn_font
        ws_sum.cell(row=10, column=1).fill = prelim_fill
        ws_sum.cell(row=10, column=2, value="ARCHITECTURAL BUDGET ONLY").font = warn_font
        ws_sum.cell(row=10, column=2).fill = prelim_fill
    ws_sum.column_dimensions["A"].width = 56
    ws_sum.column_dimensions["B"].width = 28

    wb.save(xlsx_path)

    # Also write numeric snapshot JSON for Presentation Engine & 3D Showcase + Technical Specs MD
    est_direct = 0.0
    items_summary = []
    for code, qty in qty_rows:
        if code in prices:
            p = prices[code]
            gross = round(qty * (1.0 + p["waste_pct"] / 100.0), 2)
            line_total = round(gross * (p["material_egp"] + p["labor_egp"]), 2)
            est_direct += line_total
            items_summary.append({
                "code": code,
                "category": p["category"],
                "item_name": p["item_name"],
                "unit": p["unit"],
                "net_qty": qty,
                "gross_qty": gross,
                "total_egp": line_total,
                "is_preliminary": bool(p.get("is_preliminary", False)),
            })
    est_direct = round(est_direct, 2)
    est_sup = round(est_direct * 0.10, 2)
    est_grand = round(est_direct + est_sup, 2)

    total_area = round(sum(float(r["length_m"]) * float(r["width_m"]) for r in rooms), 2)
    floors_count = len(spec.get("floors", [])) if isinstance(spec.get("floors"), list) and spec.get("floors") else 1
    snapshot = {
        "project_title": spec.get("project_title", project_dir.name),
        "style": spec.get("style", "Architectural Project"),
        "floors_count": floors_count,
        "total_area_m2": total_area,
        "direct_cost_egp": est_direct,
        "supervision_10pct_egp": est_sup,
        "grand_total_egp": est_grand,
        "cost_per_m2_egp": round(est_grand / total_area, 2) if total_area > 0 else 0,
        "excel_file": xlsx_path.name,
        "items_count": len(qty_rows),
        "item_codes": [code for code, _ in qty_rows if code in prices],
        "has_structural_rough_estimate": bool(spec.get("structure_rough_estimate", False)),
        "exterior_facade_area_m2": float(spec.get("exterior_facade_area_m2", 0.0)),
        "structural_disclaimer": STRUCTURAL_DISCLAIMER if has_prelim else "",
        "items": items_summary,
    }
    (out_dir / "boq_summary.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    suppliers = json.loads(SUPPLIERS_JSON.read_text(encoding="utf-8")).get("categories", {}) if SUPPLIERS_JSON.exists() else {}
    spec_lines = [
        f"# المواصفات الفنية وجدول الموردين — {snapshot['project_title']}",
        f"- **المساحة الإجمالية:** {total_area} م² ({floors_count} دور)",
        f"- **التكلفة التقديرية الإجمالية (شامل 10% إشراف وهالك):** {snapshot['grand_total_egp']:,.0f} جنيه مصري",
        f"- **متوسط تكلفة المتر المربع:** {snapshot['cost_per_m2_egp']:,.0f} جنيه/م²",
    ]
    if has_prelim:
        spec_lines.extend([
            "",
            f"> **تنبيه هندسي هام:** بنود الهيكل الخرساني وتكسيات الواجهات هي **{STRUCTURAL_DISCLAIMER}** (ميزانية معمارية استرشادية فقط ولا تُستخدم للتنفيذ الإنشائي).",
        ])
    spec_lines.extend([
        "",
        "## البنود المعتمدة ونسب الهالك",
    ])
    for code, net_qty in qty_rows:
        p = prices.get(code)
        if p:
            spec_lines.append(f"- **{code} — {p['item_name']}**: كمية صافية `{net_qty} {p['unit']}` + هالك `{p['waste_pct']}%` ({p['note']})")
    spec_lines.append("\n## الموردون المعتمدون في السوق المحلي")
    for cat, brands in suppliers.items():
        spec_lines.append(f"- **{cat}:** {', '.join(brands)}")

    (out_dir / "technical_specs.md").write_text("\n".join(spec_lines), encoding="utf-8")
    print(f"OK: Live-formula Excel BOQ saved to {xlsx_path} ({len(qty_rows)} items, Grand Total: {snapshot['grand_total_egp']:,.0f} EGP)")
    return xlsx_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python engines/boq_engine/boq_generator.py projects/<project_name>")
        sys.exit(1)
    generate_boq(Path(sys.argv[1]))
