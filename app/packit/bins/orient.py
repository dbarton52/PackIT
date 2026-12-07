"""Setting a 3D scan the right way round.

A scan comes out of the scanner's software pointing any old way. These helpers let
the person click a face of the scan, fit a flat plane there, and say which way that
face points (the striking end points right, the flat of the grip points up...).
For round tools they also find the tool's long axis, measure its radius all along
it, and rebuild a clean round tool from that, which fills in an underside the
scanner never saw.

The frame is PackIT's: X along the tool's length, Y across it, Z up, millimetres.
Fusion 360 uses the same one when it is set to Z up.
"""

import math

import numpy as np

from .toolshape import _rot_between

# (label, direction) for the "this face points…" menu
DIRECTIONS = [
    ("Right end (+X)", (1.0, 0.0, 0.0)),
    ("Left end (−X)", (-1.0, 0.0, 0.0)),
    ("Back (+Y)", (0.0, 1.0, 0.0)),
    ("Front (−Y)", (0.0, -1.0, 0.0)),
    ("Up (+Z)", (0.0, 0.0, 1.0)),
    ("Down (−Z)", (0.0, 0.0, -1.0)),
]


def unit(a):
    a = np.asarray(a, np.float64)
    n = np.linalg.norm(a)
    return a / n if n > 1e-12 else a


def axis_angle(axis, ang):
    """Rotation matrix for ang radians about axis (right hand)."""
    k = unit(axis)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K


def face_normals(v, f):
    """Unit normals and areas of each triangle."""
    tri = np.asarray(v, np.float64)[np.asarray(f, np.int64)]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    a2 = np.linalg.norm(n, axis=1)
    ok = a2 > 1e-12
    n[ok] /= a2[ok, None]
    return n, a2 / 2


# ------------------------------------------------------------------ picking
def ray_pick(v, f, origin, direction):
    """The first triangle a ray hits: (triangle index, hit point), or (None, None)."""
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    o = np.asarray(origin, np.float64)
    d = unit(direction)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    e1, e2 = b - a, c - a
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    t0 = o - a
    u = np.einsum("ij,ij->i", t0, p) * inv
    q = np.cross(t0, e1)
    w = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (w >= 0) & (u + w <= 1) & (t > 1e-9)
    if not hit.any():
        return None, None
    idx = np.nonzero(hit)[0]
    k = int(idx[np.argmin(t[idx])])
    return k, o + d * t[k]


def patch_plane(v, f, tri, point, radius=None, max_angle=35.0):
    """Fit a flat plane to the surface around a clicked point.

    Takes the triangles near the point that face roughly the same way as the one
    clicked, and fits a plane to them. Returns a dict with the outward normal,
    the centre, the triangles used (a mask) and how flat the patch is (rms, mm)."""
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    n, area = face_normals(v, f)
    cen = v[f].mean(axis=1)
    if radius is None:
        diag = float(np.linalg.norm(v.max(axis=0) - v.min(axis=0)))
        radius = min(15.0, max(2.0, diag * 0.03))
    seed = n[tri]
    near = np.linalg.norm(cen - np.asarray(point), axis=1) < radius
    sel = near & (n @ seed > math.cos(math.radians(max_angle)))
    sel[tri] = True
    w = area[sel]
    c = cen[sel]
    if w.sum() <= 0:
        w = np.ones(len(c))
    mu = (c * w[:, None]).sum(axis=0) / w.sum()
    if sel.sum() >= 3:
        cov = ((c - mu) * w[:, None]).T @ (c - mu) / w.sum()
        _, vec = np.linalg.eigh(cov)
        normal = vec[:, 0]
    else:
        normal = seed
    avg = (n[sel] * area[sel, None]).sum(axis=0)
    if np.dot(normal, avg if np.linalg.norm(avg) > 1e-12 else seed) < 0:
        normal = -normal
    rms = float(np.sqrt(np.average(((c - mu) @ normal) ** 2, weights=w))) if len(c) else 0.0
    return {"normal": unit(normal), "centre": mu, "mask": sel, "rms": rms, "radius": radius}


def rotation_to(normal, target, lock=None):
    """Rotation that turns `normal` to point along `target`.

    With `lock` (a direction already set), only turn about that direction so the
    first choice stays put: the second click sets the roll. When the target lies
    along the locked direction, the only choice left is which end is which, so it
    turns the tool end for end if needed."""
    nrm, tgt = unit(normal), unit(target)
    if lock is None:
        return _rot_between(nrm, tgt)
    L = unit(lock)
    if abs(np.dot(tgt, L)) > 0.99:
        if np.dot(nrm, tgt) >= 0:
            return np.eye(3)
        perp = np.array([0.0, 0.0, 1.0]) if abs(L[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        perp = unit(perp - L * np.dot(perp, L))
        return axis_angle(perp, math.pi)
    a = nrm - L * np.dot(nrm, L)
    b = tgt - L * np.dot(tgt, L)
    if np.linalg.norm(a) < 1e-3 or np.linalg.norm(b) < 1e-3:
        return np.eye(3)
    a, b = unit(a), unit(b)
    ang = math.atan2(float(np.dot(np.cross(a, b), L)), float(np.clip(np.dot(a, b), -1, 1)))
    return axis_angle(L, ang)


# ------------------------------------------------------------------ cleaning up
def components(f, nv):
    """Connected piece number for each vertex."""
    f = np.asarray(f, np.int64)
    lab = np.arange(nv)
    if len(f) == 0:
        return lab
    a = np.concatenate([f[:, 0], f[:, 1], f[:, 2]])
    b = np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    for _ in range(10000):
        m = np.minimum(lab[a], lab[b])
        old = lab.copy()
        np.minimum.at(lab, a, m)
        np.minimum.at(lab, b, m)
        while True:                                    # pointer jumping
            nxt = lab[lab]
            if np.array_equal(nxt, lab):
                break
            lab = nxt
        if np.array_equal(lab, old):
            break
    return lab


def drop_specks(v, f, keep_frac=0.02):
    """Faces left once loose bits much smaller than the main piece are gone."""
    f = np.asarray(f, np.int64)
    if len(f) == 0:
        return f
    lab = components(f, len(v))[f[:, 0]]
    _, area = face_normals(v, f)
    ids, inv = np.unique(lab, return_inverse=True)
    tot = np.bincount(inv, weights=area)
    keep = tot >= tot.max() * keep_frac
    return f[keep[inv]]


def find_flat_base(v, f, tol=0.6, min_frac=0.12):
    """A flat sheet the scanner added under the tool (the table, the turntable, or
    the flat lid Pika puts on an open scan). Returns {"normal": outward normal,
    "mask": faces on it, "frac": share of the surface} or None.

    It must be big, dead flat, and have the whole scan on one side of it."""
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    n, area = face_normals(v, f)
    tot = area.sum()
    if tot <= 0:
        return None
    key = np.round(n * 12).astype(np.int64)
    key = key[:, 0] * 10000 + key[:, 1] * 100 + key[:, 2]
    ids, inv = np.unique(key, return_inverse=True)
    garea = np.bincount(inv, weights=area)
    tri = v[f]
    best = None
    for g in np.argsort(-garea)[:6]:
        if garea[g] < tot * min_frac * 0.5:
            break
        sel = inv == g
        nn = unit((n[sel] * area[sel, None]).sum(axis=0))
        h = tri[sel].mean(axis=1) @ nn
        order = np.argsort(h)
        cw = np.cumsum(area[sel][order])
        d = float(h[order][np.searchsorted(cw, cw[-1] / 2)])           # area-weighted median height
        for _ in range(3):                      # refit the plane to the faces on it
            dist = tri @ nn - d                                          # (F, 3)
            on = (np.abs(dist) < tol).all(axis=1) & (np.abs(n @ nn) > 0.95)
            if on.sum() < 10:
                break
            c = tri[on].mean(axis=1)
            wa = area[on]
            mu = (c * wa[:, None]).sum(axis=0) / wa.sum()
            _, vec = np.linalg.eigh(((c - mu) * wa[:, None]).T @ (c - mu))
            nn = vec[:, 0] if np.dot(vec[:, 0], nn) > 0 else -vec[:, 0]
            d = float(mu @ nn)
        dist = tri @ nn - d
        on = (np.abs(dist) < tol).all(axis=1) & (np.abs(n @ nn) > 0.95)
        frac = float(area[on].sum() / tot)
        if frac < min_frac:
            continue
        hv = v @ nn - d
        if (hv > 3 * tol).mean() > (hv < -3 * tol).mean():     # make the normal point away from the tool
            nn, d, hv = -nn, -d, -hv
        if (hv > 3 * tol).mean() > 0.01:        # scan on both sides: a real face of the tool, not a base
            continue
        if best is None or frac > best["frac"]:
            best = {"normal": nn, "offset": d, "mask": on, "frac": frac}
    return best


def drop_flat_base(v, f, tol=0.6):
    """(faces without the flat base, the base found or None)."""
    f = np.asarray(f, np.int64)
    base = find_flat_base(v, f, tol)
    if base is None:
        return f, None
    f2 = drop_specks(v, f[~base["mask"]])
    return f2, base


# ------------------------------------------------------------------ round tools
def _basis(d):
    d = unit(d)
    p = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = unit(np.cross(d, p))
    e2 = np.cross(d, e1)
    return d, e1, e2


def _circle(q):
    """Least-squares circle through 2D points, trimmed a few times so stray bits
    inside (scan curtains) don't pull it. Returns (cx, cy, r, rms, n_inliers) or None."""
    keep = np.ones(len(q), bool)
    out = None
    for _ in range(4):
        p = q[keep]
        if len(p) < 8:
            return out
        A = np.column_stack([2 * p[:, 0], 2 * p[:, 1], np.ones(len(p))])
        rhs = (p ** 2).sum(axis=1)
        try:
            (cx, cy, c), *_ = np.linalg.lstsq(A, rhs, rcond=None)
        except np.linalg.LinAlgError:
            return out
        r2 = c + cx * cx + cy * cy
        if r2 <= 0:
            return out
        r = math.sqrt(r2)
        res = np.linalg.norm(q - (cx, cy), axis=1) - r
        mad = float(np.median(np.abs(res[keep]))) + 1e-6
        out = (cx, cy, r, float(np.sqrt(np.mean(res[keep] ** 2))), int(keep.sum()))
        keep = np.abs(res) < max(0.25, 2.5 * mad)
    return out


def _sample(v, n=80000):
    v = np.asarray(v, np.float64)
    if len(v) > n:
        v = v[np.random.default_rng(3).choice(len(v), n, replace=False)]
    return v


def fit_axis(v, f=None, guess=None, iters=3):
    """Long axis of a round tool, from circles fitted to slices along it.

    Works on half scans too: an arc is enough to find a circle's centre.
    Returns {"point", "dir", "slices": [(s, r, rms)], "quality": rms / r}."""
    pts = np.asarray(v, np.float64)
    if f is not None:
        used = np.unique(np.asarray(f, np.int64))
        pts = pts[used]
    pts = _sample(pts)
    mu = pts.mean(axis=0)
    if guess is None:
        w, vec = np.linalg.eigh(np.cov((pts - mu).T))
        d = vec[:, int(np.argmax(w))]
    else:
        d = unit(guess)
    p0 = mu
    slices = []
    for _ in range(iters):
        d, e1, e2 = _basis(d)
        rel = pts - p0
        s = rel @ d
        q = np.column_stack([rel @ e1, rel @ e2])
        lo, hi = float(s.min()), float(s.max())
        L = hi - lo
        nb = int(max(8, min(60, L / 2.0)))
        edges = np.linspace(lo, hi, nb + 1)
        rows = []
        for i in range(nb):
            m = (s >= edges[i]) & (s < edges[i + 1])
            if m.sum() < 15:
                continue
            c = _circle(q[m])
            if c is None:
                continue
            cx, cy, r, rms, k = c
            if r > L:          # a flat bit, not a round one
                continue
            rows.append(((edges[i] + edges[i + 1]) / 2, cx, cy, r, rms, k))
        if len(rows) < 3:
            break
        R = np.array(rows)
        wt = R[:, 5] / (R[:, 4] + 0.05)
        keep = np.ones(len(R), bool)
        for _ in range(3):
            A = np.column_stack([np.ones(keep.sum()), R[keep, 0]])
            W = np.sqrt(wt[keep])
            bx, *_ = np.linalg.lstsq(A * W[:, None], R[keep, 1] * W, rcond=None)
            by, *_ = np.linalg.lstsq(A * W[:, None], R[keep, 2] * W, rcond=None)
            res = np.hypot(R[:, 1] - (bx[0] + bx[1] * R[:, 0]), R[:, 2] - (by[0] + by[1] * R[:, 0]))
            med = float(np.median(res[keep])) + 1e-6
            nk = res < max(0.3, 3 * med)
            if nk.sum() < 3 or np.array_equal(nk, keep):
                break
            keep = nk
        p0 = p0 + e1 * bx[0] + e2 * by[0]
        d = unit(d + e1 * bx[1] + e2 * by[1])
        slices = [(float(r[0]), float(r[3]), float(r[4])) for r in R[keep]]
    q = float(np.median([rms / max(r, 1e-6) for _, r, rms in slices])) if slices else 1.0
    return {"point": p0, "dir": unit(d), "slices": slices, "quality": q}


def radius_profile(v, f, point, direction, step=0.5):
    """Radius of the tool all along its axis: (xs, rs), xs measured from the axis point.

    Takes the outer skin in each slice, so scraps of scan inside the tool don't count."""
    v = np.asarray(v, np.float64)
    used = np.unique(np.asarray(f, np.int64))
    tri = v[np.asarray(f, np.int64)]
    # sample faces too, so long thin triangles still put points where they are
    pts = np.concatenate([v[used], tri.mean(axis=1)])
    d = unit(direction)
    rel = pts - np.asarray(point)
    s = rel @ d
    r = np.linalg.norm(rel - np.outer(s, d), axis=1)
    lo, hi = float(s.min()), float(s.max())
    nb = max(2, int(math.ceil((hi - lo) / step)))
    idx = np.clip(((s - lo) / (hi - lo) * nb).astype(int), 0, nb - 1)
    order = np.argsort(idx, kind="stable")
    cuts = np.searchsorted(idx[order], np.arange(nb + 1))
    xs, rs = [], []
    for i in range(nb):
        rr = r[order[cuts[i]:cuts[i + 1]]]
        if len(rr) < 4:
            continue
        top = np.percentile(rr, 90)
        near = rr[np.abs(rr - top) < max(0.4, 0.12 * top)]
        xs.append(lo + (i + 0.5) * (hi - lo) / nb)
        rs.append(float(np.median(near)) if len(near) else float(top))
    xs, rs = np.array(xs), np.array(rs)
    if len(rs) >= 5:            # knock down single-slice spikes
        pad = np.pad(rs, 2, mode="edge")
        rs = np.median(np.stack([pad[k:k + len(rs)] for k in range(5)]), axis=0)
    # the end slices run right to the tips
    if len(xs):
        xs[0], xs[-1] = lo, hi
    return xs, rs


def round_tool(v, f, R=None):
    """Everything needed to rebuild a round tool from a scan, in PackIT's frame.

    `R` is the orientation so far; the tool's axis is then laid exactly along X,
    keeping its ends where they were. Returns {"R": full rotation, "xs", "rs",
    "quality", "base": the flat base dropped (or None)}."""
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    R = np.eye(3) if R is None else np.asarray(R, np.float64)
    vv = v @ R.T
    f2, base = drop_flat_base(vv, f)
    w, vec = np.linalg.eigh(np.cov((vv[np.unique(f2)] - vv[np.unique(f2)].mean(axis=0)).T))
    guess = vec[:, int(np.argmax(w))]
    ax = fit_axis(vv, f2, guess=guess)
    d = ax["dir"]
    if np.dot(d, (1, 0, 0)) < 0:
        d = -d
    Ra = rotation_to(d, (1.0, 0.0, 0.0))
    R2 = Ra @ R
    p = Ra @ ax["point"]
    xs, rs = radius_profile(v @ R2.T, f2, p, (1.0, 0.0, 0.0))
    return {"R": R2, "xs": xs + p[0], "rs": rs, "quality": ax["quality"], "base": base, "faces": f2,
            "centre": p}


def stations(xs, rs):
    """PackIT tool stations for a round tool lying on its fattest part."""
    Rm = float(max(rs))
    return [{"x": float(x), "yc": 0.0, "hw": max(0.2, float(r)), "zlo": Rm - float(r), "zhi": Rm + float(r),
             "round": True} for x, r in zip(xs, rs)]


def lathe(xs, rs, n=72):
    """A closed mesh of a round tool turned about X: (vertices, faces). For exporting
    a clean solid that Fusion can turn into a body."""
    xs = np.asarray(xs, np.float64)
    rs = np.maximum(np.asarray(rs, np.float64), 0.05)
    m = len(xs)
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    ring = np.stack([np.cos(t), np.sin(t)], axis=1)
    V = np.zeros((m * n + 2, 3))
    for i in range(m):
        V[i * n:(i + 1) * n, 0] = xs[i]
        V[i * n:(i + 1) * n, 1:] = ring * rs[i]
    V[-2] = (xs[0], 0, 0)
    V[-1] = (xs[-1], 0, 0)
    F = []
    for i in range(m - 1):
        a, b = i * n, (i + 1) * n
        for j in range(n):
            k = (j + 1) % n
            F.append((a + j, b + k, b + j))
            F.append((a + j, a + k, b + k))
    for j in range(n):
        k = (j + 1) % n
        F.append((m * n, k, j))
        F.append((m * n + 1, (m - 1) * n + j, (m - 1) * n + k))
    return V, np.array(F, np.int64)


def apply(v, R):
    """Vertices turned by R, then moved so the tool sits on Z=0 centred on X and Y."""
    vv = np.asarray(v, np.float64) @ np.asarray(R).T
    mn, mx = vv.min(axis=0), vv.max(axis=0)
    return vv - np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]])


def side_profile(shape):
    """The tool's outline seen from the front (X along, Z up), as one polygon in mm,
    from a PackIT tool shape: the lowest underside and highest top along its length."""
    from .toolshape import grids
    b, t, m, x0, y0, res = grids(shape)
    cols = m.any(axis=0)
    if not cols.any():
        return []
    idx = np.nonzero(cols)[0]
    xs = x0 + idx * res
    lo = np.nanmin(np.where(m, b, np.inf), axis=0)[idx]
    hi = np.nanmax(np.where(m, t, -np.inf), axis=0)[idx]
    poly = [(float(x), float(z)) for x, z in zip(xs, hi)] + [(float(x), float(z)) for x, z in zip(xs[::-1], lo[::-1])]
    return [poly]


def round_profile(xs, rs):
    """Half-section of a round tool (X along, radius up), closed on the axis: the
    sketch to revolve in Fusion 360."""
    poly = [(float(xs[0]), 0.0)] + [(float(x), float(r)) for x, r in zip(xs, rs)] + [(float(xs[-1]), 0.0)]
    return [poly]
