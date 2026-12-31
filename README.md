# ARCH-OFFICE-OS v2.2.0 — Standalone AI Architectural Office Operating System (0 EGP)

**ARCH-OFFICE-OS** is a complete, local-first architectural & interior design studio operating system powered by **Antigravity** (Executive Director) under the supervision of a **Principal Architect**. It executes the entire 8-gate architectural project lifecycle — from multimodal intake and Egyptian code analysis to single-floor and **multi-floor villa R2018 DXF floorplans**, 55-item live-formula Excel BOQs (with optional preliminary structural & facade budget allowances), **standalone interactive Three.js 3D villa web showcases with one-click `.glb` export**, cloud GPU render packs, 1080p FFmpeg walkthrough videos, and client PPTX/RTL-PDF presentations — **with ZERO desktop CAD software installed** and **0 EGP recurring cost**.

---

## Core Capabilities (v2.2.0)

| Subsystem | Engine / Location | Highlights |
| :--- | :--- | :--- |
| **Native 17-Tool MCP Server** | `engines/bridges/arch_office_mcp.py` | 100% standalone FastMCP server: Design Vault FTS5, live web references, Poly Haven search, 9 engineering DBs, Undo backups, Intake, QA Gate, BOQ, Presentation, Render Packs, FFmpeg Video, AutoLISP, Blender 2-Point Camera, Headless Multi-Floor DXF Floorplans, Vision Book-to-Skill Ingestion, and **Interactive 3D Villa Web Showcase (`build_3d_villa_website`)**. |
| **Interactive 3D Villa Web Showcase** | `engines/viz_3d/villa_3d_web_builder.py` | Generates standalone Three.js r164 interactive 3D web apps (`Villa_3D_Tour_<project>.html` + Vercel/Netlify-ready `web_3d_deploy/index.html`) with procedural site plot, garden, animated pool, walls with real door/window cutouts, balconies, roof pergola, 3D connecting staircase, bounds-safe furniture, RTL dark-glass HUD (Floor Isolator, Exterior/Dollhouse/WASD Walkthrough cameras, Live Jotun Paint & Floor Swapper, Day/Golden Hour/Night 3000K lighting slider, Live BOQ Drawer), and **one-click `.glb` export**. |
| **Fully Fed Architectural Brain** | `vault/` + `.agent/skills/world-styles-encyclopedia/` | 9 deep engineering DBs (204 ergonomics rules, 46 materials, 55 Jotun/GLC paint codes, 55 BOQ items, Egyptian Law 119/fire/MEP clash rules), **10 style playbooks covering 48 world styles**, **142 curated Design Vault cards**, and **2,489 offline Poly Haven assets**. |
| **Procedural CAD Blocks & Shop Details** | `engines/bridges/cad_library_builder.py` | Generates **37** R2018 meter-unit 2D CAD blocks (`vault/blocks_cad/`) + **10** layered architectural shop drawing details with 150 DPI previews (`vault/shop_details/`) and syncs `shop_details_index.json` + `assets_index.json`. |
| **Vision-Capable Book-to-Skill Factory** | `engines/book_factory/book_to_skill.py` | Lightweight `PyMuPDF` (`fitz`) + `MarkItDown` extractor (zero heavy PyTorch/Docling required). Auto-flags scanned/diagram PDF pages (`< 80` chars), extracts them at 150 DPI via Gemini Vision (`--vision-pages 20`), and emits compact `SKILL.md` (< 150 lines) + `references/*.md` + `verification_report.md`. |
| **Headless Multi-Floor DXF Engine** | `engines/bridges/floorplan_generator.py` | Generates R2018 (`AC1032`) CAD floorplans in **Meters (`$INSUNITS=6`)** for both single-floor units and **multi-floor villas** (`<project>_ground/first/roof.dxf`), supporting optional `site_plot` (garden zones + swimming pool) and preliminary architectural `structural_grid` (`S-COLS` with explicit structural disclaimer), double-line walls, door/window cutouts, stair treads, A3 Title Block + North arrow, and **200 DPI PNG** previews. |
| **55-Item Egyptian & Villa BOQ Engine** | `engines/boq_engine/boq_generator.py` | Uses `vault/databases/boq_prices_local.csv` (55 trades) for single-floor and multi-floor specs, deducts openings, applies waste factors, supports optional `structure_rough_estimate` & `exterior_facade_area_m2` preliminary lines (explicitly flagged for licensed structural engineer design), and outputs a 3-sheet **100% live-formula Excel workbook** (`Summary`, `Detailed BOQ`, `Room Schedule`) + `technical_specs.md`. |
| **Supervisor Web Hub v2** | `engines/intake/supervisor_hub.py` + `hub_ui.html` | Offline dark RTL Arabic control center (`http://127.0.0.1:8765`) with project creation, file uploads, **Interactive Redline Canvas**, **One-Click Full Pipeline**, **Deliverables Download Center** with a highlighted **"🌐 فتح الفيلا 3D التفاعلية"** launcher button, Approval Gate logs, and Vault/Poly Haven search. |
| **Telegram Site Bot** | `engines/intake/telegram_site_bot.py` | Stdlib + `requests` field capture bot: send site photos, videos, voice notes (`.ogg`), CAD/PDF documents, and text notes from your phone directly into `projects/<active>/00_inbox/` with strict `TELEGRAM_ALLOWED_USER_ID` access control. |
| **Multimodal Intake + Gemini Vision/Audio** | `engines/intake/intake_pipeline.py` + `gemini_client.py` | Processes DXF/DWG, PDF, site photos, voice notes, video keyframes + audio, and markdown notes. Supports both Google AI Studio and Vertex AI Express (`gemini-2.5-flash`) with secret-safe diagnostics and graceful offline fallbacks. |
| **Hybrid Cloud GPU Render & Video Router** | `engines/render_router/render_router.py` | Builds ComfyUI ControlNet & video prompt packs, runs Vision/Offline QA self-critiques, stitches 1080p MP4 walkthroughs via local **FFmpeg**, and ships two free Google Colab T4 GPU notebooks: `colab_comfyui_arch.ipynb` and `colab_blender_cloud_render.ipynb`. |
| **Client Presentation & Arabic Contracts** | `engines/presentation_engine/build_presentation.py` | Auto-generates widescreen PowerPoint (`.pptx`) + print-ready RTL Arabic HTML/PDF portfolios (`Ctrl+P -> Save as PDF`). Includes Arabic office templates in `templates/contracts/` (`client_questionnaire_ar.md`, `design_supervision_contract_ar.md`). |
| **Mandatory Hard QA Gate & 14-Check Suite** | `gates/qa_check.py` + `gates/e2e_stress_test.py` | Enforces valid 9 engineering DBs, 8-folder project structure, zero Excel formula errors, meter-unit DXF validation (`$INSUNITS=6`), standard CAD layer auditing, Egyptian minimum room area verification (`>= 1.5 m²`), `--check-brain` Brain Completeness Audit (17 MCP tools), and **14-subsystem E2E stress verification**. |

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

### 3. Generate Multi-Floor Villa DXFs + Interactive Three.js 3D Web Showcase
```powershell
# Single-floor or Multi-floor DXF + 200 DPI PNGs (<project>_ground/first/roof.dxf)
.\.venv\Scripts\python.exe engines\bridges\floorplan_generator.py projects\my_project\02_concept\layout.json

# Interactive Three.js 3D Web Tour (Villa_3D_Tour_<project>.html + web_3d_deploy/index.html)
.\.venv\Scripts\python.exe engines\viz_3d\villa_3d_web_builder.py projects\my_project projects\my_project\02_concept\layout.json
```

### 4. Run the QA Brain Completeness Audit & 14-Subsystem E2E Master Stress Test
```powershell
.\.venv\Scripts\python.exe gates\qa_check.py projects\00_template_project --check-brain
.\.venv\Scripts\python.exe gates\e2e_stress_test.py
```

### 5. Optional: Start the Telegram Site Capture Bot
1. Copy `.env.example` to `.env` and fill in `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, and `TELEGRAM_ACTIVE_PROJECT` (plus optional free `GEMINI_API_KEY` for Vision/Audio).
2. Run:
```powershell
.\.venv\Scripts\python.exe engines\intake\telegram_site_bot.py
```

---

## Feeding & Expanding the Architectural Brain

### A. Feed Personal Architectural Books (Scanned Arabic Codes, Neufert, Ching, Time-Saver)
1. Drop any `.pdf`, `.docx`, `.pptx`, `.xlsx`, or `.md` reference book into `vault/raw_books/` (PDFs stay local & gitignored).
2. Run the lightweight Vision-capable Book-to-Skill Factory:
```powershell
# Process all books in vault/raw_books/ (fast text + up to 20 scanned/diagram pages via Gemini Vision @ 150 DPI)
.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py --vision-pages 20

# Or target a single specific book
.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py --file vault\raw_books\egypt_building_code.pdf --vision-pages 20
```
3. Outputs `.agent/skills/book-<slug>/SKILL.md` (< 150 lines), topic-split `references/*.md`, and `verification_report.md` listing any skipped scanned pages. You can also trigger this from Antigravity via MCP tool `ingest_book_to_skill`.

### B. Feed Personal Design Reference Photos into the World Designs Vault
1. Drop reference photos (`.jpg`, `.png`, `.webp`) into `vault/design_refs/` (optionally grouped in subfolders by style name such as `vault/design_refs/Japandi/`).
2. Index them into `vault/design_vault.db` (SQLite FTS5 — uses Gemini Vision metadata tagging when `GEMINI_API_KEY` is set, with offline fallback otherwise):
```powershell
.\.venv\Scripts\python.exe engines\vault_indexer\vault_db.py ingest
```

### C. Regenerate or Expand the Procedural CAD Blocks & Shop Details Library
All 37 meter-unit R2018 CAD blocks (`vault/blocks_cad/`) and 10 layered shop drawing details + 150 DPI previews (`vault/shop_details/`) are generated deterministically by `cad_library_builder.py`. After editing or adding new procedural blocks/details, regenerate and re-index with:
```powershell
.\.venv\Scripts\python.exe engines\bridges\cad_library_builder.py
.\.venv\Scripts\python.exe engines\vault_indexer\sync_assets.py
```

---

## Native 17-Tool MCP Server (`arch-office-os`)

Registered via `mcp_profiles/00_core_office_mode.json` (and switchable with `.\mcp_profiles\switch-profile.ps1 -Profile <core|cad|3d|bim|parametric> -Apply`):

1. `search_design_vault` — SQLite FTS5 search over `vault/design_vault.db` (142+ curated design cards)
2. `fetch_web_references` — Zero-cost live architectural reference search (DuckDuckGo + Wikimedia Commons)
3. `save_design_to_vault` — Duplicate-safe insert into `design_vault.db` + FTS5 index
4. `search_assets_and_polyhaven` — Search offline Poly Haven PBR textures/HDRIs/models & local CAD blocks/shop details
5. `query_engineering_db` — Query any of the 9 engineering databases in `vault/databases/`
6. `backup_project_file` — Mandatory timestamped Undo backup into `_backups/`
7. `run_project_intake` — Multimodal intake on `00_inbox/`
8. `run_qa_gate` — Strict QA Hard Gate (`gates/qa_check.py`)
9. `generate_project_boq` — 55-item live-formula Excel BOQ (with optional preliminary structural & facade budget lines) + `technical_specs.md`
10. `build_client_presentation` — PowerPoint `.pptx` + print-ready RTL Arabic `.html`
11. `build_render_prompt_pack` — ComfyUI ControlNet / Colab / Video prompt pack
12. `build_walkthrough_video` — Local FFmpeg 1080p MP4 showcase video builder
13. `generate_autocad_layers_lisp` — Standard 12-layer AutoLISP script (`setup_arch_office_layers.lsp`)
14. `generate_blender_arch_camera_script` — 2-Point Perspective Blender camera script (`setup_arch_camera.py`)
15. `generate_floorplan_dxf` — Headless single-floor or multi-floor villa R2018 DXF + site plot/pool + preliminary column grid + A3 title block + 200 DPI PNG previews
16. `ingest_book_to_skill` — Convert architectural books in `vault/raw_books/` (or a specific file) into compact `.agent/skills/book-<slug>/` skills with optional Gemini Vision OCR (`vision_pages`)
17. `build_3d_villa_website` — Generate standalone interactive Three.js r164 3D web showcase (`Villa_3D_Tour_<project>.html` + `web_3d_deploy/index.html`) with floor isolator, walkthrough, live Jotun paint/floor swapper, day/night 3000K lighting, BOQ drawer, and one-click `.glb` export

---

## Free Cloud GPU Rendering (Google Colab T4)
- **Sketch / CAD-to-Render (ComfyUI + ControlNet):** Upload [`engines/render_router/colab/colab_comfyui_arch.ipynb`](engines/render_router/colab/colab_comfyui_arch.ipynb) to Google Colab with a free T4 GPU runtime.
- **3D Photorealistic Cycles Render (No Local Blender Needed):** Upload [`engines/render_router/colab/colab_blender_cloud_render.ipynb`](engines/render_router/colab/colab_blender_cloud_render.ipynb) to Google Colab.

---

## Knowledge Base & Zero-Fabrication Databases (`vault/databases/`)
All architectural dimensions, clearances, material sizes, paint codes, lighting levels, MEP rules, and Egyptian market rates are grounded in 9 structured databases:
- `codes_egypt_fire.json` — Egyptian Law 119/2008 daylight/ventilation, heights, lightwells, accessibility & fire egress baselines (77 rules)
- `ergonomics_rules.json` — Neufert / Time-Saver / NKBA furniture sizes & residential/public movement clearances (204 rules)
- `clash_rules.json` — Structural, MEP, HVAC, plumbing, electrical & acoustic coordination rules (77 rules)
- `lighting_electrical.json` — 15 space lux/Kelvin/CRI profiles, 22 mounting heights, gypsum cove geometry, circuits & IP zones
- `paints_colors.json` — 60-30-10 rule, sheen guide & 55 verified Jotun / GLC Egyptian market paint codes
- `materials_specs.json` — 46 architectural materials with standard sizes, thicknesses, waste percentages & PBR roughness
- `boq_prices_local.csv` — 55 Egyptian construction & finishing trades (materials, labor, waste %)
- `shop_details_index.json` — 26 architectural shop details (with 10 built R2018 DXF + 150 DPI PNG details in `vault/shop_details/`)
- `suppliers_catalog.json` — 12 approved Egyptian local supplier categories by tier

---

## Repository Structure
```text
arch-office-os/
├── OFFICE_MANUAL.md          # Arabic operating constitution (Hard Rules, 8 Gates, 17 MCP Tools)
├── README.md                 # Master documentation (v2.2.0)
├── QUICKSTART.md             # Concise Arabic daily command cheatsheet
├── start_hub.ps1             # One-click Supervisor Web Hub v2 launcher
├── run_office_pipeline.py    # End-to-end CLI pipeline runner
├── .agent/skills/            # 6 Role Skills + World Styles Encyclopedia (10 playbooks / 48 styles) + CAD/BIM/Doc skills
├── engines/
│   ├── book_factory/         # Lightweight PyMuPDF + Gemini Vision PDF books -> Antigravity skills
│   ├── boq_engine/           # 55-item + multi-floor preliminary live-formula Excel BOQ + specs generator
│   ├── bridges/              # 17-tool MCP server, Headless Multi-Floor DXF engine, CAD library builder, format bridge
│   ├── intake/               # Multimodal intake, Gemini client, Supervisor Hub v2, Telegram bot
│   ├── presentation_engine/  # PPTX + print-ready RTL Arabic HTML/PDF builder
│   ├── render_router/        # Prompt packs, Vision/Offline critique, FFmpeg video, Colab notebooks
│   ├── vault_indexer/        # SQLite FTS5 Design Vault + Poly Haven & CAD/shop detail asset sync
│   └── viz_3d/               # Interactive Three.js r164 3D Villa Web Showcase Builder + GLB Exporter
├── gates/
│   ├── qa_check.py           # Mandatory Hard QA Gate (DBs + Structure + Excel + DXF + --check-brain)
│   └── e2e_stress_test.py    # 14-subsystem automated E2E stress test suite
├── mcp_profiles/             # 5 switchable MCP profiles (core, cad, 3d, bim, parametric)
├── templates/                # Blank A3 DXF title block + Arabic client questionnaire & contract
├── vault/                    # 9 engineering DBs + 142-card Design Vault + 37 CAD blocks + 10 shop details + Poly Haven index
└── projects/                 # 00_template_project (local smoke/demo/pilot projects gitignored)
```

---

## Security & Hygiene
- Secrets (`.env`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`) are strictly gitignored and redacted in all diagnostic outputs.
- Heavy binaries, local caches, raw books/images, and generated test/pilot projects (`projects/_smoke_test/`, `projects/demo_*/`, `projects/pilot_*/`) remain local to keep the repository fast and lightweight.
