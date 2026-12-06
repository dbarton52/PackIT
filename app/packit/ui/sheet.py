"""The layout and inventory sheet: a PDF with one page per layer (a map of where every holder,
tile and piece goes, with a numbered table of what's in it) and a last page listing the parts."""

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QPolygonF

from .. import model as M
from .plate import paint_holder

INK = QColor("#1d2327")
SOFT = QColor("#6b767d")
LINE = QColor("#c4ccd1")
SEAM = QColor("#d1862e")


_FS = [1.0]      # the painter draws in mm, which would scale fonts up too: this undoes that
_DEV = [None]


def _font(pt, bold=False):
    f = QFont("Arial")
    f.setPointSizeF(max(0.05, pt * _FS[0]))
    f.setBold(bold)
    return f


def holder_rows(doc, surface):
    """[(number, holder, name, label, sizes, pockets, size text)] for the printable holders on a layer,
    numbered front-left to back-right the way you'd read the map."""
    rows = []
    hs = [h for h in doc.holders(surface)]
    hs.sort(key=lambda h: (round(h["y"] / 20), h["x"]))
    n = 0
    with doc.on(surface):
        for h in hs:
            dm = doc.dims(h)
            g = dm["g"]
            if h["geo"] in M.NOPRINT:
                name = h["name"] or M.GEO_NAMES[h["geo"]]
                rows.append(("-", h, name, "", "", "", "%s x %s" % (M.to_units(doc.d, dm["w"]),
                                                                    M.to_units(doc.d, dm["d"]))))
                continue
            n += 1
            sizes = M.sizes_text(doc.d, h["p"]) if h["p"].get("sizes") else ""
            cuts = len(g.get("cuts") or [])
            sp = doc.split_plan(h)
            pieces = ""
            if sp and (sp["xs"] or sp["ys"]):
                pieces = " (pieces %s1-%s%d)" % (doc.piece_letter(h), doc.piece_letter(h), sp["n"])
            size = "%s x %s x %s" % (M.to_units(doc.d, dm["w"]), M.to_units(doc.d, dm["d"]), M.to_units(doc.d, h["h"]))
            rows.append((str(n), h, (h["name"] or M.GEO_NAMES[h["geo"]]) + pieces, h.get("label") or "", sizes,
                         str(cuts) if cuts else "", size))
    return rows


def write_sheet(doc, path, surfaces, parts_built=None):
    """Write the PDF. parts_built is [(part, (v, f))] from the export, for the parts page."""
    pdf = QPdfWriter(path)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.Letter), QPageLayout.Portrait, QMarginsF(12, 12, 12, 12),
                                  QPageLayout.Millimeter))
    pdf.setResolution(300)
    pdf.setTitle("%s - layout and inventory" % (doc.d.get("name") or "Insert"))
    pdf.setCreator("PackIT")
    p = QPainter(pdf)
    _FS[0] = 1.0 / _mm(pdf)
    _DEV[0] = pdf
    first = True
    for s in surfaces:
        if s == "lid" and not doc.box["lid"]:
            continue
        if not first:
            pdf.newPage()
        first = False
        _page(p, pdf, doc, s)
    if parts_built:
        pdf.newPage()
        _parts_page(p, pdf, doc, parts_built)
    p.end()
    return path


def _mm(pdf):
    return pdf.resolution() / 25.4


def _page(p, pdf, doc, surface):
    k = _mm(pdf)
    W = pdf.width() / k          # printable width in mm
    H = pdf.height() / k
    p.save()
    p.scale(k, k)               # draw in mm from here on
    name = doc.d.get("name") or "Insert"
    p.setPen(INK)
    p.setFont(_font(15, True))
    p.drawText(QRectF(0, 0, W, 9), Qt.AlignLeft | Qt.AlignVCenter, name)
    p.setFont(_font(10))
    p.setPen(SOFT)
    with doc.on(surface):
        pw, pd = doc.plate_size()
        sub = doc.surface_name(surface)
        if doc.is_tray(surface):
            sub += ", %s above the floor" % M.to_units(doc.d, doc.surface_z(surface))
        sub += "   |   %s x %s" % (M.to_units(doc.d, pw), M.to_units(doc.d, pd))
    p.drawText(QRectF(0, 9, W, 7), Qt.AlignLeft | Qt.AlignVCenter, sub)
    p.setPen(QPen(LINE, 0.3))
    p.drawLine(QPointF(0, 17.5), QPointF(W, 17.5))
    rows = holder_rows(doc, surface)
    # the map takes what's left above a table of up to ~30 rows
    table_h = min(H * 0.45, 12 + 5.2 * max(1, len(rows)))
    box = QRectF(0, 21, W, H - 21 - table_h - 6)
    _map(p, doc, surface, box, rows)
    _table(p, rows, QRectF(0, box.bottom() + 6, W, table_h))
    p.restore()


def _map(p, doc, surface, box, rows):
    with doc.on(surface):
        pw, pd = doc.plate_size()
        if pw <= 0 or pd <= 0:
            return
        s = min(box.width() / pw, box.height() / pd)
        ox = box.left() + (box.width() - pw * s) / 2
        oy = box.top() + (box.height() - pd * s) / 2
        p.save()
        p.translate(ox, oy)
        p.scale(s, s)
        lw = 0.35 / s
        poly = QPolygonF([QPointF(x, y) for x, y in doc.plate_poly()])
        p.setPen(QPen(INK, lw * 1.5))
        p.setBrush(QColor("#f3f5f6"))
        p.drawPolygon(poly)
        # tile seams and IDs
        tiled = doc.plate["mount"] != "loose" or doc.is_tray()
        if tiled and doc.tile_count() > 1:
            xs, ys = doc.tile_seams()
            p.setPen(QPen(SEAM, lw * 1.5, Qt.DashLine))
            for x in xs[1:-1]:
                p.drawLine(QPointF(x, 0), QPointF(x, pd))
            for y in ys[1:-1]:
                p.drawLine(QPointF(0, y), QPointF(pw, y))
            if doc.plate.get("partIds", True):
                p.setPen(SEAM)
                p.setFont(_font(3.2 * 72 / 25.4 / s, True))
                k = 0
                for j in range(len(ys) - 1):
                    for i in range(len(xs) - 1):
                        r = QRectF(xs[i] + 2 / s, ys[j] + 1.5 / s, (xs[i + 1] - xs[i]) - 4 / s, 6 / s)
                        p.drawText(r, Qt.AlignRight | Qt.AlignTop, doc.tile_id(surface, k))
                        k += 1
        # holders, each drawn as on screen, with its number on top
        nums = {r[1]["id"]: r[0] for r in rows}
        for h in doc.holders():
            x, y, w, d = doc.rect(h)
            p.save()
            p.translate(x, y)
            paint_holder(p, h, doc.dims(h), 0.55)
            sp = doc.split_plan(h)
            if sp and (sp["xs"] or sp["ys"]):
                p.setPen(QPen(SEAM, lw * 1.5, Qt.DashLine))
                for sx in sp["xs"]:
                    p.drawLine(QPointF(sx, 0), QPointF(sx, d))
                for sy in sp["ys"]:
                    p.drawLine(QPointF(0, sy), QPointF(w, sy))
            p.restore()
            t = nums.get(h["id"], "")
            if t and t != "-":
                rad = max(2.6, min(4.0, min(w, d) * s / 3)) / s
                c = QPointF(x + w / 2, y + d / 2)
                p.setPen(QPen(QColor("white"), lw))
                p.setBrush(INK)
                p.drawEllipse(c, rad, rad)
                p.setFont(_font(rad * 1.1 * 72 / 25.4, True))
                p.setPen(QColor("white"))
                p.drawText(QRectF(c.x() - rad, c.y() - rad, 2 * rad, 2 * rad), Qt.AlignCenter, t)
        # legs of the tray above, so you know where they stand
        up = doc.above(surface) if hasattr(doc, "above") else None
        if up and doc.is_tray(up) and doc.tray(up).get("legs", True):
            p.setPen(QPen(SEAM, lw))
            p.setBrush(QColor(209, 134, 46, 70))
            for sp in doc.leg_spots(up):
                rx, ry, rw, rd = sp["r"]
                p.drawRect(QRectF(rx, ry, rw, rd))
        p.restore()
        # a scale bar and which way is the front
        p.setPen(QPen(INK, 0.3))
        p.setFont(_font(7))
        bar = 50 if pw > 120 else 20
        bx, by = box.left(), oy + pd * s + 4
        p.drawLine(QPointF(bx, by), QPointF(bx + bar * s, by))
        for xx in (bx, bx + bar * s):
            p.drawLine(QPointF(xx, by - 1), QPointF(xx, by + 1))
        p.drawText(QPointF(bx + bar * s + 2, by + 1.2), "%d mm" % bar)
        p.setPen(SOFT)
        p.drawText(QRectF(ox, by - 2.5, pw * s, 5), Qt.AlignHCenter | Qt.AlignVCenter, "Front of the box")


def _table(p, rows, r):
    cols = [("#", 0.05), ("Holder", 0.31), ("Label", 0.15), ("Sizes", 0.25), ("Pockets", 0.07), ("W x D x H", 0.17)]
    p.setFont(_font(8.5, True))
    p.setPen(INK)
    x = r.left()
    rh = 5.2
    for name, f in cols:
        p.drawText(QRectF(x, r.top(), r.width() * f, rh), Qt.AlignLeft | Qt.AlignVCenter, name)
        x += r.width() * f
    p.setPen(QPen(LINE, 0.3))
    p.drawLine(QPointF(r.left(), r.top() + rh), QPointF(r.right(), r.top() + rh))
    fnt = _font(8)
    p.setFont(fnt)
    fm = QFontMetricsF(fnt, _DEV[0])
    y = r.top() + rh + 0.6
    if not rows:
        p.setPen(SOFT)
        p.drawText(QRectF(r.left(), y, r.width(), rh), Qt.AlignLeft | Qt.AlignVCenter, "Nothing on this layer yet.")
        return
    shown = 0
    for row in rows:
        if y + rh > r.bottom():
            p.setPen(SOFT)
            p.drawText(QRectF(r.left(), y, r.width(), rh), Qt.AlignLeft,
                       "…and %d more" % (len(rows) - shown))
            break
        x = r.left()
        vals = (row[0], row[2], row[3], row[4], row[5], row[6])
        for (name, f), v in zip(cols, vals):
            cw = r.width() * f - 1.5
            p.setPen(INK if name != "Sizes" else SOFT)
            txt = fm.elidedText(v, Qt.ElideRight, cw)
            p.drawText(QRectF(x, y, cw, rh), Qt.AlignLeft | Qt.AlignVCenter, txt)
            x += r.width() * f
        y += rh
        shown += 1


def _parts_page(p, pdf, doc, built):
    from .. import exporter as X
    k = _mm(pdf)
    W = pdf.width() / k
    H = pdf.height() / k
    p.save()
    p.scale(k, k)
    p.setPen(INK)
    p.setFont(_font(15, True))
    p.drawText(QRectF(0, 0, W, 9), Qt.AlignLeft | Qt.AlignVCenter, "Parts to print")
    infill = float(doc.plate.get("infill", 15.0))
    tg = th = 0.0
    rows = []
    for part, (v, f) in built:
        q = len(part["instances"])
        g, hr = X.estimate(v, f, infill)
        tg, th = tg + g * q, th + hr * q
        rows.append((part["name"], str(q), doc.surface_name(part["meta"].get("surface", "floor")),
                     "%.0f g" % (g * q), "%.1f h" % (hr * q)))
    p.setFont(_font(10))
    p.setPen(SOFT)
    cost = tg / 1000.0 * float(doc.plate.get("price", 20.0))
    p.drawText(QRectF(0, 9, W, 7), Qt.AlignLeft | Qt.AlignVCenter,
               "About %.0f g of filament, %.1f hours, %.2f for filament (estimate at %d%% infill)" % (tg, th, cost, infill))
    cols = [("Part", 0.52), ("Qty", 0.07), ("Layer", 0.21), ("Filament", 0.1), ("Time", 0.1)]
    y = 20
    rh = 5.0
    p.setFont(_font(8.5, True))
    p.setPen(INK)
    x = 0
    for name, f in cols:
        p.drawText(QRectF(x, y, W * f, rh), Qt.AlignLeft | Qt.AlignVCenter, name)
        x += W * f
    p.setPen(QPen(LINE, 0.3))
    p.drawLine(QPointF(0, y + rh), QPointF(W, y + rh))
    y += rh + 0.6
    fnt = _font(8)
    fm = QFontMetricsF(fnt, _DEV[0])
    p.setFont(fnt)
    p.setPen(INK)
    for row in rows:
        if y + rh > H:
            pdf.newPage()
            y = 0
        x = 0
        for (name, f), v in zip(cols, row):
            cw = W * f - 1.5
            p.drawText(QRectF(x, y, cw, rh), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(v, Qt.ElideRight, cw))
            x += W * f
        y += rh
    p.restore()
