# 🏛️ ARCH-OFFICE-OS — دليل التشغيل السريع للمهندس المشرف

## 1. تشغيل لوحة المهندس المشرف (من المتصفح)
```powershell
.\start_hub.ps1
function Save-Utf8($Path, $Content) {
    $full = [IO.Path]::GetFullPath($Path)
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($full))
    [IO.File]::WriteAllText($full, $Content, [Text.UTF8Encoding]::new($false))
}

$gi = Get-Content ".gitignore" -Raw
if ($gi -notlike "*projects/demo_*") {
    Add-Content ".gitignore" "`n# Demo stress test outputs`nprojects/demo_*/"
}

Save-Utf8 "README.md" @'
# 🏛️ ARCH-OFFICE-OS — مكتب معماري كامل مُدار بالذكاء الاصطناعي (0 جنيه)

نظام تشغيل محلي لمكتب معماري كامل يقوده **Antigravity** كعقل تنفيذي تحت إشراف **المهندس المعماري (Principal Architect)** فقط.

## التشغيل اليومي السريع (أوامر بسطر واحد)
| المهمة | الأمر في PowerShell |
| :--- | :--- |
| **فتح لوحة المهندس المشرف في المتصفح** | `.\start-office.ps1` |
| **إنشاء مشروع معماري جديد** | `.\new-project.ps1 -Name "villa_zayed"` |
| **تشغيل الاستيعاب + المقايسة + البريزنتيشن + الفيديو + QA** | `.\run-full-pipeline.ps1 -Project "villa_zayed"` |
| **تحويل الكتب المعمارية (Neufert / الكود المصري) لمهارات** | ضع ملفات PDF داخل `vault\raw_books\` ثم شغّل `.\.venv\Scripts\python.exe engines\book_factory\book_to_skill.py` |
| **فهرسة صور تصميمات جديدة في خزنة تصميمات الكوكب** | ضع الصور في `vault\design_refs\` ثم شغّل `.\.venv\Scripts\python.exe engines\vault_indexer\vault_db.py ingest` |
| **تحديث كتالوج Poly Haven والبلوكات المحلية** | `.\.venv\Scripts\python.exe engines\vault_indexer\sync_assets.py` |
| **تشغيل اختبار الضغط الشامل (9 اختبارات)** | `.\.venv\Scripts\python.exe gates\e2e_stress_test.py` |

## تبديل «إيدين» Antigravity (عند تثبيت أي برنامج لاحقاً)
- **وضع المكتب المستقل (بدون برامج CAD متسطبة):** `.\mcp_profiles\switch-profile.ps1 -Profile core -Apply`
- **وضع AutoCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile cad -Apply`
- **وضع Blender + Poly Haven + ComfyUI:** `.\mcp_profiles\switch-profile.ps1 -Profile 3d -Apply`
- **وضع Revit + FreeCAD:** `.\mcp_profiles\switch-profile.ps1 -Profile bim -Apply`
- **وضع Rhino + SketchUp:** `.\mcp_profiles\switch-profile.ps1 -Profile parametric -Apply`

## الريندر السحابي المجاني (Google Colab T4 GPU)
- **توليد صور وريندر من الكاد/السكتش (ComfyUI + ControlNet):** ارفع `engines/render_router/colab/colab_comfyui_arch.ipynb` على Google Colab.
- **ريندر 3D واقعي بدون تثبيت Blender محلياً:** ارفع `engines/render_router/colab/colab_blender_cloud_render.ipynb` على Google Colab.

## تفعيل النقد البصري الذاتي وتحليل الصور بالـ Vision (اختياري ومجاني)
انسخ `.env.example` إلى `.env` وضع مفتاح `GEMINI_API_KEY` المجاني من Google AI Studio.