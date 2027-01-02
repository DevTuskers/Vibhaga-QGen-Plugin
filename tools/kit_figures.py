"""Small drawings that lesson kits share (tools/question-kit.py). Each returns a vdd_templates `Built`."""
import math
import re

import vdd_cookbook as vc


def _finish(kind, fid, stem, el, an, segments, claims, title, desc, scale):
    from vdd_templates import finish
    claims = claims + [("none tickMark parallelMark arrow dashed shaded", "inferred", "only plain lines and labels")]
    return finish(kind=kind, figure_id=fid, stem=stem, elements=el, anchors=an, points=list(an), segments=segments,
                  claims=claims, ask=[(fid[1:], "Read the numbers in the figure.")], title=title, description=desc,
                  scale=scale, budget=len(el) + 2 if len(el) > 12 else None)


def division_ladder(fid, stem, left, grid, steps, title, desc):
    """Repeated division. `left` = the divisors; `grid` = the rows, one more than `left`; letters may stand
    for hidden numbers. `steps` = the true divisions [(84, 2, 42), …], checked by the figure audit."""
    vc.reset_ids()
    w, h = (110 if len(grid[0]) == 1 else 80), 54
    n, right, el, claims, an = len(left), w * (len(grid[0]) + 1), [], [], {}
    cells = [(w - 30, h * (i + .5), v) for i, v in enumerate(left)]
    cells += [(w * (j + 1.5), h * (i + .5), v) for i, row in enumerate(grid) for j, v in enumerate(row)]
    for k, (x, y, v) in enumerate(cells):    # maths labels: a repeated number cannot be a claimed text glyph
        el.append({**vc.math_label((x, y), str(v), id=f"m{k}"), "fontSize": 20})
        an[f"N{k}"] = (x, y)
    shown = "; ".join(" ".join(map(str, row)) for row in [left, *grid])
    claims.append((f'describe "the divisors, then each row: {shown}"', "inferred", "every number and letter drawn"))
    an |= {"T": (w, 0), "B": (w, h * n)}
    el.append(vc.line(an["T"], an["B"], id="TB"))
    for i in range(1, n + 1):
        a, b = ("CD", "EF", "GH", "IJ")[i - 1]
        an[a], an[b] = (w, h * i), (right, h * i)
        el.append(vc.line(an[a], an[b], id=a + b))
    claims += [(f"derive {a} / {b} = {c}", "inferred", "one division step") for a, b, c in steps]
    return _finish("division_ladder", fid, stem, el, an, ["TB", "CD", "EF", "GH", "IJ"][:n + 1], claims, title, desc, "not to scale")


def two_tiles(fid, stem, length, width, title, desc, stacked=False, unit="cm"):
    """Two equal rectangles that touch, drawn to scale; one of them carries the two measurements."""
    vc.reset_ids()
    u = 130 / length
    L, W = length * u, width * u
    A, B, C, D = (0, 0), (L, 0), (L, W), (0, W)
    E, F = ((0, 2 * W), (L, 2 * W)) if stacked else ((2 * L, 0), (2 * L, W))
    an = dict(A=A, B=B, C=C, D=D, E=E, F=F)
    sides = ["AB", "BC", "CD", "DA"] + (["DE", "EF", "FC"] if stacked else ["BE", "EF", "FC"])
    el = [vc.line(an[s[0]], an[s[1]], id=s) for s in sides]
    top, side = f"{length} {unit}", f"{width} {unit}"
    el += [vc.text((L / 2, -24), top, size=18), vc.text((-16, W / 2), side, size=18, align="end")]
    claims = [("right D A B", "inferred", "a corner of a rectangle"), ("right A B C", "inferred", "a corner of a rectangle"),
              (f"ratio len AB / len BC = {length / width:.4f}", "stem", "the two measurements"),
              (f"derive {length} * 2 = {2 * length}", "inferred", "two equal rectangles"),
              (f'label "{top}" names AB', "inferred", "the length"), (f'label "{side}" names DA', "inferred", "the width")]
    return _finish("two_tiles", fid, stem, el, an, sides, claims, title, desc, "to scale")


def plane_figure(fid, stem, points, *, width=230, **how):
    """`_plane_figure`, drawn larger when a label finds no clear place."""
    from vdd_templates import TemplateError
    while True:
        try:
            return _plane_figure(fid, stem, points, width=width, **how)
        except TemplateError:
            width += 35
            if width > 380: raise


def _plane_figure(fid, stem, points, *, lines=(), dashed=(), arcs=None, shade=(), angles=None, rights=(), ticks=None,
                 labels=None, letters="", derive=(), title, desc, width, scale="to scale", flip=False, size=18):
    """Any flat figure of lines and circle arcs, drawn from its own numbers, with every label placed clear of the ink.

    points  {"A": (x, y), …} in the question's units, y UP (a caller may compute them from any numbers).
    lines   ["AB", …] solid; `dashed` the same, for lines inside a joined figure.
    arcs    {"p": ("O", "A", sweep)}: the arc round O that starts at A; sweep in degrees, positive = anticlockwise.
            Name the end point in `points` too when it needs a letter. The key is one or more lower-case letters.
    shade   closed paths, each a list of point names and "+p"/"-p" (arc p forwards/backwards).
    angles  {"AOB": n} draws n small arcs at O; {"AOB": -n} marks the reflex angle; `rights` ["ABC"] draws the square at B.
    ticks   {"AB": n} equal-length marks.
    labels  {"AB": "14 cm", "p": "22 cm", "AOB": "110°"} for a line, an arc or an angle that is in `angles`.
    letters the points whose names are printed, "OAB"."""
    import math
    import vdd_templates as vt
    vc.reset_ids()
    arcs, angles, ticks, labels = arcs or {}, angles or {}, ticks or {}, labels or {}
    sign = 1 if flip else -1

    def rim(p, n=None):
        o, a, sweep = arcs[p]
        (ox, oy), (ax, ay) = points[o], points[a]
        r, s = math.hypot(ax - ox, ay - oy), math.atan2(ay - oy, ax - ox)
        n = n or max(2, math.ceil(abs(sweep) / 2))
        return [(ox + r * math.cos(s + math.radians(sweep * i / n)), oy + r * math.sin(s + math.radians(sweep * i / n)))
                for i in range(n + 1)]
    ends = {c for s in [*lines, *dashed] for c in s}
    ink = [points[c] for c in ends] + [q for p in arcs for q in rim(p)]
    x0, x1 = min(q[0] for q in ink), max(q[0] for q in ink)
    y0, y1 = min(q[1] for q in ink), max(q[1] for q in ink)
    u = min(width / (x1 - x0), 1.15 * width / (y1 - y0))
    put = lambda q: ((q[0] - x0) * u, (q[1] - y0) * u * sign)
    at = {k: put(v) for k, v in points.items()}
    curve = {p: [put(q) for q in rim(p)] for p in arcs}
    el, claims = [], []
    add = lambda pred, note: claims.append((pred, "inferred", note))
    for path in shade:
        ring = []
        for step in path:
            ring += [at[step]] if step in at else curve[step[1:]][::1 if step[0] == "+" else -1]
        el.append(vc.polygon(ring, fill=vc.SHADE, stroke_width=0, id=f"shade{len(el)}"))
    el += [vc.line(at[s[0]], at[s[1]], id=s, dashed=s in dashed) for s in [*lines, *dashed]]
    for p, (o, a, sweep) in arcs.items():
        r, s = vc.dist(at[o], at[a]), vc.angle_of(at[a], at[o])
        turn = sweep * sign
        el.append(vc.arc(at[o], r, s + min(0, turn), s + max(0, turn), id=f"arc{p}"))
        add(f'describe "arc {p} is part of a circle with centre {o}, starts at {a} and turns {abs(sweep):g} degrees"', "a circle arc")
    for s, n in ticks.items():
        el += vc.tick_marks(at[s[0]], at[s[1]], n)
    for n in sorted(set(ticks.values())):
        same = [s for s in ticks if ticks[s] == n]
        if len(same) > 1:
            add(f"visible-mark equal {n} {' '.join(same)}", "the same marks")
        for s in same[1:]:
            add(f"equal {same[0]} {s}", "sides with the same marks are equal")
    for s in rights:
        el += vc.right_angle_mark(at[s[1]], at[s[0]], at[s[2]], 13)
        add(f"right {s}".replace(s, " ".join(s)), "a right angle")
        add(f"visible-mark right 1 {s}", "its square mark")

    def arms(s):
        """(start, sweep) of a marked angle in canvas degrees."""
        a, b = (vc.angle_of(at[c], at[s[1]]) for c in (s[0], s[2]))
        d = (b - a) % 360
        if (d > 180) != (angles[s] < 0): a, d = b, 360 - d
        return a, d
    for s, n in angles.items():
        reach = min(vc.dist(at[s[1]], at[s[0]]), vc.dist(at[s[1]], at[s[2]]))
        r = min(30 if arms(s)[1] < 45 else 22, .45 * reach)
        el += vc.angle_label(at[s[1]], at[s[0]], at[s[2]], r=r, arcs=abs(n), reflex=n < 0)
        add(f'describe "the angle {s} is marked{" on its reflex side" if n < 0 else ""} with {abs(n)} arc(s)"', "an angle mark")

    strokes, boxes = vt.stroke_segments(el), []
    lo_x, hi_x = min(min(a[0], b[0]) for a, b, _ in strokes), max(max(a[0], b[0]) for a, b, _ in strokes)
    k = min(1.0, vt.PLATE_INNER / (hi_x - lo_x + 190))      # the widest canvas that the labels can make
    clear, apart = (vt.STROKE_PX + vt.SLACK_STROKE + .2) / k, 5 / k

    def middle(c):
        """The centre of the shape that holds point c: two triangles in one figure have two centres."""
        links = [set(s) for s in [*lines, *dashed]] + [{o, a} for o, a, _ in arcs.values()]
        shape = {c}
        while (more := shape.union(*[s for s in links if s & shape])) != shape: shape = more
        spots = [at[x] for x in shape] + [q for p, arc in arcs.items() if arc[0] in shape for q in curve[p]]
        return tuple((min(q[i] for q in spots) + max(q[i] for q in spots)) / 2 for i in (0, 1))

    def seat(glyph, ident, tries, what, big=size):
        for q in tries:
            e = vc.text(q, glyph, id=ident, size=big)
            box = vt.label_boxes([e], big)[0][1:5]
            if all(vt._seg_rect_dist(a, b, box) - w / 2 >= clear for a, b, w in strokes) and \
                    all(vt._rect_gap(box, other) >= apart for other in boxes):
                boxes.append(box)
                return el.append(e)
        raise vt.TemplateError(f"plane_figure: no clear place for {what} {glyph!r}")

    def beside(foot, nx, ny, glyph, gaps=range(0, 40, 3)):
        half = vt._label_half_along(glyph, size, nx, ny)
        return [(foot[0] + nx * (half + clear + g), foot[1] + ny * (half + clear + g)) for g in gaps]
    for s, glyph in labels.items():                          # angles first: they have the least room
        if s in angles:
            a, d = arms(s)
            v, mark = at[s[1]], 12 + 6 * abs(angles[s]) + 22
            walls = [(a1, b1) for a1, b1, _ in strokes if max(vc.dist(v, a1), vc.dist(v, b1)) > mark and min(
                vc.dist(v, a1), vc.dist(v, b1)) > 1]             # lines that end at the vertex are its own arms
            tries = []
            for t in (.5, .42, .58, .34, .66):
                for r in range(20, 200, 3):                      # never past a line: the label stays in its own angle
                    q = vc.polar(v, r, a + d * t)
                    if any(vt._seg_seg_dist(v, q, *w) < 1 for w in walls if vt._pt_seg(v, *w) > 1): break
                    if all(r < .72 * vc.dist(q, at[c]) for c in ends if c != s[1]): tries.append((r, abs(t - .5), q))
            tries = [q for _, _, q in sorted(tries)]
            seat(glyph, f"t{s}", tries, "the angle label", size - 2)
            add(f'label "{glyph}" names {s}', "the size of the angle")
    for s, glyph in labels.items():
        if s in angles:
            continue
        tries = []
        for t in (.5, .42, .58, .34, .66, .26, .74):
            if s in arcs:
                q = curve[s][round(t * (len(curve[s]) - 1))]
                n = vc.unit(at[arcs[s][0]], q)
                tries.append([beside(q, n[0] * d, n[1] * d, glyph, range(0, 13, 3)) for d in (1, -1)])
            else:
                a, b = at[s[0]], at[s[1]]
                q, n = vc.lerp(a, b, t), vc.normal(a, b)
                mid = middle(s[0])
                out = 1 if (q[0] - mid[0]) * n[0] + (q[1] - mid[1]) * n[1] >= 0 else -1
                tries.append([beside(q, n[0] * d, n[1] * d, glyph, range(0, 13, 3)) for d in (out, -out)])
        seat(glyph, f"t{s}", [q for side in (0, 1) for pair in tries for q in pair[side]], "the label")
        add(f'label "{glyph}" names {s if s not in arcs else "arc" + s}', "a length in the figure")
    for c in letters:
        q, mid = at[c], middle(c)
        away = math.degrees(math.atan2(q[1] - mid[1], q[0] - mid[0]))
        turn = [away + d for d in (0, 22, -22, 45, -45, 67, -67, 90, -90, 112, -112, 135, -135, 157, -157, 180)]
        tries = []
        for g in range(0, 16, 3):
            for d in turn:
                x, y = math.cos(math.radians(d)), math.sin(math.radians(d))
                half = vt._label_half_along(c, size, x, y)
                tries.append((q[0] + x * (half + clear * .8 + g), q[1] + y * (half + clear * .8 + g)))
        seat(c, f"t{c}", tries, "the letter")
        add(f'label "{c}" names {c}', "a point")
    for e, v in derive:
        add(f"derive {e} = {v:g}", "the arithmetic of the figure")
    used = [c for c in points if c in ends or c in letters or any(c in s for s in [*labels, *rights, *angles] if s not in arcs)
            or any(c in arc[:2] for arc in arcs.values())]
    absent = [w for w, n in (("tickMark", ticks), ("dashed", dashed), ("shaded", shade)) if not n]
    add(f"none parallelMark arrow {' '.join(absent)}", "nothing else is drawn")
    return vt.finish(kind="plane_figure", figure_id=fid, stem=stem, elements=el, anchors={c: at[c] for c in used}, points=used,
                     segments=[*lines, *dashed], claims=claims, ask=[(fid[1:], "Read the figure.")], title=title,
                     description=desc, scale=scale, budget=len(el) + 2 if len(el) > 12 else None)


# ───────────── solids (surface area and volume) ─────────────
# Heights and widths are drawn to one scale; circles and bases are flattened as in a textbook. A label text is free
# ("12 cm", "h", "?"); a plain l looks like the number 1, so it is drawn as ℓ (a figure may not mix
# maths labels with text). Each length may be labelled once, and no two labels of a figure may be the same text.
FLAT, GAP, SIZE = .27, 14, 20           # depth of a circle · clear space round a label · label size
WATER, PAINT = "#bfdbfe", "#fdba74"


_drawn = {"last": 0, "figures": []}


def _fresh(fid, views, draw):
    """Draw the solid in the first view that does not repeat an earlier figure of the same run (Q1, Q2, … in order).
    Equal balls or cones of one shape are common in a batch, and there no two figures may look the same."""
    from vdd_variation import geometry_signature, near_identical
    number = int(re.sub(r"\D", "", fid) or 0)
    if number <= _drawn["last"]:
        _drawn["figures"] = []
    _drawn["last"] = number
    first = error = None
    for view in views:
        try:
            built = draw(*view)
        except ValueError as e:
            error = error or e
            continue
        mark = geometry_signature(built.doc)
        first = first or (built, mark)
        if not any(near_identical(mark, old) or near_identical(old, mark) for old in _drawn["figures"]):
            first = built, mark
            break
    if first is None:
        raise error
    _drawn["figures"].append(first[1])
    return first[0]


class _Solid:
    def __init__(self, flat=FLAT, move=None):
        vc.reset_ids()
        self.flat, self.move = flat, move
        self.el, self.an, self.claims, self.wait, self.segments, self.used = [], {}, [], [], [], {"dashed"}
        self.gap = GAP

    def line(self, name, a, b, dashed=False, width=None):
        self.el.append(vc.line(a, b, id=name, dashed=dashed, width=width))

    def named(self, name, a, b, **kw):
        """A line between two named points, such as VO. The claim set can measure it. When a letter already stands at another
        place (two pieces with a radius each), the line is drawn without a name. Returns whether the names fit."""
        ends = dict(zip(name, (a, b)))
        if any(math.dist(self.an.get(c, at), at) > .5 for c, at in ends.items()):
            self.line(f"{name}{len(self.el)}", a, b, **kw)
            return False
        if name not in self.segments:
            self.an.update(ends)
            self.segments.append(name)
            self.line(name, a, b, **kw)
        return True

    def ellipse(self, name, c, rx, a0, a1, dashed=False, flat=None):
        flat = self.flat if flat is None else flat
        n = max(8, round(abs(a1 - a0) / 6))
        pts = [(c[0] + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                c[1] + rx * flat * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
        self.el.append(vc.polyline(pts, id=name, dashed=dashed))
        return pts

    def shade(self, pts, colour):
        self.used.add("shaded")
        self.el.insert(0, {**vc.polygon(pts, fill=colour, stroke_width=0, id=f"fill{len(self.el)}")})

    def right(self, v, a, b):
        self.used.add("angleMark")
        self.el += vc.right_angle_mark(v, a, b, r=11)

    def label(self, text, a, b, way, beside=True, ts=(.5, .42, .58, .34, .66, .26, .74, .18, .82)):
        """Name the length a-b. `way` = the direction in which free space is looked for."""
        if text is not None:
            self.wait.append(("ℓ" if text == "l" else str(text), a, b, way, beside, ts))

    def bar(self, text, a, b, off):
        """A measuring bar outside the solid, `off` units away from a-b (to the right of a→b when positive)."""
        if text is None:
            return
        nx, ny = vc.normal(a, b)
        p, q = (a[0] + nx * off, a[1] + ny * off), (b[0] + nx * off, b[1] + ny * off)
        k = len(self.el)
        self.line(f"bar{k}", p, q, width=1.2)
        for i, e in enumerate((p, q)):
            self.line(f"bar{k}e{i}", (e[0] - nx * 6, e[1] - ny * 6), (e[0] + nx * 6, e[1] + ny * 6), width=1.2)
        s = 1 if off > 0 else -1
        self.label(text, p, q, (nx * s, ny * s))

    def _free(self, box, taken):
        from vdd_templates import _rect_gap, _seg_rect_dist, stroke_segments
        return (all(_seg_rect_dist(p, q, box) - w / 2 >= self.gap for p, q, w in stroke_segments(self.el))
                and all(_rect_gap(box, t) >= self.gap for t in taken))

    @staticmethod
    def _box(text, x, y):
        from vdd_templates import label_boxes
        return label_boxes([vc.text((x, y), text, size=SIZE)])[0][1:]

    def _place(self, text, a, b, way, beside, ts, taken):
        x0, y0, x1, y1 = self._box(text, 0, 0)
        w, h = x1 - x0, 2 * max(-y0, y1)
        unit = math.hypot(*way)
        ux, uy = way[0] / unit, way[1] / unit
        push = abs(ux) * w / 2 + abs(uy) * h / 2
        box = lambda x, y: self._box(text, x, y)
        if beside:
            nx, ny = vc.normal(a, b)
            if nx * ux + ny * uy < 0:
                nx, ny = -nx, -ny
            for sign in (1, -1):                    # right beside the line, first on the wanted side
                for t in ts:
                    m = vc.lerp(a, b, t)
                    for extra in (1, 4, 8):
                        d = abs(nx) * w / 2 + abs(ny) * h / 2 + self.gap + extra
                        c = (m[0] + sign * nx * d, m[1] + sign * ny * d)
                        if self._free(box(*c), taken):
                            return c, m
        from vdd_templates import _seg_rect_dist
        for t in ts:                                # a thin pointer from the line to free space outside
            m = vc.lerp(a, b, t)
            for far in range(10, 330, 5):
                end = (m[0] + ux * far, m[1] + uy * far)
                c = (end[0] + ux * (push + self.gap + 2), end[1] + uy * (push + self.gap + 2))
                if self._free(box(*c), taken) and self._outside(m, (ux, uy), far) and all(_seg_rect_dist(m, end, q) >= self.gap for q in taken):
                    k = len(self.el)
                    self.line(f"ptr{k}", m, end, width=1)
                    self.el.append(vc.dot(m, 2.6, id=f"dot{k}"))
                    return c, end
        raise ValueError(f"no room for the label {text!r}")

    def _outside(self, m, u, far):
        """True when nothing is drawn further along the pointer, so that its end is outside the solid."""
        from vdd_templates import _seg_rect_dist, stroke_segments
        e = (m[0] + u[0] * (far - 6), m[1] + u[1] * (far - 6))
        z = (m[0] + u[0] * 900, m[1] + u[1] * 900)
        box = (min(e[0], z[0]), min(e[1], z[1]), max(e[0], z[0]) + .1, max(e[1], z[1]) + .1)
        if min(box[2] - box[0], box[3] - box[1]) > 1:       # a slanting pointer: try a few points on it
            return all(self._free((x - 4, y - 4, x + 4, y + 4), []) for x, y in
                       ((m[0] + u[0] * (far + d), m[1] + u[1] * (far + d)) for d in (18, 30, 45, 70)))
        return all(_seg_rect_dist(p, q, box) > 0 for p, q, _ in stroke_segments(self.el))

    def built(self, *args, **kw):
        """Place the labels and finish. A wide figure is shown smaller, so it gets more space round its labels."""
        if self.move:                               # the same drawing mirrored: points and directions change together
            go = self.move
            self.el, self.an = [_moved(e, go) for e in self.el], {n: go(p) for n, p in self.an.items()}
            self.wait = [(t, go(a), go(b), go(way), beside, ts) for t, a, b, way, beside, ts in self.wait]
        el, an, claims = self.el, self.an, self.claims
        for gap in (GAP, GAP + 3, GAP + 6):
            self.gap, self.el, self.an, self.claims = gap, list(el), dict(an), list(claims)
            try:
                return self._built(*args, **kw)
            except ValueError:
                if gap == GAP + 6:
                    raise

    def _built(self, kind, fid, stem, what, title, desc, scale="to scale"):
        taken = []
        for i, (text, a, b, way, beside, ts) in enumerate(self.wait, 1):
            (x, y), at = self._place(text, a, b, way, beside, ts, taken)
            taken.append(self._box(text, x, y))
            self.el.append(vc.text((x, y), text, size=SIZE, id=f"lab{i}"))
            self.an[f"L{i}"] = at
            self.claims.append((f'label "{text}" names L{i}', "inferred", "the measured length"))
        absent = [m for m in ("tickMark", "parallelMark", "angleMark", "arrow", "dashed", "shaded") if m not in self.used]
        self.claims += [(f'describe "{what}; hidden lines are dashed"', "inferred", "the solid"),
                        ("derive 1 * 1 = 1", "inferred", "one scale for widths and heights"),
                        ("none " + " ".join(absent), "inferred", "plain lines and labels only")]
        from vdd_templates import finish
        return finish(kind=kind, figure_id=fid, stem=stem, elements=self.el, anchors=self.an, points=list(self.an),
                      segments=self.segments, claims=self.claims, ask=[(fid[1:], "Read the lengths in the figure.")],
                      title=title, description=desc, scale=scale, budget=max(34, len(self.el) + 2))

    def ratio(self, stem, p, q, u, v):
        """Claim a drawn proportion, when both numbers stand in the stem."""
        found = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", stem)}
        if u in found and v in found:
            self.claims.append((f"ratio len {p} / len {q} = {u / v:.4f}", "stem", "the two lengths"))


def _moved(e, go):
    """A drawn element with every point sent through `go`."""
    return {k: ([go(p) for p in v] if k == "points" else go(v) if k in ("at", "center", "vertex", "from", "to") else v) for k, v in e.items()}


MIRROR = lambda p: (-p[0], p[1])
SWAP = lambda p: (p[1], p[0])


def round_solid(fid, stem, parts, labels, title, desc, paint=None, water=None):
    """A solid of revolution, built from the bottom to the top.

    parts: ("cone", r, h) point up · ("cup", r, h) cone with the point down, open on top · ("cylinder", r, h) ·
           ("dome", r) and ("bowl", r) half spheres, flat side down or up · ("sphere", r) ·
           ("drilled", r, h, inner, depth) cylinder with a cone-shaped hole from the top · ("tin", r, h) cylinder with the ball
           that just fits into it (h = 2r) · ("shell", r, inner) bowl with a thick wall · ("gap", size) to draw two pieces apart,
           one above the other · ("beside", size) the same, but the next piece stands on the right, on the same floor
    labels: {name: text} with r, d, h, l (add the number of the part, from 0, when it is not the only or first
           one: "h1"), R (inner radius of a shell or hole), H = total height, depth = `paint`, `water` or a drilled hole.
    paint: coloured top part of a sphere or dome, measured down from the top · water: depth of water in a cup or a cylinder; with a painted
    sphere, any value draws the water line on which the painted part floats."""
    arms = (-52, -20, -75, -36, -64, -8, -88, -44, -28) if any(p[0] == "sphere" for p in parts) else (-52,)
    views = [(flat, move, arm) for arm in arms for flat in (FLAT, .19, .35) for move in (None, MIRROR)]
    return _fresh(fid, views, lambda *view: _round_solid(fid, stem, parts, labels, title, desc, paint, water, *view))


def _round_solid(fid, stem, parts, labels, title, desc, paint, water, flat, move, arm):
    f = _Solid(flat, move)
    tall = {"dome": lambda p: p[1], "bowl": lambda p: p[1], "shell": lambda p: p[1], "sphere": lambda p: 2 * p[1], "gap": lambda p: p[1], "beside": lambda p: 0}
    heights = [tall[p[0]](p) if p[0] in tall else p[2] for p in parts]
    wide = max(p[1] for p in parts if p[0] not in ("gap", "beside"))
    groups = [[]]                                       # the pieces that stand side by side, as lists of part numbers
    for i, p in enumerate(parts):
        groups.append([]) if p[0] == "beside" else groups[-1].append(i)
    breadth = [2 * max(parts[i][1] for i in g if parts[i][0] != "gap") for g in groups]
    spaces = [p[1] for p in parts if p[0] == "beside"]
    k = min(105 / wide, 235 / max(sum(heights[i] for i in g) for g in groups), 260 / (sum(breadth) + sum(spaces)) if spaces else 999)
    names = {"cone": "a cone", "cup": "an open cone with its point down", "cylinder": "a cylinder", "drilled": "a cylinder with a cone-shaped hole",
             "tin": "a cylinder with a ball that just fits", "dome": "a half sphere",
             "bowl": "a half sphere with its flat side up", "sphere": "a sphere", "shell": "an open half sphere with a thick wall",
             "gap": "a space between two pieces", "beside": "a space to the next piece on the right"}
    get = lambda n, i: labels.get(f"{n}{i}", labels.get(n) if i == first else None)
    first = next(i for i, p in enumerate(parts) if p[0] not in ("gap", "beside"))
    if any(p[0] in ("cone", "cup") and p[2] < .3 * p[1] for p in parts):
        raise ValueError("round_solid: a cone is too flat to draw (height below 0.3 of the radius)")
    y, bars, done, start = 0.0, [], 0, (0, 0, 0)

    def move_piece():
        """Put the finished piece at its place in the row. Its height label must look outward, so some pieces are mirrored."""
        x = k * (sum(breadth[:done]) + sum(spaces[:done]) + breadth[done] / 2)
        out = 1 if done == len(groups) - 1 else -1
        turn = out * (1 if parts[groups[done][0]][0] in ("cylinder", "drilled") else -1)
        go = lambda p: (turn * p[0] + x, p[1])
        f.el[start[0]:] = [_moved(e, go) for e in f.el[start[0]:]]
        f.an.update({n: go(f.an[n]) for n in list(f.an)[start[1]:]})
        f.wait[start[2]:] = [(t, go(a), go(b), (turn * way[0], way[1]), *more) for t, a, b, way, *more in f.wait[start[2]:]]

    for i, (p, high) in enumerate(zip(parts, heights)):
        what, r, h = p[0], p[1] * k, high * k
        if what == "beside":
            for text, a, b, off in bars:
                f.bar(text, a, b, off)
            move_piece()
            y, bars, done, start = 0.0, [], done + 1, (len(f.el), len(f.an), len(f.wait))
            continue
        below = parts[i - 1][0] if i and parts[i - 1][0] != "beside" else None
        above = parts[i + 1][0] if i + 1 < len(parts) and parts[i + 1][0] != "beside" else None
        open_top, free_floor = above in (None, "gap"), below in (None, "gap")
        r_txt, d_txt, h_txt, l_txt = (get(n, i) for n in "rdhl")
        top, o = y - h, (0.0, y)
        if what == "gap":
            y = top
            continue
        if what in ("cone", "cylinder", "drilled", "tin", "dome"):             # a flat side at the bottom, its back half hidden
            f.ellipse(f"front{i}", o, r, 0, 180)
            f.ellipse(f"back{i}", o, r, 180, 360, dashed=True)
        if what == "cone":
            s = flat * r / h                        # where the side touches the base circle
            t = (r * math.sqrt(1 - s * s), y - flat * r * s)
            V = (0.0, top)
            f.line(f"sideL{i}", (-t[0], t[1]), V)
            f.line(f"sideR{i}", t, V)
            f.label(l_txt, V, t, (1, -.4))
            if h_txt is not None or (r_txt is not None and l_txt is not None):
                axis, foot = ("VP", "PS") if below == "cylinder" else ("VO", "OR")
                own = [f.named(axis, V, o, dashed=True), f.named(foot, o, (r, y), dashed=True)]
                f.right(o, V, (r, y))
                if all(own):
                    f.ratio(stem, axis, foot, p[2], p[1])
            elif r_txt is not None:
                f.named("OR", o, (r, y), dashed=True)
            f.label(h_txt, V, o, (-1, 0))
            f.label(r_txt, o, (r, y), (0, 1) if free_floor else (.5, 1), beside=False)
            bars.append((d_txt, (-r, y + flat * r), (r, y + flat * r), 14))
        elif what == "cup":
            V, c = (0.0, y), (0.0, top)
            s = flat * r / h
            t = (r * math.sqrt(1 - s * s), top + flat * r * s)
            f.ellipse(f"rim{i}", c, r, 0, 360)
            f.line(f"sideL{i}", (-t[0], t[1]), V)
            f.line(f"sideR{i}", t, V)
            if water:
                q = water / p[2]
                m = (0.0, y - h * q)
                e = f.ellipse(f"wfront{i}", m, r * q, 0, 180)
                f.ellipse(f"wback{i}", m, r * q, 180, 360, dashed=True)
                f.shade([*e, V], WATER)
                bars.append((labels.get("depth"), (-r, y), (-r, y - h * q), -16))
            if r_txt is not None:
                f.named("OR", c, (r, top), dashed=True)
            f.label(r_txt, c, (r, top), (0, -1), beside=False)
            if water:
                bars.append((h_txt, (r, y), (r, top), 16))
            elif h_txt is not None:
                f.named("VO", V, c, dashed=True)
                f.label(h_txt, V, c, (-1, 0))
            f.label(l_txt, V, t, (1, .4))
        elif what in ("cylinder", "drilled", "tin"):
            f.line(f"wallL{i}", (-r, y), (-r, top))
            f.line(f"wallR{i}", (r, y), (r, top))
            if open_top or (parts[i + 1][1] * k < r - 1):
                f.ellipse(f"rim{i}", (0.0, top), r, 0, 360)
            f.label(h_txt, (r, y), (r, top), (1, 0))
            if what == "cylinder" and water:
                m = (0.0, y - water * k)
                low = f.ellipse(f"wfloor{i}", o, r, 0, 180)
                f.el.pop()                              # the floor is drawn already; only its points are needed
                f.shade(f.ellipse(f"wfront{i}", m, r, 0, 180) + low[::-1], WATER)
                f.ellipse(f"wback{i}", m, r, 180, 360, dashed=True)
            if what == "tin":
                f.el.append(vc.circle((0.0, y - h / 2), r, id=f"ball{i}"))
                f.ellipse(f"ballf{i}", (0.0, y - h / 2), r, 0, 180)
                f.ellipse(f"ballb{i}", (0.0, y - h / 2), r, 180, 360, dashed=True)
            elif what == "drilled":
                c, tip, q = (0.0, top), (0.0, top + p[4] * k), p[3] * k
                f.ellipse(f"hole{i}", c, q, 0, 360)
                for side, x in (("L", -q), ("R", q)):
                    f.line(f"hole{side}{i}", (x, top), tip, dashed=True)
                f.named("QT", c, (q, top), dashed=True)
                f.label(labels.get("R"), c, (q, top), (0, -1), beside=False)
                f.line(f"deep{i}", c, tip, dashed=True)
                f.label(labels.get("depth"), c, tip, (-1, 0), beside=False, ts=(.5, .42, .6, .7))
            if r_txt is not None:
                f.named("OR", o, (r, y), dashed=True)
                f.label(r_txt, o, (r, y), (0, 1), beside=False)
            bars.append((d_txt, (-r, y + flat * r), (r, y + flat * r), 14))
        elif what == "dome":
            f.ellipse(f"body{i}", o, r, 180, 360, flat=1)
            if r_txt is not None:
                f.named("OR", o, (r, y), dashed=True)
                f.label(r_txt, o, (r, y), (0, 1) if free_floor else (1, -.3), beside=False)
            bars.append((d_txt, (-r, y + flat * r), (r, y + flat * r), 14))
        elif what in ("bowl", "shell"):
            c = (0.0, top)
            f.ellipse(f"body{i}", c, r, 0, 180, flat=1)
            if open_top:
                rim = f.ellipse(f"rim{i}", c, r, 0, 360)
            if what == "shell":
                inner = p[2] * k
                hole = f.ellipse(f"hole{i}", c, inner, 0, 360)
                f.ellipse(f"inside{i}", c, inner, 0, 180, dashed=True, flat=1)
                f.shade(rim + hole[::-1], PAINT)
                f.named("OR", c, (r, top), dashed=True)
                f.named("OS", c, (-inner, top), dashed=True)
                f.el.append(vc.dot(c, 3, id=f"cen{i}"))
                f.ratio(stem, "OR", "OS", p[1], p[2])
                f.label(labels.get("R"), c, (-inner, top), (0, -1), beside=False)
                f.label(r_txt, c, (r, top), (0, -1), beside=False)
            elif r_txt is not None:
                f.named("OR", c, (r, top), dashed=True)
                f.label(r_txt, c, (r, top), (0, -1) if above is None else (.6, 1), beside=False)
            bars.append((d_txt, (-r, top - flat * r), (r, top - flat * r), -14) if open_top else (d_txt, (-r, y), (r, y), 14))
        elif what == "sphere":
            c = (0.0, y - r)
            f.el.append(vc.circle(c, r, id=f"body{i}"))
            if paint:
                up = r - paint * k
                q = math.sqrt(r * r - up * up)
                cut = f.ellipse(f"cut{i}", (0.0, c[1] - up), q, 0, 180)
                f.ellipse(f"cutb{i}", (0.0, c[1] - up), q, 180, 360, dashed=True)
                a = math.degrees(math.asin(up / r))
                arc = [(c[0] + r * math.cos(math.radians(t)), c[1] - r * math.sin(math.radians(t)))
                       for t in [180 - a - (180 - 2 * a) * j / 40 for j in range(41)]]
                f.shade(arc + cut, PAINT)
                if water:                                   # the ball floats: the water line goes on at both sides
                    for side, x in (("L", -1), ("R", 1)):
                        f.line(f"water{side}", (x * q, c[1] - up), (x * (r + 44), c[1] - up))
                bars.append((labels.get("depth"), (-r, c[1] - up), (-r, top), -16))
                if r_txt is not None:
                    f.named("OR", c, (r, c[1]), dashed=True)
                    f.el.append(vc.dot(c, 2.6, id=f"mid{i}"))
                    f.label(r_txt, c, (r, c[1]), (0, 1))
            else:
                f.ellipse(f"mid{i}", c, r, 0, 180)
                f.ellipse(f"midb{i}", c, r, 180, 360, dashed=True)
                if r_txt is not None:
                    e = vc.polar(c, r, arm)
                    f.named("OR", c, e, dashed=True)
                    f.el.append(vc.dot(c, 2.6, id=f"cen{i}"))
                    f.label(r_txt, c, e, (-1, 0))
            bars.append((d_txt, (-r, y), (r, y), 14))
        y = top
    if labels.get("H") is not None:
        bars.append((labels["H"], (-wide * k, 0.0), (-wide * k, y), -18))
    for text, a, b, off in bars:
        f.bar(text, a, b, off)
    if spaces:
        move_piece()
    shown = " with ".join(names[p[0]] + (f" (radius {p[1]:g})" if p[0] not in ("gap", "beside") else "") for p in parts)
    return f.built("round_solid", fid, stem, shown, title, desc)


def square_pyramid(fid, stem, a, h, labels, title, desc, turned=False, boxed=False):
    """A right pyramid on a square base with side a and height h, seen from the front and the right.
    labels: a, h, l (height of a side face, to the middle of an edge), e (slant edge). V, O, M, B, C are the drawn points.
    turned: the open square on top and the apex below, as for a mould. boxed: inside the cuboid with the same base and height."""
    views = [(way, move) for way in ((.42, .30), (.30, .38), (.54, .24)) for move in (None, MIRROR)]
    return _fresh(fid, views, lambda *view: _square_pyramid(fid, stem, a, h, labels, title, desc, turned, boxed, *view))


def _square_pyramid(fid, stem, a, h, labels, title, desc, turned, boxed, way, move):
    f = _Solid(move=move)
    dx, dy = way
    k = min(225 / (a * (1 + dx)), 215 / (h + a * dy / 2))
    if h < .4 * a:
        raise ValueError("square_pyramid: the height is less than 0.4 of the side, so the hidden edges would show")
    s = a * k
    A, B = (0.0, 0.0), (s, 0.0)
    C, D = (s + s * dx, -s * dy), (s * dx, -s * dy)
    O, M = ((A[0] + C[0]) / 2, (A[1] + C[1]) / 2), ((B[0] + C[0]) / 2, (B[1] + C[1]) / 2)
    V = (O[0], O[1] + (h * k if turned else -h * k))
    f.named("AB", A, B)
    for name, p, q in (("BC", B, C), ("VA", V, A), ("VB", V, B), ("VC", V, C)):
        f.named(name, p, q)
    for name, p, q in (("CD", C, D), ("DA", D, A)):
        f.named(name, p, q, dashed=not turned)
    if turned:                                      # the back edge is seen through the opening, then the front face hides it
        if (1 + dx) * (h * k - s * dy / 2) <= 1.1 * (1 - dx) * (h * k + s * dy / 2):
            raise ValueError("square_pyramid: too flat to draw turned over in this view")
        P = vc.lerp(D, V, s * dy / (s * dy / 2 + h * k))
        f.line("VDin", D, P)
        f.line("VDout", P, V, dashed=True)
    else:
        f.named("VD", V, D, dashed=True)
    if boxed:
        up = [(x, y - h * k) for x, y in (A, B, C, D)]
        for i, (low, high) in enumerate(zip((A, B, C, D), up)):
            f.line(f"wall{i}", low, high, dashed=i == 3, width=1.4)
            f.line(f"lid{i}", high, up[(i + 1) % 4], width=1.4)
    if "h" in labels:
        f.named("VO", V, O, dashed=True)
        f.named("OM", O, M, dashed=True)
        f.right(O, V, M)
        f.label(labels["h"], V, O, (-1, 0))
    if "l" in labels:
        f.named("VM", V, M)
        f.label(labels["l"], V, M, (1, 0), beside=False, ts=(.5, .58, .42, .34))
    f.label(labels.get("e"), V, A, (-1, -.5))
    f.label(labels.get("a"), *((C, D, (0, -1)) if turned else (A, B, (0, 1))))
    f.ratio(stem, "VO", "AB", h, a) if "h" in labels else None
    what = "a right pyramid on a square base" + (", turned over, with its open square on top" if turned else ", inside a cuboid of the same base and height" if boxed else "")
    return f.built("square_pyramid", fid, stem, what, title, desc)


def pyramid_net(fid, stem, a, l, labels, title, desc):
    """The net of a right square pyramid: a square with side a and four triangles of height l, to scale.
    labels: a, l, w (the whole width, a + 2l)."""
    return _fresh(fid, [(m,) for m in (None, MIRROR, SWAP, lambda p: (p[1], -p[0]))], lambda move: _pyramid_net(fid, stem, a, l, labels, title, desc, move))


def _pyramid_net(fid, stem, a, l, labels, title, desc, move):
    f = _Solid(move=move)
    f.used.discard("dashed")
    k = 270 / (a + 2 * l)
    s, t = a * k, l * k
    A, B, C, D = (0.0, 0.0), (s, 0.0), (s, s), (0.0, s)
    tips = {"E": (s / 2, -t), "F": (s + t, s / 2), "G": (s / 2, s + t), "H": (-t, s / 2)}
    for name, p, q in (("AB", A, B), ("BC", B, C), ("CD", C, D), ("DA", D, A)):
        f.named(name, p, q)
    for name, p, q in (("E", A, B), ("F", B, C), ("G", C, D), ("H", D, A)):
        f.an[name] = tips[name]
        for c, z in (("ABCD"[[A, B, C, D].index(p)], p), ("ABCD"[[A, B, C, D].index(q)], q)):
            f.named(name + c, tips[name], z)
    if "l" in labels:
        f.used.add("dashed")
        f.named("FM", tips["F"], (s, s / 2), dashed=True)
        f.right((s, s / 2), tips["F"], B)
        f.label(labels["l"], tips["F"], (s, s / 2), (0, -1), ts=(.72, .8, .64, .56, .5))
    roomy = s > 3.5 * SIZE + 2 * GAP          # inside the square, or else pointed at from the corner of the net
    f.label(labels.get("a"), *((A, B, (0, 1)) if roomy else (B, C, (1, 1))), beside=roomy, ts=(.5,) if roomy else (.72, .8, .6))
    f.bar(labels.get("w"), (s + t, s / 2), (-t, s / 2), s / 2 + t + 16) if "w" in labels else None
    f.ratio(stem, "FM", "AB", l, a) if "l" in labels else None
    return f.built("pyramid_net", fid, stem, "the net of a square pyramid, one square and four equal triangles", title, desc)


def paper_sector(fid, stem, radius, angle, labels, title, desc):
    """A sector of a circle, to scale. labels: l = its radius, angle = text inside the angle, arc = text at the curved edge."""
    if not 60 <= angle <= 300:
        raise ValueError("paper_sector: use an angle from 60 to 300 degrees, so that the labels fit")
    return _fresh(fid, [(t,) for t in (0, 25, -25, 50, -50, 90, -90, 180)], lambda turn: _paper_sector(fid, stem, radius, angle, labels, title, desc, turn))


def _paper_sector(fid, stem, radius, angle, labels, title, desc, turn):
    f = _Solid()
    f.used.discard("dashed")
    R = 150 if angle <= 180 else 140
    up = turn - 90
    a0, a1 = up - angle / 2, up + angle / 2
    C = (0.0, 0.0)
    P, Q = vc.polar(C, R, a0), vc.polar(C, R, a1)
    f.named("CP", C, P)
    f.named("CQ", C, Q)
    f.el.append(vc.arc(C, R, a0, a1, id="edge"))
    if labels.get("angle"):
        f.used.add("angleMark")
        wide = angle > 90                               # a wide angle: our own text close to the arc, or it floats too far away
        f.el += vc.angle_label(C, P, Q, r=24, label=None if wide else labels["angle"], reflex=angle > 180)
        if wide:
            bx, by = vc.polar((0, 0), 1, up)
            d = 24 + 12 + 20 * abs(bx) + 9 * abs(by)
            f.el.append(vc.text((bx * d, by * d), labels["angle"]))
        f.claims.append((f'label "{labels["angle"]}" names C', "inferred", "the angle of the sector"))
    out = a1 + (90 if angle <= 180 else -90)            # in a large sector the text goes inside: in the gap it would seem to name the gap
    f.label(labels.get("l"), C, Q, (math.cos(math.radians(out)), math.sin(math.radians(out))), ts=(.7, .62, .8, .55) if angle <= 180 else (.6, .52, .44, .36, .28, .2, .12))
    f.label(labels.get("arc"), vc.polar(C, R, up - 3), vc.polar(C, R, up + 3), vc.polar((0, 0), 1, up), ts=(.5,))
    return f.built("paper_sector", fid, stem, f"a sector of a circle with an angle of {angle:g} degrees", title, desc)


def _sticks(el, pairs):
    """Each stick is a little shorter than its side, so that a student can count them one by one."""
    for a, b in pairs:
        el.append(vc.line(vc.lerp(a, b, .07), vc.lerp(a, b, .93), width=3))


def _outline(e):
    """Points along one drawn element, to find what lies at a given height."""
    if "points" not in e: return [(e["center"][0] - 8, e["center"][1])]
    pts = e["points"] + (e["points"][:1] if e["type"] == "polygon" else [])
    return [(a[0] + (b[0] - a[0]) * t / 20, a[1] + (b[1] - a[1]) * t / 20) for a, b in zip(pts, pts[1:]) for t in range(21)]


def growing_shapes(fid, stem, kind, size, extra, title, desc, letter=""):
    """Shapes 1, 2 and 3 of a pattern that grows by the same number each time.

    kind      size                         items in shape n
    chain     sides of a polygon (3-6)     (size - 1) * n + 1 + extra sticks, neighbours share one stick
    fence     rails in one panel           (size + 1) * n + 1 + extra sticks
    columns   dots in one column           size * n + extra dots; the extra dots are hollow
    arms      arms round one middle dot    size * n + 1 dots (size 2-4, extra 0)
    tables    seats on one long side       2 * size * n + 2 seats"""
    vc.reset_ids()
    el, y, across, counts, u = [], 0.0, 0.0, [], 44
    for n in (1, 2, 3):
        new, ring = [], lambda x, yy, fill=vc.INK: new.append(vc.circle((x, yy), 6, fill=fill))
        if kind == "chain":
            h, sticks, low = u, [], lambda a, b: sticks.append((a, b))
            if size == 3:
                h = u * .87
                pts = [(u / 2 * i, h if i % 2 == 0 else 0) for i in range(n + 2)]
                for a, b in zip(pts, pts[1:]): low(a, b)
                for a, b in zip(pts, pts[2:]): low(a, b)
                ends = [(pts[0], (-u, h)), (pts[0], (-u * .87, h - u / 2))]
            else:
                w, t = {4: (u, 0), 5: (u, u * .6), 6: (u * 1.73, u / 2)}[size]
                h = u + t + (t if size == 6 else 0)
                for i in range(n + 1): low((w * i, t), (w * i, t + u))
                for i in range(n):
                    a, m, b = w * i, w * (i + .5), w * (i + 1)
                    if size == 4: low((a, 0), (b, 0))
                    else: low((a, t), (m, 0)); low((m, 0), (b, t))
                    if size == 6: low((a, t + u), (m, h)); low((m, h), (b, t + u))
                    else: low((a, t + u), (b, t + u))
                ends = [((0, t), (-u * .8, t - u * .5 if t else -u * .1)), ((0, t + u), (-u * .9, t + u))]
            for a, b in ends[:extra]: low(a, b)
            _sticks(new, sticks)
            count = (size - 1) * n + 1 + extra
        elif kind == "fence":
            h, sticks, gap = u * 1.1, [], u * 1.1 / (size + 1)
            sticks += [((u * i, 0), (u * i, h)) for i in range(n + 1)]
            sticks += [((u * i, gap * (r + 1)), (u * (i + 1), gap * (r + 1))) for i in range(n) for r in range(size)]
            sticks += [((0, 0), (-u * .8, h * .1)), ((0, h), (-u * .8, h * .9))][:extra]
            _sticks(new, sticks)
            count = (size + 1) * n + 1 + extra
        elif kind == "columns":
            g, rows = 22, max(size, min(extra, 5))
            h = g * (rows - 1)
            for k in range(extra): ring(-g * (1.4 + k // 5), h - g * (k % 5), "#ffffff")
            for i in range(n):
                for r in range(size): ring(g * i, h - g * r)
            count = size * n + extra
        elif kind == "arms":
            g, ways = 22, [(1, 0), (0, 1), (-1, 0), (0, -1)][:size]
            up, down = (n if size == 4 else 0), n
            h = g * (up + down)
            ring(g * 3, g * up)
            for dx, dy in ways:
                for k in range(1, n + 1): ring(g * (3 + dx * k), g * (up + dy * k))
            count = size * n + 1
        else:
            w, h, s = 26 * size + 12, 82, 13
            for i in range(n):
                new.append(vc.polygon([(w * i, 24), (w * (i + 1), 24), (w * (i + 1), 58), (w * i, 58)]))
                for k in range(size):
                    for yy in (8, 74): new.append(vc.circle((w * i + 6 + s + 26 * k, yy), 8))
            new += [vc.circle((-15, 41), 8), vc.circle((w * n + 15, 41), 8)]
            count = 2 * size * n + 2
        edge = [q for e in new for q in _outline(e)]
        left = min(x for x, _ in edge) - 26               # the number moves right until it stands just beside the shape
        while min(math.hypot(x - left, yy - h / 2) for x, yy in edge) > 26: left += 1
        if kind in ("columns", "arms"):              # narrow shapes stand side by side, on one line
            xs = [e["center"][0] for e in new]
            el += [_move(e, across - min(xs), -h) for e in new] + [vc.text((across + (max(xs) - min(xs)) / 2, 34), f"{letter}{n}", size=20)]
            across += max(xs) - min(xs) + 44
        else:
            el += [_move(e, 0, y) for e in new] + [vc.text((left, y + h / 2), f"{letter}{n}", size=20)]
            y += h + 40
        counts.append(count)
    claims = [(f'label "{letter}{n}" names stage{n}', "stem", "the number of the shape") for n in (1, 2, 3)]
    claims += [(f'describe "shapes 1, 2 and 3 have {counts[0]}, {counts[1]} and {counts[2]} items"', "inferred", "counted from the drawing code"),
               (f"derive {counts[1]} - {counts[0]} = {counts[1] - counts[0]}", "inferred", "the same number is added each time"),
               ("none tickMark parallelMark arrow dashed shaded", "inferred", "only the shapes and their numbers")]
    from vdd_templates import finish
    return finish(kind="growing_shapes", figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], "Count the items in the shapes.")], title=title, description=desc, scale="the count is the content", budget=len(el) + 2)


def _move(e, x, y):
    """The same element, moved by x and y."""
    e = dict(e)
    if "points" in e: e["points"] = [[a + x, b + y] for a, b in e["points"]]
    if "center" in e: e["center"] = [e["center"][0] + x, e["center"][1] + y]
    return e


def number_boxes(fid, stem, cells, title, desc, gap=10):
    """A sequence in a row of boxes. A cell is a number, or text such as "?" for a hidden number.
    At least two boxes next to each other must show numbers. `gap=0` draws a strip."""
    vc.reset_ids()
    w, h, el = 64, 56, []
    for i, v in enumerate(cells):
        x = i * (w + gap)
        el += [vc.polygon([(x, 0), (x + w, 0), (x + w, h), (x, h)]), {**vc.math_label((x + w / 2, h / 2), str(v)), "fontSize": 20}]
    a, b = next((a, b) for a, b in zip(cells, cells[1:]) if not isinstance(a, str) and not isinstance(b, str))
    claims = [(f"derive {b} - ({a}) = {b - a}", "inferred", "the step between two boxes that show numbers"), (f'describe "the boxes from left to right: {" ; ".join(map(str, cells))}"', "inferred", "every number drawn"),
              ("none tickMark parallelMark arrow dashed shaded", "inferred", "only boxes and numbers")]
    from vdd_templates import finish
    return finish(kind="number_boxes", figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], "Read the numbers in the boxes.")], title=title, description=desc, scale="not to scale", budget=len(el) + 2)


def _plain(kind, fid, stem, el, claims, title, desc, ask):
    """Finish a drawing that is only numbers and plain shapes."""
    from vdd_templates import finish
    claims = claims + [("none tickMark parallelMark arrow dashed shaded", "inferred", "only plain shapes and numbers")]
    return finish(kind=kind, figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], ask)], title=title, description=desc, scale="not to scale", budget=len(el) + 2)


def on_off_row(fid, stem, bits, title, desc, values=True):
    """A row of lamps for a base two number: a full circle is 1 and an empty circle is 0. `values` writes the place values below."""
    vc.reset_ids()
    el, gap = [], 58
    for i, b in enumerate(bits):
        el.append(vc.circle((gap * i, 0), 17, fill=vc.INK if b else "#ffffff"))
        if values: el.append({**vc.math_label((gap * i, 48), str(2 ** (len(bits) - 1 - i))), "fontSize": 20})
    shown = " ".join(str(2 ** (len(bits) - 1 - i)) for i in range(len(bits))) if values else "none"
    total = sum(2 ** (len(bits) - 1 - i) for i, b in enumerate(bits) if b)
    claims = [(f'describe "from left to right, full or empty: {" ".join("full" if b else "empty" for b in bits)}"', "stem", "every lamp drawn"), (f'describe "values written below, from left to right: {shown}"', "stem", "the place values")]
    claims += [(f"derive {total} * 1 = {total}", "inferred", "the place values of the full circles, added")]
    return _plain("on_off_row", fid, stem, el, claims, title, desc, "Read the row of lamps.")


def remainder_ladder(fid, stem, number, title, desc, base=2, hide=()):
    """Repeated division down to quotient 0, with the remainders on the right. `hide` = places (0 = first) whose remainder is '?'."""
    vc.reset_ids()
    rows, x = [(number, "")], number
    while x: rows.append((x // base, x % base)); x //= base
    h, el, n = 45, [], len(rows)
    for i, (q, r) in enumerate(rows):
        y = h * (i + .5)
        if i < n - 1: el.append({**vc.math_label((20, y), str(base)), "fontSize": 20})
        el.append({**vc.math_label((98, y), str(q)), "fontSize": 20})
        if i: el += [{**vc.math_label((200, y), "?" if i - 1 in hide else str(r)), "fontSize": 20}, vc.line((44, h * i), (236, h * i))]
    el += [vc.line((44, 0), (44, h * (n - 1))), vc.line((164, h), (164, h * n))]
    claims = [(f"derive {base} * {b} + {r} = {a}", "inferred", "one division step") for (a, _), (b, r) in zip(rows, rows[1:])]
    shown = " ; ".join(f"{q} {'?' if i - 1 in hide else r}".strip() for i, (q, r) in enumerate(rows))
    claims.append((f'describe "each row, quotient then remainder: {shown}"', "inferred", "every number drawn"))
    return _plain("remainder_ladder", fid, stem, el, claims, title, desc, "Read the division.")


def column_work(fid, stem, rows, answer, sign, title, desc, base=2):
    """An addition or subtraction on squared paper. Rows are strings of digits; a capital letter is a hidden digit in a filled square.
    `answer` = the row below the line, or None for an empty row to fill."""
    vc.reset_ids()
    lines = [*rows] + ([answer] if answer is not None else [])
    n, u, h, el = max(len(r) for r in lines), 54, 58, []
    x = lambda row, i: u * (n - len(row) + i)
    for j, row in enumerate(lines):
        el += [vc.polygon([(x(row, i), h * j), (x(row, i) + u, h * j), (x(row, i) + u, h * (j + 1)), (x(row, i), h * (j + 1))], fill=LIGHT, stroke_width=0) for i, ch in enumerate(row) if ch.isalpha()]
    full = h * (len(rows) + 1)
    el += [vc.line((u * i, 0), (u * i, full), width=1) for i in range(n + 1)] + [vc.line((0, h * j), (u * n, h * j), width=1) for j in range(len(rows) + 2) if j != len(rows)]
    el.append(vc.line((-u, h * len(rows)), (u * n, h * len(rows)), width=3))
    for j, row in enumerate(lines):
        el += [{**vc.math_label((x(row, i) + u / 2, h * (j + .5)), ch), "fontSize": 20} for i, ch in enumerate(row)]
    el.append({**vc.math_label((-u / 2, h * (len(rows) - .5)), sign), "fontSize": 20})
    claims = [(f'describe "the sign {sign} and the rows from top to bottom: {" ; ".join(lines)}"', "inferred", "every digit and letter drawn"),
              (f"derive {base} * 1 = {base}", "inferred", "one place is worth the base times the place on its right")]
    return _pieces("column_work", fid, stem, el, claims, title, desc, "Read the columns.", scale="not to scale")


LIGHT, DARK = "#d1d5db", "#6b7280"


def _pieces(kind, fid, stem, el, claims, title, desc, ask, scale="to scale", anchors=None):
    """Finish a drawing with filled pieces, where the fill carries the meaning."""
    from vdd_templates import finish
    claims = claims + [("none tickMark parallelMark angleMark arrow dashed", "inferred", "only filled pieces, lines and letters")]
    an = anchors or {}
    return finish(kind=kind, figure_id=fid, stem=stem, elements=el, anchors=an, points=list(an), segments=[], claims=claims,
                  ask=[(fid[1:], ask)], title=title, description=desc, scale=scale, budget=len(el) + 2)


def part_boxes(fid, stem, grids, title, desc, cell=(34, 34), gap=18, across=False):
    """Wholes cut into equal boxes. A grid is a list of rows; 0 = white, 1 = light, 2 = dark.
    Several grids stand one under another, or next to each other with `across`."""
    vc.reset_ids()
    w, h, el, x0, y0, count = *cell, [], 0, 0, [0, 0, 0]
    for k, rows in enumerate(grids):
        R, C = len(rows), len(rows[0])
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                count[v] += 1
                el.append({**vc.polygon([(x0 + w * c, y0 + h * r), (x0 + w * (c + 1), y0 + h * r), (x0 + w * (c + 1), y0 + h * (r + 1)), (x0 + w * c, y0 + h * (r + 1))],
                                        fill=(vc.WHITE, LIGHT, DARK)[v], stroke_width=1.5), "id": f"g{k}r{r}c{c}"})
        el.append(vc.polygon([(x0, y0), (x0 + w * C, y0), (x0 + w * C, y0 + h * R), (x0, y0 + h * R)], stroke_width=3))
        if across: x0 += w * C + gap
        else: y0 += h * R + gap
    n = sum(count)
    claims = [(f'describe "{count[2]} dark, {count[1]} light and {count[0]} white boxes, all equal"', "stem", "every box drawn"),
              (f"derive {count[0]} + {count[1]} + {count[2]} = {n}", "inferred", "all the boxes")]
    return _pieces("part_boxes", fid, stem, el, claims, title, desc, "Count the boxes.")


def stops_on_a_path(fid, stem, stops, title, desc, bends=False, why=None):
    """A path from 0 to 1 with a dot and a letter at each stop, drawn to scale along the path. `stops` = [("A", 0), …, ("D", 1)].
    With `bends`, the path turns a little at every stop in between. `why` is the first part divided by the second,
    written with the numbers of the stem, such as "(1/4) / ((1 - 1/4) * 2/5)"; the claim audit asks for it."""
    vc.reset_ids()
    L, pts, x, y = 330, {}, 0, 0
    for i, (name, t) in enumerate(stops):
        if i:
            d, a = L * float(t - stops[i - 1][1]), math.radians((-28, 28)[i % 2] if bends else 0)
            x, y = x + d * math.cos(a), y + d * math.sin(a)
        pts[name] = (x, y)
    names = list(pts)
    el = [vc.line(pts[a], pts[b], id=a + b, width=3) for a, b in zip(names, names[1:])]
    el += [vc.circle(pts[a], 5, fill=vc.INK) for a in names]
    el += [vc.text((pts[a][0], pts[a][1] + (34 if bends and i % 2 else -32)), a, size=20) for i, a in enumerate(names)]
    a, b, c = names[:3]
    first, second = vc.dist(pts[a], pts[b]), vc.dist(pts[b], pts[c])
    claims = [(f"ratio len {a}{b} / len {b}{c} = {first / second:.4f}", "inferred", "the parts of the path are to scale")]
    claims += [(f'label "{a}" names {a}', "stem", "a stop") for a in names]
    if why: claims = [(claims[0][0], "inferred", f"to scale; derive K{len(names) + 2}"), *claims[1:]]
    claims += [(f"derive {why} = {first / second:.12f}" if why else "derive 1 - 0 = 1", "inferred", "the parts of the path")]
    from vdd_templates import finish
    claims += [("none tickMark parallelMark angleMark arrow dashed shaded", "inferred", "only the path, its stops and letters")]
    return finish(kind="stops_on_a_path", figure_id=fid, stem=stem, elements=el, anchors=pts, points=names, segments=[a + b for a, b in zip(names, names[1:])],
                  claims=claims, ask=[(fid[1:], "Read the stops.")], title=title, description=desc, scale="to scale along the path", budget=len(el) + 2)


def marked_tank(fid, stem, parts, full, title, desc, size=(150, 170)):
    """An open tank with equal marks on its side; `full` of its `parts` hold water."""
    vc.reset_ids()
    (w, h), el = size, []
    top = h * (1 - full / parts)
    el.append(vc.polygon([(0, top), (w, top), (w, h), (0, h)], fill=LIGHT, stroke_width=0))
    el.append(vc.line((0, top), (w, top), width=2.5))
    el += [vc.line((0, h * i / parts), (w * .2, h * i / parts), width=1.5) for i in range(1, parts) if i != parts - full]
    el.append(vc.polyline([(0, 0), (0, h), (w, h), (w, 0)]))
    claims = [(f'describe "{parts} equal spaces from the bottom to the top, water up to mark {full}"', "stem", "the marks and the water"),
              (f"derive {parts} - {full} = {parts - full}", "inferred", "the spaces without water")]
    return _pieces("marked_tank", fid, stem, el, claims, title, desc, "Read the marks.")


def cut_again(fid, stem, columns, rows, pieces, shaded, title, desc, size=(300, 200)):
    """A rectangle cut into equal columns. The last column is cut into equal rows, and its top row into equal
    pieces; the first `shaded` of these pieces are filled."""
    vc.reset_ids()
    (w, h), el = size, []
    cw, rh = w / columns, h / rows
    x = w - cw
    el.append(vc.polygon([(x, 0), (x + cw * shaded / pieces, 0), (x + cw * shaded / pieces, rh), (x, rh)], fill=DARK, stroke_width=0))
    el += [vc.line((cw * i, 0), (cw * i, h)) for i in range(1, columns)]
    el += [vc.line((x, rh * i), (w, rh * i)) for i in range(1, rows)]
    el += [vc.line((x + cw * i / pieces, 0), (x + cw * i / pieces, rh), width=1.5) for i in range(1, pieces)]
    el.append(vc.polygon([(0, 0), (w, 0), (w, h), (0, h)], stroke_width=3))
    claims = [(f'describe "{columns} equal columns; the last has {rows} equal rows; its top row has {pieces} equal pieces, {shaded} dark"', "stem", "the three cuts"),
              (f"derive {columns} * {rows} * {pieces} = {columns * rows * pieces}", "inferred", "pieces of this size in the whole")]
    return _pieces("cut_again", fid, stem, el, claims, title, desc, "Read the cuts.")


def done_from_both_ends(fid, stem, left, right, title, desc, size=(320, 46)):
    """A long bar without marks. A part at each end is filled, drawn to scale; `left` and `right` are fractions of the bar."""
    vc.reset_ids()
    (w, h), a, b = size, float(left), float(right)
    el = [vc.polygon([(0, 0), (w * a, 0), (w * a, h), (0, h)], fill=LIGHT), vc.polygon([(w * (1 - b), 0), (w, 0), (w, h), (w * (1 - b), h)], fill=DARK),
          vc.polygon([(0, 0), (w, 0), (w, h), (0, h)], stroke_width=3)]
    claims = [(f'describe "light from the left end for {left} of the bar, dark from the right end for {right} of it"', "stem", "the two filled parts"),
              ("derive 1 - 0 = 1", "inferred", "the whole bar is one whole")]
    return _pieces("done_from_both_ends", fid, stem, el, claims, title, desc, "Look at the two ends.")


BAR_LOOKS = {"blue": "#bfdbfe", "green": "#bbf7d0", "orange": "#fed7aa", "grey": vc.SHADE}


def part_bars(fid, stem, rows, steps, title, desc, ref=None, height=56):
    """Horizontal bars, all drawn to one scale. `rows` = [(name, [(size, label, look), ...]), ...]; a part may hold a
    fourth value, a label that stands above it. look: blue, green, orange, grey, or "gap" for a missing part with a
    dashed outline. A label too wide for its part stands above it. `ref` = a size where a dashed line crosses all bars.
    `steps` = true arithmetic behind the drawing, [("1500 + 360", 1860), ...]."""
    vc.reset_ids()
    u, el, texts, y, top = 300 / max(sum(p[0] for p in parts) for _, parts in rows), [], [], 0.0, None
    from vdd_templates import _label_width, math_visible
    wide = lambda s: _label_width(math_visible(s), 19) + 36
    def put(x, yy, s):
        el.append({**vc.math_label((x, yy), s), "fontSize": 19})
        texts.append(s)
    for name, parts in rows:
        above = [p[3] if len(p) > 3 else p[1] if p[1] and wide(p[1]) > p[0] * u else "" for p in parts]
        if any(above): y += 40
        top, x, free = y if top is None else top, 0.0, -99.0      # `free` = where the label before this one ends
        for part, high in zip(parts, above):
            size, label, look = part[:3]
            w = size * u
            pg = vc.polygon([(x, y), (x + w, y), (x + w, y + height), (x, y + height)], fill=BAR_LOOKS.get(look))
            if look == "gap": pg["stroke"] = {"style": "dashed", "color": "#b91c1c"}
            el.append(pg)
            if high:
                mid = min(x + w / 2, 318 - wide(high) / 2)       # not past the longest bar, if the label before allows it
                mid = max(mid, free + wide(high) / 2 - 8)
                put(mid, y - 27, high)
                free = mid + wide(high) / 2 - 8
            if label and high != label:
                mid = x + w / 2
                if ref and x + 4 < ref * u < x + w - 4:          # keep the number away from the dashed line
                    mid = (x + ref * u) / 2 if ref * u - x >= wide(label) else (ref * u + x + w) / 2
                put(mid, y + height / 2, label)
            x += w
        if name: put(-34, y + height / 2, name)
        bottom = y + height
        y = bottom + 16
    if ref: el.append(vc.line((ref * u, top - 6), (ref * u, bottom + 8), dashed=True))
    dashed = ref or any(p[2] == "gap" for _, parts in rows for p in parts)
    claims = [(f"derive {a} = {b}", "inferred", "arithmetic behind the sizes") for a, b in steps]
    claims += [(f'describe "the numbers and letters drawn: {" ; ".join(texts)}"', "inferred", "every label"),
               (f'none tickMark parallelMark arrow{"" if dashed else " dashed"}', "inferred", "only bars and labels")]
    from vdd_templates import finish
    return finish(kind="part_bars", figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], "Read the bars.")], title=title, description=desc, scale="to scale", budget=len(el) + 2)


def price_tag(fid, stem, price, badge, steps, title, desc):
    """A price tag on a string, with a number on it, and a round badge such as "-15%" beside it."""
    vc.reset_ids()
    el = [vc.polyline([(17, 44), (0, 24), (-22, 14), (-46, 24)]),
          vc.polygon([(0, 30), (34, 0), (176, 0), (176, 88), (34, 88), (0, 58)], fill="#fef9c3"), vc.circle((24, 44), 7, fill=vc.WHITE),
          {**vc.math_label((106, 44), price), "fontSize": 24}, vc.circle((244, 44), 50, fill="#fecaca"), {**vc.math_label((244, 44), badge), "fontSize": 21}]
    claims = [(f"derive {a} = {b}", "inferred", "arithmetic behind the tag") for a, b in steps]
    claims += [(f'describe "the tag shows {price} and the badge shows {badge}"', "inferred", "every label"),
               ("none tickMark parallelMark arrow dashed", "inferred", "only a tag and a badge")]
    from vdd_templates import finish
    return finish(kind="price_tag", figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], "Read the price tag.")], title=title, description=desc, scale="not to scale", budget=len(el) + 2)


def area_plan(fid, stem, pieces, sides, steps, title, desc, cells=(), cuts=(), width=250, scale="not to scale"):
    """A flat shape made of rectangles, for areas written with letters; x may have any drawn size.
    `pieces` = [(x, y, w, h, look)]: blue, green, orange, grey, white, or "gap" for a part cut away (dashed outline).
    `sides` = [(where, start, end, level, label)]: where is "t" (label above the line y = level), "b" (below it),
    "l" (left of the line x = level) or "r" (right of it). `cells` = [(x, y, w, h, label)]: a label inside that rectangle.
    `cuts` = dashed lines [(x1, y1, x2, y2)]. `steps` = true arithmetic behind the numbers, [("6 + 8", 14), …]."""
    from vdd_templates import _label_width, _translate, finish, math_visible
    vc.reset_ids()
    u, el, texts = width / (max(p[0] + p[2] for p in pieces) - min(p[0] for p in pieces)), [], []
    def put(x, y, s):
        el.append({**vc.math_label((x, y), str(s)), "fontSize": 20})
        texts.append(str(s))
    for x, y, w, h, look in sorted(pieces, key=lambda p: p[4] == "gap"):
        x, y, w, h = x * u, y * u, w * u, h * u
        pg = vc.polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], fill=vc.WHITE if look in ("white", "gap") else BAR_LOOKS[look])
        if look == "gap": pg["stroke"] = {"style": "dashed", "color": "#b91c1c"}
        el.append(pg)
    el += [vc.line((a * u, b * u), (c * u, d * u), dashed=True) for a, b, c, d in cuts]
    for where, a, b, level, s in sides:
        mid, at = (a + b) / 2 * u, level * u
        half = _label_width(math_visible(str(s)), 20) / 2
        if where in "tb": put(mid, at + (-28 if where == "t" else 28), s)
        else:
            put(at + (-16 - half if where == "l" else 16 + half), mid, s)
    for x, y, w, h, s in cells:                                # a label in a large part stands near its lower side
        put((x + w / 2) * u, (y + h / 2) * u if h * u <= 62 else (y + h) * u - 29, s)
    dashed = cuts or any(p[4] == "gap" for p in pieces)
    claims = [(f"derive {a} = {b}", "inferred", "arithmetic behind the numbers") for a, b in steps]
    claims += [(f'describe "the labels drawn: {" ; ".join(texts)}"', "inferred", "every label"),
               (f'none tickMark parallelMark angleMark arrow{"" if dashed else " dashed"}', "inferred", "only rectangles and labels")]
    fig = finish(kind="area_plan", figure_id=fid, stem=stem, elements=el, anchors={}, points=[], segments=[], claims=claims,
                  ask=[(fid[1:], "Read the lengths and the areas.")], title=title, description=desc, scale=scale, budget=len(el) + 2)
    # a label drawn by the page is a little larger than its box, and one at the right needs its whole width to stay on one line
    right = max([8] + [6 + _label_width(math_visible(str(s)), 20) / 2 for where, *_, s in sides if where == "r"])
    w, h = fig.doc["canvas"]["width"], fig.doc["canvas"]["height"]
    new = (math.ceil(w + 8 + right), h + 16)
    _translate(fig.doc["elements"], 8, 8)
    fig.doc["canvas"].update(width=new[0], height=new[1])
    fig.claims = fig.claims.replace(f"{w} x {h}", f"{new[0]} x {new[1]}")
    return fig
