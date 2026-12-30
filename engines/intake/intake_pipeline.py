"""
Multimodal Intake Engine:
Run: python engines/intake/intake_pipeline.py projects/<project_name>
Processes images, audio notes, DXF/DWG, PDF, videos (keyframes + extracted audio),
and text notes inside 00_inbox/ and outputs structured analysis + visual previews into 01_analysis/.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.intake.gemini_client import analyze_image, is_configured, transcribe_audio

MAX_VISION_IMAGES = 6
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".m4a"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi"}

AUDIO_TRANSCRIPTION_PROMPT = (
    "You are an architectural intake analyst transcribing a Principal Architect's site or client briefing voice note "
    "(Arabic, English, or mixed). Never invent dimensions or requirements not stated in the recording. "
    "Structure your response into 4 clear sections:\n"
    "1) Faithful Summary of Architect's Voice Notes\n"
    "2) Explicitly Mentioned Dimensions & Rooms (write 'None explicitly mentioned' if none)\n"
    "3) Site Defects & Constraints (structural columns, dampness, lighting, MEP, access, or code limits)\n"
    "4) Client Preferences (style direction, materials, color palette, lighting mood, budget cues, must-have/avoid items)"
)

IMAGE_VISION_PROMPT = (
    "You are an architectural intake Vision analyst inspecting an inbox site photo, reference image, or hand sketch. "
    "Be factual and concise; never invent dimensions not visible in the image. Return ONLY valid JSON with keys: "
    "image_kind ('site_photo'|'sketch'|'reference'|'drawing'), "
    "space_type, lighting_condition, existing_materials, defects_or_constraints, sketch_or_layout_notes."
)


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


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    winget_links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    if winget_links.exists():
        return str(winget_links)
    return ""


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


def process_image(img_path: Path, out_dir: Path, allow_vision: bool = True):
    from PIL import Image
    out_name = f"img_{img_path.stem}.jpg"
    preview_path = out_dir / out_name
    with Image.open(img_path) as im:
        w, h = im.size
        im_rgb = im.convert("RGB")
        im_rgb.thumbnail((1600, 1600))
        im_rgb.save(preview_path, "JPEG", quality=85)

    entry = {
        "file": img_path.name,
        "original_size": f"{w}x{h}",
        "preview": out_name,
    }

    if not allow_vision:
        entry["vision_analysis"] = {
            "status": f"skipped_quota_cap (max {MAX_VISION_IMAGES} images analyzed per run)"
        }
    elif not is_configured():
        entry["vision_analysis"] = {
            "status": "skipped_offline (GEMINI_API_KEY not configured)"
        }
    else:
        vision_res = analyze_image(preview_path, IMAGE_VISION_PROMPT, expect_json=True)
        entry["vision_analysis"] = vision_res if isinstance(vision_res, dict) else {"summary": str(vision_res)}

    return entry


def process_audio(audio_path: Path):
    size_kb = round(audio_path.stat().st_size / 1024, 1)
    if not is_configured():
        return {
            "file": audio_path.name,
            "size_kb": size_kb,
            "status": "skipped_offline",
            "transcript": "[Skipped: GEMINI_API_KEY not configured]",
        }
    transcript = transcribe_audio(audio_path, AUDIO_TRANSCRIPTION_PROMPT)
    status = "error" if transcript.startswith("[Gemini Audio error:") else "transcribed"
    return {
        "file": audio_path.name,
        "size_kb": size_kb,
        "status": status,
        "transcript": transcript,
    }


def process_video(vid_path: Path, out_dir: Path):
    ffmpeg = find_ffmpeg()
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
    has_audio = audio_out.exists() and audio_out.stat().st_size > 0

    audio_transcript = None
    if has_audio:
        if is_configured():
            audio_transcript = transcribe_audio(audio_out, AUDIO_TRANSCRIPTION_PROMPT)
        else:
            audio_transcript = "[Skipped: GEMINI_API_KEY not configured]"

    return {
        "file": vid_path.name,
        "keyframes_extracted": len(frames),
        "frames_folder": frames_dir.name,
        "audio_extracted": audio_out.name if has_audio else None,
        "audio_transcript": audio_transcript,
    }


def _format_vision_md(vision) -> list[str]:
    if not vision:
        return []
    if not isinstance(vision, dict):
        return [f"  - **تحليل Vision:** {vision}"]
    if "status" in vision:
        return [f"  - **تحليل Vision:** {vision['status']}"]
    if "error" in vision:
        return [f"  - **تحليل Vision (تعذّر):** {vision['error']}"]

    fields = [
        ("image_kind", "النوع"),
        ("space_type", "نوع الفراغ"),
        ("lighting_condition", "الإضاءة"),
        ("existing_materials", "الخامات الحالية"),
        ("defects_or_constraints", "العيوب / القيود"),
        ("sketch_or_layout_notes", "ملاحظات التوزيع / السكتش"),
    ]
    out = []
    for key, label in fields:
        val = vision.get(key)
        if val is not None and str(val).strip():
            if isinstance(val, (list, dict)):
                val = json.dumps(val, ensure_ascii=False)
            out.append(f"  - **{label}:** {val}")
    return out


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
        "audio_files": [],
        "videos": [],
        "notes": [],
        "warnings": [],
    }

    if not inbox.exists():
        summary["warnings"].append(f"Inbox folder not found: {inbox}")
        items = []
    else:
        items = sorted(inbox.iterdir())

    oda = find_oda_converter()
    vision_used = 0
    has_gemini_key = is_configured()

    for item in items:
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
            elif ext in IMAGE_EXTENSIONS:
                allow_vision = vision_used < MAX_VISION_IMAGES
                summary["images"].append(process_image(item, analysis, allow_vision=allow_vision))
                if allow_vision and has_gemini_key:
                    vision_used += 1
            elif ext in AUDIO_EXTENSIONS:
                summary["audio_files"].append(process_audio(item))
            elif ext in VIDEO_EXTENSIONS:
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
        (
            f"- **ملفات CAD:** {len(summary['cad_files'])} | **PDF:** {len(summary['pdfs'])} | "
            f"**صور:** {len(summary['images'])} | **ملفات صوت:** {len(summary['audio_files'])} | "
            f"**فيديوهات:** {len(summary['videos'])} | **ملاحظات:** {len(summary['notes'])}"
        ),
        "",
    ]
    if summary["notes"]:
        lines.append("## ملاحظات المهندس المشرف")
        for n in summary["notes"]:
            lines.append(f"### {n['file']}\n{n['content']}\n")
    if summary["audio_files"]:
        lines.append("## تفريغ الملاحظات الصوتية (Audio Transcripts)")
        for a in summary["audio_files"]:
            lines.append(f"### `{a['file']}` ({a['size_kb']} KB — {a['status']})")
            lines.append(a.get("transcript", ""))
            lines.append("")
    if summary["cad_files"]:
        lines.append("## بيانات لوحات CAD المستخرجة")
        for c in summary["cad_files"]:
            lines.append(f"- **{c['file']}**: {len(c['layers'])} Layers | {len(c['blocks'])} Block Types | Preview: `{c['preview_png']}`")
        lines.append("")
    if summary["images"]:
        lines.append("## الصور والسكتشات (Vision Analysis)")
        for im in summary["images"]:
            lines.append(f"- `{im['file']}` ({im['original_size']}) -> معاينة: `{im['preview']}`")
            lines.extend(_format_vision_md(im.get("vision_analysis")))
        lines.append("")
    if summary["videos"]:
        lines.append("## فيديوهات الموقع المستخرجة")
        for v in summary["videos"]:
            audio_tag = f" | صوت: `{v['audio_extracted']}`" if v.get("audio_extracted") else ""
            lines.append(f"- `{v['file']}` -> {v.get('keyframes_extracted', 0)} لقطة في `{v.get('frames_folder', '')}`{audio_tag}")
            if v.get("audio_transcript"):
                lines.append(f"### تفريغ صوت الفيديو: `{v.get('audio_extracted', v['file'])}`")
                lines.append(v["audio_transcript"])
                lines.append("")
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
