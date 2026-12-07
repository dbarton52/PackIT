"""Orient a scan: turn it in 3D, click a face, and say which way that face points.

The scan's own axes mean nothing (the scanner just saves it however it lay on the
turntable). Here the person clicks faces they can recognise, such as the end of a
nail set that the hammer strikes, and sets each one's direction. The first click
fixes one direction; the second only spins the tool about it, so the first stays
put. Round tools can instead be lined up by their own axis, and rebuilt as a clean
round solid that fills in the side the scanner couldn't see.

What comes out: the turned scan for PackIT's tool maker, an STL for Fusion 360
(Z up), and the top outline and side profile as SVG sketches.
"""

import math
import os
import traceback

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QPushButton, QStackedLayout, QVBoxLayout, QWidget)

from .. import meshio
from .. import orient as O
from .. import toolshape as TS
from .theme import C

GL_ERROR = ""
try:
    import pyqtgraph.opengl as gl
    from pyqtgraph.opengl import MeshData
    HAVE_GL = True
except Exception:          # pragma: no cover - missing OpenGL bindings
    GL_ERROR = traceback.format_exc()
    gl = None
    HAVE_GL = False

LIGHT = O.unit((-0.35, -0.55, 0.76))
BASE_COL = np.array([0.74, 0.80, 0.76])
PICK_COL = np.array([0.95, 0.55, 0.15])
AXIS_COLS = {"X": (0.85, 0.25, 0.22, 1.0), "Y": (0.25, 0.65, 0.30, 1.0), "Z": (0.22, 0.40, 0.85, 1.0)}


def _hint(text):
    l = QLabel(text)
    l.setObjectName("Hint")
    l.setWordWrap(True)
    return l


if HAVE_GL:
    class PickView(gl.GLViewWidget):
        """A 3D view that tells us where a click (not a drag) landed, as a ray."""
        clicked = Signal(object, object)

        def mousePressEvent(self, e):
            self._down = e.position()
            super().mousePressEvent(e)

        def mouseReleaseEvent(self, e):
            d = getattr(self, "_down", None)
            if d is not None and e.button() == Qt.LeftButton:
                p = e.position()
                if abs(p.x() - d.x()) + abs(p.y() - d.y()) < 5:
                    o, r = self.ray(p.x(), p.y())
                    self.clicked.emit(o, r)
            super().mouseReleaseEvent(e)

        def ray(self, x, y):
            """Eye point and direction through widget pixel (x, y)."""
            vp = self.getViewport()
            m = self.projectionMatrix(vp, vp) * self.viewMatrix()
            inv, ok = m.inverted()
            nx = 2.0 * x / max(1, self.width()) - 1.0
            ny = 1.0 - 2.0 * y / max(1, self.height())
            from PySide6.QtGui import QVector4D
            a = inv.map(QVector4D(nx, ny, -1.0, 1.0))
            b = inv.map(QVector4D(nx, ny, 1.0, 1.0))
            pa = np.array([a.x(), a.y(), a.z()]) / a.w()
            pb = np.array([b.x(), b.y(), b.z()]) / b.w()
            return pa, O.unit(pb - pa)


class OrientDialog(QDialog):
    """Turn a scan the right way round. `standalone` adds the Fusion 360 exports and
    a Close button; otherwise it has Use this / Cancel for the tool maker."""

    def __init__(self, parent, v, f, R=None, path=None, standalone=False, drop_base=True):
        super().__init__(parent)
        self.setWindowTitle("Orient a scan")
        self.resize(1100, 700)
        self.v0 = np.asarray(v, np.float64)
        self.f0 = np.asarray(f, np.int64)
        self.path = path
        self.R = np.eye(3) if R is None else np.asarray(R, np.float64)
        self.locks = []                 # [(label, direction)] set so far
        self.picked = None              # patch_plane result, in view coordinates
        self.round = None               # round_tool result once lined up by its axis
        self.items = []
        self.standalone = standalone
        self.base_faces, self.base = self.f0, None
        try:
            self.base_faces, self.base = O.drop_flat_base(self.v0, self.f0)
        except Exception:
            traceback.print_exc()

        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        self.stack = QStackedLayout()
        self.view = None
        if HAVE_GL:
            try:
                self.view = PickView()
                self.view.setBackgroundColor(QColor(C.get("stage", "#e9eeec")))
                self.view.clicked.connect(self._clicked)
                self.stack.addWidget(self.view)
            except Exception:
                global GL_ERROR
                GL_ERROR = traceback.format_exc()
                self.view = None
        if self.view is None:
            msg = QLabel("The 3D view needs OpenGL, which isn't available on this computer. "
                         "Lay flat, Round tool and the turn buttons still work.")
            msg.setWordWrap(True)
            msg.setAlignment(Qt.AlignCenter)
            self.stack.addWidget(msg)
        left.addLayout(self.stack, 1)
        left.addWidget(_hint("Drag to turn the view, scroll to zoom. Click (without dragging) on a face of the tool "
                             "to pick it. Red arrow = right end (+X), green = back (+Y), blue = up (+Z)."))
        lay.addLayout(left, 3)

        side = QVBoxLayout()
        g1 = QGroupBox("1. Start from a guess")
        v1 = QVBoxLayout(g1)
        row = QHBoxLayout()
        flat = QPushButton("Lay flat")
        flat.setToolTip("Rest it the way it would lie on a table, long side left to right")
        flat.clicked.connect(self.lay_flat)
        rnd = QPushButton("Round tool: axis along X")
        rnd.setToolTip("For tools that are round all along their length (nail sets, punches, screwdrivers): "
                       "find the centre line and lay it left to right")
        rnd.clicked.connect(self.round_axis)
        row.addWidget(flat)
        row.addWidget(rnd)
        v1.addLayout(row)
        self.drop = QCheckBox("Hide the flat base the scanner added")
        self.drop.setToolTip("Pika and other scanners close an open scan with a flat sheet where it sat on the "
                             "table. It isn't part of the tool.")
        self.drop.setChecked(bool(drop_base and self.base is not None))
        self.drop.setEnabled(self.base is not None)
        self.drop.toggled.connect(self._redraw)
        v1.addWidget(self.drop)
        side.addWidget(g1)

        g2 = QGroupBox("2. Click a face, then say which way it points")
        v2 = QVBoxLayout(g2)
        self.pick_lbl = _hint("No face picked yet. Good ones: a flat end, the flat of a blade, a flat side.")
        v2.addWidget(self.pick_lbl)
        row = QHBoxLayout()
        row.addWidget(QLabel("This face points"))
        self.dir = QComboBox()
        self.dir.addItems([lbl for lbl, _ in O.DIRECTIONS])
        self.dir.setCurrentIndex(0)
        row.addWidget(self.dir, 1)
        self.set_btn = QPushButton("Set")
        self.set_btn.setObjectName("Primary")
        self.set_btn.clicked.connect(lambda: self.assign(self.dir.currentText()))
        row.addWidget(self.set_btn)
        v2.addLayout(row)
        self.lock_lbl = _hint("")
        v2.addWidget(self.lock_lbl)
        g = QGridLayout()
        for i, ax in enumerate("XYZ"):
            b = QPushButton("%s 90°" % ax)
            b.setToolTip("Turn 90° about %s" % ax)
            b.clicked.connect(lambda _=False, ax=ax: self.turn(ax))
            g.addWidget(b, 0, i)
        flip = QPushButton("Upside down")
        flip.clicked.connect(lambda: self.turn("X", 180))
        g.addWidget(flip, 1, 0, 1, 2)
        again = QPushButton("Start over")
        again.setToolTip("Forget the directions set so far and go back to the scan as it was saved")
        again.clicked.connect(self.reset)
        g.addWidget(again, 1, 2)
        v2.addLayout(g)
        side.addWidget(g2)

        if standalone:
            g3 = QGroupBox("3. Save for Fusion 360")
            v3 = QVBoxLayout(g3)
            for text, tip, fn in (
                    ("Save the turned scan (STL)…", "The scan as you've set it: X along the tool, Z up, resting on "
                     "Z = 0. In Fusion, Insert Mesh with Z up.", self.save_stl),
                    ("Save a clean round solid (STL)…", "Round tools only: a smooth closed solid turned from the "
                     "measured profile, with the unscanned side filled in.", self.save_round),
                    ("Save the top outline (SVG)…", "The outline seen from above, for a sketch on the XY plane",
                     self.save_top),
                    ("Save the side profile (SVG)…", "The outline seen from the front, for a sketch on the XZ plane. "
                     "For a round tool it's the half-section to revolve.", self.save_side)):
                b = QPushButton(text)
                b.setToolTip(tip)
                b.clicked.connect(fn)
                v3.addWidget(b)
            side.addWidget(g3)
        side.addStretch(1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        side.addWidget(self.status)
        bb = QDialogButtonBox()
        if standalone:
            bb.addButton(QDialogButtonBox.Close)
            bb.rejected.connect(self.reject)
        else:
            ok = bb.addButton("Use this", QDialogButtonBox.AcceptRole)
            ok.setObjectName("Primary")
            bb.addButton(QDialogButtonBox.Cancel)
            bb.accepted.connect(self.accept)
            bb.rejected.connect(self.reject)
        side.addWidget(bb)
        w = QWidget()
        w.setLayout(side)
        w.setMinimumWidth(340)
        lay.addWidget(w, 2)
        if self.base is not None:
            self._say("Found a flat base under the scan (%.0f%% of its surface) and hid it. It's what the scanner "
                      "put where the tool sat on the table." % (self.base["frac"] * 100))
        self._redraw(frame=True)

    # ------------------------------------------------------------ state
    def faces(self):
        return self.base_faces if self.drop.isChecked() else self.f0

    def _placed(self):
        vv = self.v0 @ self.R.T
        used = np.unique(self.faces())
        mn, mx = vv[used].min(axis=0), vv[used].max(axis=0)
        self._off = np.array([(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2]])
        return vv - self._off

    def _say(self, text, bad=False):
        self.status.setText(text)
        self.status.setStyleSheet("color:%s" % (C["bad"] if bad else C["ink2"]))

    def _locks_text(self):
        if not self.locks:
            return "Nothing set yet. The first face you set stays put; the second only spins the tool about it."
        s = "Set: " + ", then ".join(lbl for lbl, _ in self.locks) + "."
        if len(self.locks) == 1:
            s += " Now pick a second face to set the roll."
        return s

    def _changed(self, frame=False):
        self.picked = None
        self.pick_lbl.setText("Pick a face to set its direction.")
        self.lock_lbl.setText(self._locks_text())
        self._redraw(frame=frame)

    # ------------------------------------------------------------ actions
    def lay_flat(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.R = TS.lay_flat(self.v0, self.faces())
            self.locks = [("Down: resting on a table", (0.0, 0.0, -1.0))]
            self.round = None
            self._say("Laid flat, long side left to right. Pick a face to set which end is which.")
        except Exception as e:
            traceback.print_exc()
            self._say("Couldn't work out how it lies: %s" % e, True)
        finally:
            QApplication.restoreOverrideCursor()
        self._changed(frame=True)

    def round_axis(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rt = O.round_tool(self.v0, self.f0, self.R)
        except Exception as e:
            traceback.print_exc()
            self._say("Couldn't find a round axis: %s" % e, True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.R = rt["R"]
        self.round = rt
        self.locks = [("Axis along X", (1.0, 0.0, 0.0))]
        q = rt["quality"]
        L = float(rt["xs"][-1] - rt["xs"][0])
        msg = "Lined up on its axis: %.1f mm long, %.1f mm across at the widest." % (L, 2 * float(max(rt["rs"])))
        if q > 0.06:
            msg += " It doesn't look very round (the circles fit to %.0f%%); check it before you use it." % (q * 100)
        msg += " Click its striking end (or whichever end) and set it to Right or Left."
        self._say(msg, q > 0.06)
        self._changed(frame=True)

    def turn(self, ax, deg=90):
        r = {"X": (deg, 0, 0), "Y": (0, deg, 0), "Z": (0, 0, deg)}[ax]
        self.R = TS.rot_xyz(*r) @ self.R
        self._spun()
        self._changed()

    def reset(self):
        self.R = np.eye(3)
        self.locks = []
        self.round = None
        self._say("Back to the scan as it was saved.")
        self._changed(frame=True)

    def pick_ray(self, origin, direction):
        """Pick the face a ray (in view coordinates) hits. Returns True if it hit."""
        vv = self._placed()
        f = self.faces()
        k, p = O.ray_pick(vv, f, origin, direction)
        if k is None:
            return False
        self.picked = O.patch_plane(vv, f, k, p)
        self.picked["faces"] = f
        n = self.picked["normal"]
        names = [lbl for lbl, d in O.DIRECTIONS]
        best = int(np.argmax([np.dot(n, d) for _, d in O.DIRECTIONS]))
        self.dir.setCurrentIndex(best)
        flat = self.picked["rms"]
        how = "flat to %.2f mm" % flat if flat < 0.3 else "curved (it's fitted the best flat plane it can)"
        self.pick_lbl.setText("Picked a face %.0f mm across, %s. It points %s now." %
                              (2 * self.picked["radius"], how, names[best].split(" (")[0].lower()))
        self._redraw()
        return True

    def _clicked(self, o, d):
        if not self.pick_ray(o, d):
            self.pick_lbl.setText("That click missed the tool. Click right on one of its faces.")

    def assign(self, label):
        """Turn the tool so the picked face points the chosen way."""
        if self.picked is None:
            self._say("Click a face of the tool first.", True)
            return False
        target = np.array(dict(O.DIRECTIONS)[label])
        n = self.picked["normal"]
        lock = self.locks[-1] if self.locks else None
        if lock is not None and abs(np.dot(lock[1], target)) > 0.99 and abs(np.dot(lock[1], n)) < 0.7:
            lock = None                 # setting that direction again from a different face: start afresh
        self.R = O.rotation_to(n, target, None if lock is None else lock[1]) @ self.R
        self._spun()
        if lock is None:
            self.locks = [(label, tuple(target))]
        elif abs(np.dot(lock[1], target)) > 0.99:
            self.locks = self.locks[:-1] + [(label, tuple(target))]
        else:
            self.locks = [lock, (label, tuple(target))]
        self._say("Turned so that face points %s." % label.split(" (")[0].lower())
        self._changed()
        return True

    def _spun(self):
        """Any turn other than about X spoils the round tool's line-up."""
        if self.round is not None:
            ax = self.R @ np.linalg.inv(self.round["R"]) @ np.array([1.0, 0, 0])
            if abs(ax[0]) < 0.999:
                self.round = None
            elif ax[0] < 0:          # turned end for end: keep the profile, mirrored
                rt = dict(self.round)
                c = (rt["xs"][0] + rt["xs"][-1])
                rt["xs"], rt["rs"] = (c - rt["xs"])[::-1], rt["rs"][::-1]
                rt["R"] = self.R
                self.round = rt
            else:
                self.round = dict(self.round, R=self.R)

    # ------------------------------------------------------------ drawing
    def _redraw(self, *_, frame=False):
        if self.view is None:
            return
        for it in self.items:
            self.view.removeItem(it)
        self.items = []
        vv = self._placed()
        f = self.faces()
        tri = vv[f].astype(np.float32)
        n, _ = O.face_normals(vv, f)
        lam = 0.35 + 0.65 * np.abs(n @ LIGHT)
        cols = np.empty((len(f), 4), np.float32)
        cols[:, :3] = lam[:, None] * BASE_COL
        cols[:, 3] = 1.0
        if self.picked is not None and self.picked.get("faces") is f:
            cols[self.picked["mask"], :3] = lam[self.picked["mask"], None] * PICK_COL
        md = MeshData(vertexes=tri, vertexColors=np.repeat(cols[:, None, :], 3, axis=1))
        it = gl.GLMeshItem(meshdata=md, smooth=False, shader=None, drawEdges=False, glOptions="opaque")
        self.view.addItem(it)
        self.items.append(it)
        ext = vv[np.unique(f)].max(axis=0) - vv[np.unique(f)].min(axis=0)
        size = float(max(ext.max(), 10))
        grid = gl.GLGridItem()
        sp = 10.0 if size > 60 else 5.0
        grid.setSize(size * 1.4, size * 1.4)
        grid.setSpacing(sp, sp)
        grid.setColor((80, 90, 95, 90))
        self.view.addItem(grid)
        self.items.append(grid)
        L = size * 0.6
        for ax, vec in (("X", (1, 0, 0)), ("Y", (0, 1, 0)), ("Z", (0, 0, 1))):
            ln = gl.GLLinePlotItem(pos=np.array([(0, 0, 0), np.array(vec) * L], np.float32),
                                   color=AXIS_COLS[ax], width=3, mode="lines", antialias=True)
            self.view.addItem(ln)
            self.items.append(ln)
        if self.picked is not None:
            c, nn = self.picked["centre"], self.picked["normal"]
            ln = gl.GLLinePlotItem(pos=np.array([c, c + nn * size * 0.25], np.float32), color=(0.95, 0.45, 0.1, 1),
                                   width=4, mode="lines", antialias=True)
            self.view.addItem(ln)
            self.items.append(ln)
        if frame:
            self.view.setCameraPosition(distance=size * 1.6, elevation=28, azimuth=-60)
            from pyqtgraph import Vector
            self.view.opts["center"] = Vector(0, 0, float(ext[2]) / 2)
        self.view.update()

    # ------------------------------------------------------------ outputs
    def oriented(self):
        """(vertices, faces) as set: turned, resting on Z = 0, centred on X and Y."""
        f = self.faces()
        used = np.unique(f)
        remap = np.full(len(self.v0), -1, np.int64)
        remap[used] = np.arange(len(used))
        return self._placed()[used], remap[f]

    def shape(self):
        """A PackIT tool shape of the scan as set (rebuilt round if lined up on its axis)."""
        name = os.path.splitext(os.path.basename(self.path or "Scanned tool"))[0]
        if self.round is not None:
            return TS.from_stations(name, O.stations(self.round["xs"], self.round["rs"]),
                                    {"type": "scan", "round": True})
        v, f = self.oriented()
        return TS.shape_from_mesh(v, f, name=name)

    def _ask(self, title, suffix, filt):
        base = os.path.splitext(self.path or "scan")[0] + suffix
        path, _ = QFileDialog.getSaveFileName(self, title, base, filt)
        return path

    def save_stl(self, path=None):
        path = path or self._ask("Save the turned scan", " oriented.stl", "STL (*.stl)")
        if not path:
            return None
        v, f = self.oriented()
        meshio.write_stl(path, [("Oriented scan", v, f)])
        self._say("Saved %s. In Fusion 360: Insert > Insert Mesh, with units mm and Z up." % os.path.basename(path))
        return path

    def save_round(self, path=None):
        if self.round is None:
            self._say("Press Round tool: axis along X first. This is only for tools that are round all along.", True)
            return None
        path = path or self._ask("Save a clean round solid", " round.stl", "STL (*.stl)")
        if not path:
            return None
        xs, rs = self.round["xs"], self.round["rs"]
        V, F = O.lathe(xs - (xs[0] + xs[-1]) / 2, rs)
        V[:, 2] += float(max(rs))
        meshio.write_stl(path, [("Round tool", V, F)])
        self._say("Saved %s: a closed solid lying on Z = 0, its axis along X. In Fusion, Insert Mesh, then "
                  "Mesh > Convert Mesh to make a body." % os.path.basename(path))
        return path

    def save_top(self, path=None):
        try:
            sh = self.shape()
        except Exception as e:
            self._say(str(e), True)
            return None
        path = path or self._ask("Save the top outline", " top.svg", "SVG (*.svg)")
        if not path:
            return None
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(TS.svg([(sh["outline"], "#000000")], title=sh["name"] + " from above"))
        self._say("Saved %s, true size in mm. In Fusion: Insert > Insert SVG on the XY plane." %
                  os.path.basename(path))
        return path

    def save_side(self, path=None):
        try:
            if self.round is not None:
                xs = self.round["xs"]
                polys = O.round_profile(xs - (xs[0] + xs[-1]) / 2, self.round["rs"])
            else:
                polys = O.side_profile(self.shape())
        except Exception as e:
            self._say(str(e), True)
            return None
        if not polys:
            return None
        path = path or self._ask("Save the side profile", " side.svg", "SVG (*.svg)")
        if not path:
            return None
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(TS.svg([(polys, "#000000")], title="Side profile"))
        how = ("Revolve it about its bottom edge to get the tool." if self.round is not None
               else "Insert it on the XZ plane.")
        self._say("Saved %s, true size in mm. %s" % (os.path.basename(path), how))
        return path


def open_scan(parent):
    """Tools > Orient a scan for Fusion 360…: pick a file and open the orient window on it."""
    start = parent.settings.value("file/modeldir", "") if hasattr(parent, "settings") else ""
    path, _ = QFileDialog.getOpenFileName(parent, "Load a 3D scan to orient", start, meshio.READ_FILTER)
    if not path:
        return None
    if hasattr(parent, "settings"):
        parent.settings.setValue("file/modeldir", os.path.dirname(path))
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
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(parent, "Orient a scan", "Can't read %s: %s" % (os.path.basename(path),
                                                                           err or "no triangles in it."))
        return None
    dlg = OrientDialog(parent, mesh[0], mesh[1], path=path, standalone=True)
    dlg.exec()
    return dlg
