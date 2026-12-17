# CityKit - style presets, detail levels and per-building planning (pure Python)
import math
from . import geo
from .compat import Rng, hseed, to_float, asciiize
from .palettes import parse_colour

# Each style is a compact rule-set. '_new' keys apply outside the old town.
STYLES = {
    'chefchaouen': dict(
        desc='Blue Rif medina: 2-3 storey lime-washed masonry, flat terraces + red tile roofs, horseshoe '
             'doors, small grilled windows, stepped blue alleys, flower pots, octagonal minaret',
        palette='chefchaouen',
        levels={1: 6, 2: 44, 3: 38, 4: 12}, levels_new={2: 15, 3: 35, 4: 35, 5: 15},
        fh=2.9, gfh=3.1, wall_t=0.45, wall_t_new=0.25, parapet=0.8, parapet_new=1.0,
        roof={'flat': 58, 'tile': 42}, roof_new={'flat': 92, 'tile': 8}, tile_slope=24, overhang=0.30,
        var={1: 16, 2: 16, 3: 14, 4: 14, 5: 12, 6: 10, 7: 10, 8: 8}, var_new={7: 55, 8: 45},
        win=dict(w=0.65, h=0.85, sill=1.15, spacing=4.2, gf=0.3, grille=0.85, shutter=0.25, arch='flat', frame=0.12, keep=0.7),
        win_new=dict(w=1.2, h=1.3, sill=0.9, spacing=3.0, gf=0.6, grille=0.25, shutter=0.0, arch='flat', frame=0.08),
        door=dict(w=1.05, h=2.25, arch='horseshoe', frame=0.22, steps=2),
        door_new=dict(w=1.0, h=2.2, arch='flat', frame=0.10, steps=1),
        det=dict(pots=0.5, plinth=0.55, cabin=0.35, tank=0.12, alley_arch=0.25, lamps=0.15, dish=0.06),
        streets={'pedestrian': 3.0, 'footway': 1.9, 'path': 1.6, 'steps': 1.8, 'living_street': 3.5,
                 'service': 3.5, 'residential': 5.5, 'unclassified': 5.5},
        steps_slope=0.07,
        trees={'olive': 30, 'fig': 15, 'cypress': 15, 'palm': 5, 'broadleaf': 25, 'pine': 10},
        mosque=dict(minaret='octagon', roof='tile', minaret_h=22.0, minaret_w=3.6),
    ),
    'ksar': dict(
        desc='Earthen ksar (Ait Ben Haddou, Draa, Todra): rammed-earth houses and tighremt towers, '
             'flat roofs with stepped merlons, few tiny windows, ochre-red palette',
        palette='ksar',
        levels={1: 15, 2: 45, 3: 30, 4: 10}, levels_new={1: 30, 2: 50, 3: 20},
        fh=2.8, gfh=3.0, wall_t=0.6, wall_t_new=0.3, parapet=0.9, parapet_new=0.7,
        roof={'flat': 100}, roof_new={'flat': 100}, tile_slope=0, overhang=0.0,
        var={1: 25, 2: 20, 3: 20, 4: 15, 5: 10, 6: 10}, var_new={2: 50, 3: 50},
        win=dict(w=0.35, h=0.5, sill=1.6, spacing=4.5, gf=0.1, grille=0.3, shutter=0.0, arch='flat', frame=0.06),
        win_new=dict(w=0.8, h=1.0, sill=1.0, spacing=3.5, gf=0.3, grille=0.4, shutter=0.0, arch='flat', frame=0.08),
        door=dict(w=1.1, h=2.2, arch='round', frame=0.0, steps=0),
        door_new=dict(w=1.0, h=2.2, arch='flat', frame=0.1, steps=0),
        det=dict(pots=0.0, plinth=0.0, cabin=0.15, tank=0.0, alley_arch=0.3, lamps=0.0, dish=0.03, merlons=0.85,
                 towers=0.18),
        streets={'pedestrian': 3.0, 'footway': 2.0, 'path': 1.6, 'steps': 1.8, 'track': 3.0},
        steps_slope=0.10,
        trees={'palm': 70, 'olive': 15, 'broadleaf': 15},
        mosque=dict(minaret='square', roof='flat', minaret_h=18.0, minaret_w=3.2),
    ),
    'medina': dict(
        desc='Imperial-city medina (Fes, Marrakech, Rabat): ochre/pink plastered houses, riads, flat roofs, '
             'green-tiled mosque roofs, square minarets',
        palette='medina',
        levels={1: 5, 2: 40, 3: 40, 4: 15}, levels_new={3: 30, 4: 40, 5: 30},
        fh=3.0, gfh=3.4, wall_t=0.45, wall_t_new=0.25, parapet=0.9, parapet_new=1.0,
        roof={'flat': 95, 'tile_green': 5}, roof_new={'flat': 100}, tile_slope=28, overhang=0.25,
        var={1: 20, 2: 18, 3: 16, 4: 14, 5: 12, 6: 10, 7: 5, 8: 5}, var_new={7: 50, 8: 50},
        win=dict(w=0.7, h=0.95, sill=1.2, spacing=3.6, gf=0.25, grille=0.8, shutter=0.2, arch='flat', frame=0.1),
        win_new=dict(w=1.2, h=1.3, sill=0.9, spacing=3.0, gf=0.6, grille=0.2, shutter=0.0, arch='flat', frame=0.08),
        door=dict(w=1.2, h=2.4, arch='horseshoe', frame=0.25, steps=1),
        door_new=dict(w=1.0, h=2.2, arch='flat', frame=0.1, steps=1),
        det=dict(pots=0.15, plinth=0.3, cabin=0.3, tank=0.1, alley_arch=0.2, lamps=0.1, dish=0.12),
        streets={'pedestrian': 3.2, 'footway': 2.2, 'path': 1.8, 'steps': 2.0, 'living_street': 3.5},
        steps_slope=0.10,
        trees={'palm': 30, 'olive': 25, 'broadleaf': 35, 'cypress': 10},
        mosque=dict(minaret='square', roof='tile_green', minaret_h=30.0, minaret_w=5.0),
    ),
    'whitewashed': dict(
        desc='Whitewashed Mediterranean village (Cyclades, Andalusia, Sidi Bou Said): cubic white houses, '
             'blue doors and shutters, domes, terraces',
        palette='whitewashed',
        levels={1: 30, 2: 50, 3: 20}, levels_new={2: 50, 3: 40, 4: 10},
        fh=2.9, gfh=3.0, wall_t=0.45, wall_t_new=0.25, parapet=0.6, parapet_new=0.9,
        roof={'flat': 85, 'tile': 15}, roof_new={'flat': 85, 'tile': 15}, tile_slope=22, overhang=0.2,
        var={7: 70, 8: 20, 6: 10}, var_new={7: 70, 8: 30},
        win=dict(w=0.8, h=1.0, sill=1.0, spacing=3.0, gf=0.5, grille=0.1, shutter=0.7, arch='flat', frame=0.1),
        win_new=dict(w=1.1, h=1.2, sill=0.9, spacing=3.0, gf=0.6, grille=0.1, shutter=0.4, arch='flat', frame=0.08),
        door=dict(w=1.0, h=2.2, arch='round', frame=0.12, steps=1),
        door_new=dict(w=1.0, h=2.2, arch='flat', frame=0.1, steps=1),
        det=dict(pots=0.35, plinth=0.2, cabin=0.2, tank=0.05, alley_arch=0.1, lamps=0.15, dish=0.03, domes=0.04),
        streets={'pedestrian': 3.0, 'footway': 2.0, 'path': 1.6, 'steps': 2.0},
        steps_slope=0.08,
        trees={'olive': 40, 'cypress': 20, 'palm': 10, 'broadleaf': 30},
        mosque=dict(minaret='square', roof='flat', minaret_h=18.0, minaret_w=3.0),
    ),
    'european': dict(
        desc='European old town: 3-5 storey rendered houses, steep pitched tile roofs, regular windows',
        palette='european',
        levels={2: 15, 3: 35, 4: 35, 5: 15}, levels_new={3: 20, 4: 40, 5: 30, 6: 10},
        fh=3.0, gfh=3.6, wall_t=0.4, wall_t_new=0.3, parapet=0.0, parapet_new=0.0,
        roof={'tile': 90, 'flat': 10}, roof_new={'tile': 70, 'flat': 30}, tile_slope=40, overhang=0.4,
        var={1: 15, 2: 15, 3: 15, 4: 15, 5: 10, 6: 10, 7: 10, 8: 10}, var_new={7: 50, 8: 50},
        win=dict(w=1.0, h=1.5, sill=0.9, spacing=2.4, gf=0.7, grille=0.0, shutter=0.5, arch='flat', frame=0.12),
        win_new=dict(w=1.2, h=1.5, sill=0.9, spacing=2.6, gf=0.7, grille=0.0, shutter=0.2, arch='flat', frame=0.08),
        door=dict(w=1.2, h=2.5, arch='round', frame=0.2, steps=1),
        door_new=dict(w=1.1, h=2.3, arch='flat', frame=0.1, steps=1),
        det=dict(pots=0.2, plinth=0.6, cabin=0.0, tank=0.0, alley_arch=0.05, lamps=0.3, dish=0.02),
        streets={},
        steps_slope=0.14,
        trees={'broadleaf': 70, 'pine': 15, 'cypress': 15},
        mosque=dict(minaret='square', roof='tile', minaret_h=25.0, minaret_w=4.0),
    ),
    'modern': dict(
        desc='Contemporary city: 4-10 storey RC frame blocks, flat roofs, large windows',
        palette='modern',
        levels={3: 15, 4: 25, 5: 25, 6: 15, 8: 12, 10: 8}, levels_new={4: 25, 5: 30, 6: 25, 8: 20},
        fh=3.1, gfh=4.0, wall_t=0.25, wall_t_new=0.25, parapet=1.0, parapet_new=1.0,
        roof={'flat': 100}, roof_new={'flat': 100}, tile_slope=0, overhang=0.0,
        var={7: 30, 8: 30, 5: 20, 6: 20}, var_new={7: 50, 8: 50},
        win=dict(w=1.6, h=1.6, sill=0.8, spacing=2.6, gf=0.8, grille=0.0, shutter=0.0, arch='flat', frame=0.06),
        win_new=dict(w=1.6, h=1.6, sill=0.8, spacing=2.6, gf=0.8, grille=0.0, shutter=0.0, arch='flat', frame=0.06),
        door=dict(w=1.6, h=2.6, arch='flat', frame=0.08, steps=1),
        door_new=dict(w=1.6, h=2.6, arch='flat', frame=0.08, steps=1),
        det=dict(pots=0.0, plinth=0.0, cabin=0.5, tank=0.2, alley_arch=0.0, lamps=0.3, dish=0.15),
        streets={},
        steps_slope=0.2,
        trees={'broadleaf': 60, 'palm': 25, 'pine': 15},
        mosque=dict(minaret='square', roof='flat', minaret_h=35.0, minaret_w=4.0),
    ),
    'casablanca': dict(
        desc='Casablanca / Moroccan colonial core: white and cream Art Deco and Neo-Mauresque blocks, 4-8 '
             'storeys, flat terraces with parapets, iron balconies, ground-floor arcades on boulevards',
        palette='casablanca',
        levels={3: 10, 4: 25, 5: 25, 6: 20, 7: 12, 8: 8}, levels_new={4: 20, 5: 25, 6: 25, 8: 20, 10: 10},
        fh=3.2, gfh=4.2, wall_t=0.35, wall_t_new=0.3, parapet=1.0, parapet_new=1.0,
        roof={'flat': 100}, roof_new={'flat': 100}, tile_slope=22, overhang=0.2,
        var={1: 18, 2: 16, 3: 16, 4: 12, 5: 14, 6: 8, 7: 10, 8: 6}, var_new={7: 40, 3: 30, 1: 30},
        win=dict(w=1.2, h=1.7, sill=0.8, spacing=2.8, gf=0.5, grille=0.15, shutter=0.35, arch='flat', frame=0.12,
                 keep=0.92),
        win_new=dict(w=1.4, h=1.6, sill=0.8, spacing=2.8, gf=0.6, grille=0.05, shutter=0.15, arch='flat',
                     frame=0.08, keep=0.95),
        door=dict(w=1.6, h=2.8, arch='flat', frame=0.2, steps=1),
        door_new=dict(w=1.6, h=2.6, arch='flat', frame=0.1, steps=1),
        det=dict(pots=0.05, plinth=0.5, cabin=0.35, tank=0.15, alley_arch=0.0, lamps=0.15, dish=0.25,
                 balcony=0.6, bands=0.65),
        streets={},
        steps_slope=0.2,
        trees={'palm': 45, 'broadleaf': 40, 'pine': 15},
        mosque=dict(minaret='square', roof='tile_green', minaret_h=30.0, minaret_w=4.5),
    ),
}

# Roof rules by climate/region: pitched_random=False means a building only gets a pitched roof when OSM
# says so (roof:shape / roof:material); max_slope caps the pitch in degrees.
_ROOF_RULES = {'chefchaouen': ('mountain', True, 30), 'ksar': ('desert', False, 25),
               'medina': ('semi_arid', False, 30), 'whitewashed': ('mediterranean', True, 25),
               'european': ('temperate', True, 45), 'modern': ('any', False, 25),
               'casablanca': ('mediterranean', False, 25)}
for _k, (_cl, _pr, _ms) in _ROOF_RULES.items():
    STYLES[_k].setdefault('climate', _cl)
    STYLES[_k].setdefault('pitched_random', _pr)
    STYLES[_k].setdefault('max_slope', _ms)

# ------------------------------------------------------------------------------ detail levels (1..5)
DETAIL = {
    1: dict(name='Massing', desc='terrain, sea, streets and coloured building masses',
            mass=True, openings=False, details=False, landmarks=False, kit=False, dress_n=0, extras=False,
            refs=None, minutes='1-3'),
    2: dict(name='Shell', desc='native walls, slabs and roofs with real OSM colours and stacked parts',
            mass=False, openings=False, details=False, landmarks=True, kit=False, dress_n=0, extras=False,
            refs=None, minutes='3-6'),
    3: dict(name='Facades', desc='doors, windows, glass, plinths, rooftop life (default)',
            mass=False, openings=True, details=True, landmarks=True, kit=False, dress_n=140, extras=False,
            refs=None, minutes='6-12'),
    4: dict(name='Dressed', desc='hero dressing, balconies and bands, aerial roof colours, landmark kit',
            mass=False, openings=True, details=True, landmarks=True, kit=True, dress_n=400, extras=True,
            refs='aerial', minutes='10-20'),
    5: dict(name='Reality', desc='reference photos studied by Claude, landmark specs, photo textures',
            mass=False, openings=True, details=True, landmarks=True, kit=True, dress_n=700, extras=True,
            refs='all', minutes='20-45'),
}


def detail_knobs(level):
    try:
        level = max(1, min(5, int(level)))
    except Exception:
        level = 3
    d = dict(DETAIL[level])
    d['level'] = level
    return d


# ------------------------------------------------------------------------------ style suggestion
_MOROCCO = (27.6, 36.0, -13.3, -0.9)
_PLACE_STYLES = [
    (('chefchaouen', 'chaouen'), 'chefchaouen', 'blue Rif medina'),
    (('ait ben haddou', 'ait-ben-haddou', 'ouarzazate', 'zagora', 'tinghir', 'todra', 'draa', 'merzouga',
      'erfoud', 'skoura', 'kelaat', 'rissani'), 'ksar', 'earthen ksar country'),
    (('medina', 'fes el bali', 'fes-el-bali', 'kasbah', 'mellah', 'souk', 'derb ', 'essaouira', 'tetouan',
      'asilah', 'moulay idriss'), 'medina', 'historic medina'),
    (('santorini', 'oia', 'mykonos', 'sidi bou said', 'cyclades', 'frigiliana', 'mijas', 'vejer', 'ostuni'),
     'whitewashed', 'whitewashed Mediterranean village'),
]


def suggest_style(lat, lon, place=None, radius=None):
    """Pick a style preset from the place name and location. Returns {'style', 'why'}.
    Rule of thumb: never a pitched-roof preset for a hot/dry city; medinas need the medina presets."""
    p = asciiize(place or '').lower()
    for keys, s, why in _PLACE_STYLES:
        if any(k in p for k in keys):
            return {'style': s, 'why': '%s (place name)' % why}
    s0, s1, w0, w1 = _MOROCCO
    if lat is not None and s0 <= lat <= s1 and w0 <= lon <= w1:
        return {'style': 'casablanca', 'why': 'Moroccan city outside a medina: white Art Deco / modern blocks '
                                              'with flat terraces (pitched tile roofs are not local). Use '
                                              '"medina" if the site is an old medina.'}
    if lat is not None and 18 <= lat <= 38 and -18 <= lon <= 60:
        return {'style': 'modern', 'why': 'hot-climate city: flat roofs'}
    if lat is not None and 35 <= lat <= 71 and -11 <= lon <= 40:
        return {'style': 'european', 'why': 'European town: pitched tile roofs'}
    return {'style': 'modern', 'why': 'default contemporary city'}


RS_MAP = {'gabled': 'gable', 'hipped': 'hip', 'half-hipped': 'hip', 'side_hipped': 'hip', 'mansard': 'hip',
          'gambrel': 'gable', 'pyramidal': 'pyramid', 'cone': 'pyramid', 'skillion': 'skillion',
          'dome': 'dome', 'round': 'dome', 'onion': 'onion', 'flat': 'flat', 'saltbox': 'gable',
          'quadruple_saltbox': 'hip', 'crosspitched': 'hip'}
LANDMARK_NAMES = ('mosqu', 'masjid', 'jamaa', 'cathedral', 'cathedrale', 'church', 'eglise', 'minaret',
                  'kasbah', 'palace', 'palais', 'mausol', 'zaouia', 'zawiya', 'medersa', 'madrasa', 'basilic',
                  'temple', 'synagog', 'basilique', 'chapel', 'chapelle')

WORSHIP = set(['mosque', 'church', 'cathedral', 'chapel', 'temple', 'synagogue', 'shrine', 'religious'])
SMALL = set(['garage', 'garages', 'shed', 'hut', 'kiosk', 'cabin', 'toilets', 'service', 'transformer_tower',
             'bunker', 'carport', 'container'])
BIG = set(['commercial', 'retail', 'office', 'hotel', 'apartments', 'industrial', 'school', 'hospital',
           'university', 'public', 'civic', 'government', 'college', 'train_station', 'warehouse', 'supermarket'])


def style(name):
    s = STYLES.get(name or 'chefchaouen')
    if s is None:
        raise ValueError('unknown style %s (choose: %s)' % (name, ', '.join(sorted(STYLES))))
    return s


def merged_style(name, overrides=None):
    s = dict(style(name))
    for k, v in (overrides or {}).items():
        if isinstance(v, dict) and isinstance(s.get(k), dict):
            d = dict(s[k])
            d.update(v)
            s[k] = d
        else:
            s[k] = v
    return s


def _int_keys(d):
    out = {}
    for k, v in d.items():
        try:
            out[int(k)] = v
        except Exception:
            out[k] = v
    return out


def kind_of(tags):
    b = (tags.get('building') or tags.get('building:part') or 'yes').lower()
    a = tags.get('amenity')
    if a == 'place_of_worship' or b in WORSHIP:
        if tags.get('religion') == 'muslim' or b == 'mosque':
            return 'mosque'
        if b in ('church', 'cathedral', 'chapel') or tags.get('religion') == 'christian':
            return 'church'
        return 'worship'
    if b in ('tower', 'minaret') or tags.get('man_made') in ('tower', 'minaret'):
        return 'tower'
    if tags.get('historic') in ('castle', 'fort', 'citadel', 'city_gate', 'fortress') or b in ('castle', 'fort'):
        return 'fort'
    if b in ('roof', 'canopy'):
        return 'canopy'
    if b in SMALL:
        return 'small'
    if b == 'ruins' or tags.get('ruins') == 'yes':
        return 'ruin'
    if b in BIG:
        return 'big'
    return 'house'


def in_old_town(c, old):
    if not old:
        return True
    if 'poly' in old and old['poly']:
        return geo.point_in_poly(c[0], c[1], old['poly'])
    oc = old.get('c', [0.0, 0.0])
    return geo.dist(c, oc) <= float(old.get('r', 1e9))


def plan_city(buildings, grid, st, focus=(0.0, 0.0), old=None, lod=None, max_hero=260, max_mid=950,
              lod_order='radial'):
    """Returns list of plan records (one per building) + summary."""
    recs = []
    for b in buildings:
        ring = b['outer']
        if len(ring) < 3:
            continue
        a = abs(geo.area(ring))
        if a < 4.0:
            continue
        c = geo.centroid(ring)
        recs.append((geo.dist(c, focus), b, ring, a, c))
    recs.sort(key=lambda r: r[0])
    hero_r = (lod or {}).get('hero')
    mid_r = (lod or {}).get('mid')
    out = []
    meta = {}
    n_hero = n_mid = 0
    for order, (d, b, ring, a, c) in enumerate(recs):
        tags = b.get('tags') or {}
        rng = Rng(hseed(b['id']))
        old_t = in_old_town(c, old)
        sfx = '' if old_t else '_new'
        k = kind_of(tags)
        if hero_r is not None:
            L3 = d <= hero_r
            L2 = d <= (mid_r if mid_r is not None else hero_r)
        else:
            L3 = n_hero < max_hero
            L2 = (n_hero + n_mid) < max_mid
        lodv = 3 if L3 else (2 if L2 else 1)
        if lodv == 3:
            n_hero += 1
        elif lodv == 2:
            n_mid += 1
        fh = st['fh']
        gfh = st['gfh']
        part = bool(tags.get('building:part')) and not tags.get('building')
        mh = to_float(tags.get('min_height'))
        if mh is None:
            ml = to_float(tags.get('building:min_level'))
            if ml:
                mh = gfh + (ml - 1) * fh
        mh = max(0.0, mh or 0.0)
        lv = to_float(tags.get('building:levels'))
        ht = to_float(tags.get('height'))
        rh = to_float(tags.get('roof:height'))
        if ht is not None and ht <= mh + 0.5:
            ht = None
        if lv is None and ht is not None:
            lv = max(1, int(round((ht - mh - 0.5) / fh)))
        if lv is None:
            dist = _int_keys(st['levels' + sfx])
            if k == 'big':
                dist = _int_keys(st['levels_new'])
            lv = rng.weighted(dist)
        lv = int(max(1, min(40, round(lv))))
        if k == 'small' or a < 14:
            lv = 1
        elif a < 30:
            lv = min(lv, 2)
        if k in ('mosque', 'church', 'worship'):
            lv = 1
            gfh = max(gfh, 5.5 if a > 120 else 4.5)
        zmin, zmax, zmean = grid.stats_poly(ring) if grid else (0.0, 0.0, 0.0)
        slope_h = zmax - zmin
        n = lv
        if mh <= 0 and slope_h > 0.5 * fh and k not in ('canopy',):
            n = max(lv, int(math.ceil((slope_h + (lv - 0.6) * fh - gfh) / fh)) + 1)
        n = min(n, lv + 3)
        zg = zmin
        zb = zg + mh                       # structural base: ground, or min_height for stacked OSM parts
        if mh > 0:
            gfh = fh
        top = zb + gfh + (n - 1) * fh
        if ht is not None and ht > 2:
            if mh > 0:
                top = zg + ht              # stacked part: exact OSM top
            elif slope_h < 2:
                top = max(top, zmax + ht - 0.2)
        # ---- roof: OSM shape/colour/material first, then the style (with its climate guard)
        rs = RS_MAP.get((tags.get('roof:shape') or '').lower())
        rmat = (tags.get('roof:material') or '').lower()
        roof = None
        if rs in ('hip', 'gable', 'pyramid', 'skillion'):
            roof = 'tile'
        elif rs == 'flat':
            roof = 'flat'
        elif rs in ('dome', 'onion'):
            roof = 'dome'
        if roof is None and rmat in ('roof_tiles', 'tile', 'tiles', 'clay'):
            roof, rs = 'tile', 'hip'
        if roof is None:
            if k == 'mosque':
                roof = st['mosque'].get('roof', 'tile')
            elif a < 16:
                roof = 'flat'
            else:
                roof = rng.weighted(st['roof' + sfx])
                if roof in ('tile', 'tile_green') and not st.get('pitched_random', True):
                    roof = 'flat'
        if roof in ('tile', 'tile_green') and rs is None and (a > 900 or geo.min_width(ring) < 2.0):
            roof = 'flat'
        if roof in ('tile', 'tile_green') and rs is None:
            rs = 'hip'
        if roof == 'dome' and rs is None:
            rs = 'dome'
        rh_cut = 0.0
        if roof in ('tile', 'tile_green') and rh and rh < top - zb - 1.0:
            top -= rh                      # OSM height includes the roof
            rh_cut = rh
        rc = parse_colour(tags.get('roof:colour'))
        wc = parse_colour(tags.get('building:colour'))
        rk = None
        if rc:
            rk = 'osmc_%s_r' % rc
        elif rmat in ('glass',):
            rk = 'glass'
        elif rmat in ('copper',):
            rk = 'copper'
        elif rmat in ('metal', 'metal_sheet', 'zinc', 'tin', 'steel'):
            rk = 'metal'
        elif roof == 'tile_green':
            rk = 'roof_tile_green'
        par = st['parapet' + sfx] if roof == 'flat' else 0.0
        if k == 'small':
            par = min(par, 0.4)
        if mh > 0:
            par = 0.0
        t = st['wall_t' + sfx]
        wmin = geo.min_width(ring)
        t = max(0.15, min(t, 0.32 * wmin))
        var = rng.weighted(_int_keys(st['var' + sfx]))
        if k in ('mosque', 'church', 'worship', 'fort', 'tower'):
            var = 7 if k != 'fort' else 1
        rec = {
            'id': b['id'], 'lod': lodv, 'k': k, 'L': n, 'lv': lv, 'fh': fh, 'gfh': round(gfh, 2),
            'zg': round(zg, 2), 'zmax': round(zmax, 2), 'z0': round(zb if mh > 0 else zmin - 0.6, 2),
            'zb': round(zb, 2), 'top': round(top, 2),
            'roof': roof, 'par': par, 't': round(t, 3), 'v': int(var) if str(var).isdigit() else 1,
            'd': round(d, 1), 'old': 1 if old_t else 0, 'ord': order, 'a': round(a, 1),
            'c': [round(c[0], 2), round(c[1], 2)],
        }
        if rs:
            rec['rs'] = rs
        if rk:
            rec['rk'] = rk
        if wc:
            rec['wk'] = 'osmc_%s' % wc
        if rh:
            rec['rh'] = round(rh, 2)
        if ht is not None and ht > 2:
            rec['hw'] = round(ht - rh_cut, 2)    # wall top above ground from the explicit OSM height
        if part:
            rec['part'] = 1
        if mh > 0:
            rec['mh'] = round(mh, 2)
        out.append(rec)
        meta[b['id']] = (ring, tags, geo.bbox(ring))
    mark_landmarks(out, meta)
    if lod_order == 'sweep':
        out.sort(key=lambda r: (r['c'][0], r['c'][1]))
    return out


def _bbox_gap(a, b):
    dx = max(0.0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def _landmark_seed(r, tags):
    if r['k'] in ('mosque', 'church', 'worship', 'tower', 'fort'):
        return True
    if tags.get('wikidata') or tags.get('historic'):
        return True
    nm = asciiize(' '.join(tags.get(x) or '' for x in ('name', 'name:fr', 'name:en'))).lower()
    return any(w in nm for w in LANDMARK_NAMES)


def mark_landmarks(recs, meta, join_gap=5.0):
    """Landmarks (mosques, churches, towers, forts, named/wikidata monuments) and the OSM building:parts
    that touch them form clusters. Landmark records get lm=<cluster id>, no generic window grid (they wait
    for the landmark kit / a landmark spec), one structural storey, and the light wall variant."""
    by_id = dict((r['id'], r) for r in recs)
    seeds = [r for r in recs if _landmark_seed(r, meta[r['id']][1])]
    for s in seeds:
        s['lm'] = s['id']
    frontier = list(seeds)
    parts = [r for r in recs if r.get('part') and 'lm' not in r]
    while frontier and parts:
        nxt = []
        for f in frontier:
            fb = meta[f['id']][2]
            rest = []
            for p in parts:
                if _bbox_gap(fb, meta[p['id']][2]) <= join_gap:
                    p['lm'] = f['lm']
                    nxt.append(p)
                else:
                    rest.append(p)
            parts = rest
        frontier = nxt
    # one ground level per cluster: OSM heights of a monument's parts share one base, so stacked parts
    # (min_height) line up even where the DEM is noisy (coasts, platforms)
    base = {}
    has_parts = set()
    for r in recs:
        if r.get('lm'):
            base.setdefault(r['lm'], []).append(r['zg'])
            if r.get('part'):
                has_parts.add(r['lm'])
    for k in list(base):
        zs = sorted(base[k])
        base[k] = zs[len(zs) // 2]
    for r in recs:
        if 'lm' not in r:
            continue
        zc = base[r['lm']]
        if r.get('mh'):
            r['zb'] = r['z0'] = round(zc + r['mh'], 2)
        if r.get('hw'):
            r['top'] = round(zc + r['hw'], 2)
        r['top'] = round(max(r['top'], r['zb'] + 1.0, r['zg'] + 1.0), 2)
        r['zc'] = round(zc, 2)
        if r['lm'] in has_parts:
            r['lm3d'] = 1                  # mapped in 3D with OSM parts: never a generic window grid
        if r['k'] in ('house', 'big', 'small', 'canopy'):
            r['k'] = 'landmark'
        r['L'] = 1
        r['gfh'] = round(max(r['gfh'], r['top'] - r['zb']), 2)
        if r['k'] != 'fort':
            r['v'] = 7
    return len(by_id)


def landmark_groups(recs):
    """{cluster id: [record ids]} for landmark records."""
    out = {}
    for r in recs:
        if r.get('lm'):
            out.setdefault(r['lm'], []).append(r['id'])
    return out


def summary(recs):
    s = {'n': len(recs), 'lod3': 0, 'lod2': 0, 'lod1': 0, 'roof': {}, 'levels': {}, 'kinds': {},
         'landmarks': len(landmark_groups(recs)), 'parts': sum(1 for r in recs if r.get('part')),
         'osm_colours': sum(1 for r in recs if r.get('wk') or (r.get('rk') or '').startswith('osmc_'))}
    for r in recs:
        s['lod%d' % r['lod']] += 1
        s['roof'][r['roof']] = s['roof'].get(r['roof'], 0) + 1
        s['levels'][str(r['L'])] = s['levels'].get(str(r['L']), 0) + 1
        s['kinds'][r['k']] = s['kinds'].get(r['k'], 0) + 1
    return s
