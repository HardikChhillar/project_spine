"""Text on the sheet. CAD text is often drawn as lines, so the text layers are turned into a picture and read by the Mac."""
from __future__ import annotations

import io
import json
import math
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

from .layers import kind

ZOOM, ACROSS, DOWN, OVERLAP = 4, 4, 3, 25
TAG = re.compile(r"^(FD|DW|SD|GL|RS|KV|D|W|S|V)(\d{1,2})([A-D]?)$")
LOOKALIKE = str.maketrans("ВСЕНКМОРТХЗхаероI|", "BCEHKMOPTX3xaepo11")


def _ocr(png: bytes, helper: str | None) -> list[dict]:
    """[{text, confidence, box}] in pixels. The Mac's own reader is best; Tesseract is the fallback."""
    if helper and Path(helper).is_file():
        done = subprocess.run([helper, "1"], input=png, capture_output=True, timeout=90, check=False)
        return json.loads(done.stdout)["found"] if done.returncode == 0 else []
    try:
        done = subprocess.run(["tesseract", "-", "-", "--psm", "11", "tsv"], input=png, capture_output=True, timeout=120, check=False)
    except FileNotFoundError:
        return []
    out = []
    for row in done.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = row.split("\t")
        if len(c) == 12 and c[11].strip() and float(c[10]) > 40:
            x, y, w, h = map(int, c[6:10])
            out.append({"text": c[11], "confidence": float(c[10]) / 100, "box": [x, y, x + w, y + h]})
    return out


def text_only(doc: pymupdf.Document) -> pymupdf.Document:
    """A copy that shows only the text layers. Without layers it is the same drawing."""
    layers = doc.get_ocgs()
    on = [x for x, o in layers.items() if kind(o["name"]) in ("text", "tag", "gridtag") or re.search(r"DIM", o["name"].rsplit("|", 1)[-1], re.I) and not re.search("HIDE", o["name"], re.I)]
    if not on:
        return doc
    doc.set_layer(-1, basestate="OFF", on=on, off=[x for x in layers if x not in on])
    return pymupdf.open(stream=doc.tobytes(), filetype="pdf")


def lines(page: pymupdf.Page, helper: str | None, rings: list[dict] = ()) -> list[dict]:
    """Every line of text once: {text, box, up}. Overlapping passes that read the same line are merged."""
    R, found = page.rect, []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = " ".join(s["text"] for s in ln["spans"]).strip()
            if t and t.isprintable():
                found.append({"text": t, "box": list(ln["bbox"]), "confidence": 1.0, "typed": True})
    tw, th = R.width / ACROSS, R.height / DOWN
    ready = page.get_displaylist()  # the page is worked out once, then drawn many times

    def tile(k: int):
        i, j = k % ACROSS, k // ACROSS
        c = pymupdf.Rect(max(0, i * tw - OVERLAP), max(0, j * th - OVERLAP), min(R.width, (i + 1) * tw + OVERLAP), min(R.height, (j + 1) * th + OVERLAP))
        pm = ready.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), clip=c, alpha=False)
        im = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
        wipe = ImageDraw.Draw(im)
        for r in rings:  # door and window marks are read on their own, and must not leak into room names
            wipe.rectangle([(r["box"][0] - c.x0 - .5) * ZOOM, (r["box"][1] - c.y0 - .5) * ZOOM, (r["box"][2] - c.x0 + .5) * ZOOM, (r["box"][3] - c.y0 + .5) * ZOOM], fill="white")
        buf = io.BytesIO()
        im.save(buf, "PNG", compress_level=1)
        return c, buf.getvalue()
    tiles = [tile(k) for k in range(ACROSS * DOWN)]  # one at a time: the PDF library is not thread safe
    with ThreadPoolExecutor(4) as pool:
        for c, words in zip([t[0] for t in tiles], pool.map(lambda t: _ocr(t[1], helper), tiles)):
            for w in words:
                a, b, x, y = w["box"]
                found.append({"text": w["text"].translate(LOOKALIKE) if re.search(r"[А-Яа-я]", w["text"]) else w["text"], "confidence": w["confidence"], "typed": False,
                              "box": [c.x0 + a / ZOOM, c.y0 + b / ZOOM, c.x0 + x / ZOOM, c.y0 + y / ZOOM]})
    out: list[dict] = []
    for w in sorted(found, key=lambda w: (-len(w["text"]) if w["confidence"] >= .5 else 0, -w["confidence"])):
        a, b, x, y = w["box"]
        area = max((x - a) * (y - b), .01)
        if not any(min(x, o["box"][2]) > max(a, o["box"][0]) and min(y, o["box"][3]) > max(b, o["box"][1])
                   and (min(x, o["box"][2]) - max(a, o["box"][0])) * (min(y, o["box"][3]) - max(b, o["box"][1])) > .45 * area for o in out):
            out.append({**w, "box": [round(v, 1) for v in w["box"]], "up": y - b > 1.4 * (x - a) and len(w["text"]) > 2})
    return out


def clean_tag(text: str, fire: bool) -> str | None:
    """`WS)` is W5 and `HDIA` on a fire door layer is FD1A: only shapes that a tag can have are accepted."""
    t = re.sub(r"[^A-Z0-9]", "", text.upper().translate(LOOKALIKE))
    if fire and "D" in t[:2]:
        t = "FD" + t.split("D", 1)[1]
    m = re.match(r"^(FD|DW|SD|GL|RS|KV|D|W|S|V)(.*)$", t)
    if not m:
        return None
    rest = re.sub(r"^[SO1ILZ]", lambda q: {"S": "5", "O": "0", "I": "1", "L": "1", "Z": "2", "1": "1"}[q[0]], m[2])
    return m[1] + rest if TAG.match(m[1] + rest) else None


def tags(page: pymupdf.Page, rings: list[dict], helper: str | None) -> list[dict]:
    """Door and window marks sit in circles, which spoils reading. Each ring is wiped and all of them are read on one sheet."""
    if not rings:
        return []
    CW, CH, COLS = 260, 130, 8
    ready = page.get_displaylist()
    sheet = Image.new("L", (COLS * CW, math.ceil(len(rings) / COLS) * CH), 255)
    for k, ring in enumerate(rings):
        c = pymupdf.Rect(ring["box"])
        z = 180 / c.width
        pm = ready.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=c, alpha=False, colorspace=pymupdf.csGRAY)
        im = Image.frombytes("L", (pm.width, pm.height), pm.samples).point(lambda v: 255 if v > 100 else 0)
        w, h = im.size
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).ellipse((w * .09, h * .09, w * .91, h * .91), fill=255)
        clean = Image.new("L", im.size, 255)
        clean.paste(im, mask=mask)
        sheet.paste(clean.crop((0, int(h * .22), w, int(h * .78))), (k % COLS * CW + 30, k // COLS * CH + 15))
    buf = io.BytesIO()
    sheet.save(buf, "PNG")
    votes: dict[int, Counter] = {}
    for w in _ocr(buf.getvalue(), helper):
        a, b, x, y = w["box"]
        k = int((b + y) / 2 // CH) * COLS + int((a + x) / 2 // CW)
        if k < len(rings) and (t := clean_tag(w["text"], rings[k]["fire"])):
            votes.setdefault(k, Counter())[t] += w["confidence"]
    return [{"tag": votes[k].most_common(1)[0][0] if k in votes else None, "box": r["box"], "at": [(r["box"][0] + r["box"][2]) / 2, (r["box"][1] + r["box"][3]) / 2]} for k, r in enumerate(rings)]
