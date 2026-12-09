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
