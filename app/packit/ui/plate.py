"""The plan view: a to-scale top view of the box floor (or the lid) with its base
plate, peg grid, tile seams, holders and clips.

Holders come in from the library (an "external" drag driven by the library
widget), move by dragging, turn with R and nudge with the arrow keys. A spot
that doesn't fit is shown in red and the drop is refused. In footprint mode the
box outline gets corner handles instead: drag a corner, double-click an edge to
add one, Delete removes the selected corner, Shift keeps an edge square."""

import copy
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from .. import model as M
from .. import poly as PL
from .theme import C, CAT_COLORS, app_font, icon

WALL = 7.0          # drawn thickness of the box wall, mm


def _path(pts, close=True):
    path = QPainterPath()
    for i, (x, y) in enumerate(pts):
        path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
    if close:
        path.closeSubpath()
    return path


def _pen(col, w=1.0, style=Qt.SolidLine):
    p = QPen(QColor(col), w, style)
    p.setCosmetic(True)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def holder_fill(h):
    if h["geo"] == "block":
        return QColor(CAT_COLORS["block"])
    return QColor(CAT_COLORS.get(h.get("cat"), CAT_COLORS["custom"]))


def paint_holder(p, h, dm, alpha=1.0, foot=None):
    """Draw a holder in its own millimetre frame (painter already moved to its corner
    and scaled to mm). dm is Doc.dims(h) or the same dict built without grid rounding.
    foot is a stretched Gridfinity bin's outline (Doc.gf_footprint) when it isn't a plain rectangle."""
    g, uw, ud, ox, oy = dm["g"], dm["uw"], dm["ud"], dm["ox"], dm["oy"]
    p.save()
    if h.get("rot", 0) % 180:
        p.translate(ud, 0)
        p.rotate(90)
    fill = holder_fill(h)
    fill.setAlphaF(alpha)
    cut = QColor(C["cut"])
    cav = QColor(C["cavity"])
    if h["geo"] == "gfbin":
        cav = fill.darker(135)        # open bins: keep them readable against the dark baseplate cells
    edge = _pen(C["bodyEdge"], 0.8)
    if h["geo"] in ("keep", "bump"):
        col = QColor(C["warn"] if h["geo"] == "bump" else "#9fb7c8")
        hatch = QColor(col)
        hatch.setAlphaF(0.55 * alpha)
        p.setPen(_pen(col.name(), 1.4, Qt.DashLine))
        p.setBrush(QBrush(hatch, Qt.BDiagPattern if h["geo"] == "keep" else Qt.CrossPattern))
        p.drawRect(QRectF(0, 0, uw, ud))
        p.restore()
        return
    if h["geo"] == "tubes":
        c = QColor(C["cavity"])
        c.setAlphaF(0.55 * alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(0, 0, uw, ud), 4, 4)
        p.translate(ox, oy)
        for r in g["rings"]:
            p.setPen(edge)
            p.setBrush(fill)
            p.drawEllipse(QPointF(r["x"], r["y"]), r["ro"], r["ro"])
            p.setPen(Qt.NoPen)
            p.setBrush(cut)
            p.drawEllipse(QPointF(r["x"], r["y"]), r["ri"], r["ri"])
        p.restore()
        return
    p.setPen(edge)
    p.setBrush(fill)
    if foot:
        fp = QPainterPath()
        fp.setFillRule(Qt.WindingFill)
        for poly in foot:
            fp.addPolygon(QPolygonF([QPointF(a, b) for a, b in poly] + [QPointF(*poly[0])]))
        p.drawPath(fp)
        p.setClipPath(fp)
    else:
        p.drawRoundedRect(QRectF(0, 0, uw, ud), 3 if h["geo"] in ("cup", "gfbin") else 4,
                          3 if h["geo"] in ("cup", "gfbin") else 4)
    if h["geo"] == "block":
        p.setPen(_pen("#8d979c", 0.8))
        k = 8.0
        while k < uw + ud:
            p.drawLine(QPointF(max(0, k - ud), min(ud, k)), QPointF(min(uw, k), max(0, k - uw)))
            k += 8.0
        p.restore()
        return
    p.translate(ox, oy)
    p.setPen(Qt.NoPen)
    p.setBrush(cav)
    for q in g["divs"]:
        p.drawRoundedRect(QRectF(q["x"], q["y"], q["w"], q["h"]), 1.5, 1.5)
    p.setBrush(cut)
    for q in g["cuts"]:
        t = q["t"]
        if t == "c":
            p.drawEllipse(QPointF(q["x"], q["y"]), q["r"], q["r"])
        elif t == "h":
            p.drawPolygon(QPolygonF([QPointF(q["x"] + q["R"] * math.cos(math.pi / 3 * k),
                                             q["y"] + q["R"] * math.sin(math.pi / 3 * k)) for k in range(6)]))
        elif t == "p":
            p.drawPath(_path(q["pts"]))
        else:
            rx = q.get("rx")
            if rx is None:
                rx = min(q["w"], q["h"]) / 2.6
            p.save()
            p.translate(q["x"], q["y"])
            if q.get("a"):
                p.rotate(q["a"])
            if q.get("notch"):
                c2 = QColor(C["cavity"])
                p.setBrush(c2)
            p.drawRoundedRect(QRectF(-q["w"] / 2, -q["h"] / 2, q["w"], q["h"]), rx, rx)
            p.restore()
    if g.get("marks"):
        # each size's engraved mark, drawn at a tenth of a millimetre so small text stays crisp
        f = app_font(8)
        f.setPixelSize(36)
        f.setBold(True)
        p.setFont(f)
        ink = QColor(C["cut"])
        ink.setAlphaF(alpha)
        p.setPen(ink)
        for mk in g["marks"]:
            p.save()
            p.translate(mk["x"], mk["y"])
            p.scale(0.1, 0.1)
            p.drawText(QRectF(-mk["w"] * 5, -40, mk["w"] * 10, 80), Qt.AlignCenter, mk["t"])
            p.restore()
    p.restore()


def raw_dims(h):
    """dims() without grid rounding, for library thumbnails."""
    g = M.geom(h["geo"], h["p"])
    return {"w": g["w"], "d": g["d"], "uw": g["w"], "ud": g["d"], "ox": 0.0, "oy": 0.0, "g": g}


class PlanView(QWidget):
    status = Signal(str, bool)                 # message, is_problem
    cursorMoved = Signal(object)               # (x, y) mm or None
    footChanged = Signal()                     # a corner was picked or moved

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host                       # MainWindow: .doc, .sel, .select(), .mutate(), .foot
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(360, 320)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.drag = None
        self._panning = None
        self.foot_sel = None
        self.font_small = app_font(8)
        self._warn_icon = icon("warn", C["warn"], 16)

    # ------------------------------------------------------------ geometry
    @property
    def doc(self):
        return self.host.doc

    def _geo(self):
        doc = self.doc
        b, c = doc.box, doc.plate["clr"]
        pad = 64
        bw, bd = doc.box_size()
        fit = min((self.width() - 2 * pad) / (bw + 2 * WALL), (self.height() - 2 * pad) / (bd + 2 * WALL))
        s = max(0.05, fit) * self.zoom
        pw, pd = doc.plate_size()
        ox = (self.width() - pw * s) / 2 + self.pan.x()
        oy = (self.height() - pd * s) / 2 + self.pan.y()
        return s, ox, oy

    def scale(self):
        return self._geo()[0]

    def to_screen(self, x, y):
        s, ox, oy = self._geo()
        return QPointF(ox + x * s, oy + y * s)

    def to_mm(self, pt):
        s, ox, oy = self._geo()
        return (pt.x() - ox) / s, (pt.y() - oy) / s

    def _mm_transform(self):
        s, ox, oy = self._geo()
        return QTransform(s, 0, 0, s, ox, oy)

    def screen_rect(self, x, y, w, d):
        a = self.to_screen(x, y)
        s = self.scale()
        return QRectF(a.x(), a.y(), w * s, d * s)

    def box_points(self):
        """Box outline in plan (plate) coordinates."""
        c = self.doc.inset()
        return [(x - c, y - c) for x, y in self.doc.box_poly()]

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["stage"]))
        doc = self.doc
        P = doc.plate
        s = self.scale()
        foot = self.host.foot
        T = self._mm_transform()

        bp = self.box_points()
        p.save()
        p.setTransform(T)
        # box wall, then the floor inside it
        wall = QPen(QColor(C["wall"]), WALL * 2)
        wall.setJoinStyle(Qt.RoundJoin)
        p.setPen(wall)
        p.setBrush(QColor(C["floor"]))
        p.drawPath(_path(bp))
        p.setPen(_pen(C["wall2"], 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(_path(PL.offset(bp, WALL) if len(bp) >= 3 else bp))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["floor"]))
        p.drawPath(_path(bp))
        plate = doc.plate_poly()
        pw, pd = doc.plate_size()
        tray = doc.tray()
        if tray:
            # the tray's rim, and the floor of the layer below for reference
            p.setBrush(QColor(C["rim"]))
            p.setPen(_pen(C["wall2"], 1))
            p.drawPath(_path(doc.tray_outline()))
            if tray.get("handles", True):
                bx, by, bw_, bd_ = PL.bbox(doc.tray_outline())
                p.setBrush(QColor(C["accent"]))
                p.setPen(Qt.NoPen)
                for xa in (bx, bx + bw_ - M.TRAY_RIM):
                    p.drawRect(QRectF(xa, by + bd_ / 2 - 45, M.TRAY_RIM, 90))
            p.setPen(Qt.NoPen)
            if P["mount"] == "loose":
                p.setBrush(QColor(C["plate"]))
                p.drawPath(_path(plate))
        if P["mount"] != "loose":
            p.setBrush(QColor(C["plate"]))
            p.drawPath(_path(plate))
            p.setClipPath(_path(plate))
            if doc.grid_on() and P["grid"] * s > 3.5:
                p.setBrush(QColor(C["plateDot"]))
                r = min(2.4, P["grid"] * 0.2)
                for x, y in doc.grid_points():
                    p.drawEllipse(QPointF(x, y), r, r)
            if doc.gf_on():
                # Gridfinity pockets: whole cells, and partial cells in a warmer tone
                p.setPen(_pen(C["gfEdge"], 1))
                for c in doc.gf_cells():
                    p.setBrush(QColor(C["gfCell"] if c["full"] else C["gfPart"]))
                    m = min(2.0, c["w"] * 0.06, c["d"] * 0.06)
                    p.drawRoundedRect(QRectF(c["x"] + m, c["y"] + m, c["w"] - 2 * m, c["d"] - 2 * m), 3.5, 3.5)
                p.setPen(Qt.NoPen)
            xs, ys = doc.tile_seams()
            p.setPen(_pen(C["seam"], 1.2, Qt.DashLine))
            for x in xs[1:-1]:
                p.drawLine(QPointF(x, 0), QPointF(x, pd))
            for y in ys[1:-1]:
                p.drawLine(QPointF(0, y), QPointF(pw, y))
            p.setClipping(False)
        if tray:
            low = doc.below()
            lo, mo = doc.origin(low), doc.origin()
            with doc.on(low):
                lp = [(x + lo[0] - mo[0], y + lo[1] - mo[1]) for x, y in doc.plate_poly()]
            p.setPen(_pen(C["seam"], 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawPath(_path(lp))
            if tray.get("legs", True):
                p.setPen(_pen("#9aa3a9", 1.2))
                p.setBrush(QColor(C["legTop"]))
                for sp in doc.leg_spots(doc.surface):
                    p.drawEllipse(QPointF(sp["tx"], sp["ty"]), 3.0, 3.0)
        # feet of the tray standing on this layer, and keep-clear areas
        up = doc.above()
        if up and doc.tray(up).get("legs", True):
            for sp in doc.leg_spots(up):
                x, y, w, d = sp["r"]
                p.setPen(_pen("#b9c1c6", 1.2))
                p.setBrush(QColor(C["legFoot"]))
                p.drawRoundedRect(QRectF(x, y, w, d), 2, 2)
                p.setPen(_pen("#2b3236", 1))
                p.drawLine(QPointF(x + 3, y + 3), QPointF(x + w - 3, y + d - 3))
                p.drawLine(QPointF(x + w - 3, y + 3), QPointF(x + 3, y + d - 3))
        for k in doc.d.get("keepclear", {}).get(doc.surface, []):
            x, y, w, d = k["r"]
            p.setPen(_pen(C["warn"], 1.4, Qt.DashLine))
            hatch = QColor(C["warn"])
            hatch.setAlpha(60)
            p.setBrush(QBrush(hatch, Qt.BDiagPattern))
            p.drawRect(QRectF(x, y, w, d))
        p.restore()
        # tile numbers
        if P["mount"] != "loose" and doc.tile_count() > 1:
            xs, ys = doc.tile_seams()
            p.setFont(self.font_small)
            col = QColor(C["seam"])
            col.setAlphaF(0.75)
            p.setPen(col)
            k = 1
            for j in range(len(ys) - 1):
                for i in range(len(xs) - 1):
                    tx, ty = xs[i + 1] - 8 / s, ys[j + 1] - 8 / s
                    if PL.contains(plate, tx, ty):
                        q = self.to_screen(tx, ty)
                        t = ("Tile %d (%s)" % (k, doc.tile_id(doc.surface, k - 1))) if P.get("partIds", True) \
                            else "Tile %d" % k
                        p.drawText(QPointF(q.x() - QFontMetricsF(self.font_small).horizontalAdvance(t), q.y()), t)
                    k += 1
        self._dims(p, s)

        # holders
        sel = self.host.sel
        moving = self.drag["id"] if self.drag and self.drag.get("src") == "move" and self.drag.get("moved") else None
        for h in doc.holders():
            x, y, w, d = doc.rect(h)
            dm = doc.dims(h)
            p.save()
            p.setTransform(T)
            p.translate(x, y)
            p.setOpacity(0.35 if (foot or h["id"] == moving) else 1.0)
            paint_holder(p, h, dm, foot=doc.gf_footprint(h))
            sp = doc.split_plan(h)
            if sp is not None:
                # seams where a holder too big for the print bed is cut into pieces
                p.setPen(_pen(C["seam"] if sp["ok"] else C["bad"], 1.6, Qt.DashLine))
                for sx in sp["xs"]:
                    p.drawLine(QPointF(sx, -2), QPointF(sx, d + 2))
                for sy in sp["ys"]:
                    p.drawLine(QPointF(-2, sy), QPointF(w + 2, sy))
                if not sp["ok"]:
                    p.setPen(_pen(C["warn"], 2, Qt.DashLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRoundedRect(QRectF(0, 0, w, d), 4, 4)
            bad = not doc.fits(h)
            if bad:
                p.setPen(_pen(C["bad"], 2))
                p.setBrush(QColor(223, 69, 73, 90))
                p.drawRoundedRect(QRectF(0, 0, w, d), 4, 4)
            if h["id"] == sel and not foot:
                p.setPen(_pen(C["select"], 2.5))
                p.setBrush(Qt.NoBrush)
                m = 1.5 / s
                p.drawRoundedRect(QRectF(-m, -m, w + 2 * m, d + 2 * m), 5, 5)
                if doc.grid_on():
                    self._sockets(p, h, x, y, w, d, s)
                if doc.stretchable(h):
                    self._edge_handles(p, w, d, s)
            p.restore()
            r = self.screen_rect(x, y, w, d)
            if not foot:
                self._label(p, h, r)
                if (doc.height_over(h) > 0 or not doc.bed_ok(h)) and r.width() > 22:
                    self._warn_icon.paint(p, int(r.right() - 19), int(r.top() + 3), 16, 16)
        # clips
        p.save()
        p.setTransform(T)
        p.setOpacity(0.35 if foot else 1.0)
        for k in doc.clips():
            w, d = (12, 6) if k["v"] else (6, 12)
            p.setPen(_pen("#6b767d", 0.8))
            p.setBrush(QColor(C["clip"]))
            p.drawRoundedRect(QRectF(k["x"] - w / 2, k["y"] - d / 2, w, d), 2, 2)
            if k["v"]:
                p.drawLine(QPointF(k["x"], k["y"] - 3), QPointF(k["x"], k["y"] + 3))
            else:
                p.drawLine(QPointF(k["x"] - 3, k["y"]), QPointF(k["x"] + 3, k["y"]))
        p.restore()

        if not doc.holders() and not self.drag and not foot:
            p.setPen(QColor(C["matInk"]))
            p.setFont(app_font(10))
            where = ("The lid organiser is empty." if doc.surface == "lid" else
                     "%s is empty." % doc.surface_name() if doc.is_tray() else "The box is empty.")
            p.drawText(self.screen_rect(0, 0, pw, pd), Qt.AlignCenter | Qt.TextWordWrap,
                       where + "\nDrag a holder here from the list on the left.")
        if self.drag and self.drag.get("ghost"):
            self._ghost(p, T, s)
        if foot:
            self._foot_editor(p, s)
        p.end()

    def _edge_handles(self, p, w, d, s):
        """Grab bars in the middle of each wall of a selected Gridfinity bin: drag one to stretch the bin."""
        a, b = 8.0 / s, 30.0 / s
        p.setPen(_pen(C["select"], 2.0 / s))
        p.setBrush(QColor("#ffffff"))
        for cx, cy, hw, hd in ((0, d / 2, a, b), (w, d / 2, a, b), (w / 2, 0, b, a), (w / 2, d, b, a)):
            p.drawRoundedRect(QRectF(cx - hw / 2, cy - hd / 2, hw, hd), a / 2, a / 2)

    def _bin_edge_at(self, pos):
        """Which wall of the selected Gridfinity bin is under the pointer: "L", "R", "T", "B" or None."""
        doc = self.doc
        h = doc.find(self.host.sel) if self.host.sel is not None else None
        if h is None or not doc.stretchable(h):
            return None
        x, y, w, d = doc.rect(h)
        a, b = self.to_screen(x, y), self.to_screen(x + w, y + d)
        px, py = pos.x(), pos.y()
        t = 7.0
        within_y = a.y() - t <= py <= b.y() + t
        within_x = a.x() - t <= px <= b.x() + t
        hits = []
        if within_y:
            hits += [(abs(px - a.x()), "L"), (abs(px - b.x()), "R")]
        if within_x:
            hits += [(abs(py - a.y()), "T"), (abs(py - b.y()), "B")]
        hits = [hv for hv in hits if hv[0] <= t]
        return min(hits)[1] if hits else None

    def _sockets(self, p, h, x, y, w, d, s):
        """Dashed circles at the outer pegs a selected holder drops onto."""
        doc = self.doc
        g = doc.plate["grid"]
        xs = sorted({gx for gx, gy in doc.grid_points() if x + 3 < gx < x + w - 3})
        ys = sorted({gy for gx, gy in doc.grid_points() if y + 3 < gy < y + d - 3})
        if not xs or not ys:
            return
        px = [xs[0], xs[-1]] if len(xs) > 1 else xs
        py = [ys[0], ys[-1]] if len(ys) > 1 else ys
        p.setPen(_pen("#3a4247", 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        for a in px:
            for b in py:
                p.drawEllipse(QPointF(a - x, b - y), g * 0.2, g * 0.2)

    def _label(self, p, h, r):
        if r.width() < 40 or r.height() < 16:
            return
        text = h.get("label") or ""
        if not text:
            return
        f = app_font(max(6.5, min(8.5, r.height() / 4)))
        f.setBold(True)
        fm = QFontMetricsF(f)
        t = fm.elidedText(text, Qt.ElideRight, r.width() - 8)
        pill = QRectF(r.left() + 3, r.bottom() - fm.height() - 4, fm.horizontalAdvance(t) + 8, fm.height() + 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 190))
        p.drawRoundedRect(pill, 3, 3)
        p.setFont(f)
        p.setPen(QColor("#2b3236"))
        p.drawText(pill, Qt.AlignCenter, t)

    def _dims(self, p, s):
        doc = self.doc
        b, c = doc.box, doc.plate["clr"]
        bx0, by0, bw, bd = PL.bbox(self.box_points())
        ink = QColor(C["ink2"])
        p.setPen(QPen(ink, 1))
        p.setFont(app_font(8.5))
        fm = QFontMetricsF(p.font())
        top = self.to_screen(bx0, by0).y() - WALL * s - 16
        left = self.to_screen(bx0, by0).x() - WALL * s - 16
        a, z = self.to_screen(bx0, 0).x(), self.to_screen(bx0 + bw, 0).x()
        p.drawLine(QPointF(a, top), QPointF(z, top))
        p.drawLine(QPointF(a, top - 4), QPointF(a, top + 4))
        p.drawLine(QPointF(z, top - 4), QPointF(z, top + 4))
        lid = doc.surface == "lid"
        bw_, bd_ = doc.box_size()
        t = "%s inside%s%s" % (M.with_unit(doc.d, bw_), " the lid, seen from above" if lid else
                                (" at %s up" % M.with_unit(doc.d, doc.surface_z())) if doc.is_tray() else "",
                                " (widest)" if b.get("shape") else "")
        p.drawText(QPointF((a + z) / 2 - fm.horizontalAdvance(t) / 2, top - 6), t)
        a, z = self.to_screen(0, by0).y(), self.to_screen(0, by0 + bd).y()
        p.drawLine(QPointF(left, a), QPointF(left, z))
        p.drawLine(QPointF(left - 4, a), QPointF(left + 4, a))
        p.drawLine(QPointF(left - 4, z), QPointF(left + 4, z))
        p.save()
        t = M.with_unit(doc.d, bd_)
        p.translate(left - 6, (a + z) / 2)
        p.rotate(-90)
        p.drawText(QPointF(-fm.horizontalAdvance(t) / 2, 0), t)
        p.restore()
        f = self.to_screen(bx0 + bw / 2, by0 + bd)
        t = "FRONT" if not lid else "FRONT (HINGE AT THE BACK)"
        p.setFont(self.font_small)
        fm = QFontMetricsF(self.font_small)
        p.setPen(QColor(C["ink3"]))
        p.drawText(QPointF(f.x() - fm.horizontalAdvance(t) / 2, f.y() + WALL * s + 18), t)

    def _ghost(self, p, T, s):
        g = self.drag["ghost"]
        h, x, y, ok = g["h"], g["x"], g["y"], g["ok"]
        dm = self.doc.dims(h)
        w, d = dm["w"], dm["d"]
        p.save()
        p.setTransform(T)
        p.translate(x, y)
        p.setOpacity(0.88)
        paint_holder(p, h, dm)
        p.setOpacity(1.0)
        p.setPen(_pen("#7fd3a8" if ok else C["bad"], 2))
        p.setBrush(QColor(127, 211, 168, 50) if ok else QColor(223, 69, 73, 110))
        p.drawRoundedRect(QRectF(0, 0, w, d), 4, 4)
        p.restore()
        at = g.get("at")
        if at is None:
            return
        text = "%s · %s × %s %s%s" % (h["name"], M.to_units(self.doc.d, w), M.to_units(self.doc.d, d),
                                       M.unit_label(self.doc.d), "" if ok else " · won't fit here")
        f = app_font(9)
        fm = QFontMetricsF(f)
        tw, th = fm.horizontalAdvance(text) + 16, fm.height() + 8
        bx, by = at.x() + 16, at.y() + 18
        if bx + tw > self.width() - 6:
            bx = at.x() - tw - 12
        if by + th > self.height() - 6:
            by = at.y() - th - 12
        box = QRectF(bx, by, tw, th)
        p.setPen(Qt.NoPen if not ok else QPen(QColor(C["line2"]), 1))
        p.setBrush(QColor(C["bad"]) if not ok else QColor("#ffffff"))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(QColor("#ffffff") if not ok else QColor(C["ink"]))
        p.setFont(f)
        p.drawText(box, Qt.AlignCenter, text)

    def _foot_editor(self, p, s):
        doc = self.doc
        c = doc.plate["clr"]
        pts = [(x - c, y - c) for x, y in doc.edit_points()]
        scr = [self.to_screen(x, y) for x, y in pts]
        pen = QPen(QColor(C["accent"]), 2, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(QPolygonF(scr))
        f = app_font(8.5)
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetricsF(f)
        for i, a in enumerate(scr):
            b = scr[(i + 1) % len(scr)]
            ln = math.hypot(pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1])
            if ln * s > 60:
                t = M.with_unit(doc.d, ln)
                m = (a + b) / 2
                r = QRectF(m.x() - fm.horizontalAdvance(t) / 2 - 4, m.y() - fm.height() / 2 - 1,
                           fm.horizontalAdvance(t) + 8, fm.height() + 2)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(C["shell"]))
                p.drawRoundedRect(r, 3, 3)
                p.setPen(QColor(C["accentHi"]))
                p.drawText(r, Qt.AlignCenter, t)
        for i, a in enumerate(scr):
            p.setPen(QPen(QColor(C["accent"]), 2))
            p.setBrush(QColor(C["accent"]) if self.foot_sel == i else QColor("#ffffff"))
            p.drawEllipse(a, 6.5, 6.5)

    # ------------------------------------------------------------ external drag (from the library)
    def begin_external(self, spec):
        """spec: {"entry": library entry dict}"""
        if self.host.foot:
            self.host.set_foot(False)
        e = spec["entry"]
        h = M.new_holder(-1, e["key"], 0, 0, lib_entry=e)
        self.drag = {"src": "lib", "h": h, "fit": e["key"] in ("fit", "gffit"), "ok": None}
        self.update()

    def rotate_external(self):
        d = self.drag
        if d and d["src"] == "lib" and not d["fit"]:
            d["h"]["rot"] = (d["h"].get("rot", 0) + 90) % 360

    def external_move(self, gpos):
        if not self.drag:
            return
        pos = QPointF(self.mapFromGlobal(gpos))
        if not self.rect().contains(pos.toPoint()) or not self.isVisible():
            self.drag["ghost"], self.drag["ok"] = None, None
            self.update()
            return
        self._place_move(pos)

    def external_drop(self, gpos):
        d, self.drag = self.drag, None
        self.update()
        if not d:
            return
        pos = self.mapFromGlobal(gpos)
        if not self.rect().contains(pos) or not self.isVisible():
            return
        g = d.get("ghost")
        if not g:
            return
        if not g["ok"]:
            self.status.emit("%s won't fit there. Try a clear spot, or make it smaller on the right." % d["h"]["name"], True)
            return
        h = d["h"]
        h["x"], h["y"] = g["x"], g["y"]
        self.host.add_holder(h)

    def external_cancel(self):
        self.drag = None
        self.update()

    def _place_move(self, pos):
        doc, d = self.doc, self.drag
        x, y = self.to_mm(pos)
        h = d["h"]
        if d.get("fit"):
            fr = doc.free_rect_at(x, y)
            if fr:
                h["p"]["w"], h["p"]["d"] = round(fr[2], 2), round(fr[3], 2)
                gfbin = h["geo"] == "gfbin"
                h["p"]["divX"] = 1 if gfbin else max(1, round(fr[2] / 70))
                h["p"]["divY"] = 1 if gfbin else max(1, round(fr[3] / 70))
                if doc.gf_on():
                    h["p"]["fit"] = True          # keep the exact size instead of whole cells
                px, py = fr[0], fr[1]
            else:
                h["p"]["w"], h["p"]["d"] = 60.0, 60.0
                px, py = doc.snap_xy(x - 30, y - 30, self.host.snap_step())
        else:
            dm = doc.dims(h)
            ox, oy = d.get("off") or (dm["w"] / 2, dm["d"] / 2)
            px, py = doc.snap_xy(x - ox, y - oy, self.host.snap_step())
        ok = doc.fits_at(doc.rect(h, px, py), d.get("id", -1))
        d["ghost"] = {"h": h, "x": px, "y": py, "ok": ok, "at": pos}
        d["ok"] = ok
        self.cursorMoved.emit((x, y))
        self.update()

    # ------------------------------------------------------------ mouse
    def holder_at(self, pos):
        x, y = self.to_mm(pos)
        for h in reversed(self.doc.holders()):
            rx, ry, w, d = self.doc.rect(h)
            if rx <= x <= rx + w and ry <= y <= ry + d:
                return h
        return None

    def _corner_at(self, pos):
        c = self.doc.plate["clr"]
        for i, (x, y) in enumerate(self.doc.edit_points()):
            q = self.to_screen(x - c, y - c)
            if (q - pos).manhattanLength() < 12:
                return i
        return None

    def _edge_at(self, pos):
        c = self.doc.plate["clr"]
        pts = [self.to_screen(x - c, y - c) for x, y in self.doc.edit_points()]
        best, bi, bt = 9.0, None, 0.5
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            dx, dy = b.x() - a.x(), b.y() - a.y()
            L2 = dx * dx + dy * dy
            if L2 < 1:
                continue
            t = max(0.0, min(1.0, ((pos.x() - a.x()) * dx + (pos.y() - a.y()) * dy) / L2))
            dist = math.hypot(a.x() + t * dx - pos.x(), a.y() + t * dy - pos.y())
            if dist < best:
                best, bi, bt = dist, i, t
        return (bi, bt) if bi is not None else None

    def mousePressEvent(self, e):
        pos = e.position()
        self.setFocus()
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and e.modifiers() & Qt.AltModifier):
            self._panning = (pos, QPointF(self.pan))
            self.setCursor(Qt.ClosedHandCursor)
            return
        if e.button() != Qt.LeftButton:
            return
        doc = self.doc
        if self.host.foot:
            i = self._corner_at(pos)
            self.foot_sel = i
            self.footChanged.emit()
            if i is not None:
                self.drag = {"src": "corner", "i": i, "before": doc.snapshot(), "moved": False,
                             "pts": doc.edit_points()}
            self.update()
            return
        side = self._bin_edge_at(pos)
        if side:
            h = doc.find(self.host.sel)
            self.drag = {"src": "edge", "id": h["id"], "side": side, "before": doc.snapshot(), "moved": False,
                         "name": h["name"], "r": doc.rect(h), "ok": True}
            return
        h = self.holder_at(pos)
        if h is None:
            self.host.select(None)
            return
        self.host.select(h["id"])
        x, y = self.to_mm(pos)
        self.drag = {"src": "move", "id": h["id"], "h": dict(h), "off": (x - h["x"], y - h["y"]), "moved": False,
                     "press": pos}

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self.host.foot:
            if self._corner_at(e.position()) is not None:
                return
            hit = self._edge_at(e.position())
            if hit is None:
                return
            i, t = hit
            t = max(0.05, min(0.95, t))
            doc = self.doc

            def apply():
                pts = doc.edit_points()
                a, b = pts[i], pts[(i + 1) % len(pts)]
                pts.insert(i + 1, [round(a[0] + t * (b[0] - a[0]), 1), round(a[1] + t * (b[1] - a[1]), 1)])
                doc.set_shape(pts)
                doc.d["profile"] = "custom"
            self.drag = None
            if self.host.mutate(apply):
                self.foot_sel = i + 1
                self.footChanged.emit()
                self.status.emit("Corner added. Drag it to shape the footprint.", False)

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = self.to_mm(pos)
        if self._panning:
            start, pan0 = self._panning
            self.pan = pan0 + (pos - start)
            self.update()
            return
        d = self.drag
        if not d:
            pw, pd = self.doc.plate_size()
            self.cursorMoved.emit((x, y) if -1 <= x <= pw + 1 and -1 <= y <= pd + 1 else None)
            if self.host.foot:
                if self._corner_at(pos) is not None:
                    self.setCursor(Qt.OpenHandCursor)
                elif self._edge_at(pos) is not None:
                    self.setCursor(Qt.CrossCursor)
                else:
                    self.setCursor(Qt.ArrowCursor)
            else:
                side = self._bin_edge_at(pos)
                if side:
                    self.setCursor(Qt.SizeHorCursor if side in ("L", "R") else Qt.SizeVerCursor)
                else:
                    self.setCursor(Qt.SizeAllCursor if self.holder_at(pos) is not None else Qt.ArrowCursor)
            return
        if d["src"] == "move":
            if not d["moved"] and (pos - d["press"]).manhattanLength() < 4:
                return
            d["moved"] = True
            self._place_move(pos)
        elif d["src"] == "edge":
            self._edge_move(x, y)
        elif d["src"] == "corner":
            doc = self.doc
            c = doc.plate["clr"]
            snap = M.IN / 16 if doc.d["units"] == "in" else 1.0
            bx, by = round((x + c) / snap) * snap, round((y + c) / snap) * snap
            pts = d["pts"]
            i = d["i"]
            if e.modifiers() & Qt.ShiftModifier:
                pr = pts[(i - 1) % len(pts)]
                if abs(bx - pr[0]) < abs(by - pr[1]):
                    bx = pr[0]
                else:
                    by = pr[1]
            pts[i] = [bx, by]
            d["moved"] = True
            doc.box["shape"] = [list(q) for q in pts]     # live preview; committed on release
            self.status.emit("Corner %d: %s from the left wall, %s from the back. Hold Shift to keep the edge square." %
                             (i + 1, M.with_unit(doc.d, bx), M.with_unit(doc.d, by)), False)
            self.update()

    def _edge_move(self, x, y):
        """Live preview of a stretched bin: the dragged wall snaps to the nearest cell line."""
        doc, d = self.doc, self.drag
        doc.d = copy.deepcopy(d["before"])
        h = doc.find(d["id"])
        r = doc.gf_stretch(h, d["side"], x if d["side"] in ("L", "R") else y)
        if r != d["r"]:
            d["moved"] = True
        d["r"] = r
        doc.set_bin_rect(h, r)
        d["ok"] = doc.fits(h)
        n = len(doc.gf_cover(r))
        self.status.emit("%s: %s × %s over %d cell%s.%s" % (
            d["name"], M.with_unit(doc.d, r[2]), M.with_unit(doc.d, r[3]), n, "" if n == 1 else "s",
            "" if d["ok"] else " It won't fit there."), not d["ok"])
        self.update()

    def mouseReleaseEvent(self, e):
        if self._panning:
            self._panning = None
            self.setCursor(Qt.ArrowCursor)
            return
        d, self.drag = self.drag, None
        self.update()
        if not d:
            return
        doc = self.doc
        if d["src"] == "move" and d["moved"]:
            g = d.get("ghost")
            if not g or not g["ok"]:
                self.status.emit("%s won't fit there, so it stayed put." % d["h"]["name"], True)
                return
            hid, nx, ny = d["id"], g["x"], g["y"]
            self.host.mutate(lambda: doc.find(hid).update(x=nx, y=ny))
            self.status.emit("Moved %s." % d["h"]["name"], False)
        elif d["src"] == "edge":
            doc.d = d["before"]
            if not d["moved"]:
                return
            if not d["ok"]:
                self.status.emit("%s won't stretch there, so it kept its size." % d["name"], True)
                return
            hid, r = d["id"], d["r"]
            self.host.mutate(lambda: doc.set_bin_rect(doc.find(hid), r))
            self.status.emit("Stretched %s to %s × %s." % (d["name"], M.with_unit(doc.d, r[2]),
                                                           M.with_unit(doc.d, r[3])), False)
        elif d["src"] == "corner" and d["moved"]:
            pts = d["pts"]
            doc.d = d["before"]

            def apply():
                doc.set_shape(pts)
                doc.d["profile"] = "custom"
            self.host.mutate(apply)
            bad = sum(1 for s in doc.surfaces() for h in doc.holders(s) if not doc.fits(h, s))
            if bad:
                self.status.emit("%d holder%s no longer fit the new shape and are outlined in red." %
                                 (bad, "" if bad == 1 else "s"), True)
            self.footChanged.emit()

    def leaveEvent(self, e):
        self.cursorMoved.emit(None)

    def wheelEvent(self, e):
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.set_zoom(self.zoom * f, e.position())

    def set_zoom(self, z, about=None):
        z = max(0.4, min(8.0, z))
        if about is not None:
            mx, my = self.to_mm(about)
            self.zoom = z
            q = self.to_screen(mx, my)
            self.pan += about - q
        else:
            self.zoom = z
        self.update()

    def fit(self):
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.update()

    def keyPressEvent(self, e):
        doc = self.doc
        k = e.key()
        if k == Qt.Key_Escape:
            if self.drag:
                if self.drag.get("src") in ("corner", "edge"):
                    doc.d = self.drag["before"]
                self.drag = None
                self.update()
                self.status.emit("Cancelled.", False)
            elif self.host.foot:
                self.host.set_foot(False)
            else:
                self.host.select(None)
            return
        if self.host.foot:
            if k in (Qt.Key_Delete, Qt.Key_Backspace) and self.foot_sel is not None:
                self.host.remove_corner(self.foot_sel)
                return
            return super().keyPressEvent(e)
        h = doc.find(self.host.sel) if self.host.sel is not None else None
        if h is None:
            return super().keyPressEvent(e)
        if k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            if doc.snap_on():
                st = doc.pitch()
            elif doc.d["units"] == "in":
                st = M.IN / 2 if e.modifiers() & Qt.ShiftModifier else M.IN / 16
            else:
                st = 10.0 if e.modifiers() & Qt.ShiftModifier else 1.0
            nx = h["x"] + {Qt.Key_Left: -st, Qt.Key_Right: st}.get(k, 0)
            ny = h["y"] + {Qt.Key_Up: -st, Qt.Key_Down: st}.get(k, 0)
            if not doc.fits_at(doc.rect(h, nx, ny), h["id"]):
                self.status.emit("Can't nudge %s that way: it would overlap or leave the plate." % h["name"], True)
                return
            hid = h["id"]
            self.host.mutate(lambda: doc.find(hid).update(x=nx, y=ny))
            return
        super().keyPressEvent(e)
