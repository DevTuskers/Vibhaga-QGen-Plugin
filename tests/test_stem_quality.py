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

    def test_repeated_proper_names_warn_across_families(self):
        rows = sq.stems({"questions": [
            {"stem": "Nila records distances for a school trip.", "family_key": "trip"},
            {"stem": "Help Nila price a display of crafts.", "family_key": "market"},
        ]})
        self.assertEqual(sq.repeated_name_findings(rows), ["WARN Q1 / Q2: possible repeated name 'Nila'"])

    def test_depth_floor_increases_every_grade_and_applies_at_boundary(self):
        floors = sq.minimums(Path(__file__).resolve().parents[1] / "tools" / "description-depth.yaml")
        self.assertEqual(set(floors), set(range(6, 12)))
        self.assertEqual(list(floors.values()), [21, 24, 27, 30, 33, 36])
        for grade, floor in floors.items():
            with self.subTest(grade=grade):
                if grade > 6:
                    self.assertGreaterEqual(floor - floors[grade - 1], 3)
                en = tuple(map(str, range(floor)))
                si = tuple(map(str, range((3 * floor + 4) // 5)))
                self.assertEqual(sq.depth_findings([sq.Stem(1, en, 2, si, 2)], grade), [])
                self.assertEqual(len(sq.depth_findings([sq.Stem(2, (), 0)], grade)), 1)
                self.assertEqual(len(sq.depth_findings([sq.Stem(1, en[:-1], 2, si, 2)], grade)), 1)

    def test_grades_ten_and_eleven_need_two_prose_paragraphs_not_just_words_and_data(self):
        first = ("The stage manager needs to know how far apart to hang the lamps. "
                 "She will place them at equal intervals along the front of the stage. "
                 "After rehearsal, workers can move any lantern whose beam falls behind a curtain; "
                 "the supervisor wants a practical spacing plan that avoids moving the fixtures again after opening night.")
        display = "\n\n| Total | Lamps |\n| --- | --- |\n| 40 | 11 |"
        [row] = sq.stems({"questions": [{"stem": first + display}]})
        self.assertGreaterEqual(len(row.words), sq.minimums()[11])
        self.assertEqual(row.paragraphs, 1)
        si = tuple(map(str, range(40)))
        row = row._replace(si_words=si, si_paragraphs=2)
        self.assertEqual(sq.depth_findings([row], 9), [])
        self.assertIn("needs at least two", sq.depth_findings([row], 10)[0])
        self.assertIn("needs at least two", sq.depth_findings([row], 11)[0])
        [row] = sq.stems({"questions": [{"stem": first + display + "\n\nFind the distance between lamps."}]})
        row = row._replace(si_words=si, si_paragraphs=2)
        self.assertEqual(sq.depth_findings([row], 11), [])
        self.assertIn("Sinhala stem", sq.depth_findings([row._replace(si_paragraphs=1)], 11)[0])

    def test_sinhala_tokens_preserve_marks_while_masking_data(self):
        text = "ශ්‍රී ලංකාවේ ශිෂ්‍යයෝ $5+3$ ක්‍රියා කරති.\n\n- දත්ත පමණි."
        self.assertEqual(sq.prose_paragraphs(text, sinhala=True),
                         [("ශ්‍රී", "ලංකාවේ", "ශිෂ්‍යයෝ", "ක්‍රියා", "කරති")])

    def test_sinhala_depth_needs_both_absolute_and_relative_floors(self):
        si = tuple(map(str, range(13)))
        en = tuple(map(str, range(21)))
        self.assertIn("Sinhala stem: 12 prose tokens; needs 13",
                      sq.depth_findings([sq.Stem(1, en, 1, si[:-1], 1)], 6)[0])
        self.assertIn("Sinhala stem: 13 prose tokens; needs 14",
                      sq.depth_findings([sq.Stem(1, en + ("x", "y", "z", "aa", "bb", "cc"), 1, si, 1)], 6)[0])

    def test_hard_band_uplift_and_filler_refusals(self):
        en = tuple(map(str, range(29)))
        si = tuple(map(str, range(18)))
        [hard] = sq.stems({"difficulty": "hard", "questions": [{}]})
        hard = hard._replace(words=en, si_words=si)
        self.assertEqual(sq.depth_findings([hard], 6), [])
        self.assertIn("needs 29", sq.depth_findings([hard._replace(words=en[:-1])], 6)[0])
        repeated = ("word",) * 17 + en[:12]
        finding = sq.depth_findings([hard._replace(words=repeated)], 6)[0]
        self.assertIn("13 distinct prose tokens; needs 18", finding)
        self.assertIn("exceeds 20%", finding)
        self.assertIn("list items do not count", finding)
        self.assertEqual(sq.depth_findings([hard._replace(words=("word",) * 6 + en[:24])], 6), [])
        [easy] = sq.stems({"difficulty": "hard", "questions": [{"difficulty": "easy"}]})
        self.assertEqual(easy.band, "easy")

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

    def test_nonmonotone_depth_config_refuses(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "depth.yaml"
            path.write_text("6: 15\n7: 16\n8: 20\n9: 20\n10: 23\n11: 29\n")
            with self.assertRaisesRegex(ValueError, "strictly increasing"):
                sq.minimums(path)

    def test_part_variety_flags_identical_and_near_identical_same_family_parts(self):
        q1 = {
            "n": 1, "family_key": "fam-a",
            "stem": "A gardener marks out a long rectangular plot beside the fence.",
            "stem_si": "ගෙවතු සේවකයෙක් වැට අසල දිගු බිම් කොටසක් සලකුණු කරයි.",
            "parts": [
                {"label": "a", "text": "Find the term when $n = 7$.", "text_si": "$n = 7$ වන විට පදය සොයන්න."},
                {"label": "b", "text": "Give the perimeter in simplest surd form.",
                 "text_si": "පරිමිතිය සරල ම කරණි ආකාරයෙන් දක්වන්න."},
            ],
        }
        q2 = {
            "n": 2, "family_key": "fam-a",
            "stem": "A stage crew hangs lanterns evenly across the theatre ceiling.",
            "stem_si": "වේදිකා කණ්ඩායමක් පහන් සමාන පරතරවලින් එල්ලයි.",
            "parts": [
                {"label": "a", "text": "Find the term when $n = 12$.", "text_si": "$n = 12$ වන විට පදය සොයන්න."},
                {"label": "b", "text": "Write the perimeter in simplest surd form.",
                 "text_si": "පරිමිතිය සරල ම කරණි ආකාරයෙන් ලියන්න."},
            ],
        }
        rows = sq.stems({"questions": [q1, q2]})
        findings = sq.part_variety_findings(rows, same_family_only=True)
        self.assertEqual(len(findings), 1)
        self.assertIn("English part (a) identical template phrasing", findings[0])
        self.assertIn("Sinhala part (a) identical template phrasing", findings[0])
        self.assertIn("English part (b) similarity", findings[0])
        self.assertIn("Sinhala part (b) similarity", findings[0])

        # Different families sharing a short part phrase are allowed under same_family_only=True.
        q2_other_family = {**q2, "family_key": "fam-b"}
        self.assertEqual(sq.part_variety_findings(sq.stems({"questions": [q1, q2_other_family]}),
                                                  same_family_only=True), [])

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
                                                  same_family_only=True), [])

    def test_cli_combines_findings_and_fails(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "content.json"
            path.write_text(json.dumps({"questions": [
                {"n": i, "stem": f"Read the table with the value ${i}$."} for i in (3, 4)
            ]}))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sq.main([str(path), "--grade", "11"]), 1)
        self.assertIn("stem-quality: 2 stems · 1 similar pairs · 2 depth failures", out.getvalue())
