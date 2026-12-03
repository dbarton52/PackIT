"""2D polygon helpers. Points are (x, y) tuples in millimetres; plan coordinates
run x to the right and y from the back wall towards the front (down the screen)."""

import math


def area(P):
    a = 0.0
    n = len(P)
    for i in range(n):
        x1, y1 = P[i]
        x2, y2 = P[(i + 1) % n]
        a += x1 * y2 - x2 * y1
    return a / 2


def bbox(P):
    xs = [p[0] for p in P]
    ys = [p[1] for p in P]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def contains(P, x, y):
    c = False
    j = len(P) - 1
    for i in range(len(P)):
        xi, yi = P[i]
        xj, yj = P[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def offset(P, d):
    """Grow (d > 0) or shrink (d < 0) a simple polygon with mitred corners. Sharp
    spikes are clipped to three times the offset."""
    n = len(P)
    if n < 3 or d == 0:
        return [tuple(p) for p in P]
    sg = 1.0 if area(P) >= 0 else -1.0
    lines = []
    for i in range(n):
        ax, ay = P[i]
        bx, by = P[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = sg * dy / ln * d, -sg * dx / ln * d
        lines.append(((ax + nx, ay + ny), (bx + nx, by + ny)))
    out = []
    lim = abs(d) * 3
    for i in range(n):
        (x1, y1), (x2, y2) = lines[i - 1]
        (x3, y3), (x4, y4) = lines[i]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-9:
            out.append((x3, y3))
            continue
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        px, py = x1 + t * (x2 - x1), y1 + t * (y2 - y1)
        ox, oy = P[i]
        dd = math.hypot(px - ox, py - oy)
        if dd > lim:
            px, py = ox + (px - ox) / dd * lim, oy + (py - oy) / dd * lim
        out.append((px, py))
    return out


def rounded_rect(x, y, w, h, r, seg=6):
    r = max(0.0, min(r, w / 2, h / 2))
    if r < 0.01:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    pts = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90 * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def simplify(P, eps):
    """Ramer-Douglas-Peucker on an open or closed point list."""
    if len(P) < 3 or eps <= 0:
        return list(P)
    keep = [False] * len(P)
    keep[0] = keep[-1] = True
    stack = [(0, len(P) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = P[a]
        bx, by = P[b]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy) or 1.0
        md, mi = 0.0, -1
        for i in range(a + 1, b):
            x, y = P[i]
            dist = abs(dy * x - dx * y + bx * ay - by * ax) / ln
            if dist > md:
                md, mi = dist, i
        if md > eps and mi > 0:
            keep[mi] = True
            stack += [(a, mi), (mi, b)]
    return [p for p, k in zip(P, keep) if k]


def rect_inside(P, x, y, w, h, eps=0.05):
    """True when the axis-aligned rectangle lies inside polygon P."""
    for cx, cy in ((x + eps, y + eps), (x + w - eps, y + eps), (x + w - eps, y + h - eps), (x + eps, y + h - eps)):
        if not contains(P, cx, cy):
            return False
    for px, py in P:
        if x + eps < px < x + w - eps and y + eps < py < y + h - eps:
            return False
    # an edge can cross the rectangle without a corner inside it (a thin spike)
    n = len(P)
    for i in range(n):
        (ax, ay), (bx, by) = P[i], P[(i + 1) % n]
        mx, my = (ax + bx) / 2, (ay + by) / 2
        if x + eps < mx < x + w - eps and y + eps < my < y + h - eps:
            return False
    return True
