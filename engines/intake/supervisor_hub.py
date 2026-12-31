"""
ARCH-OFFICE-OS Supervising Architect Web Hub v2 (100% Offline, Stdlib Only)
Serves the RTL Arabic dark UI (hub_ui.html) and local REST APIs for:
  - Project creation/listing & status/preview browsing
  - Direct inbox file uploads, notes, and Supervisor Approval Gate logging
  - Interactive Redline Canvas saving (POST /api/save-redline -> 00_inbox/redline_*.png + architect_notes.md)
  - One-click full pipeline execution (POST /api/run-pipeline)
  - Project deliverables listing & download (GET /api/deliverables & GET /files/...)
  - Local World Design Vault (SQLite FTS5) & Poly Haven offline catalog search

Usage:
  .\\.venv\\Scripts\\python.exe engines\\intake\\supervisor_hub.py [--host 127.0.0.1] [--port 8765]
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent.parent
INTAKE_DIR = Path(__file__).resolve().parent
HUB_HTML = INTAKE_DIR / "hub_ui.html"
PROJECTS_DIR = ROOT / "projects"
TEMPLATE_PROJECT = PROJECTS_DIR / "00_template_project"
VAULT_DB = ROOT / "vault" / "design_vault.db"
ASSETS_JSON = ROOT / "vault" / "assets_index.json"

STANDARD_PROJECT_FOLDERS = (
    "00_inbox",
    "01_analysis",
    "02_concept",
    "03_3d_bim",
    "04_renders",
    "05_working_drawings",
    "06_boq_delivery",
    "_backups",
)

PREVIEW_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
DELIVERABLE_EXTS = {".xlsx", ".pptx", ".html", ".mp4", ".dxf", ".md", ".png"}
DELIVERABLE_FOLDERS = ("06_boq_delivery", "05_working_drawings")
DELIVERABLE_EXT_ORDER = {
    ".xlsx": 1,
    ".pptx": 2,
    ".html": 3,
    ".mp4": 4,
    ".dxf": 5,
    ".png": 6,
    ".md": 7,
}

EXPLICIT_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".dxf": "application/dxf",
    ".dwg": "application/acad",
}

MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB safety cap
MAX_REDLINE_BYTES = 30 * 1024 * 1024  # 30 MB safety cap
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DATA_URL_PREFIX_RE = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,", re.IGNORECASE)


def format_size(size_bytes: int) -> str:
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size_bytes} B"


def sanitize_slug(raw_name: str) -> str:
    raw = (raw_name or "").strip()
    if not raw or ".." in raw or "/" in raw or "\\" in raw:
        return ""
    leading_us = raw.startswith("_")
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]+", "_", raw).strip("_")
    if leading_us and cleaned:
        cleaned = "_" + cleaned
    if not cleaned or cleaned in (".", ".."):
        return ""
    return cleaned[:80]


def sanitize_filename(raw_name: str) -> str:
    base = Path((raw_name or "").replace("\\", "/")).name.strip()
    base = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", base)
    if not base or base.startswith(".") or base in (".", ".."):
        return ""
    return base[:160]


def resolve_project_dir(project_name: str) -> Path | None:
    name = (project_name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or name.startswith("."):
        return None
    base = PROJECTS_DIR.resolve()
    candidate = (base / name).resolve()
    if candidate.parent != base or not candidate.is_dir():
        return None
    return candidate


def resolve_served_file(raw_rel_path: str) -> Path | None:
    decoded = unquote(raw_rel_path or "").lstrip("/")
    if not decoded:
        return None
    parts = [p for p in decoded.replace("\\", "/").split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        return None
    # Allow optional leading "projects/" segment for convenience
    if parts[0] == "projects" and len(parts) > 1:
        parts = parts[1:]
    base = PROJECTS_DIR.resolve()
    candidate = (base.joinpath(*parts)).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    return candidate


def create_project(raw_name: str) -> tuple[str, Path, bool]:
    slug = sanitize_slug(raw_name)
    if not slug:
        raise ValueError("Invalid project name. Use letters, numbers, underscores, or hyphens.")
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    target = PROJECTS_DIR / slug
    if target.exists():
        for folder in STANDARD_PROJECT_FOLDERS:
            (target / folder).mkdir(parents=True, exist_ok=True)
        return slug, target, False

    if TEMPLATE_PROJECT.exists():
        shutil.copytree(TEMPLATE_PROJECT, target)
    else:
        for folder in STANDARD_PROJECT_FOLDERS:
            d = target / folder
            d.mkdir(parents=True, exist_ok=True)
            (d / ".gitkeep").write_text("", encoding="utf-8")
    for folder in STANDARD_PROJECT_FOLDERS:
        (target / folder).mkdir(parents=True, exist_ok=True)
    return slug, target, True


def list_projects() -> list[str]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(
        p.name
        for p in PROJECTS_DIR.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )


def append_architect_note(project_dir: Path, entry_line: str) -> Path:
    inbox = project_dir / "00_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    notes_path = inbox / "architect_notes.md"
    if not notes_path.exists():
        header = f"# ملاحظات المهندس المشرف — {project_dir.name}\n\n"
        notes_path.write_text(header + entry_line.rstrip() + "\n", encoding="utf-8")
    else:
        existing = notes_path.read_text(encoding="utf-8", errors="ignore")
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        with notes_path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + entry_line.rstrip() + "\n")
    return notes_path


def build_file_url(project_name: str, rel_posix: str, download: bool = False) -> str:
    quoted_rel = "/".join(quote(seg) for seg in rel_posix.split("/"))
    base = f"/files/{quote(project_name)}/{quoted_rel}"
    return f"{base}?download=1" if download else base


def collect_project_previews(project_dir: Path) -> list[dict[str, str]]:
    project_name = project_dir.name
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    scan_order = ("04_renders", "05_working_drawings", "01_analysis", "00_inbox")

    for folder in scan_order:
        fdir = project_dir / folder
        if not fdir.exists():
            continue
        candidates = sorted(
            (p for p in fdir.rglob("*") if p.is_file() and not p.name.startswith(".")),
            key=lambda p: (p.name.startswith("redline_"), p.stat().st_mtime),
            reverse=True,
        )
        for p in candidates:
            if p.suffix.lower() not in PREVIEW_IMAGE_EXTS:
                continue
            if "_tmp_" in p.parts:
                continue
            rel_posix = p.relative_to(project_dir).as_posix()
            if rel_posix in seen:
                continue
            seen.add(rel_posix)
            items.append({
                "url": build_file_url(project_name, rel_posix),
                "name": p.name,
                "folder": folder,
                "relative_path": rel_posix,
                "is_redline": p.name.startswith("redline_"),
            })
    return items


def collect_deliverables(project_dir: Path) -> list[dict[str, Any]]:
    project_name = project_dir.name
    deliverables: list[dict[str, Any]] = []

    for folder in DELIVERABLE_FOLDERS:
        fdir = project_dir / folder
        if not fdir.exists():
            continue
        for p in fdir.iterdir():
            if not p.is_file() or p.name.startswith("."):
                continue
            ext = p.suffix.lower()
            if ext not in DELIVERABLE_EXTS:
                continue
            st = p.stat()
            rel_posix = p.relative_to(project_dir).as_posix()
            is_3d_tour = p.name.startswith("Villa_3D_Tour_") and ext == ".html"
            deliverables.append({
                "name": p.name,
                "folder": folder,
                "relative_path": rel_posix,
                "ext": ext,
                "is_3d_tour": is_3d_tour,
                "size_bytes": st.st_size,
                "size_human": format_size(st.st_size),
                "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
                "url": build_file_url(project_name, rel_posix, download=False),
                "download_url": build_file_url(project_name, rel_posix, download=True),
            })

    deliverables.sort(
        key=lambda d: (
            0 if d.get("is_3d_tour") else 1,
            0 if d["folder"] == "06_boq_delivery" else 1,
            DELIVERABLE_EXT_ORDER.get(d["ext"], 99),
            d["name"].lower(),
        )
    )
    return deliverables


def save_redline_png(
    project_dir: Path,
    image_data: str,
    comment: str = "",
    source_image: str = "",
) -> dict[str, Any]:
    if not isinstance(image_data, str) or not image_data.strip():
        raise ValueError("Missing 'image_data' base64 PNG payload.")

    raw_b64 = DATA_URL_PREFIX_RE.sub("", image_data.strip())
    raw_b64 = re.sub(r"\s+", "", raw_b64)
    try:
        png_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Invalid base64 image data: {exc}") from exc

    if not png_bytes:
        raise ValueError("Decoded PNG payload is empty.")
    if len(png_bytes) > MAX_REDLINE_BYTES:
        raise ValueError(f"Redline PNG exceeds maximum size ({MAX_REDLINE_BYTES // (1024 * 1024)} MB).")
    if not png_bytes.startswith(PNG_SIGNATURE):
        raise ValueError("Payload is not a valid PNG image.")

    inbox = project_dir / "00_inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    stamp = now.strftime("%Y%m%d_%H%M%S")
    fname = f"redline_{stamp}.png"
    out_path = inbox / fname
    counter = 1
    while out_path.exists():
        fname = f"redline_{stamp}_{counter:02d}.png"
        out_path = inbox / fname
        counter += 1

    out_path.write_bytes(png_bytes)

    ts_human = now.strftime("%Y-%m-%d %H:%M:%S")
    clean_comment = (comment or "").strip() or "تعديل معماري بالقلم الأحمر (بدون تعليق نصي إضافي)"
    clean_source = Path(unquote(source_image)).name if source_image else ""
    source_tag = f" | الأصل: `{clean_source}`" if clean_source else ""
    note_line = f"- [{ts_human}] **[REDLINE]** `{fname}`{source_tag} — {clean_comment}"
    append_architect_note(project_dir, note_line)

    rel_posix = f"00_inbox/{fname}"
    return {
        "status": "ok",
        "project": project_dir.name,
        "filename": fname,
        "relative_path": rel_posix,
        "url": build_file_url(project_dir.name, rel_posix),
        "notes_file": "00_inbox/architect_notes.md",
        "notes_updated": True,
        "size_bytes": len(png_bytes),
        "size_human": format_size(len(png_bytes)),
    }


def _run_python_script(script_rel: str, args: list[str], timeout_sec: int = 300) -> tuple[int, str]:
    script = ROOT / script_rel
    if not script.exists():
        return 1, f"Script not found: {script_rel}"
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        res = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout_sec,
        )
        out = "\n".join(part for part in (res.stdout.strip(), res.stderr.strip()) if part).strip()
        return res.returncode, out or f"(exit code {res.returncode})"
    except subprocess.TimeoutExpired:
        return 124, f"Timed out after {timeout_sec}s while running {script_rel}"
    except Exception as exc:
        return 1, f"Execution error running {script_rel}: {exc}"


def run_full_pipeline(project_dir: Path) -> dict[str, Any]:
    project_name = project_dir.name
    steps: list[dict[str, Any]] = []
    output_lines: list[str] = [
        f"=== ARCH-OFFICE-OS FULL PIPELINE: {project_name} ===",
        f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]

    def exec_step(label: str, script_rel: str, args: list[str], required: bool = True) -> None:
        rc, out = _run_python_script(script_rel, args)
        ok = rc == 0
        steps.append({
            "step": label,
            "script": script_rel,
            "required": required,
            "skipped": False,
            "ok": ok,
            "returncode": rc,
            "output": out,
        })
        badge = "PASS" if ok else ("WARN" if not required else "FAIL")
        output_lines.append(f"[{badge}] {label} (rc={rc})")
        if out:
            for line in out.splitlines():
                output_lines.append(f"  {line}")
        output_lines.append("")

    # 1. Intake Pipeline
    exec_step("1/5 Multimodal Intake", "engines/intake/intake_pipeline.py", [str(project_dir)], required=True)

    # 2. Live-Formula BOQ Generator
    exec_step("2/5 Live-Formula BOQ & Technical Specs", "engines/boq_engine/boq_generator.py", [str(project_dir)], required=True)

    # 3. Client Presentation (PPTX + RTL HTML)
    exec_step("3/5 Client Presentation (PPTX + HTML)", "engines/presentation_engine/build_presentation.py", [str(project_dir)], required=True)

    # 3B. Optional Interactive 3D Villa Showcase (when layout*.json exists in 02_concept/)
    concept_dir = project_dir / "02_concept"
    layout_candidates = sorted(concept_dir.glob("layout*.json")) if concept_dir.exists() else []
    if layout_candidates:
        exec_step(
            "3B/5 Interactive 3D Villa Showcase (Three.js)",
            "engines/viz_3d/villa_3d_web_builder.py",
            [str(project_dir), str(layout_candidates[0])],
            required=False,
        )

    # 4. Optional Walkthrough Video (only if renders exist in 04_renders/)
    renders_dir = project_dir / "04_renders"
    render_imgs = [
        p
        for p in (renders_dir.iterdir() if renders_dir.exists() else [])
        if p.is_file()
        and p.suffix.lower() in PREVIEW_IMAGE_EXTS
        and not p.name.startswith("critique_")
    ]
    if render_imgs:
        out_mp4 = project_dir / "06_boq_delivery" / f"Walkthrough_{project_name}.mp4"
        exec_step(
            f"4/5 Walkthrough Video ({len(render_imgs)} renders)",
            "engines/render_router/render_router.py",
            ["video", str(renders_dir), str(out_mp4), "--sec", "3"],
            required=False,
        )
    else:
        skip_msg = "Skipped: No render images found in 04_renders/."
        steps.append({
            "step": "4/5 Walkthrough Video (optional)",
            "script": "engines/render_router/render_router.py",
            "required": False,
            "skipped": True,
            "ok": True,
            "returncode": 0,
            "output": skip_msg,
        })
        output_lines.append(f"[SKIP] 4/5 Walkthrough Video (optional)")
        output_lines.append(f"  {skip_msg}")
        output_lines.append("")

    # 5. Mandatory QA Hard Gate
    exec_step("5/5 Mandatory QA Hard Gate", "gates/qa_check.py", [str(project_dir)], required=True)

    overall_ok = all(s["ok"] for s in steps if s["required"])
    output_lines.append(
        f"=== PIPELINE RESULT: {'ALL REQUIRED STEPS PASSED' if overall_ok else 'COMPLETED WITH ERRORS'} ==="
    )
    return {
        "status": "ok" if overall_ok else "error",
        "overall_ok": overall_ok,
        "project": project_name,
        "steps": steps,
        "output": "\n".join(output_lines),
    }


def search_vault_and_assets(query: str, limit_designs: int = 8, limit_ph: int = 12) -> dict[str, Any]:
    q = (query or "").strip()
    designs: list[dict[str, Any]] = []
    if VAULT_DB.exists():
        conn = sqlite3.connect(VAULT_DB)
        conn.row_factory = sqlite3.Row
        try:
            if not q:
                rows = conn.execute(
                    "SELECT * FROM designs ORDER BY id DESC LIMIT ?", (limit_designs,)
                ).fetchall()
            else:
                tokens = [re.sub(r'["*]+', "", w).strip() for w in q.split() if w.strip()]
                tokens = [t for t in tokens if t]
                try:
                    fts_q = " OR ".join(f'"{t}"*' for t in tokens)
                    rows = conn.execute(
                        """SELECT d.* FROM designs d
                           JOIN designs_fts f ON d.id = f.design_id
                           WHERE designs_fts MATCH ?
                           ORDER BY bm25(designs_fts)
                           LIMIT ?""",
                        (fts_q, limit_designs),
                    ).fetchall()
                except sqlite3.OperationalError:
                    like = f"%{q}%"
                    rows = conn.execute(
                        """SELECT * FROM designs
                           WHERE title LIKE ? OR style LIKE ? OR space_type LIKE ?
                              OR materials LIKE ? OR notes LIKE ?
                           ORDER BY id DESC LIMIT ?""",
                        (like, like, like, like, like, limit_designs),
                    ).fetchall()
            designs = [dict(r) for r in rows]
        finally:
            conn.close()

    polyhaven: list[dict[str, Any]] = []
    if ASSETS_JSON.exists():
        try:
            data = json.loads(ASSETS_JSON.read_text(encoding="utf-8"))
            ph = data.get("polyhaven", {})
            ql = q.lower()
            for asset_type, items in ph.items():
                for item in items:
                    hay = " ".join(
                        [
                            str(item.get("name", "")),
                            str(item.get("id", "")),
                            " ".join(item.get("categories", [])),
                            " ".join(item.get("tags", [])),
                        ]
                    ).lower()
                    if not ql or ql in hay:
                        polyhaven.append({
                            "id": item.get("id", ""),
                            "name": item.get("name", item.get("id", "")),
                            "type": asset_type,
                            "url": item.get("url", ""),
                        })
                        if len(polyhaven) >= limit_ph:
                            break
                if len(polyhaven) >= limit_ph:
                    break
        except Exception:
            pass

    return {"designs": designs, "polyhaven": polyhaven}


class SupervisorHubHandler(BaseHTTPRequestHandler):
    server_version = "ArchOfficeSupervisorHub/2.0"

    def log_message(self, format: str, *args: Any) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        sys.stderr.write(f"[{ts}] {self.address_string()} - {format % args}\n")

    def _send_bytes(
        self,
        body: bytes,
        status: int = HTTPStatus.OK,
        content_type: str = "application/octet-stream",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            raw,
            status=status,
            content_type="application/json; charset=utf-8",
            extra_headers={"Cache-Control": "no-store"},
        )

    def _send_error_json(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
        self._send_json({"status": "error", "error": message}, status=status)

    def _read_body(self, max_bytes: int = MAX_UPLOAD_BYTES) -> bytes:
        cl_raw = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(cl_raw)
        except ValueError as exc:
            raise ValueError("Invalid Content-Length header.") from exc
        if length < 0:
            raise ValueError("Negative Content-Length.")
        if length > max_bytes:
            raise ValueError(f"Request body too large (max {max_bytes // (1024 * 1024)} MB).")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json_body(self, max_bytes: int = MAX_REDLINE_BYTES + 1024 * 1024) -> dict[str, Any]:
        raw = self._read_body(max_bytes=max_bytes)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid JSON payload: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path in ("/", "/index.html"):
                if not HUB_HTML.exists():
                    self._send_error_json("hub_ui.html not found.", HTTPStatus.NOT_FOUND)
                    return
                self._send_bytes(
                    HUB_HTML.read_bytes(),
                    status=HTTPStatus.OK,
                    content_type="text/html; charset=utf-8",
                    extra_headers={"Cache-Control": "no-cache"},
                )
                return

            if path == "/api/projects":
                self._send_json(list_projects())
                return

            if path == "/api/project-status":
                pname = (qs.get("project") or [""])[0]
                pdir = resolve_project_dir(pname)
                if not pdir:
                    self._send_error_json(f"Project not found: {pname}", HTTPStatus.NOT_FOUND)
                    return
                report_path = pdir / "01_analysis" / "intake_report.md"
                report = report_path.read_text(encoding="utf-8", errors="ignore") if report_path.exists() else ""
                preview_items = collect_project_previews(pdir)
                approvals_path = pdir / "01_analysis" / "approvals.json"
                approvals = []
                if approvals_path.exists():
                    try:
                        approvals = json.loads(approvals_path.read_text(encoding="utf-8"))
                    except Exception:
                        approvals = []
                self._send_json({
                    "project": pdir.name,
                    "report": report,
                    "previews": [item["url"] for item in preview_items],
                    "preview_items": preview_items,
                    "approvals": approvals[-10:],
                })
                return

            if path == "/api/deliverables":
                pname = (qs.get("project") or [""])[0]
                pdir = resolve_project_dir(pname)
                if not pdir:
                    self._send_error_json(f"Project not found: {pname}", HTTPStatus.NOT_FOUND)
                    return
                items = collect_deliverables(pdir)
                self._send_json({
                    "project": pdir.name,
                    "count": len(items),
                    "deliverables": items,
                })
                return

            if path == "/api/vault-search":
                q = (qs.get("q") or [""])[0]
                self._send_json(search_vault_and_assets(q))
                return

            if path.startswith("/files/"):
                rel = path[len("/files/"):]
                fpath = resolve_served_file(rel)
                if not fpath:
                    self._send_error_json("File not found.", HTTPStatus.NOT_FOUND)
                    return
                ext = fpath.suffix.lower()
                ctype = EXPLICIT_MIME_TYPES.get(ext) or mimetypes.guess_type(str(fpath))[0] or "application/octet-stream"
                headers = {"Cache-Control": "no-cache"}
                if (qs.get("download") or ["0"])[0] in ("1", "true", "yes"):
                    ascii_name = re.sub(r"[^a-zA-Z0-9._\-]", "_", fpath.name)
                    headers["Content-Disposition"] = (
                        f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(fpath.name)}'
                    )
                self._send_bytes(
                    fpath.read_bytes(),
                    status=HTTPStatus.OK,
                    content_type=ctype,
                    extra_headers=headers,
                )
                return

            self._send_error_json(f"Unknown route: {path}", HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_error_json(f"Server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path == "/api/projects/create":
                body = self._read_json_body()
                slug, _, created = create_project(str(body.get("name", "")))
                self._send_json({"status": "ok", "project": slug, "created": created})
                return

            if path == "/api/upload":
                pname = (qs.get("project") or [""])[0]
                fname_raw = (qs.get("filename") or [""])[0]
                pdir = resolve_project_dir(pname)
                if not pdir:
                    self._send_error_json(f"Project not found: {pname}", HTTPStatus.NOT_FOUND)
                    return
                fname = sanitize_filename(fname_raw)
                if not fname:
                    self._send_error_json("Invalid filename.", HTTPStatus.BAD_REQUEST)
                    return
                data = self._read_body(max_bytes=MAX_UPLOAD_BYTES)
                inbox = pdir / "00_inbox"
                inbox.mkdir(parents=True, exist_ok=True)
                dest = inbox / fname
                dest.write_bytes(data)
                self._send_json({
                    "status": "ok",
                    "project": pdir.name,
                    "filename": fname,
                    "size_bytes": len(data),
                })
                return

            if path == "/api/note":
                body = self._read_json_body()
                pdir = resolve_project_dir(str(body.get("project", "")))
                if not pdir:
                    self._send_error_json("Project not found.", HTTPStatus.NOT_FOUND)
                    return
                text = str(body.get("text", "")).strip()
                if not text:
                    self._send_error_json("Note text cannot be empty.", HTTPStatus.BAD_REQUEST)
                    return
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                append_architect_note(pdir, f"- [{ts}] {text}")
                self._send_json({"status": "ok", "project": pdir.name, "file": "00_inbox/architect_notes.md"})
                return

            if path == "/api/run-intake":
                body = self._read_json_body()
                pdir = resolve_project_dir(str(body.get("project", "")))
                if not pdir:
                    self._send_error_json("Project not found.", HTTPStatus.NOT_FOUND)
                    return
                rc, output = _run_python_script("engines/intake/intake_pipeline.py", [str(pdir)])
                self._send_json({
                    "status": "ok" if rc == 0 else "error",
                    "returncode": rc,
                    "project": pdir.name,
                    "output": output,
                })
                return

            if path == "/api/approve":
                body = self._read_json_body()
                pdir = resolve_project_dir(str(body.get("project", "")))
                if not pdir:
                    self._send_error_json("Project not found.", HTTPStatus.NOT_FOUND)
                    return
                phase = str(body.get("phase", "Review")).strip() or "Review"
                decision_status = str(body.get("status", "APPROVED")).strip().upper()
                comment = str(body.get("comment", "")).strip()
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                entry = {
                    "timestamp": ts,
                    "phase": phase,
                    "status": decision_status,
                    "comment": comment,
                }
                analysis_dir = pdir / "01_analysis"
                analysis_dir.mkdir(parents=True, exist_ok=True)
                approvals_path = analysis_dir / "approvals.json"
                existing = []
                if approvals_path.exists():
                    try:
                        existing = json.loads(approvals_path.read_text(encoding="utf-8"))
                        if not isinstance(existing, list):
                            existing = []
                    except Exception:
                        existing = []
                existing.append(entry)
                approvals_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")

                comment_part = f" — {comment}" if comment else ""
                append_architect_note(pdir, f"- [{ts}] **[GATE: {decision_status}]** ({phase}){comment_part}")
                self._send_json({"status": "ok", "project": pdir.name, "decision": entry})
                return

            if path == "/api/save-redline":
                body = self._read_json_body()
                pdir = resolve_project_dir(str(body.get("project", "")))
                if not pdir:
                    self._send_error_json("Project not found.", HTTPStatus.NOT_FOUND)
                    return
                image_data = (
                    body.get("image_data")
                    or body.get("image")
                    or body.get("data_url")
                    or body.get("png_base64")
                    or ""
                )
                comment = str(body.get("comment", ""))
                source_image = str(body.get("source_image", ""))
                result = save_redline_png(pdir, str(image_data), comment=comment, source_image=source_image)
                self._send_json(result, status=HTTPStatus.OK)
                return

            if path == "/api/run-pipeline":
                body = self._read_json_body()
                pdir = resolve_project_dir(str(body.get("project", "")))
                if not pdir:
                    self._send_error_json("Project not found.", HTTPStatus.NOT_FOUND)
                    return
                result = run_full_pipeline(pdir)
                self._send_json(result, status=HTTPStatus.OK)
                return

            self._send_error_json(f"Unknown route: {path}", HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_error_json(f"Server error: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ReusableThreadingHTTPServer:
    return ReusableThreadingHTTPServer((host, port), SupervisorHubHandler)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="ARCH-OFFICE-OS Supervising Architect Web Hub v2")
    parser.add_argument("--host", default=os.environ.get("HUB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("HUB_PORT", "8765")))
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    print(f"ARCH-OFFICE-OS Supervisor Hub v2 running at http://{args.host}:{args.port} (100% offline)")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSupervisor Hub stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
