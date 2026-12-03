"""Tool outlines for traced pockets: from a photo (tool on plain paper, shot from
above), from a DXF drawing, or from a 3D scan. numpy only; the dialog does the
image loading with Qt."""

import math
import os
import re
from collections import deque

import numpy as np

from . import model as M
from . import poly as PL

MAX_SIDE = 520


def to_gray(rgb):
    """HxWx3 (or 4) uint8 -> HxW float, lightly blurred to ignore paper grain."""
    a = rgb[..., :3].astype(np.float32)
    g = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
    p = np.pad(g, 1, mode="edge")
    out = np.zeros_like(g)
    for dy in range(3):
        for dx in range(3):
            out += p[dy:dy + g.shape[0], dx:dx + g.shape[1]]
    return out / 9.0


def otsu(gray):
    hist = np.bincount(np.clip(gray, 0, 255).astype(np.int64).ravel(), minlength=256).astype(float)
    tot = hist.sum()
    sum_all = (np.arange(256) * hist).sum()
    wb = sb = 0.0
    best, th = -1.0, 128
    for t in range(256):
        wb += hist[t]
        if wb == 0:
            continue
        wf = tot - wb
        if wf == 0:
            break
        sb += t * hist[t]
        mb, mf = sb / wb, (sum_all - sb) / wf
        v = wb * wf * (mb - mf) ** 2
        if v > best:
            best, th = v, t
    return th


def largest_blob(mask):
    """Label 4-connected blobs and return (labels, id, first pixel index, size) of the biggest,
    preferring blobs that don't touch the photo edge. None if nothing sizeable."""
    h, w = mask.shape
    flat = mask.ravel().astype(bool)
    lab = np.zeros(h * w, np.int32)
    best, best_score = None, 0.0
    nid = 0
    idx = np.flatnonzero(flat)
    for s in idx:
        if lab[s]:
            continue
        nid += 1
        lab[s] = nid
        q = deque([s])
        n, edge = 0, False
        while q:
            p = q.popleft()
            n += 1
            x, y = p % w, p // w
            if x == 0 or y == 0 or x == w - 1 or y == h - 1:
                edge = True
            if x > 0 and flat[p - 1] and not lab[p - 1]:
                lab[p - 1] = nid
                q.append(p - 1)
            if x < w - 1 and flat[p + 1] and not lab[p + 1]:
                lab[p + 1] = nid
                q.append(p + 1)
            if y > 0 and flat[p - w] and not lab[p - w]:
                lab[p - w] = nid
                q.append(p - w)
            if y < h - 1 and flat[p + w] and not lab[p + w]:
                lab[p + w] = nid
                q.append(p + w)
        score = n * (0.25 if edge else 1.0)
        if score > best_score:
            best_score, best = score, (nid, int(s), n)
    if best is None or best[2] < 150:
        return None
    return lab.reshape(h, w), best[0], best[1], best[2]


_D = [(-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1)]


def moore(lab, nid, start):
    """Outer boundary of a blob, clockwise on screen, as pixel coordinates."""
    h, w = lab.shape
    cx, cy = start % w, start // w
    sx, sy = cx, cy
    out = [(cx, cy)]
    bd = 0

    def inside(x, y):
        return 0 <= x < w and 0 <= y < h and lab[y, x] == nid
    for _ in range(400000):
        found = False
        for k in range(1, 9):
            i = (bd + k) % 8
            nx, ny = cx + _D[i][0], cy + _D[i][1]
            if inside(nx, ny):
                pv = (i + 7) % 8
                px, py = cx + _D[pv][0], cy + _D[pv][1]
                cx, cy = nx, ny
                bd = _D.index((px - cx, py - cy))
                found = True
                break
        if not found or (cx, cy) == (sx, sy):
            break
        out.append((cx, cy))
    return out


def trace_gray(gray, threshold, invert=False, smooth=2.0):
    """Outline (pixel coordinates) of the main tool in a greyscale photo, or None."""
    mask = gray > threshold if invert else gray < threshold
    found = largest_blob(mask)
    if found is None:
        return None
    lab, nid, start, _ = found
    c = moore(lab, nid, start)
    if len(c) < 8:
        return None
    return PL.simplify(c, smooth) if smooth > 0 else c


def holder_params(outline, length_mm=None, scale=None, clearance=1.5, notch=True, depth=14.0):
    """Turn an outline into 'outline' holder parameters, laid lengthwise across the holder.
    Give either the tool's real length (photo) or a mm-per-unit scale (DXF, scan)."""
    x0, y0, w, h = PL.bbox(outline)
    if scale is None:
        if not length_mm or max(w, h) <= 0:
            raise ValueError("Enter the tool's length so the photo can be scaled.")
        scale = length_mm / max(w, h)
    pts = [((x - x0) * scale, (y - y0) * scale) for x, y in outline]
    if h > w:
        W = w * scale
        pts = [(y, W - x) for x, y in pts]
    if abs(PL.area(pts)) < 1:
        raise ValueError("That outline is too small to hold a tool.")
    if clearance > 0:
        pts = PL.offset(pts, clearance)
    bx, by, bw, bh = PL.bbox(pts)
    E = M.EDGE
    pts = [[round(x - bx + E, 2), round(y - by + E, 2)] for x, y in pts]
    return {"pts": pts, "ow": round(bw + 2 * E, 2), "od": round(bh + 2 * E, 2), "notch": bool(notch),
            "depth": float(depth)}


# ------------------------------------------------------------------ other sources
def dxf_outline(path):
    """The largest closed polyline in a DXF (LWPOLYLINE or POLYLINE), in drawing units."""
    with open(path, "r", encoding="utf-8", errors="ignore") as fh:
        lines = [ln.strip() for ln in fh.read().splitlines()]
    pairs = list(zip(lines[0::2], lines[1::2]))
    polys, cur, mode = [], None, None
    for code, val in pairs:
        if code == "0":
            if cur and len(cur) >= 3 and mode == "lw":
                polys.append(cur)
            if val == "LWPOLYLINE":
                cur, mode = [], "lw"
            elif val == "POLYLINE":
                cur, mode = [], "pl"
            elif val == "VERTEX" and mode == "pl":
                pass
            elif val == "SEQEND" and mode == "pl":
                if cur and len(cur) >= 3:
                    polys.append(cur)
                cur, mode = None, None
            elif mode == "lw":
                cur, mode = None, None
            continue
        if cur is None:
            continue
        if code == "10":
            cur.append([float(val), None])
        elif code == "20" and cur and cur[-1][1] is None:
            cur[-1][1] = float(val)
    if cur and len(cur) >= 3 and mode == "lw":
        polys.append(cur)
    polys = [[(x, -y) for x, y in p if y is not None] for p in polys]     # DXF y is up; plan y is down
    polys = [p for p in polys if len(p) >= 3]
    if not polys:
        raise ValueError("No closed outline (polyline) found in this DXF.")
    return max(polys, key=lambda p: abs(PL.area(p)))


def mesh_outline(path):
    """Top-view outline (mm) and height of a 3D scan. Returns (pts, height)."""
    import manifold3d as m3d
    from . import meshio
    v, f = meshio.load_mesh(path)
    v = np.asarray(v, float)
    mesh = m3d.Mesh(vert_properties=v.astype(np.float32), tri_verts=np.asarray(f, np.uint32))
    try:
        mesh.merge()
    except Exception:
        pass
    man = m3d.Manifold(mesh)
    if man.status() == m3d.Error.NoError and not man.is_empty():
        cs = man.project()
    else:
        tris = v[f][:, :, :2]
        keep = np.abs(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])) > 1e-6
        parts = [m3d.CrossSection([[tuple(p) for p in t]], m3d.FillRule.NonZero) for t in tris[keep]]
        cs = m3d.CrossSection.batch_boolean(parts, m3d.OpType.Add)
    polys = cs.to_polygons()
    if not polys:
        raise ValueError("The scan has no outline from above.")
    best = max(polys, key=lambda p: abs(PL.area([tuple(q) for q in p])))
    pts = [(float(x), -float(y)) for x, y in best]
    height = float(v[:, 2].max() - v[:, 2].min())
    return pts, height


def source_kind(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".dxf":
        return "dxf"
    if ext in (".stl", ".obj", ".3mf", ".ply"):
        return "mesh"
    return "image"
