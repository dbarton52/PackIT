"""Every exported part fits the printer bed, and one bed is used for the whole project."""
import itertools

import numpy as np
import pytest


def _doc(W, D, mount, bed, side="end", r=10.0, tray=False):
    from packit import model as M
    doc = M.sample_doc()
    doc.plate["mount"] = mount
    doc.plate["gfSide"] = side
    doc.box.update(W=float(W), D=float(D), r=r)
    doc.plate["bed"] = {"x": float(bed[0]), "y": float(bed[1])}
    doc.resnap()
    if tray:
        doc.add_tray()
    return doc


CASES = [(W, D, m, bed, side) for (W, D), m, bed, side in itertools.product(
    ((320, 250), (500, 320), (437, 291)), ("gridfinity", "screw"), ((220, 220), (235, 250), (180, 256)),
    ("end", "split"))]


@pytest.mark.parametrize("W,D,mount,bed,side", CASES)
def test_plate_tiles_fit_the_bed(W, D, mount, bed, side):
    from packit import model as M, solids as S
    doc = _doc(W, D, mount, bed, side, tray=(W == 500))
    n = 0
    for p in S.parts_for(doc):
        sol = p["build"]()
        if sol is None:
            continue
        b = sol.bounding_box()
        w, d = b[3] - b[0], b[4] - b[1]
        if p["kind"] == "plate":
            # tiles print the way they're laid out, with the bed margin to spare
            assert w <= bed[0] - M.BED_MARGIN + 0.01 and d <= bed[1] - M.BED_MARGIN + 0.01, (p["name"], w, d)
            n += 1
        else:
            assert (w <= bed[0] + .01 and d <= bed[1] + .01) or (w <= bed[1] + .01 and d <= bed[0] + .01), \
                (p["name"], w, d)
    assert n >= 2


def test_largest_tile_matches_the_real_tiles():
    from packit import solids as S
    for mount in ("gridfinity", "screw"):
        doc = _doc(500, 320, mount, (220, 220))
        tw, td = doc.largest_tile()
        for _, sol, _ in S.tile_solids(doc, "floor"):
            b = sol.bounding_box()
            assert b[3] - b[0] <= tw + 1.0 and b[4] - b[1] <= td + 1.0


def test_too_big_parts_are_named():
    from packit import exporter as X
    v = np.array([[0, 0, 0], [230, 210, 5]], np.float32)
    built = [({"name": "Plate tile 1", "kind": "plate"}, (v, np.zeros((0, 3), np.uint32)))]
    assert X.too_big({"x": 220, "y": 220}, built)
    assert not X.too_big({"x": 235, "y": 235}, built)
    assert "won't fit" in X.bed_warnings({"x": 220, "y": 220}, built)[0]


def test_tile_parts_keep_their_numbers():
    from packit import solids as S
    doc = _doc(500, 320, "gridfinity", (220, 220))
    tiles = S.tile_solids(doc, "floor")
    nx, ny, _, _ = doc.tiles()
    assert [t[0] for t in tiles] == ["Tile %d" % (k + 1) for k in range(nx * ny)]


def test_one_printer_bed_for_every_container(monkeypatch):
    from packit import model as M
    from packit.ui.dialogs import NewContainerDialog
    from packit.ui.main_window import MainWindow
    w = MainWindow(None)
    w.doc = M.sample_doc()
    w._after_load(False)
    w.set_printer_bed({"x": 220, "y": 220})
    monkeypatch.setattr(NewContainerDialog, "ask", staticmethod(lambda *a, **k: ("Drawer", "bins")))
    w.command("addbox")
    monkeypatch.setattr(NewContainerDialog, "ask", staticmethod(lambda *a, **k: ("Box 3", "insert")))
    w.command("addbox")
    beds = [(b["win"].doc.d["bed"] if b["kind"] == "bins" else b["doc"].plate["bed"]) for b in w.boxes]
    assert all((b["x"], b["y"]) == (220.0, 220.0) for b in beds), beds
    # changing it anywhere changes it everywhere, and it's remembered for the next project
    w.set_printer_bed({"x": 250, "y": 250})
    beds = [(b["win"].doc.d["bed"] if b["kind"] == "bins" else b["doc"].plate["bed"]) for b in w.boxes]
    assert all((b["x"], b["y"]) == (250.0, 250.0) for b in beds)
    assert w.printer_bed() == {"x": 250.0, "y": 250.0, "edge": 0.0}
    w.dirty = False
    w.close()
    w2 = MainWindow(None)
    d = M.sample_doc()
    d.plate["bed"] = {"x": 300.0, "y": 300.0}
    w2.doc = d
    w2._after_load(False)
    assert (w2.doc.plate["bed"]["x"], w2.doc.plate["bed"]["y"]) == (250.0, 250.0)
    w2.dirty = False
    w2.close()


@pytest.mark.parametrize("W,D,side", [(320, 250, "start"), (500, 320, "end"), (600, 450, "split")])
def test_unprintable_edge_keeps_tiles_inside_it(W, D, side):
    from packit import model as M, solids as S
    doc = _doc(W, D, "gridfinity", (256, 256), side)
    doc.plate["bed"]["edge"] = 5.5           # a 256 mm bed that prints parts up to 245 mm
    doc.resnap()
    for _, sol, _ in S.tile_solids(doc, "floor"):
        b = sol.bounding_box()
        assert b[3] - b[0] <= 245 - M.BED_MARGIN + .01 and b[4] - b[1] <= 245 - M.BED_MARGIN + .01


def test_too_big_uses_the_printable_area():
    from packit import exporter as X
    v = np.array([[0, 0, 0], [250, 200, 5]], np.float32)
    built = [({"name": "Plate tile 1", "kind": "plate"}, (v, np.zeros((0, 3), np.uint32)))]
    assert not X.too_big({"x": 256, "y": 256}, built)
    assert X.too_big({"x": 256, "y": 256, "edge": 5.5}, built)
