# Where model.json comes from

`model.json` holds counted statistics (room sizes, shapes, which rooms join, daylight, how often a bedroom has its own bath) from 12,837 homes of the **ResPlan** dataset:
Mohamed Abouagour and Eleftherios Garyfallidis, *ResPlan*, arXiv 2508.14006, https://github.com/m-agour/ResPlan. Licence: **CC BY 4.0**, which allows commercial use with credit. Changes made: only totals and averages were kept. No plan is stored here.

- **Still to check:** the plans were collected from property listings, and the authors do not name the websites. Ask a lawyer about this before selling Spine.
- ResPlan covers South Asia. It does not say which country or city each home is in, and it has no plot, north or road side.
- Furniture is not in the data. Spine places its own usual furniture.
- To switch learned layouts off: set `SPINE_PLANBOOK=off` before starting Spine.
- To train again: put `ResPlan.zip` and `split.json` in `data/training/resplan` (not in Git) and run
  `PYTHONPATH=backend/engines .venv/bin/python -m planbook.resplan data/training/resplan data/planbook/model.json`

Up to 24 December 2026 this file was made from AntPlan, which is for non-commercial use only. Nothing from AntPlan is left in it.
