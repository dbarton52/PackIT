"""Drawer layout: where every bin, fill bin, spacer and baseplate tile goes.

Pure Python (no Fusion imports) so it can be unit tested anywhere.
Coordinates: X = drawer width (left to right), Y = drawer depth (front to
back), origin at the front-left inside corner of the drawer floor.
"""

import math

from . import config as C


def col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _item(id_, kind, x, y, sx, sy, units=None, col=None, row=None, fill=False):
    return {"id": id_, "kind": kind, "x": x, "y": y, "sx": sx, "sy": sy,
            "units": units, "col": col, "row": row, "fill": fill}


def _pieces(total, max_len, gap):
    """Split a strip of length total into near-equal pieces no longer than
    max_len with a gap between pieces. Returns [(offset, length), ...]."""
    n = 1
    while (total - (n - 1) * gap) / n > max_len:
        n += 1
    length = (total - (n - 1) * gap) / n
    return [(k * (length + gap), length) for k in range(n)]


def _split_units(n_units, pad_lo, pad_hi, bed):
    """Split a row of Gridfinity units into tiles that fit the bed.

    Returns list of (first_unit, count, pad_lo, pad_hi)."""
    for tiles in range(1, n_units + 1):
        base, extra = divmod(n_units, tiles)
        counts = [base + (1 if i < extra else 0) for i in range(tiles)]
        ok = True
        for i, n in enumerate(counts):
            w = n * C.GF_PITCH + (pad_lo if i == 0 else 0) + (pad_hi if i == tiles - 1 else 0)
            if w > bed + 1e-6:
                ok = False
        if ok:
            out, start = [], 0
            for i, n in enumerate(counts):
                out.append((start, n, pad_lo if i == 0 else 0.0, pad_hi if i == tiles - 1 else 0.0))
                start += n
            return out
    return [(i, 1, pad_lo if i == 0 else 0.0, pad_hi if i == n_units - 1 else 0.0)
            for i in range(n_units)]


def compute(cfg):
    """Return a layout dict for a normalized config."""
    cfg = C.normalized(cfg)
    W = float(cfg["drawer"]["width"])
    D = float(cfg["drawer"]["depth"])
    Hd = float(cfg["drawer"]["height"])
    c = float(cfg["clearance"])
    mode = cfg["sizing"]
    warnings = []
    items = []
    plates = []
    base_z = 0.0

    if mode == "fit":
        nx, ny = max(1, cfg["bins_x"]), max(1, cfg["bins_y"])
        cw, cd = W / nx, D / ny
        for j in range(ny):
            for i in range(nx):
                bid = "%s%d" % (col_name(i), j + 1)
                items.append(_item(bid, "bin", i * cw + c / 2, j * cd + c / 2,
                                   cw - c, cd - c, col=i, row=j))

    elif mode == "fixed":
        bw, bd = float(cfg["fixed_w"]), float(cfg["fixed_d"])
        px, py = bw + c, bd + c
        fit_x, fit_y = int((W) // px), int((D) // py)
        nx = min(fit_x, cfg["bins_x"]) if cfg["bins_x"] else fit_x
        ny = min(fit_y, cfg["bins_y"]) if cfg["bins_y"] else fit_y
        if cfg["bins_x"] > fit_x or cfg["bins_y"] > fit_y:
            warnings.append("Only %d x %d bins of %.1f x %.1f mm fit; extra bins dropped."
                            % (fit_x, fit_y, bw, bd))
        if nx < 1 or ny < 1:
            warnings.append("Bin size is larger than the drawer.")
            nx, ny = max(nx, 0), max(ny, 0)
        for j in range(ny):
            for i in range(nx):
                bid = "%s%d" % (col_name(i), j + 1)
                items.append(_item(bid, "bin", i * px + c / 2, j * py + c / 2, bw, bd, col=i, row=j))
        used_x, used_y = nx * px, ny * py
        lx, ly = W - used_x, D - used_y
        if cfg["fill_leftovers"]:
            items += _fill_leftovers(cfg, used_x, used_y, lx, ly, nx, ny, px, py, D, warnings)

    else:  # gridfinity
        avail_w, avail_d = W - c, D - c
        ux, uy = int(avail_w // C.GF_PITCH), int(avail_d // C.GF_PITCH)
        if ux < 1 or uy < 1:
            warnings.append("Drawer is smaller than one 42 mm Gridfinity unit.")
            ux, uy = max(ux, 0), max(uy, 0)
        rx, ry = avail_w - ux * C.GF_PITCH, avail_d - uy * C.GF_PITCH
        if cfg["gf_center"]:
            pad_l, pad_r, pad_f, pad_b = rx / 2, rx / 2, ry / 2, ry / 2
        else:
            pad_l, pad_r, pad_f, pad_b = 0.0, rx, 0.0, ry
        gx0, gy0 = c / 2 + pad_l, c / 2 + pad_f    # grid origin in drawer coords
        bux = max(1, ux // cfg["bins_x"]) if cfg["bins_x"] else 1
        buy = max(1, uy // cfg["bins_y"]) if cfg["bins_y"] else 1
        nx, ny = (ux // bux if ux else 0), (uy // buy if uy else 0)
        lux, luy = ux - nx * bux, uy - ny * buy
        g = C.GF_GAP / 2
        use_plate = cfg["gf_baseplate"] and cfg["outputs"].get("baseplate", True)
        if use_plate:
            base_z = _plate_height(cfg) - C.GF_PLATE_H + C.GF_SEAT_OFFSET
        for j in range(ny):
            for i in range(nx):
                bid = "%s%d" % (col_name(i), j + 1)
                items.append(_item(bid, "bin", gx0 + i * bux * C.GF_PITCH + g,
                                   gy0 + j * buy * C.GF_PITCH + g,
                                   bux * C.GF_PITCH - C.GF_GAP, buy * C.GF_PITCH - C.GF_GAP,
                                   units=(bux, buy), col=i, row=j))
        if cfg["fill_leftovers"]:
            # leftover whole units become smaller Gridfinity bins
            if lux:
                for j in range(ny):
                    items.append(_item("R%d" % (j + 1), "bin", gx0 + nx * bux * C.GF_PITCH + g,
                                       gy0 + j * buy * C.GF_PITCH + g,
                                       lux * C.GF_PITCH - C.GF_GAP, buy * C.GF_PITCH - C.GF_GAP,
                                       units=(lux, buy), col=nx, row=j, fill=True))
            if luy:
                for i in range(nx):
                    items.append(_item("B%s" % col_name(i), "bin", gx0 + i * bux * C.GF_PITCH + g,
                                       gy0 + ny * buy * C.GF_PITCH + g,
                                       bux * C.GF_PITCH - C.GF_GAP, luy * C.GF_PITCH - C.GF_GAP,
                                       units=(bux, luy), col=i, row=ny, fill=True))
            if lux and luy:
                items.append(_item("RB", "bin", gx0 + nx * bux * C.GF_PITCH + g,
                                   gy0 + ny * buy * C.GF_PITCH + g,
                                   lux * C.GF_PITCH - C.GF_GAP, luy * C.GF_PITCH - C.GF_GAP,
                                   units=(lux, luy), col=nx, row=ny, fill=True))
            if not use_plate:
                # millimetre leftovers become spacer strips
                items += _gf_spacers(cfg, W, D, c, ux, uy, pad_l, pad_r, pad_f, pad_b, warnings)
        if use_plate and ux and uy:
            plates = _plates(cfg, ux, uy, pad_l, pad_r, pad_f, pad_b, c)

    heights = compute_heights(cfg, base_z, any_lid=_any_lid(cfg, items), warnings=warnings)

    return {"cfg": cfg, "items": items, "plates": plates, "base_z": base_z,
            "heights": heights, "warnings": warnings,
            "drawer": (W, D, Hd)}


def _any_lid(cfg, items):
    from .config import bin_settings
    if not cfg["outputs"].get("lids", True):
        return False
    return any(it["kind"] == "bin" and bin_settings(cfg, it["id"]).get("build", True)
               and bin_settings(cfg, it["id"]).get("lid") for it in items)


def _plate_height(cfg):
    return C.GF_PLATE_H + (3.0 if cfg["gf_baseplate_magnets"] else 0.0)


def _fill_leftovers(cfg, used_x, used_y, lx, ly, nx, ny, px, py, D, warnings):
    c = cfg["clearance"]
    out = []
    bed = max(cfg["bed_x"], cfg["bed_y"])
    wx, wy = lx - c, ly - c   # usable width of the leftover strips
    right_is_bin = wx >= cfg["min_fill_bin"]
    back_is_bin = wy >= cfg["min_fill_bin"]
    if right_is_bin:
        for j in range(ny):
            out.append(_item("R%d" % (j + 1), "bin", used_x + c / 2, j * py + c / 2,
                             wx, py - c, col=nx, row=j, fill=True))
    if back_is_bin:
        for i in range(nx):
            out.append(_item("B%s" % col_name(i), "bin", i * px + c / 2, used_y + c / 2,
                             px - c, wy, col=i, row=ny, fill=True))
    if right_is_bin and back_is_bin:
        out.append(_item("RB", "bin", used_x + c / 2, used_y + c / 2, wx, wy,
                         col=nx, row=ny, fill=True))
    n = 1
    W = used_x + lx
    if not right_is_bin and wx >= cfg["min_spacer"]:
        for off, length in _pieces(D - c, bed, c):
            out.append(_item("S%d" % n, "spacer", used_x + c / 2, c / 2 + off, wx, length))
            n += 1
    if not back_is_bin and wy >= cfg["min_spacer"]:
        span = (W - c) if right_is_bin else (used_x - c)
        for off, length in _pieces(span, bed, c):
            out.append(_item("S%d" % n, "spacer", c / 2 + off, used_y + c / 2, length, wy))
            n += 1
    if (0 < wx < cfg["min_spacer"]) or (0 < wy < cfg["min_spacer"]):
        warnings.append("A leftover gap under %.0f mm was left empty." % cfg["min_spacer"])
    return out


def _gf_spacers(cfg, W, D, c, ux, uy, pl, pr, pf, pb, warnings):
    out = []
    bed = max(cfg["bed_x"], cfg["bed_y"])
    n = 1
    grid_w, grid_d = ux * C.GF_PITCH, uy * C.GF_PITCH
    strips = []
    # left/right strips run full depth, front/back strips run grid width
    if pl - c >= cfg["min_spacer"]:
        strips.append((c / 2, c / 2, pl - c, D - c, "y"))
    if pr - c >= cfg["min_spacer"]:
        strips.append((c / 2 + pl + grid_w + c, c / 2, pr - c, D - c, "y"))
    if pf - c >= cfg["min_spacer"]:
        strips.append((c / 2 + pl, c / 2, grid_w, pf - c, "x"))
    if pb - c >= cfg["min_spacer"]:
        strips.append((c / 2 + pl, c / 2 + pf + grid_d + c, grid_w, pb - c, "x"))
    for x, y, sx, sy, along in strips:
        total = sy if along == "y" else sx
        for off, length in _pieces(total, bed, c):
            if along == "y":
                out.append(_item("S%d" % n, "spacer", x, y + off, sx, length))
            else:
                out.append(_item("S%d" % n, "spacer", x + off, y, length, sy))
            n += 1
    return out


def _plates(cfg, ux, uy, pl, pr, pf, pb, c):
    tiles_x = _split_units(ux, pl, pr, cfg["bed_x"])
    tiles_y = _split_units(uy, pf, pb, cfg["bed_y"])
    plates = []
    k = 1
    for (sy0, ny, pad_f, pad_b) in tiles_y:
        for (sx0, nx, pad_l, pad_r) in tiles_x:
            x = c / 2 + (0 if sx0 == 0 else pl + sx0 * C.GF_PITCH)
            y = c / 2 + (0 if sy0 == 0 else pf + sy0 * C.GF_PITCH)
            plates.append({"id": "P%d" % k, "kind": "plate", "x": x, "y": y,
                           "units": (nx, ny), "pads": (pad_l, pad_r, pad_f, pad_b),
                           "sx": nx * C.GF_PITCH + pad_l + pad_r,
                           "sy": ny * C.GF_PITCH + pad_f + pad_b})
            k += 1
    return plates


def stack_numbers(cfg):
    """Shared stacking dimensions. Every bin and lid is built from these, so
    anything with the same footprint stacks on anything else.

      seat_drop : how far below a bin's wall top the next part's bottom sits
      lid_H     : total height of a lid
      lid_rise  : how much higher the next bin sits when a lid is in between
      S         : how far the centre post reaches above the seat
      cavity    : depth of the recess under every bin that takes the post
    """
    p = cfg["post"]
    gf = cfg["sizing"] == "gridfinity"
    if gf:
        lid_H = gf_lid_wall_height(cfg)
        seat_drop = C.GF_BASE_H - C.GF_LIP_H     # 0.35: a bin above sits slightly below the wall top
        lid_rise = lid_H - seat_drop
        lip_above = C.GF_LIP_H if cfg["gf_stacking_lip"] else 0.0
    else:
        h_l = cfg["foot_height"]
        h_f = h_l + 0.3
        lid_H = h_f + cfg["lid_thickness"] + h_l
        seat_drop = h_l
        lid_rise = h_f + cfg["lid_thickness"]
        lip_above = 0.0
    S = lid_rise + p["grip"]
    return {"gf": gf, "lid_H": lid_H, "seat_drop": seat_drop, "lid_rise": lid_rise, "S": S,
            "cavity": S + 0.6, "post_above_wall": S - seat_drop, "lip_above": lip_above,
            "h_l": cfg["foot_height"], "h_f": cfg["foot_height"] + 0.3}


def flat_lid_height(cfg):
    return stack_numbers(cfg)["lid_H"]


def gf_lid_wall_height(cfg):
    """Nominal wall height of a Gridfinity lid (lip sits on top of this)."""
    return C.GF_BASE_H + cfg["floor"] + (C.GF_LIP[0] + C.GF_LIP[2] - cfg["wall"]) + 0.2


def compute_heights(cfg, base_z=0.0, any_lid=False, warnings=None):
    """Bin wall height H (excluding Gridfinity lip) and related numbers."""
    warnings = warnings if warnings is not None else []
    Hd = float(cfg["drawer"]["height"])
    L = cfg["stack_levels"]
    avail = Hd - cfg["top_clearance"] - base_z
    gf = cfg["sizing"] == "gridfinity"
    sn = stack_numbers(cfg)
    lip = C.GF_LIP_H if (gf and cfg["gf_stacking_lip"]) else 0.0
    post = cfg["handle"] == "post"
    if gf:
        if any_lid and not cfg["gf_stacking_lip"]:
            warnings.append("Gridfinity lids need the stacking lip; lids will be skipped.")
            any_lid = False
        # what sits above the top bin's wall top
        extra = max(lip, (lip + sn["lid_H"]) if any_lid else 0.0, sn["post_above_wall"] if post else 0.0)
        H = (avail - extra) / L
        units = int(H // C.GF_HEIGHT_UNIT)
        H = units * C.GF_HEIGHT_UNIT
        if cfg["height_override"] > 0:
            H = float(cfg["height_override"])
            units = H / C.GF_HEIGHT_UNIT
        total = L * H + extra
        lid_extra = sn["lid_H"] if any_lid else 0.0
    else:
        stacking = cfg["stacking"]
        drop = sn["seat_drop"] if stacking else 0.0
        if L > 1 and not stacking:
            warnings.append("Stacking more than one level needs the stacking foot turned on.")
        lid_extra = (sn["lid_H"] - sn["seat_drop"]) if any_lid else 0.0
        extra = max(lid_extra, sn["post_above_wall"] if post else 0.0)
        H = (avail - extra + (L - 1) * drop) / L
        if cfg["height_override"] > 0:
            H = float(cfg["height_override"])
        units = None
        total = L * H - (L - 1) * drop + extra
    if H < 10:
        warnings.append("Bins would only be %.1f mm tall. Check drawer height and stack levels." % H)
    if total > avail + 0.01:
        warnings.append("Stack is %.1f mm tall but the drawer only has %.1f mm." % (total, avail))
    return {"H": round(H, 3), "units": units, "lip": lip, "total": round(total, 2),
            "avail": round(avail, 2), "lid_extra": round(lid_extra, 2)}


def summary(lay):
    cfg = lay["cfg"]
    from .config import bin_settings
    items = lay["items"]
    bins = [i for i in items if i["kind"] == "bin" and not i["fill"]]
    fills = [i for i in items if i["kind"] == "bin" and i["fill"]]
    spacers = [i for i in items if i["kind"] == "spacer"]
    h = lay["heights"]
    lines = []
    if bins:
        b = bins[0]
        lines.append("%d main bins, each %.1f x %.1f mm, wall height %.1f mm%s."
                     % (len(bins), b["sx"], b["sy"], h["H"],
                        (" (%d u)" % h["units"]) if isinstance(h["units"], int) else ""))
    if fills:
        lines.append("%d fill bins (%s)." % (len(fills), ", ".join(
            "%s %.0fx%.0f" % (f["id"], f["sx"], f["sy"]) for f in fills[:6]) + (" ..." if len(fills) > 6 else "")))
    if spacers:
        lines.append("%d spacer strips." % len(spacers))
    if lay["plates"]:
        lines.append("%d baseplate tile(s)." % len(lay["plates"]))
    lines.append("Stack height %.1f of %.1f mm available." % (h["total"], h["avail"]))
    for w in lay["warnings"]:
        lines.append("WARNING: " + w)
    return "\n".join(lines)
