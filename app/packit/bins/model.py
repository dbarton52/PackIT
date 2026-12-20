"""The layout document: drawer, levels, bins, units, and the fit rules.

Pure Python, no Qt. All lengths are millimetres. Coordinates: X runs left to
right, Y runs front to back, origin at the front-left inside corner of the
drawer floor. A bin's (x, y) is its front-left corner.
"""

import copy
import json
import math
import re

FORMAT = 2
GF = 42.0          # Gridfinity pitch
GFGAP = 0.5        # bin = units * 42 - 0.5
GFBASE = 4.75      # Gridfinity foot height (the baseplate fills it)
GF_PLATE_H = 4.65  # baseplate height
MINFILL = 20.0     # a gap narrower than this gets a filler block, not a bin
MINSPACER = 4.0    # narrower than this is left empty
IN = 25.4
EPS = 1e-6

KINDS = {
    "fixed": "Fixed sub-bins",
    "removable": "Removable dividers",
    "gf": "Gridfinity",
    "fill": "Fill-in bin",
    "filler": "Filler block",
    "tool": "Tool cutout",
    "imported": "Imported model",
}
LEVEL_MODES = {"floor": "Drawer floor", "tray": "Tray on the bins below", "stack": "Stacked on the bins below"}
POST_GRIPS = [("smooth", "Smooth"), ("ridges", "Vertical ridges"), ("rings", "Rings"), ("knurl", "Knurled (ridges and rings)")]
HANDLES = [("post", "Centre post"), ("none", "None"), ("bridge", "Bridge bar"),
           ("grip_hole", "Wall with finger hole"), ("pinch_rail", "Wall with pinch rail")]
LABEL_STYLES = [("tab_text", "Engraved text"), ("tab_recess", "Recess for a 12 mm sticker"),
                ("tab_plain", "Plain tab"), ("none", "No tab")]
WALLS = ("front", "back", "left", "right")

BIN_DEFAULTS = {
    "kind": "fixed", "h": None, "subX": 1, "subY": 1, "divAxis": "x", "pitch": 10.0,
    "stacking": True, "lid": False, "handle": "post", "postGrip": "smooth", "cornerMag": False, "subMag": False,
    "subMagStyle": "embedded", "scoops": ["front"], "labelStyle": "tab_text", "label": "", "labels": [],
    # None = use the drawer's default
    "wall": None, "floor": None, "radius": None, "divT": None,
    # hand-placed walls (fixed bins) and dividers (removable bins); None = even split
    "walls": None, "dividers": None, "extraSlots": True, "remT": None,
    # tool cutout / imported model
    "model": None,
    # tool tray: placed library tools (see tooltray.py); empty = an ordinary bin
    "tools": [], "tray": None,
}
TOOL_DEFAULTS = {"path": "", "rx": 0.0, "ry": 0.0, "rz": 0.0, "ox": 0.0, "oy": 0.0,
                 "clearance": 0.6, "depth": None, "style": "silhouette", "notches": True,
                 "margin": 8.0}


def new_level(n, mode):
    return {"name": "Level %d" % n, "mode": mode, "h": None, "plate": None, "bins": []}


def default_doc():
    return {
        "app": "PackIT bins", "format": FORMAT,
        "name": "Untitled drawer", "units": "mm",
        "drawer": {"w": 300.0, "d": 400.0, "h": 60.0},
        "clearance": 0.5, "topClear": 1.0, "trayT": 3.0,
        "wall": 1.2, "floor": 1.2, "radius": 4.0, "divT": 1.2,
        "gfPlateMagnets": False,
        "bed": {"x": 256.0, "y": 256.0},
        "levels": [new_level(1, "floor")], "cur": 0,
        "custom": [{"name": "Drill bit tray", "w": 150.0, "d": 45.0, "h": None, "kind": "removable"}],
        # tool shapes used by tool trays in this layout, by id (copies of library tools)
        "tools": {},
    }


def new_bin(bid, x, y, w, d, **kw):
    b = copy.deepcopy(BIN_DEFAULTS)
    b.update(id=bid, x=float(x), y=float(y), w=float(w), d=float(d))
    b.update(kw)
    if b["kind"] in ("tool", "imported") and not b.get("model"):
        b["model"] = dict(TOOL_DEFAULTS)
    return b


# ------------------------------------------------------------------ units
def fmt(v):
    v = round(v * 10) / 10
    return ("%d" % v) if abs(v - round(v)) < 1e-9 else ("%.1f" % v)


def to_units(doc, mm):
    if doc["units"] == "in":
        v = mm / IN
        # thin things (walls, gaps) need three places to stay meaningful
        v = round(v * 1000) / 1000 if abs(v) < 0.25 else round(v * 100) / 100
        return ("%d" % v) if abs(v - round(v)) < 1e-9 else ("%g" % v)
    return fmt(mm)


def unit_label(doc):
    return "in" if doc["units"] == "in" else "mm"


def with_unit(doc, mm):
    return "%s %s" % (to_units(doc, mm), unit_label(doc))


def dims(doc, w, d):
    return "%s × %s" % (to_units(doc, w), to_units(doc, d))


_frac = re.compile(r"^(\d+(?:\.\d+)?)\s+(\d+)/(\d+)$")


def parse_length(doc, text):
    """'11.75', '11 3/4', '3/4', '11.75in', '11.75"', '298mm', '6 ft', '1.8m', '30cm' -> mm (or None)."""
    t = str(text).strip().lower()
    if not t:
        return None
    unit = doc["units"]
    scale = 1.0
    if t.endswith("mm"):
        unit, t = "mm", t[:-2].strip()
    elif t.endswith("cm"):
        unit, t, scale = "mm", t[:-2].strip(), 10.0
    elif t.endswith("ft") or t.endswith("'"):
        unit, t, scale = "in", t.rstrip("'").removesuffix("ft").strip(), 12.0
    elif t.endswith("m"):
        unit, t, scale = "mm", t[:-1].strip(), 1000.0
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
    v *= scale
    return v * IN if unit == "in" else v


# ------------------------------------------------------------------ document helpers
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
        if not isinstance(data, dict) or "drawer" not in data or "levels" not in data:
            raise ValueError("This isn't a bin layout file.")
        base = default_doc()
        base.update(data)
        return cls(base)

    def _normalize(self):
        d = self.d
        for k, v in default_doc().items():
            d.setdefault(k, copy.deepcopy(v))
        for lv in d["levels"]:
            for k, v in new_level(1, "tray").items():
                lv.setdefault(k, v)
            for b in lv["bins"]:
                for k, v in BIN_DEFAULTS.items():
                    b.setdefault(k, copy.deepcopy(v))
                if b["kind"] in ("tool", "imported"):
                    m = dict(TOOL_DEFAULTS)
                    m.update(b.get("model") or {})
                    b["model"] = m
        d["cur"] = max(0, min(d.get("cur", 0), len(d["levels"]) - 1))

    def snapshot(self):
        return copy.deepcopy(self.d)

    def next_id(self):
        return max([0] + [b["id"] for b in self.all_bins()]) + 1

    # -- levels
    @property
    def cur(self):
        return self.d["cur"]

    def level(self, i=None):
        return self.d["levels"][self.cur if i is None else i]

    def all_bins(self):
        return [b for lv in self.d["levels"] for b in lv["bins"]]

    def level_of(self, b):
        for i, lv in enumerate(self.d["levels"]):
            if any(x is b for x in lv["bins"]):
                return i
        return self.cur

    def find(self, bid, level=None):
        lv = self.level(level)
        return next((b for b in lv["bins"] if b["id"] == bid), None)

    def level_height(self, i):
        lv = self.level(i)
        if lv.get("h"):
            return lv["h"]
        levels = self.d["levels"]
        trays = sum(1 for k, l in enumerate(levels) if k > 0 and l["mode"] == "tray") * self.d["trayT"]
        fixed = sum(l["h"] or 0 for l in levels)
        n_auto = sum(1 for l in levels if not l["h"]) or 1
        dr = self.d["drawer"]
        return max(10.0, round((dr["h"] - self.d["topClear"] - trays - fixed) / n_auto, 1))

    def level_z(self, i):
        z = sum(self.level_height(k) for k in range(i))
        z += sum(self.d["trayT"] for k in range(1, i + 1) if self.level(k)["mode"] == "tray")
        return z

    def plate_rect(self, i=None):
        i = self.cur if i is None else i
        lv = self.level(i)
        if lv["mode"] == "tray" and lv.get("plate"):
            return dict(lv["plate"])
        return {"x": 0.0, "y": 0.0, "w": self.d["drawer"]["w"], "d": self.d["drawer"]["d"]}

    def gf_origin(self, i=None):
        p = self.plate_rect(i)
        nx, ny = int(p["w"] // GF), int(p["d"] // GF)
        return {"nx": nx, "ny": ny, "ox": p["x"] + (p["w"] - nx * GF) / 2, "oy": p["y"] + (p["d"] - ny * GF) / 2}

    def support_fraction(self, i=None):
        i = self.cur if i is None else i
        if i == 0:
            return 1.0
        p, below = self.plate_rect(i), self.level(i - 1)["bins"]
        n = hit = 0
        y = p["y"] + 2.5
        while y < p["y"] + p["d"]:
            x = p["x"] + 2.5
            while x < p["x"] + p["w"]:
                n += 1
                if any(b["x"] <= x <= b["x"] + b["w"] and b["y"] <= y <= b["y"] + b["d"] for b in below):
                    hit += 1
                x += 5
            y += 5
        return hit / n if n else 0.0

    # -- per-bin resolved values
    def bin_height(self, b, i=None):
        i = self.level_of(b) if i is None else i
        if b.get("tools") and b["kind"] in ("gf", "fixed", "fill"):
            from . import tooltray
            return tooltray.height(self, b)
        if b.get("h"):
            return float(b["h"])
        H = self.level_height(i)
        if b["kind"] == "gf":
            above = (4.4 if b.get("stacking", True) else 0.0) + (3.0 if self.d.get("gfPlateMagnets") else 0.0)
            return float(max(14, int((H - above) // 7) * 7))
        if b["kind"] == "filler":
            return min(20.0, H)
        return H

    def wall(self, b):
        return b.get("wall") or self.d["wall"]

    def floor(self, b):
        return b.get("floor") or self.d["floor"]

    def radius(self, b):
        return 3.75 if b["kind"] == "gf" else (b.get("radius") if b.get("radius") is not None else self.d["radius"])

    def div_t(self, b):
        return b.get("divT") or self.d["divT"]

    @staticmethod
    def gf_units(b):
        return int(round((b["w"] + GFGAP) / GF)), int(round((b["d"] + GFGAP) / GF))

    @staticmethod
    def has_post(b):
        return (b["handle"] == "post" and b["kind"] not in ("filler", "tool", "imported") and not b.get("tools")
                and min(b["w"], b["d"]) >= 40)

    def name_of(self, b):
        return "“%s”" % b["label"] if b.get("label") else "the %s bin" % dims(self.d, b["w"], b["d"])

    # -- fit rules
    def gap(self, a_kind, b_kind):
        c = self.d["clearance"]
        return c + GFGAP / 2 if (a_kind == "gf") != (b_kind == "gf") else c

    def overlaps(self, a, b):
        c = self.gap(a.get("kind"), b.get("kind"))
        return (a["x"] < b["x"] + b["w"] + c - EPS and b["x"] < a["x"] + a["w"] + c - EPS and
                a["y"] < b["y"] + b["d"] + c - EPS and b["y"] < a["y"] + a["d"] + c - EPS)

    def problems(self, r, ignore_id=None, level=None):
        """Why rect r (x, y, w, d, kind, h) can't go on the level. Empty list = it fits."""
        i = self.cur if level is None else level
        lv, c, p, out = self.level(i), self.d["clearance"], self.plate_rect(i), []
        if (r["x"] < p["x"] + c - EPS or r["y"] < p["y"] + c - EPS or
                r["x"] + r["w"] > p["x"] + p["w"] - c + EPS or r["y"] + r["d"] > p["y"] + p["d"] - c + EPS):
            out.append("past the edge of the tray" if lv["mode"] == "tray" else "past the drawer wall")
        for b in lv["bins"]:
            if b["id"] != ignore_id and self.overlaps(r, b):
                out.append(self.name_of(b))
        if lv["mode"] == "stack" and i > 0:
            base = next((b for b in self.level(i - 1)["bins"]
                         if abs(b["x"] - r["x"]) < 1 and abs(b["y"] - r["y"]) < 1
                         and abs(b["w"] - r["w"]) < .6 and abs(b["d"] - r["d"]) < .6), None)
            if base is None:
                out.append("nothing the same size underneath to stack on")
            elif not base["stacking"] and base["kind"] != "gf":
                out.append("%s below has no stacking rim" % self.name_of(base))
        h = r.get("h") or 0
        if r.get("tools"):
            try:
                h = self.bin_height(r, i)
            except Exception:
                h = 0
        if h and h > self.level_height(i) + EPS:
            out.append("too tall for this level")
        return out

    def snap_pos(self, r, ignore_id, tol, step):
        """Snap rect r to bin edges, walls and the grid. tol is in mm."""
        if r.get("kind") == "gf":
            g = self.gf_origin()
            ix = round((r["x"] - g["ox"] - GFGAP / 2) / GF)
            iy = round((r["y"] - g["oy"] - GFGAP / 2) / GF)
            return g["ox"] + ix * GF + GFGAP / 2, g["oy"] + iy * GF + GFGAP / 2
        c, p = self.d["clearance"], self.plate_rect()
        xs = [p["x"] + c, p["x"] + p["w"] - c - r["w"]]
        ys = [p["y"] + c, p["y"] + p["d"] - c - r["d"]]
        for b in self.level()["bins"]:
            if b["id"] == ignore_id:
                continue
            cg = self.gap(r.get("kind"), b["kind"])
            xs += [b["x"] + b["w"] + cg, b["x"] - cg - r["w"], b["x"], b["x"] + b["w"] - r["w"]]
            ys += [b["y"] + b["d"] + cg, b["y"] - cg - r["d"], b["y"], b["y"] + b["d"] - r["d"]]
        if self.cur > 0:
            for b in self.level(self.cur - 1)["bins"]:
                xs += [b["x"], b["x"] + b["w"] - r["w"]]
                ys += [b["y"], b["y"] + b["d"] - r["d"]]

        def pick(v, cands):
            best = min(cands, key=lambda t: abs(t - v)) if cands else None
            if best is not None and abs(best - v) < tol:
                return best
            return round(v / step) * step if step else v
        return pick(r["x"], xs), pick(r["y"], ys)

    def free_rect_at(self, px, py):
        """Largest empty rectangle on the current level that contains (px, py)."""
        c, p = self.d["clearance"], self.plate_rect()
        X0, X1, Y0, Y1 = p["x"] + c, p["x"] + p["w"] - c, p["y"] + c, p["y"] + p["d"] - c
        if not (X0 <= px <= X1 and Y0 <= py <= Y1):
            return None
        obs = []
        for b in self.level()["bins"]:
            g = c + GFGAP / 2 if b["kind"] == "gf" else c
            obs.append((b["x"] - g, b["y"] - g, b["x"] + b["w"] + g, b["y"] + b["d"] + g))
        for o in obs:
            if o[0] < px < o[2] and o[1] < py < o[3]:
                return None
        xs = sorted({v for v in [X0, X1] + [v for o in obs for v in (o[0], o[2])] if X0 - EPS <= v <= X1 + EPS})
        best = None
        for x0 in xs:
            if x0 > px + EPS:
                break
            for x1 in xs:
                if x1 < px - EPS or x1 <= x0 + EPS:
                    continue
                lo, hi, ok = Y0, Y1, True
                for o in obs:
                    if o[2] <= x0 + EPS or o[0] >= x1 - EPS:
                        continue
                    if o[3] <= py + EPS:
                        lo = max(lo, o[3])
                    elif o[1] >= py - EPS:
                        hi = min(hi, o[1])
                    else:
                        ok = False
                        break
                if not ok or hi - lo <= EPS:
                    continue
                a = (x1 - x0) * (hi - lo)
                if best is None or a > best["a"]:
                    best = {"x": x0, "y": lo, "w": x1 - x0, "d": hi - lo, "a": a}
        return best

    def fill_all(self):
        """Fill every leftover gap on the current level. Returns (bins, fillers) added."""
        p, added, fillers = self.plate_rect(), 0, 0
        for _ in range(200):
            best = None
            y = p["y"] + self.d["clearance"] + 2.5
            while y < p["y"] + p["d"]:
                x = p["x"] + self.d["clearance"] + 2.5
                while x < p["x"] + p["w"]:
                    fr = self.free_rect_at(x, y)
                    if fr and min(fr["w"], fr["d"]) >= MINSPACER and (best is None or fr["a"] > best["a"]):
                        best = fr
                    x += 5
                y += 5
            if best is None:
                break
            small = min(best["w"], best["d"]) < MINFILL
            b = new_bin(self.next_id(), best["x"], best["y"], best["w"], best["d"],
                        kind="filler" if small else "fill")
            if small or min(best["w"], best["d"]) < 40:
                b["handle"] = "none"
            if small:
                b.update(scoops=[], labelStyle="none")
            self.level()["bins"].append(b)
            if small:
                fillers += 1
            else:
                added += 1
        return added, fillers

    def fit_count(self, w, d, kind):
        if kind == "gf":
            g = self.gf_origin()
            nx = g["nx"] // max(1, round((w + GFGAP) / GF))
            ny = g["ny"] // max(1, round((d + GFGAP) / GF))
        else:
            c, p = self.d["clearance"], self.plate_rect()
            nx, ny = int((p["w"] - c) // (w + c)), int((p["d"] - c) // (d + c))
        return (nx, ny) if nx > 0 and ny > 0 else None

    def misfits(self):
        """Bins on any level that no longer fit (after a drawer resize, say)."""
        out = []
        for i, lv in enumerate(self.d["levels"]):
            for b in lv["bins"]:
                if self.problems(b, b["id"], level=i):
                    out.append((i, b))
        return out

    def add_level(self):
        n = len(self.d["levels"]) + 1
        lv = new_level(n, "tray")
        below = self.d["levels"][-1]["bins"]
        if below:
            x0 = min(b["x"] for b in below)
            y0 = min(b["y"] for b in below)
            x1 = max(b["x"] + b["w"] for b in below)
            y1 = max(b["y"] + b["d"] for b in below)
            lv["plate"] = {"x": x0, "y": y0, "w": x1 - x0, "d": y1 - y0}
        self.d["levels"].append(lv)
        self.d["cur"] = n - 1
        return lv

    def counts(self):
        bins = self.all_bins()
        return len(bins), len(self.d["levels"])


def sample_doc():
    """The layout shown on first start: a mix of flat and Gridfinity bins."""
    doc = Doc()
    doc.d["name"] = "Workbench drawer"
    c, add = 0.5, doc.level(0)["bins"].append
    nid = iter(range(1, 100))
    add(new_bin(next(nid), c, c, 120, 80, subX=2, subY=2, label="M3 screws",
                labels=["M3×6", "M3×10", "M3×16", "M3 nuts"]))
    add(new_bin(next(nid), c + 120 + c, c, 60, 80, label="Washers"))
    add(new_bin(next(nid), c + 180 + 2 * c, c, 60, 80, label="Inserts", cornerMag=True))
    add(new_bin(next(nid), c, 80 + 2 * c, 90, 120, kind="removable", subY=4, label="Resistors", scoops=[]))
    add(new_bin(next(nid), 90 + 2 * c, 80 + 2 * c, 90, 60, label="Zip ties"))
    add(new_bin(next(nid), 90 + 2 * c, 140 + 3 * c, 90, 60, label="Heat shrink", lid=True))
    add(new_bin(next(nid), c, 201.5 + c, 180.5, 90, subX=3, label="Bits", scoops=["front", "back"]))
    g = doc.gf_origin(0)
    gx = lambda i: g["ox"] + i * GF + GFGAP / 2
    gy = lambda j: g["oy"] + j * GF + GFGAP / 2
    add(new_bin(next(nid), gx(5), gy(2), 2 * GF - GFGAP, 2 * GF - GFGAP, kind="gf", label="Drill bits", handle="none"))
    add(new_bin(next(nid), gx(5), gy(4), GF - GFGAP, GF - GFGAP, kind="gf", label="Fuses", handle="none"))
    add(new_bin(next(nid), gx(6), gy(4), GF - GFGAP, GF - GFGAP, kind="gf", label="LEDs", handle="none"))
    return doc
