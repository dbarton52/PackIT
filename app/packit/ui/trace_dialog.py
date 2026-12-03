"""Trace a tool outline: from a photo (tool on plain paper, shot from straight
above), a DXF drawing, or a 3D scan. The result is a holder with a pocket shaped
like the tool, added to My holders."""

import os
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QSlider, QVBoxLayout, QWidget)

from .. import model as M
from .. import poly as PL
from .. import trace as TR
from .dialogs import _foot, _hint, _label, _title
from .theme import C, icon
from .widgets import LenEdit

FILTER = ("Tool pictures and drawings (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff *.svg *.dxf *.stl *.obj *.3mf *.ply);;"
          "Photos (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff *.svg);;DXF drawings (*.dxf);;"
          "3D scans (*.stl *.obj *.3mf *.ply);;All files (*)")


def qimage_to_rgb(img, max_side=TR.MAX_SIDE):
    if img.isNull():
        return None
    if max(img.width(), img.height()) > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    a = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w * 3]
    return a.reshape(h, w, 3).copy()


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 380)
        self.img = None            # QImage shown under the outline (photos only)
        self.outline = None        # list of points in image pixels or drawing units
        self.extent = None         # (x0, y0, w, h) of what to frame
        self.msg = "Choose a photo, DXF drawing or 3D scan of the tool."

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QPen(QColor(C["line"]), 1))
        p.setBrush(QColor(C["mat"]))
        p.drawRoundedRect(r, 6, 6)
        if self.extent is None:
            p.setPen(QColor(C["matInk"]))
            p.drawText(r.adjusted(20, 20, -20, -20), Qt.AlignCenter | Qt.TextWordWrap, self.msg)
            return
        x0, y0, w, h = self.extent
        s = min((r.width() - 28) / max(w, 1e-6), (r.height() - 28) / max(h, 1e-6))
        ox = r.left() + (r.width() - w * s) / 2 - x0 * s
        oy = r.top() + (r.height() - h * s) / 2 - y0 * s
        if self.img is not None:
            p.drawImage(QRectF(ox, oy, self.img.width() * s, self.img.height() * s), self.img)
            p.fillRect(QRectF(ox, oy, self.img.width() * s, self.img.height() * s), QColor(20, 26, 30, 70))
        if self.outline:
            path = QPainterPath()
            for i, (x, y) in enumerate(self.outline):
                q = QPointF(ox + x * s, oy + y * s)
                path.moveTo(q) if i == 0 else path.lineTo(q)
            path.closeSubpath()
            p.setBrush(QColor(242, 165, 22, 70))
            pen = QPen(QColor(C["select"]), 2)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPath(path)
        elif self.msg:
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(20, 20, -20, -20), Qt.AlignBottom | Qt.AlignHCenter | Qt.TextWordWrap, self.msg)


class TraceDialog(QDialog):
    def __init__(self, parent, doc):
        super().__init__(parent)
        self.setWindowTitle("Trace a tool outline")
        self.setMinimumSize(900, 600)
        self.doc = doc
        self.kind = None
        self.gray = None
        self.raw = None             # outline straight from the source (pixels or drawing units)
        self._contour_key = None
        self._contour = None
        self.scan_height = None
        self.entry = None
        self.src_name = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QWidget()
        hb = QHBoxLayout(body)
        hb.setContentsMargins(20, 18, 20, 16)
        hb.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(_title("Trace a tool outline"))
        left.addWidget(_hint("Lay the tool on plain white paper and take the photo from straight above, with no "
                             "shadows. A DXF drawing or a 3D scan works too."))
        pick = QPushButton(icon("photo"), " Choose a photo, drawing or scan…")
        pick.clicked.connect(self._choose)
        left.addWidget(pick)
        self.src = _hint("")
        left.addWidget(self.src)

        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        r = 0
        self.name = QLineEdit("Traced tool")
        g.addWidget(QLabel("Name"), r, 0)
        g.addWidget(self.name, r, 1)
        r += 1
        self.len_label = QLabel("Tool length")
        self.length = LenEdit(doc, 250.0)
        self.length.setToolTip("The tool's longest dimension, measured with a ruler. It sets the photo's scale.")
        self.length.committed.connect(lambda _v: self._rebuild())
        g.addWidget(self.len_label, r, 0)
        g.addWidget(self.length, r, 1)
        r += 1
        self.units_label = QLabel("Drawing units")
        self.units = QComboBox()
        self.units.addItem("Millimetres", 1.0)
        self.units.addItem("Inches", M.IN)
        self.units.currentIndexChanged.connect(lambda _i: self._rebuild())
        g.addWidget(self.units_label, r, 0)
        g.addWidget(self.units, r, 1)
        r += 1
        self.thr_label = QLabel("Sensitivity")
        self.thr = QSlider(Qt.Horizontal)
        self.thr.setRange(5, 250)
        self.thr.setValue(128)
        self.thr.setToolTip("Raise it if parts of the tool are missing; lower it if shadows are caught")
        g.addWidget(self.thr_label, r, 0)
        g.addWidget(self.thr, r, 1)
        r += 1
        self.smooth_label = QLabel("Smoothing")
        self.smooth = QSlider(Qt.Horizontal)
        self.smooth.setRange(0, 12)
        self.smooth.setValue(4)
        g.addWidget(self.smooth_label, r, 0)
        g.addWidget(self.smooth, r, 1)
        r += 1
        self.invert = QCheckBox("Light tool on a dark background")
        g.addWidget(self.invert, r, 0, 1, 2)
        r += 1
        self.clear = LenEdit(doc, 1.5)
        self.clear.setToolTip("Extra room around the tool so it drops in easily")
        self.clear.committed.connect(lambda _v: self._rebuild())
        g.addWidget(QLabel("Clearance"), r, 0)
        g.addWidget(self.clear, r, 1)
        r += 1
        self.depth = LenEdit(doc, 14.0)
        self.depth.setToolTip("How deep the pocket is. About half the tool's thickness holds it well.")
        self.depth.committed.connect(lambda _v: self._rebuild())
        g.addWidget(QLabel("Pocket depth"), r, 0)
        g.addWidget(self.depth, r, 1)
        r += 1
        self.up = LenEdit(doc, 10.0)
        self.up.setToolTip("How far the tool stands above the holder's top, for the lid check")
        g.addWidget(QLabel("Tool sticks up"), r, 0)
        g.addWidget(self.up, r, 1)
        r += 1
        self.notch = QCheckBox("Finger notch to lift the tool out")
        self.notch.setChecked(True)
        self.notch.toggled.connect(lambda _v: self._rebuild())
        g.addWidget(self.notch, r, 0, 1, 2)
        left.addLayout(g)
        self.size = QLabel("")
        self.size.setWordWrap(True)
        left.addWidget(_label("Result"))
        left.addWidget(self.size)
        self.err = QLabel("")
        self.err.setObjectName("Warn")
        self.err.setWordWrap(True)
        left.addWidget(self.err)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        hb.addWidget(lw)
        self.preview = Preview()
        hb.addWidget(self.preview, 1)
        outer.addWidget(body, 1)
        foot, self.ok = _foot(self, "Add to my holders", self._accept)
        self.ok.setEnabled(False)
        outer.addWidget(foot)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self._retrace)
        self.thr.valueChanged.connect(lambda _v: self.timer.start())
        self.smooth.valueChanged.connect(lambda _v: self.timer.start())
        self.invert.toggled.connect(lambda _v: self.timer.start())
        self._show_controls()

    # ------------------------------------------------------------ sources
    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a photo, drawing or scan", os.path.expanduser("~"), FILTER)
        if path:
            self.load_path(path)

    def load_path(self, path):
        self.err.setText("")
        kind = TR.source_kind(path)
        self.src_name = os.path.basename(path)
        base = os.path.splitext(self.src_name)[0].replace("_", " ").strip()
        if self.name.text() in ("", "Traced tool") and base and not base.lower().startswith(("img", "dsc", "pxl")):
            self.name.setText(base[:40])
        try:
            if kind == "image":
                img = QImage(path)
                rgb = qimage_to_rgb(img)
                if rgb is None:
                    raise ValueError("That picture couldn't be opened.")
                self.gray = TR.to_gray(rgb)
                self.preview.img = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3,
                                          QImage.Format_RGB888).copy()
                self.thr.blockSignals(True)
                t = TR.otsu(self.gray)
                # the tool is whichever side of the threshold is smaller and away from the edges
                self.invert.blockSignals(True)
                self.invert.setChecked(bool((self.gray > t).mean() < 0.5 and
                                            np.median(np.concatenate([self.gray[0], self.gray[-1]])) < t))
                self.invert.blockSignals(False)
                self.thr.setValue(int(t))
                self.thr.blockSignals(False)
                self._contour_key = None
                self.kind = "image"
                self.src.setText("Photo: %s" % self.src_name)
                self._retrace()
            elif kind == "dxf":
                self.raw = TR.dxf_outline(path)
                self.preview.img = None
                self.kind = "dxf"
                self.src.setText("DXF drawing: %s" % self.src_name)
                self._rebuild()
            else:
                pts, height = TR.mesh_outline(path)
                self.raw = pts
                self.scan_height = height
                self.preview.img = None
                self.kind = "mesh"
                d = max(3.0, min(60.0, round(height * 0.5, 1)))
                self.depth.e.setText(M.to_units(self.doc.d, d))
                self.depth._start = self.depth.e.text()
                self.src.setText("3D scan: %s, %s thick" % (self.src_name, M.with_unit(self.doc.d, height)))
                self._rebuild()
        except Exception as e:
            self.kind = None
            self.raw = None
            self.preview.extent = None
            self.preview.msg = "Couldn't read that file."
            self.err.setText(str(e) or "Couldn't read that file.")
            self.ok.setEnabled(False)
            self.preview.update()
        self._show_controls()

    def _show_controls(self):
        k = self.kind
        for w in (self.len_label, self.length, self.thr_label, self.thr, self.smooth_label, self.smooth, self.invert):
            w.setVisible(k in (None, "image"))
        for w in (self.units_label, self.units):
            w.setVisible(k == "dxf")

    # ------------------------------------------------------------ tracing
    def _retrace(self):
        if self.kind != "image" or self.gray is None:
            return
        key = (self.thr.value(), self.invert.isChecked())
        if key != self._contour_key:
            mask = self.gray > key[0] if key[1] else self.gray < key[0]
            found = TR.largest_blob(mask)
            self._contour = TR.moore(found[0], found[1], found[2]) if found else None
            self._contour_key = key
        c = self._contour
        if not c or len(c) < 8:
            self.raw = None
        else:
            sm = self.smooth.value() * 0.5
            self.raw = PL.simplify(c, sm) if sm > 0 else list(c)
        self._rebuild()

    def _num(self, le, default):
        v = M.parse_length(self.doc.d, le.e.text())
        return default if v is None else v

    def _rebuild(self):
        pv = self.preview
        self.entry = None
        self.ok.setEnabled(False)
        if self.kind == "image":
            pv.extent = (0, 0, self.gray.shape[1], self.gray.shape[0])
        if not self.raw or len(self.raw) < 3:
            pv.outline = None
            pv.msg = "No tool found. Try the sensitivity slider, or tick the dark background box."
            self.size.setText("")
            pv.update()
            return
        pv.outline = self.raw
        if self.kind != "image":
            pv.extent = PL.bbox(self.raw)
        pv.msg = ""
        pv.update()
        try:
            if self.kind == "image":
                L = self._num(self.length, 0)
                if L <= 0:
                    raise ValueError("Enter the tool's length so the photo can be scaled.")
                params = TR.holder_params(self.raw, length_mm=L, clearance=self._num(self.clear, 1.5),
                                          notch=self.notch.isChecked(), depth=self._num(self.depth, 14.0))
            else:
                sc = self.units.currentData() if self.kind == "dxf" else 1.0
                params = TR.holder_params(self.raw, scale=sc, clearance=self._num(self.clear, 1.5),
                                          notch=self.notch.isChecked(), depth=self._num(self.depth, 14.0))
        except ValueError as e:
            self.size.setText("")
            self.err.setText(str(e))
            return
        self.err.setText("")
        params["src"] = {"image": "a photo", "dxf": "a DXF drawing", "mesh": "a 3D scan"}[self.kind]
        if params["ow"] > 900 or params["od"] > 900:
            self.err.setText("That comes out over %s long. Check the tool length or the drawing units." %
                             M.with_unit(self.doc.d, 900))
            return
        depth = params["depth"]
        x0, y0, w, h = PL.bbox(params["pts"])
        d = self.doc.d
        self.size.setText("Pocket %s × %s, %s deep.\nHolder %s × %s, %s tall." % (
            M.to_units(d, w), M.with_unit(d, h), M.with_unit(d, depth), M.to_units(d, params["ow"]),
            M.with_unit(d, params["od"]), M.with_unit(d, depth + 6)))
        self.entry = {"key": "t%d" % int(time.time() * 1000), "cat": "custom",
                      "name": self.name.text().strip() or "Traced tool", "desc": "Traced", "geo": "outline",
                      "p": params, "h": round(depth + 6, 2), "up": max(0.0, self._num(self.up, 10.0)),
                      "through": False, "custom": True}
        self.ok.setEnabled(True)

    def _accept(self):
        if not self.entry:
            return
        self.entry["name"] = self.name.text().strip() or "Traced tool"
        self.entry["up"] = max(0.0, self._num(self.up, 10.0))
        self.accept()
