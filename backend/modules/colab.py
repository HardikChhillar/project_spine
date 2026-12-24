"""Brings in the report made by colab/site_vision.ipynb. The zip is read in memory and never unpacked to disk.

Every photo goes through the same cleaning as any other site photo. What the notebook found is only a suggestion: a person says
yes or no to each one, and a confirmed fault becomes a snag. Counts never change the store.
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
import zipfile
from datetime import date
from typing import Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend import ROOT
from backend.core import audit, db
from backend.core.auth import User, require
from backend.modules import boq, handover, site
from kaya import eyes

router = APIRouter(prefix="/api/projects/{pid}/site/colab")
MOST, INSIDE, PHOTOS = 200 * 1024 * 1024, 300 * 1024 * 1024, 80


class Found(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["material", "fault"]
    label: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9 ,()/-]+$")
    confidence: float = Field(ge=0, le=1)
    box: tuple[float, float, float, float]  # parts of the width and height, 0 to 1


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: str = Field(pattern=r"^photos/[A-Za-z0-9_-]{1,60}\.jpg$")
    name: str = Field(default="", max_length=200)
    found: list[Found] = Field(default=[], max_length=200)


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["spine-site-1"]
    model: str = Field(default="", max_length=100)
    photos: list[Shot] = Field(min_length=1, max_length=PHOTOS)


def unpack(data: bytes) -> tuple[Report, dict[str, bytes]]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = {i.filename: i for i in z.infolist()}
            if len(infos) > PHOTOS + 20 or sum(i.file_size for i in infos.values()) > INSIDE:
                raise HTTPException(400, "This report is too large. Use fewer photos.")
            if "site_report.json" not in infos or infos["site_report.json"].file_size > 5_000_000:
                raise HTTPException(400, "This is not a report from the Spine notebook: site_report.json is missing")
            report = Report.model_validate_json(z.read("site_report.json"))
            if len({p.file for p in report.photos}) < len(report.photos):
                raise HTTPException(400, "The report lists a photo twice")
            files = {}
            for p in report.photos:
                if p.file not in infos:
                    raise HTTPException(400, f"{p.file} is missing from the report")
                if infos[p.file].file_size > eyes.MAX_BYTES:
                    raise HTTPException(400, f"{p.file} is too large")
                files[p.file] = z.read(p.file)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(400, f"The report is not in the right form ({'.'.join(str(x) for x in first['loc'])}: {first['msg']}). Run the newest notebook again.") from exc
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError, zipfile.zlib.error) as exc:
        raise HTTPException(400, "This is not a readable zip file") from exc
    return report, files


@router.post("")
def import_report(pid: int, user: User, file: UploadFile = File(...)):
    require(user, "site.edit")
    data = file.file.read(MOST + 1)
    if len(data) > MOST:
        raise HTTPException(413, "The report is larger than 200 MB")
    report, files = unpack(data)
    today, added, known, count = date.today().isoformat(), 0, 0, 0
    for p in report.photos:
        try:
            photo = site.add_photo(pid, user, files[p.file], "work", today, "colab")
        except HTTPException as exc:
            if exc.status_code != 409:
                raise HTTPException(exc.status_code, f"{p.name or p.file}: {exc.detail}. {added} photo{'s' if added != 1 else ''} before it {'were' if added != 1 else 'was'} saved.") from exc
            known += 1  # the same photo was brought in before, with its findings
            continue
        added += 1
        groups: dict[tuple, list[Found]] = {}
        for f in p.found:
            groups.setdefault((f.kind, f.label.lower()), []).append(f)
        with db.tx() as con:
            for (kind, label), fs in groups.items():
                body = {"confidence": round(max(f.confidence for f in fs), 2), "boxes": [[round(min(1, max(0, v)), 4) for v in f.box] for f in fs]}
                con.execute("insert into findings(project_id,photo_id,kind,label,count,body,created_at) values(?,?,?,?,?,?,?)", (pid, photo["id"], kind, label, len(fs), json.dumps(body), db.now()))
                count += 1
    with db.tx() as con:
        audit.record(con, user, "colab.imported", pid, photos=added, already_here=known, findings=count, model=report.model)
    return {"photos": added, "known": known, "findings": count}


@router.get("/photos.zip")
def photo_pack(pid: int, user: User):
    """The newest site photos to choose in the notebook. Only photos in which this Mac looked for faces and hid them."""
    out, n = io.BytesIO(), 0
    with db.read() as con, zipfile.ZipFile(out, "w") as z:
        boq.load(con, pid)
        for r in con.execute("select id, file, body from photos where project_id=? and kind='work' and source<>'colab' order by id desc", (pid,)):
            path = db.uploads_dir() / r["file"]
            if n < 60 and json.loads(r["body"]).get("looked") and path.is_file():
                z.write(path, f"photo-{r['id']}.jpg")
                n += 1
    if not n:
        raise HTTPException(404, "No site photos yet. Add them in Site > Photos first.")
    return Response(out.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="spine-photos.zip"'})


class Answer(BaseModel):
    yes: bool
    place: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=300)


@router.post("/{finding}")
def answer(pid: int, finding: int, data: Answer, user: User):
    require(user, "site.edit")
    with db.tx() as con:
        r = con.execute("select * from findings where id=? and project_id=?", (finding, pid)).fetchone()
        if r is None:
            raise HTTPException(404, "Finding not found")
        if r["status"] != "new":
            raise HTTPException(409, "This was already answered")
        snag = None
        if data.yes and r["kind"] == "fault":
            snag = handover.add_snag(con, pid, user, data.place.strip() or "Place not given", r["label"].capitalize() + (f". {data.note.strip()}" if data.note.strip() else ""), r["photo_id"])
        con.execute("update findings set status=?, decided_by=? where id=?", ("yes" if data.yes else "no", user["id"], finding))
        audit.record(con, user, "finding.confirmed" if data.yes else "finding.dismissed", pid, finding=finding, label=r["label"], count=r["count"], photo=r["photo_id"])
    return {"ok": True, "snag": snag}


def listing(con: sqlite3.Connection, pid: int) -> list[dict]:
    return [{**{k: r[k] for k in ("id", "photo_id", "kind", "label", "count", "status")}, **json.loads(r["body"])} for r in con.execute("select * from findings where project_id=? order by status<>'new', id desc limit 400", (pid,))]


@router.get("")
def get_findings(pid: int, user: User):
    with db.read() as con:
        boq.load(con, pid)
        return listing(con, pid)


@router.get("/notebook")
def notebook(pid: int, user: User):
    return FileResponse(ROOT / "colab" / "site_vision.ipynb", media_type="application/x-ipynb+json", filename="site_vision.ipynb")
