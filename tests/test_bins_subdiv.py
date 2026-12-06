"""Hand-placed walls and dividers: layout maths and solid builds."""
from packit.bins import geometry as G
from packit.bins import model as M
from packit.bins import subdiv as SD


def _doc_with(b):
    doc = M.Doc()
    doc.level(0)["bins"].append(b)
    return doc


def _build(doc, b):
    cache = G.PartCache()
    parts = [p for p in G.parts_for(doc) if p.get("bid", b["id"]) == b["id"]] or G.parts_for(doc)
    for p in parts:
        arr = cache.get(p)
        assert arr is not None, (p["name"], p["meta"].get("error"))
        assert len(arr[1]) > 0
    return parts


def test_grid_walls_match_even_split():
    b = M.new_bin(1, 0, 0, 120, 80, subX=3, subY=2)
    doc = _doc_with(b)
    walls = SD.grid_walls(doc, b)
    assert len([w for w in walls if w["o"] == "v"]) == 2
    assert len([w for w in walls if w["o"] == "h"]) == 1
    assert len(SD.regions(doc, b, walls)) == 6


def test_t_junction_regions_and_problems():
    b = M.new_bin(1, 0, 0, 120, 80, handle="none")
    b["walls"] = [SD.new_wall(1, "v", 45, None, None), SD.new_wall(2, "h", 30, 45, None)]
    doc = _doc_with(b)
    regs = SD.regions(doc, b)
    assert len(regs) == 3
    assert SD.problems(doc, b) == []
    # a wall hugging the post is flagged once the post is on
    b["handle"] = "post"
    b["walls"].append(SD.new_wall(3, "v", 66, None, None))
    assert any(i == 3 for _, i in SD.problems(doc, b))


def test_custom_walls_build_with_heights_and_notch():
    b = M.new_bin(1, 0, 0, 120, 80, handle="none", label="Test")
    w2 = SD.new_wall(2, "h", 30, 45, None)
    w2.update(h=25, cut={"w": 16, "d": 8, "at": 80})
    b["walls"] = [SD.new_wall(1, "v", 45, None, None), w2]
    b["labels"] = ["a", "b", "c"]
    doc = _doc_with(b)
    _build(doc, b)


def test_custom_removable_dividers_build():
    b = M.new_bin(1, 0, 0, 90, 120, kind="removable", scoops=[], handle="none")
    b["dividers"] = [SD.new_divider(1, 25), SD.new_divider(2, 45), SD.new_divider(3, 90)]
    b["dividers"][1].update(h=20, cut="notch")
    b["dividers"][2].update(cut="none", t=2.4)
    doc = _doc_with(b)
    assert SD.problems(doc, b) == []
    parts = _build(doc, b)
    assert len(parts) >= 4      # the bin plus a plate for each divider


def test_rotate_and_resize_keep_walls_inside():
    b = M.new_bin(1, 0, 0, 120, 80, handle="none")
    b["walls"] = [SD.new_wall(1, "v", 45, None, None), SD.new_wall(2, "h", 30, 45, None)]
    doc = _doc_with(b)
    n = len(SD.regions(doc, b))
    SD.rotate(b)
    b["w"], b["d"] = b["d"], b["w"]
    assert len(SD.regions(doc, b)) == n
    assert SD.problems(doc, b) == []
    SD.resize(doc, b, w=160)
    assert len(SD.regions(doc, b)) == n
    assert all(w["pos"] < 160 for w in b["walls"] if w["o"] == "v")


def test_saved_file_round_trips_walls():
    doc = M.sample_doc()
    b = doc.level(0)["bins"][0]
    b["walls"] = SD.grid_walls(doc, b)
    again = M.Doc.from_json(doc.to_json())
    assert again.level(0)["bins"][0]["walls"] == b["walls"]


def test_divider_dead_centre_on_post_prints_in_halves():
    b = M.new_bin(1, 0, 0, 90, 120, kind="removable", scoops=[])     # centre post on
    b["dividers"] = [SD.new_divider(1, 30), SD.new_divider(2, 60), SD.new_divider(3, 90)]
    doc = _doc_with(b)
    assert SD.problems(doc, b) == []
    parts = _build(doc, b)
    assert any("2 halves" in p["name"] for p in parts)
    # just off centre still clashes
    b["dividers"][1]["pos"] = 63
    assert any(i == 2 for _, i in SD.problems(doc, b))


def test_post_grip_only_removes_material():
    from packit.bins.bingen import plans

    def solid(grip):
        b = M.new_bin(1, 0, 0, 90, 90, postGrip=grip)
        doc = _doc_with(b)
        _, spec = G.bin_spec(doc, b, doc.bin_height(b, 0))
        return G.run_ops(plans.merge_ops(plans.bin_plan(spec)[0]))
    smooth = solid("smooth")
    for g in ("ridges", "rings", "knurl"):
        m = solid(g)
        assert (m - smooth).volume() < 1e-3        # nothing sticks out: stacking and lids unaffected
        assert (smooth - m).volume() > 10
