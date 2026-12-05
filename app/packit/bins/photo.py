"""Tool outlines from phone photos taken on a printed PackIT marker sheet.

The sheet carries ArUco markers (square black-and-white codes) along its top and
bottom edges at known positions. From the markers seen in a photo we work out the
exact mapping from photo pixels to millimetres on the sheet (a homography), which
removes camera tilt and scale at once. Long tools can lie across two or more
sheets taped end to end: each page's markers are numbered, and the pages are
lined up from the photo itself.

Then the tool is separated from the white paper, traced, and turned into a tool
shape: a flat tool with a typed thickness, or, with a second photo of the tool
rolled onto its side, a shape whose underside follows the side profile.

World coordinates here are millimetres on the sheet, x to the right, y down the page
(like an image). Tool shapes use y up; tool_frame() does the flip. OpenCV + numpy.
"""

import math

import numpy as np

try:
    import cv2
except Exception:          # pragma: no cover
    cv2 = None

from . import toolshape as TS

PAPERS = {"letter": ("US Letter", 279.4, 215.9), "a4": ("A4", 297.0, 210.0)}
MARGIN = 8.0
MARKER = 14.0
PER_PAGE = 16
MAX_PAGES = 6
DICT = cv2.aruco.DICT_4X4_100 if cv2 is not None else None
MAX_EDGE = 4000            # photos are scaled down to this long edge for speed


def _dict():
    return cv2.aruco.getPredefinedDictionary(DICT)


def sheet_layout(paper="letter"):
    """Positions on one landscape page (mm, y down): markers [(local id, x, y, size)], the band
    where tools go, the check line and the edge marked for the tool's underside."""
    _, W, H = PAPERS[paper]
    n = max(2, int((W - 2 * MARGIN - MARKER) // 40) + 1)
    xs = np.linspace(MARGIN, W - MARGIN - MARKER, n)
    marks = []
    for row, y in enumerate((MARGIN, H - MARGIN - MARKER)):
        for k, x in enumerate(xs):
            marks.append((row * n + k, float(x), float(y), MARKER))
    band = (MARGIN, MARGIN + MARKER + 7.0, W - MARGIN, H - MARGIN - MARKER - 7.0)
    check = (W / 2 - 50.0, MARGIN + MARKER + 3.5, W / 2 + 50.0)
    return {"W": W, "H": H, "markers": marks, "band": band, "check": check, "per_row": n}


def marker_bits(mid, px=6):
    """A marker as a 0/255 image, px pixels per module (6 x 6 modules incl. border)."""
    return cv2.aruco.generateImageMarker(_dict(), int(mid), 6 * px, borderBits=1)


def sheet_image(paper="letter", page=0, ppm=10.0):
    """The page drawn as a grey image (for tests and previews)."""
    L = sheet_layout(paper)
    img = np.full((int(round(L["H"] * ppm)), int(round(L["W"] * ppm))), 255, np.uint8)
    for lid, x, y, s in L["markers"]:
        m = marker_bits(page * PER_PAGE + lid, 20)
        sz = int(round(s * ppm))
        m = cv2.resize(m, (sz, sz), interpolation=cv2.INTER_NEAREST)
        x0, y0 = int(round(x * ppm)), int(round(y * ppm))
        img[y0:y0 + sz, x0:x0 + sz] = m
    bx0, by0, bx1, by1 = L["band"]
    for x in np.arange(bx0, bx1, 6.0):
        for yy in (by0, by1):
            cv2.line(img, (int(x * ppm), int(yy * ppm)), (int(min(x + 3, bx1) * ppm), int(yy * ppm)), 160, 1)
    return img


# ------------------------------------------------------------------ reading photos
def read_image(path):
    """Read a photo (any path, including non-English folder names on Windows)."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        low = str(path).lower()
        if low.endswith((".heic", ".heif")):
            raise ValueError("PackIT can't read HEIC photos. On an iPhone, set Settings > Camera > Formats to "
                             "Most Compatible, or export the photo as a JPEG.")
        raise ValueError("That file isn't a photo PackIT can read (JPEG or PNG work).")
    return img


def _shrink(img):
    h, w = img.shape[:2]
    k = min(1.0, MAX_EDGE / max(h, w))
    if k < 1.0:
        img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
    return img, k


def _corners_world(L, lid):
    for i, x, y, s in L["markers"]:
        if i == lid:
            return np.array([(x, y), (x + s, y), (x + s, y + s), (x, y + s)], np.float64)
    return None


def _rigid(src, dst):
    """Best rotation + translation taking src points onto dst (2D Procrustes). Returns 3x3."""
    cs, cd = src.mean(axis=0), dst.mean(axis=0)
    U, _, Vt = np.linalg.svd((src - cs).T @ (dst - cd))
    R = (U @ Vt).T
    if np.linalg.det(R) < 0:
        Vt[-1] *= -1
        R = (U @ Vt).T
    t = cd - R @ cs
    M = np.eye(3)
    M[:2, :2], M[:2, 2] = R, t
    return M


def _apply(M, pts):
    p = np.c_[pts, np.ones(len(pts))] @ M.T
    return p[:, :2] / p[:, 2:3]


def detect_sheet(img, paper="letter"):
    """Find the sheet's markers. Returns a fit dict:
      H        3x3 mapping pixels of `img` -> sheet mm
      pages    {page: 3x3 page-local mm -> sheet mm}
      markers  number of markers used, err_mm  rms fit error in mm
    Raises ValueError with a plain explanation when it can't."""
    if cv2 is None:
        raise RuntimeError("OpenCV isn't available.")
    small, k = _shrink(img)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    det = cv2.aruco.ArucoDetector(_dict(), params)
    corners, ids, _ = det.detectMarkers(gray)
    if ids is None or len(ids) == 0:
        raise ValueError("No markers were found. Make sure the whole marker sheet is in the photo, in focus, "
                         "and not in deep shadow.")
    L = sheet_layout(paper)
    per = {}
    for c, i in zip(corners, ids.ravel()):
        page, lid = int(i) // PER_PAGE, int(i) % PER_PAGE
        w = _corners_world(L, lid)
        if w is None or page >= MAX_PAGES:
            continue
        per.setdefault(page, []).append((c.reshape(4, 2).astype(np.float64) / k, w))
    if not per:
        raise ValueError("The markers found aren't from a %s PackIT sheet. Pick the paper size you printed on."
                         % PAPERS[paper][0])
    ref = max(per, key=lambda p: (len(per[p]), -p))
    if len(per[ref]) < 2:
        raise ValueError("Only one marker could be read. Take the photo from a little further back so more of "
                         "the sheet's markers show, and keep the camera steady.")
    pages = {p: np.eye(3) for p in per}
    # guess where each other page sits from the reference page alone, then refine everything together
    img_ref = np.concatenate([a for a, _ in per[ref]])
    w_ref = np.concatenate([b for _, b in per[ref]])
    H, _ = cv2.findHomography(img_ref, w_ref, 0)
    for _ in range(8):
        for p in per:
            if p == ref:
                continue
            ip = np.concatenate([a for a, _ in per[p]])
            wl = np.concatenate([b for _, b in per[p]])
            pages[p] = _rigid(wl, _apply(H, ip))
        ip_all = np.concatenate([a for p in per for a, _ in per[p]])
        w_all = np.concatenate([_apply(pages[p], b) for p in per for _, b in per[p]])
        H, inl = cv2.findHomography(ip_all, w_all, cv2.RANSAC, 3.0 / k)
        if H is None:
            raise ValueError("The markers couldn't be lined up. Is the sheet lying flat?")
    proj = _apply(H, ip_all)
    err = float(np.sqrt(np.mean(np.sum((proj - w_all) ** 2, axis=1))))
    if err > 1.5:
        raise ValueError("The sheet doesn't look flat in this photo (markers are off by %.1f mm). Flatten the "
                         "paper, tape pages together without overlaps, and try again." % err)
    n = int(sum(len(v) for v in per.values()))
    return {"H": H, "pages": pages, "markers": n, "err_mm": err, "paper": paper, "ref": ref}


def page_polys(fit):
    """Each detected page's outline and tool band, in sheet mm."""
    L = sheet_layout(fit["paper"])
    out = []
    for p, M in fit["pages"].items():
        bx0, by0, bx1, by1 = L["band"]
        page = _apply(M, np.array([(0, 0), (L["W"], 0), (L["W"], L["H"]), (0, L["H"])], float))
        band = _apply(M, np.array([(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)], float))
        out.append({"page": p, "outline": page, "band": band})
    return out


def rectify(img, fit, ppm=None):
    """Top-down image of the sheet(s). Returns (image, S, roi) where S maps sheet mm -> image px
    and roi marks the tool bands."""
    pp = page_polys(fit)
    allp = np.concatenate([q["outline"] for q in pp])
    x0, y0 = allp.min(axis=0)
    x1, y1 = allp.max(axis=0)
    if ppm is None:
        ppm = min(10.0, 4500.0 / max(x1 - x0, y1 - y0))
    S = np.array([[ppm, 0, -x0 * ppm], [0, ppm, -y0 * ppm], [0, 0, 1]], float)
    size = (int(math.ceil((x1 - x0) * ppm)), int(math.ceil((y1 - y0) * ppm)))
    out = cv2.warpPerspective(img, S @ fit["H"], size, flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
    roi = np.zeros((size[1], size[0]), np.uint8)
    for q in pp:
        cv2.fillPoly(roi, [np.round(_apply(S, q["band"]) * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
    # the bands of pages taped end to end join up: fill the seams between them
    if len(pp) > 1:
        k = int(max(3, ppm * (2 * MARGIN + 8))) | 1
        roi = cv2.morphologyEx(roi, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 3)))
        # ...but never past the paper itself (a gap between pages shows the table)
        paper = np.zeros_like(roi)
        for q in pp:
            cv2.fillPoly(paper, [np.round(_apply(S, q["outline"]) * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
        paper = cv2.erode(paper, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(ppm) | 1, int(ppm) | 1)))
        roi &= paper
    return out, S, roi.astype(bool), ppm


def score_map(rect, roi, ppm):
    """How un-paper-like each pixel is (0 = paper). Darker or more colourful than the local paper."""
    lab = cv2.cvtColor(rect, cv2.COLOR_BGR2LAB).astype(np.float32)
    Lc = lab[:, :, 0]
    # the paper's local brightness: a wide closing (on a 1 px/mm copy) fills in anything darker
    small = cv2.resize(Lc, None, fx=1.0 / ppm, fy=1.0 / ppm, interpolation=cv2.INTER_AREA)
    bg = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (61, 61)))
    bg = cv2.GaussianBlur(bg, (0, 0), 8)
    bg = cv2.resize(bg, (rect.shape[1], rect.shape[0]), interpolation=cv2.INTER_LINEAR)
    dark = np.clip(1.0 - Lc / np.maximum(bg, 1.0), 0, 1)
    chroma = np.hypot(lab[:, :, 1] - 128, lab[:, :, 2] - 128) / 80.0
    sc = np.maximum(dark, np.clip(chroma, 0, 1))
    sc[~roi] = 0
    return sc


def segment(rect, roi, ppm, sensitivity=0.0, keep_holes=False):
    """Mask of whatever lies on the paper inside the bands. sensitivity -1..1 (more = bigger outline)."""
    sc = score_map(rect, roi, ppm)
    vals = (sc[roi] * 255).astype(np.uint8)
    if vals.size == 0:
        return np.zeros(roi.shape, bool)
    t, _ = cv2.threshold(vals, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = max(t / 255.0, 0.10) * (1.0 - 0.45 * float(sensitivity))
    m = ((sc > t) & roi).astype(np.uint8)
    r1 = max(1, int(round(0.4 * ppm)))
    r2 = max(1, int(round(1.0 * ppm)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r1 + 1, 2 * r1 + 1)))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r2 + 1, 2 * r2 + 1)))
    m = m.astype(bool)
    if not keep_holes:
        m = TS.fill_holes(m)
    return m


def pieces(mask, ppm, min_area_mm2=60.0):
    """Separate objects in a mask, biggest first (list of masks)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    order = sorted(range(1, n), key=lambda i: -stats[i, cv2.CC_STAT_AREA])
    return [lab == i for i in order if stats[i, cv2.CC_STAT_AREA] >= min_area_mm2 * ppm * ppm]


def mask_polys(mask, S, scale_fix=1.0, keep_holes=False):
    """Outline polygons of a rectified mask in sheet mm (y down)."""
    ppm = S[0, 0]
    polys = TS.mask_outline(mask, 0.0, 0.0, 1.0, simplify=0.08 * ppm, holes=keep_holes)
    Si = np.linalg.inv(S)
    out = []
    for p in polys:
        w = _apply(Si, np.array(p, float)) * scale_fix
        out.append([(float(x), float(y)) for x, y in w])
    return out


def tool_frame(polys):
    """Turn sheet-mm polygons (y down) into the tool frame: y up, long axis along X, centred.
    Returns (polys, angle_deg)."""
    pts = np.array([p for poly in polys for p in poly], float)
    pts[:, 1] *= -1
    c = pts.mean(axis=0)
    w, vec = np.linalg.eigh(np.cov((pts - c).T))
    ax = vec[:, int(np.argmax(w))]
    ang = -math.atan2(ax[1], ax[0])
    ca, sa = math.cos(ang), math.sin(ang)
    out = []
    for poly in polys:
        q = []
        for x, y in poly:
            x, y = x - c[0], -y - c[1]
            q.append((x * ca - y * sa, x * sa + y * ca))
        out.append(q)
    allq = [p for poly in out for p in poly]
    mx = (min(p[0] for p in allq) + max(p[0] for p in allq)) / 2
    my = (min(p[1] for p in allq) + max(p[1] for p in allq)) / 2
    out = [[(x - mx, y - my) for x, y in poly] for poly in out]
    return out, math.degrees(ang)


def side_profile(side_polys, step=0.5):
    """From the side photo (tool rolled so its underside faces the sheet's bottom edge):
    stations x, z_lo(x), z_hi(x), with z = 0 at the lowest point. Sheet mm, y down."""
    pts = np.array([p for poly in side_polys for p in poly], float)
    # level the tool's length along x (small tilt only: keep which way is down)
    c = pts.mean(axis=0)
    w, vec = np.linalg.eigh(np.cov((pts - c).T))
    ax = vec[:, int(np.argmax(w))]
    if ax[0] < 0:
        ax = -ax
    ang = math.atan2(ax[1], ax[0])
    if abs(ang) > math.radians(35):
        raise ValueError("In the side photo the tool should lie along the sheet, parallel to its long edge.")
    ca, sa = math.cos(-ang), math.sin(-ang)
    rot = [[((x - c[0]) * ca - (y - c[1]) * sa, (x - c[0]) * sa + (y - c[1]) * ca) for x, y in poly]
           for poly in side_polys]
    allx = [p[0] for poly in rot for p in poly]
    x0, x1 = min(allx), max(allx)
    res = 0.2
    ys = [p[1] for poly in rot for p in poly]
    y0 = min(ys) - 1
    nx = int(math.ceil((x1 - x0) / res)) + 3
    ny = int(math.ceil((max(ys) + 1 - y0) / res)) + 3
    m = TS.rasterize(rot, x0 - res, y0, nx, ny, res)
    cols = m.any(axis=0)
    gx = x0 - res + np.arange(nx) * res
    ylo = y0 + np.argmax(m, axis=0) * res
    yhi = y0 + (ny - 1 - np.argmax(m[::-1], axis=0)) * res
    gx, ylo, yhi = gx[cols], ylo[cols], yhi[cols]
    base = yhi.max()
    xs = np.arange(gx[0], gx[-1] + 1e-9, step)
    zlo = np.interp(xs, gx, base - yhi)
    zhi = np.interp(xs, gx, base - ylo)
    return xs - xs[0], zlo, zhi


def _widths(polys, n=60):
    pts = np.array([p for poly in polys for p in poly], float)
    x0, x1 = pts[:, 0].min(), pts[:, 0].max()
    m = TS.rasterize(polys, x0, pts[:, 1].min() - 1, int((x1 - x0) / 0.5) + 2,
                     int((pts[:, 1].max() - pts[:, 1].min() + 2) / 0.5) + 2, 0.5)
    w = m.sum(axis=0).astype(float)
    idx = np.linspace(0, len(w) - 1, n).astype(int)
    return w[idx]


def ends_match(top_tool_polys, xs, zlo, zhi):
    """True if the side profile runs the same way as the top outline (compares how the width
    along the tool rises and falls with how the height does)."""
    a = _widths(top_tool_polys)
    h = zhi - zlo
    b = np.interp(np.linspace(xs[0], xs[-1], len(a)), xs, h)
    a, b = a - a.mean(), b - b.mean()
    fwd = float(np.dot(a, b))
    rev = float(np.dot(a, b[::-1]))
    return fwd >= rev


def shape_from_photos(name, top_polys, thickness=None, side=None, round_=False, swap=False, keep_holes=False,
                      category="Other", source=None):
    """top_polys: tool-frame polygons from tool_frame(). side: (xs, zlo, zhi) from side_profile(), or None
    for a flat tool of the given thickness. Returns (shape, notes)."""
    notes = []
    src = dict(source or {"type": "photo"})
    if side is None:
        if not thickness or thickness <= 0:
            raise ValueError("Type the tool's thickness, or add a side photo.")
        return TS.flat_shape(name, top_polys, thickness, src, category=category, holes=keep_holes), notes
    xs, zlo, zhi = side
    allp = [p for poly in top_polys for p in poly]
    tx0, tx1 = min(p[0] for p in allp), max(p[0] for p in allp)
    Lt, Ls = tx1 - tx0, xs[-1] - xs[0]
    if Ls <= 0:
        raise ValueError("The side photo's outline is empty.")
    if abs(Lt - Ls) / Lt > 0.04:
        notes.append("The tool measures %.1f mm long from above but %.1f mm from the side. Check both photos "
                     "show the whole tool; the top photo's length was used." % (Lt, Ls))
    if swap:
        zlo, zhi = zlo[::-1], zhi[::-1]
    x = tx0 + (xs - xs[0]) * (Lt / Ls)
    st = [{"x": float(a), "yc": 0.0, "hw": 1.0, "zlo": float(lo), "zhi": float(hi), "round": bool(round_)}
          for a, lo, hi in zip(x, zlo, zhi)]
    res = TS.RES
    y0 = min(p[1] for p in allp) - 2 * res
    x0 = tx0 - 2 * res
    nx = int(math.ceil((tx1 - x0) / res)) + 3
    ny = int(math.ceil((max(p[1] for p in allp) - y0) / res)) + 3
    mask = TS.rasterize(top_polys, x0, y0, nx, ny, res)
    if not keep_holes:
        mask = TS.fill_holes(mask)
    sh = TS.from_stations(name, st, src, category=category, mask=mask, mask_x0=x0, mask_y0=y0,
                          outline=top_polys if keep_holes else TS._outer_only(top_polys))
    return sh, notes
