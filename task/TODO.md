# Spine: working checklist

Reasons and sources: [research report](../reports/Construction%20AI%20solutions%20and%20training%20data.md). Dated 24 December 2026.

**Work started on 24 December 2026, at the owner's request.** `[x]` is done, `[~]` is partly done, `[ ]` is not started. Your own list is in [YOUR_LIST.md](YOUR_LIST.md).

**Start with these five, in this order:**

1. **D1**: choose the one job.
2. **F1**: back up everything.
3. **U1**: make the headline numbers honest.
4. **D2**: get the permission forms ready.
5. **P1**: interview 20 contractors.

Next in line: U2, U3 and T1.

- **(est.)** marks our own target or estimate, not a published standard.
- "Claude" means Claude does the work and the owner checks it. "Needs" lists what must be finished first.
- **BOQ** is the priced list of work. **Layers** are named groups of lines in a CAD drawing. **Scoring** means comparing Spine's answer with a checked answer.
- **Found** means the share of real items Spine finds. **Correct** means the share of its finds that are real.
- The file names are for Claude. The owner can skip them.
- Old items merged on 24 December: D4 is now in X2, G3 in G2, G6 in G5, S2 in X3.
- Paths starting with `backend`, `data`, `docs`, `tests` and `tools` are inside `boq_engine/`. Names ending in `.js` are in `frontend/js`.

## 1. Decisions only the owner can make

- [ ] **D1. Approve one first job:** drawing to BOQ to a bill the client accepts, for homes up to G+2 in one UDCPR city. Pause new sections, states and AI design features.
  - Why: one job can be proved. Where: whole app. Who: Owner.
  - Done when: city and job are written here with a date. Needs: nothing.
- [~] **D2. Approve permission forms:** one for drawings, one for site photos. Cover AI training, commercial use, Google Colab and withdrawal.
  - Why: payment for a drawing is not clear permission. Where: new forms, no app change. Who: Claude drafts; Owner gets a lawyer's check.
  - Done when: a lawyer has approved both in writing. Needs: nothing.
  - **24 Dec 2026:** both forms are drafted in `task/drafts`. A lawyer has not seen them.
- [ ] **D3. Choose what to do about PyMuPDF, the tool that reads PDFs:** pay for it, replace it, or publish Spine's code.
  - Why: its free licence brings source-sharing duties. Where: `requirements.txt` and at least 9 files. Who: Owner.
  - Done when: the choice and any quote are recorded, before any sale. Needs: nothing.
- [ ] **D5. Line up the checkers:** 1 quantity surveyor, 3 architects, 1 structural engineer, 1 chartered accountant.
  - Why: Spine cannot mark its own work. Where: tests, rules, bills. Who: Owner.
  - Done when: each has agreed to a named task. Needs: D1.
- [~] **D6. Send permission letters** to CPWD, Maharashtra PWD, BIS, IFC and the AntPlan authors.
  - Why: commercial reuse is not clear, or not allowed. Where: `data/rates`, `data/budget`, `data/rules`, `data/ratings`, `data/planbook`. Who: Claude drafts; Owner sends.
  - Done when: 5 letters are sent and replies are logged. Needs: nothing.
  - **24 Dec 2026:** letters are drafted in `task/drafts/letters.md`. The AntPlan letter is no longer needed.

## 2. Fix first, no AI needed

F4 to F7 wait for the T3 score, so we can prove each fix helped.

- [~] **F1. Make a full backup on another disk, then save the code in Git with the owner's yes.**
  - Why: 95 changes since the last saved point exist only on this Mac. The project database is never in Git, by design. Where: whole `boq_engine` folder, above all `data/app.db` and `data/uploads`. Who: Owner, with Claude.
  - Done when: a copy opens from the other disk. If the owner agrees, the code is also committed and sent to origin, without `data/planbook/model.json` or client files. Needs: nothing for the backup; the owner's yes for Git.
  - **24 Dec 2026:** the code is saved in Git and sent to the private SPINE repository. The backup on another disk is still to do.
- [x] **F2. Turn off AntPlan layouts and keep that data out of any product copy.**
  - Why: non-commercial licence. Where: `data/planbook/model.json`, `data/training/antplan`, `data/trial`, `backend/engines/planbook`. Who: Claude.
  - Done when: layouts still work with `SPINE_PLANBOOK=off`, and a copy made for customers has none of these files. Needs: D1, F1.
  - **24 Dec 2026:** the model has no AntPlan figure. AntPlan's own files and the trial projects stay on this Mac, outside Git.
- [~] **F3. Close two photo privacy gaps:** do not save a photo if the face check failed; blur before Colab upload.
  - Why: if the Mac's photo check fails, faces are saved unhidden. Where: `backend/modules/site.py`, `tools/make_notebook.py`. Who: Claude.
  - Done when: tests show a failed check blocks saving, and 0 originals enter the upload pack. Needs: D1, F1.
  - **24 Dec 2026:** a photo is not saved if the face check fails, and Spine makes a zip of photos with faces hidden for Colab. A video or outside photo put straight into the notebook still shows faces.
- [~] **F4. Warn on scale and undrawn beams.** Flag a printed scale that disagrees; ask before counting a beam that is not drawn.
  - Why: scale errors spread into every quantity, and Spine notes undrawn beams but the BOQ ignores that note. Where: `sheet_reader/read.py`, `sheet_reader/bill.py`. Who: Claude.
  - Done when: every such case in the test sheets gives a warning. Needs: T3.
  - **24 Dec 2026:** both warnings are in Floors, and assumed beams can be left out. Tried on one project; T3 will test it properly.
- [ ] **F5. Read slanted walls.**
  - Why: the Takeoff reader drops them now. Where: `_straight` in `sheet_reader/read.py`. Who: Claude.
  - Done when: slanted walls are within 3% length (est.) and no layered sheet gets worse by over 0.5 points (est.). Needs: T3.
- [ ] **F6. Read door and window schedule tables.**
  - Why: heights and sills are assumed now. Where: `sheet_reader/words.py`, `bill.py`. Who: Claude.
  - Done when: 95% of listed sizes are read correctly (est.), and the rest are flagged. Needs: T3.
- [ ] **F7. Save layer names for each architect's office.**
  - Why: offices name layers differently. Where: `sheet_reader/layers.py`. Who: Claude.
  - Done when: a second sheet from the same office needs no repeat mapping. Needs: T3.
- [~] **F8. Make dates and limits plain.** Label the rate book "July 2022", date every rule, and never show "complies".
  - Why: old rates and partial checks can mislead. Where: `data/rates`, `data/rules/in-mh-2020.json`, Design screens, `README.md` activity count. Who: Claude; an architect checks the rules.
  - Done when: every rule has a clause or "sense check", a date and a checker, and screens show "checked / failed / not checked". Needs: D1, D5, F1.
  - **24 Dec 2026:** the official-rate button says July 2022 and the README count is right. An architect still has to check the rules.

## 3. Build the test sets

Never train or tune on these files.

- [ ] **T1. Agree the measuring rules** for walls, corners, openings, columns and skirting.
  - Why: people measure differently. Where: `tests`, measuring rules in `data/rules/rulebook.json`. Who: Owner with the surveyor; Claude drafts.
  - Done when: one signed page has a worked example for each item. Needs: D1. Find the surveyor first (part of D5).
- [ ] **T2. Collect 30 real sheets from 10 or more offices (est.):** 10 layered, 8 without layers, 7 scans, 5 framing or services.
  - Why: today's accuracy is unknown. Where: Takeoff test set. Who: Owner.
  - Done when: 30 files each have a permission record. Needs: D2.
- [ ] **T3. Measure each sheet twice, lock the files and score both readers.** Add 10 copies with layers removed.
  - Why: we cannot prove an improvement without a starting score. Where: `sheet_reader`, `spine_agents/reader`, new score tool in `tools`. Who: surveyor and a second person measure; Claude scores.
  - Done when: any later change to a file can be detected, and missed, extra and wrong-size items are listed, with skirting separate. Needs: T1, T2, F1.
- [ ] **T4. Lock 120 home briefs (est.):** 60 from permitted Indian plans, 30 hard, 30 HouseBench. Score today's designer.
  - Why: no design baseline exists. Where: `backend/engines/planbook`, `tests`. Who: Owner gets plans; Claude builds.
  - Done when: today's fixed and learned layouts have scores, with "no plan" counted as a loss. Needs: D2, F1.
- [ ] **T5. Lock 100 steel and pipe photos from 3 or more sites (est.),** with true counts.
  - Why: photo counting has never been measured. Where: `backend/engines/kaya/count.py`, `colab`. Who: Owner takes photos; Claude scores.
  - Done when: today's counter and Colab notebook have a count error for each site. Needs: D2, F3.
- [ ] **T6. Lock 300 real BOQ lines from 10 or more BOQs (est.),** with checked answers.
  - Why: no public Indian test exists. Where: `backend/modules/clientboq.py`. Who: Owner collects; surveyor checks; Claude scores.
  - Done when: first answer, top three, "no match" and wrong-but-accepted rates are reported. Needs: D5, F1, and the BOQ owners' permission.
- [ ] **T7. Compare with outside tools:** Kreo's trial on 3 to 5 permitted sheets, and OpenConstructionERP on one project.
  - Why: no rival was tried by hand. Where: outside Spine; do not copy their code. Who: Owner signs up; Claude compares.
  - Done when: one table shows errors on the same sheets. Needs: T3, and permission that covers uploading.

## 4. Collect data with permission

- [~] **C1. Start one data register.** Record source, author, permission, licence, date, details removed and model used.
  - Why: a file with no proof cannot be used safely. Where: new register beside `docs/DATA_SOURCES.md`. Who: Claude.
  - Done when: every training file has one complete row. Needs: D2.
  - **24 Dec 2026:** `docs/DATA_REGISTER.md` is made. Some rows still need an answer from their owner.
- [ ] **C2. Get 60 to 100 good layered sheets from 10 or more offices not used in T2 (est.).** Expect to ask for 130 to 215.
  - Why: layers give free labels. Where: extraction training data. Who: Owner collects; Claude labels; a person corrects.
  - Done when: 60 corrected sheets are registered. Needs: C1, T3, P1 pass.
- [ ] **C3. Generate 2,000 to 5,000 Indian-style sheets (est.)** from ResPlan and our own plans.
  - Why: adds columns, schedules and symbols that public sets lack. Where: new tool in `tools`. Who: Claude.
  - Done when: 50 random sheets are checked by a person and the marked walls, doors and columns are right. Needs: C1, T3.
- [ ] **C4. Offer opt-in saving of corrections** in Takeoff, Design and Client's BOQ.
  - Why: normal work can become training data. Where: `sheets.py`, `design.py`, `clientboq.py`. Who: Claude.
  - Done when: it is off by default, saves before and after, and can be deleted. Needs: D2, C1, F1.
- [ ] **C5. Collect 300 permitted Indian home plans (est.);** keep 100 for tests, including the plans used in T4.
  - Why: no reusable Indian set was found. Where: design data. Who: Owner.
  - Done when: each plan has permission, plot, north, road side and room labels. Needs: C1, P2 pass.
- [ ] **C6. Collect 150 to 300 photos each of steel ends and pipe ends from 5 or more sites (est.),** separate from T5.
  - Why: public photos do not prove Indian results. Where: site training data. Who: Owner.
  - Done when: true counts and consent are recorded for each photo. Needs: C1, F3, P2 pass.
- [ ] **C7. Collect dated supplier quotes** for the first jobs.
  - Why: the official book is from 2022, and 452 owner rates have no date. Where: `data/rates`, `backend/modules/procure.py`. Who: Owner.
  - Done when: each main material in 10 BOQs has a quote with date, city, brand, tax and proof. Needs: D1.

## 5. Design model

Only G1 starts before the market test ends.

- [~] **G1. Learn room habits again from ResPlan,** without near-copies.
  - Why: replaces non-commercial data. Where: `planbook/read.py`, `learn.py`, `data/planbook/model.json`. Who: Claude.
  - Done when: no AntPlan figure remains, ResPlan is credited, and the T4 score is not worse. Needs: F2, T4, C1.
  - **24 Dec 2026:** done with ResPlan: room-size error 14% on unseen homes, against 19% for the old model on the same homes. The T4 test set does not exist yet, so real quality is unproved.
- [~] **G2. Start layouts with attached baths, then allow L-shaped rooms and plots.** Study the open KREMLAS code first.
  - Why: the search rejects such baths now, and every room is one rectangle. Where: `planbook/make.py`, `planbook/shape.py`, `spine_agents/rows.py`, `design.py`. Who: Claude.
  - Done when: 95% of possible bath briefs pass and keep a common bath (est.), and L-shape briefs have no overlap or unreachable room. Needs: G1, P3 pass.
  - **24 Dec 2026:** attached baths work and a common bath always stays. In `tools/design_bench.py` 55 of 60 plans that could have both do. L-shapes are not done.
- [ ] **G4. Add north, road side, pooja, wash area and optional Vastu.**
  - Why: Indian homes need them, and rivals advertise several. Where: `Brief` in `design.py`, `spine_geometry/schema.py`. Who: Claude; Owner picks the Vastu list.
  - Done when: matching T4 briefs pass, and Vastu is shown apart from legal rules. Needs: G2.
- [ ] **G5. Try "find a similar home and adapt it"; then train a small model that ranks plans.**
  - Why: cheap ways to add variety and learn architects' taste. Where: `backend/engines/planbook`, new Colab notebook. Who: Claude; 3 architects rate.
  - Done when: the better method is kept, and its plans win 60% of blind choices, with the likely range above 50% (est.). Needs: G2, C5, D5.

## 6. Extraction model

- [ ] **E1. Build the label maker:** Spine reads the layers, a person corrects them, then the layer names are removed.
  - Why: turns permitted drawings into examples the model can learn from. Where: `sheet_reader`, new tool in `tools`. Who: Claude.
  - Done when: 5 sheets pass a hand check and no names, stamps or addresses remain. Needs: C1, T3.
- [~] **E2. Train a small line sorter** that tells walls, doors and columns apart in PDFs without layers.
  - Why: keeps exact lengths while rules measure. Where: `sheet_reader/read.py`; train on the Mac or Colab. Who: Claude.
  - Done when: it beats both readers on T3, wall length error is 3% or less, 95% of doors and windows are found, and layered sheets are not worse (all est.). Needs: E1, C2, C3, F4 to F7.
  - **24 Dec 2026:** a rule-based sorter by pen is in place for PDFs without layers. No model is trained.
- [ ] **E3. Train the scan model:** walls first, then openings and columns.
  - Why: scans have no exact lines. Where: new Colab notebook, `sheet_reader`. Who: Claude.
  - Done when: wall length error is 6% or less, 88% of doors and windows are found, and time to fix is 30% less than by hand (all est.). Needs: E2, or proof that scans are the bigger need.
- [ ] **E4. Add "click one symbol, find the rest"** for lights, sockets and fixtures.
  - Why: no reusable public set of light or socket symbols was found. Where: Takeoff, `sheet_reader`. Who: Claude.
  - Done when: 95% are found and 95% are correct on service sheets (est.), and a person confirms counts. Needs: T3, P3 pass.

## 7. Site vision

- [ ] **S1. Train a counter for steel and pipe ends** using MACO, a free set of site photos, then our own photos.
  - Why: this has the cleanest data and the clearest site win. Where: `backend/engines/kaya/count.py`, `colab`. Keep the large files on Colab. Who: Claude.
  - Done when: average count error is 2% or less on T5, no site is above 5%, and a person types in hidden rows (est.). Needs: T5, C6.

## 8. BOQ and bills

- [ ] **B1. Add a numbered measurement book** with place, photo and second-person check.
  - Why: a bill needs proof. Where: `backend/modules/boq.py`, `site.py`. Who: Claude.
  - Done when: entries cannot be silently changed, and each traces to a BOQ line. Needs: F1, P1 pass.
- [ ] **B2. Add running bills and an extras sheet** with earlier, this-bill and total quantities. Keep retention and tax as dated settings.
  - Why: this is the clearest missing step. Where: new bill module; do not mix with supplier `bills.py`. Who: Claude; accountant checks tax.
  - Done when: 3 sample bills match the surveyor's figures to the paisa, in PDF and Excel. Needs: B1, D5.
- [ ] **B3. Improve BOQ matching without training.** Add size and grade search, then a short list or "no match".
  - Why: similar words can hide the wrong size or mix. Where: `clientboq.py`, `rates.py`. Who: Claude.
  - Done when: T6 improves and wrong-but-accepted matches do not rise. Needs: T6.

## 9. Prove with real users

Marks here are our own targets (est.).

- [~] **P1. Interview 20 contractors.** Ask for the last disputed bill and last BOQ, not opinions.
  - Why: demand is not proved. Where: no app change. Who: Owner; Claude prepares questions.
  - Done when: **pass** is 12 with a real loss in the past year; **change the job** if fewer than 8; for 8 to 11, interview more. Needs: D1.
  - **24 Dec 2026:** questions are drafted in `task/drafts/interview.md`.
- [ ] **P2. Do 10 real BOQs in Spine and by blind hand measure.**
  - Why: tests the whole job. Where: Takeoff & BOQ. Who: Owner and surveyor; Claude supports.
  - Done when: 90% of lines are within 5%, no missed item is above 2% of value, and time is halved. Needs: P1 pass, T3, D5, U1.
- [ ] **P3. Run 5 live jobs and charge.** Send bills and extras by WhatsApp as PDF and Excel.
  - Why: repeat use and payment are the real proof. Where: B1, B2. Who: Owner.
  - Done when: 4 of 5 clients accept, 3 of 5 contractors return unasked, and 3 of 8 asked pay. Test price Rs 2,000 to 5,000. Needs: P2 pass, B2, D3, U4.
- [ ] **P4. Test the rule check on 10 approved small-plot plans.**
  - Why: this is the second-best job. Where: `data/rules`, `backend/modules/location.py`. Who: Architect marks; Claude scores.
  - Done when: misses and false alarms are listed by clause. One missed violation shown as a pass is a fail. Needs: F8, D5, plan permission.

## 10. Screens and ease of use (UI/UX)

U1 to U3 come early. The section number is not the order of work. Keep the sci-fi look throughout.

- [x] **U1. Make headline numbers honest.** Show "About ₹ 16.4 crore. Draft: 53 rates not set. Without GST" style wording. Use one total everywhere.
  - Why: an exact total looks final when it is not. Where: `frontend/js/budget.js`, `app.js`, `boq.js`, `safety.js`, `schedule.js`, `backend/modules/plan.py`. Who: Claude.
  - Done when: no draft total appears without its status, a big budget gap gives a warning, the schedule says "not known yet" without a start date, and the earthquake grade says "needs an engineer's check". Needs: D1, F1.
  - **24 Dec 2026:** draft totals are rounded and say what is missing, on every screen that shows them.
- [x] **U2. Put "Waiting for you" first,** with a count in the menu. Show the guide price and other quotes on the approval card.
  - Why: approvals are far down the page, without the price facts. Where: `app.js`, `procure.js`, `bills.js`, `backend/modules/projects.py`. Who: Claude.
  - Done when: a waiting order is visible without scrolling, with all its price facts. Needs: U1.
  - **24 Dec 2026:** waiting requests are first in Mission Control, with a count in the menu and the price facts on the card.
- [x] **U3. Show messages inside the open form,** and use a clear box for reasons.
  - Why: errors now appear dimmed behind the form. Where: `ui.js`, `procure.js`, `bills.js`, `site.js`, `app.js`. Who: Claude.
  - Done when: every failed save shows its reason in the form, and no plain browser pop-up asks for a reason. Needs: D1, F1.
  - **24 Dec 2026:** problems show inside the open form, and reasons are asked in a proper box.
- [ ] **U4. Let a second person approve from another device** on the office network, with their own sign-in and an encrypted link.
  - Why: both people must use the same Mac today. Where: `run.py`, `backend/modules/phone.py`, `backend/core/auth.py`. Who: Claude; Owner arranges a separate security review.
  - Done when: an order is approved from a second device, a stranger cannot open it, and the review has no serious open fault. Needs: U2, P2 pass.
- [ ] **U5. Build a small site phone page:** photo, workers, received, problem.
  - Why: site staff cannot file a report from a phone. Where: `phone.py`, `phone.html`, `site.js`. Who: Claude.
  - Done when: buttons are at least 48 pixels, text is at least 14 pixels, and 10 minutes without Wi-Fi loses no entry (est.). Needs: U4, P3 pass.
- [ ] **U6. Add Hindi and Marathi to the site phone page,** with a picture beside each word.
  - Why: Spine's screens are English only. Where: `phone.html`, new word list. Who: Claude; native speakers check.
  - Done when: every word on the page is translated and checked. Needs: U5.
- [ ] **U7. Keep the sci-fi look, but calm the work screens.** Add a pause button, clearer field borders and a light "Site" theme.
  - Why: glow competes with warnings, and small text is harder to read. Where: `frontend/css/app.css`, `app.js`, `tower3d.js`. Who: Claude; Owner approves the look.
  - Done when: Mission Control keeps its character, movement can be paused, and people can read 5 of 5 labels outdoors in their chosen theme (est.). Needs: U8.
- [ ] **U8. Watch 10 people use Spine with a made-up project:** 3 owners, 3 estimators, 4 site staff.
  - Why: no outside user has been watched. Where: Mac for office tasks; paper pictures for phone tasks. Who: Owner runs it; Claude prepares the tasks.
  - Done when: 8 of 10 say the draft cost is not final, 8 of 10 say to ask an engineer about the D, and every place people got stuck is listed (est.). Needs: U1, U2, U3.
- [~] **U9. Remove the slow steps people hit.** Start with one "Start with" card, typed worker numbers, search in long lists and "same as accepted" on bills.
  - Why: 25 workers need 25 taps, and a new project offers no clear start. Where: `app.js`, `site.js`, `procure.js`, `bills.js`. Who: Claude.
  - Done when: 25 workers take 6 taps or fewer, and 8 of 10 new users pick a start within 30 seconds (est.). Needs: U8.
  - **24 Dec 2026:** worker numbers can be typed, and Procurement has a search. The start card and "same as accepted" are not done.

## 11. Parked

Do not start these until the stated result is in.

- [ ] **X1. Tally export, and access from outside the office network.**
  - Why: useful, but each adds work or security risk. Where: new export, `run.py`. Who: Claude. Done when: Owner reopens it with a written pass mark. Needs: P3 pass; U5 for outside access.
- [ ] **X2. Bigger AI for layouts, more floors, and one outside-AI test with made-up briefs.**
  - Why: better rules may be enough, and an outside test sends data off the Mac. Where: `planbook`, Design. Who: Owner decides; Claude builds. Done when: Owner says yes or no in writing, with a pass mark. Needs: G5 result.
- [ ] **X3. Other site AI and new areas:** work-stage photos, fault finder, Hindi/Marathi slips, helmet alerts, glasses, 360 walks, new states, and earthquake rating in the first product.
  - Why: each adds risk or work outside the first job. Where: `kaya`, `data/location`, `ratings.py`. Who: Owner decides. Done when: one item is reopened with its own test. Needs: P3 pass; an engineer's review for the earthquake rating.
