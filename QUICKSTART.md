# ARCH-OFFICE-OS v2.0 — دليل التشغيل اليومي السريع للمهندس المشرف

## 1. الأوامر اليومية السريعة (PowerShell)
| المهمة | الأمر في PowerShell |
| :--- | :--- |
| **فتح لوحة المهندس المشرف v2 (Redline Canvas + Downloads)** | `.\start_hub.ps1` |
| **إنشاء مشروع معماري جديد من القالب القياسي** | `Copy-Item -Recurse projects\00_template_project projects\villa_zayed` |
| **تشغيل خط الإنتاج الكامل (استيعاب + مقايسة + عرض + فيديو + QA)** | `.\.venv\Scripts\python.exe run_office_pipeline.py projects\villa_zayed` |
| **توليد مسقط أفقي DXF (بالمتر + A3 + معاينة 200 DPI PNG)** | `.\.venv\Scripts\python.exe engines\bridges\floorplan_generator.py projects\villa_zayed\02_concept\layout.json projects\villa_zayed\05_working_drawings\plan.dxf` |
| **تشغيل بوت تليجرام لالتقاط صور وملاحظات الموقع** | `.\.venv\Scripts\python.exe engines\intake\telegram_site_bot.py` |
| **تشغيل اختبار الضغط الشامل (12 اختباراً)** | `.\.venv\Scripts\python.exe gates\e2e_stress_test.py` |
| **فحص بوابة الجودة الصارمة (QA Hard Gate)** | `.\.venv\Scripts\python.exe gates\qa_check.py projects\villa_zayed` |
| **تحويل الكتب المعمارية PDF لمهارات** | ضع الملفات في `vault\raw_books\` ثم شغّل `.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py` |
| **فهرسة صور تصميمات جديدة في خزنة التصميمات** | ضع الصور في `vault\design_refs\` ثم شغّل `.\.venv\Scripts\python.exe engines\vault_indexer\vault_db.py ingest` |
| **تحديث كتالوج Poly Haven والبلوكات المحلية** | `.\.venv\Scripts\python.exe engines\vault_indexer\sync_assets.py` |

## 2. تبديل بروفايلات الـ MCP (عند تثبيت أي برنامج CAD/BIM لاحقاً)
- **وضع المكتب المستقل (بدون برامج CAD — الافتراضي):** `.\mcp_profiles\switch-profile.ps1 -Profile core -Apply`
- **وضع AutoCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile cad -Apply`
- **وضع Blender + Poly Haven + ComfyUI:** `.\mcp_profiles\switch-profile.ps1 -Profile 3d -Apply`
- **وضع Revit + FreeCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile bim -Apply`
- **وضع Rhino + SketchUp:** `.\mcp_profiles\switch-profile.ps1 -Profile parametric -Apply`

## 3. الريندر السحابي المجاني (Google Colab T4 GPU)
- **توليد صور وريندر من الكاد/السكتش (ComfyUI + ControlNet):** ارفع `engines/render_router/colab/colab_comfyui_arch.ipynb` على Google Colab.
- **ريندر 3D واقعي بدون تثبيت Blender محلياً:** ارفع `engines/render_router/colab/colab_blender_cloud_render.ipynb` على Google Colab.

## 4. تفعيل Vision/Audio وبوت تليجرام (اختياري ومجاني)
انسخ `.env.example` إلى `.env` وأضف `GEMINI_API_KEY` (من Google AI Studio أو Vertex AI Express) و`TELEGRAM_BOT_TOKEN` + `TELEGRAM_ALLOWED_USER_ID` (من `@BotFather` و`@userinfobot`).
