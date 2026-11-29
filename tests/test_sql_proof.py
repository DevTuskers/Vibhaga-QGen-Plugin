#!/usr/bin/env python3
"""tools/sql-proof.py — offline tests. No DB, no network:

  · the REAL queries.sql slices to exactly one guarded statement for Q2 (opens WITH) and Q3;
  · a fake `psql` shell script on PATH records its argv and prints a canned header + row —
    the URL must never reach argv (PG* env only) and stdin must carry the read-only prefix;
  · ok=t → exit 0; ok=f → exit 1 naming the failing counts; psql non-zero → exit 1;
  · non-uuid id / --expected 0 / a guard-refused slice → exit 2 (a real NOT ok);
  · q3 with no URL source anywhere → exit 3 (a PENDING for the caller — the proof never ran).

All ids are synthetic (00000000-0000-4000-8000-0000000000NN); the URLs are *.invalid.test.
"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
QUERIES = HERE.parent / "queries.sql"

SPEC = importlib.util.spec_from_file_location("sql_proof", TOOLS / "sql-proof.py")
sp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sp)

SID = "00000000-0000-4000-8000-0000000000e1"
ACTOR = "00000000-0000-4000-8000-0000000000e2"

Q2_COLS = ["session_exists", "questions", "not_flagged", "not_published", "no_band", "papered",
           "scope_mismatch", "parts", "answers", "signed_answers", "sub_answers",
           "signed_sub_answers", "unanswered_leaves", "ok"]
Q3_COLS = ["actor_exists", "sessions", "active_refresh_tokens", "actor_is_admin", "ok"]

# Canned-output psql: records argv (one per line), asserts the read-only prefix on stdin, prints
# $FAKE_PSQL_OUT, or exits $FAKE_PSQL_EXIT with a stderr line when set.
FAKE_PSQL = """#!/bin/sh
printf '%s\\n' "$@" >> "$FAKE_PSQL_ARGV"; printf -- '--\n' >> "$FAKE_PSQL_ARGV"
data=$(cat)
case "$data" in
  "set default_transaction_read_only=on;"*) ;;
  *) echo "read-only prefix missing" >&2; exit 9;;
esac
case "$data" in
  *"-- QF"*) case "$data" in *"set row_security=off;"*) ;; *) exit 7;; esac ;;
  *"-- Q2"*|*"-- Q3"*) ;;
  *) echo "no Q marker in stdin" >&2; exit 8;;
esac
if [ -n "$FAKE_PSQL_EXIT" ]; then
  if [ -n "$FAKE_PSQL_ERR" ]; then printf '%s' "$FAKE_PSQL_ERR" >&2; else echo "psql: synthetic failure" >&2; fi
  exit "$FAKE_PSQL_EXIT"
fi
case "$data" in
  *"-- Q2c"*)
    if [ -n "$FAKE_Q2C_ERROR" ]; then echo "$FAKE_Q2C_ERROR" >&2; exit 3; fi
    payload=$(printf '%s\\n' "$data" | sed -n 's/^\\\\set expected_signals_b64 //p')
    [ "$payload" = "$(cat "$FAKE_EXPECTED_SIGNALS_FILE")" ] || exit 6
    printf '%s\\n' "$FAKE_PSQL_OUT_C";;
  *"-- Q2b"*) printf '%s\\n' "${FAKE_PSQL_OUT_B:-$FAKE_PSQL_OUT}";;
  *)          printf '%s\\n' "$FAKE_PSQL_OUT";;
esac
"""


def out_line(cols, vals):
    return "\t".join(cols) + "\n" + "\t".join(str(v) for v in vals)


class SliceTests(unittest.TestCase):
    def setUp(self):
        self.sql = QUERIES.read_text(encoding="utf-8")

    def test_real_q2_block_is_one_guarded_with_statement(self):
        raw = sp.slice_proof(self.sql, "Q2")
        self.assertTrue(raw.lstrip().startswith("-- Q2"), "slice starts at the Q2 marker")
        stmt = "\n".join(l for l in raw.splitlines() if not l.lstrip().startswith("--")).strip()
        self.assertTrue(stmt.upper().startswith("WITH"), stmt[:80])
        self.assertTrue(stmt.endswith(";"))
        self.assertNotIn(";", stmt[:-1], "the slice must hold exactly one statement")
        self.assertIn(":'batch_id'", stmt)
        self.assertIn(":expected", stmt)

    def test_real_q2b_block_is_one_guarded_with_statement_and_q2_is_not_q2b(self):
        """`-- Q2` must NOT swallow `-- Q2b` (and vice versa) — the two proofs are separate rows."""
        q2 = sp.slice_proof(self.sql, "Q2")
        q2b = sp.slice_proof(self.sql, "Q2b")
        self.assertNotIn("stem_no_english", q2)
        stmt_b = "\n".join(l for l in q2b.splitlines() if not l.lstrip().startswith("--")).strip()
        self.assertTrue(stmt_b.upper().startswith("WITH"), stmt_b[:80])
        self.assertIn("stem_no_english", stmt_b)
        self.assertIn(":'batch_id'", stmt_b)
        self.assertTrue(stmt_b.endswith(";"))
        self.assertNotIn(";", stmt_b[:-1])

    def test_real_q3_block_is_one_guarded_select(self):
        raw = sp.slice_proof(self.sql, "Q3")
        stmt = "\n".join(l for l in raw.splitlines() if not l.lstrip().startswith("--")).strip()
        self.assertTrue(stmt.upper().startswith("SELECT"), stmt[:80])
        self.assertTrue(stmt.endswith(";"))
        self.assertNotIn(";", stmt[:-1])
        self.assertIn(":'actor_id'", stmt)

    def test_write_token_and_multi_statement_refused(self):
        with self.assertRaises(SystemExit) as e:
            sp.slice_proof("-- Q2\nWITH x AS (SELECT 1) DELETE FROM q;", "Q2")
        self.assertEqual(e.exception.code, 2)
        with self.assertRaises(SystemExit) as e:
            sp.slice_proof("-- Q3\nSELECT 1; SELECT 2;", "Q3")
        self.assertEqual(e.exception.code, 2)

    def test_neither_with_nor_select_refused(self):
        with self.assertRaises(SystemExit) as e:
            sp.slice_proof("-- Q3\nVALUES (1);", "Q3")
        self.assertEqual(e.exception.code, 2)


class FailingTests(unittest.TestCase):
    def test_q2_failing_names_each_broken_invariant(self):
        counts = {"session_exists": 1, "questions": 4, "not_flagged": 0, "not_published": 4,
                  "no_band": 0,
                  "papered": 0, "scope_mismatch": 0, "signed_answers": 0, "signed_sub_answers": 0,
                  "unanswered_leaves": 0}
        self.assertEqual(sp.failing_q2(counts, 4), ["not_published=4"])
        counts["not_published"] = 0
        counts["no_band"] = 2
        self.assertEqual(sp.failing_q2(counts, 4), ["no_band=2"])
        counts["questions"] = 3
        self.assertIn("questions=3 (expected 4)", sp.failing_q2(counts, 4))

    def test_q2b_failing_names_each_missing_side(self):
        counts = {"questions": 4, "stem_no_english": 0, "stem_no_sinhala": 2,
                  "part_text_no_english": 0, "approach_no_english": 0, "approach_no_sinhala": 1,
                  "final_no_english": 0, "part_approach_no_english": 0,
                  "part_approach_no_sinhala": 0, "part_final_no_english": 0}
        self.assertEqual(sp.failing_q2b(counts), ["stem_no_sinhala=2", "approach_no_sinhala=1"])
        counts["questions"] = 0
        self.assertIn("questions=0", sp.failing_q2b(counts))

    def test_q3_failing(self):
        counts = {"actor_exists": 1, "sessions": 2, "active_refresh_tokens": 0,
                  "actor_is_admin": 1}
        self.assertEqual(sp.failing_q3(counts), ["sessions=2"])
        counts["actor_is_admin"] = 0   # a student uid is not evidence for an admin sign-out
        self.assertEqual(sp.failing_q3(counts), ["actor_is_admin=0", "sessions=2"])


class EndToEnd(unittest.TestCase):
    """A fake `psql` executable on PATH checks DB credentials and signal transport."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.bindir = root / "bin"
        self.bindir.mkdir()
        psql = self.bindir / "psql"
        psql.write_text(FAKE_PSQL, encoding="utf-8")
        psql.chmod(0o755)
        self.argv_log = root / "argv.log"
        self.staged = root / "staged.json"
        self.staged.write_text(json.dumps({"questions": [{"question_id": SID}]}))
        self.ids = root / "ids.json"
        self.ids.write_text(json.dumps([SID]))
        self.expected_signals_file = root / "expected-signals.b64"
        self.env = {
            "PATH": f"{self.bindir}{os.pathsep}{os.environ.get('PATH', '')}",
            "FAKE_PSQL_ARGV": str(self.argv_log),
            "VIBHAGA_ADMIN_ENV": "/nonexistent/offline-test-only",
            "DATABASE_URL": "postgres://proof:s3cret%40pw@db.invalid.test:6543/fakedb",
            "VIBHAGA_ADMIN_AUTH_DB_URL": "postgres://proof:s3cret%40pw@auth.invalid.test:6543/authdb",
            # empty defaults: the stub treats "" as unset and ambient leakage can't reach a test
            "FAKE_PSQL_OUT": "",
            "FAKE_PSQL_OUT_B": "",
            "FAKE_PSQL_OUT_C": out_line(["signal_questions", "signal_mismatches", "ok"], [0, 0, "t"]),
            "FAKE_EXPECTED_SIGNALS_FILE": str(self.expected_signals_file),
            "FAKE_Q2C_ERROR": "",
            "FAKE_PSQL_EXIT": "",
            "FAKE_PSQL_ERR": "",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *args, drop=(), extra=None, expected_signals=()):
        if args[0] == "q2" and "--staged" not in args:
            args += ("--staged", str(self.staged))
        if args[0] == "q2" and "--ids-file" not in args:
            args += ("--ids-file", str(self.ids))
        self.expected_signals_file.write_bytes(base64.b64encode(json.dumps(expected_signals).encode("utf-8")))
        env = {**self.env, **(extra or {})}
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, env), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            for k in drop:
                os.environ.pop(k, None)
            try:
                rc = sp.main(list(args))
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def test_family_stems_writes_all_statuses_snapshot_by_scoped_key_or_id(self):
        path = Path(self.tmp.name) / "published.json"
        snapshot = {"family_id": SID, "family_key": "synthetic-family", "lesson_id": ACTOR,
                    "questions": [{"question_id": ACTOR, "stem": "Line one\n\nLine two.",
                                   "stem_si": "සිංහල පෙළ.", "signal_key": "river-cleanup",
                                   "signal_source_url": "https://news.example.test/river"}]}
        block = sp.slice_proof(QUERIES.read_text(), "QF")
        self.assertIn("JOIN family f ON q.family_id = f.family_id", block)
        self.assertNotIn("status =", block)
        for selector, argv_entry in (
            (("--family-key", "synthetic-family", "--lesson-id", ACTOR), f"lesson_id={ACTOR}"),
            (("--family-id", SID), f"family_id={SID}"),
        ):
            rc, out, err = self.run_main("family-stems", *selector, "--out", str(path),
                                         extra={"FAKE_PSQL_OUT": out_line(["snapshot"], [json.dumps(snapshot)])})
            self.assertEqual(rc, 0, err)
            self.assertEqual(snapshot, json.loads(path.read_text()))
            self.assertIn("1 existing question(s)", out)
            self.assertNotIn("Line one", out)
            argv = self.argv_log.read_text()
            self.assertIn(argv_entry, argv)
            self.assertNotIn("s3cret", argv)
            self.assertNotIn("db.invalid.test", argv)

    def test_family_stems_new_family_is_distinct_from_a_failed_query(self):
        path = Path(self.tmp.name) / "published.json"
        snapshot = {"family_id": None, "family_key": "synthetic-family", "lesson_id": ACTOR,
                    "questions": []}
        args = ("family-stems", "--family-key", "synthetic-family", "--lesson-id", ACTOR, "--out", str(path))
        rc, _, err = self.run_main(*args, extra={"FAKE_PSQL_EXIT": "1"})
        self.assertEqual(rc, 1, err)
        self.assertFalse(path.exists())
        payload = {"FAKE_PSQL_OUT": out_line(["snapshot"], [json.dumps(snapshot)])}
        rc, _, err = self.run_main("family-stems", "--family-id", SID, "--out", str(path), extra=payload)
        self.assertEqual(rc, 1, err)
        self.assertFalse(path.exists())
        rc, out, err = self.run_main(*args, extra=payload)
        self.assertEqual(rc, 0, err)
        self.assertIn("new family", out)
        self.assertEqual(snapshot, json.loads(path.read_text()))

    def test_family_stems_refuses_unscoped_key(self):
        path = Path(self.tmp.name) / "published.json"
        rc, _, err = self.run_main("family-stems", "--family-key", "synthetic-family", "--out", str(path))
        self.assertEqual(rc, 2, err)
        self.assertIn("--lesson-id UUID", err)
        self.assertFalse(path.exists())

    # ---- q2 -----------------------------------------------------------------
    def test_q2_ok_t_exits_0(self):
        vals = [1, 4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, "t"]
        rc, out, err = self.run_main("q2", SID, "--expected", "4",
                                     extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, vals)})
        self.assertEqual(rc, 0, err)
        self.assertIn("not_published=0", out)
        self.assertIn("ok=t", out)
        self.assertIn("q2: ok", out)
        self.assertIn("DB URL from DATABASE_URL env", err)
        self.assertNotIn("s3cret", err + out)

    def test_q2_ok_f_exits_1_naming_the_failing_counts(self):
        vals = [1, 4, 0, 4, 0, 0, 0, 0, 4, 0, 0, 0, 0, "f"]
        rc, out, _ = self.run_main("q2", SID, "--expected", "4",
                                   extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, vals)})
        self.assertEqual(rc, 1)
        self.assertIn("q2: NOT ok — not_published=4", out)

    def test_q2_psql_failure_exits_1(self):
        rc, _, err = self.run_main("q2", SID, "--expected", "4",
                                   extra={"FAKE_PSQL_EXIT": "3"})
        self.assertEqual(rc, 1)
        self.assertIn("psql failed on q2", err)
        self.assertIn("synthetic failure", err)

    def test_psql_failure_shows_the_error_line_and_the_tail(self):
        # the owner once saw only `^` — the caret under psql's position marker. The ERROR/FATAL
        # line plus up to the last 3 stderr lines must print.
        canned = ("psql: error: connection to server failed\n"
                  'FATAL:  password authentication failed for user "proof"\n'
                  "LINE 1: SELECT bogus\n"
                  "       ^\n")
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   extra={"FAKE_PSQL_EXIT": "2", "FAKE_PSQL_ERR": canned})
        self.assertEqual(rc, 1)
        self.assertIn('FATAL:  password authentication failed for user "<user>"', err)
        self.assertIn("LINE 1: SELECT bogus", err)
        self.assertIn("^", err)
        self.assertNotIn("s3cret", err)
        self.assertNotIn('"proof"', err)

    def test_psql_failure_redacts_host_ip_and_user(self):
        # a connection failure echoes the server host + resolved IP — they must be blanked
        canned = ('psql: error: connection to server at "db.abc123.supabase.example.test" '
                  '(203.0.113.7), port 6543 failed: Connection refused\n'
                  'psql: error: could not translate host name "auth.invalid.test" to address\n'
                  'FATAL:  password authentication failed for user "proof"\n')
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   extra={"FAKE_PSQL_EXIT": "2", "FAKE_PSQL_ERR": canned})
        self.assertEqual(rc, 1)
        self.assertNotIn("db.abc123.supabase.example.test", err)
        self.assertNotIn("auth.invalid.test", err)   # the URL's own host is redacted too
        self.assertNotIn("203.0.113.7", err)
        self.assertNotIn('"proof"', err)
        self.assertIn("<host>", err)
        self.assertIn("<ip>", err)
        self.assertIn('user "<user>"', err)
        self.assertIn("Connection refused", err)     # the error wording survives

    def test_psql_missing_qgen_function_adds_the_setup_hint(self):
        # on a project without the one-time step-11 setup qgen.q3 is absent
        canned = ('ERROR:  function qgen.q3(uuid) does not exist\n'
                  "LINE 1: ...FROM qgen.q3('00000000-0000-4000-8000-0000000000f0'::uuid) f\n"
                  "                 ^\n"
                  "HINT:  No function matches the given name and argument types.\n")
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   extra={"FAKE_PSQL_EXIT": "3", "FAKE_PSQL_ERR": canned})
        self.assertEqual(rc, 1)
        self.assertIn("qgen.q3 missing", err)
        self.assertIn("step 11", err)

    def test_psql_permission_denied_adds_the_grant_hint(self):
        canned = ("ERROR:  permission denied for function q3\n"
                  "LINE 1: ...qgen.q3(...\n"
                  "                 ^\n")
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   extra={"FAKE_PSQL_EXIT": "3", "FAKE_PSQL_ERR": canned})
        self.assertEqual(rc, 1)
        self.assertIn("USAGE on schema qgen and EXECUTE on qgen.q3", err)
        self.assertIn("step 11", err)

    def test_q2_argv_never_carries_the_url(self):
        vals = [1, 4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, "t"]
        rc, _, _ = self.run_main("q2", SID, "--expected", "4",
                                 extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, vals)})
        self.assertEqual(rc, 0)
        argv = self.argv_log.read_text()
        self.assertIn(f"batch_id={SID}", argv)
        self.assertIn("expected=4", argv)
        self.assertIn("ON_ERROR_STOP=1", argv)
        self.assertIn("-f\n-\n", argv)
        self.assertNotIn("postgres://", argv)
        self.assertNotIn("s3cret", argv)
        self.assertNotIn("db.invalid.test", argv)

    def test_q2_runs_q2b_and_a_failing_q2b_flips_the_verdict(self):
        q2_vals = [1, 4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, "t"]
        q2b_cols = ["questions", "stem_no_english", "stem_no_sinhala", "part_text_no_english",
                    "approach_no_english", "approach_no_sinhala", "final_no_english",
                    "part_approach_no_english", "part_approach_no_sinhala",
                    "part_final_no_english", "ok"]
        q2b_bad = [4, 0, 2, 0, 0, 1, 0, 0, 0, 0, "f"]
        rc, out, _ = self.run_main(
            "q2", SID, "--expected", "4",
            extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, q2_vals),
                   "FAKE_PSQL_OUT_B": out_line(q2b_cols, q2b_bad)})
        self.assertEqual(rc, 1)
        self.assertIn("q2: ok", out)
        self.assertIn("q2b: NOT ok", out)
        self.assertIn("stem_no_sinhala=2", out)
        # both sides green → the combined verdict is ok
        q2b_ok = [4, 0, 0, 0, 0, 0, 0, 0, 0, 0, "t"]
        rc2, out2, _ = self.run_main(
            "q2", SID, "--expected", "4",
            extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, q2_vals),
                   "FAKE_PSQL_OUT_B": out_line(q2b_cols, q2b_ok)})
        self.assertEqual(rc2, 0)
        self.assertIn("q2b: ok", out2)

    def test_q2_non_uuid_and_bad_expected_exit_2(self):
        rc, _, err = self.run_main("q2", "not-a-uuid", "--expected", "4")
        self.assertEqual(rc, 2)
        self.assertIn("not a uuid", err)
        rc, _, err = self.run_main("q2", SID, "--expected", "0")
        self.assertEqual(rc, 2)
        self.assertIn("positive", err)

    def test_q2_out_writes_counts_json(self):
        vals = [1, 4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, "t"]
        out_path = Path(self.tmp.name) / "proof.json"
        rc, _, _ = self.run_main("q2", SID, "--expected", "4", "--out", str(out_path),
                                 extra={"FAKE_PSQL_OUT": out_line(Q2_COLS, vals)})
        self.assertEqual(rc, 0)
        payload = json.loads(out_path.read_text())
        self.assertEqual(payload["query"], "Q2")
        self.assertEqual(payload["session_id"], SID)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["counts"]["questions"], 4)
        self.assertNotIn("ok", payload["counts"])
        self.assertEqual(payload["counts"]["q2c"], {"signal_questions": 0, "signal_mismatches": 0})

    def test_q2c_checks_expected_signals_and_fails_on_mismatch_or_missing_columns(self):
        signal = {"question_id": ACTOR, "signal_source_url": "https://news.example.test/river",
                  "signal_key": "river-tour"}
        self.staged.write_text(json.dumps({"questions": [{"question_id": SID}, signal]}))
        self.ids.write_text(json.dumps([SID, ACTOR]))
        vals = [1, 4, 0, 0, 0, 0, 0, 0, 4, 0, 0, 0, 0, "t"]
        env = {"FAKE_PSQL_OUT": out_line(Q2_COLS, vals)}
        block = sp.slice_proof(QUERIES.read_text(), "Q2c")
        self.assertIn("q.source_batch_id = :'batch_id'::uuid", block)
        for field in ("signal_source_url", "signal_key"):
            self.assertIn(f"q.{field} IS DISTINCT FROM e.{field}", block)
        for mismatches in (0, 1):
            result = out_line(["signal_questions", "signal_mismatches", "ok"],
                              [1, mismatches, "f" if mismatches else "t"])
            rc, out, err = self.run_main("q2", SID, "--expected", "4",
                                         extra={**env, "FAKE_PSQL_OUT_C": result}, expected_signals=[signal])
            self.assertEqual(rc, mismatches, err)
            self.assertIn("q2c: NOT ok" if mismatches else "q2c: ok", out)
            self.assertNotIn(signal["signal_source_url"], self.argv_log.read_text())
        rc, out, err = self.run_main("q2", SID, "--expected", "4",
                                     extra={**env, "FAKE_Q2C_ERROR": "ERROR: column q.signal_key does not exist"},
                                     expected_signals=[signal])
        self.assertEqual(rc, 1)
        self.assertNotIn("q2c: ok", out)
        self.assertIn("column q.signal_key does not exist", err)

    def test_q2c_ignores_signals_on_unselected_staged_drafts(self):
        chosen = {"question_id": SID, "signal_source_url": "https://news.example.test/river",
                  "signal_key": "river-plan"}
        draft = {"question_id": ACTOR, "signal_source_url": "https://news.example.test/parks",
                 "signal_key": "park-plan"}
        self.staged.write_text(json.dumps({"questions": [chosen, draft]}))
        self.ids.write_text(json.dumps([SID.upper()]))
        vals = [1, 1, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, "t"]
        rc, out, err = self.run_main("q2", SID, "--expected", "1", extra={
            "FAKE_PSQL_OUT": out_line(Q2_COLS, vals),
            "FAKE_PSQL_OUT_C": out_line(["signal_questions", "signal_mismatches", "ok"], [1, 0, "t"]),
        }, expected_signals=[chosen])
        self.assertEqual(rc, 0, err)
        self.assertIn("q2c: ok", out)

    def test_q2c_refuses_empty_duplicate_or_unmatched_publish_ids(self):
        for ids, message in (([], "unique question UUIDs"), ([SID, SID.upper()], "unique question UUIDs"),
                             ([ACTOR], "--staged is missing question IDs")):
            with self.subTest(ids=ids):
                self.ids.write_text(json.dumps(ids))
                rc, _, err = self.run_main("q2", SID, "--expected", "1")
                self.assertEqual(rc, 2)
                self.assertIn(message, err)

    def test_q2c_streams_a_signal_payload_larger_than_the_exec_entry_limit(self):
        url = "https://news.example.test/" + "a" * 1900 + "?q=';/\\data"
        signals = [{"question_id": f"00000000-0000-4000-8000-{i:012x}",
                    "signal_source_url": url, "signal_key": f"topic-{i}"}
                   for i in range(100)]
        self.assertGreater(len(json.dumps(signals)), 128 * 1024)
        self.staged.write_text(json.dumps({"questions": signals}))
        self.ids.write_text(json.dumps([signal["question_id"] for signal in signals]))
        vals = [1, 100, 0, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0, "t"]
        rc, out, err = self.run_main("q2", SID, "--expected", "100", extra={
            "FAKE_PSQL_OUT": out_line(Q2_COLS, vals),
            "FAKE_PSQL_OUT_C": out_line(["signal_questions", "signal_mismatches", "ok"], [100, 0, "t"]),
        }, expected_signals=signals)
        self.assertEqual(rc, 0, err)
        self.assertIn("q2c: ok", out)
        self.assertNotIn(self.expected_signals_file.read_text(), self.argv_log.read_text())

    # ---- q3 -----------------------------------------------------------------
    def test_q3_ok_t_exits_0(self):
        vals = [1, 0, 0, 1, "t"]
        rc, out, err = self.run_main("q3", "--actor", ACTOR,
                                     extra={"FAKE_PSQL_OUT": out_line(Q3_COLS, vals)})
        self.assertEqual(rc, 0, err)
        self.assertIn("q3: ok", out)
        self.assertIn("auth DB URL from VIBHAGA_ADMIN_AUTH_DB_URL env", err)
        self.assertNotIn("s3cret", err + out)
        argv = self.argv_log.read_text()
        self.assertIn(f"actor_id={ACTOR}", argv)
        self.assertNotIn("postgres://", argv)
        self.assertNotIn("auth.invalid.test", argv)

    def test_q3_ok_f_exits_1_naming_sessions(self):
        vals = [1, 2, 1, 1, "f"]
        rc, out, _ = self.run_main("q3", "--actor", ACTOR,
                                   extra={"FAKE_PSQL_OUT": out_line(Q3_COLS, vals)})
        self.assertEqual(rc, 1)
        self.assertIn("q3: NOT ok", out)
        self.assertIn("sessions=2", out)
        self.assertIn("active_refresh_tokens=1", out)

    def test_q3_no_url_source_exits_3(self):
        # exit 3 — distinct from a failed proof — so callers map it to PENDING, not NOT ok
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   drop=("VIBHAGA_ADMIN_AUTH_DB_URL", "DATABASE_URL"))
        self.assertEqual(rc, 3)
        self.assertIn("VIBHAGA_ADMIN_AUTH_DB_URL", err)
        self.assertIn("DATABASE_URL", err)
        self.assertNotIn("postgres://", err)

    def test_q3_unreadable_auth_env_exits_3(self):
        # an --auth-env that resolves to nothing is the same "no URL source" verdict
        rc, _, err = self.run_main("q3", "--actor", ACTOR,
                                   "--auth-env", str(Path(self.tmp.name) / "missing.env"))
        self.assertEqual(rc, 3)
        self.assertIn("not a readable file", err)

    def test_q3_falls_back_to_the_content_db_chain(self):
        # merged project: with the transition-era var absent, q3 resolves like q2
        vals = [1, 0, 0, 1, "t"]
        rc, out, err = self.run_main("q3", "--actor", ACTOR,
                                     drop=("VIBHAGA_ADMIN_AUTH_DB_URL",),
                                     extra={"FAKE_PSQL_OUT": out_line(Q3_COLS, vals)})
        self.assertEqual(rc, 0, err)
        self.assertIn("q3: ok", out)
        self.assertIn("auth DB URL from DATABASE_URL env", err)
        argv = self.argv_log.read_text()
        self.assertIn(f"actor_id={ACTOR}", argv)
        self.assertNotIn("db.invalid.test", argv)

    def test_q3_auth_env_file_beats_env_var(self):
        envfile = Path(self.tmp.name) / "auth.env"
        envfile.write_text("VIBHAGA_ADMIN_AUTH_DB_URL=postgres://proof:x@file.invalid.test/db\n")
        vals = [1, 0, 0, 1, "t"]
        rc, _, err = self.run_main("q3", "--actor", ACTOR, "--auth-env", str(envfile),
                                   extra={"FAKE_PSQL_OUT": out_line(Q3_COLS, vals)})
        self.assertEqual(rc, 0, err)
        self.assertIn(f"auth DB URL from --auth-env {envfile}", err)

    def test_q3_auth_env_file_accepts_a_database_url_line(self):
        # a file with only DATABASE_URL doubles as q2's --db-env on the merged project
        envfile = Path(self.tmp.name) / "db.env"
        envfile.write_text("DATABASE_URL=postgres://proof:x@file.invalid.test/db\n")
        vals = [1, 0, 0, 1, "t"]
        rc, _, err = self.run_main("q3", "--actor", ACTOR, "--auth-env", str(envfile),
                                   extra={"FAKE_PSQL_OUT": out_line(Q3_COLS, vals)})
        self.assertEqual(rc, 0, err)
        self.assertIn(f"auth DB URL from --auth-env {envfile}", err)

    def test_q3_auth_env_file_without_either_key_exits_3(self):
        envfile = Path(self.tmp.name) / "empty.env"
        envfile.write_text("SOME_OTHER_KEY=x\n")
        rc, _, err = self.run_main("q3", "--actor", ACTOR, "--auth-env", str(envfile))
        self.assertEqual(rc, 3)
        self.assertIn("no VIBHAGA_ADMIN_AUTH_DB_URL or DATABASE_URL line", err)
        self.assertNotIn("postgres://", err)

    def test_q3_bad_actor_exits_2(self):
        rc, _, err = self.run_main("q3", "--actor", "nope")
        self.assertEqual(rc, 2)
        self.assertIn("not a uuid", err)


if __name__ == "__main__":
    unittest.main()
