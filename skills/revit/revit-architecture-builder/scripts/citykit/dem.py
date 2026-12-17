# CityKit - elevation model (pure Python). Terrarium tiles -> local metric grid.
import math

TERRARIUM_URLS = [
    'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png',
    'https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png',
]
OPENTOPO_URL = 'https://api.opentopodata.org/v1/{ds}?locations={locs}'


def ll2tile(lat, lon, z):
    n = 2.0 ** z
    fx = (lon + 180.0) / 360.0 * n
    lr = math.radians(max(-85.0, min(85.0, lat)))
    fy = (1.0 - math.log(math.tan(lr) + 1.0 / math.cos(lr)) / math.pi) / 2.0 * n
    return fx, fy


def tile_range(s, w, n, e, z):
    x0, y0 = ll2tile(n, w, z)
    x1, y1 = ll2tile(s, e, z)
    return int(math.floor(x0)), int(math.floor(x1)), int(math.floor(y0)), int(math.floor(y1))


def pick_zoom(lat, half_m, max_tiles=9, target_px_m=8.0):
    """Highest zoom whose pixel ~ target and tile count <= max_tiles."""
    for z in range(15, 9, -1):
        px = 156543.03392 * math.cos(math.radians(lat)) / (2 ** z)
        tiles = (2 * half_m / (px * 256.0) + 1) ** 2
        if px >= target_px_m * 0.45 and tiles <= max_tiles:
            return z
    return 10


def decode_terrarium_bgra(buf, w, h):
    """buf: BGRA byte sequence (len w*h*4). Returns list of elevations (row-major)."""
    out = [0.0] * (w * h)
    k = 0
    for i in range(w * h):
        out[i] = buf[k + 2] * 256.0 + buf[k + 1] + buf[k] / 256.0 - 32768.0
        k += 4
    return out


class Mosaic(object):
    def __init__(self, z):
        self.z = z
        self.tiles = {}

    def add(self, tx, ty, elev):
        self.tiles[(tx, ty)] = elev

    def _px(self, I, J):
        t = self.tiles.get((I // 256, J // 256))
        if t is None:
            return None
        return t[(J % 256) * 256 + (I % 256)]

    def elev_ll(self, lat, lon):
        fx, fy = ll2tile(lat, lon, self.z)
        u = fx * 256.0 - 0.5
        v = fy * 256.0 - 0.5
        i = int(math.floor(u))
        j = int(math.floor(v))
        a = u - i
        b = v - j
        z00 = self._px(i, j)
        z10 = self._px(i + 1, j)
        z01 = self._px(i, j + 1)
        z11 = self._px(i + 1, j + 1)
        vals = [z for z in (z00, z10, z01, z11) if z is not None]
        if not vals:
            return None
        avg = sum(vals) / len(vals)
        z00 = avg if z00 is None else z00
        z10 = avg if z10 is None else z10
        z01 = avg if z01 is None else z01
        z11 = avg if z11 is None else z11
        return (z00 * (1 - a) * (1 - b) + z10 * a * (1 - b) + z01 * (1 - a) * b + z11 * a * b)


def smooth(h, nx, ny, passes=1):
    for _ in range(passes):
        out = [0.0] * len(h)
        for j in range(ny):
            jm = j - 1 if j > 0 else 0
            jp = j + 1 if j < ny - 1 else ny - 1
            for i in range(nx):
                im = i - 1 if i > 0 else 0
                ip = i + 1 if i < nx - 1 else nx - 1
                s = (h[jm * nx + im] + 2 * h[jm * nx + i] + h[jm * nx + ip] +
                     2 * h[j * nx + im] + 4 * h[j * nx + i] + 2 * h[j * nx + ip] +
                     h[jp * nx + im] + 2 * h[jp * nx + i] + h[jp * nx + ip])
                out[j * nx + i] = s / 16.0
        h = out
    return h


def build_grid(sample_fn, proj, half, cell, zref=None, passes=1):
    """sample_fn(lat, lon) -> elevation (m). Grid aligned so (0,0) is a node."""
    k = int(math.ceil(half / cell))
    x0 = -k * cell
    nx = 2 * k + 1
    ny = nx
    h = [0.0] * (nx * ny)
    miss = 0
    for j in range(ny):
        y = x0 + j * cell
        for i in range(nx):
            x = x0 + i * cell
            lat, lon = proj.ll(x, y)
            z = sample_fn(lat, lon)
            if z is None:
                miss += 1
                z = 0.0
            h[j * nx + i] = z
    if passes:
        h = smooth(h, nx, ny, passes)
    if zref is None:
        zref = round(h[k * nx + k])
    h = [round(v - zref, 2) for v in h]
    return {'x0': x0, 'y0': x0, 'dx': cell, 'nx': nx, 'ny': ny, 'zref': zref, 'h': h, 'miss': miss}


class Grid(object):
    """Sampler over a local grid dict. z(): bilinear. zt(): planar on our triangulation."""

    def __init__(self, g):
        self.g = g
        self.x0 = float(g['x0'])
        self.y0 = float(g['y0'])
        self.dx = float(g['dx'])
        self.nx = int(g['nx'])
        self.ny = int(g['ny'])
        self.h = g['h']
        self.zref = g.get('zref', 0)

    def node(self, i, j):
        i = 0 if i < 0 else (self.nx - 1 if i >= self.nx else i)
        j = 0 if j < 0 else (self.ny - 1 if j >= self.ny else j)
        return self.h[j * self.nx + i]

    def _cell(self, x, y):
        u = (x - self.x0) / self.dx
        v = (y - self.y0) / self.dx
        u = 0.0 if u < 0 else (self.nx - 1.000001 if u > self.nx - 1 else u)
        v = 0.0 if v < 0 else (self.ny - 1.000001 if v > self.ny - 1 else v)
        i = int(u)
        j = int(v)
        return i, j, u - i, v - j

    def z(self, x, y):
        i, j, a, b = self._cell(x, y)
        z00 = self.node(i, j)
        z10 = self.node(i + 1, j)
        z01 = self.node(i, j + 1)
        z11 = self.node(i + 1, j + 1)
        return z00 * (1 - a) * (1 - b) + z10 * a * (1 - b) + z01 * (1 - a) * b + z11 * a * b

    def zt(self, x, y):
        """Planar interpolation on the two triangles split along (i,j)-(i+1,j+1)."""
        i, j, a, b = self._cell(x, y)
        z00 = self.node(i, j)
        z11 = self.node(i + 1, j + 1)
        if a >= b:
            z10 = self.node(i + 1, j)
            return z00 + (z10 - z00) * a + (z11 - z10) * b
        z01 = self.node(i, j + 1)
        return z00 + (z11 - z01) * a + (z01 - z00) * b

    def zmax_tri(self, x, y):
        """Upper bound of both diagonal splits (safe height for draped objects)."""
        i, j, a, b = self._cell(x, y)
        z00 = self.node(i, j)
        z10 = self.node(i + 1, j)
        z01 = self.node(i, j + 1)
        z11 = self.node(i + 1, j + 1)
        if a >= b:
            p1 = z00 + (z10 - z00) * a + (z11 - z10) * b
        else:
            p1 = z00 + (z11 - z01) * a + (z01 - z00) * b
        if a + b <= 1:
            p2 = z00 + (z10 - z00) * a + (z01 - z00) * b
        else:
            p2 = z11 + (z01 - z11) * (1 - a) + (z10 - z11) * (1 - b)
        return max(p1, p2)

    def slope(self, x, y):
        e = self.dx
        gx = (self.z(x + e, y) - self.z(x - e, y)) / (2 * e)
        gy = (self.z(x, y + e) - self.z(x, y - e)) / (2 * e)
        return math.sqrt(gx * gx + gy * gy)

    def stats_poly(self, poly, step=3.0):
        """Ground stats under a footprint: (zmin, zmax, zmean)."""
        pts = list(poly)
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            m = int(L / step)
            for k in range(1, m):
                t = float(k) / m
                pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        zs = [self.z(p[0], p[1]) for p in pts]
        return min(zs), max(zs), sum(zs) / len(zs)

    def bounds(self):
        return (self.x0, self.y0, self.x0 + (self.nx - 1) * self.dx, self.y0 + (self.ny - 1) * self.dx)


def resample_grid(src_grid, x0, y0, dx, nx, ny):
    """New grid sampled bilinearly from src (local coords)."""
    G = Grid(src_grid) if isinstance(src_grid, dict) else src_grid
    h = [0.0] * (nx * ny)
    for j in range(ny):
        y = y0 + j * dx
        for i in range(nx):
            h[j * nx + i] = round(G.z(x0 + i * dx, y), 2)
    return {'x0': x0, 'y0': y0, 'dx': dx, 'nx': nx, 'ny': ny, 'zref': G.zref, 'h': h}
