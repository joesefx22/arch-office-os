"""
CLI shim delegating to engines/bridges/cad_library_builder.py
so both `engines/bridges/cad_library_builder.py` and `engines/vault_indexer/cad_library_builder.py` work identically.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.bridges.cad_library_builder import main

if __name__ == "__main__":
    main()
