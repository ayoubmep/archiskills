# CityKit - STREET LIFE: what makes a medina alley look alive. Vendors' goods at real shops (OSM) and along
# the busiest pedestrian alleys (hanging blankets, Jebli straw hats with pompoms, baskets, pottery, wall plates,
# lanterns, leather bags and poufs, spice cones, paintings), walls of colourful flower pots near photo spots,
# cafe terraces on the squares, decorated photo corners and painted murals (street art).
# Every textured item (paintings, murals) is also written to streetlife.json for the Unreal scene.
import math
from .compat import CKError, Rng, hseed
from .core import Ctx
from . import geo, meshes
from .meshes import Batch, Frame, extrude_uv

TEXTILE = ['tx_red', 'tx_orange', 'tx_yellow', 'tx_green', 'tx_blue', 'tx_white', 'tx_black', 'tx_purple',
           'tx_pink', 'tx_teal']
POTS = ['pot1', 'pot2', 'pot3', 'pot4', 'pot5', 'pot6', 'pot7']
CERAMIC = ['ceramic_blue', 'ceramic_green', 'ceramic_yellow', 'ceramic_white', 'terracotta']
SPICE = ['spice_red', 'spice_orange', 'spice_yellow', 'spice_green', 'spice_brown']
LEATHER = ['leather', 'leather_red', 'leather_tan', 'tx_yellow']

SHOP_TYPES = {
    'carpet': 'textiles', 'fabric': 'textiles', 'clothes': 'textiles', 'curtain': 'textiles', 'tailor': 'textiles',
    'leather': 'leather', 'shoes': 'leather', 'bag': 'leather',
    'gift': 'souvenirs', 'antiques': 'souvenirs', 'yes': 'souvenirs', 'furniture': 'souvenirs',
    'minerals': 'souvenirs', 'cosmetics': 'souvenirs', 'jewelry': 'souvenirs', 'craft': 'souvenirs',
    'art': 'art', 'paint': 'art', 'frame': 'art', 'photo': 'art',
    'spices': 'spices', 'herbalist': 'spices', 'greengrocer': 'spices',
}
SPOT_WORDS = ('callejon', 'blue street', 'bab el sor', 'escaleras', 'blue arc', 'paid set', 'photospot', 'haouta',
              'blue houses', 'el asri', 'mosaic')
STALL_MIX = [('textiles', 30), ('hats', 24), ('souvenirs', 20), ('art', 14), ('leather', 7), ('spices', 5)]


# ------------------------------------------------------------------------------ op
def life(doc, p=None, radius=300.0, density=1.0, budget=30, live=True, force=False, steps=None, **kw):
    """Street life around the focus (radius m): shops from OSM + stalls on tourist alleys + flower-pot walls +
    cafe terraces + photo corners + murals. Resumable (call until done=true)."""
    from . import rvt
    from .arch_ops import Env
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    if not ctx.done('arch.openings'):
        raise CKError('run arch.build first (street life hangs on the doors and facades)')
    env = Env(ctx)
    sl = ctx.state.setdefault('street', {'done': [], 'items': [], 'stalls': 0})
    seq = steps or ['shops', 'stalls', 'pots', 'cafes', 'corners', 'murals']
    S = ctx.session('street life')
    ok = False
    rep = {}
    try:
        L = _Life(ctx, env, rvt, float(radius), float(density), sl)
        for st in seq:
            if st in sl['done']:
                continue
            if ctx.budget.over(0.45):
                break
            rep[st] = getattr(L, st)()
            sl['done'].append(st)
            L.flush(st)
            S.tick(force=True)
        ok = True
    finally:
        S.end(ok)
    left = [s for s in seq if s not in sl['done']]
    if not left:
        ctx.mark_done('street.life')
        ctx.save('streetlife.json', {'art': sl['items'], 'frame': 'x east, y north, z up (m), CityKit local'})
    ctx.save_state()
    return {'done': not left, 'left': left, 'report': rep, 'textured_items': len(sl['items'])}


class _Life(object):
    def __init__(self, ctx, env, rvt, radius, density, sl):
        from .arch_ops import facades
        self.ctx, self.env, self.rvt, self.sl = ctx, env, rvt, sl
        self.R = radius
        self.dens = density
        self.focus = tuple(ctx.cfg.get('focus') or (0.0, 0.0))
        self.bld = ctx.state.get('bld', {})
        self.arch = ctx.state.get('arch', {})
        self.plan = dict((r['id'], r) for r in ctx.plan())
        self.G = env.G
        self.B = {'generic': Batch(), 'furniture': Batch(), 'planting': Batch()}
        self.used = set(tuple(x) for x in sl.get('used', []))
        self.pois = env.site.get('pois', [])
        self.spots = []
        for q in self.pois:
            t = q.get('tags', {})
            nm = ' '.join(str(t.get(k, '')) for k in ('name', 'name:en', 'name:fr')).lower()
            if t.get('tourism') in ('viewpoint', 'attraction', 'artwork', 'museum') or any(w in nm for w in SPOT_WORDS):
                self.spots.append((tuple(q['p']), nm))
        for a in env.site.get('areas', []):
            self.spots.append((tuple(geo.centroid(a['poly'])), 'square'))
        # doors on facades that face streets, inside the radius
        self.doors = []
        self._fcs = {}
        for bid, ar in self.arch.items():
            r = self.plan.get(bid)
            if not r or not ar.get('doors') or geo.dist(r['c'], self.focus) > self.R:
                continue
            b = env.geom.get(bid)
            info = self.bld.get(bid)
            if not b or not info:
                continue
            fcs = dict((f['i'], f) for f in facades(env, b, r, info))
            self._fcs[bid] = (fcs, info, r)
            for d in ar['doors']:
                fc = fcs.get(d[0])
                if fc is None or fc['sd'] > 3.5:
                    continue
                self.doors.append((bid, d, fc))

    # -------------------------------------------------------------- helpers
    def score(self, x, y):
        s = math.exp(-geo.dist((x, y), self.focus) / 140.0)
        for (pp, nm) in self.spots:
            d = geo.dist((x, y), pp)
            if d < 90:
                s += 0.8 * math.exp(-d / 35.0)
        return s

    def frame(self, fc, u, t):
        """Frame on the facade surface at the ground under u: origin there, u along, v up, w out."""
        from .arch_ops import _pt, _ground_at
        zg = _ground_at(self.env, fc, u, t)
        p = _pt(fc, u)
        o = fc['o']
        org = (p[0] + o[0] * t / 2, p[1] + o[1] * t / 2, zg)
        d = geo.norm(geo.sub(fc['b'], fc['a']))
        return Frame(org, (d[0], d[1], 0.0), (0.0, 0.0, 1.0), (o[0], o[1], 0.0)), zg

    def free_spans(self, bid, fc, t):
        from .arch_ops import _intervals
        ar = self.arch.get(bid, {})
        r = self.plan[bid]
        holes = [(d[1], d[3] + 0.5) for d in ar.get('doors', []) if d[0] == fc['i']]
        holes += [(w[1], w[3] + 0.35) for w in ar.get('wins', []) if w[0] == fc['i'] and w[2] - r['zg'] < 3.0]
        return _intervals(fc, holes)

    def flush(self, key):
        for cat, b in self.B.items():
            if b.empty():
                continue
            ids = self.rvt.ds_from_batch(self.ctx.doc, b, cat, 'CK Street Life', 'street.life', '%s_%s' % (key, cat),
                                         self.ctx.mats(list(b.m.keys())))
            self.ctx.remember('street.life', ids)
            self.B[cat] = Batch()
        self.sl['used'] = [list(x) for x in sorted(self.used)]

    def art_item(self, key, tex, fr, uc, vb, w, h, wo, tilt=0.0):
        """Record a textured canvas for Unreal (centre, axes, size)."""
        c = fr.p(uc, vb + h / 2.0, wo)
        ux, uy = fr.u[0], fr.u[1]
        n = (fr.w[0] * math.cos(tilt), fr.w[1] * math.cos(tilt), math.sin(tilt))
        v = (-fr.w[0] * math.sin(tilt), -fr.w[1] * math.sin(tilt), math.cos(tilt))
        self.sl['items'].append({'key': key, 'tex': tex, 'c': [round(x, 3) for x in c], 'u': [round(ux, 4), round(uy, 4), 0.0],
                                 'v': [round(x, 4) for x in v], 'n': [round(x, 4) for x in n], 'w': round(w, 3),
                                 'h': round(h, 3)})

    # -------------------------------------------------------------- steps
    def shops(self):
        n = 0
        for q in self.pois:
            t = q.get('tags', {})
            kind = SHOP_TYPES.get(t.get('shop')) or SHOP_TYPES.get(t.get('craft') and 'craft')
            nm = (str(t.get('name', '')) + ' ' + str(t.get('name:fr', ''))).lower()
            if t.get('shop') == 'convenience':
                kind = 'spices' if ('epice' in nm or 'spice' in nm) else ('souvenirs' if 'tradition' in nm else None)
            if 'tissage' in nm or 'laine' in nm or 'tissus' in nm:
                kind = 'textiles'
            if not kind or geo.dist(q['p'], self.focus) > self.R + 60:
                continue
            best = None
            for (bid, d, fc) in self.doors:
                if (bid, d[1]) in self.used:
                    continue
                pd = geo.dist(self._door_xy(fc, d), q['p'])
                if pd < 16 and (best is None or pd < best[0]):
                    best = (pd, bid, d, fc)
            if best is None:
                continue
            self.stall(kind, best[1], best[2], best[3], big=True)
            n += 1
        return {'shops': n}

    def _door_xy(self, fc, d):
        from .arch_ops import _pt
        return _pt(fc, d[1])

    def stalls(self):
        cnt = {}
        cand = []
        for (bid, d, fc) in self.doors:
            if (bid, d[1]) in self.used:
                continue
            x, y = self._door_xy(fc, d)
            s = self.score(x, y)
            rng = Rng(hseed('stall', bid, d[1]))
            if rng.random() < min(0.85, 0.42 * s * self.dens):
                cand.append((s, bid, d, fc, rng))
        cand.sort(key=lambda c: -c[0])
        for (s, bid, d, fc, rng) in cand[:int(160 * self.dens)]:
            kind = rng.weighted(STALL_MIX)
            self.stall(kind, bid, d, fc)
            cnt[kind] = cnt.get(kind, 0) + 1
        return cnt

    def stall(self, kind, bid, d, fc, big=False):
        fcs, info, r = self._fcs[bid]
        t = info['t']
        rng = Rng(hseed('st', kind, bid, d[1]))
        self.used.add((bid, d[1]))
        dw = d[3]
        spans = self.free_spans(bid, fc, t)
        u = d[1]
        # wall spans left/right of the door (within 4.5 m)
        left = [(a, b) for a, b in spans if b <= u - dw / 2 and b > u - 5.0]
        right = [(a, b) for a, b in spans if a >= u + dw / 2 and a < u + 5.0]
        segs = []
        if left:
            a, b = max(left, key=lambda s: s[1])
            segs.append((max(a, b - 3.2), b - 0.15))
        if right:
            a, b = min(right, key=lambda s: s[0])
            segs.append((a + 0.15, min(b, a + 3.2)))
        G = self.B['generic']
        F = self.B['furniture']
        for (ua, ub) in segs:
            span = ub - ua
            if span < 0.5:
                continue
            fr, zg = self.frame(fc, (ua + ub) / 2, t)
            mid = (ua + ub) / 2
            if kind == 'textiles':
                k = max(1, int(span / 1.05))
                for j in range(k):
                    uc = ua + span * (j + 0.5) / k - mid
                    wdt = min(1.0, span / k - 0.08)
                    cols = [rng.choice(TEXTILE) for _ in range(rng.randint(3, 6))]
                    textile(G, fr, uc, 2.75, wdt, rng.uniform(1.6, 2.1), 0.05, cols, rng, 'h' if rng.chance(0.6) else 'v')
                if rng.chance(0.7):
                    bench(F, fr, 0.0, 0.0, min(1.3, span), 0.42, 0.45)
                    blanket_stack(G, fr, 0.0, 0.45, min(1.1, span - 0.1), rng.randint(4, 7), rng)
            elif kind == 'hats':
                rows = 2 if span < 1.2 else 3
                for rr in range(rows):
                    nh = max(1, int(span / 0.5))
                    for j in range(nh):
                        uc = ua + span * (j + 0.5) / nh - mid
                        hat_wall(G, fr, uc, 1.15 + rr * 0.55, 0.02, rng.uniform(0.17, 0.21), rng)
                for j in range(rng.randint(2, 4)):
                    x, y, z = fr.p(rng.uniform(-span / 2, span / 2), 0.0, rng.uniform(0.25, 0.45))
                    for s in range(rng.randint(2, 5)):
                        hat_up(G, x, y, self.G.zmax_tri(x, y) + 0.02 + s * 0.035, rng.uniform(0.17, 0.2), rng)
                for j in range(rng.randint(2, 4)):
                    x, y, z = fr.p(rng.uniform(-span / 2, span / 2), 0.0, rng.uniform(0.3, 0.6))
                    basket(G, x, y, self.G.zmax_tri(x, y), rng.uniform(0.14, 0.24), rng.uniform(0.16, 0.3), rng)
            elif kind == 'souvenirs':
                shelf_w = min(1.4, span)
                shelf(F, fr, 0.0, shelf_w, 0.35, (0.35, 0.85, 1.35))
                for lvl in (0.35, 0.85, 1.35):
                    m = max(2, int(shelf_w / 0.26))
                    for j in range(m):
                        x, y, z = fr.p(-shelf_w / 2 + shelf_w * (j + 0.5) / m, lvl + 0.03, 0.18)
                        pottery(G, x, y, z, rng)
                cols = max(2, int(span / 0.38))
                for rr in range(2):
                    for j in range(cols):
                        uc = ua + span * (j + 0.5) / cols - mid
                        wall_plate(G, fr, uc, 1.95 + rr * 0.42, 0.02, rng.uniform(0.12, 0.17), rng)
                for j in range(rng.randint(1, 3)):
                    lantern(G, fr, rng.uniform(-span / 2, span / 2), 2.75, 0.35, rng)
            elif kind == 'leather':
                nb = max(2, int(span / 0.42))
                for rr in range(2):
                    for j in range(nb):
                        uc = ua + span * (j + 0.5) / nb - mid
                        bag(G, fr, uc, 1.4 + rr * 0.6, 0.02, rng.choice(LEATHER), rng)
                for j in range(rng.randint(2, 4)):
                    x, y, z = fr.p(rng.uniform(-span / 2, span / 2), 0.0, rng.uniform(0.3, 0.5))
                    pouf(G, x, y, self.G.zmax_tri(x, y), rng.choice(LEATHER), rng)
                babouches(G, fr, 0.0, 0.0, min(1.2, span), rng)
            elif kind == 'art':
                np_ = max(1, int(span / 0.62))
                for rr in range(2):
                    for j in range(np_):
                        uc = ua + span * (j + 0.5) / np_ - mid
                        w = rng.uniform(0.38, 0.55)
                        h = w * rng.uniform(1.1, 1.35)
                        vb = 1.05 + rr * 0.85
                        k = rng.randint(1, 8)
                        painting(G, fr, uc, vb, w, h, 0.02, k)
                        self.art_item('art%d' % k, 'T_Art_%d' % k, fr, uc, vb, w, h, 0.045)
                for j in range(rng.randint(2, 4)):     # leaning against the wall at the bottom
                    uc = rng.uniform(-span / 2 + 0.3, span / 2 - 0.3)
                    w = rng.uniform(0.45, 0.7)
                    h = w * rng.uniform(1.1, 1.3)
                    k = rng.randint(1, 8)
                    tilt = 0.12
                    fr2 = Frame(fr.p(uc, 0.0, 0.03 + h * math.sin(tilt)), fr.u,
                                (-fr.w[0] * math.sin(tilt), -fr.w[1] * math.sin(tilt), math.cos(tilt)), fr.w)
                    painting(G, fr2, 0.0, 0.02, w, h, 0.0, k)
                    self.art_item('art%d' % k, 'T_Art_%d' % k, fr2, 0.0, 0.02, w, h, 0.025)
            elif kind == 'spices':
                table_rect(F, fr, 0.0, 0.5, min(1.3, span), 0.55, 0.78)
                m = max(3, int(min(1.3, span) / 0.3))
                for j in range(m):
                    x, y, z = fr.p(-min(1.3, span) / 2 + min(1.3, span) * (j + 0.5) / m, 0.8, 0.5 + rng.uniform(-0.1, 0.1))
                    spice_cone(G, x, y, z, rng.choice(SPICE), rng)
                for j in range(rng.randint(2, 3)):
                    x, y, z = fr.p(rng.uniform(-span / 2, span / 2), 0.0, rng.uniform(0.3, 0.5))
                    basket(G, x, y, self.G.zmax_tri(x, y), 0.2, 0.22, rng, fill=rng.choice(SPICE))
        self.sl['stalls'] = self.sl.get('stalls', 0) + 1

    def pots(self):
        """Walls of colourful flower pots on the stepped alleys around photo spots (like Callejon El Asri)."""
        n = 0
        for (bid, (fcs, info, r)) in sorted(self._fcs.items()):
            t = info['t']
            for fc in fcs.values():
                if fc['sd'] > 2.5:
                    continue
                mid = ((fc['a'][0] + fc['b'][0]) / 2, (fc['a'][1] + fc['b'][1]) / 2)
                near = min([geo.dist(mid, pp) for (pp, nm) in self.spots if nm != 'square'] or [999])
                rng = Rng(hseed('potwall', bid, fc['i']))
                prob = 0.75 if near < 30 else (0.18 if near < 80 else 0.04)
                if not rng.chance(prob * self.dens):
                    continue
                for (ua, ub) in self.free_spans(bid, fc, t):
                    span = ub - ua
                    if span < 0.8:
                        continue
                    fr, zg = self.frame(fc, (ua + ub) / 2, t)
                    cols = max(1, int(span / 0.55))
                    rows = rng.randint(2, 4)
                    for rr in range(rows):
                        for j in range(cols):
                            if rng.chance(0.25):
                                continue
                            uc = -span / 2 + span * (j + 0.5) / cols + rng.uniform(-0.08, 0.08)
                            wall_pot(self.B['planting'], fr, uc, 1.15 + rr * 0.5 + rng.uniform(-0.05, 0.05), rng)
                            n += 1
        return {'pots': n}

    def cafes(self):
        """Round tables, chairs and parasols on the squares in front of cafes and restaurants."""
        n = 0
        F = self.B['furniture']
        areas = [a for a in self.env.site.get('areas', []) if a.get('kind') == 'plaza']
        placed = []
        for q in self.pois:
            t = q.get('tags', {})
            if t.get('amenity') not in ('cafe', 'restaurant'):
                continue
            if geo.dist(q['p'], self.focus) > self.R + 50:
                continue
            for a in areas:
                poly = a['poly']
                c = geo.centroid(poly)
                inside = geo.point_in_poly(q['p'][0], q['p'][1], poly)
                dmin = min(geo.seg_dist(q['p'], poly[i], poly[(i + 1) % len(poly)])[0] for i in range(len(poly)))
                if not inside and dmin > 9:
                    continue
                rng = Rng(hseed('cafe', q['id']))
                dvec = geo.norm(geo.sub(c, q['p']))
                if dvec == (0.0, 0.0):
                    dvec = (1.0, 0.0)
                side = geo.perp_left(dvec)
                k = 0
                for (fa, fb) in ((3.0, 0.0), (3.2, 2.2), (3.2, -2.2), (5.6, 1.1), (5.6, -1.1), (8.0, 0.0)):
                    if k >= rng.randint(3, 6):
                        break
                    x = q['p'][0] + dvec[0] * fa + side[0] * fb
                    y = q['p'][1] + dvec[1] * fa + side[1] * fb
                    if not geo.point_in_poly(x, y, poly):
                        continue
                    if any(geo.dist((x, y), pp) < 1.9 for pp in placed):
                        continue
                    if self.env.street_dist(x, y, 3.0) < -0.5 and False:
                        continue
                    z = self.G.zmax_tri(x, y)
                    table_round(F, x, y, z)
                    nc = rng.randint(2, 4)
                    for c_ in range(nc):
                        ang = 2 * math.pi * c_ / nc + rng.uniform(-0.3, 0.3)
                        cx, cy = x + math.cos(ang) * 0.62, y + math.sin(ang) * 0.62
                        chair(F, cx, cy, self.G.zmax_tri(cx, cy), ang + math.pi)
                    if rng.chance(0.5):
                        parasol(F, x, y, z, rng)
                    placed.append((x, y))
                    k += 1
                    n += 1
                break
        return {'tables': n}

    def corners(self):
        """Decorated photo corners (\"1 DH la photo\"): pots, lanterns, wagon wheel, tea table, stools, jars."""
        n = 0
        G = self.B['generic']
        F = self.B['furniture']
        for (pp, nm) in self.spots:
            if nm == 'square' or geo.dist(pp, self.focus) > self.R + 40:
                continue
            best = None
            for (bid, (fcs, info, r)) in self._fcs.items():
                for fc in fcs.values():
                    q, (d, _) = fc, geo.seg_dist(pp, fc['a'], fc['b'])
                    if d < 10 and (best is None or d < best[0]):
                        best = (d, bid, fc, info)
            if best is None:
                continue
            _, bid, fc, info = best
            t = info['t']
            spans = [s for s in self.free_spans(bid, fc, t) if s[1] - s[0] > 2.0]
            if not spans:
                continue
            ua, ub = max(spans, key=lambda s: s[1] - s[0])
            rng = Rng(hseed('corner', bid, fc['i']))
            fr, zg = self.frame(fc, (ua + ub) / 2, t)
            span = min(ub - ua, 3.6)
            wagon_wheel(G, fr, -span / 4, 0.0, 0.05, 0.45)
            for j in range(rng.randint(5, 9)):
                wall_pot(self.B['planting'], fr, rng.uniform(-span / 2 + 0.2, span / 2 - 0.2), rng.uniform(1.3, 2.7), rng)
            lantern(G, fr, span / 4, 2.4, 0.3, rng)
            x, y, z = fr.p(0.1, 0.0, 0.8)
            z = self.G.zmax_tri(x, y)
            table_low(F, x, y, z, rng)
            for s in (-0.55, 0.6):
                sx, sy, sz = fr.p(0.1 + s, 0.0, 0.7)
                stool(F, sx, sy, self.G.zmax_tri(sx, sy))
            for j in range(rng.randint(2, 4)):
                jx, jy, jz = fr.p(rng.uniform(-span / 2, span / 2), 0.0, 0.25)
                jar(G, jx, jy, self.G.zmax_tri(jx, jy), rng.uniform(0.35, 0.6), rng.choice(['terracotta', 'copper',
                                                                                             'ceramic_blue']))
            rug_ground(G, fr, 0.1, 0.8, 1.6, 1.0, rng)
            n += 1
        return {'corners': n}

    def murals(self):
        """Painted murals on blank walls facing the squares and at OSM artworks."""
        n = 0
        targets = [tuple(q['p']) for q in self.pois if q.get('tags', {}).get('tourism') == 'artwork']
        for a in self.env.site.get('areas', []):
            if geo.dist(geo.centroid(a['poly']), self.focus) < self.R:
                targets.append(tuple(geo.centroid(a['poly'])))
        done_b = set()
        for k, tp in enumerate(targets[:8]):
            best = None
            for (bid, (fcs, info, r)) in self._fcs.items():
                if bid in done_b:
                    continue
                for fc in fcs.values():
                    d, _ = geo.seg_dist(tp, fc['a'], fc['b'])
                    if d > 25 or fc['sd'] > 4:
                        continue
                    spans = [s for s in self.free_spans(bid, fc, info['t']) if s[1] - s[0] > 3.2]
                    if spans and (best is None or d < best[0]):
                        best = (d, bid, fc, info, max(spans, key=lambda s: s[1] - s[0]))
            if best is None:
                continue
            _, bid, fc, info, (ua, ub) = best
            done_b.add(bid)
            fr, zg = self.frame(fc, (ua + ub) / 2, info['t'])
            w = min(ub - ua - 0.4, 5.5)
            h = min(2.6, w * 0.62)
            mk = 1 + (k % 3)
            extrude_uv(self.B['generic'], fr, [(-w / 2, 0.9), (w / 2, 0.9), (w / 2, 0.9 + h), (-w / 2, 0.9 + h)],
                       0.0, 0.012, 'mural%d' % mk)
            self.art_item('mural%d' % mk, 'T_Mural_%d' % mk, fr, 0.0, 0.9, w, h, 0.02)
            n += 1
        return {'murals': n}


# ------------------------------------------------------------------------------ geometry (frame u,v,w metres)
def _reg(u, v, r, n, rot=0.0):
    return [(u + r * math.cos(rot + 2 * math.pi * k / n), v + r * math.sin(rot + 2 * math.pi * k / n)) for k in range(n)]


def textile(B, fr, uc, vtop, w, h, w0, cols, rng, stripes='h'):
    """Hanging blanket with folds; horizontal or vertical stripes of `cols`."""
    nf = max(4, int(w / 0.14))
    us = [uc - w / 2 + w * i / float(nf) for i in range(nf + 1)]
    ws = [w0 + 0.025 + (0.035 if i % 2 else 0.0) + rng.uniform(0, 0.01) for i in range(nf + 1)]
    vb = vtop - h
    if stripes == 'h':
        nb = len(cols) * 2
        edges = [vb + h * k / float(nb) for k in range(nb + 1)]
        for k in range(nb):
            m = cols[k % len(cols)]
            for i in range(nf):
                a = fr.p(us[i], edges[k], ws[i])
                b = fr.p(us[i + 1], edges[k], ws[i + 1])
                c = fr.p(us[i + 1], edges[k + 1], ws[i + 1])
                d = fr.p(us[i], edges[k + 1], ws[i])
                B.quad(a, b, c, d, m)
    else:
        for i in range(nf):
            m = cols[(i // 2) % len(cols)]
            a = fr.p(us[i], vb, ws[i])
            b = fr.p(us[i + 1], vb, ws[i + 1])
            c = fr.p(us[i + 1], vtop, ws[i + 1])
            d = fr.p(us[i], vtop, ws[i])
            B.quad(a, b, c, d, m)
    meshes.box_uv(B, fr, uc - w / 2 - 0.05, uc + w / 2 + 0.05, vtop, vtop + 0.03, w0, w0 + 0.05, 'wood_dark')


def blanket_stack(B, fr, uc, v0, w, n, rng):
    v = v0
    for i in range(n):
        th = rng.uniform(0.05, 0.08)
        meshes.box_uv(B, fr, uc - w / 2 + rng.uniform(0, 0.05), uc + w / 2 - rng.uniform(0, 0.05), v, v + th,
                      0.06, 0.06 + rng.uniform(0.32, 0.38), rng.choice(TEXTILE))
        v += th


def bench(B, fr, uc, v0, w, d, h):
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, v0 + h - 0.05, v0 + h, 0.04, 0.04 + d, 'wood_dark')
    for su in (-w / 2 + 0.04, w / 2 - 0.08):
        for sw in (0.06, d - 0.02):
            meshes.box_uv(B, fr, uc + su, uc + su + 0.04, v0 - 0.3, v0 + h - 0.05, sw, sw + 0.04, 'wood_dark')


def hat_wall(B, fr, uc, vc, w0, r, rng):
    """Jebli straw hat hung flat on the wall, crown facing out, wool pompoms."""
    extrude_uv(B, fr, _reg(uc, vc, r, 14), w0, w0 + 0.012, 'straw')
    extrude_uv(B, fr, _reg(uc, vc, r * 0.45, 10), w0 + 0.012, w0 + 0.1, 'straw')
    cols = [rng.choice(TEXTILE) for _ in range(3)]
    for k in range(rng.randint(5, 8)):
        a = 2 * math.pi * k / 7.0 + rng.uniform(-0.2, 0.2)
        rr = r * rng.uniform(0.55, 0.85)
        p = fr.p(uc + rr * math.cos(a), vc + rr * math.sin(a), w0 + 0.04)
        meshes.blob(B, p[0], p[1], p[2], 0.032, 0.032, 0.032, cols[k % 3], rng, 0.2)


def hat_up(B, x, y, z, r, rng):
    meshes.cylinder(B, x, y, z, r, 0.012, 'straw', n=14)
    meshes.cylinder(B, x, y, z + 0.012, r * 0.5, 0.11, 'straw', n=10, r_top=r * 0.22)
    cols = [rng.choice(TEXTILE) for _ in range(3)]
    for k in range(rng.randint(4, 7)):
        a = 2 * math.pi * k / 6.0 + rng.uniform(-0.2, 0.2)
        rr = r * rng.uniform(0.6, 0.9)
        meshes.blob(B, x + rr * math.cos(a), y + rr * math.sin(a), z + 0.04, 0.03, 0.03, 0.03, cols[k % 3], rng, 0.2)


def basket(B, x, y, z, r, h, rng, fill=None):
    meshes.cylinder(B, x, y, z, r * 0.78, h, 'straw', n=14, r_top=r)
    meshes.cylinder(B, x, y, z + h, r * 1.03, 0.025, 'straw', n=14, r_top=r * 1.03)
    if fill:
        meshes.cylinder(B, x, y, z + h - 0.03, r * 0.95, 0.05, fill, n=12, r_top=r * 0.3)


def lathe(B, x, y, z, prof, mat, n=12):
    rings = []
    for (r, h) in prof:
        rings.append([(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n), z + h)
                      for k in range(n)])
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(n):
            B.quad(a[k], a[(k + 1) % n], b[(k + 1) % n], b[k], mat)
    top = rings[-1]
    if prof[-1][0] > 0.005:
        B.fan([(p[0], p[1], p[2]) for p in top], mat)


def pottery(B, x, y, z, rng):
    m = rng.choice(CERAMIC)
    k = rng.randint(0, 2)
    if k == 0:   # tagine
        meshes.cylinder(B, x, y, z, 0.13, 0.02, m, n=14, r_top=0.15)
        meshes.cylinder(B, x, y, z + 0.02, 0.12, 0.15, rng.choice(CERAMIC), n=14, r_top=0.012)
    elif k == 1:  # vase
        s = rng.uniform(0.7, 1.1)
        lathe(B, x, y, z, [(0.05 * s, 0), (0.09 * s, 0.06 * s), (0.1 * s, 0.14 * s), (0.06 * s, 0.22 * s),
                           (0.04 * s, 0.27 * s), (0.055 * s, 0.3 * s)], m)
    else:        # bowl stack
        for i in range(rng.randint(2, 4)):
            meshes.cylinder(B, x, y, z + i * 0.035, 0.06, 0.05, m, n=14, r_top=0.12)


def wall_plate(B, fr, uc, vc, w0, r, rng):
    extrude_uv(B, fr, _reg(uc, vc, r, 16), w0, w0 + 0.015, rng.choice(CERAMIC))
    extrude_uv(B, fr, _reg(uc, vc, r * 0.62, 14), w0 + 0.015, w0 + 0.02, rng.choice(CERAMIC))
    extrude_uv(B, fr, _reg(uc, vc, r * 0.25, 10), w0 + 0.02, w0 + 0.024, rng.choice(CERAMIC))


def lantern(B, fr, uc, vtop, wo, rng):
    x, y, z = fr.p(uc, vtop, wo)
    meshes.box_uv(B, fr, uc - 0.01, uc + 0.01, vtop - 0.02, vtop + 0.02, 0.0, wo, 'iron')
    meshes.cylinder(B, x, y, z - 0.45, 0.1, 0.32, 'brass', n=8, r_top=0.12)
    meshes.cylinder(B, x, y, z - 0.13, 0.12, 0.1, 'brass', n=8, r_top=0.02)
    meshes.blob(B, x, y, z - 0.29, 0.07, 0.07, 0.11, 'lamp', None, 0.0)


def bag(B, fr, uc, vc, w0, m, rng):
    w = rng.uniform(0.24, 0.32)
    h = rng.uniform(0.2, 0.28)
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, vc - h, vc, w0, w0 + 0.08, m)
    meshes.box_uv(B, fr, uc - 0.012, uc + 0.012, vc, vc + 0.14, w0 + 0.035, w0 + 0.045, 'leather')
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, vc - 0.06, vc - 0.04, w0 + 0.08, w0 + 0.085, 'brass')


def pouf(B, x, y, z, m, rng):
    meshes.cylinder(B, x, y, z, 0.24, 0.3, m, n=16, r_top=0.25)
    meshes.dome(B, x, y, z + 0.3, 0.25, m, rings=3, n=16, hfac=0.2)


def babouches(B, fr, uc, v0, w, rng):
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, v0 + 0.3, v0 + 0.33, 0.05, 0.4, 'wood_light')
    n = int(w / 0.14)
    for i in range(n):
        u = uc - w / 2 + 0.07 + i * 0.14
        m = rng.choice(['tx_yellow', 'tx_red', 'leather_tan', 'tx_blue', 'tx_white', 'tx_green'])
        meshes.box_uv(B, fr, u - 0.045, u + 0.045, v0 + 0.33, v0 + 0.39, 0.08, 0.36, m)


def spice_cone(B, x, y, z, m, rng):
    meshes.cylinder(B, x, y, z, 0.17, 0.035, 'brass', n=14)
    meshes.cylinder(B, x, y, z + 0.035, 0.15, rng.uniform(0.18, 0.28), m, n=14, r_top=0.015)


def shelf(B, fr, uc, w, d, levels):
    for lv in levels:
        meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, lv, lv + 0.03, 0.02, 0.02 + d, 'wood_light')
    top = max(levels) + 0.35
    for su in (-w / 2, w / 2 - 0.04):
        meshes.box_uv(B, fr, uc + su, uc + su + 0.04, -0.3, top, 0.02, 0.06, 'wood_light')
        meshes.box_uv(B, fr, uc + su, uc + su + 0.04, -0.3, top, d - 0.02, d + 0.02, 'wood_light')


def painting(B, fr, uc, vb, w, h, w0, k):
    f = 0.035
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, vb, vb + h, w0, w0 + 0.018, 'art%d' % k)
    meshes.box_uv(B, fr, uc - w / 2 - f, uc + w / 2 + f, vb - f, vb, w0, w0 + 0.035, 'wood_dark')
    meshes.box_uv(B, fr, uc - w / 2 - f, uc + w / 2 + f, vb + h, vb + h + f, w0, w0 + 0.035, 'wood_dark')
    meshes.box_uv(B, fr, uc - w / 2 - f, uc - w / 2, vb, vb + h, w0, w0 + 0.035, 'wood_dark')
    meshes.box_uv(B, fr, uc + w / 2, uc + w / 2 + f, vb, vb + h, w0, w0 + 0.035, 'wood_dark')


def table_rect(B, fr, uc, wc, w, d, h):
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, h - 0.04, h, wc - d / 2, wc + d / 2, 'wood_light')
    for su in (-w / 2 + 0.03, w / 2 - 0.07):
        for sw in (wc - d / 2 + 0.03, wc + d / 2 - 0.07):
            meshes.box_uv(B, fr, uc + su, uc + su + 0.04, -0.3, h - 0.04, sw, sw + 0.04, 'wood_light')


def table_round(B, x, y, z):
    meshes.cylinder(B, x, y, z + 0.72, 0.36, 0.03, 'table', n=18)
    meshes.cylinder(B, x, y, z, 0.03, 0.72, 'table', n=6)
    meshes.cylinder(B, x, y, z, 0.22, 0.03, 'table', n=12)


def chair(B, x, y, z, ang):
    c, s = math.cos(ang), math.sin(ang)

    def P(u, v):
        return (x + u * c - v * s, y + u * s + v * c)
    meshes.prism(B, [P(-0.21, -0.21), P(0.21, -0.21), P(0.21, 0.21), P(-0.21, 0.21)], z + 0.43, z + 0.47, 'chair',
                 'cushion', 'chair')
    for (u, v) in ((-0.18, -0.18), (0.18, -0.18), (0.18, 0.18), (-0.18, 0.18)):
        q = P(u, v)
        meshes.box(B, q[0], q[1], z, 0.035, 0.035, 0.43, 'chair', ang)
    q = P(-0.2, 0.0)
    meshes.box(B, q[0], q[1], z + 0.47, 0.04, 0.42, 0.45, 'chair', ang)


def parasol(B, x, y, z, rng):
    meshes.cylinder(B, x, y, z, 0.025, 2.35, 'wood_light', n=6)
    meshes.cylinder(B, x, y, z + 2.0, 1.35, 0.06, 'umbrella', n=12, r_top=1.3)
    meshes.pyramid(B, meshes.reg_poly(x, y, 1.33, 12), z + 2.06, 0.38, 'umbrella')


def table_low(B, x, y, z, rng):
    meshes.cylinder(B, x, y, z, 0.32, 0.32, 'wood_dark', n=10, r_top=0.32)
    meshes.cylinder(B, x, y, z + 0.32, 0.3, 0.02, 'brass', n=18)
    meshes.dome(B, x, y, z + 0.34, 0.07, 'brass', rings=3, n=10)
    meshes.cylinder(B, x, y, z + 0.4, 0.015, 0.07, 'brass', n=5)
    for k in range(4):
        a = k * math.pi / 2 + 0.4
        meshes.cylinder(B, x + 0.17 * math.cos(a), y + 0.17 * math.sin(a), z + 0.34, 0.025, 0.08, 'glass', n=6,
                        r_top=0.03)


def stool(B, x, y, z):
    meshes.cylinder(B, x, y, z, 0.15, 0.38, 'wood_light', n=10, r_top=0.17)
    meshes.cylinder(B, x, y, z + 0.38, 0.17, 0.04, 'cushion', n=12)


def jar(B, x, y, z, h, m):
    lathe(B, x, y, z, [(0.07 * h / 0.5, 0), (0.17 * h / 0.5, 0.15 * h / 0.5), (0.19 * h / 0.5, 0.28 * h / 0.5),
                       (0.1 * h / 0.5, 0.43 * h / 0.5), (0.07 * h / 0.5, h), (0.09 * h / 0.5, h + 0.02)], m, n=12)


def rug_ground(B, fr, uc, wc, w, d, rng):
    cols = [rng.choice(TEXTILE) for _ in range(3)]
    x0, y0, z0 = fr.p(uc, 0.0, wc)
    meshes.box_uv(B, fr, uc - w / 2, uc + w / 2, 0.0, 0.012, wc - d / 2, wc + d / 2, cols[0])
    meshes.box_uv(B, fr, uc - w / 2 + 0.12, uc + w / 2 - 0.12, 0.012, 0.016, wc - d / 2 + 0.12, wc + d / 2 - 0.12, cols[1])
    meshes.box_uv(B, fr, uc - w / 4, uc + w / 4, 0.016, 0.02, wc - d / 6, wc + d / 6, cols[2])


def wagon_wheel(B, fr, uc, vc0, w0, r):
    vc = vc0 + r + 0.05
    n = 18
    for k in range(n):
        a0 = 2 * math.pi * k / n
        a1 = 2 * math.pi * (k + 1) / n
        p0 = (uc + r * math.cos(a0), vc + r * math.sin(a0))
        p1 = (uc + r * math.cos(a1), vc + r * math.sin(a1))
        q1 = (uc + (r - 0.06) * math.cos(a1), vc + (r - 0.06) * math.sin(a1))
        q0 = (uc + (r - 0.06) * math.cos(a0), vc + (r - 0.06) * math.sin(a0))
        extrude_uv(B, fr, [p0, p1, q1, q0], w0, w0 + 0.06, 'wood_dark')
    for k in range(8):
        a = 2 * math.pi * k / 8
        ca, sa = math.cos(a), math.sin(a)
        nx, ny = -sa * 0.018, ca * 0.018
        pts = [(uc + nx, vc + ny), (uc + ca * (r - 0.05) + nx, vc + sa * (r - 0.05) + ny),
               (uc + ca * (r - 0.05) - nx, vc + sa * (r - 0.05) - ny), (uc - nx, vc - ny)]
        extrude_uv(B, fr, pts, w0 + 0.015, w0 + 0.045, 'wood_dark')
    extrude_uv(B, fr, _reg(uc, vc, 0.07, 10), w0, w0 + 0.09, 'wood_dark')


def wall_pot(B, fr, uc, vc, rng):
    m = rng.choice(POTS)
    x, y, z = fr.p(uc, vc, 0.14)
    meshes.cylinder(B, x, y, z, 0.075, 0.15, m, n=10, r_top=0.105)
    meshes.cylinder(B, x, y, z + 0.15, 0.11, 0.02, m, n=10, r_top=0.11)
    meshes.blob(B, x, y, z + 0.24, 0.15, 0.15, 0.13, 'leaf%d' % rng.randint(1, 3), rng, 0.3)
    if rng.chance(0.4):
        meshes.blob(B, x + rng.uniform(-0.08, 0.08), y + rng.uniform(-0.08, 0.08), z + 0.3, 0.05, 0.05, 0.05,
                    rng.choice(['tx_red', 'tx_pink', 'tx_yellow', 'tx_white', 'tx_purple']), rng, 0.2)
    meshes.box_uv(B, fr, uc - 0.02, uc + 0.02, vc - 0.03, vc, 0.0, 0.1, 'iron')
