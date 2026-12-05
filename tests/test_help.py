"""Hover tips on every control, and the windows that use them."""

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QToolTip


def test_every_control_has_a_hover_tip(tmp_path):
    import tipaudit
    assert tipaudit.states(QApplication.instance(), tmp_path) == []


def test_tip_shows_when_the_pointer_rests():
    from packit import model as M
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    w.sel = w.doc.holders("floor")[0]["id"]
    w.inspector.refresh()
    w.show()
    QApplication.processEvents()
    field = next(e for e in w.inspector.findChildren(QLineEdit) if e.isVisible() and not e.toolTip())
    QApplication.sendEvent(field, QHelpEvent(QEvent.ToolTip, QPoint(5, 5), field.mapToGlobal(QPoint(5, 5))))
    assert QToolTip.text()
    QToolTip.hideText()
    w.dirty = False
    w.close()


def test_tip_lookup_prefers_the_narrowest_key():
    from packit.ui import tips
    tips.add({"Zzwidth": "plain", "Sizzle|Zzwidth": "in a section", "FooDialog|Sizzle|Zzwidth": "in a window"})
    assert tips._look("Other", "Zzwidth") == "plain"
    assert tips._look("Other", "Zzwidth", "Sizzle") == "in a section"
    assert tips._look("FooDialog", "Zzwidth:", "Sizzle") == "in a window"


def test_containers_switch_with_their_own_undo(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from packit import model as M
    from packit.ui.main_window import MainWindow
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Drawer 2", True)))
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    w.command("addbox")
    assert len(w.boxes) == 2 and w.cur == 1 and w.doc.d["name"] == "Drawer 2"
    w.set_box("W", 300.0)
    assert w.doc.box["W"] == 300.0 and len(w.undo_stack) == 1
    w.switch_container(0)
    assert w.doc.d["name"] != "Drawer 2" and w.undo_stack == []
    w.switch_container(1)
    w.command("undo")
    assert w.doc.box["W"] != 300.0
    path = str(tmp_path / "p.packit")
    assert w._save(path)
    w2 = MainWindow(path)
    assert len(w2.boxes) == 2 and w2.boxtabs.count() == 2
    for x in (w, w2):
        x.dirty = False
        x.close()
