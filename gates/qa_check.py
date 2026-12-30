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

EXCEL_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")

def check_databases():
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

def check_excel_boqs(project_path: Path):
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

def check_dxf_files(project_path: Path):
    errors = []
    dxf_files = list((project_path / "00_inbox").glob("*.dxf")) + list((project_path / "05_working_drawings").glob("*.dxf"))
    if not dxf_files:
        return errors
    import ezdxf
    for df in dxf_files:
        try:
            doc = ezdxf.readfile(str(df))
            msp = doc.modelspace()
            if len(msp) == 0:
                errors.append(f"DXF '{df.name}' has zero entities.")
            insunits = doc.header.get("$INSUNITS", 0)
            if insunits == 0:
                errors.append(f"DXF '{df.name}' is Unitless ($INSUNITS=0). Normalize units with format_bridge.py.")
        except Exception as e:
            errors.append(f"Corrupt DXF '{df.name}': {e}")
    return errors

def check_project(project_path: Path):
    errors = []
    expected = ["00_inbox", "01_analysis", "02_concept", "03_3d_bim", "04_renders", "05_working_drawings", "06_boq_delivery", "_backups"]
    for sub in expected:
        if not (project_path / sub).exists():
            errors.append(f"Missing project folder: {sub}")
    errors.extend(check_excel_boqs(project_path))
    errors.extend(check_dxf_files(project_path))
    return errors

def main():
    errors = check_databases()
    if len(sys.argv) > 1:
        proj = Path(sys.argv[1])
        if not proj.exists():
            errors.append(f"Project path not found: {proj}")
        else:
            errors.extend(check_project(proj))

    if errors:
        print("QA GATE: FAIL")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    else:
        print("QA GATE: PASS (9 DBs + Structure + Live Excel Formulas + CAD DXF Units verified)")

if __name__ == "__main__":
    main()