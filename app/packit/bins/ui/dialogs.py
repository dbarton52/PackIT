"""Dialogs: export, keyboard shortcuts, about."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from .. import __version__
from .. import exporter as X
from .. import meshio
from .theme import app_font


def _title(text):
    l = QLabel(text)
    l.setFont(app_font(13))
    l.setStyleSheet("font-weight:600")
    return l


def _foot(dlg, ok_text, ok_cb):
    foot = QWidget()
    foot.setObjectName("DialogFoot")
    foot.setAttribute(Qt.WA_StyledBackground)
    h = QHBoxLayout(foot)
    h.setContentsMargins(16, 10, 16, 10)
    h.addStretch(1)
    cancel = QPushButton("Cancel")
    cancel.clicked.connect(dlg.reject)
    ok = QPushButton(ok_text)
    ok.setObjectName("Primary")
    ok.setDefault(True)
    ok.clicked.connect(ok_cb)
    h.addWidget(cancel)
    h.addWidget(ok)
    return foot, ok


class BinsExportDialog(QDialog):
    def __init__(self, parent, doc, settings, has_selection, counts, boxes=1):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setMinimumWidth(540)
        self.doc, self.settings = doc, settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        v.addWidget(_title("Export for printing"))

        v.addWidget(self._label("What to export"))
        self.scope = QButtonGroup(self)
        scope_now = settings.value("bins/export/scope", "unique")
        for key, text in X.SCOPES.items():
            rb = QRadioButton(text)
            if key == "unique":
                rb.setText("%s  (%d files per format)" % (text, counts["unique"]))
            if key == "selected" and not has_selection:
                rb.setEnabled(False)
                rb.setText(text + "  (select a bin first)")
            rb.setProperty("key", key)
            rb.setToolTip({"unique": "One file per different part. Print each as many times as the print list says.",
                           "plate": "One file with every part where it sits in the drawer, to check the fit",
                           "selected": "Just the bin that is selected, with its own lid, dividers and baseplate"}
                          .get(key, ""))
            rb.setChecked(key == scope_now and rb.isEnabled())
            self.scope.addButton(rb)
            v.addWidget(rb)
        if not self.scope.checkedButton():
            self.scope.buttons()[0].setChecked(True)

        v.addWidget(self._label("File formats"))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        self.fmts = {}
        chosen = (settings.value("bins/export/formats", "3mf") or "3mf").split(",")
        for i, (k, (name, use)) in enumerate(meshio.FORMATS.items()):
            cb = QCheckBox(name)
            cb.setChecked(k in chosen)
            hint = QLabel(use)
            hint.setObjectName("Hint")
            g.addWidget(cb, i, 0)
            g.addWidget(hint, i, 1)
            self.fmts[k] = cb
        v.addLayout(g)
        n = QLabel("STEP (CAD) files aren't offered: bins are exported as print-ready meshes, in millimetres.")
        n.setObjectName("Hint")
        n.setWordWrap(True)
        v.addWidget(n)

        v.addWidget(self._label("Include"))
        g2 = QGridLayout()
        self.inc = {}
        for i, (k, text) in enumerate((("lids", "Lids"), ("dividers", "Removable dividers"), ("fillers", "Filler blocks"),
                                       ("baseplates", "Gridfinity baseplates"), ("trays", "Level trays"))):
            cb = QCheckBox(text)
            cb.setChecked(settings.value("bins/export/inc_" + k, "true") == "true")
            g2.addWidget(cb, i // 3, i % 3)
            self.inc[k] = cb
        v.addLayout(g2)
        self.csv = QCheckBox("Also write a print list (CSV) with quantities and sizes")
        self.csv.setChecked(settings.value("bins/export/csv", "true") == "true")
        v.addWidget(self.csv)
        self.allboxes = QCheckBox("Every container in this project (%d), each in a folder of its own" % boxes)
        self.allboxes.setToolTip("Exports each drawer, tub or case into its own folder, plus one print list for the "
                                 "whole project. The choices here apply to this drawer; the others export everything.")
        self.allboxes.setChecked(boxes > 1 and settings.value("export/allboxes", "true") == "true")
        self.allboxes.setVisible(boxes > 1)
        v.addWidget(self.allboxes)

        v.addWidget(self._label("Folder"))
        row = QHBoxLayout()
        default = settings.value("export/folder", "") or os.path.join(os.path.expanduser("~"), "Documents",
                                                                       "PackIT exports")
        self.folder = QLineEdit(default)
        self.folder.setToolTip("The folder the print files go in")
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(b)
        v.addLayout(row)
        self.err = QLabel("")
        self.err.setObjectName("Warn")
        self.err.hide()
        v.addWidget(self.err)
        outer.addWidget(body)
        foot, self.ok = _foot(self, "Export", self._accept)
        outer.addWidget(foot)

    def _label(self, t):
        l = QLabel(t)
        l.setObjectName("GroupTitle")
        l.setContentsMargins(0, 6, 0, 0)
        return l

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Export to folder", self.folder.text())
        if d:
            self.folder.setText(d)

    def _accept(self):
        fm = [k for k, cb in self.fmts.items() if cb.isChecked()]
        if not fm:
            self.err.setText("Pick at least one file format.")
            self.err.show()
            return
        if not self.folder.text().strip():
            self.err.setText("Choose a folder to export to.")
            self.err.show()
            return
        s = self.settings
        s.setValue("bins/export/scope", self.result_scope())
        s.setValue("bins/export/formats", ",".join(fm))
        for k, cb in self.inc.items():
            s.setValue("bins/export/inc_" + k, "true" if cb.isChecked() else "false")
        s.setValue("bins/export/csv", "true" if self.csv.isChecked() else "false")
        s.setValue("export/folder", self.folder.text().strip())
        if not self.allboxes.isHidden():
            s.setValue("export/allboxes", "true" if self.allboxes.isChecked() else "false")
        self.accept()

    def result_scope(self):
        return self.scope.checkedButton().property("key")

    def result(self):
        return {"scope": self.result_scope(), "formats": [k for k, cb in self.fmts.items() if cb.isChecked()],
                "include": {k: cb.isChecked() for k, cb in self.inc.items()}, "folder": self.folder.text().strip(),
                "csv": self.csv.isChecked(), "all": self.allboxes.isChecked() and not self.allboxes.isHidden()}


SHORTCUTS = [
    ("Ctrl+N", "New layout"), ("Ctrl+O", "Open"), ("Ctrl+S", "Save"), ("Ctrl+Shift+S", "Save as"),
    ("Ctrl+E", "Export"), ("Ctrl+Z", "Undo"), ("Ctrl+Y", "Redo"), ("Ctrl+D", "Duplicate the selected bin"),
    ("Delete", "Delete the selected bin"), ("R", "Rotate the selected bin, or the bin you're dragging"),
    ("E or double-click", "Edit the selected bin's walls and dividers"),
    ("Arrow keys", "Nudge the selected bin (Shift: bigger steps)"), ("Page Up / Page Down", "Switch level"),
    ("Esc", "Cancel a drag, or clear the selection"), ("1 / 2", "Plan view / 3D view"),
    ("Ctrl+0", "Fit the drawer to the window"), ("Mouse wheel", "Zoom; middle button or Alt+drag pans"),
]


class InfoDialog(QDialog):
    def __init__(self, parent, title, rows=None, text=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(8)
        v.addWidget(_title(title))
        if rows:
            g = QGridLayout()
            g.setHorizontalSpacing(18)
            g.setVerticalSpacing(5)
            for i, (k, d) in enumerate(rows):
                a = QLabel(k)
                a.setStyleSheet("font-weight:600")
                g.addWidget(a, i, 0)
                g.addWidget(QLabel(d), i, 1)
            v.addLayout(g)
        if text:
            l = QLabel(text)
            l.setWordWrap(True)
            l.setTextFormat(Qt.RichText)
            l.setOpenExternalLinks(True)
            v.addWidget(l)
        outer.addWidget(body)
        foot, ok = _foot(self, "Close", self.accept)
        foot.findChildren(QPushButton)[0].hide()
        outer.addWidget(foot)


def about_text():
    return ("<p><b>PackIT %s</b></p>"
            "<p>Lay out 3D-printable bins for a drawer or toolbox, then export them ready to print. "
            "Flat bins, Gridfinity bins, tool-cutout bins from 3D scans, and stacked levels.</p>"
            "<p>Bin shapes come from the Drawer Bin Generator add-in for Fusion 360. "
            "Built with Python, Qt (PySide6) and Manifold.</p>"
            "<p>Layouts are saved as .binlayout files (plain JSON).</p>" % __version__)
