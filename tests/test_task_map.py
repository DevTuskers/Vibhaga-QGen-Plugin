import contextlib
import importlib.util
import io
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("task_map_test", ROOT / "tools/task-map.py")
tm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tm)

ROW = "00000000-0000-4000-8000-000000000011"
SHEET = f"""# Dedup sheet · grade 8

## L01 · alpha
### Worked examples
- `L01·WE1` **Example** — synthetic
### Exercises
- `L01·EX1.1 අභ්\u200dයාසය` **Exercise** — synthetic
### Live question rows
- `{ROW}` · published · Q1
  - EN: synthetic
"""
MAP = f"""lessons:
- key: alpha
  skills:
  - {{id: rule, name: Write the rule}}
  - {{id: position, name: Find a position}}
  tasks:
  - {{item: L01·WE1, skill: rule, move: forward}}
  - {{item: "L01·EX1.1 අභ්යාසය", skill: rule, move: forward}}
  - {{item: {ROW}, skill: position, move: reverse}}
  - {{item: {ROW}, skill: position, move: reverse}}
  not_possible:
  - {{skill: rule, move: missing-left, why: nothing can be left over}}
  chains:
  - {{item: L01·WE1, steps: spot the multiplier → write the rule}}
  - {{item: "L01·EX1.1 අභ්යාසය", steps: spot the multiplier → write the rule}}
  - {{item: {ROW}, steps: set the rule equal to a value → solve for the position}}
"""


class TaskMapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def write(self, name, text):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tm.main([str(a) for a in args])
        return code, out.getvalue() + err.getvalue()

    def render(self, map_text=MAP):
        out = self.dir / "task-map.md"
        code, text = self.run_tool("render", "--map", self.write("map.yaml", map_text),
                                   "--sheet", self.write("sheet.md", SHEET), "--out", out)
        return code, text, out

    def check(self, *items):
        import yaml
        return self.run_tool("check", "--map", self.write("map.yaml", MAP),
                             "--plan", self.write("plan.yaml", yaml.safe_dump(list(items))))

    def item(self, key="Q1", **fields):
        return {"key": key, "lessons": ["alpha"], "skill": "position", "move": "compare",
                "spark": "everyday", "steps": "work out both → compare"} | fields

    def test_grid_counts_distinct_items_and_hides_ids(self):
        code, text, out = self.render()
        self.assertEqual(code, 0, text)
        grid = out.read_text(encoding="utf-8")
        self.assertIn("## alpha — 2 of 15 squares used · room left", grid)
        self.assertIn("| `rule` Write the rule | book 2 | free |", grid)
        self.assertIn("| `position` Find a position | free | live 1 |", grid)
        self.assertIn("—", grid)
        self.assertNotIn(ROW, grid)
        self.assertNotIn("L01·", grid)

    def test_used_chains_are_listed_once_and_must_be_complete_and_abstract(self):
        _, _, out = self.render()
        grid = out.read_text(encoding="utf-8")
        self.assertEqual(grid.count("- spot the multiplier → write the rule"), 1)
        self.assertIn("- set the rule equal to a value → solve for the position", grid)
        code, text, _ = self.render(MAP.replace("{item: L01·WE1, steps", "{item: L01·WE9, steps"))
        self.assertEqual(code, 1)
        self.assertIn("mapped item has no chain: L01·WE1", text)
        self.assertIn("chain for an item with no task: L01·WE9", text)
        for steps in ("continue from 45", "x" * 161):
            code, text, _ = self.render(MAP.replace("set the rule equal to a value → solve for the position", steps))
            self.assertEqual(code, 2)
            self.assertIn("must be abstract", text)

    def test_unmapped_and_unknown_items_fail_without_writing(self):
        code, text, out = self.render(MAP.replace("L01·WE1", "L01·WE9"))
        self.assertEqual(code, 1)
        self.assertIn("sheet item not mapped: L01·WE1", text)
        self.assertIn("mapped item is not in the sheet: L01·WE9", text)
        self.assertFalse(out.exists())

    def test_lesson_task_missing_from_the_sheet_can_fill_a_square(self):
        extra = '  - {item: "card:summary-1", skill: rule, move: make-example}\n  not_possible:'
        code, text, out = self.render(MAP.replace("  not_possible:", extra)
                                      + '  - {item: "card:summary-1", steps: invent a rule that fits given terms}\n')
        self.assertEqual(code, 0, text)
        self.assertIn("3 of 15 squares used", out.read_text(encoding="utf-8"))

    def test_bad_labels_are_refused(self):
        for old, new in (("move: reverse", "move: sideways"), ("skill: position, move", "skill: other, move"),
                         ("move: missing-left", "move: forward"), (", why: nothing can be left over", "")):
            code, _, _ = self.render(MAP.replace(old, new))
            self.assertEqual(code, 2, new)

    def test_skill_names_with_digits_are_refused(self):
        code, text, _ = self.render(MAP.replace("name: Write the rule", "name: Share 45 mangoes"))
        self.assertEqual(code, 2)
        self.assertIn("skill name must be abstract", text)

    def test_sheet_with_a_repeated_id_is_refused(self):
        with self.assertRaisesRegex(ValueError, "lists L01·WE1 twice"):
            tm.sheet_items("## L01 · alpha\n- `L01·WE1` a\n- `L01·WE1` b\n")

    def test_steps_matching_a_used_entry_warn(self):
        for steps in ("spot the multiplier → write the rule", "Spot the  multiplier -> write the rule."):
            code, text = self.check(self.item(steps=steps))
            self.assertEqual(code, 0)
            self.assertIn("Q1: these steps are already used in alpha", text)

    def test_nearly_full_threshold(self):
        lesson = {"skills": {"a": "A"}, "blocked": {("a", "read-data"), ("a", "compare"), ("a", "forward")}}
        moves = [m for m in tm.MOVES if ("a", m) not in lesson["blocked"]]
        for count, state in ((3, "room left"), (4, "nearly full")):
            lesson["chains"] = []
            lesson["tasks"] = [(ROW, ("a", m)) for m in moves[:count]]
            self.assertIn(f"{count} of 5 squares used · {state}", tm.render({"x": lesson}))

    def test_free_square_without_a_signal_passes(self):
        code, text = self.check(self.item())
        self.assertEqual((code, text.strip()), (0, "task-map: 0 fail(s) · 0 warn(s)"))

    def test_used_and_repeated_squares_only_warn(self):
        code, text = self.check(self.item(move="reverse"), self.item("Q2", move="reverse"))
        self.assertEqual(code, 0)
        self.assertIn("Q1: alpha position × reverse is used (live 1 · book 0)", text)
        self.assertIn("Q2: same square as Q1", text)

    def test_plan_label_failures(self):
        for fields, message in (
            ({"skill": "other"}, "is not in the map"), ({"move": None}, "move None"),
            ({"steps": " "}, "write its `steps`"), ({"spark": "vibes"}, "spark 'vibes'"), ({"spark": "signal"}, "needs `signal: S<k>`"),
            ({"signal": "S1"}, "must not cite a signal"), ({"spark": "link"}, "needs `link:`"),
            ({"lessons": ["beta"]}, "not all mapped"),
            ({"skill": "rule", "move": "missing-left"}, "marked not possible"),
        ):
            code, text = self.check(self.item(**fields))
            self.assertEqual(code, 1, fields)
            self.assertIn(message, text)

    def test_one_spark_dominating_a_batch_warns(self):
        moves = ("compare", "forward", "fix-mistake", "judge-claim")
        items = [self.item(f"Q{n}", move=m) for n, m in enumerate(moves, 1)]
        self.assertIn("vary the sparks", self.check(*items)[1])
        items[0]["spark"] = items[1]["spark"] = "pure"
        self.assertNotIn("vary the sparks", self.check(*items)[1])

    def test_skill_menu_matches_the_tool(self):
        text = (ROOT / "skills/task-map/SKILL.md").read_text(encoding="utf-8")
        menu, rest = text.split("## 1. The moves menu")[1].split("## 2.")
        sparks = rest.split("## 3.")[1].split("## 4.")[0]
        first_cells = lambda part: re.findall(r"^\| `([a-z-]+)` \|", part, re.M)
        self.assertEqual(first_cells(menu), list(tm.MOVES))
        self.assertEqual(first_cells(sparks), list(tm.SPARKS))
        critic = (ROOT / "tools/llm-critic.py").read_text(encoding="utf-8")
        self.assertIn(f"SPARKS = {tm.SPARKS!r}", critic)


if __name__ == "__main__":
    unittest.main()
