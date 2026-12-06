"""Colours, the Qt style sheet and the icon set.

The look follows the approved PackIT prototype: BinMaker's cool neutral shell,
a steel-blue accent, and the base plate in printed graphite so the light
holders read clearly on it."""

from PySide6.QtCore import QByteArray, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QFont, QPalette
from PySide6.QtSvg import QSvgRenderer

C = {
    "shell": "#e6eaec", "shell2": "#dde2e5", "panel": "#f5f7f8", "field": "#ffffff",
    "ink": "#1b2226", "ink2": "#4a565d", "ink3": "#5f6b72", "line": "#cbd3d8", "line2": "#b8c2c8",
    "mat": "#2d3337", "matDeep": "#1f2427", "matInk": "#cdd6dc",
    "accent": "#245a80", "accentHi": "#1b4664", "accentWash": "#dbe7f0",
    "select": "#f2a516", "bad": "#df4549", "warnInk": "#7a5300", "warn": "#c4870e",
    "stage": "#d9dee1",
    "wall": "#9aa3a9", "wall2": "#848e95", "floor": "#555e64", "plate": "#2d3337", "rim": "#6f7a80", "legTop": "#cfd6da", "legFoot": "#8c969c", "plateDot": "#454d52", "gfCell": "#3b4247", "gfPart": "#4a4436", "gfEdge": "#5c666c",
    "seam": "#c9d3d9", "cut": "#161a1d", "cavity": "#3a4247", "bodyEdge": "#7c868d", "clip": "#eef2f4",
}
CAT_COLORS = {
    "drivers": "#cdd6dc", "pliers": "#d8d2c6", "bits": "#ccd8cd", "power": "#d5cfdc", "filler": "#e2d5bd",
    "custom": "#e2d5bd", "block": "#a6afb4", "gridfinity": "#c8d4e0",
}
KIND_COLORS = {"plate": "#3a4146", "holder": "#cdd6dc", "clip": "#eef2f4", "leg": "#7d878d"}

FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans"]


def app_font(pt=9.5):
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPointSizeF(pt)
    return f


QSS = """
* { color: %(ink)s; }
QMainWindow, QWidget#Root { background: %(shell)s; }
QToolTip { background: #ffffff; color: %(ink)s; border: 1px solid %(line2)s; padding: 4px 6px; }

QMenuBar { background: #f9fafb; border-bottom: 1px solid %(line)s; padding: 1px 4px; }
QMenuBar::item { padding: 5px 10px; border-radius: 3px; background: transparent; }
QMenuBar::item:selected, QMenuBar::item:pressed { background: %(shell2)s; }
QMenu { background: #ffffff; border: 1px solid %(line2)s; border-radius: 6px; padding: 4px; }
QMenu::item { padding: 6px 28px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: %(accentWash)s; }
QMenu::item:disabled { color: #9aa5ab; }
QMenu::separator { height: 1px; background: %(line)s; margin: 4px 6px; }

QToolBar { background: %(shell)s; border: 0; border-bottom: 1px solid %(line)s; spacing: 2px; padding: 4px 6px; }
QToolBar::separator { width: 1px; background: %(line)s; margin: 6px 6px; }
QToolButton { border: 1px solid transparent; border-radius: 4px; padding: 4px 8px; background: transparent; }
QToolButton:hover { background: %(shell2)s; border-color: %(line)s; }
QToolButton:pressed { background: #d2d9dd; }
QToolButton:disabled { color: #97a3a9; }
QToolButton#Primary { background: %(accent)s; color: #ffffff; border-color: %(accentHi)s; padding: 4px 14px; }
QToolButton#Primary:hover { background: %(accentHi)s; }

QPushButton { background: #ffffff; border: 1px solid %(line2)s; border-radius: 4px; padding: 5px 12px; min-height: 18px; }
QPushButton:hover { background: %(shell)s; }
QPushButton:pressed { background: %(shell2)s; }
QPushButton:disabled { color: #9aa5ab; background: #f3f5f6; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton#Primary { background: %(accent)s; color: #ffffff; border-color: %(accentHi)s; }
QPushButton#Primary:hover { background: %(accentHi)s; }
QPushButton#Danger { color: #b0272c; }
QPushButton#DangerFill { background: %(bad)s; color: #ffffff; border-color: #b93338; }
QPushButton#Dashed { border-style: dashed; }
QPushButton[seg="true"] { border-radius: 0; padding: 4px 12px; }
QPushButton[seg="true"]:checked { background: %(accent)s; color: #ffffff; border-color: %(accentHi)s; }
QPushButton[segFirst="true"] { border-top-left-radius: 4px; border-bottom-left-radius: 4px; }
QPushButton[segLast="true"] { border-top-right-radius: 4px; border-bottom-right-radius: 4px; border-left: 0; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
  background: %(field)s; border: 1px solid %(line2)s; border-radius: 4px; padding: 3px 6px; min-height: 20px;
  selection-background-color: %(accentWash)s; selection-color: %(ink)s; }
QLineEdit:focus, QComboBox:focus { border-color: %(accent)s; }
QLineEdit:disabled, QComboBox:disabled { background: #f0f2f3; color: #8d989e; }
QComboBox::drop-down { border: 0; width: 18px; }
QComboBox QAbstractItemView { background: #ffffff; border: 1px solid %(line2)s; selection-background-color: %(accentWash)s; selection-color: %(ink)s; outline: 0; }
QCheckBox, QRadioButton { spacing: 8px; }

QScrollArea { border: 0; background: transparent; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: #c3ccd1; border-radius: 4px; min-height: 30px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar:horizontal { height: 10px; background: transparent; }
QScrollBar::handle:horizontal { background: #c3ccd1; border-radius: 4px; min-width: 30px; margin: 2px; }

QWidget#Side { background: %(panel)s; }
QWidget#SideLeft { background: %(panel)s; border-right: 1px solid %(line)s; }
QWidget#SideRight { background: %(panel)s; border-left: 1px solid %(line)s; }
QLabel#PanelTitle { font-weight: 600; color: %(ink2)s; padding: 10px 12px 4px 12px; }
QLabel#GroupTitle { font-weight: 600; color: %(ink2)s; padding: 8px 4px 2px 4px; }
QLabel#Hint, QLabel#Note { color: %(ink3)s; }
QLabel#Warn { color: %(warnInk)s; }
QLabel#Unit { color: %(ink3)s; }
QWidget#StageBar { background: %(shell)s; border-bottom: 1px solid %(line)s; }
QWidget#LevelBar { background: #d6dcdf; border-bottom: 1px solid %(line2)s; }
QToolButton#LevelTab { border: 1px solid transparent; border-bottom: 0; border-top-left-radius: 6px; border-top-right-radius: 6px;
  border-bottom-left-radius: 0; border-bottom-right-radius: 0; padding: 4px 12px 5px 12px; text-align: left; }
QToolButton#LevelTab:hover { background: #e3e8ea; }
QToolButton#LevelTab:checked { background: %(stage)s; border-color: %(line2)s; color: %(accentHi)s; }
QToolButton#Tool { border: 1px solid transparent; border-radius: 6px; padding: 4px 11px; }
QToolButton#Tool:hover { background: #e3e8ea; }
QToolButton#Tool:checked { background: %(panel)s; border-color: %(line2)s; color: %(accentHi)s; font-weight: 600; }
QToolButton#AddLevel { border: 1px dashed %(line2)s; background: #eef1f2; }
QToolButton#AddLevel:hover { background: #ffffff; }
QFrame#Sep { background: %(line)s; max-height: 1px; min-height: 1px; border: 0; }
QToolButton#SecHead { border: 0; font-weight: 600; color: %(ink2)s; padding: 6px 0 4px 0; text-align: left; }
QToolButton#SecHead:hover { color: %(ink)s; background: transparent; }

QStatusBar { background: %(accent)s; color: #e6eef5; }
QStatusBar QLabel { color: #e6eef5; padding: 0 8px; }
QStatusBar QLabel#Bad { color: #ffd6d7; }
QStatusBar::item { border: 0; border-left: 1px solid rgba(255,255,255,0.18); }

QDialog { background: #ffffff; }
QWidget#DialogFoot { background: %(panel)s; border-top: 1px solid %(line)s; }
QFrame#Option { border: 1px solid %(line)s; border-radius: 6px; background: #ffffff; }
QFrame#Option[checked="true"] { border-color: %(accent)s; background: #f2f6fa; }
QProgressBar { border: 1px solid %(line2)s; border-radius: 4px; background: #ffffff; height: 8px; text-align: center; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
""" % C


def _asset(name, svg):
    """Write a small SVG once so the style sheet can point at it (QSS needs a file)."""
    import os
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "packit-ui")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    if not os.path.exists(p) or open(p, encoding="utf-8").read() != svg:
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(svg)
    return p.replace("\\", "/")


def style_sheet():
    check = _asset("check.svg", '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 14"><path d="M3 7.2 5.8 10 11 4" '
                   'fill="none" stroke="#ffffff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return QSS + """
QCheckBox { min-height: 20px; }
QCheckBox::indicator { width: 13px; height: 13px; border: 1px solid #8f9ba2; border-radius: 3px; background: #ffffff; }
QCheckBox::indicator:hover { border-color: %(accent)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accentHi)s; image: url(%(check)s); }
QCheckBox::indicator:disabled { background: #eef1f2; border-color: #c3ccd1; }
QCheckBox::indicator:checked:disabled { background: #a9b6c1; border-color: #a9b6c1; }
""" % dict(C, check=check)


def palette():
    p = QPalette()
    p.setColor(QPalette.Window, QColor(C["shell"]))
    p.setColor(QPalette.WindowText, QColor(C["ink"]))
    p.setColor(QPalette.Base, QColor("#ffffff"))
    p.setColor(QPalette.Text, QColor(C["ink"]))
    p.setColor(QPalette.Button, QColor("#ffffff"))
    p.setColor(QPalette.ButtonText, QColor(C["ink"]))
    p.setColor(QPalette.Highlight, QColor(C["accent"]))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.PlaceholderText, QColor("#8a959b"))
    return p


# ------------------------------------------------------------------ icons (16 px, 1.3 stroke, drawn to match)
_S = 'fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"'
ICONS = {
    "new": '<path d="M4 1.75h5.5L12.5 4.75v9.5H4z" %s/><path d="M9.25 1.75v3.25h3.25" %s/>' % (_S, _S),
    "open": '<path d="M1.75 13.25V3h4l1.5 1.75h6v2" %s/><path d="M1.75 13.25 4 7.25h10.5l-2.25 6z" %s/>' % (_S, _S),
    "save": '<path d="M2.25 2.25h9l2.5 2.5v9H2.25z" %s/><path d="M5 2.25v3.5h5.25v-3.5M4.75 13.75v-4.5h6.5v4.5" %s/>' % (_S, _S),
    "undo": '<path d="M5.5 3 2.5 6l3 3" %s/><path d="M2.75 6h6.5a4 4 0 0 1 0 8H6" %s/>' % (_S, _S),
    "redo": '<path d="M10.5 3l3 3-3 3" %s/><path d="M13.25 6h-6.5a4 4 0 0 0 0 8H10" %s/>' % (_S, _S),
    "reset": '<path d="M2.5 8a5.5 5.5 0 1 0 1.6-3.9" %s/><path d="M2.25 1.75v3h3" %s/>' % (_S, _S),
    "export": '<path d="M8 10.5V1.75M4.75 5 8 1.75 11.25 5" %s/><path d="M2.25 9.5v4.25h11.5V9.5" %s/>' % (_S, _S),
    "plan": '<rect x="2" y="2" width="12" height="12" rx="1" %s/><path d="M8 2v12M2 7.5h6" %s/>' % (_S, _S),
    "cube": '<path d="M8 1.75 13.75 5v6L8 14.25 2.25 11V5z M2.25 5 8 8.25 13.75 5M8 8.25v6" %s/>' % _S,
    "rotate": '<path d="M13 8a5 5 0 1 1-2-4" %s/><path d="M11.5 1.5V4.25h-2.75" %s/>' % (_S, _S),
    "dup": '<rect x="5" y="5" width="9" height="9" rx="1" %s/><path d="M11 3V2H2v9h1" %s/>' % (_S, _S),
    "del": '<path d="M2.5 4h11M6 4V2.25h4V4M3.75 4l.75 9.75h7L12.25 4" %s/>' % _S,
    "fill": '<path d="M1.75 1.75h12.5v12.5H1.75z" %s stroke-dasharray="2 1.5"/><path d="M4.5 8h7M8 4.5v7" %s/>' % (_S, _S),
    "fillall": '<rect x="1.75" y="1.75" width="5.5" height="5.5" %s/><rect x="8.75" y="1.75" width="5.5" height="5.5" %s stroke-dasharray="1.6 1.3"/><rect x="1.75" y="8.75" width="12.5" height="5.5" %s stroke-dasharray="1.6 1.3"/>' % (_S, _S, _S),
    "walls": '<rect x="2" y="2.5" width="12" height="11" rx="2" %s/><path d="M6.5 2.5v11M6.5 8.5H14" %s/>' % (_S, _S),
    "plus": '<path d="M8 3v10M3 8h10" %s/>' % _S,
    "x": '<path d="M4 4l8 8M12 4l-8 8" %s/>' % _S,
    "chev": '<path d="M6 3.5 10.5 8 6 12.5" %s/>' % _S,
    "chevdown": '<path d="M3.5 6 8 10.5 12.5 6" %s/>' % _S,
    "scan": '<path d="M2 5V2.5h2.5M11.5 2.5H14V5M14 11v2.5h-2.5M4.5 13.5H2V11" %s/><path d="M5 10.5 9.5 6l1.5 1.5L6.5 12z" %s/>' % (_S, _S),
    "model": '<path d="M8 2 13.5 5v6L8 14 2.5 11V5z" %s/><path d="M8 8v6M8 8l5.5-3M8 8 2.5 5" %s stroke-dasharray="1.5 1.3"/>' % (_S, _S),
    "folder": '<path d="M1.75 13V3.25h4.5L7.75 5h6.5v8z" %s/>' % _S,
    "box": '<path d="M1.75 5.5h12.5v8.25H1.75z" %s/><path d="M1.75 5.5 3.5 2.25h9l1.75 3.25M6 8.25h4" %s/>' % (_S, _S),
    "foot": '<path d="M2 2.5h8.5l3.5 4V13.5H2z" %s/><circle cx="10.5" cy="2.5" r="1.6" fill="currentColor"/><circle cx="14" cy="6.5" r="1.6" fill="currentColor"/>' % _S,
    "trace": '<path d="M3 11.5c0-3 2-3.5 3.5-5S8 2.5 10.5 2.5s3 2 2 4-3 2.5-3 5-2 2.5-3.5 2.5S3 13.5 3 11.5z" %s stroke-dasharray="2 1.4"/>' % _S,
    "photo": '<rect x="1.75" y="3" width="12.5" height="10" rx="1.2" %s/><circle cx="5.5" cy="6.5" r="1.3" fill="currentColor"/><path d="M2.5 12 6.5 8.5l2.5 2 2-1.5 3 2.5" %s/>' % (_S, _S),
    "warn": '<path d="M8 1.8 15 14H1z" fill="currentColor"/><path d="M8 6v4" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round"/><circle cx="8" cy="12" r="1" fill="#ffffff"/>',
}


def icon(name, color=None, size=16):
    col = color or C["ink"]
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16" color="%s" style="color:%s">%s</svg>' % (
        col, col, ICONS[name].replace("currentColor", col))
    ic = QIcon()
    for scale in (1, 2):
        ic.addPixmap(_svg_pixmap(svg, size, scale))
    dis = svg.replace(col, "#9aa5ab")
    for scale in (1, 2):
        ic.addPixmap(_svg_pixmap(dis, size, scale), QIcon.Disabled)
    return ic


def _svg_pixmap(svg, size, scale):
    # paint at full device size into an explicit rectangle, then tag the scale: Qt on Windows at
    # 125-200% display scaling otherwise draws only the top-left quarter of the icon
    pm = QPixmap(QSize(size * scale, size * scale))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * scale, size * scale))
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


APP_MARK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 18"><rect x="1" y="2.5" width="16" height="13" rx="2.5" fill="#245a80"/>'
                '<rect x="3" y="5" width="12" height="8.5" rx="1" fill="#2d3337"/><circle cx="5.5" cy="7.5" r="1.3" fill="#cdd6dc"/>'
                '<circle cx="8.5" cy="7.5" r="1.3" fill="#cdd6dc"/><rect x="10.5" y="6.2" width="3" height="5.8" rx=".6" fill="#d8d2c6"/>'
                '<rect x="4.2" y="10" width="5.6" height="2.2" rx=".6" fill="#ccd8cd"/></svg>')


def app_icon():
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(QByteArray(APP_MARK_SVG.encode())).render(p, QRectF(0, 0, s, s))
        p.end()
        ic.addPixmap(pm)
    return ic
