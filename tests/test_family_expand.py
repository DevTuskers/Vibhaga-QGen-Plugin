import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/family-expand.py"
FIXTURE = ROOT / "tests/fixtures/scaled-family.yaml"


class FamilyExpandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.content, self.ledger = self.work / "content.yaml", self.work / "ledger.yaml"

    def run_tool(self, spec=FIXTURE, count=8, extra=()):
        return subprocess.run(
            [sys.executable, SCRIPT, spec, "--count", str(count), "--seed", "123", "--out", self.content,
             "--ledger", self.ledger, *extra], capture_output=True, text=True)

    def test_exact_reproducible_variants_and_build_staged(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        content, ledger = self.content.read_bytes(), self.ledger.read_bytes()
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((content, ledger), (self.content.read_bytes(), self.ledger.read_bytes()))
        data = yaml.safe_load(ledger)
        self.assertEqual(len(set(data["sample"])), 3)
        self.assertEqual(len({tuple(row["number_key"]) for row in data["variants"]}), 8)
        self.assertEqual(len({row["context_id"] for row in data["variants"]}), 8)
        signals = {c["id"]: c["signal"] for c in yaml.safe_load(FIXTURE.read_text())["contexts"]}
        for row in data["variants"]:
            self.assertEqual(row["family_id"], "block-span-synthetic")
            self.assertEqual(row["signal"], signals[row["context_id"]])
            self.assertEqual(Fraction(row["answers"]["width"]), Fraction(row["params"]["span"], row["params"]["gaps"]))
        staged = self.work / "staged.json"
        subprocess_result = subprocess.run(
            [sys.executable, ROOT / "tools/build-staged.py", self.content, "--out", staged],
            capture_output=True, text=True)
        self.assertEqual(subprocess_result.returncode, 0, subprocess_result.stderr)
        staged_rows = json.loads(staged.read_text())["questions"]
        staged_ids = [q["question_id"] for q in staged_rows]
        self.assertEqual(staged_ids, [row["question_id"] for row in data["variants"]])
        self.assertEqual([q["family_key"] for q in staged_rows], [row["family_id"] for row in data["variants"]])
        self.assertEqual({row["variant_cap"] for row in data["variants"]}, {30})
        answer_result = subprocess.run([sys.executable, ROOT / "tools/check-answers.py", self.content],
                                       capture_output=True, text=True)
        self.assertEqual(answer_result.returncode, 0, answer_result.stdout + answer_result.stderr)
        self.assertIn("8 checked · 0 false · 0 warn", answer_result.stdout)

    def test_mixed_families_keep_their_bands_when_merged(self):
        result = self.run_tool(count=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        merged = yaml.safe_load(self.content.read_text())
        spec = yaml.safe_load(FIXTURE.read_text())
        spec.update(id="block-span-reverse-synthetic", difficulty="medium")
        path = self.work / "medium.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--first", "2"))
        self.assertEqual(result.returncode, 0, result.stderr)
        merged["questions"].extend(yaml.safe_load(self.content.read_text())["questions"])
        self.content.write_text(yaml.safe_dump(merged))
        staged = self.work / "staged.json"
        result = subprocess.run([sys.executable, ROOT / "tools/build-staged.py", self.content, "--out", staged],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        questions = json.loads(staged.read_text())["questions"]
        self.assertEqual([q["difficulty_band"] for q in questions], ["easy", "medium"])

    def test_vdd_template_specs_use_typed_slots(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        spec["figure"] = {"template": "rectangle_points", "length": "{span}", "width": "{gaps}"}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--first", "9", "--figures-out", figures))
        self.assertEqual(result.returncode, 0, result.stderr)
        [figure] = json.loads(figures.read_text())
        self.assertEqual(figure["figure_id"], "Q9")
        self.assertIs(type(figure["length"]), int)
        result = subprocess.run([sys.executable, ROOT / "tools/vdd_templates.py", "build", figures,
                                 "--out", self.work / "figures"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.work / "figures/Q9.json").is_file())

    def test_bilingual_figure_refs_bind_to_the_variant_on_nested_parts(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        question = spec["question"]
        answer_keys = ("approach", "approach_si", "final", "final_si", "check", "level")
        refs = {language: [{"figure": "corner", "kind": "point", "id": "A"}]
                for language in ("english", "sinhala")}
        question["figure_refs"] = refs
        question["parts"] = [{
            "label": "a", "text": "Use the diagram.", "text_si": "රූපය භාවිත කරන්න.",
            "parts": [{"label": "i", "text": "Find the width.", "text_si": "පළල සොයන්න.",
                       "figure_refs": refs, **{key: question.pop(key) for key in answer_keys}}],
        }]
        figure_dir = self.work / "figures"
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        for alias in ({}, {"figure_id": "corner"}):
            with self.subTest(alias=alias):
                spec["figure"] = {"template": "rectangle_points", "length": "{span}", "width": "{gaps}", **alias}
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=2, extra=("--first", "9", "--figures-out", figures))
                self.assertEqual(result.returncode, 0, result.stderr)
                result = subprocess.run([sys.executable, ROOT / "tools/vdd_templates.py", "build", figures,
                                         "--out", figure_dir], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = subprocess.run([sys.executable, ROOT / "tools/precritic-lint.py", self.work],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                for item in yaml.safe_load(self.content.read_text())["questions"]:
                    for node in (item, item["parts"][0]["parts"][0]):
                        for citations in node["figure_refs"].values():
                            self.assertEqual(citations, [{"figure": f"Q{item['n']}", "kind": "point", "id": "A"}])

    def test_figure_only_changes_count_as_distinct_surfaces(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["params"] = {"wide": {"choices": [3, 4]}}
        spec["constraints"] = []
        spec["solver"] = {"corners": "4"}
        spec["question"].update(
            approach="Count the corners.", approach_si="කොන් ගණන් කරන්න.",
            final="${corners}$", final_si="${corners}$", check="2 + 2 == {corners}",
        )
        for context in spec["contexts"]:
            for field in ("stem", "stem_si"):
                context[field] = context[field].replace("${span}$", "$12$").replace("${gaps}$", "$3$")
        spec["contexts"][0].update(stem="How many corners does the rectangle have?",
                                   stem_si="සෘජුකෝණාස්‍රයට කොන් කීයක් තිබේ ද?")
        spec["figure"] = {"template": "rectangle_points", "aspect": ["{wide}", 2]}
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--figures-out", figures))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        [previous] = yaml.safe_load(prior.read_text())["variants"]
        spec["id"] = "other-synthetic-family"
        path.write_text(yaml.safe_dump(spec))
        extra = ("--figures-out", figures, "--prior-ledger", prior)
        result = self.run_tool(path, count=1, extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [previous, *yaml.safe_load(self.ledger.read_text())["variants"]]
        self.assertEqual(len({row["surface_sha256"] for row in rows}), 2)

        spec["figure"]["aspect"] = [previous["params"]["wide"], 2]
        path.write_text(yaml.safe_dump(spec))
        reserved = [{**previous, "context_id": context["id"], "family_id": spec["id"], "number_key": [0]}
                    for context in spec["contexts"] if context["id"] != previous["context_id"]]
        prior.write_text(yaml.safe_dump({"variants": [previous, *reserved]}))
        result = self.run_tool(path, count=1, extra=extra)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("only 0 distinct friendly variants", result.stderr)

    def test_prior_surface_collision_retries_another_context_with_the_same_draw(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["params"] = {"span": {"choices": [12]}, "gaps": {"choices": [3]}}
        path = self.work / "family.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        [previous] = yaml.safe_load(self.ledger.read_text())["variants"]
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        spec["id"] = "other-synthetic-family"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--prior-ledger", prior, "--first", "2"))
        self.assertEqual(result.returncode, 0, result.stderr)
        [row] = yaml.safe_load(self.ledger.read_text())["variants"]
        self.assertEqual(row["params"], previous["params"])
        self.assertNotEqual(row["context_id"], previous["context_id"])
        self.assertNotEqual(row["surface_sha256"], previous["surface_sha256"])

    def test_raw_skeleton_keeps_story_between_formulas_starting_with_slots(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        for context, story in zip(spec["contexts"], (
            "bakery workers shape pastry before sunrise",
            "harbour staff mark moorings before sailing",
        )):
            context["stem"] = "Length ${span} + 0$ " + story + " ${gaps} + 0$ equal groups."
        path = self.work / "formulas.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_math_groups_do_not_extend_a_seven_word_setup_run(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        first, second = spec["contexts"][:2]
        first["stem"] = (
            r"Bakery workers knead fresh dough before sunrise beside the tubs that hold $3\,\mathrm{L}$ of water. "
            "Divide ${span}$ trays into ${gaps}$ racks."
        )
        second["stem"] = (
            r"Harbour staff unload a cargo ship at dusk beside the tubs that hold $9\,\mathrm{L}$ of water. "
            "Mark ${span}$ flags across ${gaps}$ boats."
        )
        path = self.work / "math-groups.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=9)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_history_excludes_previous_number_tuples_and_enforces_cap(self):
        result = self.run_tool(count=4)
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        result = self.run_tool(count=4, extra=("--prior-ledger", prior, "--first", "5"))
        self.assertEqual(result.returncode, 0, result.stderr)
        keys = [{tuple(row["number_key"]) for row in yaml.safe_load(path.read_text())["variants"]}
                for path in (prior, self.ledger)]
        self.assertTrue(keys[0].isdisjoint(keys[1]))
        context_ids = [{row["context_id"] for row in yaml.safe_load(path.read_text())["variants"]}
                       for path in (prior, self.ledger)]
        self.assertTrue(context_ids[0].isdisjoint(context_ids[1]))
        result = self.run_tool(count=27, extra=("--prior-ledger", prior))
        self.assertEqual(result.returncode, 2)
        self.assertIn("exceed limit 30", result.stderr)

    def test_exhausted_context_bank_requires_growth(self):
        result = self.run_tool(count=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        result = self.run_tool(count=8, extra=("--prior-ledger", prior, "--first", "9"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("grow the bank to cover the family's variant cap (30)", result.stderr)
        self.assertFalse(self.ledger.exists())

    def test_context_validation_and_reskins_block_expansion(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path = self.work / "family.yaml"
        contexts = spec.pop("contexts")
        for case, bank, count, error in (
            ("missing", None, 1, "contexts must be a nonempty list"),
            ("empty", [], 1, "contexts must be a nonempty list"),
            ("small", contexts[:7], 1, "at least 8 entries"),
            ("count", contexts, 10, "only 9 distinct contexts"),
            ("duplicate id", [contexts[0]] * 2, 1, "unique lowercase keys"),
            ("reskin", contexts + [{**contexts[0], "id": "lookalike", "signal": "S10",
                                    "slots": {"name": "Nila", "name_si": "නිලා"}}],
             1, "raw context bank"),
            ("duplicate name", contexts[:-1] + [{**contexts[-1], "slots": {"name": " SAMAN "}}],
             1, "name slot values must be nonempty and unique"),
        ):
            with self.subTest(case=case):
                if bank is not None:
                    spec["contexts"] = bank
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=count)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertFalse(self.content.exists())

    def test_raw_bank_normalises_different_slot_keys_in_both_languages(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        original = spec["contexts"][0]
        lookalike = {**original, "id": "lookalike", "slots": {"person": "Nila", "person_si": "නිලා"}}
        for field in ("stem", "stem_si"):
            lookalike[field] = original[field].replace("ctx.name", "ctx.person")
            lookalike[field] = lookalike[field].replace("{span}", "{swap}").replace("{gaps}", "{span}").replace("{swap}", "{gaps}")
        spec["contexts"].append(lookalike)
        path = self.work / "raw.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("raw context bank", result.stderr)
        self.assertIn("English scenario similarity 1.000", result.stderr)
        self.assertIn("Sinhala scenario similarity 1.000", result.stderr)

    def test_every_context_covers_solver_givens_in_both_languages(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        canoe, cloth = spec["contexts"][2:4]
        canoe["stem"] = canoe["stem"].replace("${span}$ units long", "quite long")
        cloth["stem_si"] = cloth["stem_si"].replace("${gaps}$", "කිහිපයක")
        path = self.work / "givens.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context canoe-dock: English givens missing span", result.stderr)
        self.assertIn("context weaving: Sinhala givens missing gaps", result.stderr)
        self.assertFalse(self.content.exists())

        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        question["parts"] = [{"label": "a", "text": "Find the width.", "text_si": "පළල සොයන්න.", **answer}]
        canoe["parts"] = {"a": {"text": "The pier measures ${span}$ units.", "text_si": "පළල සොයන්න."}}
        cloth["parts"] = {"a": {"text": "Find the width.", "text_si": "ඉරි ගණන ${gaps}$ කි."}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=9)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_long_shared_parts_need_overrides_and_raw_check_includes_them(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        task = "Describe how the length of one piece can be found using your calculations."
        question["parts"] = [{"label": "a", "text": task, "text_si": "පළල සොයන්න.", **answer}]
        path = self.work / "parts.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context seedbeds: shared a.text is longer than a short task phrase", result.stderr)

        question["parts"][0]["text"] = "Find the width."
        for context, stem in zip(spec["contexts"][:2], (
            "Split ${span}$ seeds among ${gaps}$ trays.", "Share ${span}$ flags between ${gaps}$ doors.",
        )):
            context["stem"] = stem
            context["parts"] = {"a": {"text": " ".join([task] * 3), "text_si": "පළල සොයන්න."}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("raw context bank: FAIL context seedbeds / context puppet-stage:", result.stderr)

    def test_repeated_hardcoded_name_is_refused(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        for context in spec["contexts"][:2]:
            context["stem"] = "Nila helps here. " + context["stem"].replace("{ctx.name}", "Nila")
        path = self.work / "names.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("possible repeated name 'nila' also used by seedbeds", result.stderr)

    def test_repeated_non_actor_capitals_warn_without_refusing_the_bank(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        first, second = spec["contexts"][:2]
        first["stem"] = first["stem"].replace("behind the school", "behind a Grade 6 classroom on Monday")
        second["stem"] = second["stem"].replace("of the stage", "of the stage for a Grade 7 play on Monday")
        path = self.work / "capitals.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        for token in ("grade", "monday"):
            self.assertIn(f"WARN context seedbeds / context puppet-stage: repeated capitalised token {token!r}",
                          result.stderr)

    def test_optional_signal_table_checks_all_contexts(self):
        path = self.work / "signals.md"
        path.write_text("".join(f"| S{n} | example |\n" for n in range(1, 9)))
        result = self.run_tool(count=1, extra=("--signals", path))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context canal: signal S9 is not in the kept signal table", result.stderr)
        path.write_text(path.read_text() + "| S9 | example |\n")
        result = self.run_tool(count=1, extra=("--signals", path))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_capitalised_tokens_are_blocked_but_slots_and_overrides_are_allowed(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        question["parts"] = [{"label": "a", "text": "Help Nila find the width.",
                              "text_si": "පළල සොයන්න.", **answer}]
        path = self.work / "shared.yaml"
        for field in ("text", "approach", "final"):
            with self.subTest(field=field):
                part = question["parts"][0]
                if field != "text":
                    part["text"] = "Find the width."
                    part[field] = "Help Nila find the width. " + answer[field]
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=1)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(f"shared a.{field}: capitalised token 'Nila'", result.stderr)
                if field != "text":
                    part[field] = answer[field]
        question["parts"][0]["text"] = "Help Nila find the width."
        for context in spec["contexts"]:
            context["parts"] = {"a": {"text": "Help Nila find the width.", "text_si": "පළල සොයන්න."}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_prose_accepts_standard_capitals_and_sentence_boundaries(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["question"]["approach"] = (
            "Step one: Use a Venn diagram or the LCM first.\n"
            "Then compare Rs. ${width}$ with the total.\n\n"
            "Apply Pythagoras if needed.\n\n${span} \\div {gaps} = {width}$"
        )
        path = self.work / "capitals.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_context_slots_in_working_and_nested_part_overrides(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        answer["approach"] = "{ctx.name} divides the span.\n\n${span} \\div {gaps} = {width}$"
        answer["final_si"] = "{ctx.name_si} සලකුණු කළ එක් පරතරයක් ඒකක ${width}$ කි."
        question["parts"] = [{"label": "a", "text": "Use the cord.", "text_si": "නූල භාවිත කරන්න.",
                              "parts": [{"label": "i", "text": "Find the width.",
                                         "text_si": "පළල සොයන්න.", **answer}]}]
        spec["contexts"][0]["parts"] = {
            "a.i": {"text": "Find the width marked by {ctx.name}.",
                    "text_si": "{ctx.name_si} සලකුණු කළ පළල සොයන්න."}}
        path = self.work / "family.yaml"
        prior = self.work / "prior.yaml"
        prior.write_text(yaml.safe_dump({"variants": [
            {"family_id": spec["id"], "context_id": c["id"], "number_key": [], "surface_sha256": ""}
            for c in spec["contexts"][1:]
        ]}))
        extra = ("--prior-ledger", prior)
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        [item] = yaml.safe_load(self.content.read_text())["questions"]
        part = item["parts"][0]["parts"][0]
        self.assertEqual(part["text"], "Find the width marked by Saman.")
        self.assertTrue(part["approach"].startswith("Saman divides"))
        self.assertIn("සමන්", part["final_si"])
        self.assertNotIn("{ctx.", part["final_si"])

        spec["contexts"][0]["parts"]["a.ii"] = spec["contexts"][0]["parts"]["a.i"]
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=extra)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("unknown part labels a.ii", result.stderr)

    def test_optional_grade_checks_bilingual_depth_before_any_output(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["contexts"][0]["stem_si"] = "${span}$ සහ ${gaps}$ දී ඇත. හිඩැස මනින්න."
        thin_path = self.work / "thin.yaml"
        thin_path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(thin_path, count=9, extra=("--grade", "11"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("G11 English stem", result.stderr)
        self.assertIn("Sinhala stem", result.stderr)
        self.assertIn("FAIL Q9", result.stderr)
        self.assertFalse(self.content.exists())
        self.assertFalse(self.ledger.exists())

        spec = yaml.safe_load(FIXTURE.read_text())
        spec.pop("difficulty")
        path = self.work / "band.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--grade", "6", "--band", "easy"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(yaml.safe_load(self.content.read_text())["difficulty"], "easy")

    def test_exact_fraction_check_passes_expansion_and_answer_gate(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["params"] = {"span": {"choices": [28]}, "gaps": {"choices": [25]}}
        spec["max_denominator"] = 25
        spec["question"]["check"] = "{gaps} * {width} == {span}"
        path = self.work / "fraction.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, ROOT / "tools/check-answers.py", self.content],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 checked · 0 false · 0 warn", result.stdout)

    def test_rejects_invalid_or_failed_solver_check(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path = self.work / "family.yaml"
        spec["solver"]["width"] = "min(gaps, span)"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(spec=path, count=1)
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown solver name 'min'", result.stderr)
        spec["solver"]["width"] = "span / gaps + 1"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(spec=path, count=1)
        self.assertEqual(result.returncode, 2)
        self.assertIn("independent check did not pass", result.stderr)
        self.assertFalse(self.content.exists())
