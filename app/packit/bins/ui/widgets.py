"""Small shared widgets: collapsible sections, length fields, segmented buttons."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

from .. import model as M
from .theme import C, icon
from ...ui.widgets import swap_scroll  # noqa: F401  (shared with the drawer of bins)

_open_state = {}


class Section(QWidget):
    """A titled block that folds. Remembers whether it was open across rebuilds."""

    def __init__(self, title, key=None, open_=True):
        super().__init__()
        self.key = key or title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 8)
        lay.setSpacing(4)
        self.head = QToolButton()
        self.head.setObjectName("SecHead")
        self.head.setText(title)
        self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setCursor(Qt.PointingHandCursor)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnMinimumWidth(0, 96)
        self.grid.setColumnStretch(1, 1)
        lay.addWidget(self.head)
        lay.addWidget(self.body)
        line = QFrame()
        line.setObjectName("Sep")
        lay.addWidget(line)
        self._open = _open_state.get(self.key, open_)
        self.head.clicked.connect(self.toggle)
        self._apply()
        self.row = 0

    def toggle(self):
        self._open = not self._open
        _open_state[self.key] = self._open
        self._apply()

    def _apply(self):
        self.body.setVisible(self._open)
        self.head.setIcon(icon("chevdown" if self._open else "chev", C["ink2"], 12))

    def add(self, label, widget):
        if label:
            l = QLabel(label)
            l.setObjectName("Hint")
            l.setWordWrap(True)
            self.grid.addWidget(l, self.row, 0)
            self.grid.addWidget(widget, self.row, 1)
        else:
            self.grid.addWidget(widget, self.row, 0, 1, 2)
        self.row += 1
        return widget

    def note(self, text, warn=False):
        l = QLabel(text)
        l.setObjectName("Warn" if warn else "Note")
        l.setWordWrap(True)
        return self.add(None, l)


class LenEdit(QWidget):
    """A length field in the document's units. Accepts fractions and 'mm'/'in' suffixes.
    Emits committed(value_mm or None) when editing finishes and the text changed."""
    committed = Signal(object)

    def __init__(self, doc, mm, placeholder_mm=None, unit=None, integer=False):
        super().__init__()
        self.doc, self.integer = doc, integer
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.e = QLineEdit()
        self.e.setAlignment(Qt.AlignRight)
        self.e.setMinimumWidth(40)
        self.unit = unit if unit is not None else M.unit_label(doc.d)
        if integer:
            self.e.setText("" if mm is None else str(int(mm)))
            if placeholder_mm is not None:
                self.e.setPlaceholderText(str(placeholder_mm))
        else:
            self.e.setText("" if mm is None else M.to_units(doc.d, mm))
            if placeholder_mm is not None:
                self.e.setPlaceholderText(M.to_units(doc.d, placeholder_mm))
        self.e.setTextMargins(0, 0, 4, 0)
        lay.addWidget(self.e, 1)
        u = QLabel(self.unit)
        u.setObjectName("Unit")
        u.setContentsMargins(6, 0, 0, 0)
        lay.addWidget(u)
        self._start = self.e.text()
        self.e.editingFinished.connect(self._done)

    def _done(self):
        t = self.e.text().strip()
        if t == self._start:
            return
        self._start = t
        if not t:
            self.committed.emit(None)
            return
        if self.integer:
            try:
                self.committed.emit(int(float(t)))
            except ValueError:
                self.committed.emit("bad")
            return
        v = M.parse_length(self.doc.d, t)
        self.committed.emit(v if v is not None else "bad")


class Seg(QWidget):
    """Segmented choice (two or three buttons)."""
    changed = Signal(str)

    def __init__(self, options, current):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        n = len(options)
        for i, (val, text) in enumerate(options):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setProperty("seg", True)
            if i == 0:
                b.setProperty("segFirst", True)
            if i == n - 1:
                b.setProperty("segLast", True)
            b.setChecked(val == current)
            b.setProperty("val", val)
            b.clicked.connect(lambda _=False, v=val: self.changed.emit(v))
            self.group.addButton(b)
            lay.addWidget(b, 1)

    def set(self, val):
        for b in self.group.buttons():
            b.setChecked(b.property("val") == val)


class ScoopPicker(QWidget):
    """Click a wall to toggle its scoop."""
    toggled = Signal(str)

    def __init__(self, on, blocked, color):
        super().__init__()
        self.on, self.blocked, self.color = set(on), set(blocked), color
        self.setFixedSize(112, 112)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click a wall to add or remove a finger scoop")
        self.walls = {"back": (22, 4, 68, 12), "front": (22, 96, 68, 12), "left": (4, 22, 12, 68), "right": (96, 22, 12, 68)}

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#7d8a90"), 1))
        p.setBrush(QColor(self.color))
        p.drawRoundedRect(14, 14, 84, 84, 6, 6)
        for name, (x, y, w, h) in self.walls.items():
            if name in self.blocked:
                p.setBrush(QColor("#e3e7e9"))
                p.setPen(QPen(QColor("#b8c2c8"), 1))
            elif name in self.on:
                p.setBrush(QColor(C["accent"]))
                p.setPen(QPen(QColor(C["accentHi"]), 1))
            else:
                p.setBrush(QColor("#ffffff"))
                p.setPen(QPen(QColor("#9aa6ab"), 1))
            p.drawRoundedRect(x, y, w, h, 2, 2)
        p.setPen(QColor(C["ink2"]))
        p.drawText(14, 14, 84, 84, Qt.AlignCenter, "front ↓")

    def mousePressEvent(self, e):
        for name, (x, y, w, h) in self.walls.items():
            if x - 3 <= e.position().x() <= x + w + 3 and y - 3 <= e.position().y() <= y + h + 3:
                self.toggled.emit(name)
                return
