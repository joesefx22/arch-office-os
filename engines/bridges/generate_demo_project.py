"""
Generates a complete realistic architectural stress-test project:
  projects/demo_cairo_apt_140m/
Includes:
  - Real multi-layer AutoCAD DXF floor plan (00_inbox/existing_plan_140m.dxf)
  - Architect's supervision brief (00_inbox/architect_notes.md)
  - Accurate rooms_spec.json synchronized with the DXF geometry
  - 3 high-res architectural mood/concept visual plates (04_renders/) to test Video + Presentation
"""
import json
import shutil
from pathlib import Path
import ezdxf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
PROJ = ROOT / "projects" / "demo_cairo_apt_140m"

ROOMS = [
    # (name, x, y, w, h, floor_code, ceiling_code, doors, win_m2, elec, wet)
    ("Reception & Dining", 0.0, 0.0, 8.0, 4.8, "FLR-01", "GYP-01", 2, 5.2, 24, False),
    ("Kitchen",            8.0, 0.0, 4.0, 3.2, "FLR-01", "GYP-02", 1, 1.8, 16, True),
    ("Guest WC",           8.0, 3.2, 4.0, 1.6, "FLR-01", "GYP-02", 1, 0.5, 5,  True),
    ("Corridor",           0.0, 4.8, 12.0, 1.4, "FLR-01", "GYP-01", 0, 0.0, 6,  False),
    ("Master Bedroom",     0.0, 6.2, 5.0, 4.6, "FLR-02", "GYP-01", 1, 3.0, 14, False),
    ("Bedroom 2",          5.0, 6.2, 4.2, 4.6, "FLR-02", "GYP-01", 1, 2.4, 12, False),
    ("Main Bathroom",      9.2, 6.2, 2.8, 4.6, "FLR-01", "GYP-02", 1, 0.8, 8,  True),
]

def build_dxf(path: Path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6  # Meters
    for name, color in [("A-WALL", 7), ("A-DOOR", 30), ("A-WIND", 4), ("A-TEXT", 2), ("A-DIMS", 1), ("A-FURN", 8)]:
        if name not in doc.layers:
            doc.layers.add(name, color=color)

    msp = doc.modelspace()
    # Outer boundary
    msp.add_lwpolyline([(0, 0), (12, 0), (12, 10.8), (0, 10.8)], close=True, dxfattribs={"layer": "A-WALL", "lineweight": 50})

    for name, x, y, w, h, *_ in ROOMS:
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "A-WALL"})
        # Window symbol on outer north/south walls
        if y == 0.0 or (y + h) >= 10.7:
            wy = y if y == 0.0 else (y + h)
            msp.add_line((x + w * 0.25, wy), (x + w * 0.75, wy), dxfattribs={"layer": "A-WIND", "lineweight": 70})
        # Door opening arc on corridor side
        if name != "Corridor":
            dy = 4.8 if y < 4.8 else 6.2
            msp.add_line((x + 0.5, dy), (x + 1.4, dy), dxfattribs={"layer": "A-DOOR"})
        # Room label & area
        area = round(w * h, 1)
        msp.add_text(f"{name} ({area} m2)", dxfattribs={"layer": "A-TEXT", "height": 0.28, "insert": (x + 0.35, y + h * 0.5)})

    doc.saveas(str(path))

def load_font(size: int):
    for fpath in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if Path(fpath).exists():
            return ImageFont.truetype(fpath, size)
    return ImageFont.load_default()

def build_concept_plate(out_path: Path, title: str, subtitle: str, palette: list, specs: list):
    img = Image.new("RGB", (1920, 1080), "#14181F")
    draw = ImageDraw.Draw(img)

    # Header bar
    draw.rectangle([0, 0, 1920, 150], fill="#1C222D")
    draw.rectangle([0, 146, 1920, 152], fill="#D4A373")
    draw.text((80, 38), title, fill="#F5F3EE", font=load_font(48))
    draw.text((80, 98), subtitle, fill="#D4A373", font=load_font(26))

    # Color & material blocks
    for i, (hex_c, label) in enumerate(palette):
        x0 = 80 + i * 355
        draw.rectangle([x0, 220, x0 + 325, 620], fill=hex_c, outline="#384152", width=3)
        draw.rectangle([x0, 620, x0 + 325, 690], fill="#1C222D")
        draw.text((x0 + 18, 642), label, fill="#E6EDF3", font=load_font(22))

    # Architectural specification strip
    draw.rectangle([80, 745, 1840, 1010], fill="#1C222D", outline="#2E3646", width=2)
    draw.text((115, 770), "ARCHITECTURAL & LIGHTING SPECIFICATIONS (ARCH-OFFICE-OS):", fill="#D4A373", font=load_font(26))
    for idx, line in enumerate(specs):
        draw.text((115, 822 + idx * 42), f"•  {line}", fill="#E6EDF3", font=load_font(24))

    img.save(out_path, "PNG")

def main():
    if PROJ.exists():
        shutil.rmtree(PROJ)
    shutil.copytree(ROOT / "projects" / "00_template_project", PROJ)

    # 1. Real DXF plan
    build_dxf(PROJ / "00_inbox" / "existing_plan_140m.dxf")

    # 2. Architect Brief
    (PROJ / "00_inbox" / "architect_notes.md").write_text(
        """# ملخص المشروع — شقة سكنية 140 م² (القاهرة)
- **الطراز المطلوب:** Warm Minimalism مع لمسة Japandi دافئة.
- **الهدف:** تشطيب كامل عالي الجودة بميزانية متوازنة وتقليل الهالك.
- **الإضاءة:** 3000K للريسبشن، 2700K لغرف النوم، 4000K للمطبخ، بدون أي إضاءة 6500K.
- **ملاحظات خاصة:** الالتزام بعرض ممر 140 سم، أبواب غرف 90 سم، وحمام 80 سم، واستخدام جبسون بورد أخضر مقاوم للرطوبة في المطبخ والحمامات.
""",
        encoding="utf-8",
    )

    # 3. Synchronized rooms_spec.json
    spec = {
        "project_title": "Cairo 140m2 Apartment — Warm Minimalist Japandi",
        "style": "Warm Minimalism / Japandi",
        "ceiling_height_m": 2.95,
        "extra_new_brick_wall_m2": 12.0,
        "rooms": [
            {
                "name": r[0], "length_m": r[3], "width_m": r[4],
                "floor_code": r[5], "ceiling_code": r[6],
                "doors_count": r[7], "windows_area_m2": r[8],
                "elec_points": r[9], "wet_area": r[10],
            }
            for r in ROOMS
        ],
    }
    (PROJ / "06_boq_delivery" / "rooms_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    # 4. Three visual concept boards in 04_renders/ (for Presentation + FFmpeg Walkthrough Video)
    rdir = PROJ / "04_renders"
    build_concept_plate(
        rdir / "01_reception_warm_minimal.png",
        "ZONE 01 — RECEPTION & DINING (38.4 m2)",
        "Warm Minimalism  |  60-30-10 Palette  |  3000K Trimless Magnetic Track",
        [("#F1ECE1", "Jotun 1622 Cotton Ball (60%)"), ("#C8B8A2", "Jotun 12075 Soothing Beige"), ("#A68966", "Natural Fluted Oak (30%)"), ("#D7CFC2", "60x120 Matte Porcelain"), ("#2A2C30", "Matte Black Accent (10%)")],
        [
            "Clearances verified: Dining pull-out >= 90cm | Sofa-to-table 45cm | Corridor 140cm",
            "Lighting: 3000K CRI>=90 trimless magnetic track + indirect ceiling shadow-gap cove",
            "Flooring: 60x120 matte porcelain (12% waste factor) with minimal 2mm grout joints",
        ],
    )
    build_concept_plate(
        rdir / "02_master_suite_japandi.png",
        "ZONE 02 — MASTER BEDROOM SUITE (23.0 m2)",
        "Japandi Calm  |  2700K Soft Ambient Lighting  |  Acoustic Warmth",
        [("#F4F4F0", "Jotun 9918 Classic White"), ("#DFD4C3", "Jotun 1519 Vanilla Latte"), ("#B89B72", "AC4 Oak HDF Parquet"), ("#8C857B", "Raw Linen Upholstery"), ("#4A5844", "Muted Olive Accent")],
        [
            "Ergonomics: 180x200 King bed + >=60cm side walkways + 90cm wardrobe clearance",
            "Lighting: 2700K warm indirect headboard cove + bedside pendants (zero glare over pillow)",
            "Electrical: Bedside sockets & two-way switches mounted at 65cm height",
        ],
    )
    build_concept_plate(
        rdir / "03_kitchen_and_wet_zones.png",
        "ZONE 03 — KITCHEN & BATHROOMS (Wet Areas)",
        "Functional Modern  |  4000K Task Lighting  |  Moisture-Resistant Specs",
        [("#F3EFE7", "Matte Warm White Cabinets"), ("#C5BEB2", "Washed Linen Wall Tone"), ("#9D8468", "Moisture-Resistant Green MDF"), ("#6E7175", "Quartz Worktop"), ("#2E343B", "Brushed Gunmetal Fixtures")],
        [
            "Ceiling: Knauf Green Moisture-Resistant Gypsum Board (10% waste factor)",
            "Kitchen Ergonomics: 90cm counter height, 60cm depth, 120cm working aisle",
            "Lighting: 4000K general + under-cabinet LED strip | Bathroom fixtures IP44-IP65",
        ],
    )
    print(f"OK: Realistic 140m2 stress-test project created at {PROJ}")

if __name__ == "__main__":
    main()