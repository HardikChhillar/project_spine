"""Construction platform backend. The copied libraries in engines/ import each other by top-level name."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_ENGINES = str(ROOT / "backend" / "engines")
if _ENGINES not in sys.path:
    sys.path.insert(0, _ENGINES)
