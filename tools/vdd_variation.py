"""Compare the drawn geometry of audited VDDs across questions."""
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
import math
import re


# 2% of the drawn extent: label edits, fitting and sub-seat nudges are not variants.
TOLERANCE = 0.02

# CSS named colors: https://www.w3.org/TR/css-color-4/#named-colors
CSS_NAMED_COLORS = {name: "#" + rgb for name, rgb in (
    entry.split(":") for entry in """
    aliceblue:f0f8ff antiquewhite:faebd7 aqua:00ffff aquamarine:7fffd4 azure:f0ffff
    beige:f5f5dc bisque:ffe4c4 black:000000 blanchedalmond:ffebcd blue:0000ff
    blueviolet:8a2be2 brown:a52a2a burlywood:deb887 cadetblue:5f9ea0 chartreuse:7fff00
    chocolate:d2691e coral:ff7f50 cornflowerblue:6495ed cornsilk:fff8dc crimson:dc143c
    cyan:00ffff darkblue:00008b darkcyan:008b8b darkgoldenrod:b8860b darkgray:a9a9a9
    darkgreen:006400 darkgrey:a9a9a9 darkkhaki:bdb76b darkmagenta:8b008b
    darkolivegreen:556b2f darkorange:ff8c00 darkorchid:9932cc darkred:8b0000
    darksalmon:e9967a darkseagreen:8fbc8f darkslateblue:483d8b darkslategray:2f4f4f
    darkslategrey:2f4f4f darkturquoise:00ced1 darkviolet:9400d3 deeppink:ff1493
    deepskyblue:00bfff dimgray:696969 dimgrey:696969 dodgerblue:1e90ff firebrick:b22222
    floralwhite:fffaf0 forestgreen:228b22 fuchsia:ff00ff gainsboro:dcdcdc ghostwhite:f8f8ff
    gold:ffd700 goldenrod:daa520 gray:808080 green:008000 greenyellow:adff2f grey:808080
    honeydew:f0fff0 hotpink:ff69b4 indianred:cd5c5c indigo:4b0082 ivory:fffff0 khaki:f0e68c
    lavender:e6e6fa lavenderblush:fff0f5 lawngreen:7cfc00 lemonchiffon:fffacd
    lightblue:add8e6 lightcoral:f08080 lightcyan:e0ffff lightgoldenrodyellow:fafad2
    lightgray:d3d3d3 lightgreen:90ee90 lightgrey:d3d3d3 lightpink:ffb6c1 lightsalmon:ffa07a
    lightseagreen:20b2aa lightskyblue:87cefa lightslategray:778899 lightslategrey:778899
    lightsteelblue:b0c4de lightyellow:ffffe0 lime:00ff00 limegreen:32cd32 linen:faf0e6
    magenta:ff00ff maroon:800000 mediumaquamarine:66cdaa mediumblue:0000cd
    mediumorchid:ba55d3 mediumpurple:9370db mediumseagreen:3cb371 mediumslateblue:7b68ee
    mediumspringgreen:00fa9a mediumturquoise:48d1cc mediumvioletred:c71585
    midnightblue:191970 mintcream:f5fffa mistyrose:ffe4e1 moccasin:ffe4b5
    navajowhite:ffdead navy:000080 oldlace:fdf5e6 olive:808000 olivedrab:6b8e23
    orange:ffa500 orangered:ff4500 orchid:da70d6 palegoldenrod:eee8aa palegreen:98fb98
    paleturquoise:afeeee palevioletred:db7093 papayawhip:ffefd5 peachpuff:ffdab9
    peru:cd853f pink:ffc0cb plum:dda0dd powderblue:b0e0e6 purple:800080
    rebeccapurple:663399 red:ff0000 rosybrown:bc8f8f royalblue:4169e1 saddlebrown:8b4513
    salmon:fa8072 sandybrown:f4a460 seagreen:2e8b57 seashell:fff5ee sienna:a0522d
    silver:c0c0c0 skyblue:87ceeb slateblue:6a5acd slategray:708090 slategrey:708090
    snow:fffafa springgreen:00ff7f steelblue:4682b4 tan:d2b48c teal:008080 thistle:d8bfd8
    tomato:ff6347 turquoise:40e0d0 violet:ee82ee wheat:f5deb3 white:ffffff
    whitesmoke:f5f5f5 yellow:ffff00 yellowgreen:9acd32
    """.split())}


@dataclass
class Shape:
    style: tuple
    points: tuple
    bbox: tuple
    filled: bool
    weight: float
    circle_paint: tuple = ()


def _bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _corners(x, y, X, Y):
    return ((x, y), (X, y), (X, Y), (x, Y))


def _paint_color(color):
    color = color.strip().lower()
    if color in ("none", "transparent"):
        return None
    if re.fullmatch(r"#[0-9a-f]{3,4}", color):
        color = "#" + "".join(c * 2 for c in color[1:])
    if re.fullmatch(r"#[0-9a-f]{8}", color):
        if color.endswith("00"):
            return None
        if color.endswith("ff"):
            return color[:-2]
    return CSS_NAMED_COLORS.get(color, color)


def _circle_paint(radius, width, fill, stroke, defaults, element_opacity):
    fill_color = _paint_color(fill.get("color", defaults.get("fillColor", "none")))
    stroke_color = _paint_color(stroke.get("color", defaults.get("strokeColor", "#1f2937")))
    paint = []
    fill_radius = radius
    if width > 0 and stroke_color and stroke.get("opacity", 1) > 0:
        inner = max(0, radius - width / 2)
        paint.append((inner, radius + width / 2, stroke_color))
        if (stroke.get("style", defaults.get("strokeStyle", "solid")) == "solid"
                and element_opacity == 1 and stroke.get("opacity", 1) == 1
                and re.fullmatch(r"#[0-9a-f]{6}", stroke_color)):
            fill_radius = inner
    if fill_radius > 0 and fill_color and fill.get("opacity", 1) > 0:
        paint.append((0, fill_radius, fill_color))
    return tuple(paint)


def _shape(row, defaults):
    kind = row["type"]
    fill = row.get("fill", {})
    filled = bool(fill) and fill.get("color") != "none" and fill.get("opacity", 1) > 0
    if kind == "circle":
        filled = (_paint_color(fill.get("color", defaults.get("fillColor", "none"))) is not None
                  and fill.get("opacity", 1) > 0)
    style = (kind, filled, row.get("stroke", {}).get("style", "solid"))
    stroke = row.get("stroke", {})
    default_stroke = defaults.get("strokeWidth", 2)
    width = stroke.get("width", default_stroke)
    weight = width / max(default_stroke, 1)
    element_opacity = row.get("opacity", defaults.get("opacity", 1))
    if element_opacity == 0 or kind in ("text", "math") or (kind == "point" and row.get("r") == 0):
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
    paint = _circle_paint(row["r"], width, fill, stroke, defaults, element_opacity) if kind == "circle" else ()
    if kind == "circle" and not paint:
        return None
    return Shape(style, points, _bounds(points), filled, weight, paint)


def _opaque_circle(row, defaults):
    fill = row.get("fill", {})
    color = _paint_color(fill.get("color", defaults.get("fillColor", "none")))
    return (row["type"] == "circle"
            and row.get("opacity", defaults.get("opacity", 1)) == 1
            and fill.get("opacity", 1) == 1
            and color is not None
            and re.fullmatch(r"#[0-9a-f]{6}", color))


def _covered_by_circle(shape, row, cover, stroke):
    center, radius = cover["center"], cover["r"]
    kind = row["type"]
    padding = row.get("stroke", {}).get("width", stroke) / 2
    if kind == "circle":
        reach = math.dist(center, row["center"]) + row["r"] + padding
    elif kind == "point":
        reach = math.dist(center, row["at"]) + row.get("r", 3.5)
    elif kind in ("rect", "line", "polyline", "polygon"):
        reach = max(math.dist(center, p) for p in shape.points) + padding
    else:
        return False
    return reach < radius


def geometry_signature(doc):
    defaults = doc.get("defaults", {})
    stroke = defaults.get("strokeWidth", 2)
    rows = sorted(doc.get("elements", []), key=lambda row: row.get("z", 0))
    shapes, covers = [], []
    for row in reversed(rows):
        shape = _shape(row, defaults)
        if shape is None or any(_covered_by_circle(shape, row, cover, stroke) for cover in covers):
            continue
        shapes.append(shape)
        if _opaque_circle(row, defaults):
            covers.append(row)
    shapes.reverse()
    points = [point for shape in shapes for point in shape.points]
    if points:
        x, y, X, Y = _bounds(points)
        extent = max(X - x, Y - y, 1)
        for shape in shapes:
            if shape.points:
                shape.points = tuple(((px - x) / extent, (py - y) / extent) for px, py in shape.points)
                shape.bbox = _bounds(shape.points)
                shape.circle_paint = tuple((inner / extent, outer / extent, color)
                                           for inner, outer, color in shape.circle_paint)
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
    if not a.bbox or not b.bbox:
        return False
    x, y, X, Y = a.bbox
    u, v, U, V = b.bbox
    if a.style[0] == b.style[0] == "circle":
        distance = math.hypot(x + X - u - U, y + Y - v - V) / 2
        return any(ac != bc and max(ai - bo, bi - ao, 0) <= distance <= ao + bo
                   for ai, ao, ac in a.circle_paint for bi, bo, bc in b.circle_paint)
    return b.filled and min(X, U) >= max(x, u) and min(Y, V) >= max(y, v)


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
