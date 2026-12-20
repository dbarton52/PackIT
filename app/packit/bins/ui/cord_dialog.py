"""Ask where a tool's power cord comes out: click the spot on the tool's outline."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import tooltray as TT
from . import tool_library as TL
from .theme import C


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
