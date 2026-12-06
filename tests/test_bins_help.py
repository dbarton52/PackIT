"""BinMaker's help checks, on the drawer of bins inside PackIT."""


import pytest
from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QHelpEvent, QImage, QPainter
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QToolTip


@pytest.fixture(autouse=True)
def _tools_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("PACKIT_TOOLS", str(tmp_path / "tools"))


def test_every_bins_control_has_a_hover_tip():
    import bins_tipaudit
    from PySide6.QtWidgets import QApplication
    assert bins_tipaudit.states(QApplication.instance()) == []


def _scenes():
    from packit.bins.ui import walkthrough as WT
    seen = []
    for st in WT.PIKA + WT.PHOTO + [WT.Step("", "", WT.s_choose, 4.0)]:
        if st.scene not in seen:
            seen.append(st)
    return seen


@pytest.mark.parametrize("step", _scenes(), ids=lambda s: s.scene.__name__)
def test_every_scene_draws_through_its_loop(step):
    from packit.bins.ui import walkthrough as WT
    img = QImage(int(WT.W), int(WT.H), QImage.Format_ARGB32)
    n = 40
    for k in range(n + 1):
        img.fill(0)
        p = QPainter(img)
        step.scene(p, step.period * k / n)
        p.end()
    # something was drawn
    assert img.pixel(int(WT.W / 2), int(WT.H / 2)) != 0 or img.pixel(10, 10) != 0


def test_guide_steps_through_both_ways_with_next():
    from packit.bins.ui import walkthrough as WT
    for card, steps in (("card_pika", WT.PIKA), ("card_photo", WT.PHOTO)):
        g = WT.CustomBinGuide()
        g.show()
        getattr(g, card).setChecked(True)
        assert g.next.isVisible() and g.next.text() == "Next"
        assert not g.back.isVisible()
        titles = []
        for i in range(len(steps)):
            g.next.click()
            titles.append(g.title.text())
            assert g.back.isVisible()
        assert titles == [s.title for s in steps]
        assert g.next.text() == "Finish"
        g.back.click()
        assert g.title.text() == steps[-2].title and g.next.text() == "Next"
        g.next.click()
        g.next.click()
        assert g.result() == WT.CustomBinGuide.Accepted and not g.isVisible()


def test_guide_pictures_ignore_clicks():
    from PySide6.QtCore import Qt
    from packit.bins.ui import walkthrough as WT
    g = WT.CustomBinGuide()
    assert g.anim.testAttribute(Qt.WA_TransparentForMouseEvents)


def test_custom_tool_bin_button_opens_the_guide(monkeypatch):
    from packit.bins.ui import walkthrough as WT
    from packit.bins.ui.main_window import BinsWindow as MainWindow
    opened = []
    monkeypatch.setattr(WT.CustomBinGuide, "exec", lambda self: opened.append(self) or 0)
    w = MainWindow(None)
    b = next(x for x in w.findChildren(QPushButton) if "Custom tool bin" in x.text())
    b.click()
    assert len(opened) == 1
    w.acts["toolguide"].trigger()
    assert len(opened) == 2
    w.dirty = False
    w.close()
