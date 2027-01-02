#!/usr/bin/env python3
"""question-kit.py — draw any number of questions from an approved lesson kit. No model call.

A kit is one private Python file per lesson (Vibhaga-Docs/question-generation/kits/…/kit.py, never in
this public repo). It lists small SKILLS; each skill has a number space, a fingerprint, a brute-force
`truth` and two or more SCENES (complete bilingual wordings). See skills/question-kit/SKILL.md.

    question-kit.py count  KIT                      how many different questions, per skill
    question-kit.py audit  KIT [--per-scene 150]    every scene against `truth`, EN/SI numbers, layout
    question-kit.py sample KIT --out samples.md     three questions per scene, for the human review
    question-kit.py draw   KIT --n 50 --seed 1 --run DIR   write DIR/content.yaml + figures + drawn.json
    question-kit.py commit KIT --run DIR --batch SID       add a published draw to the kit's ledger
    question-kit.py numbers KIT [--bank BANK.json] [--lesson L.md --near L.md …]
                                                    write live.json and textbook.json beside the kit

Fingerprint = a list of cores such as ["lcm", 12, 20]. The story is NOT in it, so the same numbers in a
new story are still a repeat. `draw` refuses a core found in ledger.json (drawn before) and any core twice
in one batch. Beside the kit, live.json (questions already in the bank) and textbook.json (exercise items)
hold the numbers of each item: a core is refused when ONE item contains all of its numbers.
Exit: 0 ok · 1 audit failure or not enough questions · 2 usage.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import random
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
BANDS = ("easy", "medium", "hard")
LEVELS = {"easy": {"R"}, "medium": {"R", "M"}, "hard": {"R", "M", "H"}}
MAX_PER_SKILL = 2                     # the same limit stem_quality.py enforces per `mechanic`
SI = re.compile(r"[\u0D80-\u0DFF]")
TEXT = ("text", "approach", "final")


class Kit:
    def __init__(self, *, grade, lesson_key, lesson_id, title):
        self.grade, self.lesson_key, self.lesson_id, self.title = grade, lesson_key, lesson_id, title
        self.skills = {}

    def skill(self, name, *, band, source, space, core, truth):
        """space: list of parameter tuples · core: params → list of cores · truth: params → list of
        answers, one per part, found by brute force and never by the scene's own formula."""
        if band not in BANDS or name in self.skills:
            raise ValueError(f"bad band or repeated skill {name!r}")
        self.skills[name] = dict(name=name, band=band, source=source, space=list(space),
                                 core=core, truth=truth, scenes=[])

    def scene(self, name, only=None):
        """Register a wording. `only(*params)` limits the numbers that suit this story."""
        def add(fn):
            self.skills[name]["scenes"].append((fn, only))
            return fn
        return add


def lay_out(text, most):
    """At most `most` sentences in a paragraph, as check-layout.py asks for a phone screen."""
    out = []
    for para in text.split("\n\n"):
        parts = [para] if "\n" in para else re.split(r"(?<=[.?!])\s+(?=\S)", para)
        out += [" ".join(parts[i:i + most]) for i in range(0, len(parts), most)]
    return "\n\n".join(out)


def leaf(text, text_si, approach, approach_si, final, final_si, *, level, check, ans):
    """One answerable part. `approach*` is a list of paragraphs. `ans` is compared with `truth`."""
    return dict(text=lay_out(text, 1), text_si=lay_out(text_si, 1), approach=lay_out("\n\n".join(approach), 1),
                approach_si=lay_out("\n\n".join(approach_si), 1), final=final, final_si=final_si,
                level=level, check=check, ans=ans)


def question(stem, stem_si, *leaves, figure=None):
    """`figure` is a function (figure_id, stem) → {"en": Built, "si": Built}."""
    return dict(stem=lay_out(stem, 2), stem_si=lay_out(stem_si, 2), leaves=list(leaves), figure=figure)


def load_kit(path: Path) -> Kit:
    spec = importlib.util.spec_from_file_location("lesson_kit", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("question_kit", sys.modules[__name__])
    spec.loader.exec_module(module)
    return module.kit


def freeze(core):
    return tuple(freeze(x) if isinstance(x, (list, tuple)) else x for x in core)


def flat(core):
    return {int(x) for c in core for x in (flat(c) if isinstance(c, tuple) else [c]) if not isinstance(x, str)}


class Used:
    """Cores that may not be drawn again."""
    def __init__(self, folder: Path):
        read = lambda f: json.loads((folder / f).read_text(encoding="utf-8")) if (folder / f).is_file() else []
        self.cores = {freeze(c) for row in read("ledger.json") for c in row["cores"]}
        self.items = [set(row["numbers"]) for f in ("live.json", "textbook.json") for row in read(f)]
        self.seen = {}

    def __contains__(self, core):
        if core not in self.seen:
            nums = flat(core)
            self.seen[core] = bool(nums) and any(nums <= item for item in self.items)
        return self.seen[core] or core in self.cores


def cores_of(skill, p):
    return [freeze(c) for c in skill["core"](*p)]


def usable(skill, used):
    return [p for p in skill["space"] if not any(c in used for c in cores_of(skill, p))
            and any(only is None or only(*p) for _, only in skill["scenes"])]


@lru_cache
def gate(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def numbers(text):
    return sorted(re.findall(r"\d+", text))


def problems(skill, p, q) -> list[str]:
    """Everything wrong with one rendered question."""
    out = []
    truth = skill["truth"](*p)
    if [x["ans"] for x in q["leaves"]] != truth:
        out.append(f"answers {[x['ans'] for x in q['leaves']]} but truth {truth}")
    if not {x["level"] for x in q["leaves"]} <= LEVELS[skill["band"]]:
        out.append("level outside the band")
    answers = gate("check-answers")
    for i, x in enumerate(q["leaves"]):
        if x["check"] and not answers.NONE_CHECK.fullmatch(x["check"]):
            try:
                if answers.evaluate_check(x["check"], skill["name"])[1] is not True:
                    out.append(f"{i}.check is not true: {x['check']}")
            except Exception as exc:  # a refused check must be reported, whatever the reason
                out.append(f"{i}.check refused: {exc}")
        out += [f"{i}.{field}: false working {link}" for field, status, link
                in answers.check_worked_math(x["approach"], x["approach_si"]) if status == "false"]
    texts = [("stem", q["stem"], q["stem_si"])] if q["stem"] else []
    for i, x in enumerate(q["leaves"]):
        texts += [(f"{i}.{k}", x[k], x[k + "_si"]) for k in TEXT if x[k]]
    for where, en, si in texts:
        if numbers(en) != numbers(si):
            out.append(f"{where}: EN and SI numbers differ {numbers(en)} {numbers(si)}")
        if SI.search(en):
            out.append(f"{where}: Sinhala in the English text")
        if any(SI.search(s) for s in re.findall(r"\$[^$]*\$", si)):
            out.append(f"{where}: Sinhala inside maths")
        if re.search(r"[\x00-\x09\x0b-\x1f]", en + si):
            out.append(f"{where}: control character (a lost backslash, as in \\times?)")
        if en.count("$") % 2 or si.count("$") % 2:
            out.append(f"{where}: unpaired $")
    fields = [{"id": where, "field": "question_text" if where == "stem" else f"sq:{where}".replace(".", ":"),
               "text": text} for where, en, si in texts for text in (en, si)]
    return out + [line for line in gate("check-layout").findings(fields)[0] if line.startswith("FAIL")]


def cmd_count(kit, path, _args):
    used = Used(path.parent)
    total, every = 0, set()
    print(f"{'skill':20}{'band':8}{'scenes':>7}{'questions':>11}  from the note")
    for s in kit.skills.values():
        found = {tuple(cores_of(s, p)) for p in usable(s, used)}
        n, every = len(found), every | found
        total += min(n, 1000)
        print(f"{s['name']:20}{s['band']:8}{len(s['scenes']):>7}{n:>11}  {s['source']}")
    print(f"{len(kit.skills)} skills · {sum(len(s['scenes']) for s in kit.skills.values())} scenes · "
          f"{len(every)} different fingerprints left ({total} with at most 1000 from one skill)")
    words = [s["name"] for s in kit.skills.values() if not any(flat(c) for p in s["space"][:20] for c in cores_of(s, p))]
    if words:
        print(f"Not checked against live.json or textbook.json, because the fingerprint holds no number of its own "
              f"(list what is already used in the kit): {', '.join(words)}")
    return 0


def cmd_audit(kit, _path, args):
    rng, bad, n = random.Random(args.seed), 0, 0
    shown, built = Counter(), Counter()
    for s in kit.skills.values():
        if len(s["scenes"]) < 2:
            print(f"FAIL {s['name']}: needs two scenes"); bad += 1
        for i, (fn, only) in enumerate(s["scenes"], 1):
            space = [p for p in s["space"] if only is None or only(*p)]
            if not space:
                print(f"FAIL {s['name']} scene {i}: no numbers fit"); bad += 1
            for p in rng.sample(space, min(args.per_scene, len(space))):
                n += 1
                q = fn(*p)
                found = problems(s, p, q)
                if q["figure"] and built[s["name"], i] < 25:
                    built[s["name"], i] += 1
                    try: q["figure"]("Q1", q["stem"])
                    except ValueError as exc: found.append(f"figure: {exc}")
                for msg in found:
                    bad += 1
                    shown[s['name'], i] += 1
                    if shown[s['name'], i] <= 2: print(f"FAIL {s['name']} scene {i} {p}: {msg}")
        truths = [s["truth"](*p) for p in rng.sample(s["space"], min(500, len(s["space"])))]
        for i in range(len(truths[0]) if truths else 0):
            value, times = Counter(str(t[i]) for t in truths).most_common(1)[0]
            if times > 0.62 * len(truths):
                print(f"WARN {s['name']} part {i + 1}: the answer is {value[:40]} in {100 * times // len(truths)}% "
                      "of the questions, so it can be guessed")
    print(f"audit: {n} questions built · {bad} problem(s)")
    return int(bool(bad))


def cmd_sample(kit, path, args):
    rng, used, out = random.Random(args.seed), Used(path.parent), [f"# {kit.title}: recipe samples", ""]
    for s in kit.skills.values():
        out += [f"## {s['name']} ({s['band']}) — {s['source']}", ""]
        for i, (fn, only) in enumerate(s["scenes"], 1):
            space = [p for p in usable(s, used) if only is None or only(*p)]
            for k, p in enumerate(rng.sample(space, min(args.each, len(space)))):
                q = fn(*p)
                out += [f"### Wording {i}, example {k + 1}", ""]
                for side in ("", "_si"):
                    out += [q["stem" + side], ""]
                    for j, x in enumerate(q["leaves"]):
                        out += [f"**({'abcd'[j]})** {x['text' + side]}" if x["text"] else "", "",
                                "> " + x["approach" + side].replace("\n", "\n> "), ">",
                                f"> **{x['final' + side]}**", ""]
    Path(args.out).write_text("\n".join(out), encoding="utf-8")
    print(f"sample: {args.out}")
    return 0


def trace(q, p):
    """(numbers asked, numbers answered, numbers it is built from), to see whether two questions help each other."""
    big = lambda t: {int(x) for x in re.findall(r"\d+", t.replace("\\,", "")) if len(x) < 16 and int(x) >= 10}
    return (big(" ".join([q["stem"], *(x["text"] or "" for x in q["leaves"])])),
            big(" ".join(x["final"] for x in q["leaves"])),
            {x for x in p if isinstance(x, int) and not isinstance(x, bool) and x > 1})


def clash(a, b):
    """How much of question a stands in question b: shared answers, an answer printed in the other, the same numbers."""
    return 2 * len(a[1] & b[1]) + len(a[1] & b[0]) + len(a[0] & b[1]) + 3 * (len(a[2] & b[2]) >= 2)


def choose(kit, taken, n, seed):
    """Every skill once before any skill twice, no core twice, never the same wording twice. Of 40 random number
    choices, the one that shares least with the questions already in the batch."""
    rng, picked, traces = random.Random(seed), [], []
    for _round in range(MAX_PER_SKILL):
        skills = list(kit.skills.values())
        rng.shuffle(skills)
        for s in skills:
            if len(picked) == n:
                return picked
            done = {i for t, i, _ in picked if t is s}
            options = [i for i in range(len(s["scenes"])) if i not in done]
            rng.shuffle(options)
            for i in options:
                only = s["scenes"][i][1]
                space = [p for p in usable(s, taken) if only is None or only(*p)]
                if space:
                    fn, found = s["scenes"][i][0], []
                    for p in rng.sample(space, min(40, len(space))):
                        mine = trace(fn(*p), p)
                        found.append((sum(clash(mine, t) for t in traces), len(found), p, mine))
                        if not found[-1][0]:
                            break
                    _, _, p, mine = min(found, key=lambda f: f[:2])
                    traces.append(mine)
                    taken.cores.update(cores_of(s, p))
                    picked.append((s, i, p))
                    break
    return picked


def order(picked):
    """Easy to hard, with the two questions of one skill kept apart."""
    out = []
    for band in BANDS:
        group = [x for x in picked if x[0]["band"] == band]
        first, seen, second = [], set(), []
        for x in group:
            (second if x[0]["name"] in seen else first).append(x)
            seen.add(x[0]["name"])
        if first and second and first[-1][0] is second[0][0]:
            second.append(second.pop(0))
        out += first + second
    return out


def cmd_draw(kit, path, args):
    picked = choose(kit, Used(path.parent), args.n, args.seed)
    if len(picked) < args.n:
        print(f"draw: only {len(picked)} of {args.n} possible "
              f"({MAX_PER_SKILL} per skill, {len(kit.skills)} skills)")
        return 1
    run = Path(args.run)
    (run / "figures").mkdir(parents=True, exist_ok=True)
    questions, figures, drawn = [], {}, []
    for n, (s, i, p) in enumerate(order(picked), 1):
        q = s["scenes"][i][0](*p)
        bad = problems(s, p, q)
        if bad:
            print(f"draw: {s['name']} {p}: {bad}")
            return 1
        row = {"n": n, "lessons": [kit.lesson_key], "stem": q["stem"], "stem_si": q["stem_si"],
               "difficulty": s["band"], "mechanic": s["name"]}
        keys = ("text", "text_si", "approach", "approach_si", "final", "final_si", "check", "level")
        if len(q["leaves"]) == 1:
            row.update({k: q["leaves"][0][k] for k in keys[2:]})
        else:
            row["parts"] = [{"label": "abcd"[j], **{k: x[k] for k in keys}}
                            for j, x in enumerate(q["leaves"])]
        if q["figure"]:
            for side, built in q["figure"](f"Q{n}", q["stem"]).items():
                fid = f"Q{n}" if side == "en" else f"Q{n}_si"
                built.write(run / "figures")
                figures[fid] = f"figures/{fid}.json"
                row["figure" if side == "en" else "figure_si"] = fid
        questions.append(row)
        drawn.append({"n": n, "skill": s["name"], "scene": i + 1, "params": list(p),
                      "cores": [list(c) for c in cores_of(s, p)]})
    content = {"id_seed": f"kit-g{kit.grade}-{kit.lesson_key.lower()}-{args.seed}", "difficulty": "medium",
               "batch_difficulties": [b for b in BANDS if any(q["difficulty"] == b for q in questions)],
               "lessons": {kit.lesson_key: kit.lesson_id}, "figures": figures, "questions": questions}
    (run / "content.yaml").write_text(yaml.safe_dump(content, allow_unicode=True, sort_keys=False, width=1000),
                                      encoding="utf-8")
    (run / "drawn.json").write_text(json.dumps(drawn, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"draw: {len(questions)} questions · {dict(Counter(q['difficulty'] for q in questions))} · "
          f"{len(figures)} figure files · {run}/content.yaml")
    return 0


def cmd_commit(kit, path, args):
    ledger = path.parent / "ledger.json"
    rows = json.loads(ledger.read_text(encoding="utf-8")) if ledger.is_file() else []
    if any(r.get("batch") == args.batch for r in rows):
        print("commit: this batch is already in the ledger")
        return 1
    drawn = json.loads((Path(args.run) / "drawn.json").read_text(encoding="utf-8"))
    clash = Used(path.parent).cores & {freeze(c) for d in drawn for c in d["cores"]}
    if clash:
        print(f"commit: already used: {sorted(map(str, clash))[:5]}")
        return 1
    rows += [{"batch": args.batch, **d} for d in drawn]
    ledger.write_text("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n", encoding="utf-8")
    print(f"commit: {len(drawn)} questions added, {len(rows)} in the ledger")
    return 0


def numbers_in(text):
    """Whole numbers in a text, in order, each once. 1\\,200 is 1200; a decimal is not a whole number."""
    text = re.sub(r"(?<=\d)(?:\\,|\{,\}|,)(?=\d{3}(?!\d))", "", text)
    return list(dict.fromkeys(int(x) for x in re.findall(r"(?<![\d.])\d+(?![\d]|\.\d)", text)))


def cmd_numbers(path, args):
    """--bank: a JSON list with one string per bank question (stem and parts). --lesson: every short line counts.
    --near: lessons on the same topic in other grades, where only the numbered exercise items count."""
    def save(name, rows):
        (path.parent / name).write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n", encoding="utf-8")
        print(f"numbers: {len(rows)} rows in {name}")
    if args.bank:
        found = [numbers_in(t) for t in json.loads(Path(args.bank).read_text(encoding="utf-8"))]
        save("live.json", [{"numbers": f} for f in found if f])
    rows = []
    for file, own in [(f, True) for f in args.lesson] + [(f, False) for f in args.near]:
        for i, line in enumerate(Path(file).read_text(encoding="utf-8").split("\n"), 1):
            exercise = re.match(r"\s*(-\s*)?\(", line)
            found = [] if re.match(r"\s*(!\[|\[!\[|<a id|\*\*Source)", line) else numbers_in(line)
            if found and (exercise or own) and len(found) <= (10 if exercise else 6):
                rows.append({"src": f"{Path(file).parts[-3]} {Path(file).stem[:2]} {i}", "numbers": found})
    if rows:
        save("textbook.json", rows)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("count", "audit", "sample", "draw", "commit", "numbers"):
        c = sub.add_parser(name)
        c.add_argument("kit", type=Path)
        c.add_argument("--seed", type=int, default=1)
        if name == "audit": c.add_argument("--per-scene", type=int, default=150)
        if name == "sample":
            c.add_argument("--out", required=True); c.add_argument("--each", type=int, default=3)
        if name in ("draw", "commit"): c.add_argument("--run", required=True)
        if name == "draw": c.add_argument("--n", type=int, required=True)
        if name == "commit": c.add_argument("--batch", required=True)
        if name == "numbers":
            c.add_argument("--bank"); c.add_argument("--lesson", nargs="*", default=[]); c.add_argument("--near", nargs="*", default=[])
    args = ap.parse_args(argv)
    if args.cmd == "numbers":
        return cmd_numbers(args.kit, args)
    return globals()[f"cmd_{args.cmd}"](load_kit(args.kit), args.kit, args)


if __name__ == "__main__":
    sys.exit(main())
