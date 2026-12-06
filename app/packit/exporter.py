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
    "fittest": "Fit test: the top 6 mm of each holder, to check your tools fit first",
}


PLA_DENSITY = 1.24          # g/cm³
WALL_SKIN = 1.0             # mm of solid shell (walls, top and bottom) the estimate assumes
GRAMS_PER_HOUR = 14.0       # a typical 0.4 mm nozzle at everyday speeds


def mesh_stats(v, f):
    """(volume mm³, surface area mm²) of a closed triangle mesh."""
    if v is None or f is None or len(f) == 0:
        return 0.0, 0.0
    a, b, c = v[f[:, 0]].astype(np.float64), v[f[:, 1]].astype(np.float64), v[f[:, 2]].astype(np.float64)
    vol = abs(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2.0
    return float(vol), float(area)


def estimate(v, f, infill=15.0):
    """Rough filament (g) and print time (h) for one part: a solid skin plus infill inside."""
    vol, area = mesh_stats(v, f)
    skin = min(vol, area * WALL_SKIN)
    used = skin + (vol - skin) * max(0.0, min(100.0, infill)) / 100.0
    g = used / 1000.0 * PLA_DENSITY
    return g, g / GRAMS_PER_HOUR


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", s).strip(" .-")
    return s[:120] or "part"


def too_big(bed, built, skip_kinds=()):
    """Parts that don't fit the print bed, either way round: [(part, width, depth)]. built is [(part, (verts, faces))]."""
    u = M.usable_bed(bed)
    bx, by = u["x"], u["y"]
    out = []
    for p, (v, f) in built:
        if p["kind"] in skip_kinds or not len(v):
            continue
        ext = v.max(axis=0) - v.min(axis=0)
        w, d = float(ext[0]), float(ext[1])
        if not ((w <= bx + 0.05 and d <= by + 0.05) or (w <= by + 0.05 and d <= bx + 0.05)):
            out.append((p, w, d))
    return out


def bed_warnings(bed, built, units="mm", skip_kinds=()):
    out = []
    for p, w, d in too_big(bed, built, skip_kinds):
        u = M.usable_bed(bed)
        out.append("%s is %.1f × %.1f mm and won't fit the %.0f × %.0f mm printable area of your bed." % (
            p["name"], w, d, u["x"], u["y"]))
    return out


def plan(doc, scope, surfaces=None, sel=None):
    d = M.Doc(doc.snapshot())
    parts = S.parts_for(d, surfaces, whole_plate=(scope == "whole"))
    if scope == "selected":
        parts = [p for p in parts if p["meta"].get("holder") == sel]
    if scope == "fittest":
        out = []
        for p in parts:
            if p["kind"] != "holder" or p["meta"].get("piece"):
                continue
            q = dict(p, key=p["key"] + "|fit", name="Fit test - " + p["name"],
                     build=(lambda b=p["build"]: S.fit_slice(b())), instances=p["instances"][:1])
            out.append(q)
        parts = out
    return parts


def export(doc, cache, scope, formats, folder, surfaces=None, sel=None, csv_list=True, progress=None, sheet=False):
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
    if scope != "whole":
        # every print file must fit the bed: say so plainly when one doesn't
        warnings = bed_warnings(doc.plate["bed"], built) + warnings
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
        inlays = {p["meta"]["pair"]: (p, arr) for p, arr in built if p["kind"] == "inlay"}
        for p, (v, f) in built:
            if p["kind"] == "inlay":
                continue
            q = len(p["instances"])
            objs = [(p["name"], v, f)]
            if p["key"] in inlays:
                # two-colour label: one file, two objects, so the slicer can give the text its own filament
                iv, iff = inlays[p["key"]][1]
                objs.append((p["name"] + " label", iv, iff))
            # print files sit on the bed at the origin
            shift = np.array([v[:, 0].min(), v[:, 1].min(), v[:, 2].min()], np.float32)
            objs = [(nm_, vv - shift, ff) for nm_, vv, ff in objs]
            nm = safe_name(("%dx %s" % (q, p["name"])) if q > 1 else p["name"])
            stem, k = nm, 2
            while stem.lower() in used:
                stem, k = "%s (%d)" % (nm, k), k + 1
            used.add(stem.lower())
            for fmt in formats:
                path = os.path.join(folder, "%s.%s" % (stem, fmt))
                meshio.write(path, objs, fmt)
                files.append(path)
    if csv_list:
        path = os.path.join(folder, "%s - print list.csv" % base)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Part", "Quantity", "Width (mm)", "Depth (mm)", "Height (mm)", "Where",
                        "Filament each (g)", "Print time each (h)", "Triangles"])
            tg = th = 0.0
            infill = float(doc.plate.get("infill", 15.0))
            for p, (v, f) in built:
                ext = v.max(axis=0) - v.min(axis=0)
                g, hr = estimate(v, f, infill)
                q = len(p["instances"])
                tg, th = tg + g * q, th + hr * q
                w.writerow([p["name"], q, "%.1f" % ext[0], "%.1f" % ext[1], "%.1f" % ext[2],
                            doc.surface_name(p["meta"].get("surface", "floor")), "%.0f" % g, "%.1f" % hr, len(f)])
            cost = tg / 1000.0 * float(doc.plate.get("price", 20.0))
            w.writerow([])
            w.writerow(["Total (estimate, %d%% infill)" % infill, sum(len(p["instances"]) for p, _ in built), "", "", "",
                        "", "%.0f" % tg, "%.1f" % th, "about %.2f for filament" % cost])
        files.append(path)
    if sheet:
        # the layout and inventory PDF needs Qt's painter; it's left out if Qt isn't there
        try:
            from .ui.sheet import write_sheet
            path = os.path.join(folder, "%s - layout and inventory.pdf" % base)
            write_sheet(M.Doc(doc.snapshot()), path, surfaces, [b for b in built if b[0]["kind"] != "inlay"])
            files.append(path)
        except Exception as e:
            warnings.append("Layout sheet: %s" % e)
    return files, warnings


BINS_SCOPE = {"unique": "unique", "whole": "plate", "plate": "plate", "fittest": "unique", "selected": "unique"}
ALL_BINS = {"lids": True, "dividers": True, "fillers": True, "baseplates": True, "trays": True}


def is_bins(doc):
    """True for a drawer of bins (a container from the bin designer), not a tool box insert."""
    return "drawer" in doc.d and "levels" in doc.d


def export_project(docs, cache, scope, formats, folder, current=0, surfaces=None, csv_list=True, progress=None,
                   sheet=False, bins_cache=None, include=None):
    """Every container into a folder of its own, plus one print list for the project.
    surfaces (tool box inserts) or include (drawers of bins) apply to docs[current]; the others export
    everything. scope is either app's name for it ("whole" and "plate" are the same)."""
    from .bins import exporter as BX
    from .bins import geometry as BG
    bins_cache = bins_cache or BG.PartCache()
    files, warnings = [], []
    rows = []
    used = set()
    for i, doc in enumerate(docs):
        name = safe_name(doc.d.get("name") or "Container %d" % (i + 1))
        stem, k = name, 2
        while stem.lower() in used:
            stem, k = "%s (%d)" % (name, k), k + 1
        used.add(stem.lower())
        sub = os.path.join(folder, stem)
        label = doc.d.get("name") or stem

        def prog(j, n, text, i=i, label=label):
            return progress(i * 100 + int(100 * j / max(1, n)), len(docs) * 100,
                            "%s: %s" % (label, text)) if progress else True
        bins = is_bins(doc)
        try:
            if bins:
                bscope = BINS_SCOPE.get(scope, "unique")
                inc = include if (i == current and include) else ALL_BINS
                f, w = BX.export(doc, bins_cache, bscope, formats, inc, sub, csv_list=csv_list, progress=prog)
            else:
                pscope = "whole" if scope in ("whole", "plate") else ("unique" if scope == "selected" else scope)
                f, w = export(doc, cache, pscope, formats, sub, surfaces=(surfaces if i == current else None),
                              csv_list=csv_list, progress=prog, sheet=sheet)
        except ValueError as e:
            warnings.append("%s: %s" % (label, e))
            continue
        if not f and w == ["Cancelled."]:
            return [], w
        files += f
        warnings += ["%s: %s" % (label, x) for x in w]
        if csv_list:
            if bins:
                parts = BX.plan(doc, BINS_SCOPE.get(scope, "unique"), include if (i == current and include) else ALL_BINS)
                infill, price, cc = 15.0, 20.0, bins_cache
                where = lambda p, doc=doc: doc.d["levels"][p["level"]]["name"]
            else:
                pscope = "whole" if scope in ("whole", "plate") else ("unique" if scope == "selected" else scope)
                parts = plan(doc, pscope, surfaces if i == current else doc.surfaces())
                infill, price, cc = float(doc.plate.get("infill", 15.0)), float(doc.plate.get("price", 20.0)), cache
                where = lambda p, doc=doc: doc.surface_name(p["meta"].get("surface", "floor"))
            for p in parts:
                arr = cc.get(p) if cc.has(p["key"]) else None
                if arr is None:
                    continue
                g, hr = estimate(arr[0], arr[1], infill)
                rows.append((label, p["name"], len(p["instances"]), where(p), g, hr, price))
    if csv_list and rows:
        path = os.path.join(folder, "Project - print list.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Container", "Part", "Quantity", "Where", "Filament each (g)", "Print time each (h)"])
            tg = th = cost = 0.0
            for c, n, q, where_, g, hr, price in rows:
                w.writerow([c, n, q, where_, "%.0f" % g, "%.1f" % hr])
                tg, th, cost = tg + g * q, th + hr * q, cost + g * q / 1000.0 * price
            w.writerow([])
            w.writerow(["Total (estimate)", "", sum(r[2] for r in rows), "", "%.0f" % tg, "%.1f" % th,
                        "about %.2f for filament" % cost])
        files.append(path)
    return files, warnings


def totals(doc, cache, parts):
    """Filament (g), time (h) and filament cost for the parts already built in cache (None for parts
    still building)."""
    infill = float(doc.plate.get("infill", 15.0))
    g = h = 0.0
    missing = 0
    for p in parts:
        arr = cache.get(p) if cache.has(p["key"]) else None
        if arr is None:
            missing += 1
            continue
        gg, hh = estimate(arr[0], arr[1], infill)
        g += gg * len(p["instances"])
        h += hh * len(p["instances"])
    return g, h, g / 1000.0 * float(doc.plate.get("price", 20.0)), missing
