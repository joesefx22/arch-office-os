"""
ARCH-OFFICE-OS Hybrid Render & Video Router (0 EGP):
- prompt-pack : Builds architectural ComfyUI/Flow/HF prompt packs from style DNA + lighting DB
- critique    : Runs Gemini Vision self-critique on a render (verticals, shadows, materials, defects)
- video       : Stitches renders into a smooth 1080p MP4 client showcase video via local FFmpeg
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.intake.gemini_client import analyze_image, is_configured, load_env_key

WF_DIR = Path(__file__).resolve().parent / "workflows"

def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    winget_links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    if winget_links.exists():
        return str(winget_links)
    return ""

def cmd_prompt_pack(project_dir: Path, style: str, space: str, materials: str, lighting: str):
    out_dir = project_dir / "04_renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    wf1 = json.loads((WF_DIR / "01_moodboard.json").read_text(encoding="utf-8"))
    wf2 = json.loads((WF_DIR / "02_cad_to_render_controlnet.json").read_text(encoding="utf-8"))

    pos_concept = wf1["defaults"]["positive_template"].format(style=style, space=space, materials=materials, lighting=lighting)
    pos_cad = wf2["defaults"]["positive_template"].format(style=style, materials=materials, lighting=lighting)

    pack = {
        "style": style,
        "space": space,
        "materials": materials,
        "lighting": lighting,
        "concept_prompt": pos_concept,
        "cad_controlnet_prompt": pos_cad,
        "negative_prompt": wf1["defaults"]["negative"],
        "video_motion_prompt": f"Slow smooth architectural dolly-in camera movement through this {style} {space}, natural daylight shifting softly across {materials}, strictly parallel vertical lines, no morphing furniture, cinematic 24fps",
        "free_cloud_runners": [
            "engines/render_router/colab/colab_comfyui_arch.ipynb (Google Colab T4 Free GPU)",
            "engines/render_router/colab/colab_blender_cloud_render.ipynb (Cloud Cycles GPU)",
            "Hugging Face Spaces (FLUX / SDXL ControlNet / Wan Video free tier)",
        ],
    }
    out_file = out_dir / "render_prompt_pack.json"
    out_file.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: Render & video prompt pack saved to {out_file}")

def _build_offline_checklist(image_path: Path, mode_note: str) -> dict:
    return {
        "mode": mode_note,
        "image": image_path.name,
        "checks": [
            {"item": "Vertical architectural lines strictly parallel (2-point perspective)", "status": "PENDING_VISUAL_CHECK"},
            {"item": "No floating furniture or distorted proportions", "status": "PENDING_VISUAL_CHECK"},
            {"item": "Lighting Kelvin matches lighting_electrical.json (no 6500K harsh white)", "status": "PENDING_VISUAL_CHECK"},
            {"item": "Materials & palette match 60-30-10 rule and style DNA", "status": "PENDING_VISUAL_CHECK"},
            {"item": "Geometry matches approved CAD plan walls & openings", "status": "PENDING_VISUAL_CHECK"},
        ],
    }

def cmd_critique(image_path: Path):
    if not image_path.exists():
        print(f"ERROR: Image not found: {image_path}")
        sys.exit(1)
    report_path = image_path.with_name(f"critique_{image_path.stem}.json")

    if not is_configured():
        checklist = _build_offline_checklist(
            image_path,
            "offline_checklist (add GEMINI_API_KEY in .env for automated Vision QA)",
        )
        report_path.write_text(json.dumps(checklist, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK: Offline QA checklist saved to {report_path}")
        return

    prompt = (
        "Act as a strict Principal Architect QA reviewer. Inspect this render for: "
        "1) Vertical line parallelism, 2) Shadow/lighting realism, 3) Floating or distorted furniture, "
        "4) Material consistency, 5) Overall architectural quality. "
        "Return ONLY JSON: {\"verdict\": \"PASS|REVISE\", \"score_10\": number, \"issues\": [...], \"fixes\": [...]}"
    )
    result = analyze_image(image_path, prompt, expect_json=True)
    if not isinstance(result, dict) or "error" in result:
        err_msg = result.get("error", "unexpected response") if isinstance(result, dict) else str(result)
        fallback = _build_offline_checklist(image_path, "offline_fallback (Vision API unavailable)")
        fallback["vision_error"] = err_msg
        report_path.write_text(json.dumps(fallback, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"OK: Vision fallback checklist saved to {report_path} ({err_msg})")
        return

    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: Vision Self-Critique ({result.get('verdict')}, {result.get('score_10')}/10) saved to {report_path}")

def cmd_video(images_dir: Path, out_mp4: Path, sec_per_img: int = 4):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("ERROR: FFmpeg not found in PATH. Restart Terminal once so winget FFmpeg activates.")
        sys.exit(1)

    imgs = sorted(p for p in images_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
    if not imgs:
        print(f"ERROR: No images found in {images_dir}")
        sys.exit(1)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_mp4.parent / "_tmp_clips"
    tmp_dir.mkdir(exist_ok=True)
    clips = []
    frames = sec_per_img * 25

    for idx, img in enumerate(imgs, 1):
        clip = tmp_dir / f"clip_{idx:03d}.mp4"
        vf = (
            f"scale=1920:1080:force_original_aspect_ratio=decrease,"
            f"pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#111318,"
            f"zoompan=z='min(zoom+0.0008,1.08)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=25,"
            f"fade=t=in:st=0:d=0.5,fade=t=out:st={max(sec_per_img-0.5, 0.5)}:d=0.5"
        )
        subprocess.run(
            [ffmpeg, "-y", "-loop", "1", "-i", str(img), "-vf", vf, "-t", str(sec_per_img), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )
        clips.append(clip)

    concat_txt = tmp_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{c.resolve().as_posix()}'" for c in clips), encoding="utf-8")
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_mp4)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"OK: Walkthrough showcase video ({len(imgs)} scenes) built at {out_mp4}")

def main():
    p = argparse.ArgumentParser(description="ARCH-OFFICE-OS Render & Video Router")
    sub = p.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("prompt-pack")
    p1.add_argument("project_dir")
    p1.add_argument("--style", default="Warm Minimalism")
    p1.add_argument("--space", default="Open Reception & Living Room")
    p1.add_argument("--materials", default="60x120 matte porcelain, fluted oak wood, Jotun Cotton Ball walls")
    p1.add_argument("--lighting", default="3000K trimless magnetic track and warm indirect cove lighting")

    p2 = sub.add_parser("critique")
    p2.add_argument("image_path")

    p3 = sub.add_parser("video")
    p3.add_argument("images_dir")
    p3.add_argument("out_mp4")
    p3.add_argument("--sec", type=int, default=4)

    args = p.parse_args()
    if args.cmd == "prompt-pack":
        cmd_prompt_pack(Path(args.project_dir), args.style, args.space, args.materials, args.lighting)
    elif args.cmd == "critique":
        cmd_critique(Path(args.image_path))
    elif args.cmd == "video":
        cmd_video(Path(args.images_dir), Path(args.out_mp4), args.sec)

if __name__ == "__main__":
    main()