# Should an all-in-one construction platform for India exist? Market, rules and risk

*Checked 24 December 2026. Information, not legal advice. Tags: **[primary]** = I read the law, judgment, licence file or official text. **[secondary]** = law firm, press or blog. **[vendor claim]** = seller's own words. **[snippet]** = taken from a search summary; page not opened. "Inference" = my judgement.*

**Verdict (inference).** The case for a platform that does everything is weak today. The case for one narrow job is reasonable but unproven. The best-documented pain is getting paid for measured and extra work. Spine has the parts (measurement, BOQ, audit log) but `README.md` lists "the contractor's running bills to the client" as **not built**. AI design should stay as research until a paying user exists.

## 1. What platforms exist, which failed, and is an open-tool combination as good as Spine?

### Takeaway
Big vendors are consolidating around one shared data platform, but for large firms. In India, narrower site apps reached contractors first. Open tools beat Spine in several single areas; no open combination found joins Indian rules, Indian rates, BOQ and site in one local app. That is a gap, not proof of demand.

### Cited Findings

**What Spine does today (read from its files)**
- Covers budget to handover on one Mac; other states' rules, pipe and wiring drawings, and running bills to the client are not built — `README.md`.
- Every rule is marked Unverified. The Maharashtra rule file holds 8 checks: 6 cite a UDCPR clause (room height, bathroom size, bathroom ventilation, light, door width, door height) and 2 are drawing sense checks — `data/rules/in-mh-2020.json`, `backend/modules/location.py` (`DRAWING_ONLY`).
- Margins, FSI and buildable area are worked out separately. Only basic FSI area is computed; taller buildings, corner plots, row houses and special buildings are excluded in its own notes — `backend/modules/location.py` (`plot_rules`), `data/location/in-mh.json`.
- Greater Mumbai, MIDC, NAINA, port area, Lonavala, hill stations and eco-sensitive areas are blocked with a reason, not guessed — `data/location/in-mh.json`.
- The earthquake rating is a rapid screening based on Himachal Pradesh buildings. The zone is not in the score, and it says it is not a structural design — `backend/modules/ratings.py` (`SAFE_NOTE`).
- Design is fixed geometry rules; AI helps read words. Exports are DXF and IFC — `backend/modules/design.py`, `docs/DESIGN_TODO.md`. A search of `backend`, `frontend` and `docs` found no mention of PreDCR, AutoDCR, BPMS or Appendix K.
- The sketch reader closed 119 of 186 rooms (64%) on 10 unseen flats, using synthetic sketches, not real ones — `docs/DATA_SOURCES.md`.

**Large suites**
- Autodesk Construction Cloud was renamed Autodesk Forma; developer notice dated 24 March 2026 [snippet] — [Autodesk Platform Services](https://aps.autodesk.com/node/3908). "First truly unified environment" is Autodesk's [vendor claim] [snippet] — [Autodesk](https://www.autodesk.com/company/autodesk-platform/aec).
- Procore bought Datagrid (AI agents for RFI validation, scope checks, daily reports), announced 20 January 2026 — [Construction Dive](https://www.constructiondive.com/news/procore-acquires-datagrid-vertical-ai-firm/810120/).
- Procore Q3 2026 revenue was reported at $402 million [snippet] — [Investing.com](https://uk.investing.com/news/stock-market-news/earnings-call-transcript-procore-tops-q3-2026-estimates-and-raises-outlook-93CH-4957528). It also agreed to buy DroneDeploy for about $845 million [snippet] — [Bricks & Bytes](https://bricks-bytes.com/ai/procore-is-closing-the-loop-dronedeploy-digital-coworkers-and-the-price-question/).

**Indian firms**
- Powerplay raised $5.2M in 2021 and $7.14M in 2022 [snippet] — [Inc42](https://inc42.com/buzz/powerplay-raises-5-2-mn-led-by-accel-partners-and-surge), [Business Standard](https://business-standard.com/article/companies/construction-management-start-up-powerplay-raises-7-14-mn-in-funding-122090800649_1.html). It aimed at mid-sized contractors, not very small ones, and began as a free app [snippet] — [YourStory](https://yourstory.com/2022/03/saas-startup-powerplay-connects-stakeholders-construction-sector).
- Powerplay later added project-linked working-capital credit for small and mid-sized contractors [snippet] — [EPC World](https://www.epcworld.in/?p=29780).
- Powerplay Pro is listed at Rs 71,999 a year plus GST; other pages, including its own, show different figures [snippet] — [Capterra pricing](https://www.capterra.com/p/268357/Powerplay/pricing/), [Powerplay](https://www.getpowerplay.in/generic/).
- Onsite raised $1.5M in 2022 and claimed 100,000+ contractors [vendor claim] [snippet] — [Entrepreneur India](https://india.entrepreneur.com/news-and-trends/onsite-raises-150-million-in-seed-funding-round/440667).
- Snaptrude (browser design with AI) raised $14M in November 2023; revenue figures online conflict [snippet] — [Tracxn](https://tracxn.com/d/companies/snaptrude/__eUGkfPMSjSJ9hS_FHsuN-4e6g3GYarQ_ywvpFR1r1y8).
- Brick&Bolt (managed home building): FY25 revenue Rs 80.9 crore, loss Rs 40.1 crore [snippet] — [Inc42](https://inc42.com/company/brick-bolt/financials/). Individual users report delay and refund disputes; these are unproven complaints [snippet] — [MouthShut](https://www.mouthshut.com/builders-and-developers/brick-and-bolt-bangalore-review-nlmporlnuop).
- Livspace (interiors): FY25 revenue about Rs 1,460 crore, adjusted EBITDA loss about Rs 131 crore, company-stated [snippet] — [Business Standard](https://www.business-standard.com/companies/news/livspace-revenue-rises-23-to-1-460-cr-in-fy25-losses-come-down-125101300850_1.html).

**Failures**
- Katerra raised more than $2 billion and went bankrupt in 2021. Industry leaders blamed buying its own supply chain, merging companies too fast ("tried to boil the ocean"), fixed unit layouts, and builders' "very sticky relationships" with their own engineers and suppliers. The company partly blamed COVID — [Construction Dive](https://www.constructiondive.com/news/what-does-katerras-demise-mean-for-the-contech-and-modular-industries/608037/).
- Outbuild's founder says construction software stalls at $1–3M revenue from lack of focus, weak trade knowledge and no repeatable process. One founder's view, not a study — [AI AEC Digest](https://aiaecdigest.substack.com/p/why-construction-tech-startups-fail).
- ConstructAI, an AI estimating startup, closed after 17 months and two narrowings of scope [snippet] — [PlotDaily](https://plotdaily.com/stories/constructai-shuts-down-despite-fortune-500-interest).

**Open tools and their licences (files read 24 December 2026)**

| Tool | Licence | Reuse in Spine | Against Spine |
|---|---|---|---|
| IfcOpenShell | [LGPL-3.0-or-later](https://pypi.org/pypi/ifcopenshell/json) | Yes; already in `requirements.txt` | Stronger IFC base |
| Bonsai (BIM in Blender) | [GPL-3.0](https://raw.githubusercontent.com/IfcOpenShell/IfcOpenShell/v0.8.0/src/bonsai/COPYING) | Run beside it; copying code brings GPL duties | Better for full BIM modelling, harder for a small contractor (inference) |
| ERPNext | [GPL-3.0](https://raw.githubusercontent.com/frappe/erpnext/develop/license.txt) | Connect through its API | Better accounts, stock and purchasing (inference) |
| OpenProject | [GPL-3.0](https://raw.githubusercontent.com/opf/openproject/dev/LICENSE) | Connect through its API | Better team planning; no BOQ from drawings (inference) |
| That Open components | [MIT](https://raw.githubusercontent.com/ThatOpen/engine_components/main/LICENSE.md) | Yes | Ready-made IFC viewer |
| web-ifc | [MPL-2.0](https://raw.githubusercontent.com/ThatOpen/engine_web-ifc/main/LICENSE.md) | Yes; share changes to its own files | Same |
| eGov eDCR service | [MIT](https://raw.githubusercontent.com/egovernments/eDCR-Service/master/LICENSE) | Study its plan-check structure | Indian plan scrutiny; not tested here |
| Datum Compliance Checker | [Apache-2.0](https://github.com/PerSpec-Tech/Datum-Compliance-Checker) | Yes, with notices | Closest rival to Spine's rule check: Pune UDCPR, IFC and PreDCR-layer DXF, clause cited. Hackathon project, 0 stars, no accuracy figures |
| xeokit | [AGPL-3.0](https://raw.githubusercontent.com/xeokit/xeokit-sdk/master/LICENSE) | Avoid in a closed product | – |

- **Licence problem already inside Spine:** PyMuPDF is offered under [AGPL-3.0 or a paid Artifex licence](https://pypi.org/pypi/PyMuPDF/json) [primary]. Spine lists it in `requirements.txt` and imports it in at least 9 files, including `backend/modules/boq.py` and `backend/engines/boq/extractor.py`.

### Inferences
- **For:** one record from drawing to bill avoids retyping, and incumbents are not built around a G+2 house in Maharashtra.
- **Against:** Procore's single 2026 purchase was about $845 million. Spine cannot win on breadth.
- Bonsai + ERPNext + OpenProject probably beats Spine on depth, but needs an IT person. Spine's real advantages are local use, Indian rates and tracing each quantity to its source.
- "Local-first on one Mac" protects privacy, but blocks the site team. Contractors mostly need a phone.

### Gaps
- Not researched in detail: Nemetschek, Trimble, Speckle and FreeCAD beyond licence checks. No hands-on comparison was run.
- No audited revenue, retention or churn data was found for Powerplay or Onsite.

## 2. What hurts small Indian contractors and architects, and what makes them adopt or drop software?

### Takeaway
Payment and finance trouble has the best support. Theft and WhatsApp/Excel habits are widely claimed but poorly measured. Cost, skill, network and unclear return hold back adoption.

### Cited Findings

| Pain | Best number found | Strength |
|---|---|---|
| Late payment | Average invoice paid in 73 days; legal limit 45 days. All Indian small firms, 2026 [snippet] — [KNN India](https://knnindia.co.in/news/newsdetails/msme/delayed-payments-stretch-msme-cash-cycles-strain-working-capital-report) | Medium: private report, not construction only |
| Claims and extra work | Finance causes ranked most critical for delay, including slow settlement of claims, contractor's money trouble and late payment for extras [snippet] — [JFMPC study](https://emerald.com/insight/content/doi/10.1108/JFMPC-04-2018-0020/full/html) | Good: published survey, but older and not small-firm only |
| Payment in housing | Late progress payment by owner among leading factors; 50 people asked [snippet] — [IJRASET 2018](http://ijraset.com/fileserve.php?FID=14769) | Low: small sample |
| Cost overrun | April 2026: 1,981 central projects, about Rs 5.65 lakh crore over [snippet] — [NBM&CW](https://www.nbmcw.com/news/infra-development/infrastructure-projects-face-rs-5-65-lakh-crore-cost-overrun-in-april-mospi.html) | Good, but **large public works**, not homes |
| Material waste | Five Gujarat sites: cement about 2.8%, steel 2.1%, bricks 2.6% [snippet] — [BVM paper](https://www.bvmengineering.ac.in/misc/docs/published-20papers/civilstruct/Civil/101003.pdf). Other studies put bricks at 6.5–10.9% | Low to medium: few sites |
| Theft | 2–6% of material value untracked — [vendor claim] [snippet] — [Onsite](https://onsiteteams.com/construction-site-security-in-india-the-material-loss-nobody-calls-theft/) | Weak: seller of the cure, no data |
| Labour | Global RICS Q1 2026: skills shortage named by 41%, labour shortage by 39% [snippet] — [RICS](https://www.rics.org/content/dam/ricsglobal/documents/market-surveys/Q1-2026-GCM.pdf) | Good, but global |

- MoSPI's newer portal no longer reports a count of "delayed" projects, so old and new delay figures cannot be compared [snippet] — [The Wire](https://m.thewire.in/article/economy/infrastructure-projects-worth-rs-42-lakh-crore-running-late-but-govt-doesnt-track-it-as-delayed).
- A survey of 162 Indian professionals tested barriers including high first cost, limited money in small firms, gaps in knowing how to use the tools, and resistance to change. It says small firms adopt more slowly. The authors note the small sample and lack of focus on firm size — [IJCM 2024, open copy](https://eprints.leedsbeckett.ac.uk/id/eprint/10947/1/AnAppraisalOfBarriersToDigitalisationOfConstructionIndustryInDevelopingCountriesPerspectiveFromIndiaPV-DAUDA.pdf).
- Contractors interviewed in August 2026 said many medium firms still use "spreadsheets, manual reporting and fragmented systems". Barriers named: poor network, low tech skill, high worker turnover, no clear return — [Indian Infrastructure](https://indianinfrastructure.com/2026/08/10/digital-development-contractors-views-on-technology-trends-and-challenges-in-project-execution/).
- One 2026 Powerplay reviewer said entering a single item takes too many steps. One review, not a trend [snippet] — [Google Play](https://play.google.com/store/apps/details?id=in.powerplay.android.fieldapp&hl=en_IN).
- Architects reported approval delays and software faults in Maharashtra's BPMS and CIDCO's COPAS; reports appear to date from about 2023 [snippet] — [WFM Media](https://wfmmedia.com/architects-in-navi-mumbai-face-delays-in-building-plan-approvals-due-to-online-system-issues/).
- Popular blog figure "67% of self-built homes overrun" is credited to a US trade body, so it should not be used [snippet] — [Drawmagic](https://drawmagic.in/blog/construction-cost-calculator-guide).

### Inferences: how each user would judge Spine

| User | Would pay for | Would reject because |
|---|---|---|
| Contractor | Quicker BOQ; proof for extras; getting paid | Another app to fill; rates marked Unverified |
| Site engineer | Fast daily report with photos, on a phone, offline | Double entry beside WhatsApp |
| Architect | A pre-check before submission in the portal's own format | Has AutoCAD already; signs and carries the liability |
| Home owner | "Is this quote or bill fair?" | Builds once, so no repeat purchase |

- Keep WhatsApp and Excel as the doors in and out. Do not ask people to leave them.

### Gaps
- No reliable India-wide measure of theft, WhatsApp or Excel use, home-owner overruns or contractor disputes was found.
- No independent churn study was found. Reasons for dropping software are inferred from barrier studies.

## 3. Which building rules matter, who may sign, and how good is automated checking?

### Takeaway
Two national documents changed in 2026, and UDCPR kept changing, so dated rule versions are essential. An architect is **not** the only person who may submit plans in Maharashtra. Small plots have a fast route that depends on a licensed person's certificate, which makes a trustworthy pre-check useful and a wrong one costly.

### Cited Findings

**UDCPR: status and amendments**
- The copy CIDCO uploaded on 5 June 2026 still says "Updated as on 30th January, 2025" [primary] — [CIDCO PDF](https://cidco.maharashtra.gov.in/Upload/20260605160755069.pdf). An official copy can therefore miss later amendments. Spine uses a copy whose file is dated 29 September 2025 and says later amendments were not checked — `data/rules/in-mh-2020.json`.
- A private tracker lists changes from February 2025 to April 2026 and says it is incomplete [secondary] — [FSI Atlas](https://fsiatlas.com/Pages/Knowledge-Base/udcpr-2026-latest-changes.html):

| Date | Change | Touches small homes? |
|---|---|---|
| 19 Jan and 27 Feb 2026 | Reg. 10.10.7: more parking and 2.5 x 5.0 m bays, Navi Mumbai non-congested areas | Yes, flats |
| 10 Feb 2026 | Reg. 7.6: extra FSI for buildings 30+ years old in former village areas | Sometimes |
| 4 Sep 2025 | Reg. 15.5: telecom space tied to occupation certificate | Yes, says the tracker |
| 14 Feb 2025 | Reg. 10.1.1, 10.15: Pune redevelopment height and road width | Redevelopment |
| 26 Aug 2025 | Reg. 14.7: slum rehabilitation | No |
| 6 Apr 2026 | Reg. 6.2.2: sports complexes | No |

- UDCPR reportedly replaced PMRDA's 2018 rules across its whole area from 15 July 2026; treatment of files already in progress is unclear [secondary] — [FSI Atlas](https://fsiatlas.com/Pages/Knowledge-Base/pmrda-udcpr-implementation.html). PMRDA's own page appeared to lag [snippet] — [PMRDA](https://www.pmrda.gov.in/en/development-permission/). `data/location/in-mh.json` already applies UDCPR to PMRDA, which was probably wrong before that date for much of the area (inference).
- A notice dated 8 July 2026 proposes changing Reg. 4.11(xxxi) on explosives storage. It does not affect homes [primary] — [published notice](https://nsearchives.nseindia.com/corporate/AYUSHI_29072026140058_DMCC_IEPF_Initmation_Letter.pdf).

**Who may submit in Maharashtra (UDCPR Appendix C, text to 30 January 2025) [primary]** — [CIDCO PDF](https://cidco.maharashtra.gov.in/Upload/20260605160755069.pdf)

| Person | Plans | Structural details and calculations |
|---|---|---|
| Registered architect | All | Plot up to 500 sq m, up to 3 storeys or 11 m |
| Licensed engineer | All | Same limit |
| Structural engineer | – | All buildings |
| Supervisor 1 | Plot up to 500 sq m | No |
| Supervisor 2 | Up to 200 sq m built-up area | No |
| Town planner | All | No |

- The person who submits is liable for the calculations and dimensions on the plan (C-2.3) [primary] — same PDF.
- A structural engineer's certificate is needed above G+2 or stilt+2 (Reg. 2.2.7) — [Easton Associates copy](https://eastonassociate.com/udcpr-building-rules-for-maharashtra-state/udcpr-2020-rules-for-procedure-for-obtaining-development-permission-building-permission-commencement-certificate/).
- Supreme Court, 17 March 2020: the Architects Act does not stop unregistered people from practising architecture. It protects the **title** "architect" [primary] — [judgment](https://api.sci.gov.in/supremecourt/2014/21001/21001_2014_3_1501_21539_Judgement_17-Mar-2020.pdf). Submission rules above still apply.

**Fast route for small plots (UDCPR Appendix K) [primary]** — [CIDCO PDF](https://cidco.maharashtra.gov.in/Upload/20260605160755069.pdf)

| | Low risk | Moderate risk |
|---|---|---|
| Plot | Up to 150 sq m | Over 150 to 300 sq m |
| Height | G+2 or stilt+3 | G+2 or stilt+3 |
| Permission | Receipt of the full application counts as permission | Demand note in 10 days; certificate in 10 days after payment, without scrutiny |
| Based on | Licensed person's certificate of full compliance | Same |

- The plot must also be from a sanctioned or regularised layout, or have undivided original papers.

**Online submission and file format**
- Most cities use the state BPMS; Greater Mumbai and Pune run their own AutoDCR [snippet] — [1acre guide](https://1acre.in/guides/maharashtra/building-plan-approval-maharashtra).
- AutoDCR reads CAD drawings built with set layers, colours and text (PreDCR) and works out areas itself [snippet] — [PMC PreDCR manual](https://autodcr.pmc.gov.in/SWC.Client/Downloads/Maharashtra_Predcr%20Help%20Manual.pdf).
- No official source requiring or accepting IFC was found.

**National codes changed in 2026**
- **IS 1893:** the 2025 revision was notified in November 2025 and withdrawn in March 2026; the 2016 edition is back in force. Reasons reported: cost rise of 10–15% in Zones V and VI, up to 50% for infrastructure, and too little consultation [secondary] — [Drishti IAS](https://www.drishtiias.com/daily-updates/daily-news-analysis/rollback-of-seismic-code-of-2025), [BuiltX](https://www.builtxsdc.com/blog/is-1893-2025-vs-2016-what-changed-and-what-is-currently-applicable). One source dates the gazette notice 3 March 2026 [snippet] — [Prepairo](https://prepairo.ai/upsc/current-affairs/bis-seismic-code-withdrawal-2016-standard-reinstated/).
- BIS's own page marks IS 1893 (Part 5):2025, Buildings, "Withdrawn" [primary] — [BIS](https://www.services.bis.gov.in/php/BIS_2.0/bisconnect/knowyourstandards/Indian_standards/isdetails_mnd/65574).
- Spine's zone choices II to V match the 2016 zones; no change needed there — `backend/modules/ratings.py`.
- **NBC 2016** was reportedly withdrawn on 30 April 2026 and replaced by National Building Construction Standards 2026 (SP 7:2026). It is described as voluntary until a state adopts it or a contract names it [secondary] — [AlifTech](https://aliftechsecure.in/nbcs-2026-fire-safety-what-changed/). The gazette itself was not opened.

**MahaRERA**
- The central Act exempts projects with land up to 500 sq m **or** not more than 8 flats, but authorities and courts have disagreed on whether one or both conditions are needed [snippet] — [Argus Partners](https://legal500.com/firms/32302-argus-partners/global/news-and-developments/rera-regime-the-exemption-conundrum).

**Automated checking: who and how accurate**
- SoftTech's AutoDCR is now CivitPERMIT; it launched in Jammu & Kashmir in March 2026. No measured error rate was published [vendor claim] [snippet] — [Construction World](https://www.constructionworld.in/latest-construction-news/real-estate-news/softtech-powers-digital-urban-governance-in-jammu-and-kashmir/88409).
- One study reported 95.2% precision and 100% recall for finding violations, on only two projects [snippet] — [ResearchGate](https://www.researchgate.net/publication/400323587_Leveraging_large_language_models_for_BIM-based_automated_compliance_checking). Another got 0.83 precision on six issues and called it illustrative [snippet] — [arXiv 2506.20551](https://arxiv.org/pdf/2506.20551).
- MeltPlan claims 95%+ on US codes; no independent audit found [vendor claim] [snippet] — [AEC+Tech](https://www.aecplustech.com/tools/meltplan).

### Inferences
- **For a rule checker:** under Appendix K the signer's certificate replaces scrutiny. A clause-by-clause check protects the signer.
- **Against:** a false "pass" harms that signer. Six clause checks cannot support a statement of "strict" compliance. Never show an overall "complies"; show "checked, failed, not checked".
- Fixed rules with cited clauses, as Spine and Datum use, are the right design. Let AI read and suggest, not decide.
- Every rule needs: clause, authority, start date, end date, source file hash, who confirmed it and when. Each project should freeze the rule version used.
- PreDCR-layer DXF matters more to a Maharashtra architect than IFC today.

### Gaps
- IS 13920, IS 4326 and IS 16700 status in 2026 was not confirmed. Spine relies on IS 4326:1993 limits, so an engineer must check this.
- The post-January 2025 UDCPR notifications were read only through a tracker. Appendix C and K may have changed since.
- No 2026 MahaRERA order on small projects was confirmed, and no BPMS average approval time was found.

## 4. What do copyright, AI training, privacy and drawing ownership allow?

### Takeaway
Facts and self-written rule summaries are safer than copied text, but BIS text, government schedules, non-commercial datasets and client drawings all need permission before commercial use. India's law on AI training is unsettled. Do not build a business on the July 2026 interim ruling.

### Cited Findings

**BIS standards (SP 62, IS 1200, IS 1893)**
- BIS Act 2016, section 11: no one may publish, reproduce or record any Indian Standard, or part of one, without BIS permission. An individual may copy one for personal use. It also bars issuing a document that gives the impression of being an Indian Standard — [section text](https://www.advocatekhoj.com/library/bareacts/bureauofindianstandards/11.php).
- BIS lets people reuse **website** material free with credit, excluding third-party material — [BIS policy](https://www.bis.gov.in/copyright-policy/?lang=en). I would not read this as covering the standards themselves (inference).
- BIS has a form for asking to reproduce extracts. Charges depend on copies, and it warns against use without prior permission [primary] — [BIS form](https://www.bis.gov.in/standards/copyright/?lang=en).
- Spine keeps IS 1200 and SP 62 rules "in our own words, with clause or page" — `README.md`. That lowers the risk but does not remove it.

**Government schedules (CPWD, Maharashtra PWD)**
- Government owns copyright in government works by default (section 17(d)). The free-use exception in section 52(1)(q) covers Official Gazette matter, Acts, certain tabled reports and court orders. Rate schedules are not named [primary] — [Copyright Act, official text](https://copyright.gov.in/Documents/Copyrightrules1957.pdf).
- The Government Open Data Licence allows commercial use with credit for data on the open data platform [snippet] — [OGD document](https://app.indiapost.gov.in/documents/media/OGD.pdf). No evidence was found that it covers the CPWD or PWD schedule PDFs.
- Spine's own notes say the CPWD plinth area publication states "all rights reserved" — `docs/DATA_SOURCES.md`.

**AI training on copyrighted works**

| Date | Event |
|---|---|
| 8 Dec 2025 | DPIIT committee's Part 1 paper proposes a mandatory licence with royalties for AI training on lawfully accessed works, with no opt-out |
| 6 Feb 2026 | Comments closed after an extension |
| 24 Jul 2026 | Delhi High Court refuses ANI an interim order against OpenAI; treats training storage as fair dealing, on a first view only |
| 15 Sep 2026 | Appeal bench issues notice; appeal listed for early December |
| 24 Sep 2026 | Not law: Part 2 not published, no bill tabled |

- Timeline [secondary] — [mycrave](https://www.mycrave.co.in/ip-knowledge-bank/ai-training-copyright-india-dpiit-licensing/), [EU IP Helpdesk](https://intellectual-property-helpdesk.ec.europa.eu/news-events/news/generative-ai-copyright-licensing-one-nation-one-license-one-payment-framework-2025-12-29_en).
- The court relied on freely accessible articles, training data never shown to the public, and no proven market harm. It left the main questions for trial — [Cyril Amarchand Mangaldas](https://corporate.cyrilamarchandblogs.com/2026/07/ani-v-open-ai-delhi-high-court-refuses-interim-injunction-in-landmark-ai-copyright-dispute/).

**Data already in Spine that blocks sale**
- `data/planbook/model.json` was learned from AntPlan labels, licensed CC BY-NC 4.0; the drawings belong to others. The project's own notice says to get permission or delete it before sale or paid work — `data/planbook/NOTICE.md`. The drawings and labels are also stored in `data/training/antplan`.
- CubiCasa5k is also [CC BY-NC 4.0](https://raw.githubusercontent.com/CubiCasa/CubiCasa5k/master/LICENSE) [primary], so it cannot train a product for sale without permission.
- ResPlan is recorded as CC BY 4.0, usable with credit — `docs/DATA_SOURCES.md`.

**Client drawings**
- The author owns copyright first. The rule giving it to a paying client covers photographs, paintings, portraits, engravings and films; it does not name architectural drawings. An employer owns staff work [primary] — [Copyright Act s.17](https://copyright.gov.in/Documents/Copyrightrules1957.pdf).

**Privacy (DPDP Act and Rules)**
- Rules notified 13 November 2025. Main duties apply from 13 May 2027 (one related source says 14 May). Penalties can reach Rs 250 crore — [Legal 500](https://www.legal500.com/intelligence/india/privacy/dpdp-act-and-rules-2025-the-2026-compliance-milestones-businesses-cant-afford-to-miss).
- Spine holds worker photos and wages, vendor phones and client details. It hides faces, but its photo link is not encrypted and the Colab route sends photos to Google — `README.md`.

### Inferences
- Paying for a drawing does not by itself let a contractor or owner give it to Spine for training. Ask the **drawing's author** in writing, separately from the service terms, with a right to withdraw.
- Safe training order: (1) drawings made by the team, (2) drawings under written consent, (3) CC BY data with credit, (4) synthetic drawings. Keep non-commercial data in a separate folder that never enters a product build.
- Record for each training item: author, consent file, licence, allowed uses, personal details removed, date, and which model used it.

### Gaps
- No BIS statement on AI training or text mining was found. Write to BIS and ask.
- The result of the December 2026 ANI appeal hearing was not found.
- No notified DPDP exemption for startups was found; the Act allows one [snippet].
- Whether BIS and rate-schedule **facts** (limits, prices) can be freely reused needs an Indian IP lawyer.

## 5. Which one job has the best evidence, and what would prove it in 90 days?

### Takeaway
Start with "measured quantity to a bill the client accepts", for contractors building homes up to G+2 in one UDCPR city. It joins the best-supported pain to Spine's strongest parts. Demand is still a hypothesis: no source shows contractors paying for it.

### Cited Findings
- Payment, claims and extra-work disputes have the best academic support among the pains checked [snippet] — [JFMPC study](https://emerald.com/insight/content/doi/10.1108/JFMPC-04-2018-0020/full/html).
- Powerplay moved into credit for contractors, which suggests cash flow is a real commercial need [snippet] — [EPC World](https://www.epcworld.in/?p=29780).
- AI takeoff is useful but unsafe alone. In one university test of Togal AI on one job and 29 lines, window counts matched exactly, one door type was 67% too high, and base trim was 79% short — [test summary](https://app.worktimealliance.com/guides/ai-note-2026-10-10).
- Investors funded related tools in 2026: ContraVault AI, an Indian tender tool, raised $3.1M, mainly to enter the US [snippet] — [Bricks & Bytes](https://bricks-bytes.com/funding-ma/latest-construction-technology-funding-rounds-22nd-jun-2026-contech-funding/).

### Inferences

**Comparing the possible first jobs (my scoring, 1 low to 5 high)**

| Job | Evidence of pain | Spine ready | Room against rivals | Low legal risk | Total |
|---|---|---|---|---|---|
| **Measure, BOQ, running bill, extras** | 4 | 3 (bill to client missing) | 3 | 4 | **14** |
| UDCPR pre-check for small plots | 3 | 2 | 4 | 2 | 11 |
| Home owner's quote or bill check | 2 | 3 | 3 | 3 | 11 |
| Site reports, labour, material | 3 | 3 | 1 (Powerplay, Onsite) | 3 | 10 |
| AI architectural design | 2 | 2 | 1 (Autodesk, Snaptrude) | 1 | 6 |
| Everything at once | 2 | 2 | 1 | 1 | 6 |

**Strongest case for the full platform**
1. Quantity, rate, order, delivery and bill are one chain; each handover loses facts.
2. Local storage, sources and a second person's approval are uncommon and build trust.
3. Finished jobs create paired data (drawing, BOQ, actual cost) that rivals may lack.

**Strongest case against**
1. No user, payment or retention evidence appears in the project files read.
2. Thirteen sections for four kinds of user means no one is served best.
3. Rules changed in 2026 at state and national level. One person cannot keep every state current.
4. Rates, rules and earthquake answers are Unverified, yet wrong ones cause real loss.
5. Copyleft and non-commercial parts block a closed commercial sale today.
6. One Mac cannot serve a site team.

**90-day test (5 to 8 contractors, 1 quantity surveyor, 2 architects or licensed engineers; one city)**

| Days | Do | Pass | Stop or change if |
|---|---|---|---|
| 1–15 | 20 interviews. Ask for the last disputed bill and last BOQ, not opinions | 12 of 20 show a real payment or extra-work loss in the past year | Fewer than 8 |
| 16–45 | Do 10 real BOQs by hand plus Spine; the surveyor measures them blind | 90% of lines within 5%; no missed item over 2% of job value; half the usual time | Any large miss without a warning |
| 30–75 | 5 live jobs: monthly bill and extras sheet with photo and drawing proof, sent as PDF and Excel on WhatsApp | 4 of 5 clients accept the format; 3 of 5 contractors use it a second month unasked | Fewer than 2 repeat |
| 60–90 | Charge real money, for example Rs 2,000–5,000 a job (test price, not market data) | 3 of 8 pay; 2 introduce someone | No one pays |

- Also record: days from bill to payment, compared with each contractor's last three bills. The sample is too small to prove cause; look for direction only.
- Side test for the second job: run 10 already-approved small-plot plans through the rule check, with an architect marking the truth. Report misses and false alarms per clause. **One missed violation shown as a pass is a fail.**

**Keep**
- Local-first storage, source and Unverified labels, two-person approval, audit log.
- Fixed rules that decide, AI that only reads and suggests; blocking places whose rules are not loaded.
- Measurement, client BOQ, rate build-up, DXF and IFC export.

**Stop or pause (no deletion needed)**
- New sections, new states and new AI design features until the 90-day result.
- Training on AntPlan or CubiCasa5k for anything that may be sold.
- Any wording that could read as "safe", "approved" or "compliant".

**Prove or settle first, in order**
1. Real contractors repeat and pay for the BOQ-to-bill job.
2. Takeoff accuracy on 10 real drawings, measured blind.
3. PyMuPDF: buy the licence, replace it, or publish under AGPL.
4. A rule register with dates, checked by a Maharashtra architect against notifications after January 2025.
5. Written permission or a lawyer's view on BIS text, CPWD and PWD rates, and IFC material values.
6. A consent form for client drawings before any training.
7. An engineer's review of the earthquake screening, or keep it out of the first product.

### Gaps
- No public willingness-to-pay data exists for this exact job. The pass marks above are proposed limits, not industry standards.
- Market size was not estimated; available figures were global vendor forecasts.
- Many items marked [snippet] should be opened and confirmed before they appear in a public or investor document.
