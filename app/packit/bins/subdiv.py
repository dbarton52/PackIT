"""Walls and dividers inside a bin, placed anywhere.

Pure Python, no Qt. Coordinates are bin-local millimetres: origin at the bin's
front-left outer corner, X to the right, Y to the back (the same directions as
the drawer plan).

A fixed wall:
    {"id": 3, "o": "v" | "h",          v = runs front to back at x = pos; h = runs left to right at y = pos
     "pos": 41.2,                      centre line
     "a": None | float, "b": None | float,   where it starts and ends along its run;
                                       None = at the bin's inside wall (so it follows wall-thickness changes)
     "h": None | float,                height above the floor; None = full height (just under the rim)
     "t": None | float,                thickness; None = the bin's sub-bin wall thickness
     "cut": None | {"w": 20, "d": 12, "at": 60}}   a rounded notch in the top edge, centred at `at` along the run

A removable divider (bins with removable dividers):
    {"id": 1, "pos": 52.0, "h": None | float, "cut": "hole" | "notch" | "none", "label": ""}
    Dividers run along the bin's divAxis ("x" = left to right, so pos is a Y), and the bin gets a
    slot exactly where each one sits, plus evenly spaced spare slots when extraSlots is on.
"""

import copy
import math

EPS = 1e-6
MIN_CELL = 8.0          # narrower compartments are flagged
POST_R = 8.0            # centre post footprint radius (matches the plan view)
DIV_MIN_H = 10.0
CUT_KINDS = [("hole", "Finger hole"), ("notch", "Notch in the top"), ("none", "None")]


# ------------------------------------------------------------------ basics
def inner(doc, b):
    w = doc.wall(b)
    return (w, w, b["w"] - w, b["d"] - w)


def thickness(doc, b, wall):
    return float(wall.get("t") or doc.div_t(b))


def ends(doc, b, wall):
    """Resolved start and end of a wall along its run."""
    ix0, iy0, ix1, iy1 = inner(doc, b)
    lo, hi = (iy0, iy1) if wall["o"] == "v" else (ix0, ix1)
    a = lo if wall.get("a") is None else max(lo, min(hi, wall["a"]))
    e = hi if wall.get("b") is None else max(lo, min(hi, wall["b"]))
    return (a, e) if a <= e else (e, a)


def wall_rect(doc, b, wall, grow_ends=True):
    """(x0, y0, x1, y1) of a wall's footprint."""
    t = thickness(doc, b, wall)
    a, e = ends(doc, b, wall)
    ix0, iy0, ix1, iy1 = inner(doc, b)
    lo, hi = (iy0, iy1) if wall["o"] == "v" else (ix0, ix1)
    if grow_ends:
        a = a - 0.2 if a <= lo + EPS else a
        e = e + 0.2 if e >= hi - EPS else e
    p = wall["pos"]
    if wall["o"] == "v":
        return (p - t / 2, a, p + t / 2, e)
    return (a, p - t / 2, e, p + t / 2)


def grid_walls(doc, b):
    """The even grid a bin's subX x subY describes, as explicit walls."""
    ix0, iy0, ix1, iy1 = inner(doc, b)
    t = doc.div_t(b)
    nx, ny = max(1, int(b.get("subX", 1))), max(1, int(b.get("subY", 1)))
    out, k = [], 1
    cw = (ix1 - ix0 - (nx - 1) * t) / nx
    ch = (iy1 - iy0 - (ny - 1) * t) / ny
    for i in range(1, nx):
        out.append(new_wall(k, "v", ix0 + i * cw + (i - 0.5) * t))
        k += 1
    for j in range(1, ny):
        out.append(new_wall(k, "h", iy0 + j * ch + (j - 0.5) * t))
        k += 1
    return out


def new_wall(wid, o, pos, a=None, b=None):
    return {"id": wid, "o": o, "pos": float(pos), "a": a, "b": b, "h": None, "t": None, "cut": None}


def walls_of(doc, b):
    """The walls a fixed bin will be built with (custom ones, or its even grid)."""
    if b.get("walls") is not None:
        return b["walls"]
    return grid_walls(doc, b)


def even_dividers(doc, b, n=None):
    """Positions of n-1 dividers splitting a removable bin into n equal parts."""
    ix0, iy0, ix1, iy1 = inner(doc, b)
    lo, hi = (iy0, iy1) if b.get("divAxis", "x") == "x" else (ix0, ix1)
    if n is None:
        n = max(int(b.get("subX", 1)), int(b.get("subY", 1)))
    n = max(1, int(n))
    return [new_divider(k, lo + (hi - lo) * k / n) for k in range(1, n)]


def new_divider(did, pos):
    return {"id": did, "pos": float(pos), "h": None, "cut": "hole", "label": ""}


def dividers_of(doc, b):
    if b.get("dividers") is not None:
        return b["dividers"]
    return even_dividers(doc, b)


def next_id(items):
    return max([0] + [int(x.get("id", 0)) for x in items]) + 1


# ------------------------------------------------------------------ compartments
def regions(doc, b, walls=None):
    """Split the inside of a fixed bin by its walls.

    Returns a list of compartments, front to back then left to right:
      {"pieces": [(x0, y0, x1, y1, sides)], "bbox": (...), "area": mm2, "centre": (x, y)}
    pieces cover the compartment with rectangles (one, unless it's L-shaped); `sides` is the set
    of piece edges that lie against a wall (where a scoop or label tab can go)."""
    walls = walls_of(doc, b) if walls is None else walls
    ix0, iy0, ix1, iy1 = inner(doc, b)
    rects = [wall_rect(doc, b, w, grow_ends=False) for w in walls]
    xs = {ix0, ix1}
    ys = {iy0, iy1}
    for r in rects:
        for x in (r[0], r[2]):
            if ix0 < x < ix1:
                xs.add(x)
        for y in (r[1], r[3]):
            if iy0 < y < iy1:
                ys.add(y)
    xs, ys = _dedupe(sorted(xs)), _dedupe(sorted(ys))
    nx, ny = len(xs) - 1, len(ys) - 1
    if nx < 1 or ny < 1:
        return []

    def is_wall(i, j):
        cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
        return any(r[0] - EPS <= cx <= r[2] + EPS and r[1] - EPS <= cy <= r[3] + EPS for r in rects)
    wall = [[is_wall(i, j) for j in range(ny)] for i in range(nx)]
    label = [[-1] * ny for _ in range(nx)]
    regs = []
    for i in range(nx):
        for j in range(ny):
            if wall[i][j] or label[i][j] >= 0:
                continue
            k = len(regs)
            stack, cells = [(i, j)], []
            label[i][j] = k
            while stack:
                a, c = stack.pop()
                cells.append((a, c))
                for da, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    p, q = a + da, c + dc
                    if 0 <= p < nx and 0 <= q < ny and not wall[p][q] and label[p][q] < 0:
                        label[p][q] = k
                        stack.append((p, q))
            regs.append(cells)

    def side_closed(i0, j0, i1, j1, side):
        """True when everything just past this edge of the cell block is wall or the bin's inside wall."""
        if side == "front":
            return j0 == 0 or all(wall[i][j0 - 1] for i in range(i0, i1 + 1))
        if side == "back":
            return j1 == ny - 1 or all(wall[i][j1 + 1] for i in range(i0, i1 + 1))
        if side == "left":
            return i0 == 0 or all(wall[i0 - 1][j] for j in range(j0, j1 + 1))
        return i1 == nx - 1 or all(wall[i1 + 1][j] for j in range(j0, j1 + 1))

    out = []
    for k, cells in enumerate(regs):
        free = set(cells)
        pieces = []
        while free:
            i0, j0 = min(free, key=lambda c: (c[1], c[0]))
            i1 = i0
            while (i1 + 1, j0) in free:
                i1 += 1
            j1 = j0
            while all((i, j1 + 1) in free for i in range(i0, i1 + 1)):
                j1 += 1
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    free.discard((i, j))
            sides = {s for s in ("front", "back", "left", "right") if side_closed(i0, j0, i1, j1, s)}
            pieces.append((xs[i0], ys[j0], xs[i1 + 1], ys[j1 + 1], sides))
        x0 = min(p[0] for p in pieces)
        y0 = min(p[1] for p in pieces)
        x1 = max(p[2] for p in pieces)
        y1 = max(p[3] for p in pieces)
        big = max(pieces, key=lambda p: (p[2] - p[0]) * (p[3] - p[1]))
        out.append({"pieces": pieces, "bbox": (x0, y0, x1, y1),
                    "area": sum((p[2] - p[0]) * (p[3] - p[1]) for p in pieces),
                    "centre": ((big[0] + big[2]) / 2, (big[1] + big[3]) / 2),
                    "main": big[:4]})
    out.sort(key=lambda r: (round(r["bbox"][1], 1), round(r["bbox"][0], 1)))
    return out


def _dedupe(vals, tol=0.05):
    out = []
    for v in vals:
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def removable_cells(doc, b, divs=None):
    """Compartments of a removable bin: the strips between dividers, front/left first."""
    divs = dividers_of(doc, b) if divs is None else divs
    ix0, iy0, ix1, iy1 = inner(doc, b)
    t = float(b.get("remT") or 1.6)
    along_y = b.get("divAxis", "x") == "x"
    lo, hi = (iy0, iy1) if along_y else (ix0, ix1)
    cuts = sorted(d["pos"] for d in divs)
    edges = [lo] + [c for p in cuts for c in (p - t / 2, p + t / 2)] + [hi]
    cells = []
    for k in range(0, len(edges), 2):
        a, e = edges[k], edges[k + 1]
        cells.append((ix0, a, ix1, e) if along_y else (a, iy0, e, iy1))
    return cells


# ------------------------------------------------------------------ checks
def problems(doc, b, walls=None, divs=None):
    """Plain-language list of things that won't work, as (message, wall/divider id or None)."""
    out = []
    ix0, iy0, ix1, iy1 = inner(doc, b)
    cx, cy = b["w"] / 2, b["d"] / 2
    post = b.get("handle") == "post" and min(b["w"], b["d"]) >= 40
    if b["kind"] == "removable":
        divs = dividers_of(doc, b) if divs is None else divs
        t = float(b.get("remT") or 1.6)
        lo, hi = (iy0, iy1) if b.get("divAxis", "x") == "x" else (ix0, ix1)
        c = cy if b.get("divAxis", "x") == "x" else cx
        ps = sorted(divs, key=lambda d: d["pos"])
        prev = lo
        for d in ps:
            if d["pos"] - t / 2 - prev < MIN_CELL - EPS:
                out.append(("Divider %d is closer than %g mm to the next one or the wall." % (d["id"], MIN_CELL), d["id"]))
            prev = d["pos"] + t / 2
            if post and 0.5 < abs(d["pos"] - c) < POST_R + t / 2 + 2:
                out.append(("Divider %d would hit the centre post. Put it dead centre (it then prints in two "
                            "halves that fit around the post) or move it clear." % d["id"], d["id"]))
        if ps and hi - prev < MIN_CELL - EPS:
            out.append(("The last divider is closer than %g mm to the wall." % MIN_CELL, ps[-1]["id"]))
        return out
    walls = walls_of(doc, b) if walls is None else walls
    for w in walls:
        t = thickness(doc, b, w)
        lo, hi = (ix0, ix1) if w["o"] == "v" else (iy0, iy1)
        if not (lo + t / 2 - EPS <= w["pos"] <= hi - t / 2 + EPS):
            out.append(("Wall %d is outside the bin." % w["id"], w["id"]))
        a, e = ends(doc, b, w)
        if e - a < 4:
            out.append(("Wall %d is too short to print." % w["id"], w["id"]))
        if post:
            c, along = (cx, cy) if w["o"] == "v" else (cy, cx)
            off = abs(w["pos"] - c)
            if 0.5 < off < POST_R + t / 2 + 3 and a - 1 < along < e + 1:
                out.append(("Wall %d runs past the centre post too closely. Line it up with the post or move it %s "
                            "away, or pick another handle." % (w["id"], _mm(POST_R + t / 2 + 3)), w["id"]))
        cut = w.get("cut")
        if cut:
            if cut["w"] < 2 * cut["d"] - EPS and cut["d"] > 0:
                pass   # notch gets a rounder bottom; fine
            if cut["at"] - cut["w"] / 2 < a - EPS or cut["at"] + cut["w"] / 2 > e + EPS:
                out.append(("The notch in wall %d runs past the end of the wall." % w["id"], w["id"]))
    for r in regions(doc, b, walls):
        x0, y0, x1, y1 = r["main"]
        if min(x1 - x0, y1 - y0) < MIN_CELL - EPS:
            out.append(("A compartment is only %s wide; hard to print and use." % _mm(min(x1 - x0, y1 - y0)), None))
            break
    return out


def _mm(v):
    return ("%.1f mm" % v).replace(".0 mm", " mm")


# ------------------------------------------------------------------ geometry hooks
def heights(doc, b, wall, ft, ct):
    """(bottom z, top z) of a fixed wall given the floor top and content top."""
    top = ct if wall.get("h") in (None, 0) else min(ct, ft + max(2.0, float(wall["h"])))
    return ft - 0.1, top


# ------------------------------------------------------------------ keeping walls with the bin
def rotate(b):
    """Turn a bin's walls/dividers with the bin (call before swapping w and d).
    Matches the scoop turn in the main window (front -> right, left -> front):
    new x = old d - old y, new y = old x."""
    D = b["d"]
    if b.get("walls") is not None:
        out = []
        for w in b["walls"]:
            n = copy.deepcopy(w)
            if w["o"] == "v":          # x = pos, runs along y  ->  y = pos, runs along x (flipped)
                n["o"] = "h"
                n["a"] = None if w["b"] is None else D - w["b"]
                n["b"] = None if w["a"] is None else D - w["a"]
                if w.get("cut"):
                    n["cut"]["at"] = D - w["cut"]["at"]
            else:                      # y = pos, runs along x  ->  x = d - pos, runs along y
                n["o"], n["pos"] = "v", D - w["pos"]
            out.append(n)
        b["walls"] = out
    if b.get("dividers") is not None and b.get("divAxis", "x") == "x":
        for d in b["dividers"]:        # positioned along y -> along x, flipped
            d["pos"] = D - d["pos"]


def rescale(b, old_w, old_d, wall_t):
    """Keep walls in proportion when a bin is resized (positions are inside measurements)."""
    def sx(v, old, new):
        if v is None:
            return None
        span_o, span_n = old - 2 * wall_t, new - 2 * wall_t
        if span_o <= 0:
            return v
        return wall_t + (v - wall_t) * span_n / span_o
    W, D = b["w"], b["d"]
    for w in b.get("walls") or []:
        if w["o"] == "v":
            w["pos"] = sx(w["pos"], old_w, W)
            w["a"], w["b"] = sx(w["a"], old_d, D), sx(w["b"], old_d, D)
            if w.get("cut"):
                w["cut"]["at"] = sx(w["cut"]["at"], old_d, D)
        else:
            w["pos"] = sx(w["pos"], old_d, D)
            w["a"], w["b"] = sx(w["a"], old_w, W), sx(w["b"], old_w, W)
            if w.get("cut"):
                w["cut"]["at"] = sx(w["cut"]["at"], old_w, W)
    for d in b.get("dividers") or []:
        if b.get("divAxis", "x") == "x":
            d["pos"] = sx(d["pos"], old_d, D)
        else:
            d["pos"] = sx(d["pos"], old_w, W)


def resize(doc, b, w=None, d=None):
    """Change a bin's size and keep its hand-placed walls/dividers in proportion."""
    ow, od = b["w"], b["d"]
    if w is not None:
        b["w"] = w
    if d is not None:
        b["d"] = d
    if (b.get("walls") is not None or b.get("dividers") is not None) and (ow, od) != (b["w"], b["d"]):
        rescale(b, ow, od, doc.wall(b))
    if b.get("tools"):
        # tool pockets keep their places relative to the middle, so a smaller bin trims both sides evenly
        from .tooltray import shift_tools
        shift_tools(b, (b["w"] - ow) / 2, (b["d"] - od) / 2)


def is_custom(b):
    """True when the bin's inside was laid out by hand in the bin editor."""
    return (b.get("dividers") is not None) if b.get("kind") == "removable" else (b.get("walls") is not None)

