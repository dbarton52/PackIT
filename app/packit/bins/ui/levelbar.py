"""The strip above the drawer: one tab per stacking level, Add level, and a
readout of how well the current level is held up by the bins below it."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QToolButton, QWidget

from .. import model as M
from .theme import icon


class LevelBar(QWidget):
    levelChosen = Signal(int)
    addLevel = Signal()

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("LevelBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(38)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(10, 6, 10, 0)
        self.lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.tabs = []
        self.add = QToolButton()
        self.add.setObjectName("AddLevel")
        self.add.setIcon(icon("plus"))
        self.add.setText("Add level")
        self.add.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.add.setToolTip("Add a level on top: a tray resting on these bins, or bins stacked on them")
        self.add.clicked.connect(self.addLevel.emit)
        self.support = QLabel()
        self.support.setObjectName("Hint")
        self.refresh()

    def refresh(self):
        doc = self.host.doc
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget()
            if w is not None and w not in (self.add, self.support):
                w.hide()
                w.deleteLater()
        for t in self.tabs:
            self.group.removeButton(t)
        self.tabs = []
        for i, lv in enumerate(doc.d["levels"]):
            t = QToolButton()
            t.setObjectName("LevelTab")
            t.setCheckable(True)
            t.setChecked(i == doc.cur)
            mode = "floor" if i == 0 else lv["mode"]
            sub = {"floor": "floor", "tray": "tray", "stack": "stacked"}[mode]
            t.setText("%s  ·  %s  ·  %s" % (lv["name"], sub, M.with_unit(doc.d, doc.level_height(i))))
            t.setToolTip("%s: %d bins, %s tall" % (lv["name"], len(lv["bins"]), M.with_unit(doc.d, doc.level_height(i))))
            t.clicked.connect(lambda _=False, i=i: self.levelChosen.emit(i))
            self.group.addButton(t)
            self.tabs.append(t)
            self.lay.addWidget(t, 0, Qt.AlignBottom)
        self.lay.addSpacing(6)
        self.lay.addWidget(self.add, 0, Qt.AlignVCenter)
        self.lay.addStretch(1)
        if doc.cur > 0:
            f = doc.support_fraction()
            mode = doc.level()["mode"]
            if mode == "tray":
                txt = "Tray supported under %d%% of its area" % round(f * 100)
                if f < 0.35:
                    txt += ": add bins below or shrink the tray"
            else:
                txt = "Stacked: drop bins onto same-size bins below that have a stacking rim"
            self.support.setText(txt)
            self.support.setObjectName("Warn" if (mode == "tray" and f < 0.35) else "Hint")
            self.support.style().unpolish(self.support)
            self.support.style().polish(self.support)
            self.support.show()
            self.lay.addWidget(self.support, 0, Qt.AlignVCenter)
        else:
            self.support.hide()
