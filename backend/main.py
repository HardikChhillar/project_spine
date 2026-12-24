"""The app: API plus the dashboard's static files. Local by default; see backend/core/hosting.py for a web host."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend import ROOT
from backend.core import approvals, auth, db, hosting
from backend.modules import assistant, bills, boq, budget, clientboq, colab, design, handover, interior, location, papers, phone, plan, procure, projects, ratings, schedule, sheets, site, tower


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    yield
    phone.close()


app = FastAPI(title="Spine", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", *hosting.names()])


@app.middleware("http")
async def guard(request: Request, call_next):
    # Another website cannot add this header, so it cannot act as the signed-in person.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-app") != "1":
        return JSONResponse({"detail": "Request refused"}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
                                                   "frame-ancestors 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    if not request.url.path.startswith("/vendor"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(RequestValidationError)
async def bad_input(_: Request, exc: RequestValidationError):
    text = "; ".join(e["msg"].removeprefix("Value error, ") if e["type"] == "value_error" else f"{'.'.join(str(p) for p in e['loc'][1:]) or 'input'}: {e['msg']}" for e in exc.errors()[:4])
    return JSONResponse({"detail": text}, 422)


@app.get("/api/health")
def health():
    return {"status": "ok"}


for r in (auth.router, approvals.router, projects.router, boq.router, boq.catalog_router, plan.router, clientboq.router, location.router, design.router, interior.router, sheets.router, tower.router, schedule.router, ratings.router, colab.router, site.router, phone.router, budget.router, procure.router, bills.router, papers.router, handover.router, assistant.router):
    app.include_router(r)
app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
