"""Version 1.2.0: graduated sizes, bed splitting, lift-out trays on sloped tubs, photo tracing,
lay-flat holders, estimates, fit tests, label styles, containers, part IDs and the layout sheet."""

import json
import math

import numpy as np
import pytest

from packit import exporter as X
from packit import model as M
from packit import photo as P
from packit import solids as S


def _doc(W=500, D=320, H=250, mount="grid"):
    d = M.Doc()
    d.box.update(W=float(W), D=float(D), H=float(H))
    d.plate["mount"] = mount
    return d


# ------------------------------------------------------------------ graduated sizes
def test_size_sets_give_one_hole_per_size():
    p = {"sizes": M.set_sizes("drill-mm"), "clr": 0.3}
    g = M.graded("holes", p)
    assert [x[0] for x in g] == [str(v) for v in range(1, 11)]
    assert g[0][1] == pytest.approx(1.3) and g[-1][1] == pytest.approx(10.3)


def test_parse_sizes_reads_marks_fractions_and_slots():
    d = M.default_doc()
    s = M.parse_sizes(d, "10=17.8, 1/4in, 13")
    assert s[0]["t"] == "10" and s[0]["mm"] == pytest.approx(17.8)
    assert s[1]["mm"] == pytest.approx(6.35)
    s = M.parse_sizes(d, "8=4.5x16", two=True)
    assert s[0]["mm2"] == pytest.approx(16.0)
    with pytest.raises(ValueError):
        M.parse_sizes(d, "ten")
    assert M.sizes_text(d, {"sizes": M.parse_sizes(d, "10=17.8, 13")}).startswith("10=17.8")


def test_graduated_holder_builds_with_marks():
    d = _doc()
    h = M.new_holder(1, "drillidx", 10, 10)
    d.holders("floor").append(h)
    sk, pk, ft = S.holder_extras(d, h, "floor")
    sol = S.holder_solid(d, h, sk, pk, ft)
    assert sol.status() == S.m3d.Error.NoError and sol.volume() > 0
    assert d.dims(h)["g"].get("marks")


# ------------------------------------------------------------------ the print bed
def test_big_holder_is_split_into_pieces_with_ids():
    d = _doc(600, 500, mount="loose")
    h = M.new_holder(1, "level", 20, 20)
    h["p"]["pd"] = 400
    d.holders("floor").append(h)
    plan = d.split_plan(h)
    assert plan and plan["ys"] and plan["ok"]
    parts = [p for p in S.parts_for(d, ("floor",)) if p["kind"] == "holder"]
    assert len(parts) == plan["n"]
    assert parts[0]["name"].endswith("[A1]") and parts[1]["name"].endswith("[A2]")
    whole = S.holder_solid(d, h).volume()
    pieces, _ = S.split_holder(d, h, S.holder_solid(d, h), plan)
    assert sum(x[0].volume() for x in pieces) == pytest.approx(whole, rel=0.01)
    bed = d.plate["bed"]
    for x, _ in pieces:
        b = x.bounding_box()
        assert b[3] - b[0] <= bed["x"] and b[4] - b[1] <= bed["y"]


def test_too_big_holder_is_flagged_when_splitting_is_off():
    d = _doc(600, 500, mount="loose")
    d.plate["splitBig"] = False
    h = M.new_holder(1, "level", 20, 20)
    h["p"]["pd"] = 400
    d.holders("floor").append(h)
    assert not d.bed_ok(h)
    assert any("too big to print" in str(x) for x in d.problems())


def test_tiles_get_ids_engraved_underneath():
    d = M.sample_doc()
    parts = [p for p in S.parts_for(d, ("floor",)) if p["kind"] == "plate"]
    n = d.tile_count()
    assert n >= 4 and [p["name"][-4:] for p in parts] == ["[F%d]" % (k + 1) for k in range(n)]
    tiles = S.tile_solids(d, "floor")
    d.plate["partIds"] = False
    plain = S.tile_solids(d, "floor")
    assert tiles[0][1].volume() < plain[0][1].volume()


# ------------------------------------------------------------------ trays and sloped tubs
def test_tray_follows_sloped_walls():
    d = _doc(400, 300, 300)
    d.box["Wt"], d.box["Dt"] = 460.0, 340.0
    t = d.add_tray(150)
    w0, d0 = d.box_size("floor")
    w1, d1 = d.box_size(t["key"])
    assert (w0, d0) == (400, 300)
    assert w1 == pytest.approx(430) and d1 == pytest.approx(320)
    pw, pd = d.plate_size(t["key"])
    assert pw > d.plate_size("floor")[0]


def test_tray_has_legs_clear_of_holders_below():
    d = M.sample_doc()
    t = d.add_tray()
    spots = d.leg_spots(t["key"])
    assert len(spots) >= 4
    for sp in spots:
        rx, ry, rw, rd = sp["r"]
        for h in d.holders("floor"):
            x, y, w, dd = d.rect(h)
            assert rx + rw <= x or x + w <= rx or ry + rd <= y or y + dd <= ry


def test_tray_parts_build():
    d = M.sample_doc()
    t = d.add_tray()
    d.holders(t["key"]).append(M.new_holder(500, "cup", 20, 20))
    kinds = {}
    for p in S.parts_for(d, ("floor", t["key"])):
        kinds.setdefault(p["kind"], []).append(p)
    assert any(p["meta"]["surface"] == t["key"] for p in kinds["plate"])
    assert len([p for p in kinds["leg"] if p["meta"]["surface"] == t["key"]]) >= 1
    c = S.PartCache()
    leg = next(p for p in kinds["leg"] if p["meta"]["surface"] == t["key"])
    v, f = c.get(leg)
    assert len(f) > 0


def test_tray_round_trips_through_json():
    d = M.sample_doc()
    d.add_tray(120)
    d2 = M.Doc.from_json(d.to_json())
    assert d2.surfaces() == d.surfaces()


# ------------------------------------------------------------------ photo tracing
@pytest.fixture(scope="module")
def synth_photo():
    import photosynth
    sc, truth = photosynth.scene()
    img = photosynth.photo(sc)
    return photosynth.to_rgb(img), truth


def test_photo_finds_the_paper_and_each_tool(synth_photo):
    rgb, truth = synth_photo
    f = P.find_paper(rgb)
    assert f is not None
    H, pw, ph = P.paper_frame(f["corners"], 279.4, 215.9)
    ppm = 4.0
    rect = P.rectify(rgb, H, pw, ph, ppm)
    tools = P.find_tools(P.segment(rect, ppm, 0.7), ppm)
    assert len(tools) == len(truth)
    got = sorted((t["length"], t["width"]) for t in tools)
    want = sorted((L, W) for _, L, W, _ in truth)
    for (gl, gw), (wl, ww) in zip(got, want):
        assert abs(gl - wl) < 3.0 and abs(gw - ww) < 3.0


def test_photo_tray_holds_every_tool(synth_photo):
    rgb, _ = synth_photo
    f = P.find_paper(rgb)
    H, pw, ph = P.paper_frame(f["corners"], 279.4, 215.9)
    rect = P.rectify(rgb, H, pw, ph, 4.0)
    tools = P.find_tools(P.segment(rect, 4.0, 0.7), 4.0)
    for i, t in enumerate(tools):
        t["name"], t["depth"] = "Tool %d" % i, 10.0
    for layout in ("lay", "rows"):
        p = P.make_tray(tools, layout=layout, width=300)
        assert len(p["tools"]) == len(tools)
        d = _doc(mount="loose")
        e = {"key": "x", "cat": "custom", "name": "Tray", "geo": "tray", "p": p, "h": 16.0, "up": 0.0}
        h = M.new_holder(1, None, 5, 5, lib_entry=e)
        sol = S.holder_solid(d, h)
        assert sol.status() == S.m3d.Error.NoError and sol.volume() > 0


# ------------------------------------------------------------------ layout helpers
def test_arrange_packs_without_overlaps():
    d = M.sample_doc()
    for h in d.holders("floor"):
        h["x"] += 3
    lost = d.arrange("floor")
    assert lost == 0
    assert all(d.fits(h) for h in d.holders("floor"))


def test_keep_clear_area_blocks_holders_and_is_not_printed():
    d = _doc(mount="loose")
    k = M.new_holder(1, "keep", 0, 0)
    d.holders("floor").append(k)
    h = M.new_holder(2, "cup", 10, 10)
    d.holders("floor").append(h)
    assert not d.fits(h)
    assert all(p["meta"].get("holder") != 1 for p in S.parts_for(d, ("floor",)))


def test_tip_risk_for_tall_tools_in_shallow_holes():
    d = _doc()
    h = M.new_holder(1, "drivers", 0, 0)
    h["up"], h["h"] = 200.0, 20.0
    assert d.tip_risk(h) > 3
    h["up"] = 20.0
    assert d.tip_risk(h) < 3


# ------------------------------------------------------------------ printing options
def test_estimate_scales_with_infill():
    v = np.array([[0, 0, 0], [50, 0, 0], [0, 50, 0], [0, 0, 50]], np.float32)
    f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], np.int32)
    g15, h15 = X.estimate(v, f, 15)
    g100, _ = X.estimate(v, f, 100)
    vol, _ = X.mesh_stats(v, f)
    assert vol == pytest.approx(50 ** 3 / 6, rel=1e-3)
    assert g100 == pytest.approx(vol / 1000 * X.PLA_DENSITY, rel=1e-3)
    assert 0 < g15 < g100 and h15 > 0


def test_fit_test_is_a_thin_slice():
    d = M.sample_doc()
    parts = X.plan(d, "fittest", ("floor",))
    assert parts and all(p["kind"] == "holder" for p in parts)
    v, f = S.PartCache().get(parts[0])
    assert v[:, 2].max() - v[:, 2].min() <= 6.01


def test_hollow_saves_plastic():
    d = _doc(mount="loose")
    h = M.new_holder(1, "drivers", 0, 0)
    h["h"] = 40.0
    d.holders("floor").append(h)
    solid = S.holder_solid(d, h).volume()
    d.plate["hollow"] = True
    hollow = S.holder_solid(d, h)
    assert hollow.status() == S.m3d.Error.NoError
    assert hollow.volume() < solid * 0.95


def test_label_inlay_is_its_own_part():
    d = _doc(mount="loose")
    d.plate["labelStyle"] = "inlay"
    h = M.new_holder(1, "drivers", 0, 0, label="PH")
    d.holders("floor").append(h)
    parts = S.parts_for(d, ("floor",))
    inl = [p for p in parts if p["kind"] == "inlay"]
    assert len(inl) == 1
    v, f = S.PartCache().get(inl[0])
    assert len(f) > 0


def test_cup_tab_and_scoop_build():
    d = _doc(mount="loose")
    h = M.new_holder(1, "cup", 0, 0)
    h["p"].update(tab=True, scoop=True)
    sol = S.holder_solid(d, h)
    assert sol.status() == S.m3d.Error.NoError and sol.genus() == 0


def test_gridfinity_magnet_and_screw_holes():
    d = _doc(mount="gridfinity")
    h = M.new_holder(1, "drivers", 0.25, 0.25)
    d.holders("floor").append(h)
    sk, pk, ft = S.holder_extras(d, h, "floor")
    assert ft
    a = S.holder_solid(d, h, sk, pk, ft).volume()
    d.plate["gfMagnets"] = True
    b = S.holder_solid(d, h, sk, pk, ft).volume()
    d.plate["gfScrews"] = True
    c = S.holder_solid(d, h, sk, pk, ft).volume()
    assert a > b > c


# ------------------------------------------------------------------ containers and the layout sheet
def test_project_file_round_trips_several_containers():
    a, b = M.sample_doc(), M.Doc()
    b.d["name"] = "Drawer 2"
    text = M.project_json([a, b], 1)
    assert json.loads(text)["kind"] == "project"
    docs, cur = M.load_project(text)
    assert [x.d["name"] for x in docs] == [a.d["name"], "Drawer 2"] and cur == 1
    # one container stays a plain layout file, so older versions can open it
    docs, cur = M.load_project(M.project_json([a]))
    assert len(docs) == 1 and cur == 0
    with pytest.raises(ValueError):
        M.Doc.from_json(text)


def test_export_project_writes_a_folder_each_and_one_list(tmp_path):
    a, b = M.sample_doc(), _doc(300, 200, 80, mount="loose")
    b.d["name"] = "Small drawer"
    b.holders("floor").append(M.new_holder(1, "cup", 0, 0))
    files, warns = X.export_project([a, b], S.PartCache(), "unique", ["stl"], str(tmp_path), sheet=True)
    assert warns == []
    assert (tmp_path / "Small drawer").is_dir() and (tmp_path / a.d["name"].replace(",", ",")).exists()
    assert (tmp_path / "Project - print list.csv").exists()
    assert any(f.endswith(".pdf") for f in files)


def test_layout_sheet_numbers_holders(tmp_path):
    from packit.ui import sheet
    d = M.sample_doc()
    rows = sheet.holder_rows(d, "floor")
    assert [r[0] for r in rows] == [str(i + 1) for i in range(len(rows))]
    path = sheet.write_sheet(d, str(tmp_path / "s.pdf"), d.surfaces())
    data = open(path, "rb").read()
    assert data.startswith(b"%PDF") and len(data) > 2000


def test_piece_letters_run_past_z():
    assert M._letters(0) == "A" and M._letters(25) == "Z" and M._letters(26) == "AA"
