"""The plan reader against drawings whose true sizes are known, and against bad files."""

import io
import uuid

import ezdxf
import pytest
from PIL import Image, ImageDraw
from reportlab.pdfgen.canvas import Canvas
from spine_geometry.dxf_export import build_dxf, dxf_bytes

from spine_agents.design import DesignRequest, RuleDesignAgent
from spine_agents.reader import ReadError, read_plan, words

NS = uuid.UUID(int=4)
E, P, W, D = 230, 115, 9000, 7000  # outside wall, inside wall, overall size in mm
DOORS = {(1500, 2500), (4000, 4800)}


def plan(text="two-bedroom flat, 9 by 8.6 m"):
    return RuleDesignAgent().propose(DesignRequest(instruction=text, namespace=NS)).plan


def faces():
    """Two thin lines per wall: two rooms side by side, a front door, an inside door, two windows."""
    x = 5000
    out = [(0, 0, 1500, 0), (2500, 0, W, 0), (W, 0, W, D), (W, D, 0, D), (0, D, 0, 0),
           (E, E, 1500, E), (2500, E, x - 57, E), (x + 58, E, W - E, E), (W - E, E, W - E, D - E),
           (W - E, D - E, x + 58, D - E), (x - 57, D - E, E, D - E), (E, D - E, E, E)]
    for f in (x - 57, x + 58):
        out += [(f, E, f, 4000), (f, 4800, f, D - E)]
    out += [(1500, 0, 1500, E), (2500, 0, 2500, E), (x - 57, 4000, x + 58, 4000), (x - 57, 4800, x + 58, 4800)]
    out += [(E // 2, 2500, E // 2, 4500), (W - E // 2, 2500, W - E // 2, 4500)]  # glass
    out += [(6500, 5000, 8000, 5000), (8000, 5000, 8000, 3000), (8000, 3000, 6500, 3000), (6500, 3000, 6500, 5000)]
    out += [(0, -900, W, -900), (0, -1050, 0, -750), (W, -1050, W, -750),
            (-900, 0, -900, D), (-1050, 0, -750, 0), (-1050, D, -750, D)]  # dimension lines
    return out


def check(r, slack):
    k = r.scale.mm_per_unit if r.scale else None
    assert k, r.questions
    assert len(r.walls) == 5
    xs = [v * k for w in r.walls for v in (w.p1[0], w.p2[0])]
    ys = [v * k for w in r.walls for v in (w.p1[1], w.p2[1])]
    longest = max(xs) - min(xs), max(ys) - min(ys)
    assert longest[0] == pytest.approx(W - E, abs=E + slack) and longest[1] == pytest.approx(D - E, abs=E + slack)
    thick = sorted(w.thickness * k for w in r.walls)
    assert thick[0] == pytest.approx(P, abs=slack) and thick[-1] == pytest.approx(E, abs=slack)
    assert sorted(o.kind for o in r.openings) == ["door", "door", "window", "window"]
    doors = sorted(o.width * k for o in r.openings if o.kind == "door")
    assert doors == [pytest.approx(800, abs=slack), pytest.approx(1000, abs=slack)]


def test_a_dxf_we_wrote_reads_back_exactly():
    true = plan()
    r = read_plan(dxf_bytes(true))
    assert r.scale.mm_per_unit == 1.0 and r.scale.basis == "the unit stored in the DXF file"
    assert len(r.openings) == len(true.doors()) + len(true.windows())
    assert sorted(o.width for o in r.openings if o.kind == "door") == sorted(d.geometry.width for d in true.doors())
    assert sorted(o.width for o in r.openings if o.kind == "window") == sorted(
        w.geometry.width for w in true.windows())
    assert {(x.name, x.room_kind) for x in r.rooms} == {(x.props.name, x.props.room_kind) for x in true.rooms()}


def test_a_dxf_without_units_or_layers_gets_its_scale_from_printed_sizes():
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 0
    msp = doc.modelspace()
    for x1, y1, x2, y2 in faces():
        msp.add_line((x1 / 1000, y1 / 1000), (x2 / 1000, y2 / 1000))  # drawn in metres, but it does not say so
    msp.add_text("9000", height=0.25).set_placement((4.2, -0.8))
    msp.add_text("7000", height=0.25, rotation=90).set_placement((-1.0, 3.2))
    out = io.StringIO()
    doc.write(out)
    r = read_plan(out.getvalue().encode())
    assert r.scale.agree == 2 and r.scale.mm_per_unit == pytest.approx(1000, rel=0.001)
    check(r, 2)


def pdf(scale_text=None, sizes=True):
    k = 72 / 25.4 / 100  # 1:100
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(400, 340))
    c.setLineWidth(0.3)
    c.translate(60, 60)
    for a in faces():
        c.line(*(v * k for v in a))
    c.setFont("Helvetica", 7)
    if sizes:
        c.drawCentredString(4500 * k, -880 * k, "9000")
        c.saveState()
        c.translate(-920 * k, 3500 * k)
        c.rotate(90)
        c.drawCentredString(0, 0, "7000")
        c.restoreState()
    c.drawString(1500 * k, 3500 * k, "LIVING")
    c.drawString(6000 * k, 1500 * k, "BED ROOM")
    if scale_text:
        c.drawString(150, -40, scale_text)
    c.save()
    return buf.getvalue()


def test_a_pdf_with_lines_is_read_without_any_helper():
    r = read_plan(pdf())
    assert r.kind == "pdf" and r.scale.agree == 2
    check(r, 5)
    assert {(x.name, x.room_kind) for x in r.rooms} == {("Living", "living"), ("Bed room", "bedroom")}
    assert any("How high" in q for q in r.questions)  # never guessed


def test_the_scale_note_is_used_but_a_disagreement_is_said():
    r = read_plan(pdf("SCALE 1:100", sizes=False))
    assert r.scale.agree == 1 and "1:100" in r.scale.basis and any("scale right" in q for q in r.questions)
    r = read_plan(pdf("SCALE 1:50"))
    assert r.scale.mm_per_unit == pytest.approx(25.4 / 72 * 100, rel=0.01) and "do not match" in " ".join(r.notes)


def picture(solid=False, tilt=0.0):
    px = 0.12
    img = Image.new("RGB", (1400, 1150), "white")
    d = ImageDraw.Draw(img)
    for a in faces():
        d.line([160 + a[0] * px, 990 - a[1] * px, 160 + a[2] * px, 990 - a[3] * px], fill="black", width=2)
    img = img.rotate(tilt, fillcolor="white", resample=Image.Resampling.BICUBIC)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("tilt", [0, 1.0, -1.5])
def test_a_picture_gives_walls_but_never_an_invented_scale(tilt):
    r = read_plan(picture(tilt=tilt))  # no helper, so no text and no sizes
    assert r.scale is None and any("How long is one wall" in q for q in r.questions)
    assert len(r.walls) == 5 and len(r.openings) == 4
    assert bool(r.notes and "tilted" in r.notes[0]) == bool(tilt)


@pytest.mark.parametrize("data,words_", [
    (b"", "empty"), (b"AC1032" + b"\0" * 50, "DWG"), (b"%PDF-1.4 nonsense", "could not be opened"),
    (b"\x89PNG\r\n\x1a\nbroken", "could not be opened"), (b"hello there", "could not be opened"),
    (b"x" * 9_000_000, "over 8 MB")])
def test_bad_files_give_a_plain_message(data, words_):
    with pytest.raises(ReadError, match=words_):
        read_plan(data)


def test_a_missing_page_is_said():
    with pytest.raises(ReadError, match="Page 4 does not exist"):
        read_plan(pdf(), page=4)


@pytest.mark.parametrize("text,mm", [
    ("3600", 3600), ("3,600", 3600), ("3.60 m", 3600), ("3.60", 3600), ("360 cm", 3600), ("12'-6\"", 3810),
    ("12'", 3658), ("10’ 6”", 3200), ("9'-0 1/2\"", 2756), ("12", None), ("1:100", None), ("BED 1", None),
    ("120000", None), ("7'-14\"", None), ("150", None)])
def test_printed_lengths(text, mm):
    assert words.length_mm(text) == mm


def test_room_sizes_and_names():
    assert words.size_mm("12'0\" x 10'6\"") == (3658, 3200) and words.size_mm("3.6 x 3.0 m") == (3600, 3000)
    assert words.size_mm("3600 x 3000") == (3600, 3000) and words.size_mm("A x B") is None
    kinds = {"M. BEDROOM": "bedroom", "TOILET 2": "bathroom", "LIVING / DINING": "living", "W.C.": "wc",
             "Kitchen": "kitchen", "Living and kitchen": "living_kitchen", "POOJA": "store", "SECTION A-A": None}
    assert {k: words.room_kind(k) for k in kinds} == kinds


def test_the_title_block_and_furniture_are_not_walls():
    doc = build_dxf(plan())
    msp = doc.modelspace()
    for e in list(msp):
        e.dxf.layer = "0"  # no layer names to lean on
    for y in (-3000, -3200):
        msp.add_line((-2000, y), (12000, y))
    out = io.StringIO()
    doc.write(out)
    r = read_plan(out.getvalue().encode())
    assert len(r.walls) == 8
