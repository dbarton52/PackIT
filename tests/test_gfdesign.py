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
