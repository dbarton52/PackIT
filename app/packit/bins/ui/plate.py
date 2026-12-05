"""The construction plate: a to-scale top view of the current level.

Bins are placed by dragging from the library (an "external" drag driven by
the library widget), moved by dragging, resized with edge handles, and
nudged with the arrow keys. Every placement is checked against the fit rules
and refused, shown in red, when it doesn't fit."""

import math

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QLinearGradient)
from PySide6.QtWidgets import QWidget

from .. import model as M
from .. import subdiv as SD
from .theme import C, KIND_COLORS, app_font

HANDLE = 6.0


class PlateView(QWidget):
    selectionChanged = Signal(object)          # bin id or None
    status = Signal(str, bool)                 # message, is_problem
    cursorMoved = Signal(object)               # (x, y) mm or None
    fillerWanted = Signal(dict, object)        # gap rect, global pos

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host                       # BinsWindow: .doc, .mutate(), .sel
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(360, 320)
        self.zoom, self.pan = 1.0, QPointF(0, 0)
        self.drag = None                       # active drag state
        self.ghost = None                      # what to draw for the drag
        self._panning = None
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.font_small = app_font(8)
        self.font_label = app_font(8.5)

    # ------------------------------------------------------------ geometry
    @property
    def doc(self):
        return self.host.doc

    def _geo(self):
        W, D = self.doc.d["drawer"]["w"], self.doc.d["drawer"]["d"]
        m = 58
        s = min((self.width() - 2 * m) / W, (self.height() - 2 * m) / D) * self.zoom
        s = max(s, 0.05)
        ox = (self.width() - W * s) / 2 + self.pan.x()
        oy = (self.height() - D * s) / 2 + self.pan.y()
        return s, ox, oy, D

    def to_screen(self, x, y):
        s, ox, oy, D = self._geo()
        return QPointF(ox + x * s, oy + (D - y) * s)

    def rect_screen(self, x, y, w, d):
        s, _, _, _ = self._geo()
        tl = self.to_screen(x, y + d)
        return QRectF(tl.x(), tl.y(), w * s, d * s)

    def to_mm(self, pt):
        s, ox, oy, D = self._geo()
        return (pt.x() - ox) / s, D - (pt.y() - oy) / s

    def scale(self):
        return self._geo()[0]

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["stage"]))
        doc = self.doc
        W, D = doc.d["drawer"]["w"], doc.d["drawer"]["d"]
        s = self.scale()
        full = self.rect_screen(0, 0, W, D)
        # drawer body
        p.setPen(QPen(QColor("#aeb9be"), 1))
        p.setBrush(QColor("#d4dbde"))
        p.drawRoundedRect(full.adjusted(-10, -10, 10, 10), 6, 6)
        lv, cur = doc.level(), doc.cur
        P = doc.plate_rect()
        pr = self.rect_screen(P["x"], P["y"], P["w"], P["d"])
        if cur > 0:
            p.fillRect(full, QColor("#5d6b67"))
            for b in doc.level(cur - 1)["bins"]:
                r = self.rect_screen(b["x"], b["y"], b["w"], b["d"])
                p.setPen(QPen(QColor("#c4d0cb"), 1, Qt.DashLine))
                p.setBrush(QColor("#8e9c97"))
                p.drawRoundedRect(r, 3 * s, 3 * s)
        mat = QColor(C["mat"])
        if lv["mode"] == "stack" and cur > 0:
            mat.setAlphaF(0.25)
        elif cur > 0:
            mat.setAlphaF(0.82)
        p.fillRect(pr, mat)
        self._grid(p, pr, s)
        if lv["mode"] != "stack":
            self._hatch(p, pr)
        if cur > 0 and lv["mode"] == "tray":
            for b in doc.level(cur - 1)["bins"]:
                r = self.rect_screen(b["x"], b["y"], b["w"], b["d"])
                p.setPen(QPen(QColor(217, 235, 227, 140), 1, Qt.DashLine))
                p.setBrush(QColor(217, 235, 227, 18))
                p.drawRoundedRect(r, 3 * s, 3 * s)
            p.setPen(QPen(QColor(C["matInk"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(pr)
        if cur > 0 and lv["mode"] == "stack":
            p.setFont(self.font_small)
            for b in doc.level(cur - 1)["bins"]:
                if not b["stacking"] and b["kind"] != "gf":
                    continue
                r = self.rect_screen(b["x"], b["y"], b["w"], b["d"])
                p.setPen(QPen(QColor(C["matInk"]), 1, Qt.DashLine))
                p.setBrush(QColor(C["mat"]))
                p.drawRoundedRect(r, 3 * s, 3 * s)
                p.drawText(r, Qt.AlignCenter, M.dims(doc.d, b["w"], b["d"]))
        # Gridfinity baseplate cells under GF bins, and the full grid while dragging one
        g = doc.gf_origin()
        p.setPen(QPen(QColor(217, 235, 227, 90), 1))
        for b in lv["bins"]:
            if b["kind"] != "gf":
                continue
            u, v = M.Doc.gf_units(b)
            i0 = round((b["x"] - M.GFGAP / 2 - g["ox"]) / M.GF)
            j0 = round((b["y"] - M.GFGAP / 2 - g["oy"]) / M.GF)
            for i in range(u):
                for j in range(v):
                    p.setBrush(QColor(C["matDeep"]))
                    p.drawRect(self.rect_screen(g["ox"] + (i0 + i) * M.GF, g["oy"] + (j0 + j) * M.GF, M.GF, M.GF))
        if self.drag and self.drag.get("kind") == "gf":
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(217, 235, 227, 115), 1))
            for i in range(g["nx"]):
                for j in range(g["ny"]):
                    p.drawRoundedRect(self.rect_screen(g["ox"] + i * M.GF + 2, g["oy"] + j * M.GF + 2, M.GF - 4, M.GF - 4),
                                      3 * s, 3 * s)
        self._rulers(p, full, s)
        # bins
        sel = self.host.sel
        for b in lv["bins"]:
            bad = bool(doc.problems(b, b["id"]))
            self.draw_bin(p, b, b["id"] == sel, bad=bad)
        if not lv["bins"] and lv["mode"] != "stack" and not self.drag:
            p.setPen(QColor(C["matInk"]))
            p.setFont(app_font(10))
            msg = ("This tray is empty. The dashed outlines are the bins holding it up.\n"
                   if cur > 0 else "The drawer is empty.\n") + "Drag a bin here from the list on the left."
            p.drawText(pr, Qt.AlignCenter | Qt.TextWordWrap, msg)
        if self.ghost:
            self._draw_ghost(p, s)
        p.end()

    def _grid(self, p, pr, s):
        doc = self.doc
        inch = doc.d["units"] == "in"
        minor, major = (M.IN / 2, M.IN) if inch else (10.0, 50.0)
        p.save()
        p.setClipRect(pr)
        W, D = doc.d["drawer"]["w"], doc.d["drawer"]["d"]
        for step, alpha in ((minor, 26), (major, 56)):
            if step * s < 4:
                continue
            p.setPen(QPen(QColor(217, 235, 227, alpha), 1))
            k = 0
            while k * step <= W + 1e-6:
                x = self.to_screen(k * step, 0).x()
                p.drawLine(QPointF(x, pr.top()), QPointF(x, pr.bottom()))
                k += 1
            k = 0
            while k * step <= D + 1e-6:
                y = self.to_screen(0, k * step).y()
                p.drawLine(QPointF(pr.left(), y), QPointF(pr.right(), y))
                k += 1
        p.restore()

    def _hatch(self, p, pr):
        p.save()
        p.setClipRect(pr)
        p.setPen(QPen(QColor(217, 235, 227, 60), 1.1))
        step = 7.0
        x = pr.left() - pr.height()
        while x < pr.right():
            p.drawLine(QPointF(x, pr.bottom()), QPointF(x + pr.height(), pr.top()))
            x += step * 1.414
        p.restore()

    def _rulers(self, p, full, s):
        doc = self.doc
        inch = doc.d["units"] == "in"
        tick, lab = (M.IN / 4, M.IN) if inch else (10.0, 50.0)
        W, D = doc.d["drawer"]["w"], doc.d["drawer"]["d"]
        p.setFont(self.font_small)
        fm = QFontMetricsF(self.font_small)
        pen_t, ink = QPen(QColor("#76848a"), 1), QColor("#55636a")
        k = 0
        while k * tick <= W + 1e-6:
            x = k * tick
            q = self.to_screen(x, D)
            big = abs(x / lab - round(x / lab)) < 1e-6
            p.setPen(pen_t)
            p.drawLine(QPointF(q.x(), q.y() - 10), QPointF(q.x(), q.y() - 10 - (8 if big else 4)))
            if big and s * lab > 24:
                t = str(int(round(x / (M.IN if inch else 1)))) + (" in" if inch and x == 0 else "")
                p.setPen(ink)
                p.drawText(QPointF(q.x() - fm.horizontalAdvance(t) / 2, q.y() - 22), t)
            k += 1
        k = 0
        while k * tick <= D + 1e-6:
            y = k * tick
            q = self.to_screen(0, y)
            big = abs(y / lab - round(y / lab)) < 1e-6
            p.setPen(pen_t)
            p.drawLine(QPointF(q.x() - 10, q.y()), QPointF(q.x() - 10 - (8 if big else 4), q.y()))
            if big and s * lab > 18:
                t = str(int(round(y / (M.IN if inch else 1))))
                p.setPen(ink)
                p.drawText(QPointF(q.x() - 22 - fm.horizontalAdvance(t), q.y() + 4), t)
            k += 1
        f = self.to_screen(W / 2, 0)
        p.setPen(ink)
        t = "FRONT OF DRAWER"
        p.drawText(QPointF(f.x() - fm.horizontalAdvance(t) / 2, f.y() + 30), t)

    def draw_bin(self, p, b, selected=False, bad=False, ghost=False):
        doc, s = self.doc, self.scale()
        r = self.rect_screen(b["x"], b["y"], b["w"], b["d"])
        k = b["kind"]
        rad = min((3.75 if k == "gf" else doc.radius(b)) * s, r.width() / 2, r.height() / 2)
        if not ghost:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(11, 32, 27, 70))
            p.drawRoundedRect(r.translated(0, 1.5), rad, rad)
        fill = QColor(KIND_COLORS.get(k, "#f1ebde"))
        if ghost:
            fill.setAlphaF(0.88)
        pen = QPen(QColor(C["select"]) if selected else QColor(C["bad"]) if bad else QColor(30, 40, 35, 115),
                   2.5 if (selected or bad) else 1)
        if k == "fill" and not selected:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.setBrush(fill)
        p.drawRoundedRect(r, rad, rad)
        thin = QPen(QColor(30, 40, 35, 120), max(1.0, 1.2 * s))
        if k not in ("filler", "tool", "imported"):
            wall = max(doc.wall(b) * s, 1.0)
            inner = r.adjusted(wall * 2, wall * 2, -wall * 2, -wall * 2)
            p.setPen(QPen(QColor(30, 40, 35, 46), 1))
            p.setBrush(Qt.NoBrush)
            if inner.width() > 0 and inner.height() > 0:
                p.drawRoundedRect(inner, max(0, rad - wall), max(0, rad - wall))
            rem = k == "removable"
            sx = (b["subX"] if b["divAxis"] == "y" else 1) if rem else b["subX"]
            sy = (b["subY"] if b["divAxis"] == "x" else 1) if rem else b["subY"]
            dp = QPen(thin)
            if rem:
                dp.setStyle(Qt.DashLine)
            p.setPen(dp)
            L = lambda x, y: QPointF(r.left() + x * s, r.bottom() - y * s)
            custom = SD.is_custom(b)
            if custom and not rem:
                # hand-placed walls: low walls lighter, so the layout reads at a glance
                for w in b["walls"]:
                    x0, y0, x1, y1 = SD.wall_rect(doc, b, w, grow_ends=False)[:4]
                    q = QRectF(L(x0, y1), L(x1, y0)).normalized()
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(30, 40, 35, 80 if w.get("h") else 135))
                    if q.width() < 1:
                        q.adjust(-0.5, 0, 0.5, 0)
                    if q.height() < 1:
                        q.adjust(0, -0.5, 0, 0.5)
                    p.drawRect(q)
                p.setBrush(Qt.NoBrush)
            elif custom:
                ix0, iy0, ix1, iy1 = SD.inner(doc, b)
                for dv in b["dividers"]:
                    if b.get("divAxis", "x") == "x":
                        p.drawLine(L(ix0, dv["pos"]), L(ix1, dv["pos"]))
                    else:
                        p.drawLine(L(dv["pos"], iy0), L(dv["pos"], iy1))
            else:
                for i in range(1, max(1, sx)):
                    X = r.left() + r.width() * i / sx
                    p.drawLine(QPointF(X, inner.top()), QPointF(X, inner.bottom()))
                for j in range(1, max(1, sy)):
                    Y = r.top() + r.height() * j / sy
                    p.drawLine(QPointF(inner.left(), Y), QPointF(inner.right(), Y))
            if rem and b["pitch"] * s > 3 and not (custom and not b.get("extraSlots", True)):
                p.setPen(QPen(QColor("#7d93a6"), 1))
                n = int((b["d"] if b["divAxis"] == "x" else b["w"]) // b["pitch"])
                for i in range(1, n):
                    if b["divAxis"] == "x":
                        Y = r.bottom() - i * b["pitch"] * s
                        p.drawLine(QPointF(r.left() + wall, Y), QPointF(r.left() + wall * 2.6, Y))
                        p.drawLine(QPointF(r.right() - wall, Y), QPointF(r.right() - wall * 2.6, Y))
                    else:
                        X = r.left() + i * b["pitch"] * s
                        p.drawLine(QPointF(X, r.top() + wall), QPointF(X, r.top() + wall * 2.6))
                        p.drawLine(QPointF(X, r.bottom() - wall), QPointF(X, r.bottom() - wall * 2.6))
            band = min(6 * s, r.width() / 4, r.height() / 4)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(30, 40, 35, 26))
            for sd in b.get("scoops") or []:
                if sd == "front":
                    p.drawRect(QRectF(inner.left(), inner.bottom() - band, inner.width(), band))
                elif sd == "back":
                    p.drawRect(QRectF(inner.left(), inner.top(), inner.width(), band))
                elif sd == "left":
                    p.drawRect(QRectF(inner.left(), inner.top(), band, inner.height()))
                elif sd == "right":
                    p.drawRect(QRectF(inner.right() - band, inner.top(), band, inner.height()))
            if M.Doc.has_post(b):
                c = r.center()
                p.setBrush(QColor(30, 40, 35, 20))
                p.setPen(QPen(QColor(30, 40, 35, 115), 1))
                p.drawEllipse(c, 8 * s, 8 * s)
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c, 4.5 * s, 4.5 * s)
            p.setBrush(QColor("#6f7a80"))
            p.setPen(Qt.NoPen)
            if b["cornerMag"]:
                if k == "gf":
                    u, v = M.Doc.gf_units(b)
                    for i in range(u):
                        for j in range(v):
                            cx, cy = i * M.GF + M.GF / 2 - M.GFGAP / 2, j * M.GF + M.GF / 2 - M.GFGAP / 2
                            for dx in (-13, 13):
                                for dy in (-13, 13):
                                    q = self.to_screen(b["x"] + cx + dx, b["y"] + cy + dy)
                                    p.drawEllipse(q, 3.25 * s, 3.25 * s)
                else:
                    m = 7 * s
                    for q in (QPointF(r.left() + m, r.top() + m), QPointF(r.right() - m, r.top() + m),
                              QPointF(r.left() + m, r.bottom() - m), QPointF(r.right() - m, r.bottom() - m)):
                        p.drawEllipse(q, 3.25 * s, 3.25 * s)
            if b["subMag"]:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#6f7a80"), 1.5, Qt.DotLine))
                nx, ny = max(1, b["subX"]), max(1, b["subY"])
                if SD.is_custom(b) and k != "removable":
                    for rg in SD.regions(doc, b):
                        x0, y0, x1, y1 = rg["main"]
                        p.drawEllipse(L((x0 + x1) / 2, (y0 + y1) / 2), 3 * s, 3 * s)
                    nx = ny = 0
                for i in range(nx):
                    for j in range(ny):
                        q = QPointF(r.left() + r.width() * (i + .5) / nx, r.top() + r.height() * (j + .5) / ny)
                        p.drawEllipse(q, 3 * s, 3 * s)
        elif k == "tool":
            self._draw_tool(p, b, r, s)
        if k in ("gf", "fixed", "fill") and (b.get("tools") or b.get("tray")):
            self._draw_tray(p, b, r, s)
        elif k == "imported":
            p.setPen(QPen(QColor(30, 40, 35, 90), 1, Qt.DashLine))
            p.drawLine(r.topLeft(), r.bottomRight())
            p.drawLine(r.topRight(), r.bottomLeft())
        # text
        if r.width() > 34 and r.height() > 22:
            fs = max(7.0, min(9.5, r.width() / 12, r.height() / 5.5))
            f = app_font(fs)
            f.setBold(True)
            ty = r.bottom() - max(5, min(9, r.height() * .1))
            label = b.get("label") if k != "filler" else ""
            fm = QFontMetricsF(f)
            if label:
                p.setFont(f)
                p.setPen(QColor(C["ink"]))
                t = fm.elidedText(label, Qt.ElideRight, r.width() - 6)
                p.drawText(QPointF(r.center().x() - fm.horizontalAdvance(t) / 2, ty), t)
                ty -= fm.height() * .95
            f2 = app_font(max(7.0, fs - 1))
            fm2 = QFontMetricsF(f2)
            p.setFont(f2)
            p.setPen(QColor(C["ink2"]))
            t = self._dim_text(b)
            if fm2.horizontalAdvance(t) < r.width() - 4:
                p.drawText(QPointF(r.center().x() - fm2.horizontalAdvance(t) / 2, ty), t)
        if selected and not ghost and self.doc.level()["mode"] != "stack" and k not in ("imported",):
            p.setPen(QPen(QColor(C["select"]), 1.5))
            p.setBrush(QColor("#ffffff"))
            for hr in self._handles(r).values():
                p.drawRoundedRect(hr, 2, 2)

    def _draw_tool(self, p, b, r, s):
        poly = self.host.tool_outline(b)
        if not poly:
            p.setPen(QPen(QColor(30, 40, 35, 120), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, "Load a scan")
            return
        path = QPainterPath()
        m = b["model"]
        cx, cy = b["x"] + b["w"] / 2 + m.get("ox", 0), b["y"] + b["d"] / 2 + m.get("oy", 0)
        for ring in poly:
            for k2, (x, y) in enumerate(ring):
                q = self.to_screen(cx + x, cy + y)
                path.moveTo(q) if k2 == 0 else path.lineTo(q)
            path.closeSubpath()
        p.setPen(QPen(QColor(30, 40, 35, 150), 1))
        p.setBrush(QColor(60, 80, 60, 70))
        p.drawPath(path)

    def _draw_tray(self, p, b, r, s):
        if not b.get("tools"):
            p.setPen(QPen(QColor(30, 40, 35, 120), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawText(r.adjusted(4, 4, -4, -14), Qt.AlignCenter | Qt.TextWordWrap, "Double-click to add tools")
            return
        try:
            items = self.host.tray_outlines(b)
        except Exception:
            return
        to = lambda x, y: self.to_screen(b["x"] + x, b["y"] + y)
        for pocket, grab in items:
            for rings, brush in ((grab, QColor(79, 111, 160, 45)), (pocket, QColor(60, 80, 60, 80))):
                if not rings:
                    continue
                path = QPainterPath()
                path.setFillRule(Qt.OddEvenFill)
                for ring in rings:
                    for k2, (x, y) in enumerate(ring):
                        q = to(x, y)
                        path.moveTo(q) if k2 == 0 else path.lineTo(q)
                    path.closeSubpath()
                p.setPen(QPen(QColor(30, 40, 35, 150), 1) if rings is pocket else Qt.NoPen)
                p.setBrush(brush)
                p.drawPath(path)

    def _dim_text(self, b):
        if b["kind"] == "gf":
            u, v = M.Doc.gf_units(b)
            return "%d×%d u" % (u, v)
        return M.dims(self.doc.d, b["w"], b["d"]).replace(" ", "")

    def _handles(self, r):
        h = HANDLE
        return {"r": QRectF(r.right() - h, r.center().y() - 2 * h, 2 * h, 4 * h),
                "l": QRectF(r.left() - h, r.center().y() - 2 * h, 2 * h, 4 * h),
                "t": QRectF(r.center().x() - 2 * h, r.top() - h, 4 * h, 2 * h),
                "b": QRectF(r.center().x() - 2 * h, r.bottom() - h, 4 * h, 2 * h)}

    def _draw_ghost(self, p, s):
        g = self.ghost
        if g["type"] == "bin":
            b = g["bin"]
            r = self.rect_screen(b["x"], b["y"], b["w"], b["d"])
            c = self.doc.d["clearance"] * s
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ff8d90" if g["bad"] else C["matInk"]), 1, Qt.DashLine))
            p.drawRoundedRect(r.adjusted(-c, -c, c, c), 5, 5)
            self.draw_bin(p, b, ghost=True)
            if g["bad"]:
                self._bad_fill(p, r)
            else:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(C["select"]), 2))
                p.drawRoundedRect(r, 4, 4)
        else:
            fr = g["rect"]
            r = self.rect_screen(fr["x"], fr["y"], fr["w"], fr["d"])
            if g["state"] == "bad":
                self._bad_fill(p, r)
            else:
                p.setPen(QPen(QColor(C["select"]), 2, Qt.DashLine if g["state"] == "fill" else Qt.SolidLine))
                p.setBrush(QColor(170, 181, 177, 230) if g["state"] == "warn" else QColor(244, 228, 196, 235))
                p.drawRoundedRect(r, 3, 3)
                t = M.dims(self.doc.d, fr["w"], fr["d"])
                f = app_font(9.5)
                f.setBold(True)
                fm = QFontMetricsF(f)
                tw = fm.horizontalAdvance(t) + 16
                if r.width() > tw + 4 and r.height() > 24:
                    pill = QRectF(r.center().x() - tw / 2, r.center().y() - 11, tw, 22)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(27, 34, 38, 220))
                    p.drawRoundedRect(pill, 11, 11)
                    p.setPen(QColor("#ffffff"))
                    p.setFont(f)
                    p.drawText(pill, Qt.AlignCenter, t)
        # callout near the cursor
        if g.get("text") and g.get("at") is not None:
            f = app_font(9)
            fm = QFontMetricsF(f)
            tw, th = fm.horizontalAdvance(g["text"]) + 16, fm.height() + 8
            at = g["at"]
            x, y = at.x() + 16, at.y() + 18
            if x + tw > self.width() - 6:
                x = at.x() - tw - 12
            if y + th > self.height() - 6:
                y = at.y() - th - 12
            box = QRectF(x, y, tw, th)
            p.setPen(QPen(QColor(C["line2"]), 1) if g["tone"] != "bad" else Qt.NoPen)
            p.setBrush(QColor(C["bad"]) if g["tone"] == "bad" else QColor("#fff6e0") if g["tone"] == "warn" else QColor("#ffffff"))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor("#ffffff") if g["tone"] == "bad" else QColor(C["ink"]))
            p.setFont(f)
            p.drawText(box, Qt.AlignCenter, g["text"])

    def _bad_fill(self, p, r):
        p.setPen(QPen(QColor(C["bad"]), 2.5))
        p.setBrush(QColor(224, 72, 77, 115))
        p.drawRoundedRect(r, 4, 4)
        p.save()
        p.setClipRect(r)
        p.setPen(QPen(QColor(255, 255, 255, 140), 1.5))
        x = r.left() - r.height()
        while x < r.right():
            p.drawLine(QPointF(x, r.bottom()), QPointF(x + r.height(), r.top()))
            x += 8.5
        p.restore()

    # ------------------------------------------------------------ external drag (from the library)
    def begin_external(self, spec):
        """spec: {"tool": "fill"|"filler"|None, "w","d","kind","extra"}"""
        self.drag = dict(spec, src="lib", ok=None, bad=[])
        self.update()

    def rotate_external(self):
        if self.drag and self.drag.get("src") == "lib" and not self.drag.get("tool"):
            self.drag["w"], self.drag["d"] = self.drag["d"], self.drag["w"]
            self.status.emit("Turned: %s %s." % (M.dims(self.doc.d, self.drag["w"], self.drag["d"]),
                                                 M.unit_label(self.doc.d)), False)

    def external_move(self, gpos):
        if not self.drag:
            return
        pos = self.mapFromGlobal(gpos)
        pos = QPointF(pos)
        if not self.rect().contains(pos.toPoint()) or not self.isVisible():
            self.ghost, self.drag["ok"] = None, None
            self.update()
            return
        self._lib_move(pos)

    def external_drop(self, gpos):
        d = self.drag
        self.drag, self.ghost = None, None
        self.update()
        if not d:
            return
        pos = self.mapFromGlobal(gpos)
        if not self.rect().contains(pos) or not self.isVisible():
            return
        doc = self.doc
        if not d.get("ok") and d.get("into") is None:
            if d.get("tool"):
                self.status.emit("There's no empty space there." if not d.get("why") else d["why"], True)
            else:
                self.status.emit("Not placed: %s." % ", ".join(d.get("bad") or ["it doesn't fit"]), True)
            return
        if d.get("tool"):
            fr = d["ok"]
            if d["tool"] == "fill" and fr["small"]:
                self.fillerWanted.emit(fr, gpos)
                return
            if d["tool"] == "filler" and min(fr["w"], fr["d"]) < M.MINSPACER:
                self.status.emit("That gap is under %s, too thin even for a filler block." % M.with_unit(doc.d, M.MINSPACER), True)
                return
            self.host.add_bin(fr, "filler" if (d["tool"] == "filler" or fr["small"]) else "fill")
            return
        if d.get("into") is not None:
            self.host.add_tool_to_bin(d["into"], (d.get("extra") or {}).get("_toolshape"))
            return
        r = d["ok"]
        self.host.add_bin(r, d["kind"], d.get("extra") or {})

    def external_cancel(self):
        self.drag, self.ghost = None, None
        self.update()

    def _lib_move(self, pos):
        doc, d = self.doc, self.drag
        x, y = self.to_mm(pos)
        if d.get("tool"):
            if doc.level()["mode"] == "stack":
                d["ok"], d["why"] = None, "Stacked levels only take bins the same size as the ones below."
                self.ghost = {"type": "rect", "rect": {"x": x - 5, "y": y - 5, "w": 10, "d": 10}, "state": "bad",
                              "text": "Stacked levels take same-size bins only", "tone": "bad", "at": pos}
                self.update()
                return
            fr = doc.free_rect_at(x, y)
            if not fr:
                d["ok"], d["why"] = None, None
                self.ghost = {"type": "rect", "rect": {"x": x - 5, "y": y - 5, "w": 10, "d": 10}, "state": "bad",
                              "text": "No empty space here", "tone": "bad", "at": pos}
            else:
                small = min(fr["w"], fr["d"]) < M.MINFILL
                filler = d["tool"] == "filler" or small
                fr = dict(fr, small=small)
                d["ok"] = fr
                what = "filler block" if d["tool"] == "filler" else ("too small for a bin" if small else "fill-in bin")
                self.ghost = {"type": "rect", "rect": fr, "state": "warn" if filler else "fill",
                              "text": "%s %s · %s" % (M.dims(doc.d, fr["w"], fr["d"]), M.unit_label(doc.d), what),
                              "tone": "warn" if (small and d["tool"] == "fill") else "ok", "at": pos}
            self.update()
            return
        d["into"] = None
        shape = (d.get("extra") or {}).get("_toolshape")
        if shape is not None:
            under = next((b for b in reversed(doc.level()["bins"]) if b["kind"] in ("gf", "fixed")
                          and b["x"] <= x <= b["x"] + b["w"] and b["y"] <= y <= b["y"] + b["d"]), None)
            if under is not None:
                d["into"], d["ok"] = under["id"], None
                self.ghost = {"type": "rect", "rect": {k: under[k] for k in ("x", "y", "w", "d")}, "state": "fill",
                              "text": "Add %s to this bin" % (shape.get("name") or "the tool"), "tone": "ok", "at": pos}
                self.update()
                return
        r = {"x": x - d["w"] / 2, "y": y - d["d"] / 2, "w": d["w"], "d": d["d"], "kind": d["kind"],
             "h": (d.get("extra") or {}).get("h")}
        r["x"], r["y"] = doc.snap_pos(r, None, 7 / self.scale(), self.host.snap_step())
        bad = doc.problems(r)
        d["ok"], d["bad"] = (None if bad else r), bad
        gb = M.new_bin(None, r["x"], r["y"], r["w"], r["d"], kind=d["kind"])
        gb.update({k: v for k, v in (d.get("extra") or {}).items() if k in gb})
        if d["kind"] == "gf":
            gb["handle"] = "none"
        self.ghost = {"type": "bin", "bin": gb, "bad": bool(bad), "at": pos, "tone": "bad" if bad else "ok",
                      "text": ("Won't fit: " + ", ".join(bad[:2]) + ("…" if len(bad) > 2 else "")) if bad else
                      "%s at %s, %s %s" % (M.dims(doc.d, r["w"], r["d"]), M.to_units(doc.d, r["x"]),
                                           M.to_units(doc.d, r["y"]), M.unit_label(doc.d))}
        self.update()

    # ------------------------------------------------------------ mouse
    def _bin_at(self, pos):
        for b in reversed(self.doc.level()["bins"]):
            if self.rect_screen(b["x"], b["y"], b["w"], b["d"]).contains(pos):
                return b
        return None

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
        sel = doc.find(self.host.sel) if self.host.sel is not None else None
        if sel is not None and doc.level()["mode"] != "stack" and sel["kind"] != "imported":
            r = self.rect_screen(sel["x"], sel["y"], sel["w"], sel["d"])
            for name, hr in self._handles(r).items():
                if hr.adjusted(-2, -2, 2, 2).contains(pos):
                    self.drag = {"src": "resize", "h": name, "bin": sel, "orig": dict(sel), "kind": sel["kind"]}
                    return
        b = self._bin_at(pos)
        if b is None:
            self.host.select(None)
            return
        self.host.select(b["id"])
        x, y = self.to_mm(pos)
        self.drag = {"src": "move", "bin": b, "off": (x - b["x"], y - b["y"]), "orig": (b["x"], b["y"]),
                     "moved": False, "kind": b["kind"], "press": pos}

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        b = self._bin_at(e.position())
        if b is not None and b["kind"] not in ("tool", "imported", "filler"):
            self.drag = None
            self.host.open_bin_editor(b["id"])

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = self.to_mm(pos)
        self.cursorMoved.emit((x, y))
        if self._panning:
            start, pan0 = self._panning
            self.pan = pan0 + (pos - start)
            self.update()
            return
        d = self.drag
        if not d:
            sel = self.doc.find(self.host.sel) if self.host.sel is not None else None
            cur = Qt.ArrowCursor
            if sel is not None and self.doc.level()["mode"] != "stack":
                r = self.rect_screen(sel["x"], sel["y"], sel["w"], sel["d"])
                for name, hr in self._handles(r).items():
                    if hr.adjusted(-2, -2, 2, 2).contains(pos):
                        cur = Qt.SizeHorCursor if name in "lr" else Qt.SizeVerCursor
            if cur == Qt.ArrowCursor and self._bin_at(pos) is not None:
                cur = Qt.SizeAllCursor
            self.setCursor(cur)
            return
        doc = self.doc
        if d["src"] == "move":
            if not d["moved"] and (pos - d["press"]).manhattanLength() < 4:
                return
            d["moved"] = True
            b = d["bin"]
            r = {"x": x - d["off"][0], "y": y - d["off"][1], "w": b["w"], "d": b["d"], "kind": b["kind"], "h": b.get("h")}
            r["x"], r["y"] = doc.snap_pos(r, b["id"], 7 / self.scale(), self.host.snap_step())
            bad = doc.problems(r, b["id"])
            d["ok"] = None if bad else r
            gb = dict(b, x=r["x"], y=r["y"])
            self.ghost = {"type": "bin", "bin": gb, "bad": bool(bad), "at": pos, "tone": "bad" if bad else "ok",
                          "text": ("Won't fit: " + ", ".join(bad[:2])) if bad else
                          "%s, %s %s" % (M.to_units(doc.d, r["x"]), M.to_units(doc.d, r["y"]), M.unit_label(doc.d))}
            self.update()
        elif d["src"] == "resize":
            b, o = d["bin"], d["orig"]
            r = dict(o)
            step = self.host.snap_step() or 1.0
            if b["kind"] == "gf":
                u = lambda v: max(1, round((v + M.GFGAP) / M.GF)) * M.GF - M.GFGAP
                sn = u
            else:
                sn = lambda v: max(15.0, round(v / step) * step)
            if d["h"] == "r":
                r["w"] = sn(x - o["x"])
            elif d["h"] == "t":
                r["d"] = sn(y - o["y"])
            elif d["h"] == "l":
                r["w"] = sn(o["x"] + o["w"] - x)
                r["x"] = o["x"] + o["w"] - r["w"]
            elif d["h"] == "b":
                r["d"] = sn(o["y"] + o["d"] - y)
                r["y"] = o["y"] + o["d"] - r["d"]
            bad = doc.problems(r, b["id"])
            d["ok"] = None if bad else r
            self.ghost = {"type": "bin", "bin": dict(b, **{k: r[k] for k in ("x", "y", "w", "d")}), "bad": bool(bad),
                          "at": pos, "tone": "bad" if bad else "ok",
                          "text": ("Won't fit: " + ", ".join(bad[:2])) if bad else
                          "%s %s" % (M.dims(doc.d, r["w"], r["d"]), M.unit_label(doc.d))}
            self.update()

    def mouseReleaseEvent(self, e):
        if self._panning:
            self._panning = None
            self.setCursor(Qt.ArrowCursor)
            return
        d, self.drag, self.ghost = self.drag, None, None
        self.update()
        if not d:
            return
        if d["src"] == "move" and d["moved"]:
            if not d.get("ok"):
                self.status.emit("Not moved: that spot overlaps another bin or the edge.", True)
                return
            bid, r = d["bin"]["id"], d["ok"]
            self.host.mutate(lambda: self.doc.find(bid).update(x=r["x"], y=r["y"]))
        elif d["src"] == "resize":
            if not d.get("ok"):
                self.status.emit("Not resized: it would overlap.", True)
                return
            bid, r = d["bin"]["id"], d["ok"]
            self.host.mutate(lambda: self.doc.find(bid).update({k: r[k] for k in ("x", "y", "w", "d")}))

    def leaveEvent(self, e):
        self.cursorMoved.emit(None)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier or True:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.set_zoom(self.zoom * f, e.position())

    def set_zoom(self, z, about=None):
        z = max(0.4, min(6.0, z))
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
        if e.key() == Qt.Key_Escape:
            if self.drag:
                self.drag, self.ghost = None, None
                self.update()
                self.status.emit("Cancelled.", False)
            else:
                self.host.select(None)
            return
        b = doc.find(self.host.sel) if self.host.sel is not None else None
        if b is None:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            inch = doc.d["units"] == "in"
            st = M.GF if b["kind"] == "gf" else ((M.IN / 2 if e.modifiers() & Qt.ShiftModifier else M.IN / 16) if inch
                                                  else (10.0 if e.modifiers() & Qt.ShiftModifier else 1.0))
            r = dict(b)
            r["x"] += {Qt.Key_Left: -st, Qt.Key_Right: st}.get(k, 0)
            r["y"] += {Qt.Key_Down: -st, Qt.Key_Up: st}.get(k, 0)
            bad = doc.problems(r, b["id"])
            if bad:
                self.status.emit("Can't nudge: %s." % ", ".join(bad), True)
                return
            self.host.mutate(lambda: b.update(x=r["x"], y=r["y"]))
            return
        super().keyPressEvent(e)
