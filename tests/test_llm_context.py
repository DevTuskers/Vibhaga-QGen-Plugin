import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


TOOL = Path(__file__).resolve().parents[1] / "tools/llm-context.py"
SPEC = importlib.util.spec_from_file_location("llm_context", TOOL)
context = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(context)


class WriterContextTests(unittest.TestCase):
    def test_brief_drops_grounding_evidence_but_keeps_scope(self):
        fixture = ("sections (1):\n  2.1 Fractions\n  prerequisite comparing shares\n"
                   "    grounds: fixture-grounding\n"
                   "  hook R: convert a share\n    grounds: fixture-hook\n"
                   "examples/exercises/activities: 1 exercise set")
        with patch.object(context, "run_scope", return_value=fixture):
            self.assertEqual(context.brief("02", 6), "sections (1):\n  2.1 Fractions\n"
                             "  prerequisite comparing shares\n  hook R: convert a share")

    def test_section_projection_never_exposes_unlabelled_body_material(self):
        fixture = ("### 2.1 Fractions\n\nAn inline worked example starts here.\n\n"
                   "#### Quick task\n\nAn unrecognised exercise item.\n\n"
                   "### 2.2 Another section\n\nAn inline activity.")
        with patch.object(context, "run_scope", return_value=fixture):
            self.assertEqual(context.lesson_section("02", 6, "2.1"), "### 2.1 Fractions")
            with self.assertRaisesRegex(SystemExit, "no matching lesson heading"):
                context.lesson_section("02", 6, "2")

    def test_unnumbered_lesson_defaults_to_every_heading(self):
        brief = ("== card\nsections (2):\n  — Estimating (First)\n  — Rounding, then checking\n"
                 "vocabulary (1): — not a section\n  — nor this\n")
        self.assertEqual(context.default_sections(brief), ["Estimating (First)", "Rounding, then checking"])
        self.assertEqual(context.default_sections(brief.replace("— Est", "1.1 Est")), ["1.1"])

    def test_unnumbered_heading_is_projected_without_its_body(self):
        fixture = "### Estimating (First)\n\nAn inline worked example."
        with patch.object(context, "run_scope", return_value=fixture):
            self.assertEqual(context.lesson_section("02", 6, "Estimating (First)"), "### Estimating (First)")
            with self.assertRaisesRegex(SystemExit, "no matching lesson heading"):
                context.lesson_section("02", 6, "Estimating")

    def test_sections_split_numbers_but_keep_a_heading_with_a_comma(self):
        self.assertEqual(context.parse_sections("1.1, 1.2"), ["1.1", "1.2"])
        self.assertEqual(context.parse_sections(["1.1", "Rounding, then checking"]), ["1.1", "Rounding, then checking"])
        self.assertEqual(context.parse_sections(None), [])
