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

    def test_disjoint_filled_circles_with_overlapping_boxes_can_swap_order(self):
        circles = [circle(0, 0, 10, fill={"color": "#aaaaaa"}),
                   circle(16, 16, 10, fill={"color": "#cccccc"})]
        self.assertEqual(self.repeats(circles, circles[::-1]), [("Q1", "Q2.a")])

    def test_paint_order_counts_when_fill_reaches_only_the_stroke_band(self):
        rim = circle(0, 0, 10, stroke={"width": 6})
        disk = circle(22, 0, 10, fill={"color": "#cccccc"}, stroke={"width": 0})
        self.assertEqual(self.repeats([rim, disk], [disk, rim]), [])
        separate = {**disk, "center": [25, 0]}
        self.assertEqual(self.repeats([rim, separate], [separate, rim]), [("Q1", "Q2.a")])
        inside = {**disk, "center": [0, 0], "r": 5}
        self.assertEqual(self.repeats([rim, inside], [inside, rim]), [("Q1", "Q2.a")])

    def test_swapping_matching_stroke_bands_does_not_change_visible_geometry(self):
        first = circle(0, 0, 10, fill={"color": "#eeeeee"}, stroke={"width": 6, "color": "#234"})
        second = circle(24, 0, 10, fill={"color": "#aaaaaa"}, stroke={"width": 6, "color": "#223344"})
        self.assertEqual(self.repeats([first, second], [second, first]), [("Q1", "Q2.a")])
        different_stroke = {**second, "stroke": {"width": 6, "color": "#cc2200"}}
        self.assertEqual(self.repeats([first, different_stroke], [different_stroke, first]), [])

    def test_crossing_outlines_compare_resolved_paint(self):
        for first_color, second_color in (("red", "#f00"), ("RebeccaPurple", "#663399FF"),
                                          ("darkgrey", "darkgray"), ("RED", "#f00f")):
            with self.subTest(first_color=first_color, second_color=second_color):
                first = circle(0, 0, 10, stroke={"color": first_color})
                second = circle(13, 0, 10, stroke={"color": second_color})
                self.assertEqual(self.repeats([first, second], [second, first]), [("Q1", "Q2.a")])

    def test_zero_alpha_paint_cannot_change_circle_order(self):
        first = circle(0, 0, 10, stroke={"color": "red"})
        for color in ("#f000", "#FF000000", "transparent", "none"):
            with self.subTest(color=color):
                empty = circle(13, 0, 10, stroke={"color": color}, fill={"color": color})
                self.assertEqual(self.repeats([first, empty], [empty, first]), [("Q1", "Q2.a")])
                filled = {**empty, "fill": {"color": "blue"}}
                self.assertEqual(self.repeats([first, filled], [filled, first]), [])

    def test_fully_hidden_layer_does_not_make_a_new_diagram(self):
        cover = circle(0, 0, 50, fill={"color": "#aaaaaa"})
        hidden = circle(10, 9, 5)
        self.assertEqual(self.repeats([cover], [hidden, cover]), [("Q1", "Q2.a")])
        self.assertEqual(self.repeats([cover], [cover, {**hidden, "z": -1}]), [("Q1", "Q2.a")])
        self.assertEqual(self.repeats([cover], [cover, hidden]), [])
        self.assertEqual(self.repeats([cover], [circle(44, 0, 6), cover]), [])
        translucent = {**cover, "fill": {"color": "#aaaaaa", "opacity": 0.5}}
        self.assertEqual(self.repeats([translucent], [hidden, translucent]), [])
        alpha_hex = {**cover, "fill": {"color": "#aaaaaa80"}}
        self.assertEqual(self.repeats([alpha_hex], [hidden, alpha_hex]), [])
