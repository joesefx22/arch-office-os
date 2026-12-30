"""
ARCH-OFFICE-OS Native MCP Server (12 Tools — Works 100% Standalone Without Desktop CAD Apps)
"""
import csv
import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parent.parent.parent
DB_DIR = ROOT / "vault" / "databases"
VAULT_DB = ROOT / "vault" / "design_vault.db"
ASSETS_JSON = ROOT / "vault" / "assets_index.json"
PROJECTS_DIR = ROOT / "projects"

mcp = FastMCP("arch-office-os")

def _run_py(script_rel: str, args: list) -> str:
    script = ROOT / script_rel
    res = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)
    return (res.stdout + "\n" + res.stderr).strip()

@mcp.tool()
def search_design_vault(query: str, limit: int = 6) -> str:
    """Search the local World Designs Vault (SQLite FTS5) by style, space, material, or lighting."""
    if not VAULT_DB.exists():
        return "design_vault.db not found."
    conn = sqlite3.connect(VAULT_DB)
    conn.row_factory = sqlite3.Row
    if not query.strip():
        rows = conn.execute("SELECT * FROM designs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    else:
        fts_q = " OR ".join(f'"{w}"*' for w in query.split() if w.strip())
        rows = conn.execute("SELECT d.* FROM designs d JOIN designs_fts f ON d.id = f.design_id WHERE designs_fts MATCH ? LIMIT ?", (fts_q, limit)).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2)

@mcp.tool()
def search_assets_and_polyhaven(query: str, asset_type: str = "all", limit: int = 10) -> str:
    """Search Poly Haven textures/hdris/models and local CAD blocks/Revit families/shop details."""
    if not ASSETS_JSON.exists():
        return "assets_index.json not found."
    data = json.loads(ASSETS_JSON.read_text(encoding="utf-8"))
    ql = query.lower().strip()
    matches = []
    ph = data.get("polyhaven", {})
    for t in (ph.keys() if asset_type == "all" else [asset_type]):
        for item in ph.get(t, []):
            hay = f"{item.get('name','')} {' '.join(item.get('tags',[]))} {' '.join(item.get('categories',[]))}".lower()
            if not ql or ql in hay:
                matches.append({"source": f"polyhaven:{t}", "id": item["id"], "name": item["name"], "url": item["url"]})
                if len(matches) >= limit:
                    return json.dumps(matches, ensure_ascii=False, indent=2)
    for key in ("local_cad_blocks", "local_revit_families", "local_shop_details"):
        for item in data.get(key, []):
            hay = f"{item.get('name','')} {item.get('category','')}".lower()
            if not ql or ql in hay:
                matches.append({"source": key, **item})
                if len(matches) >= limit:
                    return json.dumps(matches, ensure_ascii=False, indent=2)
    return json.dumps(matches, ensure_ascii=False, indent=2)

@mcp.tool()
def query_engineering_db(database: str, keyword: str = "") -> str:
    """Read one of the 9 engineering databases (materials_specs, paints_colors, ergonomics_rules, lighting_electrical, codes_egypt_fire, shop_details_index, boq_prices_local, clash_rules, suppliers_catalog)."""
    jp, cp = DB_DIR / f"{database}.json", DB_DIR / f"{database}.csv"
    if jp.exists():
        return jp.read_text(encoding="utf-8")
    if cp.exists():
        with cp.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if keyword.strip():
            kw = keyword.lower()
            rows = [r for r in rows if kw in json.dumps(r, ensure_ascii=False).lower()]
        return json.dumps(rows, ensure_ascii=False, indent=2)
    return f"Unknown database '{database}'."

@mcp.tool()
def backup_project_file(project_name: str, relative_file: str) -> str:
    """Mandatory Undo Safety: copy a project file into _backups/ with timestamp before editing."""
    pdir = PROJECTS_DIR / project_name
    src = (pdir / relative_file).resolve()
    if not src.exists():
        return f"ERROR: File not found: {src}"
    bdir = pdir / "_backups"
    bdir.mkdir(parents=True, exist_ok=True)
    dst = bdir / f"{src.stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{src.suffix}"
    shutil.copy2(src, dst)
    return f"OK: Backup saved to {dst.relative_to(ROOT)}"

@mcp.tool()
def run_project_intake(project_name: str) -> str:
    """Run multimodal intake pipeline on projects/<project_name>/00_inbox/."""
    return _run_py("engines/intake/intake_pipeline.py", [str(PROJECTS_DIR / project_name)])

@mcp.tool()
def run_qa_gate(project_name: str) -> str:
    """Run mandatory QA Hard Gate checker (DBs, structure, live Excel formulas)."""
    return _run_py("gates/qa_check.py", [str(PROJECTS_DIR / project_name)])

@mcp.tool()
def generate_project_boq(project_name: str) -> str:
    """Generate a styled multi-sheet Excel BOQ with live formulas + technical_specs.md."""
    return _run_py("engines/boq_engine/boq_generator.py", [str(PROJECTS_DIR / project_name)])

@mcp.tool()
def build_client_presentation(project_name: str) -> str:
    """Build PowerPoint (.pptx) and print-ready RTL Arabic HTML/PDF presentation for client delivery."""
    return _run_py("engines/presentation_engine/build_presentation.py", [str(PROJECTS_DIR / project_name)])

@mcp.tool()
def build_render_prompt_pack(project_name: str, style: str, space: str, materials: str, lighting: str) -> str:
    """Generate ComfyUI ControlNet, Colab, and AI Video prompt pack in 04_renders/render_prompt_pack.json."""
    return _run_py("engines/render_router/render_router.py", ["prompt-pack", str(PROJECTS_DIR / project_name), "--style", style, "--space", space, "--materials", materials, "--lighting", lighting])

@mcp.tool()
def build_walkthrough_video(project_name: str, sec_per_img: int = 4) -> str:
    """Stitch all renders in 04_renders/ into a 1080p MP4 showcase video using local FFmpeg."""
    pdir = PROJECTS_DIR / project_name
    return _run_py("engines/render_router/render_router.py", ["video", str(pdir / "04_renders"), str(pdir / "06_boq_delivery" / f"Walkthrough_{project_name}.mp4"), "--sec", str(sec_per_img)])

@mcp.tool()
def generate_autocad_layers_lisp(project_name: str) -> str:
    """Generate AutoLISP (.lsp) script creating all 12 standard architectural CAD layers."""
    out_dir = PROJECTS_DIR / project_name / "05_working_drawings"
    out_dir.mkdir(parents=True, exist_ok=True)
    lsp = out_dir / "setup_arch_office_layers.lsp"
    lsp.write_text('(defun c:ARCHLAYERS (/ lay) (foreach lay \'(("A-WALL" 7) ("A-DOOR" 30) ("A-WIND" 4) ("A-FURN" 8) ("A-DIMS" 1) ("A-TEXT" 2) ("A-CEIL" 6) ("A-FLR" 9) ("A-ELEC" 5) ("A-PLMB" 3) ("S-COLS" 1) ("A-ANNO" 2)) (if (not (tblsearch "LAYER" (car lay))) (command "-LAYER" "M" (car lay) "C" (cadr lay) "" ""))) (princ "\\n[ARCH-OFFICE-OS] Layers Ready.") (princ))\n', encoding="utf-8")
    return f"OK: Generated {lsp.relative_to(ROOT)}"

@mcp.tool()
def generate_blender_arch_camera_script(project_name: str, cam_height_m: float = 1.55, focal_mm: float = 28.0) -> str:
    """Generate Blender Python script for a 2-Point Perspective architectural camera (also works on Colab Cloud Blender)."""
    out_dir = PROJECTS_DIR / project_name / "03_3d_bim"
    out_dir.mkdir(parents=True, exist_ok=True)
    py_file = out_dir / "setup_arch_camera.py"
    py_file.write_text(f"import bpy, math\ns=bpy.context.scene\ns.unit_settings.system='METRIC'\ncd=bpy.data.cameras.new('Arch_Cam_01')\ncd.lens={focal_mm}; cd.shift_y=0.05\nco=bpy.data.objects.new('Arch_Cam_01',cd)\ns.collection.objects.link(co)\nco.location=(0,-5,{cam_height_m}); co.rotation_euler=(math.radians(90),0,0)\ns.camera=co\n", encoding="utf-8")
    return f"OK: Generated {py_file.relative_to(ROOT)}"

if __name__ == "__main__":
    mcp.run()