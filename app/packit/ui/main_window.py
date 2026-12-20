"""The main window. It owns the document, undo history and file handling, and is
the 'host' the plan view, library and inspector call into."""

import copy
import json
import os
import time
import traceback

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow,
                               QMenu, QMenuBar, QMessageBox, QProgressDialog, QTabBar, QSizePolicy, QStackedWidget,
                               QToolBar, QToolButton, QVBoxLayout,
                               QWidget)

from .. import APP_NAME
from .. import exporter as X
from .. import model as M
from .. import solids as S
from .dialogs import SHORTCUTS, BoxDialog, ExportDialog, InfoDialog, NewContainerDialog, about_text, all_profiles
from .inspector import Inspector
from .library import LibraryPanel
from .plate import PlanView
from .theme import C, app_icon, icon
from .trace_dialog import TraceDialog
from .view3d import View3D
from .widgets import LenEdit, Seg

EXT = ".packit"
FILE_FILTER = "PackIT projects (*.packit);;BinMaker layouts (*.binlayout);;All files (*)"
IDLE = "Drag a holder from the left into the box. Red means it won't fit there."


class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        from . import tips, tiptext  # noqa: F401  (tiptext fills the tip table)
        from ..bins.ui import tiptext as _bins_tiptext  # noqa: F401  (tool makers and the tray editor open from here too)
        tips.install()
        self.settings = QSettings(APP_NAME, APP_NAME)
        self.doc = M.Doc()
        self.path = None
        self.sel = None
        self.foot = False
        self.dirty = False
        self.undo_stack, self.redo_stack = [], []
        self.boxes = [{"kind": "insert", "doc": self.doc, "undo": self.undo_stack, "redo": self.redo_stack,
                       "sel": None}]
        self.cur = 0
        self.cache = S.PartCache()
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1120, 700)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_body()
        self._build_status()

        self._later = QTimer(self)
        self._later.setSingleShot(True)
        self._later.setInterval(0)
        self._later.timeout.connect(self._refresh_panels)

        g = self.settings.value("window/geometry")
        if g is not None:
            self.restoreGeometry(g)
        else:
            self.resize(1480, 920)
        self._start(path)

    # ================================================================== setup
    def _act(self, name, text, keys=None, ic=None, tip=None):
        a = QAction(text, self)
        if keys:
            a.setShortcuts([QKeySequence(k) for k in (keys if isinstance(keys, (list, tuple)) else [keys])])
        if ic:
            a.setIcon(icon(ic))
        if tip:
            a.setToolTip(tip)
        a.triggered.connect(lambda _=False, n=name: self.command(n))
        self.addAction(a)
        self.acts[name] = a
        return a

    def _build_actions(self):
        self.acts = {}
        A = self._act
        A("new", "&New layout", QKeySequence.New, "new", "New layout (Ctrl+N)")
        A("open", "&Open…", QKeySequence.Open, "open", "Open (Ctrl+O)")
        A("save", "&Save", QKeySequence.Save, "save", "Save (Ctrl+S)")
        A("saveas", "Save &as…", "Ctrl+Shift+S")
        A("export", "&Export…", "Ctrl+E", "export", "Export for printing (Ctrl+E)")
        A("exportsel", "Export selected holder…")
        A("sample", "Open the &sample layout")
        A("exit", "E&xit", "Alt+F4")
        A("undo", "&Undo", QKeySequence.Undo, "undo", "Undo (Ctrl+Z)")
        A("redo", "&Redo", ["Ctrl+Y", "Ctrl+Shift+Z"], "redo", "Redo (Ctrl+Y)")
        A("dup", "&Duplicate holder", "Ctrl+D", "dup")
        A("rotate", "R&otate holder 90°", "R", "rotate")
        A("delete", "De&lete", [QKeySequence.Delete, "Backspace"], "del")
        A("savepreset", "Save holder to &my holders")
        A("trace", "&Trace a tool outline…", "Ctrl+T", "trace", "Make a holder shaped like your tool (Ctrl+T)")
        A("tracephoto", "Trace tools from a &photo…", "Ctrl+Shift+P", "photo",
          "Lay several tools on a sheet of paper, take one photo, and get a tray shaped to them all (Ctrl+Shift+P)")
        A("orientscan", "&Orient a scan for Fusion 360…", None, None,
          "Turn a 3D scan the right way round by clicking its faces, and save it for Fusion 360")
        A("plan", "&Plan view", "1", "plan")
        A("3d", "&3D preview", "2", "cube")
        A("surface", "Next &layer (floor, trays, lid)", "L")
        A("layerup", "Layer a&bove", "PgUp")
        A("layerdown", "Layer &below", "PgDown")
        A("addtray", "&Add a lift-out tray", "Ctrl+Shift+T")
        A("deltray", "&Remove this tray…")
        A("zoomin", "Zoom &in", ["Ctrl++", "Ctrl+="])
        A("zoomout", "Zoom &out", "Ctrl+-")
        A("zoomfit", "&Fit box to window", "Ctrl+0")
        A("box", "&Box settings…", None, "box", "Box size, base plate, pegs and printer")
        A("pieces", "Base &pieces…", None, None,
          "See how the base is cut into pieces that fit your printer, and move the cuts")
        A("foot", "Edit &footprint", "F", "foot", "Reshape the box floor for boxes that aren't rectangles (F)")
        A("reset", "&Clear this organiser…")
        A("arrange", "Arrange &holders tightly", "Ctrl+Shift+A", None,
          "Pack the holders on this layer from the back-left corner, biggest first (Ctrl+Shift+A)")
        A("keepstl", "Reserve space for an STL…", None, None,
          "Mark the footprint of something you already have, from its STL, so holders keep off it")
        A("addbox", "Add a &container…", "Ctrl+Shift+N", None,
          "Lay out another drawer, tub or case in this same project (Ctrl+Shift+N)")
        A("dupbox", "D&uplicate this container")
        A("renamebox", "Re&name this container…")
        A("delbox", "Remo&ve this container…")
        A("nextbox", "Next container", "Ctrl+Tab")
        A("keys", "&Keyboard shortcuts", "F1")
        A("about", "&About %s" % APP_NAME)
        self.acts["foot"].setCheckable(True)
        self.acts["export"].setIconText("Export…")
        self.acts["trace"].setIconText("Trace a tool…")
        self.acts["tracephoto"].setIconText("From a photo…")
        self.acts["box"].setIconText("Box settings")
        self.acts["foot"].setIconText("Footprint")

    def _build_menus(self):
        # the menu bar and toolbar swap with a drawer of bins' own while one is shown (see _show_page)
        mb = self.mainbar = QMenuBar()
        self.menus = QStackedWidget()
        self.menus.addWidget(mb)
        self.setMenuWidget(self.menus)
        a = self.acts
        f = mb.addMenu("&File")
        for k in ("new", "open"):
            f.addAction(a[k])
        self.recent_menu = f.addMenu("Open &recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        f.addAction(a["sample"])
        f.addSeparator()
        f.addAction(a["save"])
        f.addAction(a["saveas"])
        f.addSeparator()
        f.addAction(a["export"])
        f.addAction(a["exportsel"])
        f.addSeparator()
        f.addAction(a["exit"])
        e = mb.addMenu("&Edit")
        for k in ("undo", "redo", None, "dup", "rotate", "delete", None, "trace", "tracephoto", "orientscan", "savepreset"):
            e.addSeparator() if k is None else e.addAction(a[k])
        v = mb.addMenu("&View")
        for k in ("plan", "3d", "surface", "layerup", "layerdown", None, "zoomin", "zoomout", "zoomfit"):
            v.addSeparator() if k is None else v.addAction(a[k])
        v.addSeparator()
        sw = v.addAction("Basic 3D rendering (for older graphics drivers)")
        sw.setCheckable(True)
        sw.setChecked(self.settings.value("app/softwareGL", "false") == "true")
        sw.toggled.connect(self._software_gl)
        bx = mb.addMenu("&Box")
        for k in ("box", "foot", "pieces", None, "addtray", "deltray", None, "arrange", "keepstl", None,
                  "addbox", "dupbox", "renamebox", "delbox", None, "reset"):
            bx.addSeparator() if k is None else bx.addAction(a[k])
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
        self.profile = QComboBox()
        self.profile.setMinimumWidth(210)
        self.profile.setToolTip("Start from a common box, or one you saved")
        self.profile.activated.connect(self._pick_profile)
        h.addWidget(self.profile)
        lab = QLabel("Inside")
        lab.setObjectName("Hint")
        h.addWidget(lab)
        self.dfields = {}
        for k, t, tip in (("W", "W", "Inside width, left to right"), ("D", "D", "Inside depth, back to front"),
                          ("H", "H", "Inside height, floor to rim")):
            le = LenEdit(self.doc, 0, unit=t)
            le.setFixedWidth(84)
            le.e.setToolTip(tip + ". Type 11 3/4, 11.75in or 298mm.")
            le.committed.connect(lambda v, k=k: self.set_box(k, v))
            h.addWidget(le)
            self.dfields[k] = le
        tb.addWidget(box)
        for k in ("box", "foot"):
            tb.addAction(self.acts[k])
            tb.widgetForAction(self.acts[k]).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addSeparator()
        self.units = Seg([("mm", "mm"), ("in", "inches")], "mm")
        self.units.setToolTip("Units for every length. Type either anywhere: 3/4, 0.75in or 19mm.")
        self.units.setFixedWidth(132)
        self.units.changed.connect(self.set_units)
        tb.addWidget(self.units)
        sp = QWidget()
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(sp)
        tb.addAction(self.acts["trace"])
        tb.widgetForAction(self.acts["trace"]).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addAction(self.acts["tracephoto"])
        tb.widgetForAction(self.acts["tracephoto"]).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.addSeparator()
        tb.addAction(self.acts["export"])
        eb = tb.widgetForAction(self.acts["export"])
        eb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        eb.setObjectName("Primary")
        self.acts["export"].setIcon(icon("export", "#ffffff"))
        self.toolbar = tb

    def _build_body(self):
        central = QWidget()
        central.setObjectName("Root")
        cv = QVBoxLayout(central)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        root = QWidget()
        root.setObjectName("Root")
        self.workspace = root
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.library = LibraryPanel(self)
        lay.addWidget(self.library)

        stage = QWidget()
        sv = QVBoxLayout(stage)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        cbar = QWidget()
        cbar.setObjectName("StageBar")
        cbar.setAttribute(Qt.WA_StyledBackground)
        ch = QHBoxLayout(cbar)
        ch.setContentsMargins(10, 4, 10, 0)
        ch.setSpacing(6)
        self.boxtabs = QTabBar()
        self.boxtabs.setDocumentMode(True)
        self.boxtabs.setExpanding(False)
        self.boxtabs.setDrawBase(False)
        self.boxtabs.setFocusPolicy(Qt.NoFocus)
        self.boxtabs.setToolTip("Each container in this project: a drawer, tub or case of its own. Click to switch, "
                                "double-click to rename, right-click for more.")
        self.boxtabs.currentChanged.connect(self.switch_container)
        self.boxtabs.tabBarDoubleClicked.connect(lambda i: self.rename_container(i))
        self.boxtabs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.boxtabs.customContextMenuRequested.connect(self._box_menu)
        ch.addWidget(self.boxtabs)
        self.addbox_btn = QToolButton()
        self.addbox_btn.setText("+ Container")
        self.addbox_btn.setToolTip("Add another drawer, tub or case to this project. Everything is saved in one "
                                   "file and can be exported together (Ctrl+Shift+N).")
        self.addbox_btn.clicked.connect(lambda: self.command("addbox"))
        ch.addWidget(self.addbox_btn)
        ch.addStretch(1)
        cv.addWidget(cbar)
        self.pages = QStackedWidget()
        self.pages.addWidget(root)
        cv.addWidget(self.pages, 1)
        bar = QWidget()
        bar.setObjectName("StageBar")
        bar.setAttribute(Qt.WA_StyledBackground)
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(10, 5, 10, 5)
        bh.setSpacing(10)
        self.viewseg = Seg([("plan", "Plan"), ("3d", "3D")], "plan")
        self.viewseg.setFixedWidth(120)
        self.viewseg.changed.connect(lambda v: self.command(v))
        bh.addWidget(self.viewseg)
        self.surfbox = QWidget()
        self.surfbox_lay = QHBoxLayout(self.surfbox)
        self.surfbox_lay.setContentsMargins(0, 0, 0, 0)
        self.surfbox_lay.setSpacing(6)
        self.surfseg = None
        self._surf_key = None
        self.addtray_btn = QToolButton()
        self.addtray_btn.setText("+ Tray")
        self.addtray_btn.setToolTip("Add a lift-out tray above the floor, standing on legs. In a tub with sloped "
                                    "sides, each tray is made bigger to match the walls at its height.")
        self.addtray_btn.clicked.connect(lambda: self.command("addtray"))
        bh.addWidget(self.surfbox)
        bh.addWidget(self.addtray_btn)
        self._fill_surfaces()
        self.plateinfo = QLabel()
        self.plateinfo.setObjectName("Hint")
        self.plateinfo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bh.addWidget(self.plateinfo, 1)
        self.snap_label = QLabel("Snap")
        self.snap_label.setObjectName("Hint")
        bh.addWidget(self.snap_label)
        self.snap = QComboBox()
        self.snap.setToolTip("Without a peg grid, holders snap to this step")
        bh.addWidget(self.snap)
        sv.addWidget(bar)
        self.views = QStackedWidget()
        self.plate = PlanView(self)
        self.view3d = View3D(self, self.cache)
        self.views.addWidget(self.plate)
        self.views.addWidget(self.view3d)
        sv.addWidget(self.views, 1)
        zoom = QWidget(self.plate)
        zh = QHBoxLayout(zoom)
        zh.setContentsMargins(0, 0, 0, 0)
        zh.setSpacing(0)
        for k, t, tip in (("zoomin", "+", "Zoom in (Ctrl++)"), ("zoomout", "−", "Zoom out (Ctrl+−)"),
                          ("zoomfit", "Fit", "Fit the box to the window (Ctrl+0)")):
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
        self.setCentralWidget(central)

        lib = self.library
        lib.dragStarted.connect(self._lib_drag)
        lib.dragMoved.connect(self.plate.external_move)
        lib.dragDropped.connect(self._lib_drop)
        lib.dragRotate.connect(self.plate.rotate_external)
        lib.dragCancelled.connect(self.plate.external_cancel)
        lib.placeWanted.connect(self.auto_place)
        lib.customAdded.connect(self._custom_added)
        lib.customRemoved.connect(self._custom_removed)
        lib.traceWanted.connect(lambda: self.command("trace"))
        lib.photoWanted.connect(lambda: self.command("tracephoto"))
        lib.toolWanted.connect(self.new_shaped_tool)
        lib.gfDesignWanted.connect(lambda: self.command("gfdesign"))
        self.plate.status.connect(self.say)
        self.plate.cursorMoved.connect(self._cursor)
        self.plate.footChanged.connect(lambda: self._later.start())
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
        self._msg_timer.timeout.connect(lambda: self.say(IDLE))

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
        self.say(IDLE)

    def _apply_saved_customs(self, docs=None):
        """Add My holders, kept in the settings, to the tool box inserts (never to a drawer of bins, which keeps
        its own custom sizes)."""
        from .. import exporter as X
        try:
            cs = json.loads(self.settings.value("library/custom", "") or "[]")
        except Exception:
            cs = []
        if not isinstance(cs, list):
            return
        gone = self._deleted_customs()
        self._drop_deleted_customs(docs)
        for doc in (docs or [self.doc]):
            if X.is_bins(doc):
                continue
            have = {c.get("key") for c in doc.d["custom"]}
            for c in cs:
                if (isinstance(c, dict) and c.get("geo") in M.GEO_NAMES and c.get("key") not in have
                        and c.get("key") not in gone):
                    doc.d["custom"].append(c)

    def _deleted_customs(self):
        """Keys of My holders the user deleted. A layout saved before the delete still lists them, so they're
        left out whenever a layout is opened (and after an undo) instead of coming back."""
        try:
            gone = json.loads(self.settings.value("library/custom_deleted", "") or "[]")
        except Exception:
            gone = []
        return {k for k in gone if isinstance(k, str)} if isinstance(gone, list) else set()

    def _drop_deleted_customs(self, docs=None):
        gone = self._deleted_customs()
        if not gone:
            return
        for doc in (docs or [self.doc]):
            if not X.is_bins(doc):
                doc.d["custom"] = [c for c in doc.d["custom"] if c.get("key") not in gone]

    def _insert_docs(self):
        docs = [b["doc"] for b in getattr(self, "boxes", []) if b.get("kind") == "insert"]
        return docs if any(d is self.doc for d in docs) else docs + [self.doc]

    def _save_customs(self):
        gone = self._deleted_customs()
        self.settings.setValue("library/custom",
                               json.dumps([c for c in self.doc.d["custom"] if c.get("key") not in gone]))

    def _load(self, path, quiet=False):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                docs, cur = M.load_project(fh.read())
            doc = docs[cur]
        except Exception as e:
            if not quiet:
                QMessageBox.warning(self, "Can't open that file", "%s\n\n%s" % (os.path.basename(path), e))
            return False
        self.doc = doc
        self.path = path
        self.undo_stack, self.redo_stack = [], []
        self._apply_saved_customs(docs)
        self._after_load(dirty=False, docs=docs, cur=cur)
        self._add_recent(path)
        self.say("Opened %s." % os.path.basename(path))
        return True

    def _after_load(self, dirty, docs=None, cur=0, switching=False):
        if not switching:
            from .. import exporter as X
            self._drop_bins_windows()
            docs = docs or [self.doc]
            self.boxes = []
            for d in docs:
                if X.is_bins(d):
                    self.boxes.append({"kind": "bins", "win": self._bins_window(d)})
                else:
                    self.boxes.append({"kind": "insert", "doc": d, "undo": [], "redo": [], "sel": None})
            self.cur = cur
            if self.boxes[cur]["kind"] == "insert":
                self.doc = self.boxes[cur]["doc"]
                self.boxes[cur].update(undo=self.undo_stack, redo=self.redo_stack)
            else:
                # the insert workspace stays ready behind the drawer, on the first insert or an empty one
                self.doc = next((b["doc"] for b in self.boxes if b["kind"] == "insert"), None) or M.Doc()
        bed = self.printer_bed()
        if bed is None and not switching and self.boxes:
            # no printer saved yet: if the containers disagree, the smallest bed is the safe one for all of them
            beds = [(self._entry_doc(b).d["bed"] if b["kind"] == "bins" else self._entry_doc(b).plate["bed"])
                    for b in self.boxes]
            u = [M.usable_bed(b) for b in beds]
            k = min(range(len(beds)), key=lambda i: u[i]["x"] * u[i]["y"])
            bed = dict(beds[k])
        changed = self.set_printer_bed(bed, quiet=True) if (bed and not switching) else 0
        self.sel = None
        self.foot = False
        self.acts["foot"].setChecked(False)
        self.dirty = dirty or bool(changed)
        if changed:
            self.say("Using your %s × %s printer bed for every container (set it in Box settings)." % (
                M.to_units(self.doc.d, bed["x"]), M.with_unit(self.doc.d, bed["y"])))
        for le in self.dfields.values():
            le.doc = self.doc
        self.units.set(self.doc.d["units"])
        self._fill_snap()
        self.plate.fit()
        self.view3d._framed = None
        self.library.rebuild()
        self.refresh(panels_now=True)
        if not switching:
            self._show_page()

    def _save(self, path):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(M.project_json(self.docs(), self.cur))
            os.replace(tmp, path)
        except Exception as e:
            QMessageBox.warning(self, "Couldn't save", "%s\n\n%s" % (path, e))
            return False
        self.path = path
        self.dirty = False
        for b in self.boxes:
            if b["kind"] == "bins":
                b["win"]._dirty = False
        self._add_recent(path)
        self.refresh()
        self._update_title()
        self.say("Saved %s." % os.path.basename(path))
        return True

    def _save_as(self):
        start = self.path or os.path.join(self._docs_dir(), (self.doc.d.get("name") or "insert") + EXT)
        path, _ = QFileDialog.getSaveFileName(self, "Save layout", start, FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(EXT):
            path += EXT
        if len(self.boxes) == 1:
            self.doc.d["name"] = os.path.splitext(os.path.basename(path))[0]
            self._fill_boxes()
        return self._save(path)

    def _docs_dir(self):
        d = os.path.join(os.path.expanduser("~"), "Documents")
        return d if os.path.isdir(d) else os.path.expanduser("~")

    def _recent(self):
        rec = self.settings.value("file/recent", []) or []
        return [rec] if isinstance(rec, str) else list(rec)

    def _add_recent(self, path):
        rec = [p for p in self._recent() if p != path]
        rec.insert(0, path)
        self.settings.setValue("file/recent", rec[:8])
        self.settings.setValue("file/last", path)

    def _fill_recent(self):
        m = self.recent_menu
        m.clear()
        rec = [p for p in self._recent() if os.path.exists(p)]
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
        if self.maybe_save():
            self._load(path)

    def maybe_save(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save the changes to “%s” first?" % self._title(),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self._save(self.path) if self.path else self._save_as()
        return r == QMessageBox.Discard

    def closeEvent(self, e):
        if not self.maybe_save():
            e.ignore()
            return
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("file/last", self.path or "")
        self.view3d.pool.clear()
        self.view3d.pool.waitForDone(3000)
        self._drop_bins_windows()
        e.accept()

    # ================================================================== host API
    def say(self, text, bad=False):
        self.msg.setText(text)
        self.msg.setObjectName("Bad" if bad else "")
        self.msg.style().unpolish(self.msg)
        self.msg.style().polish(self.msg)
        if text != IDLE:
            self._msg_timer.start(9000 if bad else 6000)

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
            self.snap.addItem(t, v)
        self.snap.addItem("Off", 0.0)
        self.snap.setCurrentIndex(1)
        self.snap.blockSignals(False)

    def select(self, hid):
        if hid == self.sel:
            return
        self.sel = hid
        self.plate.update()
        self.view3d.schedule()
        self._update_actions()
        self._later.start()

    def mutate(self, fn):
        """Run a change to the document as one undoable step. Returns False (and undoes it) if fn raises."""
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

    def refresh(self, panels_now=False):
        """Redraw after any change."""
        doc, d = self.doc, self.doc.d
        if self.sel is not None and doc.find(self.sel) is None:
            self.sel = None
        self.plate.update()
        self.view3d.schedule()
        self._update_actions()
        self._update_status()
        for k, le in self.dfields.items():
            le.e.setText(M.to_units(d, d["box"][k]))
            le._start = le.e.text()
        self._fill_profiles()
        self._fill_surfaces()
        nx, ny, _, _ = doc.tiles()
        P = d["plate"]
        if P["mount"] == "loose":
            info = "No base plate"
        else:
            info = "%d plate tile%s" % (nx * ny, "" if nx * ny == 1 else "s")
            if doc.grid_on():
                info += " · pegs every %s" % M.with_unit(d, P["grid"])
            if doc.gf_on():
                full, part = doc.gf_counts()
                info += " · Gridfinity, %d cells" % full + (" + %d partial" % part if part else "")
            if P["clips"]:
                info += " · %d clips" % len(doc.clips())
        self.plateinfo.setText(info)
        self.plateinfo.setToolTip(info)
        grid = doc.snap_on()
        self.snap.setVisible(not grid)
        self.snap_label.setVisible(not grid)
        self.setWindowTitle("%s[*] — %s" % (self._title(), APP_NAME))
        self.setWindowModified(self.dirty)
        if panels_now:
            self._refresh_panels()
        else:
            self._later.start()

    # ================================================================== containers
    # A project holds containers of two kinds: tool box inserts (laid out here, self.doc) and drawers of bins
    # (each in its own BinsWindow page). self.doc is always an insert: the current one, or the last one shown.
    CONTAINER_ACTS = ("addbox", "dupbox", "renamebox", "delbox", "nextbox")

    # -- one printer for the whole project, remembered between projects
    def printer_bed(self):
        """The printer bed saved in the app's settings: {"x","y"} in mm, or None before one was ever set."""
        try:
            b = json.loads(self.settings.value("printer/bed", "") or "null")
            return {"x": float(b["x"]), "y": float(b["y"]), "edge": float(b.get("edge") or 0.0)} if b else None
        except (ValueError, TypeError, KeyError):
            return None

    def set_printer_bed(self, bed, quiet=False):
        """Use this bed for every container in the project (tool box inserts and drawers of bins alike), and
        remember it for new containers and projects. Returns how many containers changed."""
        bed = {"x": round(float(bed["x"]), 2), "y": round(float(bed["y"]), 2),
               "edge": round(float(bed.get("edge") or 0.0), 2)}
        self.settings.setValue("printer/bed", json.dumps(bed))
        n = 0
        for b in getattr(self, "boxes", []):
            d = self._entry_doc(b)
            cur = d.d["bed"] if b["kind"] == "bins" else d.plate["bed"]
            if any(abs(float(cur.get(k) or 0.0) - bed[k]) > .01 for k in ("x", "y", "edge")):
                if b["kind"] == "bins":
                    d.d["bed"] = dict(bed)
                else:
                    d.plate["bed"] = dict(bed)
                n += 1
        if n:
            self.dirty = True
            if not quiet:
                self.say("Printer bed set to %s × %s for every container." % (
                    M.to_units(self.doc.d, bed["x"]), M.with_unit(self.doc.d, bed["y"])))
        return n

    def _entry_doc(self, b):
        return b["win"].doc if b["kind"] == "bins" else b["doc"]

    def _is_bins_now(self):
        return bool(self.boxes) and self.boxes[self.cur]["kind"] == "bins"

    def current_doc(self):
        if not self.boxes or self.boxes[self.cur]["kind"] == "insert":
            return self.doc
        return self.boxes[self.cur]["win"].doc

    def docs(self):
        self._stash()
        return [self._entry_doc(b) for b in self.boxes]

    def _title(self):
        name = self.current_doc().d.get("name") or "Untitled"
        if len(self.boxes) > 1:
            proj = os.path.splitext(os.path.basename(self.path))[0] if self.path else "Untitled project"
            return "%s: %s" % (proj, name)
        return name

    def _update_title(self):
        self.setWindowTitle("%s[*] — %s" % (self._title(), APP_NAME))
        self.setWindowModified(self.dirty)

    def _stash(self):
        if self.boxes and self.boxes[self.cur]["kind"] == "insert":
            self.boxes[self.cur].update(doc=self.doc, undo=self.undo_stack, redo=self.redo_stack, sel=self.sel)

    def _bins_window(self, doc):
        from ..bins.ui.main_window import BinsWindow
        w = BinsWindow(host=self, doc=doc)
        # the project's container commands from the drawer's own menus too
        bar = w._bar = w.menuBar()
        bar.setProperty("tipWindow", "BinsWindow")
        w.toolbar.setProperty("tipWindow", "BinsWindow")
        m = bar.addMenu("&Containers")
        for k in ("addbox", "dupbox", "renamebox", "delbox"):
            m.addAction(self.acts[k])
        # its menus and toolbar move up to this window, so the container tabs sit below them for either kind
        self.menus.addWidget(bar)
        w.removeToolBar(w.toolbar)
        self.addToolBar(w.toolbar)
        w.toolbar.hide()
        self.pages.addWidget(w)
        return w

    def _drop_bins_windows(self):
        for b in getattr(self, "boxes", []):
            w = b.get("win")
            if w is not None:
                self._forget_bins_window(w)

    def _forget_bins_window(self, w):
        self.pages.removeWidget(w)
        bar = w._bar
        if self.menus.indexOf(bar) >= 0:
            self.menus.removeWidget(bar)
            bar.deleteLater()
        self.removeToolBar(w.toolbar)
        w.toolbar.deleteLater()
        w.close()
        w.deleteLater()

    def child_changed(self, win):
        """A drawer of bins changed: the project needs saving."""
        self.dirty = True
        self._update_title()

    def _show_page(self):
        """Show the current container: the insert workspace with PackIT's own menus and toolbar, or a drawer of
        bins with its own. PackIT's insert commands are switched off meanwhile, so their shortcuts don't clash."""
        bins = self._is_bins_now()
        win = self.boxes[self.cur]["win"] if bins else None
        self.pages.setCurrentWidget(win if bins else self.workspace)
        self.menus.setCurrentWidget(win._bar if bins else self.mainbar)
        for b in self.boxes:
            if b["kind"] == "bins":
                b["win"].toolbar.setVisible(b["win"] is win)
        self.toolbar.setVisible(not bins)
        self.statusBar().setVisible(not bins)
        for k, a in self.acts.items():
            if k not in self.CONTAINER_ACTS:
                a.setEnabled(not bins)
        if not bins:
            self._update_actions()
        self._fill_boxes()
        self._update_title()

    def _fill_boxes(self):
        tb = self.boxtabs
        tb.blockSignals(True)
        while tb.count() > len(self.boxes):
            tb.removeTab(tb.count() - 1)
        for i, b in enumerate(self.boxes):
            d = self.doc if (i == self.cur and b["kind"] == "insert") else self._entry_doc(b)
            name = d.d.get("name") or "Container %d" % (i + 1)
            if i >= tb.count():
                tb.addTab(name)
            else:
                tb.setTabText(i, name)
            if b["kind"] == "bins":
                dw = d.d["drawer"]
                size = "drawer of bins, %s x %s x %s inside" % (M.to_units(d.d, dw["w"]), M.to_units(d.d, dw["d"]),
                                                                 M.to_units(d.d, dw["h"]))
            else:
                bx = d.box
                size = "tool box insert, %s x %s x %s inside" % (M.to_units(d.d, bx["W"]), M.to_units(d.d, bx["D"]),
                                                                  M.to_units(d.d, bx["H"]))
            tb.setTabIcon(i, icon("walls" if b["kind"] == "bins" else "box"))
            tb.setTabToolTip(i, "%s: %s. Double-click to rename, right-click for more." % (name, size))
        tb.setCurrentIndex(self.cur)
        tb.blockSignals(False)
        many = len(self.boxes) > 1
        self.acts["delbox"].setEnabled(many)
        self.acts["nextbox"].setEnabled(many)

    def switch_container(self, i):
        if i < 0 or i >= len(self.boxes) or i == self.cur:
            self._fill_boxes()
            return
        self.plate.drag = None
        self._stash()
        self.cur = i
        b = self.boxes[i]
        if b["kind"] == "insert":
            self.doc, self.undo_stack, self.redo_stack = b["doc"], b["undo"], b["redo"]
            self._after_load(self.dirty, switching=True)
            self.sel = b["sel"] if b["sel"] is not None and self.doc.find(b["sel"]) is not None else None
            self.refresh(panels_now=True)
        self._show_page()
        if b["kind"] == "insert":
            self.say("Now laying out %s." % (self.doc.d.get("name") or "this container"))
        else:
            b["win"].plate.setFocus()

    def add_container(self, dup=False):
        self._stash()
        cur = self.boxes[self.cur]
        if dup:
            src = self.current_doc()
            if cur["kind"] == "bins":
                from ..bins import model as BM
                d = BM.Doc(src.snapshot())
            else:
                d = M.Doc(src.snapshot())
            d.d["name"] = (src.d.get("name") or "Container") + " copy"
            kind = cur["kind"]
        else:
            got = NewContainerDialog.ask(self, len(self.boxes) + 1, self.settings)
            if got is None:
                return
            name, kind = got
            units = self.current_doc().d.get("units", "mm")
            if kind == "bins":
                from ..bins import model as BM
                d = BM.Doc()
                d.d["units"] = units
            else:
                d = M.Doc()
                # same printer and plate settings, so the parts print alike
                d.d["plate"], d.d["units"] = copy.deepcopy(self.doc.d["plate"]), units
                d.d["custom"] = copy.deepcopy(self.doc.d["custom"])
            d.d["name"] = name
        bed = self.printer_bed() or copy.deepcopy(self.current_doc().d["bed"] if self._is_bins_now()
                                                  else self.doc.plate["bed"])
        if kind == "bins":
            d.d["bed"] = dict(bed)
        else:
            d.plate["bed"] = dict(bed)
        if kind == "bins":
            self.boxes.append({"kind": "bins", "win": self._bins_window(d)})
        else:
            self.boxes.append({"kind": "insert", "doc": d, "undo": [], "redo": [], "sel": None})
        self.dirty = True
        self._fill_boxes()
        self.switch_container(len(self.boxes) - 1)
        if not dup and kind == "insert":
            self.say("Added %s. Set its inside size in the toolbar, or pick a box from the list." % d.d["name"])
        elif not dup:
            self.boxes[self.cur]["win"].say("Added %s. Set the drawer's inside size in the toolbar, then drag bins "
                                            "in." % d.d["name"])

    def rename_container(self, i=None):
        i = self.cur if i is None or i < 0 else i
        b = self.boxes[i]
        doc = self.doc if (i == self.cur and b["kind"] == "insert") else self._entry_doc(b)
        name, ok = QInputDialog.getText(self, "Rename container", "Name:", text=doc.d.get("name") or "")
        if ok and name.strip():
            doc.d["name"] = name.strip()
            self.dirty = True
            if b["kind"] == "bins":
                b["win"].refresh()
            self._fill_boxes()
            self.refresh()
            self._update_title()

    def remove_container(self, i=None):
        i = self.cur if i is None or i < 0 else i
        if len(self.boxes) < 2:
            return self.say("A project always keeps at least one container.", True)
        b = self.boxes[i]
        doc = self.doc if (i == self.cur and b["kind"] == "insert") else self._entry_doc(b)
        name = doc.d.get("name")
        r = QMessageBox.question(self, "Remove container", "Remove “%s” and everything laid out in it? "
                                 "This can't be undone." % name)
        if r != QMessageBox.Yes:
            return
        self._stash()
        gone = self.boxes.pop(i)
        if gone["kind"] == "bins":
            self._forget_bins_window(gone["win"])
        if i < self.cur:
            self.cur -= 1
        self.cur = min(self.cur, len(self.boxes) - 1)
        b = self.boxes[self.cur]
        if b["kind"] == "insert":
            self.doc, self.undo_stack, self.redo_stack = b["doc"], b["undo"], b["redo"]
            self._after_load(True, switching=True)
            self.refresh(panels_now=True)
        self.dirty = True
        self._show_page()
        self.say("Removed %s." % name)

    def _box_menu(self, pos):
        i = self.boxtabs.tabAt(pos)
        if i < 0:
            return
        if i != self.cur:
            self.switch_container(i)
        m = QMenu(self)
        m.addAction(self.acts["renamebox"])
        m.addAction(self.acts["dupbox"])
        m.addAction(self.acts["delbox"])
        m.addSeparator()
        m.addAction(self.acts["addbox"])
        m.exec(self.boxtabs.mapToGlobal(pos))

    def _fill_surfaces(self):
        """The layer buttons above the plan: the floor, each tray, the lid."""
        doc = self.doc
        opts = [(k, doc.surface_name(k)) for k in doc.surfaces()]
        key = json.dumps(opts)
        if key != self._surf_key:
            self._surf_key = key
            if self.surfseg is not None:
                self.surfseg.setParent(None)
                self.surfseg.deleteLater()
            self.surfseg = Seg(opts, doc.surface)
            self.surfseg.setFixedWidth(min(560, 112 * len(opts)))
            self.surfseg.setToolTip("Pick the layer to lay out: the box floor, a lift-out tray, or the organiser "
                                    "inside the lid (L)")
            self.surfseg.changed.connect(self.set_surface)
            self.surfbox_lay.addWidget(self.surfseg)
        self.surfseg.set(doc.surface)

    def _fill_profiles(self):
        cb = self.profile
        cb.blockSignals(True)
        cb.clear()
        cur = self.doc.d.get("profile")
        idx = -1
        for i, p in enumerate(all_profiles(self.settings)):
            cb.addItem(icon("box"), p["name"], p)
            if p["id"] == cur:
                idx = i
        if idx < 0:
            cb.addItem(icon("foot"), "Custom: %s" % (self.doc.box.get("name") or "my box"), None)
            idx = cb.count() - 1
        cb.setCurrentIndex(idx)
        cb.blockSignals(False)

    def _refresh_panels(self):
        self.inspector.refresh()

    def _update_actions(self):
        if self._is_bins_now():
            return
        has = self.doc.find(self.sel) is not None if self.sel is not None else False
        for k in ("dup", "rotate", "savepreset", "exportsel"):
            self.acts[k].setEnabled(has and not self.foot)
        self.acts["delete"].setEnabled(has or self.foot)
        self.acts["undo"].setEnabled(bool(self.undo_stack))
        self.acts["redo"].setEnabled(bool(self.redo_stack))
        self.acts["surface"].setEnabled(len(self.doc.surfaces()) > 1)
        self.acts["deltray"].setEnabled(self.doc.is_tray())

    def _update_status(self):
        doc, d = self.doc, self.doc.d
        n = len(doc.all_holders())
        self.s_count.setText("%d holder%s" % (n, "" if n == 1 else "s"))
        hs = doc.holders()
        area = sum(doc.rect(h)[2] * doc.rect(h)[3] for h in hs)
        where = doc.surface_name()
        txt = "%s: %d%% covered" % (where, round(100 * area / max(1.0, doc.plate_area())))
        bad = doc.problems()
        nb = sum(1 for _, why in bad if why == "won't fit")
        nw = len(bad) - nb
        if nb:
            txt += " · %d don't fit" % nb
        nh = sum(1 for _, why in bad if why == "hits the lid")
        nt = sum(1 for _, why in bad if why == "too big to print")
        if nh:
            txt += " · %d too tall" % nh
        if nt:
            txt += " · %d too big to print" % nt
        self.s_cover.setText(txt)
        self.s_unit.setText("millimetres" if d["units"] == "mm" else "inches")

    def _cursor(self, xy):
        if xy is None:
            self.s_cursor.setText("")
        else:
            d = self.doc.d
            self.s_cursor.setText("X %s  Y %s %s" % (M.to_units(d, xy[0]), M.to_units(d, xy[1]), M.unit_label(d)))

    # -------------------------------------------------- holders
    def _lib_drag(self, spec):
        if self.views.currentIndex() != 0:
            self.command("plan")
        self.plate.begin_external(spec)

    def _lib_drop(self, gpos):
        self.plate.external_drop(gpos)
        self.plate.setFocus()

    def add_holder(self, h):
        doc = self.doc
        h = copy.deepcopy(h)
        h["id"] = doc.next_id()
        if h["geo"] == "shaped":
            # deep enough for the pockets over this plate's sockets
            from .. import shaped
            h["h"] = max(float(h["h"]), shaped.needed_height(h["p"], self._shaped_floor(),
                                                                  self.doc.gf_on()))
        if self.mutate(lambda: doc.holders().append(h)):
            self.sel = h["id"]
            self.refresh()
            self.say("Placed %s. Drag to move, R to turn, Delete to remove." % h["name"])

    def auto_place(self, entry):
        if self.foot:
            self.set_foot(False)
        doc = self.doc
        h = M.new_holder(doc.next_id(), entry["key"], lib_entry=entry)
        for rot in (0, 90):
            h["rot"] = rot
            spot = doc.first_free(h)
            if spot:
                h["x"], h["y"] = spot
                self.add_holder(h)
                self.say("Placed %s in the first free spot%s." % (h["name"], ", turned to fit" if rot else ""))
                return
        self.say("There's no free spot big enough for %s. Make room or shrink it." % entry["name"], True)

    # ------------------------------------------------------------------ shaped tool pockets
    def _shaped_floor(self):
        from .. import solids as S
        return S.socket_floor(self.doc) if self.doc.grid_on() else S.FLOOR

    def new_shaped_tool(self, kind):
        """Make a tool for the library (3D scan, photos on the marker sheet, or measurements) and drop a holder
        with its pocket into the box."""
        from .. import shaped
        from ..bins import model as BM
        from ..bins.ui.tool_maker import PhotoToolDialog, ScanToolDialog, TemplateToolDialog
        tdoc = BM.Doc()
        tdoc.d["units"] = self.doc.d["units"]
        dlg = {"scan": ScanToolDialog, "photo": PhotoToolDialog, "template": TemplateToolDialog}[kind](self, tdoc)
        if not dlg.exec() or not dlg.saved:
            return
        self.library.rebuild()
        for sh in dlg.saved:
            self.auto_place(shaped.lib_entry(sh, self.doc.d["units"]))

    def edit_shaped(self, hid):
        """Open the tool tray editor on a holder of shaped pockets."""
        from .. import shaped
        from ..bins.ui.tray_editor import TrayEditor
        h = self.doc.find(hid)
        if h is None or h["geo"] != "shaped":
            return
        fl = self._shaped_floor()
        d = self.doc
        # the plate rounds the holder up to whole cells (Doc.dims): open the editor at that size, so the walls
        # it shows are the walls that get printed
        rounds = (d.grid_on() and d.plate["roundGrid"]) or (d.gf_on() and not h["p"].get("fit"))
        tdoc, b = shaped.pseudo(h["p"], d.d["units"], cell=d.pitch() if rounds else None)
        b["label"] = h["name"]

        made = []

        def heights(bb):
            # the editor asks while it is still being built, before `made` has it
            tools = (made[0].wdoc if made else tdoc).d.get("tools")
            p = shaped.from_pseudo({}, bb, tools)
            return shaped.needed_height(p, fl, d.gf_on()), shaped.stick_up(p)
        ed = TrayEditor(self, tdoc, b, holder=heights)
        made.append(ed)
        if not ed.exec() or not ed.result:
            return
        nb, shapes = ed.result

        def go():
            hh = self.doc.find(hid)
            shaped.from_pseudo(hh["p"], nb, shapes)
            hh["h"] = shaped.needed_height(hh["p"], fl, self.doc.gf_on())
            hh["up"] = round(shaped.stick_up(hh["p"]), 1)
        if self.mutate(go):
            hh = self.doc.find(hid)
            if hh is not None and not self.doc.fits(hh):
                self.say("%s grew and now overlaps something or runs past the plate. It's outlined in red." %
                         hh["name"], True)
            else:
                self.say("Updated the pockets in %s." % h["name"])

    def split_holder(self, hid):
        """Choose where a holder too big for the print bed is cut into pieces."""
        from .holdersplit import HolderCutsDialog
        h = self.doc.find(hid)
        if h is None or self.doc.split_plan(h) is None:
            return
        dlg = HolderCutsDialog(self, self.doc, h)
        if not dlg.exec() or not dlg.result:
            return
        how, cuts = dlg.result

        def go():
            hh = self.doc.find(hid)
            if how == "auto":
                self.doc.clear_holder_cuts(hh)
            else:
                self.doc.set_holder_cuts(hh, *cuts)
        if self.mutate(go):
            self.say("%s will print in the pieces you chose." % h["name"] if how != "auto" else
                     "%s goes back to PackIT's own cuts." % h["name"])

    def cord_shaped(self, hid):
        """Ask the power-cord questions (where it comes out, where it goes, how big) for each tool in a holder of
        shaped pockets, and keep the answers with the tool in My tools too."""
        from .. import shaped
        from ..bins import tooltray as TT
        from ..bins.ui import tool_library as TL
        from ..bins.ui.cord_dialog import CordSetupDialog
        h = self.doc.find(hid)
        if h is None or h["geo"] != "shaped" or not h["p"].get("tools"):
            return
        tdoc, b = shaped.pseudo(h["p"], self.doc.d["units"])
        answers = []
        for i, t in enumerate(b["tools"]):
            sh = TT.shape(tdoc, t["ref"])
            if sh is None:
                continue
            dlg = CordSetupDialog(self, sh, TT.cord(tdoc, t), self.doc.d["units"])
            if not dlg.exec() or dlg.result is None:
                return
            answers.append((i, sh, dlg.result))
        fl = self._shaped_floor()

        def go():
            hh = self.doc.find(hid)
            for i, sh, res in answers:
                hh["p"]["tools"][i].update(res)
            # grow the holder if the cord's space no longer fits inside it
            d = self.doc
            rounds = (d.grid_on() and d.plate["roundGrid"]) or (d.gf_on() and not hh["p"].get("fit"))
            nd, nb = shaped.pseudo(hh["p"], d.d["units"], cell=d.pitch() if rounds else None)
            if any("wall" in m for m, _ in TT.problems(nd, nb)):
                TT.size_to_tools(nd, nb)
                shaped.from_pseudo(hh["p"], nb, nd.d.get("tools"))
            hh["h"] = shaped.needed_height(hh["p"], fl, self.doc.gf_on())
            hh["up"] = round(shaped.stick_up(hh["p"]), 1)
        if self.mutate(go):
            for _, sh, res in answers:
                if TL.find(sh.get("id")) is not None:
                    try:
                        TL.save(dict({k: v for k, v in sh.items() if not k.startswith("_")},
                                     defaults=dict(sh.get("defaults") or {}, **res)))
                    except Exception:
                        traceback.print_exc()
            hh = self.doc.find(hid)
            msgs = shaped.problems(hh["p"])
            if msgs:
                self.say("%s: %s Press Arrange tools and pockets… to make room (Size the bin to the tools)." %
                         (hh["name"], msgs[0]), True)
            elif not self.doc.fits(hh):
                self.say("%s now overlaps something or runs past the plate. It's outlined in red." % hh["name"], True)
            else:
                self.say("Set up the cord storage in %s." % hh["name"])

    def _custom_added(self, c):
        self.mutate(lambda: self.doc.d["custom"].append(c))
        self._save_customs()
        self.library.rebuild()
        self.say("Added %s to My holders. Drag it into the box." % c["name"])

    def _custom_removed(self, i, ask=True):
        """Delete a saved holder from My holders for good: from the settings, from every open layout, and from
        layouts saved earlier when they're opened again. Holders already in a box keep their shape."""
        cs = self.doc.d["custom"]
        if not 0 <= i < len(cs):
            return
        c = cs[i]
        name = c.get("name") or "this holder"
        if ask and QMessageBox.question(
                self, "Delete holder",
                "Delete %s from My holders?\n\nHolders already in a box stay. This can't be undone." % name,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        key = c.get("key")
        gone = self._deleted_customs()
        if key:
            gone.add(key)
            self.settings.setValue("library/custom_deleted", json.dumps(sorted(gone)))
        for doc in self._insert_docs():
            doc.d["custom"] = [x for x in doc.d["custom"] if x is not c and (not key or x.get("key") != key)]
        self._save_customs()
        self.dirty = True
        self.library.rebuild()
        self.say("Deleted %s from My holders. Holders already in the box stay." % name)

    def delete_shaped_tool(self, shape, ask=True):
        """Delete a saved tool (a .bintool in My tools) from the tool box's shaped-pocket list."""
        from ..bins.ui import tool_library as TL
        name = shape.get("name") or "this tool"
        if ask and QMessageBox.question(
                self, "Delete tool",
                "Delete %s from My tools?\n\nIt's removed from tool boxes and drawers of bins. Holders and trays "
                "already using it keep their pockets. This can't be undone." % name,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            TL.delete(shape["id"])
        except OSError as e:
            return self.say("Couldn't delete %s: %s" % (name, e), True)
        self.library.rebuild()
        for b in getattr(self, "boxes", []):
            if b.get("kind") == "bins":
                try:
                    b["win"].library.rebuild()
                except Exception:
                    traceback.print_exc()
        self.say("Deleted %s from My tools." % name)

    def _duplicate(self, h):
        doc = self.doc
        n = copy.deepcopy(h)
        n["id"] = doc.next_id()
        x, y, w, d = doc.rect(h)
        gap = M.PLATE_GAP if doc.snap_on() else 1.0
        for dx, dy in ((w + gap, 0), (0, d + gap), (-(w + gap), 0), (0, -(d + gap))):
            nx, ny = doc.snap_xy(x + dx, y + dy, self.snap_step())
            if doc.fits_at(doc.rect(n, nx, ny), -1):
                n["x"], n["y"] = nx, ny
                break
        else:
            spot = doc.first_free(n)
            if not spot:
                return self.say("There's no free space big enough for a copy of %s." % h["name"], True)
            n["x"], n["y"] = spot
        self.add_holder(n)
        self.say("Duplicated %s." % h["name"])

    def _rotate(self, h):
        doc = self.doc
        hid = h["id"]
        x, y, w, d = doc.rect(h)
        cx, cy = x + w / 2, y + d / 2
        t = dict(h, rot=(h.get("rot", 0) + 90) % 360)
        _, _, w2, d2 = doc.rect(t)
        cands = [doc.snap_xy(cx - w2 / 2, cy - d2 / 2, self.snap_step()), (x, y)]
        for nx, ny in cands:
            if doc.fits_at(doc.rect(t, nx, ny), hid):
                self.mutate(lambda: doc.find(hid).update(rot=t["rot"], x=nx, y=ny))
                self.say("Turned %s." % h["name"])
                return
        self.say("No room to turn %s here. Move it somewhere clearer first." % h["name"], True)

    # -------------------------------------------------- box and footprint
    def set_box(self, key, v):
        doc = self.doc
        if v is None or v == "bad":
            self.say("Enter a size like 500, 19 3/4 or 19.75in.", True)
            self.refresh()
            return
        lo = 15 if key == "H" else 60
        if v < lo or v > 3000:
            self.say("The box needs to be at least %s %s." % (M.with_unit(doc.d, lo), "tall" if key == "H" else "each way"), True)
            self.refresh()
            return

        def apply():
            b = doc.box
            if key in ("W", "D") and b.get("shape"):
                doc.scale_shape(**{key: v})
            b[key] = round(v, 2)
            if key == "H" and b["lid"] >= b["H"]:
                b["lid"] = 0.0
            doc.d["profile"] = "custom"
        self.mutate(apply)
        self._report_fit()

    def _report_fit(self):
        doc = self.doc
        bad = sum(1 for s in doc.surfaces() for h in doc.holders(s) if not doc.fits(h, s))
        if bad:
            self.say("%d holder%s no longer fit and are outlined in red. Move or resize them." %
                     (bad, "" if bad == 1 else "s"), True)

    def _pick_profile(self, i):
        p = self.profile.itemData(i)
        if not p:
            return
        doc = self.doc

        def apply():
            b = doc.box
            for k in ("W", "D", "H", "r", "lid"):
                b[k] = float(p[k])
            b["shape"] = copy.deepcopy(p.get("shape"))
            b["name"] = p["name"]
            doc.d["profile"] = p["id"]
            if not b["lid"]:
                doc.d["surface"] = "floor"
        self.mutate(apply)
        self.plate.fit()
        self.view3d._framed = None
        self.say("Box set to %s: %s × %s × %s." % (p["name"], M.to_units(doc.d, p["W"]), M.to_units(doc.d, p["D"]),
                                                   M.with_unit(doc.d, p["H"])))
        self._report_fit()

    def set_units(self, u):
        if u == self.doc.d["units"]:
            return
        self.doc.d["units"] = u
        self.dirty = True
        self._fill_snap()
        self.library.rebuild()
        self.refresh(panels_now=True)
        self.say("Lengths now shown in %s." % ("inches" if u == "in" else "millimetres"))

    def set_surface(self, s):
        doc = self.doc
        if s == doc.surface:
            return
        if s == "lid" and not doc.box["lid"]:
            self.surfseg.set("floor")
            self.say("This box has no lid organiser. Set a lid depth in Box settings to add one.", True)
            return
        doc.d["surface"] = s
        self.sel = None
        self.view3d._framed = None
        self.plate.fit()
        self.refresh(panels_now=True)
        if s == "lid":
            self.say("Laying out the lid organiser, seen from above with the lid open.")
        elif doc.is_tray(s):
            t = doc.tray(s)
            self.say("Laying out %s, %s above the floor. Grey squares on the layer below are where its legs "
                     "stand." % (t["name"], M.with_unit(doc.d, t["z"])))
        else:
            self.say("Laying out the box floor.")

    def set_foot(self, on):
        if on and self.views.currentIndex() != 0:
            self.command("plan")
        self.foot = bool(on)
        self.acts["foot"].setChecked(self.foot)
        self.plate.foot_sel = None
        if on:
            self.sel = None
            self.say("Drag a corner to reshape the box floor. Double-click an edge to add a corner. "
                     "Select a corner and press Delete to remove it.")
        else:
            self.say("Footprint saved.")
        self.refresh(panels_now=True)
        self.plate.setFocus()

    def remove_corner(self, i):
        doc = self.doc
        pts = doc.edit_points()
        if len(pts) <= 3:
            return self.say("A footprint needs at least 3 corners.", True)

        def apply():
            q = doc.edit_points()
            q.pop(i)
            doc.set_shape(q)
            doc.d["profile"] = "custom"
        if self.mutate(apply):
            self.plate.foot_sel = None
            self._report_fit()
            self._later.start()

    def set_corner(self, i, axis, v):
        if v is None or v == "bad":
            self.say("Enter a distance like 120 or 4 3/4 in.", True)
            self.refresh(panels_now=True)
            return
        doc = self.doc

        def apply():
            q = doc.edit_points()
            q[i][axis] = v
            doc.set_shape(q)
            doc.d["profile"] = "custom"
        if self.mutate(apply):
            self.plate.foot_sel = i
            self._report_fit()
            self.refresh(panels_now=True)

    def apply_foot_preset(self, fn):
        doc = self.doc

        def apply():
            b = doc.box
            pts = fn(b["W"], b["D"])
            doc.set_shape([[round(x, 1), round(y, 1)] for x, y in pts] if pts else None)
            doc.d["profile"] = "custom"
        if self.mutate(apply):
            self.plate.foot_sel = None
            self._later.start()
            bad = sum(1 for s in doc.surfaces() for h in doc.holders(s) if not doc.fits(h, s))
            self.say("%d holder%s no longer fit the new shape and are outlined in red." % (bad, "" if bad == 1 else "s")
                     if bad else "Footprint changed. Everything still fits.", bool(bad))

    # -------------------------------------------------- commands
    def command(self, name):
        if self._is_bins_now() and name in ("export", "exportsel"):
            return self.boxes[self.cur]["win"]._export(selected=(name == "exportsel"))
        doc = self.doc
        h = doc.find(self.sel) if self.sel is not None else None
        if name == "new":
            if self.maybe_save():
                keep = copy.deepcopy(doc.d["box"]), doc.d.get("profile"), copy.deepcopy(doc.d["plate"]), doc.d["units"]
                self.doc = M.Doc()
                self.doc.d["box"], self.doc.d["profile"], self.doc.d["plate"], self.doc.d["units"] = keep
                self._apply_saved_customs()
                self.path = None
                self.undo_stack, self.redo_stack = [], []
                self._after_load(dirty=False)
                self.say("New layout for the same box. Pick another box from the list in the toolbar if you need to.")
        elif name == "open":
            if self.maybe_save():
                start = os.path.dirname(self.path) if self.path else self._docs_dir()
                path, _ = QFileDialog.getOpenFileName(self, "Open layout", start, FILE_FILTER)
                if path:
                    self._load(path)
        elif name == "sample":
            if self.maybe_save():
                self.doc = M.sample_doc()
                self._apply_saved_customs()
                self.path = None
                self.undo_stack, self.redo_stack = [], []
                self._after_load(dirty=False)
                self.say("The sample layout: a large tool box with a lid organiser.")
        elif name == "save":
            self._save(self.path) if self.path else self._save_as()
        elif name == "saveas":
            self._save_as()
        elif name in ("export", "exportsel"):
            self._export(selected=(name == "exportsel"))
        elif name == "exit":
            self.close()
        elif name == "addbox":
            self.add_container()
        elif name == "dupbox":
            self.add_container(dup=True)
        elif name == "renamebox":
            self.rename_container()
        elif name == "delbox":
            self.remove_container()
        elif name == "nextbox":
            if len(self.boxes) > 1:
                self.switch_container((self.cur + 1) % len(self.boxes))
        elif name in ("undo", "redo"):
            src, dst = (self.undo_stack, self.redo_stack) if name == "undo" else (self.redo_stack, self.undo_stack)
            if src:
                dst.append((self.doc.snapshot(), self.sel))
                d, s = src.pop()
                self.doc.d, self.sel = d, s
                self._drop_deleted_customs()
                self.library.rebuild()
                self.dirty = True
                self.units.set(d["units"])
                self.plate.foot_sel = None
                self.refresh(panels_now=True)
                self.say("Undone." if name == "undo" else "Redone.")
        elif name == "dup":
            if h is None:
                return self.say("Select a holder first.", True)
            self._duplicate(h)
        elif name == "rotate":
            if h is None:
                return self.say("Select a holder first.", True)
            self._rotate(h)
        elif name == "delete":
            if self.foot:
                if self.plate.foot_sel is None:
                    return self.say("Click a corner first, then press Delete to remove it.", True)
                return self.remove_corner(self.plate.foot_sel)
            if h is None:
                return self.say("Select a holder first.", True)
            hid, nm = h["id"], h["name"]
            self.mutate(lambda: doc.holders().remove(doc.find(hid)))
            self.sel = None
            self.refresh()
            self.say("Deleted %s. Ctrl+Z brings it back." % nm)
        elif name == "savepreset":
            if h is None:
                return self.say("Select a holder first.", True)
            # a key that's never reused, so deleting a holder can't hide a later one
            e = {"key": "c%d" % max([int(time.time() * 1000)] + [int(c["key"][1:]) + 1 for c in doc.d["custom"]
                                                                  if c["key"][1:].isdigit()]),
                 "cat": h["cat"] if h["cat"] != "filler" else "custom", "name": h["name"], "desc": "",
                 "geo": h["geo"], "p": copy.deepcopy(h["p"]), "h": h["h"], "up": h["up"],
                 "through": h.get("through", False), "custom": True}
            self._custom_added(e)
        elif name == "gfdesign":
            if self.foot:
                self.set_foot(False)
            self.inspector.open_designer()
            self.say("Set up the new Gridfinity bin on the right, then press Add to box.")
        elif name == "trace":
            dlg = TraceDialog(self, doc)
            if dlg.exec() and dlg.entry:
                self._custom_added(dlg.entry)
                self.say("Added %s to My holders. Drag it into the box, or double-click it to place it." %
                         dlg.entry["name"])
        elif name == "orientscan":
            from ..bins.ui.orient_dialog import open_scan
            open_scan(self)
        elif name == "tracephoto":
            from .photo_dialog import PhotoTraceDialog
            dlg = PhotoTraceDialog(self, doc, self.settings)
            if dlg.exec() and dlg.entries:
                for e in dlg.entries:
                    self._custom_added(e)
                self.say("Added %s to My holders. Drag %s into the box, or double-click to place %s." % (
                    dlg.entries[0]["name"] if len(dlg.entries) == 1 else "%d holders" % len(dlg.entries),
                    "it" if len(dlg.entries) == 1 else "them", "it" if len(dlg.entries) == 1 else "one"))
        elif name in ("plan", "3d"):
            if name == "3d" and self.foot:
                self.set_foot(False)
            self.views.setCurrentIndex(0 if name == "plan" else 1)
            self.viewseg.set(name)
            self.zoombox.setVisible(name == "plan")
            if name == "plan":
                self.plate.setFocus()
        elif name == "surface":
            order = doc.surfaces()
            self.set_surface(order[(order.index(doc.surface) + 1) % len(order)] if doc.surface in order else "floor")
        elif name in ("layerup", "layerdown"):
            order = doc.surfaces()
            i = order.index(doc.surface) if doc.surface in order else 0
            i = min(len(order) - 1, i + 1) if name == "layerup" else max(0, i - 1)
            self.set_surface(order[i])
        elif name == "addtray":
            if self.foot:
                self.set_foot(False)
            out = {}

            def apply():
                t = doc.add_tray()
                out["t"] = t
            self.mutate(apply)
            t = out["t"]
            self.set_surface(t["key"])
            bad = sum(1 for h in doc.holders(doc.below(t["key"])) if not doc.fits(h, doc.below(t["key"])))
            self.say("Added %s, %s above the floor%s.%s" % (
                t["name"], M.with_unit(doc.d, t["z"]),
                ", %s bigger each way to follow the sloped walls" % M.with_unit(doc.d, 2 * doc.grow(t["key"])[0])
                if doc.grow(t["key"])[0] > 0.5 else "",
                " %d holder%s below sit where its legs stand: move them or the legs." % (bad, "" if bad == 1 else "s")
                if bad else ""), bool(bad))
        elif name == "deltray":
            if not doc.is_tray():
                return self.say("Switch to a tray first.", True)
            t = doc.tray()
            n = len(doc.holders())
            if n:
                r = QMessageBox.question(self, "Remove %s" % t["name"], "Remove %s and the %d holder%s on it? "
                                         "Ctrl+Z brings it back." % (t["name"], n, "" if n == 1 else "s"),
                                         QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
                if r != QMessageBox.Yes:
                    return
            key = t["key"]
            self.mutate(lambda: doc.remove_tray(key))
            self.sel = None
            self.plate.fit()
            self.refresh(panels_now=True)
            self.say("Removed %s." % t["name"])
        elif name == "zoomin":
            self.plate.set_zoom(self.plate.zoom * 1.25)
        elif name == "zoomout":
            self.plate.set_zoom(self.plate.zoom / 1.25)
        elif name == "zoomfit":
            self.plate.fit()
        elif name == "foot":
            self.set_foot(not self.foot)
        elif name == "pieces":
            if self._check_pieces(doc, exporting=False):
                self.refresh(panels_now=True)
        elif name == "box":
            dlg = BoxDialog(self, doc, self.settings)
            if dlg.exec():
                self.mutate(lambda: dlg.apply_to(doc))
                self.set_printer_bed(doc.plate["bed"], quiet=True)
                self.plate.fit()
                self.view3d._framed = None
                self.say("Box settings applied.")
                self._report_fit()
        elif name == "arrange":
            if not doc.holders():
                return self.say("Nothing to arrange here yet.")
            out = {}
            self.mutate(lambda: out.update(n=doc.arrange()))
            self.refresh(panels_now=True)
            self.say("Arranged. Ctrl+Z puts them back." if not out["n"] else
                     "%d holder%s didn't fit and stayed where they were." % (out["n"], "" if out["n"] == 1 else "s"),
                     bool(out["n"]))
        elif name == "keepstl":
            path, _ = QFileDialog.getOpenFileName(self, "Reserve space for", self._docs_dir(),
                                                  "3D models (*.stl *.obj *.3mf *.ply);;All files (*)")
            if not path:
                return
            try:
                from .. import trace as TR
                pts, hgt = TR.mesh_outline(path)
            except Exception as e:
                return self.say("Couldn't read that file: %s" % e, True)
            x0, y0, w, d = M.PL.bbox(pts)
            nm = os.path.splitext(os.path.basename(path))[0][:40]
            h = M.new_holder(doc.next_id(), "keep", name=nm, p={"w": round(w + 1, 1), "d": round(d + 1, 1)},
                             h=round(hgt, 1))
            sp = doc.first_free(h)
            if sp is None:
                return self.say("There's no free spot %s × %s for %s." % (
                    M.to_units(doc.d, w), M.with_unit(doc.d, d), nm), True)
            h["x"], h["y"] = sp
            self.mutate(lambda: doc.holders().append(h))
            self.sel = h["id"]
            self.refresh(panels_now=True)
            self.say("Reserved %s × %s for %s. Holders keep off it." % (M.to_units(doc.d, w), M.with_unit(doc.d, d), nm))
        elif name == "reset":
            where = "lid organiser" if doc.surface == "lid" else "box floor"
            if not doc.holders():
                return self.say("The %s is already empty." % where)
            r = QMessageBox.question(self, "Clear the %s" % where, "Remove all %d holders from the %s? "
                                     "Ctrl+Z brings them back." % (len(doc.holders()), where),
                                     QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
            if r == QMessageBox.Yes:
                self.mutate(lambda: doc.holders().clear())
                self.sel = None
                self.refresh(panels_now=True)
        elif name == "keys":
            InfoDialog(self, "Keyboard shortcuts", rows=SHORTCUTS).exec()
        elif name == "about":
            InfoDialog(self, "About %s" % APP_NAME, text=about_text()).exec()

    def _software_gl(self, on):
        self.settings.setValue("app/softwareGL", "true" if on else "false")
        QMessageBox.information(self, APP_NAME, "This takes effect the next time PackIT starts.")

    # -------------------------------------------------- export
    def _export(self, selected=False):
        doc = self.doc
        has = self.sel is not None and doc.find(self.sel) is not None
        if selected and not has:
            return self.say("Select a holder first.", True)
        if selected:
            self.settings.setValue("export/scope", "selected")
        try:
            uniq = len(X.plan(doc, "unique"))
        except Exception:
            uniq = 0
        dlg = ExportDialog(self, doc, self.settings, has, {"unique": uniq}, boxes=len(self.boxes))
        if not dlg.exec():
            return
        opts = dlg.result()
        if opts["scope"] == "unique" and not self._check_pieces(doc, opts.get("surfaces")):
            return self.say("Export cancelled.")
        if opts.get("all"):
            return self.export_all(opts)
        self._run_export(opts, lambda cb: X.export(doc, self.cache, opts["scope"], opts["formats"], opts["folder"],
                                                   surfaces=opts["surfaces"], sel=self.sel, csv_list=opts["csv"],
                                                   progress=cb, sheet=opts.get("sheet", False)))

    def _check_pieces(self, doc, surfaces=None, exporting=True):
        """Show the base pieces before export. False if the person cancels."""
        from .basesplit import BaseSplitDialog, plated_surfaces
        if not plated_surfaces(doc, surfaces):
            return True
        dlg = BaseSplitDialog(self, doc, surfaces, exporting=exporting)
        if not dlg.exec():
            return False
        if dlg.result_cuts != {s: doc.manual_cuts(s) for s in dlg.result_cuts}:
            self.mutate(lambda: dlg.apply_to(doc))
        return True

    def export_all(self, opts):
        """Every container of the project, from either kind's export dialog (opts has "surfaces" from an insert's
        dialog, or "include" from a drawer's)."""
        self._run_export(opts, lambda cb: X.export_project(
            self.docs(), self.cache, opts["scope"], opts["formats"], opts["folder"], current=self.cur,
            surfaces=opts.get("surfaces"), csv_list=opts["csv"], progress=cb, sheet=opts.get("sheet", False),
            bins_cache=self._bins_cache(), include=opts.get("include")))

    def _bins_cache(self):
        b = next((b for b in self.boxes if b["kind"] == "bins"), None)
        return b["win"].cache if b is not None else None

    def _run_export(self, opts, work):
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
            files, warns = work(cb)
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
