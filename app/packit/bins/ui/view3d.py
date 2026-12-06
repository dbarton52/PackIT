"""The 3D preview: every printable part, built in the background with the same
code that writes the export files, so what you see is what you print."""

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPushButton, QStackedLayout, QVBoxLayout, QWidget

from .. import geometry as G
from .. import model as M
from .theme import C, KIND_COLORS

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
        self.shade = {}                 # key -> (verts by face, lambert per face)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, QThreadPool.globalInstance().maxThreadCount() - 1))
        self.sig = _Signals()
        self.sig.done.connect(self._built)
        self.dirty = True
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(220)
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
        self.all_levels = QCheckBox("All levels")
        self.all_levels.setChecked(True)
        self.loose = QCheckBox("Lids and dividers beside the drawer")
        self.loose.setChecked(True)
        self.plates = QCheckBox("Baseplates and trays")
        self.plates.setChecked(True)
        for cb in (self.all_levels, self.loose, self.plates):
            cb.toggled.connect(self.schedule)
            h.addWidget(cb)
        h.addStretch(1)
        self.progress = QLabel("")
        self.progress.setObjectName("Hint")
        h.addWidget(self.progress)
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
        inc = {"lids": self.loose.isChecked(), "dividers": self.loose.isChecked(),
               "baseplates": self.plates.isChecked(), "trays": self.plates.isChecked()}
        try:
            parts = G.parts_for(M.Doc(doc.snapshot()), inc)   # a copy: builds run in the background
        except Exception as e:
            self.status.emit("3D preview: %s" % e, True)
            parts = []
        if not self.all_levels.isChecked():
            parts = [p for p in parts if p["level"] == doc.cur]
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
            # light the downward-facing faces a little so undersides don't go black
            lam = np.maximum(lam, 0.36)
            s = (tri, lam.astype(np.float32))
            if len(self.shade) > 400:
                self.shade.clear()
            self.shade[key] = s
        return s

    def _draw(self):
        v = self.view
        for it in self.items:
            v.removeItem(it)
        self.items = []
        doc = self.host.doc
        D = doc.d["drawer"]
        self._drawer_items(D)
        sel = self.host.sel
        cur = doc.cur
        building = 0
        errors = []
        for key, p in self.parts.items():
            arr = self.cache.get(p) if self.cache.has(key) else None
            if arr is None:
                if self.cache.has(key) and p["meta"].get("error"):
                    errors.append(p["name"])
                building += 1
                continue
            tri, lam = self._shaded(key, arr)
            if len(tri) == 0:
                continue
            base = _rgb(KIND_COLORS.get(p["kind"], "#f1ebde"))
            if sel is not None and p["meta"].get("bin") == sel and p["level"] == cur and not p["meta"].get("loose"):
                base = base * 0.55 + _rgb(C["select"]) * 0.45
            cols = np.empty((len(tri), 4), np.float32)
            cols[:, :3] = np.clip(base[None, :] * lam[:, None], 0, 1)
            cols[:, 3] = 1.0
            # per-vertex colours: pyqtgraph's face-colour path mis-indexes flat meshes
            md = MeshData(vertexes=tri, vertexColors=np.repeat(cols[:, None, :], 3, axis=1))
            for (x, y, z) in p["instances"]:
                it = gl.GLMeshItem(meshdata=md, smooth=False, shader=None, drawEdges=False, glOptions="opaque")
                it.translate(x, y, z)
                v.addItem(it)
                self.items.append(it)
        if building:
            self.progress.setText("Building %d part%s…" % (building, "" if building == 1 else "s"))
        elif errors:
            self.progress.setText("Couldn't build: %s" % ", ".join(errors[:3]))
        else:
            n = sum(len(p["instances"]) for p in self.parts.values())
            self.progress.setText("%d parts, %d unique" % (n, len(self.parts)))
        self.frame()

    def _drawer_items(self, D):
        W, Dd, H = D["w"], D["d"], D["h"]
        floor = np.array([[0, 0, -0.6], [W, 0, -0.6], [W, Dd, -0.6], [0, 0, -0.6], [W, Dd, -0.6], [0, Dd, -0.6]],
                         np.float32).reshape(2, 3, 3)
        mat = _rgb(C["mat"])
        md = MeshData(vertexes=floor, vertexColors=np.array([[list(mat) + [1.0]] * 3] * 2, np.float32))
        it = gl.GLMeshItem(meshdata=md, smooth=False, shader=None, glOptions="opaque")
        self.view.addItem(it)
        self.items.append(it)
        pts = []
        for (a, b) in (((0, 0), (W, 0)), ((W, 0), (W, Dd)), ((W, Dd), (0, Dd)), ((0, Dd), (0, 0))):
            pts += [(a[0], a[1], 0), (b[0], b[1], 0), (a[0], a[1], H), (b[0], b[1], H)]
        for (x, y) in ((0, 0), (W, 0), (W, Dd), (0, Dd)):
            pts += [(x, y, 0), (x, y, H)]
        line = gl.GLLinePlotItem(pos=np.array(pts, np.float32), color=(0.29, 0.34, 0.37, 0.85), width=1.2,
                                 mode="lines", antialias=True)
        self.view.addItem(line)
        self.items.append(line)

    def frame(self, force=False):
        D = self.host.doc.d["drawer"]
        key = (D["w"], D["d"], D["h"])
        if not force and self._framed == key:
            return
        self._framed = key
        from pyqtgraph import Vector
        self.view.opts["center"] = Vector(D["w"] / 2, D["d"] / 2 + 30, D["h"] / 3)
        dist = max(D["w"], D["d"] * 1.25) * 1.05 + 60
        self.view.setCameraPosition(distance=dist, elevation=34, azimuth=-62)
