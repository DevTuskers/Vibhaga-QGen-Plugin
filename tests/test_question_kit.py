"""question-kit.py with a small made-up kit: no lesson text, no model, no network."""
import importlib.util
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
KIT = '''
from question_kit import Kit, leaf, question
kit = Kit(grade=7, lesson_key="L99", lesson_id="00000000-0000-4000-8000-000000000099", title="Made-up kit")
for name, band in (("add", "easy"), ("plus", "easy"), ("total", "easy")):
    kit.skill(name, band=band, source="none", space=[(a, b) for a in range(11, 16) for b in range(21, 26)],
              core=lambda a, b: [["sum", a, b]], truth=lambda a, b: [len(range(a)) + len(range(b))])
    for word in ("one", "two"):
        @kit.scene(name)
        def _(a, b, name=name, word=word):
            return question(f"{name} {word} ${a}$ ${b}$", f"එකතුව ${a}$ ${b}$", leaf("", "", [f"Add. ${a} + {b}$"],
                [f"එකතු කරමු. ${a} + {b}$"], f"${a + b}$", f"${a + b}$", level="R", check=f"{a} + {b} == {a + b}", ans=a + b + BUG))
'''


def load_tool():
    spec = importlib.util.spec_from_file_location("question_kit", ROOT / "tools" / "question-kit.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["question_kit"] = module
    spec.loader.exec_module(module)
    return module


def write_kit(folder, bug=0):
    folder.mkdir(exist_ok=True)
    path = folder / "kit.py"
    path.write_text(KIT.replace("BUG", str(bug)), encoding="utf-8")
    return path


def draw(tool, kit, run, seed, n=6):
    return tool.main(["draw", str(kit), "--n", str(n), "--seed", str(seed), "--run", str(run)])


def cores(run):
    return [json.dumps(c) for d in json.loads((run / "drawn.json").read_text()) for c in d["cores"]]


class QuestionKitTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        quiet = redirect_stdout(StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.tool, self.tmp = load_tool(), Path(folder.name)
        self.addCleanup(sys.modules.pop, "question_kit", None)

    def test_batch_has_no_repeat_and_two_per_skill(self):
        tool, tmp_path = self.tool, self.tmp
        kit = write_kit(tmp_path)
        self.assertTrue(draw(tool, kit, tmp_path / "r1", 1) == 0)
        found = cores(tmp_path / "r1")
        self.assertTrue(len(found) == len(set(found)) == 6)          # three skills share one fingerprint space
        rows = yaml.safe_load((tmp_path / "r1" / "content.yaml").read_text(encoding="utf-8"))["questions"]
        self.assertTrue([r["mechanic"] for r in rows[:3]] != [r["mechanic"] for r in rows[:1]] * 3)
        self.assertTrue(draw(tool, kit, tmp_path / "r2", 1, n=7) == 1)   # the cap is two per skill

    def test_same_seed_gives_same_questions(self):
        tool, tmp_path = self.tool, self.tmp
        kit = write_kit(tmp_path)
        draw(tool, kit, tmp_path / "a", 5)
        draw(tool, kit, tmp_path / "b", 5)
        self.assertTrue((tmp_path / "a/content.yaml").read_text() == (tmp_path / "b/content.yaml").read_text())

    def test_ledger_stops_repeats_until_the_space_is_empty(self):
        tool, tmp_path = self.tool, self.tmp
        kit, seen = write_kit(tmp_path), []
        for seed in range(1, 5):
            run = tmp_path / f"r{seed}"
            self.assertTrue(draw(tool, kit, run, seed) == 0)
            seen += cores(run)
            self.assertTrue(tool.main(["commit", str(kit), "--run", str(run), "--batch", f"b{seed}"]) == 0)
            self.assertTrue(tool.main(["commit", str(kit), "--run", str(run), "--batch", f"b{seed}"]) == 1)
        self.assertTrue(len(seen) == len(set(seen)) == 24)
        self.assertTrue(draw(tool, kit, tmp_path / "last", 9) == 1)       # one of the 25 is left

    def test_numbers_of_a_live_question_are_blocked(self):
        tool, tmp_path = self.tool, self.tmp
        kit = write_kit(tmp_path)
        (tmp_path / "live.json").write_text('[{"numbers": [11, 21, 99]}]')
        used = tool.Used(tmp_path)
        self.assertTrue(("sum", 11, 21) in used and ("sum", 11, 22) not in used)

    def test_numbers_come_from_the_bank_and_the_lessons(self):
        tool, tmp_path = self.tool, self.tmp
        self.assertEqual(tool.numbers_in(r"$1\,200$ steps, 3,500 m, 2.5 and 12, 13, 12"), [1200, 3500, 12, 13])
        lessons = tmp_path / "grade-09" / "lessons"
        lessons.mkdir(parents=True)
        (lessons / "01-Made-Up.md").write_text("![7](8.png)\nAdd 11 and 21.\n(1) 14 + 22\n", encoding="utf-8")
        (tmp_path / "bank.json").write_text('["Add 12 and 23.", "No numbers"]')
        kit, file = str(tmp_path / "kit.py"), str(lessons / "01-Made-Up.md")
        self.assertEqual(tool.main(["numbers", kit, "--bank", str(tmp_path / "bank.json"), "--lesson", file]), 0)
        self.assertEqual(json.loads((tmp_path / "live.json").read_text()), [{"numbers": [12, 23]}])
        self.assertEqual([r["numbers"] for r in json.loads((tmp_path / "textbook.json").read_text())], [[11, 21], [1, 14, 22]])
        tool.main(["numbers", kit, "--near", file])
        self.assertEqual([r["numbers"] for r in json.loads((tmp_path / "textbook.json").read_text())], [[1, 14, 22]])

    def test_audit_catches_a_wrong_answer(self):
        tool, tmp_path = self.tool, self.tmp
        self.assertTrue(tool.main(["audit", str(write_kit(tmp_path))]) == 0)
        self.assertTrue(tool.main(["audit", str(write_kit(tmp_path / "bad", bug=1))]) == 1)
        self.assertTrue(draw(tool, tmp_path / "bad" / "kit.py", tmp_path / "r", 1) == 1)

    def test_audit_warns_when_an_answer_can_be_guessed(self):
        kit = write_kit(self.tmp)
        text = kit.read_text(encoding="utf-8")
        for truth, warned in (("True", True), ("a % 2 == 0", False)):
            kit.write_text(text.replace("truth=lambda a, b: [len(range(a)) + len(range(b))]", f"truth=lambda a, b: [{truth}]"),
                           encoding="utf-8")
            out = StringIO()
            with redirect_stdout(out):
                self.tool.main(["audit", str(kit)])
            self.assertEqual("can be guessed" in out.getvalue(), warned)

    def test_layout_splits_sentences_and_keeps_line_breaks(self):
        tool = self.tool
        self.assertTrue(tool.lay_out("One. Two. Three.", 2) == "One. Two.\n\nThree.")
        self.assertTrue(tool.lay_out("$1$,\n$2$", 1) == "$1$,\n$2$")

    def test_figures_build(self):
        import kit_figures
        for stacked in (False, True):
            self.assertTrue(kit_figures.two_tiles("Q1", "Tiles are 24 cm by 18 cm.", 24, 18, "Tiles", "Two tiles.", stacked=stacked))
        self.assertTrue(kit_figures.division_ladder("Q2", "A division.", [2, "B"], [["N"], [9], [3]], [(18, 2, 9), (9, 3, 3)], "Division", "A ladder."))
        # kind, size and extra → items in shapes 1, 2 and 3, counted from the drawn elements
        for kind, size, extra, first, step in (("chain", 3, 1, 4, 2), ("chain", 4, 0, 4, 3), ("chain", 5, 2, 7, 4), ("chain", 6, 2, 8, 5),
                                               ("fence", 2, 1, 5, 3), ("columns", 4, 7, 11, 4), ("arms", 3, 0, 4, 3), ("tables", 3, 0, 8, 6)):
            b = kit_figures.growing_shapes("Q3", "A pattern.", kind, size, extra, "Pattern", "Three shapes.")
            drawn = sum(e["type"] in ("line", "circle") for e in b.doc["elements"])
            self.assertEqual(drawn, 3 * first + 3 * step, (kind, size, extra))
        self.assertIn("-3", kit_figures.number_boxes("Q4", "A sequence.", [12, "?", -3, -18], "Boxes", "A row.").claims)

    def test_pictures_of_base_two(self):
        import kit_figures as kf
        text = lambda b: [str(e.get("text", e.get("latex", e.get("tex", "")))).strip("$") for e in b.doc["elements"] if "fontSize" in e]
        b = kf.on_off_row("Q1", "Lamps.", [1, 0, 1, 1], "Lamps", "Four lamps.")
        self.assertIn("derive 11 * 1 = 11", b.claims)
        self.assertEqual(text(b), ["8", "4", "2", "1"])
        self.assertEqual(text(kf.on_off_row("Q1", "Lamps.", [1, 0, 1], "Lamps", "Three lamps.", values=False)), [])
        b = kf.remainder_ladder("Q2", "A division.", 13, "Ladder", "A ladder.", hide=(1,))
        self.assertEqual(text(b), ["2", "13", "2", "6", "1", "2", "3", "?", "2", "1", "1", "0", "1"])
        self.assertIn("derive 2 * 6 + 1 = 13", b.claims)
        for rows, answer, sign, squares in ((["1A1", "11"], "1000", "+", 1), (["1101", "110"], None, "-", 0)):
            b = kf.column_work("Q3", "Columns.", rows, answer, sign, "Columns", "Columns.")
            self.assertEqual(sum(e["type"] == "polygon" for e in b.doc["elements"]), squares)
            self.assertEqual(text(b), [*"".join(rows), *(answer or ""), sign])

    def test_pictures_of_fractions(self):
        import kit_figures as kf
        b = kf.part_boxes("Q1", "A whole with 6 boxes.", [[[2, 1, 0], [1, 1, 0]]], "Boxes", "Six boxes.")
        fills = [e["fill"]["color"] for e in b.doc["elements"] if "fill" in e]
        self.assertEqual([fills.count(c) for c in (kf.DARK, kf.LIGHT, kf.vc.WHITE)], [1, 3, 2])
        for bends in (False, True):
            p = kf.stops_on_a_path("Q2", "A path.", [("A", 0), ("B", .25), ("C", .75), ("D", 1)], "Path", "A path.", bends=bends).anchors
            self.assertAlmostEqual(2 * kf.vc.dist(p["A"], p["B"]), kf.vc.dist(p["B"], p["C"]), places=0)
        why = kf.stops_on_a_path("Q2", "A path.", [("A", 0), ("B", .25), ("C", .75), ("D", 1)], "Path", "A path.", why="(1/4) / (1/2)").claims
        self.assertIn("derive (1/4) / (1/2) = 0.500000000000", why)
        self.assertIn("derive 5 - 2 = 3", kf.marked_tank("Q3", "A tank.", 5, 2, "Tank", "A tank.").claims)
        self.assertIn("derive 4 * 3 * 2 = 24", kf.cut_again("Q4", "A sheet.", 4, 3, 2, 1, "Sheet", "A sheet.").claims)
        self.assertTrue(kf.done_from_both_ends("Q5", "A wall.", .25, .5, "Wall", "A wall."))

    def test_percentage_bars_and_price_tag(self):
        import kit_figures as kf
        b = kf.part_bars("Q1", "Two bars.", [("(1)", [(100, r"100\%", "blue")]), ("(2)", [(80, "", "blue"), (20, r"20\%", "gap")])], [("100 - 20", 80)], "Bars", "Two bars.")
        self.assertIn("derive 100 - 20 = 80", b.claims)
        self.assertTrue(kf.part_bars("Q2", "A bar.", [("", [(30, "30", "green", "150"), (4, "", "grey", "4"), (6, "", "blue", "6")])], [("30 + 4 + 6", 40)], "Bar", "One bar."))
        self.assertTrue(kf.part_bars("Q4", "Two bars.", [("(1)", [(90, "90", "blue")]), ("(2)", [(120, "?", "orange")])], [("90 + 30", 120)], "Bars", "Two bars.", ref=90))
        self.assertIn("derive 1500 / 100 = 15", kf.price_tag("Q3", "A tag.", r"1\,500", r"-15\%", [("1500 / 100", 15)], "Tag", "A tag.").claims)

    def test_area_plan(self):
        import kit_figures as kf
        b = kf.area_plan("Q1", "A rectangle.", [(0, 0, 100, 90, "blue"), (100, 0, 50, 90, "green"), (0, 90, 150, 40, "gap")],
                         [("t", 0, 100, 0, "x"), ("t", 100, 150, 0, "8"), ("l", 0, 90, 0, "x + 11"), ("r", 90, 130, 150, "6")], [("6 + 8", 14)], "Plan", "Three parts.",
                         cells=[(0, 0, 100, 90, "x^2"), (100, 0, 50, 90, "8x")], cuts=[(0, 45, 100, 45)])
        els = b.doc["elements"]
        self.assertIn("derive 6 + 8 = 14", b.claims)
        self.assertEqual(sum(e["type"] == "polygon" for e in els), 3)
        self.assertEqual(sum(e.get("stroke", {}).get("style") == "dashed" for e in els), 2)
        wide = next(e for e in els if e.get("latex") == "x + 11")
        self.assertLess(wide["at"][0], min(x for e in els if e["type"] == "polygon" for x, _ in e["points"]) - 30)


if __name__ == "__main__":
    unittest.main()
