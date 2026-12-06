"""Designing a Gridfinity bin: its size, height, walls, compartments, dividers, label tabs and scoops.

The same settings show in two places: the designer that opens on the right from "Design a Gridfinity bin…"
under Gridfinity bins (a new bin, before it's placed), and the right panel for a Gridfinity bin that is
already in the box. Both build them with gf_sections(); only what happens on a change differs."""

import copy
import time

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import model as M
from .theme import C, icon
from .widgets import LenEdit, Section


def new_draft():
    """A new bin to design: 2 × 1 cells, 3 units tall, two compartments."""
    p = copy.deepcopy(M.LIB["gf21"]["p"])
    p.update(wall=M.WALL, divT=None, divH=None, divShape="straight", tab=False, tabW=13.0, scoop=False, scoopR=None)
    return {"name": "Gridfinity bin", "geo": "gfbin", "p": p, "h": M.gf_height(p), "up": 0.0, "label": ""}


def lib_entry(h):
    """A library entry (as model.LIB) for a designed bin."""
    p = copy.deepcopy(h["p"])
    gx, gy = cells(p)
    return {"key": "c%d" % int(time.time() * 1000), "cat": "gridfinity", "name": h.get("name") or "Gridfinity bin",
            "desc": "%d × %d cells, %d units tall" % (gx, gy, int(p.get("hu", 3))), "geo": "gfbin", "p": p,
            "h": M.gf_height(p), "up": float(h.get("up", 0.0)), "through": False, "custom": True,
            "label": h.get("label", "")}


def cells(p):
    return max(1, round((p["w"] + M.GF_GAP) / M.GF)), max(1, round((p["d"] + M.GF_GAP) / M.GF))


def summary(doc, h):
    """One line on what the bin comes out as."""
    p = h["p"]
    d = doc.d
    g = M.geom("gfbin", p)
    nx, ny = int(p["divX"]), int(p["divY"])
    c = g["divs"][0] if g["divs"] else {"w": 0, "h": 0}
    size = ("sized to fit" if p.get("fit") else "%d × %d cells" % cells(p))
    return "%s, %s tall with its feet. %d compartment%s, each %s × %s %s inside." % (
        size, M.with_unit(d, h["h"] + M.GF_BASE), nx * ny, "" if nx * ny == 1 else "s",
        M.to_units(d, c["w"]), M.to_units(d, c["h"]), M.unit_label(d))


def gf_sections(doc, h, apply):
    """The settings of a Gridfinity bin as panel sections. apply(fn) runs fn(holder) as one change."""
    p = h["p"]
    d = doc.d
    out = []

    def num(edit, fn, integer=False):
        def go(v):
            if v == "bad":
                return
            apply(lambda x, v=v: fn(x, v))
        edit.committed.connect(go)
        return edit

    def reheight(x):
        x["h"] = M.gf_height(x["p"])

    # ---- size and height
    sec = Section("Size and height", "gf-size")
    placed = h.get("id") is not None and doc.find(h["id"]) is not None and doc.stretchable(h)
    if p.get("fit"):
        sec.note("Sized to fit: %s × %s, following the cells under it." % (M.with_unit(d, p["w"]), M.with_unit(d, p["d"]))
                 if placed else
                 "Sized to fit the free space it was dropped on. Drag the sized-to-fit bin again to change it.")
    else:
        gx, gy = cells(p)
        for label, key, val, tip in (("Width", "w", gx, "How many 42 mm Gridfinity cells wide, left to right"),
                                     ("Depth", "d", gy, "How many 42 mm Gridfinity cells deep, front to back")):
            e = LenEdit(doc, val, unit="cells", integer=True)
            e.setToolTip(tip)
            num(e, lambda x, v, key=key: x["p"].update({key: M.gf_size(max(1, min(12, int(v or 1))))}), True)
            sec.add(label, e)
    if placed:
        sec.note("To cover the smaller cells along the box walls, or an odd corner, drag the bars in the middle of the "
                 "bin's walls on the plan. Each wall snaps to the next cell line.")
    e = LenEdit(doc, p.get("hu", 3), unit="× 7 mm", integer=True)
    e.setToolTip("Gridfinity height units, 7 mm each: 3 for a short bin, 6 for a tall one")

    def set_hu(x, v):
        x["p"]["hu"] = max(1, min(30, int(v or 3)))
        reheight(x)
    num(e, set_hu, True)
    sec.add("Height units", e)
    cb = QCheckBox("Stacking lip on top")
    cb.setToolTip("Lets another Gridfinity bin stack on this one. Adds %s." % M.with_unit(d, M.GF_LIP))
    cb.setChecked(bool(p.get("lip", True)))

    def set_lip(x, on):
        x["p"]["lip"] = on
        reheight(x)
    cb.toggled.connect(lambda on: apply(lambda x: set_lip(x, on)))
    sec.add(None, cb)
    out.append(sec)

    # ---- walls and compartments
    sec = Section("Walls and dividers", "gf-walls")
    wall, dt = M.bin_walls(p)
    e = LenEdit(doc, p.get("wall"), placeholder_mm=M.WALL)
    e.setToolTip("Thickness of the outside walls. 1.2 mm is three lines of a 0.4 mm nozzle; 1.6 mm is sturdier.")
    num(e, lambda x, v: x["p"].update(wall=None if v is None else round(max(0.8, min(5.0, v)), 2)))
    sec.add("Outer walls", e)
    for label, key, tip in (("Columns", "divX", "How many compartments from left to right"),
                            ("Rows", "divY", "How many compartments from front to back")):
        e = LenEdit(doc, p.get(key, 1), unit="", integer=True)
        e.setToolTip(tip)
        num(e, lambda x, v, key=key: x["p"].update({key: max(1, min(10, int(v or 1)))}), True)
        sec.add(label, e)
    many = int(p["divX"]) * int(p["divY"]) > 1
    e = LenEdit(doc, p.get("divT"), placeholder_mm=wall)
    e.setToolTip("Thickness of the dividers between compartments. Leave it blank to match the outer walls.")
    e.setEnabled(many)
    num(e, lambda x, v: x["p"].update(divT=None if v is None else round(max(0.8, min(5.0, v)), 2)))
    sec.add("Divider thickness", e)
    e = LenEdit(doc, p.get("divH"))
    e.e.setPlaceholderText("full height")
    e.setToolTip("How tall the dividers are, from the bin's floor. Leave it blank for full height; lower dividers "
                 "make small parts easier to sweep out.")
    e.setEnabled(many)
    num(e, lambda x, v: x["p"].update(divH=None if v is None else round(max(3.0, v), 2)))
    sec.add("Divider height", e)
    shp = QComboBox()
    for k, t in M.DIV_SHAPES:
        shp.addItem(t, k)
    shp.setCurrentIndex(max(0, shp.findData(p.get("divShape", "straight"))))
    shp.setToolTip("Straight dividers, a round finger notch in the middle of each, or dividers that slope down "
                   "towards the front so you can reach in")
    shp.setEnabled(many)
    shp.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    shp.setMinimumContentsLength(8)
    shp.currentIndexChanged.connect(lambda _=0: apply(lambda x: x["p"].update(divShape=shp.currentData())))
    sec.add("Divider shape", shp)
    if not many:
        sec.note("One compartment. Set Columns or Rows above 1 to add dividers.")
    out.append(sec)

    # ---- label and scoops
    sec = Section("Label and scoops", "gf-label")
    cb = QCheckBox("Label tab at the back")
    cb.setToolTip("A sloped shelf along the back of each compartment to write on or stick a label to")
    cb.setChecked(bool(p.get("tab")))
    cb.toggled.connect(lambda on: apply(lambda x: x["p"].update(tab=on)))
    sec.add(None, cb)
    e = LenEdit(doc, p.get("tabW", 13.0))
    e.setToolTip("How far the label tab reaches in from the back (the label's height). 13 mm fits a 12 mm label.")
    e.setEnabled(bool(p.get("tab")))
    num(e, lambda x, v: x["p"].update(tabW=13.0 if v is None else round(max(6.0, min(30.0, v)), 2)))
    sec.add("Tab depth", e)
    cb = QCheckBox("Scoop at the front")
    cb.setToolTip("A curved front inside each compartment, so small screws slide out onto your fingers")
    cb.setChecked(bool(p.get("scoop")))
    cb.toggled.connect(lambda on: apply(lambda x: x["p"].update(scoop=on)))
    sec.add(None, cb)
    e = LenEdit(doc, p.get("scoopR"), placeholder_mm=14.0)
    e.setToolTip("How big the curve is. Blank picks the largest that fits, up to 14 mm.")
    e.setEnabled(bool(p.get("scoop")))
    num(e, lambda x, v: x["p"].update(scoopR=None if v is None else round(max(4.0, min(30.0, v)), 2)))
    sec.add("Scoop radius", e)
    if (p.get("divH") or p.get("divShape") == "slope") and p.get("tab") and int(p["divY"]) > 1:
        sec.note("With lowered or sloped dividers, only the back row of compartments has a wall to carry a tab.")
    out.append(sec)
    return out


class GFPreview(QWidget):
    """The bin from above, and cut through from the front."""

    def __init__(self, doc, h):
        super().__init__()
        self.doc, self.h = doc, h
        self.setMinimumHeight(300)

    def paintEvent(self, _):
        h, p = self.h, self.h["p"]
        g = M.geom("gfbin", p)
        w, d = g["w"], g["d"]
        H = float(h["h"])
        wall, dt = M.bin_walls(p)
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        W, Ht = self.width(), self.height()
        top_h = Ht * 0.62
        s = min((W - 20) / max(w, 1), (top_h - 22) / max(d, 1))
        body = QColor("#d9d2c3")
        edge = QPen(QColor(C["bodyEdge"]), 1.0)
        cav = QColor("#9a927f")
        # --- from above
        q.save()
        q.translate((W - w * s) / 2, 16)
        q.scale(s, s)
        q.setPen(edge)
        q.setBrush(body)
        q.drawRoundedRect(QRectF(0, 0, w, d), 3.75, 3.75)
        q.setPen(Qt.NoPen)
        low = bool(p.get("divH")) or p.get("divShape") == "slope"
        q.setBrush(cav.lighter(118) if low else cav)
        for c in g["divs"]:
            q.drawRoundedRect(QRectF(c["x"], c["y"], c["w"], c["h"]), 1.5, 1.5)
        if low and len(g["divs"]) > 1:
            # lowered dividers: drawn as lighter strips
            q.setBrush(QColor("#c7bfae"))
            for c in g["divs"]:
                if c["x"] + c["w"] < w - wall - 0.5:
                    q.drawRect(QRectF(c["x"] + c["w"], c["y"], dt, c["h"]))
                if c["y"] + c["h"] < d - wall - 0.5:
                    q.drawRect(QRectF(c["x"], c["y"] + c["h"], c["w"], dt))
        if p.get("divShape") == "notch" and len(g["divs"]) > 1:
            q.setBrush(cav.darker(115))
            for c in g["divs"]:
                if c["x"] + c["w"] < w - wall - 0.5:
                    r = min(11.0, c["h"] * 0.22)
                    q.drawRect(QRectF(c["x"] + c["w"] - 0.2, c["y"] + c["h"] / 2 - r, dt + 0.4, 2 * r))
                if c["y"] + c["h"] < d - wall - 0.5:
                    r = min(11.0, c["w"] * 0.22)
                    q.drawRect(QRectF(c["x"] + c["w"] / 2 - r, c["y"] + c["h"] - 0.2, 2 * r, dt + 0.4))
        for c in g["divs"]:
            if p.get("tab") and c["h"] > 25 and not (low and c.get("j", 0) > 0):
                t = min(float(p.get("tabW") or 13.0), c["h"] * 0.4)
                q.setBrush(QColor(C["accent"]).lighter(150))
                q.drawRect(QRectF(c["x"], c["y"], c["w"], t))
            if p.get("scoop") and c["h"] > 20:
                R = min(float(p.get("scoopR") or 14.0), c["h"] / 3)
                q.setBrush(QColor("#b9b19f"))
                q.drawRect(QRectF(c["x"], c["y"] + c["h"] - R, c["w"], R))
        q.restore()
        f = q.font()
        f.setPointSizeF(8)
        q.setFont(f)
        q.setPen(QColor(C["ink2"]))
        q.drawText(QRectF(0, 0, W, 14), Qt.AlignCenter, "From above (back at the top)")
        # --- cut through from the front, along the middle row of compartments
        y0 = top_h + 16
        sh = Ht - y0 - 6
        tot = H + M.GF_BASE
        s2 = min((W - 20) / max(w, 1), sh / max(tot, 1))
        q.drawText(QRectF(0, top_h, W, 14), Qt.AlignCenter, "Cut through, seen from the front")
        q.save()
        q.translate((W - w * s2) / 2, y0 + sh - (sh - tot * s2) / 2)
        q.scale(s2, -s2)
        q.setPen(edge)
        q.setBrush(body.darker(108))
        q.drawRect(QRectF(0.8, 0, w - 1.6, M.GF_BASE))           # feet
        fl = M.GF_BASE + 1.2
        top = M.GF_BASE + H
        q.setBrush(QColor("#bfb49c"))
        q.drawRect(QRectF(0, M.GF_BASE, w, H))
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("#f7f4ee"))
        dtop = min(top, fl + float(p["divH"])) if p.get("divH") else top
        q.drawRect(QRectF(wall, fl, w - 2 * wall, top - fl + 1))
        body = QColor("#bfb49c")
        q.setBrush(body)
        row = [c for c in g["divs"] if c.get("j", 0) == 0]
        for c in row[:-1]:
            x = c["x"] + c["w"]
            dh = dtop
            if p.get("divShape") == "slope":
                dh = fl + (dtop - fl) * 0.35
            q.drawRect(QRectF(x, fl, dt, dh - fl))
            if p.get("divShape") == "notch":
                q.setBrush(QColor("#f7f4ee"))
                r = min(11.0, c["h"] * 0.22)
                z0 = dh - min((dh - fl) * 0.6, 2 * r + 8)
                q.drawRect(QRectF(x - 0.1, z0, dt + 0.2, dh - z0 + 0.2))
                q.setBrush(body)
        if p.get("lip", True):
            q.setPen(QPen(QColor(C["ink3"]), 0))
            q.drawLine(QPointF(0, top - M.GF_LIP), QPointF(w, top - M.GF_LIP))
        q.restore()
        q.end()


class GFDesigner(QWidget):
    """The right-hand panel while designing a new Gridfinity bin."""
    addWanted = Signal(dict)       # a library entry, to place in the box
    saveWanted = Signal(dict)      # a library entry, to keep in My holders
    cancelled = Signal()

    def __init__(self, doc, h=None):
        super().__init__()
        self.doc = doc
        self.h = h or new_draft()
        self.setObjectName("Side")
        self.setAttribute(Qt.WA_StyledBackground)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 2, 14, 14)
        self.lay.setSpacing(4)
        self._build()

    def _apply(self, fn):
        fn(self.h)
        self._build()

    def _build(self):
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        doc = self.doc
        name = QLineEdit(self.h.get("name") or "Gridfinity bin")
        name.setStyleSheet("font-size:12pt;font-weight:600;padding:4px 6px")
        name.setToolTip("The bin's name, shown in the list, on the plan and in the print files")
        name.editingFinished.connect(lambda: self.h.update(name=name.text().strip() or "Gridfinity bin"))
        self.lay.addWidget(name)
        if not doc.gf_on():
            n = QLabel("This box's base plate isn't Gridfinity, so the bin gets a flat bottom. To give it feet, "
                       "choose Gridfinity under Box settings, Base plate.")
            n.setWordWrap(True)
            n.setStyleSheet("QLabel{border-radius:5px;padding:8px 10px;background:#fdf1d8;color:%s;"
                            "border:1px solid #ecd197}" % C["warnInk"])
            self.lay.addWidget(n)
        self.preview = GFPreview(doc, self.h)
        self.preview.setToolTip("A preview of the bin. It updates as you change the settings below.")
        self.lay.addWidget(self.preview)
        info = QLabel(summary(doc, self.h))
        info.setObjectName("Hint")
        info.setWordWrap(True)
        self.lay.addWidget(info)
        for sec in gf_sections(doc, self.h, self._apply):
            self.lay.addWidget(sec)
        lab = QLineEdit(self.h.get("label", ""))
        lab.setPlaceholderText("Label, e.g. M3 screws")
        lab.setToolTip("Shown on the plan and in the print list, to say what goes in the bin")
        lab.editingFinished.connect(lambda: self.h.update(label=lab.text().strip()))
        self.lay.addWidget(lab)
        row = QHBoxLayout()
        add = QPushButton(icon("plus"), " Add to box")
        add.setObjectName("Primary")
        add.setToolTip("Drop this bin into the first free spot in the box. You can drag it from there.")
        add.clicked.connect(lambda: self.addWanted.emit(lib_entry(self._final(name, lab))))
        save = QPushButton(" Save to my holders")
        save.setToolTip("Keep this design under My holders, to drag in as many as you like")
        save.clicked.connect(lambda: self.saveWanted.emit(lib_entry(self._final(name, lab))))
        row.addWidget(add)
        row.addWidget(save)
        w = QWidget()
        w.setLayout(row)
        self.lay.addWidget(w)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close the designer without adding the bin")
        cancel.clicked.connect(self.cancelled.emit)
        self.lay.addWidget(cancel)
        self.lay.addStretch(1)

    def _final(self, name, lab):
        self.h["name"] = name.text().strip() or "Gridfinity bin"
        self.h["label"] = lab.text().strip()
        e = copy.deepcopy(self.h)
        return e
