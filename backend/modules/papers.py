"""Project papers: certificates, drawings, reports, warranties. Their text is read here so the assistant can quote them."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import uuid

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image

from backend.core import audit, db
from backend.core.auth import User, require
from backend.modules import boq, site
from kaya import eyes

router = APIRouter(prefix="/api/projects/{pid}/papers")
KINDS = {"asbuilt": "Final (as-built) drawings", "structure": "Structural stability certificate", "completion": "Completion certificate", "occupancy": "Occupancy certificate", "fire": "Fire NOC", "lift": "Lift licence", "tests": "Material and concrete test reports",
         "electrical": "Electrical test and safety certificate", "water": "Plumbing and waterproofing test report", "warranty": "Warranty cards", "manuals": "Manuals and keys list", "contract": "Contract or specification", "other": "Other paper"}
MOST, PAGES, TEXT, SCANNED = 40 * 1024 * 1024, 600, 3_000_000, 25
TYPES = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def _seen(im: Image.Image) -> str:
    got = eyes.look(im, site.program())
    words = sorted((f for f in got["found"] if f["kind"] == "text"), key=lambda f: (round(f["box"][1] / 14), f["box"][0])) if got else []
    return "\n".join(f["text"] for f in words)


def read(content: bytes, end: str) -> tuple[list[str], int]:
    """Text of each page, and how many pages could not be read. A scanned page is read by this Mac's own text reader."""
    if end in (".txt", ".md"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "This is not a plain text file") from exc
        return [text[:TEXT][n:n + 3000] for n in range(0, max(1, min(len(text), TEXT)), 3000)], 0
    if end != ".pdf":
        try:
            im, _ = eyes.open_photo(content)
        except eyes.PhotoError as exc:
            raise HTTPException(400, str(exc)) from exc
        text = _seen(im)
        return [text], 0 if text else 1
    try:
        out, unread, scanned, size = [], 0, 0, 0
        with boq.PDF_LOCK, pymupdf.open(stream=content, filetype="pdf") as doc:
            if doc.needs_pass or not len(doc):
                raise ValueError
            if len(doc) > PAGES:
                raise HTTPException(400, f"This PDF has {len(doc)} pages. The limit is {PAGES}: split it first.")
            for page in doc:
                text = page.get_text("text", sort=True).strip()
                if len(text) < 20 and page.get_images() and scanned < SCANNED:
                    scanned += 1
                    pix = page.get_pixmap(dpi=max(20, min(170, int(170 * 2000 / max(1, max(page.rect.width, page.rect.height) * 170 / 72)))))
                    text = _seen(Image.frombytes("RGB", (pix.width, pix.height), pix.samples)) or text
                unread += len(text) < 20
                out.append(text[:max(0, TEXT - size)])
                size += len(text)
        return out, unread
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "This is not a readable, unlocked PDF") from exc


def listing(con: sqlite3.Connection, pid: int) -> list[dict]:
    return [{**dict(r), "kind_name": KINDS.get(r["kind"], r["kind"])} for r in con.execute("select d.id, d.kind, d.name, d.sha, d.size, d.pages, d.unread, d.created_at, u.name writer from documents d join users u on u.id=d.created_by where project_id=? order by d.id desc", (pid,))]


@router.get("")
def get_papers(pid: int, user: User):
    with db.read() as con:
        boq.load(con, pid)
        return {"papers": listing(con, pid), "kinds": KINDS}


@router.post("")
def add_paper(pid: int, user: User, file: UploadFile = File(...), kind: str = Form("other")):
    require(user, "document.edit")
    name = os.path.basename((file.filename or "paper.pdf").replace("\\", "/"))[:160]
    end = os.path.splitext(name)[1].lower()
    if kind not in KINDS:
        raise HTTPException(400, "Choose what this paper is")
    if end not in TYPES:
        raise HTTPException(400, "Use a PDF, a photo (JPG or PNG) or a text file")
    content = file.file.read(MOST + 1)
    if len(content) > MOST:
        raise HTTPException(413, "The file is larger than 40 MB")
    sha = hashlib.sha256(content).hexdigest()
    with db.read() as con:
        boq.load(con, pid)
        if old := con.execute("select name from documents where project_id=? and sha=?", (pid, sha)).fetchone():
            raise HTTPException(409, f"This paper is already here as {old['name']}")
    pages, unread = read(content, end)
    stored = f"{uuid.uuid4().hex}{end}"
    path = db.uploads_dir() / stored
    path.write_bytes(content)
    try:
        with db.tx() as con:
            i = con.execute("insert into documents(project_id,kind,name,file,sha,size,pages,unread,created_by,created_at) values(?,?,?,?,?,?,?,?,?,?)", (pid, kind, name, stored, sha, len(content), len(pages), unread, user["id"], db.now())).lastrowid
            con.executemany("insert into document_text values(?,?,?)", [(i, n + 1, t) for n, t in enumerate(pages) if t.strip()])
            audit.record(con, user, "paper.added", pid, paper=name, kind=kind, fingerprint=sha)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return {"id": i, "pages": len(pages), "unread": unread}


def row(con: sqlite3.Connection, pid: int, paper: int) -> sqlite3.Row:
    r = con.execute("select * from documents where id=? and project_id=?", (paper, pid)).fetchone()
    if r is None:
        raise HTTPException(404, "Paper not found")
    return r


@router.get("/{paper}/file")
def paper_file(pid: int, paper: int, user: User):
    with db.read() as con:
        r = row(con, pid, paper)
    path = db.uploads_dir() / r["file"]
    if not path.is_file():
        raise HTTPException(404, "The file is missing")
    return FileResponse(path, media_type=TYPES[path.suffix], filename=r["name"], content_disposition_type="inline")


@router.delete("/{paper}")
def drop_paper(pid: int, paper: int, user: User):
    require(user, "document.edit")
    with db.tx() as con:
        r = row(con, pid, paper)
        con.execute("delete from documents where id=?", (paper,))
        audit.record(con, user, "paper.removed", pid, paper=r["name"], fingerprint=r["sha"])
    (db.uploads_dir() / r["file"]).unlink(missing_ok=True)
    return {"ok": True}
