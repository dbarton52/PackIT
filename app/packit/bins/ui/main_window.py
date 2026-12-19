"""The main window. It owns the document, undo history and file handling, and is
the 'host' the plate, library and inspector call into."""

import copy
import os
import traceback

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, QSize
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMenu,
                               QMessageBox, QProgressDialog, QSizePolicy, QStackedWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from .. import exporter as X
from .. import geometry as G
from .. import meshio
from .. import model as M
from .. import subdiv as SD
from .. import toolshape as TS
from .. import tooltray as TT
from . import tool_library as TL
from .bin_editor import BinEditor
from .dialogs import SHORTCUTS, BinsExportDialog, InfoDialog, about_text
from .inspector import Inspector
from .levelbar import LevelBar
from .library import LibraryPanel
from .plate import PlateView
from .theme import C, app_icon, icon
from .view3d import View3D
from .widgets import LenEdit, Seg

FILE_FILTER = "Bin layouts (*.binlayout);;All files (*)"


class BinsWindow(QMainWindow):
    """A drawer of bins. In PackIT it sits inside the main window as one container of a project (host): the
    host owns the file, saving, opening and exporting the whole project, and this owns the drawer itself."""

    def __init__(self, path=None, host=None, doc=None):
        super().__init__()
        self.host = host
        self._dirty = False
        if host is not None:
            self.setWindowFlags(Qt.Widget)
        from ...ui import tips
        from . import tiptext  # noqa: F401  (tiptext fills the tip table)
        tips.install()
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.doc = M.Doc()
        self.path = None
        self.sel = None
        self.undo_stack, self.redo_stack = [], []
        self.cache = G.PartCache()
        self._outlines, self._infos = {}, {}
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1100, 680)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_body()
        self._build_status()

        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(0)
        self._later.timeout.connect(self._refresh_panels)

        if host is not None:
            self.doc = doc or M.Doc()
            self._apply_saved_customs()
            self._after_load(dirty=False)
            self.say("Drag a bin from the left onto the drawer. Red means it won't fit there.")
            return
        g = self.settings.value("window/geometry")
        if g is not None:
            self.restoreGeometry(g)
        else:
            self.resize(1440, 900)
        self._start(path)

    @property
    def dirty(self):
        return self._dirty

    @dirty.setter
    def dirty(self, v):
        self._dirty = bool(v)
        if v and getattr(self, "host", None) is not None:
            self.host.child_changed(self)

    # ================================================================== setup
    def _act(self, name, text, slot, keys=None, ic=None, tip=None):
        a = QAction(text, self)
        if keys:
            a.setShortcuts([QKeySequence(k) for k in (keys if isinstance(keys, (list, tuple)) else [keys])])
        if ic:
            a.setIcon(icon(ic))
        if tip:
            a.setToolTip(tip)
        a.triggered.connect(slot)
        self.addAction(a)
        self.acts[name] = a
        return a

    def _build_actions(self):
        self.acts = {}
        c = self.command
        A = self._act
        A("new", "&New layout", lambda: c("new"), QKeySequence.New, "new", "New layout (Ctrl+N)")
        A("open", "&Open…", lambda: c("open"), QKeySequence.Open, "open", "Open (Ctrl+O)")
        A("save", "&Save", lambda: c("save"), QKeySequence.Save, "save", "Save (Ctrl+S)")
        A("saveas", "Save &as…", lambda: c("saveas"), "Ctrl+Shift+S")
        A("export", "&Export…", lambda: c("export"), "Ctrl+E", "export", "Export for printing (Ctrl+E)")
        A("exportsel", "Export selected bin…", lambda: c("exportsel"))
        A("exit", "E&xit", lambda: c("exit"), "Alt+F4")
        A("undo", "&Undo", lambda: c("undo"), QKeySequence.Undo, "undo", "Undo (Ctrl+Z)")
        A("redo", "&Redo", lambda: c("redo"), ["Ctrl+Y", "Ctrl+Shift+Z"], "redo", "Redo (Ctrl+Y)")
        A("dup", "&Duplicate bin", lambda: c("dup"), "Ctrl+D")
        A("rotate", "R&otate bin 90°", lambda: c("rotate"), "R")
        A("delete", "De&lete bin", lambda: c("delete"), [QKeySequence.Delete, "Backspace"])
        A("savepreset", "Save bin as a custom size", lambda: c("savepreset"))
        A("editbin", "Edit &walls and dividers…", lambda: c("editbin"), "E")
        A("designbin", "Design a &custom bin…", lambda: c("designbin"))
        A("plan", "&Plan view", lambda: c("plan"), "1")
        A("3d", "&3D preview", lambda: c("3d"), "2")
        A("zoomin", "Zoom &in", lambda: c("zoomin"), ["Ctrl++", "Ctrl+="])
        A("zoomout", "Zoom &out", lambda: c("zoomout"), "Ctrl+-")
        A("zoomfit", "&Fit drawer to window", lambda: c("zoomfit"), "Ctrl+0")
        A("fillall", "&Fill every leftover space", lambda: c("fillall"), None, "fillall",
          "Fill every leftover space with fill-in bins and filler blocks")
        A("addlevel", "&Add a level on top", lambda: c("addlevel"))
        A("dellevel", "&Remove this level…", lambda: c("dellevel"))
        A("prevlevel", "Level below", lambda: c("prevlevel"), "PgDown")
        A("nextlevel", "Level above", lambda: c("nextlevel"), "PgUp")
        A("drawer", "&Drawer and print settings", lambda: c("drawer"))
        A("reset", "&Reset to defaults…", lambda: c("reset"), None, "reset", "Reset to defaults")
        A("keys", "&Keyboard shortcuts", lambda: c("keys"), "F1")
        A("about", "&About %s" % APP_NAME, lambda: c("about"))
        A("toolscan", "Add a tool from a 3D &scan…", lambda: self.open_tool_maker("scan"))
        A("orientscan", "&Orient a scan for Fusion 360…", lambda: self.orient_scan())
        A("toolphoto", "Add tools from &photos…", lambda: self.open_tool_maker("photo"))
        A("tooltemplate", "Add tools from &measurements…", lambda: self.open_tool_maker("template"))
        A("toolimport", "&Import a tool file…", lambda: self.import_tool())
        A("markers", "Print the &marker sheet…", lambda: self.print_markers())
        A("toolguide", "&Custom tool bin guide…", lambda: self.show_custom_bin_guide())
        A("toolsdir", "Open the tools &folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(TL.library_dir())))
        self.acts["export"].setIconText("Export…")
        self.acts["fillall"].setIconText("Fill leftovers")
        self.acts["reset"].setIconText("Reset")

    def _build_menus(self):
        mb = self.menuBar()
        a = self.acts
        f = mb.addMenu("&File")
        for k in ("new", "open"):
            f.addAction(a[k])
        self.recent_menu = f.addMenu("Open &recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        f.addSeparator()
        f.addAction(a["save"])
        f.addAction(a["saveas"])
        f.addSeparator()
        f.addAction(a["export"])
        f.addAction(a["exportsel"])
        f.addSeparator()
        f.addAction(a["exit"])
        e = mb.addMenu("&Edit")
        for k in ("undo", "redo", None, "editbin", "dup", "rotate", "delete", None, "designbin", "savepreset"):
            e.addSeparator() if k is None else e.addAction(a[k])
        v = mb.addMenu("&View")
        for k in ("plan", "3d", None, "zoomin", "zoomout", "zoomfit"):
            v.addSeparator() if k is None else v.addAction(a[k])
        v.addSeparator()
        sw = v.addAction("Basic 3D rendering (for older graphics drivers)")
        sw.setCheckable(True)
        sw.setChecked(self.settings.value("app/softwareGL", "false") == "true")
        sw.toggled.connect(self._software_gl)
        lo = mb.addMenu("&Layout")
        for k in ("fillall", None, "addlevel", "dellevel", "nextlevel", "prevlevel", None, "drawer", None, "reset"):
            lo.addSeparator() if k is None else lo.addAction(a[k])
        t = mb.addMenu("&Tools")
        for k in ("toolguide", None, "toolscan", "toolphoto", "tooltemplate", None, "orientscan", None, "toolimport",
                  "markers", None, "toolsdir"):
            t.addSeparator() if k is None else t.addAction(a[k])
        h = mb.addMenu("&Help")
        h.addAction(a["keys"])
        h.addAction(a["about"])

    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        tb.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.addToolBar(tb)
        for k in ("new", "open", "save"):
            tb.addAction(self.acts[k])
        tb.addSeparator()
        tb.addAction(self.acts["undo"])
        tb.addAction(self.acts["redo"])
        tb.addSeparator()
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(6)
        lab = QLabel("Drawer inside")
        lab.setObjectName("Hint")
        h.addWidget(lab)
        self.dfields = {}
        for k, t in (("w", "W"), ("d", "D"), ("h", "H")):
            le = LenEdit(self.doc, 0, unit=t)
            le.setFixedWidth(84)
            le.e.setToolTip({"w": "Drawer inside width, left to right", "d": "Drawer inside depth, front to back",
                             "h": "Drawer inside height"}[k] + ". Type 11 3/4, 11.75in or 298mm.")
            le.committed.connect(lambda v, k=k: self.set_drawer(k, v))
            h.addWidget(le)
            self.dfields[k] = le
        tb.addWidget(box)
        tb.addSeparator()
        self.units = Seg([("mm", "mm"), ("in", "inches")], "mm")
        self.units.setToolTip("Units for every length. Type either anywhere: 3/4, 0.75in or 19mm.")
        self.units.setFixedWidth(132)
        self.units.changed.connect(self.set_units)
        tb.addWidget(self.units)
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(sp)
        for k in ("fillall", "reset"):
            tb.addAction(self.acts[k])
            tb.widgetForAction(self.acts[k]).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addSeparator()
        tb.addAction(self.acts["export"])
        eb = tb.widgetForAction(self.acts["export"])
        eb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        eb.setObjectName("Primary")
        self.acts["export"].setIcon(icon("export", "#ffffff"))
        self.toolbar = tb

    def _build_body(self):
        root = QWidget()
        root.setObjectName("Root")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.library = LibraryPanel(self)
        lay.addWidget(self.library)

        stage = QWidget()
        sv = QVBoxLayout(stage)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("StageBar")
        bar.setAttribute(Qt.WA_StyledBackground)
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(10, 5, 10, 5)
        bh.setSpacing(10)
        self.viewseg = Seg([("plan", "Plan"), ("3d", "3D")], "plan")
        self.viewseg.changed.connect(lambda v: self.command(v))
        bh.addWidget(self.viewseg)
        self.plateinfo = QLabel()
        self.plateinfo.setObjectName("Hint")
        bh.addWidget(self.plateinfo)
        bh.addStretch(1)
        sl = QLabel("Snap")
        sl.setObjectName("Hint")
        bh.addWidget(sl)
        self.snap = QComboBox()
        self.snap.setToolTip("Bins snap to other bins' edges and the drawer walls, and to this grid")
        self.snap.currentIndexChanged.connect(lambda _i: self.say("Snapping: %s." % self.snap.currentText()))
        bh.addWidget(self.snap)
        sv.addWidget(bar)
        self.levelbar = LevelBar(self)
        self.levelbar.levelChosen.connect(self.set_level)
        self.levelbar.addLevel.connect(lambda: self.command("addlevel"))
        sv.addWidget(self.levelbar)
        self.views = QStackedWidget()
        self.plate = PlateView(self)
        self.view3d = View3D(self, self.cache)
        self.views.addWidget(self.plate)
        self.views.addWidget(self.view3d)
        sv.addWidget(self.views, 1)
        # zoom buttons float over the plate's corner
        zoom = QWidget(self.plate)
        zh = QHBoxLayout(zoom)
        zh.setContentsMargins(0, 0, 0, 0)
        zh.setSpacing(0)
        for k, t, tip in (("zoomin", "+", "Zoom in (Ctrl++)"), ("zoomout", "−", "Zoom out (Ctrl+−)"),
                          ("zoomfit", "Fit", "Fit the drawer to the window (Ctrl+0)")):
            b = QToolButton()
            b.setText(t)
            b.setToolTip(tip)
            b.setFixedSize(34 if t == "Fit" else 28, 26)
            b.setStyleSheet("QToolButton{background:#ffffff;border:1px solid %s;border-radius:0}"
                            "QToolButton:hover{background:%s}" % (C["line2"], C["shell"]))
            b.clicked.connect(lambda _=False, k=k: self.command(k))
            zh.addWidget(b)
        self.zoombox = zoom
        self.plate.installEventFilter(self)
        lay.addWidget(stage, 1)

        self.inspector = Inspector(self)
        lay.addWidget(self.inspector)
        self.setCentralWidget(root)

        lib = self.library
        lib.dragStarted.connect(self._lib_drag)
        lib.dragMoved.connect(self.plate.external_move)
        lib.dragDropped.connect(self._lib_drop)
        lib.dragRotate.connect(self.plate.rotate_external)
        lib.dragCancelled.connect(self.plate.external_cancel)
        lib.customAdded.connect(self._custom_added)
        lib.customRemoved.connect(self._custom_removed)
        self.plate.status.connect(self.say)
        self.plate.cursorMoved.connect(self._cursor)
        self.plate.fillerWanted.connect(self._filler_wanted)
        self.view3d.status.connect(self.say)

    def _build_status(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.msg = QLabel()
        self.s_cursor = QLabel()
        self.s_count = QLabel()
        self.s_cover = QLabel()
        self.s_unit = QLabel()
        sb.addWidget(self.msg, 1)
        for w in (self.s_cursor, self.s_count, self.s_cover, self.s_unit):
            sb.addPermanentWidget(w)
        self._msg_timer = QTimer(self)
        self._msg_timer.setSingleShot(True)
        self._msg_timer.timeout.connect(lambda: self.say(self._idle_msg()))

    def eventFilter(self, obj, ev):
        if obj is self.plate and ev.type() == ev.Type.Resize:
            self.zoombox.adjustSize()
            self.zoombox.move(self.plate.width() - self.zoombox.width() - 14,
                              self.plate.height() - self.zoombox.height() - 14)
        return False

    # ================================================================== start, files
    def _start(self, path):
        last = self.settings.value("file/last", "")
        if path and self._load(path, quiet=False):
            return
        if not path and last and os.path.exists(last) and self._load(last, quiet=True):
            return
        if self.settings.value("app/started", "false") != "true":
            self.doc = M.sample_doc()
            self.settings.setValue("app/started", "true")
        else:
            self.doc = M.Doc()
        self._apply_saved_customs()
        self.path = None
        self._after_load(dirty=False)
        self.say("Drag a bin from the left onto the drawer. Red means it won't fit there.")

    def _apply_saved_customs(self):
        saved = self.settings.value("bins/custom", "")
        if saved:
            try:
                import json
                cs = json.loads(saved)
                if isinstance(cs, list):
                    have = {(c.get("name"), c.get("w"), c.get("d")) for c in self.doc.d["custom"]}
                    for c in cs:
                        if (c.get("name"), c.get("w"), c.get("d")) not in have:
                            self.doc.d["custom"].append(c)
            except Exception:
                pass

    def _save_customs(self):
        import json
        self.settings.setValue("bins/custom", json.dumps(self.doc.d["custom"]))

    def _load(self, path, quiet=False):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = M.Doc.from_json(fh.read())
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "Can't open that file", "%s\n\n%s" % (os.path.basename(path), e))
            return False
        self.doc = doc
        self.path = path
        self.undo_stack, self.redo_stack = [], []
        self._apply_saved_customs()
        self._after_load(dirty=False)
        self._add_recent(path)
        self.say("Opened %s." % os.path.basename(path))
        missing = [b for b in doc.all_bins() if b["kind"] in ("tool", "imported")
                   and b["model"].get("path") and not os.path.exists(b["model"]["path"])]
        if missing:
            self.say("%d model file%s can't be found. Select the bin and load the file again." %
                     (len(missing), "" if len(missing) == 1 else "s"), True)
        return True

    def _after_load(self, dirty):
        self.sel = None
        self.dirty = dirty
        for le in self.dfields.values():
            le.doc = self.doc
        self.units.set(self.doc.d["units"])
        self._fill_snap()
        self.plate.fit()
        self.view3d._framed = None
        self.library.rebuild()
        self.refresh(panels_now=True)

    def _save(self, path):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(self.doc.to_json())
            os.replace(tmp, path)
        except Exception as e:
            QMessageBox.warning(self, "Couldn't save", "%s\n\n%s" % (path, e))
            return False
        self.path = path
        self.dirty = False
        self._add_recent(path)
        self.refresh()
        self.say("Saved %s." % os.path.basename(path))
        return True

    def _save_as(self):
        start = self.path or os.path.join(self._docs_dir(), (self.doc.d.get("name") or "drawer") + ".binlayout")
        path, _ = QFileDialog.getSaveFileName(self, "Save layout", start, FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".binlayout"):
            path += ".binlayout"
        self.doc.d["name"] = os.path.splitext(os.path.basename(path))[0]
        return self._save(path)

    def _docs_dir(self):
        d = os.path.join(os.path.expanduser("~"), "Documents")
        return d if os.path.isdir(d) else os.path.expanduser("~")

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("file/recent", []) or []) if p != path]
        if isinstance(rec, str):
            rec = [rec]
        rec.insert(0, path)
        self.settings.setValue("file/recent", rec[:8])
        self.settings.setValue("file/last", path)

    def _fill_recent(self):
        m = self.recent_menu
        m.clear()
        rec = self.settings.value("file/recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        rec = [p for p in rec if os.path.exists(p)]
        if not rec:
            a = m.addAction("No recent layouts")
            a.setEnabled(False)
            return
        for i, p in enumerate(rec):
            a = m.addAction("&%d  %s" % (i + 1, os.path.basename(p)))
            a.setToolTip(p)
            a.triggered.connect(lambda _=False, p=p: self._open_path(p))
        m.addSeparator()
        m.addAction("Clear the list", lambda: self.settings.setValue("file/recent", []))

    def _open_path(self, path):
        if self.host is not None:
            return self.host._open_path(path)
        if self.maybe_save():
            self._load(path)

    def maybe_save(self):
        if self.host is not None:
            return self.host.maybe_save()
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save the changes to “%s” first?" % self.doc.d.get("name"),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self._save(self.path) if self.path else self._save_as()
        return r == QMessageBox.Discard

    def closeEvent(self, e):
        if self.host is not None:
            self.view3d.pool.clear()
            e.accept()
            return
        if not self.maybe_save():
            e.ignore()
            return
        self.settings.setValue("window/geometry", self.saveGeometry())
        if self.path:
            self.settings.setValue("file/last", self.path)
        else:
            self.settings.setValue("file/last", "")
        self.view3d.pool.clear()
        self.view3d.pool.waitForDone(3000)
        e.accept()

    # ================================================================== host API
    def say(self, text, bad=False):
        self.msg.setText(text)
        self.msg.setObjectName("Bad" if bad else "")
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        if text != self._idle_msg():
            self._msg_timer.start(9000 if bad else 6000)

    def _idle_msg(self):
        return "Drag a bin from the left onto the drawer. Red means it won't fit there."

    def snap_step(self):
        v = self.snap.currentData()
        return float(v) if v else 0.0

    def _fill_snap(self):
        self.snap.blockSignals(True)
        self.snap.clear()
        if self.doc.d["units"] == "in":
            opts = [(M.IN / 16, "1/16 in"), (M.IN / 8, "1/8 in"), (M.IN / 4, "1/4 in")]
        else:
            opts = [(1.0, "1 mm"), (5.0, "5 mm"), (10.0, "10 mm")]
        for v, t in opts:
            self.snap.addItem("%s + edges" % t, v)
        self.snap.addItem("Edges only", 0.0)
        self.snap.setCurrentIndex(1)
        self.snap.blockSignals(False)

    def select(self, bid):
        if bid == self.sel:
            return
        self.sel = bid
        self.plate.update()
        self.view3d.schedule()
        self._update_actions()
        self._later.start()

    def _push_undo(self):
        self.undo_stack.append((self.doc.snapshot(), self.sel))
        if len(self.undo_stack) > 150:
            self.undo_stack.pop(0)
        self.redo_stack = []

    def mutate(self, fn):
        before = (self.doc.snapshot(), self.sel)
        try:
            fn()
        except Exception as e:
            self.doc.d = before[0]
            self.say("That didn't work: %s" % e, True)
            traceback.print_exc()
            self.refresh()
            return False
        self.undo_stack.append(before)
        if len(self.undo_stack) > 150:
            self.undo_stack.pop(0)
        self.redo_stack = []
        self.dirty = True
        self.refresh()
        return True

    def mutate_checked(self, bid, fn, msg=None):
        before = self.doc.snapshot()
        try:
            fn()
        except Exception as e:
            self.doc.d = before
            self.say("That didn't work: %s" % e, True)
            self.refresh()
            return False
        b = self.doc.find(bid)
        bad = self.doc.problems(b, bid) if b is not None else []
        if bad:
            self.doc.d = before
            self.say("%s: it would hit %s." % (msg or "Not changed", ", ".join(bad[:3])), True)
            self.refresh()
            return False
        self.undo_stack.append((before, self.sel))
        self.redo_stack = []
        self.dirty = True
        self.refresh()
        return True

    def refresh(self, panels_now=False):
        """Redraw after any change."""
        self.plate.update()
        self.levelbar.refresh()
        self.view3d.schedule()
        self._update_actions()
        self._update_status()
        d = self.doc.d
        for k, le in self.dfields.items():
            le.e.setText(M.to_units(d, d["drawer"][k]))
            le._start = le.e.text()
        self.plateinfo.setText("%s × %s × %s %s drawer" % (M.to_units(d, d["drawer"]["w"]), M.to_units(d, d["drawer"]["d"]),
                                                          M.to_units(d, d["drawer"]["h"]), M.unit_label(d)))
        self.setWindowTitle("%s[*] — %s" % (d.get("name") or "Untitled drawer", APP_NAME))
        self.setWindowModified(self.dirty)
        if panels_now:
            self._refresh_panels()
        else:
            self._later.start()

    def _refresh_panels(self):
        self.inspector.refresh()
        self.library.rebuild()

    def _update_actions(self):
        has = self.doc.find(self.sel) is not None if self.sel is not None else False
        for k in ("dup", "rotate", "delete", "savepreset", "exportsel", "editbin"):
            self.acts[k].setEnabled(has)
        self.acts["undo"].setEnabled(bool(self.undo_stack))
        self.acts["redo"].setEnabled(bool(self.redo_stack))
        self.acts["dellevel"].setEnabled(self.doc.cur > 0)
        self.acts["prevlevel"].setEnabled(self.doc.cur > 0)
        self.acts["nextlevel"].setEnabled(self.doc.cur < len(self.doc.d["levels"]) - 1)

    def _update_status(self):
        doc, d = self.doc, self.doc.d
        n, nl = doc.counts()
        self.s_count.setText("%d bin%s · %d level%s" % (n, "" if n == 1 else "s", nl, "" if nl == 1 else "s"))
        p = doc.plate_rect()
        area = sum(b["w"] * b["d"] for b in doc.level()["bins"])
        self.s_cover.setText("%s: %d%% of the floor used" % (doc.level()["name"], round(100 * area / max(1.0, p["w"] * p["d"]))))
        self.s_unit.setText("millimetres" if d["units"] == "mm" else "inches")
        bad = doc.misfits()
        if bad:
            self.s_cover.setText(self.s_cover.text() + " · %d don't fit" % len(bad))

    def _cursor(self, xy):
        if xy is None:
            self.s_cursor.setText("")
        else:
            d = self.doc.d
            self.s_cursor.setText("X %s  Y %s %s" % (M.to_units(d, xy[0]), M.to_units(d, xy[1]), M.unit_label(d)))

    # -------------------------------------------------- adding bins
    def _lib_drag(self, spec):
        if self.views.currentIndex() != 0:
            self.command("plan")
        self.plate.begin_external(spec)

    def _lib_drop(self, gpos):
        self.plate.external_drop(gpos)
        self.plate.setFocus()

    def add_bin(self, r, kind, extra=None):
        extra = dict(extra or {})
        doc = self.doc
        bid = doc.next_id()
        tool_shape = extra.pop("_toolshape", None)
        b = M.new_bin(bid, r["x"], r["y"], r["w"], r["d"], kind=kind)
        src = extra.pop("_size", None)
        for k, v in extra.items():
            if k in b and v is not None:
                b[k] = copy.deepcopy(v)
        if src and SD.is_custom(b) and abs(r["w"] - src[0]) > 0.01 and abs(r["w"] - src[1]) < 0.01:
            # the preset was turned 90° while dragging: turn its walls too
            b["w"], b["d"] = src
            SD.rotate(b)
            b["w"], b["d"] = src[1], src[0]
            b["subX"], b["subY"] = b["subY"], b["subX"]
            b["divAxis"] = "y" if b.get("divAxis", "x") == "x" else "x"
            rot = {"front": "right", "right": "back", "back": "left", "left": "front"}
            b["scoops"] = [rot[s] for s in b.get("scoops", [])]
        if kind == "gf":
            b["handle"] = "none"
        if kind == "filler":
            b.update(scoops=[], labelStyle="none", handle="none", stacking=False)
        if kind in ("fill", "fixed", "removable") and min(b["w"], b["d"]) < 40:
            b["handle"] = "none"
        if kind in ("tool", "imported"):
            b.update(scoops=[], handle="none", stacking=False, labelStyle="none")
        if doc.level()["mode"] == "stack":
            below = next((x for x in doc.level(doc.cur - 1)["bins"] if abs(x["x"] - b["x"]) < 1
                          and abs(x["y"] - b["y"]) < 1), None)
            if below is not None:
                for k in ("subX", "subY", "divAxis", "stacking", "handle"):
                    b.setdefault(k, below.get(k))
        if b.get("tray") and kind in ("gf", "fixed"):
            b.update(handle="none", scoops=[], labelStyle="none", subX=1, subY=1, walls=None)

        def put():
            doc.level()["bins"].append(b)
            if tool_shape:
                TT.add_tool(doc, b, tool_shape)
                TT.place_free(doc, b, b["tools"][-1])
        self.mutate(put)
        self.sel = bid
        self.refresh()
        if b.get("tray") and not tool_shape:
            QTimer.singleShot(50, lambda: self.open_tray_editor(bid))
        what = {"fill": "Fill-in bin", "filler": "Filler block"}.get(kind, "Tool tray" if b.get("tray") else "Bin")
        self.say("%s added: %s %s." % (what, M.dims(doc.d, b["w"], b["d"]), M.unit_label(doc.d)))
        if kind in ("tool", "imported"):
            QTimer.singleShot(50, lambda: self.load_model_for(bid))

    def _filler_wanted(self, fr, gpos):
        d = self.doc.d
        r = QMessageBox.question(
            self, "Too small for a bin",
            "That gap is %s %s, too narrow for a bin.\n\nAdd a solid filler block there instead, "
            "so the bins around it can't slide?" % (M.dims(d, fr["w"], fr["d"]), M.unit_label(d)),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self.add_bin(fr, "filler")

    def _custom_added(self, c):
        self.mutate(lambda: self.doc.d["custom"].append(c))
        self._save_customs()
        self.library.rebuild()
        self.say("Added %s to Custom sizes." % c["name"])

    def _custom_removed(self, i):
        cs = self.doc.d["custom"]
        if 0 <= i < len(cs):
            name = cs[i].get("name")
            self.mutate(lambda: cs.pop(i))
            self._save_customs()
            self.library.rebuild()
            self.say("Removed %s from Custom sizes. Ctrl+Z brings it back." % name)

    # -------------------------------------------------- bin editor
    @staticmethod
    def _bin_settings(b):
        return {k: copy.deepcopy(b[k]) for k in M.BIN_DEFAULTS if k in b and k not in ("model", "x", "y", "id", "tools", "tray")}

    def open_bin_editor(self, bid):
        doc = self.doc
        b = doc.find(bid)
        if b is None:
            return
        if TT.is_tray(b):
            return self.open_tray_editor(bid)
        if b["kind"] in ("tool", "imported", "filler"):
            return self.say("This kind of bin has no walls inside to edit.", True)
        self.select(bid)
        dlg = BinEditor(self, doc, b, "edit")
        if not dlg.exec() or getattr(dlg, "result_bin", None) is None:
            return
        nb = dlg.result_bin

        def apply():
            bb = doc.find(bid)
            for k, v in nb.items():
                if k not in ("id", "x", "y", "model"):
                    bb[k] = copy.deepcopy(v)
        if self.mutate_checked(bid, apply, "Bin not changed"):
            self.say("Updated %s. Ctrl+Z undoes it." % doc.name_of(doc.find(bid)))

    def design_custom_bin(self):
        doc = self.doc
        b = M.new_bin(0, 0, 0, 120, 80, label="")
        dlg = BinEditor(self, doc, b, "new")
        if not dlg.exec() or getattr(dlg, "result_bin", None) is None:
            return
        nb = dlg.result_bin
        c = {"name": nb.get("label") or "Custom %s" % M.dims(doc.d, nb["w"], nb["d"]),
             "w": nb["w"], "d": nb["d"], "h": nb.get("h"), "kind": nb["kind"] if nb["kind"] in ("fixed", "removable") else "fixed",
             "bin": self._bin_settings(nb)}
        self._custom_added(c)
        self.say("Added %s to Custom sizes. Drag it onto the drawer to use it." % c["name"])

    # -------------------------------------------------- tool library and trays
    def open_tool_maker(self, kind, then_bin=None):
        from .tool_maker import PhotoToolDialog, ScanToolDialog, TemplateToolDialog
        dlg = {"scan": ScanToolDialog, "photo": PhotoToolDialog, "template": TemplateToolDialog}[kind](self, self.doc)
        if dlg.exec() and dlg.saved:
            self.library.rebuild()
            names = ", ".join(s["name"] for s in dlg.saved[:4]) + ("…" if len(dlg.saved) > 4 else "")
            self.say("Saved to My tools: %s. Drag a tool onto the drawer to make a tray for it." % names)
            return dlg.saved
        return []

    def orient_scan(self):
        from .orient_dialog import open_scan
        open_scan(self)

    def show_custom_bin_guide(self):
        from .walkthrough import CustomBinGuide
        CustomBinGuide(self).exec()

    def print_markers(self):
        from .tool_maker import print_marker_sheet
        paper = "a4" if self.settings.value("tools/paper", "letter") == "a4" else "letter"
        items = ["US Letter", "A4"]
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getItem(self, "Print marker sheet", "Paper size", items,
                                        0 if paper == "letter" else 1, False)
        if not ok:
            return
        paper = "letter" if name == "US Letter" else "a4"
        self.settings.setValue("tools/paper", paper)
        path = print_marker_sheet(self, paper)
        if path:
            self.say("Saved the marker sheet. Print it at 100%% (Actual size) and check the line measures 100 mm.")
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def import_tool(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import a tool", self._docs_dir(), "Saved tools (*.bintool)")
        if not path:
            return
        try:
            s = TL.import_file(path)
        except Exception as e:
            QMessageBox.warning(self, "Can't import that tool", str(e))
            return
        self.library.rebuild()
        self.say("Added %s to My tools." % s.get("name"))

    def export_tool(self, shape, fmt):
        name = shape.get("name") or "tool"
        if fmt == "svg":
            path, _ = QFileDialog.getSaveFileName(self, "Export the tool's outline", name + ".svg", "SVG (*.svg)")
            if path:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(TS.svg([(shape["outline"], "#000000")], title=name))
        else:
            path, _ = QFileDialog.getSaveFileName(self, "Export the tool", name + ".bintool", "Saved tools (*.bintool)")
            if path:
                TL.export_file(shape, path)
        if path:
            self.say("Exported %s." % os.path.basename(path))

    def rename_tool(self, shape):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Rename tool", "Name", text=shape.get("name") or "")
        if ok and name.strip():
            s = {k: v for k, v in shape.items() if not k.startswith("_")}
            s["name"] = name.strip()
            TL.save(s)
            # layouts keep their own copy; rename it there too
            if s["id"] in (self.doc.d.get("tools") or {}):
                self.mutate(lambda: self.doc.d["tools"][s["id"]].update(name=s["name"]))
            self.library.rebuild()

    def edit_tool_cutout(self, shape):
        """Edit a saved tool's cutout; pockets for it in this layout change too."""
        from .cutout_editor import CutoutEditor
        used = any(t.get("ref") == shape["id"] for bb in self.doc.all_bins() for t in bb.get("tools") or [])
        dlg = CutoutEditor(self, self.doc, {k: v for k, v in shape.items() if not k.startswith("_")},
                           note="Changes here are saved to the tool in My tools%s. Other layouts keep the cutout "
                                "they have until you add the tool again." % (
                                    " and change its pockets in this layout" if used else ""))
        if not dlg.exec() or dlg.result is None:
            return
        new = dlg.result
        TL.save(new)
        if used:
            self.mutate(lambda: TT.replace_shape(self.doc, new))
        self.library.rebuild()
        self.say("Saved the cutout for %s.%s" % (new.get("name") or "the tool", " Ctrl+Z undoes it here." if used else ""))

    def delete_tool(self, shape):
        r = QMessageBox.question(self, "Delete tool", "Delete %s from My tools?\n\nTrays already using it keep their "
                                 "pockets." % (shape.get("name") or "this tool"))
        if r == QMessageBox.Yes:
            TL.delete(shape["id"])
            self.library.rebuild()

    def tray_spec_for(self, shape, gf=True):
        """A library drag spec: a tray sized to hold one tool."""
        b = M.new_bin(0, 0, 0, 84.0 - M.GFGAP, 42.0 - M.GFGAP, kind="gf" if gf else "fixed", handle="none")
        tmp = M.Doc(copy.deepcopy(self.doc.d))
        tmp.d["tools"] = {}
        TT.add_tool(tmp, b, shape)
        try:
            TT.size_to_tools(tmp, b)
        except Exception:
            traceback.print_exc()
        return {"w": b["w"], "d": b["d"], "kind": b["kind"],
                "extra": {"tray": dict(TT.TRAY_DEFAULTS), "label": (shape.get("name") or "")[:24], "_toolshape": shape}}

    def add_tool_to_bin(self, bid, shape):
        b = self.doc.find(bid)
        if b is None:
            return

        def apply():
            bb = self.doc.find(bid)
            if not TT.is_tray(bb):
                bb.update(handle="none", scoops=[], labelStyle="none", subX=1, subY=1, walls=None, dividers=None)
            TT.add_tool(self.doc, bb, shape)
            TT.place_free(self.doc, bb, bb["tools"][-1])
        if self.mutate_checked(bid, apply, "Not added"):
            bad = TT.problems(self.doc, self.doc.find(bid))
            self.say("Added %s to %s.%s" % (shape.get("name"), self.doc.name_of(self.doc.find(bid)),
                                            " Double-click the bin to arrange its tools." if bad else ""), bool(bad))

    def open_tray_editor(self, bid):
        from .tray_editor import TrayEditor
        doc = self.doc
        b = doc.find(bid)
        if b is None:
            return
        self.select(bid)
        dlg = TrayEditor(self, doc, b)
        dlg.exec()
        self.library.rebuild()
        if dlg.result is None:
            return
        nb, shapes = dlg.result

        def apply():
            bb = doc.find(bid)
            for k in ("tools", "tray", "w", "d"):
                bb[k] = copy.deepcopy(nb[k])
            if bb["tools"]:
                bb.update(handle="none", scoops=[], labelStyle="none", subX=1, subY=1, walls=None, dividers=None)
            others = [x for x in doc.all_bins() if x is not bb]
            for s in shapes.values():
                TT.replace_shape(doc, s, bins=others)
            TT.prune_shapes(doc)
        if self.mutate_checked(bid, apply, "Tray not changed"):
            self.say("Updated the tool tray. Ctrl+Z undoes it.")

    def tray_outlines(self, b):
        """[(pocket rings, grab rings)] for drawing a tray on the plan, cached."""
        key = repr((b["id"], b["w"], b["d"], b.get("tools"), TT.settings(b),
                    [(TS.shape_hash(TT.shape(self.doc, t["ref"]) or {}), (TT.shape(self.doc, t["ref"]) or {}).get("defaults"))
                     for t in b.get("tools") or []]))
        hit = self._outlines.get(key)
        if hit is None:
            hit = []
            for t in b.get("tools") or []:
                try:
                    p, g = TT.footprint(self.doc, b, t)
                except Exception:
                    traceback.print_exc()
                    continue
                if p is None:
                    continue
                ring = lambda cs: [[(float(x), float(y)) for x, y in r] for r in cs.to_polygons()] if cs is not None else []
                hit.append((ring(p), ring(g)))
            br = TT.bay_rect(self.doc, b)
            if br:
                hit.append(([], [[(br[0], br[1]), (br[2], br[1]), (br[2], br[3]), (br[0], br[3])]]))
            if len(self._outlines) > 64:
                self._outlines.clear()
            self._outlines[key] = hit
        return hit

    def export_tray_svg(self, bid):
        b = self.doc.find(bid)
        if b is None or not b.get("tools"):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export pocket outlines", (b.get("label") or "tool tray") + ".svg",
                                              "SVG (*.svg)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(TT.svg(self.doc, b))
            self.say("Exported %s." % os.path.basename(path))

    # -------------------------------------------------- 3D models
    def _model_key(self, m):
        p = m.get("path") or ""
        try:
            mt = os.path.getmtime(p)
        except OSError:
            mt = 0
        return (p, mt, m.get("rx", 0), m.get("ry", 0), m.get("rz", 0))

    def model_info(self, b):
        m = b.get("model") or {}
        if not m.get("path"):
            return None
        k = self._model_key(m)
        if k not in self._infos:
            try:
                self._infos[k] = G.tool_info(b)
            except Exception:
                self._infos[k] = None
        return self._infos[k]

    def tool_outline(self, b):
        m = b.get("model") or {}
        if not m.get("path"):
            return None
        k = self._model_key(m) + (round(float(m.get("clearance", 0.6)), 3),)
        if k not in self._outlines:
            res = None
            try:
                om = G.oriented_model(m)
                if om is not None:
                    cs, _ = G.silhouette(*om)
                    clr = float(m.get("clearance", 0.6))
                    if clr > 0:
                        cs = cs.offset(clr, G.m3d.JoinType.Round)
                    cs = cs.simplify(0.05)
                    res = [[(float(x), float(y)) for x, y in ring] for ring in cs.to_polygons()]
            except Exception:
                traceback.print_exc()
                res = None
            if len(self._outlines) > 64:
                self._outlines.clear()
            self._outlines[k] = res
        return self._outlines[k]

    def load_model_for(self, bid):
        b = self.doc.find(bid)
        if b is None:
            return
        tool = b["kind"] == "tool"
        start = self.settings.value("file/modeldir", self._docs_dir())
        path, _ = QFileDialog.getOpenFileName(self, "Load a 3D scan of the tool" if tool else "Load a 3D model",
                                              start, meshio.READ_FILTER)
        if not path:
            return
        self.settings.setValue("file/modeldir", os.path.dirname(path))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mesh = meshio.load_mesh_cached(path)
        except Exception as e:
            mesh, err = None, str(e)
        else:
            err = None
        finally:
            QApplication.restoreOverrideCursor()
        if mesh is None or len(mesh[1]) == 0:
            QMessageBox.warning(self, "Can't read that model",
                                "%s\n\n%s" % (os.path.basename(path), err or "No triangles were found in it."))
            return
        v = mesh[0]
        ext = v.max(axis=0) - v.min(axis=0)
        if max(ext) < 2:
            self.say("That model is under 2 mm across. If it was saved in metres or inches, scale it to millimetres first.",
                     True)

        def apply():
            bb = self.doc.find(bid)
            bb["model"]["path"] = path
            if not bb.get("label"):
                bb["label"] = os.path.splitext(os.path.basename(path))[0][:24]
        self.mutate(apply)
        if tool:
            self.fit_bin_to_model(bid, quiet=True)
        else:
            self._fit_imported(bid)
        self.say("Loaded %s." % os.path.basename(path))

    def rotate_model(self, bid, ax):
        b = self.doc.find(bid)
        if b is None:
            return
        key = "r" + ax

        def apply():
            bb = self.doc.find(bid)
            bb["model"][key] = (float(bb["model"].get(key, 0)) + 90.0) % 360.0
        self.mutate(apply)
        if b["kind"] == "imported":
            self._fit_imported(bid)

    def set_model(self, bid, **kw):
        def apply():
            self.doc.find(bid)["model"].update(kw)
        self.mutate(apply)
        b = self.doc.find(bid)
        if b is not None and b["kind"] == "imported" and "rz" in kw:
            self._fit_imported(bid)

    def _fit_imported(self, bid):
        b = self.doc.find(bid)
        info = self.model_info(b)
        if not info:
            return
        w, d, h = info

        def apply():
            bb = self.doc.find(bid)
            bb.update(w=max(1.0, w), d=max(1.0, d), h=h)
        if not self.mutate_checked(bid, apply, "The model's footprint doesn't fit there"):
            self.say("The model is %s × %s %s and doesn't fit where it was dropped. Move it to a bigger space." %
                     (M.to_units(self.doc.d, w), M.to_units(self.doc.d, d), M.unit_label(self.doc.d)), True)

    def fit_bin_to_model(self, bid, quiet=False):
        b = self.doc.find(bid)
        info = self.model_info(b) if b else None
        if not info:
            if not quiet:
                self.say("Load a scan first.", True)
            return
        m = b["model"]
        pad = 2 * (float(m.get("margin", 8)) + float(m.get("clearance", 0.6)))
        w, d = round(info[0] + pad + 0.49), round(info[1] + pad + 0.49)
        cx, cy = b["x"] + b["w"] / 2, b["y"] + b["d"] / 2

        def apply():
            bb = self.doc.find(bid)
            bb.update(w=float(w), d=float(d), x=cx - w / 2, y=cy - d / 2)
            bb["model"].update(ox=0.0, oy=0.0)
            r = dict(bb)
            r["x"], r["y"] = self.doc.snap_pos(r, bid, 3.0, 0)
            bb.update(x=r["x"], y=r["y"])
        if self.mutate_checked(bid, apply, "Not resized"):
            self.say("Bin sized to the tool: %s %s, with a %s margin." %
                     (M.dims(self.doc.d, w, d), M.unit_label(self.doc.d), M.with_unit(self.doc.d, m.get("margin", 8))))
        else:
            self.say("The tool needs a %s %s bin, which doesn't fit here. Make room or move the bin, then try again." %
                     (M.dims(self.doc.d, w, d), M.unit_label(self.doc.d)), True)

    # -------------------------------------------------- drawer, levels, units
    def set_drawer(self, key, v):
        if v in (None, "bad"):
            if v == "bad":
                self.say("That isn't a number I can read. Try 300, 11 3/4 or 11.75in.", True)
            self.refresh()
            return
        if v < 20:
            self.say("The drawer must be at least %s in every direction." % M.with_unit(self.doc.d, 20), True)
            self.refresh()
            return
        self.mutate(lambda: self.doc.d["drawer"].update({key: float(v)}))
        self.plate.fit()
        bad = self.doc.misfits()
        if bad:
            self.say("%d bin%s no longer fit and %s outlined in red. Move or resize %s." %
                     (len(bad), "" if len(bad) == 1 else "s", "is" if len(bad) == 1 else "are",
                      "it" if len(bad) == 1 else "them"), True)

    def set_units(self, u):
        if u == self.doc.d["units"]:
            return
        self.doc.d["units"] = u
        self.units.set(u)
        self.dirty = True
        self._fill_snap()
        self.refresh(panels_now=True)
        self.say("Showing %s. You can still type either: 3/4, 0.75in or 19mm." %
                 ("inches" if u == "in" else "millimetres"))

    def set_level(self, i):
        i = max(0, min(i, len(self.doc.d["levels"]) - 1))
        self.doc.d["cur"] = i
        self.sel = None
        self.refresh(panels_now=True)

    def set_level_mode(self, v):
        doc = self.doc

        def apply():
            lv = doc.level()
            lv["mode"] = v
            if v == "tray" and not lv.get("plate"):
                lv["plate"] = doc.plate_rect()
        self.mutate(apply)
        bad = [b for (i, b) in doc.misfits() if i == doc.cur]
        if bad:
            self.say("%d bin%s on this level don't sit on a same-size bin below." % (len(bad), "" if len(bad) == 1 else "s"),
                     True)

    def set_tray(self, key, v):
        doc = self.doc

        def apply():
            lv = doc.level()
            p = dict(lv.get("plate") or doc.plate_rect())
            p[key] = float(v)
            dr = doc.d["drawer"]
            p["w"] = max(20.0, min(p["w"], dr["w"]))
            p["d"] = max(20.0, min(p["d"], dr["d"]))
            p["x"] = max(0.0, min(p["x"], dr["w"] - p["w"]))
            p["y"] = max(0.0, min(p["y"], dr["d"] - p["d"]))
            lv["plate"] = p
        self.mutate(apply)

    # ================================================================== commands
    def command(self, name):
        doc = self.doc
        b = doc.find(self.sel) if self.sel is not None else None
        if self.host is not None and name in ("new", "open", "save", "saveas", "export", "exit", "about"):
            return self.host.command(name)
        if name == "new":
            if self.maybe_save():
                self.doc = M.Doc()
                self._apply_saved_customs()
                self.path = None
                self.undo_stack, self.redo_stack = [], []
                self._after_load(dirty=False)
                self.say("New layout. Set the drawer size in the toolbar, then drag bins in.")
        elif name == "open":
            if self.maybe_save():
                start = os.path.dirname(self.path) if self.path else self._docs_dir()
                path, _ = QFileDialog.getOpenFileName(self, "Open layout", start, FILE_FILTER)
                if path:
                    self._load(path)
        elif name == "save":
            self._save(self.path) if self.path else self._save_as()
        elif name == "saveas":
            self._save_as()
        elif name in ("export", "exportsel"):
            self._export(selected=(name == "exportsel"))
        elif name == "exit":
            self.close()
        elif name == "undo":
            if self.undo_stack:
                self.redo_stack.append((self.doc.snapshot(), self.sel))
                d, s = self.undo_stack.pop()
                self.doc.d, self.sel = d, s
                self.dirty = True
                self._fill_snap_keep()
                self.refresh(panels_now=True)
                self.say("Undone.")
        elif name == "redo":
            if self.redo_stack:
                self.undo_stack.append((self.doc.snapshot(), self.sel))
                d, s = self.redo_stack.pop()
                self.doc.d, self.sel = d, s
                self.dirty = True
                self._fill_snap_keep()
                self.refresh(panels_now=True)
                self.say("Redone.")
        elif name == "editbin":
            if b is None:
                return self.say("Select a bin first.", True)
            self.open_bin_editor(b["id"])
        elif name == "designbin":
            self.design_custom_bin()
        elif name == "dup":
            if b is None:
                return self.say("Select a bin first.", True)
            self._duplicate(b)
        elif name == "rotate":
            if b is None:
                return self.say("Select a bin first.", True)
            self._rotate(b)
        elif name == "delete":
            if b is None:
                return self.say("Select a bin first.", True)
            name_ = doc.name_of(b)
            bid = b["id"]
            self.mutate(lambda: doc.level()["bins"].remove(doc.find(bid)))
            self.sel = None
            self.refresh()
            self.say("Deleted %s. Ctrl+Z brings it back." % name_)
        elif name == "savepreset":
            if b is None:
                return self.say("Select a bin first.", True)
            kind = b["kind"] if b["kind"] in ("fixed", "removable", "gf") else "fixed"
            c = {"name": b.get("label") or "Custom %s" % M.dims(doc.d, b["w"], b["d"]),
                 "w": b["w"], "d": b["d"], "h": b.get("h"), "kind": kind}
            if SD.is_custom(b):
                c["bin"] = self._bin_settings(b)
            self._custom_added(c)
        elif name == "applysame":
            if b is None:
                return
            keys = [k for k in M.BIN_DEFAULTS if k not in ("label", "labels", "model", "kind", "tools", "tray")]
            same = [x for x in doc.level()["bins"] if x is not b and abs(x["w"] - b["w"]) < .01
                    and abs(x["d"] - b["d"]) < .01 and x["kind"] == b["kind"]]
            if not same:
                return self.say("No other %s %s bins on this level." % (M.dims(doc.d, b["w"], b["d"]), M.unit_label(doc.d)))
            src = {k: copy.deepcopy(b[k]) for k in keys}
            self.mutate(lambda: [x.update(copy.deepcopy(src)) for x in same])
            self.say("Copied these settings to %d other bin%s." % (len(same), "" if len(same) == 1 else "s"))
        elif name in ("plan", "3d"):
            self.views.setCurrentIndex(0 if name == "plan" else 1)
            self.viewseg.set(name)
            self.zoombox.setVisible(name == "plan")
            if name == "plan":
                self.plate.setFocus()
        elif name == "zoomin":
            self.plate.set_zoom(self.plate.zoom * 1.25)
        elif name == "zoomout":
            self.plate.set_zoom(self.plate.zoom / 1.25)
        elif name == "zoomfit":
            self.plate.fit()
        elif name == "fillall":
            res = {}
            self.mutate(lambda: res.update(r=doc.fill_all()))
            a, f = res.get("r", (0, 0))
            if a + f == 0:
                self.undo_stack.pop() if self.undo_stack else None
                self.say("No leftover space big enough to fill.")
            else:
                self.say("Filled the leftovers: %d fill-in bin%s and %d filler block%s. Ctrl+Z undoes it." %
                         (a, "" if a == 1 else "s", f, "" if f == 1 else "s"))
        elif name == "addlevel":
            self.mutate(doc.add_level)
            self.sel = None
            self.refresh(panels_now=True)
            self.say("Added %s: a tray resting on the bins below. Change it to stacked bins on the right." %
                     doc.level()["name"])
        elif name == "dellevel":
            if doc.cur == 0:
                return
            lv = doc.level()
            if lv["bins"]:
                r = QMessageBox.question(self, "Remove level", "Remove %s and its %d bin%s?" %
                                         (lv["name"], len(lv["bins"]), "" if len(lv["bins"]) == 1 else "s"),
                                         QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
                if r != QMessageBox.Yes:
                    return

            def apply():
                doc.d["levels"].pop(doc.cur)
                for i, l in enumerate(doc.d["levels"]):
                    if l["name"].startswith("Level "):
                        l["name"] = "Level %d" % (i + 1)
                doc.d["cur"] = max(0, doc.cur - 1)
            self.mutate(apply)
            self.sel = None
            self.refresh(panels_now=True)
        elif name == "prevlevel":
            self.set_level(doc.cur - 1)
        elif name == "nextlevel":
            self.set_level(doc.cur + 1)
        elif name == "drawer":
            self.select(None)
            self._later.start()
        elif name == "reset":
            box = QMessageBox(self)
            box.setWindowTitle("Reset to defaults")
            box.setIcon(QMessageBox.Warning)
            box.setText("Reset everything to defaults?")
            box.setInformativeText("This clears every bin from the drawer and puts the drawer size and bin settings back "
                                   "to the defaults. Your custom bin sizes and saved files are kept. Ctrl+Z undoes it.")
            keep = box.addButton("Keep my layout", QMessageBox.RejectRole)
            go = box.addButton("Reset", QMessageBox.DestructiveRole)
            box.setDefaultButton(keep)
            box.exec()
            if box.clickedButton() is go:
                custom = copy.deepcopy(doc.d["custom"])

                def apply():
                    fresh = M.default_doc()
                    fresh["custom"] = custom
                    fresh["name"] = doc.d.get("name") or fresh["name"]
                    doc.d.clear()
                    doc.d.update(fresh)
                self.mutate(apply)
                self.sel = None
                self._fill_snap_keep()
                self.plate.fit()
                self.refresh(panels_now=True)
                self.say("Reset to defaults. Ctrl+Z undoes it.")
        elif name == "keys":
            InfoDialog(self, "Keyboard shortcuts", rows=SHORTCUTS).exec()
        elif name == "about":
            InfoDialog(self, "About %s" % APP_NAME, text=about_text()).exec()

    def _software_gl(self, on):
        self.settings.setValue("app/softwareGL", "true" if on else "false")
        QMessageBox.information(self, APP_NAME, "This takes effect the next time PackIT starts.")

    def _fill_snap_keep(self):
        u = self.doc.d["units"]
        self.units.set(u)
        if (self.snap.itemData(0) or 0) != (M.IN / 16 if u == "in" else 1.0):
            self._fill_snap()

    def _duplicate(self, b):
        doc = self.doc
        nb = copy.deepcopy(b)
        nb["id"] = doc.next_id()
        cands = []
        c = doc.gap(b["kind"], b["kind"])
        for dx, dy in ((b["w"] + c, 0), (0, b["d"] + c), (-(b["w"] + c), 0), (0, -(b["d"] + c))):
            cands.append((b["x"] + dx, b["y"] + dy))
        p = doc.plate_rect()
        step = 5.0
        y = p["y"] + doc.d["clearance"]
        while y < p["y"] + p["d"]:
            x = p["x"] + doc.d["clearance"]
            while x < p["x"] + p["w"]:
                cands.append((x, y))
                x += step
            y += step
        for x, y in cands:
            r = dict(nb, x=x, y=y)
            if b["kind"] == "gf":
                r["x"], r["y"] = doc.snap_pos(r, None, 0, 0)
            if not doc.problems(r):
                nb.update(x=r["x"], y=r["y"])
                self.mutate(lambda: doc.level()["bins"].append(nb))
                self.sel = nb["id"]
                self.refresh()
                self.say("Duplicated %s." % doc.name_of(b))
                return
        self.say("There's no free space big enough for a copy on this level.", True)

    def _rotate(self, b):
        doc = self.doc
        bid = b["id"]
        if b["kind"] == "gf":
            pass
        cx, cy = b["x"] + b["w"] / 2, b["y"] + b["d"] / 2

        def apply():
            bb = doc.find(bid)
            custom_walls = bb["kind"] != "removable" and bb.get("walls") is not None
            old_c = [r["centre"] for r in SD.regions(doc, bb)] if custom_walls else []
            D0 = bb["d"]
            SD.rotate(bb)
            w, d = bb["d"], bb["w"]
            bb.update(w=w, d=d, x=cx - w / 2, y=cy - d / 2, subX=bb["subY"], subY=bb["subX"],
                      divAxis="y" if bb.get("divAxis") == "x" else "x")
            if bb["kind"] == "gf":
                bb["x"], bb["y"] = doc.snap_pos(bb, bid, 0, 0)
            else:
                bb["x"], bb["y"] = doc.snap_pos(bb, bid, 2.5, 0)
            if bb["kind"] in ("tool", "imported") and bb.get("model"):
                bb["model"]["rz"] = (float(bb["model"].get("rz", 0)) + 90) % 360
                ox, oy = bb["model"].get("ox", 0), bb["model"].get("oy", 0)
                bb["model"].update(ox=-oy, oy=ox)
            rot = {"front": "right", "right": "back", "back": "left", "left": "front"}
            bb["scoops"] = [rot[s] for s in bb.get("scoops", [])]
            for t in bb.get("tools") or []:          # tray tools turn with the bin
                t["x"], t["y"] = D0 - t["y"], t["x"]
                t["rot"] = (float(t.get("rot") or 0) + 90) % 360
            if bb.get("tray") and bb["tray"].get("channel") in ("x", "y"):
                tr = bb["tray"]
                tr["channel"] = "y" if tr["channel"] == "x" else "x"
                if tr.get("channelPos") is not None:
                    tr["channelPos"] = D0 - tr["channelPos"] if tr["channel"] == "y" else tr["channelPos"]
            if old_c and bb.get("labels"):
                # compartments are numbered front to back, so carry each label to where its compartment went
                new_c = [r["centre"] for r in SD.regions(doc, bb)]
                labels, out = bb["labels"], [""] * len(new_c)
                for i, (x, y) in enumerate(old_c):
                    if i < len(labels) and new_c:
                        tx, ty = D0 - y, x
                        j = min(range(len(new_c)), key=lambda k: (new_c[k][0] - tx) ** 2 + (new_c[k][1] - ty) ** 2)
                        out[j] = labels[i]
                bb["labels"] = out
        if self.mutate_checked(bid, apply, "Not rotated"):
            self.say("Rotated 90°.")

    # -------------------------------------------------- export
    def _export(self, selected=False):
        doc = self.doc
        has = self.sel is not None and doc.find(self.sel) is not None
        if selected and not has:
            return self.say("Select a bin first.", True)
        if selected:
            self.settings.setValue("bins/export/scope", "selected")
        try:
            uniq = len(X.plan(doc, "unique", {}))
        except Exception:
            uniq = 0
        boxes = len(self.host.boxes) if self.host is not None else 1
        dlg = BinsExportDialog(self, doc, self.settings, has, {"unique": uniq}, boxes=boxes)
        if not dlg.exec():
            return
        opts = dlg.result()
        if opts.get("all") and self.host is not None:
            return self.host.export_all(opts)
        prog = QProgressDialog("Building parts…", "Cancel", 0, 100, self)
        prog.setWindowTitle("Exporting")
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(200)

        def cb(i, n, text):
            prog.setMaximum(n)
            prog.setValue(i)
            prog.setLabelText(text)
            QApplication.processEvents()
            return not prog.wasCanceled()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            files, warns = X.export(doc, self.cache, opts["scope"], opts["formats"], opts["include"], opts["folder"],
                                    sel=self.sel, csv_list=opts["csv"], progress=cb)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            prog.close()
            traceback.print_exc()
            QMessageBox.warning(self, "Export failed", str(e))
            return
        QApplication.restoreOverrideCursor()
        prog.close()
        if not files:
            self.say("Export cancelled.")
            return
        box = QMessageBox(self)
        box.setWindowTitle("Export finished")
        box.setIcon(QMessageBox.Information if not warns else QMessageBox.Warning)
        box.setText("Wrote %d file%s to %s" % (len(files), "" if len(files) == 1 else "s", opts["folder"]))
        if warns:
            box.setInformativeText("Check these:\n• " + "\n• ".join(warns[:12]))
        openb = box.addButton("Open folder", QMessageBox.AcceptRole)
        box.addButton("Close", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is openb:
            QDesktopServices.openUrl(QUrl.fromLocalFile(opts["folder"]))
        self.say("Exported %d file%s." % (len(files), "" if len(files) == 1 else "s"))
