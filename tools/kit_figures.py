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
