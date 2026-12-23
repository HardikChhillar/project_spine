import csv
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "engines"))

from boq import formula                                   # noqa: E402
from boq.matcher import Matcher                           # noqa: E402
from boq.models import Measurement, Query                 # noqa: E402
from boq.pipeline import BoqPipeline                      # noqa: E402
from boq.quantity import MeasurementError, QuantityEngine  # noqa: E402
from boq.repository import Catalog, DataValidationError, load_measurements  # noqa: E402
from boq.specs import extract_specs                       # noqa: E402

DATA = ROOT / "data" / "catalog"


class FormulaSafety(unittest.TestCase):
    def test_basic(self):
        self.assertAlmostEqual(formula.evaluate("N*L*B*H", dict(N=2, L=3, B=0.2, H=1)), 1.2)

    def test_rejects_code_injection(self):
        for bad in ("__import__('os').system('x')", "L.real", "open('f')", "L if 1 else 2", "'a'*3"):
            with self.assertRaises(formula.FormulaError):
                formula.validate(bad)


class QuantityRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog.load(DATA)
        cls.eng = QuantityEngine()

    def test_brick_wall_with_door_deduction(self):
        a = self.cat.activities["ACT-009"]
        wall = Measurement("w", "x", "cum", nos=1, length=10, breadth=0.23, height=3)
        door = Measurement("d", "x", "cum", nos=1, length=1, breadth=0.23, height=2.1, deduct=True)
        net = self.eng.compute(wall, a).quantity + self.eng.compute(door, a).quantity
        self.assertAlmostEqual(net, 6.417, places=3)

    def test_plaster_both_sides_and_threshold(self):
        a = self.cat.activities["ACT-011"]
        wall = Measurement("w", "x", "sqm", length=10, height=3, sides=2)
        door = Measurement("d", "x", "sqm", length=1, height=2.1, sides=2, deduct=True)
        small = Measurement("s", "x", "sqm", length=0.5, height=0.5, sides=2, deduct=True)
        self.assertAlmostEqual(self.eng.compute(wall, a).quantity + self.eng.compute(door, a).quantity, 57.9)  # Part 12 cl 3.8.1: one face only
        self.assertEqual(self.eng.compute(small, a).quantity, 0.0)

    def test_rebar_weight(self):
        a = self.cat.activities["ACT-007"]
        m = Measurement("r", "x", "kg", nos=16, length=3.2, dia_mm=12)
        self.assertAlmostEqual(self.eng.compute(m, a).quantity, 45.455, places=2)

    def test_missing_dimension_is_an_error_not_a_guess(self):
        with self.assertRaises(MeasurementError):
            self.eng.compute(Measurement("m", "x", "cum", length=2), self.cat.activities["ACT-009"])


class MatcherRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog.load(DATA)
        cls.m = Matcher(cls.cat)

    def test_unit_filter(self):
        r = self.m.match(Query("9 inch brick wall 1:6", "sqm", "wall"))
        self.assertNotEqual(r.activity_id, "ACT-009")  # ACT-009 is cum

    def test_ratio_conflict_rejects(self):
        r = self.m.match(Query("12mm cement plaster 1:4", "sqm", "wall"))
        self.assertEqual(r.activity_id, "ACT-170")
        r = self.m.match(Query("12mm cement plaster 1:8", "sqm", "wall"))  # a mix that is not in the catalog
        self.assertNotIn(r.activity_id, ("ACT-011", "ACT-170"))
        self.assertFalse(r.accepted)

    def test_missing_spec_goes_to_human(self):
        r = self.m.match(Query("9 inch brick wall", "cum", "wall"))
        self.assertEqual(r.status, "review")

    def test_generic_phrase_does_not_auto_accept(self):
        r = self.m.match(Query("pipe 20 mm", "m"))
        self.assertEqual(r.activity_id, "ACT-019")
        self.assertFalse(r.accepted)

    def test_fuzzy_spelling_still_finds_activity(self):
        r = self.m.match(Query("jaali work 4.5 inch", "sqm"))
        self.assertEqual(r.activity_id, "ACT-048")

    def test_common_brick_phrase_is_reviewed_against_fly_ash_variant(self):
        r = self.m.match(Query("9 inch brick wall in cement mortar 1:6", "cum"))
        self.assertEqual(r.activity_id, "ACT-009")
        self.assertFalse(r.accepted)

    def test_thirteen_and_half_inch_spec(self):
        self.assertEqual(extract_specs("13.5 inch brick wall").thickness_mm, 345)

    def test_golden_set(self):
        with open(DATA / "golden_set.csv", newline="") as fh:
            rows = list(csv.DictReader(fh))
        top1 = top3 = wrong_auto = 0
        for r in rows:
            res = self.m.match(Query(r["description"], r["measure_as"], r["element_type"] or None))
            exp = r["expected_activity_id"]
            top1 += res.activity_id == exp
            top3 += exp in [c for c, _ in res.candidates]
            wrong_auto += res.accepted and res.activity_id != exp
        n = len(rows)
        print(f"\ngolden set: n={n} top1={top1/n:.0%} top3={top3/n:.0%} wrong_auto_accepts={wrong_auto}")
        self.assertEqual(wrong_auto, 0)
        self.assertGreaterEqual(top3 / n, 0.95)


class DataValidation(unittest.TestCase):
    def test_domains_are_filled_and_first_ids_kept(self):
        acts = Catalog.load(DATA).activities
        counts = Counter(a.domain for a in acts.values())
        self.assertGreaterEqual(len(acts), 266)
        self.assertGreaterEqual(min(counts.values()), 5, counts)
        self.assertEqual((acts["ACT-041"].unit, acts["ACT-054"].unit, acts["ACT-071"].unit), ("cum", "sqm", "nos"))
        self.assertFalse(any(a.verified for a in acts.values()))

    def test_no_wrong_automatic_match_in_any_phrase_set(self):
        import csv
        from boq.evaluate import evaluate
        catalog = Catalog.load(DATA)
        for name in ("golden_set", "golden_holdout", "golden_stress", "golden_is1200"):
            with open(DATA / f"{name}.csv", newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            matcher = Matcher(catalog)
            for r in rows:
                got = matcher.match(Query(r["description"], r["measure_as"], r["element_type"] or None))
                if got.status == "auto":
                    self.assertEqual(got.activity_id, r["expected_activity_id"], r["description"])

    def test_reports_all_problems_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            for f in ("activities.csv", "rates.csv", "materials.csv"):
                (Path(tmp) / f).write_text((DATA / f).read_text())
            p = Path(tmp) / "rates.csv"
            p.write_text(p.read_text().replace("RT-001,ACT-001,cum", "RT-001,ACT-001,sqm"))
            with self.assertRaises(DataValidationError) as ctx:
                Catalog.load(tmp)
            self.assertTrue(any("unit" in s for s in ctx.exception.problems))


class EndToEnd(unittest.TestCase):
    def test_sample_project(self):
        cat = Catalog.load(DATA)
        rep = BoqPipeline(cat, overrides={
            "M09": "ACT-009", "M10": "ACT-009",
        }).run(load_measurements(DATA / "measurements.csv"))
        boq = {l.activity_id: l for l in rep.boq}
        self.assertAlmostEqual(boq["ACT-009"].quantity, 6.417, places=3)
        self.assertAlmostEqual(boq["ACT-011"].quantity, 57.9, places=2)
        self.assertEqual([row.item_id for row in rep.review_queue], ["M11", "M23"])
        self.assertIn(("bricks", "nos"), rep.bom)

    def test_human_override_resolves_review(self):
        cat = Catalog.load(DATA)
        rep = BoqPipeline(cat, overrides={
            "M09": "ACT-009", "M10": "ACT-009", "M11": "ACT-010", "M23": "ACT-009",
        }).run(load_measurements(DATA / "measurements.csv"))
        self.assertEqual(rep.review_queue, [])

    def test_new_competing_masonry_activities_are_sent_for_review(self):
        rep = BoqPipeline(Catalog.load(DATA)).run(load_measurements(DATA / "measurements.csv"))
        self.assertEqual(
            {row.item_id for row in rep.review_queue},
            {"M09", "M10", "M11", "M23"},
        )


if __name__ == "__main__":
    unittest.main()
