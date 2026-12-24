"""Writes colab/site_vision.ipynb. Change the cells here, then run: .venv/bin/python tools/make_notebook.py"""
import json
from pathlib import Path

CELLS = [
("md", """# Spine: look through site photos
This notebook looks for material and faults in many site photos, or in one video. It makes `site_report.zip` for Spine.

**Before you start:** Runtime > Change runtime type > **T4 GPU** > Save. Then run the cells from top to bottom.

**Privacy:** your photos go to Google's computers while this runs. Use the zip from Spine (Site > Colab report > Photos with faces hidden). A video, or photos from elsewhere, still show faces, so leave out people, number plates and private papers.

What it finds is a suggestion. You confirm or refuse every finding in Spine. It can miss faults, and it does not measure quantities."""),
("code", """# 1. Get ready (about 2 minutes the first time)
%pip install -q "transformers>=4.51,<6" pillow
import torch
print("GPU ready" if torch.cuda.is_available() else "No GPU: choose Runtime > Change runtime type > T4 GPU, or go on slowly")"""),
("code", """# 2. What to look for. You can change these words. Use short English names.
MATERIAL = ["cement bag", "brick stack", "concrete block", "steel rebar", "pipe", "tile box", "sand pile", "gravel pile", "wood plank", "scaffolding"]
FAULTS = ["crack in wall", "broken brick", "broken tile", "torn cement bag", "rusted steel", "exposed rebar", "water leak stain", "honeycomb concrete"]
SURE_MATERIAL, SURE_FAULT = 0.35, 0.30   # 0 to 1. Higher finds less, but with fewer mistakes
VIDEO_EVERY = 2.0                        # look at the video once in this many seconds
MOST = 60                                # most photos in one report (Spine takes up to 80)"""),
("code", """# 3. Choose the zip of photos from Spine, or photos, or one video
from google.colab import files
uploads = files.upload()"""),
("code", """# 4. Tools (nothing to change here)
import io, json, os, re, tempfile, zipfile
from PIL import Image, ImageOps

def shrink(im):
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((1600, 1600))
    return im

def pictures(uploads):
    out, flat = [], {}
    for name, data in uploads.items():
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                flat.update({n: z.read(n) for n in z.namelist() if n.lower().endswith(".jpg")})
        else:
            flat[name] = data
    for name, data in flat.items():
        if name.lower().endswith((".mp4", ".mov", ".avi", ".mkv", ".webm")):
            import cv2
            with tempfile.NamedTemporaryFile(suffix=os.path.splitext(name)[1], delete=False) as f:
                f.write(data)
            video = cv2.VideoCapture(f.name)
            step = max(1, round((video.get(cv2.CAP_PROP_FPS) or 25) * VIDEO_EVERY))
            n = 0
            while len(out) < MOST and video.grab():
                if n % step == 0:
                    ok, frame = video.retrieve()
                    if ok:
                        out.append((f"{name} at {n // step * VIDEO_EVERY:g} s", shrink(Image.fromarray(frame[:, :, ::-1]))))
                n += 1
            video.release()
            os.unlink(f.name)
        else:
            try:
                out.append((name, shrink(Image.open(io.BytesIO(data)))))
            except Exception:
                print("Left out, not a photo this notebook can open:", name)
    if len(out) > MOST:
        print(f"Only the first {MOST} of {len(out)} pictures are used")
    return out[:MOST]

def share(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0
    both = w * h
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)

def tidy(found, size, wanted, kind):
    "Keep the surest of boxes that lie on each other, and only names from the list."
    out = []
    for score, label, box in sorted(found, key=lambda f: -f[0]):
        name = next((w for w in wanted if w == label.strip().lower()), None) or next((w for w in wanted if label.strip() and label.strip().lower() in w), None)
        big = (box[2] - box[0]) * (box[3] - box[1]) > 0.95 * size[0] * size[1]
        if name is None or big or any(share(box, o[2]) > 0.6 for o in out):
            continue
        out.append((score, name, box))
    clip = lambda v: round(min(1.0, max(0.0, float(v))), 4)
    return [{"kind": kind, "label": n, "confidence": round(float(s), 3), "box": [clip(b[0] / size[0]), clip(b[1] / size[1]), clip(b[2] / size[0]), clip(b[3] / size[1])]} for s, n, b in out][:100]

def report(pics, detect, model=""):
    "detect(image, words, sure) gives a list of (score, label, box in pixels)."
    photos, blob = [], io.BytesIO()
    with zipfile.ZipFile(blob, "w") as z:
        for n, (name, im) in enumerate(pics, 1):
            found = tidy(detect(im, MATERIAL, SURE_MATERIAL), im.size, MATERIAL, "material") + tidy(detect(im, FAULTS, SURE_FAULT), im.size, FAULTS, "fault")
            jpg = io.BytesIO()
            im.save(jpg, "JPEG", quality=90)
            z.writestr(f"photos/{n:03d}.jpg", jpg.getvalue())
            photos.append({"file": f"photos/{n:03d}.jpg", "name": name[:200], "found": found})
            print(f"{n} of {len(pics)}: {name}: {len(found)} found")
        z.writestr("site_report.json", json.dumps({"format": "spine-site-1", "model": model, "photos": photos}))
    return blob.getvalue(), photos"""),
("code", """# 5. Load the model (about 1 GB, once in each session)
from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor
NAME = "IDEA-Research/grounding-dino-base"
device = "cuda" if torch.cuda.is_available() else "cpu"
processor = AutoProcessor.from_pretrained(NAME)
net = AutoModelForZeroShotObjectDetection.from_pretrained(NAME).to(device).eval()

def detect(im, words, sure):
    inputs = processor(images=im, text=" . ".join(words) + " .", return_tensors="pt").to(device)
    with torch.no_grad():
        out = net(**inputs)
    r = processor.post_process_grounded_object_detection(out, inputs.input_ids, threshold=sure, text_threshold=0.25, target_sizes=[im.size[::-1]])[0]
    names = r["text_labels"] if "text_labels" in r else r["labels"]
    return [(float(s), str(n), [float(v) for v in b]) for s, n, b in zip(r["scores"], names, r["boxes"])]
print("Model ready")"""),
("code", """# 6. Look, and show the first pictures
pics = pictures(uploads)
if not pics:
    raise SystemExit("No photos were chosen. Run cell 3 again.")
data, photos = report(pics, detect, NAME)
from PIL import ImageDraw
from IPython.display import display
for (name, im), p in list(zip(pics, photos))[:6]:
    shown = im.copy()
    pen = ImageDraw.Draw(shown)
    for f in p["found"]:
        x0, y0, x1, y1 = (v * s for v, s in zip(f["box"], im.size * 2))
        pen.rectangle((x0, y0, x1, y1), outline="red" if f["kind"] == "fault" else "cyan", width=4)
        pen.text((x0 + 6, y0 + 4), f["label"], fill="yellow")
    shown.thumbnail((640, 640))
    display(shown)"""),
("code", """# 7. Download the report. In Spine: Site > Colab report > Bring in report
with open("site_report.zip", "wb") as f:
    f.write(data)
files.download("site_report.zip")"""),
]


def main() -> None:
    cells = []
    for n, (kind, text) in enumerate(CELLS):
        lines = [x + "\n" for x in text.split("\n")]
        lines[-1] = lines[-1][:-1]
        cell = {"cell_type": "markdown" if kind == "md" else "code", "id": f"cell-{n}", "metadata": {}, "source": lines}
        cells.append(cell if kind == "md" else {**cell, "execution_count": None, "outputs": []})
    book = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"name": "site_vision.ipynb", "provenance": []}, "kernelspec": {"display_name": "Python 3", "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    (Path(__file__).resolve().parents[1] / "colab" / "site_vision.ipynb").write_text(json.dumps(book, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
