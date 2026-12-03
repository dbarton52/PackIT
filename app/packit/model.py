"""The PackIT layout document: the box, its base plate, and the holders on the
floor and in the lid. Pure Python, no Qt. All lengths are millimetres.

Plan coordinates: x runs left to right and y runs from the back wall towards
the front (down the screen), origin at the back-left corner of the base plate.
A holder's (x, y) is its back-left corner.
"""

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

CATS = [
    ("drivers", "Drivers and pens"),
    ("pliers", "Pliers and wrenches"),
    ("bits", "Bits and small parts"),
    ("power", "Power tools and batteries"),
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
    ("hexbits", "bits", "Hex bit strip", "1/4 in hex bits, push fit", "hex",
     {"cols": 12, "rows": 2, "af": 6.6, "pitch": 11}, 18, 25, False),
    ("sockets", "bits", "Socket posts", "Round sockets on short posts", "holes",
     {"cols": 5, "rows": 2, "dia": 22, "pitch": 28}, 12, 40, False),
    ("cup", "bits", "Parts cup", "Open bin with dividers", "cup",
     {"w": 150, "d": 100, "divX": 3, "divY": 2}, 50, 0, False),
    ("battery", "power", "Battery dock", "Slide-in pocket, finger notch", "pocket",
     {"pw": 76, "pd": 116}, 30, 60, False),
    ("cradle", "power", "Tool cradle", "Lay-flat pocket for a tool", "cradle",
     {"len": 240, "dia": 52}, 38, 20, False),
    ("fit", "filler", "Sized-to-fit cup", "Grows to fill the gap you drop it in", "cup",
     {"w": 60, "d": 60, "divX": 1, "divY": 1}, 50, 0, False),
    ("block", "filler", "Filler block", "Solid spacer, stops sliding", "block",
     {"w": 40, "d": 40}, 20, 0, False),
]
LIB = {e[0]: {"key": e[0], "cat": e[1], "name": e[2], "desc": e[3], "geo": e[4], "p": e[5], "h": e[6],
              "up": e[7], "through": e[8]} for e in LIBRARY}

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
    "cup": [("w", "Width", "mm", 20, 600, False), ("d", "Depth", "mm", 20, 600, False),
            ("divX", "Columns", "", 1, 10, True), ("divY", "Rows", "", 1, 10, True)],
    "pocket": [("pw", "Pocket width", "mm", 20, 300, False), ("pd", "Pocket length", "mm", 20, 300, False)],
    "cradle": [("len", "Tool length", "mm", 40, 600, False), ("dia", "Tool body diameter", "mm", 10, 150, False)],
    "block": [("w", "Width", "mm", 5, 600, False), ("d", "Depth", "mm", 5, 600, False)],
    "outline": [("depth", "Pocket depth", "mm", 3, 120, False)],
}
GEO_NAMES = {"holes": "Round holes", "tubes": "Tube cluster", "slots": "Slots", "hex": "Hex bit strip",
             "cup": "Open cup", "pocket": "Pocket", "cradle": "Lay-flat cradle", "block": "Filler block",
             "outline": "Traced outline"}
THROUGH_GEOS = ("holes", "slots")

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

MOUNTS = [("grid", "Peg into a grid"), ("fused", "Printed onto the plate"), ("loose", "Loose, no plate")]
JOINTS = [("dovetail", "Dovetail"), ("pins", "Butt with pins"), ("none", "Plain butt")]


# ------------------------------------------------------------------ holder geometry
def geom(g, p):
    """Footprint and cutouts of a holder in its own plan coordinates (mm, y down).
    Returns {"w","d","cuts","rings","divs"}. Cut kinds: c (circle), h (hex),
    r (rounded rect, optional tilt a), p (polygon pts)."""
    E = EDGE
    cuts, rings, divs = [], [], []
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
    elif g == "cup":
        w, d = p["w"], p["d"]
        wall = 1.6
        nx, ny = int(p["divX"]), int(p["divY"])
        cw = (w - 2 * wall - (nx - 1) * wall) / nx
        ch = (d - 2 * wall - (ny - 1) * wall) / ny
        for j in range(ny):
            for i in range(nx):
                divs.append({"x": wall + i * (cw + wall), "y": wall + j * (ch + wall), "w": cw, "h": ch})
    elif g == "pocket":
        w, d = p["pw"] + 12, p["pd"] + 10
        cuts.append({"t": "r", "x": w / 2, "y": d / 2 + 1, "w": p["pw"], "h": p["pd"], "a": 0, "rx": 4})
        nr = min(16, p["pw"] / 3)
        cuts.append({"t": "r", "x": w / 2, "y": d - nr * .8, "w": 2 * nr, "h": nr * 1.6, "a": 0, "rx": nr * .6,
                     "notch": True})
    elif g == "cradle":
        w, d = p["len"] + 2 * E, p["dia"] + 2 * E
        bl, nd = p["len"] * .62, p["dia"] * .55
        cuts.append({"t": "r", "x": E + bl / 2, "y": d / 2, "w": bl, "h": p["dia"], "a": 0, "rx": p["dia"] / 2})
        cuts.append({"t": "r", "x": E + bl + (p["len"] - bl) / 2 - 2, "y": d / 2, "w": p["len"] - bl + 4, "h": nd,
                     "a": 0, "rx": nd / 2})
        nr = min(10, p["dia"] * .45)
        cuts.append({"t": "r", "x": E + bl * .5, "y": d / 2, "w": 2 * nr, "h": d, "a": 0, "rx": nr * .6, "notch": True})
    elif g == "outline":
        w, d = p["ow"], p["od"]
        cuts.append({"t": "p", "pts": [tuple(q) for q in p["pts"]]})
        if p.get("notch", True):
            nr = min(11, d * .2)
            cuts.append({"t": "r", "x": p.get("nx") or w / 2, "y": d / 2, "w": 2 * nr, "h": d, "a": 0, "rx": nr * .6,
                         "notch": True})
    else:
        w, d = p["w"], p["d"]
    return {"w": round(w, 2), "d": round(d, 2), "cuts": cuts, "rings": rings, "divs": divs}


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
                  "clips": True, "bed": {"x": 256.0, "y": 256.0}, "joint": "dovetail"},
        "surfaces": {"floor": [], "lid": []}, "surface": "floor",
        "custom": [],
    }


def new_holder(hid, key, x=0.0, y=0.0, lib_entry=None, **kw):
    L = lib_entry or LIB[key]
    h = {"id": hid, "key": L["key"], "geo": L["geo"], "cat": L["cat"], "name": L["name"],
         "p": copy.deepcopy(L["p"]), "h": float(L["h"]), "up": float(L["up"]), "x": float(x), "y": float(y),
         "rot": 0, "label": "", "through": bool(L.get("through", False))}
    for k, v in kw.items():
        if k == "p":
            h["p"].update(v)
        else:
            h[k] = v
    return h


class Doc:
    """Wraps the JSON-able document dict with the layout rules."""

    def __init__(self, data=None):
        self.d = data or default_doc()
        self._normalize()

    # -- persistence
    def to_json(self):
        return json.dumps(self.d, indent=1)

    @classmethod
    def from_json(cls, text):
        data = json.loads(text)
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
        for s in ("floor", "lid"):
            d["surfaces"].setdefault(s, [])
            for h in d["surfaces"][s]:
                h.setdefault("rot", 0)
                h.setdefault("label", "")
                h.setdefault("through", False)
                h.setdefault("up", 0.0)
        if d.get("surface") not in ("floor", "lid") or (d["surface"] == "lid" and not d["box"]["lid"]):
            d["surface"] = "floor"

    def snapshot(self):
        return copy.deepcopy(self.d)

    # -- holders
    @property
    def surface(self):
        return self.d["surface"]

    def holders(self, surface=None):
        return self.d["surfaces"][surface or self.surface]

    def all_holders(self):
        return self.d["surfaces"]["floor"] + self.d["surfaces"]["lid"]

    def surface_of(self, h):
        return "lid" if any(x is h for x in self.d["surfaces"]["lid"]) else "floor"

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

    def box_poly(self):
        """Inside outline of the box floor in box coordinates (origin at the box's back-left)."""
        b = self.box
        if b.get("shape"):
            return [tuple(p) for p in b["shape"]]
        return PL.rounded_rect(0, 0, b["W"], b["D"], b["r"])

    def plate_size(self):
        c = self.plate["clr"]
        return self.box["W"] - 2 * c, self.box["D"] - 2 * c

    def plate_poly(self):
        """Outline of the base plate in plan coordinates."""
        b, c = self.box, self.plate["clr"]
        if b.get("shape"):
            return [(x - c, y - c) for x, y in PL.offset([tuple(p) for p in b["shape"]], -c)]
        pw, pd = self.plate_size()
        return PL.rounded_rect(0, 0, pw, pd, max(0.0, b["r"] - c))

    def plate_area(self):
        return abs(PL.area(self.plate_poly()))

    def surface_height(self, surface=None):
        s = surface or self.surface
        return self.box["lid"] if s == "lid" else self.box["H"]

    def grid_on(self):
        return self.plate["mount"] == "grid"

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
        g = self.plate["grid"]
        return max(1, math.ceil((v + PLATE_GAP) / g - 1e-6)) * g - PLATE_GAP

    def dims(self, h):
        """Size of a holder on the plate: {"w","d" (as placed), "uw","ud" (unrotated), "ox","oy"
        (where the cutout layout sits inside a grid-rounded body), "g" (geometry)}."""
        g = geom(h["geo"], h["p"])
        w, d = g["w"], g["d"]
        if self.grid_on() and self.plate["roundGrid"]:
            w, d = self.cell_round(w), self.cell_round(d)
        ox, oy = (w - g["w"]) / 2, (d - g["d"]) / 2
        if h.get("rot", 0) % 180:
            return {"w": d, "d": w, "uw": w, "ud": d, "ox": ox, "oy": oy, "g": g}
        return {"w": w, "d": d, "uw": w, "ud": d, "ox": ox, "oy": oy, "g": g}

    def rect(self, h, x=None, y=None):
        dm = self.dims(h)
        return (h["x"] if x is None else x, h["y"] if y is None else y, dm["w"], dm["d"])

    def snap_xy(self, x, y, step=0.0):
        if self.grid_on():
            g = self.plate["grid"]
            ox, oy = self.grid_origin()
            q = PLATE_GAP / 2
            return ox + round((x - ox - q) / g) * g + q, oy + round((y - oy - q) / g) * g + q
        if step:
            return round(x / step) * step, round(y / step) * step
        return x, y

    def step(self, snap=0.0):
        return self.plate["grid"] if self.grid_on() else (snap or 1.0)

    # -- fit
    def inside(self, r):
        x, y, w, d = r
        pw, pd = self.plate_size()
        if x < -0.05 or y < -0.05 or x + w > pw + 0.05 or y + d > pd + 0.05:
            return False
        return PL.rect_inside(self.plate_poly(), x, y, w, d)

    @staticmethod
    def overlap(a, b):
        return a[0] < b[0] + b[2] - .01 and b[0] < a[0] + a[2] - .01 and a[1] < b[1] + b[3] - .01 and b[1] < a[1] + a[3] - .01

    def fits_at(self, r, ignore=None, surface=None):
        if not self.inside(r):
            return False
        return not any(o["id"] != ignore and self.overlap(r, self.rect(o)) for o in self.holders(surface))

    def fits(self, h, surface=None):
        return self.fits_at(self.rect(h), h["id"], surface or self.surface_of(h))

    def stack(self, h, surface=None):
        s = surface or self.surface_of(h)
        P = self.plate
        riser = 0.0 if s == "lid" else P["riser"]
        plate = 0.0 if P["mount"] == "loose" else P["t"]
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
            elif self.height_over(h, s) > 0:
                out.append((h, "hits the lid"))
        return out

    # -- clips between touching holders
    def clips(self, surface=None):
        if not self.plate["clips"]:
            return []
        hs = self.holders(surface)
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
        if self.plate["mount"] == "loose":
            return 0, 0, 0.0, 0.0
        pw, pd = self.plate_size()
        bed = self.plate["bed"]
        nx = max(1, math.ceil(pw / (bed["x"] - 4)))
        ny = max(1, math.ceil(pd / (bed["y"] - 4)))
        return nx, ny, pw / nx, pd / ny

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
        # trim whichever side pokes out of the plate (sloped walls, notches) one step at a
        # time, keeping the drop point inside, until the rectangle fits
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
        for _ in range(400):
            if q[2] < 15 or q[3] < 15 or self.inside(tuple(q)):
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
        return q if q[2] >= 15 and q[3] >= 15 and self.inside(q) else None

    def first_free(self, h):
        pw, pd = self.plate_size()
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
            for s in ("floor", "lid"):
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
