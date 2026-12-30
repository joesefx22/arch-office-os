"""
Multimodal Intake Engine:
Run: python engines/intake/intake_pipeline.py projects/<project_name>
Processes images, DXF/DWG, PDF, videos, and text notes inside 00_inbox/
and outputs structured analysis + visual previews into 01_analysis/.
"""
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

def find_oda_converter():
    candidates = [
        Path(r"C:\Program Files\ODA"),
        Path(r"C:\Program Files (x86)\ODA"),
    ]
    for base in candidates:
        if base.exists():
            for exe in base.rglob("ODAFileConverter.exe"):
                return exe
    return None

def process_dxf(dxf_path: Path, out_dir: Path):
    import ezdxf
    from ezdxf.math import area as poly_area

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    layers = sorted({e.dxf.layer for e in msp})
    entity_counts = {}
    blocks = {}
    texts = []
    closed_areas = []

    for e in msp:
        etype = e.dxftype()
        entity_counts[etype] = entity_counts.get(etype, 0) + 1
        if etype == "INSERT":
            bname = e.dxf.name
            blocks[bname] = blocks.get(bname, 0) + 1
        elif etype in ("TEXT", "MTEXT"):
            txt = e.dxf.text if etype == "TEXT" else e.text
            if txt and txt.strip():
                texts.append(txt.strip())
        elif etype == "LWPOLYLINE" and e.closed:
            try:
                pts = list(e.get_points("xy"))
                if len(pts) >= 3:
                    a = abs(poly_area(pts))
                    if a > 0.1:
                        closed_areas.append({"layer": e.dxf.layer, "area_units2": round(a, 2)})
            except Exception:
                pass

    # Export preview PNG headless via matplotlib
    preview_name = f"cad_{dxf_path.stem}.png"
    preview_path = out_dir / preview_name
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from ezdxf.addons.drawing import RenderContext, Frontend
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

        fig = plt.figure(figsize=(10, 8), dpi=150)
        ax = fig.add_axes([0, 0, 1, 1])
        ctx = RenderContext(doc)
        out = MatplotlibBackend(ax)
        Frontend(ctx, out).draw_layout(msp, finalize=True)
        fig.savefig(str(preview_path), dpi=150)
        plt.close(fig)
    except Exception as ex:
        preview_name = f"(preview failed: {ex})"

    return {
        "file": dxf_path.name,
        "layers": layers,
        "entity_counts": entity_counts,
        "blocks": blocks,
        "texts_sample": texts[:60],
        "closed_polylines_count": len(closed_areas),
        "closed_areas_top20": sorted(closed_areas, key=lambda x: x["area_units2"], reverse=True)[:20],
        "preview_png": preview_name,
    }

def process_pdf(pdf_path: Path, out_dir: Path):
    import fitz
    doc = fitz.open(str(pdf_path))
    pages_info = []
    full_text = []
    for i, page in enumerate(doc):
        txt = page.get_text("text").strip()
        if txt:
            full_text.append(f"--- Page {i+1} ---\n{txt}")
        if i < 6:  # Render first 6 pages as visual previews
            img_name = f"pdf_{pdf_path.stem}_p{i+1}.png"
            pix = page.get_pixmap(dpi=150)
            pix.save(str(out_dir / img_name))
            pages_info.append(img_name)
    doc.close()
    return {
        "file": pdf_path.name,
        "page_count": len(full_text) or len(pages_info),
        "preview_images": pages_info,
        "text_excerpt": "\n".join(full_text)[:4000],
    }

def process_image(img_path: Path, out_dir: Path):
    from PIL import Image
    out_name = f"img_{img_path.stem}.jpg"
    with Image.open(img_path) as im:
        w, h = im.size
        im_rgb = im.convert("RGB")
        im_rgb.thumbnail((1600, 1600))
        im_rgb.save(out_dir / out_name, "JPEG", quality=85)
    return {"file": img_path.name, "original_size": f"{w}x{h}", "preview": out_name}

def process_video(vid_path: Path, out_dir: Path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"file": vid_path.name, "status": "FFmpeg not in PATH yet (restart terminal after winget install)"}
    frames_dir = out_dir / f"video_{vid_path.stem}_frames"
    frames_dir.mkdir(exist_ok=True)
    # Extract 1 keyframe every 2 seconds (max 20 frames)
    subprocess.run(
        [ffmpeg, "-y", "-i", str(vid_path), "-vf", "fps=0.5,scale=1280:-1", "-frames:v", "20", str(frames_dir / "frame_%03d.jpg")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    audio_out = out_dir / f"video_{vid_path.stem}_audio.mp3"
    subprocess.run(
        [ffmpeg, "-y", "-i", str(vid_path), "-vn", "-q:a", "4", str(audio_out)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    frames = sorted(p.name for p in frames_dir.glob("*.jpg"))
    return {
        "file": vid_path.name,
        "keyframes_extracted": len(frames),
        "frames_folder": frames_dir.name,
        "audio_extracted": audio_out.name if audio_out.exists() else None,
    }

def run_intake(project_dir: Path):
    inbox = project_dir / "00_inbox"
    analysis = project_dir / "01_analysis"
    analysis.mkdir(parents=True, exist_ok=True)

    summary = {
        "project": project_dir.name,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "cad_files": [],
        "pdfs": [],
        "images": [],
        "videos": [],
        "notes": [],
        "warnings": [],
    }

    oda = find_oda_converter()

    for item in sorted(inbox.iterdir()):
        if item.name.startswith(".") or item.is_dir():
            continue
        ext = item.suffix.lower()
        try:
            if ext == ".dxf":
                summary["cad_files"].append(process_dxf(item, analysis))
            elif ext == ".dwg":
                if oda:
                    tmp_dxf_dir = analysis / "_converted_dxf"
                    tmp_dxf_dir.mkdir(exist_ok=True)
                    subprocess.run([str(oda), str(inbox), str(tmp_dxf_dir), "ACAD2018", "DXF", "0", "1", item.name], check=False)
                    conv = tmp_dxf_dir / f"{item.stem}.dxf"
                    if conv.exists():
                        summary["cad_files"].append(process_dxf(conv, analysis))
                    else:
                        summary["warnings"].append(f"ODA failed to convert {item.name}")
                else:
                    summary["warnings"].append(f"Found DWG '{item.name}'. Save as DXF or install free ODA File Converter for auto-parsing.")
            elif ext == ".pdf":
                summary["pdfs"].append(process_pdf(item, analysis))
            elif ext in {".jpg", ".jpeg", ".png", ".webp"}:
                summary["images"].append(process_image(item, analysis))
            elif ext in {".mp4", ".mov", ".mkv", ".avi"}:
                summary["videos"].append(process_video(item, analysis))
            elif ext in {".txt", ".md"}:
                summary["notes"].append({"file": item.name, "content": item.read_text(encoding="utf-8", errors="ignore")[:5000]})
        except Exception as e:
            summary["warnings"].append(f"Error processing {item.name}: {e}")

    (analysis / "plan_data.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    # Generate human & Antigravity readable report
    lines = [
        f"# تقرير الاستيعاب الشامل — {project_dir.name}",
        f"- **تاريخ المعالجة:** {summary['timestamp']}",
        f"- **ملفات CAD:** {len(summary['cad_files'])} | **PDF:** {len(summary['pdfs'])} | **صور:** {len(summary['images'])} | **فيديوهات:** {len(summary['videos'])} | **ملاحظات:** {len(summary['notes'])}",
        "",
    ]
    if summary["notes"]:
        lines.append("## ملاحظات المهندس المشرف")
        for n in summary["notes"]:
            lines.append(f"### {n['file']}\n{n['content']}\n")
    if summary["cad_files"]:
        lines.append("## بيانات لوحات CAD المستخرجة")
        for c in summary["cad_files"]:
            lines.append(f"- **{c['file']}**: {len(c['layers'])} Layers | {len(c['blocks'])} Block Types | Preview: `{c['preview_png']}`")
    if summary["images"]:
        lines.append("## الصور والسكتشات")
        for im in summary["images"]:
            lines.append(f"- `{im['file']}` ({im['original_size']}) -> معاينة: `{im['preview']}`")
    if summary["videos"]:
        lines.append("## فيديوهات الموقع المستخرجة")
        for v in summary["videos"]:
            lines.append(f"- `{v['file']}` -> {v.get('keyframes_extracted', 0)} لقطة في `{v.get('frames_folder', '')}`")
    if summary["warnings"]:
        lines.append("## تنبيهات")
        for w in summary["warnings"]:
            lines.append(f"- ⚠️ {w}")

    (analysis / "intake_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"OK: Intake complete for '{project_dir.name}'. Report saved to 01_analysis/intake_report.md")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python engines/intake/intake_pipeline.py projects/<project_name>")
        sys.exit(1)
    run_intake(Path(sys.argv[1]))