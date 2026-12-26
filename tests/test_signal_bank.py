"""Creative signal table compatibility and the bank's PostgreSQL lifecycle."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit
from uuid import uuid4

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("signal_bank", TOOLS / "signal-bank.py")
bank = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bank)

ROW = "| S1 | sports statistics | A café has 14 seats | https://example.test/source · 2026-01-10 | 2.1 | yes | yes |"
DB_URL = os.getenv("SIGNAL_BANK_TEST_DATABASE_URL")


def cli(*args, env):
    return subprocess.run([sys.executable, str(TOOLS / "signal-bank.py"), *args],
                          capture_output=True, text=True, env=env)


class SignalBankTest(unittest.TestCase):
    def test_parse_explicit_and_derived_keys(self):
        extended = f"{bank.HEADER}\n{ROW} cafe-example | yes | reused |\n"
        self.assertEqual(bank.parse_signals(extended), [{
            "signal_key": "cafe-example", "category": "sports statistics", "fact": "A café has 14 seats",
            "source_url": "https://example.test/source", "source_date": "2026-01-10",
            "section_fit": "2.1", "sri_lankan": True, "legacy_key": "s1-caf-has-14-seats",
        }])
        self.assertEqual(bank.parse_signals(ROW)[0]["signal_key"], "a-cafe-has-14-seats")
        self.assertEqual(len(bank.slugify("Long " * 100)), 79)
        self.assertEqual(bank.parse_signals(ROW.removesuffix("yes |") + "no |"), [])
        with self.assertRaisesRegex(ValueError, "source date"):
            bank.parse_signals(ROW.replace("2026-01-10", "today"))

    def test_draw_fragment_keeps_legacy_positions(self):
        row = bank.parse_signals(ROW)[0]
        fragment = bank.render_draw([{**row, "grade": 9, "lesson_number": 4, "reused": True}])
        self.assertIn("| reused |", fragment)
        self.assertEqual(bank.parse_signals(fragment), [row])
        self.assertEqual(bank.signal_key_map(fragment)[0]["signal_source_url"], row["source_url"])

    def test_draw_without_db_config_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
            env["VIBHAGA_ADMIN_ENV"] = str(Path(tmp) / "admin" / ".env.local")
            result = cli("draw", "--grade", "9", "--lesson", "04", "--limit", "16", env=env)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))

    @unittest.skipUnless(DB_URL, "set SIGNAL_BANK_TEST_DATABASE_URL for disposable PostgreSQL at 0049")
    def test_bank_rejects_colliding_derived_keys_before_inserting(self):
        self.assertIn(urlsplit(DB_URL).hostname, {"localhost", "127.0.0.1", "::1"})
        env = {**os.environ, "DATABASE_URL": DB_URL}
        tag = str(uuid4())
        first = ROW.replace("A café", f"A café {tag}").replace("/source", f"/{tag}/first")
        second = first.replace("S1", "S2").replace("café", "cafe").replace("/first", "/second")
        key = bank.slugify(f"A café {tag} has 14 seats")
        with tempfile.TemporaryDirectory() as tmp:
            signals = Path(tmp) / "signals.md"
            args = ("--grade", "9", "--lesson", "04", "--signals", str(signals))
            signals.write_text("\n".join((bank.HEADER, first, second)), encoding="utf-8")
            result = cli("bank", *args, env=env)
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn(f"duplicate signal key {key}", result.stderr)
            self.assertIn("S1", result.stderr)
            self.assertIn("S2", result.stderr)
            signals.write_text("\n".join((bank.HEADER, first, f"{second} cafe-{tag} | no | |")), encoding="utf-8")
            result = cli("bank", *args, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("banked 2 new of 2 passing signals", result.stdout)

    @unittest.skipUnless(DB_URL, "set SIGNAL_BANK_TEST_DATABASE_URL for disposable PostgreSQL at 0049")
    def test_ambiguous_consume_leaves_the_entire_batch_unused(self):
        self.assertIn(urlsplit(DB_URL).hostname, {"localhost", "127.0.0.1", "::1"})
        env = {**os.environ, "DATABASE_URL": DB_URL}
        tag, q1, q2 = (str(uuid4()) for _ in range(3))
        source = f"https://example.test/{tag}"
        fact = f"{tag} desks"
        first = f"| S1 | technology and everyday life | {fact} | {source} · 2026-01-10 | 2.1 | yes | yes |"
        alias = bank.signal_key_map(first)[0]["signal_key"]
        rows = (
            f"{first} {tag} | no | |",
            f"{first.replace('S1', 'S2').replace(fact, 'Twenty chairs')} {alias} | no | |",
            f"{first.replace('S1', 'S3').replace(fact, 'Thirty stools')} stools-{tag} | no | |",
        )

        def sql(statement):
            result = subprocess.run(
                ["psql", "-XqwtA", "-v", "ON_ERROR_STOP=1"], input=statement,
                capture_output=True, text=True, env={**env, **bank.pg_env_from_url(DB_URL)},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        with tempfile.TemporaryDirectory() as tmp:
            signals, ids = (Path(tmp) / name for name in ("signals.md", "ids.json"))
            signals.write_text("\n".join((bank.HEADER, *rows)), encoding="utf-8")
            ids.write_text(json.dumps([q1, q2]), encoding="utf-8")
            args = ("--grade", "9", "--lesson", "04", "--signals", str(signals))
            result = cli("bank", *args, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("banked 3 new", result.stdout)
            sql(f"""
                INSERT INTO questions
                    (question_id, question_number, status, signal_key, signal_source_url, needs_human_review)
                VALUES ('{q1}', 1, 'published', '{alias}', '{source}', true),
                       ('{q2}', 2, 'published', 'stools-{tag}', '{source}', true);
            """)
            result = cli("consume", *args, "--ids-file", str(ids), env=env)
            self.assertEqual(result.returncode, 1)
            self.assertIn("distinct banked signal", result.stderr)
            self.assertEqual(sql(f"""
                SELECT count(*) FILTER (WHERE s.status = 'consumed'), count(h.signal_id)
                FROM creative_signals s LEFT JOIN creative_signal_uses h ON h.signal_id = s.id
                WHERE s.source_url = '{source}'
            """), "0|0")

    @unittest.skipUnless(DB_URL, "set SIGNAL_BANK_TEST_DATABASE_URL for disposable PostgreSQL at 0049")
    def test_local_postgres_lifecycle(self):
        url = urlsplit(DB_URL)
        self.assertIn(url.hostname, {"localhost", "127.0.0.1", "::1"})
        env = {**os.environ, "DATABASE_URL": DB_URL}
        pg = {**env, **bank.pg_env_from_url(DB_URL)}
        key, q1, q2, draft = (str(uuid4()) for _ in range(4))
        legacy = bank.parse_signals(ROW)[0]["legacy_key"]

        def sql(statement):
            result = subprocess.run(["psql", "-XqwtA", "-v", "ON_ERROR_STOP=1"],
                                    input=statement, capture_output=True, text=True, env=pg)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        def run(command, grade="9", lesson="04", expected=0):
            args = ["--limit", "50"] if command == "draw" else ["--signals", str(signals)]
            if command == "consume":
                args += ["--ids-file", str(ids)]
            result = cli(command, "--grade", grade, "--lesson", lesson, *args, env=env)
            self.assertEqual(result.returncode, expected, result.stderr)
            return result.stdout

        with tempfile.TemporaryDirectory() as tmp:
            signals, ids = (Path(tmp) / name for name in ("signals.md", "ids.json"))
            signals.write_text(f"{bank.HEADER}\n{ROW} {key} | yes | |\n", encoding="utf-8")
            self.assertIn("banked 1 new", run("bank"))
            self.assertIn("banked 0 new", run("bank"))
            self.assertIn(key, run("draw"))
            self.assertIn(key, run("draw", grade="10"))
            sql(f"""
                INSERT INTO questions
                    (question_id, question_number, status, signal_key, signal_source_url, needs_human_review)
                VALUES ('{q1}', 1, 'published', '{legacy}', 'https://example.test/source', true),
                       ('{q2}', 2, 'published', '{key}', 'https://example.test/source', true),
                       ('{draft}', 3, 'draft', '{key}', 'https://example.test/source', true);
            """)
            ids.write_text(json.dumps([draft]), encoding="utf-8")
            run("consume", expected=1)
            ids.write_text(json.dumps([q1]), encoding="utf-8")
            self.assertIn("consumed 1 signals", run("consume"))
            self.assertIn("1 already recorded", run("consume"))
            self.assertNotIn(key, run("draw", grade="10"))
            self.assertIn("unavailable for this run: " + key, run("bank"))
            sql(f"UPDATE creative_signals SET consumed_at = now() - interval '3 months' WHERE signal_key = '{key}'")
            self.assertNotIn(key, run("draw"))
            self.assertIn("| reused |", next(line for line in run("draw", grade="10").splitlines() if key in line))
            self.assertIn(key, run("draw", lesson="05"))
            ids.write_text(json.dumps([q2]), encoding="utf-8")
            self.assertIn("consumed 1 signals", run("consume", grade="10"))
            self.assertEqual(sql(f"""
                SELECT grade, lesson_number, consumed_grade, consumed_lesson_number, consumed_by_question_id
                FROM creative_signals WHERE signal_key = '{key}'
            """), f"9|4|10|4|{q2}")
            self.assertNotIn(key, run("draw", lesson="05"))
            sql(f"UPDATE creative_signals SET consumed_at = now() - interval '3 months' WHERE signal_key = '{key}'")
            self.assertNotIn(key, run("draw"))
            self.assertNotIn(key, run("draw", grade="10"))
            self.assertIn(key, run("draw", lesson="05"))


class SignalIdsCommandTests(unittest.TestCase):
    def test_documented_command_keeps_only_published_signal_questions(self):
        skill = (Path(__file__).resolve().parents[1] / "skills/generate/SKILL.md").read_text(encoding="utf-8")
        code = next(line for line in skill.splitlines() if "signal_key" in line and "python3 -c" in line).split("'")[1]
        ids = [f"00000000-0000-4000-8000-00000000001{n}" for n in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            staged, published = Path(tmp) / "staged.json", Path(tmp) / "ids.json"
            staged.write_text(json.dumps({"questions": [
                {"question_id": ids[0], "signal_key": "synthetic"}, {"question_id": ids[1]},
                {"question_id": ids[2], "signal_key": "unpublished"}]}))
            published.write_text(json.dumps(ids[:2]))
            done = subprocess.run([sys.executable, "-c", code, str(staged), str(published)],
                                  capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout), ids[:1])


if __name__ == "__main__":
    unittest.main()
