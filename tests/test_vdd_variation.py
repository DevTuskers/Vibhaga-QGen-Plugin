import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from vdd_variation import repeated_figures


def circle(x, y, radius, **kwargs):
    return dict(type="circle", center=[x, y], r=radius, **kwargs)


class VariationTests(unittest.TestCase):
    def repeats(self, first, second):
        return repeated_figures([("Q1", {"elements": first}), ("Q2.a", {"elements": second})])

    def test_ignores_labels_fitting_jitter_and_non_overlapping_paint_order(self):
        original = [circle(0, 0, 10), circle(32, 0, 5),
                    {"type": "text", "at": [12, 16], "value": "A"}]
        edited = [circle(124.1, 17, 10), circle(60, 17, 20),
                  {"type": "text", "at": [96, 57], "value": "Different"}]
        self.assertEqual(self.repeats(original, edited), [("Q1", "Q2.a")])

    def test_distinguishes_size_order_rotated_layout_added_mark_and_opaque_order(self):
        original = [circle(0, 0, 12), circle(45, 0, 6)]
        for variant in ([circle(0, 0, 6), circle(45, 0, 12)],
                        [circle(0, 0, 12), circle(0, 45, 6)],
                        [*original, {"type": "point", "at": [0, 0]}]):
            self.assertEqual(self.repeats(original, variant), [])
        layers = [circle(0, 0, 12, fill={"color": "#eeeeee"}),
                  circle(14, 0, 9, fill={"color": "#aaaaaa"})]
        self.assertEqual(self.repeats(layers, layers[::-1]), [])
        self.assertEqual(self.repeats(layers, [{**layers[1], "z": 1}, layers[0]]), [("Q1", "Q2.a")])

    def test_distinguishes_which_stroke_is_emphasised(self):
        first = [circle(0, 0, 18, stroke={"width": 4}), circle(0, 0, 10)]
        second = [circle(0, 0, 18), circle(0, 0, 10, stroke={"width": 4})]
        self.assertEqual(self.repeats(first, second), [])
