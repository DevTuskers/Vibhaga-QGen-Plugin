#!/usr/bin/env python3
"""run-gates.py — the two mechanical chains of generate §2 as ONE command each (W9 item E).

    run-gates.py build <run> --medium M [--vc-out DIR] [--card KEY=NN …] (--grade N | --exam ol|al)
                       [--rubric easy|medium|medium-hard]
    run-gates.py ship  <run> --sid SID --scope K=V,… [--session-check]
                       [--vc-session-out DIR] [--accept-signatures N] [--expected N]

<run> is the generate §2 actor dir: `content.yaml`, `specs/figures.json`, `figures/`,
`staged.json`, `ids.json`, `ledger.json`.

This tool ONLY chains the existing tools as subprocesses with their own flags — nothing is
forked or re-implemented and no gate is lowered:

  build:  0. si-style.py content.yaml — warning-only, never blocks the build
          0a. check-si-terms.py content.yaml — blocking: every Sinhala maths term
             must match the corpus-cited dictionary terms/si-maths-terms.yaml
          0b. unit-notation.py content.yaml — blocking Sinhala unit-notation check
          0c. stem_quality.py — blocking batch diversity, advisory description length
          1. vdd_templates.py build specs/figures.json → figures/ (skipped when the file is
             absent or [] — every figure is then hand-drawn)
          2. per figure id — ids from specs/figures.json ∪ the basenames of every file in
             content.yaml's `figures:` map, so HAND-DRAWN figures are gated exactly like
             template-built ones: audit-claim-set.py <id>-claims.txt · vdd-check.mjs <id>.json
             --claims … --medium M (a figure file or claim set missing fails the stage)
          3. build-staged.py content.yaml --out staged.json --ids-out ids.json
          3a. check-content.py — blocking bilingual parity, difficulty and spatial preview checks
          4. check-answers.py <run> — every leaf's `check:` expression must evaluate True
          5. markdown-gate.mjs --fields <run>/fields.json — the fields list is the same set
             run-gate.sh's fields_py produces; any BLOCKED field fails the stage
          6. check-layout.py --fields <run>/fields.json — layout and approach openings;
             FAIL stops the build; WARN is logged
          7. visual-check.mjs staged.json --claims-dir figures --out DIR (default ../vc)
          8. precritic-lint.py (runs for figures or when --card, --rubric or an existing*.json file is
             present — every <run>/existing*.json is auto-passed as --existing)
  ship:   1. validate · 2. doc put --ledger · 3. doc get → compare questions against
             staged.json by question_id key-by-key (server-added `published`/`published_at`
             and the renormalised `sort_order` ignored; a server-only id is a WARN, not a fail)
          4. visual-check --session --staged staged.json --claims-dir figures
             (only with --session-check) ·
             5. publish --dry-run --accept-signatures N · 6. publish --accept-signatures N ·
             7. sql-proof.py q2 --staged staged.json --ids-file ids.json --expected (default: len(ids.json))

Each chain STOPS at the first failing stage, prints that stage's exit code plus its last
~15 output lines, and propagates the exit code (so a NOT-ok Q3 inside publish exits 5
here too). On success build prints one line per figure (`Q1 audit ok · vdd-check ok ·
vc PASS 375×131`) then `gates: ok — N figures, M questions, contact sheet <path>`; ship
quotes the key lines (validate summary, published k/n, read-back 1, t77, provenance, every
q3: line, the q2 line) then `ship: ok`. Every run that reaches stage 1 writes
<run>/gates.json — {stage: rc} (invalid or missing inputs exit 2).

Exit: 0 ok · the first failing stage's code otherwise · 2 usage/missing input.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from vdd_variation import repeated_figures
from stem_quality import DESCRIPTION_RANGES

PROG = "run-gates"
TAIL = 15

PUBLISH = TOOLS / "playground-publish.py"
SQLPROOF = TOOLS / "sql-proof.py"

_pl = importlib.util.spec_from_file_location("precritic_lint", TOOLS / "precritic-lint.py")
pl = importlib.util.module_from_spec(_pl)            # figure_specs — the shared specs normaliser
_pl.loader.exec_module(pl)


def die(msg: str) -> "None":
    print(f"{PROG}: {msg}", file=sys.stderr)
    sys.exit(2)


def run_cmd(argv: list[str]) -> tuple[int, str]:
    """The default subprocess runner — (exit code, combined stdout+stderr). Injected in tests."""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True)
    except FileNotFoundError:
        return 127, f"{argv[0]} not found"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def fail(gates: dict, run: Path, stage: str, rc: int, out: str,
         shown: tuple[str, ...] = ()) -> int:
    gates[stage] = rc
    write_gates(run, gates)
    print(f"stage {stage}: exit {rc} — stopping")
    skip = set(shown)                               # lines quote() already echoed are not reprinted
    for line in out.strip().splitlines()[-TAIL:]:
        if line.strip() not in skip:
            print(f"  {line}")
    return rc


def write_gates(run: Path, gates: dict) -> None:
    (run / "gates.json").write_text(json.dumps(gates, indent=1, sort_keys=True) + "\n",
                                    encoding="utf-8")


def quote(out: str, *patterns: str, log=print) -> tuple[str, ...]:
    """Echo the lines of `out` matching any pattern (the tool's own words, verbatim). Returns the
    echoed lines so a later fail() tail never re-prints what the stage already streamed."""
    shown = []
    for line in out.splitlines():
        if any(re.search(p, line) for p in patterns):
            log(f"  {line.strip()}")
            shown.append(line.strip())
    return tuple(shown)


def _load_content(path: Path) -> dict:
    """content.yaml / .yml / .json — same file build-staged.py reads."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        return json.loads(text)
    return yaml.safe_load(text) or {}


def _fig_sort(fid: str):
    m = re.match(r"^([A-Za-z]*?)(\d+)", str(fid))
    return (m.group(1), int(m.group(2)), str(fid)) if m else (str(fid), 0, str(fid))


def figure_ids(run: Path, specs_path: Path, content: dict) -> tuple[list, list[tuple]]:
    """The two figure sources of a run dir, as (spec_ids, hand_figures).

    spec_ids: figure_ids from specs/figures.json (via precritic-lint's shared normaliser) —
    template-built, <run>/figures/<id>.json emitted by stage 1.
    hand_figures: [(fid, fig_path, claims_path)] from content.yaml's `figures:` map — fid is the
    basename minus .json (the staged id convention: `figures/Q5.json` → Q5, which is also the
    name vdd_templates.finish() uses for its claim set), claims beside the figure file.
    """
    spec_ids: list[str] = []
    if specs_path.is_file():
        specs = pl.figure_specs(json.loads(specs_path.read_text(encoding="utf-8")))
        spec_ids = [s.get("figure_id") for s in specs
                    if isinstance(s, dict) and s.get("figure_id")]
        if specs and not spec_ids:
            die("specs/figures.json is non-empty but yielded no figure ids — "
                "nothing would be audited or vdd-checked")
    hand = []
    for key, val in ((content.get("figures") or {}).items()):
        # build-staged accepts ONLY {key: path-string} — anything else is the same usage error
        # here as it is at stage 3, not a later surprise
        if not isinstance(val, str) or not val:
            die(f"content.yaml figures:{key}: must be a figure path string "
                f"(want 'figures/<id>.json')")
        fpath = run / val
        fid = Path(val).stem
        hand.append((fid, fpath, fpath.with_name(f"{fid}-claims.txt")))
    return spec_ids, hand


def staged_fields(staged: dict) -> list[dict]:
    """[{id, field, text}] over a staged doc — the same field set run-gate.sh's fields_py
    produces for the markdown gate: question_text(+_sinhala), every answer's
    approach/final_answer_latex (+approach_sinhala/+final_answer_latex_sinhala — 0024), the
    `answers[]` list AND the singular `sub_answer`, and per-part text(+text_sinhala), recursing
    sub_questions (sq/sa at depth 1, sq2/sa2 below)."""
    out: list[dict] = []

    def add(i, f, t):
        if isinstance(t, str) and t.strip():
            out.append({"id": i, "field": f, "text": t})

    def answers(node):
        yield from node.get("answers") or []
        sa = node.get("sub_answer")
        if isinstance(sa, dict):
            yield sa

    for q in staged.get("questions") or []:
        qn = f"Q{q.get('question_number')}"
        add(qn, "question_text", q.get("question_text"))
        add(qn, "question_text_sinhala", q.get("question_text_sinhala"))
        for a in answers(q):
            aid = a.get("answer_id") or a.get("sub_answer_id")
            add(qn, f"a:{aid}:approach", a.get("approach"))
            add(qn, f"a:{aid}:approach_sinhala", a.get("approach_sinhala"))
            add(qn, f"a:{aid}:final", a.get("final_answer_latex"))
            add(qn, f"a:{aid}:final_sinhala", a.get("final_answer_latex_sinhala"))

        def parts(lst, path, depth):
            sq, sa_ = ("sq", "sa") if depth == 1 else ("sq2", "sa2")
            for p in lst or []:
                pid = f"{path}/{p.get('label')}"
                add(pid, f"{sq}:{p.get('sub_question_id')}:text", p.get("text"))
                add(pid, f"{sq}:{p.get('sub_question_id')}:text_sinhala", p.get("text_sinhala"))
                for a in answers(p):
                    aid = a.get("sub_answer_id") or a.get("answer_id")
                    add(pid, f"{sa_}:{aid}:approach", a.get("approach"))
                    add(pid, f"{sa_}:{aid}:approach_sinhala", a.get("approach_sinhala"))
                    add(pid, f"{sa_}:{aid}:final", a.get("final_answer_latex"))
                    add(pid, f"{sa_}:{aid}:final_sinhala", a.get("final_answer_latex_sinhala"))
                parts(p.get("sub_questions"), pid, depth + 1)
        parts(q.get("sub_questions"), qn, 1)
    return out


# ----------------------------------------------------------------------------- build
def cmd_build(args, runner=run_cmd, log=print) -> int:
    run = Path(args.run)
    exam = getattr(args, "exam", None)
    grade_scope = args.grade in range(6, 12) and exam is None
    exam_scope = args.grade is None and exam in ("ol", "al")
    if not (grade_scope or exam_scope):
        die("build needs either --grade N (6–11) or --exam ol|al")
    if args.card and args.grade is None and not args.cards_dir:
        die("build with --exam and --card needs --cards-dir")
    if not run.is_dir():
        die(f"no run dir {run}")
    specs_path = run / "specs" / "figures.json"
    figs_dir = run / "figures"
    content = next((run / n for n in ("content.yaml", "content.yml", "content.json")
                    if (run / n).is_file()), None)
    staged, ids = run / "staged.json", run / "ids.json"
    if content is None:
        die(f"no content.yaml in {run}")
    content_doc = _load_content(content)
    bands = {q.get("difficulty", content_doc.get("difficulty"))
             for q in content_doc.get("questions") or [] if isinstance(q, dict)}
    rubric = args.rubric or ("by-band" if len(bands) > 1 else {
        "easy": "easy",
        "medium": "medium",
        "hard": "medium-hard",
    }.get(content_doc.get("difficulty")))
    spec_ids, hand = figure_ids(run, specs_path, content_doc)
    # the audit/vdd-check set = specs ∪ content.yaml figures (hand-drawn figures are gated
    # exactly like template-built ones), each id once, sorted for a stable report
    fig_ids = sorted(set(spec_ids) | {fid for fid, _, _ in hand}, key=_fig_sort)
    if not fig_ids:
        log("figures: none — templates, audit, vdd-check and visual-check skipped "
            "(a figureless run is the Quick run's default)")
    rc, style_out = runner([sys.executable, str(TOOLS / "si-style.py"), str(run)])
    gates: dict = {"si-style": 0}
    if style_out.strip():
        log(style_out.rstrip())
    if rc:
        log(f"si-style: non-blocking stage exited {rc}")
    terms_argv = [sys.executable, str(TOOLS / "check-si-terms.py"), str(content)]
    if args.grade is not None:
        terms_argv += ["--grade", str(args.grade)]
    rc, terms_out = runner(terms_argv)
    gates["si-terms"] = rc
    if terms_out.strip():
        log(terms_out.rstrip())
    if rc:
        return fail(gates, run, "si-terms", rc, terms_out)
    rc, unit_out = runner([sys.executable, str(TOOLS / "unit-notation.py"), str(content)])
    gates["unit-notation"] = rc
    if unit_out.strip():
        log(unit_out.rstrip())
    if rc:
        return fail(gates, run, "unit-notation", rc, unit_out)
    rc, out = runner([sys.executable, str(TOOLS / "stem_quality.py"), str(content),
                      "--question-description-length", getattr(args, "question_description_length", "small")])
    gates["stem-quality"] = rc
    if rc:
        shown = quote(out, r"FAIL|WARN|stem-quality:", log=log)
        return fail(gates, run, "stem-quality", rc, out, shown)
    if out.strip():
        log(out.rstrip())
    hand_by_id = {fid: (fig, claims) for fid, fig, claims in hand}
    per_fig: dict[str, dict] = {f: {} for f in fig_ids}

    # 1. template build — only when there are specs (an all-hand-drawn run has none)
    if specs_path.is_file() and spec_ids:
        rc, out = runner([sys.executable, str(TOOLS / "vdd_templates.py"), "build",
                          str(specs_path), "--out", str(figs_dir)])
        gates["templates"] = rc
        if rc:
            return fail(gates, run, "templates", rc, out)
    else:
        gates["templates"] = 0
        log("templates: skipped — no specs/figures.json (or it is empty); "
            "every figure is hand-drawn")

    # 2. per-figure audit + vdd-check — template-built AND hand-drawn alike; a figure file or
    #    its claim set missing fails the stage (hand figures get theirs from
    #    vdd_templates.finish(), which writes <id>-claims.txt beside the .json)
    #    First: the FILE stem must equal the staged id everywhere content.yaml uses it —
    #    visual-check (modes 1 and --session) resolves `<id>-claims.txt` by the staged id
    #    (`figures/pic.json` used as Q5's figure audits fine but assesses claims-less).
    uses = pl.staged_figure_uses(content_doc)
    uses_by_stem: dict[str, list[str]] = {}
    for key, val in (content_doc.get("figures") or {}).items():
        stem = Path(val).stem
        used_at = uses.get(key) or []
        uses_by_stem.setdefault(stem, []).extend(used_at)
        if used_at and stem not in used_at:
            return fail(gates, run, f"audit:{stem}", 1,
                        f"figure {key} file {stem}.json is used at {', '.join(used_at)} — "
                        f"name it {used_at[0]}.json so visual-check finds its claim set")
    for fid in fig_ids:
        fig, claims = hand_by_id.get(fid, (figs_dir / f"{fid}.json",
                                           figs_dir / f"{fid}-claims.txt"))
        missing = [str(p) for p in (fig, claims) if not p.is_file()]
        if missing:
            gates[f"audit:{fid}"] = 1
            return fail(gates, run, f"audit:{fid}", 1,
                        f"{fid}: missing {', '.join(missing)} — every figure needs its .json "
                        f"and <id>-claims.txt before the gates run")
        rc, out = runner([sys.executable, str(TOOLS / "audit-claim-set.py"), str(claims)])
        gates[f"audit:{fid}"] = rc
        per_fig[fid]["audit"] = rc
        if rc:
            return fail(gates, run, f"audit:{fid}", rc, out)
        sites = uses_by_stem.get(fid, [])
        variant_args = ["--variant", "sinhala"] if sites and all(s.endswith(".si") for s in sites) else []
        rc, out = runner([str(NODE_BIN), str(TOOLS / "vdd-check.mjs"), str(fig),
                          "--claims", str(claims), "--medium", args.medium, *variant_args])
        gates[f"vdd-check:{fid}"] = rc
        per_fig[fid]["vdd"] = rc
        if rc:
            return fail(gates, run, f"vdd-check:{fid}", rc, out)

    if uses:
        english = {}
        sinhala = {}
        for key, question_figures in uses.items():
            path = (run / content_doc["figures"][key] if key in (content_doc.get("figures") or {})
                    else figs_dir / f"{key}.json")
            if not path.is_file():
                continue  # build-staged diagnoses unresolved figure keys
            document = json.loads(path.read_text(encoding="utf-8"))
            for qid in question_figures:
                if ".ans" not in qid:
                    (sinhala if qid.endswith(".si") else english)[qid] = document
        localized = {qid.removesuffix(".si") for qid in sinhala}
        sinhala_fallback = [(qid, doc) for qid, doc in english.items() if qid not in localized]
        repeats = list(dict.fromkeys(
            repeated_figures(list(english.items()))
            + repeated_figures([*sinhala_fallback, *sinhala.items()])))
        gates["figure-variation"] = int(bool(repeats))
        if repeats:
            return fail(gates, run, "figure-variation", 1,
                        "\n".join(f"{first} and {second}: same or near-identical drawn geometry; "
                                  "vary a visible part of the task without changing its mechanic"
                                  for first, second in repeats))

    # 3. staged doc + ids
    rc, out = runner([sys.executable, str(TOOLS / "build-staged.py"), str(content),
                      "--out", str(staged), "--ids-out", str(ids)])
    gates["build-staged"] = rc
    if rc:
        return fail(gates, run, "build-staged", rc, out)
    quote(out, r"WARN")                        # student text opening '<digits>. ' etc. — non-fatal

    argv = [sys.executable, str(TOOLS / "check-content.py"), str(content)]
    if grade_scope:
        argv += ["--grade", str(args.grade)]
    rc, out = runner(argv)
    gates["check-content"] = rc
    if rc:
        shown = quote(out, r"FAIL|check-content:", log=log)
        return fail(gates, run, "check-content", rc, out, shown)
    if out.strip():
        log(out.rstrip())

    # 4. answers as code — every leaf's `check:` expression must evaluate True (a False or an
    #    eval error stops the chain; missing checks and uncovered final numbers are WARNs)
    rc, out = runner([sys.executable, str(TOOLS / "check-answers.py"), str(run)])
    gates["check-answers"] = rc
    if rc:
        shown = quote(out, r"FAIL|check-answers:", log=log)
        return fail(gates, run, "check-answers", rc, out, shown)
    m = re.search(r"check-answers: .*", out)
    if m:
        log(f"  {m.group(0)}")

    # 5. markdown gate over every text field of the staged doc — the fields list is written
    #    to <run>/fields.json so the same gate can be re-run standalone
    fields = staged_fields(json.loads(staged.read_text(encoding="utf-8")))
    fields_path = run / "fields.json"
    fields_path.write_text(json.dumps(fields, ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
    rc, out = runner([str(NODE_BIN), str(TOOLS / "markdown-gate.mjs"),
                      "--fields", str(fields_path)])
    gates["markdown-gate"] = rc
    if rc:
        shown = quote(out, r"\[block\]|BLOCKED", log=log)
        return fail(gates, run, "markdown-gate", rc, out, shown)
    m = re.search(r"\d+ fields · \d+ BLOCKED", out)
    log(f"  markdown-gate: {m.group(0) if m else f'{len(fields)} fields · 0 BLOCKED'}")

    # 6. mechanical student-text layout gate — unconditional and over the markdown gate's fields
    rc, out = runner([sys.executable, str(TOOLS / "check-layout.py"),
                      "--fields", str(fields_path)])
    gates["layout"] = rc
    if rc:
        shown = quote(out, r"FAIL", log=log)
        return fail(gates, run, "layout", rc, out, shown)
    quote(out, r"WARN", log=log)
    m = re.search(r"check-layout: .*", out)
    if m:
        log(f"  {m.group(0)}")

    # 7. visual-check mode 1 — only when there is a figure to measure
    vc_out = Path(args.vc_out) if args.vc_out else run.parent / "vc"
    vc_out_text = ""
    if fig_ids:
        rc, vc_out_text = runner([str(NODE_BIN), str(TOOLS / "visual-check.mjs"), str(staged),
                                  "--claims-dir", str(figs_dir), "--out", str(vc_out)])
        gates["visual-check"] = rc
        if rc:
            return fail(gates, run, "visual-check", rc, vc_out_text)

    # 8. pre-critic lint includes emitted question figures without card inputs.
    existing = sorted(run.glob("existing*.json"))
    if fig_ids or args.card or rubric or existing:
        argv = [sys.executable, str(TOOLS / "precritic-lint.py"), str(run)]
        for c in args.card:
            argv += ["--card", c]
        if args.card and args.grade is not None:
            argv += ["--grade", str(args.grade)]
        if args.cards_dir:
            argv += ["--cards-dir", args.cards_dir]
        if rubric:
            argv += ["--rubric", rubric]
        if existing:
            argv += ["--existing", *[str(p) for p in existing]]
        rc, out = runner(argv)
        gates["precritic-lint"] = rc
        shown = quote(out, r"FAIL|WARN", log=log)
        if rc:
            return fail(gates, run, "precritic-lint", rc, out, shown)
    else:
        log("precritic-lint: skipped — no --card/--rubric/existing*.json")

    for fid in fig_ids:
        m = re.search(rf"^{re.escape(fid)}\s+(PASS|FAIL)\s.*?\b(\d+×\d+)\b",
                      vc_out_text, re.M)
        vc = f"{m.group(1)} {m.group(2)}" if m else "—"
        log(f"{fid} audit ok · vdd-check ok · vc {vc}")
    n_q = len(json.loads(staged.read_text(encoding="utf-8")).get("questions", []))
    if fig_ids:
        m = re.search(r"contact: (\S+) (\d+×\d+)", vc_out_text)
        contact = m.group(1) if m else str(vc_out / "contact-light-375.png")
        log(f"gates: ok — {len(fig_ids)} figures, {n_q} questions, contact sheet {contact}")
    else:
        log(f"gates: ok — 0 figures, {n_q} questions")
    write_gates(run, gates)
    return 0


# ----------------------------------------------------------------------------- ship
def doc_diff(staged_path: Path, server_path: Path) -> tuple[list[str], list[str]]:
    """staged questions vs server questions matched by `question_id`, key-by-key, ignoring the
    server-added `published`/`published_at` stamps. `doc put` merges into the server array (server
    order kept, sort_order renormalised), so position and sort_order are never the match key.
    Returns (diffs, extras): a staged id missing on the server or differing → a diff; a server-only
    id (`kept_unlisted`) is an extra — the caller prints it as a WARN, it is not a failure."""
    strip = {"published", "published_at", "sort_order"}
    want = json.loads(staged_path.read_text(encoding="utf-8")).get("questions")
    got = json.loads(server_path.read_text(encoding="utf-8")).get("questions")
    if not isinstance(want, list) or not isinstance(got, list):
        return ["<doc shape: questions is not a list>"], []
    diffs: list[str] = []
    got_by_id: dict = {}
    for i, g in enumerate(got):
        if not isinstance(g, dict) or not g.get("question_id"):
            diffs.append(f"server question[{i}]: not a question object with a question_id")
            continue
        got_by_id[g["question_id"]] = g
    want_ids: set = set()
    for i, w in enumerate(want):
        if not isinstance(w, dict) or not w.get("question_id"):
            diffs.append(f"staged question[{i}]: not a question object with a question_id")
            continue
        wid, qn = w["question_id"], w.get("question_number", "?")
        want_ids.add(wid)
        g = got_by_id.get(wid)
        if g is None:
            diffs.append(f"Q{qn} ({wid}): missing on the server")
            continue
        w2 = {k: v for k, v in w.items() if k not in strip}
        g2 = {k: v for k, v in g.items() if k not in strip}
        if w2 != g2:
            keys = sorted({k for k in set(w2) | set(g2) if w2.get(k) != g2.get(k)})
            diffs.append(f"Q{qn}: {keys}")
    extras = [f"Q{g.get('question_number', '?')} ({g['question_id']})"
              for g in got
              if isinstance(g, dict) and g.get("question_id") and g["question_id"] not in want_ids]
    return diffs, extras


def cmd_ship(args, runner=run_cmd, log=print) -> int:
    run = Path(args.run)
    if not run.is_dir():
        die(f"no run dir {run}")
    staged, ids, ledger = run / "staged.json", run / "ids.json", run / "ledger.json"
    for p, what in ((staged, "staged.json"), (ids, "ids.json"), (ledger, "ledger.json")):
        if not p.is_file():
            die(f"no {what} in {run}")
    expected = args.expected
    if expected is None:
        try:
            expected = len(json.loads(ids.read_text(encoding="utf-8")))
        except (ValueError, TypeError):
            die(f"{ids} is not a JSON list")
    gates: dict = {}
    sid = args.sid

    # 1. validate — warnings are quoted, errors stop
    rc, out = runner([sys.executable, str(PUBLISH), "validate", sid, "--staged", str(staged)])
    gates["validate"] = rc
    shown = quote(out, r"^\s*(validate:|.*warn|.*error)", log=log)
    if rc:
        return fail(gates, run, "validate", rc, out, shown)

    # 2. doc put
    rc, out = runner([sys.executable, str(PUBLISH), "doc", "put", sid,
                      "--staged", str(staged), "--ledger", str(ledger)])
    gates["doc-put"] = rc
    shown = quote(out, r"doc put:", log=log)
    if rc:
        return fail(gates, run, "doc-put", rc, out, shown)

    # 3. doc get → compare against staged
    server_path = run / "server.json"
    rc, out = runner([sys.executable, str(PUBLISH), "doc", "get", sid, "--out", str(server_path)])
    gates["doc-get"] = rc
    shown = quote(out, r"doc get:", log=log)
    if rc:
        return fail(gates, run, "doc-get", rc, out, shown)
    diffs, extras = doc_diff(staged, server_path)
    for e in extras:
        log(f"  WARN server holds {e} not in staged.json (kept_unlisted) — not a failure")
    gates["doc-diff"] = 0 if not diffs else 1
    if diffs:
        return fail(gates, run, "doc-diff", 1,
                    "server doc differs from staged.json (matched by question_id, ignoring "
                    "published/published_at/sort_order):\n" + "\n".join(diffs))

    # 4. optional --session visual check — the local staged.json IS the server doc (doc get
    #    just proved it), and the run's claim sets go with it so `allow:`/departures apply
    #    exactly as in mode 1. Only when <run>/figures exists — a figure-less run has no
    #    claim sets, and an absent dir makes visual-check die (the pre-change argv was bare).
    if args.session_check:
        vc_out = args.vc_session_out or str(run.parent / "vc-session")
        vc_cmd = [str(NODE_BIN), str(TOOLS / "visual-check.mjs"), "--session", sid]
        if (run / "figures").is_dir():
            vc_cmd += ["--staged", str(staged), "--claims-dir", str(run / "figures")]
        rc, out = runner([*vc_cmd, "--out", vc_out])
        gates["visual-check-session"] = rc
        # the per-question verdict lines ARE the stage summary (W12 A7 — they used to
        # be filtered out, so a session check printed nothing but the revocation line)
        shown = quote(out, r"CLIPPED|revocation:|q3:|^Q\d+ +\S+ +(light|dark)\b|"
                           r"screenshot\(s\).*report:", log=log)
        if rc:
            return fail(gates, run, "visual-check-session", rc, out, shown)
    else:
        log("visual-check --session: skipped — no --session-check")

    # 5–6. publish dry-run, then the real publish
    base = [sys.executable, str(PUBLISH), "publish", sid, "--staged", str(staged),
            "--scope", args.scope, "--ids-file", str(ids), "--ledger", str(ledger),
            "--accept-signatures", str(args.accept_signatures)]
    rc, out = runner(base + ["--dry-run"])
    gates["publish-dry-run"] = rc
    shown = quote(out, r"dry-run:", log=log)
    if rc:
        return fail(gates, run, "publish-dry-run", rc, out, shown)
    rc, out = runner(base)
    gates["publish"] = rc
    shown = quote(out, r"published \d|read-back 1:|t77:|provenance:|q3:|logout", log=log)
    if rc:
        return fail(gates, run, "publish", rc, out, shown)

    # 7. the Q2 proof
    rc, out = runner([sys.executable, str(SQLPROOF), "q2", sid,
                      "--expected", str(expected), "--staged", str(staged), "--ids-file", str(ids)])
    gates["q2"] = rc
    shown = quote(out, r"^q2[bc]?:", log=log)
    if rc:
        return fail(gates, run, "q2", rc, out, shown)

    log("ship: ok")
    write_gates(run, gates)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="run-gates.py",
                                 description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="the offline chain: templates → audit+vdd-check → "
                       "build-staged → markdown-gate → layout → visual-check → precritic-lint")
    b.add_argument("run")
    b.add_argument("--medium", required=True, choices=["sinhala", "english", "tamil"])
    b.add_argument("--vc-out", help="visual-check output dir (default: <run>/../vc)")
    b.add_argument("--card", action="append", default=[], help="KEY=NN for precritic-lint")
    scope = b.add_mutually_exclusive_group(required=True)
    scope.add_argument("--grade", type=int, choices=range(6, 12), help="grade for scope checks")
    scope.add_argument("--exam", choices=("ol", "al"), help="exam pool")
    b.add_argument("--question-description-length", type=str.lower, choices=DESCRIPTION_RANGES, default="small",
                   help="stem prose profile, independent of maths difficulty (default: small)")
    b.add_argument("--cards-dir", help="passed through to precritic-lint")
    b.add_argument("--rubric", choices=["easy", "medium", "medium-hard", "by-band"], default=None,
                   help="override the rubric inferred from content.yaml difficulty")
    s = sub.add_parser("ship", help="the live chain: validate → doc put → doc get diff → "
                       "[--session check] → publish dry-run → publish → q2")
    s.add_argument("run")
    s.add_argument("--sid", required=True)
    s.add_argument("--scope", required=True)
    s.add_argument("--session-check", action="store_true")
    s.add_argument("--vc-session-out")
    s.add_argument("--accept-signatures", type=int, default=0)
    s.add_argument("--expected", type=int, default=None)
    args = ap.parse_args(argv)
    if args.cmd == "build":
        return cmd_build(args)
    return cmd_ship(args)


NODE_BIN = "node"

if __name__ == "__main__":
    sys.exit(main())
