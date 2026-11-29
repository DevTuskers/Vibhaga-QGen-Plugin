#!/usr/bin/env python3
"""test_build_staged.py — content.yaml → staged.json builder (golden output, determinism, refusals).

Every fixture is synthetic: English text, 00000000-…-4000-8000-… placeholder lesson uuids. The golden
run is byte-compared against tests/fixtures/staged-golden.json (regenerate with
`python3 tools/build-staged.py tests/fixtures/content.yaml --out tests/fixtures/staged-golden.json`).
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOL = ROOT / "tools" / "build-staged.py"
FIXTURE = HERE / "fixtures" / "content.yaml"
GOLDEN = HERE / "fixtures" / "staged-golden.json"
FIG = HERE / "fixtures" / "figures" / "q3.json"

L07 = "00000000-0000-4000-8000-000000000007"
L09 = "00000000-0000-4000-8000-000000000009"
UUID_RE = __import__("re").compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

BASE = {
    "id_seed": "w0-selftest",
    "difficulty": "easy",
    "lessons": {"L07": L07, "L09": L09},
    "figures": {"F1": "figures/q3.json"},
    "questions": [{
        "n": 1, "lessons": ["L07"], "stem": "A cuboid face measures 5 cm by 2 cm.",
        "stem_si": "සිංහල stem පරිවර්තනය",
        "approach": "length x width", "approach_si": "සිංහල approach පරිවර්තනය",
        "final": "10 cm^2", "final_si": "සිංහල final පරිවර්තනය",
    }],
}


def run_tool(spec_path, out_path):
    return subprocess.run([sys.executable, str(TOOL), str(spec_path), "--out", str(out_path)],
                          capture_output=True, text=True)


class BuildStagedTest(unittest.TestCase):
    SI_VALUE = "සිංහල පරිවර්තනය"
    # The 0024 key each English key needs — auto-filled by write_spec so a spec that is testing
    # some OTHER refusal (duplicate label, depth, lone approach) stays legal. Tests of the
    # bilingual rule itself set/pop these keys explicitly.
    SI_KEYS = {"stem": "stem_si", "text": "text_si", "approach": "approach_si", "final": "final_si"}

    def with_si(self, node):
        for en, si in self.SI_KEYS.items():
            if node.get(en) is not None and node.get(si) is None:
                node[si] = self.SI_VALUE
        for p in node.get("parts") or []:
            if isinstance(p, dict):
                self.with_si(p)

    def write_spec(self, spec, tmp, name="content.json"):
        for q in spec.get("questions") or []:
            if isinstance(q, dict):
                self.with_si(q)
        p = Path(tmp) / name
        p.write_text(json.dumps(spec), encoding="utf-8")
        return p

    def build(self, spec, tmp):
        spec_path = self.write_spec(spec, tmp)
        out = Path(tmp) / "staged.json"
        return spec_path, out, run_tool(spec_path, out)

    def assert_refuses(self, spec, tmp, needle):
        _, out, r = self.build(spec, tmp)
        self.assertEqual(r.returncode, 2, f"{needle}: expected refusal, got {r.returncode}: {r.stdout} {r.stderr}")
        self.assertIn(needle, r.stderr, f"stderr was: {r.stderr}")
        self.assertFalse(out.exists(), "refused run must not write the doc")

    # ---- happy path -------------------------------------------------------

    def test_golden(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "staged.json"
            r = run_tool(FIXTURE, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(out.read_bytes(), GOLDEN.read_bytes())

    def test_determinism(self):
        with tempfile.TemporaryDirectory() as tmp:
            one, two = Path(tmp) / "a.json", Path(tmp) / "b.json"
            self.assertEqual(run_tool(FIXTURE, one).returncode, 0)
            self.assertEqual(run_tool(FIXTURE, two).returncode, 0)
            self.assertEqual(one.read_bytes(), two.read_bytes())

    def test_output_passes_publish_local_rules(self):
        """Every staged question flagged, no exam key anywhere, ids are uuids, multipart shape right."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "staged.json"
            self.assertEqual(run_tool(FIXTURE, out).returncode, 0)
            doc = json.loads(out.read_text())
            self.assertEqual(set(doc), {"questions"})
            for q in doc["questions"]:
                self.assertEqual(q["difficulty_band"], "easy")
                self.assertTrue(UUID_RE.match(q["question_id"]))
                self.assertIs(type(q["question_number"]), int)
                self.assertEqual(q.get("ingestion_metadata", {}).get("needs_human_review"), True)
                self.assertNotIn("exam", q)
                self.assertIsInstance(q["question_text_sinhala"], str)
                self.assertTrue(q["lesson_ids"])
                for lid in q["lesson_ids"]:
                    self.assertTrue(UUID_RE.match(lid))
                if q["is_multipart"]:
                    self.assertEqual(q["answers"], [])
                    stack = list(q["sub_questions"])
                    while stack:
                        s = stack.pop()
                        self.assertTrue(UUID_RE.match(s["sub_question_id"]))
                        self.assertTrue(__import__("re").match(r"^[0-9A-Za-z]+$", s["label"]))
                        self.assertNotIn("exam", s)
                        stack += s["sub_questions"]
                        if not s["sub_questions"]:
                            a = s["sub_answer"]
                            self.assertTrue(UUID_RE.match(a["sub_answer_id"]))
                            self.assertTrue(a["approach"] and a["final_answer_latex"])
                else:
                    self.assertNotIn("sub_questions", q)
                    a = q["answers"][0]
                    self.assertTrue(UUID_RE.match(a["answer_id"]))
            # figure key F1 resolved into question 3's diagram_dsl
            self.assertEqual(doc["questions"][2]["diagram_dsl"], json.loads(FIG.read_text()))

    def test_ids_out_round_trips_through_publish_ids_loader(self):
        """--ids-out writes the question_ids in question order, in exactly the shape
        playground-publish.py's load_ids_file accepts (a non-empty list of unique uuids)."""
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "playground_publish", ROOT / "tools" / "playground-publish.py")
        pp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pp)
        with tempfile.TemporaryDirectory() as tmp:
            out, ids = Path(tmp) / "staged.json", Path(tmp) / "ids.json"
            r = subprocess.run([sys.executable, str(TOOL), str(FIXTURE),
                                "--out", str(out), "--ids-out", str(ids)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            want = [q["question_id"] for q in json.loads(out.read_text())["questions"]]
            self.assertTrue(want)
            self.assertEqual(json.loads(ids.read_text()), want)  # raw file: same order
            self.assertEqual(pp.load_ids_file(ids), want)         # and it loads as a publish set

    # ---- refusals (exit 2) ------------------------------------------------

    def test_refuses_invalid_family_signal_provenance(self):
        """Exercise signal_metadata through the independently callable staging builder."""
        for fields, error in (
            ({"signal_key": "river-tour", "signal_source_url": "https://news.example.test/river"},
             "requires a family reference"),
            ({"family_key": "routes"}, "family_key requires both signal_source_url and signal_key"),
            ({"family_key": "routes", "signal_source_url": "https://news.example.test/river"},
             "family_key requires both signal_source_url and signal_key"),
            ({"family_key": "routes", "signal_key": "river-tour"},
             "family_key requires both signal_source_url and signal_key"),
            ({"family_key": "routes", "signal_key": "river-tour",
              "signal_source_url": "https://news.example.test/" + "🏞" * 1024}, "HTTP(S) URL"),
        ):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as tmp:
                spec = copy.deepcopy(BASE)
                spec["questions"][0].update(fields)
                self.assert_refuses(spec, tmp, error)

    def test_refuse_duplicate_n(self):
        spec = copy.deepcopy(BASE)
        spec["questions"].append(copy.deepcopy(spec["questions"][0]))
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "duplicate question number")

    def test_refuse_unknown_lesson(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["lessons"] = ["L42"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "unknown lesson key")

    def test_refuse_non_uuid_lesson(self):
        spec = copy.deepcopy(BASE)
        spec["lessons"]["L07"] = "lesson-7"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "not a uuid")

    def test_difficulty_defaults_and_question_override(self):
        spec = copy.deepcopy(BASE)
        spec["difficulty"] = "medium"
        spec["questions"][0]["difficulty"] = "hard"
        default_question = copy.deepcopy(spec["questions"][0])
        default_question["n"] = 2
        default_question.pop("difficulty")
        spec["questions"].append(default_question)
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            bands = [q["difficulty_band"] for q in json.loads(out.read_text())["questions"]]
            self.assertEqual(bands, ["hard", "medium"])

    def test_refuse_missing_or_non_string_difficulty(self):
        for value in ("extreme", None, [], {"band": "easy"}):
            spec = copy.deepcopy(BASE)
            spec["difficulty"] = value
            with tempfile.TemporaryDirectory() as tmp:
                self.assert_refuses(spec, tmp, "must be easy, medium, or hard")
        spec = copy.deepcopy(BASE)
        spec.pop("difficulty")
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "must be easy, medium, or hard")

    def test_refuse_invalid_question_difficulty_override(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["difficulty"] = []
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "must be easy, medium, or hard")

    def test_refuse_unknown_figure_key(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["figure"] = "F9"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "unknown figure key")

    def test_refuse_missing_figure_file(self):
        spec = copy.deepcopy(BASE)
        spec["figures"]["F1"] = "figures/nope.json"
        spec["questions"][0]["figure"] = "F1"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "not found")

    def test_refuse_depth_3(self):
        spec = copy.deepcopy(BASE)
        leaf = {"label": "i", "text": "…", "approach": "…", "final": "…"}
        deep = {"label": "i", "text": "…", "approach": "…", "final": "…",
                "parts": [{"label": "x", "text": "…", "approach": "…", "final": "…", "parts": [leaf]}]}
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [{"label": "a", "text": "…", "parts": [deep]}]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "at most 2 levels")

    def test_refuse_duplicate_sibling_label(self):
        # two parts labelled `a` under one parent collide on the same uuid5 label path —
        # the builder must refuse rather than emit duplicate sub_question_ids.
        spec = copy.deepcopy(BASE)
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [
                                    {"label": "a", "text": "…", "approach": "…", "final": "…"},
                                    {"label": "a", "text": "…", "approach": "…", "final": "…"},
                                ]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "duplicate part label")

    def test_refuse_duplicate_nested_label(self):
        # same collision one level down — grandchildren of `a`.
        spec = copy.deepcopy(BASE)
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [{"label": "a", "text": "…", "parts": [
                                    {"label": "i", "text": "…", "approach": "…", "final": "…"},
                                    {"label": "i", "text": "…", "approach": "…", "final": "…"},
                                ]}]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "duplicate part label")

    def test_same_label_under_different_parents_is_fine(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [
                                    {"label": "a", "text": "…", "parts": [
                                        {"label": "i", "text": "…", "approach": "…", "final": "…"}]},
                                    {"label": "b", "text": "…", "parts": [
                                        {"label": "i", "text": "…", "approach": "…", "final": "…"}]},
                                ]}
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_refuse_leaf_without_answer(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [{"label": "a", "text": "…"}]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "leaf part needs")

    def test_refuse_parts_plus_whole_answer(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["parts"] = [{"label": "a", "text": "…", "approach": "…", "final": "…"}]
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "either parts OR a whole answer")

    def test_refuse_non_bare_labels(self):
        for label in ["(a)", "a)", "a.", "(i)", "a :"]:
            spec = copy.deepcopy(BASE)
            spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                    "parts": [{"label": label, "text": "…", "approach": "…", "final": "…"}]}
            with tempfile.TemporaryDirectory() as tmp:
                self.assert_refuses(spec, tmp, "BARE")

    def test_refuse_missing_id_seed(self):
        spec = copy.deepcopy(BASE)
        del spec["id_seed"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "id_seed")

    def test_refuse_empty_questions(self):
        spec = copy.deepcopy(BASE)
        spec["questions"] = []
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "nonempty")

    def test_refuse_unknown_keys(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["stemp"] = "typo"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "unknown question keys")

    def test_refuse_lone_approach(self):
        # deleting 'final' also strands 'final_si' — the pair refusal fires first either way
        spec = copy.deepcopy(BASE)
        del spec["questions"][0]["final"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "as a pair")

    # ---- actor-only leaf keys: check / level (W10) --------------------------

    def test_check_and_level_keys_never_reach_staged(self):
        """Golden: staged output is byte-identical whether or not the leaves carry
        `check:`/`level:` — the keys are actor-only, never emitted."""
        import yaml
        spec = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
        spec["questions"][0]["check"] = "5 * 2 == 10"
        spec["questions"][0]["level"] = "R"
        nested = spec["questions"][1]["parts"][1]["parts"][0]
        nested["check"] = "10 / 2 == 5"
        nested["level"] = "M"
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "figures").mkdir()          # figure paths resolve beside the spec
            (Path(tmp) / "figures" / "q3.json").write_bytes(FIG.read_bytes())
            spec_path = Path(tmp) / "content.yaml"
            spec_path.write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False),
                                 encoding="utf-8")
            a, b = Path(tmp) / "plain.json", Path(tmp) / "with-keys.json"
            self.assertEqual(run_tool(FIXTURE, a).returncode, 0)
            self.assertEqual(run_tool(spec_path, b).returncode, 0)
            self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_bad_level_refused(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["level"] = "X"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "one of R, M, H")

    def test_nonstring_check_refused(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["check"] = ["40 * 23 == 920"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "string expression")

    # ---- actor-only question keys: blueprint_id / blueprint_seed (W10d) -----

    def test_blueprint_provenance_keys_never_reach_staged(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["blueprint_id"] = "rect-perimeter"
        spec["questions"][0]["blueprint_seed"] = 7
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("blueprint", out.read_text(encoding="utf-8"))

    def test_refuse_two_questions_one_blueprint(self):
        """Owner ruling 2026-10-03: at most one variant per blueprint per batch — two variants
        read as one question to a student."""
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["blueprint_id"] = "rect-perimeter"
        spec["questions"][0]["blueprint_seed"] = 7
        q2 = copy.deepcopy(spec["questions"][0])
        q2["n"], q2["blueprint_seed"] = 2, 8
        spec["questions"].append(q2)
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "both instantiate blueprint 'rect-perimeter'")
        spec["questions"][1]["blueprint_id"] = "other-blueprint"     # different ids are fine
        with tempfile.TemporaryDirectory() as tmp:
            _, _, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_refuse_bad_blueprint_id_and_seed(self):
        for kw, needle in [
                ({"blueprint_id": "Bad_Id", "blueprint_seed": 7}, "blueprint_id"),
                ({"blueprint_id": "ok-id", "blueprint_seed": "7"}, "blueprint_seed"),
                ({"blueprint_id": "ok-id"}, "as a pair"),
                ({"blueprint_seed": 7}, "as a pair")]:
            spec = copy.deepcopy(BASE)
            spec["questions"][0].update(kw)
            with tempfile.TemporaryDirectory() as tmp:
                self.assert_refuses(spec, tmp, needle)

    def test_meta_keys_on_a_container_are_refused(self):
        """`check:`/`level:` on a node WITH parts would be silently ignored — the walkers
        only visit leaves — so build-staged refuses instead of letting it look checked."""
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["parts"] = [
            {"label": "a", "text": "t", "approach": "x", "final": "1"}]
        del spec["questions"][0]["approach"], spec["questions"][0]["final"]
        spec["questions"][0]["check"] = "1 == 1"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "leaf-only")
        spec2 = copy.deepcopy(BASE)
        spec2["questions"][0]["parts"] = [
            {"label": "a", "text": "t", "level": "M", "parts": [
                {"label": "i", "text": "t", "approach": "x", "final": "1"}]}]
        # _si keys travel with the pair — the whole-answer+parts refusal would fire first
        del spec2["questions"][0]["approach"], spec2["questions"][0]["final"]
        spec2["questions"][0].pop("approach_si", None); spec2["questions"][0].pop("final_si", None)
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec2, tmp, "leaf-only")


    # ---- '<digits>. ' lead-in → WARN, never a refusal (W12 A8) -----------------

    def test_ordered_list_lead_warns_not_fails(self):
        """A field opening '2. …' would render as a markdown ordered list — WARN naming the
        field, but the doc still builds (exit 0)."""
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["stem"] = "2. A cuboid face measures 5 cm by 2 cm."
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("WARN", r.stderr)
            self.assertIn(".stem starts with '2.'", r.stderr)
            self.assertTrue(out.exists())

    def test_ordered_list_lead_on_part_fields(self):
        """Part text / approach / final are student-facing too — each warns, named."""
        spec = copy.deepcopy(BASE)
        spec["questions"][0] = {"n": 1, "lessons": ["L07"], "stem": "…",
                                "parts": [{"label": "a", "text": "  12. Measure the edge.",
                                           "approach": "3. Add the lengths.",
                                           "final": "1. 14 cm"}]}
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(".text starts with '12.'", r.stderr)
            self.assertIn(".approach starts with '3.'", r.stderr)
            self.assertIn(".final starts with '1.'", r.stderr)
            self.assertTrue(out.exists())

    def test_decimal_lead_does_not_warn(self):
        """'3.14 …' is not a markdown list marker (no space after the dot) — no WARN."""
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["stem"] = "3.14 is an approximation of pi."
        with tempfile.TemporaryDirectory() as tmp:
            _, out, r = self.build(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("WARN", r.stderr)
            self.assertTrue(out.exists())


class BilingualTest(unittest.TestCase):
    """The 0024 contract: every student field carries its *_si twin; build-staged refuses a
    missing, a Sinhala-in-English, or a copied side (identical maths-only allowed
    except in an approach)."""
    K = BuildStagedTest

    def write_spec(self, spec, tmp):
        p = Path(tmp) / "content.json"
        p.write_text(json.dumps(spec), encoding="utf-8")
        return p

    def run_spec(self, spec, tmp):
        out = Path(tmp) / "staged.json"
        return out, run_tool(self.write_spec(spec, tmp), out)

    def good(self):
        spec = copy.deepcopy(BASE)
        spec["questions"][0]["parts"] = [
            {"label": "a", "text": "Part a.", "text_si": "කොටස අ.",
             "approach": "Do it.", "approach_si": "කරන්න.", "final": "$y = 2$",
             "final_si": "$y = 2$",
             "parts": [{"label": "i", "text": "Sub i.", "text_si": "උපකොටස i.",
                        "approach": "Deep.", "approach_si": "ගැඹුරු.", "final": "$z$",
                        "final_si": "$z$"}]},
        ]
        del spec["questions"][0]["approach"], spec["questions"][0]["final"]
        del spec["questions"][0]["approach_si"], spec["questions"][0]["final_si"]
        return spec

    def assert_refuses(self, spec, tmp, needle):
        out, r = self.run_spec(spec, tmp)
        self.assertEqual(r.returncode, 2, f"{needle}: {r.stdout} {r.stderr}")
        self.assertIn(needle, r.stderr)

    def test_emits_all_eight_keys_nested_and_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = self.good()
            out, r = self.run_spec(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            doc = json.loads(out.read_text())
            q = doc["questions"][0]
            self.assertEqual(q["question_text_sinhala"], spec["questions"][0]["stem_si"])
            leaf = q["sub_questions"][0]["sub_questions"][0]
            self.assertEqual(leaf["text_sinhala"], "උපකොටස i.")
            sa = leaf["sub_answer"]
            for k in ("approach", "approach_sinhala", "final_answer_latex",
                      "final_answer_latex_sinhala"):
                self.assertIn(k, sa)
            # whole-question answer (BASE's q1 has approach/final — strip the parts we added)
            out2 = Path(tmp) / "s2.json"
            r2 = run_tool(self.write_spec(copy.deepcopy(BASE), tmp), out2)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            a = json.loads(out2.read_text())["questions"][0]["answers"][0]
            self.assertEqual(a["approach_sinhala"], BASE["questions"][0]["approach_si"])
            self.assertEqual(a["final_answer_latex_sinhala"], BASE["questions"][0]["final_si"])

    def test_refuses_identical_maths_only_approach(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = self.good()
            leaf = spec["questions"][0]["parts"][0]["parts"][0]
            leaf["approach"] = leaf["approach_si"] = "$2 + 3 = 5$"
            self.assert_refuses(spec, tmp, "identical maths-only")

    def test_refuses_each_missing_si(self):
        for pop in ("stem_si",):
            spec = self.good(); spec["questions"][0].pop(pop)
            with tempfile.TemporaryDirectory() as tmp:
                self.assert_refuses(spec, tmp, "stem_si")
        spec = self.good(); spec["questions"][0]["parts"][0].pop("text_si")
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "text_si")
        spec = self.good(); spec["questions"][0]["parts"][0]["parts"][0].pop("approach_si")
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "approach_si")
        spec = self.good(); spec["questions"][0]["parts"][0]["parts"][0].pop("final_si")
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "final_si")

    def test_refuses_sinhala_in_the_english_side(self):
        spec = self.good(); spec["questions"][0]["stem"] = "සිංහල in the English key"
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "contains Sinhala")

    def test_refuses_english_prose_copied_into_si(self):
        spec = self.good()
        spec["questions"][0]["parts"][0]["approach_si"] = "Just the English approach again."
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_refuses(spec, tmp, "copy of English prose")

    def test_allows_identical_maths_only_si(self):
        spec = self.good()
        spec["questions"][0]["parts"][0]["parts"][0]["final"] = "$x = 4$"
        spec["questions"][0]["parts"][0]["parts"][0]["final_si"] = "$x = 4$"
        with tempfile.TemporaryDirectory() as tmp:
            out, r = self.run_spec(spec, tmp)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
