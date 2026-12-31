r"""
ARCH-OFFICE-OS End-to-End 9-Subsystem Stress Test Suite (Phase A + B + C)
Verifies all headless engines, databases, templates, MCP tool registry, and QA hard gate rules
with ZERO desktop CAD software installed.

Usage:
  .\.venv\Scripts\python.exe gates\e2e_stress_test.py
"""
import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SMOKE_PROJ = ROOT / "projects" / "_smoke_test"
DEMO_PROJ = ROOT / "projects" / "demo_cairo_apt_140m"

results: list[tuple[str, bool, str]] = []


def record(name: str, passed: bool, detail: str) -> None:
    results.append((name, passed, detail))
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] {name}: {detail}")


def test_1_databases_and_boq_csv() -> None:
    from gates.qa_check import check_databases

    db_errs = check_databases()
    csv_path = ROOT / "vault" / "databases" / "boq_prices_local.csv"
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        rows = list(reader)

    expected_headers = [
        "item_code", "category", "item_name", "unit",
        "material_egp", "labor_egp", "waste_pct", "coverage_note", "last_updated",
    ]
    codes = {r["item_code"] for r in rows}
    required_codes = {"BLD-01", "PLS-01", "GYP-01", "GYP-02", "PNT-01", "FLR-01", "FLR-02", "ELC-01", "PLB-01",
                      "WP-01", "ALU-01", "CRP-01", "FLR-SK", "HVAC-01"}
    missing_codes = sorted(required_codes - codes)

    ok = (
        not db_errs
        and headers == expected_headers
        and len(rows) == 55
        and len(codes) == 55
        and not missing_codes
    )
    detail = f"9 DBs valid, boq_prices_local.csv={len(rows)} unique items, missing={missing_codes}"
    if db_errs:
        detail += f", db_errs={db_errs}"
    record("1. Engineering DBs & 55-Item Egyptian BOQ CSV", ok, detail)


def test_2_vault_and_assets() -> None:
    vdb = ROOT / "vault" / "design_vault.db"
    ajson = ROOT / "vault" / "assets_index.json"
    ok = vdb.exists() and ajson.exists()
    count = 0
    if ok:
        conn = sqlite3.connect(vdb)
        try:
            count = conn.execute("SELECT COUNT(*) FROM designs").fetchone()[0]
        finally:
            conn.close()
        assets = json.loads(ajson.read_text(encoding="utf-8"))
        ok = count > 0 and isinstance(assets, dict) and "polyhaven" in assets
    record("2. Design Vault FTS5 & Assets Index", ok, f"design_vault rows={count}, assets_index ready={ajson.exists()}")


def test_3_mcp_15_tools() -> None:
    import engines.bridges.arch_office_mcp as m

    tools = []
    tm = getattr(m.mcp, "_tool_manager", None)
    if tm is not None and hasattr(tm, "_tools"):
        tools = sorted(tm._tools.keys())
    elif hasattr(m.mcp, "list_tools"):
        import asyncio
        listed = asyncio.run(m.mcp.list_tools())
        tools = sorted(t.name for t in listed)

    required = {"generate_floorplan_dxf", "fetch_web_references", "save_design_to_vault", "run_qa_gate", "generate_project_boq"}
    ok = len(tools) == 15 and required.issubset(set(tools))
    record("3. Native MCP Server Tool Registry", ok, f"registered={len(tools)} tools (expected 15), has generate_floorplan_dxf={'generate_floorplan_dxf' in tools}")


def test_4_floorplan_dxf_and_title_block() -> None:
    import ezdxf
    from PIL import Image

    layout_json = SMOKE_PROJ / "02_concept" / "layout_sample.json"
    out_dxf = SMOKE_PROJ / "05_working_drawings" / "layout_sample.dxf"
    out_png = SMOKE_PROJ / "05_working_drawings" / "layout_sample_preview.png"
    blank_tpl = ROOT / "templates" / "title_blocks" / "A3_arch_office.dxf"

    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "bridges" / "floorplan_generator.py"), str(layout_json), str(out_dxf)],
        capture_output=True, text=True,
    )
    ok = res.returncode == 0 and out_dxf.exists() and out_png.exists() and blank_tpl.exists()
    detail = ""
    if ok:
        doc = ezdxf.readfile(str(out_dxf))
        msp = doc.modelspace()
        layers = sorted({e.dxf.layer for e in msp})
        expected_layers = {"A-WALL", "A-DOOR", "A-WIND", "A-DIMS", "A-TEXT", "A-ANNO"}
        closed_wall_polys = [e for e in msp if e.dxf.layer == "A-WALL" and e.dxftype() == "LWPOLYLINE" and e.closed]
        arcs = [e for e in msp if e.dxf.layer == "A-DOOR" and e.dxftype() == "ARC"]

        tpl_doc = ezdxf.readfile(str(blank_tpl))
        with Image.open(out_png) as im:
            pw, ph = im.size

        ok = (
            doc.dxfversion == "AC1032"
            and doc.header.get("$INSUNITS") == 6
            and set(layers) == expected_layers
            and len(closed_wall_polys) == 12
            and len(arcs) >= 10
            and tpl_doc.dxfversion == "AC1032"
            and tpl_doc.header.get("$INSUNITS") == 6
            and pw >= 1500 and ph >= 1000
        )
        detail = f"DXF={doc.dxfversion}, $INSUNITS={doc.header.get('$INSUNITS')}, layers={layers}, room_polys={len(closed_wall_polys)}, door_arcs={len(arcs)}, preview={pw}x{ph}px"
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("4. Headless Floorplan DXF & A3 Title Block Engine", ok, detail)


def test_5_unified_live_formula_boq() -> None:
    from openpyxl import load_workbook

    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "boq_engine" / "boq_generator.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    xlsx = SMOKE_PROJ / "06_boq_delivery" / f"BOQ_{SMOKE_PROJ.name}.xlsx"
    ok = res.returncode == 0 and xlsx.exists()
    detail = ""
    if ok:
        wb = load_workbook(xlsx, data_only=False)
        sheets = wb.sheetnames
        ws_det = wb["Detailed BOQ"]
        ws_sum = wb["Summary"]
        ws_rooms = wb["Room Schedule"]

        det_codes = set()
        det_formulas = 0
        for row in ws_det.iter_rows(min_row=5, values_only=True):
            if row[0]:
                det_codes.add(row[0])
            for v in row:
                if isinstance(v, str) and v.startswith("="):
                    det_formulas += 1

        sum_formulas = sum(
            1 for row in ws_sum.iter_rows(values_only=True)
            for v in row if isinstance(v, str) and v.startswith("=")
        )
        room_formulas = sum(
            1 for row in ws_rooms.iter_rows(values_only=True)
            for v in row if isinstance(v, str) and v.startswith("=")
        )

        new_phase_c_codes = {"WP-01", "ALU-01", "CRP-01", "FLR-SK", "HVAC-01"}
        missing = sorted(new_phase_c_codes - det_codes)
        ok = (
            sheets == ["Summary", "Detailed BOQ", "Room Schedule"]
            and not missing
            and det_formulas >= 25
            and sum_formulas >= 5
            and room_formulas >= 10
        )
        detail = f"sheets={sheets}, formulas(Sum={sum_formulas}, Det={det_formulas}, Rooms={room_formulas}), PhaseC_codes_missing={missing}"
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("5. Unified Live-Formula Excel BOQ Engine", ok, detail)


def test_6_arabic_office_templates() -> None:
    q_path = ROOT / "templates" / "contracts" / "client_questionnaire_ar.md"
    c_path = ROOT / "templates" / "contracts" / "design_supervision_contract_ar.md"
    ok = q_path.exists() and c_path.exists()
    detail = ""
    if ok:
        q_txt = q_path.read_text(encoding="utf-8")
        c_txt = c_path.read_text(encoding="utf-8")
        q_checks = all(k in q_txt for k in ("نوع المشروع", "الميزانية", "الإضاءة", "التكييف", "الجدول الزمني"))
        c_checks = all(k in c_txt for k in ("نطاق الأعمال", "مراحل التسليم", "التعديلات", "الدفعات", "الملكية الفكرية", "الاستلام والتسليم"))
        ok = q_checks and c_checks and len(q_txt) > 2000 and len(c_txt) > 4000
        detail = f"questionnaire={len(q_txt.splitlines())} lines, contract={len(c_txt.splitlines())} lines"
    else:
        detail = "One or more Arabic template files missing"
    record("6. Arabic Architectural Office Templates", ok, detail)


def test_7_intake_and_format_bridge() -> None:
    r1 = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "intake" / "intake_pipeline.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    dxf_in = SMOKE_PROJ / "05_working_drawings" / "layout_sample.dxf"
    r2 = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "bridges" / "format_bridge.py"), "inspect", str(dxf_in)],
        capture_output=True, text=True,
    )
    ok = r1.returncode == 0 and r2.returncode == 0 and '"insunits_code": 6' in r2.stdout
    detail = f"intake_rc={r1.returncode} ({SMOKE_PROJ.name}), bridge_inspect_meters={'\"insunits_code\": 6' in r2.stdout}"
    record("7. Multimodal Intake & Universal Format Bridge", ok, detail)


def test_8_presentation_and_render_router() -> None:
    r1 = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "render_router" / "render_router.py"), "prompt-pack", str(SMOKE_PROJ), "--style", "Warm Minimalism"],
        capture_output=True, text=True,
    )
    r2 = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "presentation_engine" / "build_presentation.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    pptx = SMOKE_PROJ / "06_boq_delivery" / f"Client_Presentation_{SMOKE_PROJ.name}.pptx"
    html = SMOKE_PROJ / "06_boq_delivery" / f"Client_Presentation_{SMOKE_PROJ.name}.html"
    ok = r1.returncode == 0 and r2.returncode == 0 and pptx.exists() and html.exists()
    detail = f"prompt_pack_rc={r1.returncode}, pptx={pptx.exists()}, html={html.exists()}"
    record("8. Presentation Engine & Render Prompt Router", ok, detail)


def test_9_qa_hard_gate_and_dxf_audit_rules() -> None:
    import ezdxf
    from gates.qa_check import check_dxf_files

    # 9A: Full QA Gate CLI on _smoke_test (must PASS)
    r_pass = subprocess.run(
        [sys.executable, str(ROOT / "gates" / "qa_check.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )

    # 9B: Synthetic DXF QA edge cases inside isolated temp directory
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "00_inbox").mkdir()
        (p / "05_working_drawings").mkdir()

        # Case 1: Non-meter $INSUNITS=4 (mm) -> MUST FAIL
        d1 = ezdxf.new("R2018")
        d1.header["$INSUNITS"] = 4
        d1.modelspace().add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)], close=True, dxfattribs={"layer": "A-WALL"})
        d1.saveas(str(p / "05_working_drawings" / "bad_units.dxf"))
        e1, w1 = check_dxf_files(p)
        (p / "05_working_drawings" / "bad_units.dxf").unlink()

        # Case 2: Unitless $INSUNITS=0 + non-standard layer -> WARN only, zero errors
        d2 = ezdxf.new("R2018")
        d2.header["$INSUNITS"] = 0
        d2.modelspace().add_line((0, 0), (5, 0), dxfattribs={"layer": "CUSTOM_TEMP_LAYER"})
        d2.saveas(str(p / "00_inbox" / "unitless_custom_layer.dxf"))
        e2, w2 = check_dxf_files(p)
        (p / "00_inbox" / "unitless_custom_layer.dxf").unlink()

        # Case 3: Micro-room on A-WALL (0.8m x 1.0m = 0.80 m2 < 1.5 m2) -> MUST FAIL
        d3 = ezdxf.new("R2018")
        d3.header["$INSUNITS"] = 6
        d3.modelspace().add_lwpolyline([(0, 0), (0.8, 0), (0.8, 1.0), (0, 1.0)], close=True, dxfattribs={"layer": "A-WALL"})
        d3.saveas(str(p / "05_working_drawings" / "micro_room.dxf"))
        e3, w3 = check_dxf_files(p)

    ok = (
        r_pass.returncode == 0
        and any("non-meter" in err for err in e1)
        and len(e2) == 0
        and any("Unitless" in w for w in w2)
        and any("non-standard layers" in w for w in w2)
        and any("micro-room" in err for err in e3)
    )
    detail = (
        f"smoke_rc={r_pass.returncode}, mm_fails={bool(e1)}, "
        f"unitless+nonstd_warns={len(w2)}/errs={len(e2)}, micro_room_fails={bool(e3)}"
    )
    record("9. Strict QA Hard Gate & DXF Audit Rules", ok, detail)


def main() -> None:
    print("============================================================")
    print("  ARCH-OFFICE-OS — 9-SUBSYSTEM E2E STRESS TEST (PHASE C)")
    print("============================================================")
    tests = [
        test_1_databases_and_boq_csv,
        test_2_vault_and_assets,
        test_3_mcp_15_tools,
        test_4_floorplan_dxf_and_title_block,
        test_5_unified_live_formula_boq,
        test_6_arabic_office_templates,
        test_7_intake_and_format_bridge,
        test_8_presentation_and_render_router,
        test_9_qa_hard_gate_and_dxf_audit_rules,
    ]
    for fn in tests:
        try:
            fn()
        except Exception as exc:
            record(fn.__name__, False, f"Unhandled exception: {exc}")

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print("============================================================")
    print(f"  SUMMARY: {passed}/{total} SUBSYSTEMS PASSED")
    print("============================================================")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
