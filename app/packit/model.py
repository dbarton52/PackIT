"""The PackIT layout document: the box, its base plate, and the holders on the
floor and in the lid. Pure Python, no Qt. All lengths are millimetres.

Plan coordinates: x runs left to right and y runs from the back wall towards
the front (down the screen), origin at the back-left corner of the base plate.
A holder's (x, y) is its back-left corner.
"""

import contextlib
import copy
import json
import math
import re

from . import poly as PL

FORMAT = 1
IN = 25.4
EDGE = 6.0            # solid rim around a holder's cutouts
PLATE_GAP = 0.5       # gap between holders sized to the peg grid
CLIP_GAP = 1.2        # holders closer than this get clips
CLIP_MIN = 18.0       # shortest shared edge that gets a clip
BED_MARGIN = 4.0      # room left on the print bed around a part
def usable_bed(bed):
    """The part of the print bed a part may cover: the bed less its unprintable edge ("edge", each side)."""
    e = float(bed.get("edge") or 0.0)
    return {"x": float(bed["x"]) - 2 * e, "y": float(bed["y"]) - 2 * e}


DOVE_DEPTH = 6.5      # how far a tile's dovetail tab reaches past its seam (solids.DOVE depth + clearance)
TRAY_RIM = 3.0        # wall round the edge of a lift-out tray
TRAY_LEG = 14.0       # square post a tray stands on
TRAY_DEFAULTS = {"name": "Tray", "z": 100.0, "rim": 15.0, "handles": True, "legs": True}

# Gridfinity (the open standard by Zack Freedman): 42 mm cells, 7 mm height units
GF = 42.0             # cell pitch
GF_GAP = 0.5          # a bin is cells * 42 - 0.5
GF_BASE = 4.75        # height of a bin's feet
GF_PLATE_H = 4.65     # baseplate height
GF_FLOOR = 2.4        # solid floor under a Gridfinity grid whose pieces are dovetailed together
GF_UNIT = 7.0         # height unit
GF_LIP = 4.4          # stacking lip on top of a bin
GF_MIN = 15.0         # smallest partial cell worth making
GF_FIT_MAX = 3        # a sized-to-fit Gridfinity bin spans at most this many cells each way
GF_R = 3.75           # corner radius of bins and holders on a Gridfinity plate

CATS = [
    ("drivers", "Drivers and pens"),
    ("pliers", "Pliers and wrenches"),
    ("bits", "Bits and small parts"),
    ("flat", "Lay-flat, for shallow drawers"),
    ("power", "Power tools and batteries"),
    ("more", "More tools"),
    ("gridfinity", "Gridfinity bins"),
    ("filler", "Fill and space"),
]

# key, category, name, description, geometry, params, holder height, tool stick-up, through holes
LIBRARY = [
    ("drivers", "drivers", "Screwdriver row", "Round holes, handles up", "holes",
     {"cols": 6, "rows": 1, "dia": 30, "pitch": 40}, 30, 150, False),
    ("shafts", "drivers", "Screwdriver shaft row", "Blades drop through, handles rest on top", "holes",
     {"cols": 8, "rows": 1, "dia": 9, "pitch": 34}, 20, 140, True),
    ("precision", "drivers", "Precision driver row", "Small holes, tight pitch", "holes",
     {"cols": 8, "rows": 1, "dia": 10, "pitch": 16}, 30, 90, False),
    ("markers", "drivers", "Marker and pencil row", "Pens, scribes, deep pockets", "holes",
     {"cols": 6, "rows": 1, "dia": 14, "pitch": 20}, 45, 110, False),
    ("tubes", "pliers", "Tube cluster", "Open tubes, tools stand on end", "tubes",
     {"cols": 4, "rows": 3, "dia": 24, "wall": 2}, 70, 110, False),
    ("pliers", "pliers", "Pliers rack", "Handle slots, one per tool", "slots",
     {"count": 6, "slotW": 18, "slotL": 40, "pitch": 26, "angle": 0}, 30, 160, True),
    ("wrench", "pliers", "Wrench rack", "Tilted slots, sizes in a row", "slots",
     {"count": 7, "slotW": 7, "slotL": 44, "pitch": 18, "angle": 25}, 25, 170, True),
    ("wrenchset", "pliers", "Wrench set, graduated", "A slot sized to each wrench, sizes marked", "slots",
     {"count": 7, "slotW": 7, "slotL": 44, "pitch": 18, "angle": 25, "gap": 5.0, "clr": 1.0, "marks": True,
      "sizes": [{"t": t, "mm": a, "mm2": b} for t, a, b in (("8", 4.5, 16.0), ("10", 5.0, 18.0), ("12", 5.5, 20.0),
                                                             ("13", 6.0, 21.0), ("14", 6.0, 22.0), ("17", 7.0, 26.0),
                                                             ("19", 7.5, 28.0))]}, 25, 170, True),
    ("hexbits", "bits", "Hex bit strip", "1/4 in hex bits, push fit", "hex",
     {"cols": 12, "rows": 2, "af": 6.6, "pitch": 11}, 18, 25, False),
    ("sockets", "bits", "Socket posts", "Round sockets on short posts", "holes",
     {"cols": 5, "rows": 2, "dia": 22, "pitch": 28}, 12, 40, False),
    ("socketset", "bits", "Socket set, graduated", "One hole per socket size, sized and marked", "holes",
     {"cols": 8, "rows": 1, "dia": 22, "pitch": 28, "gap": 4.0, "clr": 0.8, "marks": True,
      "sizes": [{"t": "10", "mm": 17.8}, {"t": "11", "mm": 17.8}, {"t": "12", "mm": 17.8}, {"t": "13", "mm": 19.0},
                {"t": "14", "mm": 20.0}, {"t": "15", "mm": 21.0}, {"t": "17", "mm": 23.5}, {"t": "19", "mm": 25.5}]},
     14, 30, False),
    ("drillidx", "bits", "Drill bit index", "Graduated holes, 1 to 10 mm, sizes marked", "holes",
     {"cols": 10, "rows": 1, "dia": 6, "pitch": 10, "gap": 3.0, "clr": 0.3, "marks": True,
      "sizes": [{"t": str(v), "mm": float(v)} for v in range(1, 11)]}, 30, 60, False),
    ("hexkeys", "bits", "Hex key stand", "A hex hole per key size, short end down", "hex",
     {"cols": 9, "rows": 1, "af": 6, "pitch": 11, "gap": 4.0, "clr": 0.3, "marks": True,
      "sizes": [{"t": t, "mm": v} for t, v in (("1.5", 1.5), ("2", 2.0), ("2.5", 2.5), ("3", 3.0), ("4", 4.0),
                                                ("5", 5.0), ("6", 6.0), ("8", 8.0), ("10", 10.0))]}, 25, 40, False),
    ("cup", "bits", "Parts cup", "Open bin with dividers", "cup",
     {"w": 150, "d": 100, "divX": 3, "divY": 2}, 50, 0, False),
    ("battery", "power", "Battery dock", "Slide-in pocket, finger notch", "pocket",
     {"pw": 76, "pd": 116}, 30, 60, False),
    ("cradle", "power", "Tool cradle", "Lay-flat pocket for a tool", "cradle",
     {"len": 240, "dia": 52}, 38, 20, False),
    # lay-flat trays: tools lie side by side, for shallow tool chest drawers
    ("flatwrench", "flat", "Lay-flat wrench tray", "A pocket sized to each wrench, side by side", "flat",
     {"count": 7, "len": 180, "wid": 30, "gap": 5.0, "depth": 8.0, "clr": 1.5, "marks": True,
      "sizes": [{"t": t, "mm": a, "mm2": b} for t, a, b in (("8", 20, 135), ("10", 24, 155), ("12", 28, 175),
                                                             ("13", 30, 185), ("14", 32, 195), ("17", 38, 230),
                                                             ("19", 42, 250))]}, 11, 0, False),
    ("flatdriver", "flat", "Lay-flat screwdriver tray", "Long pockets side by side, a finger groove across",
     "flat", {"count": 6, "len": 210, "wid": 32, "gap": 5.0, "depth": 14.0}, 17, 12, False),
    ("flatplier", "flat", "Lay-flat pliers tray", "Wide pockets for pliers and cutters", "flat",
     {"count": 4, "len": 200, "wid": 62, "gap": 6.0, "depth": 12.0}, 15, 6, False),
    ("flatratchet", "flat", "Lay-flat ratchet and extensions", "One ratchet pocket and three bar pockets", "flat",
     {"count": 4, "len": 200, "wid": 30, "gap": 5.0, "depth": 14.0, "clr": 1.0, "marks": False,
      "sizes": [{"t": "Ratchet", "mm": 42, "mm2": 200}, {"t": "75", "mm": 14, "mm2": 80},
                {"t": "150", "mm": 14, "mm2": 155}, {"t": "250", "mm": 14, "mm2": 255}]}, 17, 4, False),
    # more tools
    ("tape", "more", "Tape measure", "Pocket for a tape measure, finger notch", "pocket",
     {"pw": 72, "pd": 76, "count": 1}, 40, 30, False),
    ("knife", "more", "Utility knife", "Lay-flat knife pocket", "cradle",
     {"len": 170, "dia": 32}, 26, 6, False),
    ("chisels", "more", "Chisel and file rack", "Tilted slots, blades down", "slots",
     {"count": 6, "slotW": 9, "slotL": 34, "pitch": 30, "angle": 0}, 40, 160, True),
    ("clamps", "more", "Spring clamp rack", "Slots that clamps clip onto", "slots",
     {"count": 5, "slotW": 6, "slotL": 40, "pitch": 26, "angle": 0}, 30, 60, False),
    ("square", "more", "Speed square", "Triangular pocket for a 7 in rafter square", "outline",
     {"pts": [[6, 6], [190, 6], [6, 190]], "ow": 202, "od": 202, "notch": True, "nx": 50, "depth": 8,
      "src": "a preset"}, 12, 0, False),
    ("level", "more", "Torpedo level", "Long pocket, finger notch", "pocket",
     {"pw": 30, "pd": 235, "count": 1}, 26, 6, False),
    ("rail", "more", "Socket rail", "A slot the rail of sockets drops into", "slots",
     {"count": 1, "slotW": 14, "slotL": 300, "pitch": 30, "angle": 0}, 18, 40, False),
    ("pencils", "more", "Carpenter pencils", "Flat slots for flat pencils", "slots",
     {"count": 4, "slotW": 8, "slotL": 14, "pitch": 18, "angle": 0}, 40, 140, False),
    # batteries by size class
    ("bat12", "power", "12 V stick battery", "Round-ish 12 V pack, stands up; measure yours", "holes",
     {"cols": 3, "rows": 1, "dia": 44, "pitch": 52}, 50, 60, False),
    ("bat18c", "power", "18/20 V compact battery, row", "Slide-in pockets for 1.5–3 Ah packs; measure yours",
     "pocket", {"pw": 76, "pd": 112, "count": 3}, 30, 55, False),
    ("bat18h", "power", "18/20 V high-capacity battery, row", "Pockets for 5 Ah and bigger packs; measure yours",
     "pocket", {"pw": 80, "pd": 128, "count": 2}, 32, 70, False),
    ("drillbody", "power", "Compact drill or driver", "Lay-flat pocket for the body, battery off", "cradle",
     {"len": 190, "dia": 62}, 40, 25, False),
    ("keep", "filler", "Keep-clear area", "Reserve space for something you already own; nothing is printed",
     "keep", {"w": 100, "d": 80}, 50, 0, False),
    ("bump", "filler", "Floor bump", "A rib or bump on the box floor: the plate gets a recess over it", "bump",
     {"w": 40, "d": 12, "hgt": 3.0}, 3, 0, False),
    ("fit", "filler", "Sized-to-fit cup", "Grows to fill the gap you drop it in", "cup",
     {"w": 60, "d": 60, "divX": 1, "divY": 1}, 50, 0, False),
    ("block", "filler", "Filler block", "Solid spacer, stops sliding", "block",
     {"w": 40, "d": 40}, 20, 0, False),
    ("gffit", "gridfinity", "Sized-to-fit Gridfinity bin", "Fills the free cells you drop it on, partial cells too",
     "gfbin", {"w": 41.5, "d": 41.5, "divX": 1, "divY": 1, "hu": 3, "lip": True}, 0, 0, False),
    ("gf11", "gridfinity", "Gridfinity bin 1×1", "One 42 mm cell", "gfbin",
     {"w": 41.5, "d": 41.5, "divX": 1, "divY": 1, "hu": 3, "lip": True}, 0, 0, False),
    ("gf21", "gridfinity", "Gridfinity bin 2×1", "Two cells side by side", "gfbin",
     {"w": 83.5, "d": 41.5, "divX": 2, "divY": 1, "hu": 3, "lip": True}, 0, 0, False),
    ("gf22", "gridfinity", "Gridfinity bin 2×2", "Four cells", "gfbin",
     {"w": 83.5, "d": 83.5, "divX": 2, "divY": 2, "hu": 3, "lip": True}, 0, 0, False),
    ("gf31", "gridfinity", "Gridfinity bin 3×1", "Long and narrow", "gfbin",
     {"w": 125.5, "d": 41.5, "divX": 3, "divY": 1, "hu": 3, "lip": True}, 0, 0, False),
    ("gf32", "gridfinity", "Gridfinity bin 3×2", "Six cells", "gfbin",
     {"w": 125.5, "d": 83.5, "divX": 1, "divY": 1, "hu": 6, "lip": True}, 0, 0, False),
]


WALL = 1.6                 # default wall of cups and Gridfinity bins
DIV_SHAPES = [("straight", "Straight"), ("notch", "Finger notch in the middle"), ("slope", "Sloped down to the front")]


def bin_walls(p):
    """(outer wall, divider) thickness of a cup or Gridfinity bin."""
    wall = max(0.8, min(5.0, float(p.get("wall") or WALL)))
    dt = p.get("divT")
    return wall, max(0.8, min(5.0, float(dt))) if dt else wall


def gf_size(n):
    """Outside size of a Gridfinity bin n cells across."""
    return round(max(1, int(n)) * GF - GF_GAP, 2)


def gf_height(p):
    """Height above the feet of a Gridfinity bin of p["hu"] units (plus the stacking lip)."""
    return round(max(1, int(p.get("hu", 3))) * GF_UNIT - GF_BASE + (GF_LIP if p.get("lip", True) else 0.0), 2)



LIB = {e[0]: {"key": e[0], "cat": e[1], "name": e[2], "desc": e[3], "geo": e[4], "p": e[5],
              "h": gf_height(e[5]) if e[4] == "gfbin" else e[6], "up": e[7], "through": e[8]} for e in LIBRARY}

# label, unit ('mm' or ''), min, max, integer
PSPEC = {
    "holes": [("cols", "Holes across", "", 1, 40, True), ("rows", "Rows", "", 1, 10, True),
              ("dia", "Hole diameter", "mm", 3, 80, False), ("pitch", "Spacing", "mm", 4, 120, False)],
    "tubes": [("cols", "Tubes across", "", 1, 20, True), ("rows", "Rows", "", 1, 10, True),
              ("dia", "Tube inside diameter", "mm", 8, 80, False), ("wall", "Tube wall", "mm", 1.2, 5, False)],
    "slots": [("count", "Slots", "", 1, 30, True), ("slotW", "Slot width", "mm", 3, 80, False),
              ("slotL", "Slot length", "mm", 8, 200, False), ("pitch", "Spacing", "mm", 5, 120, False),
              ("angle", "Tilt", "°", 0, 60, True)],
    "hex": [("cols", "Bits across", "", 1, 40, True), ("rows", "Rows", "", 1, 10, True),
            ("af", "Hex across flats", "mm", 4, 14, False), ("pitch", "Spacing", "mm", 7, 30, False)],
    "gfbin": [],           # the Gridfinity bin designer's own settings (ui/gfdesign.py)
    "cup": [("w", "Width", "mm", 20, 600, False), ("d", "Depth", "mm", 20, 600, False),
            ("divX", "Columns", "", 1, 10, True), ("divY", "Rows", "", 1, 10, True)],
    "pocket": [("pw", "Pocket width", "mm", 20, 300, False), ("pd", "Pocket length", "mm", 20, 400, False),
               ("count", "Pockets", "", 1, 12, True)],
    "flat": [("count", "Pockets", "", 1, 30, True), ("wid", "Pocket width", "mm", 5, 200, False),
             ("len", "Pocket length", "mm", 20, 600, False), ("gap", "Wall between", "mm", 2, 40, False),
             ("depth", "Pocket depth", "mm", 2, 80, False)],
    "keep": [("w", "Width", "mm", 5, 1000, False), ("d", "Depth", "mm", 5, 1000, False)],
    "bump": [("w", "Width", "mm", 2, 600, False), ("d", "Depth", "mm", 2, 600, False),
             ("hgt", "Bump height", "mm", 0.5, 60, False)],
    "cradle": [("len", "Tool length", "mm", 40, 600, False), ("dia", "Tool body diameter", "mm", 10, 150, False)],
    "block": [("w", "Width", "mm", 5, 600, False), ("d", "Depth", "mm", 5, 600, False)],
    "outline": [("depth", "Pocket depth", "mm", 3, 120, False)],
    "tray": [],
    "shaped": [],
}
GEO_NAMES = {"holes": "Round holes", "tubes": "Tube cluster", "slots": "Slots", "hex": "Hex bit strip",
             "cup": "Open cup", "pocket": "Pocket", "cradle": "Lay-flat cradle", "block": "Filler block",
             "outline": "Traced outline", "gfbin": "Gridfinity bin", "tray": "Traced tool tray",
             "shaped": "Shaped tool pockets",
             "flat": "Lay-flat pockets", "keep": "Keep-clear area", "bump": "Floor bump"}
THROUGH_GEOS = ("holes", "slots")
NOPRINT = ("keep", "bump")      # marked on the plan but not printed as holders

PROFILES = [
    {"id": "large", "name": "Large stackable tool box", "W": 500.0, "D": 320.0, "H": 250.0, "r": 10.0, "lid": 45.0, "shape": None},
    {"id": "organizer", "name": "Compact organiser case", "W": 390.0, "D": 250.0, "H": 95.0, "r": 8.0, "lid": 20.0, "shape": None},
    {"id": "crate", "name": "Open crate / tote", "W": 420.0, "D": 300.0, "H": 240.0, "r": 12.0, "lid": 0.0, "shape": None},
    {"id": "chest", "name": "Tool chest drawer", "W": 660.0, "D": 440.0, "H": 75.0, "r": 3.0, "lid": 0.0, "shape": None},
    {"id": "bag", "name": "Tool bag insert tray", "W": 380.0, "D": 180.0, "H": 120.0, "r": 20.0, "lid": 0.0,
     "shape": [[0, 0], [380, 0], [350, 180], [30, 180]]},
]

FOOT_PRESETS = [
    ("Rectangle", lambda W, D: None),
    ("Cut corner", lambda W, D: [[0, 0], [W, 0], [W, D * .62], [W * .78, D], [0, D]]),
    ("Wheel-well notch", lambda W, D: [[0, 0], [W * .72, 0], [W * .72, D * .4], [W, D * .4], [W, D], [0, D]]),
    ("Tapered", lambda W, D: [[0, 0], [W, 0], [W * .93, D], [W * .07, D]]),
    ("Angled back", lambda W, D: [[0, D * .22], [W, 0], [W, D], [0, D]]),
    ("Both front corners", lambda W, D: [[0, 0], [W, 0], [W, D * .75], [W * .9, D], [W * .1, D], [0, D * .75]]),
]

MOUNTS = [("grid", "Peg grid"), ("gridfinity", "Gridfinity"), ("fused", "Printed on the plate"),
          ("loose", "Loose, no plate")]
GF_SIDES = [("end", "Along the right and front"), ("split", "Split between both sides"),
            ("start", "Along the left and back")]
JOINTS = [("dovetail", "Dovetail"), ("pins", "Butt with pins"), ("none", "Plain butt")]


# ------------------------------------------------------------------ holder geometry
def geom(g, p):
    """Footprint and cutouts of a holder in its own plan coordinates (mm, y down).
    Returns {"w","d","cuts","rings","divs"}. Cut kinds: c (circle), h (hex),
    r (rounded rect, optional tilt a), p (polygon pts)."""
    E = EDGE
    cuts, rings, divs, marks = [], [], [], []
    sz = graded(g, p)
    if sz:
        return _graded_geom(g, p, sz)
    if g == "holes":
        w = (p["cols"] - 1) * p["pitch"] + p["dia"] + 2 * E
        d = (p["rows"] - 1) * p["pitch"] + p["dia"] + 2 * E
        for j in range(int(p["rows"])):
            for i in range(int(p["cols"])):
                cuts.append({"t": "c", "x": E + p["dia"] / 2 + i * p["pitch"], "y": E + p["dia"] / 2 + j * p["pitch"],
                             "r": p["dia"] / 2})
    elif g == "tubes":
        od = p["dia"] + 2 * p["wall"]
        pt = od + 1
        rs = pt * 0.866
        w = (p["cols"] - 1) * pt + od + (pt / 2 if p["rows"] > 1 else 0) + 8
        d = (p["rows"] - 1) * rs + od + 8
        for j in range(int(p["rows"])):
            for i in range(int(p["cols"])):
                rings.append({"x": 4 + od / 2 + i * pt + (pt / 2 if j % 2 else 0), "y": 4 + od / 2 + j * rs,
                              "ro": od / 2, "ri": p["dia"] / 2})
    elif g == "slots":
        a = math.radians(p["angle"])
        bw = p["slotW"] * math.cos(a) + p["slotL"] * math.sin(a)
        bd = p["slotW"] * math.sin(a) + p["slotL"] * math.cos(a)
        w = (p["count"] - 1) * p["pitch"] + bw + 2 * E
        d = bd + 2 * E
        for i in range(int(p["count"])):
            cuts.append({"t": "r", "x": E + bw / 2 + i * p["pitch"], "y": d / 2, "w": p["slotW"], "h": p["slotL"],
                         "a": p["angle"], "rx": min(p["slotW"], p["slotL"]) / 2.6})
    elif g == "hex":
        R = p["af"] / math.sqrt(3)
        w = (p["cols"] - 1) * p["pitch"] + 2 * R + 2 * E
        d = (p["rows"] - 1) * p["pitch"] + p["af"] + 2 * E
        for j in range(int(p["rows"])):
            for i in range(int(p["cols"])):
                cuts.append({"t": "h", "x": E + R + i * p["pitch"], "y": E + p["af"] / 2 + j * p["pitch"], "R": R})
    elif g in ("cup", "gfbin"):
        w, d = p["w"], p["d"]
        wall, dt = bin_walls(p)
        nx, ny = int(p["divX"]), int(p["divY"])
        cw = (w - 2 * wall - (nx - 1) * dt) / nx
        ch = (d - 2 * wall - (ny - 1) * dt) / ny
        for j in range(ny):
            for i in range(nx):
                divs.append({"x": wall + i * (cw + dt), "y": wall + j * (ch + dt), "w": cw, "h": ch, "i": i, "j": j})
    elif g == "pocket":
        n = max(1, int(p.get("count", 1)))
        step = p["pw"] + 8
        w, d = n * step - 8 + 12, p["pd"] + 10
        nr = min(16, p["pw"] / 3)
        for i in range(n):
            cx = 6 + p["pw"] / 2 + i * step
            cuts.append({"t": "r", "x": cx, "y": d / 2 + 1, "w": p["pw"], "h": p["pd"], "a": 0, "rx": 4})
            cuts.append({"t": "r", "x": cx, "y": d - nr * .8, "w": 2 * nr, "h": nr * 1.6, "a": 0, "rx": nr * .6,
                         "notch": True})
    elif g == "flat":
        n = max(1, int(p["count"]))
        gap = p.get("gap", 5.0)
        w = n * p["wid"] + (n - 1) * gap + 2 * E
        d = p["len"] + 2 * E
        for i in range(n):
            cuts.append({"t": "r", "x": E + p["wid"] / 2 + i * (p["wid"] + gap), "y": d / 2, "w": p["wid"],
                         "h": p["len"], "a": 0, "rx": min(p["wid"] / 2, 8), "depth": p["depth"]})
        cuts.append({"t": "r", "x": w / 2, "y": d / 2, "w": w - 2 * E + 2, "h": 22, "a": 0, "rx": 8,
                     "notch": True, "depth": p["depth"]})
    elif g == "cradle":
        w, d = p["len"] + 2 * E, p["dia"] + 2 * E
        bl, nd = p["len"] * .62, p["dia"] * .55
        cuts.append({"t": "r", "x": E + bl / 2, "y": d / 2, "w": bl, "h": p["dia"], "a": 0, "rx": p["dia"] / 2})
        cuts.append({"t": "r", "x": E + bl + (p["len"] - bl) / 2 - 2, "y": d / 2, "w": p["len"] - bl + 4, "h": nd,
                     "a": 0, "rx": nd / 2})
        nr = min(10, p["dia"] * .45)
        cuts.append({"t": "r", "x": E + bl * .5, "y": d / 2, "w": 2 * nr, "h": d, "a": 0, "rx": nr * .6, "notch": True})
    elif g == "tray":
        w, d = p["ow"], p["od"]
        for t in p.get("tools", []):
            cuts.append({"t": "p", "pts": [tuple(q) for q in t["pts"]], "depth": t.get("depth", 12.0)})
        for t in p.get("tools", []):
            if t.get("notch") and p.get("notches", True):
                x, y, r = t["notch"]
                cuts.append({"t": "c", "x": x, "y": y, "r": r, "notch": True, "depth": t.get("depth", 12.0)})
    elif g == "shaped":
        # drawn only: the solid's pockets come from shaped.cavity, which follows each tool's underside
        from . import shaped
        w, d = p["w"], p["d"]
        for kind, pts in shaped.outlines(p):
            cuts.append({"t": "p", "pts": pts, "shaped": True, "notch": kind == "grab"})
    elif g == "outline":
        w, d = p["ow"], p["od"]
        cuts.append({"t": "p", "pts": [tuple(q) for q in p["pts"]]})
        if p.get("notch", True):
            nr = min(11, d * .2)
            cuts.append({"t": "r", "x": p.get("nx") or w / 2, "y": d / 2, "w": 2 * nr, "h": d, "a": 0, "rx": nr * .6,
                         "notch": True})
    else:
        w, d = p["w"], p["d"]
    return {"w": round(w, 2), "d": round(d, 2), "cuts": cuts, "rings": rings, "divs": divs, "marks": marks}


# ------------------------------------------------------------------ graduated sizes
GRADED_GEOS = ("holes", "hex", "slots", "flat")
MARK_BAND = 7.0          # strip in front of the last row that carries each size's engraved mark
SIZE_SETS = [
    # key, name, geometry, tokens (label, size in mm[, second size]), clearance
    ("drill-mm", "Metric drill bits, 1 to 10 mm", "holes",
     [(str(v), float(v)) for v in range(1, 11)], 0.3),
    ("drill-mm-half", "Metric drill bits, 1 to 6.5 mm by 0.5", "holes",
     [(("%g" % (v / 2)), v / 2) for v in range(2, 14)], 0.3),
    ("drill-in", "Inch drill bits, 1/16 to 1/2 in by 1/16", "holes",
     [("1/16", 1.5875), ("1/8", 3.175), ("3/16", 4.7625), ("1/4", 6.35), ("5/16", 7.9375), ("3/8", 9.525),
      ("7/16", 11.1125), ("1/2", 12.7)], 0.3),
    ("hex-mm", "Metric hex keys, 1.5 to 10 mm", "hex",
     [("1.5", 1.5), ("2", 2.0), ("2.5", 2.5), ("3", 3.0), ("4", 4.0), ("5", 5.0), ("6", 6.0), ("8", 8.0),
      ("10", 10.0)], 0.3),
    ("hex-in", "Inch hex keys, 1/16 to 3/8 in", "hex",
     [("1/16", 1.5875), ("5/64", 1.984), ("3/32", 2.381), ("1/8", 3.175), ("5/32", 3.969), ("3/16", 4.7625),
      ("7/32", 5.556), ("1/4", 6.35), ("5/16", 7.9375), ("3/8", 9.525)], 0.3),
    ("sockets-38-mm", "3/8 in drive metric sockets, 10 to 19 (typical)", "holes",
     [("10", 17.8), ("11", 17.8), ("12", 17.8), ("13", 19.0), ("14", 20.0), ("15", 21.0), ("16", 22.0),
      ("17", 23.5), ("18", 24.5), ("19", 25.5)], 0.8),
    ("sockets-14-mm", "1/4 in drive metric sockets, 4 to 14 (typical)", "holes",
     [("4", 11.9), ("5", 11.9), ("6", 11.9), ("7", 11.9), ("8", 12.5), ("9", 13.5), ("10", 14.6), ("11", 16.0),
      ("12", 17.0), ("13", 18.0), ("14", 19.5)], 0.8),
    ("wrench-mm", "Metric combination wrenches, 8 to 19 (typical)", "slots",
     [("8", 4.5, 16.0), ("10", 5.0, 18.0), ("11", 5.0, 19.0), ("12", 5.5, 20.0), ("13", 6.0, 21.0),
      ("14", 6.0, 22.0), ("15", 6.5, 23.0), ("17", 7.0, 26.0), ("19", 7.5, 28.0)], 1.0),
    ("wrench-in", "Inch combination wrenches, 1/4 to 3/4 (typical)", "slots",
     [("1/4", 4.0, 14.0), ("5/16", 4.5, 16.0), ("3/8", 5.0, 18.0), ("7/16", 5.5, 20.0), ("1/2", 6.0, 21.0),
      ("9/16", 6.5, 23.0), ("5/8", 7.0, 25.0), ("11/16", 7.0, 26.0), ("3/4", 7.5, 28.0)], 1.0),
]
SIZE_SETS += [
    ("flat-wrench-mm", "Metric wrenches lying flat, 8 to 19 (typical)", "flat",
     [("8", 20, 135), ("10", 24, 155), ("11", 26, 165), ("12", 28, 175), ("13", 30, 185), ("14", 32, 195),
      ("15", 34, 205), ("17", 38, 230), ("19", 42, 250)], 1.5),
    ("flat-wrench-in", "Inch wrenches lying flat, 1/4 to 3/4 (typical)", "flat",
     [("1/4", 18, 120), ("5/16", 20, 135), ("3/8", 24, 150), ("7/16", 27, 165), ("1/2", 30, 180),
      ("9/16", 33, 195), ("5/8", 36, 210), ("11/16", 38, 225), ("3/4", 41, 240)], 1.5),
]
SETS = {k: {"key": k, "name": n, "geo": g, "tokens": t, "clr": c} for k, n, g, t, c in SIZE_SETS}


def set_sizes(key):
    """A size set as a holder's p["sizes"] list."""
    st = SETS[key]
    out = []
    for tok in st["tokens"]:
        e = {"t": tok[0], "mm": float(tok[1])}
        if len(tok) > 2:
            e["mm2"] = float(tok[2])
        out.append(e)
    return out


def graded(g, p):
    """The per-hole sizes of a graduated holder: [(label, size mm, second size mm or None)] with the
    clearance added, or None when every hole is the same size."""
    if g not in GRADED_GEOS or not p.get("sizes"):
        return None
    c = float(p.get("clr", 0.0) or 0.0)
    out = []
    for e in p["sizes"]:
        a = float(e["mm"]) + c
        b = (float(e["mm2"]) + c) if e.get("mm2") else None
        out.append((str(e.get("t", "")), a, b))
    return out or None


def sizes_text(d, p):
    """p["sizes"] as the text a person types: '10, 12, 13' or '10=17.8' when the mark isn't the size."""
    out = []
    for e in p.get("sizes") or []:
        v = to_units(d, e["mm"]) + ("x" + to_units(d, e["mm2"]) if e.get("mm2") else "")
        t = str(e.get("t", ""))
        out.append(v if t == v else "%s=%s" % (t, v))
    return ", ".join(out)


def parse_sizes(d, text, two=False):
    """'10, 12, 13' / '1/8, 3/16in' / '10=17.8' / '8=4.5x16' (slots: width x length) -> p["sizes"].
    Raises ValueError naming the entry it can't read."""
    out = []
    for tok in re.split(r"[,;]+", text or ""):
        tok = tok.strip()
        if not tok:
            continue
        label, _, val = tok.partition("=")
        if not _:
            val = label
        label = label.strip()
        if label.lower().endswith(("mm", "in", '"')) and not _:
            label = label.rstrip('"').removesuffix("mm").removesuffix("in").strip()
        a, x, b = val.lower().replace("×", "x").partition("x")
        mm = parse_length(d, a)
        if mm is None or mm <= 0.3 or mm > 200:
            raise ValueError("Couldn't read the size %r." % tok)
        e = {"t": label, "mm": round(mm, 3)}
        if x:
            mm2 = parse_length(d, b)
            if mm2 is None or mm2 <= 0.3 or mm2 > 300:
                raise ValueError("Couldn't read the size %r." % tok)
            if two:
                e["mm2"] = round(mm2, 3)
        out.append(e)
    if len(out) > 40:
        raise ValueError("That's more than 40 sizes. Split them into two holders.")
    return out


def _graded_geom(g, p, sz):
    """Holes, hex holes or slots that each have their own size, spaced by a wall between neighbours
    (p["gap"]), with an optional strip of size marks in front of the last row."""
    E = EDGE
    gap = max(1.0, float(p.get("gap", 4.0)))
    rows = max(1, int(p.get("rows", 1))) if g != "slots" else 1
    show = bool(p.get("marks"))
    cuts, marks = [], []
    if g == "flat":
        x = E
        L = max(b or float(p.get("len", 150)) for _, _, b in sz)
        for t, wd, ln in sz:
            ln = ln or float(p.get("len", 150))
            cuts.append({"t": "r", "x": x + wd / 2, "y": E + L / 2, "w": wd, "h": ln, "a": 0, "rx": min(wd / 2, 8),
                         "depth": p.get("depth", 10.0)})
            if show:
                marks.append({"x": x + wd / 2, "y": E + L + MARK_BAND / 2 + 1, "t": t, "w": wd + gap})
            x += wd + gap
        w = x - gap + E
        cuts.append({"t": "r", "x": w / 2, "y": E + L / 2, "w": w - 2 * E + 2, "h": 22, "a": 0, "rx": 8,
                     "notch": True, "depth": p.get("depth", 10.0)})
        d = L + 2 * E + (MARK_BAND + 1 if show else 0)
        return {"w": round(w, 2), "d": round(d, 2), "cuts": cuts, "rings": [], "divs": [], "marks": marks}
    if g == "slots":
        a = math.radians(p.get("angle", 0))
        ca, sa = math.cos(a), math.sin(a)
        items = []
        for t, sw, sl in sz:
            sl = sl or float(p.get("slotL", 40))
            items.append((t, sw, sl, sw * ca + sl * sa, sw * sa + sl * ca))
        bd = max(it[4] for it in items)
        x = E + items[0][3] / 2
        xs = [x]
        for i in range(1, len(items)):
            x += (items[i - 1][1] / 2 + items[i][1] / 2 + gap) / max(ca, 0.2)
            # keep upright neighbours of different lengths from crowding when tilted
            xs.append(x)
        w = xs[-1] + items[-1][3] / 2 + E
        yc = E + bd / 2
        for (t, sw, sl, bw, bdi), cx in zip(items, xs):
            cuts.append({"t": "r", "x": cx, "y": yc, "w": sw, "h": sl, "a": p.get("angle", 0),
                         "rx": min(sw, sl) / 2.6})
            if show:
                marks.append({"x": cx, "y": E + bd + MARK_BAND / 2 + 1, "t": t, "w": max(bw, sw + gap)})
        d = bd + 2 * E + (MARK_BAND + 1 if show else 0)
        return {"w": round(w, 2), "d": round(d, 2), "cuts": cuts, "rings": [], "divs": [], "marks": marks}
    big = max(s for _, s, _ in sz)
    rp = big + gap
    xs, x = [], E
    for _, s, _ in sz:
        span = 2 * s / math.sqrt(3) if g == "hex" else s
        xs.append(x + span / 2)
        x += span + gap
    w = x - gap + E
    for j in range(rows):
        yc = E + big / 2 + j * rp
        for (t, s, _), cx in zip(sz, xs):
            if g == "hex":
                cuts.append({"t": "h", "x": cx, "y": yc, "R": s / math.sqrt(3)})
            else:
                cuts.append({"t": "c", "x": cx, "y": yc, "r": s / 2})
    last = E + big + (rows - 1) * rp
    if show:
        for (t, s, _), cx in zip(sz, xs):
            span = 2 * s / math.sqrt(3) if g == "hex" else s
            marks.append({"x": cx, "y": last + MARK_BAND / 2 + 1, "t": t, "w": span + gap})
    d = last + E + (MARK_BAND + 1 if show else 0)
    return {"w": round(w, 2), "d": round(d, 2), "cuts": cuts, "rings": [], "divs": [], "marks": marks}


def cut_bounds(c):
    """Axis-aligned bounds (x0, y0, x1, y1) of a cut in holder coordinates."""
    if c["t"] == "c":
        return c["x"] - c["r"], c["y"] - c["r"], c["x"] + c["r"], c["y"] + c["r"]
    if c["t"] == "h":
        return c["x"] - c["R"], c["y"] - c["R"], c["x"] + c["R"], c["y"] + c["R"]
    if c["t"] == "p":
        x, y, w, h = PL.bbox(c["pts"])
        return x, y, x + w, y + h
    a = math.radians(c.get("a", 0))
    bw = abs(c["w"] * math.cos(a)) + abs(c["h"] * math.sin(a))
    bd = abs(c["w"] * math.sin(a)) + abs(c["h"] * math.cos(a))
    return c["x"] - bw / 2, c["y"] - bd / 2, c["x"] + bw / 2, c["y"] + bd / 2


# ------------------------------------------------------------------ units
def fmt(v):
    v = round(v * 10) / 10
    return ("%d" % v) if abs(v - round(v)) < 1e-9 else ("%.1f" % v)


def to_units(d, mm):
    if d["units"] == "in":
        v = mm / IN
        v = round(v * 1000) / 1000 if abs(v) < 0.25 else round(v * 100) / 100
        return ("%d" % v) if abs(v - round(v)) < 1e-9 else ("%g" % v)
    return fmt(mm)


def unit_label(d):
    return "in" if d["units"] == "in" else "mm"


def with_unit(d, mm):
    return "%s %s" % (to_units(d, mm), unit_label(d))


_frac = re.compile(r"^(\d+(?:\.\d+)?)\s+(\d+)/(\d+)$")


def parse_length(d, text):
    """'11.75', '11 3/4', '3/4', '11.75in', '11.75"', '298mm' -> mm (or None)."""
    t = str(text).strip().lower()
    if not t:
        return None
    unit = d["units"]
    if t.endswith("mm"):
        unit, t = "mm", t[:-2].strip()
    elif t.endswith("in") or t.endswith('"'):
        unit, t = "in", t.rstrip('"').removesuffix("in").strip()
    m = _frac.match(t)
    try:
        if m:
            v = float(m.group(1)) + float(m.group(2)) / float(m.group(3))
        elif re.match(r"^\d+/\d+$", t):
            a, b = t.split("/")
            v = float(a) / float(b)
        else:
            v = float(t)
    except (ValueError, ZeroDivisionError):
        return None
    if not math.isfinite(v):
        return None
    return v * IN if unit == "in" else v


# ------------------------------------------------------------------ document
def default_doc():
    box = copy.deepcopy(PROFILES[0])
    return {
        "app": "PackIT", "format": FORMAT, "name": "Untitled insert", "units": "mm",
        "profile": box.pop("id"), "box": box,
        "plate": {"t": 4.0, "riser": 0.0, "clr": 1.0, "mount": "grid", "grid": 12.0, "roundGrid": True,
                  "clips": True, "bed": {"x": 256.0, "y": 256.0}, "joint": "dovetail",
                  "gfSide": "end", "splitBig": True, "infill": 15.0, "price": 20.0, "fitAdjust": 0.0,
                  "hollow": False, "labelStyle": "engraved", "gfMagnets": False, "gfScrews": False, "partIds": True},
        "surfaces": {"floor": [], "lid": []}, "surface": "floor",
        "custom": [],
    }


def new_holder(hid, key, x=0.0, y=0.0, lib_entry=None, **kw):
    L = lib_entry or LIB[key]
    h = {"id": hid, "key": L["key"], "geo": L["geo"], "cat": L["cat"], "name": L["name"],
         "p": copy.deepcopy(L["p"]), "h": float(L["h"]), "up": float(L["up"]), "x": float(x), "y": float(y),
         "rot": 0, "label": L.get("label", ""), "through": bool(L.get("through", False))}
    for k, v in kw.items():
        if k == "p":
            h["p"].update(v)
        else:
            h[k] = v
    return h


def _is_bins_dict(c):
    return isinstance(c, dict) and "drawer" in c and "levels" in c


def _container(c):
    """One container from a file: a tool box insert (Doc) or a drawer of bins (bins.model.Doc)."""
    if _is_bins_dict(c):
        from .bins import model as BM
        return BM.Doc.from_json(json.dumps(c))
    if not isinstance(c, dict) or "box" not in c or "surfaces" not in c:
        raise ValueError("One of the containers in this file is damaged.")
    base = default_doc()
    base.update(c)
    return Doc(base)


def load_project(text):
    """A layout file -> ([container], index of the current one). A container is a tool box insert (Doc) or a
    drawer of bins (bins.model.Doc). A file with one container is a plain layout, so older versions of PackIT
    (and BinMaker, for a drawer of bins) still open it; several are kept in a project file."""
    data = json.loads(text)
    if isinstance(data, dict) and data.get("kind") == "project":
        docs = [_container(c) for c in data.get("containers") or []]
        if not docs:
            raise ValueError("This project has no containers in it.")
        cur = data.get("current", 0)
        return docs, cur if isinstance(cur, int) and 0 <= cur < len(docs) else 0
    if _is_bins_dict(data):
        return [_container(data)], 0
    return [Doc.from_json(text)], 0


def project_json(docs, current=0):
    if len(docs) == 1:
        return docs[0].to_json()
    return json.dumps({"app": "PackIT", "kind": "project", "format": FORMAT, "current": current,
                       "containers": [d.d for d in docs]}, indent=1)


def _letters(n):
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


class Doc:
    """Wraps the JSON-able document dict with the layout rules."""

    def __init__(self, data=None):
        self._gf_cache = {}
        self._leg_cache = {}
        self.d = data or default_doc()
        self._normalize()

    # -- persistence
    def to_json(self):
        return json.dumps(self.d, indent=1)

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
        if isinstance(data, dict) and data.get("kind") == "project":
            raise ValueError("This file holds several containers: open it with load_project().")
        if not isinstance(data, dict) or "box" not in data or "surfaces" not in data:
            raise ValueError("This isn't a PackIT layout file.")
        base = default_doc()
        base.update(data)
        return cls(base)

    def _normalize(self):
        d = self.d
        for k, v in default_doc().items():
            d.setdefault(k, copy.deepcopy(v))
        for k, v in default_doc()["plate"].items():
            d["plate"].setdefault(k, copy.deepcopy(v))
        for k, v in default_doc()["box"].items():
            d["box"].setdefault(k, copy.deepcopy(v))
        d.setdefault("trays", [])
        for s in ["floor", "lid"] + [t["key"] for t in d["trays"]]:
            d["surfaces"].setdefault(s, [])
            for h in d["surfaces"][s]:
                h.setdefault("rot", 0)
                h.setdefault("label", "")
                h.setdefault("through", False)
                h.setdefault("up", 0.0)
        for t in d["trays"]:
            for k, v in TRAY_DEFAULTS.items():
                t.setdefault(k, v)
        if d.get("surface") not in self.surfaces() or (d["surface"] == "lid" and not d["box"]["lid"]):
            d["surface"] = "floor"

    def snapshot(self):
        return copy.deepcopy(self.d)

    # -- holders
    @property
    def surface(self):
        return self.d["surface"]

    def holders(self, surface=None):
        return self.d["surfaces"][surface or self.surface]

    def surfaces(self, with_lid=True):
        """Every surface that holds holders, bottom to top: the floor, lift-out trays, the lid."""
        out = ["floor"] + [t["key"] for t in sorted(self.d.get("trays", []), key=lambda t: t["z"])]
        if with_lid and self.box["lid"]:
            out.append("lid")
        return out

    def all_holders(self):
        return [h for s in self.d["surfaces"] for h in self.d["surfaces"][s]]

    def surface_of(self, h):
        for s, hs in self.d["surfaces"].items():
            if any(x is h for x in hs):
                return s
        return "floor"

    @contextlib.contextmanager
    def on(self, surface):
        """Work on another surface for a moment (its footprint, grid and cells)."""
        cur = self.d["surface"]
        if surface:
            self.d["surface"] = surface
        try:
            yield self
        finally:
            self.d["surface"] = cur

    # -- part IDs (engraved underneath and shown on the layout sheet)
    def tile_id(self, surface, k):
        """Short ID for plate tile k of a surface: F1.. on the floor, L1.. on the lid, T1-1.. on tray 1."""
        if surface == "floor":
            return "F%d" % (k + 1)
        if surface == "lid":
            return "L%d" % (k + 1)
        keys = [t["key"] for t in sorted(self.d.get("trays", []), key=lambda t: t["z"])]
        n = keys.index(surface) + 1 if surface in keys else 1
        return "T%d-%d" % (n, k + 1)

    def piece_letter(self, h):
        """A letter for each holder split into pieces (A, B, ...), in the order holders appear."""
        n = 0
        for s in self.surfaces():
            for x in self.holders(s):
                plan = self.split_plan(x) if x["geo"] not in NOPRINT else None
                if not plan or not (plan["xs"] or plan["ys"]):
                    continue
                if x["id"] == h["id"]:
                    return _letters(n)
                n += 1
        return _letters(n)

    def piece_id(self, h, k):
        return "%s%d" % (self.piece_letter(h), k + 1)

    # -- lift-out trays
    def tray(self, surface=None):
        s = surface or self.surface
        return next((t for t in self.d.get("trays", []) if t["key"] == s), None)

    def is_tray(self, surface=None):
        return self.tray(surface) is not None

    def surface_name(self, surface=None):
        s = surface or self.surface
        if s == "floor":
            return "Box floor"
        if s == "lid":
            return "Lid organiser"
        t = self.tray(s)
        return t["name"] if t else s

    def surface_z(self, surface=None):
        """Height of a surface's underside above the box floor."""
        s = surface or self.surface
        if s == "lid":
            return self.box["H"]
        t = self.tray(s)
        return t["z"] if t else 0.0

    def below(self, surface=None):
        """The surface a tray stands on (its legs land there), or None."""
        s = surface or self.surface
        order = self.surfaces(False)
        if s not in order or s == "floor":
            return None
        return order[order.index(s) - 1]

    def above(self, surface=None):
        """The tray standing on this surface, or None."""
        s = surface or self.surface
        order = self.surfaces(False)
        if s not in order:
            return None
        i = order.index(s)
        return order[i + 1] if i + 1 < len(order) else None

    def add_tray(self, z=None):
        n = 1 + max([0] + [int(t["key"][1:]) for t in self.d["trays"] if t["key"][1:].isdigit()])
        key = "t%d" % n
        if z is None:
            top = self.surfaces(False)[-1]
            base = self.surface_z(top)
            tallest = max([self.stack(h, top)["total"] for h in self.holders(top)] or [0.0])
            z = min(self.box["H"] - max(60.0, self.plate["t"] + TRAY_DEFAULTS["rim"] + 40.0),
                    base + max(tallest + 6.0, 40.0))
        t = dict(TRAY_DEFAULTS, key=key, name="Tray %d" % len(self.d["trays"] + [0]), z=round(max(10.0, z), 1))
        self.d["trays"].append(t)
        self.d["surfaces"][key] = []
        self._rename_trays()
        self.free_leg_spots(key)
        return t

    def remove_tray(self, key):
        self.d["trays"] = [t for t in self.d["trays"] if t["key"] != key]
        self.d["surfaces"].pop(key, None)
        if self.d["surface"] == key:
            self.d["surface"] = "floor"
        self._rename_trays()

    def _rename_trays(self):
        for i, t in enumerate(sorted(self.d["trays"], key=lambda t: t["z"])):
            if re.fullmatch(r"Tray \d+", t.get("name", "")):
                t["name"] = "Tray %d" % (i + 1)

    def leg_spots(self, tray_key):
        """Where a tray's legs stand, in the plan coordinates of the surface below:
        [{"x","y","r"(keep-out rect x, y, w, d)}]. Holders below can't sit on these spots."""
        t = self.tray(tray_key)
        low = self.below(tray_key)
        if t is None or low is None:
            return []
        key = json.dumps([self.box, self.plate, t, low, self.surface_z(low),
                          [self.surface_z(x) for x in self.surfaces(False)]], sort_keys=True)
        if self._leg_cache.get(tray_key, (None,))[0] == key:
            return self._leg_cache[tray_key][1]
        out = []
        with self.on(low):
            pw, pd = self.plate_size()
            P = self.plate_poly()
            m = TRAY_LEG / 2 + 6.0 + max(0.0, self.box["r"] - self.plate["clr"]) * 0.35
            if t.get("spots"):
                raw = [tuple(q) for q in t["spots"]]
            elif self.box.get("shape"):
                raw = [(x, y) for x, y in PL.offset(P, -m)]
            else:
                raw = [(m, m), (pw - m, m), (pw - m, pd - m), (m, pd - m)]
            pts = []
            for i, a in enumerate(raw):
                pts.append(a)
                if t.get("spots"):
                    continue
                b = raw[(i + 1) % len(raw)]
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                k = int(L // 320)
                for q in range(1, k + 1):
                    f = q / (k + 1)
                    pts.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
            cells = self.gf_cells() if self.gf_on() else []
            used = []
            for x, y in pts:
                if self.gf_on():
                    c = min((c for c in cells if c["full"]), default=None,
                            key=lambda c: math.hypot(c["x"] + c["w"] / 2 - x, c["y"] + c["d"] / 2 - y))
                    if c is None:
                        continue
                    x, y = c["x"] + c["w"] / 2, c["y"] + c["d"] / 2
                    r = (c["x"], c["y"], c["w"], c["d"])
                else:
                    if self.grid_on():
                        g = self.grid_points()
                        if g:
                            x, y = min(g, key=lambda q: math.hypot(q[0] - x, q[1] - y))
                    e = TRAY_LEG / 2 + 1.0
                    r = (x - e, y - e, 2 * e, 2 * e)
                if any(abs(x - u) < 1 and abs(y - v) < 1 for u, v, _ in used):
                    continue
                if not PL.rect_inside(P, *r) and not self.gf_on():
                    continue
                used.append((x, y, r))
            ox, oy = self.origin()
        with self.on(tray_key):
            tx, ty = self.origin()
            TP = self.plate_poly()
            for x, y, r in used:
                # the leg's top must land under the tray's usable floor
                if PL.contains(TP, x + ox - tx, y + oy - ty):
                    out.append({"x": round(x, 2), "y": round(y, 2), "r": tuple(round(v, 2) for v in r),
                                "tx": round(x + ox - tx, 2), "ty": round(y + oy - ty, 2)})
        self._leg_cache[tray_key] = (key, out)
        return out

    def free_leg_spots(self, tray_key):
        """Move a tray's legs to the nearest spots, along the edge of the surface below, that no holder
        covers. Stores them on the tray. Returns how many legs still sit on a holder."""
        t = self.tray(tray_key)
        low = self.below(tray_key)
        if t is None or low is None:
            return 0
        t.pop("spots", None)
        self._leg_cache.pop(tray_key, None)
        want = self.leg_spots(tray_key)
        with self.on(low):
            pw, pd = self.plate_size()
            P = self.plate_poly()
            obs = [self.rect(h) for h in self.holders()] + [tuple(k["r"]) for k in self.d.get("keepclear", {}).get(low, [])]
            e = (GF / 2 if self.gf_on() else TRAY_LEG / 2 + 1.0)
            m = e + 5.0 + max(0.0, self.box["r"] - self.plate["clr"]) * 0.35
            ring = []
            k = 0.0
            per = [((m, m), (pw - m, m)), ((pw - m, m), (pw - m, pd - m)), ((pw - m, pd - m), (m, pd - m)),
                   ((m, pd - m), (m, m))]
            for a, b in per:
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                n = max(1, int(L // 4))
                for q in range(n):
                    ring.append((a[0] + (b[0] - a[0]) * q / n, a[1] + (b[1] - a[1]) * q / n))
            # plus a second ring further in, for crowded edges
            ring += [(x * 0.8 + pw * 0.1, y * 0.8 + pd * 0.1) for x, y in ring[::2]]

            gp = self.grid_points() if self.grid_on() else []
            cells = [c for c in self.gf_cells() if c["full"]] if self.gf_on() else []

            def snap(x, y):
                if cells:
                    c = min(cells, key=lambda c: math.hypot(c["x"] + c["w"] / 2 - x, c["y"] + c["d"] / 2 - y))
                    return c["x"] + c["w"] / 2, c["y"] + c["d"] / 2
                if gp:
                    return min(gp, key=lambda q: math.hypot(q[0] - x, q[1] - y))
                return x, y

            def free(x, y):
                x, y = snap(x, y)
                r = (x - e, y - e, 2 * e, 2 * e)
                return PL.rect_inside(P, *r) and not any(self.overlap(r, o) for o in obs)
            spots, bad = [], 0
            for sp in want:
                x, y = sp["x"], sp["y"]
                if free(x, y):
                    spots.append((x, y))
                    continue
                c = sorted(ring, key=lambda q: math.hypot(q[0] - x, q[1] - y))
                got = next((q for q in c if free(*q) and all(math.hypot(q[0] - u, q[1] - v) > 2 * e + 4
                                                             for u, v in spots)), None)
                if got is None:
                    spots.append((x, y))
                    bad += 1
                else:
                    spots.append(got)
        t["spots"] = [[round(x, 2), round(y, 2)] for x, y in spots]
        self._leg_cache.pop(tray_key, None)
        return bad

    def keepouts(self, surface=None):
        """Rectangles on a surface that holders must stay off: the feet of the tray standing on it,
        and keep-clear areas the person drew."""
        s = surface or self.surface
        out = []
        up = self.above(s)
        if up is not None and self.tray(up) and self.tray(up).get("legs", True):
            out += [sp["r"] for sp in self.leg_spots(up)]
        out += [tuple(k["r"]) for k in self.d.get("keepclear", {}).get(s, [])]
        return out

    def gf_floor(self, surface=None):
        """Thickness of the solid floor under a Gridfinity grid: there when its pieces are dovetailed together."""
        s = surface or self.surface
        if not self.gf_on() or self.is_tray(s) or self.plate.get("gfJoint", "none") != "dovetail":
            return 0.0
        return GF_FLOOR

    def joined(self):
        """True when plate tiles lock together with dovetails (peg plates, or Gridfinity with a floor)."""
        if self.gf_on():
            return self.plate.get("gfJoint", "none") == "dovetail"
        return self.plate.get("joint") == "dovetail"

    def base_z(self, surface=None):
        """Height above the box floor where a holder's underside sits on this surface."""
        s = surface or self.surface
        P = self.plate
        if s == "lid":
            return self.gf_floor(s) if self.gf_on() else (0.0 if P["mount"] == "loose" else P["t"])
        if self.is_tray(s):
            return self.surface_z(s) + P["t"]
        if self.gf_on():
            return self.gf_floor(s)
        riser = P["riser"] if P["mount"] != "loose" else 0.0
        return riser + (0.0 if P["mount"] == "loose" else P["t"])

    def next_id(self):
        return max([0] + [h["id"] for h in self.all_holders()]) + 1

    def find(self, hid, surface=None):
        for h in self.holders(surface):
            if h["id"] == hid:
                return h
        return None

    # -- box and plate
    @property
    def box(self):
        return self.d["box"]

    @property
    def plate(self):
        return self.d["plate"]

    def slope(self):
        """How far each side wall leans out per millimetre of height (x, y); 0 for straight walls."""
        b = self.box
        H = max(1.0, b["H"])
        wt, dt = b.get("Wt") or b["W"], b.get("Dt") or b["D"]
        return (wt - b["W"]) / 2 / H, (dt - b["D"]) / 2 / H

    def grow(self, surface=None):
        """How much wider each wall is at this surface's height than at the floor (x, y)."""
        sx, sy = self.slope()
        z = self.surface_z(surface)
        return sx * z, sy * z

    def box_size(self, surface=None):
        ex, ey = self.grow(surface)
        return self.box["W"] + 2 * ex, self.box["D"] + 2 * ey

    def inset(self, surface=None):
        """Plate edge to wall: the wall gap, plus the rim on a lift-out tray."""
        return self.plate["clr"] + (TRAY_RIM if self.is_tray(surface) else 0.0)

    def origin(self, surface=None):
        """Where this surface's plan origin is, in floor box coordinates (x, y)."""
        ex, ey = self.grow(surface)
        c = self.inset(surface)
        return c - ex, c - ey

    def box_poly(self, surface=None):
        """Inside outline of the box at this surface's height, in box coordinates (origin at that
        outline's back-left). Sloped walls make the outline grow with height."""
        b = self.box
        W, D = self.box_size(surface)
        if b.get("shape"):
            fx, fy = W / max(1.0, b["W"]), D / max(1.0, b["D"])
            return [(x * fx, y * fy) for x, y in b["shape"]]
        return PL.rounded_rect(0, 0, W, D, b["r"])

    def plate_size(self, surface=None):
        c = self.inset(surface)
        W, D = self.box_size(surface)
        return W - 2 * c, D - 2 * c

    def plate_poly(self, surface=None):
        """Outline of the base plate (on a tray: its usable floor inside the rim) in plan coordinates."""
        b, c = self.box, self.inset(surface)
        if b.get("shape"):
            return [(x - c, y - c) for x, y in PL.offset(self.box_poly(surface), -c)]
        pw, pd = self.plate_size(surface)
        return PL.rounded_rect(0, 0, pw, pd, max(0.0, b["r"] - c))

    def tray_outline(self, surface=None):
        """A tray's outer edge (the outside of its rim) in plan coordinates."""
        b, c = self.box, self.plate["clr"]
        k = self.inset(surface)
        if b.get("shape"):
            return [(x - k, y - k) for x, y in PL.offset(self.box_poly(surface), -c)]
        W, D = self.box_size(surface)
        return PL.rounded_rect(-TRAY_RIM, -TRAY_RIM, W - 2 * c, D - 2 * c, max(0.0, b["r"] - c))

    def plate_area(self):
        return abs(PL.area(self.plate_poly()))

    def surface_height(self, surface=None):
        """Room above a surface's underside: to the lid, the tray above, or the rim."""
        s = surface or self.surface
        if s == "lid":
            return self.box["lid"]
        up = self.above(s)
        top = self.surface_z(up) if up else self.box["H"]
        return top - self.surface_z(s)

    def grid_on(self):
        return self.plate["mount"] == "grid"

    def gf_on(self):
        return self.plate["mount"] == "gridfinity"

    def snap_on(self):
        return self.grid_on() or self.gf_on()

    def pitch(self):
        return GF if self.gf_on() else self.plate["grid"]

    def gf_axis(self, L):
        """Cell boundaries along one side of the plate: whole 42 mm cells, plus a partial cell
        for the leftover if it's big enough (otherwise it stays a solid filler strip)."""
        n = int(math.floor(L / GF + 1e-6))
        r = L - n * GF
        side = self.plate.get("gfSide", "end")
        if r < 0.01:
            return [k * GF for k in range(n + 1)]
        if side == "split" and r / 2 >= GF_MIN:
            return [0.0] + [r / 2 + k * GF for k in range(n + 1)] + [L]
        if r >= GF_MIN:
            if side == "start":
                return [0.0] + [r + k * GF for k in range(n + 1)]
            return [k * GF for k in range(n + 1)] + [L]
        o = r / 2 if side == "split" else (r if side == "start" else 0.0)
        return [o + k * GF for k in range(n + 1)]

    def gf_cells(self):
        """Baseplate cells: [{"i","j","x","y","w","d","full"}]. Cells that would cross a sloped or
        notched wall are trimmed to a partial cell, or dropped when less than GF_MIN is left."""
        if not self.gf_on():
            return []
        key = json.dumps([self.box, self.plate["clr"], self.plate.get("gfSide"), self.surface,
                          self.surface_z(), self.inset()], sort_keys=True)
        if key in self._gf_cache:
            return self._gf_cache[key]
        pw, pd = self.plate_size()
        xs, ys = self.gf_axis(pw), self.gf_axis(pd)
        out = []
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                r = (xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j])
                if not self.inside(r):
                    r = self._gf_trim(r)
                if r:
                    out.append({"i": i, "j": j, "x": round(r[0], 2), "y": round(r[1], 2), "w": round(r[2], 2),
                                "d": round(r[3], 2), "full": abs(r[2] - GF) < .01 and abs(r[3] - GF) < .01})
        if len(self._gf_cache) > 16:
            self._gf_cache.clear()
        self._gf_cache[key] = out
        return out

    def _gf_trim(self, r, st=0.5):
        """Shrink a cell that crosses the wall from the side(s) that cross it, as little as
        possible. None when less than GF_MIN would be left."""
        x, y, w, d = r

        def mk(hs, vs, a, b):
            return (x + (a if hs == "L" else 0), y + (b if vs == "T" else 0),
                    w - (a if hs else 0), d - (b if vs else 0))

        def least(ok, hi):
            """Smallest step count k in 0..hi with ok(k), assuming ok is monotonic."""
            lo = 0
            while lo < hi:
                m = (lo + hi) // 2
                if ok(m):
                    hi = m
                else:
                    lo = m + 1
            return lo
        best = None
        for hs in (None, "L", "R"):
            for vs in (None, "T", "B"):
                if not hs and not vs:
                    continue
                na = int((w - GF_MIN) / st) if hs else 0
                nb = int((d - GF_MIN) / st) if vs else 0
                if not self.inside(mk(hs, vs, na * st, nb * st)):
                    continue
                n = max(na, nb)
                k = least(lambda k: self.inside(mk(hs, vs, min(k, na) * st, min(k, nb) * st)), n)
                a, b = min(k, na), min(k, nb)
                a = least(lambda i: self.inside(mk(hs, vs, i * st, b * st)), a)
                b = least(lambda i: self.inside(mk(hs, vs, a * st, i * st)), b)
                q = mk(hs, vs, a * st, b * st)
                if best is None or q[2] * q[3] > best[2] * best[3] + 1e-6:
                    best = q
        return best

    def gf_counts(self):
        cells = self.gf_cells()
        full = sum(1 for c in cells if c["full"])
        return full, len(cells) - full

    def gf_cover(self, r):
        """Cells lying under a holder rectangle (whole cells only)."""
        x, y, w, d = r
        return [c for c in self.gf_cells() if c["x"] >= x - .3 and c["y"] >= y - .3 and
                c["x"] + c["w"] <= x + w + .3 and c["y"] + c["d"] <= y + d + .3]

    def grid_origin(self):
        g = self.plate["grid"]
        pw, pd = self.plate_size()
        return (pw - math.floor(pw / g) * g) / 2, (pd - math.floor(pd / g) * g) / 2

    def grid_points(self):
        """Peg positions on the plate."""
        if not self.grid_on():
            return []
        g = self.plate["grid"]
        ox, oy = self.grid_origin()
        pw, pd = self.plate_size()
        P = self.plate_poly()
        pts = []
        y = oy + g / 2
        while y < pd:
            x = ox + g / 2
            while x < pw:
                if PL.contains(P, x, y):
                    pts.append((x, y))
                x += g
            y += g
        return pts

    def cell_round(self, v):
        g = self.pitch()
        return max(1, math.ceil((v + PLATE_GAP) / g - 1e-6)) * g - PLATE_GAP

    def dims(self, h):
        """Size of a holder on the plate: {"w","d" (as placed), "uw","ud" (unrotated), "ox","oy"
        (where the cutout layout sits inside a grid-rounded body), "g" (geometry)}."""
        g = geom(h["geo"], h["p"])
        w, d = g["w"], g["d"]
        if (self.grid_on() and self.plate["roundGrid"]) or (self.gf_on() and not h["p"].get("fit")):
            w, d = self.cell_round(w), self.cell_round(d)
        ox, oy = (w - g["w"]) / 2, (d - g["d"]) / 2
        if h.get("rot", 0) % 180:
            return {"w": d, "d": w, "uw": w, "ud": d, "ox": ox, "oy": oy, "g": g}
        return {"w": w, "d": d, "uw": w, "ud": d, "ox": ox, "oy": oy, "g": g}

    # -- Gridfinity bins stretched over partial and trimmed cells
    def stretchable(self, h):
        """A Gridfinity bin whose edges can be dragged onto any cell line, partial cells included."""
        return h.get("geo") == "gfbin" and self.gf_on()

    def gf_footprint(self, h, x=None, y=None):
        """Outline of a sized-to-fit Gridfinity bin in its own frame (y down), as polygons, when the cells under
        it don't make a plain rectangle (a trimmed corner cell, say). None when it's a plain rectangle."""
        if not self.stretchable(h) or not h["p"].get("fit") or h.get("rot", 0) % 180:
            return None
        x = h["x"] if x is None else x
        y = h["y"] if y is None else y
        w, d = float(h["p"]["w"]), float(h["p"]["d"])
        key = json.dumps([round(x, 2), round(y, 2), round(w, 2), round(d, 2), self.box, self.plate["clr"],
                          self.plate.get("gfSide"), self.surface, self.inset()], sort_keys=True)
        cache = self.__dict__.setdefault("_foot_cache", {})
        if key in cache:
            return cache[key]
        cells = self.gf_cover((x, y, w, d))
        q = GF_GAP / 2
        area = sum(c["w"] * c["d"] for c in cells)
        if cells and abs(area - (w + 2 * q) * (d + 2 * q)) < 1.0:
            out = None                       # the cells fill the rectangle: nothing to cut away
        else:
            import manifold3d as m3d
            cs = m3d.CrossSection()
            for c in cells:
                cs = cs + m3d.CrossSection.square((c["w"] + 0.02, c["d"] + 0.02)).translate(
                    (c["x"] - x - 0.01, c["y"] - y - 0.01))
            cs = cs.offset(-q - 0.01, m3d.JoinType.Miter).offset(-GF_R, m3d.JoinType.Round, circular_segments=24) \
                .offset(GF_R, m3d.JoinType.Round, circular_segments=24)
            out = [[(round(px, 3), round(py, 3)) for px, py in poly] for poly in cs.to_polygons()] or None
        if len(cache) > 200:
            cache.clear()
        cache[key] = out
        return out

    def gf_stretch(self, h, side, at):
        """Where a bin's edge lands when dragged to `at` (mm along the plate): the side ("L", "R", "T" or "B")
        snaps to the nearest cell line, keeping at least one cell. Returns the new rect (x, y, w, d)."""
        x, y, w, d = self.rect(h)
        q = GF_GAP / 2
        xs, ys = self.gf_lines()
        if side in ("L", "R"):
            lo, hi = x - q, x + w + q
            lines = xs
        else:
            lo, hi = y - q, y + d + q
            lines = ys
        if side in ("L", "T"):
            opts = [v for v in lines if v < hi - GF_MIN + 0.01] or [lo]
            lo = min(opts, key=lambda v: abs(v - at))
        else:
            opts = [v for v in lines if v > lo + GF_MIN - 0.01] or [hi]
            hi = min(opts, key=lambda v: abs(v - at))
        a, b = round(lo + q, 2), round(hi - lo - 2 * q, 2)
        return (a, y, b, d) if side in ("L", "R") else (x, a, w, b)

    def set_bin_rect(self, h, r):
        """Size a Gridfinity bin to rect r. Whole 42 mm spans stay a plain bin; anything else becomes a
        sized-to-fit bin that follows its cells, partial and trimmed ones included."""
        x, y, w, d = r
        p = h["p"]
        if h.get("rot", 0) % 180:
            h["rot"] = 0
            p["divX"], p["divY"] = p.get("divY", 1), p.get("divX", 1)
        whole = all(abs((v + GF_GAP) / GF - round((v + GF_GAP) / GF)) < 0.005 for v in (w, d))
        h["x"], h["y"] = round(x, 2), round(y, 2)
        p["w"], p["d"] = round(w, 2), round(d, 2)
        if whole and not self.gf_footprint(dict(h, p=dict(p, fit=True))):
            p.pop("fit", None)
        else:
            p["fit"] = True

    def gf_lines(self):
        """The cell lines a stretched bin's edges snap to: (xs, ys)."""
        pw, pd = self.plate_size()
        return self.gf_axis(pw), self.gf_axis(pd)

    def rect(self, h, x=None, y=None):
        dm = self.dims(h)
        return (h["x"] if x is None else x, h["y"] if y is None else y, dm["w"], dm["d"])

    def snap_xy(self, x, y, step=0.0):
        if self.gf_on():
            # snap to the cell lines (trimmed cells along a sloped wall don't move the grid)
            pw, pd = self.plate_size()
            q = GF_GAP / 2
            sx = min(self.gf_axis(pw)[:-1], key=lambda v: abs(v + q - x))
            sy = min(self.gf_axis(pd)[:-1], key=lambda v: abs(v + q - y))
            return round(sx + q, 2), round(sy + q, 2)
        if self.grid_on():
            g = self.plate["grid"]
            ox, oy = self.grid_origin()
            q = PLATE_GAP / 2
            return ox + round((x - ox - q) / g) * g + q, oy + round((y - oy - q) / g) * g + q
        if step:
            return round(x / step) * step, round(y / step) * step
        return x, y

    def step(self, snap=0.0):
        return self.pitch() if self.snap_on() else (snap or 1.0)

    # -- fit
    def inside(self, r, rad=None):
        """True when rectangle r lies on the plate. In Gridfinity mode holders and cells have
        rounded corners, so a rounded box corner only matters if it reaches the rounding."""
        x, y, w, d = r
        pw, pd = self.plate_size()
        if x < -0.05 or y < -0.05 or x + w > pw + 0.05 or y + d > pd + 0.05:
            return False
        P = self.plate_poly()
        if PL.rect_inside(P, x, y, w, d):
            return True
        if rad is None:
            rad = GF_R if self.gf_on() else 0.0
        if rad <= 0:
            return False
        Q = PL.rounded_rect(x + 0.05, y + 0.05, w - 0.1, d - 0.1, rad, 4)
        if not all(PL.contains(P, px, py) for px, py in Q):
            return False
        return not any(PL.contains(Q, px, py) for px, py in P)

    @staticmethod
    def overlap(a, b):
        return a[0] < b[0] + b[2] - .01 and b[0] < a[0] + a[2] - .01 and a[1] < b[1] + b[3] - .01 and b[1] < a[1] + a[3] - .01

    def fits_at(self, r, ignore=None, surface=None):
        with self.on(surface):
            me = next((o for o in self.holders() if o["id"] == ignore), None)
            if not self.inside(r):
                # a stretched Gridfinity bin follows its cells, so a trimmed corner cell doesn't stop it
                if not (me is not None and self.stretchable(me) and me["p"].get("fit") and self._gf_ok(r)):
                    return False
            if any(self.overlap(r, k) for k in self.keepouts()):
                return False
            if me is not None and not self.blocks(me):
                return True
            return not any(o["id"] != ignore and self.blocks(o) and self.overlap(r, self.rect(o))
                           for o in self.holders())

    def _gf_ok(self, r):
        """A rectangle on the plate whose cells cover most of it (a stretched bin there is cut to its cells)."""
        x, y, w, d = r
        pw, pd = self.plate_size()
        if x < -0.05 or y < -0.05 or x + w > pw + 0.05 or y + d > pd + 0.05:
            return False
        cells = self.gf_cover(r)
        return bool(cells) and sum(c["w"] * c["d"] for c in cells) > 0.6 * w * d

    def blocks(self, h):
        """False for a floor bump low enough to hide in a recess under the plate: holders can sit over it."""
        if h["geo"] != "bump":
            return True
        P = self.plate
        if P["mount"] == "loose" or self.surface_of(h) != "floor":
            return True
        return float(h["p"].get("hgt", 3.0)) > P["t"] - 0.8

    def fits(self, h, surface=None):
        return self.fits_at(self.rect(h), h["id"], surface or self.surface_of(h))

    def stack(self, h, surface=None):
        s = surface or self.surface_of(h)
        P = self.plate
        tray = self.is_tray(s)
        riser = 0.0 if s == "lid" or self.gf_on() or tray or P["mount"] == "loose" else P["riser"]
        plate = 0.0 if P["mount"] == "loose" else (GF_BASE + self.gf_floor(s) if self.gf_on() else P["t"])
        if tray:
            plate += P["t"]           # a tray has its own solid floor under the pegs or cells
        return {"riser": riser, "plate": plate, "h": h["h"], "up": h["up"], "total": riser + plate + h["h"] + h["up"]}

    def height_over(self, h, surface=None):
        s = surface or self.surface_of(h)
        return max(0.0, self.stack(h, s)["total"] - self.surface_height(s))

    def problems(self, surface=None):
        s = surface or self.surface
        out = []
        for h in self.holders(s):
            if not self.fits(h, s):
                out.append((h, "won't fit"))
            elif h["geo"] in NOPRINT:
                continue
            elif self.height_over(h, s) > 0:
                out.append((h, "hits the lid"))
            elif not self.bed_ok(h):
                out.append((h, "too big to print"))
        return out

    # -- print bed: holders bigger than the bed are split into pieces
    def bed_room(self):
        b = usable_bed(self.plate["bed"])
        return b["x"] - BED_MARGIN, b["y"] - BED_MARGIN

    def fits_bed(self, w, d):
        bx, by = self.bed_room()
        return (w <= bx and d <= by) or (w <= by and d <= bx)

    def split_plan(self, h):
        """How a holder bigger than the print bed is cut: {"xs","ys"} (seam positions across the holder,
        in its placed frame from its back-left corner), "n" pieces, "ok" when every piece fits the bed.
        None when the holder fits the bed whole, or the holders print on the plate anyway (fused)."""
        dm = self.dims(h)
        w, d = dm["w"], dm["d"]
        if self.fits_bed(w, d) or self.plate["mount"] == "fused" or h["geo"] in NOPRINT:
            return None
        if not self.plate.get("splitBig", True):
            return {"xs": [], "ys": [], "n": 1, "ok": False}
        man = self.holder_cuts(h)
        if man is not None:
            xs, ys = man["xs"], man["ys"]
            ok = all(pc["ok"] for pc in self.holder_pieces(h, xs, ys))
            return {"xs": list(xs), "ys": list(ys), "n": (len(xs) + 1) * (len(ys) + 1), "ok": ok, "manual": True}
        bx, by = self.bed_room()
        best = None
        for ax, ay in ((bx, by), (by, bx)):
            nx, ny = max(1, math.ceil(w / ax - 1e-9)), max(1, math.ceil(d / ay - 1e-9))
            if best is None or nx * ny < best[0]:
                best = (nx * ny, ax, ay)
        _, ax, ay = best
        busy = self._busy_spans(h)
        xs = self._seam_axis(w, ax, [b[0] for b in busy])
        ys = self._seam_axis(d, ay, [b[1] for b in busy])
        cuts = [0.0] + xs + [w], [0.0] + ys + [d]
        ok = all(cuts[0][i + 1] - cuts[0][i] <= ax + .01 for i in range(len(cuts[0]) - 1)) and \
            all(cuts[1][j + 1] - cuts[1][j] <= ay + .01 for j in range(len(cuts[1]) - 1))
        return {"xs": xs, "ys": ys, "n": (len(xs) + 1) * (len(ys) + 1), "ok": ok}

    # cuts placed by hand (the holder's Pieces window). They're kept with the holder as it's placed:
    # turning or resizing it goes back to PackIT's own cuts.
    def _cut_key(self, h):
        dm = self.dims(h)
        return [int(h.get("rot", 0)) % 360, round(dm["w"], 1), round(dm["d"], 1)]

    def holder_cuts(self, h):
        """The cuts placed by hand on a holder, {"xs","ys"} in its placed frame, or None to work them out."""
        c = h.get("cuts")
        if not c or c.get("key") != self._cut_key(h):
            return None
        dm = self.dims(h)
        xs = sorted(v for v in c.get("xs", []) if 1.0 < v < dm["w"] - 1.0)
        ys = sorted(v for v in c.get("ys", []) if 1.0 < v < dm["d"] - 1.0)
        return {"xs": xs, "ys": ys}

    def set_holder_cuts(self, h, xs, ys):
        h["cuts"] = {"key": self._cut_key(h), "xs": sorted(round(v, 1) for v in xs),
                     "ys": sorted(round(v, 1) for v in ys)}

    def clear_holder_cuts(self, h):
        h.pop("cuts", None)

    def holder_pieces(self, h, xs=None, ys=None):
        """Each piece of a split holder: [{"i","j","x","y","w","d","ok"}] in its placed frame; ok when it
        fits the printable area of the bed (either way round)."""
        dm = self.dims(h)
        if xs is None or ys is None:
            sp = self.split_plan(h)
            xs, ys = (sp["xs"], sp["ys"]) if sp else ([], [])
        cx = [0.0] + sorted(xs) + [dm["w"]]
        cy = [0.0] + sorted(ys) + [dm["d"]]
        out = []
        for j in range(len(cy) - 1):
            for i in range(len(cx) - 1):
                w, d = cx[i + 1] - cx[i], cy[j + 1] - cy[j]
                out.append({"i": i, "j": j, "x": cx[i], "y": cy[j], "w": w, "d": d,
                            "ok": self.fits_bed(w - .01, d - .01)})
        return out

    def even_holder_cuts(self, h):
        """Cuts that split a holder into pieces of the same size, as few as fit the bed: (xs, ys)."""
        dm = self.dims(h)
        w, d = dm["w"], dm["d"]
        bx, by = self.bed_room()
        best = None
        for ax, ay in ((bx, by), (by, bx)):
            nx, ny = max(1, math.ceil(w / ax - 1e-9)), max(1, math.ceil(d / ay - 1e-9))
            if best is None or nx * ny < best[0] or (nx * ny == best[0] and abs(w / nx - d / ny) < best[3]):
                best = (nx * ny, nx, ny, abs(w / nx - d / ny))
        _, nx, ny, _ = best
        return [round(w * i / nx, 1) for i in range(1, nx)], [round(d * j / ny, 1) for j in range(1, ny)]

    def cuts_through_pockets(self, h, xs, ys):
        """How many of the given cuts go through a pocket or tool."""
        busy = self._busy_spans(h)
        n = 0
        for k, vs in ((0, xs), (1, ys)):
            for v in vs:
                if any(b[k][0] + 0.5 < v < b[k][1] - 0.5 for b in busy):
                    n += 1
        return n

    def _busy_spans(self, h):
        """Spans of a holder's cutouts along x and along y, in its placed frame: where a seam would
        cut through a pocket."""
        dm = self.dims(h)
        g, ox, oy, ud = dm["g"], dm["ox"], dm["oy"], dm["ud"]
        out = []
        items = [cut_bounds(c) for c in g["cuts"]] + [(r["x"] - r["ro"], r["y"] - r["ro"], r["x"] + r["ro"],
                                                       r["y"] + r["ro"]) for r in g["rings"]]
        items += [(q["x"], q["y"], q["x"] + q["w"], q["y"] + q["h"]) for q in g["divs"]]
        for x0, y0, x1, y1 in items:
            x0, x1, y0, y1 = x0 + ox, x1 + ox, y0 + oy, y1 + oy
            if h.get("rot", 0) % 180:
                x0, x1, y0, y1 = ud - y1, ud - y0, x0, x1
            out.append(((x0, x1), (y0, y1)))
        return out

    def _seam_axis(self, L, room, spans):
        """Seam positions along one side of length L so no piece is longer than room, picked to
        miss cutouts and, on a plate, to fall on a peg square or cell line."""
        n = max(1, math.ceil(L / room - 1e-9))
        if n <= 1:
            return []
        if self.gf_on():
            cand = [k * GF - GF_GAP / 2 for k in range(1, int(L / GF) + 1)]
        elif self.grid_on() and self.plate["roundGrid"]:
            g = self.plate["grid"]
            cand = [k * g - PLATE_GAP / 2 for k in range(1, int(L / g) + 1)]
        else:
            cand = [float(k) for k in range(8, int(L) - 7)]
        cand = [c for c in cand if 8.0 <= c <= L - 8.0]

        def cost(c):
            return sum(min(c - a, b - c) + 3.0 for a, b in spans if a - 1.2 < c < b + 1.2)
        out, start = [], 0.0
        for k in range(1, n):
            left = L - start
            parts = n - k + 1
            ideal = start + left / parts
            ok = [c for c in cand if start + 15 < c <= start + room and L - c <= room * (n - k) + .01]
            if not ok:
                ok = [c for c in cand if start < c <= start + room] or [start + min(room, left / 2)]
            c = min(ok, key=lambda c: (round(cost(c), 1), abs(c - ideal)))
            out.append(round(c, 2))
            start = c
        return out

    def bed_ok(self, h):
        sp = self.split_plan(h)
        return sp is None or sp["ok"]

    # -- clips between touching holders
    def clips(self, surface=None):
        if not self.plate["clips"]:
            return []
        hs = [h for h in self.holders(surface) if h["geo"] not in NOPRINT]
        rs = [(h["id"], self.rect(h)) for h in hs]
        out = []
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                ia, A = rs[i]
                ib, B = rs[j]
                for e1, e2 in ((A[0] + A[2], B[0]), (B[0] + B[2], A[0])):
                    if abs(e1 - e2) <= CLIP_GAP:
                        y0, y1 = max(A[1], B[1]), min(A[1] + A[3], B[1] + B[3])
                        ov = y1 - y0
                        if ov >= CLIP_MIN:
                            n = 2 if ov >= 110 else 1
                            for k in range(1, n + 1):
                                out.append({"x": (e1 + e2) / 2, "y": y0 + ov * k / (n + 1), "v": True, "a": ia, "b": ib})
                for e1, e2 in ((A[1] + A[3], B[1]), (B[1] + B[3], A[1])):
                    if abs(e1 - e2) <= CLIP_GAP:
                        x0, x1 = max(A[0], B[0]), min(A[0] + A[2], B[0] + B[2])
                        ov = x1 - x0
                        if ov >= CLIP_MIN:
                            n = 2 if ov >= 110 else 1
                            for k in range(1, n + 1):
                                out.append({"x": x0 + ov * k / (n + 1), "y": (e1 + e2) / 2, "v": False, "a": ia, "b": ib})
        return out

    # -- tiles
    def tiles(self):
        """(cols, rows, tile width, tile depth) of the plate split to fit the print bed."""
        if self.plate["mount"] == "loose" and not self.is_tray():
            return 0, 0, 0.0, 0.0
        xs, ys = self.tile_seams()
        nx, ny = len(xs) - 1, len(ys) - 1
        pw, pd = self.plate_size()
        return nx, ny, pw / nx, pd / ny

    @staticmethod
    def _seams(lines, L, maxw):
        inner = [v for v in lines if 0.01 < v < L - 0.01]
        out, prev = [0.0], 0.0
        for b in inner + [L]:
            if b - out[-1] > maxw and prev > out[-1]:
                out.append(prev)
            prev = b
        out.append(L)
        # as many pieces as that, but evened out, so there's no thin strip left at one end
        n = len(out) - 1
        if n > 1:
            even, ok = [0.0], True
            for k in range(1, n):
                c = min((v for v in inner if v > even[-1] + 0.01), key=lambda v: abs(v - L * k / n), default=None)
                if c is None:
                    ok = False
                    break
                even.append(c)
            even.append(L)
            if ok and all(0.01 < b - a <= maxw + 1e-6 for a, b in zip(even, even[1:])):
                return even
        return out

    def tile_seams(self):
        """Where the plate is cut into print-bed-sized tiles: (x cuts, y cuts), each from 0 to the
        plate size. Cuts you placed yourself (Base pieces) win; otherwise they're worked out to fit the bed."""
        man = self.manual_cuts()
        if man is not None:
            pw, pd = self.plate_size()
            xs = sorted(v for v in man["xs"] if 0.5 < v < pw - 0.5)
            ys = sorted(v for v in man["ys"] if 0.5 < v < pd - 0.5)
            return [0.0] + xs + [pw], [0.0] + ys + [pd]
        return self.auto_seams()

    def manual_cuts(self, surface=None):
        """The cuts placed by hand on this surface's base, {"xs","ys"}, or None to work them out."""
        return (self.plate.get("cuts") or {}).get(surface or self.surface)

    def set_manual_cuts(self, xs, ys, surface=None):
        c = self.plate.setdefault("cuts", {})
        c[surface or self.surface] = {"xs": sorted(round(v, 2) for v in xs), "ys": sorted(round(v, 2) for v in ys)}

    def clear_manual_cuts(self, surface=None):
        c = self.plate.get("cuts") or {}
        if surface is None:
            c.clear()
        else:
            c.pop(surface, None)

    def cut_lines(self):
        """Where a cut may go, across and down: between Gridfinity cells, between peg squares, or every 10 mm."""
        pw, pd = self.plate_size()
        if self.gf_on():
            xs, ys = self.gf_axis(pw), self.gf_axis(pd)
        elif self.grid_on():
            g = self.plate["grid"]
            ox, oy = self.grid_origin()
            xs = [ox + k * g for k in range(int((pw - ox) / g) + 1)]
            ys = [oy + k * g for k in range(int((pd - oy) / g) + 1)]
        else:
            xs = [k * 10.0 for k in range(int(pw / 10) + 1)]
            ys = [k * 10.0 for k in range(int(pd / 10) + 1)]
        return ([v for v in xs if 1.0 < v < pw - 1.0], [v for v in ys if 1.0 < v < pd - 1.0])

    def pieces(self):
        """Each base piece as it will print: [{"i","j","x","y","w","d" (plate area), "pw","pd" (printed size,
        joints and a tray's rim included), "ok" (fits the printable area of the bed)}]."""
        xs, ys = self.tile_seams()
        extra = DOVE_DEPTH if self.joined() else 0.0
        rim = TRAY_RIM if self.is_tray() else 0.0
        bx, by = self.bed_room()
        import manifold3d as m3d
        pcs = m3d.CrossSection([self.plate_poly()])
        out = []
        for j in range(len(ys) - 1):
            for i in range(len(xs) - 1):
                x, y, w, d = xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]
                # the part of the plate inside this piece (a shaped box can leave a piece smaller, or empty)
                q = (pcs ^ m3d.CrossSection.square((w, d)).translate((x, y)))
                if q.area() < 1.0:
                    continue
                bb = q.bounds()
                ix, iy, iw, idd = bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]
                pw_ = iw + (extra if i < len(xs) - 2 else 0.0) + (rim if i == 0 else 0) + (rim if i == len(xs) - 2 else 0)
                pd_ = idd + (extra if j < len(ys) - 2 else 0.0) + (rim if j == 0 else 0) + (rim if j == len(ys) - 2 else 0)
                out.append({"i": i, "j": j, "x": x, "y": y, "w": w, "d": d, "pw": round(pw_, 1), "pd": round(pd_, 1),
                            "ok": pw_ <= bx + 0.05 and pd_ <= by + 0.05})
        return out

    def auto_seams(self):
        """Cuts worked out to fit the printable area of the bed, as few pieces as it takes."""
        pw, pd = self.plate_size()
        bed = usable_bed(self.plate["bed"])
        k = BED_MARGIN + (2 * TRAY_RIM if self.is_tray() else 0)       # a tray's rim adds to its edge tiles
        if self.joined():
            k += DOVE_DEPTH       # a tile's dovetail tabs reach into its neighbour, past the seam
        if self.gf_on():
            return (self._seams(self.gf_axis(pw), pw, bed["x"] - k), self._seams(self.gf_axis(pd), pd, bed["y"] - k))
        nx = max(1, math.ceil(pw / (bed["x"] - k)))
        ny = max(1, math.ceil(pd / (bed["y"] - k)))
        return [pw * i / nx for i in range(nx + 1)], [pd * j / ny for j in range(ny + 1)]

    def largest_tile(self):
        """Width and depth of the biggest plate tile, dovetail tabs and a tray's rim included."""
        xs, ys = self.tile_seams()
        extra = DOVE_DEPTH if self.joined() else 0.0
        rim = 2 * TRAY_RIM if self.is_tray() else 0.0
        w = max(b - a for a, b in zip(xs, xs[1:])) + (extra if len(xs) > 2 else 0.0)
        d = max(b - a for a, b in zip(ys, ys[1:])) + (extra if len(ys) > 2 else 0.0)
        return w + (rim if len(xs) <= 2 else rim / 2), d + (rim if len(ys) <= 2 else rim / 2)

    def tile_count(self):
        nx, ny, _, _ = self.tiles()
        return nx * ny

    # -- placing
    def free_rect_at(self, px, py, ignore=None):
        """The largest clear rectangle around a point, for the sized-to-fit cup."""
        pw, pd = self.plate_size()
        obs = [self.rect(o) for o in self.holders() if o["id"] != ignore]
        if any(o[0] < px < o[0] + o[2] and o[1] < py < o[1] + o[3] for o in obs):
            return None
        if self.gf_on():
            return self._gf_free(px, py, obs)
        x0, x1 = 0.0, pw
        for o in obs:
            if o[1] < py < o[1] + o[3]:
                if o[0] + o[2] <= px:
                    x0 = max(x0, o[0] + o[2])
                if o[0] >= px:
                    x1 = min(x1, o[0])
        y0, y1 = 0.0, pd
        for o in obs:
            if o[0] < x1 and o[0] + o[2] > x0:
                if o[1] + o[3] <= py:
                    y0 = max(y0, o[1] + o[3])
                if o[1] >= py:
                    y1 = min(y1, o[1])
        if self.grid_on():
            g = self.plate["grid"]
            ox, oy = self.grid_origin()
            q = PLATE_GAP / 2
            cx0 = math.ceil((x0 - ox - q) / g - 1e-6)
            cx1 = math.floor((x1 - ox + q) / g + 1e-6)
            cy0 = math.ceil((y0 - oy - q) / g - 1e-6)
            cy1 = math.floor((y1 - oy + q) / g + 1e-6)
            r = [ox + cx0 * g + q, oy + cy0 * g + q, (cx1 - cx0) * g - PLATE_GAP, (cy1 - cy0) * g - PLATE_GAP]
            st = g
        else:
            gap = 1.0
            r = [x0 + (gap if x0 > 0 else 0), y0 + (gap if y0 > 0 else 0), 0, 0]
            r[2] = x1 - (gap if x1 < pw else 0) - r[0]
            r[3] = y1 - (gap if y1 < pd else 0) - r[1]
            st = 1.0
        return self._trim(tuple(r), px, py, st, 15.0)

    def _trim(self, r, px, py, st, mn):
        """Trim whichever side of r pokes out of the plate (sloped walls, notches) one step at a
        time, keeping (px, py) inside, until it fits. None if it gets smaller than mn."""
        P = self.plate_poly()

        def outside(q):
            x, y, w, d = q
            n = 0
            for i in range(5):
                for j in range(5):
                    if (i in (0, 4) or j in (0, 4)) and not PL.contains(P, x + 0.05 + (w - 0.1) * i / 4,
                                                                         y + 0.05 + (d - 0.1) * j / 4):
                        n += 1
            return n
        q = list(r)
        for _ in range(600):
            if q[2] < mn or q[3] < mn or self.inside(tuple(q)):
                break
            moves = []
            for m in ((st, 0, -st, 0), (0, 0, -st, 0), (0, st, 0, -st), (0, 0, 0, -st)):
                c = [q[0] + m[0], q[1] + m[1], q[2] + m[2], q[3] + m[3]]
                if c[0] <= px <= c[0] + c[2] and c[1] <= py <= c[1] + c[3]:
                    moves.append((outside(c), -c[2] * c[3], c))
            if not moves:
                break
            q = min(moves)[2]
        q = tuple(q)
        return q if q[2] >= mn and q[3] >= mn and self.inside(q) else None

    def _gf_free(self, px, py, obs):
        """The biggest block of free baseplate cells around a point (up to GF_FIT_MAX each way),
        as a bin rectangle."""
        cells = {(c["i"], c["j"]): c for c in self.gf_cells()}
        q = GF_GAP / 2

        def free(c):
            r = (c["x"] + q, c["y"] + q, c["w"] - GF_GAP, c["d"] - GF_GAP)
            return not any(self.overlap(r, o) for o in obs)
        start = next((c for c in cells.values() if c["x"] <= px <= c["x"] + c["w"] and
                      c["y"] <= py <= c["y"] + c["d"]), None)
        if start is None or not free(start):
            return None

        def rect(i0, i1, j0, j1):
            cs = []
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    c = cells.get((i, j))
                    # same-size cells only, so a bin on a partial strip stays in that strip
                    if c is None or not free(c) or abs(c["w"] - start["w"]) > .01 or abs(c["d"] - start["d"]) > .01:
                        return None
                    cs.append(c)
            x0, y0 = min(c["x"] for c in cs), min(c["y"] for c in cs)
            x1, y1 = max(c["x"] + c["w"] for c in cs), max(c["y"] + c["d"] for c in cs)
            r = (x0 + q, y0 + q, x1 - x0 - GF_GAP, y1 - y0 - GF_GAP)
            return r if self.inside(r) else None
        b = [start["i"], start["i"], start["j"], start["j"]]
        grown = True
        while grown:
            grown = False
            for k, dv in ((1, 1), (3, 1), (0, -1), (2, -1)):
                t = list(b)
                t[k] += dv
                if t[1] - t[0] >= GF_FIT_MAX or t[3] - t[2] >= GF_FIT_MAX:
                    continue
                if rect(*t):
                    b, grown = t, True
        return rect(*b)

    def first_free(self, h):
        pw, pd = self.plate_size()
        if self.gf_on():
            q = GF_GAP / 2
            for c in sorted(self.gf_cells(), key=lambda c: (c["y"], c["x"])):
                if self.fits_at(self.rect(h, c["x"] + q, c["y"] + q), -1):
                    return c["x"] + q, c["y"] + q
            return None
        if self.grid_on():
            ox, oy = self.grid_origin()
            st, q = self.plate["grid"], PLATE_GAP / 2
        else:
            ox, oy, st, q = 0.0, 0.0, 2.0, 0.0
        y = oy + q
        while y <= pd:
            x = ox + q
            while x <= pw:
                if self.fits_at(self.rect(h, x, y), -1):
                    return x, y
                x += st
            y += st
        return None

    def resnap(self):
        """After the plate changes (peg grid or Gridfinity), move every holder onto the nearest
        cell, or the first free one. Returns how many couldn't be placed."""
        if not self.snap_on():
            return 0
        lost, cur = 0, self.d["surface"]
        try:
            for s in self.surfaces():
                self.d["surface"] = s
                hs = self.holders(s)
                for h in hs:
                    h["x"], h["y"] = self.snap_xy(h["x"], h["y"])
                for k, h in enumerate(hs):
                    if self.inside(self.rect(h)) and not any(self.overlap(self.rect(h), self.rect(o)) for o in hs[:k]):
                        continue
                    saved = h["x"], h["y"]
                    h["x"], h["y"] = -1e5, -1e5        # out of the way while we look for room
                    spot = self.first_free(h)
                    if spot is None:
                        h["x"], h["y"] = saved
                        lost += 1
                    else:
                        h["x"], h["y"] = spot
        finally:
            self.d["surface"] = cur
        return lost

    def arrange(self, surface=None):
        """Pack the holders on a surface tightly from the back-left corner, biggest first, turning each
        the way that keeps the layout shallowest. Keep-clear areas and floor bumps stay where they are.
        Returns how many couldn't be placed (they keep their old spots)."""
        with self.on(surface):
            hs = [h for h in self.holders() if h["geo"] not in NOPRINT]
            old = {h["id"]: (h["x"], h["y"], h.get("rot", 0)) for h in hs}
            for h in hs:
                h["x"], h["y"] = -1e5, -1e5
            hs.sort(key=lambda h: -(self.dims(h)["w"] * self.dims(h)["d"]))
            lost = 0
            for h in hs:
                best = None
                for rot in (0, 90):
                    h["rot"] = rot
                    sp = self.first_free(h)
                    if sp is None:
                        continue
                    dm = self.dims(h)
                    k = (round(sp[1] + dm["d"], 1), round(sp[0] + dm["w"], 1))
                    if best is None or k < best[0]:
                        best = (k, rot, sp)
                if best is None:
                    h["x"], h["y"], h["rot"] = old[h["id"]]
                    lost += 1
                else:
                    h["rot"] = best[1]
                    h["x"], h["y"] = best[2]
            return lost

    def tip_risk(self, h):
        """For tools that stand up in holes: how many times taller the tool stands above the holder than
        the hole is deep. Over about 3, a bump can knock it over."""
        if h["geo"] not in ("holes", "hex", "tubes") or h["up"] <= 0:
            return 0.0
        depth = h["h"] - 1.6
        if h["geo"] == "hex":
            depth = min(depth, 14.0)
        if h.get("through") and h["geo"] in THROUGH_GEOS:
            depth = h["h"] + self.plate["t"]
        return h["up"] / max(depth, 1.0)

    def pack_rows(self, rows, surface):
        """Lay holders out row by row on the grid (used for the sample layout)."""
        ox, oy = self.grid_origin() if self.grid_on() else (0.0, 0.0)
        q = PLATE_GAP / 2
        y = oy + q
        for row in rows:
            x, mh = ox + q, 0.0
            for h in row:
                h["x"], h["y"] = x, y
                dm = self.dims(h)
                x += dm["w"] + PLATE_GAP
                mh = max(mh, dm["d"])
                self.holders(surface).append(h)
            y += mh + PLATE_GAP

    # -- footprint editing
    def edit_points(self):
        b = self.box
        if b.get("shape"):
            return [list(p) for p in b["shape"]]
        return [[0.0, 0.0], [b["W"], 0.0], [b["W"], b["D"]], [0.0, b["D"]]]

    def set_shape(self, pts):
        """Set a custom footprint (box coordinates). Moves holders with it if the origin shifts."""
        b = self.box
        if pts is None:
            b["shape"] = None
            return
        pts = [[round(float(x), 2), round(float(y), 2)] for x, y in pts]
        if len(pts) < 3 or abs(PL.area(pts)) < 100:
            raise ValueError("A footprint needs at least 3 corners around a real area.")
        x0, y0, w, h = PL.bbox(pts)
        if x0 or y0:
            pts = [[x - x0, y - y0] for x, y in pts]
            for s in self.d["surfaces"]:
                for hd in self.d["surfaces"][s]:
                    hd["x"] -= x0
                    hd["y"] -= y0
        b["W"], b["D"] = round(w, 2), round(h, 2)
        rect = len(pts) == 4 and len({(x, y) for x, y in pts}) == 4 and all(
            (abs(x) < .01 or abs(x - w) < .01) and (abs(y) < .01 or abs(y - h) < .01) for x, y in pts)
        b["shape"] = None if rect else pts

    def scale_shape(self, W=None, D=None):
        b = self.box
        if not b.get("shape"):
            return
        fx = (W / b["W"]) if W else 1.0
        fy = (D / b["D"]) if D else 1.0
        b["shape"] = [[round(x * fx, 2), round(y * fy, 2)] for x, y in b["shape"]]


def sample_doc():
    doc = Doc()
    doc.d["name"] = "Service van, large box"
    n = iter(range(1, 1000))
    H = lambda key, **kw: new_holder(next(n), key, **kw)
    doc.pack_rows([
        [H("drivers", name="Long drivers", up=228.0, label="PH / SL"),
         H("precision", name="Precision drivers", p={"cols": 7}), H("hexbits", p={"cols": 8, "rows": 3})],
        [H("pliers", p={"count": 7}), H("wrench", name="Combination wrenches", p={"count": 9})],
        [H("tubes", name="Cutters"), H("cup", name="Screws and anchors"), H("battery", name="Battery")],
        [H("cradle", name="Rotary tool", p={"len": 236})],
    ], "floor")
    doc.pack_rows([
        [H("hexbits", name="Driver bits", p={"cols": 14, "rows": 2}, h=14.0, up=25.0)],
        [H("cradle", name="Utility knife", p={"len": 160, "dia": 30}, h=30.0, up=4.0)],
        [H("cradle", name="Marker", p={"len": 140, "dia": 16}, h=20.0, up=0.0)],
        [H("cradle", name="Marker", p={"len": 140, "dia": 16}, h=20.0, up=0.0)],
    ], "lid")
    return doc
