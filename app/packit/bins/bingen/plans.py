"""Geometry plans: each printable part as a short list of primitive operations.

Pure Python. The Fusion builder (fusion_builder.py) turns each op into a
sketch + extrude; the offline test renderer (dev/preview.py) turns the same
ops into meshes, so the geometry logic is checked without Fusion.

Part-local coordinates: origin at the part's front-left-bottom corner,
X = width, Y = depth, Z = up. All millimetres.

Op types
  prism : {"t":"prism","op":new|join|cut,"rects":[(x0,y0,x1,y1,r)],"z":z,"h":h,"grow":g}
          Rounded rectangles sketched at height z and extruded by h (h may be
          negative). Each side moves outward by g over the extrusion (taper);
          g = |h| is a 45 degree chamfer.
  cyl   : {"t":"cyl","op":..,"circles":[(cx,cy,r)],"z":z,"h":h,"grow":g}  (cone if g != 0)
  side  : {"t":"side","op":..,"axis":"x"|"y","c":c,"len":L,"segs":[...]}
          A profile in the vertical plane perpendicular to `axis`, centred at
          coordinate c on that axis and extruded symmetrically by L. Segment
          points are (u, z) where u is the other horizontal coordinate
          (y when axis is "x", x when axis is "y").
          ("L", p0, p1) line, ("A", p0, pmid, p1) three-point arc.
  text  : {"t":"text","op":"cut","text":s,"box":(x0,y0,x1,y1),"z":z,"h":h,"size":mm,"font":f}
"""

import math

from . import config as C
from .layout import flat_lid_height, gf_lid_wall_height, col_name, stack_numbers

S45 = math.sqrt(0.5)
# a Gridfinity base resting in a stacking lip sits this far below the wall top
# (foot chamfer meets lip chamfer: 4.75 - 4.4)
GF_SEAT_DROP = C.GF_BASE_H - C.GF_LIP_H


def rr(x0, y0, x1, y1, r):
    r = max(0.0, min(r, (x1 - x0) / 2 - 0.01, (y1 - y0) / 2 - 0.01))
    return (x0, y0, x1, y1, r)


def inset(rect, d):
    x0, y0, x1, y1, r = rect
    return rr(x0 + d, y0 + d, x1 - d, y1 - d, max(r - d, 0.0))


def prism(op, rects, z, h, grow=0.0):
    return {"t": "prism", "op": op, "rects": list(rects), "z": z, "h": h, "grow": grow}


def cyl(op, circles, z, h, grow=0.0):
    """Cylinders (or cones when grow != 0: radius changes by grow over |h|)."""
    return {"t": "cyl", "op": op, "circles": list(circles), "z": z, "h": h, "grow": grow}


def side(op, axis, c, length, segs):
    return {"t": "side", "op": op, "axis": axis, "c": c, "len": length, "segs": segs}


def cut_down(rects, z_top, depth, grow=0.0, e=0.03):
    """Cut downward from z_top by depth, opening growing by `grow` per side.
    The tool starts slightly above z_top (same taper continued) so stacked
    cuts overlap instead of meeting on a shared plane."""
    k = grow / depth if depth else 0.0
    rects = [grown(r, -k * e) for r in rects]
    return prism("cut", rects, z_top + e, -(depth + e), grow + k * e)


def poly(points):
    segs = []
    for i, p in enumerate(points):
        segs.append(("L", p, points[(i + 1) % len(points)]))
    return segs


# --------------------------------------------------------------------------
# Spec: everything a single bin needs, resolved from config + bin settings
# --------------------------------------------------------------------------

def bin_spec(cfg, item, settings, H, is_lid=False):
    gf = cfg["sizing"] == "gridfinity"
    rem = cfg["divider_system"] == "removable" and not is_lid
    scoops = {
        "none": set(), "front": {"front"}, "front_back": {"front", "back"},
        "left_right": {"left", "right"}, "all": {"front", "back", "left", "right"},
    }[settings.get("scoops", "none")]
    sub_x, sub_y = settings["sub_x"], settings["sub_y"]
    labels = list(settings.get("labels") or [])
    handle, h_axis = cfg["handle"], cfg["handle_axis"]
    notes = []
    if rem:
        axis = cfg["removable"]["axis"]
        # dividers span the bin along `axis`; their count comes from the other direction
        if axis == "x":
            if sub_x > 1:
                notes.append("Removable mode splits front-to-back only; Sub X set to 1.")
                labels = [labels[j * sub_x] if j * sub_x < len(labels) else "" for j in range(sub_y)]
            sub_x = 1
            if scoops & {"left", "right"}:
                notes.append("Left/right scoops would block the divider slots and were dropped.")
            scoops -= {"left", "right"}
        else:
            if sub_y > 1:
                notes.append("Removable mode splits left-to-right only; Sub Y set to 1.")
                labels = labels[:sub_x]
            sub_y = 1
            if scoops & {"front", "back"}:
                notes.append("Front/back scoops would block the divider slots and were dropped.")
            scoops -= {"front", "back"}
        if handle not in ("none", "post"):
            h_axis = axis
    n = sub_x * sub_y
    labels = [str(t).strip() for t in (labels + [""] * n)[:n]]
    sn = stack_numbers(cfg)
    rim = (not gf) and (cfg["stacking"] or bool(settings.get("lid")) or is_lid)
    return {
        "id": item["id"], "sx": item["sx"], "sy": item["sy"], "H": H,
        "gf": gf, "units": item.get("units"), "lip": gf and cfg["gf_stacking_lip"],
        "wall": cfg["wall"], "floor": cfg["floor"],
        "R": C.GF_BIN_RADIUS if gf else cfg["corner_radius"],
        "foot": (not gf) and (cfg["stacking"] or is_lid),
        "rim": rim,
        "lip_h": cfg["foot_height"], "foot_h": cfg["foot_height"] + 0.3,
        "lip_wall": cfg["lip_wall"], "rim_w": cfg["rim_width"],
        "stack_clr": cfg["stack_clearance"],
        "removable": rem, "rem": dict(cfg["removable"]),
        "sub_x": 1 if is_lid else sub_x, "sub_y": 1 if is_lid else sub_y,
        "inner_div": cfg["inner_divider"],
        "handle": ("post" if handle == "post" else "none") if is_lid else handle,
        "handle_axis": h_axis,
        "handle_w": cfg["handle_width"], "handle_t": cfg["handle_thickness"],
        "post": dict(cfg["post"]), "stack": sn,
        "corner_magnets": cfg["corner_magnets"] and not is_lid,
        "pocket_d": cfg["magnet_d"] + cfg["magnet_clearance"],
        "pocket_h": cfg["magnet_h"] + 0.4,
        "sub_magnets": bool(settings.get("sub_magnets")) and not is_lid,
        "sub_magnet_style": "embedded" if gf else cfg["sub_magnet_style"],
        "scoops": set() if is_lid else scoops, "scoop_r": cfg["scoop_radius"],
        "label_style": "none" if is_lid else cfg["label_style"],
        "label": settings.get("label", "").strip(),
        "labels": labels,
        "tab_d": cfg["label_tab_depth"], "text_h": cfg["text_height"],
        "text_depth": cfg["text_depth"], "font": cfg["font"],
        "lid_t": cfg["lid_thickness"], "is_lid": is_lid,
        "notes": notes,
    }


def spec_key(spec):
    """Identical specs build identical bodies; used to reuse components."""
    skip = {"id", "notes", "stack"}
    if spec["label_style"] != "tab_text":
        skip.update({"label", "labels"})
    items = []
    for k in sorted(spec):
        if k in skip:
            continue
        v = spec[k]
        if isinstance(v, set):
            v = sorted(v)
        if isinstance(v, float):
            v = round(v, 3)
        if isinstance(v, dict):
            v = sorted((a, round(b, 3) if isinstance(b, float) else b) for a, b in v.items())
        if isinstance(v, list):
            v = tuple(v)
        items.append((k, v))
    return repr(items)


# --------------------------------------------------------------------------
# Bin
# --------------------------------------------------------------------------

def bin_plan(s):
    """Return (ops, meta) for one bin (or lid) spec."""
    ops, meta = _bin_plan(s)
    return [o for o in ops if o.get("rects", 1) and o.get("circles", 1)], meta


def _arc_steps(u_bot, u_top, z_bot, steps=3):
    """Wall-to-rim transition: a curve leaving the wall vertically and
    turning to 45 degrees, then a straight 45 degree run up to the rim.
    Returned as straight (u0, z0, u1, z1) pieces, bottom first; u is the
    inset from the outer face."""
    d = u_top - u_bot
    r = (d / 2) / (1 - S45)                 # arc covers half the width
    pts = [(u_bot, z_bot)]
    for k in range(1, steps + 1):
        th = math.radians(45.0 * k / steps)
        pts.append((u_bot + r * (1 - math.cos(th)), z_bot + r * math.sin(th)))
    ua, za = pts[-1]
    pts.append((u_top, za + (u_top - ua)))  # 45 degree straight part
    return [(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) for i in range(len(pts) - 1)]


def transition_height(w, rim_w):
    d = rim_w - w
    if d <= 0.01:
        return 0.0
    r = (d / 2) / (1 - S45)
    return r * S45 + d / 2


def post_geometry(s, seat_z):
    """Centre post dimensions relative to this bin's seat plane (where the
    next part's bottom rests)."""
    p, sn = s["post"], s["stack"]
    S = sn["S"]
    shoulder = seat_z - 0.5
    top = seat_z + S
    rs, rt = p["spigot_d"] / 2, p["tip_d"] / 2
    # spigot radius as a function of height
    def r_at(z):
        f = (z - shoulder) / (top - shoulder)
        return rs + (rt - rs) * f
    return {"shoulder": shoulder, "top": top, "rs": rs, "rt": rt, "rb": p["body_d"] / 2,
            "r_at": r_at, "clr": p["clearance"], "S": S, "cavity": sn["cavity"]}


def _bin_plan(s):
    ops = []
    sx, sy, H, w, R = s["sx"], s["sy"], s["H"], s["wall"], s["R"]
    outer = rr(0, 0, sx, sy, R)
    meta = {"notes": list(s["notes"])}
    rem = s["rem"]
    sn = s["stack"]
    cx, cy = sx / 2, sy / 2

    # ---------------------------------------------------------------- base
    if s["gf"]:
        ux, uy = s["units"]
        f0, f1, f2 = C.GF_FOOT
        centers = []
        for i in range(ux):
            for j in range(uy):
                centers.append((C.GF_PITCH / 2 - C.GF_GAP / 2 + i * C.GF_PITCH,
                                C.GF_PITCH / 2 - C.GF_GAP / 2 + j * C.GF_PITCH))
        top = C.GF_PITCH - C.GF_GAP                       # 41.5
        bot = top - 2 * (f0 + f2)                         # 35.6
        rb = C.GF_BIN_RADIUS - f0 - f2                    # 0.8
        mid = bot + 2 * f0
        ops.append(prism("new", [rr(x - bot / 2, y - bot / 2, x + bot / 2, y + bot / 2, rb) for x, y in centers], 0, f0, f0))
        ops.append(prism("join", [rr(x - mid / 2, y - mid / 2, x + mid / 2, y + mid / 2, rb + f0) for x, y in centers], f0, f1, 0))
        ops.append(prism("join", [rr(x - mid / 2, y - mid / 2, x + mid / 2, y + mid / 2, rb + f0) for x, y in centers], f0 + f1, f2, f2))
        body_bottom = C.GF_BASE_H
        ops.append(prism("join", [outer], body_bottom, H + (C.GF_LIP_H if s["lip"] else 0) - body_bottom))
        if s["corner_magnets"]:
            o = C.GF_MAGNET_OFFSET
            ops.append(cyl("cut", [(x + dx, y + dy, s["pocket_d"] / 2) for x, y in centers
                                   for dx in (-o, o) for dy in (-o, o)], -0.1, s["pocket_h"] + 0.1))
        seat_z = H - GF_SEAT_DROP if s["lip"] else H
    else:
        if s["foot"]:
            fi = s["lip_wall"] + s["stack_clr"]          # foot sits inside the lip of the part below
            ch = 0.6                                     # lead-in chamfer on the foot's bottom edge
            ops.append(prism("new", [inset(outer, fi + ch)], 0, ch, ch))
            ops.append(prism("join", [inset(outer, fi)], ch, s["foot_h"] - ch))
            body_bottom = s["foot_h"]
            ops.append(prism("join", [outer], body_bottom, H - body_bottom))
        else:
            body_bottom = 0.0
            ops.append(prism("new", [outer], 0, H))
        if s["corner_magnets"]:
            a = (s["lip_wall"] + s["stack_clr"] if s["foot"] else 0) + s["pocket_d"] / 2 + 1.5 + max(0, R - 4) * 0.3
            ops.append(cyl("cut", [(x, y, s["pocket_d"] / 2) for x in (a, sx - a) for y in (a, sy - a)],
                           -0.1, s["pocket_h"] + 0.1))
        seat_z = H - s["lip_h"] if s["rim"] else H
    meta["seat_z"] = seat_z

    # ---------------------------------------------------------------- floor
    ft = body_bottom + (s["lid_t"] if s["is_lid"] else s["floor"])
    groove = rem["groove_depth"] if s["removable"] else 0.0
    if s["removable"]:
        ft = max(ft, body_bottom + groove + 1.0)
    if s["corner_magnets"] and not s["gf"]:
        ft = max(ft, s["pocket_h"] + 0.8)
    if s["sub_magnets"]:
        if s["sub_magnet_style"] == "embedded":
            ft = max(ft, body_bottom + 0.6 + s["pocket_h"] + groove + 0.6)
        else:
            ft = max(ft, s["pocket_h"] + groove + 0.6)
    meta["floor_top"] = ft

    # ---------------------------------------------------------------- post check
    want_post = s["handle"] == "post"
    stackable = s["lip"] or s["rim"]
    if want_post:
        pg = post_geometry(s, seat_z)
        ix_min = min(sx, sy) - 2 * w
        cav_top = pg["cavity"] if stackable else 0.0
        if pg["shoulder"] - max(ft, cav_top + 1.0) < 2.0 and not s["is_lid"]:
            meta["notes"].append("Bin too short for the centre post (and the post recess); left off.")
            want_post = False
        elif ix_min < 2 * pg["rb"] + 4:
            meta["notes"].append("Bin too narrow for the centre post; left off.")
            want_post = False
    meta["post"] = want_post

    # ---------------------------------------------------------------- top
    if s["lip"]:                                    # Gridfinity stacking lip
        # standard profile from the top: 1.9 @45, 1.8 vertical, 0.7 @45, with
        # the knife edge at the very top replaced by a 0.4 mm flat
        f, c1, v, c2 = C.GF_LIP_TOP_FLAT, C.GF_LIP[0], C.GF_LIP[1], C.GF_LIP[2]
        lip_inset = c1 + c2                                          # 2.6
        ct = H - max(lip_inset - w, 0.0)
        if s["is_lid"]:
            ct = max(ct, ft)
        zt = H + C.GF_LIP_H
        if f > 0:
            ops.append(prism("cut", [inset(outer, f)], zt + 0.05, -(f + 0.05)))
        ops.append(cut_down([inset(outer, f)], zt - f, c1 - f, c1 - f, e=0.3))
        ops.append(cut_down([inset(outer, c1)], zt - c1, v))
        ops.append(cut_down([inset(outer, c1)], zt - c1 - v, c2, c2))
        if H - ct > 0.01:
            ops.append(cut_down([inset(outer, lip_inset)], H, H - ct, H - ct))   # 45 deg support under lip
        open_in = lip_inset
        cav_top_z = ct
    elif s["rim"]:                                  # thick rim + ledge + stacking lip
        tl, h_l = s["lip_wall"], s["lip_h"]
        z_ledge = H - h_l
        ch = min(0.5, tl / 2)
        ops.append(prism("cut", [inset(outer, tl - ch)], H, -ch, -ch))      # lead-in chamfer
        ops.append(cut_down([inset(outer, tl)], H - ch, h_l - ch))
        if s["is_lid"]:
            ct = z_ledge
            open_in = tl
            cav_top_z = None
        else:
            rw = max(s["rim_w"], tl + 1.0, w + 0.4)
            band = 1.2
            z_t1 = z_ledge - band
            steps = _arc_steps(w, rw, 0.0)
            th = steps[-1][3]
            z_t0 = z_t1 - th
            ops.append(cut_down([inset(outer, rw)], z_ledge, band))
            for (u0, z0, u1, z1) in reversed(steps):
                # cut from the top of this piece down; opening grows outward going down
                ops.append(cut_down([inset(outer, u1)], z_t0 + z1, z1 - z0, u1 - u0))
            ct = z_ledge - 0.4
            open_in = rw
            cav_top_z = z_t0
            meta["rim"] = {"z_ledge": z_ledge, "z_t0": z_t0, "z_t1": z_t1, "rim_w": rw}
            if z_t0 - ft < 3:
                meta["notes"].append("Bin is very shallow for the thick rim.")
    else:
        ct = H
        open_in = w
        cav_top_z = H
    meta["content_top"] = ct
    meta["wall_top"] = H
    meta["open_inset"] = open_in

    # ---------------------------------------------------------------- lid
    if s["is_lid"]:
        if want_post:
            r = pg["rs"] + pg["clr"]
            ops.append(cyl("cut", [(cx, cy, r)], -0.1, H + C.GF_LIP_H + 1.0))
        return ops, meta

    depth = ct - ft
    if depth < 2:
        meta["notes"].append("Bin is too shallow for compartments.")
        return ops, meta

    # ---------------------------------------------------------------- cavity
    ix0, iy0, ix1, iy1 = w, w, sx - w, sy - w
    rin = max(R - w, 0.5)
    ops.append(prism("cut", [rr(ix0, iy0, ix1, iy1, rin)], cav_top_z + 0.02, -(cav_top_z - ft) - 0.02))
    custom = s.get("walls_c") is not None and not s["removable"]
    scoop_sides = None
    if s["removable"]:
        comps = [(ix0, iy0, ix1, iy1)]   # one open cavity; dividers make the sub-bins
    elif custom:
        # walls placed by hand: each with its own thickness, height and notch
        comps = [tuple(c[:4]) for c in s["cells_c"]]
        scoop_sides = [set(c[4]) for c in s["cells_c"]]
        joins = []
        for wc in s["walls_c"]:
            top = ct if not wc["h"] else min(ct, ft + max(2.0, wc["h"]))
            if top >= ct - 0.01:
                joins.append(rr(*wc["rect"][:4], 0))
            else:
                ops.append(prism("join", [rr(*wc["rect"][:4], 0)], ft - 0.1, top - ft + 0.1))
            if wc.get("cut"):
                cut = wc["cut"]
                d_max = top - ft - 1.0
                cd = min(float(cut["d"]), d_max)
                if cd > 0.5 and cut["w"] > 1:
                    segs = _notch_segs(float(cut["at"]), top, float(cut["w"]), cd)
                    if wc["o"] == "v":
                        ops.append(side("cut", "x", wc["pos"], wc["t"] + 1.0, segs))
                    else:
                        ops.append(side("cut", "y", wc["pos"], wc["t"] + 1.0, segs))
        if joins:
            ops.append(prism("join", joins, ft - 0.1, ct - ft + 0.1))
        meta["notches_after"] = True
    else:
        comps = _grid_cells(ix0, iy0, ix1, iy1, s["sub_x"], s["sub_y"], s["inner_div"])
        walls = _divider_walls(ix0, iy0, ix1, iy1, s["sub_x"], s["sub_y"], s["inner_div"])
        if walls:
            ops.append(prism("join", walls, ft - 0.1, ct - ft + 0.1))
    if custom:
        nominal = [tuple(r) for r in s["regions_c"]]
        meta["compartments"] = len(nominal)
    else:
        meta["compartments"] = s["sub_x"] * s["sub_y"]
        nominal = _grid_cells(ix0, iy0, ix1, iy1, s["sub_x"], s["sub_y"], s["inner_div"])

    # ---------------------------------------------------------------- scoops
    for k, (a, b, c, d) in enumerate(comps):
        for side_name in sorted(s["scoops"]):
            if scoop_sides is not None and side_name not in scoop_sides[k]:
                continue
            span = (d - b) if side_name in ("front", "back") else (c - a)
            r = min(s["scoop_r"], depth * 0.75, span * 0.45)
            if r < 2:
                continue
            ops.append(_scoop(side_name, a, b, c, d, ft, r))

    # ---------------------------------------------------------------- handle
    handle = s["handle"]
    if handle == "post":
        handle = "post" if want_post else "none"
    elif handle != "none" and depth < 8:
        meta["notes"].append("Bin too shallow for a handle.")
        handle = "none"
    if handle == "grip_hole" and depth < 20:
        meta["notes"].append("Too shallow for a finger hole; used a pinch rail instead.")
        handle = "pinch_rail"
    ax = s["handle_axis"]
    post_r = pg["rb"] if handle == "post" else 0.0

    # ---------------------------------------------------------------- labels
    tabs = _label_tabs(s, meta, nominal if custom else comps, nominal, ix0, iy0, ix1, iy1, ct, ft,
                       (cx, cy, post_r + 0.5) if handle == "post" else None, open_in - w)
    has_tab = bool(tabs)
    if handle in ("bridge", "grip_hole", "pinch_rail") and ax == "x" and has_tab:
        half = (s["handle_w"] if handle == "bridge" else 6.0) / 2
        if sy / 2 - half < iy0 + meta.get("tab_d", 0) + 5.0:
            meta["notes"].append("Bin too shallow front-to-back for both a label tab and a centre handle; handle left off.")
            handle = "none"
    if handle in ("bridge", "pinch_rail", "grip_hole"):
        half = {"bridge": s["handle_w"] / 2, "pinch_rail": 3.0, "grip_hole": 1.2}[handle] + 1.0
        mid = sy / 2 if ax == "x" else sx / 2
        spans = [(b, d) for a, b, c, d in comps] if ax == "x" else [(a, c) for a, b, c, d in comps]
        covered = any(lo >= mid - half and hi <= mid + half for lo, hi in spans)
        split_small = handle != "bridge" and any(lo < mid < hi and min(mid - lo, hi - mid) < 6 for lo, hi in spans)
        if covered or split_small:
            meta["notes"].append("Sub-bins too small around the centre for this handle; handle left off.")
            handle = "none"
    meta["handle"] = handle
    ops += tabs

    if handle == "post":
        meta["handle_mid"] = cy if (not s["removable"] or rem["axis"] == "x") else cx
        meta["handle_half"] = pg["rb"]
        ops.append(cyl("join", [(cx, cy, pg["rb"])], ft - 0.1, pg["shoulder"] - ft + 0.1))
        tip_ch = 0.8
        r_top = pg["r_at"](pg["top"] - tip_ch)
        # parts overlap a little so each join really fuses with the one below
        ops.append(cyl("join", [(cx, cy, pg["rs"])], pg["shoulder"] - 0.3, pg["top"] - tip_ch - pg["shoulder"] + 0.3,
                       grow=r_top - pg["rs"]))
        ops.append(cyl("join", [(cx, cy, r_top + 0.1)], pg["top"] - tip_ch - 0.1, tip_ch + 0.1, grow=-tip_ch - 0.1))
        meta["post_top"] = pg["top"]
        _post_grip(ops, s.get("post_grip", "smooth"), cx, cy, pg, tip_ch)
    elif handle != "none":
        if ax == "x":
            mid, lo, hi, length = sy / 2, ix0 - 0.2, ix1 + 0.2, ix1 - ix0
        else:
            mid, lo, hi, length = sx / 2, iy0 - 0.2, iy1 + 0.2, iy1 - iy0
        meta["handle_mid"] = mid
        meta["handle_half"] = (s["handle_w"] / 2) if handle == "bridge" else 3.0
        if handle == "bridge":
            bw, bt = s["handle_w"], s["handle_t"]
            if ax == "x":
                ops.append(prism("join", [rr(lo, mid - bw / 2, hi, mid + bw / 2, 0)], ct - bt, bt))
            else:
                ops.append(prism("join", [rr(mid - bw / 2, lo, mid + bw / 2, hi, 0)], ct - bt, bt))
        else:
            gt = 2.4
            if ax == "x":
                ops.append(prism("join", [rr(lo, mid - gt / 2, hi, mid + gt / 2, 0)], ft - 0.1, ct - ft + 0.1))
            else:
                ops.append(prism("join", [rr(mid - gt / 2, lo, mid + gt / 2, hi, 0)], ft - 0.1, ct - ft + 0.1))
            other = "y" if ax == "x" else "x"
            if handle == "grip_hole":
                hw = min(30.0, length * 0.5)
                hh = 12.0
                zc = ct - 2.5 - hh / 2
                c_u = (sx / 2) if ax == "x" else (sy / 2)
                ops.append(side("cut", other, mid, gt + 2, _slot_segs(c_u, zc, hw, hh)))
            else:
                ops.append(side("join", ax, (sx / 2) if ax == "x" else (sy / 2), length + 0.4, poly([
                    (mid - gt / 2, ct - 3.0), (mid + gt / 2, ct - 3.0),
                    (mid + 3.0, ct - 0.5), (mid + 3.0, ct), (mid - 3.0, ct),
                    (mid - 3.0, ct - 0.5)])))

    # ---------------------------------------------------------------- recess for the post below
    if want_post and stackable:
        # the post of the bin underneath reaches up into this bin's base
        c = pg["clr"]
        r0 = pg["r_at"](seat_z) + c          # spigot radius where it enters (our z = 0)
        r1 = pg["rt"] + c
        z1 = pg["cavity"]
        ops.append(cyl("cut", [(cx, cy, r0 + 0.8)], -0.1, 0.9, grow=-0.8))   # lead-in chamfer
        ops.append(cyl("cut", [(cx, cy, r0)], 0.7, z1 - 0.7, grow=r1 - r0))
        meta["recess"] = {"r0": r0, "r1": r1, "depth": z1}

    # ---------------------------------------------------------------- removable dividers
    if s["removable"]:
        _removable(ops, meta, s, ix0, iy0, ix1, iy1, ft, ct, has_tab, open_in)

    # ---------------------------------------------------------------- magnets under each sub-bin
    if s["sub_magnets"]:
        pr = s["pocket_d"] / 2

        def clear_of_post(x, y):
            return handle != "post" or math.hypot(x - cx, y - cy) > pg["rb"] + pr + 1.0
        centres = [((a + c) / 2, (b + d) / 2) for a, b, c, d in nominal
                   if min(c - a, d - b) > pr * 2 + 1]
        centres = [p for p in centres if clear_of_post(*p)]
        if len(centres) < len(nominal):
            meta["notes"].append("Some sub-bins are too small or sit on the centre post; no magnet there.")
        if s["sub_magnet_style"] == "embedded":
            top = ft - groove - 0.6
            meta["pause_z"] = round(top, 2)
            ops.append(cyl("cut", [(x, y, pr) for x, y in centres], top - s["pocket_h"], s["pocket_h"]))
        else:
            ops.append(cyl("cut", [(x, y, pr) for x, y in centres], -0.1, s["pocket_h"] + 0.1))
    return ops, meta


def _divider_walls(x0, y0, x1, y1, nx, ny, t):
    cw = (x1 - x0 - (nx - 1) * t) / nx
    ch = (y1 - y0 - (ny - 1) * t) / ny
    walls = []
    for i in range(1, nx):
        a = x0 + i * cw + (i - 1) * t
        walls.append(rr(a, y0 - 0.2, a + t, y1 + 0.2, 0))
    for j in range(1, ny):
        b = y0 + j * ch + (j - 1) * t
        walls.append(rr(x0 - 0.2, b, x1 + 0.2, b + t, 0))
    return walls


def _text_op(s, text, box, z):
    """Engraved label text fitted into box."""
    x0, y0, x1, y1 = box
    text = text.strip()
    size = min(s["text_h"], y1 - y0)
    est = 0.62 * size * max(len(text), 1)
    if est > x1 - x0:
        size = max(2.0, (x1 - x0) / (0.62 * len(text)))
    return {"t": "text", "op": "cut", "text": text, "box": box,
            "z": z + 0.1, "h": -s["text_depth"] - 0.1, "size": round(size, 2), "font": s["font"]}


def _avoid(box, post):
    """Shrink a text box so it does not run into the centre post."""
    if not post:
        return box
    x0, y0, x1, y1 = box
    px, py, pr = post
    if y1 < py - pr or y0 > py + pr or x1 < px - pr or x0 > px + pr:
        return box
    left, right = (px - pr) - x0, x1 - (px + pr)
    if max(left, right) < 6:
        return None
    return (x0, y0, px - pr, y1) if left >= right else (px + pr, y0, x1, y1)


def _label_tabs(s, meta, comps, nominal, ix0, iy0, ix1, iy1, ct, ft, post, rim_over=0.0):
    """45 degree label tabs. One tab across the front, or one per sub-bin
    (on the sub-bin's own front wall) when sub-bin labels are given."""
    style = s["label_style"]
    meta["tab_d"] = 0.0
    if style == "none":
        return []
    depth = ct - ft
    per_cell = (not s["removable"]) and any(s["labels"]) and style == "tab_text"
    rows = comps if per_cell else [(ix0, iy0, ix1, iy1)]
    row_depth = min(d - b for a, b, c, d in (comps if not s["removable"] else [(ix0, iy0, ix1, iy1)]))
    tab_d = min(s["tab_d"], 0.45 * row_depth)
    if tab_d < 6 or depth < tab_d + 3:
        meta["notes"].append("Bin too small or shallow for a label tab.")
        return []
    meta["tab_d"] = tab_d
    ops = []
    texts = []
    # parts of a tab right against an outer wall sit under the thick rim and
    # can't be seen; push the tab out past the rim and keep text out from under it
    def vis(a, b, c, d):
        va = a + rim_over if a <= ix0 + 0.01 else a
        vc = c - rim_over if c >= ix1 - 0.01 else c
        vb = b + rim_over if b <= iy0 + 0.01 else b
        return va, vb, vc
    for k, (a, b, c, d) in enumerate(rows):
        va, vb, vc = vis(a, b, c, d)
        ops.append(side("join", "x", (a + c) / 2, (c - a) + 0.4, poly([
            (b - 0.2, ct), (vb + tab_d, ct), (vb + tab_d, ct - 0.8), (b - 0.2, ct - 1.0 - (vb + tab_d - b))])))
        a, b, c = va, vb, vc
        if style == "tab_text":
            if per_cell:
                texts.append((s["labels"][k], (a + 0.8, b + 0.8, c - 0.8, b + tab_d - 0.8)))
            elif s["removable"] and s["rem"]["axis"] == "y" and any(s["labels"]):
                for i, (na, nb, nc, nd) in enumerate(nominal):     # one label per column
                    na, _, nc = vis(na, nb, nc, nd)
                    texts.append((s["labels"][i], (na + 0.8, b + 0.8, nc - 0.8, b + tab_d - 0.8)))
            else:
                first = s["labels"][0] if (s["removable"] and s["labels"] and s["labels"][0]) else s["label"]
                texts.append((first, (a + 1.0, b + 0.8, c - 1.0, b + tab_d - 0.8)))
        elif style == "tab_recess":
            ops.append(prism("cut", [rr(a + 1.0, b + 0.5, c - 1.0, b + tab_d - 0.5, 0.5)], ct + 0.1, -0.5))
    for text, box in texts:
        box = _avoid(box, post)
        if text and box and box[2] - box[0] > 4:
            ops.append(_text_op(s, text, box, ct))
    return ops


def _grid_cells(x0, y0, x1, y1, nx, ny, t):
    cw = (x1 - x0 - (nx - 1) * t) / nx
    ch = (y1 - y0 - (ny - 1) * t) / ny
    cells = []
    for j in range(ny):
        for i in range(nx):
            a = x0 + i * (cw + t)
            b = y0 + j * (ch + t)
            cells.append((a, b, a + cw, b + ch))
    return cells


def _scoop(side_name, a, b, c, d, ft, r):
    k = r * (1 - S45)
    e = 0.2
    if side_name in ("front", "left"):
        u0 = b if side_name == "front" else a
        pts = [("L", (u0 - e, ft - e), (u0 + r, ft - e)), ("L", (u0 + r, ft - e), (u0 + r, ft)),
               ("A", (u0 + r, ft), (u0 + k, ft + k), (u0, ft + r)),
               ("L", (u0, ft + r), (u0 - e, ft + r)), ("L", (u0 - e, ft + r), (u0 - e, ft - e))]
    else:
        u0 = d if side_name == "back" else c
        pts = [("L", (u0 + e, ft - e), (u0 - r, ft - e)), ("L", (u0 - r, ft - e), (u0 - r, ft)),
               ("A", (u0 - r, ft), (u0 - k, ft + k), (u0, ft + r)),
               ("L", (u0, ft + r), (u0 + e, ft + r)), ("L", (u0 + e, ft + r), (u0 + e, ft - e))]
    if side_name in ("front", "back"):
        return side("join", "x", (a + c) / 2, c - a, pts)
    return side("join", "y", (b + d) / 2, d - b, pts)


def _notch_segs(u, top, w, d):
    """Rounded notch down from a wall's top edge; profile in (along, z)."""
    r = min(w / 2, d)
    zb = top - d
    k = r * (1 - S45)
    pts = [("L", (u - w / 2, top + 1.0), (u - w / 2, zb + r))]
    if r > 0.3:
        if abs(r - w / 2) < 1e-6:
            pts.append(("A", (u - w / 2, zb + r), (u, zb), (u + w / 2, zb + r)))
        else:
            pts.append(("A", (u - w / 2, zb + r), (u - w / 2 + k, zb + k), (u - w / 2 + r, zb)))
            pts.append(("L", (u - w / 2 + r, zb), (u + w / 2 - r, zb)))
            pts.append(("A", (u + w / 2 - r, zb), (u + w / 2 - k, zb + k), (u + w / 2, zb + r)))
    else:
        pts.append(("L", (u - w / 2, zb), (u + w / 2, zb)))
    pts.append(("L", (u + w / 2, zb + r), (u + w / 2, top + 1.0)))
    pts.append(("L", (u + w / 2, top + 1.0), (u - w / 2, top + 1.0)))
    return pts


def _slot_segs(cu, cz, w, h):
    """Stadium (rounded slot) outline centred at (cu, cz), w wide, h tall."""
    r = h / 2
    l, rgt = cu - w / 2 + r, cu + w / 2 - r
    return [("L", (l, cz - r), (rgt, cz - r)),
            ("A", (rgt, cz - r), (rgt + r, cz), (rgt, cz + r)),
            ("L", (rgt, cz + r), (l, cz + r)),
            ("A", (l, cz + r), (l - r, cz), (l, cz - r))]


def _removable(ops, meta, s, ix0, iy0, ix1, iy1, ft, ct, has_tab, open_in):
    """Slot ribs, floor grooves and click detents for removable dividers.

    Retention ("anti-creep") design, three parts:
      1. Rib pairs on both side walls set the divider position.
      2. A groove in the floor under every slot: the divider's bottom edge
         sits below the floor surface, so even a slightly lifted divider
         leaves no gap for small parts.
      3. A V-shaped detent bump on one rib face per wall; the divider has an
         open notch at each end that the bump clicks into.
    Dividers go in from the top, so they can be no longer than the opening
    at the rim; the ribs reach in past the rim so the ends still engage.
    """
    rem = s["rem"]
    axis = rem["axis"]
    t, cl, rib = rem["thickness"], rem["clearance"], rem["rib"]
    g = t + 2 * cl
    gd = rem["groove_depth"]
    dd = cl + rem["detent"]
    engage = 1.5
    w = s["wall"]
    reach = (open_in - w) + engage          # how far the ribs stand out from the wall
    pitch = max(rem["pitch"], g + 2 * rib + 1.0)
    if axis == "x":
        lo, hi = iy0, iy1
        lo_scoop, hi_scoop = "front" in s["scoops"], "back" in s["scoops"]
    else:
        lo, hi = ix0, ix1
        lo_scoop, hi_scoop = "left" in s["scoops"], "right" in s["scoops"]
    r_sc = min(s["scoop_r"], (ct - ft) * 0.75)
    m_lo = max(4.0 + (open_in - w), r_sc + 1.0 if lo_scoop else 0.0,
               (meta.get("tab_d", 0) + (open_in - w) + 1.0) if (has_tab and axis == "x") else 0.0)
    m_hi = max(4.0 + (open_in - w), r_sc + 1.0 if hi_scoop else 0.0)
    a, b = lo + m_lo + g / 2 + rib, hi - m_hi - g / 2 - rib
    meta["slots"] = []
    if b < a:
        meta["notes"].append("Bin too small for removable divider slots.")
        return
    meta["slot_range"] = (round(a, 2), round(b, 2))
    n = int((b - a) // pitch) + 1
    start = a + ((b - a) - (n - 1) * pitch) / 2
    grid = [start + k * pitch for k in range(n)]
    custom = rem.get("positions")            # [(pos, thickness), ...] placed by hand
    if custom is not None:
        keep = []
        for p, tt in custom:
            if not (a - 0.01 <= p <= b + 0.01):
                meta["notes"].append("A divider at %.1f mm is too close to the end of the bin (scoop, label tab or rim); "
                                     "its slot was left out." % p)
                continue
            keep.append((p, tt))
        slots = list(keep)
        if rem.get("extra", True):
            for p in grid:
                if all(abs(p - q) > (tq + 2 * cl) / 2 + g / 2 + 2 * rib + 0.5 for q, tq in keep):
                    slots.append((p, t))
        slots.sort()
    else:
        slots = [(p, t) for p in grid]
    if meta.get("handle", "none") != "none":
        hm, hh = meta["handle_mid"], meta.get("handle_half", 3.0)
        before = len(slots)
        # a divider dead on the centre post is kept: it prints in two halves that sit in grooves in the post
        on_post = (lambda p: meta.get("handle") == "post" and custom is not None and abs(p - hm) < 0.6)
        slots = [(p, tt) for p, tt in slots if on_post(p) or abs(p - hm) > hh + (tt + 2 * cl) / 2 + rib + 1.0]
        if custom is not None and len([1 for p, tt in slots if any(abs(p - q) < 0.01 for q, _ in custom)]) < \
                len([q for q in custom if a - 0.01 <= q[0] <= b + 0.01]):
            meta["notes"].append("A divider sits on the centre handle; its slot was left out.")
    positions = [p for p, _ in slots]
    meta["slots"] = [round(p, 2) for p in positions]
    if not positions:
        meta["notes"].append("No room for divider slots in this bin (scoops, label tab and handle use the space).")
        return
    meta["groove"] = gd

    rib_rects, groove_rects, bumps = [], [], []
    zc = ft + min(4.0, (ct - ft) * 0.35)
    meta["detent_z"] = zc
    for p, tt in slots:
        g = tt + 2 * cl
        for r0, r1 in ((p - g / 2 - rib, p - g / 2), (p + g / 2, p + g / 2 + rib)):
            if axis == "x":
                rib_rects.append(rr(ix0 - 0.2, r0, ix0 + reach, r1, 0))
                rib_rects.append(rr(ix1 - reach, r0, ix1 + 0.2, r1, 0))
            else:
                rib_rects.append(rr(r0, iy0 - 0.2, r1, iy0 + reach, 0))
                rib_rects.append(rr(r0, iy1 - reach, r1, iy1 + 0.2, 0))
        if axis == "x":
            groove_rects.append(rr(ix0, p - g / 2, ix1, p + g / 2, 0))
        else:
            groove_rects.append(rr(p - g / 2, iy0, p + g / 2, iy1, 0))
        f = p - g / 2   # face of the lower rib, bump points toward +along
        bumps.append(poly([(f - 0.2, zc - 1.4), (f + dd, zc), (f - 0.2, zc + 1.4)]))
    g = t + 2 * cl
    post_slots = [(p, tt) for p, tt in slots
                  if meta.get("handle") == "post" and abs(p - meta.get("handle_mid", -1e9)) < 0.6]
    ops.append(prism("join", rib_rects, ft - 0.1, ct - ft + 0.1))
    ops.append(prism("cut", groove_rects, ft + 0.1, -gd - 0.1))
    # bumps sit on the part of the rib the divider end actually reaches
    b_lo, b_hi = (open_in - w) + 0.1, reach
    for tri in bumps:
        if axis == "x":
            ops.append(side("join", "x", ix0 + (b_lo + b_hi) / 2, b_hi - b_lo, tri))
            ops.append(side("join", "x", ix1 - (b_lo + b_hi) / 2, b_hi - b_lo, tri))
        else:
            ops.append(side("join", "y", iy0 + (b_lo + b_hi) / 2, b_hi - b_lo, tri))
            ops.append(side("join", "y", iy1 - (b_lo + b_hi) / 2, b_hi - b_lo, tri))
    span = (ix1 - ix0) if axis == "x" else (iy1 - iy0)
    end_gap = (open_in - w) + 0.3
    if post_slots:
        rb = meta.get("handle_half", 8.0)
        pgd = min(2.5, rb * 0.3)                     # groove depth into each side of the post
        core = rb - pgd                              # solid post left between the grooves
        mid_along = (ix0 + ix1) / 2 if axis == "x" else (iy0 + iy1) / 2
        top = meta.get("post_top", ct) + 1.0
        # the groove starts above the hollow under the post (where the bin below plugs in), so it
        # never breaks through; under it the divider halves simply stop beside the post
        zg = max(ft, meta.get("recess", {}).get("depth", 0.0) + 1.2)
        if top - zg > 3.0:
            for p, tt in post_slots:
                gg = tt + 2 * cl
                for a0, a1 in ((mid_along - rb - 1.0, mid_along - core), (mid_along + core, mid_along + rb + 1.0)):
                    rect = rr(a0, p - gg / 2, a1, p + gg / 2, 0) if axis == "x" else rr(p - gg / 2, a0, p + gg / 2, a1, 0)
                    ops.append(prism("cut", [rect], zg, top - zg))
        else:
            zg = top + 100.0
        xc = mid_along - (ix0 if axis == "x" else iy0) - end_gap
        meta["post_split"] = {"slots": [round(p, 2) for p, _ in post_slots],
                              "gap": (round(xc - rb - cl, 2), round(xc + rb + cl, 2)),
                              "gap_top": (round(xc - core - cl, 2), round(xc + core + cl, 2)),
                              "step": round(zg - (ft - gd) + 0.3, 2)}
    meta["divider"] = {
        "length": span - 2 * end_gap,
        "height": (ct - 0.3) - (ft - gd),
        "thickness": t,
        "notch_x": engage + 0.4,          # notch depth from each end
        "notch_z": zc - (ft - gd),        # notch centre above divider bottom
        "notch_h": 2.8 + 2 * 0.15,
        "tab_notch": (meta.get("tab_d", 0.0) + 0.6) if (has_tab and axis == "y") else 0.0,
        "text_h": s["text_h"], "font": s["font"], "text_depth": min(s["text_depth"], 0.5),
        "label": "",
    }
    meta["divider_offset"] = end_gap
    meta["divider_full_h"] = meta["divider"]["height"]
    meta["groove_depth"] = gd


def _post_grip(ops, style, cx, cy, pg, tip_ch):
    """Finger grip on the post's top section. Everything is cut inward, so the post never grows past
    the size the recess above and the lid hole are made for: stacking and lids are unaffected."""
    if style not in ("ridges", "rings", "knurl"):
        return
    z0, z1 = pg["shoulder"] + 1.0, pg["top"] - tip_ch - 0.6
    if z1 - z0 < 3:
        return
    r_at = pg["r_at"]
    if style in ("ridges", "knurl"):
        n, rg, depth = 16, 0.55, 0.4
        band = 1.2                                   # follow the taper in short steps
        z = z0
        while z < z1 - 0.01:
            h = min(band, z1 - z)
            r = r_at(z + h / 2)
            c = r - depth + rg
            ops.append(cyl("cut", [(cx + c * math.cos(2 * math.pi * k / n), cy + c * math.sin(2 * math.pi * k / n), rg)
                                   for k in range(n)], z, h))
            z += h
    if style in ("rings", "knurl"):
        pitch, gh, depth = 1.8, 0.7, 0.45
        z = z0 + 0.4
        while z + gh <= z1:
            r = r_at(z + gh / 2)
            ops.append(cyl("cut", [(cx, cy, r + 1.0)], z, gh))
            ops.append(cyl("join", [(cx, cy, r - depth)], z - 0.01, gh + 0.02))
            z += pitch


def divider_plan(d):
    """A divider lying flat for printing: X = length, Y = height, Z = thickness.
    A label, if any, is engraved on the up-facing side: fit that side
    toward the front of the bin."""
    L, Hh, t = d["length"], d["height"], d["thickness"]
    ops = [prism("new", [rr(0, 0, L, Hh, 0)], 0, t)]
    nz, nh, nx = d["notch_z"], d["notch_h"], d["notch_x"]
    ops.append(prism("cut", [rr(-1, nz - nh / 2, nx, nz + nh / 2, 0),
                             rr(L - nx, nz - nh / 2, L + 1, nz + nh / 2, 0)], -0.5, t + 1))
    tn = max(0.0, d.get("tab_notch", 0.0))
    if tn:
        ops.append(prism("cut", [rr(-1, Hh - (tn + 1.0), tn, Hh + 1, 0)], -0.5, t + 1))
    sp = d.get("split")
    split = sp["gap"] if sp else None
    if sp:
        # two halves either side of the centre post; above the step each half's inner end
        # reaches into a groove in the post, below it the end stops beside the post
        st = min(sp["step"], Hh + 1)
        ops.append(prism("cut", [rr(split[0], -1, split[1], st, 0)], -0.5, t + 1))
        if st < Hh:
            g0, g1 = sp["gap_top"]
            ops.append(prism("cut", [rr(g0, st - 0.01, g1, Hh + 1, 0)], -0.5, t + 1))
    halves = [(0.0, split[0]), (split[1], L)] if split else [(0.0, L)]
    label = d.get("label", "")
    th = min(d.get("text_h", 5.0), 5.0)
    hole_top = Hh - 3
    if label:
        x0 = max(nx, tn) + 1.5
        box = (x0, Hh - 1.2 - th, (split[0] - 1.5) if split else (L - nx - 1.5), Hh - 1.2)
        size = th
        if 0.62 * size * len(label) > box[2] - box[0]:
            size = max(2.0, (box[2] - box[0]) / (0.62 * len(label)))
        ops.append({"t": "text", "op": "cut", "text": label, "box": box, "z": t + 0.1,
                    "h": -d.get("text_depth", 0.5) - 0.1, "size": round(size, 2), "font": d.get("font", "Arial")})
        hole_top = Hh - 2.5 - th
    cut = d.get("cut", "hole")
    for h0, h1 in halves:
        hl, m = h1 - h0, (h0 + h1) / 2
        if split and h0 == 0.0 and label:
            continue        # the label half keeps its face clear
        if cut == "hole" and hole_top - 6 >= nz + nh / 2 + 3 and hl >= 30 + 2 * tn:
            ops.append(prism("cut", [rr(m - 8, hole_top - 6, m + 8, hole_top, 3)], -0.5, t + 1))
        elif cut == "notch":
            cw = min(float(d.get("cut_w") or 24.0), hl - 2 * max(nx, tn) - 4)
            cd = min(float(d.get("cut_d") or 10.0), Hh - (nz + nh / 2) - 2)
            if cw > 2 and cd > 0.5:
                r = min(cw / 2, cd)
                ops.append(prism("cut", [rr(m - cw / 2, Hh - cd, m + cw / 2, Hh + r + 1, r)], -0.5, t + 1))
    return ops


# --------------------------------------------------------------------------
# Spacer and baseplate
# --------------------------------------------------------------------------

def spacer_plan(sx, sy, h, wall=1.2):
    ops = [prism("new", [rr(0, 0, sx, sy, 1.0)], 0, h)]
    if sx > 2 * wall + 3 and sy > 2 * wall + 3:
        ops.append(prism("cut", [rr(wall, wall, sx - wall, sy - wall, 0.5)], h, -(h - 1.2)))
    return ops


def plate_plan(p, magnets, pocket_d, pocket_h):
    ux, uy = p["units"]
    pl, pr, pf, pb = p["pads"]
    sx, sy = p["sx"], p["sy"]
    tb = 3.0 if magnets else 0.0
    T = tb + C.GF_PLATE_H
    ops = [prism("new", [rr(0, 0, sx, sy, 0.5 if min(pl, pr, pf, pb) < 4 else 4.0)], 0, T)]
    centers = [(pl + C.GF_PITCH / 2 + i * C.GF_PITCH, pf + C.GF_PITCH / 2 + j * C.GF_PITCH)
               for i in range(ux) for j in range(uy)]
    a, b, c = C.GF_PLATE
    top = C.GF_PITCH - 0.1
    r_top = 4.0 - 0.05

    def cells(size, r):
        return [rr(cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2, r) for cx, cy in centers]

    ops.append(prism("cut", cells(top, r_top), T, -a, -a))
    ops.append(prism("cut", cells(top - 2 * a, r_top - a), T - a, -b))
    ops.append(prism("cut", cells(top - 2 * a, r_top - a), T - a - b, -c, -c))
    if not magnets:
        # open the cell floor completely (lightweight skeleton plate)
        ops.append(prism("cut", cells(top - 2 * a - 2 * c, max(r_top - a - c, 0.3)), T - a - b - c + 0.01, -(T - a - b - c) - 1))
    else:
        o = C.GF_MAGNET_OFFSET
        ops.append(cyl("cut", [(cx + dx, cy + dy, pocket_d / 2) for cx, cy in centers
                               for dx in (-o, o) for dy in (-o, o)], tb, -pocket_h))
    return ops


# --------------------------------------------------------------------------
# Whole project -> list of unique parts with placements
# --------------------------------------------------------------------------

def plan_project(lay):
    """Turn a layout into unique parts. Each part:
    {"key","name","kind","ops","meta","instances":[{"id","x","y","z"}]}"""
    from .config import bin_settings
    cfg = lay["cfg"]
    H = lay["heights"]["H"]
    W, D, Hd = lay["drawer"]
    parts = {}
    order = []
    bins_info = []
    outs = cfg["outputs"]

    def add(key, name, kind, ops, meta, inst):
        if key not in parts:
            parts[key] = {"key": key, "name": name, "kind": kind, "ops": merge_ops(ops), "meta": meta,
                          "instances": []}
            order.append(key)
        parts[key]["instances"].append(inst)
        return parts[key]

    # loose parts (lids, dividers, test pieces) are laid out in rows behind the drawer
    cursor = {"x": 0.0, "y": D + 25.0, "row_h": 0.0}

    def loose_pos(width, depth=90.0):
        if cursor["x"] > 0 and cursor["x"] + width > max(W, 200.0):
            cursor["x"] = 0.0
            cursor["y"] += cursor["row_h"] + 10.0
            cursor["row_h"] = 0.0
        x, y = cursor["x"], cursor["y"]
        cursor["x"] += width + 10.0
        cursor["row_h"] = max(cursor["row_h"], depth)
        return x, y

    for it in lay["items"]:
        if it["kind"] == "spacer":
            if not outs.get("spacers", True):
                continue
            h = min(cfg["spacer_height"], H)
            ops = spacer_plan(it["sx"], it["sy"], h, cfg["wall"])
            key = "spacer|%.2f|%.2f|%.2f" % (it["sx"], it["sy"], h)
            add(key, "Spacer %.0fx%.0f" % (it["sx"], it["sy"]), "spacer", ops, {},
                {"id": it["id"], "x": it["x"], "y": it["y"], "z": 0.0})
            bins_info.append({"id": it["id"], "kind": "spacer", "item": it, "settings": {}, "meta": {}})
            continue
        st = bin_settings(cfg, it["id"])
        if not st.get("build", True):
            continue
        spec = bin_spec(cfg, it, st, H)
        ops, meta = bin_plan(spec)
        key = spec_key(spec)
        name = "Bin %s %.0fx%.0f %dx%d" % (it["id"] if spec["label_style"] == "tab_text" and (spec["label"] or any(spec["labels"])) else
                                           ("%dx%du" % it["units"] if it["units"] else ""),
                                           it["sx"], it["sy"], spec["sub_x"], spec["sub_y"])
        name = " ".join(name.split())
        part = add(key, name, "bin", ops, meta,
                   {"id": it["id"], "x": it["x"], "y": it["y"], "z": lay["base_z"]})
        bins_info.append({"id": it["id"], "kind": "bin", "item": it, "settings": st, "meta": meta,
                          "spec": spec, "part_key": key})
        # lid
        if st.get("lid") and outs.get("lids", True) and not (spec["gf"] and not spec["lip"]):
            lid_H = stack_numbers(cfg)["lid_H"]
            lspec = bin_spec(cfg, it, st, lid_H, is_lid=True)
            lops, lmeta = bin_plan(lspec)
            add("lid|" + spec_key(lspec), "Lid %.0fx%.0f" % (it["sx"], it["sy"]), "lid", lops, lmeta,
                dict(zip(("x", "y"), loose_pos(it["sx"], it["sy"])), id=it["id"] + "-lid", z=0.0))
        # removable dividers
        if spec["removable"] and outs.get("dividers", True) and meta.get("divider") and meta.get("slots"):
            n_div = (spec["sub_y"] if spec["rem"]["axis"] == "x" else spec["sub_x"]) - 1
            if meta.get("handle") in ("grip_hole", "pinch_rail"):
                n_div -= 1      # the fixed centre grip wall already acts as one divider
            for k in range(max(0, n_div)):
                d = dict(meta["divider"])
                # front-to-back rows: divider k carries the label of the sub-bin behind it
                if spec["rem"]["axis"] == "x" and spec["label_style"] == "tab_text" and k + 1 < len(spec["labels"]):
                    d["label"] = spec["labels"][k + 1]
                dkey = "div|%.2f|%.2f|%.2f|%.2f|%.2f|%s" % (d["length"], d["height"], d["thickness"], d["notch_z"],
                                                          d.get("tab_notch", 0), d["label"])
                dname = "Divider %.0fx%.0f" % (d["length"], d["height"]) + (" " + d["label"] if d["label"] else "")
                add(dkey, dname, "divider", divider_plan(d), {},
                    dict(zip(("x", "y"), loose_pos(d["length"], d["height"])),
                         id="%s-div%d" % (it["id"], k + 1), z=0.0))

    if outs.get("baseplate", True) and cfg["sizing"] == "gridfinity" and cfg["gf_baseplate"]:
        for p in lay["plates"]:
            ops = plate_plan(p, cfg["gf_baseplate_magnets"], cfg["magnet_d"] + cfg["magnet_clearance"],
                             cfg["magnet_h"] + 0.4)
            key = "plate|%r|%r|%s" % (p["units"], tuple(round(v, 2) for v in p["pads"]), cfg["gf_baseplate_magnets"])
            add(key, "Baseplate %dx%d" % p["units"], "plate", ops, {},
                {"id": p["id"], "x": p["x"], "y": p["y"], "z": 0.0})

    if outs.get("coupon"):
        cc = dict(cfg)
        cc["divider_system"] = "removable"
        item = {"id": "TEST", "sx": 60.0 if cfg["sizing"] != "gridfinity" else 41.5,
                "sy": 41.5, "units": (1, 1) if cfg["sizing"] == "gridfinity" else None}
        st = dict(cfg["defaults"], sub_x=1, sub_y=2, scoops="none", label="", labels=[], sub_magnets=False, lid=False)
        cspec = bin_spec(cc, item, st, min(H, 35.0 if cfg["sizing"] != "gridfinity" else 28.0))
        cspec["label_style"] = "none"
        cspec["handle"] = "none"
        cops, cmeta = bin_plan(cspec)
        add("coupon", "Tolerance test bin", "coupon", cops, cmeta,
            dict(zip(("x", "y"), loose_pos(item["sx"], item["sy"])), id="TEST", z=0.0))
        if cmeta.get("divider"):
            add("coupon-div", "Tolerance test divider", "coupon", divider_plan(cmeta["divider"]), {},
                dict(zip(("x", "y"), loose_pos(cmeta["divider"]["length"], cmeta["divider"]["height"])),
                     id="TEST-div", z=0.0))

    return {"parts": [parts[k] for k in order], "bins": bins_info}


def grown(rect, g):
    x0, y0, x1, y1, r = rect
    return (x0 - g, y0 - g, x1 + g, y1 + g, max(r + g, 0.0))


MERGE = True     # dev switch: lets tests compare merged and unmerged plans


def _boxes_apart(boxes, gap=0.05):
    for i in range(len(boxes)):
        a = boxes[i]
        for b in boxes[i + 1:]:
            if not (a[2] + gap < b[0] or b[2] + gap < a[0] or a[3] + gap < b[1] or b[3] + gap < a[1]):
                return False
    return True


def _shape_boxes(op):
    if op["t"] == "prism":
        g = abs(op.get("grow", 0.0))
        return [(x0 - g, y0 - g, x1 + g, y1 + g) for x0, y0, x1, y1, _ in op["rects"]]
    g = abs(op.get("grow", 0.0))
    return [(x - r - g, y - r - g, x + r + g, y + r + g) for x, y, r in op["circles"]]


def _merge_sig(op):
    t = op["t"]
    if t in ("prism", "cyl"):
        return (t, round(op["z"], 6), round(op["h"], 6), round(op.get("grow", 0.0), 6))
    if t == "side":
        return (t, op["axis"], round(op["c"], 6), round(op["len"], 6))
    return None


def merge_ops(ops):
    """Fold ops that can share one sketch and one extrude.

    Joins commute with joins and cuts with cuts, so inside each unbroken run
    of joins (or of cuts) ops with the same plane/height/taper are merged.
    The order between runs is kept. A tapered prism/cyl is only merged when
    its shapes don't touch (overlapping tapered profiles would split into
    sub-regions with wrong walls). side ops keep one closed loop each.
    "new" and text ops are never merged."""
    if not MERGE:
        return ops
    out = []
    i = 0
    while i < len(ops):
        kind = ops[i]["op"]
        j = i
        while j < len(ops) and ops[j]["op"] == kind:
            j += 1
        run = ops[i:j]
        i = j
        if kind not in ("join", "cut"):
            out.extend(run)
            continue
        groups = []          # [sig, [merged ops]]
        for op in run:
            sig = _merge_sig(op)
            g = next((g for g in groups if sig is not None and g[0] == sig), None)
            if g is None:
                groups.append([sig, [op]])
                continue
            prev = g[1][-1]
            t = op["t"]
            if t == "side":
                g[1][-1] = dict(prev, segs=list(prev["segs"]) + list(op["segs"]))
                continue
            key = "rects" if t == "prism" else "circles"
            merged = dict(prev, **{key: list(prev[key]) + list(op[key])})
            if abs(op.get("grow", 0.0)) < 1e-9 or _boxes_apart(_shape_boxes(merged)):
                g[1][-1] = merged
            else:
                g[1].append(op)
        for g in groups:
            out.extend(g[1])
    return out


def normalize_cyl(op):
    """Cylinder op as an upward extrusion: (circles at the bottom, z0, h, grow)."""
    z, h, g = op["z"], op["h"], op.get("grow", 0.0)
    if h >= 0:
        return op["circles"], z, h, g
    return [(x, y, r + g) for x, y, r in op["circles"]], z + h, -h, -g


def normalize_prism(op):
    """Express a prism op as an upward extrusion: returns (rects, z0, h, grow)
    with h > 0, the rects being the profile at the bottom z0."""
    z, h, g = op["z"], op["h"], op.get("grow", 0.0)
    if h >= 0:
        return op["rects"], z, h, g
    return [grown(r, g) for r in op["rects"]], z + h, -h, -g


def translate_ops(ops, dx, dy, dz):
    """Return a copy of ops moved by (dx, dy, dz). Used when parts have to be
    built in place as bodies (single-component Part designs)."""
    out = []
    for op in ops:
        o = dict(op)
        t = op["t"]
        if t == "prism":
            o["rects"] = [(x0 + dx, y0 + dy, x1 + dx, y1 + dy, r) for x0, y0, x1, y1, r in op["rects"]]
            o["z"] = op["z"] + dz
        elif t == "cyl":
            o["circles"] = [(cx + dx, cy + dy, r) for cx, cy, r in op["circles"]]
            o["z"] = op["z"] + dz
        elif t == "side":
            along, du = (dx, dy) if op["axis"] == "x" else (dy, dx)
            o["c"] = op["c"] + along

            def mv(p):
                return (p[0] + du, p[1] + dz)
            o["segs"] = [(s[0],) + tuple(mv(p) for p in s[1:]) for s in op["segs"]]
        elif t == "text":
            x0, y0, x1, y1 = op["box"]
            o["box"] = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
            o["z"] = op["z"] + dz
        out.append(o)
    return out
