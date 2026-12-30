import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "vault" / "raw_books"
SKILLS_DIR = ROOT / ".agent" / "skills"

def slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug or "arch-book"

def parse_file(file_path: Path) -> str:
    try:
        from docling.document_converter import DocumentConverter
        print(f"  [Docling] Parsing {file_path.name}...")
        return DocumentConverter().convert(str(file_path)).document.export_to_markdown()
    except ImportError:
        pass
    except Exception as e:
        print(f"  [Docling Warning] {e} -> falling back to MarkItDown")

    try:
        from markitdown import MarkItDown
        print(f"  [MarkItDown] Parsing {file_path.name}...")
        return MarkItDown().convert(str(file_path)).text_content
    except ImportError:
        print("ERROR: Install requirements first -> pip install -r engines/book_factory/requirements.txt")
        sys.exit(1)

def split_into_sections(md_text: str, max_chars: int = 12000):
    parts = re.split(r"(?m)^(#{1,2}\s+.+)$", md_text)
    sections, current_title, current_buf = [], "00-overview", []
    for part in parts:
        if re.match(r"^#{1,2}\s+", part):
            if current_buf:
                sections.append((current_title, "\n".join(current_buf).strip()))
            current_title = part.lstrip("#").strip()
            current_buf = [part]
        else:
            current_buf.append(part)
    if current_buf:
        sections.append((current_title, "\n".join(current_buf).strip()))

    final_sections = []
    for idx, (title, body) in enumerate(sections, 1):
        if len(body) <= max_chars:
            final_sections.append((f"{idx:02d}-{slugify(title)[:40]}", title, body))
        else:
            for chunk_i in range(0, len(body), max_chars):
                p = (chunk_i // max_chars) + 1
                final_sections.append((f"{idx:02d}-p{p}-{slugify(title)[:30]}", f"{title} (Part {p})", body[chunk_i:chunk_i+max_chars]))
    return final_sections

def build_skill(file_path: Path):
    slug = slugify(file_path.stem)
    skill_dir = SKILLS_DIR / f"book-{slug}"
    ref_dir = skill_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)

    sections = split_into_sections(parse_file(file_path))
    index_lines = [
        "---",
        f"name: book-{slug}",
        f"description: Reference skill from '{file_path.name}'. Load ONLY the exact topic needed from references/.",
        "---",
        "",
        f"# Reference Book: {file_path.stem}",
        "",
        "## Chapter / Section Index",
    ]
    for filename, title, body in sections:
        (ref_dir / f"{filename}.md").write_text(body, encoding="utf-8")
        index_lines.append(f"- **{title}** -> `references/{filename}.md`")

    (skill_dir / "SKILL.md").write_text("\n".join(index_lines), encoding="utf-8")
    print(f"  OK: Created .agent/skills/book-{slug}/ ({len(sections)} files)")

def main():
    books = [p for p in RAW_DIR.iterdir() if p.suffix.lower() in {".pdf", ".docx", ".pptx", ".md", ".txt"}]
    if not books:
        print(f"No books found in {RAW_DIR}. Drop PDF/DOCX files there and re-run.")
        return
    for b in books:
        build_skill(b)

if __name__ == "__main__":
    main()