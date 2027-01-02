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

    def test_plane_figure_draws_arcs_and_keeps_angle_labels_at_home(self):
        import math
        import kit_figures
        from vdd_templates import TemplateError
        rim = lambda r, d: (r * math.cos(math.radians(d)), r * math.sin(math.radians(d)))
        sector = kit_figures.plane_figure(
            "Q1", "A sector.", {"O": (0, 0), "A": rim(9, -30), "B": rim(9, 210)}, lines=["OA", "OB"], arcs={"p": ("O", "A", 240)},
            shade=[["O", "A", "+p", "O"]], angles={"AOB": -1}, labels={"OA": "9 cm", "p": "x cm", "AOB": "240°"}, letters="OAB",
            derive=[("9 + 9", 18)], title="Sector", desc="A sector.")
        arc = next(e for e in sector.doc["elements"] if e["type"] == "arc")
        self.assertAlmostEqual(arc["end"] - arc["start"], 240, 1)
        self.assertTrue(next(e for e in sector.doc["elements"] if e["type"] == "angleMark")["reflex"])
        tri = {"A": (0, 0), "B": (8, 0), "C": (2.5, 5)}
        built = kit_figures.plane_figure("Q2", "A triangle.", tri, lines=["AB", "BC", "CA"], angles={"ABC": 1}, labels={"ABC": "42°"},
                                         ticks={"AB": 1}, letters="ABC", derive=[("180 - 42", 138)], title="Triangle", desc="A triangle.")
        at = next(e for e in built.doc["elements"] if e.get("value") == "42°")["at"]
        home = {k: math.dist(at, v) for k, v in built.anchors.items()}
        self.assertEqual(min(home, key=home.get), "B")
        with self.assertRaises(TemplateError):    # no room for a label in such a thin angle
            kit_figures.plane_figure("Q3", "Thin.", {"A": (0, 0), "B": (9, 0), "C": (9, 1)}, lines=["AB", "BC", "CA"], angles={"BAC": 1},
                                     labels={"BAC": "6°"}, derive=[("1 + 1", 2)], title="Thin", desc="Thin.")


if __name__ == "__main__":
    unittest.main()
