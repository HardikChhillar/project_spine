# Spine

One local app for a construction project. Python (FastAPI + SQLite) behind a browser dashboard. Nothing leaves this Mac.

    .venv/bin/python run.py          # then open http://127.0.0.1:8100
    .venv/bin/python -m pytest -q    # tests

First-time setup on another machine: `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`

**Built:** accounts and roles, projects, Mission Control, PDF takeoff, measurements, BOQ/BOM, local rate suggestions,
activity sheets (cost, time, materials), work progress on a 3D model of the drawing,
rule checks, two-person sign-off, Excel and PDF export, tamper-evident log.
**Not built yet:** design, schedule, safety and carbon, procurement, site (Colab), bills and handover, assistant.

- `backend/core` accounts, approvals, audit, database. `backend/engines` calculation libraries. `backend/modules` one file per stage.
- `frontend` plain JavaScript, no build step. `data/app.db` and `data/uploads` hold your projects: back these up.
- `_legacy` holds everything that was in this folder before.

Material prices and wages come from the CPWD list; crew sizes and daily output (`data/rates/work-norms.csv`) are assumptions.
Catalog rates, material amounts, IS 1200 references and rule checks are **unverified samples**. The app certifies nothing.

## Activities and rules
- `data/catalog/activities.csv`: 266 activities. `ACT-101` and up were added from the scope of IS 1200.
- `data/rules/rulebook.json`: measuring rules (IS 1200) and site rules (SP 62:1997) in our own words, with clause or page. `activity-rules.csv` links them to activities.
- The app applies the opening-deduction limits and the door/window painting factors. Other rules are shown for people to follow.
- New rates are built up from CPWD prices and assumed labour, plus 1% water and 15% overhead and profit. They are not quotes. Nothing here is verified.

## A client's own BOQ
Takeoff & BOQ > Client's BOQ reads their .xlsx or .csv, links each line to one or more activities, fills rates and writes them back into the same file.
Only lines a person confirmed are filled. Lines whose words include work that is not linked yet are skipped. The code is `backend/modules/clientboq.py`.
"Ask local AI" uses Ollama on this Mac (`SPINE_MODEL`, default `qwen3:4b`). It gives an opinion and changes nothing.
Signing off covers the measured BOQ only, not the client's priced file.

See `docs/DESIGN_TODO.md` for the design phase.

## Design
Design > Place & plot sets the state, planning authority and plot. `backend/modules/location.py` turns that into building rules, margins, FSI and rate additions. Each state is one file, `data/location/in-<code>.json`. Only Maharashtra is loaded.
A brief or a sketch becomes a plan (`backend/modules/design.py`). Fixed rules draw and measure; the local AI only helps read the brief.
`python tools/sketch_bench.py` measures the sketch reader on ten real flats redrawn as synthetic sketches. Sources and licences are in `docs/DATA_SOURCES.md`.

Every edit, by hand or by chat, is one operation in `backend/engines/spine_geometry/change.py`, replayed on the saved version until the person saves. `backend/modules/planchat.py` turns words into those operations. The AI may only pick from its list. `python tools/chat_bench.py [model]` scores a local model on unseen sentences (23 Dec 2026: qwen3:4b 16 of 18, qwen2.5:3b 10 of 18).
