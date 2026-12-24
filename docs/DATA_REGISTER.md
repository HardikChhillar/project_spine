# Data register

One row for every data set that Spine uses or was trained on. Add a row **before** using anything new. "Can we sell with it?" is our reading, not legal advice.

| Data | Where in Spine | From | Licence or permission | Date | Used to train? | Can we sell with it? |
|---|---|---|---|---|---|---|
| ResPlan, 12,837 homes | `data/planbook/model.json` (totals only) | [m-agour/ResPlan](https://github.com/m-agour/ResPlan) | CC BY 4.0, credit needed | Read Dec 2026 | Yes, learned layouts | Probably. The listing sites are not named: lawyer to check |
| ResPlan, 10 homes | `data/samples/plans` | Same, test part | CC BY 4.0 | Dec 2026 | No, tests only | Same as above |
| PMAY model flats, sizes only | `data/samples/pmay-reference.json` | Government of India, PMAY(U) | Not stated | Dec 2026 | No | Ask |
| Maharashtra PWD rates | `data/rates/mh-ssr-2022-23.*` | State PWD | Not stated | **July 2022 prices** | No | Ask PWD |
| CPWD material prices and wages | `data/rates/material-prices.csv` | CPWD list | Not stated | See file | No | Ask CPWD |
| CPWD Plinth Area Rates | `data/budget/par-2025.json` | CPWD | "All rights reserved" | April 2025 | No | **Not without permission** |
| Owner's rate list, 452 rates | `data/rates/owner-dataset.json` | Owner's `dataset.csv` | Source unknown | **No date** | No | Owner must say where it came from |
| Building rules | `data/rules/in-mh-2020.json` | UDCPR-2020, copy of 29 Sep 2025 | Government rules | Read 22 Dec 2026 | No | Probably. Architect must check the numbers |
| Measuring and site rules | `data/rules/rulebook.json` | IS 1200 and SP 62:1997, in our own words | BIS copyright on the text | Dec 2026 | No | Ask BIS |
| Material energy and carbon | `data/ratings/materials.json` | IFC India database, 2017 | (c) IFC | Nov 2017 | No | **Not without permission** |
| Photo recognition model, CLIP ViT-B/16 | `data/models` (not in Git) | OpenAI | MIT | Dec 2026 | No, used as made | Yes |
| Product examples | `data/products/starter.json` | Makers' web pages, noted in the file | Facts and prices only | See file | No | Refresh prices first |

## Not used in the product
| Data | Why |
|---|---|
| AntPlan | CC BY-NC: non-commercial only. Its copy and the trial projects stay on this Mac, outside Git. The trial tool `tools/trial.py` still reads it |
| The owner's own drawing | Used to try the reader on this Mac. Not in Git and nothing was trained on it. No permission form yet |
