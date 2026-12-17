# CityKit - pure-Python triangle generators (meters). Faces are grouped by material key.
import math
from . import geo


class Batch(object):
    """Triangles grouped by material key -> list of (p0, p1, p2) with p = (x, y, z)."""

    def __init__(self):
        self.m = {}
        self.n = 0

    def tri(self, a, b, c, mat):
        self.m.setdefault(mat, []).append((a, b, c))
        self.n += 1

    def quad(self, a, b, c, d, mat):
        self.tri(a, b, c, mat)
        self.tri(a, c, d, mat)

    def fan(self, pts, mat):
        for k in range(1, len(pts) - 1):
            self.tri(pts[0], pts[k], pts[k + 1], mat)

    def extend(self, other):
        for k, v in other.m.items():
            self.m.setdefault(k, []).extend(v)
        self.n += other.n

    def empty(self):
        return self.n == 0


# ------------------------------------------------------------------ frames / extrusions
class Frame(object):
    """Local frame: origin o, axes u (horizontal along facade), v (up), w (facade normal)."""

    def __init__(self, o, u, v, w):
        self.o, self.u, self.v, self.w = o, u, v, w

    def p(self, a, b, c=0.0):
        o, u, v, w = self.o, self.u, self.v, self.w
        return (o[0] + u[0] * a + v[0] * b + w[0] * c,
                o[1] + u[1] * a + v[1] * b + w[1] * c,
                o[2] + u[2] * a + v[2] * b + w[2] * c)


def facade_frame(p0, p1, z, outward):
    """Frame on a wall face: u along p0->p1, v up, w = outward normal (unit 2D)."""
    d = geo.norm(geo.sub(p1, p0))
    return Frame((p0[0], p0[1], z), (d[0], d[1], 0.0), (0.0, 0.0, 1.0), (outward[0], outward[1], 0.0))


def extrude_uv(batch, frame, shape, w0, w1, mat, side_mat=None, caps=True):
    """Extrude a 2D polygon (in frame u,v) from w0 to w1 along frame.w."""
    if len(shape) < 3:
        return
    if geo.area(shape) < 0:
        shape = list(reversed(shape))
    sm = side_mat or mat
    n = len(shape)
    if caps:
        tris = geo.ear_clip(shape)
        for (i, j, k) in tris:
            a, b, c = shape[i], shape[j], shape[k]
            # front cap at w1 (normal +w), back cap at w0 (normal -w)
            batch.tri(frame.p(a[0], a[1], w1), frame.p(b[0], b[1], w1), frame.p(c[0], c[1], w1), mat)
            batch.tri(frame.p(a[0], a[1], w0), frame.p(c[0], c[1], w0), frame.p(b[0], b[1], w0), mat)
    for i in range(n):
        a = shape[i]
        b = shape[(i + 1) % n]
        batch.quad(frame.p(a[0], a[1], w0), frame.p(b[0], b[1], w0),
                   frame.p(b[0], b[1], w1), frame.p(a[0], a[1], w1), sm)


def box_uv(batch, frame, u0, u1, v0, v1, w0, w1, mat):
    """Axis-aligned box in a facade frame (fast path: 12 triangles, no triangulation)."""
    p = frame.p
    a, b, c, d = p(u0, v0, w0), p(u1, v0, w0), p(u1, v1, w0), p(u0, v1, w0)
    e, f, g, h = p(u0, v0, w1), p(u1, v0, w1), p(u1, v1, w1), p(u0, v1, w1)
    batch.quad(e, f, g, h, mat)
    batch.quad(b, a, d, c, mat)
    batch.quad(a, b, f, e, mat)
    batch.quad(d, h, g, c, mat)
    batch.quad(a, e, h, d, mat)
    batch.quad(b, c, g, f, mat)


def prism(batch, ring, z0, z1, side_mat, top_mat=None, bottom_mat=None):
    """Vertical prism from a 2D ring (CCW)."""
    if len(ring) < 3 or z1 - z0 < 1e-3:
        return
    ring = geo.ccw(ring)
    n = len(ring)
    for i in range(n):
        a = ring[i]
        b = ring[(i + 1) % n]
        batch.quad((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1), side_mat)
    if top_mat or bottom_mat:
        tris = geo.ear_clip(ring)
        for (i, j, k) in tris:
            a, b, c = ring[i], ring[j], ring[k]
            if top_mat:
                batch.tri((a[0], a[1], z1), (b[0], b[1], z1), (c[0], c[1], z1), top_mat)
            if bottom_mat:
                batch.tri((a[0], a[1], z0), (c[0], c[1], z0), (b[0], b[1], z0), bottom_mat)


def reg_poly(cx, cy, r, n, rot=0.0):
    return [(cx + r * math.cos(rot + 2 * math.pi * k / n), cy + r * math.sin(rot + 2 * math.pi * k / n))
            for k in range(n)]


def rect(cx, cy, w, d, ang=0.0):
    c, s = math.cos(ang), math.sin(ang)
    pts = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def box(batch, cx, cy, z0, w, d, h, mat, ang=0.0, top_mat=None):
    prism(batch, rect(cx, cy, w, d, ang), z0, z0 + h, mat, top_mat or mat, mat)


def cylinder(batch, cx, cy, z0, r, h, mat, n=10, top_mat=None, r_top=None):
    rt = r if r_top is None else r_top
    b = reg_poly(cx, cy, r, n)
    t = reg_poly(cx, cy, rt, n)
    for i in range(n):
        a0, a1 = b[i], b[(i + 1) % n]
        t0, t1 = t[i], t[(i + 1) % n]
        batch.quad((a0[0], a0[1], z0), (a1[0], a1[1], z0), (t1[0], t1[1], z0 + h), (t0[0], t0[1], z0 + h), mat)
    if rt > 1e-3:
        batch.fan([(p[0], p[1], z0 + h) for p in t], top_mat or mat)


def dome(batch, cx, cy, z0, r, mat, rings=5, n=16, hfac=1.0, onion=0.0):
    """Hemispherical (or pointed/onion) dome."""
    prev = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n), z0) for k in range(n)]
    for i in range(1, rings + 1):
        a = (math.pi / 2) * i / rings
        rr = r * math.cos(a) * (1 + onion * math.sin(2 * a))
        zz = z0 + r * hfac * math.sin(a)
        if i == rings:
            top = (cx, cy, z0 + r * hfac * (1.0 + 0.25 * onion))
            for k in range(n):
                batch.tri(prev[k], prev[(k + 1) % n], top, mat)
            return
        cur = [(cx + rr * math.cos(2 * math.pi * k / n), cy + rr * math.sin(2 * math.pi * k / n), zz) for k in range(n)]
        for k in range(n):
            batch.quad(prev[k], prev[(k + 1) % n], cur[(k + 1) % n], cur[k], mat)
        prev = cur


def pyramid(batch, ring, z0, h, mat):
    ring = geo.ccw(ring)
    c = geo.centroid(ring)
    apex = (c[0], c[1], z0 + h)
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        batch.tri((a[0], a[1], z0), (b[0], b[1], z0), apex, mat)


_ICO = None


def _ico():
    global _ICO
    if _ICO is None:
        t = (1.0 + math.sqrt(5.0)) / 2.0
        v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
             (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        l = math.sqrt(1 + t * t)
        v = [(a / l, b / l, c / l) for a, b, c in v]
        f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
             (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5),
             (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
        _ICO = (v, f)
    return _ICO


def blob(batch, cx, cy, cz, rx, ry, rz, mat, rng=None, jitter=0.18):
    v, f = _ico()
    pts = []
    for (a, b, c) in v:
        j = 1.0 + (rng.uniform(-jitter, jitter) if rng else 0.0)
        pts.append((cx + a * rx * j, cy + b * ry * j, cz + c * rz * j))
    for (i, j, k) in f:
        batch.tri(pts[i], pts[j], pts[k], mat)


# ------------------------------------------------------------------ vegetation
def tree(batch, kind, x, y, z, h, rng, mats):
    """mats: dict with keys trunk, leaf (list), palm."""
    leaf = mats['leaf'][rng.randint(0, len(mats['leaf']) - 1)]
    trunk = mats['trunk']
    if kind == 'palm':
        hh = h
        n = 6
        r0 = 0.22
        lean = (rng.uniform(-0.6, 0.6), rng.uniform(-0.6, 0.6))
        segs = 3
        prev = None
        for s in range(segs + 1):
            t = float(s) / segs
            cx = x + lean[0] * t * t
            cy = y + lean[1] * t * t
            ring = [(p[0], p[1], z + hh * t) for p in reg_poly(cx, cy, r0 * (1 - 0.3 * t), n)]
            if prev:
                for k in range(n):
                    batch.quad(prev[k], prev[(k + 1) % n], ring[(k + 1) % n], ring[k], trunk)
            prev = ring
        top = (x + lean[0], y + lean[1], z + hh)
        nf = 9
        L = max(2.5, 0.38 * hh)
        for k in range(nf):
            a = 2 * math.pi * k / nf + rng.uniform(-0.2, 0.2)
            d = (math.cos(a), math.sin(a))
            pp = (-d[1] * 0.45, d[0] * 0.45)
            mid = (top[0] + d[0] * L * 0.5, top[1] + d[1] * L * 0.5, top[2] + 0.35)
            tip = (top[0] + d[0] * L, top[1] + d[1] * L, top[2] - L * 0.45)
            batch.tri(top, (mid[0] + pp[0], mid[1] + pp[1], mid[2]), mid, mats.get('palm', leaf))
            batch.tri(top, mid, (mid[0] - pp[0], mid[1] - pp[1], mid[2]), mats.get('palm', leaf))
            batch.tri(mid, (mid[0] + pp[0], mid[1] + pp[1], mid[2]), tip, mats.get('palm', leaf))
            batch.tri(mid, tip, (mid[0] - pp[0], mid[1] - pp[1], mid[2]), mats.get('palm', leaf))
        return
    if kind == 'cypress':
        cylinder(batch, x, y, z, 0.12, h * 0.15, trunk, n=5)
        r = max(0.45, h * 0.11)
        blob(batch, x, y, z + h * 0.55, r, r, h * 0.45, leaf, rng, 0.08)
        return
    if kind == 'pine':
        cylinder(batch, x, y, z, 0.18, h * 0.55, trunk, n=6)
        r = h * 0.3
        blob(batch, x, y, z + h * 0.78, r, r, h * 0.2, leaf, rng, 0.2)
        return
    if kind == 'shrub':
        r = max(0.5, h * 0.6)
        blob(batch, x, y, z + h * 0.45, r, r * rng.uniform(0.8, 1.2), h * 0.5, leaf, rng, 0.25)
        return
    # broadleaf / olive / fig
    tr = 0.14 + 0.02 * h
    th = h * (0.32 if kind != 'olive' else 0.28)
    cylinder(batch, x, y, z - 0.2, tr, th + 0.4, trunk, n=6, r_top=tr * 0.7)
    rx = h * (0.42 if kind == 'olive' else 0.36)
    rz = h * (0.30 if kind == 'olive' else 0.36)
    cz = z + th + rz * 0.85
    blob(batch, x, y, cz, rx, rx * rng.uniform(0.85, 1.15), rz, leaf, rng, 0.22)
    if h > 6 and rng.chance(0.6):
        blob(batch, x + rx * 0.4, y - rx * 0.3, cz + rz * 0.3, rx * 0.6, rx * 0.6, rz * 0.6, leaf, rng, 0.25)


# ------------------------------------------------------------------ draped surfaces
def drape_poly(batch, ring, zfn, off, mat, max_edge=6.0):
    tris = geo.ear_clip(ring)
    sub = []
    for (i, j, k) in tris:
        geo.subdivide_tri(ring[i], ring[j], ring[k], max_edge, sub)
    for (a, b, c) in sub:
        pa = (a[0], a[1], zfn(a[0], a[1]) + off)
        pb = (b[0], b[1], zfn(b[0], b[1]) + off)
        pc = (c[0], c[1], zfn(c[0], c[1]) + off)
        if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) < 0:
            batch.tri(pa, pc, pb, mat)
        else:
            batch.tri(pa, pb, pc, mat)


def _offsets(pts):
    """Per-vertex left normals with miter scaling for a 2D polyline."""
    n = len(pts)
    out = []
    for i in range(n):
        if i == 0:
            d = geo.norm(geo.sub(pts[1], pts[0]))
            out.append((geo.perp_left(d), 1.0))
            continue
        if i == n - 1:
            d = geo.norm(geo.sub(pts[-1], pts[-2]))
            out.append((geo.perp_left(d), 1.0))
            continue
        d0 = geo.norm(geo.sub(pts[i], pts[i - 1]))
        d1 = geo.norm(geo.sub(pts[i + 1], pts[i]))
        b = geo.norm((d0[0] + d1[0], d0[1] + d1[1]))
        if b == (0.0, 0.0):
            b = d1
        nl = geo.perp_left(b)
        c = nl[0] * geo.perp_left(d0)[0] + nl[1] * geo.perp_left(d0)[1]
        m = 1.0 / max(0.35, c)
        out.append((nl, min(m, 2.5)))
    return out


def ribbon(batch, pts, zs, w, mat, top_off=0.08, skirt=0.45, side_mat=None, zfn=None):
    """Street/river strip following ground heights zs (one per 2D point)."""
    if len(pts) < 2:
        return
    offs = _offsets(pts)
    sm = side_mat or mat
    L = []
    R = []
    for i, p in enumerate(pts):
        (nx, ny), m = offs[i]
        hw = w * 0.5 * m
        L.append((p[0] + nx * hw, p[1] + ny * hw))
        R.append((p[0] - nx * hw, p[1] - ny * hw))
    for i in range(len(pts) - 1):
        zt0 = zs[i] + top_off
        zt1 = zs[i + 1] + top_off
        if zfn is not None:
            zl0 = zfn(L[i][0], L[i][1])
            zl1 = zfn(L[i + 1][0], L[i + 1][1])
            zr0 = zfn(R[i][0], R[i][1])
            zr1 = zfn(R[i + 1][0], R[i + 1][1])
        else:
            zl0 = zl1 = zr0 = zr1 = None
        a = (R[i][0], R[i][1], zt0)
        b = (R[i + 1][0], R[i + 1][1], zt1)
        c = (L[i + 1][0], L[i + 1][1], zt1)
        d = (L[i][0], L[i][1], zt0)
        batch.quad(a, b, c, d, mat)
        if skirt > 0:
            zb0 = min(zt0, zl0 if zl0 is not None else zt0) - skirt
            zb1 = min(zt1, zl1 if zl1 is not None else zt1) - skirt
            batch.quad(d, c, (c[0], c[1], zb1), (d[0], d[1], zb0), sm)
            zb0 = min(zt0, zr0 if zr0 is not None else zt0) - skirt
            zb1 = min(zt1, zr1 if zr1 is not None else zt1) - skirt
            batch.quad(b, a, (a[0], a[1], zb0), (b[0], b[1], zb1), sm)


def stairs(batch, pts, zs, w, mat, riser_mat=None, h=0.17, top_off=0.06, skirt=0.4, nosing_mat=None):
    """Stepped path: z quantized to risers of ~h. pts dense (<= 0.5 m spacing)."""
    if len(pts) < 2:
        return 0
    rm = riser_mat or mat
    offs = _offsets(pts)
    zq = [round((z + top_off) / h) * h for z in zs]
    L = []
    R = []
    for i, p in enumerate(pts):
        (nx, ny), m = offs[i]
        hw = w * 0.5 * m
        L.append((p[0] + nx * hw, p[1] + ny * hw))
        R.append((p[0] - nx * hw, p[1] - ny * hw))
    steps = 0
    i = 0
    n = len(pts)
    while i < n - 1:
        j = i + 1
        while j < n - 1 and abs(zq[j] - zq[i]) < 1e-6:
            j += 1
        z = zq[i]
        # tread from i to j (flat at z) - strip of quads
        for k in range(i, j):
            a = (R[k][0], R[k][1], z)
            b = (R[k + 1][0], R[k + 1][1], z)
            c = (L[k + 1][0], L[k + 1][1], z)
            d = (L[k][0], L[k][1], z)
            batch.quad(a, b, c, d, mat)
            zb = min(z, zs[k], zs[k + 1]) - skirt
            batch.quad(d, c, (c[0], c[1], zb), (d[0], d[1], zb), rm)
            batch.quad(b, a, (a[0], a[1], zb), (b[0], b[1], zb), rm)
        # riser at j between z and zq[j]
        z2 = zq[j]
        if abs(z2 - z) > 1e-6:
            lo, hi = (z, z2) if z < z2 else (z2, z)
            pr = (R[j][0], R[j][1])
            pl = (L[j][0], L[j][1])
            if z2 > z:
                batch.quad((pr[0], pr[1], lo), (pl[0], pl[1], lo), (pl[0], pl[1], hi), (pr[0], pr[1], hi), rm)
            else:
                batch.quad((pl[0], pl[1], lo), (pr[0], pr[1], lo), (pr[0], pr[1], hi), (pl[0], pl[1], hi), rm)
            steps += int(round((hi - lo) / h))
        i = j
    return steps


def terrain_tris(batch, grid, x_rng, y_rng, matfn, skip=None):
    """Triangulate grid cells (i in x_rng, j in y_rng) with diagonal (i,j)-(i+1,j+1)."""
    g = grid
    for j in y_rng:
        for i in x_rng:
            if skip and skip(i, j):
                continue
            x0 = g.x0 + i * g.dx
            y0 = g.y0 + j * g.dx
            p00 = (x0, y0, g.node(i, j))
            p10 = (x0 + g.dx, y0, g.node(i + 1, j))
            p11 = (x0 + g.dx, y0 + g.dx, g.node(i + 1, j + 1))
            p01 = (x0, y0 + g.dx, g.node(i, j + 1))
            m1 = matfn(p00, p10, p11)
            m2 = matfn(p00, p11, p01)
            batch.tri(p00, p10, p11, m1)
            batch.tri(p00, p11, p01, m2)


def tri_slope(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    l = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return math.sqrt(nx * nx + ny * ny) / max(1e-9, abs(nz))


# ------------------------------------------------------------------ arch shapes (2D, u/v)
def opening_shape(kind, w, h, seg=12):
    """Outline of an opening in facade coords (u along wall, v up, sill at v=0), from (-w/2,0)
    up the left jamb, over the arch, down to (w/2,0). Returns (outer_width, outline)."""
    r = w / 2.0
    if kind == 'horseshoe':
        ang = math.radians(25)
        rr = r / math.cos(ang)
        cy = h - rr
        if cy - rr * math.sin(ang) < 0.25 * h:
            kind = 'round'
        else:
            pts = [(-r, 0.0)]
            a0 = math.pi + ang
            a1 = -ang
            for k in range(seg + 1):
                a = a0 + (a1 - a0) * k / seg
                pts.append((rr * math.cos(a), cy + rr * math.sin(a)))
            pts.append((r, 0.0))
            return 2 * rr, pts
    if kind == 'pointed':
        spring = h - w * math.sin(math.radians(60))
        if spring < 0.25 * h:
            kind = 'round'
        else:
            pts = [(-r, 0.0)]
            half = max(3, seg // 2)
            for k in range(half + 1):
                a = math.pi - math.radians(60) * k / half
                pts.append((r + w * math.cos(a), spring + w * math.sin(a)))
            for k in range(1, half + 1):
                a = math.radians(60) - math.radians(60) * k / half
                pts.append((-r + w * math.cos(a), spring + w * math.sin(a)))
            pts.append((r, 0.0))
            return w, pts
    if kind == 'round':
        spring = h - r
        if spring > 0.2 * h:
            pts = [(-r, 0.0)]
            for k in range(seg + 1):
                a = math.pi - math.pi * k / seg
                pts.append((r * math.cos(a), spring + r * math.sin(a)))
            pts.append((r, 0.0))
            return w, pts
    return w, [(-r, 0.0), (-r, h), (r, h), (r, 0.0)]


def infill_poly(outline, cut_w, cut_h):
    """U-shaped polygon = cut rectangle (cut_w x cut_h, centred, from v=0) minus the opening outline."""
    R = cut_w / 2.0
    return [(-R, 0.0)] + list(outline) + [(R, 0.0), (R, cut_h), (-R, cut_h)]
