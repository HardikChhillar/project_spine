"""What is in a site photo. Two local tools, nothing sent anywhere:

- Apple's Vision framework (`look.swift`): people and faces, text and handwriting.
- An open image model (CLIP ViT-B/16, MIT licence): which kind of work or material it looks like, and whether that
  material looks damaged. `words.npz` holds the phrases it compares with, already turned into numbers.
  Tried on 38 open photos: usually right among its first three guesses, often wrong on its first. So it only suggests.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageFilter, ImageOps

HERE = Path(__file__).parent
MODEL_URL = "https://huggingface.co/Xenova/clip-vit-base-patch16/resolve/342fdf2f67aded64d138ff074745fb4a5d2bba5f/onnx/vision_model_quantized.onnx"
MODEL_SHA = "44eece4fe5fe4e0359a88268a327adf758633a1aade3917690b952bef1501f96"
MAX_BYTES, MAX_PIXELS, MAX_SIDE = 25 * 1024 * 1024, 60_000_000, 2000
MATERIALS = {"cement": ("cement",), "bricks": ("bricks", "fly_ash_brick"), "blocks": ("block",), "sand": ("sand",), "aggregate": ("aggregate", "gravel", "boulder", "stone", "murum"), "steel": ("steel", "binding_wire", "mild_steel"),
             "pipes": ("pipe", "conduit"), "tiles": ("tile", "marble", "granite", "kota"), "timber": ("wood", "plywood", "timber", "batten"), "paint": ("paint", "primer", "putty"), "glass": ("glass",), "cable": ("wire", "cable")}
_lock = threading.Lock()


class PhotoError(ValueError):
    pass


def looks_like(material: str) -> str | None:
    """The kind of thing a catalog material is, in the model's own words."""
    low = material.lower()
    if "block_adhesive" in low or "glass_" in low and "fibre" in low:
        return None
    return next((k for k, parts in MATERIALS.items() if any(p in low for p in parts)), None)


# ---------------------------------------------------------------- photo in
def open_photo(data: bytes) -> tuple[Image.Image, str | None]:
    """The picture turned the right way up, and when the camera says it was taken."""
    if len(data) > MAX_BYTES:
        raise PhotoError("Photos may be at most 25 MB")
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"hevc", b"msf1"):
        data = _heic(data)
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP"):
                raise PhotoError("Use a JPEG, PNG, WebP or HEIC photo")
            if im.width * im.height > MAX_PIXELS:
                raise PhotoError("That photo has too many pixels")
            taken = im.getexif().get_ifd(0x8769).get(0x9003)
            im.load()
            rgb = ImageOps.exif_transpose(im).convert("RGB")
    except PhotoError:
        raise
    except Exception as exc:  # noqa: BLE001 - Pillow raises many kinds for damaged files
        raise PhotoError("That file could not be read as a photo") from exc
    if max(rgb.size) > MAX_SIDE:
        rgb.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    fresh = Image.new("RGB", rgb.size)  # a new picture: no location, camera number or other hidden data
    fresh.paste(rgb)
    return fresh, str(taken) if taken else None


def _heic(data: bytes) -> bytes:
    import tempfile
    if not shutil.which("sips"):
        raise PhotoError("Save the photo as JPEG first")
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "in.heic", Path(d) / "out.jpg"
        a.write_bytes(data)
        done = subprocess.run(["sips", "-s", "format", "jpeg", str(a), "--out", str(b)], capture_output=True, timeout=40, check=False)
        if done.returncode or not b.is_file():
            raise PhotoError("That HEIC photo could not be read")
        return b.read_bytes()


def jpeg(im: Image.Image, quality: int = 86) -> bytes:
    out = io.BytesIO()
    im.save(out, "JPEG", quality=quality)
    return out.getvalue()


def helper(folder: Path) -> str | None:
    """The small macOS program. Built once from the source beside this file."""
    source, target = HERE / "look.swift", folder / "kaya-look"
    with _lock:
        if not target.is_file() or target.stat().st_mtime < source.stat().st_mtime:
            if not shutil.which("swiftc"):
                return None
            folder.mkdir(parents=True, exist_ok=True)
            if subprocess.run(["swiftc", "-O", str(source), "-o", str(target)], capture_output=True, timeout=180, check=False).returncode:
                return None
    return str(target)


def look(im: Image.Image, program: str | None) -> dict | None:
    """People, faces and text. None when this computer cannot look."""
    if not program:
        return None
    try:
        done = subprocess.run([program], input=jpeg(im, 92), capture_output=True, timeout=40, check=True)
        return json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _share(a: list[int], b: list[int]) -> float:
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return 0.0 if w <= 0 or h <= 0 else w * h / max(1, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def once(boxes: list[list[int]]) -> list[list[int]]:
    """The same person seen in several parts of the photo counts once."""
    out: list[list[int]] = []
    for b in sorted(boxes, key=lambda b: -(b[2] - b[0]) * (b[3] - b[1])):
        if not any(_share(b, o) > 0.5 for o in out):
            out.append(b)
    return out


def hide_faces(im: Image.Image, faces: list[list[int]]) -> None:
    for x0, y0, x1, y1 in faces:
        dx, dy = (x1 - x0) // 4, (y1 - y0) // 4
        box = max(0, x0 - dx), max(0, y0 - dy), min(im.width, x1 + dx), min(im.height, y1 + dy)
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        part = im.crop(box)
        small = part.resize((max(1, part.width // 14), max(1, part.height // 14)), Image.Resampling.BOX)
        im.paste(small.resize(part.size, Image.Resampling.NEAREST).filter(ImageFilter.GaussianBlur(4)), box[:2])


# ---------------------------------------------------------------- what it looks like
def fetch(path: Path) -> None:
    """Get the model once. The file must be exactly the one tested here."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part, seen = path.with_suffix(".part"), hashlib.sha256()
    try:
        with httpx.stream("GET", MODEL_URL, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
            r.raise_for_status()
            for chunk in r.iter_bytes(1 << 20):
                seen.update(chunk)
                f.write(chunk)
        if seen.hexdigest() != MODEL_SHA:
            raise PhotoError("The downloaded file is not the expected one, so it was not used")
        part.replace(path)
    except (httpx.HTTPError, OSError) as exc:
        raise PhotoError("The download did not finish. Check the internet connection and free disk space.") from exc
    finally:
        part.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def _model(path: str):
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.intra_op_num_threads = 3
    return ort.InferenceSession(path, o, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=1)
def _words() -> tuple[list[list[str]], np.ndarray]:
    with np.load(HERE / "words.npz") as d:
        return json.loads(str(d["names"])), d["vec"].astype(np.float32)


_MEAN, _STD = np.array([.48145466, .4578275, .40821073], np.float32), np.array([.26862954, .26130258, .27577711], np.float32)


def _scores(im: Image.Image, model: Path) -> np.ndarray:
    k = 224 / min(im.size)
    im = im.resize((max(224, round(im.width * k)), max(224, round(im.height * k))), Image.Resampling.BICUBIC)
    x, y = (im.width - 224) // 2, (im.height - 224) // 2
    a = ((np.asarray(im.crop((x, y, x + 224, y + 224)), np.float32) / 255 - _MEAN) / _STD).transpose(2, 0, 1)[None]
    with _lock:
        s = _model(str(model))
        v = s.run(None, {s.get_inputs()[0].name: a})[0][0]
    return 100 * _words()[1] @ (v / np.linalg.norm(v))


def _rank(scores: np.ndarray, kind: str) -> dict[str, float]:
    best: dict[str, float] = {}
    for (k, name, _), v in zip(_words()[0], scores):
        if k == kind or k == "other":
            best[name] = max(best.get(name, -1e9), float(v))
    e = np.exp(np.array(list(best.values())) - max(best.values()))
    return {n: round(float(p), 3) for n, p in sorted(zip(best, e / e.sum()), key=lambda x: -x[1])}


def recognise(im: Image.Image, model: Path) -> dict | None:
    """How much the photo looks like each kind of work and each material. "none" means neither."""
    if not model.is_file():
        return None
    s = _scores(im, model)
    return {"work": _rank(s, "stage"), "material": _rank(s, "material")}


def damage(im: Image.Image, kind: str | None, model: Path) -> dict | None:
    """Compares undamaged and damaged phrases for one material, over the whole photo and nine parts of it."""
    names, _ = _words()
    if not model.is_file() or not kind or not any(k == "bad" and n == kind for k, n, _ in names):
        return None

    def one(part: Image.Image) -> tuple[float, str]:
        s = _scores(part, model)
        good = max(float(v) for (k, n, _), v in zip(names, s) if k == "good" and n == kind)
        bad, words = max((float(v), p) for (k, n, p), v in zip(names, s) if k == "bad" and n == kind)
        return 1 / (1 + float(np.exp(good - bad))), words
    whole, words = one(im)
    w, h, spots = im.width / 2, im.height / 2, []
    for gy in range(3):
        for gx in range(3):
            box = [int(gx * w / 2), int(gy * h / 2), int(gx * w / 2 + w), int(gy * h / 2 + h)]
            p, said = one(im.crop(tuple(box)))
            if p >= 0.7:
                spots.append({"box": box, "score": round(p, 2), "says": said})
    spots.sort(key=lambda x: -x["score"])
    return {"kind": kind, "score": round(whole, 2), "says": words if whole >= 0.35 else "", "spots": spots[:3],
            "level": "likely" if whole >= 0.7 else "look" if whole >= 0.35 or spots else "none"}
