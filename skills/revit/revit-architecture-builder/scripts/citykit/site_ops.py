# CityKit - SITE: fetch real geography (OSM + terrain tiles), prepare, and build in Revit
import os
import json
import math
import time
from .compat import CKError, Rng, hseed, jload, loads
from .core import Ctx
from . import geo, dem, osm, meshes

SITE_LAYERS = ['site.location', 'site.terrain', 'site.landcover', 'site.water', 'site.streets', 'site.infra',
               'site.trees', 'site.context']


# =============================================================================== FETCH
def fetch(doc, p=None, budget=30, refresh=False, source=None, **kw):
    """Download terrain tiles + OpenStreetMap data into the project folder (resumable, cached)."""
    from . import net
    ctx = Ctx(doc, p=p, budget=budget)
    cfg = ctx.cfg
    proj = geo.LocalProj(cfg['lat'], cfg['lon'])
    half = cfg['radius'] * 1.12 + 60
    log = []
    steps = ['dem', 'osm_b', 'osm_g'] + (['dem_land'] if cfg.get('landscape') else [])
    st = ctx.state.setdefault('fetch', {})
    for step in steps:
        if st.get(step) == 'ok' and not refresh:
            continue
        if ctx.budget.left() < 12:
            break
        try:
            if step == 'dem':
                _fetch_tiles(ctx, net, proj, half, 'dem', dem.pick_zoom(cfg['lat'], half), log)
            elif step == 'dem_land':
                hl = float(cfg['landscape']) * 1000.0
                _fetch_tiles(ctx, net, proj, hl, 'dem_land', dem.pick_zoom(cfg['lat'], hl, 9, 25.0), log)
            else:
                _fetch_osm(ctx, net, proj, half, step, log, source)
            st[step] = 'ok'
        except Exception as e:
            st[step] = 'err: %s' % str(e)[:160]
            log.append('%s failed: %s' % (step, str(e)[:160]))
        ctx.save_state()
    pending = [s for s in steps if st.get(s) != 'ok']
    out = {'fetch': dict((k, v) for k, v in st.items()), 'log': log[-6:], 'done': not pending}
    out['next'] = 'site.prepare' if not pending else 'call site.fetch again (pending: %s)' % ', '.join(pending)
    return out


def _fetch_tiles(ctx, net, proj, half, key, z, log):
    s, w, n, e = proj.bbox_ll(half)
    x0, x1, y0, y1 = dem.tile_range(s, w, n, e, z)
    tdir = os.path.join(ctx.dir, key)
    if not os.path.isdir(tdir):
        os.makedirs(tdir)
    got = 0
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            fp = os.path.join(tdir, '%d_%d_%d.png' % (z, tx, ty))
            if os.path.exists(fp) and os.path.getsize(fp) > 1000:
                continue
            if ctx.budget.left() < 6:
                raise CKError('budget - call again')
            last = None
            for url in dem.TERRARIUM_URLS:
                try:
                    data = net.get_bytes(url.format(z=z, x=tx, y=ty), 20)
                    net.save_bytes(fp, data)
                    got += 1
                    last = None
                    break
                except Exception as ex:
                    last = ex
            if last is not None:
                raise last
    ctx.state.setdefault('tiles', {})[key] = [z, x0, x1, y0, y1]
    log.append('%s: z%d tiles %dx%d (+%d new)' % (key, z, x1 - x0 + 1, y1 - y0 + 1, got))


def _sources(half):
    src = [('overpass', u) for u in osm.OVERPASS]
    if (2 * half) ** 2 <= 2.6e7:
        src.insert(0, ('osmapi', osm.OSM_API_MAP))
    return src


def _api_tiles(proj, half, side=700.0):
    n = max(1, int(math.ceil(2 * half / side)))
    step = 2 * half / n
    out = []
    for j in range(n):
        for i in range(n):
            x0 = -half + i * step
            y0 = -half + j * step
            s, w = proj.ll(x0, y0)
            nn, e = proj.ll(x0 + step, y0 + step)
            out.append((s, w, nn, e))
    return out


def _fetch_api(ctx, net, proj, half, log, tmo):
    """OSM API /map in tiles (each < 50k nodes), merged and de-duplicated. Resumable."""
    st = ctx.state.setdefault('fetch', {})
    tiles = _api_tiles(proj, half)
    done = ctx.state.setdefault('api_tiles', [])
    for k, (s, w, n, e) in enumerate(tiles):
        if k in done:
            continue
        if ctx.budget.left() < 10:
            raise CKError('budget - call site.fetch again (%d/%d tiles)' % (len(done), len(tiles)))
        xml = net.get_text(osm.OSM_API_MAP.format(w=w, s=s, e=e, n=n), max(8, min(tmo, ctx.budget.left() - 6)))
        els = net.osm_xml_to_elements(xml)
        net.write_text(ctx.path('osm_api_%d.json' % k), json.dumps({'elements': els}))
        done.append(k)
        ctx.save_state()
    seen = set()
    allel = []
    for k in range(len(tiles)):
        d = loads(net.read_text(ctx.path('osm_api_%d.json' % k)))
        for el in d.get('elements', []):
            key = (el.get('type'), el.get('id'))
            if key in seen:
                continue
            seen.add(key)
            allel.append(el)
    net.write_text(ctx.path('osm_api.json'), json.dumps({'elements': allel, 'source': 'osm_api'}))
    for k in range(len(tiles)):
        try:
            os.remove(ctx.path('osm_api_%d.json' % k))
        except Exception:
            pass
    st['osm_api'] = 'ok'
    st['osm_b'] = st['osm_g'] = 'ok'
    log.append('osm: %d elements from api.openstreetmap.org (%d tiles)' % (len(allel), len(tiles)))


def _fetch_osm(ctx, net, proj, half, key, log, prefer=None):
    """OSM API first (tiled, reliable), then public Overpass mirrors, rotating across calls."""
    s, w, n, e = proj.bbox_ll(half)
    st = ctx.state.setdefault('fetch', {})
    if st.get('osm_api') == 'ok':
        return
    q = osm.query_buildings(s, w, n, e) if key == 'osm_b' else osm.query_ground(s, w, n, e)
    srcs = _sources(half)
    tries = ctx.state.setdefault('osm_try', {})
    if prefer:
        for i, (kd, u) in enumerate(srcs):
            if prefer in (kd, u) or prefer in u:
                tries[key] = i
                break
    err = None
    while ctx.budget.left() > 12:
        i = tries.get(key, 0)
        kind, url = srcs[i % len(srcs)]
        tmo = max(10, min(30, ctx.budget.left() - 6))
        host = url.split('/')[2]
        try:
            if kind == 'osmapi':
                _fetch_api(ctx, net, proj, half, log, tmo)
                return
            tries[key] = i + 1
            txt = net.post_text(url, 'data=' + net.urlenc(q), tmo)
            if not txt.lstrip().startswith('{'):
                raise CKError('non-JSON answer: %s' % txt[:80].replace('\n', ' '))
            d = loads(txt)
            if not d.get('elements') and 'error' in (d.get('remark') or '').lower():
                raise CKError(d['remark'][:120])
            net.write_text(ctx.path(key + '.json'), txt)
            log.append('%s: %d elements from %s' % (key, len(d.get('elements', [])), host))
            return
        except CKError as ex:
            if 'budget' in str(ex):
                raise
            err = ex
            tries[key] = i + 1
            log.append('%s: %s failed (%s)' % (key, host, str(ex)[:80]))
        except Exception as ex:
            err = ex
            tries[key] = i + 1
            log.append('%s: %s failed (%s)' % (key, host, str(ex)[:80]))
    raise CKError('OSM servers busy (%s) - call site.fetch again (next server is tried automatically)'
                  % str(err)[:100])


# =============================================================================== PREPARE
def prepare(doc, p=None, budget=30, cell=None, **kw):
    """Decode terrain + parse OSM into local features, then plan every building (no Revit changes)."""
    from . import net
    from .plan import plan_city, summary
    ctx = Ctx(doc, p=p, budget=budget)
    cfg = ctx.cfg
    st = ctx.style()
    proj = geo.LocalProj(cfg['lat'], cfg['lon'])
    half = cfg['radius'] * 1.12 + 60
    t0 = time.time()
    mos = _mosaic(ctx, net, 'dem')
    if mos is None:
        raise CKError('terrain tiles missing - run site.fetch')
    cell = float(cell or cfg.get('cell') or max(4.0, min(15.0, round(2 * half / 140.0, 1))))
    g = dem.build_grid(mos.elev_ll, proj, half, cell, passes=1)
    if g['miss'] > len(g['h']) * 0.05:
        ctx.notes.append('terrain: %d samples missing' % g['miss'])
    ctx.save('terrain.json', g)
    tdem = round(time.time() - t0, 1)
    if cfg.get('landscape'):
        mosl = _mosaic(ctx, net, 'dem_land')
        if mosl is not None:
            hl = float(cfg['landscape']) * 1000.0
            k = max(2, int(round(30.0 / cell)))
            gl = dem.build_grid(mosl.elev_ll, proj, hl, cell * k, zref=g['zref'], passes=1)
            gl['k'] = k
            ctx.save('landscape.json', gl)
    tm = {'dem': tdem}
    t1 = time.time()
    els = []
    for key in ('osm_api', 'osm_b', 'osm_g'):
        fp = ctx.path(key + '.json')
        if os.path.exists(fp):
            d = loads(net.read_text(fp))
            els.extend(d.get('elements', []))
            if key == 'osm_api' and els:
                break
    if not els:
        raise CKError('no OSM data - run site.fetch')
    tm['load'] = round(time.time() - t1, 1)
    t1 = time.time()
    F = osm.parse(els, proj, half, st.get('streets'))
    tm['parse'] = round(time.time() - t1, 1)
    t1 = time.time()
    fixes = {}
    for b in F['buildings']:
        ring, how = geo.repair_ring([tuple(q) for q in b['outer']])
        fixes[how] = fixes.get(how, 0) + 1
        b['outer'] = [[round(x, 2), round(y, 2)] for x, y in ring] if len(ring) >= 3 else []
    ctx.notes.append('outlines: %s' % ', '.join('%s=%d' % kv for kv in sorted(fixes.items())))
    gx0, gy0 = g['x0'] + 1.0, g['y0'] + 1.0
    gx1, gy1 = g['x0'] + (g['nx'] - 1) * g['dx'] - 1.0, g['y0'] + (g['ny'] - 1) * g['dx'] - 1.0

    def _inside(ring):
        return all(gx0 <= q[0] <= gx1 and gy0 <= q[1] <= gy1 for q in ring)
    F['buildings'] = [b for b in F['buildings'] if len(b['outer']) >= 3 and abs(geo.area(b['outer'])) >= 4.0
                      and _inside(b['outer'])]
    for key in ('green', 'areas', 'water_polys'):
        F[key] = [a for a in F.get(key, []) if any(gx0 <= q[0] <= gx1 and gy0 <= q[1] <= gy1 for q in a['poly'])]
    _dedupe_buildings(F)
    n_outl = _resolve_parts(F)
    if n_outl:
        ctx.notes.append('outlines replaced by their 3D parts: %d' % n_outl)
    tm['repair'] = round(time.time() - t1, 1)
    t1 = time.time()
    coast = _apply_coast(g, F)
    ctx.save('terrain.json', g)
    tm['coast'] = round(time.time() - t1, 1)
    t1 = time.time()
    from . import infra
    try:
        F['infra'] = infra.features(F, g)
    except Exception as e:                      # never block a site on infrastructure
        F['infra'] = {}
        ctx.notes.append('infrastructure skipped: %s' % str(e)[:120])
    tm['infra'] = round(time.time() - t1, 1)
    t1 = time.time()
    ctx.save('site.json', F)
    tm['save'] = round(time.time() - t1, 1)
    t1 = time.time()
    G = dem.Grid(g)
    recs = plan_city(F['buildings'], G, st, focus=cfg.get('focus') or (0, 0), old=cfg.get('old_town'),
                     lod=cfg.get('lod'), lod_order=cfg.get('order', 'radial'))
    ctx.save('plan.json', recs)
    tm['plan'] = round(time.time() - t1, 1)
    ctx.state['prepared'] = time.strftime('%Y-%m-%d %H:%M')
    ctx.save_state()
    zs = g['h']
    out = {'zref': g['zref'], 'z_range': [round(min(zs), 1), round(max(zs), 1)], 'cell': cell,
           'grid': [g['nx'], g['ny']], 'timing': tm, 'coast': coast,
           'counts': dict((k, len(v)) for k, v in F.items() if k != 'infra'), 'plan': summary(recs),
           'infra': infra.summary(F.get('infra') or {}), 'notes': ctx.notes,
           'next': 'site.build (after newdoc)'}
    if len(F['buildings']) < 30:
        out['warning'] = 'few OSM buildings here - consider struct.plan with synthetic=True or a larger radius'
    return out


def _mosaic(ctx, net, key):
    tl = ctx.state.get('tiles', {}).get(key)
    if not tl:
        return None
    z, x0, x1, y0, y1 = tl
    m = dem.Mosaic(z)
    tdir = os.path.join(ctx.dir, key)
    for tx in range(x0, x1 + 1):
        for ty in range(y0, y1 + 1):
            fp = os.path.join(tdir, '%d_%d_%d.png' % (z, tx, ty))
            if os.path.exists(fp):
                w, h, buf = net.decode_png_bgra(fp)
                m.add(tx, ty, dem.decode_terrarium_bgra(buf, w, h))
    return m


SEA_FLOOR = -1.0      # metres below sea level for sea nodes (keeps the water surface clear of the terrain)
LAND_MIN = 0.6        # land next to a mapped coastline never dips below this (m above sea level)
SEA_SURFACE = 0.3     # water surface (m above sea level)
DEM_SEA = -10.0       # without a mapped coastline, DEM cells this far below sea level are sea (bathymetry)


def _apply_coast(g, F):
    """Cut the terrain along the OSM coastline. Sea nodes drop to SEA_FLOOR (this also removes DEM
    bathymetry spikes); land nodes near the coast stay above sea level. The mask is stored in the grid as
    g['sea'] for site.water. Heights in g are relative to g['zref'] (absolute sea level = -zref)."""
    zr = float(g['zref'])
    h = g['h']
    lines = [c['pts'] for c in F.get('coast') or [] if len(c.get('pts') or []) >= 2]
    mask = geo.sea_mask(g['nx'], g['ny'], g['x0'], g['y0'], g['dx'], lines) if lines else None
    src = 'osm coastline'
    if mask is None or '1' not in mask:
        mask = ''.join('1' if (v + zr) < DEM_SEA else '0' for v in h)
        src = 'dem bathymetry' if '1' in mask else 'none'
    n = 0
    if '1' in mask:
        floor = -zr + SEA_FLOOR
        lmin = -zr + LAND_MIN
        for q in range(len(h)):
            if mask[q] == '1':
                h[q] = min(h[q], floor)
                n += 1
            elif lines and h[q] < lmin:
                h[q] = lmin
        g['sea'] = mask
    else:
        g.pop('sea', None)
    return {'source': src, 'sea_nodes': n, 'of': len(h)}


def _resolve_parts(F):
    """OSM Simple-3D rule: when a building outline is covered by its own building:part polygons, the
    parts describe the 3D shape and the outline is only a 2D footprint. Drop such outlines; the parts
    inherit their name / wikidata / amenity / religion so landmark detection still sees them."""
    parts = [b for b in F['buildings'] if (b.get('tags') or {}).get('building:part')
             and not (b.get('tags') or {}).get('building')]
    if not parts:
        return 0
    idx = geo.GridIndex(30.0)
    for p in parts:
        c = geo.centroid(p['outer'])
        idx.insert((p, c, abs(geo.area(p['outer']))), (c[0], c[1], c[0], c[1]))
    keep = []
    dropped = 0
    inherit = ('name', 'name:en', 'name:fr', 'wikidata', 'wikipedia', 'amenity', 'religion', 'historic',
               'architect', 'start_date')
    for b in F['buildings']:
        tg = b.get('tags') or {}
        if not tg.get('building') or tg.get('building:part'):
            keep.append(b)
            continue
        bb = geo.bbox(b['outer'])
        inside = [it for it in idx.query(bb)
                  if geo.point_in_poly(it[1][0], it[1][1], b['outer'])]
        if inside and sum(it[2] for it in inside) >= 0.5 * abs(geo.area(b['outer'])):
            for it in inside:
                pt = it[0].setdefault('tags', {})
                for k in inherit:
                    if k in tg and k not in pt:
                        pt[k] = tg[k]
            dropped += 1
            continue
        keep.append(b)
    F['buildings'] = keep
    return dropped


def _dedupe_buildings(F):
    idx = geo.GridIndex(30.0)
    keep = []
    for b in sorted(F['buildings'], key=lambda b: -abs(geo.area(b['outer']))):
        c = geo.centroid(b['outer'])
        dup = False
        for o in idx.query_pt(c[0], c[1], 1.0):
            if geo.point_in_poly(c[0], c[1], o['outer']):
                oc = geo.centroid(o['outer'])
                if geo.dist(c, oc) < 1.0 and abs(abs(geo.area(o['outer'])) - abs(geo.area(b['outer']))) < 0.15 * abs(
                        geo.area(o['outer'])):
                    dup = True
                    break
        if not dup:
            keep.append(b)
            idx.insert(b, geo.bbox(b['outer']))
    F['buildings'] = keep


# =============================================================================== BUILD (all layers)
def build(doc, p=None, budget=30, live=True, layers=None, force=False, **kw):
    """Build every site layer in order (resumable). Call repeatedly until done=true."""
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    todo = [l for l in (layers or SITE_LAYERS) if not ctx.done(l)]
    report = {}
    for lay in todo:
        if ctx.budget.left() < 8:
            break
        fn = globals()[lay.split('.')[1]]
        t0 = time.time()
        r = fn(doc, _ctx=ctx, **kw)
        report[lay] = dict((k, v) for k, v in r.items() if k in ('n', 'progress', 'done', 'mode', 'note', 'tris',
                                                                 'steps', 'subdivisions'))
        report[lay]['t'] = round(time.time() - t0, 1)
        if not r.get('done', True):
            break
    ctx.save_state()
    left = [l for l in (layers or SITE_LAYERS) if not ctx.done(l)]
    return {'report': report, 'done': not left, 'left': left,
            'next': 'call site.build again' if left else 'struct.build (or render.look to inspect)'}


def _ctx_from(doc, kw, p=None, budget=30, live=True, force=False):
    c = kw.pop('_ctx', None)
    if c is None:
        c = Ctx(doc, p=p, budget=budget, live=live, force=force)
        c.guard()
    return c


# =============================================================================== LAYERS
def location(doc, p=None, **kw):
    from . import rvt
    ctx = _ctx_from(doc, kw, p)
    cfg = ctx.cfg
    with rvt.Tx(doc, 'site location'):
        sl = doc.SiteLocation
        sl.Latitude = math.radians(cfg['lat'])
        sl.Longitude = math.radians(cfg['lon'])
        try:
            sl.TimeZone = float(cfg.get('tz', 0))
        except Exception:
            pass
        try:
            if cfg.get('place'):
                sl.PlaceName = cfg['place'][:60]
        except Exception:
            pass
        rvt.level0(doc)
    ctx.mark_done('site.location')
    ctx.save_state()
    return {'done': True, 'lat': cfg['lat'], 'lon': cfg['lon']}


def _terrain_mode(doc, cfg):
    from . import rvt
    m = cfg.get('terrain_mode', 'auto')
    if m != 'auto':
        return m
    if hasattr(rvt.DB, 'Toposolid'):
        return 'toposolid'
    if hasattr(rvt.DB, 'Architecture') and hasattr(rvt.DB.Architecture, 'TopographySurface'):
        return 'toposurface'
    return 'mesh'


def terrain(doc, p=None, mode=None, **kw):
    """Native Toposolid (2024+) / TopographySurface (<=2023) / DirectShape mesh from the DEM grid."""
    from . import rvt
    DB = rvt.DB
    List = rvt.List
    ctx = _ctx_from(doc, kw, p)
    G = ctx.grid()
    cfg = ctx.cfg
    mode = mode or _terrain_mode(doc, cfg)
    S = ctx.session('terrain')
    ok = False
    try:
        lvl = rvt.level0(doc)
        gid = ctx.mat('ground')
        ids = []
        if mode in ('toposolid', 'toposurface'):
            pts = List[DB.XYZ]()
            for j in range(G.ny):
                y = G.y0 + j * G.dx
                for i in range(G.nx):
                    pts.Add(rvt.xyz(G.x0 + i * G.dx, y, G.node(i, j)))
            if mode == 'toposolid':
                tt = rvt.topo_type(doc, 'CK Terrain', 3.0, gid)
                base = rvt.base_level(doc, 'CK Terrain Base', min(G.h) - 3.0)
                el = DB.Toposolid.Create(doc, pts, tt.Id, base.Id)
                if cfg.get('smooth_terrain', False):
                    try:
                        el.SetSmoothedSurface(doc, True)
                    except Exception:
                        pass
            else:
                el = DB.Architecture.TopographySurface.Create(doc, pts)
                try:
                    el.get_Parameter(rvt.BIP.MATERIAL_ID_PARAM).Set(gid)
                except Exception:
                    pass
            rvt.tag(el, 'site.terrain', 'main')
            ids.append(el.Id)
        else:
            B = meshes.Batch()
            meshes.terrain_tris(B, G, range(G.nx - 1), range(G.ny - 1), _slope_mat())
            ids += rvt.ds_from_batch(doc, B, 'terrain', 'CK Terrain', 'site.terrain', 'mesh',
                                     ctx.mats(['ground', 'grass', 'scrub', 'rock']))
        if cfg.get('landscape'):
            ids += _landscape(ctx, rvt)
        ctx.remember('site.terrain', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.mark_done('site.terrain')
    ctx.save_state()
    return {'done': True, 'mode': mode, 'n': len(ids), 'points': G.nx * G.ny}


def _slope_mat(rock=0.85, scrub=0.45):
    def f(a, b, c):
        s = meshes.tri_slope(a, b, c)
        if s > rock:
            return 'rock'
        if s > scrub:
            return 'scrub'
        return 'ground'
    return f


def _landscape(ctx, rvt):
    """Coarse terrain ring around the native site terrain (DirectShape mesh, slope-coloured)."""
    gl = ctx.load('landscape.json')
    if not gl:
        return []
    G = ctx.grid()
    L = dem.Grid(gl)
    bx0, by0, bx1, by1 = G.bounds()
    B = meshes.Batch()
    mf = _slope_mat(0.75, 0.35)
    for j in range(L.ny - 1):
        for i in range(L.nx - 1):
            x0 = L.x0 + i * L.dx
            y0 = L.y0 + j * L.dx
            x1 = x0 + L.dx
            y1 = y0 + L.dx
            if x0 >= bx0 - 1e-6 and x1 <= bx1 + 1e-6 and y0 >= by0 - 1e-6 and y1 <= by1 + 1e-6:
                continue
            if x1 > bx0 and x0 < bx1 and y1 > by0 and y0 < by1:
                # cell overlapping the site boundary: fan to the fine boundary points
                _seam_cell(B, L, G, i, j, mf)
                continue
            p00 = (x0, y0, L.node(i, j))
            p10 = (x1, y0, L.node(i + 1, j))
            p11 = (x1, y1, L.node(i + 1, j + 1))
            p01 = (x0, y1, L.node(i, j + 1))
            B.tri(p00, p10, p11, mf(p00, p10, p11))
            B.tri(p00, p11, p01, mf(p00, p11, p01))
    return rvt.ds_from_batch(ctx.doc, B, 'terrain', 'CK Landscape', 'site.terrain', 'land',
                             ctx.mats(['ground', 'scrub', 'rock']), max_tris=20000)


def _seam_cell(B, L, G, i, j, mf):
    """Triangulate the part of a coarse cell outside the fine grid as a polygon (convex pieces)."""
    x0 = L.x0 + i * L.dx
    y0 = L.y0 + j * L.dx
    x1 = x0 + L.dx
    y1 = y0 + L.dx
    bx0, by0, bx1, by1 = G.bounds()
    cell = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    inner = (max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1))
    pieces = []
    if inner[0] > x0:
        pieces.append([(x0, y0), (inner[0], y0), (inner[0], y1), (x0, y1)])
    if inner[2] < x1:
        pieces.append([(inner[2], y0), (x1, y0), (x1, y1), (inner[2], y1)])
    if inner[1] > y0:
        pieces.append([(inner[0], y0), (inner[2], y0), (inner[2], inner[1]), (inner[0], inner[1])])
    if inner[3] < y1:
        pieces.append([(inner[0], inner[3]), (inner[2], inner[3]), (inner[2], y1), (inner[0], y1)])

    def zf(x, y):
        if bx0 - 1e-6 <= x <= bx1 + 1e-6 and by0 - 1e-6 <= y <= by1 + 1e-6:
            return G.zt(x, y)
        return L.z(x, y)
    for pc in pieces:
        ring = []
        for k in range(4):
            a = pc[k]
            b = pc[(k + 1) % 4]
            ring.append(a)
            on_edge = (abs(a[0] - b[0]) < 1e-6 and (abs(a[0] - bx0) < 1e-6 or abs(a[0] - bx1) < 1e-6)) or \
                      (abs(a[1] - b[1]) < 1e-6 and (abs(a[1] - by0) < 1e-6 or abs(a[1] - by1) < 1e-6))
            if on_edge:
                L2 = geo.dist(a, b)
                m = int(round(L2 / G.dx))
                for s in range(1, m):
                    t = float(s) / m
                    ring.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        if abs(geo.area(ring)) < 1e-6:
            continue
        for (ia, ib, ic) in geo.ear_clip(ring):
            pa = (ring[ia][0], ring[ia][1], zf(*ring[ia]))
            pb = (ring[ib][0], ring[ib][1], zf(*ring[ib]))
            pcc = (ring[ic][0], ring[ic][1], zf(*ring[ic]))
            B.tri(pa, pb, pcc, mf(pa, pb, pcc))


def landcover(doc, p=None, **kw):
    """Green areas, plazas and lakes: Toposolid sub-divisions (native) or draped patches."""
    from . import rvt
    DB = rvt.DB
    ctx = _ctx_from(doc, kw, p)
    site = ctx.site()
    G = ctx.grid()
    bx = G.bounds()
    mode = _terrain_mode(doc, ctx.cfg)
    host = None
    if mode == 'toposolid':
        for i in ctx.state.get('ids', {}).get('site.terrain', []):
            e = doc.GetElement(rvt.mkid(i))
            if e is not None and isinstance(e, DB.Toposolid):
                host = e
                break
    items = []
    for gpoly in site.get('green', []):
        items.append((gpoly['cls'] if gpoly['cls'] in ('grass', 'forest', 'farm', 'scrub', 'rock', 'sand',
                                                       'cemetery') else 'grass', gpoly['poly']))
    for a in site.get('areas', []):
        items.append(('plaza', a['poly']))
    for wpoly in site.get('water_polys', []):
        items.append(('water', wpoly['poly']))
    cur = ctx.cursor('site.landcover')
    S = ctx.session('landcover')
    ok = False
    n = 0
    sub_ok = 0
    B = meshes.Batch()
    order = {'farm': 0, 'grass': 1, 'scrub': 1, 'forest': 2, 'sand': 2, 'rock': 2, 'cemetery': 3, 'plaza': 4,
             'water': 5}
    items.sort(key=lambda it: order.get(it[0], 3))
    try:
        types = {}
        k = cur
        while k < len(items):
            if ctx.budget.over(0.6):
                break
            cls, poly = items[k]
            k += 1
            ring = geo.clip_rect(poly, bx[0] + 0.5, bx[1] + 0.5, bx[2] - 0.5, bx[3] - 0.5)
            if len(ring) < 3 or abs(geo.area(ring)) < 20:
                continue
            ring = geo.clean_ring(ring, 0.4, 2.0)
            if len(ring) < 3:
                continue
            done = False
            if host is not None:
                try:
                    if cls not in types:
                        types[cls] = rvt.topo_type(doc, 'CK Terrain %s' % cls.title(), 3.0, ctx.mat(cls))
                    sd = host.CreateSubDivision(doc, types[cls].Id, rvt.loops([geo.ccw(ring)]))
                    rvt.tag(sd, 'site.landcover', cls)
                    ctx.remember('site.landcover', [sd.Id])
                    sub_ok += 1
                    done = True
                except Exception:
                    done = False
            if not done:
                off = 0.05 if cls != 'water' else 0.08
                meshes.drape_poly(B, ring, G.zmax_tri, off, cls, max_edge=max(4.0, G.dx * 0.7))
            n += 1
            S.tick()
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'site', 'CK Landcover', 'site.landcover', 'patch%d' % cur,
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('site.landcover', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('site.landcover', k)
    fin = k >= len(items)
    if fin:
        ctx.mark_done('site.landcover')
    ctx.save_state()
    return {'done': fin, 'n': n, 'subdivisions': sub_ok, 'progress': '%d/%d' % (k, len(items))}


def water(doc, p=None, **kw):
    """Rivers and streams as ribbons that always flow downhill."""
    from . import rvt
    ctx = _ctx_from(doc, kw, p)
    site = ctx.site()
    G = ctx.grid()
    bx = G.bounds()
    B = meshes.Batch()
    S = ctx.session('water')
    ok = False
    n = 0
    try:
        for wl in site.get('water_lines', []):
            pts = _clip_line(wl['pts'], bx)
            for part in pts:
                if geo.polyline_length(part) < 4:
                    continue
                dense = geo.densify(part, 3.0)
                w = float(wl.get('w', 3.0))
                zs = []
                for (x, y) in dense:
                    zc = G.zt(x, y)
                    zs.append(min(zc, G.zt(x + w * 0.5, y), G.zt(x - w * 0.5, y), G.zt(x, y + w * 0.5),
                                  G.zt(x, y - w * 0.5)))
                for i in range(1, len(zs)):
                    zs[i] = min(zs[i], zs[i - 1] + 0.02)
                meshes.ribbon(B, dense, zs, w, 'water', top_off=0.12, skirt=0.8, side_mat='sand', zfn=G.zt)
                n += 1
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'water', 'CK Water', 'site.water', 'rivers', ctx.mats(['water', 'sand']))
            ctx.remember('site.water', ids)
        sea = _sea_mesh(ctx.load('terrain.json'))
        if not sea.empty():
            ids = rvt.ds_from_batch(doc, sea, 'water', 'CK Sea', 'site.water', 'sea', ctx.mats(['water']))
            ctx.remember('site.water', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.mark_done('site.water')
    ctx.save_state()
    return {'done': True, 'n': n, 'sea_quads': sea.n if sea is not None else 0}


def _sea_mesh(g):
    """Sea surface only over sea nodes (row runs merged into quads), never over inland low ground.
    Quads reach one cell into the shore so the water meets the terrain slope without gaps; land nodes stay
    above the surface (see _apply_coast)."""
    B = meshes.Batch()
    mask = (g or {}).get('sea')
    if not mask or '1' not in mask:
        return B
    nx, ny, dx = int(g['nx']), int(g['ny']), float(g['dx'])
    x0, y0 = float(g['x0']), float(g['y0'])
    xmax, ymax = x0 + (nx - 1) * dx, y0 + (ny - 1) * dx
    z = -float(g['zref']) + SEA_SURFACE
    for j in range(ny):
        i = 0
        row = mask[j * nx:(j + 1) * nx]
        while i < nx:
            if row[i] != '1':
                i += 1
                continue
            i0 = i
            while i < nx and row[i] == '1':
                i += 1
            xa = max(x0, x0 + (i0 - 1) * dx)
            xb = min(xmax, x0 + i * dx)
            ya = max(y0, y0 + (j - 1) * dx)
            yb = min(ymax, y0 + (j + 1) * dx)
            B.quad((xa, ya, z), (xb, ya, z), (xb, yb, z), (xa, yb, z), 'water')
    return B


def _clip_line(pts, bx, margin=1.0):
    parts = []
    cur = []
    for p in pts:
        inside = bx[0] + margin <= p[0] <= bx[2] - margin and bx[1] + margin <= p[1] <= bx[3] - margin
        if inside:
            cur.append((p[0], p[1]))
        else:
            if len(cur) >= 2:
                parts.append(cur)
            cur = []
    if len(cur) >= 2:
        parts.append(cur)
    return parts


def streets(doc, p=None, steps=None, **kw):
    """Streets as draped ribbons; steep pedestrian alleys become real stairs (style steps_slope)."""
    from . import rvt
    ctx = _ctx_from(doc, kw, p)
    site = ctx.site()
    G = ctx.grid()
    st = ctx.style()
    bx = G.bounds()
    plan = ctx.load('plan.json', [])
    rmid = _lod_radius(plan, 2)
    focus = ctx.cfg.get('focus') or [0, 0]
    allow_steps = st.get('steps_slope', 0.1) if steps is None else (st.get('steps_slope', 0.1) if steps else 99)
    lst = sorted(site.get('streets', []), key=lambda s: geo.dist(s['pts'][len(s['pts']) // 2], focus))
    from . import infra as _inf
    I = site.get('infra') or {}
    ramp_ids = set(sid for T in I.get('tunnels', []) for P in T['portals'] for r in P['ramps'] for sid in r['streets'])
    cur = ctx.cursor('site.streets')
    S = ctx.session('streets')
    ok = False
    n = 0
    nsteps = 0
    k = cur
    B = meshes.Batch()
    part = 0
    try:
        while k < len(lst):
            if ctx.budget.over(0.6):
                break
            s = lst[k]
            k += 1
            for seg in _clip_line(s['pts'], bx, 2.0):
                if geo.polyline_length(seg) < 1.5:
                    continue
                w = float(s['w'])
                ped = s.get('ped')
                mid = seg[len(seg) // 2]
                near = geo.dist(mid, focus) <= rmid + 40
                mat = 'street' if ped else 'road'
                dense = geo.densify(seg, 0.45 if (ped and near) else 2.5)
                zs = [G.zmax_tri(x, y) for (x, y) in dense]
                zs = _smooth1d(zs, 2 if not ped else 1)
                if s['id'] in ramp_ids:              # tunnel approach: the road dives into its trench
                    zs = [z - _inf.ramp_drop(I, s['id'], p) for z, p in zip(zs, dense)]
                L = geo.polyline_length(seg)
                rise = abs(zs[-1] - zs[0])
                slope = rise / max(L, 0.1)
                if ped and near and (s['kind'] == 'steps' or slope > allow_steps):
                    nsteps += meshes.stairs(B, dense, zs, w, 'steps', 'riser', h=0.16, top_off=0.07)
                else:
                    meshes.ribbon(B, dense, zs, w, mat, top_off=0.07 if ped else 0.10, skirt=0.45,
                                  side_mat='curb', zfn=G.zt)
                n += 1
            if B.n > 6000:
                ids = rvt.ds_from_batch(doc, B, 'road', 'CK Streets', 'site.streets', '%d_%d' % (cur, part),
                                        ctx.mats(list(B.m.keys())))
                ctx.remember('site.streets', ids)
                B = meshes.Batch()
                part += 1
                S.tick()
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'road', 'CK Streets', 'site.streets', '%d_%d' % (cur, part),
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('site.streets', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('site.streets', k)
    fin = k >= len(lst)
    if fin:
        ctx.mark_done('site.streets')
    ctx.save_state()
    return {'done': fin, 'n': n, 'steps': nsteps, 'progress': '%d/%d' % (k, len(lst))}


def infra(doc, p=None, **kw):
    """Tunnels (ramps, portals, light wells), sea / retaining walls, breakwaters, roundabout islands."""
    from .infra_ops import build as _build
    return _build(doc, p=p, **kw)


def _smooth1d(zs, r):
    if r <= 0 or len(zs) < 3:
        return zs
    out = []
    n = len(zs)
    for i in range(n):
        a = max(0, i - r)
        b = min(n, i + r + 1)
        out.append(sum(zs[a:b]) / float(b - a))
    return out


def _lod_radius(plan, lod):
    ds = [r['d'] for r in plan if r['lod'] >= lod]
    return max(ds) if ds else 0.0


def _tree_points(ctx, site, G, max_trees, density):
    """Candidate tree positions (x, y, species weights or None): the max_trees nearest the focus."""
    bx = G.bounds()
    bidx = geo.GridIndex(25.0)
    for b in site.get('buildings', []):
        bidx.insert(b['outer'], geo.bbox(b['outer']))
    sidx = geo.GridIndex(25.0)
    for s in site.get('streets', []):
        for i in range(len(s['pts']) - 1):
            seg = (s['pts'][i], s['pts'][i + 1], s['w'])
            sidx.insert(seg, geo.bbox([s['pts'][i], s['pts'][i + 1]]))

    def free(x, y, r=1.0):
        if not (bx[0] + 2 <= x <= bx[2] - 2 and bx[1] + 2 <= y <= bx[3] - 2):
            return False
        for poly in bidx.query_pt(x, y, r):
            if geo.point_in_poly(x, y, poly):
                return False
        for (a, b, w) in sidx.query_pt(x, y, 6.0):
            d, _ = geo.seg_dist((x, y), a, b)
            if d < w * 0.5 + r:
                return False
        return True
    pts = []
    for t in site.get('trees', []):
        x, y = t['p']
        if free(x, y, 0.5):
            pts.append((x, y, None))
    veg = ctx.load(os.path.join('refs', 'vegetation.json'), None) if ctx.detail >= 4 else None
    if veg:                     # canopies and low planting read from the aerial (connector site_refs_start)
        near = set((int(q[0] // 3.0), int(q[1] // 3.0)) for q in pts)
        for x, y in veg.get('trees', []):
            if (int(x // 3.0), int(y // 3.0)) not in near and free(x, y, 0.8):
                pts.append((x, y, None))
        for x, y in veg.get('shrubs', []):
            if free(x, y, 0.6):
                pts.append((x, y, {'shrub': 100}))
    dens = {'forest': 1 / 70.0, 'park': 1 / 160.0, 'grass': 1 / 900.0, 'orchard': 1 / 55.0, 'scrub': 1 / 120.0,
            'cemetery': 1 / 140.0, 'farm': 1 / 1500.0}
    kinds = {'forest': {'pine': 50, 'broadleaf': 50}, 'orchard': {'olive': 100}, 'cemetery': {'cypress': 100},
             'scrub': {'shrub': 70, 'olive': 30}}
    for gpoly in site.get('green', []):
        dd = dens.get(gpoly['cls'], 0) * density
        if dd <= 0:
            continue
        ring = gpoly['poly']
        a = abs(geo.area(ring))
        n = int(a * dd)
        if n <= 0:
            continue
        rng = Rng(hseed(gpoly['id']))
        x0, y0, x1, y1 = geo.bbox(ring)
        tries = 0
        made = 0
        while made < n and tries < n * 4:
            tries += 1
            x = rng.uniform(x0, x1)
            y = rng.uniform(y0, y1)
            if geo.point_in_poly(x, y, ring) and free(x, y, 1.0):
                pts.append((x, y, kinds.get(gpoly['cls'])))
                made += 1
    if len(pts) > max_trees:
        focus = ctx.cfg.get('focus') or [0, 0]
        pts.sort(key=lambda q: geo.dist((q[0], q[1]), focus))
        pts = pts[:max_trees]
    return pts


def trees(doc, p=None, max_trees=3500, density=1.0, **kw):
    """OSM trees + vegetation scattered in parks, orchards, forests, cemeteries (style species)."""
    from . import rvt
    ctx = _ctx_from(doc, kw, p)
    site = ctx.site()
    G = ctx.grid()
    st = ctx.style()
    sp = st.get('trees', {'broadleaf': 100})
    # the scatter covers every forest of the landscape ring and can take minutes in IronPython: computed once and
    # cached, otherwise each call spends its whole budget here and never places a tree
    veg = ctx.load(os.path.join('refs', 'vegetation.json'), None) if ctx.detail >= 4 else None
    key = [max_trees, density, len(site.get('trees', [])), len(site.get('green', [])),
           len((veg or {}).get('trees', [])) + len((veg or {}).get('shrubs', []))]
    cached = ctx.load('trees_pts.json', None)
    if cached and cached.get('key') == key:
        pts = [tuple(q) for q in cached['pts']]
    else:
        pts = _tree_points(ctx, site, G, max_trees, density)
        ctx.save('trees_pts.json', {'key': key, 'pts': pts})
    cur = ctx.cursor('site.trees')
    S = ctx.session('trees')
    ok = False
    B = meshes.Batch()
    mats = {'trunk': 'trunk', 'leaf': ['leaf1', 'leaf2', 'leaf3'], 'palm': 'palm'}
    hts = {'olive': (3.5, 6.0), 'fig': (3.5, 6.5), 'cypress': (8.0, 14.0), 'palm': (7.0, 13.0),
           'broadleaf': (6.0, 11.0), 'pine': (9.0, 15.0), 'shrub': (0.8, 1.8)}
    tm = ['trunk', 'leaf1', 'leaf2', 'leaf3', 'palm']
    i = cur
    try:
        while i < len(pts):
            if ctx.budget.over(0.6):
                break
            x, y, kd = pts[i]
            i += 1
            rng = Rng(hseed('tree', round(x, 1), round(y, 1)))
            kind = rng.weighted(kd or sp)
            lo, hi = hts.get(kind, (5, 9))
            meshes.tree(B, kind, x, y, G.z(x, y) - 0.15, rng.uniform(lo, hi), rng, mats)
            if B.n > 6000:
                ids = rvt.ds_from_batch(doc, B, 'planting', 'CK Trees', 'site.trees', str(i), ctx.mats(tm))
                ctx.remember('site.trees', ids)
                B = meshes.Batch()
                S.tick()
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'planting', 'CK Trees', 'site.trees', 'e%d' % i, ctx.mats(tm))
            ctx.remember('site.trees', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('site.trees', i)
    fin = i >= len(pts)
    if fin:
        ctx.mark_done('site.trees')
    ctx.save_state()
    return {'done': fin, 'n': i - cur, 'progress': '%d/%d' % (i, len(pts))}


def context(doc, p=None, **kw):
    """Far buildings (LOD1) as light massing blocks with roofs - one mesh per ~150 buildings."""
    from . import rvt
    ctx = _ctx_from(doc, kw, p)
    site = ctx.site()
    plan = ctx.plan()
    geom = dict((b['id'], b) for b in site['buildings'])
    lst = [r for r in plan if r['lod'] == 1]
    cur = ctx.cursor('site.context')
    S = ctx.session('context')
    ok = False
    B = meshes.Batch()
    k = cur
    nb = 0
    try:
        while k < len(lst):
            if ctx.budget.over(0.6):
                break
            r = lst[k]
            k += 1
            b = geom.get(r['id'])
            if not b:
                continue
            ring = b['outer']
            wall = 'wall%d' % r['v']
            top = r['top'] + (r['par'] if r['roof'] == 'flat' else 0.0)
            if r['roof'] in ('tile', 'tile_green') and len(ring) <= 12:
                meshes.prism(B, ring, r['z0'], r['top'], wall, None)
                c = geo.centroid(ring)
                hgt = min(3.0, 0.25 * geo.min_width(ring) + 0.6)
                meshes.pyramid(B, ring, r['top'], hgt, r['roof'])
                meshes.prism(B, ring, r['top'] - 0.01, r['top'], wall, wall)
            else:
                meshes.prism(B, ring, r['z0'], top, wall, 'roof_flat' if r['roof'] == 'flat' else wall)
            nb += 1
            if B.n > 6000:
                ids = rvt.ds_from_batch(doc, B, 'context', 'CK Context', 'site.context', str(k),
                                        ctx.mats(list(B.m.keys())))
                ctx.remember('site.context', ids)
                B = meshes.Batch()
                S.tick()
        if not B.empty():
            ids = rvt.ds_from_batch(doc, B, 'context', 'CK Context', 'site.context', 'e%d' % k,
                                    ctx.mats(list(B.m.keys())))
            ctx.remember('site.context', ids)
        ok = True
    finally:
        S.end(ok)
    ctx.set_cursor('site.context', k)
    fin = k >= len(lst)
    if fin:
        ctx.mark_done('site.context')
    ctx.save_state()
    return {'done': fin, 'n': nb, 'progress': '%d/%d' % (k, len(lst))}


def view(doc, p=None, name='CK City', style='realistic', activate=True, **kw):
    """Create/refresh a 3D overview, frame the site and make it the active view (raw mode)."""
    from .render_ops import ensure_overview
    ctx = Ctx(doc, p=p)
    return ensure_overview(ctx, name, style, activate)
