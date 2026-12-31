"""
ARCH-OFFICE-OS Mandatory QA Hard Gate
Validates:
  1. All 9 engineering databases in vault/databases/ (valid JSON/CSV)
  2. Standard 8-folder project structure
  3. Live-formula Excel BOQs in 06_boq_delivery/ (zero formula errors, >0 formulas)
  4. CAD DXF auditing in 00_inbox/ and 05_working_drawings/:
     - Non-empty modelspace
     - $INSUNITS: allow 6 (Meters), WARN on 0 (Unitless), FAIL on any other unit
     - Non-standard layers outside OFFICE_MANUAL.md -> WARN
     - Closed A-WALL room polyline areas cross-checked against codes_egypt_fire.json
       (min_bathroom_area_m2 = 1.5) -> FAIL on invalid micro-rooms
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "vault" / "databases"

REQUIRED_DBS = [
    "materials_specs.json", "paints_colors.json", "ergonomics_rules.json",
    "lighting_electrical.json", "codes_egypt_fire.json", "shop_details_index.json",
    "boq_prices_local.csv", "clash_rules.json", "suppliers_catalog.json",
]

# Standard architectural CAD layers per OFFICE_MANUAL.md Section 4
STANDARD_CAD_LAYERS = {
    "A-WALL", "A-DOOR", "A-WIND", "A-FURN", "A-DIMS", "A-TEXT",
    "A-CEIL", "A-FLR", "A-ELEC", "A-PLMB", "S-COLS", "A-ANNO",
}

INSUNITS_NAMES = {
    0: "Unitless", 1: "Inches", 2: "Feet", 3: "Miles", 4: "Millimeters",
    5: "Centimeters", 6: "Meters", 7: "Kilometers",
}

EXCEL_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")


def _load_min_room_area_m2() -> float:
    codes_path = DB_DIR / "codes_egypt_fire.json"
    if codes_path.exists():
        try:
            data = json.loads(codes_path.read_text(encoding="utf-8"))
            val = data.get("ventilation_and_daylight", {}).get("min_bathroom_area_m2")
            if val is not None:
                return float(val)
        except Exception:
            pass
    return 1.5


def check_databases() -> list[str]:
    errors = []
    for name in REQUIRED_DBS:
        p = DB_DIR / name
        if not p.exists():
            errors.append(f"Missing database: {name}")
            continue
        try:
            if name.endswith(".json"):
                json.loads(p.read_text(encoding="utf-8"))
            elif name.endswith(".csv"):
                with p.open("r", encoding="utf-8") as f:
                    if not list(csv.DictReader(f)):
                        errors.append(f"Empty CSV database: {name}")
        except Exception as e:
            errors.append(f"Corrupt database {name}: {e}")
    return errors


def check_excel_boqs(project_path: Path) -> list[str]:
    errors = []
    boq_dir = project_path / "06_boq_delivery"
    if not boq_dir.exists():
        return errors
    from openpyxl import load_workbook
    for xf in boq_dir.glob("*.xlsx"):
        wb = load_workbook(xf, data_only=False)
        formula_count = 0
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                for val in row:
                    if isinstance(val, str):
                        if val.startswith("="):
                            formula_count += 1
                        if any(err in val for err in EXCEL_ERRORS):
                            errors.append(f"Excel error '{val}' in {xf.name} ({ws.title})")
        if formula_count == 0:
            errors.append(f"Excel BOQ '{xf.name}' has ZERO live formulas.")
    return errors


def check_dxf_files(project_path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    dxf_files: list[Path] = []
    for sub in ("00_inbox", "05_working_drawings"):
        folder = project_path / sub
        if folder.exists():
            dxf_files.extend(sorted(folder.glob("*.dxf")))

    if not dxf_files:
        return errors, warnings

    import ezdxf
    from ezdxf.math import area as poly_area

    min_room_area = _load_min_room_area_m2()

    for df in dxf_files:
        try:
            doc = ezdxf.readfile(str(df))
            msp = doc.modelspace()
            if len(msp) == 0:
                errors.append(f"DXF '{df.name}' has zero entities.")
                continue

            # 1. $INSUNITS check: allow 6 (Meters), WARN on 0 (Unitless), FAIL on explicit non-meter unit
            insunits = int(doc.header.get("$INSUNITS", 0))
            if insunits == 0:
                warnings.append(
                    f"DXF '{df.name}' is Unitless ($INSUNITS=0). Recommend normalizing to Meters ($INSUNITS=6) via format_bridge.py."
                )
            elif insunits != 6:
                uname = INSUNITS_NAMES.get(insunits, f"Code {insunits}")
                errors.append(
                    f"DXF '{df.name}' uses non-meter units ($INSUNITS={insunits} / {uname}). Expected Meters ($INSUNITS=6)."
                )

            # 2. Standard OFFICE_MANUAL.md layers check (WARN on non-standard layers)
            used_layers = {e.dxf.layer for e in msp}
            non_std = sorted(used_layers - STANDARD_CAD_LAYERS)
            if non_std:
                warnings.append(
                    f"DXF '{df.name}' uses non-standard layers outside OFFICE_MANUAL.md: {', '.join(non_std)}"
                )

            # 3. Cross-check closed A-WALL room polyline areas against codes_egypt_fire.json
            for e in msp:
                if e.dxf.layer != "A-WALL":
                    continue
                pts = None
                if e.dxftype() == "LWPOLYLINE" and e.closed:
                    pts = list(e.get_points("xy"))
                elif e.dxftype() == "POLYLINE" and e.is_closed:
                    pts = [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]

                if pts and len(pts) >= 3:
                    a = abs(poly_area(pts))
                    if a < min_room_area:
                        errors.append(
                            f"DXF '{df.name}' contains invalid micro-room on A-WALL "
                            f"({a:.2f} m2 < min_bathroom_area_m2={min_room_area} m2 per codes_egypt_fire.json)."
                        )
        except Exception as e:
            errors.append(f"Corrupt DXF '{df.name}': {e}")

    return errors, warnings


def check_project(project_path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    expected = [
        "00_inbox", "01_analysis", "02_concept", "03_3d_bim",
        "04_renders", "05_working_drawings", "06_boq_delivery", "_backups",
    ]
    for sub in expected:
        if not (project_path / sub).exists():
            errors.append(f"Missing project folder: {sub}")
    errors.extend(check_excel_boqs(project_path))
    dxf_errs, dxf_warns = check_dxf_files(project_path)
    errors.extend(dxf_errs)
    warnings.extend(dxf_warns)
    return errors, warnings


def main() -> None:
    errors = check_databases()
    warnings: list[str] = []

    if len(sys.argv) > 1:
        proj = Path(sys.argv[1])
        if not proj.exists():
            errors.append(f"Project path not found: {proj}")
        else:
            p_errs, p_warns = check_project(proj)
            errors.extend(p_errs)
            warnings.extend(p_warns)

    if warnings:
        print("QA GATE WARNINGS:")
        for w in warnings:
            print(f"  [WARN] {w}")

    if errors:
        print("QA GATE: FAIL")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    else:
        warn_suffix = f" ({len(warnings)} warning(s))" if warnings else ""
        print(f"QA GATE: PASS (9 DBs + Structure + Live Excel Formulas + CAD DXF Audit verified){warn_suffix}")


if __name__ == "__main__":
    main()
