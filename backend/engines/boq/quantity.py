"""Turns one measurement row + its activity's formula into a signed quantity."""
from __future__ import annotations

from . import formula
from .models import Activity, Measurement, QuantityLine


# Work seen from above. Its third dimension is a thickness, not the height of an opening.
FLAT = {"slab", "foundation", "footing", "plinth", "concrete", "floor", "roof", "ceiling", "chajja", "external"}


class MeasurementError(ValueError):
    pass


class QuantityEngine:
    def compute(self, m: Measurement, a: Activity) -> QuantityLine:
        values = {"N": m.nos, "L": m.length, "B": m.breadth, "H": m.height, "D": m.dia_mm}
        needed = formula.validate(a.formula)
        absent = sorted(v for v in needed if values[v] is None)
        if absent:
            raise MeasurementError(f"{m.item_id}: formula {a.formula} needs {absent}, not provided")

        sides = m.sides or a.default_sides
        extra = ""
        if m.deduct:
            size = self._opening(m, a, needed)
            if size is not None and a.min_deduct_sqm is not None and size <= a.min_deduct_sqm + 1e-9:
                return QuantityLine(m.item_id, a.activity_id, a.unit, 0.0,
                                    f"opening {size:.2f} sqm, not over {a.min_deduct_sqm:g} sqm: not deducted")
            if size is not None and a.one_face_upto_sqm is not None:
                if size > a.one_face_upto_sqm + 1e-9:
                    extra = f"; over {a.one_face_upto_sqm:g} sqm, so add its jambs, soffit and sill as separate items"
                elif sides > 1:
                    sides, extra = 1, f"; not over {a.one_face_upto_sqm:g} sqm, so taken off one face only"

        qty = formula.evaluate(a.formula, values) * sides
        note = f"{a.formula} x sides {sides}"
        if m.deduct:
            qty = -qty
            note += " (deduction)" + extra
        return QuantityLine(m.item_id, a.activity_id, a.unit, round(qty, 4), note)

    @staticmethod
    def _opening(m: Measurement, a: Activity, needed: set) -> float | None:
        """Face area of one opening. A hole in flat work is length x breadth; in upright work it is length x height."""
        if m.length is None:
            return None
        if "B" in needed and "H" in needed:
            other = m.breadth if a.element_type in FLAT else m.height
        else:
            other = m.breadth if "B" in needed else m.height
        return None if other is None else m.length * other
