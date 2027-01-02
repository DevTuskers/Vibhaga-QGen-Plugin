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

    def test_solid_figures_build(self):
        import kit_figures as k
        labels = lambda **kw: {n: str(v) for n, v in kw.items()}
        drawn = [k.round_solid("Q1", "r 7 cm, h 24 cm", parts, labels(**names), "Solid", "A solid.", **more) for parts, names, more in (
            ([("cone", 7, 24)], dict(r="7 cm", h="24 cm", l="l"), {}), ([("cone", 35, 12)], dict(d="70 cm", h="12 cm", l="37 cm"), {}),
            ([("sphere", 14)], dict(r="14 cm"), {}), ([("sphere", 21)], dict(r="21 cm", depth="5 cm"), dict(paint=5)),
            ([("dome", 9)], dict(d="18 cm"), {}), ([("bowl", 9)], dict(r="9 cm"), {}), ([("shell", 21, 17.5)], dict(r="21 cm", R="17.5 cm"), {}),
            ([("bowl", 21), ("cone", 21, 20)], dict(r="21 cm", H="41 cm", l1="l"), {}),
            ([("cylinder", 7, 10), ("cone", 7, 24)], dict(r="7 cm", h="10 cm", h1="24 cm"), {}),
            ([("cylinder", 7, 20), ("dome", 7)], dict(r="7 cm", h="20 cm", H="27 cm"), {}),
            ([("cup", 21, 28)], dict(r="21 cm", h="28 cm", depth="8 cm"), dict(water=8)),
            ([("bowl", 14), ("gap", 12), ("dome", 14)], dict(r="14 cm"), {}))]
        drawn += [k.square_pyramid("Q2", "a 10 cm, h 12 cm", 10, 12, labels(a="10 cm", h="12 cm", l="13 cm"), "Pyramid", "A pyramid."),
                  k.square_pyramid("Q2", "a 16 cm", 16, 10, labels(a="16 cm", e="17 cm"), "Pyramid", "A pyramid."),
                  k.pyramid_net("Q3", "a 10 cm", 10, 25, labels(a="10 cm", l="25 cm"), "Net", "A net."),
                  k.pyramid_net("Q3", "a 20 cm", 20, 11, labels(a="20 cm", w="42 cm"), "Net", "A net.")]
        drawn += [k.paper_sector("Q4", "30 cm", 30, t, labels(l="30 cm", angle=f"{t}°"), "Sector", "A sector.") for t in (60, 120, 216, 300)]
        self.assertIn("ratio len VO / len OR = 3.4286", drawn[0].claims)
        self.assertTrue(all("dashed" in json.dumps(d.doc) for d in drawn[:14]))      # hidden edges
        for bad in (lambda: k.round_solid("Q1", "x", [("cone", 10, 2)], {}, "S", "S."), lambda: k.square_pyramid("Q1", "x", 10, 3, {}, "S", "S."),
                    lambda: k.paper_sector("Q1", "x", 30, 45, {}, "S", "S.")):
            self.assertRaises(ValueError, bad)
        drilled = k.round_solid("Q1", "x", [("drilled", 10, 24, 6, 16)], {"r": "10 cm", "h": "24 cm", "R": "6 cm", "depth": "16 cm"}, "S", "S.")
        self.assertEqual({"holeL0", "holeR0", "deep0"}, {e["id"] for e in drilled.doc["elements"] if e.get("stroke", {}).get("style") == "dashed"} & {"holeL0", "holeR0", "deep0"})
        k.round_solid("Q1", "x", [("tin", 7, 14)], {}, "S", "S.")
        self.assertIn("ℓ", [e.get("value") for e in drawn[0].doc["elements"]])       # a plain l looks like the number 1
        ids = lambda b: {e["id"] for e in b.doc["elements"]}
        self.assertIn("cen0", ids(drawn[6]))                                         # the centre of a thick bowl
        afloat = k.round_solid("Q1", "x", [("sphere", 21)], {"depth": "5 cm"}, "S", "S.", paint=5, water=1)
        self.assertTrue({"waterL", "waterR"} <= ids(afloat) and not {"waterL", "waterR"} & ids(drawn[3]))
        two = k.round_solid("Q1", "7 cm, 5 cm and 12 cm", [("dome", 7), ("gap", 3), ("cone", 5, 12)], {"r": "7 cm", "h2": "12 cm"}, "S", "S.")
        self.assertNotIn("ratio", two.claims)                                        # the letter O belongs to one piece only
        self.assertEqual(2, sum(i.startswith("OR") for i in ids(two)))               # yet each piece shows its radius
        row = k.round_solid("Q1", "x", [("cup", 6, 14), ("beside", 4), ("cylinder", 4, 12)], {"r": "6 cm", "h": "14 cm", "r2": "4 cm", "h2": "12 cm"}, "S", "S.")
        xs = {e["id"]: [q[0] for q in e["points"]] for e in row.doc["elements"] if e["id"] in ("rim0", "rim2")}
        self.assertLess(max(xs["rim0"]), min(xs["rim2"]))                            # the pieces stand side by side
        style = lambda b: {e["id"]: e.get("stroke", {}).get("style") for e in b.doc["elements"]}
        height = lambda b, name, end: next(e for e in b.doc["elements"] if e["id"] == name)["points"][end][1]
        mould = k.square_pyramid("Q1", "x", 10, 12, {"a": "10 cm", "l": "13 cm", "h": "h"}, "S", "S.", turned=True)
        self.assertGreater(height(mould, "VA", 0), height(mould, "VA", 1))             # the apex is below the opening
        self.assertTrue(all(style(mould)[e] != "dashed" for e in ("AB", "BC", "CD", "DA", "VC")) and style(mould)["VDout"] == "dashed")
        self.assertRaises(ValueError, k.square_pyramid, "Q1", "x", 20, 5, {}, "S", "S.", turned=True)
        packed = k.square_pyramid("Q1", "x", 10, 14, {}, "S", "S.", boxed=True)
        self.assertEqual([style(packed)[f"wall{i}"] == "dashed" for i in range(4)], [False, False, False, True])
        for turn in (150, 190, 216, 290):                                            # the text of a large sector stands inside it, not in the gap
            cut = {e["id"]: e for e in k.paper_sector("Q1", "x", 30, turn, {"l": "30 cm"}, "S", "S.").doc["elements"]}
            (cx, cy), (qx, qy), (lx, ly) = *cut["CQ"]["points"], cut["lab1"]["at"]
            self.assertEqual(((qx - cx) * (ly - cy) - (qy - cy) * (lx - cx)) < 0, turn > 180)
        jar = k.round_solid("Q1", "x", [("cylinder", 20, 26), ("beside", 8), ("sphere", 6)], {"r": "20 cm", "r2": "6 cm"}, "S", "S.", water=16)
        self.assertTrue({"wfront0", "wback0"} <= ids(jar) and "shaded" not in jar.claims)
        from vdd_variation import repeated_figures       # the same solid twice in one run: another view, never the same picture
        for draw in (lambda q: k.round_solid(q, "x", [("sphere", 7)], {"r": "r"}, "S", "S."), lambda q: k.round_solid(q, "x", [("cone", 7, 9)], {"l": "l", "h": "h"}, "S", "S."),
                     lambda q: k.square_pyramid(q, "x", 10, 12, {"h": "h"}, "S", "S."), lambda q: k.pyramid_net(q, "x", 10, 25, {"l": "l"}, "S", "S."),
                     lambda q: k.paper_sector(q, "x", 30, 120, {"l": "l"}, "S", "S.")):
            docs = [(f"Q{i}", draw(f"Q{i}").doc) for i in range(1, 5)]
            self.assertEqual(repeated_figures(docs), [])
            self.assertEqual(draw("Q1").doc, docs[0][1])


if __name__ == "__main__":
    unittest.main()
