"""
ARCH-OFFICE-OS Native MCP Server
Gives Antigravity direct tools over the 9 engineering DBs, Design Vault, Poly Haven index,
Intake Engine, QA Gate, Undo Backups, and CAD/3D script generators.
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

@mcp.tool()
def search_design_vault(query: str, limit: int = 6) -> str:
    """Search the local World Designs Vault (SQLite FTS5) by style, space, material, or lighting."""
    if not VAULT_DB.exists():
        return "design_vault.db not found. Run engines/vault_indexer/vault_db.py init."
    conn = sqlite3.connect(VAULT_DB)
    conn.row_factory = sqlite3.Row
    if not query.strip():
        rows = conn.execute("SELECT * FROM designs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    else:
        fts_q = " OR ".join(f'"{w}"*' for w in query.split() if w.strip())
        rows = conn.execute(
            "SELECT d.* FROM designs d JOIN designs_fts f ON d.id = f.design_id WHERE designs_fts MATCH ? LIMIT ?",
            (fts_q, limit),
        ).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2)

@mcp.tool()
def search_assets_and_polyhaven(query: str, asset_type: str = "all", limit: int = 10) -> str:
    """Search Poly Haven textures/hdris/models and local CAD blocks/Revit families/shop details."""
    if not ASSETS_JSON.exists():
        return "assets_index.json not found. Run engines/vault_indexer/sync_assets.py."
    data = json.loads(ASSETS_JSON.read_text(encoding="utf-8"))
    ql = query.lower().strip()
    matches = []

    ph = data.get("polyhaven", {})
    types_to_scan = ph.keys() if asset_type == "all" else [asset_type]
    for t in types_to_scan:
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
    """
    Read one of the 9 engineering databases.
    Valid names: materials_specs, paints_colors, ergonomics_rules, lighting_electrical,
    codes_egypt_fire, shop_details_index, boq_prices_local, clash_rules, suppliers_catalog.
    """
    json_path = DB_DIR / f"{database}.json"
    csv_path = DB_DIR / f"{database}.csv"
    if json_path.exists():
        text = json_path.read_text(encoding="utf-8")
        if not keyword.strip():
            return text
        data = json.loads(text)
        return json.dumps({"database": database, "filter": keyword, "data": data}, ensure_ascii=False, indent=2)
    if csv_path.exists():
        with csv_path.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if keyword.strip():
            kw = keyword.lower()
            rows = [r for r in rows if kw in json.dumps(r, ensure_ascii=False).lower()]
        return json.dumps(rows, ensure_ascii=False, indent=2)
    return f"Unknown database '{database}'. Available files: {[p.stem for p in DB_DIR.iterdir()]}"

@mcp.tool()
def backup_project_file(project_name: str, relative_file: str) -> str:
    """Mandatory Undo Safety: copy a project file into projects/<project>/_backups/ with timestamp before editing."""
    pdir = PROJECTS_DIR / project_name
    src = (pdir / relative_file).resolve()
    if not src.exists():
        return f"ERROR: File not found: {src}"
    bdir = pdir / "_backups"
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = bdir / f"{src.stem}_{stamp}{src.suffix}"
    shutil.copy2(src, dst)
    return f"OK: Backup saved to {dst.relative_to(ROOT)}"

@mcp.tool()
def run_project_intake(project_name: str) -> str:
    """Run the multimodal intake pipeline on projects/<project_name>/00_inbox/."""
    script = ROOT / "engines" / "intake" / "intake_pipeline.py"
    pdir = PROJECTS_DIR / project_name
    res = subprocess.run([sys.executable, str(script), str(pdir)], capture_output=True, text=True)
    return (res.stdout + "\n" + res.stderr).strip()

@mcp.tool()
def run_qa_gate(project_name: str) -> str:
    """Run the mandatory QA Hard Gate checker on a project."""
    script = ROOT / "gates" / "qa_check.py"
    pdir = PROJECTS_DIR / project_name
    res = subprocess.run([sys.executable, str(script), str(pdir)], capture_output=True, text=True)
    return (res.stdout + "\n" + res.stderr).strip()

@mcp.tool()
def generate_autocad_layers_lisp(project_name: str) -> str:
    """Generate a ready-to-load AutoLISP (.lsp) script in 05_working_drawings/ that creates all standard office layers."""
    out_dir = PROJECTS_DIR / project_name / "05_working_drawings"
    out_dir.mkdir(parents=True, exist_ok=True)
    lsp = out_dir / "setup_arch_office_layers.lsp"
    content = """; ARCH-OFFICE-OS Standard Layers AutoLISP (Load with APPLOAD, run command: ARCHLAYERS)
(defun c:ARCHLAYERS (/ layers lay)
  (setq layers '(
    ("A-WALL" 7 "Continuous")
    ("A-DOOR" 30 "Continuous")
    ("A-WIND" 4 "Continuous")
    ("A-FURN" 8 "Continuous")
    ("A-DIMS" 1 "Continuous")
    ("A-TEXT" 2 "Continuous")
    ("A-CEIL" 6 "DASHED")
    ("A-FLR"  9 "Continuous")
    ("A-ELEC" 5 "Continuous")
    ("A-PLMB" 3 "Continuous")
    ("S-COLS" 1 "Continuous")
    ("A-ANNO" 2 "Continuous")
  ))
  (foreach lay layers
    (if (not (tblsearch "LAYER" (car lay)))
      (command "-LAYER" "M" (car lay) "C" (cadr lay) "" "")
    )
  )
  (princ "\\n[ARCH-OFFICE-OS] All 12 standard architectural layers ready.")
  (princ)
)
"""
    lsp.write_text(content, encoding="utf-8")
    return f"OK: Generated AutoLISP at {lsp.relative_to(ROOT)} (Load via APPLOAD, type ARCHLAYERS)."

@mcp.tool()
def generate_blender_arch_camera_script(project_name: str, cam_height_m: float = 1.55, focal_mm: float = 28.0) -> str:
    """Generate a Blender Python script that sets up a 2-Point Perspective architectural camera (vertical shift, no distortion)."""
    out_dir = PROJECTS_DIR / project_name / "03_3d_bim"
    out_dir.mkdir(parents=True, exist_ok=True)
    py_file = out_dir / "setup_arch_camera.py"
    content = f"""# ARCH-OFFICE-OS Architectural 2-Point Perspective Camera Script for Blender
import bpy, math

scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.length_unit = 'METERS'

cam_data = bpy.data.cameras.new(name="Arch_Cam_01")
cam_data.lens = {focal_mm}
cam_data.sensor_width = 36.0
cam_data.shift_y = 0.05

cam_obj = bpy.data.objects.new("Arch_Cam_01", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = (0.0, -5.0, {cam_height_m})
# Strictly 90 deg on X guarantees vertical architectural lines stay perfectly parallel!
cam_obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
scene.camera = cam_obj
print("[ARCH-OFFICE-OS] 2-Point Perspective camera created at eye height {cam_height_m}m.")
"""
    py_file.write_text(content, encoding="utf-8")
    return f"OK: Generated Blender camera script at {py_file.relative_to(ROOT)}."

if __name__ == "__main__":
    mcp.run()