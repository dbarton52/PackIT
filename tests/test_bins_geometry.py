import os
import zipfile

import manifold3d as m3d
import numpy as np

from packit.bins import exporter as X
from packit.bins import geometry as G
from packit.bins import meshio
from packit.bins import model as M


def _wrench(path):
    s = (m3d.Manifold.cube((110, 14, 6)).translate((0, -7, 0))
         + m3d.Manifold.cylinder(6, 16, 16, 48).translate((120, 0, 0)))
    me = s.to_mesh()
    meshio.write(path, [("wrench", np.asarray(me.vert_properties)[:, :3], np.asarray(me.tri_verts))], "stl")


def test_every_sample_part_builds():
    doc = M.sample_doc()
    cache = G.PartCache()
    parts = G.parts_for(doc)
    assert len(parts) > 8
    for p in parts:
        arr = cache.get(p)
        assert arr is not None, (p["name"], p["meta"].get("error"))
        assert len(arr[1]) > 0


def test_tool_cutout_pocket(tmp_path):
    path = str(tmp_path / "wrench.stl")
    _wrench(path)
    doc = M.Doc()
    b = M.new_bin(1, 10, 10, 160, 50, kind="tool")
    b["model"]["path"] = path
    doc.level()["bins"].append(b)
    solid, notes = G.tool_bin_solid(doc, b, 30.0)
    block = 160 * 50 * 30
    assert 0.5 * block < solid.volume() < 0.97 * block    # something was cut out
    assert solid.status() == m3d.Error.NoError


def test_export_formats(tmp_path):
    doc = M.sample_doc()
    files, warns = X.export(doc, G.PartCache(), "unique", list(meshio.FORMATS), {}, str(tmp_path))
    exts = {os.path.splitext(f)[1] for f in files}
    assert exts == {".3mf", ".stl", ".obj", ".ply", ".glb", ".csv"}
    one = next(f for f in files if f.endswith(".3mf"))
    with zipfile.ZipFile(one) as z:
        assert "3D/3dmodel.model" in z.namelist()
    stl = next(f for f in files if f.endswith(".stl"))
    v, f = meshio.load_mesh(stl)
    assert len(f) > 0


def test_plate_export(tmp_path):
    doc = M.sample_doc()
    files, _ = X.export(doc, G.PartCache(), "plate", ["stl"], {}, str(tmp_path), csv_list=False)
    assert len(files) == 1 and os.path.getsize(files[0]) > 10000
