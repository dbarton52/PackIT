"""The stacking rim of a shaped holder: its thickness, and the ribs that keep it from bowing outward."""
import copy

import manifold3d as m3d
import pytest

from packit import model as PM
from packit import shaped
from packit import solids as S
from packit.bins import toolshape as T
from packit.bins import tooltray as TT

WALLS = {"front", "back", "left", "right"}


def _params(thick=100.0, sink=50.0, pad=0.0, w=150.0, d=110.0, **tool):
    sh = T.flat_shape("Box", [[(0, 0), (w, 0), (w, d), (0, d)]], thick, {"type": "template"})
    p = shaped.new_params([sh])
    p["tools"][0].update(sink=sink, **tool)
    p["tray"]["holderWalls"] = "stack"
    doc, b = shaped.pseudo(p)
    TT.size_to_tools(doc, b)
    TT.resize(b, b["w"] + pad, b["d"] + pad)
    return shaped.from_pseudo(p, b, doc.d["tools"])


def _holder(p, rot=0):
    doc = PM.Doc()
    doc.box.update(W=600.0, D=500.0)
    doc.plate["mount"] = "loose"
    doc.resnap()
    h = PM.new_holder(doc.next_id(), "shaped:x", lib_entry=shaped.lib_entry(next(iter(p["shapes"].values()))))
    h["p"], h["rot"], h["x"], h["y"] = p, rot, 5.0, 5.0
    h["h"] = shaped.needed_height(p, S.FLOOR, doc.gf_on())
    doc.holders().append(h)
    return doc, h


def test_a_tall_rim_is_thicker():
    def t(thick):
        return TT.rim_thickness(*shaped.pseudo(_params(thick=thick)))
    assert t(60.0) == pytest.approx(3.2)
    assert 3.2 < t(95.0) < 4.8
    assert t(120.0) == pytest.approx(4.8)


def test_the_automatic_thickness_never_takes_a_pockets_room():
    p = _params(thick=120.0)
    doc, b = shaped.pseudo(p)
    TT.resize(b, b["w"] - 7.0, b["d"] - 7.0)
    assert TT.rim_thickness(doc, b) < 4.8
    assert not TT.problems(doc, b)
    # a typed one is used as typed, and the checks say when it doesn't fit
    b["tray"]["rimT"] = 8.0
    assert TT.rim_thickness(doc, b) == 8.0
    assert any("wall" in m for m, _ in TT.problems(doc, b))
    TT.size_to_tools(doc, b)
    assert not TT.problems(doc, b)


def test_a_plain_holder_and_a_low_rim_have_no_ribs():
    p = _params(pad=16.0)
    assert len(TT.rim_ribs(*shaped.pseudo(p))) == 12
    p["tray"]["ribs"] = False
    assert TT.rim_ribs(*shaped.pseudo(p)) == []
    assert TT.rim_ribs(*shaped.pseudo(_params(thick=60.0, pad=16.0))) == []
    q = _params(pad=16.0)
    q["tray"]["holderWalls"] = "flush"
    assert TT.rim_ribs(*shaped.pseudo(q)) == []


@pytest.mark.parametrize("cord", [{}, {"cord": "wrap", "cordLen": 1828.8, "cordDia": 5.0},
                                  {"cord": "well", "cordLen": 1828.8, "cordDia": 5.0},
                                  {"cord": "bay", "cordLen": 1828.8, "cordDia": 5.0}])
@pytest.mark.parametrize("pad", [0.0, 7.0, 16.0])
def test_ribs_keep_clear_of_the_tool_and_its_cord(cord, pad):
    p = _params(pad=pad, **cord)
    p["tray"]["cuts"] = [{"kind": "hole", "shape": "circle", "x": p["w"] / 2, "y": 10.0, "d": 6.0, "depth": 10.0}]
    doc, b = shaped.pseudo(p)
    ribs = TT.rim_ribs(doc, b)
    busy = [q["cs"] for q in TT.shape_parts(b)]
    for t in b["tools"]:
        busy += [c for c in TT.footprint(doc, b, t) if c is not None] + [q["cs"] for q in TT.cord_parts(doc, b, t)]
    busy = m3d.CrossSection.batch_boolean(busy, m3d.OpType.Add)
    for x0, y0, x1, y1 in TT.rib_rects(doc, b, ribs):
        assert x0 >= 0 and y0 >= 0 and x1 <= b["w"] and y1 <= b["d"]
        cs = m3d.CrossSection.square((x1 - x0, y1 - y0)).translate((x0, y0))
        assert (cs ^ busy).area() < 0.01
    missing = WALLS - {r["wall"] for r in ribs}
    text = TT.ribs_text(doc, b)
    assert all(x in text for x in missing) or "no room" in text


def test_the_printed_ribs():
    p = _params(pad=16.0)
    q = copy.deepcopy(p)
    q["tray"]["ribs"] = False
    doc, h = _holder(p)
    a = S.holder_solid(doc, h)
    plain = S.holder_solid(doc, dict(h, p=q))
    assert len(a.decompose()) == 1
    added = a - plain
    assert len([x for x in added.decompose() if x.volume() > 1.0]) == 12
    x0, y0, z0, x1, y1, z1 = added.bounding_box()
    top = h["h"] - shaped.rise(p)
    assert z0 >= top - 0.01 and z1 <= h["h"] - 0.99          # nothing reaches what's stacked on top
    # each layer of a rib sits wholly on the one below, so it needs no supports
    lo = added.slice(top + 1.0)
    for k in range(2, int(z1 - top)):
        up = added.slice(top + k)
        assert (up - lo.offset(0.01, m3d.JoinType.Miter)).area() < 0.05
        lo = up
    # the cavity above the tool stays open
    dm = doc.dims(h)
    t = p["tools"][0]
    box = m3d.Manifold.cube((151.0, 111.0, 200.0), True).translate((dm["ox"] + t["x"], dm["oy"] + p["d"] - t["y"],
                                                                    top + 100.05))
    assert (a ^ box).volume() < 0.5


@pytest.mark.parametrize("rot", [0, 90])
def test_ribs_miss_the_cuts_of_a_split_holder(rot):
    p = _params(w=300.0, d=200.0, pad=16.0)
    doc, h = _holder(p, rot=rot)
    doc.plate["bed"] = {"x": 256.0, "y": 256.0}
    dm = doc.dims(h)
    doc.set_holder_cuts(h, [dm["w"] / 2], [dm["d"] / 2])
    sp = doc.split_plan(h)
    assert sp["manual"]
    q = copy.deepcopy(p)
    q["tray"]["ribs"] = False
    added = [x for x in (S.holder_solid(doc, h) - S.holder_solid(doc, dict(h, p=q))).decompose() if x.volume() > 1.0]
    assert len(added) == 2 * 5 + 2 * 3
    for r in added:
        x0, y0, _, x1, y1, _ = r.bounding_box()
        assert not x0 - 1 < sp["xs"][0] < x1 + 1
        assert not y0 - 1 < sp["ys"][0] < y1 + 1


def test_a_gridfinity_bin_still_seats_on_a_thick_rim():
    p = _params(thick=120.0, pad=10.0)
    doc = PM.Doc()
    doc.box.update(W=600.0, D=500.0)
    doc.plate["mount"] = "gridfinity"
    doc.resnap()
    h = PM.new_holder(doc.next_id(), "shaped:x", lib_entry=shaped.lib_entry(next(iter(p["shapes"].values()))))
    h["p"] = p
    h["h"] = shaped.needed_height(p, S.FLOOR, True)
    dm = doc.dims(h)
    solid = S.holder_solid(doc, h)
    assert shaped.rim_inset(p, dm["uw"], dm["ud"]) > 4.0
    # the feet of what stacks on it, one per cell, lowered until they meet the lip as on a plain 3.2 mm rim
    n, m = round((dm["uw"] + .5) / 42), round((dm["ud"] + .5) / 42)
    feet = S.union([S.gf_foot(i * 42.0, j * 42.0, 41.5, 41.5) for i in range(n) for j in range(m)])
    seated = feet.translate((0, 0, h["h"] - PM.GF_LIP + 0.1))
    q = copy.deepcopy(p)
    q["tray"].update(rimT=3.2, ribs=False)
    old = S.holder_solid(doc, dict(h, p=q))
    assert (solid ^ seated).volume() == pytest.approx((old ^ seated).volume(), abs=1.0)
