from packit.bins import model as M


def test_parse_length_mm_and_inches():
    mm, inch = {"units": "mm"}, {"units": "in"}
    assert M.parse_length(mm, "120") == 120
    assert abs(M.parse_length(inch, "11 3/4") - 11.75 * 25.4) < 1e-9
    assert abs(M.parse_length(mm, "3/4in") - 19.05) < 1e-9
    assert abs(M.parse_length(inch, "298mm") - 298) < 1e-9
    assert abs(M.parse_length(inch, '11.75"') - 298.45) < 1e-9
    assert M.parse_length(mm, "abc") is None


def test_sample_layout_has_no_misfits():
    doc = M.sample_doc()
    assert doc.misfits() == []


def test_refuses_overlap_and_wall():
    doc = M.sample_doc()
    b = doc.level()["bins"][0]
    r = dict(b, x=b["x"] + 5)
    assert doc.problems(r, None)                       # overlaps the original
    assert doc.problems({"x": -5, "y": 0, "w": 50, "d": 50, "kind": "fixed"})
    assert not doc.problems({"x": 200, "y": 320, "w": 60, "d": 60, "kind": "fixed"})


def test_free_rect_and_fill_all():
    doc = M.sample_doc()
    fr = doc.free_rect_at(250, 350)
    assert fr and fr["w"] > 20 and fr["d"] > 20
    added, fillers = doc.fill_all()
    assert added + fillers > 0
    assert doc.misfits() == []


def test_roundtrip_json():
    doc = M.sample_doc()
    doc.add_level()
    again = M.Doc.from_json(doc.to_json())
    assert again.d == doc.d


def test_levels_share_height():
    doc = M.Doc()
    h1 = doc.level_height(0)
    doc.add_level()
    assert doc.level_height(0) < h1
    assert abs(doc.level_z(1) - (doc.level_height(0) + doc.d["trayT"])) < 1e-9


def test_gridfinity_height_is_units_of_7():
    doc = M.sample_doc()
    gf = next(b for b in doc.all_bins() if b["kind"] == "gf")
    assert doc.bin_height(gf) % 7 == 0
