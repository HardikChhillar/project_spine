# Spine

One local app for a construction project. Python (FastAPI + SQLite) behind a browser dashboard. Nothing leaves this Mac.

It solves a planning problem: drawings, quantities, rates, schedule and site records usually live in separate files that drift apart.

![Mission Control on a new account](docs/screenshots/mission-control.png)

The AI features need [Ollama](https://ollama.com) with `ollama pull qwen3:4b`; the rest of the app works without it.

    .venv/bin/python run.py          # then open http://127.0.0.1:8100
    .venv/bin/python -m pytest -q    # tests

First-time setup on another machine: `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`

**Sections, in the order of a project:** Mission Control, Budget, Design, Interior, Takeoff & BOQ, Safety & Carbon, Schedule, Procurement, Site,
Bills & Handover, Assistant, Audit log, Team.
**Not built:** building rules of states other than Maharashtra, pipe and wiring drawings, the contractor's running bills to the client. More in `docs/DESIGN_TODO.md`.

- `backend/core` accounts, approvals, audit, database. `backend/engines` calculation libraries. `backend/modules` one file per stage.
- `frontend` plain JavaScript, no build step. `data/app.db` and `data/uploads` hold your projects: back these up.
- `_legacy` holds everything that was in this folder before.

Material prices and wages come from the CPWD list; crew sizes and daily output (`data/rates/work-norms.csv`) are assumptions.
Catalog rates, material amounts, IS 1200 references and rule checks are **unverified samples**. The app certifies nothing.

## Activities and rules
- `data/catalog/activities.csv`: 281 activities. `ACT-101` and up were added from the scope of IS 1200.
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

## Layouts learned from real plans
Design > Show layouts also offers up to two **learned layouts**. `backend/engines/planbook` counts the habits of 12,837 South Asian homes from ResPlan (`resplan.py`, `learn.py`) and searches for new layouts with them (`make.py`). It is statistics plus search, not a neural network. A bedroom may have its own bath, and one bath always stays open to everybody. Credit, licence and training again: `data/planbook/NOTICE.md`.
`python tools/design_bench.py` tries 40 fixed briefs (24 Dec 2026: all 40 got layouts, every room reachable in all 80 plans, 76 of 80 pass the room checks).

`tools/trial.py` runs each plan as its own project, from drawing to the first daily report, in a separate database (`data/trial`).

## Reading a whole drawing
Takeoff & BOQ > Floors reads a CAD PDF by its layers. When a PDF has no layers and the scale is known, `sheet_reader/pens.py` sorts the lines by pen colour and width. It refuses a page where one pen draws everything. The screen warns when the printed scale and the written sizes disagree, and when beams are assumed because the plan does not draw them.
`python tools/sheet_bench.py` removes the layers from a layered PDF and compares both readings. Tried on one project only (24 Dec 2026): 5 of 7 pages found 96 to 99% of the walls, 2 pages were refused. Scans are not read this way.

## Interior
`backend/modules/interior.py` puts a product behind each finish or fixture of the saved plan. `boq.with_products` then gives it its own BOQ line, with the product in place of the ordinary material in the rate analysis. Starter products are in `data/products/starter.json`, with their source and date. `backend/core/web.py` reads one product page that a person pastes; it refuses private addresses and runs nothing from the page. Pictures are kept only in `data/product-images`, which is not in git.

## Safety & Carbon
`backend/engines/safety_carbon` and `backend/modules/ratings.py`. Shown only in the Safety & Carbon section.

- **Structural rating** A to E: the workbook's rapid visual screening for earthquakes. The drawing answers plan shape, openings near corners and openings in one wall (limits from IS 4326:1993 Table 4). People answer the rest. Until then the rating is a range. It is not a structural design. Storeys count here; the workbook works them out but leaves them out of its total.
- **Sustainability rating** A to E, Spine's own scale: material energy compared with the same building in burnt brick and ordinary cement (50), daylight (15), air (15), compact shape (10), sun and rain (10).
- Material values: IFC India Construction Materials Database, 2017 (`data/ratings/materials.json`), Unverified. (c) IFC; ask IFC before commercial use. Changing the plan's walls to fly ash brick or AAC also changes its quantities and cost.

## Schedule and Site
- **Schedule** makes one task for each stage on each floor from the BOQ. Days come from the activity sheets. "Work out the gangs" finds the gangs needed for a finish date. The order of work and waiting times are common practice, unverified.
- **Site** holds the daily progress report, deliveries, orders, store, vendor alerts and photos. Submitting a report adds its quantities to the BOQ progress; "Take back" removes them again.
- **Kaya** (`backend/engines/kaya`) runs on this Mac. It hides faces (a photo is not saved if that check cannot run), reads slips, suggests which work a photo shows, marks look-alike items and hints at damage. It only suggests: a person confirms every number. The recognition model (83 MB, CLIP ViT-B/16, MIT) is kept in `data/models` and is not in git. The Site screen offers to download it.
- **Phone link** (`backend/modules/phone.py`) opens port 8101 on the local network only while it is turned on, and accepts photos only. Traffic is not encrypted, so use a trusted Wi-Fi.
- **Vendor alerts** are written automatically and sent by a person through WhatsApp or email.

## Budget, Procurement, Bills & Handover
- **Budget** (`backend/modules/budget.py`) is a first estimate from area and storeys, with CPWD Plinth Area Rates 2025 (`data/budget/par-2025.json`), about 20% either way. Set the price level of your city: 100 is Delhi, April 2025. Unverified.
- **Procurement** (`procure.py`) lists what the BOQ still needs after finished work, stock and open orders. Quotes are compared with GST in. A priced order needs a second person's approval. "Quick order" in Site has no price and no approval, so its bill always needs a person's check.
- **Bills** (`bills.py`, `engines/spine_bills`) compares order, accepted delivery and bill, and shows the amount the first two support. A second person approves. Payments are only written down: Spine never moves money.
- **Handover** (`handover.py`) lists what is open (snags, missing papers, unpaid bills, unsigned BOQ) and makes one zip with a SHA-256 list. It is a draft until a second person approves it, and it is not a completion or safety certificate.
- Money is kept in whole paise. BOQ totals are still ordinary decimal numbers.

Approvals need two accounts. Add the second one in Team.

## Site photos on Google Colab
`colab/site_vision.ipynb` looks for material and faults in many photos or a video. Steps are in `colab/COLAB_GUIDE.md`. The photos go to Google while it runs, so use the zip from Site > Colab report, in which the faces are already hidden. Bring `site_report.zip` in at Site > Colab report and answer each finding. Counts never change the store.
The notebook is made by `python tools/make_notebook.py`: edit that file, not the notebook.

## Assistant
`backend/modules/assistant.py` finds the project's records, uploaded papers and rules that match a question (BM25 word search), and the local AI puts them into words. An answer with a number that is not in its sources is thrown away and the records are shown instead. It never answers whether something is safe or legal, and it changes nothing.

## Plans and data
`task/YOUR_LIST.md` is the owner's list, `task/TODO.md` the full checklist, `docs/DATA_REGISTER.md` every data set with its licence.
