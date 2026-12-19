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
