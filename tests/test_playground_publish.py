import contextlib
import datetime as dt
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
SPEC = importlib.util.spec_from_file_location("playground_publish", TOOLS / "playground-publish.py")
tool = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tool)

SID = "33333333-3333-4333-8333-333333333333"
SID2 = "44444444-4444-4444-8444-444444444444"
ID1 = "11111111-1111-4111-8111-111111111111"
ID2 = "22222222-2222-4222-8222-222222222222"
ID3 = "55555555-5555-4555-8555-555555555555"
ID4 = "66666666-6666-4666-8666-666666666666"
LESSON = "77777777-7777-4777-8777-777777777777"
ACTOR = tool.FakePlayground.ACTOR
STAMP = tool.FakePlayground.STAMP
SCOPE = {"grade": 6, "subject": "Mathematics", "medium": "sinhala"}
SCOPE_KV = "grade=6,subject=Mathematics,medium=sinhala"
FAKE_ENV = dict(tool._pub.FAKE_ENV)  # password "pw" — what FakePlayground's grant accepts
ORDER = [ID2, ID3, ID1]             # sort_order 0,1,2 — deliberately not the fixture's list order


def question(qid, n, so, flag=True, **kw):
    return {"question_id": qid, "question_number": n, "sort_order": so,
            "question_text": f"Question {n} text", "question_text_sinhala": None,
            "answers": [{"answer_id": f"aaaaaaaa-0000-4000-8000-{n:012d}", "approach": "a", "final_answer_latex": "$1$"}],
            "ingestion_metadata": {"needs_human_review": flag}, **kw}


def questions3(flag=True):
    return [question(ID1, 1, 2, flag), question(ID2, 2, 0, flag), question(ID3, 3, 1, flag)]


def session_row(sid=SID, **kw):
    return {"id": sid, "name": "test session", "grade": 6, "exam": None, "subject": "Mathematics",
            "medium": "sinhala", "difficulty_band": None, "lesson_ids": [LESSON], "r2_key": f"playground/{sid}/questions.json",
            "status": "active", "question_count": 3, "created_by_admin_id": ACTOR,
            "created_at": STAMP, "updated_at": STAMP, **kw}


def good_rows(sid, ids):
    return [{"question_id": i, "status": "published", "needs_human_review": True,
             "source_batch_id": sid, "source_paper_id": None, "signed_answers": 0, "signed_sub_answers": 0}
            for i in ids]


def summary(qid, n, **kw):
    return {"question_id": qid, "question_number": n, "status": "published", "needs_human_review": True,
            "source_paper_id": None, "source_batch_id": SID, "lesson_ids": [], "grade": 6, "exam": None,
            "subject": "Mathematics", "medium": "sinhala", "stem_excerpt": f"Q{n} stem excerpt",
            "has_diagram": False, "created_at": STAMP, **kw}


class PlaygroundTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.logs = []
        self.staged_path = self.root / "staged.json"
        self.staged_path.write_text(json.dumps({"questions": questions3()}))
        self.ids_path = self.root / "ids.json"
        self.ids_path.write_text(json.dumps([ID1, ID2, ID3]))
        self.ledger_path = self.root / "ledger.json"

    # ---------- helpers ----------
    def fake(self, qs=None, sess=None, **kw):
        return tool.FakePlayground({SID: sess or session_row()}, {SID: qs if qs is not None else questions3()}, **kw)

    def api(self, fake):
        return tool.PlaygroundApi(FAKE_ENV, transport=fake, log=self.logs.append)

    def test_comments_commands_use_admin_transport_and_devin_attribution(self):
        root = {"comment_id": ID2, "question_id": ID1, "body": "Please check the answer."}
        page = {"data": [{"session_id": SID, "session_name": "Batch", "question_id": ID1,
                          "comment": root, "thread": []}], "next_cursor": "next"}
        routes = {
            ("GET", "/v1/admin/playground/comments/open?limit=2&cursor=a%2Bb"): (200, page),
            ("POST", f"/v1/admin/questions/{ID1}/comments"): (201, {**root, "comment_id": ID3}),
            ("POST", f"/v1/admin/questions/comments/{ID2}/resolve"):
                (200, {**root, "resolved_by_kind": "devin", "resolved_at": "2026-12-13T00:00:00Z"}),
        }
        fake = self.fake()
        requests = []

        def transport(method, url, headers, body):
            parsed = tool.urllib.parse.urlparse(url)
            if parsed.path.startswith("/auth/v1/"):
                return fake(method, url, headers, body)
            self.assertTrue(headers["authorization"].startswith("Bearer tok"))
            path = parsed.path + ("?" + parsed.query if parsed.query else "")
            requests.append(json.loads(body) if body else None)
            status, response = routes[method, path]
            return status, json.dumps(response).encode()

        env_file = self.root / "env.local"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in tool._pub.FAKE_ENV.items()))
        out = self.root / "comments.json"
        for args in (["open", "--out", str(out), "--limit", "2", "--cursor", "a+b"],
                     ["reply", ID1, ID2, "--text", "Which part?"],
                     ["resolve", ID2, "--reply", "Checked and corrected."]):
            api = self.api(transport)
            argv = ["x", "comments", *args, "--env", str(env_file)]
            with mock.patch.object(tool, "PlaygroundApi", return_value=api), \
                 mock.patch.object(tool.sqlp, "find_auth_url", return_value=(None, "offline")) as proof, \
                 mock.patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(tool.main(), 0)
            self.assertEqual(proof.call_count, int(args[0] != "open"))
        self.assertEqual(json.loads(out.read_text()), page)
        self.assertEqual(requests, [
            None,
            {"author": "Devin", "author_kind": "devin", "parent_comment_id": ID2, "body": "Which part?"},
            {"author_kind": "devin", "reply": "Checked and corrected."},
        ])
        self.assertEqual((fake.grants, fake.logouts), (3, 3))

    def call(self, fn, *args, write=True, **kwargs):
        self.logs.clear()
        api = self.api(self.fake_obj)
        try:
            return fn(api, *args, log=self.logs.append, **kwargs)
        except tool.Refuse as e:
            self.logs.append(str(e))
            return e.code
        finally:
            # no auth DB URL in tests → a write prints the PENDING line, never runs psql
            with mock.patch.object(tool.sqlp, "find_auth_url", return_value=(None, "no url in tests")):
                tool.finish(api, write=write, log=self.logs.append)

    def run_pub(self, fake=None, accept=0, dry=False, scope=SCOPE, t77=None, sql=None,
                staged=None, ids=None, ledger=None, sid=SID):
        if fake is not None:
            self.fake_obj = fake
        elif getattr(self, "fake_obj", None) is None:
            self.fake_obj = self.fake()
        staged = staged or self.staged_path
        ids = ids or self.ids_path
        ledger = ledger or self.ledger_path
        t77 = t77 if t77 is not None else lambda *a: 0
        sql = sql if sql is not None else (lambda s: good_rows(SID, ORDER))
        return self.call(tool.run_publish, sid, staged, scope, ids, ledger, accept, dry, t77, sql)

    def new_fake(self, **kw):
        self.fake_obj = self.fake(**kw)
        return self.fake_obj

    def admin_writes(self, fake):
        return [c for c in fake.calls if c[0] in ("PUT", "POST") and c[1].startswith("/v1/admin")]

    # ---------- 1. scope mismatch refuses before any publish ----------
    def test_scope_mismatch_refuses_before_publish(self):
        fake = self.new_fake()
        rc = self.run_pub(scope={"grade": 7, "subject": "Mathematics", "medium": "sinhala"})
        self.assertEqual(rc, 3)
        self.assertFalse(fake.publishes)
        self.assertFalse(any(m == "POST" and p.endswith("/publish") for m, p in fake.calls))
        self.assertTrue(any("--scope" in l for l in self.logs))

    # ---------- 2. --ids-file is argparse-required and validated ----------
    def test_ids_file_required_and_validated(self):
        argv = ["playground-publish.py", "publish", SID, "--staged", str(self.staged_path),
                "--scope", SCOPE_KV, "--ledger", str(self.ledger_path)]
        with mock.patch("sys.argv", argv), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                tool.main()
        self.assertEqual(caught.exception.code, 2)
        for content in ("[]", json.dumps(["not-a-uuid"]), json.dumps([ID1, ID1]), "not json"):
            with self.subTest(content=content):
                self.ids_path.write_text(content)
                fake = self.new_fake()
                self.assertEqual(self.run_pub(), 3)
                self.assertFalse(fake.publishes)
        self.ids_path.write_text(json.dumps([ID1, ID2, ID3]))

    # ---------- 3. the signature guard ----------
    def test_signature_guard(self):
        for risk, accept, expected in [(2, None, 4), (2, 1, 4), (0, None, 4)]:
            with self.subTest(risk=risk, accept=accept):
                fake = self.new_fake(risk=risk)
                self.assertEqual(self.run_pub(accept=accept), expected)
                self.assertFalse(fake.publishes)
        fake = self.new_fake(risk=2)
        rc = self.run_pub(accept=2, dry=True)
        self.assertEqual(rc, 0)
        self.assertFalse(fake.publishes)
        self.assertTrue(any("nothing published" in l for l in self.logs))

    # ---------- 4. an archived session refuses every writing verb ----------
    def test_archived_session_refuses_writes(self):
        self.assertEqual(self.run_pub(fake=self.new_fake(archived={SID})), 3)
        self.assertFalse(self.admin_writes(self.fake_obj))
        self.assertTrue(any("batch_archived" in l for l in self.logs))
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, False, False), 3)
        self.assertFalse(self.admin_writes(self.fake_obj))
        self.assertEqual(self.call(tool.cmd_unpublish, SID, self.ids_path, self.ledger_path), 3)
        self.assertFalse(self.admin_writes(self.fake_obj))
        self.assertEqual(self.call(tool.cmd_flag_review, SID, self.ids_path, self.ledger_path), 3)
        self.assertFalse(self.admin_writes(self.fake_obj))

    # ---------- 5. staged file != server doc → refused (T77 pre-check) ----------
    def test_stale_doc_refuses(self):
        qs = questions3(); qs[1]["question_text"] += " (edited on the server)"
        fake = self.new_fake(qs=qs)
        self.assertEqual(self.run_pub(), 3)
        self.assertFalse(fake.publishes)
        self.assertFalse(any(p.endswith("/publish") for _, p in fake.calls))
        self.assertTrue(any("doc put" in l for l in self.logs))

    # ---------- 6. unflagged chosen / id not in the doc ----------
    def test_unflagged_and_missing_id_refuse(self):
        qs = questions3(flag=False)                       # staged file == server doc, so the flag check fires
        self.staged_path.write_text(json.dumps({"questions": qs}))
        fake = self.new_fake(qs=qs)
        self.assertEqual(self.run_pub(), 3)
        self.assertFalse(fake.publishes)
        self.assertTrue(any("unflagged" in l for l in self.logs))
        self.staged_path.write_text(json.dumps({"questions": questions3()}))
        self.ids_path.write_text(json.dumps([ID1, ID4]))
        fake = self.new_fake()
        self.assertEqual(self.run_pub(), 3)
        self.assertFalse(fake.publishes)
        self.assertTrue(any("not in the session" in l for l in self.logs))
        self.ids_path.write_text(json.dumps([ID1, ID2, ID3]))

    # ---------- 7. server-side validate gates the publish ----------
    def test_validate_gates_chosen_only(self):
        fake = self.new_fake(validate_errors={ID2: ["sub_questions[0].text is blank"]})
        self.assertEqual(self.run_pub(), 3)
        self.assertFalse(fake.publishes)
        qs = questions3() + [question(ID4, 4, 3)]
        fake = self.new_fake(qs=qs, validate_errors={ID4: ["unrelated error"]})
        self.assertEqual(self.run_pub(), 0)
        self.assertEqual(fake.publishes, [[i] for i in ORDER])

    # ---------- 8. the ledger holds the ids BEFORE the first publish request (T9) ----------
    def test_ledger_before_first_publish(self):
        fake = self.new_fake()
        seen = {}
        def check(_n):
            led = json.loads(self.ledger_path.read_text())
            seen["ids"] = led["sessions"][SID]["published"]["question_ids"]
        fake.on_publish = check
        self.assertEqual(self.run_pub(), 0)
        self.assertEqual(seen["ids"], ORDER)

    # ---------- 9. a clean run of 3 ----------
    def test_clean_run_order_writeback_readbacks_finish(self):
        t77_calls = []
        fake = self.new_fake(flake_first=True)
        rc = self.run_pub(t77=lambda *a: t77_calls.append(a) or 0)
        self.assertEqual(rc, 0)
        self.assertEqual(fake.publishes, [[ID2], [ID3], [ID1]])           # sort_order order, one id per request
        self.assertTrue(any("retrying once" in l for l in self.logs))      # the 000 retried once
        self.assertEqual(len(fake.put_bodies), 3)                          # a write-back PUT after EACH publish
        last = {q["question_id"]: q for q in fake.put_bodies[-1]}
        for i in ORDER:
            self.assertIs(last[i]["published"], True)
            self.assertIs((last[i]["ingestion_metadata"] or {}).get("needs_human_review"), True)
        self.assertEqual(fake.grants, 4)                                    # get, dry-run, loop, readback
        self.assertEqual(fake.logouts, fake.grants)
        self.assertEqual(fake.calls[-1], ("POST", "/auth/v1/logout?scope=local"))
        self.assertIn(f"q3: PENDING — no DB URL source; run tools/sql-proof.py q3 --actor {ACTOR} --session " + " ".join(f"99999999-0000-4000-8000-{n:012d}" for n in range(1, 5)), self.logs)
        secrets = ("pw", "tok1", "tok2", "tok3", "tok4", FAKE_ENV["VIBHAGA_ADMIN_EMAIL"])
        self.assertFalse(any(re.search(rf"\b{re.escape(s)}\b", l) for l in self.logs for s in secrets))
        self.assertEqual(len(t77_calls), 1)
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][SID]["published"]["question_ids"], ORDER)
        self.assertEqual(led["sessions"][SID]["status"], "active")

    # ---------- 10. a server that does NOT mirror the flag → read-back 1 fails ----------
    def test_writeback_missing_fails_readback(self):
        self.assertEqual(self.run_pub(fake=self.new_fake(put_drops_published=True)), 1)
        self.assertTrue(any("MISMATCH doc" in l for l in self.logs))

    # ---------- 11. a 500 mid-loop stops the run; the ledger stands ----------
    def test_publish_500_stops_mid_loop(self):
        fake = self.new_fake(fail_publish_at=2)
        self.assertEqual(self.run_pub(), 5)
        self.assertEqual(fake.publishes, [[ID2], [ID3]])
        self.assertEqual(len(fake.put_bodies), 1)                          # question 1's write-back landed
        self.assertTrue(any("STOPPED after 1/3" in l for l in self.logs))
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][SID]["published"]["question_ids"], ORDER)

    # ---------- 12. the provenance read-back ----------
    def test_provenance_failures_and_signature_warn(self):
        base = good_rows(SID, ORDER)
        cases = {
            "papered": [{**r, "source_paper_id": ID4} for r in base],
            "other_batch": [{**r, "source_batch_id": SID2} for r in base],
            "unflagged": [{**r, "needs_human_review": False} for r in base],
            "draft": [{**r, "status": "draft"} for r in base],
            "missing": base[:2],
            "dup": base + [base[0]],
        }
        for name, rows in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.run_pub(fake=self.new_fake(), sql=lambda s, r=rows: r), 1)
        signed = [dict(r, signed_answers=2) if r["question_id"] == ID2 else r for r in base]
        self.assertEqual(self.run_pub(fake=self.new_fake(), sql=lambda s: signed), 0)
        self.assertTrue(any("WARN human signature present (OD-D preserved)" in l for l in self.logs))

    # ---------- 13. clear-review / unflag-review: refused, zero network, no env read ----------
    def test_clear_and_unflag_review_refused_offline(self):
        for verb in ("clear-review", "unflag-review"):
            with self.subTest(verb=verb):
                argv = ["playground-publish.py", verb, SID, "--ids-file", str(self.ids_path), "--env", "/nonexistent"]
                with mock.patch("sys.argv", argv), mock.patch.object(tool, "PlaygroundApi") as apimock, \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    rc = tool.main()
                self.assertEqual(rc, 3)
                apimock.assert_not_called()
                self.assertIn("human act", out.getvalue())
                self.assertIn("/generate", out.getvalue())

    # ---------- 14. doc put's staged-doc guards ----------
    def test_doc_put_forwards_signal_metadata(self):
        fields = {"signal_key": "river-cleanup",
                  "signal_source_url": "https://news.example.test/river"}
        self.staged_path.write_text(json.dumps({"questions": [question(ID1, 1, 0, **fields)]}))
        fake = self.fake()
        api = self.api(fake)
        rc = tool.cmd_doc_put(api, SID, self.staged_path, self.ledger_path, False, False,
                              log=self.logs.append)
        self.assertEqual(rc, 0)
        doc = api.get_doc(SID)
        saved = next(q for q in doc["questions"] if q["question_id"] == ID1)
        self.assertEqual({field: saved[field] for field in fields}, fields)
        self.assertTrue(saved["ingestion_metadata"]["needs_human_review"])

    def test_doc_put_refusals(self):
        qs = questions3(); qs[0]["ingestion_metadata"] = {"needs_human_review": False}
        self.staged_path.write_text(json.dumps({"questions": qs}))
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, False, False), 3)
        self.assertFalse(fake.put_bodies)
        qs = questions3(); qs[1]["exam"] = "ol"
        self.staged_path.write_text(json.dumps({"questions": qs}))
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, False, False), 3)
        self.assertFalse(fake.put_bodies)
        self.staged_path.write_text(json.dumps({"questions": questions3()[:2]}))
        live = questions3(); live[2]["published"] = True; live[2]["published_at"] = STAMP
        fake = self.new_fake(qs=live)
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, True, False), 3)
        self.assertFalse(fake.put_bodies)
        self.staged_path.write_text(json.dumps({"questions": questions3()}))

    # ---------- 15. unpublish not_in_session / flag-review stale doc ----------
    def test_unpublish_not_in_session_and_stale_flag(self):
        self.ids_path.write_text(json.dumps([ID1, ID4]))
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_unpublish, SID, self.ids_path, self.ledger_path), 3)
        self.assertTrue(any(ID4 in l and "not_in_session" in l for l in self.logs))
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][SID]["unpublished"], [ID1])
        self.ids_path.write_text(json.dumps([ID1]))
        fake = self.new_fake(flag_stale_doc=True)
        self.assertEqual(self.call(tool.cmd_flag_review, SID, self.ids_path, self.ledger_path), 1)
        self.assertTrue(any("stale" in l for l in self.logs))
        self.ids_path.write_text(json.dumps([ID1, ID2, ID3]))

    # ---------- 16. session create records the ledger; grade+exam refuses before any call ----------
    def test_session_create_ledger_and_scope_rules(self):
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_session_create, "run 1", SCOPE_KV, LESSON, "easy", self.ledger_path), 0)
        new_sid = fake.created and f"00000000-0000-4000-8000-{fake.created:012d}"
        led = json.loads(self.ledger_path.read_text())
        ent = led["sessions"][new_sid]
        self.assertEqual(ent["name"], "run 1")
        self.assertEqual(ent["scope"], {"grade": 6, "subject": "Mathematics", "medium": "sinhala", "exam": None})
        self.assertEqual(ent["difficulty_band"], "easy")
        self.assertEqual(ent["lesson_ids"], [LESSON])
        self.assertEqual(ent["status"], "active")
        self.assertIn(new_sid, self.logs)
        for bad in ("grade=6,exam=ol,medium=sinhala", "medium=klingon,grade=6", "grade=6"):
            with self.subTest(scope=bad):
                fake = self.new_fake()
                self.assertEqual(self.call(tool.cmd_session_create, "x", bad, "", "easy", self.ledger_path), 2)
                self.assertFalse(fake.calls)          # refused BEFORE the password grant
        fake = self.new_fake()
        bad_ledger = self.root / "ledger.txt"
        self.assertEqual(self.call(tool.cmd_session_create, "run", SCOPE_KV, LESSON, "easy", bad_ledger), 2)
        self.assertFalse(fake.calls)
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_session_create, "run", SCOPE_KV, LESSON, "extreme", self.ledger_path), 2)
        self.assertFalse(fake.calls)

    def test_compose_session_name_standard(self):
        at_ol = dt.datetime(2026, 12, 6, 9, 35, tzinfo=dt.timezone.utc)   # 15:05 in Colombo
        scope = {"grade": None, "exam": "ol", "subject": "Mathematics", "medium": "sinhala"}
        self.assertEqual(
            tool.compose_session_name(scope, "31,12,23,26,12", "medium", 10, now=at_ol),
            "O/L · L12+L23+L26+L31 · Medium · 10Q · 06/12/26 15:05")
        at_g8 = dt.datetime(2026, 12, 6, 3, 35, tzinfo=dt.timezone.utc)   # 09:05 in Colombo
        grade_scope = {"grade": 8, "exam": None, "subject": "Mathematics", "medium": "sinhala"}
        self.assertEqual(
            tool.compose_session_name(grade_scope, "26", "easy", 10, now=at_g8),
            "G8 · L26 · Easy · 10Q · 06/12/26 09:05")
        al_scope = {**scope, "exam": "al"}
        self.assertTrue(tool.compose_session_name(al_scope, "2", "hard", 3, now=at_g8).startswith("A/L · L02 · Hard · 3Q ·"))

    def test_compose_session_name_validation(self):
        scope = {"grade": 8, "exam": None, "subject": "Mathematics", "medium": "sinhala"}
        for lessons in ("", "abc", "1,a", "0"):
            with self.subTest(lessons=lessons), self.assertRaises(tool.Refuse):
                tool.compose_session_name(scope, lessons, "easy", 10)
        for qcount in (None, 0, -1):
            with self.subTest(qcount=qcount), self.assertRaises(tool.Refuse):
                tool.compose_session_name(scope, "1", "easy", qcount)

    def test_session_create_composed_name_and_flag_rules(self):
        fake = self.new_fake()
        rc = self.call(tool.cmd_session_create, None, SCOPE_KV, LESSON, "easy", self.ledger_path,
                       lesson_numbers="26,1,01", qcount=10)
        self.assertEqual(rc, 0)
        new_sid = f"00000000-0000-4000-8000-{fake.created:012d}"
        name = fake.sessions[new_sid]["name"]
        self.assertRegex(name, r"^G6 · L01\+L26 · Easy · 10Q · \d{2}/\d{2}/\d{2} \d{2}:\d{2}$")
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][new_sid]["name"], name)

        cases = [
            ("manual", {"lesson_numbers": "1", "qcount": 10}),       # conflicts with --name
            (None, {"lesson_numbers": "x", "qcount": 10}),
            (None, {"lesson_numbers": "1"}),                         # missing --qcount
            (None, {"lesson_numbers": "1", "qcount": 0}),
            (None, {"qcount": 10}),                                  # qcount without composition
            (None, {}),                                              # neither manual nor composed
        ]
        for name, kwargs in cases:
            with self.subTest(name=name, kwargs=kwargs):
                fake = self.new_fake()
                self.assertEqual(self.call(tool.cmd_session_create, name, SCOPE_KV, LESSON, "easy", self.ledger_path, **kwargs), 2)
                self.assertFalse(fake.calls)

    def test_session_update_adds_lessons_and_reports_before_after(self):
        extra = "00000000-0000-4000-8000-000000000099"
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_session_update, SID, extra, "renamed", self.ledger_path), 0)
        self.assertEqual(fake.sessions[SID]["lesson_ids"], [LESSON, extra])
        self.assertEqual(fake.sessions[SID]["name"], "renamed")
        self.assertTrue(any("session update before:" in line for line in self.logs))
        self.assertTrue(any("session update after:" in line for line in self.logs))
        self.assertTrue(any(m == "PATCH" and p.endswith(f"/sessions/{SID}") for m, p in fake.calls))

    def test_session_update_refuses_archived_before_patch(self):
        fake = self.new_fake()
        fake.sessions[SID]["status"] = "archived"
        self.assertEqual(self.call(tool.cmd_session_update, SID, LESSON, None), 3)
        self.assertFalse(any(m == "PATCH" for m, _ in fake.calls))

    def test_session_update_persists_band(self):
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_session_update, SID, None, None, self.ledger_path,
                                   difficulty="hard"), 0)
        self.assertEqual(fake.sessions[SID]["difficulty_band"], "hard")
        self.assertTrue(any("difficulty_band" in line and '"hard"' in line for line in self.logs))

    # ---------- 17. a bad session id exits 2 with zero calls ----------
    def test_bad_session_id_zero_calls(self):
        env_file = self.root / "env.local"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in FAKE_ENV.items()))
        for argv in (["x", "session", "show", "not-a-uuid", "--env", str(env_file)],
                     ["x", "doc", "get", "bad", "--out", str(self.root / "o.json"), "--env", str(env_file)],
                     ["x", "publish", "!!", "--staged", "s", "--scope", "g", "--ids-file", "i", "--ledger", "l", "--env", str(env_file)]):
            with self.subTest(argv=argv):
                with mock.patch("sys.argv", argv), mock.patch.object(tool, "PlaygroundApi") as apimock, \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(tool.main(), 2)
                apimock.assert_not_called()

    # ---------- F1: upper-cased ids normalise against the lower-case server ----------
    def test_uppercase_ids_normalise(self):
        self.ids_path.write_text(json.dumps([i.upper() for i in [ID1, ID2, ID3]]))
        fake = self.new_fake()                                          # doc + session ids are lower-case
        rc = self.run_pub(sid=SID.upper(), sql=lambda s: good_rows(SID, ORDER))  # Postgres renders lower-case
        self.assertEqual(rc, 0)
        self.assertEqual(fake.publishes, [[i] for i in ORDER])
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][SID]["published"]["question_ids"], ORDER)
        self.ids_path.write_text(json.dumps([ID1, ID2, ID3]))

    # ---------- 18. the ledger merge never drops another session's key ----------
    def test_ledger_merge_keeps_other_sessions(self):
        other = {"name": "other", "scope": SCOPE, "status": "active", "published": {"question_ids": [ID4], "written_at": STAMP}}
        self.ledger_path.write_text(json.dumps({"sessions": {SID2: other, "deadbeef-0000-4000-8000-000000000000": {"status": "archived", "custom": 1}}}))
        self.assertEqual(self.run_pub(fake=self.new_fake()), 0)
        led = json.loads(self.ledger_path.read_text())
        self.assertEqual(led["sessions"][SID2], other)
        self.assertEqual(led["sessions"]["deadbeef-0000-4000-8000-000000000000"], {"status": "archived", "custom": 1})
        self.assertIn(SID, led["sessions"])

    # ---------- the three read-only additions ----------
    def test_lessons_filter(self):
        lessons = [
            {"lesson_id": LESSON, "grade": 6, "exam": None, "subject": "Mathematics", "name": "Fractions", "name_sinhala": "භාග", "sort_order": 2},
            {"lesson_id": ID4, "grade": 6, "exam": None, "subject": "Mathematics", "name": "Numbers", "name_sinhala": None, "sort_order": 1},
            {"lesson_id": ID1, "grade": None, "exam": "ol", "subject": "Mathematics", "name": "Algebra", "name_sinhala": None, "sort_order": 3},
        ]
        self.fake_obj = tool.FakePlayground({}, {}, lessons=lessons)
        self.assertEqual(self.call(tool.cmd_lessons, 6, None, None, write=False), 0)
        lines = [l for l in self.logs if "|" in l]
        self.assertEqual(len(lines), 2)
        self.assertIn("Numbers", lines[0]) and self.assertIn("Fractions", lines[1])   # sort_order order
        self.assertEqual([l.rsplit("|", 1)[1].strip() for l in lines], ["L01", "L02"])   # site position, not sort_order
        self.logs.clear()
        self.assertEqual(self.call(tool.cmd_lessons, None, None, None, write=False), 0)
        self.assertTrue(any("Algebra" in l and l.endswith("L01") for l in self.logs))    # numbered per scope
        self.assertEqual(self.call(tool.cmd_lessons, 6, "ol", None, write=False), 2)              # grade+exam → 2
        bad = [dict(lessons[0], sort_order="x")]
        self.fake_obj = tool.FakePlayground({}, {}, lessons=bad)
        self.assertEqual(self.call(tool.cmd_lessons, None, None, None, write=False), 5)

    def test_questions_list_params_and_cursor(self):
        corpus = [summary(ID1, 1), summary(ID2, 2), summary(ID3, 3)]
        self.fake_obj = tool.FakePlayground({}, {}, corpus=corpus, page_size=2)
        params = {"status": "published", "needs_human_review": "true", "grade": 6, "subject": "Mathematics",
                  "medium": "sinhala", "lesson_id": LESSON, "batch_id": SID, "q": "fraction", "limit": 2}
        out = self.root / "q.json"
        self.assertEqual(self.call(tool.cmd_questions_list, params, True, out, write=False), 0)
        list_calls = [p for m, p in self.fake_obj.calls if m == "GET" and "playground/questions?" in p]
        self.assertEqual(len(list_calls), 2)                                          # --all followed the cursor
        self.assertIn("cursor=2", list_calls[1])
        for frag in ("status=published", "needs_human_review=true", "grade=6", "subject=Mathematics",
                     "medium=sinhala", f"lesson_id={LESSON}", f"batch_id={SID}", "q=fraction", "limit=2"):
            self.assertIn(frag, list_calls[0])
        self.assertEqual(len(json.loads(out.read_text())), 3)
        self.assertTrue(any("flagged" in l and "batch" in l and "Q1" in l for l in self.logs))
        self.assertEqual(self.call(tool.cmd_questions_list, {"grade": 6, "exam": "ol"}, False, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_questions_list, {"batch_id": "nope"}, False, None, write=False), 2)

    def similar_body(self, n=1, **kw):
        nb = {"question_id": ID1, "score": 0.812, "lesson_ids": [LESSON], "source_batch_id": None, "needs_human_review": False,
              "stem": "A synthetic stored stem about angles.", "parts": ["Part a.", "Part b."]}
        body = {"scope": {"grade": 6, "exam": None, "subject": "Mathematics"}, "model": "@cf/baai/bge-m3", "k": 5,
                "pool_size": 40, "pool_unembedded": 0, "results": [{"key": f"Q{i + 1}", "neighbours": [nb]} for i in range(n)]}
        body.update(kw)
        return body

    def test_similar_prints_neighbours_and_sends_items(self):
        self.fake_obj = tool.FakePlayground({}, {}, similar=self.similar_body(pool_unembedded=3))
        out = self.root / "sim.json"
        items = [{"key": "Q1", "stem": "Draw a triangle.", "parts": ["Measure the angle."]}]
        rc = self.call(tool.cmd_similar, {"grade": 6, "exam": None, "subject": "Mathematics"}, items, 5, ID2, out, write=False)
        self.assertEqual(rc, 0)
        self.assertEqual(self.fake_obj.bodies[-1], {"grade": 6, "subject": "Mathematics", "items": items, "k": 5, "exclude_batch_id": ID2})
        self.assertTrue(any("0.812" in l and ID1 in l and "live" in l for l in self.logs))
        self.assertTrue(any(l.startswith("WARN: 3 published row(s)") for l in self.logs))
        self.assertTrue(any("evidence, not a verdict" in l for l in self.logs))
        self.assertEqual(json.loads(out.read_text())["pool_size"], 40)

    def test_similar_refusals_and_malformed(self):
        self.fake_obj = tool.FakePlayground({}, {}, similar=self.similar_body())
        items = [{"key": "Q1", "stem": "x", "parts": []}]
        self.assertEqual(self.call(tool.cmd_similar, {"grade": 6, "exam": "ol", "subject": "Mathematics"}, items, 5, None, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_similar, {"grade": None, "exam": None, "subject": "Mathematics"}, items, 5, None, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_similar, {"grade": 6, "exam": None, "subject": "Mathematics"}, items, 11, None, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_similar, {"grade": 6, "exam": None, "subject": "Mathematics"}, [], 5, None, None, write=False), 2)
        self.assertEqual(self.fake_obj.bodies, [])
        # wrong result count / bad uuid → refused, body withheld
        self.fake_obj = tool.FakePlayground({}, {}, similar=self.similar_body(n=2))
        self.assertEqual(self.call(tool.cmd_similar, {"grade": 6, "exam": None, "subject": "Mathematics"}, items, 5, None, None, write=False), 5)
        self.assertIn("malformed similar response (body withheld)", self.logs)
        bad = self.similar_body()
        bad["results"][0]["neighbours"][0]["question_id"] = "nope"
        self.fake_obj = tool.FakePlayground({}, {}, similar=bad)
        self.assertEqual(self.call(tool.cmd_similar, {"grade": 6, "exam": None, "subject": "Mathematics"}, items, 5, None, None, write=False), 5)

    def test_load_similar_items_content_yaml_and_plain_list(self):
        p = self.root / "content.json"
        p.write_text(json.dumps({"questions": [{"n": 3, "stem": "S", "stem_si": "සි", "parts": [
            {"label": "a", "text": "A", "parts": [{"label": "i", "text": "A.i"}]}, {"label": "b", "text": "B"}]}]}))
        self.assertEqual(tool.load_similar_items(p), [{"key": "Q3", "stem": "S", "parts": ["A", "A.i", "B"]}])
        p.write_text(json.dumps([{"key": "plan-1", "stem": "S", "parts": ["x"]}, {"parts": ["only parts"]}]))
        self.assertEqual(tool.load_similar_items(p), [{"key": "plan-1", "stem": "S", "parts": ["x"]}, {"key": "#2", "stem": None, "parts": ["only parts"]}])
        p.write_text(json.dumps([{"stem": "s"}] * 21))
        with self.assertRaises(tool.Refuse): tool.load_similar_items(p)

    def test_embeddings_refresh_loops_until_done(self):
        mk = lambda emb, rem: {"scope": {}, "model": "@cf/baai/bge-m3", "dry_run": False, "scanned": 10, "up_to_date": 10 - emb - rem, "embedded": emb, "remaining": rem}
        self.fake_obj = tool.FakePlayground({}, {}, refresh=[mk(4, 4), mk(4, 0)])
        self.assertEqual(self.call(tool.cmd_embeddings_refresh, {"grade": 6, "exam": None, "subject": None}, 4, 20, False, write=False), 0)
        self.assertEqual(self.fake_obj.bodies, [{"grade": 6, "limit": 4}, {"grade": 6, "limit": 4}])
        self.assertTrue(any("embedded 8 this run" in l for l in self.logs))
        # stops at --max-calls with work left → exit 1 (re-run resumes)
        self.fake_obj = tool.FakePlayground({}, {}, refresh=[mk(4, 4), mk(4, 0)])
        self.assertEqual(self.call(tool.cmd_embeddings_refresh, {"grade": None, "exam": None, "subject": None}, 4, 1, False, write=False), 1)
        self.assertEqual(self.call(tool.cmd_embeddings_refresh, {"grade": 6, "exam": "ol", "subject": None}, 4, 1, False, write=False), 2)
        self.assertEqual(self.call(tool.cmd_embeddings_refresh, {"grade": 6, "exam": None, "subject": None}, 301, 1, False, write=False), 2)
        self.fake_obj = tool.FakePlayground({}, {}, refresh=[{"embedded": "4"}])
        self.assertEqual(self.call(tool.cmd_embeddings_refresh, {"grade": 6, "exam": None, "subject": None}, 4, 1, False, write=False), 5)

    def coverage_body(self, **kw):
        body = {"scope": {"grade": 6, "exam": None, "subject": "Mathematics", "status": "all", "needs_human_review": False, "medium": "sinhala"},
                "total_questions": 7, "untagged": 1, "multi_lesson": 0,
                "lessons": [{"lesson_id": LESSON, "name": "Fractions", "name_sinhala": None, "sort_order": 2},
                            {"lesson_id": ID4, "name": "Numbers", "name_sinhala": None, "sort_order": 1},
                            {"lesson_id": ID1, "name": "Angles", "name_sinhala": None, "sort_order": 3}],
                "lesson_counts": {ID4: {"total": 2, "published": 2, "draft": 0, "flagged": 1, "single_lesson": 1},
                                  ID1: {"total": 5, "published": 5, "draft": 0, "flagged": 0, "single_lesson": 4}},
                "pairs": [{"lesson_a": ID4, "lesson_b": ID1, "count": 1}], "orphan_lesson_ids": []}
        body.update(kw)
        return body

    def test_coverage_table_and_params(self):
        self.fake_obj = tool.FakePlayground({}, {}, coverage=self.coverage_body())
        params = {"grade": 6, "subject": "Mathematics", "status": "all", "needs_human_review": "false",
                  "medium": "sinhala", "difficulty_band": "none"}
        out = self.root / "cov.json"
        self.assertEqual(self.call(tool.cmd_coverage, params, 2, True, out, write=False), 0)
        calls = [p for m, p in self.fake_obj.calls if m == "GET" and p.startswith("/v1/admin/coverage")]
        self.assertEqual(len(calls), 1)
        for frag in ("grade=6", "subject=Mathematics", "status=all", "needs_human_review=false",
                     "medium=sinhala", "difficulty_band=none"):
            self.assertIn(frag, calls[0])
        self.assertEqual(self.fake_obj.grants, 1); self.assertEqual(self.fake_obj.logouts, 1)   # fresh grant, logout last
        rows = [l for l in self.logs if l.rstrip().endswith((LESSON, ID4, ID1))]
        self.assertEqual([r.split()[-1] for r in rows], [LESSON, ID4, ID1])                     # thinnest first
        self.assertTrue(rows[0].startswith("None")) and self.assertTrue(rows[1].startswith("Thin"))
        self.assertFalse(rows[2].startswith(("None", "Thin")))
        self.assertIn("    1", rows[1].split("Numbers")[0])                                     # flagged column
        self.assertTrue(any(l.startswith("lessons: 3 · None 1 · Thin (1..2) 1 · pair cells 1") for l in self.logs))
        self.assertTrue(any(l.startswith("pair    1  Numbers × Angles") for l in self.logs))
        self.assertTrue(any("untagged 1" in l and "orphans 0" in l for l in self.logs))
        self.assertEqual(json.loads(out.read_text())["total_questions"], 7)
        self.assertFalse(any("tok1" in l or "Bearer" in l for l in self.logs))                   # no token in output

    def test_coverage_refusals(self):
        self.fake_obj = tool.FakePlayground({}, {}, coverage=self.coverage_body())
        self.assertEqual(self.call(tool.cmd_coverage, {"grade": 6, "exam": "ol"}, 2, False, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_coverage, {"subject": "Mathematics"}, 2, False, None, write=False), 2)
        self.assertEqual(self.call(tool.cmd_coverage, {"grade": 6}, -1, False, None, write=False), 2)
        self.assertEqual(self.fake_obj.grants, 0)                                                # refused before any grant
        self.fake_obj = tool.FakePlayground({}, {}, coverage=self.coverage_body(pairs=[{"lesson_a": "x", "lesson_b": ID1, "count": 1}]))
        self.assertEqual(self.call(tool.cmd_coverage, {"grade": 6}, 2, False, None, write=False), 5)
        self.assertIn("malformed coverage response (body withheld)", self.logs)
        self.fake_obj = tool.FakePlayground({}, {}, coverage=self.coverage_body(total_questions="7"))
        self.assertEqual(self.call(tool.cmd_coverage, {"grade": 6}, 2, False, None, write=False), 5)
        self.fake_obj = tool.FakePlayground({}, {}, coverage=self.coverage_body(orphan_lesson_ids=[ID3]))
        self.assertEqual(self.call(tool.cmd_coverage, {"exam": "ol"}, 2, False, None, write=False), 0)
        self.assertTrue(any(ID3 in l and "orphan" in l for l in self.logs))

    def test_question_show(self):
        detail = {"question": {"question_id": ID1, "question_number": 1}, "sub_questions": [], "sub_answers": [], "answers": []}
        self.fake_obj = tool.FakePlayground({}, {}, question_detail=detail)
        self.assertEqual(self.call(tool.cmd_question_show, ID1, None, write=False), 0)
        self.assertIn(ID1, "".join(self.logs))
        out = self.root / "one.json"
        self.assertEqual(self.call(tool.cmd_question_show, ID1, out, write=False), 0)
        self.assertEqual(json.loads(out.read_text()), detail)
        self.assertTrue(any(p.endswith(f"/playground/questions/{ID1}") for _, p in self.fake_obj.calls))

    # ---------- supporting surfaces used by the flows above ----------
    def test_session_show_list_archive(self):
        fake = self.new_fake()
        self.assertEqual(self.call(tool.cmd_session_show, SID, write=False), 0)
        self.assertIn(SID, "".join(self.logs))
        self.assertEqual(self.call(tool.cmd_session_list, "active", 10, write=False), 0)
        self.assertIn(SID, "".join(self.logs))
        self.assertEqual(self.call(tool.cmd_session_archive, SID, self.ledger_path), 0)
        self.assertEqual(fake.sessions[SID]["status"], "archived")
        self.assertEqual(json.loads(self.ledger_path.read_text())["sessions"][SID]["status"], "archived")

    def test_doc_get_and_put_happy_path(self):
        fake = self.new_fake()
        out = self.root / "doc.json"
        self.assertEqual(self.call(tool.cmd_doc_get, SID, out, write=False), 0)
        got = json.loads(out.read_text())
        self.assertEqual(set(got), {"session", "questions", "stats"})                # ready dropped
        self.assertEqual(len(got["questions"]), 3)
        qs = questions3() + [question(ID4, 4, 3)]
        self.staged_path.write_text(json.dumps(qs))                                  # a bare list also loads
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, False, False), 0)
        self.assertEqual(len(fake.docs[SID]), 4)

    def test_validate_subcommand(self):
        self.fake_obj = self.new_fake(validate_errors={ID1: ["bad label"]}, validate_warnings={ID2: ["no a11y description"]})
        self.assertEqual(self.call(tool.cmd_validate, SID, self.staged_path, write=False), 3)
        self.assertTrue(any("Q1" in l for l in self.logs))
        self.assertTrue(any("error: bad label" in l for l in self.logs))
        self.assertTrue(any("warn: no a11y description" in l for l in self.logs))
        self.fake_obj = self.new_fake()
        self.assertEqual(self.call(tool.cmd_validate, SID, self.staged_path, write=False), 0)

    def test_doc_put_archived_before_guard_order(self):
        # archived is checked on the GET session even when the staged file itself is clean
        fake = self.new_fake(archived={SID})
        self.assertEqual(self.call(tool.cmd_doc_put, SID, self.staged_path, self.ledger_path, False, False), 3)
        self.assertFalse(fake.put_bodies)


class FinishQ3(unittest.TestCase):
    """After a WRITE subcommand's logout the revocation is PROVEN (Q3, sql-proof's own runner,
    mocked here); a read-only command prints nothing past the logout line (B1/B2)."""

    Q3_OK = {"actor_exists": 1, "run_sessions": 1, "sessions": 0, "active_refresh_tokens": 0, "actor_is_admin": 1, "ok": True}
    Q3_BAD = {"actor_exists": 1, "run_sessions": 1, "sessions": 2, "active_refresh_tokens": 0, "actor_is_admin": 1, "ok": False}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ledger_path = self.root / "ledger.json"
        self.logs = []
        fake = tool.FakePlayground({}, {})
        self.api = tool.PlaygroundApi(dict(tool._pub.FAKE_ENV), transport=fake, log=self.logs.append)
        self.api.token = "tok"; self.api.user_id = tool.FakePlayground.ACTOR; self.api.session_ids = [ID1]

    def finish(self, **kw):
        kw.setdefault("write", True)
        return tool.finish(self.api, log=self.logs.append, **kw)

    def test_read_only_prints_nothing_past_logout(self):
        self.assertEqual(self.finish(write=False), 0)
        self.assertEqual(self.logs, [f"logout?scope=local → HTTP 204 (a 204 is NOT the proof — agent-identities §3)"])

    def test_write_without_url_prints_one_pending_line(self):
        with mock.patch.object(tool.sqlp, "find_auth_url", return_value=(None, "none")):
            self.assertEqual(self.finish(), 0)
        self.assertEqual(self.logs[-1],
                         f"q3: PENDING — no DB URL source; run tools/sql-proof.py q3 --actor {tool.FakePlayground.ACTOR} --session {ID1}")
        self.assertFalse(any("orchestrator" in l for l in self.logs))

    def test_write_ok_records_the_ledger(self):
        with mock.patch.object(tool.sqlp, "find_auth_url", return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof", return_value=dict(self.Q3_OK)):
            self.assertEqual(self.finish(sid=SID, ledger=self.ledger_path), 0)
        self.assertEqual(self.logs[-1], "q3: ok")
        q3 = json.loads(self.ledger_path.read_text())["sessions"][SID]["q3"]
        self.assertEqual(q3["counts"], {"actor_exists": 1, "run_sessions": 1, "sessions": 0, "active_refresh_tokens": 0, "actor_is_admin": 1})
        self.assertIs(q3["ok"], True)
        self.assertEqual(q3["actor"], tool.FakePlayground.ACTOR)
        self.assertIn("checked_at", q3)
        self.assertEqual(q3["run_sessions"], [ID1])

    def test_proof_covers_exactly_the_sessions_this_run_opened(self):
        self.api.token = None; self.api.session_ids = []
        self.api.fresh_token("one"); self.api.fresh_token("two")
        with mock.patch.object(tool.sqlp, "find_auth_url", return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof", return_value=dict(self.Q3_OK)) as proof:
            self.assertEqual(self.finish(), 0)
        opened = [f"99999999-0000-4000-8000-{n:012d}" for n in (1, 2)]
        self.assertEqual(proof.call_args.args[2],
                         [("actor_id", tool.FakePlayground.ACTOR), ("session_ids", "{" + ",".join(opened) + "}")])
        self.assertEqual(self.api.t.logouts, 2)                                # the replaced session and the last one

    def test_a_token_without_a_session_id_is_not_ok(self):
        self.api.session_ids = [ID1, None]
        with mock.patch.object(tool.sqlp, "find_auth_url") as fau:
            self.assertEqual(self.finish(), 5)
        self.assertIn("named no session id", self.logs[-1]); fau.assert_not_called()

    def test_write_not_ok_returns_5_and_names_the_counts(self):
        with mock.patch.object(tool.sqlp, "find_auth_url", return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof", return_value=dict(self.Q3_BAD)):
            self.assertEqual(self.finish(sid=SID, ledger=self.ledger_path), 5)
        self.assertIn("q3: NOT ok — sessions=2", self.logs[-1])
        self.assertIs(json.loads(self.ledger_path.read_text())["sessions"][SID]["q3"]["ok"], False)

    def test_psql_failure_is_not_ok_not_pending(self):
        with mock.patch.object(tool.sqlp, "find_auth_url", return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof", side_effect=SystemExit(1)):
            self.assertEqual(self.finish(), 5)
        self.assertIn("psql failed", self.logs[-1])

    def test_no_actor_id_is_silent(self):
        # a write refused BEFORE any grant leaves no session to revoke — print nothing at all
        self.api.user_id = None
        with mock.patch.object(tool.sqlp, "find_auth_url",
                               return_value=("postgres://x@invalid.test/db", "test")) as fau:
            self.assertEqual(self.finish(), 0)
        self.assertFalse(any(l.startswith("q3:") for l in self.logs))
        fau.assert_not_called()                        # never even resolves the URL

    def test_main_returns_5_when_q3_fails_after_a_write(self):
        env_file = self.root / "env.local"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in tool._pub.FAKE_ENV.items()))
        staged = self.root / "staged.json"
        staged.write_text(json.dumps({"questions": []}))
        api = tool.PlaygroundApi(dict(tool._pub.FAKE_ENV),
                               transport=tool.FakePlayground({SID: session_row()}, {SID: []}),
                               log=lambda l: None)
        argv = ["x", "doc", "put", SID, "--staged", str(staged), "--ledger", str(self.ledger_path),
                "--env", str(env_file)]
        with mock.patch.object(tool, "PlaygroundApi", return_value=api), \
             mock.patch.object(tool.sqlp, "find_auth_url", return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof", return_value=dict(self.Q3_BAD)), \
             mock.patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(tool.main(), 5)

    def test_refused_write_after_a_grant_still_runs_q3(self):
        # `doc put` refused post-grant (a staged row without the flag) — the Refuse exit wins,
        # but the session was signed in, so the revocation is still proven
        env_file = self.root / "env.local"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in tool._pub.FAKE_ENV.items()))
        staged = self.root / "staged.json"
        staged.write_text(json.dumps({"questions": [
            {"question_id": "00000000-0000-4000-8000-000000000001",
             "ingestion_metadata": {"needs_human_review": False}}]}))
        api = tool.PlaygroundApi(dict(tool._pub.FAKE_ENV),
                               transport=tool.FakePlayground({SID: session_row()}, {SID: []}),
                               log=lambda l: None)
        argv = ["x", "doc", "put", SID, "--staged", str(staged),
                "--ledger", str(self.ledger_path), "--env", str(env_file)]
        with mock.patch.object(tool, "PlaygroundApi", return_value=api), \
             mock.patch.object(tool.sqlp, "find_auth_url",
                               return_value=("postgres://x@invalid.test/db", "test")), \
             mock.patch.object(tool.sqlp, "run_proof",
                               return_value=dict(self.Q3_OK)) as rp, \
             mock.patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
            rc = tool.main()
        self.assertEqual(rc, 3)                       # the refusal's own exit code
        rp.assert_called_once()                       # and the revocation proof still ran

    def test_main_read_only_subcommand_never_runs_q3(self):
        env_file = self.root / "env.local"
        env_file.write_text("\n".join(f"{k}={v}" for k, v in tool._pub.FAKE_ENV.items()))
        api = tool.PlaygroundApi(dict(tool._pub.FAKE_ENV),
                               transport=tool.FakePlayground({SID: session_row()}, {}),
                               log=lambda l: None)
        argv = ["x", "session", "list", "--env", str(env_file)]
        with mock.patch.object(tool, "PlaygroundApi", return_value=api), \
             mock.patch.object(tool.sqlp, "find_auth_url") as find, \
             mock.patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(tool.main(), 0)
        find.assert_not_called()                        # a read-only command never reaches the proof
        self.assertNotIn("orchestrator", out.getvalue())
        self.assertNotIn("q3:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
