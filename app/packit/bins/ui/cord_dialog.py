"""Ask about a tool's power cord: where it comes out (a click on the tool's outline), where it should go
(its own well, the shared bay, or wrapped round the tool) and how big that space should be."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from .. import model as M
from .. import tooltray as TT
from . import tool_library as TL
from .theme import C
from .widgets import LenEdit


class ExitCanvas(QWidget):
    """The tool's outline, drawn large, with a dot and an arrow where its cord leaves."""
    picked = Signal()

    def __init__(self, sh, c):
        super().__init__()
        self.sh = sh
        self.c = dict(c)
        self.setMinimumSize(560, 340)
        self.setCursor(Qt.CrossCursor)

    def _xf(self):
        r = QRectF(self.rect()).adjusted(30, 30, -30, -30)
        return TL.fit_transform(self.sh.get("outline") or [], r, 6)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["mat"]))
        to, s = self._xf()
        p.setPen(QPen(QColor("#33483c"), 1.5))
        p.setBrush(QColor("#7d9b84"))
        p.drawPath(TL.outline_path(self.sh.get("outline") or [], to))
        if self.c.get("cord", "none") != "none" or self.c.get("cordAt") is not None:
            (x, y), (ux, uy) = TT.cord_exit(self.sh, self.c)
            a = to(x, y)
            L = 34.0
            tip = QPointF(a.x() + ux * L, a.y() - uy * L)
            col = QColor("#d9822b")
            p.setPen(QPen(col, 3))
            p.drawLine(a, tip)
            # arrow head
            hx, hy = ux * 9, -uy * 9
            left = QPointF(tip.x() - hx - hy * 0.6, tip.y() - hy + hx * 0.6)
            right = QPointF(tip.x() - hx + hy * 0.6, tip.y() - hy - hx * 0.6)
            p.setBrush(col)
            p.drawPolygon(QPolygonF([tip, left, right]))
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawEllipse(a, 6, 6)
        p.setPen(QColor(C["matInk"]))
        p.drawText(QRectF(8, 4, self.width() - 16, 20), Qt.AlignLeft | Qt.AlignVCenter, "Back")
        p.drawText(QRectF(8, self.height() - 22, self.width() - 16, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   "Front · the tool as it's drawn in My tools")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        to, s = self._xf()
        o = to(0.0, 0.0)
        x = (e.position().x() - o.x()) / s
        y = (o.y() - e.position().y()) / s
        px, py, _, _ = TT.snap_to_outline(self.sh, x, y)
        self.c["cordAt"] = [round(px, 2), round(py, 2)]
        self.picked.emit()
        self.update()


class CordExitDialog(QDialog):
    """result: [x, y] in the tool's own frame, or None when cancelled."""

    def __init__(self, parent, sh, c):
        super().__init__(parent)
        self.setWindowTitle("Where does the cord come out?")
        self.result = None
        lay = QVBoxLayout(self)
        name = sh.get("name") or "this tool"
        intro = QLabel("Click the edge of %s where its power cord comes out. PackIT runs a channel straight out "
                       "from there to the cord's storage, so the cord isn't kinked and the tool and cord lift out "
                       "together." % name)
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.canvas = ExitCanvas(sh, dict(c, cord=c.get("cord") if c.get("cord") != "none" else "well"))
        lay.addWidget(self.canvas, 1)
        self.where = QLabel()
        self.where.setStyleSheet("color:%s" % C["ink2"])
        lay.addWidget(self.where)
        self.canvas.picked.connect(self._say)
        self._say()
        row = QHBoxLayout()
        for lab, end in (("Middle of the left end", "a"), ("Middle of the right end", "b")):
            pb = QPushButton(lab)
            pb.setToolTip("Put the cord's exit in the middle of that end of the tool")
            pb.clicked.connect(lambda _=False, end=end: self._end(end))
            row.addWidget(pb)
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Use this spot")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._ok)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self.resize(720, 520)

    def _end(self, end):
        (x, y), _ = TT.cord_exit(self.canvas.sh, dict(self.canvas.c, cordAt=None, cordEnd=end))
        self.canvas.c["cordAt"] = [round(x, 2), round(y, 2)]
        self.canvas.update()
        self._say()

    def _say(self):
        side = TT.exit_side(self.canvas.sh, self.canvas.c)
        (_, _), (ux, uy) = TT.cord_exit(self.canvas.sh, self.canvas.c)
        ang = math.degrees(math.atan2(uy, ux))
        squared = min(abs(((ang - k) + 180) % 360 - 180) for k in (0, 90, 180, -90)) < 0.01
        self.where.setText("The cord leaves the %s%s." % (
            side, "" if squared else ", at an angle (the channel follows the tool's edge there)"))

    def _ok(self):
        self.result = list(self.canvas.c.get("cordAt") or []) or None
        if self.result is None:
            (x, y), _ = TT.cord_exit(self.canvas.sh, self.canvas.c)
            self.result = [round(x, 2), round(y, 2)]
        self.accept()


def _estimate(sh, c, units="mm"):
    """(bins Doc, bin, placed tool) holding just this tool with cord settings c, for sizing the storage."""
    d = M.Doc()
    d.d["units"] = units
    b = M.new_bin(1, 0, 0, 400.0, 400.0, kind="fixed", handle="none")
    d.level(0)["bins"].append(b)
    TT.add_tool(d, b, {k: v for k, v in sh.items() if not k.startswith("_")})
    t = b["tools"][0]
    t.update({k: c.get(k) for k in TT.CORD_KEYS})
    return d, b, t


class CordSetupDialog(QDialog):
    """The three cord questions in one window. result: a dict of cord settings (TT.CORD_KEYS), or None when
    cancelled. A result with cord "none" means the tool has no cord."""

    def __init__(self, parent, sh, c=None, units="mm"):
        super().__init__(parent)
        self.sh = sh
        self.units = units
        c = dict(TT.CORD_DEFAULTS, **{k: v for k, v in (c or {}).items() if k in TT.CORD_KEYS and v is not None})
        if c["cord"] == "none":
            c["cord"] = "wrap"
        c["cordLen"], c["cordDia"] = float(c["cordLen"]), float(c["cordDia"])
        self.c = c
        self.result = None
        self.doc = M.Doc()
        self.doc.d["units"] = units
        name = sh.get("name") or "this tool"
        self.setWindowTitle("Power cord: %s" % name)
        lay = QVBoxLayout(self)
        h1 = QLabel("1. Where does the cord come out of %s? Click that spot on its edge." % name)
        h1.setStyleSheet("font-weight:600")
        h1.setWordWrap(True)
        lay.addWidget(h1)
        self.canvas = ExitCanvas(sh, c)
        self.canvas.setMinimumSize(520, 260)
        self.canvas.picked.connect(self._refresh)
        lay.addWidget(self.canvas, 1)
        self.where = QLabel()
        self.where.setStyleSheet("color:%s" % C["ink2"])
        lay.addWidget(self.where)
        h2 = QLabel("2. Where should the cord go?")
        h2.setStyleSheet("font-weight:600")
        lay.addWidget(h2)
        f2 = QFormLayout()
        self.mode = QComboBox()
        for k, lab in TT.CORD_MODES:
            if k != "none":
                self.mode.addItem(lab, k)
        self.mode.addItem("Nowhere: this tool has no cord", "none")
        self.mode.setCurrentIndex(max(0, self.mode.findData(c["cord"])))
        self.mode.setToolTip("Wrap it round the tool: the tool's pocket sits lower in a wider space, so the cord "
                             "winds round the tool and the outer walls stay the same height. Own cord well: a round, "
                             "deep well beside the tool. Shared cord bay: one long well along an edge that holds the "
                             "cords of several tools.")
        self.mode.currentIndexChanged.connect(lambda _=0: (self.c.update(cord=self.mode.currentData()),
                                                           self._refresh()))
        f2.addRow("Storage", self.mode)
        self.place = QComboBox()
        for k, lab in TT.CORD_PLACES:
            self.place.addItem(lab, k)
        self.place.setCurrentIndex(max(0, self.place.findData(c["cordPlace"])))
        self.place.currentIndexChanged.connect(lambda _=0: (self.c.update(cordPlace=self.place.currentData()),
                                                            self._refresh()))
        f2.addRow("Well goes", self.place)
        lay.addLayout(f2)
        h3 = QLabel("3. How big? Pick the cord, and leave the space's size blank for PackIT to fit it to the cord.")
        h3.setStyleSheet("font-weight:600")
        h3.setWordWrap(True)
        lay.addWidget(h3)
        f3 = QFormLayout()
        self.pre = QComboBox()
        for k, lab, _, _ in TT.CORD_PRESETS:
            self.pre.addItem(lab, k)
        self.pre.addItem("Custom length and thickness", None)
        cur = TT.preset_of(c)
        self.pre.setCurrentIndex(self.pre.findData(cur) if cur else self.pre.count() - 1)
        self.pre.currentIndexChanged.connect(self._preset)
        f3.addRow("Cord", self.pre)
        self.len = LenEdit(self.doc, c["cordLen"])
        self.len.setToolTip("From the tool to the end of the plug. You can type feet: 6 ft")
        self.len.committed.connect(lambda v: self._set("cordLen", v))
        f3.addRow("Length", self.len)
        self.dia = LenEdit(self.doc, c["cordDia"])
        self.dia.setToolTip("How thick the cord is, measured across")
        self.dia.committed.connect(lambda v: self._set("cordDia", v))
        f3.addRow("Thickness", self.dia)
        self.a = LenEdit(self.doc, None)
        self.a.committed.connect(lambda v: self._set(self._size_keys()[0], v, blank_ok=True))
        self.b = LenEdit(self.doc, None)
        self.b.committed.connect(lambda v: self._set(self._size_keys()[1], v, blank_ok=True))
        self.f3 = f3
        f3.addRow("Size", self.a)
        f3.addRow("Depth", self.b)
        lay.addLayout(f3)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color:%s" % C["ink2"])
        lay.addWidget(self.summary)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Done")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._ok)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self.resize(700, 760)
        self._refresh()

    def _size_keys(self):
        return ("cordWrapW", "cordWrapDepth") if self.c["cord"] == "wrap" else ("cordWellD", "cordWellDepth")

    def _preset(self, _=0):
        k = self.pre.currentData()
        for kk, _, L, dia in TT.CORD_PRESETS:
            if kk == k:
                self.c.update(cordLen=L, cordDia=dia)
                self.len.e.setText(M.to_units(self.doc.d, L))
                self.dia.e.setText(M.to_units(self.doc.d, dia))
        self._refresh()

    def _set(self, key, v, blank_ok=False):
        if v == "bad" or (v is None and not blank_ok):
            return
        self.c[key] = v
        if key in ("cordLen", "cordDia"):
            cur = TT.preset_of(self.c)
            self.pre.blockSignals(True)
            self.pre.setCurrentIndex(self.pre.findData(cur) if cur else self.pre.count() - 1)
            self.pre.blockSignals(False)
        self._refresh()

    def _refresh(self):
        c = self.c
        mode = c["cord"]
        c["cordAt"] = self.canvas.c.get("cordAt")      # a click on the canvas is the newest answer
        self.canvas.c.update(c)
        self.canvas.c["cord"] = mode if mode != "none" else "well"
        self.canvas.update()
        self.where.setText("The cord comes out of the %s%s." % (
            TT.exit_side(self.sh, self.canvas.c), "" if self.c.get("cordAt") else
            " (the middle of it: click the tool's edge to change that)"))
        on = mode != "none"
        for w in (self.pre, self.len, self.dia, self.a, self.b, self.canvas):
            w.setEnabled(on)
        self.place.setEnabled(mode == "well")
        sizes = mode in ("well", "wrap")
        self.a.setEnabled(sizes)
        self.b.setEnabled(sizes)
        la, lb = self.f3.labelForField(self.a), self.f3.labelForField(self.b)
        if mode == "wrap":
            la.setText("Space round it")
            lb.setText("Pocket lowered by")
            self.a.setToolTip("How far the space for the cord reaches out from the tool's pocket, all round")
            self.b.setToolTip("How much lower the tool's pocket sits: the depth of the space the cord winds into")
        else:
            la.setText("Well across")
            lb.setText("Well depth")
            self.a.setToolTip("How wide the cord well is")
            self.b.setToolTip("How deep the cord well is")
        ka, kb = self._size_keys()
        for w, k in ((self.a, ka), (self.b, kb)):
            w.e.blockSignals(True)
            w.e.setText("" if c.get(k) is None else M.to_units(self.doc.d, c[k]))
            w.e.blockSignals(False)
            w._start = w.e.text()
        d = self.doc.d
        try:
            dd, bb, tt = _estimate(self.sh, c, self.units)
            if mode == "wrap":
                W, h = TT.wrap_size(dd, bb, tt)
                auto = TT.wrap_size(dd, bb, tt, dict(TT.cord(dd, tt), cordWrapW=None, cordWrapDepth=None))
                msg = ("The tool's pocket sits %s lower, in a space reaching %s out all round, so the cord winds "
                       "round the tool. The outer walls stay the same height." % (M.with_unit(d, h), M.with_unit(d, W)))
            elif mode == "well":
                W, h = TT.well_size(dd, bb, tt)
                auto = TT.well_size(dd, bb, tt, dict(TT.cord(dd, tt), cordWellD=None, cordWellDepth=None))
                msg = ("A round well %s across and %s deep, joined to the pocket by a channel from where the cord "
                       "comes out." % (M.with_unit(d, W), M.with_unit(d, h)))
            elif mode == "bay":
                auto = None
                msg = ("The cord runs in a channel from where it comes out to one long bay along an edge of the "
                       "holder or bin. Choose the edge and the bay's size under Arrange tools and pockets (or in the "
                       "tool tray editor).")
            else:
                auto = None
                msg = "No cord storage."
            if auto:
                self.a.e.setPlaceholderText(M.to_units(d, auto[0]))
                self.b.e.setPlaceholderText(M.to_units(d, auto[1]))
            else:
                self.a.e.setPlaceholderText("")
                self.b.e.setPlaceholderText("")
        except Exception as e:          # an odd shape shouldn't stop the questions
            msg = str(e)
        self.summary.setText(msg)

    def _ok(self):
        self.c["cordAt"] = self.canvas.c.get("cordAt")
        if self.c["cord"] != "none" and self.c.get("cordAt") is None:
            (x, y), _ = TT.cord_exit(self.sh, self.canvas.c)
            self.c["cordAt"] = [round(x, 2), round(y, 2)]
        out = {k: self.c.get(k) for k in TT.CORD_KEYS}
        if out.get("cordAt") is not None:
            out["cordAt"] = [float(out["cordAt"][0]), float(out["cordAt"][1])]
        self.result = out
        self.accept()
