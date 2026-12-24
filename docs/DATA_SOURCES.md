# Where the design data comes from

| Data | Source | Used for | Terms |
|---|---|---|---|
| 10 flats (3 x 1 BHK, 4 x 2 BHK, 3 x 3 BHK) in `data/samples/plans` | [ResPlan](https://github.com/m-agour/ResPlan), test split. South Asian property listings; the country of each plan is not given | Testing the sketch reader | CC BY 4.0, credit "The ResPlan Authors" |
| 3 reference flats, `pmay-reference.json` | [PMAY model designs](https://pmay-urban.gov.in/material/component4/1_2_%20Model%20DU%20Design%20(1).pdf) | Real Indian room sizes to compare with | Sizes only; drawings not copied |
| 12,837 homes, as totals only, in `data/planbook/model.json` | ResPlan, training split | Learned layouts | CC BY 4.0. See `data/planbook/NOTICE.md` |
| Building rules | [UDCPR-2020, copy dated 29 Sep 2025](https://cdnbbsr.s3waas.gov.in/s3524e7ce0a1c6e07eab12cfa2ff7d8865/uploads/2025/09/20250929811182561.pdf) | Room checks, margins, FSI | Unverified until an architect confirms |
| Rates, 787 building items | [Maharashtra PWD SSR 2022-23](https://cdnbbsr.s3waas.gov.in/s3ea80421fc06a2ed5c7adc1018e0026df/uploads/2025/07/202507031303590066.pdf) | Official rates | In force from 25 July 2022, GST excluded |

## Real sketch and final plan pairs
None were found for Indian homes that can be freely downloaded. Leads:
- [Sketch2BIM](https://arxiv.org/pdf/2510.20838) tested ten hand-drawn sketches. The authors share the data on request.
- [Building Plan Drawing](https://universe.roboflow.com/a-oy0t9/building-plan-drawing), 98 images marked CC BY 4.0. Not opened; it may not be hand-drawn.
- [TUM floor plan patches](https://mediatum.ub.tum.de/1766395) lists hand-drawn plans, cut into small tiles. The page could not be read, so the licence is unknown.

So the tests use real layouts with synthetic pen lines. **Best next step:** trace 5 of the flats above by hand on paper and photograph them. That makes real pairs, with a known answer.

## Sketch reader results (23 Dec 2026)
Synthetic sketches in three styles, scale given, no corrections by a person.

| Set | Rooms closed before | Rooms closed after |
|---|---|---|
| 10 flats used while improving it | 35 of 189 | 106 of 189 |
| 10 other flats, never used for tuning | not measured | 119 of 186 |

## Adding a state
1. Building rules: `data/rules/<id>.json`, each rule with its clause.
2. Place file: `data/location/in-<code>.json` with authorities, margins, FSI and the rate book.
3. Rate book: `data/rates/<book>.csv` and `.json`, with area additions and checked links to activities.

## Early budget
`data/budget/par-2025.json`: some figures from CPWD Plinth Area Rates 2025 (Delhi, 1 April 2025 = 100). The publication says "all rights reserved": ask CPWD before commercial use. Typed from the PDF, Unverified.

Every data set with its licence: `docs/DATA_REGISTER.md`.
