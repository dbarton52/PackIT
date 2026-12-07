"""The properties panel on the right: the selected bin's settings, or the
drawer and level settings when nothing is selected."""

from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import model as M
from .. import subdiv as SD
from .. import tooltray as TT
from .theme import C, KIND_COLORS, icon, app_font
from .widgets import LenEdit, Section, Seg, ScoopPicker, swap_scroll


class SectionPreview(QWidget):
    """Front cross-section of a bin: walls, rim, post, lid, magnets."""

    def __init__(self, doc, b):
        super().__init__()
        self.doc, self.b = doc, b
        self.setFixedHeight(150)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(C["line"]), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        doc, b = self.doc, self.b
        H, W = doc.bin_height(b), b["w"]
        gf = b["kind"] == "gf"
        base = M.GF_PLATE_H if gf else 0
        Wv = self.width()
        sc = min((Wv - 60) / W, 105 / (H + base + 14))
        ox, oy = (Wv - W * sc) / 2, 128
        X = lambda v: ox + v * sc
        Y = lambda v: oy - (v + base) * sc
        col = QColor(KIND_COLORS.get(b["kind"], "#f1ebde"))
        stroke = QPen(QColor("#55636a"), 1)
        p.setPen(QPen(QColor("#c3ccd1"), 1))
        p.drawLine(QPointF(10, oy + .5), QPointF(Wv - 10, oy + .5))
        if gf:
            p.setPen(QPen(QColor("#7f8a8f"), 1))
            p.setBrush(QColor("#c3cbcf"))
            p.drawRect(QRectF(X(-.25), oy - base * sc, (W + .5) * sc, base * sc))
        p.setPen(stroke)
        p.setBrush(col)
        k = b["kind"]
        if k in ("filler", "tool", "imported"):
            p.drawRect(QRectF(X(0), Y(H), W * sc, H * sc))
            if k == "tool":
                p.setBrush(QColor("#ffffff"))
                m = b.get("model") or {}
                depth = m.get("depth") or H * 0.6
                p.drawRoundedRect(QRectF(X(W * .15), Y(H), W * .7 * sc, min(depth, H - doc.floor(b)) * sc), 4, 4)
        else:
            wl, fl = doc.wall(b), doc.floor(b)
            rim = 3.2 if b["stacking"] else wl
            ft, fh = (1.45, 2.5) if (b["stacking"] and not gf) else (0, 0)
            pts = [(ft, 0), (W - ft, 0), (W - ft, fh), (W, fh), (W, H), (W - wl, H), (W - wl, H - 4),
                   (W - rim, H - 4 - (rim - wl)), (W - rim, fl), (rim, fl), (rim, H - 4 - (rim - wl)), (wl, H - 4),
                   (wl, H), (0, H), (0, fh), (ft, fh)]
            p.drawPolygon(QPolygonF([QPointF(X(a), Y(c)) for a, c in pts]))
            nx = (b["subX"] if b["divAxis"] == "y" else 1) if k == "removable" else b["subX"]
            dp = QPen(stroke)
            if k == "removable":
                dp.setStyle(Qt.DashLine)
            p.setPen(dp)
            for i in range(1, max(1, nx)):
                xx = W * i / nx
                p.drawRect(QRectF(X(xx - doc.div_t(b) / 2), Y(H - 5), max(1, doc.div_t(b) * sc), (H - 5 - fl) * sc))
            p.setPen(stroke)
            if M.Doc.has_post(b):
                p.drawRect(QRectF(X(W / 2 - 8), Y(H - 2), 16 * sc, (H - 2 - fl) * sc))
                p.drawPolygon(QPolygonF([QPointF(X(W / 2 - 6), Y(H - 2)), QPointF(X(W / 2 - 4.5), Y(H + 9.9)),
                                         QPointF(X(W / 2 + 4.5), Y(H + 9.9)), QPointF(X(W / 2 + 6), Y(H - 2))]))
            if b["lid"]:
                p.setBrush(QColor("#ffffff"))
                p.setPen(QPen(QColor("#55636a"), 1, Qt.DashLine))
                p.drawRect(QRectF(X(1.5), Y(H + 3.2), (W - 3) * sc, 1.6 * sc))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#6f7a80"))
            if b["cornerMag"]:
                for mx in (7, W - 7):
                    p.drawRect(QRectF(X(mx - 3.25), Y(2.4), 6.5 * sc, 2.4 * sc))
        p.setPen(QColor(C["ink2"]))
        p.setFont(app_font(8))
        t = M.with_unit(doc.d, H)
        p.drawText(QRectF(min(X(W) + 4, Wv - 56), Y(H / 2) - 8, 54, 16), Qt.AlignLeft | Qt.AlignVCenter, t)
        p.setPen(QColor(C["ink3"]))
        p.drawText(QRectF(0, self.height() - 18, Wv, 14), Qt.AlignCenter,
                   "front section · %s wide" % M.with_unit(doc.d, W))


class Inspector(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("SideRight")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(348)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title = QLabel("Properties")
        self.title.setObjectName("PanelTitle")
        outer.addWidget(self.title)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)

    # -------------------------------------------------------------- helpers
    @property
    def doc(self):
        return self.host.doc

    def _set_bed(self, k, v):
        """The printer bed is one for the whole project: the app window passes it on to every container."""
        d = self.doc.d
        self.host.mutate(lambda: d["bed"].update({k: v}))
        app = getattr(self.host, "host", None)
        if app is not None and hasattr(app, "set_printer_bed"):
            app.set_printer_bed(d["bed"])

    def _len(self, sec, label, mm, fn, ph=None, unit=None, integer=False):
        e = LenEdit(self.doc, mm, ph, unit=unit, integer=integer)

        def go(v):
            if v == "bad":
                self.host.say("That isn't a number I can read. Try 120, 4 3/4 or 4.75in.", True)
                self.refresh()
                return
            fn(v)
        e.committed.connect(go)
        sec.add(label, e)
        return e

    def _check(self, sec, text, on, fn, enabled=True):
        c = QCheckBox(text)
        c.setChecked(bool(on))
        c.setEnabled(enabled)
        c.toggled.connect(fn)
        sec.add(None, c)
        return c

    def _combo(self, sec, label, items, cur, fn):
        cb = QComboBox()
        cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        cb.setMinimumContentsLength(8)
        for v, t in items:
            cb.addItem(t, v)
        i = cb.findData(cur)
        cb.setCurrentIndex(max(0, i))
        cb.currentIndexChanged.connect(lambda _i: fn(cb.currentData()))
        sec.add(label, cb)
        return cb

    def _plan_meta(self, b):
        """What the solid builder will actually do with this bin (notes, post kept or not)."""
        try:
            from .. import geometry as G
            from ..bingen import plans
            _, spec = G.bin_spec(self.doc, b, self.doc.bin_height(b))
            return plans.bin_plan(spec)[1]
        except Exception:
            return None

    def _gf_size(self, b, key, n):
        """A Gridfinity bin's width or depth, typed in whole 42 mm units."""
        if n is None:
            return self.refresh()
        if n > 30:
            self.host.say("Width and depth are in 42 mm Gridfinity units: type 3 for a bin 3 units across.", True)
            return self.refresh()
        doc = self.doc
        self._edit_bin(b, lambda x: SD.resize(doc, x, **{key: max(1, n) * M.GF - M.GFGAP}))

    def _edit_bin(self, b, fn, msg=None):
        """Change a bin; refuse (and roll back) if it would no longer fit."""
        bid = b["id"]

        def apply():
            fn(self.doc.find(bid))
        self.host.mutate_checked(bid, apply, msg)

    # -------------------------------------------------------------- build
    def refresh(self):
        # keep keyboard focus on the same field across the rebuild, so Tab keeps working
        focus_i = None
        old = self.scroll.widget()
        fw = self.focusWidget() if old is not None else None
        if fw is not None and old.isAncestorOf(fw):
            fields = [w for w in old.findChildren(QWidget) if w.focusPolicy() & Qt.TabFocus and w.isVisible()]
            if fw in fields:
                focus_i = fields.index(fw)
        body = QWidget()
        body.setObjectName("Side")
        body.setAttribute(Qt.WA_StyledBackground)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(12, 0, 12, 16)
        self.lay.setSpacing(0)
        b = self.doc.find(self.host.sel) if self.host.sel is not None else None
        if b is None:
            self.title.setText("Drawer and level settings")
            self._drawer_panel()
        else:
            self.title.setText("Bin properties")
            self._bin_panel(b)
        self.lay.addStretch(1)
        swap_scroll(self.scroll, body)
        if focus_i is not None:
            fields = [w for w in body.findChildren(QWidget) if w.focusPolicy() & Qt.TabFocus and not w.isHidden()]
            if focus_i < len(fields):
                fields[focus_i].setFocus(Qt.OtherFocusReason)
                if isinstance(fields[focus_i], QLineEdit):
                    fields[focus_i].selectAll()

    def _bin_panel(self, b):
        doc, d = self.doc, self.doc.d
        k = b["kind"]
        gf, filler, tool, imp = k == "gf", k == "filler", k == "tool", k == "imported"
        head = QHBoxLayout()
        sw = QFrame()
        sw.setFixedSize(4, 34)
        sw.setStyleSheet("background:%s;border:0;border-radius:2px" % QColor(KIND_COLORS.get(k)).darker(135).name())
        head.addWidget(sw, 0, Qt.AlignTop)
        col = QVBoxLayout()
        t = QLabel(b.get("label") or ("Filler block" if filler else "Untitled bin"))
        t.setStyleSheet("font-size:11.5pt;font-weight:600")
        col.addWidget(t)
        s = QLabel("%s · %s · %s, %s %s from front-left" % (M.KINDS[k], doc.level()["name"], M.to_units(d, b["x"]),
                                                            M.to_units(d, b["y"]), M.unit_label(d)))
        s.setObjectName("Hint")
        s.setWordWrap(True)
        col.addWidget(s)
        head.addLayout(col, 1)
        w = QWidget()
        w.setLayout(head)
        self.lay.addWidget(w)
        self.lay.addSpacing(6)
        self.lay.addWidget(SectionPreview(doc, b))

        # size
        sec = Section("Size")
        if gf:
            u, v = M.Doc.gf_units(b)
            row = QWidget()
            g = QGridLayout(row)
            g.setContentsMargins(0, 0, 0, 0)
            for i, (lab, val, fn) in enumerate((
                    ("Width", u, lambda n: self._gf_size(b, "w", n)),
                    ("Depth", v, lambda n: self._gf_size(b, "d", n)),
                    ("Height", int(doc.bin_height(b) // 7), lambda n: self._edit_bin(b, lambda x: x.update(h=max(2, n) * 7 if n else None))))):
                l = QLabel(lab)
                l.setObjectName("Hint")
                e = LenEdit(doc, val, unit="u" if i < 2 else "× 7", integer=True)
                if i == 2 and b.get("tools"):
                    e.setEnabled(False)
                    e.setToolTip("A tool tray's height follows its tools and wall setting")
                e.committed.connect(lambda n, fn=fn: fn(n) if n != "bad" else None)
                g.addWidget(l, 0, i)
                g.addWidget(e, 1, i)
            sec.add(None, row)
            sec.note("%s × %s %s, standing in a baseplate" % (M.dims(d, b["w"], b["d"]), M.to_units(d, doc.bin_height(b)),
                                                             M.unit_label(d)))
        else:
            row = QWidget()
            g = QGridLayout(row)
            g.setContentsMargins(0, 0, 0, 0)
            fixed_size = imp
            for i, (lab, val, ph, key) in enumerate((("Width", b["w"], None, "w"), ("Depth", b["d"], None, "d"),
                                                      ("Height", b.get("h"), doc.bin_height(b), "h"))):
                l = QLabel(lab)
                l.setObjectName("Hint")
                e = LenEdit(doc, val, ph)
                e.setEnabled(not (fixed_size and key != "h") and not (key == "h" and b.get("tools")))

                def commit(v, key=key):
                    if v == "bad":
                        self.host.say("That isn't a number I can read. Try 120, 4 3/4 or 4.75in.", True)
                        return self.refresh()
                    if key in ("w", "d") and (v is None or v < 10):
                        return self.refresh()
                    if key in ("w", "d"):
                        self._edit_bin(b, lambda x: SD.resize(doc, x, **{key: v}))
                    else:
                        self._edit_bin(b, lambda x: x.update({key: v}))
                e.committed.connect(commit)
                g.addWidget(l, 0, i)
                g.addWidget(e, 1, i)
            sec.add(None, row)
            if not b.get("h") and not filler:
                sec.note("Height follows %s: %s. Type a height to override it." % (
                    doc.level()["name"].lower() if len(d["levels"]) > 1 else "the drawer", M.with_unit(d, doc.level_height(doc.cur))))
            if d["units"] == "in":
                sec.note("Type 2 3/8, 2.375 or 60mm.")
        self.lay.addWidget(sec)

        if tool or imp:
            self._model_section(b)
        if filler:
            sec = Section("Filler block")
            sec.note("A solid spacer that keeps the bins around it from sliding. Spacers narrower than %s are left out."
                     % M.with_unit(d, M.MINSPACER))
            self.lay.addWidget(sec)
        tray = TT.is_tray(b) and k in ("gf", "fixed", "fill")
        if tray:
            self._tray_section(b)
            self._magnet_section(b)
            self._walls_section(b)
        elif not (filler or imp):
            if not tool:
                self._inside_section(b)
                self._stack_section(b)
                self._magnet_section(b)
                self._scoop_section(b)
                self._label_section(b)
            self._walls_section(b)
        if tool:
            self._label_section(b)

        acts = QWidget()
        al = QGridLayout(acts)
        al.setContentsMargins(0, 10, 0, 0)
        al.setSpacing(6)
        btns = [("Duplicate", "dup"), ("Rotate 90°", "rotate"), ("Save as custom size", "savepreset"),
                ("Apply to all %s" % M.dims(d, b["w"], b["d"]), "applysame"), ("Delete", "delete")]
        for i, (txt, cmd) in enumerate(btns):
            pb = QPushButton(txt)
            if cmd == "delete":
                pb.setObjectName("Danger")
            pb.clicked.connect(lambda _=False, c=cmd: self.host.command(c))
            al.addWidget(pb, i // 2, i % 2)
        self.lay.addWidget(acts)

    def _tray_section(self, b):
        doc, d = self.doc, self.doc.d
        sec = Section("Tool pockets", key="tray")
        tools = b.get("tools") or []
        names = []
        for t in tools:
            sh = TT.shape(doc, t["ref"])
            names.append(sh.get("name") if sh else "missing tool")
        if tools:
            sec.note("%d tool%s: %s" % (len(tools), "" if len(tools) == 1 else "s", ", ".join(names[:6]) +
                                        ("…" if len(names) > 6 else "")))
        else:
            sec.note("No tools yet.")
        try:
            n = TT.numbers(doc, b)
            st = TT.settings(b)
            sec.note("Walls %s, insert surface %s. %s" % (
                M.with_unit(d, n["H"]), M.with_unit(d, n["insert"]),
                "Another bin can stack on top." if n["stacking"] else "Tools stick up; nothing stacks on it."))
            for m, _ in TT.problems(doc, b)[:4]:
                sec.note(m, True)
        except Exception as e:
            sec.note(str(e), True)
        ed = QPushButton(icon("walls"), " Place and set up tools…")
        ed.setObjectName("Primary")
        ed.clicked.connect(lambda: self.host.open_tray_editor(b["id"]))
        sec.add(None, ed)
        try:
            small = TT.smaller_fit(doc, b) if tools else None
        except Exception:
            small = None
        if small:
            if b["kind"] == "gf":
                u, v = (round((x + M.GFGAP) / M.GF) for x in small)
                size = "%d × %d units" % (u, v)
            else:
                size = "%s %s" % (M.dims(d, small[0], small[1]), M.unit_label(d))
            sec.note("The tools, as they're placed now, fit a smaller bin: %s." % size)
            sh = QPushButton("Shrink the bin to fit the tools")
            sh.setToolTip("Make the bin as small as the tools allow where they are now, keeping its front-left "
                          "corner in place")
            sh.clicked.connect(lambda: self._edit_bin(b, lambda x: TT.size_to_tools(doc, x), "Not resized"))
            sec.add(None, sh)
        if tools:
            sv = QPushButton("Export pockets as SVG…")
            sv.clicked.connect(lambda: self.host.export_tray_svg(b["id"]))
            sec.add(None, sv)
        self.lay.addWidget(sec)

    def _inside_section(self, b):
        doc, d = self.doc, self.doc.d
        sec = Section("Inside the bin")
        if b["kind"] in ("gf", "fixed"):
            tp = QPushButton(icon("scan"), " Make it a tool tray…")
            tp.setToolTip("Fill the bin and cut pockets shaped to your saved tools")
            tp.clicked.connect(lambda: self.host.open_tray_editor(b["id"]))
            sec.add(None, tp)
        seg = Seg([("fixed", "Fixed sub-bins"), ("removable", "Removable dividers")],
                  "removable" if b["kind"] == "removable" else "fixed")

        def set_kind(v):
            def f(x):
                x.update(walls=None, dividers=None)
                if v == "removable":
                    n = max(x["subX"], x["subY"], 2)
                    x.update(kind="removable", divAxis="x", subX=1, subY=n,
                             scoops=[s for s in x["scoops"] if s not in ("left", "right")])
                elif x["kind"] == "removable":
                    x["kind"] = "fixed"
            msg = "Removable dividers make this a flat bin. Its size is kept." if b["kind"] == "gf" and v == "removable" else None
            self._edit_bin(b, f, msg)
        seg.changed.connect(set_kind)
        sec.add(None, seg)
        edit = QPushButton(icon("walls", "#ffffff" if SD.is_custom(b) else None), " Edit walls and dividers…")
        edit.setObjectName("Primary" if SD.is_custom(b) else "")
        edit.setToolTip("Open the bin editor: drag walls or dividers anywhere, set each one's height, "
                        "thickness and cutout (double-click a bin does the same)")
        edit.clicked.connect(lambda: self.host.open_bin_editor(b["id"]))
        if SD.is_custom(b):
            if b["kind"] == "removable":
                ds = b["dividers"]
                hs = {d.get("h") for d in ds}
                summary = "%d divider%s placed by hand%s." % (len(ds), "" if len(ds) == 1 else "s",
                                                              ", some shorter" if hs - {None} else "")
            else:
                n = len(SD.regions(doc, b))
                cut = any(w.get("cut") for w in b["walls"])
                low = any(w.get("h") for w in b["walls"])
                extra = [t for t, on in (("low walls", low), ("notches", cut)) if on]
                summary = "%d compartment%s with walls placed by hand%s." % (
                    n, "" if n == 1 else "s", (" (" + " and ".join(extra) + ")") if extra else "")
            sec.note(summary)
            sec.add(None, edit)
            reset = QPushButton("Reset to an even split")
            reset.clicked.connect(lambda: self._edit_bin(b, lambda x: x.update(walls=None, dividers=None)))
            sec.add(None, reset)
            self.lay.addWidget(sec)
            return
        if b["kind"] == "removable":
            self._combo(sec, "Dividers run", [("x", "Left to right"), ("y", "Front to back")], b["divAxis"],
                        lambda v: self._edit_bin(b, lambda x: self._set_axis(x, v)))
            n = b["subY"] if b["divAxis"] == "x" else b["subX"]
            self._len(sec, "Compartments", n, lambda v: self._edit_bin(b, lambda x: self._set_n(x, v)), unit="", integer=True)
            self._len(sec, "Slot spacing", b["pitch"], lambda v: self._edit_bin(b, lambda x: x.update(pitch=max(4.0, v or 10.0))))
            sec.note("Slots every %s with a floor groove and click detent. Move dividers any time after printing."
                     % M.with_unit(d, b["pitch"]))
        else:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            for key, unit in (("subX", "across"), ("subY", "deep")):
                e = LenEdit(doc, b[key], unit=unit, integer=True)
                e.committed.connect(lambda v, key=key: self._edit_bin(b, lambda x: x.update({key: max(1, v)})) if isinstance(v, int) else self.refresh())
                h.addWidget(e)
            sec.add("Sub-bins", row)
        sec.add(None, edit)
        self.lay.addWidget(sec)

    @staticmethod
    def _set_axis(x, v):
        n = max(x["subX"], x["subY"])
        x["divAxis"] = v
        if v == "x":
            x.update(subX=1, subY=n, scoops=[s for s in x["scoops"] if s not in ("left", "right")])
        else:
            x.update(subX=n, subY=1, scoops=[s for s in x["scoops"] if s not in ("front", "back")])

    @staticmethod
    def _set_n(x, v):
        v = max(1, int(v or 1))
        if x["divAxis"] == "x":
            x.update(subY=v, subX=1)
        else:
            x.update(subX=v, subY=1)

    def _stack_section(self, b):
        gf = b["kind"] == "gf"
        sec = Section("Stacking, lid and handle")
        self._check(sec, "Gridfinity stacking lip" if gf else "Stacking rim and foot", b["stacking"],
                    lambda on: self._edit_bin(b, lambda x: x.update(stacking=on, lid=x["lid"] and on)))
        self._check(sec, "Print a lid", b["lid"], lambda on: self._edit_bin(b, lambda x: x.update(lid=on)), b["stacking"])
        self._combo(sec, "Centre handle", M.HANDLES, b["handle"], lambda v: self._edit_bin(b, lambda x: x.update(handle=v)))
        if b["handle"] == "post":
            meta = self._plan_meta(b)
            if meta is not None and not meta.get("post"):
                why = next((n for n in meta.get("notes", []) if "post" in n.lower()), "The post doesn't fit this bin; left off.")
                sec.note(why, warn=True)
            else:
                sec.note("The post is the pick-up handle and the stacking key: every bin has a recess underneath that it fits into.")
                self._combo(sec, "Post grip", M.POST_GRIPS, b.get("postGrip", "smooth"),
                            lambda v: self._edit_bin(b, lambda x: x.update(postGrip=v)))
                if b.get("postGrip", "smooth") != "smooth":
                    sec.note("The grip is cut into the post, so stacking and lids fit exactly as before.")
        self.lay.addWidget(sec)

    def _magnet_section(self, b):
        gf = b["kind"] == "gf"
        sec = Section("Magnets")
        self._check(sec, "Magnets in every foot (4 per unit)" if gf else "Corner magnets (4)", b["cornerMag"],
                    lambda on: self._edit_bin(b, lambda x: x.update(cornerMag=on)))
        self._check(sec, "A magnet under each sub-bin", b["subMag"], lambda on: self._edit_bin(b, lambda x: x.update(subMag=on)))
        if b["subMag"] and not gf:
            self._combo(sec, "Pocket", [("embedded", "Hidden in floor (print pause)"), ("bottom", "Open pocket underneath")],
                        b["subMagStyle"], lambda v: self._edit_bin(b, lambda x: x.update(subMagStyle=v)))
        sec.note("6 × 2 mm magnets, 6.5 mm pockets.")
        self.lay.addWidget(sec)

    def _scoop_section(self, b):
        sec = Section("Scoops")
        blocked = (["left", "right"] if b["divAxis"] == "x" else ["front", "back"]) if b["kind"] == "removable" else []
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        pick = ScoopPicker(b["scoops"], blocked, KIND_COLORS.get(b["kind"]))

        def tog(wall):
            if wall in blocked:
                self.host.say("The %s wall holds the divider slots, so it can't have a scoop." % wall, True)
                return
            self._edit_bin(b, lambda x: x.update(scoops=[s for s in x["scoops"] if s != wall] if wall in x["scoops"]
                                                  else x["scoops"] + [wall]))
        pick.toggled.connect(tog)
        h.addWidget(pick)
        col = QVBoxLayout()
        n = QLabel("Click a wall to add or remove a finger scoop.")
        n.setObjectName("Note")
        n.setWordWrap(True)
        col.addWidget(n)
        if blocked:
            n2 = QLabel("The %s walls hold the divider slots, so they can't have scoops." % " and ".join(blocked))
            n2.setObjectName("Note")
            n2.setWordWrap(True)
            col.addWidget(n2)
        bb = QHBoxLayout()
        for txt, val in (("None", []), ("All walls", [w for w in M.WALLS if w not in blocked])):
            pb = QPushButton(txt)
            pb.clicked.connect(lambda _=False, val=val: self._edit_bin(b, lambda x: x.update(scoops=list(val))))
            bb.addWidget(pb)
        col.addLayout(bb)
        col.addStretch(1)
        h.addLayout(col, 1)
        sec.add(None, row)
        self.lay.addWidget(sec)

    def _label_section(self, b):
        sec = Section("Label")
        if b["kind"] != "tool":
            self._combo(sec, "Label tab", M.LABEL_STYLES, b["labelStyle"], lambda v: self._edit_bin(b, lambda x: x.update(labelStyle=v)))
        e = QLineEdit(b.get("label") or "")
        e.setPlaceholderText("e.g. 1/4-20 locknuts")
        e.editingFinished.connect(lambda: e.text() != (b.get("label") or "") and
                                  self._edit_bin(b, lambda x: x.update(label=e.text())))
        sec.add("Text", e)
        if b["kind"] == "tool":
            sec.note("Shown on the layout and in the inventory, and used in the file name.")
        n = (b["subY"] if b["divAxis"] == "x" else b["subX"]) if b["kind"] == "removable" else b["subX"] * b["subY"]
        if n > 1 and b["labelStyle"] != "none" and b["kind"] != "tool":
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(4)
            word = "Compartment" if b["kind"] == "removable" else "Sub-bin"
            for i in range(n):
                le = QLineEdit((b.get("labels") or [""] * n)[i] if i < len(b.get("labels") or []) else "")
                le.setPlaceholderText("%s %d%s" % (word, i + 1, " (front-left)" if i == 0 else ""))

                def setlab(i=i, le=le):
                    def f(x):
                        labs = list(x.get("labels") or [])
                        labs += [""] * (n - len(labs))
                        labs[i] = le.text()
                        x["labels"] = labs
                    self._edit_bin(b, f)
                le.editingFinished.connect(setlab)
                v.addWidget(le)
            sec.add("Each %s" % word.lower(), box)
        self.lay.addWidget(sec)

    def _walls_section(self, b):
        doc, d = self.doc, self.doc.d
        sec = Section("Walls and floor", key="walls", open_=False)
        fields = [("Wall", "wall", d["wall"]), ("Floor", "floor", d["floor"])]
        if b["kind"] not in ("gf",):
            fields.append(("Corner radius", "radius", d["radius"]))
        if b["kind"] in ("fixed", "fill", "gf") and b["subX"] * b["subY"] > 1:
            fields.append(("Sub-bin walls", "divT", d["divT"]))
        for lab, key, dflt in fields:
            self._len(sec, lab, b.get(key), lambda v, key=key: self._edit_bin(b, lambda x: x.update({key: v})), ph=dflt)
        sec.note("Blank uses the drawer's default (Layout › Drawer settings). Thicker walls are stronger; "
                 "thinner ones give more room inside.")
        self.lay.addWidget(sec)

    def _model_section(self, b):
        doc, d = self.doc, self.doc.d
        m = b["model"]
        tool = b["kind"] == "tool"
        sec = Section("3D scan" if tool else "Model")
        path = m.get("path") or ""
        import os
        name = QLabel(os.path.basename(path) if path else ("No scan loaded" if tool else "No model loaded"))
        name.setStyleSheet("font-weight:500")
        name.setWordWrap(True)
        if path and not os.path.exists(path):
            name.setText("%s (file not found)" % os.path.basename(path))
            name.setObjectName("Warn")
        sec.add(None, name)
        load = QPushButton(icon("open"), " Load %s…" % ("scan" if tool else "model"))
        load.clicked.connect(lambda: self.host.load_model_for(b["id"]))
        sec.add(None, load)
        info = self.host.model_info(b)
        if info:
            sec.note("%s after rotation: %s × %s × %s %s" % ("Tool" if tool else "Model", M.to_units(d, info[0]),
                                                           M.to_units(d, info[1]), M.to_units(d, info[2]), M.unit_label(d)))
        rot = QWidget()
        h = QHBoxLayout(rot)
        h.setContentsMargins(0, 0, 0, 0)
        for ax in ("x", "y", "z"):
            pb = QPushButton("%s 90°" % ax.upper())
            pb.setToolTip("Turn the model 90° about its %s axis" % ax.upper())
            pb.clicked.connect(lambda _=False, ax=ax: self.host.rotate_model(b["id"], ax))
            h.addWidget(pb)
        sec.add("Turn", rot)
        self._len(sec, "Spin", m.get("rz", 0), lambda v: self.host.set_model(b["id"], rz=float(v or 0)), unit="°", integer=True)
        if tool:
            row = QWidget()
            h2 = QHBoxLayout(row)
            h2.setContentsMargins(0, 0, 0, 0)
            for key, lab in (("ox", "→"), ("oy", "↑")):
                e = LenEdit(doc, m.get(key, 0), unit=lab)
                e.committed.connect(lambda v, key=key: self.host.set_model(b["id"], **{key: float(v or 0)}) if v != "bad" else None)
                h2.addWidget(e)
            sec.add("Move tool", row)
            self._len(sec, "Clearance", m.get("clearance", 0.6), lambda v: self.host.set_model(b["id"], clearance=max(0.0, v or 0)))
            self._len(sec, "Pocket depth", m.get("depth"), lambda v: self.host.set_model(b["id"], depth=v),
                      ph=(info[2] * 0.6 if info else None))
            self._combo(sec, "Pocket", [("silhouette", "Outline, flat bottom"), ("shaped", "Follows the tool's shape")],
                        m.get("style", "silhouette"), lambda v: self.host.set_model(b["id"], style=v))
            self._check(sec, "Finger notches to lift the tool out", m.get("notches", True),
                        lambda on: self.host.set_model(b["id"], notches=on))
            fit = QPushButton("Size the bin to the tool")
            fit.setToolTip("Tool size plus a margin on every side")
            fit.clicked.connect(lambda: self.host.fit_bin_to_model(b["id"]))
            sec.add(None, fit)
            sec.note("Outline pockets print cleanly and hold most tools. 'Follows the shape' cups the tool's underside; "
                     "it needs a closed (watertight) scan.")
        else:
            sec.note("The model is exported as it is. Its footprint on the drawer comes from its size after turning.")
        self.lay.addWidget(sec)

    # -------------------------------------------------------------- nothing selected
    def _drawer_panel(self):
        doc, d = self.doc, self.doc.d
        lv = doc.level()
        n = QLabel("Nothing selected. Click a bin to edit it.")
        n.setObjectName("Note")
        n.setContentsMargins(0, 2, 0, 6)
        self.lay.addWidget(n)
        sec = Section(lv["name"], key="level")
        e = QLineEdit(lv["name"])
        e.editingFinished.connect(lambda: e.text().strip() and e.text().strip() != lv["name"] and
                                  self.host.mutate(lambda: doc.level().update(name=e.text().strip())))
        sec.add("Name", e)
        if doc.cur > 0:
            self._combo(sec, "Sits on", [("tray", "A tray resting on the bins below"), ("stack", "The bins below (stacked)")],
                        lv["mode"], self.host.set_level_mode)
            if lv["mode"] == "tray":
                P = doc.plate_rect()
                for lab, keys in (("Tray size", ("w", "d")), ("Tray from front-left", ("x", "y"))):
                    row = QWidget()
                    h = QHBoxLayout(row)
                    h.setContentsMargins(0, 0, 0, 0)
                    for kk in keys:
                        le = LenEdit(doc, P[kk])
                        le.committed.connect(lambda v, kk=kk: self.host.set_tray(kk, v) if v not in (None, "bad") else self.refresh())
                        h.addWidget(le)
                    sec.add(lab, row)
                sec.note("Printed as a flat plate with finger holes, split into tiles that fit your printer bed. "
                         "Make it smaller than the drawer for a lift-out toolbox tray.")
            else:
                sec.note("Bins drop onto the stacking rims of same-size bins below. The centre post keys them in place.")
        self._len(sec, "Level height", lv.get("h"), lambda v: self.host.mutate(lambda: doc.level().update(h=v if v and v >= 10 else None)),
                  ph=doc.level_height(doc.cur))
        sec.note("Leave the height blank to share the drawer height evenly between levels.")
        if doc.cur > 0:
            rm = QPushButton("Remove %s" % lv["name"])
            rm.setObjectName("Danger")
            rm.clicked.connect(lambda: self.host.command("dellevel"))
            sec.add(None, rm)
        self.lay.addWidget(sec)

        sec = Section("Drawer", key="drawer")
        row = QWidget()
        g = QGridLayout(row)
        g.setContentsMargins(0, 0, 0, 0)
        for i, (lab, kk) in enumerate((("Width", "w"), ("Depth", "d"), ("Height", "h"))):
            l = QLabel(lab)
            l.setObjectName("Hint")
            le = LenEdit(doc, d["drawer"][kk])
            le.committed.connect(lambda v, kk=kk: self.host.set_drawer(kk, v))
            g.addWidget(l, 0, i)
            g.addWidget(le, 1, i)
        sec.add(None, row)
        for lab, kk, lo in (("Gap between bins", "clearance", 0.0), ("Top clearance", "topClear", 0.0), ("Tray thickness", "trayT", 1.2)):
            self._len(sec, lab, d[kk], lambda v, kk=kk, lo=lo: v is not None and self.host.mutate(lambda: d.update({kk: max(lo, v)})))
        self.lay.addWidget(sec)

        sec = Section("Default bin walls", key="defwalls")
        for lab, kk, lo in (("Wall", "wall", 0.6), ("Floor", "floor", 0.6), ("Corner radius", "radius", 0.0),
                            ("Sub-bin walls", "divT", 0.6)):
            self._len(sec, lab, d[kk], lambda v, kk=kk, lo=lo: v is not None and self.host.mutate(lambda: d.update({kk: max(lo, v)})))
        sec.note("Every bin uses these unless you set its own under Walls and floor. 1.2 mm suits a 0.4 mm nozzle.")
        self.lay.addWidget(sec)

        sec = Section("Gridfinity", key="gf", open_=False)
        self._check(sec, "Magnet pockets in the baseplates (adds 3 mm)", d.get("gfPlateMagnets"),
                    lambda on: self.host.mutate(lambda: d.update(gfPlateMagnets=on)))
        self.lay.addWidget(sec)

        sec = Section("Printer", key="printer", open_=False)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        for kk in ("x", "y"):
            le = LenEdit(doc, d["bed"][kk])
            le.committed.connect(lambda v, kk=kk: v not in (None, "bad") and self._set_bed(kk, v))
            h.addWidget(le)
        sec.add("Bed size", row)
        le = LenEdit(doc, d["bed"].get("edge") or 0.0)
        le.e.setPlaceholderText("0")
        le.setToolTip("How much of the bed's outside edge the printer can't print on, each side. "
                      "A 256 mm bed that prints parts up to 245 mm has about 5.5 mm.")
        le.committed.connect(lambda v: v not in ("bad",) and self._set_bed("edge", max(0.0, v or 0.0)))
        sec.add("Unprintable edge", le)
        from ...model import usable_bed
        u = usable_bed(d["bed"])
        sec.note("Parts fit in %s × %s. Used to split baseplates and trays into tiles, and to warn when a bin is "
                 "bigger than that. Every container in the project uses the same printer bed." % (
                     M.to_units(d, u["x"]), M.with_unit(d, u["y"])))
        self.lay.addWidget(sec)

        P = doc.plate_rect()
        used = sum(b["w"] * b["d"] for b in lv["bins"])
        sec = Section("This level", key="stats")
        sec.note("%d bin%s · %d%% covered · %s tall, starting %s up" % (
            len(lv["bins"]), "" if len(lv["bins"]) == 1 else "s", round(used / (P["w"] * P["d"]) * 100),
            M.with_unit(d, doc.level_height(doc.cur)), M.with_unit(d, doc.level_z(doc.cur))))
        self.lay.addWidget(sec)
