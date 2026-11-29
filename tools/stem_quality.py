"""Blocking checks for numeric reskins and thin bilingual stems."""
from __future__ import annotations

import argparse
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

import yaml

MIN_SIMILARITY = 0.85
MIN_COMMON_RUN = 8
HARD_UPLIFT = 8
GRADES = range(6, 12)
BANDS = ("easy", "medium", "hard")
DEPTH_FILE = Path(__file__).with_name("description-depth.yaml")
MATH = re.compile(r"(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$[^\n$]*?(?<!\\)\$", re.S)
TABLE_DIVIDER = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*")
LIST_ITEM = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+")
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
DATA_NOTE = "maths, tables and list items do not count"


class Stem(NamedTuple):
    n: object
    words: tuple[str, ...]
    paragraphs: int
    si_words: tuple[str, ...] = ()
    si_paragraphs: int = 0
    part_words: tuple[str, ...] = ()
    si_part_words: tuple[str, ...] = ()
    band: str | None = None


def mask_math(text: str) -> str:
    return MATH.sub(lambda m: " " + "\n" * m[0].count("\n"), text)


def sinhala_words(text: str) -> tuple[str, ...]:
    words = []
    for token in text.split():
        start, end = 0, len(token)
        while start < end and not unicodedata.category(token[start]).startswith(("L", "M")):
            start += 1
        while end > start and not unicodedata.category(token[end - 1]).startswith(("L", "M")):
            end -= 1
        if start < end:
            words.append(token[start:end])
    return tuple(words)


def prose_paragraphs(stem: str, *, sinhala=False) -> list[tuple[str, ...]]:
    """Keep prose; ignore math, Markdown tables/lists, numerals and code spans."""
    lines = mask_math(stem).splitlines()
    table_lines = set()
    for i, line in enumerate(lines):
        if TABLE_DIVIDER.fullmatch(line) and i and "|" in lines[i - 1]:
            table_lines.update((i - 1, i))
            for j in range(i + 1, len(lines)):
                if "|" not in lines[j]:
                    break
                table_lines.add(j)
    text = "\n".join("" if i in table_lines or line.lstrip().startswith("|")
                     or LIST_ITEM.match(line) else line for i, line in enumerate(lines))
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = unicodedata.normalize("NFKC", text).casefold()
    # Drop attached numeric labels as well as standalone numerals.
    text = re.sub(r"\b\w*\d\w*\b", " ", text)
    tokenize = sinhala_words if sinhala else WORD.findall
    return [tuple(words) for p in re.split(r"\n[^\S\n]*\n", text) if (words := tokenize(p))]


def part_words(parts, *, sinhala=False):
    key = "text_si" if sinhala else "text"
    for part in parts:
        for paragraph in prose_paragraphs(part.get(key) or "", sinhala=sinhala):
            yield from paragraph
        yield from part_words(part.get("parts", []), sinhala=sinhala)


def stems(content: dict) -> list[Stem]:
    rows = []
    for i, q in enumerate(content["questions"], 1):
        en = prose_paragraphs(q.get("stem") or "")
        si = prose_paragraphs(q.get("stem_si") or "", sinhala=True)
        parts = q.get("parts", [])
        rows.append(Stem(q.get("n", i),
                         tuple(word for p in en for word in p), len(en),
                         tuple(word for p in si for word in p), len(si),
                         tuple(part_words(parts)), tuple(part_words(parts, sinhala=True)),
                         q.get("difficulty", content.get("difficulty"))))
    return rows


def similarity(a, b):
    if not a or not b:
        return None
    forward = SequenceMatcher(None, a, b, autojunk=False)
    reverse = SequenceMatcher(None, b, a, autojunk=False)
    ratio = max(forward.ratio(), reverse.ratio())
    if ratio >= MIN_SIMILARITY:
        return f"{ratio:.3f} >= {MIN_SIMILARITY:.2f}"
    run = forward.find_longest_match().size
    if run >= MIN_COMMON_RUN:
        return f"{ratio:.3f}; shared run of {run} >= {MIN_COMMON_RUN} prose tokens"
    return None


def scenario_findings(rows: list[Stem]) -> list[str]:
    issues = []
    for a, b in combinations(rows, 2):
        matches = []
        for language, left, right, left_parts, right_parts in (
            ("English", a.words, b.words, a.part_words, b.part_words),
            ("Sinhala", a.si_words, b.si_words, a.si_part_words, b.si_part_words),
        ):
            found = similarity(left, right)
            if not found and (left_parts or right_parts):
                found = similarity(left + left_parts, right + right_parts)
            if found:
                matches.append(f"{language} scenario similarity {found}")
        if matches:
            issues.append(f"FAIL Q{a.n} / Q{b.n}: " + "; ".join(matches))
    return issues


def minimums(path=DEPTH_FILE) -> dict[int, int]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (not isinstance(config, dict) or set(config) != set(GRADES)
            or any(type(config[g]) is not int or config[g] < 1 for g in GRADES)
            or any(config[g] >= config[g + 1] for g in range(6, 11))):
        raise ValueError("description-depth.yaml must have strictly increasing positive word floors for G6–G11")
    return config


def depth_findings(rows: list[Stem], grade: int) -> list[str]:
    base_floor = minimums()[grade]
    issues = []
    for row in rows:
        floor = base_floor + (HARD_UPLIFT if row.band == "hard" else 0)
        si_floor = (3 * floor + 4) // 5
        sides = []
        for language, words, paragraphs, language_floor, required in (
            ("English", row.words, row.paragraphs, floor, floor),
            ("Sinhala", row.si_words, row.si_paragraphs, si_floor, max(si_floor, (len(row.words) + 1) // 2)),
        ):
            reasons = []
            counts = Counter(words)
            distinct_floor = (3 * language_floor + 4) // 5
            if len(words) < required:
                reasons.append(f"{len(words)} prose tokens; needs {required}")
            if grade >= 10 and paragraphs < 2:
                reasons.append(f"{paragraphs} prose paragraph(s); needs at least two")
            if len(counts) < distinct_floor:
                reasons.append(f"{len(counts)} distinct prose tokens; needs {distinct_floor}")
            if counts and max(counts.values()) * 5 > len(words):
                reasons.append("one word exceeds 20% of prose tokens")
            if reasons:
                sides.append(f"{language} stem: " + "; ".join(reasons))
        if sides:
            issues.append(f"FAIL Q{row.n}: G{grade} " + " | ".join(sides) + f" ({DATA_NOTE})")
    return issues


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("content", type=Path)
    parser.add_argument("--grade", type=int, required=True, choices=GRADES)
    args = parser.parse_args(argv)
    try:
        rows = stems(yaml.safe_load(args.content.read_text(encoding="utf-8")))
        variety = scenario_findings(rows)
        depth = depth_findings(rows, args.grade)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        parser.exit(2, f"stem-quality: {exc}\n")
    for finding in variety + depth:
        print(finding)
    print(f"stem-quality: {len(rows)} stems · {len(variety)} similar pairs · {len(depth)} depth failures")
    return int(bool(variety or depth))


if __name__ == "__main__":
    raise SystemExit(main())
