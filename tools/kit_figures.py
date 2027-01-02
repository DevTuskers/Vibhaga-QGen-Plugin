"""Small drawings that lesson kits share (tools/question-kit.py). Each returns a vdd_templates `Built`."""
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
