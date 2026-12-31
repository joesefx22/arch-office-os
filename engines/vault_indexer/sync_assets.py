import json
from datetime import datetime
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_FILE = ROOT / "vault" / "assets_index.json"


def _load_existing_polyhaven() -> dict:
    if OUT_FILE.exists():
        try:
            old = json.loads(OUT_FILE.read_text(encoding="utf-8"))
            ph = old.get("polyhaven")
            if isinstance(ph, dict) and sum(len(v) for v in ph.values() if isinstance(v, list)) > 0:
                return ph
        except Exception:
            pass
    return {"textures": [], "hdris": [], "models": []}


def fetch_polyhaven():
    headers = {"User-Agent": "arch-office-os/2.0 (local architectural indexer)"}
    cached = _load_existing_polyhaven()
    catalog = {"textures": [], "hdris": [], "models": []}
    for asset_type in catalog.keys():
        try:
            r = requests.get(f"https://api.polyhaven.com/assets?t={asset_type}", headers=headers, timeout=30)
            r.raise_for_status()
            data = r.json()
            for asset_id, info in sorted(data.items()):
                catalog[asset_type].append({
                    "id": asset_id,
                    "name": info.get("name", asset_id),
                    "categories": info.get("categories", []),
                    "tags": info.get("tags", []),
                    "url": f"https://polyhaven.com/a/{asset_id}",
                })
            print(f"  [Poly Haven] Synced {len(catalog[asset_type])} {asset_type}")
        except Exception as e:
            fallback = cached.get(asset_type, [])
            catalog[asset_type] = fallback
            print(f"  [Poly Haven Warning] Failed {asset_type}: {e} (kept {len(fallback)} cached)")
    return catalog


def index_local_dir(rel_path: str, exts: set, include_preview: bool = False):
    folder = ROOT / rel_path
    items = []
    if folder.exists():
        for p in sorted(folder.rglob("*")):
            if p.is_file() and p.suffix.lower() in exts:
                entry = {
                    "name": p.stem,
                    "category": p.parent.name if p.parent != folder else "general",
                    "ext": p.suffix.lower(),
                    "path": str(p.relative_to(ROOT)).replace("\\", "/"),
                }
                if include_preview:
                    preview = p.with_name(f"{p.stem}_preview.png")
                    if preview.exists():
                        entry["preview_png"] = str(preview.relative_to(ROOT)).replace("\\", "/")
                items.append(entry)
    return items


def main():
    index = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "polyhaven": fetch_polyhaven(),
        "local_cad_blocks": index_local_dir("vault/blocks_cad", {".dwg", ".dxf"}),
        "local_revit_families": index_local_dir("vault/families_revit", {".rfa", ".rvt"}),
        "local_shop_details": index_local_dir("vault/shop_details", {".dwg", ".dxf", ".pdf"}, include_preview=True),
    }
    OUT_FILE.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ph_total = sum(len(v) for v in index["polyhaven"].values())
    print(
        f"OK: Saved vault/assets_index.json "
        f"({ph_total} Poly Haven assets + {len(index['local_cad_blocks'])} CAD blocks + "
        f"{len(index['local_shop_details'])} shop details)."
    )


if __name__ == "__main__":
    main()
