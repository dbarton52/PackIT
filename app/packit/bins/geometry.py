"""Turns layout bins into printable solids with manifold3d.

The bin shapes come from bingen/plans.py, the same op lists the Fusion add-in
uses (tested across 240 configurations there). This module runs those ops as
mesh booleans, adds parts the add-in never had (level trays, tool cutouts,
imported models, per-bin baseplates), and lists every part with its
placements for export and the 3D view.
"""

import math
import threading

import numpy as np
import manifold3d as m3d

from .bingen import config as BC, plans, layout as BL
from . import model as M
from . import subdiv as SD
from . import meshio
from . import toolshape as TS
from . import tooltray as TT
from ..model import usable_bed

CIRCLE_SEGS = 48
_text_lock = threading.Lock()


# ------------------------------------------------------------------ primitives
def rr_poly(rect, n=8):
    x0, y0, x1, y1, r = rect
    r = min(r, (x1 - x0) / 2 - 1e-4, (y1 - y0) / 2 - 1e-4)
    if r <= 1e-6:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _arc3(p0, pm, p1, n=12):
    (x1, y1), (x2, y2), (x3, y3) = p0, pm, p1
    d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-12:
        return [p1]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a0, am, a1 = [math.atan2(p[1] - uy, p[0] - ux) for p in (p0, pm, p1)]
    norm = lambda a: a % (2 * math.pi)
    ccw = norm(am - a0) < norm(a1 - a0)
    sweep = norm(a1 - a0) if ccw else -norm(a0 - a1)
    return [(ux + r * math.cos(a0 + sweep * k / n), uy + r * math.sin(a0 + sweep * k / n)) for k in range(1, n + 1)]


def _seg_poly(segs):
    pts = [segs[0][1]]
    for s in segs:
        pts += [s[2]] if s[0] == "L" else _arc3(s[1], s[2], s[3])
    if math.dist(pts[0], pts[-1]) < 1e-6:
        pts.pop()
    return pts


def text_polygons(text, size, font="Arial"):
    """Glyph outlines for engraved text, from Qt's font engine (mm, y up, origin at
    the bottom-left of the text). Returns (polys, width, height) or None."""
    try:
        from PySide6.QtGui import QFont, QPainterPath, QTransform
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
        s = size / br.height()
        t = QTransform()
        t.scale(s, -s)
        t.translate(-br.left(), -br.bottom())
        polys = [[(p.x(), p.y()) for p in poly] for poly in path.toSubpathPolygons(t)]
    return polys, br.width() * s, size


def _text_solid(op):
    x0, y0, x1, y1 = op["box"]
    size = op.get("size", 5.0)
    res = text_polygons(op["text"], size, op.get("font", "Arial"))
    if not res:
        return None
    polys, tw, th = res
    if tw > (x1 - x0) and tw > 0:           # shrink long labels to the tab
        k = (x1 - x0) / tw
        polys = [[(x * k, y * k) for x, y in p] for p in polys]
        tw, th = tw * k, th * k
    dx, dy = (x0 + x1) / 2 - tw / 2, (y0 + y1) / 2 - th / 2
    polys = [[(x + dx, y + dy) for x, y in p] for p in polys if len(p) >= 3]
    if not polys:
        return None
    cs = m3d.CrossSection(polys, m3d.FillRule.EvenOdd)
    h, z = op["h"], op["z"]
    return m3d.Manifold.extrude(cs, abs(h)).translate((0, 0, z + min(h, 0)))


def run_ops(ops):
    body = None
    for op in ops:
        t = op["t"]
        shp = None
        if t == "prism":
            rects, z0, h, g = plans.normalize_prism(op)
            shapes = []
            for r in rects:
                if r[2] - r[0] <= 1e-6 or r[3] - r[1] <= 1e-6:
                    continue
                b = rr_poly(r)
                if abs(g) < 1e-9:
                    shapes.append(m3d.Manifold.extrude(m3d.CrossSection([b]), h).translate((0, 0, z0)))
                else:
                    tp = rr_poly(plans.grown(r, g))
                    pts = [(x, y, z0) for x, y in b] + [(x, y, z0 + h) for x, y in tp]
                    shapes.append(m3d.Manifold.hull_points(pts))
            if shapes:
                shp = m3d.Manifold.batch_boolean(shapes, m3d.OpType.Add) if len(shapes) > 1 else shapes[0]
        elif t == "cyl":
            circles, z, h, g = plans.normalize_cyl(op)
            cs = [m3d.Manifold.cylinder(h, r, max(r + g, 0.01), CIRCLE_SEGS).translate((cx, cy, z)) for cx, cy, r in circles]
            if cs:
                shp = m3d.Manifold.batch_boolean(cs, m3d.OpType.Add)
        elif t == "side":
            loops, cur = [], []
            for sg in op["segs"]:
                if cur and math.dist(cur[-1][-1], sg[1]) > 1e-6:
                    loops.append(cur)
                    cur = []
                cur.append(sg)
            loops.append(cur)
            cs = None
            for lp in loops:
                pts = _seg_poly(lp)
                c1 = m3d.CrossSection([pts], m3d.FillRule.Positive)
                if c1.area() < 1e-9:
                    c1 = m3d.CrossSection([pts[::-1]], m3d.FillRule.Positive)
                cs = c1 if cs is None else cs + c1
            ex = m3d.Manifold.extrude(cs, op["len"])
            L, c = op["len"], op["c"]
            Mx = ([[0, 0, 1, c - L / 2], [1, 0, 0, 0], [0, 1, 0, 0]] if op["axis"] == "x"
                  else [[1, 0, 0, 0], [0, 0, 1, c - L / 2], [0, 1, 0, 0]])
            shp = ex.transform(np.array(Mx, dtype=float))
        elif t == "text":
            shp = _text_solid(op)
        if shp is None:
            continue
        o = op["op"]
        if body is None:
            body = shp if o in ("new", "join") else None
        elif o in ("new", "join"):
            body = body + shp
        else:
            body = body - shp
    return body


# ------------------------------------------------------------------ bin -> plugin spec
def _cfg_for(doc, b):
    gf = b["kind"] == "gf"
    c = {
        "sizing": "gridfinity" if gf else "fit",
        "divider_system": "removable" if b["kind"] == "removable" else "fixed",
        "wall": doc.wall(b), "floor": doc.floor(b), "corner_radius": doc.radius(b),
        "inner_divider": doc.div_t(b),
        "stacking": bool(b["stacking"]), "gf_stacking_lip": bool(b["stacking"]),
        "handle": b["handle"] if b["kind"] not in ("fill",) or min(b["w"], b["d"]) >= 40 else "none",
        "corner_magnets": bool(b["cornerMag"]), "sub_magnet_style": b["subMagStyle"],
        "label_style": b["labelStyle"],
        "removable": {"axis": b["divAxis"], "pitch": float(b["pitch"])},
        "gf_baseplate_magnets": bool(doc.d.get("gfPlateMagnets")),
        "bed_x": usable_bed(doc.d["bed"])["x"], "bed_y": usable_bed(doc.d["bed"])["y"],
    }
    return BC.normalized(c)


def bin_spec(doc, b, H, is_lid=False):
    cfg = _cfg_for(doc, b)
    gf = b["kind"] == "gf"
    item = {"id": "B%d" % b["id"], "sx": b["w"], "sy": b["d"], "units": M.Doc.gf_units(b) if gf else None}
    st = {"sub_x": max(1, int(b["subX"])), "sub_y": max(1, int(b["subY"])), "lid": bool(b["lid"]),
          "scoops": "none", "sub_magnets": bool(b["subMag"]), "label": b.get("label", ""),
          "labels": list(b.get("labels") or [])}
    if b["kind"] == "removable":
        n = max(st["sub_x"], st["sub_y"])
        if b["divAxis"] == "x":
            st["sub_x"], st["sub_y"] = 1, n
        else:
            st["sub_x"], st["sub_y"] = n, 1
    if b["kind"] == "removable" and b.get("dividers") is not None:
        n = len(b["dividers"]) + 1
        if b["divAxis"] == "x":
            st["sub_x"], st["sub_y"] = 1, n
        else:
            st["sub_x"], st["sub_y"] = n, 1
        st["labels"] = [d.get("label", "") for d in sorted(b["dividers"], key=lambda d: d["pos"])]
        st["labels"] = [b.get("label", "")] + st["labels"]
    spec = plans.bin_spec(cfg, item, st, H, is_lid=is_lid)
    if not is_lid and spec["removable"] and b.get("dividers") is not None:
        spec["rem"]["positions"] = [(round(float(d["pos"]), 3), float(d.get("t") or spec["rem"]["thickness"]))
                                    for d in sorted(b["dividers"], key=lambda d: d["pos"])]
        spec["rem"]["extra"] = bool(b.get("extraSlots", True))
    if not is_lid and not spec["removable"] and (b.get("walls") is not None):
        ws = b["walls"]
        spec["walls_c"] = [{"rect": tuple(round(v, 3) for v in SD.wall_rect(doc, b, w)), "o": w["o"],
                            "pos": round(w["pos"], 3), "t": SD.thickness(doc, b, w), "h": w.get("h"),
                            "cut": dict(w["cut"]) if w.get("cut") else None} for w in ws]
        regs = SD.regions(doc, b, ws)
        spec["cells_c"] = [tuple(round(v, 3) for v in p[:4]) + (tuple(sorted(p[4])),) for r in regs for p in r["pieces"]]
        spec["regions_c"] = [tuple(round(v, 3) for v in r["main"]) for r in regs]
        labels = list(b.get("labels") or [])
        spec["labels"] = [str(t).strip() for t in (labels + [""] * len(regs))[:len(regs)]]
    if not is_lid:
        spec["post_grip"] = b.get("postGrip", "smooth") if b.get("postGrip") in ("ridges", "rings", "knurl") else "smooth"
        sc = set(b.get("scoops") or [])
        if spec["removable"]:
            sc -= {"left", "right"} if b["divAxis"] == "x" else {"front", "back"}
        spec["scoops"] = sc
    return cfg, spec


# ------------------------------------------------------------------ extra parts
def tray_ops(rect, t, bed):
    """A level tray: a flat plate with chamfered edges, split into tiles that fit the bed."""
    tiles = []
    nx = max(1, math.ceil(rect["w"] / (bed["x"] - 4)))
    ny = max(1, math.ceil(rect["d"] / (bed["y"] - 4)))
    tw, td = rect["w"] / nx, rect["d"] / ny
    for i in range(nx):
        for j in range(ny):
            ops = [plans.prism("new", [plans.rr(0, 0, tw, td, 1.0)], 0, t - 0.6),
                   plans.prism("join", [plans.rr(0, 0, tw, td, 1.0)], t - 0.6, 0.6, -0.6)]
            # finger holes on the outer edge tiles make the tray easy to lift out
            if (i == 0 or i == nx - 1) and td > 60 and tw > 40:
                cx = 14 if i == 0 else tw - 14
                ops.append(plans.prism("cut", [plans.rr(cx - 8, td / 2 - 14, cx + 8, td / 2 + 14, 8)], -0.5, t + 1))
            tiles.append({"ops": ops, "x": rect["x"] + i * tw, "y": rect["y"] + j * td, "w": tw, "d": td})
    return tiles


def _rot_matrix(rx, ry, rz):
    a, b, c = (math.radians(v) for v in (rx, ry, rz))
    Rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def oriented_model(m):
    """Load a model and apply the bin's rotations. Returns (verts, faces) with the
    footprint centred on (0, 0) and the lowest point at z = 0, or None."""
    loaded = meshio.load_mesh_cached(m["path"])
    if loaded is None:
        return None
    v, f = loaded
    R = _rot_matrix(m.get("rx", 0), m.get("ry", 0), m.get("rz", 0))
    v = (v - v.mean(axis=0)) @ R.T
    mn, mx = v.min(axis=0), v.max(axis=0)
    v = v - np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]])
    return v, f


def _to_manifold(v, f):
    mesh = m3d.Mesh(vert_properties=np.asarray(v, dtype=np.float32), tri_verts=np.asarray(f, dtype=np.uint32))
    try:
        mesh.merge()
    except Exception:
        pass
    man = m3d.Manifold(mesh)
    return man if man.status() == m3d.Error.NoError and not man.is_empty() else None


def silhouette(v, f):
    """Top-view outline of a mesh, even an open (non-watertight) scan."""
    man = _to_manifold(v, f)
    if man is not None:
        return man.project(), man
    tris = v[f][:, :, :2]
    keep = np.abs(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])) > 1e-6
    polys = [[tuple(p) for p in t] for t in tris[keep]]
    parts = [m3d.CrossSection([p], m3d.FillRule.NonZero) for p in polys]
    cs = m3d.CrossSection.batch_boolean(parts, m3d.OpType.Add) if parts else m3d.CrossSection()
    return cs, None


def tool_info(b):
    """Size of the scanned tool after rotation: (w, d, h) in mm, or None."""
    om = oriented_model(b["model"])
    if om is None:
        return None
    v = om[0]
    ext = v.max(axis=0) - v.min(axis=0)
    return float(ext[0]), float(ext[1]), float(ext[2])


def tool_bin_solid(doc, b, H):
    """A solid block with the scanned tool cut out of it as a pocket."""
    m = b["model"]
    w, d = b["w"], b["d"]
    R = min(doc.radius(b), w / 2 - 0.1, d / 2 - 0.1)
    block = m3d.Manifold.extrude(m3d.CrossSection([rr_poly((0, 0, w, d, R))]), H)
    notes = []
    om = oriented_model(m)
    if om is None:
        notes.append("No scan loaded yet: this is a plain solid block.")
        return block, notes
    v, f = om
    th = float(v[:, 2].max())
    depth = m.get("depth") or min(th * 0.6, H - doc.floor(b))
    depth = min(depth, H - doc.floor(b))
    cx, cy = w / 2 + m.get("ox", 0), d / 2 + m.get("oy", 0)
    top = H
    bottom = top - depth                       # where the tool's lowest point sits
    cs, man = silhouette(v, f)
    clr = float(m.get("clearance", 0.6))
    cs = cs.offset(clr, m3d.JoinType.Round) if clr > 0 else cs
    cs = cs.translate((cx, cy))
    if m.get("style") == "shaped" and man is not None:
        ext = v.max(axis=0) - v.min(axis=0)
        k = [(e + 2 * clr) / e if e > 1e-6 else 1.0 for e in ext]
        shaped = man.scale(k).translate((cx, cy, bottom - clr))
        # straight walls above the tool's mid-height so it lifts straight out
        z_mid = bottom + th / 2
        wall = m3d.Manifold.extrude(cs, max(0.1, top + 1 - z_mid)).translate((0, 0, z_mid))
        cavity = shaped + wall
    else:
        if m.get("style") == "shaped":
            notes.append("The scan isn't a closed solid, so the pocket follows its outline instead.")
        cavity = m3d.Manifold.extrude(cs, depth + 1).translate((0, 0, bottom))
    if m.get("notches", True):
        bx0, by0, bx1, by1 = cs.bounds()
        long_x = (bx1 - bx0) >= (by1 - by0)
        r = 11.0
        nd = min(depth, max(8.0, depth * 0.8))
        pts = ([(bx0 + (bx1 - bx0) * 0.5, by0), (bx0 + (bx1 - bx0) * 0.5, by1)] if long_x
               else [(bx0, by0 + (by1 - by0) * 0.5), (bx1, by0 + (by1 - by0) * 0.5)])
        for px, py in pts:
            cavity = cavity + m3d.Manifold.cylinder(nd + 1, r, r, CIRCLE_SEGS).translate((px, py, top - nd))
    out = block - cavity
    if bottom < doc.floor(b) - 1e-6:
        notes.append("The pocket is deeper than the bin allows; it was cut to leave the floor.")
    return out, notes


def heightfield_solid(bottom, x0, y0, res, z_top):
    """A closed solid between a height map (its underside) and a flat top at z_top."""
    ny, nx = bottom.shape
    xs = x0 + np.arange(nx) * res
    ys = y0 + np.arange(ny) * res
    X, Y = np.meshgrid(xs, ys)
    zb = np.minimum(bottom, z_top - 0.05)
    vb = np.stack([X.ravel(), Y.ravel(), zb.ravel()], axis=1)
    vt = np.stack([X.ravel(), Y.ravel(), np.full(X.size, z_top)], axis=1)
    v = np.concatenate([vb, vt]).astype(np.float32)
    N = nx * ny
    idx = np.arange(N).reshape(ny, nx)
    a, b_, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()
    bottom_f = np.concatenate([np.stack([a, c, b_], 1), np.stack([a, d, c], 1)])
    top_f = np.concatenate([np.stack([a, b_, c], 1), np.stack([a, c, d], 1)]) + N
    loop = np.concatenate([idx[0, :], idx[1:, -1], idx[-1, -2::-1], idx[-2:0:-1, 0]])
    p, q = loop, np.roll(loop, -1)
    side = np.concatenate([np.stack([p, q, q + N], 1), np.stack([p, q + N, p + N], 1)])
    f = np.concatenate([bottom_f, top_f, side]).astype(np.uint32)
    return m3d.Manifold(m3d.Mesh(vert_properties=v, tri_verts=f))


def _placed3(man, t):
    if t.get("mirror"):
        man = man.mirror((0, 1, 0))
    if t.get("rot"):
        man = man.rotate((0, 0, float(t["rot"])))
    return man.translate((float(t["x"]), float(t["y"]), 0))


def tool_pocket(doc, b, t, n):
    """The cavity for one tool in a tray (bin coordinates)."""
    o = TT.tool_opts(doc, b, t)
    if o is None:
        return None
    sh, clr, sink, grab, _ = o
    # a tool whose cord wraps round it sits lower, in the floor of the space the cord winds into
    z_floor = n["insert"] - TT.tool_drop(doc, b, t, o=o) - sink
    z_top = n["insert"] + 0.5
    cs = TT.outline_cs(sh, clr)
    prism = m3d.Manifold.extrude(cs, z_top - (z_floor - clr - 0.6)).translate((0, 0, z_floor - clr - 0.6))
    if TS.floor_mode(sh) == "flat":
        cav = m3d.Manifold.extrude(cs, z_top - z_floor).translate((0, 0, z_floor))
    else:
        bm, mm, gx0, gy0, res = TS.cut_grids(sh)
        low, _ = TS.ball_lower(bm, mm, res, clr)
        # pad the grid by the clearance so the floor reaches the pocket wall
        pad = int(math.ceil((clr + 0.6) / res)) + 1
        low = np.pad(low, pad, mode="edge")
        gx0, gy0 = gx0 - pad * res, gy0 - pad * res
        hf = heightfield_solid(np.maximum(low + z_floor, n["floor_top"]), gx0, gy0, res, z_top)
        cav = prism ^ hf
    g = TT.grab_cs(sh, clr, grab)
    if g is not None:
        gz = max(n["floor_top"], z_floor - (TT.DIP_DEEP if grab.startswith("end") else 0.0))
        cav = cav + m3d.Manifold.extrude(g, z_top - gz).translate((0, 0, gz))
    return _placed3(cav, t)


def _bowl(R, depth, top_extra=0.5):
    """A round well with a rounded bottom edge, so a coil of cord slides up and out: axis on z,
    floor at z=0, open above `depth`."""
    rf = max(0.0, min(R * 0.45, depth * 0.6, 12.0))
    n = 10
    prof = [(0.0, 0.0)]
    for k in range(n + 1):
        a = -math.pi / 2 + (math.pi / 2) * k / n
        prof.append((R - rf + rf * math.cos(a), rf + rf * math.sin(a)))
    prof += [(R, depth + top_extra), (0.0, depth + top_extra)]
    return m3d.Manifold.revolve(m3d.CrossSection([prof]), 96)


def cord_cuts(doc, b, n):
    """The cord wells, scoops, channels and the shared cord bay of a tray, as solids to cut away
    (bin coordinates; n holds "insert", the insert's top, and "floor_top")."""
    top = n["insert"] + 0.5
    cuts = []

    def z_of(depth):
        return max(n["floor_top"], n["insert"] - depth)

    for t in b.get("tools") or []:
        try:
            parts = TT.cord_parts(doc, b, t)
        except Exception:
            continue
        for part in parts:
            z0 = z_of(part["depth"])
            if part.get("bowl"):
                x, y, R = part["bowl"]
                cuts.append(_bowl(R, n["insert"] - z0, top - n["insert"]).translate((x, y, z0)))
            else:
                cuts.append(m3d.Manifold.extrude(part["cs"], top - z0).translate((0, 0, z0)))
    for q in TT.shape_parts(b):
        cuts.append(m3d.Manifold.extrude(q["cs"], top - z_of(q["depth"])).translate((0, 0, z_of(q["depth"]))))
    br = TT.bay_rect(doc, b)
    if br:
        depth = TT.bay_size(doc, b)[1]
        z0 = z_of(depth)
        r = min(10.0, (br[2] - br[0]) / 2 - 0.01, (br[3] - br[1]) / 2 - 0.01)
        cs = m3d.CrossSection([rr_poly((br[0], br[1], br[2], br[3], r))])
        cuts.append(m3d.Manifold.extrude(cs, top - z0).translate((0, 0, z0)))
    return cuts


def tool_tray_solid(doc, b, H=None):
    """A Gridfinity or flat bin filled with a solid insert, with a pocket for each tool."""
    n = TT.numbers(doc, b)
    H = n["H"]
    sb = TT._shell_bin(doc, b, n["stacking"])
    _, spec = bin_spec(doc, sb, H)
    ops, meta = plans.bin_plan(spec)
    shell = run_ops(plans.merge_ops(ops))
    notes = list(meta.get("notes", [])) + list(n["notes"])
    w = doc.wall(b)
    R = max(0.0, doc.radius(b) - w)
    ins = m3d.CrossSection([rr_poly((w - 0.05, w - 0.05, b["w"] - w + 0.05, b["d"] - w + 0.05, R))])
    ft = n["floor_top"]
    insert = m3d.Manifold.extrude(ins, n["insert"] - ft + 0.02).translate((0, 0, ft - 0.02))
    body = shell + insert
    cuts = []
    for t in b.get("tools") or []:
        try:
            c = tool_pocket(doc, b, t, n)
        except Exception as e:          # one odd tool shouldn't stop the whole bin
            notes.append("A pocket couldn't be cut: %s" % e)
            c = None
        if c is not None:
            cuts.append(c)
    try:
        cuts += cord_cuts(doc, b, n)
    except Exception as e:
        notes.append("The cord storage couldn't be cut: %s" % e)
    ch = TT.channel_rect(doc, b)
    if ch:
        cs = m3d.CrossSection([rr_poly((ch[0], ch[1], ch[2], ch[3], min(4.0, (ch[2] - ch[0]) / 2 - 0.01,
                                                                          (ch[3] - ch[1]) / 2 - 0.01)))])
        cuts.append(m3d.Manifold.extrude(cs, n["insert"] + 0.5 - ft).translate((0, 0, ft)))
    if cuts:
        cav = m3d.Manifold.batch_boolean(cuts, m3d.OpType.Add)
        inset = TT.inner_inset(doc, b)
        keep = m3d.CrossSection([rr_poly((inset, inset, b["w"] - inset, b["d"] - inset, max(0.5, R)))])
        cav = cav ^ m3d.Manifold.extrude(keep, n["insert"] + 1 - ft).translate((0, 0, ft))
        body = body - cav
    return body, notes


def imported_solid(b):
    om = oriented_model(b["model"])
    if om is None:
        return None, ["The model file can't be found."]
    v, f = om
    ext = v.max(axis=0) - v.min(axis=0)
    v = v + np.array([b["w"] / 2, b["d"] / 2, 0]) - np.array([0, 0, 0])
    man = _to_manifold(v, f)
    notes = [] if man is not None else ["The model isn't a closed solid; it's exported as it is."]
    return (man if man is not None else (v, f)), notes


# ------------------------------------------------------------------ the whole layout
def parts_for(doc, include=None):
    """All printable parts with their placements.

    Returns a list of {"key","name","kind","build": callable -> solid,"instances":[(x,y,z)],
    "meta": {...}} where identical parts share one entry."""
    inc = {"lids": True, "dividers": True, "fillers": True, "baseplates": True, "trays": True}
    inc.update(include or {})
    parts, order = {}, []

    def add(key, name, kind, build, inst, level, extra=None):
        if key not in parts:
            parts[key] = {"key": key, "name": name, "kind": kind, "build": build, "instances": [], "level": level,
                          "meta": extra or {}}
            order.append(key)
        parts[key]["instances"].append(inst)

    loose = {"x": 0.0, "y": doc.d["drawer"]["d"] + 25.0, "row": 0.0}

    def loose_pos(w, d):
        W = max(doc.d["drawer"]["w"], 200.0)
        if loose["x"] > 0 and loose["x"] + w > W:
            loose["x"], loose["y"], loose["row"] = 0.0, loose["y"] + loose["row"] + 10, 0.0
        x, y = loose["x"], loose["y"]
        loose["x"] += w + 10
        loose["row"] = max(loose["row"], d)
        return x, y

    for li, lv in enumerate(doc.d["levels"]):
        z0 = doc.level_z(li)
        if li > 0 and lv["mode"] == "tray" and inc["trays"]:
            for k, tile in enumerate(tray_ops(doc.plate_rect(li), doc.d["trayT"], usable_bed(doc.d["bed"]))):
                key = "tray|%.2f|%.2f|%.2f|%d" % (tile["w"], tile["d"], doc.d["trayT"], len(tile["ops"]))
                add(key, "Tray %s %sx%s" % (lv["name"], M.fmt(tile["w"]), M.fmt(tile["d"])), "tray",
                    (lambda ops=tile["ops"]: run_ops(ops)), (tile["x"], tile["y"], z0 - doc.d["trayT"]), li)
        for b in lv["bins"]:
            H = doc.bin_height(b, li)
            k = b["kind"]
            label = b.get("label") or ""
            if k == "filler":
                if not inc["fillers"]:
                    continue
                key = "filler|%.2f|%.2f|%.2f" % (b["w"], b["d"], H)
                add(key, "Filler %sx%s" % (M.fmt(b["w"]), M.fmt(b["d"])), "filler",
                    (lambda w=b["w"], d=b["d"], h=H, t=doc.wall(b): run_ops(plans.spacer_plan(w, d, h, t))),
                    (b["x"], b["y"], z0), li, {"bin": b["id"]})
                continue
            if k == "tool":
                m = b["model"]
                key = "tool|%d|%s|%.2f|%.2f|%.2f|%r|%.2f" % (b["id"], m.get("path"), b["w"], b["d"], H,
                                                              sorted(m.items()), doc.radius(b))
                add(key, "Tool cutout %s" % (label or "%sx%s" % (M.fmt(b["w"]), M.fmt(b["d"]))), "tool",
                    (lambda b=b, H=H: tool_bin_solid(doc, b, H)[0]), (b["x"], b["y"], z0), li, {"bin": b["id"]})
                continue
            if k == "imported":
                m = b["model"]
                key = "imp|%s|%r" % (m.get("path"), (m.get("rx"), m.get("ry"), m.get("rz")))
                add(key, "Imported %s" % (label or "model"), "imported",
                    (lambda b=b: imported_solid(b)[0]), (b["x"], b["y"], z0), li, {"bin": b["id"]})
                continue
            gf = k == "gf"
            if b.get("tools"):
                H = TT.height(doc, b)
                key = "tray|%d|%r|%r|%r|%.2f|%.2f|%s|%s|%r" % (
                    b["id"], sorted((t["ref"], round(t["x"], 3), round(t["y"], 3), t.get("rot"), t.get("mirror"),
                                     t.get("sink"), t.get("clearance"), t.get("grab"),
                                     repr([t.get(c) for c in TT.CORD_KEYS])) for t in b["tools"]),
                    sorted(TT.settings(b).items()),
                    [(TS.shape_hash(TT.shape(doc, t["ref"]) or {}),
                      repr(sorted(((TT.shape(doc, t["ref"]) or {}).get("defaults") or {}).items()))) for t in b["tools"]],
                    b["w"], b["d"], k, doc.wall(b), (doc.floor(b), b.get("cornerMag"), doc.d.get("gfPlateMagnets")))
                name = ("Gridfinity %dx%d tool tray %s" % (M.Doc.gf_units(b) + (label,)) if gf
                        else "Tool tray %sx%s %s" % (M.fmt(b["w"]), M.fmt(b["d"]), label))
                zb = z0 + (3.0 if gf and doc.d.get("gfPlateMagnets") else 0.0)
                add(key, " ".join(name.split()), "tool",
                    (lambda b=b: tool_tray_solid(doc, b)[0]), (b["x"], b["y"], zb), li, {"bin": b["id"]})
                if gf and inc["baseplates"]:
                    u = M.Doc.gf_units(b)
                    p = {"units": u, "pads": (0.0, 0.0, 0.0, 0.0), "sx": u[0] * M.GF, "sy": u[1] * M.GF}
                    pk = "plate|%r|%s" % (u, doc.d.get("gfPlateMagnets"))
                    add(pk, "Baseplate %dx%d" % u, "plate",
                        (lambda p=p: run_ops(plans.plate_plan(p, bool(doc.d.get("gfPlateMagnets")), 6.5, 2.4))),
                        (b["x"] - M.GFGAP / 2, b["y"] - M.GFGAP / 2, z0), li, {"bin": b["id"]})
                continue
            cfg, spec = bin_spec(doc, b, H)
            ops, meta = plans.bin_plan(spec)
            key = "bin|" + plans.spec_key(spec)
            if gf:
                u = M.Doc.gf_units(b)
                name = "Gridfinity %dx%d %s" % (u[0], u[1], label)
            else:
                name = "Bin %sx%s %s" % (M.fmt(b["w"]), M.fmt(b["d"]), label)
            # Gridfinity feet drop into the baseplate cells and rest on the drawer floor
            # (or on the 3 mm magnet layer when the plate has magnets)
            zb = z0 + (3.0 if gf and doc.d.get("gfPlateMagnets") else 0.0)
            add(key, " ".join(name.split()), "gf" if gf else ("fill" if k == "fill" else "bin"),
                (lambda ops=ops: run_ops(plans.merge_ops(ops))), (b["x"], b["y"], zb), li,
                {"bin": b["id"], "notes": meta.get("notes", [])})
            if b["lid"] and inc["lids"] and not (gf and not spec["lip"]):
                lid_H = BL.stack_numbers(cfg)["lid_H"]
                _, lspec = bin_spec(doc, b, lid_H, is_lid=True)
                lops, _ = plans.bin_plan(lspec)
                add("lid|" + plans.spec_key(lspec), "Lid %sx%s" % (M.fmt(b["w"]), M.fmt(b["d"])), "lid",
                    (lambda ops=lops: run_ops(plans.merge_ops(ops))), loose_pos(b["w"], b["d"]) + (0.0,), li,
                    {"bin": b["id"], "loose": True})
            if spec["removable"] and inc["dividers"] and meta.get("divider") and meta.get("slots"):
                n_div = (spec["sub_y"] if spec["rem"]["axis"] == "x" else spec["sub_x"]) - 1
                if meta.get("handle") in ("grip_hole", "pinch_rail"):
                    n_div -= 1
                if b.get("dividers") is not None:
                    dds = []
                    for dv in sorted(b["dividers"], key=lambda q: q["pos"]):
                        if not any(abs(dv["pos"] - p) < 0.02 for p in meta["slots"]):
                            continue
                        dd = dict(meta["divider"])
                        if dv.get("h"):
                            dd["height"] = min(meta["divider_full_h"],
                                               max(SD.DIV_MIN_H, float(dv["h"])) + meta.get("groove_depth", 0.8))
                        dd["thickness"] = float(dv.get("t") or dd["thickness"])
                        dd["cut"] = dv.get("cut", "hole")
                        dd["cut_w"], dd["cut_d"] = dv.get("cut_w"), dv.get("cut_d")
                        dd["label"] = (dv.get("label") or "") if spec["label_style"] == "tab_text" else ""
                        ps = meta.get("post_split")
                        if ps and any(abs(dv["pos"] - q) < 0.02 for q in ps["slots"]):
                            dd["split"] = {k: ps[k] for k in ("gap", "gap_top", "step")}
                        dds.append(dd)
                else:
                    dds = []
                    for kk in range(max(0, n_div)):
                        dd = dict(meta["divider"])
                        if spec["rem"]["axis"] == "x" and spec["label_style"] == "tab_text" and kk + 1 < len(spec["labels"]):
                            dd["label"] = spec["labels"][kk + 1]
                        dds.append(dd)
                for dd in dds:
                    dkey = "div|%.2f|%.2f|%.2f|%.2f|%.2f|%s|%s|%s|%s" % (
                        dd["length"], dd["height"], dd["thickness"], dd["notch_z"], dd.get("tab_notch", 0), dd["label"],
                        dd.get("cut", "hole"), dd.get("cut_w"), dd.get("cut_d")) + ("|split%r" % (sorted(dd["split"].items()),) if dd.get("split") else "")
                    add(dkey, ("Divider %sx%s %s%s" % (M.fmt(dd["length"]), M.fmt(dd["height"]), dd["label"],
                                                      " (2 halves)" if dd.get("split") else "")).strip(),
                        "divider", (lambda dd=dd: run_ops(plans.divider_plan(dd))),
                        loose_pos(dd["length"], dd["height"]) + (0.0,), li, {"bin": b["id"], "loose": True})
            if gf and inc["baseplates"]:
                u = M.Doc.gf_units(b)
                p = {"units": u, "pads": (0.0, 0.0, 0.0, 0.0), "sx": u[0] * M.GF, "sy": u[1] * M.GF}
                pk = "plate|%r|%s" % (u, doc.d.get("gfPlateMagnets"))
                add(pk, "Baseplate %dx%d" % u, "plate",
                    (lambda p=p: run_ops(plans.plate_plan(p, bool(doc.d.get("gfPlateMagnets")), 6.5, 2.4))),
                    (b["x"] - M.GFGAP / 2, b["y"] - M.GFGAP / 2, z0), li, {"bin": b["id"]})
    return [parts[k] for k in order]


def solid_to_arrays(s):
    """manifold or (v, f) -> (verts float32 Nx3, faces uint32 Mx3)."""
    if s is None:
        return None
    if isinstance(s, tuple):
        return np.asarray(s[0], np.float32), np.asarray(s[1], np.uint32)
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
        except Exception as e:      # a bad op shouldn't take the app down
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
