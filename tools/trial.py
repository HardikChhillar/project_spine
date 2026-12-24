"""Runs every plan of a labelled set as its own project, from drawing to handing in the first day's site report.
Uses its own database, never the real one.

    .venv/bin/python tools/trial.py data/training/antplan data/trial [--only 5,40]
Sign in to the result with trial / trial-password (BUILD_DATA_DIR=data/trial)."""
import json
import math
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LOGIN = {"username": "trial", "password": "trial-password"}
TODAY = date.today().isoformat()
START = {}


def begin(folder, data):
    os.environ["BUILD_DATA_DIR"] = data
    from fastapi.testclient import TestClient
    from backend.main import app
    c = TestClient(app, headers={"x-app": "1"})
    c.__enter__()
    if not c.post("/api/auth/login", json=LOGIN).is_success:
        assert c.post("/api/auth/setup", json={**LOGIN, "name": "Trial run"}).is_success
        assert c.post("/api/auth/login", json=LOGIN).is_success
    START.update(c=c, folder=Path(folder))


class Stop(Exception):
    pass


def run(n):
    from backend.core import db
    from backend.modules import design
    from planbook import read
    from spine_geometry import ops
    c, folder, out, t0 = START["c"], START["folder"], {"id": n, "steps": {}, "notes": []}, time.time()
    steps = out["steps"]

    def call(name, r):
        if not r.is_success:
            steps[name] = f"{r.status_code}: {r.text[:200]}"
            raise Stop
        steps.setdefault(name, "ok")
        return r.json() if "json" in r.headers.get("content-type", "") else r.content

    def expect(name, good, why):
        steps[name] = "ok" if good else why
    try:
        pid = call("project", c.post("/api/projects", json={"name": f"AntPlan {n}", "description": "Trial run. Sizes estimated from doors and beds."}))["id"]
        u = f"/api/projects/{pid}"
        s = read.load(folder, n, read.names(folder))
        try:
            plan, out["notes"] = read.to_plan(s, design.namespace(pid))
        except ValueError as exc:
            steps["plan"] = str(exc)[:200]
            raise Stop from exc
        out["scale"] = s.scale_from
        with db.tx() as con:
            user = dict(con.execute("select * from users where username='trial'").fetchone())
            design._save(con, user, pid, plan, f"AntPlan {n}, read from its labels", "sketch")
        v = call("plan", c.get(u + "/design"))
        p = v["plan"]
        out |= {"rooms": len(plan.rooms()), "area": p["clear_area_sqm"], "size": plan.meta["footprint_mm"], "beds": sum(r.props.room_kind == "bedroom" for r in plan.rooms())}
        from collections import Counter
        out["issues"] = Counter(i["rule"] for i in p["check"]["issues"])
        rules = design.check(plan, {"ruleset": "in-mh-2020", "rules_note": ""})["issues"]
        out["mh_issues"] = Counter(i["rule"] for i in rules if i["severity"] == "error")
        call("drawing file", c.get(f"{u}/design/1/plan.dxf"))
        call("boq", c.post(u + "/design/to-boq", json={"version": 1, "accept_issues": True}))
        b = call("boq", c.get(u + "/boq"))
        lines = {x["activity_id"]: x for x in b["preview"]["boq"]}
        # Check against the geometry, worked out separately: floors, doors.
        floor = sum(ops.room_shape(r).buffer(-plan.settings.clear_deduction_mm.value / 2, join_style="mitre").area for r in plan.rooms()) / 1e6
        got = sum(lines[a]["quantity"] for a in ("ACT-012", "ACT-210") if a in lines)
        expect("floor area", abs(got - floor) <= .01 * floor + .05, f"BOQ {got:.2f}, plan {floor:.2f} sq m")
        doors = sum(d.geometry.width * d.props.height for d in plan.doors()) / 1e6
        got = sum(float(lines[a]["quantity"]) for a in ("ACT-016", "ACT-068") if a in lines)
        expect("door area", abs(got - doors) <= .01 * doors + .02, f"BOQ {got:.2f}, plan {doors:.2f} sq m")
        total = float(b["preview"]["total"])
        expect("cost", total > 0 and not b["preview"]["review"] and all(float(x["quantity"]) > 0 for x in lines.values()), f"total {total}, {len(b['preview']['review'])} to review, not above zero: {[x['name'] for x in lines.values() if float(x['quantity']) <= 0][:3]}")
        out["total"] = round(total)
        call("excel", c.get(u + "/boq/export.xlsx"))
        w = call("schedule", c.put(u + "/schedule", json={"start": TODAY, "off": [6]}))
        tasks = {t["key"]: t for t in w["tasks"]}
        bad = [t["key"] for t in tasks.values() for d in t["need"] if t["start"] < tasks[d["key"]]["finish"] + d["wait"]]
        expect("schedule order", tasks and not bad and w["ends"], f"starts too early: {bad[:3]}")
        out["days"] = w["days"]
        half = (date.fromisoformat(TODAY) + timedelta(max(20, (date.fromisoformat(w["ends"]) - date.fromisoformat(TODAY)).days * 3 // 4))).isoformat()
        f = call("faster schedule", c.post(u + "/schedule/fit", json={"finish": half}))
        expect("faster schedule", f["days"] <= w["days"], f"{w['days']} became {f['days']} days")
        call("baseline", c.post(u + "/schedule/baseline", json={}))
        c.post(u + "/site/vendors", json={"name": "Trial vendor"})  # one vendor serves every project, so only the first call adds it
        with db.read() as con:
            vendor = con.execute("select id from vendors where name='Trial vendor'").fetchone()["id"]
        need = max((x for x in f["materials"] if x["short"] > 0), key=lambda x: x["short"])
        q = math.ceil(need["short"])
        order = call("order", c.post(u + "/site/orders", json={"vendor": vendor, "lines": [{"material": need["material"], "base": need["unit"], "unit": need["unit"], "quantity": q}]}))["id"]
        short = max(1, q // 10)
        d = {"order": order, "day": TODAY, "challan": f"T-{n}", "lines": [{"line": 0, "slip": q, "counted": q - short, "damaged": 0}]}
        got = call("delivery", c.post(u + "/site/deliveries", json=d))
        site = call("delivery", c.get(u + "/site"))
        stock = next((x for x in site["stock"] if x["material"] == need["material"]), None)
        expect("stock", stock and abs(stock["accepted"] - (q - short)) < .01, f"{stock}")
        expect("vendor alert", bool(got["alert"]) and len(site["alerts"]) == 1, "a short delivery made no alert")
        task = next(t for t in site["tasks"] if any(x["left"] > 0 for x in t["work"]))
        work = next(x for x in task["work"] if x["left"] > 0)
        body = {"work": [{"task": task["key"], "activity_id": work["activity_id"], "quantity": work["left"] / 2}], "labour": [{"trade": "Mason", "count": 4}]}
        call("daily report", c.put(f"{u}/site/report/{TODAY}", json=body))
        call("daily report", c.post(f"{u}/site/report/{TODAY}/submit"))
        after = next(x for t in call("daily report", c.get(u + "/site"))["tasks"] if t["key"] == task["key"] for x in t["work"] if x["activity_id"] == work["activity_id"])
        expect("progress", abs(after["left"] - work["left"] / 2) <= .01 * work["left"] + .01, f"{work['left']} left, half done, now {after['left']}")
        expect("report pdf", call("report pdf", c.get(f"{u}/site/report/{TODAY}.pdf"))[:4] == b"%PDF", "not a PDF")
    except Stop:
        pass
    except Exception as exc:  # a crash is a result too
        steps["crash"] = f"{type(exc).__name__}: {str(exc)[:300]}"
    out["seconds"] = round(time.time() - t0, 2)
    return out


def main():
    folder, target = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    from planbook import read
    todo = [int(x) for x in sys.argv[4].split(",")] if "--only" in sys.argv else read.ids(folder)
    if target.name != "trial" and target.exists():
        sys.exit("Choose a folder called trial")
    if (target / "app.db").exists():
        for f in target.glob("app.db*"):
            f.unlink()
        shutil.rmtree(target / "uploads", ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)
    begin(folder, str(target))  # makes the database and the account once
    t = time.time()
    with ProcessPoolExecutor(4, initializer=begin, initargs=(str(folder), str(target))) as pool:
        got = []
        for r in pool.map(run, todo):
            got.append(r)
            if len(got) % 50 == 0:
                print(len(got), "of", len(todo), round(time.time() - t), "s", flush=True)
    from backend.core import audit, db
    with db.read() as con:
        chain = audit.verify(con)
    (target / "results.json").write_text(json.dumps({"day": TODAY, "chain": chain, "plans": got}, indent=1, default=str))
    clean = [r for r in got if all(v == "ok" for v in r["steps"].values())]
    print(f"{len(clean)} of {len(got)} went start to end, {time.time() - t:.0f} s. Record chain: {chain}")
    from collections import Counter
    for (k, v), n in Counter((k, v[:110]) for r in got for k, v in r["steps"].items() if v != "ok").most_common(25):
        print(n, k, "|", v, [r["id"] for r in got if r["steps"].get(k, "")[:110] == v][:6])


if __name__ == "__main__":
    import backend  # noqa: F401
    main()
