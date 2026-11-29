import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tools import stem_quality as sq


class StemQualityTests(unittest.TestCase):
    def test_math_numbers_tables_and_lists_do_not_hide_reskins(self):
        prefix = "Nima uses the workshop log to compare what each container holds."
        first = prefix + "\n\n$3x$ and 15 litres.\n\n| A | B |\n| --- | --- |\n| 4 | 15 |"
        second = prefix + "\n\n$7y$ and 27 litres.\n\nC | D\n--- | ---\nNone | Full"
        second += "\n\n- Recorded values: $26$ and $87$.\n\n$$\n\\frac{55}{67}\n$$"
        rows = sq.stems({"questions": [{"stem": first}, {"stem": second}]})
        self.assertEqual(rows[0].words, rows[1].words)
        self.assertEqual(sq.scenario_findings(rows), ["FAIL Q1 / Q2: scenario similarity 1.000 >= 0.85"])

    def test_distinct_stories_can_share_a_chain_or_task(self):
        first = "The theatre arranges lamps so every bay on its stage gets the same light. Find the spacing."
        second = "Railway staff schedule evenly spaced inspections along the line to detect wear. Find the spacing."
        self.assertEqual(sq.scenario_findings(sq.stems({"questions": [{"stem": first}, {"stem": second}]})), [])
        self.assertEqual(sq.scenario_findings([]), [])

    def test_depth_floor_increases_every_grade_and_applies_at_boundary(self):
        floors = sq.minimums(Path(__file__).resolve().parents[1] / "tools" / "description-depth.yaml")
        self.assertEqual(set(floors), set(range(6, 12)))
        for grade, floor in floors.items():
            with self.subTest(grade=grade):
                if grade > 6:
                    self.assertGreater(floor, floors[grade - 1])
                self.assertEqual(sq.depth_findings([sq.Stem(1, ("word",) * floor, 2)], grade), [])
                self.assertEqual(len(sq.depth_findings([sq.Stem(2, (), 0)], grade)), 1)
                self.assertEqual(len(sq.depth_findings([sq.Stem(1, ("word",) * (floor - 1), 2)], grade)), 1)

    def test_grade_eleven_needs_two_prose_paragraphs_not_just_words_and_data(self):
        first = ("The stage manager needs to know how far apart to hang the lamps. "
                 "She will place them at equal intervals along the front of the stage.")
        display = "\n\n| Total | Lamps |\n| --- | --- |\n| 40 | 11 |"
        [row] = sq.stems({"questions": [{"stem": first + display}]})
        self.assertGreaterEqual(len(row.words), sq.minimums()[11])
        self.assertEqual(row.paragraphs, 1)
        self.assertEqual(sq.depth_findings([row], 10), [])
        self.assertIn("needs at least two", sq.depth_findings([row], 11)[0])
        [row] = sq.stems({"questions": [{"stem": first + display + "\n\nFind the distance between lamps."}]})
        self.assertEqual(sq.depth_findings([row], 11), [])

    def test_nonmonotone_depth_config_refuses(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "depth.yaml"
            path.write_text("6: 15\n7: 16\n8: 20\n9: 20\n10: 23\n11: 29\n")
            with self.assertRaisesRegex(ValueError, "strictly increasing"):
                sq.minimums(path)

    def test_cli_combines_findings_and_fails(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "content.json"
            path.write_text(json.dumps({"questions": [
                {"n": i, "stem": f"Read the table with the value ${i}$."} for i in (3, 4)
            ]}))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sq.main([str(path), "--grade", "11"]), 1)
            self.assertIn("stem-quality: 2 stems · 1 similar pairs · 2 thin stems", out.getvalue())
