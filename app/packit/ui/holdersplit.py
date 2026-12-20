"""Where a holder bigger than the print bed is cut.

PackIT works the cuts out itself, picking spots that miss the pockets. Here you see the holder from above
with its pockets, every piece with its size (green when it fits the printer, red when it doesn't), and can
drag a cut anywhere, add or take one away, or split the holder into pieces of the same size.
"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .. import model as M
from .theme import C, app_font

GRAB_PX = 8          # how near the pointer must be to pick up a cut
MIN_PIECE = 15.0     # the narrowest piece a cut may leave (mm)


def pocket_polys(doc, h):
    """The holder's pockets as polygons in its placed frame (mm, y down), for drawing."""
    dm = doc.dims(h)
    g, ox, oy, ud = dm["g"], dm["ox"], dm["oy"], dm["ud"]
    rot = h.get("rot", 0) % 180
    out = []
    from ..solids import cut_cs, cs_circle
    items = [cut_cs(c, ox, oy) for c in g["cuts"]]
    items += [cs_circle(r["x"] + ox, r["y"] + oy, r["ro"]) for r in g["rings"]]
    for cs in items:
        if rot:
            cs = cs.rotate(90).translate((ud, 0))
        out += [[(float(x), float(y)) for x, y in poly] for poly in cs.to_polygons()]
    for q in g["divs"]:
        x0, y0, x1, y1 = q["x"] + ox, q["y"] + oy, q["x"] + ox + q["w"], q["y"] + oy + q["h"]
        if rot:
            x0, x1, y0, y1 = ud - y1, ud - y0, x0, x1
        out.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    return out


class HolderCutView(QWidget):
    """The holder from above. Drag a cut to move it; right-click a cut to take it away."""
    changed = Signal()

    def __init__(self, doc, h, parent=None):
        super().__init__(parent)
        self.doc, self.h = doc, h
        dm = doc.dims(h)
        self.W, self.D = dm["w"], dm["d"]
        sp = doc.split_plan(h)
        self.xs = list(sp["xs"]) if sp else []
        self.ys = list(sp["ys"]) if sp else []
        self.manual = bool(sp and sp.get("manual"))
        self.polys = pocket_polys(doc, h)
        self.hover = None          # ("x" | "y", index)
        self.drag = None
        self.setMouseTracking(True)
        self.setMinimumSize(620, 420)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolTip("Drag a cut to move it. Right-click a cut to take it away.")

    def set_cuts(self, xs, ys, manual=True):
        self.xs, self.ys, self.manual = sorted(xs), sorted(ys), manual
        self.hover = self.drag = None
        self.changed.emit()
        self.update()

    # -- mapping
    def _geo(self):
        m = 40.0
        s = min((self.width() - 2 * m) / max(self.W, 1), (self.height() - 2 * m) / max(self.D, 1))
        return s, (self.width() - self.W * s) / 2, (self.height() - self.D * s) / 2

    def to_screen(self, x, y):
        s, ox, oy = self._geo()
        return QPointF(ox + x * s, oy + y * s)

    def to_mm(self, pos):
        s, ox, oy = self._geo()
        return (pos.x() - ox) / s, (pos.y() - oy) / s

    def _cut_at(self, pos):
        s, _, _ = self._geo()
        mx, my = self.to_mm(pos)
        if not (-10 / s <= mx <= self.W + 10 / s and -10 / s <= my <= self.D + 10 / s):
            return None
        best = None
        for axis, vals, m in (("x", self.xs, mx), ("y", self.ys, my)):
            for i, v in enumerate(vals):
                dpx = abs(m - v) * s
                if dpx < GRAB_PX and (best is None or dpx < best[0]):
                    best = (dpx, axis, i)
        return best[1:] if best else None

    def _limits(self, axis, i):
        vals = self.xs if axis == "x" else self.ys
        L = self.W if axis == "x" else self.D
        lo = (vals[i - 1] if i > 0 else 0.0) + MIN_PIECE
        hi = (vals[i + 1] if i + 1 < len(vals) else L) - MIN_PIECE
        return lo, hi

    # -- editing
    def add_cut(self, axis):
        """Add a cut across the holder ("x": an up-and-down cut, "y": a side-to-side one), through the middle
        of the widest piece that way."""
        vals = self.xs if axis == "x" else self.ys
        L = self.W if axis == "x" else self.D
        edges = [0.0] + vals + [L]
        a, b = max(zip(edges, edges[1:]), key=lambda e: e[1] - e[0])
        if b - a < 2 * MIN_PIECE:
            return False
        vals.append(round((a + b) / 2, 1))
        vals.sort()
        self.manual = True
        self.changed.emit()
        self.update()
        return True

    def remove_cut(self, axis, i):
        (self.xs if axis == "x" else self.ys).pop(i)
        self.manual = True
        self.hover = None
        self.changed.emit()
        self.update()

    # -- events
    def mouseMoveEvent(self, e):
        if self.drag:
            axis, i = self.drag
            mx, my = self.to_mm(e.position())
            lo, hi = self._limits(axis, i)
            v = round(min(hi, max(lo, mx if axis == "x" else my)))
            if e.modifiers() & Qt.AltModifier:
                v = round(min(hi, max(lo, mx if axis == "x" else my)), 1)
            vals = self.xs if axis == "x" else self.ys
            if vals[i] != v:
                vals[i] = float(v)
                self.manual = True
                self.changed.emit()
                self.update()
            return
        h = self._cut_at(e.position())
        if h != self.hover:
            self.hover = h
            if h:
                self.setCursor(Qt.SizeHorCursor if h[0] == "x" else Qt.SizeVerCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        if not self.drag:
            self.hover = None
            self.update()

    def mousePressEvent(self, e):
        h = self._cut_at(e.position())
        if not h:
            return
        if e.button() == Qt.RightButton:
            self.remove_cut(*h)
        elif e.button() == Qt.LeftButton:
            self.drag = h

    def mouseReleaseEvent(self, e):
        self.drag = None

    # -- drawing
    def paintEvent(self, _):
        doc = self.doc
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["stage"]))
        s, _, _ = self._geo()
        body = QRectF(self.to_screen(0, 0), self.to_screen(self.W, self.D))
        p.setPen(QPen(QColor(C["wall2"]), 1.2))
        p.setBrush(QColor(C["plate"]))
        p.drawRoundedRect(body, 4, 4)
        # pieces: green when they fit the printer, red when they don't
        f = app_font(9)
        f.setBold(True)
        p.setFont(f)
        pcs = doc.holder_pieces(self.h, self.xs, self.ys)
        for pc in pcs:
            r = QRectF(self.to_screen(pc["x"], pc["y"]), self.to_screen(pc["x"] + pc["w"], pc["y"] + pc["d"]))
            col = QColor("#2e9d6b" if pc["ok"] else C["bad"])
            col.setAlpha(45 if pc["ok"] else 100)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRect(r)
        # pockets
        path = QPainterPath()
        for poly in self.polys:
            path.addPolygon(QPolygonF([self.to_screen(x, y) for x, y in poly]))
            path.closeSubpath()
        path.setFillRule(Qt.OddEvenFill)
        p.setPen(QPen(QColor(255, 255, 255, 140), 1))
        p.setBrush(QColor(255, 255, 255, 45))
        p.drawPath(path)
        # piece sizes on top of the pockets
        for pc in pcs:
            r = QRectF(self.to_screen(pc["x"], pc["y"]), self.to_screen(pc["x"] + pc["w"], pc["y"] + pc["d"]))
            t = "%s × %s" % (M.to_units(doc.d, pc["w"]), M.with_unit(doc.d, pc["d"]))
            if not pc["ok"]:
                t += "\ntoo big"
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, t)
        # cuts
        through = doc.cuts_through_pockets
        for axis, vals in (("x", self.xs), ("y", self.ys)):
            for i, v in enumerate(vals):
                hot = self.hover == (axis, i) or self.drag == (axis, i)
                bad = through(self.h, [v], []) if axis == "x" else through(self.h, [], [v])
                p.setPen(QPen(QColor(C["select"]), 4 if hot else 3, Qt.DashLine if bad else Qt.SolidLine))
                if axis == "x":
                    p.drawLine(self.to_screen(v, -6), self.to_screen(v, self.D + 6))
                else:
                    p.drawLine(self.to_screen(-6, v), self.to_screen(self.W + 6, v))
        # outside sizes
        p.setFont(app_font(9))
        p.setPen(QColor("#4a5559"))
        p.drawText(QRectF(self.to_screen(0, -34), self.to_screen(self.W, -8)), Qt.AlignCenter,
                   "%s wide" % M.with_unit(doc.d, self.W))
        p.save()
        c = self.to_screen(-22, self.D / 2)
        p.translate(c)
        p.rotate(-90)
        p.drawText(QRectF(-self.D * s / 2, -10, self.D * s, 20), Qt.AlignCenter,
                   "%s deep" % M.with_unit(doc.d, self.D))
        p.restore()
        p.end()


class HolderCutsDialog(QDialog):
    """Choose where a holder too big for the bed is cut. result is ("auto", None) or ("manual", (xs, ys))."""

    def __init__(self, parent, doc, h):
        super().__init__(parent)
        self.setWindowTitle("Holder pieces")
        self.doc, self.h = doc, h
        self.result = None
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)
        t = QLabel("Where %s is cut" % (h.get("name") or "this holder"))
        f = app_font(14)
        f.setWeight(QFont.DemiBold)
        t.setFont(f)
        v.addWidget(t)
        bed = M.usable_bed(doc.plate["bed"])
        intro = QLabel(
            "This holder is bigger than the %s × %s printable area of your bed, so it prints in pieces held together "
            "with clips. Drag a cut to move it (hold Alt for tenths of a millimetre), right-click a cut to take it "
            "away, or add one. A cut through a pocket is dashed: it works, but the seam runs across the pocket." %
            (M.to_units(doc.d, bed["x"]), M.with_unit(doc.d, bed["y"])))
        intro.setWordWrap(True)
        v.addWidget(intro)
        row = QHBoxLayout()
        self.add_x = QPushButton("Add cut ↕")
        self.add_x.setToolTip("Add a cut from back to front, through the middle of the widest piece")
        self.add_y = QPushButton("Add cut ↔")
        self.add_y.setToolTip("Add a cut from side to side, through the middle of the deepest piece")
        self.even = QPushButton("Pieces the same size")
        self.even.setToolTip("Split the holder into pieces of equal size, as few as fit your printer, wherever the "
                             "pockets are")
        self.auto = QPushButton("Work the cuts out for me")
        self.auto.setToolTip("Go back to PackIT's own cuts: as few pieces as fit your printer, placed to miss the "
                             "pockets")
        for b in (self.add_x, self.add_y):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.even)
        row.addWidget(self.auto)
        v.addLayout(row)
        self.view = HolderCutView(doc, h)
        self.view.changed.connect(self._update)
        v.addWidget(self.view, 1)
        self.add_x.clicked.connect(lambda: self.view.add_cut("x"))
        self.add_y.clicked.connect(lambda: self.view.add_cut("y"))
        self.even.clicked.connect(self._even)
        self.auto.clicked.connect(self._auto)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        v.addWidget(self.summary)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close without changing the cuts")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Use these cuts")
        self.ok.setDefault(True)
        self.ok.setToolTip("Cut the holder into these pieces when it's exported")
        self.ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(self.ok)
        v.addLayout(btns)
        self.resize(900, 700)
        self._update()

    def _even(self):
        xs, ys = self.doc.even_holder_cuts(self.h)
        self.view.set_cuts(xs, ys, True)

    def _auto(self):
        # what PackIT would choose with no cuts of the holder's own
        hh = dict(self.h)
        hh.pop("cuts", None)
        sp = self.doc.split_plan(hh)
        self.view.set_cuts(sp["xs"] if sp else [], sp["ys"] if sp else [], False)

    def _update(self):
        w = self.view
        pcs = self.doc.holder_pieces(self.h, w.xs, w.ys)
        bad = [p for p in pcs if not p["ok"]]
        how = "your own cuts" if w.manual else "cut by PackIT"
        if bad:
            txt = ("<b style='color:%s'>%d piece%s too big for your printer.</b> Add a cut through %s, or drag the "
                   "cuts." % (C["bad"], len(bad), " is" if len(bad) == 1 else "s are",
                             "it" if len(bad) == 1 else "them"))
        else:
            big = max(pcs, key=lambda p: p["w"] * p["d"])
            small = min(pcs, key=lambda p: p["w"] * p["d"])
            txt = "%d piece%s (%s). The biggest is %s × %s" % (
                len(pcs), "" if len(pcs) == 1 else "s", how, M.to_units(self.doc.d, big["w"]),
                M.with_unit(self.doc.d, big["d"]))
            if len(pcs) > 1:
                txt += ", the smallest %s × %s" % (M.to_units(self.doc.d, small["w"]), M.with_unit(self.doc.d, small["d"]))
            txt += ", and every piece fits your printer."
        n = self.doc.cuts_through_pockets(self.h, w.xs, w.ys)
        if n:
            txt += " %d cut%s through a pocket." % (n, " goes" if n == 1 else "s go")
        self.summary.setText(txt)
        self.ok.setEnabled(not bad)

    def _accept(self):
        if self.view.manual:
            self.result = ("manual", (list(self.view.xs), list(self.view.ys)))
        else:
            self.result = ("auto", None)
        self.accept()
