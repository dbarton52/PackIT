"""Finds controls a person can change that have no hover tip. Used by test_tooltips.py."""
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget,
                               QMenu, QScrollBar, QTableWidget, QWidget)

from packit.ui import tips

INTERACTIVE = (QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox, QAbstractSlider, QTableWidget, QListWidget)


VERBOSE = False


def missing(root, where, verbose=None):
    verbose = VERBOSE if verbose is None else verbose
    out = []
    for w in [root] + root.findChildren(QWidget):
        if isinstance(w, QScrollBar) or w.objectName().startswith("qt_") or w.objectName() == "SecHead":
            continue
        if isinstance(w, QLineEdit) and isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox)):
            continue
        if not isinstance(w, INTERACTIVE) or w.isHidden():
            continue
        if verbose:
            print(where, type(w).__name__, repr(getattr(w, "text", lambda: "")() if not isinstance(w, QComboBox) else w.currentText())[:40], "=>", tips.resolve(w)[:70])
        if not tips.resolve(w):
            t = w.text() if hasattr(w, "text") and isinstance(w, QAbstractButton) else \
                (w.placeholderText() or w.text()) if isinstance(w, QLineEdit) else \
                w.currentText() if isinstance(w, QComboBox) else ""
            lab = tips._row_label(w) or (tips._row_label(w.parentWidget()) if w.parentWidget() else None)
            out.append("%s [%s] %s text=%r row=%r name=%r" % (where, tips._window_name(w), type(w).__name__, t, lab,
                                                                w.objectName()))
    for m in root.findChildren(QMenu):
        for a in m.actions():
            if a.isSeparator() or a.menu() or not a.text():
                continue
            if not tips.action_tip(a, tips._window_name(m.parentWidget() or m)):
                out.append("%s menu %r > %r" % (where, m.title(), a.text()))
    return out


def states(app):
    """Open every window in the states that show different controls, and list controls without a tip."""
    from PySide6.QtCore import QSettings
    from packit.bins import model as M, toolshape, tooltray
    from packit.bins.ui.main_window import BinsWindow as MainWindow
    out = []
    w = MainWindow(None)
    w.doc = M.sample_doc()
    for lev in (0, 1):
        if lev == 1:
            w.command("addlevel")
        for mode in ("tray", "stack"):
            if lev == 1:
                w.set_level_mode(mode)
            w.sel = None
            w.inspector.refresh()
            app.processEvents()
            out += missing(w, "main/level%d/%s" % (lev, mode))
    w.set_level(0)
    for b in list(w.doc.level(0)["bins"]):
        w.sel = b["id"]
        w.inspector.refresh()
        app.processEvents()
        out += missing(w.inspector, "inspector/" + b["kind"])
    tb = M.new_bin(999, 0.5, 0.5, 5 * M.GF - M.GFGAP, 3 * M.GF - M.GFGAP, kind="gf", handle="none")
    w.doc.level(0)["bins"].append(tb)
    tooltray.add_tool(w.doc, tb, toolshape.shape_from_template("screwdriver", {}))
    w.sel = 999
    w.inspector.refresh()
    app.processEvents()
    out += missing(w.inspector, "inspector/tray")
    from packit.bins.ui.bin_editor import BinEditor
    for b in w.doc.level(0)["bins"]:
        if b.get("tools") or b["kind"] not in ("fixed", "removable", "gf"):
            continue
        ed = BinEditor(w, w.doc, b)
        ed.show()
        app.processEvents()
        out += missing(ed, "bineditor/" + b["kind"])
        for sel in ([("item", ed.st.items()[0]["id"])] if ed.st.items() else []) + [("cell", 0)]:
            ed.canvas.sel = sel
            ed._rebuild()
            app.processEvents()
            out += missing(ed, "bineditor-%s/%s" % (sel[0], b["kind"]))
        ed.close()
    from packit.bins.ui.tray_editor import TrayEditor
    for ch in ("none", "x"):
        tb["tray"]["channel"] = ch
        tb["tray"]["walls"] = "custom"
        tb["tray"]["tops"] = "level"
        te = TrayEditor(w, w.doc, tb)
        te.show()
        te.canvas.sel = 0
        te._changed()
        app.processEvents()
        out += missing(te, "trayeditor/" + ch)
        te.close()
    from packit.bins.ui import tool_maker as TM
    for cls in (TM.ScanToolDialog, TM.PhotoToolDialog, TM.TemplateToolDialog):
        d = cls(w, w.doc)
        d.show()
        app.processEvents()
        out += missing(d, cls.__name__)
        d.close()
    from packit.bins.ui.cutout_editor import CutoutEditor
    sh = next(iter(w.doc.d.get("tools").values()))
    d = CutoutEditor(w, w.doc, sh, note="A note")
    d.show()
    app.processEvents()
    out += missing(d, "cutouteditor")
    d.close()
    from packit.bins.ui import dialogs as D
    d = D.BinsExportDialog(w, w.doc, QSettings("PackITAudit", "x"), True, {"unique": 3})
    d.show()
    app.processEvents()
    out += missing(d, "export")
    d.close()
    w.dirty = False
    return out
