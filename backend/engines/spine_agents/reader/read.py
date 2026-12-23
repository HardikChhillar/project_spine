"""Puts the parts together for one file. Runs inside the worker process."""

from __future__ import annotations

import base64
import io
import json
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon
from spine_geometry.build import TracedWall, skeleton

from spine_agents.reader import sketch, sources, words
from spine_agents.reader.model import Lines, ReadError, Reading, Scale, SeenRoom, SeenWall, TextItem
from spine_agents.reader.walls import find_scale, find_walls

BACKDROP_MAX = 6000
UNSURE = 0.5  # text the reader is less sure of than this is left out


def _png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.convert("L").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def look(helper: str | None, data: bytes, page: int) -> dict[str, Any] | None:
    """Ask the Mac helper for a page picture and its text. None when there is no helper."""
    if not helper or not Path(helper).exists():
        return None
    try:
        done = subprocess.run([helper, str(page)], input=data, capture_output=True, timeout=50, check=True)
        out: dict[str, Any] = json.loads(done.stdout)
        return out
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def _seen_texts(found: list[dict[str, Any]], height: float, per_px: float) -> list[TextItem]:
    """Helper boxes (pixels from the top left) to text items; the same words seen twice count once."""
    out: list[TextItem] = []
    for f in sorted(found, key=lambda f: (-float(f["confidence"]), -len(f["text"]))):
        x0, y0, x1, y1 = (float(v) for v in f["box"])
        item = TextItem(
            text=str(f["text"])[:80],
            x=(x0 + x1) / 2 * per_px,
            y=height - (y0 + y1) / 2 * per_px,
            w=(x1 - x0) * per_px,
            h=(y1 - y0) * per_px,
            upright=y1 - y0 > 1.2 * (x1 - x0),
            confidence=max(0.0, min(1.0, float(f["confidence"]))),
        )
        if item.confidence >= UNSURE and not any(
            abs(o.x - item.x) < (o.w + item.w) / 2 and abs(o.y - item.y) < (o.h + item.h) / 2 for o in out
        ):
            out.append(item)
    return out


def _spaces(walls: list[SeenWall], k: float) -> list[Polygon]:
    traced = [
        TracedWall(
            p1=(round(w.p1[0] * k), round(w.p1[1] * k)),
            p2=(round(w.p2[0] * k), round(w.p2[1] * k)),
            thickness=max(50, min(600, round(w.thickness * k))),
        )
        for w in walls
    ]
    return skeleton(traced).rooms


def _rooms(lines: Lines, walls: list[SeenWall], k: float) -> tuple[list[SeenRoom], int]:
    """Names printed inside each closed space, and how many spaces have none."""
    out: list[SeenRoom] = []
    unnamed = 0
    for space in _spaces(walls, k):
        inside = [t for t in lines.texts if space.contains(ShapelyPoint(t.x * k, t.y * k))]
        named = [(t, kind) for t in inside if (kind := words.room_kind(t.text)) is not None]
        sizes = [s for t in inside if (s := words.size_mm(t.text)) is not None]
        if not named:
            unnamed += 1
            continue
        kinds = {kind for _, kind in named}
        first, kind = max(named, key=lambda n: n[0].h * n[0].w)
        name = words.room_name(first.text)
        if "kitchen" in kinds and kinds & {"living", "living_kitchen"}:
            kind, name = "living_kitchen", "Living and kitchen"
        elif len(kinds) > 1:
            name = " / ".join(dict.fromkeys(words.room_name(t.text) for t, _ in named))[:60]
        out.append(
            SeenRoom(
                at=(first.x, first.y),
                name=name[:60],
                room_kind=kind,
                printed_mm=sizes[0] if len(sizes) == 1 else None,
                confidence=min(t.confidence for t, _ in named),
            )
        )
    # Two rooms called "Bedroom" become Bedroom 1 and Bedroom 2.
    for name in {r.name for r in out}:
        same = [r for r in out if r.name == name]
        if len(same) > 1:
            for n, r in enumerate(same, 1):
                r.name = f"{name} {n}"
    return out, unnamed


def _scale_from_rooms(lines: Lines, walls: list[SeenWall], k: float) -> Scale | None:
    """Room sizes printed inside rooms, such as 12'0" x 10'0", compared with the space between the walls."""
    votes: list[tuple[float, str]] = []
    thick = sorted(w.thickness for w in walls)[len(walls) // 2] if walls else 0
    for space in _spaces(walls, k):
        x0, y0, x1, y1 = (v / k for v in space.bounds)
        inner = sorted((x1 - x0 - thick, y1 - y0 - thick))
        for t in lines.texts:
            size = words.size_mm(t.text)
            if size and inner[0] > 0 and space.contains(ShapelyPoint(t.x * k, t.y * k)):
                a, b = (mm / u for mm, u in zip(sorted(size), inner, strict=True))
                if abs(a / b - 1) < 0.06:
                    votes.append(((a + b) / 2, t.text))
    if len(votes) < 2:
        return None
    votes.sort()
    mid = votes[len(votes) // 2][0]
    near = [v for v in votes if abs(v[0] / mid - 1) < 0.05]
    if len(near) < 2:
        return None
    return Scale(
        mm_per_unit=sum(v[0] for v in near) / len(near),
        agree=len(near),
        basis=f"{len(near)} printed room sizes agree ({', '.join(v[1] for v in near[:3])}); "
        "less exact than a dimension line",
    )


def read(data: bytes, page: int, helper: str | None) -> Reading:
    known: float | None = None
    img: Image.Image | None = None
    pages, notes, tilt = 1, [], 0.0
    seen: dict[str, Any] | None = None
    if data[:5] == b"%PDF-":
        kind = "pdf"
        doc = sources.open_pdf(data)
        pages = len(doc.pages)
        if not 1 <= page <= pages:
            raise ReadError(f"This PDF has {pages} page(s). Page {page} does not exist.")
        lines = sources.from_pdf(doc, page - 1)
        method = "lines stored in the PDF"
        seen = look(helper, data, page)
        if seen:
            img = sources.open_picture(base64.b64decode(seen["png"]))
        if len(lines.strokes) < 25:
            if img is None:
                raise ReadError(
                    "This PDF is a scan, and this computer cannot turn it into a picture. "
                    "Upload it as a PNG or JPEG."
                )
            method = "a scanned page, read as a picture"
            lines = Lines(img.width, img.height)
    elif data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
        kind, method = "image", "a picture"
        img = sources.open_picture(data)
        lines = Lines(img.width, img.height)
    else:
        kind, method = "dxf", "lines stored in the DXF file"
        lines, known = sources.from_dxf(data)

    if img is not None and not lines.strokes:  # work from the pixels
        img, tilt = sources.straighten(img)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        seen = look(helper, buf.getvalue(), 1)
        lines = sources.from_picture(img)
        if tilt:
            notes.append(f"The page was tilted, so it was turned by {abs(tilt):g} degrees.")
    if seen and img is not None and (not lines.texts or kind == "image"):
        # The helper reports boxes on its own picture, which may be a different size from ours.
        lines.texts = _seen_texts(seen["found"], lines.height, lines.width / float(seen["width"]))
    if img is not None and seen is None:
        notes.append("Printed text could not be read on this computer, so names and sizes are yours to add.")

    scale: Scale | None = (
        Scale(mm_per_unit=known, basis="the unit stored in the DXF file", agree=1) if known else None
    )
    voted, dims = find_scale(lines, known)
    scale = scale or voted
    ratio = next((n for t in lines.texts if (n := words.scale_note(t.text))), None)
    if ratio and kind == "pdf" and method.startswith("lines"):
        printed = 25.4 / 72 * ratio
        if scale is None:
            scale = Scale(
                mm_per_unit=printed,
                basis=f"the note 1:{ratio} on the page; true only if the page " "was not shrunk",
                agree=1,
            )
        elif abs(scale.mm_per_unit / printed - 1) < 0.02:
            scale.basis += f", and so does the note 1:{ratio}"
            scale.agree += 1
        else:
            notes.append(f"The page says 1:{ratio}, but the printed sizes do not match that.")
    walls, openings = find_walls(lines, scale.mm_per_unit if scale else None)
    thickest = max((w.thickness for w in walls), default=1.0)
    k = scale.mm_per_unit if scale else 230 / thickest  # only to group walls into rooms, never a scale
    if scale is None and (guess := _scale_from_rooms(lines, walls, k)):
        scale = guess
        k = guess.mm_per_unit
        walls, openings = find_walls(lines, k)
    if img is not None and (method.startswith("a picture") or method.startswith("a scanned")):
        walls, openings, filled = sketch.best_walls(img, lines, scale.mm_per_unit if scale else None, _spaces, sources.from_picture)
        k = scale.mm_per_unit if scale else 230 / max((w.thickness for w in walls), default=1.0)
        if filled:
            notes.append("Walls were drawn as two lines, so the space between them was filled in.")
    rooms, unnamed = _rooms(lines, walls, k)

    questions: list[str] = []
    if scale is None:
        questions.append("How long is one wall? Click its two ends and type the real length.")
    elif scale.agree < 2 and known is None:
        questions.append("Is the scale right? Measure one wall you know to check.")
    if not walls:
        questions.append("I could not find any walls. Please draw them over the picture.")
    if unnamed:
        questions.append(
            f"What are the {unnamed} rooms without a name?"
            if unnamed > 1
            else "What is the room without a name?"
        )
    checks = [o for o in openings if "please check" in o.basis or "nothing else" in o.basis]
    if checks:
        questions.append(f"Are these openings right? {len(checks)} had no door or window symbol.")
    questions.append("How high are the walls, doors and windows? A floor plan does not show this.")
    if lines.slanted > 40 and kind != "image":
        notes.append(f"{lines.slanted} slanted lines were left out. Slanted walls are not supported yet.")
    sure = [t.confidence for t in lines.texts]
    places = max(1, 5 - len(str(int(max(1, lines.width, lines.height)))))
    backdrop = (
        []
        if img is not None
        else [
            (round(s.pos, places), round(s.a, places), round(s.pos, places), round(s.b, places))
            if s.vertical
            else (round(s.a, places), round(s.pos, places), round(s.b, places), round(s.pos, places))
            for s in sorted(lines.strokes, key=lambda s: -s.length)[:BACKDROP_MAX]
        ]
    )
    return Reading.model_validate(
        {
            "kind": kind,
            "method": method,
            "page": page,
            "pages": pages,
            "width": lines.width,
            "height": lines.height,
            "image_png_base64": _png(img) if img is not None else None,
            "backdrop": backdrop,
            "scale": scale,
            "dimensions": dims,
            "walls": walls,
            "openings": openings,
            "rooms": rooms,
            "questions": questions,
            "notes": notes,
            "text_items": len(sure),
            "lowest_text_confidence": min(sure) if sure else None,
        }
    )
