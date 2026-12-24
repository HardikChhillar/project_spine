# AI floor plan generation: Spine's designer against the best alternatives, and data to train a better one

Research date: 24 December 2026. Labels used below:
- **[code]** read in the Spine source today. The app was not run and nothing in it was changed.
- **[claim]** a vendor's or author's own statement, not independently tested.
- **[estimate]** my own number.
- **[not verified]** could not be opened or confirmed.

Two disclosures. These notes were written by a Claude model, and one of the top-ranked general models in the HouseBench results is Anthropic's Opus 5.5. The licence readings are not legal advice.

## 1. What does Spine's designer do today, and where is it weak?

### Takeaway
Spine has two designers: a fixed two-row template and a statistics-plus-search generator learned from 405 AntPlan drawings. Both produce checkable plans. Missing attached baths are caused by the search rules, not mainly by a shortage of data. The learned statistics are under a non-commercial licence, so they must be replaced before paid use.

### Cited Findings
**How it works**
- Fixed layouts: a living side, then rooms in two rows with a passage between. "Plain arithmetic, no language model." — [code] `backend/engines/spine_agents/rows.py`
- Learned layouts: simulated annealing over a cutting tree of rectangles. Each search takes 4,000 rounds; the main room list gets 8 random starts and each alternative list gets 3. Up to 2 layouts are shown. — [code] `backend/engines/planbook/make.py` (`search`, `_found`, `layouts`); `backend/modules/design.py` (`learned`)
- What is learned: room area against flat area, room shape, daylight share, steps from the front door, which touching rooms share a door, and usual furniture. No single layout is stored. — [code] `backend/engines/planbook/learn.py`; `data/planbook/NOTICE.md`
- Training: 405 plans, tested on 100 hidden plans. It ranks a real plan above the same plan with room uses shuffled 99.2% of the time (480 tries). — [code] `data/planbook/model.json`, field `test`
- Room size guesses are weak: median error 26.6%, against 29.6% for one fixed size per room type. — [code] `data/planbook/model.json`
- The AntPlan drawings have no scale. Spine infers it from doors (0.8 m) and beds (2.05 m), and expects about 5 to 10% length error. — [code] `backend/engines/planbook/read.py`; `data/planbook/NOTICE.md`
- Rule checks loaded for Maharashtra: 8 (room height, bathroom size, bathroom ventilation, light, door width, door height, reachability, furniture overlap). They are marked unverified until an architect confirms. — [code] `data/rules/in-mh-2020.json`; `docs/DATA_SOURCES.md`
- Margins and FSI are worked out for the plot. — [code] `backend/modules/location.py`

**Where it is weak**
- Brief limits: 1 to 4 BHK, 1 to 3 baths, and one rectangular footprint with sides of 6 to 20 m. — [code] `backend/modules/design.py` (`Brief`, `LEAST`, `MOST`)
- Balcony, pooja room, parking, stairs, study, store, utility/wash area, Vastu and extra floors are recognised in the words, then listed as `not_drawn`. — [code] `backend/modules/design.py` (`WISHES`, `read_brief`)
- **Attached baths are blocked in three places:**
  - `cost()` never walks on through a bedroom (`if kinds[a] in SHY or kinds[a] == "kitchen": continue`). A bath reachable only from a bedroom therefore counts as unreachable and costs 2 "bad" points, multiplied by 100. — [code] `backend/engines/planbook/make.py` lines 137 and 143
  - `_found()` keeps only results with cost below 100, so such a layout is always discarded. — [code] `backend/engines/planbook/make.py`
  - `shape.connect()` takes 0.6 off any door that leads on from a bedroom. — [code] `backend/engines/planbook/shape.py`
- The fixed layout only places baths between bedrooms in the top row, with doors to the passage. — [code] `backend/engines/spine_agents/rows.py`
- **L shapes are impossible** in the search, because each room is one rectangle from a cutting tree. — [code] `backend/engines/planbook/make.py` (`_place`)
- The generator ignores road side, north, neighbours' walls and existing columns. `Brief` has no such fields. — [code] `backend/modules/design.py`
- The room types it can generate have no pooja kind. `utility` and `balcony` exist in the plan schema but are never generated. — [code] `backend/engines/spine_geometry/schema.py`; `make.py` (`programs`)

**Licence position of the present model**
- AntPlan annotations are CC BY-NC 4.0. The dataset card says copyright in the drawings "remains with the original rights holders", and it names no country of origin. — [AntPlan card](https://huggingface.co/datasets/OldDelorean/AntPlan)
- Spine's own notice already says to get permission or delete `model.json` before selling Spine or using it in paid work. — [code] `data/planbook/NOTICE.md`

**A small check I ran**
- In the 10 ResPlan flats already stored in Spine, 12 of 23 bathrooms open only to a bedroom, and 8 of 10 flats have at least one such bath. The test was a door within 12 cm of a bedroom and not of the living room or kitchen. — [estimate] from `data/samples/plans/resplan-*.json`. The sample is far too small to generalise.

### Inferences
- **What Spine does better than most:** its output is editable, dimensioned geometry with real walls and openings. It is rule-checked, goes to DXF, IFC and BOQ, and runs offline. No research model reviewed here offers that whole chain.
- **What Spine does worse:** variety, room proportions, attached baths, non-rectangular rooms and plots, multi-floor plans, orientation, and reading the brief.
- More training data alone will not add attached baths or L shapes. The search has to allow them first.
- The 99.2% figure does not show design quality. A shuffled plan is an easy opponent, and that score has never been compared with an architect's opinion.

### Gaps
- No architect has scored Spine's own layouts, and no published benchmark has been run on them. Every "better" or "worse" above is a reading of features, not a measured result.
- Whether statistics derived from CC BY-NC labels count as adapted material is a legal question I did not resolve.

## 2. Which commercial products and open research models lead, and with what evidence, price and licence?

### Takeaway
In the only broad benchmark found (HouseBench, December 2026), frontier general-purpose AI models clearly beat every specialised floor plan model. Most released specialised models are also barred from commercial use. Among products, Maket and the Indian tool Cadbull AI are nearest to Spine's use, but their quality claims are untested.

### Cited Findings
**HouseBench: 32 models on 300 unseen homes**
- Its scoring tool covers requirements, room rationality, organisation, circulation and daylight. It agrees with human consensus on 87.2% of pairs, against 67.7% for similarity to the original plan. — [HouseBench](https://arxiv.org/html/2612.01873)
- Only 16% of the specialised models' plans connect the entrance to every room. General-purpose models manage 93% and image generators 31%. — [HouseBench](https://arxiv.org/html/2612.01873)
- Placing doors by rules scores higher on circulation (2.17 of 5) than predicting doors with a network (1.20). — [HouseBench](https://arxiv.org/html/2612.01873)
- Quality shows no clear improvement with publication year (Kendall tau -0.06). — [HouseBench](https://arxiv.org/html/2612.01873)

Totals out of 5, all from [HouseBench](https://arxiv.org/html/2612.01873). Compare only within a column. Models scored without windows or doors are judged on fewer dimensions.

| Model | No outline | Outline only | Outline + rooms |
|---|---|---|---|
| Gemini4-Argon | 4.71 | 4.72 | 4.65 |
| GPT6-Astra | 4.70 | 4.69 | 4.61 |
| Opus 5.5 | 4.65 | 4.74 | 4.63 |
| Graph2Plan | – | 4.02 | 4.10 |
| GSDiff (rooms only) | 3.08 | 3.97 | – |
| HouseMind (rooms only) | – | – | 3.91 |
| House-GAN++ (no windows) | 3.26 | – | – |
| ChatHouseDiffusion (rooms only) | – | – | 3.24 |
| HypergraphFormer (no windows) | – | – | 3.20 |
| Floor-Plan-RLVR (no windows) | 3.18 | – | – |
| HouseDiffusion (no windows) | 1.83 | – | – |
| Tell2Design (rooms only) | – | – | 0.43 |

- Possible conflict of interest: the benchmark's website is under the name of Sizhong Qin, who is also first author of HouseMind, one of the tested models. — [HouseBench README](https://github.com/floorplan-benchmark/HouseBench_PlanGrader); [HouseMind](https://housemind.github.io)
- Limits of this evidence: the thresholds follow Chinese homes, plans are single-level, an AI model does part of the scoring, and India is not mentioned. — [HouseBench](https://arxiv.org/html/2612.01873)

**Open models: licence and commercial use**

| Model | Released | Licence and commercial use |
|---|---|---|
| HouseDiffusion | Code, weights | "Not allowed for commercial usage" — [LICENSE](https://github.com/aminshabani/house_diffusion/blob/main/LICENSE) |
| House-GAN++ | Code, weights | "Can only be used for research purposes", then GPL v3 text — [LICENSE](https://github.com/ennauata/houseganpp/blob/master/LICENSE) |
| Graph2Plan | Code | No licence file found, so assume no permission — [repo](https://github.com/HanHan55/Graph2plan) |
| GSDiff | Code, weights | GPL v3 code — [LICENSE](https://github.com/SizheHu/GSDiff/blob/main/LICENSE) |
| ChatHouseDiffusion | Code | Apache 2.0 code — [LICENSE](https://github.com/ChatHouseDiffusion/chathousediffusion/blob/main/LICENSE) |
| Floor-Plan-RLVR (Llama 3.3 70B) | Code, weights | No licence file found — [repo](https://github.com/ludolara/floor-plan-rlvr) |
| HypergraphFormer (Qwen3-4B) | Authors say code and WMR24 test data are released; I found no link [not verified] | Unknown — [paper](https://arxiv.org/abs/2605.18932) |
| HouseMind (Qwen3-0.6B) | Project page links two unlabelled cloud downloads; not opened | Code and weight licence not verified — [page](https://housemind.github.io) |
| MSD baselines | Code | No licence file found — [repo](https://github.com/caspervanengelenburg/msd) |
| KREMLAS (evolution search, no training) | Code | CC BY 4.0 — [LICENSE.md](https://github.com/koenigrei/entwurfsforschung/blob/main/kremlas/LICENSE.md) |

- RPLAN, the training set behind most of these models, is limited to "non-commercial research and academic purposes". — [RPLAN form](https://docs.google.com/forms/d/e/1FAIpQLSfwteilXzURRKDI5QopWCyOGkeb_CFFbRwtQ0SOPhEg0KGSfw/viewform)

**KREMLAS: the closest relative to Spine's method**
- On 5,071 unseen Swiss flats it found a plan meeting every rule for about 70 in 100. On 998 Finnish flats it was about 80 in 100. [claim, author's working paper of 23 December 2026, not peer reviewed] — [Zenodo 25566243](https://zenodo.org/records/25566243)
- It supports optional L-shaped rooms and a two-storey house with a stair at the same place on both floors. — [KREMLAS README](https://github.com/koenigrei/entwurfsforschung/tree/main/kremlas)
- A sister study: in 73 of 100 real Swiss flats, the bathroom and all bedrooms open onto one hall. Search programs produced this in only 1 to 7 of 100 plans unless told. — [Zenodo 25501989](https://zenodo.org/records/25501989)

**Published model metrics (author-reported, on RPLAN)**
- RLVR against HouseDiffusion on 8 rooms: compatibility 0.15 against 2.5, FID 7.0 against 9.5 (lower is better for both). Overlapping rooms remain in 13% of its 8-room plans. — [RLVR paper](https://arxiv.org/html/2605.14117)
- HypergraphFormer: graph edit distance 1.62, against 1.95 for HouseDiffusion and 2.59 for House-GAN++. Its authors refuse to report FID because it ignores connectivity and overlaps. — [HypergraphFormer](https://arxiv.org/abs/2605.18932)
- HouseMind: FID 1.89, graph edit distance 1.03, about 2 seconds per plan on an RTX 3090. — [HouseMind](https://arxiv.org/html/2603.11640v1)
- MSD baselines on multi-flat floors: best overlap score (MIoU) 42.4 from a graph-informed U-Net; best compatibility 87.1 from a modified HouseDiffusion. The authors call the results "far from accurate yet". — [MSD paper](https://arxiv.org/pdf/2407.10121)

**Commercial products (prices read 24 December 2026 unless noted)**

| Product | Price | Fit for Indian homes |
|---|---|---|
| [Maket](https://www.maket.ai/pricing) | Free: 30 credits once. $20/month: 300 credits. $100/month: 3,000. One floor costs 20 credits | Homes, multi-floor, DXF and PDF on paid plans. The page mentions no Indian rules |
| [Cadbull AI](https://ai.cadbull.com/tools/floor-plan-generator) (Vastu-focused) | From $9.99 for 50 credits. The page gives both 1 and 20 credits per plan | [claim] 1 to 5 BHK, facing, Vastu, puja room, G+2 with stairs, DXF. "98% Vastu-pass rate" has no stated method |
| [Studio Matrx](https://www.studiomatrx.org/guides/ai-floor-plan-generator) (sells to Indian users) | [claim] Rs 2,499/month; firm tool from Rs 14,999/month | [claim] Vastu score and code checks; several features still alpha or beta |
| [Snaptrude](https://www.snaptrude.com/pricing) | Free tier, no exports. $50/month yearly or $60 monthly. Max $100 to $125 per seat | Professional BIM design tool with an AI agent |
| [Finch](https://www.finch3d.com/pricing) | Free; EUR 79/month; Enterprise from EUR 14,500/year | AI floor plan generation and code checks listed under Enterprise only |
| [ARCHITEChTURES](https://architechtures.com/en/pricing) | Rs 2,693/month billed yearly; Business Rs 16,063/month | Housing blocks; XLSX, DXF and IFC exports |
| [TestFit](https://www.testfit.io/pricing) | From $75/month; Site Solver from $15,000/year | Site feasibility; room-level flat design not confirmed |
| [Autodesk Forma Building Layout Explorer](https://adsknews.autodesk.com/en/news/building-layout-explorer-in-autodesk-forma/) | Price not found | Experimental (2 June 2026), only for commercial users with US-stored data |
| Hypar | [G2](https://www.g2.com/products/hypar/pricing) lists none; directories conflict | Mostly offices and healthcare |
| qbiq | Third-party listing only: $29.99/month or $0.15/sq ft/year [not verified] ([directory](https://datadrivenaec.com/tools/qbiq)) | Office focus; no home product found |

### Inferences
- "Train a specialised neural model" is not the obvious winner. Current evidence supports a strong reasoner proposing the layout, rules placing the doors, and a checker rejecting failures. Spine already has the last two parts.
- **The strongest quality option conflicts with Spine's promise** that nothing leaves the Mac. A frontier model could be an opt-in helper that receives only the brief and plot size. That is a product decision for the owner.
- No released specialised model reviewed is a safe drop-in for paid use. Even with permissive code (ChatHouseDiffusion), weights trained on RPLAN carry its non-commercial condition as a risk.
- KREMLAS is the best code to study first: same family of method, clear licence, and it handles both of Spine's known gaps.
- For Indian buyers, Cadbull AI and Studio Matrx already advertise what Spine lists as `not_drawn`.

### Gaps
- No independent test of any commercial product's plan quality was found.
- HouseBench gives no cost or time per plan, and it did not test Qwen3-4B, the size Spine runs locally.

## 3. Which datasets exist, and which may be used for a commercial product?

### Takeaway
ResPlan is the best starting set: 17,000 metric, South Asian plans under CC BY 4.0. Swiss Dwellings and MSD (CC BY 4.0) are the safe second source for structure, not style. AntPlan, RPLAN, CubiCasa5K, Tell2Design, FloorPlanCAD and LIFULL must stay out of a commercial model.

### Cited Findings
**Usable commercially on the stated licence**

| Dataset | Size and format | Labels | Region | Licence | Use for Indian homes |
|---|---|---|---|---|---|
| [ResPlan](https://github.com/m-agour/ResPlan) | 17,000 plans: 13,053 train, 1,632 validation, 1,632 test, 683 augmented. Vector polygons in metres (pickle) | Rooms, walls, doors, windows, front door, balcony, stairs, storage, parking; typed room links | South Asia; countries not named | [CC BY 4.0 data, MIT code](https://github.com/m-agour/ResPlan/blob/main/LICENSE) | **High** |
| [Swiss Dwellings v3](https://zenodo.org/records/7788422) | 45,176 flats, about 3,100 buildings, 932 MB zip | Geometry, room types, daylight, noise, views | Switzerland | CC BY 4.0 | Medium: corridors, stair cores, multi-flat floors |
| [MSD (4TU)](https://data.4tu.nl/datasets/e1d89cb5-6872-48fc-be63-aadd687ee6f9) | 4,167 training floors; about 5.5 GB in total | Room graph and structure | Switzerland | CC BY 4.0 | Medium |
| [MSD JSON](https://zenodo.org/records/17294451) | 4,572 floors, 320 MB | Rooms and graphs in JSON | Switzerland | CC BY 4.0 | Medium, and easier to download |
| [HouseBench task books](https://huggingface.co/datasets/nixuygnay/HouseBench_Taskbooks) | 300 briefs, answers withheld | Outline, entrance, rooms, adjacency | Mostly Chinese conventions | CC BY 4.0; [grader](https://github.com/floorplan-benchmark/HouseBench_PlanGrader) MIT | Testing only |
| [ProcTHOR](https://github.com/allenai/procthor) | 10,000 generated houses in [ProcTHOR-10K](https://github.com/allenai/procthor-10k) | 3D rooms and objects | Synthetic | Apache 2.0 generator code; data file terms not checked | Low |
| [manual-floor-plan-1k](https://huggingface.co/datasets/zimhe/manual-floor-plan-1k) | 1,007 images with captions | Walls, colours, captions | Not stated | Uploader marks MIT; origin not documented | Low |

**Not usable in a commercial product without separate permission**

| Dataset | Size | Restriction |
|---|---|---|
| [AntPlan](https://huggingface.co/datasets/OldDelorean/AntPlan) (now in Spine) | 505 plans, 64,333 labels, boxes with no scale | CC BY-NC 4.0; drawings owned by others |
| RPLAN | 80,788 plans, 256x256 images ([size](https://arxiv.org/pdf/2508.14006)) | [Non-commercial research only](https://docs.google.com/forms/d/e/1FAIpQLSfwteilXzURRKDI5QopWCyOGkeb_CFFbRwtQ0SOPhEg0KGSfw/viewform), no redistribution |
| [LIFULL HOME'S](https://www.nii.ac.jp/dsc/idr/en/lifull/) | 5.31 million high-resolution plan images, Japan | University or public research staff only; companies refused |
| [CubiCasa5K](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE) | 5,000 plans, 80+ object types | CC BY-NC 4.0 in the repo; [Zenodo](https://zenodo.org/records/2613548) says CC BY-NC-SA 4.0 |
| [Tell2Design](https://github.com/LengSicong/Tell2Design) | Text and plan pairs; size not checked | Data CC BY-NC 4.0, code Apache 2.0 |
| [FloorPlanCAD](https://floorplancad.github.io/) | 15,663 CAD drawings | CC BY-NC 4.0; drawings owned by others |

**Quality and legal limits of ResPlan**
- Source plans came from public property listings in South Asia. Platform names are withheld, so outsiders cannot audit the origin. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)
- The licence covers only the authors' own contributions. It says no licence is "asserted, required, or granted" over the building layouts, and it has a takedown route. — [LICENSE](https://github.com/m-agour/ResPlan/blob/main/LICENSE)
- Median floor area is 110 sq m; 47% of plans are 2-bedroom and 36% are 3-bedroom. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)
- In a 500-plan audit, 83.1% of room polygons had a plausible area. 53.8% of all polygons are rectangles and 9.5% are L-shaped. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)
- 1,170 plans (6.9%) are near-duplicates, and 154 test plans have a near-copy in training. A split without these duplicates is provided. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)
- It has no furniture and no multi-floor plans. — [ResPlan repo](https://github.com/m-agour/ResPlan)
- Region matters: a room labeller trained on RPLAN and tested on ResPlan scores 0.582 accuracy, against 0.926 when trained on ResPlan. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)

**Indian and Vastu data**
- **No documented, vector-format Indian home dataset was found.** The leads below are weak.
- [Floorplan_Dataset_22022024](https://huggingface.co/datasets/umesh16071973/Floorplan_Dataset_22022024): 6,492 rows, marked MIT. Captions name plot sizes and facing. The first rows repeat the same plot with reworded questions, so unique plans are probably far fewer.
- [vastu floor plan (Roboflow)](https://universe.roboflow.com/vickys/vastu-floor-plan): a search listing shows CC BY 4.0. The page returned an error, so size and labels are [not verified].
- [FloorPlan (Kaggle)](https://www.kaggle.com/datasets/mazharrehan/floorplan): a search listing says 308 images of 5, 10 and 20 Marla plots, CC BY 4.0. Marla suggests Pakistan or north India. [not verified]
- [PAHAL](https://www.undp.org/india/publications/pahal-prakriti-hunar-lokvidya-compendium-rural-housing-typologies): 108 rural house designs for 62 housing zones in 15 states, per [ministry figures](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2021/nov/doc202111141.pdf). A PDF, not a dataset; reuse terms not checked.

### Inferences
- **First data action:** retrain `learn.py` statistics on ResPlan's duplicate-free training split and retire the AntPlan `model.json`. That removes the clearest licence blocker and raises the set from 405 to about 13,000 plans with real scale.
- This needs a new reader, because `read.py` expects AntPlan pixel boxes. Two things are lost:
  - Furniture statistics, which must come from Spine's own standard sizes.
  - Possibly the `passage` type. The ResPlan paper's listed room types do not include a corridor, so hub logic would need rework. Check this in the data.
- "Permitted on the stated licence" is not "risk-free" for ResPlan. The hidden source and listing-site terms are a residual risk that a lawyer should look at before sale.
- Keep ResPlan's test split for testing only. The 10 flats in Spine already come from it.

### Gaps
- WMR24, a set of architect-designed plans used by HypergraphFormer, is said to be released; no link or licence was found.
- Kaggle and Roboflow pages could not be read automatically. Check their licence, origin and unique plan count by hand.

## 4. What is missing for Indian plans, how can that data be made legally, and how many plans are needed?

### Takeaway
No source found labels Vastu, puja rooms, wash areas or attached baths for Indian homes. Most of these should be rules and briefs rather than learned patterns. The practical plan is ResPlan for general habits, plus 300 to 500 owned Indian plans, with synthetic variations and user corrections.

### Cited Findings
**What published models needed**

| Approach | Training plans | Result |
|---|---|---|
| Spine today | 405 | Statistics only — [code] `data/planbook/model.json` |
| HypergraphFormer, 1,000 plans | 1,000 | Exact graph match 4.3% on RPLAN, 12.3% on unfamiliar plans — [paper](https://arxiv.org/abs/2605.18932) |
| HypergraphFormer, 5,000 plans | 5,000 | 9.9% and 21.9% — [paper](https://arxiv.org/abs/2605.18932) |
| HypergraphFormer, 25,000 plans | 25,000 | 33.1% and 43.3% — [paper](https://arxiv.org/abs/2605.18932) |
| HypergraphFormer, all data | about 50,000 | 40.9% and 52.5% — [paper](https://arxiv.org/abs/2605.18932) |
| RLVR | 44,859 to 65,000 per task | See section 2 — [paper](https://arxiv.org/html/2605.14117) |
| HouseMind | 76,122 | See section 2 — [paper](https://arxiv.org/html/2603.11640v1) |

- Retrieval is a strong low-cost baseline. Picking a ResPlan plan by room count and graph gives 97.6% correct room counts and 90.3% adjacency. A small trained model (CVAE) gave 99.5% and 68.3%. — [ResPlan v2](https://arxiv.org/pdf/2508.14006)

**Law**
- India's Copyright Act has no specific exception for text and data mining. The government's December 2025 working paper proposing a compulsory paid AI training licence was still a proposal in the sources found. — [Intepat](https://www.intepat.com/blog/ai-training-copyright-india-dpiit-hybrid-model); [India AI Rulebook](https://indiaairulebook.com/learn/ai-policy/ai-and-copyright)

**Demand**
- The figure that 78% of top-city buyers want Vastu comes from a vendor page citing Anarock, and I could not confirm it. — [Studio Matrx](https://www.studiomatrx.org/guides/ai-floor-plan-generator)

### Inferences
**Rule, search or data? (my recommendation)**

| Missing item | Handle by | Data to collect |
|---|---|---|
| Attached bath | Search: treat bedroom + bath as one suite; keep one common bath | Share of attached baths by BHK, from ResPlan door links |
| L-shaped rooms and plots | Search: a room may be two joined rectangles; plot as a polygon | Shape frequency from ResPlan |
| Setbacks, FSI | Rules only; never learned | Architect-checked rule tables, plot and road side |
| Vastu | Optional score, kept apart from legal rules | An agreed rule list, with north marked on each plan |
| Puja room | New room type, or a niche in the living room or kitchen | Position, size and facing in owned plans |
| Wash / utility | Must touch the kitchen and an outside wall | Position and size in owned plans |
| Stairs, more floors | One stair shaft and stacked wet areas shared by all floors | Paired ground and upper floor plans |

**Ways to make the data legally**
1. **Own and commissioned drawings.** Get written permission that covers AI training and commercial use. Ask for DXF. Remove names, addresses and survey numbers.
2. **Redraw from facts.** Draw fresh plans from a brief and room sizes. Do not trace published plans without permission.
3. **Synthetic plans.** Let the improved search make thousands of plans, keep those that pass, and have an architect rate a sample. This teaches a model Spine's rules, not new taste, so mark every such plan as synthetic.
4. **User corrections.** With opt-in, save the brief, the options shown, the one chosen and each edit. Spine already records edits as replayable operations (`backend/engines/spine_geometry/change.py`), so this could become the most valuable set.
5. **Avoid** scraping property portals, Pinterest, or plan-selling websites.

**What to record for each plan:** plot polygon, north, road side, authority, setbacks, floor number, room polygons and types, walls, doors, windows, attached or common bath, stairs, brief text, source, permission and date.

**How many plans [estimate]**
- 300 to 500 owned Indian plans: enough to tune statistics, set Vastu and puja preferences, and run a fair test. Keep 100 of these untouched for testing.
- 1,000 to 2,000: enough to try fine-tuning a small model already trained on ResPlan.
- 5,000 or more real plans: where a small language model begins to look useful, going by the HypergraphFormer table.
- Labelling time: 30 to 60 minutes per plan from clean DXF, so 300 plans is 150 to 300 hours of a drafter's work. Get local quotes; I found no reliable Indian price.

### Gaps
- No verified statistics were found for Maharashtra homes on attached baths, puja rooms or wash areas.
- Vastu has no single agreed rule list. An owner-chosen consultant or text is needed.
- Whether a permission form is adequate needs an Indian lawyer.

## 5. What approach is realistic on an 8 GB M1 Mac and free Colab T4?

### Takeaway
Improve the rules-plus-search designer first, then train a small ranking model, and only then try a small language model on Colab. Training a large diffusion or 70B model is not realistic here, and present evidence does not show it would give better homes.

### Cited Findings
**Reported training hardware**

| Model | Training hardware | Time |
|---|---|---|
| RLVR 70B | 24 H100s for the first stage, 28 for the second | Up to about 4 h, then up to about 2 h per task — [paper](https://arxiv.org/html/2605.14117) |
| HypergraphFormer (Qwen3-4B, LoRA) | 8 A100s, 5 epochs | Not found — [paper](https://arxiv.org/abs/2605.18932) |
| HouseMind (Qwen3-0.6B) | One RTX 5090, 32 GB | Not reported — [paper](https://arxiv.org/html/2603.11640v1) |
| ResPlan image diffusion baseline | One L40S, 100,000 steps | Not reported — [paper](https://arxiv.org/pdf/2508.14006) |
| ResPlan layout graph network | 13,000 parameters | Adjacency 0.999, but boundary fit only 0.520 — [paper](https://arxiv.org/pdf/2508.14006) |
| KREMLAS | No training | — [README](https://github.com/koenigrei/entwurfsforschung/tree/main/kremlas) |

- Free Colab runs "at most 12 hours, depending on availability", and GPU types are not guaranteed. — [Colab FAQ](https://research.google.com/colaboratory/faq.html)
- Unsloth says even Qwen3-14B fits a 16 GB T4 for fine-tuning, so a 4B model should fit. [claim] — [Unsloth](https://unsloth.ai/docs/models/tutorials/qwen3-how-to-run-and-fine-tune)
- Spine already runs `qwen3:4b` locally through Ollama. The virtual environment has Shapely and ONNX Runtime, but not PyTorch or OR-Tools. — [code] `README.md`; package list

### Inferences
**Options compared. Every time and cost here is my [estimate], not a measurement.**

| Option | Work and compute | Inference on the Mac | Verdict |
|---|---|---|---|
| A. Better search: suites, L shapes, north, ResPlan statistics | 2 to 4 weeks; no GPU | Seconds to a minute | **Do first** |
| B. Retrieve a similar ResPlan plan, then adapt it | 1 to 2 weeks; no GPU | Seconds | **Do second** |
| C. Small ranker on plan graphs, exported to ONNX | 1 to 3 h on a T4 | Under a second | **Do third**; needs architect ratings |
| D. Fine-tune Qwen3-0.6B to propose the room graph or cutting tree; Spine draws and checks | 8 to 20 h on a T4 over several sessions | 10 to 60 s | Experiment only |
| E. Fine-tune Qwen3-4B for the same job | 40 to 100 h or more on a T4; better on a rented GPU | 1 to 3 min; tight in 8 GB | Only if D shows promise |
| F. Diffusion on ResPlan | 20 to 60 h on a T4 | Seconds to a minute | Low priority: weak connectivity in tests |
| G. Opt-in frontier model proposes, Spine checks | About a week; pay per use | Needs internet | Test as a quality ceiling |

- Any model should propose a graph, a cutting tree or a ranking, never final coordinates. That fits the rule in `docs/DESIGN_TODO.md` ("The AI never writes coordinates") and the finding that rule-placed doors do better.
- A constraint solver (OR-Tools CP-SAT) could replace annealing if A stalls on multi-floor plans. Benchmark both before switching.
- Do not download the full MSD or CubiCasa5K files to this Mac. MSD is about 5.5 GB and [CubiCasa5K](https://zenodo.org/records/2613548) about 5.5 GB, while only about 1.8 GB is free. Convert data on Colab and bring back the small result.

### Gaps
- No published training or inference time exists for these models on a T4 or an 8 GB M1. A one-hour Colab trial should replace my estimates before any commitment.

## 6. What test set and pass marks would prove a new model beats the present designer?

### Takeaway
Freeze a 120-brief Indian test before building anything, run the present designer on it, and require the new one to win on both hard checks and blind architect choice. Do not use FID or the current "real beats shuffled" score as proof.

### Cited Findings
- HouseBench's grader is MIT-licensed, uses Python with Shapely and OR-Tools, and runs its objective part without an API key. — [PlanGrader](https://github.com/floorplan-benchmark/HouseBench_PlanGrader)
- Its default thresholds follow Chinese homes and need changing for other regions. — [HouseBench](https://arxiv.org/html/2612.01873)
- FID can be low even when rooms overlap or do not connect. — [HypergraphFormer, Appendix D](https://arxiv.org/abs/2605.18932)
- The KREMLAS study fixed its test plan before opening the test data, and found further problems in about 15 of 100 plans that had passed every rule. — [Zenodo 25566243](https://zenodo.org/records/25566243)
- Existing Spine tests check four plan shapes for whole, reachable, error-free learned layouts. — [code] `tests/test_planbook.py`

### Inferences
**Proposed test set (120 frozen briefs)**
- 60 briefs from real Indian plans with permission, across 1 to 4 BHK. Include narrow plots, four facings, and attached and common baths.
- 30 hard briefs: L-shaped plots, tight areas, puja and wash areas, and requests that cannot fit.
- 30 HouseBench task books, to compare with published scores.
- Split by building or project, so sister flats never sit in both training and test.
- When multi-floor work starts, add 20 two-floor briefs with a stair.

**Proposed pass marks (targets I set, not published standards)**

| Check | Pass mark |
|---|---|
| Room count and types as asked | At least 98% |
| Every room reachable; no overlaps or gaps | 100% of plans shown |
| Attached bath delivered when asked, with a common bath kept | At least 95% of feasible briefs |
| No error on Spine's rule checks, after an architect confirms them | 100% of plans shown |
| A valid plan found when one exists | At least 90%, and at least 10 points above today's designer |
| Impossible brief correctly refused, with a reason | At least 95% |
| PlanGrader objective mean, Indian thresholds | At least 0.3 of 5 above today's designer; 95% interval above zero |
| Blind choice by 3 or more architects, same brief | New plan preferred in at least 60%; 95% interval above 50% |
| Edits before acceptance | At least 25% fewer |
| Time on the 8 GB M1 | Under 60 s for the first plan |

- Always include three rivals: today's fixed layouts, today's learned layouts, and ResPlan retrieval. Add a frontier model as the ceiling if the owner agrees to send briefs out.
- 120 briefs can detect a clear win, not a small one. If 60% prefer the new plan, the 95% interval is roughly 51% to 69%.
- Record failures to produce a plan as losses. Otherwise a model can look good by refusing hard briefs.

**Suggested order of work**
1. Freeze the test and score today's designer.
2. Replace AntPlan statistics with ResPlan and score again.
3. Add bath suites, then L shapes, then north, Vastu, puja and wash.
4. Collect 300 permitted Indian plans and start opt-in edit logging.
5. Add retrieval, then the ranker.
6. Try the small language model only if the first five steps stop improving results.

### Gaps
- Today's designer has no baseline on such a test, so the improvement margins may need adjusting after step 1.
- Architects' ratings vary. Measure how often they agree before trusting the 60% mark.
