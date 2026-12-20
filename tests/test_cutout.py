"""Scans open at the bottom, and editing a tool's cutout."""

import manifold3d as m3d
import numpy as np
import pytest

from packit.bins import geometry as G
from packit.bins import model as M
from packit.bins import toolshape as T
from packit.bins import tooltray as TT


def _mesh(man):
    me = man.to_mesh()
    return np.asarray(me.vert_properties)[:, :3].astype(float), np.asarray(me.tri_verts)


def _open_bottom(man):
    """A scan of a tool that never saw the side it rested on: drop the faces on the table."""
    v, f = _mesh(man)
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1)[:, None]
    keep = ~((tri[:, :, 2].max(axis=1) < 0.01) & (n[:, 2] < -0.9))
    return v, f[keep]


def _block():
    man = m3d.Manifold.cube((120, 40, 25)).translate((-60, -20, 0))
    return (man + m3d.Manifold.cylinder(15, 12, 12, 48).translate((40, 0, 25))).refine(4)


def test_open_bottom_scan_has_no_island():
    v, f = _open_bottom(_block())
    s = T.shape_from_mesh(v, f, np.eye(3))
    fb, miss = T.floor_map(s)
    assert T.open_bottom_share(s) > 0.75             # the scanner saw no underside under most of it
    assert np.nanmax(fb) < 0.5                       # so the pocket goes straight down all over


def test_closed_and_underside_only_scans_are_left_alone():
    v, f = _mesh(_block())
    assert T.open_bottom_share(T.shape_from_mesh(v, f, np.eye(3))) == 0
    rod = m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0))
    v, f = _mesh(rod)
    s = T.shape_from_mesh(v, f, np.eye(3))
    assert T.open_bottom_share(s) == 0
    assert np.nanmax(T.floor_map(s)[0]) > 10          # the round underside still curves
    # just the underside, open on top (scanned from below): the sheet is the underside
    keep = np.nonzero(v[f].mean(axis=1)[:, 2] < 0)[0]
    s = T.shape_from_mesh(v, f[keep], np.eye(3))
    assert T.open_bottom_share(s) == 0
    assert np.nanmax(T.floor_map(s)[0]) > 8


def test_top_half_of_a_round_tool_goes_straight_down_inside():
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    keep = np.nonzero(v[f].mean(axis=1)[:, 2] > -4)[0]           # the scanner saw down to 4 mm below the middle
    s = T.shape_from_mesh(v, f[keep], np.eye(3))
    assert T.open_bottom_share(s) > 0.6


def _tray_with(shape):
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, 4 * M.GF - M.GFGAP, 2 * M.GF - M.GFGAP, kind="gf", handle="none")
    doc.level(0)["bins"].append(b)
    TT.add_tool(doc, b, shape)
    b["tools"][0].update(x=b["w"] / 2, y=b["d"] / 2, grab="none")
    return doc, b


def _floor_under(solid, x, y, below):
    """Height of the material under (x, y), cutting down from `below`."""
    probe = m3d.Manifold.cylinder(below, 0.4, 0.4, 12).translate((x, y, 0))
    hit = solid ^ probe
    return hit.bounding_box()[5] if not hit.is_empty() else 0.0


def test_open_bottom_pocket_is_cut_to_full_depth():
    v, f = _open_bottom(_block())
    sh = T.shape_from_mesh(v, f, np.eye(3))
    doc, b = _tray_with(sh)
    solid, notes = G.tool_tray_solid(doc, b)
    n = TT.numbers(doc, b)
    o = TT.tool_opts(doc, b, b["tools"][0])
    want = n["insert"] - o[2] - o[1]
    for dx in (-40, 0, 25):
        assert _floor_under(solid, b["w"] / 2 + dx, b["d"] / 2, n["insert"]) == pytest.approx(want, abs=0.7)


def _as_saved_before(v, f):
    """The tool as PackIT saved it before it looked for a missing underside."""
    bot, top, hit, x0, y0 = T.sample_mesh(v, f, T.RES)
    mask = T.fill_holes(hit)
    bot = T._spread(np.nan_to_num(bot, nan=0.0), hit & mask)
    top = T._spread(np.nan_to_num(top, nan=0.0), hit & mask)
    return T.from_maps("old", bot, top, mask, x0, y0, T.RES, {"type": "scan"})


def test_old_saved_open_bottom_tools_are_fixed_too():
    v, f = _open_bottom(_block())
    sh = T.load_text(T.save_text(_as_saved_before(v, f)))
    b, *_ = T.grids(sh)
    assert np.nanmedian(b) > 20                        # the old maps have the island...
    assert T.open_bottom_share(sh) > 0.9               # ...which is found when the pocket is cut
    assert np.nanmax(T.floor_map(sh)[0]) < 0.01
    doc, bb = _tray_with(sh)
    solid, _ = G.tool_tray_solid(doc, bb)
    n = TT.numbers(doc, bb)
    o = TT.tool_opts(doc, bb, bb["tools"][0])
    assert _floor_under(solid, bb["w"] / 2, bb["d"] / 2, n["insert"]) == pytest.approx(
        n["insert"] - o[2] - o[1], abs=0.7)
    # old closed and underside-only tools are left as they were
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    assert T.open_bottom_share(_as_saved_before(v, f)) == 0
    keep = np.nonzero(v[f].mean(axis=1)[:, 2] < 0)[0]
    assert T.open_bottom_share(_as_saved_before(v, f[keep])) == 0


def test_flat_floor_and_edits():
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    sh = T.shape_from_mesh(v, f, np.eye(3))
    flat = T.edited(sh, {"floor": "flat"})
    assert T.floor_mode(flat) == "flat" and np.nanmax(T.floor_map(flat)[0]) == 0
    assert flat["id"] == sh["id"] and T.is_edited(flat)
    # erase the left 30 mm, then the tool is 120 long and moved so the rest stays put
    er = T.edited(sh, {"paint": [{"op": "erase", "r": 16, "pts": [(-90, 0), (-60, -15), (-60, 15), (-60, 0)]}]})
    assert er["size"][0] < 140
    sx, _ = T.base_shift(er)
    assert sx > 5
    t = {"x": 100.0, "y": 50.0, "rot": 0.0, "mirror": False}
    T.keep_in_place(t, sh, er)
    assert t["x"] == pytest.approx(100 + sx)
    t = {"x": 100.0, "y": 50.0, "rot": 90.0, "mirror": False}
    T.keep_in_place(t, sh, er)
    assert t["y"] == pytest.approx(50 + sx) and t["x"] == pytest.approx(100, abs=1e-6)
    # add a lump and fill a gap
    add = T.edited(sh, {"paint": [{"op": "add", "r": 5, "pts": [(0, 12), (0, 25)]}]})
    assert add["size"][1] > 24 + 10
    # smoothing and straightening keep the size, give fewer outline points
    sm = T.edited(sh, {"smooth": 2})
    st = T.edited(sh, {"smooth": 2, "straighten": 1.0})
    assert sum(len(p) for p in st["outline"]) < sum(len(p) for p in sm["outline"])
    assert st["size"][0] == pytest.approx(150, abs=1.5)
    # going back to the scan as it came in
    back = T.reset_edits(er)
    assert back["size"][0] == pytest.approx(150, abs=0.5) and not T.is_edited(back)
    assert T.base_shift(back) == (0.0, 0.0)
    # edits from an edited shape start again from the original, so they don't pile up
    again = T.edited(er, {"floor": "flat"})
    assert again["size"][0] == pytest.approx(150, abs=0.5)
    with pytest.raises(ValueError):
        T.edited(sh, {"paint": [{"op": "erase", "r": 200, "pts": [(0, 0)]}]})


def test_biggest_piece_drops_specks():
    man = m3d.Manifold.cube((80, 30, 6)).translate((-40, -15, 0)) + m3d.Manifold.cube((9, 9, 2)).translate((50, 0, 0))
    v, f = _mesh(man)
    sh = T.shape_from_mesh(v, f, np.eye(3))
    assert sh["size"][0] > 90
    assert T.edited(sh, {"biggest": True})["size"][0] == pytest.approx(80, abs=0.6)


def test_replace_shape_keeps_pockets_in_place():
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    sh = T.shape_from_mesh(v, f, np.eye(3))
    doc, b = _tray_with(sh)
    x0 = b["tools"][0]["x"]
    er = T.edited(sh, {"paint": [{"op": "erase", "r": 16, "pts": [(-90, 0), (-60, 0)]}]})
    TT.replace_shape(doc, er)
    assert doc.d["tools"][sh["id"]]["edits"]["paint"]
    assert b["tools"][0]["x"] == pytest.approx(x0 + T.base_shift(er)[0])


def test_cutout_editor_round_trip(qapp):
    from packit.bins.ui.cutout_editor import CutoutEditor
    v, f = _open_bottom(_block())
    sh = T.shape_from_mesh(v, f, np.eye(3))
    doc, b = _tray_with(sh)
    ed = CutoutEditor(None, doc, sh, note="note")
    ed.show()
    qapp.processEvents()
    assert "no underside" in ed._floor_note.text()
    ed._set("smooth", 1.5)
    ed._rebuild()
    ed._stroked({"op": "erase", "r": 3, "pts": [(-55, 15), (-45, 15)]})
    ed._set_dfl("clearance", 1.0)
    ed._undo_stroke()
    assert ed.edits["paint"] == []
    ed._stroked({"op": "erase", "r": 3, "pts": [(-55, 15), (-45, 15)]})
    ed.canvas.repaint()
    ed._apply()
    r = ed.result
    assert r["id"] == sh["id"] and r["edits"]["smooth"] == 1.5 and len(r["edits"]["paint"]) == 1
    assert T.defaults(r)["clearance"] == 1.0
    ed2 = CutoutEditor(None, doc, r)
    assert ed2.edits["smooth"] == 1.5
    ed2._reset()
    ed2._apply()
    assert not T.is_edited(ed2.result)


@pytest.mark.parametrize("flip", [False, True])
def test_faces_pointing_inward_are_understood(flip):
    v, f = _open_bottom(_block())
    if flip:
        f = f[:, ::-1]
    assert T.open_bottom_share(T.shape_from_mesh(v, f, np.eye(3))) > 0.75
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    if flip:
        f = f[:, ::-1]
    s = T.shape_from_mesh(v, f, np.eye(3))
    assert T.open_bottom_share(s) == 0 and np.nanmax(T.floor_map(s)[0]) > 10
    keep = np.nonzero(v[f].mean(axis=1)[:, 2] < 0)[0]
    s = T.shape_from_mesh(v, f[keep], np.eye(3))
    assert T.open_bottom_share(s) == 0 and np.nanmax(T.floor_map(s)[0]) > 8


def _bumpy_sides():
    """An open-bottom block whose scanned sides caught bumps of noise partway up the walls."""
    man = _block()
    for x in range(-50, 51, 10):
        for y, z in ((-20, 6 + (x + 50) % 17), (20, 18 - (x + 50) % 11)):
            man = man + m3d.Manifold.sphere(1.5, 16).translate((x, y, z))
    man = man + m3d.Manifold.cube((0.8, 6, 3)).translate((-60.4, -3, 14))     # a little ledge on an end
    return _open_bottom(man)


def test_scan_noise_on_the_sides_leaves_no_spikes_on_the_pocket_wall():
    v, f = _bumpy_sides()
    s = T.shape_from_mesh(v, f, np.eye(3))
    b, t, m, *_ = T.grids(s)
    raw = np.where(m & ~((T.decode_map(s["nounder"], s["nx"], s["ny"]) > 0.5) & m), b, 0.0)
    assert np.nanmax(raw) > 5                         # the bumps read as underside, standing up in the pocket
    fb, miss = T.floor_map(s)
    assert np.nanmax(fb) < 0.5                        # ...and are cleaned off: the floor is flat to the wall
    assert T.open_bottom_share(s) > 0.75


def test_floor_clean_up_only_lowers_the_floor():
    rng = np.random.default_rng(3)
    m = np.ones((80, 120), bool)
    m[:, :6] = False
    fb = rng.uniform(0, 3, m.shape).astype(np.float32)
    fb[40, 30:90] = 30                               # a thin wall of scan
    miss = np.zeros_like(m)
    miss[20:60, 20:100] = True
    fb[miss] = 0
    out, miss2 = T.clean_floor(fb, miss, m, 0.25)
    assert np.all(out[m] <= fb[m] + 1e-6)
    assert out[40, 30:90].max() < 3.5
    assert (miss2 >= miss).all()


def test_spike_clean_up_spares_a_round_underside():
    v, f = _mesh(m3d.Manifold.cylinder(150, 12, 12, 64).rotate((0, 90, 0)))
    s = T.shape_from_mesh(v, f, np.eye(3))
    b, _, m, *_ = T.grids(s)
    fb, _ = T.floor_map(s)
    mid = m.shape[1] // 2
    col = m[:, mid]
    # the curve up to the edge is kept (within a cell's slope), not flattened
    assert np.nanmax(fb[col, mid]) > 0.8 * np.nanmax(b[col, mid])
