import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "engines"))

from boq.graph import ActivityGraph, GraphError  # noqa: E402
from boq.matcher import Matcher                   # noqa: E402
from boq.models import Measurement, Query         # noqa: E402
from boq.pipeline import BoqPipeline              # noqa: E402
from boq.repository import Catalog, load_measurements  # noqa: E402

DATA = ROOT / "data" / "catalog"


def write_edges(tmp, text):
    p = Path(tmp) / "edges.csv"
    p.write_text("src,relation,dst,note\n" + text)
    return p


class GraphLoading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = Catalog.load(DATA)
        cls.g = ActivityGraph.load(DATA / "edges.csv", cls.cat)

    def test_sample_graph_loads_and_is_acyclic(self):
        order = self.g.sequence_order()
        self.assertLess(order.index("ACT-003"), order.index("ACT-004"))   # footing before column
        self.assertLess(order.index("ACT-006"), order.index("ACT-009"))   # slab before masonry
        self.assertLess(order.index("ACT-009"), order.index("ACT-011"))   # masonry before plaster

    def test_cycle_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_edges(t, "ACT-001,precedes,ACT-002,\nACT-002,precedes,ACT-003,\nACT-003,precedes,ACT-001,\n")
            with self.assertRaises(GraphError) as ctx:
                ActivityGraph.load(p, self.cat)
            self.assertIn("cycle", str(ctx.exception))

    def test_all_problems_reported_together(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_edges(t, "ACT-001,flies_to,ACT-002,\nACT-001,precedes,ACT-999,\nACT-004,precedes,ACT-004,\n")
            with self.assertRaises(GraphError) as ctx:
                ActivityGraph.load(p, self.cat)
            self.assertEqual(len(ctx.exception.problems), 3)

    def test_symmetric_duplicate_detected(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_edges(t, "ACT-011,often_with,ACT-015,\nACT-015,often_with,ACT-011,\n")
            with self.assertRaises(GraphError):
                ActivityGraph.load(p, self.cat)

    def test_related_view(self):
        rel = self.g.related("ACT-011")
        self.assertIn("ACT-015", rel["often_with"])
        self.assertIn("ACT-009", rel["preceded_by"])
        self.assertEqual(rel["deducted_by"], {"ACT-016", "ACT-017"})        # door and window deduct from plaster
        self.assertIn("ACT-011", self.g.related("ACT-016")["deducts_from"])  # and the reverse view


class Completeness(unittest.TestCase):
    def test_missing_formwork_flagged(self):
        cat = Catalog.load(DATA)
        g = ActivityGraph.load(DATA / "edges.csv", cat)
        ms = [m for m in load_measurements(DATA / "measurements.csv") if m.item_id not in ("M08",)]
        rep = BoqPipeline(cat, graph=g).run(ms)
        self.assertTrue(any("ACT-008" in w for w in rep.warnings), rep.warnings)

    def test_full_sample_has_no_warnings(self):
        cat = Catalog.load(DATA)
        g = ActivityGraph.load(DATA / "edges.csv", cat)
        rep = BoqPipeline(cat, graph=g).run(load_measurements(DATA / "measurements.csv"))
        self.assertEqual(rep.warnings, [])


class GraphNeverPromotesToAuto(unittest.TestCase):
    def test_context_reorders_but_stays_review(self):
        cat = Catalog.load(DATA)
        g = ActivityGraph.load(DATA / "edges.csv", cat)
        m = Matcher(cat, graph=g)
        q = Query("wall", "sqm", "wall")  # vague on purpose
        plain = m.match(q)
        with_ctx = m.match(q, context=["ACT-009"])  # masonry just accepted -> plaster is a likely next item
        self.assertFalse(plain.status == "auto")
        self.assertFalse(with_ctx.status == "auto")

    def test_context_does_not_change_clear_matches(self):
        cat = Catalog.load(DATA)
        g = ActivityGraph.load(DATA / "edges.csv", cat)
        m = Matcher(cat, graph=g)
        q = Query("12mm cement plaster 1:6", "sqm", "wall")
        a, b = m.match(q), m.match(q, context=["ACT-001", "ACT-002"])
        self.assertEqual((a.status, a.activity_id), (b.status, b.activity_id))


if __name__ == "__main__":
    unittest.main()
