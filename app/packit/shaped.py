"""Shaped tool pockets in a tool box insert: a holder whose pockets follow each tool's underside.

These use the tool library and the pocket shapes of PackIT's drawers of bins (bins.tooltray,
bins.geometry), so a tool saved once fits a bin or an insert the same way.

A shaped holder's parameters (h["p"]):

  p["tools"]  = [{"ref", "x", "y", "rot", "mirror", "sink", "clearance", "grab"}], as in a tool tray:
                 x, y is the tool's centre from the holder's front-left corner, y towards the back
  p["shapes"] = {ref: tool shape}, copies of the library tools, so a layout opens the same on any computer
  p["tray"]   = tray settings (bins.tooltray.TRAY_DEFAULTS; "tops", "protrude", the finger channel and the
                 shared cord bay matter here), and "holderWalls": "flush" (the default: the tools stick up and
                 the box lid closes over them) or "stack" (a rim round the holder tall enough to clear the
                 tools, so another holder or bin can sit on top; on a Gridfinity plate it has a stacking lip)
  p["w"], p["d"] = the holder's size

No Qt.
"""

import copy

from .bins import model as BM
from .bins import tooltray as TT

UNDER = TT.UNDER


def tray_settings(p):
    s = dict(TT.TRAY_DEFAULTS)
    s.update(p.get("tray") or {})
    # a plain holder has no walls of its own (the box lid closes over the tools); a stacking one has a rim
    s["holderWalls"] = "stack" if s.get("holderWalls") == "stack" else "flush"
    s["walls"] = "clear" if s["holderWalls"] == "stack" else "flush"
    s["channel"] = s.get("channel") if s.get("channel") in ("x", "y") else "none"
    return s


def pseudo(p, units="mm", cell=None):
    """(bins Doc, bin) that stand for the holder, for the tool tray rules and the tray editor.
    cell: the plate's cell pitch (mm) when the plate rounds holders up to whole cells (a Gridfinity or
    peg-grid plate). The bin then opens at that rounded size, the size the holder is printed, with the
    pockets centred in it as on the plate, and resizing it keeps to whole cells."""
    d = BM.Doc()
    d.d["units"] = units
    d.d["tools"] = copy.deepcopy(p.get("shapes") or {})
    b = BM.new_bin(1, 0, 0, float(p["w"]), float(p["d"]), kind="fixed", handle="none")
    b["tools"] = copy.deepcopy(p.get("tools") or [])
    b["tray"] = tray_settings(p)
    if cell:
        b["cell"] = float(cell)
        TT.resize(b, *TT.round_size(b, b["w"], b["d"]))
    d.level(0)["bins"].append(b)
    return d, b


def from_pseudo(p, b, shapes):
    """Copy what the tray editor changed back into the holder's parameters."""
    p["tools"] = copy.deepcopy(b.get("tools") or [])
    refs = {t["ref"] for t in p["tools"]}
    p["shapes"] = {k: copy.deepcopy(v) for k, v in (shapes or {}).items() if k in refs}
    p["tray"] = {k: v for k, v in tray_settings({"tray": b.get("tray")}).items()}
    p["w"], p["d"] = round(float(b["w"]), 2), round(float(b["d"]), 2)
    return p


def depth(p):
    """How deep the deepest pocket goes below the top, clearance and the floor under it included."""
    d, b = pseudo(p)
    deep = [TT.pocket_depth(d, b, t) for t in b["tools"] if TT.shape(d, t["ref"])]
    deep += [TT.cord_depth(d, b, t) for t in b["tools"] if TT.shape(d, t["ref"])]
    bs = TT.bay_size(d, b)
    if bs:
        deep.append(bs[1])
    deep.append(TT.cuts_depth(b))
    return max(deep or [5.0]) + UNDER


def stacks(p):
    """True when the holder has a rim tall enough for another holder or bin to sit on top."""
    return tray_settings(p)["holderWalls"] == "stack"


def tools_up(p):
    """How far the tallest tool sticks up above the pockets' top surface (mm)."""
    d, b = pseudo(p)
    return max([TT.tool_up(d, b, t) for t in b["tools"] if TT.shape(d, t["ref"])] or [0.0])


def rim_inset(p):
    """How thick a stacking holder's rim is (mm in from its outside edge)."""
    d, b = pseudo(p)
    return TT.inner_inset(d, b)


def rise(p, gf=False):
    """How far a stacking holder's rim reaches above the pockets' top surface: past the tallest tool,
    and on a Gridfinity plate high enough for the stacking lip too. 0 for a plain holder."""
    if not stacks(p):
        return 0.0
    from .model import GF_LIP
    return tools_up(p) + TT.TOP_ROOM + (GF_LIP if gf else 0.0)


def needed_height(p, floor, gf=False):
    """The holder height that leaves `floor` mm of material under the deepest pocket (and, for a stacking
    holder, a rim that clears the tools; gf: the plate is Gridfinity, so the rim has a stacking lip)."""
    return round(depth(p) + floor + rise(p, gf), 1)


def stick_up(p):
    """How far the tallest tool sticks up above the holder (mm): 0 when it has a stacking rim."""
    return 0.0 if stacks(p) else tools_up(p)


_OUT = {}


def outlines(p, with_grab=True):
    """Each tool's pocket outline (and finger room) as polygons in the holder's plan frame (y down)."""
    import json
    key = json.dumps([p.get("tools"), sorted((p.get("shapes") or {}).keys()), p.get("tray"), p["w"], p["d"],
                      with_grab], sort_keys=True, default=str)
    if key not in _OUT:
        if len(_OUT) > 200:
            _OUT.clear()
        _OUT[key] = _outlines(p, with_grab)
    return _OUT[key]


def _outlines(p, with_grab):
    d, b = pseudo(p)
    D = float(p["d"])
    out = []
    for t in b["tools"]:
        pocket, grab = TT.footprint(d, b, t, with_grab)
        for cs, kind in ((pocket, "pocket"), (grab, "grab")):
            if cs is None or cs.is_empty():
                continue
            for poly in cs.to_polygons():
                out.append((kind, [(float(x), D - float(y)) for x, y in poly]))
    br = TT.bay_rect(d, b)
    if br:
        x0, y0, x1, y1 = br
        out.append(("grab", [(x0, D - y0), (x1, D - y0), (x1, D - y1), (x0, D - y1)]))
    if with_grab:
        # the areas and holes drawn on the top
        for q in TT.shape_parts(b):
            for poly in q["cs"].to_polygons():
                out.append(("grab" if q["kind"] == "area" else "pocket", [(float(x), D - float(y)) for x, y in poly]))
    return out


def problems(p):
    d, b = pseudo(p)
    try:
        return [m for m, _ in TT.problems(d, b)]
    except Exception as e:             # a damaged tool shape shouldn't stop the layout
        return ["Couldn't check the pockets: %s" % e]


def cavity(p, H, floor):
    """The pockets as one solid in the holder's plan frame (y down), cut down from a top surface H above
    the holder's bottom with at least `floor` mm of material under them. None when it has no tools.
    (For a stacking holder H is the pockets' surface, below the rim; see solids.holder_solid.)"""
    import manifold3d as m3d
    from .bins import geometry as G
    d, b = pseudo(p)
    n = {"insert": float(H), "floor_top": float(floor)}
    cuts = []
    for t in b["tools"]:
        c = G.tool_pocket(d, b, t, n)
        if c is not None:
            cuts.append(c)
    cuts += G.cord_cuts(d, b, n)
    ch = TT.channel_rect(d, b)
    if ch:
        cs = m3d.CrossSection([G.rr_poly((ch[0], ch[1], ch[2], ch[3],
                                          min(4.0, (ch[2] - ch[0]) / 2 - 0.01, (ch[3] - ch[1]) / 2 - 0.01)))])
        cuts.append(m3d.Manifold.extrude(cs, H + 0.5 - floor).translate((0, 0, floor)))
    if not cuts:
        return None
    cav = m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)
    # keep a rim round the outside, then turn bin coordinates (y to the back) into the plan's (y down)
    inset = TT.inner_inset(d, b)
    keep = m3d.Manifold.cube((max(1.0, p["w"] - 2 * inset), max(1.0, p["d"] - 2 * inset), H + 2)).translate(
        (inset, inset, -1))
    cav = cav ^ keep
    return cav.mirror((0, 1, 0)).translate((0, float(p["d"]), 0))


def new_params(shapes, units="mm"):
    """Parameters for a new shaped holder around one or more library tools, arranged and sized to fit."""
    p = {"tools": [], "shapes": {}, "tray": dict(TT.TRAY_DEFAULTS), "w": 200.0, "d": 120.0}
    d, b = pseudo(p, units)
    for sh in shapes:
        sh = {k: v for k, v in sh.items() if not k.startswith("_")}
        TT.add_tool(d, b, sh)
    if len(b["tools"]) > 1:
        TT.arrange(d, b)
    TT.size_to_tools(d, b)
    return from_pseudo(p, b, d.d.get("tools"))


def lib_entry(sh, units="mm"):
    """A library entry (as model.LIB) for a shaped holder around one saved tool."""
    p = new_params([sh], units)
    from .solids import FLOOR
    return {"key": "shaped:" + str(sh["id"]), "cat": "My tools", "name": sh.get("name") or "Tool",
            "desc": "Pocket shaped to the tool's underside", "geo": "shaped", "p": p,
            "h": needed_height(p, FLOOR), "up": round(stick_up(p), 1), "through": False}
