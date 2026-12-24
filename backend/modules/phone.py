"""Phone link: lets one phone on the same Wi-Fi send photos, and do nothing else.

The dashboard itself stays on this computer. When a person turns the link on, a second very small server opens on the local
network. It has one secret address, accepts photos only, and closes after some hours or when it is turned off.
"""
from __future__ import annotations

import hmac
import io
import secrets
import socket
import threading
import time
from datetime import date
from pathlib import Path

import segno
import uvicorn
from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response

from backend.core import audit, db
from backend.core.auth import CAN, User, require
from backend.modules import boq
from kaya import eyes

router = APIRouter(prefix="/api/projects/{pid}/site/phone")
HOURS, MOST = 10, 400
PORT = 8101
PAGE = Path(__file__).with_name("phone.html")
_lock = threading.Lock()
_link: dict = {}


def _alive() -> bool:
    return bool(_link) and time.time() < _link["until"]


def address() -> str | None:
    """This computer's address on the Wi-Fi. Nothing is sent to find it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith("127.") else ip


def status(pid: int, user: dict) -> dict:
    if not _alive() or _link["pid"] != pid or _link["user"]["id"] != user["id"]:
        return {"on": False}
    out = io.BytesIO()
    segno.make(_link["url"], error="m").save(out, kind="svg", scale=5, border=2, dark="#04111c", light="#ffffff")
    return {"on": True, "url": _link["url"], "qr": out.getvalue().decode(), "until": _link["until"], "photos": _link["photos"]}


def _still_allowed(uid: int) -> dict | None:
    with db.read() as con:
        r = con.execute("select id, username, name, role from users where id=? and active=1", (uid,)).fetchone()
    return dict(r) if r and r["role"] in CAN["site.edit"] else None


def _check(token: str) -> dict:
    if not _alive() or not hmac.compare_digest(token.encode(), _link["token"].encode()):
        raise HTTPException(404, "This link is closed. Open a new one in Spine.")
    return _link


small = FastAPI(title="Spine phone link", docs_url=None, redoc_url=None, openapi_url=None)


@small.middleware("http")
async def guard(request: Request, call_next):
    size = request.headers.get("content-length", "")
    if request.method == "POST" and (request.headers.get("x-app") != "1" or not size.isdigit() or int(size) > eyes.MAX_BYTES + 100_000):
        return Response("Refused", 403)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    r.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
    return r


@small.get("/p/{token}", response_class=HTMLResponse)
def page(token: str):
    _check(token)
    return PAGE.read_text()


@small.post("/p/{token}/photo")
def photo(token: str, file: UploadFile = File(...), kind: str = Form("work")):
    link = _check(token)
    user = _still_allowed(link["user"]["id"])
    if user is None:
        raise HTTPException(404, "This link is closed")
    if link["photos"] >= MOST:
        raise HTTPException(429, "This link has sent its limit of photos. Open a new one in Spine.")
    if kind not in ("work", "delivery", "slip"):
        raise HTTPException(400, "Unknown kind of photo")
    from backend.modules import site
    got = site.add_photo(link["pid"], user, file.file.read(eyes.MAX_BYTES + 1), kind, date.today().isoformat(), "phone")
    link["photos"] += 1
    return {"ok": True, "people": got["people"], "count": link["photos"]}


def close() -> None:
    if _link:
        _link["server"].should_exit = True
        _link.clear()


def _open(pid: int, user: dict, host: str, port: int) -> None:
    server = uvicorn.Server(uvicorn.Config(small, host=host, port=port, log_level="warning", access_log=False, lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True, name="phone-link")
    thread.start()
    for _ in range(50):
        if server.started or not thread.is_alive():
            break
        time.sleep(.1)
    if not server.started:
        server.should_exit = True
        raise HTTPException(503, f"The phone link could not start. Port {port} may be in use.")
    token = secrets.token_urlsafe(24)
    until = time.time() + HOURS * 3600
    _link.update(server=server, token=token, pid=pid, user=user, until=until, photos=0, url=f"http://{host}:{port}/p/{token}")

    def expire() -> None:  # stops listening on time, even when nobody comes back
        time.sleep(max(0, until - time.time()))
        with _lock:
            if _link.get("token") == token:
                close()
    threading.Thread(target=expire, daemon=True).start()


@router.post("")
def start(pid: int, user: User):
    require(user, "site.edit")
    with db.read() as con:
        boq.load(con, pid)
    ip = address()
    if ip is None:
        raise HTTPException(503, "This computer is not on a Wi-Fi network")
    with _lock:
        old = _link.get("server")
        close()
        for _ in range(40):  # let the old one free the port
            if not old or not old.servers or not any(s.is_serving() for s in old.servers):
                break
            time.sleep(.1)
        _open(pid, dict(user), ip, PORT)
    with db.tx() as con:
        audit.record(con, user, "phone_link.opened", pid, hours=HOURS)
    return status(pid, user)


@router.delete("")
def stop(pid: int, user: User):
    require(user, "site.edit")
    with _lock:
        close()
    with db.tx() as con:
        audit.record(con, user, "phone_link.closed", pid)
    return {"on": False}
