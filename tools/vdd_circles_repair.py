"""Declarative circle-tracing, paper-fold and circle-pattern panels."""
from __future__ import annotations

import re

import vdd_cookbook as vc


_RECORD_LIMITS = {"elements": 256, "observations": 64, "derivations": 64}


def _fail(message):
    from vdd_templates import TemplateError

    raise TemplateError(f"circles_repair: {message}")


def _selected(rows, name):
    limit = _RECORD_LIMITS[name]
    if not isinstance(rows, list) or not 1 <= len(rows) <= limit:
        _fail(f"{name} must contain 1–{limit} records")
    for row in rows:
        if not isinstance(row, dict):
            _fail(f"{name} records must be mappings")
        when = row.get("when", 1)
        if isinstance(when, dict) and set(when) == {"at_least"}:
            operands = when["at_least"]
            if not isinstance(operands, list) or len(operands) != 2 or not all(type(n) is int for n in operands):
                _fail(f"{name}.when.at_least needs two integers")
            when = int(operands[0] >= operands[1])
        if type(when) is not int or when not in (0, 1):
            _fail(f"{name}.when must be 0 or 1")
        if when:
            yield {key: value for key, value in row.items() if key != "when"}


def circles_repair_surface_spec(figure):
    """Keep only the records that contribute to the resolved figure."""
    return {key: list(_selected(value, key)) if key in _RECORD_LIMITS else value
            for key, value in figure.items()}


def build_circles_repair(*, figure_id, stem, elements, observations, derivations, ask=None, title=None,
                         description=None, medium="english"):
    """Fit authored circle-panel geometry after numeric family slots are resolved.

    Elements, observations and derivations may have a binary `when` slot
    or an integer `when: {at_least: [count, minimum]}` guard. Text labels
    declare a geometry anchor; observations give the independent audit its
    task-relevant evidence. Coordinates are drawing units, not printed givens.
    """
    from vdd_templates import _check_free_text, _finite_number, finish

    def xy(value):
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            _fail("coordinates must be pairs")
        return tuple(_finite_number(part) for part in value)

    def positive(value):
        number = _finite_number(value)
        if number <= 0:
            _fail("radius, stroke width and text size must be positive")
        return number

    shapes, anchors, claims = [], {}, []
    fields = {
        "circle": {"center", "r", "fill", "width"},
        "arc": {"center", "r", "start", "end", "width"},
        "point": {"at", "r"},
        "line": {"points", "width", "dashed"},
        "polyline": {"points", "width"},
        "polygon": {"points", "width"},
        "text": {"at", "value", "target", "anchor", "size"},
    }
    for row in _selected(elements, "elements"):
        kind, ident = row.pop("type", None), row.pop("id", None)
        if (not isinstance(kind, str) or kind not in fields or row.keys() - fields[kind]
                or not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", ident)):
            _fail("invalid circle-panel element")
        width = positive(row["width"]) if "width" in row else None
        if kind in ("circle", "arc"):
            center, radius = xy(row.get("center")), positive(row.get("r"))
            if kind == "circle":
                fill = row.get("fill")
                if fill is not None and (not isinstance(fill, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", fill)):
                    _fail("circle fill must be a six-digit hex colour")
                shape = vc.circle(center, radius, fill=fill, id=ident)
            else:
                start, end = (_finite_number(row.get(k)) for k in ("start", "end"))
                if not 0 < abs(end - start) < 360:
                    _fail("an arc must cover less than a full turn and more than zero")
                shape = vc.arc(center, radius, start, end, id=ident)
        elif kind in ("line", "polyline", "polygon"):
            raw = row.get("points")
            minimum = 3 if kind == "polygon" else 2
            if not isinstance(raw, list) or not minimum <= len(raw) <= (2 if kind == "line" else 256):
                _fail(f"invalid {kind} point count")
            points = [xy(point) for point in raw]
            if len(set(points)) < minimum:
                _fail(f"degenerate {kind}")
            if kind == "line":
                dashed = row.get("dashed", False)
                if not isinstance(dashed, bool):
                    _fail("line dashed must be a boolean")
                shape = vc.line(*points, id=ident, dashed=dashed)
                if dashed:
                    claims.append((f"paint {ident} dashed", "inferred", "distinguishes the fold line"))
            else:
                shape = (vc.polyline if kind == "polyline" else vc.polygon)(points, id=ident)
        elif kind == "point":
            shape = vc.dot(xy(row.get("at")), positive(row.get("r", 3)), id=ident)
        else:
            glyph, target = row.get("value"), row.get("target")
            if type(glyph) is int:
                glyph = str(glyph)
            if (not isinstance(glyph, str) or not re.fullmatch(r"[A-Za-z0-9]+", glyph)
                    or not isinstance(target, str) or not re.fullmatch(r"[A-Z]\d*", target)
                    or target in anchors):
                _fail("text needs a short alphanumeric label and a unique capital-letter target")
            anchors[target] = xy(row.get("anchor"))
            shape = vc.text(xy(row.get("at")), glyph, id=ident,
                            size=positive(row["size"]) if "size" in row else None)
            claims.append((f'label "{glyph}" names {target}', "inferred", "identifies the pictured item"))
        if width is not None:
            shape.setdefault("stroke", {})["width"] = width
        shapes.append(shape)

    if not any(shape["type"] in ("circle", "arc", "polyline") for shape in shapes):
        _fail("no selected circle, arc or traced curve")
    facts = []
    for row in _selected(observations, "observations"):
        text = row.get("text")
        if row.keys() != {"text"} or not isinstance(text, str) or not text.strip() or '"' in text:
            _fail("each observation needs nonempty unquoted text")
        _check_free_text(text, what="observation text")
        facts.append((f'describe "{text}"', "inferred", "read the visible circle-panel evidence"))
    if not facts:
        _fail("no selected observation")
    claims.extend(facts)
    arithmetic = []
    for row in _selected(derivations, "derivations"):
        equation = row.get("equation")
        if (row.keys() != {"equation"} or not isinstance(equation, str)
                or not re.fullmatch(r"[0-9 +*/().-]+ = -?\d+(?:\.\d+)?", equation)):
            _fail("a derivation must be a numeric equation")
        arithmetic.append((f"derive {equation}", "inferred", "check the arithmetic of the pictured task"))
    if not arithmetic:
        _fail("no selected derivation")
    claims.extend(arithmetic)
    absent = "tickMark parallelMark angleMark arrow"
    if not any(shape.get("stroke", {}).get("style") == "dashed" for shape in shapes):
        absent += " dashed"
    claims.append((f"none {absent}", "inferred",
                   "no extra geometry notation is drawn"))
    budget = len(shapes) if len(shapes) > 32 else None
    return finish(kind="circles_repair", figure_id=figure_id, stem=stem, elements=shapes,
                  anchors=anchors, points=list(anchors), segments=[], claims=claims,
                  ask=ask, title=title, description=description, scale="true", medium=medium,
                  budget=budget, departures=[
                      f"budget {budget}: separate elements preserve the marks and outlines used as figure evidence"
                  ] if budget else None)
