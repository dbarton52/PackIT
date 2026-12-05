"""Hover tips for every control a person can change.

Tips live here in one table instead of beside each widget, so the wording stays consistent and every
control gets one. A widget's own setToolTip() still wins. Otherwise the tip is found, when the pointer
rests on the control, from (in order): the window it is in plus its row label, its row label, its own
text, or its placeholder. install() hooks this into the application; resolve() is what tests check."""

import re
import traceback

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QFormLayout, QGridLayout,
                               QBoxLayout, QLabel, QLineEdit, QMenu, QToolTip, QWidget)

# widgets that hold a field and speak for it
_HOLDERS = ("LenEdit", "Seg", "NameRow", "Field")

TIPS = {}       # key -> tip; keys are normalised text (see _norm), optionally "Window|key"
PATTERNS = []   # (compiled regex, tip) for text that changes, such as "Apply to all 120 × 80"


def _norm(t):
    t = (t or "").replace("&&", "\0").replace("&", "").replace("\0", "&")
    t = t.replace("…", "").replace("...", "").strip().rstrip(":").strip()
    return re.sub(r"\s+", " ", t).lower()


def _window_name(w):
    """The class name of the window w is in: its dialog or main window, or a main window embedded in another
    (a drawer of bins sits inside PackIT's window)."""
    from PySide6.QtWidgets import QMainWindow
    p = w
    while p is not None:
        # a drawer's menu bar and toolbar move up into PackIT's window but keep the drawer's tips
        tag = p.property("tipWindow")
        if tag:
            return tag
        if p.isWindow() or isinstance(p, QMainWindow):
            return type(p).__name__
        p = p.parentWidget()
    return ""


def _holding(lay, w):
    """The layout, lay or one nested in it, that holds w directly."""
    if lay.indexOf(w) >= 0:
        return lay
    for i in range(lay.count()):
        sub = lay.itemAt(i).layout()
        if sub is not None:
            got = _holding(sub, w)
            if got is not None:
                return got
    return None


def _row_label(w):
    """The text of the label beside w in its form, grid or row, if any."""
    p = w.parentWidget()
    while p is not None:
        lay = p.layout()
        if lay is not None:
            lay = _holding(lay, w) or lay
            idx = lay.indexOf(w)
            if idx >= 0:
                if isinstance(lay, QGridLayout):
                    r, c, _, _ = lay.getItemPosition(idx)
                    for cc in range(c - 1, -1, -1):
                        it = lay.itemAtPosition(r, cc)
                        if it is not None and isinstance(it.widget(), QLabel) and it.widget().text():
                            return it.widget().text()
                    # a heading above the field, as in a Width / Depth / Height row; not a label that
                    # already has its own field beside it
                    it = lay.itemAtPosition(r - 1, c) if r > 0 else None
                    nxt = lay.itemAtPosition(r - 1, c + 1) if r > 0 else None
                    if it is not None and isinstance(it.widget(), QLabel) and it.widget().text() and \
                            (nxt is None or isinstance(nxt.widget(), QLabel)):
                        return it.widget().text()
                elif isinstance(lay, QFormLayout):
                    lab = lay.labelForField(w)
                    if isinstance(lab, QLabel):
                        return lab.text()
                elif isinstance(lay, QBoxLayout):
                    it = lay.itemAt(idx - 1).widget() if idx > 0 else None
                    if isinstance(it, QLabel) and 0 < len(it.text()) < 40 and it.objectName() != "Unit":
                        return it.text()
                return None
        # w sits in a layout of an ancestor further up only through a holder widget
        return None
    return None


def _section(w):
    p = w.parentWidget()
    while p is not None:
        if type(p).__name__ == "Section":
            return p.head.text()
        p = p.parentWidget()
    return ""


def _own_text(w):
    if isinstance(w, QAbstractButton):
        return w.text()
    if isinstance(w, QLineEdit):
        return w.placeholderText()
    return ""


def _look(win, key, sec=""):
    if not key:
        return None
    k = _norm(key)
    if not k:
        return None
    sec = _norm(sec)
    for kk in (win + "|" + sec + "|" + k, sec + "|" + k, win + "|" + k, k):
        if kk in TIPS:
            return TIPS[kk]
    for rx, tip in PATTERNS:
        if rx.fullmatch(k):
            return tip
    return None


def resolve(w):
    """The hover tip for a widget, or "" if it has none."""
    seen = 0
    while w is not None and seen < 3:
        if w.toolTip():
            return w.toolTip()
        win = _window_name(w)
        sec = _section(w)
        if isinstance(w, QAbstractButton):
            tip = _look(win, _own_text(w), sec) or _look(win, _row_label(w), sec)
        else:
            tip = _look(win, _row_label(w), sec) or _look(win, _own_text(w), sec)
        if not tip and type(w).__name__ == "LenEdit":
            tip = _look(win, "unit:" + str(w.unit), sec)
        if tip:
            return tip
        p = w.parentWidget()
        if p is None or not (type(p).__name__ in _HOLDERS or type(p) is QWidget
                             or isinstance(p, (QComboBox, QAbstractSpinBox))):
            return ""
        w, seen = p, seen + 1
    return ""


def action_tip(a, win=""):
    t = a.toolTip()
    if t and t not in (a.iconText(), a.text().replace("&", "")):
        return t
    return _look(win, a.text()) or ""


class _Filter(QObject):
    def eventFilter(self, obj, ev):
        # This filter sees every event in the app. An error raised by other Python code while Qt handled an
        # event (such as a 3D driver error in paintGL) can surface here; report it and carry on, as Qt would
        # without the filter, instead of letting it unwind through whatever started the event.
        try:
            return self._filter(obj, ev)
        except Exception:
            traceback.print_exc()
            return False

    def _filter(self, obj, ev):
        if ev.type() == QEvent.ToolTip and isinstance(obj, QWidget):
            if isinstance(obj, QMenu):
                a = obj.actionAt(ev.pos())
                tip = action_tip(a, _window_name(obj.parentWidget() or obj)) if a is not None else ""
                if tip:
                    QToolTip.showText(ev.globalPos(), tip, obj, obj.actionGeometry(a))
                else:
                    QToolTip.hideText()
                return True
            if not obj.toolTip():
                tip = resolve(obj)
                if tip:
                    QToolTip.showText(ev.globalPos(), tip, obj)
                    return True
        return False


_filter = None


def install(app=None):
    global _filter
    app = app or QApplication.instance()
    if _filter is None:
        _filter = _Filter(app)
        app.installEventFilter(_filter)


def _key(k):
    parts = k.split("|")
    return "|".join(x if re.fullmatch(r"[A-Z]\w*(Window|Dialog|Editor|Guide)", x) else _norm(x) for x in parts)


def add(table=None, patterns=None, windows=None):
    """Add tips. With windows, a key that doesn't name its own window is kept for those windows only."""
    for k, v in (table or {}).items():
        if windows and not re.match(r"[A-Z]\w*(Window|Dialog|Editor|Guide)\|", k):
            for w in windows:
                TIPS[_key(w + "|" + k)] = v
        else:
            TIPS[_key(k)] = v
    for rx, v in (patterns or []):
        PATTERNS.append((re.compile(rx, re.I), v))
