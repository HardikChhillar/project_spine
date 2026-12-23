"""Get lines and text out of each kind of file. No meaning is given to them here."""

from __future__ import annotations

import io
import math
from typing import Any

import numpy as np
from PIL import Image

from spine_agents.reader.model import Lines, ReadError, Stroke, TextItem

MAX_ITEMS = 60_000
MAX_PIXELS = 60_000_000
WORK_PX = 2400  # pictures are read at this size on their longer side
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

_UNIT_MM = {1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}  # DXF $INSUNITS codes


def add_line(out: Lines, x1: float, y1: float, x2: float, y2: float, t: float = 0.0, layer: str = "") -> None:
    dx, dy = abs(x2 - x1), abs(y2 - y1)
    if max(dx, dy) == 0:
        return
    if len(out.strokes) >= MAX_ITEMS:
        raise ReadError("This drawing has too many lines to read. Export only the floor plan and try again.")
    if dx <= 0.004 * dy:
        out.strokes.append(Stroke(True, (x1 + x2) / 2, min(y1, y2), max(y1, y2), t, layer))
    elif dy <= 0.004 * dx:
        out.strokes.append(Stroke(False, (y1 + y2) / 2, min(x1, x2), max(x1, x2), t, layer))
    else:
        out.slanted += 1


# -- DXF --------------------------------------------------------------------------------------


def from_dxf(data: bytes) -> tuple[Lines, float | None]:
    """Lines in drawing units, and millimetres per unit if the file says so."""
    from ezdxf import recover
    from ezdxf.disassemble import recursive_decompose

    try:
        doc, _ = recover.read(io.BytesIO(data))
    except Exception as exc:
        raise ReadError("This DXF file could not be opened. Save it again as DXF and retry.") from exc
    out = Lines(0, 0)
    for n, e in enumerate(recursive_decompose(doc.modelspace())):
        if n > MAX_ITEMS:
            raise ReadError("This drawing is too large to read. Export only the floor plan and try again.")
        kind, layer = e.dxftype(), str(e.dxf.get("layer", "")).lower()
        if kind == "LINE":
            add_line(out, e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y, 0, layer)
        elif kind in ("LWPOLYLINE", "POLYLINE"):
            for part in e.virtual_entities():
                if part.dxftype() == "LINE":
                    add_line(
                        out, part.dxf.start.x, part.dxf.start.y, part.dxf.end.x, part.dxf.end.y, 0, layer
                    )
                elif part.dxftype() == "ARC":
                    _arc(out, part)
        elif kind == "ARC":
            _arc(out, e)
        elif kind in ("TEXT", "MTEXT"):
            _dxf_text(out, e, kind)
    if not out.strokes:
        raise ReadError("No straight lines were found in this DXF file.")
    x0 = min(s.pos if s.vertical else s.a for s in out.strokes)
    y0 = min(s.a if s.vertical else s.pos for s in out.strokes)
    for s in out.strokes:
        s.pos -= x0 if s.vertical else y0
        s.a -= y0 if s.vertical else x0
        s.b -= y0 if s.vertical else x0
    out.curves = [(a - x0, b - y0, c - x0, d - y0) for a, b, c, d in out.curves]
    for t in out.texts:
        t.x, t.y = t.x - x0, t.y - y0
    out.width = max(s.pos if s.vertical else s.b for s in out.strokes)
    out.height = max(s.b if s.vertical else s.pos for s in out.strokes)
    return out, _UNIT_MM.get(int(doc.header.get("$INSUNITS", 0) or 0))


def _arc(out: Lines, e: Any) -> None:
    c, r = e.dxf.center, e.dxf.radius
    out.curves.append((c.x - r, c.y - r, c.x + r, c.y + r))


def _dxf_text(out: Lines, e: Any, kind: str) -> None:
    text = e.plain_text() if kind == "MTEXT" else e.dxf.text
    size = float(e.dxf.char_height if kind == "MTEXT" else e.dxf.height)
    turn = float(e.dxf.get("rotation", 0)) % 180
    centred = kind == "MTEXT" and e.dxf.get("attachment_point", 1) in (2, 5, 8)
    p = e.dxf.insert
    if kind == "TEXT" and (e.dxf.get("halign", 0) or e.dxf.get("valign", 0)) and e.dxf.hasattr("align_point"):
        p, centred = e.dxf.align_point, e.dxf.get("halign", 0) in (1, 4)
    upright = 45 < turn < 135
    for i, line in enumerate(t for t in text.splitlines() if t.strip()):
        wide = len(line) * size * 0.7
        shift = 0 if centred else wide / 2
        x, y = (p.x + i * size * 1.6, p.y + shift) if upright else (p.x + shift, p.y - i * size * 1.6)
        w, h = (size, wide) if upright else (wide, size)
        out.texts.append(TextItem(text=line.strip(), x=x, y=y, w=w, h=h, upright=upright))


# -- PDF --------------------------------------------------------------------------------------

Matrix = tuple[float, float, float, float, float, float]


def _mul(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    g, h, i, j, k, p = n
    return (a * g + b * i, a * h + b * j, c * g + d * i, c * h + d * j, e * g + f * i + k, e * h + f * j + p)


def _at(m: Matrix, x: float, y: float) -> tuple[float, float]:
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def open_pdf(data: bytes) -> Any:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ReadError("This PDF is locked with a password. Save a copy without one and try again.")
        if not reader.pages:
            raise ReadError("This PDF has no pages.")
    except ReadError:
        raise
    except Exception as exc:
        raise ReadError("This PDF could not be opened. It may be damaged.") from exc
    return reader


def from_pdf(reader: Any, index: int) -> Lines:
    """Vector lines of one page, in points, measured from the visible page's lower left corner."""
    from pypdf.generic import ContentStream

    page = reader.pages[index]
    box = page.cropbox
    left, low = float(box.left), float(box.bottom)
    out = Lines(float(box.width), float(box.height))
    if (page.get("/Rotate") or 0) % 360:
        return out  # a turned page is read from its picture instead
    seen = 0

    def run(stream: Any, resources: Any, ctm: Matrix, depth: int) -> None:
        nonlocal seen
        stack: list[tuple[Matrix, float]] = []
        width = 1.0
        paths: list[list[tuple[float, float]]] = []
        curves: list[tuple[float, float, float, float]] = []

        def paint(fill: bool, line: bool) -> None:
            t = width * math.sqrt(abs(ctm[0] * ctm[3] - ctm[1] * ctm[2]))
            for path in paths:
                pts = path[:-1] if len(path) > 1 and path[0] == path[-1] else path
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                boxy = len(pts) == 4 and all(
                    min(abs(x - min(xs)), abs(x - max(xs))) < 0.05
                    and min(abs(y - min(ys)), abs(y - max(ys))) < 0.05
                    for x, y in pts
                )
                if fill and boxy and min(w, h) > 0 and max(w, h) >= 1.2 * min(w, h):
                    if h > w:
                        add_line(out, min(xs) + w / 2, min(ys), min(xs) + w / 2, max(ys), w)
                    else:
                        add_line(out, min(xs), min(ys) + h / 2, max(xs), min(ys) + h / 2, h)
                elif line or (fill and len(pts) > 4):
                    for (x1, y1), (x2, y2) in zip(path, path[1:], strict=False):
                        add_line(out, x1, y1, x2, y2, t)
            out.curves.extend(curves)

        for operands, op in stream.operations:
            seen += 1
            if seen > 5 * MAX_ITEMS:
                raise ReadError("This PDF page is too detailed to read. Export only the floor plan.")
            v = (
                [float(o) for o in operands]
                if op in (b"cm", b"m", b"l", b"re", b"c", b"v", b"y", b"w")
                else []
            )
            if op == b"q":
                stack.append((ctm, width))
            elif op == b"Q" and stack:
                ctm, width = stack.pop()
            elif op == b"cm":
                ctm = _mul((v[0], v[1], v[2], v[3], v[4], v[5]), ctm)
            elif op == b"w":
                width = v[0]
            elif op == b"m":
                paths.append([_at(ctm, v[0], v[1])])
            elif op == b"l" and paths:
                paths[-1].append(_at(ctm, v[0], v[1]))
            elif op in (b"c", b"v", b"y") and paths:
                start, end = paths[-1][-1], _at(ctm, v[-2], v[-1])
                curves.append(
                    (
                        min(start[0], end[0]),
                        min(start[1], end[1]),
                        max(start[0], end[0]),
                        max(start[1], end[1]),
                    )
                )
                paths.append([end])
            elif op == b"re":
                x, y, w, h = v
                paths.append([_at(ctm, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))])
            elif op == b"h" and paths:
                paths[-1].append(paths[-1][0])
            elif op in (b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"):
                if op in (b"s", b"b", b"b*") and paths:
                    paths[-1].append(paths[-1][0])
                paint(op not in (b"S", b"s"), op in (b"S", b"s", b"B", b"B*", b"b", b"b*"))
                paths, curves = [], []
            elif op == b"n":
                paths, curves = [], []
            elif op == b"Do" and depth < 5 and resources is not None:
                form = (resources.get("/XObject") or {}).get(operands[0])
                form = form.get_object() if form is not None else None
                if form is not None and form.get("/Subtype") == "/Form":
                    m = [float(n) for n in form.get("/Matrix", [1, 0, 0, 1, 0, 0])]
                    inner = form.get("/Resources")
                    run(
                        ContentStream(form, reader),
                        inner.get_object() if inner is not None else resources,
                        _mul((m[0], m[1], m[2], m[3], m[4], m[5]), ctm),
                        depth + 1,
                    )

    contents = page.get_contents()
    if contents is not None:
        run(ContentStream(contents, reader), page.get("/Resources"), (1, 0, 0, 1, -left, -low), 0)

    # pypdf can hand over a position from before the text was moved, so the place is noted when text is shown.
    shown: list[tuple[Any, Any]] = []

    def on_show(op: Any, operands: Any, cm: Any, tm: Any) -> None:
        if op in (b"Tj", b"TJ", b"'", b'"') and not shown:
            shown.append((list(cm), list(tm)))

    def on_text(text: str, cm: Any, tm: Any, font: Any, size: Any) -> None:
        if not text.strip():
            return
        if shown:
            cm, tm = shown.pop()
        m = _mul(tuple(float(n) for n in tm), tuple(float(n) for n in cm))  # type: ignore[arg-type]
        high = abs(float(size or 0)) * math.hypot(m[2], m[3])
        for line in text.splitlines():
            words = line.strip()
            if not words or len(out.texts) >= 5000:
                continue
            wide = len(words) * high * 0.5
            upright = abs(m[1]) > abs(m[0])
            x, y = m[4] - left, m[5] - low
            if upright:
                sign = 1 if m[1] > 0 else -1
                out.texts.append(
                    TextItem(
                        text=words, x=x - sign * high / 2, y=y + sign * wide / 2, w=high, h=wide, upright=True
                    )
                )
            else:
                out.texts.append(TextItem(text=words, x=x + wide / 2, y=y + high / 2, w=wide, h=high))

    try:
        page.extract_text(visitor_text=on_text, visitor_operand_before=on_show)
    except Exception:  # odd fonts must not stop the lines from being used
        out.texts = []
    return out


# -- pictures ---------------------------------------------------------------------------------


def open_picture(data: bytes) -> Image.Image:
    from PIL import ImageOps

    try:
        img: Image.Image = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise ReadError("This picture is too large. Use one under 60 megapixels.")
        img = ImageOps.exif_transpose(img) or img
        flat = Image.new("RGB", img.size, "white")
        flat.paste(img.convert("RGBA"), mask=img.convert("RGBA").getchannel("A"))
    except ReadError:
        raise
    except Exception as exc:
        raise ReadError("This picture could not be opened. Use a PNG or JPEG.") from exc
    flat.thumbnail((WORK_PX, WORK_PX), Image.Resampling.LANCZOS)
    return flat


def _dark(img: Image.Image) -> np.ndarray[Any, Any]:
    grey = np.asarray(img.convert("L"), dtype=np.int32)
    paper = int(np.percentile(grey, 90))
    return np.asarray(grey < max(60, paper - 70))


def straighten(img: Image.Image) -> tuple[Image.Image, float]:
    """Undo a small tilt from scanning: the angle at which rows of ink line up best."""
    small = img.copy()
    small.thumbnail((900, 900))
    ink = Image.fromarray((_dark(small) * 255).astype(np.uint8))

    def sharp(angle: float) -> float:
        rows = np.asarray(ink.rotate(angle, fillcolor=0), dtype=np.float64).sum(axis=1)
        return float(np.square(np.diff(rows)).sum())

    best = max((a / 4 for a in range(-12, 13)), key=sharp)
    if abs(best) < 0.25 or sharp(best) < 1.15 * sharp(0):
        return img, 0.0
    return img.rotate(best, resample=Image.Resampling.BICUBIC, fillcolor="white"), best


def _bars(dark: np.ndarray[Any, Any], shortest: int) -> list[tuple[int, int, int, int]]:
    """Level bars of ink as (first row, last row, start, end): long runs, stacked while they line up."""
    done: list[tuple[int, int, int, int]] = []
    live: list[list[int]] = []  # first row, last row, start, end
    for y in range(dark.shape[0]):
        row = np.concatenate(([0], dark[y].astype(np.int8), [0]))
        edge = np.flatnonzero(np.diff(row))
        starts, ends = edge[::2], edge[1::2]
        if len(starts) > 1:  # a speck of white in a scanned line does not break it
            split = starts[1:] - ends[:-1] > 2
            starts = starts[np.concatenate(([True], split))]
            ends = ends[np.concatenate((split, [True]))]
        keep = ends - starts >= shortest
        after: list[list[int]] = []
        for a, b in zip(starts[keep].tolist(), ends[keep].tolist(), strict=True):
            for bar in live:
                both = min(b, bar[3]) - max(a, bar[2])
                if both >= 0.8 * max(b - a, bar[3] - bar[2]):
                    bar[1] = y
                    bar[2], bar[3] = min(a, bar[2]), max(b, bar[3])
                    after.append(bar)
                    live.remove(bar)
                    break
            else:
                after.append([y, y, a, b])
        done += [(b[0], b[1], b[2], b[3]) for b in live]
        live = after
        if len(done) > MAX_ITEMS:
            raise ReadError("This picture has too much detail to read as a plan.")
    return done + [(b[0], b[1], b[2], b[3]) for b in live]


def _restack(bars: list[tuple[int, int, int, int]], slack: int) -> list[tuple[int, int, int, int]]:
    """Window glass runs level with the wall and splits its bar into layers. Put the layers together."""
    out: list[tuple[int, int, int, int]] = []
    for first, last, a, b in sorted(bars):
        for i, (f, e, c, d) in enumerate(out):
            if 0 <= first - e <= slack and abs(a - c) <= slack and abs(b - d) <= slack:
                out[i] = (f, last, min(a, c), max(b, d))
                break
        else:
            out.append((first, last, a, b))
    return out


def from_picture(img: Image.Image) -> Lines:
    dark = _dark(img)
    height, width = dark.shape
    shortest = max(14, round(max(width, height) * 0.011))
    out = Lines(width, height)
    for vertical, grid in ((False, dark), (True, dark.T)):
        for first, last, a, b in _restack(_bars(grid, shortest), max(3, round(shortest / 5))):
            thick = last - first + 1
            if b - a < 1.2 * thick:
                continue
            mid = first + thick / 2
            if vertical:
                out.strokes.append(Stroke(True, mid, height - b, height - a, thick))
            else:
                out.strokes.append(Stroke(False, height - mid, a, b, thick))
    return out
