"""Opening rules from IS 1200, and the rules shown on every activity sheet."""
import pytest

from backend.modules import boq, plan
from boq.models import Measurement
from boq.quantity import QuantityEngine
from tests.test_plan import drawn, mark  # noqa: F401


def cut(aid, length, other, sides=None, thick=None):
    act = boq.CATALOG.activities[aid]
    flat = "H" not in act.formula or act.element_type in ("slab", "footing")
    m = Measurement(item_id="D", description="opening", measure_as=act.unit, length=length, deduct=True, sides=sides,
                    breadth=other if flat else thick, height=thick if flat else other)
    return QuantityEngine().compute(m, act)


@pytest.mark.parametrize("aid,limit", [("ACT-170", .5), ("ACT-011", .5), ("ACT-015", .5), ("ACT-139", .4), ("ACT-220", .4), ("ACT-229", .4), ("ACT-200", .2), ("ACT-012", .2), ("ACT-150", .1), ("ACT-228", .3)])
def test_small_openings_are_not_deducted(aid, limit):
    assert cut(aid, 1, limit).quantity == 0
    assert cut(aid, 1, limit + .01).quantity < 0


def test_plaster_openings_come_off_one_face_up_to_three_sqm():
    assert cut("ACT-170", 1, 2.1, sides=2).quantity == pytest.approx(-2.1)
    assert cut("ACT-170", 1.5, 2, sides=2).quantity == pytest.approx(-3)  # exactly 3 is still the smaller group
    big = cut("ACT-170", 2, 2, sides=2)
    assert big.quantity == pytest.approx(-8) and "jambs" in big.note
    assert cut("ACT-170", 1, 2.1, sides=1).quantity == pytest.approx(-2.1)


def test_hole_in_a_slab_is_judged_by_its_area_not_its_thickness():
    assert cut("ACT-125", .3, .3, thick=.15).quantity == 0
    assert cut("ACT-125", 1, .5, thick=.15).quantity == pytest.approx(-.075)  # 1 x 0.15 thickness must not decide this
    assert cut("ACT-009", .3, .3, thick=.23).quantity == 0


def test_paint_factors_from_part_15():
    f = {"ACT-185": 1.2, "ACT-186": 1.3, "ACT-187": .8, "ACT-188": 1.8, "ACT-189": 1, "ACT-190": 1.1, "ACT-191": 1.5}
    for aid, k in f.items():
        m = Measurement(item_id="P", description="door", measure_as="sqm", length=1, height=2)
        assert QuantityEngine().compute(m, boq.CATALOG.activities[aid]).quantity == pytest.approx(2 * k)


def test_every_activity_shows_rules_and_new_ones_are_fully_priced():
    state = {**boq.EMPTY, "rev": 0}
    pre = boq.preview(state)
    for aid, act in boq.CATALOG.activities.items():
        s = plan.sheet(state, pre, aid)
        assert s["rules"]["measure"], aid
        promised = [r for r in s["rules"]["measure"] if r["auto"] and "not deducted" in r["text"]]
        if promised and act.min_deduct_sqm is not None:
            assert f"{act.min_deduct_sqm:g} m²" in " ".join(r["text"] for r in promised), aid
        assert bool(promised) == (act.min_deduct_sqm is not None), aid
        if int(aid[4:]) > 100:
            assert not s["unpriced"] and s["cost"][-1]["per_unit"] > 0, aid
            assert s["is_sample"]
    assert plan.sheet(state, pre, "ACT-125")["duration"]["wait"] == 7


def test_total_weight_items_cannot_be_drawn_as_a_length(drawn):  # noqa: F811
    c, u, *_ = drawn
    assert mark(c, u, activity_id="ACT-145").status_code == 400
