"""Writing parts to disk. No Qt: the dialog collects the choices, this does the work."""

import csv
import os
import re

import numpy as np

from . import meshio
from . import model as M
from . import solids as S

SCOPES = {
    "unique": "Each unique part once, ready to print",
    "whole": "The whole insert as one file, everything in place",
    "selected": "Only the selected holder",
}


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", s).strip(" .-")
    return s[:120] or "part"


def plan(doc, scope, surfaces=None, sel=None):
    d = M.Doc(doc.snapshot())
    parts = S.parts_for(d, surfaces, whole_plate=(scope == "whole"))
    if scope == "selected":
        parts = [p for p in parts if p["meta"].get("holder") == sel]
    return parts


def export(doc, cache, scope, formats, folder, surfaces=None, sel=None, csv_list=True, progress=None):
    """Returns (files written, warnings). progress(i, n, text) -> False to cancel."""
    surfaces = surfaces or doc.surfaces()
    parts = plan(doc, scope, surfaces, sel)
    if not parts:
        raise ValueError("There's nothing to export with these choices.")
    os.makedirs(folder, exist_ok=True)
    built, warnings = [], []
    for i, p in enumerate(parts):
        if progress and progress(i, len(parts) + 1, "Building %s" % p["name"]) is False:
            return [], ["Cancelled."]
        arr = cache.get(p)
        if arr is None or len(arr[1]) == 0:
            if p["meta"].get("error"):
                warnings.append("%s: %s" % (p["name"], p["meta"]["error"]))
            continue
        built.append((p, arr))
    if progress and progress(len(parts), len(parts) + 1, "Writing files") is False:
        return [], ["Cancelled."]
    files = []
    base = safe_name(doc.d.get("name") or "insert")
    if scope == "whole":
        for surf in surfaces:
            objs = []
            for p, (v, f) in built:
                if p["meta"].get("surface") != surf:
                    continue
                for k, (x, y, z) in enumerate(p["instances"]):
                    nm = p["name"] if len(p["instances"]) == 1 else "%s (%d)" % (p["name"], k + 1)
                    objs.append((nm, v + np.array([x, y, z or 0.0], np.float32), f))
            if not objs:
                continue
            for fmt in formats:
                suffix = " - lid" if surf == "lid" else ("" if surf == "floor" else " - " + safe_name(doc.surface_name(surf)))
                path = os.path.join(folder, "%s%s.%s" % (base, suffix, fmt))
                meshio.write(path, objs, fmt)
                files.append(path)
    else:
        used = set()
        for p, (v, f) in built:
            q = len(p["instances"])
            # print files sit on the bed at the origin
            v = v - np.array([v[:, 0].min(), v[:, 1].min(), v[:, 2].min()], np.float32)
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
            w.writerow(["Part", "Quantity", "Width (mm)", "Depth (mm)", "Height (mm)", "Where", "Triangles"])
            for p, (v, f) in built:
                ext = v.max(axis=0) - v.min(axis=0)
                w.writerow([p["name"], len(p["instances"]), "%.1f" % ext[0], "%.1f" % ext[1], "%.1f" % ext[2],
                            doc.surface_name(p["meta"].get("surface", "floor")), len(f)])
        files.append(path)
    return files, warnings
