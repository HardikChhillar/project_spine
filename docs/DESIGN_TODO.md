# Design phase: from a rough drawing and a few words to a plan and BOQ

## The idea
AI reads and proposes. Python draws, measures and checks. A person approves.
The AI never writes coordinates, areas, rates or structural sizes, because it gets numbers wrong.

    rough sketch + prompt -> brief form -> 2-3 layouts -> edit by words -> rule check -> approve -> BOQ, time, 3D

## Done (December 2026)
- [x] Design engine moved in, with its 150 tests. Versions are saved and can be brought back.
- [x] Place and plot: Maharashtra authorities, margins, basic FSI, areas outside UDCPR blocked.
- [x] Brief in English or common Hinglish, up to 3 layouts for 1, 2 and 3 BHK, 2D and 3D, DXF and IFC.
- [x] Edits by words for room size, with the window widened when the light rule needs it.
- [x] Edit on the drawing: walls (also slanted), corners, doors, windows, furniture, exact sizes, new and removed walls, balcony, mirror, turn, height. Undo, then save as a version.
- [x] Chat that draws the first plan and changes it. Read by fixed rules first, then by qwen3:4b on this computer.
- [x] Sketch upload, one known length, fix walls and names over the picture, then make the plan.
- [x] Quantities to BOQ, official PWD rates with the area and floor addition.

## To do next
- [ ] Test on 5 to 10 real hand sketches and improve the reader.
- [ ] Layouts that start with attached bathrooms or an L shape. Curved walls. More floors.
- [x] Stairs (dog-legged, straight, L-shaped, spiral) and a lift. Stairs go to the BOQ without their steel; the lift and the spiral stair itself need a quote.
- [ ] Greater Mumbai's DCPR 2034. Then Lonavala, MIDC and NAINA.
- [ ] Market rates: dated supplier quotes per city, shown beside the official rate.
- [ ] Finishes table per room, so tile and paint choices change the BOQ.
- [ ] Building concept (many floors, penthouse, pool, basements): removed for now, code kept in `_legacy/building_concept/`.
- [ ] Whole-building BOQ, a drawn penthouse plan, and more than 2 flats a floor.
- [ ] Column grid suggestion. An engineer designs and signs the structure.
- [ ] Vastu as optional advice, kept apart from legal rules.
- [ ] Second state: rules, place file and rate book.

## Where AI helps in planning the whole project
| Stage | AI does | Never left to AI |
|---|---|---|
| Brief | Turns words into the form, asks what is missing | Plot size, legal limits |
| Client's BOQ | Suggests which work a line is | The rate |
| Schedule | Suggests the order of work, spots missing steps | Durations: these come from quantity / output |
| Site | Reads photos and daily notes, flags delays | Measured progress for payment |
| Questions | Answers from project papers, with the source | Contract or safety decisions |

## Needed from you
1. Trace 5 flats by hand and photograph them, or share old sketches with their final plans.
2. An architect to check the Maharashtra rules, and a quantity surveyor to check the rate links.
3. Recent supplier quotes with date and city.

## Interior
- [x] Choose tiles, paint, WC, basin, tap, sink, fan and lights for each room, from a starter list, a product link or by typing.
- [x] Each choice gets its own BOQ line: description, quantity, built-up rate, source and date. 3D view of a room or the whole flat.
- [ ] Doors, windows, wardrobes, modular kitchen, false ceiling, curtains and switches.
- [ ] Dealer quotes next to the MRP, and a warning when a price is old.
