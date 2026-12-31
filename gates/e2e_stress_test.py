r"""
ARCH-OFFICE-OS End-to-End 14-Subsystem Master Stress Test Suite (v2.2.0)
Verifies all headless engines, databases, templates, native 17-tool MCP registry,
Supervisor Hub v2 HTTP & Redline endpoints, Telegram Site Bot, FFmpeg video stitching,
strict QA hard gate rules, Brain Completeness Audit, Vision-capable Book-to-Skill
factory, Multi-Floor Villa CAD/BOQ support, and Interactive Three.js 3D Villa Web
Showcase Engine with ZERO desktop CAD software installed.

Usage:
  .\.venv\Scripts\python.exe gates\e2e_stress_test.py
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import py_compile
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SMOKE_PROJ = ROOT / "projects" / "_smoke_test"
TEMPLATE_PROJ = ROOT / "projects" / "00_template_project"

results: list[tuple[str, bool, str]] = []


def record(name: str, passed: bool, detail: str) -> None:
    results.append((name, passed, detail))
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] {name}: {detail}", flush=True)


def _ensure_smoke_project() -> None:
    """Ensure projects/_smoke_test exists with deterministic seed inputs even on a fresh clone."""
    if not SMOKE_PROJ.exists():
        if TEMPLATE_PROJ.exists():
            shutil.copytree(TEMPLATE_PROJ, SMOKE_PROJ)
        else:
            for sub in (
                "00_inbox", "01_analysis", "02_concept", "03_3d_bim",
                "04_renders", "05_working_drawings", "06_boq_delivery", "_backups",
            ):
                (SMOKE_PROJ / sub).mkdir(parents=True, exist_ok=True)

    # Seed architect_notes.md if missing
    notes = SMOKE_PROJ / "00_inbox" / "architect_notes.md"
    if not notes.exists():
        notes.write_text(
            "# Smoke Test Project Notes\n- Style: Warm Minimalism / Japandi\n- Units: Meters ($INSUNITS=6)\n",
            encoding="utf-8",
        )

    # Seed layout_sample.json if missing
    layout_json = SMOKE_PROJ / "02_concept" / "layout_sample.json"
    if not layout_json.exists():
        layout_seed = {
            "project_title": "Smoke Test 3-Bedroom Residence — Warm Minimalist Plan",
            "drawing_number": "A-101",
            "scale_label": "1:50",
            "exterior_wall_m": 0.25,
            "interior_wall_m": 0.12,
            "rooms": [
                {"name": "Reception & Dining", "x": 0.0, "y": 0.0, "w": 8.6, "h": 4.4,
                 "doors": [{"wall": "S", "offset_m": 0.9, "width_m": 1.05}, {"wall": "N", "offset_m": 6.8, "width_m": 1.20}],
                 "windows": [{"wall": "S", "offset_m": 2.9, "width_m": 3.8}, {"wall": "W", "offset_m": 1.3, "width_m": 1.8}]},
                {"name": "Kitchen", "x": 8.6, "y": 0.0, "w": 3.6, "h": 4.4,
                 "doors": [{"wall": "N", "offset_m": 1.3, "width_m": 0.90}],
                 "windows": [{"wall": "S", "offset_m": 1.0, "width_m": 1.6}]},
                {"name": "Guest Bathroom", "x": 12.2, "y": 2.2, "w": 2.2, "h": 2.2,
                 "doors": [{"wall": "N", "offset_m": 0.7, "width_m": 0.80}],
                 "windows": [{"wall": "E", "offset_m": 0.7, "width_m": 0.75}]},
                {"name": "Utility & Storage", "x": 12.2, "y": 0.0, "w": 2.2, "h": 2.2,
                 "doors": [{"wall": "W", "offset_m": 0.7, "width_m": 0.80}],
                 "windows": [{"wall": "E", "offset_m": 0.7, "width_m": 0.80}]},
                {"name": "Corridor", "x": 0.0, "y": 4.4, "w": 14.4, "h": 1.4,
                 "doors": [],
                 "windows": [{"wall": "W", "offset_m": 0.3, "width_m": 0.80}, {"wall": "E", "offset_m": 0.3, "width_m": 0.80}]},
                {"name": "Master Bedroom", "x": 0.0, "y": 5.8, "w": 4.2, "h": 4.4,
                 "doors": [{"wall": "S", "offset_m": 2.9, "width_m": 0.90}],
                 "windows": [{"wall": "N", "offset_m": 1.1, "width_m": 2.0}, {"wall": "W", "offset_m": 1.4, "width_m": 1.6}]},
                {"name": "Master Dressing", "x": 4.2, "y": 5.8, "w": 2.0, "h": 1.9,
                 "doors": [{"wall": "W", "offset_m": 0.5, "width_m": 0.85}],
                 "windows": []},
                {"name": "Master Bathroom", "x": 4.2, "y": 7.7, "w": 2.0, "h": 2.5,
                 "doors": [{"wall": "S", "offset_m": 0.6, "width_m": 0.80}],
                 "windows": [{"wall": "N", "offset_m": 0.6, "width_m": 0.80}]},
                {"name": "Bedroom 2", "x": 6.2, "y": 5.8, "w": 3.2, "h": 4.4,
                 "doors": [{"wall": "S", "offset_m": 1.1, "width_m": 0.90}],
                 "windows": [{"wall": "N", "offset_m": 0.8, "width_m": 1.6}]},
                {"name": "Bedroom 3", "x": 9.4, "y": 5.8, "w": 3.0, "h": 4.4,
                 "doors": [{"wall": "S", "offset_m": 1.0, "width_m": 0.90}],
                 "windows": [{"wall": "N", "offset_m": 0.7, "width_m": 1.6}]},
                {"name": "Main Bathroom", "x": 12.4, "y": 5.8, "w": 2.0, "h": 2.6,
                 "doors": [{"wall": "S", "offset_m": 0.6, "width_m": 0.80}],
                 "windows": [{"wall": "E", "offset_m": 0.9, "width_m": 0.75}]},
                {"name": "North Balcony", "x": 12.4, "y": 8.4, "w": 2.0, "h": 1.8,
                 "doors": [{"wall": "W", "offset_m": 0.45, "width_m": 0.90}],
                 "windows": [{"wall": "N", "offset_m": 0.3, "width_m": 1.4}, {"wall": "E", "offset_m": 0.3, "width_m": 1.2}]},
            ],
        }
        layout_json.parent.mkdir(parents=True, exist_ok=True)
        layout_json.write_text(json.dumps(layout_seed, ensure_ascii=False, indent=2), encoding="utf-8")

    # Seed 2 lightweight architectural render frames in 04_renders/ for critique + FFmpeg video + PPTX
    renders_dir = SMOKE_PROJ / "04_renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    existing_imgs = [
        p for p in renders_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"} and not p.name.startswith("critique_")
    ]
    if len(existing_imgs) < 2:
        from PIL import Image, ImageDraw
        for idx, (fname, bg, label) in enumerate([
            ("01_smoke_reception.png", "#181D26", "SMOKE TEST — RECEPTION (WARM MINIMALISM)"),
            ("02_smoke_master_suite.png", "#1F242D", "SMOKE TEST — MASTER SUITE (JAPANDI)"),
        ], 1):
            im = Image.new("RGB", (1280, 720), bg)
            dr = ImageDraw.Draw(im)
            dr.rectangle([40, 40, 1240, 130], fill="#262D3B", outline="#D4A373", width=3)
            dr.text((70, 72), f"SCENE {idx}: {label}", fill="#F5F3EE")
            dr.rectangle([80, 200, 420, 560], fill="#F1ECE1", outline="#D4A373", width=2)
            dr.rectangle([460, 200, 800, 560], fill="#C8B8A2", outline="#D4A373", width=2)
            dr.rectangle([840, 200, 1180, 560], fill="#8B6F4E", outline="#D4A373", width=2)
            im.save(renders_dir / fname, "PNG")


def test_1_floorplan_dxf_png_and_title_block() -> None:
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
        detail = (
            f"DXF={doc.dxfversion}, $INSUNITS={doc.header.get('$INSUNITS')}, "
            f"layers={len(layers)}, rooms={len(closed_wall_polys)}, arcs={len(arcs)}, preview={pw}x{ph}px"
        )
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("1. Headless floorplan_generator.py (DXF + 200 DPI PNG + A3 Title Block)", ok, detail)


def test_2_format_bridge_dxf_inspection() -> None:
    dxf_in = SMOKE_PROJ / "05_working_drawings" / "layout_sample.dxf"
    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "bridges" / "format_bridge.py"), "inspect", str(dxf_in)],
        capture_output=True, text=True,
    )
    ok = False
    detail = ""
    if res.returncode == 0:
        try:
            info = json.loads(res.stdout)
            ok = (
                info.get("dxf_version") == "AC1032"
                and info.get("insunits_code") == 6
                and info.get("insunits_name") == "Meters"
                and int(info.get("entity_count", 0)) > 50
            )
            detail = (
                f"version={info.get('dxf_version')}, units={info.get('insunits_name')}({info.get('insunits_code')}), "
                f"entities={info.get('entity_count')}, layers={len(info.get('layers', []))}"
            )
        except json.JSONDecodeError as exc:
            detail = f"Invalid JSON output: {exc}"
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("2. Universal format_bridge.py DXF Inspection", ok, detail)


def test_3_multimodal_intake_pipeline() -> None:
    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "intake" / "intake_pipeline.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    report_md = SMOKE_PROJ / "01_analysis" / "intake_report.md"
    plan_json = SMOKE_PROJ / "01_analysis" / "plan_data.json"
    ok = res.returncode == 0 and report_md.exists() and plan_json.exists()
    detail = ""
    if ok:
        pdata = json.loads(plan_json.read_text(encoding="utf-8"))
        ok = pdata.get("project") == SMOKE_PROJ.name and isinstance(pdata.get("notes"), list)
        detail = (
            f"rc=0, notes={len(pdata.get('notes', []))}, images={len(pdata.get('images', []))}, "
            f"cad={len(pdata.get('cad_files', []))}, report_bytes={report_md.stat().st_size}"
        )
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("3. Multimodal intake_pipeline.py", ok, detail)


def test_4_gemini_client_config_sanity() -> None:
    from engines.intake import gemini_client as gc

    cfg = gc.get_config()
    raw_key = gc.load_env_key("GEMINI_API_KEY")
    cfg_str = json.dumps(cfg)
    redacted_sample = gc._redact_secrets("https://example.invalid/v1?key=SUPER_SECRET_TEST_KEY&alt=json")
    key_leaked = bool(raw_key) and (raw_key in cfg_str)

    ok = (
        isinstance(cfg, dict)
        and cfg.get("model") == "gemini-2.5-flash"
        and cfg.get("endpoint_mode") in {"vertex", "aistudio"}
        and "***" in str(cfg.get("endpoint_template", ""))
        and "SUPER_SECRET_TEST_KEY" not in redacted_sample
        and not key_leaked
    )
    detail = (
        f"configured={cfg.get('configured')}, mode={cfg.get('endpoint_mode')}, "
        f"model={cfg.get('model')}, secret_redaction_ok={'SUPER_SECRET_TEST_KEY' not in redacted_sample}"
    )
    record("4. gemini_client.py Configuration Sanity (Secret-Safe)", ok, detail)


def test_5_native_17_tool_mcp_server() -> None:
    import engines.bridges.arch_office_mcp as m

    tools = []
    tm = getattr(m.mcp, "_tool_manager", None)
    if tm is not None and hasattr(tm, "_tools"):
        tools = sorted(tm._tools.keys())
    elif hasattr(m.mcp, "list_tools"):
        import asyncio
        listed = asyncio.run(m.mcp.list_tools())
        tools = sorted(t.name for t in listed)

    expected_tools = {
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

    # Exercise core offline MCP tool functions directly
    vault_rows = json.loads(m.search_design_vault("Japandi", 3))
    ph_rows = json.loads(m.search_assets_and_polyhaven("oak", "textures", 3))

    db_names = [
        "materials_specs", "paints_colors", "ergonomics_rules", "lighting_electrical",
        "codes_egypt_fire", "shop_details_index", "boq_prices_local", "clash_rules", "suppliers_catalog",
    ]
    dbs_ok = all(not m.query_engineering_db(db).startswith("Unknown database") for db in db_names)

    # Web references tool empty-query / schema check (no external network required)
    web_empty = json.loads(m.fetch_web_references("", 2))
    web_ok = isinstance(web_empty, list) and callable(m.fetch_web_references)

    # Undo backup + AutoLISP + Blender camera script generation
    backup_msg = m.backup_project_file(SMOKE_PROJ.name, "02_concept/layout_sample.json")
    lisp_msg = m.generate_autocad_layers_lisp(SMOKE_PROJ.name)
    cam_msg = m.generate_blender_arch_camera_script(SMOKE_PROJ.name, 1.55, 28.0)

    lisp_file = SMOKE_PROJ / "05_working_drawings" / "setup_arch_office_layers.lsp"
    cam_file = SMOKE_PROJ / "03_3d_bim" / "setup_arch_camera.py"

    # Clean up smoke test backup created above so _backups doesn't accumulate forever
    bdir = SMOKE_PROJ / "_backups"
    if bdir.exists():
        for bf in sorted(bdir.glob("layout_sample_*.json"))[:-1]:
            bf.unlink(missing_ok=True)

    ok = (
        len(tools) == 17
        and set(tools) == expected_tools
        and len(vault_rows) >= 1
        and len(ph_rows) >= 1
        and dbs_ok
        and web_ok
        and backup_msg.startswith("OK:")
        and lisp_msg.startswith("OK:") and lisp_file.exists()
        and cam_msg.startswith("OK:") and cam_file.exists()
    )
    detail = (
        f"tools={len(tools)}/17, vault_hits={len(vault_rows)}, polyhaven_hits={len(ph_rows)}, "
        f"9_dbs_ok={dbs_ok}, backup+lisp+blender_ok={backup_msg.startswith('OK:') and lisp_file.exists() and cam_file.exists()}"
    )
    record("5. Native 17-Tool arch_office_mcp.py (Vault + Poly Haven + 9 DBs + Scripts + Book + 3D Web)", ok, detail)


def test_6_55_item_boq_and_technical_specs() -> None:
    from openpyxl import load_workbook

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

    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "boq_engine" / "boq_generator.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    xlsx = SMOKE_PROJ / "06_boq_delivery" / f"BOQ_{SMOKE_PROJ.name}.xlsx"
    specs_md = SMOKE_PROJ / "06_boq_delivery" / "technical_specs.md"
    summary_json = SMOKE_PROJ / "06_boq_delivery" / "boq_summary.json"

    ok = (
        headers == expected_headers
        and len(rows) == 55
        and len(codes) == 55
        and res.returncode == 0
        and xlsx.exists()
        and specs_md.exists()
        and summary_json.exists()
    )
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

        phase_c_codes = {"WP-01", "ALU-01", "CRP-01", "FLR-SK", "HVAC-01"}
        missing = sorted(phase_c_codes - det_codes)
        specs_len = len(specs_md.read_text(encoding="utf-8"))
        ok = (
            sheets == ["Summary", "Detailed BOQ", "Room Schedule"]
            and not missing
            and det_formulas >= 25
            and sum_formulas >= 5
            and room_formulas >= 10
            and specs_len > 200
        )
        detail = (
            f"csv_items={len(rows)}, sheets={len(sheets)}, "
            f"formulas(Sum={sum_formulas}, Det={det_formulas}, Rooms={room_formulas}), specs={specs_len} chars"
        )
    else:
        detail = (res.stdout + " " + res.stderr).strip() or f"csv_items={len(rows)}"
    record("6. 55-Item Live-Formula Excel BOQ & Technical Specs", ok, detail)


def test_7_render_prompt_pack_and_critique() -> None:
    r1 = subprocess.run(
        [
            sys.executable,
            str(ROOT / "engines" / "render_router" / "render_router.py"),
            "prompt-pack",
            str(SMOKE_PROJ),
            "--style",
            "Warm Minimalism",
        ],
        capture_output=True, text=True,
    )
    pack_path = SMOKE_PROJ / "04_renders" / "render_prompt_pack.json"

    # Pick first non-critique render image for critique test
    rdir = SMOKE_PROJ / "04_renders"
    sample_img = next(
        (
            p for p in sorted(rdir.iterdir())
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"} and not p.name.startswith("critique_")
        ),
        None,
    )
    ok = False
    detail = ""
    if r1.returncode == 0 and pack_path.exists() and sample_img is not None:
        pack = json.loads(pack_path.read_text(encoding="utf-8"))
        # Run critique in deterministic offline-safe mode (empty GEMINI_API_KEY in subprocess env avoids network delay)
        sub_env = os.environ.copy()
        sub_env["GEMINI_API_KEY"] = ""
        r2 = subprocess.run(
            [sys.executable, str(ROOT / "engines" / "render_router" / "render_router.py"), "critique", str(sample_img)],
            capture_output=True, text=True, env=sub_env,
        )
        critique_path = sample_img.with_name(f"critique_{sample_img.stem}.json")
        if r2.returncode == 0 and critique_path.exists():
            crit = json.loads(critique_path.read_text(encoding="utf-8"))
            has_prompts = all(k in pack for k in ("concept_prompt", "cad_controlnet_prompt", "video_motion_prompt"))
            has_crit = ("checks" in crit) or ("verdict" in crit)
            ok = has_prompts and has_crit
            mode_info = crit.get("verdict") or crit.get("mode", "ok")
            detail = f"prompt_pack=ready, critique={critique_path.name} ({mode_info})"
        else:
            detail = f"critique failed: {(r2.stdout + ' ' + r2.stderr).strip()}"
    else:
        detail = f"prompt_pack_rc={r1.returncode}, sample_img={sample_img}"
    record("7. Render Prompt Pack & Vision/Offline QA Critique", ok, detail)


def test_8_ffmpeg_1080p_walkthrough_video() -> None:
    from engines.render_router.render_router import find_ffmpeg

    ffmpeg_exe = find_ffmpeg()
    out_mp4 = SMOKE_PROJ / "06_boq_delivery" / f"Walkthrough_{SMOKE_PROJ.name}.mp4"
    if out_mp4.exists():
        out_mp4.unlink()

    res = subprocess.run(
        [
            sys.executable,
            str(ROOT / "engines" / "render_router" / "render_router.py"),
            "video",
            str(SMOKE_PROJ / "04_renders"),
            str(out_mp4),
            "--sec",
            "2",
        ],
        capture_output=True, text=True,
    )
    size_bytes = out_mp4.stat().st_size if out_mp4.exists() else 0
    ok = bool(ffmpeg_exe) and res.returncode == 0 and out_mp4.exists() and size_bytes > 10_000
    detail = f"ffmpeg={'found' if ffmpeg_exe else 'MISSING'}, rc={res.returncode}, mp4_size={size_bytes // 1024} KB"
    if not ok:
        detail += f" ({(res.stdout + ' ' + res.stderr).strip()[:160]})"
    record("8. FFmpeg 1080p Walkthrough Video Engine", ok, detail)


def test_9_client_presentation_pptx_html_and_templates() -> None:
    from pptx import Presentation

    res = subprocess.run(
        [sys.executable, str(ROOT / "engines" / "presentation_engine" / "build_presentation.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )
    pptx_path = SMOKE_PROJ / "06_boq_delivery" / f"Client_Presentation_{SMOKE_PROJ.name}.pptx"
    html_path = SMOKE_PROJ / "06_boq_delivery" / f"Client_Presentation_{SMOKE_PROJ.name}.html"
    q_tpl = ROOT / "templates" / "contracts" / "client_questionnaire_ar.md"
    c_tpl = ROOT / "templates" / "contracts" / "design_supervision_contract_ar.md"

    ok = False
    detail = ""
    if res.returncode == 0 and pptx_path.exists() and html_path.exists():
        prs = Presentation(str(pptx_path))
        html_txt = html_path.read_text(encoding="utf-8")
        tpl_ok = q_tpl.exists() and c_tpl.exists()
        ok = (
            len(prs.slides) >= 4
            and 'dir="rtl"' in html_txt
            and 'lang="ar"' in html_txt
            and tpl_ok
        )
        detail = f"pptx_slides={len(prs.slides)}, html_bytes={len(html_txt)}, arabic_templates={tpl_ok}"
    else:
        detail = (res.stdout + " " + res.stderr).strip()
    record("9. Client Presentation (PPTX + RTL HTML/PDF & Arabic Templates)", ok, detail)


def test_10_supervisor_hub_http_and_redline_endpoint() -> None:
    from PIL import Image
    from engines.intake.supervisor_hub import SupervisorHubHandler

    server = ThreadingHTTPServer(("127.0.0.1", 0), SupervisorHubHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    created_redline: Path | None = None
    try:
        base = f"http://127.0.0.1:{port}"

        def _get(path: str) -> tuple[int, bytes]:
            with urllib.request.urlopen(base + path, timeout=10) as resp:
                return resp.status, resp.read()

        s_root, b_root = _get("/")
        s_proj, b_proj = _get("/api/projects")
        s_stat, b_stat = _get(f"/api/project-status?project={SMOKE_PROJ.name}")
        s_deliv, b_deliv = _get(f"/api/deliverables?project={SMOKE_PROJ.name}")
        s_vault, b_vault = _get("/api/vault-search?q=Japandi")

        # Build minimal valid PNG in-memory for POST /api/save-redline
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), "#FF2D2D").save(buf, format="PNG")
        b64_png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

        payload = json.dumps({
            "project": SMOKE_PROJ.name,
            "image_data": b64_png,
            "comment": "E2E automated redline endpoint check",
            "source_image": "layout_sample_preview.png",
        }).encode("utf-8")
        req = urllib.request.Request(
            base + "/api/save-redline",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            s_red = resp.status
            red_res = json.loads(resp.read().decode("utf-8"))

        if red_res.get("filename"):
            created_redline = SMOKE_PROJ / "00_inbox" / red_res["filename"]

        proj_list = json.loads(b_proj.decode("utf-8"))
        deliv_data = json.loads(b_deliv.decode("utf-8"))
        vault_data = json.loads(b_vault.decode("utf-8"))

        ok = (
            s_root == 200 and b"ARCH-OFFICE-OS" in b_root
            and s_proj == 200 and SMOKE_PROJ.name in proj_list
            and s_stat == 200
            and s_deliv == 200 and int(deliv_data.get("count", 0)) >= 3
            and s_vault == 200 and len(vault_data.get("designs", [])) >= 1
            and s_red == 200 and red_res.get("status") == "ok"
            and created_redline is not None and created_redline.exists()
        )
        detail = (
            f"port={port}, routes=5/5 OK, deliverables={deliv_data.get('count')}, "
            f"redline_saved={red_res.get('filename')}"
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        if created_redline is not None and created_redline.exists():
            created_redline.unlink(missing_ok=True)

    record("10. Supervisor Hub v2 HTTP Health & Redline Endpoint", ok, detail)


def test_11_telegram_site_bot_syntax_and_graceful_config() -> None:
    bot_path = ROOT / "engines" / "intake" / "telegram_site_bot.py"
    py_compile.compile(str(bot_path), doraise=True)

    from engines.intake import telegram_site_bot as tb

    slug_ok = (
        tb.sanitize_project_slug("mokattam_150m") == "mokattam_150m"
        and tb.sanitize_project_slug("../escape") == ""
    )
    auth_ids = tb.parse_allowed_user_ids("123456, 789012")
    auth_ok = tb.is_user_authorized(123456, auth_ids) and not tb.is_user_authorized(999999, auth_ids)

    sub_env = os.environ.copy()
    sub_env["TELEGRAM_BOT_TOKEN"] = ""
    res = subprocess.run(
        [sys.executable, str(bot_path)],
        capture_output=True, text=True, env=sub_env, timeout=15,
    )
    graceful_ok = res.returncode == 0 and "Not Configured" in res.stdout and "@BotFather" in res.stdout

    ok = slug_ok and auth_ok and graceful_ok
    detail = f"py_compile=OK, slug_security={slug_ok}, user_acl={auth_ok}, graceful_unconfigured_exit={graceful_ok}"
    record("11. Telegram Site Bot Syntax, Security ACL & Graceful Config", ok, detail)


def test_12_final_hard_qa_gate_and_dxf_audit() -> None:
    import ezdxf
    from gates.qa_check import check_dxf_files

    # 12A: Full QA Gate CLI on _smoke_test (must PASS)
    r_pass = subprocess.run(
        [sys.executable, str(ROOT / "gates" / "qa_check.py"), str(SMOKE_PROJ)],
        capture_output=True, text=True,
    )

    # 12B: Synthetic DXF QA edge cases inside isolated temp directory
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "00_inbox").mkdir()
        (p / "05_working_drawings").mkdir()

        # Case 1: Non-meter $INSUNITS=4 (mm) -> MUST FAIL
        d1 = ezdxf.new("R2018")
        d1.header["$INSUNITS"] = 4
        d1.modelspace().add_lwpolyline([(0, 0), (4, 0), (4, 4), (0, 4)], close=True, dxfattribs={"layer": "A-WALL"})
        d1.saveas(str(p / "05_working_drawings" / "bad_units.dxf"))
        e1, _ = check_dxf_files(p)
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
        e3, _ = check_dxf_files(p)

    ok = (
        r_pass.returncode == 0
        and "QA GATE: PASS" in r_pass.stdout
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
    record("12. Final Hard qa_check.py (9 DBs + Live Excel + DXF Audit)", ok, detail)


def test_13_brain_completeness_and_book_factory() -> None:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz  # type: ignore[no-redef]

    from gates.qa_check import check_brain_completeness
    import engines.bridges.arch_office_mcp as mcp_mod

    # 13A: Run CLI qa_check.py --check-brain + direct brain completeness audit
    r_brain = subprocess.run(
        [sys.executable, str(ROOT / "gates" / "qa_check.py"), str(TEMPLATE_PROJ), "--check-brain"],
        capture_output=True, text=True,
    )
    brain_errs, brain_stats = check_brain_completeness()

    # 13B: Test lightweight Vision-capable book_to_skill.py + MCP ingest_book_to_skill
    # using a synthetic 3-page architectural PDF (2 text pages + 1 low-text diagram page)
    # and clean up the temporary generated skill directory afterwards so .agent/skills/ stays spotless.
    temp_skill_dir = ROOT / ".agent" / "skills" / "book-e2e-tmp-arch-guide"
    book_ok = False
    book_detail = ""
    try:
        with tempfile.TemporaryDirectory(prefix="arch_e2e_book_") as tmp:
            pdf_path = Path(tmp) / "e2e_tmp_arch_guide.pdf"
            doc = fitz.open()

            p1 = doc.new_page()
            p1.insert_text(
                (50, 72),
                "# Chapter 1: Corridor & Stair Ergonomics\n\n"
                "Residential corridors must maintain a minimum clear width of 100 cm and ideal width of 120 cm.\n"
                "Public corridors require at least 150 cm clear width per Egyptian Building Law 119/2008.\n"
                "Stair geometry follows Blondel's formula 2R + T = 60 to 64 cm (R <= 17 cm, T >= 28 cm).\n",
                fontsize=11,
            )

            p2 = doc.new_page()
            p2.insert_text(
                (50, 72),
                "## Chapter 2: Lighting & Bathroom Waterproofing\n\n"
                "Living rooms target 150-300 lux at 2700K-3000K with CRI >= 90 for warm material rendering.\n"
                "Wet zones require 2-coat cementitious waterproofing upturned 20 cm on perimeter walls and 180 cm in showers.\n"
                "All bathroom fixtures near wet zones must meet IP44 minimum and IP65 inside shower enclosures.\n",
                fontsize=11,
            )

            # Page 3 simulates a scanned/diagram-only architectural plate (< 80 chars -> must be flagged & reported)
            p3 = doc.new_page()
            p3.insert_text((50, 72), "Fig 3.1", fontsize=11)

            doc.save(str(pdf_path))
            doc.close()

            mcp_out = mcp_mod.ingest_book_to_skill(str(pdf_path), vision_pages=0)

            skill_md = temp_skill_dir / "SKILL.md"
            ref_dir = temp_skill_dir / "references"
            report_md = temp_skill_dir / "verification_report.md"

            if skill_md.exists() and ref_dir.exists() and report_md.exists():
                skill_lines = skill_md.read_text(encoding="utf-8").splitlines()
                ref_files = sorted(ref_dir.glob("*.md"))
                report_txt = report_md.read_text(encoding="utf-8")
                book_ok = (
                    "OK: Created" in mcp_out
                    and len(skill_lines) < 150
                    and any("name: book-e2e-tmp-arch-guide" in ln for ln in skill_lines)
                    and len(ref_files) >= 1
                    and all(rf.stat().st_size > 20 for rf in ref_files)
                    and "| 3 |" in report_txt
                    and "Flagged Scanned/Diagram Pages (< 80 chars):** 1" in report_txt
                )
                book_detail = (
                    f"skill_lines={len(skill_lines)} (<150), refs={len(ref_files)}, "
                    f"scanned_page_flagged={'| 3 |' in report_txt}"
                )
            else:
                book_detail = f"missing outputs ({mcp_out[:140]})"
    finally:
        if temp_skill_dir.exists():
            shutil.rmtree(temp_skill_dir, ignore_errors=True)

    cleaned_ok = not temp_skill_dir.exists()
    ok = (
        r_brain.returncode == 0
        and "QA GATE: PASS" in r_brain.stdout
        and len(brain_errs) == 0
        and book_ok
        and cleaned_ok
    )
    detail = (
        f"ergo={brain_stats['ergonomics_rules']}, mat={brain_stats['materials_specs']}, "
        f"paints={brain_stats['paints_colors']}, boq={brain_stats['boq_items']}, "
        f"styles={brain_stats['style_playbooks']}, vault={brain_stats['vault_design_cards']}, "
        f"cad={brain_stats['local_cad_blocks']}, details={brain_stats['local_shop_details']}, "
        f"ph={brain_stats['polyhaven_total']}, mcp={brain_stats['mcp_tools']}/17; "
        f"book_factory=({book_detail}, cleanup={cleaned_ok})"
    )
    record("13. Brain Completeness Audit (--check-brain) & Vision Book-to-Skill Factory", ok, detail)


def test_14_multifloor_and_interactive_3d_villa_web_builder() -> None:
    import re
    import ezdxf
    from openpyxl import load_workbook
    from engines.bridges.floorplan_generator import generate_floorplan
    from engines.boq_engine.boq_generator import generate_boq
    from engines.viz_3d.villa_3d_web_builder import build_3d_villa_website
    from engines.intake.supervisor_hub import collect_deliverables
    import engines.bridges.arch_office_mcp as mcp_mod

    builder_py = ROOT / "engines" / "viz_3d" / "villa_3d_web_builder.py"
    py_compile.compile(str(builder_py), doraise=True)

    # Test multi-floor CAD + preliminary structural BOQ + Three.js 3D showcase inside isolated temp project
    with tempfile.TemporaryDirectory(prefix="arch_e2e_villa_") as tmp:
        vdir = Path(tmp) / "e2e_villa_test"
        for sub in (
            "00_inbox", "01_analysis", "02_concept", "03_3d_bim",
            "04_renders", "05_working_drawings", "06_boq_delivery", "_backups",
        ):
            (vdir / sub).mkdir(parents=True, exist_ok=True)

        villa_layout = {
            "project_title": "E2E Multi-Floor Villa Test",
            "style": "Contemporary Warm Minimalism",
            "scale_label": "1:100",
            "exterior_wall_m": 0.25,
            "interior_wall_m": 0.12,
            "site_plot": {
                "x": 0.0, "y": 0.0, "w": 18.0, "h": 14.0,
                "garden_zones": [{"name": "Front Lawn", "x": 0.4, "y": 0.4, "w": 12.0, "h": 1.8}],
                "pool": {"x": 13.5, "y": 3.0, "w": 3.5, "h": 7.0},
            },
            "structural_grid": {
                "x_axes": [2.0, 7.0, 12.0],
                "y_axes": [2.5, 7.0, 11.5],
                "column_size_m": 0.35,
            },
            "floors": [
                {
                    "floor_id": "ground",
                    "label": "Ground Floor",
                    "elevation_m": 0.0,
                    "height_m": 3.2,
                    "rooms": [
                        {"name": "Reception & Dining", "x": 2.0, "y": 7.0, "w": 10.0, "h": 4.5,
                         "doors": [{"wall": "S", "offset_m": 4.0, "width_m": 1.4}],
                         "windows": [{"wall": "N", "offset_m": 1.5, "width_m": 4.0}]},
                        {"name": "Living Room", "x": 2.0, "y": 2.5, "w": 5.0, "h": 4.5,
                         "doors": [{"wall": "E", "offset_m": 1.5, "width_m": 1.1}],
                         "windows": [{"wall": "S", "offset_m": 1.2, "width_m": 2.2}]},
                        {"name": "Kitchen", "x": 7.0, "y": 2.5, "w": 5.0, "h": 4.5, "wet_area": True,
                         "doors": [{"wall": "N", "offset_m": 0.8, "width_m": 0.9}],
                         "windows": [{"wall": "E", "offset_m": 1.2, "width_m": 1.8}]},
                    ],
                },
                {
                    "floor_id": "first",
                    "label": "First Floor",
                    "elevation_m": 3.2,
                    "height_m": 3.0,
                    "rooms": [
                        {"name": "Master Bedroom", "x": 2.0, "y": 7.0, "w": 6.0, "h": 4.5,
                         "doors": [{"wall": "S", "offset_m": 4.2, "width_m": 0.9}],
                         "windows": [{"wall": "N", "offset_m": 1.5, "width_m": 2.8}]},
                        {"name": "Master Bathroom", "x": 8.0, "y": 7.0, "w": 4.0, "h": 4.5, "wet_area": True,
                         "doors": [{"wall": "W", "offset_m": 1.6, "width_m": 0.85}],
                         "windows": [{"wall": "N", "offset_m": 1.2, "width_m": 1.0}]},
                        {"name": "Staircase Hall", "x": 2.0, "y": 2.5, "w": 4.0, "h": 4.5,
                         "doors": [{"wall": "E", "offset_m": 1.5, "width_m": 1.2}],
                         "windows": []},
                        {"name": "Roof Terrace Balcony", "x": 6.0, "y": 2.5, "w": 6.0, "h": 4.5, "is_outdoor": True,
                         "doors": [], "windows": []},
                    ],
                },
            ],
        }
        layout_path = vdir / "02_concept" / "layout.json"
        layout_path.write_text(json.dumps(villa_layout, ensure_ascii=False, indent=2), encoding="utf-8")

        rooms_spec = {
            "project_title": "E2E Multi-Floor Villa Test",
            "style": "Contemporary Warm Minimalism",
            "structure_rough_estimate": True,
            "exterior_facade_area_m2": 180.0,
            "floors": [
                {
                    "floor_id": "ground",
                    "label": "Ground Floor",
                    "height_m": 3.2,
                    "rooms": [
                        {"name": "Reception & Dining", "length_m": 10.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 8.0, "elec_points": 20, "wet_area": False},
                        {"name": "Living Room", "length_m": 5.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 4.0, "elec_points": 12, "wet_area": False},
                        {"name": "Kitchen", "length_m": 5.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-02", "doors_count": 1, "windows_area_m2": 3.2, "elec_points": 14, "wet_area": True},
                    ],
                },
                {
                    "floor_id": "first",
                    "label": "First Floor",
                    "height_m": 3.0,
                    "rooms": [
                        {"name": "Master Bedroom", "length_m": 6.0, "width_m": 4.5, "floor_code": "FLR-02", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 5.0, "elec_points": 12, "wet_area": False},
                        {"name": "Master Bathroom", "length_m": 4.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-02", "doors_count": 1, "windows_area_m2": 1.2, "elec_points": 6, "wet_area": True},
                        {"name": "Staircase Hall", "length_m": 4.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-01", "doors_count": 1, "windows_area_m2": 0.0, "elec_points": 6, "wet_area": False},
                        {"name": "Roof Terrace Balcony", "length_m": 6.0, "width_m": 4.5, "floor_code": "FLR-01", "ceiling_code": "GYP-01", "doors_count": 0, "windows_area_m2": 0.0, "elec_points": 4, "wet_area": False, "is_outdoor": True},
                    ],
                },
            ],
        }
        (vdir / "06_boq_delivery" / "rooms_spec.json").write_text(json.dumps(rooms_spec, ensure_ascii=False, indent=2), encoding="utf-8")

        # 14A: Multi-floor DXF generation + S-COLS + disclaimer check
        fp_res = generate_floorplan(villa_layout, vdir / "05_working_drawings" / f"{vdir.name}.dxf")
        gf_dxf = vdir / "05_working_drawings" / f"{vdir.name}_ground.dxf"
        ff_dxf = vdir / "05_working_drawings" / f"{vdir.name}_first.dxf"
        gf_png = vdir / "05_working_drawings" / f"{vdir.name}_ground_preview.png"
        ff_png = vdir / "05_working_drawings" / f"{vdir.name}_first_preview.png"

        dxf_ok = bool(fp_res.get("multi_floor")) and gf_dxf.exists() and ff_dxf.exists() and gf_png.exists() and ff_png.exists()
        if dxf_ok:
            gdoc = ezdxf.readfile(str(gf_dxf))
            glayers = {e.dxf.layer for e in gdoc.modelspace()}
            dxf_ok = (
                gdoc.dxfversion == "AC1032"
                and gdoc.header.get("$INSUNITS") == 6
                and "S-COLS" in glayers
                and "A-WALL" in glayers
            )

        # 14B: Multi-floor BOQ with rough structure & exterior facade preliminary lines + live Excel formulas
        boq_xlsx = generate_boq(vdir)
        wb = load_workbook(boq_xlsx, data_only=False)
        ws_det = wb["Detailed BOQ"]
        det_codes = {row[0] for row in ws_det.iter_rows(min_row=5, values_only=True) if row[0]}
        boq_summary = json.loads((vdir / "06_boq_delivery" / "boq_summary.json").read_text(encoding="utf-8"))
        boq_ok = (
            "STR-EST-01" in det_codes
            and "FAC-EST-01" in det_codes
            and "PRELIMINARY ESTIMATE ONLY" in boq_summary.get("structural_disclaimer", "")
        )

        # 14C: Interactive 3D Villa Website Builder (HTML + Three.js r164 + Jotun swatches + GLTFExporter + JS syntax check)
        web_res = build_3d_villa_website(vdir, layout_path)
        tour_html = Path(web_res["tour_html"])
        deploy_index = Path(web_res["deploy_index"])
        html_txt = tour_html.read_text(encoding="utf-8")
        deploy_txt = deploy_index.read_text(encoding="utf-8")

        scripts = re.findall(r'<script(?:\s+type="module")?>(.*?)</script>', html_txt, flags=re.S)
        js_syntax_ok = len(scripts) == 2
        node_exe = shutil.which("node")
        if js_syntax_ok and node_exe:
            for idx, sc in enumerate(scripts):
                ext = ".mjs" if idx == 1 else ".js"
                sc_file = Path(tmp) / f"check_{idx}{ext}"
                sc_file.write_text(sc, encoding="utf-8")
                nr = subprocess.run([node_exe, "--check", str(sc_file)], capture_output=True, text=True)
                if nr.returncode != 0:
                    js_syntax_ok = False
                    break

        # 14D: Verify Supervisor Hub deliverables prioritization & highlighted Arabic button
        delivs = collect_deliverables(vdir)
        hub_html_txt = (ROOT / "engines" / "intake" / "hub_ui.html").read_text(encoding="utf-8")
        hub_3d_ok = (
            bool(delivs)
            and delivs[0]["name"] == tour_html.name
            and bool(delivs[0].get("is_3d_tour"))
            and "🌐 فتح الفيلا 3D التفاعلية" in hub_html_txt
        )

        # 14E: Exercise MCP tool #17 on single-floor SMOKE_PROJ (verifies backwards compatibility too!)
        mcp_out = mcp_mod.build_3d_villa_website(SMOKE_PROJ.name)
        smoke_tour = SMOKE_PROJ / "06_boq_delivery" / f"Villa_3D_Tour_{SMOKE_PROJ.name}.html"

        web_ok = (
            tour_html.exists()
            and deploy_index.exists()
            and html_txt == deploy_txt
            and "<!DOCTYPE html>" in html_txt
            and 'dir="rtl"' in html_txt
            and "three@0.164.1" in html_txt
            and "OrbitControls" in html_txt
            and "GLTFExporter" in html_txt
            and "window.__VILLA_DATA__" in html_txt
            and "window.__PAINTS_DATA__" in html_txt
            and '"brand": "Jotun"' in html_txt
            and "offlineBanner" in html_txt
            and "PRELIMINARY ESTIMATE ONLY" in html_txt
            and js_syntax_ok
            and "OK: Interactive 3D Villa Showcase" in mcp_out
            and smoke_tour.exists()
        )

    ok = dxf_ok and boq_ok and web_ok and hub_3d_ok
    detail = (
        f"multifloor_dxf={dxf_ok}, prelim_boq={boq_ok}, 3d_html_kb={web_res['html_bytes'] // 1024}, "
        f"jotun_swatches={web_res['paints_embedded']}, js_syntax_ok={js_syntax_ok}, "
        f"hub_3d_top={hub_3d_ok}, mcp17_smoke_ok={smoke_tour.exists()}"
    )
    record("14. Multi-Floor Villa CAD/BOQ & Interactive Three.js 3D Web Showcase", ok, detail)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    print("====================================================================")
    print("  ARCH-OFFICE-OS v2.2.0 — 14-SUBSYSTEM MASTER E2E STRESS TEST")
    print("====================================================================")
    _ensure_smoke_project()

    tests = [
        test_1_floorplan_dxf_png_and_title_block,
        test_2_format_bridge_dxf_inspection,
        test_3_multimodal_intake_pipeline,
        test_4_gemini_client_config_sanity,
        test_5_native_17_tool_mcp_server,
        test_6_55_item_boq_and_technical_specs,
        test_7_render_prompt_pack_and_critique,
        test_8_ffmpeg_1080p_walkthrough_video,
        test_9_client_presentation_pptx_html_and_templates,
        test_10_supervisor_hub_http_and_redline_endpoint,
        test_11_telegram_site_bot_syntax_and_graceful_config,
        test_12_final_hard_qa_gate_and_dxf_audit,
        test_13_brain_completeness_and_book_factory,
        test_14_multifloor_and_interactive_3d_villa_web_builder,
    ]
    for fn in tests:
        try:
            fn()
        except Exception as exc:
            record(fn.__name__, False, f"Unhandled exception: {exc}")

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print("====================================================================")
    print(f"  SUMMARY: {passed}/{total} SUBSYSTEMS PASSED")
    print("====================================================================")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
