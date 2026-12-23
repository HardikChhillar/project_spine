"""Reads the file in a separate process, so a broken or hostile file can only hurt that process."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from spine_agents.reader.model import ReadError, Reading

TIMEOUT_S = 75
MAX_BYTES = 8_500_000  # about 11.5 MB once it is written as text for the journey
ENGINES = Path(__file__).resolve().parents[2]
# -I ignores the current folder and PYTHONPATH, so the worker is told where this code lives.
START = f"import sys; sys.path.insert(0, {str(ENGINES)!r}); from spine_agents.reader.worker import main; sys.exit(main())"
HELPER_SOURCE = Path(__file__).with_name("mac") / "read_plan.swift"


def read_plan(data: bytes, page: int = 1, helper: str | None = None) -> Reading:
    if not data:
        raise ReadError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ReadError("The file is over 8 MB. Export just the floor plan and try again.")
    if data[:4] == b"AC10":
        raise ReadError("This is a DWG file, a closed format. Save it as DXF or PDF and upload that.")
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-c", START, str(page), helper or ""],
            input=data,
            capture_output=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ReadError("This file took too long to read. Export just the floor plan and try again.") from exc
    if done.returncode == 3:
        raise ReadError(done.stdout.decode("utf-8", "replace")[:300])
    if done.returncode != 0:
        raise ReadError("This file could not be read as a plan. Use DXF, PDF, PNG or JPEG.")
    return Reading.model_validate_json(done.stdout)
