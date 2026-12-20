"""Shaped tool pockets in a tool box insert: the bins' tool library and underside pockets."""
import copy

import pytest


def _shapes():
    from packit.bins import toolshape as TS
    return [TS.shape_from_template(k, {}) for k in ("screwdriver", "wrench")]


def test_pocket_follows_the_underside():
    from packit import shaped
    sh = _shapes()[0]
    assert not sh.get("flat")
    p = shaped.new_params([sh])
    curved = shaped.cavity(p, 20, 1.6)
    p2 = copy.deepcopy(p)
    next(iter(p2["shapes"].values()))["flat"] = True
    flat = shaped.cavity(p2, 20, 1.6)
    # same outline, but the shaped pocket cups the tool, so it removes less
    assert 0.3 * flat.volume() < curved.volume() < 0.9 * flat.volume()
    # it never cuts into the floor or the rim
    x0, y0, z0, x1, y1, z1 = curved.bounding_box()
    assert z0 >= 1.6 - 1e-6 and x0 > 0 and y0 > 0 and x1 < p["w"] and y1 < p["d"]


def test_plan_outline_is_the_mirror_of_bin_coordinates():
    """The plan is y down; a tool's pocket outline lands where the 3D pocket is once mirrored to the world."""
    from packit import shaped
    p = shaped.new_params([_shapes()[1]])
    t = p["tools"][0]
    t["y"] = p["d"] * 0.3            # towards the front of the bin (bin y up = towards the back)
    pts = [q for kind, poly in shaped.outlines(p) if kind == "pocket" for q in poly]
    cy = sum(q[1] for q in pts) / len(pts)
    assert cy > p["d"] / 2           # so it sits in the front half of the plan (y down)
    cav = shaped.cavity(p, 20, 1.6)
    bb = cav.bounding_box()
    assert abs((bb[1] + bb[4]) / 2 - cy) < 8


def test_holder_solid_and_export(tmp_path):
    from packit import exporter as X, model as M, shaped, solids as S
    doc = M.sample_doc()
    e = shaped.lib_entry(_shapes()[0])
    assert e["geo"] == "shaped" and e["h"] > S.FLOOR
    h = M.new_holder(doc.next_id(), e["key"], lib_entry=e)
    spot = doc.first_free(h)
    assert spot
    h["x"], h["y"] = spot
    doc.holders().append(h)
    sol = S.holder_solid(doc, h)
    w, d = doc.dims(h)["w"], doc.dims(h)["d"]
    assert sol.volume() < w * d * h["h"] * 0.97
    files, warns = X.export(doc, S.PartCache(), "unique", ["stl"], str(tmp_path))
    assert files and not warns


def test_inspector_and_editor_round_trip(monkeypatch):
    from PySide6.QtWidgets import QApplication, QPushButton
    from packit import model as M, shaped
    from packit.bins.ui import tray_editor
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(_shapes()[0]))
    h = w.doc.holders()[-1]
    w.sel = h["id"]
    w.inspector.refresh()
    QApplication.processEvents()
    btn = [b for b in w.inspector.findChildren(QPushButton) if b.text().startswith("Arrange tools")]
    assert btn
    second = _shapes()[1]

    def fake_exec(ed):
        ed._add(second)
        ed._fit()
        assert "Holder:" in ed._heights(ed.wdoc, ed.wdoc.d, ed.b)
        ed._apply()
        return True
    monkeypatch.setattr(tray_editor.TrayEditor, "exec", fake_exec)
    w.edit_shaped(h["id"])
    h = w.doc.find(h["id"])
    assert len(h["p"]["tools"]) == 2 and len(h["p"]["shapes"]) == 2
    assert h["h"] == shaped.needed_height(h["p"], w._shaped_floor())
    w.command("undo")
    assert len(w.doc.find(h["id"])["p"]["tools"]) == 1
    w.dirty = False
    w.close()


def test_one_tool_library_brings_binmaker_tools_once(monkeypatch, tmp_path):
    """PackIT keeps the tool library; tools saved in BinMaker are copied in the first time."""
    import json
    from packit.bins.ui import tool_library as TL
    sh = _shapes()[0]
    old = tmp_path / "BinMaker" / "Tools"
    old.mkdir(parents=True)
    (old / "screwdriver-1.bintool").write_text(json.dumps(sh))
    monkeypatch.delenv("PACKIT_TOOLS", raising=False)
    monkeypatch.delenv("BINMAKER_TOOLS", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert [s["id"] for s in TL.load_all()] == [sh["id"]]
    assert (tmp_path / "PackIT" / "Tools" / "screwdriver-1.bintool").exists()
    # deleting it in PackIT doesn't bring it back
    TL.delete(sh["id"])
    assert TL.load_all() == []
    # and the library shows in the holder list, with an Add a tool button
    monkeypatch.setenv("PACKIT_TOOLS", str(tmp_path / "lib"))
    TL.save(sh)
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from packit import model as M
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    QApplication.processEvents()
    texts = [l.text() for l in w.library.findChildren(QLabel)]
    assert "My tools: shaped pockets" in texts and sh["name"] in texts
    assert any(b.text().strip() == "Add a tool…" for b in w.library.findChildren(QPushButton))
    w.dirty = False
    w.close()


def test_editor_shows_the_holder_at_its_gridfinity_size(monkeypatch):
    """On a Gridfinity plate a holder rounds up to whole cells. The pocket editor used to show it at the tools'
    own size, so the walls looked thinner than what printed; now it opens at the printed size, keeps whole
    cells, and the plate adds nothing more around it."""
    from packit import model as M, shaped
    from packit.bins import tooltray as TT
    from packit.bins.ui import tray_editor
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w.doc.plate["mount"] = "gridfinity"
    w._after_load(False)
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(_shapes()[0]))
    h = w.doc.holders()[-1]
    dm = w.doc.dims(h)
    assert dm["uw"] > h["p"]["w"] + 1          # the plate rounds this holder up
    seen = {}

    def fake_exec(ed):
        b = ed.b
        seen["open"] = (b["w"], b["d"])
        assert TT.cell_pitch(b) == M.GF
        ed._add(_shapes()[1])
        ed._fit()
        for v in (b["w"], b["d"]):
            assert abs((v + M.GF_GAP) / M.GF - round((v + M.GF_GAP) / M.GF)) < 1e-6
        assert "cells of the plate" in " ".join(lab.text() for lab in ed.side_scroll.widget().findChildren(
            tray_editor.QLabel))
        ed._apply()
        return True
    monkeypatch.setattr(tray_editor.TrayEditor, "exec", fake_exec)
    w.edit_shaped(h["id"])
    assert seen["open"] == (dm["uw"], dm["ud"])
    h = w.doc.find(h["id"])
    dm = w.doc.dims(h)
    assert (dm["uw"], dm["ud"]) == (h["p"]["w"], h["p"]["d"]) and dm["ox"] == dm["oy"] == 0
    w.dirty = False
    w.close()


def test_holder_on_a_plain_plate_keeps_its_own_size():
    from packit import shaped
    from packit.bins import tooltray as TT
    p = shaped.new_params([_shapes()[0]])
    d, b = shaped.pseudo(p)
    assert TT.cell_pitch(b) is None and (b["w"], b["d"]) == (p["w"], p["d"])


def test_cells_size_without_the_extra_margin_and_say_how_close():
    """A holder that rounds to cells isn't pushed a cell larger by the 3 mm fitting margin, and the checks
    say how much room it would take to drop a cell."""
    from packit import shaped
    from packit.bins import model as BM, tooltray as TT
    p = shaped.new_params([_shapes()[0]])
    d, b = shaped.pseudo(p, cell=BM.GF)
    need = TT.needed_size(d, b, 0.0)
    TT.size_to_tools(d, b)
    assert b["w"] == TT.cells_for(need[0], BM.GF) * BM.GF - BM.GFGAP
    # tools that need 130 mm across take 4 cells (167.5 mm) but are only 4.5 mm too wide for 3 (125.5 mm)
    b["w"], b["d"] = 167.5, 83.5
    real = TT.needed_size
    TT.needed_size = lambda *a, **k: (130.0, 80.0, 0.0, 0.0)
    try:
        assert [(a, n, round(o, 2)) for a, n, o in TT.cell_squeeze(d, b)] == [("w", 4, 4.5)]
    finally:
        TT.needed_size = real
