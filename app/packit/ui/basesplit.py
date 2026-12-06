"""Base pieces: the whole base of a container, cut into pieces that fit the printer.

PackIT works the cuts out to fit the printable area of the bed. Here you see every piece with its printed
size before export, and can click any line between cells (or peg squares) to add or take away a cut.
Each cut runs right across the base. A piece too big for the printer shows red, and export waits until
none are.
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from .. import model as M
from .theme import C, app_font


def plated_surfaces(doc, surfaces=None):
    """The layers of a tool box insert that print a base: the floor and lid when there's a plate, and trays."""
    out = []
    for s in surfaces or doc.surfaces():
        if s not in doc.d["surfaces"] or (s == "lid" and not doc.box["lid"]):
            continue
        if doc.plate["mount"] != "loose" or doc.is_tray(s):
            out.append(s)
    return out


class SplitView(QWidget):
    """The base from above. Click a cell line to add a cut there, or click a cut to take it away."""
    changed = Signal()

    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.doc = doc
        self.hover = None
        self.setMouseTracking(True)
        self.setMinimumSize(620, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolTip("Click a line between cells to cut the base there. Click a cut to take it away.")

    # -- mapping
    def _geo(self):
        pw, pd = self.doc.plate_size()
        m = 34.0
        s = min((self.width() - 2 * m) / max(pw, 1), (self.height() - 2 * m) / max(pd, 1))
        ox = (self.width() - pw * s) / 2
        oy = (self.height() - pd * s) / 2
        return s, ox, oy

    def to_screen(self, x, y):
        s, ox, oy = self._geo()
        return QPointF(ox + x * s, oy + y * s)

    def _line_at(self, pos):
        """The cut line nearest the pointer: ("x" or "y", position in mm), or None."""
        s, ox, oy = self._geo()
        pw, pd = self.doc.plate_size()
        mx, my = (pos.x() - ox) / s, (pos.y() - oy) / s
        if not (-5 / s <= mx <= pw + 5 / s and -5 / s <= my <= pd + 5 / s):
            return None
        xs, ys = self.doc.cut_lines()
        best = None
        for v in xs:
            dpx = abs(mx - v) * s
            if dpx < 9 and (best is None or dpx < best[0]):
                best = (dpx, "x", v)
        for v in ys:
            dpx = abs(my - v) * s
            if dpx < 9 and (best is None or dpx < best[0]):
                best = (dpx, "y", v)
        return best[1:] if best else None

    # -- events
    def mouseMoveEvent(self, e):
        h = self._line_at(e.position())
        if h != self.hover:
            self.hover = h
            self.setCursor(Qt.PointingHandCursor if h else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        h = self._line_at(e.position())
        if not h:
            return
        self.toggle(*h)

    def toggle(self, axis, v):
        doc = self.doc
        xs, ys = doc.tile_seams()
        cx, cy = xs[1:-1], ys[1:-1]
        lst = cx if axis == "x" else cy
        hit = next((c for c in lst if abs(c - v) < 0.6), None)
        if hit is not None:
            lst.remove(hit)
        else:
            lst.append(v)
        doc.set_manual_cuts(cx, cy)
        self.changed.emit()
        self.update()

    # -- drawing
    def paintEvent(self, _):
        doc = self.doc
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["stage"]))
        s, ox, oy = self._geo()
        pw, pd = doc.plate_size()
        poly = QPolygonF([self.to_screen(x, y) for x, y in doc.plate_poly()])
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
        p.setPen(QPen(QColor(C["wall2"]), 1.2))
        p.setBrush(QColor(C["plate"]))
        p.drawPath(path)
        p.save()
        p.setClipPath(path)
        if doc.gf_on():
            p.setPen(QPen(QColor(C["gfEdge"]), 1))
            for c in doc.gf_cells():
                a = self.to_screen(c["x"] + 1.5, c["y"] + 1.5)
                b = self.to_screen(c["x"] + c["w"] - 1.5, c["y"] + c["d"] - 1.5)
                p.setBrush(QColor(C["gfCell"] if c["full"] else C["gfPart"]))
                p.drawRoundedRect(QRectF(a, b), 3, 3)
        # pieces: green when they fit the printer, red when they don't
        f = app_font(9)
        f.setBold(True)
        p.setFont(f)
        for pc in doc.pieces():
            a = self.to_screen(pc["x"], pc["y"])
            b = self.to_screen(pc["x"] + pc["w"], pc["y"] + pc["d"])
            r = QRectF(a, b)
            col = QColor("#2e9d6b" if pc["ok"] else C["bad"])
            col.setAlpha(55 if pc["ok"] else 110)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRect(r)
            p.setPen(QColor("#ffffff"))
            t = "%s × %s" % (M.to_units(doc.d, pc["pw"]), M.with_unit(doc.d, pc["pd"]))
            if not pc["ok"]:
                t += "\ntoo big"
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, t)
        p.restore()
        # cut lines, and the line under the pointer
        xs, ys = doc.tile_seams()
        p.setPen(QPen(QColor(C["select"]), 3))
        for v in xs[1:-1]:
            p.drawLine(self.to_screen(v, -4), self.to_screen(v, pd + 4))
        for v in ys[1:-1]:
            p.drawLine(self.to_screen(-4, v), self.to_screen(pw + 4, v))
        if self.hover:
            axis, v = self.hover
            p.setPen(QPen(QColor(C["select"]), 2, Qt.DashLine))
            if axis == "x":
                p.drawLine(self.to_screen(v, -8), self.to_screen(v, pd + 8))
            else:
                p.drawLine(self.to_screen(-8, v), self.to_screen(pw + 8, v))
        # outside sizes
        p.setFont(app_font(9))
        p.setPen(QColor("#4a5559"))
        p.drawText(QRectF(self.to_screen(0, -30), self.to_screen(pw, -6)), Qt.AlignCenter,
                   "%s wide" % M.with_unit(doc.d, pw))
        p.save()
        c = self.to_screen(-20, pd / 2)
        p.translate(c)
        p.rotate(-90)
        p.drawText(QRectF(-pd * s / 2, -10, pd * s, 20), Qt.AlignCenter, "%s deep" % M.with_unit(doc.d, pd))
        p.restore()
        p.end()


class BaseSplitDialog(QDialog):
    """Shows every base piece before export. result_cuts holds {surface: cuts or None (automatic)}."""

    def __init__(self, parent, doc, surfaces=None, exporting=True):
        super().__init__(parent)
        self.setWindowTitle("Base pieces")
        self.src = doc
        self.work = M.Doc(doc.snapshot())
        self.surfaces = plated_surfaces(self.work, surfaces)
        self.result_cuts = None
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        t = QLabel("Base pieces")
        t.setObjectName("Title")
        f = app_font(14)
        f.setWeight(QFont.DemiBold)
        t.setFont(f)
        v.addWidget(t)
        bed = M.usable_bed(self.work.plate["bed"])
        self.intro = QLabel(
            "The base prints in these pieces. PackIT cut it to fit the %s × %s printable area of your bed, less "
            "%s all round. Click any line between cells to add a cut, or click an orange cut to take it away. "
            "Each piece shows the size it prints at, joints included." % (
                M.to_units(self.work.d, bed["x"]), M.with_unit(self.work.d, bed["y"]),
                M.with_unit(self.work.d, M.BED_MARGIN / 2)))
        self.intro.setWordWrap(True)
        v.addWidget(self.intro)
        row = QHBoxLayout()
        self.layer = QComboBox()
        self.layer.setToolTip("Which layer's base to look at")
        for s in self.surfaces:
            self.layer.addItem(self.work.surface_name(s), s)
        self.layer.setVisible(len(self.surfaces) > 1)
        self.layer.currentIndexChanged.connect(self._layer)
        lab = QLabel("Layer")
        lab.setVisible(len(self.surfaces) > 1)
        row.addWidget(lab)
        row.addWidget(self.layer)
        row.addStretch(1)
        self.auto = QPushButton("Work the cuts out for me")
        self.auto.setToolTip("Go back to PackIT's own cuts for this layer: as few pieces as fit your printer, "
                             "evened out")
        self.auto.clicked.connect(self._auto)
        row.addWidget(self.auto)
        v.addLayout(row)
        self.view = SplitView(self.work)
        self.view.changed.connect(self._update)
        v.addWidget(self.view, 1)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        v.addWidget(self.summary)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.cancel = QPushButton("Cancel")
        self.cancel.setToolTip("Close without exporting" if exporting else "Close without changing the cuts")
        self.cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Export" if exporting else "Use these pieces")
        self.ok.setDefault(True)
        self.ok.setToolTip("Export with the base cut into these pieces" if exporting else "Keep these cuts")
        self.ok.clicked.connect(self._accept)
        btns.addWidget(self.cancel)
        btns.addWidget(self.ok)
        v.addLayout(btns)
        self.resize(900, 700)
        if self.surfaces:
            self.work.d["surface"] = self.surfaces[0]
        self._update()

    def _layer(self, i):
        self.work.d["surface"] = self.layer.itemData(i)
        self.view.hover = None
        self._update()

    def _auto(self):
        self.work.clear_manual_cuts(self.work.surface)
        self._update()

    def bad_layers(self):
        out = []
        for s in self.surfaces:
            with self.work.on(s):
                if any(not p["ok"] for p in self.work.pieces()):
                    out.append(self.work.surface_name(s))
        return out

    def _update(self):
        w = self.work
        pcs = w.pieces()
        bad = [p for p in pcs if not p["ok"]]
        big = max(pcs, key=lambda p: p["pw"] * p["pd"]) if pcs else None
        how = "your own cuts" if w.manual_cuts() is not None else "cut by PackIT"
        if bad:
            txt = ("<b style='color:%s'>%d piece%s too big for your printer.</b> Click a line through %s to cut "
                   "%s smaller." % (C["bad"], len(bad), " is" if len(bad) == 1 else "s are",
                                    "it" if len(bad) == 1 else "them", "it" if len(bad) == 1 else "them"))
        elif big:
            txt = "%d piece%s (%s). The biggest prints at %s × %s and fits your printer." % (
                len(pcs), "" if len(pcs) == 1 else "s", how, M.to_units(w.d, big["pw"]), M.with_unit(w.d, big["pd"]))
        else:
            txt = "This layer has no base to print."
        if w.joined() and len(pcs) > 1:
            txt += " Dovetails lock the pieces together."
        elif len(pcs) > 1 and w.gf_on():
            txt += (" The pieces butt together. To lock them, pick dovetails under Tile joints in Box settings "
                    "(adds a %s floor under the grid)." % M.with_unit(w.d, M.GF_FLOOR))
        others = [n for n in self.bad_layers() if n != w.surface_name(w.surface)]
        if others:
            txt += " Also too big: %s." % ", ".join(others)
        self.summary.setText(txt)
        self.ok.setEnabled(not self.bad_layers())
        self.view.update()

    def _accept(self):
        if self.bad_layers():
            return
        self.result_cuts = {s: (self.work.plate.get("cuts") or {}).get(s) for s in self.surfaces}
        self.accept()

    def apply_to(self, doc):
        """Write the chosen cuts into doc (inside the window's undoable change)."""
        for s, c in (self.result_cuts or {}).items():
            if c is None:
                doc.clear_manual_cuts(s)
            else:
                doc.set_manual_cuts(c["xs"], c["ys"], s)
