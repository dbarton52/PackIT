"""Writing parts to disk. No Qt: the dialog collects the choices, this does the work."""

import csv
import os
import re

import numpy as np

from . import geometry as G
from . import meshio
from . import model as M

SCOPES = {
    "unique": "Each unique part, one file each, ready to print",
    "plate": "The whole drawer as one assembly, everything in place",
    "selected": "Only the selected bin and its lid, dividers and baseplate",
}


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", s).strip(" .-")
    return s[:120] or "part"


def plan(doc, scope, include, sel=None):
    parts = G.parts_for(M.Doc(doc.snapshot()), include)
    if scope == "selected":
        parts = [p for p in parts if p["level"] == doc.cur and p["meta"].get("bin") == sel]
    return parts


def export(doc, cache, scope, formats, include, folder, sel=None, csv_list=True, progress=None):
    """Returns (files written, warnings). progress(i, n, text) -> False to cancel."""
    parts = plan(doc, scope, include, sel)
    if not parts:
        raise ValueError("There's nothing to export with these choices.")
    os.makedirs(folder, exist_ok=True)
    built, warnings = [], []
    for i, p in enumerate(parts):
        if progress and progress(i, len(parts) + 1, "Building %s" % p["name"]) is False:
            return [], ["Cancelled."]
        arr = cache.get(p)
        if arr is None or len(arr[1]) == 0:
            warnings.append("%s: %s" % (p["name"], p["meta"].get("error") or "no solid was made"))
            continue
        built.append((p, arr))
        for n in p["meta"].get("notes") or []:
            warnings.append("%s: %s" % (p["name"], n))
    if scope != "plate":
        from ..exporter import bed_warnings
        warnings = bed_warnings(doc.d["bed"], built) + warnings
    if progress and progress(len(parts), len(parts) + 1, "Writing files") is False:
        return [], ["Cancelled."]
    files = []
    base = safe_name(doc.d.get("name") or "drawer")
    if scope == "plate":
        objs = []
        for p, (v, f) in built:
            for k, (x, y, z) in enumerate(p["instances"]):
                nm = p["name"] if len(p["instances"]) == 1 else "%s (%d)" % (p["name"], k + 1)
                objs.append((nm, v + np.array([x, y, z], np.float32), f))
        for fmt in formats:
            path = os.path.join(folder, "%s.%s" % (base, fmt))
            meshio.write(path, objs, fmt)
            files.append(path)
    else:
        used = set()
        for p, (v, f) in built:
            q = len(p["instances"])
            nm = safe_name(("%dx %s" % (q, p["name"])) if q > 1 else p["name"])
            stem, k = nm, 2
            while stem.lower() in used:
                stem, k = "%s (%d)" % (nm, k), k + 1
            used.add(stem.lower())
            for fmt in formats:
                path = os.path.join(folder, "%s.%s" % (stem, fmt))
                meshio.write(path, [(p["name"], v, f)], fmt)
                files.append(path)
    if csv_list:
        path = os.path.join(folder, "%s - print list.csv" % base)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Part", "Quantity", "Width (mm)", "Depth (mm)", "Height (mm)", "Level", "Triangles"])
            for p, (v, f) in built:
                ext = v.max(axis=0) - v.min(axis=0)
                w.writerow([p["name"], len(p["instances"]), "%.1f" % ext[0], "%.1f" % ext[1], "%.1f" % ext[2],
                            doc.d["levels"][p["level"]]["name"], len(f)])
        files.append(path)
    return files, warnings
