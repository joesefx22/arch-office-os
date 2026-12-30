import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "vault" / "databases"

REQUIRED_DBS = [
    "materials_specs.json",
    "paints_colors.json",
    "ergonomics_rules.json",
    "lighting_electrical.json",
    "codes_egypt_fire.json",
    "shop_details_index.json",
    "boq_prices_local.csv",
    "clash_rules.json",
    "suppliers_catalog.json",
]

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
                    rows = list(csv.DictReader(f))
                if not rows:
                    errors.append(f"Empty CSV database: {name}")
        except Exception as e:
            errors.append(f"Corrupt database {name}: {e}")
    return errors

def check_project(project_path: Path):
    errors = []
    expected = ["00_inbox", "01_analysis", "02_concept", "03_3d_bim", "04_renders", "05_working_drawings", "06_boq_delivery", "_backups"]
    for sub in expected:
        if not (project_path / sub).exists():
            errors.append(f"Missing project folder: {sub}")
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
        print("QA GATE: PASS (All 9 engineering databases & structure verified)")

if __name__ == "__main__":
    main()