"""The bin editor: a window for one bin's inside. Walls (printed with the bin) and
removable dividers can be placed anywhere, dragged, or typed to the tenth of a
millimetre, each with its own height, thickness and notch.

Works on a copy of the bin; nothing changes in the layout until Apply."""

import copy
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import geometry as G
from .. import model as M
from .. import subdiv as SD
from ..bingen import plans
from .theme import C, KIND_COLORS, app_font, icon
from .widgets import LenEdit, Section, Seg

EPS = 1e-6
WALL_INK = QColor("#46535a")
LOW_WALL = QColor("#8a979e")
SNAP_PX = 7.0


def _mm(doc, v):
    return M.with_unit(doc.d, v)


class EditorState:
    """The bin being edited, its undo history and what the solid builder makes of it."""

    def __init__(self, doc, b):
        self.doc = doc
        self.b = copy.deepcopy(b)
        if self.b["kind"] in ("removable",):
            if self.b.get("dividers") is None:
                self.b["dividers"] = SD.even_dividers(doc, self.b)
        elif self.b.get("walls") is None:
            self.b["walls"] = SD.grid_walls(doc, self.b)
        self.undo, self.redo = [], []
        self.meta = {}
        self.replan()

    @property
    def removable(self):
        return self.b["kind"] == "removable"

    def items(self):
        return self.b["dividers"] if self.removable else self.b["walls"]

    def find(self, iid):
        return next((x for x in self.items() if x["id"] == iid), None)

    def snapshot(self):
        self.undo.append(copy.deepcopy(self.b))
        if len(self.undo) > 200:
            self.undo.pop(0)
        self.redo = []

    def replan(self):
        try:
            H = self.doc.bin_height(self.b, self.doc.cur) if self.b.get("h") is None else float(self.b["h"])
            _, spec = G.bin_spec(self.doc, self.b, H)
            self.meta = plans.bin_plan(spec)[1]
            self.H = H
        except Exception as e:     # keep the editor usable whatever the builder thinks
            self.meta = {"notes": [str(e)]}
            self.H = self.doc.bin_height(self.b, self.doc.cur)

    def floor_top(self):
        return self.meta.get("floor_top", self.doc.floor(self.b))

    def content_top(self):
        return self.meta.get("content_top", self.H - 4)

    def problems(self):
        out = SD.problems(self.doc, self.b)
        if self.removable and "slots" in self.meta:
            # the solid builder leaves out any slot that would cut into the handle; say so
            hname = dict(M.HANDLES).get(self.meta.get("handle", "none"), "handle").lower()
            seen = {i for _, i in out}
            for d in self.items():
                if d["id"] not in seen and not any(abs(d["pos"] - q) < 0.05 for q in self.meta["slots"]):
                    out.append(("Divider %d sits on the %s. Move it, or pick another handle." % (d["id"], hname), d["id"]))
        return out


class Canvas(QWidget):
    """Top view of the bin, to scale, with walls you can drag."""
    changed = Signal()            # geometry changed (drag finished, added, deleted)
    moving = Signal()             # live during a drag
    selection = Signal()

    def __init__(self, st):
        super().__init__()
        self.st = st
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(520, 420)
        self.sel = None           # ("item", id) | ("cell", index) | None
        self.mode = "select"      # select | add_v | add_h | add_div
        self.drag = None
        self.hover = None
        self.ghost = None
        self.guide = None
        self.step = 0.5 if st.doc.d["units"] == "mm" else M.IN / 32

    # ---------------------------------------------------------------- geometry
    def _geo(self):
        b = self.st.b
        m = 74
        s = min((self.width() - 2 * m) / b["w"], (self.height() - 2 * m) / b["d"])
        s = max(s, 0.2)
        ox = (self.width() - b["w"] * s) / 2
        oy = (self.height() - b["d"] * s) / 2
        return s, ox, oy

    def S(self, x, y):
        s, ox, oy = self._geo()
        return QPointF(ox + x * s, oy + (self.st.b["d"] - y) * s)

    def R(self, x0, y0, x1, y1):
        a, c = self.S(x0, y1), self.S(x1, y0)
        return QRectF(a, c).normalized()

    def mm(self, pt):
        s, ox, oy = self._geo()
        return (pt.x() - ox) / s, self.st.b["d"] - (pt.y() - oy) / s

    # ---------------------------------------------------------------- helpers
    def inner(self):
        return SD.inner(self.st.doc, self.st.b)

    def item_rect(self, it):
        st = self.st
        if st.removable:
            ix0, iy0, ix1, iy1 = self.inner()
            t = float(it.get("t") or st.b.get("remT") or 1.6)
            if st.b.get("divAxis", "x") == "x":
                return (ix0, it["pos"] - t / 2, ix1, it["pos"] + t / 2)
            return (it["pos"] - t / 2, iy0, it["pos"] + t / 2, iy1)
        return SD.wall_rect(st.doc, st.b, it, grow_ends=False)

    def orient(self, it):
        if self.st.removable:
            return "h" if self.st.b.get("divAxis", "x") == "x" else "v"
        return it["o"]

    def thick(self, it):
        if self.st.removable:
            return float(it.get("t") or self.st.b.get("remT") or 1.6)
        return SD.thickness(self.st.doc, self.st.b, it)

    def run_of(self, it):
        """(start, end) along the item's run."""
        if self.st.removable:
            ix0, iy0, ix1, iy1 = self.inner()
            return (ix0, ix1) if self.orient(it) == "h" else (iy0, iy1)
        return SD.ends(self.st.doc, self.st.b, it)

    def neighbours(self, it, pos=None, along=None):
        """Faces of the nearest parallel walls (or the bin's inside wall) either side, at the item's middle."""
        o = self.orient(it)
        pos = it["pos"] if pos is None else pos
        a, e = self.run_of(it)
        mid = (a + e) / 2 if along is None else along
        ix0, iy0, ix1, iy1 = self.inner()
        lo, hi = (ix0, ix1) if o == "v" else (iy0, iy1)
        for other in self.st.items():
            if other is it or self.orient(other) != o:
                continue
            oa, oe = self.run_of(other)
            if not (oa - EPS <= mid <= oe + EPS):
                continue
            t = self.thick(other)
            if other["pos"] < pos:
                lo = max(lo, other["pos"] + t / 2)
            elif other["pos"] > pos:
                hi = min(hi, other["pos"] - t / 2)
        return lo, hi

    def span_at(self, o, pos, along):
        """For a new wall at `pos` through the point `along`: the run between the walls it would meet."""
        ix0, iy0, ix1, iy1 = self.inner()
        lo, hi = (iy0, iy1) if o == "v" else (ix0, ix1)
        a, e = None, None
        for w in self.st.b["walls"]:
            if w["o"] == o:
                continue
            wa, we = SD.ends(self.st.doc, self.st.b, w)
            if not (wa - EPS <= pos <= we + EPS):
                continue
            if w["pos"] < along and (a is None or w["pos"] > a):
                a = w["pos"]
            if w["pos"] > along and (e is None or w["pos"] < e):
                e = w["pos"]
        return a, e

    def allowed_range(self):
        """Removable: where slots can go (from the solid builder)."""
        r = self.st.meta.get("slot_range")
        if r:
            return r
        ix0, iy0, ix1, iy1 = self.inner()
        return (iy0, iy1) if self.st.b.get("divAxis", "x") == "x" else (ix0, ix1)

    def snap_pos(self, it, raw, o, along, free=False):
        """Snap a wall position: to other walls in line, to even splits of the space, then to the step."""
        s, _, _ = self._geo()
        tol = SNAP_PX / s
        self.guide = None
        if free:
            return raw
        t = self.thick(it) if it is not None else (float(self.st.b.get("remT") or 1.6) if self.st.removable
                                                    else self.st.doc.div_t(self.st.b))
        cands = []
        for other in self.st.items():
            if other is it or self.orient(other) != o:
                continue
            cands.append((other["pos"], "align"))
        probe = dict(it) if it is not None else {"pos": raw, "o": o, "a": None, "b": None, "id": -1}
        lo, hi = self.neighbours(probe, pos=raw, along=along) if it is not None else self._space_for(o, raw, along)
        for n in (2, 3, 4):
            for k in range(1, n):
                cands.append((lo + (hi - lo) * k / n, "%d/%d" % (k, n)))
        b = self.st.b
        if not self.st.removable or True:
            cands.append(((b["w"] if o == "v" else b["d"]) / 2, "centre"))
        best = min(cands, key=lambda c: abs(c[0] - raw)) if cands else None
        if best is not None and abs(best[0] - raw) < tol:
            self.guide = (o, best[0], best[1])
            return best[0]
        return round(raw / self.step) * self.step

    def _space_for(self, o, pos, along):
        fake = {"pos": pos, "o": o, "a": None, "b": None, "id": -1, "t": None}
        if not self.st.removable:
            a, e = self.span_at(o, pos, along)
            fake["a"], fake["b"] = a, e
        lo, hi = self.neighbours(fake, pos=pos, along=along)
        return lo, hi

    # ---------------------------------------------------------------- painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["stage"]))
        st, b, doc = self.st, self.st.b, self.st.doc
        s, ox, oy = self._geo()
        outer = self.R(0, 0, b["w"], b["d"])
        rad = min(doc.radius(b) * s, outer.width() / 2, outer.height() / 2)
        # drop shadow + body
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(11, 32, 27, 50))
        p.drawRoundedRect(outer.translated(0, 3), rad, rad)
        p.setBrush(QColor(KIND_COLORS.get(b["kind"], "#f1ebde")).darker(108))
        p.setPen(QPen(QColor(30, 40, 35, 140), 1))
        p.drawRoundedRect(outer, rad, rad)
        ix0, iy0, ix1, iy1 = self.inner()
        inn = self.R(ix0, iy0, ix1, iy1)
        p.setBrush(QColor("#fcfaf5"))
        p.setPen(QPen(QColor(30, 40, 35, 70), 1))
        p.drawRoundedRect(inn, max(0, rad - doc.wall(b) * s), max(0, rad - doc.wall(b) * s))

        # removable: where dividers can't go, and the spare slots
        if st.removable:
            lo, hi = self.allowed_range()
            o = "h" if b.get("divAxis", "x") == "x" else "v"
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(224, 72, 77, 26))
            if o == "h":
                for a, e in ((iy0, lo - 2.0), (hi + 2.0, iy1)):
                    if e > a:
                        p.drawRect(self.R(ix0, a, ix1, e))
            else:
                for a, e in ((ix0, lo - 2.0), (hi + 2.0, ix1)):
                    if e > a:
                        p.drawRect(self.R(a, iy0, e, iy1))
            p.setPen(QPen(QColor("#7d93a6"), 1.4))
            mine = [d["pos"] for d in st.items()]
            for sp in st.meta.get("slots", []):
                if any(abs(sp - q) < 0.05 for q in mine):
                    continue
                if o == "h":
                    a, c = self.S(ix0, sp), self.S(ix1, sp)
                    p.drawLine(a, a + QPointF(7, 0))
                    p.drawLine(c, c - QPointF(7, 0))
                else:
                    a, c = self.S(sp, iy0), self.S(sp, iy1)
                    p.drawLine(a, a - QPointF(0, 7))
                    p.drawLine(c, c + QPointF(0, 7))

        # compartments
        cells = self._cells()
        f_dim = app_font(8.5)
        f_lab = app_font(9)
        f_lab.setBold(True)
        seli = self.sel and self.sel[0] == "item" and st.find(self.sel[1])
        busy = [bx.adjusted(-4, -4, 4, 4) for bx in self._dims_for(None, seli, draw=False)] if seli else []
        for k, (rect, label) in enumerate(cells):
            r = self.R(*rect)
            if self.sel == ("cell", k):
                p.setPen(QPen(QColor(C["accent"]), 2))
                p.setBrush(QColor(29, 106, 85, 26))
                p.drawRect(r.adjusted(2, 2, -2, -2))
            elif self.hover == ("cell", k) and self.mode == "select":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(29, 106, 85, 14))
                p.drawRect(r)
            if r.width() > 34 and r.height() > 20:
                p.setPen(QColor(C["ink2"]))
                p.setFont(f_dim)
                t = "%s × %s" % (M.to_units(doc.d, rect[2] - rect[0]), M.to_units(doc.d, rect[3] - rect[1]))
                fm = QFontMetricsF(f_dim)
                tw_ = fm.horizontalAdvance(t)
                dy = -9 if label else 0
                tr = QRectF(r.center().x() - tw_ / 2, r.center().y() - fm.height() / 2 + dy, tw_, fm.height())
                # the gap arrows already give the sizes next to a selected wall
                if fm.horizontalAdvance(t) < r.width() - 6 and not any(bx.intersects(tr) for bx in busy):
                    p.drawText(tr.adjusted(-2, 0, 2, 0), Qt.AlignCenter, t)
                if label:
                    p.setFont(f_lab)
                    p.setPen(QColor(C["ink"]))
                    fm2 = QFontMetricsF(f_lab)
                    lr = QRectF(r.left() + 4, r.center().y() + 1, r.width() - 8, fm2.height() + 2)
                    p.drawText(lr, Qt.AlignHCenter | Qt.AlignTop,
                               fm2.elidedText(label, Qt.ElideRight, r.width() - 8))

        # centre post
        if b.get("handle") == "post" and min(b["w"], b["d"]) >= 40 and st.meta.get("post", True):
            c = self.S(b["w"] / 2, b["d"] / 2)
            p.setPen(QPen(QColor(30, 40, 35, 140), 1))
            p.setBrush(QColor(30, 40, 35, 30))
            p.drawEllipse(c, SD.POST_R * s, SD.POST_R * s)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 4.5 * s, 4.5 * s)
        elif st.meta.get("handle", "none") not in ("none", "post") and "handle_mid" in st.meta:
            # bridge bar / finger-hole wall / pinch rail across the middle
            hm, hh = st.meta["handle_mid"], st.meta.get("handle_half", 3.0)
            ax = b.get("handleAxis", b.get("handle_axis", "x"))
            r = self.R(ix0, hm - hh, ix1, hm + hh) if ax == "x" else self.R(hm - hh, iy0, hm + hh, iy1)
            p.setPen(QPen(QColor(30, 40, 35, 110), 1, Qt.DashLine))
            p.setBrush(QColor(30, 40, 35, 26))
            p.drawRect(r)

        # walls / dividers
        ct, ft = st.content_top(), st.floor_top()
        full_h = ct - ft
        bad_ids = {pid for _, pid in st.problems() if pid is not None}
        for it in st.items():
            r = self.R(*self.item_rect(it))
            if r.width() < 2:
                r.adjust(-(2 - r.width()) / 2, 0, (2 - r.width()) / 2, 0)
            if r.height() < 2:
                r.adjust(0, -(2 - r.height()) / 2, 0, (2 - r.height()) / 2)
            selected = self.sel == ("item", it["id"])
            low = bool(it.get("h")) and float(it["h"]) < full_h - 0.05
            col = QColor(C["select"]) if selected else (QColor(C["bad"]) if it["id"] in bad_ids else
                                                        (LOW_WALL if low else WALL_INK))
            if st.removable:
                p.setPen(QPen(col.darker(115), 1, Qt.DashLine))
                p.setBrush(col.lighter(118) if not selected else col)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(col)
            p.drawRect(r)
            # a notch shows as a gap in the line
            cut = it.get("cut")
            o = self.orient(it)
            if (not st.removable) and cut:
                ca, ce = cut["at"] - cut["w"] / 2, cut["at"] + cut["w"] / 2
                nr = self.R(it["pos"] - self.thick(it), ca, it["pos"] + self.thick(it), ce) if o == "v" else \
                    self.R(ca, it["pos"] - self.thick(it), ce, it["pos"] + self.thick(it))
                p.setBrush(QColor("#fcfaf5"))
                p.setPen(QPen(col, 1, Qt.DotLine))
                p.drawRect(nr)
            elif st.removable and it.get("cut") == "notch":
                a, e = self.run_of(it)
                m = (a + e) / 2
                cw = float(it.get("cut_w") or 24)
                nr = self.R(it["pos"] - 2, m - cw / 2, it["pos"] + 2, m + cw / 2) if o == "v" else \
                    self.R(m - cw / 2, it["pos"] - 2, m + cw / 2, it["pos"] + 2)
                p.setBrush(QColor("#fcfaf5"))
                p.setPen(QPen(col, 1, Qt.DotLine))
                p.drawRect(nr)
            if selected and not st.removable:
                p.setPen(QPen(QColor(C["select"]).darker(130), 1))
                p.setBrush(QColor("#ffffff"))
                for hp in self._end_handles(it).values():
                    p.drawRoundedRect(hp, 2, 2)

        # selected item: dimensions to its neighbours
        if self.sel and self.sel[0] == "item":
            it = st.find(self.sel[1])
            if it is not None:
                self._dims_for(p, it)
        # ghost of a wall being added
        if self.ghost:
            o, pos, a, e, okay = self.ghost
            t = float(self.st.b.get("remT") or 1.6) if st.removable else doc.div_t(b)
            ga = a if a is not None else (iy0 if o == "v" else ix0)
            ge = e if e is not None else (iy1 if o == "v" else ix1)
            r = self.R(pos - t / 2, ga, pos + t / 2, ge) if o == "v" else self.R(ga, pos - t / 2, ge, pos + t / 2)
            p.setPen(QPen(QColor(C["select"] if okay else C["bad"]), 1.5, Qt.DashLine))
            p.setBrush(QColor(244, 165, 22, 120) if okay else QColor(224, 72, 77, 110))
            p.drawRect(r.adjusted(-1, -1, 1, 1))
            fake = {"id": -1, "o": o, "pos": pos, "a": a, "b": e, "t": None}
            lo, hi = self._space_for(o, pos, (ga + ge) / 2)
            self._dim_pair(p, o, pos, t, lo, hi, (ga + ge) / 2)
        # alignment guide
        if self.guide and (self.drag or self.ghost):
            o, v, why = self.guide
            p.setPen(QPen(QColor(C["accent"]), 1, Qt.DashLine))
            if o == "v":
                p.drawLine(self.S(v, -6), self.S(v, b["d"] + 6))
            else:
                p.drawLine(self.S(-6, v), self.S(b["w"] + 6, v))
            if why not in ("align",):
                q = self.S(v, b["d"] + 6) if o == "v" else self.S(b["w"] + 6, v)
                p.setFont(app_font(8))
                p.drawText(q + QPointF(4, -4), why)
        # overall size
        self._overall(p)
        if self.mode != "select":
            p.setPen(QColor(C["ink2"]))
            p.setFont(app_font(9))
            txt = {"add_v": "Click where the new front-to-back wall goes. Esc to stop.",
                   "add_h": "Click where the new left-to-right wall goes. Esc to stop.",
                   "add_div": "Click where the new divider goes. Esc to stop."}[self.mode]
            p.drawText(QRectF(0, 8, self.width(), 20), Qt.AlignHCenter, txt)

    def _cells(self):
        st = self.st
        labels = st.b.get("labels") or []
        if st.removable:
            cells = SD.removable_cells(st.doc, st.b)
            divs = sorted(st.items(), key=lambda d: d["pos"])
            labs = [st.b.get("label", "")] + [d.get("label", "") for d in divs]
            return [(c, labs[k] if k < len(labs) else "") for k, c in enumerate(cells)]
        regs = SD.regions(st.doc, st.b)
        return [(r["main"], labels[k] if k < len(labels) else "") for k, r in enumerate(regs)]

    def _end_handles(self, it):
        a, e = self.run_of(it)
        h = 5.0
        if it["o"] == "v":
            pa, pe = self.S(it["pos"], a), self.S(it["pos"], e)
        else:
            pa, pe = self.S(a, it["pos"]), self.S(e, it["pos"])
        return {"a": QRectF(pa.x() - h, pa.y() - h, 2 * h, 2 * h), "b": QRectF(pe.x() - h, pe.y() - h, 2 * h, 2 * h)}

    def _dims_for(self, p, it, draw=True):
        o = self.orient(it)
        a, e = self.run_of(it)
        lo, hi = self.neighbours(it)
        # keep the gap arrows near the start of the wall so they don't sit on the compartment labels
        along = a + max(3.0, min(8.0, 0.08 * (e - a)))
        return self._dim_pair(p, o, it["pos"], self.thick(it), lo, hi, along, draw)

    def _dim_pair(self, p, o, pos, t, lo, hi, along, draw=True):
        doc = self.st.doc
        boxes = []
        pairs = [(lo, pos - t / 2), (pos + t / 2, hi)]
        f = app_font(8.5)
        f.setBold(True)
        fm = QFontMetricsF(f)
        for x0, x1 in pairs:
            if x1 - x0 < 0.05:
                continue
            if o == "v":
                A, B = self.S(x0, along), self.S(x1, along)
            else:
                A, B = self.S(along, x0), self.S(along, x1)
            txt = M.to_units(doc.d, x1 - x0)
            tw, th = fm.horizontalAdvance(txt) + 10, fm.height() + 4
            m = (A + B) / 2
            box = QRectF(m.x() - tw / 2, m.y() - th / 2, tw, th)
            if o == "h":
                box.translate(tw / 2 + 6, 0)
            boxes.append(box)
            if not draw:
                continue
            p.setPen(QPen(QColor(C["accent"]), 1.2))
            p.drawLine(A, B)
            for P, Q in ((A, B), (B, A)):
                d = Q - P
                ln = math.hypot(d.x(), d.y()) or 1
                u = QPointF(d.x() / ln, d.y() / ln)
                n = QPointF(-u.y(), u.x())
                path = QPainterPath(P)
                path.lineTo(P + u * 6 + n * 3)
                path.lineTo(P + u * 6 - n * 3)
                path.closeSubpath()
                p.setBrush(QColor(C["accent"]))
                p.drawPath(path)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accent"]))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QColor("#ffffff"))
            p.setFont(f)
            p.drawText(box, Qt.AlignCenter, txt)
        return boxes

    def _overall(self, p):
        b, doc = self.st.b, self.st.doc
        f = app_font(8.5)
        p.setFont(f)
        p.setPen(QPen(QColor(C["ink3"]), 1))
        A, B = self.S(0, b["d"]), self.S(b["w"], b["d"])
        y = A.y() - 18
        p.drawLine(QPointF(A.x(), y), QPointF(B.x(), y))
        p.drawLine(QPointF(A.x(), y - 4), QPointF(A.x(), y + 4))
        p.drawLine(QPointF(B.x(), y - 4), QPointF(B.x(), y + 4))
        p.drawText(QRectF(A.x(), y - 18, B.x() - A.x(), 14), Qt.AlignCenter, "%s outside" % _mm(doc, b["w"]))
        A, B = self.S(0, 0), self.S(0, b["d"])
        x = A.x() - 18
        p.drawLine(QPointF(x, A.y()), QPointF(x, B.y()))
        p.drawLine(QPointF(x - 4, A.y()), QPointF(x + 4, A.y()))
        p.drawLine(QPointF(x - 4, B.y()), QPointF(x + 4, B.y()))
        p.save()
        p.translate(x - 6, (A.y() + B.y()) / 2)
        p.rotate(-90)
        p.drawText(QRectF(-80, -14, 160, 14), Qt.AlignCenter, _mm(doc, b["d"]))
        p.restore()
        p.drawText(QRectF(self.S(0, 0).x(), self.S(0, 0).y() + 8, b["w"] * self._geo()[0], 14), Qt.AlignCenter,
                   "FRONT")

    # ---------------------------------------------------------------- hit testing
    def item_at(self, pos):
        best = None
        for it in self.st.items():
            r = self.R(*self.item_rect(it)).adjusted(-5, -5, 5, 5)
            if r.contains(pos):
                best = it
        return best

    def cell_at(self, pos):
        x, y = self.mm(pos)
        for k, (rect, _) in enumerate(self._cells()):
            if rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]:
                return k
        if not self.st.removable:
            for k, r in enumerate(SD.regions(self.st.doc, self.st.b)):
                for pc in r["pieces"]:
                    if pc[0] <= x <= pc[2] and pc[1] <= y <= pc[3]:
                        return k
        return None

    # ---------------------------------------------------------------- mouse
    def set_mode(self, m):
        self.mode = m
        self.ghost = None
        self.setCursor(Qt.CrossCursor if m != "select" else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self, e):
        self.setFocus()
        pos = e.position()
        if e.button() != Qt.LeftButton:
            return
        st = self.st
        if self.mode != "select":
            x, y = self.mm(pos)
            self._update_ghost(x, y, bool(e.modifiers() & Qt.AltModifier))
            if self.ghost and self.ghost[4]:
                o, p_, a, b_, _ = self.ghost
                st.snapshot()
                if st.removable:
                    d = SD.new_divider(SD.next_id(st.items()), p_)
                    st.b["dividers"].append(d)
                    nid = d["id"]
                else:
                    w = SD.new_wall(SD.next_id(st.items()), o, p_, a, b_)
                    st.b["walls"].append(w)
                    nid = w["id"]
                self.sel = ("item", nid)
                if not (e.modifiers() & Qt.ShiftModifier):
                    self.set_mode("select")
                self.changed.emit()
                self.selection.emit()
            return
        it = self.sel and self.sel[0] == "item" and st.find(self.sel[1])
        if it and not st.removable:
            for key, hr in self._end_handles(it).items():
                if hr.adjusted(-3, -3, 3, 3).contains(pos):
                    st.snapshot()
                    self.drag = {"kind": "end", "id": it["id"], "end": key, "moved": False}
                    return
        hit = self.item_at(pos)
        if hit is not None:
            self.sel = ("item", hit["id"])
            st.snapshot()
            x, y = self.mm(pos)
            along = y if self.orient(hit) == "v" else x
            self.drag = {"kind": "move", "id": hit["id"], "moved": False, "start": pos, "along": along,
                         "off": (x if self.orient(hit) == "v" else y) - hit["pos"]}
            self.selection.emit()
            self.update()
            return
        k = self.cell_at(pos)
        self.sel = ("cell", k) if k is not None else None
        self.selection.emit()
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        st = self.st
        x, y = self.mm(pos)
        free = bool(e.modifiers() & Qt.AltModifier)
        if self.drag:
            it = st.find(self.drag["id"])
            if it is None:
                return
            if self.drag["kind"] == "move":
                if not self.drag["moved"] and (pos - self.drag["start"]).manhattanLength() < 3:
                    return
                self.drag["moved"] = True
                o = self.orient(it)
                raw = (x if o == "v" else y) - self.drag["off"]
                ix0, iy0, ix1, iy1 = self.inner()
                lo, hi = (ix0, ix1) if o == "v" else (iy0, iy1)
                t = self.thick(it)
                v = self.snap_pos(it, raw, o, self.drag["along"], free)
                if st.removable:
                    a, c = self.allowed_range()
                    v = max(a, min(c, v))
                v = max(lo + t / 2, min(hi - t / 2, v))
                old = it["pos"]
                it["pos"] = v
                if (not st.removable) and it.get("cut"):
                    pass
                if old != v:
                    self.moving.emit()
            else:
                o = it["o"]
                raw = y if o == "v" else x
                v = self._snap_end(it, raw, free)
                it["a" if self.drag["end"] == "a" else "b"] = v
                self.drag["moved"] = True
                self.moving.emit()
            self.update()
            return
        if self.mode != "select":
            self._update_ghost(x, y, free)
            self.update()
            return
        it = self.item_at(pos)
        h = ("item", it["id"]) if it is not None else (("cell", self.cell_at(pos)) if self.cell_at(pos) is not None else None)
        if it is not None:
            self.setCursor(Qt.SplitHCursor if self.orient(it) == "v" else Qt.SplitVCursor)
        else:
            sel_it = self.sel and self.sel[0] == "item" and st.find(self.sel[1])
            on_end = sel_it and not st.removable and any(r.adjusted(-3, -3, 3, 3).contains(pos)
                                                         for r in self._end_handles(sel_it).values())
            self.setCursor(Qt.SizeAllCursor if on_end else Qt.ArrowCursor)
        if h != self.hover:
            self.hover = h
            self.update()

    def _snap_end(self, it, raw, free):
        """Wall ends stick to the bin's inside wall (None) or to a crossing wall's centre line."""
        s, _, _ = self._geo()
        ix0, iy0, ix1, iy1 = self.inner()
        lo, hi = (iy0, iy1) if it["o"] == "v" else (ix0, ix1)
        cands = [(lo, None), (hi, None)]
        for w in self.st.b["walls"]:
            if w is it or w["o"] == it["o"]:
                continue
            wa, we = SD.ends(self.st.doc, self.st.b, w)
            if wa - EPS <= it["pos"] <= we + EPS:
                cands.append((w["pos"], w["pos"]))
        best = min(cands, key=lambda c: abs(c[0] - raw))
        if abs(best[0] - raw) < 12 / s or not free:
            if abs(best[0] - raw) < 12 / s:
                return best[1]
        v = max(lo, min(hi, round(raw / self.step) * self.step))
        return None if (abs(v - lo) < EPS or abs(v - hi) < EPS) else v

    def _update_ghost(self, x, y, free):
        st = self.st
        ix0, iy0, ix1, iy1 = self.inner()
        if not (ix0 <= x <= ix1 and iy0 <= y <= iy1):
            self.ghost = None
            return
        if self.mode == "add_div":
            o = "h" if st.b.get("divAxis", "x") == "x" else "v"
        else:
            o = "v" if self.mode == "add_v" else "h"
        raw, along = (x, y) if o == "v" else (y, x)
        v = self.snap_pos(None, raw, o, along, free)
        okay = True
        a = e = None
        if st.removable:
            lo, hi = self.allowed_range()
            okay = lo - EPS <= v <= hi + EPS
        else:
            a, e = self.span_at(o, v, along)
        lo, hi = self._space_for(o, v, along)
        t = float(st.b.get("remT") or 1.6) if st.removable else st.doc.div_t(st.b)
        if v - t / 2 - lo < 2 or hi - v - t / 2 < 2:
            okay = False
        self.ghost = (o, v, a, e, okay)

    def mouseReleaseEvent(self, e):
        if self.drag:
            moved = self.drag["moved"]
            self.drag = None
            self.guide = None
            if moved:
                self.changed.emit()
            else:
                self.st.undo.pop() if self.st.undo else None
            self.update()

    def mouseDoubleClickEvent(self, e):
        if self.mode == "select" and self.item_at(e.position()) is None:
            # double-click an empty compartment: drop a wall across it at the click
            x, y = self.mm(e.position())
            self.set_mode("add_div" if self.st.removable else "add_v")
            self._update_ghost(x, y, False)

    def leaveEvent(self, e):
        self.hover = None
        if self.mode != "select":
            self.ghost = None
        self.update()

    def keyPressEvent(self, e):
        st = self.st
        k = e.key()
        if k == Qt.Key_Escape:
            if self.mode != "select":
                self.set_mode("select")
            else:
                self.sel = None
                self.selection.emit()
                self.update()
            return
        it = self.sel and self.sel[0] == "item" and st.find(self.sel[1])
        if not it:
            return super().keyPressEvent(e)
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            st.snapshot()
            st.items().remove(it)
            self.sel = None
            self.changed.emit()
            self.selection.emit()
            return
        o = self.orient(it)
        step = (5.0 if st.doc.d["units"] == "mm" else M.IN / 8) if e.modifiers() & Qt.ShiftModifier else self.step
        d = {Qt.Key_Left: -step, Qt.Key_Right: step} if o == "v" else {Qt.Key_Down: -step, Qt.Key_Up: step}
        if k in d:
            st.snapshot()
            ix0, iy0, ix1, iy1 = self.inner()
            lo, hi = (ix0, ix1) if o == "v" else (iy0, iy1)
            t = self.thick(it)
            it["pos"] = max(lo + t / 2, min(hi - t / 2, it["pos"] + d[k]))
            self.changed.emit()
            return
        super().keyPressEvent(e)


class Elevation(QWidget):
    """The selected wall seen side-on: its height against the bin, and its notch."""

    def __init__(self, ed):
        super().__init__()
        self.ed = ed
        self.setFixedHeight(136)

    def paintEvent(self, e):
        try:
            self._paint()
        except Exception:
            import traceback
            traceback.print_exc()

    def _paint(self):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(C["line"]), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        st = self.ed.st
        cv = self.ed.canvas
        it = cv.sel and cv.sel[0] == "item" and st.find(cv.sel[1])
        p.setFont(app_font(8.5))
        if not it:
            p.setPen(QColor(C["ink3"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Select a wall or divider to see it side-on.")
            return
        doc = st.doc
        a, e = cv.run_of(it)
        ix0, iy0, ix1, iy1 = cv.inner()
        o = cv.orient(it)
        lo, hi = (iy0, iy1) if o == "v" else (ix0, ix1)
        ft, ct, H = st.floor_top(), st.content_top(), st.H
        W = (hi - lo) + 2 * doc.wall(st.b)
        sc = min((self.width() - 70) / W, (self.height() - 34) / (H + 2))
        ox = (self.width() - W * sc) / 2 - (lo - doc.wall(st.b)) * sc
        base = self.height() - 20
        X = lambda v: ox + v * sc
        Z = lambda z: base - z * sc
        # bin outline (end walls) and rim line
        p.setPen(QPen(QColor("#c3ccd1"), 1))
        p.drawLine(QPointF(X(lo - doc.wall(st.b)), Z(0)), QPointF(X(hi + doc.wall(st.b)), Z(0)))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(KIND_COLORS.get(st.b["kind"], "#f1ebde")).darker(105))
        for x0, x1 in ((lo - doc.wall(st.b), lo), (hi, hi + doc.wall(st.b))):
            p.drawRect(QRectF(X(x0), Z(H), (x1 - x0) * sc, H * sc))
        p.drawRect(QRectF(X(lo), Z(ft), (hi - lo) * sc, ft * sc))
        p.setPen(QPen(QColor(C["accent"]), 1, Qt.DashLine))
        p.drawLine(QPointF(X(lo - 6), Z(ct)), QPointF(X(hi + 6), Z(ct)))
        # the wall
        if st.removable:
            gd = st.meta.get("groove_depth", 0.8)
            full = st.meta.get("divider_full_h", ct - ft)
            h = min(full, max(SD.DIV_MIN_H, float(it["h"])) + gd) if it.get("h") else full
            off = st.meta.get("divider_offset", 0.5)
            z0, z1, a, e = ft - gd, ft - gd + h, lo + off, hi - off
        else:
            z0 = ft
            z1 = ct if not it.get("h") else min(ct, ft + max(2.0, float(it["h"])))
        path = QPainterPath()
        path.addRect(QRectF(X(a), Z(z1), (e - a) * sc, (z1 - z0) * sc))
        cut = None
        if not st.removable and it.get("cut"):
            cut = (it["cut"]["at"], it["cut"]["w"], min(it["cut"]["d"], z1 - z0 - 1))
        elif st.removable and it.get("cut") == "notch":
            cut = ((a + e) / 2, float(it.get("cut_w") or 24), min(float(it.get("cut_d") or 10), z1 - z0 - 6))
        if cut and cut[2] > 0:
            u, w, d = cut
            r = min(w / 2, d)
            n = QPainterPath()
            n.addRoundedRect(QRectF(X(u - w / 2), Z(z1 + r + 1), w * sc, (d + r + 1) * sc), r * sc, r * sc)
            path = path.subtracted(n)
        ps = st.meta.get("post_split") if st.removable else None
        if ps and any(abs(it["pos"] - q) < 0.05 for q in ps["slots"]):
            along0 = lo + st.meta.get("divider_offset", 0.5)
            gap = QPainterPath()
            g0, g1 = ps["gap"]
            gap.addRect(QRectF(X(along0 + g0), Z(z0 + ps["step"]), (g1 - g0) * sc, (ps["step"] + 1) * sc))
            t0, t1 = ps["gap_top"]
            gap.addRect(QRectF(X(along0 + t0), Z(z1 + 1), (t1 - t0) * sc, (z1 + 1 - z0 - ps["step"]) * sc))
            path = path.subtracted(gap)
            # the post itself, for reference
            m = (lo + hi) / 2
            rb = st.meta.get("handle_half", 8.0)
            p.setPen(QPen(QColor(30, 40, 35, 110), 1, Qt.DashLine))
            p.setBrush(QColor(30, 40, 35, 22))
            p.drawRect(QRectF(X(m - rb), Z(st.meta.get("post_top", ct)), 2 * rb * sc, (st.meta.get("post_top", ct) - ft) * sc))
        if st.removable and (it.get("cut") or "hole") == "hole" and not (ps and any(abs(it["pos"] - q) < 0.05 for q in ps["slots"])):
            hole = QPainterPath()
            m = (a + e) / 2
            hole.addRoundedRect(QRectF(X(m - 8), Z(z1 - 3), 16 * sc, 6 * sc), 3 * sc, 3 * sc)
            path = path.subtracted(hole)
        p.setPen(QPen(QColor(C["select"]).darker(120), 1))
        p.setBrush(QColor(C["select"]))
        p.drawPath(path)
        p.setPen(QColor(C["ink2"]))
        p.drawText(QRectF(X(hi + 6) + 6, Z(ct) - 8, 70, 16), Qt.AlignLeft | Qt.AlignVCenter, "lid line")
        p.setPen(QColor(C["ink"]))
        p.drawText(QRectF(0, self.height() - 18, self.width(), 14), Qt.AlignCenter,
                   "%s seen side-on · %s tall above the floor" % ("Divider" if st.removable else "Wall",
                                                                  _mm(doc, (z1 - (ft if not st.removable else ft)))))


class BinEditor(QDialog):
    """mode 'edit': edit a bin in the layout. mode 'new': design a custom bin for the bin list."""

    def __init__(self, parent, doc, b, mode="edit"):
        super().__init__(parent)
        self.mode = mode
        self.setWindowTitle("Design a custom bin" if mode == "new" else "Edit bin: %s" % (b.get("label") or "untitled"))
        self.resize(1240, 800)
        self.setMinimumSize(1000, 640)
        self.st = EditorState(doc, b)
        self.result_bin = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- top strip: name, kind, size
        top = QWidget()
        top.setObjectName("StageBar")
        top.setAttribute(Qt.WA_StyledBackground)
        th = QHBoxLayout(top)
        th.setContentsMargins(14, 8, 14, 8)
        th.setSpacing(10)
        self.name = QLineEdit(self.st.b.get("label", ""))
        self.name.setPlaceholderText("Bin name (printed on the label)")
        self.name.setFixedWidth(220)
        self.name.editingFinished.connect(self._name)
        th.addWidget(self.name)
        self.kind = Seg([("fixed", "Built-in walls"), ("removable", "Removable dividers")],
                        "removable" if self.st.removable else "fixed")
        self.kind.changed.connect(self._kind)
        self.kind.setEnabled(self.st.b["kind"] in ("fixed", "removable", "fill"))
        self.kind.setToolTip("Built-in walls print as part of the bin. Removable dividers are separate plates that "
                             "slide into slots." if self.kind.isEnabled() else
                             "Gridfinity bins use built-in walls.")
        self.base_kind = self.st.b["kind"] if self.st.b["kind"] != "removable" else "fixed"
        th.addWidget(self.kind)
        th.addSpacing(8)
        self.size = {}
        for k, lab in (("w", "W"), ("d", "D"), ("h", "H")):
            le = LenEdit(doc, self.st.b[k] if k != "h" else self.st.b.get("h"),
                         placeholder_mm=(self.st.H if k == "h" else None), unit=lab)
            le.setFixedWidth(92)
            le.committed.connect(lambda v, k=k: self._size(k, v))
            le.setEnabled(not (self.st.b["kind"] == "gf" and k != "h"))
            th.addWidget(le)
            self.size[k] = le
        th.addStretch(1)
        self.undo_b = QToolButton()
        self.undo_b.setIcon(icon("undo"))
        self.undo_b.setToolTip("Undo (Ctrl+Z)")
        self.undo_b.clicked.connect(self.undo)
        self.redo_b = QToolButton()
        self.redo_b.setIcon(icon("redo"))
        self.redo_b.setToolTip("Redo (Ctrl+Y)")
        self.redo_b.clicked.connect(self.redo)
        th.addWidget(self.undo_b)
        th.addWidget(self.redo_b)
        outer.addWidget(top)

        # ---- tools strip
        tools = QWidget()
        tools.setObjectName("LevelBar")
        tools.setAttribute(Qt.WA_StyledBackground)
        tl = QHBoxLayout(tools)
        tl.setContentsMargins(14, 5, 14, 5)
        tl.setSpacing(6)
        self.tool_group = QButtonGroup(self)
        self.tools = {}
        for key, text, tip in (("select", "Select", "Click a wall to edit it, drag to move it (Alt: no snapping)"),
                               ("add_v", "Add wall  ↕", "A wall from front to back. Click inside the bin to place it."),
                               ("add_h", "Add wall  ↔", "A wall from left to right. Click inside the bin to place it."),
                               ("add_div", "Add divider", "Click inside the bin to place a removable divider.")):
            b_ = QToolButton()
            b_.setText(text)
            b_.setToolTip(tip)
            b_.setCheckable(True)
            b_.setObjectName("Tool")
            b_.clicked.connect(lambda _=False, k=key: self.canvas.set_mode(k) or self._tool_sync())
            self.tool_group.addButton(b_)
            tl.addWidget(b_)
            self.tools[key] = b_
        tl.addSpacing(12)
        self.split_lab = QLabel("Split evenly")
        self.split_lab.setObjectName("Hint")
        tl.addWidget(self.split_lab)
        self.split_x = QLineEdit("1")
        self.split_y = QLineEdit("1")
        for e_, tip in ((self.split_x, "across"), (self.split_y, "deep")):
            e_.setFixedWidth(40)
            e_.setToolTip("How many compartments to split into from %s" %
                          ("left to right" if tip == "across" else "front to back"))
            e_.setAlignment(Qt.AlignRight)
            tl.addWidget(e_)
            l = QLabel(tip)
            l.setObjectName("Hint")
            tl.addWidget(l)
        self.split_go = QPushButton("Apply split")
        self.split_go.setToolTip("Replace the walls with an even grid (in the selected compartment, if one is selected)")
        self.split_go.clicked.connect(self._split)
        tl.addWidget(self.split_go)
        tl.addStretch(1)
        hint = QLabel("Drag walls · arrows nudge, Shift ×10 · Delete removes · Alt-drag ignores snapping")
        hint.setObjectName("Hint")
        tl.addWidget(hint)
        outer.addWidget(tools)

        # ---- body: canvas + elevation | properties
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        left = QVBoxLayout()
        left.setContentsMargins(12, 12, 12, 12)
        left.setSpacing(10)
        self.canvas = Canvas(self.st)
        self.canvas.changed.connect(self._changed)
        self.canvas.moving.connect(self._moving)
        self.canvas.selection.connect(self._rebuild)
        left.addWidget(self.canvas, 1)
        self.elev = Elevation(self)
        left.addWidget(self.elev)
        lw = QWidget()
        lw.setLayout(left)
        body.addWidget(lw, 1)
        side = QWidget()
        side.setObjectName("SideRight")
        side.setAttribute(Qt.WA_StyledBackground)
        side.setFixedWidth(340)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)
        self.ptitle = QLabel("Properties")
        self.ptitle.setObjectName("PanelTitle")
        sv.addWidget(self.ptitle)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        sv.addWidget(self.scroll, 1)
        body.addWidget(side)
        bw = QWidget()
        bw.setLayout(body)
        outer.addWidget(bw, 1)

        # ---- footer
        foot = QWidget()
        foot.setObjectName("DialogFoot")
        foot.setAttribute(Qt.WA_StyledBackground)
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(16, 10, 16, 10)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        fh.addWidget(self.status, 1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.ok = QPushButton("Save to Custom sizes" if mode == "new" else "Apply to bin")
        self.ok.setObjectName("Primary")
        self.ok.setDefault(False)
        self.ok.setAutoDefault(False)
        self.ok.clicked.connect(self._apply)
        fh.addWidget(cancel)
        fh.addWidget(self.ok)
        outer.addWidget(foot)

        QShortcut(QKeySequence.Undo, self, self.undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, self.redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self.redo)
        self._tool_sync()
        self._rebuild()
        self._status()

    # ------------------------------------------------------------ syncing
    def _tool_sync(self):
        rem = self.st.removable
        for k, b_ in self.tools.items():
            b_.setVisible((k == "add_div") == rem or k == "select")
            b_.setChecked(self.canvas.mode == k)
        self.split_y.setVisible(not rem)
        self.split_y.nextInFocusChain()
        labs = [w for w in self.split_y.parent().findChildren(QLabel) if w.text() == "deep"]
        for l in labs:
            l.setVisible(not rem)
        for l in [w for w in self.split_x.parent().findChildren(QLabel) if w.text() == "across"]:
            l.setText("across" if not rem else "compartments")
        self.undo_b.setEnabled(bool(self.st.undo))
        self.redo_b.setEnabled(bool(self.st.redo))

    def _changed(self):
        self.st.replan()
        self.canvas.update()
        self.elev.update()
        self._rebuild()
        self._status()
        self._tool_sync()

    def _moving(self):
        self.canvas.update()
        self.elev.update()
        self._status(live=True)

    def _status(self, live=False):
        st = self.st
        probs = st.problems()
        notes = [n for n in st.meta.get("notes", []) if "slot" in n.lower() or "divider" in n.lower()
                 or "post" in n.lower() or "handle" in n.lower()]
        n = len(self.canvas._cells())
        what = "%d compartment%s" % (n, "" if n == 1 else "s")
        if probs:
            self.status.setText("<span style='color:%s'><b>Can't apply yet:</b> %s</span>" % (C["bad"], probs[0][0]))
            self.ok.setEnabled(False)
        elif notes:
            self.status.setText("<span style='color:%s'>%s · %s</span>" % (C["warnInk"], what, notes[0]))
            self.ok.setEnabled(True)
        else:
            self.status.setText("%s. Walls stop just under the rim, so lids and stacked bins still sit flat."
                                % what.capitalize())
            self.ok.setEnabled(True)

    def undo(self):
        st = self.st
        if st.undo:
            st.redo.append(copy.deepcopy(st.b))
            st.b = st.undo.pop()
            self.canvas.sel = None
            self._changed()

    def redo(self):
        st = self.st
        if st.redo:
            st.undo.append(copy.deepcopy(st.b))
            st.b = st.redo.pop()
            self.canvas.sel = None
            self._changed()

    # ------------------------------------------------------------ top strip actions
    def _name(self):
        if self.name.text().strip() != (self.st.b.get("label") or ""):
            self.st.snapshot()
            self.st.b["label"] = self.name.text().strip()
            self._changed()

    def _kind(self, v):
        st = self.st
        if (v == "removable") == st.removable:
            return
        st.snapshot()
        if v == "removable":
            n = len(SD.regions(st.doc, st.b)) if st.b.get("walls") is not None else 2
            st.b.update(kind="removable", divAxis="x", walls=None,
                        scoops=[s for s in st.b.get("scoops", []) if s not in ("left", "right")])
            st.b["dividers"] = SD.even_dividers(st.doc, st.b, max(2, min(n, 6)))
        else:
            st.b.update(kind=self.base_kind, dividers=None)
            st.b["walls"] = SD.grid_walls(st.doc, dict(st.b, subX=1, subY=len(st.b.get("dividers") or []) + 1)) \
                if st.b.get("divAxis", "x") == "x" else SD.grid_walls(st.doc, dict(st.b, subY=1, subX=len(st.b.get("dividers") or []) + 1))
            st.b["dividers"] = None
        self.canvas.sel = None
        self.canvas.set_mode("select")
        self._changed()

    def _size(self, k, v):
        st = self.st
        if v == "bad":
            self.status.setText("That isn't a number I can read.")
            return
        if k == "h":
            st.snapshot()
            st.b["h"] = v if v and v > 8 else None
            self._changed()
            return
        if v is None or v < 20:
            self.size[k].e.setText(M.to_units(st.doc.d, st.b[k]))
            return
        st.snapshot()
        ow, od = st.b["w"], st.b["d"]
        st.b[k] = float(v)
        SD.rescale(st.b, ow, od, st.doc.wall(st.b))
        self._changed()

    def _split(self):
        st = self.st
        try:
            nx = max(1, min(20, int(self.split_x.text() or 1)))
            ny = max(1, min(20, int(self.split_y.text() or 1)))
        except ValueError:
            self.status.setText("Type how many compartments, like 3.")
            return
        st.snapshot()
        cv = self.canvas
        if st.removable:
            st.b["dividers"] = SD.even_dividers(st.doc, st.b, nx)
        elif cv.sel and cv.sel[0] == "cell":
            # split just the selected compartment (its main rectangle)
            regs = SD.regions(st.doc, st.b)
            x0, y0, x1, y1 = regs[cv.sel[1]]["main"]
            t = st.doc.div_t(st.b)
            ix0, iy0, ix1, iy1 = SD.inner(st.doc, st.b)
            nid = SD.next_id(st.b["walls"])

            def end(v, lo, hi, side):
                return None if abs(v - (lo if side == "a" else hi)) < 0.05 else v + (-t / 2 if side == "a" else t / 2)
            cw = (x1 - x0 - (nx - 1) * t) / nx
            for i in range(1, nx):
                pos = x0 + i * cw + (i - 0.5) * t
                st.b["walls"].append(SD.new_wall(nid, "v", pos, end(y0, iy0, iy1, "a"), end(y1, iy0, iy1, "b")))
                nid += 1
            chh = (y1 - y0 - (ny - 1) * t) / ny
            for j in range(1, ny):
                pos = y0 + j * chh + (j - 0.5) * t
                st.b["walls"].append(SD.new_wall(nid, "h", pos, end(x0, ix0, ix1, "a"), end(x1, ix0, ix1, "b")))
                nid += 1
        else:
            st.b["walls"] = SD.grid_walls(st.doc, dict(st.b, subX=nx, subY=ny))
        cv.sel = None
        self._changed()

    # ------------------------------------------------------------ properties panel
    def _rebuild(self):
        body = QWidget()
        body.setObjectName("Side")
        body.setAttribute(Qt.WA_StyledBackground)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(12, 0, 12, 16)
        self.lay.setSpacing(0)
        st, cv = self.st, self.canvas
        it = cv.sel and cv.sel[0] == "item" and st.find(cv.sel[1])
        if it:
            self.ptitle.setText("Divider %d" % it["id"] if st.removable else "Wall %d" % it["id"])
            self._item_panel(it)
        elif cv.sel and cv.sel[0] == "cell":
            self.ptitle.setText("Compartment %d" % (cv.sel[1] + 1))
            self._cell_panel(cv.sel[1])
        else:
            self.ptitle.setText("This bin")
            self._bin_panel()
        self.lay.addStretch(1)
        pos = self.scroll.verticalScrollBar().value()
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().setValue(pos)
        self.elev.update()
        self._tool_sync()

    def _len(self, sec, label, mm, fn, ph=None, unit=None):
        e = LenEdit(self.st.doc, mm, ph, unit=unit)

        def go(v):
            if v == "bad":
                self.status.setText("That isn't a number I can read. Try 40, 1 1/2 or 1.5in.")
                self._rebuild()
                return
            self.st.snapshot()
            fn(v)
            self._changed()
        e.committed.connect(go)
        sec.add(label, e)
        return e

    def _item_panel(self, it):
        st, cv, doc = self.st, self.canvas, self.st.doc
        o = cv.orient(it)
        t = cv.thick(it)
        sec = Section("Position", key="ed-pos")
        sec.note(("Runs front to back." if o == "v" else "Runs left to right.") +
                 (" Spaces are the clear gaps either side." if True else ""))
        lo, hi = cv.neighbours(it)
        before, after = (it["pos"] - t / 2) - lo, hi - (it["pos"] + t / 2)
        name_b, name_a = ("Space to the left", "Space to the right") if o == "v" else ("Space in front", "Space behind")

        def set_before(v):
            if v is not None:
                it["pos"] = lo + v + t / 2
                self._clamp(it)

        def set_after(v):
            if v is not None:
                it["pos"] = hi - v - t / 2
                self._clamp(it)

        def set_from_edge(v):
            if v is not None:
                ix0, iy0, _, _ = cv.inner()
                it["pos"] = (ix0 if o == "v" else iy0) + v
                self._clamp(it)
        self._len(sec, name_b, before, set_before)
        self._len(sec, name_a, after, set_after)
        ix0, iy0, _, _ = cv.inner()
        self._len(sec, "Centre from %s wall" % ("left" if o == "v" else "front"),
                  it["pos"] - (ix0 if o == "v" else iy0), set_from_edge)
        if not st.removable:
            a, e = SD.ends(doc, st.b, it)
            ph_a = "inside wall"

            def set_end(key, v):
                it[key] = v
            ea = self._len(sec, "Starts at", it.get("a"), lambda v: set_end("a", v))
            eb = self._len(sec, "Ends at", it.get("b"), lambda v: set_end("b", v))
            ea.e.setPlaceholderText("the bin wall")
            eb.e.setPlaceholderText("the bin wall")
            sec.note("Leave blank to run to the bin's wall. Drag the square handles to stop a wall at another wall.")
        self.lay.addWidget(sec)

        sec = Section("Shape", key="ed-shape")
        full = st.content_top() - st.floor_top()
        if st.removable:
            full = st.meta.get("divider_full_h", full + 0.8) - st.meta.get("groove_depth", 0.8)
        self._len(sec, "Height above the floor", it.get("h"),
                  lambda v: it.update(h=(None if (v is None or v >= full - 0.05) else max(SD.DIV_MIN_H if st.removable else 2.0, v))),
                  ph=full)
        default_t = float(st.b.get("remT") or 1.6) if st.removable else doc.div_t(st.b)
        self._len(sec, "Thickness", it.get("t"),
                  lambda v: it.update(t=(None if v is None else max(0.8, min(6.0, v)))), ph=default_t)
        if st.removable:
            sec.note("Full height stops 0.3 mm under the lid line. The bin gets a slot for this thickness.")
            ps = st.meta.get("post_split")
            if ps and any(abs(it["pos"] - q) < 0.05 for q in ps["slots"]):
                sec.note("This divider is dead centre on the post, so it prints as two halves. "
                         "Each half slides into a groove in the post; the post still works as the handle "
                         "and stacking key.")
            cb = QComboBox()
            for v, txt in SD.CUT_KINDS:
                cb.addItem(txt, v)
            cb.setCurrentIndex(max(0, cb.findData(it.get("cut", "hole"))))
            cb.currentIndexChanged.connect(lambda _i: self._set(it, cut=cb.currentData()))
            sec.add("Cutout", cb)
            if it.get("cut") == "notch":
                self._len(sec, "Notch width", it.get("cut_w"), lambda v: it.update(cut_w=v), ph=24)
                self._len(sec, "Notch depth", it.get("cut_d"), lambda v: it.update(cut_d=v), ph=10)
            lab = QLineEdit(it.get("label", ""))
            lab.setPlaceholderText("Engraved on the divider")
            lab.editingFinished.connect(lambda: self._set(it, label=lab.text().strip()) if lab.text().strip() != it.get("label", "") else None)
            sec.add("Label", lab)
        else:
            sec.note("Walls stop at the lid line, just under the rim, so a lid or a stacked bin still sits flat. "
                     "A notch in the top edge helps you reach in or lay a tool across.")
            has = bool(it.get("cut"))
            c = QCheckBox("Notch in the top edge")
            c.setChecked(has)
            a, e = SD.ends(doc, st.b, it)

            def toggle(on):
                self._set(it, cut=({"w": min(24.0, (e - a) * 0.5), "d": min(12.0, full * 0.5), "at": (a + e) / 2}
                                   if on else None))
            c.toggled.connect(toggle)
            sec.add(None, c)
            if has:
                cut = it["cut"]
                self._len(sec, "Notch width", cut["w"], lambda v: v and cut.update(w=max(2.0, v)))
                self._len(sec, "Notch depth", cut["d"], lambda v: v and cut.update(d=max(1.0, min(v, full - 1))))
                self._len(sec, "Notch centre from the %s" % ("front" if o == "v" else "left"),
                          cut["at"] - (cv.inner()[1] if o == "v" else cv.inner()[0]),
                          lambda v: v is not None and cut.update(at=(cv.inner()[1] if o == "v" else cv.inner()[0]) + v))
        self.lay.addWidget(sec)
        rm = QPushButton("Delete this %s" % ("divider" if st.removable else "wall"))
        rm.setObjectName("Danger")
        rm.clicked.connect(self._delete_sel)
        self.lay.addSpacing(6)
        self.lay.addWidget(rm)
        self._problems_box()

    def _set(self, it, **kw):
        self.st.snapshot()
        it.update(kw)
        self._changed()

    def _clamp(self, it):
        cv = self.canvas
        o = cv.orient(it)
        ix0, iy0, ix1, iy1 = cv.inner()
        lo, hi = (ix0, ix1) if o == "v" else (iy0, iy1)
        t = cv.thick(it)
        it["pos"] = max(lo + t / 2, min(hi - t / 2, it["pos"]))

    def _delete_sel(self):
        st, cv = self.st, self.canvas
        it = cv.sel and cv.sel[0] == "item" and st.find(cv.sel[1])
        if it:
            st.snapshot()
            st.items().remove(it)
            cv.sel = None
            self._changed()

    def _cell_panel(self, k):
        st, cv, doc = self.st, self.canvas, self.st.doc
        cells = cv._cells()
        if k >= len(cells):
            cv.sel = None
            return self._bin_panel()
        rect, label = cells[k]
        sec = Section("Compartment", key="ed-cell")
        sec.note("%s × %s %s inside%s." % (M.to_units(doc.d, rect[2] - rect[0]), M.to_units(doc.d, rect[3] - rect[1]),
                                           M.unit_label(doc.d), "" if st.removable else ", %s deep" %
                                           _mm(doc, st.content_top() - st.floor_top())))
        lab = QLineEdit(label)
        lab.setPlaceholderText("Label for this compartment")

        def set_label():
            txt = lab.text().strip()
            if txt == label:
                return
            st.snapshot()
            if st.removable:
                divs = sorted(st.items(), key=lambda d: d["pos"])
                if k == 0:
                    st.b["label"] = txt
                    self.name.setText(txt)
                else:
                    divs[k - 1]["label"] = txt
            else:
                labs = list(st.b.get("labels") or [])
                labs += [""] * (k + 1 - len(labs))
                labs[k] = txt
                st.b["labels"] = labs
            self._changed()
        lab.editingFinished.connect(set_label)
        sec.add("Label", lab)
        if st.removable:
            sec.note("The first compartment's label goes on the bin's tab; the others go on the divider in front of them.")
        else:
            sec.note("Engraved on the label tab at the front of the compartment (label style: engraved text).")
        self.lay.addWidget(sec)
        if not st.removable:
            sec2 = Section("Split this compartment", key="ed-split")
            sec2.note("Type a count in the tool strip (across and deep) and click Apply split; only this compartment is split.")
            self.lay.addWidget(sec2)
        self._problems_box()

    def _bin_panel(self):
        st, doc = self.st, self.st.doc
        b = st.b
        sec = Section("Inside", key="ed-bin")
        n = len(self.canvas._cells())
        if st.removable:
            sec.note("%d compartment%s made by %d removable divider%s. Click inside the bin with Add divider to place one "
                     "anywhere; the bin gets a slot exactly there." % (n, "" if n == 1 else "s", len(b["dividers"]),
                                                                        "" if len(b["dividers"]) == 1 else "s"))
            cb = QComboBox()
            cb.addItem("Left to right", "x")
            cb.addItem("Front to back", "y")
            cb.setCurrentIndex(0 if b.get("divAxis", "x") == "x" else 1)

            def axis(_i):
                v = cb.currentData()
                if v == b.get("divAxis", "x"):
                    return
                st.snapshot()
                n_ = len(b["dividers"]) + 1
                b["divAxis"] = v
                rm = ("left", "right") if v == "x" else ("front", "back")
                b["scoops"] = [s for s in b.get("scoops", []) if s not in rm]
                b["dividers"] = SD.even_dividers(doc, b, n_)
                self.canvas.sel = None
                self._changed()
            cb.currentIndexChanged.connect(axis)
            sec.add("Dividers run", cb)
            self._len(sec, "Divider thickness", b.get("remT"), lambda v: b.update(remT=None if v is None else max(0.8, min(4.0, v))),
                      ph=1.6)
            c = QCheckBox("Spare slots for moving dividers later")
            c.setChecked(bool(b.get("extraSlots", True)))
            c.toggled.connect(lambda on: self._setb(extraSlots=on))
            sec.add(None, c)
            if b.get("extraSlots", True):
                self._len(sec, "Spare slot spacing", b.get("pitch", 10.0), lambda v: b.update(pitch=max(6.0, v or 10.0)))
        else:
            sec.note("%d compartment%s. Use Add wall to place a wall anywhere, then drag it or type exact spaces. "
                     "Walls are printed with the bin." % (n, "" if n == 1 else "s"))
            self._len(sec, "Wall thickness (default)", b.get("divT"), lambda v: b.update(divT=v), ph=doc.d["divT"])
        self._len(sec, "Outer wall", b.get("wall"), lambda v: b.update(wall=v), ph=doc.d["wall"])
        self._len(sec, "Floor", b.get("floor"), lambda v: b.update(floor=v), ph=doc.d["floor"])
        self.lay.addWidget(sec)
        sec = Section("Fit and stacking", key="ed-fit")
        handle = dict(M.HANDLES).get(b.get("handle"), "none")
        sec.note("Lid line: walls and dividers stop at %s above the floor, under the stacking rim. "
                 "Centre handle: %s. Walls that would crowd it are flagged in red." %
                 (_mm(doc, st.content_top() - st.floor_top()), handle.lower()))
        hc = QComboBox()
        hc.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for k_, t_ in M.HANDLES:
            hc.addItem(t_, k_)
        hc.setCurrentIndex(max(0, [k_ for k_, _ in M.HANDLES].index(b.get("handle", "post")) if b.get("handle", "post") in dict(M.HANDLES) else 0))
        hc.currentIndexChanged.connect(lambda _i: self._setb(handle=hc.currentData()) if hc.currentData() != b.get("handle") else None)
        sec.add("Centre handle", hc)
        self.lay.addWidget(sec)
        self._problems_box()

    def _setb(self, **kw):
        self.st.snapshot()
        self.st.b.update(kw)
        self._changed()

    def _problems_box(self):
        probs = self.st.problems()
        notes = self.st.meta.get("notes", [])
        if not probs and not notes:
            return
        sec = Section("Check", key="ed-check")
        for msg, _ in probs[:6]:
            sec.note(msg, warn=True)
        for n_ in notes[:4]:
            sec.note(n_)
        if any("centre post" in m or " sits on the " in m for m, _ in probs):
            fix = QPushButton("Leave the centre handle off")
            fix.setToolTip("The bin is printed without a centre handle, so walls and dividers can go anywhere.")
            fix.clicked.connect(lambda: (self.st.snapshot(), self.st.b.update(handle="none"), self._changed()))
            sec.add(None, fix)
        self.lay.addWidget(sec)

    # ------------------------------------------------------------ finish
    def _apply(self):
        self._name()
        if self.st.problems():
            return
        b = copy.deepcopy(self.st.b)
        if b["kind"] == "removable":
            b["subX"], b["subY"] = (1, len(b["dividers"]) + 1) if b.get("divAxis", "x") == "x" else (len(b["dividers"]) + 1, 1)
        else:
            b["subX"], b["subY"] = 1, 1
        self.result_bin = b
        self.accept()
