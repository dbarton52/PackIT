"""The bin library on the left: sizes and tools you drag onto the drawer."""

import copy
from PySide6.QtCore import Qt, QPoint, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QCursor
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QToolButton, QVBoxLayout, QWidget, QGridLayout)

from PySide6.QtWidgets import QMenu

from .. import model as M
from .. import tooltray as TT
from . import tool_library as TL
from .theme import C, KIND_COLORS, icon, app_font
from .widgets import swap_scroll


class Footprint(QWidget):
    def __init__(self, w, d, kind, tool=None, parent=None):
        super().__init__(parent)
        self.w, self.d, self.kind, self.tool = w, d, kind, tool
        self.setFixedSize(38, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.tool:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["mat"]))
            p.drawRoundedRect(QRectF(2, 1, 34, 32), 5, 5)
            icon(self.tool, C["matInk"], 20).paint(p, 9, 7, 20, 20)
            return
        s = 26 / max(self.w, self.d, 1)
        w, d = max(6, self.w * s), max(6, self.d * s)
        p.setPen(QPen(QColor("#56635b"), 1.5))
        p.setBrush(QColor(KIND_COLORS.get(self.kind, "#f1ebde")))
        p.drawRoundedRect(QRectF((38 - w) / 2, (34 - d) / 2, w, d), 2, 2)


class LibItem(QFrame):
    """One draggable row. Dragging is driven here (mouse grabbed) and forwarded to the plate,
    so R can turn the bin while it's being dragged."""

    def __init__(self, panel, title, sub, spec, icon_name=None, removable=None, shape=None):
        super().__init__()
        self.panel, self.spec, self.shape = panel, spec, shape
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("LibItem")
        self.setStyleSheet("QFrame#LibItem{border:1px solid transparent;border-radius:5px;background:transparent}"
                           "QFrame#LibItem:hover{background:#ffffff;border-color:%s}" % C["line"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(10)
        if shape is not None:
            lay.addWidget(TL.ToolThumb(shape))
        else:
            lay.addWidget(Footprint(spec.get("w", 10), spec.get("d", 10), spec.get("kind", "fixed"), icon_name))
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(title)
        t.setStyleSheet("font-weight:500")
        col.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("Hint")
            s.setWordWrap(True)
            col.addWidget(s)
        lay.addLayout(col, 1)
        if removable is not None:
            x = QToolButton()
            x.setIcon(icon("x", C["ink3"]))
            x.setToolTip("Remove this custom size")
            x.setCursor(Qt.ArrowCursor)
            x.clicked.connect(removable)
            lay.addWidget(x)
        self._press = None
        self._dragging = False
        self.setToolTip("Drag onto the drawer. Press R while dragging to turn it 90°.")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPosition().toPoint()

    def contextMenuEvent(self, e):
        if self.shape is None:
            return
        h = self.panel.host
        m = QMenu(self)
        m.addAction("Rename…", lambda: h.rename_tool(self.shape))
        m.addAction("Edit cutout…", lambda: h.edit_tool_cutout(self.shape))
        m.addAction("Export outline as SVG…", lambda: h.export_tool(self.shape, "svg"))
        m.addAction("Export tool file…", lambda: h.export_tool(self.shape, "bintool"))
        m.addSeparator()
        m.addAction("Delete", lambda: h.delete_tool(self.shape))
        m.exec(e.globalPos())

    def mouseMoveEvent(self, e):
        g = e.globalPosition().toPoint()
        if self._press is not None and not self._dragging and (g - self._press).manhattanLength() > 4:
            self._dragging = True
            self.grabMouse(Qt.ClosedHandCursor)
            self.grabKeyboard()
            if self.shape is not None:
                # sized when dragged, so it follows the current wall settings
                self.spec = self.panel.host.tray_spec_for({k: v for k, v in self.shape.items()
                                                           if not k.startswith("_")})
            self.panel.dragStarted.emit(dict(self.spec))
        if self._dragging:
            self.panel.dragMoved.emit(g)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self.releaseMouse()
            self.releaseKeyboard()
            self.panel.dragDropped.emit(e.globalPosition().toPoint())
        self._press, self._dragging = None, False

    def keyPressEvent(self, e):
        if self._dragging:
            if e.key() == Qt.Key_R:
                self.panel.dragRotate.emit()
                self.panel.dragMoved.emit(QCursor.pos())
            elif e.key() == Qt.Key_Escape:
                self.releaseMouse()
                self.releaseKeyboard()
                self._press, self._dragging = None, False
                self.panel.dragCancelled.emit()
            return
        super().keyPressEvent(e)


class LibraryPanel(QWidget):
    dragStarted = Signal(dict)
    dragMoved = Signal(QPoint)
    dragDropped = Signal(QPoint)
    dragRotate = Signal()
    dragCancelled = Signal()
    customAdded = Signal(dict)
    customRemoved = Signal(int)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("SideLeft")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(258)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = QHBoxLayout()
        t = QLabel("Bins")
        t.setObjectName("PanelTitle")
        h = QLabel("drag onto the drawer")
        h.setObjectName("Hint")
        h.setStyleSheet("padding:10px 12px 4px 0")
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(h)
        outer.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        self.rebuild()

    def _group(self, lay, title):
        l = QLabel(title)
        l.setObjectName("GroupTitle")
        lay.addWidget(l)

    def rebuild(self):
        doc = self.host.doc
        u = M.unit_label(doc.d)
        body = QWidget()
        body.setObjectName("Side")
        body.setAttribute(Qt.WA_StyledBackground)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 0, 8, 12)
        lay.setSpacing(1)

        def fits(w, d, kind):
            f = doc.fit_count(w, d, kind)
            return ("%d × %d fit" % f) if f else "too big for this level"

        self._group(lay, "Fit to a gap")
        lay.addWidget(LibItem(self, "Fill-in bin", "Sizes itself to the empty space", {"tool": "fill"}, "fill"))
        lay.addWidget(LibItem(self, "Filler block", "Solid spacer for small gaps", {"tool": "filler"}, "fillall"))

        self._group(lay, "Flat bins")
        if doc.d["units"] == "in":
            sizes = [(w * M.IN, d * M.IN, "%g × %g in" % (w, d)) for w, d in
                     ((1, 1), (2, 2), (2, 3), (2, 4), (3, 3), (3, 6), (4, 4), (4, 6))]
        else:
            sizes = [(w, d, "%g × %g mm" % (w, d)) for w, d in
                     ((30, 30), (40, 40), (60, 60), (60, 90), (90, 60), (60, 120), (90, 90), (120, 120))]
        for w, d, name in sizes:
            lay.addWidget(LibItem(self, name, fits(w, d, "fixed"), {"w": w, "d": d, "kind": "fixed"}))

        self._group(lay, "Gridfinity bins")
        for a, b in ((1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (3, 3)):
            w, d = a * M.GF - M.GFGAP, b * M.GF - M.GFGAP
            lay.addWidget(LibItem(self, "%d × %d units" % (a, b), "%s · %s" % (M.dims(doc.d, w, d), fits(w, d, "gf")),
                                  {"w": w, "d": d, "kind": "gf"}))
        n = QLabel("Snap to the 42 mm grid. The app makes a baseplate under them; flat bins can sit beside it.")
        n.setObjectName("Hint")
        n.setWordWrap(True)
        n.setContentsMargins(6, 2, 6, 4)
        lay.addWidget(n)

        self._group(lay, "Tool trays")
        lay.addWidget(LibItem(self, "Gridfinity tool tray", "Pockets shaped to your tools; drop several in one tray",
                              {"w": 3 * M.GF - M.GFGAP, "d": 2 * M.GF - M.GFGAP, "kind": "gf",
                               "extra": {"tray": dict(TT.TRAY_DEFAULTS), "label": "Tool tray"}}, "scan"))
        lay.addWidget(LibItem(self, "Flat tool tray", "The same, as a plain bin any size",
                              {"w": 160, "d": 90, "kind": "fixed",
                               "extra": {"tray": dict(TT.TRAY_DEFAULTS), "label": "Tool tray"}}, "scan"))
        guide = QPushButton(icon("scan", "#ffffff"), " Custom tool bin…")
        guide.setObjectName("Primary")
        guide.setToolTip("See, step by step, how to make a bin shaped to your tools from a Pika scan or from photos")
        guide.clicked.connect(lambda: self.host.show_custom_bin_guide())
        lay.addWidget(guide)
        tools = TL.load_all()
        self._group(lay, "My tools (%d)" % len(tools) if tools else "My tools")
        for sh in tools:
            item = LibItem(self, sh.get("name") or "Tool", TL.describe(sh, doc.d), {"w": 10, "d": 10, "kind": "gf"},
                           shape=sh)
            item.setToolTip("Drag onto the drawer for a tray sized to this tool, or onto a tray to add it. "
                            "Right-click to rename, export or delete.")
            lay.addWidget(item)
        addt = QPushButton(icon("plus"), " Add a tool…")
        addt.setObjectName("Dashed")
        m = QMenu(addt)
        m.addAction("From a 3D scan…", lambda: self.host.open_tool_maker("scan"))
        m.addAction("From photos…", lambda: self.host.open_tool_maker("photo"))
        m.addAction("From measurements…", lambda: self.host.open_tool_maker("template"))
        m.addSeparator()
        m.addAction("Import a tool file…", lambda: self.host.import_tool())
        m.addAction("Print the marker sheet…", lambda: self.host.print_markers())
        addt.setMenu(m)
        lay.addWidget(addt)

        self._group(lay, "From a 3D model")
        lay.addWidget(LibItem(self, "Imported model", "Place a bin or part made in another program",
                              {"w": 60, "d": 60, "kind": "imported"}, "model"))

        self._group(lay, "Custom sizes")
        for i, c in enumerate(doc.d["custom"]):
            kind = c.get("kind", "fixed")
            extra = {"h": c.get("h"), "label": c.get("name", ""), "subY": 3 if kind == "removable" else 1}
            inside = M.KINDS.get(kind, kind).lower()
            if c.get("bin"):
                extra.update(copy.deepcopy(c["bin"]))
                extra["_size"] = (c["w"], c["d"])
                if c["bin"].get("walls") is not None or c["bin"].get("dividers") is not None:
                    inside = "custom walls" if kind != "removable" else "custom dividers"
            spec = {"w": c["w"], "d": c["d"], "kind": kind, "extra": extra}
            lay.addWidget(LibItem(self, c.get("name") or "Custom", "%s %s · %s" % (
                M.dims(doc.d, c["w"], c["d"]), u, inside), spec,
                removable=lambda _=False, i=i: self.customRemoved.emit(i)))
        design = QPushButton(icon("walls"), " Design a custom bin…")
        design.setObjectName("Dashed")
        design.setToolTip("Set the size, then place walls or removable dividers exactly where you want them")
        design.clicked.connect(lambda: self.host.design_custom_bin())
        lay.addWidget(design)
        btn = QPushButton(icon("plus"), " Quick custom size")
        btn.setObjectName("Dashed")
        lay.addWidget(btn)
        form = QFrame()
        form.setObjectName("Option")
        form.setVisible(False)
        fl = QGridLayout(form)
        fl.setContentsMargins(10, 10, 10, 10)
        fl.setVerticalSpacing(6)
        name = QLineEdit()
        name.setPlaceholderText("Name, e.g. Pliers tray")
        fl.addWidget(name, 0, 0, 1, 3)
        edits = []
        for col, (lab, val) in enumerate((("Width", 75), ("Depth", 150), ("Height", None))):
            box = QVBoxLayout()
            l = QLabel(lab)
            l.setObjectName("Hint")
            e = QLineEdit("" if val is None else M.to_units(doc.d, val))
            e.setPlaceholderText("auto" if val is None else "")
            e.setAlignment(Qt.AlignRight)
            box.addWidget(l)
            box.addWidget(e)
            fl.addLayout(box, 1, col)
            edits.append(e)
        kind = QComboBox()
        kind.addItem("Fixed sub-bins", "fixed")
        kind.addItem("Removable dividers", "removable")
        kind.setToolTip("Fixed sub-bins are built into the bin. Removable dividers are separate plates that slide "
                        "into slots, so you can move them later.")
        fl.addWidget(kind, 2, 0, 1, 3)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, add = QPushButton("Cancel"), QPushButton("Add to library")
        add.setObjectName("Primary")
        row.addWidget(cancel)
        row.addWidget(add)
        fl.addLayout(row, 3, 0, 1, 3)
        lay.addWidget(form)
        btn.clicked.connect(lambda: (form.setVisible(True), name.setFocus()))
        cancel.clicked.connect(lambda: form.setVisible(False))

        def do_add():
            w, d = M.parse_length(doc.d, edits[0].text()), M.parse_length(doc.d, edits[1].text())
            h = M.parse_length(doc.d, edits[2].text())
            if not (w and d and w >= 10 and d >= 10):
                self.host.say("Custom sizes need a width and depth of at least %s." % M.with_unit(doc.d, 10), True)
                return
            self.customAdded.emit({"name": name.text().strip() or "Custom %s" % M.dims(doc.d, w, d),
                                   "w": w, "d": d, "h": h, "kind": kind.currentData()})
        add.clicked.connect(do_add)
        hint = QLabel("Drag any size onto the drawer. Press R while dragging to turn it 90°. "
                      "Drop a fill-in bin into an empty gap and it sizes itself to fit.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        hint.setContentsMargins(6, 10, 6, 0)
        lay.addWidget(hint)
        lay.addStretch(1)
        swap_scroll(self.scroll, body)
