"""The Colab notebook with its report, and the assistant that answers from records."""
import io
import json
import zipfile

import pytest
from PIL import Image

from backend import ROOT
from backend.core import localai
from backend.modules import assistant


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def job(people):
    c = people["owner"]
    return c, f"/api/projects/{ok(c.post('/api/projects', json={'name': 'House'}))['id']}", people


# ---------------------------------------------------------------- Colab
def picture(colour):
    out = io.BytesIO()
    Image.new("RGB", (640, 480), colour).save(out, "JPEG")
    return out.getvalue()


def made_by_notebook():
    """Runs the notebook's own cells, with a stand-in for the model that needs a GPU."""
    book = json.loads((ROOT / "colab" / "site_vision.ipynb").read_text())
    assert book["nbformat"] == 4 and all(c["cell_type"] == "markdown" or c["outputs"] == [] for c in book["cells"])
    code = ["".join(c["source"]) for c in book["cells"] if c["cell_type"] == "code"]
    for text in code:
        compile(text.replace("%pip", "# pip"), "cell", "exec")
    space: dict = {}
    for text in code:
        if text.startswith(("# 2.", "# 4.")):
            exec(text, space)

    def detect(im, wanted, sure):
        if "cement bag" in wanted:
            return [(.9, "cement bag", [10, 10, 100, 100]), (.8, "cement bag", [12, 12, 101, 101]), (.7, "cement bag", [200, 10, 300, 100]), (.6, "elephant", [1, 1, 5, 5])]
        return [(.55, "crack in wall", [300, 200, 400, 640])]
    pics = space["pictures"]({"a.jpg": picture((90, 80, 70)), "spine-photos.zip": zipped({}, [("b.jpg", picture((10, 80, 70)))]), "notes.txt": b"hello"})
    assert len(pics) == 2
    return space["report"](pics, detect, "test")[0]


def bring(c, base, data):
    return c.post(base + "/site/colab", files={"file": ("site_report.zip", data, "application/zip")})


def test_notebook_report_comes_in_and_is_answered(job):
    c, base, people = job
    data = made_by_notebook()
    assert bring(people["viewer"], base, data).status_code == 403
    assert ok(bring(c, base, data)) == {"photos": 2, "known": 0, "findings": 4}
    assert ok(bring(c, base, data)) == {"photos": 0, "known": 2, "findings": 0}
    got = ok(c.get(base + "/site/colab"))
    bags, crack = next(f for f in got if f["kind"] == "material"), next(f for f in got if f["kind"] == "fault")
    assert bags["count"] == 2 and all(0 <= v <= 1 for f in got for b in f["boxes"] for v in b)
    before = ok(c.get(base + "/site"))["stock"]
    assert ok(c.post(f"{base}/site/colab/{bags['id']}", json={"yes": True}))["snag"] is None and ok(c.get(base + "/site"))["stock"] == before
    assert ok(c.post(f"{base}/site/colab/{crack['id']}", json={"yes": True, "place": "Stair wall"}))["snag"]
    assert c.post(f"{base}/site/colab/{crack['id']}", json={"yes": False}).status_code == 409
    s = ok(c.get(base + "/handover"))["snags"]
    assert len(s) == 1 and s[0]["place"] == "Stair wall" and s[0]["photo_id"] == crack["photo_id"]
    assert c.get(base + "/site/colab/notebook").json()["nbformat"] == 4


def test_photos_for_colab_have_their_faces_hidden(job, monkeypatch):
    from kaya import eyes
    c, base, people = job
    assert c.get(base + "/site/colab/photos.zip").status_code == 404
    add = lambda colour: c.post(f"{base}/site/photos", files={"file": ("a.jpg", picture(colour), "image/jpeg")}, data={"kind": "work", "day": "2026-01-05"})  # noqa: E731
    monkeypatch.setattr(eyes, "look", lambda im, program: None)  # the face check fails
    bad = add((90, 80, 70))
    assert bad.status_code == 503 and "not saved" in bad.json()["detail"] and ok(c.get(base + "/site"))["photos"] == []
    monkeypatch.setattr(eyes, "look", lambda im, program: {"found": [{"kind": "face", "confidence": .9, "box": [10, 10, 90, 90], "text": ""}]})
    p = ok(add((90, 80, 70)))["photo"]
    with zipfile.ZipFile(io.BytesIO(c.get(base + "/site/colab/photos.zip").content)) as z:
        assert z.namelist() == [f"photo-{p['id']}.jpg"] and z.read(z.namelist()[0]) == c.get(f"{base}/site/photos/{p['id']}.jpg").content


def zipped(report, files=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        if report is not None:
            z.writestr("site_report.json", report if isinstance(report, str) else json.dumps(report))
        for n, b in files:
            z.writestr(n, b)
    return out.getvalue()


def test_bad_reports_are_refused(job):
    c, base, _ = job
    good = {"format": "spine-site-1", "photos": [{"file": "photos/001.jpg", "found": []}]}
    pic = [("photos/001.jpg", picture((1, 2, 3)))]
    bad = [b"not a zip", zipped(None, pic), zipped("{", pic), zipped(good), zipped({**good, "format": "x"}, pic), zipped({**good, "photos": [{"file": "../../etc/passwd"}]}, pic), zipped({**good, "photos": good["photos"] * 2}, pic),
           zipped({**good, "photos": [{"file": "photos/001.jpg", "found": [{"kind": "fault", "label": "<img src=x>", "confidence": .5, "box": [0, 0, 1, 1]}]}]}, pic), zipped(good, [("photos/001.jpg", b"no picture")])]
    for data in bad:
        assert bring(c, base, data).status_code == 400
    assert ok(c.get(base + "/site"))["photos"] == [] and ok(c.get(base + "/site/colab")) == []


# ---------------------------------------------------------------- the assistant
def say(c, base, q, **k):
    return ok(c.post(base + "/assistant", json={"question": q, **k}))


def test_finds_the_right_record(job):
    c, base, _ = job
    ok(c.post(f"{base}/boq/items", json={"item_id": "W1", "description": "Wall", "measure_as": "cum", "length": 60, "height": 3, "activity_id": "ACT-009"}))
    ok(c.post(base + "/papers", files={"file": ("contract.txt", b"Clause 12. The defect liability period is 14 months from the date of handover.\n" * 1, "text/plain")}, data={"kind": "contract"}))
    top = lambda q: say(c, base, q, ai=False)["sources"][0]  # noqa: E731
    assert top("What is the total cost of the BOQ?")["title"] == "BOQ total cost"
    assert top("defect liability period")["title"] == "contract.txt, page 1" and top("defect liability period")["paper"]
    assert "cement" in top("cement kitna khareedna baki hai")["title"].lower()
    assert "Handover" not in top("When does the work finish?")["title"]
    assert "rule" in top("how long should concrete curing be done")["title"].lower()
    assert say(c, base, "zxqv")["why"]


def test_ai_answer_must_be_in_the_sources(job, monkeypatch):
    c, base, _ = job
    reply = {"found": True, "answer": "The BOQ is empty.", "sources": [1]}
    monkeypatch.setattr(localai, "fill", lambda *a, **k: reply)
    assert say(c, base, "total cost of the BOQ")["answer"] == "The BOQ is empty."
    for bad in ({**reply, "answer": "It costs Rs 45,000."}, {**reply, "sources": []}, {**reply, "sources": [99]}, {**reply, "found": False}, {**reply, "answer": ""}, {}):
        reply = bad
        r = say(c, base, "total cost of the BOQ")
        assert r["answer"] is None and r["why"] and r["sources"]
    assert assistant.sound({"found": True, "answer": "It is 1,250.50 kg", "sources": [1]}, [{"title": "x", "text": "1250.50 kg"}], "") and not assistant.sound({"found": True, "answer": "It is 12 kg", "sources": [1]}, [{"title": "x", "text": "1250.50 kg"}], "")


def test_never_says_that_something_is_safe(job, monkeypatch):
    c, base, _ = job
    monkeypatch.setattr(localai, "fill", lambda *a, **k: pytest.fail("the model was asked"))
    for q in ("Is the building safe in an earthquake?", "will it collapse", "Is this plan legal?", "kya ghar surakshit hai"):
        r = say(c, base, q)
        assert r["answer"] is None and "qualified" in r["why"]
    source = [{"title": "Safety rating", "text": "Rating B."}]
    paper = [{"title": "spec", "text": "The defect liability period is 14 months."}]
    assert assistant.sound({"found": True, "answer": "14 months", "sources": [1]}, paper, "") and not assistant.sound({"found": True, "answer": "15 months", "sources": [1]}, paper, "")
    assert list(assistant.FORM["properties"]) == ["sources", "answer", "found"]
    assert not assistant.sound({"found": True, "answer": "Yes", "sources": [1]}, source, "is it good") and not assistant.sound({"found": True, "answer": "Everything here looks perfectly fine", "sources": [1]}, source, "is it good")


def test_works_without_ollama(job, monkeypatch):
    c, base, _ = job
    monkeypatch.setattr(localai, "OLLAMA", "http://127.0.0.1:9")
    r = say(c, base, "total cost of the BOQ")
    assert r["answer"] is None and "Ollama" in r["why"] and r["sources"]
