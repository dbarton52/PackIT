"""Printable solids, built with manifold3d.

Everything is built in plan coordinates (x right, y from the back wall towards
the front, z up) and mirrored into world coordinates (y towards the back) at
the end, so traced tool outlines come out the right way round.

The peg system: the base plate has short pegs on top, one at every grid point.
Holders have matching sockets underneath, so they drop onto the plate and
can't slide. Where two holders touch, a dog-bone clip sits flush in a pocket
across the seam and locks them together. Plates bigger than the print bed are
split into tiles joined with dovetails.

Gridfinity mode swaps the pegs for a standard Gridfinity baseplate: an open
frame with a pocket per 42 mm cell (partial cells where the container isn't a
whole number of cells), and holders get matching feet so stock Gridfinity bins
and PackIT holders share the same plate.
"""

import json
import math
import threading

import numpy as np
import manifold3d as m3d

from . import model as M
from . import poly as PL

SEGS = 32
PEG_H = 3.0
PEG_CLEAR = 0.2          # socket radius over peg radius
SOCKET_EXTRA = 0.4       # socket depth over peg height
FLOOR = 1.6              # floor under blind pockets (plain holders)
CLIP_REACH = 3.5         # clip lobe centre from the seam
CLIP_LOBE = 2.0          # clip lobe radius
CLIP_BAR = 2.6           # clip bar width
CLIP_H = 3.6
CLIP_POCKET = 4.0
CLIP_CLEAR = 0.15
LEG = 14.0
DOVE = (8.0, 12.0, 6.0)  # dovetail neck width, head width, depth
DOVE_CLEAR = 0.15


def peg_r(doc):
    return min(2.4, doc.plate["grid"] * 0.2) - 0.15


def socket_floor(doc):
    return PEG_H + SOCKET_EXTRA + 1.2 if doc.grid_on() else FLOOR


# ------------------------------------------------------------------ 2D
def cs_poly(pts):
    return m3d.CrossSection([[(float(x), float(y)) for x, y in pts]], m3d.FillRule.NonZero)


def cs_circle(x, y, r):
    return m3d.CrossSection.circle(r, SEGS).translate((x, y))


def _rot(pts, cx, cy, a):
    if not a:
        return pts
    ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
    return [(cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]


def cut_cs(c, dx=0.0, dy=0.0, grow=0.0):
    t = c["t"]
    if t == "c":
        return cs_circle(c["x"] + dx, c["y"] + dy, c["r"] + grow)
    if t == "h":
        R = c["R"] + grow * 1.155
        return cs_poly([(c["x"] + dx + R * math.cos(math.pi / 3 * k), c["y"] + dy + R * math.sin(math.pi / 3 * k))
                        for k in range(6)])
    if t == "p":
        pts = [(x + dx, y + dy) for x, y in c["pts"]]
        cs = cs_poly(pts)
        if cs.area() < 1e-6:
            cs = cs_poly(pts[::-1])
        return cs.offset(grow, m3d.JoinType.Round) if grow else cs
    w, h = c["w"] + 2 * grow, c["h"] + 2 * grow
    rx = min(c.get("rx", 0) + grow, w / 2 - 1e-3, h / 2 - 1e-3)
    pts = PL.rounded_rect(c["x"] + dx - w / 2, c["y"] + dy - h / 2, w, h, rx, 8)
    return cs_poly(_rot(pts, c["x"] + dx, c["y"] + dy, c.get("a", 0)))


def union_cs(parts):
    parts = [p for p in parts if p is not None]
    if not parts:
        return m3d.CrossSection()
    return m3d.CrossSection.batch_boolean(parts, m3d.OpType.Add) if len(parts) > 1 else parts[0]


def prism(cs, z0, z1):
    if cs.is_empty() or z1 <= z0:
        return None
    return m3d.Manifold.extrude(cs, z1 - z0).translate((0, 0, z0))


def union(parts):
    parts = [p for p in parts if p is not None and not p.is_empty()]
    if not parts:
        return None
    return m3d.Manifold.batch_boolean(parts, m3d.OpType.Add) if len(parts) > 1 else parts[0]


def dogbone(cx, cy, vertical, grow=0.0):
    """Clip outline. vertical=True: the seam runs up the page, so the clip lies across it (along x)."""
    r = CLIP_LOBE + grow
    bw = CLIP_BAR + 2 * grow
    if vertical:
        a, b = (cx - CLIP_REACH, cy), (cx + CLIP_REACH, cy)
        bar = cs_poly([(a[0], cy - bw / 2), (b[0], cy - bw / 2), (b[0], cy + bw / 2), (a[0], cy + bw / 2)])
    else:
        a, b = (cx, cy - CLIP_REACH), (cx, cy + CLIP_REACH)
        bar = cs_poly([(cx - bw / 2, a[1]), (cx + bw / 2, a[1]), (cx + bw / 2, b[1]), (cx - bw / 2, b[1])])
    return union_cs([bar, cs_circle(a[0], a[1], r), cs_circle(b[0], b[1], r)])


_text_lock = threading.Lock()
LABEL_DEPTH = 0.6
NO_LABEL = ("tubes", "cup", "gfbin")

# Gridfinity profiles: (height, inset from the cell outline, corner radius)
GF_POCKET = ((-1.0, 2.85, 1.15), (0.0, 2.85, 1.15), (0.7, 2.15, 1.85), (2.5, 2.15, 1.85), (4.65, 0.0, 4.0))
GF_FOOT = ((0.0, 2.95, 0.8), (0.8, 2.15, 1.6), (2.6, 2.15, 1.6), (4.75, 0.0, 3.75))
GF_BIN_R = 3.75


def _hull_levels(x, y, w, d, levels, segs=8):
    """A convex solid stepped through rounded-rectangle levels (Gridfinity pockets and feet)."""
    pts = []
    for z, ins, r in levels:
        ww, dd = w - 2 * ins, d - 2 * ins
        if ww <= 0.2 or dd <= 0.2:
            ww, dd = max(ww, 0.2), max(dd, 0.2)
        r = max(0.1, min(r, ww / 2 - 0.01, dd / 2 - 0.01))
        pts += [(px, py, z) for px, py in PL.rounded_rect(x + (w - ww) / 2, y + (d - dd) / 2, ww, dd, r, segs)]
    return m3d.Manifold.hull_points(pts)


def gf_foot(x, y, w, d):
    return _hull_levels(x, y, w, d, GF_FOOT)


def gf_pocket(c):
    return _hull_levels(c["x"], c["y"], c["w"], c["d"], GF_POCKET)


def gf_lip_cut(uw, ud, H):
    """The inside of a stacking lip, so the next bin's feet drop in."""
    L = M.GF_LIP
    lv = ((H - L - 0.01, 2.6, max(0.5, GF_BIN_R - 2.6)), (H - 2.5, 0.7, GF_BIN_R - 0.7),
          (H - 0.7, 0.7, GF_BIN_R - 0.7), (H + 0.01, 0.0, GF_BIN_R), (H + 1, 0.0, GF_BIN_R))
    return _hull_levels(0, 0, uw, ud, lv)


def gf_lip_cut_cs(cs, H, steps=3):
    """The stacking lip's inside for a bin outline that isn't a plain rectangle, in thin stepped slices."""
    L = M.GF_LIP
    lv = ((H - L - 0.01, 2.6), (H - 2.5, 0.7), (H - 0.7, 0.7), (H + 0.01, 0.0), (H + 1, 0.0))
    parts = []
    for (z0, i0), (z1, i1) in zip(lv, lv[1:]):
        for k in range(steps):
            za = z0 + (z1 - z0) * k / steps
            zb = z0 + (z1 - z0) * (k + 1) / steps
            ins = i0 + (i1 - i0) * (k + 0.5) / steps
            c = cs.offset(-ins, m3d.JoinType.Round) if ins > 0.01 else cs
            parts.append(prism(c, za, zb + 0.01))
    return union(parts)


def text_polygons(text, size, font="Arial"):
    """Glyph outlines from Qt's font engine (mm, y up, origin at the text's bottom-left).
    Returns (polys, width, height) or None when there's no font engine to ask."""
    try:
        from PySide6.QtGui import QFont, QGuiApplication, QPainterPath, QTransform
        if QGuiApplication.instance() is None:
            return None
    except Exception:
        return None
    with _text_lock:
        f = QFont(font)
        f.setPixelSize(100)
        f.setBold(True)
        path = QPainterPath()
        path.addText(0, 0, f, text)
        br = path.boundingRect()
        if br.height() <= 0:
            return None
        k = size / br.height()
        t = QTransform()
        t.scale(k, -k)
        t.translate(-br.left(), -br.bottom())
        polys = [[(p.x(), p.y()) for p in poly] for poly in path.toSubpathPolygons(t)]
    return polys, br.width() * k, size


def label_cs(text, x0, x1, ymid, size):
    """Engraving outline for a label centred in the strip x0..x1 at plan y = ymid (y down)."""
    res = text_polygons(text, size)
    if not res:
        return None
    polys, tw, th = res
    if tw > (x1 - x0) > 0:
        k = (x1 - x0) / tw
        polys = [[(x * k, y * k) for x, y in p] for p in polys]
        tw, th = tw * k, th * k
    dx = (x0 + x1) / 2 - tw / 2
    base = ymid + th / 2
    polys = [[(x + dx, base - y) for x, y in p] for p in polys if len(p) >= 3]
    if not polys:
        return None
    return m3d.CrossSection(polys, m3d.FillRule.EvenOdd)


ID_DEPTH = 0.4


def engrave_id(solid, text, size=6.0):
    """Engrave a short part ID into the underside, mirrored so it reads with the part turned over.
    It goes where the bottom face is solid, nearest the middle; left off if there's no room."""
    if solid is None or not text:
        return solid
    res = text_polygons(text, size)
    if not res:
        return solid
    polys, tw, th = res
    bb = solid.bounding_box()
    z0 = bb[2]
    foot = solid.slice(z0 + 0.05)
    if foot.is_empty():
        return solid
    cx, cy = (bb[0] + bb[3]) / 2, (bb[1] + bb[4]) / 2
    base = m3d.CrossSection([[(-x + tw / 2, -y + th / 2) for x, y in p] for p in polys if len(p) >= 3],
                            m3d.FillRule.EvenOdd)
    pad = base.offset(1.2, m3d.JoinType.Round)
    w, d = bb[3] - bb[0], bb[4] - bb[1]
    tries = [(0, 0)] + [(fx * w, fy * d) for f in (0.15, 0.3) for fx, fy in
                        ((f, 0), (-f, 0), (0, f), (0, -f), (f, f), (-f, -f), (f, -f), (-f, f))]
    for dx, dy in tries:
        spot = pad.translate((cx + dx, cy + dy))
        if (spot - foot).area() < 0.05:
            cut = prism(base.translate((cx + dx, cy + dy)), z0 - 1, z0 + ID_DEPTH)
            return solid - cut
    return solid


def fit_slice(solid, depth=6.0):
    """The top few millimetres of a part, moved down to the bed: a quick print to check tools fit."""
    if solid is None:
        return None
    z1 = solid.bounding_box()[5]
    box = m3d.Manifold.cube((1e4, 1e4, depth)).translate((-5e3, -5e3, z1 - depth))
    return (solid ^ box).translate((0, 0, -(z1 - depth)))


def to_world(man, depth):
    """Plan coordinates (y down the page) -> world (y towards the back), keeping x."""
    return man.mirror((0, 1, 0)).translate((0, depth, 0))


# ------------------------------------------------------------------ holders
def through_cuts(doc, h):
    """A holder's through-cuts in plate coordinates (for holes in the plate under it)."""
    if not h.get("through") or h["geo"] not in M.THROUGH_GEOS:
        return []
    dm = doc.dims(h)
    out = []
    adj = float(doc.plate.get("fitAdjust", 0.0) or 0.0) / 2
    for c in dm["g"]["cuts"]:
        cs = cut_cs(c, dm["ox"], dm["oy"], 0.0 if c.get("notch") else adj)
        if h.get("rot", 0) % 180:
            cs = cs.rotate(90).translate((dm["ud"], 0))
        out.append(cs.translate((h["x"], h["y"])))
    return out


def holder_extras(doc, h, surface):
    """Things that depend on where a holder sits, in its placed frame: peg sockets, clip pockets
    and Gridfinity feet (x, y, w, d), one under each cell the holder covers."""
    with doc.on(surface):
        return _holder_extras(doc, h, surface)


def _holder_extras(doc, h, surface):
    x, y, w, d = doc.rect(h)
    sockets, pockets, feet = [], [], []
    if doc.gf_on():
        q = M.GF_GAP / 2
        for c in doc.gf_cover((x, y, w, d)):
            feet.append((round(c["x"] + q - x, 2), round(c["y"] + q - y, 2),
                         round(c["w"] - M.GF_GAP, 2), round(c["d"] - M.GF_GAP, 2)))
    if doc.grid_on():
        thr = [cs.bounds() for cs in through_cuts(doc, h)]
        r = peg_r(doc) + PEG_CLEAR
        for gx, gy in doc.grid_points():
            if x + r + 1.5 < gx < x + w - r - 1.5 and y + r + 1.5 < gy < y + d - r - 1.5:
                if any(b[0] - r - .8 < gx < b[2] + r + .8 and b[1] - r - .8 < gy < b[3] + r + .8 for b in thr):
                    continue
                sockets.append((round(gx - x, 2), round(gy - y, 2)))
    for c in doc.clips(surface):
        if h["id"] in (c["a"], c["b"]):
            pockets.append((round(c["x"] - x, 2), round(c["y"] - y, 2), c["v"]))
    return sockets, pockets, feet


def holder_solid(doc, h, sockets=(), pockets=(), feet=()):
    """A holder in its placed frame (plan coordinates, rotation applied), bottom at z=0.
    With Gridfinity feet the body starts GF_BASE up, on top of the feet."""
    dm = doc.dims(h)
    g, uw, ud, ox, oy = dm["g"], dm["uw"], dm["ud"], dm["ox"], dm["oy"]
    H = float(h["h"])
    fl = socket_floor(doc) if sockets else FLOOR
    fl = min(fl, H - 1.0)
    geo, p = h["geo"], h["p"]
    adj = float(doc.plate.get("fitAdjust", 0.0) or 0.0) / 2      # hole size adjust is on the diameter
    bottoms = []                 # (cut, z of its floor) for the hollowing below
    body_cs = cs_poly(PL.rounded_rect(0, 0, uw, ud, GF_BIN_R if geo == "gfbin" or doc.gf_on() else 2.0, 6))
    foot = doc.gf_footprint(h) if geo == "gfbin" else None
    foot_cs = None
    if foot:
        # a Gridfinity bin stretched over cells that aren't a plain rectangle: follow the cells
        foot_cs = m3d.CrossSection([[(float(a), float(b)) for a, b in poly] for poly in foot], m3d.FillRule.NonZero)
        body_cs = foot_cs
    if geo == "tubes":
        base_h = min(H, max(fl, 2.0))
        body = prism(body_cs, 0, base_h)
        tubes = union([prism(cs_circle(r["x"] + ox, r["y"] + oy, r["ro"]), 0, H) for r in g["rings"]])
        holes = union([prism(cs_circle(r["x"] + ox, r["y"] + oy, r["ri"] + adj), base_h, H + 1) for r in g["rings"]])
        solid = union([body, tubes])
        if holes is not None:
            solid = solid - holes
    else:
        solid = prism(body_cs, 0, H)
        cuts = []
        if geo == "shaped":
            from . import shaped
            from .bins import tooltray as TT
            top, inset, ribs = H, None, []
            if shaped.stacks(p):
                # a rim round the holder, tall enough to clear the tools, so another holder or bin sits on it
                gf = doc.gf_on()
                top = max(fl + 1.0, H - shaped.rise(p, gf))
                ins = shaped.rim_inset(p, uw, ud)
                inset = (max(0.05, ins - ox), max(0.05, ins - oy))

                def inside(i, z0):
                    r = max(0.5, (GF_BIN_R if gf else 2.0) - i)
                    return prism(cs_poly(PL.rounded_rect(i, i, uw - 2 * i, ud - 2 * i, r, 6)), z0, H + 1)
                cuts.append(inside(ins, top - 0.01))
                full = H - (M.GF_LIP + 1.0 if gf else 1.0)      # what stacks on it reaches down to here
                lip_ins = TT.RIM_T + 0.05
                if gf and ins > lip_ins and full > top:
                    cuts.append(inside(lip_ins, full))          # the lip keeps its shape on a thicker rim
                plan = doc.split_plan(h) or {"xs": [], "ys": []}
                turned = h.get("rot", 0) % 180
                ribs = shaped.rib_solids(p, uw, ud, top, full, plan["ys"] if turned else plan["xs"],
                                         plan["xs"] if turned else [ud - v for v in plan["ys"]])
                if gf and H - top > M.GF_LIP + 1.0:
                    cuts.append(gf_lip_cut(uw, ud, H))
            cav = shaped.cavity(p, top, fl, inset)
            if cav is not None:
                cuts.append(cav.translate((ox, oy, 0)))
        elif geo in ("cup", "gfbin"):
            cuts += [prism(cs_poly(PL.rounded_rect(c["x"] + ox, c["y"] + oy, c["w"], c["h"], 1.5, 4)), fl, H + 1)
                     for c in g["divs"]]
        elif geo != "block":
            through = h.get("through") and geo in M.THROUGH_GEOS
            if geo == "hex":
                depth = min(H - fl, 14.0)
            elif geo == "cradle":
                depth = min(H - fl, p["dia"] * 0.6)
            elif geo == "outline":
                depth = min(H - fl, float(p.get("depth") or 14.0))
            else:
                depth = H - fl
            for c in g["cuts"]:
                cs = cut_cs(c, ox, oy, 0.0 if c.get("notch") else adj)
                z0 = -1.0 if through else H - (min(H - fl, float(c["depth"])) if c.get("depth") else depth)
                if c.get("notch") and not c.get("depth"):
                    z0 = max(z0, H - depth)
                cuts.append(prism(cs, z0, H + 1))
                bottoms.append((c, z0))
        if geo in ("cup", "gfbin"):
            cuts += divider_cuts(p, g, uw, ud, ox, oy, H, fl)
        if foot_cs is not None and cuts:
            wall, _ = M.bin_walls(p)
            inner = prism(foot_cs.offset(-wall, m3d.JoinType.Miter), -1, H + 2)
            cuts = [union(cuts) ^ inner] if inner is not None else []
        if geo == "gfbin" and p.get("lip", True) and H > M.GF_LIP + fl + 1:
            cuts.append(gf_lip_cut(uw, ud, H) if foot_cs is None else gf_lip_cut_cs(foot_cs, H))
        cu = union(cuts)
        if cu is not None:
            solid = solid - cu
        if geo == "shaped" and ribs:
            solid = union([solid] + ribs)
        if geo in ("cup", "gfbin") and (p.get("tab") or p.get("scoop")):
            ex = bin_extras(p, g, ox, oy, H, fl, geo)
            if foot_cs is not None and ex:
                ex = [union(ex) ^ prism(foot_cs, -0.01, H + 0.01)]
            solid = union([solid] + ex)
    tcs = text_cs(doc, h)
    style = doc.plate.get("labelStyle", "engraved")
    if tcs is not None:
        if style == "raised":
            solid = union([solid, prism(tcs, H - 0.01, H + LABEL_DEPTH)])
        else:
            solid = solid - prism(tcs, H - LABEL_DEPTH, H + 1)
    if h.get("rot", 0) % 180:
        solid = solid.rotate((0, 0, 90)).translate((ud, 0, 0))
    extra = []
    for sx, sy in sockets:
        extra.append(prism(cs_circle(sx, sy, peg_r(doc) + PEG_CLEAR), -0.01, PEG_H + SOCKET_EXTRA))
    for cx, cy, v in pockets:
        extra.append(prism(dogbone(cx, cy, v, CLIP_CLEAR), H - CLIP_POCKET, H + 1))
    ex = union(extra)
    if ex is not None:
        solid = solid - ex
    if doc.plate.get("hollow") and not feet and geo not in ("tubes", "cup", "gfbin", "block", "shaped") and H >= 18:
        cav = hollow_cavity(doc, h, body_cs, bottoms, ox, oy, ud, H, sockets, pockets, adj)
        if cav is not None:
            solid = solid - cav
    if feet:
        ft = union([gf_foot(*f) for f in feet])
        thr = [cs.translate((-h["x"], -h["y"])) for cs in through_cuts(doc, h)]
        if thr:
            ft = ft - prism(union_cs(thr), -1, M.GF_BASE + 0.02)
        if doc.plate.get("gfMagnets"):
            ft = ft - union([magnet_holes(*f) for f in feet])
        solid = union([solid.translate((0, 0, M.GF_BASE)), ft])
        if doc.plate.get("gfScrews"):
            sc = [screw_holes(*f) for f in feet]
            sc = [x for x in sc if x is not None]
            if sc:
                solid = solid - union(sc)
    return solid


def bin_top(p, H, geo):
    """Top of the compartments' rim: under the stacking lip on a Gridfinity bin."""
    return H - (M.GF_LIP + 0.6 if geo == "gfbin" and p.get("lip", True) else 0.8)


def divider_top(p, H, fl):
    """Height of the dividers' tops (they're full height unless lowered)."""
    dh = p.get("divH")
    return min(H, fl + float(dh)) if dh else H


def divider_cuts(p, g, uw, ud, ox, oy, H, fl):
    """Cuts that lower, notch or slope the dividers between compartments."""
    wall, dt = M.bin_walls(p)
    x0, y0, x1, y1 = ox + wall, oy + wall, ox + g["w"] - wall, oy + g["d"] - wall
    if x1 - x0 < 1 or y1 - y0 < 1:
        return []
    top = divider_top(p, H, fl)
    out = []
    if top < H - 0.01:
        out.append(m3d.Manifold.cube((x1 - x0, y1 - y0, H + 1 - top)).translate((x0, y0, top)))
    shape = p.get("divShape", "straight")
    divs = g["divs"]
    if shape == "slope" and len(divs) > 1:
        # down to 35% of the divider height at the front, so you reach in from the front
        lo = fl + (top - fl) * 0.35
        pts = [(x, y, z) for x in (x0, x1) for y, z in ((y0, top), (y1, lo))] + \
              [(x, y, H + 1) for x in (x0, x1) for y in (y0, y1)]
        out.append(m3d.Manifold.hull_points(pts))
    elif shape == "notch":
        depth = top - fl
        for c in divs:
            cx0, cy0, cw, ch = c["x"] + ox, c["y"] + oy, c["w"], c["h"]
            # the divider to the right of this compartment, and the one in front of it
            if cx0 + cw < x1 - 0.5:
                out.append(_notch(cx0 + cw + dt / 2, cy0 + ch / 2, ch, dt, top, depth, H, along_y=True))
            if cy0 + ch < y1 - 0.5:
                out.append(_notch(cx0 + cw / 2, cy0 + ch + dt / 2, cw, dt, top, depth, H, along_y=False))
        out = [o for o in out if o is not None]
    return out


def _notch(cx, cy, length, dt, top, depth, H, along_y):
    """A round-bottomed finger notch down from the top of a divider, centred at (cx, cy)."""
    r = min(11.0, length * 0.22)
    nd = min(depth * 0.6, 2 * r + 8)
    if r < 3 or nd < r + 1:
        return None
    zc = top - nd + r
    t = dt + 2
    if along_y:      # a divider running front to back: the notch is cut across x
        box = m3d.Manifold.cube((t, 2 * r, H + 1 - zc)).translate((cx - t / 2, cy - r, zc))
        cyl = m3d.Manifold.cylinder(t, r, r, 40).rotate((0, 90, 0)).translate((cx - t / 2, cy, zc))
    else:
        box = m3d.Manifold.cube((2 * r, t, H + 1 - zc)).translate((cx - r, cy - t / 2, zc))
        cyl = m3d.Manifold.cylinder(t, r, r, 40).rotate((-90, 0, 0)).translate((cx, cy - t / 2, zc))
    return box + cyl


def bin_extras(p, g, ox, oy, H, fl, geo):
    """Label tabs at the back and scoops at the front of each compartment."""
    top = bin_top(p, H, geo)
    dtop = divider_top(p, H, fl)
    low = dtop < top - 0.5 or p.get("divShape") == "slope"
    add = []
    for c in g["divs"]:
        x0, x1 = c["x"] + ox - 0.01, c["x"] + ox + c["w"] + 0.01
        y0, y1 = c["y"] + oy - 0.01, c["y"] + oy + c["h"] + 0.01
        # with lowered dividers only the back row has a wall to hang a tab on
        if p.get("tab") and c["h"] > 25 and top - fl > 14 and not (low and c.get("j", 0) > 0):
            t = min(float(p.get("tabW") or 13.0), c["h"] * 0.4)
            pts = [(x, y, z) for x in (x0, x1) for y, z in ((y0, top), (y0 + t, top), (y0 + t, top - 1.4),
                                                             (y0, top - t - 1.4))]
            add.append(m3d.Manifold.hull_points(pts))
        if p.get("scoop") and c["h"] > 20:
            R = min(float(p.get("scoopR") or 14.0), c["h"] / 3, (top - fl) * 0.7)
            if R > 3:
                blk = m3d.Manifold.cube((x1 - x0, R, R)).translate((x0, y1 - R, fl - 0.01))
                cyl = m3d.Manifold.cylinder(x1 - x0 + 2, R, R, 48).rotate((0, 90, 0)).translate(
                    (x0 - 1, y1 - R, fl + R))
                add.append(blk - cyl)
    return add


def text_cs(doc, h):
    """The holder's label and size marks as one 2D outline (unrotated frame), or None."""
    dm = doc.dims(h)
    g, uw, ud, ox, oy = dm["g"], dm["uw"], dm["ud"], dm["ox"], dm["oy"]
    geo = h["geo"]
    parts = []
    text = (h.get("label") or "").strip()
    if text and geo not in NO_LABEL:
        # engraved along the front rim; beside the finger notch when there is one
        band = ud - (oy + g["d"] - M.EDGE) if geo != "block" else ud
        size = max(2.5, min(5.0, band * 0.6))
        x0, x1 = M.EDGE, uw - M.EDGE
        if any(c.get("notch") for c in g["cuts"]):
            x1 = max(x0 + 10, uw / 2 - 14)
        ymid = ud - band / 2
        cs = label_cs(text, x0, x1, ymid, size)
        if cs is not None and not cs.is_empty():
            parts.append(cs)
    for mk in g.get("marks") or []:
        if not mk["t"]:
            continue
        cs = label_cs(mk["t"], ox + mk["x"] - mk["w"] / 2 + 0.5, ox + mk["x"] + mk["w"] / 2 - 0.5, oy + mk["y"],
                      min(4.2, M.MARK_BAND * 0.6))
        if cs is not None and not cs.is_empty():
            parts.append(cs)
    if not parts:
        return None
    return union_cs(parts)


def inlay_solid(doc, h):
    """For two-colour labels: the text that fills the engraving, flush with the top, in the holder's
    placed frame (as holder_solid). Print it in a second colour; slicers keep it as a part of the holder."""
    tcs = text_cs(doc, h)
    if tcs is None:
        return None
    dm = doc.dims(h)
    H = float(h["h"])
    sol = prism(tcs, H - LABEL_DEPTH, H)
    if h.get("rot", 0) % 180:
        sol = sol.rotate((0, 0, 90)).translate((dm["ud"], 0, 0))
    if doc.gf_on():
        sol = sol.translate((0, 0, M.GF_BASE))
    return sol


MAGNET = (3.25, 2.4)       # radius and depth of a 6 x 2 mm magnet hole


def magnet_holes(x, y, w, d):
    """Four magnet holes under a Gridfinity foot (13 mm from the cell's middle, as the standard)."""
    cx, cy = x + w / 2, y + d / 2
    k = min(13.0, w / 2 - 5, d / 2 - 5)
    if k < 6:
        return None
    r, dp = MAGNET
    return union([prism(cs_circle(cx + sx * k, cy + sy * k, r), -0.01, dp) for sx in (-1, 1) for sy in (-1, 1)])


SCREW = (1.6, 6.0)         # an M3 screw hole up into the foot, in the middle of each magnet hole


def screw_holes(x, y, w, d):
    """Four M3 screw holes under a Gridfinity foot, where the magnet holes are, to screw bins to the plate."""
    cx, cy = x + w / 2, y + d / 2
    k = min(13.0, w / 2 - 5, d / 2 - 5)
    if k < 6:
        return None
    r, dp = SCREW
    return union([prism(cs_circle(cx + sx * k, cy + sy * k, r), -0.01, dp) for sx in (-1, 1) for sy in (-1, 1)])


def hollow_cavity(doc, h, body_cs, bottoms, ox, oy, ud, H, sockets, pockets, adj):
    """A cavity under a tall holder to save plastic: open at the bottom, stepping in as it rises so it
    prints without supports, and kept clear of every pocket floor, peg socket and clip by a solid wall."""
    wall = 2.4
    rot = h.get("rot", 0) % 180

    def turned(cs):
        return cs.rotate(90).translate((ud, 0)) if rot else cs
    base = turned(body_cs.offset(-wall, m3d.JoinType.Round))
    near = [cs_circle(sx, sy, peg_r(doc) + PEG_CLEAR + 1.6) for sx, sy in sockets]
    near += [dogbone(cx, cy, v, 1.8) for cx, cy, v in pockets]
    if near:
        base = base - union_cs(near)
    grown = [(turned(cut_cs(c, ox, oy, wall + max(0.0, adj))), z0) for c, z0 in bottoms]
    top = H - 3.0
    step, inset = 1.0, 0.8
    layers = []
    z, k = 0.0, 0
    while z < top and k < 120:
        zt = min(top, z + step)
        cs = base.offset(-inset * k, m3d.JoinType.Square) if k else base
        # keep a wall under every pocket whose floor is at or below this layer
        av = [g for g, z0 in grown if z0 - wall < zt]
        if av:
            cs = cs - union_cs(av)
        if cs.is_empty() or cs.area() < 4:
            if k > 3:
                break
        else:
            layers.append(prism(cs, z - (0.01 if k == 0 else 0), zt + 0.001))
        z += step
        k += 1
    return union(layers)


def top_cs(doc, h):
    """What is solid at the top of a holder, in its placed frame (2D)."""
    dm = doc.dims(h)
    g, uw, ud, ox, oy = dm["g"], dm["uw"], dm["ud"], dm["ox"], dm["oy"]
    if h["geo"] == "tubes":
        cs = union_cs([cs_circle(r["x"] + ox, r["y"] + oy, r["ro"]) for r in g["rings"]]) - \
            union_cs([cs_circle(r["x"] + ox, r["y"] + oy, r["ri"]) for r in g["rings"]])
    else:
        cs = cs_poly(PL.rounded_rect(0, 0, uw, ud, 3.0, 6))
        holes = [cut_cs(c, ox, oy) for c in g["cuts"]]
        holes += [cs_poly(PL.rounded_rect(q["x"] + ox, q["y"] + oy, q["w"], q["h"], 1.5, 4)) for q in g["divs"]]
        if holes:
            cs = cs - union_cs(holes)
    if h.get("rot", 0) % 180:
        cs = cs.rotate(90).translate((ud, 0))
    return cs


def seam_clip_spots(doc, h, plan):
    """Clip pockets across the seams of a holder split for the print bed: (x, y, vertical) in the
    holder's placed frame, where the top is solid on both sides of the seam."""
    if not plan or not (plan["xs"] or plan["ys"]):
        return []
    dm = doc.dims(h)
    w, d = dm["w"], dm["d"]
    top = top_cs(doc, h)
    out = []
    for vertical, seams, L in ((True, plan["xs"], d), (False, plan["ys"], w)):
        for sv in seams:
            good = []
            t = 6.0
            while t <= L - 6.0:
                cx, cy = (sv, t) if vertical else (t, sv)
                if (dogbone(cx, cy, vertical, 0.8) - top).area() < 0.05:
                    good.append(t)
                t += 2.0
            if not good:
                continue
            k = 3 if L > 180 else 2 if L > 60 else 1
            picks = []
            for q in range(k):
                want = L * (q + 0.5) / k
                c = min(good, key=lambda t: abs(t - want))
                if all(abs(c - o) > 14 for o in picks):
                    picks.append(c)
            for t in sorted(picks):
                out.append(((sv, t) if vertical else (t, sv)) + (vertical,))
    return out


def split_holder(doc, h, solid, plan):
    """Cut a holder (placed frame) into bed-sized pieces along plan's seams, with clip pockets across
    each seam. Returns [(piece solid, (x0, y0))]."""
    clips = seam_clip_spots(doc, h, plan)
    if clips:
        top = solid.bounding_box()[5]
        pk = union([prism(dogbone(x, y, v, CLIP_CLEAR), top - CLIP_POCKET, top + 1) for x, y, v in clips])
        solid = solid - pk
    dm = doc.dims(h)
    xs = [-1e4] + plan["xs"] + [1e4]
    ys = [-1e4] + plan["ys"] + [1e4]
    out = []
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            box = prism(cs_poly([(xs[i], ys[j]), (xs[i + 1], ys[j]), (xs[i + 1], ys[j + 1]), (xs[i], ys[j + 1])]),
                        -50, 1e3)
            piece = solid ^ box
            if not piece.is_empty() and piece.volume() > 1:
                if doc.plate.get("partIds", True):
                    piece = engrave_id(piece, doc.piece_id(h, len(out)), 5.0)
                out.append((piece, (max(0.0, xs[i]), max(0.0, ys[j]))))
    return out, clips


def clip_solid():
    return prism(dogbone(0, 0, True), 0, CLIP_H)


def leg_solid(doc, height):
    r = peg_r(doc)
    body = prism(cs_poly(PL.rounded_rect(-LEG / 2, -LEG / 2, LEG, LEG, 2.0, 4)), 0, height)
    peg = prism(cs_circle(0, 0, r), height, height + PEG_H)
    return union([body, peg])


def tray_leg_solid(doc, height, low_mount, cell=None):
    """A post a lift-out tray stands on: a peg on top drops into a socket under the tray. Its foot
    sits over a peg of the plate below, in a Gridfinity cell, or flat on the floor."""
    r = peg_r(doc)
    L = M.TRAY_LEG
    z0 = M.GF_BASE if cell else 0.0
    body = prism(cs_poly(PL.rounded_rect(-L / 2, -L / 2, L, L, 2.0, 4)), z0 - 0.01, height)
    peg = prism(cs_circle(0, 0, r), height - 0.01, height + PEG_H)
    parts = [body, peg]
    if cell:
        w, d = cell
        parts.append(gf_foot(-w / 2 + M.GF_GAP / 2, -d / 2 + M.GF_GAP / 2, w - M.GF_GAP, d - M.GF_GAP))
    solid = union(parts)
    if low_mount == "grid":
        solid = solid - prism(cs_circle(0, 0, r + PEG_CLEAR), -0.01, PEG_H + SOCKET_EXTRA)
    return solid


TRAY_HANDLE = (90.0, 24.0, 62.0, 15.0)      # tab length, height above the rim, slot length, slot height


def tray_rim(doc, surface):
    """The wall round a lift-out tray, with a raised handle on the left and right."""
    t = doc.tray(surface)
    T = doc.plate["t"]
    outer = cs_poly(doc.tray_outline())
    if outer.area() < 1e-6:
        outer = cs_poly(doc.tray_outline()[::-1])
    inner = cs_poly(doc.plate_poly())
    if inner.area() < 1e-6:
        inner = cs_poly(doc.plate_poly()[::-1])
    top = T + t["rim"]
    parts = [prism(outer - inner, 0, top)]
    if t.get("handles", True):
        tl, th, sl, sh = TRAY_HANDLE
        x0, y0, x1, y1 = outer.bounds()
        ym = (y0 + y1) / 2
        k = M.TRAY_RIM
        for xa in (x0, x1 - k):
            tab = prism(cs_poly([(xa, ym - tl / 2), (xa + k, ym - tl / 2), (xa + k, ym + tl / 2), (xa, ym + tl / 2)]),
                        T, top + th)
            hole = m3d.Manifold.cube((k + 2, sl, sh)).translate((xa - 1, ym - sl / 2, top + th - sh - 4))
            parts.append(tab - hole)
    return union(parts)


# ------------------------------------------------------------------ plate
def leg_points(doc):
    if doc.plate["riser"] <= 0 or doc.plate["mount"] in ("loose", "gridfinity"):
        return []
    P = doc.plate_poly()
    xs, ys = doc.tile_seams()
    pts = []
    m = LEG / 2 + 8
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            x0, y0 = xs[i], ys[j]
            tw, td = xs[i + 1] - x0, ys[j + 1] - y0
            kx = max(1, round((tw - 2 * m) / 110))
            ky = max(1, round((td - 2 * m) / 110))
            for a in range(kx + 1):
                for b in range(ky + 1):
                    x, y = x0 + m + (tw - 2 * m) * a / kx, y0 + m + (td - 2 * m) * b / ky
                    if PL.rect_inside(P, x - LEG / 2 - 2, y - LEG / 2 - 2, LEG + 4, LEG + 4):
                        pts.append((round(x, 2), round(y, 2)))
    return pts


def plate_solid(doc, surface, holders=None):
    """The whole base plate for one surface in plan coordinates, bottom at z=0 (not split).
    A lift-out tray gets a solid floor, a rim with handles, and sockets for its legs underneath."""
    with doc.on(surface):
        if not doc.is_tray(surface):
            return _plate_solid(doc, surface, holders)
        T = doc.plate["t"]
        outer = cs_poly(doc.tray_outline())
        if outer.area() < 1e-6:
            outer = cs_poly(doc.tray_outline()[::-1])
        floor = prism(outer, 0, T)
        if doc.plate["mount"] == "loose":
            body = floor
        else:
            body = union([floor, _plate_solid(doc, surface, holders).translate((0, 0, T - 0.01))])
        solid = union([body, tray_rim(doc, surface)])
        if doc.tray(surface).get("legs", True):
            r = peg_r(doc) + PEG_CLEAR
            sock = union([prism(cs_circle(sp["tx"], sp["ty"], r), -0.01, PEG_H + SOCKET_EXTRA)
                          for sp in doc.leg_spots(surface)])
            if sock is not None:
                solid = solid - sock
        return solid


def _plate_solid(doc, surface, holders=None):
    P = doc.plate_poly()
    cs = cs_poly(P)
    if cs.area() < 1e-6:
        cs = cs_poly(P[::-1])
    holders = doc.holders(surface) if holders is None else holders
    if doc.gf_on():
        return gf_plate_solid(doc, cs, holders)
    t = doc.plate["t"]
    solid = prism(cs, 0, t)
    if doc.grid_on():
        r = peg_r(doc)
        pegs = [prism(cs_circle(x, y, r), t - 0.01, t + PEG_H) for x, y in doc.grid_points()]
        # a small chamfer-like taper is left to the slicer; pegs are plain cylinders
        solid = union([solid] + pegs)
    elif doc.plate["mount"] == "fused":
        parts = [solid]
        for h in holders:
            if h["geo"] in M.NOPRINT:
                continue
            hs = holder_solid(doc, h)
            parts.append(hs.translate((h["x"], h["y"], t - 0.01)))
        solid = union(parts)
    thr = union_cs([cs for h in holders for cs in through_cuts(doc, h)])
    if not thr.is_empty():
        solid = solid - prism(thr, -1, t + PEG_H + 1)
    solid = _bump_recesses(doc, solid, holders, t)
    if surface == "floor":
        sock = [prism(cs_circle(x, y, peg_r(doc) + PEG_CLEAR), -0.01, PEG_H + SOCKET_EXTRA) for x, y in leg_points(doc)]
        s = union(sock)
        if s is not None:
            solid = solid - s
    return solid


def _bump_recesses(doc, solid, holders, top):
    """Recesses under the plate over bumps and ribs on the box floor."""
    cuts = []
    for h in holders:
        if h["geo"] != "bump":
            continue
        x, y, w, d = doc.rect(h)
        hg = min(float(h["p"].get("hgt", 3.0)) + 0.6, top - 0.8)
        if hg <= 0:
            continue
        cuts.append(prism(cs_poly(PL.rounded_rect(x - 1, y - 1, w + 2, d + 2, 1.0, 4)), -1, hg))
    u = union(cuts)
    return solid - u if u is not None else solid


def gf_plate_solid(doc, cs, holders):
    """A Gridfinity baseplate: an open frame with a pocket for every cell. Strips too thin
    for a cell stay solid, as filler against the wall."""
    f = doc.gf_floor()
    solid = prism(cs, 0, M.GF_PLATE_H)
    pockets = union([gf_pocket(c) for c in doc.gf_cells()])
    if pockets is not None:
        solid = solid - pockets
    if f > 0:
        # a solid floor under the grid carries the dovetails that lock the pieces together
        solid = union([prism(cs, 0, f + 0.01), solid.translate((0, 0, f))])
    thr = union_cs([c for h in holders for c in through_cuts(doc, h)])
    if not thr.is_empty():
        solid = solid - prism(thr, -1, M.GF_PLATE_H + f + 1)
    return _bump_recesses(doc, solid, holders, M.GF_PLATE_H + f)


def _dove_cs(sx, sy, vertical, grow=0.0):
    n, wd, dp = DOVE
    n, wd = n / 2 + grow, wd / 2 + grow
    dp = dp + grow
    if vertical:      # seam at x = sx, tab points right (+x)
        pts = [(sx - 0.01, sy - n), (sx + dp, sy - wd), (sx + dp, sy + wd), (sx - 0.01, sy + n)]
    else:             # seam at y = sy, tab points down the page (+y)
        pts = [(sx - n, sy - 0.01), (sx + n, sy - 0.01), (sx + wd, sy + dp), (sx - wd, sy + dp)]
    return cs_poly(pts)


def tile_solids(doc, surface):
    """Split the plate into bed-sized tiles. Returns [(name, solid in plan coordinates, (x0, y0))]."""
    with doc.on(surface):
        return _tile_solids(doc, surface)


def _tile_solids(doc, surface):
    whole = plate_solid(doc, surface)
    xs, ys = doc.tile_seams()
    nx, ny = len(xs) - 1, len(ys) - 1
    P = doc.plate_poly()
    top = max(doc.plate["t"] + PEG_H, M.GF_PLATE_H) + 2 + (doc.plate["t"] if doc.is_tray() else 0)
    if doc.gf_on() and doc.joined():
        top = doc.gf_floor()          # Gridfinity dovetails live in the floor; the grid above is cut straight
    big = 1e4
    # Gridfinity tiles are cut between cells; with no floor they butt together and the bins hold them in line
    joint = doc.joined() and (not doc.gf_on() or doc.gf_floor() > 0)
    tabs_into = {}           # tile index -> [tab prisms owned by its neighbour, to cut away]
    tabs_own = {}
    if joint:
        for i in range(1, nx):
            sx = xs[i]
            for j in range(ny):
                td = ys[j + 1] - ys[j]
                k = max(1, round(td / 80))
                for q in range(k):
                    sy = ys[j] + td * (q + 0.5) / k
                    if all(PL.contains(P, px, py) for px, py in ((sx - 2, sy - 8), (sx + 8, sy - 8), (sx + 8, sy + 8), (sx - 2, sy + 8))):
                        tabs_own.setdefault((i - 1, j), []).append(prism(_dove_cs(sx, sy, True), -1, top))
                        tabs_into.setdefault((i, j), []).append(prism(_dove_cs(sx, sy, True, DOVE_CLEAR), -1, top))
        for j in range(1, ny):
            sy = ys[j]
            for i in range(nx):
                tw = xs[i + 1] - xs[i]
                k = max(1, round(tw / 80))
                for q in range(k):
                    sx = xs[i] + tw * (q + 0.5) / k
                    if all(PL.contains(P, px, py) for px, py in ((sx - 8, sy - 2), (sx + 8, sy - 2), (sx + 8, sy + 8), (sx - 8, sy + 8))):
                        tabs_own.setdefault((i, j - 1), []).append(prism(_dove_cs(sx, sy, False), -1, top))
                        tabs_into.setdefault((i, j), []).append(prism(_dove_cs(sx, sy, False, DOVE_CLEAR), -1, top))
    out = []
    for j in range(ny):
        for i in range(nx):
            x0 = -big if i == 0 else xs[i]
            x1 = big if i == nx - 1 else xs[i + 1]
            y0 = -big if j == 0 else ys[j]
            y1 = big if j == ny - 1 else ys[j + 1]
            box = prism(cs_poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), -2, 1e3)
            region = union([box] + tabs_own.get((i, j), []))
            cut = union(tabs_into.get((i, j), []))
            if cut is not None:
                region = region - cut
            piece = whole ^ region
            n = j * nx + i          # the tile's place in the grid, the same number the plan and part names use
            if piece.is_empty() or piece.volume() < 1:
                continue
            if doc.plate.get("partIds", True) and nx * ny > 1:
                piece = engrave_id(piece, doc.tile_id(surface, n))
            out.append(("Tile %d" % (n + 1), piece, (xs[i], ys[j])))
    return out


# ------------------------------------------------------------------ parts list
def _key(*parts):
    return json.dumps(parts, sort_keys=True, default=str)


def parts_for(doc, surfaces=None, whole_plate=False):
    """Every printable part with world placements. Identical parts share one entry:
    {"key","name","kind","build","instances":[(x,y,z)],"meta":{"surface","holder"}}.
    The floor and lift-out trays share one world frame (the floor's), so they stack up in place;
    the lid organiser has its own."""
    parts, order = {}, []
    if surfaces is None:
        surfaces = doc.surfaces()
    P = doc.plate
    pw0, pd0 = doc.plate_size("floor")
    o0 = doc.origin("floor")

    def add(key, name, kind, build, inst, meta):
        if key not in parts:
            parts[key] = {"key": key, "name": name, "kind": kind, "build": build, "instances": [], "meta": meta}
            order.append(key)
        parts[key]["instances"].append(inst)

    common = _key(P, doc.box)
    for s in surfaces:
        if s == "lid" and not doc.box["lid"]:
            continue
        if s not in doc.d["surfaces"]:
            continue
        # each surface builds from its own copy, so background builds never share a current surface
        sd = M.Doc(doc.snapshot())
        sd.d["surface"] = s
        tray = sd.tray(s)
        pre = "Lid " if s == "lid" else (tray["name"] + " " if tray else "")
        pw, pd = sd.plate_size()
        # shift into the floor's world frame (trays are bigger than the floor in a sloped tub)
        if s == "lid":
            sx, sy = 0.0, 0.0
        else:
            os_ = sd.origin()
            sx, sy = os_[0] - o0[0], pd0 - (os_[1] - o0[1]) - pd
        holders = list(sd.holders(s))
        gf = sd.gf_on()
        riser = P["riser"] if s == "floor" and P["mount"] not in ("loose", "gridfinity") else 0.0
        z_plate = riser + sd.surface_z(s) if s != "lid" else 0.0
        z_h = sd.base_z(s)
        if gf and tray:
            z_h = sd.surface_z(s) + P["t"]
        skey = _key(common, s, sd.surface_z(s), tray)
        if P["mount"] != "loose" or tray:
            hkey = _key([(h["geo"], h["p"], h["h"], h["x"], h["y"], h.get("rot"), h.get("through")) for h in holders],
                        sd.leg_spots(s) if tray else None)
            pname = (tray["name"] + " floor") if tray else pre + "Base plate"
            if whole_plate:
                key = _key("plate", skey, hkey)
                add(key, pname, "plate",
                    (lambda sd=sd, s=s, pd=pd: to_world(plate_solid(sd, s), pd)), (sx, sy, z_plate), {"surface": s})
            else:
                key0 = _key("tiles", skey, hkey)
                nx, ny, tw, td = sd.tiles()
                cache = {}

                def tiles(sd=sd, s=s, key0=key0, cache=cache):
                    if key0 not in cache:
                        cache[key0] = tile_solids(sd, s)
                    return cache[key0]
                for k in range(max(1, nx * ny)):
                    key = _key(key0, k)
                    label = ("%s, tile %d" % (pname, k + 1)) if nx * ny > 1 else pname
                    if not tray:
                        label = "%sPlate tile %d" % (pre, k + 1)
                    if nx * ny > 1:
                        label += " [%s]" % sd.tile_id(s, k)
                    # each tile is placed where it sits; build() returns it in world coordinates
                    add(key, label, "plate",
                        (lambda k=k, tiles=tiles, pd=pd: _tile_world(tiles(), k, pd)), (sx, sy, z_plate),
                        {"surface": s, "tile": k})
        if tray and tray.get("legs", True):
            low = sd.below(s)
            ld = M.Doc(doc.snapshot())
            ld.d["surface"] = low
            zl = ld.base_z(low) if not ld.gf_on() else (ld.gf_floor(low) if low == "floor" else ld.surface_z(low) + P["t"])
            lpd = ld.plate_size()[1]
            lo = ld.origin()
            lsx, lsy = lo[0] - o0[0], pd0 - (lo[1] - o0[1]) - lpd
            hgt = sd.surface_z(s) - zl
            mount = P["mount"]
            for sp in sd.leg_spots(s):
                cell = (sp["r"][2] + M.GF_GAP, sp["r"][3] + M.GF_GAP) if ld.gf_on() else None
                add(_key("trayleg", round(hgt, 2), mount, cell, P["grid"]), "%sleg" % pre, "leg",
                    (lambda hgt=hgt, mount=mount, cell=cell: tray_leg_solid(doc, hgt, mount, cell)),
                    (lsx + sp["x"], lsy + lpd - sp["y"], zl), {"surface": s})
        if P["mount"] == "fused":
            continue
        for h in holders:
            if h["geo"] in M.NOPRINT:
                continue
            sockets, pockets, feet = holder_extras(sd, h, s)
            dm = sd.dims(h)
            key = _key("holder", h["geo"], h["p"], h["h"], h.get("rot", 0) % 180, h.get("through"), sockets, pockets,
                       feet, P["grid"], P["roundGrid"] and sd.grid_on(), gf, h.get("label"),
                       dm["uw"], dm["ud"])
            name = pre + (h["name"] or M.GEO_NAMES[h["geo"]])
            meta = {"surface": s, "holder": h["id"], "cat": h["cat"]}
            plan = sd.split_plan(h)
            zb = z_h + (M.GF_BASE if gf else 0.0)
            if plan and (plan["xs"] or plan["ys"]):
                # too big for the bed: one part per piece, each placed where it sits in the holder
                n = plan["n"]
                cache = {}

                def pieces(h=dict(h), sk=sockets, pk=pockets, ft=feet, plan=plan, cache=cache, sd=sd):
                    if "p" not in cache:
                        cache["p"] = split_holder(sd, h, holder_solid(sd, h, sk, pk, ft), plan)
                    return cache["p"]
                for k in range(n):
                    add(_key(key, "piece", k, plan), "%s, piece %d of %d [%s]" % (name, k + 1, n, sd.piece_id(h, k)), "holder",
                        (lambda k=k, pieces=pieces, d=dm["d"]: _piece_world(pieces()[0], k, d)),
                        (sx + h["x"], sy + pd - h["y"] - dm["d"], z_h), dict(meta, piece=k))
                for x, y, v in seam_clip_spots(sd, h, plan):
                    add(_key("clip", v), pre + "Clip", "clip",
                        (lambda v=v: to_world(prism(dogbone(0, 0, v), 0, CLIP_H), 0)),
                        (sx + h["x"] + x, sy + pd - (h["y"] + y), zb + h["h"] - CLIP_POCKET), {"surface": s, "clip": True})
                continue
            add(key, name, "holder",
                (lambda h=dict(h), sk=sockets, pk=pockets, ft=feet, d=dm["d"], sd=sd:
                 to_world(holder_solid(sd, h, sk, pk, ft), d)),
                (sx + h["x"], sy + pd - h["y"] - dm["d"], z_h), meta)
            if P.get("labelStyle") == "inlay" and (h.get("label") or dm["g"].get("marks")):
                add(_key(key, "inlay"), name + " (label inlay)", "inlay",
                    (lambda h=dict(h), d=dm["d"], sd=sd: to_world(inlay_solid(sd, h), d)),
                    (sx + h["x"], sy + pd - h["y"] - dm["d"], z_h), dict(meta, pair=key))
        # clips sit in pockets at the top of their holders, at the lower of the two tops
        zb = z_h + (M.GF_BASE if gf else 0.0)
        hs = {h["id"]: h for h in holders}
        for c in sd.clips(s):
            top = min(hs[c["a"]]["h"], hs[c["b"]]["h"])
            add(_key("clip", c["v"]), pre + "Clip", "clip",
                (lambda v=c["v"]: to_world(prism(dogbone(0, 0, v), 0, CLIP_H), 0)),
                (sx + c["x"], sy + pd - c["y"], zb + top - CLIP_POCKET), {"surface": s, "clip": True})
        if s == "floor":
            for x, y in leg_points(sd):
                add(_key("leg", riser, P["grid"]), "Riser leg", "leg", (lambda r=riser: leg_solid(doc, r)),
                    (sx + x, sy + pd - y, 0.0), {"surface": s})
    return [parts[k] for k in order]


def _piece_world(pieces, k, d):
    if k >= len(pieces):
        return None
    return to_world(pieces[k][0], d)


def _tile_world(tiles, k, pd):
    t = next((t for t in tiles if t[0] == "Tile %d" % (k + 1)), None)
    return None if t is None else to_world(t[1], pd)


# ------------------------------------------------------------------ mesh access
def solid_to_arrays(s):
    if s is None:
        return None
    mesh = s.to_mesh()
    return np.asarray(mesh.vert_properties, np.float32)[:, :3], np.asarray(mesh.tri_verts, np.uint32)


class PartCache:
    """Builds part solids once and reuses them (keyed by the part's geometry key)."""

    def __init__(self):
        self._c = {}
        self._lock = threading.Lock()

    def get(self, part):
        with self._lock:
            if part["key"] in self._c:
                return self._c[part["key"]]
        try:
            arr = solid_to_arrays(part["build"]())
        except Exception as e:          # a bad build shouldn't take the app down
            arr = None
            part["meta"]["error"] = str(e)
        with self._lock:
            if len(self._c) > 400:
                self._c.clear()
            self._c[part["key"]] = arr
        return arr

    def has(self, key):
        with self._lock:
            return key in self._c
