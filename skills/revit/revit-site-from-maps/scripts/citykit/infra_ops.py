# CityKit - SITE INFRASTRUCTURE in Revit (layer site.infra): road tunnels (the Toposolid is excavated along the
# approach ramps and in roundabout light wells, then trench walls, portal headwalls with dark mouths, covered
# tubes and well rims are meshed), sea walls / retaining walls / free walls / breakwaters, roundabout islands.
# Geometry comes from site.json["infra"] (site.prepare, see infra.py). After studying refs/infra photos, Claude
# writes refs/infra/<name>.json: {"features": {"<feature id>": {...overrides...}}, "defaults": {"<kind>": {...}}}
# and re-runs site.infra (redo=True) - same loop as arch.landmark_spec for landmarks.
import os
import time
from .compat import CKError, jload, jsave
from .core import Ctx
from . import geo, meshes, infra

STEPS = ('cuts', 'tunnels', 'walls', 'roundabouts')


def specs(ctx, spec=None, file=None):
    """Per-feature overrides merged from every refs/infra/*.json (except features.json) + file + spec."""
    d = os.path.join(ctx.dir, 'refs', 'infra')
    out = {'features': {}, 'defaults': {}}
    files = []
    if os.path.isdir(d):
        files = [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith('.json') and f != 'features.json']
    if file:
        fp = file if os.path.isabs(file) else os.path.join(ctx.dir, file)
        if fp not in files:
            files.append(fp)
    for fp in files:
        js = jload(fp, {}) or {}
        for k in ('features', 'defaults'):
            for fid, v in (js.get(k) or {}).items():
                out[k].setdefault(fid, {}).update(v)
    if spec:
        for k in ('features', 'defaults'):
            for fid, v in (spec.get(k) or {}).items():
                out[k].setdefault(fid, {}).update(v)
    return out


def _fspec(S, kind, fid):
    o = dict(S['defaults'].get(kind, {}))
    o.update(S['features'].get(fid, {}))
    return o


def _clip(pts, bx, m=1.0):
    out, cur = [], []
    for p in pts:
        if bx[0] + m <= p[0] <= bx[2] - m and bx[1] + m <= p[1] <= bx[3] - m:
            cur.append(p)
        else:
            if len(cur) >= 2:
                out.append(cur)
            cur = []
    if len(cur) >= 2:
        out.append(cur)
    return out


def _cut_list(I, G, S, sea_floor=-12.0):
    cuts = []
    for T in I.get('tunnels', []):
        o = _fspec(S, 'tunnel', T['id'])
        if o.get('skip') or o.get('cuts') is False:
            continue
        k = 0
        for c in infra.ramp_cuts(T, G, o, piece=float(o.get('piece', 1000.0))):
            if c.get('junction'):
                cuts.append(dict(c, key='%s_j%d' % (c['portal'], c['junction'])))
            else:
                cuts.append(dict(c, key='%s_c%d' % (c['portal'], k)))
                k += 1
    Tmap = dict((T['id'], T) for T in I.get('tunnels', []))
    for R in I.get('roundabouts', []):
        w = R.get('well')
        o = _fspec(S, 'well', R['id'])
        if not w or o.get('skip') or w['tunnel'] not in Tmap:
            continue
        ring = infra.well_ring(R, o)
        cuts.append({'key': R['id'] + '_well', 'poly': ring, 'z0': infra.well_road(R, Tmap[w['tunnel']]) - 0.08,
                     'slope': 0.0})
    for W in I.get('walls', []):
        o = _fspec(S, W['kind'], W['id'])
        pf = o.get('platform')
        if not pf or o.get('skip'):
            continue
        for k, poly in enumerate(infra.platform_pieces(W, pf)):
            cuts.append({'key': '%s_a%d' % (W['id'], k), 'poly': poly, 'z0': float(pf['z']), 'slope': 0.0,
                         'type': ('CK Platform 300', pf.get('mat', 'plaza'))})
        if pf.get('sea_band'):                  # dig the sea bed in front of the wall (coarse DEM slopes there)
            sb = dict(pf, band=float(pf['sea_band']))
            for k, poly in enumerate(infra.platform_pieces(W, sb, side=-1.0)):
                cuts.append({'key': '%s_s%d' % (W['id'], k), 'poly': poly, 'z0': sea_floor - 0.2, 'slope': 0.0,
                             'type': ('CK Sea Bed 300', 'sand')})
    return cuts


def _subdivisions(doc, rvt, host, f):
    """Landcover sub-divisions are child Toposolids: excavating the host does not cut them."""
    DB = rvt.DB
    bb = f.get_BoundingBox(None)
    if bb is None:
        return 0
    n = 0
    for t in rvt.collect(doc, DB.Toposolid):
        if host is not None and t.Id == host.Id:
            continue
        tb = t.get_BoundingBox(None)
        if tb is None or tb.Max.X < bb.Min.X or tb.Min.X > bb.Max.X or tb.Max.Y < bb.Min.Y or tb.Min.Y > bb.Max.Y:
            continue
        try:
            if t.CanBeExcavatedBy(f.Id):
                t.ExcavateBy(f.Id)
                n += 1
        except Exception:
            pass
    return n


def fix_subdivisions(doc, p=None, budget=30, **kw):
    """One-off for projects excavated before CityKit 1.3.1: let every site.excavation floor cut the landcover
    sub-divisions it overlaps too (resumable)."""
    from . import rvt
    ctx = Ctx(doc, p=p, budget=budget)
    ctx.guard()
    host = None
    for t in rvt.collect(doc, rvt.DB.Toposolid):
        if rvt.tag_of(t) == 'site.terrain':
            host = t
            break
    done = ctx.state.setdefault('infra', {}).setdefault('subcut', [])
    floors = [e for e in rvt.collect(doc, rvt.DB.Floor) if rvt.tag_of(e) == 'site.excavation']
    n = 0
    S = ctx.session('subdivision cuts')
    ok = False
    try:
        for f in floors:
            key = str(rvt.idv(f.Id))
            if key in done:
                continue
            if n and ctx.budget.left() < 15:
                break
            n += _subdivisions(doc, rvt, host, f)
            done.append(key)
            S.tick()
        ok = True
    finally:
        S.end(ok)
    ctx.save_state()
    left = len([f for f in floors if str(rvt.idv(f.Id)) not in done])
    return {'cut': n, 'done': left == 0, 'left': left}


def _excavate(doc, rvt, ctx, c, ftype, lvl, topo):
    DB = rvt.DB
    ring = [tuple(p) for p in c['poly']]
    ring = geo.ccw(ring)
    if not geo.is_simple(ring):
        ring = geo.convex_hull(ring)
    loops = rvt.loops([ring], 0.0)
    if c.get('slope') and c.get('tail') and abs(c['slope']) > 1e-4:
        arrow = DB.Line.CreateBound(rvt.xyz(c['tail'][0], c['tail'][1], 0.0), rvt.xyz(c['head'][0], c['head'][1], 0.0))
        f = DB.Floor.Create(doc, loops, ftype.Id, lvl.Id, False, arrow, float(c['slope']))
    else:
        f = DB.Floor.Create(doc, loops, ftype.Id, lvl.Id)
    f.get_Parameter(rvt.BIP.FLOOR_HEIGHTABOVELEVEL_PARAM).Set(rvt.ft(c['z0']) - lvl.Elevation)
    rvt.tag(f, 'site.excavation', c['key'])
    doc.Regenerate()
    ok = False
    if topo is not None:
        try:
            if topo.CanBeExcavatedBy(f.Id):
                topo.ExcavateBy(f.Id)
                ok = True
        except Exception:
            ok = False
    _subdivisions(doc, rvt, topo, f)
    return f, ok


def build(doc, p=None, budget=30, live=True, steps=None, spec=None, file=None, redo=False, force=False, **kw):
    """Site infrastructure (resumable). steps: cuts (Toposolid excavation for tunnel ramps and light wells, ~20 s
    each), tunnels, walls, roundabouts. spec/file: overrides per feature id (see module doc); with redo=True the
    meshes are rebuilt (cuts are kept unless redo='all')."""
    from . import rvt
    ctx = kw.pop('_ctx', None) or Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    site = ctx.site()
    I = site.get('infra') or {}
    if not I:
        ctx.mark_done('site.infra')
        ctx.save_state()
        return {'done': True, 'note': 'no infrastructure in site.json (run site.prepare with CityKit 1.3+)'}
    if ctx.detail < 2:
        ctx.mark_done('site.infra')
        ctx.save_state()
        return {'done': True, 'note': 'detail 1: infrastructure skipped'}
    if file and spec:
        jsave(file if os.path.isabs(file) else os.path.join(ctx.dir, file), spec)
    S = specs(ctx, spec, file)
    G = ctx.grid()
    g = ctx.load('terrain.json', {}) or {}
    sea_floor = -float(g.get('zref', 0.0)) - 1.0
    st = ctx.state.setdefault('infra', {})
    if redo:
        from .proj_ops import clear
        lays = ['site.infra'] if redo != 'all' else ['site.infra', 'site.excavation']
        clear(doc, p=ctx.p, layers=lays)
        for lay in lays:                       # clear() saved its own copy of the state; mirror it here
            ctx.state.setdefault('ids', {}).pop(lay, None)
        st['done'] = [s for s in st.get('done', []) if redo != 'all' and s == 'cuts']
        if redo == 'all':
            st['cuts'] = []
        ctx.mark_done('site.infra', False)
    if 'cuts' in st.get('done', []) and [c for c in _cut_list(I, G, S, sea_floor) if c['key'] not in st.get('cuts', [])]:
        st['done'].remove('cuts')                # a spec added cuts (e.g. a platform deck)
    todo = [s for s in (steps or STEPS) if s not in st.get('done', [])]
    out = {'cuts': 0, 'cut_fail': [], 'tunnels': 0, 'walls': 0, 'roundabouts': 0}
    Ses = ctx.session('infra')
    ok = False
    try:
        lvl = rvt.level0(doc)
        for step in todo:
            if ctx.budget.left() < 6:
                break
            if step == 'cuts':
                topo = None
                for t in rvt.collect(doc, rvt.DB.Toposolid) if hasattr(rvt.DB, 'Toposolid') else []:
                    if rvt.tag_of(t) == 'site.terrain':
                        topo = t
                        break
                ftype = rvt.floor_type(doc, 'CK Road Deck 300', 0.30, ctx.mat('road'))
                done_c = st.setdefault('cuts', [])
                left = [c for c in _cut_list(I, G, S, sea_floor) if c['key'] not in done_c]
                for c in left:
                    if out['cuts'] and ctx.budget.left() < 26:
                        break
                    ft_ = ftype
                    if c.get('type'):                   # platform decks: paving instead of road
                        ft_ = rvt.floor_type(doc, c['type'][0], 0.30, ctx.mat(c['type'][1]))
                    f, okc = _excavate(doc, rvt, ctx, c, ft_, lvl, topo)
                    ctx.remember('site.excavation', [f.Id])
                    done_c.append(c['key'])
                    out['cuts'] += 1
                    if not okc:
                        out['cut_fail'].append(c['key'])
                    Ses.tick()
                    ctx.save_state()
                if len([c for c in _cut_list(I, G, S, sea_floor) if c['key'] not in done_c]) == 0:
                    st.setdefault('done', []).append('cuts')
                else:
                    break
            elif step == 'tunnels':
                B = meshes.Batch()
                Tmap = dict((T['id'], T) for T in I.get('tunnels', []))
                for T in I.get('tunnels', []):
                    o = _fspec(S, 'tunnel', T['id'])
                    if o.get('skip'):
                        continue
                    wells = [R['well'] for R in I.get('roundabouts', []) if R.get('well') and
                             R['well']['tunnel'] == T['id']]
                    out['tunnels'] += infra.tunnel_meshes(B, T, G, wells, o)
                for R in I.get('roundabouts', []):
                    if R.get('well') and R['well']['tunnel'] in Tmap:
                        o = _fspec(S, 'well', R['id'])
                        if not o.get('skip'):
                            infra.well_meshes(B, R, Tmap[R['well']['tunnel']], G, o)
                if not B.empty():
                    ctx.remember('site.infra', rvt.ds_from_batch(doc, B, 'road', 'CK Tunnels', 'site.infra', 'tunnels',
                                                                 ctx.mats(list(B.m.keys()))))
                st.setdefault('done', []).append('tunnels')
            elif step == 'walls':
                B = meshes.Batch()
                bx = G.bounds()
                k = 0
                for W in I.get('walls', []):
                    o = _fspec(S, W['kind'], W['id'])
                    if o.get('skip'):
                        continue
                    for part in _clip([tuple(q) for q in W['pts']], bx, 2.0):
                        if infra._plen(part) < 2.0:
                            continue
                        out['walls'] += infra.wall_meshes(B, dict(W, pts=part), G, sea_floor, o)
                    if B.n > 6000:
                        ctx.remember('site.infra', rvt.ds_from_batch(doc, B, 'generic', 'CK Walls', 'site.infra',
                                                                     'walls%d' % k, ctx.mats(list(B.m.keys()))))
                        B = meshes.Batch()
                        k += 1
                if not B.empty():
                    ctx.remember('site.infra', rvt.ds_from_batch(doc, B, 'generic', 'CK Walls', 'site.infra',
                                                                 'walls%d' % k, ctx.mats(list(B.m.keys()))))
                st.setdefault('done', []).append('walls')
            elif step == 'roundabouts':
                B = meshes.Batch()
                for R in I.get('roundabouts', []):
                    o = _fspec(S, 'island', R['id'])
                    if not o.get('skip') and ctx.detail >= 3:
                        out['roundabouts'] += infra.island_meshes(B, R, G, o)
                if not B.empty():
                    ctx.remember('site.infra', rvt.ds_from_batch(doc, B, 'generic', 'CK Roundabouts', 'site.infra',
                                                                 'islands', ctx.mats(list(B.m.keys()))))
                st.setdefault('done', []).append('roundabouts')
        ok = True
    finally:
        Ses.end(ok)
    fin = all(s in st.get('done', []) for s in (steps or STEPS))
    if fin:
        ctx.mark_done('site.infra')
    ctx.save_state()
    out.update({'done': fin, 'left': [s for s in (steps or STEPS) if s not in st.get('done', [])],
                'cuts_total': len(st.get('cuts', [])),
                'next': 'call site.infra again' if not fin else 'site.streets must be rebuilt if it was built before '
                        'site.prepare found the tunnels (clear layers=["site.streets"])'})
    return out


def recut(doc, p=None, prefix=None, **kw):
    """Undo excavations whose key starts with `prefix` (e.g. a tunnel id or 'seawall_w123_a'): deletes their
    floors (Revit restores the Toposolid) and forgets the keys; the next site.infra re-excavates from the current
    spec. Use after changing a tunnel's depth / piece / platform settings."""
    from . import rvt
    if not prefix:
        raise CKError('prefix required (feature id or cut key prefix; see state infra.cuts)')
    ctx = Ctx(doc, p=p)
    ctx.guard()
    ids = []
    keys = []
    for f in rvt.collect(doc, rvt.DB.Floor):
        if rvt.tag_of(f) != 'site.excavation':
            continue
        c = f.get_Parameter(rvt.BIP.ALL_MODEL_INSTANCE_COMMENTS)
        key = ((c.AsString() if c else '') or '').split('|')[-1]
        if key.startswith(prefix):
            ids.append(f.Id)
            keys.append(key)
    with rvt.Tx(doc, 'recut'):
        n = rvt.delete_ids(doc, ids)
    st = ctx.state.setdefault('infra', {})
    st['cuts'] = [k for k in st.get('cuts', []) if not k.startswith(prefix)]
    st['done'] = [s for s in st.get('done', []) if s != 'cuts']
    ctx.mark_done('site.infra', False)
    ctx.save_state()
    return {'deleted': n, 'keys': keys, 'next': 'site.infra (steps=["cuts"]) re-excavates them'}


def info(doc, p=None, kind=None, **kw):
    """Infrastructure features from site.json with ids for refs/infra specs (tunnels + portals, wells, walls)."""
    ctx = Ctx(doc, p=p, need_project=True)
    I = (ctx.site() or {}).get('infra') or {}
    out = {'tunnels': [], 'roundabouts': [], 'walls': [], 'entrances': I.get('entrances', [])}
    for T in I.get('tunnels', []):
        out['tunnels'].append({'id': T['id'], 'name': T['name'], 'tubes': [(t['id'], t['w']) for t in T['tubes']],
                               'portals': [{'id': P['id'], 'p': P['p'], 'w': P['w'], 'ground': P['ground'],
                                            'z_road': P['z_road'], 'ramp_m': [r['L'] for r in P['ramps']]}
                                           for P in T['portals']]})
    for R in I.get('roundabouts', []):
        out['roundabouts'].append({'id': R['id'], 'c': R['c'], 'R': R['R'], 'well': R.get('well')})
    for W in I.get('walls', []):
        if kind and W['kind'] != kind:
            continue
        out['walls'].append(dict((k, W[k]) for k in ('id', 'kind', 'len', 'sea_side', 'high_side', 'z_top', 'z_low',
                                                      'h')))
    return out
