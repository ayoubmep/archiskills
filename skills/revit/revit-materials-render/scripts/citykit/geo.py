# CityKit - geometry (pure Python). Units: meters, local ENU frame (x east, y north).
import math


class LocalProj(object):
    """Local tangent-plane projection around (lat0, lon0). Error < 0.1% within ~5 km."""

    def __init__(self, lat0, lon0):
        self.lat0 = float(lat0)
        self.lon0 = float(lon0)
        p = math.radians(self.lat0)
        self.my = 111132.954 - 559.822 * math.cos(2 * p) + 1.175 * math.cos(4 * p)
        self.mx = 111412.84 * math.cos(p) - 93.5 * math.cos(3 * p) + 0.118 * math.cos(5 * p)

    def xy(self, lat, lon):
        return ((lon - self.lon0) * self.mx, (lat - self.lat0) * self.my)

    def ll(self, x, y):
        return (self.lat0 + y / self.my, self.lon0 + x / self.mx)

    def bbox_ll(self, half_w, half_h=None):
        if half_h is None:
            half_h = half_w
        s, w = self.ll(-half_w, -half_h)
        n, e = self.ll(half_w, half_h)
        return (s, w, n, e)


# ---------------------------------------------------------------- basic vector ops
def dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def norm(v):
    l = math.hypot(v[0], v[1])
    if l < 1e-12:
        return (0.0, 0.0)
    return (v[0] / l, v[1] / l)


def perp_left(v):
    return (-v[1], v[0])


# ---------------------------------------------------------------- polygons
def area(poly):
    a = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        a += x1 * y2 - x2 * y1
    return a * 0.5


def centroid(poly):
    a = area(poly)
    if abs(a) < 1e-9:
        n = float(len(poly))
        return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % n][0], poly[(i + 1) % n][1]
        f = x1 * y2 - x2 * y1
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    return (cx / (6 * a), cy / (6 * a))


def ccw(poly):
    return poly if area(poly) > 0 else list(reversed(poly))


def cw(poly):
    return poly if area(poly) < 0 else list(reversed(poly))


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i][0], poly[i][1]
        xj, yj = poly[j][0], poly[j][1]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def seg_dist(p, a, b):
    ax, ay = a[0], a[1]
    dx, dy = b[0] - ax, b[1] - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(p[0] - ax, p[1] - ay), 0.0
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / l2
    t = 0.0 if t < 0 else (1.0 if t > 1 else t)
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(p[0] - qx, p[1] - qy), t


def polyline_dist(p, pts):
    best = 1e18
    for i in range(len(pts) - 1):
        d, _ = seg_dist(p, pts[i], pts[i + 1])
        if d < best:
            best = d
    return best


def clean_ring(poly, min_len=0.25, angle_tol_deg=4.0):
    """Remove duplicate/closing points, micro edges and nearly collinear vertices."""
    pts = [(float(p[0]), float(p[1])) for p in poly]
    if len(pts) > 1 and dist(pts[0], pts[-1]) < 1e-6:
        pts = pts[:-1]
    changed = True
    guard = 0
    while changed and len(pts) > 3 and guard < 8:
        guard += 1
        changed = False
        out = []
        n = len(pts)
        for i in range(n):
            p = pts[i]
            q = pts[(i + 1) % n]
            if dist(p, q) < min_len:
                changed = True
                continue
            out.append(p)
        pts = out
        if len(pts) < 3:
            return pts
        out = []
        n = len(pts)
        ct = math.cos(math.radians(angle_tol_deg))
        for i in range(n):
            a = pts[i - 1]
            b = pts[i]
            c = pts[(i + 1) % n]
            u = norm(sub(b, a))
            v = norm(sub(c, b))
            dp = u[0] * v[0] + u[1] * v[1]
            if dp > ct or dp < -0.94:
                changed = True
                continue
            out.append(b)
        pts = out
    return pts


def simplify_line(pts, tol):
    """Douglas-Peucker on an open polyline."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            d, _ = seg_dist(pts[k], pts[i], pts[j])
            if d > best:
                best, idx = d, k
        if best > tol and idx > 0:
            keep[idx] = True
            stack.append((i, idx))
            stack.append((idx, j))
    return [p for p, k in zip(pts, keep) if k]


def simplify_ring(poly, tol):
    if len(poly) < 5:
        return list(poly)
    # split at the two farthest points
    i0 = 0
    far = max(range(len(poly)), key=lambda k: dist(poly[0], poly[k]))
    a = poly[i0:far + 1]
    b = poly[far:] + [poly[0]]
    sa = simplify_line(a, tol)
    sb = simplify_line(b, tol)
    out = sa[:-1] + sb[:-1]
    return out if len(out) >= 3 else list(poly)


def line_intersect(p1, d1, p2, d2):
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return (p1[0] + d1[0] * t, p1[1] + d1[1] * t)


def offset_ring(poly, d, miter_limit=3.0):
    """Offset a CCW ring by d (positive = inward). Returns ring or None if it collapses."""
    n = len(poly)
    if n < 3:
        return None
    out = []
    for i in range(n):
        a = poly[i - 1]
        b = poly[i]
        c = poly[(i + 1) % n]
        u = norm(sub(b, a))
        v = norm(sub(c, b))
        nu = perp_left(u)
        nv = perp_left(v)
        pa = (a[0] + nu[0] * d, a[1] + nu[1] * d)
        pb = (b[0] + nv[0] * d, b[1] + nv[1] * d)
        q = line_intersect(pa, u, pb, v)
        if q is None:
            q = (b[0] + nu[0] * d, b[1] + nu[1] * d)
        if dist(q, b) > abs(d) * miter_limit:
            bis = norm((nu[0] + nv[0], nu[1] + nv[1]))
            q = (b[0] + bis[0] * abs(d) * miter_limit * (1 if d > 0 else -1),
                 b[1] + bis[1] * abs(d) * miter_limit * (1 if d > 0 else -1))
        out.append(q)
    a0 = area(poly)
    a1 = area(out)
    if a1 <= 0 or (d > 0 and a1 >= a0):
        return None
    for i in range(n):
        u = sub(poly[(i + 1) % n], poly[i])
        v = sub(out[(i + 1) % n], out[i])
        if u[0] * v[0] + u[1] * v[1] <= 0:
            return None
    if n <= 40 and not is_simple(out):
        return None
    return out


def min_width(poly):
    """Rough width estimate: 2*area/perimeter (= width for long strips, w/2 for squares)."""
    per = sum(dist(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))
    if per <= 0:
        return 0.0
    return 2.0 * abs(area(poly)) / per


def densify(pts, step):
    out = [pts[0]]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        L = dist(a, b)
        n = max(1, int(math.ceil(L / step)))
        for k in range(1, n + 1):
            t = float(k) / n
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def polyline_length(pts):
    return sum(dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def ear_clip(poly):
    """Triangulate a simple polygon (no holes). Returns list of index triples into poly."""
    n = len(poly)
    if n < 3:
        return []
    idx = list(range(n))
    if area(poly) < 0:
        idx.reverse()
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        m = len(idx)
        found = False
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-12:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if _pt_in_tri(poly[j], a, b, c):
                    ok = False
                    break
            if ok:
                tris.append((i0, i1, i2))
                del idx[k]
                found = True
                break
        if not found:
            # degenerate: fan the rest
            for k in range(1, len(idx) - 1):
                tris.append((idx[0], idx[k], idx[k + 1]))
            return tris
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def _pt_in_tri(p, a, b, c):
    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1 = s(p, a, b)
    d2 = s(p, b, c)
    d3 = s(p, c, a)
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def subdivide_tri(a, b, c, max_edge, out):
    """Recursively split a 2D/3D triangle until all edges <= max_edge."""
    la = dist(a, b)
    lb = dist(b, c)
    lc = dist(c, a)
    m = max(la, lb, lc)
    if m <= max_edge:
        out.append((a, b, c))
        return
    if m == la:
        p = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        subdivide_tri(a, p, c, max_edge, out)
        subdivide_tri(p, b, c, max_edge, out)
    elif m == lb:
        p = ((b[0] + c[0]) * 0.5, (b[1] + c[1]) * 0.5)
        subdivide_tri(a, b, p, max_edge, out)
        subdivide_tri(a, p, c, max_edge, out)
    else:
        p = ((c[0] + a[0]) * 0.5, (c[1] + a[1]) * 0.5)
        subdivide_tri(a, b, p, max_edge, out)
        subdivide_tri(p, b, c, max_edge, out)


def _seg_x(a, b, c, d):
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4)


def is_simple(ring):
    """True if no two non-adjacent edges cross (O(n^2), fine for building outlines)."""
    n = len(ring)
    if n < 4:
        return n == 3
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _seg_x(a, b, ring[j], ring[(j + 1) % n]):
                return False
    return True


def convex_hull(pts):
    p = sorted(set((round(q[0], 4), round(q[1], 4)) for q in pts))
    if len(p) < 3:
        return list(p)

    def cr(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo = []
    for q in p:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    up = []
    for q in reversed(p):
        while len(up) >= 2 and cr(up[-2], up[-1], q) <= 0:
            up.pop()
        up.append(q)
    return lo[:-1] + up[:-1]


def min_rect_ring(ring):
    best = None
    n = len(ring)
    for i in range(n):
        d = norm(sub(ring[(i + 1) % n], ring[i]))
        if d == (0.0, 0.0):
            continue
        nr = (-d[1], d[0])
        us = [q[0] * d[0] + q[1] * d[1] for q in ring]
        vs = [q[0] * nr[0] + q[1] * nr[1] for q in ring]
        a = (max(us) - min(us)) * (max(vs) - min(vs))
        if best is None or a < best[0]:
            best = (a, d, nr, min(us), max(us), min(vs), max(vs))
    if best is None:
        return list(ring)
    _, d, nr, u0, u1, v0, v1 = best
    return [(d[0] * u + nr[0] * v, d[1] * u + nr[1] * v) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]


def repair_ring(ring):
    """Clean OSM outline: drop micro edges/spikes; fix self-intersections (simplify -> hull -> rectangle)."""
    r = clean_ring(ring, 0.25, 3.0)
    if len(r) >= 3 and is_simple(r) and abs(area(r)) > 1.0:
        return ccw(r), 'ok'
    r2 = clean_ring(simplify_ring(r if len(r) >= 3 else ring, 0.35), 0.3, 5.0)
    if len(r2) >= 3 and is_simple(r2) and abs(area(r2)) > 1.0:
        return ccw(r2), 'simplified'
    h = convex_hull(ring)
    a0 = abs(area(r if len(r) >= 3 else ring))
    if len(h) >= 3 and abs(area(h)) <= 1.6 * max(1.0, a0):
        return ccw(h), 'hull'
    return ccw(min_rect_ring(list(ring))), 'rect'


def clip_rect(poly, xmin, ymin, xmax, ymax):
    """Sutherland-Hodgman clip of a polygon against an axis-aligned rectangle."""
    def clip(pts, inside, inter):
        out = []
        n = len(pts)
        for i in range(n):
            cur = pts[i]
            prev = pts[i - 1]
            ci = inside(cur)
            pi = inside(prev)
            if ci:
                if not pi:
                    out.append(inter(prev, cur))
                out.append(cur)
            elif pi:
                out.append(inter(prev, cur))
        return out

    def ix(x):
        def f(a, b):
            t = (x - a[0]) / ((b[0] - a[0]) or 1e-12)
            return (x, a[1] + (b[1] - a[1]) * t)
        return f

    def iy(y):
        def f(a, b):
            t = (y - a[1]) / ((b[1] - a[1]) or 1e-12)
            return (a[0] + (b[0] - a[0]) * t, y)
        return f
    pts = [(float(p[0]), float(p[1])) for p in poly]
    for inside, inter in ((lambda p: p[0] >= xmin, ix(xmin)), (lambda p: p[0] <= xmax, ix(xmax)),
                          (lambda p: p[1] >= ymin, iy(ymin)), (lambda p: p[1] <= ymax, iy(ymax))):
        if len(pts) < 3:
            return []
        pts = clip(pts, inside, inter)
    return pts


class GridIndex(object):
    """Uniform grid spatial hash for polygons / points (by bbox)."""

    def __init__(self, cell=25.0):
        self.cell = float(cell)
        self.d = {}

    def _keys(self, bb):
        c = self.cell
        for i in range(int(math.floor(bb[0] / c)), int(math.floor(bb[2] / c)) + 1):
            for j in range(int(math.floor(bb[1] / c)), int(math.floor(bb[3] / c)) + 1):
                yield (i, j)

    def insert(self, item, bb):
        for k in self._keys(bb):
            self.d.setdefault(k, []).append(item)

    def query(self, bb):
        seen = set()
        out = []
        for k in self._keys(bb):
            for it in self.d.get(k, ()):
                if id(it) not in seen:
                    seen.add(id(it))
                    out.append(it)
        return out

    def query_pt(self, x, y, r=0.0):
        return self.query((x - r, y - r, x + r, y + r))


def join_ways(ways, tol=0.05):
    """Assemble open polylines into closed rings (multipolygon members)."""
    rings = []
    pool = [list(w) for w in ways if len(w) >= 2]
    while pool:
        cur = pool.pop(0)
        changed = True
        while changed and dist(cur[0], cur[-1]) > tol:
            changed = False
            for i, w in enumerate(pool):
                if dist(cur[-1], w[0]) <= tol:
                    cur = cur + w[1:]
                elif dist(cur[-1], w[-1]) <= tol:
                    cur = cur + list(reversed(w))[1:]
                elif dist(cur[0], w[-1]) <= tol:
                    cur = w[:-1] + cur
                elif dist(cur[0], w[0]) <= tol:
                    cur = list(reversed(w))[:-1] + cur
                else:
                    continue
                pool.pop(i)
                changed = True
                break
        if len(cur) >= 4 and dist(cur[0], cur[-1]) <= tol:
            rings.append(cur[:-1])
    return rings


def sea_mask(nx, ny, x0, y0, dx, lines):
    """Sea/land classification of grid nodes from OSM coastline polylines (OSM rule: land on the left,
    sea on the right of the way direction). The coastline is rasterised as an 8-connected barrier, seeds
    are dropped just right (sea) and left (land) of every segment, and each barrier-free component takes
    the majority vote of its seeds, so a stray seed at a sharp corner cannot flood the city. Barrier nodes
    get the side of their own segment. Returns a string of '1' (sea) / '0' (land), or None without lines.
    O(nodes + coastline length)."""
    if not lines:
        return None
    from collections import deque
    N = nx * ny
    bar = [None] * N                     # barrier node -> segment (ax, ay, bx, by)

    def idx(x, y):
        i = int(math.floor((x - x0) / dx + 0.5))
        j = int(math.floor((y - y0) / dx + 0.5))
        if 0 <= i < nx and 0 <= j < ny:
            return j * nx + i
        return -1
    seeds = []                           # (node, is_sea)
    step = dx * 0.4
    off = dx * 0.95
    for pts in lines:
        for k in range(len(pts) - 1):
            a = pts[k]
            b = pts[k + 1]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 1e-6:
                continue
            ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            rx, ry = uy, -ux             # right-hand normal = sea side
            m = int(L / step) + 1
            seg = (a[0], a[1], b[0], b[1])
            for s in range(m + 1):
                t = float(s) / m
                px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                q = idx(px, py)
                if q >= 0:
                    bar[q] = seg
                qs = idx(px + rx * off, py + ry * off)
                ql = idx(px - rx * off, py - ry * off)
                if qs >= 0:
                    seeds.append((qs, True))
                if ql >= 0:
                    seeds.append((ql, False))
    comp = [-1] * N
    votes = []
    for q0 in range(N):
        if comp[q0] >= 0 or bar[q0] is not None:
            continue
        cid = len(votes)
        votes.append([0, 0])
        comp[q0] = cid
        dq = deque([q0])
        while dq:
            q = dq.popleft()
            i, j = q % nx, q // nx
            for nq, ok in ((q - 1, i > 0), (q + 1, i < nx - 1), (q - nx, j > 0), (q + nx, j < ny - 1)):
                if ok and comp[nq] < 0 and bar[nq] is None:
                    comp[nq] = cid
                    dq.append(nq)
    for q, is_sea in seeds:
        c = comp[q]
        if c >= 0:
            votes[c][0 if is_sea else 1] += 1
    out = []
    for q in range(N):
        seg = bar[q]
        if seg is not None:
            px, py = x0 + (q % nx) * dx, y0 + (q // nx) * dx
            cr = (seg[2] - seg[0]) * (py - seg[1]) - (seg[3] - seg[1]) * (px - seg[0])
            out.append('1' if cr < 0 else '0')
        else:
            v = votes[comp[q]]
            out.append('1' if v[0] > v[1] else '0')
    return ''.join(out)
