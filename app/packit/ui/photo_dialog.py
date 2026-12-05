"""Trace several tools from one photo: lay them on a sheet of paper, take one picture, and get a
tray with a pocket shaped to each tool (or a holder per tool). The paper's corners set the scale and
take out the camera's tilt, so nothing needs measuring."""

import math
import os
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QRadioButton,
                               QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import model as M
from .. import photo as PH
from .. import poly as PL
from .dialogs import _foot, _hint, _label, _title
from .theme import C, icon
from .widgets import LenEdit, Seg

PHOTO_FILTER = "Photos (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff *.heic);;All files (*)"
LOAD_SIDE = 2400             # photos are scaled to this long side before anything else
TOOL_COLORS = ["#f2a516", "#3fb3e8", "#7fd36a", "#ef6c8b", "#b48cf0", "#4fd1c5", "#f37f3b", "#d9d34a"]


def qimage_rgb(img, side=LOAD_SIDE):
    if img.isNull():
        return None
    if max(img.width(), img.height()) > side:
        img = img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    a = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w * 3]
    return a.reshape(h, w, 3).copy()


def rgb_qimage(a):
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()


class PhotoView(QWidget):
    """Shows either the photo with the paper's corners (draggable), or the flattened sheet with each
    tool's outline numbered."""
    cornersMoved = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 420)
        self.setMouseTracking(True)
        self.mode = "tools"
        self.photo = None          # QImage
        self.corners = None        # [(x, y)] in photo pixels
        self.sheet = None          # QImage of the flattened sheet
        self.sheet_mm = (1.0, 1.0)
        self.tools = []
        self.use = []
        self.msg = "Choose a photo of your tools laid on a sheet of paper."
        self._drag = None

    def _frame(self, w, h):
        r = QRectF(self.rect()).adjusted(14, 14, -14, -14)
        s = min(r.width() / max(w, 1e-6), r.height() / max(h, 1e-6))
        return s, r.left() + (r.width() - w * s) / 2, r.top() + (r.height() - h * s) / 2

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QPen(QColor(C["line"]), 1))
        p.setBrush(QColor(C["mat"]))
        p.drawRoundedRect(r, 6, 6)
        if self.mode == "paper" and self.photo is not None:
            s, ox, oy = self._frame(self.photo.width(), self.photo.height())
            p.drawImage(QRectF(ox, oy, self.photo.width() * s, self.photo.height() * s), self.photo)
            if self.corners:
                pts = [QPointF(ox + x * s, oy + y * s) for x, y in self.corners]
                pen = QPen(QColor(C["select"]), 2)
                p.setPen(pen)
                p.setBrush(QColor(242, 165, 22, 40))
                p.drawPolygon(QPolygonF(pts))
                for i, q in enumerate(pts):
                    p.setBrush(QColor("#ffffff"))
                    p.setPen(QPen(QColor(C["select"]), 2.5))
                    p.drawEllipse(q, 8, 8)
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(20, 10, -20, -14), Qt.AlignBottom | Qt.AlignHCenter | Qt.TextWordWrap,
                       "Drag the four circles onto the corners of the paper.")
            return
        if self.sheet is None:
            p.setPen(QColor(C["matInk"]))
            p.drawText(r.adjusted(30, 30, -30, -30), Qt.AlignCenter | Qt.TextWordWrap, self.msg)
            return
        W, H = self.sheet_mm
        s, ox, oy = self._frame(W, H)
        p.drawImage(QRectF(ox, oy, W * s, H * s), self.sheet)
        p.fillRect(QRectF(ox, oy, W * s, H * s), QColor(20, 26, 30, 60))
        f = QFont(p.font())
        f.setBold(True)
        f.setPointSizeF(10)
        p.setFont(f)
        for i, t in enumerate(self.tools):
            col = QColor(TOOL_COLORS[i % len(TOOL_COLORS)])
            on = self.use[i] if i < len(self.use) else True
            path = QPainterPath()
            for k, (x, y) in enumerate(t["pts"]):
                q = QPointF(ox + x * s, oy + y * s)
                path.moveTo(q) if k == 0 else path.lineTo(q)
            path.closeSubpath()
            fill = QColor(col)
            fill.setAlpha(80 if on else 20)
            pen = QPen(col if on else QColor("#9aa3a9"), 2 if on else 1, Qt.SolidLine if on else Qt.DashLine)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(fill)
            p.drawPath(path)
            bx, by, bw, bh = t["bbox"]
            c = QPointF(ox + (bx + bw / 2) * s, oy + (by + bh / 2) * s)
            p.setPen(Qt.NoPen)
            p.setBrush(col if on else QColor("#9aa3a9"))
            p.drawEllipse(c, 11, 11)
            p.setPen(QColor("#1d2326"))
            p.drawText(QRectF(c.x() - 11, c.y() - 11, 22, 22), Qt.AlignCenter, str(i + 1))
        if self.msg:
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(20, 10, -20, -14), Qt.AlignBottom | Qt.AlignHCenter | Qt.TextWordWrap, self.msg)

    # corner dragging
    def _corner_at(self, pos):
        if self.mode != "paper" or not self.corners or self.photo is None:
            return None
        s, ox, oy = self._frame(self.photo.width(), self.photo.height())
        for i, (x, y) in enumerate(self.corners):
            if math.hypot(ox + x * s - pos.x(), oy + y * s - pos.y()) < 14:
                return i
        return None

    def mousePressEvent(self, e):
        self._drag = self._corner_at(e.position())

    def mouseMoveEvent(self, e):
        if self._drag is None:
            self.setCursor(Qt.OpenHandCursor if self._corner_at(e.position()) is not None else Qt.ArrowCursor)
            return
        s, ox, oy = self._frame(self.photo.width(), self.photo.height())
        x = min(max((e.position().x() - ox) / s, 0), self.photo.width() - 1)
        y = min(max((e.position().y() - oy) / s, 0), self.photo.height() - 1)
        self.corners[self._drag] = (x, y)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.cornersMoved.emit()


class PhotoTraceDialog(QDialog):
    def __init__(self, parent, doc, settings=None):
        super().__init__(parent)
        self.setWindowTitle("Trace tools from a photo")
        self.setMinimumSize(1120, 700)
        self.doc = doc
        self.settings = settings
        self.rgb = None
        self.rect = None
        self.score = None
        self.edges = None
        self.ppm = 4.0
        self.found = []
        self.entries = []
        self.src_name = ""
        d = doc.d

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QWidget()
        hb = QHBoxLayout(body)
        hb.setContentsMargins(20, 18, 20, 16)
        hb.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(_title("Trace tools from a photo"))
        left.addWidget(_hint("Lay your tools on a sheet of plain paper on a darker table, with a little gap "
                             "between them. Take one photo from above with all four corners of the paper in view. "
                             "The paper sets the size, so there's nothing to measure."))
        pick = QPushButton(icon("photo"), " Choose a photo…")
        pick.setToolTip("Pick a photo of your tools lying on a sheet of paper")
        pick.clicked.connect(self._choose)
        left.addWidget(pick)
        self.src = _hint("")
        left.addWidget(self.src)

        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        r = 0
        self.paper = QComboBox()
        for k, name, a, b in PH.PAPERS:
            self.paper.addItem(name, k)
        last = settings.value("photo/paper", "letter") if settings else "letter"
        self.paper.setCurrentIndex(max(0, self.paper.findData(last)))
        self.paper.setToolTip("The size of the sheet under the tools. It sets the scale, so pick the right one.")
        g.addWidget(QLabel("Paper"), r, 0)
        g.addWidget(self.paper, r, 1, 1, 3)
        r += 1
        self.pw = LenEdit(doc, 279.4)
        self.ph = LenEdit(doc, 215.9)
        self.pw.setToolTip("Long side of your sheet")
        self.ph.setToolTip("Short side of your sheet")
        self.pw_l, self.ph_l = QLabel("Long side"), QLabel("Short side")
        g.addWidget(self.pw_l, r, 0)
        g.addWidget(self.pw, r, 1)
        g.addWidget(self.ph_l, r, 2)
        g.addWidget(self.ph, r, 3)
        r += 1
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(0, 100)
        self.sens.setValue(70)
        self.sens.setToolTip("Raise it if parts of a tool are missing (light or shiny tools); lower it if "
                             "shadows or marks on the paper are picked up")
        g.addWidget(QLabel("Sensitivity"), r, 0)
        g.addWidget(self.sens, r, 1, 1, 3)
        r += 1
        left.addLayout(g)

        left.addWidget(_label("Make"))
        self.layout_group = QButtonGroup(self)
        for key, text, tip in (
                ("lay", "One tray, tools where they lay", "A single tray with every pocket where the tool lay on "
                                                         "the paper. Arrange them on the paper the way you want them."),
                ("rows", "One tray, packed in neat rows", "A single tray with the tools turned lengthwise and "
                                                          "packed in rows, biggest first"),
                ("each", "A separate holder for each tool", "One holder per tool, each added to My holders")):
            rb = QRadioButton(text)
            rb.setToolTip(tip)
            rb.setProperty("key", key)
            rb.setChecked(key == "lay")
            self.layout_group.addButton(rb)
            left.addWidget(rb)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        r = 0
        self.name = QLineEdit("Traced tools")
        self.name.setToolTip("Name of the tray in My holders")
        g.addWidget(QLabel("Tray name"), r, 0)
        g.addWidget(self.name, r, 1, 1, 3)
        r += 1
        self.clear = LenEdit(doc, 1.5)
        self.clear.setToolTip("Extra room round each tool so it drops in and lifts out easily")
        self.gap = LenEdit(doc, 6.0)
        self.gap.setToolTip("Plastic left between neighbouring pockets when packing in rows")
        g.addWidget(QLabel("Clearance"), r, 0)
        g.addWidget(self.clear, r, 1)
        g.addWidget(QLabel("Gap"), r, 2)
        g.addWidget(self.gap, r, 3)
        r += 1
        self.width = LenEdit(doc, None, placeholder_mm=None)
        self.width.e.setPlaceholderText("auto")
        self.width.setToolTip("Widest a packed tray may be. Leave empty to pick a squarish shape.")
        self.thick = LenEdit(doc, 18.0)
        self.thick.setToolTip("How thick most of the tools are. Change single tools in the list.")
        g.addWidget(QLabel("Tray width"), r, 0)
        g.addWidget(self.width, r, 1)
        g.addWidget(QLabel("Thickness"), r, 2)
        g.addWidget(self.thick, r, 3)
        r += 1
        left.addLayout(g)
        self.notch = QCheckBox("Finger notch beside each tool")
        self.notch.setChecked(True)
        self.notch.setToolTip("A round scoop at the side of each pocket so you can get a finger under the tool")
        left.addWidget(self.notch)
        self.info = _hint("")
        left.addWidget(self.info)
        self.err = QLabel("")
        self.err.setObjectName("Warn")
        self.err.setWordWrap(True)
        left.addWidget(self.err)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(360)
        hb.addWidget(lw)

        right = QVBoxLayout()
        right.setSpacing(8)
        top = QHBoxLayout()
        self.viewseg = Seg([("tools", "Tools found"), ("paper", "Paper corners")], "tools")
        self.viewseg.setFixedWidth(260)
        self.viewseg.setToolTip("See the tools found on the flattened paper, or adjust where the paper's corners are")
        self.viewseg.changed.connect(self._view_mode)
        top.addWidget(self.viewseg)
        top.addStretch(1)
        right.addLayout(top)
        self.view = PhotoView()
        self.view.cornersMoved.connect(self._corners_moved)
        right.addWidget(self.view, 1)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Use", "#", "Name", "Size", "Thickness"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        for c, wdt in ((0, 44), (1, 30), (3, 130), (4, 96)):
            self.table.setColumnWidth(c, wdt)
        self.table.setFixedHeight(170)
        self.table.setToolTip("One row per tool found. Untick a tool to leave it out, name it, and type its "
                              "thickness: the pocket is cut to about 60% of it.")
        self.table.itemChanged.connect(self._table_changed)
        right.addWidget(self.table)
        hb.addLayout(right, 1)
        outer.addWidget(body, 1)
        foot, self.ok = _foot(self, "Add to my holders", self._accept)
        self.ok.setEnabled(False)
        outer.addWidget(foot)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._segment)
        self.sens.valueChanged.connect(lambda _v: self.timer.start())
        self.paper.currentIndexChanged.connect(self._paper_changed)
        self.pw.committed.connect(lambda _v: self._paper_changed())
        self.ph.committed.connect(lambda _v: self._paper_changed())
        for le in (self.clear, self.gap, self.width, self.thick):
            le.committed.connect(lambda _v: self._summary())
        self.layout_group.buttonClicked.connect(lambda _b: self._summary())
        self.notch.toggled.connect(lambda _v: self._summary())
        self._paper_fields()

    # ------------------------------------------------------------ inputs
    def _num(self, le, default):
        t = le.e.text().strip()
        if not t:
            return default
        v = M.parse_length(self.doc.d, t)
        return default if v is None else v

    def _paper_mm(self):
        k = self.paper.currentData()
        if k == "custom":
            return self._num(self.pw, 0.0), self._num(self.ph, 0.0)
        _, a, b = PH.PAPER[k]
        return a, b

    def _paper_fields(self):
        custom = self.paper.currentData() == "custom"
        for w in (self.pw, self.ph, self.pw_l, self.ph_l):
            w.setVisible(custom)

    def _paper_changed(self, *_):
        self._paper_fields()
        if self.settings:
            self.settings.setValue("photo/paper", self.paper.currentData())
        if self.rgb is not None and self.view.corners:
            self._flatten()

    def _choose(self):
        start = self.settings.value("photo/folder", "") if self.settings else ""
        path, _ = QFileDialog.getOpenFileName(self, "Choose a photo of tools on paper",
                                              start or os.path.expanduser("~"), PHOTO_FILTER)
        if path:
            if self.settings:
                self.settings.setValue("photo/folder", os.path.dirname(path))
            self.load_path(path)

    def load_path(self, path):
        self.err.setText("")
        img = QImage(path)
        rgb = qimage_rgb(img)
        if rgb is None:
            self.err.setText("That picture couldn't be opened. Try a JPEG or PNG.")
            return
        self.src_name = os.path.basename(path)
        self.load_rgb(rgb)

    def load_rgb(self, rgb):
        self.rgb = rgb
        self.view.photo = rgb_qimage(rgb)
        found = PH.find_paper(rgb)
        h, w = rgb.shape[:2]
        if found is None:
            self.view.corners = [(w * .12, h * .12), (w * .88, h * .12), (w * .88, h * .88), (w * .12, h * .88)]
            self.err.setText("Couldn't find the paper. Drag the four circles onto its corners.")
            self._view_mode("paper")
            self.viewseg.set("paper")
            return
        self.view.corners = list(found["corners"])
        if not found.get("inside", True):
            self.err.setText("The paper seems to run off the edge of the photo, so the size may be wrong. "
                             "Take the photo from further away, with all four corners in view.")
        elif found["score"] < 0.6:
            self.err.setText("The paper's outline isn't clear. Check its corners under Paper corners.")
        self.src.setText("Photo: %s" % (self.src_name or "pasted"))
        self._flatten()

    def _corners_moved(self):
        self.err.setText("")
        self._flatten()

    def _view_mode(self, m):
        self.view.mode = m
        self.view.update()

    # ------------------------------------------------------------ processing
    def _flatten(self):
        W, H = self._paper_mm()
        if W < 50 or H < 50:
            self.err.setText("Enter the size of your sheet.")
            return
        Hm, pw, ph = PH.paper_frame(self.view.corners, W, H)
        self.ppm = 4.0 if pw * ph < 75000 else 3.0 if pw * ph < 160000 else 2.2
        self.rect = PH.rectify(self.rgb, Hm, pw, ph, self.ppm)
        self.score = PH.tool_score(self.rect, self.ppm)
        self.edges = PH.edge_map(self.rect, self.ppm)
        self.view.sheet = rgb_qimage(self.rect)
        self.view.sheet_mm = (pw, ph)
        self._segment()

    def _segment(self):
        if self.rect is None:
            return
        m = PH.segment(self.rect, self.ppm, self.sens.value() / 100.0, self.score, self.edges)
        old = {i: (self.table.item(i, 2).text() if self.table.item(i, 2) else "") for i in range(self.table.rowCount())}
        self.found = PH.find_tools(m, self.ppm)
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.found))
        d = self.doc.d
        thick = self._num(self.thick, 18.0)
        for i, t in enumerate(self.found):
            use = QTableWidgetItem("")
            use.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            use.setCheckState(Qt.Checked)
            use.setToolTip("Untick to leave this one out")
            self.table.setItem(i, 0, use)
            n = QTableWidgetItem(str(i + 1))
            n.setFlags(Qt.ItemIsEnabled)
            n.setForeground(QColor(TOOL_COLORS[i % len(TOOL_COLORS)]).darker(130))
            self.table.setItem(i, 1, n)
            self.table.setItem(i, 2, QTableWidgetItem(old.get(i) or "Tool %d" % (i + 1)))
            sz = QTableWidgetItem("%s × %s%s" % (M.to_units(d, t["length"]), M.with_unit(d, t["width"]),
                                                 "  · off the paper" if t["edge"] else ""))
            sz.setFlags(Qt.ItemIsEnabled)
            self.table.setItem(i, 3, sz)
            self.table.setItem(i, 4, QTableWidgetItem(M.to_units(d, thick)))
        self.table.blockSignals(False)
        if self.view.mode == "paper" and self.found:
            self.view.mode = "tools"
            self.viewseg.set("tools")
        self._summary()

    def _table_changed(self, _item):
        self._summary()

    def _rows(self):
        out = []
        d = self.doc.d
        thick = self._num(self.thick, 18.0)
        for i, t in enumerate(self.found):
            it = self.table.item(i, 0)
            if it is None or it.checkState() != Qt.Checked:
                continue
            name = (self.table.item(i, 2).text().strip() if self.table.item(i, 2) else "") or "Tool %d" % (i + 1)
            tv = M.parse_length(d, self.table.item(i, 4).text()) if self.table.item(i, 4) else None
            th = tv if tv and tv > 0 else thick
            depth = round(min(60.0, max(3.0, th * 0.6)), 1)
            out.append(dict(t, name=name, depth=depth, up=round(max(0.0, th - depth), 1)))
        return out

    def _layout(self):
        b = self.layout_group.checkedButton()
        return b.property("key") if b else "lay"

    def _summary(self):
        self.view.tools = self.found
        self.view.use = [(self.table.item(i, 0) is not None and self.table.item(i, 0).checkState() == Qt.Checked)
                         for i in range(len(self.found))]
        self.view.msg = "" if self.found else "No tools found. Raise the sensitivity, or check the paper's corners."
        self.view.update()
        rows = self._rows()
        self.entries = []
        self.ok.setEnabled(False)
        d = self.doc.d
        if not rows:
            self.info.setText("")
            return
        lay = self._layout()
        clr = self._num(self.clear, 1.5)
        gap = max(2.0, self._num(self.gap, 6.0))
        wd = self._num(self.width, 0.0) or None
        try:
            if lay == "each":
                for t in rows:
                    p = PH.make_tray([t], "rows", clearance=clr, gap=gap, notch=self.notch.isChecked())
                    self.entries.append(self._entry(t["name"], p))
            else:
                p = PH.make_tray(rows, lay, clearance=clr, gap=gap, width=wd, notch=self.notch.isChecked())
                self.entries.append(self._entry(self.name.text().strip() or "Traced tools", p))
        except ValueError as e:
            self.err.setText(str(e))
            return
        edge = sum(1 for t in rows if t["edge"])
        if lay == "each":
            txt = "%d holders, one per tool." % len(self.entries)
        else:
            e = self.entries[0]
            txt = "Tray %s × %s, %s tall, %d pocket%s." % (
                M.to_units(d, e["p"]["ow"]), M.to_units(d, e["p"]["od"]), M.with_unit(d, e["h"]), len(rows),
                "" if len(rows) == 1 else "s")
            if not self.doc.fits_bed(e["p"]["ow"], e["p"]["od"]):
                txt += " Bigger than your print bed, so it prints in pieces."
        if edge:
            txt += " %d tool%s run%s off the paper, so %s outline%s cut short." % (
                edge, "" if edge == 1 else "s", "s" if edge == 1 else "", "its" if edge == 1 else "their",
                " is" if edge == 1 else "s are")
        self.info.setText(txt)
        self.ok.setEnabled(True)

    def _entry(self, name, p):
        depth = max(t["depth"] for t in p["tools"])
        up = max(t.get("up", 0.0) for t in p["tools"])
        p["src"] = "a photo"
        return {"key": "t%d%03d" % (int(time.time() * 1000), len(self.entries)), "cat": "custom", "name": name[:60],
                "desc": "Traced from a photo, %d pocket%s" % (len(p["tools"]), "" if len(p["tools"]) == 1 else "s"),
                "geo": "tray", "p": p, "h": round(depth + p.get("floor", 3.0), 2), "up": up, "through": False,
                "custom": True}

    def _accept(self):
        if self.entries:
            self.accept()
