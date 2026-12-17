# CityKit - LANDMARK KIT: detailed landmarks from a JSON spec that Claude writes after studying reference
# photos (refs/). Elements are meshes (DirectShapes) laid on the CityKit walls of the landmark's OSM parts:
# arcades, portals, bands (zellige / carved stucco), cornices with cedar brackets, glazed-tile roofs,
# minaret lattice panels (sebka / darj-w-ktaf), blind arches, merlons, jamour spheres, fountains, plus
# generic primitives as an escape hatch. Heights are metres above the landmark's ground (cluster zc).
#
# spec = {
#   "id": "hassan2", "cluster": "<lm id>", "name": "Hassan II Mosque",
#   "photos": ["landmarks/<lm>/04.jpg", ...],             # what the spec was drawn from (record only)
#   "materials": {"marble": {"rgb": "#e6d9c2"}, "stucco_carved": {"image": "refs/.../crop.jpg", "scale": 4}},
#   "elements": [ {"type": "arcade", "part": "w1", "edges": [0, 2], "bay": 5, "h": 9, "depth": 4, ...}, ...]
# }
# Targets: "part" = OSM building id of a cluster member; "edges" = list of edge indices of that part's
# outline (see arch.landmark_info), "all", or "street" (edges facing a street); or "pts" = [[x,y],...] in
# local metres for free polylines (e.g. arcades around an esplanade).
import math
import os
from .compat import CKError, jload, jsave
from .core import Ctx
from . import geo, meshes
from .meshes import Batch, Frame, extrude_uv, box_uv, opening_shape, infill_poly

ELEMENT_TYPES = ('arcade', 'portal', 'band', 'cornice', 'roof', 'panels', 'blind_arches', 'merlons', 'jamour',
                 'fountain', 'box', 'cylinder', 'dome', 'prism', 'pyramid', 'colonnade')


# ------------------------------------------------------------------------------ context
class LEnv(object):
    def __init__(self, ctx, spec):
        self.ctx = ctx
        self.spec = spec
        self.site = ctx.site()
        self.G = ctx.grid()
        self.plan = dict((r['id'], r) for r in ctx.plan())
        self.geom = dict((b['id'], b) for b in self.site['buildings'])
        cl = spec.get('cluster')
        self.members = [r for r in self.plan.values() if cl and r.get('lm') == cl]
        if cl and not self.members:
            raise CKError('cluster %s not found in plan.json (run site.prepare; see arch.landmark_info)' % cl)
        if self.members:
            self.zc = self.members[0].get('zc', self.members[0]['zg'])
        elif 'zc' in spec:
            self.zc = float(spec['zc'])
        else:
            self.zc = 0.0
        self.streets = []
        for s in self.site.get('streets', []):
            pts = s['pts']
            for i in range(len(pts) - 1):
                self.streets.append((pts[i], pts[i + 1], s['w']))

    def z(self, v, part=None):
        """Height spec -> absolute z. Numbers are metres above the landmark ground; 'top'/'base' of a part."""
        if isinstance(v, (int, float)):
            return self.zc + float(v)
        if v in ('top', 'base') and part:
            r = self.plan.get(part)
            if r is None:
                raise CKError('part %s not in plan' % part)
            return r['top'] if v == 'top' else r.get('zb', r['zg'])
        if v == 'ground':
            return self.zc
        raise CKError('bad height %r (number above ground, "top", "base" or "ground")' % (v,))

    def ring(self, part):
        b = self.geom.get(part)
        if b is None:
            raise CKError('part %s not found in site.json' % part)
        return geo.ccw([tuple(p) for p in b['outer']])

    def street_dist(self, x, y):
        best = 1e9
        for a, b, w in self.streets:
            d, _ = geo.seg_dist((x, y), a, b)
            best = min(best, d - w / 2.0)
        return best


def edges_of(ring):
    n = len(ring)
    out = []
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        L = geo.dist(a, b)
        if L < 0.3:
            continue
        d = geo.norm(geo.sub(b, a))
        out.append({'i': i, 'a': a, 'b': b, 'L': L, 'd': d, 'o': (d[1], -d[0]),
                    'mid': ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)})
    return out


def _segments(env, el):
    """Segments (a, b, outward) an element applies to: part edges or a free polyline."""
    if el.get('pts'):
        pts = [tuple(p) for p in el['pts']]
        side = -1.0 if el.get('side', 'right') == 'left' else 1.0
        out = []
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            d = geo.norm(geo.sub(b, a))
            out.append((a, b, (d[1] * side, -d[0] * side)))
        return out
    part = el.get('part')
    if not part:
        raise CKError('%s needs "part" (+ "edges") or "pts"' % el.get('type'))
    es = edges_of(env.ring(part))
    sel = el.get('edges', 'all')
    min_len = float(el.get('min_len', 2.0))
    if sel == 'all':
        es = [e for e in es if e['L'] >= min_len]
    elif sel == 'street':
        es = [e for e in es if e['L'] >= min_len and
              env.street_dist(e['mid'][0] + e['o'][0] * 2, e['mid'][1] + e['o'][1] * 2) < float(el.get('street_m', 25))]
    else:
        want = set(int(i) for i in sel)
        es = [e for e in es if e['i'] in want]
    return [(e['a'], e['b'], e['o']) for e in es]


def _frame(a, b, o, z):
    return meshes.facade_frame(a, b, z, o)


# ------------------------------------------------------------------------------ elements
def arcade(B, env, el):
    """Portico of arches in front of a facade (or along a free polyline): piers, arched spandrel wall,
    roof slab, optional zellige dado on the piers and a carved band above the arches."""
    bay = float(el.get('bay', 4.0))
    h = float(el.get('h', 6.0))
    depth = float(el.get('depth', 3.0))
    pier = float(el.get('pier', 0.9))
    tw = float(el.get('thick', 0.6))
    kind = el.get('arch', 'horseshoe')
    spring = float(el.get('arch_h', h * 0.82))
    mat = el.get('mat', 'marble')
    sp_mat = el.get('spandrel', mat)
    dado = el.get('dado')
    band = el.get('band')
    roof = el.get('roof', True)
    n = 0
    for a, b, o in _segments(env, el):
        L = geo.dist(a, b)
        z0 = env.z(el.get('z0', 'ground'), el.get('part'))
        fr = _frame(a, b, o, z0)
        nb = max(1, int(round(L / bay)))
        bw = L / nb
        ow = bw - pier
        if ow < 0.6:
            continue
        w0, w1 = depth - tw, depth
        for k in range(nb + 1):
            u = k * bw
            box_uv(B, fr, u - pier / 2, u + pier / 2, 0.0, h, w0, w1, mat)
            if dado:
                dh = float(dado.get('h', 1.2))
                box_uv(B, fr, u - pier / 2 - 0.03, u + pier / 2 + 0.03, 0.0, dh, w0 - 0.03, w1 + 0.03,
                       dado.get('mat', 'zellige_green'))
            if el.get('columns'):
                c = fr.p(u, 0.0, w1 + 0.35)
                meshes.cylinder(B, c[0], c[1], c[2], float(el.get('col_r', 0.22)), spring * 0.78, mat, n=10)
        # a horseshoe bulges ~10% wider than its springing width: shrink it to fit between the piers, or the
        # spandrel polygon crosses itself and its triangulation closes the openings (arcades read as walls)
        aw, outline = opening_shape(kind, ow, spring)
        if aw > ow * 0.97:
            aw, outline = opening_shape(kind, ow * 0.97 * ow / aw, spring)
        for k in range(nb):
            uc = (k + 0.5) * bw
            shape = [(x + uc, y) for x, y in infill_poly(outline, ow, h)]
            extrude_uv(B, fr, shape, w0, w1, sp_mat)
            n += 1
        if band:
            bh = float(band.get('h', 0.8))
            zb = float(band.get('z', h - bh)) if 'z' in band else h - bh - 0.15
            box_uv(B, fr, -pier / 2, L + pier / 2, zb, zb + bh, w1, w1 + 0.06, band.get('mat', 'stucco_carved'))
        if roof:
            box_uv(B, fr, -pier / 2, L + pier / 2, h, h + 0.45, 0.0, w1 + 0.15, el.get('roof_mat', mat))
            if el.get('roof_tile'):
                rt = el['roof_tile']
                rise = (w1 + 0.6) * math.tan(math.radians(float(rt.get('pitch', 25))))
                p0, p1 = fr.p(-pier / 2, h + 0.45, 0.0), fr.p(L + pier / 2, h + 0.45, 0.0)
                q0, q1 = fr.p(-pier / 2, h + 0.45 - rise * 0.0, w1 + 0.6), fr.p(L + pier / 2, h + 0.45, w1 + 0.6)
                r0 = (p0[0], p0[1], p0[2] + rise)
                r1 = (p1[0], p1[1], p1[2] + rise)
                B.quad(q0, q1, r1, r0, rt.get('mat', 'tile_green_glazed'))
    return n


def _portal_places(env, el):
    """(a, b, outward, u) for every portal an element asks for: at='entrances' (OSM entrance nodes on the
    element's part, or on any cluster member), edges + count (evenly spaced), us=[...], or one edge + u."""
    out = []
    if el.get('at') == 'entrances':
        members = set([el['part']]) if el.get('part') else set(r['id'] for r in env.members)
        for e in ((env.site.get('infra') or {}).get('entrances') or []):
            if e.get('b') not in members or e.get('edge') is None:
                continue
            for ed in edges_of(env.ring(e['b'])):
                if ed['i'] == e['edge']:
                    u = min(max(float(e['u']), 1.0), ed['L'] - 1.0)
                    out.append((ed['a'], ed['b'], ed['o'], u))
        return out
    if el.get('count'):
        for a, b, o in _segments(env, el):
            L = geo.dist(a, b)
            n = int(el['count'])
            out += [(a, b, o, (k + 0.5) * L / n) for k in range(n)]
        return out
    a, b, o = _one_edge(env, el)
    L = geo.dist(a, b)
    if el.get('us'):
        return [(a, b, o, float(u)) for u in el['us']]
    return [(a, b, o, L / 2.0 if el.get('u', 'mid') == 'mid' else float(el['u']))]


def _arch_ring(kind, w, h, t):
    """Band of width t following an arch outline (open at the sill): one simple polygon."""
    _, inner = opening_shape(kind, w, h)
    _, outer = opening_shape(kind, w + 2 * t, h + t)
    return list(outer) + list(reversed(inner))


def _portal_one(B, env, el, a, b, o, u):
    w = float(el.get('w', 3.0))
    h = float(el.get('h', 6.0))
    f = float(el.get('frame', 0.8))
    pj = float(el.get('proj', 0.35))
    z0 = env.z(el.get('z0', 'ground'), el.get('part'))
    fr = _frame(a, b, o, z0)
    fr_u = Frame(fr.p(u, 0, 0), fr.u, fr.v, fr.w)
    kind = el.get('arch', 'horseshoe')
    ow, outline = opening_shape(kind, w, h)
    fan = el.get('fan')
    side = el.get('side')
    fmat = el.get('frame_mat', 'stucco_carved')
    zb = el.get('border_mat', 'zellige_green')
    leaf = el.get('door_mat', 'brass')
    # arch centre (spring) for the fan: horseshoe arcs are centred below the crown by their radius
    r = ow / 2.0
    spring = h - r
    H = h + f
    if fan:
        H = max(H, spring + float(fan.get('r', r + 2.0)) + 0.5)
    Wm = ow + 2 * f                                    # field round the main door
    W = Wm
    sw = sh = sg = 0.0
    if side:                                           # main door, gap, side door, frame margin on each side
        sw, sh, sg = float(side.get('w', w * 0.45)), float(side.get('h', h * 0.55)), float(side.get('gap', 0.6))
        sw_n = sw
        sw = opening_shape(side.get('arch', kind), sw_n, sh)[0] + 0.02   # a horseshoe is wider than its springing
        Wm = ow + 2 * sg
        W = ow + 2 * (sg + sw + f)
    if fan and not side:
        W = Wm = max(Wm, 2 * float(fan.get('r', 0)) + 1.2)
    # 1. carved field: U round the main arch, plus a U round each side door (or plain jambs)
    extrude_uv(B, fr_u, infill_poly(outline, Wm, H), 0.0, pj, fmat)
    for s in (-1, 1):
        cw = (W - Wm) / 2.0
        if cw < 0.05:
            continue
        cu = s * (Wm / 2.0 + cw / 2.0)
        fr_s = Frame(fr_u.p(cu, 0, 0), fr.u, fr.v, fr.w)
        if side:
            _, so = opening_shape(side.get('arch', kind), sw_n, sh)
            so = [(x + (s * (ow / 2.0 + sg + sw / 2.0) - cu), y) for x, y in so]
            extrude_uv(B, fr_s, infill_poly(so, cw, H), 0.0, pj, fmat)
            sc = s * (ow / 2.0 + sg + sw / 2.0)
            fr_d = Frame(fr_u.p(sc, 0, 0), fr.u, fr.v, fr.w)
            _, so0 = opening_shape(side.get('arch', kind), sw_n, sh)
            extrude_uv(B, fr_d, so0, 0.02, 0.06, leaf)
            extrude_uv(B, fr_d, _arch_ring(side.get('arch', kind), sw_n, sh, 0.18), pj - 0.02, pj + 0.04, zb)
        else:
            box_uv(B, fr_s, -cw / 2.0, cw / 2.0, 0.0, H, 0.0, pj, fmat)
    # 2. radiating fan of carved voussoirs above the arch (alternating tones)
    if fan:
        R1 = float(fan.get('r', r + 2.0))
        R0 = r * (1.0 / math.cos(math.radians(25))) + 0.3 if kind == 'horseshoe' else r + 0.3
        cy = spring if kind != 'horseshoe' else h - r / math.cos(math.radians(25))
        n = int(fan.get('rays', 23))
        m1, m2 = fan.get('mat', 'marble'), fan.get('mat2', fmat)
        fp = pj + float(fan.get('proj', 0.1))
        for k in range(n):
            t0 = math.pi * k / n
            t1 = math.pi * (k + 1) / n
            seg = 3
            inner = [(R0 * math.cos(t0 + (t1 - t0) * q / seg), cy + R0 * math.sin(t0 + (t1 - t0) * q / seg)) for q in range(seg + 1)]
            outer = [(R1 * math.cos(t0 + (t1 - t0) * q / seg), cy + R1 * math.sin(t0 + (t1 - t0) * q / seg)) for q in range(seg + 1)]
            extrude_uv(B, fr_u, inner + list(reversed(outer)), pj - 0.02, fp, m1 if k % 2 == 0 else m2)
        ring = [(R1 * math.cos(math.pi * q / 32), cy + R1 * math.sin(math.pi * q / 32)) for q in range(33)]
        ring2 = [(x * (R1 + 0.3) / R1, cy + (y - cy) * (R1 + 0.3) / R1) for x, y in ring]
        extrude_uv(B, fr_u, ring + list(reversed(ring2)), pj - 0.02, fp + 0.04, zb)
    # 3. zellige ring round the door arch and the frame border (alfiz)
    t = float(el.get('border', 0.35))
    extrude_uv(B, fr_u, _arch_ring(kind, ow, h, t), pj - 0.02, pj + 0.06, zb)
    box_uv(B, fr_u, -W / 2 - t, -W / 2, 0.0, H + t, 0.0, pj + 0.04, zb)
    box_uv(B, fr_u, W / 2, W / 2 + t, 0.0, H + t, 0.0, pj + 0.04, zb)
    box_uv(B, fr_u, -W / 2, W / 2, H, H + t, 0.0, pj + 0.04, zb)
    # 4. the door: bronze leaf recessed behind the frame face, with a grid of studs
    extrude_uv(B, fr_u, outline, 0.02, 0.07, leaf)
    if el.get('studs', True):
        st = float(el.get('stud_step', 0.55))
        yy = 0.4
        while yy < h - 0.3:
            xx = -ow / 2.0 + st / 2.0
            while xx < ow / 2.0:
                if geo.point_in_poly(xx, yy, outline):
                    box_uv(B, fr_u, xx - 0.06, xx + 0.06, yy - 0.06, yy + 0.06, 0.07, 0.13, leaf)
                xx += st
            yy += st
        box_uv(B, fr_u, -0.04, 0.04, 0.2, spring, 0.07, 0.15, leaf)          # meeting stile
    # 5. slim columns flanking the door (green zellige shafts in Hassan II)
    for s in (-1, 1):
        c = fr_u.p(s * (ow / 2.0 + t + 0.15), 0.0, pj + 0.12)
        meshes.cylinder(B, c[0], c[1], c[2], float(el.get('col_r', 0.14)), spring, el.get('col_mat', 'zellige_green'), n=10)
    return 1


def portal(B, env, el):
    """Monumental door (bab). Placement: edge + u ('mid' | metres) | us=[...] | edges + count (evenly spaced) |
    at='entrances' (the OSM entrance nodes on part / on the cluster, from site.json infra). Parts: carved field
    in an alfiz frame, fan={r, rays, mat, mat2} radiating voussoirs over the arch, zellige ring and border,
    bronze leaf with studs, side={w, h, gap, arch} smaller side doors, slim columns."""
    n = 0
    for a, b, o, u in _portal_places(env, el):
        n += _portal_one(B, env, el, a, b, o, u)
    return n


def _one_edge(env, el):
    segs = _segments(env, dict(el, edges=el.get('edges', [el.get('edge', 0)])))
    if not segs:
        raise CKError('%s: no matching edge' % el.get('type'))
    return segs[0]


def band(B, env, el):
    """Horizontal band around edges: zellige frieze, carved stucco, marble course."""
    z = env.z(el.get('z', 3.0), el.get('part'))
    h = float(el.get('h', 1.0))
    pj = float(el.get('proj', 0.08))
    mat = el.get('mat', 'zellige_green')
    n = 0
    for a, b, o in _segments(env, el):
        L = geo.dist(a, b)
        box_uv(B, _frame(a, b, o, z), -pj, L + pj, 0.0, h, 0.0, pj, mat)
        n += 1
    return n


def cornice(B, env, el):
    """Overhanging cornice / eave with brackets (cedar corbels)."""
    z = env.z(el.get('z', 'top'), el.get('part'))
    h = float(el.get('h', 0.6))
    pj = float(el.get('proj', 0.9))
    mat = el.get('mat', 'cedar')
    br = float(el.get('brackets', 0.7))
    n = 0
    for a, b, o in _segments(env, el):
        L = geo.dist(a, b)
        fr = _frame(a, b, o, z)
        box_uv(B, fr, -pj, L + pj, 0.0, h, 0.0, pj, mat)
        if br > 0:
            k = 0.0
            while k <= L:
                box_uv(B, fr, k - 0.09, k + 0.09, -0.55, 0.0, 0.0, pj * 0.75, el.get('bracket_mat', mat))
                k += br
        n += 1
    return n


def _trunc_hip(B, ring, z, pitch, ov, h, mat, top_mat):
    """Hip roof cut flat at rise h (Moroccan hall roofs: a green-tile ring around a flat or higher centre).
    Built on the minimum rectangle + overhang; falls back to a full hip when h reaches the ridge."""
    from .arch_ops import min_rect
    mr = min_rect(ring)
    if mr is None:
        return False
    _, d, nrm, u0, u1, v0, v1 = mr
    u0, u1, v0, v1 = u0 - ov, u1 + ov, v0 - ov, v1 + ov
    inset = h / math.tan(math.radians(pitch))
    if inset * 2 >= min(u1 - u0, v1 - v0) - 0.2:
        return False

    def P(u, v, zz):
        return (d[0] * u + nrm[0] * v, d[1] * u + nrm[1] * v, zz)
    lo = [P(u0, v0, z), P(u1, v0, z), P(u1, v1, z), P(u0, v1, z)]
    hi = [P(u0 + inset, v0 + inset, z + h), P(u1 - inset, v0 + inset, z + h),
          P(u1 - inset, v1 - inset, z + h), P(u0 + inset, v1 - inset, z + h)]
    for i in range(4):
        j = (i + 1) % 4
        B.quad(lo[i], lo[j], hi[j], hi[i], mat)
    B.quad(hi[0], hi[1], hi[2], hi[3], top_mat or mat)
    B.quad(lo[0], lo[3], lo[2], lo[1], mat)
    return True


def roof(B, env, el):
    """Glazed-tile roof over a part: hip, gable, pyramid or tent (steep pyramid), with eave overhang.
    hip + "h": truncated hip, flat at rise h ("top_mat" for the flat; e.g. the ring roof of a prayer hall)."""
    part = el.get('part')
    ring = env.ring(part)
    z = env.z(el.get('z', 'top'), part)
    kind = el.get('kind', 'hip')
    mat = el.get('mat', 'tile_green_glazed')
    pitch = float(el.get('pitch', 30))
    ov = float(el.get('overhang', 0.6))
    from .arch_ops import _hip_mesh
    if kind in ('pyramid', 'tent'):
        wmin = geo.min_width(ring)
        hgt = float(el['h']) if 'h' in el else (wmin / 2.0) * math.tan(math.radians(pitch))
        big = geo.offset_ring(ring, -ov) or ring
        meshes.pyramid(B, big, z, hgt, mat)
    elif kind == 'hip' and 'h' in el and _trunc_hip(B, ring, z, pitch, ov, float(el['h']), mat,
                                                    el.get('top_mat')):
        pass
    elif kind in ('hip', 'gable'):
        _hip_mesh(B, ring, z, pitch, ov, mat, hip=(kind == 'hip'))
    elif kind == 'flat':
        meshes.prism(B, ring, z, z + float(el.get('h', 0.3)), mat, mat)
    else:
        raise CKError('roof kind %s (hip, gable, pyramid, tent, flat)' % kind)
    if el.get('eave'):
        ev = el['eave']
        for a, b, o in _segments(env, {'part': part, 'edges': 'all'}):
            L = geo.dist(a, b)
            fr = _frame(a, b, o, z - float(ev.get('h', 0.5)))
            box_uv(B, fr, -ov, L + ov, 0.0, float(ev.get('h', 0.5)), 0.0, ov, ev.get('mat', 'cedar'))
    return 1


def panels(B, env, el):
    """Decorated panels on every chosen face between two heights: framed panel + relief pattern.
    pattern: 'sebka' / 'darj_ktaf' (lozenge net of strips), 'grid' (zellige grid), 'arches' (stacked blind
    arches). Typical: the faces of a square minaret."""
    part = el.get('part')
    z0 = env.z(el.get('from', 3.0), part)
    z1 = env.z(el.get('to', 'top'), part)
    margin = float(el.get('margin', 0.18))           # fraction of face width left plain on each side
    pj = float(el.get('proj', 0.2))
    bg = el.get('bg_mat', 'zellige_green')
    fg = el.get('mat', 'stucco_carved')
    frame_mat = el.get('frame_mat', fg)
    pattern = el.get('pattern', 'sebka')
    rows = int(el.get('rows', 6))
    cols = int(el.get('cols', 3))
    sw = float(el.get('strip', 0.35))
    n = 0
    for a, b, o in _segments(env, dict(el, edges=el.get('edges', 'all'))):
        L = geo.dist(a, b)
        fr = _frame(a, b, o, z0)
        H = z1 - z0
        u0, u1 = L * margin, L * (1 - margin)
        box_uv(B, fr, u0, u1, 0.0, H, 0.0, 0.06, bg)                      # tiled panel ground
        t = float(el.get('frame', 0.45))
        for (ua, ub, va, vb) in ((u0 - t, u0, 0.0, H), (u1, u1 + t, 0.0, H), (u0 - t, u1 + t, H, H + t),
                                 (u0 - t, u1 + t, -t, 0.0)):
            box_uv(B, fr, ua, ub, va, vb, 0.0, pj + 0.05, frame_mat)
        if pattern in ('sebka', 'darj_ktaf', 'lozenge'):
            cw = (u1 - u0) / cols
            rh = H / rows
            for r in range(rows):
                for c in range(cols):
                    cx, cy = u0 + (c + 0.5) * cw, (r + 0.5) * rh
                    top, bot = (cx, cy + rh / 2), (cx, cy - rh / 2)
                    lft, rgt = (cx - cw / 2, cy), (cx + cw / 2, cy)
                    for p, q in ((bot, rgt), (rgt, top), (top, lft), (lft, bot)):
                        _strip(B, fr, p, q, sw, 0.06, pj, fg)
                    if pattern == 'darj_ktaf':        # cusped lobes at the lozenge tops
                        meshes.box_uv(B, fr, cx - sw, cx + sw, cy + rh / 2 - sw * 2, cy + rh / 2, 0.06, pj, fg)
            n += 1
        elif pattern == 'grid':
            k = 1
            while k * float(el.get('cell', 1.2)) < (u1 - u0):
                x = u0 + k * float(el.get('cell', 1.2))
                box_uv(B, fr, x - sw / 4, x + sw / 4, 0.0, H, 0.06, pj * 0.5, fg)
                k += 1
            n += 1
        elif pattern == 'arches':
            rh = H / rows
            for r in range(rows):
                _, outline = opening_shape(el.get('arch', 'horseshoe'), (u1 - u0) * 0.7, rh * 0.8)
                fr_r = Frame(fr.p((u0 + u1) / 2, r * rh + rh * 0.1, 0.0), fr.u, fr.v, fr.w)
                extrude_uv(B, fr_r, outline, -0.05, 0.02, el.get('niche_mat', 'iron'))
            n += 1
    return n


def _strip(B, fr, p, q, w, w0, w1, mat):
    d = geo.norm(geo.sub(q, p))
    nx, ny = -d[1] * w / 2, d[0] * w / 2
    shape = [(p[0] + nx, p[1] + ny), (q[0] + nx, q[1] + ny), (q[0] - nx, q[1] - ny), (p[0] - nx, p[1] - ny)]
    extrude_uv(B, fr, shape, w0, w1, mat)


def blind_arches(B, env, el):
    """Row of blind / open arches (windows, niches) along edges at a height.
    frame_shape: "rect" (alfiz rectangle round the arch, default) or "arch" (a band following the arch: the
    carved fan / rosette ring). between: true puts the arches between the positions a row with the same
    spacing uses (e.g. narrow niches between big rosettes)."""
    z = env.z(el.get('z', 2.0), el.get('part'))
    w = float(el.get('w', 1.2))
    h = float(el.get('h', 2.4))
    step = float(el.get('spacing', 3.0))
    kind = el.get('arch', 'horseshoe')
    mat = el.get('mat', 'iron')
    frame_mat = el.get('frame_mat')
    f = float(el.get('frame', 0.18))
    ring_frame = el.get('frame_shape', 'rect') == 'arch'
    between = bool(el.get('between'))
    pj = float(el.get('proj', 0.03))           # face depth; nest arches by giving the inner ones more proj
    n = 0
    ow, outline = opening_shape(kind, w, h)
    if frame_mat and ring_frame:
        _, outer = opening_shape(kind, w + 2 * f, h + f)
        fshape = list(outer) + list(reversed(outline))
    elif frame_mat:
        fshape = infill_poly(outline, ow + 2 * f, h + f)
    for a, b, o in _segments(env, el):
        L = geo.dist(a, b)
        fr = _frame(a, b, o, z)
        cnt = max(1, int((L - 1.0) / step))
        us = [(k + 1.0) * L / cnt for k in range(cnt - 1)] if between else [(k + 0.5) * L / cnt for k in range(cnt)]
        for u in us:
            fr_u = Frame(fr.p(u, 0, 0), fr.u, fr.v, fr.w)
            extrude_uv(B, fr_u, outline, pj - 0.05, pj, mat)
            if frame_mat:
                extrude_uv(B, fr_u, fshape, pj - 0.03, pj + 0.06, frame_mat)
            n += 1
    return n


def merlons(B, env, el):
    from .arch_ops import _merlon_line
    z = env.z(el.get('z', 'top'), el.get('part'))
    n = 0
    for a, b, o in _segments(env, el):
        depth = float(el.get('depth', 0.5))
        n += _merlon_line(B, a, b, z, depth, el.get('mat', 'stucco_carved'), depth / 2.0,
                          w=float(el.get('w', 0.6)), gap=float(el.get('gap', 0.5)), h=float(el.get('h', 1.0)))
    return n


def jamour(B, env, el):
    """Finial of stacked gold spheres on a rod (Moroccan minaret top)."""
    if el.get('part'):
        c = geo.centroid(env.ring(el['part']))
        z = env.z(el.get('z', 'top'), el['part'])
    else:
        c = tuple(el['at'])
        z = env.z(el.get('z', 0.0))
    radii = [float(r) for r in el.get('spheres', [1.2, 0.9, 0.6])]
    mat = el.get('mat', 'gold')
    total = sum(2.4 * r for r in radii) + float(el.get('rod', 2.0))
    meshes.cylinder(B, c[0], c[1], z, 0.12, total, mat, n=8)
    zz = z + 0.4
    for r in radii:
        meshes.blob(B, c[0], c[1], zz + r, r, r, r, mat, None, 0.0)
        zz += 2.4 * r
    return len(radii)


def fountain(B, env, el):
    from .arch_ops import fountain as _f
    x, y = el['at']
    _f(B, x, y, env.z(el.get('z', 0.0)) + 0.3, math.radians(float(el.get('ang', 0))))
    return 1


def colonnade(B, env, el):
    """Free-standing columns along a polyline (marble shafts with capitals)."""
    pts = [tuple(p) for p in el['pts']]
    step = float(el.get('spacing', 3.0))
    h = float(el.get('h', 4.0))
    r = float(el.get('r', 0.25))
    mat = el.get('mat', 'marble')
    n = 0
    for i in range(len(pts) - 1):
        for p in geo.densify([pts[i], pts[i + 1]], step):
            z = env.G.z(p[0], p[1]) if el.get('on_ground') else env.z(el.get('z0', 'ground'))
            meshes.cylinder(B, p[0], p[1], z, r, h, mat, n=10)
            meshes.box(B, p[0], p[1], z + h, r * 3, r * 3, 0.35, el.get('cap_mat', mat))
            n += 1
    return n


def primitive(B, env, el):
    t = el['type']
    mat = el.get('mat', 'stucco_carved')
    if t == 'box':
        x, y = el['at']
        meshes.box(B, x, y, env.z(el.get('z0', 0.0)), float(el['w']), float(el.get('d', el['w'])), float(el['h']), mat,
                   math.radians(float(el.get('ang', 0))), el.get('top_mat'))
    elif t == 'cylinder':
        x, y = el['at']
        meshes.cylinder(B, x, y, env.z(el.get('z0', 0.0)), float(el['r']), float(el['h']), mat, n=int(el.get('n', 16)),
                        r_top=el.get('r_top'))
    elif t == 'dome':
        x, y = el['at']
        meshes.dome(B, x, y, env.z(el.get('z0', 0.0)), float(el['r']), mat, rings=int(el.get('rings', 8)),
                    n=int(el.get('n', 24)), hfac=float(el.get('hfac', 1.0)), onion=float(el.get('onion', 0.0)))
    elif t == 'prism':
        meshes.prism(B, [tuple(p) for p in el['ring']], env.z(el.get('z0', 0.0)), env.z(el.get('z1', 3.0)), mat,
                     el.get('top_mat', mat), mat)
    elif t == 'pyramid':
        meshes.pyramid(B, [tuple(p) for p in el['ring']], env.z(el.get('z0', 0.0)), float(el['h']), mat)
    return 1


BUILDERS = {'arcade': arcade, 'portal': portal, 'band': band, 'cornice': cornice, 'roof': roof, 'panels': panels,
            'blind_arches': blind_arches, 'merlons': merlons, 'jamour': jamour, 'fountain': fountain,
            'colonnade': colonnade, 'box': primitive, 'cylinder': primitive, 'dome': primitive, 'prism': primitive,
            'pyramid': primitive}


# ------------------------------------------------------------------------------ ops
def _spec_path(ctx, sid):
    d = os.path.join(ctx.dir, 'refs', 'landmarks')
    if not os.path.isdir(d):
        os.makedirs(d)
    return os.path.join(d, '%s.json' % sid)


def landmark_spec(doc, p=None, spec=None, file=None, budget=30, live=True, force=False, **kw):
    """Build (or rebuild) one landmark from a spec dict or a saved spec file (refs/landmarks/<id>.json).
    Replaces the previous build of the same spec id. Returns element counts and any skipped elements."""
    from . import rvt
    from .mat_ops import apply_slot, _base_generic
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    if spec is None:
        if not file:
            raise CKError('give spec={...} or file="refs/landmarks/<id>.json"')
        fp = file if os.path.isabs(file) else os.path.join(ctx.dir, file)
        spec = jload(fp, None)
        if not spec:
            raise CKError('spec file not found or empty: %s' % fp)
    sid = str(spec.get('id') or spec.get('cluster') or 'landmark')
    for el in spec.get('elements', []):
        if el.get('type') not in BUILDERS:
            raise CKError('unknown element type %r (valid: %s)' % (el.get('type'), ', '.join(ELEMENT_TYPES)))
    jsave(_spec_path(ctx, sid), spec)
    env = LEnv(ctx, spec)
    layer = 'arch.landmark.%s' % sid
    S = ctx.session('landmark %s' % sid)
    ok = False
    made = {}
    skipped = []
    ids = []
    try:
        old = rvt.tagged(doc, [layer]).get(layer, [])
        if old:
            rvt.delete_ids(doc, old)
        base = None
        for slot, sp in (spec.get('materials') or {}).items():
            sp = dict(sp)
            if isinstance(sp.get('rgb'), str) and sp['rgb'].startswith('#'):
                h = sp['rgb']
                sp['rgb'] = (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))
            if sp.get('image') and not os.path.isabs(sp['image']):     # relative to the project folder
                sp['image'] = os.path.join(ctx.dir, sp['image'].replace('/', os.sep))
            base = base or _base_generic(doc, rvt)
            apply_slot(doc, rvt, slot, sp, base)
        B = Batch()
        for k, el in enumerate(spec.get('elements', [])):
            try:
                n = BUILDERS[el['type']](B, env, el)
                made[el['type']] = made.get(el['type'], 0) + (n or 0)
            except CKError as e:
                skipped.append('%d %s: %s' % (k, el.get('type'), str(e)[:100]))
            except Exception as e:
                skipped.append('%d %s: %s' % (k, el.get('type'), str(e)[:100]))
            if B.n > 5000:
                ids += rvt.ds_from_batch(doc, B, 'generic', 'CK Landmark %s' % sid, layer, 'e%d' % k,
                                         ctx.mats(list(B.m.keys())))
                B = Batch()
                S.tick()
        if not B.empty():
            ids += rvt.ds_from_batch(doc, B, 'generic', 'CK Landmark %s' % sid, layer, 'end',
                                     ctx.mats(list(B.m.keys())))
        ok = True
    finally:
        S.end(ok)
    ctx.state.setdefault('lm_specs', {})[spec.get('cluster') or sid] = 'refs/landmarks/%s.json' % sid
    if spec.get('materials'):        # mat.palette keeps these (the spec, drawn from photos, wins)
        ctx.state.setdefault('lm_mats', {}).update(spec['materials'])
    ctx.save_state()
    out = {'id': sid, 'elements': made, 'shapes': len(ids), 'spec': 'refs/landmarks/%s.json' % sid}
    if skipped:
        out['skipped'] = skipped
    return out


def _ring_angle(ring):
    from .arch_ops import min_rect
    mr = min_rect([tuple(q) for q in ring])
    return math.atan2(mr[1][1], mr[1][0]) if mr else 0.0


def _rotate(ring, ang, c=None):
    c = c or geo.centroid(ring)
    ca, sa = math.cos(ang), math.sin(ang)
    return [[round(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, 2), round(c[1] + (x - c[0]) * sa + (y - c[1]) * ca, 2)]
            for x, y in ring]


def landmark_parts(doc, p=None, spec=None, file=None, **kw):
    """Fix OSM 3D parts from what the photos/aerial show, BEFORE struct.build. spec['parts'] =
    {part_id: {"align_to": other_id | "rotate": deg | "ring": [[x,y],...], "scale": f, "top": m, "base": m,
               "roof": "flat|tile|dome", "rs": "hip|pyramid|...", "rk": slot, "wk": slot, "drop": true}}
    Heights are metres above the landmark ground. Edits site.json + plan.json; no Revit change."""
    ctx = Ctx(doc, p=p)
    if spec is None:
        fp = file if (file and os.path.isabs(file)) else os.path.join(ctx.dir, file or '')
        spec = jload(fp, None)
        if not spec:
            raise CKError('give spec={...} or file="refs/landmarks/<id>.json"')
    fixes = spec.get('parts') or {}
    if not fixes:
        return {'changed': 0, 'note': 'spec has no "parts" section'}
    site = ctx.site()
    plan = ctx.plan()
    geom = dict((b['id'], b) for b in site['buildings'])
    recs = dict((r['id'], r) for r in plan)
    done = []
    drop = set()
    for pid, fx in fixes.items():
        b, r = geom.get(pid), recs.get(pid)
        if b is None or r is None:
            raise CKError('part %s not found' % pid)
        zc = r.get('zc', r['zg'])
        if fx.get('drop'):
            drop.add(pid)
            done.append([pid, 'dropped'])
            continue
        if 'ring' in fx:
            b['outer'] = [[float(x), float(y)] for x, y in fx['ring']]
        elif 'align_to' in fx or 'rotate' in fx:
            if 'rotate' in fx:
                ang = math.radians(float(fx['rotate']))
            else:
                ref = geom.get(fx['align_to'])
                if ref is None:
                    raise CKError('align_to part %s not found' % fx['align_to'])
                d = _ring_angle(ref['outer']) - _ring_angle(b['outer'])
                ang = (d + math.pi / 4) % (math.pi / 2) - math.pi / 4      # smallest turn that aligns axes
            centre = fx.get('about') or geo.centroid(b['outer'])
            b['outer'] = _rotate(b['outer'], ang, centre)
        if 'scale' in fx:                   # e.g. 0.8: the photo shows a narrower lantern than OSM
            c = geo.centroid(b['outer'])
            s = float(fx['scale'])
            b['outer'] = [[round(c[0] + (x - c[0]) * s, 2), round(c[1] + (y - c[1]) * s, 2)] for x, y in b['outer']]
        b['outer'] = [list(q) for q in geo.ccw([tuple(q) for q in b['outer']])]
        if 'wk' in fx:                      # wall material slot (e.g. "marble"), overrides OSM building:colour
            r['wk'] = fx['wk']
        if 'base' in fx:
            r['zb'] = r['z0'] = round(zc + float(fx['base']), 2)
            r['mh'] = float(fx['base'])
        if 'top' in fx:
            r['top'] = round(zc + float(fx['top']), 2)
        for k in ('roof', 'rs', 'rk'):
            if k in fx:
                r[k] = fx[k]
        r['gfh'] = round(max(1.0, r['top'] - r.get('zb', r['zg'])), 2)
        r['a'] = round(abs(geo.area(b['outer'])), 1)
        r['c'] = [round(v, 2) for v in geo.centroid(b['outer'])]
        done.append([pid, 'fixed'])
    if drop:
        site['buildings'] = [b for b in site['buildings'] if b['id'] not in drop]
        plan = [r for r in plan if r['id'] not in drop]
    ctx.save('site.json', site)
    ctx.save('plan.json', plan)
    return {'changed': len(done), 'parts': done,
            'next': 'struct.build (parts already built? clear layers=["struct"] for a clean rebuild)'}


def landmark_info(doc, p=None, cluster=None, near=None, **kw):
    """Landmark clusters and, for one cluster, every part with heights and numbered outline edges
    (index, length, facing azimuth, midpoint, distance to the nearest street) to target spec elements."""
    ctx = Ctx(doc, p=p, need_project=True)
    plan = ctx.plan()
    groups = {}
    for r in plan:
        if r.get('lm'):
            groups.setdefault(r['lm'], []).append(r)
    if not cluster and near is not None:
        best = None
        for gid, rs in groups.items():
            d = min(geo.dist(r['c'], near) for r in rs)
            if best is None or d < best[0]:
                best = (d, gid)
        cluster = best[1] if best else None
    if not cluster:
        return {'clusters': [{'id': g, 'parts': len(rs), 'top': round(max(r['top'] for r in rs), 1),
                              'zc': rs[0].get('zc'), 'c': rs[0]['c']} for g, rs in sorted(groups.items())],
                'next': 'call again with cluster=<id>'}
    env = LEnv(ctx, {'cluster': cluster})
    parts = []
    for r in sorted(env.members, key=lambda r: -r['top']):
        ring = env.ring(r['id'])
        es = []
        for e in edges_of(ring):
            az = (math.degrees(math.atan2(e['o'][0], e['o'][1])) + 360) % 360
            es.append([e['i'], round(e['L'], 1), int(round(az)), [round(e['mid'][0], 1), round(e['mid'][1], 1)],
                       round(env.street_dist(e['mid'][0] + e['o'][0] * 2, e['mid'][1] + e['o'][1] * 2), 1)])
        tg = env.geom[r['id']].get('tags') or {}
        parts.append({'id': r['id'], 'k': r['k'], 'base': round(r.get('zb', r['zg']) - env.zc, 1),
                      'top': round(r['top'] - env.zc, 1), 'roof': r['roof'], 'rs': r.get('rs'),
                      'rk': r.get('rk'), 'area': r.get('a'), 'c': r['c'], 'name': tg.get('name'),
                      'edges [i, length, faces_azimuth, mid, street_m]': es})
    return {'cluster': cluster, 'zc': env.zc, 'parts': parts,
            'note': 'heights are metres above the landmark ground (zc); azimuth 0 = north, 90 = east'}
