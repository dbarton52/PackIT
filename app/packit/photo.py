"""Several tools from one photo, laid on a sheet of paper.

Lay the tools on a sheet of paper of a known size (Letter, A4 and so on) on a darker
table, and take one photo from roughly above with all four corners of the paper in
view. From the photo:

1. find_paper() finds the sheet: the largest bright, low-saturation region, with the
   tools inside it filled in. Its outline is reduced to four corners, and each side is
   then refitted as a straight line through the sheet's edge pixels, so a tool lying over
   a corner or a curled corner doesn't pull the corner off.
2. homography() and rectify() undo the camera's tilt and distance: the sheet becomes a
   flat, true-to-scale image at a few pixels per millimetre. No tool length to type.
3. segment() separates the tools from the paper. Paper brightness is estimated locally,
   so a light gradient across the sheet doesn't matter, and a soft grey shadow is far
   less dark than a tool, so it can be left out. Coloured handles count as tool.
4. find_tools() labels each separate tool and traces its outline in millimetres.

numpy only. Image coordinates: x right, y down. Paper millimetres: x along the long side,
y down the short side, origin at the sheet's top-left as it lies in the photo.
"""

import math
from collections import deque

import numpy as np

from . import poly as PL
from . import trace as TR

PAPERS = [
    ("letter", "US Letter, 8.5 × 11 in", 279.4, 215.9),
    ("a4", "A4, 210 × 297 mm", 297.0, 210.0),
    ("legal", "US Legal, 8.5 × 14 in", 355.6, 215.9),
    ("tabloid", "Tabloid, 11 × 17 in", 431.8, 279.4),
    ("a3", "A3, 297 × 420 mm", 420.0, 297.0),
    ("custom", "Another size…", 0.0, 0.0),
]
PAPER = {k: (n, a, b) for k, n, a, b in PAPERS}
FIND_SIDE = 720            # photos are shrunk to this long side to find the paper
EDGE_SKIP = 3.0            # mm along the paper's edge that is ignored (shading, curl)
MIN_TOOL = 60.0            # mm², smaller specks are dust or text


# ------------------------------------------------------------------ small image helpers
def shrink(rgb, side):
    """Box-average an image down so its long side is about `side` pixels. Returns (img, factor)."""
    h, w = rgb.shape[:2]
    k = max(1, int(math.ceil(max(h, w) / float(side))))
    if k == 1:
        return rgb.astype(np.float32), 1
    h2, w2 = h // k, w // k
    a = rgb[:h2 * k, :w2 * k].astype(np.float32).reshape(h2, k, w2, k, -1).mean(axis=(1, 3))
    return a, k


def box_blur(a, r):
    """Mean over a (2r+1) square, edges clamped. Summed-area table, so any radius costs the same."""
    r = int(max(1, r))
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge").astype(np.float64)
    s = p.cumsum(0).cumsum(1)
    n = 2 * r + 1
    out = s[n:, n:] - s[:-n, n:] - s[n:, :-n] + s[:-n, :-n]
    return (out / (n * n)).astype(np.float32)


def _shift_or(m, r):
    """Dilate a boolean mask by a square of radius r."""
    out = m.copy()
    h, w = m.shape
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx == 0 and dy == 0:
                continue
            ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
            xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
            out[yd, xd] |= m[ys, xs]
    return out


def dilate(m, r):
    return _shift_or(m, r) if r > 0 else m


def erode(m, r):
    return ~_shift_or(~m, r) if r > 0 else m


def open_close(m, r_open, r_close):
    """Remove specks smaller than r_open, then close gaps smaller than r_close."""
    if r_open:
        m = dilate(erode(m, r_open), r_open)
    if r_close:
        m = erode(dilate(m, r_close), r_close)
    return m


def otsu01(v, bins=256):
    """Otsu threshold for values in 0..1."""
    hist, edges = np.histogram(np.clip(v, 0, 1), bins=bins, range=(0, 1))
    hist = hist.astype(float)
    tot = hist.sum()
    if tot == 0:
        return 0.5
    mids = (edges[:-1] + edges[1:]) / 2
    wb = np.cumsum(hist)
    wf = tot - wb
    sb = np.cumsum(hist * mids)
    mb = sb / np.maximum(wb, 1e-9)
    mf = (sb[-1] - sb) / np.maximum(wf, 1e-9)
    var = wb * wf * (mb - mf) ** 2
    var[(wb == 0) | (wf == 0)] = -1
    return float(mids[int(np.argmax(var))])


def label(mask):
    """4-connected components. Returns (labels int32, [(id, size, touches the image edge, first index)])."""
    h, w = mask.shape
    flat = mask.ravel()
    lab = np.zeros(h * w, np.int32)
    comps = []
    nid = 0
    for s in np.flatnonzero(flat):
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
        comps.append((nid, n, edge, int(s)))
    return lab.reshape(h, w), comps


def fill_holes(mask):
    """Fill everything inside a mask that the image border can't reach."""
    bg = ~mask
    h, w = mask.shape
    seen = np.zeros_like(mask)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if bg[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if bg[y, x] and not seen[y, x]:
                seen[y, x] = True
                q.append((x, y))
    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and bg[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                q.append((nx, ny))
    return mask | (bg & ~seen)


# ------------------------------------------------------------------ geometry
def hull(pts):
    """Convex hull (monotone chain), counter-clockwise in a y-down image."""
    pts = sorted(set(map(tuple, pts)))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def _tri_area(a, b, c):
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2


def quad_from_hull(H):
    """Reduce a convex polygon to the 4 corners that keep the most area."""
    P = [tuple(map(float, p)) for p in H]
    while len(P) > 4:
        n = len(P)
        k = min(range(n), key=lambda i: _tri_area(P[i - 1], P[i], P[(i + 1) % n]))
        P.pop(k)
    return P


def fit_line(pts):
    """Total least squares line through points: (point on line, unit direction)."""
    a = np.asarray(pts, float)
    c = a.mean(axis=0)
    u, s, vt = np.linalg.svd(a - c, full_matrices=False)
    return c, vt[0]


def intersect(l1, l2):
    (p, d), (q, e) = l1, l2
    m = np.array([[d[0], -e[0]], [d[1], -e[1]]])
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, q - p)
    return p + t[0] * d


def order_corners(Q):
    """Corners in order top-left, top-right, bottom-right, bottom-left (as seen in the image)."""
    Q = [np.asarray(q, float) for q in Q]
    c = sum(Q) / len(Q)
    Q.sort(key=lambda q: math.atan2(q[1] - c[1], q[0] - c[0]))   # clockwise on screen from the left
    k = min(range(4), key=lambda i: Q[i][0] + Q[i][1])
    Q = Q[k:] + Q[:k]
    return [(float(q[0]), float(q[1])) for q in Q]


def homography(src, dst):
    """3x3 H with dst ~ H @ src, from four point pairs."""
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    b = [c for uv in dst for c in uv]
    h = np.linalg.solve(np.array(A, float), np.array(b, float))
    return np.append(h, 1.0).reshape(3, 3)


def apply_h(H, x, y):
    w = H[2, 0] * x + H[2, 1] * y + H[2, 2]
    return (H[0, 0] * x + H[0, 1] * y + H[0, 2]) / w, (H[1, 0] * x + H[1, 1] * y + H[1, 2]) / w


# ------------------------------------------------------------------ the paper
def find_paper(rgb):
    """The sheet's four corners in image pixels (TL, TR, BR, BL), or None.
    Returns {"corners", "score"}: score near 1 when the outline is clearly a quadrilateral."""
    small, k = shrink(rgb, FIND_SIDE)
    r, g, b = small[..., 0], small[..., 1], small[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    white = (mx / 255.0) * (1.0 - sat)
    t = otsu01(white)
    mask = white > t
    mask = open_close(mask, 2, 2)
    lab, comps = label(mask)
    if not comps:
        return None
    h, w = mask.shape
    cy, cx = h // 2, w // 2

    def score(c):
        nid, n, edge, s = c
        # prefer the big region at the middle of the photo, not the bright wall behind it
        mid = lab[cy, cx] == nid
        return n * (1.6 if mid else 1.0) * (0.6 if edge else 1.0)
    best = max(comps, key=score)
    if best[1] < 0.04 * h * w:
        return None
    sheet = fill_holes(lab == best[0])
    edge = sheet & ~erode(sheet, 1)
    ys, xs = np.nonzero(edge)
    if len(xs) < 40:
        return None
    pts = np.stack([xs, ys], 1).astype(float)
    Hh = hull(pts.astype(int).tolist())
    if len(Hh) < 4:
        return None
    Q = order_corners(quad_from_hull(Hh))
    # refit each side through the edge pixels close to it (middle 80% only, away from the corners)
    lines = []
    tol = max(3.0, 0.012 * max(h, w))
    for i in range(4):
        a, bq = np.array(Q[i]), np.array(Q[(i + 1) % 4])
        d = bq - a
        L = np.linalg.norm(d)
        if L < 10:
            return None
        u = d / L
        n_ = np.array([-u[1], u[0]])
        rel = pts - a
        along = rel @ u
        off = rel @ n_
        sel = (np.abs(off) < tol) & (along > 0.1 * L) & (along < 0.9 * L)
        if sel.sum() < 12:
            lines.append((a, u))
            continue
        # one pass of trimming: drop points far from the first fit (a tool over the edge)
        c, dv = fit_line(pts[sel])
        nn = np.array([-dv[1], dv[0]])
        res = np.abs((pts[sel] - c) @ nn)
        keep = res < max(1.2, np.percentile(res, 80))
        c, dv = fit_line(pts[sel][keep])
        lines.append((c, dv))
    C = []
    for i in range(4):
        p = intersect(lines[i - 1], lines[i])
        if p is None:
            return None
        C.append(p)
    C = order_corners(C)
    area_q = abs(PL.area(C))
    fill = float(sheet.sum()) / max(area_q, 1.0)
    sc = max(0.0, 1.0 - abs(1.0 - fill) * 4)
    corners = [((x + 0.5) * k - 0.5, (y + 0.5) * k - 0.5) for x, y in C]
    H0, W0 = rgb.shape[:2]
    m = 0.004 * max(H0, W0)
    inside = all(-m <= x <= W0 - 1 + m and -m <= y <= H0 - 1 + m for x, y in corners)
    # a sheet running off the photo touches the border along a side
    border = sheet[0, :].sum() + sheet[-1, :].sum() + sheet[:, 0].sum() + sheet[:, -1].sum()
    if border > 0.05 * (h + w):
        inside = False
    return {"corners": corners, "score": round(sc, 3), "inside": inside}


def paper_frame(corners, paper_w, paper_h):
    """Which way the paper lies: returns (homography from paper mm to image pixels, width mm, height mm)
    with the paper's long side along the photo's longer side of the sheet."""
    tl, tr, br, bl = corners
    top = math.hypot(tr[0] - tl[0], tr[1] - tl[1]) + math.hypot(br[0] - bl[0], br[1] - bl[1])
    side = math.hypot(bl[0] - tl[0], bl[1] - tl[1]) + math.hypot(br[0] - tr[0], br[1] - tr[1])
    L, S = max(paper_w, paper_h), min(paper_w, paper_h)
    W, Hh = (L, S) if top >= side else (S, L)
    H = homography([(0, 0), (W, 0), (W, Hh), (0, Hh)], [tl, tr, br, bl])
    return H, W, Hh


def rectify(rgb, H, W, Hh, ppm):
    """A flat, true-to-scale image of the sheet: ppm pixels per mm, sampled bilinearly."""
    nw, nh = int(round(W * ppm)), int(round(Hh * ppm))
    xs = (np.arange(nw, dtype=np.float64) + 0.5) / ppm
    ys = (np.arange(nh, dtype=np.float64) + 0.5) / ppm
    X, Y = np.meshgrid(xs, ys)
    u, v = apply_h(H, X, Y)
    h, w = rgb.shape[:2]
    u = np.clip(u, 0, w - 1.001)
    v = np.clip(v, 0, h - 1.001)
    x0, y0 = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fx, fy = (u - x0)[..., None], (v - y0)[..., None]
    img = rgb.astype(np.float32)
    a = img[y0, x0]
    b = img[y0, x0 + 1]
    c = img[y0 + 1, x0]
    d = img[y0 + 1, x0 + 1]
    out = a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy
    return np.clip(out, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ the tools
def tool_score(rect, ppm):
    """How much each pixel of the flattened sheet looks like tool rather than paper (0..1)."""
    a = rect.astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1.0)
    med = float(np.median(lum))
    # paper brightness, estimated from the pixels that look like paper (normalised blur)
    paper = (lum > 0.72 * med) & (sat < 0.25)
    rad = max(4, int(18 * ppm))
    wsum = box_blur(paper.astype(np.float32), rad)
    bg = box_blur(np.where(paper, lum, 0.0).astype(np.float32), rad) / np.maximum(wsum, 1e-3)
    bg = np.where(wsum > 0.05, bg, med)
    ratio = lum / np.maximum(bg, 1.0)
    dark = np.clip((1.0 - ratio) / 0.75, 0, 1)
    colour = np.clip((sat - 0.12) / 0.45, 0, 1)
    return np.maximum(dark, colour)


def edge_map(rect, ppm):
    """Strength of sharp outlines (0..): a light, shiny tool barely darker than the paper still has a
    crisp edge, while a soft shadow does not."""
    a = rect.astype(np.float32)
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    lum = box_blur(lum, max(1, int(round(0.25 * ppm))))
    gx = np.zeros_like(lum)
    gy = np.zeros_like(lum)
    gx[:, 1:-1] = lum[:, 2:] - lum[:, :-2]
    gy[1:-1, :] = lum[2:, :] - lum[:-2, :]
    g = np.hypot(gx, gy) / 2.0
    bg = max(float(np.percentile(lum, 75)), 1.0)
    return g / bg * ppm          # contrast per millimetre


def segment(rect, ppm, sensitivity=0.5, score=None, edges=None):
    """Tool mask of a flattened sheet. sensitivity 0..1: higher keeps fainter parts (and shadows).
    Dark or coloured pixels count as tool; so does anything enclosed by a crisp outline (light or
    shiny tools)."""
    sc = tool_score(rect, ppm) if score is None else score
    sv = float(np.clip(sensitivity, 0, 1))
    t = 0.62 - 0.5 * sv        # 0.62 strict ... 0.12 loose
    m = sc > t
    eg = edge_map(rect, ppm) if edges is None else edges
    et = 0.30 - 0.22 * sv      # contrast per mm
    outline = eg > et
    e = int(round(EDGE_SKIP * ppm))
    if e > 0:
        outline[:e, :] = outline[-e:, :] = False
        outline[:, :e] = outline[:, -e:] = False
    # outlines that close round a region the dark test missed (a light or shiny tool) fill it in;
    # regions the dark test already found keep their own, tighter edge
    ring = dilate(outline, 1)
    filled = fill_holes(ring)
    lab, comps = label(filled)
    if comps:
        n = len(comps) + 1
        size = np.bincount(lab.ravel(), minlength=n)
        dark = np.bincount(lab.ravel(), weights=m.ravel().astype(np.float64), minlength=n)
        add = (dark < 0.2 * np.maximum(size, 1)) & (size > (8 * ppm) ** 2 * 0.2)
        add[0] = False
        extra = add[lab]
        m = m | erode(extra, 1)
    r1 = max(1, int(round(0.6 * ppm)))
    m = open_close(m, r1, max(1, int(round(0.8 * ppm))))
    if e > 0:
        m[:e, :] = m[-e:, :] = False
        m[:, :e] = m[:, -e:] = False
    return m


def _principal_angle(pts):
    a = np.asarray(pts, float)
    c = a.mean(axis=0)
    u, s, vt = np.linalg.svd(a - c, full_matrices=False)
    d = vt[0]
    return math.degrees(math.atan2(d[1], d[0]))


def find_tools(mask, ppm, min_area=MIN_TOOL):
    """Each separate tool on the sheet: {"pts" (outline, mm on the sheet), "area" (mm²), "bbox",
    "length", "width", "angle" (long axis, degrees), "edge" (runs off the paper)}. Largest first."""
    lab, comps = label(mask)
    e = int(round(EDGE_SKIP * ppm)) + 1
    h, w = mask.shape
    out = []
    for nid, n, _, start in comps:
        a_mm = n / (ppm * ppm)
        if a_mm < min_area:
            continue
        ys, xs = np.nonzero(lab == nid)
        edge = xs.min() <= e or ys.min() <= e or xs.max() >= w - 1 - e or ys.max() >= h - 1 - e
        c = TR.moore(lab, nid, start)
        if len(c) < 8:
            continue
        c = PL.simplify([(x + 0.5, y + 0.5) for x, y in c], 0.35 * ppm)
        pts = [(x / ppm, y / ppm) for x, y in c]
        if abs(PL.area(pts)) < min_area * 0.5:
            continue
        sub = max(1, len(xs) // 6000)
        ang = _principal_angle(np.stack([xs[::sub], ys[::sub]], 1) / ppm)
        ca, sa = math.cos(math.radians(-ang)), math.sin(math.radians(-ang))
        rx = [x * ca - y * sa for x, y in pts]
        ry = [x * sa + y * ca for x, y in pts]
        out.append({"pts": pts, "area": round(a_mm, 1), "bbox": PL.bbox(pts), "angle": round(ang, 2),
                    "length": round(max(rx) - min(rx), 1), "width": round(max(ry) - min(ry), 1),
                    "edge": bool(edge)})
    out.sort(key=lambda t: -t["area"])
    return out


# ------------------------------------------------------------------ into a tray
def rotate_pts(pts, ang):
    ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(x * ca - y * sa, x * sa + y * ca) for x, y in pts]


def _notch(pts, ang, r):
    """A finger notch: a circle on the pocket's edge beside the middle of the tool."""
    cx, cy = PL.centroid(pts) if hasattr(PL, "centroid") else (sum(x for x, _ in pts) / len(pts),
                                                                sum(y for _, y in pts) / len(pts))
    nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
    best, far = None, -1e9
    for x, y in pts:
        along = (x - cx) * math.cos(math.radians(ang)) + (y - cy) * math.sin(math.radians(ang))
        if abs(along) > 12:
            continue
        o = (x - cx) * nx + (y - cy) * ny
        if o > far:
            far, best = o, (x, y)
    if best is None:
        best = (cx, cy)
    return {"t": "c", "x": best[0], "y": best[1], "r": r, "notch": True}


def make_tray(tools, layout="lay", clearance=1.5, gap=6.0, width=None, notch=True, floor=3.0):
    """Holder parameters for a tray with a pocket per tool.
    tools: [{"pts" (mm), "angle", "name", "depth" (mm)}]. layout "lay" keeps them where they lay on the paper;
    "rows" turns each lengthwise and packs them in rows no wider than `width`.
    Returns p for a "tray" holder: {"tools": [{"name","pts","depth","notch"}], "ow", "od", "floor"}."""
    from . import model as M
    E = M.EDGE
    shapes = []
    for t in tools:
        pts = t["pts"]
        if layout == "rows":
            pts = rotate_pts(pts, -t["angle"])
            x0, y0, w, h = PL.bbox(pts)
            if h > w:
                pts = rotate_pts(pts, 90)
        pk = PL.offset(pts, clearance) if clearance > 0 else list(pts)
        if abs(PL.area(pk)) < 1:
            continue
        shapes.append((t, pk))
    if not shapes:
        raise ValueError("No tools to make a tray from.")
    placed = []
    if layout == "rows":
        sizes = [PL.bbox(pk) for _, pk in shapes]
        longest = max(b[2] for b in sizes)
        W = max(longest, width or 0.0)
        if not width:
            area = sum((b[2] + gap) * (b[3] + gap) for b in sizes)
            W = max(longest, min(math.sqrt(area * 1.6), 600.0))
        order = sorted(range(len(shapes)), key=lambda i: (-sizes[i][3], -sizes[i][2]))
        x = y = 0.0
        row_h = 0.0
        for i in order:
            bx, by, bw, bh = sizes[i]
            if x > 0 and x + bw > W + 0.01:
                x, y = 0.0, y + row_h + gap
                row_h = 0.0
            t, pk = shapes[i]
            placed.append((t, [(px - bx + x, py - by + y) for px, py in pk]))
            x += bw + gap
            row_h = max(row_h, bh)
        placed.sort(key=lambda tp: tools.index(tp[0]))
    else:
        placed = shapes
    allp = [q for _, pk in placed for q in pk]
    x0, y0, w, h = PL.bbox(allp)
    out = []
    for t, pk in placed:
        pts = [[round(x - x0 + E, 2), round(y - y0 + E, 2)] for x, y in pk]
        ang = 0.0 if layout == "rows" else t.get("angle", 0.0)
        e = {"name": t.get("name", "Tool"), "pts": pts, "depth": round(float(t.get("depth", 12.0)), 2),
             "up": round(float(t.get("up", 0.0)), 2)}
        if notch:
            nr = min(11.0, max(6.0, 0.35 * min(PL.bbox(pts)[2], PL.bbox(pts)[3]) + 4))
            n = _notch([tuple(q) for q in pts], ang, nr)
            e["notch"] = [round(n["x"], 2), round(n["y"], 2), round(nr, 2)]
        out.append(e)
    return {"tools": out, "ow": round(w + 2 * E, 2), "od": round(h + 2 * E, 2), "floor": float(floor)}
