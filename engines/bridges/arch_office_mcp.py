"""
ARCH-OFFICE-OS Native MCP Server (17 Tools — Works 100% Standalone Without Desktop CAD Apps)
"""
import csv
import html
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import requests
try:
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:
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


def _ensure_vault_tables(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS designs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            style TEXT,
            space_type TEXT,
            materials TEXT,
            palette TEXT,
            lighting TEXT,
            notes TEXT,
            file_path TEXT UNIQUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS designs_fts USING fts5(
            design_id UNINDEXED, title, style, space_type, materials, palette, lighting, notes
        );
    """)


def _clean_html(text: str) -> str:
    no_tags = re.sub(r"<[^>]+>", " ", text or "")
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def _unwrap_ddg_url(raw_url: str) -> str:
    if not raw_url:
        return ""
    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url
    parsed = urlparse(raw_url)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        if qs.get("uddg"):
            return unquote(qs["uddg"][0])
    return raw_url


class _DDGResultParser(HTMLParser):
    """Minimal stdlib HTML parser for DuckDuckGo HTML and Lite search pages."""

    def __init__(self) -> None:
        super().__init__()
        self.items: list[dict[str, str]] = []
        self._capture_mode: str | None = None
        self._capture_tag: str | None = None
        self._buffer: list[str] = []
        self._current_href: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = (attr_map.get("class") or "").split()
        if tag == "a" and ("result__a" in cls or "result-link" in cls):
            self._capture_mode = "title"
            self._capture_tag = tag
            self._current_href = attr_map.get("href") or ""
            self._buffer = []
        elif tag in ("a", "div", "td") and ("result__snippet" in cls or "result-snippet" in cls):
            self._capture_mode = "snippet"
            self._capture_tag = tag
            self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._capture_mode:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._capture_mode and tag == self._capture_tag:
            text = _clean_html("".join(self._buffer))
            if self._capture_mode == "title":
                url = _unwrap_ddg_url(self._current_href)
                if text and url.startswith(("http://", "https://")):
                    self.items.append({"title": text, "url": url, "snippet": ""})
            elif self._capture_mode == "snippet" and self.items:
                if not self.items[-1]["snippet"]:
                    self.items[-1]["snippet"] = text
            self._capture_mode = None
            self._capture_tag = None
            self._buffer = []
            self._current_href = ""


def _fetch_ddg_references(query: str, limit: int) -> tuple[list[dict[str, str]], str | None]:
    arch_q = (
        f"{query} (archdaily OR dezeen)"
        if "architect" in query.lower()
        else f"{query} architecture (archdaily OR dezeen)"
    )
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    endpoints = [
        ("https://html.duckduckgo.com/html/", "post"),
        ("https://lite.duckduckgo.com/lite/", "post"),
    ]
    last_err = None
    for url, method in endpoints:
        try:
            resp = (
                requests.post(url, data={"q": arch_q}, headers=headers, timeout=15)
                if method == "post"
                else requests.get(url, params={"q": arch_q}, headers=headers, timeout=15)
            )
            if resp.status_code != 200:
                last_err = f"DuckDuckGo HTTP {resp.status_code}"
                continue
            parser = _DDGResultParser()
            parser.feed(resp.text)
            results = []
            for item in parser.items:
                host = urlparse(item["url"]).netloc.lower()
                if "archdaily" in host:
                    src = "duckduckgo:archdaily"
                elif "dezeen" in host:
                    src = "duckduckgo:dezeen"
                else:
                    src = f"duckduckgo:{host or 'web'}"
                results.append({
                    "title": item["title"],
                    "url": item["url"],
                    "snippet": item["snippet"] or f"Architectural reference from {host or 'web'}.",
                    "source": src,
                })
                if len(results) >= limit:
                    break
            if results:
                return results, None
            last_err = "DuckDuckGo returned 0 parseable results"
        except requests.RequestException as exc:
            last_err = f"DuckDuckGo error: {exc}"
    return [], last_err


def _fetch_wikimedia_references(query: str, limit: int) -> tuple[list[dict[str, str]], str | None]:
    headers = {
        "User-Agent": "ArchOfficeOS/1.0 (https://github.com/arch-office-os; architectural-research)",
    }
    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    last_err = None

    words = [w for w in query.split() if len(w) > 2]
    search_passes = [
        ("https://commons.wikimedia.org/w/api.php", "https://commons.wikimedia.org/wiki/", "wikimedia_commons", query, "6"),
        ("https://en.wikipedia.org/w/api.php", "https://en.wikipedia.org/wiki/", "wikimedia_wikipedia", query, "0"),
    ]
    if len(words) >= 3:
        relaxed_q = " ".join(words[1:])
        search_passes.append(
            ("https://commons.wikimedia.org/w/api.php", "https://commons.wikimedia.org/wiki/", "wikimedia_commons", relaxed_q, "6")
        )

    seen_hosts: set[str] = set()
    for api_url, wiki_base, source_tag, srsearch, namespace in search_passes:
        if len(results) >= limit:
            break
        host = urlparse(api_url).netloc
        if host in seen_hosts:
            time.sleep(1.2)
        seen_hosts.add(host)
        try:
            resp = requests.get(
                api_url,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": srsearch,
                    "srnamespace": namespace,
                    "srlimit": str(limit),
                    "format": "json",
                },
                headers=headers,
                timeout=15,
            )
            if resp.status_code != 200:
                last_err = f"{source_tag} HTTP {resp.status_code}"
                continue
            payload = resp.json()
            if "error" in payload:
                last_err = f"{source_tag} API error: {payload['error'].get('code', 'unknown')}"
                continue
            hits = payload.get("query", {}).get("search") or []
            for hit in hits:
                raw_title = hit.get("title", "").strip()
                if not raw_title:
                    continue
                page_url = f"{wiki_base}{quote(raw_title.replace(' ', '_'), safe=':/()')}"
                if page_url in seen_urls:
                    continue
                seen_urls.add(page_url)
                display_title = raw_title[5:] if raw_title.startswith("File:") else raw_title
                snippet = _clean_html(hit.get("snippet", "")) or f"Wikimedia reference for {display_title}."
                results.append({
                    "title": display_title,
                    "url": page_url,
                    "snippet": snippet,
                    "source": source_tag,
                })
                if len(results) >= limit:
                    break
        except (requests.RequestException, ValueError) as exc:
            last_err = f"{source_tag} error: {exc}"

    return results, (None if results else last_err)


@mcp.tool()
def search_design_vault(query: str, limit: int = 6) -> str:
    """Search the local World Designs Vault (SQLite FTS5) by style, space, material, or lighting."""
    if not VAULT_DB.exists():
        return "design_vault.db not found."
    conn = sqlite3.connect(VAULT_DB)
    conn.row_factory = sqlite3.Row
    try:
        if not query.strip():
            rows = conn.execute("SELECT * FROM designs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        else:
            words = [w.strip().replace('"', '""') for w in query.split() if w.strip()]
            fts_q = " OR ".join(f'"{w}"*' for w in words)
            rows = conn.execute(
                "SELECT d.* FROM designs d JOIN designs_fts f ON d.id = f.design_id WHERE designs_fts MATCH ? ORDER BY bm25(designs_fts) LIMIT ?",
                (fts_q, limit),
            ).fetchall()
    finally:
        conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2)


@mcp.tool()
def fetch_web_references(query: str, max_results: int = 5) -> str:
    """Zero-cost web reference fetcher (DuckDuckGo HTML/Lite + Wikimedia Commons API) returning JSON list of {title, url, snippet, source}."""
    clean_query = (query or "").strip()
    limit = max(1, min(int(max_results), 20))
    if not clean_query:
        return json.dumps([], ensure_ascii=False, indent=2)

    combined: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    errors: list[str] = []

    ddg_items, ddg_err = _fetch_ddg_references(clean_query, limit)
    if ddg_err:
        errors.append(ddg_err)
    for item in ddg_items:
        if item["url"] not in seen_urls:
            seen_urls.add(item["url"])
            combined.append(item)

    if len(combined) < limit:
        remaining = limit - len(combined)
        wiki_items, wiki_err = _fetch_wikimedia_references(clean_query, remaining + 2)
        if wiki_err:
            errors.append(wiki_err)
        for item in wiki_items:
            if item["url"] not in seen_urls:
                seen_urls.add(item["url"])
                combined.append(item)
                if len(combined) >= limit:
                    break

    if not combined:
        err_note = "; ".join(errors) if errors else "No matching references found."
        combined.append({
            "title": "Web references unavailable (graceful fallback)",
            "url": "",
            "snippet": f"Live web search returned no results ({err_note}). Query local vault via search_design_vault.",
            "source": "fallback",
        })

    return json.dumps(combined[:limit], ensure_ascii=False, indent=2)


@mcp.tool()
def save_design_to_vault(
    title: str,
    style: str,
    space_type: str,
    materials: str,
    palette: str,
    lighting: str,
    notes: str,
    source_url: str,
) -> str:
    """Insert an approved architectural design reference into vault/design_vault.db (designs + designs_fts), preventing duplicates on file_path = source_url."""
    clean_title = (title or "").strip()
    clean_url = (source_url or "").strip()
    if not clean_title or not clean_url:
        return json.dumps(
            {"status": "error", "message": "Both 'title' and 'source_url' are required."},
            ensure_ascii=False,
            indent=2,
        )

    VAULT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(VAULT_DB)
    conn.row_factory = sqlite3.Row
    try:
        _ensure_vault_tables(conn)
        existing = conn.execute(
            "SELECT id, title FROM designs WHERE file_path = ?",
            (clean_url,),
        ).fetchone()
        if existing is not None:
            return json.dumps(
                {
                    "status": "duplicate",
                    "id": existing["id"],
                    "title": existing["title"],
                    "file_path": clean_url,
                    "message": f"Design reference already exists in vault (id={existing['id']}).",
                },
                ensure_ascii=False,
                indent=2,
            )

        vals = (
            clean_title,
            (style or "").strip(),
            (space_type or "").strip(),
            (materials or "").strip(),
            (palette or "").strip(),
            (lighting or "").strip(),
            (notes or "").strip(),
            clean_url,
        )
        cur = conn.execute(
            "INSERT INTO designs (title, style, space_type, materials, palette, lighting, notes, file_path) VALUES (?,?,?,?,?,?,?,?)",
            vals,
        )
        design_id = cur.lastrowid
        conn.execute(
            "INSERT INTO designs_fts (design_id, title, style, space_type, materials, palette, lighting, notes) VALUES (?,?,?,?,?,?,?,?)",
            (design_id, *vals[:7]),
        )
        conn.commit()
    finally:
        conn.close()

    return json.dumps(
        {
            "status": "saved",
            "id": design_id,
            "title": clean_title,
            "file_path": clean_url,
            "message": f"Saved '{clean_title}' to design_vault.db (id={design_id}).",
        },
        ensure_ascii=False,
        indent=2,
    )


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


@mcp.tool()
def generate_floorplan_dxf(project_name: str, layout_json_path: str) -> str:
    """Generate headless R2018 architectural floorplan DXF(s) (single-floor OR multi-floor villa with site plot & preliminary column grid) + 200 DPI PNG preview(s) from layout JSON."""
    pdir = PROJECTS_DIR / project_name
    raw_path = Path(layout_json_path)
    candidates = [raw_path, ROOT / raw_path, pdir / raw_path]
    resolved_layout = next((c.resolve() for c in candidates if c.exists()), None)
    if resolved_layout is None:
        return f"ERROR: Layout JSON not found: {layout_json_path}"

    out_dir = pdir / "05_working_drawings"
    out_dir.mkdir(parents=True, exist_ok=True)
    is_multi_floor = False
    try:
        ldata = json.loads(resolved_layout.read_text(encoding="utf-8"))
        is_multi_floor = isinstance(ldata.get("floors"), list) and len(ldata["floors"]) > 0
    except Exception:
        pass
    out_dxf = out_dir / f"{project_name}.dxf" if is_multi_floor else out_dir / f"{resolved_layout.stem}.dxf"
    return _run_py("engines/bridges/floorplan_generator.py", [str(resolved_layout), str(out_dxf)])


@mcp.tool()
def ingest_book_to_skill(filename: str = "", vision_pages: int = 0) -> str:
    """Convert an architectural PDF/DOCX/PPTX/XLSX/MD book into a compact .agent/skills/book-<slug>/ skill using PyMuPDF + optional Gemini Vision extraction for scanned/diagram pages."""
    args = ["--vision-pages", str(max(0, int(vision_pages)))]
    clean_name = (filename or "").strip()
    if clean_name:
        raw_path = Path(clean_name)
        candidates = [raw_path, ROOT / clean_name, ROOT / "vault" / "raw_books" / clean_name]
        resolved = next((c.resolve() for c in candidates if c.exists() and c.is_file()), None)
        if resolved is None:
            return f"ERROR: Book file not found: {filename}"
        args = ["--file", str(resolved), *args]
    return _run_py("engines/book_factory/book_to_skill.py", args)


@mcp.tool()
def build_3d_villa_website(project_name: str, layout_json_path: str = "") -> str:
    """Build standalone interactive Three.js 3D villa web showcase (Villa_3D_Tour_<project>.html + web_3d_deploy/index.html) with floor isolator, walkthrough, live Jotun paint/floor swapper, day/night lighting, BOQ drawer, and GLB export."""
    pdir = PROJECTS_DIR / project_name
    args = [str(pdir)]
    clean_layout = (layout_json_path or "").strip()
    if clean_layout:
        raw_path = Path(clean_layout)
        candidates = [raw_path, ROOT / raw_path, pdir / raw_path]
        resolved = next((c.resolve() for c in candidates if c.exists()), None)
        if resolved is None:
            return f"ERROR: Layout JSON not found: {layout_json_path}"
        args.append(str(resolved))
    return _run_py("engines/viz_3d/villa_3d_web_builder.py", args)


if __name__ == "__main__":
    mcp.run()
