import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
COLAB_DIR = BASE / "colab"
WF_DIR = BASE / "workflows"
COLAB_DIR.mkdir(parents=True, exist_ok=True)
WF_DIR.mkdir(parents=True, exist_ok=True)

def make_notebook(cells):
    nb_cells = []
    for ctype, src in cells:
        lines = [line + "\n" for line in src.strip("\n").splitlines()]
        if lines:
            lines[-1] = lines[-1].rstrip("\n")
        cell = {"cell_type": ctype, "metadata": {}, "source": lines}
        if ctype == "code":
            cell["execution_count"] = None
            cell["outputs"] = []
        nb_cells.append(cell)
    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "accelerator": "GPU",
        },
        "cells": nb_cells,
    }

# Notebook 1: ComfyUI + ControlNet Architectural Cloud Engine
nb_comfy = make_notebook([
    ("markdown", "# ARCH-OFFICE-OS — Cloud ComfyUI + ControlNet (Free T4 GPU)\nRun cells 1 -> 3 in order, then paste the generated `trycloudflare.com` URL into your local `render_router.py` or Antigravity MCP."),
    ("code", """# Cell 1: Install ComfyUI & Cloudflared Tunnel
!git clone --depth 1 https://github.com/Comfy-Org/ComfyUI.git /content/ComfyUI
%cd /content/ComfyUI
!pip install -q -r requirements.txt
!wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O /usr/local/bin/cloudflared
!chmod +x /usr/local/bin/cloudflared
print("ComfyUI & Cloudflared Ready.")"""),
    ("code", """# Cell 2: Download Lightweight Architectural SDXL + ControlNet (Canny/Depth)
!mkdir -p /content/ComfyUI/models/checkpoints /content/ComfyUI/models/controlnet
# SDXL Base (or swap with any architectural checkpoint URL from HuggingFace)
!wget -q --show-progress -O /content/ComfyUI/models/checkpoints/sd_xl_base_1.0.safetensors https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors
!wget -q --show-progress -O /content/ComfyUI/models/controlnet/diffusers_xl_canny_mid.safetensors https://huggingface.co/diffusers/controlnet-canny-sdxl-1.0/resolve/main/diffusion_pytorch_model.fp16.safetensors
print("Models downloaded.")"""),
    ("code", """# Cell 3: Start ComfyUI + Public Tunnel URL (Copy the https://*.trycloudflare.com link)
import subprocess, threading, time, re

def start_tunnel():
    time.sleep(8)
    proc = subprocess.Popen(["cloudflared", "tunnel", "--url", "http://127.0.0.1:8188"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in proc.stdout:
        m = re.search(r"https://[a-zA-Z0-9-]+\\.trycloudflare\\.com", line)
        if m:
            print("\\n==========================================")
            print("ARCH-OFFICE-OS COMFYUI CLOUD URL:", m.group(0))
            print("==========================================\\n")

threading.Thread(target=start_tunnel, daemon=True).start()
!python /content/ComfyUI/main.py --listen 127.0.0.1 --port 8188"""),
])

(COLAB_DIR / "colab_comfyui_arch.ipynb").write_text(json.dumps(nb_comfy, indent=2), encoding="utf-8")

# Notebook 2: Headless Blender Cycles Cloud GPU Renderer (Zero local Blender required!)
nb_blender = make_notebook([
    ("markdown", "# ARCH-OFFICE-OS — Cloud Blender Cycles GPU Renderer (Free T4 GPU)\nUpload your `.blend` file OR your generated `scene_script.py` from `03_3d_bim/`, run the cells, and download high-res renders."),
    ("code", """# Cell 1: Install Portable Blender 4.2 LTS on Colab Linux
!wget -q --show-progress https://download.blender.org/release/Blender4.2/blender-4.2.3-linux-x64.tar.xz -O /content/blender.tar.xz
!tar -xf /content/blender.tar.xz -C /content/
!mv /content/blender-4.2.3-linux-x64 /content/blender
!/content/blender/blender --version"""),
    ("code", """# Cell 2: Upload .blend or Python Scene Script
from google.colab import files
uploaded = files.upload()
print("Uploaded:", list(uploaded.keys()))"""),
    ("code", """# Cell 3: Render with Cycles GPU (1920x1080, Denoised)
import glob, subprocess, os

os.makedirs("/content/renders", exist_ok=True)
gpu_setup = '''
import bpy
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'CUDA'
prefs.get_devices()
for d in prefs.devices:
    d.use = True
scene.cycles.device = 'GPU'
scene.cycles.use_denoising = True
scene.cycles.samples = 128
scene.render.resolution_x = 1920
scene.render.resolution_y = 1080
scene.render.filepath = '/content/renders/render_01.png'
bpy.ops.render.render(write_still=True)
'''
open("/content/enable_gpu.py", "w").write(gpu_setup)

blends = glob.glob("/content/*.blend")
scripts = [s for s in glob.glob("/content/*.py") if "enable_gpu" not in s]

if blends:
    subprocess.run(["/content/blender/blender", "-b", blends[0], "-P", "/content/enable_gpu.py"], check=True)
elif scripts:
    subprocess.run(["/content/blender/blender", "-b", "-P", scripts[0], "-P", "/content/enable_gpu.py"], check=True)
else:
    print("Upload a .blend or .py script in Cell 2 first.")"""),
    ("code", """# Cell 4: Download Finished Renders
from google.colab import files
import glob
for img in sorted(glob.glob("/content/renders/*.png")):
    files.download(img)"""),
])

(COLAB_DIR / "colab_blender_cloud_render.ipynb").write_text(json.dumps(nb_blender, indent=2), encoding="utf-8")

# 3 Architectural ComfyUI Workflow Templates
wf_moodboard = {
    "name": "01_moodboard_concept",
    "purpose": "Generate architectural concept & moodboard from text + style DNA",
    "defaults": {
        "checkpoint": "sd_xl_base_1.0.safetensors",
        "width": 1344,
        "height": 768,
        "steps": 28,
        "cfg": 6.5,
        "positive_template": "Architectural interior photography, {style} style, {space}, {materials}, {lighting}, 2-point perspective, vertical lines strictly parallel, shot on 24mm tilt-shift lens, realistic global illumination, ArchDaily feature, 8k",
        "negative": "distorted perspective, tilted verticals, floating furniture, cartoon, lowres, watermark, oversaturated, neon rgb, cluttered",
    },
}

wf_cad_render = {
    "name": "02_cad_to_render_controlnet",
    "purpose": "Convert CAD/massing/sketch PNG into photorealistic render while locking walls & openings via ControlNet Canny/Depth",
    "defaults": {
        "checkpoint": "sd_xl_base_1.0.safetensors",
        "controlnet": "diffusers_xl_canny_mid.safetensors",
        "control_strength": 0.82,
        "steps": 30,
        "cfg": 6.0,
        "positive_template": "Photorealistic architectural visualization strictly following input geometry, {style}, {materials}, {lighting}, realistic shadows, sharp architectural details, vertical lines straight",
        "negative": "changed walls, moved windows, distorted lines, blurry, plastic materials, floating objects",
    },
}

wf_inpaint = {
    "name": "03_material_swap_inpaint",
    "purpose": "Swap floor, wall paint, or single furniture item while keeping the rest of the approved render untouched",
    "defaults": {
        "denoise": 0.65,
        "steps": 26,
        "cfg": 6.0,
        "positive_template": "Seamless realistic material replacement: {target_material}, matching existing room lighting and reflections, photorealistic architectural photography",
    },
}

(WF_DIR / "01_moodboard.json").write_text(json.dumps(wf_moodboard, indent=2), encoding="utf-8")
(WF_DIR / "02_cad_to_render_controlnet.json").write_text(json.dumps(wf_cad_render, indent=2), encoding="utf-8")
(WF_DIR / "03_material_swap_inpaint.json").write_text(json.dumps(wf_inpaint, indent=2), encoding="utf-8")

print("OK: Generated 2 Google Colab GPU notebooks + 3 ComfyUI architectural workflow templates.")