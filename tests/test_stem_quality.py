import contextlib
import io
import json
import tempfile
import unittest
from difflib import SequenceMatcher
from pathlib import Path

from tools import stem_quality as sq


class StemQualityTests(unittest.TestCase):
    def test_math_numbers_tables_and_lists_do_not_hide_reskins(self):
        prefix = "Nima uses the workshop log to compare what each container holds."
        first = prefix + "\n\n$3x$ and 15 litres.\n\n| A | B |\n| --- | --- |\n| 4 | 15 |"
        second = prefix + "\n\n$7y$ and 27 litres.\n\nC | D\n--- | ---\nNone | Full"
        second += "\n\n- Recorded values: $26$ and $87$.\n\n$$\n\\frac{55}{67}\n$$"
        rows = sq.stems({"questions": [{"stem": first}, {"stem": second}]})
        self.assertEqual(rows[0].words, rows[1].words)
        self.assertEqual(sq.scenario_findings(rows), ["FAIL Q1 / Q2: English scenario similarity 1.000 >= 0.85"])

    def test_wrapped_markdown_list_items_do_not_add_prose(self):
        stem = ("Organisers check the stock.\n\n"
                "- A crate contains spare cables\n"
                "  and several coils of rope.\n"
                "The rope has tags.\n\n"
                "12. They also bring boxes.\n\n"
                "    The boxes contain small parts.\n\n"
                "Find the total.")
        self.assertEqual(sq.prose_paragraphs(stem), [
            ("organisers", "check", "the", "stock"), ("find", "the", "total"),
        ])

    def test_distinct_stories_can_share_a_chain_or_task(self):
        first = "The theatre arranges lamps so every bay on its stage gets the same light. Find the spacing."
        second = "Railway staff schedule evenly spaced inspections along the line to detect wear. Find the spacing."
        self.assertEqual(sq.scenario_findings(sq.stems({"questions": [{"stem": first}, {"stem": second}]})), [])
        self.assertEqual(sq.scenario_findings([]), [])

    def test_distinct_stories_can_share_standard_exam_instructions(self):
        phrase = "Give your answer correct to two decimal places."
        sinhala = "පිළිතුර දශමස්ථාන දෙකකට නිවැරදිව දෙන්න."
        first = {"stem": "Garden workers measure the length of a path through a large field.",
                 "stem_si": "ගෙවත්තේ සේවකයෝ මාවතක දිග මනිති."}
        second = {"stem": "A swim coach compares the quickest training times over several weeks.",
                  "stem_si": "පිහිනුම් පුහුණුකරු සති කිහිපයක වේලාවන් සසඳයි."}
        for separator in ("\n\n", " "):
            with self.subTest(separator=separator):
                questions = [{**q, "stem": q["stem"] + separator + phrase,
                              "stem_si": q["stem_si"] + separator + sinhala} for q in (first, second)]
                self.assertEqual(sq.scenario_findings(sq.stems({"questions": questions})), [])

    def test_shared_table_instruction_stays_out_of_setup_runs(self):
        task = "Use the information in the table to calculate the total cost of the order."
        questions = [{"stem": story + "\n\n" + task} for story in (
            "Students at a Kandy school are building Vesak lanterns for the zone near the temple and must buy paper and bamboo.",
            "A cricket coach in Galle records the runs scored by his under fifteen squad across a short tournament on the coast.",
        )]
        rows = sq.stems({"questions": questions})
        self.assertEqual(sq.scenario_findings(rows), [])
        self.assertEqual(rows[0].words[-14:], tuple(task.lower().rstrip(".").split()))

    def test_final_task_before_standard_instructions_is_not_setup(self):
        task = "\n\nCalculate the total cost of the order in rupees."
        instructions = ("\n\nGive your answer correct to two decimal places."
                        "\n\nYou must show all of your working.")
        stories = (
            "Students at a Kandy school are building Vesak lanterns for the zone near the temple and must buy paper and bamboo.",
            "A cricket coach in Galle records the runs scored by his under-15 squad across a short tournament on the coast.",
        )
        for suffix in ("", instructions):
            with self.subTest(suffix=suffix):
                rows = sq.stems({"questions": [{"stem": story + task + suffix} for story in stories]})
                self.assertEqual(rows[0].setup, tuple(sq.prose_paragraphs(stories[0])))
                self.assertEqual(sq.scenario_findings(rows), [])

    def test_repeated_proper_names_warn(self):
        rows = sq.stems({"questions": [
            {"stem": "Nila records distances for a school trip.", "mechanic": "trip"},
            {"stem": "Help Nila price a display of crafts.", "mechanic": "market"},
        ]})
        self.assertEqual(sq.repeated_name_findings(rows), ["WARN Q1 / Q2: possible repeated name 'Nila'"])

    def test_description_profile_bounds_ignore_difficulty(self):
        for band in ("easy", "medium", "hard"):
            with self.subTest(band=band):
                [row] = sq.stems({"difficulty": band, "questions": [{"stem": "Find the length."}]})
                self.assertEqual(sq.description_findings([row], "small"), [])
                self.assertIn("Medium targets 26–45", sq.description_findings([row], "medium")[0])
                for profile, (low, high) in sq.DESCRIPTION_RANGES.items():
                    self.assertEqual(sq.description_findings([row._replace(words=("word",) * high)], profile), [])
                    self.assertIn("WARN Q1", sq.description_findings([row._replace(words=("word",) * (high + 1))], profile)[0])

    def test_sinhala_tokens_preserve_marks_while_masking_data(self):
        text = "ශ්‍රී ලංකාවේ ශිෂ්‍යයෝ $5+3$ ක්‍රියා කරති.\n\n- දත්ත පමණි."
        self.assertEqual(sq.prose_paragraphs(text, sinhala=True),
                         [("ශ්‍රී", "ලංකාවේ", "ශිෂ්‍යයෝ", "ක්‍රියා", "කරති")])

    def test_common_run_catches_the_0844_reviewer_case(self):
        base = ("Suppose Nila keeps a table of recurring decimals for revision before the O/L exam at her school in Hillside. "
                "She writes each fraction as a recurring decimal and checks the period of the repeating block carefully.\n\n"
                "Find the recurring decimal for the fraction given.")
        second = base.replace("Nila", "Ravi").replace("Hillside", "Lakeview").replace("table", "notebook")
        second = second.replace("revision", "practice").replace("exam", "test").replace("school", "academy")
        rows = sq.stems({"questions": [{"stem": base}, {"stem": second.replace("carefully", "slowly")}]})
        self.assertAlmostEqual(SequenceMatcher(None, rows[0].words, rows[1].words, autojunk=False).ratio(), 0.84444444)
        self.assertIn("shared run", sq.scenario_findings(rows)[0])

    def test_rupee_notation_keeps_prose_between_amounts(self):
        [words] = sq.prose_paragraphs("Pay Rs. 5 for a ride and Rs. 12 for lunch; calculate $5+12$.")
        self.assertIn(("for", "a", "ride", "and"), [words[i:i+4] for i in range(len(words))])

    def test_sinhala_stems_and_nested_parts_are_compared(self):
        first = {"stem": "Films premiere tomorrow.", "stem_si": "සිසුන් පාසලේ උත්සවයට මල් එකතු කරති."}
        second = {"stem": "Bakers price fresh bread.", "stem_si": first["stem_si"]}
        self.assertIn("Sinhala scenario similarity", sq.scenario_findings(sq.stems({"questions": [first, second]}))[0])
        second["stem_si"] = "ගමට බස් රථයක් පැමිණේ."
        nested = {"parts": [{"parts": [{"text": "Record how the rows differ and justify your conclusion using the chart.",
                                        "text_si": "රූපය භාවිත කර වෙනස සොයා ඔබගේ නිගමනයට අදාළ හේතු පැහැදිලි කරන්න."}]}]}
        self.assertFalse(sq.scenario_findings(sq.stems({"questions": [first, second]})))
        self.assertFalse(sq.scenario_findings(sq.stems({"questions": [first | nested, second | nested]})))
        part = nested["parts"][0]["parts"][0]
        for key, value in part.items():
            part[key] = " ".join([value] * 4)
        finding = sq.scenario_findings(sq.stems({"questions": [first | nested, second | nested]}))[0]
        self.assertIn("English scenario similarity", finding)
        self.assertIn("Sinhala scenario similarity", finding)

    def test_part_variety_flags_identical_and_near_identical_same_mechanic_parts(self):
        q1 = {
            "n": 1, "mechanic": "fam-a",
            "stem": "A gardener marks out a long rectangular plot beside the fence.",
            "stem_si": "ගෙවතු සේවකයෙක් වැට අසල දිගු බිම් කොටසක් සලකුණු කරයි.",
            "parts": [
                {"label": "a", "text": "Find the term when $n = 7$.", "text_si": "$n = 7$ වන විට පදය සොයන්න."},
                {"label": "b", "text": "Give the perimeter in simplest surd form.",
                 "text_si": "පරිමිතිය සරල ම කරණි ආකාරයෙන් දක්වන්න."},
            ],
        }
        q2 = {
            "n": 2, "mechanic": "fam-a",
            "stem": "A stage crew hangs lanterns evenly across the theatre ceiling.",
            "stem_si": "වේදිකා කණ්ඩායමක් පහන් සමාන පරතරවලින් එල්ලයි.",
            "parts": [
                {"label": "a", "text": "Find the term when $n = 12$.", "text_si": "$n = 12$ වන විට පදය සොයන්න."},
                {"label": "b", "text": "Write the perimeter in simplest surd form.",
                 "text_si": "පරිමිතිය සරල ම කරණි ආකාරයෙන් ලියන්න."},
            ],
        }
        rows = sq.stems({"questions": [q1, q2]})
        findings = sq.part_variety_findings(rows, same_mechanic_only=True)
        self.assertEqual(len(findings), 1)
        self.assertIn("English part (a) identical template phrasing", findings[0])
        self.assertIn("Sinhala part (a) identical template phrasing", findings[0])
        self.assertIn("English part (b) similarity", findings[0])
        self.assertIn("Sinhala part (b) similarity", findings[0])

        # Different mechanics sharing a short part phrase are allowed under same_mechanic_only=True.
        q2_other_mechanic = {**q2, "mechanic": "fam-b"}
        self.assertEqual(sq.part_variety_findings(sq.stems({"questions": [q1, q2_other_mechanic]}),
                                                  same_mechanic_only=True), [])

        # Distinct natural part wording in both languages passes cleanly.
        q2_varied = {
            **q2,
            "parts": [
                {"label": "a", "text": "Calculate the value of the $12$th lamp position.",
                 "text_si": "$12$ වන පහනේ අගය ගණනය කරන්න."},
                {"label": "b", "text": "Express the total border length of the ceiling frame as a simplified surd.",
                 "text_si": "වේදිකා රාමුවේ මුළු වටප්‍රමාණය සරල කරණියක් ලෙස පෙන්වන්න."},
            ],
        }
        self.assertEqual(sq.part_variety_findings(sq.stems({"questions": [q1, q2_varied]}),
                                                  same_mechanic_only=True), [])

    def test_cli_combines_findings_and_fails(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "content.json"
            path.write_text(json.dumps({"questions": [
                {"n": i, "stem": f"Read the table with the value ${i}$."} for i in (3, 4)
            ]}))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sq.main([str(path), "--question-description-length", "Medium"]), 1)
        self.assertIn("stem-quality: 2 stems · 1 similar pairs · 2 description warnings", out.getvalue())

    def test_description_warning_alone_does_not_block(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "content.json"
            path.write_text(json.dumps({"difficulty": "hard", "questions": [{"stem": "Find the length."}]}))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sq.main([str(path), "--question-description-length", "large"]), 0)
            self.assertIn("Large targets 46–75", out.getvalue())
