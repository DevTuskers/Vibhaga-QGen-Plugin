"""Small drawings that lesson kits share (tools/question-kit.py). Each returns a vdd_templates `Built`."""
import math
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
