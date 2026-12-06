"""Dialogs: box settings, export, keyboard shortcuts, about."""

import copy
import json
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                               QFrame, QInputDialog, QLabel, QLayout, QLineEdit, QPushButton, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import __version__
from .. import exporter as X
from .. import meshio
from .. import model as M
from .theme import app_font
from .widgets import LenEdit, Seg


def _title(text):
    l = QLabel(text)
    l.setFont(app_font(13))
    l.setStyleSheet("font-weight:600")
    return l


def _label(t):
    l = QLabel(t)
    l.setObjectName("GroupTitle")
    l.setContentsMargins(0, 6, 0, 0)
    return l


def _hint(t):
    l = QLabel(t)
    l.setObjectName("Hint")
    l.setWordWrap(True)
    return l


def _foot(dlg, ok_text, ok_cb):
    foot = QWidget()
    foot.setObjectName("DialogFoot")
    foot.setAttribute(Qt.WA_StyledBackground)
    h = QHBoxLayout(foot)
    h.setContentsMargins(16, 10, 16, 10)
    h.addStretch(1)
    cancel = QPushButton("Cancel")
    cancel.clicked.connect(dlg.reject)
    ok = QPushButton(ok_text)
    ok.setObjectName("Primary")
    ok.setDefault(True)
    ok.clicked.connect(ok_cb)
    h.addWidget(cancel)
    h.addWidget(ok)
    return foot, ok


def saved_profiles(settings):
    try:
        v = json.loads(settings.value("library/profiles", "") or "[]")
        return [p for p in v if isinstance(p, dict) and p.get("id") and p.get("W")]
    except Exception:
        return []


def all_profiles(settings):
    return [dict(p) for p in M.PROFILES] + saved_profiles(settings)


NAMES = {"Wt": "width at the rim", "Dt": "depth at the rim", "W": "inside width", "D": "inside depth", "H": "inside height", "r": "corner radius", "lid": "lid depth",
         "t": "plate thickness", "clr": "gap to the walls", "grid": "peg spacing", "riser": "leg height",
         "bedx": "bed width", "bedy": "bed depth", "bedEdge": "unprintable edge"}


class BoxDialog(QDialog):
    """Box size and shape, the base plate, and how holders mount."""

    def __init__(self, parent, doc, settings):
        super().__init__(parent)
        self.setWindowTitle("Box settings")
        self.setMinimumWidth(600)
        self.settings = settings
        self.d = copy.deepcopy(doc.d)          # edited copy; the caller applies it
        self.unit_doc = doc
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(8)
        v.addWidget(_title("Box settings"))
        v.addWidget(_hint("Measure the inside of the box: the floor, and from the floor to the rim. "
                          "Type 11 3/4, 11.75in or 298mm in any field."))

        v.addWidget(_label("Box"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        self.profile = QComboBox()
        self._fill_profiles()
        self.profile.activated.connect(self._pick_profile)
        g.addWidget(QLabel("Start from"), 0, 0)
        g.addWidget(self.profile, 0, 1, 1, 3)
        self.name = QLineEdit(self.d["box"].get("name", ""))
        g.addWidget(QLabel("Name"), 1, 0)
        g.addWidget(self.name, 1, 1, 1, 3)
        self.f = {}
        b = self.d["box"]
        for i, (k, t, tip) in enumerate((("W", "Inside width", "Left to right"), ("D", "Inside depth", "Back to front"),
                                         ("H", "Inside height", "Floor to the rim, or to the lid's underside"),
                                         ("r", "Corner radius", "Inside corners of a rectangular box"),
                                         ("lid", "Lid depth", "Space inside the lid for a second organiser; 0 for none"))):
            le = LenEdit(doc, b[k])
            le.setToolTip(tip)
            self.f[k] = le
            g.addWidget(QLabel(t), 2 + i // 2, (i % 2) * 2)
            g.addWidget(le, 2 + i // 2, (i % 2) * 2 + 1)
        for i, (k, t, tip) in enumerate((
                ("Wt", "Width at the rim", "Inside width at the top. Bigger than the floor width for a tub with "
                                           "sloped sides; the same for straight sides."),
                ("Dt", "Depth at the rim", "Inside depth at the top. Bigger than the floor depth for a tub with "
                                           "sloped sides; the same for straight sides."))):
            le = LenEdit(doc, b.get(k) or b[k[0]])
            le.setToolTip(tip)
            self.f[k] = le
            le._first = le.e.text()
            g.addWidget(QLabel(t), 5, i * 2)
            g.addWidget(le, 5, i * 2 + 1)
        for row in range(g.rowCount()):
            g.setRowMinimumHeight(row, 32)
        v.addLayout(g)
        v.addWidget(_hint("Plastic tubs are often wider at the rim than at the floor. Holders stay straight; "
                          "lift-out trays higher up are made bigger to follow the walls."))
        if b.get("shape"):
            v.addWidget(_hint("This box has a custom footprint with %d corners. A new width or depth stretches it to "
                              "match; corner radius only applies to rectangles." % len(b["shape"])))

        v.addWidget(_label("Base plate"))
        P = self.d["plate"]
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        self.mount = Seg([(k, t) for k, t in M.MOUNTS], P["mount"])
        self.mount.changed.connect(self._mount_changed)
        v.addWidget(self.mount)
        self.mount_hint = _hint("")
        self.mount_hint.setMinimumHeight(34)
        self.mount_hint.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        v.addWidget(self.mount_hint)
        for i, (k, t, tip) in enumerate((("t", "Plate thickness", "Solid plate under the holders"),
                                         ("clr", "Gap to the walls", "Space between the plate and each wall"),
                                         ("grid", "Peg spacing", "Distance between pegs on the plate"),
                                         ("riser", "Raise on legs", "Lift the floor plate on short legs; 0 to sit flat"))):
            le = LenEdit(doc, P[k])
            le.setToolTip(tip)
            self.f[k] = le
            g.addWidget(QLabel(t), i // 2, (i % 2) * 2)
            g.addWidget(le, i // 2, (i % 2) * 2 + 1)
        self.round = QCheckBox("Round holder sizes up to whole peg squares")
        self.round.setChecked(P["roundGrid"])
        self.split = QCheckBox("Split holders bigger than the bed into pieces")
        self.split.setChecked(P.get("splitBig", True))
        self.split.setToolTip("A holder too long or wide for your printer is cut into pieces that fit, joined "
                              "with clips. Off: it is marked as too big to print.")
        self.clips = QCheckBox("Clip touching holders together")
        self.clips.setChecked(P["clips"])
        self.clips.setToolTip("A small dog-bone clip sits flush in a slot across each seam between touching holders")
        g.addWidget(self.round, 2, 0, 1, 4)
        g.addWidget(self.clips, 3, 0, 1, 4)
        self.gf_side_label = QLabel("Leftover space")
        self.gf_side = QComboBox()
        for k, t in M.GF_SIDES:
            self.gf_side.addItem(t, k)
        self.gf_side.setCurrentIndex(max(0, self.gf_side.findData(P.get("gfSide", "end"))))
        self.gf_side.setToolTip("When the box isn't a whole number of 42 mm cells, where the smaller "
                                "partial cells go")
        g.addWidget(self.gf_side_label, 4, 0)
        g.addWidget(self.gf_side, 4, 1, 1, 3)
        for row in range(g.rowCount()):
            g.setRowMinimumHeight(row, 32)
        v.addLayout(g)

        v.addWidget(_label("Printer"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        for i, (k, t) in enumerate((("x", "Bed width"), ("y", "Bed depth"))):
            le = LenEdit(doc, P["bed"][k])
            self.f["bed" + k] = le
            g.addWidget(QLabel(t), 0, i * 2)
            g.addWidget(le, 0, i * 2 + 1)
        le = LenEdit(doc, P["bed"].get("edge") or 0.0)
        le.e.setPlaceholderText("0")
        self.f["bedEdge"] = le
        g.addWidget(QLabel("Unprintable edge"), 1, 0)
        g.addWidget(le, 1, 1)
        self.usable = _hint("")
        g.addWidget(self.usable, 1, 2, 1, 2)

        def show_usable(*_):
            try:
                v = self._values()
            except (ValueError, AttributeError):
                return
            ux, uy = v["bedx"] - 2 * v["bedEdge"], v["bedy"] - 2 * v["bedEdge"]
            self.usable.setText("Parts fit in %s × %s" % (M.to_units(self.d, ux), M.with_unit(self.d, uy)))
        for k in ("bedx", "bedy", "bedEdge"):
            self.f[k].e.textChanged.connect(show_usable)
        QTimer.singleShot(0, show_usable)
        g.addWidget(QLabel("Tile joints"), 2, 0)
        self.joint = QComboBox()
        self.joint.addItem("Dovetail", "dovetail")
        self.joint.addItem("Plain butt joint", "none")
        self.P0 = copy.deepcopy(P)
        self.joint.setCurrentIndex(0 if (P.get("gfJoint", "none") if P["mount"] == "gridfinity"
                                         else P["joint"]) == "dovetail" else 1)
        g.addWidget(self.joint, 2, 1, 1, 3)
        v.addLayout(g)
        v.addWidget(self.split)
        v.addWidget(_hint("Plates bigger than the bed are split into tiles that lock together, each at least 2 mm "
                          "inside the printable area all round. Every container in the project uses this printer bed."))

        v.addWidget(_label("Printing"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(6)
        self.adjust = LenEdit(doc, P.get("fitAdjust", 0.0))
        self.adjust.setToolTip("Added to every hole and pocket. Make it 0.2 to 0.4 if your printer prints holes "
                               "small and tools are tight; negative if they are loose.")
        g.addWidget(QLabel("Hole size adjust"), 0, 0)
        g.addWidget(self.adjust, 0, 1)
        self.infill = LenEdit(doc, P.get("infill", 15.0), unit="%", integer=True)
        self.infill.setToolTip("The infill you print with, for the filament and time estimate")
        g.addWidget(QLabel("Infill"), 0, 2)
        g.addWidget(self.infill, 0, 3)
        self.price = QLineEdit("%g" % P.get("price", 20.0))
        self.price.setToolTip("What a 1 kg spool costs you, for the cost estimate")
        g.addWidget(QLabel("Filament per kg"), 1, 0)
        g.addWidget(self.price, 1, 1)
        self.label_style = QComboBox()
        for k, t in (("engraved", "Engraved"), ("raised", "Raised"), ("inlay", "Two-colour inlay")):
            self.label_style.addItem(t, k)
        self.label_style.setCurrentIndex(max(0, self.label_style.findData(P.get("labelStyle", "engraved"))))
        self.label_style.setToolTip("How labels and size marks are made. Two-colour inlay exports the text as a "
                                    "second object in each 3MF, flush with the top, to print in another colour.")
        g.addWidget(QLabel("Labels"), 1, 2)
        g.addWidget(self.label_style, 1, 3)
        v.addLayout(g)
        self.hollow = QCheckBox("Hollow out tall holders underneath to save plastic")
        self.hollow.setChecked(bool(P.get("hollow")))
        self.hollow.setToolTip("Leaves a stepped cavity under holders 18 mm and taller, with a solid wall round "
                               "every pocket. It prints without supports.")
        v.addWidget(self.hollow)
        self.magnets = QCheckBox("Magnet holes under Gridfinity feet (6 × 2 mm)")
        self.magnets.setChecked(bool(P.get("gfMagnets")))
        self.magnets.setToolTip("Four holes under each cell of every Gridfinity bin and holder, for 6 × 2 mm magnets")
        v.addWidget(self.magnets)
        self.screws = QCheckBox("Screw holes under Gridfinity feet (M3)")
        self.screws.setChecked(bool(P.get("gfScrews")))
        self.screws.setToolTip("An M3 hole 6 mm up into each corner of every Gridfinity foot, so bins can be "
                               "screwed down to a baseplate that has screw holes. Works with or without magnets.")
        v.addWidget(self.screws)
        self.ids = QCheckBox("Number every part on its underside")
        self.ids.setChecked(bool(P.get("partIds", True)))
        self.ids.setToolTip("Engraves a short ID 0.4 mm deep underneath: floor tiles F1, F2…, lid tiles L1…, tray tiles "
                            "T1-1…, and pieces of split holders A1, A2…. The layout sheet shows where each goes.")
        v.addWidget(self.ids)
        self.err = QLabel("")
        self.err.setObjectName("Warn")
        self.err.hide()
        v.addWidget(self.err)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setWidget(body)
        sc.setMinimumHeight(min(860, body.sizeHint().height() + 4))
        outer.addWidget(sc, 1)
        foot, ok = _foot(self, "Apply", self._accept)
        save = QPushButton("Save as my box…")
        save.setToolTip("Keep these sizes in the Start from list")
        save.clicked.connect(self._save_profile)
        foot.layout().insertWidget(0, save)
        outer.addWidget(foot)
        self._mount_changed(P["mount"])

    def _fill_profiles(self):
        self.profile.clear()
        cur = self.d.get("profile")
        for p in all_profiles(self.settings):
            self.profile.addItem(p["name"], p)
        self.profile.addItem("Custom", None)
        idx = next((i for i in range(self.profile.count() - 1) if self.profile.itemData(i)["id"] == cur),
                   self.profile.count() - 1)
        self.profile.setCurrentIndex(idx)

    def _pick_profile(self, i):
        p = self.profile.itemData(i)
        if not p:
            return
        self.d["profile"] = p["id"]
        b = self.d["box"]
        for k in ("W", "D", "H", "r", "lid"):
            b[k] = float(p[k])
            self.f[k].e.setText(M.to_units(self.d, b[k]))
            self.f[k]._start = self.f[k].e.text()
        b["shape"] = copy.deepcopy(p.get("shape"))
        b["name"] = p["name"]
        self.name.setText(p["name"])

    def _mount_changed(self, m):
        self._mount = m
        self.mount_hint.setText({
            "grid": "Holders drop onto pegs in the plate, so nothing slides, and you can rearrange them later.",
            "gridfinity": "A standard Gridfinity baseplate: 42 mm cells for any Gridfinity bin. Gaps too small for "
                          "a whole cell get partial cells (from %d mm) or a solid filler strip." % M.GF_MIN,
            "fused": "The plate and holders print as one piece per tile. Strongest, but fixed.",
            "loose": "No plate. Holders sit on the box floor and clip to each other."}[m])
        gf = m == "gridfinity"
        for k in ("t", "grid", "riser"):
            self.f[k].setEnabled(m not in ("loose", "gridfinity") if k != "grid" else m == "grid")
        self.round.setEnabled(m == "grid")
        self.gf_side.setVisible(gf)
        self.gf_side_label.setVisible(gf)
        # Gridfinity frames are too thin to dovetail, so their joints go in a thin solid floor under the grid
        self.joint.blockSignals(True)
        self.joint.setItemText(0, ("Dovetails in a %s floor under the grid" % M.with_unit(self.d, M.GF_FLOOR))
                               if gf else "Dovetail")
        self.joint.setItemText(1, "Plain butt joint (the bins hold the pieces in line)" if gf else "Plain butt joint")
        want = self.P0.get("gfJoint", "none") if gf else self.P0.get("joint", "dovetail")
        if getattr(self, "_was", None) is not None and (self._was == "gridfinity") != gf:
            self.joint.setCurrentIndex(0 if want == "dovetail" else 1)
        self.joint.blockSignals(False)
        self.joint.setToolTip(("Lock the pieces of a split Gridfinity base together with dovetails in a %s solid "
                               "floor. Everything in the box sits that much higher." % M.with_unit(self.d, M.GF_FLOOR))
                              if gf else "How plate tiles join: dovetails lock them together, or butt joints sit "
                                         "side by side")
        if gf and getattr(self, "_was", None) not in (None, "gridfinity"):
            self.clips.setChecked(False)      # bins sit in their own pockets; clips just get in the way
        self._was = m

    def _values(self):
        out = {}
        t = self.adjust.e.text().strip()
        neg = t.startswith("-")
        a = M.parse_length(self.d, t.lstrip("-")) if t.lstrip("-") else 0.0
        if a is None:
            raise ValueError("Check the hole size adjust: enter a number like 0.2 or -0.1.")
        out["adjust"] = -a if neg else a
        for k, le in self.f.items():
            t = le.e.text().strip()
            v = M.parse_length(self.d, t) if t else 0.0
            if v is None:
                raise ValueError("Check the %s: enter a number like 12 or 1/2 in." % NAMES.get(k, k))
            out[k] = v
        return out

    def _accept(self):
        try:
            v = self._values()
        except ValueError as e:
            self.err.setText(str(e))
            self.err.show()
            return
        checks = [(v["W"] >= 60 and v["D"] >= 60, "The box needs to be at least %s each way." % M.with_unit(self.d, 60)),
                  (v["H"] >= 15, "The box needs to be at least %s tall." % M.with_unit(self.d, 15)),
                  (2 <= v["grid"] <= 50, "Peg spacing should be between %s and %s." % (
                      M.with_unit(self.d, 2), M.with_unit(self.d, 50))),
                  (1.2 <= v["t"] <= 20, "Plate thickness should be between %s and %s." % (
                      M.with_unit(self.d, 1.2), M.with_unit(self.d, 20))),
                  (0 <= v["clr"] <= 20, "The wall gap should be under %s." % M.with_unit(self.d, 20)),
                  (v["bedx"] - 2 * v["bedEdge"] >= 80 and v["bedy"] - 2 * v["bedEdge"] >= 80,
                   "The printable part of the bed should be at least %s each way." % M.with_unit(self.d, 80)),
                  (0 <= v["riser"] <= 150, "Legs should be under %s." % M.with_unit(self.d, 150)),
                  (0 <= v["lid"] < v["H"], "The lid depth should be less than the box height."),
                  (v["W"] * 0.7 <= (v.get("Wt") or v["W"]) <= v["W"] + v["H"] and
                   v["D"] * 0.7 <= (v.get("Dt") or v["D"]) <= v["D"] + v["H"],
                   "The rim size should be close to the floor size: walls can lean out, but not more than 45°.")]
        for ok, msg in checks:
            if not ok:
                self.err.setText(msg)
                self.err.show()
                return
        self.result_values = v
        self.accept()

    def apply_to(self, doc):
        """Write the dialog's values into doc (called inside the window's undoable change)."""
        v = self.result_values
        b, P = doc.box, doc.plate
        before = json.dumps([P, b], sort_keys=True)
        nb = self.d["box"]
        if nb.get("shape") != b.get("shape"):
            b["shape"] = copy.deepcopy(nb.get("shape"))
            if b["shape"]:
                b["W"], b["D"] = nb["W"], nb["D"]
        if b.get("shape") and (abs(v["W"] - b["W"]) > .01 or abs(v["D"] - b["D"]) > .01):
            doc.scale_shape(v["W"], v["D"])
        b.update(W=round(v["W"], 2), D=round(v["D"], 2), H=round(v["H"], 2), r=round(v["r"], 2), lid=round(v["lid"], 2))
        b["name"] = self.name.text().strip() or nb.get("name") or "My box"
        for k, base in (("Wt", "W"), ("Dt", "D")):
            # a rim size left as it was follows a new floor size; one the same as the floor means straight walls
            le = self.f[k]
            rim = v.get(k) or v[base]
            if le.e.text() == le._first and abs((nb.get(k) or nb[base]) - nb[base]) < .01:
                rim = v[base]
            b[k] = None if abs(rim - v[base]) < .01 else round(rim, 2)
        try:
            price = float(self.price.text().replace(",", ".").strip() or 20)
        except ValueError:
            price = P.get("price", 20.0)
        inf = self.infill.e.text().strip()
        P.update(splitBig=self.split.isChecked(), hollow=self.hollow.isChecked(), gfMagnets=self.magnets.isChecked(), gfScrews=self.screws.isChecked(),
                 partIds=self.ids.isChecked(), labelStyle=self.label_style.currentData(),
                 fitAdjust=max(-2.0, min(3.0, v.get("adjust", 0.0))), price=max(0.0, price),
                 infill=max(0.0, min(100.0, float(inf))) if inf.replace(".", "").isdigit() else P.get("infill", 15.0))
        for t in doc.d.get("trays", []):
            t.pop("spots", None)          # legs find new spots on the changed box
        doc._leg_cache.clear()
        P.update(t=v["t"], clr=v["clr"], grid=v["grid"], riser=v["riser"], mount=self._mount,
                 roundGrid=self.round.isChecked(), clips=self.clips.isChecked(),
                 gfSide=self.gf_side.currentData())
        if self._mount == "gridfinity":
            P["gfJoint"] = self.joint.currentData()
        else:
            P["joint"] = self.joint.currentData()
        P["bed"] = {"x": v["bedx"], "y": v["bedy"], "edge": round(max(0.0, v["bedEdge"]), 2)}
        if before != json.dumps([P, b], sort_keys=True):
            doc.resnap()          # back onto the pegs or cells
            doc.clear_manual_cuts()   # cuts placed by hand were for the old size: work them out again
        pid = self.d.get("profile")
        prof = next((p for p in all_profiles(self.settings) if p["id"] == pid), None)
        match = prof is not None and all(abs(float(prof[k]) - b[k]) < .01 for k in ("W", "D", "H", "r", "lid")) and \
            (prof.get("shape") or None) == (b.get("shape") or None)
        doc.d["profile"] = pid if match else "custom"
        if not b["lid"] and doc.d["surface"] == "lid":
            doc.d["surface"] = "floor"

    def _save_profile(self):
        try:
            v = self._values()
        except ValueError as e:
            self.err.setText(str(e))
            self.err.show()
            return
        name, ok = QInputDialog.getText(self, "Save as my box", "Name for this box:",
                                        text=self.name.text().strip() or "My box")
        if not ok or not name.strip():
            return
        mine = saved_profiles(self.settings)
        pid = "my-%d" % (max([0] + [int(p["id"][3:]) for p in mine if p["id"][3:].isdigit()]) + 1)
        mine = [p for p in mine if p["name"] != name.strip()]
        mine.append({"id": pid, "name": name.strip(), "W": v["W"], "D": v["D"], "H": v["H"], "r": v["r"],
                     "lid": v["lid"], "shape": copy.deepcopy(self.d["box"].get("shape"))})
        self.settings.setValue("library/profiles", json.dumps(mine))
        self.d["profile"] = pid
        self.name.setText(name.strip())
        self._fill_profiles()


class ExportDialog(QDialog):
    def __init__(self, parent, doc, settings, has_selection, counts, boxes=1):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setMinimumWidth(560)
        self.doc, self.settings = doc, settings
        outer = QVBoxLayout(self)
        outer.setSizeConstraint(QLayout.SetMinimumSize)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        v.addWidget(_title("Export for printing"))

        v.addWidget(_label("What to export"))
        self.scope = QButtonGroup(self)
        scope_now = settings.value("export/scope", "unique")
        for key, text in X.SCOPES.items():
            rb = QRadioButton(text)
            if key == "unique":
                rb.setText("%s  (%d files per format)" % (text, counts["unique"]))
            if key == "selected" and not has_selection:
                rb.setEnabled(False)
                rb.setText(text + "  (select a holder first)")
            rb.setProperty("key", key)
            rb.setChecked(key == scope_now and rb.isEnabled())
            self.scope.addButton(rb)
            v.addWidget(rb)
        if not self.scope.checkedButton():
            self.scope.buttons()[0].setChecked(True)

        v.addWidget(_label("Which organisers"))
        row = QHBoxLayout()
        self.floor = QCheckBox("Box floor")
        self.floor.setChecked(settings.value("export/floor", "true") == "true")
        self.lid = QCheckBox("Lid organiser")
        self.lid.setChecked(settings.value("export/lid", "true") == "true" and bool(doc.box["lid"]))
        self.lid.setEnabled(bool(doc.box["lid"]) and bool(doc.holders("lid")))
        self.trays = QCheckBox("Lift-out trays")
        self.trays.setChecked(settings.value("export/trays", "true") == "true" and bool(doc.d.get("trays")))
        self.trays.setEnabled(bool(doc.d.get("trays")))
        self.trays.setToolTip("Every lift-out tray: its floor, rim and legs, and the holders on it")
        self.trays_keys = [t["key"] for t in doc.d.get("trays", [])]
        row.addWidget(self.floor)
        row.addWidget(self.trays)
        row.addWidget(self.lid)
        row.addStretch(1)
        v.addLayout(row)

        v.addWidget(_label("File formats"))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        self.fmts = {}
        chosen = (settings.value("export/formats", "3mf") or "3mf").split(",")
        for i, (k, (name, use)) in enumerate(meshio.FORMATS.items()):
            cb = QCheckBox(name)
            cb.setChecked(k in chosen)
            hint = QLabel(use)
            hint.setObjectName("Hint")
            g.addWidget(cb, i, 0)
            g.addWidget(hint, i, 1)
            self.fmts[k] = cb
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        v.addWidget(_hint("Parts are exported as print-ready meshes in millimetres, each sitting flat on the bed."))
        bed = M.usable_bed(doc.plate["bed"])
        self.bed_note = _hint("Plate tiles and big holders are cut to fit the %s × %s printable area of your bed "
                              "(set in Box settings), "
                              "and every part is measured against it once it's built. The whole insert as one file "
                              "is for checking the layout, not for printing in one go." % (
                                  M.to_units(doc.d, bed["x"]), M.with_unit(doc.d, bed["y"])))
        v.addWidget(self.bed_note)
        self.csv = QCheckBox("Also write a print list (CSV) with quantities and sizes")
        self.csv.setChecked(settings.value("export/csv", "true") == "true")
        self.csv.setToolTip("A spreadsheet of every part: how many to print, its size, which layer it's for, "
                            "and the filament and time it should take")
        v.addWidget(self.csv)
        self.sheet = QCheckBox("Also write a layout and inventory sheet (PDF) to print")
        self.sheet.setChecked(settings.value("export/sheet", "true") == "true")
        self.sheet.setToolTip("One page per layer: a map of where every holder, tile and piece goes, numbered, "
                              "with a table of names, labels and sizes. A last page lists every part to print.")
        v.addWidget(self.sheet)
        self.allboxes = QCheckBox("Every container in this project (%d), each in a folder of its own" % boxes)
        self.allboxes.setToolTip("Exports each drawer, tub or case into its own folder, with the same choices, plus "
                                 "one print list for the whole project. The layers ticked above apply to the "
                                 "container you're on; the others export all their layers.")
        self.allboxes.setChecked(boxes > 1 and settings.value("export/allboxes", "true") == "true")
        self.allboxes.setVisible(boxes > 1)
        v.addWidget(self.allboxes)

        v.addWidget(_label("Folder"))
        row = QHBoxLayout()
        default = settings.value("export/folder", "") or os.path.join(os.path.expanduser("~"), "Documents",
                                                                       "PackIT exports")
        self.folder = QLineEdit(default)
        self.folder.setToolTip("The folder the print files go in")
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(b)
        v.addLayout(row)
        self.err = QLabel("")
        self.err.setObjectName("Warn")
        self.err.hide()
        v.addWidget(self.err)
        outer.addWidget(body)
        foot, self.ok = _foot(self, "Export", self._accept)
        outer.addWidget(foot)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Export to folder", self.folder.text())
        if d:
            self.folder.setText(d)

    def _accept(self):
        fm = [k for k, cb in self.fmts.items() if cb.isChecked()]
        if not fm:
            self.err.setText("Pick at least one file format.")
            self.err.show()
            return
        if not self.surfaces():
            self.err.setText("Pick the box floor, the trays, the lid, or a mix.")
            self.err.show()
            return
        if not self.folder.text().strip():
            self.err.setText("Choose a folder to export to.")
            self.err.show()
            return
        s = self.settings
        s.setValue("export/scope", self.result_scope())
        s.setValue("export/formats", ",".join(fm))
        s.setValue("export/csv", "true" if self.csv.isChecked() else "false")
        s.setValue("export/sheet", "true" if self.sheet.isChecked() else "false")
        if self.allboxes.isVisible():
            s.setValue("export/allboxes", "true" if self.allboxes.isChecked() else "false")
        s.setValue("export/floor", "true" if self.floor.isChecked() else "false")
        s.setValue("export/lid", "true" if self.lid.isChecked() else "false")
        s.setValue("export/trays", "true" if self.trays.isChecked() else "false")
        s.setValue("export/folder", self.folder.text().strip())
        self.accept()

    def surfaces(self):
        out = []
        if self.floor.isChecked():
            out.append("floor")
        if self.trays.isChecked() and self.trays.isEnabled():
            out += self.trays_keys
        if self.lid.isChecked() and self.lid.isEnabled():
            out.append("lid")
        return tuple(out)

    def result_scope(self):
        return self.scope.checkedButton().property("key")

    def result(self):
        return {"scope": self.result_scope(), "formats": [k for k, cb in self.fmts.items() if cb.isChecked()],
                "surfaces": self.surfaces(), "folder": self.folder.text().strip(), "csv": self.csv.isChecked(),
                "sheet": self.sheet.isChecked(), "all": self.allboxes.isChecked() and not self.allboxes.isHidden()}


SHORTCUTS = [
    ("Ctrl+N", "New layout"), ("Ctrl+O", "Open"), ("Ctrl+S", "Save"), ("Ctrl+Shift+S", "Save as"),
    ("Ctrl+E", "Export"), ("Ctrl+Z", "Undo"), ("Ctrl+Y", "Redo"), ("Ctrl+D", "Duplicate the selected holder"),
    ("Delete", "Delete the selected holder, or the selected footprint corner"),
    ("R", "Rotate the selected holder, or the holder you're dragging"),
    ("Arrow keys", "Nudge the selected holder one peg (Shift: bigger steps off the grid)"),
    ("F", "Edit the box footprint"), ("Ctrl+T", "Trace a tool outline"),
    ("L", "Switch between the box floor and the lid organiser"),
    ("Esc", "Cancel a drag, leave the footprint editor, or clear the selection"), ("1 / 2", "Plan view / 3D view"),
    ("Ctrl+0", "Fit the box to the window"), ("Mouse wheel", "Zoom; middle button or Alt+drag pans"),
]


class InfoDialog(QDialog):
    def __init__(self, parent, title, rows=None, text=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        outer = QVBoxLayout(self)
        outer.setSizeConstraint(QLayout.SetMinimumSize)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(8)
        v.addWidget(_title(title))
        if rows:
            g = QGridLayout()
            g.setHorizontalSpacing(18)
            g.setVerticalSpacing(5)
            for i, (k, d) in enumerate(rows):
                a = QLabel(k)
                a.setStyleSheet("font-weight:600")
                g.addWidget(a, i, 0)
                l = QLabel(d)
                l.setWordWrap(True)
                g.addWidget(l, i, 1)
            v.addLayout(g)
        if text:
            l = QLabel(text)
            l.setWordWrap(True)
            l.setTextFormat(Qt.RichText)
            l.setOpenExternalLinks(True)
            v.addWidget(l)
        outer.addWidget(body)
        foot, ok = _foot(self, "Close", self.accept)
        foot.findChildren(QPushButton)[0].hide()
        outer.addWidget(foot)


def about_text():
    return ("<p><b>PackIT %s</b></p>"
            "<p>Design 3D-printable holders that pack out any tool box, tool bag or tool chest drawer. "
            "Set the box and its base plate, drag holders in, and export every part ready to print.</p>"
            "<p>Holders drop onto a peg grid printed into the base plate, and small clips lock touching "
            "holders together. Trace a tool from a photo, a DXF drawing or a 3D scan to get a pocket "
            "shaped like it.</p>"
            "<p>Built with Python, Qt (PySide6) and Manifold. Layouts are saved as .packit files (plain JSON).</p>"
            % __version__)


class NewContainerDialog(QDialog):
    """Name a new container and pick its kind: a tool box insert or a drawer of bins."""

    KINDS = (("insert", "Tool box insert", "Holders for tools on a base plate, for a tool box, case, bag or tub, "
                                           "with lift-out trays and a lid organiser"),
             ("bins", "Drawer of bins", "Open bins with dividers, lids and labels for a drawer, stacked in levels, "
                                        "plus tool trays with pockets shaped to your saved tools"))

    def __init__(self, parent, n, settings):
        super().__init__(parent)
        self.setWindowTitle("Add a container")
        self.settings = settings
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        v.addWidget(_label("What is it?"))
        self.group = QButtonGroup(self)
        last = settings.value("containers/kind", "insert") if settings is not None else "insert"
        for key, text, tip in self.KINDS:
            rb = QRadioButton(text)
            rb.setToolTip(tip)
            rb.setProperty("key", key)
            rb.setChecked(key == last)
            self.group.addButton(rb)
            v.addWidget(rb)
            h = _hint(tip)
            h.setContentsMargins(24, 0, 0, 4)
            v.addWidget(h)
        if self.group.checkedButton() is None:
            self.group.buttons()[0].setChecked(True)
        row = QHBoxLayout()
        row.addWidget(QLabel("Name"))
        self.name = QLineEdit("Container %d" % n)
        self.name.setToolTip("What you call this drawer, tub or case, as shown on its tab")
        self.name.selectAll()
        row.addWidget(self.name, 1)
        v.addLayout(row)
        bb = QHBoxLayout()
        bb.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Close without adding anything")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Add")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.setToolTip("Add the container to this project and switch to it")
        ok.clicked.connect(self.accept)
        bb.addWidget(cancel)
        bb.addWidget(ok)
        v.addLayout(bb)

    def kind(self):
        return self.group.checkedButton().property("key")

    @classmethod
    def ask(cls, parent, n, settings):
        d = cls(parent, n, settings)
        if not d.exec():
            return None
        if settings is not None:
            settings.setValue("containers/kind", d.kind())
        return (d.name.text().strip() or "Container %d" % n), d.kind()
