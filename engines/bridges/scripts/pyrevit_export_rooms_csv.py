# ARCH-OFFICE-OS pyRevit Script: Export Room Areas & Perimeters to CSV for BOQ Engine
import csv
from Autodesk.Revit.DB import FilteredElementCollector, BuiltInCategory

doc = __revit__.ActiveUIDocument.Document
rooms = FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).WhereElementIsNotElementType()

out_path = r"C:\Users\hp\work\arch-office-os\projects\00_template_project\06_boq_delivery\revit_rooms_export.csv"
with open(out_path, "w") as f:
    w = csv.writer(f)
    w.writerow(["RoomNumber", "RoomName", "Area_m2", "Perimeter_m", "UnboundedHeight_m"])
    for r in rooms:
        if r.Area > 0:
            area_m2 = round(r.Area * 0.092903, 2)
            perim_m = round(r.Perimeter * 0.3048, 2)
            height_m = round(r.UnboundedHeight * 0.3048, 2)
            w.writerow([r.Number, r.get_Parameter(BuiltInCategory.OST_Rooms).AsString() if False else r.LookupParameter("Name").AsString(), area_m2, perim_m, height_m])
print("[ARCH-OFFICE-OS] Exported Revit rooms to:", out_path)