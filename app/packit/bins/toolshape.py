"""Tool shapes: what a tool looks like from above and how its underside curves.

Every way of capturing a tool (a 3D scan, two photos, or caliper numbers typed
into a template) ends up as the same thing, a *tool shape*:

  outline   polygons of the tool seen from above, in mm
  bottom    height map of the tool's underside (z of the lowest surface at each spot)
  top       height map of its top surface

in the tool's own frame: long axis along X, footprint centred on (0, 0), lowest
point at z = 0. Shapes are plain JSON so they can be saved to the tool library
and copied into layout files. Pure Python + numpy (+ OpenCV for raster work).
"""

import base64
import copy
import hashlib
import json
import math
import uuid
import zlib

import numpy as np

try:
    import cv2
except Exception:          # pragma: no cover - the app ships OpenCV; this keeps imports working without it
    cv2 = None

FORMAT = 1
RES = 0.25            # mm per height-map cell when a shape is made
CUT_RES = 0.5         # mm per cell when a pocket is cut
EMPTY = 65535
GRABS = [("notches", "Finger notches on both sides"), ("end_a", "Finger dip at the left end"),
         ("end_b", "Finger dip at the right end"), ("none", "None")]
DEFAULTS = {"clearance": 0.6, "sinkPct": 50.0, "grab": "notches"}
FLOORS = [("scan", "Follow the underside"), ("flat", "Flat floor")]
CATEGORIES = ["Screwdrivers", "Pliers", "Wrenches", "Sockets and bits", "Hex keys", "Measuring", "Cutting",
              "Electrical", "Other"]


# ------------------------------------------------------------------ encoding
def encode_map(a):
    """float array (nan = no tool) -> compact text (zlib + base64 of 1/100 mm steps)."""
    q = np.where(np.isfinite(a), np.clip(np.round(np.nan_to_num(a) * 100.0), 0, EMPTY - 1), EMPTY).astype("<u2")
    return base64.b64encode(zlib.compress(q.tobytes(), 6)).decode("ascii")


def decode_map(s, nx, ny):
    q = np.frombuffer(zlib.decompress(base64.b64decode(s)), dtype="<u2").reshape(ny, nx)
    a = q.astype(np.float32) / 100.0
    a[q == EMPTY] = np.nan
    return a


def new_id():
    return "t-" + uuid.uuid4().hex[:10]


def shape_hash(shape):
    keys = ("bottom", "top", "outline", "nx", "ny", "x0", "y0", "res", "flat", "floor", "nounder")
    h = hashlib.sha1(json.dumps([shape.get(k) for k in keys], sort_keys=True).encode()).hexdigest()
    return h[:16]


_grid_cache = {}


def grids(shape):
    """(bottom, top, mask, x0, y0, res) as arrays, rows = y, cols = x. Cached per shape content."""
    k = shape_hash(shape)
    g = _grid_cache.get(k)
    if g is None:
        nx, ny = shape["nx"], shape["ny"]
        b = decode_map(shape["bottom"], nx, ny)
        t = decode_map(shape["top"], nx, ny)
        g = (b, t, np.isfinite(b), shape["x0"], shape["y0"], shape["res"])
        if len(_grid_cache) > 64:
            _grid_cache.clear()
        _grid_cache[k] = g
    return g


def size_of(shape):
    return tuple(shape.get("size") or (0.0, 0.0, 0.0))


def defaults(shape):
    d = dict(DEFAULTS)
    d.update(shape.get("defaults") or {})
    return d


# ------------------------------------------------------------------ raster helpers
def _need_cv2():
    if cv2 is None:
        raise RuntimeError("OpenCV isn't available, so tool shapes can't be made on this computer.")


def mask_outline(mask, x0, y0, res, simplify=0.12, holes=False):
    """Polygons (mm) around the True cells of a mask. Outer rings CCW, holes CW."""
    _need_cv2()
    m = np.ascontiguousarray(mask.astype(np.uint8)) * 255
    m = np.pad(m, 1)
    mode = cv2.RETR_CCOMP if holes else cv2.RETR_EXTERNAL
    cs, hier = cv2.findContours(m, mode, cv2.CHAIN_APPROX_NONE)
    out = []
    for i, c in enumerate(cs):
        if cv2.contourArea(c) < 4:
            continue
        c = cv2.approxPolyDP(c, max(0.5, simplify / res), True)
        if len(c) < 3:
            continue
        pts = [(x0 + (p[0][0] - 1) * res, y0 + (p[0][1] - 1) * res) for p in c]
        area = _area(pts)
        is_hole = holes and hier is not None and hier[0][i][3] >= 0
        if (area < 0) != is_hole:
            pts = pts[::-1]
        out.append(pts)
    return out


def _area(pts):
    a = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return a / 2


def rasterize(polys, x0, y0, nx, ny, res):
    """Polygons (mm, even-odd) -> boolean mask on the grid whose cell (0, 0) centre is (x0, y0)."""
    _need_cv2()
    img = np.zeros((ny, nx), np.uint8)
    pts = [np.round(np.array([((x - x0) / res, (y - y0) / res) for x, y in p]) * 16).astype(np.int32)
           for p in polys if len(p) >= 3]
    if pts:
        acc = np.zeros_like(img)
        for p in pts:
            one = np.zeros_like(img)
            cv2.fillPoly(one, [p], 1, cv2.LINE_8, 4)
            acc ^= one
        img = acc
    return img.astype(bool)


def fill_holes(mask):
    """Fill enclosed holes in a mask (keeps the outer shape)."""
    _need_cv2()
    m = np.pad(mask.astype(np.uint8), 1)
    flood = m.copy()
    h, w = flood.shape
    ff = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, ff, (0, 0), 1)
    holes = flood == 0
    return (m.astype(bool) | holes)[1:-1, 1:-1]


def _spread(a, valid, iters=400):
    """Fill invalid cells of `a` from the mean of valid neighbours, ring by ring."""
    a = a.copy()
    valid = valid.copy()
    for _ in range(iters):
        if valid.all():
            break
        s = np.zeros_like(a)
        n = np.zeros_like(a)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            sv = np.roll(np.roll(np.where(valid, a, 0.0), dy, 0), dx, 1)
            nv = np.roll(np.roll(valid.astype(np.float32), dy, 0), dx, 1)
            s += sv
            n += nv
        new = (~valid) & (n > 0)
        if not new.any():
            break
        a[new] = s[new] / n[new]
        valid = valid | new
    return a


# ------------------------------------------------------------------ assembling a shape
def from_maps(name, bottom, top, mask, x0, y0, res, source, outline=None, flat=False, category="Other",
              holes=False, extra=None, nounder=None):
    """Normalise height maps into a stored tool shape: crop, centre, lowest point at z = 0."""
    if not mask.any():
        raise ValueError("No tool was found.")
    ys, xs = np.nonzero(mask)
    j0, j1, i0, i1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    pad = 2
    j0, i0 = max(0, j0 - pad), max(0, i0 - pad)
    j1, i1 = min(mask.shape[0], j1 + pad), min(mask.shape[1], i1 + pad)
    mask = mask[j0:j1, i0:i1]
    bottom = np.where(mask, bottom[j0:j1, i0:i1], np.nan).astype(np.float32)
    top = np.where(mask, top[j0:j1, i0:i1], np.nan).astype(np.float32)
    if nounder is not None:
        # no underside caught here: the pocket goes straight down to the tool's lowest point
        nounder = nounder[j0:j1, i0:i1] & mask
        bottom = np.where(nounder, np.nanmin(bottom), bottom).astype(np.float32)
        if not nounder.any():
            nounder = None
    x0, y0 = x0 + i0 * res, y0 + j0 * res
    zmin = float(np.nanmin(bottom))
    bottom -= zmin
    top -= zmin
    top = np.where(mask, np.maximum(top, bottom), np.nan)
    if outline is None:
        outline = mask_outline(mask, x0 - res / 2, y0 - res / 2, res, holes=holes)
        outline = [[(x + res / 2, y + res / 2) for x, y in p] for p in outline]
    else:
        outline = [[(float(x), float(y)) for x, y in p] for p in outline]
    allp = [p for poly in outline for p in poly] or [(x0, y0)]
    bx0, bx1 = min(p[0] for p in allp), max(p[0] for p in allp)
    by0, by1 = min(p[1] for p in allp), max(p[1] for p in allp)
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    outline = [[(round(x - cx, 3), round(y - cy, 3)) for x, y in p] for p in outline]
    shape = {
        "kind": "bintool", "format": FORMAT, "id": new_id(), "name": name or "Tool", "category": category,
        "source": source, "res": float(res),
        "x0": round(float(x0 - cx), 4), "y0": round(float(y0 - cy), 4),
        "nx": int(mask.shape[1]), "ny": int(mask.shape[0]),
        "bottom": encode_map(bottom), "top": encode_map(top),
        "outline": outline, "flat": bool(flat),
        "size": [round(float(bx1 - bx0), 2), round(float(by1 - by0), 2), round(float(np.nanmax(top)), 2)],
        "defaults": dict(DEFAULTS),
    }
    if nounder is not None:
        shape["nounder"] = encode_map(np.where(mask, nounder.astype(np.float32), np.nan))
    if extra:
        shape.update(extra)
    return shape


def flat_shape(name, polys, thickness, source, category="Other", res=RES, holes=False):
    """A tool with a flat underside: an outline and one thickness."""
    allp = [p for poly in polys for p in poly]
    x0 = min(p[0] for p in allp) - 2 * res
    y0 = min(p[1] for p in allp) - 2 * res
    nx = int(math.ceil((max(p[0] for p in allp) - x0) / res)) + 3
    ny = int(math.ceil((max(p[1] for p in allp) - y0) / res)) + 3
    mask = rasterize(polys, x0, y0, nx, ny, res)
    if not holes:
        mask = fill_holes(mask)
    b = np.zeros(mask.shape, np.float32)
    t = np.full(mask.shape, float(thickness), np.float32)
    return from_maps(name, b, t, mask, x0, y0, res, source, outline=polys if holes else _outer_only(polys),
                     flat=True, category=category)


def _outer_only(polys):
    return [p for p in polys if _area(p) > 0] or polys


def resized(shape, k):
    """The same shape scaled by k in every direction (for 'check a size')."""
    b, t, m, x0, y0, res = grids(shape)
    s = copy.deepcopy(shape)
    s["res"] = res * k
    s["x0"], s["y0"] = x0 * k, y0 * k
    s["bottom"] = encode_map(np.where(m, b * k, np.nan))
    s["top"] = encode_map(np.where(m, t * k, np.nan))
    s["outline"] = [[(x * k, y * k) for x, y in p] for p in shape["outline"]]
    s["size"] = [v * k for v in shape["size"]]
    return s


def mirrored(polys):
    return [[(x, -y) for x, y in p[::-1]] for p in polys]


# ------------------------------------------------------------------ 3D scans
def _rot_between(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if np.linalg.norm(v) < 1e-9:
        if c > 0:
            return np.eye(3)
        p = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
        v = np.cross(a, p)
        v /= np.linalg.norm(v)
        return 2 * np.outer(v, v) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))


def rot_xyz(rx, ry, rz):
    a, b, c = (math.radians(v) for v in (rx, ry, rz))
    Rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    Ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    Rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


def long_axis_rotation(v):
    """Rotation about Z that lines the footprint's long axis up with X."""
    xy = v[:, :2] - v[:, :2].mean(axis=0)
    if len(xy) < 3:
        return np.eye(3)
    cov = np.cov(xy.T)
    w, vec = np.linalg.eigh(cov)
    ax = vec[:, int(np.argmax(w))]
    ang = -math.atan2(ax[1], ax[0])
    c, s = math.cos(ang), math.sin(ang)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def lay_flat(v, f):
    """Rotation that sets a scan down the way it would rest on a table: on the
    largest flat side of its convex hull that its centre of mass sits over, then
    turned so its long axis runs along X."""
    import manifold3d as m3d
    pts = np.asarray(v, np.float64)
    if len(pts) > 60000:
        pts = pts[np.random.default_rng(1).choice(len(pts), 60000, replace=False)]
    hull = m3d.Manifold.hull_points(pts.astype(np.float32))
    mesh = hull.to_mesh()
    hv = np.asarray(mesh.vert_properties, np.float64)[:, :3]
    hf = np.asarray(mesh.tri_verts, np.int64)
    tri = hv[hf]
    tris = np.asarray(v, np.float64)[np.asarray(f, np.int64)]
    ta = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1) / 2
    com = (tris.mean(axis=1) * ta[:, None]).sum(axis=0) / max(ta.sum(), 1e-9) if ta.sum() > 0 else pts.mean(axis=0)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(n, axis=1) / 2
    ok = area > 1e-9
    n[ok] /= (2 * area[ok])[:, None]
    groups = {}
    for k in np.nonzero(ok)[0]:
        key = tuple(np.round(n[k] * 40).astype(int)) + (int(round(float(np.dot(n[k], tri[k, 0])) * 2)),)
        g = groups.setdefault(key, {"n": np.zeros(3), "a": 0.0, "pts": []})
        g["n"] += n[k] * area[k]
        g["a"] += area[k]
        g["pts"].extend(tri[k])
    # of the sides it can rest on, take the one that puts its centre of mass lowest
    # (a screwdriver lies down rather than standing on its handle end)
    best, best_key = None, None
    for g in groups.values():
        nn = g["n"] / np.linalg.norm(g["n"])
        R = _rot_between(nn, np.array([0, 0, -1.0]))
        pr = np.array(g["pts"]) @ R.T
        c3 = com @ R.T
        if not _inside_hull2(c3[:2], pr[:, :2]):
            continue
        key = (round(float(c3[2] - pr[:, 2].min()), 1), -g["a"])
        if best_key is None or key < best_key:
            best, best_key = R, key
    if best is None:
        best = np.eye(3)
    v2 = np.asarray(v, np.float64) @ best.T
    return long_axis_rotation(v2) @ best


def _inside_hull2(p, pts):
    pts = np.unique(np.round(pts, 4), axis=0)
    if len(pts) < 3:
        return False
    if cv2 is not None:
        h = cv2.convexHull(pts.astype(np.float32))
        return cv2.pointPolygonTest(h, (float(p[0]), float(p[1])), False) >= 0
    return True


def sample_mesh(v, f, res=RES, max_points=4_000_000, under=False):
    """Bottom and top height maps of a mesh seen straight down.
    Returns (bottom, top, hit, x0, y0) with cell (0, 0) centred on (x0, y0). With under=True it also
    returns, last, the lowest point of each cell on faces that face down (nan where none do): the
    tool's underside as the scanner caught it."""
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    mn, mx = v.min(axis=0), v.max(axis=0)
    x0, y0 = mn[0] - 2 * res, mn[1] - 2 * res
    nx = int(math.ceil((mx[0] - x0) / res)) + 3
    ny = int(math.ceil((mx[1] - y0) / res)) + 3
    if nx * ny > 40_000_000:
        raise ValueError("That scan is too big (%.0f × %.0f mm). Is it in millimetres?" % (mx[0] - mn[0], mx[1] - mn[1]))
    bot = np.full(nx * ny, np.inf)
    top = np.full(nx * ny, -np.inf)
    dn = np.full(nx * ny, np.inf)
    tris = v[f]
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    # which way the faces point: volume measured from the bottom and from the top (each is right for a
    # closed scan; a missing bottom doesn't spoil the first, a missing top doesn't spoil the second)
    cz = tris[:, :, 2].mean(axis=1)
    v_lo = float(np.sum(nrm[:, 2] * (cz - mn[2])))
    v_hi = float(np.sum(nrm[:, 2] * (cz - mx[2])))
    out_sign = 1.0 if (v_lo if abs(v_lo) > abs(v_hi) else v_hi) >= 0 else -1.0
    faces_down = (out_sign * nrm[:, 2] < -0.08 * np.maximum(ln, 1e-12)) & (ln > 0)
    exy = np.stack([np.linalg.norm((tris[:, (k + 1) % 3] - tris[:, k])[:, :2], axis=1) for k in range(3)], axis=1)
    nsub = np.clip(np.ceil(exy.max(axis=1) / (res * 0.7)), 1, 600).astype(int)

    def splat(p, down=None):
        ix = np.floor((p[:, 0] - x0) / res + 0.5).astype(np.int64)
        iy = np.floor((p[:, 1] - y0) / res + 0.5).astype(np.int64)
        ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        idx = iy[ok] * nx + ix[ok]
        np.minimum.at(bot, idx, p[ok, 2])
        np.maximum.at(top, idx, p[ok, 2])
        if under and down is not None:
            d = down[ok]
            np.minimum.at(dn, idx[d], p[ok, 2][d])

    splat(v)
    for n in np.unique(nsub):
        sel = np.nonzero(nsub == n)[0]
        ij = np.array([(i, j) for i in range(n + 1) for j in range(n + 1 - i)], np.float64) / n
        w = np.stack([1 - ij[:, 0] - ij[:, 1], ij[:, 0], ij[:, 1]], axis=1)          # (P, 3)
        chunk = max(1, max_points // len(w))
        for s in range(0, len(sel), chunk):
            part = sel[s:s + chunk]
            t = tris[part]                                                           # (k, 3, 3)
            p = np.einsum("pc,kcd->kpd", w, t).reshape(-1, 3)
            splat(p, np.repeat(faces_down[part], len(w)) if under else None)
    hit = np.isfinite(bot).reshape(ny, nx)
    out = (np.where(hit, bot.reshape(ny, nx), np.nan), np.where(hit, top.reshape(ny, nx), np.nan), hit, x0, y0)
    if under:
        d2 = dn.reshape(ny, nx)
        out = out + (np.where(np.isfinite(d2), d2, np.nan),)
    return out


def shape_from_mesh(v, f, R=None, scale=1.0, name="Scanned tool", category="Other", res=RES, source=None,
                    keep_holes=False, flip=False):
    """A tool shape from a scan (open, holey scans are fine)."""
    _need_cv2()
    v = np.asarray(v, np.float64) * float(scale)
    if R is not None:
        v = v @ np.asarray(R).T
    if flip:
        v = v * np.array([1.0, -1.0, -1.0])
    v = v - np.array([0, 0, v[:, 2].min()])
    bot, top, hit, x0, y0, dn = sample_mesh(v, f, res, under=True)
    k = max(3, int(round(1.0 / res)) | 1)
    # pad first: OpenCV's closing treats the image edge as solid and would grow the tool there
    closed = cv2.morphologyEx(np.pad(hit.astype(np.uint8), k), cv2.MORPH_CLOSE,
                              np.ones((k, k), np.uint8))[k:-k, k:-k].astype(bool)
    mask = closed if keep_holes else fill_holes(closed)
    # keep only pieces big enough to matter (drops stray scan specks)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n > 2:
        big = stats[1:, cv2.CC_STAT_AREA].max()
        keep = np.zeros(n, bool)
        keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= max(20, big * 0.02)
        mask = keep[lab]
    nounder = _no_underside(bot, dn, hit, mask)
    if nounder is not None:
        # the underside as caught (faces that face down); straight down to the floor where none was
        bot = np.where(np.isfinite(dn), dn, bot)
    bot = _spread(np.nan_to_num(bot, nan=0.0), hit & mask)
    top = _spread(np.nan_to_num(top, nan=0.0), hit & mask)
    src = dict(source or {"type": "scan"})
    # each sample lands in its nearest cell, so the cell centres on the rim sit on the true edge
    outline = mask_outline(mask, x0, y0, res, holes=keep_holes)
    return from_maps(name, bot, top, mask, x0, y0, res, src, category=category, holes=keep_holes,
                     outline=outline or None, nounder=nounder, extra={"underChecked": True})


def _no_underside(bot, dn, hit, mask):
    """Cells of the footprint where the scan has no face looking down (it's open at the bottom
    there), or None when the scan caught the underside all over. Faces are taken to point out of
    the tool, as scanning apps save them; a scan whose faces all point down is a scan of just the
    underside, and that's what PackIT reads, so it counts as caught."""
    has = np.isfinite(dn) & hit
    miss = mask & hit & ~has
    if miss.any():
        k = np.ones((3, 3), np.uint8)
        miss = cv2.morphologyEx(miss.astype(np.uint8), cv2.MORPH_OPEN, k).astype(bool)
    if miss.sum() < max(8, 0.005 * mask.sum()):
        return None
    # cells inside the outline the scan didn't reach take after the nearest cell it did
    miss = _nearest(miss.astype(np.float64), hit & mask) > 0.5
    return miss & mask


def _offset(polys, d):
    if not polys:
        return polys
    import manifold3d as m3d
    cs = m3d.CrossSection(polys, m3d.FillRule.EvenOdd).offset(d, m3d.JoinType.Round).simplify(0.02)
    return [[(float(x), float(y)) for x, y in ring] for ring in cs.to_polygons()]


# ------------------------------------------------------------------ profiles (photos and templates)
def from_stations(name, st, source, category="Other", res=RES, mask=None, mask_x0=None, mask_y0=None, outline=None):
    """Stations along the tool's length: dicts with x, yc (centre line), hw (half width),
    zlo/zhi (underside/top height) and round (oval cross-section instead of a box).
    With a mask (from a photo) the outline comes from the mask and only heights come
    from the stations."""
    st = sorted(st, key=lambda s: s["x"])
    xs = np.array([s["x"] for s in st], float)
    from_st = mask is None
    if mask is None:
        y_lo = min(s["yc"] - s["hw"] for s in st)
        y_hi = max(s["yc"] + s["hw"] for s in st)
        x0, y0 = xs[0] - 2 * res, y_lo - 2 * res
        nx = int(math.ceil((xs[-1] - x0) / res)) + 3
        ny = int(math.ceil((y_hi - y0) / res)) + 3
    else:
        x0, y0 = mask_x0, mask_y0
        ny, nx = mask.shape
    gx = x0 + np.arange(nx) * res
    gy = y0 + np.arange(ny) * res
    col = lambda key: np.interp(gx, xs, np.array([s[key] for s in st], float))
    yc, hw, zlo, zhi = col("yc"), col("hw"), col("zlo"), col("zhi")
    rnd = np.array([st[int(np.argmin(np.abs(xs - x)))].get("round", False) for x in gx])
    inside_x = (gx >= xs[0] - 1e-9) & (gx <= xs[-1] + 1e-9)
    Y = gy[:, None]
    if mask is None:
        mask = (np.abs(Y - yc[None, :]) <= hw[None, :] + 1e-9) & inside_x[None, :] & (hw[None, :] > 0)
    else:
        # half widths and centre lines from the photo's outline, column by column
        cols = mask.any(axis=0)
        ylo_m = np.where(cols, y0 + np.argmax(mask, axis=0) * res, np.nan)
        yhi_m = np.where(cols, y0 + (ny - 1 - np.argmax(mask[::-1], axis=0)) * res, np.nan)
        yc = np.where(cols, (ylo_m + yhi_m) / 2, yc)
        hw = np.where(cols, np.maximum((yhi_m - ylo_m) / 2, res), hw)
    u = np.clip((Y - yc[None, :]) / np.maximum(hw[None, :], 1e-6), -1, 1)
    s = np.sqrt(np.maximum(0.0, 1 - u * u))
    zc, a = (zlo + zhi) / 2, (zhi - zlo) / 2
    bot = np.where(rnd[None, :], zc[None, :] - a[None, :] * s, zlo[None, :])
    top = np.where(rnd[None, :], zc[None, :] + a[None, :] * s, zhi[None, :])
    flat = bool(np.allclose(zlo, zlo[0]) and not rnd.any())
    if from_st:
        # exact outline straight from the numbers, not from the raster
        outline = [[(s["x"], s["yc"] - s["hw"]) for s in st] + [(s["x"], s["yc"] + s["hw"]) for s in st[::-1]]]
        if _area(outline[0]) < 0:
            outline = [outline[0][::-1]]
    return from_maps(name, bot.astype(np.float32), top.astype(np.float32), mask, x0, y0, res, source,
                     flat=flat, category=category, outline=outline)


def _ease(a, b, t):
    t = min(1.0, max(0.0, t))
    return a + (b - a) * (0.5 - 0.5 * math.cos(math.pi * t))


def _revolve(segs, step=1.0):
    """[(x_start, x_end, r_start, r_end, kind)] -> stations on a common axis (tool lies on its fattest part)."""
    pts = []
    for x_a, x_b, r_a, r_b, kind in segs:
        n = max(1, int(math.ceil((x_b - x_a) / step)))
        for k in range(n + 1):
            t = k / n
            r = _ease(r_a, r_b, t) if kind == "ease" else r_a + (r_b - r_a) * t
            pts.append((x_a + (x_b - x_a) * t, max(0.2, r)))
    R = max(r for _, r in pts)
    return [{"x": x, "yc": 0.0, "hw": r, "zlo": R - r, "zhi": R + r, "round": True} for x, r in pts]


def _handle(x, d_front, d_max, d_end, L):
    return [(x, x + 0.65 * L, d_front / 2, d_max / 2, "ease"),
            (x + 0.65 * L, x + L - 3, d_max / 2, d_end / 2, "ease"),
            (x + L - 3, x + L, d_end / 2, d_end / 2 * 0.75, "ease")]


def _t_screwdriver(p):
    tip, sd, sl = p["tip_w"], p["shaft_d"], p["shaft_l"]
    segs = [(0, min(10, sl / 3), max(tip, sd) / 2, sd / 2, "ease"), (min(10, sl / 3), sl, sd / 2, sd / 2, "line")]
    segs += _handle(sl, p["handle_front_d"], p["handle_d"], p["handle_end_d"], p["handle_l"])
    return _revolve(segs)


def _t_nutdriver(p):
    sk, skl, sd, sl = p["socket_d"], p["socket_l"], p["shaft_d"], p["shaft_l"]
    segs = [(0, skl, sk / 2, sk / 2, "line"), (skl, skl + 4, sk / 2, sd / 2, "ease"), (skl + 4, sl, sd / 2, sd / 2, "line")]
    segs += _handle(sl, p["handle_front_d"], p["handle_d"], p["handle_end_d"], p["handle_l"])
    return _revolve(segs)


def _t_socket(p):
    L, d1, d2 = p["length"], p["drive_d"], p["nut_d"]
    a = min(L * 0.45, L - 1)
    return _revolve([(0, a, d1 / 2, d1 / 2, "line"), (a, a + 2, d1 / 2, d2 / 2, "ease"), (a + 2, L, d2 / 2, d2 / 2, "line")])


def _t_bit(p):
    return _revolve([(0, p["length"], p["d"] / 2, p["d"] / 2, "line")], step=2.0)


def _t_pen(p):
    L, d = p["length"], p["d"]
    return _revolve([(0, 6, d * 0.2, d / 2, "ease"), (6, L - 2, d / 2, d / 2, "line"), (L - 2, L, d / 2, d * 0.42, "ease")])


def _t_chisel(p):
    bw, bt, bl, hd, hl = p["blade_w"], p["blade_t"], p["blade_l"], p["handle_d"], p["handle_l"]
    R = hd / 2
    st = [{"x": x, "yc": 0.0, "hw": bw / 2, "zlo": R - bt / 2, "zhi": R + bt / 2, "round": False}
          for x in np.linspace(0, bl, max(2, int(bl // 4)))]
    st += [s for s in _revolve(_handle(bl, min(hd, max(bw, bt) + 4), hd, hd * 0.9, hl)) if s["x"] > bl + 1e-6]
    for s in st:
        if s["round"]:
            r = s["hw"]
            s.update(zlo=R - r, zhi=R + r)
    return st


def _circle(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def _rrect(x0, y0, x1, y1, r, n=8):
    r = max(0.0, min(r, (x1 - x0) / 2 - 1e-3, (y1 - y0) / 2 - 1e-3))
    if r <= 1e-6:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(n + 1):
            a = math.radians(a0 + 90 * k / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _union(polys):
    import manifold3d as m3d
    cs = m3d.CrossSection.batch_boolean([m3d.CrossSection([p], m3d.FillRule.Positive) for p in polys], m3d.OpType.Add)
    return [[(float(x), float(y)) for x, y in ring] for ring in cs.to_polygons()]


def _t_hexkey(p):
    s, la, sa = p["size"], p["long_arm"], p["short_arm"]
    w = s * 2 / math.sqrt(3)                 # lying on a flat side, it looks as wide as its corners
    return _union([_rrect(0, 0, la, w, w * 0.2), _rrect(0, 0, w, sa, w * 0.2)]), s


def _t_wrench(p):
    L, hw, bd, sw, t = p["length"], p["open_w"], p["box_d"], p["shank_w"], p["thickness"]
    open_r = hw / 2
    shapes = [_rrect(open_r, -sw / 2, L - bd / 2, sw / 2, sw / 2), _circle(open_r, 0, open_r), _circle(L - bd / 2, 0, bd / 2)]
    return _union(shapes), t


def _t_flat(p):
    return [_rrect(0, 0, p["length"], p["width"], p["radius"])], p["thickness"]


TEMPLATES = {
    "screwdriver": {"label": "Screwdriver", "category": "Screwdrivers", "kind": "round", "build": _t_screwdriver,
                    "params": [("tip_w", "Tip width", 6.0), ("shaft_d", "Shaft diameter", 6.0),
                               ("shaft_l", "Shaft length (tip to handle)", 100.0),
                               ("handle_front_d", "Handle diameter at the front", 22.0),
                               ("handle_d", "Handle diameter, widest", 32.0), ("handle_end_d", "Handle diameter at the end", 27.0),
                               ("handle_l", "Handle length", 100.0)]},
    "nutdriver": {"label": "Nut driver", "category": "Screwdrivers", "kind": "round", "build": _t_nutdriver,
                  "params": [("socket_d", "Socket diameter", 13.0), ("socket_l", "Socket length", 25.0),
                             ("shaft_d", "Shaft diameter", 9.0), ("shaft_l", "Shaft length (tip to handle)", 90.0),
                             ("handle_front_d", "Handle diameter at the front", 22.0),
                             ("handle_d", "Handle diameter, widest", 32.0), ("handle_end_d", "Handle diameter at the end", 27.0),
                             ("handle_l", "Handle length", 100.0)]},
    "socket": {"label": "Socket", "category": "Sockets and bits", "kind": "round", "build": _t_socket,
               "params": [("length", "Length", 25.0), ("drive_d", "Diameter at the drive end", 17.0),
                          ("nut_d", "Diameter at the nut end", 16.0)]},
    "bit": {"label": "Bit or drill", "category": "Sockets and bits", "kind": "round", "build": _t_bit,
            "params": [("d", "Diameter (across corners for hex)", 7.2), ("length", "Length", 50.0)]},
    "pen": {"label": "Pen or marker", "category": "Other", "kind": "round", "build": _t_pen,
            "params": [("d", "Diameter", 11.0), ("length", "Length", 140.0)]},
    "chisel": {"label": "Chisel", "category": "Cutting", "kind": "round", "build": _t_chisel,
               "params": [("blade_w", "Blade width", 20.0), ("blade_t", "Blade thickness", 5.0),
                          ("blade_l", "Blade length", 100.0), ("handle_d", "Handle diameter", 30.0),
                          ("handle_l", "Handle length", 110.0)]},
    "hexkey": {"label": "Hex key (L-shaped)", "category": "Hex keys", "kind": "flat", "build": _t_hexkey,
               "params": [("size", "Size across flats", 5.0), ("long_arm", "Long arm", 100.0),
                          ("short_arm", "Short arm", 30.0)]},
    "wrench": {"label": "Combination wrench", "category": "Wrenches", "kind": "flat", "build": _t_wrench,
               "params": [("length", "Overall length", 150.0), ("open_w", "Open-end head width", 30.0),
                          ("box_d", "Box-end head diameter", 26.0), ("shank_w", "Shank width", 13.0),
                          ("thickness", "Thickness (thickest part)", 8.0)]},
    "flat": {"label": "Flat tool (rectangle)", "category": "Measuring", "kind": "flat", "build": _t_flat,
             "params": [("length", "Length", 150.0), ("width", "Width", 30.0), ("thickness", "Thickness", 3.0),
                        ("radius", "Corner radius", 3.0)]},
}


def template_defaults(key):
    return {k: v for k, _, v in TEMPLATES[key]["params"]}


def check_params(key, params):
    """Problems with typed template numbers, as sentences (empty list = fine)."""
    t = TEMPLATES[key]
    out = []
    for k, lab, _ in t["params"]:
        v = params.get(k)
        if v is None or not (v > 0):
            out.append("%s must be more than 0." % lab)
    if out:
        return out
    if key in ("screwdriver", "nutdriver") and params["handle_d"] < params["handle_front_d"] * 0.5:
        out.append("The widest handle diameter looks smaller than the front of the handle.")
    if key == "nutdriver" and params["socket_l"] >= params["shaft_l"]:
        out.append("The shaft length is measured from the tip, so it must be longer than the socket.")
    if key == "chisel" and params["blade_t"] > params["handle_d"]:
        out.append("The blade is thicker than the handle; check the numbers.")
    if key == "wrench" and params["length"] < params["open_w"] + params["box_d"]:
        out.append("The wrench is shorter than its two heads together.")
    return out


def shape_from_template(key, params, name=None, category=None):
    t = TEMPLATES[key]
    p = template_defaults(key)
    p.update({k: float(v) for k, v in params.items() if v is not None})
    src = {"type": "template", "template": key, "params": p}
    name = name or t["label"]
    cat = category or t["category"]
    if t["kind"] == "round":
        return from_stations(name, t["build"](p), src, category=cat)
    polys, thick = t["build"](p)
    return flat_shape(name, polys, thick, src, category=cat)


def template_profile(key, params):
    """Side-view polygon (x, z) of a template, for the preview drawing."""
    t = TEMPLATES[key]
    p = template_defaults(key)
    p.update({k: float(v) for k, v in params.items() if v is not None})
    if t["kind"] == "round":
        st = t["build"](p)
        return [(s["x"], s["zlo"]) for s in st] + [(s["x"], s["zhi"]) for s in st[::-1]]
    polys, thick = t["build"](p)
    xs = [x for poly in polys for x, _ in poly]
    return [(min(xs), 0), (max(xs), 0), (max(xs), thick), (min(xs), thick)]


# ------------------------------------------------------------------ the pocket floor under a scan
# A scanner rarely sees the side a tool rests on. Seen from above, a scan that's open at the bottom
# has only its top surface over most of its footprint, so "the lowest surface" there is the top, and
# a pocket that followed it would leave an island of material where the tool needs to go.
SINGLE_GAP = 0.5      # mm: closer than this (plus what the slope accounts for), top and bottom are one surface


def _nearest(values, src):
    """Each cell's value taken from the nearest cell where src is True."""
    _need_cv2()
    if src.all():
        return values.copy()
    _, lab = cv2.distanceTransformWithLabels((~src).astype(np.uint8), cv2.DIST_L2, 5,
                                             labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros(int(lab.max()) + 1, np.float64)
    table[lab[src]] = values[src]
    return table[lab]


def missing_underside(b, t, m, res):
    """Cells of a scan where the scanner caught the tool's top but not what's under it.

    Where only one surface was caught (bottom and top the same), that surface is either the
    underside (a scan of just the underside, or a hole in the top) or the top (a scan that's
    open at the bottom). It's the top when it sits up near the tops of the nearest spots that
    do have both surfaces, such as the scanned sides of the tool."""
    if not m.any():
        return np.zeros_like(m)
    tt = _nearest(np.where(m, t, 0.0).astype(np.float64), m)       # no cliff at the edge of the footprint
    gy, gx = np.gradient(tt, res)
    slope = np.hypot(gx, gy)
    thick = np.where(m, t - b, 0.0)
    two = m & (thick > SINGLE_GAP + res * np.minimum(slope, 50.0))
    single = m & ~two
    if two.sum() < max(12, 0.02 * m.sum()):
        return np.zeros_like(m)          # one sheet: it's the underside (PackIT's open-top scans)
    top_n = _nearest(np.where(two, t, 0.0), two)
    bot_n = _nearest(np.where(two, b, 0.0), two)
    gap = top_n - bot_n
    z = np.where(m, t, 0.0)
    miss = single & (gap > 2.0) & (z > bot_n + 0.6 * gap)
    if miss.any():
        k = np.ones((3, 3), np.uint8)
        miss = cv2.morphologyEx(miss.astype(np.uint8), cv2.MORPH_OPEN, k).astype(bool) & m
    return miss


def floor_mode(shape):
    if shape.get("flat") or shape.get("floor") == "flat":
        return "flat"
    return "scan"


def _is_scan(shape):
    src = shape.get("source") or {}
    return src.get("type", "scan") == "scan" and not src.get("round")


_floor_cache = {}


def floor_map(shape):
    """(underside map for cutting, missing mask) at the shape's own resolution. The underside is
    the scan's where it caught one, and the tool's lowest point (z = 0) where it didn't, so the
    pocket goes straight down to its floor there. With a flat floor it's z = 0 everywhere."""
    b, t, m, x0, y0, res = grids(shape)
    key = (shape_hash(shape), floor_mode(shape))
    hit = _floor_cache.get(key)
    if hit is not None:
        return hit
    if floor_mode(shape) == "flat":
        miss = m.copy()
    elif shape.get("nounder"):
        miss = (decode_map(shape["nounder"], shape["nx"], shape["ny"]) > 0.5) & m
    elif _is_scan(shape) and not shape.get("underChecked"):
        # saved before PackIT looked for this: guess from the height maps. When much of the tool has no
        # underside it was scanned open at the bottom, and the walls the scanner caught can't be told
        # from an underside, so the whole pocket goes straight down.
        miss = missing_underside(b, t, m, res)
        if miss.sum() > 0.3 * m.sum():
            miss = m.copy()
    else:
        miss = np.zeros_like(m)
    fb = np.where(miss, 0.0, b).astype(np.float32)
    if floor_mode(shape) != "flat" and _is_scan(shape):
        fb, miss = clean_floor(fb, miss, m, res)
    fb[~m] = np.nan
    if len(_floor_cache) > 64:
        _floor_cache.clear()
    _floor_cache[key] = (fb, miss)
    return fb, miss


# Spikes on the pocket walls. Round the edge of a scan, the scanner caught the tool's sides, and
# scan noise there (faces tilted a little downward, ragged bottom edges, bumps) reads as underside,
# so the floor stood up in thin pillars and ledges against the wall. Two clean-ups, each of which only
# ever lowers the floor (the pocket gets roomier, never tighter):
RIM_BAND = 8.0        # mm: next to a straight-down floor, the floor this close to the wall can't stand above it
SPIKE_WIDTH = 3.0     # mm: bits of floor standing up narrower than this are taken off anywhere


def _grey_open(a, r_cells):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r_cells + 1, 2 * r_cells + 1))
    p = 2 * r_cells + 2
    a = np.pad(a.astype(np.float32), p, mode="edge")
    return cv2.dilate(cv2.erode(a, k), k)[p:-p, p:-p]


def clean_floor(fb, miss, m, res, band=RIM_BAND, width=SPIKE_WIDTH):
    """The scan's pocket floor with the spikes round its wall taken off (see RIM_BAND).

    Where the floor just inside the rim goes straight down (no underside caught), the floor in the
    rim band is held down to it: that band is where the scanner saw the tool's sides, not its
    underside. Then any bit of floor standing up narrower than `width` is cut away. Returns
    (floor, straight-down mask); rim cells held down to a straight-down floor count as straight down."""
    _need_cv2()
    if not m.any():
        return fb, miss
    fb = np.where(m, fb, 0.0).astype(np.float32)
    miss = miss.copy()
    d = cv2.distanceTransform(np.pad(m.astype(np.uint8), 1), cv2.DIST_L2, 5)[1:-1, 1:-1] * res
    inner = m & (d > band)
    if miss.any() and inner.any():
        ref = _nearest(fb.astype(np.float64), inner)
        ref_miss = _nearest(miss.astype(np.float64), inner) > 0.5
        rim = m & ~inner & ref_miss
        low = rim & (fb > ref)
        fb = np.where(low, ref, fb).astype(np.float32)
        miss |= low & (fb <= 0.0)
    # outside the footprint the floor carries on as it is at the edge, so the edge itself isn't pulled down
    r = max(1, int(round(width / 2 / res)))
    ext = _nearest(fb.astype(np.float64), m)
    fb = np.where(m, np.minimum(fb, _grey_open(ext, r)), 0.0).astype(np.float32)
    return fb, miss & m


def open_bottom_share(shape):
    """How much of the footprint (0 to 1) had no underside in the scan."""
    _, miss = floor_map(dict(shape, floor="scan"))
    m = grids(shape)[2]
    return float(miss.sum()) / max(1, int(m.sum()))


# ------------------------------------------------------------------ editing a cutout
# Edits are kept with the shape and always made again from the shape as it first came in
# ("base"), so they can be changed or undone later. Paint strokes are in the base's frame.
EDIT_DEFAULTS = {"floor": "scan", "fill": 0.0, "smooth": 0.0, "straighten": 0.0, "biggest": False, "paint": []}
_BASE_KEYS = ("bottom", "top", "nx", "ny", "x0", "y0", "res", "outline", "flat", "nounder")


def base_of(shape):
    base = shape.get("base")
    if base:
        return base
    return {k: copy.deepcopy(shape.get(k)) for k in _BASE_KEYS}


def edits_of(shape):
    e = copy.deepcopy(EDIT_DEFAULTS)
    e.update(copy.deepcopy(shape.get("edits") or {}))
    if "edits" not in shape and shape.get("floor"):
        e["floor"] = shape["floor"]
    return e


def _disk(r_cells):
    n = max(1, int(round(r_cells)))
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * n + 1, 2 * n + 1))


def _stroke_mask(stroke, x0, y0, nx, ny, res):
    img = np.zeros((ny, nx), np.uint8)
    r = max(1, int(round(float(stroke["r"]) / res)))
    pts = [(int(round((x - x0) / res)), int(round((y - y0) / res))) for x, y in stroke["pts"]]
    if len(pts) == 1:
        cv2.circle(img, pts[0], r, 1, -1)
    for a, c in zip(pts, pts[1:]):
        cv2.line(img, a, c, 1, 2 * r + 1)
        cv2.circle(img, c, r, 1, -1)
    if pts:
        cv2.circle(img, pts[0], r, 1, -1)
    return img.astype(bool)


def edited(shape, edits):
    """The shape with its cutout edited (see EDIT_DEFAULTS):

      floor       "scan" or "flat" (see floor_map)
      fill        mm: close gaps and dents in the outline up to about this wide
      smooth      mm: round off ragged edges and spikes
      straighten  mm: let the outline stray this far to make long straight runs
      biggest     keep only the largest piece (drops stray bits of scan)
      paint       [{"op": "add" | "erase", "r": brush radius mm, "pts": [(x, y), ...]}] in the base frame
    """
    _need_cv2()
    e = copy.deepcopy(EDIT_DEFAULTS)
    e.update(edits or {})
    base = base_of(shape)
    res = float(base["res"])
    nx, ny = int(base["nx"]), int(base["ny"])
    b0 = decode_map(base["bottom"], nx, ny)
    t0 = decode_map(base["top"], nx, ny)
    m0 = np.isfinite(b0)
    x0, y0 = float(base["x0"]), float(base["y0"])
    # room round the edge for painting outward and for filling
    xs = [x0, x0 + (nx - 1) * res]
    ys = [y0, y0 + (ny - 1) * res]
    for st in e["paint"]:
        if st.get("op") == "add":
            for x, y in st["pts"]:
                xs += [x - st["r"], x + st["r"]]
                ys += [y - st["r"], y + st["r"]]
    margin = max(2.0, float(e["fill"]), float(e["smooth"])) + 2 * res
    gx0 = min(xs) - margin
    gy0 = min(ys) - margin
    i_off = int(round((x0 - gx0) / res))
    j_off = int(round((y0 - gy0) / res))
    gx0, gy0 = x0 - i_off * res, y0 - j_off * res
    NX = int(math.ceil((max(xs) + margin - gx0) / res)) + 1
    NY = int(math.ceil((max(ys) + margin - gy0) / res)) + 1
    b = np.full((NY, NX), np.nan, np.float32)
    t = np.full((NY, NX), np.nan, np.float32)
    b[j_off:j_off + ny, i_off:i_off + nx] = b0
    t[j_off:j_off + ny, i_off:i_off + nx] = t0
    known = np.isfinite(b)
    mask = known.copy()
    nounder = None
    if base.get("nounder"):
        nounder = np.zeros((NY, NX), bool)
        nounder[j_off:j_off + ny, i_off:i_off + nx] = decode_map(base["nounder"], nx, ny) > 0.5
    holes = any(_area(p) < 0 for p in base["outline"] if len(p) >= 3)

    for st in e["paint"]:
        sm = _stroke_mask(st, gx0, gy0, NX, NY, res)
        if st.get("op") == "erase":
            mask &= ~sm
        else:
            mask |= sm
    if e["fill"] > 0:
        k = _disk(e["fill"] / 2 / res)
        pad = k.shape[0]
        mask = cv2.morphologyEx(np.pad(mask.astype(np.uint8), pad), cv2.MORPH_CLOSE, k)[pad:-pad, pad:-pad].astype(bool)
        if not holes:
            mask = fill_holes(mask)
    if e["smooth"] > 0:
        sig = e["smooth"] / res / 2
        blur = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sig)
        mask = blur >= 0.5
    if e["biggest"] and mask.any():
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        if n > 2:
            mask = lab == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if not mask.any():
        raise ValueError("That would erase the whole tool.")
    # heights where the outline grew: the top from the nearest part of the tool, the underside on the floor
    if (mask & ~known).any():
        tn = _nearest(np.nan_to_num(t, nan=0.0).astype(np.float64), known)
        t = np.where(known, t, tn).astype(np.float32)
        b = np.where(known, b, 0.0).astype(np.float32)
        if nounder is not None:
            nounder |= mask & ~known
    simplify = max(0.12, float(e["straighten"]))
    outline = mask_outline(mask, gx0, gy0, res, simplify=simplify, holes=holes)
    allp = [p for poly in outline for p in poly]
    shift = [(min(p[0] for p in allp) + max(p[0] for p in allp)) / 2,
             (min(p[1] for p in allp) + max(p[1] for p in allp)) / 2] if allp else [0.0, 0.0]
    out = from_maps(shape.get("name"), np.nan_to_num(b), np.nan_to_num(t), mask, gx0, gy0, res,
                    copy.deepcopy(shape.get("source") or {"type": "scan"}), outline=outline or None,
                    flat=bool(base.get("flat")), category=shape.get("category", "Other"), holes=holes,
                    nounder=nounder)
    for k in ("id", "name", "category", "defaults", "underChecked"):
        if k in shape:
            out[k] = copy.deepcopy(shape[k])
    out["base"] = base
    out["baseShift"] = [round(shift[0], 4), round(shift[1], 4)]   # where the base frame's (0, 0) moved to
    out["edits"] = e
    out["floor"] = e["floor"]
    return out


def is_edited(shape):
    e = edits_of(shape)
    return e != EDIT_DEFAULTS


def reset_edits(shape):
    """The shape as it first came in."""
    if not shape.get("base"):
        s = copy.deepcopy(shape)
        s.pop("edits", None)
        s.pop("floor", None)
        return s
    s = copy.deepcopy(shape)
    s.update(copy.deepcopy(shape["base"]))
    b, t, m, *_ = grids(s)
    s["size"][2] = round(float(np.nanmax(t)), 2) if m.any() else s["size"][2]
    pts = [p for poly in s["outline"] for p in poly]
    if pts:
        s["size"][0] = round(max(p[0] for p in pts) - min(p[0] for p in pts), 2)
        s["size"][1] = round(max(p[1] for p in pts) - min(p[1] for p in pts), 2)
    for k in ("base", "edits", "floor", "baseShift"):
        s.pop(k, None)
    return s


def base_shift(shape):
    """Where the base frame's origin sits in the shape's frame, negated: shape = base - shift."""
    return tuple(shape.get("baseShift") or (0.0, 0.0))


def keep_in_place(t, old, new):
    """Move a placed tool (tray entry) so a re-centred edit of its shape stays where it was."""
    (ox, oy), (nx_, ny_) = base_shift(old), base_shift(new)
    dx, dy = nx_ - ox, ny_ - oy
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return
    if t.get("mirror"):
        dy = -dy
    a = math.radians(float(t.get("rot") or 0))
    t["x"] = float(t["x"]) + dx * math.cos(a) - dy * math.sin(a)
    t["y"] = float(t["y"]) + dx * math.sin(a) + dy * math.cos(a)


# ------------------------------------------------------------------ cutting helpers
def cut_grids(shape, res=CUT_RES):
    """Bottom map resampled for cutting (min-pooled so nothing is lost), plus its mask. Where a scan
    caught no underside the pocket goes straight down (see floor_map)."""
    _, t, m, x0, y0, r0 = grids(shape)
    b, _ = floor_map(shape)
    k = max(1, int(round(res / r0)))
    if k == 1:
        return b, m, x0, y0, r0
    ny, nx = b.shape
    py, px = (-ny) % k, (-nx) % k
    bb = np.pad(np.where(m, b, np.inf), ((0, py), (0, px)), constant_values=np.inf)
    bb = bb.reshape(bb.shape[0] // k, k, bb.shape[1] // k, k).min(axis=(1, 3))
    mm = np.isfinite(bb)
    # cell centres of the pooled grid
    return np.where(mm, bb, np.nan), mm, x0 + (k - 1) * r0 / 2, y0 + (k - 1) * r0 / 2, r0 * k


def ball_lower(b, m, res, r):
    """Lower the underside map by a ball of radius r (an even gap all round the tool's underside),
    and carry values outward beyond the mask so the floor meets the pocket wall cleanly."""
    a = np.where(m, b, np.inf)
    out = a.copy()
    n = int(math.ceil(r / res))
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            d = math.hypot(dx * res, dy * res)
            if d > r + 1e-9:
                continue
            drop = math.sqrt(max(0.0, r * r - d * d))
            sh = np.full_like(a, np.inf)
            ys = slice(max(0, dy), a.shape[0] + min(0, dy))
            yd = slice(max(0, -dy), a.shape[0] + min(0, -dy))
            xs = slice(max(0, dx), a.shape[1] + min(0, dx))
            xd = slice(max(0, -dx), a.shape[1] + min(0, -dx))
            sh[ys, xs] = a[yd, xd]
            out = np.minimum(out, sh - drop)
    valid = np.isfinite(out)
    filled = _spread(np.where(valid, out, 0.0), valid, iters=8)
    return filled, valid


# ------------------------------------------------------------------ files and SVG
def save_text(shape):
    return json.dumps(shape, indent=0)


def load_text(text):
    s = json.loads(text)
    if not isinstance(s, dict) or s.get("kind") != "bintool":
        raise ValueError("This isn't a PackIT tool file.")
    for k in ("bottom", "top", "nx", "ny", "x0", "y0", "res", "outline"):
        if k not in s:
            raise ValueError("The tool file is missing its %s." % k)
    s.setdefault("defaults", dict(DEFAULTS))
    s.setdefault("category", "Other")
    s.setdefault("flat", False)
    return s


def svg(items, size=None, title="PackIT outlines"):
    """SVG in millimetres. items: [(polys, stroke)] in mm, y up. size: (w, d) of a frame drawn
    as a rectangle (a bin), or None to fit the outlines."""
    allp = [p for polys, _ in items for poly in polys for p in poly]
    if size:
        x0, y0, x1, y1 = 0.0, 0.0, size[0], size[1]
    else:
        x0, x1 = min(p[0] for p in allp) - 2, max(p[0] for p in allp) + 2
        y0, y1 = min(p[1] for p in allp) - 2, max(p[1] for p in allp) + 2
    W, H = x1 - x0, y1 - y0
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%.3fmm" height="%.3fmm" viewBox="0 0 %.3f %.3f">' % (W, H, W, H),
           "<title>%s</title>" % _esc(title)]
    if size:
        out.append('<rect x="0" y="0" width="%.3f" height="%.3f" fill="none" stroke="#888" stroke-width="0.2"/>' % (W, H))
    for polys, stroke in items:
        d = []
        for poly in polys:
            d.append("M" + " L".join("%.3f %.3f" % (x - x0, y1 - y) for x, y in poly) + " Z")
        out.append('<path d="%s" fill="none" stroke="%s" stroke-width="0.25" fill-rule="evenodd"/>' % (" ".join(d), stroke))
    out.append("</svg>")
    return "\n".join(out)


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
