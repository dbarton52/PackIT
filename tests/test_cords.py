"""Cord storage for corded tools: a tool's own cord well with a channel, and a shared cord bay."""

import copy
import math

import pytest

from packit.bins import geometry as G
from packit.bins import model as M
from packit.bins import toolshape as T
from packit.bins import tooltray as TT


def _tray(n=1, w=260.0, d=200.0, kind="fixed"):
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, w, d, kind=kind, handle="none")
    doc.level(0)["bins"].append(b)
    for _ in range(n):
        TT.add_tool(doc, b, T.shape_from_template("screwdriver", {}))
    return doc, b


def test_no_cord_by_default():
    doc, b = _tray()
    t = b["tools"][0]
    assert TT.cord(doc, t)["cord"] == "none"
    assert TT.cord_parts(doc, b, t) == []
    assert TT.bay_rect(doc, b) is None


def test_well_is_sized_from_the_cord():
    doc, b = _tray()
    t = b["tools"][0]
    t.update(cord="well", cordLen=1828.8, cordDia=7.0)
    D, depth = TT.well_size(doc, b, t)
    # 6 ft of 7 mm cord, coiled loosely, at 35 mm deep needs about 80 mm across
    assert depth == pytest.approx(35.0, abs=0.01)
    assert 75 < D < 90
    # a longer cord needs a bigger well; a thin short one never gets tighter than the minimum
    t["cordLen"] = 3048.0
    assert TT.well_size(doc, b, t)[0] > D
    t.update(cordLen=500.0, cordDia=4.0)
    assert TT.well_size(doc, b, t)[0] == pytest.approx(40.0)
    # typed sizes win
    t.update(cordWellD=95.0, cordWellDepth=30.0)
    assert TT.well_size(doc, b, t) == (95.0, 30.0)


def test_presets_and_feet():
    c = dict(TT.CORD_DEFAULTS, cordLen=3048.0, cordDia=9.0)
    assert TT.preset_of(c) == "heavy"
    assert TT.preset_of(dict(c, cordDia=8.0)) is None
    d = {"units": "in"}
    assert M.parse_length(d, "6 ft") == pytest.approx(1828.8)
    assert M.parse_length(d, "6'") == pytest.approx(1828.8)
    assert M.parse_length(d, "1.8m") == pytest.approx(1800.0)
    assert M.parse_length(d, "30cm") == pytest.approx(300.0)
    assert M.parse_length(d, "298mm") == pytest.approx(298.0)


@pytest.mark.parametrize("place", ["end", "side_a", "side_b"])
@pytest.mark.parametrize("end", ["a", "b"])
def test_well_sits_by_the_cord_end_and_is_joined_by_a_channel(place, end):
    doc, b = _tray(w=500.0, d=260.0)
    t = b["tools"][0]
    t.update(cord="well", cordEnd=end, cordPlace=place, rot=0.0, x=250.0, y=130.0)
    parts = {p["kind"]: p for p in TT.cord_parts(doc, b, t)}
    assert set(parts) == {"well", "scoop", "channel"}
    pocket, _ = TT.footprint(doc, b, t, with_grab=False)
    px0, py0, px1, py1 = pocket.bounds()
    wx, wy, R = parts["well"]["bowl"]
    # the well is on the side the cord leaves from, and clear of the tool's pocket
    if end == "b":
        assert wx > (px0 + px1) / 2
    else:
        assert wx < (px0 + px1) / 2
    assert (parts["well"]["cs"] ^ pocket).area() < 1.0
    if place == "side_a":
        assert wy > py1
    elif place == "side_b":
        assert wy < py0
    # the channel touches both the pocket and the well
    ch = parts["channel"]["cs"]
    assert (ch ^ pocket).area() > 1.0 and (ch ^ parts["well"]["cs"]).area() > 1.0
    assert parts["channel"]["depth"] < parts["well"]["depth"]
    assert not [m for m, _ in TT.problems(doc, b)]


def test_well_follows_the_tool_when_it_turns():
    doc, b = _tray(w=300.0, d=300.0)
    t = b["tools"][0]
    t.update(cord="well", cordEnd="b", x=150.0, y=150.0, rot=0.0)
    wx0, wy0, _ = next(p for p in TT.cord_parts(doc, b, t) if p["kind"] == "well")["bowl"]
    t["rot"] = 90.0
    wx1, wy1, _ = next(p for p in TT.cord_parts(doc, b, t) if p["kind"] == "well")["bowl"]
    assert wx1 == pytest.approx(150.0 - (wy0 - 150.0), abs=0.01)
    assert wy1 == pytest.approx(150.0 + (wx0 - 150.0), abs=0.01)


def test_well_deepens_the_tray_and_is_cut():
    doc, b = _tray()
    plain = TT.numbers(doc, b)
    t = b["tools"][0]
    t.update(cord="well", cordPlace="side_a", cordWellDepth=plain["insert"] - plain["floor_top"] + 10)
    TT.arrange(doc, b)
    n = TT.numbers(doc, b)
    assert n["insert"] > plain["insert"]
    _, depth = TT.well_size(doc, b, t)
    assert n["insert"] - n["floor_top"] >= depth + TT.UNDER - 1e-6
    body1, notes = G.tool_tray_solid(doc, b)
    assert not [x for x in notes if "couldn't" in x]
    # the well is open down to its floor, with material under it
    import manifold3d as m3d
    wx, wy, R = next(p for p in TT.cord_parts(doc, b, t) if p["kind"] == "well")["bowl"]
    probe = m3d.Manifold.cylinder(depth - 2.0, R * 0.5, R * 0.5, 48).translate((wx, wy, n["insert"] - depth + 1.0))
    assert (body1 ^ probe).volume() < 1.0
    under = m3d.Manifold.cylinder(n["insert"] - depth - n["floor_top"], R * 0.5, R * 0.5, 48).translate(
        (wx, wy, n["floor_top"]))
    assert (body1 ^ under).volume() == pytest.approx(under.volume(), rel=0.02)


def test_problems_when_the_well_hits_a_wall_or_another_tool():
    doc, b = _tray(n=2, w=200.0, d=120.0)
    t0, t1 = b["tools"]
    t0.update(cord="well", cordPlace="end", cordEnd="b", x=b["w"] - 60, y=60.0, rot=0.0)
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert any("cord well" in m and "wall" in m for m in msgs)


def test_shared_bay_along_the_chosen_edge():
    doc, b = _tray(n=3, w=300.0, d=260.0)
    for t in b["tools"]:
        t.update(cord="bay", cordEnd="b")
    for edge in ("back", "front", "left", "right"):
        b["tray"]["bayEdge"] = edge
        br = TT.bay_rect(doc, b)
        ins = TT.inner_inset(doc, b)
        W, depth = TT.bay_size(doc, b)
        x0, y0, x1, y1 = br
        if edge == "back":
            assert y1 == pytest.approx(b["d"] - ins) and y1 - y0 == pytest.approx(W)
        elif edge == "front":
            assert y0 == pytest.approx(ins) and y1 - y0 == pytest.approx(W)
        elif edge == "left":
            assert x0 == pytest.approx(ins) and x1 - x0 == pytest.approx(W)
        else:
            assert x1 == pytest.approx(b["w"] - ins) and x1 - x0 == pytest.approx(W)
        # tools are kept off the bay
        ax0, ay0, ax1, ay1 = TT.tool_area(doc, b)
        assert ax1 <= b["w"] and (ay1 < y0 if edge == "back" else True)
    # the bay holds every cord's coil
    b["tray"]["bayEdge"] = "back"
    W, depth = TT.bay_size(doc, b)
    vol = sum(TT.coil_volume(TT.cord(doc, t)) for t in b["tools"])
    br = TT.bay_rect(doc, b)
    assert (br[2] - br[0]) * (br[3] - br[1]) * depth >= vol - 1


def test_bay_tools_arrange_clear_of_the_bay_and_get_a_channel_to_it():
    doc, b = _tray(n=2, w=300.0, d=260.0)
    for t in b["tools"]:
        t.update(cord="bay")
    b["tray"]["bayEdge"] = "back"
    ok, need = TT.arrange(doc, b)
    assert ok
    br = TT.bay_rect(doc, b)
    for t in b["tools"]:
        pocket, _ = TT.footprint(doc, b, t, with_grab=False)
        assert pocket.bounds()[3] <= br[1] - TT.MIN_WEB + 0.01
        legs = [p for p in TT.cord_parts(doc, b, t) if p["kind"] == "leg"]
        assert len(legs) == 1
        assert legs[0]["cs"].bounds()[3] > br[1]          # reaches into the bay
    # with tools lying left to right the cords leave sideways, so the channel runs beside the tool
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert not [m for m in msgs if "runs into" in m], msgs


def test_bay_channel_that_crosses_its_own_pocket_is_flagged():
    doc, b = _tray(n=1, w=300.0, d=360.0)
    t = b["tools"][0]
    # tool along y, cord leaving the front end, bay at the back: the channel would cross the tool
    t.update(cord="bay", cordEnd="a", rot=90.0, x=150.0, y=140.0)
    b["tray"]["bayEdge"] = "back"
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert any("crosses its own pocket" in m for m in msgs)
    t["cordEnd"] = "b"
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert not any("crosses its own pocket" in m for m in msgs)


def test_size_to_tools_leaves_room_for_the_bay():
    doc, b = _tray(n=2, w=400.0, d=400.0)
    for t in b["tools"]:
        t.update(cord="bay")
    b["tray"]["bayEdge"] = "front"
    TT.arrange(doc, b)
    TT.size_to_tools(doc, b)
    assert not [m for m, _ in TT.problems(doc, b) if "bay" in m or "wall" in m]
    br = TT.bay_rect(doc, b)
    assert br[1] == pytest.approx(TT.inner_inset(doc, b))
    body, notes = G.tool_tray_solid(doc, b)
    assert body.volume() > 0 and not [x for x in notes if "couldn't" in x]


def test_tool_default_cord_settings():
    doc, b = _tray()
    sh = TT.shape(doc, b["tools"][0]["ref"])
    sh["defaults"] = {"cord": "well", "cordLen": 3048.0, "cordDia": 9.0}
    t = b["tools"][0]
    c = TT.cord(doc, t)
    assert c["cord"] == "well" and TT.preset_of(c) == "heavy"
    t["cord"] = "none"                    # the tool's own choice wins
    assert TT.cord(doc, t)["cord"] == "none"


def test_shaped_holder_gets_cord_storage():
    from packit import shaped
    sh = T.shape_from_template("screwdriver", {})
    sh["defaults"] = {"cord": "well", "cordPlace": "side_a"}
    p = shaped.new_params([sh])
    d0 = shaped.depth(p)
    # the new holder is sized round the tool and its well
    d, b = shaped.pseudo(p)
    assert not [m for m in shaped.problems(p) if "cord" in m], shaped.problems(p)
    assert shaped.depth(p) >= TT.well_size(d, b, b["tools"][0])[1] + shaped.UNDER - 1e-6
    H = shaped.needed_height(p, 1.6)
    cav = shaped.cavity(p, H, 1.6)
    x0, y0, z0, x1, y1, z1 = cav.bounding_box()
    assert z0 >= 1.6 - 1e-6 and x0 > 0 and y0 > 0 and x1 < p["w"] and y1 < p["d"]
    kinds = [k for k, _ in shaped.outlines(p)]
    assert "grab" in kinds
    # shared bay in a holder
    p2 = copy.deepcopy(p)
    p2["tools"][0]["cord"] = "bay"
    p2.setdefault("tray", {})["bayEdge"] = "back"
    d2, b2 = shaped.pseudo(p2)
    assert TT.bay_rect(d2, b2) is not None
    assert len(shaped.outlines(p2)) > len([o for o in shaped.outlines(p) if o[0] == "pocket"])
    assert d0 > 0


# ------------------------------------------------------------------ where the cord comes out
def _box_tool():
    """A flat box tool, 120 x 80 mm (like a soldering station's power supply), centred on the origin."""
    return T.shape_from_template("flat", {"length": 120.0, "width": 80.0, "thickness": 50.0})


def test_picked_exit_snaps_to_the_outline_and_points_out():
    sh = _box_tool()
    x0, y0, x1, y1 = TT._bbox(sh)
    c = dict(TT.CORD_DEFAULTS, cord="well", cordAt=[(x0 + x1) / 2 + 20, y1 - 5])   # a click just inside the back
    (px, py), (ux, uy) = TT.cord_exit(sh, c)
    assert py == pytest.approx(y1, abs=0.5) and px == pytest.approx((x0 + x1) / 2 + 20, abs=1.0)
    assert (ux, uy) == (0.0, 1.0)
    assert TT.exit_side(sh, c) == "back"
    c["cordAt"] = [x0 - 3, (y0 + y1) / 2]
    assert TT.cord_exit(sh, c)[1] == (-1.0, 0.0) and TT.exit_side(sh, c) == "left end"
    c["cordAt"] = [(x0 + x1) / 2, y0 + 1]
    assert TT.cord_exit(sh, c)[1] == (0.0, -1.0) and TT.exit_side(sh, c) == "front"
    # without a picked spot, the old left/right end still works
    c = dict(TT.CORD_DEFAULTS, cord="well", cordEnd="a")
    assert TT.cord_exit(sh, c)[1] == (-1.0, 0.0)


@pytest.mark.parametrize("mode", ["well", "bay", "wrap"])
def test_channel_starts_where_the_cord_comes_out(mode):
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, 400.0, 360.0, kind="fixed", handle="none")
    doc.level(0)["bins"].append(b)
    TT.add_tool(doc, b, _box_tool())
    t = b["tools"][0]
    sh = TT.shape(doc, t["ref"])
    x0, y0, x1, y1 = TT._bbox(sh)
    t.update(cord=mode, cordAt=[(x0 + x1) / 2 + 25, y1], x=200.0, y=150.0, rot=0.0)
    b["tray"]["bayEdge"] = "back"
    ch = next(p for p in TT.cord_parts(doc, b, t) if p["kind"] == "channel")
    cx0, cy0, cx1, cy1 = ch["cs"].bounds()
    # the channel leaves the back of the tool, 25 mm right of its middle
    assert (cx0 + cx1) / 2 == pytest.approx(200.0 + 25, abs=0.5)
    assert cy1 > 150.0 + (y1 - (y0 + y1) / 2)
    if mode == "well":
        well = next(p for p in TT.cord_parts(doc, b, t) if p["kind"] == "well")
        assert well["bowl"][1] > 150.0 + y1
    assert not [m for m, _ in TT.problems(doc, b)], TT.problems(doc, b)


def test_side_well_follows_a_back_exit():
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, 400.0, 400.0, kind="fixed", handle="none")
    doc.level(0)["bins"].append(b)
    TT.add_tool(doc, b, _box_tool())
    t = b["tools"][0]
    sh = TT.shape(doc, t["ref"])
    x0, y0, x1, y1 = TT._bbox(sh)
    t.update(cord="well", cordAt=[0.0, y1], cordPlace="side_a", x=200.0, y=200.0, rot=0.0)
    parts = {p["kind"]: p for p in TT.cord_parts(doc, b, t)}
    wx, wy, R = parts["well"]["bowl"]
    pocket, _ = TT.footprint(doc, b, t, with_grab=False)
    # beside the tool (to its right for a cord out of the back), clear of its pocket, joined by the channel
    assert wx - R > pocket.bounds()[2]
    assert (parts["well"]["cs"] ^ pocket).area() < 1.0
    assert (parts["channel"]["cs"] ^ parts["well"]["cs"]).area() > 1.0


# ------------------------------------------------------------------ wrapping the cord round the tool
def _wrap_tray():
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, 300.0, 260.0, kind="fixed", handle="none")
    doc.level(0)["bins"].append(b)
    TT.add_tool(doc, b, _box_tool())
    t = b["tools"][0]
    t.update(x=150.0, y=130.0, rot=0.0, sink=30.0)
    return doc, b, t


def test_wrap_space_holds_the_cord():
    doc, b, t = _wrap_tray()
    t.update(cord="wrap", cordLen=1828.8, cordDia=5.0)
    W, h = TT.wrap_size(doc, b, t)
    assert 12.0 <= W < 60.0 and 10.0 <= h <= 30.0
    o = TT.tool_opts(doc, b, t)
    P = TT._perimeter(TT.outline_cs(o[0], o[1] + W / 2))
    assert W * h * P >= TT.WRAP * math.pi * 2.5 ** 2 * 1828.8 * 0.97
    # a longer cord needs more room; typed sizes win
    t["cordLen"] = 4000.0
    assert TT.wrap_size(doc, b, t)[0] > W
    t.update(cordWrapW=30.0, cordWrapDepth=18.0)
    assert TT.wrap_size(doc, b, t) == (30.0, 18.0)


def test_wrap_lowers_the_pocket_but_not_the_walls():
    doc, b, t = _wrap_tray()
    plain = TT.numbers(doc, b)
    up0 = TT.tool_up(doc, b, t)
    t.update(cord="wrap", cordDia=5.0, cordWrapDepth=15.0)
    n = TT.numbers(doc, b)
    # the tool sits 15 mm lower: the insert gets 15 mm deeper, the tool sticks up 15 mm less, and the walls
    # (which clear the tool's top for stacking) end up the same height
    assert n["insert"] == pytest.approx(plain["insert"] + 15.0, abs=0.01)
    assert TT.tool_up(doc, b, t) == pytest.approx(up0 - 15.0, abs=0.01)
    assert n["H"] == pytest.approx(plain["H"], abs=0.01)
    body, notes = G.tool_tray_solid(doc, b)
    assert not [x for x in notes if "couldn't" in x]
    import manifold3d as m3d
    W, h = TT.wrap_size(doc, b, t)
    pocket, _ = TT.footprint(doc, b, t, with_grab=False)
    px0, py0, px1, py1 = pocket.bounds()
    # the space round the pocket is open from the insert top down h mm...
    # (at the back: the cord leaves the right end, where a notch goes deeper)
    probe = m3d.Manifold.cube((4.0, 4.0, h - 1.0)).translate((110.0, py1 + W / 2 - 2, n["insert"] - h + 0.5))
    assert (body ^ probe).volume() < 0.5
    # ...with material under it
    under = m3d.Manifold.cube((4.0, 4.0, 3.0)).translate((110.0, py1 + W / 2 - 2, n["insert"] - h - 3.5))
    assert (body ^ under).volume() == pytest.approx(48.0, rel=0.02)
    # and the tool's pocket floor is h lower than before
    o = TT.tool_opts(doc, b, t)
    floor_probe = m3d.Manifold.cube((4.0, 4.0, 2.0)).translate((148.0, 128.0, n["insert"] - h - o[2] + 0.5))
    assert (body ^ floor_probe).volume() < 0.5
    assert not [m for m, _ in TT.problems(doc, b)]


def test_wrap_space_that_hits_the_wall_is_flagged():
    doc, b, t = _wrap_tray()
    t.update(cord="wrap", cordWrapW=100.0)
    msgs = [m for m, _ in TT.problems(doc, b)]
    assert any("space the cord wraps into" in m and "wall" in m for m in msgs)


def test_wrap_in_a_shaped_holder():
    from packit import shaped
    sh = _box_tool()
    sh["defaults"] = {"cord": "wrap", "cordDia": 5.0, "cordWrapDepth": 12.0}
    p = shaped.new_params([sh])
    assert not shaped.problems(p), shaped.problems(p)
    d, b = shaped.pseudo(p)
    W, h = TT.wrap_size(d, b, b["tools"][0])
    o = TT.tool_opts(d, b, b["tools"][0])
    assert shaped.depth(p) == pytest.approx(o[2] + o[1] + h + shaped.UNDER, abs=0.01)
    # the holder was sized round the space, not just the tool
    assert p["w"] >= sh["size"][0] + 2 * W


# ------------------------------------------------------------------ stacking rim on a tool box holder
def test_stacking_rim_on_a_shaped_holder():
    import manifold3d as m3d
    from packit import model as PM
    from packit import shaped
    from packit import solids as S
    sh = _box_tool()
    p = shaped.new_params([sh])
    assert not shaped.stacks(p)
    flat_h = shaped.needed_height(p, S.FLOOR)
    up = shaped.stick_up(p)
    assert up > 0
    p["tray"]["holderWalls"] = "stack"
    assert shaped.stacks(p) and shaped.stick_up(p) == 0.0
    H = shaped.needed_height(p, S.FLOOR)
    assert H == pytest.approx(flat_h + up + TT.TOP_ROOM, abs=0.11)
    # it survives the tray editor's round trip
    d, b = shaped.pseudo(p)
    q = shaped.from_pseudo({}, b, d.d["tools"])
    assert shaped.stacks(q)
    # the printed holder: a rim all round, open inside down to the pockets' surface
    doc = PM.Doc()
    h = PM.new_holder(doc.next_id(), "shaped:x", lib_entry=shaped.lib_entry(sh))
    h["p"] = p
    h["h"] = H
    solid = S.holder_solid(doc, h)
    dm = doc.dims(h)
    uw, ud = dm["uw"], dm["ud"]
    x0, y0, z0, x1, y1, z1 = solid.bounding_box()
    assert z1 == pytest.approx(H, abs=0.01)
    rim = m3d.Manifold.cube((1.5, 20.0, 2.0)).translate((0.5, ud / 2 - 10, H - 2.5))
    assert (solid ^ rim).volume() == pytest.approx(60.0, rel=0.02)
    inside = m3d.Manifold.cube((10.0, 10.0, 2.0)).translate((6.0, 6.0, H - 2.5))
    assert (solid ^ inside).volume() < 0.5
    # the pockets' top surface is solid next to the pocket, below the rim
    surf = H - shaped.rise(p)
    near = m3d.Manifold.cube((2.0, 2.0, 2.0)).translate((dm["ox"] + 4.5, dm["oy"] + 4.5, surf - 2.5))
    assert (solid ^ near).volume() == pytest.approx(8.0, rel=0.05)


# ------------------------------------------------------------------ the editor asks where the cord comes out
def test_editor_asks_where_the_cord_comes_out_and_offers_the_rim(monkeypatch):
    import traceback
    from PySide6.QtWidgets import QComboBox, QPushButton
    from packit import model as PM, shaped
    from packit.bins.ui import cord_dialog, tray_editor
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = PM.sample_doc()
    w._after_load(False)
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(_box_tool()))
    h = w.doc.holders()[-1]
    errors = []
    monkeypatch.setattr(traceback, "print_exc", lambda *a, **k: errors.append(1))
    asked = []

    def fake_dialog_exec(dlg):
        asked.append(dlg.windowTitle())
        # a click on the back edge, 20 mm right of the middle; the storage the person just chose is preselected
        sh = dlg.canvas.sh
        x0, y0, x1, y1 = TT._bbox(sh)
        dlg.canvas.c["cordAt"] = list(TT.snap_to_outline(sh, (x0 + x1) / 2 + 20, y1 + 2)[:2])
        assert dlg.mode.currentData() == "wrap"
        dlg._refresh()
        dlg._ok()
        return True
    monkeypatch.setattr(cord_dialog.CordSetupDialog, "exec", fake_dialog_exec)

    def fake_exec(ed):
        ed.canvas.sel = 0
        ed._side()
        body = ed.side_scroll.widget()
        mode = next(c for c in body.findChildren(QComboBox) if c.findData("wrap") >= 0)
        mode.setCurrentIndex(mode.findData("wrap"))
        assert asked, "turning on a cord should ask where it comes out"
        t = ed.b["tools"][0]
        assert t["cord"] == "wrap" and t["cordAt"] is not None
        body = ed.side_scroll.widget()
        assert any(b.text().startswith("Cord leaves the back") for b in body.findChildren(QPushButton))
        rim = next(c for c in body.findChildren(QComboBox) if c.findData("stack") >= 0)
        rim.setCurrentIndex(rim.findData("stack"))
        ed.canvas.repaint()
        ed._apply()
        return True
    monkeypatch.setattr(tray_editor.TrayEditor, "exec", fake_exec)
    w.edit_shaped(h["id"])
    assert errors == []
    hh = w.doc.find(h["id"])
    assert hh["p"]["tools"][0]["cord"] == "wrap" and shaped.stacks(hh["p"])
    assert hh["up"] == 0.0 and hh["h"] == pytest.approx(shaped.needed_height(hh["p"], w._shaped_floor(),
                                                                                w.doc.gf_on()))
    w.dirty = False
    w.close()


def _answer(mode="wrap", at_back=True, size=None):
    def fake(dlg):
        sh = dlg.canvas.sh
        x0, y0, x1, y1 = TT._bbox(sh)
        if at_back:
            dlg.canvas.c["cordAt"] = list(TT.snap_to_outline(sh, (x0 + x1) / 2, y1 + 1)[:2])
        dlg.mode.setCurrentIndex(dlg.mode.findData(mode))
        if size:
            dlg._set(dlg._size_keys()[0], size[0], blank_ok=True)
            dlg._set(dlg._size_keys()[1], size[1], blank_ok=True)
        dlg._ok()
        return True
    return fake


def test_cord_setup_dialog_asks_all_three():
    from packit.bins.ui.cord_dialog import CordSetupDialog
    sh = _box_tool()
    dlg = CordSetupDialog(None, sh, {}, "mm")
    assert dlg.mode.currentData() == "wrap"           # a new cord starts with wrapping it round the tool
    assert dlg.a.e.placeholderText() and dlg.b.e.placeholderText()
    assert "lower" in dlg.summary.text()
    dlg.mode.setCurrentIndex(dlg.mode.findData("well"))
    assert dlg.place.isEnabled() and "well" in dlg.summary.text()
    dlg.pre.setCurrentIndex(dlg.pre.findData("heavy"))
    _answer("wrap", size=(20.0, 14.0))(dlg)
    r = dlg.result
    assert r["cord"] == "wrap" and r["cordWrapW"] == 20.0 and r["cordWrapDepth"] == 14.0
    assert r["cordLen"] == pytest.approx(3048.0) and r["cordDia"] == pytest.approx(9.0)
    assert TT.exit_side(sh, r) == "back"


def test_new_tool_dialog_asks_about_the_cord(monkeypatch):
    from packit.bins import model as BM
    from packit.bins.ui import cord_dialog, tool_maker
    monkeypatch.setattr(cord_dialog.CordSetupDialog, "exec", _answer("wrap"))
    dlg = tool_maker.TemplateToolDialog(None, BM.Doc())
    dlg.cord_cb.setChecked(True)
    dlg._save()
    assert dlg.saved
    dfl = dlg.saved[0]["defaults"]
    assert dfl["cord"] == "wrap" and dfl["cordAt"] is not None
    from packit.bins.ui import tool_library as TL
    assert TL.find(dlg.saved[0]["id"])["defaults"]["cord"] == "wrap"


def test_holder_panel_power_cord_button(monkeypatch):
    from packit import model as PM, shaped
    from packit.bins.ui import cord_dialog
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = PM.sample_doc()
    w._after_load(False)
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(_box_tool()))
    h = w.doc.holders()[-1]
    h0 = float(h["h"])
    w0 = h["p"]["w"]
    monkeypatch.setattr(cord_dialog.CordSetupDialog, "exec", _answer("wrap"))
    w.cord_shaped(h["id"])
    hh = w.doc.find(h["id"])
    t = hh["p"]["tools"][0]
    assert t["cord"] == "wrap" and t["cordAt"] is not None
    # deeper for the lowered pocket, and grown to fit the space round the tool
    assert float(hh["h"]) > h0 and hh["p"]["w"] > w0
    assert not shaped.problems(hh["p"]), shaped.problems(hh["p"])
    w.dirty = False
    w.close()
