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
