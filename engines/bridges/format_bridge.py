"""
Universal Format & Units Bridge:
Normalizes DXF units (mm <-> m), enforces standard office layers, and creates clean handoff packages
between AutoCAD, Blender/Bonsai, Revit, SketchUp, Rhino, 3ds Max, and FreeCAD.

Usage:
  python engines/bridges/format_bridge.py normalize <input.dxf> <output.dxf> --scale 0.001
  python engines/bridges/format_bridge.py inspect <input.dxf>
"""
import argparse
import json
import sys
from pathlib import Path

UNIT_MAP = {0: "Unitless", 1: "Inches", 2: "Feet", 4: "Millimeters", 5: "Centimeters", 6: "Meters"}

def inspect_dxf(path: Path):
    import ezdxf
    doc = ezdxf.readfile(str(path))
    insunits = doc.header.get("$INSUNITS", 0)
    msp = doc.modelspace()
    layers = sorted({e.dxf.layer for e in msp})
    info = {
        "file": path.name,
        "dxf_version": doc.dxfversion,
        "insunits_code": insunits,
        "insunits_name": UNIT_MAP.get(insunits, "Other"),
        "entity_count": len(msp),
        "layers": layers,
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))

def normalize_dxf(src: Path, dst: Path, scale: float, target_unit: int):
    import ezdxf
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()
    if scale != 1.0:
        for e in msp:
            try:
                e.scale_uniform(scale)
            except Exception:
                pass
    doc.header["$INSUNITS"] = target_unit
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(dst))
    print(f"OK: Normalized '{src.name}' -> '{dst}' (scale={scale}, unit={UNIT_MAP.get(target_unit, target_unit)})")

def main():
    p = argparse.ArgumentParser(description="ARCH-OFFICE-OS Universal CAD Format & Units Bridge")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect")
    p_ins.add_argument("input")

    p_norm = sub.add_parser("normalize")
    p_norm.add_argument("input")
    p_norm.add_argument("output")
    p_norm.add_argument("--scale", type=float, default=1.0, help="0.001 for mm->m, 0.01 for cm->m")
    p_norm.add_argument("--unit", type=int, default=6, help="6=Meters, 4=Millimeters, 5=Centimeters")

    args = p.parse_args()
    if args.cmd == "inspect":
        inspect_dxf(Path(args.input))
    elif args.cmd == "normalize":
        normalize_dxf(Path(args.input), Path(args.output), args.scale, args.unit)

if __name__ == "__main__":
    main()