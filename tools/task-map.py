#!/usr/bin/env python3
"""Used-task map for a lesson: which skill × move squares existing questions already fill.

    python3 tools/task-map.py render --map task-map.yaml --sheet dedup-sheet.md --out task-map.md
    python3 tools/task-map.py check  --map task-map.yaml --plan plan-items.yaml

`render` refuses a map that skips a sheet item, then writes a grid of abstract labels the writer may
read. `check` validates each plan line's skill, move, steps and spark. Exit 0 ok, 1 findings, 2 bad input.
The map only steers planning: a free square is not proof of novelty and a used one is not a copy.
See skills/task-map/SKILL.md.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

MOVES = {
    "forward": "work it out",
    "reverse": "work backwards",
    "fix-mistake": "find and fix a mistake",
    "judge-claim": "is the claim true, and why",
    "compare": "compare two options",
    "missing-left": "missing or left over",
    "read-data": "read a table or figure",
    "make-example": "make your own example",
}
SPARKS = ("signal", "everyday", "puzzle", "mistake", "pure", "link")
NEARLY_FULL = 0.8
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LESSON = re.compile(r"^## L\d+ · (\S+)\s*$")
ITEM = re.compile(r"^- `([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|L\d+·(?:WE|EX|ACT)[^`]*)`")
EXTRA = "card:"  # a lesson task the sheet does not list, e.g. one in the card's summary
CHAIN_LIMIT = 160
SIGNAL_REF = re.compile(r"S[1-9]\d*")


def item_id(value) -> str:
    return re.sub("[\u200c\u200d]", "", str(value)).strip()


def is_card_item(value: str) -> bool:
    return "·" in value or value.startswith(EXTRA)


def sheet_items(text: str) -> dict[str, set[str]]:
    """Lesson key → item ids. dedup-sheet.py numbers repeated card headings, so a duplicate means a stale sheet."""
    lessons: dict[str, set[str]] = {}
    current = None
    for line in text.splitlines():
        if match := LESSON.match(line):
            current = lessons.setdefault(match[1], set())
        elif current is not None and (match := ITEM.match(line)):
            item = item_id(match[1])
            if item in current:
                raise ValueError(f"sheet lists {item} twice; rebuild it with tools/dedup-sheet.py")
            current.add(item)
    if not lessons:
        raise ValueError("no lesson sections found in the dedup sheet")
    return lessons


def load_map(path: Path) -> dict[str, dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("lessons"), list) or not data["lessons"]:
        raise ValueError("task map needs a nonempty `lessons` list")
    lessons = {}
    for lesson in data["lessons"]:
        if not isinstance(lesson, dict) or not lesson.get("key"):
            raise ValueError("every mapped lesson needs a key")
        key = str(lesson["key"])
        if key in lessons:
            raise ValueError(f"{key}: lesson mapped twice")
        skills = {}
        for skill in lesson.get("skills") or []:
            sid, name = (skill.get("id"), skill.get("name")) if isinstance(skill, dict) else (None, None)
            if not isinstance(sid, str) or not SLUG.fullmatch(sid) or not name or sid in skills:
                raise ValueError(f"{key}: each skill needs a unique slug id and a name")
            # Digits are the cheap sign that source numbers were copied into text the writer reads.
            if re.search(r"\d", str(name)):
                raise ValueError(f"{key}: skill name must be abstract, with no digits: {name}")
            skills[sid] = " ".join(str(name).split())
        if not skills:
            raise ValueError(f"{key}: no skills listed")

        def square(row, what):
            if not isinstance(row, dict) or row.get("skill") not in skills or row.get("move") not in MOVES:
                raise ValueError(f"{key}: {what} {row!r} needs a listed skill and a menu move")
            return row["skill"], row["move"]

        tasks = []
        for row in lesson.get("tasks") or []:
            cell = square(row, "task")
            if not row.get("item"):
                raise ValueError(f"{key}: task {row!r} names no item")
            tasks.append((item_id(row["item"]), cell))
        blocked = set()
        for row in lesson.get("not_possible") or []:
            cell = square(row, "not_possible")
            if not row.get("why"):
                raise ValueError(f"{key}: not_possible {cell} needs a reason")
            blocked.add(cell)
        if clash := blocked & {cell for _, cell in tasks}:
            raise ValueError(f"{key}: used squares marked not possible: {sorted(clash)}")
        chains = []
        for row in lesson.get("chains") or []:
            steps = " ".join(str(row.get("steps") or "").split()) if isinstance(row, dict) else ""
            if not steps or not row.get("item"):
                raise ValueError(f"{key}: chain {row!r} needs an item and its steps")
            if len(steps) > CHAIN_LIMIT or re.search(r"\d", steps):
                raise ValueError(f"{key}: chain steps must be abstract: no digits, at most {CHAIN_LIMIT} characters: {steps}")
            chains.append((item_id(row["item"]), steps))
        lessons[key] = {"skills": skills, "tasks": tasks, "blocked": blocked, "chains": chains}
    return lessons


def coverage_errors(lessons: dict[str, dict], sheet: dict[str, set[str]]) -> list[str]:
    errors = []
    if lessons.keys() != sheet.keys():
        errors.append(f"map lessons {sorted(lessons)} differ from sheet lessons {sorted(sheet)}")
    for key in lessons.keys() & sheet.keys():
        mapped = {item for item, _ in lessons[key]["tasks"]}
        chained = {item for item, _ in lessons[key]["chains"]}
        errors += [f"{key}: mapped item has no chain: {item}" for item in sorted(mapped - chained)]
        errors += [f"{key}: chain for an item with no task: {item}" for item in sorted(chained - mapped)]
        errors += [f"{key}: sheet item not mapped: {item}" for item in sorted(sheet[key] - mapped)]
        errors += [f"{key}: mapped item is not in the sheet: {item}" for item in sorted(mapped - sheet[key])
                   if not item.startswith(EXTRA)]
    return errors


def usage(lesson: dict) -> tuple[Counter, Counter]:
    """Distinct live rows and card items per square."""
    live, book = Counter(), Counter()
    for item, cell in set(lesson["tasks"]):
        (book if is_card_item(item) else live)[cell] += 1
    return live, book


def same_steps(value) -> str:
    """Steps as compared: case, spacing and arrow style do not make a chain different."""
    return " → ".join(" ".join(step.split()) for step in re.split(r"→|->", str(value).casefold().rstrip(". ")))


def fullness(lesson: dict) -> tuple[int, int]:
    used = {cell for _, cell in lesson["tasks"]}
    return len(used), len(lesson["skills"]) * len(MOVES) - len(lesson["blocked"])


def render(lessons: dict[str, dict]) -> str:
    out = ["# Task map", "",
           "`free` = no existing question found here · `live n` = existing questions · `book n` = lesson items · "
           "`—` = does not suit this skill", ""]
    for key, lesson in lessons.items():
        live, book = usage(lesson)
        used, possible = fullness(lesson)
        state = "nearly full" if used >= NEARLY_FULL * possible else "room left"
        out += [f"## {key} — {used} of {possible} squares used · {state}", "",
                "| Skill | " + " | ".join(f"{move}: {label}" for move, label in MOVES.items()) + " |",
                "|---" * (len(MOVES) + 1) + "|"]
        for sid, name in lesson["skills"].items():
            cells = []
            for move in MOVES:
                cell = (sid, move)
                counts = [f"{label} {n}" for label, n in (("live", live[cell]), ("book", book[cell])) if n]
                cells.append("—" if cell in lesson["blocked"] else " · ".join(counts) or "free")
            out.append(f"| `{sid}` {name.replace('|', '/')} | " + " | ".join(cells) + " |")
        out += ["", "**Steps already used. A repeat is a repeat, whatever its square, story or numbers (a one-step entry may still support a new main part):**", ""]
        out += [f"- {steps}" for steps in sorted({steps for _, steps in lesson["chains"]})]
        out.append("")
    return "\n".join(out)


def check_plan(lessons: dict[str, dict], plan) -> tuple[list[str], list[str]]:
    if not isinstance(plan, list) or not plan or not all(isinstance(i, dict) and i.get("key") for i in plan):
        raise ValueError("plan must be a nonempty list of keyed items")
    fails, warns, seen, sparks = [], [], {}, Counter()
    used_steps = {same_steps(steps): key for key, lesson in lessons.items() for _, steps in lesson["chains"]}
    for item in plan:
        name, skill, move, spark = item["key"], item.get("skill"), item.get("move"), item.get("spark")
        tags = item.get("lessons") or list(lessons)
        if not isinstance(tags, list) or any(tag not in lessons for tag in tags):
            fails.append(f"{name}: lessons {tags!r} are not all mapped")
            continue
        homes = [key for key in tags if skill in lessons[key]["skills"]]
        if not homes:
            fails.append(f"{name}: skill {skill!r} is not in the map for {', '.join(tags)}")
        if move not in MOVES:
            fails.append(f"{name}: move {move!r} is not one of {', '.join(MOVES)}")
        if not str(item.get("steps") or "").strip():
            fails.append(f"{name}: write its `steps` and compare them with the map's used steps")
        elif home := used_steps.get(same_steps(item["steps"])):
            warns.append(f"{name}: these steps are already used in {home}; change the task")
        if spark not in SPARKS:
            fails.append(f"{name}: spark {spark!r} is not one of {', '.join(SPARKS)}")
        else:
            sparks[spark] += 1
            signal = item.get("signal")
            if spark == "signal" and not SIGNAL_REF.fullmatch(str(signal or "")):
                fails.append(f"{name}: spark signal needs `signal: S<k>`")
            if spark != "signal" and signal:
                fails.append(f"{name}: spark {spark} must not cite a signal ({signal})")
            if spark == "link" and not item.get("link"):
                fails.append(f"{name}: spark link needs `link:` naming the earlier lesson")
        if not homes or move not in MOVES:
            continue
        for key in homes:
            cell = (skill, move)
            live, book = usage(lessons[key])
            if cell in lessons[key]["blocked"]:
                fails.append(f"{name}: {key} {skill} × {move} is marked not possible")
            elif live[cell] or book[cell]:
                warns.append(f"{name}: {key} {skill} × {move} is used (live {live[cell]} · book {book[cell]}); "
                             "say how the steps differ")
            if other := seen.get((key, *cell)):
                warns.append(f"{name}: same square as {other} ({key} {skill} × {move})")
            seen.setdefault((key, *cell), name)
    top = sparks.most_common(1)
    if top and len(plan) >= 4 and top[0][1] * 2 > len(plan):
        warns.append(f"plan: {top[0][1]} of {len(plan)} lines start from {top[0][0]}; vary the sparks")
    return fails, warns


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    grid = commands.add_parser("render", help="validate the map against the sheet and write the grid")
    grid.add_argument("--sheet", type=Path, required=True)
    grid.add_argument("--out", type=Path, required=True)
    plan = commands.add_parser("check", help="check plan lines against the map")
    plan.add_argument("--plan", type=Path, required=True)
    for command in (grid, plan):
        command.add_argument("--map", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        lessons = load_map(args.map)
        if args.command == "render":
            if errors := coverage_errors(lessons, sheet_items(args.sheet.read_text(encoding="utf-8"))):
                print("\n".join(f"  FAIL {error}" for error in errors))
                print(f"task-map: {len(errors)} fail(s); nothing written")
                return 1
            args.out.write_text(render(lessons), encoding="utf-8")
            for key, lesson in lessons.items():
                used, possible = fullness(lesson)
                print(f"task-map: {key} {used} of {possible} squares used")
            print(f"task-map: → {args.out}")
            return 0
        fails, warns = check_plan(lessons, yaml.safe_load(args.plan.read_text(encoding="utf-8")))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"task-map: {exc}", file=sys.stderr)
        return 2
    print("\n".join([*(f"  FAIL {f}" for f in fails), *(f"  WARN {w}" for w in warns)]
                    + [f"task-map: {len(fails)} fail(s) · {len(warns)} warn(s)"]))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
