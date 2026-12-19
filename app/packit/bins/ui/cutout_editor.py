"""Edit a tool's cutout: the pocket floor under a scan, and the outline (fill gaps, smooth,
straighten, drop stray bits, paint out or paint in), plus the pocket's starting depth,
clearance and finger room. The scan itself isn't changed: every edit is made again from
the tool as it first came in, so it can be undone later."""

import copy
import traceback

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QScrollArea, QVBoxLayout, QWidget)

from .. import model as M
from .. import toolshape as TS
from . import tool_library as TL
from .theme import C
from .widgets import LenEdit, Section

MISSING = (236, 146, 60)          # spots with no underside in the scan: cut straight down


class CutoutCanvas(QWidget):
    """The tool from above in the frame it first came in: the original outline (grey, dashed), the
    edited cutout shaded by how deep the pocket floor goes (orange where it goes straight down), and
    the pocket's edge with clearance (dashed). Drag to paint when a brush is chosen."""
    stroked = Signal(dict)

    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.setMinimumSize(560, 380)
        self.setMouseTracking(True)
        self._img = None
        self._stroke = None
        self._hover = None

    def refresh(self):
        self._img = None
        sh = self.ed.shape
        if sh is not None:
            try:
                fb, miss = TS.floor_map(sh)
                _, t, m, *_ = TS.grids(sh)
                h = float(np.nanmax(t)) if m.any() else 1.0
                v = np.where(m, 255 - np.clip(np.nan_to_num(fb) / max(h, 1e-6), 0, 1) * 170, 0)
                r = np.where(miss, MISSING[0], v * 0.72)
                g = np.where(miss, MISSING[1], v * 0.84)
                b = np.where(miss, MISSING[2], v * 0.76)
                a = np.where(m, 235, 0)
                rgba = np.ascontiguousarray(np.dstack([r, g, b, a]).astype(np.uint8)[::-1])
                self._img = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.shape[1] * 4,
                                   QImage.Format_RGBA8888).copy()
            except Exception:
                traceback.print_exc()
        self.update()

    # base frame <-> screen
    def _xf(self):
        base = TS.base_of(self.ed.orig)
        pts = [p for poly in base["outline"] for p in poly]
        if self.ed.shape is not None:
            sx, sy = TS.base_shift(self.ed.shape)
            pts += [(x + sx, y + sy) for poly in self.ed.shape["outline"] for x, y in poly]
        if not pts:
            pts = [(-50, -20), (50, 20)]
        x0, x1 = min(p[0] for p in pts) - 12, max(p[0] for p in pts) + 12
        y0, y1 = min(p[1] for p in pts) - 12, max(p[1] for p in pts) + 12
        s = min((self.width() - 20) / max(x1 - x0, 1), (self.height() - 40) / max(y1 - y0, 1))
        cx, cy = self.width() / 2 - (x0 + x1) / 2 * s, 20 + (self.height() - 40) / 2 + (y0 + y1) / 2 * s
        return s, cx, cy

    def to(self, x, y):
        s, cx, cy = self._xf()
        return QPointF(cx + x * s, cy - y * s)

    def back(self, px, py):
        s, cx, cy = self._xf()
        return ((px - cx) / s, (cy - py) / s)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#f7f9f8"))
        p.setPen(QPen(QColor(C["line"]), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.setPen(QColor(C["ink2"]))
        p.drawText(QPointF(10, 16), "From above: darker = deeper pocket floor, orange = straight down to the floor, "
                                    "grey dashes = the scan as it came in")
        s, cx, cy = self._xf()
        base = TS.base_of(self.ed.orig)
        sh = self.ed.shape
        if sh is not None:
            sx, sy = TS.base_shift(sh)
            to_sh = lambda x, y: self.to(x + sx, y + sy)
            if self._img is not None:
                _, _, m, x0, y0, res = TS.grids(sh)
                ny, nx = m.shape
                tl = to_sh(x0 - res / 2, y0 + (ny - 0.5) * res)
                p.drawImage(QRectF(tl.x(), tl.y(), nx * res * s, ny * res * s), self._img)
            p.setBrush(Qt.NoBrush)
            clr = float(TS.defaults(sh)["clearance"])
            try:
                pocket = TS._offset(sh["outline"], clr) if clr > 0 else []
            except Exception:
                pocket = []
            if pocket:
                p.setPen(QPen(QColor(C["accent"]), 1.2, Qt.DashLine))
                p.drawPath(TL.outline_path(pocket, to_sh))
            p.setPen(QPen(QColor("#1b2226"), 1.4))
            p.drawPath(TL.outline_path(sh["outline"], to_sh))
        p.setPen(QPen(QColor("#8b979c"), 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPath(TL.outline_path(base["outline"], self.to))
        # paint strokes so far (light), and the brush
        mode = self.ed.brush_mode()
        for st in list(self.ed.edits["paint"]) + ([self._stroke] if self._stroke else []):
            col = QColor(C["bad"] if st["op"] == "erase" else "#2f8f5b")
            col.setAlpha(70)
            pen = QPen(col, max(1.0, 2 * st["r"] * s), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            pts = [self.to(x, y) for x, y in st["pts"]]
            if len(pts) == 1:
                p.drawPoint(pts[0])
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
        if mode and self._hover is not None:
            r = self.ed.brush_r() * s
            p.setPen(QPen(QColor(C["bad"] if mode == "erase" else "#2f8f5b"), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self._hover, r, r)

    def mousePressEvent(self, e):
        mode = self.ed.brush_mode()
        if e.button() != Qt.LeftButton or not mode:
            return
        x, y = self.back(e.position().x(), e.position().y())
        self._stroke = {"op": mode, "r": round(self.ed.brush_r(), 3), "pts": [(round(x, 2), round(y, 2))]}
        self.update()

    def mouseMoveEvent(self, e):
        self._hover = e.position()
        if self._stroke is not None:
            x, y = self.back(e.position().x(), e.position().y())
            lx, ly = self._stroke["pts"][-1]
            if abs(x - lx) + abs(y - ly) > self._stroke["r"] * 0.25:
                self._stroke["pts"].append((round(x, 2), round(y, 2)))
        self.update()

    def mouseReleaseEvent(self, e):
        if self._stroke is not None:
            st, self._stroke = self._stroke, None
            self.stroked.emit(st)

    def leaveEvent(self, _):
        self._hover = None
        self.update()


class CutoutEditor(QDialog):
    """Edit one tool shape's cutout. After exec(), .result is the edited shape (or None)."""

    def __init__(self, parent, doc, shape, note=None):
        super().__init__(parent)
        self.doc = doc if doc is not None else M.Doc()
        self.orig = {k: v for k, v in copy.deepcopy(shape).items() if not k.startswith("_")}
        self.edits = TS.edits_of(self.orig)
        self.dfl = TS.defaults(self.orig)
        self.shape = self.orig
        self.result = None
        self.setWindowTitle("Edit cutout: %s" % (shape.get("name") or "Tool"))
        self.resize(1120, 720)
        root = QHBoxLayout(self)
        mid = QVBoxLayout()
        self.canvas = CutoutCanvas(self)
        self.canvas.stroked.connect(self._stroked)
        mid.addWidget(self.canvas, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        mid.addWidget(self.status)
        bar = QHBoxLayout()
        reset = QPushButton("Back to the scan as it came in")
        reset.setToolTip("Undo every edit to this tool's cutout")
        reset.clicked.connect(self._reset)
        bar.addWidget(reset)
        bar.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close without changing the cutout")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Apply")
        ok.setToolTip("Keep this cutout and close")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._apply)
        bar.addWidget(cancel)
        bar.addWidget(ok)
        mid.addLayout(bar)
        root.addLayout(mid, 1)
        self.side_scroll = QScrollArea()
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFixedWidth(360)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.side_scroll)
        self._note = note
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(120)
        self._t.timeout.connect(self._rebuild)
        QShortcut(QKeySequence.Undo, self, activated=self._undo_stroke)
        self._side()
        self._rebuild()

    # ---------------------------------------------------------- panel
    def _side(self):
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 4, 8, 8)
        d, e = self.doc, self.edits
        if self._note:
            n = QLabel(self._note)
            n.setWordWrap(True)
            n.setObjectName("Note")
            lay.addWidget(n)

        sec = Section("Pocket floor", key="cut-floor")
        fl = QComboBox()
        for k, lab in TS.FLOORS:
            fl.addItem(lab, k)
        fl.setCurrentIndex([k for k, _ in TS.FLOORS].index(e["floor"]) if e["floor"] in dict(TS.FLOORS) else 0)
        fl.setEnabled(not TS.base_of(self.orig).get("flat"))
        fl.setToolTip("Follow the underside: the pocket cups the tool where the scan caught its underside, and goes "
                      "straight down where it didn't. Flat: the pocket goes straight down everywhere.")
        fl.currentIndexChanged.connect(lambda _=0: self._set("floor", fl.currentData()))
        sec.add(None, fl)
        self._floor_note = sec.note("")
        lay.addWidget(sec)

        sec = Section("Outline", key="cut-outline")
        for key, lab, tip in (("fill", "Fill gaps up to", "Close gaps and dents in the outline up to about this "
                               "wide, such as where the scan missed an edge"),
                              ("smooth", "Smooth by", "Round off a ragged edge and small spikes from the scan"),
                              ("straighten", "Straighten within", "Let the outline stray this far from the scan to "
                               "make long straight runs. Good for tools with straight sides.")):
            le = LenEdit(d, e[key] or None, placeholder_mm=0)
            le.setToolTip(tip)
            le.committed.connect(lambda v, key=key: None if v == "bad" else self._set(key, max(0.0, float(v or 0))))
            sec.add(lab, le)
        big = QCheckBox("Keep only the largest piece (drops stray bits)")
        big.setChecked(bool(e["biggest"]))
        big.setToolTip("Throw away any separate bits of scan, such as a speck of the turntable, and keep the tool")
        big.toggled.connect(lambda v: self._set("biggest", bool(v)))
        sec.add(None, big)
        lay.addWidget(sec)

        sec = Section("Paint the outline", key="cut-paint")
        row = QHBoxLayout()
        self._brush = QButtonGroup(self)
        cur = getattr(self, "_mode", "")
        for val, lab in (("", "Look"), ("erase", "Erase"), ("add", "Add")):
            rb = QRadioButton(lab)
            rb.setProperty("val", val)
            rb.setToolTip({"": "Look only: dragging on the drawing does nothing",
                           "erase": "Drag over the drawing to take that part out of the cutout",
                           "add": "Drag over the drawing to add that area to the cutout"}[val])
            rb.setChecked(val == cur)
            rb.toggled.connect(lambda on, val=val: on and setattr(self, "_mode", val))
            self._brush.addButton(rb)
            row.addWidget(rb)
        w = QWidget()
        w.setLayout(row)
        sec.add(None, w)
        br = LenEdit(d, getattr(self, "_r", 3.0))
        br.setToolTip("Brush size (radius)")
        br.committed.connect(lambda v: None if v in ("bad", None) else setattr(self, "_r", max(0.25, float(v))))
        sec.add("Brush", br)
        und = QPushButton("Undo last stroke")
        und.setEnabled(bool(e["paint"]))
        und.setToolTip("Take back the last Erase or Add stroke (Ctrl+Z)")
        und.clicked.connect(self._undo_stroke)
        sec.add(None, und)
        sec.note("Choose Erase or Add, then drag over the tool to take out a stray bit of scan or put back what "
                 "it missed.")
        lay.addWidget(sec)

        sec = Section("Pocket", key="cut-pocket")
        h = float(self.shape["size"][2]) if self.shape else float(self.orig["size"][2])
        sink = LenEdit(d, h * float(self.dfl["sinkPct"]) / 100.0)
        sink.setToolTip("How deep the tool sits in its pocket, unless you change it for one tray")
        sink.committed.connect(lambda v: None if v in ("bad", None) else self._set_dfl(
            "sinkPct", round(max(1.0, min(100.0, float(v) / max(h, 1e-6) * 100.0)), 2)))
        sec.add("Sinks in by", sink)
        sec.note("Of %s tall; it sticks up %s." % (M.with_unit(d.d, h),
                                                    M.with_unit(d.d, h * (1 - float(self.dfl["sinkPct"]) / 100.0))))
        clr = LenEdit(d, float(self.dfl["clearance"]))
        clr.setToolTip("Gap all round the tool (the dashed line)")
        clr.committed.connect(lambda v: None if v == "bad" else self._set_dfl("clearance", max(0.0, float(v or 0))))
        sec.add("Clearance", clr)
        g = QComboBox()
        for k, lab in TS.GRABS:
            g.addItem(lab, k)
        g.setCurrentIndex([k for k, _ in TS.GRABS].index(self.dfl["grab"]) if self.dfl["grab"] in dict(TS.GRABS) else 0)
        g.setToolTip("Where fingers go to lift the tool out: notches at the sides, a dip at one end, or none")
        g.currentIndexChanged.connect(lambda _=0: self._set_dfl("grab", g.currentData()))
        sec.add("Finger room", g)
        sec.note("Each new pocket for this tool starts with these. A tray can still change them for one tool.")
        lay.addWidget(sec)
        lay.addStretch(1)
        for cb in body.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        body.setMaximumWidth(340)
        old = self.side_scroll.takeWidget()
        self.side_scroll.setWidget(body)
        if old is not None:
            old.deleteLater()
        self._update_floor_note()

    def brush_mode(self):
        return getattr(self, "_mode", "")

    def brush_r(self):
        return float(getattr(self, "_r", 3.0))

    # ---------------------------------------------------------- edits
    def _set(self, key, val):
        if self.edits.get(key) == val:
            return
        self.edits[key] = val
        self._t.start()

    def _set_dfl(self, key, val):
        self.dfl[key] = val
        self._rebuild()
        self._side()

    def _stroked(self, st):
        self.edits["paint"].append(st)
        self._rebuild()
        self._side()

    def _undo_stroke(self):
        if self.edits["paint"]:
            self.edits["paint"].pop()
            self._rebuild()
            self._side()

    def _reset(self):
        self.edits = copy.deepcopy(TS.EDIT_DEFAULTS)
        self.dfl = TS.defaults(TS.reset_edits(self.orig))
        self._rebuild()
        self._side()

    def _rebuild(self):
        try:
            if self.edits == TS.EDIT_DEFAULTS and not self.orig.get("base"):
                sh = copy.deepcopy(self.orig)
                sh.pop("floor", None)
            elif self.edits == TS.EDIT_DEFAULTS:
                sh = TS.reset_edits(self.orig)
            else:
                sh = TS.edited(self.orig, self.edits)
            sh["defaults"] = dict(self.dfl)
            self.shape = sh
            L, W, H = sh["size"]
            self._say("%s × %s × %s %s" % (M.to_units(self.doc.d, L), M.to_units(self.doc.d, W),
                                           M.to_units(self.doc.d, H), M.unit_label(self.doc.d)))
        except Exception as ex:
            traceback.print_exc()
            self._say(str(ex), True)
        self.canvas.refresh()
        self._update_floor_note()

    def _update_floor_note(self):
        lab = getattr(self, "_floor_note", None)
        if lab is None or self.shape is None:
            return
        try:
            share = TS.open_bottom_share(self.shape)
        except Exception:
            share = 0.0
        if TS.base_of(self.orig).get("flat"):
            txt = "This tool has a flat underside, so its pocket has a flat floor."
        elif self.edits["floor"] == "flat":
            txt = "The pocket goes straight down to its floor all over, whatever the scan caught underneath."
        elif share > 0.99:
            txt = ("The scan has no underside anywhere (it's open at the bottom, shown orange), so the pocket goes "
                   "straight down to its floor all over.")
        elif share > 0.01:
            txt = ("The scan has no underside under %d%% of the tool (orange), so the pocket goes straight down to "
                   "its floor there, and follows the underside everywhere else." % round(share * 100))
        else:
            txt = "The pocket floor follows the tool's underside."
        lab.setText(txt)

    def _say(self, text, bad=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:%s" % (C["bad"] if bad else C["ink2"]))

    def _apply(self):
        if self.shape is None:
            return
        self.result = self.shape
        self.accept()
