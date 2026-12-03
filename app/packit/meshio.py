"""Reading and writing triangle meshes. numpy only, so exports stay fast and
the installer stays small. trimesh is used as a fallback reader when present."""

import io
import json
import os
import struct
import threading
import zipfile
import xml.etree.ElementTree as ET

import numpy as np

READ_FILTER = "3D models (*.stl *.obj *.3mf *.ply);;All files (*)"
FORMATS = {
    "3mf": ("3MF", "Slicers; keeps each part as a named object"),
    "stl": ("STL", "Works in every slicer"),
    "obj": ("OBJ", "Mesh and design tools"),
    "ply": ("PLY", "Mesh and scan tools"),
    "glb": ("GLB", "3D viewers, Blender, web"),
}

_cache, _cache_lock = {}, threading.Lock()


# ------------------------------------------------------------------ reading
def load_mesh(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".stl":
        return _read_stl(path)
    if ext == ".obj":
        return _read_obj(path)
    if ext == ".3mf":
        return _read_3mf(path)
    try:
        import trimesh
        m = trimesh.load(path, force="mesh")
        return np.asarray(m.vertices, float), np.asarray(m.faces, np.int64)
    except Exception as e:
        raise ValueError("Can't read %s files: %s" % (ext or "these", e))


def load_mesh_cached(path):
    if not path or not os.path.exists(path):
        return None
    key = (path, os.path.getmtime(path))
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    try:
        v, f = load_mesh(path)
    except Exception:
        return None
    with _cache_lock:
        _cache[key] = (v, f)
    return v, f


def _weld(tris):
    """(N,3,3) triangle soup -> shared vertices + faces."""
    flat = tris.reshape(-1, 3)
    q = np.round(flat, 5)
    uniq, inv = np.unique(q, axis=0, return_inverse=True)
    return uniq.astype(float), inv.reshape(-1, 3).astype(np.int64)


def _read_stl(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) >= 84:
        n = struct.unpack_from("<I", data, 80)[0]
        if 84 + n * 50 == len(data):
            rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                                count=n, offset=84)
            return _weld(rec["v"].astype(float))
    pts = [list(map(float, ln.split()[1:4])) for ln in data.decode("latin-1").splitlines()
           if ln.strip().startswith("vertex")]
    if not pts or len(pts) % 3:
        raise ValueError("This STL file has no triangles.")
    return _weld(np.array(pts, float).reshape(-1, 3, 3))


def _read_obj(path):
    vs, fs = [], []
    with open(path, "r", errors="replace") as fh:
        for ln in fh:
            if ln.startswith("v "):
                vs.append([float(t) for t in ln.split()[1:4]])
            elif ln.startswith("f "):
                idx = [int(t.split("/")[0]) for t in ln.split()[1:]]
                idx = [i - 1 if i > 0 else len(vs) + i for i in idx]
                for k in range(1, len(idx) - 1):
                    fs.append([idx[0], idx[k], idx[k + 1]])
    if not fs:
        raise ValueError("This OBJ file has no faces.")
    return np.array(vs, float), np.array(fs, np.int64)


def _read_3mf(path):
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.lower().endswith(".model")), None)
        if not name:
            raise ValueError("This 3MF file has no model.")
        root = ET.fromstring(z.read(name))
    ns = {"m": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {"m": ""}
    vs, fs = [], []
    for mesh in root.iter("{%s}mesh" % ns["m"]):
        base = len(vs)
        for v in mesh.iter("{%s}vertex" % ns["m"]):
            vs.append([float(v.get("x")), float(v.get("y")), float(v.get("z"))])
        for t in mesh.iter("{%s}triangle" % ns["m"]):
            fs.append([base + int(t.get("v1")), base + int(t.get("v2")), base + int(t.get("v3"))])
    if not fs:
        raise ValueError("This 3MF file has no triangles.")
    return np.array(vs, float), np.array(fs, np.int64)


# ------------------------------------------------------------------ writing
def write(path, objects, fmt):
    """objects: list of (name, verts Nx3, faces Mx3), already placed."""
    fmt = fmt.lower()
    {"stl": write_stl, "obj": write_obj, "3mf": write_3mf, "ply": write_ply, "glb": write_glb}[fmt](path, objects)


def _merge(objects):
    vs, fs, off = [], [], 0
    for _, v, f in objects:
        vs.append(np.asarray(v, np.float32))
        fs.append(np.asarray(f, np.int64) + off)
        off += len(v)
    return np.vstack(vs), np.vstack(fs)


def write_stl(path, objects):
    v, f = _merge(objects)
    tri = v[f].astype(np.float32)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = (n / np.where(ln == 0, 1, ln)).astype(np.float32)
    rec = np.zeros(len(f), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = n, tri
    with open(path, "wb") as fh:
        head = ("BinMaker: " + ", ".join(o[0] for o in objects))[:80].encode("ascii", "replace")
        fh.write(head.ljust(80, b" "))
        fh.write(struct.pack("<I", len(f)))
        fh.write(rec.tobytes())


def write_obj(path, objects):
    out, off = io.StringIO(), 1
    out.write("# BinMaker\n# units: millimetres\n")
    for name, v, f in objects:
        out.write("o %s\n" % name.replace(" ", "_"))
        np.savetxt(out, v, fmt="v %.4f %.4f %.4f")
        np.savetxt(out, np.asarray(f) + off, fmt="f %d %d %d")
        off += len(v)
    with open(path, "w") as fh:
        fh.write(out.getvalue())


def write_ply(path, objects):
    v, f = _merge(objects)
    with open(path, "wb") as fh:
        fh.write(("ply\nformat binary_little_endian 1.0\ncomment BinMaker, millimetres\n"
                  "element vertex %d\nproperty float x\nproperty float y\nproperty float z\n"
                  "element face %d\nproperty list uchar int vertex_indices\nend_header\n" % (len(v), len(f))).encode())
        fh.write(np.asarray(v, "<f4").tobytes())
        rec = np.zeros(len(f), dtype=np.dtype([("n", "u1"), ("i", "<i4", 3)]))
        rec["n"], rec["i"] = 3, f
        fh.write(rec.tobytes())


def write_3mf(path, objects):
    res, items = [], []
    for k, (name, v, f) in enumerate(objects, start=1):
        vb = "".join('<vertex x="%.4f" y="%.4f" z="%.4f"/>' % tuple(p) for p in np.asarray(v, float))
        tb = "".join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(t) for t in np.asarray(f, np.int64))
        nm = (name.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;"))
        res.append('<object id="%d" name="%s" type="model"><mesh><vertices>%s</vertices>'
                   '<triangles>%s</triangles></mesh></object>' % (k, nm, vb, tb))
        items.append('<item objectid="%d"/>' % k)
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
             'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             '<metadata name="Application">BinMaker</metadata>'
             '<resources>%s</resources><build>%s</build></model>' % ("".join(res), "".join(items)))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)


def write_glb(path, objects):
    """glTF 2.0 binary. glTF is Y-up and in metres, so we rotate and scale."""
    bin_parts, views, accessors, meshes, nodes, off = [], [], [], [], [], 0
    for k, (name, v, f) in enumerate(objects):
        v = np.asarray(v, np.float32)
        p = np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1) * 0.001
        idx = np.asarray(f, np.uint32).reshape(-1)
        for arr, target in ((p.astype(np.float32), 34962), (idx, 34963)):
            b = arr.tobytes()
            pad = (-len(b)) % 4
            views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), "target": target})
            bin_parts.append(b + b"\0" * pad)
            off += len(b) + pad
        accessors.append({"bufferView": len(views) - 2, "componentType": 5126, "count": len(p), "type": "VEC3",
                          "min": p.min(axis=0).tolist(), "max": p.max(axis=0).tolist()})
        accessors.append({"bufferView": len(views) - 1, "componentType": 5125, "count": len(idx), "type": "SCALAR"})
        meshes.append({"name": name, "primitives": [{"attributes": {"POSITION": len(accessors) - 2},
                                                     "indices": len(accessors) - 1}]})
        nodes.append({"name": name, "mesh": k})
    blob = b"".join(bin_parts)
    gltf = {"asset": {"version": "2.0", "generator": "BinMaker"}, "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        fh.write(struct.pack("<II", len(blob), 0x004E4942) + blob)
