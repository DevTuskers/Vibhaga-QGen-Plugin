import importlib.util
import unittest
from pathlib import Path

from tools import stem_quality


TOOL = Path(__file__).resolve().parents[1] / "tools/check-content.py"
spec = importlib.util.spec_from_file_location("check_content", TOOL)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class CheckContentTests(unittest.TestCase):
    def test_difficulty_and_bilingual_noun_regressions(self):
        q = {"n": 1, "stem": "There are $12$ pins. Remove $3$ pins.",
             "stem_si": "පින් $12$ ක් තිබේ. පින් $3$ ක් ඉවත් කරන්න.",
             "approach": "$12 - 3 = 9$", "approach_si": "තිත ඉවත් කරන්න.\n\n$12 - 3 = 9$",
             "final": "$9$ pins", "final_si": "පින් $8$ ක්"}
        doc = {"difficulty": "medium", "questions": [q]}
        bad = "\n".join(audit.findings(doc, 6))
        self.assertIn("use Easy", bad)
        self.assertIn("answer refers to dots", bad)
        self.assertIn("Q1.final: English and Sinhala use different numeric values", bad)
        q.update(difficulty="easy", approach_si="පින් ඉවත් කරන්න.\n\n$12-3=9$", final_si="පින් $9$ ක්",
                 item_nouns={"en": ["pin", "pins"], "si": ["පින්"]})
        self.assertEqual(list(audit.findings(doc, 6)), [])
        q.update(stem="Find how many remain.", stem_si="ඉතිරි ගණන සොයන්න.")
        self.assertEqual(sum("no matching form" in f for f in audit.findings(doc, 6)), 3)

    def test_same_numbers_with_swapped_referents_do_not_pass(self):
        q = {"n": 1, "stem": "Use Tool $1$ for size $2$.",
             "stem_si": "$2$ වැනි වස්තුව ප්‍රමාණය $1$ සඳහා භාවිත කරන්න."}
        doc = {"questions": [q]}
        self.assertIn("numbered tool/size/circle references", " ".join(audit.findings(doc, 6)))
        q["stem_si"] = "$1$ වැනි වස්තුව ප්‍රමාණය $2$ සඳහා භාවිත කරන්න."
        self.assertEqual(list(audit.findings(doc, 6)), [])

    def test_spatial_preview_excludes_answer_only_diagram(self):
        q = {"n": 1, "stem": "Which marks are inside the circle?", "stem_si": "කුමන සලකුණු වෘත්තය තුළ ද?",
             "figure_refs": {"answer": "key"}}
        doc = {"questions": [q]}
        self.assertIn("visual_note", " ".join(audit.findings(doc, 6)))
        q["visual_note"] = "A table gives every mark's region."
        self.assertEqual(list(audit.findings(doc, 6)), [])
        q["stem"] = "A circle, triangle and rectangle overlap. Fold the paper left and align their edges."
        self.assertIn("exceeds the grade benchmark", " ".join(audit.findings(doc, 6)))
        q["figure"] = "Q1"
        self.assertEqual(list(audit.findings(doc, 6)), [])

    def test_labeled_mechanics_and_structure_are_checked_across_families(self):
        parts = [{"label": "a", "text": "Count the circles in each set."},
                 {"label": "b", "text": "Find how many more are needed."}]
        q1 = {"n": 1, "family_key": "first", "mechanic": "count-remainder", "difficulty": "easy", "parts": parts}
        q2 = {"n": 2, "family_key": "second", "mechanic": "count-remainder", "difficulty": "easy", "parts": parts}
        q3 = {"n": 3, "family_key": "first", "mechanic": "count-remainder", "difficulty": "medium"}
        doc = {"questions": [q1, q2, q3], "batch_difficulties": ["easy", "medium", "hard"]}
        bad = "\n".join(stem_quality.batch_findings(doc, stem_quality.stems(doc)))
        for issue in ("consecutive mechanic", "at most 2 questions per mechanic",
                      "repeated English multipart task sequence", "batch_difficulties: expected"):
            self.assertIn(issue, bad)
        q2.update(mechanic="fold-check", difficulty="hard",
                  parts=[{"label": "a", "text": "Is the crease evidence enough?"}])
        self.assertEqual(stem_quality.batch_findings(doc, stem_quality.stems(doc)), [])
        doc["questions"] = [q1, q3, q2, {**q1, "n": 4}]
        bad = "\n".join(stem_quality.batch_findings(doc, stem_quality.stems(doc)))
        self.assertIn("consecutive family", bad)
        self.assertIn("at most 2 questions per family", bad)
