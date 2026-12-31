"""
ARCH-OFFICE-OS Client Presentation Engine:
Auto-builds BOTH:
  1) Architectural PowerPoint deck (.pptx) via python-pptx
  2) Print-ready RTL Arabic HTML Portfolio (Ctrl+P -> Save as PDF)
Pulls project metadata, room schedule, BOQ summary, paint palette, and renders/previews.
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent.parent
PAINTS_JSON = ROOT / "vault" / "databases" / "paints_colors.json"

def collect_images(project_dir: Path):
    imgs = []
    for sub in ("04_renders", "05_working_drawings", "01_analysis"):
        d = project_dir / sub
        if d.exists():
            for p in sorted(d.rglob("*")):
                if p.suffix.lower() in {".png", ".jpg", ".jpeg"} and not p.name.startswith("critique_"):
                    imgs.append(p)
    return imgs[:8]

def build_pptx(project_dir: Path, boq: dict, rooms: list, paints: list, images: list) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    bg_dark = RGBColor(18, 22, 28)
    bg_warm = RGBColor(246, 243, 237)
    accent = RGBColor(196, 149, 98)
    ink = RGBColor(28, 34, 42)
    white = RGBColor(245, 245, 242)

    def set_bg(slide, color):
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = color

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, bg_dark)
    tb = s1.shapes.add_textbox(Inches(1.0), Inches(2.1), Inches(11.0), Inches(1.5))
    tf = tb.text_frame
    p = tf.paragraphs[0]
    p.text = boq.get("project_title", project_dir.name).upper()
    p.font.size = Pt(42)
    p.font.bold = True
    p.font.color.rgb = accent

    p2 = tf.add_paragraph()
    p2.text = f"Architectural Design, Specifications & Cost Proposal  |  Style: {boq.get('style', 'Contemporary')}"
    p2.font.size = Pt(18)
    p2.font.color.rgb = white

    p3 = tf.add_paragraph()
    p3.text = f"Prepared by ARCH-OFFICE-OS  •  {datetime.now().strftime('%Y-%m-%d')}"
    p3.font.size = Pt(13)
    p3.font.color.rgb = RGBColor(160, 168, 178)

    # Slide 2: Program & Budget Overview
    s2 = prs.slides.add_slide(blank)
    set_bg(s2, bg_warm)
    t2 = s2.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.5), Inches(0.8))
    t2.text_frame.paragraphs[0].text = "PROJECT OVERVIEW & ESTIMATED BUDGET"
    t2.text_frame.paragraphs[0].font.size = Pt(26)
    t2.text_frame.paragraphs[0].font.bold = True
    t2.text_frame.paragraphs[0].font.color.rgb = ink

    body2 = s2.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(5.8), Inches(5.0))
    bf = body2.text_frame
    bf.word_wrap = True
    kpis = [
        f"Total Area: {boq.get('total_area_m2', 0)} m2",
        f"Direct Finishing Cost: {boq.get('direct_cost_egp', 0):,.0f} EGP",
        f"Supervision & Contingency (10%): {boq.get('supervision_10pct_egp', 0):,.0f} EGP",
        f"GRAND TOTAL BUDGET: {boq.get('grand_total_egp', 0):,.0f} EGP",
        f"Average Cost / m2: {boq.get('cost_per_m2_egp', 0):,.0f} EGP/m2",
    ]
    for i, line in enumerate(kpis):
        par = bf.paragraphs[0] if i == 0 else bf.add_paragraph()
        par.text = f"•  {line}"
        par.font.size = Pt(17 if "GRAND" not in line else 20)
        par.font.bold = "GRAND" in line
        par.font.color.rgb = ink if "GRAND" not in line else RGBColor(145, 92, 38)
        par.space_after = Pt(12)

    rooms_box = s2.shapes.add_textbox(Inches(7.0), Inches(1.6), Inches(5.5), Inches(5.0))
    rf = rooms_box.text_frame
    rf.word_wrap = True
    rhead = rf.paragraphs[0]
    rhead.text = "Spatial Program (Room Schedule)"
    rhead.font.size = Pt(18)
    rhead.font.bold = True
    rhead.font.color.rgb = ink
    for rm in rooms[:8]:
        area = round(float(rm["length_m"]) * float(rm["width_m"]), 1)
        rp = rf.add_paragraph()
        rp.text = f"– {rm['name']}: {rm['length_m']}m x {rm['width_m']}m ({area} m2)"
        rp.font.size = Pt(14)
        rp.font.color.rgb = ink
        rp.space_after = Pt(6)

    # Slide 3: Palette & Paint System
    s3 = prs.slides.add_slide(blank)
    set_bg(s3, bg_warm)
    t3 = s3.shapes.add_textbox(Inches(0.8), Inches(0.6), Inches(11.5), Inches(0.8))
    t3.text_frame.paragraphs[0].text = "MATERIAL & COLOR PALETTE (60-30-10 RULE)"
    t3.text_frame.paragraphs[0].font.size = Pt(26)
    t3.text_frame.paragraphs[0].font.bold = True
    t3.text_frame.paragraphs[0].font.color.rgb = ink

    for idx, swatch in enumerate(paints[:5]):
        x = Inches(0.8 + idx * 2.35)
        hex_c = swatch.get("hex", "#E5DFD3").lstrip("#")
        rgb = RGBColor(int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16))
        box = s3.shapes.add_shape(1, x, Inches(2.0), Inches(2.1), Inches(2.6))
        box.fill.solid()
        box.fill.fore_color.rgb = rgb
        cap = s3.shapes.add_textbox(x, Inches(4.75), Inches(2.1), Inches(1.2))
        cf = cap.text_frame
        cf.word_wrap = True
        cp = cf.paragraphs[0]
        cp.text = f"{swatch['brand']} {swatch['code']}\n{swatch['name']}\n{swatch['best_kelvin']}"
        cp.font.size = Pt(12)
        cp.font.color.rgb = ink

    # Slide 4+: Visual Renders / Previews (if any)
    for img in images[:4]:
        si = prs.slides.add_slide(blank)
        set_bg(si, bg_dark)
        cap = si.shapes.add_textbox(Inches(0.7), Inches(0.35), Inches(11.8), Inches(0.5))
        cap.text_frame.paragraphs[0].text = f"VISUAL PREVIEW — {img.stem}"
        cap.text_frame.paragraphs[0].font.size = Pt(18)
        cap.text_frame.paragraphs[0].font.color.rgb = accent
        si.shapes.add_picture(str(img), Inches(1.0), Inches(1.0), height=Inches(5.9))

    out_pptx = project_dir / "06_boq_delivery" / f"Client_Presentation_{project_dir.name}.pptx"
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_pptx))
    return out_pptx

def build_html_pdf_ready(project_dir: Path, boq: dict, rooms: list, paints: list, images: list) -> Path:
    out_dir = project_dir / "06_boq_delivery"
    out_html = out_dir / f"Client_Presentation_{project_dir.name}.html"

    rooms_rows = "".join(
        f"<tr><td>{r['name']}</td><td>{r['length_m']} × {r['width_m']} م</td><td>{round(float(r['length_m'])*float(r['width_m']),1)} م²</td><td>{r.get('elec_points',8)}</td></tr>"
        for r in rooms
    )
    swatches_html = "".join(
        f"<div class='swatch'><div class='color' style='background:{p['hex']}'></div><b>{p['brand']} {p['code']}</b><small>{p['name']} ({p['best_kelvin']})</small></div>"
        for p in paints[:5]
    )
    imgs_html = "".join(
        f"<figure><img src='../{img.relative_to(project_dir).as_posix()}' /><figcaption>{img.stem}</figcaption></figure>"
        for img in images[:6]
    ) or "<p class='muted'>أضف لقطات الريندر في 04_renders/ ثم أعد تشغيل المحرك لظهورها هنا تلقائياً.</p>"

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<title>عرض المشروع — {boq.get('project_title', project_dir.name)}</title>
<style>
  @page {{ size: A4 landscape; margin: 14mm; }}
  body {{ font-family: "Segoe UI", Tahoma, sans-serif; background:#f7f5f0; color:#1c222a; margin:0; padding:28px; }}
  .page {{ background:#fff; border-radius:12px; padding:32px; margin-bottom:24px; box-shadow:0 4px 20px rgba(0,0,0,.06); page-break-after:always; }}
  .cover {{ background:#12161c; color:#f5f5f2; padding:64px 48px; }}
  .cover h1 {{ color:#d4a373; font-size:38px; margin:0 0 12px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:14px; margin:20px 0; }}
  .kpi {{ background:#f6f3ed; border-right:4px solid #d4a373; padding:14px; border-radius:8px; }}
  .kpi b {{ display:block; font-size:20px; margin-top:6px; }}
  table {{ width:100%; border-collapse:collapse; margin-top:14px; }}
  th, td {{ border:1px solid #e2ddd3; padding:10px; text-align:right; }}
  th {{ background:#1f2937; color:#fff; }}
  .swatches {{ display:flex; gap:14px; flex-wrap:wrap; margin-top:16px; }}
  .swatch {{ width:160px; border:1px solid #e2ddd3; border-radius:8px; overflow:hidden; text-align:center; padding-bottom:10px; }}
  .swatch .color {{ height:95px; margin-bottom:8px; }}
  .swatch small {{ display:block; color:#64748b; font-size:12px; }}
  .gallery {{ display:grid; grid-template-columns:repeat(2,1fr); gap:14px; }}
  .gallery img {{ width:100%; border-radius:8px; border:1px solid #ddd; }}
  .muted {{ color:#64748b; }}
  @media print {{ body {{ background:#fff; padding:0; }} .page {{ box-shadow:none; margin:0; }} }}
</style>
</head>
<body>
  <section class="page cover">
    <p>ARCH-OFFICE-OS • عرض فني ومالي متكامل</p>
    <h1>{boq.get('project_title', project_dir.name)}</h1>
    <p>الطراز المعتمد: <b>{boq.get('style', 'معاصر')}</b> | التاريخ: {datetime.now().strftime('%Y-%m-%d')}</p>
    <p style="margin-top:40px;color:#94a3b8;">للحفظ كملف PDF احترافي: اضغط Ctrl + P واختر Save as PDF</p>
  </section>

  <section class="page">
    <h2>1. ملخص المساحات والميزانية التقديرية</h2>
    <div class="kpis">
      <div class="kpi"><span>المساحة الإجمالية</span><b>{boq.get('total_area_m2', 0)} م²</b></div>
      <div class="kpi"><span>التكلفة المباشرة</span><b>{boq.get('direct_cost_egp', 0):,.0f} ج.م</b></div>
      <div class="kpi"><span>الإجمالي شامل 10% إشراف</span><b>{boq.get('grand_total_egp', 0):,.0f} ج.م</b></div>
      <div class="kpi"><span>متوسط تكلفة المتر</span><b>{boq.get('cost_per_m2_egp', 0):,.0f} ج.م/م²</b></div>
    </div>
    <table>
      <thead><tr><th>الفراغ</th><th>الأبعاد</th><th>المساحة</th><th>نقاط الكهرباء</th></tr></thead>
      <tbody>{rooms_rows}</tbody>
    </table>
  </section>

  <section class="page">
    <h2>2. باليتة الألوان والدهانات المعتمدة (قاعدة 60-30-10)</h2>
    <div class="swatches">{swatches_html}</div>
  </section>

  <section class="page">
    <h2>3. اللقطات البصرية والمعاينات المعمارية</h2>
    <div class="gallery">{imgs_html}</div>
  </section>
</body>
</html>"""
    out_html.write_text(html, encoding="utf-8")
    return out_html

def main():
    if len(sys.argv) < 2:
        print("Usage: python engines/presentation_engine/build_presentation.py projects/<project_name>")
        sys.exit(1)
    pdir = Path(sys.argv[1])
    boq_file = pdir / "06_boq_delivery" / "boq_summary.json"
    rooms_file = pdir / "06_boq_delivery" / "rooms_spec.json"

    boq = json.loads(boq_file.read_text(encoding="utf-8")) if boq_file.exists() else {"project_title": pdir.name}
    rooms = []
    if rooms_file.exists():
        rdata = json.loads(rooms_file.read_text(encoding="utf-8"))
        if rdata.get("rooms"):
            rooms = rdata["rooms"]
        elif rdata.get("floors"):
            for fl in rdata["floors"]:
                fl_lbl = fl.get("label") or fl.get("floor_id") or ""
                for rm in fl.get("rooms", []):
                    item = dict(rm)
                    item["name"] = f"{fl_lbl} — {rm['name']}" if fl_lbl else rm["name"]
                    item.setdefault("length_m", rm.get("w", 3.0))
                    item.setdefault("width_m", rm.get("h", 3.0))
                    rooms.append(item)
    paints = json.loads(PAINTS_JSON.read_text(encoding="utf-8")).get("local_popular_palettes", []) if PAINTS_JSON.exists() else []
    images = collect_images(pdir)

    pptx_path = build_pptx(pdir, boq, rooms, paints, images)
    html_path = build_html_pdf_ready(pdir, boq, rooms, paints, images)
    print(f"OK: Presentation ready -> {pptx_path.name} & {html_path.name}")

if __name__ == "__main__":
    main()