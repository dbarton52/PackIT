"""Cuts you place yourself on a holder too big for the bed, and tools set lower with the top cut down round them."""
import copy

import pytest


def _shapes():
    from packit.bins import toolshape as TS
    return [TS.shape_from_template(k, {}) for k in ("screwdriver", "wrench")]


def _big_holder(w=330.0, d=300.0):
    """A shaped holder bigger than a 256 mm bed both ways, so it prints in four pieces."""
    from packit import model as M, shaped
    doc = M.sample_doc()
    doc.box.update(W=600.0, D=500.0)
    doc.plate["mount"] = "loose"
    doc.plate["bed"] = {"x": 256.0, "y": 256.0}
    doc.resnap()
    e = shaped.lib_entry(_shapes()[0])
    h = M.new_holder(doc.next_id(), e["key"], lib_entry=e)
    h["p"]["w"], h["p"]["d"] = w, d
    h["x"], h["y"] = 5.0, 5.0
    doc.holders().append(h)
    return doc, h


def test_automatic_cuts_then_your_own():
    doc, h = _big_holder()
    sp = doc.split_plan(h)
    assert sp["n"] == 4 and sp["ok"] and not sp.get("manual")
    doc.set_holder_cuts(h, [120.0], [150.0])
    sp = doc.split_plan(h)
    assert sp["manual"] and sp["xs"] == [120.0] and sp["ys"] == [150.0] and sp["ok"]
    # a piece too big for the bed is caught
    doc.set_holder_cuts(h, [40.0], [150.0])
    assert not doc.split_plan(h)["ok"]
    assert not doc.bed_ok(h)
    # turning the holder goes back to PackIT's own cuts
    doc.set_holder_cuts(h, [120.0], [150.0])
    h["rot"] = 90
    sp = doc.split_plan(h)
    assert not sp.get("manual") and sp["ok"]
    h["rot"] = 0
    assert doc.split_plan(h)["manual"]
    doc.clear_holder_cuts(h)
    assert not doc.split_plan(h).get("manual")


def test_even_cuts_make_pieces_the_same_size():
    doc, h = _big_holder()
    xs, ys = doc.even_holder_cuts(h)
    assert len(xs) == 1 and len(ys) == 1
    dm = doc.dims(h)
    assert abs(xs[0] - dm["w"] / 2) < 0.1 and abs(ys[0] - dm["d"] / 2) < 0.1
    pcs = doc.holder_pieces(h, xs, ys)
    areas = [p["w"] * p["d"] for p in pcs]
    assert len(pcs) == 4 and max(areas) - min(areas) < 50 and all(p["ok"] for p in pcs)


def test_pieces_are_cut_where_you_chose(tmp_path):
    from packit import solids as S
    doc, h = _big_holder()
    doc.set_holder_cuts(h, [165.0], [150.0])
    parts = S.parts_for(doc)
    pieces = [p for p in parts if p["meta"].get("holder") == h["id"] and "piece" in p["meta"]]
    assert len(pieces) == 4
    cache = S.PartCache()
    sizes = []
    for p in pieces:
        v, f = cache.get(p)
        sizes.append((round(v[:, 0].max() - v[:, 0].min()), round(v[:, 1].max() - v[:, 1].min())))
    dm = doc.dims(h)
    # every piece is about half the holder each way
    for w, d in sizes:
        assert abs(w - dm["w"] / 2) < 3 and abs(d - dm["d"] / 2) < 3


def test_cuts_through_pockets_are_counted():
    doc, h = _big_holder()
    sp = doc.split_plan(h)
    assert doc.cuts_through_pockets(h, sp["xs"], sp["ys"]) == 0      # PackIT's own cuts miss the pockets
    t = h["p"]["tools"][0]
    pts = [q for kind, poly in __import__("packit.shaped", fromlist=["x"]).outlines(h["p"]) if kind == "pocket"
           for q in poly]
    x_mid = (min(q[0] for q in pts) + max(q[0] for q in pts)) / 2 + doc.dims(h)["ox"]
    assert t and doc.cuts_through_pockets(h, [x_mid], []) == 1


def test_holder_cuts_dialog(qapp):
    from packit.ui.holdersplit import HolderCutsDialog
    doc, h = _big_holder()
    dlg = HolderCutsDialog(None, doc, h)
    assert dlg.ok.isEnabled()
    dlg.even.click()
    assert dlg.view.manual and len(dlg.view.xs) == 1
    # take a cut away: a piece is now too big, so it can't be used
    dlg.view.remove_cut("x", 0)
    assert not dlg.ok.isEnabled()
    dlg.add_x.click()
    assert dlg.ok.isEnabled()
    dlg._accept()
    how, (xs, ys) = dlg.result
    assert how == "manual" and len(xs) == 1 and len(ys) == 1
    dlg2 = HolderCutsDialog(None, doc, h)
    dlg2.auto.click()
    dlg2._accept()
    assert dlg2.result == ("auto", None)


def _tray(lower=None, lowerW=None):
    from packit import shaped
    p = shaped.new_params(_shapes())
    t = p["tools"][1]
    t["lower"] = lower
    t["lowerW"] = lowerW
    return p


def test_lowering_a_tool_cuts_the_top_down_round_it():
    from packit import shaped
    from packit.bins import tooltray as TT
    base = _tray()
    low = _tray(lower=10.0)
    d0, b0 = shaped.pseudo(base)
    d1, b1 = shaped.pseudo(low)
    t0, t1 = b0["tools"][1], b1["tools"][1]
    assert TT.pocket_depth(d1, b1, t1) == pytest.approx(TT.pocket_depth(d0, b0, t0) + 10.0)
    assert TT.tool_up(d1, b1, t1) <= TT.tool_up(d0, b0, t0)
    steps = TT.step_parts(d1, b1, t1)
    assert len(steps) == 1 and steps[0]["depth"] == 10.0
    # the cut-down area reaches LOWER_W past the pocket
    pocket, _ = TT.footprint(d1, b1, t1, with_grab=False)
    pb, sb = pocket.bounds(), steps[0]["cs"].bounds()
    assert sb[2] - sb[0] == pytest.approx(pb[2] - pb[0] + 2 * TT.LOWER_W, abs=1.0)
    # at the same height, the lowered tool takes more out
    H = max(shaped.needed_height(base, 1.6), shaped.needed_height(low, 1.6))
    assert shaped.cavity(low, H, 1.6).volume() > shaped.cavity(base, H, 1.6).volume() + 1000


def test_lowering_with_no_cut_down_area_just_deepens_the_pocket():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = _tray(lower=8.0, lowerW=0.0)
    d, b = shaped.pseudo(p)
    t = b["tools"][1]
    assert TT.step_parts(d, b, t) == [] and TT.tool_drop(d, b, t) == 8.0


def test_lowering_adds_to_a_cord_wrap():
    """A tool whose cord wraps round it can still be lowered: it and its wrap space go down together."""
    from packit import shaped
    from packit.bins import tooltray as TT
    p0 = _tray()
    p0["tools"][1]["cord"] = "wrap"
    p = _tray(lower=15.0)
    p["tools"][1]["cord"] = "wrap"
    d0, b0 = shaped.pseudo(p0)
    d, b = shaped.pseudo(p)
    t0, t = b0["tools"][1], b["tools"][1]
    h = TT.wrap_size(d, b, t)[1]
    assert TT.tool_drop(d, b, t) == pytest.approx(h + 15.0)
    wrap = [q for q in TT.cord_parts(d, b, t) if q["kind"] == "wrap"][0]
    wrap0 = [q for q in TT.cord_parts(d0, b0, t0) if q["kind"] == "wrap"][0]
    assert wrap["depth"] == pytest.approx(wrap0["depth"] + 15.0)
    assert any(q["kind"] == "step" and q["depth"] == 15.0 for q in TT.cord_parts(d, b, t))


def test_lower_it_by_works_with_a_wrapped_cord(qapp):
    from packit import shaped
    from packit.bins.ui.tray_editor import TrayEditor
    from packit.bins.ui.widgets import LenEdit
    p = _tray()
    p["tools"][1]["cord"] = "wrap"
    tdoc, b = shaped.pseudo(p)
    ed = TrayEditor(None, tdoc, b, holder=lambda bb: (20.0, 0.0))
    ed.canvas.sel = 1
    ed._changed()
    from PySide6.QtWidgets import QLabel
    lab = [w for w in ed.findChildren(QLabel) if w.text() == "Lower it by"]
    assert lab
    edits = [w for w in ed.findChildren(LenEdit) if w.isEnabled()]
    assert edits


def test_lowered_area_running_into_another_tool_is_flagged():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = _tray(lower=10.0, lowerW=60.0)
    d, b = shaped.pseudo(p)
    msgs = [m for m, _ in TT.problems(d, b)]
    assert any("lowered area round" in m and "runs into" in m for m in msgs)
    assert not any("lowered area" in m and "bin wall" in m for m in msgs)


def test_tray_editor_lower_rows(qapp):
    from packit import shaped
    from packit.bins.ui.tray_editor import TrayEditor
    from packit.bins.ui.widgets import LenEdit
    p = _tray()
    tdoc, b = shaped.pseudo(p)
    ed = TrayEditor(None, tdoc, b, holder=lambda bb: (20.0, 0.0))
    ed.canvas.sel = 1
    ed._changed()
    from PySide6.QtWidgets import QLabel
    labels = [w.text() for w in ed.findChildren(QLabel)]
    assert "Lower it by" in labels and "Cut down round it" in labels


def test_choose_where_its_cut_from_the_holder_panel(monkeypatch):
    from PySide6.QtWidgets import QApplication, QPushButton
    from packit.ui import holdersplit
    from packit.ui.main_window import MainWindow
    doc, h = _big_holder()
    w = MainWindow(None)
    w.doc = doc
    w._after_load(False)
    w.sel = h["id"]
    w.inspector.refresh()
    QApplication.processEvents()
    btn = [b for b in w.inspector.findChildren(QPushButton) if b.text().startswith("Choose where it")]
    assert btn

    def fake_exec(dlg):
        dlg.even.click()
        dlg._accept()
        return True
    monkeypatch.setattr(holdersplit.HolderCutsDialog, "exec", fake_exec)
    btn[0].click()
    hh = w.doc.find(h["id"])
    sp = w.doc.split_plan(hh)
    assert sp["manual"] and sp["n"] == 4
    w.command("undo")
    assert not w.doc.split_plan(w.doc.find(h["id"])).get("manual")
    w.dirty = False
    w.close()


# ---------------------------------------------------------------- drawn areas and holes
def test_area_round_a_tool_sinks_it_and_the_top():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = _tray()
    d, b = shaped.pseudo(p)
    t = b["tools"][1]
    before = TT.pocket_depth(d, b, t)
    a = TT.area_round_tool(d, b, t)
    assert a["kind"] == "area" and a["shape"] == "poly" and len(a["pts"]) > 8
    a["depth"] = 14.0
    TT.cuts(b).append(a)
    assert TT.area_drop(b, t) == 14.0
    assert TT.pocket_depth(d, b, t) == pytest.approx(before + 14.0)
    assert TT.area_drop(b, b["tools"][0]) == 0.0           # the other tool isn't in it
    p2 = shaped.from_pseudo(copy.deepcopy(p), b, d.d["tools"])
    assert p2["tray"]["cuts"][0]["depth"] == 14.0
    H = shaped.needed_height(p2, 1.6)
    assert shaped.cavity(p2, H, 1.6).volume() > shaped.cavity(p, H, 1.6).volume() + 2000
    # it shows on the plan
    assert len(shaped.outlines(p2)) > len(shaped.outlines(p))


def test_rectangle_area_and_holes_cut_into_the_holder():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = _tray()
    p["w"], p["d"] = 260.0, 160.0
    d, b = shaped.pseudo(p)
    TT.cuts(b).append({"kind": "area", "shape": "rect", "x": 230.0, "y": 80.0, "w": 40.0, "h": 120.0, "depth": 8.0})
    h = {"kind": "hole", "shape": "circle", "x": 225.0, "y": 40.0, "d": 6.0, "depth": 25.0}
    TT.cuts(b).append(h)
    more = TT.copy_hole(b, h, 3, "y")
    assert [c["y"] for c in more] == [50.0, 60.0, 70.0]
    parts = TT.shape_parts(b)
    holes = [q for q in parts if q["kind"] == "hole"]
    assert len(holes) == 4 and all(q["top"] == 8.0 and q["depth"] == 33.0 for q in holes)
    assert TT.cuts_depth(b) == 33.0
    assert not [m for m, _ in TT.problems(d, b) if "hole" in m.lower()]
    p2 = shaped.from_pseudo(copy.deepcopy(p), b, d.d["tools"])
    assert shaped.depth(p2) >= 33.0
    H = shaped.needed_height(p2, 1.6)
    cav = shaped.cavity(p2, H, 1.6)
    # the holes go all the way down: the cavity reaches within a few mm of the floor under them
    assert cav.bounding_box()[2] <= H - 33.0 + 0.01


def test_hole_running_into_a_tool_or_wall_is_flagged():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = _tray()
    d, b = shaped.pseudo(p)
    t = b["tools"][0]
    TT.cuts(b).append({"kind": "hole", "shape": "circle", "x": t["x"], "y": t["y"], "d": 6.0, "depth": 10.0})
    TT.cuts(b).append({"kind": "hole", "shape": "circle", "x": 0.5, "y": 0.5, "d": 6.0, "depth": 10.0})
    msgs = [m for m, _ in TT.problems(d, b)]
    assert any(m.startswith("A hole runs into “") for m in msgs)
    assert "A hole runs into the bin wall." in msgs


def test_tray_editor_draws_areas_and_holes(qapp):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from packit import shaped
    from packit.bins import tooltray as TT
    from packit.bins.ui.tray_editor import TrayEditor
    p = _tray()
    tdoc, b = shaped.pseudo(p)
    ed = TrayEditor(None, tdoc, b, holder=lambda bb: (30.0, 0.0))
    ed.resize(1300, 850)
    ed.show()
    cv = ed.canvas
    # a hole where you click
    cv.set_mode("hole")
    pt = cv.to(20.0, 20.0).toPoint()
    QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, pt)
    cl = TT.cuts(ed.b)
    assert len(cl) == 1 and cl[0]["kind"] == "hole" and abs(cl[0]["x"] - 20) < 1 and cv.csel == 0
    # its panel copies it into a row
    from PySide6.QtWidgets import QPushButton
    btn = [w for w in ed.findChildren(QPushButton) if w.text() == "more →"]
    assert btn
    btn[0].click()
    assert len(TT.cuts(ed.b)) == 4
    # a rectangle dragged out
    cv.set_mode("rect")
    a, z = cv.to(60.0, 20.0).toPoint(), cv.to(120.0, 60.0).toPoint()
    QTest.mousePress(cv, Qt.LeftButton, Qt.NoModifier, a)
    QTest.mouseMove(cv, z)
    QTest.mouseRelease(cv, Qt.LeftButton, Qt.NoModifier, z)
    r = TT.cuts(ed.b)[-1]
    assert r["kind"] == "area" and r["shape"] == "rect" and abs(r["w"] - 60) < 1.5 and abs(r["h"] - 40) < 1.5
    # an outline clicked round, finished with Enter
    cv.set_mode("poly")
    for x, y in ((150, 20), (190, 20), (190, 60)):
        QTest.mouseClick(cv, Qt.LeftButton, Qt.NoModifier, cv.to(x, y).toPoint())
    QTest.keyClick(cv, Qt.Key_Return)
    assert TT.cuts(ed.b)[-1]["shape"] == "poly" and len(TT.cuts(ed.b)[-1]["pts"]) == 3
    # round the selected tool, then delete it with the Delete key
    cv.sel = 1
    ed._area_round_tool()
    assert TT.cuts(ed.b)[-1]["shape"] == "poly" and cv.csel == len(TT.cuts(ed.b)) - 1
    n = len(TT.cuts(ed.b))
    QTest.keyClick(cv, Qt.Key_Delete)
    assert len(TT.cuts(ed.b)) == n - 1
    ed._apply()
    nb, _ = ed.result
    assert len(nb["tray"]["cuts"]) == n - 1
