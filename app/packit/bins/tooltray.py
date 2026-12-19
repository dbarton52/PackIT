"""Tool trays: Gridfinity or plain bins with pockets for several saved tools.

A tray is any Gridfinity or flat bin whose "tools" list is not empty:

  b["tools"] = [{"ref": shape id, "x", "y": centre in the bin (mm, from its front-left
                 corner), "rot": degrees, "mirror": bool, "sink": mm or None,
                 "clearance": mm or None, "grab": None or a toolshape.GRABS key}]
  b["tray"]  = tray settings (TRAY_DEFAULTS)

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

WALL_MODES = [("clear", "Tall enough to stack another bin on top"), ("flush", "Low: tools stick up, nothing stacks"),
              ("custom", "Custom height")]
TOPS = [("own", "Each tool sinks by its own amount"), ("level", "Line up the tool tops")]
CHANNELS = [("none", "None"), ("x", "Left to right"), ("y", "Front to back")]
TRAY_DEFAULTS = {"walls": "clear", "wallH": None, "tops": "own", "protrude": None,
                 "channel": "none", "channelPos": None, "channelW": 22.0}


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


def footprint(doc, b, t, with_grab=True):
    """(pocket, grab) CrossSections of a placed tool in bin coordinates (grab may be None)."""
    o = tool_opts(doc, b, t)
    if o is None:
        return None, None
    sh, clr, sink, grab, _ = o
    pocket = placed(outline_cs(sh, clr), t)
    g = grab_cs(sh, clr, grab) if with_grab else None
    return pocket, (placed(g, t) if g is not None else None)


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
    if b["kind"] == "gf":
        return max(w, 2.6 if stacks else w) + 0.05
    return (max(w, 3.2) if stacks else w) + 0.05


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
    tools = [o for o in (tool_opts(doc, b, t) for t in b.get("tools") or []) if o]
    stacking = st["walls"] != "flush"
    sb = _shell_bin(doc, b, stacking)
    _, spec = G.bin_spec(doc, sb, 60.0)
    _, meta = plans.bin_plan(spec)
    ft = meta["floor_top"]
    deep = max([o[2] + o[1] for o in tools] or [5.0])
    insert = ft + deep + UNDER
    prot = max([o[4] for o in tools] or [0.0])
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


# ------------------------------------------------------------------ checks
def problems(doc, b):
    """[(message, tool index or None)] for things that won't print or fit well."""
    m3d = _cs()
    out = []
    tools = b.get("tools") or []
    inset = inner_inset(doc, b) + EDGE_GAP
    inner = m3d.CrossSection([[(inset, inset), (b["w"] - inset, inset), (b["w"] - inset, b["d"] - inset),
                               (inset, b["d"] - inset)]]) if b["w"] > 2 * inset and b["d"] > 2 * inset else m3d.CrossSection()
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
    inset = inner_inset(doc, b) + EDGE_GAP
    along_x = b["w"] >= b["d"]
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
        pk = _rot_bbox(sh, clr, rot, t.get("mirror"))
        items.append((t, bb, pk))
    # longest first, rows across the long side
    key = (lambda it: -(it[1][2] - it[1][0])) if along_x else (lambda it: -(it[1][3] - it[1][1]))
    items.sort(key=key)
    span = (b["w"] if along_x else b["d"]) - 2 * inset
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
    c = inset
    max_used = 0.0
    for row in rows:
        thick = max((it[1][3] - it[1][1]) if along_x else (it[1][2] - it[1][0]) for it in row)
        a = inset
        for t, bb, pk in row:
            if along_x:
                t["x"] = a - bb[0]
                t["y"] = c + thick / 2 - (bb[1] + bb[3]) / 2
                a += bb[2] - bb[0] + gap
            else:
                t["y"] = a - bb[1]
                t["x"] = c + thick / 2 - (bb[0] + bb[2]) / 2
                a += bb[3] - bb[1] + gap
        max_used = max(max_used, a - gap - inset)
        c += thick + gap
    across = c - gap + inset
    along = max_used + 2 * inset
    need = (along, across) if along_x else (across, along)
    # centre the block of rows in the bin
    dx = (b["w"] - need[0]) / 2 if need[0] <= b["w"] else 0.0
    dy = (b["d"] - need[1]) / 2 if need[1] <= b["d"] else 0.0
    for t, _, _ in items:
        t["x"] += dx
        t["y"] += dy
    return need[0] <= b["w"] + 1e-6 and need[1] <= b["d"] + 1e-6, need


def needed_size(doc, b, margin=3.0):
    """Smallest bin (w, d) that holds every tool as placed, with the walls and a margin."""
    import manifold3d as m3d
    tools = b.get("tools") or []
    allcs = m3d.CrossSection()
    for t in tools:
        p, g = footprint(doc, b, t)
        if p is not None:
            allcs = allcs + p + (g if g is not None else m3d.CrossSection())
    if allcs.is_empty():
        return None
    x0, y0, x1, y1 = allcs.bounds()
    inset = inner_inset(doc, b) + EDGE_GAP + margin
    return (x1 - x0) + 2 * inset, (y1 - y0) + 2 * inset, (x0 + x1) / 2, (y0 + y1) / 2


def size_to_tools(doc, b):
    """Resize the bin (sets w, d) around its tools, keeping the tools where they are relative to
    each other. Gridfinity bins grow to whole units. Returns the new (w, d) or None.
    The caller moves the bin so it stays put on the drawer."""
    r = needed_size(doc, b)
    if r is None:
        return None
    w, d, cx, cy = r
    if b["kind"] == "gf":
        w = max(1, math.ceil((w + M.GFGAP) / M.GF - 1e-6)) * M.GF - M.GFGAP
        d = max(1, math.ceil((d + M.GFGAP) / M.GF - 1e-6)) * M.GF - M.GFGAP
    else:
        w, d = math.ceil(w), math.ceil(d)
    for t in b.get("tools") or []:
        t["x"] += w / 2 - cx
        t["y"] += d / 2 - cy
    st = settings(b)
    if st["channel"] in ("x", "y") and st.get("channelPos") is not None:
        b["tray"]["channelPos"] = None
    b["w"], b["d"] = float(w), float(d)
    return w, d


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
    than the bin is (Gridfinity bins in whole units); None otherwise."""
    r = needed_size(doc, b)
    if r is None:
        return None
    w, d = r[0], r[1]
    if b["kind"] == "gf":
        w = max(1, math.ceil((w + M.GFGAP) / M.GF - 1e-6)) * M.GF - M.GFGAP
        d = max(1, math.ceil((d + M.GFGAP) / M.GF - 1e-6)) * M.GF - M.GFGAP
    else:
        w, d = math.ceil(w), math.ceil(d)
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
    ins = inner_inset(doc, b) + EDGE_GAP
    p0, _ = footprint(doc, b, dict(t, x=0.0, y=0.0), with_grab=False)
    if p0 is None:
        return False
    bx0, by0, bx1, by1 = p0.bounds()
    xs = [b["w"] / 2] + [ins - bx0 + k * 2.0 for k in range(int(b["w"] / 2))]
    ys = [b["d"] - ins - by1 - k * 2.0 for k in range(int(b["d"] / 2))]
    for y in ys:
        for x in xs:
            if x + bx0 < ins - 1e-6 or x + bx1 > b["w"] - ins + 1e-6 or y + by0 < ins - 1e-6:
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
    return T.svg(items, size=(b["w"], b["d"]), title=b.get("label") or "Tool tray")
