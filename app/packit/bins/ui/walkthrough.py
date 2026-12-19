"""The Custom tool bin walkthrough: a step-by-step guide, one screen per step, showing how to make a bin
shaped to your tools from a Pika scan or from phone photos.

Each step has a small looping animation drawn with QPainter (a mock of the PackIT screen or of the
scanning and photo setup, with a pointer showing what to click) and text saying what to do. The
animations are pictures only: clicking them does nothing. The person moves on with the Next button."""

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .theme import C, KIND_COLORS, app_font

W, H = 640.0, 330.0          # the drawing's own coordinates; it scales to fit the widget


# ------------------------------------------------------------------ timing helpers
def ease(k):
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


def span(t, a, b):
    """0 before a, 1 after b, eased in between."""
    if b <= a:
        return 1.0 if t >= a else 0.0
    return ease((t - a) / (b - a))


def path(t, keys):
    """Where the pointer is at time t, moving between (time, (x, y)) keyframes."""
    if t <= keys[0][0]:
        return QPointF(*keys[0][1])
    for (t0, p0), (t1, p1) in zip(keys, keys[1:]):
        if t <= t1:
            k = span(t, t0, t1)
            return QPointF(p0[0] + (p1[0] - p0[0]) * k, p0[1] + (p1[1] - p0[1]) * k)
    return QPointF(*keys[-1][1])


def pressed(t, tc, d=0.18):
    return tc <= t < tc + d


def typed(t, text, a, b):
    """The part of text typed so far between times a and b."""
    if t < a:
        return ""
    return text[:int(len(text) * min(1.0, (t - a) / max(0.01, b - a)))]


# ------------------------------------------------------------------ drawing kit
def _r(r):
    return QRectF(r) if isinstance(r, QRectF) else QRectF(*r)


def _font(p, pt, bold=False):
    f = app_font(pt)
    f.setBold(bold)
    p.setFont(f)


def text(p, r, s, pt=8.5, color=None, bold=False, align=Qt.AlignLeft | Qt.AlignVCenter):
    _font(p, pt, bold)
    p.setPen(QColor(color or C["ink"]))
    p.drawText(_r(r) if not isinstance(r, QRectF) else r, int(align) | int(Qt.TextWordWrap), s)


def window(p, r, title, body=None):
    r = _r(r)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor(body or C["panel"]))
    p.drawRoundedRect(r, 6, 6)
    bar = QRectF(r.x(), r.y(), r.width(), 22)
    path_ = QPainterPath()
    path_.addRoundedRect(bar, 6, 6)
    path_.addRect(QRectF(r.x(), r.y() + 12, r.width(), 10))
    p.fillPath(path_.simplified(), QColor(C["shell2"]))
    text(p, (r.x() + 10, r.y(), r.width() - 20, 22), title, 8, C["ink2"], True)
    for i, col in enumerate(("#c9d0d4", "#c9d0d4", "#c9d0d4")):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(r.right() - 14 - i * 13, r.y() + 11), 4, 4)
    return r


def button(p, r, label, kind="normal", down=False, glow=0.0, pt=8):
    r = _r(r)
    if glow > 0:
        p.setPen(Qt.NoPen)
        c = QColor(C["select"])
        c.setAlphaF(0.25 + 0.35 * glow)
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 7, 7)
    if kind == "primary":
        fill, edge, ink = QColor(C["accent"]), QColor(C["accentHi"]), "#ffffff"
    elif kind == "dashed":
        fill, edge, ink = QColor(C["panel"]), QColor(C["line2"]), C["ink2"]
    else:
        fill, edge, ink = QColor("#ffffff"), QColor(C["line2"]), C["ink"]
    if down:
        fill = fill.darker(115)
    pen = QPen(edge, 1)
    if kind == "dashed":
        pen.setStyle(Qt.DashLine)
    p.setPen(pen)
    p.setBrush(fill)
    p.drawRoundedRect(r, 4, 4)
    text(p, r, label, pt, ink, kind == "primary", Qt.AlignCenter)
    return r


def field(p, r, value, caret=False, glow=0.0, unit=None):
    r = _r(r)
    if glow > 0:
        c = QColor(C["select"])
        c.setAlphaF(0.25 + 0.35 * glow)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 6, 6)
    p.setPen(QPen(QColor(C["accent"] if caret else C["line2"]), 1))
    p.setBrush(QColor(C["field"]))
    p.drawRoundedRect(r, 3, 3)
    inner = r.adjusted(6, 0, -(26 if unit else 6), 0)
    text(p, inner, value, 8, C["ink"])
    if caret:
        _font(p, 8)
        x = inner.x() + p.fontMetrics().horizontalAdvance(value) + 1
        p.setPen(QPen(QColor(C["ink"]), 1))
        p.drawLine(QPointF(x, r.y() + 5), QPointF(x, r.bottom() - 5))
    if unit:
        text(p, (r.right() - 24, r.y(), 20, r.height()), unit, 7.5, C["ink3"], align=Qt.AlignRight | Qt.AlignVCenter)
    return r


def label(p, x, y, s, pt=8, color=None, bold=False, w=200):
    text(p, (x, y, w, 16), s, pt, color or C["ink2"], bold)


def combo(p, r, value, glow=0.0):
    r = field(p, r, value, glow=glow)
    p.setPen(QPen(QColor(C["ink2"]), 1.3))
    cx, cy = r.right() - 10, r.center().y()
    p.drawPolyline(QPolygonF([QPointF(cx - 4, cy - 2), QPointF(cx, cy + 2), QPointF(cx + 4, cy - 2)]))
    return r


def menu(p, x, y, items, hi=-1, w=190):
    h = 22 * len(items) + 8
    r = QRectF(x, y, w, h)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 40))
    p.drawRoundedRect(r.translated(2, 3), 5, 5)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(r, 5, 5)
    for i, s in enumerate(items):
        ir = QRectF(x + 4, y + 4 + 22 * i, w - 8, 22)
        if s == "-":
            p.setPen(QPen(QColor(C["line"]), 1))
            p.drawLine(QPointF(ir.x() + 4, ir.center().y()), QPointF(ir.right() - 4, ir.center().y()))
            continue
        if i == hi:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accentWash"]))
            p.drawRoundedRect(ir, 3, 3)
        text(p, ir.adjusted(8, 0, 0, 0), s, 8, C["ink"], i == hi)
    return r


def checkbox(p, x, y, s, on, glow=0.0):
    r = QRectF(x, y, 13, 13)
    if glow > 0:
        c = QColor(C["select"])
        c.setAlphaF(0.25 + 0.35 * glow)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 4, 4)
    p.setPen(QPen(QColor(C["accentHi"] if on else C["line2"]), 1))
    p.setBrush(QColor(C["accent"] if on else "#ffffff"))
    p.drawRoundedRect(r, 2, 2)
    if on:
        p.setPen(QPen(QColor("#ffffff"), 1.8))
        p.drawPolyline(QPolygonF([QPointF(x + 3, y + 7), QPointF(x + 5.5, y + 9.5), QPointF(x + 10, y + 4)]))
    text(p, (x + 19, y - 2, 240, 17), s, 8, C["ink"])


def pointer(p, pos, down=False):
    """The mouse pointer, with a ring when it clicks."""
    if down:
        p.setPen(QPen(QColor(C["select"]), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(pos, 11, 11)
    arrow = QPolygonF([QPointF(0, 0), QPointF(0, 17), QPointF(4.5, 13), QPointF(7.5, 20), QPointF(10, 19),
                       QPointF(7, 12), QPointF(12.5, 12)])
    arrow.translate(pos)
    p.setPen(QPen(QColor("#ffffff"), 1.4))
    p.setBrush(QColor("#111111"))
    p.drawPolygon(arrow)


def ripple(p, pos, t, tc):
    """An expanding ring just after a click at time tc."""
    k = (t - tc) / 0.45
    if 0 <= k <= 1:
        c = QColor(C["select"])
        c.setAlphaF(0.8 * (1 - k))
        p.setPen(QPen(c, 2.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(pos, 6 + 18 * k, 6 + 18 * k)


def callout(p, x, y, s, w=170):
    """A small yellow note pointing at something."""
    r = QRectF(x, y, w, 34)
    p.setPen(QPen(QColor("#d9a520"), 1))
    p.setBrush(QColor("#fff4cf"))
    p.drawRoundedRect(r, 5, 5)
    text(p, r.adjusted(8, 2, -6, -2), s, 7.5, "#5b4300")


def pulse(t, speed=3.0):
    return 0.5 + 0.5 * math.sin(t * speed)


# ------------------------------------------------------------------ the tools drawn in the pictures
def screwdriver(p, cx, cy, length=150, angle=0.0, scale=1.0, color="#d9452b", outline=False):
    p.save()
    p.translate(cx, cy)
    p.rotate(angle)
    p.scale(scale, scale)
    L = length
    handle = QPainterPath()
    handle.addRoundedRect(QRectF(-L / 2, -11, L * 0.42, 22), 9, 9)
    shaft = QPainterPath()
    shaft.addRect(QRectF(-L / 2 + L * 0.42, -3, L * 0.52, 6))
    tip = QPainterPath()
    tip.moveTo(L / 2 - L * 0.06, -3)
    tip.lineTo(L / 2, -1)
    tip.lineTo(L / 2, 1)
    tip.lineTo(L / 2 - L * 0.06, 3)
    if outline:
        p.setPen(QPen(QColor(C["accent"]), 2.2 / scale))
        p.setBrush(Qt.NoBrush)
        p.drawPath(handle.united(shaft).united(tip))
    else:
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        p.setBrush(QColor(color))
        p.drawPath(handle)
        p.setBrush(QColor("#b8c0c5"))
        p.drawPath(shaft.united(tip))
        p.setPen(QPen(QColor(255, 255, 255, 90), 2))
        p.drawLine(QPointF(-L / 2 + 8, -5), QPointF(-L / 2 + L * 0.38, -5))
    p.restore()


def wrench(p, cx, cy, length=140, angle=0.0, color="#aeb6bb", scale=1.0, outline=False):
    p.save()
    p.translate(cx, cy)
    p.rotate(angle)
    p.scale(scale, scale)
    L = length
    body = QPainterPath()
    body.addRoundedRect(QRectF(-L / 2 + 10, -6, L - 20, 12), 5, 5)
    body.addEllipse(QPointF(-L / 2 + 10, 0), 14, 14)
    body.addEllipse(QPointF(L / 2 - 10, 0), 13, 13)
    body = body.simplified()
    jaw = QPainterPath()
    jaw.addRect(QRectF(L / 2 - 6, -6, 22, 12))
    ring = QPainterPath()
    ring.addEllipse(QPointF(-L / 2 + 10, 0), 7, 7)
    shape = body.subtracted(jaw).subtracted(ring)
    if outline:
        p.setPen(QPen(QColor(C["accent"]), 2.2 / scale))
        p.setBrush(Qt.NoBrush)
        p.drawPath(body.subtracted(jaw))
    else:
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.setBrush(QColor(color))
        p.drawPath(shape)
    p.restore()


def marker_sheet(p, r, tilt=0.0):
    """The printed sheet: a strip of square markers along the top and bottom and a 100 mm check line."""
    r = _r(r)
    p.save()
    if tilt:
        p.translate(r.center())
        p.rotate(tilt)
        p.translate(-r.center())
    p.setPen(QPen(QColor("#bfc6ca"), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(r)
    n = 8
    s = min(16.0, r.width() / (n * 1.6))
    for row_y in (r.y() + 6, r.bottom() - 6 - s):
        for i in range(n):
            x = r.x() + 8 + i * (r.width() - 16 - s) / (n - 1)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#111111"))
            p.drawRect(QRectF(x, row_y, s, s))
            p.setBrush(QColor("#ffffff"))
            seed = (i * 7 + int(row_y)) % 5
            p.drawRect(QRectF(x + s * 0.3, row_y + s * (0.2 + 0.1 * seed), s * 0.25, s * 0.25))
    pen = QPen(QColor("#8a9599"), 1, Qt.DashLine)
    p.setPen(pen)
    p.drawLine(QPointF(r.x() + 10, r.y() + 2 * s + 6), QPointF(r.right() - 10, r.y() + 2 * s + 6))
    p.drawLine(QPointF(r.x() + 10, r.bottom() - 2 * s - 6), QPointF(r.right() - 10, r.bottom() - 2 * s - 6))
    p.restore()
    return r


def phone(p, cx, cy, flash=0.0):
    r = QRectF(cx - 30, cy - 52, 60, 104)
    p.setPen(QPen(QColor("#2b3236"), 2))
    p.setBrush(QColor("#3a4246"))
    p.drawRoundedRect(r, 9, 9)
    scr = r.adjusted(4, 10, -4, -10)
    p.setBrush(QColor("#cfe3f0") if flash <= 0 else QColor(255, 255, 255))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(scr, 3, 3)
    p.setPen(QPen(QColor("#3a4246"), 1))
    p.drawLine(QPointF(scr.center().x() - 8, scr.center().y()), QPointF(scr.center().x() + 8, scr.center().y()))
    p.drawLine(QPointF(scr.center().x(), scr.center().y() - 8), QPointF(scr.center().x(), scr.center().y() + 8))
    if flash > 0:
        c = QColor(255, 255, 220)
        c.setAlphaF(0.7 * flash)
        p.setBrush(c)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), 60 * flash + 20, 60 * flash + 20)


def turntable(p, cx, cy, angle, rx=120.0):
    ry = rx / 4
    p.setPen(QPen(QColor("#2d3438"), 1))
    p.setBrush(QColor("#4a5357"))
    p.drawEllipse(QPointF(cx, cy + 8), rx, ry)
    p.setBrush(QColor("#2f3639"))
    p.drawEllipse(QPointF(cx, cy), rx, ry)
    for i in range(14):
        a = math.radians(angle + i * 360 / 14)
        x, y = cx + rx * 0.83 * math.cos(a), cy + ry * 0.8 * math.sin(a)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#e8eef0"))
        p.drawEllipse(QPointF(x, y), 3.2, 2.0)


def pika(p, cx, cy, beam=0.0, angle=-20):
    p.save()
    p.translate(cx, cy)
    p.rotate(angle)
    if beam > 0:
        g = QLinearGradient(0, 0, 0, 150)
        c = QColor(120, 200, 255)
        c.setAlphaF(0.35 * beam)
        g.setColorAt(0, c)
        c2 = QColor(120, 200, 255, 0)
        g.setColorAt(1, c2)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawPolygon(QPolygonF([QPointF(-8, 10), QPointF(8, 10), QPointF(55, 150), QPointF(-55, 150)]))
    p.setPen(QPen(QColor("#1d2326"), 1.5))
    p.setBrush(QColor("#22292c"))
    p.drawRoundedRect(QRectF(-7, -70, 14, 46), 5, 5)
    p.setBrush(QColor("#30383c"))
    p.drawRoundedRect(QRectF(-16, -30, 32, 44), 7, 7)
    p.setBrush(QColor("#7fc9ff"))
    p.setPen(Qt.NoPen)
    for dx in (-8, 0, 8):
        p.drawEllipse(QPointF(dx, 8), 2.6, 2.6)
    p.restore()


# ------------------------------------------------------------------ mock PackIT screens
def app_shell(p, menu_hi=None):
    """The main window: menu bar, library on the left, the drawer in the middle, properties on the right."""
    window(p, (8, 8, W - 16, H - 16), "PackIT", C["shell"])
    x = 18
    for i, m in enumerate(("File", "Edit", "View", "Layout", "Tools", "Help")):
        r = QRectF(x, 32, 44, 18)
        if menu_hi == m:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accentWash"]))
            p.drawRoundedRect(r, 3, 3)
        text(p, r, m, 8, C["ink"], menu_hi == m, Qt.AlignCenter)
        x += 46
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(C["panel"]))
    p.drawRect(QRectF(14, 54, 150, H - 68))
    p.drawRect(QRectF(W - 164, 54, 150, H - 68))
    p.setBrush(QColor(C["stage"]))
    p.drawRect(QRectF(168, 54, W - 336, H - 68))
    drawer = QRectF(188, 72, W - 376, H - 104)
    p.setBrush(QColor(C["mat"]))
    p.setPen(QPen(QColor(C["matDeep"]), 2))
    p.drawRoundedRect(drawer, 4, 4)
    p.setPen(QPen(QColor(255, 255, 255, 25), 1))
    for gx in range(int(drawer.x()) + 21, int(drawer.right()), 21):
        p.drawLine(QPointF(gx, drawer.y()), QPointF(gx, drawer.bottom()))
    for gy in range(int(drawer.y()) + 21, int(drawer.bottom()), 21):
        p.drawLine(QPointF(drawer.x(), gy), QPointF(drawer.right(), gy))
    label(p, 22, 58, "Bins", 8.5, C["ink"], True)
    label(p, W - 156, 58, "Properties", 8.5, C["ink"], True)
    return drawer


def lib_card(p, r, title, sub, color, glow=0.0):
    r = _r(r)
    if glow > 0:
        c = QColor(C["select"])
        c.setAlphaF(0.25 + 0.35 * glow)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)
    p.setPen(QPen(QColor(C["line"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(r, 4, 4)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(r.x() + 6, r.y() + 6, 22, r.height() - 12), 3, 3)
    text(p, (r.x() + 34, r.y() + 3, r.width() - 38, 15), title, 7.5, C["ink"], True)
    text(p, (r.x() + 34, r.y() + 17, r.width() - 38, 13), sub, 6.5, C["ink3"])
    return r


def library_tools(p, glow_tray=0.0, glow_tool=0.0, with_tool=True):
    label(p, 22, 78, "TOOL TRAYS", 6.5, C["ink3"], True)
    tray = lib_card(p, (20, 94, 138, 34), "Gridfinity tool tray", "Pockets for your tools", KIND_COLORS["gf"], glow_tray)
    lib_card(p, (20, 132, 138, 34), "Flat tool tray", "Any size", KIND_COLORS["fixed"])
    label(p, 22, 174, "MY TOOLS", 6.5, C["ink3"], True)
    tool = None
    if with_tool:
        tool = lib_card(p, (20, 190, 138, 34), "#2 Phillips", "200 × 32 mm", KIND_COLORS["tool"], glow_tool)
    return tray, tool


def maker_window(p, title):
    return window(p, (30, 18, W - 60, H - 36), title)


def tray_editor_shell(p, n_tools=1, placed=None, sel=False, walls_glow=0.0, finger_glow=0.0, apply_glow=0.0,
                      apply_down=False, channel=False, size_glow=0.0, add_glow=0.0, add_down=False):
    window(p, (14, 14, W - 28, H - 28), "Tool tray")
    label(p, 26, 42, "My tools", 8, C["ink"], True)
    lst = QRectF(24, 60, 124, 150)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(lst)
    for i, name in enumerate(("#2 Phillips", "10 mm wrench")[:max(1, n_tools)]):
        ir = QRectF(26, 62 + 30 * i, 120, 28)
        if i == 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accentWash"]))
            p.drawRect(ir)
        if i == 0:
            screwdriver(p, ir.x() + 22, ir.center().y(), 60, 0, 0.5)
        else:
            wrench(p, ir.x() + 22, ir.center().y(), 140, scale=0.28)
        text(p, ir.adjusted(46, 0, 0, 0), name, 7, C["ink"])
    button(p, (24, 216, 124, 22), "Add to bin", "primary", add_down, add_glow, 7.5)
    button(p, (24, 242, 124, 22), "New tool…", pt=7.5)
    # the bin
    canvas = QRectF(160, 40, 290, 230)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(C["stage"]))
    p.drawRect(canvas)
    binr = QRectF(185, 70, 240, 150)
    p.setPen(QPen(QColor("#8a8fa0"), 2))
    p.setBrush(QColor(KIND_COLORS["gf"]))
    p.drawRoundedRect(binr, 8, 8)
    if channel:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 35))
        p.drawRect(QRectF(binr.x() + 6, binr.center().y() - 10, binr.width() - 12, 20))
    for i, (x, y, ang, kind) in enumerate(placed or []):
        p.save()
        if kind == "sd":
            screwdriver(p, x, y, 170, ang, 1.0, KIND_COLORS["gf"])
            screwdriver(p, x, y, 170, ang, 1.0, outline=True)
            screwdriver(p, x, y, 162, ang, 0.95)
        else:
            wrench(p, x, y, 156, ang, scale=1.04, outline=True)
            wrench(p, x, y, 150, ang)
        p.restore()
        if sel and i == 0:
            p.setPen(QPen(QColor(C["select"]), 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(x - 90, y - 16, 180, 32))
    button(p, (172, 276, 70, 22), "Arrange", pt=7.5)
    button(p, (248, 276, 140, 22), "Size the bin to the tools", glow=size_glow, pt=7.5)
    # settings
    sx = 462
    label(p, sx, 42, "Selected tool", 8, C["ink"], True)
    label(p, sx, 62, "Sinks in by", 7.5)
    field(p, (sx + 70, 60, 84, 18), "", unit="mm")
    label(p, sx, 84, "Finger room", 7.5)
    combo(p, (sx + 70, 82, 84, 18), "Notches", finger_glow)
    label(p, sx, 116, "The bin", 8, C["ink"], True)
    label(p, sx, 136, "Outer walls", 7.5)
    combo(p, (sx + 70, 134, 84, 18), "Stackable", walls_glow)
    label(p, sx, 158, "Tool tops", 7.5)
    combo(p, (sx + 70, 156, 84, 18), "Own depth")
    label(p, sx, 180, "Channel", 7.5)
    combo(p, (sx + 70, 178, 84, 18), "Left to right" if channel else "None")
    button(p, (sx + 6, 276, 70, 22), "Cancel", pt=7.5)
    button(p, (sx + 82, 276, 72, 22), "Apply", "primary", apply_down, apply_glow, 7.5)
    return binr


# ------------------------------------------------------------------ the scenes, one per step
def s_choose(p, t):
    """Opening picture: a tool, two ways in, and a bin with a tool-shaped pocket."""
    p.fillRect(QRectF(0, 0, W, H), QColor(C["shell"]))
    pika(p, 120, 95, 0.6 + 0.4 * pulse(t, 2), -10)
    turntable(p, 120, 230, t * 30, 90)
    screwdriver(p, 120, 224, 120, 0, 0.8)
    marker_sheet(p, (230, 170, 180, 110))
    screwdriver(p, 320, 225, 140, 0, 0.9)
    phone(p, 320, 95, max(0.0, math.sin(t * 2.2)) if (t % 3) < 0.6 else 0)
    k = span(t % 4, 0.3, 1.5)
    p.setPen(QPen(QColor(C["ink3"]), 2))
    p.drawLine(QPointF(430, 165), QPointF(470, 165))
    p.drawPolyline(QPolygonF([QPointF(463, 158), QPointF(470, 165), QPointF(463, 172)]))
    binr = QRectF(485, 105, 130, 120)
    p.setPen(QPen(QColor("#8a8fa0"), 2))
    p.setBrush(QColor(KIND_COLORS["gf"]))
    p.drawRoundedRect(binr, 8, 8)
    screwdriver(p, 550, 145, 112, 0, 1.0, outline=True)
    screwdriver(p, 550, 185, 112, 0, 1.0, outline=True)
    screwdriver(p, 550, 145 - 30 * (1 - k), 106, 0, 0.95)
    text(p, (60, 290, 120, 20), "Pika scan", 9, C["ink"], True, Qt.AlignCenter)
    text(p, (260, 290, 120, 20), "Phone photos", 9, C["ink"], True, Qt.AlignCenter)
    text(p, (490, 290, 120, 20), "Your bin", 9, C["ink"], True, Qt.AlignCenter)


def s_pika_scan(p, t):
    p.fillRect(QRectF(0, 0, W, H), QColor("#dfe4e6"))
    p.fillRect(QRectF(0, 210, W, H - 210), QColor("#c7cdd0"))
    turntable(p, 260, 230, t * 40)
    screwdriver(p, 260, 222, 160, 8 * math.sin(math.radians(t * 40)), 1.0)
    a = t * 0.9
    sx, sy = 260 + 190 * math.cos(a), 95 + 25 * math.sin(a)
    pika(p, sx, sy, 0.8, -math.degrees(math.atan2(260 - sx, 150)) * 0.6)
    callout(p, 440, 40, "Markers on the turntable keep the scan lined up", 180)
    callout(p, 440, 84, "Scan the top, flip the tool, scan the underside", 180)
    callout(p, 440, 128, "Merge both in Creality Scan, crop the table", 180)
    k = span(t, 6, 7)
    if k > 0:
        r = QRectF(440, 180, 180, 60)
        p.setPen(QPen(QColor(C["line2"]), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(r, 5, 5)
        text(p, r.adjusted(10, 4, -6, -30), "Export mesh", 8, C["ink"], True)
        button(p, (r.x() + 10, r.y() + 30, 70, 20), "STL", "primary", pt=7.5)
        text(p, (r.x() + 88, r.y() + 30, 90, 20), "Units: mm", 7.5, C["ink2"])


def _menu_open(p, t, item_index, items, t_open=1.2, t_pick=2.6, start=(330, 250)):
    """The pointer goes to the Tools menu, opens it and picks an item."""
    tools_x = 18 + 46 * 4 + 22
    pos = path(t, [(0, start), (t_open - 0.1, (tools_x, 42)), (t_pick - 0.5, (tools_x, 42)),
                   (t_pick - 0.05, (tools_x + 40, 58 + 22 * item_index + 12))])
    app_shell(p, "Tools" if t >= t_open else None)
    library_tools(p, with_tool=False)
    if t_open <= t < t_pick + 0.6:
        menu(p, tools_x - 22, 52, items, item_index if t > t_pick - 0.5 else -1, 220)
    ripple(p, pos, t, t_open)
    ripple(p, pos, t, t_pick)
    return pos


TOOLS_MENU = ["Add a tool from a 3D scan…", "Add tools from photos…", "Add tools from measurements…",
              "Import a tool file…", "-", "Print the marker sheet…", "Open the tools folder"]


def s_open_scan(p, t):
    pos = _menu_open(p, t, 0, TOOLS_MENU)
    if t >= 3.2:
        k = span(t, 3.2, 3.6)
        p.setOpacity(k)
        maker_window(p, "Add a tool from a 3D scan")
        button(p, (44, 50, 90, 24), "Load scan…")
        p.setOpacity(1)
    pointer(p, pos, pressed(t, 1.2) or pressed(t, 2.6))


def s_load_scan(p, t):
    maker_window(p, "Add a tool from a 3D scan")
    pos = path(t, [(0, (300, 220)), (1.0, (88, 62)), (2.6, (88, 62)), (3.3, (330, 150)), (4.0, (330, 150)),
                   (4.6, (520, 268))])
    loaded = t >= 2.2
    button(p, (44, 50, 90, 24), "Load scan…", down=pressed(t, 1.2), glow=0 if t > 1.2 else pulse(t))
    text(p, (144, 50, 300, 24), "screwdriver.stl  ·  200 × 32 × 32 mm" if loaded else
         "No scan loaded. STL, OBJ, 3MF or PLY, in millimetres.", 7.5, C["ink2"])
    view = QRectF(44, 86, 360, 200)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    if 1.3 <= t < 2.2:
        d = window(p, (120, 110, 260, 120), "Open")
        for i, f in enumerate(("screwdriver.stl", "pliers.stl", "wrench-10mm.stl")):
            ir = QRectF(d.x() + 10, d.y() + 30 + 22 * i, d.width() - 20, 20)
            if i == 0:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(C["accentWash"]))
                p.drawRect(ir)
            text(p, ir.adjusted(6, 0, 0, 0), f, 7.5)
    if loaded:
        k = span(t, 2.2, 2.8)
        label(p, 54, 92, "From above", 7, C["ink3"])
        screwdriver(p, 224, 140, 260 * (0.8 + 0.2 * k), 0, 0.9)
        label(p, 54, 196, "From the side: the underside curve is kept", 7, C["ink3"], w=300)
        p.setPen(QPen(QColor(C["accent"]), 2))
        pth = QPainterPath(QPointF(110, 260))
        pth.cubicTo(QPointF(120, 230), QPointF(190, 230), QPointF(200, 252))
        pth.lineTo(QPointF(340, 254))
        p.drawPath(pth)
    sx = 420
    for i, s in enumerate(("Lay flat", "X 90°", "Y 90°", "Upside down")):
        button(p, (sx + (i % 2) * 88, 92 + (i // 2) * 28, 82, 22), s, pt=7.5)
    checkbox(p, sx, 160, "Keep holes through the tool", False)
    label(p, sx, 186, "Name", 7.5)
    field(p, (sx + 46, 184, 124, 18), "#2 Phillips" if t > 4 else "")
    button(p, (sx + 6, 250, 70, 24), "Cancel", pt=7.5)
    button(p, (sx + 82, 250, 104, 24), "Save to my tools", "primary", pt=7)
    ripple(p, pos, t, 1.2)
    pointer(p, pos, pressed(t, 1.2))


def s_orient(p, t):
    maker_window(p, "Add a tool from a 3D scan")
    button(p, (44, 50, 90, 24), "Load scan…")
    text(p, (144, 50, 300, 24), "screwdriver.stl  ·  200 × 32 × 32 mm", 7.5, C["ink2"])
    view = QRectF(44, 86, 360, 200)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    sx = 420
    pos = path(t, [(0, (300, 260)), (1.0, (sx + 41, 103)), (2.6, (sx + 41, 103)), (3.4, (sx + 129, 131))])
    ang = 55 * (1 - span(t, 1.2, 2.0))
    flip = span(t, 3.6, 4.3)
    screwdriver(p, 224, 170, 240, ang, 0.9 * (1 - 0.15 * math.sin(math.pi * flip)))
    for i, s in enumerate(("Lay flat", "X 90°", "Y 90°", "Upside down")):
        r = (sx + (i % 2) * 88, 92 + (i // 2) * 28, 82, 22)
        g = pulse(t) if (i == 0 and t < 1.2) or (i == 3 and 2.6 < t < 3.6) else 0
        button(p, r, s, down=(i == 0 and pressed(t, 1.2)) or (i == 3 and pressed(t, 3.6)), glow=g, pt=7.5)
    callout(p, 60, 240, "Lay flat rests it like it lies on a table. Upside down if the bottom faces up.", 330)
    checkbox(p, sx, 160, "Keep holes through the tool", False)
    ripple(p, pos, t, 1.2)
    ripple(p, pos, t, 3.6)
    pointer(p, pos, pressed(t, 1.2) or pressed(t, 3.6))


def s_check_size(p, t):
    maker_window(p, "Add a tool from a 3D scan")
    view = QRectF(44, 50, 360, 236)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    screwdriver(p, 224, 150, 240, 0, 0.9)
    # calipers over the tool
    k = span(t, 0.3, 1.5)
    p.setPen(QPen(QColor("#6d777c"), 2))
    p.drawLine(QPointF(116, 110), QPointF(116 + 216 * k, 110))
    p.drawLine(QPointF(116, 102), QPointF(116, 128))
    p.drawLine(QPointF(116 + 216 * k, 102), QPointF(116 + 216 * k, 128))
    if k >= 1:
        text(p, (190, 84, 100, 18), "199.6 mm", 8, C["ink"], True, Qt.AlignCenter)
    sx = 420
    label(p, sx, 60, "Check a size", 7.5, C["ink"], True)
    combo(p, (sx, 80, 80, 20), "Length")
    v = typed(t, "199.6", 2.2, 3.2)
    pos = path(t, [(0, (300, 240)), (1.8, (sx + 150, 90)), (4.0, (sx + 150, 90)), (4.8, (sx + 134, 262))])
    field(p, (sx + 86, 80, 96, 20), v or "", caret=2.0 < t < 4, glow=pulse(t) if t < 2 else 0, unit="mm")
    if t > 3.4:
        callout(p, sx, 110, "The scan is scaled to match your calipers.", 180)
    label(p, sx, 160, "Name", 7.5)
    field(p, (sx + 46, 158, 124, 18), "#2 Phillips")
    label(p, sx, 184, "Group", 7.5)
    combo(p, (sx + 46, 182, 124, 18), "Screwdrivers")
    button(p, (sx + 6, 250, 70, 24), "Cancel", pt=7.5)
    button(p, (sx + 82, 250, 104, 24), "Save to my tools", "primary", pressed(t, 5.0), pulse(t) if t > 4 else 0, 7)
    ripple(p, pos, t, 1.8)
    ripple(p, pos, t, 5.0)
    pointer(p, pos, pressed(t, 1.8) or pressed(t, 5.0))


def s_print_sheet(p, t):
    if t < 3.4:
        pos = _menu_open(p, t, 5, TOOLS_MENU)
        pointer(p, pos, pressed(t, 1.2) or pressed(t, 2.6))
        return
    p.fillRect(QRectF(0, 0, W, H), QColor("#dfe4e6"))
    k = span(t, 3.4, 4.4)
    sheet = marker_sheet(p, (120, 60 + 200 * (1 - k), 300, 200))
    # the 100 mm check line and a ruler
    y = sheet.center().y()
    p.setPen(QPen(QColor("#111111"), 1.5))
    p.drawLine(QPointF(sheet.x() + 70, y), QPointF(sheet.x() + 230, y))
    text(p, (sheet.x() + 70, y - 20, 160, 16), "100 mm", 7.5, C["ink"], align=Qt.AlignCenter)
    r = span(t, 4.6, 5.4)
    if r > 0:
        p.setOpacity(r)
        ruler = QRectF(sheet.x() + 64, y + 6, 172, 18)
        p.setPen(QPen(QColor("#a58b3d"), 1))
        p.setBrush(QColor("#f3d97a"))
        p.drawRect(ruler)
        p.setPen(QPen(QColor("#5b4a12"), 1))
        for i in range(0, 11):
            x = ruler.x() + 6 + i * 16
            p.drawLine(QPointF(x, ruler.y()), QPointF(x, ruler.y() + (9 if i % 5 == 0 else 5)))
        p.setOpacity(1)
        callout(p, 440, 140, "Print at 100% (Actual size), then check the line is 100 mm.", 180)


def s_place_tool(p, t):
    p.fillRect(QRectF(0, 0, W, H), QColor("#dfe4e6"))
    sheet = marker_sheet(p, (110, 70, 330, 200))
    k = span(t, 0.3, 1.6)
    screwdriver(p, sheet.center().x(), sheet.center().y() - 120 * (1 - k), 220, 12 * (1 - k), 1.0)
    if t > 1.8:
        callout(p, 460, 80, "Keep the tool between the dashed lines.", 160)
    if t > 2.8:
        callout(p, 460, 124, "Long tools: tape two pages end to end.", 160)
    if t > 3.8:
        callout(p, 460, 168, "Even light, no hard shadows. A window or light pad works well.", 160)


def s_top_photo(p, t):
    p.fillRect(QRectF(0, 0, W, H), QColor("#dfe4e6"))
    sheet = marker_sheet(p, (90, 160, 300, 150))
    screwdriver(p, sheet.center().x(), sheet.center().y(), 200, 0, 0.95)
    up = span(t, 0.3, 1.4)
    flash = max(0.0, 1 - abs(t - 2.4) / 0.3) if 2.1 < t < 2.7 else 0
    phone(p, 240, 140 - 60 * up, flash)
    p.setPen(QPen(QColor(C["ink3"]), 1, Qt.DashLine))
    p.drawLine(QPointF(240, 132 - 60 * up), QPointF(240, 160))
    if t > 1.4:
        callout(p, 420, 40, "Hold the phone flat, straight above, about 1 m up, at 2x zoom.", 190)
    if t > 2.8:
        callout(p, 420, 84, "Every marker square must be in the picture.", 190)
        r = QRectF(440, 140, 150, 100)
        p.setPen(QPen(QColor("#2b3236"), 4))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(r, 6, 6)
        marker_sheet(p, r.adjusted(10, 10, -10, -10))
        screwdriver(p, r.center().x(), r.center().y(), 90, 0, 0.9)
        text(p, (r.x(), r.bottom() + 4, r.width(), 16), "The top photo", 7.5, C["ink2"], align=Qt.AlignCenter)


def s_side_photo(p, t):
    p.fillRect(QRectF(0, 0, W, H), QColor("#dfe4e6"))
    sheet = marker_sheet(p, (90, 120, 300, 170))
    roll = span(t, 0.4, 1.6)
    cx, cy = sheet.center().x(), sheet.center().y()
    p.save()
    p.translate(cx, cy)
    p.scale(1.0, 1.0 - 0.5 * roll)
    screwdriver(p, 0, 0, 200, 0, 0.95)
    p.restore()
    if roll >= 1:
        p.setPen(QPen(QColor(C["select"]), 2))
        p.drawLine(QPointF(cx - 90, cy + 14), QPointF(cx + 90, cy + 14))
        p.drawPolyline(QPolygonF([QPointF(cx - 6, cy + 20), QPointF(cx, cy + 32), QPointF(cx + 6, cy + 20)]))
        text(p, (cx - 100, sheet.bottom() + 6, 200, 16), "underside toward the bottom edge", 7.5, C["ink"], True,
             Qt.AlignCenter)
    callout(p, 420, 60, "Optional: roll the tool onto its side and take a second photo.", 190)
    if t > 2.2:
        callout(p, 420, 104, "It gives PackIT the curve under the handle, so the pocket fits it.", 190)
    if t > 3.4:
        callout(p, 420, 148, "No side photo? Type the thickness instead.", 190)


def s_open_photos(p, t):
    pos = _menu_open(p, t, 1, TOOLS_MENU)
    if t >= 3.2:
        k = span(t, 3.2, 3.6)
        p.setOpacity(k)
        maker_window(p, "Add tools from photos")
        button(p, (44, 50, 110, 24), "Load top photo…", "primary")
        button(p, (160, 50, 110, 24), "Load side photo…")
        p.setOpacity(1)
    pointer(p, pos, pressed(t, 1.2) or pressed(t, 2.6))


def s_load_photos(p, t):
    maker_window(p, "Add tools from photos")
    pos = path(t, [(0, (320, 250)), (0.9, (99, 62)), (2.4, (99, 62)), (3.1, (215, 62)), (5, (215, 62))])
    button(p, (44, 50, 110, 24), "Load top photo…", "primary", pressed(t, 1.0), pulse(t) if t < 1 else 0, 7.5)
    button(p, (160, 50, 110, 24), "Load side photo…", down=pressed(t, 3.2), glow=pulse(t) if 2.4 < t < 3.2 else 0,
           pt=7.5)
    view = QRectF(44, 84, 360, 150)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    side = QRectF(44, 238, 360, 50)
    p.drawRect(side)
    if t > 1.4:
        k = span(t, 1.4, 2.0)
        marker_sheet(p, view.adjusted(10, 8, -10, -8))
        screwdriver(p, view.center().x(), view.center().y(), 220, 0, 0.95)
        p.setOpacity(k)
        screwdriver(p, view.center().x(), view.center().y(), 220, 0, 0.95, outline=True)
        p.setOpacity(1)
        text(p, (420, 140, 190, 30), "Outline found: 200.2 × 31.8 mm", 8, C["accent"], True)
    if t > 3.6:
        p.setPen(QPen(QColor(C["accent"]), 2))
        pth = QPainterPath(QPointF(130, 280))
        pth.cubicTo(QPointF(140, 250), QPointF(200, 250), QPointF(210, 270))
        pth.lineTo(QPointF(320, 274))
        p.drawPath(pth)
    sx = 420
    label(p, sx, 90, "Printed 100 mm line measures", 7.5, w=200)
    field(p, (sx, 108, 80, 18), "100", unit="mm")
    ripple(p, pos, t, 1.0)
    ripple(p, pos, t, 3.2)
    pointer(p, pos, pressed(t, 1.0) or pressed(t, 3.2))


def s_tune_outline(p, t):
    maker_window(p, "Add tools from photos")
    view = QRectF(44, 50, 360, 236)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    marker_sheet(p, view.adjusted(10, 10, -10, -10))
    screwdriver(p, view.center().x(), view.center().y(), 240, 0, 1.0)
    sx = 420
    label(p, sx, 56, "Printed 100 mm line measures", 7.5, w=200)
    field(p, (sx, 74, 80, 18), "100", unit="mm")
    label(p, sx, 100, "Outline", 7.5)
    track = QRectF(sx + 50, 108, 120, 4)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(C["line2"]))
    p.drawRoundedRect(track, 2, 2)
    sl = -0.6 * span(t, 1.2, 2.2) + 0.6 * span(t, 2.6, 3.0) * 0.5
    kx = track.center().x() + sl * track.width() / 2
    p.setBrush(QColor(C["accent"]))
    p.drawEllipse(QPointF(kx, track.center().y()), 7, 7)
    grow = 1.0 + 0.06 * (-sl)
    p.save()
    p.translate(view.center())
    p.scale(1 / grow, 1 / grow)
    screwdriver(p, 0, 0, 240 * grow, 0, 1.0, outline=True)
    p.restore()
    checkbox(p, sx, 130, "Round cross-section", True)
    checkbox(p, sx, 152, "Keep holes through the tool", False)
    eb = button(p, (sx, 178, 130, 22), "Edit outline points", glow=pulse(t) if 3.4 < t < 4.2 else 0, pt=7.5)
    pos = path(t, [(0, (300, 250)), (1.0, (kx, 110)), (2.2, (track.center().x() - 0.6 * 60, 110)),
                   (3.0, (kx, 110)), (4.0, (eb.center().x(), eb.center().y())), (5, (eb.center().x(), eb.center().y()))])
    if t > 4.3:
        for i in range(9):
            x = view.x() + 60 + i * 30
            for y in (view.center().y() - 11, view.center().y() + 11):
                p.setPen(QPen(QColor(C["accent"]), 1))
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(QPointF(x, y), 3, 3)
    callout(p, sx, 210, "Slide left to drop shadows, right to keep pale parts.", 180)
    p.setPen(Qt.NoPen)
    ripple(p, pos, t, 4.2)
    pointer(p, pos, 1.0 < t < 3.0 or pressed(t, 4.2))


def s_save_photo_tool(p, t):
    maker_window(p, "Add tools from photos")
    view = QRectF(44, 50, 360, 236)
    p.setPen(QPen(QColor(C["line2"]), 1))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(view)
    screwdriver(p, view.center().x(), view.center().y(), 240, 0, 1.0, outline=True)
    sx = 420
    label(p, sx, 60, "Thickness", 7.5)
    field(p, (sx + 64, 58, 70, 18), "", unit="mm")
    text(p, (sx, 80, 190, 30), "Not needed: the side photo gave the shape underneath.", 7, C["ink3"])
    pos = path(t, [(0, (300, 250)), (0.9, (sx + 100, 167)), (3.2, (sx + 100, 167)), (4.0, (sx + 134, 262))])
    label(p, sx, 160, "Name", 7.5)
    name = typed(t, "#2 Phillips", 1.2, 2.4)
    field(p, (sx + 46, 158, 124, 18), name, caret=1.0 < t < 3.2, glow=pulse(t) if t < 1 else 0)
    label(p, sx, 184, "Group", 7.5)
    combo(p, (sx + 46, 182, 124, 18), "Screwdrivers")
    button(p, (sx + 6, 250, 70, 24), "Cancel", pt=7.5)
    button(p, (sx + 82, 250, 104, 24), "Save to my tools", "primary", pressed(t, 4.2), pulse(t) if 3.2 < t < 4.2 else 0, 7)
    if t > 4.5:
        callout(p, 150, 120, "Saved. It is now in My tools, ready for any bin.", 200)
    ripple(p, pos, t, 0.95)
    ripple(p, pos, t, 4.2)
    pointer(p, pos, pressed(t, 0.95) or pressed(t, 4.2))


def s_drag_tray(p, t):
    drawer = app_shell(p)
    tray, _ = library_tools(p, glow_tray=pulse(t) if t < 1.0 else 0)
    start = (tray.center().x(), tray.center().y())
    end = (drawer.x() + 80, drawer.y() + 70)
    pos = path(t, [(0, (330, 280)), (0.9, start), (1.2, start), (2.6, end), (5, end)])
    dragging = 1.2 <= t < 2.7
    if dragging:
        p.setOpacity(0.75)
        p.setPen(QPen(QColor("#8a8fa0"), 1.5))
        p.setBrush(QColor(KIND_COLORS["gf"]))
        p.drawRoundedRect(QRectF(pos.x() - 63, pos.y() - 42, 126, 84), 5, 5)
        p.setOpacity(1)
    if t >= 2.7:
        r = QRectF(end[0] - 63, end[1] - 42, 126, 84)
        p.setPen(QPen(QColor(C["select"]), 2))
        p.setBrush(QColor(KIND_COLORS["gf"]))
        p.drawRoundedRect(r, 5, 5)
        text(p, r, "Tool tray", 7.5, C["ink"], True, Qt.AlignCenter)
    if t >= 3.3:
        k = span(t, 3.3, 3.8)
        p.setOpacity(k)
        window(p, (150, 60, 340, 220), "Tool tray")
        text(p, (160, 90, 320, 160), "The tray editor opens by itself.", 9, C["ink"], True, Qt.AlignCenter)
        p.setOpacity(1)
    pointer(p, pos, dragging)


def s_add_tools(p, t):
    placed = []
    if t >= 1.4:
        k = span(t, 1.4, 2.0)
        placed.append((305 + 0 * k, 115, 0, "sd"))
    if t >= 3.6:
        placed.append((305, 175, 0, "wr"))
    tray_editor_shell(p, 2, placed, sel=t > 2.0, add_glow=pulse(t) if t < 1.0 else 0,
                             add_down=pressed(t, 1.0) or pressed(t, 3.4))
    pos = path(t, [(0, (300, 300)), (0.9, (86, 227)), (2.2, (86, 227)), (2.8, (86, 105)), (3.0, (86, 105)),
                   (3.3, (86, 227)), (5, (86, 227))])
    if t > 4.0:
        callout(p, 180, 226, "Drag tools to move them. R turns, M mirrors.", 200)
    ripple(p, pos, t, 1.0)
    ripple(p, pos, t, 3.4)
    pointer(p, pos, pressed(t, 1.0) or pressed(t, 3.0) or pressed(t, 3.4))


def s_arrange(p, t):
    # drag the screwdriver to a new spot and turn it
    x = 305 + (-20) * span(t, 0.8, 2.0)
    y = 115 + 10 * span(t, 0.8, 2.0)
    ang = 0
    binr = tray_editor_shell(p, 2, [(x, y, ang, "sd"), (305, 175, 0, "wr")], sel=True,
                             size_glow=pulse(t) if 2.6 < t < 3.4 else 0)
    pos = path(t, [(0, (420, 250)), (0.7, (300, 115)), (2.0, (x, y)), (2.6, (x, y)), (3.3, (318, 287)),
                   (5, (318, 287))])
    if t > 3.5:
        k = span(t, 3.5, 4.2)
        p.setPen(QPen(QColor(C["select"]), 2, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(binr.x() + 20 * k, binr.y() + 20 * k, binr.width() - 40 * k, binr.height() - 30 * k),
                          8, 8)
        callout(p, 180, 226, "Size the bin to the tools trims it to fit them.", 200)
    ripple(p, pos, t, 3.5)
    pointer(p, pos, 0.8 <= t < 2.0 or pressed(t, 3.5))


def s_finger_room(p, t):
    sx = 462
    pos = path(t, [(0, (300, 280)), (0.9, (sx + 112, 91)), (2.4, (sx + 112, 91)), (3.2, (sx + 112, 143)),
                   (4.6, (sx + 112, 143)), (5.2, (sx + 112, 187))])
    channel = t > 5.6
    tray_editor_shell(p, 2, [(285, 125, 0, "sd"), (305, 175, 0, "wr")], sel=True,
                      finger_glow=pulse(t) if t < 1.0 else 0, walls_glow=pulse(t) if 2.4 < t < 3.2 else 0,
                      channel=channel)
    if 1.0 <= t < 2.2:
        menu(p, sx + 70, 100, ["Finger notches on both sides", "Finger dip at the left end",
                               "Finger dip at the right end", "None"], 0 if t > 1.5 else -1, 170)
    if 3.3 <= t < 4.5:
        menu(p, sx - 70, 152, ["Tall enough to stack another bin on top", "Low: tools stick up, nothing stacks",
                               "Custom height"],
             0 if t > 3.8 else -1, 240)
    if t >= 2.2:
        for x in (285 - 50, 285 + 0):
            for dy in (-16, 16):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 45))
                p.drawEllipse(QPointF(x, 125 + dy), 9, 6)
    if t > 4.6:
        callout(p, 180, 226, "Stackable walls keep the next bin up off your tools.", 200)
    ripple(p, pos, t, 1.0)
    ripple(p, pos, t, 3.3)
    ripple(p, pos, t, 5.4)
    pointer(p, pos, pressed(t, 1.0) or pressed(t, 3.3) or pressed(t, 5.4))


def s_apply_export(p, t):
    if t < 2.0:
        sx = 462
        pos = path(t, [(0, (300, 280)), (0.9, (sx + 118, 287)), (2, (sx + 118, 287))])
        tray_editor_shell(p, 2, [(285, 125, 0, "sd"), (305, 175, 0, "wr")], apply_glow=pulse(t) if t < 1.1 else 0,
                          apply_down=pressed(t, 1.1))
        ripple(p, pos, t, 1.1)
        pointer(p, pos, pressed(t, 1.1))
        return
    drawer = app_shell(p, "File" if 2.8 <= t < 4.2 else None)
    library_tools(p)
    r = QRectF(drawer.x() + 18, drawer.y() + 28, 126, 84)
    p.setPen(QPen(QColor(C["select"]), 2))
    p.setBrush(QColor(KIND_COLORS["gf"]))
    p.drawRoundedRect(r, 5, 5)
    screwdriver(p, r.center().x(), r.y() + 30, 100, 0, 0.9, outline=True)
    wrench(p, r.center().x(), r.y() + 60, 90, outline=True)
    pos = path(t, [(2.0, (300, 280)), (2.7, (40, 42)), (3.4, (40, 42)), (4.0, (80, 140)), (5, (80, 140))])
    if 2.8 <= t < 4.2:
        menu(p, 18, 52, ["New layout", "Open…", "Save", "-", "Export…", "Export selected bin…"],
             4 if t > 3.4 else -1, 170)
    if t > 4.2:
        callout(p, W - 220, 80, "Export… (Ctrl+E) writes the print files: the bin, and its baseplate.", 200)
    ripple(p, pos, t, 2.8)
    ripple(p, pos, t, 4.1)
    pointer(p, pos, pressed(t, 2.8) or pressed(t, 4.1))


# ------------------------------------------------------------------ the steps
class Step:
    def __init__(self, title, body, scene, period=6.5):
        self.title, self.body, self.scene, self.period = title, body, scene, period


B = "<b>%s</b>"

COMMON_END = [
    Step("Put a tool tray in the drawer",
         "In the <b>Bins</b> list on the left, find <b>Tool trays</b>. Drag <b>Gridfinity tool tray</b> (or "
         "<b>Flat tool tray</b> for a plain bin) onto the drawer and let go. The <b>Tool tray</b> editor opens "
         "by itself.<br><br>Shortcut: drag a tool from <b>My tools</b> straight onto the drawer to get a tray "
         "already sized to it.", s_drag_tray, 5.5),
    Step("Add your tools to the tray",
         "In the editor, click a tool in <b>My tools</b> and press <b>Add to bin</b>. Add as many tools as you "
         "like.<br><br>Drag a tool on the drawing to move it. Press <b>R</b> to turn it and <b>M</b> to mirror it. "
         "Red outlines mean two pockets are too close.", s_add_tools, 6.0),
    Step("Arrange them and size the bin",
         "Move the tools where you want them, or press <b>Arrange</b> to pack them in neat rows.<br><br>"
         "Then press <b>Size the bin to the tools</b> to make the bin just big enough. Gridfinity bins round up "
         "to whole 42 mm units.", s_arrange, 5.5),
    Step("Add finger room and choose the walls",
         "With a tool selected, set <b>Finger room</b>: notches at the sides, or a dip at one end. "
         "<b>Sinks in by</b> sets how deep it sits.<br><br>Under <b>The bin</b>, <b>Outer walls</b> set to "
         "<b>Tall enough to stack</b> lets another bin sit on top without touching your tools. "
         "<b>Finger channel</b> adds a hollow under all the tools.", s_finger_room, 7.0),
    Step("Apply, then export to print",
         "Press <b>Apply</b> to put the tray in your layout. Check it in the <b>3D</b> view if you like.<br><br>"
         "When you are happy, choose <b>File &gt; Export…</b> (Ctrl+E) to write the print files. You're done!",
         s_apply_export, 6.0),
]

PIKA = [
    Step("Scan the tool with your Pika",
         "Put the tool on the turntable with the reflective markers around it. Scan the top, then flip the tool "
         "over and scan the underside, so the scan has the shape underneath.<br><br>In <b>Creality Scan</b>, merge "
         "the two scans, crop away the turntable and table, and export the mesh as <b>STL</b> in "
         "<b>millimetres</b>. The scan doesn't need to be watertight.", s_pika_scan, 8.0),
    Step("Open the scan tool in PackIT",
         "In PackIT, open the <b>Tools</b> menu and choose <b>Add a tool from a 3D scan…</b><br><br>"
         "You can also use <b>Add a tool… &gt; From a 3D scan…</b> under <b>My tools</b> in the <b>Bins</b> list.",
         s_open_scan, 4.6),
    Step("Load the scan file",
         "Press <b>Load scan…</b> and pick the STL you exported. PackIT shows the tool from above and from the "
         "side.<br><br>The scan can be open at the bottom: where it has no underside (orange), the pocket goes "
         "straight down. <b>Edit cutout…</b> fills gaps or erases stray bits.", s_load_scan, 5.5),
    Step("Turn it so it lies flat",
         "Press <b>Lay flat</b> to rest the tool the way it lies on a table, long side left to right.<br><br>"
         "If you see the tool upside down, press <b>Upside down</b>. The <b>X 90°</b> and <b>Y 90°</b> buttons "
         "turn it a quarter turn if you need to. Tick <b>Keep holes through the tool</b> for things like a ring "
         "spanner.", s_orient, 5.5),
    Step("Check the size and save it",
         "Measure the tool with calipers. Pick <b>Length</b> (or width or height) under <b>Check a size</b> and "
         "type what your calipers read. PackIT scales the scan to match.<br><br>Give the tool a <b>Name</b> and "
         "a <b>Group</b>, then press <b>Save to my tools</b>. It is saved for any bin from now on.",
         s_check_size, 6.0),
] + COMMON_END

PHOTO = [
    Step("Print the marker sheet",
         "Open the <b>Tools</b> menu and choose <b>Print the marker sheet…</b>. Print it at <b>100%</b> "
         "(<b>Actual size</b>), not <b>Fit to page</b>.<br><br>Measure the printed line with a ruler. It should be "
         "100 mm. If it isn't, note what it measures: you'll type that in later.", s_print_sheet, 6.0),
    Step("Lay the tool on the sheet",
         "Put the sheet on a flat table and lay the tool on it, between the dashed lines, with every marker square "
         "showing.<br><br>For long tools, print two pages and tape them end to end. Use even light, such as from "
         "a window, so there are no hard shadows.", s_place_tool, 5.0),
    Step("Take the top photo",
         "Hold the phone flat, straight above the tool, about 1 m up, and zoom to 2x. That keeps the picture "
         "from bulging at the edges.<br><br>Make sure every marker square is in the picture, then take the photo.",
         s_top_photo, 5.0),
    Step("Take a side photo (optional)",
         "Roll the tool onto its side on the same sheet, with its <b>underside toward the bottom edge</b> of the "
         "sheet, and take a second photo the same way.<br><br>This gives PackIT the curve under a handle. "
         "Skip it for flat tools such as wrenches: you can type the thickness instead.", s_side_photo, 5.0),
    Step("Open the photo tool in PackIT",
         "In PackIT, open the <b>Tools</b> menu and choose <b>Add tools from photos…</b><br><br>You can also use "
         "<b>Add a tool… &gt; From photos…</b> under <b>My tools</b> in the <b>Bins</b> list.", s_open_photos, 4.6),
    Step("Load the photos",
         "Press <b>Load top photo…</b> and pick the top photo. PackIT finds the markers, straightens the "
         "picture and traces the tool in green.<br><br>If you took a side photo, press <b>Load side photo…</b> too. "
         "If your printed line wasn't 100 mm, type its length in <b>Printed 100 mm line measures</b>.",
         s_load_photos, 5.5),
    Step("Check the outline",
         "Look at the green outline. Slide <b>Outline</b> left if it takes in shadows, or right if it misses pale "
         "parts.<br><br>Tick <b>Round cross-section</b> for round handles and shafts. Press <b>Edit outline "
         "points</b> to drag any point that is still wrong.", s_tune_outline, 5.5),
    Step("Name the tool and save it",
         "If you skipped the side photo, type the tool's <b>Thickness</b>.<br><br>Give the tool a <b>Name</b> and "
         "a <b>Group</b>, then press <b>Save to my tools</b>. It is saved for any bin from now on.",
         s_save_photo_tool, 5.5),
] + COMMON_END


# ------------------------------------------------------------------ widgets
class Animation(QWidget):
    """Plays one scene on a loop. It is a picture: it takes no clicks."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(560, 290)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.step = None
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.fixed_t = None      # tests and screenshots can freeze the animation at a time

    def play(self, step):
        self.step = step
        self.clock.restart()
        if self.fixed_t is None:
            self.timer.start(33)
        self.update()

    def stop(self):
        self.timer.stop()

    def now(self):
        if self.step is None:
            return 0.0
        if self.fixed_t is not None:
            return self.fixed_t
        hold = 1.2   # rest on the last frame a moment before looping
        t = (self.clock.elapsed() / 1000.0) % (self.step.period + hold)
        return min(t, self.step.period)

    def paintEvent(self, _):
        if self.step is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        s = min(self.width() / W, self.height() / H)
        p.translate((self.width() - W * s) / 2, (self.height() - H * s) / 2)
        p.scale(s, s)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, W, H), 8, 8)
        p.setClipPath(clip)
        p.fillRect(QRectF(0, 0, W, H), QColor(C["shell"]))
        try:
            p.save()
            self.step.scene(p, self.now())
        finally:
            p.restore()
            p.setOpacity(1)
        p.setClipping(False)
        p.setPen(QPen(QColor(C["line2"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, W - 1, H - 1), 8, 8)
        p.end()


class Dots(QWidget):
    """Where you are in the steps."""

    def __init__(self):
        super().__init__()
        self.n, self.i = 1, 0
        self.setFixedHeight(14)

    def set(self, n, i):
        self.n, self.i = n, i
        self.setMinimumWidth(n * 14)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x0 = (self.width() - self.n * 14) / 2 + 7
        for k in range(self.n):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["accent"] if k == self.i else C["line2"] if k > self.i else C["accentWash"]))
            r = 4.5 if k == self.i else 3.5
            p.drawEllipse(QPointF(x0 + 14 * k, 7), r, r)


class ChoiceCard(QPushButton):
    def __init__(self, title, sub):
        super().__init__()
        self.setCheckable(True)
        self.setObjectName("GuideCard")
        self.setFixedHeight(84)
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        t = QLabel(title)
        t.setStyleSheet("font-weight:600;font-size:10.5pt;background:transparent")
        s = QLabel(sub)
        s.setWordWrap(True)
        s.setStyleSheet("color:%s;background:transparent" % C["ink2"])
        for w in (t, s):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(w)


class CustomBinGuide(QDialog):
    """The Custom tool bin walkthrough."""
    finishedGuide = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("How to make a custom tool bin")
        self.setModal(True)
        self.resize(780, 640)
        self.setStyleSheet(
            "#GuideCard{background:#ffffff;border:1px solid %s;border-radius:8px;text-align:left;min-height:80px;"
            "padding:0}"
            "#GuideCard:hover{border-color:%s}"
            "#GuideCard:checked{border:2px solid %s;background:%s}" % (C["line2"], C["accent"], C["accent"],
                                                                         C["accentWash"]))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(10)
        self.kicker = QLabel("")
        self.kicker.setStyleSheet("color:%s;font-weight:600;letter-spacing:0.5px" % C["accent"])
        outer.addWidget(self.kicker)
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:14pt;font-weight:600")
        self.title.setWordWrap(True)
        outer.addWidget(self.title)
        self.anim = Animation()
        outer.addWidget(self.anim, 1)
        self.stack = QStackedWidget()
        # page 0: the two ways in
        choose = QWidget()
        cl = QVBoxLayout(choose)
        cl.setContentsMargins(0, 0, 0, 0)
        intro = QLabel("This guide shows each step of making a bin with pockets shaped to your tools. "
                       "Pick how you will capture the tool's shape, then press <b>Next</b>. The pictures only "
                       "show what to do; nothing in PackIT changes.")
        intro.setWordWrap(True)
        cl.addWidget(intro)
        row = QHBoxLayout()
        self.pick = QButtonGroup(self)
        self.card_pika = ChoiceCard("With a Pika scan", "Best for tools with curves underneath, such as screwdriver "
                                    "handles and pliers. Uses the Pika, its turntable and markers.")
        self.card_photo = ChoiceCard("With phone photos", "Quick for flat tools such as wrenches and hex keys. "
                                     "Uses a printed marker sheet and your phone.")
        self.card_pika.setToolTip("Show the steps for a tool scanned with the Creality Pika")
        self.card_photo.setToolTip("Show the steps for a tool photographed on the marker sheet")
        for c in (self.card_pika, self.card_photo):
            self.pick.addButton(c)
            row.addWidget(c, 1)
        self.card_pika.setChecked(True)
        cl.addLayout(row)
        self.stack.addWidget(choose)
        # pages 1..: the step text
        self.body = QLabel("")
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.RichText)
        self.body.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.body.setMinimumHeight(110)
        self.body.setStyleSheet("font-size:10pt")
        self.stack.addWidget(self.body)
        outer.addWidget(self.stack)
        line = QFrame()
        line.setObjectName("Sep")
        outer.addWidget(line)
        foot = QHBoxLayout()
        self.close_b = QPushButton("Close")
        self.close_b.setToolTip("Close the guide. You can open it again any time from Custom tool bin.")
        self.close_b.clicked.connect(self.reject)
        self.back = QPushButton("Back")
        self.back.setToolTip("Go to the previous step")
        self.back.clicked.connect(lambda: self.go(self.i - 1))
        self.dots = Dots()
        self.next = QPushButton("Next")
        self.next.setObjectName("Primary")
        self.next.setDefault(True)
        self.next.setMinimumWidth(110)
        self.next.setMinimumHeight(32)
        self.next.setToolTip("Go to the next step")
        self.next.clicked.connect(self._next)
        foot.addWidget(self.close_b)
        foot.addStretch(1)
        foot.addWidget(self.dots)
        foot.addStretch(1)
        foot.addWidget(self.back)
        foot.addWidget(self.next)
        outer.addLayout(foot)
        self.steps = []
        self.i = 0
        self.go(0)

    def route(self):
        return "photo" if self.card_photo.isChecked() else "pika"

    def _next(self):
        if self.i == len(self.steps) and self.i > 0:
            self.finishedGuide.emit()
            self.accept()
            return
        self.go(self.i + 1)

    def go(self, i):
        if i <= 0:
            self.i = 0
            self.steps = PIKA if self.route() == "pika" else PHOTO
            self.kicker.setText("CUSTOM TOOL BIN")
            self.title.setText("Make a bin shaped to your tools")
            self.stack.setCurrentIndex(0)
            self.anim.play(Step("", "", s_choose, 4.0))
            self.back.setVisible(False)
            self.next.setText("Next")
            self.dots.set(len(self.steps) + 1, 0)
            return
        if self.i == 0:
            self.steps = PIKA if self.route() == "pika" else PHOTO
        self.i = min(i, len(self.steps))
        st = self.steps[self.i - 1]
        how = "PIKA SCAN" if self.steps is PIKA else "PHONE PHOTOS"
        self.kicker.setText("%s  ·  STEP %d OF %d" % (how, self.i, len(self.steps)))
        self.title.setText(st.title)
        self.body.setText(st.body)
        self.stack.setCurrentIndex(1)
        self.anim.play(st)
        self.back.setVisible(True)
        self.next.setText("Finish" if self.i == len(self.steps) else "Next")
        self.next.setToolTip("Close the guide" if self.i == len(self.steps) else "Go to the next step")
        self.dots.set(len(self.steps) + 1, self.i)

    def done(self, r):
        self.anim.stop()
        super().done(r)
