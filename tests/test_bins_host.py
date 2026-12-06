"""Drawers of bins live in a PackIT project next to tool box inserts."""
import json

from PySide6.QtWidgets import QApplication


def _win(monkeypatch, kind="bins"):
    from packit import model as M
    from packit.ui import dialogs as D
    from packit.ui.main_window import MainWindow
    monkeypatch.setattr(D.NewContainerDialog, "ask", classmethod(lambda cls, *a, **k: ("Bench drawer", kind)))
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    return w


def test_add_bins_container_swaps_menus_and_toolbar(monkeypatch):
    w = _win(monkeypatch)
    w.command("addbox")
    assert len(w.boxes) == 2 and w.cur == 1 and w.boxes[1]["kind"] == "bins"
    bw = w.boxes[1]["win"]
    assert w.pages.currentWidget() is bw
    assert w.menus.currentWidget() is bw._bar
    assert not w.toolbar.isVisibleTo(w) and bw.toolbar.isVisibleTo(w)
    # PackIT's insert shortcuts are off while a drawer of bins shows, the container ones stay on
    assert not w.acts["save"].isEnabled() and w.acts["nextbox"].isEnabled()
    w.switch_container(0)
    assert w.pages.currentIndex() == 0 and w.menus.currentWidget() is w.mainbar
    assert w.acts["save"].isEnabled()
    w.dirty = False
    w.close()


def test_bins_edits_mark_the_project_and_save_round_trip(monkeypatch, tmp_path):
    from packit.ui.main_window import MainWindow
    w = _win(monkeypatch)
    w.command("addbox")
    bw = w.boxes[1]["win"]
    w.dirty = False
    n = len(bw.doc.level()["bins"])
    from packit.bins import model as BM
    bw.mutate(lambda: bw.doc.level()["bins"].append(BM.new_bin(bw.doc.next_id(), 0, 0, 42, 42)))
    assert len(bw.doc.level()["bins"]) == n + 1
    assert w.dirty
    path = str(tmp_path / "mixed.packit")
    assert w._save(path)
    assert not w.dirty
    w2 = MainWindow(path)
    kinds = [b["kind"] for b in w2.boxes]
    assert kinds == ["insert", "bins"]
    assert len(w2.boxes[1]["win"].doc.level()["bins"]) == n + 1
    for x in (w, w2):
        x.dirty = False
        x.close()


def test_opens_a_binmaker_layout(tmp_path):
    from packit.bins import model as BM
    from packit.ui.main_window import MainWindow
    d = BM.Doc()
    d.d["name"] = "Old drawer"
    p = tmp_path / "old.binlayout"
    p.write_text(json.dumps(d.d))
    w = MainWindow(str(p))
    assert [b["kind"] for b in w.boxes] == ["bins"]
    assert w.pages.currentWidget() is w.boxes[0]["win"]
    w.dirty = False
    w.close()


def test_export_project_writes_both_kinds(monkeypatch, tmp_path):
    from packit import exporter as E
    w = _win(monkeypatch)
    w.command("addbox")
    from packit.bins import model as BM
    bw = w.boxes[1]["win"]
    bw.doc.level()["bins"].append(BM.new_bin(bw.doc.next_id(), 0, 0, 42, 42))
    out = E.export_project(w.docs(), w.cache, "unique", ["3mf"],
                           str(tmp_path), current=0, bins_cache=w._bins_cache())
    names = [p.name for p in tmp_path.rglob("*") if p.is_file()]
    assert any(n.endswith(".3mf") for n in names), names
    w.dirty = False
    w.close()


def test_my_holders_never_land_in_a_drawer(monkeypatch, tmp_path):
    """Reopening a project whose current container is a drawer of bins, with My holders saved, used to put
    tool box holders into the drawer's custom sizes, and the drawer's bin list then failed."""
    import json
    from PySide6.QtCore import QSettings
    from packit import APP_NAME, model as M
    from packit.bins import model as BM
    from packit.ui.main_window import MainWindow
    st = QSettings(APP_NAME, APP_NAME)
    old = st.value("library/custom", "")
    st.setValue("library/custom", json.dumps([dict(M.LIB["gf21"], key="c1", custom=True, cat="custom")]))
    try:
        ins = M.sample_doc()
        path = tmp_path / "p.packit"
        path.write_text(M.project_json([ins, BM.Doc()], current=1))
        w = MainWindow(str(path))
        bins = w.boxes[1]["win"].doc
        assert all("w" in c for c in bins.d["custom"])
        assert any(c.get("key") == "c1" for c in w.boxes[0]["doc"].d["custom"])
        w.dirty = False
        w.close()
    finally:
        st.setValue("library/custom", old)
