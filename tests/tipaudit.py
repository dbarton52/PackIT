"""Finds controls a person can change that have no hover tip. Used by test_help.py."""
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit, QListWidget,
                               QMenu, QScrollBar, QTableWidget, QTabBar, QWidget)

from packit.ui import tips

INTERACTIVE = (QAbstractButton, QComboBox, QLineEdit, QAbstractSpinBox, QAbstractSlider, QTableWidget, QListWidget,
               QTabBar)

VERBOSE = False


def missing(root, where, verbose=None):
    verbose = VERBOSE if verbose is None else verbose
    out = []
    for w in [root] + root.findChildren(QWidget):
        if isinstance(w, QScrollBar) or w.objectName().startswith("qt_") or w.objectName() == "SecHead":
            continue
        if isinstance(w, QLineEdit) and isinstance(w.parentWidget(), (QComboBox, QAbstractSpinBox)):
            continue
        # the scroll buttons Qt adds to a tab bar
        if isinstance(w, QAbstractButton) and isinstance(w.parentWidget(), QTabBar):
            continue
        if not isinstance(w, INTERACTIVE) or w.isHidden():
            continue
        if verbose:
            print(where, type(w).__name__, tips.resolve(w)[:70])
        if not tips.resolve(w):
            t = w.text() if hasattr(w, "text") and isinstance(w, QAbstractButton) else \
                (w.placeholderText() or w.text()) if isinstance(w, QLineEdit) else \
                w.currentText() if isinstance(w, QComboBox) else ""
            lab = tips._row_label(w) or (tips._row_label(w.parentWidget()) if w.parentWidget() else None)
            out.append("%s [%s] %s text=%r row=%r sec=%r" % (where, tips._window_name(w), type(w).__name__, t, lab,
                                                             tips._section(w)))
    for m in root.findChildren(QMenu):
        for a in m.actions():
            if a.isSeparator() or a.menu() or not a.text():
                continue
            if not tips.action_tip(a, tips._window_name(m.parentWidget() or m)):
                out.append("%s menu %r > %r" % (where, m.title(), a.text()))
    return out


def _uniq(xs):
    seen, out = set(), []
    for x in xs:
        k = x.split(" ", 1)[1]
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def states(app, tmp=None):
    """Open every window in the states that show different controls, and list controls without a tip."""
    from PySide6.QtCore import QSettings
    from packit import model as M
    from packit.ui.main_window import MainWindow
    out = []
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    w.show()
    for s in ("floor", "lid"):
        w.set_surface(s)
        w.sel = None
        w.inspector.refresh()
        app.processEvents()
        out += missing(w, "main/" + s)
    w.set_surface("floor")
    w.command("addtray")
    w.sel = None
    w.inspector.refresh()
    app.processEvents()
    out += missing(w, "main/tray")
    # one of every holder in the library, selected in turn
    w.set_surface("floor")
    for mount in ("grid", "gridfinity", "loose"):
        w.doc.plate["mount"] = mount
        for L in M.LIB.values():
            h = M.new_holder(9000, L["key"], 5, 5)
            w.doc.holders("floor").append(h)
            w.sel = 9000
            w.inspector.refresh()
            app.processEvents()
            out += missing(w.inspector, "inspector/%s/%s" % (mount, L["key"]))
            w.doc.holders("floor").remove(h)
    w.doc.plate["mount"] = "grid"
    w.sel = None
    from packit.ui import dialogs as D
    d = D.BoxDialog(w, w.doc, QSettings("PackITAudit", "x"))
    d.show()
    app.processEvents()
    out += missing(d, "box")
    d.close()
    for boxes in (1, 2):
        d = D.ExportDialog(w, w.doc, QSettings("PackITAudit", "x"), True, {"unique": 3}, boxes=boxes)
        d.show()
        app.processEvents()
        out += missing(d, "export")
        d.close()
    from packit.ui.basesplit import BaseSplitDialog
    for mount in ("grid", "gridfinity"):
        w.doc.plate["mount"] = mount
        d = BaseSplitDialog(w, w.doc)
        d.show()
        app.processEvents()
        out += missing(d, "pieces/" + mount)
        d.close()
        d = D.BoxDialog(w, w.doc, QSettings("PackITAudit", "x"))
        d.show()
        app.processEvents()
        out += missing(d, "box/" + mount)
        d.close()
    w.doc.plate["mount"] = "grid"
    from packit.ui.trace_dialog import TraceDialog
    d = TraceDialog(w, w.doc)
    d.show()
    app.processEvents()
    out += missing(d, "trace")
    d.close()
    from packit.ui.photo_dialog import PhotoTraceDialog
    d = PhotoTraceDialog(w, w.doc, QSettings("PackITAudit", "x"))
    d.show()
    app.processEvents()
    out += missing(d, "photo/empty")
    if tmp:
        import photosynth
        sc, _ = photosynth.scene()
        path = str(tmp / "tools.jpg")
        photosynth.photo(sc).save(path, quality=85)
        d.load_path(path)
        app.processEvents()
        out += missing(d, "photo/loaded")
        # the traced tray holder it makes, in the inspector
        if d.entries:
            e = d.entries[0]
            w.doc.d["custom"].append(e)
            h = M.new_holder(9001, e["key"], 5, 5, lib_entry=e)
            w.doc.holders("floor").append(h)
            w.sel = 9001
            w.inspector.refresh()
            app.processEvents()
            out += missing(w.inspector, "inspector/phototray")
        d.paper.setCurrentIndex(d.paper.findData("custom"))
        app.processEvents()
        out += missing(d, "photo/custom")
    d.close()
    w.command("gfdesign")
    app.processEvents()
    out += missing(w.inspector, "gfdesigner")
    w.inspector.designer["p"].update(divX=2, tab=True, scoop=True)
    w.inspector.refresh()
    app.processEvents()
    out += missing(w.inspector, "gfdesigner/more")
    w.inspector.close_designer()
    out += shaped_states(app, w)
    out += bins_states(app, w)
    w.dirty = False
    w.close()
    return _uniq(out)


def shaped_states(app, w):
    """Shaped tool pockets: the tool library in the holder list, a shaped holder, its editor and the tool makers."""
    from packit import shaped
    from packit.bins import model as BM, toolshape as TS
    from packit.bins.ui import tool_library as TL
    out = []
    sh = TS.shape_from_template("screwdriver", {})
    TL.save(sh)
    w.library.rebuild()
    app.processEvents()
    out += missing(w.library, "library/tools")
    w.set_surface("floor")
    keep = list(w.doc.holders())
    del w.doc.holders()[:]
    w.auto_place(shaped.lib_entry(sh))
    h = w.doc.holders()[-1]
    w.sel = h["id"]
    w.inspector.refresh()
    app.processEvents()
    out += missing(w.inspector, "inspector/shaped")
    from packit.bins.ui.tray_editor import TrayEditor
    tdoc, b = shaped.pseudo(h["p"])
    ed = TrayEditor(w, tdoc, b, holder=lambda bb: (20.0, 5.0))
    ed.canvas.sel = 0
    ed._side()
    ed.show()
    app.processEvents()
    out += missing(ed, "shaped/editor")
    ed.close()
    from packit.bins.ui.tool_maker import PhotoToolDialog, ScanToolDialog, TemplateToolDialog
    for cls in (ScanToolDialog, PhotoToolDialog, TemplateToolDialog):
        d = cls(w, BM.Doc())
        d.show()
        app.processEvents()
        out += missing(d, "toolmaker/" + cls.__name__)
        d.close()
    w.doc.holders()[:] = keep
    w.sel = None
    TL.delete(sh["id"])
    w.library.rebuild()
    return out


def bins_states(app, w):
    """A drawer of bins inside the project: its menus, toolbar, panels and dialogs."""
    from PySide6.QtCore import QSettings
    from packit.ui import dialogs as D
    out = []
    ask = D.NewContainerDialog.ask
    D.NewContainerDialog.ask = classmethod(lambda cls, *a, **k: ("Drawer", "bins"))
    try:
        w.command("addbox")
    finally:
        D.NewContainerDialog.ask = ask
    bw = w.boxes[w.cur]["win"]
    app.processEvents()
    out += missing(w, "bins/drawer")
    from packit.bins import model as BM
    for kind in ("fixed", "removable", "tool"):
        b = BM.new_bin(bw.doc.next_id(), 0, 0, 84, 84, kind=kind)
        bw.doc.level()["bins"].append(b)
        bw.sel = b["id"]
        bw.refresh(panels_now=True)
        app.processEvents()
        out += missing(w, "bins/" + kind)
        bw.doc.level()["bins"].remove(b)
    bw.sel = None
    from packit.bins.ui.dialogs import BinsExportDialog
    for boxes in (1, 2):
        d = BinsExportDialog(bw, bw.doc, QSettings("PackITAudit", "x"), True, {"unique": 3}, boxes=boxes)
        d.show()
        app.processEvents()
        out += missing(d, "bins/export")
        d.close()
    w.switch_container(0)
    return out
