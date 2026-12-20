#!/usr/bin/env python3
"""critic-read.py — the qgen-critic's ONE-COMMAND read of a playground batch (W6).

    python3 tools/critic-read.py <batch_id> --out DIR [--db-env PATH] [--queries PATH]
                              [--previous DIR-or-FILE]
    python3 tools/critic-read.py hashes <batch_id> [--out FILE] [--db-env PATH] [--queries PATH]

`hashes` (W9-H1) prints the `Q<n> <sha256 of the exact q4b line>` lines hashes.txt would hold —
nothing else is written unless --out is given — so two critic rounds can be diffed without
re-opening actor files. `--previous` (W9-H2) takes the earlier round's report dir (its
hashes.txt) or a hashes file: fields.json + figures.txt then cover only CHANGED-or-NEW
questions, the unchanged ones land in `carried.txt` (`Q<n> <hash>` each), and stdout prints
`changed: […] · carried: […] · gone: […]`.

Slices the Q4a/Q4b/Q4c/Q4d/Q4e blocks out of `queries.sql` (from each `-- Q4x` header comment line to the
terminating `;` of its statement — a `;` inside a `-- ` comment line does not terminate), asserts
each slice is a single SELECT with no write token (a
smoke check — the read-only transaction is the guard; slicing stops at the first `;` on a
non-comment line, so Q4 must never hold a `;` inside a literal), and runs each read-only through `psql -X -A -t -q -w
-v ON_ERROR_STOP=1 -v batch_id=<id> -f -` with the SQL on stdin prefixed
`set default_transaction_read_only=on;`. The DB URL is NEVER on argv or printed — it is split into
PG* environment variables (a password on argv leaks into `ps`; `-f -` on stdin so `:'actor_id'`
interpolates — `psql -c` does not).

DB URL resolution: `--db-env` file → `DATABASE_URL` env → `publish.find_db_url` (env, then the
admin env file's DATABASE_URL line, then `Vibhaga-DB/.env` beside Vibhaga-Admin — reused, not copied). The SOURCE (never the value) is
printed to stderr as `critic-read: DB URL from <…>`.

Writes into DIR:
  q4a.json     the session row (exactly one object — else exit 1 "session not found")
  q4b.jsonl    one JSON object per question, exactly as psql printed it (0 lines → exit 1)
  q4c.jsonl    one JSON object per OTHER question sharing a lesson (0 lines is a valid answer)
  q4e.jsonl    decision 0026: per batch question, its 5 nearest PUBLISHED neighbours in the same pool by
               stored embedding (any lesson, untagged included), `for_question_number` + `rank` + `score`;
               empty when Q4d says `question_embeddings` is not in the DB yet or nothing is refreshed —
               stdout names any batch question with no vector
  fields.json  markdown-gate input [{id, field, text}] for every non-null student string —
               the COALESCE compat keys AND the explicit *_english/*_sinhala sides (0024):
               `Q1.stem`/`Q1.stem_sinhala`, `Q2.b.text`/`Q2.b.text_sinhala`, `Q2.b.approach`/
               `Q2.b.final` per answer (nested label paths `Q3.a.i`; `ans<k>` suffix when a node
               carries more than one answer)
  hashes.txt   `Q<n> <sha256 of the exact q4b line>` per question — the critic's tamper anchor
  figures.txt  every non-null diagram variant in visual-check's id scheme (Sinhala: .si suffix):
               `Q<n>[.<label>][.ans<k>]<TAB><answer_id | sub_answer_id | ->` — `ans<k>` is the
               1-based index into the node's answer list. The uuid column exists because
               visual-check numbers ans<k> by STAGED order while q4b's arrays are ordered by
               created_at,id — on a multi-answer node the two can disagree, so map by uuid.
  brief.txt    the critic pack: `scope-cards.py brief` for exactly this session's lessons —
               Q4a's session_lessons mapped to cards by lesson number (a G6 lesson's
               sort_order is its number ×10) under <corpus>/maths/grade-NN/scope-cards/, the
               grade taken from the session row. A lesson with no card gets a line saying
               so. The corpus resolves --corpus → VIBHAGA_CORPUS → the sibling checkout; an
               unresolvable corpus leaves a reason line, never a failure.

A part whose parent_sub_question_id is not in the batch's part set is never dropped: it lands under
`Q<n>.ORPHAN<k>` (fields + figures + part count) with a `critic-read: WARNING …` line on stderr.

Summary line: `critic-read: N question(s) · P part(s) · F figure(s) · K other row(s) on the same
lessons → DIR`.

Exit: 0 ok · 1 ran but the batch is not there (session not found / 0 questions) or a query failed ·
2 usage / missing input (non-uuid batch_id, no DB URL, queries.sql block missing or fails the
read-only assertion).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _admin_auth as _auth  # noqa: E402  (shared env-file resolver; ENV_PATH is resolved at import)
from publish import find_db_url, load_db_url, read_env  # noqa: E402  (the W1 loader — reused, not copied)

import importlib.util  # noqa: E402
_spec_sc = importlib.util.spec_from_file_location(
    "scope_cards", Path(__file__).resolve().parent / "scope-cards.py")
sc = importlib.util.module_from_spec(_spec_sc)   # brief_card + corpus resolution — reused
_spec_sc.loader.exec_module(sc)

HERE = Path(__file__).resolve().parent
QUERIES = HERE.parent / "queries.sql"
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
# A smoke check, not a sandbox: the read-only transaction is the real guard. Word-bounded so
# `updated_at`/`inserted` can't trip it.
WRITE_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|ALTER|DROP|TRUNCATE|CREATE|GRANT|REVOKE|COPY|CALL|DO|MERGE|INTO|EXPLAIN)\b",
    re.I)
BLOCKS = {"q4a": "Q4a", "q4b": "Q4b", "q4c": "Q4c", "q4d": "Q4d", "q4e": "Q4e"}

# Message prefix — sql-proof.py imports these helpers and sets its own name before calling them.
PROG = "critic-read"


def die(msg: str, code: int = 2) -> "SystemExit":
    print(f"{PROG}: {msg}", file=sys.stderr)
    raise SystemExit(code)


def slice_block(sql_text: str, marker: str) -> str:
    """From the `-- <marker>` header comment line through the statement's terminating `;`.
    The terminator is the first `;` on a NON-comment line — `-- ` comment lines may legitimately
    end a bullet with `;` (Q2's header does), and cutting there would slice mid-comment. A `;`
    inside a statement's string literal still breaks the slice — queries.sql holds none."""
    lines = sql_text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(rf"-- {marker}\b", l)), None)
    if start is None:
        die(f"queries.sql has no `-- {marker}` block")
    out = []
    for line in lines[start:]:
        if line.lstrip().startswith("--"):
            out.append(line)
            continue
        if ";" in line:
            # Cut at the first `;` — unless what follows it is a real statement tail rather than a
            # trailing `-- ` comment: keep the whole line so the single-statement assertion sees it.
            tail = line[line.index(";") + 1:]
            out.append(line[: line.index(";") + 1] if not tail.strip() or tail.strip().startswith("--")
                       else line)
            return "\n".join(out)
        out.append(line)
    die(f"queries.sql `-- {marker}` block has no terminating `;`")


def assert_single_select(block: str, marker: str) -> str:
    """The slice minus its `-- ` comment lines must be ONE statement, starting SELECT, and carry no
    write token. Returns the bare statement (comments stripped)."""
    stmt = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("--")).strip()
    if not stmt.endswith(";"):
        die(f"queries.sql `{marker}` block is not a terminated statement")
    core = stmt[:-1].strip()
    if ";" in core:
        die(f"queries.sql `{marker}` block holds more than one statement")
    if not re.match(r"(?i)select\b", core):
        die(f"queries.sql `{marker}` block does not start with SELECT")
    m = WRITE_TOKENS.search(core)
    if m:
        die(f"queries.sql `{marker}` block contains write token {m.group(1).upper()} — refused")
    return stmt


def pg_env_from_url(raw: str) -> dict[str, str]:
    """postgres URL → libpq env vars, so the password is never on psql's argv and never printed.
    `?sslmode=` honoured; default `require`."""
    u = urllib.parse.urlsplit(raw)  # raises ValueError on a malformed URL — caller surfaces it
    if not u.hostname or not u.username:
        die("the DB URL is not a postgres URL (needs host + user)")
    q = urllib.parse.parse_qs(u.query)
    return {
        "PGHOST": u.hostname,  # urlsplit already strips IPv6 brackets and lowercases
        "PGPORT": str(u.port or 5432),
        "PGUSER": urllib.parse.unquote(u.username),
        "PGPASSWORD": urllib.parse.unquote(u.password or ""),
        "PGDATABASE": urllib.parse.unquote(u.path.lstrip("/")) or "postgres",
        "PGSSLMODE": (q.get("sslmode") or ["require"])[0],
    }


def resolve_db_url(db_env: str | None) -> str:
    """`--db-env` file → `DATABASE_URL` env → publish.find_db_url (env, then the admin env file's DATABASE_URL line, then Vibhaga-DB/.env beside
    Admin). An explicit --db-env beats an ambient env var. Prints the SOURCE — never the value."""
    if db_env:
        p = Path(db_env)
        if not p.is_file():
            die(f"--db-env {db_env} is not a readable file")
        url = read_env(p).get("DATABASE_URL")
        if not url:
            die(f"--db-env {db_env} has no DATABASE_URL line")
        print(f"{PROG}: DB URL from --db-env {db_env}", file=sys.stderr)
        return url
    if os.environ.get("DATABASE_URL"):
        print(f"{PROG}: DB URL from DATABASE_URL env", file=sys.stderr)
        return os.environ["DATABASE_URL"]
    url, src = find_db_url(_auth.ENV_PATH)
    if not url:
        die("no DATABASE_URL in the environment, no --db-env, no DATABASE_URL line in the admin env "
            f"({_auth.ENV_PATH}), and no Vibhaga-DB/.env beside Vibhaga-Admin")
    print(f"{PROG}: DB URL from {src}", file=sys.stderr)
    return url


def run_block(pg: dict[str, str], batch_id: str, block: str, marker: str) -> list[str]:
    """One Q4 block through psql, read-only, SQL on stdin. Returns the non-empty stdout lines."""
    argv = ["psql", "-X", "-A", "-t", "-q", "-w", "-v", "ON_ERROR_STOP=1", "-v",
            f"batch_id={batch_id}", "-f", "-"]  # -w: never prompt for a password
    env = {**os.environ, **pg}
    try:
        proc = subprocess.run(argv, input=f"set default_transaction_read_only=on;\n{block}",
                              capture_output=True, text=True, env=env)
    except FileNotFoundError:
        die("psql is not on PATH")
    if proc.returncode != 0:
        err = proc.stderr.strip().splitlines()
        print(f"{PROG}: psql failed on {marker} (exit {proc.returncode})"
              + (f" — {err[-1]}" if err else ""), file=sys.stderr)
        raise SystemExit(1)
    return [l for l in proc.stdout.splitlines() if l.strip()]


# --------------------------------------------------------------------------- derived artefacts
def answers_of(node: dict, key: str) -> list[dict]:
    a = node.get(key)
    return a if isinstance(a, list) else []


def part_tree(parts: list[dict], qid: str) -> tuple[list[tuple[dict, str]], int]:
    """`parts` is q4b's FLAT list (parent_sub_question_id links it). Returns ((part, full id) in
    reading order — roots sorted by sort_order, then depth-first; the id is the label path
    `Q3.a`, `Q3.a.i`, …) and the orphan count. A part unreachable from the roots — a missing or
    cross-question parent, or a cycle — never vanishes: it lands under `Q<n>.ORPHAN<k>` with its
    own subtree hanging off it, in (sort_order, label) order."""
    children: dict = {}
    for p in parts:
        children.setdefault(p.get("parent_sub_question_id"), []).append(p)
    order = lambda s: (s.get("sort_order") or 0, s.get("label") or "")
    out: list[tuple[dict, str]] = []
    visited: set = set()

    def walk(parent_id, prefix):
        for p in sorted(children.get(parent_id, []), key=order):
            sid = p.get("sub_question_id")
            if sid in visited:  # cycle guard
                continue
            visited.add(sid)
            pid = f"{prefix}.{p.get('label')}"
            out.append((p, pid))
            walk(sid, pid)

    walk(None, qid)
    n_orphans = 0
    for p in sorted((p for p in parts if p.get("sub_question_id") not in visited), key=order):
        sid = p.get("sub_question_id")
        visited.add(sid)
        n_orphans += 1
        pid = f"{qid}.ORPHAN{n_orphans}"
        out.append((p, pid))
        walk(sid, pid)
    return out, n_orphans


def question_artefacts(q: dict) -> tuple[list[dict], list[str], int]:
    """(fields, figure lines, part count) for one q4b row. A figure line is
    `<visual-check id>\t<answer_id | sub_answer_id | ->` — the uuid lets the critic map an ans<k>
    position to a row even when q4b's created_at ordering disagrees with the staged order."""
    fields: list[dict] = []
    figs: list[str] = []
    qid = f"Q{q.get('question_number')}"
    # 0024: the explicit side columns travel beside the COALESCE compat keys — the critic reads
    # the English and the Sinhala independently (Translation parity row), so both are emitted.
    if q.get("question_text_english"):
        fields.append({"id": f"{qid}.stem_english", "field": "question_text_english",
                       "text": q["question_text_english"]})
    if q.get("stem_sinhala"):
        fields.append({"id": f"{qid}.stem_sinhala_side", "field": "question_text_sinhala",
                       "text": q["stem_sinhala"]})
    if q.get("question_text"):
        fields.append({"id": f"{qid}.stem", "field": "question_text", "text": q["question_text"]})
    if q.get("question_text_sinhala"):
        fields.append({"id": f"{qid}.stem_sinhala", "field": "question_text_sinhala",
                       "text": q["question_text_sinhala"]})
    def add_figures(node, fid, owner="-"):
        if node.get("diagram_dsl") is not None:
            figs.append(f"{fid}\t{owner}")
        if node.get("diagram_dsl_sinhala") is not None:
            figs.append(f"{fid}.si\t{owner}")

    add_figures(q, qid)
    answers = answers_of(q, "answers")
    for k, a in enumerate(answers, 1):
        base = qid if len(answers) == 1 else f"{qid}.ans{k}"
        if a.get("approach"):
            fields.append({"id": f"{base}.approach", "field": "approach", "text": a["approach"]})
        if a.get("approach_english"):
            fields.append({"id": f"{base}.approach_english", "field": "approach_english",
                           "text": a["approach_english"]})
        if a.get("approach_sinhala"):
            fields.append({"id": f"{base}.approach_sinhala", "field": "approach_sinhala",
                           "text": a["approach_sinhala"]})
        if a.get("final_answer_latex"):
            fields.append({"id": f"{base}.final", "field": "final_answer_latex",
                           "text": a["final_answer_latex"]})
        if a.get("final_answer_english"):
            fields.append({"id": f"{base}.final_english", "field": "final_answer_english",
                           "text": a["final_answer_english"]})
        if a.get("final_answer_sinhala"):
            fields.append({"id": f"{base}.final_sinhala", "field": "final_answer_sinhala",
                           "text": a["final_answer_sinhala"]})
        add_figures(a, f"{qid}.ans{k}", a.get("answer_id") or "-")
    parts, n_orphans = part_tree(q.get("parts") or [], qid)
    if n_orphans:
        print(f"{PROG}: WARNING {qid}: {n_orphans} orphan part(s)", file=sys.stderr)
    for p, pid in parts:
        if p.get("text"):
            fields.append({"id": f"{pid}.text", "field": "text", "text": p["text"]})
        if p.get("text_sinhala"):
            fields.append({"id": f"{pid}.text_sinhala", "field": "text_sinhala",
                           "text": p["text_sinhala"]})
        if p.get("text_english"):
            fields.append({"id": f"{pid}.text_english", "field": "text_english",
                           "text": p["text_english"]})
        if p.get("part_text_sinhala"):
            fields.append({"id": f"{pid}.part_text_sinhala", "field": "part_text_sinhala",
                           "text": p["part_text_sinhala"]})
        add_figures(p, pid)
        subs = answers_of(p, "sub_answers")
        for k, a in enumerate(subs, 1):
            base = pid if len(subs) == 1 else f"{pid}.ans{k}"
            if a.get("approach"):
                fields.append({"id": f"{base}.approach", "field": "approach", "text": a["approach"]})
            if a.get("approach_english"):
                fields.append({"id": f"{base}.approach_english", "field": "approach_english",
                               "text": a["approach_english"]})
            if a.get("approach_sinhala"):
                fields.append({"id": f"{base}.approach_sinhala", "field": "approach_sinhala",
                               "text": a["approach_sinhala"]})
            if a.get("final_answer_latex"):
                fields.append({"id": f"{base}.final", "field": "final_answer_latex",
                               "text": a["final_answer_latex"]})
            if a.get("final_answer_english"):
                fields.append({"id": f"{base}.final_english", "field": "final_answer_english",
                               "text": a["final_answer_english"]})
            if a.get("final_answer_sinhala"):
                fields.append({"id": f"{base}.final_sinhala", "field": "final_answer_sinhala",
                               "text": a["final_answer_sinhala"]})
            add_figures(a, f"{pid}.ans{k}", a.get("sub_answer_id") or "-")
    return fields, figs, len(parts)


# ---------------------------------------------------------------------------------- critic pack
def lesson_cards(session: dict, cards_dir: Path | None) -> list[tuple[dict, int, Path | None]]:
    """Q4a's session_lessons → [(lesson, NN, matching card file or None)] — NN = the lesson's
    sort_order ÷ 10 (G6's convention), matched against NN-*.yaml under the grade's
    scope-cards dir. cards_dir None (no corpus/grade resolved) maps every lesson to None."""
    out = []
    for l in session.get("session_lessons") or []:
        so = l.get("sort_order")
        nn = int(so) // 10 if isinstance(so, (int, float)) and not isinstance(so, bool) else None
        card = None
        if nn is not None and nn > 0 and cards_dir is not None and cards_dir.is_dir():
            hits = sorted(cards_dir.glob(f"{nn:02d}-*.yaml"))
            card = hits[0] if hits else None   # NN prefixes are unique per grade — one hit
        out.append((l, nn, card))
    return out


def write_brief(out_dir: Path, session: dict, corpus: Path | None) -> Path:
    """Write <out>/brief.txt — the session's own scope pack so the critic never opens an
    actor file: `scope-cards.py brief` per tagged lesson, or a 'no scope card' line. A card
    whose title_en disagrees with the DB lesson name gets a warn line (the NN mapping is
    only as good as the sort_order convention). Always written — an empty pack is a fact."""
    grade = session.get("grade")
    cards_dir = sc.grade_dir(corpus, grade) / "scope-cards" \
        if corpus is not None and isinstance(grade, int) else None
    lines: list[str] = []
    lessons = lesson_cards(session, cards_dir)
    if not lessons:
        lines.append("== no session_lessons in Q4a — nothing to brief")
    for lesson, nn, card in lessons:
        name = lesson.get("name") or lesson.get("lesson_id") or "?"
        if card is None:
            why = f"no NN-*.yaml under {cards_dir}" if cards_dir else \
                "no scope-cards dir — grade/corpus unresolved"
            lines.append(f"== lesson {nn:02d} ({name}) — no scope card found: {why}"
                         if nn else f"== lesson ? ({name}) — no scope card found: {why}")
            continue
        lines += sc.brief_card(card)
        try:
            doc = sc.import_yaml().safe_load(card.read_text(encoding="utf-8")) or {}
        except Exception:
            doc = {}
        title = doc.get("title_en")
        if name and title and title != name:
            lines.append(f"  warn: card title_en {title!r} ≠ lesson name {name!r} — "
                         f"check the NN mapping before trusting this brief")
    p = out_dir / "brief.txt"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


# -----------------------------------------------------------------------------------------------
HASHES_HEADER = "# critic-read hashes v1"   # the provenance stamp --previous insists on


def corpus_candidate(arg: str | None) -> Path:
    """The corpus path the resolution order lands on — `--corpus` → `VIBHAGA_CORPUS` →
    the sibling `<plugin>/../Vibhaga-Maths-Corpus` (BESIDE the plugin checkout — the
    W12-A6 bug used `HERE.parent`, one directory short, so a chunked critic run with no
    flag/env resolved to a path inside the plugin and every brief.txt read 'no scope
    cards found'). The path may not exist; the caller degrades to a reason line."""
    if arg:
        return Path(arg)
    if os.environ.get("VIBHAGA_CORPUS"):
        return Path(os.environ["VIBHAGA_CORPUS"])
    return HERE.parent.parent / "Vibhaga-Maths-Corpus"


def load_previous(spec: str, batch_id: str) -> dict[str, str]:
    """`--previous` — a report dir holding hashes.txt, or a critic-read `hashes --out` file.
    The file must open with `# critic-read hashes v1 sid=<uuid>` naming THIS batch: carrying by
    hash is fail-safe only when the file really is the previous round's own read — a forged or
    hand-written `Q<n> <sha>` file, or a different session's, is refused."""
    p = Path(spec)
    f = p / "hashes.txt" if p.is_dir() else p
    if not f.is_file():
        die(f"--previous {spec}: {'no hashes.txt in that directory' if p.is_dir() else 'not a file'}")
    lines = f.read_text(encoding="utf-8").splitlines()
    m = re.match(rf"^{re.escape(HASHES_HEADER)}\s+sid=(\S+)\s*$", lines[0].strip() if lines else "")
    if not m:
        die(f"--previous {f}: not a critic-read hashes file — the first line must be "
            f"`{HASHES_HEADER} sid=<uuid>`")
    if m.group(1) != batch_id:
        die(f"--previous {f}: sid {m.group(1)} ≠ this batch {batch_id}")
    out: dict[str, str] = {}
    for line in lines[1:]:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        mm = re.match(r"^(Q\d+)\s+([0-9a-f]{64})\s*$", s)
        if not mm:
            die(f"--previous {f}: bad line {line!r} — want `Q<n> <sha256>`")
        out[mm.group(1)] = mm.group(2)
    return out


def qnum(qid: str) -> int:
    return int(qid[1:]) if qid[1:].isdigit() else 10**9


def cmd_hashes(argv: list[str]) -> int:
    """`hashes <sid>` — the hashes.txt computation only: read Q4b, hash each line, print."""
    ap = argparse.ArgumentParser(
        prog="critic-read.py hashes",
        description="Print `Q<n> <sha256 of its Q4b line>` per question — exactly the hashes.txt "
                    "computation — so two critic rounds can be diffed without a report dir.")
    ap.add_argument("batch_id")
    ap.add_argument("--out", help="also write the lines to FILE")
    ap.add_argument("--db-env", help="a dotenv file to read DATABASE_URL from (wins over the env var)")
    ap.add_argument("--queries", default=str(QUERIES), help="queries.sql path (default: the plugin's)")
    a = ap.parse_args(argv)
    if not UUID_RE.match(a.batch_id):
        die(f"batch_id {a.batch_id!r} is not a uuid")
    block = slice_block(Path(a.queries).read_text(encoding="utf-8"), "Q4b")
    assert_single_select(block, "Q4b")
    pg = pg_env_from_url(resolve_db_url(a.db_env))
    lines = run_block(pg, a.batch_id, block, "q4b")
    if not lines:
        die(f"batch {a.batch_id} has no questions — q4b returned 0 rows", 1)
    out = []
    for i, line in enumerate(lines):
        try:
            q = json.loads(line)
        except json.JSONDecodeError as e:
            die(f"q4b line {i + 1} is not JSON: {e}", 1)
        out.append(f"Q{q.get('question_number')} {hashlib.sha256(line.encode('utf-8')).hexdigest()}")
    text = f"{HASHES_HEADER} sid={a.batch_id}\n" + "\n".join(out)
    print(text)                                 # a comment line — ignorable, but a redirected
    if a.out:                                   # stdout is then a valid --previous file
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text + "\n", encoding="utf-8")
    return 0


# -----------------------------------------------------------------------------------------------
def self_test() -> int:
    """Offline smoke (the check-suite entry): slice the three Q4 blocks out of the REAL queries.sql
    and assert each is a single read-only SELECT — plus one pg_env_from_url round-trip. No DB."""
    fails = 0
    try:
        sql_text = QUERIES.read_text(encoding="utf-8")
    except OSError as e:
        print(f"critic-read --self-test: FAIL (queries.sql unreadable: {e})")
        return 1
    checks = 0
    for marker in BLOCKS.values():
        try:
            stmt = assert_single_select(slice_block(sql_text, marker), marker)
            assert stmt.lstrip().upper().startswith("SELECT")
            checks += 1
        except (SystemExit, AssertionError):
            print(f"critic-read --self-test: FAIL ({marker} block)")
            fails += 1
    env = pg_env_from_url("postgres://u%40x:p%40ss@db.example.test:6543/fakedb?sslmode=prefer")
    if (env["PGUSER"], env["PGPASSWORD"], env["PGPORT"], env["PGDATABASE"], env["PGSSLMODE"]) \
            == ("u@x", "p@ss", "6543", "fakedb", "prefer"):
        checks += 1
    else:
        print("critic-read --self-test: FAIL (pg_env_from_url)")
        fails += 1
    print(f"critic-read --self-test: {'PASS' if not fails else f'{fails} FAIL'} — {checks} check(s)")
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["--self-test"]:
        return self_test()
    if argv[:1] == ["hashes"]:
        return cmd_hashes(argv[1:])
    ap = argparse.ArgumentParser(prog="critic-read.py",
                                 description="Read one playground batch for the qgen-critic: Q4a/b/c/e "
                                             "read-only via psql, plus fields/hashes/figures artefacts.")
    ap.add_argument("batch_id", help="the playground session id (a question_batches uuid)")
    ap.add_argument("--out", required=True, help="output directory for q4a.json, q4b/q4c.jsonl, …")
    ap.add_argument("--db-env", help="a dotenv file to read DATABASE_URL from (wins over DATABASE_URL in the environment)")
    ap.add_argument("--queries", default=str(QUERIES), help="queries.sql path (default: the plugin's)")
    ap.add_argument("--corpus", help="lesson corpus checkout for the brief.txt scope pack "
                                     "(default: VIBHAGA_CORPUS → the sibling checkout)")
    ap.add_argument("--previous", help="the previous round's report dir (its hashes.txt) or a "
                                       "`Q<n> <sha256>` file — fields.json/figures.txt then cover "
                                       "only changed-or-new questions, the rest land in carried.txt")
    a = ap.parse_args(argv)

    if not UUID_RE.match(a.batch_id):
        die(f"batch_id {a.batch_id!r} is not a uuid")

    sql_text = Path(a.queries).read_text(encoding="utf-8")
    blocks = {}
    for key, marker in BLOCKS.items():
        raw = slice_block(sql_text, marker)
        assert_single_select(raw, marker)
        blocks[key] = raw

    url = resolve_db_url(a.db_env)
    pg = pg_env_from_url(url)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    q4a_lines = run_block(pg, a.batch_id, blocks["q4a"], "q4a")
    if len(q4a_lines) != 1:
        die(f"session not found — q4a returned {len(q4a_lines)} row(s), expected 1", 1)
    try:
        session = json.loads(q4a_lines[0])
    except json.JSONDecodeError as e:
        die(f"q4a row is not JSON: {e}", 1)
    (out_dir / "q4a.json").write_text(json.dumps(session, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8")

    q4b_lines = run_block(pg, a.batch_id, blocks["q4b"], "q4b")
    if not q4b_lines:
        die(f"batch {a.batch_id} has no questions — q4b returned 0 rows", 1)
    (out_dir / "q4b.jsonl").write_text("\n".join(q4b_lines) + "\n", encoding="utf-8")
    questions = []
    for i, line in enumerate(q4b_lines):
        try:
            questions.append(json.loads(line))
        except json.JSONDecodeError as e:
            die(f"q4b line {i + 1} is not JSON: {e}", 1)

    q4c_lines = run_block(pg, a.batch_id, blocks["q4c"], "q4c")
    (out_dir / "q4c.jsonl").write_text(("\n".join(q4c_lines) + "\n") if q4c_lines else "",
                                     encoding="utf-8")

    # Q4d/Q4e (decision 0026): nearest neighbours by stored embedding — optional until Vibhaga-DB 0024 is applied
    q4e_lines: list[str] = []
    has_table = run_block(pg, a.batch_id, blocks["q4d"], "q4d") == ["t"]
    if has_table:
        q4e_lines = run_block(pg, a.batch_id, blocks["q4e"], "q4e")
        covered = {json.loads(l).get("for_question_number") for l in q4e_lines}
        missing = sorted(f"Q{q.get('question_number')}" for q in questions if q.get("question_number") not in covered)
        neighbours_note = (f"{len(q4e_lines)} neighbour row(s)" + (f" · no vector yet for {missing} — run "
                           f"`playground-publish.py embeddings-refresh --grade/--exam … --subject …`" if missing else ""))
    else:
        neighbours_note = "question_embeddings not in this DB yet (Vibhaga-DB 0024) — compare against Q4c only"
    (out_dir / "q4e.jsonl").write_text(("\n".join(q4e_lines) + "\n") if q4e_lines else "", encoding="utf-8")
    print(f"{PROG}: neighbours: {neighbours_note}")

    parts_total = 0
    hashes: list[str] = []
    per_q: list[tuple[str, list, list]] = []
    for q, line in zip(questions, q4b_lines):
        f, g, nparts = question_artefacts(q)
        qid = f"Q{q.get('question_number')}"
        per_q.append((qid, f, g))
        parts_total += nparts
        hashes.append(f"{qid} {hashlib.sha256(line.encode('utf-8')).hexdigest()}")

    fields: list[dict] = []
    figs: list[str] = []
    if a.previous:
        # --previous: fields/figures cover only changed-or-new questions; the unchanged are
        # carried by hash into carried.txt — the critic re-derives only what moved (§6).
        prev = load_previous(a.previous, a.batch_id)
        cur = dict(h.split(" ", 1) for h in hashes)
        changed = sorted((q for q in cur if prev.get(q) != cur[q]), key=qnum)
        carried = sorted((q for q in cur if prev.get(q) == cur[q]), key=qnum)
        gone = sorted((q for q in prev if q not in cur), key=qnum)
        changed_set = set(changed)
        for qid, f, g in per_q:
            if qid in changed_set:
                fields += f
                figs += g
        (out_dir / "carried.txt").write_text(
            ("\n".join(f"{q} {cur[q]}" for q in carried) + "\n") if carried else "",
            encoding="utf-8")
        print(f"changed: {changed} · carried: {carried}"
              + (f" · gone: {gone}" if gone else ""))
    else:
        for _qid, f, g in per_q:
            fields += f
            figs += g

    (out_dir / "fields.json").write_text(json.dumps(fields, ensure_ascii=False, indent=1) + "\n",
                                         encoding="utf-8")
    (out_dir / "hashes.txt").write_text(
        f"{HASHES_HEADER} sid={a.batch_id}\n" + "\n".join(hashes) + "\n", encoding="utf-8")
    (out_dir / "figures.txt").write_text(("\n".join(figs) + "\n") if figs else "", encoding="utf-8")

    # the critic pack — brief.txt is a derived artefact of THIS tool's read, not an actor file
    corpus = corpus_candidate(a.corpus)
    brief = write_brief(out_dir, session, corpus if corpus.is_dir() else None)
    print(f"{PROG}: corpus {corpus}" if corpus.is_dir()
          else f"{PROG}: corpus unresolved ({corpus})", file=sys.stderr)
    print(f"  brief: {brief}")

    print(f"{PROG}: {len(questions)} question(s) · {parts_total} part(s) · {len(figs)} figure(s) · "
          f"{len(q4c_lines)} other row(s) on the same lessons → {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
