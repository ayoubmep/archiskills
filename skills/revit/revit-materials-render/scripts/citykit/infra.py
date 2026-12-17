# CityKit - INFRASTRUCTURE features from OSM (pure Python, no Revit): road tunnels with their portals,
# approach ramps and the roundabouts above them (light wells), walls (sea walls / breakwaters, retaining walls,
# free walls) with the sea side and heights from the terrain, building entrances on their facade edge.
# site.prepare stores the result in site.json["infra"]; site.infra builds it; the connector's infra refs job
# fetches photos per feature id; refs/infra/<id>.json specs refine any feature after studying the photos.
import math
from . import geo

TUNNEL_DEPTH = 7.0          # road level below the ground at a portal (5 m clearance + roof + cover)
TUNNEL_CLEAR = 5.0          # clear height of a road tunnel
RAMP_SLOPE = 0.06           # approach ramp gradient
WALL_T = 0.5                # ramp retaining wall thickness


def _close(a, b, tol):
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= tol


def _plen(pts):
    return sum(geo.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _chains(ways, tol=1.5, same=None):
    """Merge ways that touch end to end (either direction) into chains. same(a, b) -> may they join."""
    items = [{'ids': [w['id']], 'pts': [tuple(p) for p in w['pts']], 'w': w} for w in ways]
    merged = True
    while merged:
        merged = False
        for i in range(len(items)):
            if merged:
                break
            for j in range(len(items)):
                if i == j:
                    continue
                a, b = items[i], items[j]
                if same and not same(a['w'], b['w']):
                    continue
                pa, pb = a['pts'], b['pts']
                if _close(pa[-1], pb[0], tol):
                    np_ = pa + pb[1:]
                elif _close(pa[-1], pb[-1], tol):
                    np_ = pa + list(reversed(pb))[1:]
                elif _close(pa[0], pb[-1], tol):
                    np_ = pb + pa[1:]
                elif _close(pa[0], pb[0], tol):
                    np_ = list(reversed(pb)) + pa[1:]
                else:
                    continue
                a['pts'] = np_
                a['ids'] += b['ids']
                items.pop(j)
                merged = True
                break
    return items


def _name(w):
    t = w.get('tags') or {}
    return t.get('tunnel:name') or t.get('name') or t.get('ref') or ''


def _walk(streets, start, out_dir, length, exclude):
    """Follow streets from a tunnel end outward, as far as `length`: (polyline from the portal, street ids)."""
    path = [tuple(start)]
    ids = []
    cur = tuple(start)
    left = length
    used = set(exclude)
    for _ in range(8):
        best = None
        for s in streets:
            if s['id'] in used or s.get('ped'):
                continue
            pts = s['pts']
            if _close(pts[0], cur, 2.0):
                seq = [tuple(p) for p in pts]
            elif _close(pts[-1], cur, 2.0):
                seq = [tuple(p) for p in reversed(pts)]
            else:
                continue
            d = geo.norm(geo.sub(seq[min(1, len(seq) - 1)], seq[0]))
            ref = out_dir if len(path) < 2 else geo.norm(geo.sub(path[-1], path[-2]))
            score = d[0] * ref[0] + d[1] * ref[1]
            if score > 0.3 and (best is None or score > best[0]):
                best = (score, s, seq)
        if best is None:
            break
        _, s, seq = best
        used.add(s['id'])
        ids.append(s['id'])
        for k in range(1, len(seq)):
            seg = geo.dist(seq[k - 1], seq[k])
            if seg >= left:
                t = left / seg
                path.append((seq[k - 1][0] + (seq[k][0] - seq[k - 1][0]) * t,
                             seq[k - 1][1] + (seq[k][1] - seq[k - 1][1]) * t))
                return path, ids
            path.append(seq[k])
            left -= seg
        cur = seq[-1]
    return path, ids


def _proj_s(path, p):
    """Arc length along a polyline of the point nearest p, and the distance to it."""
    best = (1e18, 0.0)
    acc = 0.0
    for i in range(len(path) - 1):
        d, t = geo.seg_dist(p, path[i], path[i + 1])
        L = geo.dist(path[i], path[i + 1])
        if d < best[0]:
            best = (d, acc + t * L)
        acc += L
    return best[1], best[0]


def _at(path, s):
    acc = 0.0
    for i in range(len(path) - 1):
        L = geo.dist(path[i], path[i + 1])
        if acc + L >= s or i == len(path) - 2:
            t = 0.0 if L < 1e-9 else max(0.0, min(1.0, (s - acc) / L))
            return (path[i][0] + (path[i + 1][0] - path[i][0]) * t, path[i][1] + (path[i + 1][1] - path[i][1]) * t)
        acc += L
    return path[-1]


def tunnels(F, G, depth=TUNNEL_DEPTH, slope=RAMP_SLOPE):
    tubes = [t for t in F.get('tunnels', []) if len(t['pts']) >= 2]
    if not tubes:
        return []
    chains = _chains(tubes, same=lambda a, b: _name(a) == _name(b))
    for c in chains:
        c['name'] = _name(c['w'])
        c['tw'] = float(c['w']['w'])
        c['len'] = _plen(c['pts'])
    # parallel tubes of one tunnel: same name, axes within 30 m of each other
    systems = []
    for c in sorted(chains, key=lambda c: -c['len']):
        mid = _at(c['pts'], c['len'] / 2.0)
        for s in systems:
            if s['name'] == c['name'] and geo.polyline_dist(mid, s['tubes'][0]['pts']) < 30.0:
                s['tubes'].append(c)
                break
        else:
            systems.append({'name': c['name'], 'tubes': [c]})
    streets = [s for s in F.get('streets', [])]
    out = []
    for s in systems:
        ends = []
        for c in s['tubes']:
            for e in (0, 1):
                p = c['pts'][0] if e == 0 else c['pts'][-1]
                q = c['pts'][1] if e == 0 else c['pts'][-2]
                ends.append({'tube': c, 'end': e, 'p': p, 'dir': geo.norm(geo.sub(p, q))})
        portals = []
        for e in ends:
            for P in portals:
                if _close(P['ends'][0]['p'], e['p'], 35.0):
                    P['ends'].append(e)
                    break
            else:
                portals.append({'ends': [e]})
        tid = 'tunnel_' + s['tubes'][0]['ids'][0]
        T = {'id': tid, 'name': s['name'], 'depth': depth, 'clear': TUNNEL_CLEAR,
             'tubes': [{'id': c['ids'][0], 'osm': c['ids'], 'w': c['tw'], 'pts': [list(p) for p in c['pts']],
                        'oneway': (c['w'].get('tags') or {}).get('oneway') == 'yes'} for c in s['tubes']],
             'portals': []}
        for k, P in enumerate(portals):
            pc = (sum(e['p'][0] for e in P['ends']) / len(P['ends']), sum(e['p'][1] for e in P['ends']) / len(P['ends']))
            dx = sum(e['dir'][0] for e in P['ends'])
            dy = sum(e['dir'][1] for e in P['ends'])
            d = geo.norm((dx, dy))
            ax = (-d[1], d[0])                              # across the portal
            offs = sorted(((e['p'][0] - pc[0]) * ax[0] + (e['p'][1] - pc[1]) * ax[1], e) for e in P['ends'])
            u0 = offs[0][0] - offs[0][1]['tube']['tw'] / 2.0
            u1 = offs[-1][0] + offs[-1][1]['tube']['tw'] / 2.0
            ground = G.zt(pc[0] - d[0] * 3.0, pc[1] - d[1] * 3.0)
            zroad = ground - depth
            ramps = []
            for _, e in offs:
                ramp_len = depth / slope
                path, ids = _walk(streets, e['p'], e['dir'], ramp_len + 20.0, [])
                L = _plen(path)
                ramps.append({'tube': e['tube']['ids'][0], 'streets': ids, 'pts': [[round(x, 2), round(y, 2)] for x, y in path],
                              'L': round(min(ramp_len, max(L - 5.0, 20.0)), 1)})
            T['portals'].append({'id': '%s_p%d' % (tid, k), 'p': [round(pc[0], 2), round(pc[1], 2)],
                                 'dir': [round(d[0], 4), round(d[1], 4)], 'u0': round(u0, 2), 'u1': round(u1, 2),
                                 'w': round(u1 - u0, 2), 'ground': round(ground, 2), 'z_road': round(zroad, 2),
                                 'tubes': [{'id': e['tube']['ids'][0], 'u': round(u, 2), 'w': e['tube']['tw'],
                                            'end': e['end']} for u, e in offs],
                                 'ramps': ramps})
        out.append(T)
    return out


def roundabouts(F, tun):
    rs = [s for s in F.get('streets', []) if (s.get('tags') or {}).get('junction') in ('roundabout', 'circular')]
    out = []
    for c in _chains(rs, tol=2.0):
        pts = c['pts']
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        R = sum(geo.dist(p, (cx, cy)) for p in pts) / len(pts)
        if R < 6:
            continue
        w = float(c['w']['w'])
        r = {'id': 'roundabout_' + c['ids'][0], 'osm': c['ids'], 'c': [round(cx, 2), round(cy, 2)], 'R': round(R, 2),
             'w': w, 'island': round(max(2.0, R - w / 2.0), 2)}
        for T in tun:
            axes = [t['pts'] for t in T['tubes']]
            dmin = min(geo.polyline_dist((cx, cy), a) for a in axes)
            if dmin < 0.6 * R:
                # light well: an ellipse along the tunnel in the central island (the aerial shows the road below)
                a = axes[0]
                s_, _ = _proj_s(a, (cx, cy))
                p0, p1 = _at(a, max(0.0, s_ - 3.0)), _at(a, s_ + 3.0)
                d = geo.norm(geo.sub(p1, p0))
                cs = [_at(t['pts'], _proj_s(t['pts'], (cx, cy))[0]) for t in T['tubes']]
                wc = (sum(q[0] for q in cs) / len(cs), sum(q[1] for q in cs) / len(cs))
                span = max(geo.dist(cs[0], q) for q in cs) + max(t['w'] for t in T['tubes'])
                isl = r['island']
                r['well'] = {'tunnel': T['id'], 'c': [round(wc[0], 2), round(wc[1], 2)], 'dir': [round(d[0], 4), round(d[1], 4)],
                             'a': round(min(0.62 * isl, 24.0), 2), 'b': round(min(span / 2.0 + 0.5, 0.42 * isl), 2)}
                break
        out.append(r)
    return out


def _side_vals(G, pts, off, sea, g):
    """Median terrain and sea votes left/right of a line (OSM: left = the high side of a retaining wall)."""
    L, Rz, ls, rs = [], [], 0, 0
    for p, d in _samples(pts, 4.0):
        n = (-d[1], d[0])
        pl = (p[0] + n[0] * off, p[1] + n[1] * off)
        pr = (p[0] - n[0] * off, p[1] - n[1] * off)
        L.append(G.zt(*pl))
        Rz.append(G.zt(*pr))
        if sea:
            ls += _sea_at(g, sea, pl)
            rs += _sea_at(g, sea, pr)
    L.sort()
    Rz.sort()
    return (L[len(L) // 2] if L else 0.0, Rz[len(Rz) // 2] if Rz else 0.0, ls, rs, max(1, len(L)))


def _samples(pts, step):
    out = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        L = geo.dist(a, b)
        if L < 0.2:
            continue
        d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        n = max(1, int(L / step))
        for k in range(n):
            t = (k + 0.5) / n
            out.append(((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), d))
    return out


def _sea_at(g, sea, p):
    i = int(round((p[0] - g['x0']) / g['dx']))
    j = int(round((p[1] - g['y0']) / g['dx']))
    if i < 0 or j < 0 or i >= g['nx'] or j >= g['ny']:
        return 0
    return 1 if sea[j * g['nx'] + i] == '1' else 0


def walls(F, G, g):
    sea = g.get('sea') or ''
    bars = [b for b in F.get('barriers', []) if len(b['pts']) >= 2]
    out = []
    for c in _chains(bars, tol=1.0, same=lambda a, b: a['kind'] == b['kind']):
        pts = c['pts']
        kind = c['w']['kind']
        tags = c['w'].get('tags') or {}
        zl, zr, ls, rs, n = _side_vals(G, pts, 6.0, sea, g)
        sea_side = 'left' if ls > max(rs, n * 0.25) else ('right' if rs > max(ls, n * 0.25) else None)
        cls = kind
        if kind in ('retaining_wall', 'wall') and sea_side:
            cls = 'seawall'
        h = None
        try:
            h = float(str(tags.get('height', '')).replace('m', '').strip())
        except Exception:
            h = None
        hi_side = 'left' if zl >= zr else 'right'
        if sea_side:
            hi_side = 'right' if sea_side == 'left' else 'left'
        zt_ = max(zl, zr)
        zb_ = min(zl, zr)
        if cls == 'wall':
            h = h or 2.2
            zb_ = (zl + zr) / 2.0
            zt_ = zb_ + h
        else:
            h = h or max(1.0, zt_ - zb_)
        out.append({'id': '%s_%s' % (cls, c['ids'][0]), 'osm': c['ids'], 'kind': cls, 'osm_kind': kind,
                    'pts': [[round(x, 2), round(y, 2)] for x, y in pts], 'closed': _close(pts[0], pts[-1], 0.5),
                    'len': round(_plen(pts), 1), 'sea_side': sea_side, 'high_side': hi_side,
                    'z_top': round(zt_, 2), 'z_low': round(zb_, 2), 'h': round(h, 2)})
    return out


def entrances(F):
    bs = F.get('buildings', [])
    boxes = [(geo.bbox(b['outer']), b) for b in bs if b.get('outer')]
    out = []
    for q in F.get('pois', []):
        t = q.get('tags') or {}
        if not (t.get('entrance') or t.get('door')):
            continue
        p = q['p']
        best = None
        for bb, b in boxes:
            if p[0] < bb[0] - 5 or p[0] > bb[2] + 5 or p[1] < bb[1] - 5 or p[1] > bb[3] + 5:
                continue
            ring = geo.ccw([tuple(v) for v in b['outer']])
            for i in range(len(ring)):
                a, c = ring[i], ring[(i + 1) % len(ring)]
                d, tt = geo.seg_dist(p, a, c)
                if d <= 4.0 and (best is None or d < best[0]):
                    best = (d, b['id'], i, tt * geo.dist(a, c))
        e = {'id': 'entrance_' + q['id'], 'p': p, 'kind': t.get('entrance') or t.get('door')}
        if best:
            e.update({'b': best[1], 'edge': best[2], 'u': round(best[3], 2)})
        out.append(e)
    return out


def features(F, g):
    from .dem import Grid
    G = Grid(g)
    tun = tunnels(F, G)
    return {'tunnels': tun, 'roundabouts': roundabouts(F, tun), 'walls': walls(F, G, g), 'entrances': entrances(F)}


def summary(I):
    return {'tunnels': [(T['id'], T['name'], len(T['tubes']), len(T['portals'])) for T in I.get('tunnels', [])],
            'wells': [r['id'] for r in I.get('roundabouts', []) if r.get('well')],
            'walls': dict((k, sum(1 for w in I.get('walls', []) if w['kind'] == k))
                          for k in set(w['kind'] for w in I.get('walls', []))),
            'entrances': len(I.get('entrances', []))}


def ramp_drop(I, sid, p):
    """How far a street point sits below the ground on a tunnel approach ramp (0 elsewhere)."""
    best = 0.0
    for T in I.get('tunnels', []):
        for P in T['portals']:
            for r in P['ramps']:
                if sid not in r['streets']:
                    continue
                s, d = _proj_s(r['pts'], p)
                if d > 12.0:
                    continue
                L = max(5.0, r['L'])
                if s < L:
                    best = max(best, T['depth'] * (1.0 - s / L))
    return best


# =============================================================================== meshes (pure; site.infra)
DEFAULTS = {
    'tunnel': {'wall_t': 0.5, 'parapet': 1.0, 'mat': 'concrete', 'portal_mat': 'concrete', 'cornice': True,
               'inner': 'tunnel_tile', 'shoulder': 0.6},
    'well': {'parapet': 0.9, 'mat': 'paint_white', 'wall_t': 0.4},
    'island': {'h': 0.8, 'mat': 'paint_white', 't': 0.3},
    'seawall': {'style': 'plain', 'mat': 'concrete', 't': 1.2, 'coping': 0.5, 'riprap': 'ends', 'riprap_w': 6.0},
    'retaining_wall': {'style': 'plain', 'mat': 'stone', 't': 0.45, 'coping': 0.25, 'min_h': 0.6},
    'wall': {'style': 'plain', 'mat': 'stone', 't': 0.35, 'coping': 0.15},
    'breakwater': {'style': 'mound', 'mat': 'riprap', 'crest': 2.5, 'w': 14.0},
    'groyne': {'style': 'mound', 'mat': 'riprap', 'crest': 1.5, 'w': 8.0},
    'pier': {'style': 'deck', 'mat': 'concrete', 'w': 6.0, 'deck': 2.0},
}


def opts(kind, spec):
    o = dict(DEFAULTS.get(kind, {}))
    o.update(spec or {})
    return o


def _off(path, k, d):
    """Point k of a polyline offset sideways by d (left > 0)."""
    n = len(path)
    a = path[max(0, k - 1)]
    b = path[min(n - 1, k + 1)]
    t = geo.norm(geo.sub(b, a))
    return (path[k][0] - t[1] * d, path[k][1] + t[0] * d)


def _dense(path, step):
    out = [tuple(path[0])]
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        L = geo.dist(a, b)
        m = max(1, int(math.ceil(L / step)))
        for k in range(1, m + 1):
            t = float(k) / m
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def sweep(B, path, prof, top, base, mat, mats=None, closed=False):
    """Extrude a cross-section along a polyline. prof: [(d, z)], d = sideways offset (left > 0), z = 'base',
    'top', or a number added to top (negative = below). top/base: per path point. mats: per profile edge."""
    secs = []
    for k in range(len(path)):
        row = []
        for d, z in prof:
            zz = base[k] if z == 'base' else (top[k] if z == 'top' else top[k] + z)
            p = _off(path, k, d)
            row.append((p[0], p[1], zz))
        secs.append(row)
    for k in range(len(path) - (0 if closed else 1)):
        r0, r1 = secs[k], secs[(k + 1) % len(path)]
        for e in range(len(prof) - 1):
            m = mats[e] if mats else mat
            B.quad(r0[e], r0[e + 1], r1[e + 1], r1[e], m)
    if not closed and len(prof) >= 3:
        for row, rev in ((secs[0], True), (secs[-1], False)):
            pts = list(reversed(row)) if rev else row
            for e in range(1, len(pts) - 1):
                B.tri(pts[0], pts[e], pts[e + 1], mat)


def rock(B, x, y, z, s, rng, mat='riprap'):
    """Irregular block (8 jittered corners, random yaw)."""
    a = rng.uniform(0, math.pi)
    ca, sa = math.cos(a), math.sin(a)
    sx, sy, sz = s * rng.uniform(0.7, 1.2), s * rng.uniform(0.6, 1.0), s * rng.uniform(0.45, 0.8)
    c = []
    for dz in (0, 1):
        for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            j = rng.uniform(0.75, 1.15)
            px, py = dx * sx / 2 * j, dy * sy / 2 * j
            c.append((x + px * ca - py * sa, y + px * sa + py * ca, z + dz * sz * rng.uniform(0.8, 1.15)))
    q = B.quad
    q(c[3], c[2], c[1], c[0], mat)
    q(c[4], c[5], c[6], c[7], mat)
    for i in range(4):
        j = (i + 1) % 4
        q(c[i], c[j], c[j + 4], c[i + 4], mat)


def riprap(B, path, side, z0, z1, width, rng, size=(1.0, 2.2), density=0.55):
    """Armour rocks in a band beside a line (side +1 left / -1 right), from z0 (toe) up to z1."""
    L = _plen(path)
    n = int(L * width * density / (sum(size) / 2.0) ** 2) + 1
    for _ in range(min(n, 4000)):
        s = rng.uniform(0, L)
        p = _at(path, s)
        p2 = _at(path, min(L, s + 0.5))
        t = geo.norm(geo.sub(p2, p)) if geo.dist(p, p2) > 1e-6 else (1.0, 0.0)
        d = rng.uniform(0.3, width) * side
        x, y = p[0] - t[1] * d, p[1] + t[0] * d
        frac = 1.0 - abs(d) / width
        z = z0 + (z1 - z0) * frac * rng.uniform(0.6, 1.0)
        rock(B, x, y, z - 0.4, rng.uniform(*size), rng)


def wall_meshes(B, W, G, sea_floor, spec=None, rng=None):
    """One wall feature: the OSM line is the top edge on the high side; the face drops to the low side."""
    from .compat import Rng, hseed
    from .meshes import Frame, extrude_uv, opening_shape, box_uv
    o = opts(W['kind'], spec)
    rng = rng or Rng(hseed('infra', W['id']))
    style = o.get('style', 'plain')
    path = _dense([tuple(p) for p in W['pts']], 2.0 if style != 'mound' else 4.0)
    if len(path) < 2:
        return 0
    low = -1.0 if W.get('high_side') == 'left' else 1.0           # +1: the low / sea side is on the left
    if W.get('sea_side'):
        low = 1.0 if W['sea_side'] == 'left' else -1.0
    if style == 'mound':                                          # breakwater / groyne: rock mound
        crest = sea_floor + 1.3 + float(o.get('crest', 2.0))
        riprap(B, path, 1.0, sea_floor, crest, o.get('w', 12.0) / 2.0, rng, (1.4, 2.8))
        riprap(B, path, -1.0, sea_floor, crest, o.get('w', 12.0) / 2.0, rng, (1.4, 2.8))
        return 1
    if style == 'deck':
        top = [sea_floor + 1.3 + float(o.get('deck', 2.0))] * len(path)
        base = [sea_floor] * len(path)
        hw = float(o.get('w', 6.0)) / 2.0
        sweep(B, path, [(-hw, 'base'), (-hw, 'top'), (hw, 'top'), (hw, 'base')], top, base, o['mat'])
        return 1
    t = float(o.get('t', 0.5))
    if W['kind'] == 'wall':
        zb = [G.zt(*p) - 0.2 for p in path]
        top = [z + 0.2 + float(o.get('h', W.get('h', 2.2))) for z in zb]
    else:
        hi = [G.zt(*_off(path, k, -low * 3.0)) for k in range(len(path))]
        lo = [G.zt(*_off(path, k, low * 3.0)) for k in range(len(path))]
        top = list(hi) if o.get('top') is None else [float(o['top'])] * len(path)
        if W['kind'] == 'seawall' and o.get('top') is None:
            # a sea wall crowns a flat quay / platform: clamp DEM bumps (buildings in the terrain tiles)
            top = [min(max(v, W['z_top'] - 0.6), W['z_top'] + 0.6) for v in hi]
        top = [max(a, b + float(o.get('min_h', 0.8))) for a, b in zip(top, lo)]
        zb = [min(b, sea_floor) - 0.5 if W['kind'] == 'seawall' else b - 0.3 for b in lo]
        if o.get('platform'):                                     # crowns a flat quay / esplanade deck
            top = [float(o['platform']['z'])] * len(path)
        top = [v + float(o.get('raise', 0.0)) for v in top]
    cop = float(o.get('coping', 0.3))
    mat = o['mat']
    if style == 'wave_return':
        prof = [(0.0, 'base'), (0.0, -1.4), (low * 0.45, -0.7), (low * 0.95, -0.05), (low * 0.95, 0.0),
                (-low * t, 0.0), (-low * t, 'base')]
        sweep(B, path, prof, top, zb, mat)
        if o.get('parapet'):
            par = [v + float(o['parapet']) for v in top]
            sweep(B, path, [(-low * t, 'base'), (-low * t, 'top'), (-low * (t + 0.3), 'top'), (-low * (t + 0.3), 'base')],
                  par, top, mat)
    else:
        # body: face on the line, thickness into the high side; coping overhangs the face
        sweep(B, path, [(0.0, 'base'), (0.0, -cop), (-low * t, -cop), (-low * t, 'base')], top, zb, mat)
        sweep(B, path, [(low * 0.12, -cop), (low * 0.12, 0.0), (-low * (t + 0.05), 0.0), (-low * (t + 0.05), -cop)],
              top, zb, o.get('coping_mat', mat))
        if o.get('parapet'):
            ph = float(o['parapet'])
            sweep(B, path, [(-low * 0.05, 0.0), (-low * 0.05, ph), (-low * 0.35, ph), (-low * 0.35, 0.0)],
                  top, zb, o.get('parapet_mat', mat))
        if style == 'arcaded':                                     # pilasters + pointed niches (Hassan II wall)
            bay = float(o.get('bay', 3.0))
            pw, pp = float(o.get('pilaster_w', 0.55)), float(o.get('pilaster_proj', 0.3))
            nw, nh = float(o.get('niche_w', 0.8)), float(o.get('niche_h', 1.7))
            ntop = float(o.get('niche_top', 0.55))
            L = _plen(path)
            cnt = max(1, int(L / bay))
            for k in range(cnt + 1):
                s = k * L / cnt
                p = _at(path, s)
                q = _at(path, min(L, s + 0.5))
                if geo.dist(p, q) < 1e-6:
                    q2 = _at(path, max(0.0, s - 0.5))
                    tdir = geo.norm(geo.sub(p, q2))
                else:
                    tdir = geo.norm(geo.sub(q, p))
                n_low = (-tdir[1] * low, tdir[0] * low)            # outward normal (toward the low / sea side)
                kk = min(len(path) - 1, int(round(s / max(1e-6, L) * (len(path) - 1))))
                z0, z1 = zb[kk], top[kk] - cop
                fr = Frame((p[0], p[1], z0), (tdir[0], tdir[1], 0.0), (0.0, 0.0, 1.0), (n_low[0], n_low[1], 0.0))
                box_uv(B, fr, -pw / 2, pw / 2, 0.0, z1 - z0, 0.0, pp, mat)
                if k < cnt:
                    p2 = _at(path, (k + 0.5) * L / cnt)
                    fr2 = Frame((p2[0], p2[1], z1 - ntop - nh), (tdir[0], tdir[1], 0.0), (0.0, 0.0, 1.0),
                                (n_low[0], n_low[1], 0.0))
                    _, ol = opening_shape(o.get('niche_arch', 'horseshoe'), nw, nh)
                    extrude_uv(B, fr2, ol, 0.0, 0.04, o.get('niche_mat', 'tunnel_dark'))
        if o.get('stain'):                                         # tide / wet band on the sea face
            zs = float(o['stain'])
            sweep(B, path, [(low * 0.03, 'base'), (low * 0.03, 'top')], [sea_floor + 1.3 + zs] * len(path), zb,
                  'stain')
    rr = o.get('riprap')
    if rr and W['kind'] == 'seawall':
        L = _plen(path)
        segs = []
        if rr == 'all':
            segs = [path]
        elif rr == 'ends':
            e = float(o.get('riprap_len', 25.0))
            segs = [_dense([_at(path, 0.0), _at(path, min(L, e))], 2.0),
                    _dense([_at(path, max(0.0, L - e)), _at(path, L)], 2.0)]
        elif isinstance(rr, list):                                 # [[s0, s1], ...] metres along the wall
            segs = [_dense([_at(path, a), _at(path, b)], 2.0) for a, b in rr]
        for sg in segs:
            riprap(B, sg, low, sea_floor, sea_floor + 2.6, float(o.get('riprap_w', 6.0)), rng)
    return 1


def _ellipse(c, d, a, b, n=28):
    ax = (-d[1], d[0])
    return [(c[0] + d[0] * a * math.cos(t) + ax[0] * b * math.sin(t),
             c[1] + d[1] * a * math.cos(t) + ax[1] * b * math.sin(t))
            for t in [2 * math.pi * k / n for k in range(n)]]


def portal_path(P):
    """Centre line of a portal's approach trench (from the portal outward) and its ramp length."""
    rs = [r for r in P['ramps'] if len(r['pts']) >= 2]
    if not rs:
        d = P['dir']
        return [tuple(P['p']), (P['p'][0] + d[0] * 60, P['p'][1] + d[1] * 60)], 60.0
    L = min(r['L'] for r in rs)
    base = _dense([tuple(p) for p in rs[0]['pts']], 3.0)
    if len(rs) > 1:
        other = [tuple(p) for p in rs[1]['pts']]
        mid = []
        for p in base:
            s, _ = _proj_s(other, p)
            q = _at(other, s)
            mid.append(((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0))
        base = mid
    base[0] = tuple(P['p'])
    out = [base[0]]
    acc = 0.0
    for p in base[1:]:
        acc += geo.dist(out[-1], p)
        out.append(p)
        if acc >= L + 4:
            break
    return out, L


def tube_profile(T, tube):
    """Road level along a covered tube: straight between its two portals' road levels."""
    zs = {}
    for P in T['portals']:
        for tb in P['tubes']:
            if tb['id'] == tube['id']:
                zs[tb['end']] = P['z_road']
    z0 = zs.get(0, zs.get(1, -T['depth']))
    z1 = zs.get(1, z0)
    L = _plen(tube['pts'])
    return lambda s: z0 + (z1 - z0) * (s / max(L, 1e-6))


def _ramp_profile(P, G, D):
    path, L = portal_path(P)
    path = _dense(path, 2.0)
    ss = [0.0]
    for i in range(1, len(path)):
        ss.append(ss[-1] + geo.dist(path[i - 1], path[i]))
    ground = [G.zt(*p) for p in path]
    road = [g - D * max(0.0, 1.0 - s / L) for g, s in zip(ground, ss)]
    return path, ss, ground, road, L


def tunnel_meshes(B, T, G, wells, spec=None):
    """Approach trenches (walls, coping, parapets), portal headwalls with cornice and dark mouths, the covered
    tubes (road, tiled walls, ceiling; open under light wells)."""
    from .meshes import Frame, box_uv
    o = opts('tunnel', spec)
    D = float(o.get('depth', T['depth']))
    clear = float(o.get('clear', T['clear']))
    wt = float(o['wall_t'])
    mat = o['mat']
    n = 0
    for P in T['portals']:
        path, ss, ground, road, L = _ramp_profile(P, G, D)
        if len(path) < 3:
            continue
        hw = P['w'] / 2.0 + float(o['shoulder'])
        keep = [i for i, s in enumerate(ss) if s <= L + 0.5]
        path_r = [path[i] for i in keep]
        road_r = [road[i] for i in keep]
        for side in (1.0, -1.0):
            gtop = [max(G.zt(*_off(path_r, k, side * (hw + wt + 1.5))), road_r[k] + 0.4) for k in range(len(path_r))]
            base = [z - 0.45 for z in road_r]
            sweep(B, path_r, [(side * hw, 'base'), (side * hw, 0.0), (side * (hw + wt), 0.0), (side * (hw + wt), 'base')],
                  gtop, base, mat)
            par = float(o['parapet'])
            if par > 0:
                sweep(B, path_r, [(side * (hw - 0.05), 0.0), (side * (hw - 0.05), par), (side * (hw + wt + 0.05), par),
                                  (side * (hw + wt + 0.05), 0.0)], gtop, base, o.get('parapet_mat', mat))
        # portal headwall: from the tunnel soffit to above the ground, 1 m proud of the cut, with cornices
        d = geo.norm(geo.sub(path[1], path[0]))
        ax = (-d[1], d[0])
        p0 = path[0]
        zr = road[0]
        gz = max(ground[0], zr + clear + 1.0)
        fr = Frame((p0[0], p0[1], zr), (ax[0], ax[1], 0.0), (0.0, 0.0, 1.0), (d[0], d[1], 0.0))
        u0, u1 = -hw - wt, hw + wt
        pm = o['portal_mat']
        box_uv(B, fr, u0, u1, clear, gz - zr + float(o['parapet']), 0.0, 1.0, pm)
        if o.get('cornice'):
            box_uv(B, fr, u0 - 0.3, u1 + 0.3, clear, clear + 0.6, 1.0, 1.35, pm)
            box_uv(B, fr, u0 - 0.3, u1 + 0.3, gz - zr - 0.1, gz - zr + 0.35, 1.0, 1.3, pm)
        uc = (P['u0'] + P['u1']) / 2.0
        tubes = sorted(P['tubes'], key=lambda t: t['u'])
        for i, tb in enumerate(tubes):
            a, b = tb['u'] - uc - tb['w'] / 2.0 - 0.3, tb['u'] - uc + tb['w'] / 2.0 + 0.3
            box_uv(B, fr, a, b, -0.3, clear, 0.04, 0.06, 'tunnel_dark')          # dark mouth
            if i == 0:
                box_uv(B, fr, u0, a, -0.3, clear, 0.0, 1.0, pm)
            if i + 1 < len(tubes):                                                 # pier between two tubes
                nb = tubes[i + 1]['u'] - uc - tubes[i + 1]['w'] / 2.0 - 0.3
                if nb - b > 0.2:
                    box_uv(B, fr, b, nb, -0.3, clear, 0.0, 1.0, pm)
            else:
                box_uv(B, fr, b, u1, -0.3, clear, 0.0, 1.0, pm)
        n += 1
    ells = [_ellipse(w['c'], w['dir'], w['a'] + 0.5, w['b'] + 0.5) for w in wells]
    for tube in T['tubes']:
        pts = _dense([tuple(p) for p in tube['pts']], 4.0)
        zf = tube_profile(T, tube)
        acc = 0.0
        hwid = tube['w'] / 2.0 + 0.3
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            Ls = geo.dist(a, b)
            za, zb_ = zf(acc), zf(acc + Ls)
            acc += Ls
            dd = geo.norm(geo.sub(b, a))
            nx, ny = -dd[1], dd[0]

            def P3(p, side, z):
                return (p[0] + nx * side, p[1] + ny * side, z)
            B.quad(P3(a, -hwid, za), P3(b, -hwid, zb_), P3(b, hwid, zb_), P3(a, hwid, za), 'road')
            for side in (-hwid, hwid):
                B.quad(P3(a, side, za), P3(b, side, zb_), P3(b, side, zb_ + clear), P3(a, side, za + clear), o['inner'])
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            if not any(geo.point_in_poly(mid[0], mid[1], e) for e in ells):
                B.quad(P3(a, hwid, za + clear), P3(b, hwid, zb_ + clear), P3(b, -hwid, zb_ + clear),
                       P3(a, -hwid, za + clear), 'concrete')
    return n


def well_ring(R, spec=None):
    o = opts('well', spec)
    w = R['well']
    return _ellipse(w['c'], w['dir'], float(o.get('a', w['a'])), float(o.get('b', w['b'])))


def well_road(R, T):
    tube = T['tubes'][0]
    s, _ = _proj_s(tube['pts'], tuple(R['well']['c']))
    return tube_profile(T, tube)(s)


def well_meshes(B, R, T, G, spec=None):
    """Light well in a roundabout island: white rim wall from the tunnel road up to a parapet."""
    o = opts('well', spec)
    ring = well_ring(R, spec)
    zr = well_road(R, T)
    path = ring + [ring[0]]
    top = [G.zt(*p) for p in path]
    base = [zr - 0.4] * len(path)
    t = float(o['wall_t'])
    sweep(B, path, [(0.0, 'base'), (0.0, float(o['parapet'])), (-t, float(o['parapet'])), (-t, 'base')],
          top, base, o['mat'])
    return 1


def island_meshes(B, R, G, spec=None):
    """Low white wall round a roundabout island (Casablanca style)."""
    o = opts('island', spec)
    r = float(R['island']) - 0.3
    c = R['c']
    ring = [(c[0] + r * math.cos(2 * math.pi * k / 48), c[1] + r * math.sin(2 * math.pi * k / 48)) for k in range(48)]
    path = ring + [ring[0]]
    base = [G.zt(*p) - 0.2 for p in path]
    t = float(o['t'])
    sweep(B, path, [(0.0, 'base'), (0.0, float(o['h'])), (t, float(o['h'])), (t, 'base')], base, base, o['mat'])
    return 1


def platform_pieces(W, pf, side=1.0):
    """Flat deck pieces on the land side of a sea wall (quay / esplanade platform): the band between the wall and
    `band` m inland, split wherever the wall turns more than `split_deg`, limited to `s` = [s0, s1] metres.
    side=-1: the band on the sea side instead (sea bed dug down in front of the wall)."""
    path = [tuple(p) for p in W['pts']]
    low = (1.0 if W.get('sea_side') == 'left' else -1.0) * side
    L = _plen(path)
    s0, s1 = pf.get('s', [0.0, L])
    s1 = min(s1, L)
    band = float(pf.get('band', 30.0))
    lim = math.radians(float(pf.get('split_deg', 35.0)))
    pts = _dense([_at(path, s0)] + [p for p in path if s0 < _proj_s(path, p)[0] < s1] + [_at(path, s1)], 4.0)
    pieces, cur = [], [pts[0]]
    for i in range(1, len(pts)):
        cur.append(pts[i])
        if 0 < i < len(pts) - 1:
            a = geo.norm(geo.sub(pts[i], pts[i - 1]))
            b = geo.norm(geo.sub(pts[i + 1], pts[i]))
            turn = math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1])))
            if turn > lim and _plen(cur) > 8:
                pieces.append(cur)
                cur = [pts[i]]
    if len(cur) >= 2:
        pieces.append(cur)
    out = []
    for seg in pieces:
        if _plen(seg) < 4:
            continue
        inner = [_off(seg, j, -low * band) for j in range(len(seg))]
        edge = [_off(seg, j, low * 0.2) for j in range(len(seg))]          # just under the wall
        poly = edge + list(reversed(inner))
        if not geo.is_simple(poly):
            poly = geo.convex_hull(poly)
        out.append(poly)
    return out


def ramp_cuts(T, G, spec=None, piece=1000.0):
    """Planar pieces of each approach trench for Toposolid excavation: polygon, arrow tail/head, z at the
    tail (just under the road ribbon) and slope."""
    o = opts('tunnel', spec)
    D = float(o.get('depth', T['depth']))
    out = []
    for P in T['portals']:
        path, ss, ground, road, L = _ramp_profile(P, G, D)
        hw = P['w'] / 2.0 + float(o['shoulder']) + float(o['wall_t']) + 0.05
        Lc = min(L + 1.0, ss[-1])
        npc = max(1, int(math.ceil(Lc / piece)))

        def zr(s):
            p = _at(path, s)
            return G.zt(*p) - D * max(0.0, 1.0 - s / L)

        def strip(s0, s1):
            # exact ends (not the nearest 2 m sample): consecutive pieces must leave no earth between them
            seg = [_at(path, s0)] + [path[i] for i in range(len(path)) if s0 + 0.2 < ss[i] < s1 - 0.2] + [_at(path, s1)]
            left = [_off(seg, j, hw) for j in range(len(seg))]
            right = [_off(seg, j, -hw) for j in range(len(seg))]
            return seg, left + list(reversed(right))
        for k in range(npc):
            s0, s1 = Lc * k / npc, Lc * (k + 1) / npc
            seg, poly = strip(s0, min(Lc, s1 + 0.6))
            z0, z1 = zr(s0) - 0.08, zr(s1) - 0.08
            run = geo.dist(seg[0], seg[-1])
            out.append({'portal': P['id'], 'poly': poly, 'tail': seg[0], 'head': seg[-1],
                        'z0': z0, 'z1': z1, 'slope': (z1 - z0) / max(run, 0.5)})
        for k in range(1, npc):                 # junction patches: flat, under both neighbours
            sj = Lc * k / npc
            seg, poly = strip(max(0.0, sj - 2.5), min(Lc, sj + 2.5))
            out.append({'portal': P['id'], 'junction': k, 'poly': poly, 'tail': seg[0], 'head': seg[-1],
                        'z0': min(zr(sj - 2.5), zr(sj + 2.5)) - 0.15, 'slope': 0.0})
    return out
