# CityKit - MATERIALS: palettes recolour every slot material (shading colour + render appearance with
# tinted Autodesk library textures). One call turns the massing model into the finished city.
import os
import time
from .compat import CKError, Rng, hseed
from .core import Ctx
from .palettes import SLOT_NAMES, PALETTES, TEX, TINTED_TEX, palette as get_palette, slot_info, osm_colour_spec

TEX_ROOT = r'C:\Program Files (x86)\Common Files\Autodesk Shared\Materials\Textures'
NEUTRAL_TEX = TINTED_TEX


def spec_for(key, pname=None):
    """Palette spec for one slot key (palette entry, OSM colour slot, or massing colour)."""
    if key.startswith('osmc_'):
        return osm_colour_spec(key[5:11], roof=key.endswith('_r'), terrace=key.endswith('_t'))
    try:
        return get_palette(pname or 'massing').get(key)
    except Exception:
        return None


def _tex_path(fname):
    for sub in ('3', '2', '1'):
        p = os.path.join(TEX_ROOT, sub, 'Mats', fname)
        if os.path.exists(p):
            return p
    return None


def list_palettes(doc=None, **kw):
    from .plan import STYLES
    return {'palettes': sorted(PALETTES.keys()), 'styles': dict((k, v['desc'][:90]) for k, v in STYLES.items()),
            'slots': sorted(SLOT_NAMES.keys())}


def _base_generic(doc, rvt):
    DB = rvt.DB
    name = 'CK Generic Base'
    try:
        a = DB.AppearanceAssetElement.GetAppearanceAssetElementByName(doc, name)
        if a is not None:
            return a
    except Exception:
        pass
    for aae in rvt.collect(doc, DB.AppearanceAssetElement):
        try:
            asset = aae.GetRenderingAsset()
            if asset.FindByName('BaseSchema').Value == 'GenericSchema' and asset.FindByName('generic_diffuse'):
                return aae.Duplicate(name)
        except Exception:
            continue
    from Autodesk.Revit.DB.Visual import AssetType
    for asset in doc.Application.GetAssets(AssetType.Appearance):
        try:
            if asset.FindByName('BaseSchema').Value == 'GenericSchema':
                return DB.AppearanceAssetElement.Create(doc, name, asset)
        except Exception:
            continue
    raise CKError('no Generic appearance asset available (Autodesk material library missing?)')


def _unit_convert(rvt, prop, meters):
    DB = rvt.DB
    try:
        uid = prop.GetUnitTypeId()
        return DB.UnitUtils.Convert(meters, DB.UnitTypeId.Meters, uid)
    except Exception:
        return meters / 0.0254


def _color(rvt, rgb, k=1.0):
    return rvt.DB.Color(int(min(255, rgb[0] * k)), int(min(255, rgb[1] * k)), int(min(255, rgb[2] * k)))


def apply_slot(doc, rvt, key, spec, base, textures=True):
    from Autodesk.Revit.DB.Visual import AppearanceAssetEditScope
    DB = rvt.DB
    name, rgb0 = slot_info(key)
    rgb = spec.get('rgb', rgb0)
    mid = rvt.material(doc, name, rgb)
    m = doc.GetElement(mid)
    m.Color = _color(rvt, rgb)
    try:
        m.Transparency = int(100 * float(spec.get('tr', 0.0)))
        m.Shininess = int(128 * float(spec.get('gloss', 0.1)))
        m.Smoothness = int(100 * float(spec.get('gloss', 0.1)))
    except Exception:
        pass
    aname = 'CK App %s' % key
    aae = None
    try:
        aae = DB.AppearanceAssetElement.GetAppearanceAssetElementByName(doc, aname)
    except Exception:
        aae = None
    if aae is None:
        aae = base.Duplicate(aname)
    tex = TEX.get(spec.get('tex')) if textures else None
    path = _tex_path(tex[0]) if tex else None
    img = spec.get('image') if textures else None       # photo texture (e.g. a crop from refs/)
    if img and os.path.exists(img):
        path = img
        tex = (img, float(spec.get('scale', 2.0)))
        spec = dict(spec)
        spec.setdefault('tint', False)
    used_tex = False
    scope = AppearanceAssetEditScope(doc)
    try:
        a = scope.Start(aae.Id)
        d = a.FindByName('generic_diffuse')
        tint_on = a.FindByName('common_Tint_toggle')
        tint_c = a.FindByName('common_Tint_color')
        if path and d is not None:
            if d.NumberOfConnectedProperties == 0:
                d.AddConnectedAsset('UnifiedBitmapSchema')
            bm = d.GetSingleConnectedAsset()
            bm.FindByName('unifiedbitmap_Bitmap').Value = path
            sx = float(spec.get('scale', tex[1]))
            for pn, val in (('texture_RealWorldScaleX', sx), ('texture_RealWorldScaleY', float(spec.get('scale_y', sx)))):
                pp = bm.FindByName(pn)
                if pp is not None:
                    pp.Value = _unit_convert(rvt, pp, val)
            if spec.get('offset') is not None:          # georeferenced photo (mat.ground): texture origin in metres
                for pn, val in (('texture_RealWorldOffsetX', spec['offset'][0]),
                                ('texture_RealWorldOffsetY', spec['offset'][1])):
                    pp = bm.FindByName(pn)
                    if pp is not None:
                        pp.Value = _unit_convert(rvt, pp, float(val))
                for pn in ('texture_URepeat', 'texture_VRepeat'):
                    pp = bm.FindByName(pn)
                    if pp is not None:
                        try:
                            pp.Value = bool(spec.get('repeat', False))
                        except Exception:
                            pass
            neutral = spec.get('tint') if 'tint' in spec else spec.get('tex') in NEUTRAL_TEX
            if tint_on is not None and tint_c is not None:
                tint_on.Value = bool(neutral)
                if neutral:
                    tint_c.SetValueAsColor(_color(rvt, rgb, 1.12))
            used_tex = True
        elif d is not None:
            if d.NumberOfConnectedProperties > 0:
                d.RemoveConnectedAsset()
            d.SetValueAsColor(_color(rvt, rgb))
            if tint_on is not None:
                tint_on.Value = False
        g = a.FindByName('generic_glossiness')
        if g is not None:
            g.Value = float(spec.get('gloss', 0.12))
        for pn, f in (('generic_reflectivity_at_0deg', 0.25), ('generic_reflectivity_at_90deg', 0.6)):
            pp = a.FindByName(pn)
            if pp is not None:
                pp.Value = float(spec.get('gloss', 0.12)) * f
        tr = a.FindByName('generic_transparency')
        if tr is not None:
            tr.Value = float(spec.get('tr', 0.0))
        scope.Commit(True)
    except Exception:
        try:
            scope.Cancel()
        except Exception:
            pass
        raise
    finally:
        try:
            scope.Dispose()
        except Exception:
            pass
    m.AppearanceAssetId = aae.Id
    try:
        m.UseRenderAppearanceForShading = False
    except Exception:
        pass
    return used_tex


def apply_palette(doc, p=None, name=None, overrides=None, textures=True, animate=False, delay=0.35, slots=None,
                  budget=30, live=True, force=False, **kw):
    """Apply a palette to all CityKit slot materials. animate=True reveals wall colours one variant at a time."""
    from . import rvt
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force, need_project=False)
    if ctx.p:
        ctx.guard()
    pname = name or (ctx.style().get('palette') if ctx.p else 'massing')
    lm = dict(ctx.state.get('lm_mats') or {}) if ctx.p else {}
    for k, v in list(lm.items()):          # landmark spec materials (from photos) beat the palette
        v = dict(v)
        if isinstance(v.get('rgb'), str) and v['rgb'].startswith('#'):
            h = v['rgb']
            v['rgb'] = (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16))
        if v.get('image') and not os.path.isabs(v['image']):
            v['image'] = os.path.join(ctx.dir, v['image'].replace('/', os.sep))
        lm[k] = v
    pal = get_palette(pname, overrides)
    pal.update(lm)
    keys = slots or [k for k in pal.keys()]
    existing = set()
    for m in rvt.collect(doc, rvt.DB.Material):
        try:
            existing.add(rvt.ename(m))
        except Exception:
            pass
    keys = [k for k in keys if SLOT_NAMES.get(k) in existing or slots]
    if not slots:       # OSM colour slots that exist in the model (building:colour / roof:colour)
        for nm in existing:
            k = None
            if nm and nm.startswith('CK OSM Roof #') and len(nm) >= 19:
                k = 'osmc_' + nm[13:19].lower() + '_r'
            elif nm and nm.startswith('CK OSM Terrace #') and len(nm) >= 22:
                k = 'osmc_' + nm[16:22].lower() + '_t'
            elif nm and nm.startswith('CK OSM #') and len(nm) >= 14:
                k = 'osmc_' + nm[8:14].lower()
            if k and k not in pal:
                pal[k] = spec_for(k)
                keys.append(k)
    walls = sorted([k for k in keys if k.startswith('wall')])
    rest = [k for k in keys if k not in walls]
    order = rest + walls if animate else keys
    S = ctx.session('palette %s' % pname)
    ok = False
    n = 0
    tex = 0
    try:
        base = _base_generic(doc, rvt)
        for k in order:
            if ctx.budget.over(0.85):
                break
            if apply_slot(doc, rvt, k, pal[k], base, textures):
                tex += 1
            n += 1
            if animate and k in walls:
                S.tick(force=True)
                time.sleep(float(delay))
        ok = True
    finally:
        S.end(ok)
    if ctx.p:
        ctx.state['palette'] = pname
        ctx.save_state()
    return {'palette': pname, 'slots': n, 'textured': tex, 'of': len(order)}


def set_slot(doc, p=None, slot=None, rgb=None, tex=None, gloss=None, tr=None, scale=None, textures=True,
             image=None, tint=None, **kw):
    """Change one slot: rgb [r,g,b] or '#hex', tex key (see palettes.TEX) or None, gloss, transparency.
    image = full path of a photo texture (e.g. a facade crop from refs/), scale = its real-world width (m)."""
    from . import rvt
    if slot not in SLOT_NAMES and not slot.startswith('osmc_'):
        raise CKError('unknown slot %s (see mat.list)' % slot)
    spec = {}
    if isinstance(rgb, str) and rgb.startswith('#'):
        rgb = (int(rgb[1:3], 16), int(rgb[3:5], 16), int(rgb[5:7], 16))
    if rgb:
        spec['rgb'] = tuple(rgb)
    if tex:
        spec['tex'] = tex
    if gloss is not None:
        spec['gloss'] = gloss
    if tr is not None:
        spec['tr'] = tr
    if scale:
        spec['scale'] = scale
    if image:
        if not os.path.exists(image):
            raise CKError('image not found: %s' % image)
        spec['image'] = image
    if tint is not None:
        spec['tint'] = bool(tint)
    with rvt.Tx(doc, 'material %s' % slot):
        used = apply_slot(doc, rvt, slot, spec, _base_generic(doc, rvt), textures)
    return {'slot': slot, 'textured': used}


def ground(doc, p=None, file='refs/ground.json', on=True, keep=None, dx=0.0, dy=0.0, floors=False,
           deck='marble', **kw):
    """Drape the site's aerial photo (refs/ground.jpg, cropped to the terrain grid by the connector's
    site_refs_start) on the Toposolid and its landcover sub-divisions as a georeferenced texture: the real
    colours of paving, lawns, sand and plaza patterns instead of flat ground. keep=['grass'] leaves those
    sub-division classes on their own material. Platform decks (site.infra floors) get `deck` (a slot, default
    marble): Revit maps floor textures from another origin, so the photo would land offset on them
    (floors=True forces the photo anyway). on=False restores the palette ground. dx/dy (m) nudge the photo."""
    from . import rvt
    ctx = Ctx(doc, p=p)
    ctx.guard()
    info = ctx.load(file, None) if not os.path.isabs(file) else None
    if not info:
        raise CKError('%s missing: run the connector site_refs_start (aerial) first' % file)
    img = os.path.join(os.path.dirname(os.path.join(ctx.dir, file)), info['file'])
    W, H = info['x1'] - info['x0'], info['y1'] - info['y0']
    spec = {'rgb': (150, 140, 120), 'image': img, 'scale': W, 'scale_y': H, 'tint': False, 'gloss': 0.04,
            'offset': [info['x0'] + float(dx), info['y0'] + float(dy)]}
    keep = set(keep or [])
    done = []
    with rvt.Tx(doc, 'ground photo'):
        if on:
            apply_slot(doc, rvt, 'ground_photo', spec, _base_generic(doc, rvt), True)
        gid = ctx.mat('ground_photo' if on else 'ground')
        for t in rvt.collect(doc, rvt.DB.ToposolidType) if hasattr(rvt.DB, 'ToposolidType') else []:
            nm = rvt.ename(t)
            if not nm.startswith('CK Terrain'):
                continue
            cls = nm[len('CK Terrain'):].strip().lower() or 'ground'
            if cls in ('water', 'base') or cls in keep:
                continue
            mid = gid if on else ctx.mat(cls)
            rvt.topo_type(doc, nm, 3.0, mid)
            done.append(nm)
        for t in rvt.collect(doc, rvt.DB.FloorType):
            nm = rvt.ename(t)
            if nm.startswith('CK Platform'):
                cs = t.GetCompoundStructure()
                for i in range(cs.LayerCount):
                    cs.SetMaterialId(i, gid if (on and floors) else ctx.mat(deck or 'plaza'))
                t.SetCompoundStructure(cs)
                done.append(nm)
    ctx.state['ground_photo'] = bool(on)
    ctx.save_state()
    return {'types': done, 'image': info['file'], 'extent_m': [round(W, 1), round(H, 1)],
            'note': 'credit: ' + info.get('credit', 'Esri World Imagery')}


def variants(doc, p=None, weights=None, budget=30, live=True, force=False, **kw):
    """Re-roll wall colour variants (e.g. weights={7: 30, 1: 20, ...}) and retype existing walls. Resumable."""
    from . import rvt
    from .struct_ops import wall_key, _wall_type_name
    ctx = Ctx(doc, p=p, budget=budget, live=live, force=force)
    ctx.guard()
    if not weights:
        raise CKError('weights required, e.g. {"1": 20, "2": 20, "7": 30}')
    w = dict((int(k), float(v)) for k, v in weights.items())
    plan = ctx.plan()
    bld = ctx.state.get('bld', {})
    cur = ctx.cursor('mat.variants')
    S = ctx.session('variants')
    ok = False
    k = cur
    changed = 0
    types = {}
    try:
        while k < len(plan):
            if ctx.budget.over(0.7):
                break
            r = plan[k]
            k += 1
            if r.get('k') in ('mosque', 'fort', 'church', 'worship', 'tower', 'landmark') or r.get('wk'):
                continue            # landmarks and OSM-coloured buildings keep their real colour
            r['v'] = int(Rng(hseed('var2', r['id'], ctx.state.get('reroll', 0))).weighted(w))
            info = bld.get(r['id'])
            if not info:
                continue
            mk = wall_key(r)
            key = (info['t'], mk)
            if key not in types:
                types[key] = rvt.wall_type(doc, _wall_type_name(info['t'], mk), info['t'], ctx.mat(mk))
            for wid in info['w']:
                if wid is None:
                    continue
                e = doc.GetElement(rvt.mkid(wid))
                if e is not None:
                    try:
                        e.WallType = types[key]
                        changed += 1
                    except Exception:
                        pass
            S.tick()
        ok = True
    finally:
        S.end(ok)
    ctx.save('plan.json', plan)
    ctx.set_cursor('mat.variants', k if k < len(plan) else 0)
    ctx.save_state()
    return {'done': k >= len(plan), 'walls': changed, 'progress': '%d/%d' % (k, len(plan))}
