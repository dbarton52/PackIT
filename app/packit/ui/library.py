"""The holder library on the left: ready-made holders by kind, your own holders,
and the way in to tracing a tool. Drag one into the box, or double-click it to
drop it in the first free spot."""

import time

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QToolButton, QVBoxLayout, QWidget)

from .. import model as M
from .plate import paint_holder, raw_dims
from .theme import C, icon
from .widgets import swap_scroll


class Thumb(QWidget):
    def __init__(self, entry, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.setFixedSize(46, 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["mat"]))
        p.drawRoundedRect(QRectF(0, 0, 46, 34), 5, 5)
        e = self.entry
        h = {"geo": e["geo"], "p": e["p"], "cat": e["cat"], "rot": 0}
        try:
            dm = raw_dims(h)
        except Exception:
            return
        w, d = dm["w"], dm["d"]
        s = min(38 / max(w, 1), 26 / max(d, 1))
        p.translate((46 - w * s) / 2, (34 - d * s) / 2)
        p.scale(s, s)
        paint_holder(p, h, dm)


class LibItem(QFrame):
    """One draggable row. Dragging is driven here (mouse grabbed) and forwarded to the
    plan view, so R can turn the holder while it's being dragged."""

    def __init__(self, panel, entry, sub, removable=None, menu=None):
        super().__init__()
        self.panel, self.entry = panel, entry
        self._menu = menu or ([("Delete…", removable)] if removable is not None else [])
        self.setCursor(Qt.OpenHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setObjectName("LibItem")
        self.setStyleSheet("QFrame#LibItem{border:1px solid transparent;border-radius:5px;background:transparent}"
                           "QFrame#LibItem:hover, QFrame#LibItem:focus{background:#ffffff;border-color:%s}" % C["line"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(10)
        lay.addWidget(Thumb(entry))
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel(entry["name"])
        t.setStyleSheet("font-weight:500")
        t.setWordWrap(True)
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
            x.setToolTip("Delete from My holders")
            x.setCursor(Qt.ArrowCursor)
            x.clicked.connect(removable)
            lay.addWidget(x)
        self._press = None
        self._dragging = False
        self.setToolTip("Drag into the box, or double-click to drop it in the first free spot. "
                        "Press R while dragging to turn it.")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press = e.globalPosition().toPoint()

    def contextMenuEvent(self, e):
        if not self._menu:
            return
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        for text, fn in self._menu:
            m.addAction(text, fn)
        m.exec(e.globalPos())

    def mouseMoveEvent(self, e):
        g = e.globalPosition().toPoint()
        if self._press is not None and not self._dragging and (g - self._press).manhattanLength() > 4:
            self._dragging = True
            self.grabMouse(Qt.ClosedHandCursor)
            self.grabKeyboard()
            self.panel.dragStarted.emit({"entry": dict(self.entry)})
        if self._dragging:
            self.panel.dragMoved.emit(g)

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self.releaseMouse()
            self.releaseKeyboard()
            self.panel.dragDropped.emit(e.globalPosition().toPoint())
        self._press, self._dragging = None, False

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.panel.placeWanted.emit(dict(self.entry))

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
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.panel.placeWanted.emit(dict(self.entry))
            return
        super().keyPressEvent(e)


# what the two size fields and the count mean for each custom shape
CUSTOM_SHAPES = [
    ("slots", "Slot", ("Slot width", "Slot length", "How many")),
    ("holes", "Round holes", ("Hole diameter", "Spacing", "How many")),
    ("pocket", "Rectangular pocket", ("Pocket width", "Pocket length", None)),
    ("cradle", "Lay-flat cradle", ("Tool length", "Tool body diameter", None)),
    ("cup", "Open cup", ("Width", "Depth", "Sections")),
]
FIT_CLEAR = 0.4


def custom_entry(name, shape, a, b, n, height):
    """A 'My holders' library entry from the quick form's measurements."""
    c = FIT_CLEAR
    if shape == "slots":
        p = {"count": n, "slotW": a + c, "slotL": b + c, "pitch": a + 10, "angle": 0}
    elif shape == "holes":
        p = {"cols": n, "rows": 1, "dia": a + c, "pitch": max(b, a + 4)}
    elif shape == "pocket":
        p = {"pw": a + c, "pd": b + c}
    elif shape == "cradle":
        p = {"len": a + c, "dia": b + c}
    else:
        p = {"w": a, "d": b, "divX": n, "divY": 1}
    return {"key": "c%d" % int(time.time() * 1000), "cat": "custom", "name": name, "desc": "",
            "geo": shape, "p": p, "h": float(height), "up": 60.0 if shape != "cup" else 0.0,
            "through": shape in M.THROUGH_GEOS and shape == "slots", "custom": True}


class LibraryPanel(QWidget):
    dragStarted = Signal(dict)
    dragMoved = Signal(QPoint)
    dragDropped = Signal(QPoint)
    dragRotate = Signal()
    dragCancelled = Signal()
    placeWanted = Signal(dict)
    customAdded = Signal(dict)
    customRemoved = Signal(int)
    traceWanted = Signal()
    photoWanted = Signal()
    toolWanted = Signal(str)
    gfDesignWanted = Signal()         # open the Gridfinity bin designer on the right          # make a tool for shaped pockets: "scan", "photo" or "template"

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("SideLeft")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(272)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = QHBoxLayout()
        t = QLabel("Holders")
        t.setObjectName("PanelTitle")
        h = QLabel("drag into the box")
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
        self._form_open = False
        self.rebuild()

    def _group(self, lay, title):
        l = QLabel(title)
        l.setObjectName("GroupTitle")
        lay.addWidget(l)

    def _sub(self, e):
        doc = self.host.doc
        try:
            g = M.geom(e["geo"], e["p"])
        except Exception:
            return e.get("desc", "")
        size = "%s×%s %s" % (M.to_units(doc.d, g["w"]), M.to_units(doc.d, g["d"]), M.unit_label(doc.d))
        return ("%s · %s" % (e["desc"], size)) if e.get("desc") else size

    def rebuild(self):
        doc = self.host.doc
        body = QWidget()
        body.setObjectName("Side")
        body.setAttribute(Qt.WA_StyledBackground)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 0, 8, 12)
        lay.setSpacing(1)
        for cat, title in M.CATS:
            if cat == "filler":
                self._mine(lay, doc)
                self._tools(lay, doc)
            self._group(lay, title)
            for key, c, *_ in M.LIBRARY:
                if c == cat:
                    e = M.LIB[key]
                    lay.addWidget(LibItem(self, e, self._sub(e)))
            if cat == "gridfinity":
                gb = QPushButton(icon("plus"), " Design a Gridfinity bin…")
                gb.setObjectName("Dashed")
                gb.setToolTip("Set the size, height, walls, compartments, dividers, label tabs and scoops of a new "
                              "Gridfinity bin, with a preview, on the right")
                gb.clicked.connect(self.gfDesignWanted.emit)
                lay.addWidget(gb)
        hint = QLabel("Press R while dragging to turn a holder. Drop the sized-to-fit cup into a gap "
                      "and it grows to fill it.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        hint.setContentsMargins(6, 10, 6, 0)
        lay.addWidget(hint)
        lay.addStretch(1)
        swap_scroll(self.scroll, body)

    def _tools(self, lay, doc):
        """The saved tools (the same library the drawers of bins use), each as a holder whose pocket
        follows the tool's underside."""
        from .. import shaped
        from ..bins import toolshape as TS
        from ..bins.ui import tool_library as TL
        self._group(lay, "My tools: shaped pockets")
        try:
            tools = TL.load_all()
        except Exception:
            tools = []
        cache = self.__dict__.setdefault("_shaped", {})
        for sh in tools:
            k = (sh["id"], sh.get("name"), doc.d["units"], TS.shape_hash(sh))
            if k not in cache:
                try:
                    cache[k] = shaped.lib_entry(sh, doc.d["units"])
                except Exception:
                    continue
            it = LibItem(self, cache[k], self._sub(cache[k]),
                         menu=[("Delete from My tools…", lambda _=False, sh=sh: self.host.delete_shaped_tool(sh))])
            it.setToolTip(it.toolTip() + " Right-click to delete it from My tools.")
            lay.addWidget(it)
        if not tools:
            n = QLabel("Save a tool once and use it here and in drawers of bins: its pocket follows the tool's "
                       "underside, so it sits snugly.")
            n.setObjectName("Hint")
            n.setWordWrap(True)
            n.setContentsMargins(6, 0, 6, 4)
            lay.addWidget(n)
        from PySide6.QtWidgets import QMenu
        add = QPushButton(icon("plus"), " Add a tool…")
        add.setObjectName("Dashed")
        m = QMenu(add)
        for kind, text in (("scan", "From a 3D scan…"), ("photo", "From photos on the marker sheet…"),
                           ("template", "From measurements…")):
            m.addAction(text, lambda kind=kind: self.toolWanted.emit(kind))
        add.setMenu(m)
        lay.addWidget(add)

    def _mine(self, lay, doc):
        self._group(lay, "My holders")
        for i, e in enumerate(doc.d["custom"]):
            lay.addWidget(LibItem(self, e, self._sub(e), removable=lambda _=False, i=i: self.customRemoved.emit(i)))
        if not doc.d["custom"]:
            n = QLabel("Tools you trace and holders you save show up here.")
            n.setObjectName("Hint")
            n.setWordWrap(True)
            n.setContentsMargins(6, 0, 6, 4)
            lay.addWidget(n)
        tr = QPushButton(icon("trace"), " Trace a tool outline…")
        tr.setObjectName("Dashed")
        tr.setToolTip("Make a holder shaped like your tool, from a photo, a DXF drawing or a 3D scan")
        tr.clicked.connect(self.traceWanted.emit)
        lay.addWidget(tr)
        ph = QPushButton(icon("photo"), " Trace tools from a photo…")
        ph.setObjectName("Dashed")
        ph.setToolTip("Lay several tools on a sheet of paper, take one photo, and get a tray shaped to them all")
        ph.clicked.connect(self.photoWanted.emit)
        lay.addWidget(ph)
        btn = QPushButton(icon("plus"), " New custom holder")
        btn.setObjectName("Dashed")
        lay.addWidget(btn)
        form = QFrame()
        form.setObjectName("Option")
        form.setVisible(self._form_open)
        fl = QGridLayout(form)
        fl.setContentsMargins(10, 10, 10, 10)
        fl.setVerticalSpacing(6)
        name = QLineEdit()
        name.setPlaceholderText("Name, e.g. Torque wrench")
        fl.addWidget(name, 0, 0, 1, 2)
        shape = QComboBox()
        shape.setToolTip("The kind of cutout your new holder has: slots, round holes or pockets")
        for k, t, _ in CUSTOM_SHAPES:
            shape.addItem(t, k)
        fl.addWidget(shape, 1, 0, 1, 2)
        u = M.unit_label(doc.d)
        labels, edits = [], []
        for row, val in ((2, 16), (3, 48), (4, None), (5, 30)):
            l = QLabel()
            l.setObjectName("Hint")
            e = QLineEdit(str(1) if val is None else M.to_units(doc.d, val))
            e.setAlignment(Qt.AlignRight)
            fl.addWidget(l, row, 0)
            fl.addWidget(e, row, 1)
            labels.append(l)
            edits.append(e)
        labels[3].setText("Holder height (%s)" % u)

        def relabel():
            a, b, n = CUSTOM_SHAPES[shape.currentIndex()][2]
            labels[0].setText("%s (%s)" % (a, u))
            labels[1].setText("%s (%s)" % (b, u))
            labels[2].setText(n or "How many")
            edits[2].setEnabled(bool(n))
        shape.currentIndexChanged.connect(relabel)
        relabel()
        note = QLabel("Measure the tool where it sits in the holder. PackIT adds %s clearance." %
                      M.with_unit(doc.d, FIT_CLEAR))
        note.setObjectName("Hint")
        note.setWordWrap(True)
        fl.addWidget(note, 6, 0, 1, 2)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, add = QPushButton("Cancel"), QPushButton("Add to my holders")
        add.setObjectName("Primary")
        row.addWidget(cancel)
        row.addWidget(add)
        fl.addLayout(row, 7, 0, 1, 2)
        lay.addWidget(form)

        def show(on):
            self._form_open = on
            form.setVisible(on)
            btn.setVisible(not on)
            if on:
                name.setFocus()
        btn.setVisible(not self._form_open)
        btn.clicked.connect(lambda: show(True))
        cancel.clicked.connect(lambda: show(False))

        def do_add():
            a, b = M.parse_length(doc.d, edits[0].text()), M.parse_length(doc.d, edits[1].text())
            ht = M.parse_length(doc.d, edits[3].text()) or 30.0
            try:
                n = max(1, min(30, int(float(edits[2].text() or 1))))
            except ValueError:
                n = 1
            if not (a and b and a > 0 and b > 0):
                self.host.say("Enter both sizes as numbers, for example 16 or 5/8 in.", True)
                return
            k = shape.currentData()
            e = custom_entry(name.text().strip() or "Custom holder", k, a, b, n, max(6.0, ht))
            self._form_open = False
            self.customAdded.emit(e)
        add.clicked.connect(do_add)
