"""The tool tray editor: drop saved tools into a bin, place and turn them, set how they sit,
and check the walls between pockets before the bin is built."""

import copy
import math
import traceback

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import model as M
from .. import toolshape as TS
from .. import tooltray as TT
from . import tool_library as TL
from .theme import C
from .widgets import LenEdit, Section, swap_scroll


def thumb_icon(shape, w=56, h=30):
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    f, _ = TL.fit_transform(shape.get("outline") or [], QRectF(1, 1, w - 2, h - 2), 2)
    p.setPen(QPen(QColor("#33483c"), 1))
    p.setBrush(QColor("#7d9b84"))
    p.drawPath(TL.outline_path(shape.get("outline") or [], f))
    p.end()
    return QIcon(pm)


def _ring_path(cs, to):
    return TL.outline_path([[(float(x), float(y)) for x, y in r] for r in cs.to_polygons()], to)


class TrayCanvas(QWidget):
    changed = Signal()
    selected = Signal(object)

    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.sel = None
        self._drag = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(520, 380)
        self.setMouseTracking(True)

    # mm (y up from the bin's front edge) <-> screen
    def _xf(self):
        b = self.ed.b
        pad = 28
        s = min((self.width() - 2 * pad) / b["w"], (self.height() - 2 * pad) / b["d"])
        ox = (self.width() - b["w"] * s) / 2
        oy = (self.height() + b["d"] * s) / 2
        return s, ox, oy

    def to(self, x, y):
        s, ox, oy = self._xf()
        return QPointF(ox + x * s, oy - y * s)

    def back(self, px, py):
        s, ox, oy = self._xf()
        return (px - ox) / s, (oy - py) / s

    def paintEvent(self, _):
        ed, doc, b = self.ed, self.ed.wdoc, self.ed.b
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["mat"]))
        s, ox, oy = self._xf()
        R = doc.radius(b) * s
        outer = QRectF(self.to(0, b["d"]), self.to(b["w"], 0))
        p.setPen(QPen(QColor("#56635b"), 1.5))
        p.setBrush(QColor("#e7e0f1") if b["kind"] == "gf" else QColor("#f1ebde"))
        p.drawRoundedRect(outer, R, R)
        ins = TT.inner_inset(doc, b)
        inner = QRectF(self.to(ins, b["d"] - ins), self.to(b["w"] - ins, ins))
        p.setPen(QPen(QColor("#8b968f"), 1, Qt.DashLine))
        p.setBrush(QColor("#f9f6ee"))
        p.drawRoundedRect(inner, max(0, R - ins * s), max(0, R - ins * s))
        pitch = TT.cell_pitch(b)
        if pitch:
            p.setPen(QPen(QColor(120, 110, 150, 60), 1))
            u, v = TT.cells_for(b["w"], pitch), TT.cells_for(b["d"], pitch)
            for i in range(1, u):
                x = i * pitch - M.GFGAP / 2
                p.drawLine(self.to(x, 0), self.to(x, b["d"]))
            for j in range(1, v):
                y = j * pitch - M.GFGAP / 2
                p.drawLine(self.to(0, y), self.to(b["w"], y))
        ch = TT.channel_rect(doc, b)
        if ch:
            p.setPen(QPen(QColor("#4f6fa0"), 1, Qt.DashLine))
            p.setBrush(QColor(79, 111, 160, 45))
            p.drawRect(QRectF(self.to(ch[0], ch[3]), self.to(ch[2], ch[1])))
        br = TT.bay_rect(doc, b)
        if br:
            r = QRectF(self.to(br[0], br[3]), self.to(br[2], br[1]))
            p.setPen(QPen(QColor("#4f6fa0"), 1, Qt.DashLine))
            p.setBrush(QColor(79, 111, 160, 60))
            rr = min(10.0, (br[2] - br[0]) / 2, (br[3] - br[1]) / 2) * s
            p.drawRoundedRect(r, rr, rr)
            p.setPen(QColor("#2f4a78"))
            p.drawText(r, Qt.AlignCenter, "Cord bay")
        bad = {i for _, i in ed.problems if i is not None}
        for i, t in enumerate(b.get("tools") or []):
            try:
                pocket, grab = TT.footprint(doc, b, t)
            except Exception:
                traceback.print_exc()
                continue
            if pocket is None:
                continue
            sh = TT.shape(doc, t["ref"])
            if grab is not None:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(79, 111, 160, 60))
                p.drawPath(_ring_path(grab, self.to))
            hot = i == self.sel
            col = QColor(C["bad"]) if i in bad else (QColor(C["select"]) if hot else QColor("#3d5246"))
            p.setPen(QPen(col, 2 if (hot or i in bad) else 1.2))
            p.setBrush(QColor(255, 255, 255, 235))
            p.drawPath(_ring_path(pocket, self.to))
            tool_only = TT.placed(TT.outline_cs(sh, 0.0), t)
            p.setPen(QPen(QColor("#33483c"), 1))
            p.setBrush(QColor(91, 122, 98, 150))
            p.drawPath(_ring_path(tool_only, self.to))
            c = TT.cord(doc, t)
            if c["cord"] != "none":
                # where the cord comes out
                (ex, ey), _ = TT.cord_exit(sh, c)
                p.setPen(QPen(QColor("#ffffff"), 1.5))
                p.setBrush(QColor("#d9822b"))
                p.drawEllipse(self.to(*TT._place_pt(t, ex, ey)), 4.5, 4.5)
        p.setPen(QColor(C["matInk"]))
        p.drawText(QRectF(8, 4, self.width() - 16, 20), Qt.AlignLeft | Qt.AlignVCenter, "Back of the bin")
        p.drawText(QRectF(8, self.height() - 22, self.width() - 16, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   "Front · drag tools to move · R turns · M mirrors · Delete removes · arrows nudge")
        if not b.get("tools"):
            p.setPen(QColor(C["ink2"]))
            p.drawText(inner, Qt.AlignCenter | Qt.TextWordWrap,
                       "Add tools from the list on the left\n(double-click one, or pick it and press Add to bin)")

    def _hit(self, pos):
        x, y = self.back(pos.x(), pos.y())
        import manifold3d as m3d
        tools = self.ed.b.get("tools") or []
        for i in range(len(tools) - 1, -1, -1):
            pocket, _ = TT.footprint(self.ed.wdoc, self.ed.b, tools[i], with_grab=False)
            if pocket is None:
                continue
            probe = m3d.CrossSection.square((0.6, 0.6), True).translate((x, y))
            if (pocket ^ probe).area() > 0:
                return i
        return None

    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() != Qt.LeftButton:
            return
        i = self._hit(e.position())
        self.sel = i
        self.selected.emit(i)
        if i is not None:
            t = self.ed.b["tools"][i]
            x, y = self.back(e.position().x(), e.position().y())
            self._drag = (i, x - t["x"], y - t["y"], (t["x"], t["y"]), False)
        self.update()

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        i, dx, dy, orig, _ = self._drag
        t = self.ed.b["tools"][i]
        x, y = self.back(e.position().x(), e.position().y())
        nx, ny = x - dx, y - dy
        if not (e.modifiers() & Qt.AltModifier):
            s, _, _ = self._xf()
            tol = 6 / s
            b = self.ed.b
            if abs(nx - b["w"] / 2) < tol:
                nx = b["w"] / 2
            else:
                nx = round(nx * 2) / 2
            if abs(ny - b["d"] / 2) < tol:
                ny = b["d"] / 2
            else:
                ny = round(ny * 2) / 2
        t["x"], t["y"] = nx, ny
        self._drag = (i, dx, dy, orig, True)
        self.ed.recheck(fast=True)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag[4]:
            self.changed.emit()
        self._drag = None

    def keyPressEvent(self, e):
        tools = self.ed.b.get("tools") or []
        if self.sel is None or self.sel >= len(tools):
            return super().keyPressEvent(e)
        t = tools[self.sel]
        k = e.key()
        step = 5.0 if e.modifiers() & Qt.ShiftModifier else 0.5
        if k == Qt.Key_R:
            t["rot"] = (float(t.get("rot") or 0) + (-90 if e.modifiers() & Qt.ShiftModifier else 90)) % 360
        elif k == Qt.Key_M:
            t["mirror"] = not t.get("mirror")
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            tools.pop(self.sel)
            self.sel = None
            self.selected.emit(None)
        elif k == Qt.Key_Left:
            t["x"] -= step
        elif k == Qt.Key_Right:
            t["x"] += step
        elif k == Qt.Key_Up:
            t["y"] += step
        elif k == Qt.Key_Down:
            t["y"] -= step
        else:
            return super().keyPressEvent(e)
        self.changed.emit()


class TrayEditor(QDialog):
    def __init__(self, host, doc, b, holder=None):
        """holder: for a holder of shaped pockets in a tool box insert, a function (bin) -> (height, stick-up)
        in mm; the tray then has no walls of its own and the heights shown are the holder's."""
        super().__init__(host)
        self.host = host
        self.holder = holder
        self.setWindowTitle(("Shaped pockets: %s" if holder else "Tool tray: %s") %
                            (b.get("label") or M.dims(doc.d, b["w"], b["d"])))
        self.wdoc = M.Doc(copy.deepcopy(doc.d))
        self.b = self.wdoc.find(b["id"], doc.level_of(b)) or copy.deepcopy(b)
        if not self.b.get("tray"):
            self.b["tray"] = dict(TT.TRAY_DEFAULTS)
        self.b.setdefault("tools", [])
        self.problems = []
        self.result = None
        self.resize(1240, 780)
        root = QHBoxLayout(self)
        # left: the library
        left = QVBoxLayout()
        lt = QLabel("My tools")
        lt.setStyleSheet("font-weight:600")
        left.addWidget(lt)
        self.lib = QListWidget()
        self.lib.setToolTip("Your saved tool shapes. Double-click one, or select it and press Add to bin.")
        self.lib.setIconSize(QSize(56, 30))
        self.lib.itemDoubleClicked.connect(lambda it: self._add(it.data(Qt.UserRole)))
        self.lib.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lib.customContextMenuRequested.connect(self._lib_menu)
        left.addWidget(self.lib, 1)
        addb = QPushButton("Add to bin")
        addb.setObjectName("Primary")
        addb.clicked.connect(lambda: self._add(self.lib.currentItem().data(Qt.UserRole)) if self.lib.currentItem() else None)
        left.addWidget(addb)
        new = QPushButton("New tool…")
        m = QMenu(new)
        m.addAction("From a 3D scan…", lambda: self._new("scan"))
        m.addAction("From photos…", lambda: self._new("photo"))
        m.addAction("From measurements…", lambda: self._new("template"))
        new.setMenu(m)
        left.addWidget(new)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(230)
        root.addWidget(lw)
        # centre: the bin
        mid = QVBoxLayout()
        self.canvas = TrayCanvas(self)
        self.canvas.changed.connect(self._changed)
        self.canvas.selected.connect(lambda _: self._side())
        mid.addWidget(self.canvas, 1)
        bar = QHBoxLayout()
        ar = QPushButton("Arrange")
        ar.setToolTip("Pack the tools in rows with even gaps")
        ar.clicked.connect(self._arrange)
        fit = QPushButton("Size the bin to the tools")
        fit.setToolTip("Shrink or grow the bin to fit the tools where you've put them now. Turn or move tools "
                       "closer together first to get a smaller bin.")
        fit.clicked.connect(self._fit)
        svg = QPushButton("Export SVG…")
        svg.setToolTip("The pocket outlines, for Fusion 360 or a laser cutter")
        svg.clicked.connect(self._svg)
        bar.addWidget(ar)
        bar.addWidget(fit)
        bar.addWidget(svg)
        bar.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Apply")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._apply)
        bar.addWidget(cancel)
        bar.addWidget(ok)
        mid.addLayout(bar)
        root.addLayout(mid, 1)
        # right: settings
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFixedWidth(360)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.side_scroll)
        self._fill_lib()
        self.recheck()
        self._side()

    # ---------------------------------------------------------- library
    def _fill_lib(self):
        self.lib.clear()
        tools = TL.load_all()
        seen = {s["id"] for s in tools}
        # tools this layout uses that aren't in the library (a file from another PC) are offered too; a tool
        # deleted from My tools that nothing here uses any more isn't
        used = {t.get("ref") for bb in self.wdoc.all_bins() + [self.b] for t in bb.get("tools") or []}
        for s in (self.wdoc.d.get("tools") or {}).values():
            if s["id"] not in seen and s["id"] in used:
                tools.append(dict(s, _layout_only=True))
        cat = None
        for s in tools:
            if s.get("category") != cat:
                cat = s.get("category")
                hd = QListWidgetItem(cat or "Other")
                hd.setFlags(Qt.NoItemFlags)
                f = hd.font()
                f.setBold(True)
                hd.setFont(f)
                self.lib.addItem(hd)
            it = QListWidgetItem(thumb_icon(s), "%s\n%s" % (s.get("name") or "Tool", TL.describe(s, self.wdoc.d)))
            it.setData(Qt.UserRole, s)
            it.setToolTip(TL.describe(s, self.wdoc.d) + (
                "\nOnly in this layout (not saved in My tools)" if s.get("_layout_only") else
                "\nRight-click to delete it from My tools"))
            self.lib.addItem(it)
        if not tools:
            it = QListWidgetItem("No tools yet. Use New tool… to add one.")
            it.setFlags(Qt.NoItemFlags)
            self.lib.addItem(it)

    def _lib_menu(self, pos):
        it = self.lib.itemAt(pos)
        s = it.data(Qt.UserRole) if it is not None else None
        if not s or s.get("_layout_only"):
            return
        m = QMenu(self)
        m.addAction("Add to bin", lambda: self._add(s))
        m.addSeparator()
        m.addAction("Delete from My tools…", lambda: self._delete_saved(s))
        m.exec(self.lib.viewport().mapToGlobal(pos))

    def _delete_saved(self, s, ask=True):
        """Delete a saved tool from My tools (its .bintool file). Pockets already using it keep their shape."""
        name = s.get("name") or "this tool"
        if ask and QMessageBox.question(
                self, "Delete tool",
                "Delete %s from My tools?\n\nIt's removed from every layout's tool list. Pockets already using "
                "it keep their shape. This can't be undone." % name,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            TL.delete(s["id"])
        except OSError as e:
            QMessageBox.warning(self, "Delete tool", "Couldn't delete %s:\n%s" % (name, e))
            return
        self._fill_lib()
        lib = getattr(self.host, "library", None)
        if lib is not None:
            try:
                lib.rebuild()
            except Exception:
                traceback.print_exc()

    def _new(self, kind):
        from .tool_maker import PhotoToolDialog, ScanToolDialog, TemplateToolDialog
        dlg = {"scan": ScanToolDialog, "photo": PhotoToolDialog, "template": TemplateToolDialog}[kind](self.host, self.wdoc)
        if dlg.exec() and dlg.saved:
            self._fill_lib()
            for s in dlg.saved:
                self._add(s, quiet=True)
            self._changed()

    def _add(self, shape, quiet=False):
        if not shape:
            return
        sh = {k: v for k, v in shape.items() if not k.startswith("_")}
        t = TT.add_tool(self.wdoc, self.b, sh)
        # put it somewhere free if the middle is taken
        if len(self.b["tools"]) > 1:
            self._place_free(t)
        self.canvas.sel = len(self.b["tools"]) - 1
        if not quiet:
            self._changed()

    def _place_free(self, t):
        TT.place_free(self.wdoc, self.b, t)

    # ---------------------------------------------------------- actions
    def _changed(self):
        self.recheck()
        self.canvas.update()
        self._side()

    def recheck(self, fast=False):
        try:
            self.problems = TT.problems(self.wdoc, self.b)
        except Exception as e:
            traceback.print_exc()
            self.problems = [("Couldn't check the tray: %s" % e, None)]
        if not fast and hasattr(self, "_prob_lbl"):
            self._fill_problems()

    def _arrange(self):
        ok, need = TT.arrange(self.wdoc, self.b)
        if not ok:
            d = self.wdoc.d
            r = QMessageBox.question(self, "Tools don't fit",
                                     "The tools need a bin about %s %s. Make the bin that big?" %
                                     (M.dims(d, need[0], need[1]), M.unit_label(d)))
            if r == QMessageBox.Yes:
                TT.size_to_tools(self.wdoc, self.b)
        self._changed()

    def _set_size(self, key, v, units=False):
        """Width or depth typed in: the pockets stay put relative to the middle of the bin."""
        if not v:
            return
        if units:
            n = int(v)
            pitch = TT.cell_pitch(self.b) or M.GF
            if n > 30:
                if self.b["kind"] == "gf":
                    QMessageBox.information(self, "Bin size", "Width and depth here are in 42 mm Gridfinity units. "
                                            "Type 3 for a bin 3 units (125.5 mm) across.")
                else:
                    QMessageBox.information(self, "Holder size", "Width and depth here are in %g mm cells of the "
                                            "plate. Type 3 for a holder 3 cells (%g mm) across." %
                                            (pitch, 3 * pitch - M.GFGAP))
                return
            val = max(1, n) * pitch - M.GFGAP
        else:
            val = max(20.0, float(v))
        TT.resize(self.b, **{key: val})

    def _fit(self):
        if not self.b.get("tools"):
            return
        TT.size_to_tools(self.wdoc, self.b)
        self._changed()

    def _svg(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export pocket outlines", (self.b.get("label") or "tool tray") + ".svg",
                                              "SVG (*.svg)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(TT.svg(self.wdoc, self.b))

    def _cord_rows(self, sec, doc, d, b, t, o, edit):
        """Cord storage for the selected tool: none, its own well, or the shared bay."""
        c = TT.cord(doc, t)
        mode = QComboBox()
        for k, lab in TT.CORD_MODES:
            mode.addItem(lab, k)
        mode.setCurrentIndex([k for k, _ in TT.CORD_MODES].index(c["cord"]))
        mode.setToolTip("Where this tool's cord goes. Own cord well: a round, deep pocket beside the tool, joined "
                        "by a channel where the cord leaves it. Shared cord bay: one long well along an edge of the "
                        "bin for the cords of several tools. Wrap it round the tool: the tool's pocket sits lower, "
                        "in a wider, shallower space the cord winds round the tool in, and the outer walls stay "
                        "full height.")

        def set_mode(_=0):
            new = mode.currentData()
            t.update(cord=new)
            # the first time a tool gets a cord, ask where it comes out
            if new != "none" and TT.cord(doc, t).get("cordAt") is None and o is not None:
                self._setup_cord(t, o[0])
            self._changed()
        mode.currentIndexChanged.connect(set_mode)
        sec.add("Cord", mode)
        if c["cord"] == "none":
            return
        pre = QComboBox()
        for k, lab, _, _ in TT.CORD_PRESETS:
            pre.addItem(lab, k)
        pre.addItem("Custom length and thickness", None)
        cur = TT.preset_of(c)
        pre.setCurrentIndex([k for k, _, _, _ in TT.CORD_PRESETS].index(cur) if cur else len(TT.CORD_PRESETS))

        def pick(_=0):
            k = pre.currentData()
            for kk, _, L, dia in TT.CORD_PRESETS:
                if kk == k:
                    t.update(cordLen=L, cordDia=dia)
            self._changed()
        pre.currentIndexChanged.connect(pick)
        sec.add("Cord size", pre)
        ln = LenEdit(doc, c["cordLen"])
        ln.setToolTip("The cord's length from the tool to the end of the plug. You can type feet: 6 ft")
        ln.committed.connect(edit(lambda v: t.update(cordLen=v)))
        sec.add("Length", ln)
        dia = LenEdit(doc, c["cordDia"])
        dia.setToolTip("How thick the cord is, measured across")
        dia.committed.connect(edit(lambda v: t.update(cordDia=v)))
        sec.add("Thickness", dia)
        if o is not None:
            again = QPushButton("Set up the cord…")
            again.setToolTip("Answer the cord questions again: where it comes out, where it goes, how big")
            again.clicked.connect(lambda _=False: (self._setup_cord(t, o[0]), self._changed()))
            sec.add(None, again)
            at = QPushButton("Cord leaves the %s%s…" % (TT.exit_side(o[0], c), "" if c.get("cordAt") else
                                                         " (middle)"))
            at.setToolTip("Click the spot on the tool's outline where its power cord comes out. The channel to "
                          "the cord's storage starts there.")
            at.clicked.connect(lambda _=False: (self._pick_exit(t, o[0]), self._changed()))
            sec.add("Where it comes out", at)
        if c["cord"] == "well":
            pl = QComboBox()
            for k, lab in TT.CORD_PLACES:
                pl.addItem(lab, k)
            pl.setCurrentIndex([k for k, _ in TT.CORD_PLACES].index(c["cordPlace"]))
            pl.currentIndexChanged.connect(lambda _=0: (t.update(cordPlace=pl.currentData()), self._changed()))
            sec.add("Well goes", pl)
            auto = TT.well_size(doc, b, t, dict(c, cordWellD=None, cordWellDepth=None), o)
            wd = LenEdit(doc, t.get("cordWellD"), placeholder_mm=round(auto[0], 1))
            wd.setToolTip("How wide the cord well is. Leave it blank to size it to the cord.")
            wd.committed.connect(edit(lambda v: t.update(cordWellD=v)))
            sec.add("Well across", wd)
            wdp = LenEdit(doc, t.get("cordWellDepth"), placeholder_mm=round(auto[1], 1))
            wdp.setToolTip("How deep the cord well is. Leave it blank for PackIT's choice.")
            wdp.committed.connect(edit(lambda v: t.update(cordWellDepth=v)))
            sec.add("Well depth", wdp)
            sec.note("A coiled cord takes about %s times its own volume, so this cord needs about %s across "
                     "and %s deep. The well has a finger scoop on its rim." % (
                         ("%g" % TT.COIL), M.with_unit(d, auto[0]), M.with_unit(d, auto[1])))
        elif c["cord"] == "wrap":
            auto = TT.wrap_size(doc, b, t, dict(c, cordWrapW=None, cordWrapDepth=None), o)
            ww = LenEdit(doc, t.get("cordWrapW"), placeholder_mm=round(auto[0], 1))
            ww.setToolTip("How far the space reaches out from the tool's pocket, all round. Leave it blank to size "
                          "it to the cord.")
            ww.committed.connect(edit(lambda v: t.update(cordWrapW=v)))
            sec.add("Space round it", ww)
            wd = LenEdit(doc, t.get("cordWrapDepth"), placeholder_mm=round(auto[1], 1))
            wd.setToolTip("How much lower the tool's pocket sits, which is how deep the space for the cord is. "
                          "Leave it blank for PackIT's choice.")
            wd.committed.connect(edit(lambda v: t.update(cordWrapDepth=v)))
            sec.add("Pocket lowered by", wd)
            W, h = TT.wrap_size(doc, b, t, c, o)
            sec.note("The tool's pocket sits %s lower, in a space %s wider all round, so the cord winds round the "
                     "tool. The outer walls stay the same height. A notch where the cord leaves lets it come out "
                     "of the pocket." % (M.with_unit(d, h), M.with_unit(d, W)))
            if o is not None and float(o[0]["size"][2]) - o[2] < h - 0.5:
                sec.note("The tool doesn't reach the top of that space, so the cord would sit on top of the tool. "
                         "Lower the pocket less, or let the tool sink in less.", True)
        else:
            sec.note("The cord runs in a channel to the shared cord bay. Choose the bay's edge under The bin.")
        sh = o[0] if o else None
        if sh is not None:
            keep = QPushButton("Use these cord settings whenever I add this tool")
            keep.setToolTip("Saves the cord settings with the tool in My tools, so the next holder or tray it goes "
                            "into gets them too")
            keep.clicked.connect(lambda _=False: self._keep_cord(sh, c))
            sec.add(None, keep)

    def _keep_cord(self, sh, c):
        dfl = dict(sh.get("defaults") or {})
        dfl.update({k: c[k] for k in ("cord", "cordLen", "cordDia", "cordEnd", "cordPlace")})
        dfl.update({k: c.get(k) for k in ("cordAt", "cordWrapW", "cordWrapDepth", "cordWellD", "cordWellDepth")})
        if dfl.get("cordAt") is not None:
            dfl["cordAt"] = [float(dfl["cordAt"][0]), float(dfl["cordAt"][1])]
        new = dict(sh, defaults=dfl)
        tools = self.wdoc.d.setdefault("tools", {})
        tools[sh["id"]] = copy.deepcopy(new)
        if TL.find(sh["id"]) is not None:
            try:
                TL.save({k: v for k, v in new.items() if not k.startswith("_")})
            except Exception:
                traceback.print_exc()
            self._fill_lib()
        self._changed()

    def _setup_cord(self, t, sh):
        """Ask the three cord questions (where it comes out, where it goes, how big) for a placed tool."""
        from .cord_dialog import CordSetupDialog
        dlg = CordSetupDialog(self, sh, TT.cord(self.wdoc, t), self.wdoc.d.get("units", "mm"))
        if dlg.exec() and dlg.result is not None:
            t.update(dlg.result)
            return True
        return False

    def _pick_exit(self, t, sh, ask=False):
        """Ask where the tool's cord comes out (a click on its outline). ask: the tool has just been given a
        cord, so say why we're asking."""
        from .cord_dialog import CordExitDialog
        dlg = CordExitDialog(self, sh, TT.cord(self.wdoc, t))
        if ask:
            dlg.setWindowTitle("New cord: where does it come out?")
        if dlg.exec() and dlg.result is not None:
            t["cordAt"] = [float(dlg.result[0]), float(dlg.result[1])]
            return True
        return False

    def _edit_cutout(self, sh):
        from .cutout_editor import CutoutEditor
        in_lib = TL.find(sh["id"]) is not None
        dlg = CutoutEditor(self, self.wdoc, sh,
                           note="Changes here apply to every pocket for %s in this %s%s." % (
                               sh.get("name") or "this tool", "holder" if self.holder else "layout",
                               ", and to the tool in My tools" if in_lib else ""))
        if not dlg.exec() or dlg.result is None:
            return
        new = dlg.result
        TT.replace_shape(self.wdoc, new, bins=[self.b] + [bb for bb in self.wdoc.all_bins() if bb is not self.b])
        if in_lib:
            try:
                TL.save({k: v for k, v in new.items() if not k.startswith("_")})
            except Exception:
                traceback.print_exc()
            self._fill_lib()
        self._changed()

    def _apply(self):
        self.result = (copy.deepcopy(self.b), copy.deepcopy(self.wdoc.d.get("tools") or {}))
        self.accept()

    # ---------------------------------------------------------- right panel
    def _heights(self, doc, d, b):
        if self.holder:
            hh, up = self.holder(b)
            if TT.settings(b).get("holderWalls") == "stack":
                return ("Holder: %s tall. Its rim reaches past the tallest tool, so another holder or bin can sit "
                        "on top." % M.with_unit(d, hh))
            return ("Holder: %s tall, so every pocket fits with a floor under it.\nThe tallest tool sticks up %s "
                    "above it." % (M.with_unit(d, hh), M.with_unit(d, up)))
        n = TT.numbers(doc, b)
        lines = ["Walls: %s%s" % (M.with_unit(d, n["H"]), (" (%d × 7 mm units)" % n["gf_units_h"]) if n["gf_units_h"] else ""),
                 "Insert surface: %s from the bottom" % M.with_unit(d, n["insert"])]
        if n["stacking"]:
            lines.append("A bin stacked on top rests at %s; the tallest tool reaches %s." % (
                M.with_unit(d, n["seat"]), M.with_unit(d, n["need"] - TT.TOP_ROOM)))
        else:
            lines.append("Nothing stacks on this bin; the tools stick up above it.")
        lh = self.host.doc.level_height(self.host.doc.level_of(self.host.doc.find(b["id"]) or b)) \
            if self.host.doc.find(b["id"]) else None
        if lh and n["H"] > lh + 1e-6:
            lines.append("That's taller than the level (%s). Raise the drawer height or lower the tools." %
                         M.with_unit(d, lh))
        return "\n".join(lines)

    def _fill_problems(self):
        if self.problems:
            self._prob_lbl.setText("\n".join("• " + m for m, _ in self.problems))
            self._prob_lbl.setStyleSheet("color:%s" % C["bad"])
        else:
            msg = "Everything fits. Pockets are at least %s apart." % M.with_unit(self.wdoc.d, TT.MIN_WEB)
            try:
                small = TT.smaller_fit(self.wdoc, self.b)
            except Exception:
                small = None
            pitch = TT.cell_pitch(self.b)
            if small:
                d = self.wdoc.d
                if pitch:
                    u, v = (round((x + M.GFGAP) / pitch) for x in small)
                    msg += " As they're placed now, they'd fit a %d × %d %s. Press Size the bin to the tools." % (
                        u, v, "holder" if self.holder else "bin")
                else:
                    msg += " As they're placed now, they'd fit %s %s. Press Size the bin to the tools." % (
                        M.dims(d, small[0], small[1]), M.unit_label(d))
            elif pitch:
                try:
                    tight = TT.cell_squeeze(self.wdoc, self.b)
                except Exception:
                    tight = []
                for axis, n, over in tight:
                    msg += (" The tools need %s more %s than %d cells give; turn or move them closer, or lower a "
                            "clearance, and it can be %d cells %s." % (
                                M.with_unit(self.wdoc.d, over), "width" if axis == "w" else "depth", n - 1, n - 1,
                                "wide" if axis == "w" else "deep"))
            self._prob_lbl.setText(msg)
            self._prob_lbl.setStyleSheet("color:%s" % C["ink2"])

    def _lower_rows(self, sec, doc, d, b, t, o, edit):
        """Sit a tool lower, with the top cut down round it: saves the plastic under a shallow tool that shares a
        holder with a deep one."""
        c = TT.cord(doc, t)
        wraps = c["cord"] == "wrap"
        low = LenEdit(doc, t.get("lower") if not wraps else None, placeholder_mm=0.0)
        low.setEnabled(not wraps)
        low.setToolTip("Sit this tool's pocket lower than the rest, so there's less solid plastic under it. Leave "
                       "it blank to keep it where it is.")
        low.committed.connect(edit(lambda v: t.update(lower=v or None)))
        sec.add("Lower it by", low)
        if wraps:
            sec.note("Its cord wraps round it, which already sets how low it sits (Pocket lowered by, under Cord).")
            return
        drop = TT.lowered(t, c)
        wid = LenEdit(doc, t.get("lowerW"), placeholder_mm=TT.LOWER_W)
        wid.setEnabled(drop > 0)
        wid.setToolTip("How far the top is cut down round the lowered tool, all round, so your fingers can reach "
                       "it. Type 0 for just a deeper pocket.")
        wid.committed.connect(edit(lambda v: t.update(lowerW=v)))
        sec.add("Cut down round it", wid)
        if drop > 0:
            W = TT.lower_width(t)
            if W > 0:
                sec.note("The pocket sits %s lower, and the top is cut down %s all round it to the same depth. The "
                         "outer walls stay the same height." % (M.with_unit(d, drop), M.with_unit(d, W)))
            else:
                sec.note("The pocket sits %s lower, with straight sides down to it." % M.with_unit(d, drop))

    def _side(self):
        doc, d, b = self.wdoc, self.wdoc.d, self.b
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 4, 8, 8)
        tools = b.get("tools") or []
        i = self.canvas.sel if self.canvas.sel is not None and self.canvas.sel < len(tools) else None
        st = TT.settings(b)

        def edit(fn):
            def go(v):
                if v == "bad":
                    return
                fn(v)
                self._changed()
            return go

        if i is not None:
            t = tools[i]
            o = TT.tool_opts(doc, b, t)
            sh = o[0] if o else None
            sec = Section("Selected tool", key="tray-tool")
            nm = QLabel(sh.get("name") if sh else "Missing tool")
            nm.setStyleSheet("font-weight:600")
            sec.add(None, nm)
            if sh:
                sec.note(TL.describe(sh, d))
                rot = LenEdit(doc, t.get("rot") or 0, unit="°", integer=True)
                rot.committed.connect(edit(lambda v: t.update(rot=float(v or 0) % 360)))
                sec.add("Turn", rot)
                mir = QCheckBox("Mirror (left-handed copy)")
                mir.setChecked(bool(t.get("mirror")))
                mir.toggled.connect(edit(lambda v: t.update(mirror=bool(v))))
                sec.add(None, mir)
                sink = LenEdit(doc, t.get("sink"), placeholder_mm=o[2])
                sink.setEnabled(st["tops"] != "level")
                sink.committed.connect(edit(lambda v: t.update(sink=v)))
                sec.add("Sinks in by", sink)
                sec.note("It sticks up %s above the insert." % M.with_unit(d, TT.tool_up(doc, b, t, o)))
                clr = LenEdit(doc, t.get("clearance"), placeholder_mm=o[1])
                clr.committed.connect(edit(lambda v: t.update(clearance=v)))
                sec.add("Clearance", clr)
                g = QComboBox()
                for k, lab in TS.GRABS:
                    g.addItem(lab, k)
                g.setCurrentIndex([k for k, _ in TS.GRABS].index(o[3]) if o[3] in dict(TS.GRABS) else 0)
                g.currentIndexChanged.connect(lambda _=0: (t.update(grab=g.currentData()), self._changed()))
                sec.add("Finger room", g)
                self._lower_rows(sec, doc, d, b, t, o, edit)
                share = TS.open_bottom_share(sh) if TS.floor_mode(sh) == "scan" else 0.0
                if share > 0.99:
                    sec.note("The scan of this tool is open at the bottom, so its pocket goes straight down to "
                             "its floor.")
                elif share > 0.01:
                    sec.note("The scan has no underside under %d%% of this tool, so the pocket goes straight down "
                             "to its floor there." % round(share * 100))
                self._cord_rows(sec, doc, d, b, t, o, edit)
                cut = QPushButton("Edit cutout…" + ("  (edited)" if TS.is_edited(sh) else ""))
                cut.setToolTip("Fill gaps in the outline, smooth or straighten it, paint out stray bits of scan, "
                               "and choose how the pocket floor follows the tool's underside")
                cut.clicked.connect(lambda _=False, sh=sh: self._edit_cutout(sh))
                sec.add(None, cut)
            row = QHBoxLayout()
            for txt, fn in (("Turn 90°", lambda: t.update(rot=(float(t.get("rot") or 0) + 90) % 360)),
                            ("Copy", lambda: tools.append(dict(copy.deepcopy(t), x=t["x"] + 5, y=t["y"] - 5))),
                            ("Remove", lambda: (tools.pop(i), setattr(self.canvas, "sel", None)))):
                pb = QPushButton(txt)
                if txt == "Remove":
                    pb.setObjectName("Danger")
                pb.clicked.connect(lambda _=False, fn=fn: (fn(), self._changed()))
                row.addWidget(pb)
            w = QWidget()
            w.setLayout(row)
            sec.add(None, w)
            lay.addWidget(sec)

        sec = Section("The holder" if self.holder else "The bin", key="tray-bin")
        pitch = TT.cell_pitch(b)
        if pitch:
            u, v = TT.cells_for(b["w"], pitch), TT.cells_for(b["d"], pitch)
            if b["kind"] == "gf":
                sec.note("Gridfinity %d × %d units (%s %s)" % (u, v, M.dims(d, b["w"], b["d"]), M.unit_label(d)))
            else:
                sec.note("%d × %d cells of the plate (%s %s). The plate rounds holders up to whole cells, so this "
                         "is the size it prints." % (u, v, M.dims(d, b["w"], b["d"]), M.unit_label(d)))
            row = QHBoxLayout()
            for lab, key, val in (("Width", "w", u), ("Depth", "d", v)):
                e = LenEdit(doc, val, unit="u", integer=True)
                e.setToolTip("In 42 mm Gridfinity units: type 3 for a bin 3 units across" if b["kind"] == "gf" else
                             "In %g mm cells of the plate: type 3 for a holder 3 cells across" % pitch)
                e.committed.connect(edit(lambda n, key=key: self._set_size(key, n, units=True)))
                row.addWidget(QLabel(lab))
                row.addWidget(e)
            w = QWidget()
            w.setLayout(row)
            sec.add(None, w)
        else:
            row = QHBoxLayout()
            for lab, key in (("Width", "w"), ("Depth", "d")):
                e = LenEdit(doc, b[key])
                e.committed.connect(edit(lambda v, key=key: self._set_size(key, v)))
                row.addWidget(QLabel(lab))
                row.addWidget(e)
            w = QWidget()
            w.setLayout(row)
            sec.add(None, w)
        wm = QComboBox() if not self.holder else None
        for k, lab in (TT.WALL_MODES if wm is not None else []):
            wm.addItem(lab, k)
        if wm is not None:
            wm.setCurrentIndex([k for k, _ in TT.WALL_MODES].index(st["walls"]))
            wm.currentIndexChanged.connect(lambda _=0: (b["tray"].update(walls=wm.currentData()), self._changed()))
            sec.add("Outer walls", wm)
        if self.holder:
            hw = QComboBox()
            for k, lab in TT.HOLDER_WALLS:
                hw.addItem(lab, k)
            hw.setCurrentIndex(1 if st.get("holderWalls") == "stack" else 0)
            hw.setToolTip("A rim round the holder that reaches past the tallest tool, so another holder or bin can "
                          "sit on top. On a Gridfinity plate the rim has a stacking lip, so Gridfinity bins lock on.")
            hw.currentIndexChanged.connect(
                lambda _=0: (b["tray"].update(holderWalls=hw.currentData()), self._changed()))
            sec.add("Outer walls", hw)
        if wm is not None and st["walls"] == "custom":
            wh = LenEdit(doc, st.get("wallH"), placeholder_mm=TT.height(doc, b))
            wh.committed.connect(edit(lambda v: b["tray"].update(wallH=v)))
            sec.add("Wall height", wh)
        tp = QComboBox()
        for k, lab in TT.TOPS:
            tp.addItem(lab, k)
        tp.setCurrentIndex([k for k, _ in TT.TOPS].index(st["tops"]))
        tp.currentIndexChanged.connect(lambda _=0: (b["tray"].update(tops=tp.currentData()), self._changed()))
        sec.add("Tool tops", tp)
        if st["tops"] == "level":
            pr = LenEdit(doc, st.get("protrude"), placeholder_mm=TT.level_protrude(doc, b))
            pr.committed.connect(edit(lambda v: b["tray"].update(protrude=v)))
            sec.add("Stick up by", pr)
        chn = QComboBox()
        for k, lab in TT.CHANNELS:
            chn.addItem(lab, k)
        chn.setCurrentIndex([k for k, _ in TT.CHANNELS].index(st["channel"]))
        chn.currentIndexChanged.connect(lambda _=0: (b["tray"].update(channel=chn.currentData()), self._changed()))
        sec.add("Finger channel", chn)
        if st["channel"] in ("x", "y"):
            cp = LenEdit(doc, st.get("channelPos"), placeholder_mm=(b["d"] if st["channel"] == "x" else b["w"]) / 2)
            cp.committed.connect(edit(lambda v: b["tray"].update(channelPos=v)))
            sec.add("Centre at", cp)
            cw = LenEdit(doc, st.get("channelW") or 22.0)
            cw.setToolTip("How wide the finger channel is")
            cw.committed.connect(edit(lambda v: b["tray"].update(channelW=v or 22.0)))
            sec.add("Width", cw)
            sec.note("A trough across the bin, down to the floor, so fingers can get under the tools.")
        bs = TT.bay_size(doc, b)
        if bs:
            be = QComboBox()
            for k, lab in TT.BAY_EDGES:
                be.addItem(lab, k)
            be.setCurrentIndex([k for k, _ in TT.BAY_EDGES].index(st["bayEdge"]) if st["bayEdge"] in
                               dict(TT.BAY_EDGES) else 0)
            be.setToolTip("The edge of the bin the shared cord bay runs along")
            be.currentIndexChanged.connect(lambda _=0: (b["tray"].update(bayEdge=be.currentData()), self._changed()))
            sec.add("Cord bay along", be)
            st_auto = dict(st, bayW=None, bayDepth=None)
            auto = TT.bay_size(doc, dict(b, tray=st_auto))
            bw = LenEdit(doc, st.get("bayW"), placeholder_mm=round(auto[0], 1))
            bw.setToolTip("How far the cord bay reaches in from the edge. Leave it blank to size it to the cords.")
            bw.committed.connect(edit(lambda v: b["tray"].update(bayW=v)))
            sec.add("Bay width", bw)
            bd = LenEdit(doc, st.get("bayDepth"), placeholder_mm=round(auto[1], 1))
            bd.setToolTip("How deep the cord bay is. Leave it blank for PackIT's choice.")
            bd.committed.connect(edit(lambda v: b["tray"].update(bayDepth=v)))
            sec.add("Bay depth", bd)
            n = len(TT.bay_tools(doc, b))
            sec.note("One bay holds the cords of %d tool%s. Each tool's cord runs to it in a channel." %
                     (n, "" if n == 1 else "s"))
        lay.addWidget(sec)

        sec = Section("Heights", key="tray-heights")
        try:
            sec.note(self._heights(doc, d, b))
        except Exception as e:
            traceback.print_exc()
            sec.note(str(e), True)
        lay.addWidget(sec)

        sec = Section("Checks", key="tray-checks")
        self._prob_lbl = QLabel()
        self._prob_lbl.setWordWrap(True)
        sec.add(None, self._prob_lbl)
        self._fill_problems()
        lay.addWidget(sec)
        lay.addStretch(1)
        for cb in body.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        body.setMaximumWidth(340)
        swap_scroll(self.side_scroll, body)
