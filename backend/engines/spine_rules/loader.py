from __future__ import annotations

import json
from pathlib import Path

from spine_rules.model import Ruleset

DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "rules"


def load_ruleset(path: Path) -> Ruleset:
    return Ruleset.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_named(ruleset_id: str, directory: Path = DATA_DIR) -> Ruleset:
    return load_ruleset(directory / f"{ruleset_id}.json")
