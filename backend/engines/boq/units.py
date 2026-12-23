"""One place that decides what a unit string means."""
_ALIASES = {
    "cum": "cum", "m3": "cum", "cu.m": "cum", "cubic metre": "cum",
    "sqm": "sqm", "m2": "sqm", "sq.m": "sqm", "square metre": "sqm",
    "m": "m", "rm": "m", "rmt": "m", "running metre": "m",
    "nos": "nos", "no": "nos", "each": "nos",
    "kg": "kg",
}


def normalize_unit(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key not in _ALIASES:
        raise ValueError(f"Unknown unit '{raw}'. Known: {sorted(set(_ALIASES.values()))}")
    return _ALIASES[key]
