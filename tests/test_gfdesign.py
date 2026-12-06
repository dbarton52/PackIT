"""The Gridfinity bin designer: new settings in the solid, and the panel that makes a bin."""
import pytest
from PySide6.QtWidgets import QApplication, QPushButton


def _gf_doc():
    from packit import model as M
    doc = M.sample_doc()
    doc.plate["mount"] = "gridfinity"
    doc.resnap()
    del doc.holders()[:]
    return doc


def _solid(doc, **kw):
    from packit import model as M, solids as S
    p = dict(M.LIB["gf32"]["p"], divX=3, divY=2, hu=6)
    p.update(kw)
    h = M.new_holder(1, "gf32", 0, 0, lib_entry=dict(M.LIB["gf32"], p=p, h=M.gf_height(p)))
    return S.holder_solid(doc, h)


def test_old_bins_build_the_same():
    from packit import model as M
    g = M.geom("gfbin", M.LIB["gf22"]["p"])
    assert [round(c["x"], 2) for c in g["divs"]][:2] == [1.6, round(1.6 + (83.5 - 3 * 1.6) / 2 + 1.6, 2)]


@pytest.mark.parametrize("kw, more", [
    ({"wall": 2.4}, True), ({"divT": 1.0}, False), ({"divH": 15}, False),
    ({"divShape": "notch"}, False), ({"divShape": "slope"}, False),
    ({"tab": True, "tabW": 10}, True), ({"scoop": True, "scoopR": 10}, True)])
def test_each_setting_changes_the_bin(kw, more):
    doc = _gf_doc()
    base = _solid(doc).volume()
    s = _solid(doc, **kw)
    assert s.status().name == "NoError" and s.num_vert() > 0
    assert (s.volume() > base + 1) if more else (s.volume() < base - 1)


def test_lowered_dividers_only_tab_the_back_row():
    from packit import model as M, solids as S
    p = dict(M.LIB["gf32"]["p"], divX=1, divY=2, hu=6, tab=True, divH=12)
    g = M.geom("gfbin", p)
    extras = S.bin_extras(p, g, 0, 0, M.gf_height(p), 1.6, "gfbin")
    assert len(extras) == 1


def test_designer_adds_and_saves_bins():
    from packit import model as M
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = _gf_doc()
    w._after_load(False)
    w.command("gfdesign")
    QApplication.processEvents()
    assert w.inspector.designer is not None and w.inspector.title.text() == "New Gridfinity bin"
    d = w.inspector.designer
    d["p"].update(divX=2, divShape="notch", tab=True, w=M.gf_size(3), hu=5)
    d["h"] = M.gf_height(d["p"])
    w.inspector.refresh()
    QApplication.processEvents()
    add = [b for b in w.inspector.findChildren(QPushButton) if "Add to box" in b.text()][0]
    add.click()
    QApplication.processEvents()
    h = w.doc.find(w.sel)
    assert h["geo"] == "gfbin" and h["p"]["divShape"] == "notch" and h["p"]["w"] == M.gf_size(3)
    assert h["h"] == M.gf_height(h["p"]) and w.inspector.designer is None
    # the placed bin shows the same settings, and a change is one undo step
    w.inspector.refresh()
    QApplication.processEvents()
    assert any(b.text() == "Divider shape" for b in w.inspector.findChildren(type(w.inspector.title)))
    w.command("gfdesign")
    QApplication.processEvents()
    save = [b for b in w.inspector.findChildren(QPushButton) if "Save to my holders" in b.text()][0]
    n = len(w.doc.d["custom"])
    save.click()
    assert len(w.doc.d["custom"]) == n + 1 and w.doc.d["custom"][-1]["geo"] == "gfbin"
    w.dirty = False
    w.close()


def test_inspector_edits_a_placed_bin():
    from packit import model as M
    from packit.ui import gfdesign as G
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = _gf_doc()
    w._after_load(False)
    w.auto_place(M.LIB["gf21"])
    h = w.doc.holders()[-1]
    w.sel = h["id"]
    w.inspector.refresh()
    hid = h["id"]
    secs = G.gf_sections(w.doc, h, lambda fn: w.mutate(lambda: fn(w.doc.find(hid))))
    assert secs
    w.mutate(lambda: w.doc.find(hid)["p"].update(divH=10))
    assert w.doc.find(hid)["p"]["divH"] == 10
    w.command("undo")
    assert not w.doc.find(hid)["p"].get("divH")
    w.dirty = False
    w.close()


def _odd_box():
    """A 320 × 250 box with round corners: a partial column, a partial row and trimmed corner cells."""
    doc = _gf_doc()
    doc.box.update(W=320.0, D=250.0, r=20.0)
    doc.resnap()
    return doc


def test_stretch_covers_partial_cells_and_trimmed_corner():
    from packit import model as M, solids as S
    doc = _odd_box()
    xs, ys = doc.gf_lines()
    assert any(abs(b - a - M.GF) > 0.1 for a, b in zip(xs, xs[1:]))      # there is a partial column
    h = M.new_holder(1, "gf22", 0, 0)
    doc.holders().append(h)
    h["x"], h["y"] = doc.snap_xy(xs[1], ys[1])
    assert doc.fits(h)
    # drag the left wall to the box wall and the top wall up: the bin now sits over the trimmed corner cell
    doc.set_bin_rect(h, doc.gf_stretch(h, "L", -50))
    doc.set_bin_rect(h, doc.gf_stretch(h, "T", -50))
    assert h["p"].get("fit") and abs(h["x"] - M.GF_GAP / 2) < 0.01 and abs(h["y"] - M.GF_GAP / 2) < 0.01
    assert doc.fits(h)
    assert doc.gf_footprint(h)            # the trimmed corner cuts a notch out of the rectangle
    sol = S.holder_solid(doc, h)
    assert sol.status().name == "NoError" and sol.volume() > 0
    # the right wall stretches over the partial column at the box wall
    doc.set_bin_rect(h, doc.gf_stretch(h, "R", 10_000))
    x, y, w, d = doc.rect(h)
    assert abs(x + w - (xs[-1] - M.GF_GAP / 2)) < 0.01 and doc.fits(h)
    assert S.holder_solid(doc, h).status().name == "NoError"


def test_stretch_keeps_one_cell_and_whole_cells_stay_plain():
    from packit import model as M
    doc = _odd_box()
    xs, ys = doc.gf_lines()
    h = M.new_holder(1, "gf21", 0, 0)
    doc.holders().append(h)
    h["x"], h["y"] = doc.snap_xy(xs[1], ys[1])
    doc.set_bin_rect(h, doc.gf_stretch(h, "R", h["x"] - 500))       # can't fold past the left wall
    assert doc.rect(h)[2] > M.GF_MIN
    doc.set_bin_rect(h, doc.gf_stretch(h, "R", xs[4]))
    assert not h["p"].get("fit") and h["p"]["w"] == M.gf_size(3)


def test_dragging_a_bin_wall_on_the_plan():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from packit import model as M
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = _odd_box()
    w._after_load(False)
    w.resize(1400, 900)
    w.show()
    QApplication.processEvents()
    xs, ys = w.doc.gf_lines()
    h = M.new_holder(w.doc.next_id() if hasattr(w.doc, "next_id") else 77, "gf11", 0, 0)
    h["x"], h["y"] = w.doc.snap_xy(xs[1], ys[1])
    w.mutate(lambda: w.doc.holders().append(h))
    hid = h["id"]
    w.select(hid)
    pl = w.plate
    x, y, bw, bd = w.doc.rect(h)

    def ev(kind, pt, btn=Qt.LeftButton):
        return QMouseEvent(kind, pt, pt, btn, btn if kind != QMouseEvent.MouseButtonRelease else Qt.NoButton,
                           Qt.NoModifier)
    a = pl.to_screen(x + bw, y + bd / 2)
    assert pl._bin_edge_at(a) == "R"
    pl.mousePressEvent(ev(QMouseEvent.MouseButtonPress, a))
    b = pl.to_screen(xs[3], y + bd / 2)
    pl.mouseMoveEvent(ev(QMouseEvent.MouseMove, b))
    pl.mouseReleaseEvent(ev(QMouseEvent.MouseButtonRelease, b))
    g = w.doc.find(hid)
    assert g["p"]["w"] == M.gf_size(2)
    w.command("undo")
    assert w.doc.find(hid)["p"]["w"] == M.gf_size(1)
    w.dirty = False
    w.close()
