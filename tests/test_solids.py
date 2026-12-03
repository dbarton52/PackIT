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
        sk, pk = S.holder_extras(doc, h, "floor")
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
