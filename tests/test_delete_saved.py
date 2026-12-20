"""Saved holders and tools can be deleted for good, not just taken out of one layout."""
import json

from PySide6.QtWidgets import QApplication


def _win():
    from packit import model as M
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.settings.setValue("library/custom", "[]")
    w.settings.setValue("library/custom_deleted", "[]")
    w.doc = M.sample_doc()
    w._after_load(False)
    return w


def _holder(name, key):
    return {"key": key, "cat": "custom", "name": name, "desc": "", "geo": "pocket",
            "p": {"pw": 20.0, "pd": 30.0}, "h": 20.0, "up": 60.0, "through": False, "custom": True}


def test_deleted_holder_stays_gone_after_undo_and_reopening_an_older_layout(tmp_path):
    w = _win()
    w._custom_added(_holder("Scanned pliers", "c111"))
    w._custom_added(_holder("Caliper", "c222"))
    old = tmp_path / "old.packit"
    w._save(str(old))
    assert old.exists()
    i = [c["key"] for c in w.doc.d["custom"]].index("c111")
    w._custom_removed(i, ask=False)
    keys = lambda: [c["key"] for c in w.doc.d["custom"]]
    assert "c111" not in keys() and "c222" in keys()
    assert [c["key"] for c in json.loads(w.settings.value("library/custom"))] == ["c222"]
    # undoing an earlier step doesn't bring it back
    w.command("undo")
    assert "c111" not in keys()
    w._save_customs()
    assert "c111" not in w.settings.value("library/custom")
    # nor does opening the layout saved before the delete
    w.dirty = False
    assert w._load(str(old), quiet=True)
    assert "c111" not in keys() and "c222" in keys()
    # a new layout doesn't have it either
    w.dirty = False
    w.command("new")
    assert "c111" not in keys()
    w.dirty = False
    w.close()


def test_saved_holder_keys_are_never_reused():
    w = _win()
    w._custom_added(_holder("A", "c5"))
    h = w.doc.holders()[0]
    w.sel = h["id"]
    w.command("savepreset")
    new = w.doc.d["custom"][-1]["key"]
    assert new != "c5" and int(new[1:]) > 10 ** 12
    w.dirty = False
    w.close()


def test_delete_a_saved_tool_from_the_tool_box_list():
    from packit.bins import toolshape as TS
    from packit.bins.ui import tool_library as TL
    sh = TS.flat_shape("Scanned driver", [[(0, 0), (60, 0), (60, 15), (0, 15)]], 10.0, {"type": "template"})
    TL.save(sh)
    w = _win()
    assert TL.find(sh["id"]) is not None
    w.delete_shaped_tool(TL.find(sh["id"]), ask=False)
    assert TL.find(sh["id"]) is None
    w.dirty = False
    w.close()


def test_tray_editor_deletes_a_saved_tool_and_stops_listing_it():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget
    from packit.bins import model as BM
    from packit.bins import toolshape as TS
    from packit.bins import tooltray as TT
    from packit.bins.ui import tool_library as TL
    from packit.bins.ui.tray_editor import TrayEditor
    used = TS.flat_shape("In use", [[(0, 0), (50, 0), (50, 12), (0, 12)]], 8.0, {"type": "template"})
    spare = TS.flat_shape("Spare scan", [[(0, 0), (40, 0), (40, 10), (0, 10)]], 8.0, {"type": "template"})
    TL.save(used)
    TL.save(spare)
    doc = BM.Doc()
    b = BM.new_bin(doc.next_id(), 0, 0, 84.0 - BM.GFGAP, 42.0 - BM.GFGAP, kind="gf", handle="none")
    doc.d["levels"][0]["bins"].append(b)
    TT.add_tool(doc, b, used)
    doc.d.setdefault("tools", {})[spare["id"]] = dict(spare)   # a stale copy nothing uses
    host = QWidget()
    host.doc = doc
    ed = TrayEditor(host, doc, b)

    def listed():
        return [ed.lib.item(i).data(Qt.UserRole)["id"] for i in range(ed.lib.count())
                if ed.lib.item(i).data(Qt.UserRole)]
    assert spare["id"] in listed() and used["id"] in listed()
    ed._delete_saved(TL.find(spare["id"]), ask=False)
    ed._delete_saved(TL.find(used["id"]), ask=False)
    assert TL.find(spare["id"]) is None and TL.find(used["id"]) is None
    # the unused one is gone; the one a pocket here still uses stays offered, marked as only in this layout
    assert spare["id"] not in listed() and used["id"] in listed()
    ed.close()
