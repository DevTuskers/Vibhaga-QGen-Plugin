#!/usr/bin/env python3
"""Expand a reviewed family to content.yaml and a private variants ledger.

    family-expand.py FAMILY --contexts run.yaml --published published.json --signals signals.md --count 12 --seed 5 --out content.yaml --ledger variants.yaml

The spec declares `id`, `cell_id`, `id_seed`, `difficulty`, `lessons`, `params`,
`constraints`, `solver` and a normal `question` without `n` (see the fixture).
The run file's `contexts` list supplies bilingual stems, a signal ID, source URL
and topic key, optional part text by dotted label and optional strings in `slots`.
An optional `item_nouns: {en: [item, items], si: [item_si, items_si]}` maps
languages to context slot names for singular, plural and other inflected forms.
Use --grade for an early depth check; supply --band only if difficulty is
missing. Pass --signals to verify context anchors against the kept signal table.
Use sql-proof.py family-stems to obtain the comparison snapshot.
Solver entries are ordered exact arithmetic expressions over parameters and
earlier entries. Constraints use the existing answers-as-code whitelist.
Optional `student_givens` lists the parameter or solver slots that must appear
in both languages; otherwise all raw parameters used by the solver or checks
must appear.
Optional `figure` is an existing VDD builder template; pass `--figures-out` for
the figure specs JSON that run-gates reads. Bilingual `figure_refs` can use
`figure.figure_id` as a local alias, or use one shared key if the alias is
omitted; the expansion binds that key to the generated figure on each variant.
For registration, declare a catalogue template or `figure: none` with a
nonblank `figure_reason` in the family spec.
Keep these outputs in the run directory.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import itertools
import json
import math
import random
import re
import sys
import unicodedata
from fractions import Fraction
from pathlib import Path

import yaml

from signal_metadata import SIGNAL_FIELDS, signal_metadata
from stem_quality import (BANDS, GRADES, MECHANIC_KEY, MIN_COMMON_RUN, capitalized_tokens, depth_findings, mask_math,
                          part_variety_findings, prose_paragraphs, scenario_capitals, scenario_findings, stems)
from vdd_circles_repair import circles_repair_surface_spec
from vdd_templates import BUILDERS

TOOLS = Path(__file__).resolve().parent
loader = importlib.util.spec_from_file_location("question_blueprint", TOOLS / "blueprint.py")
bp = importlib.util.module_from_spec(loader)
loader.loader.exec_module(bp)
bs = bp.ca._bs()

MAX_SPACE = 100_000
IDENTIFIER = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
FAMILY_SLOT_RE = re.compile(r"\{((?:ctx\.)?[A-Za-z][A-Za-z0-9_]*)\}")
SIGNAL_ROW = re.compile(r"^\s*\|\s*(S[1-9][0-9]*)\s*\|")


def positive_int(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def domains(params):
    if not isinstance(params, dict) or not params:
        raise ValueError("params must be a nonempty mapping")
    result = {}
    for name, spec in params.items():
        if not isinstance(name, str) or not bp.NAME_RE.fullmatch(name) or name in bp.ca.FUNCS:
            raise ValueError(f"invalid parameter name {name!r}")
        if not isinstance(spec, dict):
            raise ValueError(f"{name}: expected a parameter mapping")
        if set(spec) in ({"range"}, {"range", "step"}):
            bounds = spec["range"]
            if (not isinstance(bounds, list) or len(bounds) != 2
                    or not all(type(x) is int and abs(x) <= bp.ca.MAX_ABS for x in bounds)):
                raise ValueError(f"{name}: expected an inclusive integer range [lo, hi]")
            step = positive_int(spec.get("step", 1), f"{name}.step")
            values = range(bounds[0], bounds[1] + 1, step)
        elif set(spec) == {"choices"} and isinstance(spec["choices"], list):
            values = spec["choices"]
        else:
            raise ValueError(f"{name}: declare range (optional step) or choices")
        if not values or len(values) > MAX_SPACE:
            raise ValueError(f"{name}: empty or oversized parameter domain")
        if any(type(x) is not int or abs(x) > bp.ca.MAX_ABS for x in values):
            raise ValueError(f"{name}: choices and range values must be bounded integers")
        result[name] = tuple(dict.fromkeys(values))
    if math.prod(map(len, result.values())) > MAX_SPACE:
        raise ValueError(f"parameter space exceeds {MAX_SPACE}; tighten the ranges")
    return result


def solve(expr, env):
    if not isinstance(expr, str) or len(expr) > 400 or "**" in expr:
        raise ValueError("solver expressions use bounded exact +, -, *, / arithmetic")
    def bind(match):
        name = match.group()
        if name not in env:
            raise ValueError(f"unknown solver name {name!r}")
        value = Fraction(env[name])
        return f"({value.numerator}/{value.denominator})"
    return bp.ca._worked_value(IDENTIFIER.sub(bind, expr).strip(), exact=True)


def display(value):
    if not isinstance(value, Fraction) or value.denominator == 1:
        return str(int(value))
    if 10_000 % value.denominator == 0:
        whole, digits = divmod(abs(value.numerator) * (10_000 // value.denominator), 10_000)
        return (("-" if value < 0 else "") + f"{whole}.{digits:04d}").rstrip("0")
    sign = "-" if value < 0 else ""
    return sign + r"\frac{" + str(abs(value.numerator)) + "}{" + str(value.denominator) + "}"


def render(value, env, *, context=None, typed=False, arithmetic=False):
    if isinstance(value, str):
        slot = bp.SLOT_RE.fullmatch(value)
        if typed and slot and slot[1] in env:
            number = Fraction(env[slot[1]])
            if 10_000 % number.denominator != 0:
                raise ValueError(f"figure slot {slot[1]} must be an integer or terminating decimal")
            return int(number) if number.denominator == 1 else float(number)
        def replace(match):
            name = match[1]
            if name.startswith("ctx."):
                if arithmetic or typed:
                    raise ValueError(f"context slot {{{name}}} is only for question prose")
                key = name[4:]
                if context is None or key not in context:
                    raise ValueError(f"unknown context slot {{{name}}}")
                return context[key]
            prefix = value[:match.start()]
            latex_group = bp.CMD_GROUP_RE.search(prefix) or prefix.endswith(("^", "_", "}"))
            if name not in env:
                if latex_group:
                    return match[0]
                raise ValueError(f"unknown template slot {{{name}}}")
            if prefix.endswith(bp.TEXT_GROUPS):
                raise ValueError(f"ambiguous template slot {{{name}}} directly inside a LaTeX text group")
            result = f"({env[name]})" if arithmetic else display(env[name])
            return "{" + result + "}" if latex_group else result
        return FAMILY_SLOT_RE.sub(replace, value)
    if isinstance(value, dict):
        return {key: render(item, env, context=context, typed=typed, arithmetic=key == "check")
                for key, item in value.items()}
    if isinstance(value, list):
        return [render(item, env, context=context, typed=typed) for item in value]
    return value


def validate_template(node, solver, depth=0):
    fields = ("text", "text_si") if depth else ()
    if not isinstance(node, dict):
        raise ValueError("question and parts must be mappings")
    parts = node.get("parts", [])
    if not isinstance(parts, list) or (parts and depth >= 2):
        raise ValueError("parts must be lists nested at most two levels")
    if not parts or (depth and any(key in node for key in ("approach", "final"))):
        fields += ("approach", "approach_si", "final", "final_si")
        for side in ("final", "final_si"):
            if not isinstance(node.get(side), str) or not (set(bp.SLOT_RE.findall(node[side])) & solver):
                raise ValueError(f"{side} must use a computed solver slot")
        if not parts:
            fields += ("check",)
            slots = set(bp.SLOT_RE.findall(node["final"] + node["final_si"])) & solver
            if not isinstance(node.get("check"), str) or not slots <= set(bp.SLOT_RE.findall(node["check"])):
                raise ValueError("check must verify the solver slots used in both finals")
    for key in fields:
        if not isinstance(node.get(key), str) or not node[key].strip():
            raise ValueError(f"question template needs nonempty {key}")
    for part in parts:
        validate_template(part, solver, depth + 1)


def check_shared_prose(node, override, label):
    for key in ("text", "text_si", "approach", "approach_si", "final", "final_si"):
        if key in override or key not in node:
            continue
        prose = FAMILY_SLOT_RE.sub("slot", node[key])
        if token := next(capitalized_tokens(prose), None):
            raise ValueError(f"shared {label or 'question'}.{key}: capitalised token {token!r}; "
                             "use a {ctx.*} slot for context-specific names")
        if label and key in ("text", "text_si") and sum(
                map(len, prose_paragraphs(prose, sinhala=key.endswith("_si")))) >= MIN_COMMON_RUN:
            raise ValueError(f"shared {label}.{key} is longer than a short task phrase; override the part text")


def contextualize(node, overrides, context_id, prefix=""):
    parts = node.get("parts")
    if not parts:
        return node
    children = []
    for part in parts:
        label = prefix + str(part.get("label", ""))
        override = overrides.pop(label, {})
        try:
            check_shared_prose(part, override, label)
        except ValueError as exc:
            raise ValueError(f"context {context_id}: {exc}") from exc
        updated = {**part, **override}
        children.append(contextualize(updated, overrides, context_id, f"{label}."))
    return {**node, "parts": children}


def part_nodes(question):
    for part in question.get("parts", []):
        yield part
        yield from part_nodes(part)


def item_noun_forms(spec, slots, template):
    if not isinstance(spec, dict) or set(spec) != {"en", "si"}:
        raise ValueError("item_nouns must map en and si to lists of context slot names")
    forms = {}
    for side, names in spec.items():
        if not isinstance(names, list) or not names or any(
                not isinstance(name, str) or not slots.get(name, "").strip() for name in names):
            raise ValueError(f"item_nouns.{side}: each form needs a nonempty context slot")
        keys = ("approach", "final") if side == "en" else ("approach_si", "final_si")
        values = [node.get(key, "") for node in (template, *part_nodes(template)) for key in keys]
        if not any(f"{{ctx.{name}}}" in value for name in names for value in values):
            raise ValueError(f"item_nouns.{side}: use a declared context slot in the answer template")
        forms[side] = list(dict.fromkeys(slots[name] for name in names))
    return forms


def required_givens(params, solver, question):
    used = {name for expr in solver.values() if isinstance(expr, str)
            for name in IDENTIFIER.findall(expr)}
    for node in (question, *part_nodes(question)):
        used.update(bp.SLOT_RE.findall(node.get("check", "")))
    return params.keys() & used


def student_givens(spec, params, solver, question):
    if "student_givens" not in spec:
        return required_givens(params, solver, question)
    declared = spec["student_givens"]
    if not isinstance(declared, list) or not declared or not all(isinstance(name, str) for name in declared):
        raise ValueError("student_givens must be a nonempty list of slot names")
    names = set(declared)
    if len(names) != len(declared):
        raise ValueError("student_givens must not repeat slot names")
    if unknown := names - (params.keys() | solver.keys()):
        raise ValueError(f"student_givens: unknown slots {', '.join(sorted(unknown))}")
    return names


def skeleton(node, slots=None):
    def render(text):
        if slots:
            text = FAMILY_SLOT_RE.sub(
                lambda m: str(slots[m[1][4:]]) if m[1].startswith("ctx.") and m[1][4:] in slots else m[0],
                text,
            )
        return FAMILY_SLOT_RE.sub(" slot ", mask_math(text))
    result = {key: render(node[key])
              for key in ("stem", "stem_si", "text", "text_si") if key in node}
    if "label" in node:
        result["label"] = node["label"]
    result["parts"] = [skeleton(part, slots=slots) for part in node.get("parts", [])]
    return result


def normalize_name(name):
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def read_signal_sources(table):
    sources = {}
    for line in table.splitlines():
        if not (match := SIGNAL_ROW.match(line)):
            continue
        signal = match[1]
        if signal in sources:
            raise ValueError(f"duplicate signal {signal} in the kept signal table")
        columns = re.split(r"(?<!\\)\|", line)
        source = re.split(r"\s+·\s+", columns[4], maxsplit=1)[0].strip() if len(columns) > 4 else ""
        if link := re.fullmatch(r"\[[^\]]*\]\((.*)\)", source):
            source = link[1].strip()
        if source.startswith("<") and source.endswith(">"):
            source = source[1:-1]
        if not re.fullmatch(r"https?://\S+", source, re.I):
            raise ValueError(f"{signal}: expected a source URL in the kept signal table")
        sources[signal] = source
    return sources


def context_bank(raw, question, givens, kept_signals):
    if not isinstance(raw, list) or not raw:
        raise ValueError("contexts must be a nonempty list")
    bank = {}
    used_signals = set()
    names = {}
    capitals = {}
    missing_givens = []
    check_shared_prose(question, {}, "")
    for context in raw:
        if not isinstance(context, dict) or set(context) - {
                "id", "signal", "stem", "stem_si", "parts", "slots", *SIGNAL_FIELDS}:
            raise ValueError("invalid context fields; expected id, signal, bilingual stems and signal metadata (optional parts and slots)")
        key, signal = context.get("id"), context.get("signal")
        if not isinstance(key, str) or not bp.BP_ID_RE.fullmatch(key) or key in bank:
            raise ValueError("context ids must be unique lowercase keys")
        if not isinstance(signal, str) or not re.fullmatch(r"S[1-9][0-9]*", signal):
            raise ValueError(f"context {key}: signal must be a kept S# ID")
        if signal not in kept_signals:
            raise ValueError(f"context {key}: signal {signal} is not in the kept signal table")
        try:
            provenance = signal_metadata(context)
        except ValueError as exc:
            raise ValueError(f"context {key}: {exc}") from exc
        if provenance["signal_source_url"] != kept_signals[signal]:
            raise ValueError(f"context {key}: signal_source_url does not match the source URL for {signal}")
        topic = provenance["signal_key"]
        if topic in used_signals:
            raise ValueError(f"context {key}: duplicate signal_key {topic!r}")
        used_signals.add(topic)
        fields = ("stem", "stem_si")
        if any(not isinstance(context.get(f), str) or not context[f].strip() for f in fields):
            raise ValueError(f"context {key}: stem and stem_si must be nonempty")
        slots = context.get("slots", {})
        if not isinstance(slots, dict) or any(
                not isinstance(k, str) or not bp.NAME_RE.fullmatch(k) or not isinstance(v, str)
                for k, v in slots.items()):
            raise ValueError(f"context {key}: slots must map names to strings")
        slot_names = {normalize_name(value) for slot, value in slots.items()
                      if slot == "name" or slot.startswith("name_")}
        if "" in slot_names or slot_names & names.keys():
            raise ValueError(f"context {key}: name slot values must be nonempty and unique")
        parts = context.get("parts", {})
        if not isinstance(parts, dict) or any(
                not isinstance(v, dict) or set(v) != {"text", "text_si"}
                or any(not isinstance(t, str) or not t.strip() for t in v.values())
                for v in parts.values()):
            raise ValueError(f"context {key}: part overrides need nonempty text and text_si")
        remaining = dict(parts)
        template = contextualize({**question, **{f: context[f] for f in fields}}, remaining, key)
        if remaining:
            raise ValueError(f"context {key}: unknown part labels {', '.join(map(str, remaining))}")
        for stem_key, part_key, language in (("stem", "text", "English"), ("stem_si", "text_si", "Sinhala")):
            fields = [template[stem_key], *(part[part_key] for part in part_nodes(template))]
            included = {param for text in fields for param in bp.SLOT_RE.findall(text)}
            if missing := givens - included:
                missing_givens.append(f"context {key}: {language} givens missing {', '.join(sorted(missing))}")
        mentions = {(normalize_name(token), actor) for token, actor in
                    scenario_capitals(FAMILY_SLOT_RE.sub("slot", context["stem"]))}
        for name in sorted(slot_names | {token for token, actor in mentions if actor}):
            if name in names:
                raise ValueError(f"context {key}: possible repeated name {name!r} also used by {names[name]}")
            names[name] = key
        for token, actor in sorted(mentions):
            if token not in capitals:
                capitals[token] = key, actor
            elif (owner := capitals[token][0]) != key and not (actor and capitals[token][1]):
                print(f"WARN context {owner} / context {key}: repeated capitalised token {token!r}",
                      file=sys.stderr)
        bank[key] = signal, provenance, slots, template
    if missing_givens:
        raise ValueError("\n".join(missing_givens))
    skeletons = {"questions": [{"n": key, **skeleton(template)} for key, (_, _, _, template) in bank.items()]}
    findings = scenario_findings(stems(skeletons), label="context ")
    part_skeletons = {"questions": [{"n": key, **skeleton(template, slots)}
                                    for key, (_, _, slots, template) in bank.items()]}
    findings += part_variety_findings(stems(part_skeletons), label="context ", same_family_only=False)
    if findings:
        raise ValueError("raw context bank: " + "\n".join(findings))
    return bank


def surface_key(question, figure=None):
    def text(node):
        return [node.get(k, "") for k in ("stem", "stem_si", "text", "text_si")] + [
            field for part in node.get("parts", []) for field in text(part)
        ]
    clean = "\n".join(" ".join(unicodedata.normalize("NFC", s).casefold().split()) for s in text(question))
    if figure is not None:
        payload = {key: value for key, value in figure.items() if key != "figure_id"}
        if payload.get("template") == "circles_repair":
            payload = circles_repair_surface_spec(payload)
        clean += "\n" + json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()


def figure_references(node):
    pair = node.get("figure_refs")
    if isinstance(pair, dict):
        for language in ("english", "sinhala"):
            refs = pair.get(language)
            if isinstance(refs, list):
                for ref in refs:
                    if isinstance(ref, dict) and isinstance(ref.get("figure"), str):
                        yield ref
    for child in node.get("parts", []):
        yield from figure_references(child)


def has_figure_attachment(node):
    return bool(node.get("figure")) or any(has_figure_attachment(child) for child in node.get("parts", []))


def bind_figure_refs(question, alias, figure_id):
    refs = list(figure_references(question))
    if alias is None:
        names = {ref["figure"] for ref in refs}
        if len(names) > 1:
            raise ValueError("figure_refs use multiple keys; declare the template alias with figure.figure_id")
        alias = next(iter(names), None)
    for ref in refs:
        if ref["figure"] == alias:
            ref["figure"] = figure_id


def ledger_parts(node):
    return [
        {
            "label": part["label"],
            "text": part.get("text", ""),
            "text_si": part.get("text_si", ""),
            **({"parts": ledger_parts(part)} if part.get("parts") else {}),
        }
        for part in node.get("parts", [])
    ]


def published_questions(snapshot, family, lesson):
    if (not isinstance(snapshot, dict) or snapshot.get("family_key") != family
            or str(snapshot.get("lesson_id")).lower() != lesson.lower()
            or "family_id" not in snapshot):
        raise ValueError("published snapshot must match this family's key and lesson")
    family_id, rows = snapshot["family_id"], snapshot.get("questions")
    if (not isinstance(rows, list) or (family_id is None and rows)
            or (family_id is not None and not bs.is_uuid(family_id))):
        raise ValueError("invalid published snapshot family or question list")
    for row in rows:
        fields = ("stem", "stem_si", *SIGNAL_FIELDS)
        if (not isinstance(row, dict) or not bs.is_uuid(row.get("question_id"))
                or any(field not in row or (row[field] is not None and not isinstance(row[field], str))
                       for field in fields)):
            raise ValueError("invalid question in published snapshot")
    return rows


def expand(spec, count, seed, first, history=(), *, contexts, published, kept_signals, grade=None,
           band=None):
    if not isinstance(spec, dict):
        raise ValueError("expected a family mapping")
    if "contexts" in spec:
        raise ValueError("family spec may not contain contexts; use --contexts")
    family, cell = spec.get("id"), spec.get("cell_id")
    if not all(isinstance(x, str) and bp.BP_ID_RE.fullmatch(x) for x in (family, cell)):
        raise ValueError("id and cell_id must be lowercase keys")
    if len(family) > 80:
        raise ValueError("family id must not exceed 80 characters")
    mechanic = spec.get("mechanic", cell)
    if not isinstance(mechanic, str) or not MECHANIC_KEY.fullmatch(mechanic):
        raise ValueError("mechanic must be a lowercase key of at most 80 characters")
    count, first = positive_int(count, "count"), positive_int(first, "first question number")
    limit = positive_int(spec.get("variant_limit", 30), "variant_limit")
    id_seed, difficulty, lessons = (spec.get(key) for key in ("id_seed", "difficulty", "lessons"))
    if band is not None and difficulty is not None and band != difficulty:
        raise ValueError("--band conflicts with the family spec difficulty")
    difficulty = difficulty if difficulty is not None else band
    if (not isinstance(id_seed, str) or not id_seed.strip() or difficulty not in BANDS
            or not isinstance(lessons, dict) or len(lessons) != 1
            or not all(bs.is_uuid(value) for value in lessons.values())):
        raise ValueError("id_seed, valid difficulty and exactly one lesson UUID are required")
    lesson = next(iter(lessons.values()))
    colliding = [row for row in history if row["family_id"] == family
                 and row.get("lesson_id", lesson).lower() == lesson.lower()]
    if count + len(colliding) > limit:
        raise ValueError(f"{family}: requested and previous variants exceed limit {limit}")
    question, figure = spec.get("question"), spec.get("figure")
    if not isinstance(question, dict) or question.get("lessons") != list(lessons):
        raise ValueError("question.lessons must name the sole lesson key")
    if {"n", "blueprint_id", "blueprint_seed", "figure", "difficulty", "family_key", "mechanic",
        "item_nouns", *SIGNAL_FIELDS} & set(question):
        raise ValueError("question may not override generated numbers, blueprint keys, figure or difficulty")
    declaration = None
    if figure == "none":
        reason = spec.get("figure_reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("figure: none requires a nonblank figure_reason")
        declaration, figure = {"none": reason.strip()}, None
    elif figure is not None:
        template = figure.get("template") if isinstance(figure, dict) else None
        if not isinstance(template, str) or template not in BUILDERS:
            raise ValueError("figure needs a registered VDD template")
        declaration = {"template": template}

    values = domains(spec.get("params"))
    solver = spec.get("solver")
    if not isinstance(solver, dict) or not solver or any(
            not isinstance(name, str) or not bp.NAME_RE.fullmatch(name) or name in values
            for name in solver):
        raise ValueError("solver must map new slot names to ordered exact arithmetic expressions")
    constraints = spec.get("constraints", [])
    if not isinstance(constraints, list) or not all(isinstance(x, str) for x in constraints):
        raise ValueError("constraints must be expression strings")
    validate_template(question, set(solver))
    if figure is None and any(figure_references(question)):
        raise ValueError("figure_refs require a registered VDD template")
    if declaration is not None and "none" in declaration and has_figure_attachment(question):
        raise ValueError("figure: none cannot be combined with a part figure")
    bank = context_bank(contexts, question, student_givens(spec, values, solver, question), kept_signals)
    nouns = ({key: item_noun_forms(spec["item_nouns"], slots, template)
              for key, (_, _, slots, template) in bank.items()} if "item_nouns" in spec else {})
    if count > len(bank):
        raise ValueError(f"{family}: requested {count} variants but only {len(bank)} distinct contexts")
    previous = [*published_questions(published, family, lesson), *colliding]
    used_signals = {row["signal_key"] for row in previous if row.get("signal_key") is not None}
    used_sources = {row["signal_source_url"] for row in previous
                    if row.get("signal_source_url") and row.get("signal_key")}
    for key, (_, provenance, _, _) in bank.items():
        # The topic key alone matches every previously used URL/key pair as well.
        if provenance["signal_key"] in used_signals:
            raise ValueError(f"context {key}: signal_key {provenance['signal_key']!r} already used by {family}")
        if provenance["signal_source_url"] in used_sources:
            print(f"WARN context {key}: source URL already used by {family} under a different signal_key",
                  file=sys.stderr)
    max_den = positive_int(spec.get("max_denominator", 100), "max_denominator")
    max_abs = positive_int(spec.get("max_abs", 10_000), "max_abs")

    questions, ledger, figures = [], [], []
    seen_numbers = {tuple(row["number_key"]) for row in colliding}
    seen_surface = {row["surface_sha256"] for row in history}
    draws = list(itertools.product(*values.values()))
    rng = random.Random(seed)
    rng.shuffle(draws)
    context_ids = list(bank)
    rng.shuffle(context_ids)
    for draw in draws:
        number_key = tuple(sorted(draw))
        if number_key in seen_numbers or any(abs(x) > max_abs for x in draw):
            continue
        params = dict(zip(values, draw))
        allowed = [bp.eval_expr(expr, params, "constraint") for expr in constraints]
        if any(type(ok) is not bool for ok in allowed):
            raise ValueError("constraints must return booleans")
        if not all(allowed):
            continue
        env = dict(params)
        for name, expr in solver.items():
            env[name] = solve(expr, env)
        answers = {name: env[name] for name in solver}
        if any(x.denominator > max_den or abs(x) > max_abs for x in answers.values()):
            continue
        fig = render(figure, env, typed=True) if figure is not None else None
        for i, context_id in enumerate(context_ids):
            signal, provenance, slots, template = bank[context_id]
            item = render(template, env, context=slots)
            surface = surface_key(item, fig)
            if surface not in seen_surface:
                break
        else:
            continue
        n = first + len(questions)
        for label, leaf in bp.question_leaves(item):
            _, check = bp.ca.evaluate_check(leaf["check"], f"q{n} {label}")
            if check is not True:
                raise ValueError(f"q{n} {label}: independent check did not pass for {params}")
        if fig is not None:
            fid = f"Q{n}"
            bind_figure_refs(item, fig.get("figure_id"), fid)
            figures.append({**fig, "figure_id": fid, "stem": fig.get("stem") or item["stem"]})
            item["figure"] = fid
        ledger.append({"family_id": family, "cell_id": cell, "n": n, "seed": seed,
                       "context_id": context_id, "signal": signal, **provenance,
                       "lesson_id": lesson, "band": difficulty, "variant_cap": limit,
                       "question_id": bs.q_id(id_seed.strip(), f"q{n}"),
                       "params": params, "number_key": list(number_key), "surface_sha256": surface,
                       "answers": {name: str(value) for name, value in answers.items()},
                       "stem": item["stem"], "stem_si": item["stem_si"],
                       **({"parts": ledger_parts(item)} if item.get("parts") else {})})
        variant = ledger[-1]
        questions.append({"n": n, "difficulty": difficulty, "family_key": variant["family_id"], "mechanic": mechanic,
                          **({"item_nouns": nouns[context_id]} if nouns else {}),
                          **{field: variant[field] for field in SIGNAL_FIELDS}, **item})
        context_ids.pop(i)
        seen_numbers.add(number_key)
        seen_surface.add(surface)
        if len(questions) == count:
            break
    if len(questions) != count:
        raise ValueError(f"{family}: only {len(questions)} distinct friendly variants for requested {count}")
    content = {"id_seed": id_seed, "difficulty": difficulty, "lessons": lessons, "questions": questions}
    rows = stems(content)
    findings = scenario_findings(rows)
    findings += part_variety_findings(rows, same_family_only=False)
    existing = stems({"questions": [{**row, "n": row["question_id"]} for row in previous
                                    if row.get("stem") or row.get("stem_si") or row.get("parts")]})
    findings += scenario_findings(rows, against=existing)
    findings += part_variety_findings(rows, against=existing, same_family_only=False)
    if grade is not None:
        findings += depth_findings(rows, grade)
    if findings:
        raise ValueError(f"{family}: " + "\n".join(findings))
    if figures:
        content["figures"] = {fig["figure_id"]: f"figures/{fig['figure_id']}.json" for fig in figures}
    sample_size = min(count, max(3, (count + 9) // 10))
    return content, {"variants": ledger, **({"figure": declaration} if declaration is not None else {}),
                     "sample": sorted(rng.sample(range(first, first + count), sample_size))}, figures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", type=Path)
    parser.add_argument("--contexts", type=Path, required=True)
    parser.add_argument("--published", type=Path, required=True, help="snapshot from sql-proof.py family-stems")
    parser.add_argument("--count", required=True, type=int)
    parser.add_argument("--seed", required=True, type=int)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--prior-ledger", type=Path, action="append", default=[])
    parser.add_argument("--signals", type=Path, required=True, help="kept signals.md table used by the family plan")
    parser.add_argument("--grade", type=int, choices=GRADES)
    parser.add_argument("--band", choices=BANDS, help="difficulty when it is not set in the family spec")
    parser.add_argument("--figures-out", type=Path)
    args = parser.parse_args()
    try:
        spec = yaml.safe_load(args.family.read_text(encoding="utf-8"))
        run = yaml.safe_load(args.contexts.read_text(encoding="utf-8"))
        if not isinstance(run, dict) or set(run) != {"contexts"}:
            raise ValueError("--contexts must contain a contexts list")
        published = json.loads(args.published.read_text(encoding="utf-8"))
        history = [row for path in args.prior_ledger
                   for row in yaml.safe_load(path.read_text(encoding="utf-8"))["variants"]]
        kept_signals = read_signal_sources(args.signals.read_text(encoding="utf-8"))
        content, ledger, figures = expand(spec, args.count, args.seed, args.first, history,
                                          contexts=run["contexts"], published=published, grade=args.grade,
                                          band=args.band, kept_signals=kept_signals)
        if figures and args.figures_out is None:
            raise ValueError("a family with a VDD template requires --figures-out")
        for path, data in ((args.out, content), (args.ledger, ledger)):
            path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        if args.figures_out is not None:
            args.figures_out.write_text(json.dumps(figures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{spec['id']}: {len(ledger['variants'])} variants; sample: {', '.join(map(str, ledger['sample']))}")
    except (OSError, ValueError, SyntaxError, ArithmeticError, TypeError, KeyError,
            yaml.YAMLError, bp.EvalError, bp.ArithError) as exc:
        parser.exit(2, f"family-expand: {exc}\n")


if __name__ == "__main__":
    main()
