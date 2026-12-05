"""The tool library: saved tool shapes on disk, and the drawing helpers the panels share.

Each saved tool is one small .bintool file (JSON) in the user's PackIT folder,
%APPDATA%\\PackIT\\Tools on Windows, so tools survive updates and can be copied to
another PC.
"""

import json
import os
import re
import traceback

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .. import toolshape as TS


def library_dir():
    d = os.environ.get("PACKIT_TOOLS") or os.environ.get("BINMAKER_TOOLS")
    if not d:
        base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
        d = os.path.join(base, "PackIT", "Tools")
        os.makedirs(d, exist_ok=True)
        _bring_binmaker_tools(os.path.join(base, "BinMaker", "Tools"), d)
    os.makedirs(d, exist_ok=True)
    return d


def _bring_binmaker_tools(src, dst):
    """Once: copy the tools saved in BinMaker, which PackIT replaces, into PackIT's library."""
    mark = os.path.join(dst, ".from-binmaker")
    if os.path.exists(mark) or not os.path.isdir(src):
        return
    import shutil
    try:
        for name in os.listdir(src):
            if name.lower().endswith(".bintool") and not os.path.exists(os.path.join(dst, name)):
                shutil.copy2(os.path.join(src, name), os.path.join(dst, name))
        with open(mark, "w", encoding="utf-8") as fh:
            fh.write("Tools from BinMaker were copied here once. Delete this file to copy them again.\n")
    except OSError:
        pass


def _slug(name):
    s = re.sub(r"[^A-Za-z0-9]+", "-", name or "tool").strip("-").lower()
    return (s or "tool")[:40]


def _path_for(shape):
    return os.path.join(library_dir(), "%s-%s.bintool" % (_slug(shape.get("name")), shape["id"][2:]))


def load_all():
    """Every saved tool, sorted by category then name. Unreadable files are skipped."""
    out = []
    try:
        names = os.listdir(library_dir())
    except OSError:
        return out
    for n in names:
        if not n.lower().endswith(".bintool"):
            continue
        p = os.path.join(library_dir(), n)
        try:
            with open(p, encoding="utf-8") as fh:
                s = TS.load_text(fh.read())
            s["_file"] = p
            out.append(s)
        except Exception:
            traceback.print_exc()
    cats = {c: i for i, c in enumerate(TS.CATEGORIES)}
    out.sort(key=lambda s: (cats.get(s.get("category"), 99), (s.get("name") or "").lower()))
    return out


def find(tool_id):
    return next((s for s in load_all() if s["id"] == tool_id), None)


def save(shape):
    """Write a tool to the library (replacing an older copy with the same id)."""
    s = {k: v for k, v in shape.items() if not k.startswith("_")}
    old = find(s["id"])
    path = _path_for(s)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(TS.save_text(s))
    os.replace(tmp, path)
    if old and old.get("_file") and os.path.normcase(old["_file"]) != os.path.normcase(path):
        try:
            os.remove(old["_file"])
        except OSError:
            pass
    return path


def delete(tool_id):
    s = find(tool_id)
    if s and s.get("_file"):
        os.remove(s["_file"])
        return True
    return False


def import_file(path):
    with open(path, encoding="utf-8") as fh:
        s = TS.load_text(fh.read())
    save(s)
    return s


def export_file(shape, path):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(TS.save_text({k: v for k, v in shape.items() if not k.startswith("_")}))


# ------------------------------------------------------------------ drawing
def outline_path(polys, to_screen):
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for ring in polys:
        for k, (x, y) in enumerate(ring):
            q = to_screen(x, y)
            path.moveTo(q) if k == 0 else path.lineTo(q)
        path.closeSubpath()
    return path


def fit_transform(polys, rect, pad=3.0):
    """A function (x, y) mm -> screen point that fits the polygons into rect (y up)."""
    pts = [p for poly in polys for p in poly] or [(0, 0), (1, 1)]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    s = min((rect.width() - 2 * pad) / max(x1 - x0, 1e-6), (rect.height() - 2 * pad) / max(y1 - y0, 1e-6))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = rect.center().x(), rect.center().y()
    return (lambda x, y: QPointF(rx + (x - cx) * s, ry - (y - cy) * s)), s


class ToolThumb(QWidget):
    """A tool's outline, drawn to fit."""

    def __init__(self, shape, w=38, h=34, parent=None):
        super().__init__(parent)
        self.shape = shape
        self.setFixedSize(w, h)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#e3ecd6"))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 5, 5)
        polys = self.shape.get("outline") or []
        if not polys:
            return
        f, _ = fit_transform(polys, QRectF(2, 2, self.width() - 4, self.height() - 4))
        p.setPen(QPen(QColor("#33483c"), 1))
        p.setBrush(QColor("#5b7a62"))
        p.drawPath(outline_path(polys, f))


def describe(shape, doc_d=None):
    from .. import model as M
    L, W, H = shape.get("size") or (0, 0, 0)
    src = (shape.get("source") or {}).get("type", "")
    how = {"scan": "3D scan", "photo": "photos", "template": "measurements"}.get(src, "")
    if doc_d is not None:
        dims = "%s × %s × %s %s" % (M.to_units(doc_d, L), M.to_units(doc_d, W), M.to_units(doc_d, H), M.unit_label(doc_d))
    else:
        dims = "%.0f × %.0f × %.0f mm" % (L, W, H)
    return dims + (" · from %s" % how if how else "")


def dumps_for_clipboard(shape):
    return json.dumps(shape)
