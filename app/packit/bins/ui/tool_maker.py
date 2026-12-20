"""Adding tools to the library: from a 3D scan, from photos, or from caliper numbers.
Also prints the marker sheet the photo method needs."""

import math
import os
import traceback

import numpy as np
from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import meshio
from .. import model as M
from .. import orient as O
from .. import toolshape as TS
from . import tool_library as TL
from .theme import C


# ------------------------------------------------------------------ shared bits
class ShapePreview(QWidget):
    """Top view (shaded by how deep the underside reaches) and side view of a tool shape."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.shape = None
        self.msg = ""
        self.setMinimumSize(420, 260)
        self._img = None

    def set_shape(self, shape, msg=""):
        self.shape, self.msg = shape, msg
        self._img = None
        if shape is not None:
            try:
                _, t, m, *_ = TS.grids(shape)
                b, miss = TS.floor_map(shape)
                h = float(np.nanmax(t)) if m.any() else 1.0
                v = np.where(m, 255 - np.clip(b / max(h, 1e-6), 0, 1) * 170, 0).astype(np.uint8)[::-1].copy()
                a = np.where(m[::-1], 255, 0).astype(np.uint8)
                rgba = np.dstack([np.where(miss[::-1], 236, v * 0.72).astype(np.uint8),
                                  np.where(miss[::-1], 146, v * 0.84).astype(np.uint8),
                                  np.where(miss[::-1], 60, v * 0.76).astype(np.uint8), a]).astype(np.uint8)
                rgba = np.ascontiguousarray(rgba)
                self._img = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.shape[1] * 4,
                                   QImage.Format_RGBA8888).copy()
            except Exception:
                traceback.print_exc()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#f7f9f8"))
        p.setPen(QPen(QColor(C["line"]), 1))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        if self.shape is None:
            p.setPen(QColor(C["ink3"]))
            p.drawText(self.rect().adjusted(12, 12, -12, -12), Qt.AlignCenter | Qt.TextWordWrap,
                       self.msg or "The tool will show here.")
            return
        sh = self.shape
        W, H = self.width(), self.height()
        top_r = QRectF(12, 26, W - 24, (H - 50) * 0.62)
        side_r = QRectF(12, top_r.bottom() + 22, W - 24, H - top_r.bottom() - 34)
        L, Wd, Hh = sh["size"]
        s = min(top_r.width() / max(L, 1), top_r.height() / max(Wd, 1), side_r.height() / max(Hh, 1) * 1.0,
                side_r.width() / max(L, 1))
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.setPen(QColor(C["ink2"]))
        p.drawText(QPointF(12, 18), "From above (darker = deeper underneath, orange = no underside in the scan)   %.1f × %.1f mm" % (L, Wd))
        p.drawText(QPointF(12, top_r.bottom() + 16), "From the side   %.1f mm tall" % Hh)
        cx, cy = top_r.center().x(), top_r.center().y()
        if self._img is not None:
            b, t, m, x0, y0, res = TS.grids(sh)
            ny, nx = m.shape
            tgt = QRectF(cx + (x0 - res / 2) * s, cy - (y0 + (ny - 0.5) * res) * s, nx * res * s, ny * res * s)
            p.drawImage(tgt, self._img)
        to = lambda x, y: QPointF(cx + x * s, cy - y * s)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#1b2226"), 1.2))
        p.drawPath(TL.outline_path(sh["outline"], to))
        # side view: lowest underside and highest top along the length
        _, t, m, x0, y0, res = TS.grids(sh)
        b, _ = TS.floor_map(sh)
        cols = m.any(axis=0)
        if cols.any():
            xs = x0 + np.arange(m.shape[1]) * res
            lo = np.where(cols, np.nanmin(np.where(m, b, np.inf), axis=0), np.nan)
            hi = np.where(cols, np.nanmax(np.where(m, t, -np.inf), axis=0), np.nan)
            base = side_r.bottom() - 4
            path = QPainterPath()
            idx = np.nonzero(cols)[0]
            for k, i in enumerate(idx):
                q = QPointF(cx + xs[i] * s, base - hi[i] * s)
                path.moveTo(q) if k == 0 else path.lineTo(q)
            for i in idx[::-1]:
                path.lineTo(QPointF(cx + xs[i] * s, base - lo[i] * s))
            path.closeSubpath()
            p.setPen(QPen(QColor("#33483c"), 1))
            p.setBrush(QColor("#9ab79f"))
            p.drawPath(path)
            p.setPen(QPen(QColor(C["line2"]), 1, Qt.DashLine))
            p.drawLine(QPointF(side_r.left(), base), QPointF(side_r.right(), base))


class NameRow(QWidget):
    def __init__(self, name="", category="Other"):
        super().__init__()
        g = QHBoxLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit(name)
        self.name.setPlaceholderText("Name, e.g. #2 Phillips")
        self.cat = QComboBox()
        self.cat.addItems(TS.CATEGORIES)
        self.cat.setCurrentText(category if category in TS.CATEGORIES else "Other")
        g.addWidget(QLabel("Name"))
        g.addWidget(self.name, 2)
        g.addWidget(QLabel("Group"))
        g.addWidget(self.cat, 1)


def _hint(text):
    l = QLabel(text)
    l.setObjectName("Hint")
    l.setWordWrap(True)
    return l


def _num(text):
    try:
        v = float(str(text).replace(",", ".").replace("mm", "").strip())
        return v if math.isfinite(v) else None
    except ValueError:
        return None


class _MakerBase(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.saved = []
        self.shape = None
        self.lay = QVBoxLayout(self)
        self.btns = QDialogButtonBox()
        self.save_btn = self.btns.addButton("Save to my tools", QDialogButtonBox.AcceptRole)
        self.save_btn.setObjectName("Primary")
        self.btns.addButton(QDialogButtonBox.Cancel)
        self.btns.accepted.connect(self._save)
        self.btns.rejected.connect(self.reject)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.cord_cb = QCheckBox("This tool has a power cord: ask me where it comes out and where it should go")
        self.cord_cb.setToolTip("After saving, PackIT asks where the cord leaves the tool, where to keep the cord "
                                "(wrapped round the tool, in its own well, or in a shared bay) and how big that "
                                "space is. Every holder or tray you make with the tool gets it.")

    def accept(self):
        # ask the cord questions for each tool just saved, and keep the answers with it in My tools
        if self.cord_cb.isChecked() and self.saved:
            from .cord_dialog import CordSetupDialog
            units = getattr(getattr(self, "doc", None), "d", {}).get("units", "mm")
            for sh in self.saved:
                dlg = CordSetupDialog(self, sh, (sh.get("defaults") or {}), units)
                if dlg.exec() and dlg.result is not None:
                    sh["defaults"] = dict(sh.get("defaults") or {}, **dlg.result)
                    TL.save(sh)
        super().accept()

    def _say(self, text, bad=False):
        self.status.setText(text)
        self.status.setObjectName("Warn" if bad else "Note")
        self.status.setStyleSheet("color:%s" % (C["bad"] if bad else C["ink2"]))

    def _save(self):
        raise NotImplementedError


# ------------------------------------------------------------------ 3D scan
class ScanToolDialog(_MakerBase):
    def __init__(self, parent, doc, path=None):
        super().__init__(parent, "Add a tool from a 3D scan")
        self.doc = doc
        self.v = self.f = None
        self.R = np.eye(3)
        self.path = None
        self.resize(900, 640)
        top = QHBoxLayout()
        load = QPushButton("Load scan…")
        load.clicked.connect(self._pick)
        self.file = QLabel("No scan loaded. STL, OBJ, 3MF or PLY, in millimetres.")
        self.file.setObjectName("Hint")
        top.addWidget(load)
        top.addWidget(self.file, 1)
        self.lay.addLayout(top)
        body = QHBoxLayout()
        self.preview = ShapePreview()
        body.addWidget(self.preview, 3)
        side = QVBoxLayout()
        side.addWidget(_hint("The scan doesn't need to be closed. Where it caught the tool's underside, the pocket "
                             "follows it; where it's open at the bottom, the pocket goes straight down to its floor. "
                             "Crop the turntable and table out in Creality Scan before exporting."))
        g = QGridLayout()
        flat = QPushButton("Lay flat")
        flat.setToolTip("Rest it the way it would lie on a table, long side left to right")
        flat.clicked.connect(self._lay_flat)
        g.addWidget(flat, 0, 0, 1, 3)
        for i, (ax, tip) in enumerate((("X", "Turn 90° about X"), ("Y", "Turn 90° about Y"), ("Z", "Turn 90° about Z"))):
            b = QPushButton("%s 90°" % ax)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, ax=ax: self._turn(ax))
            g.addWidget(b, 1, i)
        flip = QPushButton("Upside down")
        flip.setToolTip("Use this if you scanned the tool's underside facing up")
        flip.clicked.connect(lambda: self._turn("X", 180))
        g.addWidget(flip, 2, 0, 1, 3)
        orient = QPushButton("Orient by clicking faces…")
        orient.setToolTip("Turn the scan in 3D, click a face you know (such as the striking end) and say which "
                          "way it points")
        orient.clicked.connect(self._orient)
        g.addWidget(orient, 3, 0, 1, 3)
        side.addLayout(g)
        self.round = QCheckBox("Round tool: rebuild it from its axis")
        self.round.setToolTip("For tools that are round all along (nail sets, punches, screwdrivers). PackIT finds "
                              "the centre line, measures the radius all along it and rebuilds the tool, so the "
                              "side the scanner couldn't see is filled in.")
        self.round.toggled.connect(self._round_toggled)
        side.addWidget(self.round)
        self.holes = QCheckBox("Keep holes through the tool (e.g. a wrench's ring end)")
        self.holes.toggled.connect(self._later)
        side.addWidget(self.holes)
        side.addWidget(QLabel("Check a size"))
        row = QHBoxLayout()
        self.which = QComboBox()
        self.which.addItems(["Length", "Width", "Height"])
        self.which.setToolTip("Pick a size to check against your calipers")
        self.meas = QLineEdit()
        self.meas.setPlaceholderText("caliper reading")
        self.meas.editingFinished.connect(self._later)
        row.addWidget(self.which)
        row.addWidget(self.meas)
        row.addWidget(QLabel("mm"))
        side.addLayout(row)
        side.addWidget(_hint("Measure the tool with calipers and type it here; the scan is scaled to match."))
        self.cut_btn = QPushButton("Edit cutout…")
        self.cut_btn.setToolTip("Fill gaps in the outline, smooth or straighten it, paint out stray bits of scan, "
                                "and choose how the pocket floor follows the underside")
        self.cut_btn.clicked.connect(self._edit_cutout)
        side.addWidget(self.cut_btn)
        side.addStretch(1)
        self.names = NameRow()
        side.addWidget(self.names)
        body.addLayout(side, 2)
        self.lay.addLayout(body, 1)
        self.lay.addWidget(self.cord_cb)
        self.lay.addWidget(self.status)
        self.lay.addWidget(self.btns)
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(150)
        self._t.timeout.connect(self._rebuild)
        if path:
            QTimer.singleShot(0, lambda: self._load(path))

    def _pick(self):
        start = self.parent().settings.value("file/modeldir", "") if hasattr(self.parent(), "settings") else ""
        path, _ = QFileDialog.getOpenFileName(self, "Load a 3D scan of the tool", start, meshio.READ_FILTER)
        if path:
            if hasattr(self.parent(), "settings"):
                self.parent().settings.setValue("file/modeldir", os.path.dirname(path))
            self._load(path)

    def _load(self, path):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            mesh = meshio.load_mesh(path)
        except Exception as e:
            mesh, err = None, str(e)
        else:
            err = None
        finally:
            QApplication.restoreOverrideCursor()
        if mesh is None or len(mesh[1]) == 0:
            self._say("Can't read %s: %s" % (os.path.basename(path), err or "no triangles in it."), True)
            return
        self.v, self.f = np.asarray(mesh[0], np.float64), np.asarray(mesh[1], np.int64)
        self.path = path
        self.file.setText(os.path.basename(path))
        ext = self.v.max(axis=0) - self.v.min(axis=0)
        if not self.names.name.text():
            self.names.name.setText(os.path.splitext(os.path.basename(path))[0][:40])
        if max(ext) < 2:
            self._say("That scan is under 2 mm across. If it was saved in metres or inches, scale it to millimetres "
                      "first.", True)
            return
        self._lay_flat()

    def _lay_flat(self):
        if self.v is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.R = TS.lay_flat(self.v, self.f)
            self._round_fit = None
            self.round.blockSignals(True)
            self.round.setChecked(False)
            self.round.blockSignals(False)
        except Exception as e:
            traceback.print_exc()
            self._say("Couldn't work out how it lies: %s" % e, True)
        finally:
            QApplication.restoreOverrideCursor()
        self._rebuild()

    def _turn(self, ax, deg=90):
        if self.v is None:
            return
        r = {"X": (deg, 0, 0), "Y": (0, deg, 0), "Z": (0, 0, deg)}[ax]
        self.R = TS.rot_xyz(*r) @ self.R
        if self.round.isChecked() and ax != "X":
            self.round.setChecked(False)
            return
        self._rebuild()

    def _later(self, *_):
        self._t.start()

    def _orient(self):
        if self.v is None:
            self._say("Load a scan first.", True)
            return
        from .orient_dialog import OrientDialog
        dlg = OrientDialog(self, self.v, self.f, self.R, path=self.path)
        if dlg.exec():
            self.R = dlg.R
            self._round_fit = dlg.round
            self.round.blockSignals(True)
            self.round.setChecked(dlg.round is not None)
            self.round.blockSignals(False)
            self._rebuild()

    def _round_toggled(self, on):
        self._round_fit = None
        if on and self.v is not None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._round_fit = O.round_tool(self.v, self.f, self.R)
                self.R = self._round_fit["R"]
            except Exception as e:
                traceback.print_exc()
                self._say("Couldn't find a round axis: %s" % e, True)
            finally:
                QApplication.restoreOverrideCursor()
        self._rebuild()

    def _scale(self):
        val = _num(self.meas.text())
        if not val or self.shape is None:
            return 1.0
        cur = self._raw_size[["Length", "Width", "Height"].index(self.which.currentText())]
        return val / cur if cur > 0 else 1.0

    def _rebuild(self):
        if self.v is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            src = {"type": "scan", "file": os.path.basename(self.path or "")}
            rf = getattr(self, "_round_fit", None)
            if self.round.isChecked() and rf is not None:
                src["round"] = True
                sh = TS.from_stations(self.names.name.text(), O.stations(rf["xs"], rf["rs"]), src)
            else:
                sh = TS.shape_from_mesh(self.v, self.f, self.R, 1.0, name=self.names.name.text(),
                                        keep_holes=self.holes.isChecked(), source=src)
            self._raw_size = sh["size"]
            self.shape = sh
            k = self._scale()
            if abs(k - 1) > 1e-4:
                if not 0.8 <= k <= 1.25:
                    self._say("That measurement is %.0f%% off the scan; check you picked the right size." %
                              (abs(k - 1) * 100), True)
                else:
                    self.shape = TS.resized(sh, k)
                    self.shape["source"]["scale"] = round(k, 5)
            cut = getattr(self, "_cut", None)
            if cut:
                edits, dfl, key = cut
                if key != self._cut_key():
                    edits = dict(edits, paint=[])         # brush strokes were for the scan as it lay before
                    self._cut = (edits, dfl, self._cut_key())
                self.shape = TS.edited(self.shape, edits)
                self.shape["defaults"] = dict(dfl)
            L, W, H = self.shape["size"]
            self.preview.set_shape(self.shape)
            if not self.status.text().startswith("That measurement"):
                msg = "%.1f × %.1f × %.1f mm. Use the turn buttons if it isn't lying the way it sits in a drawer." % (
                    L, W, H)
                share = TS.open_bottom_share(self.shape) if TS.floor_mode(self.shape) == "scan" else 0.0
                if share > 0.01:
                    msg += (" The scan has no underside under %d%% of the tool (orange), so its pocket goes straight "
                            "down there." % round(share * 100))
                self._say(msg)
        except Exception as e:
            traceback.print_exc()
            self.shape = None
            self.preview.set_shape(None, str(e))
            self._say(str(e), True)
        finally:
            QApplication.restoreOverrideCursor()

    def _cut_key(self):
        return (np.round(self.R, 6).tobytes(), self.meas.text(), self.which.currentText(), self.holes.isChecked(),
                self.round.isChecked())

    def _edit_cutout(self):
        if self.shape is None:
            self._say("Load a scan first.", True)
            return
        from .cutout_editor import CutoutEditor
        dlg = CutoutEditor(self, self.doc, self.shape)
        if dlg.exec() and dlg.result is not None:
            self._cut = (TS.edits_of(dlg.result), TS.defaults(dlg.result), self._cut_key())
            self._rebuild()

    def _save(self):
        if self.shape is None:
            self._say("Load a scan first.", True)
            return
        sh = dict(self.shape)
        sh["name"] = self.names.name.text().strip() or "Scanned tool"
        sh["category"] = self.names.cat.currentText()
        TL.save(sh)
        self.saved = [sh]
        self.accept()


# ------------------------------------------------------------------ photos
class PhotoView(QWidget):
    """The straightened photo with the traced outline; drag corner points to fix the outline."""
    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 260)
        self.qimg = None
        self.S = None
        self.polys = []          # sheet mm, y down: list of pieces, each a list of rings
        self.chosen = []         # bools per piece
        self.edit = False
        self._drag = None
        self.setMouseTracking(True)

    def set_image(self, rect_bgr, S):
        rgb = np.ascontiguousarray(rect_bgr[:, :, ::-1])
        self.qimg = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.shape[1] * 3, QImage.Format_RGB888).copy()
        self.S = S
        self.update()

    def _xf(self):
        iw, ih = self.qimg.width(), self.qimg.height()
        k = min((self.width() - 8) / iw, (self.height() - 8) / ih)
        ox, oy = (self.width() - iw * k) / 2, (self.height() - ih * k) / 2
        S = self.S

        def to(x, y):
            return QPointF(ox + (S[0, 0] * x + S[0, 2]) * k, oy + (S[1, 1] * y + S[1, 2]) * k)

        def back(px, py):
            return ((px - ox) / k - S[0, 2]) / S[0, 0], ((py - oy) / k - S[1, 2]) / S[1, 1]
        return to, back, k, ox, oy

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#20262a"))
        if self.qimg is None:
            p.setPen(QColor("#c9d2d6"))
            p.drawText(self.rect(), Qt.AlignCenter, "Load the top photo to start.")
            return
        to, _, k, ox, oy = self._xf()
        p.drawImage(QRectF(ox, oy, self.qimg.width() * k, self.qimg.height() * k), self.qimg)
        for i, piece in enumerate(self.polys):
            on = i < len(self.chosen) and self.chosen[i]
            p.setPen(QPen(QColor("#f4a516") if on else QColor("#8fa0a8"), 2 if on else 1))
            p.setBrush(QColor(244, 165, 22, 50) if on else Qt.NoBrush)
            p.drawPath(TL.outline_path(piece, to))
            if self.edit and on:
                p.setBrush(QColor("#ffffff"))
                p.setPen(QPen(QColor("#f4a516"), 1))
                for ring in piece:
                    for x, y in ring:
                        p.drawEllipse(to(x, y), 3, 3)

    def mousePressEvent(self, e):
        if not self.edit or self.qimg is None:
            return
        to, back, *_ = self._xf()
        pos = e.position()
        best = None
        for i, piece in enumerate(self.polys):
            if not (i < len(self.chosen) and self.chosen[i]):
                continue
            for r, ring in enumerate(piece):
                for j, (x, y) in enumerate(ring):
                    q = to(x, y)
                    d = math.hypot(q.x() - pos.x(), q.y() - pos.y())
                    if d < 8 and (best is None or d < best[0]):
                        best = (d, i, r, j)
        if best:
            self._drag = best[1:]

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        _, back, *_ = self._xf()
        i, r, j = self._drag
        self.polys[i][r][j] = back(e.position().x(), e.position().y())
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.edited.emit()


class PhotoToolDialog(_MakerBase):
    def __init__(self, parent, doc):
        super().__init__(parent, "Add tools from photos")
        self.doc = doc
        self.resize(1080, 720)
        self.top = None          # dict: img, fit, rect, S, roi, ppm
        self.side = None
        self.pieces = []
        self.edited = False
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Marker sheet paper"))
        self.paper = QComboBox()
        from .. import photo as P
        for k, (name, _, _) in P.PAPERS.items():
            self.paper.addItem(name, k)
        bar.addWidget(self.paper)
        pr = QPushButton("Print marker sheet…")
        pr.clicked.connect(lambda: print_marker_sheet(self, self.paper.currentData()))
        bar.addWidget(pr)
        bar.addStretch(1)
        lt = QPushButton("Load top photo…")
        lt.setObjectName("Primary")
        lt.clicked.connect(lambda: self._pick("top"))
        ls = QPushButton("Load side photo…")
        ls.setToolTip("Optional: the tool rolled onto its side, underside toward the sheet's bottom edge")
        ls.clicked.connect(lambda: self._pick("side"))
        self.clear_side = QPushButton("No side photo")
        self.clear_side.clicked.connect(self._no_side)
        bar.addWidget(lt)
        bar.addWidget(ls)
        bar.addWidget(self.clear_side)
        self.lay.addLayout(bar)
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.view = PhotoView()
        self.view.edited.connect(self._on_edit)
        left.addWidget(self.view, 3)
        self.sideview = PhotoView()
        self.sideview.setMinimumHeight(120)
        left.addWidget(self.sideview, 1)
        body.addLayout(left, 3)
        side = QVBoxLayout()
        side.addWidget(_hint("1. Print the marker sheet at 100% (Actual size) and check the line on it measures "
                             "100 mm.\n2. Lay the tool between the dashed lines; long tools can lie across two "
                             "pages taped end to end.\n3. Shoot straight down from about 1 m with 2x zoom, all "
                             "markers in view. Light from a window or a light pad under the paper gives the "
                             "cleanest edge."))
        f = QFormLayout()
        self.check = QLineEdit("100")
        self.check.setToolTip("If the printed line measures 98.5 mm, type 98.5 and PackIT corrects for it")
        self.check.editingFinished.connect(self._resegment)
        f.addRow("Printed 100 mm line measures", self.check)
        self.sens = QSlider(Qt.Horizontal)
        self.sens.setRange(-100, 100)
        self.sens.setValue(0)
        self.sens.setToolTip("Left: tighter outline (drops shadows). Right: looser (keeps pale parts).")
        self.sens.sliderReleased.connect(self._resegment)
        f.addRow("Outline", self.sens)
        self.thick = QLineEdit()
        self.thick.setPlaceholderText("e.g. 8")
        self.thick.editingFinished.connect(self._rebuild)
        f.addRow("Thickness (mm)", self.thick)
        side.addLayout(f)
        self.holes = QCheckBox("Keep holes through the tool")
        self.holes.toggled.connect(self._resegment)
        side.addWidget(self.holes)
        self.multi = QCheckBox("Save every piece found as its own tool")
        self.multi.setToolTip("Lay out a whole set of wrenches in one photo")
        self.multi.toggled.connect(self._choose)
        side.addWidget(self.multi)
        self.round = QCheckBox("Round cross-section (handles, shafts)")
        self.round.toggled.connect(self._rebuild)
        side.addWidget(self.round)
        self.swap = QCheckBox("Side photo runs the other way")
        self.swap.toggled.connect(self._rebuild)
        side.addWidget(self.swap)
        eb = QPushButton("Edit outline points")
        eb.setCheckable(True)
        eb.toggled.connect(self._edit_mode)
        side.addWidget(eb)
        self.preview = ShapePreview()
        self.preview.setMinimumSize(300, 200)
        side.addWidget(self.preview, 1)
        self.names = NameRow()
        side.addWidget(self.names)
        body.addLayout(side, 2)
        self.lay.addLayout(body, 1)
        self.lay.addWidget(self.cord_cb)
        self.lay.addWidget(self.status)
        self.lay.addWidget(self.btns)
        self.clear_side.setEnabled(False)
        self.round.setEnabled(False)
        self.swap.setEnabled(False)

    def _pick(self, which):
        st = self.parent().settings if hasattr(self.parent(), "settings") else None
        start = st.value("file/photodir", "") if st else ""
        path, _ = QFileDialog.getOpenFileName(self, "Load the %s photo" % which, start,
                                              "Photos (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp *.heic);;All files (*)")
        if not path:
            return
        if st:
            st.setValue("file/photodir", os.path.dirname(path))
        self.load(path, which)

    def load(self, path, which):
        from .. import photo as P
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            img = P.read_image(path)
            fit = P.detect_sheet(img, self.paper.currentData())
            rect, S, roi, ppm = P.rectify(img, fit)
            data = {"img": img, "fit": fit, "rect": rect, "S": S, "roi": roi, "ppm": ppm, "path": path}
        except Exception as e:
            QApplication.restoreOverrideCursor()
            self._say(str(e), True)
            return
        QApplication.restoreOverrideCursor()
        if which == "top":
            self.top = data
            self.edited = False
            self.view.set_image(rect, S)
            if not self.names.name.text():
                self.names.name.setText(os.path.splitext(os.path.basename(path))[0][:40])
        else:
            self.side = data
            self.sideview.set_image(rect, S)
            self.clear_side.setEnabled(True)
            self.round.setEnabled(True)
            self.swap.setEnabled(True)
            self.thick.setEnabled(False)
        pages = len(fit["pages"])
        self._say("Found %d markers on %d page%s (fit within %.2f mm)." % (fit["markers"], pages, "" if pages == 1 else "s",
                                                                          fit["err_mm"]))
        self._resegment()

    def _no_side(self):
        self.side = None
        self.sideview.qimg = None
        self.sideview.polys = []
        self.sideview.update()
        self.clear_side.setEnabled(False)
        self.round.setEnabled(False)
        self.swap.setEnabled(False)
        self.thick.setEnabled(True)
        self._rebuild()

    def _fix(self):
        v = _num(self.check.text()) or 100.0
        return 100.0 / v if 50 < v < 150 else 1.0

    def _trace(self, data):
        from .. import photo as P
        m = P.segment(data["rect"], data["roi"], data["ppm"], self.sens.value() / 100.0, self.holes.isChecked())
        pcs = P.pieces(m, data["ppm"])
        return [P.mask_polys(pc, data["S"], 1.0, self.holes.isChecked()) for pc in pcs]

    def _resegment(self, *_):
        if self.top is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.pieces = self._trace(self.top)
            self.view.polys = [[list(r) for r in pc] for pc in self.pieces]
            self.edited = False
            if self.side is not None:
                sp = self._trace(self.side)
                self.sideview.polys = sp[:1]
                self.sideview.chosen = [True]
                self.sideview.update()
        except Exception as e:
            traceback.print_exc()
            self._say(str(e), True)
        finally:
            QApplication.restoreOverrideCursor()
        self._choose()

    def _choose(self, *_):
        n = len(self.view.polys)
        self.view.chosen = [True] * n if self.multi.isChecked() else [i == 0 for i in range(n)]
        self.view.update()
        self._rebuild()

    def _edit_mode(self, on):
        self.view.edit = on
        if on:
            # fewer, bigger steps so the points can be dragged
            import manifold3d as m3d
            out = []
            for i, pc in enumerate(self.view.polys):
                if self.view.chosen[i] if i < len(self.view.chosen) else False:
                    cs = m3d.CrossSection(pc, m3d.FillRule.EvenOdd).simplify(0.4)
                    pc = [[(float(x), float(y)) for x, y in r] for r in cs.to_polygons()]
                out.append(pc)
            self.view.polys = out
        self.view.update()

    def _on_edit(self):
        self.edited = True
        self._rebuild()

    def _shapes(self):
        """[(shape, notes)] for the chosen pieces."""
        from .. import photo as P
        if self.top is None or not self.view.polys:
            return []
        fix = self._fix()
        side = None
        if self.side is not None and self.sideview.polys:
            sp = [[(x * fix, y * fix) for x, y in r] for r in self.sideview.polys[0]]
            side = P.side_profile(sp)
        out = []
        chosen = [pc for i, pc in enumerate(self.view.polys) if i < len(self.view.chosen) and self.view.chosen[i]]
        base = self.names.name.text().strip() or "Tool"
        for k, pc in enumerate(chosen):
            pc = [[(x * fix, y * fix) for x, y in r] for r in pc]
            tp, _ = P.tool_frame(pc)
            name = base if len(chosen) == 1 else "%s %d" % (base, k + 1)
            src = {"type": "photo", "file": os.path.basename(self.top["path"]),
                   "side": os.path.basename(self.side["path"]) if self.side else None, "printScale": round(fix, 5)}
            if side is not None and k == 0:
                sw = self.swap.isChecked()
                if not P.ends_match(tp, *side):
                    sw = not sw
                sh, notes = P.shape_from_photos(name, tp, side=side, round_=self.round.isChecked(), swap=sw,
                                                keep_holes=self.holes.isChecked(), category=self.names.cat.currentText(),
                                                source=src)
            else:
                t = _num(self.thick.text())
                if not t:
                    raise ValueError("Type the tool's thickness (or add a side photo).")
                sh, notes = P.shape_from_photos(name, tp, thickness=t, keep_holes=self.holes.isChecked(),
                                                category=self.names.cat.currentText(), source=src)
            out.append((sh, notes))
        return out

    def _rebuild(self, *_):
        try:
            res = self._shapes()
        except Exception as e:
            self.shape = None
            self.preview.set_shape(None, str(e))
            if self.top is not None:
                self._say(str(e), True)
            return
        if not res:
            self.preview.set_shape(None, "No tool found on the sheet. Try moving the Outline slider right.")
            return
        self.shape = res[0][0]
        self.preview.set_shape(self.shape)
        notes = [n for _, ns in res for n in ns]
        L, W, H = self.shape["size"]
        msg = "%d tool%s: %.1f × %.1f × %.1f mm" % (len(res), "" if len(res) == 1 else "s", L, W, H)
        if len(self.view.polys) > 1 and not self.multi.isChecked():
            msg += ". %d other pieces were found; tick 'Save every piece' to keep them too." % (len(self.view.polys) - 1)
        self._say(" ".join([msg] + notes), bool(notes))

    def _save(self):
        try:
            res = self._shapes()
        except Exception as e:
            self._say(str(e), True)
            return
        if not res:
            self._say("Load a top photo first.", True)
            return
        for sh, _ in res:
            TL.save(sh)
        self.saved = [sh for sh, _ in res]
        self.accept()


# ------------------------------------------------------------------ templates
class ProfilePreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 170)
        self.key, self.params = None, {}

    def set(self, key, params):
        self.key, self.params = key, params
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#f7f9f8"))
        if not self.key:
            return
        try:
            sh = TS.shape_from_template(self.key, self.params)
            prof = TS.template_profile(self.key, self.params)
        except Exception as e:
            p.drawText(self.rect(), Qt.AlignCenter, str(e))
            return
        top = QRectF(10, 20, self.width() - 20, self.height() * 0.5 - 24)
        bot = QRectF(10, self.height() * 0.5 + 16, self.width() - 20, self.height() * 0.5 - 24)
        p.setPen(QColor(C["ink2"]))
        p.drawText(QPointF(10, 14), "From above")
        p.drawText(QPointF(10, self.height() * 0.5 + 10), "From the side")
        L = sh["size"][0]
        s = min(top.width() / L, top.height() / max(sh["size"][1], 1), bot.height() / max(sh["size"][2], 1))
        to = lambda x, y: QPointF(top.center().x() + x * s, top.center().y() - y * s)
        p.setPen(QPen(QColor("#33483c"), 1))
        p.setBrush(QColor("#9ab79f"))
        p.drawPath(TL.outline_path(sh["outline"], to))
        xs = [x for x, _ in prof]
        mx = (min(xs) + max(xs)) / 2
        to2 = lambda x, z: QPointF(bot.center().x() + (x - mx) * s, bot.bottom() - z * s)
        p.drawPath(TL.outline_path([prof], to2))


class TemplateToolDialog(_MakerBase):
    def __init__(self, parent, doc):
        super().__init__(parent, "Add tools from measurements")
        self.doc = doc
        self.resize(980, 600)
        row = QHBoxLayout()
        row.addWidget(QLabel("Kind of tool"))
        self.kind = QComboBox()
        for k, t in TS.TEMPLATES.items():
            self.kind.addItem(t["label"], k)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        row.addWidget(self.kind)
        row.addStretch(1)
        row.addWidget(QLabel("Group"))
        self.cat = QComboBox()
        self.cat.addItems(TS.CATEGORIES)
        row.addWidget(self.cat)
        self.lay.addLayout(row)
        self.lay.addWidget(_hint("Measure with calipers, in millimetres. One row per tool: fill in a whole set "
                                 "(say, every screwdriver in a kit) and save them together."))
        self.table = QTableWidget()
        self.table.setToolTip("One row per tool. Type each size in millimetres. Rest on a column heading to see "
                              "what that size means.")
        self.table.itemChanged.connect(self._changed)
        self.table.currentCellChanged.connect(lambda *_: self._changed())
        self.lay.addWidget(self.table, 1)
        rb = QHBoxLayout()
        add = QPushButton("Add row")
        add.clicked.connect(self._add_row)
        dup = QPushButton("Copy row")
        dup.clicked.connect(lambda: self._add_row(copy_current=True))
        rem = QPushButton("Remove row")
        rem.clicked.connect(self._remove_row)
        rb.addWidget(add)
        rb.addWidget(dup)
        rb.addWidget(rem)
        rb.addStretch(1)
        self.lay.addLayout(rb)
        self.preview = ProfilePreview()
        self.lay.addWidget(self.preview)
        self.lay.addWidget(self.cord_cb)
        self.lay.addWidget(self.status)
        self.lay.addWidget(self.btns)
        self._kind_changed()

    def _key(self):
        return self.kind.currentData()

    def _kind_changed(self, *_):
        t = TS.TEMPLATES[self._key()]
        self.cat.setCurrentText(t["category"])
        self.table.blockSignals(True)
        self.table.clear()
        cols = ["Name"] + [lab for _, lab, _ in t["params"]]
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        for i, lab in enumerate(cols):
            self.table.horizontalHeaderItem(i).setToolTip(
                "The tool's name, shown in My tools" if i == 0 else
                "%s, in millimetres. Measure it with calipers." % lab)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(118)
        self.table.setColumnWidth(0, 160)
        self.table.setRowCount(0)
        self.table.blockSignals(False)
        self._add_row()

    def _add_row(self, copy_current=False):
        t = TS.TEMPLATES[self._key()]
        r = self.table.rowCount()
        src = self.table.currentRow() if copy_current and self.table.currentRow() >= 0 else None
        self.table.blockSignals(True)
        self.table.insertRow(r)
        name = ("%s %d" % (t["label"], r + 1)) if r else t["label"]
        self.table.setItem(r, 0, QTableWidgetItem(name))
        for c, (k, _, v) in enumerate(t["params"], start=1):
            val = self.table.item(src, c).text() if src is not None and self.table.item(src, c) else ("%g" % v)
            it = QTableWidgetItem(val)
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, c, it)
        self.table.blockSignals(False)
        self.table.setCurrentCell(r, 1)
        self._changed()

    def _remove_row(self):
        r = self.table.currentRow()
        if r >= 0 and self.table.rowCount() > 1:
            self.table.removeRow(r)
            self._changed()

    def _row(self, r):
        t = TS.TEMPLATES[self._key()]
        name = (self.table.item(r, 0).text() if self.table.item(r, 0) else "").strip() or t["label"]
        params = {}
        for c, (k, _, _) in enumerate(t["params"], start=1):
            it = self.table.item(r, c)
            params[k] = _num(it.text()) if it else None
        return name, params

    def _changed(self, *_):
        r = max(0, self.table.currentRow())
        if self.table.rowCount() == 0:
            return
        name, params = self._row(r)
        bad = TS.check_params(self._key(), params)
        if bad:
            self._say("Row %d: %s" % (r + 1, " ".join(bad)), True)
            self.preview.set(None, {})
            return
        self.preview.set(self._key(), params)
        sh = TS.shape_from_template(self._key(), params)
        L, W, H = sh["size"]
        self._say("%s: %.1f × %.1f × %.1f mm." % (name, L, W, H))

    def _save(self):
        out = []
        for r in range(self.table.rowCount()):
            name, params = self._row(r)
            bad = TS.check_params(self._key(), params)
            if bad:
                self._say("Row %d: %s" % (r + 1, " ".join(bad)), True)
                self.table.setCurrentCell(r, 1)
                return
            out.append(TS.shape_from_template(self._key(), params, name=name, category=self.cat.currentText()))
        for sh in out:
            TL.save(sh)
        self.saved = out
        self.accept()


# ------------------------------------------------------------------ marker sheet
def print_marker_sheet(parent, paper="letter", path=None, pages=None):
    """Write the marker sheet as a PDF. Returns the path or None."""
    from .. import photo as P
    if pages is None:
        pages, ok = QInputDialog.getInt(parent, "Print marker sheet",
                                        "How many pages? Tools longer than about %d mm lie across two or more "
                                        "pages taped end to end." % int(P.sheet_layout(paper)["band"][2] - 10),
                                        2, 1, P.MAX_PAGES)
        if not ok:
            return None
    if path is None:
        path, _ = QFileDialog.getSaveFileName(parent, "Save the marker sheet", "PackIT marker sheet.pdf", "PDF (*.pdf)")
        if not path:
            return None
    L = P.sheet_layout(paper)
    name = P.PAPERS[paper][0]
    w = QPdfWriter(path)
    w.setTitle("PackIT marker sheet")
    w.setResolution(600)
    ps = QPageSize(QPageSize.Letter if paper == "letter" else QPageSize.A4)
    w.setPageLayout(QPageLayout(ps, QPageLayout.Landscape, QMarginsF(0, 0, 0, 0)))
    p = QPainter(w)
    k = 600 / 25.4
    for pg in range(pages):
        if pg:
            w.newPage()
        p.save()
        p.scale(k, k)
        p.setRenderHint(QPainter.Antialiasing, False)
        for lid, x, y, s in L["markers"]:
            bits = P.marker_bits(pg * P.PER_PAGE + lid, 1)
            n = bits.shape[0]
            m = s / n
            for j in range(n):
                for i in range(n):
                    if bits[j, i] < 128:
                        p.fillRect(QRectF(x + i * m, y + j * m, m + 0.01, m + 0.01), QColor("#000000"))
        bx0, by0, bx1, by1 = L["band"]
        pen = QPen(QColor("#9a9a9a"), 0.3, Qt.DashLine)
        p.setPen(pen)
        p.drawLine(QPointF(bx0, by0), QPointF(bx1, by0))
        p.drawLine(QPointF(bx0, by1), QPointF(bx1, by1))
        f = QFont("Arial")
        f.setPixelSize(3)
        p.setFont(f)
        p.setPen(QColor("#555555"))
        cx0, cy, cx1 = L["check"]
        p.setPen(QPen(QColor("#000000"), 0.25))
        p.drawLine(QPointF(cx0, cy), QPointF(cx1, cy))
        p.drawLine(QPointF(cx0, cy - 1.5), QPointF(cx0, cy + 1.5))
        p.drawLine(QPointF(cx1, cy - 1.5), QPointF(cx1, cy + 1.5))
        p.setPen(QColor("#444444"))
        p.drawText(QRectF(bx0, by0 + 1, 120, 5), Qt.AlignLeft,
                   "PackIT marker sheet · page %d of %d · %s" % (pg + 1, pages, name))
        p.drawText(QRectF(cx1 + 3, cy - 2, 70, 4), Qt.AlignLeft | Qt.AlignVCenter, "← this line should measure 100 mm")
        p.drawText(QRectF(bx1 - 120, by0 + 1, 120, 5), Qt.AlignRight,
                   "Print at 100% (Actual size). Keep tools between the dashed lines.")
        p.drawText(QRectF(bx0, by1 - 5.5, bx1 - bx0, 5), Qt.AlignHCenter,
                   "Side photo: roll the tool so its underside faces this edge  ↓")
        if pages > 1:
            tip = ("Tape page %d's right edge to page %d's left edge, edges touching." % (pg + 1, pg + 2)
                   if pg < pages - 1 else "Tape this page's left edge to page %d's right edge." % pg)
            p.drawText(QRectF(bx0, by1 - 10.5, bx1 - bx0, 5), Qt.AlignHCenter, tip)
        p.restore()
    p.end()
    return path
