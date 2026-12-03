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
CONTEXTS = ROOT / "tests/fixtures/scaled-run-contexts.yaml"


class FamilyExpandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.content, self.ledger = self.work / "content.yaml", self.work / "ledger.yaml"

    def write_contexts(self, contexts):
        path = self.work / "contexts.yaml"
        path.write_text(yaml.safe_dump({"contexts": contexts}))
        return path

    def snapshot(self, spec=FIXTURE, *, family_id=None, questions=()):
        family = yaml.safe_load(spec.read_text())
        path = self.work / "published.json"
        path.write_text(json.dumps({"family_id": family_id, "family_key": family["id"],
                                    "lesson_id": next(iter(family["lessons"].values())),
                                    "questions": list(questions)}))
        return path

    def write_signals(self, contexts):
        path = self.work / "kept-signals.md"
        sources = {}
        for row in contexts or []:
            url = row.get("signal_source_url")
            sources[row["signal"]] = (url if isinstance(url, str) and url.startswith(("http://", "https://"))
                                      and url.partition("://")[2] else "https://news.example.test/placeholder")
        path.write_text("".join(f"| {signal} | example | synthetic fact | {url} | L01 | G6 | yes |\n"
                                for signal, url in sources.items()))
        return path

    def run_tool(self, spec=FIXTURE, count=8, extra=(), contexts=CONTEXTS, published=None):
        if published is None:
            published = self.snapshot(spec)
        if "--signals" not in extra:
            extra = (*extra, "--signals", self.write_signals(yaml.safe_load(contexts.read_text())["contexts"]))
        return subprocess.run(
            [sys.executable, SCRIPT, spec, "--contexts", contexts, "--published", published,
             "--count", str(count), "--seed", "123", "--out", self.content,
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
        signals = {c["id"]: c for c in yaml.safe_load(CONTEXTS.read_text())["contexts"]}
        for row in data["variants"]:
            self.assertEqual(row["family_id"], "block-span-synthetic")
            for field in ("signal", "signal_source_url", "signal_key"):
                self.assertEqual(row[field], signals[row["context_id"]][field])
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
        for staged_row, ledger_row in zip(staged_rows, data["variants"]):
            for field in ("signal_source_url", "signal_key"):
                self.assertEqual(staged_row[field], ledger_row[field])
        self.assertEqual({row["variant_cap"] for row in data["variants"]}, {30})
        answer_result = subprocess.run([sys.executable, ROOT / "tools/check-answers.py", self.content],
                                       capture_output=True, text=True)
        self.assertEqual(answer_result.returncode, 0, answer_result.stdout + answer_result.stderr)
        self.assertIn("8 checked · 0 false · 0 warn", answer_result.stdout)

    def test_item_nouns_follow_each_context_and_emit_audit_forms(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["mechanic"] = "divide-total"
        spec["item_nouns"] = {"en": ["item", "items"], "si": ["item_si", "items_si"]}
        spec["question"]["approach"] = (
            "Divide by the number of {ctx.items}.\n\n${span} \\div {gaps} = {width}$")
        spec["question"]["final_si"] = "එක් {ctx.item_si}ක පළල ඒකක ${width}$ කි."
        path = self.work / "noun-spec.yaml"
        path.write_text(yaml.safe_dump(spec))
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:1]
        contexts[0].setdefault("slots", {}).update(
            item="gap", items="gaps", item_si="හිඩැස", items_si="හිඩැස්")
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        q = yaml.safe_load(self.content.read_text())["questions"][0]
        self.assertEqual(q["mechanic"], "divide-total")
        self.assertEqual(q["item_nouns"], {"en": ["gap", "gaps"], "si": ["හිඩැස", "හිඩැස්"]})
        self.assertIn("number of gaps", q["approach"])
        self.assertIn("හිඩැසක", q["final_si"])
        contexts[0]["slots"].pop("items_si")
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("each form needs a nonempty context slot", result.stderr)

    def test_cli_requires_contexts_published_snapshot_and_signals(self):
        args = [sys.executable, SCRIPT, FIXTURE, "--count", "1", "--seed", "123",
                "--out", self.content, "--ledger", self.ledger]
        required = {"--contexts": CONTEXTS, "--published": self.snapshot(),
                    "--signals": self.write_signals(yaml.safe_load(CONTEXTS.read_text())["contexts"])}
        for missing in required:
            supplied = [arg for key, path in required.items() if key != missing for arg in (key, path)]
            result = subprocess.run(args + supplied, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(f"required: {missing}", result.stderr)
        self.assertFalse(self.content.exists())

    def test_family_spec_rejects_embedded_contexts(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["contexts"] = []
        path = self.work / "old-spec.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("family spec may not contain contexts", result.stderr)

    def test_run_signal_metadata_validation(self):
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        first, second = contexts[:2]
        cases = [
            ([{**first, "signal_key": None}], "signal_key must match"),
            ([{**first, "signal_key": "a"}], "signal_key must match"),
            ([{**first, "signal_key": "a" * 81}], "signal_key must match"),
            ([{**first, "signal_key": "Mixed_key"}], "signal_key must match"),
            ([{**first, "signal_source_url": None}], "HTTP(S) URL"),
            ([{**first, "signal_source_url": "ftp://news.example.test"}], "HTTP(S) URL"),
            ([{**first, "signal_source_url": "https://"}], "HTTP(S) URL"),
            ([{**first, "signal_source_url": "https://news.example.test/" + "a" * 2048}], "HTTP(S) URL"),
            ([first, {**second, "signal_key": first["signal_key"]}], "duplicate signal_key"),
        ]
        for entries, expected in cases:
            with self.subTest(expected=expected):
                result = self.run_tool(count=1, contexts=self.write_contexts(entries))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertFalse(self.content.exists())
        result = self.run_tool(count=1, contexts=self.write_contexts([
            {**first, "signal_source_url": "http://news.example.test", "signal_key": "a" * 80}]))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_published_similarity_compares_both_languages(self):
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:1]
        run = self.write_contexts(contexts)
        family_id = "00000000-0000-4000-8000-000000000012"
        question_id = "00000000-0000-4000-8000-000000000013"
        result = self.run_tool(count=1, contexts=run, published=self.snapshot(family_id=family_id))
        self.assertEqual(result.returncode, 0, result.stderr)
        [question] = yaml.safe_load(self.content.read_text())["questions"]
        self.content.unlink()
        self.ledger.unlink()
        previous = {"question_id": question_id, "stem": None, "stem_si": None,
                    "signal_source_url": None, "signal_key": None}
        for field, language in (("stem", "English"), ("stem_si", "Sinhala")):
            published = self.snapshot(family_id=family_id,
                                      questions=[{**previous, field: question[field]}])
            result = self.run_tool(count=1, contexts=run, published=published)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(f"existing question {question_id}: {language} scenario similarity", result.stderr)
            self.assertFalse(self.content.exists())
        published = self.snapshot(family_id=family_id, questions=[
            {**previous, "stem": "A boat rocks at its mooring.", "stem_si": "ඔරුවක් රැල්ලට සෙලවෙයි."},
            {**previous, "question_id": "00000000-0000-4000-8000-000000000014",
             "stem": "A boat rocks at its mooring.", "stem_si": "ඔරුවක් රැල්ලට සෙලවෙයි."},
        ])
        result = self.run_tool(count=1, contexts=run, published=published)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_published_key_reuse_is_refused_even_with_a_different_url(self):
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        other = contexts[1]
        for url in (other["signal_source_url"], "https://news.example.test/other"):
            published = self.snapshot(family_id="00000000-0000-4000-8000-000000000012", questions=[{
                "question_id": "00000000-0000-4000-8000-000000000013", "stem": None, "stem_si": None,
                "signal_source_url": url, "signal_key": other["signal_key"],
            }])
            result = self.run_tool(count=1, contexts=self.write_contexts(contexts), published=published)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(f"context {other['id']}: signal_key '{other['signal_key']}' already used", result.stderr)

    def test_missing_malformed_or_wrong_scope_snapshot_is_refused(self):
        path = self.work / "missing.json"
        result = self.run_tool(count=1, published=path)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("missing.json", result.stderr)
        path = self.snapshot()
        snapshot = json.loads(path.read_text())
        for replacement, error in (
            ({"family_key": "wrong-family"}, "must match"),
            ({"lesson_id": "00000000-0000-4000-8000-000000000012"}, "must match"),
            ({"questions": [{}]}, "invalid published snapshot"),
            ({"family_id": "00000000-0000-4000-8000-000000000012", "questions": [{}]},
             "invalid question in published snapshot"),
        ):
            path.write_text(json.dumps({**snapshot, **replacement}))
            result = self.run_tool(count=1, published=path)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(error, result.stderr)
        self.assertFalse(self.content.exists())

    def test_context_id_can_repeat_in_a_later_run_with_a_new_signal(self):
        first, second = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        result = self.run_tool(count=1, contexts=self.write_contexts([first]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        run = self.write_contexts([{**second, "id": first["id"]}])
        result = self.run_tool(count=1, contexts=run, extra=("--prior-ledger", prior, "--first", "2"))
        self.assertEqual(result.returncode, 0, result.stderr)
        [row] = yaml.safe_load(self.ledger.read_text())["variants"]
        self.assertEqual(row["context_id"], first["id"])
        self.assertEqual(row["signal_key"], second["signal_key"])

    def test_pending_ledger_refuses_reused_signal_key_with_a_new_story_and_url(self):
        first, second = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        result = self.run_tool(count=1, contexts=self.write_contexts([first]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        self.content.unlink()
        run = self.write_contexts([{**second, "signal_key": first["signal_key"]}])
        result = self.run_tool(count=1, contexts=run, extra=("--prior-ledger", prior, "--first", "2"))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("already used", result.stderr)
        self.assertFalse(self.content.exists())

    def test_pending_ledger_refuses_similar_stems_in_either_language_with_a_new_signal(self):
        first, second = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        result = self.run_tool(count=1, contexts=self.write_contexts([first]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        self.content.unlink()
        for field, language in (("stem", "English"), ("stem_si", "Sinhala")):
            with self.subTest(language=language):
                run = self.write_contexts([{**second, field: first[field], "slots": first["slots"]}])
                result = self.run_tool(count=1, contexts=run, extra=("--prior-ledger", prior, "--first", "2"))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(f"{language} scenario similarity", result.stderr)
                self.assertFalse(self.content.exists())

    def test_reused_source_url_under_a_different_key_warns_but_does_not_refuse(self):
        first, second = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        result = self.run_tool(count=1, contexts=self.write_contexts([first]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        [previous] = yaml.safe_load(prior.read_text())["variants"]
        snapshot = self.snapshot(family_id="00000000-0000-4000-8000-000000000012", questions=[previous])
        run = self.write_contexts([{**second, "signal_source_url": first["signal_source_url"]}])
        for published, extra in ((snapshot, ()), (None, ("--prior-ledger", prior))):
            with self.subTest(published=published):
                result = self.run_tool(count=1, contexts=run, published=published, extra=("--first", "2", *extra))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"WARN context {second['id']}: source URL already used", result.stderr)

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

    def test_circles_repair_builds_slot_selected_geometry_and_claims(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        spec["solver"].update(draw_circle="span - span + 1", draw_arc="span - span")
        spec["constraints"].append("span % gaps == 0")
        spec["figure"] = {
            "template": "circles_repair",
            "elements": [
                {"type": "circle", "id": "Outline", "center": [0, 0], "r": "{span}", "when": "{draw_circle}"},
                {"type": "arc", "id": "Open", "center": [0, 0], "r": 24, "start": 30, "end": 330,
                 "when": "{draw_arc}"},
                {"type": "point", "id": "Dot", "at": [0, 0], "when": {"at_least": ["{gaps}", 6]}},
                {"type": "text", "id": "Letter", "at": [0, 56], "value": "A",
                 "target": "A", "anchor": [0, "{span}"]},
                {"type": "line", "id": "Fold", "points": [[-24, 0], [24, 0]], "width": 2,
                 "dashed": True, "when": "{draw_arc}"},
            ],
            "observations": [
                {"text": "Outline A is complete", "when": "{draw_circle}"},
                {"text": "Outline A is incomplete", "when": "{draw_arc}"},
            ],
            "derivations": [{"equation": "{span} / {gaps} = {width}"}],
        }
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--first", "9", "--figures-out", figures))
        self.assertEqual(result.returncode, 0, result.stderr)
        [figure] = json.loads(figures.read_text())
        result = subprocess.run([sys.executable, ROOT / "tools/vdd_templates.py", "build", figures,
                                 "--out", self.work], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        doc = json.loads((self.work / "Q9.json").read_text())
        self.assertEqual([e["type"] for e in doc["elements"]], ["circle", "text"])
        self.assertEqual(doc["elements"][0]["r"], figure["elements"][0]["r"])
        claims = (self.work / "Q9-claims.txt").read_text()
        self.assertIn("Outline A is complete", claims)
        self.assertNotIn("incomplete", claims)
        self.assertIn('label "A" names A', claims)
        result = subprocess.run([sys.executable, ROOT / "tools/audit-claim-set.py", self.work / "Q9-claims.txt"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        figure["elements"][0]["when"], figure["elements"][1]["when"] = 0, 1
        figure["elements"][2]["when"]["at_least"][1] = 1
        figure["elements"][3]["anchor"] = [0, 24]
        figure["elements"][4]["when"] = 1
        figure["observations"][0]["when"], figure["observations"][1]["when"] = 0, 1
        figures.write_text(json.dumps([figure]))
        result = subprocess.run([sys.executable, ROOT / "tools/vdd_templates.py", "build", figures,
                                 "--out", self.work], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([e["type"] for e in json.loads((self.work / "Q9.json").read_text())["elements"]],
                         ["arc", "point", "text", "line"])
        self.assertEqual(json.loads((self.work / "Q9.json").read_text())["elements"][-1]["stroke"],
                         {"style": "dashed", "width": 2})
        claims = (self.work / "Q9-claims.txt").read_text()
        self.assertIn("Outline A is incomplete", claims)
        self.assertIn("paint Fold dashed", claims)
        figure["elements"][0]["when"] = 2
        figures.write_text(json.dumps([figure]))
        result = subprocess.run([sys.executable, ROOT / "tools/vdd_templates.py", "build", figures,
                                 "--out", self.work], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("elements.when must be 0 or 1", result.stdout + result.stderr)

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
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        contexts[0]["parts"] = {
            "a": {"text": "Inspect the garden layout diagram.", "text_si": "පාත්ති සැලැස්මේ රූපය බලන්න."},
            "a.i": {"text": "Find the width of one seedbed.", "text_si": "එක් පාත්තියක පළල සොයන්න."},
        }
        contexts[1]["parts"] = {
            "a": {"text": "Refer to the stage lighting sketch.", "text_si": "වේදිකා පහන් සටහන පරීක්ෂා කරන්න."},
            "a.i": {"text": "Calculate the spacing between lamps.", "text_si": "පහන් අතර පරතරය ගණනය කරන්න."},
        }
        ctx_path = self.write_contexts(contexts)
        for alias in ({}, {"figure_id": "corner"}):
            with self.subTest(alias=alias):
                spec["figure"] = {"template": "rectangle_points", "length": "{span}", "width": "{gaps}", **alias}
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=2, contexts=ctx_path, extra=("--first", "9", "--figures-out", figures))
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
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        spec["params"] = {"wide": {"choices": [3, 4]}}
        spec["constraints"] = []
        spec["solver"] = {"corners": "4"}
        spec["question"].update(
            approach="Count the corners.", approach_si="කොන් ගණන් කරන්න.",
            final="${corners}$", final_si="${corners}$", check="2 + 2 == {corners}",
        )
        for context in contexts:
            for field in ("stem", "stem_si"):
                context[field] = context[field].replace("${span}$", "$12$").replace("${gaps}$", "$3$")
        contexts[0].update(stem="How many corners does the rectangle have?",
                                   stem_si="සෘජුකෝණාස්‍රයට කොන් කීයක් තිබේ ද?")
        spec["figure"] = {"template": "rectangle_points", "aspect": ["{wide}", 2]}
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--figures-out", figures), contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        [previous] = yaml.safe_load(prior.read_text())["variants"]
        spec["id"] = "other-synthetic-family"
        path.write_text(yaml.safe_dump(spec))
        extra = ("--figures-out", figures, "--prior-ledger", prior)
        result = self.run_tool(path, count=1, extra=extra, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [previous, *yaml.safe_load(self.ledger.read_text())["variants"]]
        self.assertEqual(len({row["surface_sha256"] for row in rows}), 2)

        spec["figure"]["aspect"] = [previous["params"]["wide"], 2]
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=extra,
                               contexts=self.write_contexts([next(c for c in contexts
                                                                  if c["id"] == previous["context_id"])]))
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

    def test_disabled_circles_records_do_not_distinguish_surfaces(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["figure"] = {
            "template": "circles_repair",
            "elements": [
                {"type": "circle", "id": "Outline", "center": [0, 0], "r": 30, "when": 1},
                {"type": "point", "id": "Hidden", "at": [3, 0], "when": 0},
            ],
            "observations": [{"text": "The outline is complete"},
                             {"text": "An unused dot", "when": {"at_least": [1, 2]}}],
            "derivations": [{"equation": "1 + 1 = 2"}, {"equation": "2 + 2 = 4", "when": 0}],
        }
        path, figures = self.work / "family.yaml", self.work / "figures.json"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=("--figures-out", figures))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        [previous] = yaml.safe_load(prior.read_text())["variants"]
        [context] = [row for row in yaml.safe_load(CONTEXTS.read_text())["contexts"]
                     if row["id"] == previous["context_id"]]
        contexts = self.write_contexts([context])
        spec["id"] = "other-synthetic-family"
        spec["params"] = {key: {"choices": [value]} for key, value in previous["params"].items()}
        figure = spec["figure"]
        del figure["elements"][0]["when"]
        figure["elements"][1]["at"] = [4, 0]
        figure["observations"].pop()
        figure["derivations"][1]["equation"] = "3 + 3 = 6"
        path.write_text(yaml.safe_dump(spec))
        extra = ("--figures-out", figures, "--prior-ledger", prior)
        result = self.run_tool(path, count=1, extra=extra, contexts=contexts)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("only 0 distinct friendly variants", result.stderr)

        figure["elements"][1]["when"] = 1
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, extra=extra, contexts=contexts)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_registration_figure_declarations(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path = self.work / "family.yaml"
        for figure, reason, error in [
            ("none", "", "requires a nonblank figure_reason"),
            ({"template": "unknown"}, "", "registered VDD template"),
            ("none", "Only the numerical givens are needed.", None),
        ]:
            with self.subTest(figure=figure, reason=reason):
                path.write_text(yaml.safe_dump(dict(spec, figure=figure, figure_reason=reason)))
                result = self.run_tool(path, count=1)
                if error:
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(error, result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(yaml.safe_load(self.ledger.read_text())["figure"], {"none": reason})
        spec["question"]["figure_refs"] = {"english": [{"figure": "panel"}]}
        path.write_text(yaml.safe_dump(dict(spec, figure="none", figure_reason="Text only")))
        result = self.run_tool(path, count=1)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("figure_refs require a registered VDD template", result.stderr)

    def test_figureless_declaration_refuses_a_nested_figure_without_refs(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec.update(figure="none", figure_reason="Only the givens are needed.")
        question = spec["question"]
        answers = {key: question.pop(key)
                   for key in ("approach", "approach_si", "final", "final_si", "check", "level")}
        inner = {"label": "i", "text": "Find the width.", "text_si": "පළල සොයන්න.",
                 "figure": "separate", **answers}
        question["parts"] = [{"label": "a", "text": "Consider each gap.",
                              "text_si": "එක් එක් හිඩැස සලකන්න.", "parts": [inner]}]
        path = self.work / "family.yaml"
        path.write_text(yaml.safe_dump(spec))
        contexts = self.write_contexts(yaml.safe_load(CONTEXTS.read_text())["contexts"][:1])
        result = self.run_tool(path, count=1, contexts=contexts)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("figure: none cannot be combined with a part figure", result.stderr)
        self.assertFalse(self.ledger.exists())

    def test_raw_skeleton_keeps_story_between_formulas_starting_with_slots(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        for context, story in zip(contexts, (
            "bakery workers shape pastry before sunrise",
            "harbour staff mark moorings before sailing",
        )):
            context["stem"] = "Length ${span} + 0$ " + story + " ${gaps} + 0$ equal groups."
        path = self.work / "formulas.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_math_groups_do_not_extend_a_seven_word_setup_run(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        first, second = contexts[:2]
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
        result = self.run_tool(path, count=9, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_history_excludes_previous_number_tuples_and_enforces_cap(self):
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        result = self.run_tool(count=4, contexts=self.write_contexts(contexts[:4]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        result = self.run_tool(count=4, contexts=self.write_contexts(contexts[4:8]),
                               extra=("--prior-ledger", prior, "--first", "5"))
        self.assertEqual(result.returncode, 0, result.stderr)
        keys = [{tuple(row["number_key"]) for row in yaml.safe_load(path.read_text())["variants"]}
                for path in (prior, self.ledger)]
        self.assertTrue(keys[0].isdisjoint(keys[1]))
        result = self.run_tool(count=27, extra=("--prior-ledger", prior))
        self.assertEqual(result.returncode, 2)
        self.assertIn("exceed limit 30", result.stderr)

    def test_context_validation_and_reskins_block_expansion(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        path = self.work / "family.yaml"
        for case, bank, count, error in (
            ("missing", None, 1, "contexts must be a nonempty list"),
            ("empty", [], 1, "contexts must be a nonempty list"),
            ("count", contexts, 10, "only 9 distinct contexts"),
            ("duplicate id", [contexts[0]] * 2, 1, "unique lowercase keys"),
            ("reskin", contexts + [{**contexts[0], "id": "lookalike", "signal": "S10",
                                    "signal_key": "lookalike", "slots": {"name": "Nila", "name_si": "නිලා"}}],
             1, "raw context bank"),
            ("duplicate name", contexts[:-1] + [{**contexts[-1], "slots": {"name": " SAMAN "}}],
             1, "name slot values must be nonempty and unique"),
        ):
            with self.subTest(case=case):
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=count, contexts=self.write_contexts(bank))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertFalse(self.content.exists())

    def test_raw_bank_normalises_different_slot_keys_in_both_languages(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        original = contexts[0]
        lookalike = {**original, "id": "lookalike", "signal_key": "lookalike", "slots": {"person": "Nila", "person_si": "නිලා"}}
        for field in ("stem", "stem_si"):
            lookalike[field] = original[field].replace("ctx.name", "ctx.person")
            lookalike[field] = lookalike[field].replace("{span}", "{swap}").replace("{gaps}", "{span}").replace("{swap}", "{gaps}")
        contexts.append(lookalike)
        path = self.work / "raw.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("raw context bank", result.stderr)
        self.assertIn("English scenario similarity 1.000", result.stderr)
        self.assertIn("Sinhala scenario similarity 1.000", result.stderr)

    def test_every_context_covers_solver_givens_in_both_languages(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        canoe, cloth = contexts[2:4]
        canoe["stem"] = canoe["stem"].replace("${span}$ units long", "quite long")
        cloth["stem_si"] = cloth["stem_si"].replace("${gaps}$", "කිහිපයක")
        path = self.work / "givens.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context canoe-dock: English givens missing span", result.stderr)
        self.assertIn("context weaving: Sinhala givens missing gaps", result.stderr)
        self.assertFalse(self.content.exists())

        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        question["parts"] = [{"label": "a", "text": "Find the width.", "text_si": "පළල සොයන්න.", **answer}]
        part_variants = [
            ("Determine the bed width.", "පාත්ති පළල ගණනය කරන්න."),
            ("Calculate the lamp spacing.", "පහන් පරතරය කීය ද?"),
            ("The pier measures ${span}$ units.", "කොටසක දිග ලියන්න."),
            ("Work out each stripe's width.", "ඉරි ගණන ${gaps}$ කි."),
            ("Compute one team's stretch.", "කණ්ඩායමක කොටස සොයන්න."),
            ("Find one robot step length.", "චලන දුර ගණනය කරන්න."),
            ("State one runner's leg.", "ධාවකයකුගේ දුර දක්වන්න."),
            ("Measure one shelf opening.", "රාක්ක කොටසක පළල කීය ද?"),
            ("Work out one inspector's section.", "පරීක්ෂක කොටස සොයන්න."),
        ]
        for ctx, (en_part, si_part) in zip(contexts, part_variants):
            ctx["parts"] = {"a": {"text": en_part, "text_si": si_part}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=9, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_declared_givens_use_rendered_slot_in_both_languages(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        spec["solver"] = {"full_span": "2 * span", "width": "full_span / gaps"}
        spec["student_givens"] = ["full_span", "gaps"]
        for key in ("approach", "approach_si", "check"):
            spec["question"][key] = spec["question"][key].replace("{span}", "{full_span}")
        path = self.work / "declared.yaml"
        path.write_text(yaml.safe_dump(spec, sort_keys=False))
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:1]
        for key in ("stem", "stem_si"):
            contexts[0][key] = contexts[0][key].replace("{span}", "{full_span}")

        for field, language in (("stem", "English"), ("stem_si", "Sinhala")):
            with self.subTest(language=language):
                incomplete = {**contexts[0], field: contexts[0][field].replace("{full_span}", "{span}")}
                result = self.run_tool(path, count=1, contexts=self.write_contexts([incomplete]))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(f"{language} givens missing full_span", result.stderr)
                self.assertFalse(self.content.exists())

        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        row = yaml.safe_load(self.ledger.read_text())["variants"][0]
        given = 2 * row["params"]["span"]
        for field in ("stem", "stem_si"):
            self.assertIn(f"${given}$", row[field])
        self.assertEqual(Fraction(row["answers"]["width"]), Fraction(given, row["params"]["gaps"]))

    def test_declared_givens_validate_slot_names(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        path = self.work / "declared.yaml"
        for declaration, message in (
            (None, "nonempty list of slot names"),
            ([], "nonempty list of slot names"),
            ("span", "nonempty list of slot names"),
            ([["span"]], "nonempty list of slot names"),
            (["span", "span"], "must not repeat slot names"),
            (["span", "ctx.name"], "unknown slots ctx.name"),
        ):
            with self.subTest(declaration=declaration):
                spec["student_givens"] = declaration
                path.write_text(yaml.safe_dump(spec))
                result = self.run_tool(path, count=1)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.content.exists())

    def test_long_shared_parts_need_overrides_and_raw_check_includes_them(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        task = "Describe how the length of one piece can be found using your calculations."
        question["parts"] = [{"label": "a", "text": task, "text_si": "පළල සොයන්න.", **answer}]
        path = self.work / "parts.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context seedbeds: shared a.text is longer than a short task phrase", result.stderr)

        question["parts"][0]["text"] = "Find the width."
        for context, stem in zip(contexts[:2], (
            "Split ${span}$ seeds among ${gaps}$ trays.", "Share ${span}$ flags between ${gaps}$ doors.",
        )):
            context["stem"] = stem
            context["parts"] = {"a": {"text": " ".join([task] * 3), "text_si": "පළල සොයන්න."}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("raw context bank: FAIL context seedbeds / context puppet-stage:", result.stderr)

    def test_repeated_hardcoded_name_is_refused(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        for context in contexts[:2]:
            context["stem"] = "Nila helps here. " + context["stem"].replace("{ctx.name}", "Nila")
        path = self.work / "names.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("possible repeated name 'nila' also used by seedbeds", result.stderr)

    def test_repeated_non_actor_capitals_warn_without_refusing_the_bank(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        first, second = contexts[:2]
        first["stem"] = first["stem"].replace("behind the school", "behind a Grade 6 classroom on Monday")
        second["stem"] = second["stem"].replace("of the stage", "of the stage for a Grade 7 play on Monday")
        path = self.work / "capitals.yaml"
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        for token in ("grade", "monday"):
            self.assertIn(f"WARN context seedbeds / context puppet-stage: repeated capitalised token {token!r}",
                          result.stderr)

    def test_signal_table_checks_all_contexts(self):
        path = self.work / "signals.md"
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        rows = [f"| {row['signal']} | example | synthetic fact | {row['signal_source_url']} · 2026-01-01 | L01 | G6 | yes |\n"
                for row in contexts]
        path.write_text("".join(rows[:-1]))
        result = self.run_tool(count=1, extra=("--signals", path))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("context canal: signal S9 is not in the kept signal table", result.stderr)
        path.write_text("".join(rows))
        result = self.run_tool(count=1, extra=("--signals", path))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_signal_table_refuses_mismatched_source_url(self):
        path = self.work / "signals.md"
        first = yaml.safe_load(CONTEXTS.read_text())["contexts"][0]
        first["signal_source_url"] += "·update"
        run = self.write_contexts([first])
        url = first["signal_source_url"]

        def expand_with_source(source):
            path.write_text(f"| S1 | environment | synthetic fact | {source} · 2026-01-01 | L01 | G6 | yes |\n")
            return self.run_tool(count=1, contexts=run, extra=("--signals", path))

        result = expand_with_source("https://news.example.test/different")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("signal_source_url does not match the source URL for S1", result.stderr)
        self.assertFalse(self.content.exists())

        result = expand_with_source("no URL")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("S1: expected a source URL", result.stderr)

        for source in (url, f"<{url}>", f"[source]({url})"):
            with self.subTest(source=source):
                result = expand_with_source(source)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_capitalised_tokens_are_blocked_but_slots_and_overrides_are_allowed(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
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
                result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(f"shared a.{field}: capitalised token 'Nila'", result.stderr)
                if field != "text":
                    part[field] = answer[field]
        question["parts"][0]["text"] = "Help Nila find the width."
        contexts = contexts[:1]
        contexts[0]["parts"] = {"a": {"text": "Help Nila find the width.", "text_si": "පළල සොයන්න."}}
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_multipart_family_refuses_identical_or_near_identical_subpart_wording(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        question["parts"] = [{"label": "a", "text": "Find the width.", "text_si": "පළල සොයන්න.", **answer}]
        path = self.work / "multipart.yaml"
        path.write_text(yaml.safe_dump(spec))

        # Omitting part overrides leaves identical shared part text across both contexts.
        result = self.run_tool(path, count=2, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("English part (a) identical template phrasing", result.stderr)
        self.assertIn("Sinhala part (a) identical template phrasing", result.stderr)

        # Near-identical wording on a 5+ token part is also blocked.
        contexts[0]["parts"] = {"a": {"text": "Calculate the width of each gap.",
                                      "text_si": "එක් එක් පරතරයේ පළල සොයන්න."}}
        contexts[1]["parts"] = {"a": {"text": "Find the width of each gap.",
                                      "text_si": "එක් එක් පරතරයේ පළල ගණනය කරන්න."}}
        result = self.run_tool(path, count=2, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("English part (a) similarity", result.stderr)

        # Distinct, natural wording in both languages passes cleanly.
        contexts[0]["parts"] = {"a": {"text": "Work out the width of one seedling bed.",
                                      "text_si": "එක් පැළ පාත්තියක පළල සොයන්න."}}
        contexts[1]["parts"] = {"a": {"text": "How far apart are two neighbouring stage lamps?",
                                      "text_si": "ළඟ ළඟ ඇති පහන් දෙකක් අතර දුර කීය ද?"}}
        result = self.run_tool(path, count=2, contexts=self.write_contexts(contexts))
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
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        question = spec["question"]
        answer = {key: question.pop(key) for key in
                  ("approach", "approach_si", "final", "final_si", "check", "level")}
        answer["approach"] = "{ctx.name} divides the span.\n\n${span} \\div {gaps} = {width}$"
        answer["final_si"] = "{ctx.name_si} සලකුණු කළ එක් පරතරයක් ඒකක ${width}$ කි."
        question["parts"] = [{"label": "a", "text": "Use the cord.", "text_si": "නූල භාවිත කරන්න.",
                              "parts": [{"label": "i", "text": "Find the width.",
                                         "text_si": "පළල සොයන්න.", **answer}]}]
        contexts[0]["parts"] = {
            "a.i": {"text": "Find the width marked by {ctx.name}.",
                    "text_si": "{ctx.name_si} සලකුණු කළ පළල සොයන්න."}}
        path = self.work / "family.yaml"
        contexts = contexts[:1]
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)
        [item] = yaml.safe_load(self.content.read_text())["questions"]
        part = item["parts"][0]["parts"][0]
        self.assertEqual(part["text"], "Find the width marked by Saman.")
        self.assertTrue(part["approach"].startswith("Saman divides"))
        self.assertIn("සමන්", part["final_si"])
        self.assertNotIn("{ctx.", part["final_si"])

        contexts[0]["parts"]["a.ii"] = contexts[0]["parts"]["a.i"]
        path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(path, count=1, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("unknown part labels a.ii", result.stderr)

    def test_optional_grade_checks_bilingual_depth_before_any_output(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"]
        contexts[0]["stem_si"] = "${span}$ සහ ${gaps}$ දී ඇත. හිඩැස මනින්න."
        thin_path = self.work / "thin.yaml"
        thin_path.write_text(yaml.safe_dump(spec))
        result = self.run_tool(thin_path, count=9, extra=("--grade", "11"), contexts=self.write_contexts(contexts))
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

    def test_rejects_repeated_subparts_across_prior_runs(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        part = {
            "label": "a", "text": "Find the spacing.", "text_si": "පරතරය සොයන්න.",
            "approach": spec["question"].pop("approach"),
            "approach_si": spec["question"].pop("approach_si"),
            "final": spec["question"].pop("final"),
            "final_si": spec["question"].pop("final_si"),
            "check": spec["question"].pop("check"),
        }
        spec["question"]["parts"] = [part]
        path = self.work / "multipart.yaml"
        path.write_text(yaml.safe_dump(spec))
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        contexts[0]["parts"] = {"a": {"text": "Find the spacing between marks.", "text_si": "ලකුණු අතර පරතරය සොයන්න."}}
        contexts[1]["parts"] = {"a": {"text": "Find the spacing between marks.", "text_si": "ලකුණු අතර පරතරය සොයන්න."}}
        # Run 1 with context 0 succeeds and records parts in ledger
        result = self.run_tool(path, count=1, contexts=self.write_contexts([contexts[0]]))
        self.assertEqual(result.returncode, 0, result.stderr)
        prior = self.work / "prior.yaml"
        self.ledger.rename(prior)
        ledger_data = yaml.safe_load(prior.read_text())
        self.assertIn("parts", ledger_data["variants"][0])
        # Run 2 with context 1 (distinct stem, identical part text) is rejected against prior ledger
        result = self.run_tool(path, count=1, extra=("--prior-ledger", prior),
                               contexts=self.write_contexts([contexts[1]]))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("English part (a) identical template phrasing", result.stderr)
        self.assertIn("Sinhala part (a) identical template phrasing", result.stderr)

    def test_slot_based_distinct_subparts_pass_context_bank(self):
        spec = yaml.safe_load(FIXTURE.read_text())
        part = {
            "label": "a", "text": "Find the spacing.", "text_si": "පරතරය සොයන්න.",
            "approach": spec["question"].pop("approach"),
            "approach_si": spec["question"].pop("approach_si"),
            "final": spec["question"].pop("final"),
            "final_si": spec["question"].pop("final_si"),
            "check": spec["question"].pop("check"),
        }
        spec["question"]["parts"] = [part]
        path = self.work / "slot-parts.yaml"
        path.write_text(yaml.safe_dump(spec))
        contexts = yaml.safe_load(CONTEXTS.read_text())["contexts"][:2]
        contexts[0]["parts"] = {"a": {"text": "{ctx.prompt_en}", "text_si": "{ctx.prompt_si}"}}
        contexts[0].setdefault("slots", {}).update({
            "prompt_en": "Calculate the distance between two consecutive fence posts.",
            "prompt_si": "අනුක්‍රමික වැට කණු දෙකක් අතර දුර ගණනය කරන්න.",
        })
        contexts[1]["parts"] = {"a": {"text": "{ctx.prompt_en}", "text_si": "{ctx.prompt_si}"}}
        contexts[1].setdefault("slots", {}).update({
            "prompt_en": "Work out the gap separating adjacent lamp poles.",
            "prompt_si": "යාබද විදුලි කණු අතර හිඩැස කීය දැයි සොයන්න.",
        })
        result = self.run_tool(path, count=2, contexts=self.write_contexts(contexts))
        self.assertEqual(result.returncode, 0, result.stderr)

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
