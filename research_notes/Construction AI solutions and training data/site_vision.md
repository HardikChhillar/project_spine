# AI for construction sites: progress photos, daily reports, material counting, damage and safety (compared with Spine)

Checked 24 December 2026. **How to read the evidence tags:**
- **[opened]** = I read the page, licence file, API record, PDF or code itself.
- **[snippet]** = only a search-engine summary was seen; check before relying on it.
- **[vendor claim]** = said by the seller, no independent test found.
- "Commercial: yes/no" is my plain reading of the licence, not legal advice.
- No dataset was downloaded, so image quality and labels were **not** inspected.

## 1. What does Spine do today, and which commercial products lead?

### Takeaway
The leaders (OpenSpace, Buildots, Doxel, DroneDeploy, Track3D) sell automatic walkthrough mapping and progress measurement, which Spine does not have. They are quote-only, mostly aimed at larger jobs, and I found no independent accuracy test for any of them. Spine's real advantages are local storage, human confirmation, and a link from photo to BOQ, order, store and vendor letter. Its vision itself is weak and unmeasured: zero-shot, never fine-tuned, and it cannot read Hindi or Marathi.

### Cited Findings

**Spine today (read from code, [opened])**

| Job | What it really does | Where |
|---|---|---|
| Photo to work stage | CLIP ViT-B/16 (83 MB quantised ONNX, CPU) looks at **one 224x224 centre crop** and compares it with stored phrases. The score is mixed with schedule state and any floor name read in the photo; up to 4 suggestions. Own note: "Tried on 38 open photos: usually right among its first three guesses, often wrong on its first" | `backend/engines/kaya/eyes.py` (`_scores`, `recognise`, module note); `backend/modules/site.py` (`suggest`) |
| Counting on delivery | **Not AI.** Person draws a box round one item; normalised cross-correlation at 5 sizes finds look-alikes. No rotation. Person must give rows deep | `backend/engines/kaya/count.py` |
| Damage hint | CLIP "good" versus "bad" phrases on the whole photo plus 9 parts. Not a crack detector; no size or severity | `backend/engines/kaya/eyes.py` (`damage`) |
| Challan reading | Apple Vision text boxes, then English rules (qty, rate, challan no., vehicle number, P.O.) and fuzzy match to order lines | `backend/engines/kaya/look.swift`, `slip.py` |
| Delivery check | Fails closed. Compares slip, counted, damaged and ordered with 2% tolerance; then drafts a vendor alert | `backend/engines/kaya/check.py`; `backend/modules/site.py` |
| Daily report | Person enters quantities; submit adds them to BOQ progress, "take back" reverses; PDF output | `backend/modules/site.py` (`submit_report`, `take_back`, `report_pdf`) |
| Schedule link | Tasks per stage per floor, critical path, forecast from entered progress. Progress is typed, not seen | `backend/modules/schedule.py` |
| Colab | Zero-shot Grounding DINO base; 10 material and 8 fault words; thresholds 0.35/0.30; video every 2 s; up to 60 photos. Findings need yes/no; a confirmed fault becomes a snag; counts never change stock | `tools/make_notebook.py`, `backend/modules/colab.py`, `colab/COLAB_GUIDE.md` |
| Privacy | Strips EXIF, blurs detected faces, original not kept; phone link is local, photo-only, but **not encrypted** | `eyes.py` (`open_photo`, `hide_faces`), `site.py` (`add_photo`), `backend/modules/phone.py`, `README.md` |
| Site safety/PPE | None found in the files read. It counts people in a photo. "Safety & Carbon" is an earthquake screening rating, not worker safety | `site.py` (`people`), `README.md` |

**Three gaps found while reading the code [opened / tested]**
- **No Devanagari.** I asked Apple Vision on this Mac (macOS 15-series, Darwin 24.6) for its languages. Accurate mode lists 18 (English, French, Chinese, Arabic, Thai and so on) and **no Hindi or Marathi**; the default is `en_US`. `look.swift` does not set a language, so it runs English. Test: a 6-line Swift call to `supportedRecognitionLanguages()`, run outside the app. The API is documented by [Apple](https://developer.apple.com/documentation/vision/recognizetextrequest/supportedrecognitionlanguages.md).
- **Face blur can silently not happen.** If the Swift helper cannot be built or run, `look()` returns `None`, the face list is empty and the photo is still saved (with `looked: false`). Delivery slip photos are never face-blurred, by design (`site.py`, `add_photo`).
- **Colab photos leave unblurred.** The notebook uploads originals to Google; blurring happens only on import. The notebook says so and asks users to leave out photos with people (`tools/make_notebook.py`).

**Commercial products**

| Product | What it offers | Price evidence | Accuracy or value evidence | Hardware and limits |
|---|---|---|---|---|
| **OpenSpace** (bought Disperse, Oct 2025) | Walk capture pinned to plans, BIM coordination, issues; progress tracking is an add-on | By annual construction volume, "not per user or per project"; no figure shown — [OpenSpace pricing](https://www.openspace.ai/pricing) [opened] | Disperse combines imagery with **expert human verification** [snippet] — [Construction Dive](https://www.constructiondive.com/news/openspace-acquires-disperse-contech-merger/804410/), [OpenSpace](https://www.openspace.ai/?p=5158). No independent accuracy test found | Smartphones, 360 cameras or drones |
| **Buildots** | Progress against BIM and schedule | Quote; by floor area and complexity [snippet] — [ForConstructionPros](https://www.forconstructionpros.com/home/article/22908237/buildots-extends-progress-tracking-tool-for-its-construction-photogrammetry-solution) | "50% fewer delays" is a [vendor claim] — [Buildots](https://buildots.com/product/). One contractor needed 3 to 4 months to set up the BIM link [snippet] — [ENR](https://www.enr.com/articles/52262-build-group-sees-results-with-site-intelligence-app-buildots) | Says you need BIM and a schedule — [Buildots](https://pages.buildots.com/data-centers-construction) [snippet]. Most small Indian sites have no BIM (my inference) |
| **DroneDeploy** (includes StructionSite) | Drone maps plus ground 360 walks | Ground plans quote-only. Published low tiers conflict: $329/user/year ([Capterra](https://www.capterra.com/p/197016/DroneDeploy/pricing/)) versus $4,188/year ([DroneBundle](https://dronebundle.com/blog/dronedeploy-pricing)) [snippets] | None independent found | Drone and/or 360 camera |
| **Hexagon Multivista** | 360 photos compared with 3D model and schedule | Not found | Report "typically 48 – 72 hours" after photos are posted; no accuracy figure [snippet] — [Multivista](https://multivistaservices.hexagon.com/?p=2072) | Needs a 3D model; drone/SLR photos not supported |
| **Track3D** (large Hyderabad team) | Merges 360, drone and scans; progress and deviation tracking | Not published | $4.3M seed, Sept 2024 — [Entrepreneur India](https://india.entrepreneur.com/news-and-trends/track3d-raises-usd-43-mn-funding-led-by-endiya-partners-to/479708). No accuracy data [snippet] | Reality-capture hardware |
| **Contineu** (Bengaluru) | Magnet-mounted 360 cameras; AI quality checks | Not found | [vendor claim], [snippet] — [YourStory](https://yourstory.com/2025/09/contineu-ai-startup-construction-quality-checks-india) | 360 camera |
| **viAct** | Live CCTV safety: PPE, danger zones; 200+ modules | Not published | A contractor reported 41.7% fewer PPE violations and 46.3% less danger-zone entry; co-published by vendor and customer, **false alarms not given** [snippet] — [Robotics247](https://www.robotics247.com/article/alliad-cuts-ppe-deviations-by-42-with-viact-ai-powered-ppe-detection), [TechNode](https://technode.global/2026/09/28/viact-alliad-ai-video-safety-cote-divoire/) | Fixed cameras |
| **Powerplay** (Bengaluru) | Indian daily report, attendance, material, tasks; five AI agents launched March 2026 for estimating, buying, finance, project management | Rs 71,999 (Pro) and Rs 1,19,999 (Pro+) [snippet] — [Capterra](https://www.capterra.com/p/268357/Powerplay/pricing/); own page says Rs 74,999/year — [Powerplay](https://www.getpowerplay.in/compare/buildertrend-vs-coconstruct/) | "20,000 engineers daily" [vendor claim]; no photo AI found — [NBM&CW](https://www.nbmcw.com/news/powerplay-launches-indias-first-ai-workforce-for-construction.html) | Any phone. **Closest direct rival for small Indian sites** |
| **CountThings** | Counts rods, pipes and more from a photo; runs on the device | 7-day free licence, 24-hour licences, then volume quotes [snippet] — [CountThings Q&A](https://countthings.com/qa) | Vendor tunes a template to your photos; "100%" wording is a [vendor claim] — [CountThings](https://countthings.com/) | Phone. **Closest rival for counting** |

- **Not researched well enough to compare:** Doxel, Cupix, Oculo. The combined search returned nothing usable on their price or accuracy.

**Smart glasses (Ray-Ban Meta)**
- Gen 2 went on sale in India on 2 December 2025 from Rs 39,900 [snippet] — [Croma](https://www.croma.com/unboxed/ray-ban-meta-gen-2-launched-india-price-specifications), [Meta](https://about.fb.com/news/2025/12/ray-ban-meta-gen-2-launch-in-india/).
- Developer access has left preview: Device Access Toolkit 1.0 is a "stable, supported release", rolling out from 30 September 2026. Submissions are open to verified developers — [Meta FAQ](https://developers.meta.com/wearables/faq/) [opened].
- Full access is only for people in "AI glasses supported countries"; anyone can download the SDK — [Meta FAQ](https://developers.meta.com/wearables/faq/) [opened]. One report says 17 markets but does not mention India — [Streamline](https://streamlinefeed.co.ke/news/meta-stabilises-glasses-sdk-kenya-access-limits) [opened]. **India's developer status is not confirmed.**
- It needs an iOS or Android app (iOS 17.2+, Android 10+). From 9 December 2026 developer mode needs business or identity verification — [Meta docs](https://wearables.developer.meta.com/docs/develop/dat) [opened]. Web apps cannot use the camera — [Meta docs](https://wearables.developer.meta.com/llms.txt?full=true) [opened].

### Inferences
- **Who wins at what (honest view).** Capture mapping and progress: OpenSpace/Buildots/Track3D, clearly. Live safety: viAct type systems. Rod/pipe counting: CountThings or a fine-tuned detector. Indian daily workflow, multi-user and mobile: Powerplay. Spine: privacy, offline work, no fee, and one chain from photo to order, stock, bill and vendor letter.
- Small Indian sites usually lack BIM, a fixed camera network and a budget owner for a quote-based product. "Phone photos plus floor and room tag" fits better than copying the 360/BIM route.
- Glasses are a poor first step: Spine's phone page is a web page, so glasses would need a new native app. Today, a user could record on glasses, sync to the phone, and send the files through the existing flow with no developer kit.
- Even a market leader kept people in the checking loop. Spine's "a person confirms every number" is normal practice, not a weakness.

### Gaps
- No independent accuracy study of any vendor was found. All vendor numbers above should be labelled as claims.
- Capterra and YourStory refused direct reading (403), so those rows rest on search summaries.

## 2. Which open models and research lead, and may we use them?

### Takeaway
Fine-tuning on the real objects beats zero-shot by a wide margin in construction studies. For Spine the best licence-clean pair is **RF-DETR Nano or Small (Apache 2.0)** for fixed classes and an exemplar counter or **SAM 3** as the labelling helper on Colab. Avoid Ultralytics YOLO (AGPL-3.0) unless Spine is open-sourced or a paid licence is bought.

### Cited Findings

**Zero-shot versus trained**
- Building-services parts on site: fine-tuned YOLO11 Nano F1 **0.89**; zero-shot Grounding DINO **0.032**, Grounded SAM2 0.018, DETIC 0.014. Data: 8,885 images, 14,064 objects, 10 classes — [arXiv 2501.09267](https://arxiv.org/html/2501.09267v1) [opened].
- Scaffold parts and hand tools: zero-shot YOLO-World 20.4% mAP; a no-training method using a few example images reached **59.5%**. The test set was small (200 originals, augmented to 1,000) — [Zhang et al. 2025](https://publications.aston.ac.uk/id/eprint/48331/1/Computer_aided_Civil_Eng_-_2025_-_Zhang_-_Training_free_few_shot_construction_tool_and_material_detection_using_pre_trained.pdf) [opened].
- Grounding DINO on ConstructionSite 10k: excavator IoU 42.8%, but **rebar only 2.6%** once misses and false finds are counted — [arXiv 2508.11011](https://arxiv.org/html/2508.11011v1) [opened]. This is the same model family Spine's notebook uses, and "steel rebar" is on its list.

**Material counting**
- **MACO benchmark** (seven materials, site photos): best mAP50 91.6%. One model per material beat one model for all — [Zenodo 17165968](https://zenodo.org/records/17165968) [opened].
- **MaskID** (cut ends of dense rebar): precision 0.993, recall 0.994, F1 0.994 on 200 smartphone photos, from only 250 training photos (over 50,000 labelled bars). Bars fully hidden cannot be counted — [PLoS ONE 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879489/) [opened].
- **SAM 3**: mean count error 0.12 and 93.8% exact on CountBench (everyday photos, not site stacks) — [SAM 3 paper](https://arxiv.org/html/2511.16719v2) [opened].
- Stacks with hidden items are an open problem; recent work estimates stack shape from several views [snippet] — [arXiv 2603.15470](https://arxiv.org/abs/2603.15470).
- I found **no** solid published result for cement bags, AAC blocks or loose brick stacks.

**Damage**
- ConRebSeg (exposed rebar and more): best baseline mIoU about 0.59 [snippet] — [arXiv 2407.09372](https://arxiv.org/html/2407.09372v2). Site defect segmentation is still hard even when trained.

**Safety**
- CHV benchmark: YOLOv5x 86.55% mAP [snippet] — [workzonesafety.org](https://workzonesafety.org/publication/fast-personal-protective-equipment-detection-for-real-construction-sites-using-deep-learning-approaches/).
- General vision-language models raise far too many alarms. GPT zero-shot found 76% of PPE violations with only **20% precision**; harness rule 86% recall at **2.7% precision**. Humans had 96% precision on PPE — [arXiv 2508.11011](https://arxiv.org/html/2508.11011v1) [opened].
- Published PPE scores may be inflated because near-identical frames sit in both training and test. A registered 2026 study is testing this and also how accuracy recovers with 0, 25, 50, 100, 200 and 500 local images; **no results yet** — [Zenodo 25497117](https://zenodo.org/records/25497117) [opened].

**Progress and activity**
- GPT-4o reached F1 0.756 on worker actions; authors say adaptation is needed for reliable use [snippet] — [arXiv 2601.10835](https://arxiv.org/abs/2601.10835v1).
- No benchmark found for "which building stage is this photo", and none for Indian finishing stages.
- Photo-to-BIM: parts still under construction are hard to detect, and hidden parts and reconstruction errors limit accuracy [snippet] — [TUM](https://mediatum.ub.tum.de/doc/1546027/1546027.pdf), [TUM](https://mediatum.ub.tum.de/doc/1448949/1448949.pdf).

**Model licences**

| Model | Licence | Fit |
|---|---|---|
| **RF-DETR Nano/Small/Medium/Large** | **Apache 2.0**. Atto, Femto, Pico, XL and 2XL are **not** (PML 1.0) — [repo](https://github.com/roboflow/rf-detr) [opened] | First choice. Nano 30.5M params, 2.3 ms on a T4 |
| D-FINE, RT-DETR, YOLOX | Apache 2.0 — [D-FINE](https://github.com/Peterande/D-FINE), [RT-DETR](https://github.com/lyuwenyu/RT-DETR), [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) [API] | Good backups |
| **Ultralytics YOLO** | **AGPL-3.0** — [repo](https://github.com/ultralytics/ultralytics) [API] | Avoid in a closed product without a paid licence |
| YOLO-World | **GPL-3.0** — [repo](https://github.com/AILab-CVC/YOLO-World) [API] | Avoid in a closed product |
| Grounding DINO base | Apache 2.0, 233M params — [model](https://huggingface.co/IDEA-Research/grounding-dino-base) [API] | Baseline and helper on Colab |
| OWLv2 base | Apache 2.0 — [model](https://huggingface.co/google/owlv2-base-patch16-ensemble) [API] | Can search by example image |
| **SAM 3** | Custom SAM License: royalty-free, derivatives allowed, no non-commercial limit seen; licence must travel with it; military and some other uses banned — [licence](https://raw.githubusercontent.com/facebookresearch/sam3/main/LICENSE) [opened, first part] | About 860M params, gated. Colab labelling helper, not for the Mac |
| CountGD, GeCo | MIT — [CountGD](https://github.com/niki-amini-naieni/CountGD), [GeCo](https://github.com/jerpelhan/GeCo) [API, code only] | Example-based counting; check weights and training-data terms |
| SigLIP 2 base, DINOv2 small | Apache 2.0 — [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224), [DINOv2](https://huggingface.co/facebook/dinov2-small) [API] | Small stage classifier on top; DINOv2-small is only 22M params |
| PaddleOCR Devanagari PP-OCRv5 mobile; PaddleOCR-VL | Apache 2.0 — [model](https://huggingface.co/PaddlePaddle/devanagari_PP-OCRv5_mobile_rec), [VL](https://huggingface.co/PaddlePaddle/PaddleOCR-VL) [API] | Devanagari reader; vendor test 84.96% [snippet] — [docs](https://www.paddleocr.ai/latest/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html). Handwriting not proven |

### Inferences
- Replace or back up `count.py` for rebar and pipe ends first: strong data and near-solved published results exist. Do not promise the same for bags and blocks.
- Do not add automatic PPE alerts from a general vision-language model; it would mostly cry wolf.
- A stage classifier should be a small trained layer on frozen DINOv2 or SigLIP features, plus several crops instead of one centre crop. It is cheap to train and test.

### Gaps
- Model code licences do not always cover weights or the data behind them. Check each weight file before shipping.
- No speed was measured on the M1.

## 3. Which datasets exist, and may we train on them commercially?

### Takeaway
The best clean find is **MACO** (4,426 site photos, 563,595 objects, CC BY 4.0), with **ConViD** (phone photos of concrete defects from **Pune**, CC BY 4.0) the best Indian fit. The famous ones, MOCS, ACID, CODEBRIM, dacl10k and ConstructionSite 10k, are **non-commercial**. SODA, CHV and ROI-1555 show **no clear licence**, so treat them as not usable until the authors agree in writing.

### Cited Findings

**A. Use first (licence allows commercial training, credit required)**

| Dataset | Size and labels | Region | Licence | Use for Spine |
|---|---|---|---|---|
| **MACO** | 4,426 images, 563,595 objects; boxes, rotated boxes, masks. Wood, rebar, square steel tube, steel pipe, wheel buckle, angle steel, I-beam. About 27 GB; rebar zip 4.83 GB, pipe 1.06, square tube 0.73 | Construction sites; country not stated | CC BY 4.0 — [Zenodo](https://zenodo.org/records/17165968) [opened] | **Counting. No bricks, bags or blocks** |
| **ConViD** | Concrete spalling, honeycombing, voids, cracks. Image count not stated in the text read | **Pune, India**; ordinary phones | CC BY 4.0, v4, Sept 2026 — [Mendeley](https://data.mendeley.com/datasets/fx3rthfjhy/4) [opened] | **Fault classes on Indian sites** |
| Concrete damage, multi-feature backgrounds | 2,750 images at 416x416; XML boxes: crack, spalling, surface wear | IIT Patna [snippet] | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/9t3y6hhddk/1) [opened] | Fault boxes |
| Fresh concrete surface cracks | 659 field images (461/132/66); masks and instances | Not stated | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/r8zrzk5w8j) [opened] | Early-age slab cracks |
| Wall cracks | 526 phone photos, homes and shops | Not stated | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/hxrry6krs7) [opened] | Wall cracks; labels unclear |
| SDNET2018 | 56,000+ patches, crack/no crack; decks, walls, pavements; cracks 0.06 to 25 mm | USA | CC BY 4.0 [snippet] — [USU](https://digitalcommons.usu.edu/all_datasets/48) | Crack pre-training; not site-like |
| METU concrete cracks | 40,000 patches (227x227) from only 458 photos; 20,000 per class | Turkey | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/5y9wdsg2zt/2) [opened] | Easy data; do not use as proof of quality |
| ConRebSeg | 14,805 images; masks: exposed rebar, person, car, truck | Self-collected part from DTU, Denmark | Self-collected part CC BY 4.0, 22.7 GB, faces blurred — [DTU](https://doi.org/10.11583/dtu.26213762) [opened]. **Other parts may carry their own terms** | Exposed rebar |
| Rebar counting (drone) | 728 images at 1500x900; boxes; 3.9 GB | South Korea, 5 sites | CC BY 4.0 in [DataCite](https://api.datacite.org/dois/10.6084/m9.figshare.23633703) and the [survey](https://arxiv.org/html/2508.11482v2); licence field blank in figshare's API. Confirm on [figshare](https://doi.org/10.6084/m9.figshare.23633703) | Column bars from above, not delivery bundles |
| SARD | 748 clips, 11 activities; plus 67,098 labelled frames; 43 GB | Not stated | CC BY 4.0, Apr 2026 — [Zenodo](https://zenodo.org/records/19926448) [opened]. Some clips are given only as source links | Activity; too big for now |
| Material conditions | 208 images: block wall 24, chiselled concrete 49, concrete 18, gypsum 26, mesh 25, first plaster coat 37, second coat 29 | UAE | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/zv66h54b8j/1) [opened] | **Plaster and block stages**; tiny but close to need |
| Construction waste | 1,630 images; brick, concrete, plastic, steel, timber | Lab conveyor | CC BY 4.0 — [Zenodo](https://zenodo.org/records/17447590) [opened]. Its YOLO weights are Ultralytics-based | Low |

**B. Allowed by label, but check origin first**

| Dataset | Size | Licence | Concern |
|---|---|---|---|
| SHWD helmets | 7,581 images | MIT — [repo](https://github.com/njvisionpower/Safety-Helmet-Wearing-Dataset) [API] | Origin and rights of the photos not checked |
| CHVG PPE | 1,699 images, 8 classes incl. vest, glasses, bare head | CC BY 4.0 — [survey](https://arxiv.org/html/2508.11482v2) | Confirm at source |
| Hardhat-Wearing; Scaffolding | 7,064; 3,040 | CC0 — [survey](https://arxiv.org/html/2508.11482v2) | Confirm at source |
| Object Detection at Construction Sites | 87,766 | CC BY 4.0 — [survey](https://arxiv.org/html/2508.11482v2) | Large; not opened |
| SMART (construction stages) | 13,000 | MIT — [survey](https://arxiv.org/html/2508.11482v2) | **Worth finding: only stage set seen.** Source page not located |
| MINC-2500 materials | 57,500; 362x362 patches | CC BY 4.0 per [survey](https://arxiv.org/html/2508.11482v2) | Surface materials, not site stacks |
| VL-Con | 4,073 image-text pairs | Apache-2.0 per [survey](https://arxiv.org/html/2508.11482v2) | Not opened |
| Merged PPE sets on Hugging Face | 15,500 images, 60,991 objects | MIT — [card](https://huggingface.co/datasets/min0619/ppe-dataset) [opened] | A re-uploader may not own the rights |
| Mendeley PPE set | 2,286 | CC BY 4.0 — [Mendeley](https://data.mendeley.com/datasets/zkzghjvpn2) [opened] | Says it was collected from GitHub, Kaggle and Roboflow; rights unclear |
| Person detection on sites | 6.96 GB | **CC BY-SA 4.0** — [Zenodo](https://zenodo.org/records/14884208), [repo](https://github.com/aidresden/person_detection_construction_sites) [opened] | Share-alike duty; get advice |
| Roboflow cement bags and bricks | e.g. [bag video, 25/50 kg classes](https://universe.roboflow.com/balamurugans/cement_bag_video), [bag count](https://universe.roboflow.com/bagcounting/cement_bag_count) (845 "bag" images, licence not seen), [brick counting](https://universe.roboflow.com/annotateideathon/bricks-counting) (286, licence not seen) | Several say CC BY 4.0 [snippets] | Site refused direct reading. Check licence, duplicates and photo origin one by one |

**C. Do not train a commercial Spine on these**

| Dataset | Size | Why |
|---|---|---|
| ConstructionSite 10k | 10,013 (7,009/3,004) | CC BY-NC 4.0, gated; pictures come from MOCS — [Hugging Face](https://huggingface.co/datasets/LouisChen15/ConstructionSite) [opened] |
| MOCS | 41,668 images, 174 sites, 13 classes | Non-commercial research only, by request [snippet] — [form](https://www.wjx.cn/vm/wWGwSOc.aspx), [survey](https://arxiv.org/html/2508.11482v2) |
| ACID, CIS, AIDCON | 10,000; 50,000; 2,155 | CC BY-NC 4.0, by request — [survey](https://arxiv.org/html/2508.11482v2) |
| **CODEBRIM** | About 8 to 12 GB per version | Its terms forbid using trained models "to procure a commercial gain" — [licence](https://zenodo.org/records/2620293/files/license.md) [opened] |
| **SegCODEBRIM; Building Surface Defects (200 images)** | 0.92 GB; 0.25 GB | Labelled MIT / CC BY 4.0, but both contain or draw on CODEBRIM images, so the friendly label may not hold — [Seg](https://zenodo.org/records/10071534), [Building](https://zenodo.org/records/18280707) [opened] |
| dacl10k bridges | About 10,000; 19 classes | CC BY-NC 4.0 — [toolkit](https://github.com/phiyodr/dacl10k-toolkit) [opened] |
| SORD synthetic rebar | 25,000+ | CC BY-NC 4.0 — [card](https://huggingface.co/datasets/bugwei/synthetic_on-site_rebar_data) [opened] |
| SH17 PPE | 8,099 | CC BY-NC-SA 4.0 [snippet] — [repo](https://github.com/ahmadmughees/SH17dataset) |

**D. No licence found: ask the authors, do not use yet**
- **SODA**: 19,846 images, 286,201 objects, 15 classes covering workers, materials, machines and layout; Pascal VOC format — [paper](https://arxiv.org/abs/2202.09554). Survey lists the licence as N/A — [survey](https://arxiv.org/html/2508.11482v2). It covers materials, so an email is worthwhile.
- **CHV**: 1,330 images. "Free to use" wording seen, but no licence file by API — [repo](https://github.com/ZijianWang-ZW/PPE_detection).
- **ROI-1555**: 1,555 rebar photos with masks; asks for citation only — [card](https://huggingface.co/datasets/tsrobcvai/ROI-1555_Rebar_Detection_and_Instance_Segmentation_Dataset) [opened].
- **DataFountain rebar**: 250 training photos; competition data, licence not stated — [MaskID paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879489/) [opened].
- **CrackForest**: not checked in this run.

**The field overall**
- A review of 51 open construction image datasets found 25% with no formal licence and 12% CC BY-NC — [arXiv 2508.11482](https://arxiv.org/html/2508.11482v2) [opened].

### Inferences
- First download, once disk space exists: MACO's square tube or steel pipe zip (about 1 GB) **directly into Colab**, never to the Mac (1.8 GB free). Full MACO rebar is 4.83 GB and also suits Colab only.
- Suggested mix: MACO for counting, ConViD plus the Patna and fresh-concrete sets for faults, own Indian photos for everything else.
- Keep a manifest per image (source, licence, credit line, date). CC BY needs credit in the app.
- Non-commercial sets may still be useful as an *outside research test*, but get advice before using them even to choose a commercial model.

### Gaps
- Exact image counts for ConViD, SMART's source, and the origin rights of all PPE sets.
- Survey rows were not each checked at source; the survey's search ended 1 December 2024.

## 4. What is missing for Indian sites, and how can we make it legally?

### Takeaway
I found no licence-clean public set for AAC blocks, Indian cement bag brands, sariya bundles as delivered, Hindi/Marathi challans, or stage-of-work photos of Indian flats. Spine must collect its own, starting now with consent and face blur. The main duties of India's data protection rules start in mid-May 2027.

### Cited Findings

**Searches that came back empty**
- Hugging Face returned no dataset for "cement bag", "indian construction" or a delivery challan (API search, 24 Dec 2026) — [Hugging Face datasets API](https://huggingface.co/api/datasets?search=cement+bag).
- Handwriting: DohaScript has Hindi from 531 writers, but they copy the same six couplets, not business papers [snippet] — [arXiv 2602.18089](https://arxiv.org/abs/2602.18089v1). A small test on about 60 handwritten Marathi legal papers exists — [arXiv 2512.18004](https://arxiv.org/pdf/2512.18004v1) [snippet].

**DPDP dates and rules**
- Rules were notified on 14 November 2025 with an 18-month phase-in — [PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf) [opened].
- Rule 1: rules 1, 2, 17 to 21 at once; rule 4 (consent managers) after one year; **rules 3, 5 to 16, 22, 23 after eighteen months** — [DPDP Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) [opened]. That is about **13 or 14 May 2027**; sources differ by a day — [Mondaq](https://www.mondaq.com/india/privacy-protection/1708314/update-indias-digital-personal-data-protection-framework-comes-into-effect), [Delhi IT Dept](https://it.delhi.gov.in/sites/default/files/IT/generic_multiple_files/annexure-i.pdf) [snippets]. I did not search for later amendments, so recheck the date.
- **Notice (rule 3):** stands on its own, plain language, lists each kind of personal data, the exact purpose, and how to withdraw "with the ease of doing so being comparable" to giving consent, use rights, and complain to the Board — [Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) [opened].
- **Breach:** tell affected people without delay — [PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf); detailed report within 72 hours of knowing — [Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) [opened].
- **Logs:** rule 8(3) asks for personal data, traffic data and processing logs to be kept at least one year — [Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) [opened]. How this fits with deletion on request needs a lawyer.
- **Penalties:** up to Rs 250 crore for weak security, Rs 200 crore for breach-notice failures, Rs 50 crore for others — [PIB](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf) [opened].
- **Employment:** section 7(i) allows processing "for the purposes of employment" without consent — [DPDP Act](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf) [opened]. Lawyers disagree on its reach; one says it is not a blanket pass for surveillance [snippet] — [Chambers](https://chambers.com/articles/can-employers-monitor-employee-devices-emails-and-communications-under-india-s-dpdp-act), [Bar and Bench](https://www.barandbench.com/view-point/navigating-legitimate-use-exemption-employee-data-digital-personal-data-protection-act-2023).
- **Research exemption** exists (section 17(2)(b), rule 16), if data is not used for a decision about that person and the Second Schedule standards are met — [Act](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf), [Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) [opened].
- Good example to copy: ConRebSeg blurred faces and says any visible person consented — [DTU](https://doi.org/10.11583/dtu.26213762) [opened].

**How many images do results need?**

| Evidence | Images | Result |
|---|---|---|
| Few-shot Grounding DINO, crop/weed | 0 / 4 / 8 / 16 / 24 | mAP 10.5 / 36.9 / 39.5 / 42.5 / 43.0; gains flatten after about 8 to 16 — [arXiv 2504.07252](https://arxiv.org/pdf/2504.07252) [opened]; farming, not sites |
| SAM 3, 10 examples per class, 100 mixed datasets | 0 / 10 | mAP 15.2 to 36.5 — [SAM 3](https://arxiv.org/html/2511.16719v2) [opened] |
| Dense rebar ends | 250 photos, 50,000+ bars | F1 0.994 — [MaskID](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879489/) [opened] |
| Building-services parts | 124 to 3,625 per class | F1 0.81 to 0.94 — [arXiv 2501.09267](https://arxiv.org/html/2501.09267v1) [opened] |
| Vendor rule of thumb | 1,500+ images and 10,000+ objects per class; 0 to 10% empty pictures | [Ultralytics](https://docs.ultralytics.com/yolov5/tutorials/tips_for_best_training_results) [snippet] |

### Inferences

**Collection plan (my proposal; targets are judgement, not published fact)**

| Set | Classes | First goal | How to capture |
|---|---|---|---|
| Delivery stacks | Cement bags, red bricks, fly ash bricks, AAC blocks, sariya bundle ends, pipe ends | 150 to 300 photos each, 5+ sites; true count written down | Front, side, and 45 degrees; near and far; on truck and on ground |
| Bag brands | Top local brands; intact, torn, wet or hardened | 50 per brand | Brand is better read as printed text first; train only if that fails |
| Stage of work | About 10 to 12: footing, column steel, shuttering, slab casting, block work, chasing, plaster, waterproofing, tiling, putty/paint, doors/windows, "none of these" | 100 to 200 each, 5+ sites | Same room, same corner, weekly |
| Faults | Honeycombing, crack, hollow/loose tile, dampness, exposed or rusted bar, broken block | 100 to 200 each, plus as many sound surfaces | Close and wide pair; scale card |
| Challans | Printed English, printed Hindi/Marathi, handwritten | 200 slips, 10+ suppliers | Flat and angled. Hide names, phones, GSTIN and signatures before any upload. Or write mock slips by hand with volunteers |

- Label with Grounding DINO or SAM 3 first, then correct by hand. Two people should label 10% to measure agreement.
- **Split by site and date, never by photo**, or scores will look falsely good.

**Privacy steps (plain checklist, have a lawyer confirm)**
1. Photograph material, not people. Clear the frame first.
2. Put up a site notice and get a signed or recorded consent in Hindi, Marathi and English. State "to train software" as its own purpose, separate from daily reporting.
3. Do not rely on the employment ground for model training: workers are often a subcontractor's, and training is not clearly "employment".
4. Blur faces **before** anything goes to Colab, and block saving if the face check did not run. Also mask number plates, ID cards and phone numbers.
5. Blurring lowers risk but may not make a person unidentifiable (clothes, place, time).
6. No photos of children. Keep a list linking each photo to its consent, so it can be removed; note that a trained model cannot easily forget it.
7. Get the site owner's written permission too: photos can reveal private homes and contract details.

### Gaps
- Whether blurred site photos are still "personal data", and whether commercial training fits the research exemption: no authority found.
- State labour rules on worker monitoring were not checked.

## 5. What is realistic on this hardware, and what would prove improvement?

### Takeaway
Train on Colab, run small models on the Mac. Start with one narrow win, counting rebar and pipe ends, and a frozen Indian test set **before** any training. If the new model does not beat today's Kaya and Grounding DINO on that set, do not ship it.

### Cited Findings
- Kaya already runs an 83 MB ONNX model on CPU with three threads (`backend/engines/kaya/eyes.py`; `README.md`) [opened].
- RF-DETR Nano is 30.5M params, about one-eighth of Grounding DINO base (233M) — [RF-DETR](https://github.com/roboflow/rf-detr) [opened], [Grounding DINO](https://huggingface.co/IDEA-Research/grounding-dino-base) [API]. On 100 varied datasets it reaches 57.7 AP after fine-tuning — [RF-DETR](https://github.com/roboflow/rf-detr) [opened].
- Free Colab gives no guarantee: limits change and are not published; up to about 12 hours is commonly quoted [snippet] — [Colab FAQ](https://research.google.com/colaboratory/faq.html).
- MACO found one model per material better than one for all — [Zenodo](https://zenodo.org/records/17165968) [opened].
- Hidden bars cannot be counted from one photo — [MaskID](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879489/) [opened].

### Inferences

**Where each job should run**

| Job | M1, 8 GB | Colab T4 |
|---|---|---|
| Stage classifier on frozen features | Run and even train | Not needed |
| RF-DETR Nano/Small | Run through ONNX, one photo at a time (speed to be measured) | Fine-tune, saving checkpoints often |
| Devanagari OCR mobile | Run | Fine-tune later |
| Grounding DINO, SAM 3 | Avoid; too heavy beside the app and local AI | Labelling helper |
| 360 walk to BIM, live CCTV | Not realistic | Not realistic on the free tier |

- The 8 GB is shared with the app and a local language model. Load one vision model, use it, release it.

**Frozen test set (build first)**
- Photos from at least 3 to 5 sites that never appear in training; ordinary phones; good and bad light. Lock the file list with hashes.
- Run today's Kaya, the current notebook and the new model on the same photos. Report each class, each site, and the worst cases.
- 100 photos per main task is a workable start. Be honest about certainty: 90 right out of 100 means a true rate of roughly 83% to 95% (95% Wilson interval, my calculation); 180 out of 200 means 85% to 93%.

**Suggested pass marks (my proposal, to be agreed before training)**

| Task | Test set | Pass mark | Stop sign |
|---|---|---|---|
| Rebar/pipe **visible** ends | 100 photos, 3+ sites | Mean count error 2% or less; 80%+ of photos within 2%; beats `count.py` on 7 of 10 photos or more | Any site with mean error over 5% |
| Bags, blocks, bricks (visible faces) | 100 each | Mean error 5% or less; hidden rows always typed by a person | Counting hidden items by guess |
| Stage of work | 200+, 10+ stages | Top-1 75%+, top-3 92%+, and at least 15 points above Kaya's top-1 on the same photos | "None of these" photos forced into a stage |
| Faults | 100 faulty + 100 sound per main fault | Recall 80%+ and false alarms on 10% or less of sound photos | Wording such as "safe" or "no defect" |
| PPE, only if wanted | 200 people, unseen sites | Recall of missing helmet 85%+ and precision 80%+ | Used for fines or worker ranking |
| Challan | 100 slips by language | Quantity and unit exact on 95%+ of printed; handwritten reported separately | Auto-fill without the person seeing the crop |

- Why 2% for rebar: it matches Spine's own delivery tolerance (`check.py`). Published F1 of 0.994 suggests it is reachable on clear end-on photos.
- Also measure **minutes saved per delivery** and how often people correct the number. A better score that saves no time is not a win.
- A missed fault costs more than a false alarm, so publish both. Keep "a person confirms every number" whatever the score.

**Best order of work (nothing to change yet)**
1. Freeze the Indian test set and measure today's tools. This gives the missing baseline.
2. Rebar and pipe counting: RF-DETR on MACO, then add own sariya photos.
3. Stage classifier: small layer on DINOv2 or SigLIP, own photos.
4. Faults: ConViD plus own sound and faulty walls.
5. Hindi/Marathi printed challans with the PaddleOCR Devanagari model; handwriting last.
6. PPE, glasses, 360 and BIM comparison: park until 1 to 4 pass.

### Gaps
- No M1 speed, memory or Colab training time was measured (the app was not run and nothing was downloaded).
- No published pass mark exists for these Indian tasks; the table is a starting proposal.
