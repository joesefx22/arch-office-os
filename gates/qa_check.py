"""
ARCH-OFFICE-OS Mandatory QA Hard Gate (v2.2.0)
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
  5. Optional Brain Completeness Audit (--check-brain):
     - ergonomics_rules.json >= 50 rules
     - materials_specs.json >= 35 materials
     - paints_colors.json >= 40 paint codes
     - boq_prices_local.csv >= 50 items
     - world-styles-encyclopedia/references/ >= 10 style playbooks
     - vault/design_vault.db >= 80 design cards
     - vault/assets_index.json >= 35 local CAD blocks, >= 10 local shop details, Poly Haven loaded
     - engines/bridges/arch_office_mcp.py registers all 17 MCP tools
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DB_DIR = ROOT / "vault" / "databases"
VAULT_DB = ROOT / "vault" / "design_vault.db"
ASSETS_JSON = ROOT / "vault" / "assets_index.json"
STYLES_REF_DIR = ROOT / ".agent" / "skills" / "world-styles-encyclopedia" / "references"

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

EXPECTED_MCP_TOOLS = {
    "search_design_vault",
    "fetch_web_references",
    "save_design_to_vault",
    "search_assets_and_polyhaven",
    "query_engineering_db",
    "backup_project_file",
    "run_project_intake",
    "run_qa_gate",
    "generate_project_boq",
    "build_client_presentation",
    "build_render_prompt_pack",
    "build_walkthrough_video",
    "generate_autocad_layers_lisp",
    "generate_blender_arch_camera_script",
    "generate_floorplan_dxf",
    "ingest_book_to_skill",
    "build_3d_villa_website",
}

BRAIN_THRESHOLDS = {
    "ergonomics_rules": 50,
    "materials_specs": 35,
    "paints_colors": 40,
    "boq_items": 50,
    "style_playbooks": 10,
    "vault_design_cards": 80,
    "local_cad_blocks": 35,
    "local_shop_details": 10,
    "polyhaven_total": 1,
    "mcp_tools": 17,
}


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


def check_brain_completeness() -> tuple[list[str], dict[str, int]]:
    """Verify architectural brain completeness thresholds across DBs, styles, vault, CAD assets, and 16 MCP tools."""
    errors: list[str] = []
    stats: dict[str, int] = {
        "ergonomics_rules": 0,
        "materials_specs": 0,
        "paints_colors": 0,
        "boq_items": 0,
        "style_playbooks": 0,
        "vault_design_cards": 0,
        "local_cad_blocks": 0,
        "local_shop_details": 0,
        "polyhaven_textures": 0,
        "polyhaven_hdris": 0,
        "polyhaven_models": 0,
        "polyhaven_total": 0,
        "mcp_tools": 0,
    }

    # 1. ergonomics_rules.json >= 50 rules
    try:
        ergo = json.loads((DB_DIR / "ergonomics_rules.json").read_text(encoding="utf-8"))
        ergo_count = sum(len(v) for v in ergo.values() if isinstance(v, dict))
        stats["ergonomics_rules"] = ergo_count
        if ergo_count < BRAIN_THRESHOLDS["ergonomics_rules"]:
            errors.append(
                f"Brain Audit: ergonomics_rules.json has {ergo_count} rules (expected >= {BRAIN_THRESHOLDS['ergonomics_rules']})."
            )
    except Exception as exc:
        errors.append(f"Brain Audit: failed reading ergonomics_rules.json: {exc}")

    # 2. materials_specs.json >= 35 materials
    try:
        mats = json.loads((DB_DIR / "materials_specs.json").read_text(encoding="utf-8"))
        mat_count = len(mats.get("materials", [])) if isinstance(mats, dict) else len(mats)
        stats["materials_specs"] = mat_count
        if mat_count < BRAIN_THRESHOLDS["materials_specs"]:
            errors.append(
                f"Brain Audit: materials_specs.json has {mat_count} materials (expected >= {BRAIN_THRESHOLDS['materials_specs']})."
            )
    except Exception as exc:
        errors.append(f"Brain Audit: failed reading materials_specs.json: {exc}")

    # 3. paints_colors.json >= 40 paint codes
    try:
        paints = json.loads((DB_DIR / "paints_colors.json").read_text(encoding="utf-8"))
        paint_count = len(paints.get("local_popular_palettes", [])) if isinstance(paints, dict) else len(paints)
        stats["paints_colors"] = paint_count
        if paint_count < BRAIN_THRESHOLDS["paints_colors"]:
            errors.append(
                f"Brain Audit: paints_colors.json has {paint_count} paint codes (expected >= {BRAIN_THRESHOLDS['paints_colors']})."
            )
    except Exception as exc:
        errors.append(f"Brain Audit: failed reading paints_colors.json: {exc}")

    # 4. boq_prices_local.csv >= 50 items
    try:
        with (DB_DIR / "boq_prices_local.csv").open("r", encoding="utf-8") as f:
            boq_count = len(list(csv.DictReader(f)))
        stats["boq_items"] = boq_count
        if boq_count < BRAIN_THRESHOLDS["boq_items"]:
            errors.append(
                f"Brain Audit: boq_prices_local.csv has {boq_count} items (expected >= {BRAIN_THRESHOLDS['boq_items']})."
            )
    except Exception as exc:
        errors.append(f"Brain Audit: failed reading boq_prices_local.csv: {exc}")

    # 5. world-styles-encyclopedia/references/ >= 10 style playbooks
    if not STYLES_REF_DIR.exists():
        errors.append(f"Brain Audit: missing directory {STYLES_REF_DIR.relative_to(ROOT)}")
    else:
        playbooks = [p for p in STYLES_REF_DIR.glob("*.md") if p.is_file()]
        stats["style_playbooks"] = len(playbooks)
        if len(playbooks) < BRAIN_THRESHOLDS["style_playbooks"]:
            errors.append(
                f"Brain Audit: world-styles-encyclopedia/references/ has {len(playbooks)} playbooks (expected >= {BRAIN_THRESHOLDS['style_playbooks']})."
            )

    # 6. vault/design_vault.db >= 80 design cards
    if not VAULT_DB.exists():
        errors.append("Brain Audit: missing vault/design_vault.db")
    else:
        try:
            conn = sqlite3.connect(VAULT_DB)
            try:
                card_count = int(conn.execute("SELECT COUNT(*) FROM designs").fetchone()[0])
            finally:
                conn.close()
            stats["vault_design_cards"] = card_count
            if card_count < BRAIN_THRESHOLDS["vault_design_cards"]:
                errors.append(
                    f"Brain Audit: vault/design_vault.db has {card_count} design cards (expected >= {BRAIN_THRESHOLDS['vault_design_cards']})."
                )
        except Exception as exc:
            errors.append(f"Brain Audit: failed querying vault/design_vault.db: {exc}")

    # 7. vault/assets_index.json >= 35 local CAD blocks, >= 10 local shop details, and Poly Haven loaded
    if not ASSETS_JSON.exists():
        errors.append("Brain Audit: missing vault/assets_index.json")
    else:
        try:
            assets = json.loads(ASSETS_JSON.read_text(encoding="utf-8"))
            cad_blocks = len(assets.get("local_cad_blocks", []))
            shop_details = len(assets.get("local_shop_details", []))
            ph = assets.get("polyhaven", {}) if isinstance(assets.get("polyhaven"), dict) else {}
            ph_tex = len(ph.get("textures", []))
            ph_hdri = len(ph.get("hdris", []))
            ph_mod = len(ph.get("models", []))
            ph_total = ph_tex + ph_hdri + ph_mod

            stats["local_cad_blocks"] = cad_blocks
            stats["local_shop_details"] = shop_details
            stats["polyhaven_textures"] = ph_tex
            stats["polyhaven_hdris"] = ph_hdri
            stats["polyhaven_models"] = ph_mod
            stats["polyhaven_total"] = ph_total

            if cad_blocks < BRAIN_THRESHOLDS["local_cad_blocks"]:
                errors.append(
                    f"Brain Audit: assets_index.json has {cad_blocks} local CAD blocks (expected >= {BRAIN_THRESHOLDS['local_cad_blocks']})."
                )
            if shop_details < BRAIN_THRESHOLDS["local_shop_details"]:
                errors.append(
                    f"Brain Audit: assets_index.json has {shop_details} local shop details (expected >= {BRAIN_THRESHOLDS['local_shop_details']})."
                )
            if ph_total < BRAIN_THRESHOLDS["polyhaven_total"] or ph_tex == 0 or ph_hdri == 0 or ph_mod == 0:
                errors.append(
                    f"Brain Audit: Poly Haven index incomplete (textures={ph_tex}, hdris={ph_hdri}, models={ph_mod})."
                )
        except Exception as exc:
            errors.append(f"Brain Audit: failed reading vault/assets_index.json: {exc}")

    # 8. arch_office_mcp.py registers all 16 tools
    try:
        import engines.bridges.arch_office_mcp as mcp_mod

        registered_tools: list[str] = []
        tm = getattr(mcp_mod.mcp, "_tool_manager", None)
        if tm is not None and hasattr(tm, "_tools"):
            registered_tools = sorted(tm._tools.keys())
        elif hasattr(mcp_mod.mcp, "list_tools"):
            listed = asyncio.run(mcp_mod.mcp.list_tools())
            registered_tools = sorted(t.name for t in listed)

        stats["mcp_tools"] = len(registered_tools)
        missing_tools = sorted(EXPECTED_MCP_TOOLS - set(registered_tools))
        if len(registered_tools) < BRAIN_THRESHOLDS["mcp_tools"] or missing_tools:
            errors.append(
                f"Brain Audit: arch_office_mcp.py registered {len(registered_tools)}/{BRAIN_THRESHOLDS['mcp_tools']} tools"
                + (f" (missing: {', '.join(missing_tools)})" if missing_tools else "")
            )
    except Exception as exc:
        errors.append(f"Brain Audit: failed inspecting arch_office_mcp.py tools: {exc}")

    return errors, stats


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
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="ARCH-OFFICE-OS Mandatory QA Hard Gate")
    parser.add_argument("project", nargs="?", default=None, help="Optional project directory path to validate.")
    parser.add_argument(
        "--check-brain",
        action="store_true",
        help="Run Architectural Brain Completeness Audit (DBs, styles, Design Vault, CAD/shop details, Poly Haven, 17 MCP tools).",
    )
    args = parser.parse_args()

    errors = check_databases()
    warnings: list[str] = []
    brain_stats: dict[str, int] | None = None

    if args.project:
        proj = Path(args.project)
        if not proj.exists():
            errors.append(f"Project path not found: {proj}")
        else:
            p_errs, p_warns = check_project(proj)
            errors.extend(p_errs)
            warnings.extend(p_warns)

    if args.check_brain:
        b_errs, brain_stats = check_brain_completeness()
        errors.extend(b_errs)
        print(
            "BRAIN COMPLETENESS AUDIT: "
            f"ergo={brain_stats['ergonomics_rules']} (>=50), "
            f"materials={brain_stats['materials_specs']} (>=35), "
            f"paints={brain_stats['paints_colors']} (>=40), "
            f"boq={brain_stats['boq_items']} (>=50), "
            f"styles={brain_stats['style_playbooks']} (>=10), "
            f"vault={brain_stats['vault_design_cards']} (>=80), "
            f"cad_blocks={brain_stats['local_cad_blocks']} (>=35), "
            f"shop_details={brain_stats['local_shop_details']} (>=10), "
            f"polyhaven={brain_stats['polyhaven_total']} "
            f"(tex={brain_stats['polyhaven_textures']}, hdri={brain_stats['polyhaven_hdris']}, mod={brain_stats['polyhaven_models']}), "
            f"mcp_tools={brain_stats['mcp_tools']}/17"
        )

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
        brain_suffix = " + Brain Completeness Audit" if args.check_brain else ""
        warn_suffix = f" ({len(warnings)} warning(s))" if warnings else ""
        print(
            f"QA GATE: PASS (9 DBs + Structure + Live Excel Formulas + CAD DXF Audit{brain_suffix} verified){warn_suffix}"
        )


if __name__ == "__main__":
    main()
