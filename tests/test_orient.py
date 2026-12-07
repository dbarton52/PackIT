"""Orienting a scan: picking faces, setting directions, finding a round tool's axis."""

import math
import os

import numpy as np
import pytest

from packit.bins import meshio
from packit.bins import orient as O
from packit.bins import toolshape as TS

# a nail set: striking cap, a collar, the grip, a step, then a taper to the point
XS = np.array([0, 6, 7, 14, 15, 85, 86, 95, 130], float)
RS = np.array([4, 4, 9.5, 9.5, 7, 7, 4, 3.5, 1.2], float)


def nail_set(half=False, base=False, R=None, shift=(0, 0, 0)):
    xs = np.linspace(0, 130, 261)
    rs = np.interp(xs, XS, RS)
    v, f = O.lathe(xs, rs, n=96)
    if half:          # only the top half was scanned
        keep = v[f].mean(axis=1)[:, 2] > -1.0
        f = f[keep]
    if base:          # and the scanner closed it with a flat sheet where it lay
        Rm = RS.max()
        gx, gy = np.meshgrid(np.linspace(0, 130, 66), np.linspace(-Rm, Rm, 11))
        pv = np.stack([gx.ravel(), gy.ravel(), np.full(gx.size, -Rm)], axis=1)
        nx = gx.shape[1]
        quads = []
        for j in range(gx.shape[0] - 1):
            for i in range(nx - 1):
                a = j * nx + i
                quads += [(a, a + 1, a + nx + 1), (a, a + nx + 1, a + nx)]
        f = np.vstack([f, np.array(quads) + len(v)])
        v = np.vstack([v, pv])
    if R is not None:
        v = v @ np.asarray(R).T
    return v + np.asarray(shift, float), f


R_ODD = TS.rot_xyz(37, -58, 121)


def test_lathe_is_closed_and_outward():
    v, f = O.lathe(XS, RS)
    tri = v[f]
    vol = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6
    want = sum(math.pi / 3 * (XS[i + 1] - XS[i]) * (RS[i] ** 2 + RS[i] * RS[i + 1] + RS[i + 1] ** 2)
               for i in range(len(XS) - 1))
    assert vol == pytest.approx(want, rel=0.01)


def test_ray_pick_and_patch_plane():
    v, f = O.lathe(XS, RS, n=64)
    k, p = O.ray_pick(v, f, (200, 0, 0), (-1, 0, 0))     # straight at the pointed end
    assert k is not None and p[0] == pytest.approx(130, abs=1e-6)
    k, p = O.ray_pick(v, f, (-50, 1, 0.5), (1, 0, 0))    # the striking end, a flat disc
    pl = O.patch_plane(v, f, k, p)
    assert np.dot(pl["normal"], (-1, 0, 0)) > 0.999
    assert pl["rms"] < 0.01
    assert O.ray_pick(v, f, (0, 100, 0), (0, 1, 0)) == (None, None)


def test_rotation_with_a_lock_keeps_the_first_direction():
    up = np.array([0, 0, 1.0])
    n = O.unit((0.3, -0.8, 0.2))
    R = O.rotation_to(n, (1, 0, 0), lock=up)
    assert R @ up == pytest.approx(up, abs=1e-9)
    m = R @ n
    assert m[1] == pytest.approx(0, abs=1e-9) and m[0] > 0
    # setting the locked direction again only turns it end for end
    R = O.rotation_to((-1, 0, 0), (1, 0, 0), lock=(1, 0, 0))
    assert R @ np.array([1.0, 0, 0]) == pytest.approx((-1, 0, 0), abs=1e-9)
    assert np.linalg.det(R) == pytest.approx(1)


def test_flat_base_found_only_when_its_there():
    v, f = nail_set(half=True, base=True, R=R_ODD)
    b = O.find_flat_base(v, f)
    assert b is not None
    assert np.dot(b["normal"], R_ODD @ np.array([0, 0, -1.0])) > 0.99      # points away from the tool
    v, f = nail_set(R=R_ODD)
    assert O.find_flat_base(v, f) is None


@pytest.mark.parametrize("half,base", [(False, False), (True, False), (True, True)])
def test_round_tool_measures_the_profile(half, base):
    v, f = nail_set(half=half, base=base, R=R_ODD, shift=(40, -12, 300))
    rt = O.round_tool(v, f)
    xs, rs = rt["xs"] - rt["xs"][0], rt["rs"]
    assert xs[-1] == pytest.approx(130, abs=1.0)
    # the axis lies along X
    assert abs((rt["R"] @ R_ODD @ np.array([1.0, 0, 0]))[0]) == pytest.approx(1, abs=1e-3)
    flip = (rt["R"] @ R_ODD @ np.array([1.0, 0, 0]))[0] < 0
    want = np.interp(130 - xs if flip else xs, XS, RS)
    inner = (xs > 2) & (xs < 128) & (np.abs(np.diff(np.interp(xs, XS, RS), prepend=0)) < 0.2)
    err = np.abs(rs - want)[inner]
    assert np.median(err) < 0.15
    assert rt["quality"] < 0.03
    sh = TS.from_stations("nail set", O.stations(rt["xs"], rt["rs"]), {"type": "scan", "round": True})
    assert sh["size"][0] == pytest.approx(130, abs=1.5)
    assert sh["size"][1] == pytest.approx(19, abs=0.6)


def test_side_profile_and_drop_specks():
    v, f = O.lathe(XS, RS)
    sh = TS.shape_from_mesh(v, f, name="t")
    poly = O.side_profile(sh)[0]
    zs = [p[1] for p in poly]
    assert max(zs) - min(zs) == pytest.approx(19, abs=0.5)
    # a loose speck floating off to the side goes
    sv = np.array([[300, 0, 0], [301, 0, 0], [300, 1, 0]], float)
    f2 = O.drop_specks(np.vstack([v, sv]), np.vstack([f, [[len(v), len(v) + 1, len(v) + 2]]]))
    assert len(f2) == len(f)


def test_orient_dialog_click_and_set(tmp_path):
    from packit.bins.ui.orient_dialog import OrientDialog
    v, f = nail_set(half=True, base=True, R=R_ODD)
    dlg = OrientDialog(None, v, f, path=str(tmp_path / "nail.stl"), standalone=True)
    assert dlg.drop.isChecked()
    dlg.round_axis()
    assert dlg.round is not None
    # click the striking end and say it points right
    vv = dlg._placed()
    end = np.argmin(vv[:, 0]) if (dlg.R @ R_ODD @ np.array([1.0, 0, 0]))[0] > 0 else np.argmax(vv[:, 0])
    tip = vv[np.unique(dlg.faces())]
    xmin, xmax = tip[:, 0].min(), tip[:, 0].max()
    striking_left = (dlg.R @ R_ODD @ np.array([1.0, 0, 0]))[0] > 0
    o = np.array([xmin - 50, 0.5, vv[:, 2].max() * 0.6]) if striking_left else \
        np.array([xmax + 50, 0.5, vv[:, 2].max() * 0.6])
    # aim at the axis height of the striking cap
    cz = (tip[:, 2].max() + tip[:, 2].min()) / 2
    o[2] = cz + 1.0
    d = (1, 0, 0) if striking_left else (-1, 0, 0)
    assert dlg.pick_ray(o, d)
    assert dlg.assign("Right end (+X)")
    # the striking end (x = 0 on the tool) now points +X, and the axis still runs along X
    ax = dlg.R @ R_ODD @ np.array([1.0, 0, 0])
    assert ax[0] == pytest.approx(-1, abs=1e-3)
    assert dlg.round is not None
    assert dlg.round["rs"][-1] == pytest.approx(4, abs=0.4)        # cap end is now on the right
    out = [dlg.save_stl(str(tmp_path / "o.stl")), dlg.save_round(str(tmp_path / "r.stl")),
           dlg.save_top(str(tmp_path / "t.svg")), dlg.save_side(str(tmp_path / "s.svg"))]
    assert all(p and os.path.getsize(p) > 100 for p in out)
    vo, fo = meshio.load_mesh(out[0])[:2]
    vo = np.asarray(vo)
    assert vo[:, 2].min() == pytest.approx(0, abs=1e-3)
    assert vo[:, 0].max() - vo[:, 0].min() == pytest.approx(130, abs=1)
    dlg.reset()
    assert np.allclose(dlg.R, np.eye(3))


def test_orient_dialog_two_faces_set_the_roll(tmp_path):
    """A block: set its top face up, then its end face right; the first stays put."""
    from packit.bins.ui.orient_dialog import OrientDialog
    import manifold3d as m3d
    box = m3d.Manifold.cube((60, 20, 8)).to_mesh()
    v = np.asarray(box.vert_properties, float)[:, :3] @ R_ODD.T
    f = np.asarray(box.tri_verts, np.int64)
    dlg = OrientDialog(None, v, f)
    top = R_ODD @ np.array([0, 0, 1.0])      # the 60 x 20 face we call the top
    end = R_ODD @ np.array([1.0, 0, 0])      # the 20 x 8 end
    centre = R_ODD @ np.array([30, 10, 4.0])

    def aim(normal):
        vv = dlg._placed()
        c = (centre @ dlg.R.T) - dlg._off
        nn = dlg.R @ normal
        return c + nn * 100, -nn

    assert dlg.pick_ray(*aim(top))
    dlg.assign("Up (+Z)")
    assert dlg.R @ top == pytest.approx((0, 0, 1), abs=1e-6)
    assert dlg.pick_ray(*aim(end))
    dlg.assign("Right end (+X)")
    assert dlg.R @ top == pytest.approx((0, 0, 1), abs=1e-6)
    assert dlg.R @ end == pytest.approx((1, 0, 0), abs=1e-6)


def test_scan_dialog_round_option(tmp_path):
    from packit.bins import model as BM
    from packit.bins.ui.tool_maker import ScanToolDialog
    v, f = nail_set(half=True, base=True, R=R_ODD, shift=(10, 20, 30))
    p = str(tmp_path / "nailset.stl")
    meshio.write_stl(p, [("scan", v, f)])
    dlg = ScanToolDialog(None, BM.Doc(), p)
    dlg._load(p)
    dlg.round.setChecked(True)
    sh = dlg.shape
    assert sh["source"].get("round")
    L, W, H = sh["size"]
    assert L == pytest.approx(130, abs=1.5) and W == pytest.approx(19, abs=0.6) and H == pytest.approx(19, abs=0.6)
