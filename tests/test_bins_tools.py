"""Tool shapes, tool trays and the photo method."""

import json
import math

import cv2
import manifold3d as m3d
import numpy as np
import pytest

from packit.bins import geometry as G
from packit.bins import model as M
from packit.bins import photo as P
from packit.bins import toolshape as T
from packit.bins import tooltray as TT


def _mesh(man):
    me = man.to_mesh()
    return np.asarray(me.vert_properties)[:, :3].astype(float), np.asarray(me.tri_verts)


# ------------------------------------------------------------------ shapes
@pytest.mark.parametrize("key", list(T.TEMPLATES))
def test_every_template_builds(key):
    s = T.shape_from_template(key, {})
    L, W, H = s["size"]
    assert L > 0 and W > 0 and H > 0
    b, t, m, *_ = T.grids(s)
    assert m.any() and np.nanmin(b) == pytest.approx(0, abs=0.01)
    assert np.nanmax(t) == pytest.approx(H, abs=0.05)
    json.dumps(s)


def test_screwdriver_cradle_follows_the_handle():
    p = T.template_defaults("screwdriver")
    s = T.shape_from_template("screwdriver", p)
    assert s["size"][0] == pytest.approx(p["shaft_l"] + p["handle_l"], abs=0.3)
    assert s["size"][1] == pytest.approx(p["handle_d"], abs=0.3)
    b, t, m, x0, y0, res = T.grids(s)
    mid = m.shape[0] // 2
    xs = x0 + np.arange(m.shape[1]) * res
    shaft = b[mid, np.argmin(np.abs(xs - (xs[0] + 50)))]
    handle = b[mid, np.argmin(np.abs(xs - (xs[0] + p["shaft_l"] + 0.65 * p["handle_l"])))]
    # the shaft hangs above the table, the handle rests on it
    assert handle == pytest.approx(0, abs=0.1)
    assert shaft == pytest.approx(p["handle_d"] / 2 - p["shaft_d"] / 2, abs=0.2)


def test_bad_template_numbers_are_explained():
    p = T.template_defaults("nutdriver")
    p["socket_l"] = 200
    assert T.check_params("nutdriver", p)
    p = T.template_defaults("bit")
    p["d"] = 0
    assert T.check_params("bit", p)


def test_save_and_load_round_trip():
    s = T.shape_from_template("wrench", {})
    s2 = T.load_text(T.save_text(s))
    assert T.shape_hash(s) == T.shape_hash(s2)
    with pytest.raises(ValueError):
        T.load_text('{"kind": "something else"}')


@pytest.mark.parametrize("ang", [0, 17, 45])
def test_scan_sizes_are_true(ang):
    v, f = _mesh(m3d.Manifold.cube((80, 30, 5)).translate((0.1, 0.1, 0)).rotate((0, 0, ang)))
    s = T.shape_from_mesh(v, f, T.lay_flat(v, f))
    assert s["size"][0] == pytest.approx(80, abs=0.3)
    assert s["size"][1] == pytest.approx(30, abs=0.3)
    assert s["size"][2] == pytest.approx(5, abs=0.05)


def test_lay_flat_lays_a_rod_down():
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64))          # standing on its end
    s = T.shape_from_mesh(v, f, T.lay_flat(v, f))
    assert s["size"][0] == pytest.approx(150, abs=0.3)
    assert s["size"][2] == pytest.approx(24, abs=0.3)
    b, t, m, *_ = T.grids(s)
    assert np.nanmax(b) > 10                                       # the underside curves


def test_open_scan_still_works():
    # half a cylinder shell, open on top: a typical one-sided scan of the underside
    v, f = _mesh(m3d.Manifold.cylinder(100, 10, 10, 48).rotate((0, 90, 0)))
    keep = np.nonzero(v[f].mean(axis=1)[:, 2] < 0)[0]
    s = T.shape_from_mesh(v, f[keep], T.long_axis_rotation(v))
    assert s["size"][0] == pytest.approx(100, abs=0.5)
    assert s["size"][1] == pytest.approx(20, abs=0.6)


def test_check_a_size_rescales():
    s = T.shape_from_template("flat", {"length": 100})
    k = T.resized(s, 1.02)
    assert k["size"][0] == pytest.approx(102, abs=0.01)


# ------------------------------------------------------------------ trays
def _tray(kind="gf", u=(5, 3), tools=("screwdriver", "wrench", "socket")):
    doc = M.Doc()
    w, d = (u[0] * M.GF - M.GFGAP, u[1] * M.GF - M.GFGAP) if kind == "gf" else u
    b = M.new_bin(1, 0.5, 0.5, w, d, kind=kind, handle="none")
    doc.level(0)["bins"].append(b)
    for k in tools:
        TT.add_tool(doc, b, T.shape_from_template(k, {}))
    return doc, b


def test_tray_arranges_and_builds():
    doc, b = _tray()
    ok, need = TT.arrange(doc, b)
    assert ok, need
    assert TT.problems(doc, b) == []
    solid, notes = G.tool_tray_solid(doc, b)
    assert solid.status() == m3d.Error.NoError and solid.volume() > 0
    n = TT.numbers(doc, b)
    assert n["H"] % 7 == 0
    assert n["seat"] >= n["need"] - 1e-6       # a bin on top clears the tallest tool
    assert doc.bin_height(b) == n["H"]


def test_pocket_is_shaped_like_the_screwdriver():
    doc, b = _tray(tools=("screwdriver",))
    TT.arrange(doc, b)
    solid, _ = G.tool_tray_solid(doc, b)
    n = TT.numbers(doc, b)
    t = b["tools"][0]
    sh = TT.shape(doc, t["ref"])
    clr = T.defaults(sh)["clearance"]
    sink = sh["size"][2] * T.defaults(sh)["sinkPct"] / 100
    # cut a section along the screwdriver's axis
    sec = solid.rotate((90, 0, 0)).slice(t["y"])
    polys = [np.array(p) for p in sec.to_polygons()]
    x_handle = t["x"] + sh["size"][0] / 2 - 0.35 * 100      # widest part of the handle
    x_shaft = t["x"] - sh["size"][0] / 2 + 50

    def top_at(x):
        hi = -1e9
        for p in polys:
            for i in range(len(p)):
                a, c = p[i], p[(i + 1) % len(p)]
                if (a[0] - x) * (c[0] - x) <= 0 and a[0] != c[0]:
                    z = a[1] + (c[1] - a[1]) * (x - a[0]) / (c[0] - a[0])
                    zz = -z   # the rotation flips z
                    if zz < n["insert"] + 0.01:
                        hi = max(hi, zz)
        return hi
    floor_handle = top_at(x_handle)
    floor_shaft = top_at(x_shaft)
    assert floor_handle == pytest.approx(n["insert"] - sink - clr, abs=0.6)
    assert floor_shaft > floor_handle + 8          # the shaft rests higher than the handle


def test_close_tools_are_flagged():
    doc, b = _tray(tools=("wrench", "wrench"))
    b["tools"][0].update(x=b["w"] / 2, y=b["d"] / 2)
    b["tools"][1].update(x=b["w"] / 2, y=b["d"] / 2 + 31.0)
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert any("thinner" in m or "overlap" in m for m in msgs)
    b["tools"][1].update(y=b["d"] / 2 + 40.0)
    assert not any("thinner" in m or "overlap" in m for m, _ in TT.problems(doc, b))


def test_size_to_tools_grows_gridfinity_in_whole_units():
    doc, b = _tray(u=(2, 1))
    TT.arrange(doc, b)
    TT.size_to_tools(doc, b)
    u, v = M.Doc.gf_units(b)
    assert b["w"] == u * M.GF - M.GFGAP and b["d"] == v * M.GF - M.GFGAP
    assert TT.problems(doc, b) == []


def test_wall_modes_and_finger_access():
    doc, b = _tray(kind="fixed", u=(240, 130))
    TT.arrange(doc, b)
    for mode in ("clear", "flush", "custom"):
        b["tray"].update(walls=mode, wallH=30.0)
        b["tray"]["channel"] = "y"
        b["tools"][1]["grab"] = "end_a"
        s, notes = G.tool_tray_solid(doc, b)
        assert s.status() == m3d.Error.NoError and not s.is_empty()
    b["tray"].update(walls="flush")
    assert not TT.numbers(doc, b)["stacking"]


def test_tray_parts_and_layout_file():
    doc, b = _tray()
    TT.arrange(doc, b)
    kinds = [p["kind"] for p in G.parts_for(doc)]
    assert "tool" in kinds and "plate" in kinds
    doc2 = M.Doc.from_json(doc.to_json())
    b2 = doc2.find(1)
    assert len(b2["tools"]) == 3 and len(doc2.d["tools"]) == 3
    assert TT.problems(doc2, b2) == []
    svg = TT.svg(doc2, b2)
    assert svg.startswith("<?xml") and "<path" in svg


# ------------------------------------------------------------------ photos
def _fake_photo(tool_rect, pages=2, ppm=8):
    p = [P.sheet_image("letter", k, ppm) for k in range(pages)]
    h, w = p[0].shape
    sheet = np.full((h + 40, w * pages + 40), 120, np.uint8)
    for k in range(pages):
        sheet[20:20 + h, 20 + k * w:20 + (k + 1) * w] = p[k]
    img = cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR)
    x0, y0, L, W = tool_rect
    pts = np.array(T._rrect(x0, y0, x0 + L, y0 + W, min(10, W / 2 - 0.1)))
    cv2.fillPoly(img, [np.round((pts * ppm + 20) * 16).astype(np.int32)], (40, 40, 180), cv2.LINE_AA, 4)
    H, Wd = img.shape[:2]
    src = np.float32([[0, 0], [Wd, 0], [Wd, H], [0, H]])
    dst = np.float32([[Wd * 0.04, H * 0.08], [Wd * 0.96, 0], [Wd, H], [0, H * 0.96]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (Wd, H), borderValue=(90, 90, 90))


def test_photo_across_two_pages_measures_true():
    img = _fake_photo((80, 96, 260, 24))
    fit = P.detect_sheet(img, "letter")
    assert len(fit["pages"]) == 2 and fit["err_mm"] < 0.3
    rect, S, roi, ppm = P.rectify(img, fit)
    pcs = P.pieces(P.segment(rect, roi, ppm), ppm)
    assert len(pcs) == 1
    tp, _ = P.tool_frame(P.mask_polys(pcs[0], S))
    a = np.array([p for q in tp for p in q])
    L, W = a.max(axis=0) - a.min(axis=0)
    assert L == pytest.approx(260, abs=0.5)
    assert W == pytest.approx(24, abs=0.5)
    sh, notes = P.shape_from_photos("bar", tp, thickness=6)
    assert sh["flat"] and sh["size"][2] == 6


def test_no_markers_is_explained():
    with pytest.raises(ValueError, match="No markers"):
        P.detect_sheet(np.full((400, 600, 3), 200, np.uint8))


def test_side_photo_gives_the_screwdriver_curve():
    ref = T.shape_from_template("screwdriver", {})
    prof = T.template_profile("screwdriver", {})
    side = [[(x + 40, 150 - z) for x, z in prof]]
    xs, zlo, zhi = P.side_profile(side)
    top, _ = P.tool_frame([[(x, -y) for x, y in ref["outline"][0]]])
    swap = not P.ends_match(top, xs, zlo, zhi)
    sh, notes = P.shape_from_photos("sd", top, side=(xs, zlo, zhi), round_=True, swap=swap)
    assert sh["size"] == pytest.approx(ref["size"], abs=0.5)
    b1, *_ = T.grids(sh)
    b0, *_ = T.grids(ref)
    assert np.nanmean(b1) == pytest.approx(np.nanmean(b0), abs=0.5)
