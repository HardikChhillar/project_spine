"""A quantity times a rate is rounded half-up to a whole paisa exactly once, per line. A total is the plain sum of its lines."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def paise(rupees: Decimal) -> int:
    return int((rupees * 100).to_integral_value(rounding=ROUND_HALF_UP))


def line_amount_paise(quantity: Decimal, rate_paise: int) -> int:
    return int((quantity * rate_paise).to_integral_value(rounding=ROUND_HALF_UP))


def percent(amount_paise: int, pct: Decimal) -> int:
    return int((amount_paise * pct / 100).to_integral_value(rounding=ROUND_HALF_UP))


def rupees(p: int) -> str:
    """123456050 -> 'Rs 12,34,560.50' (Indian grouping)."""
    whole, rest = divmod(abs(p), 100)
    s = str(whole)
    head, tail = s[:-3], s[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return f"{'-' if p < 0 else ''}Rs {','.join([*parts, tail])}.{rest:02d}"
