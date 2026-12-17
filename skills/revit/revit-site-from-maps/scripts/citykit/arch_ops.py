# CityKit - ARCHITECTURE: facades (doors, windows, arches, grilles, shutters, plinths, pots), roofs,
# rooftop life, alley arches and landmarks (minarets, towers, ramparts, gates, domes, fountains, arcades)
import math
from .compat import CKError, Rng, hseed
from .core import Ctx
from . import geo, meshes
from .meshes import Batch, Frame, extrude_uv, opening_shape, infill_poly

ARCH_STEPS = ['arch.openings', 'arch.roofs', 'arch.details', 'arch.landmarks']


def build(doc, p=None, budget=30, live=True, force=False, steps=None, **kw):
    """Run openings -> roofs -> details -> landmarks (resumable). Call until done=true."""
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    kn = ctx.knobs()
    gate = {'arch.openings': kn['openings'], 'arch.details': kn['details'], 'arch.landmarks': kn['landmarks']}
    seq = steps or [s for s in ARCH_STEPS if gate.get(s, True)]
    rep = {'detail': '%d %s' % (kn['level'], kn['name'])}
    for st in seq:
        if ctx.done(st):
            continue
        if ctx.budget.left() < 8:
            break
        fn = {'arch.openings': openings, 'arch.roofs': roofs, 'arch.details': details,
              'arch.landmarks': landmarks}[st]
        r = fn(doc, _ctx=ctx, **kw)
        rep[st] = dict((k, v) for k, v in r.items() if k not in ('ok',))
        if not r.get('done', True):
            break
    ctx.save_state()
    left = [s for s in seq if not ctx.done(s)]
    return {'report': rep, 'done': not left, 'left': left,
            'next': 'call arch.build again' if left else 'mat.palette (then render.*)'}


def _ctx(doc, kw, p=None, budget=30, live=True, force=False):
    c = kw.pop('_ctx', None)
    if c is None:
        c = Ctx(doc, p=p, budget=budget, live=live, force=force)
        c.guard()
    return c


# ------------------------------------------------------------------------------ shared analysis
class Env(object):
    """Spatial context: building polygons + street segments + terrain."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.site = ctx.site()
        self.G = ctx.grid()
        self.st = ctx.style()
        kn = ctx.knobs()
        self.dress_n = int(self.st.get('dress_n', kn['dress_n']))
        self.extras = kn['extras']
        self.kit = kn['kit']
        self.specs = set(ctx.state.get('lm_specs', {}).keys())
        self.geom = dict((b['id'], b) for b in self.site['buildings'])
        self.bidx = geo.GridIndex(25.0)
        for b in self.site['buildings']:
            self.bidx.insert(b, geo.bbox(b['outer']))
        self.sidx = geo.GridIndex(30.0)
        for s in self.site.get('streets', []):
            pts = s['pts']
            for i in range(len(pts) - 1):
                self.sidx.insert((pts[i], pts[i + 1], s['w'], s.get('ped')), geo.bbox([pts[i], pts[i + 1]]))

    def inside_other(self, x, y, bid):
        for b in self.bidx.query_pt(x, y, 0.5):
            if b['id'] != bid and geo.point_in_poly(x, y, b['outer']):
                return True
        return False

    def street_dist(self, x, y, r=25.0):
        best = 1e9
        for (a, b, w, ped) in self.sidx.query_pt(x, y, r):
            d, _ = geo.seg_dist((x, y), a, b)
            d -= w * 0.5
            if d < best:
                best = d
        return best


def facades(env, b, rec, info):
    """Exterior edges of the outer ring with free intervals (fractions) and street distance."""
    ring = geo.ccw([tuple(p) for p in b['outer']])
    cl = [tuple(p) for p in info['cl']]
    n = len(ring)
    out = []
    for i in range(n):
        a = ring[i]
        c = ring[(i + 1) % n]
        L = geo.dist(a, c)
        if L < 1.4 or i >= len(cl):
            continue
        d = geo.norm(geo.sub(c, a))
        o = (d[1], -d[0])
        m = max(2, int(L / 0.5))
        free = []
        for k in range(m + 1):
            f = float(k) / m
            x = a[0] + (c[0] - a[0]) * f + o[0] * 0.9
            y = a[1] + (c[1] - a[1]) * f + o[1] * 0.9
            free.append(not env.inside_other(x, y, b['id']))
        iv = []
        s0 = None
        for k, fr in enumerate(free):
            if fr and s0 is None:
                s0 = k
            if (not fr or k == m) and s0 is not None:
                e0 = k if fr else k - 1
                if e0 > s0:
                    iv.append((float(s0) / m, float(e0) / m))
                s0 = None
        if not iv:
            continue
        mid = ((a[0] + c[0]) / 2 + o[0] * 1.0, (a[1] + c[1]) / 2 + o[1] * 1.0)
        out.append({'i': i, 'a': cl[i], 'b': cl[(i + 1) % len(cl)], 'L': geo.dist(cl[i], cl[(i + 1) % len(cl)]),
                    'o': o, 'iv': iv, 'sd': env.street_dist(mid[0], mid[1]), 'Lo': L})
    return out


def _frame(fc, z):
    return meshes.facade_frame(fc['a'], fc['b'], z, fc['o'])


def _pt(fc, u):
    d = geo.norm(geo.sub(fc['b'], fc['a']))
    return (fc['a'][0] + d[0] * u, fc['a'][1] + d[1] * u)


def _ground_at(env, fc, u, t):
    p = _pt(fc, u)
    return env.G.zmax_tri(p[0] + fc['o'][0] * (t / 2 + 0.4), p[1] + fc['o'][1] * (t / 2 + 0.4))


# ------------------------------------------------------------------------------ openings
def openings(doc, p=None, lods=(3, 2), **kw):
    """Cut doors/windows into the structural walls and add door leaves, frames, grilles, shutters."""
    from . import rvt
    ctx = _ctx(doc, kw, p)
    env = Env(ctx)
    st = env.st
    bld = ctx.state.get('bld', {})
    recs = [r for r in ctx.plan() if r['lod'] in lods and r['id'] in bld]
    recs.sort(key=lambda r: r['ord'])
    cur = ctx.cursor('arch.openings')
    arch = ctx.state.setdefault('arch', {})
    S = ctx.session('openings')
    ok = False
    k = cur
    n_open = 0
    B = {'door': Batch(), 'window': Batch(), 'generic': Batch()}
    try:
        while k < len(recs):
            if ctx.budget.over(0.6):
                break
            r = recs[k]
            k += 1
            b = env.geom.get(r['id'])
            info = bld.get(r['id'])
            if not b or not info or r['id'] in arch or info.get('mass'):
                continue
            if _kit_owned(env, r):   # landmark kit / a landmark spec dresses it: no generic window grid
                arch[r['id']] = {'n': 0, 'doors': [], 'wins': [], 'lm': 1}
                continue
            res = _building_openings(doc, rvt, ctx, env, st, r, b, info, B)
            arch[r['id']] = res
            n_open += res.get('n', 0)
            if sum(x.n for x in B.values()) > 6000:
                _flush(doc, rvt, ctx, B, 'arch.openings', str(k))
            S.tick()
        _flush(doc, rvt, ctx, B, 'arch.openings', 'e%d' % k)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('arch.openings', k)
    fin = k >= len(recs)
    if fin:
        ctx.mark_done('arch.openings')
    ctx.save_state()
    return {'done': fin, 'openings': n_open, 'progress': '%d/%d' % (k, len(recs))}


def _flush(doc, rvt, ctx, B, layer, key):
    for cat, batch in B.items():
        if batch.empty():
            continue
        ids = rvt.ds_from_batch(doc, batch, cat, 'CK %s' % cat.title(), layer, '%s_%s' % (cat, key),
                                ctx.mats(list(batch.m.keys())))
        ctx.remember(layer, ids)
        B[cat] = Batch()


def _building_openings(doc, rvt, ctx, env, st, r, b, info, B):
    rng = Rng(hseed('open', r['id']))
    sfx = '' if r.get('old', 1) else '_new'
    W = st['win' + sfx]
    D = st['door' + sfx]
    t = info['t']
    hero = r['lod'] >= 3 and r.get('ord', 0) < env.dress_n
    fcs = facades(env, b, r, info)
    res = {'n': 0, 'doors': [], 'wins': []}
    if not fcs:
        return res
    walls = info['w']
    wall_mat = 'earth' if r.get('k') == 'fort' else 'wall%d' % r['v']
    # ---- door on the facade closest to a street
    cand = [fc for fc in fcs if _longest(fc) >= D['w'] + 1.0]
    cand.sort(key=lambda fc: fc['sd'])
    doors_u = {}
    if r.get('mh'):          # stacked OSM part above ground: no street door
        cand = []
    if cand and r.get('k') not in ('small',) or (cand and rng.chance(0.5)):
        fc = cand[0]
        nd = 2 if (fc['L'] > 14 and not r.get('old', 1)) else 1
        for j in range(nd):
            u = _pick_u(fc, D['w'] + 0.8, rng, j, nd)
            if u is None:
                continue
            zg = _ground_at(env, fc, u, t) + 0.12
            zd = max(zg, r['z0'] + 0.3)
            if zd + D['h'] > r['top'] - 0.3:
                continue
            wall = _wall(doc, rvt, walls, fc['i'])
            if wall is None:
                continue
            kind = D.get('arch', 'flat') if hero or r.get('old', 1) else 'flat'
            ow, outline = opening_shape(kind, D['w'], D['h'])
            cw = ow + 0.06
            ch = D['h'] + 0.08
            if not _cut(doc, rvt, wall, fc, u, cw, zd, ch, r['id']):
                continue
            res['n'] += 1
            doors_u.setdefault(fc['i'], []).append((u, cw))
            res['doors'].append([fc['i'], round(u, 2), round(zd, 2), D['w'], D['h'], kind, round(zd - zg + 0.12, 2)])
            fr = _frame(fc, zd)
            fr_u = Frame((fr.p(u, 0, 0)), fr.u, fr.v, fr.w)
            # spandrel infill (makes the rectangular cut read as an arch)
            if kind != 'flat' or abs(cw - D['w']) > 1e-3:
                extrude_uv(B['generic'], fr_u, infill_poly(outline, cw, ch), -t / 2, t / 2, wall_mat)
            # door leaf
            lw = t / 2 - min(0.22, t * 0.45)
            extrude_uv(B['door'], fr_u, outline, lw - 0.06, lw, 'door')
            if hero:
                f = D.get('frame', 0.0)
                if f > 0.01:
                    _, outer = opening_shape(kind, D['w'] + 2 * f, D['h'] + f)
                    band = outer + list(reversed(outline))
                    extrude_uv(B['door'], fr_u, band, t / 2, t / 2 + 0.025, 'door_frame')
                _door_steps(B['generic'], env, fc, u, t, zd, D, fr_u)
    # ---- windows
    for fc in fcs:
        if r['lod'] < 3 and fc['sd'] > 8.0 and not rng.chance(0.25):
            continue
        wall = None
        zb = r.get('zb', r['zg'])
        for fl in range(r['L']):
            zf = zb + (0.0 if fl == 0 else r['gfh'] + (fl - 1) * r['fh'])
            zn = zb + r['gfh'] + fl * r['fh'] if fl < r['L'] - 1 else r['top']
            if fl == 0 and not rng.chance(W['gf']):
                continue
            ww, wh = W['w'], W['h']
            zs = zf + W['sill']
            if zs + wh > zn - 0.25:
                wh = zn - 0.25 - zs
                if wh < 0.4:
                    continue
            us = _window_us(fc, W['spacing'], ww, rng)
            for u in us:
                if any(abs(u - du) < (dw / 2 + ww / 2 + 0.45) for du, dw in doors_u.get(fc['i'], [])) and fl == 0:
                    continue
                if fl > 0 and rng.random() > float(W.get('keep', 0.78)):
                    continue
                if zs < _ground_at(env, fc, u, t) + 0.6:
                    continue
                if wall is None:
                    wall = _wall(doc, rvt, walls, fc['i'])
                    if wall is None:
                        break
                kind = W.get('arch', 'flat')
                ow, outline = opening_shape(kind, ww, wh)
                cw = ow + (0.06 if kind != 'flat' else 0.0)
                ch = wh + (0.08 if kind != 'flat' else 0.0)
                if not _cut(doc, rvt, wall, fc, u, cw, zs, ch, r['id']):
                    continue
                res['n'] += 1
                res['wins'].append([fc['i'], round(u, 2), round(zs, 2), ww, round(wh, 2)])
                fr = _frame(fc, zs)
                fr_u = Frame(fr.p(u, 0, 0), fr.u, fr.v, fr.w)
                if kind != 'flat':
                    extrude_uv(B['generic'], fr_u, infill_poly(outline, cw, ch), -t / 2, t / 2, wall_mat)
                gw = t / 2 - min(0.12, t * 0.3)
                extrude_uv(B['window'], fr_u, outline, gw - 0.01, gw, 'glass', caps=True)
                if hero:
                    _window_dress(B['window'], fr_u, W, ww, wh, t, rng)
    return res


def _longest(fc):
    return max((b - a) for a, b in fc['iv']) * fc['L']


def _pick_u(fc, need, rng, j=0, nd=1):
    L = fc['L']
    best = None
    for a, b in fc['iv']:
        ua, ub = a * L + 0.6, b * L - 0.6
        if ub - ua < need:
            continue
        if best is None or ub - ua > best[1] - best[0]:
            best = (ua, ub)
    if best is None:
        return None
    ua, ub = best
    span = ub - ua - need
    if nd > 1:
        return ua + need / 2 + span * (0.15 + 0.7 * j / (nd - 1))
    return ua + need / 2 + span * rng.uniform(0.25, 0.75)


def _window_us(fc, spacing, ww, rng):
    out = []
    L = fc['L']
    for a, b in fc['iv']:
        ua, ub = a * L + 0.55 + ww / 2, b * L - 0.55 - ww / 2
        if ub < ua:
            continue
        span = ub - ua
        n = int(span / spacing) + 1
        if span < 0.3 and n == 1:
            out.append((ua + ub) / 2)
            continue
        for k in range(n):
            u = ua + (span * (k + 0.5) / n if n > 1 else span / 2)
            out.append(u + rng.uniform(-0.15, 0.15))
    return out


def _wall(doc, rvt, walls, i):
    if i >= len(walls) or walls[i] is None:
        return None
    try:
        return doc.GetElement(rvt.mkid(walls[i]))
    except Exception:
        return None


def _cut(doc, rvt, wall, fc, u, w, z, h, bid):
    p0 = _pt(fc, u - w / 2)
    p1 = _pt(fc, u + w / 2)
    try:
        op = rvt.make_opening(doc, wall, p0, p1, z, z + h)
        rvt.tag(op, 'arch.openings', bid)
        return True
    except Exception:
        return False


def _door_steps(B, env, fc, u, t, zd, D, fr):
    n = int(D.get('steps', 0))
    zt = _ground_at(env, fc, u, t)
    drop = zd - zt
    if n <= 0 or drop < 0.1:
        return
    k = min(n + 2, int(round(drop / 0.17)))
    if k < 1:
        return
    rise = drop / k
    wd = D['w'] + 0.5
    for i in range(k):
        top = -rise * (i + 1)
        w0 = t / 2 + 0.32 * i
        shape = [(-wd / 2, -drop - 0.25), (wd / 2, -drop - 0.25), (wd / 2, top), (-wd / 2, top)]
        extrude_uv(B, fr, shape, w0, w0 + 0.32, 'steps', side_mat='riser')


def _window_dress(Bw, fr, W, ww, wh, t, rng):
    box = meshes.box_uv
    f = W.get('frame', 0.1)
    w1 = t / 2
    if f > 0.01:
        box(Bw, fr, -ww / 2 - f, -ww / 2, -f, wh + f, w1, w1 + 0.02, 'win_frame')
        box(Bw, fr, ww / 2, ww / 2 + f, -f, wh + f, w1, w1 + 0.02, 'win_frame')
        box(Bw, fr, -ww / 2, ww / 2, wh, wh + f, w1, w1 + 0.02, 'win_frame')
    box(Bw, fr, -ww / 2 - 0.08, ww / 2 + 0.08, -0.07, 0.0, w1 - 0.04, w1 + 0.07, 'trim')
    if rng.random() < W.get('grille', 0.0):
        nb = max(2, int(ww / 0.14))
        step = (ww - 0.08) / max(1, nb - 1)
        for i in range(nb):
            x = -ww / 2 + 0.04 + step * i
            box(Bw, fr, x - 0.011, x + 0.011, -0.02, wh + 0.02, w1 + 0.05, w1 + 0.072, 'iron')
        for zz in (wh * 0.33, wh * 0.66):
            box(Bw, fr, -ww / 2, ww / 2, zz - 0.012, zz + 0.012, w1 + 0.045, w1 + 0.077, 'iron')
    if rng.random() < W.get('shutter', 0.0):
        sw = ww / 2
        box(Bw, fr, -ww / 2 - 0.03 - sw, -ww / 2 - 0.03, 0.0, wh, w1 + 0.005, w1 + 0.035, 'shutter')
        box(Bw, fr, ww / 2 + 0.03, ww / 2 + 0.03 + sw, 0.0, wh, w1 + 0.005, w1 + 0.035, 'shutter')


# ------------------------------------------------------------------------------ roofs
def roofs(doc, p=None, lods=(3, 2), **kw):
    """Tile roofs (native FootPrintRoof with hip fallback), domes; flat terraces keep their parapets."""
    from . import rvt
    ctx = _ctx(doc, kw, p)
    env = Env(ctx)
    st = env.st
    bld = ctx.state.get('bld', {})
    recs = [r for r in ctx.plan() if r['lod'] in lods and r['id'] in bld and r['roof'] != 'flat']
    recs.sort(key=lambda r: r['ord'])
    cur = ctx.cursor('arch.roofs')
    S = ctx.session('roofs')
    ok = False
    k = cur
    nat = fb = 0
    native_fail = 0
    why = None
    B = Batch()
    try:
        lvl = rvt.level0(doc)
        rtypes = {}
        while k < len(recs):
            if ctx.budget.over(0.6):
                break
            r = recs[k]
            k += 1
            b = env.geom.get(r['id'])
            if not b:
                continue
            ring = geo.ccw([tuple(q) for q in b['outer']])
            rs = r.get('rs') or ('dome' if r['roof'] == 'dome' else 'hip')
            mk = r.get('rk') or ('roof_tile_green' if r['roof'] == 'tile_green' else
                                 ('dome' if r['roof'] == 'dome' else 'roof_tile'))
            slope = min(float(st.get('tile_slope', 25)), float(st.get('max_slope', 60)))
            wmin = geo.min_width(ring)
            if r.get('rh') and wmin > 0.5:      # OSM roof:height fixes the pitch
                slope = math.degrees(math.atan(r['rh'] / (wmin / 2.0)))
            if rs in ('dome', 'onion'):
                c = geo.centroid(ring)
                rad = max(0.6, min(0.5 * wmin, 40.0)) if r.get('rs') else max(1.2, min(6.0, 0.42 * wmin * 1.6))
                meshes.cylinder(B, c[0], c[1], r['top'], rad * 1.05, 0.5, mk, n=24)
                meshes.dome(B, c[0], c[1], r['top'] + 0.5, rad, mk, rings=8, n=24,
                            onion=0.35 if rs == 'onion' else 0.0)
                fb += 1
                continue
            if rs == 'pyramid':
                h = r.get('rh') or max(0.5, (wmin / 2.0) * math.tan(math.radians(max(slope, 35))))
                meshes.pyramid(B, ring, r['top'], h, mk)
                fb += 1
                continue
            if rs == 'gable':
                _hip_mesh(B, ring, r['top'], slope, st.get('overhang', 0.3), mk, hip=False)
                fb += 1
                continue
            done = False
            if len(ring) <= 16 and native_fail < 3 and not mk.startswith('osmc_'):
                try:
                    if mk not in rtypes:
                        rtypes[mk] = rvt.roof_type(doc, 'CK Roof %s' % ('Green Tile' if 'green' in mk else 'Tile'),
                                                   0.18, ctx.mat(mk))
                    if rtypes[mk] is not None:
                        rf = rvt.footprint_roof(doc, ring, lvl, rtypes[mk], r['top'], slope,
                                                st.get('overhang', 0.3))
                        rvt.tag(rf, 'arch.roofs', r['id'])
                        ctx.remember('arch.roofs', [rf.Id])
                        nat += 1
                        native_fail = 0
                        done = True
                except Exception as e:
                    native_fail += 1
                    why = str(e)[:80]
                    done = False
            if not done:
                _hip_mesh(B, ring, r['top'], slope, st.get('overhang', 0.3), mk)
                fb += 1
            S.tick()
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'roof', 'CK Roofs', 'arch.roofs', 'mesh%d' % cur,
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('arch.roofs', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('arch.roofs', k)
    fin = k >= len(recs)
    if fin:
        ctx.mark_done('arch.roofs')
    ctx.save_state()
    out = {'done': fin, 'native': nat, 'mesh': fb, 'progress': '%d/%d' % (k, len(recs))}
    if why and not nat:
        out['note'] = 'native roofs unavailable here (%s) - mesh roofs used' % why
    return out


def min_rect(ring):
    """Minimum-area oriented rectangle (rotating calipers over edge directions)."""
    best = None
    n = len(ring)
    for i in range(n):
        d = geo.norm(geo.sub(ring[(i + 1) % n], ring[i]))
        if d == (0.0, 0.0):
            continue
        nrm = (-d[1], d[0])
        us = [p[0] * d[0] + p[1] * d[1] for p in ring]
        vs = [p[0] * nrm[0] + p[1] * nrm[1] for p in ring]
        a = (max(us) - min(us)) * (max(vs) - min(vs))
        if best is None or a < best[0]:
            best = (a, d, nrm, min(us), max(us), min(vs), max(vs))
    return best


def _hip_mesh(B, ring, z, slope_deg, ov, mat, hip=True):
    """Hip roof over the minimum rectangle (hip=False: gable, ridge over the full length)."""
    mr = min_rect(ring)
    if mr is None:
        return
    _, d, nrm, u0, u1, v0, v1 = mr
    u0 -= ov
    u1 += ov
    v0 -= ov
    v1 += ov
    if (u1 - u0) < (v1 - v0):
        d, nrm, u0, u1, v0, v1 = nrm, (-d[0], -d[1]), v0, v1, -u1, -u0
    W = v1 - v0
    h = (W / 2.0) * math.tan(math.radians(slope_deg))
    vm = (v0 + v1) / 2

    def P(u, v, zz):
        return (d[0] * u + nrm[0] * v, d[1] * u + nrm[1] * v, zz)
    zr = z + h
    a, b2, c, e = P(u0, v0, z), P(u1, v0, z), P(u1, v1, z), P(u0, v1, z)
    r0 = P(u0 + W / 2, vm, zr) if hip else P(u0, vm, zr)
    r1 = P(u1 - W / 2, vm, zr) if hip else P(u1, vm, zr)
    B.quad(a, b2, r1, r0, mat)
    B.quad(c, e, r0, r1, mat)
    B.tri(b2, c, r1, mat)
    B.tri(e, a, r0, mat)
    B.quad(a, e, c, b2, mat)


# ------------------------------------------------------------------------------ details
def details(doc, p=None, **kw):
    """Plinth bands, flower pots, lamps, rooftop cabins/tanks/dishes, merlons, alley arches."""
    from . import rvt
    ctx = _ctx(doc, kw, p)
    env = Env(ctx)
    st = env.st
    det = st.get('det', {})
    bld = ctx.state.get('bld', {})
    arch = ctx.state.get('arch', {})
    recs = [r for r in ctx.plan() if r['lod'] >= 3 and r['id'] in bld]
    recs.sort(key=lambda r: r['ord'])
    cur = ctx.cursor('arch.details')
    S = ctx.session('details')
    ok = False
    k = cur
    B = Batch()
    cnt = {'plinth': 0, 'pots': 0, 'cabins': 0, 'tanks': 0, 'merlons': 0, 'arches': 0, 'lamps': 0}
    try:
        while k < len(recs):
            if ctx.budget.over(0.6):
                break
            r = recs[k]
            k += 1
            b = env.geom.get(r['id'])
            info = bld.get(r['id'])
            if not b or not info or info.get('mass'):
                continue
            _building_details(env, st, det, r, b, info, arch.get(r['id'], {}), B, cnt)
            if B.n > 6000:
                ids = rvt.ds_from_batch(doc, B, 'generic', 'CK Details', 'arch.details', str(k),
                                        ctx.mats(list(B.m.keys())))
                ctx.remember('arch.details', ids)
                B = Batch()
                S.tick()
        fin = k >= len(recs)
        if fin and det.get('alley_arch', 0) > 0 and not ctx.done('arch.alleys'):
            cnt['arches'] = _alley_arches(env, det, B, ctx)
            ctx.mark_done('arch.alleys')
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'generic', 'CK Details', 'arch.details', 'e%d' % k,
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('arch.details', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('arch.details', k)
    if fin:
        ctx.mark_done('arch.details')
    ctx.save_state()
    out = {'done': fin, 'progress': '%d/%d' % (k, len(recs))}
    out.update(cnt)
    return out


def _kit_owned(env, r):
    """Landmarks mapped in 3D (OSM parts), landmarks with a saved spec, and every landmark from detail 4
    are dressed by the landmark kit; plain landmark outlines at detail <= 3 keep generic doors/windows."""
    if not r.get('lm'):
        return False
    return bool(r.get('lm3d') or env.kit or r['lm'] in env.specs)


def _building_details(env, st, det, r, b, info, ar, B, cnt):
    if _kit_owned(env, r):
        return
    rng = Rng(hseed('det', r['id']))
    t = info['t']
    fcs = facades(env, b, r, info)
    doors = ar.get('doors', [])
    wins = ar.get('wins', [])
    if env.extras:
        _facade_extras(env, st, det, r, fcs, wins, t, rng, B, cnt)
    # plinth band following the ground
    if det.get('plinth', 0) and rng.chance(det['plinth']) and r.get('old', 1):
        hb = rng.uniform(0.9, 1.35)
        for fc in fcs:
            holes = [(d[1], d[3] + 0.5) for d in doors if d[0] == fc['i']]
            holes += [(w[1], w[3] + 0.3) for w in wins if w[0] == fc['i'] and w[2] - r['zg'] < hb + 1.0]
            for (ua, ub) in _intervals(fc, holes):
                if ub - ua < 0.4:
                    continue
                m = max(1, int((ub - ua) / 1.0))
                top = []
                bot = []
                for s in range(m + 1):
                    u = ua + (ub - ua) * s / m
                    zg = _ground_at(env, fc, u, t)
                    top.append((u, zg + hb))
                    bot.append((u, zg - 0.35))
                fr = _frame(fc, 0.0)
                extrude_uv(B, fr, bot + list(reversed(top)), t / 2, t / 2 + 0.012, 'plinth')
                cnt['plinth'] += 1
    # flower pots and lamps around doors
    for d in doors:
        fi, u, zd, dw, dh, kind = d[0], d[1], d[2], d[3], d[4], d[5]
        fc = next((f for f in fcs if f['i'] == fi), None)
        if fc is None:
            continue
        fr = _frame(fc, zd)
        if det.get('pots', 0) and rng.chance(det['pots']):
            npots = rng.randint(3, 8)
            for _ in range(npots * 3):
                if npots <= 0:
                    break
                du = rng.uniform(-1.7, 1.7)
                dv = rng.uniform(0.9, 2.7)
                if abs(du) < dw / 2 + 0.3 and dv < dh + 0.3:
                    continue
                if u + du < 0.3 or u + du > fc['L'] - 0.3:
                    continue
                pc = fr.p(u + du, dv, t / 2 + 0.15)
                pm = 'pot%d' % rng.randint(1, 4)
                meshes.cylinder(B, pc[0], pc[1], pc[2], 0.085, 0.17, pm, n=7, r_top=0.12)
                meshes.blob(B, pc[0], pc[1], pc[2] + 0.24, 0.15, 0.15, 0.12,
                            'leaf%d' % rng.randint(1, 2), rng, 0.25)
                br = fr.p(u + du, dv - 0.03, t / 2)
                meshes.box(B, (br[0] + pc[0]) / 2, (br[1] + pc[1]) / 2, br[2] - 0.03, 0.04, 0.04, 0.03, 'iron')
                npots -= 1
                cnt['pots'] += 1
        if det.get('lamps', 0) and rng.chance(det['lamps']):
            lp = fr.p(u + dw / 2 + 0.45, dh + 0.25, t / 2 + 0.12)
            meshes.box(B, lp[0], lp[1], lp[2], 0.16, 0.16, 0.26, 'lamp')
            meshes.pyramid(B, meshes.rect(lp[0], lp[1], 0.22, 0.22), lp[2] + 0.26, 0.1, 'iron')
            cnt['lamps'] += 1
    # rooftop life on flat roofs
    if r['roof'] == 'flat':
        cl = [tuple(q) for q in info['cl']]
        inner = geo.offset_ring(geo.ccw(cl), t / 2 + 0.1)
        if inner and abs(geo.area(inner)) > 12:
            z = r['top']
            if det.get('cabin', 0) and rng.chance(det['cabin']):
                c = _corner_box(inner, 2.2, 2.0, rng)
                if c:
                    meshes.prism(B, c, z, z + 2.3, 'wall%d' % r['v'], 'roof_flat')
                    cnt['cabins'] += 1
            if det.get('tank', 0) and rng.chance(det['tank']):
                c = geo.centroid(inner)
                meshes.cylinder(B, c[0] + rng.uniform(-1, 1), c[1] + rng.uniform(-1, 1), z, 0.45, 1.0, 'metal', n=10)
                cnt['tanks'] += 1
            if det.get('dish', 0) and rng.chance(det['dish']):
                c = inner[rng.randint(0, len(inner) - 1)]
                meshes.cylinder(B, c[0], c[1], z + r['par'] - 0.2, 0.02, 0.5, 'metal', n=4)
                meshes.cylinder(B, c[0], c[1], z + r['par'] + 0.3, 0.38, 0.12, 'trim', n=10, r_top=0.05)
            if det.get('merlons', 0) and rng.chance(det['merlons']):
                cnt['merlons'] += _merlons(B, [tuple(q) for q in b['outer']], z + r['par'], t,
                                           'earth' if r.get('k') == 'fort' else 'wall%d' % r['v'])


def _facade_extras(env, st, det, r, fcs, wins, t, rng, B, cnt):
    """Detail 4+: string courses at every floor line + top cornice (Art Deco bands) and balconies with
    iron railings on street facades (one decision per facade and floor, so balconies read as rows)."""
    box = meshes.box_uv
    zb = r.get('zb', r['zg'])
    sfx = '' if r.get('old', 1) else '_new'
    sill = float(st.get('win' + sfx, {}).get('sill', 0.9))
    if det.get('bands', 0) and r['L'] >= 2 and rng.chance(det['bands']):
        for fc in fcs:
            for (ua, ub) in _intervals(fc, []):
                if ub - ua < 0.8:
                    continue
                for i in range(1, r['L']):
                    zf = zb + r['gfh'] + (i - 1) * r['fh']
                    box(B, _frame(fc, zf), ua, ub, -0.12, 0.14, t / 2, t / 2 + 0.06, 'trim')
                if r['roof'] == 'flat':
                    zc = r['top'] - 0.1
                    box(B, _frame(fc, zc), ua - 0.1, ub + 0.1, -0.25, 0.2, t / 2, t / 2 + 0.18, 'trim')
                cnt['bands'] = cnt.get('bands', 0) + 1
    if det.get('balcony', 0) and wins:
        for fc in fcs:
            if fc['sd'] > 7.0:
                continue
            rows = {}
            for w in wins:
                if w[0] == fc['i'] and w[2] - zb > 2.5:
                    rows.setdefault(int(round((w[2] - zb) / 0.5)), []).append(w)
            for key in sorted(rows):
                if not rng.chance(det['balcony']):
                    continue
                for w in rows[key]:
                    u, zs, ww = w[1], w[2], w[3]
                    zf = zs - sill
                    fr = _frame(fc, zf)
                    u0, u1 = u - ww / 2 - 0.35, u + ww / 2 + 0.35
                    box(B, fr, u0, u1, -0.16, 0.0, t / 2, t / 2 + 0.95, 'balcony')
                    box(B, fr, u0, u1, 1.0, 1.05, t / 2 + 0.9, t / 2 + 0.95, 'railing')
                    box(B, fr, u0, u1, 0.08, 0.12, t / 2 + 0.9, t / 2 + 0.95, 'railing')
                    for side in (u0, u1 - 0.04):
                        box(B, fr, side, side + 0.04, 0.0, 1.0, t / 2 + 0.05, t / 2 + 0.95, 'railing')
                    nb = max(2, int((u1 - u0) / 0.14))
                    for k in range(1, nb):
                        x = u0 + (u1 - u0) * k / nb
                        box(B, fr, x - 0.008, x + 0.008, 0.12, 1.0, t / 2 + 0.915, t / 2 + 0.935, 'railing')
                    cnt['balconies'] = cnt.get('balconies', 0) + 1


def _intervals(fc, holes):
    L = fc['L']
    iv = [(a * L + 0.05, b * L - 0.05) for a, b in fc['iv']]
    for (u, w) in holes:
        lo, hi = u - w / 2, u + w / 2
        nxt = []
        for a, b in iv:
            if hi <= a or lo >= b:
                nxt.append((a, b))
                continue
            if lo > a:
                nxt.append((a, lo))
            if hi < b:
                nxt.append((hi, b))
        iv = nxt
    return iv


def _corner_box(ring, w, d, rng):
    n = len(ring)
    i = rng.randint(0, n - 1)
    a = ring[i]
    b = ring[(i + 1) % n]
    if geo.dist(a, b) < w + 0.2:
        return None
    u = geo.norm(geo.sub(b, a))
    v = geo.perp_left(u)
    pts = [a, (a[0] + u[0] * w, a[1] + u[1] * w), (a[0] + u[0] * w + v[0] * d, a[1] + u[1] * w + v[1] * d),
           (a[0] + v[0] * d, a[1] + v[1] * d)]
    for q in pts:
        if not geo.point_in_poly(q[0], q[1], ring):
            return None
    return pts


def _merlon_line(B, a, b, z, depth, mat, inward, w=0.42, gap=0.42, h=0.55):
    """Stepped merlons along segment a->b, centred `inward` metres to the left of the line."""
    L = geo.dist(a, b)
    if L < w + 0.2:
        return 0
    d = geo.norm(geo.sub(b, a))
    o = geo.perp_left(d)
    ang = math.atan2(d[1], d[0])
    m = int((L - 0.2) / (w + gap))
    cnt = 0
    for k in range(m):
        s = 0.1 + gap / 2 + k * (w + gap)
        c = (a[0] + d[0] * (s + w / 2) + o[0] * inward, a[1] + d[1] * (s + w / 2) + o[1] * inward)
        meshes.box(B, c[0], c[1], z, w, depth, h, mat, ang)
        meshes.box(B, c[0], c[1], z + h, w * 0.55, depth * 0.9, h * 0.45, mat, ang)
        cnt += 1
    return cnt


def _merlons(B, ring, z, t, mat, w=0.42, gap=0.42, h=0.55):
    ring = geo.ccw(ring)
    cnt = 0
    n = len(ring)
    for i in range(n):
        cnt += _merlon_line(B, ring[i], ring[(i + 1) % n], z, t, mat, t / 2, w, gap, h)
    return cnt


def _alley_arches(env, det, B, ctx):
    """Arches (and covered passages) spanning narrow pedestrian alleys between facing houses."""
    plan = dict((r['id'], r) for r in ctx.plan())
    focus = ctx.cfg.get('focus') or [0, 0]
    hero_r = max([r['d'] for r in plan.values() if r['lod'] >= 3] or [0])
    made = 0
    placed = []
    for s in env.site.get('streets', []):
        if not s.get('ped'):
            continue
        pts = [tuple(q) for q in s['pts']]
        for q in geo.densify(pts, 6.0)[1:-1]:
            if geo.dist(q, focus) > hero_r:
                continue
            if any(geo.dist(q, o) < 22 for o in placed):
                continue
            rng = Rng(hseed('alley', round(q[0], 1), round(q[1], 1)))
            if not rng.chance(det['alley_arch'] * 0.5):
                continue
            j = min(range(len(pts) - 1), key=lambda i: geo.seg_dist(q, pts[i], pts[i + 1])[0])
            d = geo.norm(geo.sub(pts[j + 1], pts[j]))
            n = geo.perp_left(d)
            hl = _hit(env, q, n, 4.0)
            hr = _hit(env, q, (-n[0], -n[1]), 4.0)
            if hl is None or hr is None:
                continue
            (dl, bl), (dr, br) = hl, hr
            span = dl + dr
            if span < 1.4 or span > 4.5:
                continue
            rl = plan.get(bl['id'])
            if rl is None:
                continue
            zq = env.G.zmax_tri(q[0], q[1])
            spring = zq + rng.uniform(2.6, 3.2)
            top = zq + rng.uniform(4.0, 5.5)
            covered = rng.chance(0.35)
            if covered:
                top = min(rl['top'], (plan.get(br['id']) or rl)['top'])
                if top < spring + 1.2:
                    top = spring + 1.6
            mid = ((q[0] + n[0] * (dl - dr) / 2), (q[1] + n[1] * (dl - dr) / 2))
            o = (mid[0] - n[0] * (span / 2), mid[1] - n[1] * (span / 2))
            fr = Frame((o[0], o[1], zq - 0.3), (n[0], n[1], 0.0), (0.0, 0.0, 1.0), (d[0], d[1], 0.0))
            ow, outline = opening_shape('round', span, spring - zq + span / 2 + 0.3)
            arc = [(x + span / 2, y) for x, y in outline[1:-1]]
            shape = arc + [(span, top - zq + 0.3), (0.0, top - zq + 0.3)]
            depth = 0.6 if not covered else rng.uniform(2.0, 4.0)
            extrude_uv(B, fr, shape, -depth / 2, depth / 2, 'wall%d' % rl['v'])
            placed.append(q)
            made += 1
    return made


def _hit(env, p, dirv, maxd):
    best = None
    for b in env.bidx.query_pt(p[0] + dirv[0] * maxd / 2, p[1] + dirv[1] * maxd / 2, maxd):
        ring = b['outer']
        n = len(ring)
        for i in range(n):
            a = ring[i]
            c = ring[(i + 1) % n]
            hit = _ray_seg(p, dirv, a, c)
            if hit is not None and hit <= maxd and (best is None or hit < best[0]):
                best = (hit, b)
    return best


def _ray_seg(p, d, a, b):
    ex, ey = b[0] - a[0], b[1] - a[1]
    den = d[0] * ey - d[1] * ex
    if abs(den) < 1e-9:
        return None
    t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / den
    s = ((a[0] - p[0]) * d[1] - (a[1] - p[1]) * d[0]) / den
    if t >= 0 and 0 <= s <= 1:
        return t
    return None


# ------------------------------------------------------------------------------ landmarks
def landmarks(doc, p=None, auto=True, items=None, **kw):
    """Auto landmarks from OSM (minarets for mosques, towers/merlons for forts, ramparts, gates)
    plus explicit items: [{kind, at, ...}] (see landmark())."""
    from . import rvt
    ctx = _ctx(doc, kw, p)
    env = Env(ctx)
    st = env.st
    plan = dict((r['id'], r) for r in ctx.plan())
    B = Batch()
    made = []
    S = ctx.session('landmarks')
    ok = False
    try:
        if auto:
            mo = st.get('mosque', {})
            towers = [q for q in env.site.get('pois', []) if q.get('tags', {}).get('man_made') in ('tower', 'minaret')
                      or q.get('tags', {}).get('tower:type') == 'minaret']
            # clusters whose OSM parts already model a tall tower keep the real one (no generic minaret)
            tall = set(r['lm'] for r in plan.values() if r.get('lm') and (r['top'] - r['zg']) >= 25.0
                       and r.get('a', 0) < 2500)
            done_lm = set()
            for r in plan.values():
                if r['k'] != 'mosque' or r['lod'] < 2:
                    continue
                if r.get('lm') in tall or r.get('lm') in done_lm:
                    continue
                if r.get('lm'):
                    done_lm.add(r['lm'])
                b = env.geom.get(r['id'])
                ring = geo.ccw([tuple(q) for q in b['outer']])
                c = geo.centroid(ring)
                pos = None
                for tw in towers:
                    if geo.dist(tw['p'], c) < 35:
                        pos = tuple(tw['p'])
                        break
                ang = _edge_angle(ring)
                if pos is None:
                    pos = _minaret_corner(env, ring, mo.get('minaret_w', 3.6))
                hgt = mo.get('minaret_h', 22.0) * (0.75 if r['a'] < 150 else 1.0)
                minaret(B, pos[0], pos[1], env.G.z(pos[0], pos[1]) - 0.3, mo.get('minaret_w', 3.6), hgt,
                        mo.get('minaret', 'square'), ang)
                made.append(['minaret', r['id']])
            for r in plan.values():
                if r['k'] == 'fort' and r['lod'] >= 2:
                    b = env.geom.get(r['id'])
                    ring = geo.ccw([tuple(q) for q in b['outer']])
                    _merlons(B, ring, r['top'] + r['par'], max(0.5, r['t']), 'earth')
                    for v in _convex_corners(ring)[:6]:
                        tower(B, v[0], v[1], env.G.z(v[0], v[1]) - 0.5, 3.6, 3.6, r['top'] + 3.5 -
                              env.G.z(v[0], v[1]) + 0.5, 'earth', _edge_angle(ring))
                    made.append(['fort', r['id']])
            for wl in env.site.get('walls', []):
                rampart(B, env, [tuple(q) for q in wl['pts']])
                made.append(['rampart', wl['id']])
            for q in env.site.get('pois', []):
                if q.get('tags', {}).get('historic') == 'city_gate':
                    ang = _street_angle(env, q['p'])
                    gate(B, q['p'][0], q['p'][1], env.G.z(q['p'][0], q['p'][1]), ang)
                    made.append(['gate', q['id']])
        for it in (items or []):
            made.append(_item(B, env, ctx, it))
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'generic', 'CK Landmarks', 'arch.landmarks', str(len(made)),
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('arch.landmarks', ids)
        ok = True
    finally:
        S.end(ok)
    if auto:
        ctx.mark_done('arch.landmarks')
    ctx.save_state()
    return {'done': True, 'made': made[:30], 'n': len(made)}


def landmark(doc, p=None, kind='minaret', at=None, **kw):
    """Single landmark: kind = minaret|tower|rampart|gate|dome|fountain|arcade|kasbah; `at` = [x,y] local m,
    {'ll':[lat,lon]}, {'b': building_id} or {'poi': 'name'}; extra params per kind (h, w, shape, mat, ang, pts)."""
    item = dict(kw)
    item.update({'kind': kind, 'at': at})
    for k in ('budget', 'live', 'force'):
        item.pop(k, None)
    return landmarks(doc, p=p, auto=False, items=[item], budget=kw.get('budget', 40), live=kw.get('live', True),
                     force=kw.get('force', False))


def _resolve_at(env, ctx, at):
    if at is None:
        return tuple(ctx.cfg.get('focus') or (0.0, 0.0)), None
    if isinstance(at, dict):
        if 'll' in at:
            return geo.LocalProj(ctx.cfg['lat'], ctx.cfg['lon']).xy(at['ll'][0], at['ll'][1]), None
        if 'b' in at:
            b = env.geom.get(at['b'])
            if b is None:
                raise CKError('building %s not found' % at['b'])
            return geo.centroid(b['outer']), b
        if 'poi' in at:
            key = str(at['poi']).lower()
            for q in env.site.get('pois', []):
                tg = q.get('tags', {})
                nm = ' '.join(str(tg.get(k, '')) for k in ('name', 'name:en', 'name:fr')).lower()
                if key in nm:
                    return tuple(q['p']), env.geom.get(q.get('b')) if q.get('b') else None
            raise CKError('poi "%s" not found (use op info)' % at['poi'])
    return (float(at[0]), float(at[1])), None


def _item(B, env, ctx, it):
    kind = it.get('kind', 'minaret')
    (x, y), b = _resolve_at(env, ctx, it.get('at'))
    z = float(it['z']) if 'z' in it else env.G.z(x, y) - 0.3
    ang = math.radians(float(it['ang'])) if 'ang' in it else (_edge_angle(b['outer']) if b else 0.0)
    mat = it.get('mat')
    if kind == 'minaret':
        minaret(B, x, y, z, float(it.get('w', 3.6)), float(it.get('h', 22)), it.get('shape', 'square'), ang,
                mat or 'wall7', it.get('accent', 'ochre'))
    elif kind == 'tower':
        tower(B, x, y, z, float(it.get('w', 4.0)), float(it.get('d', it.get('w', 4.0))), float(it.get('h', 12)),
              mat or 'earth', ang, it.get('merlons', True))
    elif kind == 'rampart':
        pts = it.get('pts')
        if not pts:
            raise CKError('rampart needs pts [[x,y],...]')
        rampart(B, env, [tuple(q) for q in pts], float(it.get('h', 6.0)), float(it.get('t', 1.2)), mat or 'earth',
                float(it.get('towers_every', 35)))
    elif kind == 'gate':
        gate(B, x, y, z, ang, float(it.get('w', 3.4)), float(it.get('h', 5.0)), mat or 'earth')
    elif kind == 'dome':
        r = float(it.get('r', 3.0))
        meshes.prism(B, meshes.rect(x, y, 2 * r + 0.6, 2 * r + 0.6, ang), z, z + float(it.get('base', 4.0)),
                     mat or 'wall7', mat or 'wall7')
        meshes.dome(B, x, y, z + float(it.get('base', 4.0)), r, it.get('dmat', 'dome'), rings=8, n=24)
    elif kind == 'fountain':
        fountain(B, x, y, z + 0.3, ang)
    elif kind == 'arcade':
        pts = it.get('pts') or [[x - 6, y], [x + 6, y]]
        arcade(B, env, [tuple(q) for q in pts], float(it.get('bay', 3.0)), float(it.get('h', 3.6)), mat or 'wall7')
    elif kind == 'kasbah':
        w = float(it.get('w', 40))
        d = float(it.get('d', 30))
        ring = meshes.rect(x, y, w, d, ang)
        rampart(B, env, ring + [ring[0]], float(it.get('h', 7.0)), 1.4, mat or 'earth', 1e9)
        for v in ring:
            tower(B, v[0], v[1], env.G.z(v[0], v[1]) - 0.5, 4.5, 4.5, float(it.get('h', 7.0)) + 4, mat or 'earth', ang)
    else:
        raise CKError('unknown landmark kind %s' % kind)
    return [kind, [round(x, 1), round(y, 1)]]


def _edge_angle(ring):
    mr = min_rect([tuple(q) for q in ring])
    if mr is None:
        return 0.0
    return math.atan2(mr[1][1], mr[1][0])


def _convex_corners(ring):
    out = []
    n = len(ring)
    for i in range(n):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if cr > 0 and geo.dist(a, b) > 3 and geo.dist(b, c) > 3:
            out.append(b)
    return out


def _minaret_corner(env, ring, w):
    best = None
    c = geo.centroid(ring)
    for v in _convex_corners(ring) or ring:
        sd = env.street_dist(v[0], v[1])
        score = sd - 0.05 * geo.dist(v, c)
        if best is None or score < best[0]:
            best = (score, v)
    v = best[1]
    dvec = geo.norm(geo.sub(c, v))
    off = w * 0.75
    return (v[0] + dvec[0] * off, v[1] + dvec[1] * off)


def _street_angle(env, p):
    best = None
    for (a, b, w, ped) in env.sidx.query_pt(p[0], p[1], 30):
        d, _ = geo.seg_dist(p, a, b)
        if best is None or d < best[0]:
            best = (d, math.atan2(b[1] - a[1], b[0] - a[0]))
    return best[1] if best else 0.0


def minaret(B, x, y, z, w, h, shape='square', ang=0.0, mat='wall7', accent='ochre'):
    """Moroccan minaret: shaft with accent bands and blind-arch panels, merlon crown, lantern, finial."""
    if shape == 'octagon':
        ring = meshes.reg_poly(x, y, w / 2 / math.cos(math.pi / 8), 8, ang + math.pi / 8)
    else:
        ring = meshes.rect(x, y, w, w, ang)
    hs = h * 0.80
    meshes.prism(B, ring, z, z + hs, mat, mat)
    n = len(ring)
    for f in (0.32, 0.58, 0.84):
        zb = z + hs * f
        band = geo.offset_ring(geo.ccw(ring), -0.06)
        if band:
            meshes.prism(B, band, zb, zb + 0.22, accent, accent)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        L = geo.dist(a, b)
        o = geo.norm(geo.sub(b, a))
        out = (o[1], -o[0])
        if geo.ccw(ring) is not ring:
            out = (-out[0], -out[1])
        fr = Frame((a[0], a[1], z), (o[0], o[1], 0.0), (0.0, 0.0, 1.0), (out[0], out[1], 0.0))
        for f0, f1, kind in ((0.38, 0.55, 'horseshoe'), (0.64, 0.82, 'pointed')):
            pw = L * 0.48
            ph = hs * (f1 - f0)
            _, outl = opening_shape(kind, pw, ph)
            _, outer = opening_shape(kind, pw + 0.24, ph + 0.12)
            band = outer + list(reversed(outl))
            fr2 = Frame(fr.p(L / 2, hs * f0, 0.0), fr.u, fr.v, fr.w)
            extrude_uv(B, fr2, band, 0.0, 0.05, accent)
            extrude_uv(B, fr2, outl, -0.001, 0.01, 'zellige' if kind == 'pointed' else mat)
    _merlons(B, ring, z + hs, 0.35, mat, 0.35, 0.3, 0.6)
    lw = w * 0.38
    lr = meshes.reg_poly(x, y, lw / 2 / math.cos(math.pi / 8), 8, ang + math.pi / 8) if shape == 'octagon' \
        else meshes.rect(x, y, lw, lw, ang)
    zl = z + hs
    meshes.prism(B, lr, zl, zl + h * 0.13, mat, mat)
    meshes.dome(B, x, y, zl + h * 0.13, lw * 0.55, accent, rings=5, n=12)
    zt = zl + h * 0.13 + lw * 0.55
    meshes.cylinder(B, x, y, zt, 0.04, 1.6, 'metal', n=5)
    for i, rr in enumerate((0.22, 0.17, 0.12)):
        meshes.blob(B, x, y, zt + 0.35 + 0.42 * i, rr, rr, rr, 'lamp', None, 0.0)


def tower(B, x, y, z, w, d, h, mat='earth', ang=0.0, merlons=True):
    base = meshes.rect(x, y, w, d, ang)
    top = meshes.rect(x, y, w * 0.9, d * 0.9, ang)
    n = 4
    for i in range(n):
        a0, a1 = base[i], base[(i + 1) % n]
        b0, b1 = top[i], top[(i + 1) % n]
        B.quad((a0[0], a0[1], z), (a1[0], a1[1], z), (b1[0], b1[1], z + h), (b0[0], b0[1], z + h), mat)
    B.fan([(q[0], q[1], z + h) for q in top], mat)
    if merlons:
        _merlons(B, top, z + h, 0.4, mat, 0.45, 0.4, 0.6)


def rampart(B, env, pts, h=6.0, t=1.2, mat='earth', towers_every=35.0):
    if len(pts) < 2:
        return
    dense = geo.densify(pts, 4.0)
    run = 0.0
    for i in range(len(dense) - 1):
        a, b = dense[i], dense[i + 1]
        L = geo.dist(a, b)
        if L < 0.05:
            continue
        d = geo.norm(geo.sub(b, a))
        o = geo.perp_left(d)
        ring = [(a[0] + o[0] * t / 2, a[1] + o[1] * t / 2), (b[0] + o[0] * t / 2, b[1] + o[1] * t / 2),
                (b[0] - o[0] * t / 2, b[1] - o[1] * t / 2), (a[0] - o[0] * t / 2, a[1] - o[1] * t / 2)]
        za = env.G.z(a[0], a[1])
        zb = env.G.z(b[0], b[1])
        zlo = min(za, zb) - 0.8
        ztop = max(za, zb) + h
        meshes.prism(B, geo.ccw(ring), zlo, ztop, mat, mat)
        _merlon_line(B, ring[1], ring[0], ztop, t * 0.4, mat, t * 0.3, 0.5, 0.45, 0.65)
        run += L
        if run >= towers_every:
            run = 0.0
            tower(B, b[0], b[1], zlo, t * 3.2, t * 3.2, ztop - zlo + 2.5, mat, math.atan2(d[1], d[0]))


def gate(B, x, y, z, ang, w=3.4, h=5.0, mat='earth'):
    d = (math.cos(ang), math.sin(ang))
    n = geo.perp_left(d)
    W = w + 4.0
    H = h + 3.0
    o = (x - n[0] * W / 2, y - n[1] * W / 2)
    fr = Frame((o[0], o[1], z), (n[0], n[1], 0.0), (0.0, 0.0, 1.0), (d[0], d[1], 0.0))
    ow, outline = opening_shape('horseshoe', w, h)
    outline = [(px + W / 2, py) for px, py in outline]
    shape = [(0.0, 0.0)] + outline + [(W, 0.0), (W, H), (0.0, H)]
    extrude_uv(B, fr, shape, -1.4, 1.4, mat)
    _, outer = opening_shape('horseshoe', w + 0.6, h + 0.35)
    band = [(px + W / 2, py) for px, py in outer] + list(reversed(outline))
    extrude_uv(B, fr, band, 1.4, 1.48, 'zellige')
    ring = [fr.p(0, 0, -1.4)[:2], fr.p(W, 0, -1.4)[:2], fr.p(W, 0, 1.4)[:2], fr.p(0, 0, 1.4)[:2]]
    _merlons(B, ring, z + H, 0.5, mat, 0.5, 0.45, 0.7)


def fountain(B, x, y, z, ang=0.0):
    meshes.prism(B, meshes.rect(x, y, 2.4, 0.9, ang), z - 0.3, z + 0.6, 'zellige', 'water')
    d = (math.cos(ang), math.sin(ang))
    n = geo.perp_left(d)
    bx, by = x + n[0] * 0.6, y + n[1] * 0.6
    fr = Frame((bx - d[0] * 1.4, by - d[1] * 1.4, z - 0.3), (d[0], d[1], 0.0), (0.0, 0.0, 1.0), (n[0], n[1], 0.0))
    _, outl = opening_shape('horseshoe', 1.8, 2.4)
    outl = [(px + 1.4, py + 0.9) for px, py in outl]
    shape = [(0.0, 0.0), (2.8, 0.0), (2.8, 3.6), (0.0, 3.6)]
    extrude_uv(B, fr, shape, -0.15, 0.15, 'wall7')
    extrude_uv(B, fr, outl, 0.15, 0.17, 'zellige')


def arcade(B, env, pts, bay=3.0, h=3.6, mat='wall7'):
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        L = geo.dist(a, b)
        n = max(1, int(round(L / bay)))
        d = geo.norm(geo.sub(b, a))
        o = geo.perp_left(d)
        z = env.G.z((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        fr = Frame((a[0], a[1], z - 0.3), (d[0], d[1], 0.0), (0.0, 0.0, 1.0), (-o[0], -o[1], 0.0))
        bw = L / n
        for k in range(n):
            pier = 0.45
            ow, outl = opening_shape('horseshoe', bw - pier, h * 0.8)
            outl = [(px + k * bw + bw / 2, py + 0.3) for px, py in outl]
            shape = [(k * bw, 0.0)] + [(k * bw + pier / 2, 0.0)] + outl[1:-1] + \
                    [(k * bw + bw - pier / 2, 0.0), ((k + 1) * bw, 0.0), ((k + 1) * bw, h + 1.0), (k * bw, h + 1.0)]
            extrude_uv(B, fr, shape, -0.25, 0.25, mat)


# ------------------------------------------------------------------------------ custom facade on one building
def facade(doc, p=None, b=None, doors=None, windows=None, **kw):
    """Hand-designed openings on one building: doors=[{edge, u, w, h, arch}], windows=[{edge, u, z, w, h, arch}]
    (edge = facade index from info/what='near', u = metres from edge start, z = metres above ground floor)."""
    from . import rvt
    ctx = Ctx(doc, p=p, budget=kw.get('budget', 40))
    ctx.guard()
    env = Env(ctx)
    info = ctx.state.get('bld', {}).get(b)
    rec = next((r for r in ctx.plan() if r['id'] == b), None)
    if info is None or rec is None:
        raise CKError('building %s has no structure yet (struct.build first)' % b)
    bg = env.geom[b]
    fcs = dict((f['i'], f) for f in facades(env, bg, rec, info))
    if not fcs:
        fcs = {}
    Bt = {'door': Batch(), 'window': Batch(), 'generic': Batch()}
    t = info['t']
    n = 0
    S = ctx.session('facade')
    ok = False
    try:
        for spec, is_door in [(d, True) for d in (doors or [])] + [(w, False) for w in (windows or [])]:
            fc = fcs.get(int(spec.get('edge', 0)))
            if fc is None:
                continue
            wall = _wall(doc, rvt, info['w'], fc['i'])
            if wall is None:
                continue
            u = float(spec.get('u', fc['L'] / 2))
            ww = float(spec.get('w', 1.1 if is_door else 0.8))
            hh = float(spec.get('h', 2.3 if is_door else 1.0))
            kind = spec.get('arch', 'horseshoe' if is_door else 'flat')
            z = _ground_at(env, fc, u, t) + 0.12 if is_door else rec['zg'] + float(spec.get('z', 1.2))
            ow, outline = opening_shape(kind, ww, hh)
            cw = ow + (0.06 if kind != 'flat' else 0)
            ch = hh + (0.08 if kind != 'flat' else 0)
            if not _cut(doc, rvt, wall, fc, u, cw, z, ch, b):
                continue
            fr = _frame(fc, z)
            fr_u = Frame(fr.p(u, 0, 0), fr.u, fr.v, fr.w)
            if kind != 'flat':
                extrude_uv(Bt['generic'], fr_u, infill_poly(outline, cw, ch), -t / 2, t / 2, 'wall%d' % rec['v'])
            if is_door:
                lw = t / 2 - min(0.22, t * 0.45)
                extrude_uv(Bt['door'], fr_u, outline, lw - 0.06, lw, 'door')
                _, outer = opening_shape(kind, ww + 0.44, hh + 0.22)
                extrude_uv(Bt['door'], fr_u, outer + list(reversed(outline)), t / 2, t / 2 + 0.025, 'door_frame')
            else:
                extrude_uv(Bt['window'], fr_u, outline, -0.005, 0.005, 'glass')
                _window_dress(Bt['window'], fr_u, {'frame': 0.1, 'grille': 1.0 if spec.get('grille', True) else 0,
                                                    'shutter': 1.0 if spec.get('shutter') else 0}, ww, hh, t,
                              Rng(hseed(b, u)))
            n += 1
        _flush(doc, rvt, ctx, Bt, 'arch.openings', 'custom_%s' % b)
        ok = True
    finally:
        S.end(ok)
    ctx.save_state()
    return {'openings': n, 'facades': sorted(fcs.keys())}
