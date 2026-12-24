"""What a CAD layer holds, judged by the last part of its name."""
from __future__ import annotations

import re

# First match wins, so the narrow names come before the broad ones.
KINDS = [
    ("text", r"^(?:TEXT|TXT(?!-OPENING)|DIM(?!\s*HIDE)|.*\bTEXT\b|.*NUMBERING|FORMAT|ANNO)"),
    ("tag", r"TXT-OPENING|DOOR TAG|WINDOW TAG|OPENING TAG"),
    ("gridtag", r"GRID TAG|GRID BUBBLE"),
    ("grid", r"\bGRID\b"),
    ("colhatch", r"COL\w*\s*HATCH|HATCH.*\bCOL"),
    ("column", r"\bCOL(?:UMN)?S?\b"),
    ("brick", r"WALL HATCH-?\s*BRICK|BRICK.*HATCH"),
    ("aac", r"WALL HATCH-?\s*(?:AAC|BLOCK)|(?:AAC|BLOCK).*HATCH|^WALL HATCH$"),
    ("lowwall", r"LOW HEIGHT WALL|LE[GD]+E WALL|PARAPET"),
    ("wall", r"\bWALLS?\b"),
    ("beam", r"\bBEAMS?\b"),
    ("shaftdoor", r"DOOR.?SHAFT|DOOR-FHC"),
    ("door", r"\bDOORS?\b"),
    ("window", r"\bWINDOWS?\b|\bGLASS\b|\bGLAZ|\bCILL\b|\bSILL\b"),
    ("rail", r"RAILING|HAND ?RAIL"),
    ("stair", r"STAIR|\bSTEPS?\b"),
    ("plumbing", r"TOILET|SANITARY|\bPIPE|PLUMB|\bVALVE|\bFIXTURES?\b"),
    ("electrical", r"^EL_|^E-|ELECTR|LIGHT(?:ING)? ?(?:POINT|FIX)|SOCKET|SWITCH|DATA RACK"),
    ("furniture", r"FURNITURE|NOITHAT|COUNTER"),
    ("cladding", r"CLADD"),
    ("cutout", r"CUT ?OUT"),
    ("plate", r"BUILDING PROFILE"),
]
KINDS = [(k, re.compile(p, re.I)) for k, p in KINDS]


def kind(name: str | None) -> str:
    last = re.split(r"[|$]", name or "")[-1].strip()
    return next((k for k, p in KINDS if p.search(last)), "other")


def column_size(name: str) -> tuple[int, int] | None:
    """`1-COL- 900X900` states the real size in mm."""
    m = re.search(r"(\d{3,4})\s*[xX]\s*(\d{3,4})\s*$", re.split(r"[|$]", name or "")[-1].strip())
    return (min(int(m[1]), int(m[2])), max(int(m[1]), int(m[2]))) if m else None
