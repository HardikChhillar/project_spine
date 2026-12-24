# Prove one job, then train extraction

**Verdict.** Spine is not yet proven better than the strongest rival in any of the six areas, because nobody has measured it on real Indian drawings, sites, bills or users. Its best chance is one narrow job: turn a drawing into measured quantities, a bill of quantities (BOQ, the priced list of work) and then a bill the client accepts. First make the screens honest: today an exact rupee total appears on the first screen with no draft label beside it, even when rates are placeholders. Then build locked test sets. Next, train a small **extraction model** (the part that reads drawings), because that job depends on it. Do **not** train a large design model now: the present designer is held back mainly by its search rules, and better rules cost no training. The best free base for design is ResPlan, with 17,000 South Asian home plans. No public set covers real Indian working drawings with columns, schedules and electrical symbols, so you must collect those with written permission. Before any sale, two things already inside Spine must be settled: layouts learned from non-commercial data, and a PDF library with a source-sharing licence. The working checklist is in [task/TODO.md](../task/TODO.md). No app change was made for this report.

*Date: 24 December 2026, updated the same day with a sixth view, UI and UX (how the screens look and how easy they are to use). This report was written by a Claude model, made by Anthropic. One of the top general models in the HouseBench result below is also Anthropic's. Legal points are information, not legal advice.*

**How to read the evidence**

| Mark | Meaning |
|---|---|
| No mark, with a link | The research notes record the page, paper or licence as read |
| **[code]** | Read in Spine's code or documents, or seen in the owner's screenshots. The app was not run for this report |
| **[claim]** | The seller's or author's own statement, with no independent test found |
| **[summary]** | Only a search summary was seen. Check it before relying on it |
| **[estimate]** | Our own number, target or judgement. No source published it |

## Six fights: rivals lead today, and Spine's edge is unproven

| Perspective | Strongest rival | Winner today | Spine's real advantage |
|---|---|---|---|
| 1. Design AI | Top general AI models | Rival, on layout quality | Editable plan that flows into a BOQ |
| 2. Drawing extraction | Togal.AI | Rival, on drawings without layers | Shows where each quantity came from |
| 3. BOQ, cost, buying | Onsite; OpenConstructionERP | Rival, on getting paid | Refuses to guess; second-person checks |
| 4. Site vision | OpenSpace, CountThings, Powerplay | Rival, in each separate task | Private, and linked to orders and stock |
| 5. Market, rules, risk | Powerplay; "one job" against "everything" | One narrow job | Indian rules, sources and an audit log |
| 6. UI and UX | Procore, Powerplay, Fieldwire | Rivals, on phones and teamwork | Careful checks inside each screen |

No rival was tried by hand. Each winner is the best reading of the evidence, not a side-by-side test.

### 1. Design AI: general models draw better homes, but Spine finishes the job

**The case for the rival.** HouseBench tested 32 models on 300 unseen homes. Three general AI models scored about **4.6 to 4.7 out of 5**. The best specialised floor plan model scored 4.10. Only 16% of the specialised models' plans connected the front door to every room, against 93% for general models ([HouseBench](https://arxiv.org/html/2612.01873)). The three were Gemini4-Argon, GPT6-Astra and Anthropic's Opus 5.5. Among products, Cadbull AI advertises Vastu, puja rooms and G+2 homes with stairs **[claim]** ([Cadbull AI](https://ai.cadbull.com/tools/floor-plan-generator)).

**The case for Spine.** Spine gives real walls, doors and sizes that a person can edit, check and send to DXF, IFC and the BOQ, all offline **[code]**. None of the research models reviewed offers that whole chain. HouseBench also found that doors placed by rules score better on movement through the home (2.17 of 5) than doors predicted by a network (1.20) ([HouseBench](https://arxiv.org/html/2612.01873)). Spine already places and checks by rules.

**Winner: the rival on layout quality; Spine's method for the build.** The best design is a mix. Something proposes the layout, and Spine's rules draw and check it.

**What would change this.** HouseBench follows Chinese homes, covers one level only and does not mention India. One of its authors also appears to have made a tested model. If Spine wins a blind choice by three architects on Indian briefs, the verdict flips.

### 2. Extraction: Togal has outside proof, and Spine has none

*Takeoff means measuring quantities from a drawing.*

**The case for the rival.** Togal has been tested by a university on one real building with 29 items. Counts matched exactly on 11 of 13 items ([ASC 2026](https://easychair.org/publications/paper/pkrRp)). Our arithmetic on its 15 area items gives a middle error of 3.5%. Kreo reads PDF, DWG, DXF and pictures, and lists AI rooms, walls, doors and windows ([Kreo](https://www.kreo.net/pricing)).

Spine finds **no walls, rooms or openings** when a PDF has no recognised layers **[code: `backend/engines/sheet_reader/read.py`]**. Layers are named groups of lines, such as "walls", kept inside some CAD files. Spine's accuracy test for this reader uses one small made-up room **[code: `tests/test_sheets.py`]**.

**The case for Spine.** The same Togal test found one door type 67% too high and skirting **79% too short** ([ASC 2026](https://easychair.org/publications/paper/pkrRp)). A good area score hid a large length error. Spine marks every line as read, worked out, assumed or allowance, and a person must accept it **[code]**. It applies deduction limits from IS 1200, the Indian measuring standard. No international product page we read states IS 1200 support. Togal costs US$299 per user a month, billed yearly ([Togal](https://www.togal.ai/pricing)).

**Winner: Togal or Kreo today, for drawings without layers.** On well-layered Indian drawings the winner is unknown.

**What would change this.** Spine wins if it meets the marks later in this report on 30 real Indian sheets, and beats a Kreo trial on the same few permitted sheets.

### 3. BOQ and money: Spine is careful before the build, rivals help you get paid

**The case for the rival.** Onsite sells the step Spine lacks. Its Business+ plan, Rs 15,000 per user a year for at least five users, includes client BOQ and running bills ([Onsite](https://onsiteteams.com/pricing/)). A running bill, or RA bill, asks for part payment as work is done. Spine's README lists it as **not built** **[code]**. OpenConstructionERP is free, runs on your own computer and claims BOQ, takeoff and progress claims **[claim]** ([GitHub](https://github.com/datadrivenconstruction/OpenConstructionERP)). So "local and private" is no longer unique.

**The case for Spine.** It fills prices into the client's own Excel file, but only on lines a person confirmed. It compares order, delivery and bill, and a second person approves **[code: `clientboq.py`, `bills.py`]**. Its rule-first matching also fits the research. In a Spanish test of 16,590 queries, word search with sizes and grades found the exact item **97.4%** of the time. One plain AI similarity method managed 13.4% ([bc3cat](https://ceur-ws.org/Vol-4301/Poster7.pdf)). The authors call this an upper limit, because the queries came from templates.

**Winner: Onsite for a contractor's cash flow.** Spine has a promising but untested position in drawing-to-BOQ work.

**What would change this.** Add a measurement book and a running bill, then get real clients to accept them. A measurement book is the numbered record of finished work. CPWD's 2023 contract asks for a computerised one (clause 6), interim bills on works above Rs 20 lakh (clause 7) and a 2.5% deduction held as security ([GCC 2023](https://iitk.ac.in/iwd/file/2026/18-Civil-D2-2026-27/GCC-2023.pdf)). Private contracts differ.

### 4. Site vision: each rival does one thing better

**The case for the rivals.** OpenSpace pins site walks to plans from phones, 360 cameras or drones ([OpenSpace](https://www.openspace.ai/pricing)). CountThings counts rods and pipes on a phone **[claim]** ([CountThings](https://countthings.com/)). Powerplay covers daily reports, attendance and material for Indian sites and lists nine Indian languages ([Powerplay](https://apps.apple.com/app/id1552606148)).

Spine's photo tool was never trained on site photos. Its own code note says it is "often wrong on its first" guess. Its counting is picture matching, not AI **[code: `backend/engines/kaya`]**. Its text reader, Apple Vision, listed no Hindi or Marathi when checked on this Mac.

**The case for Spine.** The big progress tools suit large jobs and are priced by quote. We found no independent accuracy test for any of them. Spine links a photo to the order, stock, BOQ and vendor letter, and a person confirms every number **[code]**. Its small-site design fits a phone and a trusted Wi-Fi network.

**Winner: the rivals.** The one race worth entering is counting **visible steel bar and pipe ends**. One study reached a 0.994 combined score on 200 phone photos after training on only 250 ([MaskID](https://pmc.ncbi.nlm.nih.gov/articles/PMC9879489/)). By contrast, the kind of untrained model Spine's Colab notebook uses scored **2.6%** on rebar in one test ([arXiv 2508.11011](https://arxiv.org/html/2508.11011v1)).

**What would change this.** Spine wins this task if its mean count error is 2% or less on 100 unseen photos and it saves time on each delivery.

### 5. Market, rules and risk: one job beats an everything app

**The case for the full platform.** Drawing, quantity, rate, order, delivery and bill form one chain. Each handover loses facts. Finished jobs could also give Spine matched drawings, BOQs and real costs.

**The case against.** Katerra raised more than US$2 billion and went bankrupt in 2021. Industry leaders said it "tried to boil the ocean" ([Construction Dive](https://www.constructiondive.com/news/what-does-katerras-demise-mean-for-the-contech-and-modular-industries/608037/)). Powerplay already offers a phone-based app for Indian sites. Spine has 13 sections, runs on one Mac, and shows no real customer in the files read **[code]**.

Rules also move. The 2025 earthquake code was withdrawn in March 2026 and the 2016 edition returned ([Drishti IAS](https://www.drishtiias.com/daily-updates/daily-news-analysis/rollback-of-seismic-code-of-2025)). One person cannot keep every state current.

**Winner: one narrow job.** The best-supported pain is payment. An older survey ranked slow claims and late payment for extras among the most critical money causes of delay **[summary]** ([JFMPC](https://emerald.com/insight/content/doi/10.1108/JFMPC-04-2018-0020/full/html)). This supports the need, not the demand. No source shows contractors paying for this exact tool.

**What would change this.** If fewer than 8 of 20 contractors can show a real payment loss in the past year, choose another job **[estimate]**. The next candidate is a pre-check of small-plot plans under UDCPR, Maharashtra's building rules.

### 6. UI and UX: Spine explains its work well, but few people can reach it

**The case for the rivals.** Each leading rival solves a problem Spine still has. Procore puts "My Open Items" on the project page, so people see what needs them ([Procore](https://support.procore.com/products/online/user-guide/project-level/home-project/tutorials/view-my-open-items-from-the-project-overview-in-the-projects-home-page)). Powerplay works on phones in ten languages, English included ([Powerplay](https://apps.apple.com/app/id1552606148)). Fieldwire says its phone apps work offline and send entries later **[claim, summary]** ([Fieldwire](https://help.fieldwire.com/hc/en-us/articles/202631944)).

Spine opens only on its own Mac. A phone can send photos, but cannot fill in a report or approve an order. The second person must sign in **on the same Mac** **[code: `run.py`, `backend/modules/phone.py`]**. The screens are in English only.

**The case for Spine.** It shows careful checks where many apps show only a form. The person who asks can never approve. The delivery check gives plain answers on item, quantity and condition. The bill check shows how much the order and accepted goods support. On good CAD drawings, Spine proves the scale from grid distances and sets it in one click a page **[code]**. Rivals are not perfect either: a review summary says Procore's many menus can overwhelm new users **[summary]** ([Capterra](https://capterra.com/p/56250/Procore/reviews/)).

| Part of the experience | Winner today [estimate] | What would change it |
|---|---|---|
| Finding work that waits for you | Procore | "Waiting for you" first, with a count in the menu |
| Approvals between people | Procore | Safe approval from a second device |
| Daily report on a phone | Powerplay | A simple phone form |
| Work without a network | Fieldwire | Entries kept on the phone until sent |
| Hindi and Marathi | Powerplay | Screens checked by native speakers |
| Measuring on screen | Togal or Kreo, low confidence | The same drawing timed in each |
| Setting scale on CAD drawings | Spine, narrowly | A side-by-side test |
| Changing a plan by chat or hand | Tie with Maket | Ten briefs tried in both |
| Checking deliveries and bills | Spine, low confidence | A hands-on trial of rivals |
| Privacy | Spine | Careless remote access |
| First-day ease | No clear winner | A user test |

**Winner overall: the rivals.** Reach, language and teamwork matter more on site than Spine's better checks. Spine's narrow wins come from documents, not trials.

**What would change this.** Spine wins back this area if a second person can approve from another device, a site worker can file a report by phone, and 8 of 10 test users understand that a draft total is not final **[estimate]**.

#### What misleads or slows people today

| Problem | What the person sees **[code]** | Fix |
|---|---|---|
| False precision | ₹ 16,44,06,046.99 with no warning beside it; 53 lines had placeholder rates in the screenshots | "About ₹ 16.4 crore. Draft: 53 rates not set. Without GST" |
| Missing work hidden | Early budget ₹50.0 crore, BOQ ₹16.4 crore, and no comment | Warn when the gap is large in **either** direction |
| Alarming safety grade | A large red D, "Severe earthquake damage expected", from a quick screening that ignores the earthquake zone in its score | "Earthquake screening: needs an engineer's check" |
| False comfort on time | A green 0, "nothing behind plan", with no start date | "Not known yet" |
| Approvals buried | The approval card sits far down the first page | Put it first, with other quotes and the guide price |
| Hidden messages | Errors appear dimmed behind an open form | Show them inside the form |
| No clear start | Budget, idea and drawing are not offered side by side | One "Start with" card |
| Slow entry | 25 workers need 25 taps | Let people type the number |

The first four are the most urgent. They can make an unfinished answer look final. Showing doubt costs little trust: five experiments with 5,780 people found only a small drop **[summary]** ([PNAS](https://pmc.ncbi.nlm.nih.gov/articles/PMC7149229)).

Some basics also need work. Many buttons are small for a thumb. A web accessibility guide asks for at least 24 by 24 pixels, and its stricter level asks for 44 by 44 ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html)). Moving streams cannot be paused, and field borders are faint **[code]**. No real phone or screen reader was tested.

#### The user test that decides success

Watch 10 people who did not help build Spine: 3 owners, 3 estimators and 4 site staff. Use a made-up project. Such a small group finds problems; it does not prove success rates. All marks are our targets **[estimate]**.

| Check | Pass mark |
|---|---|
| "Is this cost final?" | 8 of 10 say no |
| "What does the red D mean?" | 8 of 10 say to ask an engineer |
| Choosing how to start a project | 8 of 10 choose within 30 seconds |
| Entering 25 workers | 6 taps or fewer |
| Reading labels outdoors in the chosen theme | 5 of 5 |
| Site phone page | Buttons at least 48 pixels; text at least 14 pixels |
| Ten minutes without Wi-Fi | No entry lost |

Other small fixes belong in the same work: search in long lists, a "same as accepted" button on bills, and a proper box for reasons instead of a plain browser pop-up. Pictures beside Hindi and Marathi words will also help people who read little.

## Where the six views clash, and our ruling

**More AI training, or prove one job first?** Do both with the same drawings. Ten real BOQ jobs will show whether contractors care. With the author's permission, those drawings also become test or training sheets. The ruling is: test sets now, extraction training second, design model third. The market notes say to pause new design features, while the design notes list weeks of design work. We allow only two design jobs before the market test ends: score today's designer, and replace its restricted data.

**Best AI, or nothing leaves the Mac?** General AI leads on layouts, but using it breaks Spine's privacy promise. Keep Spine local by default. You may allow one test that sends only made-up briefs and plot sizes. That test shows how good the ceiling is. It does not commit you to the service.

**If general AI draws well, can it also measure?** No. The same kind of AI is weak at counting. The best model gave the exact door count on only **39%** of plans in one test ([AECV-Bench](https://arxiv.org/abs/2601.04819)). Let AI propose layouts, sort lines and flag doubts. Let Spine's fixed rules measure.

**Which model comes first: drawings, layouts or site photos?** Drawings. An extraction error flows straight into the BOQ and the bill. Steel counting has the cleanest public data, so it comes next when a site is ready to share photos.

**"Nothing leaves this Mac", or a second device?** Both promises can be kept if the wording changes. The honest promise is: "Your records stay on this Mac. Only people and devices you allow can open them, on your own network." Start with **one signed-in approval page** for a second device. Encrypt it, give each person their own access, and get a security review. No cloud is needed. Build this before the live jobs.

A site page for reports and deliveries comes after contractors return for a second month. Until then, send bills and extras as PDF and Excel over WhatsApp. The UI notes rank a better phone menu ahead of second-device access. We reverse that order, because a phone cannot open the full app today.

**Better screens, or prove one job first?** Do the small honesty fixes first. They protect the test itself: a contractor who trusts a draft total gives you a false result. Fix headline numbers, waiting approvals and hidden messages. Then watch 10 people use Spine. Do not redesign every page before contractors show they want the job.

**The sci-fi look, or a calm site tool?** Keep the sci-fi look. It gives Spine a character people remember. Keep the glow and movement on Mission Control, the 3D views and sign-in, with a pause button. On work screens, keep the shapes and lettering but remove the glow and movement. Offer a light "Site" theme with one tap, and use it first on phones.

The case for a light theme is only moderate. Most people read better in light mode, above all with small text, but one study found no clear difference in bright light ([NN/g](https://www.nngroup.com/articles/dark-mode/)). So let users test both themes outdoors before you settle it.

**How strict should accuracy be?** The notes set slightly different marks. One asks for 90% of BOQ lines within 5%. Another sets marks for each item. Use item marks to accept a model and the 90% mark to judge the real job. Both are our targets. One 2026 paper says a 10% difference is common even when one professional measures the same job twice ([Handoff](https://arxiv.org/abs/2608.15032)). So measure every test sheet twice.

**The revised order of work**

| Step | What | Why now |
|---|---|---|
| 1 | Choose the job, back up, draft permission forms | Protects the work and the data |
| 2 | Honest headline numbers; start contractor interviews | Stops false confidence; tests the need |
| 3 | Clear approvals and messages; watch 10 users | Shows where people get stuck |
| 4 | Test sheets, then rule fixes; replace restricted design data | Gives a baseline and clears a licence problem |
| 5 | Ten real BOQs, measurement book, running bill, second-device approval | Proves the whole job |
| 6 | Extraction model, after the training sheets are ready | Aims at a measured need |
| 7 | Site phone page, Hindi and Marathi, then the design model | Follows proven use |

## Design model: fix the search, then learn from ResPlan

### The exact problems

Spine's learned layouts come from 405 drawings in a set called AntPlan. Its labels are for **non-commercial use only** ([AntPlan](https://huggingface.co/datasets/OldDelorean/AntPlan)). Spine's own notice says to get permission or delete the file before a sale or paid work **[code: `data/planbook/NOTICE.md`]**. A switch already exists to turn these layouts off.

The starting layouts also cannot include an attached bathroom. The search treats a bath reached only through a bedroom as unreachable, then rejects the plan **[code: `backend/engines/planbook/make.py`]**. Each room is one rectangle, so L-shaped rooms are impossible. The brief has no north, road side or second floor **[code: `backend/modules/design.py`]**. More data alone will not fix these limits.

One correction to the notes: they say balcony, pooja room and stairs are recognised but not drawn. We checked the code. The chat **can try to add** an attached bath, balcony, pooja room, store or stairs after the first plan. It cannot plan the home around them from the start.

### The options, argued against each other

| Option | Best argument for | Best argument against | Ruling |
|---|---|---|---|
| Better search and rules | Fixes known causes; needs no graphics chip | Variety stays limited | **Winner. Do first** |
| Copy and adapt a similar ResPlan home | Picking by room count matched the count 97.6% of the time ([ResPlan v2](https://arxiv.org/pdf/2508.14006)) | May not fit narrow Indian plots | Do second |
| Small ranking model | Small; learns what architects prefer | Needs architect ratings | Do third |
| Small language model | Might read odd briefs better | One such model matched only 4.3% of room graphs exactly from 1,000 plans, and 33.1% from 25,000 ([HypergraphFormer](https://arxiv.org/abs/2605.18932)) | Experiment later |
| Large image or language model | Research prestige | One used 24 to 28 top graphics chips ([RLVR](https://arxiv.org/html/2605.14117)); most released models bar or leave unclear commercial use | Reject now |

KREMLAS is the best outside code to study. It needs no training, uses a similar search and supports optional L-shaped rooms and a two-storey house. Its stated licence is CC BY 4.0 ([KREMLAS](https://github.com/koenigrei/entwurfsforschung/tree/main/kremlas)).

### Data for the design model

*Licence words: **CC BY** allows commercial use with credit. **NC** means non-commercial. "Yes" means yes on the stated licence. It does not remove every risk.*

| Dataset | Size | Region | Labels | Licence | Commercial training? | Use for us |
|---|---|---|---|---|---|---|
| [ResPlan](https://github.com/m-agour/ResPlan) | 17,000 plans in metres | South Asia, countries not named | Rooms, walls, doors, windows, balcony, stairs, parking, room links | [CC BY 4.0](https://github.com/m-agour/ResPlan/blob/main/LICENSE) | **Yes**, but no rights claimed over the layouts | **Main base** |
| [Swiss Dwellings](https://zenodo.org/records/7788422) | 45,176 flats | Switzerland | Rooms, geometry, daylight, views | CC BY 4.0 | **Yes** | Structure, not Indian style |
| [Modified Swiss Dwellings, JSON](https://zenodo.org/records/17294451) | 4,572 floors | Switzerland | Rooms and links | CC BY 4.0 | **Yes** | Whole-floor layouts |
| [HouseBench briefs](https://huggingface.co/datasets/nixuygnay/HouseBench_Taskbooks) | 300 briefs | Mostly Chinese habits | Outline, entrance, rooms | CC BY 4.0 | Yes, but keep for tests | **Test only** |
| [ProcTHOR-10K](https://github.com/allenai/procthor-10k) | 10,000 made-up houses | None | 3D rooms, objects | Generator Apache 2.0; data terms not checked | **Unclear** | Low value |
| [Floorplan_Dataset](https://huggingface.co/datasets/umesh16071973/Floorplan_Dataset_22022024) | 6,492 rows, many repeats | Not confirmed; captions give plot size and facing | Captions | Marked MIT; origin unknown | **Unclear** | Do not use yet |
| [AntPlan](https://huggingface.co/datasets/OldDelorean/AntPlan) (now in Spine) | 505 plans, no scale | Not named | Boxes for rooms and items | CC BY-NC 4.0 | **No** | Remove before sale |
| RPLAN ([terms](https://docs.google.com/forms/d/e/1FAIpQLSfwteilXzURRKDI5QopWCyOGkeb_CFFbRwtQ0SOPhEg0KGSfw/viewform)) | 80,788 plans | Not recorded in our notes | Room pictures | Research only | **No** | None |
| [CubiCasa5K](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE) | 5,000 plans | Not recorded in our notes | 80+ object types | CC BY-NC 4.0 | **No** | None |
| [Tell2Design](https://github.com/LengSicong/Tell2Design) | Not checked | Not recorded in our notes | Text and plan pairs | Data CC BY-NC 4.0 | **No** | None |
| [LIFULL HOME'S](https://www.nii.ac.jp/dsc/idr/en/lifull/) | 5.31 million pictures | Japan | Plan pictures | Public or university research only | **No** | None |

ResPlan is the best choice, but it has limits. Its plans came from property listings whose names are withheld. It has no furniture and no multi-floor homes. It contains 1,170 near-copies, so use the split with those removed ([ResPlan v2](https://arxiv.org/pdf/2508.14006)). A lawyer should look at the hidden source before sale.

### What no public data covers, and how to make it

**No documented, reusable Indian home set was found** with Vastu, pooja rooms, wash areas, attached baths, plot direction or matched upper floors. Treat Vastu, setbacks and stairs as rules. Do not hope a model will learn them.

| Make this | How, legally | How many [estimate] | Machine |
|---|---|---|---|
| Indian home plans | The author's written permission for AI training and commercial use; ask for DXF; remove names and addresses | 300 to 500; lock 100 for tests | Mac |
| Synthetic plans | The improved search draws many, and an architect rates a sample; mark them synthetic | As needed; not proof of taste | Mac |
| Choices and edits | With opt-in, save the brief, options, choice and changes | Grow over time | Mac |
| Ranking model | Train on ResPlan and architect ratings | After ratings exist | Free Colab T4; run on Mac |

Google Colab is a rented online computer. A T4 is its common free graphics chip. Free Colab runs at most 12 hours and does not promise a chip ([Colab FAQ](https://research.google.com/colaboratory/faq.html)). Run a one-hour trial before trusting any training-time estimate.

### The design test that decides success

Lock **120 briefs** before changing the designer: 60 from permitted Indian plans, 30 hard cases and 30 from HouseBench. Compare the new designer with today's fixed layouts, today's learned layouts and simple ResPlan copying. All marks below are our targets **[estimate]**.

| Check | Pass mark |
|---|---|
| Correct room count and types | At least 98% |
| All rooms reachable; no overlaps or gaps | 100% of plans shown |
| Attached bath given when asked, with a common bath kept | At least 95% of possible briefs |
| Valid plan found when one exists | At least 90%, and 10 points above today |
| Impossible brief refused with a reason | At least 95% |
| Blind choice by three or more architects | New plan chosen at least 60%, with the likely range above 50% |
| First plan on the 8 GB Mac | Under 60 seconds |

Count "no plan found" as a loss. Do not use Spine's present 99.2% score as proof of good design. It only shows that Spine can tell a real plan from one with its room names shuffled **[code: `data/planbook/model.json`]**.

## Extraction model: classify lines, then let rules measure

### The exact problems

Spine has two readers. The Takeoff reader feeds the BOQ but needs layers. The Design reader does not need layers but is not connected to Takeoff **[code]**. On synthetic sketches, the Design reader closed 119 of 186 rooms on unseen flats, or **64%** **[code: `docs/DATA_SOURCES.md`]**. That is a starting point, not a finished answer.

Several faults need no AI. The Takeoff reader drops slanted walls. It does not read door and window schedule tables. It notes a printed scale but does not use it to set the scale. It also adds a beam between columns even when none is drawn. The BOQ marks those beams "assumed", but does not separate drawn from undrawn ones **[code: `read.py`, `bill.py`]**.

### The options, argued against each other

| Option | Best argument for | Best argument against | Ruling |
|---|---|---|---|
| Rule fixes only | Fast, exact and explainable | Cannot rescue most drawings without layers | Do first |
| Small line sorter plus rules | Keeps exact lengths; layers give free labels | Must be proved on several offices | **Winner for PDFs with real lines** |
| Picture model | Can read scans | Turns exact lines into dots | Use only for scans |
| Large drawing model | VecFormer leads its test, 88.4 of 100 without layers ([paper](https://arxiv.org/html/2505.23395v3)) | Trained on non-commercial drawings with 8 large chips | Reject now |
| General chat AI | Easy to try | Weak exact counts | Labels and warnings only |

A University of Alberta study supports rules plus an AI checker. On 50 unseen plans it found all walls and got the scale within 0.1%. Its authors warn that one program made every plan, and that real drawings and scans were not tested ([arXiv 2608.17237](https://arxiv.org/abs/2608.17237)). Real buildings are harder: one strong method fell from 83.2 to 60.5 on larger real projects ([ArchCAD](https://arxiv.org/abs/2503.22346)).

For scans, use a small wall model plus RF-DETR Small or D-FINE, two object finders with Apache 2.0 licences ([RF-DETR](https://github.com/roboflow/rf-detr), [D-FINE](https://github.com/Peterande/D-FINE/blob/master/LICENSE)). Avoid Ultralytics YOLO in a closed product unless you pay. Its AGPL licence brings source-sharing duties ([licence](https://github.com/ultralytics/ultralytics/blob/main/LICENSE)).

### Data for the extraction model

| Dataset | Size | Region | Labels | Licence | Commercial training? | Use for us |
|---|---|---|---|---|---|---|
| [ResPlan-FP](https://arxiv.org/abs/2608.25608) | 16,998 plans with pictures | South Asia | Walls, openings, rooms | CC BY 4.0 | **Yes**, same source caution as ResPlan | **Main base for scans and generated sheets** |
| [Pakistan BOQ set](https://zenodo.org/records/25398261) | 144 Revit and 1,000 generated drawings | Pakistan | Object boxes and true quantities | CC BY 4.0 | **Yes** for drawings; check the YOLO files | **Closest regional match**; not real projects |
| [Synthetic plans with furniture](https://huggingface.co/datasets/benikm91/synthetic-floorplans-with-furnitures-for-transcription) | 1 to 10 million, by its card | Generated | Walls, openings, rooms | CC BY 4.0 | **Yes** | Early practice only |
| [Swiss Dwellings](https://zenodo.org/records/7788422) | 45,176 flats | Switzerland | Walls, openings, fixtures | CC BY 4.0 | **Yes** | Shapes to draw from |
| [Floor Plan CIS](https://zenodo.org/records/17871080) | 500 plans | Russia and nearby | Walls | CC BY 4.0; listing pictures | **Unclear** | Ask first |
| [Structural-Drawing-Detection-4](https://universe.roboflow.com/s-workspace-evnrw/structural-drawing-detection-4) **[summary]** | 102 pictures | Not stated | Wall, beam, column | CC BY 4.0; origin unknown | **Unclear** | Ask first |
| [Water-fixture set](https://zenodo.org/records/24293431) | 54 sheets, 2,262 fixtures | Several countries | 8 fixture types, counts | Labels CC BY 4.0; drawings not included | **Unclear** | Possible outside count test |
| [MLStructFP](https://github.com/MLSTRUCT/MLStructFP) | 954 large plans | Not recorded in our notes | Walls, slabs | Library MIT; data by form | **Unclear** | Write and ask |
| [SkeySpot](https://github.com/HAIx-Lab/Skeyspot) | 45 scans, 2,450 symbols | Not confirmed; authors in India | 34 electrical symbols | Academic use on request | **No** without permission | Ask the authors |
| [ArchCAD](https://github.com/ArchiAI-LAB/ArchCAD/blob/main/LICENSE) | 413,062 pieces; 40,000 released | Not recorded in our notes | 27 types, with columns, beams, rebar | Commercial use prohibited | **No** | None |
| [FloorPlanCAD](https://floorplancad.github.io/) | 15,663 drawings | Not recorded in our notes | 30+ types | CC BY-NC 4.0 | **No** | None |
| [CubiCasa5K](https://github.com/CubiCasa/CubiCasa5k/blob/master/LICENSE) | 5,000 plans | Not recorded in our notes | 80+ types | CC BY-NC 4.0 | **No** | None |

Beware of copies with friendlier labels. Some copies of FloorPlanCAD and CubiCasa show open licences, but the original terms are non-commercial. Follow the original.

### What no public data covers, and how to make it

No clear, reusable set was found for real Indian working drawings. The gaps are mixed Indian layer names, 230 and 115 mm walls, D1/W2 schedules, columns and grids, light and socket symbols, bar schedules, and stamped or noisy scans.

The best route turns layered PDFs into training data. Spine reads the layers, a person corrects the result, then the layer names are removed. The model learns to read the harder copy. ArchCAD used this idea at scale. Only **5,538 of 11,917** drawings it collected had layers clean enough ([ArchCAD](https://arxiv.org/abs/2503.22346)). At that rate, you would ask for about 130 to 215 layered sheets to get 60 to 100 good ones **[estimate]**.

Permission must come from the **drawing's author**, usually the architect. Paying for a drawing does not clearly give the client its copyright under section 17 ([Copyright Act](https://copyright.gov.in/Documents/Copyrightrules1957.pdf)). Do not train on tender drawings without written permission.

| Make this | How many [estimate] | How | Machine |
|---|---|---|---|
| Locked test | 30 real sheets, 10 or more offices, plus 10 copies with layers removed | Two people measure each sheet | Mac; never used for training |
| First training set | 60 to 100 real sheets, 10 or more other offices | Layers, corrected by a person | Mac |
| Generated Indian sheets | 2,000 to 5,000 | Draw ResPlan or your own plans with Indian marks and styles | Mac |
| Line sorter | One small model | Train on the real and generated sheets | Mac, or a Colab T4 |
| Scan model | Same sheets, printed and scanned | Walls first, then openings and columns | Colab T4; run one page at a time on Mac |
| Electrical and plumbing symbols | 40 to 60 sheets per trade | "Click one, find the rest" first | Mac, then Colab |
| Wider product | 300 to 500 real sheets, 25 or more offices | Only after the first model passes | Colab T4 |

Remove names, stamps and addresses before any drawing goes to Colab. The files leave your Mac.

### The extraction test that decides success

Use 10 layered PDFs, 8 natural PDFs without layers, 7 scans or photos, and 5 framing or service drawings. Add the 10 copies with layers removed. **Recall** means how many real items were found. **Precision** means how many found items were real. All marks are our targets **[estimate]**.

| Check | PDF with real lines | Scan |
|---|---|---|
| Scale error | 0.5% or less on 95% of sheets; otherwise ask | 1% or less after one known length |
| Total wall length, middle error | 3% or less; worst 8% | 6% or less; worst 15% |
| Room and slab area, middle error | 2% or less | 4% or less |
| Doors and windows | 95% recall, 97% precision | 88% recall, 92% precision |
| Columns | 98% recall and precision | 92% recall and precision |
| Skirting and other lengths | Within 5% | Within 10% |
| Money value of items read from the drawing | Within 5% per sheet | Within 10% |
| Time to check and fix | At least 50% less than by hand | At least 30% less |

Two results block release: a wrong scale shown as certain, or layered PDFs getting worse than today by more than 0.5 points. A new model must beat both existing readers on the same sheets. If it does not, keep the rules.

## Site data, bills and rules: what else must be ready

### Site vision has one clean starting set

MACO has **4,426 site photos and 563,595 marked objects**, including rebar and pipe, under CC BY 4.0 ([MACO](https://zenodo.org/records/17165968)). It has no bricks, blocks or cement bags. ConViD adds concrete faults photographed in Pune, also CC BY 4.0 ([ConViD](https://data.mendeley.com/datasets/fx3rthfjhy/4)). Well-known sets such as MOCS and ConstructionSite 10k are non-commercial.

Collect 150 to 300 photos for each material from at least five sites **[estimate]**. Split by site, never by photo. Train RF-DETR on Colab and run it on the Mac. Hidden bars cannot be counted from one photo, so a person must still enter the depth.

### Money tools need current, permitted rates

Spine's Maharashtra rate book dates from July 2022, and its 452-line owner list has no date, place or source **[code]**. Maharashtra PWD asks people to email for permission before reproducing its material ([PWD policy](https://pwd.maharashtra.gov.in/en/website-policies/)). The safest new asset is your own supplier quotes, each with date, city, brand, tax and proof.

To judge BOQ matching, collect 300 to 500 real lines from at least 10 BOQs **[estimate]**. We found no public Indian set linking BOQ lines to official rates. Do not train a matching model yet.

### Legal and safety points to settle before sale

| Issue | Why it matters | Action |
|---|---|---|
| PyMuPDF, used to read PDFs | Offered under [AGPL or a paid licence](https://pypi.org/pypi/PyMuPDF/json); used in at least nine Spine files **[code]** | Pay, replace it or publish the source |
| AntPlan layouts | Non-commercial | Turn off, then learn again from ResPlan |
| Indian Standards text | Section 11 of the BIS Act bars reproducing any part without permission ([text](https://www.advocatekhoj.com/library/bareacts/bureauofindianstandards/11.php)) | Ask BIS; get a lawyer's view |
| CPWD, PWD and IFC values | Open commercial reuse was not found | Ask each owner |
| AI training law | Unsettled. A July 2026 Delhi ruling is only a first view ([Cyril Amarchand](https://corporate.cyrilamarchandblogs.com/2026/07/ani-v-open-ai-delhi-high-court-refuses-interim-injunction-in-landmark-ai-copyright-dispute/)) | Rely on written permission |
| Worker photos | Main privacy duties start in mid-May 2027 ([DPDP Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf)) | Separate consent for training |

Two photo gaps need fixing before you collect training photos. If the Mac's photo check fails, Spine still saves the photo **without hiding faces**. The Colab route sends original photos to Google and blurs them only when results return **[code: `site.py`, `tools/make_notebook.py`]**.

Rule results need care too. Only six of Spine's eight Maharashtra checks cite a UDCPR clause **[code]**. Never show "complies". Show "checked", "failed" and "not checked", with the rule's date.

### Where the notes disagreed

| Point | Difference | How we treat it |
|---|---|---|
| Attached bath, pooja room, stairs | Design notes say "not drawn"; the code can try to add them later | The limit is on starting layouts |
| Worker wages | Market notes say Spine stores them; BOQ notes say it does not | The code we searched has standard wage rates, not workers' pay records |
| Privacy dates | Rules dated 13 or 14 November 2025; duties from 13 or 14 May 2027 | Say "mid-May 2027"; ask a lawyer |
| Powerplay Pro price | Rs 71,999 or Rs 74,999 a year **[summary]** | Get a quote |
| Official rate books | One site calls them public domain; PWD's policy asks for permission | Follow the owner's policy |
| Activity count | README says 266; the file has 281 | Correct the README later |
| Assistant's cost answer | A screenshot shows it failing on "What is the total cost?" | Fixed the same day. The coordinator of this work confirmed it now gives the BOQ total and sources. Not a current problem |
| Phone work order | UI notes put the phone menu before second-device access | Give access first; a phone cannot open the app now |

### What remains unknown

We do not know Spine's accuracy on real sheets, how many drawings you may legally use, or whether contractors will pay. No rival was tested by hand. No outside user has been watched using Spine, and some screenshots may be older than today's code. No training time or speed was measured on this Mac. Many market prices and pain figures rest on search summaries. The disk was 99% full today, with about 2.7 GB free, so large datasets must stay on Colab.

**Your work needs a backup.** Git keeps a history of code changes. This project has 4 commits, or saved points, and a remote copy called origin. The last commit holds the Design work. Since then, **95 changed or new entries are not committed**, so those changes exist only on this Mac. The project database, `data/app.db`, is left out of Git by design, so Git alone will never protect it. Committing or sending the code to origin needs your yes. Before that, keep `data/planbook/model.json` out: it was learned from the non-commercial set, and Git does not skip it now **[code]**.

## Conclusion

The scarce asset is not a cleverer model. It is a small, clean set of Indian drawings with written permission, checked answers and the final bill. Rivals can buy larger models, but we found no public copy of that set. Each real job can improve the product and the data together, if permission is asked at the start.

The first decision is therefore not which model to train. It is whether 20 contractors show enough payment pain to justify the narrow job, and whether 10 offices will share drawings. If both answers are yes, extraction training has a clear purpose. If contractors say no, the test sheets still show whether Spine can compete as a drawing reader. If offices say no, commission your own drawings before spending more on AI.
