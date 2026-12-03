from packit import model as M
from packit import poly as PL


def test_sample_fits_on_the_floor():
    doc = M.sample_doc()
    bad = [h["name"] for h, why in doc.problems("floor") if why == "won't fit"]
    assert not bad
    # the long drivers are meant to stand too tall for the lid
    assert any(why == "hits the lid" for _, why in doc.problems("floor"))


def test_sizes_round_to_the_peg_grid():
    doc = M.Doc()
    g = doc.plate["grid"]
    h = M.new_holder(1, "drivers")
    dm = doc.dims(h)
    for v in (dm["w"], dm["d"]):
        assert abs((v + M.PLATE_GAP) / g - round((v + M.PLATE_GAP) / g)) < 1e-6
    x, y = doc.snap_xy(37.3, 81.9)
    ox, oy = doc.grid_origin()
    assert abs((x - ox - M.PLATE_GAP / 2) / g - round((x - ox - M.PLATE_GAP / 2) / g)) < 1e-6


def test_clips_join_touching_holders():
    doc = M.Doc()
    a = M.new_holder(1, "block", p={"w": 47, "d": 47})
    b = M.new_holder(2, "block", p={"w": 47, "d": 47})
    a["x"], a["y"] = doc.snap_xy(0, 0)
    b["x"], b["y"] = a["x"] + doc.dims(a)["w"] + M.PLATE_GAP, a["y"]
    doc.holders().extend([a, b])
    cl = doc.clips()
    assert len(cl) == 1 and cl[0]["v"]
    doc.plate["clips"] = False
    assert doc.clips() == []


def test_rotation_swaps_size():
    doc = M.Doc()
    h = M.new_holder(1, "pliers")
    w, d = doc.dims(h)["w"], doc.dims(h)["d"]
    h["rot"] = 90
    assert (doc.dims(h)["w"], doc.dims(h)["d"]) == (d, w)


def test_custom_footprint_limits_the_plate():
    doc = M.Doc()
    W, D = doc.box["W"], doc.box["D"]
    doc.set_shape([[0, 0], [W, 0], [W, D * .4], [W * .7, D * .4], [W * .7, D], [0, D]])
    assert doc.box["shape"]
    # a holder in the notch no longer fits; one in the back-left still does
    h = M.new_holder(1, "block", p={"w": 40, "d": 40})
    assert not doc.fits_at(doc.rect(h, W * .85, D * .7), -1)
    assert doc.fits_at(doc.rect(h, *doc.snap_xy(20, 20)), -1)
    assert doc.plate_area() < (W - 2) * (D - 2)


def test_rectangle_shape_goes_back_to_none():
    doc = M.Doc()
    doc.set_shape([[0, 0], [300, 0], [300, 200], [0, 200]])
    assert doc.box["shape"] is None and doc.box["W"] == 300 and doc.box["D"] == 200


def test_shape_origin_moves_holders():
    doc = M.Doc()
    h = M.new_holder(1, "block", 50, 60)
    doc.holders().append(h)
    doc.set_shape([[10, 5], [400, 5], [380, 300], [10, 300]])
    assert doc.box["shape"][0] == [0, 0]
    assert (h["x"], h["y"]) == (40, 55)


def test_free_rect_for_the_sized_to_fit_cup():
    doc = M.sample_doc()
    pw, pd = doc.plate_size()
    r = doc.free_rect_at(pw - 20, pd - 20)
    assert r and doc.inside(r)
    assert not any(doc.overlap(r, doc.rect(h)) for h in doc.holders())


def test_parse_lengths():
    d = {"units": "in"}
    assert abs(M.parse_length(d, "1 1/4") - 31.75) < 1e-9
    assert M.parse_length(d, "12mm") == 12
    assert abs(M.parse_length({"units": "mm"}, "3/4in") - 19.05) < 1e-9
    assert M.parse_length(d, "abc") is None


def test_round_trip_json():
    doc = M.sample_doc()
    again = M.Doc.from_json(doc.to_json())
    assert again.d == doc.d


def test_offset_grows_and_shrinks():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert abs(abs(PL.area(PL.offset(sq, 1))) - 144) < 1e-6
    assert abs(abs(PL.area(PL.offset(sq, -1))) - 64) < 1e-6
