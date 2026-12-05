"""Default settings and fixed constants for the Bin Generator.

All lengths in this package are millimetres. The Fusion layer converts to
centimetres (Fusion's internal unit) at the last moment.
"""

import copy

VERSION = "1.2.0"

# --- Gridfinity standard (Zack Freedman spec, as used by most generators) ---
GF_PITCH = 42.0          # grid pitch
GF_GAP = 0.5             # bin outer = units * 42 - 0.5
GF_HEIGHT_UNIT = 7.0     # "u"
GF_BIN_RADIUS = 3.75     # outer corner radius of a bin
# Foot profile, bottom to top: 45deg chamfer, vertical, 45deg chamfer
GF_FOOT = (0.8, 1.8, 2.15)
GF_BASE_H = sum(GF_FOOT)          # 4.75
# Stacking lip, top to bottom: chamfer, vertical, chamfer
GF_LIP = (1.9, 1.8, 0.7)
GF_LIP_H = sum(GF_LIP)            # 4.4
GF_LIP_TOP_FLAT = 0.0             # standard sharp top edge (a flat here would hold the bin above too high)
# Baseplate cell profile, top to bottom: chamfer, vertical, chamfer
GF_PLATE = (2.15, 1.8, 0.7)
GF_PLATE_H = sum(GF_PLATE)        # 4.65
GF_MAGNET_OFFSET = 13.0           # magnet centre offset from unit centre (26 mm spacing)
GF_SEAT_OFFSET = 0.0             # a seated bin bottoms out at the plate cell floor (approx.)

DIVIDER_SYSTEMS = ("fixed", "removable")
SIZING_MODES = ("fit", "fixed", "gridfinity")
HANDLE_STYLES = ("post", "none", "bridge", "grip_hole", "pinch_rail")
SCOOP_CHOICES = ("none", "front", "front_back", "left_right", "all")
LABEL_STYLES = ("none", "tab_text", "tab_recess", "tab_plain")
SUB_MAGNET_STYLES = ("embedded", "bottom")

DEFAULTS = {
    "name": "My drawer",
    "drawer": {"width": 300.0, "depth": 400.0, "height": 60.0},
    "sizing": "fit",              # fit | fixed | gridfinity
    "bins_x": 4,                  # 0 = as many as fit (fixed / gridfinity modes)
    "bins_y": 5,
    "fixed_w": 60.0,
    "fixed_d": 60.0,
    "clearance": 0.5,             # gap between neighbouring bins and drawer walls
    "top_clearance": 1.0,         # gap under the drawer above
    "stack_levels": 1,
    "height_override": 0.0,       # 0 = compute from drawer height

    "fill_leftovers": True,
    "min_fill_bin": 20.0,         # leftover narrower than this becomes a spacer
    "min_spacer": 4.0,            # leftover narrower than this is left empty
    "spacer_height": 20.0,

    "gf_baseplate": True,
    "gf_baseplate_magnets": False,
    "gf_center": True,
    "gf_stacking_lip": True,
    "bed_x": 256.0,
    "bed_y": 256.0,

    "divider_system": "fixed",    # fixed | removable
    "wall": 1.2,
    "floor": 1.2,
    "corner_radius": 4.0,         # flat-bottom bins (Gridfinity uses 3.75)
    "inner_divider": 1.2,         # fixed divider wall thickness

    "stacking": True,             # flat mode: stacking foot under each bin + rim on top
    "foot_height": 2.5,           # height of the stacking lip above the ledge
    "stack_clearance": 0.25,
    "lid_thickness": 1.6,
    "rim_width": 3.2,             # thickened top rim (wall grows to this)
    "lip_wall": 1.2,              # thickness of the stacking lip around the ledge

    # centre post: the pick-up handle and the stacking key. Every bin and lid
    # uses the same post, so any bin seats on any bin or lid of the same footprint.
    "post": {
        "body_d": 16.0,           # post diameter inside the bin
        "spigot_d": 12.0,         # top section that sticks up, at its base
        "tip_d": 9.0,             # ... at its tip
        "grip": 8.0,              # how far it stands above a lid for your fingers
        "clearance": 0.3,         # radial clearance in the recess / lid hole
    },

    "handle": "post",             # post | none | bridge | grip_hole | pinch_rail
    "handle_axis": "x",           # x = runs left-right across the bin
    "handle_width": 8.0,
    "handle_thickness": 3.0,

    "corner_magnets": False,
    "magnet_d": 6.0,
    "magnet_h": 2.0,
    "magnet_clearance": 0.5,      # pocket = magnet + clearance (6 mm -> 6.5 mm, Gridfinity std)
    "sub_magnet_style": "embedded",

    "scoop_radius": 8.0,
    "label_style": "tab_text",
    "label_tab_depth": 12.0,
    "text_height": 5.0,
    "text_depth": 0.6,
    "font": "Arial",

    "removable": {
        "axis": "x",             # dividers run left-right (x) and are placed front-to-back
        "pitch": 10.0,           # distance between slot positions
        "thickness": 1.6,        # divider plate thickness
        "clearance": 0.2,        # per side, divider to slot
        "detent": 0.35,          # click interference beyond the clearance
        "groove_depth": 0.8,     # floor groove the divider edge sits in
        "rib": 1.2,              # rib thickness / protrusion
    },

    "outputs": {
        "lids": True,
        "dividers": True,
        "spacers": True,
        "baseplate": True,
        "coupon": False,
        "drawer_outline": True,
        "export_stl": False,
        "export_csv": True,
        "export_folder": "",
    },

    # applied to every bin unless overridden in "bins"
    "defaults": {
        "build": True,
        "sub_x": 1,
        "sub_y": 1,
        "lid": False,
        "scoops": "front",
        "sub_magnets": False,
        "label": "",
        "labels": [],             # one per sub-bin, front-left first, row by row
    },
    "bins": {},
}

BIN_FIELDS = ("build", "sub_x", "sub_y", "lid", "scoops", "sub_magnets", "label", "labels")


def deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k != "bins":
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def normalized(cfg):
    """Return a full config: defaults filled in, obvious bad values clamped."""
    c = deep_merge(DEFAULTS, cfg or {})
    if c["sizing"] not in SIZING_MODES:
        c["sizing"] = "fit"
    if c["divider_system"] not in DIVIDER_SYSTEMS:
        c["divider_system"] = "fixed"
    if c["handle"] not in HANDLE_STYLES:
        c["handle"] = "none"
    if c["label_style"] not in LABEL_STYLES:
        c["label_style"] = "none"
    if c["sub_magnet_style"] not in SUB_MAGNET_STYLES:
        c["sub_magnet_style"] = "embedded"
    c["bins_x"] = max(0, int(c["bins_x"]))
    c["bins_y"] = max(0, int(c["bins_y"]))
    c["stack_levels"] = max(1, int(c["stack_levels"]))
    c["wall"] = max(0.6, float(c["wall"]))
    c["floor"] = max(0.6, float(c["floor"]))
    return c


def bin_settings(cfg, bin_id):
    s = dict(cfg["defaults"])
    s.update(cfg["bins"].get(bin_id, {}))
    s["sub_x"] = max(1, int(s.get("sub_x", 1)))
    s["sub_y"] = max(1, int(s.get("sub_y", 1)))
    if s.get("scoops") not in SCOOP_CHOICES:
        s["scoops"] = "none"
    labels = list(s.get("labels") or [])
    n = s["sub_x"] * s["sub_y"]
    s["labels"] = [str(t) for t in (labels + [""] * n)[:n]]
    return s
