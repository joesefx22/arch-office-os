---
name: world-styles-encyclopedia
description: Master index for 48 world architectural, interior, hospitality, facade, and landscape styles DNA (proportions, materials, 60-30-10 hex palettes, lighting Kelvin, furniture/opening grammar, and fatal mistakes). Load ONLY the specific reference file needed from references/.
---

# World Styles Encyclopedia — موسوعة الـ DNA المعماري والتصميمي العالمي

## قاعدة الاستخدام الإجبارية (Progressive Disclosure)
- **لا تحمّل كل ملفات `references/` معاً.** حدّد الطراز أو القطاع المطلوب للمشروع، ثم اقرأ ملف المرجع المختص به فقط.
- عند الدمج بين طرازين (Fusion)، حمّل ملفّيهما فقط وحدّد طرازاً سائداً بنسبة `70%` وثانوياً بنسبة `30%` لمنع التشتت البصري.
- اربط أكواد الدهانات بـ `vault/databases/paints_colors.json` والإضاءة بـ `vault/databases/lighting_electrical.json` والخامات بـ `vault/databases/materials_specs.json`.

## الفهرس الرئيسي للطرز العالمية (10 ملفات — 48 طرازاً)

| # | الفئة | الطرز المغطاة | عدد الطرز | ملف المرجع |
| :-: | :--- | :--- | :-: | :--- |
| 1 | **معاصر ومينيمال وفخامة هادئة** | Modern, Contemporary, Minimalist, Warm Minimalism, Quiet Luxury | 5 | `references/modern_minimal.md` |
| 2 | **عضوي وياباني وإسكندنافي** | Japandi, Wabi-Sabi, Scandinavian, Biophilic, Organic Modern | 5 | `references/organic_japandi.md` |
| 3 | **كلاسيكي وفخم وتراثي أوروبي** | Neoclassical, New Classic, Classic/Baroque, Parisian Haussmann, Art Deco | 5 | `references/neoclassical_luxury.md` |
| 4 | **صناعي وحداثي تاريخي** | Industrial, Urban Loft, Brutalist, Bauhaus, Mid-Century Modern, International Style | 6 | `references/industrial_modernist.md` |
| 5 | **تراثي وإقليمي وإسلامي** | Islamic Contemporary, Neo-Mamluk/Mashrabiya, Nubian/Hassan Fathy Vernacular, Moroccan/Andalusian | 4 | `references/regional_islamic.md` |
| 6 | **متوسطي وساحلي وريفي وبوهو** | Mediterranean, Greek Cycladic, Coastal/Sahel Modern, Boho Chic, Rustic/Farmhouse | 5 | `references/mediterranean_boho.md` |
| 7 | **بارامتري ومستقبلي ومستدام** | Parametric/Fluid, High-Tech, Deconstructivism, Futurist/Neo-Futurist, Sustainable/Net-Zero | 5 | `references/parametric_hightech.md` |
| 8 | **آسيوي واستوائي ومنتجعات** | Japanese Zen/Machiyya, Tropical Modernism, Balinese Resort, Chinese Contemporary | 4 | `references/asian_zen_tropical.md` |
| 9 | **تجاري وضيافة وطبي وإداري** | Boutique Hotel, Specialty Cafe/F&B, Executive Office, Luxury Retail, Medical Clinic | 5 | `references/commercial_hospitality.md` |
| 10 | **واجهات ولاندسكيب وتخطيط عمراني** | Residential Villa Facades, Compound Masterplanning, Xeriscape/Desert Egyptian Landscape, Courtyard Microclimate | 4 | `references/facades_landscape_urban.md` |

## القالب القياسي الإلزامي لكل طراز (6-Part Architectural DNA)
كل طراز داخل ملفات `references/` مضبوط بدقة على 6 محاور غير قابلة للإغفال:
1. **Proportions & Massing (النسب والكتل):** هندسة الفراغ، نسب الارتفاع، المحاور، والإيقاع الكتلي.
2. **Core & Secondary Materials (الخامات الأساسية والثانوية):** الخامات الحقيقية ومقاساتها وملمسها (Matte/Honed/Textured).
3. **60-30-10 Color Palette (باليتة الألوان 60-30-10):** توزيع الألوان مع أكواد `#HEX` حقيقية وأكواد دهانات متاحة محلياً.
4. **Lighting & Kelvin (الإضاءة ودرجة الحرارة اللونية):** طبقات الإضاءة والـ Kelvin والـ CRI المناسبة للفراغ.
5. **Furniture & Opening Grammar (خطوط الأثاث والفتحات):** شكل الأثاث والأبواب والشبابيك والستائر والـ Joinery.
6. **Fatal Mistakes to Avoid (الأخطاء القاتلة):** المخالفات التي تدمّر هوية الطراز وتجب تصفيتها في بوابة QA.
