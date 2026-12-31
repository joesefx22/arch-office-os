# ARCH-OFFICE-OS v2.0.0 — Standalone AI Architectural Office Operating System (0 EGP)

**ARCH-OFFICE-OS** is a complete, local-first architectural & interior design studio operating system powered by **Antigravity** (Executive Director) under the supervision of a **Principal Architect**. It executes the entire 8-gate architectural project lifecycle — from multimodal intake and Egyptian code analysis to headless R2018 DXF floorplans, 55-item live-formula Excel BOQs, cloud GPU render packs, 1080p FFmpeg walkthrough videos, and client PPTX/RTL-PDF presentations — **with ZERO desktop CAD software installed** and **0 EGP recurring cost**.

---

## Core Capabilities (v2.0.0)

| Subsystem | Engine / Location | Highlights |
| :--- | :--- | :--- |
| **Native 15-Tool MCP Server** | `engines/bridges/arch_office_mcp.py` | 100% standalone FastMCP server: Design Vault FTS5, live web references, Poly Haven search, 9 engineering DBs, Undo backups, Intake, QA Gate, BOQ, Presentation, Render Packs, FFmpeg Video, AutoLISP, Blender 2-Point Camera, and Headless DXF Floorplans. |
| **Headless DXF Floorplan Engine** | `engines/bridges/floorplan_generator.py` | Generates R2018 (`AC1032`) CAD floorplans in **Meters (`$INSUNITS=6`)** with double-line exterior/interior walls, door swing arcs, double-glazed windows, overall & room dimensions, room area tags, standardized A3 Title Block + North arrow (`templates/title_blocks/A3_arch_office.dxf`), and crisp **200 DPI PNG** previews. |
| **55-Item Egyptian BOQ Engine** | `engines/boq_engine/boq_generator.py` | Uses `vault/databases/boq_prices_local.csv` (55 trades across demolition, masonry, waterproofing, plumbing, electrical, HVAC, plastering, gypsum, flooring, marble, carpentry, aluminum, painting, lighting), deducts door/window openings, applies waste factors, and builds a 3-sheet **100% live-formula Excel workbook** (`Summary`, `Detailed BOQ`, `Room Schedule`) + `technical_specs.md`. |
| **Supervisor Web Hub v2** | `engines/intake/supervisor_hub.py` + `hub_ui.html` | Offline dark RTL Arabic control center (`http://127.0.0.1:8765`) with project creation, file uploads, **Interactive Redline Canvas** (`POST /api/save-redline` -> `00_inbox/redline_*.png`), **One-Click Full Pipeline**, **Deliverables Download Center**, Approval Gate logs, and Vault/Poly Haven search. |
| **Telegram Site Bot** | `engines/intake/telegram_site_bot.py` | Stdlib + `requests` field capture bot: send site photos, videos, voice notes (`.ogg`), CAD/PDF documents, and text notes from your phone directly into `projects/<active>/00_inbox/` with strict `TELEGRAM_ALLOWED_USER_ID` access control. |
| **Multimodal Intake + Gemini Vision/Audio** | `engines/intake/intake_pipeline.py` + `gemini_client.py` | Processes DXF/DWG, PDF, site photos, voice notes, video keyframes + audio, and markdown notes. Supports both Google AI Studio and Vertex AI Express (`gemini-2.5-flash`) with secret-safe diagnostics and graceful offline fallbacks. |
| **Hybrid Cloud GPU Render & Video Router** | `engines/render_router/render_router.py` | Builds ComfyUI ControlNet & video prompt packs, runs Vision/Offline QA self-critiques, stitches 1080p MP4 walkthroughs via local **FFmpeg**, and ships two free Google Colab T4 GPU notebooks: `colab_comfyui_arch.ipynb` and `colab_blender_cloud_render.ipynb`. |
| **Client Presentation & Arabic Contracts** | `engines/presentation_engine/build_presentation.py` | Auto-generates widescreen PowerPoint (`.pptx`) + print-ready RTL Arabic HTML/PDF portfolios (`Ctrl+P -> Save as PDF`). Includes Arabic office templates in `templates/contracts/` (`client_questionnaire_ar.md`, `design_supervision_contract_ar.md`). |
| **Mandatory Hard QA Gate & 12-Check Suite** | `gates/qa_check.py` + `gates/e2e_stress_test.py` | Enforces valid 9 engineering DBs, 8-folder project structure, zero Excel formula errors (`#REF!`, `#DIV/0!`, etc.), meter-unit DXF validation (`$INSUNITS=6`), standard CAD layer auditing, and Egyptian minimum room area verification (`>= 1.5 m²`). |

---

## Quick Start (PowerShell)

### 1. Launch the Supervising Architect Web Hub v2
```powershell
.\start_hub.ps1
```
Opens `http://127.0.0.1:8765` with the Redline Canvas, One-Click Pipeline runner, Deliverables downloads, and local Design Vault / Poly Haven browser.

### 2. Run the Full Headless Pipeline on Any Project
```powershell
# Copy the standard 8-folder project template
Copy-Item -Recurse projects\00_template_project projects\my_project

# Execute Intake -> CAD Inspect -> LISP/Blender Scripts -> Prompt Pack -> BOQ -> PPTX/HTML -> Video -> QA Gate
.\.venv\Scripts\python.exe run_office_pipeline.py projects\my_project
```

### 3. Generate a Headless Architectural Floorplan DXF + 200 DPI PNG
```powershell
.\.venv\Scripts\python.exe engines\bridges\floorplan_generator.py projects\my_project\02_concept\layout.json projects\my_project\05_working_drawings\my_project_plan.dxf
```

### 4. Run the 12-Subsystem E2E Master Stress Test
```powershell
.\.venv\Scripts\python.exe gates\e2e_stress_test.py
```

### 5. Optional: Start the Telegram Site Capture Bot
1. Copy `.env.example` to `.env` and fill in `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, and `TELEGRAM_ACTIVE_PROJECT` (plus optional free `GEMINI_API_KEY` for Vision/Audio).
2. Run:
```powershell
.\.venv\Scripts\python.exe engines\intake\telegram_site_bot.py
```

---

## Native 15-Tool MCP Server (`arch-office-os`)

Registered via `mcp_profiles/00_core_office_mode.json` (and switchable with `.\mcp_profiles\switch-profile.ps1 -Profile <core|cad|3d|bim|parametric> -Apply`):

1. `search_design_vault` — SQLite FTS5 search over `vault/design_vault.db`
2. `fetch_web_references` — Zero-cost live architectural reference search (DuckDuckGo + Wikimedia Commons)
3. `save_design_to_vault` — Duplicate-safe insert into `design_vault.db` + FTS5 index
4. `search_assets_and_polyhaven` — Search offline Poly Haven PBR textures/HDRIs/models & local CAD/Revit libraries
5. `query_engineering_db` — Query any of the 9 engineering databases in `vault/databases/`
6. `backup_project_file` — Mandatory timestamped Undo backup into `_backups/`
7. `run_project_intake` — Multimodal intake on `00_inbox/`
8. `run_qa_gate` — Strict QA Hard Gate (`gates/qa_check.py`)
9. `generate_project_boq` — 55-item live-formula Excel BOQ + `technical_specs.md`
10. `build_client_presentation` — PowerPoint `.pptx` + print-ready RTL Arabic `.html`
11. `build_render_prompt_pack` — ComfyUI ControlNet / Colab / Video prompt pack
12. `build_walkthrough_video` — Local FFmpeg 1080p MP4 showcase video builder
13. `generate_autocad_layers_lisp` — Standard 12-layer AutoLISP script (`setup_arch_office_layers.lsp`)
14. `generate_blender_arch_camera_script` — 2-Point Perspective Blender camera script (`setup_arch_camera.py`)
15. `generate_floorplan_dxf` — Headless R2018 DXF floorplan + A3 title block + 200 DPI PNG preview

---

## Free Cloud GPU Rendering (Google Colab T4)
- **Sketch / CAD-to-Render (ComfyUI + ControlNet):** Upload [`engines/render_router/colab/colab_comfyui_arch.ipynb`](engines/render_router/colab/colab_comfyui_arch.ipynb) to Google Colab with a free T4 GPU runtime.
- **3D Photorealistic Cycles Render (No Local Blender Needed):** Upload [`engines/render_router/colab/colab_blender_cloud_render.ipynb`](engines/render_router/colab/colab_blender_cloud_render.ipynb) to Google Colab.

---

## Knowledge Base & Zero-Fabrication Databases (`vault/databases/`)
All architectural dimensions, clearances, material sizes, paint codes, lighting levels, MEP rules, and Egyptian market rates are grounded in 9 structured databases:
- `codes_egypt_fire.json` — Egyptian Law 119/2008 daylight/ventilation, heights, accessibility & fire egress baselines
- `ergonomics_rules.json` — Standard furniture sizes & residential/public movement clearances
- `clash_rules.json` — Structural & MEP coordination rules (HVAC drops, drain slopes, curtain boxes, shafts)
- `lighting_electrical.json` — Lux ranges, Kelvin temperatures, CRI minimums, IP ratings & mounting heights
- `paints_colors.json` — 60-30-10 rule & verified Jotun / GLC Egyptian market palettes
- `materials_specs.json` — Standard sheet/tile/slab sizes, thicknesses, waste percentages & PBR roughness
- `boq_prices_local.csv` — 55 Egyptian construction & finishing trades (materials, labor, waste %)
- `shop_details_index.json` — Standard architectural waterproofing, ceiling, transition & aluminum details
- `suppliers_catalog.json` — Approved Egyptian local suppliers by trade

---

## Repository Structure
```text
arch-office-os/
├── OFFICE_MANUAL.md          # Arabic operating constitution (Hard Rules, 8 Gates, 15 MCP Tools)
├── README.md                 # Master documentation (v2.0.0)
├── QUICKSTART.md             # Concise Arabic daily command cheatsheet
├── start_hub.ps1             # One-click Supervisor Web Hub v2 launcher
├── run_office_pipeline.py    # End-to-end CLI pipeline runner
├── .agent/skills/            # 6 Role Skills + World Styles Encyclopedia + CAD/BIM/Doc skills
├── engines/
│   ├── book_factory/         # PDF architecture books -> Antigravity skills
│   ├── boq_engine/           # 55-item live-formula Excel BOQ + specs generator
│   ├── bridges/              # 15-tool MCP server, Headless DXF floorplan engine, format bridge
│   ├── intake/               # Multimodal intake, Gemini client, Supervisor Hub v2, Telegram bot
│   ├── presentation_engine/  # PPTX + print-ready RTL Arabic HTML/PDF builder
│   ├── render_router/        # Prompt packs, Vision/Offline critique, FFmpeg video, Colab notebooks
│   └── vault_indexer/        # SQLite FTS5 Design Vault + Poly Haven asset sync
├── gates/
│   ├── qa_check.py           # Mandatory Hard QA Gate (DBs + Structure + Excel + DXF audit)
│   └── e2e_stress_test.py    # 12-subsystem automated E2E stress test suite
├── mcp_profiles/             # 5 switchable MCP profiles (core, cad, 3d, bim, parametric)
├── templates/                # Blank A3 DXF title block + Arabic client questionnaire & contract
├── vault/                    # 9 engineering DBs + SQLite Design Vault + Poly Haven offline index
└── projects/                 # 00_template_project (local smoke/demo/pilot projects gitignored)
```

---

## Security & Hygiene
- Secrets (`.env`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`) are strictly gitignored and redacted in all diagnostic outputs.
- Heavy binaries, local caches, and generated test/pilot projects (`projects/_smoke_test/`, `projects/demo_*/`, `projects/pilot_*/`) remain local to keep the repository fast and lightweight.
