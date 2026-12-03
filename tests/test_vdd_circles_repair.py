import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from vdd_circles_repair import build_circles_repair
from vdd_templates import TemplateError


class CirclesRepairTests(unittest.TestCase):
    def test_dense_figure_declares_budget_for_selected_elements(self):
        elements = [{"id": "Outline", "type": "circle", "center": [0, 0], "r": 55}]
        elements.extend({"id": f"Mark{i}", "type": "point", "at": [(i % 8 - 3.5) * 10, (i // 8 - 1.5) * 10]}
                        for i in range(32))
        elements.append({"id": "Hidden", "type": "point", "at": [0, 0], "when": 0})
        with tempfile.TemporaryDirectory() as work:
            files = self.build(elements=elements).write(work)
            result = subprocess.run(["node", TOOLS / "vdd-check.mjs", files["figure"],
                                     "--claims", files["claims"], "--medium", "english"],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("element budget raised to 33", result.stdout)

    def build(self, *, elements=None, observations=None, derivations=None):
        return build_circles_repair(
            figure_id="Q1",
            stem="Compare the traces.",
            elements=[{"id": "Outline", "type": "circle", "center": [0, 0], "r": 30}]
            if elements is None else elements,
            observations=[{"text": "The outline is complete"}] if observations is None else observations,
            derivations=[{"equation": "1 + 1 = 2"}] if derivations is None else derivations,
        )

    def test_selected_curve_is_required(self):
        elements = [
            {"id": "Outline", "type": "circle", "center": [0, 0], "r": 30,
             "when": {"at_least": [1, 2]}},
            {"id": "Mark", "type": "point", "at": [0, 0]},
        ]
        with self.assertRaisesRegex(TemplateError, "no selected circle, arc or traced curve"):
            self.build(elements=elements)
        elements[0]["when"]["at_least"] = [2, 2]
        self.assertEqual([e["id"] for e in self.build(elements=elements).doc["elements"]],
                         ["Outline", "Mark"])

    def test_selected_evidence_is_required(self):
        for overrides, error in (
            ({"observations": [{"text": "The outline is complete", "when": 0}]}, "no selected observation"),
            ({"derivations": [{"equation": "1 + 1 = 2", "when": 0}]}, "no selected derivation"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(TemplateError, error):
                self.build(**overrides)
