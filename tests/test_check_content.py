import importlib.util
import unittest
from pathlib import Path

from tools import stem_quality


TOOL = Path(__file__).resolve().parents[1] / "tools/check-content.py"
spec = importlib.util.spec_from_file_location("check_content", TOOL)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class CheckContentTests(unittest.TestCase):
    def test_tex_thin_space_with_trailing_whitespace_preserves_numeric_parity(self):
        q = {"n": 1, "stem": r"There are $12\,345$ beads.", "stem_si": r"පබළු $12\, 345$ ක් ඇත."}
        doc = {"questions": [q]}
        self.assertEqual(list(audit.findings(doc, None)), [])
        q["stem_si"] = q["stem_si"].replace("345", "346")
        self.assertEqual(list(audit.findings(doc, None)),
                         ["FAIL Q1.stem: English and Sinhala use different numeric values"])

    def test_grouping_and_sinhala_comparison_warnings_are_question_local(self):
        q = {"n": 1, "stem": r"The exact value is $7\,432$.", "stem_si": "තථ්‍ය අගය $7{,}432$ වේ.",
             "parts": [{"label": "a", "text": "Is it less than the estimate?",
                        "text_si": "එය ඇස්තමේන්තුවට වඩා අඩු ද?",
                        "approach": "The exact value is $7{,}432$.",
                        "approach_si": "සත්‍ය අගය $7{,}432$ වේ. එය ඇස්තමේන්තුවට වඩා දැඩිවම අඩු වේ."}]}
        lines = list(audit.findings({"questions": [q]}, None))
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.startswith("WARN") for line in lines))
        self.assertIn("inconsistent digit grouping", "\n".join(lines))
        self.assertIn("inconsistent Sinhala wording", "\n".join(lines))
        self.assertIn("Q1.a.approach_si: redundant", "\n".join(lines))
        part = q["parts"][0]
        q["stem_si"] = q["stem_si"].replace("{,}", r"\,")
        part["approach"] = part["approach"].replace("{,}", r"\,")
        part["approach_si"] = part["approach_si"].replace("{,}", r"\,").replace("සත්‍ය", "තථ්‍ය").replace(" දැඩිවම", "")
        other = {"n": 2, "stem": "$8{,}642$", "stem_si": "සත්‍ය අගය $8{,}642$ වේ."}
        self.assertEqual(list(audit.findings({"questions": [q, other]}, None)), [])

    def test_ungrouped_long_integers_warn_once_per_question(self):
        q = {"n": 1, "stem": "There are $12345$ beads.", "stem_si": "පබළු $12345$ ක් ඇත."}
        self.assertEqual(list(audit.findings({"questions": [q]}, None)),
                         [r"WARN Q1: group digits with \, in 12345"])
        for number in (r"12\,345", "1234", "10110_2", "10110_{two}", "3.14159", "12345.5"):
            q = {"n": 1, "stem": f"Read ${number}$.", "stem_si": f"${number}$ කියවන්න."}
            with self.subTest(number=number):
                self.assertFalse([x for x in audit.findings({"questions": [q]}, None) if "group digits" in x])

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
        q.update(difficulty="easy", approach_si="පින් ඉවත් කරන්න.\n\n$12-3=9$", final_si="පින් $9$ ක්")
        self.assertEqual(list(audit.findings(doc, 6)), [])

    def test_same_numbers_with_swapped_referents_do_not_pass(self):
        q = {"n": 1, "stem": "Use Tool $1$ for size $2$.",
             "stem_si": "$2$ වැනි වස්තුව ප්‍රමාණය අංක $1$ සඳහා භාවිත කරන්න."}
        doc = {"questions": [q]}
        self.assertIn("numbered tool/size/circle references", " ".join(audit.findings(doc, 6)))
        q["stem_si"] = "$1$ වැනි වස්තුව ප්‍රමාණය අංක $2$ සඳහා භාවිත කරන්න."
        self.assertEqual(audit.references("මුළු ප්‍රමාණය $12$ කි.", "si"), {})
        self.assertEqual(audit.references("$2$ වැනි ප්‍රමාණය", "si"), {"size": {2}})
        self.assertEqual(audit.references("වෘත්ත ප්‍රමාණය $2$", "si"), {"size": {2}})
        self.assertEqual(list(audit.findings(doc, 6)), [])

    def test_spatial_preview_excludes_answer_only_diagram(self):
        q = {"n": 1, "stem": "Which marks are inside the circle?", "stem_si": "කුමන සලකුණු වෘත්තය තුළ ද?",
             "figure_refs": {"answer": "key"}}
        doc = {"questions": [q]}
        self.assertIn("visual_note", " ".join(audit.findings(doc, 6)))
        q["visual_note"] = "A table gives every mark's region."
        self.assertIn("visual_note alone is not evidence", " ".join(audit.findings(doc, 6)))
        q["stem"] += "\n\n| Mark | Region |\n| --- | --- |\n| P | Inside |"
        q["stem_si"] += "\n\n| සලකුණ | පෙදෙස |\n| --- | --- |\n| P | ඇතුළත |"
        self.assertEqual(list(audit.findings(doc, 6)), [])
        q["stem"] = "A circle, triangle and rectangle overlap. Fold the paper left and align their edges."
        self.assertIn("exceeds the grade benchmark", " ".join(audit.findings(doc, 6)))
        q["figure"] = "Q1"
        self.assertEqual(list(audit.findings(doc, 6)), [])

    def test_labeled_mechanics_and_structure_are_checked(self):
        parts = [{"label": "a", "text": "Count the circles in each set."},
                 {"label": "b", "text": "Find how many more are needed."}]
        q1 = {"n": 1, "mechanic": "count-remainder", "difficulty": "easy", "parts": parts}
        q2 = {"n": 2, "mechanic": "count-remainder", "difficulty": "easy", "parts": parts}
        q3 = {"n": 3, "mechanic": "count-remainder", "difficulty": "medium"}
        doc = {"questions": [q1, q2, q3], "batch_difficulties": ["easy", "medium", "hard"]}
        bad = "\n".join(stem_quality.batch_findings(doc, stem_quality.stems(doc)))
        for issue in ("consecutive mechanic", "at most 2 questions per mechanic",
                      "batch_difficulties: expected"):
            self.assertIn(issue, bad)
        q4 = {"n": 4, "mechanic": "other-task", "difficulty": "hard", "parts": parts}
        bad = "\n".join(stem_quality.batch_findings({**doc, "questions": [q1, q4]},
                                                    stem_quality.stems({**doc, "questions": [q1, q4]})))
        self.assertIn("repeated English multipart task sequence", bad)
        q2.update(mechanic="fold-check", difficulty="hard",
                  parts=[{"label": "a", "text": "Is the crease evidence enough?"}])
        self.assertEqual(stem_quality.batch_findings(doc, stem_quality.stems(doc)), [])
        doc["questions"] = [q1, q3, q2, {**q1, "n": 4}]
        bad = "\n".join(stem_quality.batch_findings(doc, stem_quality.stems(doc)))
        self.assertIn("consecutive mechanic", bad)
        self.assertIn("at most 2 questions per mechanic", bad)
