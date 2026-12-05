from packit import exporter as X
from packit import model as M
from packit import solids as S


def _built(doc, **kw):
    cache = S.PartCache()
    parts = S.parts_for(doc, **kw)
    out = []
    for p in parts:
        arr = cache.get(p)
        assert arr is not None and len(arr[1]), (p["name"], p["meta"].get("error"))
        out.append((p, arr))
    return out


def test_every_sample_part_builds():
    built = _built(M.sample_doc())
    kinds = {p["kind"] for p, _ in built}
    assert {"plate", "holder", "clip"} <= kinds


def test_holders_are_watertight_with_sockets():
    doc = M.sample_doc()
    for h in doc.holders("floor"):
        sk, pk, _ft = S.holder_extras(doc, h, "floor")
        assert sk, h["name"]
        sol = S.holder_solid(doc, h, sk, pk)
        assert sol.status() == S.m3d.Error.NoError and sol.volume() > 0


def test_plate_splits_into_tiles_for_the_bed():
    doc = M.sample_doc()
    nx, ny, _, _ = doc.tiles()
    tiles = S.tile_solids(doc, "floor")
    assert len(tiles) == nx * ny > 1
    whole = S.plate_solid(doc, "floor").volume()
    assert abs(sum(t[1].volume() for t in tiles) - whole) / whole < 0.01


def test_legs_when_raised():
    doc = M.sample_doc()
    doc.plate["riser"] = 20.0
    built = _built(doc, surfaces=("floor",))
    assert any(p["kind"] == "leg" for p, _ in built)


def test_fused_and_loose_modes():
    for mount in ("fused", "loose"):
        doc = M.sample_doc()
        doc.plate["mount"] = mount
        kinds = {p["kind"] for p in S.parts_for(doc, ("floor",))}
        assert ("holder" in kinds) == (mount == "loose")
        assert ("plate" in kinds) == (mount == "fused")


def test_custom_footprint_plate_builds():
    doc = M.Doc()
    doc.set_shape(M.FOOT_PRESETS[2][1](doc.box["W"], doc.box["D"]))
    h = M.new_holder(1, "drivers")
    h["x"], h["y"] = doc.first_free(h)
    doc.holders().append(h)
    _built(doc, surfaces=("floor",))


def test_label_is_engraved():
    doc = M.Doc()
    h = M.new_holder(1, "block", p={"w": 60, "d": 40})
    plain = S.holder_solid(doc, h).volume()
    h["label"] = "M10"
    assert S.holder_solid(doc, h).volume() < plain - 1


def test_export_scopes(tmp_path):
    doc = M.sample_doc()
    cache = S.PartCache()
    files, warns = X.export(doc, cache, "unique", ["stl"], str(tmp_path / "u"))
    assert files and not warns
    files, warns = X.export(doc, cache, "whole", ["3mf"], str(tmp_path / "w"), csv_list=False)
    assert len(files) == 2 and not warns       # floor and lid
    sel = doc.holders("floor")[0]["id"]
    files, warns = X.export(doc, cache, "selected", ["obj"], str(tmp_path / "s"), sel=sel, csv_list=False)
    assert len(files) == 1


# ------------------------------------------------------------------ Gridfinity
def _gf_doc(W=500.0, D=320.0):
    doc = M.Doc()
    doc.box.update(W=W, D=D)
    doc.plate["mount"] = "gridfinity"
    doc.plate["clips"] = False
    return doc


def _put(doc, key, **p):
    h = M.new_holder(doc.next_id(), key)
    h["p"].update(p)
    spot = doc.first_free(h)
    assert spot, key
    h["x"], h["y"] = spot
    doc.holders("floor").append(h)
    return h


def test_gridfinity_cells_whole_and_partial():
    doc = _gf_doc(422.0 + 2, 254.0 + 2)        # plate exactly 10 x 6 cells
    doc.box["r"] = 0.0
    assert doc.gf_counts() == (60, 0)
    doc = _gf_doc(500.0, 320.0)                # 498 x 318: a 36 mm and a 24 mm strip of partial cells
    doc.box["r"] = 0.0
    full, part = doc.gf_counts()
    assert full == 11 * 7 and part == 11 + 7 + 1
    assert {c["w"] for c in doc.gf_cells()} == {42.0, 36.0}
    doc.box["W"] = 2 + 42 * 5 + 10             # a 10 mm leftover is too thin for a cell: solid filler
    assert all(c["full"] for c in doc.gf_cells() if c["d"] == 42.0)


def test_gridfinity_leftover_can_be_split():
    doc = _gf_doc(500.0, 320.0)
    doc.box["r"] = 0.0
    doc.plate["gfSide"] = "split"
    xs = doc.gf_axis(498.0)
    assert xs[0] == 0 and abs(xs[1] - 18) < 1e-6 and xs[-1] == 498.0


def test_gridfinity_cells_trim_along_a_sloped_wall():
    doc = _gf_doc()
    doc.set_shape(M.FOOT_PRESETS[2][1](doc.box["W"], doc.box["D"]))
    P = doc.plate_poly()
    for c in doc.gf_cells():
        assert doc.inside((c["x"], c["y"], c["w"], c["d"]))
        assert c["w"] >= M.GF_MIN and c["d"] >= M.GF_MIN
    assert any(not c["full"] and c["w"] not in (42.0, 36.0) for c in doc.gf_cells())
    assert P


def test_gridfinity_bins_seat_in_the_baseplate():
    doc = _gf_doc()
    hs = [_put(doc, k) for k in ("gf11", "gf21", "gf32", "drivers")]
    plate = S.plate_solid(doc, "floor")
    assert plate.status() == S.m3d.Error.NoError and plate.volume() > 0
    for h in hs:
        sk, pk, feet = S.holder_extras(doc, h, "floor")
        x, y, w, d = doc.rect(h)
        assert len(feet) == round((w + .5) / M.GF) * round((d + .5) / M.GF)
        sol = S.holder_solid(doc, h, sk, pk, feet)
        assert sol.status() == S.m3d.Error.NoError
        assert abs(sol.bounding_box()[5] - (M.GF_BASE + h["h"])) < 0.01
        assert (sol.translate((x, y, 0)) ^ plate).volume() < 0.01      # feet clear the pockets


def test_gridfinity_bin_height_units():
    h = M.new_holder(1, "gf11")
    assert abs(M.GF_BASE + h["h"] - (3 * 7 + M.GF_LIP)) < 0.01
    h["p"].update(hu=6, lip=False)
    assert abs(M.GF_BASE + M.gf_height(h["p"]) - 42) < 0.01


def test_gridfinity_fit_bin_fills_partial_cells():
    doc = _gf_doc()
    doc.box["r"] = 0.0
    c = next(c for c in doc.gf_cells() if c["w"] == 36.0 and c["d"] == 42.0)
    fr = doc.free_rect_at(c["x"] + 5, c["y"] + 5)
    assert fr and abs(fr[2] - 35.5) < 0.01 and fr[3] <= M.GF * M.GF_FIT_MAX
    h = M.new_holder(doc.next_id(), "gffit")
    h["p"].update(w=fr[2], d=fr[3], fit=True)
    h["x"], h["y"] = fr[0], fr[1]
    doc.holders("floor").append(h)
    assert doc.fits(h, "floor")
    assert doc.rect(h)[2] == fr[2]


def test_gridfinity_tiles_cut_between_cells():
    doc = _gf_doc()
    xs, ys = doc.tile_seams()
    for v in xs[1:-1]:
        assert abs(v / M.GF - round(v / M.GF)) < 1e-6
    tiles = S.tile_solids(doc, "floor")
    whole = S.plate_solid(doc, "floor").volume()
    assert len(tiles) == (len(xs) - 1) * (len(ys) - 1) > 1
    assert abs(sum(t[1].volume() for t in tiles) - whole) / whole < 0.01


def test_gridfinity_layout_exports(tmp_path):
    doc = _gf_doc()
    for k in ("gf11", "gf21", "pliers"):
        _put(doc, k)
    cache = S.PartCache()
    files, warns = X.export(doc, cache, "unique", ["stl"], str(tmp_path))
    assert files and not warns
    kinds = {p["kind"] for p in S.parts_for(doc, ("floor",))}
    assert "leg" not in kinds and "clip" not in kinds


def test_switching_to_gridfinity_resnaps_holders():
    doc = M.Doc()
    h = M.new_holder(1, "pliers", 37.0, 51.0)
    doc.holders("floor").append(h)
    doc.plate["mount"] = "gridfinity"
    assert doc.resnap() == 0
    x, y, w, d = doc.rect(h)
    assert abs((x - 0.25) / M.GF - round((x - 0.25) / M.GF)) < 1e-6 and doc.fits(h, "floor")
