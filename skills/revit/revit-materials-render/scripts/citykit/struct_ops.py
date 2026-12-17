# CityKit - STRUCTURE: bearing walls + slabs for city buildings, and grid/frame structures from a spec
import math
from .compat import CKError, Rng, hseed
from .core import Ctx
from . import geo, meshes


def _qt(t):
    steps = [0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.8, 1.0]
    best = steps[0]
    for s in steps:
        if s <= t + 1e-6:
            best = s
    return best


def wall_key(r):
    if r.get('wk'):                  # OSM building:colour
        return r['wk']
    if r.get('k') == 'fort':
        return 'earth'
    return 'wall%d' % int(r.get('v', 1))


def roof_key(r):
    """Material of the flat roof slab: OSM roof:colour/material when known."""
    rk = r.get('rk')
    return rk if (rk and r.get('roof') == 'flat') else 'roof_flat'


def _wall_type_name(t, mk):
    if mk.startswith('osmc_'):
        return 'CK Bearing %d OSM #%s' % (int(round(t * 100)), mk[5:11].upper())
    return 'CK Bearing %d %s' % (int(round(t * 100)), mk.replace('wall', 'V').title())


def plan(doc, p=None, style=None, overrides=None, focus=None, lod=None, old_town=None, max_hero=None,
         max_mid=None, order=None, **kw):
    """Re-plan buildings (levels, heights, roofs, LOD, colour variants). Pure computation, no Revit change."""
    from .plan import plan_city, summary, STYLES
    from .compat import jsave
    ctx = Ctx(doc, p=p)
    cfg = ctx.cfg
    if style:
        if style not in STYLES:
            raise CKError('unknown style %s' % style)
        cfg['style'] = style
    if overrides is not None:
        cfg['style_overrides'] = overrides
    if focus is not None:
        cfg['focus'] = [float(focus[0]), float(focus[1])]
    if lod is not None:
        cfg['lod'] = lod
    if old_town is not None:
        cfg['old_town'] = old_town if isinstance(old_town, dict) else {'c': cfg.get('focus', [0, 0]),
                                                                      'r': float(old_town)}
    if order:
        cfg['order'] = order
    jsave(ctx.path('project.json'), cfg)
    site = ctx.site()
    recs = plan_city(site['buildings'], ctx.grid(), ctx.style(), focus=cfg.get('focus') or (0, 0),
                     old=cfg.get('old_town'), lod=cfg.get('lod'), max_hero=max_hero or 260,
                     max_mid=max_mid or 950, lod_order=cfg.get('order', 'radial'))
    ctx.save('plan.json', recs)
    return {'plan': summary(recs), 'style': cfg['style'], 'next': 'struct.build'}


def build(doc, p=None, budget=30, live=True, lods=(3, 2), floors='auto', force=False, max_n=None,
          native_slabs=False, **kw):
    """Bearing-wall structure: full-height native structural walls on the wall centre-line + floor slabs
    (every level for LOD3, roof slab for LOD2). Slabs are fast Floor-category meshes by default;
    native_slabs=True makes real Floors where they clear the terrain (~1 s each: Revit auto-joins them).
    Resumable - call until done=true."""
    from . import rvt
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    site = ctx.site()
    geom = dict((b['id'], b) for b in site['buildings'])
    recs = [r for r in ctx.plan() if r['lod'] in lods]
    recs.sort(key=lambda r: r['ord'])
    if max_n:
        recs = recs[:int(max_n)]
    cur = ctx.cursor('struct.build')
    bld = ctx.state.setdefault('bld', {})
    S = ctx.session('structure')
    ok = False
    k = cur
    made = 0
    DSB = meshes.Batch()
    skipped = 0
    nw = nf = 0
    try:
        lvl = rvt.level0(doc)
        wtypes = {}
        slab = rvt.floor_type(doc, 'CK Slab 200', 0.20, ctx.mat('slab'))
        rslab = rvt.floor_type(doc, 'CK Roof Slab 250', 0.25, ctx.mat('roof_flat'))
        while k < len(recs):
            if ctx.budget.over(0.6):
                break
            r = recs[k]
            k += 1
            b = geom.get(r['id'])
            if not b or r['id'] in bld:
                continue
            if ctx.detail <= 1:      # detail 1: coloured masses only (fast, no native walls)
                res = _mass(r, b, DSB)
            else:
                res = _one_building(doc, rvt, ctx, r, b, lvl, wtypes, slab, rslab, floors, DSB, native_slabs)
            if res is None:
                skipped += 1
                continue
            bld[r['id']] = res
            nw += len(res['w'])
            nf += len(res['f']) + res.get('ds', 0)
            made += 1
            if DSB.n > 6000:
                ctx.remember('struct.slabs', rvt.ds_from_batch(doc, DSB, 'floor', 'CK Slabs', 'struct.slabs',
                                                               'ds%d' % k, ctx.mats(list(DSB.m.keys()))))
                DSB = meshes.Batch()
            S.tick()
        if not DSB.empty():
            ctx.remember('struct.slabs', rvt.ds_from_batch(doc, DSB, 'floor', 'CK Slabs', 'struct.slabs',
                                                           'ds%d' % k, ctx.mats(list(DSB.m.keys()))))
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('struct.build', k)
    fin = k >= len(recs)
    if fin:
        ctx.mark_done('struct.build')
    ctx.save_state()
    return {'done': fin, 'buildings': made, 'walls': nw, 'slabs': nf, 'skipped': skipped,
            'progress': '%d/%d' % (k, len(recs)),
            'next': 'call struct.build again' if not fin else 'arch.build'}


def _mass(r, b, DSB):
    ring = geo.ccw([tuple(p) for p in b['outer']])
    if len(ring) < 3 or abs(geo.area(ring)) <= 2.0:
        return None
    top = r['top'] + (r['par'] if r['roof'] == 'flat' else 0.0)
    meshes.prism(DSB, ring, r['z0'], top, wall_key(r), roof_key(r))
    return {'w': [], 'f': [], 't': 0.0, 'nl': [], 'cl': [], 'ds': 1, 'mass': 1}


def _one_building(doc, rvt, ctx, r, b, lvl, wtypes, slab, rslab, floors, DSB, native=False):
    """Native structural walls; native slabs where they clear the terrain (fast), mesh slabs where buried
    (Revit 2024+ re-cuts the Toposolid for every buried floor - very slow)."""
    ring = geo.ccw([tuple(p) for p in b['outer']])
    t = _qt(r['t'])
    cl = None
    while t >= 0.15 and cl is None:
        cl = geo.offset_ring(ring, t / 2.0)
        if cl is None:
            t = _qt(t - 0.05) if t > 0.15 else 0.0
    if cl is None:
        return _mass(r, b, DSB)
    prof, holes = _profile(ring, b, t)
    mk = wall_key(r)
    key = (t, mk)
    if key not in wtypes:
        wtypes[key] = rvt.wall_type(doc, _wall_type_name(t, mk), t, ctx.mat(mk)).Id
    wt = wtypes[key]
    z0 = r['z0']
    top = r['top'] + (r['par'] if r['roof'] == 'flat' else 0.0)
    h = top - z0
    walls = []
    loops_c = [cl] + [hc for hc, _ in holes]
    for li, lp in enumerate(loops_c):
        n = len(lp)
        for i in range(n):
            a = lp[i]
            c = lp[(i + 1) % n]
            if geo.dist(a, c) < 0.2:
                walls.append(None)
                continue
            try:
                w = rvt.make_wall(doc, a, c, z0, h, wt, lvl, True, ext=t / 2.0, nojoin=True)
                rvt.tag(w, 'struct.walls', '%s:%d:%d' % (r['id'], li, i))
                walls.append(rvt.idv(w.Id))
            except Exception:
                walls.append(None)
    if not any(walls):
        return None
    fl = []
    if not prof:
        return {'w': walls, 'f': fl, 't': t, 'nl': [len(lp) for lp in loops_c],
                'cl': [[round(x, 3), round(y, 3)] for x, y in cl]}
    profile = [prof] + [hi for _, hi in holes]
    zclear = r.get('zmax', r['zg']) + 0.05
    nds = 0
    for (z, th, ftype, mkey, sfx) in _levels(r, slab, rslab, floors):
        if native and z - th > zclear:
            try:
                f = rvt.make_floor(doc, profile, ftype.Id, lvl, z)
                rvt.tag(f, 'struct.slabs', r['id'] + sfx)
                fl.append(rvt.idv(f.Id))
                continue
            except Exception:
                pass
        meshes.prism(DSB, prof, z - th, z, 'slab', mkey)
        nds += 1
    return {'w': walls, 'f': fl, 't': t, 'nl': [len(lp) for lp in loops_c], 'ds': nds,
            'cl': [[round(x, 3), round(y, 3)] for x, y in cl]}


def _profile(ring, b, t):
    """Slab outline inside walls of thickness t, plus (centre-line, slab) rings of courtyard holes."""
    inner = geo.offset_ring(ring, t + 0.01)
    if inner and not geo.is_simple(inner):
        inner = None
    holes = []
    for h in b.get('holes', []):
        hc = geo.offset_ring(geo.ccw([tuple(p) for p in h]), -t / 2.0)
        hi = geo.offset_ring(geo.ccw([tuple(p) for p in h]), -t - 0.01)
        if hc and hi and abs(geo.area(hi)) > 4:
            holes.append((hc, hi))
    prof = inner if inner else geo.offset_ring(ring, t * 0.5 + 0.05)
    if prof and not geo.is_simple(prof):
        prof = None
    return prof, holes


def _levels(r, slab, rslab, floors):
    """(z top, thickness, floor type, material key, tag suffix) of every slab of a building."""
    levels = []
    zb = r.get('zb', r['zg'])
    if r['lod'] >= 3 and floors in ('auto', 'all'):
        for i in range(1, r['L']):
            levels.append((zb + r['gfh'] + (i - 1) * r['fh'], 0.20, slab, 'slab', ''))
    if r.get('mh'):                  # stacked OSM part: closed at its base too (floats above the part below)
        levels.append((zb + 0.2, 0.2, slab, roof_key(r), ':base'))
    levels.append((r['top'], 0.25, rslab, roof_key(r), ':roof'))
    return levels


def _remesh_slabs(r, b, e, floors, DSB):
    """Mesh slabs of an already built building again, exactly as struct.build made them (levels that went
    native - real Floors, only when they cleared the terrain - are left out)."""
    if e.get('mass'):
        _mass(r, b, DSB)
        return
    if not e.get('w') or not any(e['w']):
        return
    ring = geo.ccw([tuple(p) for p in b['outer']])
    prof, _ = _profile(ring, b, e['t'])
    if not prof:
        return
    zclear = r.get('zmax', r['zg']) + 0.05
    for (z, th, _, mkey, _) in _levels(r, None, None, floors):
        if e.get('f') and z - th > zclear:
            continue
        meshes.prism(DSB, prof, z - th, z, 'slab', mkey)


def redo(doc, p=None, ids=None, lods=(3, 2), floors='auto', live=True, force=False, **kw):
    """Rebuild the structure of a few buildings in place - e.g. landmark parts after arch.landmark_parts
    changed their heights or outlines - without clearing the city. Their walls and floors are deleted; the
    shared slab DirectShapes that held their slabs are re-made (the other buildings in those batches are
    re-meshed unchanged); then they are built again. Openings hosted on the old walls go with them: for
    ordinary buildings re-run arch on them; landmark parts are dressed by arch.landmark_spec instead."""
    import re
    from . import rvt
    if not ids:
        raise CKError('ids=["w123", ...] required (building / part ids, see arch.landmark_info)')
    ids = [ids] if isinstance(ids, str) else list(ids)
    ctx = Ctx(doc, p=p, live=live, force=force)
    ctx.guard()
    geom = dict((b['id'], b) for b in ctx.site()['buildings'])
    recs = [r for r in ctx.plan() if r['lod'] in lods]
    recs.sort(key=lambda r: r['ord'])
    pos = dict((r['id'], i) for i, r in enumerate(recs))
    want = set(i for i in ids if i in pos)
    missing = [i for i in ids if i not in pos]
    bld = ctx.state.setdefault('bld', {})
    batches = {}                       # struct.build flushes slab batches tagged ds<k>, k = cursor after them
    for eid in rvt.tagged(doc, ['struct.slabs']).get('struct.slabs', []):
        e = doc.GetElement(eid)
        key = (getattr(e, 'ApplicationDataId', '') or '').split(':', 1)[-1]
        m = re.match(r'ds(\d+)', key)
        if m:
            batches.setdefault(int(m.group(1)), []).append(eid)
    ks = sorted(batches)
    hit = {}
    for i in want:
        k = next((k for k in ks if k >= pos[i] + 1), None)
        hit.setdefault(k if k is not None else len(recs), []).append(i)
    S = ctx.session('structure redo')
    ok = False
    out = {'rebuilt': [], 'walls': 0, 'slab_batches': 0, 'remeshed': 0}
    try:
        lvl = rvt.level0(doc)
        wtypes = {}
        slab = rvt.floor_type(doc, 'CK Slab 200', 0.20, ctx.mat('slab'))
        rslab = rvt.floor_type(doc, 'CK Roof Slab 250', 0.25, ctx.mat('roof_flat'))
        dele = []
        for k in hit:
            dele += batches.get(k, [])
        for i in want:
            e = bld.pop(i, None) or {}
            dele += [rvt.mkid(x) for x in (e.get('w') or []) + (e.get('f') or []) if x]
        rvt.delete_ids(doc, dele)
        for k in sorted(hit):
            k0 = max([x for x in ks if x < k] or [0])
            DSB = meshes.Batch()
            for idx in range(k0, min(k, len(recs))):
                r = recs[idx]
                b = geom.get(r['id'])
                if not b:
                    continue
                if r['id'] in want:
                    res = _one_building(doc, rvt, ctx, r, b, lvl, wtypes, slab, rslab, floors, DSB)
                    if res is not None:
                        bld[r['id']] = res
                        out['rebuilt'].append(r['id'])
                        out['walls'] += len([w for w in res['w'] if w])
                elif r['id'] in bld:
                    _remesh_slabs(r, b, bld[r['id']], floors, DSB)
                    out['remeshed'] += 1
            if not DSB.empty():
                ctx.remember('struct.slabs', rvt.ds_from_batch(doc, DSB, 'floor', 'CK Slabs', 'struct.slabs',
                                                               'ds%d' % k, ctx.mats(list(DSB.m.keys()))))
                out['slab_batches'] += 1
        ok = True
    finally:
        S.end(ok)
    ctx.save_state()
    if missing:
        out['missing'] = missing
    out['next'] = 'arch.landmark_spec (landmark parts) or arch.* for ordinary buildings'
    return out


# ------------------------------------------------------------------------------ frame (single building)
def frame(doc, p=None, spec=None, live=True, force=False, **kw):
    """Grid + levels + columns + beams + slabs + walls + pad footings from a compact spec (meters).
    spec = {name, origin:[x,y] (local m) or ll:[lat,lon], rot (deg), grid:{x:[..], y:[..]},
            levels:[0,3.5,7], roof: 10.5, column:[b,h], beam:[b,h], slab:0.2,
            walls:[{a:[x,y], b:[x,y], t:0.2, from:0, to:7}], footing:[size, depth], core:[[x,y]...]}"""
    from . import rvt
    DB = rvt.DB
    if not spec:
        raise CKError('spec required (see docstring)')
    ctx = Ctx(doc, p=p, live=live, force=force, need_project=False)
    if ctx.p:
        ctx.guard()
    name = spec.get('name', 'Frame')
    gx = [float(v) for v in spec.get('grid', {}).get('x', [0, 5, 10])]
    gy = [float(v) for v in spec.get('grid', {}).get('y', [0, 5, 10])]
    lev = [float(v) for v in spec.get('levels', [0.0, 3.5, 7.0])]
    roof = float(spec.get('roof', lev[-1] + 3.5))
    allz = sorted(set(lev + [roof]))
    cb, ch = spec.get('column', [0.3, 0.3])
    bb, bh = spec.get('beam', [0.25, 0.5])
    st = float(spec.get('slab', 0.2))
    ox, oy = 0.0, 0.0
    if 'origin' in spec:
        ox, oy = float(spec['origin'][0]), float(spec['origin'][1])
    if 'll' in spec and ctx.cfg:
        ox, oy = geo.LocalProj(ctx.cfg['lat'], ctx.cfg['lon']).xy(spec['ll'][0], spec['ll'][1])
    oz = float(spec.get('z', 0.0))
    if spec.get('on_terrain', True) and ctx.p:
        try:
            oz = ctx.grid().z(ox, oy) + oz
        except Exception:
            pass
    rot = math.radians(float(spec.get('rot', 0.0)))
    cs, sn = math.cos(rot), math.sin(rot)

    def P(x, y):
        return (ox + x * cs - y * sn, oy + x * sn + y * cs)
    S = rvt.Session(doc, 'frame ' + name, live, ctx.uidoc).start()
    ok = False
    out = {'levels': 0, 'grids': 0, 'columns': 0, 'beams': 0, 'slabs': 0, 'walls': 0, 'footings': 0}
    try:
        levels = []
        for i, z in enumerate(allz):
            L = None
            for l in rvt.collect(doc, DB.Level):
                if abs(l.Elevation - rvt.ft(oz + z)) < 0.003:
                    L = l
                    break
            if L is None:
                L = DB.Level.Create(doc, rvt.ft(oz + z))
                try:
                    L.Name = '%s %s %+.2f' % (name, 'R' if z == roof else 'L%d' % i, z)
                except Exception:
                    pass
                out['levels'] += 1
            levels.append(L)
        letters = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
        ext = 1.5
        for i, x in enumerate(gx):
            try:
                g = DB.Grid.Create(doc, DB.Line.CreateBound(rvt.xyz(*(P(x, gy[0] - ext) + (oz,))),
                                                            rvt.xyz(*(P(x, gy[-1] + ext) + (oz,)))))
                g.Name = '%s-%d' % (name[:6], i + 1)
                out['grids'] += 1
            except Exception:
                pass
        for j, y in enumerate(gy):
            try:
                g = DB.Grid.Create(doc, DB.Line.CreateBound(rvt.xyz(*(P(gx[0] - ext, y) + (oz,))),
                                                            rvt.xyz(*(P(gx[-1] + ext, y) + (oz,)))))
                g.Name = '%s-%s' % (name[:6], letters[j % len(letters)])
                out['grids'] += 1
            except Exception:
                pass
        mc = ctx.mat('concrete') if ctx.p else rvt.material(doc, 'CK Concrete', (185, 185, 182))
        sol_cols = []
        sol_beams = []
        sol_foot = []
        ztop = allz[-1]
        for x in gx:
            for y in gy:
                c = P(x, y)
                ring = _rect(c, cb, ch, rot)
                sol_cols.append(rvt.extrude_ring(ring, oz + allz[0], ztop - allz[0] - 0.0, mc))
                out['columns'] += 1
                if spec.get('footing', [1.4, 0.6]):
                    fs, fd = spec.get('footing', [1.4, 0.6])
                    sol_foot.append(rvt.extrude_ring(_rect(c, fs, fs, rot), oz + allz[0] - fd - 0.1, fd, mc))
                    out['footings'] += 1
        for z in allz[1:]:
            for y in gy:
                for i in range(len(gx) - 1):
                    a, b2 = P(gx[i], y), P(gx[i + 1], y)
                    sol_beams.append(_beam(rvt, a, b2, oz + z - st, bb, bh, mc))
                    out['beams'] += 1
            for x in gx:
                for j in range(len(gy) - 1):
                    a, b2 = P(x, gy[j]), P(x, gy[j + 1])
                    sol_beams.append(_beam(rvt, a, b2, oz + z - st, bb, bh, mc))
                    out['beams'] += 1
        rvt.ds_from_solids(doc, sol_cols, 'scolumn', '%s columns' % name, 'struct.frame', name + ':col')
        rvt.ds_from_solids(doc, sol_beams, 'framing', '%s beams' % name, 'struct.frame', name + ':beam')
        if sol_foot:
            rvt.ds_from_solids(doc, sol_foot, 'foundation', '%s footings' % name, 'struct.frame', name + ':fnd')
        S.tick()
        lvl0 = rvt.level0(doc)
        ftype = rvt.floor_type(doc, 'CK Slab %d' % int(st * 1000), st, mc)
        m = 0.5 * max(cb, ch)
        outline = [P(gx[0] - m, gy[0] - m), P(gx[-1] + m, gy[0] - m), P(gx[-1] + m, gy[-1] + m),
                   P(gx[0] - m, gy[-1] + m)]
        for z in allz[1:]:
            f = rvt.make_floor(doc, [outline], ftype.Id, lvl0, oz + z)
            rvt.tag(f, 'struct.frame', name + ':slab')
            out['slabs'] += 1
        for wd in spec.get('walls', []):
            t = float(wd.get('t', 0.2))
            wt = rvt.wall_type(doc, 'CK Shear %d' % int(round(t * 100)), t, mc)
            z0 = float(wd.get('from', allz[0]))
            z1 = float(wd.get('to', ztop))
            w = rvt.make_wall(doc, P(*wd['a']), P(*wd['b']), oz + z0, z1 - z0, wt.Id, lvl0, True)
            rvt.tag(w, 'struct.frame', name + ':wall')
            out['walls'] += 1
        ok = True
    finally:
        S.end(ok)
    return out


def _rect(c, w, d, ang):
    cs, sn = math.cos(ang), math.sin(ang)
    pts = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2)]
    return [(c[0] + x * cs - y * sn, c[1] + x * sn + y * cs) for x, y in pts]


def _beam(rvt, a, b, ztop, bw, bh, mat):
    d = geo.norm(geo.sub(b, a))
    n = geo.perp_left(d)
    hw = bw / 2.0
    ring = [(a[0] + n[0] * hw, a[1] + n[1] * hw), (b[0] + n[0] * hw, b[1] + n[1] * hw),
            (b[0] - n[0] * hw, b[1] - n[1] * hw), (a[0] - n[0] * hw, a[1] - n[1] * hw)]
    return rvt.extrude_ring(geo.ccw(ring), ztop - bh, bh, mat)
