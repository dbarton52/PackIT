"""Tool trays: Gridfinity or plain bins with pockets for several saved tools.

A tray is any Gridfinity or flat bin whose "tools" list is not empty:

  b["tools"] = [{"ref": shape id, "x", "y": centre in the bin (mm, from its front-left
                 corner), "rot": degrees, "mirror": bool, "sink": mm or None,
                 "clearance": mm or None, "grab": None or a toolshape.GRABS key,
                 "lower": mm or None (sit the tool's pocket this much lower than usual),
                 "lowerW": mm or None (how far the top is cut down round a lowered tool; None = LOWER_W),
                 cord settings (CORD_DEFAULTS keys; None = the tool's own default)}]
  b["tray"]  = tray settings (TRAY_DEFAULTS), with "cuts": shapes you drew on the top (see SHAPE CUTS below)

A corded tool can have its own cord well (a round, deep pocket with a finger scoop, joined to the
tool's pocket by a channel where the cord leaves the tool), share one cord bay along an edge of
the tray with the other corded tools, or have its cord wrapped round it: the tool's pocket is
lowered into a wider, shallower space so the cord winds round the tool's sides while the outer
walls stay full height. Where the cord leaves the tool is a point on its outline ("cordAt", in the
tool's own frame), or the middle of its left or right end.

The tool shapes themselves live in doc.d["tools"] (a copy of each library tool the
layout uses), so a layout file opens the same on any computer.

This module holds the rules (sizes, heights, spacing checks, arranging); the solid
is built in geometry.tool_tray_solid. No Qt.
"""

import copy
import math

from . import model as M
from . import toolshape as T

MIN_WEB = 1.6           # thinnest wall left between two pockets (4 lines of a 0.4 mm nozzle)
EDGE_GAP = 0.8          # extra room between a pocket and the bin's inner wall
UNDER = 0.6             # material kept between the deepest pocket and the floor
NOTCH_R = 11.0
DIP_W, DIP_IN, DIP_OUT, DIP_DEEP = 24.0, 14.0, 10.0, 4.0
TOP_ROOM = 1.0          # gap between a tool's top and the bin stacked above

HOLDER_WALLS = [("flush", "None: tools stick up, the lid closes over them"),
                ("stack", "A rim tall enough to stack another holder or bin on top")]
WALL_MODES = [("clear", "Tall enough to stack another bin on top"), ("flush", "Low: tools stick up, nothing stacks"),
              ("custom", "Custom height")]
TOPS = [("own", "Each tool sinks by its own amount"), ("level", "Line up the tool tops")]
CHANNELS = [("none", "None"), ("x", "Left to right"), ("y", "Front to back")]
TRAY_DEFAULTS = {"walls": "clear", "wallH": None, "tops": "own", "protrude": None,
                 "channel": "none", "channelPos": None, "channelW": 22.0,
                 "bayEdge": "back", "bayW": None, "bayDepth": None}

# cords
CORD_MODES = [("none", "None"), ("well", "Own cord well"), ("bay", "Shared cord bay"),
              ("wrap", "Wrap it round the tool")]
CORD_PRESETS = [("light", "Light: 6 ft, 5 mm thick (soldering iron, glue gun)", 1828.8, 5.0),
                ("medium", "Medium: 6 ft, 7 mm thick (drill, jigsaw, sander)", 1828.8, 7.0),
                ("heavy", "Heavy-duty: 10 ft, 9 mm thick (grinder, circular saw)", 3048.0, 9.0)]
CORD_ENDS = [("a", "Left end"), ("b", "Right end")]
CORD_PLACES = [("end", "Straight out from where the cord leaves"), ("side_a", "Beside the tool, one side"),
               ("side_b", "Beside the tool, other side")]
BAY_EDGES = [("back", "Back"), ("front", "Front"), ("left", "Left"), ("right", "Right")]
CORD_DEFAULTS = {"cord": "none", "cordLen": 1828.8, "cordDia": 7.0, "cordEnd": "b", "cordPlace": "end",
                 "cordWellD": None, "cordWellDepth": None, "cordAt": None, "cordWrapW": None, "cordWrapDepth": None}
CORD_KEYS = tuple(CORD_DEFAULTS)
COIL = 2.5              # a loosely coiled cord takes about 2.5 times its own volume
WRAP = 1.6              # a cord wound round a tool packs tighter than a loose coil
WELL_GAP = 6.0          # channel length between a tool's pocket and its own well
CH_LEAD = 2.0           # web between a channel's bend and the tool's pocket
SCOOP_R = 11.0          # finger scoop on the rim of a cord well
LOWER_W = 12.0          # how far the top is cut down round a lowered tool, unless you say


def is_tray(b):
    return bool(b.get("tools")) or bool(b.get("tray"))


def settings(b):
    s = dict(TRAY_DEFAULTS)
    s.update(b.get("tray") or {})
    return s


def shape(doc, ref):
    return (doc.d.get("tools") or {}).get(ref)


def tool_opts(doc, b, t):
    """Resolved per-tool values: (shape, clearance, sink, grab, protrude)."""
    sh = shape(doc, t["ref"])
    if sh is None:
        return None
    dfl = T.defaults(sh)
    clr = float(t["clearance"] if t.get("clearance") is not None else dfl["clearance"])
    h = float(sh["size"][2])
    st = settings(b)
    if st["tops"] == "level":
        sink = max(0.5, h - level_protrude(doc, b))
    elif t.get("sink") is not None:
        sink = float(t["sink"])
    else:
        sink = h * float(dfl["sinkPct"]) / 100.0
    sink = max(0.5, min(sink, h))
    grab = t.get("grab") or dfl["grab"]
    return sh, clr, sink, grab, h - sink


def level_protrude(doc, b):
    st = settings(b)
    if st.get("protrude") is not None:
        return float(st["protrude"])
    hs = [float(shape(doc, t["ref"])["size"][2]) for t in b.get("tools") or [] if shape(doc, t["ref"])]
    return round(min(hs) * 0.5, 1) if hs else 5.0


# ------------------------------------------------------------------ footprints (2D)
def _cs():
    import manifold3d as m3d
    return m3d


def placed(cs, t):
    """Move a CrossSection from the tool frame to its place in the bin."""
    if t.get("mirror"):
        cs = cs.mirror((0, 1))
    if t.get("rot"):
        cs = cs.rotate(float(t["rot"]))
    return cs.translate((float(t["x"]), float(t["y"])))


def outline_cs(sh, clr):
    m3d = _cs()
    cs = m3d.CrossSection([p for p in sh["outline"] if len(p) >= 3], m3d.FillRule.EvenOdd)
    return cs.offset(clr, m3d.JoinType.Round) if clr > 0 else cs


def _bbox(sh):
    pts = [p for poly in sh["outline"] for p in poly]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _end_centre(sh, end):
    """Centre line (y) of the tool near one end, in its own frame."""
    x0, y0, x1, y1 = _bbox(sh)
    xe = x0 if end == "a" else x1
    near = [p for poly in sh["outline"] for p in poly if abs(p[0] - xe) < max(6.0, (x1 - x0) * 0.08)]
    if not near:
        return (y0 + y1) / 2
    return (min(p[1] for p in near) + max(p[1] for p in near)) / 2


def grab_cs(sh, clr, grab):
    """Finger access cut around a tool (tool frame), or None."""
    m3d = _cs()
    x0, y0, x1, y1 = _bbox(sh)
    if grab == "notches":
        cx = (x0 + x1) / 2
        return (m3d.CrossSection.circle(NOTCH_R, 48).translate((cx, y0 - clr)) +
                m3d.CrossSection.circle(NOTCH_R, 48).translate((cx, y1 + clr)))
    if grab in ("end_a", "end_b"):
        end = grab[-1]
        yc = _end_centre(sh, end)
        if end == "a":
            xa, xb = x0 - clr - DIP_OUT, x0 + DIP_IN
        else:
            xa, xb = x1 - DIP_IN, x1 + clr + DIP_OUT
        return m3d.CrossSection([T._rrect(xa, yc - DIP_W / 2, xb, yc + DIP_W / 2, DIP_W / 2 - 0.01)])
    return None


def footprint(doc, b, t, with_grab=True, bay_leg=True):
    """(pocket, grab) CrossSections of a placed tool in bin coordinates (grab may be None).
    The grab part includes the tool's cord well and channel, if it has them."""
    o = tool_opts(doc, b, t)
    if o is None:
        return None, None
    sh, clr, sink, grab, _ = o
    pocket = placed(outline_cs(sh, clr), t)
    if not with_grab:
        return pocket, None
    g = grab_cs(sh, clr, grab)
    g = placed(g, t) if g is not None else None
    for part in cord_parts(doc, b, t, bay_leg=bay_leg):
        g = part["cs"] if g is None else g + part["cs"]
    return pocket, g


# ------------------------------------------------------------------ cords
def cord(doc, t):
    """The tool's cord settings: its own, else the saved tool's defaults, else CORD_DEFAULTS."""
    sh = shape(doc, t["ref"]) or {}
    dfl = sh.get("defaults") or {}
    c = {}
    for k, v in CORD_DEFAULTS.items():
        if t.get(k) is not None:
            c[k] = t[k]
        elif dfl.get(k) is not None:
            c[k] = dfl[k]
        else:
            c[k] = v
    if c["cord"] not in dict(CORD_MODES):
        c["cord"] = "none"
    if c["cordEnd"] not in dict(CORD_ENDS):
        c["cordEnd"] = "b"
    if c["cordPlace"] not in dict(CORD_PLACES):
        c["cordPlace"] = "end"
    c["cordLen"] = max(100.0, float(c["cordLen"]))
    c["cordDia"] = max(2.0, min(25.0, float(c["cordDia"])))
    at = c.get("cordAt")
    try:
        c["cordAt"] = (float(at[0]), float(at[1])) if at is not None else None
    except (TypeError, ValueError, IndexError):
        c["cordAt"] = None
    return c


def preset_of(c):
    """The CORD_PRESETS key that matches a cord's length and thickness, or None (custom)."""
    for k, _, L, dia in CORD_PRESETS:
        if abs(c["cordLen"] - L) < 1.0 and abs(c["cordDia"] - dia) < 0.05:
            return k
    return None


def coil_volume(c):
    """mm³ a loosely coiled cord fills."""
    return COIL * math.pi * (c["cordDia"] / 2) ** 2 * c["cordLen"]


def default_cord_depth(dia):
    return min(max(5.0 * dia, 20.0), 40.0)


def channel_width(c):
    return max(5.0, c["cordDia"] + 2.0)


def well_size(doc, b, t, c=None, o=None):
    """(diameter, depth) of a tool's own cord well, in mm. The well is at least as deep as the tool's
    pocket (it's free depth: the holder is that thick anyway) and wide enough for the coil, never
    tighter than about ten times the cord's thickness across."""
    c = c or cord(doc, t)
    o = o or tool_opts(doc, b, t)
    pocket = (o[2] + o[1]) if o else 0.0
    depth = float(c["cordWellDepth"]) if c.get("cordWellDepth") else max(default_cord_depth(c["cordDia"]), pocket)
    depth = max(5.0, min(depth, 80.0))
    dmin = max(40.0, 10.0 * c["cordDia"])
    area = coil_volume(c) / depth
    D = float(c["cordWellD"]) if c.get("cordWellD") else max(dmin, math.sqrt(4.0 * area / math.pi))
    return max(10.0, D), depth


def _stadium(pts, r):
    """Round-ended strip along a polyline (tool or bin frame), as a CrossSection."""
    m3d = _cs()
    out = m3d.CrossSection()
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        seg = (m3d.CrossSection.circle(r, 32).translate((ax, ay)) +
               m3d.CrossSection.circle(r, 32).translate((bx, by))).hull()
        out = out + seg
    return out


def _place_pt(t, x, y):
    """A point from the tool frame to the bin (same as placed() for a CrossSection)."""
    if t.get("mirror"):
        y = -y
    a = math.radians(float(t.get("rot") or 0.0))
    ca, sa = math.cos(a), math.sin(a)
    return x * ca - y * sa + float(t["x"]), x * sa + y * ca + float(t["y"])


def _rings(sh):
    return [[(float(x), float(y)) for x, y in poly] for poly in sh["outline"] if len(poly) >= 3]


def _inside(rings, x, y):
    """Even-odd test: is (x, y) inside the tool's outline?"""
    hit = False
    for ring in rings:
        n = len(ring)
        for k in range(n):
            (ax, ay), (bx, by) = ring[k], ring[(k + 1) % n]
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                hit = not hit
    return hit


def snap_to_outline(sh, x, y):
    """The point on the tool's outline nearest (x, y), in its own frame: (px, py, ring, segment)."""
    best = None
    for ri, ring in enumerate(_rings(sh)):
        n = len(ring)
        for k in range(n):
            (ax, ay), (bx, by) = ring[k], ring[(k + 1) % n]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            u = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
            px, py = ax + u * dx, ay + u * dy
            d2 = (px - x) ** 2 + (py - y) ** 2
            if best is None or d2 < best[0]:
                best = (d2, px, py, ri, k)
    if best is None:
        return x, y, None, None
    return best[1], best[2], best[3], best[4]


def cord_exit(sh, c):
    """Where the cord leaves the tool, in its own frame: ((x, y) on the outline, (ux, uy) pointing out of
    the tool). A picked point is snapped to the outline; the direction is the outline's outward normal
    there, smoothed over about 8 mm each way and squared up to the nearest axis when it's within 25°."""
    x0, y0, x1, y1 = _bbox(sh)
    if c.get("cordAt") is None:
        end = c.get("cordEnd", "b")
        return ((x0 if end == "a" else x1), _end_centre(sh, end)), ((-1.0 if end == "a" else 1.0), 0.0)
    px, py, ri, k = snap_to_outline(sh, *c["cordAt"])
    if ri is None:
        return (px, py), (1.0, 0.0)
    ring = _rings(sh)[ri]
    n = len(ring)

    def walk(step, dist=8.0):
        # the point about `dist` mm along the outline from the picked one, forwards (+1) or back (-1)
        cur, left = (px, py), dist
        idx = (k + 1) % n if step > 0 else k
        for _ in range(n):
            q = ring[idx]
            seg = math.hypot(q[0] - cur[0], q[1] - cur[1])
            if seg >= left and seg > 1e-9:
                f = left / seg
                return cur[0] + (q[0] - cur[0]) * f, cur[1] + (q[1] - cur[1]) * f
            left -= seg
            cur = q
            idx = (idx + step) % n
        return cur
    (ax, ay), (bx, by) = walk(-1), walk(1)
    tx, ty = bx - ax, by - ay
    L = math.hypot(tx, ty)
    if L < 1e-6:
        ux, uy = px - (x0 + x1) / 2, py - (y0 + y1) / 2
    else:
        ux, uy = ty / L, -tx / L
    rings = _rings(sh)
    if _inside(rings, px + ux * 1.0, py + uy * 1.0) and not _inside(rings, px - ux * 1.0, py - uy * 1.0):
        ux, uy = -ux, -uy
    L = math.hypot(ux, uy) or 1.0
    ux, uy = ux / L, uy / L
    for ax_, ay_ in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
        if ux * ax_ + uy * ay_ > math.cos(math.radians(25.0)):
            ux, uy = ax_, ay_
            break
    return (px, py), (ux, uy)


def exit_side(sh, c):
    """A word for which side of the tool (as drawn in My tools) the cord leaves from."""
    (px, py), (ux, uy) = cord_exit(sh, c)
    if abs(ux) >= abs(uy):
        return "right end" if ux > 0 else "left end"
    return "back" if uy > 0 else "front"


def _side_dir(u):
    """The direction across a cord's exit that "one side" means: towards +y, or +x for a cord leaving
    straight back or forward."""
    ux, uy = u
    vx, vy = -uy, ux
    if vy < -1e-9 or (abs(vy) <= 1e-9 and vx < 0):
        vx, vy = -vx, -vy
    return vx, vy


def _cord_layout(sh, clr, c, D):
    """Where a cord leaves the tool and where its well goes, in the tool's own frame:
    (start, bend, well centre or None, scoop centre or None, leg end or None). start is just inside the
    pocket at the cord's exit; bend is just outside it."""
    (px, py), (ux, uy) = cord_exit(sh, c)
    chw = channel_width(c)
    start = (px - ux * 2.0, py - uy * 2.0)
    lead = clr + chw / 2 + CH_LEAD
    bend = (px + ux * lead, py + uy * lead)
    if c["cord"] != "well":
        return start, bend, None, None, None
    R = D / 2
    if c["cordPlace"] == "end":
        a = clr + WELL_GAP + R
        cen = (px + ux * a, py + uy * a)
        scoop = (cen[0] + ux * (R - SCOOP_R * 0.35), cen[1] + uy * (R - SCOOP_R * 0.35))
        return start, bend, cen, scoop, None
    vx, vy = _side_dir((ux, uy))
    # how far the tool reaches across the exit, each way, measured from the exit point
    across = [(x - px) * vx + (y - py) * vy for ring in _rings(sh) for x, y in ring] or [0.0]
    off = (max(across) + clr + WELL_GAP + R) if c["cordPlace"] == "side_a" else (min(across) - clr - WELL_GAP - R)
    a = lead + chw / 2 - R
    cen = (px + ux * a + vx * off, py + uy * a + vy * off)
    leg = (bend[0] + vx * off, bend[1] + vy * off)
    scoop = (cen[0] - ux * (R - SCOOP_R * 0.35), cen[1] - uy * (R - SCOOP_R * 0.35))
    return start, bend, cen, scoop, leg


def _perimeter(cs):
    return sum(math.hypot(b_[0] - a[0], b_[1] - a[1])
               for poly in cs.to_polygons() for a, b_ in zip(poly, list(poly[1:]) + [poly[0]]))


def wrap_size(doc, b, t, c=None, o=None):
    """(width, depth) of the space round a tool that its cord wraps into, in mm. The tool's pocket sits
    `depth` lower than usual and the space reaches `width` out from the pocket all round. Sized so the
    wound cord fits; never narrower than about 2.5 cords plus room for a finger."""
    c = c or cord(doc, t)
    o = o or tool_opts(doc, b, t)
    dia = c["cordDia"]
    if c.get("cordWrapDepth"):
        h = float(c["cordWrapDepth"])
    else:
        h = min(max(3.0 * dia, 12.0), 30.0)
        if o:
            # the tool should reach the top of the space, so the cord winds round the tool, not over it
            body = float(o[0]["size"][2]) - o[2]
            h = min(h, max(2.0 * dia + 1.0, body))
    h = max(3.0, min(h, 80.0))
    wmin = max(12.0, 2.5 * dia + 3.0)
    if c.get("cordWrapW"):
        return max(3.0, float(c["cordWrapW"])), h
    P0 = _perimeter(outline_cs(o[0], o[1])) if o else 300.0
    V = WRAP * math.pi * (dia / 2) ** 2 * c["cordLen"]
    # W * h * (P0 + pi W) = V: the space's cross-section times the length of its middle line
    W = (-h * P0 + math.sqrt((h * P0) ** 2 + 4.0 * math.pi * h * V)) / (2.0 * math.pi * h)
    return max(wmin, W), h


def lowered(t, c=None):
    """How much lower than usual a tool is set by hand ("lower"), in mm. For a tool whose cord wraps round it
    this is on top of the wrap space's own depth: the tool and its wrap space go down together."""
    try:
        return max(0.0, min(150.0, float(t.get("lower") or 0.0)))
    except (TypeError, ValueError):
        return 0.0


def lower_width(t):
    """How far the top is cut down round a lowered tool (mm); 0 = the pocket just goes deeper."""
    w = t.get("lowerW")
    return LOWER_W if w is None else max(0.0, min(60.0, float(w)))


def tool_drop(doc, b, t, c=None, o=None):
    """How much lower than usual a tool's pocket sits (mm): the depth of its cord wrap space, or how much
    you lowered it, else 0."""
    c = c or cord(doc, t)
    if c["cord"] != "wrap":
        return lowered(t, c) + area_drop(b, t)
    return wrap_size(doc, b, t, c, o)[1] + lowered(t, c) + area_drop(b, t)


def step_parts(doc, b, t, o=None, c=None):
    """The cut-down area round a lowered tool, in bin coordinates: [{"kind": "step", "cs", "depth"}], or []."""
    o = o or tool_opts(doc, b, t)
    if o is None:
        return []
    drop = lowered(t, c or cord(doc, t))
    W = lower_width(t)
    if drop <= 0 or W <= 0:
        return []
    sh, clr = o[0], o[1]
    return [{"kind": "step", "cs": placed(outline_cs(sh, clr + W), t), "depth": drop + area_drop(b, t)}]


def pocket_depth(doc, b, t, o=None):
    """How deep a tool's pocket goes below the insert's top, its clearance and any drop included."""
    o = o or tool_opts(doc, b, t)
    if o is None:
        return 0.0
    return o[2] + o[1] + tool_drop(doc, b, t, o=o)


def tool_up(doc, b, t, o=None):
    """How far a tool sticks up above the insert's top (less when its pocket sits lower)."""
    o = o or tool_opts(doc, b, t)
    if o is None:
        return 0.0
    return max(0.0, o[4] - tool_drop(doc, b, t, o=o))


def cord_parts(doc, b, t, bay_leg=True):
    """The cuts that hold a tool's cord, in bin coordinates: a list of
    {"kind": "well" | "scoop" | "channel" | "leg" | "wrap" | "step", "cs": CrossSection, "depth": mm below the
     insert's top, "bowl": (x, y, radius) for a well}. A lowered tool's cut-down area ("step") is included too.
    Empty for a tool with neither."""
    o = tool_opts(doc, b, t)
    if o is None:
        return []
    c = cord(doc, t)
    parts = step_parts(doc, b, t, o, c)
    if c["cord"] == "none":
        return parts
    m3d = _cs()
    sh, clr, sink, _, _ = o
    pocket_d = sink + clr
    chw = channel_width(c)
    # a lowered tool's cord leaves it lower down too
    ch_depth = min(pocket_d, max(c["cordDia"] + 3.0, 6.0)) + lowered(t, c) + area_drop(b, t)
    if c["cord"] == "well":
        D, depth = well_size(doc, b, t, c, o)
        start, bend, cen, scoop, leg = _cord_layout(sh, clr, c, D)
        path = [start, cen] if c["cordPlace"] == "end" else [start, bend, leg]
        parts.append({"kind": "channel", "cs": placed(_stadium(path, chw / 2), t), "depth": min(ch_depth, depth)})
        wx, wy = _place_pt(t, *cen)
        parts.append({"kind": "well", "cs": m3d.CrossSection.circle(D / 2, 96).translate((wx, wy)), "depth": depth,
                      "bowl": (wx, wy, D / 2)})
        sx, sy = _place_pt(t, *scoop)
        parts.append({"kind": "scoop", "cs": m3d.CrossSection.circle(SCOOP_R, 48).translate((sx, sy)),
                      "depth": depth * 0.6})
        return parts
    if c["cord"] == "wrap":
        # a wider, shallower space round the pocket, and a notch down from its floor where the cord leaves
        W, h = wrap_size(doc, b, t, c, o)
        band = outline_cs(sh, clr + W)
        low = lowered(t, c) + area_drop(b, t)
        parts.append({"kind": "wrap", "cs": placed(band, t), "depth": h + low})
        start, bend, _, _, _ = _cord_layout(sh, clr, c, 0.0)
        parts.append({"kind": "channel", "cs": placed(_stadium([start, bend], chw / 2), t),
                      "depth": h + ch_depth})     # ch_depth already includes the lowering
        return parts
    # shared bay: a channel out of the cord exit, then straight to the bay
    br = bay_rect(doc, b)
    start, bend, _, _, _ = _cord_layout(sh, clr, c, 0.0)
    parts.append({"kind": "channel", "cs": placed(_stadium([start, bend], chw / 2), t), "depth": ch_depth})
    if br is not None and bay_leg:
        p = _place_pt(t, *bend)
        edge = settings(b)["bayEdge"]
        x0, y0, x1, y1 = br
        # straight towards the bay, stopping just inside it (no leg when the bend is in the bay already)
        q = {"back": (p[0], max(p[1], y0 + 1.0)), "front": (p[0], min(p[1], y1 - 1.0)),
             "left": (min(p[0], x1 - 1.0), p[1]), "right": (max(p[0], x0 + 1.0), p[1])}[edge]
        if math.hypot(q[0] - p[0], q[1] - p[1]) > 0.01:
            parts.append({"kind": "leg", "cs": _stadium([p, q], chw / 2), "depth": ch_depth})
    return parts


def cord_depth(doc, b, t):
    """How deep the deepest cord cut for a tool goes below the insert's top (0 without a cord)."""
    return max([p["depth"] for p in cord_parts(doc, b, t, bay_leg=False)] or [0.0])


def bay_tools(doc, b):
    return [t for t in b.get("tools") or [] if shape(doc, t["ref"]) and cord(doc, t)["cord"] == "bay"]


def bay_size(doc, b, length=None):
    """(width across, depth) of the shared cord bay in mm, or None when no tool uses it.
    length: the bay's length along its edge (defaults to the bin's inside length on that edge)."""
    ts = bay_tools(doc, b)
    if not ts:
        return None
    st = settings(b)
    cs = [cord(doc, t) for t in ts]
    big = max(c["cordDia"] for c in cs)
    depth = float(st["bayDepth"]) if st.get("bayDepth") else default_cord_depth(big)
    depth = max(5.0, min(depth, 80.0))
    if length is None:
        inset = inner_inset(doc, b)
        length = (b["w"] if st["bayEdge"] in ("back", "front") else b["d"]) - 2 * inset
    length = max(10.0, length)
    if st.get("bayW"):
        W = float(st["bayW"])
    else:
        W = max(40.0, 8.0 * big, sum(coil_volume(c) for c in cs) / depth / length)
    return W, depth


def bay_rect(doc, b):
    """(x0, y0, x1, y1) of the shared cord bay in bin coordinates, or None."""
    bs = bay_size(doc, b)
    if bs is None:
        return None
    W = bs[0]
    inset = inner_inset(doc, b)
    e = settings(b)["bayEdge"]
    x0, y0, x1, y1 = inset, inset, b["w"] - inset, b["d"] - inset
    if e == "back":
        return x0, max(y0, y1 - W), x1, y1
    if e == "front":
        return x0, y0, x1, min(y1, y0 + W)
    if e == "left":
        return x0, y0, min(x1, x0 + W), y1
    return max(x0, x1 - W), y0, x1, y1


def tool_area(doc, b):
    """(x0, y0, x1, y1): where pockets may go, inside the walls and clear of the cord bay."""
    ins = inner_inset(doc, b) + EDGE_GAP
    x0, y0, x1, y1 = ins, ins, b["w"] - ins, b["d"] - ins
    br = bay_rect(doc, b)
    if br is not None:
        e = settings(b)["bayEdge"]
        if e == "back":
            y1 = br[1] - MIN_WEB
        elif e == "front":
            y0 = br[3] + MIN_WEB
        elif e == "left":
            x0 = br[2] + MIN_WEB
        else:
            x1 = br[0] - MIN_WEB
    return x0, y0, x1, y1


def channel_rect(doc, b):
    st = settings(b)
    if st["channel"] not in ("x", "y"):
        return None
    w = max(8.0, float(st.get("channelW") or 22.0))
    inset = inner_inset(doc, b)
    if st["channel"] == "x":
        c = st["channelPos"] if st.get("channelPos") is not None else b["d"] / 2
        return (inset, c - w / 2, b["w"] - inset, c + w / 2)
    c = st["channelPos"] if st.get("channelPos") is not None else b["w"] / 2
    return (c - w / 2, inset, c + w / 2, b["d"] - inset)


def inner_inset(doc, b):
    """How far in from the bin's outside edge the pockets may start."""
    w = doc.wall(b)
    st = settings(b)
    stacks = st["walls"] != "flush"
    if has_rim(b):
        return max(w, rim_thickness(doc, b)) + 0.05
    if b["kind"] == "gf":
        return max(w, 2.6 if stacks else w) + 0.05
    return (max(w, 3.2) if stacks else w) + 0.05


# ------------------------------------------------------------------ a holder's stacking rim
# A shaped holder in a tool box can have a rim that reaches past its tallest tool, so something can stack on it
# ("holderWalls": "stack"). A tall thin wall bows outward in the middle, so a tall rim is thicker, and has ribs
# inside it. Two tray settings, both optional:
#   "rimT": the rim's thickness (mm); None works it out from the rim's height and the room round the tools
#   "ribs": False for no ribs
RIM_T = 3.2             # the thinnest rim PackIT chooses
RIM_T_TALL = 4.8        # and the thickest
RIM_T_RANGE = (2.4, 10.0)       # what you can type
RIB_W = 2.4             # a rib's thickness
RIB_REACH = (4.0, 10.0)         # how far a rib reaches in from the rim at its foot: least and most
RIB_CLEAR = 1.0         # room between a rib and a pocket or cord space
RIB_MIN_RISE = 20.0     # a rim shorter than this is stiff enough without ribs
RIM_T_TIP = ("How thick the rim is. Leave it blank and PackIT makes a tall rim thicker, up to 4.8 mm, where there's "
             "room round the tools. A thicker rim bows out less under what you stack on it.")
RIBS_TIP = ("Small triangular ribs along the inside of the rim, near the middle of each wall, so it can't bow outward. "
            "They keep clear of the tools and cords. A rim under 20 mm tall doesn't need them.")
RIB_SEAM = 4.0          # a rib's middle stays this far from where a big holder is cut


def has_rim(b):
    return b["kind"] != "gf" and settings(b).get("holderWalls") == "stack"


def rim_rise(doc, b):
    """How far the rim reaches above the pockets' top surface to clear the tallest tool (mm)."""
    return max([tool_up(doc, b, t) for t in b.get("tools") or [] if shape(doc, t["ref"])] or [0.0]) + TOP_ROOM


def rim_wanted(doc, b):
    """The rim's thickness when nothing is in its way: what you typed, or thicker the taller it is."""
    v = settings(b).get("rimT")
    if v:
        return max(RIM_T_RANGE[0], min(RIM_T_RANGE[1], float(v)))
    return max(RIM_T, min(RIM_T_TALL, round(rim_rise(doc, b) * 0.09 / 0.4) * 0.4))


def rim_thickness(doc, b):
    """The rim's thickness (mm). PackIT's own choice never takes room a pocket or cord space already uses."""
    want = rim_wanted(doc, b)
    if settings(b).get("rimT") or want <= RIM_T:
        return want
    if bay_tools(doc, b):
        return RIM_T            # the cord bay sits against the rim, so a thicker one would move it
    room = want
    for t in b.get("tools") or []:
        if shape(doc, t["ref"]) is None:
            continue
        pocket, _ = footprint(doc, b, t, with_grab=False)
        for cs, gap in [(pocket, EDGE_GAP)] + [(q["cs"], 0.0) for q in cord_parts(doc, b, t) if q["kind"] != "step"]:
            if not cs.is_empty():
                x0, y0, x1, y1 = cs.bounds()
                room = min(room, min(x0, y0, b["w"] - x1, b["d"] - y1) - gap - 0.05)
    for q in shape_parts(b):
        if q["kind"] == "hole":
            x0, y0, x1, y1 = q["cs"].bounds()
            room = min(room, min(x0, y0, b["w"] - x1, b["d"] - y1) - 0.05)
    return max(RIM_T, room)


def rim_ribs(doc, b, avoid_x=(), avoid_y=()):
    """The ribs that brace the rim, in bin coordinates: [{"wall": "front" | "back" | "left" | "right", "at": where
    along that wall, "reach": how far in its foot goes}]. They're spread about the middle of each wall and moved, shortened
    or left out to stay clear of the pockets, finger room, cord space and anything cut into the top.
    avoid_x, avoid_y: where the holder is cut into pieces, so no rib is split down its length."""
    if not has_rim(b) or settings(b).get("ribs") is False or rim_rise(doc, b) < RIB_MIN_RISE:
        return []
    m3d = _cs()
    ins, w, d = inner_inset(doc, b), float(b["w"]), float(b["d"])
    lo, hi = RIB_REACH
    busy = [q["cs"] for q in shape_parts(b)]
    for t in b.get("tools") or []:
        if shape(doc, t["ref"]) is None:
            continue
        busy += [cs for cs in footprint(doc, b, t) if cs is not None]
        busy += [q["cs"] for q in cord_parts(doc, b, t)]
    for r in (bay_rect(doc, b), channel_rect(doc, b)):
        if r:
            busy.append(m3d.CrossSection.square((r[2] - r[0], r[3] - r[1])).translate((r[0], r[1])))
    busy = m3d.CrossSection.batch_boolean(busy, m3d.OpType.Add).offset(RIB_CLEAR, m3d.JoinType.Round) \
        if busy else m3d.CrossSection()
    out = []
    for wall, L, cuts_at in (("front", w, avoid_x), ("back", w, avoid_x), ("left", d, avoid_y), ("right", d, avoid_y)):
        span = L - 2 * ins
        if span < 40.0:
            continue
        # this wall's strip, turned so x runs along the wall and y in from the rim's inside face
        near = {"front": lambda: busy.translate((0, -ins)),
                "back": lambda: busy.mirror((0, 1)).translate((0, d - ins)),
                "left": lambda: busy.mirror((1, -1)).translate((0, -ins)),
                "right": lambda: busy.mirror((1, -1)).mirror((0, 1)).translate((0, w - ins))}[wall]()
        near = near ^ m3d.CrossSection.square((L, hi)).translate((0, 0))
        n = 1 if span < 90.0 else 3 if span < 280.0 else 5
        step = span / (n + 1)
        for k in range(1, n + 1):
            best = None
            for j in range(int(step * 0.4 / 2.0) + 1):
                for off in ((0.0,) if j == 0 else (2.0 * j, -2.0 * j)):
                    at = ins + step * k + off
                    if any(abs(at - c) < RIB_SEAM for c in cuts_at):
                        continue
                    hit = near ^ m3d.CrossSection.square((RIB_W, hi)).translate((at - RIB_W / 2, 0))
                    reach = hi if hit.is_empty() else min(hi, hit.bounds()[1])
                    if reach >= lo and (best is None or reach - 0.1 * abs(off) > best[0]):
                        best = (reach - 0.1 * abs(off), at, reach)
            if best:
                out.append({"wall": wall, "at": best[1], "reach": best[2]})
    return out


def rib_rects(doc, b, ribs):
    """Each rib's footprint (x0, y0, x1, y1) in bin coordinates."""
    ins, w, d, h = inner_inset(doc, b), b["w"], b["d"], RIB_W / 2
    out = []
    for r in ribs:
        a, e = r["at"], ins + r["reach"]
        out.append({"front": (a - h, ins, a + h, e), "back": (a - h, d - e, a + h, d - ins),
                    "left": (ins, a - h, e, a + h), "right": (w - e, a - h, w - ins, a + h)}[r["wall"]])
    return out


def ribs_text(doc, b):
    """A sentence on the ribs, for the panels. '' when the rim is too low to need them or they're turned off."""
    if not has_rim(b) or settings(b).get("ribs") is False or rim_rise(doc, b) < RIB_MIN_RISE:
        return ""
    ribs = rim_ribs(doc, b)
    bare = [x for x in ("front", "back", "left", "right") if not any(r["wall"] == x for r in ribs)]
    if len(bare) == 4:
        return "There's no room for ribs between the rim and the pockets. A wider or deeper holder makes room."
    s = "%d rib%s inside the rim." % (len(ribs), "" if len(ribs) == 1 else "s")
    if bare:
        more = "deeper" if not {"left", "right"} & set(bare) else "wider" if not {"front", "back"} & set(bare) \
            else "wider and deeper"
        s += " No room for any on the %s; a %s holder makes room." % (" or ".join(bare), more)
    return s


# ------------------------------------------------------------------ heights
def _shell_bin(doc, b, stacking):
    sb = copy.deepcopy(b)
    sb.update(subX=1, subY=1, walls=None, dividers=None, handle="none", scoops=[], labelStyle="none", lid=False,
              subMag=False, stacking=bool(stacking), kind="gf" if b["kind"] == "gf" else "fixed")
    return sb


def numbers(doc, b):
    """Everything height-related for a tray, in mm from the bin's bottom:
    floor_top, insert (top of the solid insert), H (wall height), seat (where a bin stacked on top
    rests), stacking, need (lowest seat that clears every tool), notes."""
    from .bingen import plans
    from . import geometry as G
    st = settings(b)
    stacking = st["walls"] != "flush"
    sb = _shell_bin(doc, b, stacking)
    _, spec = G.bin_spec(doc, sb, 60.0)
    _, meta = plans.bin_plan(spec)
    ft = meta["floor_top"]
    placed_tools = [t for t in b.get("tools") or [] if shape(doc, t["ref"])]
    deep = max([pocket_depth(doc, b, t) for t in placed_tools] or [5.0])
    deep = max([deep] + [cord_depth(doc, b, t) for t in b.get("tools") or [] if shape(doc, t["ref"])])
    bs = bay_size(doc, b)
    if bs:
        deep = max(deep, bs[1])
    deep = max(deep, cuts_depth(b))
    insert = ft + deep + UNDER
    prot = max([tool_up(doc, b, t) for t in placed_tools] or [0.0])
    gf = b["kind"] == "gf"
    if gf:
        drop = plans.GF_SEAT_DROP if stacking else 0.0
    else:
        drop = spec["lip_h"] if stacking else 0.0
    need = insert + prot + TOP_ROOM
    notes = []
    if st["walls"] == "flush":
        H = insert
        if gf:
            H = max(14.0, math.ceil((H - 1e-6) / 7.0) * 7.0)
            insert = H
    elif st["walls"] == "custom" and st.get("wallH"):
        H = float(st["wallH"])
        if gf:
            H = max(14.0, round(H / 7.0) * 7.0)
        if H - drop < need - 1e-6:
            notes.append("The walls are too low for a bin to stack on top without touching the tools "
                         "(they need %s)." % M.with_unit(doc.d, need + drop))
        if H < insert:
            insert = H
            notes.append("The walls are lower than the pockets need; the pockets were made shallower.")
    else:
        H = need + drop
        if gf:
            H = max(14.0, math.ceil((H - 1e-6) / 7.0) * 7.0)
    return {"floor_top": ft, "insert": insert, "H": H, "seat": H - drop, "stacking": stacking, "need": need,
            "notes": notes, "gf_units_h": int(round(H / 7.0)) if gf else None}


def height(doc, b):
    return numbers(doc, b)["H"]


# ------------------------------------------------------------------ shape cuts
# Shapes drawn on the top of a tray or holder, kept in b["tray"]["cuts"], in bin coordinates (mm from the
# front-left corner, y to the back):
#   {"kind": "area", "shape": "rect" | "poly", "x", "y", "w", "h" (rect: centre and size) | "pts" (poly),
#    "depth"}: the top inside it is cut down by depth, and a tool whose middle is inside sinks with it.
#   {"kind": "hole", "shape": "circle" | "rect", "x", "y", "d" (circle) | "w", "h" (rect), "depth"}: a hole cut
#    depth down from the surface it sits on (the top, or the floor of an area round it), for spare bits or tips.
CUT_KINDS = [("area", "Cut-down area"), ("hole", "Hole")]
AREA_DEPTH = 10.0       # a new area's depth
HOLE_D, HOLE_DEPTH = 6.0, 20.0     # a new hole: diameter and depth
HOLE_GAP = 4.0          # a new hole's gap to the one it was copied from


def cuts(b):
    """The shapes drawn on the top: a list (the tray's own, so changes stick)."""
    tr = b.setdefault("tray", dict(TRAY_DEFAULTS))
    return tr.setdefault("cuts", [])


def shape_cs(c):
    """A drawn shape's outline in bin coordinates."""
    m3d = _cs()
    sh = c.get("shape")
    if sh == "circle":
        return m3d.CrossSection.circle(max(0.5, float(c.get("d") or HOLE_D)) / 2, 64).translate(
            (float(c["x"]), float(c["y"])))
    if sh == "poly":
        pts = [(float(x), float(y)) for x, y in c.get("pts") or []]
        if len(pts) < 3:
            return m3d.CrossSection()
        return m3d.CrossSection([pts], m3d.FillRule.NonZero)
    w, h = max(0.5, float(c.get("w") or 10.0)), max(0.5, float(c.get("h") or 10.0))
    r = 0.0 if c.get("kind") == "hole" else min(3.0, w / 2 - 0.01, h / 2 - 0.01)
    x0, y0 = float(c["x"]) - w / 2, float(c["y"]) - h / 2
    return m3d.CrossSection([T._rrect(x0, y0, x0 + w, y0 + h, r)]) if r > 0 else \
        m3d.CrossSection.square((w, h)).translate((x0, y0))


def shape_centre(c):
    if c.get("shape") == "poly":
        pts = c.get("pts") or [(0.0, 0.0)]
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return float(c["x"]), float(c["y"])


def move_shape(c, dx, dy):
    if c.get("shape") == "poly":
        c["pts"] = [[round(x + dx, 2), round(y + dy, 2)] for x, y in c["pts"]]
    else:
        c["x"], c["y"] = round(float(c["x"]) + dx, 2), round(float(c["y"]) + dy, 2)


def _cs_has(cs, x, y):
    m3d = _cs()
    return (cs ^ m3d.CrossSection.square((0.2, 0.2), True).translate((x, y))).area() > 0


def area_depth_at(b, x, y):
    """How far the top is cut down at a point by the areas drawn on it (the deepest one), in mm."""
    best = 0.0
    for c in (b.get("tray") or {}).get("cuts") or []:
        if c.get("kind") == "area" and _cs_has(shape_cs(c), x, y):
            best = max(best, float(c.get("depth") or 0.0))
    return best


def area_drop(b, t):
    """How much a tool sinks because its middle is inside a cut-down area."""
    if not (b.get("tray") or {}).get("cuts"):
        return 0.0
    return area_depth_at(b, float(t["x"]), float(t["y"]))


def shape_parts(b):
    """Each drawn shape as {"kind", "cs", "top": mm below the insert's top where it starts, "depth": mm below the
    insert's top where its floor is}."""
    out = []
    for c in (b.get("tray") or {}).get("cuts") or []:
        cs = shape_cs(c)
        if cs.is_empty():
            continue
        d = max(0.0, float(c.get("depth") or 0.0))
        if c.get("kind") == "hole":
            top = area_depth_at(b, *shape_centre(c))
            out.append({"kind": "hole", "cs": cs, "top": top, "depth": top + d})
        else:
            out.append({"kind": "area", "cs": cs, "top": 0.0, "depth": d})
    return out


def cuts_depth(b):
    return max([q["depth"] for q in shape_parts(b)] or [0.0])


def area_round_tool(doc, b, t, margin=12.0, depth=AREA_DEPTH):
    """A cut-down area that follows a tool's outline, margin mm out from its pocket."""
    o = tool_opts(doc, b, t)
    if o is None:
        return None
    cs = placed(outline_cs(o[0], o[1] + margin), t).simplify(0.3)
    polys = sorted(cs.to_polygons(), key=lambda q: -abs(_cs().CrossSection([q]).area()))
    if not polys:
        return None
    return {"kind": "area", "shape": "poly", "pts": [[round(float(x), 2), round(float(y), 2)] for x, y in polys[0]],
            "depth": depth}


def copy_hole(b, c, n=1, along="x"):
    """n more holes like c in a row beside it (along x or y), each its size plus HOLE_GAP on from the last."""
    step = (float(c.get("d") or HOLE_D) if c.get("shape") == "circle" else
            float(c.get("w" if along == "x" else "h") or 10.0)) + HOLE_GAP
    out = []
    last = c
    for _ in range(max(1, int(n))):
        nc = copy.deepcopy(last)
        move_shape(nc, step if along == "x" else 0.0, step if along == "y" else 0.0)
        cuts(b).append(nc)
        out.append(nc)
        last = nc
    return out


# ------------------------------------------------------------------ checks
def problems(doc, b):
    """[(message, tool index or None)] for things that won't print or fit well."""
    m3d = _cs()
    out = []
    tools = b.get("tools") or []

    def box(r):
        x0, y0, x1, y1 = r
        return m3d.CrossSection([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]) if x1 > x0 and y1 > y0 else m3d.CrossSection()

    inset = inner_inset(doc, b) + EDGE_GAP
    inner = box((inset, inset, b["w"] - inset, b["d"] - inset))
    br = bay_rect(doc, b)
    bay = box(br).offset(MIN_WEB - 0.01, m3d.JoinType.Round) if br else None
    walls_in = box((inset - EDGE_GAP, inset - EDGE_GAP, b["w"] - inset + EDGE_GAP, b["d"] - inset + EDGE_GAP))
    fps = []
    for i, t in enumerate(tools):
        if shape(doc, t["ref"]) is None:
            out.append(("A tool in this bin is missing from the layout file.", i))
            fps.append(None)
            continue
        p, _ = footprint(doc, b, t, with_grab=False)
        fps.append(p)
        if (p - inner).area() > 0.5:
            out.append(("%s runs into the bin wall." % _name(doc, t), i))
        elif bay is not None and (p ^ bay).area() > 0.5:
            out.append(("%s runs into the cord bay." % _name(doc, t), i))
    half = MIN_WEB / 2
    grown = [p.offset(half - 0.01, m3d.JoinType.Round) if p is not None else None for p in fps]
    for i in range(len(tools)):
        for j in range(i + 1, len(tools)):
            if grown[i] is None or grown[j] is None:
                continue
            if (grown[i] ^ grown[j]).area() > 0.5:
                if (fps[i] ^ fps[j]).area() > 0.5:
                    out.append(("%s and %s overlap." % (_name(doc, tools[i]), _name(doc, tools[j])), i))
                else:
                    out.append(("The wall between %s and %s is thinner than %s." % (
                        _name(doc, tools[i]), _name(doc, tools[j]), M.with_unit(doc.d, MIN_WEB)), i))
    # cord wells and channels: inside the walls, clear of other tools' pockets
    for i, t in enumerate(tools):
        if fps[i] is None:
            continue
        parts = cord_parts(doc, b, t)
        if not parts:
            continue
        what_c = {"well": "cord well", "wrap": "space the cord wraps into"}.get(cord(doc, t)["cord"], "cord channel")
        groups = [("lowered area round", [q for q in parts if q["kind"] == "step"]),
                  (what_c, [q for q in parts if q["kind"] != "step"])]
        for what, ps in groups:
            if not ps:
                continue
            cut = m3d.CrossSection()
            for part in ps:
                cut = cut + part["cs"]
            of = " " if what.endswith("round") else " for "
            # (a lowered area may reach the wall: it just stops there)
            if what != "lowered area round" and (cut - walls_in).area() > 0.5:
                out.append(("The %s%s%s runs into the bin wall." % (what, of, _name(doc, t)), i))
            if bay is not None and what == "cord well" and (cut ^ bay).area() > 0.5:
                out.append(("The cord well for %s runs into the cord bay." % _name(doc, t), i))
            for j in range(len(tools)):
                if j == i or grown[j] is None:
                    continue
                if (cut ^ grown[j]).area() > 0.5:
                    out.append(("The %s%s%s runs into %s." % (what, of, _name(doc, t), _name(doc, tools[j])), i))
        for part in parts:
            if part["kind"] == "leg" and (part["cs"] ^ fps[i].offset(-1.0, m3d.JoinType.Round)).area() > 2.0:
                out.append(("The cord channel for %s crosses its own pocket on the way to the cord bay. Turn the "
                            "tool, or say the cord leaves from the other end." % _name(doc, t), i))
    for q in shape_parts(b):
        if q["kind"] != "hole":
            continue
        if (q["cs"] - walls_in).area() > 0.5:
            out.append(("A hole runs into the bin wall.", None))
        for j in range(len(tools)):
            if grown[j] is not None and (q["cs"] ^ grown[j]).area() > 0.5:
                out.append(("A hole runs into %s." % _name(doc, tools[j]), j))
                break
    n = numbers(doc, b)
    out += [(x, None) for x in n["notes"]]
    return out


def _name(doc, t):
    sh = shape(doc, t["ref"])
    return "“%s”" % (sh.get("name") or "tool") if sh else "a missing tool"


# ------------------------------------------------------------------ arranging and sizing
def _rot_bbox(sh, clr, rot, mirror=False, grab=None):
    t = {"x": 0.0, "y": 0.0, "rot": rot, "mirror": mirror}
    cs = placed(outline_cs(sh, clr), t)
    g = grab_cs(sh, clr, grab) if grab else None
    if g is not None:
        cs = cs + placed(g, t)
    x0, y0, x1, y1 = cs.bounds()
    return x0, y0, x1, y1


def arrange(doc, b, gap=None):
    """Pack the tools in rows across the bin's longer side. Returns (ok, (w, d) needed)."""
    tools = b.get("tools") or []
    if not tools:
        return True, (b["w"], b["d"])
    gap = MIN_WEB + 2.4 if gap is None else gap
    ax0, ay0, ax1, ay1 = tool_area(doc, b)
    along_x = (ax1 - ax0) >= (ay1 - ay0)
    items = []
    for t in tools:
        o = tool_opts(doc, b, t)
        if o is None:
            continue
        sh, clr, _, grab, _ = o
        L, W = sh["size"][0], sh["size"][1]
        rot = (0.0 if along_x else 90.0) if L >= W else (90.0 if along_x else 0.0)
        t["rot"] = rot
        bb = _rot_bbox(sh, clr, rot, t.get("mirror"), grab)
        for part in cord_parts(doc, b, dict(t, x=0.0, y=0.0), bay_leg=False):
            q = part["cs"].bounds()
            bb = (min(bb[0], q[0]), min(bb[1], q[1]), max(bb[2], q[2]), max(bb[3], q[3]))
        pk = _rot_bbox(sh, clr, rot, t.get("mirror"))
        items.append((t, bb, pk))
    # longest first, rows across the long side
    key = (lambda it: -(it[1][2] - it[1][0])) if along_x else (lambda it: -(it[1][3] - it[1][1]))
    items.sort(key=key)
    span = (ax1 - ax0) if along_x else (ay1 - ay0)
    rows, used = [], []
    for it in items:                       # first fit, longest first
        L = (it[1][2] - it[1][0]) if along_x else (it[1][3] - it[1][1])
        for k in range(len(rows)):
            if used[k] + gap + L <= span + 1e-6:
                rows[k].append(it)
                used[k] += gap + L
                break
        else:
            rows.append([it])
            used.append(L)
    # place row by row; tools in a row share a band, each row as tall as its tallest footprint
    c = ay0 if along_x else ax0
    max_used = 0.0
    for row in rows:
        thick = max((it[1][3] - it[1][1]) if along_x else (it[1][2] - it[1][0]) for it in row)
        a = ax0 if along_x else ay0
        for t, bb, pk in row:
            if along_x:
                t["x"] = a - bb[0]
                t["y"] = c + thick / 2 - (bb[1] + bb[3]) / 2
                a += bb[2] - bb[0] + gap
            else:
                t["y"] = a - bb[1]
                t["x"] = c + thick / 2 - (bb[0] + bb[2]) / 2
                a += bb[3] - bb[1] + gap
        max_used = max(max_used, a - gap - (ax0 if along_x else ay0))
        c += thick + gap
    across = c - gap - (ay0 if along_x else ax0)
    along = max_used
    used_w, used_d = (along, across) if along_x else (across, along)
    # centre the block of rows in the space for tools
    room_w, room_d = ax1 - ax0, ay1 - ay0
    dx = (room_w - used_w) / 2 if used_w <= room_w else 0.0
    dy = (room_d - used_d) / 2 if used_d <= room_d else 0.0
    for t, _, _ in items:
        t["x"] += dx
        t["y"] += dy
    need = (b["w"] - room_w + used_w, b["d"] - room_d + used_d)
    return need[0] <= b["w"] + 1e-6 and need[1] <= b["d"] + 1e-6, need


def needed_size(doc, b, margin=3.0):
    """Smallest bin (w, d) that holds every tool as placed, with the walls and a margin."""
    import manifold3d as m3d
    tools = b.get("tools") or []
    allcs = m3d.CrossSection()
    for t in tools:
        p, g = footprint(doc, b, t, bay_leg=False)
        if p is not None:
            allcs = allcs + p + (g if g is not None else m3d.CrossSection())
    if allcs.is_empty():
        return None
    x0, y0, x1, y1 = allcs.bounds()
    edge = inner_inset(doc, b)
    if has_rim(b) and not cell_pitch(b):
        # leave room for the rim at its full thickness (one that rounds up to cells uses what the rounding leaves)
        edge = max(edge, rim_wanted(doc, b) + 0.05)
    elif has_rim(b) and not settings(b).get("rimT"):
        edge = RIM_T + 0.05
    inset = edge + EDGE_GAP + margin
    w, d = (x1 - x0) + 2 * inset, (y1 - y0) + 2 * inset
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if bay_tools(doc, b):
        # the cord bay goes along one edge, outside the tools
        e = settings(b)["bayEdge"]
        ii = inner_inset(doc, b)
        W = bay_size(doc, b, length=(w if e in ("back", "front") else d) - 2 * ii)[0]
        extra = W + MIN_WEB - EDGE_GAP           # the margin stays on the bay side too
        if e in ("back", "front"):
            d += extra
            cy += extra / 2 if e == "back" else -extra / 2
        else:
            w += extra
            cx += extra / 2 if e == "right" else -extra / 2
    return w, d, cx, cy


def cell_pitch(b):
    """The cell a bin's size rounds up to (mm), or None for a bin sized to the millimetre. Gridfinity bins use
    42 mm cells; a holder in a tool box insert on a Gridfinity or peg-grid plate carries the plate's pitch in
    b["cell"], so the tray editor shows it at the size it will be printed."""
    if b["kind"] == "gf":
        return M.GF
    return float(b["cell"]) if b.get("cell") else None


def cells_for(v, pitch):
    """Whole cells needed for v mm (a bin n cells across is n * pitch - 0.5)."""
    return max(1, math.ceil((v + M.GFGAP) / pitch - 1e-6))


def round_size(b, w, d):
    """(w, d) rounded up to whole cells, or to the next millimetre for a bin without cells."""
    pitch = cell_pitch(b)
    if pitch:
        return cells_for(w, pitch) * pitch - M.GFGAP, cells_for(d, pitch) * pitch - M.GFGAP
    return math.ceil(w), math.ceil(d)


def _fit_margin(b):
    # a holder that rounds up to cells gets its slack from the rounding; no extra margin to push it a cell larger
    return 0.0 if b["kind"] != "gf" and b.get("cell") else 3.0


def size_to_tools(doc, b):
    """Resize the bin (sets w, d) around its tools, keeping the tools where they are relative to
    each other. Bins with cells (Gridfinity, or a holder on a gridded plate) grow to whole cells.
    Returns the new (w, d) or None. The caller moves the bin so it stays put on the drawer."""
    r = needed_size(doc, b, _fit_margin(b))
    if r is None:
        return None
    w, d, cx, cy = r
    w, d = round_size(b, w, d)
    for t in b.get("tools") or []:
        t["x"] += w / 2 - cx
        t["y"] += d / 2 - cy
    st = settings(b)
    if st["channel"] in ("x", "y") and st.get("channelPos") is not None:
        b["tray"]["channelPos"] = None
    b["w"], b["d"] = float(w), float(d)
    return w, d


def cell_squeeze(doc, b):
    """For a bin with cells: [(axis "w" or "d", cells it takes now, mm to save for one cell fewer)] for each
    side where the tools as placed would fit one cell fewer if they took up a little less room (under 12 mm)."""
    pitch = cell_pitch(b)
    if not pitch:
        return []
    r = needed_size(doc, b, _fit_margin(b))
    if r is None:
        return []
    out = []
    for axis, need in (("w", r[0]), ("d", r[1])):
        n = cells_for(need, pitch)
        if n < 2 or n < cells_for(b[axis], pitch):
            continue
        over = need - ((n - 1) * pitch - M.GFGAP)
        if 0 < over < 12.0:
            out.append((axis, n, over))
    return out


def shift_tools(b, dx, dy):
    """Move every pocket in the bin by (dx, dy) mm."""
    for t in b.get("tools") or []:
        t["x"] += dx
        t["y"] += dy
    st = settings(b)
    if st["channel"] in ("x", "y") and st.get("channelPos") is not None:
        b["tray"]["channelPos"] += dy if st["channel"] == "x" else dx


def resize(b, w=None, d=None):
    """Change the bin's size, keeping the pockets where they are relative to its middle."""
    ow, od = b["w"], b["d"]
    if w is not None:
        b["w"] = float(w)
    if d is not None:
        b["d"] = float(d)
    shift_tools(b, (b["w"] - ow) / 2, (b["d"] - od) / 2)


def smaller_fit(doc, b):
    """(w, d) of the smallest bin the tools fit in as they're placed now, when that's smaller
    than the bin is (bins with cells in whole cells); None otherwise."""
    r = needed_size(doc, b, _fit_margin(b))
    if r is None:
        return None
    w, d = round_size(b, r[0], r[1])
    if w < b["w"] - 0.5 or d < b["d"] - 0.5:
        return w, d
    return None


def add_tool(doc, b, sh, x=None, y=None):
    """Put a library tool into a tray (copying its shape into the layout)."""
    doc.d.setdefault("tools", {})[sh["id"]] = copy.deepcopy(sh)
    if not b.get("tools"):
        b["tools"] = []
    if not b.get("tray"):
        b["tray"] = dict(TRAY_DEFAULTS)
    t = {"ref": sh["id"], "x": b["w"] / 2 if x is None else x, "y": b["d"] / 2 if y is None else y,
         "rot": 0.0, "mirror": False, "sink": None, "clearance": None, "grab": None}
    if x is None:
        L, W = sh["size"][0], sh["size"][1]
        if (L >= W) != (b["w"] >= b["d"]):
            t["rot"] = 90.0
    b["tools"].append(t)
    return t


def place_free(doc, b, t):
    """Move tool t to the first free spot (scanning from the back-left), or the middle if none."""
    import manifold3d as m3d
    others = m3d.CrossSection()
    for o in b.get("tools") or []:
        if o is t:
            continue
        p, _ = footprint(doc, b, o, with_grab=False)
        if p is not None:
            others = others + p.offset(MIN_WEB, m3d.JoinType.Round)
    ax0, ay0, ax1, ay1 = tool_area(doc, b)
    p0, _ = footprint(doc, b, dict(t, x=0.0, y=0.0), with_grab=False)
    if p0 is None:
        return False
    bx0, by0, bx1, by1 = p0.bounds()
    xs = [b["w"] / 2] + [ax0 - bx0 + k * 2.0 for k in range(int(b["w"] / 2))]
    ys = [ay1 - by1 - k * 2.0 for k in range(int(b["d"] / 2))]
    for y in ys:
        for x in xs:
            if x + bx0 < ax0 - 1e-6 or x + bx1 > ax1 + 1e-6 or y + by0 < ay0 - 1e-6:
                continue
            if (p0.translate((x, y)) ^ others).area() < 0.01:
                t["x"], t["y"] = x, y
                return True
    t["x"], t["y"] = b["w"] / 2, b["d"] / 2
    return False


def replace_shape(doc, new, bins=None):
    """Put an edited tool shape in the layout, moving each pocket for it so the tool stays where it was
    (an edit can re-centre the shape). bins: the bins to fix up, or every bin in the layout."""
    tools = doc.d.setdefault("tools", {})
    old = tools.get(new["id"])
    if old is not None:
        for bb in (bins if bins is not None else doc.all_bins()):
            for t in bb.get("tools") or []:
                if t.get("ref") == new["id"]:
                    T.keep_in_place(t, old, new)
    tools[new["id"]] = copy.deepcopy(new)


def prune_shapes(doc):
    """Drop tool shapes no bin uses any more (keeps layout files small)."""
    used = {t["ref"] for bb in doc.all_bins() for t in bb.get("tools") or []}
    tools = doc.d.get("tools") or {}
    for k in [k for k in tools if k not in used]:
        del tools[k]


def svg(doc, b):
    """The tray's pockets (and finger cuts) as an SVG, in the bin's own coordinates."""
    import manifold3d as m3d
    pockets, grabs = [], []
    for t in b.get("tools") or []:
        p, g = footprint(doc, b, t)
        if p is not None:
            pockets += [[(float(x), float(y)) for x, y in ring] for ring in p.to_polygons()]
        if g is not None:
            grabs += [[(float(x), float(y)) for x, y in ring] for ring in g.to_polygons()]
    items = [(pockets, "#000000")]
    if grabs:
        items.append((grabs, "#1565c0"))
    ch = channel_rect(doc, b)
    if ch:
        items.append(([[(ch[0], ch[1]), (ch[2], ch[1]), (ch[2], ch[3]), (ch[0], ch[3])]], "#1565c0"))
    br = bay_rect(doc, b)
    if br:
        items.append(([[(br[0], br[1]), (br[2], br[1]), (br[2], br[3]), (br[0], br[3])]], "#1565c0"))
    return T.svg(items, size=(b["w"], b["d"]), title=b.get("label") or "Tool tray")
