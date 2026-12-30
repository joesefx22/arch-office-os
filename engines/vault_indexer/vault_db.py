import base64
import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DB_PATH = ROOT / "vault" / "design_vault.db"
REFS_DIR = ROOT / "vault" / "design_refs"

STARTER_SEEDS = [
    ("Warm Japandi Master Bedroom", "Japandi", "Bedroom", "Light oak wood, limewash walls, raw linen, travertine", "#F1ECE1, #C8B8A2, #3A3632", "2700K indirect cove + paper pendant", "Low platform bed, 90cm clearances, zero high-gloss surfaces", "seed://japandi-bedroom"),
    ("Modern Warm Minimalist Reception", "Warm Minimalism", "Living/Reception", "60x120 matte porcelain, fluted walnut veneer, microcement", "#F4F4F0, #B5A898, #2B2B2B", "3000K trimless magnetic track + anti-glare spots", "Flush doors, hidden storage, 60-30-10 warm greige palette", "seed://minimal-reception"),
    ("Neoclassical Luxury Dining & Salon", "Neoclassical", "Reception/Dining", "Calacatta marble, herringbone oak parquet, brushed brass", "#F3EFE7, #8C7A6B, #B89B5E", "3000K contemporary chandelier + symmetrical wall sconces", "Balanced wall mouldings, strong visual symmetry axis", "seed://neoclassic-salon"),
    ("Contemporary Islamic Villa Courtyard", "Islamic Contemporary", "Villa/Courtyard", "Hashemi limestone, CNC wood mashrabiya, natural plaster", "#EAE0D0, #7A5C43, #2E5A5C", "2700K wall grazing highlighting mashrabiya shadows", "Climate-responsive shading, layered privacy, simplified arches", "seed://islamic-courtyard"),
    ("Industrial Loft Home Office", "Industrial", "Office/Studio", "Fair-faced concrete, exposed brick, matte black steel, cognac leather", "#A8A8A4, #8B4A32, #1F1F1F", "3000K-4000K black track + warm task desk lamp", "Exposed MEP ducts, balanced with warm wood desk to avoid cold feel", "seed://industrial-office"),
    ("Mediterranean Boho Terrace & Living", "Mediterranean Boho", "Living/Terrace", "Whitewash plaster, rattan, terracotta tiles, linen", "#FAF8F5, #C76D4F, #6E7F5B", "2700K woven pendants + natural daylight", "Rounded plaster edges, indoor-outdoor flow, rich greenery", "seed://med-boho-living"),
]

def load_env_key(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""

def get_conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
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
    for row in STARTER_SEEDS:
        cur = conn.execute("SELECT id FROM designs WHERE file_path = ?", (row[7],))
        if cur.fetchone() is None:
            c = conn.execute(
                "INSERT INTO designs (title, style, space_type, materials, palette, lighting, notes, file_path) VALUES (?,?,?,?,?,?,?,?)",
                row,
            )
            conn.execute(
                "INSERT INTO designs_fts (design_id, title, style, space_type, materials, palette, lighting, notes) VALUES (?,?,?,?,?,?,?,?)",
                (c.lastrowid, *row[:7]),
            )
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM designs").fetchone()[0]
    conn.close()
    print(f"OK: design_vault.db initialized ({total} design cards ready).")

def analyze_image_gemini(img_path: Path, api_key: str) -> dict:
    import requests
    ext = img_path.suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    prompt = (
        "Analyze this architectural/interior image and return ONLY valid JSON with keys: "
        "title, style, space_type, materials, palette, lighting, notes."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    payload = {"contents": [{"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": b64}}]}]}
    r = requests.post(url, json=payload, timeout=45)
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    start, end = text.find("{"), text.rfind("}") + 1
    return json.loads(text[start:end])

def ingest_folder():
    init_db()
    api_key = load_env_key("GEMINI_API_KEY")
    conn = get_conn()
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    images = [p for p in REFS_DIR.rglob("*") if p.suffix.lower() in exts]
    if not images:
        print(f"No reference images in {REFS_DIR}. Drop images (grouped by style folders) and re-run.")
        return

    added = 0
    for img in images:
        rel = str(img.relative_to(ROOT)).replace("\\", "/")
        if conn.execute("SELECT 1 FROM designs WHERE file_path = ?", (rel,)).fetchone():
            continue
        meta = None
        if api_key:
            try:
                meta = analyze_image_gemini(img, api_key)
                print(f"  [Vision] Indexed: {img.name}")
            except Exception as e:
                print(f"  [Vision fallback] {img.name}: {e}")
        if not meta:
            folder_tag = img.parent.name if img.parent != REFS_DIR else "General"
            meta = {
                "title": img.stem.replace("_", " ").replace("-", " ").title(),
                "style": folder_tag,
                "space_type": "Architectural Reference",
                "materials": "Pending visual analysis",
                "palette": "Pending",
                "lighting": "Pending",
                "notes": f"Imported from folder '{folder_tag}'",
            }
            print(f"  [Offline] Indexed: {img.name}")

        c = conn.execute(
            "INSERT INTO designs (title, style, space_type, materials, palette, lighting, notes, file_path) VALUES (?,?,?,?,?,?,?,?)",
            (meta.get("title"), meta.get("style"), meta.get("space_type"), str(meta.get("materials")), str(meta.get("palette")), str(meta.get("lighting")), str(meta.get("notes")), rel),
        )
        conn.execute(
            "INSERT INTO designs_fts (design_id, title, style, space_type, materials, palette, lighting, notes) VALUES (?,?,?,?,?,?,?,?)",
            (c.lastrowid, meta.get("title"), meta.get("style"), meta.get("space_type"), str(meta.get("materials")), str(meta.get("palette")), str(meta.get("lighting")), str(meta.get("notes"))),
        )
        added += 1
    conn.commit()
    conn.close()
    print(f"OK: Ingested {added} new design references.")

def search_vault(query: str, limit: int = 8):
    conn = get_conn()
    if not query.strip():
        rows = conn.execute("SELECT * FROM designs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    else:
        fts_q = " OR ".join(f'"{w}"*' for w in query.split() if w.strip())
        rows = conn.execute(
            """SELECT d.* FROM designs d
               JOIN designs_fts f ON d.id = f.design_id
               WHERE designs_fts MATCH ? LIMIT ?""",
            (fts_q, limit),
        ).fetchall()
    conn.close()
    results = [dict(r) for r in rows]
    print(json.dumps(results, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "init"
    if cmd == "init":
        init_db()
    elif cmd == "ingest":
        ingest_folder()
    elif cmd == "search":
        search_vault(" ".join(sys.argv[2:]))
    else:
        print("Usage: python vault_db.py [init|ingest|search <query>]")