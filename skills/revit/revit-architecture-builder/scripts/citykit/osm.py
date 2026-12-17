# CityKit - OpenStreetMap query + parsing (pure Python)
from . import geo

OVERPASS = [
    'https://overpass-api.de/api/interpreter',
    'https://overpass.private.coffee/api/interpreter',
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
    'https://overpass.kumi.systems/api/interpreter',
]
OSM_API_MAP = 'https://api.openstreetmap.org/api/0.6/map?bbox={w},{s},{e},{n}'

KEEP = ['building', 'building:levels', 'building:min_level', 'height', 'min_height', 'roof:shape',
        'roof:levels', 'roof:colour', 'roof:material', 'building:colour', 'building:material', 'name',
        'name:en', 'name:fr', 'amenity', 'religion', 'historic', 'tourism', 'shop', 'man_made', 'tower:type',
        'tower:construction', 'leisure', 'landuse', 'natural', 'highway', 'width', 'lanes', 'surface',
        'layer', 'bridge', 'tunnel', 'incline', 'step_count', 'waterway', 'intermittent', 'area',
        'barrier', 'place', 'water', 'area:highway', 'building:part', 'crop', 'trees', 'leaf_type', 'genus',
        'species', 'denotation', 'wall', 'location', 'covered', 'sport', 'wikidata', 'wikipedia',
        'architect', 'start_date', 'building:architecture', 'roof:height', 'roof:direction',
        'roof:orientation', 'roof:angle', 'building:shape', 'heritage', 'junction', 'oneway', 'entrance',
        'door', 'ref', 'maxheight', 'tunnel:name', 'bridge:name', 'material', 'railway']
TUNNEL_YES = ('yes', 'covered', 'avalanche_protector')
SEA_WORKS = ('breakwater', 'groyne', 'pier', 'quay', 'embankment', 'dyke', 'seawall')

ROAD_W = {'motorway': 14.0, 'trunk': 12.0, 'primary': 10.0, 'secondary': 8.0, 'tertiary': 7.0,
          'unclassified': 6.0, 'residential': 6.0, 'living_street': 4.5, 'service': 4.0, 'pedestrian': 4.0,
          'track': 3.0, 'footway': 2.2, 'path': 1.6, 'steps': 2.0, 'cycleway': 2.5, 'bridleway': 2.0,
          'road': 6.0, 'motorway_link': 6.0, 'trunk_link': 6.0, 'primary_link': 6.0,
          'secondary_link': 6.0, 'tertiary_link': 5.0, 'corridor': 2.0}
SKIP_HW = set(['proposed', 'construction', 'platform', 'bus_stop', 'elevator', 'abandoned', 'razed',
               'raceway', 'rest_area', 'services', 'emergency_bay', 'turning_circle', 'traffic_island'])
PED = set(['pedestrian', 'footway', 'path', 'steps', 'living_street', 'track', 'bridleway', 'cycleway', 'corridor'])
WATER_W = {'river': 10.0, 'canal': 5.0, 'stream': 2.5, 'ditch': 1.2, 'drain': 1.2, 'brook': 1.5}
GREEN = {
    'forest': 'forest', 'wood': 'forest', 'orchard': 'orchard', 'vineyard': 'farm', 'farmland': 'farm',
    'farmyard': 'farm', 'meadow': 'grass', 'grass': 'grass', 'grassland': 'grass', 'village_green': 'grass',
    'recreation_ground': 'grass', 'park': 'park', 'garden': 'park', 'pitch': 'pitch', 'playground': 'plaza',
    'scrub': 'scrub', 'heath': 'scrub', 'bare_rock': 'rock', 'scree': 'rock', 'cliff': 'rock',
    'sand': 'sand', 'beach': 'sand', 'cemetery': 'cemetery', 'grave_yard': 'cemetery',
    'allotments': 'farm', 'plant_nursery': 'farm', 'greenfield': 'grass', 'wetland': 'grass',
    'golf_course': 'grass', 'olive_grove': 'orchard',
}


def _bb(s, w, n, e):
    return '%.6f,%.6f,%.6f,%.6f' % (s, w, n, e)


def query_buildings(s, w, n, e, timeout=90):
    b = _bb(s, w, n, e)
    return ('[out:json][timeout:%d];('
            'way["building"](%s);relation["building"](%s);'
            'nwr["amenity"="place_of_worship"](%s);nwr["man_made"~"tower|minaret|water_tower"](%s);'
            'nwr["tower:type"](%s);nwr["historic"](%s);way["barrier"~"city_wall|wall"](%s);'
            'nwr["amenity"~"fountain|marketplace"](%s);node["natural"~"peak|spring|waterfall"](%s);'
            'nwr["tourism"~"viewpoint|attraction"](%s);node["entrance"](%s);'
            'way["barrier"~"retaining_wall"](%s);way["man_made"~"breakwater|groyne|pier|quay|embankment|dyke"](%s);'
            ');out geom qt;') % ((timeout,) + (b,) * 13)


def query_ground(s, w, n, e, timeout=90):
    b = _bb(s, w, n, e)
    return ('[out:json][timeout:%d];('
            'way["highway"](%s);way["area:highway"](%s);way["place"="square"](%s);'
            'way["waterway"](%s);way["natural"~"water|wood|scrub|grassland|heath|bare_rock|scree|sand|beach|cliff|tree_row|wetland|coastline"](%s);'
            'relation["natural"~"water|wood|scrub"](%s);way["water"](%s);way["landuse"](%s);relation["landuse"](%s);'
            'way["leisure"~"park|garden|pitch|playground|golf_course"](%s);way["amenity"="grave_yard"](%s);'
            'node["natural"="tree"](%s);'
            ');out geom(%s) qt;') % ((timeout,) + (b,) * 13)


def _xy_list(proj, geom):
    return [proj.xy(g['lat'], g['lon']) for g in geom if g is not None and 'lat' in g]


def _rnd(pts):
    return [[round(p[0], 2), round(p[1], 2)] for p in pts]


def _closed(pts):
    return len(pts) >= 4 and geo.dist(pts[0], pts[-1]) < 0.05


def _hw_width(tags, kind, overrides=None):
    w = None
    try:
        if 'width' in tags:
            w = float(str(tags['width']).replace('m', '').replace(',', '.').split(';')[0])
    except Exception:
        w = None
    if w is None and 'lanes' in tags and kind not in PED:
        try:
            w = 3.2 * float(str(tags['lanes']).split(';')[0]) + 1.0
        except Exception:
            w = None
    if w is None:
        if overrides and kind in overrides:
            w = overrides[kind]
        else:
            w = ROAD_W.get(kind, 4.0)
    return max(1.0, min(40.0, w))


def parse(elements, proj, half=None, widths=None):
    """Convert Overpass JSON elements into CityKit features (local meters)."""
    F = {'buildings': [], 'streets': [], 'areas': [], 'water_lines': [], 'water_polys': [],
         'green': [], 'trees': [], 'walls': [], 'pois': [], 'coast': [], 'tunnels': [], 'barriers': []}
    lim = (half * 1.15) if half else None

    def inside(pts):
        if lim is None:
            return True
        bx = geo.bbox(pts)
        return not (bx[2] < -lim or bx[0] > lim or bx[3] < -lim or bx[1] > lim)

    seen_b = set()
    for el in elements:
        t = el.get('type')
        tags = el.get('tags') or {}
        oid = '%s%s' % (t[0], el.get('id'))
        if t == 'node':
            if 'lat' not in el:
                continue
            p = proj.xy(el['lat'], el['lon'])
            if lim is not None and (abs(p[0]) > lim or abs(p[1]) > lim):
                continue
            if tags.get('natural') == 'tree':
                F['trees'].append({'id': oid, 'p': [round(p[0], 2), round(p[1], 2)],
                                   'tags': _keep(tags)})
            elif tags:
                F['pois'].append({'id': oid, 'p': [round(p[0], 2), round(p[1], 2)], 'tags': _keep(tags)})
            continue
        if t == 'way':
            pts = _xy_list(proj, el.get('geometry') or [])
            if len(pts) < 2 or not inside(pts):
                continue
            _classify_way(F, oid, pts, tags, widths, seen_b)
            continue
        if t == 'relation':
            mem = el.get('members') or []
            outers = []
            inners = []
            for m in mem:
                if m.get('type') != 'way' or not m.get('geometry'):
                    continue
                pts = _xy_list(proj, m['geometry'])
                if len(pts) < 2:
                    continue
                if m.get('role') == 'inner':
                    inners.append(pts)
                else:
                    outers.append(pts)
            rings_o = geo.join_ways(outers)
            rings_i = geo.join_ways(inners)
            for k, ring in enumerate(rings_o):
                if not inside(ring):
                    continue
                holes = [h for h in rings_i if geo.point_in_poly(h[0][0], h[0][1], ring)]
                _classify_poly(F, '%s_%d' % (oid, k), ring, holes, tags, seen_b)
    return F


def _keep(tags):
    from .compat import san
    return san(dict((k, tags[k]) for k in KEEP if k in tags))


def _classify_way(F, oid, pts, tags, widths, seen_b):
    closed = _closed(pts)
    hw = tags.get('highway')
    if tags.get('natural') == 'coastline':      # land on the left, sea on the right of the way direction
        F['coast'].append({'id': oid, 'pts': _rnd(pts)})
        return
    if closed and (tags.get('building') or tags.get('building:part') in ('minaret', 'tower')):
        _classify_poly(F, oid, pts[:-1], [], tags, seen_b)
        return
    if hw and hw not in SKIP_HW and hw not in PED and (tags.get('tunnel') in TUNNEL_YES or
                                                       (tags.get('covered') == 'yes' and tags.get('layer', '0')[:1] == '-')):
        # road tunnels: kept apart (site.infra digs the ramps and portals; the covered part is not draped)
        F['tunnels'].append({'id': oid, 'kind': hw, 'w': round(_hw_width(tags, hw, widths), 2), 'pts': _rnd(pts),
                             'tags': _keep(tags)})
        return
    if (tags.get('barrier') in ('retaining_wall',) or tags.get('man_made') in SEA_WORKS or
            (tags.get('barrier') == 'wall' and not tags.get('historic'))):
        F['barriers'].append({'id': oid, 'kind': tags.get('man_made') if tags.get('man_made') in SEA_WORKS
                              else tags['barrier'], 'pts': _rnd(pts), 'closed': closed, 'tags': _keep(tags)})
        return
    if hw and hw not in SKIP_HW and tags.get('tunnel') not in ('yes', 'building_passage', 'culvert', 'covered'):
        if closed and tags.get('area') == 'yes':
            F['areas'].append({'id': oid, 'kind': 'plaza', 'poly': _rnd(geo.ccw(pts[:-1])), 'tags': _keep(tags)})
            return
        kind = hw
        F['streets'].append({'id': oid, 'kind': kind, 'w': round(_hw_width(tags, kind, widths), 2),
                             'pts': _rnd(pts), 'ped': kind in PED, 'tags': _keep(tags)})
        return
    if closed and (tags.get('area:highway') or tags.get('place') == 'square'):
        F['areas'].append({'id': oid, 'kind': 'plaza', 'poly': _rnd(geo.ccw(pts[:-1])), 'tags': _keep(tags)})
        return
    ww = tags.get('waterway')
    if ww:
        if closed and ww in ('riverbank', 'dock', 'basin'):
            F['water_polys'].append({'id': oid, 'poly': _rnd(geo.ccw(pts[:-1])), 'tags': _keep(tags)})
        elif ww in WATER_W:
            w = WATER_W[ww]
            try:
                if 'width' in tags:
                    w = float(str(tags['width']).replace('m', '').split(';')[0])
            except Exception:
                pass
            F['water_lines'].append({'id': oid, 'kind': ww, 'w': w, 'pts': _rnd(pts), 'tags': _keep(tags)})
        return
    nat = tags.get('natural')
    if nat == 'tree_row':
        for p in geo.densify(pts, 7.0):
            F['trees'].append({'id': oid, 'p': [round(p[0], 2), round(p[1], 2)], 'tags': {}})
        return
    if tags.get('barrier') in ('city_wall',) or (tags.get('barrier') == 'wall' and tags.get('historic')):
        F['walls'].append({'id': oid, 'pts': _rnd(pts), 'closed': closed, 'tags': _keep(tags)})
        return
    if closed:
        _classify_poly(F, oid, pts[:-1], [], tags, seen_b)
        return
    if tags.get('historic') or tags.get('man_made') or tags.get('tourism'):
        c = pts[len(pts) // 2]
        F['pois'].append({'id': oid, 'p': [round(c[0], 2), round(c[1], 2)], 'line': _rnd(pts), 'tags': _keep(tags)})


def _classify_poly(F, oid, ring, holes, tags, seen_b):
    if len(ring) < 3:
        return
    ring = geo.ccw(ring)
    a = abs(geo.area(ring))
    b = tags.get('building') or tags.get('building:part')
    if b and b != 'no':
        if oid in seen_b:
            return
        seen_b.add(oid)
        F['buildings'].append({'id': oid, 'outer': _rnd(ring), 'holes': [_rnd(geo.cw(h)) for h in holes],
                               'tags': _keep(tags)})
        if tags.get('amenity') == 'place_of_worship' or tags.get('historic') or tags.get('man_made'):
            c = geo.centroid(ring)
            F['pois'].append({'id': oid, 'p': [round(c[0], 2), round(c[1], 2)], 'b': oid, 'tags': _keep(tags)})
        return
    nat = tags.get('natural')
    if nat == 'water' or tags.get('water') or tags.get('landuse') in ('reservoir', 'basin'):
        F['water_polys'].append({'id': oid, 'poly': _rnd(ring), 'tags': _keep(tags)})
        return
    cls = None
    for key in ('landuse', 'natural', 'leisure', 'amenity'):
        v = tags.get(key)
        if v in GREEN:
            cls = GREEN[v]
            break
    if cls:
        F['green'].append({'id': oid, 'cls': cls, 'poly': _rnd(ring), 'area': round(a, 1), 'tags': _keep(tags)})
        return
    if tags.get('amenity') == 'place_of_worship' or tags.get('historic') or tags.get('man_made') \
            or tags.get('amenity') in ('marketplace', 'fountain'):
        c = geo.centroid(ring)
        F['pois'].append({'id': oid, 'p': [round(c[0], 2), round(c[1], 2)], 'poly': _rnd(ring),
                          'tags': _keep(tags)})
