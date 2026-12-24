# UI and UX of Spine compared with the best construction apps

**Status:** 24 December 2026. All 31 supplied screenshots were viewed and the front-end code was read. No app was changed or run. **No rival was tried hands-on.** Rival facts come from help pages, store listings and review summaries.

**Tags**
- [opened]: the page was fetched and read through a summarising tool, so check exact wording before quoting it.
- [snippet]: seen only as a search summary.
- [vendor claim]: the maker's own statement.
- [Spine]: seen in a named screenshot or file.
- [judgement] / [estimate]: my own view or arithmetic.

Screenshot names (`ux_desk_01.png`, `ga.png`) are in the session scratchpad. Code paths start at the project folder. Tap counts come from code and screenshots, not from watching people.

## Overall verdict and ranked problems

### Takeaway
Spine covers more of the job, and is more honest inside each screen, than most rivals appear to be. It loses on who can reach it (one Mac), on use at site (phone, language, big buttons), and on showing people what to do next. The biggest problems are structural, not the sci-fi look.

### Cited Findings
Ranked by harm to the user [judgement]. Evidence is [Spine] unless a link is given.

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | **The app cannot be opened from a phone or a second computer.** The second person who must approve has to sit at the same Mac and sign in there. | `run.py` binds `127.0.0.1`. `backend/modules/phone.py` opens port 8101 for photos only. So `ux_phone_*.png` shows a narrow window, not something a site engineer can open today. | Add a small signed-in site page (daily report, receive, approve) on the local network, with encryption. Later, add safe remote access. |
| 2 | **A total built on placeholder rates looks exact on the first screen.** ₹ 16,44,06,046.99 has no warning beside it. 53 BOQ lines use placeholder rates. | `ux_desk_01.png`; `gc.png` ("53 BOQ lines with a placeholder rate"). `moneyPanel` in `frontend/js/budget.js` never receives the count; the warning sits lower, in `mission()` in `app.js`. | Show "about ₹ 16.4 crore, draft, 53 rates not set" everywhere until the rates are accepted. |
| 3 | **Errors inside a dialog appear behind it.** The message box is dimmed by the backdrop. | `gb.png`, 2nd picture ("Quote saved" dimmed behind New order). `ui.js` puts `#toast` in the page, while `dialog()` uses `showModal()` and `app.css` sets an 80% black backdrop. Bad for forms: "Enter the bill number" shows there too. | Put the message inside the open dialog, next to the field. |
| 4 | **Approvals are hard to find.** No count in the menu, no message to the approver, and the card sits below the tower, the trade flow and the work list on a 4048 px page (5288 px on phone). | Order of panels in `mission()`, `app.js`. | "Waiting for you" as the first panel, with a count in the menu. |
| 5 | **Phone menu hides most sections and wastes the screen.** About 3.5 of 13 items show. The strip is about 154 px tall, and about 276 px on Bills. The current section can be off-screen. | `ux_phone_01.png`, `ux_phone_10.png`; from `ux_phone_05.png` on, no item is visibly selected. `.shell` has `min-height:100vh`, so short pages probably stretch the menu row. | Four bottom buttons plus More. |
| 6 | **Small buttons at site.** Schedule 113 of 113 and Site 40 of 40 controls are under 44 px. Procurement has 81 of 88 under 24 px. | Supplied measurements. `button.small` in `app.css` (3 px padding, 12 px text). | 48 px targets on touch screens. |
| 7 | **No Hindi or Marathi screens.** Only typed questions and plan requests accept Hindi. | `index.html` has `lang="en"`; no translation file was found; `phone.html` is English only. | Translate the site screens first. |
| 8 | **No clear first step.** A new project shows a mostly empty Mission Control. Three ways to start (budget, idea, drawing) are never offered side by side. | `newProject()` and `mission()` in `app.js`. | A "Start with" card with three choices. |
| 9 | **The approver does not see the price check.** The order card shows ₹365 per bag. The guide price of ₹257.80 (42% lower) and the second quote are on other tabs. | `gb.png` 1st and 3rd pictures; `ga.png` 3rd; `orders()` in `procure.js`. | Put guide price, other quotes and budget effect on the approval card. |
| 10 | **Long lists without search.** Procurement materials, Work done, Audit log, Photos and the "Where" list of the daily report. | `ga.png` 3rd picture; `buy()` in `procure.js`; `rows()` in `progress.js`; `log()` in `app.js`. | One search box and trade filter, using the pattern already in Activity sheets. |
| 11 | **Schedule looks healthy when it is not.** 5,198 working days with a green "0, nothing behind plan". That is about 16 to 17 years at six days a week [estimate]. | `ux_desk_07.png`; `top()` in `schedule.js`. | Grey "not known yet" until a start date is set, and warn that one gang per stage is assumed. |
| 12 | **Two totals and two percentages on one page.** BOQ ₹16.44 crore against ₹16.78 crore; 0.6% against 0.7% done. | `ux_desk_01.png`, `tower.png`. Likely reason for the money gap: `progress()` in `backend/modules/plan.py` leaves out deducted openings. | Use one base, or label the second "before openings are taken off". |
| 13 | **The assistant refused its own example question.** "What is the total cost?" gave six records and no answer. | `gd.png`, one recorded run. | Answer common questions straight from the record, without the AI. |
| 14 | **Back button and reload lose your place.** No address per section and one page title for all. | `let view = "mission"` in `app.js`; `index.html`. | Give each section an address and title. |

**What Spine already does well** [Spine]
- The daily report saves itself, shows "Saving…" and "Not saved", and has "Same as last report" (`site.js`).
- Delivery check gives three plain answers: item, quantity, condition (`site.js`).
- The bill check states the amount the order and the goods support (`gb.png`, `gc.png`).
- Undo exists for BOQ, drawing marks and plan edits; steps and refusals use plain words.
- The plan can be changed by chat, by drag, or by arrow keys (`design.js`, `edit.js`).
- Empty screens usually say what to do and link to it.

### Inferences
- Fixing 2, 3, 4, 5 and 11 is mostly front-end work and would change how trustworthy the app feels [judgement].
- Item 1 decides whether Spine is a tool for one office or for a team.

### Gaps
- No usage data and no user sessions exist, so the ranking is expert review only.

## First impression and structure: is it clear what to do first, and is a flat menu of 13 right?

### Takeaway
On a desktop, 13 items in a left list is workable. The trouble is that it does not follow roles, shows no waiting work, and collapses badly on a phone. Leaders lead with "your open items", favourites, or job-first menus.

### Cited Findings
**Spine**
- The menu follows the order of a project, plus Assistant, Audit log and Team, with no groups, icons, counts or role filter — [Spine] `VIEWS` in `frontend/js/app.js`, `ux_desk_01.png`.
- Roles exist in the server but every role sees the same 13 items — [Spine] `CAN` in `backend/core/auth.py`, `render()` in `app.js`.
- Mission Control order: Today on site, Safety, Money, 3D building, trade flow, work list, then BOQ total and stages, then approvals and next steps, then activity — [Spine] `mission()` and `progress.js`.
- With a new project, "Next for the BOQ" and "Open Takeoff & BOQ" do give one next step, but Budget and Design are not offered as equal starts — [Spine] `app.js`.
- Takeoff has up to 7 tabs, and Site has 7. "Colab report" sits beside daily tasks although it needs a Google notebook and a graphics setting — [Spine] `ux_desk_05.png`, `ux_desk_09.png`, `gd.png`.

**Evidence on menus**
- A left menu on desktop can hold as many top items as needed, and the left side is well scanned — [NN/g, vertical navigation](https://www.nngroup.com/articles/vertical-nav/) [snippet].
- Do not put essential content behind sideways scrolling, because some people never find it; swiping should not be the main navigation (2014) — [NN/g, horizontal scrolling](https://www.nngroup.com/articles/horizontal-scrolling/) [opened].
- Hidden menus cut discovery, though less on phones than on desktops; a mix of visible and hidden items did better — [NN/g, hamburger menus](https://www.nngroup.com/articles/hamburger-menus/) [snippet].

**How leaders arrange it**

| App | Navigation and first screen | Tag |
|---|---|---|
| Procore | "My Open Items" on the project page lists what needs your action, filtered by type and due date — [Procore](https://support.procore.com/products/online/user-guide/project-level/home-project/tutorials/view-my-open-items-from-the-project-overview-in-the-projects-home-page) | [opened] |
| Procore | Up to ten favourite tools in the top bar — [Procore](https://support.procore.com/products/online/user-guide/project-level/home-project/tutorials/add-favorites-to-the-project-tools-menu). Tools are grouped by discipline and shown only if you have access (older guide) — [Procore](https://support.procore.com/getting-started-with-procore/login-and-account-management/tutorials/navigate-procores-tools) | [snippet] |
| Buildertrend, phone | Job picker at the top, bell for alerts, search, and a Quick Add menu for photo, daily log or task — [Buildertrend](https://buildertrend.com/help-article/introduction-to-mobile-navigation/) | [opened] |
| Buildertrend, phone | Daily Logs open from the bottom of the screen — [Buildertrend](https://buildertrend.com/help-article/daily-logs-on-mobile/) | [opened] |
| Autodesk | The phone app is now listed as "Autodesk Forma"; it lists daily reports, forms and shortcuts for common field actions — [App Store](https://apps.apple.com/us/app/id498795789) | [snippet], [vendor claim] |
| Snaptrude | Four modes: Program, Design Canvas, Present, BIM — [Snaptrude](https://www.snaptrude.com/llms.txt) | [snippet], [vendor claim] |
| Maket | Chat asks for floors, area, shape and rooms; the plan can then be edited by chat or by hand — [Maket help](https://intercom.help/maket-ai/en/articles/13611392-generating-a-new-floor-plan) | [snippet], [vendor claim] |
| Powerplay, Onsite | Phone apps for site records: attendance, materials, progress reports — [Powerplay](https://apps.apple.com/app/id1552606148), [Onsite](https://apps.apple.com/us/app/-/id6443621595) | [opened], [vendor claim] |

- Leaders are not easy by default. Capterra's Procore summary mentions layered menus that overwhelm new users and a steep learning curve — [Capterra](https://capterra.com/p/56250/Procore/reviews/) [snippet]. G2 reviewers raise the learning curve too, while others call it intuitive, with about 4.6 of 5 overall — [G2](https://www.g2.com/products/procore/reviews?page=2) [snippet].

### Inferences
**Suggested menu** [judgement]. Keep all 13 pages, but group them:

| Group | Pages |
|---|---|
| Home | Mission Control, with "Waiting for you" on top |
| Plan | Design, Interior, Safety & Carbon |
| Cost | Budget, Takeoff & BOQ |
| Build | Schedule, Site, Procurement |
| Close | Bills & Handover |
| Bottom | Assistant (also a button on every page), Audit log, Team |

- A site engineer should land on Site, an estimator on Takeoff, an accountant on Bills. Hide nothing: put the rest under "All sections".
- "Colab report" should move under Photos as "Check many photos".

### Gaps
- Fieldwire's and Autodesk's current web home pages could not be confirmed.
- No card sort or tree test exists for the suggested groups. Test before building.

## Task flows: how many steps, and where do they break?

### Takeaway
The core flows are short on paper. They break at handovers: first vendor, second approver, one-by-one worker counts, and a total that still needs rates.

### Cited Findings
Counts are the shortest path I found in the code [estimate]. A "click" excludes typing and file-picker clicks.

| Task | Steps in Spine | Count | Where it breaks |
|---|---|---|---|
| New project to first BOQ total, CAD PDF | New project, Create, Open Takeoff, Upload PDF, Read all floors, Read pages, Add floors to the BOQ | 7 clicks + name + file | The total appears before rates are set. Reaching a real estimate then needs "Use official rates where they match" and one dialog for each line left. Pages without CAD layers fall back to hand marking (`floors.js`, `boq.js`). |
| Same, from an idea | New project, Create, Design, Design with AI tab, Send, Save this plan, Send to BOQ | 7 clicks + 1 sentence | A new project opens on "Place & plot" first (`design.js`). |
| Set the scale | Best: "Use the exact scale" | 1 click a page | Offered only when the drawing proves it. |
| Set the scale by hand | Set scale, first point, second point, type metres, Set scale | 4 clicks + 1 entry a page | Metres only, no typed ratio such as 1:100, no check on a second length. Tools are greyed with the reason only in a hover tip, which touch users never see (`boq.js`). |
| Daily report, smallest | Fill the daily report, Add work, type quantity, Submit | 3 clicks + 1 entry | Submit has no summary first. |
| Daily report, 3 works and 25 workers | Open, 25 plus-taps, 3 works with place and kind, weather, Submit | about 38 taps + 3 entries | **Workers can only be added one tap at a time.** The number is not a field (`men()` in `site.js`). "Same as last report" helps from day two. |
| Receive a delivery, typed | Site, Receive material, type slip and count, Check, Save | 4 clicks + 2 entries | The first open order is chosen for you, so a wrong order is easy to miss (`receive()`). With slip and material photos add about 2 clicks and 2 file picks. |
| Quote to approved order | Procurement, Quotes, Add a quote, Save; What to buy, tick, Make an order, Ask for approval; sign out, second sign-in, Procurement, Orders, Approve | about 13 clicks + sign-in | First vendor breaks the flow: after saving the vendor, the quote form does not come back. A wrong quote cannot be edited or deleted in the screen, only replaced by a newer one (`procure.js`). |
| Bill to approval | Bills, Enter a bill, Check, Save, Ask, Ask in dialog; second person signs in, Bills, Approve | about 9 clicks + sign-in + 3 entries | Bill quantities must be typed even when they equal what was accepted. |
| Ask for a plan | Design, tab 2 if new, type, Send | 3 clicks + 1 sentence | Needs size and number of rooms; the examples help. |

**Leaders, same tasks**
- Scale: Togal finds the written scale and asks you to confirm; by hand you mark two points, sheet by sheet — [Togal](https://help.togal.ai/how-to-setup-scale) [snippet; the page gave a 404 when opened].
- Scale: Kreo suggests a scale by AI, you press Apply, and changes recalculate all measurements — [Kreo](https://intercom.help/kreo-software-ltd/en/articles/5487476-scale-for-drawings) [snippet; the page gave a 404 when opened]. Spine warns before it recalculates, and its proof from grid distances is a real strength [judgement].
- Daily log: Procore lets you copy logs from one day to another, by section — [Procore Android](https://support.procore.com/procore-mobile-android/user-guide/daily-log-android/tutorials/copy-a-daily-log-android) [snippet].
- Daily log: Buildertrend fills the weather from the job address and keeps drafts, but only on the same device — [Buildertrend](https://buildertrend.com/help-article/daily-logs-on-mobile/) [opened].
- Approval: Procore routes by amount and by effect on the budget, and a rejection goes back with comments — [Procore](https://v2.support.procore.com/en-gb/product-manuals/workflows-company/tutorials/create-a-custom-workflow-template-for-commitments/) [snippet; page marked Beta].
- Approval: Buildertrend emails the approver when a bill is ready — [Buildertrend](https://buildertrend.com/help-article/bills-overview/) [snippet].

**Undo, search and feedback in Spine** [Spine]
- Undo: BOQ and Design, yes. Deliveries are crossed out with a reason, and reports are taken back with a reason. Both suit records.
- No undo: removing a work line from the daily report, or a photo from it.
- Search: only in the work lists of Takeoff and Activity sheets, and in "Jump to". "Jump to" finds sections and projects, not materials, bills or orders.
- Feedback: success messages vanish after 3.5 seconds and errors after 8 (`ui.js`).
- Reasons use the browser's plain `prompt()` box in Mission Control, Procurement, Bills and Site.

### Inferences
- Four small changes remove most of the friction: type worker numbers, resume the quote after a new vendor, a "same as accepted" button on bills, and approval from another device [judgement].

### Gaps
- Rivals' click counts were not measured, so no claim is made that Spine is shorter.

## Site use: phone, one hand, sunlight, gloves, weak network, Hindi and Marathi

### Takeaway
This is Spine's weakest area and the rivals' strongest. The phone only sends photos over the same Wi-Fi. Fixing reach, language and button size matters more than changing the colours.

### Cited Findings
**How a phone reaches Spine today** [Spine] `backend/modules/phone.py`, `phone.html`, `site.js`
- A person presses "Use a phone or Meta glasses" on the Mac. A second small server opens on port 8101 with a secret link shown as a QR code.
- It lasts 10 hours and takes up to 400 photos. It accepts photos only: work, material or slip.
- The phone must be on the same Wi-Fi. Traffic is not encrypted, and the screen says so.
- One link is open at a time. A failed photo shows a message, but there is no retry button and no storage for later.
- The phone page itself is good: 16 px text and two very large buttons. It is English only and always dark.

**Target size**
- WCAG 2.2 AA (2.5.8) asks for 24 by 24 CSS px, with exceptions for spacing, equivalent controls and inline links. AAA (2.5.5) asks for 44 by 44 — [W3C](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) [opened].
- NN/g advises at least 1 cm by 1 cm, and larger for people on the move (2019) — [NN/g](https://www.nngroup.com/articles/touch-target-size/) [opened].
- Google advises 48 by 48 dp, about 9 mm, with 8 dp between — [Google](https://support.google.com/accessibility/android/answer/7101858) [snippet]. Apple's figure is 44 by 44 pt, seen only second-hand — [W3C working notes](https://www.w3.org/WAI/GL/mobile-a11y-tf/wiki/Proposed_SC_Target_Size) [snippet].
- So Procurement's 81 controls under 24 px are a **possible** AA failure: rows about 36 px apart may pass by the spacing rule. They still fail as site buttons [judgement].

**Gloves and handling**
- In a 2021 trial with 24 workers from construction and manufacturing, gloves were one of the most salient phone problems. Gloves stopped scrolling and typing, so people kept removing them. Phone readability was good, but text was small for some — [Flinders University](https://www.flinders.edu.au/content/dam/documents/research/aiti/imcrc-human-factors/staying_on_course.pdf) [opened, text extracted from the PDF].
- This was shipbuilding-style work in Australia. It is not an Indian building site.
- Bigger buttons will not fix gloves that do not work on the screen. Photo-first and few-tap flows will help more [judgement].

**Sunlight and dark mode**
- For normal vision, light mode tends to give better performance, most of all with small text. NN/g advises light as the default for the general public, with a dark option (2020) — [NN/g](https://www.nngroup.com/articles/dark-mode/) [opened].
- **The evidence for sunlight is weaker than people think.** In the 2017 study by Dobres and others, light mode won in the dark, but there was no significant difference in bright light — [NN/g on the study](https://www.nngroup.com/articles/dark-mode/) [opened]; [PubMed](https://pubmed.ncbi.nlm.nih.gov/28166901/) [snippet].
- A June 2026 paper tested phone displays with surrounds up to 2000 cd/m² and argues the screen can look dark against a bright scene. I could not read its results, and it does not appear to test dark against light text — [Graphics Interface 2026](https://cs.uwaterloo.ca/~dvogel/gi2026/papers/1075b.pdf) [snippet].
- My glare estimate, for a 600-nit screen reflecting 4.5% of the light [estimate]:

| Light | Dark theme, main text | Dark theme, grey text | Light theme, main text | Light theme, grey text |
|---|---|---|---|---|
| Office, 500 lux | 46:1 | 21:1 | 53:1 | 10:1 |
| Shade, 10,000 lux | 4.5:1 | **2.6:1** | 5.0:1 | 3.8:1 |
| Sun, 50,000 lux | 1.7:1 | 1.3:1 | 1.8:1 | 1.7:1 |

- Reading: a light theme helps a little on main text. The bigger gain is dropping small grey text. In full sun no theme rescues a weak screen.

**Language and reading**
- Powerplay lists ten languages, Hindi and Marathi included — [App Store](https://apps.apple.com/app/id1552606148) [opened]. Onsite's description claims Hindi and Marathi, though its store language field shows only English — [App Store](https://apps.apple.com/us/app/-/id6443621595) [opened], [vendor claim].
- Work with illiterate and semi-literate users in Bangalore (2007) found semi-abstract pictures plus voice were needed, and strongly preferred to text screens — [Microsoft Research](https://www.microsoft.com/en-us/research/?p=160568) [opened].
- A later study with over 70 subjects in India found text screens unusable for first-time low-literacy users and error-prone for literate beginners — [Medhi and others, 2011](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/ToCHI2711_Medhi.pdf) [snippet].
- Low-literacy users also found deep menus hard even without text. Simple lists are safer — [Microsoft Research](https://www.microsoft.com/en-us/research/project/uis-low-literate-users/) [snippet].

**Weak network**
- Fieldwire's Android and iOS apps work offline and sync later; signing in needs a connection — [Fieldwire](https://help.fieldwire.com/hc/en-us/articles/202631944) [snippet, vendor claim].
- Procore works offline only for items opened before; new actions wait for a connection — [Procore](https://support.procore.com/faq/can-i-use-procores-mobile-application-offline) [opened, vendor claim].
- Spine needs no internet on the Mac itself, which is a real benefit in a site office. Away from the Mac there is nothing [Spine].

### Inferences
**Smallest useful site version** [judgement]: one phone page with four large buttons (Photo, Workers, Received, Problem). It needs icon plus word in Hindi, Marathi and English, voice notes, and photos kept on the phone until sent.
- Its QR link should carry the name and rights of one person, not the owner's.
- Secure (HTTPS) pages are needed for most of the stronger phone features, such as offline storage and live camera, so plan the encryption first.

### Gaps
- No study was found that tests dark against light text on phones in real sunlight with construction workers.
- No independent test of Powerplay's or Onsite's offline use was found. Play Store reviews were not reachable.
- Literacy, phone models and light levels of Spine's own users are unknown.

## Trust: are placeholder rates, Unverified labels, AI guesses, errors and approvals shown honestly?

### Takeaway
Spine is honest in the small print and overconfident in the headline. Three headlines mislead today: the exact rupee total, the red earthquake D, and the green schedule.

### Cited Findings
| Item | What the user sees | Verdict [judgement] |
|---|---|---|
| BOQ total | Paise-exact in Mission Control, Budget and the Takeoff header, with no label there. BOQ & rates does say "not a real estimate yet" (`boq.js`) | **Misleading headline** |
| First estimate | ₹ 50,04,83,282.00, "likely between ₹ 40,03,86,626.00 and ₹ 60,05,79,938.00" (`ux_desk_02.png`) | Range is good; the precision is false |
| Budget against BOQ | ₹50.0 crore against ₹16.4 crore, a threefold gap, with no comment (`gd.png` 3rd). The code warns only when the BOQ is **above** the budget (`budget.js`) | Hides probable missing work |
| Earthquake D | Large glowing red D, "Severe earthquake damage expected", on the first screen and beside every plan (`ux_desk_01.png`, `ux_desk_03.png`) | **Alarming and too certain.** The page itself says the score ignores the earthquake zone and comes from a study in Himachal Pradesh (`ux_desk_06.png`) |
| Sustainability A | Green A, "83 of 100, part of it not known" | Too confident for a partial score |
| Schedule | Green 0 "nothing behind plan" with no start date (`ux_desk_07.png`) | False comfort |
| AI photo match | "Kaya thinks this is", with reasons; a person confirms (`site.js`) | Good |
| Photo findings | "55% sure at most" (`gd.png`) | Honest but hard to use. Try "Not sure, please look" |
| Assistant | Refuses when it cannot prove the answer, and shows records (`assistant.py`) | Safe design, poor on the simplest question |
| Approvals | The asker can never approve; a rejection needs a reason (`backend/core/approvals.py`) | Strong |
| Rejection | The box says "Reason?" and accepts blank, then the server refuses with "Write a reason" (`app.js`, `approvals.py`) | Small rough edge |
| Accepting placeholders at sign-off | Needs a tick: "I understand that some rates are still placeholders" (`boq.js`) | Good |

- Showing uncertainty costs little trust. Five experiments with 5,780 people found only a small drop, mostly when it was put in words — [van der Bles and others, PNAS 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7149229) [snippet; the article could not be opened]. A number range did less harm than words — [AI Impacts summary](https://blog.aiimpacts.org/p/paper-summary-the-effects-of-communicating) [snippet].

### Inferences
**Wording to use** [judgement]
- Total: "About ₹ 16.4 crore. Draft: 53 rates not set. Without GST." Show paise only inside the BOQ table, bills and orders.
- Share of value: "x% of this total comes from placeholder rates" is more useful than a line count.
- Earthquake: "Earthquake screening: needs an engineer's check", with an amber D inside the page and the three weak points as the next step. Do not hide a poor result: show it as a question for the engineer, not a verdict.
- Partial scores: grey or hatched badge until all parts are known.
- One shared set of four labels everywhere: **Placeholder**, **Unverified**, **AI guess**, **Checked by (name)**.

### Gaps
- No user was asked what the D, "Unverified" or "placeholder" means to them. This is worth testing first.
- The correctness of the rating method itself is outside this note.

## Accessibility: WCAG 2.2 AA review from the code

### Takeaway
Good basics: real buttons, labels, visible focus, strong text contrast. It cannot claim AA yet. The clearest failures are movement that cannot be paused, faint input borders, and messages lost behind dialogs.

### Cited Findings
All [Spine], from code, unless linked. "Likely" means a browser or screen-reader test must confirm it.

| Check | Finding | Status |
|---|---|---|
| Text contrast 1.4.3 | None under 4.5:1 in your measurement | Pass so far; glows and gradients unchecked |
| Control contrast 1.4.11 (AA, 3:1) | Input border `#1d3a5c` is 1.58:1 on the panel and 1.64:1 on the input [calculated]. W3C asks 3:1 when the border is the only sign of a field — [W3C](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) [opened] | **Likely fail** |
| Pause movement 2.2.2 (A) | Trade streams run without end and the tower turns by itself (`app.css`, `tower3d.js`). Dragging stops the turn; nothing stops the streams | **Fail** |
| Reduced motion | Respected in streams, scan line, tower and hologram | Pass |
| Messages 4.1.3 (AA) | `#toast` has the right role. During a dialog the rest of the page is inert, so the message is probably not announced — [web.dev on dialogs](https://web.dev/articles/baseline-in-action-dialog-popover) [snippet] | **Likely fail** in dialogs |
| Errors 3.3.1 (A) | Messages name the problem in words but are not tied to the field | Partly |
| Focus order 2.4.3 (A) | Pressing a menu item or tab rebuilds the page (`replaceChildren`), so keyboard focus is lost | **Likely fail** |
| Tabs pattern | `role="tab"` without arrow keys, tab panels or links to panels | Incomplete |
| Page title 2.4.2 (A) | Always "Spine" | Weak |
| Keyboard 2.1.1 (A) | Plan editing: arrow keys and R to turn. Takeoff drawing: mouse only, with typed measurements as the other way. Counting on a photo: pointer only, with typed counts as the other way | Partly |
| Drag 2.5.7 (AA) | Plan edits also have a panel with fields | Likely pass |
| Canvas alternatives 1.1.1 (A) | Plan has a room list. The takeoff canvas has only the name "Drawing". The tower has a work list beside it | Partly |
| Target size 2.5.8 (AA) | See Site use | Unclear; measure spacing |
| Language 3.1.1 and 3.1.2 | English page is marked. Hindi replies in chat are not marked | Partly |
| Tables on phones | Procurement needs sideways scrolling; "To buy" is off-screen (`ux_phone_08.png`). Audit text is cut off inside its scroll box (`ux_phone_12.png`) | Allowed by the reflow rule for tables, but poor to use |
| Touch traps | The room and model canvases block page scrolling (`touch-action:none`), and Interior's view fills the phone width (`ux_phone_04.png`) | Risk |
| HTML | Export buttons are nested inside links (`boq.js`) | Fix |
| Small text | 11 px tags, and 45 pieces under 12 px in Mission Control | Not a WCAG failure, but poor at site |

### Inferences
- A cheap first pass would fix border colour, a pause button, messages in dialogs, focus after a page change, and page titles [judgement].

### Gaps
- **Not tested:** any screen reader (VoiceOver, TalkBack), real keyboard use, 200% text size, 400% zoom, text spacing, colour-blind views, high-contrast mode, real phones.
- The automatic contrast check does not cover glow, gradients, canvas or 3D.

## The sci-fi look: keep it, but where?

### Takeaway
Keep it. It gives Spine a memorable identity and suits Mission Control and 3D. For work screens, keep the shapes and lettering, and calm the light and motion. Offer a light "Site" theme as a one-tap choice and make it the default on phones.

### Cited Findings
**For the look**
- The owner asked for it, and it sets Spine apart from plain office-style tools [judgement].
- Text contrast is high: main text is 16:1 and grey text 7.8:1 on the panel [calculated from `app.css`].
- Some people with cloudy eyes, such as cataracts, read faster in dark mode, in a small old study — [NN/g](https://www.nngroup.com/articles/dark-mode/) [opened]. Dark also suits night work in an office.
- In bright light, lab evidence shows no clear loss from dark mode (see Site use).

**Against it**
- Most people read better in light mode, more so with small text, and Spine uses much 11 to 13 px text — [NN/g](https://www.nngroup.com/articles/dark-mode/) [opened]; `app.css`.
- Glow, brackets, moving streams and bright magenta compete with warnings. On the first screen the glowing D and A draw more attention than the day's task (`ux_desk_01.png`) [judgement].
- Magenta marks the chosen tab, the critical path, material boxes on photos and stairs on the plan. One colour with several meanings is weak [judgement].
- Mixed cues: the menu's chosen item is cyan, while chosen tabs are magenta (`ux_desk_03.png`).
- "Mission Control" and "Kaya Sight" sound good but explain nothing to a newcomer. Add plain subtitles [judgement].
- The white drawing on a dark page is a sharp jump in brightness (`ux_desk_05.png`) [judgement].

### Inferences
**A way to keep the character** [judgement]

| Layer | Mission Control, 3D, sign-in | Work screens, dark | Site theme, light |
|---|---|---|---|
| Glow and moving streams | Yes, with a pause | None | None |
| Corner brackets | Yes | On the main panel only | Yes, in dark teal |
| Letter-spaced SPINE, number font | Yes | Yes | Yes |
| Background grid | Yes | Very faint | None |
| Colour meaning | Cyan = action, amber = check, red = stop, green = done, magenta = chosen | Same | Same meanings, darker shades |

- Starting colours for the light theme, with contrast on white [calculated]: teal `#00687a` 6.4:1, plum `#9a0070` 8.1:1, amber-brown `#7a4a00` 7.5:1, border `#5b7593` 4.8:1. Ink `#0b1428` on `#f7fafc` is 17.5:1. The present cyan on white is only 1.6:1, so it cannot be reused for text.
- For the dark theme, border `#4b7099` gives about 3.6:1 and fixes the faint fields.
- Many colours are fixed in `app.css` and in canvas code, so first move them into named colour settings. A theme switch without this will leave dark patches.
- Remember the choice on each device, and also offer "Same as this device".

### Gaps
- No evidence was found on how Indian contractors react to this style. Test it as below.

## Winner per area, the 10 changes, and a cheap test plan

### Takeaway
Spine leads in honest checks and in linking plan, BOQ and site on one computer. Rivals lead in phone use, language, offline work and approvals between people. The first five changes would close the most painful gaps.

### Cited Findings
Verdicts are [judgement] from documents only, and could change after hands-on trials.

| Area | Winner | Why | What would change it |
|---|---|---|---|
| Finding your work | Procore | [My Open Items](https://support.procore.com/products/online/user-guide/project-level/home-project/tutorials/view-my-open-items-from-the-project-overview-in-the-projects-home-page) and favourites | Spine shows "Waiting for you" first, by role |
| First-day ease | No clear winner | Procore's [learning curve](https://capterra.com/p/56250/Procore/reviews/) is a known complaint; Spine is untested | A user test |
| Scale on CAD drawings | Spine, narrowly | One click, with proof from grid distances | A side-by-side test with Togal and Kreo |
| Takeoff canvas | Togal or Kreo, low confidence | Dedicated tools with documented AI scale and shortcuts; Spine has no pinch zoom or keyboard drawing | Same drawing, timed in each |
| Editing a plan by chat and hand | Tie with Maket | Both offer chat and hand editing; Spine adds cost and ratings beside the plan | Quality test on 10 briefs |
| Daily report on site | Powerplay (India) or Procore | Real phone apps; Spine has no phone form | A phone form in Hindi and Marathi |
| Offline at site | Fieldwire | Documented phone [offline use](https://help.fieldwire.com/hc/en-us/articles/202631944) | Spine keeps entries on the phone and sends later |
| Hindi and Marathi | Powerplay | [Listed languages](https://apps.apple.com/app/id1552606148) | Translated site screens, checked by native speakers |
| Checking deliveries and bills | Spine, low confidence | Clear three-part delivery check and supported amount | Hands-on trial of rivals' invoice matching |
| Approvals between people | Procore | Routing by amount and budget; Spine needs the same Mac | Approval from another device, with a message |
| Honesty about uncertainty | Spine, once the headlines are fixed | Unverified labels, refusals, second-person rule | Rivals' AI labels were not reviewed |
| Privacy | Spine | Runs on one Mac; rivals reviewed are cloud services | Remote access without care |

**The 10 most valuable changes, in order** [judgement]

| # | Change | Files | Check that it worked |
|---|---|---|---|
| 1 | Honest headline numbers: rounded, "Draft", count and share of placeholder rates, "not known yet" schedule, calmer earthquake wording | `budget.js`, `app.js`, `boq.js`, `safety.js`, `schedule.js` | No project total appears without its status. 8 of 10 testers say "not final" when shown the first screen |
| 2 | "Waiting for you" first on Mission Control and a count in the menu; guide price and other quotes on the card | `app.js`, `procure.js`, `bills.js`, `backend/modules/projects.py` | A waiting order is visible without scrolling at 1400x850 and 390x844 |
| 3 | Messages and field errors inside dialogs; own reason box in place of `prompt()` | `ui.js`, then `procure.js`, `bills.js`, `site.js`, `app.js` | 0 `prompt(` calls; every failed save shows its reason in the dialog |
| 4 | Phone menu: four bottom buttons plus More, and no stretched top strip | `app.js`, `app.css` | Fixed menus use at most 64 px at top and 72 px at bottom; every section within 2 taps |
| 5 | 48 px touch targets and 14 px smallest text on touch screens; cards in place of wide tables | `app.css`, `ui.js`, `procure.js`, `schedule.js` | 0 separate controls under 44 px and 0 text under 12 px on phone Site, Procurement and Schedule |
| 6 | Signed-in site page for another device: report, receive, approve, with encryption and saved-until-sent entries | `run.py`, `backend/modules/phone.py`, `phone.html`, `site.js`, `backend/core/auth.py` | A second person approves from another device; Wi-Fi off for 10 minutes loses 0 entries. Needs a security review |
| 7 | Hindi and Marathi for the site page, with icon plus word | `phone.html`, `site.js`, `kaya.js`, new word list | 100% of words on these screens translated and read by a native speaker |
| 8 | Light "Site" theme, named colours, fewer glows on work screens, pause for motion | `app.css`, `app.js`, `design.js`, `tower3d.js`, `boq.js` | All text at least 4.5:1 and borders 3:1 in both themes; one tap to switch; choice remembered |
| 9 | "Start with" card (budget, idea, drawing); menu groups; own start page for each role; address and title for each section | `app.js`, `index.html` | 8 of 10 new users pick the right start within 30 seconds; Back returns to the last section |
| 10 | Search and filters on long lists; typed worker count; quote form returns after a new vendor; "same as accepted" on bills; direct answers for common questions | `procure.js`, `progress.js`, `site.js`, `bills.js`, `assistant.py` | Find cement in 5 seconds; 25 workers in at most 6 taps; the assistant's own 5 examples all answered or clearly "no record" |

Do the accessibility quick fixes (border colour, focus after a page change) while touching the same files.

**Cheap test plan**

*Evidence for the size:* about 5 people find roughly 85% of problems in one group; with three or more different groups, use at least 3 from each (2000) — [NN/g](https://www.nngroup.com/articles/why-you-only-need-to-test-with-5-users/) [opened]. This finds problems. It does not prove success rates.

*Plan* [estimate: numbers and pass marks are mine]
- **People:** 10 in round one. 3 owners or contractors, 3 estimators or architects, 4 site engineers or supervisors. At least 4 prefer Hindi or Marathi, and at least 2 are over 50. None helped to build Spine.
- **Round two:** 6 new people after changes 1 to 5.
- **Place:** office tasks on the Mac. Site tasks outdoors around noon on a cheap Android phone, one hand, once with the gloves they really use. Until change 6 exists, use a paper or static picture version for phone tasks.
- **Time:** about 45 minutes each. One person runs it, one takes notes. Use a made-up project, never real client data.

| Task | Who | Pass mark |
|---|---|---|
| "Is this cost final?" on the first screen | All | 8 of 10 say no and say why |
| "What does this D mean, and what would you do?" | All | 8 of 10 say "ask the engineer"; none say "the building will fall" |
| New project to a first total from a drawing | Estimators | 3 of 3 without help, within 10 minutes |
| Set the scale on a page without proof | Estimators | 3 of 3, within 2% of the true length |
| Daily report with 25 workers and 2 works | Site | 3 of 4 without help, within 3 minutes |
| Receive 50 bags with 3 torn | Site | 4 of 4 record the damage |
| Find and approve an order, and say if the price is fair | Owners | 3 of 3 find it within 30 seconds; 3 of 3 mention the guide price |
| Read five labels at noon in both themes | Site | 5 of 5 labels each; record time and which theme they choose |
| Free opinion of the look, before and after the calm theme | All | No pass mark; record words used |

- After each task ask "How easy was that, 1 to 7?". Aim for an average of 5.5 or more.
- Stop and fix at once if anyone treats a draft total or a safety rating as final.

### Inferences
- Changes 1 to 5 need no new server design. 6 and 7 are larger, and they decide whether Spine can compete at site [judgement].
- Order matters: do not translate or theme screens that are about to be rearranged. Do 4 and 5 first [judgement].

### Gaps
- No rival was used hands-on, so verdicts on the takeoff canvas, delivery checks and bills are provisional.
- Rival pages can change. Several help pages blocked reading and are marked [snippet].
- Effort in days was not estimated, because no build history was reviewed.
