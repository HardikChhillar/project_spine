# Extraction model: reading quantities from construction drawing PDFs

*Compiled 24 Dec 2026. "Claim" = the vendor's or author's own statement. "Not verified" = I could not confirm it. "Estimate" = my own arithmetic or judgement. Local file paths are relative to `boq_engine/`. The app was read, not run: nothing here measures Spine's accuracy on a real sheet.*

## 0. What does Spine's reader do today? (baseline for every comparison)

### Takeaway
Spine is a strong rule-based reader for **layered vector PDFs** and returns **no walls, rooms or openings at all** when a PDF has no recognised layers. It has no trained drawing detector, and it has no measured accuracy on real multi-page sheets: the tests use one small synthetic drawing.

### Cited Findings
**Two separate readers exist**
- *Takeoff reader* `backend/engines/sheet_reader`: one PDF page in, one floor out. This is what feeds the BOQ — [`backend/modules/sheets.py`, `backend/engines/sheet_reader/read.py`]
- *Design reader* `backend/engines/spine_agents/reader`: reads DXF, PDF, PNG and JPEG without needing layers, for one flat, and a person confirms it. It is not used by the takeoff reader — [`spine_agents/reader/__init__.py`, `walls.py`; the imports in `sheets.py`]

**What the takeoff reader finds**

| Item | How | Limit visible in the code |
|---|---|---|
| Layer meaning | 22 regex patterns on the last part of the layer name | English/CAD naming only; no saved per-office mapping — `sheet_reader/layers.py` |
| Scale | Grid dimensions first, then column sizes written in layer names, then a scale a person sets | A printed "1:100" is recorded but not used to set the scale — `read.py`, `read()` |
| Walls | Two parallel lines 90–400 mm apart; brick/block from hatch layer | **Horizontal and vertical only** (`_straight` drops slanted lines); curves are reduced to their chord |
| Columns | Four-sided shapes on column layers | Round and L-shaped columns are not handled |
| Openings | Gap in a wall plus door/window lines, matched to a mark such as D1/W2 | Height and sill are assumed until a person enters them; door/window **schedule tables are not read** — `bill.py`, `opening_default` |
| Beams | A straight line from each column to the next | Created even when no beam is drawn. The `drawn` flag is stored but `bill.py` does not use it |
| Rooms | Written size (e.g. 6225 x 4000) checked against the outline | Each room says how it was found, incl. "position is approximate" |
| WC, basin, urinal, sink | Size of the symbol on a plumbing layer, then a person confirms | No shape recognition — `read.py`, `guess()` |
| Electrical, pipes | **Not read.** Allowance by room area or fixture | `bill.py`, sections "plumbing" and "electrical" |
| Text | PDF text plus Mac OCR (Tesseract fallback) on 12 tiles | `sheet_reader/words.py` |

- Without a known scale or without recognised layers the function returns empty lists for walls, openings, columns, beams, rooms and symbols — [`read.py`, `if not k or not layered`]. A test fixes this behaviour — [`tests/test_sheets.py`, `test_plain_pdf_is_said_to_have_no_layers`]
- Limits: 60 pages, 240 s per page, 2 pages at a time — [`sheets.py`]
- Every BOQ line carries its origin: read, worked out, assumed or allowance. Nothing is added until a person previews and accepts it — [`bill.py`, `sheets.py`]

**What is measured**
- The takeoff reader's accuracy tests use one generated 12 x 8 m room (4 columns, 1 window, 1 door) — [`tests/test_sheets.py`]. No real-sheet benchmark was found in `tools/` or `tests/`.
- `tools/sketch_bench.py` measures the *Design* reader, not the takeoff reader. Rooms closed: 106 of 189 on the 10 tuning flats (56%), 119 of 186 on 10 unseen flats (64%), all synthetic sketches — [`docs/DATA_SOURCES.md`]
- Pipe and wiring drawings are stated as not built — [`README.md`]

### Inferences
- The first missing piece is a real, hand-measured test set, not a model. Without it, no one can say whether a new model is better.
- Some gaps need no AI: slanted walls, door/window schedules, saved layer mapping, using `drawn` for beams, and trying the layer-free Design reader on unlayered PDFs.

### Gaps
- Accuracy on real drawings is unknown. I did not open `data/uploads` or run the reader.

## 1. Which commercial products lead?

### Takeaway
Togal.AI, Kreo and Beam AI lead general AI takeoff, and Handoff has the best published 2026 benchmark (its own). Independent evidence is thin: the one academic test of Togal shows good counts and small area errors, plus a −79% miss on skirting. No international product I checked states IS 1200/DSR support, and several small Indian tools advertise it with no independent test.

### Cited Findings
**Products and prices (pages read 24 Dec 2026)**

| Product | Price | What it does | India fit |
|---|---|---|---|
| Togal.AI | US$299/user/month, billed yearly (Growth) — [Togal](https://www.togal.ai/pricing) | Automatic areas, lines, counts, symbol and image search, chat. Its blog says scans work at good resolution, vectors work best, and native CAD is not supported (claim) — [Togal blog](https://togal.ai/blog/ai-blueprint-reading-accuracy) (seen as a search summary) | Metric and IS 1200 not stated on the pricing page |
| Kreo | US$175/user/month billed yearly (Pro, first tier with AI); Essential US$100 has no AI; Business US$15,000/year for 5 seats — [Kreo](https://www.kreo.net/pricing) | AI rooms, walls, doors, windows; symbol counting; scale detection; batch sheets; PDF, DWG, DXF, raster | IS 1200/DSR not confirmed — [ConstructionPlacements](https://www.constructionplacements.com/ai-drawing-to-boq-software-india/) |
| Beam AI | From US$8,000/year per trade (self-run); from US$25,000/year (done for you, 24–72 h, "QA-checked"); "99%+ accurate" is a claim — [Beam AI](https://www.ibeam.ai/pricing) | HVAC, plumbing, steel, electrical, concrete and more | Not stated |
| Bluebeam | US$260 / 330 / 440 / 590 per user/year (Basics / Core / Complete / Max) — [Bluebeam](https://www.bluebeam.com/pricing/) | Manual measuring; Max adds AI review, comparison and an MCP link | Not an automatic takeoff |
| STACK | From US$299/user/month — [STACK](https://www.stackct.com/pricing/) | Takeoff and estimating; the page does not say what its AI covers | Not stated |
| Autodesk Forma Takeoff (was Autodesk Takeoff) | No price on [its own page](https://construction.autodesk.com/pricing/autodesk-takeoff); a competitor's page says about US$1,290/user/year — [BuildVision](https://www.buildvisionai.com/compare/buildvision-vs-autodesk) (not verified) | Trace one symbol, AI finds the rest; 2D and BIM | DSR must be set up by the user — [ConstructionPlacements](https://www.constructionplacements.com/ai-drawing-to-boq-software-india/) |
| Countfire | No public price: the pricing address redirects to [contact](https://www.countfire.com/contact) | Electrical symbol auto-count on PDF — [Countfire](https://www.countfire.com/product/takeoff-software) | Not stated |
| Drawer AI | US$150/user/month Starter, US$300 Pro — [G2](https://www.g2.com/products/drawer-ai/reviews) (listing, not verified) | Electrical takeoff; its accuracy figures are its own claims | Not stated |
| Handoff | Price not checked | US home-building takeoff | US timber-frame trades |

**Indian tools** (from an editorial comparison that says it did *not* test them and carries affiliate links — [ConstructionPlacements, 2026](https://www.constructionplacements.com/ai-drawing-to-boq-software-india/))
- **CivilOS**: free tier; advertises IS 1200 and CPWD DSR 2023, with PDF, image, DWG and DXF input. A second search found nothing independent about it.
- **SiteSetu**: engineer-reviewed BOQ service from ₹2,500 for a simple home; IS 1200, DSR and state SOR.
- **DesignDrafter, Bid India, Infiny, Quantiify**: IS 1200/DSR support not confirmed by the article.
- **NorthMatter `nm-boq-generator`** (GitHub) is the closest design to Spine: DXF/DWG, IS 1200 rules, one measurement row behind every line. It already has a saved layer mapping, reads the **door and window schedule drawn on the sheet**, and stores **every correction as training data**. It lists vector PDF, scans and bar schedules as *not* in phase 1 — [README](https://github.com/northmatter-ai/nm-boq-generator). I found no LICENSE file at the usual paths, so treat the code as not reusable.

**Accuracy: what is independent and what is not**
- **Independent, one building:** Utica University compared Togal with the contractor's takeoff on a 16,000 sq ft, two-storey building, 29 items. Counts matched exactly on 11 of 13 items. 12 of 15 areas were lower than the contractor's. — [Sadeh et al., ASC 2026](https://easychair.org/publications/paper/pkrRp)
  - From its Table 1: ceilings −3.4% to −11.3%; floors −1.2% to −8.1%; stone cladding +13.4%; one door type +66.7% (10 against 6); **skirting (base) 2,699 ft against 12,978 ft, −79.2%**.
  - The skirting item was left out of the statistical tests because it was the only length item. My arithmetic on the 15 areas: median absolute error 3.5%, mean 4.9%.
- **Trade press, weak:** a six-tool test reports InEight 1.8% total error, STACK within 3%, Procore within 4%, and gives no figure for Togal, Beam or Kreo. The pack included a Revit model, so it is not a PDF-only result — [Robotics & Automation News, Feb 2026](https://roboticsandautomationnews.com/2026/02/19/6-ai-construction-estimating-software-tested-on-complex-project-accuracy/98967)
- **Vendor's own paper, but detailed:** Handoff-H1 scores 81.6% against 77.6% for human estimators and 61.4% for the best general model, on 10 US homes with 1,348 scored items — [arXiv 2608.15032, Aug 2026](https://arxiv.org/abs/2608.15032)
  - Handoff finds more items (86.1% against 65.5%). Humans measure better: 87.9% of their matched quantities are within 25%, against 78.8% for Handoff.
  - The same paper says a 10% difference is common even when one professional measures the same job twice.
  - It tried Bluebeam Max: scanned sheets were reported as unreadable, and doors shown on several sheets were counted twice.

### Inferences
- **Where Spine is behind:** scans, unlayered PDFs, MEP counting, drawing by "find similar symbols", number of trades, and any published accuracy.
- **Where Spine is ahead or equal, as a design:** runs locally at no licence cost, uses IS 1200 deduction logic, and labels each quantity as read, assumed or allowance. The international pages I read do not describe the last two.
- Beam sells human checking, and SiteSetu does too. That suggests buyers pay for a *checked* answer, which supports Spine's confirm-first flow.
- Length items (skirting, walls) deserve their own test. A good area score can hide a large length error.

### Gaps
- No independent test found for Kreo, Beam AI, Drawer AI, Countfire or any Indian tool. None of these products was tried.
- Scan accuracy: no vendor publishes a figure I could verify.
- Metric support was not confirmed on the pricing pages of Togal, Kreo or Beam AI.

## 2. Which open models and research lead?

### Takeaway
For vector drawings the leader is VecFormer (code Apache-2.0), but every top result was trained on non-commercial data with 8 large GPUs. General vision-language models still count doors and windows poorly. The most relevant 2026 result for Spine is that a rules-first reader with an AI checker works very well on vector plans.

### Cited Findings
**A. Vector symbol spotting on FloorPlanCAD** (PQ = combined detection and outline quality, higher is better)

| Method | PQ without layers | PQ with layers | Walls and similar, without layers | Code licence |
|---|---|---|---|---|
| CADTransformer (2022) | 68.9 | – | 58.6 | [MIT](https://github.com/VITA-Group/CADTransformer) |
| SymPoint (2024) | 83.3 | – | 48.2 | [Non-commercial research only](https://github.com/nicehuster/SymPoint/blob/main/LICENSE) |
| SymPoint-V2 (2024) | 83.2 | 90.1 | 49.3 | [No licence file found](https://github.com/nicehuster/SymPointV2) |
| DPSS (NeurIPS 2025) | 86.2 | 89.5 | 64.7 | [Academic only, commercial use prohibited](https://github.com/ArchiAI-LAB/ArchCAD/blob/main/LICENSE) |
| **VecFormer (2025)** | **88.4** | **91.1** | **85.9** | [Apache-2.0](https://github.com/WesKwong/VecFormer) |

- Scores: [VecFormer, Table 1](https://arxiv.org/html/2505.23395v3) and [ArchCAD/DPSS, Table 2](https://arxiv.org/abs/2503.22346). VecFormer trained for 500 epochs on 8 A100 GPUs; it reports no model size or speed.
- **Real buildings are much harder.** On ArchCAD (large public and commercial buildings), SymPoint-V2 falls from 83.2 to 60.5 and DPSS reaches 70.6 — [arXiv 2503.22346](https://arxiv.org/abs/2503.22346)
- TextCAD (July 2026) adds drawing text to the lines and claims state of the art on its own building datasets — [arXiv 2607.12678](https://arxiv.org/abs/2607.12678). No code link was found in the paper.

**B. Raster floor plan recognition**

| Model | Reported result | Licence and use |
|---|---|---|
| CubiCasa5K model (2019) | Test mean IoU: rooms 57.5, icons 55.7 — [paper](https://arxiv.org/abs/1904.01920) | Code repo and weights under [CC BY-NC 4.0](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE) |
| DeepFloorplan (2019) | 512 x 512 input, trained on 815- and 232-plan sets — [paper](https://arxiv.org/abs/1908.11025) | [GPL-3.0](https://github.com/zlzeng/DeepFloorplan) |
| Raster-to-Graph (2024) | Edge F1 96.1 on clean home plans; over 10,000 plans; data by application — [README](https://github.com/SizheHu/Raster-to-Graph) | [GPL-3.0](https://github.com/SizheHu/Raster-to-Graph) |
| RoomFormer (2023) | Rebuilds rooms from **3D scans**, not printed drawings — [README](https://github.com/ywyue/RoomFormer) | MIT |
| PolyRoom (2024) | Same task family as RoomFormer | [No licence shown](https://github.com/3dv-casia/PolyRoom) |
| MitUNet (2025–26) | Wall mean IoU 87.9 trained from scratch, up to 88.75 after CubiCasa pre-training, on 500 regional plans — [arXiv 2512.02413](https://arxiv.org/abs/2512.02413) | [Code public](https://github.com/aliasstudio/mitunet), licence not checked |
| FloorplanVLM (Feb 2026) | 92.52% IoU on *external* walls, on its own benchmark; built on a 2-million-plan set — [arXiv 2602.06507](https://arxiv.org/abs/2602.06507) | Not verified |
| fpvec-lab (Aug 2026) | On real scans, detecting wall lines beats writing coordinates (+2.7 F1); merging both outputs adds 7 F1 points — [arXiv 2608.25608](https://arxiv.org/abs/2608.25608) | [Code and benchmark public](https://github.com/Cyprinus12138/fpvec-lab); benchmark CC BY 4.0, code licence not checked |

**C. Detectors that can be fine-tuned**
- **Ultralytics YOLO is [AGPL-3.0](https://github.com/ultralytics/ultralytics/blob/main/LICENSE).** Shipping it in a closed product needs a paid licence or open source code.
- **RF-DETR** Nano to Large are Apache-2.0. Small: 53.0 COCO AP, 32.1 M parameters, 3.5 ms. The Atto, Femto, Pico, XL and 2XL sizes have a different, restricted licence — [README](https://github.com/roboflow/rf-detr)
- **D-FINE** is Apache-2.0 and smaller: Nano 3.8 M, Small 10.2 M parameters — [licence](https://github.com/Peterande/D-FINE/blob/master/LICENSE), sizes from the [RF-DETR table](https://github.com/roboflow/rf-detr). [RT-DETR](https://github.com/lyuwenyu/RT-DETR) is also Apache-2.0.
- **Already in Spine: PyMuPDF is AGPL or commercial** — [PyMuPDF docs](https://pymupdf.readthedocs.io/en/latest/about.html). It is in `requirements.txt`.

**D. Vision-language models on construction drawings**

| Benchmark | Size | Result |
|---|---|---|
| [AECV-Bench, Jan 2026](https://arxiv.org/abs/2601.04819) | 120 plans, 192 questions | Exact door count: Gemini 3 Pro 0.39, GPT-5.2 0.28, Claude Opus 4.5 0.16. Windows: 0.34, 0.27, 0.16. Bedrooms about 0.9 |
| Same, model small enough to consider locally | – | Qwen3-VL-8B: doors 0.09, windows 0.10 |
| [DrawingVQA, CVPR Findings 2026](https://arxiv.org/abs/2607.15418) | 33 construction-issue drawings, 92 questions | Best model 71.7; experienced professionals 94.9 |
| [CountDrawBench, Nov 2026](https://arxiv.org/abs/2611.29309) | 1,574 counting questions | Best model 59.3%. A 9B model improved from 49.3% to 54.3% with training; data not yet released |
| [Handoff, Aug 2026](https://arxiv.org/abs/2608.15032) | 10 homes | Best general model: 77.3% of items found, but only 52.8% of those within 25% |

**E. Rules plus an AI checker (closest to Spine)**
- A University of Alberta method extracts lines, finds scale by dimension agreement, applies drafting rules, then lets an AI propose only checked corrections. On 50 unseen plans: scale within 0.1%; columns 0.922 recall / 0.997 precision; beams 0.886 / 0.990; walls 1.000 / 1.000; openings 1.000 / 0.964 — [arXiv 2608.17237, Aug 2026](https://arxiv.org/abs/2608.17237)
- Its authors warn that all plans came from one generator, and that real drawings and scans were not tested.

**F. Text on drawings**
- Finding text regions first and then reading them with small fine-tuned models gave F1 0.963 on numbers but 0.672 on title blocks and notes. It used 1,000 drawings for layout and 1,406 for annotations; these are mechanical drawings — [arXiv 2510.21862](https://arxiv.org/abs/2510.21862)
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR/blob/main/LICENSE) is Apache-2.0. A Pakistani BOQ study chose PP-OCRv6 through RapidOCR — [Zenodo, Dec 2026](https://zenodo.org/records/25398261)

### Inferences
- A chat-style AI must not count or measure in Spine. It can help with sheet type, title block, odd layer names and "please check this" flags.
- For unlayered PDFs, classifying **lines** beats turning the page into a picture, because exact lengths are kept. VecFormer's design is the best guide. Its released weights, if any, come from non-commercial data.
- Turning on layers adds only about 3 PQ points for VecFormer (88.4 to 91.1), so a good model can replace much of what layer names give.

### Gaps
- I found no published test of any of these models on Indian drawings.
- FloorplanVLM and MitUNet code licences, and whether VecFormer publishes weights, were not checked.

## 3. Which datasets exist, and may they be used?

### Takeaway
The biggest and best-matched sets (ArchCAD, FloorPlanCAD, CubiCasa5K) are **non-commercial**. Commercially usable data is mostly generated or derived home layouts: good for learning shapes, not for real Indian working drawings.

### Cited Findings
**A. Commercial use allowed by the stated licence**

| Dataset | Size and format | Labels | Region | Licence | Use for Spine |
|---|---|---|---|---|---|
| [ResPlan](https://github.com/m-agour/ResPlan) | 17,000 home plans, vector polygons | Walls, doors, windows, rooms | South Asian listings per `docs/DATA_SOURCES.md` | [CC BY 4.0 data, MIT code](https://github.com/m-agour/ResPlan/blob/main/LICENSE). It covers the authors' own work; no licence is claimed over the layouts; takedown process | **Top base for generated drawings.** No columns, dimensions or symbols of real sheets |
| [ResPlan-FP](https://arxiv.org/abs/2608.25608) | 16,998 plans, fixed split 14,998 / 1,000 / 1,000 | Walls, openings, rooms, with rendered pictures | Same | CC BY 4.0 | Ready-made training and test set for scans |
| [Pakistan BOQ set](https://zenodo.org/records/25398261) (Dec 2026) | 144 Revit drawings, 1,000 generated drawings with DXF, Revit models with quantities; packs near 49 MB each | Object boxes and true quantities | Pakistan (KPK rates) | CC BY 4.0 | **Closest regional match with quantities.** The authors say no drawing is from a real project. YOLO weights inside are Ultralytics models, so check AGPL |
| [Synthetic floor plans with furniture](https://huggingface.co/datasets/benikm91/synthetic-floorplans-with-furnitures-for-transcription) | 1–10 million range per its card, images plus records | Walls, doors, windows, rooms | Generated | CC BY 4.0 | Pre-training only. Right-angled walls on a 10 cm grid |
| [Swiss Dwellings](https://zenodo.org/records/7788422) | 45,176 apartments, 932 MB, geometry tables | Walls, openings, fixtures, rooms | Switzerland | CC BY 4.0 | Shapes to render from; no drawings |
| [Modified Swiss Dwellings JSON](https://zenodo.org/records/17294451) | 4,572 floors, 320 MB | Rooms and connections | Switzerland | CC BY 4.0 | Whole-floor layouts |
| [Floor Plan CIS](https://zenodo.org/records/17871080) | 500 plans, 23 MB, pictures and masks | Walls | Russia/CIS | CC BY 4.0, but pictures come from property listings; the owners' rights are not explained | Small real test for hatching and angled walls |
| [Structural-Drawing-Detection-4](https://universe.roboflow.com/s-workspace-evnrw/structural-drawing-detection-4) | 102 pictures, boxes | Wall, beam, column | Not stated | CC BY 4.0 (from a search summary; page not opened) | Trial only; source of the drawings unknown |
| [IEC electrical symbols](https://huggingface.co/datasets/covaga/IEC-electrical-symbols-dataset) | 33,502 pictures, 121 MB | IEC, NFPA, GB symbol names | – | MIT tag, but symbols come from EPLAN; rights not explained | Panel and circuit symbols, **not** floor-plan light and socket symbols |
| [Hand-drawn circuits (CGHD)](https://zenodo.org/records/17469897) | 3,269 pictures, 248,020 boxes, 4.9 GB | 59 classes | Germany | CC BY 4.0 | Not useful for building plans |
| [Water-demand fixture set](https://zenodo.org/records/24293431) (Nov 2026) | 54 sheets, 2,262 fixtures counted, 71 MB | 8 plumbing fixture types, counts, sheet web addresses | Several countries | Counts and boxes CC BY 4.0; code MIT; weights AGPL; **drawings not included** | Good independent fixture-count test, if each drawing's terms allow |

**B. Limited, on request or unclear**

| Dataset | Size | Terms |
|---|---|---|
| [MLStructFP](https://github.com/MLSTRUCT/MLStructFP) | 954 large multi-flat plans, 6,500–9,500 px, wall polygons and slabs | MIT on the library. **Data comes by form; its data terms were not verified — ask in writing.** Best scan-like wall set by drawing type |
| [SkeySpot DELP](https://github.com/HAIx-Lab/Skeyspot) | 45 scanned electrical layouts, 2,450 symbols, 34 types — [paper](https://arxiv.org/abs/2508.10449) | "Academic research upon request". Authors in India; some symbol names (e.g. "Consumer Unit") look British |
| [RC Beams V1](https://huggingface.co/datasets/PNEngineeringDatasets/RC_Beams_Dataset_V1) | 25 beam reinforcement drawings, PDF and 1200 dpi PNG | Says "training & research only"; LICENSE.txt not read; no object labels described |
| [ROBIN](https://github.com/gesstalt/ROBIN), [BRIDGE](https://research.iitj.ac.in/publication/bridge-building-plan-repository-for-image-description-generation) (IIT Jodhpur) | 510 plans; over 13,000 plans | ROBIN repo is GPL-3.0. BRIDGE was collected from websites; no licence found |
| [TakeoffBench-V1](https://github.com/handoffai/residential-takeoff-benchmark) | 10 US homes, 2,009 checked items | Test code Apache-2.0; drawings by request for research |

**C. Non-commercial: do not train a product on these**

| Dataset | Size | Terms |
|---|---|---|
| [ArchCAD-400K](https://github.com/ArchiAI-LAB/ArchCAD) | 413,062 pieces of 14 x 14 m from 5,538 drawings, 27 classes incl. columns, beams, rebar, axis lines — [paper](https://arxiv.org/abs/2503.22346). 40,000 released so far | Repo: ["Commercial use is strictly prohibited… includes commercial research"](https://github.com/ArchiAI-LAB/ArchCAD/blob/main/LICENSE). [Hugging Face](https://huggingface.co/datasets/jackluoluo/ArchCAD): CC BY-NC 4.0, approval needed |
| [FloorPlanCAD](https://floorplancad.github.io/) | 15,663 CAD drawings, SVG and PNG, over 30 classes | CC BY-NC 4.0 on labels, and "We do not own the copyright of the drawings". Site unmaintained since 2022 |
| [CubiCasa5K](https://zenodo.org/records/2613548) | 5,000 plans (4,200/400/400), over 80 types, 5.5 GB; training database near 105 GB | Non-commercial: [CC BY-NC 4.0 in the repo](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE), CC BY-NC-SA 4.0 on Zenodo |
| [DrawingVQA](https://huggingface.co/datasets/S2-MIND/DrawingVQA) | 33 real construction drawings, 92 questions | CC BY-NC-SA 4.0 — [paper](https://arxiv.org/abs/2607.15418) |
| AntPlan (already used by Spine for layouts) | – | CC BY-NC 4.0; see `data/planbook/NOTICE.md` |

**Licence traps found**
- Several Hugging Face copies of FloorPlanCAD carry a CC BY-SA 4.0 tag, for example [Voxel51](https://huggingface.co/datasets/Voxel51/FloorPlanCAD). That card's own text says **non-commercial**, as does the original site. Follow the original.
- One Hugging Face copy of CubiCasa (`Barath/cubicasa`) is tagged Apache-2.0. The original is non-commercial.

**Coverage by element**

| Needed | Best commercially usable source | Status |
|---|---|---|
| Walls, doors, windows, rooms | ResPlan, ResPlan-FP | Good for homes |
| Columns, beams, grid | Only the 102-picture Roboflow set | **Missing** |
| Plumbing fixtures | Swiss Dwellings shapes; 54-sheet counts | Thin |
| Lights, sockets, HVAC, sprinklers | None found | **Missing**. A 2026 lighting study used a sponsor's private drawings — [arXiv 2608.14317](https://arxiv.org/abs/2608.14317) |
| Rebar, bar schedules | 25 drawings, terms unclear | **Missing** |
| Scale, dimensions, title block, door/window schedule | None found for buildings | **Missing** |

### Inferences
- "Publicly downloadable" is not the same as "free to train on". Record source, licence, date and proof for each file.
- Even a CC BY tag cannot grant rights the publisher did not own (listing pictures, vendor symbols). Prefer sets that contain only generated or original drawings.
- Research use of the non-commercial sets, to *compare* methods, is possible in a separate study. Keep those weights out of Spine. This is not legal advice.

### Gaps
- Not checked: RPLAN, CVC-FP, SESYD, WAFFLE and Structured3D terms. The restricted [UAE set](https://huggingface.co/datasets/directdataset/uae-floor-plans-free-dataset) needs a login.
- No dataset files were downloaded, so label quality is unverified.

## 4. What is missing for Indian drawings, and how can it be made legally?

### Takeaway
No open, licence-clear set of real Indian working drawings was found. The best route is Spine's own: use layered PDFs as an automatic labelling machine, remove the layers, and train on the result, with written permission from the drawing's owner.

### Cited Findings
**Layers as labels is proven**
- ArchCAD used layer and block names to label 5,538 drawings in 800 person-hours. The older FloorPlanCAD needed about 1,000 person-hours for 16,000 pieces. Of 11,917 collected drawings, only 5,538 had layers clean enough to use, and drafters still corrected the results — [arXiv 2503.22346](https://arxiv.org/abs/2503.22346)
- My arithmetic: about 8.7 minutes per whole drawing, after tools were built and with trained drafters.

**How many labelled sheets do models need?**

| Task | Labelled data | Result |
|---|---|---|
| Electrical symbols, one style | 45 scans, 2,450 symbols | mAP50 81% in the test table; 82.5% headline; rare symbols much worse — [SkeySpot](https://arxiv.org/abs/2508.10449) |
| Walls, one region | 500 plans | Mean IoU about 88% — [MitUNet](https://arxiv.org/abs/2512.02413) |
| Doors, walls and items for BOQ | 1,000 generated plus own drawings (144 drawn, 106 rooms kept for test, so at most about 38 others; my subtraction) | mAP50 79%, cost accuracy 89.5%, all on self-made drawings — [Zenodo](https://zenodo.org/records/25398261) |
| Mechanical drawing text | 1,000 + 1,406 drawings | F1 0.963 on numbers — [arXiv 2510.21862](https://arxiv.org/abs/2510.21862) |
| All elements, many building types | 10,000 to 400,000 pieces | Each doubling adds about 6.4 PQ points — [ArchCAD](https://arxiv.org/abs/2503.22346) |

**Generated data helps, but does not replace real data**
- For layout *generation* (a related task), generated pre-training beat real-data starting points by up to 40% when target data was scarce — [arXiv 2607.06483](https://arxiv.org/abs/2607.06483)

**Law and terms in India**
- Government is the first owner of copyright in a government work unless agreed otherwise (s. 17). It lasts 60 years from the year after publication (s. 28). Fair dealing covers "private or personal use, including research" (s. 52(1)(a)). The free-reproduction clause covers gazettes, Acts and similar papers; I saw no mention of tender drawings in it — [Copyright Act, 1957](https://copyright.gov.in/Documents/CopyrightRules1957.pdf)
- India has no text-and-data-mining exception. A DPIIT paper of 8 Dec 2025 rejected one for commercial AI and proposed a compulsory licence with royalties — [EU IP Helpdesk](https://intellectual-property-helpdesk.ec.europa.eu/news-events/news/generative-ai-copyright-licensing-one-nation-one-license-one-payment-framework-2025-12-29_en), [LiveLaw](https://www.livelaw.in/amp/ipr/centre-mandatory-license-for-ai-training-ai-training-copyrighted-works-royalties-for-creators-513425). I found no enacted law; 2026 status not verified.
- The open data licence (GODL) allows commercial use and derivatives, but excludes personal information and data under other intellectual property rights — [GODL text](https://en.wikipedia.org/wiki/Template:GODL-India-text). One discussion says it covers data on the government data platform, not every government paper — [Datameet](https://groups.google.com/d/topic/datameet/mhhtqMDoUsE).
- Site policies differ. PIB allows free reproduction but not of third-party material — [PIB](https://pib.gov.in/Content/102_2_Copyright-Policy.aspx). Puducherry PWD's page both requires permission and allows free reproduction, so it contradicts itself — [PWD Puducherry](https://pwd.py.gov.in/copyright-policy).
- CPWD tender papers can be downloaded free, but copies of its Works Manual say reproduction needs written permission (unofficial copies, search summary only) — [Scribd](https://www.scribd.com/document/396981850/worksmanual2014-pdf). CPWD's copyright page blocked my request.

### Inferences
**What is missing:** Indian layer names (varied, mixed-language, from many offices), 230/115 mm brick and 200/150/100 mm block walls, room sizes written as `6225 x 4000`, D/W/V marks with schedules, RCC framing plans, bar bending schedules, light/fan/socket symbols, GA sheets with stamps and scan noise.

**Legal ways to make it, best first**

| Source | How | Permission |
|---|---|---|
| 1. Layered PDFs the user may use | Spine reads layers → person corrects → save labels → delete layer names → keep vector *and* make scan-like pictures | Written permission from the **architect or owner**, naming AI training and commercial use. A client's file is not automatic permission |
| 2. Generated Indian sheets | Draw ResPlan or Spine's own layouts with Indian wall sizes, marks, schedules, columns, symbols and many layer styles | Own work; credit ResPlan |
| 3. User corrections | Save before/after for each edit in the review screen | Opt-in, on the Mac by default, project details removed |
| 4. Drawings made for this purpose | Pay a drafter for sheets with a signed rights transfer | Cleanest rights |
| 5. Tender drawings | **Do not train on them** until written permission. Use for eyeballing only | Ask the department and check for private architects |

- Layers can be wrong. Hold out a set labelled by hand so the model is not marked against its own mistakes.
- Strip names, stamps, addresses and title blocks before any file goes to Colab, because it leaves the Mac.

**Data target (estimate, not from a source)**

| Stage | Real sheets | Generated sheets | Purpose |
|---|---|---|---|
| Test set, locked | 30 from at least 10 offices | 0 | Judge everything |
| First model | 60–100 from at least 10 offices | 2,000–5,000 | Walls, openings, columns on unlayered PDFs |
| Useful product | 300–500 from at least 25 offices | 10,000 | Add scans, fixtures |
| MEP symbols | 40–60 sheets **per trade** | Symbol paste-ins | Lights, fans, sockets first |

### Gaps
- CPWD's and the e-procurement portals' exact copyright terms: not verified. A lawyer should confirm the permission wording.
- How many layered PDFs the user already has permission to use is unknown.

## 5. What approach is realistic on this hardware?

### Takeaway
Keep the rules for measuring. Add one small line classifier for unlayered PDFs and one small picture model for scans, trained on free Colab and run on the Mac one page at a time. Do not train a large vector transformer or a vision-language model.

### Cited Findings
| Model | Reported training | Fits free Colab T4? |
|---|---|---|
| VecFormer | 8 A100, 500 epochs — [paper](https://arxiv.org/html/2505.23395v3) | No |
| DPSS | 8 A800, 50 epochs (FloorPlanCAD), 10 epochs (ArchCAD) — [paper](https://arxiv.org/abs/2503.22346) | No |
| CubiCasa5K model | 3 hours on one GTX Titan X for a first stage on the earlier 815-plan type of set — [paper](https://arxiv.org/abs/1904.01920) | Yes, that scale |
| DeepFloorplan | One Titan Xp, 40,000 steps — [paper](https://arxiv.org/abs/1908.11025) | Yes |
| MitUNet | One GPU workstation, 30 epochs per stage, batch 4, 512 px — [paper](https://arxiv.org/abs/2512.02413) | Yes |
| SkeySpot (YOLOv8) | 200 epochs on 45 sheets; its app runs in 2 CPU cores and 2.7 GB memory — [paper](https://arxiv.org/abs/2508.10449) | Yes |

- Free Colab runs at most 12 hours, stops when idle, and does not promise a GPU — [Colab FAQ](https://research.google.com/colaboratory/faq.html)
- RF-DETR Small takes 3.5 ms per 512 px picture on its makers' GPU setup — [README](https://github.com/roboflow/rf-detr). A Mac will be much slower.
- The Mac had 1.9 GB free on 24 Dec 2026 (`df`), so CubiCasa5K (5.5 GB) would not even fit.

### Inferences
**Recommended order**

| Step | What | Why |
|---|---|---|
| 0 | Test set and scoring script | Nothing can be proved without it |
| 1 | Rule fixes: slanted walls, door/window schedule, saved layer mapping per office, only bill beams that are drawn or confirmed, warn when printed scale disagrees | No training, helps layered PDFs at once |
| 2 | Try the existing Design reader on unlayered vector PDFs as a **baseline** | Already written; a new model must beat it |
| 3 | **Line classifier** for unlayered vector PDFs: each line gets wall / door / window / column / dimension / other from its length, angle, width and neighbours. Existing rules then measure | Small, exact lengths kept, labels come free from layers |
| 4 | **Picture model** for scans: small U-Net for walls plus D-FINE or RF-DETR Small for openings, columns, fixtures; snap to straight lines | Only for pages with no usable vectors |
| 5 | MEP counting: "click one symbol, find the rest", checked against the legend; detector later | Works with little data; same idea as Autodesk's symbol detection |
| 6 | Local language model only for layer names, sheet type and title block | Must pick from a list, never give numbers |

**Estimates (mine, none measured)**

| Item | Estimate |
|---|---|
| Line classifier size | 0.1–2 M parameters, under 10 MB; tree-based or small graph model |
| Its training | Minutes on the Mac (trees) to 1–3 h on a T4 (graph model, about 100 sheets) |
| Its speed on M1 | 1–5 s per sheet after line extraction |
| Wall U-Net, 5,000 tiles of 512 px, 40 epochs | 1.5–3 T4 hours |
| Detector, 2,000 tiles, 50 epochs | 2–5 T4 hours, plus resumes |
| A1 sheet at 200 dpi | 6,622 x 4,677 px, about 48 tiles of 1,024 px with 20% overlap |
| Detector on M1 | 5–20 s per A1 sheet; model file 40–130 MB; memory 1–2 GB, so one page at a time |
| Person time | 15–40 minutes to correct one layered sheet; 1–3 hours to measure a test sheet by hand |

- Export to ONNX or Core ML so that PyTorch is not needed in the app.
- Sell-ready licence stack: own data + ResPlan, RF-DETR/D-FINE, PaddleOCR. PyMuPDF still needs a decision (AGPL, paid licence, or replacement).

### Gaps
- No source gives M1 speed for these models on A1 sheets. Measure before promising a time.

## 6. What test set and pass marks would prove a new model is better?

### Takeaway
Use 30 hand-measured Indian sheets the model has never seen, split by architect's office. Judge final quantities, not only model scores. A new model may replace a rule only where it wins on the same sheets without making layered PDFs worse.

### Cited Findings
- Good published scores drop sharply on different buildings (83.2 to 60.5 PQ for the same method) — [ArchCAD](https://arxiv.org/abs/2503.22346). So test sheets must come from other offices.
- Two careful professionals differ: estimators had 87.9% of matched items within 25%, and one person's repeat can differ by 10% — [Handoff](https://arxiv.org/abs/2608.15032). So measure each test sheet twice and settle differences.
- Togal's real-project errors give a market reference: area median 3.5% (my arithmetic), 11 of 13 counts exact, skirting −79% — [ASC 2026](https://easychair.org/publications/paper/pkrRp)
- A score based on the human work needed to fix a draft has been published — [arXiv 2608.25608](https://arxiv.org/abs/2608.25608)

### Inferences
**Test set (proposal):** 30 sheets, at least 10 offices, none used for training or rule tuning.

| Group | Sheets |
|---|---|
| Layered vector PDF | 10 (must not get worse) |
| The same 10 with layers removed | 10 paired copies, free extra test |
| Naturally unlayered vector PDF | 8 |
| Real scan or photo | 7 |
| Framing plan and MEP | 5 |

- Size check: to know a 95% recall within ±2 points needs about 460 examples of that item (standard formula, assumes independent items). With 30 sheets, doors and windows should reach that. Columns may not, so report the range.

**Pass marks (proposed targets, my judgement)**

| Measure | Vector PDF | Scan | Blocks release |
|---|---|---|---|
| Scale error | ≤ 0.5% on 95% of sheets; otherwise the app must ask | ≤ 1% after one known length | Any wrong scale shown as certain |
| Total wall length per sheet | Median error ≤ 3%, worst ≤ 8% | ≤ 6%, worst ≤ 15% | – |
| Wall thickness class (115/230, 100/150/200) | ≥ 95% of length | ≥ 85% | – |
| Room and slab area | Median error ≤ 2%, 90% of rooms within 5% | ≤ 4% | – |
| Doors and windows | Recall ≥ 95%, precision ≥ 97% | ≥ 88% / 92% | – |
| Opening width | 95% within 50 mm | 90% within 100 mm | – |
| Columns | Recall and precision ≥ 98% | ≥ 92% | – |
| Fixtures and MEP symbols | Recall ≥ 95%, precision ≥ 95% per type | ≥ 85% / 90% | – |
| Skirting and other lengths | Within 5% | Within 10% | Tested separately from areas |
| BOQ value from drawn items | Within 5% per sheet | Within 10% | – |
| Time to check and fix | At least 50% less than by hand | At least 30% less | – |
| Layered PDFs | No measure worse than today by more than 0.5 points | – | Yes |

- A 0.5% scale error becomes about 1% in area, so scale is the first gate.
- Compare on the same sheets: today's reader, the Design reader, and the new model. Accept only if the improvement holds when sheets are re-sampled (95% bootstrap range above zero).
- Report "missed", "extra" and "wrong size" separately. Report "not sure" too: a model that asks is safer than one that guesses.
- Score only quantities *read from the drawing*. Keep allowances (pipes, steel, wiring) out, or the result says nothing about reading.
- Also run Kreo's 7-day trial on 3–5 permitted sheets, to get a real outside comparison — [trial terms](https://www.kreo.net/pricing).

### Gaps
- Pass marks are proposals. I found no Indian standard for the accuracy of an automatic takeoff.
- A quantity surveyor should agree the measuring rules for the test (centre line or face, corners, columns in walls) before anyone measures.
