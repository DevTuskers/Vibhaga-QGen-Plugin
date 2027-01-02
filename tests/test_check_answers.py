#!/usr/bin/env python3
"""tests/test_check_answers.py — offline tests for tools/check-answers.py (W10 answers-as-code).

Synthetic content.yaml files only — the evaluator is the unit under test: the whitelist,
the True verdict, and the `final`-number coverage warn.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "tools" / "check-answers.py"

BASE = """\
id_seed: "synthetic"
lessons:
  L01: 00000000-0000-4000-8000-000000000001
questions:
  - n: 1
    lessons: [L01]
    stem: "Multiply."
    parts:
      - label: a
        text: "Compute."
        approach: "…"
        final: "$920$"
        check: "40 * 23 == 920"
        level: M
"""


def write_run(tmp: Path, questions: str) -> Path:
    run = tmp / "run"
    run.mkdir(parents=True, exist_ok=True)
    (run / "content.yaml").write_text(BASE.split("questions:")[0] + "questions:\n" + questions,
                                      encoding="utf-8")
    return run


def run_tool(path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL), str(path)],
                          capture_output=True, text=True)


class CheckAnswersTest(unittest.TestCase):
    def test_exact_half_up_and_unchanged_ties_to_even(self):
        with tempfile.TemporaryDirectory() as td:
            source = BASE.replace("40 * 23 == 920",
                                  "round_half_up(2450, -2) == 2500 and round(2450, -2) == 2400"
                                  " and round_half_up(1.005, 2) == 1.01"
                                  " and round_half_up(-1.005, 2) == -1.01"
                                  " and round_half_up(1049 / 1000, 1) == 1.0"
                                  " and round_half_up(5 / 2) == 3").replace("$920$", "$2500$")
            content = Path(td) / "content.yaml"
            content.write_text(source, encoding="utf-8")
            proc = run_tool(content)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            content.write_text(source.replace("round_half_up(2450, -2)", "round_half_up(2450, 401)"),
                               encoding="utf-8")
            proc = run_tool(content)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("round_half_up ndigits", proc.stdout + proc.stderr)

    def test_worked_links_in_both_media_are_checked_even_without_final_check(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Compute."
    approach: "500 ÷ 500 ≈ 0.099"
    approach_si: 'ගණනය කරන්න: $1/3 \\approx 0.333 = 0.333$; $x = 2$.'
    final: "1"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("FAIL Q1.approach: false worked arithmetic", r.stdout)
            self.assertIn("UNCHECKED Q1.approach_si:", r.stdout)
            self.assertIn("worked arithmetic: 2 checked · 1 false · 1 unchecked", r.stdout)

    def test_true_decimal_subtraction_is_not_called_false(self):
        tool = importlib.util.spec_from_file_location("check_answers_decimals", TOOL)
        module = importlib.util.module_from_spec(tool)
        tool.loader.exec_module(module)
        found = [status for _, status, _ in module.check_worked_math("$7.7 - 7.3 = 0.4$ and $7.7 - 7.3 = 0.41$", "")]
        self.assertEqual(found, ["ok", "false"])

    def test_true_check_passes(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), BASE.split("questions:\n", 1)[1])
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("1 checked · 0 false · 0 warn · 0 without check", r.stdout)

    def test_checks_use_exact_division_decimal_literals_and_integer_powers(self):
        with tempfile.TemporaryDirectory() as td:
            questions = BASE.split("questions:\n", 1)[1]
            check = "25 * (28 / 25) == 28 and 0.1 + 0.2 == 0.3 and 25 ** -1 * 25 == 1"
            run = write_run(Path(td), questions.replace("40 * 23 == 920", check).replace("$920$", "$1.12$"))
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("1 checked · 0 false · 0 warn", r.stdout)
            run = write_run(Path(td), questions.replace("40 * 23 == 920", "0.1 + 0.2 == 0.30000000000000001"))
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("check evaluates to False", r.stdout)

    def test_rounded_irrational_checks_preserve_float_comparisons(self):
        with tempfile.TemporaryDirectory() as td:
            questions = BASE.split("questions:\n", 1)[1]
            checks = (
                "round(2 ** 0.5, 2) == 1.41",
                "1.41 <= round(2 ** 0.5, 2) < 1.42",
                "(round(2 ** 0.5, 2), 25 * (28 / 25)) == (1.41, 28)",
            )
            for check in checks:
                with self.subTest(check=check):
                    run = write_run(Path(td), questions.replace("40 * 23 == 920", check).replace("$920$", "$1.41$"))
                    r = run_tool(run)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertIn("1 checked · 0 false · 0 warn", r.stdout)

    def test_nested_sequence_comparison_stops_at_first_difference(self):
        with tempfile.TemporaryDirectory() as td:
            questions = BASE.split("questions:\n", 1)[1]
            checks = (
                "[1] + [[[0] * 999] * 999] * 999 != [2] + [[[0] * 999] * 999] * 999",
                "[1] + [[[0] * 999] * 999] * 999 < [2] + [[[0] * 999] * 999] * 999",
                "([round(2 ** 0.5, 2)],) <= ([1.41],)",
            )
            for check in checks:
                with self.subTest(check=check):
                    run = write_run(Path(td), questions.replace("40 * 23 == 920", check).replace("$920$", "$1$"))
                    r = run_tool(run)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_worked_approximation_uses_trailing_zeros_or_explicit_place(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      1499 ≈ 1000

      1004 ≈ 1000 (nearest 10)

      1049 ≈ 1000 (nearest 10)
    approach_si: "$-1500 ≈ -2000$"
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("false worked arithmetic: 1049 ≈ 1000", r.stdout)
            self.assertIn("worked arithmetic: 3 checked · 1 false · 0 unchecked", r.stdout)

    def test_worked_rounding_place_does_not_leak_to_a_later_approximation(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      Nearest 10: $1004 ≈ 1000$.

      $1499 ≈ 1000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("worked arithmetic: 2 checked · 0 false · 0 unchecked", r.stdout)

    def test_rounding_instruction_on_preceding_line_applies_only_within_its_step(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      To the nearest 10:
      $1049 ≈ 1000$.

      $1499 ≈ 1000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("false worked arithmetic: 1049 ≈ 1000", r.stdout)
            self.assertIn("worked arithmetic: 1 checked · 1 false · 0 unchecked", r.stdout)

    def test_worked_rounding_accepts_math_wrapped_place(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      Nearest $10$: $1004 ≈ 1000$.

      Nearest \\(10\\): $1049 ≈ 1000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("false worked arithmetic: 1049 ≈ 1000", r.stdout)
            self.assertIn("worked arithmetic: 1 checked · 1 false · 0 unchecked", r.stdout)

    def test_worked_rounding_accepts_powers_and_plural_place_names(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      Nearest 10^2: $1049 ≈ 1050$.

      Nearest $10^{2}$: $1049 ≈ 1000$.

      Nearest hundreds: $1049 ≈ 1050$.

      Nearest thousands: $1499 ≈ 1500$.

      Nearest tenths: $1.04 ≈ 1.00$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(r.stdout.count("false worked arithmetic: 1049 ≈ 1050"), 2)
            self.assertIn("false worked arithmetic: 1499 ≈ 1500", r.stdout)
            self.assertIn("worked arithmetic: 2 checked · 3 false · 0 unchecked", r.stdout)

    def test_worked_rounding_keeps_inline_cues_local_to_each_table_row(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      | nearest 10 | $1049 ≈ 1050$ |
      | nearest 100 | $1049 ≈ 1050$ |
      nearest 10 & $1049 ≈ 1000$
      nearest 100 & $1049 ≈ 1000$
      $1499 ≈ 1000$
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(r.stdout.count("false worked arithmetic: 1049 ≈ 1050"), 1)
            self.assertEqual(r.stdout.count("false worked arithmetic: 1049 ≈ 1000"), 1)
            self.assertIn("worked arithmetic: 3 checked · 2 false · 0 unchecked", r.stdout)

    def test_worked_rounding_recognizes_degrees_and_longest_place_names(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      Nearest $10^\\circ$: $1049 ≈ 1000$.
      Nearest 10°: $1049 ≈ 1000$.
      Nearest $10\\degree$: $1049 ≈ 1000$.
      Nearest ten thousandth: $1.23456 ≈ 1.2346$.
      Nearest ten thousandths: $1.23456 ≈ 1.2346$.
      Nearest hundred thousand: $149999 ≈ 100000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertEqual(r.stdout.count("false worked arithmetic: 1049 ≈ 1000"), 3)
            self.assertIn("worked arithmetic: 3 checked · 3 false · 0 unchecked", r.stdout)

    def test_worked_rounding_reports_conflicting_and_unknown_places_as_unchecked(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      Nearest 10 or nearest 100: $1049 ≈ 1000$.
      Nearest $10^{2+1}$: $1049 ≈ 1000$.
      Nearest 3: $1049 ≈ 1000$.

      To the nearest 10:
      $1049 ≈ 1050$.
      Nearest 100: $1049 ≈ 1000$.
      $1499 ≈ 1000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("worked arithmetic: 3 checked · 0 false · 3 unchecked", r.stdout)

    def test_worked_rounding_recognizes_markdown_emphasis(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      *nearest 10*: $1049 ≈ 1000$.
      _nearest $10$_: $1049 ≈ 1000$.
      **nearest 100**: $1049 ≈ 1000$.
    final: "1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("worked arithmetic: 1 checked · 2 false · 0 unchecked", r.stdout)

    def test_worked_rounding_evaluates_exact_arithmetic_before_half_up(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "Round."
    approach: |
      $0.15 × 3 ≈ 0.5$.

      $9 / 20 ≈ 0.5$.

      $-0.15 × 3 ≈ -0.5$.
    final: "0.5"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("worked arithmetic: 3 checked · 0 false · 0 unchecked", r.stdout)

    def test_false_check_fails(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "919"
    check: "40 * 23 == 919"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("FAIL Q1: check evaluates to False", r.stdout)

    def test_eval_error_fails(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: "1 / 0 == 1"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("eval error", r.stdout)

    def test_forbidden_call_and_attribute_refused(self):
        for expr in ("open('/tmp/x') == 1", "__import__('os') is not None",
                     "(1).__class__ == int", "ceil.__name__ == 'ceil'"):
            with tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("refused", r.stdout, expr)

    def test_chained_compare_tuple_call_and_subscript_pass(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "23"
    check: "divmod(925, 40) == (23, 5) and 20 < 23 <= 20 + 3 and (3, 1)[0] == 3 and not 0"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_huge_pow_refused_not_hung(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: "10 ** (10 ** 8) > 0"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("exponent", r.stdout)

    def test_sequence_repetition_refused_before_it_allocates(self):
        # [1]*10**9 is legal syntax but an ~8 GB bomb — refused by the length cap,
        # never materialised (a MemoryError would escape the per-leaf catch)
        for expr in ("[1] * 10**9 == [1]", "(1,) * 10**18 == (1,)", "sorted([1]*2000) == [1]"):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("refused", r.stdout, expr)
                self.assertIn("exceed", r.stdout, expr)

    def test_sequence_at_the_cap_still_evaluates(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1000"
    check: "sum([1] * 1000) == 1000"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_bigint_bomb_refused_by_the_value_cap(self):
        # each ** exponent is ≤ MAX_POW, but the intermediate 2**1000 blows the
        # |value| cap — the chain never reaches its second exponentiation
        for expr in ("(2 ** 1000) ** 1000 > 0", "10 ** 20 == 1",
                     "10**14 * 10**14 == 10**28"):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("refused", r.stdout, expr)

    def test_deep_nesting_refused_not_crashed(self):
        # 3000 nested unary minuses — refused by the node cap or the parser, never a crash
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: "%s1 == 1"
""" % ("-" * 3000))
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("FAIL Q1", r.stdout)

    def test_check_without_a_comparison_fails(self):
        for expr in ("True", "sum([1, 2, 3])", "abs(-5) * 2"):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("no comparison", r.stdout, expr)

    def test_same_literal_comparison_is_a_tautology(self):
        # every side a literal — same value or not — computes nothing
        for expr in ("1 == 1", "2.5 <= 2.5", "1 < 2", "(1, 2) == (1, 2)",
                     "[1] == [1]", "-5 < 0", "40 * 23 == 920 or 7 == 7"):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("constant-only", r.stdout, expr)

    def test_one_computed_side_is_enough(self):
        # -20 is a bare negative literal, but the BinOp side makes it a real check
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "-20"
    check: "5 * -4 == -20"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_final_number_not_covered_warns(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "$7$"
    check: "40 * 23 == 920"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("WARN Q1: final number 7 not covered by check", r.stdout)

    def test_final_number_covered_by_a_subexpression(self):
        # 920 is no literal in the check — it is the VALUE of the Call node round(920.4)
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "$920$"
    check: "round(920.4) > 900"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertNotIn("not covered", r.stdout)

    def test_no_check_warns_and_counts(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "name it"
    final: "a triangle"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("WARN Q1: no check", r.stdout)
            self.assertIn("0 checked · 0 false · 0 warn · 1 without check", r.stdout)

    # ---- W12: `check: "none — <reason>"`, len(), tuple comparisons ----------
    def test_check_none_em_dash_counts_as_unchecked(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "name the shape"
    final: "a triangle"
    check: "none — a naming answer computes nothing"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("0 checked · 0 false · 0 warn · 0 without check · "
                          "1 unchecked (check: none)", r.stdout)
            self.assertNotIn("WARN Q1", r.stdout)

    def test_check_none_ascii_dash(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "acute"
    check: "none - an angle classification is not a computation"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("1 unchecked (check: none)", r.stdout)

    def test_check_none_short_reason_refused(self):
        # a reason <10 chars after a valid dash is refused naming the reason rule;
        # `none` with a dash and NO reason at all dies at the parser instead
        for expr in ("none — short", "none - x", "none — too brief"):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as td:
                run = write_run(Path(td), f"""\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: {expr!r}
""")
                r = run_tool(run)
                self.assertEqual(r.returncode, 1, expr)
                self.assertIn("reason", r.stdout, expr)
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: "none —"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("FAIL Q1", r.stdout)

    def test_len_and_tuple_compare_in_whitelist(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "4"
    check: "len(sorted([4, 1, 2])) == 3 and divmod(925, 40) == (23, 5) and divmod(925, 40) < (24, 0)"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("1 checked", r.stdout)

    def test_tuple_of_constants_vs_constants_still_constant_only(self):
        # whitelisting tuple comparisons does NOT reopen the tautology hole
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 1
    lessons: [L01]
    stem: "x"
    approach: "…"
    final: "1"
    check: "(1, 2) == (1, 2) or len([1, 1]) == 2"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 1)
            self.assertIn("constant-only", r.stdout)

    def test_nested_leaf_names_and_level_are_ignored_fields(self):
        with tempfile.TemporaryDirectory() as td:
            run = write_run(Path(td), """\
  - n: 2
    lessons: [L01]
    stem: "x"
    parts:
      - label: a
        text: "outer"
        parts:
          - label: i
            text: "inner"
            approach: "…"
            final: "5"
            check: "10 // 2 == 5"
""")
            r = run_tool(run)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("1 checked", r.stdout)


if __name__ == "__main__":
    unittest.main()
