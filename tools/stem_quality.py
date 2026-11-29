"""Blocking checks for numeric reskins and thin generated English stems."""
from __future__ import annotations

import argparse
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

import yaml

MIN_SIMILARITY = 0.85
GRADES = range(6, 12)
DEPTH_FILE = Path(__file__).with_name("description-depth.yaml")
MATH = re.compile(r"(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$[^\n$]*?(?<!\\)\$", re.S)
TABLE_DIVIDER = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*")
LIST_ITEM = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+")
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")


class Stem(NamedTuple):
    n: object
    words: tuple[str, ...]
    paragraphs: int


def prose_paragraphs(stem: str) -> list[tuple[str, ...]]:
    """Keep prose; ignore math, Markdown tables/lists, numerals and code spans."""
    lines = stem.splitlines()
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
    text = MATH.sub(lambda m: " " + "\n" * m[0].count("\n"), text)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = unicodedata.normalize("NFKC", text).casefold()
    # Drop attached numeric labels as well as standalone numerals.
    text = re.sub(r"\b\w*\d\w*\b", " ", text)
    return [words for p in re.split(r"\n[^\S\n]*\n", text) if (words := tuple(WORD.findall(p)))]


def stems(content: dict) -> list[Stem]:
    rows = []
    for i, q in enumerate(content["questions"], 1):
        paragraphs = prose_paragraphs(q["stem"])
        rows.append(Stem(q.get("n", i), tuple(word for p in paragraphs for word in p), len(paragraphs)))
    return rows


def scenario_findings(rows: list[Stem]) -> list[str]:
    issues = []
    for (n, a, _), (m, b, _) in combinations(rows, 2):
        ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
        # SequenceMatcher is order-sensitive; check both directions.
        ratio = max(ratio, SequenceMatcher(None, b, a, autojunk=False).ratio())
        if ratio >= MIN_SIMILARITY:
            issues.append(f"FAIL Q{n} / Q{m}: scenario similarity {ratio:.3f} >= {MIN_SIMILARITY:.2f}")
    return issues


def minimums(path=DEPTH_FILE) -> dict[int, int]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (not isinstance(config, dict) or set(config) != set(GRADES)
            or any(type(config[g]) is not int or config[g] < 1 for g in GRADES)
            or any(config[g] >= config[g + 1] for g in range(6, 11))):
        raise ValueError("description-depth.yaml must have strictly increasing positive word floors for G6–G11")
    return config


def depth_findings(rows: list[Stem], grade: int) -> list[str]:
    floor = minimums()[grade]
    issues = []
    for n, words, paragraphs in rows:
        short = len(words) < floor
        single_paragraph = grade == 11 and paragraphs < 2
        if short or single_paragraph:
            finding = f"FAIL Q{n}: G{grade} stem has {len(words)} prose words; needs {floor}"
            if single_paragraph:
                finding += (" and at least two prose paragraphs" if short else
                            f"; has {paragraphs} prose paragraph(s), needs at least two")
            issues.append(finding)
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
    print(f"stem-quality: {len(rows)} stems · {len(variety)} similar pairs · {len(depth)} thin stems")
    return int(bool(variety or depth))


if __name__ == "__main__":
    raise SystemExit(main())
