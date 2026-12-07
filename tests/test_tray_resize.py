"""Resizing a bin after tools are in it: no crash, pockets stay put, and a hint when they'd fit smaller."""

import numpy as np
import pytest

from packit.bins import model as M
from packit.bins import orient as O
from packit.bins import subdiv as SD
from packit.bins import toolshape as T
from packit.bins import tooltray as TT


def _nailset(length=127.0, k=1.0):
    xs = np.linspace(0, length, int(length) + 1)
    rs = np.interp(xs, [0, 6, 7, 14, 15, 85, 86, 95, length], [4, 4, 9.5, 9.5, 7, 7, 4, 3.5, 1.2]) * k
    return T.from_stations("nail set", O.stations(xs, rs), {"type": "scan", "round": True})


def _tray():
    doc = M.Doc()
    b = M.new_bin(1, 0.5, 0.5, 4 * M.GF - M.GFGAP, 4 * M.GF - M.GFGAP, kind="gf", handle="none")
    doc.level(0)["bins"].append(b)
    big, small = _nailset(), _nailset(100, 0.8)
    for s in (big, big, small):
        TT.add_tool(doc, b, s)
    return doc, b


def test_resize_keeps_pockets_centred():
    doc, b = _tray()
    TT.arrange(doc, b)
    TT.size_to_tools(doc, b)
    before = [v for t in b["tools"] for v in (t["x"] - b["w"] / 2, t["y"] - b["d"] / 2)]
    SD.resize(doc, b, d=b["d"] - M.GF)
    after = [v for t in b["tools"] for v in (t["x"] - b["w"] / 2, t["y"] - b["d"] / 2)]
    assert after == pytest.approx(before)
    TT.resize(b, w=b["w"] + M.GF)
    assert [v for t in b["tools"] for v in (t["x"] - b["w"] / 2, t["y"] - b["d"] / 2)] == pytest.approx(before)


def test_turned_tools_fit_a_smaller_bin():
    """Two nail sets laid head to tail sit closer than side by side, so the bin can shrink."""
    doc, b = _tray()
    b["tools"] = b["tools"][:2]
    t1, t2 = b["tools"]
    for t in (t1, t2):
        t["rot"] = 0.0
    t1["x"] = t2["x"] = b["w"] / 2
    t1["y"], t2["y"] = b["d"] / 2 - 10.5, b["d"] / 2 + 10.5
    assert TT.problems(doc, b)                  # the collars run into each other side by side
    t2["rot"] = 180.0
    t2["x"] += 2.0
    if TT.problems(doc, b):                     # nudge apart until the web is thick enough
        for _ in range(30):
            t1["y"] -= 0.5
            t2["y"] += 0.5
            if not TT.problems(doc, b):
                break
    assert TT.problems(doc, b) == []
    small = TT.smaller_fit(doc, b)
    assert small is not None and small[1] < b["d"]
    TT.size_to_tools(doc, b)
    assert (b["w"], b["d"]) == pytest.approx(small)
    assert TT.problems(doc, b) == []
    assert TT.smaller_fit(doc, b) is None


def test_editor_size_fields_keep_pockets_and_refuse_mm_in_units(monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
    from packit.bins.ui.tray_editor import TrayEditor
    from packit.bins.ui.widgets import LenEdit
    doc, b = _tray()
    TT.arrange(doc, b)
    TT.size_to_tools(doc, b)
    host = QWidget()
    host.doc = doc
    ed = TrayEditor(host, doc, b)
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    d0 = ed.b["d"]
    rel = [t["y"] - d0 / 2 for t in ed.b["tools"]]
    fields = [le for le in ed.side_scroll.widget().findChildren(LenEdit) if le.unit == "u"]
    old_panel = ed.side_scroll.widget()
    depth = fields[1]
    depth.e.setText(str(int(round((d0 + M.GFGAP) / M.GF)) - 1))
    depth.e.editingFinished.emit()
    assert ed.b["d"] == pytest.approx(d0 - M.GF)
    assert [t["y"] - ed.b["d"] / 2 for t in ed.b["tools"]] == pytest.approx(rel)
    # the old panel (holding the field that sent the signal) is still alive until the event loop runs
    assert ed.side_scroll.widget() is not old_panel
    assert old_panel.isHidden()
    # a millimetre number in a units field is explained, not turned into a 7 metre bin
    fields = [le for le in ed.side_scroll.widget().findChildren(LenEdit) if le.unit == "u"]
    fields[1].e.setText("125")
    fields[1].e.editingFinished.emit()
    assert told and ed.b["d"] == pytest.approx(d0 - M.GF)
    QApplication.processEvents()
    ed.reject()


def test_shaped_holder_editor_has_no_hidden_error(monkeypatch):
    """Arrange tools and pockets in a tool box used to hit an error while the editor was being built."""
    import traceback
    from packit import model as PM, shaped
    from packit.bins.ui import tray_editor
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = PM.sample_doc()
    w._after_load(False)
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(_nailset()))
    h = w.doc.holders()[-1]
    errors = []
    monkeypatch.setattr(traceback, "print_exc", lambda *a, **k: errors.append(1))

    def fake_exec(ed):
        ed._add(_nailset(100, 0.8))
        ed._fit()
        ed._apply()
        return True
    monkeypatch.setattr(tray_editor.TrayEditor, "exec", fake_exec)
    w.edit_shaped(h["id"])
    assert errors == []
    assert len(w.doc.find(h["id"])["p"]["tools"]) == 2
    w.dirty = False
    w.close()
