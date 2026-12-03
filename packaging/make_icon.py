"""Render the app mark to a multi-size Windows .ico (PNG entries)."""
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

sys.path.insert(0, sys.argv[2] if len(sys.argv) > 2 else "app")
app = QGuiApplication([])
from packit.ui.theme import APP_MARK_SVG  # noqa: E402

out = sys.argv[1]
pngs = []
for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
    img = QImage(s, s, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(APP_MARK_SVG.encode())).render(p)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    pngs.append((s, bytes(buf.data())))
with open(out, "wb") as fh:
    fh.write(struct.pack("<HHH", 0, 1, len(pngs)))
    off = 6 + 16 * len(pngs)
    for s, data in pngs:
        fh.write(struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), off))
        off += len(data)
    for _, data in pngs:
        fh.write(data)
print("wrote", out)
