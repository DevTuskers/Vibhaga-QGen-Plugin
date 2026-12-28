#!/usr/bin/env python3
"""Check bilingual quantities, references, item nouns and clear difficulty mismatches."""
from __future__ import annotations

import argparse
import importlib.util
import re
import unicodedata
from decimal import Decimal
from pathlib import Path

import yaml

from stem_quality import prose_paragraphs


def load_sibling(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


answers = load_sibling("check-answers")
spatial = load_sibling("assess-spatial-load")
DIGITS = re.compile(r"(?<![\w.])[+−-]?\d+(?:\.\d+)?(?!\d)")
NUMBER = r"\d+"
EN_REFERENCES = {
    "tool": r"(?:tool|object|item|tracer)",
    "size": r"(?:circle\s+size|size)",
    "circle": r"(?:circle)",
}
SI_REFERENCES = {
    "tool": r"(?:මෙවලම|මෙවලම්|වස්තුව|වස්තු|උපකරණය|උපකරණ)",
    "size": r"(?:වෘත්ත\s+)?(?:ප්‍රමාණය|ප්‍රමාණයේ|ප්‍රමාණ)",
    "circle": r"(?:වෘත්තය|වෘත්තයේ|වෘත්ත)",
}
LEGACY_DOTS = {"en": r"\bdots?\b", "si": r"(?<!\S)ති(?:ත|ත්)"}
OTHER_ITEMS = {
    "en": r"\b(?:dis[ck]s?|pins?|coins?|counters?)\b",
    "si": r"(?<!\S)(?:තැටි|තැටිය|පින්|ඉත්ත|කාසි)",
}
SMALL_STEP = re.compile(r"\s*(\d{1,2})\s*([+−-])\s*(\d{1,2})\s*=\s*(\d{1,3})\s*")
REASONING = re.compile(r"\b(?:why|explain|justify|prove|compare|show that|fewest|minimum|maximum)\b", re.I)
GROUP_SEPARATOR = r"\\,[ \t]*|\\ |[\u2009\u202f\u00a0]|\{,\}|,"
GROUPED_INTEGER = re.compile(rf"(?<![\d.,])\d{{1,3}}(?:(?:{GROUP_SEPARATOR})\d{{3}})+(?!\d)")
UNGROUPED_INTEGER = re.compile(r"(?<![\w.,])\d{5,}(?![\w.]*\w)")
EXACT_SI = {
    term: re.compile(rf"\b{term}\s+(?:එකතුව|අගය|මුළු\s+අගය)\b") for term in ("තථ්‍ය", "සත්‍ය")
}
INTENSIFIED_COMPARISON_SI = re.compile(r"\bවඩා\s+දැඩිවම\s+(?:අඩු|වැඩි)(?![\w\u0d80-\u0dff])")


def plain(text):
    text = unicodedata.normalize("NFKC", text).replace("$", "").replace(r"\(", "").replace(r"\)", "")
    return re.sub(r"(\d),(?=\d{3}(?:\D|$))", r"\1", text)


def numeric_values(text):
    text = GROUPED_INTEGER.sub(lambda match: re.sub(GROUP_SEPARATOR, "", match[0]), text)
    text = re.sub(r"\\(?:begin|end)\{[^}]+\}|\\[A-Za-z]+", " ", plain(text))
    # In an equation, a binary minus is an operation, not part of the next value.
    text = re.sub(r"(\d)\s*[-−]\s*(?=\d)", r"\1 ", text)
    return {Decimal(match[0].replace("−", "-")) for match in DIGITS.finditer(text)}


def references(text, language):
    refs = {}
    for kind, nouns in (EN_REFERENCES if language == "en" else SI_REFERENCES).items():
        if language == "en":
            pattern = rf"\b{nouns}\s+(?:no\.?\s*)?({NUMBER})\b"
        elif kind == "size":
            pattern = (rf"(?<!\S)(?:({NUMBER})\s*(?:වැනි|වන)\s*{nouns}(?![\w\u0d80-\u0dff])"
                       rf"|(?:වෘත්ත\s+ප්‍රමාණය\s*|{nouns}\s+අංක\s*)({NUMBER})\b)")
        else:
            pattern = rf"(?<!\S)(?:({NUMBER})\s*(?:වැනි|වන)\s*{nouns}|{nouns}\s*(?:අංක\s*)?({NUMBER}))"
        refs[kind] = {int(next(value for value in match.groups() if value is not None))
                      for match in re.finditer(pattern, plain(text), re.I)}
    return {kind: labels for kind, labels in refs.items() if labels}


def walk(node, path, trail=(), figure=False, draft=False):
    field = "text" if trail else "stem"
    trail = (*trail, (node.get(field) or "", node.get(field + "_si") or ""))
    figure = figure or bool(node.get("figure")) or (draft and node.get("requires_figure"))
    yield node, path, field, trail, figure
    for part in node.get("parts") or []:
        yield from walk(part, f"{path}.{part['label']}", trail, figure, draft)


def small_arithmetic_only(nodes):
    leaves = [node for node, _, _, _, _ in nodes if not node.get("parts")]
    if not leaves or any(REASONING.search(node.get(field) or "") for node, _, field, _, _ in nodes):
        return False
    for leaf in leaves:
        spans = [plain(span) for span, _ in answers._scoped_worked_spans(leaf.get("approach") or "")
                 if re.search(r"[=≈]|\\approx\b", span)]
        step = SMALL_STEP.fullmatch(spans[0]) if len(spans) == 1 else None
        if not step:
            return False
        if numeric_values(leaf.get("final") or "") != {Decimal(step[4])}:
            return False
    return True


def findings(doc, grade, draft=False):
    for q in doc["questions"]:
        path = f"Q{q['n']}"
        nodes = list(walk(q, path, draft=draft))
        band = q.get("difficulty", doc.get("difficulty"))
        if band in ("medium", "hard") and small_arithmetic_only(nodes):
            yield f"FAIL {path}: only one small addition/subtraction per leaf; use Easy unless the task demands more"

        grouping, exact_terms, ungrouped = set(), set(), set()
        for node, location, prompt_field, trail, has_figure in nodes:
            for field in (prompt_field, "approach", "final"):
                en, si = node.get(field), node.get(field + "_si")
                for text in (en or "", si or ""):
                    ungrouped.update(UNGROUPED_INTEGER.findall(text))
                    for numeral in GROUPED_INTEGER.findall(text):
                        grouping.update("comma" if sep in (",", "{,}") else "space"
                                        for sep in re.findall(GROUP_SEPARATOR, numeral))
                exact_terms.update(term for term, pattern in EXACT_SI.items() if pattern.search(si or ""))
                if INTENSIFIED_COMPARISON_SI.search(si or ""):
                    yield f"WARN {location}.{field}_si: redundant දැඩිවම in a comparative"
                if not en or not si:
                    continue
                if numeric_values(en) != numeric_values(si):
                    yield f"FAIL {location}.{field}: English and Sinhala use different numeric values"
                if references(en, "en") != references(si, "si"):
                    yield f"FAIL {location}.{field}: numbered tool/size/circle references differ or lack a matching anchor"
                if field == prompt_field:
                    continue
                for i, (side, text) in enumerate((("en", en), ("si", si))):
                    given = "\n\n".join(pair[i] for pair in trail)
                    if (re.search(LEGACY_DOTS[side], text, re.I) and not re.search(LEGACY_DOTS[side], given, re.I)
                            and re.search(OTHER_ITEMS[side], given, re.I)):
                        yield f"FAIL {location}.{field} ({side}): answer refers to dots but the question uses another object"
            if grade is not None and not has_figure:
                if "visual_note" in q or node.get("requires_figure"):
                    setup = trail if node.get("parts") else trail[:-1]
                    task = ("", "") if node.get("parts") else trail[-1]
                    reason = next((reason for i, text in enumerate(task)
                                   if (reason := spatial.required_figure_reason(
                                       text, grade, setup="\n\n".join(pair[i] for pair in setup)))), "")
                    if reason:
                        yield f"FAIL {location}: attach a question/part VDD because {reason}"
                        continue
                for severity, message in spatial.preview_findings(q, trail, grade):
                    yield f"{severity} {location}: {message}"
        if ungrouped:
            yield f"WARN {path}: group digits with \\, in {', '.join(sorted(ungrouped))}"
        if len(grouping) > 1:
            yield f"WARN {path}: inconsistent digit grouping (comma and spaced)"
        if len(exact_terms) > 1:
            yield f"WARN {path}: inconsistent Sinhala wording for exact/actual quantities (තථ්‍ය / සත්‍ය)"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("content", type=Path)
    parser.add_argument("--grade", type=int, choices=range(6, 12))
    parser.add_argument("--draft", action="store_true", help="defer spatial checks only for pending required figures")
    args = parser.parse_args()
    doc = yaml.safe_load(args.content.read_text(encoding="utf-8"))
    messages = list(findings(doc, args.grade, draft=args.draft))
    for message in messages:
        print(message)
    failures = sum(message.startswith("FAIL") for message in messages)
    print(f"check-content: {len(doc['questions'])} questions · {failures} fail(s) · {len(messages) - failures} warn(s)")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
