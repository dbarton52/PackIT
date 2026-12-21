"""The panel on the right: the selected holder's settings, the box and plate
summary when nothing is selected, or the corner list while editing the footprint."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import model as M
from .. import poly as PL
from .theme import C, CAT_COLORS, app_font, icon
from .widgets import LenEdit, Section, swap_scroll


class StackBar(QWidget):
    """Side view of what stands in the box: legs, plate, holder, tool, against the box height."""

    def __init__(self, st, H):
        super().__init__()
        self.st, self.H = st, H
        self.setFixedSize(60, 150)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        st, H = self.st, max(1.0, self.H)
        tot = max(st["total"], H) * 1.05
        hh = 146
        k = hh / tot
        y = hh + 2
        p.setPen(QPen(QColor(C["wall2"]), 1.5, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(6, y - H * k, 48, H * k))
        for key, col, alpha in (("riser", "#7d878d", 1), ("plate", C["plate"], 1), ("h", CAT_COLORS["drivers"], 1),
                                ("up", C["select"], .55)):
            v = st[key]
            if not v:
                continue
            c = QColor(col)
            c.setAlphaF(alpha)
            p.setPen(QPen(QColor(0, 0, 0, 50), .5))
            p.setBrush(c)
            p.drawRect(QRectF(18, y - v * k, 24, v * k))
            y -= v * k
        p.setPen(QPen(QColor(C["bad"] if st["total"] > H else C["wall2"]), 1.5))
        p.drawLine(QPointF(2, hh + 2 - H * k), QPointF(58, hh + 2 - H * k))


def shape_icon(pts):
    pm = QPixmap(92, 64)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pts = pts or PL.rounded_rect(0, 0, 40, 26, 3)
    p.setPen(QPen(QColor(C["wall2"]), 1))
    p.setBrush(QColor(C["plate"]))
    p.drawPolygon(QPolygonF([QPointF(x + 3, y + 3) for x, y in pts]))
    p.end()
    return QIcon(pm)


class Inspector(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("SideRight")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(312)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title = QLabel("")
        self.title.setObjectName("PanelTitle")
        outer.addWidget(self.title)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)

    # ------------------------------------------------------------ helpers
    def _body(self):
        body = QWidget()
        body.setObjectName("Side")
        body.setAttribute(Qt.WA_StyledBackground)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(14, 2, 14, 14)
        lay.setSpacing(2)
        return body, lay

    def _set(self, body, lay):
        lay.addStretch(1)
        swap_scroll(self.scroll, body)

    @staticmethod
    def _hint(text, obj="Hint"):
        l = QLabel(text)
        l.setObjectName(obj)
        l.setWordWrap(True)
        l.setTextFormat(Qt.RichText)
        return l

    @staticmethod
    def _kv(rows):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(4)
        for i, (k, v) in enumerate(rows):
            a = QLabel(k)
            a.setObjectName("Hint")
            b = QLabel(v)
            b.setWordWrap(True)
            g.addWidget(a, i, 0, Qt.AlignTop)
            g.addWidget(b, i, 1)
        g.setColumnStretch(1, 1)
        return w

    @staticmethod
    def _note(text, bad):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setTextFormat(Qt.RichText)
        l.setStyleSheet("QLabel{border-radius:5px;padding:8px 10px;%s}" % (
            "background:#fbe3e3;color:#8e1f23;border:1px solid #efb5b7" if bad else
            "background:#fdf1d8;color:%s;border:1px solid #ecd197" % C["warnInk"]))
        return l

    def _buttons(self, specs):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 8, 0, 0)
        g.setSpacing(6)
        for i, (ic, text, slot, obj) in enumerate(specs):
            b = QPushButton(icon(ic) if ic else icon("plus"), " " + text)
            if not ic:
                b.setIcon(icon("plus"))
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(slot)
            g.addWidget(b, i // 2, i % 2)
        return w

    # ------------------------------------------------------------ refresh
    def refresh(self):
        host = self.host
        if host.foot:
            return self._footprint()
        h = host.doc.find(host.sel) if host.sel is not None else None
        if h is not None:
            self.designer = None
        if getattr(self, "designer", None) is not None:
            return self._show_designer()
        if h is None:
            return self._summary()
        return self._holder(h)

    # ------------------------------------------------------------ the Gridfinity bin designer
    def open_designer(self):
        from .gfdesign import new_draft
        self.designer = new_draft()
        self.host.sel = None
        self.refresh()

    def close_designer(self):
        self.designer = None
        self.refresh()

    def _show_designer(self):
        from .gfdesign import GFDesigner
        self.title.setText("New Gridfinity bin")
        w = GFDesigner(self.host.doc, self.designer)
        w.addWanted.connect(self._designer_add)
        w.saveWanted.connect(self._designer_save)
        w.cancelled.connect(self.close_designer)
        swap_scroll(self.scroll, w)

    def _designer_add(self, e):
        self.designer = None
        self.host.auto_place(e)
        self.refresh()

    def _designer_save(self, e):
        self.designer = None
        self.host._custom_added(e)
        self.refresh()

    def _summary(self):
        doc = self.host.doc
        d, b, P = doc.d, doc.box, doc.plate
        lid = doc.surface == "lid"
        self.title.setText(doc.surface_name())
        body, lay = self._body()
        u = lambda v: M.with_unit(d, v)
        if doc.is_tray():
            self._tray(lay)
        sec = Section(b.get("name") or "Box", "sum-box")
        rows = [("Inside", "%s × %s × %s" % (M.to_units(d, b["W"]), M.to_units(d, b["D"]), u(b["H"])))]
        sx, sy = doc.slope()
        if abs(sx) > 1e-4 or abs(sy) > 1e-4:
            W2, D2 = doc.box_size("lid")
            rows.append(("At the rim", "%s × %s, sloped walls" % (M.to_units(d, W2), u(D2))))
        rows += [("Footprint", ("Custom, %d corners" % len(b["shape"])) if b.get("shape") else
                  "Rectangle, %s corners" % u(b["r"])),
                 ("Lid depth", u(b["lid"]) if b["lid"] else "No lid organiser"),
                 ("Trays", "%d lift-out" % len(d["trays"]) if d["trays"] else "None")]
        sec.add(None, self._kv(rows))
        sec.add(None, self._buttons([("foot", "Edit footprint", lambda: self.host.set_foot(True), None),
                                     ("box", "Box settings…", lambda: self.host.command("box"), None)]))
        lay.addWidget(sec)
        sec = Section("Base plate", "sum-plate")
        pw, pd = doc.plate_size()
        rows = [("Plate", "None, holders sit loose" if P["mount"] == "loose" else
                 "%s × %s × %s" % (M.to_units(d, pw), M.to_units(d, pd), u(M.GF_PLATE_H if doc.gf_on() else P["t"]))),
                ("Holders", dict(M.MOUNTS)[P["mount"]])]
        if doc.grid_on():
            rows.append(("Peg spacing", u(P["grid"])))
        if doc.gf_on():
            full, part = doc.gf_counts()
            rows.append(("Cells", "%d whole" % full + (", %d partial" % part if part else "")))
        if P["clips"]:
            rows.append(("Clips", "%d joining touching holders" % len(doc.clips())))
        if P["mount"] != "loose":
            nx, ny, _, _ = doc.tiles()
            ub = M.usable_bed(P["bed"])
            rows.append(("Tiles", "%d, each within %s × %s" % (nx * ny, M.to_units(d, ub["x"] - M.BED_MARGIN),
                                                                u(ub["y"] - M.BED_MARGIN))))
            if nx * ny > 1:
                tw, td = doc.largest_tile()
                rows.append(("Largest tile", "about %s × %s" % (M.to_units(d, tw), u(td))))
        if not lid and P["riser"] and P["mount"] not in ("loose", "gridfinity"):
            rows.append(("Raised on legs", u(P["riser"])))
        hs = doc.holders()
        area = sum(doc.rect(h)[2] * doc.rect(h)[3] for h in hs)
        rows.append(("Covered", "%d%%" % round(100 * area / max(1.0, doc.plate_area()))))
        sec.add(None, self._kv(rows))
        if doc.grid_on():
            sec.note("Each holder has sockets underneath that drop onto the plate's pegs. Where two holders "
                     "touch, a small clip sits flush in a slot across the seam and locks them together.")
        if doc.gf_on():
            sec.note("Any Gridfinity bin drops into the 42 mm cells. Holders from the list get Gridfinity feet and "
                     "round up to whole cells. Warmer cells are partial: use the sized-to-fit Gridfinity bin there.")
        lay.addWidget(sec)
        sec = Section("Holders here (%d)" % len(hs), "sum-list")
        if not hs:
            sec.note("Nothing here yet. Drag a holder from the left, or double-click one to drop it in "
                     "the first free spot.")
        for h in hs:
            x, y, w, dd = doc.rect(h)
            bad = not doc.fits(h)
            over = doc.height_over(h) > 0
            bt = QPushButton("%s%s    %s×%s" % (h["name"], "  · won't fit" if bad else "  · hits lid" if over else "",
                                                M.to_units(d, w), M.to_units(d, dd)))
            bt.setToolTip("Select this holder to change it")
            bt.setStyleSheet("QPushButton{text-align:left;border:0;background:transparent;padding:3px 4px;%s}"
                             "QPushButton:hover{background:#ffffff}" % (
                                 "color:%s;" % C["bad"] if bad else "color:%s;" % C["warnInk"] if over else ""))
            bt.setCursor(Qt.PointingHandCursor)
            bt.clicked.connect(lambda _=False, i=h["id"]: self.host.select(i))
            sec.add(None, bt)
        lay.addWidget(sec)
        self._set(body, lay)

    def _holder(self, h):
        host, doc = self.host, self.host.doc
        d, P = doc.d, doc.plate
        self.title.setText("Holder")
        body, lay = self._body()
        hid = h["id"]

        def change(fn, check=False):
            def apply():
                fn(doc.find(hid))
            host.mutate(apply)
            hh = doc.find(hid)
            if check and hh is not None and not doc.fits(hh):
                host.say("%s now overlaps something or runs past the plate. It's outlined in red." % hh["name"], True)

        name = QLineEdit(h["name"])
        name.setStyleSheet("font-size:12pt;font-weight:600;padding:4px 6px")
        name.setToolTip("The holder's name, shown in the list and the print files. Press Enter to keep it.")
        name.editingFinished.connect(lambda: name.text().strip() and name.text().strip() != h["name"] and
                                     change(lambda x, t=name.text().strip(): x.update(name=t)))
        lay.addWidget(name)
        dm = doc.dims(h)
        x, y, w, dd = doc.rect(h)
        kind = M.GEO_NAMES.get(h["geo"], "Holder") if h["geo"] == "outline" else (
            M.LIB[h["key"]]["name"] if h["key"] in M.LIB else M.GEO_NAMES.get(h["geo"], "Holder"))
        k = "%s · %s × %s" % (kind, M.to_units(d, w), M.with_unit(d, dd))
        if doc.grid_on() and P["roundGrid"]:
            g = P["grid"]
            k += " · %d×%d squares" % (round((w + .5) / g), round((dd + .5) / g))
        elif doc.gf_on():
            cells = doc.gf_cover(doc.rect(h))
            if h["p"].get("fit"):
                k += " · sized to fit, %d cell%s" % (len(cells), "" if len(cells) == 1 else "s")
            elif cells:
                k += " · %d×%d cells" % (round((w + .5) / M.GF), round((dd + .5) / M.GF))
        lay.addWidget(self._hint(k))
        if not doc.fits(h):
            lay.addWidget(self._note("This holder doesn't fit where it is. Move it, or make it smaller below.", True))
        tip = doc.tip_risk(h)
        if tip > 3.0:
            lay.addWidget(self._note("Tools stand %.0f times higher than their holes are deep, so they may tip over "
                                     "or fall out when the box moves. Make the holder taller, or lay them flat." %
                                     tip, False))
        over = doc.height_over(h)
        if over > 0:
            lay.addWidget(self._note("Tools stand <b>%s</b> above the %s, so the lid won't close. Lower the holder, "
                                     "shorten what sticks up, or lay the tool flat." %
                                     (M.with_unit(d, over), "lid" if doc.surface == "lid" else "rim"), False))

        sp = doc.split_plan(h)
        if sp is not None:
            ub = M.usable_bed(P["bed"])
            bed = "%s × %s" % (M.to_units(d, ub["x"]), M.with_unit(d, ub["y"]))
            who = "where you chose" if sp.get("manual") else "along the dashed lines"
            if sp["ok"]:
                lay.addWidget(self._note("Bigger than your %s print bed, so it prints in <b>%d pieces</b>, cut %s. "
                                         "Clips across each cut hold them together." % (bed, sp["n"], who), False))
            elif not P.get("splitBig", True):
                lay.addWidget(self._note("Too big for your %s print bed. Turn on <b>Split holders bigger than the "
                                         "bed</b> in Box settings, or make it smaller." % bed, True))
            elif sp.get("manual"):
                lay.addWidget(self._note("A piece is too big for your %s print bed with the cuts you chose. Press "
                                         "<b>Choose where it's cut…</b> to move them or add one." % bed, True))
            else:
                lay.addWidget(self._note("Too big for your %s print bed even in pieces. Make it smaller." % bed, True))
            if P.get("splitBig", True):
                pc = QPushButton("Choose where it's cut…")
                pc.setToolTip("See the pieces this holder prints in, and drag the cuts where you want them, add or "
                              "take one away, or split it into pieces of the same size")
                pc.clicked.connect(lambda: host.split_holder(hid))
                lay.addWidget(pc)
        sec = Section("Position", "h-pos")
        for label, key in (("From left", "x"), ("From back", "y")):
            le = LenEdit(doc, h[key])
            le.committed.connect(lambda v, key=key: self._len(v, lambda x, v=v: x.update({key: v}), True, change))
            sec.add(label, le)
        if P["clips"]:
            n = sum(1 for c in doc.clips() if hid in (c["a"], c["b"]))
            sec.note(("%d clip%s join this holder to its neighbours." % (n, "" if n == 1 else "s")) if n else
                     "No neighbours touching, so no clips.")
        lay.addWidget(sec)

        if h["geo"] == "gfbin":
            from .gfdesign import gf_sections, summary
            lay.addWidget(self._hint(summary(doc, h)))
            for gsec in gf_sections(doc, h, lambda fn: change(fn, True)):
                lay.addWidget(gsec)
        spec = M.PSPEC.get(h["geo"], [])
        sec = Section("Shape" if h["geo"] == "outline" else "Layout", "h-layout")
        graded = bool(M.graded(h["geo"], h["p"]))
        if h["geo"] in M.GRADED_GEOS:
            self._sizes(sec, h, change)
        for key, label, unit, lo, hi, integer in spec:
            if graded and key in ("cols", "dia", "pitch", "af", "count", "slotW"):
                continue
            if unit == "mm":
                le = LenEdit(doc, h["p"].get(key))
                le.committed.connect(lambda v, key=key, lo=lo, hi=hi: self._len(
                    v, lambda x, v=v: x["p"].update({key: max(lo, min(hi, v))}), True, change))
            else:
                le = LenEdit(doc, h["p"].get(key), unit=unit, integer=True)
                le.committed.connect(lambda v, key=key, lo=lo, hi=hi: self._int(
                    v, lambda x, v=v: x["p"].update({key: max(lo, min(hi, int(v)))}), change))
            sec.add(label, le)
        if h["geo"] == "tray":
            sec.note("Traced from a photo: %d pocket%s. Pocket depth per tool:" % (
                len(h["p"]["tools"]), "" if len(h["p"]["tools"]) == 1 else "s"))
            for i, t in enumerate(h["p"]["tools"]):
                le = LenEdit(doc, t.get("depth", 12.0))
                le.setToolTip("How deep the pocket for %s is. About 60%% of the tool's thickness holds it well." %
                              t.get("name", "this tool"))

                def set_depth(x, v, i=i):
                    x["p"]["tools"][i]["depth"] = round(max(2.0, min(80.0, v)), 2)
                    x["h"] = round(max(t2["depth"] for t2 in x["p"]["tools"]) + x["p"].get("floor", 3.0), 2)
                le.committed.connect(lambda v, set_depth=set_depth: self._len(
                    v, lambda x, v=v: set_depth(x, v), False, change))
                sec.add(t.get("name", "Tool %d" % (i + 1))[:22], le)
            cb = QCheckBox("Finger notches")
            cb.setToolTip("A round scoop beside each pocket so you can get a finger under the tool")
            cb.setChecked(bool(h["p"].get("notches", True)))
            cb.toggled.connect(lambda on: change(lambda x: x["p"].update(notches=on)))
            sec.add(None, cb)
        if h["geo"] == "shaped":
            from .. import shaped
            from ..solids import FLOOR, socket_floor
            names = [(h["p"].get("shapes") or {}).get(t["ref"], {}).get("name") or "a tool"
                     for t in h["p"].get("tools") or []]
            sec.note("Pockets shaped to the underside of %s." % (", ".join(names) if names else "no tools yet"))
            arr = QPushButton("Arrange tools and pockets…")
            arr.setObjectName("Primary")
            arr.setToolTip("Add or remove tools, move and turn them, and set how deep each sinks in and how much "
                           "finger room it gets")
            arr.clicked.connect(lambda: host.edit_shaped(h["id"]))
            sec.add(None, arr)
            from ..bins import tooltray as TT
            pd, pb = shaped.pseudo(h["p"])
            cords = [TT.cord(pd, t)["cord"] for t in pb["tools"] if TT.shape(pd, t["ref"])]
            cb_ = QPushButton("Power cord…" if not any(c != "none" for c in cords) else
                              "Power cord: %s…" % dict(TT.CORD_MODES)[next(c for c in cords if c != "none")].lower())
            cb_.setToolTip("Say where the tool's power cord comes out, where the cord should go (wrapped round the "
                           "tool, its own well, or a shared bay) and how big that space is")
            cb_.clicked.connect(lambda: host.cord_shaped(h["id"]))
            sec.add(None, cb_)
            fl = socket_floor(doc) if doc.grid_on() else FLOOR
            rim = QCheckBox("Rim tall enough to stack on top")
            rim.setToolTip("Raises a rim round the holder past the tallest tool, so another holder or bin can sit "
                           "on top. On a Gridfinity plate the rim has a stacking lip.")
            rim.setChecked(shaped.stacks(h["p"]))

            def set_rim(on, fl=fl):
                def go(x):
                    x["p"].setdefault("tray", {})["holderWalls"] = "stack" if on else "flush"
                    x["h"] = shaped.needed_height(x["p"], fl, doc.gf_on())
                    x["up"] = round(shaped.stick_up(x["p"]), 1)
                change(go, True)
            rim.toggled.connect(set_rim)
            sec.add(None, rim)
            if shaped.stacks(h["p"]):
                dm = doc.dims(h)
                rd, rb = shaped.printed(h["p"], dm["uw"], dm["ud"])

                def set_tray(**kw):
                    change(lambda x: x["p"].setdefault("tray", {}).update(kw), True)
                rt = LenEdit(doc, TT.settings(rb).get("rimT"), placeholder_mm=round(TT.rim_thickness(rd, rb), 1))
                rt.setToolTip(TT.RIM_T_TIP)
                rt.committed.connect(lambda v: set_tray(rimT=v or None))
                sec.add("Rim thickness", rt)
                rb_ = QCheckBox("Ribs inside the rim")
                rb_.setToolTip(TT.RIBS_TIP)
                rb_.setChecked(TT.settings(rb).get("ribs") is not False)
                rb_.toggled.connect(lambda on: set_tray(ribs=bool(on)))
                sec.add(None, rb_)
                if TT.ribs_text(rd, rb):
                    sec.note(TT.ribs_text(rd, rb))
            need = shaped.needed_height(h["p"], fl, doc.gf_on())
            if float(h["h"]) < need - 0.05:
                sec.note("The deepest pocket needs the holder %s tall; at this height the pockets are cut "
                         "shallower." % M.with_unit(d, need), True)
            for msg in shaped.problems(h["p"]):
                sec.note(msg, True)
        if h["geo"] == "outline":
            sec.note("Traced from %s. Trace the tool again to change the outline." % (h["p"].get("src") or "a photo"))
            cb = QCheckBox("Finger notch to lift the tool out")
            cb.setChecked(bool(h["p"].get("notch", True)))
            cb.toggled.connect(lambda on: change(lambda x: x["p"].update(notch=on)))
            sec.add(None, cb)
        if h["geo"] == "cup":
            for key, text, tip in (("tab", "Label tab at the back", "A sloped shelf along the back of each "
                                    "compartment to write or stick a label on"),
                                   ("scoop", "Scoop at the front", "A curved front inside each compartment, so "
                                    "small screws slide out onto your fingers")):
                cb = QCheckBox(text)
                cb.setToolTip(tip)
                cb.setChecked(bool(h["p"].get(key)))
                cb.toggled.connect(lambda on, key=key: change(lambda x: x["p"].update({key: on})))
                sec.add(None, cb)
        if h["geo"] in M.THROUGH_GEOS:
            cb = QCheckBox("Tools drop through the plate")
            cb.setToolTip("Cuts matching holes in the base plate so long blades and handles can hang below")
            cb.setChecked(bool(h.get("through")))
            cb.toggled.connect(lambda on: change(lambda x: x.update(through=on)))
            sec.add(None, cb)
        if h["geo"] != "gfbin":
            lay.addWidget(sec)

        if h["geo"] in M.NOPRINT:
            lay.addWidget(self._hint(
                "Nothing is printed for this. Holders keep off it, so the space stays free." if h["geo"] == "keep"
                else ("The plate gets a recess underneath, so it sits flat over the bump."
                      if doc.blocks(h) is False else
                      "Too tall to hide under the plate, so holders keep off it.")))
            lay.addWidget(self._buttons([
                ("rotate", "Rotate", lambda: host.command("rotate"), None),
                ("dup", "Duplicate", lambda: host.command("dup"), None),
                ("del", "Delete", lambda: host.command("delete"), "Danger")]))
            self._set(body, lay)
            return
        sec = Section("Height", "h-height")
        if h["geo"] == "gfbin":
            sec.note("Set the height units and stacking lip under Size and height.")
        else:
            le = LenEdit(doc, h["h"])
            le.committed.connect(lambda v: self._len(v, lambda x, v=v: x.update(h=max(6.0, v)), False, change))
            sec.add("Holder height", le)
        le = LenEdit(doc, h["up"])
        le.committed.connect(lambda v: self._len(v, lambda x, v=v: x.update(up=max(0.0, v)), False, change))
        sec.add("Tool sticks up", le)
        st = doc.stack(h)
        H = doc.surface_height()
        row = QWidget()
        rh = QHBoxLayout(row)
        rh.setContentsMargins(0, 4, 0, 0)
        rh.addWidget(StackBar(st, H))
        rows = []
        if st["riser"]:
            rows.append(("Legs", M.to_units(d, st["riser"])))
        if st["plate"]:
            rows.append(("Plate", M.to_units(d, st["plate"])))
        rows += [("Holder", M.to_units(d, st["h"])), ("Tool above", M.to_units(d, st["up"])),
                 ("Total", "<b>%s</b>" % M.with_unit(d, st["total"])),
                 ("Lid depth" if doc.surface == "lid" else "Box height", M.with_unit(d, H))]
        rh.addWidget(self._kv(rows), 1)
        sec.add(None, row)
        lay.addWidget(sec)

        sec = Section("Label", "h-label")
        lab = QLineEdit(h.get("label", ""))
        lab.setPlaceholderText("None")
        lab.setToolTip("Engraved 0.6 mm deep along the holder's front edge")
        if h["geo"] in ("tubes", "cup", "gfbin"):
            lab.setToolTip("Shown on the plan only: this holder has no flat top to engrave")
        lab.editingFinished.connect(lambda: lab.text().strip() != h.get("label", "") and
                                    change(lambda x, t=lab.text().strip(): x.update(label=t)))
        sec.add("Engraved text", lab)
        lay.addWidget(sec)
        lay.addWidget(self._buttons([
            ("rotate", "Rotate", lambda: host.command("rotate"), None),
            ("dup", "Duplicate", lambda: host.command("dup"), None),
            ("plus", "Save to my holders", lambda: host.command("savepreset"), None),
            ("del", "Delete", lambda: host.command("delete"), "Danger")]))
        self._set(body, lay)

    def _tray(self, lay):
        """Settings of the lift-out tray being laid out."""
        host, doc = self.host, self.host.doc
        d, t = doc.d, doc.tray()
        u = lambda v: M.with_unit(d, v)
        key = t["key"]

        def change(fn):
            def apply():
                fn(doc.tray(key))
                doc._leg_cache.clear()
            host.mutate(apply)

        sec = Section("Lift-out tray", "tray")
        name = QLineEdit(t["name"])
        name.setToolTip("The tray's name, shown on its button above the plan and in the print list")
        name.editingFinished.connect(lambda: name.text().strip() and name.text().strip() != t["name"] and
                                     change(lambda x, v=name.text().strip(): x.update(name=v)))
        sec.add("Name", name)
        z = LenEdit(doc, t["z"])
        z.setToolTip("How high the underside of the tray sits above the box floor. The legs are cut to match.")
        low = doc.below(key)
        lowz = doc.surface_z(low)

        def set_z(v):
            if v is None or v == "bad":
                return self.host.say("Enter a height, for example 120 or 4 3/4 in.", True)
            if not (lowz + 20 <= v <= doc.box["H"] - 10):
                return self.host.say("The tray needs to sit between %s and %s above the floor." % (
                    u(lowz + 20), u(doc.box["H"] - 10)), True)
            change(lambda x, v=v: x.update(z=round(v, 2)))
            doc._rename_trays()
        z.committed.connect(set_z)
        sec.add("Height above floor", z)
        rim = LenEdit(doc, t["rim"])
        rim.setToolTip("Height of the wall round the tray's edge, above its floor")
        rim.committed.connect(lambda v: v not in (None, "bad") and change(lambda x, v=v: x.update(
            rim=max(3.0, min(80.0, v)))))
        sec.add("Rim height", rim)
        cb = QCheckBox("Handles on the left and right")
        cb.setToolTip("Raised tabs with a finger slot on the two short sides, to lift the tray out")
        cb.setChecked(bool(t.get("handles", True)))
        cb.toggled.connect(lambda on: change(lambda x: x.update(handles=on)))
        sec.add(None, cb)
        cb = QCheckBox("Stands on legs")
        cb.setToolTip("Posts down to the layer below hold the tray at its height. Turn off if it rests on a ledge "
                      "in the box.")
        cb.setChecked(bool(t.get("legs", True)))
        cb.toggled.connect(lambda on: change(lambda x: x.update(legs=on)))
        sec.add(None, cb)
        W, D = doc.box_size()
        T = doc.plate["t"]
        spots = doc.leg_spots(key) if t.get("legs", True) else []
        room = doc.surface_height()
        tops = T + t["rim"] + (24.0 if t.get("handles", True) else 0.0)
        rows = [("Outside", "%s × %s" % (M.to_units(d, W - 2 * doc.plate["clr"]), u(D - 2 * doc.plate["clr"]))),
                ("Room above", u(room))]
        if spots:
            rows.append(("Legs", "%d, %s long" % (len(spots), u(t["z"] - doc.base_z(low)))))
        g = doc.grow()
        if g[0] > 0.3 or g[1] > 0.3:
            rows.append(("Wider than floor", "%s each side" % u(max(g))))
        sec.add(None, self._kv(rows))
        if tops > room:
            sec.add(None, self._note("The rim%s reaches <b>%s</b> above the tray floor, past the %s of room. Lower "
                                     "the rim or raise the layer above." % (
                                         " and handles" if t.get("handles", True) else "", u(tops), u(room)), True))
        bad = [h for h in doc.holders(low) if not doc.fits(h, low)]
        if bad and spots:
            sec.add(None, self._note("%d holder%s on %s sit where the legs stand." % (
                len(bad), "" if len(bad) == 1 else "s", doc.surface_name(low)), True))
        sec.note("Grey squares on %s show where the legs stand. Holders there turn red." % doc.surface_name(low))

        def free():
            out = {}
            host.mutate(lambda: out.update(n=doc.free_leg_spots(key)))
            host.say("Legs moved to free spots." if not out["n"] else
                     "%d leg%s still sit on a holder below: make room near the edge." % (
                         out["n"], "" if out["n"] == 1 else "s"), bool(out["n"]))
        # one per row: side by side they're wider than the panel
        sec.add(None, self._buttons([("rotate", "Move legs to free spots", free, None)]))
        sec.add(None, self._buttons([("del", "Remove tray", lambda: host.command("deltray"), "Danger")]))
        lay.addWidget(sec)

    def _sizes(self, sec, h, change):
        """Graduated sizes: a set to start from, the size list, clearance, wall and size marks."""
        d, p, geo = self.host.doc.d, h["p"], h["geo"]
        combo = QComboBox()
        # long set names mustn't widen the panel past the window
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(12)
        combo.addItem("Same size for every %s" % ("slot" if geo == "slots" else "hole"), "")
        for st in M.SIZE_SETS:
            if st[2] == geo:
                combo.addItem(st[1], st[0])
        combo.addItem("My own sizes", "own")
        cur = ""
        if p.get("sizes"):
            cur = next((k for k, st in M.SETS.items() if st["geo"] == geo and M.set_sizes(k) == p["sizes"]), "own")
        combo.setCurrentIndex(max(0, combo.findData(cur)))
        combo.setToolTip("Pick a standard set to size each hole to its tool, or keep every hole the same size")

        def pick(i):
            k = combo.itemData(i)
            if k == cur:
                return
            if k == "":
                change(lambda x: x["p"].pop("sizes", None), True)
            elif k == "own":
                if not p.get("sizes"):
                    self.host.say("Type your sizes in the Sizes box, separated by commas, for example 10, 12, 13.")
                    self.refresh()
            else:
                st = M.SETS[k]

                def apply(x, k=k, st=st):
                    x["p"]["sizes"] = M.set_sizes(k)
                    x["p"]["clr"] = st["clr"]
                    x["p"].setdefault("gap", 4.0 if geo != "slots" else 5.0)
                    x["p"].setdefault("marks", True)
                change(apply, True)
        combo.currentIndexChanged.connect(pick)
        sec.add("Sizes from", combo)
        two = geo == "slots"
        le = QLineEdit(M.sizes_text(d, p))
        le.setPlaceholderText("Type sizes: 10, 12, 13")
        le.setToolTip(
            "One entry per %s, separated by commas, in %s (add in or mm to mix). Write mark=size to engrave a "
            "different mark, for example 10=17.8 for a 10 mm socket that is 17.8 mm across.%s" % (
                "slot" if two else "hole", "inches" if d["units"] == "in" else "millimetres",
                " For slots, give width x length, for example 8=4.5x16." if two else
                " Clearance is added to each size."))

        def typed():
            t = le.text().strip()
            try:
                new = M.parse_sizes(d, t, two)
            except ValueError as e:
                self.host.say(str(e) + " Use numbers separated by commas, for example 10, 12, 13.", True)
                return
            if new == (p.get("sizes") or []):
                return

            def apply(x, new=new):
                if new:
                    x["p"]["sizes"] = new
                    x["p"].setdefault("clr", 0.5)
                    x["p"].setdefault("gap", 4.0 if geo != "slots" else 5.0)
                    x["p"].setdefault("marks", True)
                else:
                    x["p"].pop("sizes", None)
            change(apply, True)
        le.editingFinished.connect(typed)
        sec.add("Sizes", le)
        if not p.get("sizes"):
            return
        c = LenEdit(self.host.doc, p.get("clr", 0.5))
        c.setToolTip("Added to every size so each tool drops in. About 0.3 mm for bits, 1 mm for sockets.")
        c.committed.connect(lambda v: self._len(v, lambda x, v=v: x["p"].update(clr=min(5.0, v)), True, change))
        sec.add("Clearance", c)
        g = LenEdit(self.host.doc, p.get("gap", 4.0))
        g.setToolTip("Plastic left between neighbouring %s" % ("slots" if two else "holes"))
        g.committed.connect(lambda v: self._len(v, lambda x, v=v: x["p"].update(gap=max(1.0, min(40.0, v))),
                                                True, change))
        sec.add("Wall between", g)
        cb = QCheckBox("Engrave each size")
        cb.setToolTip("Engraves each mark in a strip in front of its %s, so you can see where every tool goes" %
                      ("slot" if two else "hole"))
        cb.setChecked(bool(p.get("marks")))
        cb.toggled.connect(lambda on: change(lambda x: x["p"].update(marks=on), True))
        sec.add(None, cb)

    def _len(self, v, setter, check, change):
        if v is None or v == "bad" or v < 0:
            self.host.say("Enter a number, for example 30 or 1 1/4 in.", True)
            self.refresh()
            return
        change(setter, check)

    def _int(self, v, setter, change):
        if v is None or v == "bad":
            self.host.say("Enter a whole number.", True)
            self.refresh()
            return
        change(setter, True)

    def _footprint(self):
        host, doc = self.host, self.host.doc
        d, b = doc.d, doc.box
        self.title.setText("Box footprint")
        body, lay = self._body()
        sec = Section("Start from a shape", "f-presets")
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        for i, (name, fn) in enumerate(M.FOOT_PRESETS):
            bt = QToolButton()
            bt.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            bt.setText(name)
            bt.setFixedSize(132, 64)
            bt.setStyleSheet("QToolButton{background:#ffffff;border:1px solid %s;border-radius:5px;padding:4px}"
                             "QToolButton:hover{border-color:%s}" % (C["line"], C["accent"]))
            bt.setIcon(shape_icon(fn(40, 26)))
            bt.setIconSize(QSize(46, 32))
            bt.clicked.connect(lambda _=False, fn=fn: host.apply_foot_preset(fn))
            g.addWidget(bt, i // 2, i % 2)
        sec.add(None, grid)
        lay.addWidget(sec)
        sec = Section("Corners, measured inside the box", "f-corners")
        pts = doc.edit_points()
        sel = host.plate.foot_sel
        tbl = QWidget()
        tg = QGridLayout(tbl)
        tg.setContentsMargins(0, 0, 0, 0)
        tg.setHorizontalSpacing(6)
        tg.setVerticalSpacing(4)
        for j, t in enumerate(("", "From left", "From back")):
            l = QLabel(t)
            l.setObjectName("Hint")
            tg.addWidget(l, 0, j)
        for i, (x, y) in enumerate(pts):
            l = QLabel("Corner %d" % (i + 1))
            if sel == i:
                l.setStyleSheet("font-weight:600;color:%s" % C["accentHi"])
            tg.addWidget(l, i + 1, 0)
            for j, v in ((1, x), (2, y)):
                le = LenEdit(doc, v)
                le.committed.connect(lambda val, i=i, j=j: host.set_corner(i, j - 1, val))
                tg.addWidget(le, i + 1, j)
            x_ = QToolButton()
            x_.setIcon(icon("x", C["ink3"]))
            x_.setToolTip("Remove this corner")
            x_.setEnabled(len(pts) > 3)
            x_.clicked.connect(lambda _=False, i=i: host.remove_corner(i))
            tg.addWidget(x_, i + 1, 3)
        sec.add(None, tbl)
        sec.note("From the left wall, then from the back wall, in %s. %s" % (
            "inches" if d["units"] == "in" else "mm",
            "Corners are sharp on custom shapes; the plate keeps its gap to every wall." if b.get("shape") else
            "Rectangles use the %s corner radius from Box settings." % M.with_unit(d, b["r"])))
        sec.note("Drag a corner on the plan to move it. Double-click an edge to add a corner. Select a corner "
                 "and press Delete to remove it. Hold Shift to keep an edge square.")
        sec.note("The lid uses the same footprint. Holders that no longer fit turn red so you can move them.")
        lay.addWidget(sec)
        done = QPushButton("Done")
        done.setObjectName("Primary")
        done.clicked.connect(lambda: host.set_foot(False))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(done)
        lay.addLayout(row)
        self._set(body, lay)
