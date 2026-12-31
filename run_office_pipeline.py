"""
ARCH-OFFICE-OS End-to-End Pipeline Orchestrator
Usage: python run_office_pipeline.py projects/<project_name>
Runs: Intake -> CAD Inspect -> AutoLISP & Blender Scripts -> Render Prompt Pack
      -> Visual Critique -> Live-Formula Excel BOQ -> PPTX/HTML Presentation
      -> FFmpeg 1080p Walkthrough Video -> Strict QA Hard Gate.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def run_step(title: str, args: list, required: bool = True):
    print(f"\n==> [{title}]")
    res = subprocess.run([sys.executable, *args], text=True)
    if res.returncode != 0 and required:
        print(f"FAILED at step: {title}")
        sys.exit(res.returncode)

def main():
    if len(sys.argv) < 2:
        print("Usage: python run_office_pipeline.py projects/<project_name>")
        sys.exit(1)

    pdir = Path(sys.argv[1]).resolve()
    pname = pdir.name
    print(f"============================================================")
    print(f"  ARCH-OFFICE-OS FULL PIPELINE -> {pname}")
    print(f"============================================================")

    # 1. Multimodal Intake (DWG/DXF + PDF + Images + Video + Notes)
    run_step("1/8 Multimodal Intake & CAD Preview", [str(ROOT / "engines/intake/intake_pipeline.py"), str(pdir)])

    # 2. CAD Units Inspection (if any DXF exists)
    dxfs = list((pdir / "00_inbox").glob("*.dxf"))
    if dxfs:
        run_step("2/8 Universal Format Bridge (CAD Units Check)", [str(ROOT / "engines/bridges/format_bridge.py"), "inspect", str(dxfs[0])])

    # 3. AutoLISP Standard Layers + Blender 2-Point Camera Script
    print("\n==> [3/8 Generating CAD AutoLISP & Cloud Blender Scripts]")
    sys.path.insert(0, str(ROOT / "engines" / "bridges"))
    import arch_office_mcp as m
    print(" ", m.generate_autocad_layers_lisp(pname))
    print(" ", m.generate_blender_arch_camera_script(pname))

    # 4. Render & Video Prompt Pack
    rooms_spec = pdir / "06_boq_delivery" / "rooms_spec.json"
    style = "Warm Minimalism"
    if rooms_spec.exists():
        style = json.loads(rooms_spec.read_text(encoding="utf-8")).get("style", style)
    run_step("4/8 Hybrid Render & Video Prompt Pack", [str(ROOT / "engines/render_router/render_router.py"), "prompt-pack", str(pdir), "--style", style])

    # 5. Live-Formula Excel BOQ + Technical Specs
    run_step("5/8 Live-Formula Excel BOQ & Technical Specs", [str(ROOT / "engines/boq_engine/boq_generator.py"), str(pdir)])

    # 6. Client Presentation (PPTX + Print-PDF RTL HTML)
    run_step("6/8 Client Presentation (PPTX + RTL HTML/PDF)", [str(ROOT / "engines/presentation_engine/build_presentation.py"), str(pdir)])

    # 6B. Interactive 3D Villa Showcase (if layout*.json exists in 02_concept/)
    layout_files = sorted((pdir / "02_concept").glob("layout*.json")) if (pdir / "02_concept").exists() else []
    if layout_files:
        run_step(
            "6B/8 Interactive 3D Villa Web Showcase (Three.js)",
            [str(ROOT / "engines/viz_3d/villa_3d_web_builder.py"), str(pdir), str(layout_files[0])],
            required=False,
        )

    # 7. Visual Self-Critique + FFmpeg 1080p Walkthrough Video (if renders exist)
    renders_dir = pdir / "04_renders"
    render_imgs = [p for p in renders_dir.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}]
    if render_imgs:
        run_step("7A/8 Visual Self-Critique Check", [str(ROOT / "engines/render_router/render_router.py"), "critique", str(render_imgs[0])], required=False)
        out_mp4 = pdir / "06_boq_delivery" / f"Walkthrough_{pname}.mp4"
        run_step("7B/8 FFmpeg 1080p Walkthrough Showcase Video", [str(ROOT / "engines/render_router/render_router.py"), "video", str(renders_dir), str(out_mp4), "--sec", "3"], required=False)

    # 8. Strict QA Hard Gate
    run_step("8/8 Mandatory QA Hard Gate Verification", [str(ROOT / "gates/qa_check.py"), str(pdir)])

    print(f"\n============================================================")
    print(f"  ✅ ALL DELIVERABLES READY IN: {pdir / '06_boq_delivery'}")
    print(f"============================================================")

if __name__ == "__main__":
    main()