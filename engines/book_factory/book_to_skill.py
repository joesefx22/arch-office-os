"""
ARCH-OFFICE-OS Lightweight Vision-Capable Book-to-Skill Factory (v2.1.0)

Converts architectural reference books (PDF, DOCX, PPTX, XLSX, MD, TXT) into
progressive-disclosure Antigravity skills under `.agent/skills/book-<slug>/`:
  - Compact `SKILL.md` index (< 150 lines)
  - Topic-split `references/*.md` files
  - `verification_report.md` listing extraction stats & any skipped scanned pages

Engine Strategy (Zero heavy PyTorch/Docling dependency):
  - Primary fast PDF text & table extractor: PyMuPDF (`pymupdf` / `fitz`)
  - Non-PDF office formats (`.docx`, `.pptx`, `.xlsx`): MarkItDown (with built-in
    openpyxl / python-pptx fallbacks when MarkItDown is absent)
  - Automatic Scanned/Diagram Page Detection: PDF pages with < 80 extracted
    characters are flagged as visual/diagram pages.
  - Optional Gemini Vision Extraction (`--vision-pages N`): renders flagged pages
    at 150 DPI via PyMuPDF and sends them (with 1.5s backoff & error handling) to
    `engines/intake/gemini_client.py` (`analyze_image`) to convert diagrams,
    dimension charts, and scanned Arabic/English codes into structured Markdown.

Usage:
  python engines/book_factory/book_to_skill.py
  python engines/book_factory/book_to_skill.py --file vault/raw_books/egypt_code.pdf --vision-pages 20
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.intake.gemini_client import analyze_image, is_configured

RAW_DIR = ROOT / "vault" / "raw_books"
SKILLS_DIR = ROOT / ".agent" / "skills"

SUPPORTED_EXTS = {".pdf", ".docx", ".pptx", ".xlsx", ".md", ".txt"}
SCANNED_CHAR_THRESHOLD = 80
VISION_DPI = 150
VISION_BACKOFF_SEC = 1.5
MAX_SKILL_MD_LINES = 145

ARCH_VISION_PROMPT = (
    "You are a senior architectural code and reference book extractor. "
    "Analyze this scanned or diagram-heavy architectural page (Arabic or English — e.g., "
    "Egyptian Building Code, Neufert Architects' Data, Ching, or Time-Saver Standards) "
    "and convert ALL architectural rules, dimensions, clearances, formulas, material specs, "
    "and code clauses into clean, structured Markdown.\n"
    "Rules:\n"
    "1. Use clean Markdown headings (### ...) and Markdown tables for dimension charts, schedules, and numeric thresholds.\n"
    "2. Preserve exact numbers and units (cm, mm, m, m2, lux, K, %, ratios). NEVER invent or guess values; write [illegible] if unreadable.\n"
    "3. For Arabic text (such as Egyptian Building Codes / Law 119 / ECP), preserve the Arabic rules accurately and add brief English architectural keywords in parentheses where helpful.\n"
    "4. For architectural diagrams or detail drawings, summarize spatial clearances, minimum/ideal dimensions, and callouts in structured bullet lists or tables.\n"
    "5. Output ONLY clean Markdown (no conversational preamble or closing remarks)."
)


def _import_pymupdf():
    try:
        import pymupdf as fitz  # PyMuPDF >= 1.24 preferred import (no FutureWarning)
        return fitz
    except ImportError:
        try:
            import fitz  # type: ignore[no-redef]
            return fitz
        except ImportError as exc:
            raise RuntimeError(
                "PyMuPDF is required for PDF extraction. Install with: "
                "pip install -r engines/book_factory/requirements.txt"
            ) from exc


def slugify(text: str, fallback: str = "arch-book") -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug or fallback


def _format_table_markdown(rows: list[list[Any]]) -> str:
    clean_rows: list[list[str]] = []
    for row in rows:
        cells = [re.sub(r"\s+", " ", str(c or "")).strip().replace("|", "\\|") for c in row]
        if any(cells):
            clean_rows.append(cells)
    if len(clean_rows) < 2:
        return ""
    col_count = max(len(r) for r in clean_rows)
    if col_count < 2:
        return ""
    norm = [r + [""] * (col_count - len(r)) for r in clean_rows]
    header = "| " + " | ".join(norm[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join([header, sep, *body])


def _extract_pdf_tables_md(page) -> list[str]:
    tables_md: list[str] = []
    if not hasattr(page, "find_tables"):
        return tables_md
    try:
        finder = page.find_tables()
        for tbl in getattr(finder, "tables", []) or []:
            extracted = tbl.extract()
            if extracted:
                md_tbl = _format_table_markdown(extracted)
                if md_tbl:
                    tables_md.append(md_tbl)
    except Exception:
        # Table detection is best-effort; never fail text extraction on complex vectors
        pass
    return tables_md


def _extract_pdf(file_path: Path, vision_pages: int = 0) -> dict[str, Any]:
    fitz = _import_pymupdf()
    doc = fitz.open(str(file_path))
    total_pages = len(doc)

    # Map optional embedded PDF bookmarks/TOC to page numbers
    toc_by_page: dict[int, list[tuple[int, str]]] = {}
    try:
        for level, title, page_num in doc.get_toc() or []:
            clean_title = re.sub(r"\s+", " ", str(title or "")).strip()
            if clean_title and 1 <= int(page_num) <= total_pages:
                toc_by_page.setdefault(int(page_num), []).append((int(level), clean_title))
    except Exception:
        pass

    page_texts: dict[int, str] = {}
    flagged_pages: list[dict[str, Any]] = []
    text_page_count = 0

    for page_idx in range(total_pages):
        page_num = page_idx + 1
        page = doc[page_idx]
        raw_text = (page.get_text("text") or "").strip()
        char_count = len(raw_text)

        toc_prefix_lines: list[str] = []
        for level, title in toc_by_page.get(page_num, []):
            hashes = "#" if level <= 1 else "##"
            toc_prefix_lines.append(f"{hashes} {title}")
        toc_prefix = ("\n".join(toc_prefix_lines) + "\n\n") if toc_prefix_lines else ""

        if char_count < SCANNED_CHAR_THRESHOLD:
            flagged_pages.append({"page": page_num, "chars": char_count})
            page_texts[page_num] = toc_prefix + (
                f"<!-- Page {page_num}: flagged as scanned/diagram ({char_count} text chars) -->\n{raw_text}".strip()
            )
        else:
            text_page_count += 1
            tables_md = _extract_pdf_tables_md(page)
            parts = [toc_prefix + raw_text]
            if tables_md:
                parts.append("\n### Extracted Page Tables\n" + "\n\n".join(tables_md))
            page_texts[page_num] = "\n\n".join(p.strip() for p in parts if p.strip())

    vision_cap = max(0, int(vision_pages))
    vision_extracted_pages: list[int] = []
    skipped_pages: list[dict[str, Any]] = []

    if flagged_pages:
        api_ready = is_configured()
        vision_calls = 0

        with tempfile.TemporaryDirectory(prefix="arch_book_vision_") as tmp_dir_str:
            tmp_dir = Path(tmp_dir_str)
            for item in flagged_pages:
                pno = item["page"]
                chars = item["chars"]
                if vision_cap == 0:
                    skipped_pages.append({
                        "page": pno,
                        "chars": chars,
                        "reason": "Vision disabled (--vision-pages 0)",
                    })
                    continue
                if not api_ready:
                    skipped_pages.append({
                        "page": pno,
                        "chars": chars,
                        "reason": "GEMINI_API_KEY not configured",
                    })
                    continue
                if vision_calls >= vision_cap:
                    skipped_pages.append({
                        "page": pno,
                        "chars": chars,
                        "reason": f"Exceeded --vision-pages {vision_cap} limit",
                    })
                    continue

                if vision_calls > 0:
                    time.sleep(VISION_BACKOFF_SEC)

                try:
                    pix = doc[pno - 1].get_pixmap(dpi=VISION_DPI)
                    img_path = tmp_dir / f"page_{pno:04d}.png"
                    pix.save(str(img_path))

                    print(f"  [Vision {vision_calls + 1}/{min(len(flagged_pages), vision_cap)}] Analyzing page {pno} ({VISION_DPI} DPI)...")
                    result = analyze_image(img_path, ARCH_VISION_PROMPT, expect_json=False)
                    vision_calls += 1

                    # Retry once with doubled backoff on HTTP 429 rate-limit response
                    if isinstance(result, str) and result.startswith("[Gemini Vision error:") and "429" in result:
                        print(f"  [Vision Backoff] Rate-limited on page {pno}; retrying after {VISION_BACKOFF_SEC * 2:.1f}s...")
                        time.sleep(VISION_BACKOFF_SEC * 2)
                        result = analyze_image(img_path, ARCH_VISION_PROMPT, expect_json=False)

                    if isinstance(result, str) and result.strip() and not result.startswith("[Gemini Vision error:"):
                        toc_prefix_lines = [
                            (f"{'#' if lvl <= 1 else '##'} {ttl}")
                            for lvl, ttl in toc_by_page.get(pno, [])
                        ]
                        header_prefix = ("\n".join(toc_prefix_lines) + "\n\n") if toc_prefix_lines else ""
                        page_texts[pno] = f"{header_prefix}## Page {pno} (Vision Extracted)\n\n{result.strip()}"
                        vision_extracted_pages.append(pno)
                    else:
                        err_text = str(result).strip() if result else "Empty response from Gemini Vision"
                        skipped_pages.append({
                            "page": pno,
                            "chars": chars,
                            "reason": err_text[:220],
                        })
                except Exception as exc:
                    skipped_pages.append({
                        "page": pno,
                        "chars": chars,
                        "reason": f"Render/Vision exception: {exc}",
                    })

    doc.close()

    assembled_chunks = []
    for pno in range(1, total_pages + 1):
        txt = page_texts.get(pno, "").strip()
        if txt:
            assembled_chunks.append(txt)
    markdown_text = "\n\n".join(assembled_chunks).strip()

    extractor_label = "PyMuPDF (fitz)"
    if vision_extracted_pages:
        extractor_label += f" + Gemini Vision ({len(vision_extracted_pages)} pages @ {VISION_DPI} DPI)"

    return {
        "extractor": extractor_label,
        "total_pages": total_pages,
        "text_pages": text_page_count,
        "flagged_pages": flagged_pages,
        "vision_extracted_pages": vision_extracted_pages,
        "skipped_pages": skipped_pages,
        "markdown": markdown_text,
    }


def _extract_office_fallback(file_path: Path) -> tuple[str, str]:
    ext = file_path.suffix.lower()
    if ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(str(file_path))
        slides_md = []
        for idx, slide in enumerate(prs.slides, 1):
            lines = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    t = shape.text_frame.text.strip()
                    if t:
                        lines.append(t)
            if lines:
                slides_md.append(f"## Slide {idx}\n\n" + "\n\n".join(lines))
        return "\n\n".join(slides_md), "python-pptx fallback"

    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(str(file_path), data_only=True)
        sheets_md = []
        for ws in wb.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
            if rows:
                md_tbl = _format_table_markdown(rows)
                if md_tbl:
                    sheets_md.append(f"## Sheet: {ws.title}\n\n{md_tbl}")
        return "\n\n".join(sheets_md), "openpyxl fallback"

    raise RuntimeError(
        f"MarkItDown is required to parse '{file_path.name}' ({ext}). "
        "Install with: pip install -r engines/book_factory/requirements.txt"
    )


def parse_file(file_path: Path, vision_pages: int = 0) -> dict[str, Any]:
    ext = file_path.suffix.lower()

    if ext == ".pdf":
        print(f"  [PyMuPDF] Extracting {file_path.name}...")
        return _extract_pdf(file_path, vision_pages=vision_pages)

    if ext in {".md", ".txt"}:
        print(f"  [Text/MD] Reading {file_path.name}...")
        content = file_path.read_text(encoding="utf-8", errors="replace").strip()
        return {
            "extractor": "Direct Text/Markdown",
            "total_pages": 1,
            "text_pages": 1,
            "flagged_pages": [],
            "vision_extracted_pages": [],
            "skipped_pages": [],
            "markdown": content,
        }

    if ext in {".docx", ".pptx", ".xlsx"}:
        try:
            from markitdown import MarkItDown
            print(f"  [MarkItDown] Parsing {file_path.name}...")
            md_text = (MarkItDown().convert(str(file_path)).text_content or "").strip()
            return {
                "extractor": "MarkItDown",
                "total_pages": 0,
                "text_pages": 0,
                "flagged_pages": [],
                "vision_extracted_pages": [],
                "skipped_pages": [],
                "markdown": md_text,
            }
        except ImportError:
            md_text, fallback_name = _extract_office_fallback(file_path)
            print(f"  [{fallback_name}] Parsing {file_path.name}...")
            return {
                "extractor": fallback_name,
                "total_pages": 0,
                "text_pages": 0,
                "flagged_pages": [],
                "vision_extracted_pages": [],
                "skipped_pages": [],
                "markdown": md_text,
            }

    raise ValueError(f"Unsupported book format: '{ext}'. Supported: {', '.join(sorted(SUPPORTED_EXTS))}")


def _chunk_text_cleanly(body: str, max_chars: int) -> list[str]:
    """Split long text on paragraph/line boundaries so sections stay clean and readable."""
    if len(body) <= max_chars:
        return [body]
    chunks: list[str] = []
    cur_lines: list[str] = []
    cur_len = 0
    for line in body.splitlines(keepends=True):
        if cur_len + len(line) > max_chars and cur_lines:
            chunks.append("".join(cur_lines).strip())
            cur_lines = []
            cur_len = 0
        if len(line) > max_chars:
            for i in range(0, len(line), max_chars):
                piece = line[i : i + max_chars].strip()
                if piece:
                    chunks.append(piece)
        else:
            cur_lines.append(line)
            cur_len += len(line)
    if cur_lines:
        tail = "".join(cur_lines).strip()
        if tail:
            chunks.append(tail)
    return chunks or [body[:max_chars]]


def split_into_sections(md_text: str, max_chars: int = 12000) -> list[tuple[str, str, str]]:
    text = (md_text or "").strip()
    if not text:
        return [("01-empty-extract", "Empty Extract (No Extractable Text)", "_No extractable text was found. Re-run with `--vision-pages N` for scanned PDFs._")]

    parts = re.split(r"(?m)^(#{1,2}\s+.+)$", text)
    raw_sections: list[tuple[str, str]] = []
    current_title = "Overview"
    current_buf: list[str] = []

    for part in parts:
        if re.match(r"^#{1,2}\s+", part):
            joined = "\n".join(current_buf).strip()
            if joined:
                raw_sections.append((current_title, joined))
            current_title = part.lstrip("#").strip() or "Untitled Section"
            current_buf = [part]
        else:
            if part.strip():
                current_buf.append(part)

    tail = "\n".join(current_buf).strip()
    if tail:
        raw_sections.append((current_title, tail))

    final_sections: list[tuple[str, str, str]] = []
    used_names: set[str] = set()
    for idx, (title, body) in enumerate(raw_sections, 1):
        base_slug = slugify(title, fallback=f"section-{idx:02d}")[:40]
        chunks = _chunk_text_cleanly(body, max_chars)
        if len(chunks) == 1:
            fname = f"{idx:02d}-{base_slug}"
            while fname in used_names:
                fname += "-x"
            used_names.add(fname)
            final_sections.append((fname, title, chunks[0]))
        else:
            for part_idx, chunk in enumerate(chunks, 1):
                fname = f"{idx:02d}-p{part_idx}-{base_slug[:30]}"
                while fname in used_names:
                    fname += "-x"
                used_names.add(fname)
                final_sections.append((fname, f"{title} (Part {part_idx})", chunk))
    return final_sections


def _write_verification_report(
    skill_dir: Path,
    file_path: Path,
    slug: str,
    extracted: dict[str, Any],
    sections: list[tuple[str, str, str]],
    vision_pages_arg: int,
) -> Path:
    report_path = skill_dir / "verification_report.md"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    flagged = extracted["flagged_pages"]
    vision_ok = extracted["vision_extracted_pages"]
    skipped = extracted["skipped_pages"]

    lines = [
        f"# Verification Report — `book-{slug}`",
        "",
        f"- **Source File:** `{file_path.name}`",
        f"- **Extracted At:** `{now_str}`",
        f"- **Extractor:** {extracted['extractor']}",
        f"- **Total Pages:** {extracted['total_pages']}",
        f"- **Text Pages (>= {SCANNED_CHAR_THRESHOLD} chars):** {extracted['text_pages']}",
        f"- **Flagged Scanned/Diagram Pages (< {SCANNED_CHAR_THRESHOLD} chars):** {len(flagged)}",
        f"- **Vision-Extracted Pages (cap={vision_pages_arg}):** {len(vision_ok)}",
        f"- **Skipped Scanned/Diagram Pages:** {len(skipped)}",
        f"- **Generated Reference Files:** {len(sections)}",
        "",
    ]

    if vision_ok:
        lines.append("## Vision-Extracted Pages")
        lines.append(f"Pages processed at {VISION_DPI} DPI via Gemini Vision: `{', '.join(str(p) for p in vision_ok)}`")
        lines.append("")

    lines.append("## Skipped Scanned / Diagram Pages")
    if skipped:
        lines.append(
            f"The following **{len(skipped)}** page(s) had fewer than {SCANNED_CHAR_THRESHOLD} text characters "
            "and were not extracted via Vision:"
        )
        lines.append("")
        lines.append("| Page # | Extracted Chars | Reason |")
        lines.append("| :---: | :---: | :--- |")
        for item in skipped:
            reason_safe = str(item["reason"]).replace("|", "\\|")
            lines.append(f"| {item['page']} | {item['chars']} | {reason_safe} |")
        lines.append("")
        lines.append("### How to Extract Skipped Visual Pages")
        lines.append("```powershell")
        lines.append(
            f'.\\.venv\\Scripts\\python.exe engines\\book_factory\\book_to_skill.py --file "{file_path}" --vision-pages 20'
        )
        lines.append("```")
        lines.append("")
    else:
        lines.append("None — all pages were extracted cleanly.")
        lines.append("")

    lines.append("## Complete Topic Reference Manifest")
    lines.append("| # | Section Title | Reference File | Characters |")
    lines.append("| :-: | :--- | :--- | :-: |")
    for idx, (fname, title, body) in enumerate(sections, 1):
        safe_title = title.replace("|", "\\|")
        lines.append(f"| {idx} | {safe_title} | `references/{fname}.md` | {len(body)} |")
    lines.append("")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def build_skill(
    file_path: Path,
    vision_pages: int = 0,
    skills_dir: Path | None = None,
) -> dict[str, Any]:
    target_skills_dir = skills_dir or SKILLS_DIR
    slug = slugify(file_path.stem)
    skill_dir = target_skills_dir / f"book-{slug}"
    ref_dir = skill_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)

    # Clear stale reference markdown files when rebuilding the same book
    for stale in ref_dir.glob("*.md"):
        stale.unlink(missing_ok=True)

    extracted = parse_file(file_path, vision_pages=vision_pages)
    sections = split_into_sections(extracted["markdown"])

    for filename, _title, body in sections:
        (ref_dir / f"{filename}.md").write_text(body, encoding="utf-8")

    report_path = _write_verification_report(
        skill_dir=skill_dir,
        file_path=file_path,
        slug=slug,
        extracted=extracted,
        sections=sections,
        vision_pages_arg=vision_pages,
    )

    skipped_count = len(extracted["skipped_pages"])
    vision_count = len(extracted["vision_extracted_pages"])
    flagged_count = len(extracted["flagged_pages"])

    index_lines = [
        "---",
        f"name: book-{slug}",
        f"description: Architectural reference skill extracted from '{file_path.name}'. Load ONLY the exact topic needed from references/.",
        "---",
        "",
        f"# Reference Book: {file_path.stem}",
        "",
        "## Extraction Summary",
        f"- **Source:** `{file_path.name}` ({extracted['extractor']})",
        f"- **Topic Files:** {len(sections)} files in `references/`",
        f"- **Scanned/Diagram Pages:** {flagged_count} detected | {vision_count} vision-extracted | {skipped_count} skipped",
        "- **Verification Audit:** See `verification_report.md` for full manifest and skipped-page log.",
        "",
        "## Chapter / Topic Index (Load On-Demand Only)",
    ]

    # Enforce compact SKILL.md strictly < 150 lines
    reserved_footer_lines = 4
    max_entries = max(1, MAX_SKILL_MD_LINES - len(index_lines) - reserved_footer_lines)
    listed_sections = sections[:max_entries]
    for filename, title, _body in listed_sections:
        clean_title = re.sub(r"\s+", " ", title).strip()
        index_lines.append(f"- **{clean_title}** -> `references/{filename}.md`")

    if len(sections) > len(listed_sections):
        remaining = len(sections) - len(listed_sections)
        index_lines.append("")
        index_lines.append(
            f"> _+{remaining} additional topic files indexed in `verification_report.md` to keep `SKILL.md` compact (< 150 lines)._"
        )

    skill_md_path = skill_dir / "SKILL.md"
    skill_md_path.write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    try:
        rel_dir = str(skill_dir.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        rel_dir = str(skill_dir)

    print(
        f"  OK: Created {rel_dir}/ "
        f"({len(sections)} ref files, SKILL.md={len(index_lines)} lines, "
        f"flagged={flagged_count}, vision={vision_count}, skipped={skipped_count})"
    )

    return {
        "slug": f"book-{slug}",
        "skill_dir": str(skill_dir),
        "skill_md": str(skill_md_path),
        "skill_md_lines": len(index_lines),
        "verification_report": str(report_path),
        "sections_count": len(sections),
        "total_pages": extracted["total_pages"],
        "text_pages": extracted["text_pages"],
        "flagged_pages_count": flagged_count,
        "vision_extracted_count": vision_count,
        "skipped_pages_count": skipped_count,
    }


def _resolve_book_file(raw_arg: str) -> Path:
    p = Path(raw_arg)
    candidates = [p, ROOT / raw_arg, RAW_DIR / raw_arg]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand.resolve()
    raise FileNotFoundError(f"Book file not found: '{raw_arg}' (searched direct path, workspace root, and vault/raw_books/)")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="ARCH-OFFICE-OS Lightweight Vision-Capable Book-to-Skill Factory"
    )
    parser.add_argument(
        "--file",
        dest="file_path",
        default="",
        help="Process a single specific book file (path or filename in vault/raw_books/) instead of all books.",
    )
    parser.add_argument(
        "--vision-pages",
        dest="vision_pages",
        type=int,
        default=0,
        help="Max flagged scanned/diagram PDF pages (< 80 chars) to render at 150 DPI and extract via Gemini Vision (default: 0).",
    )
    args = parser.parse_args()

    vision_pages = max(0, int(args.vision_pages))

    if args.file_path.strip():
        try:
            target = _resolve_book_file(args.file_path.strip())
        except FileNotFoundError as exc:
            print(f"ERROR: {exc}")
            sys.exit(1)
        books = [target]
    else:
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        books = sorted(
            p for p in RAW_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
        )
        if not books:
            print(f"No books found in {RAW_DIR}. Drop PDF/DOCX/PPTX/XLSX/MD files there and re-run.")
            return

    for book in books:
        try:
            build_skill(book, vision_pages=vision_pages)
        except Exception as exc:
            print(f"ERROR processing '{book.name}': {exc}")
            sys.exit(1)


if __name__ == "__main__":
    main()
