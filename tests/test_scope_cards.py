#!/usr/bin/env python3
"""test_scope_cards.py — offline suite for tools/scope-cards.py.

Fixture corpus: tests/fixtures/scope-corpus/maths/grade-06 — two synthetic lessons (English filler,
structural Sinhala heading keywords only; this is a public repo, no real corpus text may appear).
Every test copies the fixture into a temp dir so the tree can be drafted into.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOL = ROOT / "tools" / "scope-cards.py"
FIXTURE = HERE / "fixtures" / "scope-corpus"

_spec = importlib.util.spec_from_file_location("scope_cards", TOOL)
sc = importlib.util.module_from_spec(_spec)   # for KW_EXAMPLE etc. — no Sinhala literals here
_spec.loader.exec_module(sc)

CURATED = {
    "status": "drafted",
    "not_taught": [{"concept": "quokka-counting", "why": "not part of this lesson",
                    "probes": ["qq-not-a-word"]},
                   {"concept": "wombat-weighing", "why": "also not part of this lesson",
                    "probes": ["ww-not-a-word"]}],
    "prerequisites": [],
    "difficulty_hooks": [{"level": "M", "hook": "a routine-then-twist hook"},
                         {"level": "H", "hook": "a non-routine hook"}],
}


def run_tool(args):
    return subprocess.run([sys.executable, str(TOOL), *args],
                          capture_output=True, text=True, cwd=ROOT)


class ScopeCardsTest(unittest.TestCase):
    def make_corpus(self, tmp) -> Path:
        work = Path(tmp) / "corpus"
        shutil.copytree(FIXTURE, work)
        return work

    def draft(self, corpus, *extra):
        return run_tool(["draft", "--grade", "6", "--corpus", str(corpus), *extra])

    def check(self, corpus, *extra):
        return run_tool(["check", "--grade", "6", "--corpus", str(corpus), *extra])

    def cards_dir(self, corpus) -> Path:
        return corpus / "maths" / "grade-06" / "scope-cards"

    def load_card(self, corpus, stem):
        return yaml.safe_load((self.cards_dir(corpus) / f"{stem}.yaml").read_text(encoding="utf-8"))

    def curate(self, corpus, stem, curated):
        p = self.cards_dir(corpus) / f"{stem}.yaml"
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        doc["curated"] = curated
        p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=1_000_000),
                     encoding="utf-8")

    def curate_all(self, corpus, curated=None):
        for stem in ("01-Alpha", "02-Beta"):
            self.curate(corpus, stem, dict(curated or CURATED))

    # ---- draft ---------------------------------------------------------------

    def test_draft_output_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            r = self.draft(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            card = self.load_card(corpus, "01-Alpha")
            self.assertEqual(card["schema_version"], 1)
            self.assertEqual(card["grade"], 6)
            self.assertEqual(card["subject"], "Mathematics")
            self.assertEqual(card["medium"], "si")
            self.assertEqual(card["lesson_number"], 1)
            self.assertEqual(card["title_en"], "Alpha")
            self.assertEqual(card["term"], 1)
            self.assertEqual(card["periods"], 2)
            self.assertEqual(card["syllabus_refs"], ["1.1"])
            self.assertEqual(card["source"]["file"], "lessons/01-Alpha.md")
            self.assertEqual(len(card["source"]["sha256"]), 64)
            g = card["generated"]
            self.assertEqual(set(g), {"sections", "vocabulary", "phrases", "worked_examples",
                                      "exercises", "activities", "figure_kinds", "figures",
                                      "tables", "summary"})
            self.assertIn({"number": "1.1", "title": "First topic"}, g["sections"])
            self.assertIn({"number": None, "title": "සාරාංශය"}, g["sections"])
            self.assertIn("alpha term", g["vocabulary"])
            self.assertIn("beta term", g["vocabulary"])
            self.assertIn("shared term", g["vocabulary"])
            self.assertNotIn("Source:", g["vocabulary"])
            self.assertNotIn("පියවර 1", g["vocabulary"])   # step labels are dropped
            wex = g["worked_examples"]
            self.assertEqual(len(wex), 1)
            self.assertEqual(wex[0]["heading"], "නිදසුන 1")
            self.assertEqual(wex[0]["section"], "1.1")
            self.assertEqual(wex[0]["anchor"], "fx-01-p001-u006")
            self.assertIn("zebra", wex[0]["excerpt"])
            ex = g["exercises"]
            self.assertEqual(len(ex), 1)
            self.assertEqual(ex[0]["section"], "1.1")
            self.assertEqual(ex[0]["items"], ["(1) Do the first drill.", "(2) Do the second drill."])
            acts = g["activities"]
            self.assertEqual(len(acts), 1)
            self.assertIn("Fold the paper strip", acts[0]["excerpt"])
            self.assertEqual(g["figure_kinds"], [{"concept": "alpha", "count": 1},
                                                 {"concept": "drawing", "count": 1}])
            self.assertEqual(g["figures"], 1)
            self.assertEqual(g["tables"], 0)
            self.assertEqual(g["summary"], ["First summary bullet.", "Second summary bullet."])
            self.assertEqual(card["curated"]["status"], "todo")
            # lesson 2 — a Table block and a මිශ්‍ර අභ්‍යාසය with both item styles
            card2 = self.load_card(corpus, "02-Beta")
            g2 = card2["generated"]
            self.assertEqual(g2["tables"], 1)
            self.assertEqual(g2["figures"], 0)
            self.assertEqual(len(g2["exercises"]), 1)
            self.assertEqual(g2["exercises"][0]["items"],
                             ["(1) First mixed drill.", "(2) Second mixed drill as a numbered paragraph."])

    def test_draft_rerun_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.assertEqual(self.draft(corpus).returncode, 0)
            snap = {p.name: p.read_bytes() for p in self.cards_dir(corpus).glob("*.yaml")}
            r = self.draft(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("unchanged", r.stdout)
            for p in self.cards_dir(corpus).glob("*.yaml"):
                self.assertEqual(p.read_bytes(), snap[p.name])

    def test_draft_preserves_curated(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            curated = dict(CURATED)
            curated["not_taught"] = [{"concept": "hand written", "why": "w", "probes": ["qq1", "qq2"]}]
            self.curate(corpus, "01-Alpha", curated)
            r = self.draft(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.load_card(corpus, "01-Alpha")["curated"], curated)

    def test_draft_lessons_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            r = self.draft(corpus, "--lessons", "1")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((self.cards_dir(corpus) / "01-Alpha.yaml").is_file())
            self.assertFalse((self.cards_dir(corpus) / "02-Beta.yaml").exists())
            r = self.draft(corpus, "--lessons", "9")
            self.assertEqual(r.returncode, 2)
            self.assertIn("not published", r.stderr)

    def test_draft_lessons_filter_phrases_grade_wide(self):
        # phrases depend on every lesson in the grade — a filtered draft must still read
        # the other lessons for document frequency, so the card is byte-identical
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.assertEqual(self.draft(corpus).returncode, 0)
            full = (self.cards_dir(corpus) / "01-Alpha.yaml").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.assertEqual(self.draft(corpus, "--lessons", "1").returncode, 0)
            self.assertEqual((self.cards_dir(corpus) / "01-Alpha.yaml").read_bytes(), full)

    def test_draft_phrases_bank(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.assertEqual(self.draft(corpus).returncode, 0)
            g = self.load_card(corpus, "01-Alpha")["generated"]
            ph = g["phrases"]
            self.assertIsInstance(ph, list)
            self.assertLessEqual(len(ph), 40)
            # emphasis terms — bolds AND data-source-color spans, cleaned
            self.assertIn("coloured phrase", ph)        # span term, not just bolds
            self.assertIn("edge case rule", ph)         # trailing '.' stripped
            self.assertIn("place value", ph)            # standalone digit token removed
            # dropped: too short, all-digits, keyword-bearing
            self.assertNotIn("pi", ph)
            self.assertNotIn("42", ph)
            self.assertFalse(any(t.startswith(sc.KW_EXAMPLE) for t in ph), ph)
            self.assertFalse(any(t.startswith(sc.KW_EXAMPLE) for t in g["vocabulary"]))
            # figure Source-text bullets ARE mined — a term printed only there still counts
            self.assertIn("figure-only term", ph)
            self.assertIn("figure-only term", g["vocabulary"])
            # but a structural-label bullet in Source text is dropped…
            self.assertFalse(any("recap" in t for t in ph), ph)
            self.assertFalse(any("recap" in t for t in g["vocabulary"]))
            # …and a bold inside the figure's Description is never mined
            self.assertNotIn("desc-only term", ph)
            self.assertNotIn("desc-only term", g["vocabulary"])
            # section-title words ≥4 letters, grade document frequency ≤ 50%
            self.assertIn("mosaic", ph)
            self.assertIn("patterns", ph)
            self.assertNotIn("topic", ph)               # in both lessons' section titles
            # recurring prose words: ≥4× in this lesson, DF ≤ 25% of lessons
            self.assertIn("zigzag", ph)
            self.assertNotIn("paired", ph)              # 4× here AND in lesson 2 → DF 2
            # vocabulary keeps digit tokens; phrases drops them
            self.assertIn("place value 10", g["vocabulary"])
            self.assertNotIn("place value 10", ph)
            g2 = self.load_card(corpus, "02-Beta")["generated"]
            self.assertEqual(g2["phrases"], ["gamma term", "shared term"])

    def test_draft_phrases_cap_40(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            lesson = corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md"
            extra = " ".join(f"**wterm{i:02d} zed**" for i in range(45))
            lesson.write_text(lesson.read_text(encoding="utf-8") + f"\nMore {extra} here.\n",
                              encoding="utf-8")
            self.assertEqual(self.draft(corpus).returncode, 0)
            ph = self.load_card(corpus, "01-Alpha")["generated"]["phrases"]
            self.assertEqual(len(ph), 40)
            self.assertIn("wterm00 zed", ph)            # first-seen order survives the cap

    # ---- check ---------------------------------------------------------------

    def test_clean_term_structural_label_word_boundary(self):
        # keyword as a word — followed by space/digit/end — is a label: dropped
        self.assertIsNone(sc.clean_term(sc.KW_EXAMPLE + " 3"))
        self.assertIsNone(sc.clean_term(sc.KW_STEP + " 2"))
        self.assertIsNone(sc.clean_term(sc.KW_EXAMPLE))
        # an inflected word that merely starts with the keyword's letters is a term: kept
        inflected = sc.KW_EXAMPLE + "\u0dd9" + "\u0d9a"      # keyword + vowel sign + consonant
        self.assertEqual(sc.clean_term(inflected), inflected)
        self.assertEqual(sc.clean_term("**" + inflected + "**"), inflected)

    def test_enough_letters_sinhala_floor_is_two(self):
        # a 1-consonant token still drops (the conjunction case)…
        self.assertIsNone(sc.clean_term("\u0d9a"))
        # …but a real 2-consonant lesson term is kept — consonants count, signs don't
        self.assertEqual(sc.clean_term("\u0d9a\u0ddc\u0dc0"), "\u0d9a\u0ddc\u0dc0")
        # pure-ASCII terms still need 3 letters
        self.assertIsNone(sc.clean_term("ab"))
        self.assertEqual(sc.clean_term("abc"), "abc")
        # section words sit higher: Sinhala ≥3, ASCII ≥4
        self.assertFalse(sc.enough_letters("\u0d9a\u0ddc\u0dc0", "section"))
        self.assertTrue(sc.enough_letters("\u0d9a\u0ddc\u0dc0\u0dbd", "section"))
        self.assertFalse(sc.enough_letters("abc", "section"))
        self.assertTrue(sc.enough_letters("abcd", "section"))

    def test_letter_count_counts_real_letters_only(self):
        # Sinhala independent vowels (0D85–0D96) and consonants (0D9A–0DC6) + ASCII letters
        self.assertEqual(sc.letter_count("\u0d85"), 1)                  # අ independent vowel
        self.assertEqual(sc.letter_count("\u0d9a\u0dd9"), 1)            # consonant + vowel sign
        self.assertEqual(sc.letter_count("\u0d9a\u0dca\u0d9a"), 2)      # the virama is not a letter
        self.assertEqual(sc.letter_count("\u0d9a\u200d\u0d9a"), 2)      # ZWJ is not a letter
        self.assertEqual(sc.letter_count("\u0dd9\u0dca"), 0)            # signs alone: no letters
        self.assertEqual(sc.letter_count("abc"), 3)
        self.assertEqual(sc.letter_count("a\u0d9a1"), 2)

    def test_check_passes_on_curated_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("2 card(s) · 2 passed · 0 failed", r.stdout)

    def test_check_fails_status_todo(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("todo", r.stdout)

    def test_check_fails_missing_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus, "--lessons", "1")
            self.curate(corpus, "01-Alpha", CURATED)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("no scope card", r.stdout)

    def test_check_fails_stale_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            lesson = corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md"
            lesson.write_text(lesson.read_text(encoding="utf-8") + "\nextra line\n",
                              encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("stale", r.stdout)

    def test_check_fails_hand_edited_generated(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            p = self.cards_dir(corpus) / "01-Alpha.yaml"
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            doc["generated"]["figures"] += 1
            p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("generated differs", r.stdout)
            self.assertIn("phrases depend on every lesson in the grade", r.stdout)

    def test_check_fails_hand_edited_phrases(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            p = self.cards_dir(corpus) / "01-Alpha.yaml"
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            doc["generated"]["phrases"].append("bogus phrase")
            p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("generated differs", r.stdout)

    def test_check_fails_probe_present_in_lesson(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "not_taught": [{"concept": "zebra-crossing", "why": "wrong guess",
                                "probes": ["zebra"]}],   # 'zebra' IS in the lesson
            })
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("OCCURS", r.stdout)

    def test_probe_nfc_and_ascii_case_insensitive(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            # an NFD probe still matches the NFC 'café' in the lesson; 'ZEBRA' case-folds
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "not_taught": [{"concept": "a", "why": "w", "probes": ["café"]},
                               {"concept": "b", "why": "w", "probes": ["ZEBRA"]}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stdout.count("OCCURS"), 2, r.stdout)

    def test_probe_ascii_word_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            # 'erm' is only a substring of 'term', never a standalone word — OK
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "not_taught": [{"concept": "a", "why": "w", "probes": ["erm"]},
                               {"concept": "b", "why": "w", "probes": ["qq-x"]}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout)
            # 'term' IS a whole word in the lesson ('alpha term')
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "not_taught": [{"concept": "a", "why": "w", "probes": ["term"]},
                               {"concept": "b", "why": "w", "probes": ["qq-x"]}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("OCCURS", r.stdout)

    def test_check_fails_wrong_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            p = self.cards_dir(corpus) / "01-Alpha.yaml"
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            doc["source"]["file"] = "lessons/02-Beta.md"
            p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("source.file must be", r.stdout)

    def test_check_fails_missing_generated_and_curated(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            p = self.cards_dir(corpus) / "01-Alpha.yaml"
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            del doc["generated"], doc["curated"]
            p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("generated must be a mapping", r.stdout)
            self.assertIn("curated must be a mapping", r.stdout)

    def test_check_fails_orphan_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            (self.cards_dir(corpus) / "99-Gamma.yaml").write_text(
                "schema_version: 1\n", encoding="utf-8")
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("99-Gamma.yaml FAIL: card has no published lesson", r.stdout)

    def test_check_fails_not_taught_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            for n in (1, 6):
                nt = [{"concept": f"c{i}", "why": "w", "probes": ["qq-x"]} for i in range(n)]
                self.curate(corpus, "02-Beta", {**CURATED, "not_taught": nt})
                r = self.check(corpus)
                self.assertEqual(r.returncode, 1, f"n={n}: {r.stdout}")
                self.assertIn("2-5", r.stdout)

    def test_check_fails_bad_prerequisites(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            for ref, needle in [("grade-06/03", "lower-numbered"),
                                ("grade-06/02", "lower-numbered"),
                                ("grade-07/01", "this grade"),
                                ("grade-06:free text", "grade < 6"),
                                ("grade-08:free text", "grade < 6"),
                                ("lesson-01", "unrecognised")]:
                self.curate(corpus, "02-Beta", {
                    **CURATED, "prerequisites": [{"lesson": ref, "why": "w"}]})
                r = self.check(corpus)
                self.assertEqual(r.returncode, 1, f"{ref}: {r.stdout}")
                self.assertIn(needle, r.stdout, f"{ref}: {r.stdout}")
            # a lower-numbered lesson that has no card at all
            self.curate(corpus, "01-Alpha", {
                **CURATED, "prerequisites": [{"lesson": "grade-06/00", "why": "w"}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("no scope card", r.stdout)
            # and the good forms pass
            self.curate(corpus, "01-Alpha", CURATED)
            self.curate(corpus, "02-Beta", {
                **CURATED,
                "prerequisites": [{"lesson": "grade-06/01", "why": "alpha terms reused"},
                                  {"lesson": "grade-05:counting within 100", "why": "earlier grade"}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout)

    def test_check_uses_syllabus_order_for_same_grade_prerequisites(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            manifest = corpus / "maths" / "grade-06" / "manifest.yaml"
            original = manifest.read_text(encoding="utf-8")
            manifest.write_text(original + "\nsyllabus_order: [2, 1]\n",
                                encoding="utf-8")
            self.draft(corpus)
            self.curate_all(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED, "prerequisites": [{"lesson": "grade-06/02", "why": "taught first"}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout)

            self.curate(corpus, "02-Beta", {
                **CURATED, "prerequisites": [{"lesson": "grade-06/01", "why": "taught later"}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("not earlier in the syllabus teaching order", r.stdout)

    def test_check_fails_hook_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate_all(corpus)
            for n in (1, 5):
                hooks = [{"level": "M", "hook": f"h{i}"} for i in range(n)]
                self.curate(corpus, "02-Beta", {**CURATED, "difficulty_hooks": hooks})
                r = self.check(corpus)
                self.assertEqual(r.returncode, 1, f"hooks={n}: {r.stdout}")
                self.assertIn("2-4", r.stdout)
            # bad level
            self.curate(corpus, "02-Beta", {
                **CURATED, "difficulty_hooks": [{"level": "R", "hook": "x"}, {"level": "M", "hook": "y"}]})
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1)
            self.assertIn("level", r.stdout)

    # ---- curated grounds (W12 A9) --------------------------------------------

    def test_grounds_occurring_strings_pass(self):
        """grounds strings present in the lesson text — including figure Description/Concepts
        lines — pass; 'desc-only term' lives only on the figure's **Description:** line and
        'drawing' only on **Concepts:**."""
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "difficulty_hooks": [
                    {"level": "M", "hook": "uses the described drawing",
                     "grounds": ["desc-only term", "drawing"]},   # figure-meta only words
                    {"level": "H", "hook": "zebra twist", "grounds": ["zebra", "ZEBRA"]}],
                "prerequisites": [{"lesson": "grade-05:earlier", "why": "w",
                                   "grounds": ["alpha term"]}],
            })
            self.curate(corpus, "02-Beta", CURATED)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertNotIn("01-Alpha.yaml WARN", r.stdout)   # every 01 entry is grounded
            self.assertIn("02-Beta.yaml WARN", r.stdout)       # 02's two hooks have none

    def test_grounds_missing_string_fails(self):
        """A grounds string absent from the lesson is a FAIL naming card, entry and string."""
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "difficulty_hooks": [
                    {"level": "M", "hook": "h", "grounds": ["zebra", "qq-not-in-lesson"]},
                    {"level": "H", "hook": "h2", "grounds": ["zebra"]}],
            })
            self.curate(corpus, "02-Beta", CURATED)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("01-Alpha.yaml FAIL", r.stdout)
            self.assertIn("difficulty_hooks[0]", r.stdout)
            self.assertIn("qq-not-in-lesson", r.stdout)
            self.assertIn("does not occur in the lesson text", r.stdout)
            self.assertIn("02-Beta.yaml OK", r.stdout)

    def test_grounds_warn_once_per_card_for_ungrounded(self):
        """Entries without `grounds` → exactly ONE WARN line per card carrying the count —
        02-Beta has 2 hooks + 0 prerequisites ungrounded → count 2 on one line."""
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "difficulty_hooks": [
                    {"level": "M", "hook": "h", "grounds": ["zebra"]},
                    {"level": "H", "hook": "h2"}],            # ungrounded
                "prerequisites": [{"lesson": "grade-05:x", "why": "w",
                                   "grounds": []}],            # empty list grounds nothing
            })
            self.curate(corpus, "02-Beta", CURATED)            # 2 hooks, no grounds
            r = self.check(corpus)
            self.assertEqual(r.returncode, 0, r.stdout)
            warn_lines = [l for l in r.stdout.splitlines() if "WARN" in l]
            self.assertEqual(len(warn_lines), 2, r.stdout)     # one per card, not per entry
            self.assertIn("01-Alpha.yaml WARN: 2", warn_lines[0])
            self.assertIn("02-Beta.yaml WARN: 2", warn_lines[1])

    def test_grounds_bad_shape_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            self.curate(corpus, "01-Alpha", {
                **CURATED,
                "difficulty_hooks": [{"level": "M", "hook": "h", "grounds": "zebra"},
                                     {"level": "H", "hook": "h2", "grounds": [""]}],
            })
            self.curate(corpus, "02-Beta", CURATED)
            r = self.check(corpus)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertEqual(r.stdout.count("grounds must be a list of nonempty strings"), 2,
                             r.stdout)

    def test_draft_preserves_grounds(self):
        """Re-running draft must carry an existing card's grounds through (curated block is
        preserved wholesale)."""
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            self.draft(corpus)
            grounded = {**CURATED, "difficulty_hooks": [
                {"level": "M", "hook": "h", "grounds": ["zebra"]},
                {"level": "H", "hook": "h2", "grounds": ["alpha term"]}]}
            self.curate_all(corpus, grounded)
            r = self.draft(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            card = self.load_card(corpus, "01-Alpha")
            self.assertEqual(card["curated"]["difficulty_hooks"][0]["grounds"], ["zebra"])

    # ---- refusals (exit 2) ---------------------------------------------------

    def test_refuse_grade_with_no_corpus_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            for cmd in ("draft", "check"):
                r = run_tool([cmd, "--grade", "7", "--corpus", str(corpus)])
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("grade 7", r.stderr)

    def test_refuse_exam_ol(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            for cmd in ("draft", "check"):
                r = run_tool([cmd, "--exam", "ol", "--corpus", str(corpus)])
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("grade-10", r.stderr)

    def test_refuse_manifest_lesson_without_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            mf = corpus / "maths" / "grade-06" / "manifest.yaml"
            mf.write_text(mf.read_text(encoding="utf-8") + "- 3\n", encoding="utf-8")
            r = self.draft(corpus)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("no lesson file", r.stderr)

    def test_refuse_no_corpus_at_all(self):
        r = run_tool(["check", "--grade", "6", "--corpus", "/nonexistent/no-corpus-here"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("no corpus", r.stderr)


class BriefTest(unittest.TestCase):
    """`brief` (W9-D): a ~80-line reading brief per card — path or NN+--grade, pure read."""

    def draft(self, corpus):
        r = run_tool(["draft", "--grade", "6", "--corpus", str(corpus)])
        assert r.returncode == 0, r.stderr

    def curate(self, corpus, stem):
        p = corpus / "maths" / "grade-06" / "scope-cards" / f"{stem}.yaml"
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        doc["curated"] = {
            **CURATED,
            "prerequisites": [{"lesson": "grade-06/00", "why": "synthetic prereq"}],
        }
        p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=1_000_000),
                     encoding="utf-8")
        return p

    def corpus_with_cards(self, tmp) -> Path:
        corpus = Path(tmp) / "corpus"
        shutil.copytree(FIXTURE, corpus)
        self.draft(corpus)
        self.curate(corpus, "01-Alpha")
        self.curate(corpus, "02-Beta")
        return corpus

    def test_brief_by_lesson_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.corpus_with_cards(tmp)
            r = run_tool(["brief", "1", "--grade", "6", "--corpus", str(corpus)])
            self.assertEqual(r.returncode, 0, r.stderr)
            out = r.stdout
            card = yaml.safe_load((corpus / "maths" / "grade-06" / "scope-cards"
                                   / "01-Alpha.yaml").read_text(encoding="utf-8"))
            self.assertIn("01-Alpha.yaml", out)
            self.assertIn("Alpha", out)                       # title_en
            import hashlib
            card_sha = hashlib.sha256(
                (corpus / "maths" / "grade-06" / "scope-cards" / "01-Alpha.yaml")
                .read_bytes()).hexdigest()[:8]
            self.assertIn(f"card {card_sha}", out)
            self.assertIn(f"lesson {card['source']['sha256'][:8]}", out)
            self.assertIn("sections (", out)
            self.assertIn("1.1 First topic", out)
            self.assertIn("vocabulary", out)
            self.assertIn("alpha term", out)
            self.assertIn("phrases (", out)
            self.assertIn("coloured phrase", out)
            self.assertIn("worked examples:", out)
            self.assertIn("නිදසුන 1", out)
            self.assertIn("zebra", out[:20000])
            self.assertIn("exercises:", out)
            self.assertIn("item(s)", out)
            self.assertIn("Do the first drill.", out)
            self.assertIn("activities:", out)
            self.assertIn("ක්‍රියාකාරකම", out)
            self.assertIn("figure_kinds:", out)
            self.assertIn("not_taught[0] quokka-counting — not part of this lesson", out)
            self.assertIn("probes: qq-not-a-word", out)
            self.assertIn("prerequisite grade-06/00 — synthetic prereq", out)
            self.assertIn("hook M: a routine-then-twist hook", out)
            self.assertIn("status: drafted", out)
            # aim: ~80 lines per card
            self.assertLessEqual(len(out.strip().splitlines()), 100, out)

    def test_brief_writer_withholds_examples_exercises_and_activities(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.corpus_with_cards(tmp)
            r = run_tool(["brief", "1", "--grade", "6", "--corpus", str(corpus), "--writer"])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(
                "examples/exercises/activities: 1 worked example(s) · "
                "1 exercise set(s) (2 items) · 1 activit(y/ies) — withheld from the writer "
                "(blind planning); the plan critic and similar check them",
                r.stdout,
            )
            self.assertNotIn("zebra", r.stdout)
            self.assertNotIn("Do the first drill.", r.stdout)
            self.assertNotIn("Fold the paper strip", r.stdout)

    def test_brief_by_path_and_multiple_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.corpus_with_cards(tmp)
            p1 = corpus / "maths" / "grade-06" / "scope-cards" / "01-Alpha.yaml"
            p2 = corpus / "maths" / "grade-06" / "scope-cards" / "02-Beta.yaml"
            r = run_tool(["brief", str(p1), str(p2)])          # no --grade needed for paths
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.count("== "), 2)
            self.assertIn("01-Alpha.yaml", r.stdout)
            self.assertIn("02-Beta.yaml", r.stdout)

    def test_brief_vocab_cap_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus"
            shutil.copytree(FIXTURE, corpus)
            self.draft(corpus)
            p = corpus / "maths" / "grade-06" / "scope-cards" / "01-Alpha.yaml"
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            doc["generated"]["vocabulary"] = \
                [f"term{i}" for i in range(25)] + ["term0", "**•** bullet-term"]
            doc["curated"] = CURATED
            p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False,
                                        width=1_000_000), encoding="utf-8")
            r = run_tool(["brief", str(p)])
            self.assertEqual(r.returncode, 0, r.stderr)
            vline = next(l for l in r.stdout.splitlines() if l.startswith("vocabulary"))
            self.assertIn("+6", vline)                       # 26 unique → 20 shown, 6 hidden
            self.assertEqual(vline.count("term0"), 1)        # deduped
            self.assertNotIn("**•**", vline)                 # glyph bullets stripped

    def test_brief_refusals(self):
        r = run_tool(["brief"])                              # no card args at all
        self.assertEqual(r.returncode, 2)
        self.assertIn("needs at least one card", r.stderr)
        r = run_tool(["brief", "7"])                         # bare number without --grade
        self.assertEqual(r.returncode, 2)
        self.assertIn("pass --grade", r.stderr)
        r = run_tool(["brief", "/nonexistent/nope.yaml"])    # a path that is not a file
        self.assertEqual(r.returncode, 2)
        self.assertIn("no such card file", r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            corpus = Path(tmp) / "corpus"
            shutil.copytree(FIXTURE, corpus)
            run_tool(["draft", "--grade", "6", "--corpus", str(corpus)])
            r = run_tool(["brief", "9", "--grade", "6", "--corpus", str(corpus)])
            self.assertEqual(r.returncode, 2)
            self.assertIn("0 card(s) match", r.stderr)


class LessonRenderTest(unittest.TestCase):
    """`lesson`: synthetic Markdown with example, exercise and activity spans."""

    LESSON = f"""\
---
lesson_number: 1
title_en: Synthetic lesson
---
# Synthetic lesson

Opening teaching prose remains visible.

### 1.1 First section

First-section teaching prose remains visible.

#### Figure — A synthetic figure

**Description:** A synthetic figure description outside every withheld span.
**Concepts:** shape

#### {sc.KW_EXAMPLE} 1

Synthetic example-only sentence.

### 1.2 Second section

Second-section teaching prose remains visible.

#### 1.2 {sc.KW_EXERCISE}

Synthetic exercise-only sentence.

#### {sc.KW_ACTIVITY} 1

Synthetic activity-only sentence.

### {sc.KW_EXAMPLE} 2

Synthetic level-three example-only sentence.

### 1.3 Final section

Final teaching prose remains visible.
"""

    def make_corpus(self, tmp) -> Path:
        corpus = Path(tmp) / "corpus"
        shutil.copytree(FIXTURE, corpus)
        lesson = corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md"
        lesson.write_text(self.LESSON, encoding="utf-8")
        return corpus

    def lesson(self, corpus, *extra):
        return run_tool(
            ["lesson", "1", "--grade", "6", "--corpus", str(corpus), *extra]
        )

    def test_lesson_redacts_spans_drops_frontmatter_and_keeps_prose_and_figure(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            r = self.lesson(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(r.stdout.lstrip().startswith("---"))
            self.assertIn("Opening teaching prose remains visible.", r.stdout)
            self.assertIn("First-section teaching prose remains visible.", r.stdout)
            self.assertIn("Second-section teaching prose remains visible.", r.stdout)
            self.assertIn("Final teaching prose remains visible.", r.stdout)
            self.assertIn("A synthetic figure description outside every withheld span.", r.stdout)
            self.assertIn(f"[{sc.KW_EXAMPLE} 1 — withheld from the writer]", r.stdout)
            self.assertIn(f"[{sc.KW_EXAMPLE} 2 — withheld from the writer]", r.stdout)
            self.assertIn(f"[1.2 {sc.KW_EXERCISE} — withheld from the writer]", r.stdout)
            self.assertIn(f"[{sc.KW_ACTIVITY} 1 — withheld from the writer]", r.stdout)
            self.assertNotIn("Synthetic example-only sentence.", r.stdout)
            self.assertNotIn("Synthetic level-three example-only sentence.", r.stdout)
            self.assertNotIn("Synthetic exercise-only sentence.", r.stdout)
            self.assertNotIn("Synthetic activity-only sentence.", r.stdout)

    def test_lesson_section_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            r = self.lesson(corpus, "--section", "1.2")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("### 1.2 Second section", r.stdout)
            self.assertIn("Second-section teaching prose remains visible.", r.stdout)
            self.assertNotIn("### 1.1 First section", r.stdout)
            self.assertNotIn("synthetic figure description", r.stdout.lower())
            self.assertNotIn("Synthetic example-only sentence.", r.stdout)
            self.assertIn(f"[1.2 {sc.KW_EXERCISE} — withheld from the writer]", r.stdout)

    def test_2027_exercise_heading_is_withheld_and_listed(self):
        book_2027 = self.LESSON.replace(f"#### 1.2 {sc.KW_EXERCISE}", f"#### {sc.KW_EXERCISE_2027}")
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            (corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md").write_text(book_2027, encoding="utf-8")
            r = self.lesson(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn(f"[{sc.KW_EXERCISE_2027} — withheld from the writer]", r.stdout)
            self.assertNotIn("Synthetic exercise-only sentence.", r.stdout)
            self.assertIn("Second-section teaching prose remains visible.", r.stdout)

    def test_2027_exercise_phrase_inside_a_longer_heading_is_not_an_exercise(self):
        self.assertTrue(sc.is_exercise_heading(sc.KW_EXERCISE_2027))
        self.assertTrue(sc.is_exercise_heading(f"1.2 {sc.KW_EXERCISE}"))
        self.assertFalse(sc.is_exercise_heading(f"Chapter {sc.KW_EXERCISE_2027} notes"))

    def test_2027_exercise_of_one_unnumbered_question_is_one_item(self):
        def items(heading, body):
            elems = sc.parse_elements(f"### Section\n\n#### {heading}\n\n{body}\n\n### Next\n\nTeaching prose.\n")
            return sc.exercise_items(elems, 1)
        one = "Name each angle\nin the figure."
        self.assertEqual(items(sc.KW_EXERCISE_2027, one), ["Name each angle in the figure."])
        self.assertEqual(items(sc.KW_EXERCISE_2027, f"{one}\n\n- (1) First.\n\n- (2) Second."),
                         ["(1) First.", "(2) Second."])
        self.assertEqual(items(f"1.2 {sc.KW_EXERCISE}", one), [])

    def test_practice_cards_after_a_fill_in_line_are_withheld_and_listed(self):
        cards = (f"**Round these numbers: {sc.KW_FILL_BLANKS}.**\n\n"
                 "<span>1</span>  \n<span>41</span>  \nSynthetic card line … one.\n\n"
                 "<span>2</span>  \n<span>87</span>  \nSynthetic card line … two.\n\n")
        text = self.LESSON.replace("### 1.3 Final section", cards + "### 1.3 Final section")
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            (corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md").write_text(text, encoding="utf-8")
            r = self.lesson(corpus)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Synthetic card line", r.stdout)
            self.assertNotIn("87", r.stdout)
            self.assertIn("Final teaching prose remains visible.", r.stdout)
        elems = sc.parse_elements(text)
        start = next(i for i, e in enumerate(elems) if e["kind"] == "heading" and sc.is_fill_set(e["text"]))
        self.assertEqual(sc.exercise_items(elems, start),
                         ["1. 41 Synthetic card line … one.", "2. 87 Synthetic card line … two."])

    def test_an_ordinary_line_that_asks_to_fill_blanks_stays_a_body_line(self):
        for line in (f"- (1) Table: {sc.KW_FILL_BLANKS}.", f"Table: {sc.KW_FILL_BLANKS}.",
                     f"**{sc.KW_FILL_BLANKS}** and more prose"):
            self.assertEqual([e["kind"] for e in sc.parse_elements(line)], ["body"], line)

    def test_unnumbered_section_is_selected_by_its_whole_heading(self):
        text = self.LESSON.replace("### 1.2 Second section", "### Second section")
        with tempfile.TemporaryDirectory() as tmp:
            corpus = self.make_corpus(tmp)
            (corpus / "maths" / "grade-06" / "lessons" / "01-Alpha.md").write_text(text, encoding="utf-8")
            r = self.lesson(corpus, "--section", "Second  section")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Second-section teaching prose remains visible.", r.stdout)
            self.assertNotIn("First-section teaching prose", r.stdout)
            self.assertNotIn("Synthetic exercise-only sentence.", r.stdout)
            for bad in ("Second", "First section", f"{sc.KW_EXAMPLE} 2"):
                r = self.lesson(corpus, "--section", bad)
                self.assertEqual(r.returncode, 2, bad)
                self.assertIn("section(s) not found", r.stderr)


if __name__ == "__main__":
    unittest.main()
