"""The 3D preview: every printable part, built in the background with the same
code that writes the export files, so what you see is what you print."""

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedLayout,
                               QVBoxLayout, QWidget)

from .. import model as M
from .. import solids as S
from .theme import C, CAT_COLORS, KIND_COLORS

GL_ERROR = ""
try:
    import pyqtgraph.opengl as gl
    from pyqtgraph.opengl import MeshData
    HAVE_GL = True
except Exception:          # pragma: no cover - missing OpenGL bindings
    import traceback
    GL_ERROR = traceback.format_exc()
    print("3D preview unavailable:\n" + GL_ERROR)
    gl = None
    HAVE_GL = False

LIGHT = np.array([-0.35, -0.55, 0.76])
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def _rgb(hexcol):
    c = QColor(hexcol)
    return np.array([c.redF(), c.greenF(), c.blueF()])


class _Signals(QObject):
    done = Signal(int, str)


class _Build(QRunnable):
    def __init__(self, cache, part, gen, sig):
        super().__init__()
        self.cache, self.part, self.gen, self.sig = cache, part, gen, sig
        self.setAutoDelete(True)

    def run(self):
        self.cache.get(self.part)
        try:
            self.sig.done.emit(self.gen, self.part["key"])
        except RuntimeError:          # the window closed while we were building
            pass


class View3D(QWidget):
    status = Signal(str, bool)

    def __init__(self, host, cache):
        super().__init__()
        self.host, self.cache = host, cache
        self.gen = 0
        self.parts = {}
        self.items = []
        self.pending = set()
        self.shade = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, QThreadPool.globalInstance().maxThreadCount() - 1))
        self.sig = _Signals()
        self.sig.done.connect(self._built)
        self.dirty = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(260)
        self.timer.timeout.connect(self.rebuild)
        self._framed = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("StageBar")
        bar.setAttribute(Qt.WA_StyledBackground)
        h = QHBoxLayout(bar)
        h.setContentsMargins(12, 4, 12, 4)
        self.show_box = QCheckBox("Box")
        self.show_box.setChecked(True)
        self.show_plate = QCheckBox("Plate")
        self.show_plate.setChecked(True)
        self.explode = QCheckBox("Lift holders")
        self.explode.setToolTip("Raise every holder a little so you can see the pegs and sockets")
        self.all_layers = QCheckBox("All layers")
        self.all_layers.setChecked(True)
        self.all_layers.setToolTip("Show the floor and every lift-out tray stacked in the box, not just this layer")
        for cb in (self.show_box, self.show_plate, self.explode, self.all_layers):
            cb.toggled.connect(self.schedule)
            h.addWidget(cb)
        self.progress = QLabel("")
        self.progress.setObjectName("Hint")
        self.progress.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.progress.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.progress, 1)
        home = QPushButton("Reset view")
        home.clicked.connect(lambda: self.frame(force=True))
        h.addWidget(home)
        lay.addWidget(bar)

        self.stack = QStackedLayout()
        lay.addLayout(self.stack, 1)
        self.msg = QLabel("The 3D preview needs OpenGL, which isn't available on this computer.\n"
                          "Everything else, including export, still works.")
        self.msg.setAlignment(Qt.AlignCenter)
        self.msg.setObjectName("Hint")
        self.view = None
        if HAVE_GL:
            try:
                self.view = gl.GLViewWidget()
                self.view.setBackgroundColor(QColor(C["stage"]))
                self.stack.addWidget(self.view)
            except Exception:
                import traceback
                global GL_ERROR
                GL_ERROR = traceback.format_exc()
                print("3D preview unavailable:\n" + GL_ERROR)
                self.view = None
        if self.view is None:
            last = (GL_ERROR.strip().splitlines() or [""])[-1]
            if last:
                self.msg.setText(self.msg.text() + "\n\nDetails: " + last[:200])
            self.msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.stack.addWidget(self.msg)

    # ------------------------------------------------------------ scheduling
    def schedule(self, *_):
        self.dirty = True
        if self.isVisible():
            self.timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        if self.dirty:
            self.timer.start(10)

    def rebuild(self):
        if self.view is None or not self.isVisible():
            return
        self.dirty = False
        self.gen += 1
        doc = self.host.doc
        try:
            surfs = (doc.surface,)
            if doc.surface != "lid" and self.all_layers.isChecked():
                surfs = tuple(doc.surfaces(False))
            parts = S.parts_for(M.Doc(doc.snapshot()), surfs)   # a copy: builds run in the background
        except Exception as e:
            self.status.emit("3D preview: %s" % e, True)
            parts = []
        if not self.show_plate.isChecked():
            parts = [p for p in parts if p["kind"] not in ("plate", "leg")]
        self.parts = {p["key"]: p for p in parts}
        self.pending = set()
        for p in parts:
            if not self.cache.has(p["key"]):
                self.pending.add(p["key"])
                self.pool.start(_Build(self.cache, p, self.gen, self.sig))
        self._draw()

    def _built(self, gen, key):
        if gen != self.gen:
            return
        self.pending.discard(key)
        if not self.pending or len(self.pending) % 4 == 0:
            self._draw()

    # ------------------------------------------------------------ drawing
    def _shaded(self, key, arr):
        s = self.shade.get(key)
        if s is None:
            v, f = arr
            tri = v[f].astype(np.float32)
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            ln = np.linalg.norm(n, axis=1)
            ln[ln == 0] = 1
            lam = 0.42 + 0.58 * np.clip((n / ln[:, None]) @ LIGHT, 0, 1)
            lam = np.maximum(lam, 0.36)
            s = (tri, lam.astype(np.float32))
            if len(self.shade) > 400:
                self.shade.clear()
            self.shade[key] = s
        return s

    def _color(self, p):
        if p["kind"] == "holder":
            return _rgb(CAT_COLORS.get(p["meta"].get("cat"), CAT_COLORS["custom"]))
        return _rgb(KIND_COLORS.get(p["kind"], "#cdd6dc"))

    def _draw(self):
        v = self.view
        for it in self.items:
            v.removeItem(it)
        self.items = []
        doc = self.host.doc
        if self.show_box.isChecked():
            self._box_items(doc)
        sel = self.host.sel
        lift = 14.0 if self.explode.isChecked() else 0.0
        building, errors = 0, []
        for key, p in self.parts.items():
            arr = self.cache.get(p) if self.cache.has(key) else None
            if arr is None:
                if self.cache.has(key) and p["meta"].get("error"):
                    errors.append(p["name"])
                else:
                    building += 1
                continue
            tri, lam = self._shaded(key, arr)
            if len(tri) == 0:
                continue
            base = self._color(p)
            if sel is not None and p["meta"].get("holder") == sel:
                base = base * 0.55 + _rgb(C["select"]) * 0.45
            cols = np.empty((len(tri), 4), np.float32)
            cols[:, :3] = np.clip(base[None, :] * lam[:, None], 0, 1)
            cols[:, 3] = 1.0
            # per-vertex colours: pyqtgraph's face-colour path mis-indexes flat meshes
            md = MeshData(vertexes=tri, vertexColors=np.repeat(cols[:, None, :], 3, axis=1))
            dz = lift if p["kind"] in ("holder", "clip") else 0.0
            if p["kind"] == "clip" and lift:
                dz = lift * 2
            for (x, y, z) in p["instances"]:
                it = gl.GLMeshItem(meshdata=md, smooth=False, shader=None, drawEdges=False, glOptions="opaque")
                it.translate(x, y, (z or 0.0) + dz)
                v.addItem(it)
                self.items.append(it)
        if building:
            self.progress.setText("Building %d part%s…" % (building, "" if building == 1 else "s"))
        elif errors:
            self.progress.setText("Couldn't build: %s" % ", ".join(errors[:3]))
        else:
            n = sum(len(p["instances"]) for p in self.parts.values())
            from .. import exporter as X
            g, hr, cost, _ = X.totals(doc, self.cache, list(self.parts.values()))
            self.progress.setText("%d parts to print, %d unique · about %s of filament, %s printing" % (
                n, len(self.parts), ("%.1f kg" % (g / 1000)) if g >= 1000 else "%d g" % round(g),
                ("%.0f h" % hr) if hr >= 10 else "%.1f h" % hr))
            self.progress.setToolTip("Estimate for PLA at %d%% infill (Box settings), about %.2f in filament. "
                                     "Your slicer gives the exact figures." % (doc.plate.get("infill", 15), cost))
        self.frame()

    def _box_items(self, doc):
        """The box: its floor, and its walls as lines (sloped walls lean out towards the rim). Drawn in the
        floor's world frame; the lid organiser has its own."""
        b = doc.box
        lid = doc.surface == "lid"
        surf = "lid" if lid else "floor"
        c = doc.inset(surf)
        pw, pd = doc.plate_size(surf)
        H = doc.surface_height("lid") if lid else b["H"]
        pts = [(x - c, pd - (y - c)) for x, y in doc.box_poly(surf)]
        if lid:
            top = [(x, y, H) for x, y in pts]
        else:
            ex, ey = doc.grow("lid")
            top = [(x - c - ex, pd - (y - c - ey), H) for x, y in doc.box_poly("lid")]
        # floor
        try:
            import manifold3d as m3d
            cs = m3d.CrossSection([pts], m3d.FillRule.NonZero)
            tris = []
            mesh = m3d.Manifold.extrude(cs, 0.1).to_mesh()
            vv = np.asarray(mesh.vert_properties, np.float32)[:, :3]
            ff = np.asarray(mesh.tri_verts, np.int64)
            tri = vv[ff]
            up = tri[:, :, 2].min(axis=1) > 0.05
            tris = tri[up].copy()
            tris[:, :, 2] = -0.8
            if len(tris):
                mat = _rgb(C["floor"])
                cols = np.empty((len(tris), 3, 4), np.float32)
                cols[:, :, :3] = mat
                cols[:, :, 3] = 1.0
                md = MeshData(vertexes=tris, vertexColors=cols)
                it = gl.GLMeshItem(meshdata=md, smooth=False, shader=None, glOptions="opaque")
                self.view.addItem(it)
                self.items.append(it)
        except Exception:
            pass
        seg = []
        n = len(pts)
        for i in range(n):
            a, q = pts[i], pts[(i + 1) % n]
            ta, tq = top[i], top[(i + 1) % n]
            seg += [(a[0], a[1], 0), (q[0], q[1], 0), ta, tq]
        step = 1 if b.get("shape") else max(1, n // 4)
        for i in range(0, n, step):
            k = (i + (0 if b.get("shape") else step // 2)) % n
            x, y = pts[k]
            seg += [(x, y, 0), top[k]]
        line = gl.GLLinePlotItem(pos=np.array(seg, np.float32), color=(0.29, 0.34, 0.37, 0.85), width=1.2,
                                 mode="lines", antialias=True)
        self.view.addItem(line)
        self.items.append(line)

    def frame(self, force=False):
        doc = self.host.doc
        b = doc.box
        key = (b["W"], b["D"], doc.surface_height(), doc.surface, self.all_layers.isChecked())
        if not force and self._framed == key:
            return
        self._framed = key
        from pyqtgraph import Vector
        lid = doc.surface == "lid"
        pw, pd = doc.plate_size("lid" if lid else "floor")
        H = doc.surface_height() if lid else b["H"]
        zc = min(H, 120) / 3 if lid or not self.all_layers.isChecked() else min(H, 300) / 2.2
        if not lid and not self.all_layers.isChecked():
            zc = doc.surface_z() + min(doc.surface_height(), 120) / 3
        self.view.opts["center"] = Vector(pw / 2, pd / 2, zc)
        dist = max(b["W"], b["D"] * 1.25) * 1.15 + 80
        self.view.setCameraPosition(distance=dist, elevation=34, azimuth=-62)
