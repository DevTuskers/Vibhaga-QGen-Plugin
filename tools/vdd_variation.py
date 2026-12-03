"""Compare the drawn geometry of audited VDDs across questions."""
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import math


# 2% of the drawn extent: label edits, fitting and sub-seat nudges are not variants.
TOLERANCE = 0.02


@dataclass
class Shape:
    style: tuple
    points: tuple
    bbox: tuple
    filled: bool
    weight: float


def _bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _corners(x, y, X, Y):
    return ((x, y), (X, y), (X, Y), (x, Y))


def _shape(row, default_stroke):
    kind = row["type"]
    fill = row.get("fill", {})
    filled = bool(fill) and fill.get("color") != "none" and fill.get("opacity", 1) > 0
    style = (kind, filled, row.get("stroke", {}).get("style", "solid"))
    weight = row.get("stroke", {}).get("width", default_stroke) / max(default_stroke, 1)
    if row.get("opacity", 1) == 0 or kind in ("text", "math") or (kind == "point" and row.get("r") == 0):
        return None
    if kind == "path":
        # A path string is opaque here; don't replace a different path with only its bounding box.
        return Shape((*style, " ".join(row["d"].split()), row.get("rotation", 0)), (), (), filled, weight)
    if kind == "point":
        x, y = row["at"]
        r = row.get("r", 3.5)
        points = _corners(x - r, y - r, x + r, y + r)
    elif kind in ("circle", "ellipse"):
        x, y = row["center"]
        rx, ry = (row["r"], row["r"]) if kind == "circle" else (row["rx"], row["ry"])
        points = _corners(x - rx, y - ry, x + rx, y + ry)
    elif kind == "rect":
        x, y = row["x"], row["y"]
        points = _corners(x, y, x + row["width"], y + row["height"])
    elif kind == "arc":
        x, y = row["center"]
        start, end = row["start"], row["end"]
        delta = end - start
        if row.get("sweep") == "cw" and delta < 0:
            delta += 360
        if row.get("sweep") == "ccw" and delta > 0:
            delta -= 360
        delta = max(-360, min(360, delta))
        points = tuple((x + row["r"] * math.cos(a), y + row["r"] * math.sin(a))
                       for i in range(17) for a in [math.radians(start + i * delta / 16)])
    elif kind == "angleMark":
        x, y = row["vertex"]
        r = row.get("r", 14)
        rays = [math.atan2(py - y, px - x) for px, py in (row["from"], row["to"])]
        points = ((x, y), *((x + r * math.cos(a), y + r * math.sin(a)) for a in rays))
        style += (row.get("variant", "arc"), row.get("arcs", 1), row.get("reflex", False))
    elif kind in ("tickMark", "parallelMark"):
        (x, y), (X, Y) = row["on"]
        t = row.get("at", 0.5)
        points = ((x + (X - x) * t, y + (Y - y) * t),)
        angle = math.degrees(math.atan2(Y - y, X - x))
        style += (row.get("count", 1), round(angle / 5) % (36 if kind == "tickMark" else 72))
    elif kind in ("line", "polyline", "polygon", "arrow"):
        points = tuple(map(tuple, row["points"]))
        if kind == "arrow":
            style += (row.get("head", "end"),)
    else:
        return None
    rotation = row.get("rotation", 0)
    if kind == "ellipse":
        style += (round(rotation / 5) % 36,)
    elif rotation and kind not in ("point", "circle"):
        x, y, X, Y = _bounds(points)
        cx, cy = row.get("center", row.get("vertex", ((x + X) / 2, (y + Y) / 2)))
        c, s = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
        points = tuple((cx + c * (px - cx) - s * (py - cy), cy + s * (px - cx) + c * (py - cy))
                       for px, py in points)
    return Shape(style, points, _bounds(points), filled, weight)


def geometry_signature(doc):
    stroke = doc.get("defaults", {}).get("strokeWidth", 2)
    rows = sorted(doc.get("elements", []), key=lambda row: row.get("z", 0))
    shapes = [shape for row in rows if (shape := _shape(row, stroke)) is not None]
    points = [point for shape in shapes for point in shape.points]
    if points:
        x, y, X, Y = _bounds(points)
        extent = max(X - x, Y - y, 1)
        for shape in shapes:
            if shape.points:
                shape.points = tuple(((px - x) / extent, (py - y) / extent) for px, py in shape.points)
                shape.bbox = _bounds(shape.points)
    return shapes


def _same_shape(a, b):
    if a.style != b.style or len(a.points) != len(b.points) or abs(a.weight - b.weight) > 0.6:
        return False
    start = a.points
    options = [b.points]
    kind = a.style[0]
    if kind in ("line", "polyline", "polygon") or kind == "arrow" and a.style[-1] in ("both", "none"):
        options.append(b.points[::-1])
    if kind == "polygon":
        options = [order[i:] + order[:i] for order in options for i in range(len(order))
                   if math.dist(start[0], order[i]) <= TOLERANCE]
    return any(all(math.dist(p, q) <= TOLERANCE for p, q in zip(start, order)) for order in options)


def _occludes(a, b):
    if not b.filled or not a.bbox or not b.bbox:
        return False
    x, y, X, Y = a.bbox
    u, v, U, V = b.bbox
    return min(X, U) >= max(x, u) and min(Y, V) >= max(y, v)


def near_identical(a, b):
    if not a or Counter(s.style for s in a) != Counter(s.style for s in b):
        return False
    remaining = set(range(len(b)))
    matched = []
    for i, shape in enumerate(a):
        candidates = (j for j in sorted(remaining) if _same_shape(shape, b[j])
                      and all(k < j or not (_occludes(a[h], shape) or _occludes(b[j], b[k]))
                              for h, k in enumerate(matched)))
        j = next(candidates, None)
        if j is None:
            return False
        matched.append(j)
        remaining.remove(j)
    return True


def repeated_figures(documents):
    signatures = [(key, geometry_signature(doc)) for key, doc in documents]
    return [(i, j) for (i, a), (j, b) in combinations(signatures, 2)
            if i.split(".", 1)[0] != j.split(".", 1)[0] and near_identical(a, b)]
