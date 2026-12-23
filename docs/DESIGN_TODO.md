# Design phase: from a rough drawing and a few words to a plan and BOQ

## The idea
AI reads and proposes. Python draws, measures and checks. A person approves.
The AI never writes coordinates, areas, rates or structural sizes, because it gets numbers wrong.

    rough sketch + prompt -> brief form -> 2-3 layouts -> edit by words -> rule check -> approve -> BOQ, time, 3D

## What already exists (older Spine folder, all Python)
- Reads a short brief ("3 BHK, separate kitchen, 40 x 30 ft") and lays out a flat with 1 to 4 bedrooms, 6 to 20 m a side.
- Edits by words ("make Bedroom 2 larger by 500 mm").
- Traces walls, openings and room names from PDF, DXF and pictures.
- Checks 8 rules from Maharashtra's UDCPR 2020 (unverified), and draws sheets, DXF and IFC files.

## To do, in order
### 1. Bring the design engine in
- [ ] Copy the geometry, rules, agents and sheets packages into `backend/engines`, with their tests.
- [ ] Save plan versions per project, so any earlier version can be restored.
- [ ] Done when: a typed brief gives a plan on screen in 2D and 3D.

### 2. Brief form
- [ ] Fields: plot size, north side, road side, floors, setbacks, rooms with sizes, budget, Vastu wishes, city rules to use.
- [ ] A prompt box that fills the form using the local AI. Missing facts become questions, never guesses.
- [ ] Done when: 20 sample briefs in English and Hinglish fill the form correctly, or ask.

### 3. Rough drawing to clean plan
- [ ] Upload a photo or scan. Straighten it, find walls, read room names.
- [ ] The person sets one known length. That fixes the scale.
- [ ] Show found walls over the photo, so wrong ones can be dragged or deleted.
- [ ] Done when: 10 real hand sketches each need under 5 minutes of correction.
- Risk: freehand sketches are much harder than printed plans. Test on real ones before promising this to clients.

### 4. Options and edits
- [ ] Give 2 or 3 layouts per brief, with area, rough cost and rule results side by side.
- [ ] Edit by words, limited to the selected room. Show what changed before accepting.
- [ ] Beyond flats: duplex, shop + house, small office.

### 5. Checks
- [ ] Your city's building rules. Only Maharashtra is started; each new city needs its document and a person to verify it.
- [ ] Vastu as optional advice, kept separate from legal rules.
- [ ] Structure: suggest a column grid only. An engineer designs and signs the structure.

### 6. Plan to BOQ
- [ ] Walls, floors, plaster, paint, doors and windows from the approved plan go to the measurement sheet.
- [ ] A finishes table (living room = vitrified tile, toilet = ceramic) assigns the activities.
- [ ] Changing the plan updates cost and time, and shows the difference.

## Where AI helps in planning the whole project
| Stage | AI does | Never left to AI |
|---|---|---|
| Brief | Turns words into the form, asks what is missing | Plot size, legal limits |
| Client's BOQ | Suggests which work a line is | The rate |
| Schedule | Suggests the order of work, spots missing steps | Durations: these come from quantity / output |
| Site | Reads photos and daily notes, flags delays | Measured progress for payment |
| Questions | Answers from project papers, with the source | Contract or safety decisions |

## Needed from you
1. 5 to 10 real rough sketches (photos are fine) and, if possible, the final plan of each.
2. The city or state you work in most, for the building rules.
3. Type of project to do first: flats, independent houses, interiors or shops.
