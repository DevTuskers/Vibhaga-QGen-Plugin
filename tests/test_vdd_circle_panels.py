import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from vdd_circle_panels import (
    build_circle_fold_test, build_circle_overlap_layers, build_circle_placement,
    build_circle_size_pattern, build_rim_match_panels,
)
from vdd_templates import BUILDERS, TemplateError


class CirclePanelTests(unittest.TestCase):
    def test_catalogue_builders_emit_claimed_geometry(self):
        circle = {"center": [0, 0], "r": 25}
        other = {"center": [75, 0], "r": 18}
        tile = {"center": [150, 0], "r": 22}
        cases = [
            (build_rim_match_panels, dict(reference=circle, candidates=[
                {**other, "body": {"r": 30, "fill": "#cccccc"}}, tile]),
             ["circle", "circle", "circle", "circle"]),
            (build_circle_fold_test, dict(outline=circle, creases=[
                {"points": [[-25, 0], [25, 0]], "dashed": True}], marks=[{"at": [0, 0]}]),
             ["circle", "line", "point"]),
            (build_circle_placement, dict(panels=[{"outline": circle, "marks": [{"at": [25, 0]}]},
                                                {"outline": other, "marks": [{"at": [75, 0]}]}]),
             ["circle", "point", "circle", "point"]),
            (build_circle_overlap_layers, dict(layers=[{**circle, "fill": "#cccccc"},
                {"center": [20, 0], "r": 18, "fill": "#888888"}]), ["circle", "circle"]),
            (build_circle_size_pattern, dict(sequence=[circle, other],
                vacancy={"points": [[130, -25], [180, -25], [180, 25], [130, 25]]},
                choices=[{**circle, "center": [40, 75]}, {**other, "center": [120, 75]}]),
             ["circle", "circle", "polygon", "circle", "circle"]),
        ]
        for builder, inputs, kinds in cases:
            with self.subTest(builder=builder.__name__):
                self.assertIs(BUILDERS[builder.__name__[6:]], builder)
                built = builder(figure_id="Q1", stem="Compare the pictured shapes.",
                                observations=[{"text": "The outlines are shown"}],
                                derivations=[{"equation": "1 + 1 = 2"}], **inputs)
                self.assertEqual([row["type"] for row in built.doc["elements"]], kinds)
                self.assertIn('describe "The outlines are shown"', built.claims)
                if builder is build_circle_overlap_layers:
                    self.assertEqual([row["fill"]["color"] for row in built.doc["elements"]],
                                     ["#cccccc", "#888888"])

    def test_overlap_refuses_disjoint_layers(self):
        with self.assertRaisesRegex(TemplateError, "crossing outlines"):
            build_circle_overlap_layers(layers=[{"center": [0, 0], "r": 10, "fill": "#cccccc"},
                                                {"center": [20, 0], "r": 10, "fill": "#888888"}])

    def test_overlap_requires_crossing_outlines_after_selection(self):
        layers = [{"center": [0, 0], "r": 10, "fill": "#cccccc"},
                  {"center": [40, 0], "r": 10, "fill": "#888888"},
                  {"center": [13, 0], "r": 10, "fill": "#bbbbbb", "when": {"at_least": [1, 2]}}]
        fields = dict(figure_id="Q1", stem="Compare the circular outlines.",
                      observations=[{"text": "The outlines are shown"}],
                      derivations=[{"equation": "1 + 1 = 2"}])
        with self.assertRaisesRegex(TemplateError, "crossing outlines"):
            build_circle_overlap_layers(layers=layers, **fields)
        layers[2]["when"]["at_least"][0] = 2
        self.assertEqual(len(build_circle_overlap_layers(layers=layers, **fields).doc["elements"]), 3)
