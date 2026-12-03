"""Catalogue builders for common circle-comparison diagrams."""
from __future__ import annotations

import math

from vdd_circles_repair import _selected, build_circles_repair


def _require(condition, message):
    from vdd_templates import TemplateError

    if not condition:
        raise TemplateError(message)


def _rows(rows, name, minimum=1):
    _require(isinstance(rows, list) and minimum <= len(rows) <= 64
             and all(isinstance(row, dict) for row in rows),
             f"{name} needs {minimum}–64 records")
    return rows


def _element(kind, ident, fields):
    return {"id": ident, **fields, "type": kind}


def _positions(points, prefix):
    return [_element("point", f"{prefix}{i}", row)
            for i, row in enumerate(_rows(points, "marks", 0), 1)]


def _build(elements, labels, fields):
    elements.extend(_element("text", f"Label{i}", row)
                    for i, row in enumerate(_rows(labels, "labels", 0), 1))
    return build_circles_repair(elements=elements, **fields)


def build_rim_match_panels(*, reference, candidates, labels=(), **fields):
    """Compare a circular reference with working edges on a common scale."""
    _require(isinstance(reference, dict), "reference needs a circular outline")
    elements = [_element("circle", "Reference", reference)]
    for i, candidate in enumerate(_rows(candidates, "candidates", 2), 1):
        _require("center" in candidate and "r" in candidate, "candidate needs center and r")
        rim = dict(candidate)
        body = rim.pop("body", None)
        if body is not None:
            _require(isinstance(body, dict), "body needs a circular outline")
            elements.append(_element("circle", f"Body{i}", {**body, "center": rim["center"]}))
        elements.append(_element("circle", f"Rim{i}", rim))
    return _build(elements, list(labels), fields)


def build_circle_fold_test(*, outline, creases, marks, labels=(), **fields):
    """Show a round blank, the tested crease lines and candidate marks."""
    _require(isinstance(outline, dict), "outline needs a circular blank")
    elements = [_element("circle", "Paper", outline)]
    elements.extend(_element("line", f"Fold{i}", row)
                    for i, row in enumerate(_rows(creases, "creases"), 1))
    elements.extend(_positions(marks, "Mark"))
    return _build(elements, list(labels), fields)


def build_circle_placement(*, panels, labels=(), **fields):
    """Show marked positions against one or more outlines, including move alternatives."""
    elements = []
    for i, panel in enumerate(_rows(panels, "panels"), 1):
        _require(set(panel) == {"outline", "marks"} and isinstance(panel["outline"], dict),
                 "each placement panel needs an outline and marks")
        elements.append(_element("circle", f"Outline{i}", panel["outline"]))
        elements.extend(_positions(panel["marks"], f"P{i}Mark"))
    return _build(elements, list(labels), fields)


def build_circle_overlap_layers(*, layers, **fields):
    """Draw opaque circular pieces from back to front."""
    layers = list(_selected([_element("circle", f"Layer{i}", row)
                             for i, row in enumerate(_rows(layers, "layers", 2), 1)], "elements"))
    _require(all(isinstance(row.get("fill"), str) for row in layers),
             "overlap layers need opaque fills")
    circles = []
    for row in layers:
        center, radius = row.get("center"), row.get("r")
        _require(isinstance(center, (list, tuple)) and len(center) == 2
                 and all(type(v) in (int, float) and math.isfinite(v) for v in [*center, radius])
                 and radius > 0, "overlap layers need a finite center and positive radius")
        circles.append((*center, radius))
    _require(any(abs(r - s) < math.hypot(x - u, y - v) < r + s
                 for i, (x, y, r) in enumerate(circles) for u, v, s in circles[i + 1:]),
             "overlap layers need at least one pair of crossing outlines")
    return _build(layers, [], fields)


def build_circle_size_pattern(*, sequence, vacancy, choices, labels=(), **fields):
    """Show a circle-size sequence, an empty slot and separate choices."""
    elements = [_element("circle", f"Slot{i}", row)
                for i, row in enumerate(_rows(sequence, "sequence", 2), 1)]
    _require(isinstance(vacancy, dict), "vacancy needs a polygonal frame")
    elements.append(_element("polygon", "Vacancy", vacancy))
    elements.extend(_element("circle", f"Choice{i}", row)
                    for i, row in enumerate(_rows(choices, "choices", 2), 1))
    return _build(elements, list(labels), fields)
