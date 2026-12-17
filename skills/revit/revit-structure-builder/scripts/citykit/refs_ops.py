# CityKit - REFERENCES: use what the connector's site_refs_start fetched into projects/<p>/refs/.
# refs.apply  - aerial roof colours into the building plan (detail 4+), before struct.build
# refs.status - what is there (landmark photos, contact sheets, specs, aerial, roofs) for the skill
import os
from .compat import CKError, jload
from .core import Ctx


def _q(v, step=12):
    return max(0, min(255, int(round(v / float(step)) * step)))


def apply(doc, p=None, min_px=40, roofs=True, **kw):
    """Aerial roof colours -> plan.json: flat roofs without an OSM roof:colour get their measured colour
    (quantised so a city needs a few dozen materials, not hundreds). Landmark roofs measured green get the
    glazed green tile. Roof *types* are never changed from the aerial (red can be a coated terrace).
    Run after site.prepare and before struct.build."""
    ctx = Ctx(doc, p=p)
    R = jload(ctx.path(os.path.join('refs', 'roofs.json')), None)
    if not R:
        raise CKError('refs/roofs.json missing: run the connector tool site_refs_start (sources aerial) first')
    plan = ctx.plan()
    n = 0
    cols = set()
    for r in plan:
        m = R.get(r['id'])
        if not m or m.get('n', 0) < min_px:
            continue
        if (r.get('rk') or '').startswith('osmc_') and not r['rk'].endswith('_t'):
            continue                       # OSM roof:colour wins
        if r.get('lm') and m.get('guess') == 'green' and r['roof'] != 'flat':
            r['rk'] = 'tile_green_glazed'
            n += 1
            continue
        if roofs and r['roof'] == 'flat':
            hx = m['rgb']
            rgb = [_q(int(hx[i:i + 2], 16)) for i in (0, 2, 4)]
            # aerial colours are darker and bluer than the material under daylight: lift a little
            rgb = [min(255, int(c * 1.12 + 8)) for c in rgb]
            key = 'osmc_%02x%02x%02x_t' % tuple(rgb)
            r['rk'] = key
            cols.add(key)
            n += 1
    ctx.save('plan.json', plan)
    return {'buildings': n, 'roof_colours': len(cols), 'next': 'struct.build'}


def status(doc, p=None, **kw):
    ctx = Ctx(doc, p=p)
    d = ctx.path('refs')
    if not d or not os.path.isdir(d):
        return {'refs': False, 'next': 'connector: site_refs_start(name="%s")' % ctx.p}
    man = jload(os.path.join(d, 'manifest.json'), {}) or {}
    out = {'refs': True, 'folder': d, 'aerial': bool(man.get('aerial')), 'roofs': man.get('roofs'),
           'notes': man.get('notes', []), 'landmarks': []}
    specs = ctx.state.get('lm_specs', {})
    for L in man.get('landmarks', []):
        out['landmarks'].append({'id': L['id'], 'names': L.get('names', [])[:2], 'qid': L.get('facts', {}).get('qid'),
                                 'height_m': L.get('facts', {}).get('height_m'), 'photos': len(L.get('photos', [])),
                                 'street': len(L.get('street', [])),
                                 'sheets': L.get('sheets', []) + L.get('street_sheets', []),
                                 'overlay': L.get('overlay'), 'spec': specs.get(L['id'])})
    return out
