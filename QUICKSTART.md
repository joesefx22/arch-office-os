# ARCH-OFFICE-OS v2.2 — دليل التشغيل اليومي السريع للمهندس المشرف

## 1. الأوامر اليومية السريعة (PowerShell)
| المهمة | الأمر في PowerShell |
| :--- | :--- |
| **فتح لوحة المهندس المشرف v2 (Redline Canvas + 3D Tour + Downloads)** | `.\start_hub.ps1` |
| **إنشاء مشروع معماري جديد من القالب القياسي** | `Copy-Item -Recurse projects\00_template_project projects\villa_zayed` |
| **تشغيل خط الإنتاج الكامل (استيعاب + مقايسة + عرض + 3D Web + فيديو + QA)** | `.\.venv\Scripts\python.exe run_office_pipeline.py projects\villa_zayed` |
| **توليد مساقط دور واحد أو عدة أدوار فيلا DXF (بالمتر + A3 + 200 DPI PNG)** | `.\.venv\Scripts\python.exe engines\bridges\floorplan_generator.py projects\villa_zayed\02_concept\layout.json` |
| **بناء موقع الفيلا 3D التفاعلي (Three.js + Jotun + Walkthrough + .GLB)** | `.\.venv\Scripts\python.exe engines\viz_3d\villa_3d_web_builder.py projects\villa_zayed` |
| **تشغيل بوت تليجرام لالتقاط صور وملاحظات الموقع** | `.\.venv\Scripts\python.exe engines\intake\telegram_site_bot.py` |
| **تشغيل اختبار الضغط الشامل (14 نظاماً)** | `.\.venv\Scripts\python.exe gates\e2e_stress_test.py` |
| **فحص بوابة الجودة الصارمة + اكتمال العقل المعماري (`--check-brain`)** | `.\.venv\Scripts\python.exe gates\qa_check.py projects\00_template_project --check-brain` |

## 2. تغذية وتوسيع العقل المعماري (كتب + صور تصميمات + بلوكات وتفاصيل CAD)
| المهمة | الأمر في PowerShell |
| :--- | :--- |
| **تحويل الكتب المعمارية (مع استخراج الصفحات المصوّرة/الكود المصري بـ Gemini Vision)** | ضع ملفات PDF/DOCX في `vault\raw_books\` ثم شغّل: `.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py --vision-pages 20` |
| **تحويل كتاب محدد فقط (مثل Neufert أو كود البناء المصري)** | `.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py --file vault\raw_books\my_book.pdf --vision-pages 20` |
| **فهرسة صور تصميماتك الشخصية في خزنة التصميمات (SQLite FTS5)** | ضع الصور في `vault\design_refs\` (مرتبة في مجلدات حسب الطراز) ثم شغّل: `.\.venv\Scripts\python.exe engines\vault_indexer\vault_db.py ingest` |
| **إعادة توليد/توسيع مكتبة البلوكات (37 بلوك) والتفاصيل التنفيذية (10 تفاصيل DXF+PNG)** | `.\.venv\Scripts\python.exe engines\bridges\cad_library_builder.py` |
| **مزامنة فهرس Poly Haven (2,489 أصل) والبلوكات والتفاصيل المحلية** | `.\.venv\Scripts\python.exe engines\vault_indexer\sync_assets.py` |

## 3. تبديل بروفايلات الـ MCP (17 أداة أصلية + برامج CAD/BIM اختيارياً)
- **وضع المكتب المستقل (17 أداة MCP بدون برامج CAD — الافتراضي):** `.\mcp_profiles\switch-profile.ps1 -Profile core -Apply`
- **وضع AutoCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile cad -Apply`
- **وضع Blender + Poly Haven + ComfyUI:** `.\mcp_profiles\switch-profile.ps1 -Profile 3d -Apply`
- **وضع Revit + FreeCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile bim -Apply`
- **وضع Rhino + SketchUp:** `.\mcp_profiles\switch-profile.ps1 -Profile parametric -Apply`

## 4. الريندر السحابي المجاني (Google Colab T4 GPU)
- **توليد صور وريندر من الكاد/السكتش (ComfyUI + ControlNet):** ارفع `engines/render_router/colab/colab_comfyui_arch.ipynb` على Google Colab.
- **ريندر 3D واقعي بدون تثبيت Blender محلياً:** ارفع `engines/render_router/colab/colab_blender_cloud_render.ipynb` على Google Colab.

## 5. تفعيل Vision/Audio وبوت تليجرام (اختياري ومجاني)
انسخ `.env.example` إلى `.env` وأضف `GEMINI_API_KEY` (من Google AI Studio أو Vertex AI Express) و`TELEGRAM_BOT_TOKEN` + `TELEGRAM_ALLOWED_USER_ID` (من `@BotFather` و`@userinfobot`).
