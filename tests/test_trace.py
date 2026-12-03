import numpy as np

from packit import model as M
from packit import poly as PL
from packit import trace as TR


def _photo():
    """A dark spanner shape on light paper."""
    h, w = 200, 420
    yy, xx = np.mgrid[0:h, 0:w]
    tool = ((xx > 80) & (xx < 340) & (abs(yy - 100) < 14)) | ((xx - 80) ** 2 + (yy - 100) ** 2 < 45 ** 2) | \
        ((xx - 340) ** 2 + (yy - 100) ** 2 < 38 ** 2)
    img = np.full((h, w, 3), 235, np.uint8)
    img[tool] = 35
    return img


def test_trace_a_photo():
    g = TR.to_gray(_photo())
    out = TR.trace_gray(g, TR.otsu(g), smooth=1.0)
    assert out and len(out) > 12
    x0, y0, w, h = PL.bbox(out)
    assert 335 < w < 345 and 85 < h < 95


def test_holder_params_scale_and_clearance():
    g = TR.to_gray(_photo())
    out = TR.trace_gray(g, TR.otsu(g), smooth=1.0)
    p = TR.holder_params(out, length_mm=250, clearance=1.5)
    x0, y0, w, h = PL.bbox(p["pts"])
    assert abs(w - 253) < 2
    assert abs(p["ow"] - (w + 2 * M.EDGE)) < 0.05
    geo = M.geom("outline", p)
    assert geo["w"] == p["ow"] and geo["cuts"][0]["t"] == "p"


def test_upright_outline_is_laid_lengthwise():
    pts = [(0, 0), (20, 0), (20, 200), (0, 200)]
    p = TR.holder_params(pts, scale=1.0, clearance=0)
    assert p["ow"] > p["od"]


def test_dxf_outline(tmp_path):
    f = tmp_path / "t.dxf"
    lines = ["0", "SECTION", "2", "ENTITIES", "0", "LWPOLYLINE", "8", "0", "90", "4", "70", "1"]
    for x, y in ((0, 0), (120, 0), (120, 30), (0, 30)):
        lines += ["10", str(x), "20", str(y)]
    lines += ["0", "ENDSEC", "0", "EOF"]
    f.write_text("\n".join(lines))
    pts = TR.dxf_outline(str(f))
    x0, y0, w, h = PL.bbox(pts)
    assert (w, h) == (120, 30)
