# CityKit - project lifecycle ops: project, newdoc, status, clear, info, help
import os
import json
from .compat import CKError, jsave, jload, ROOT, ensure_dir, asciiize
from .core import Ctx, projects_dir, set_current, current_project
from . import geo


def _slug(s):
    s = asciiize(s or '').lower()
    out = ''.join(c if c.isalnum() else '_' for c in s).strip('_')
    while '__' in out:
        out = out.replace('__', '_')
    return out[:40] or 'city'


def project(doc, p=None, place=None, lat=None, lon=None, radius=600, style=None, focus=None,
            old_town=None, lod=None, landscape=0, tz=None, cell=None, allow_workshared=False, notes=None,
            style_overrides=None, detail=None, **kw):
    """Create/update a project. Geocodes `place` with Nominatim when lat/lon are missing.
    style=None picks one from the place and location (plan.suggest_style) and says why.
    detail 1-5 (Massing, Shell, Facades, Dressed, Reality) gates what the later steps build; default 3."""
    from .plan import STYLES, suggest_style, detail_knobs
    if style is not None and style not in STYLES:
        raise CKError('unknown style "%s" (choose: %s)' % (style, ', '.join(sorted(STYLES))))
    p = _slug(p or place)
    d = ensure_dir(os.path.join(projects_dir(), p))
    cfg = jload(os.path.join(d, 'project.json'), {}) or {}
    geocoded = None
    if lat is None or lon is None:
        if lat is None and cfg.get('lat') is not None and not place:
            lat, lon = cfg['lat'], cfg['lon']
        else:
            if not place:
                raise CKError('give lat/lon or place')
            from . import net
            txt = net.get_text('https://nominatim.openstreetmap.org/search?format=json&limit=1&q=' +
                               net.urlenc(place), 20)
            from .compat import loads
            arr = loads(txt)
            if not arr:
                raise CKError('place not found: %s' % place)
            lat, lon = float(arr[0]['lat']), float(arr[0]['lon'])
            geocoded = asciiize(arr[0].get('display_name', ''))[:120]
    lat, lon = float(lat), float(lon)
    style_why = None
    if style is None:
        if cfg.get('style') and cfg.get('lat') is not None and abs(cfg['lat'] - lat) < 1e-4:
            style = cfg['style']
        else:
            sg = suggest_style(lat, lon, place or cfg.get('place'), radius)
            style, style_why = sg['style'], sg['why']
    if detail is None:
        detail = cfg.get('detail', 3)
    kn = detail_knobs(detail)
    if tz is None:
        tz = cfg.get('tz', round(lon / 15.0))
    proj = geo.LocalProj(lat, lon)
    fxy = [0.0, 0.0]
    if focus:
        if isinstance(focus, (list, tuple)) and len(focus) == 2 and abs(focus[0]) <= 90 and abs(focus[1]) <= 180 \
                and (abs(focus[0] - lat) < 1 and abs(focus[1] - lon) < 1):
            fxy = [round(v, 2) for v in proj.xy(focus[0], focus[1])]
        else:
            fxy = [float(focus[0]), float(focus[1])]
    ot = None
    if old_town:
        if isinstance(old_town, (int, float)):
            ot = {'c': fxy, 'r': float(old_town)}
        elif isinstance(old_town, dict):
            ot = dict(old_town)
            if 'c' in ot and abs(ot['c'][0]) <= 90 and abs(ot['c'][0] - lat) < 1:
                ot['c'] = [round(v, 2) for v in proj.xy(ot['c'][0], ot['c'][1])]
            if 'poly_ll' in ot:
                ot['poly'] = [list(proj.xy(a, b)) for a, b in ot.pop('poly_ll')]
    cfg.update({'p': p, 'place': place or cfg.get('place'), 'lat': lat, 'lon': lon, 'radius': float(radius),
                'style': style, 'focus': fxy, 'old_town': ot if ot is not None else cfg.get('old_town'),
                'lod': lod if lod is not None else cfg.get('lod'), 'landscape': float(landscape or 0),
                'tz': float(tz), 'cell': cell, 'allow_workshared': bool(allow_workshared),
                'style_overrides': style_overrides if style_overrides is not None else cfg.get('style_overrides'),
                'detail': kn['level']})
    if notes:
        cfg['notes'] = notes
    from . import VERSION
    cfg['ck'] = VERSION
    jsave(os.path.join(d, 'project.json'), cfg)
    set_current(p)
    s, w, n, e = proj.bbox_ll(radius)
    out = {'p': p, 'lat': round(lat, 6), 'lon': round(lon, 6), 'radius': radius, 'style': style,
           'bbox': [round(s, 5), round(w, 5), round(n, 5), round(e, 5)], 'focus_xy': fxy, 'dir': d,
           'detail': '%d %s: %s' % (kn['level'], kn['name'], kn['desc']), 'next': 'site.fetch'}
    if style_why:
        out['style_why'] = style_why
    if geocoded:
        out['geocoded'] = geocoded
    return out


def newdoc(doc, p=None, template=None, uiapp=None, app=None, **kw):
    """Create a fresh .rvt for the project (from the default template) and open it. Needs raw mode."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(None, p=p, need_project=True)
    if app is None:
        app = doc.Application if doc is not None else (uiapp.Application if uiapp else None)
    if app is None:
        raise CKError('pass app=app (or uiapp=uiapp)')
    if doc is not None and doc.IsModifiable:
        raise CKError('A transaction is open (connector transaction mode). Use raw mode, or create a new '
                      'project manually: File > New > Project, save it, then continue.')
    tpl = template or app.DefaultProjectTemplate
    if tpl and os.path.exists(tpl):
        nd = app.NewProjectDocument(tpl)
    else:
        nd = app.NewProjectDocument(DB.UnitSystem.Metric)
    path = os.path.join(ctx.dir, '%s.rvt' % ctx.p)
    k = 2
    while os.path.exists(path):
        path = os.path.join(ctx.dir, '%s_%d.rvt' % (ctx.p, k))
        k += 1
    o = DB.SaveAsOptions()
    o.OverwriteExistingFile = True
    nd.SaveAs(path, o)
    nd.Close(False)
    opened = False
    if uiapp is not None:
        try:
            uiapp.OpenAndActivateDocument(path)
            opened = True
        except Exception as e:
            return {'path': path, 'opened': False, 'note': 'saved; open it manually (%s)' % str(e)[:120]}
    return {'path': path, 'opened': opened, 'template': tpl or 'none (metric)',
            'next': 'site.build' if os.path.exists(ctx.path('site.json') or '') else 'site.fetch'}


def status(doc, p=None, scan=True, **kw):
    ctx = Ctx(doc, p=p, need_project=False)
    out = {'ck_root': ROOT, 'project': ctx.p, 'projects': sorted(os.listdir(projects_dir()))[:20]}
    if ctx.p and ctx.cfg:
        c = ctx.cfg
        out['cfg'] = dict((k, c.get(k)) for k in ('place', 'lat', 'lon', 'radius', 'style', 'focus', 'landscape'))
        files = {}
        for f in ('osm_b.json', 'osm_g.json', 'terrain.json', 'site.json', 'plan.json', 'arch.json'):
            fp = ctx.path(f)
            if os.path.exists(fp):
                files[f] = round(os.path.getsize(fp) / 1024.0, 1)
        out['files_kb'] = files
        out['done'] = ctx.state.get('done', [])
        out['cursors'] = ctx.state.get('cur', {})
    if doc is not None:
        from . import rvt
        out['doc'] = doc.Title
        out['doc_ok'] = not (doc.IsWorkshared or doc.IsFamilyDocument)
        out['revit'] = doc.Application.VersionNumber
        if scan:
            t = rvt.tagged(doc)
            out['layers'] = dict((k, len(v)) for k, v in t.items())
    from . import VERSION
    out['version'] = VERSION
    return out


def clear(doc, layers=None, p=None, **kw):
    """Delete CityKit elements by layer prefix (e.g. ['site.streets'], ['struct'], ['arch']) or all."""
    from . import rvt
    ctx = Ctx(doc, p=p, need_project=False)
    if ctx.p:
        ctx.cfg = ctx.cfg or {}
    if doc.IsWorkshared and not kw.get('force'):
        raise CKError('workshared document - refusing to delete')
    if isinstance(layers, str):
        layers = [layers]
    found = rvt.tagged(doc, None)
    ids = []
    hit = {}
    for lay, lst in found.items():
        if not layers or any(lay == l or lay.startswith(l) for l in layers):
            ids.extend(lst)
            hit[lay] = len(lst)
    if layers and any(l in ('arch', 'arch.openings') for l in layers):
        # wall Openings cannot carry a tag (no Comments parameter): find them through their CityKit host
        cuts = []
        for o in rvt.collect(doc, rvt.DB.Opening):
            try:
                h = o.Host
                if h is not None and (rvt.tag_of(h) or '').startswith('struct'):
                    cuts.append(o.Id)
            except Exception:
                continue
        if cuts:
            ids.extend(cuts)
            hit['arch.openings (wall cuts)'] = len(cuts)
    with rvt.Tx(doc, 'clear'):
        n = rvt.delete_ids(doc, ids)
    if ctx.p:
        st = ctx.state
        for lay in list(st.get('done', [])):
            if not layers or any(lay == l or lay.startswith(l) for l in layers):
                st['done'].remove(lay)
        for key in list(st.get('cur', {}).keys()):
            if not layers or any(key == l or key.startswith(l) for l in layers):
                st['cur'].pop(key, None)
        for key in list(st.get('ids', {}).keys()):
            if not layers or any(key == l or key.startswith(l) for l in layers):
                st['ids'].pop(key, None)
        if not layers or any(l.startswith('struct') for l in layers):
            st.pop('bld', None)
            st.pop('arch', None)
            for key in list(st.get('cur', {}).keys()):
                if key.startswith('arch'):
                    st['cur'].pop(key, None)
            st['done'] = [d for d in st.get('done', []) if not d.startswith('arch')]
        if layers and any(l.startswith('arch') for l in layers):
            st.pop('arch', None)
            st['done'] = [d for d in st.get('done', []) if not d.startswith('arch')]
        ctx.save_state()
    return {'deleted': n, 'layers': hit}


def info(doc, p=None, what='pois', near=None, limit=25, **kw):
    """Compact facts for decisions: pois (landmarks), squares, streets, stats, buildings near a point."""
    ctx = Ctx(doc, p=p)
    site = ctx.site()
    out = {}
    if what in ('pois', 'all'):
        items = []
        for poi in site.get('pois', []):
            t = poi.get('tags', {})
            label = t.get('name:en') or t.get('name:fr') or t.get('name') or ''
            kind = t.get('amenity') or t.get('historic') or t.get('man_made') or t.get('tourism') or \
                t.get('natural') or t.get('building') or ''
            items.append([asciiize(label)[:40], kind, poi['p'][0], poi['p'][1], poi.get('b')])
        items.sort(key=lambda r: (r[0] == '', abs(r[2]) + abs(r[3])))
        out['pois'] = items[:limit]
    if what in ('squares', 'all'):
        out['squares'] = [[a['id'], round(abs(geo.area(a['poly']))), [round(v, 1) for v in geo.centroid(a['poly'])],
                           asciiize(a.get('tags', {}).get('name', ''))[:30]] for a in site.get('areas', [])][:limit]
    if what in ('stats', 'all'):
        out['stats'] = dict((k, len(v)) for k, v in site.items() if isinstance(v, list))
        g = ctx.load('terrain.json')
        if g:
            out['stats']['zref'] = g.get('zref')
            out['stats']['z_range'] = [min(g['h']), max(g['h'])]
    if what == 'near' and near:
        x, y = float(near[0]), float(near[1])
        bl = []
        for b in site['buildings']:
            c = geo.centroid(b['outer'])
            d = geo.dist(c, (x, y))
            if d < 60:
                bl.append([b['id'], round(d, 1), round(abs(geo.area(b['outer']))), b.get('tags', {}).get('building')])
        bl.sort(key=lambda r: r[1])
        out['buildings'] = bl[:limit]
    return out


def help_op(doc=None, name=None, **kw):
    """help lists ops; help with name='site.build' returns that op's parameters and docstring."""
    import importlib
    import inspect
    from . import OPS
    op = name
    if not op:
        return {'ops': sorted(OPS.keys()), 'tip': "ck.run(doc,'help',name='<op>') for parameters"}
    if op not in OPS:
        raise CKError('unknown op %s' % op)
    mod = importlib.import_module(__name__.rsplit('.', 1)[0] + '.' + OPS[op][0])
    fn = getattr(mod, OPS[op][1])
    try:
        spec = inspect.getfullargspec(fn)
        args, defaults = spec.args, spec.defaults
    except AttributeError:
        spec = inspect.getargspec(fn)
        args, defaults = spec.args, spec.defaults
    defaults = list(defaults or [])
    params = {}
    off = len(args) - len(defaults)
    for i, a in enumerate(args):
        if a in ('doc', '_ctx'):
            continue
        params[a] = defaults[i - off] if i >= off else 'required'
    return {'op': op, 'params': params, 'doc': ' '.join((fn.__doc__ or '').split())}
