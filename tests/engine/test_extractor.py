import unittest
from unittest.mock import patch

import pymupdf as fitz

from boq.extractor import extract_region


def text_span(text: str, x: float, y: float) -> dict:
    return {
        "text": text,
        "bbox": [x - 2, y - 2, x + 2, y + 2],
        "cx": x,
        "cy": y,
    }


class RegionExtractionTests(unittest.TestCase):
    def setUp(self):
        self.doc = fitz.open()
        self.page = self.doc.new_page()
        self.addCleanup(self.doc.close)

    def test_area_text_outside_polygon_is_not_included_from_bounding_box(self):
        spans = [
            text_span("slab inside", 20, 20),
            text_span("unrelated 9 Nos", 80, 80),
        ]
        with patch("boq.extractor._collect_text_spans", return_value=spans):
            result = extract_region(
                self.page,
                [[0, 0], [100, 0], [0, 100]],
                "area",
                scale=0,
            )

        self.assertEqual(result["raw_text"], "slab inside")

    def test_count_uses_marker_replicas_not_text_inside_enclosing_box(self):
        spans = [
            text_span("4 Nos fixture", 20, 20),
            text_span("9 Nos unrelated", 100, 20),
        ]
        with patch("boq.extractor._collect_text_spans", return_value=spans):
            result = extract_region(
                self.page,
                [[20, 20], [180, 20]],
                "count",
                scale=0,
            )

        self.assertEqual(result["raw_text"], "4 Nos fixture")
        self.assertEqual(result["nos"], 1.0)

    def test_irregular_area_uses_polygon_area_instead_of_bounding_box_area(self):
        result = extract_region(
            self.page,
            [[0, 0], [4, 0], [0, 3]],
            "area",
            scale=1,
            preferred_unit="sqm",
        )

        self.assertEqual(result["length"], 6.0)
        self.assertEqual(result["breadth"], 1.0)

    def test_rectangular_area_keeps_its_side_dimensions(self):
        result = extract_region(
            self.page,
            [[0, 0], [4, 0], [4, 3], [0, 3]],
            "area",
            scale=1,
            preferred_unit="sqm",
        )

        self.assertEqual(result["length"], 4.0)
        self.assertEqual(result["breadth"], 3.0)


if __name__ == "__main__":
    unittest.main()


def test_shuttering_for_a_beam_is_formwork_not_concrete():
    import pymupdf
    from boq.extractor import extract_page_suggestions, generate_sample_drawing_pdf
    with pymupdf.open(stream=generate_sample_drawing_pdf(), filetype="pdf") as doc:
        found = extract_page_suggestions(doc[0], scale=0.0)["suggestions"]
    row = next(s for s in found if "shuttering" in s["description"])
    assert row["measure_as"] == "sqm" and row["element_type"] == "formwork"
