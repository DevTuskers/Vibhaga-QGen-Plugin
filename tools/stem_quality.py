"""Blocking checks for numeric reskins and thin bilingual stems."""
from __future__ import annotations

import argparse
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations, product
from pathlib import Path
from typing import NamedTuple

import yaml

MIN_SIMILARITY = 0.85
PART_MIN_SIMILARITY = 0.80
PART_MIN_SIMILARITY_TOKENS = 4
MIN_COMMON_RUN = 8
HARD_UPLIFT = 8
GRADES = range(6, 12)
BANDS = ("easy", "medium", "hard")
MAX_PER_MECHANIC = 2
MECHANIC_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")
DEPTH_FILE = Path(__file__).with_name("description-depth.yaml")
MATH = re.compile(r"(?<!\\)\$\$.*?(?<!\\)\$\$|(?<!\\)\$[^\n$]*?(?<!\\)\$", re.S)
TABLE_DIVIDER = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)+\|?\s*")
LIST_ITEM = re.compile(r"^ *(?:[-+*]|\d+[.)]) +")
LIST_INTERRUPTER = re.compile(r"^ {0,3}(?:#{1,6}(?: |$)|>|\x60{3,}|~{3,}|(?:[-*_] *){3,}$)")
WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
DATA_NOTE = "maths, tables and list items do not count"
TASK_STARTS = frozenset(
    "calculate determine draw estimate explain find give hence how identify measure show state "
    "use using what when where which why write".split()
)
SINHALA_TASK_ENDS = frozenset(
    "කරන්න දෙන්න දක්වන්න පෙන්වන්න ලියන්න සොයන්න මනින්න කීය කොපමණ ද".split()
)
STANDARD_INSTRUCTIONS = (
    "give your answer correct to two decimal places",
    "give your answer correct to three significant figures",
    "you must show all of your working",
    "the diagram is not drawn to scale",
    "පිළිතුර දශමස්ථාන දෙකකට නිවැරදිව දෙන්න",
)
CAPITAL_EXCEPTIONS = frozenset(
    "Rs Venn Pythagoras Pythagorean Euclid Euclidean Cartesian Fibonacci Pascal".split()
)
SENTENCE_TOKENS = re.compile(r"[^\W\d_]+|[.!?:]+|\n")
ACTOR_VERBS = frozenset("asks buys counts decides helps measures notes records says sells tells wants writes".split())
ACTOR_PRONOUNS = frozenset("He She It They One Someone".split())


class Stem(NamedTuple):
    n: object
    words: tuple[str, ...]
    paragraphs: int
    si_words: tuple[str, ...] = ()
    si_paragraphs: int = 0
    part_words: tuple[str, ...] = ()
    si_part_words: tuple[str, ...] = ()
    band: str | None = None
    setup: tuple[tuple[str, ...], ...] = ()
    si_setup: tuple[tuple[str, ...], ...] = ()
    names: frozenset[str] = frozenset()
    family_key: str | None = None
    part_texts: tuple[tuple[str, tuple[str, ...]], ...] = ()
    si_part_texts: tuple[tuple[str, tuple[str, ...]], ...] = ()


def mask_math(text: str) -> str:
    return MATH.sub(lambda m: " " + "\n" * m[0].count("\n"), text)


def capitalized_candidates(text):
    tokens = SENTENCE_TOKENS.findall(mask_math(text))
    initial = True
    for i, token in enumerate(tokens):
        if token[0] in ".!?:\n":
            initial = True
            continue
        if token.istitle() and token not in CAPITAL_EXCEPTIONS:
            actor = (token not in ACTOR_PRONOUNS and i + 1 < len(tokens) and tokens[i + 1] in ACTOR_VERBS)
            yield token, initial, actor
        initial = False


def capitalized_tokens(text):
    return (token for token, initial, _ in capitalized_candidates(text) if not initial)


def scenario_capitals(text):
    text = re.sub(r"\bSri Lanka(?:n)?\b", lambda match: match[0].lower(), text)
    return ((token, actor) for token, initial, actor in capitalized_candidates(text) if not initial or actor)


def repeated_name_findings(rows: list[Stem]) -> list[str]:
    owners = {}
    findings = []
    for row in rows:
        for name in sorted(row.names):
            if name in owners:
                findings.append(f"WARN Q{owners[name]} / Q{row.n}: possible repeated name {name!r}")
            else:
                owners[name] = row.n
    return findings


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


def without_lists(lines):
    indent = None
    after_blank = False
    for line in lines:
        expanded = line.expandtabs(4)
        if marker := LIST_ITEM.match(expanded):
            indent = marker.end() if indent is None else min(indent, marker.end())
            after_blank = False
            yield ""
        elif not line.strip():
            after_blank = True
            yield ""
        elif indent is not None and (expanded.startswith(" " * indent)
                                     or (not after_blank and not LIST_INTERRUPTER.match(expanded))):
            after_blank = False
            yield ""
        else:
            indent = None
            yield line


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
    text = "\n".join(without_lists("" if i in table_lines or line.lstrip().startswith("|")
                                   else line for i, line in enumerate(lines)))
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


def collect_part_texts(parts, *, sinhala=False, prefix=""):
    key = "text_si" if sinhala else "text"
    for idx, part in enumerate(parts, 1):
        raw_label = str(part.get("label") or "").strip()
        label = prefix + (raw_label or str(idx))
        tokens = tuple(word for p in prose_paragraphs(part.get(key) or "", sinhala=sinhala) for word in p)
        yield label, tokens
        yield from collect_part_texts(part.get("parts", []), sinhala=sinhala, prefix=f"{label}.")


def setup_segments(paragraphs, *, sinhala=False):
    phrases = tuple(tuple(phrase.split()) for phrase in STANDARD_INSTRUCTIONS)
    end = len(paragraphs)
    while end and paragraphs[end - 1] in phrases:
        end -= 1
    if end and (paragraphs[end - 1][-1] in SINHALA_TASK_ENDS if sinhala else paragraphs[end - 1][0] in TASK_STARTS):
        end -= 1
    for paragraph in paragraphs[:end]:
        start = i = 0
        while i < len(paragraph):
            matched = next((len(p) for p in phrases if paragraph[i:i + len(p)] == p), 0)
            if matched:
                if i - start >= MIN_COMMON_RUN:
                    yield paragraph[start:i]
                i += matched
                start = i
            else:
                i += 1
        if i - start >= MIN_COMMON_RUN:
            yield paragraph[start:]


def stems(content: dict) -> list[Stem]:
    rows = []
    for i, q in enumerate(content["questions"], 1):
        stem = q.get("stem") or ""
        en = prose_paragraphs(stem)
        si = prose_paragraphs(q.get("stem_si") or "", sinhala=True)
        parts = q.get("parts", [])
        rows.append(Stem(q.get("n", i),
                         tuple(word for p in en for word in p), len(en),
                         tuple(word for p in si for word in p), len(si),
                         tuple(part_words(parts)), tuple(part_words(parts, sinhala=True)),
                         q.get("difficulty", content.get("difficulty")),
                         tuple(setup_segments(en)), tuple(setup_segments(si, sinhala=True)),
                         frozenset(token for token, _ in scenario_capitals(stem)),
                         q.get("family_key") or None,
                         tuple(collect_part_texts(parts)),
                         tuple(collect_part_texts(parts, sinhala=True))))
    return rows


def similarity_ratio(a, b):
    if not a or not b:
        return 0.0
    return max(SequenceMatcher(None, a, b, autojunk=False).ratio(),
               SequenceMatcher(None, b, a, autojunk=False).ratio())


def scenario_findings(rows: list[Stem], *, label="Q", against: list[Stem] | None = None) -> list[str]:
    issues = []
    pairs = combinations(rows, 2) if against is None else product(rows, against)
    other_label = label if against is None else "existing question "
    for a, b in pairs:
        matches = []
        for language, left, right, left_parts, right_parts, left_setup, right_setup in (
            ("English", a.words, b.words, a.part_words, b.part_words, a.setup, b.setup),
            ("Sinhala", a.si_words, b.si_words, a.si_part_words, b.si_part_words, a.si_setup, b.si_setup),
        ):
            ratio = similarity_ratio(left, right)
            if ratio < MIN_SIMILARITY and (left_parts or right_parts):
                ratio = max(ratio, similarity_ratio(left + left_parts, right + right_parts))
            if ratio >= MIN_SIMILARITY:
                matches.append(f"{language} scenario similarity {ratio:.3f} >= {MIN_SIMILARITY:.2f}")
                continue
            run = max((SequenceMatcher(None, x, y, autojunk=False).find_longest_match().size
                       for x, y in product(left_setup, right_setup)), default=0)
            if run >= MIN_COMMON_RUN:
                matches.append(f"{language} scenario similarity {ratio:.3f}; "
                               f"shared run of {run} >= {MIN_COMMON_RUN} setup tokens")
        if matches:
            issues.append(f"FAIL {label}{a.n} / {other_label}{b.n}: " + "; ".join(matches))
    return issues


def part_variety_findings(
    rows: list[Stem], *, against: list[Stem] | None = None, label="Q", same_family_only=False
) -> list[str]:
    issues = []
    pairs = combinations(rows, 2) if against is None else product(rows, against)
    other_label = label if against is None else "existing "
    for a, b in pairs:
        if same_family_only and (not a.family_key or a.family_key != b.family_key):
            continue
        matches = []
        for language, left_parts, right_parts in (
            ("English", dict(a.part_texts), dict(b.part_texts)),
            ("Sinhala", dict(a.si_part_texts), dict(b.si_part_texts)),
        ):
            for part_label, left in left_parts.items():
                right = right_parts.get(part_label)
                if not left or not right:
                    continue
                if left == right:
                    matches.append(f"{language} part ({part_label}) identical template phrasing")
                elif min(len(left), len(right)) >= PART_MIN_SIMILARITY_TOKENS:
                    ratio = similarity_ratio(left, right)
                    if ratio >= PART_MIN_SIMILARITY:
                        matches.append(f"{language} part ({part_label}) similarity {ratio:.3f} >= {PART_MIN_SIMILARITY:.2f}")
        if matches:
            issues.append(f"FAIL {label}{a.n} / {other_label}{b.n}: " + "; ".join(matches))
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


def batch_findings(content: dict, rows: list[Stem]) -> list[str]:
    issues = []
    counts = Counter()
    previous = {}
    for question, row in zip(content["questions"], rows):
        current = {}
        for kind, key in (("family", row.family_key),
                          ("mechanic", question.get("mechanic", row.family_key))):
            if key is None:
                continue
            if not isinstance(key, str) or not MECHANIC_KEY.fullmatch(key):
                issues.append(f"FAIL Q{row.n}: invalid {kind} key")
                continue
            current[kind, key] = row.n
            counts[kind, key] += 1
            if counts[kind, key] == MAX_PER_MECHANIC + 1:
                issues.append(f"FAIL Q{row.n}: at most {MAX_PER_MECHANIC} questions per {kind} {key!r} in a batch")
            if (kind, key) in previous:
                issues.append(f"FAIL Q{previous[kind, key]} / Q{row.n}: consecutive {kind} {key!r}")
        previous = current

    if "batch_difficulties" in content:
        expected = content["batch_difficulties"]
        if (not isinstance(expected, list) or not expected
                or any(band not in BANDS for band in expected)
                or len(set(expected)) != len(expected)):
            issues.append("FAIL batch_difficulties: specify distinct planned bands (easy, medium, hard)")
        else:
            actual = {row.band for row in rows}
            if actual != set(expected):
                issues.append(f"FAIL batch_difficulties: expected {expected}, got "
                              f"{sorted(str(band) for band in actual)}")
            if len(expected) > 1:
                issues.extend(f"FAIL Q{row.n}: a mixed batch needs explicit question difficulty"
                              for question, row in zip(content["questions"], rows)
                              if "difficulty" not in question)
    for a, b in combinations(rows, 2):
        if a.family_key and a.family_key == b.family_key:
            continue  # already checked part-by-part by part_variety_findings
        for side, left, right in (("English", a.part_texts, b.part_texts),
                                  ("Sinhala", a.si_part_texts, b.si_part_texts)):
            if len(left) < 2 or len(left) != len(right):
                continue
            if all(x and y and (x == y or (min(len(x), len(y)) >= PART_MIN_SIMILARITY_TOKENS
                    and similarity_ratio(x, y) >= PART_MIN_SIMILARITY))
                   for (_, x), (_, y) in zip(left, right)):
                issues.append(f"FAIL Q{a.n} / Q{b.n}: repeated {side} multipart task sequence")
    return issues


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("content", type=Path)
    parser.add_argument("--grade", type=int, required=True, choices=GRADES)
    args = parser.parse_args(argv)
    try:
        content = yaml.safe_load(args.content.read_text(encoding="utf-8"))
        rows = stems(content)
        variety = scenario_findings(rows)
        part_variety = part_variety_findings(rows, same_family_only=True)
        depth = depth_findings(rows, args.grade)
        batch = batch_findings(content, rows)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        parser.exit(2, f"stem-quality: {exc}\n")
    for finding in variety + part_variety + depth + batch + repeated_name_findings(rows):
        print(finding)
    extra = f" · {len(part_variety)} similar part pairs" if part_variety else ""
    print(f"stem-quality: {len(rows)} stems · {len(variety)} similar pairs · {len(depth)} depth failures{extra}")
    return int(bool(variety or part_variety or depth or batch))


if __name__ == "__main__":
    raise SystemExit(main())
