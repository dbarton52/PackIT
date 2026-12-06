"""A synthetic phone photo of tools on Letter paper, for testing the photo tracer without real photos."""
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QPolygonF, QTransform, QLinearGradient, QBrush, QPainterPath, QPen
from PySide6.QtCore import QPointF, QRectF, Qt

W, H = 279.4, 215.9
TOOLS = [  # (kind, cx, cy, length, width, angle, colour)
    ("wrench", 105, 45, 160, 22, 8, (60, 64, 70)),
    ("driver", 105, 120, 170, 26, -5, (200, 40, 30)),
    ("plier", 232, 115, 140, 50, 80, (30, 30, 30)),
    ("bit", 60, 180, 50, 8, 30, (120, 120, 125)),
]

def tool_path(kind, L, Wd):
    p = QPainterPath()
    if kind == "driver":
        p.addRoundedRect(QRectF(-L/2, -Wd/2, L*0.45, Wd), 8, 8)
        p.addRect(QRectF(-L/2 + L*0.45 - 1, -3, L*0.55, 6))
    elif kind == "wrench":
        p.addRoundedRect(QRectF(-L/2 + 10, -Wd/4, L - 20, Wd/2), 4, 4)
        p.addEllipse(QPointF(-L/2 + 12, 0), Wd/2, Wd/2)
        p.addEllipse(QPointF(L/2 - 12, 0), Wd/2, Wd/2)
    else:
        p.addRoundedRect(QRectF(-L/2, -Wd/2, L, Wd), 5, 5)
    p.setFillRule(Qt.WindingFill)
    return p.simplified()

def scene(ppm=6, shadow=True):
    img = QImage(int(W*ppm), int(H*ppm), QImage.Format_RGB888)
    img.fill(QColor(246, 244, 238))
    p = QPainter(img); p.setRenderHint(QPainter.Antialiasing); p.scale(ppm, ppm)
    g = QLinearGradient(0, 0, W, H); g.setColorAt(0, QColor(255,255,255,0)); g.setColorAt(1, QColor(0,0,0,40))
    p.fillRect(QRectF(0,0,W,H), QBrush(g))
    truth = []
    for kind, cx, cy, L, Wd, ang, col in TOOLS:
        path = tool_path(kind, L, Wd)
        t = QTransform(); t.translate(cx, cy); t.rotate(ang)
        if shadow:
            ts = QTransform(); ts.translate(cx + 2.5, cy + 2.5); ts.rotate(ang)
            p.setPen(Qt.NoPen); p.setBrush(QColor(0,0,0,38)); p.drawPath(ts.map(path))
        p.setPen(Qt.NoPen); p.setBrush(QColor(*col)); p.drawPath(t.map(path))
        truth.append((kind, L, Wd, path.boundingRect()))
    p.end()
    return img, truth

def photo(scene_img, ppm=6, size=(2400, 1800), quad=((420, 260), (2050, 330), (2150, 1600), (300, 1520))):
    out = QImage(size[0], size[1], QImage.Format_RGB888)
    out.fill(QColor(92, 70, 52))
    p = QPainter(out); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
    g = QLinearGradient(0, 0, size[0], size[1]); g.setColorAt(0, QColor(110, 84, 60)); g.setColorAt(1, QColor(70, 52, 40))
    p.fillRect(out.rect(), QBrush(g))
    src = QPolygonF([QPointF(0,0), QPointF(scene_img.width(),0), QPointF(scene_img.width(), scene_img.height()), QPointF(0, scene_img.height())])
    dst = QPolygonF([QPointF(*q) for q in quad])
    t = QTransform(); QTransform.quadToQuad(src, dst, t)
    p.setTransform(t); p.drawImage(0, 0, scene_img); p.end()
    return out

def to_rgb(img):
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    a = np.frombuffer(img.constBits(), np.uint8, count=bpl*h).reshape(h, bpl)[:, :w*3]
    return a.reshape(h, w, 3).copy()

