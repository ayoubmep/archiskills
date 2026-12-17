# CityKit - RENDER: real sun (golden hour solver), auto-composed cameras (9:16 reels / 16:9), image
# export, orbit/fly-through frame sequences, Revit renderer settings, FBX hand-off
import os
import math
import time
from .compat import CKError, ensure_dir
from .core import Ctx
from . import geo

CAM_PREFIX = 'CK Cam '


# ------------------------------------------------------------------------------ sun maths (NOAA-lite)
def _jd(y, mo, d, hh):
    if mo <= 2:
        y -= 1
        mo += 12
    A = y // 100
    B = 2 - A + A // 4
    return int(365.25 * (y + 4716)) + int(30.6001 * (mo + 1)) + d + B - 1524.5 + hh / 24.0


def solar(lat, lon, y, mo, d, hh_utc):
    """(altitude, azimuth from north clockwise) in degrees for a UTC hour."""
    n = _jd(y, mo, d, hh_utc) - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * n) % 24
    ha = math.radians(gmst * 15 + lon) - ra
    la = math.radians(lat)
    alt = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(la) - math.sin(la) * math.cos(ha))
    return math.degrees(alt), (math.degrees(az) + 360) % 360


def find_time(lat, lon, y, mo, d, target_alt, pm=True):
    best = None
    rng = range(12 * 30, 24 * 30) if pm else range(0, 12 * 30 + 1)
    prev = None
    for k in rng:
        hh = k / 30.0 - lon / 15.0 + 0.0
        hh = hh % 24
        alt, az = solar(lat, lon, y, mo, d, hh)
        if prev is not None and ((prev - target_alt) * (alt - target_alt) <= 0):
            best = hh
            break
        prev = alt
    return best


WHEN = {'golden': (7.0, True), 'golden_pm': (7.0, True), 'golden_am': (7.0, False), 'sunset': (2.0, True),
        'blue': (-1.5, True), 'morning': (22.0, False), 'afternoon': (28.0, True), 'noon': (None, None)}
SKY = {
    'golden': ((96, 140, 200), (250, 196, 140), (150, 130, 112)),
    'sunset': ((80, 110, 170), (252, 170, 110), (120, 100, 90)),
    'blue': ((40, 60, 120), (120, 130, 170), (60, 60, 70)),
    'day': ((92, 150, 220), (200, 225, 245), (160, 150, 140)),
}


# ------------------------------------------------------------------------------ view helpers
def _vft3d(doc, rvt):
    DB = rvt.DB
    for t in rvt.collect(doc, DB.ViewFamilyType):
        if t.ViewFamily == DB.ViewFamily.ThreeDimensional:
            return t
    raise CKError('no 3D view type')


def _find_view(doc, rvt, name):
    for v in rvt.collect(doc, rvt.DB.View3D):
        try:
            if not v.IsTemplate and rvt.ename(v) == name:
                return v
        except Exception:
            pass
    return None


def _orient(rvt, eye, target):
    DB = rvt.DB
    e = rvt.xyz(*eye)
    t = rvt.xyz(*target)
    f = (t - e).Normalize()
    up = DB.XYZ.BasisZ - f.Multiply(DB.XYZ.BasisZ.DotProduct(f))
    if up.GetLength() < 1e-6:
        up = DB.XYZ.BasisY
    return DB.ViewOrientation3D(e, up.Normalize(), f)


def _style(rvt, v, style):
    DB = rvt.DB
    st = {'realistic': DB.DisplayStyle.Realistic, 'shaded': DB.DisplayStyle.ShadingWithEdges,
          'consistent': DB.DisplayStyle.FlatColors, 'hidden': DB.DisplayStyle.HLR,
          'textures': getattr(DB.DisplayStyle, 'Textures', DB.DisplayStyle.Realistic)}.get(style, DB.DisplayStyle.Realistic)
    try:
        v.DisplayStyle = st
    except Exception:
        pass
    try:
        v.DetailLevel = DB.ViewDetailLevel.Fine
    except Exception:
        pass
    for bic in ('OST_Levels', 'OST_Grids', 'OST_SectionBox', 'OST_Cameras', 'OST_ReferencePoints',
                'OST_ProjectBasePoint', 'OST_SharedBasePoint'):
        try:
            v.SetCategoryHidden(DB.ElementId(getattr(DB.BuiltInCategory, bic)), True)
        except Exception:
            pass


D_REF = 0.05 / math.tan(math.radians(26.0))  # Revit perspective crop plane (ft): default 0.1 ft wide ~ 52 deg


def _crop_aspect(rvt, v, aspect, fov_deg=None):
    """Perspective crop: exact aspect (w/h) and field of view (deg) measured along the LONG side."""
    try:
        v.CropBoxActive = True
        bb = v.CropBox
        fov = float(fov_deg or 55.0)
        half_long = D_REF * math.tan(math.radians(fov) / 2.0)
        if aspect >= 1:
            hw, hh = half_long, half_long / aspect
        else:
            hh, hw = half_long, half_long * aspect
        bb.Min = rvt.DB.XYZ(-hw, -hh, bb.Min.Z)
        bb.Max = rvt.DB.XYZ(hw, hh, bb.Max.Z)
        v.CropBox = bb
        try:
            v.CropBoxVisible = False
        except Exception:
            pass
        return [round(2 * hw / D_REF, 3), round(2 * hh / D_REF, 3)]
    except Exception as e:
        return 'crop failed: %s' % str(e)[:60]


def _camera(doc, rvt, name, eye, target, aspect, style='realistic', fov=None):
    DB = rvt.DB
    v = _find_view(doc, rvt, name)
    if v is None:
        v = DB.View3D.CreatePerspective(doc, _vft3d(doc, rvt).Id)
        try:
            v.Name = name
        except Exception:
            pass
    v.SetOrientation(_orient(rvt, eye, target))
    try:
        v.get_Parameter(rvt.BIP.VIEWER_BOUND_ACTIVE_FAR).Set(0)
    except Exception:
        pass
    _style(rvt, v, style)
    crop = _crop_aspect(rvt, v, aspect, fov)
    return v, crop


def ensure_overview(ctx, name='CK City', style='realistic', activate=True):
    from . import rvt
    DB = rvt.DB
    doc = ctx.doc
    cfg = ctx.cfg
    R = float(cfg.get('radius', 500))
    with rvt.Tx(doc, 'overview view'):
        v = _find_view(doc, rvt, name)
        if v is None:
            v = DB.View3D.CreateIsometric(doc, _vft3d(doc, rvt).Id)
            v.Name = name
        f = cfg.get('focus') or [0, 0]
        try:
            zc = ctx.grid().z(f[0], f[1])
        except Exception:
            zc = 0.0
        az = math.radians(210)
        eye = (f[0] + math.sin(az) * R * 1.6, f[1] + math.cos(az) * R * 1.6, zc + R * 1.1)
        v.SetOrientation(_orient(rvt, eye, (f[0], f[1], zc)))
        _style(rvt, v, style)
        try:
            v.get_Parameter(rvt.BIP.MODEL_GRAPHICS_STYLE)
        except Exception:
            pass
    out = {'view': name, 'id': rvt.idv(v.Id)}
    if activate and not doc.IsModifiable and ctx.uidoc is not None:
        try:
            ctx.uidoc.ActiveView = v
            _zoom(ctx, v, R)
            out['active'] = True
        except Exception as e:
            out['active'] = 'no (%s)' % str(e)[:60]
    return out


def _zoom(ctx, v, R):
    from . import rvt
    f = ctx.cfg.get('focus') or [0, 0]
    try:
        for uv in ctx.uidoc.GetOpenUIViews():
            if uv.ViewId == v.Id:
                uv.ZoomAndCenterRectangle(rvt.xyz(f[0] - R, f[1] - R, -50), rvt.xyz(f[0] + R, f[1] + R, 150))
                return True
    except Exception:
        pass
    return False


def open_view(doc, p=None, name='CK City', **kw):
    from . import rvt
    v = _find_view(doc, rvt, name)
    if v is None:
        raise CKError('view %s not found' % name)
    if doc.IsModifiable:
        raise CKError('cannot switch views inside a transaction (use raw mode)')
    u = rvt.uidoc_for(doc)
    u.ActiveView = v
    return {'active': name}


# ------------------------------------------------------------------------------ sun
def sun(doc, p=None, when='golden', date=None, hour=None, views=None, sky=True, intensity=None, **kw):
    """Real sun for the site: when = golden|golden_am|sunset|blue|morning|afternoon|noon, or hour='17:40'
    (local clock = UTC+tz). Applies to all CK views (or `views` names)."""
    from . import rvt
    import System
    DB = rvt.DB
    ctx = Ctx(doc, p=p)
    cfg = ctx.cfg
    lat, lon, tz = cfg['lat'], cfg['lon'], float(cfg.get('tz', 0))
    if date:
        y, mo, d = [int(x) for x in str(date).split('-')]
    else:
        lt = time.localtime()
        y, mo, d = lt.tm_year, lt.tm_mon, lt.tm_mday
    if hour:
        hh, mm = [int(x) for x in str(hour).split(':')]
        hu = (hh + mm / 60.0 - tz) % 24
    elif WHEN.get(when, (None,))[0] is None:
        hu = (12.0 - lon / 15.0) % 24
    else:
        alt_t, pm = WHEN.get(when, WHEN['golden'])
        hu = find_time(lat, lon, y, mo, d, alt_t, pm)
        if hu is None:
            raise CKError('sun never reaches that altitude on %s' % date)
    alt, az = solar(lat, lon, y, mo, d, hu)
    tg = ctx.load('terrain.json', {}) or {}
    coastal = '1' in (tg.get('sea') or '')
    targets = []
    for v in rvt.collect(doc, DB.View3D):
        try:
            if v.IsTemplate:
                continue
            if views and v.Name not in views:
                continue
            if not views and not v.Name.startswith('CK '):
                continue
            targets.append(v)
        except Exception:
            pass
    skey = 'golden' if when in ('golden', 'golden_pm', 'golden_am') else (
        when if when in SKY else 'day')
    res = {'utc': '%02d:%02d' % (int(hu), int((hu % 1) * 60)), 'local': '%02d:%02d' % (int((hu + tz) % 24),
                                                                                     int((hu % 1) * 60)),
           'alt': round(alt, 1), 'az': round(az, 1), 'views': len(targets)}
    with rvt.Tx(doc, 'sun'):
        sl = doc.SiteLocation
        sl.Latitude = math.radians(lat)
        sl.Longitude = math.radians(lon)
        try:
            sl.TimeZone = tz
        except Exception:
            pass
        hh = int(hu)
        mi = int(round((hu - hh) * 60)) % 60
        for v in targets:
            try:
                ss = v.SunAndShadowSettings
                ss.SunAndShadowType = DB.SunAndShadowType.StillImage
                ss.StartDateAndTime = System.DateTime(y, mo, d, hh, mi, 0, System.DateTimeKind.Utc)
                try:
                    res['revit_alt'] = round(math.degrees(ss.Altitude), 1)
                    res['revit_az'] = round(math.degrees(ss.Azimuth), 1)
                except Exception:
                    pass
                v.SunlightIntensity = int(intensity or (70 if skey == 'golden' else 60))
                v.ShadowIntensity = 55 if skey == 'golden' else 45
                if sky:
                    c = SKY.get(skey, SKY['day'])
                    ground = c[2]
                    if coastal and _faces_sea(v, tg):   # beyond the model edge the open sea continues
                        ground = (56, 96, 112) if skey not in ('blue', 'sunset') else (34, 58, 72)
                    v.SetBackground(DB.ViewDisplayBackground.CreateGradient(
                        DB.Color(*c[0]), DB.Color(*c[1]), DB.Color(*ground)))
            except Exception as e:
                res.setdefault('errors', []).append('%s: %s' % (v.Name, str(e)[:80]))
    ctx.state['sun'] = {'utc_hour': hu, 'date': [y, mo, d], 'alt': alt, 'az': az, 'when': when}
    ctx.save_state()
    res['note'] = 'If shadows look off, toggle Shadows ON in the view control bar (Revit API cannot).'
    return res


def shadows(doc, p=None, src='CK City', views=None, **kw):
    """Copy the Shadows setting (cast + ambient) from one view to the CK camera views. The API cannot switch
    shadows on, so the user turns them on once in `src` (view control bar); this spreads them through a view
    template ("CK Shadows") that controls only GRAPHIC_DISPLAY_OPTIONS_SHADOWS - sky, sun, style untouched."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(doc, p=p)
    srcv = _find_view(doc, rvt, src)
    if srcv is None:
        raise CKError('view %s not found' % src)
    targets = [v for v in rvt.collect(doc, DB.View3D) if not v.IsTemplate and v.Id != srcv.Id and
               ((views and v.Name in views) or (not views and v.Name.startswith(CAM_PREFIX)))]
    sh = DB.ElementId(DB.BuiltInParameter.GRAPHIC_DISPLAY_OPTIONS_SHADOWS)
    from System.Collections.Generic import List
    done = []
    with rvt.Tx(doc, 'shadows'):
        for t in [v for v in rvt.collect(doc, DB.View3D) if v.IsTemplate and rvt.ename(v) == 'CK Shadows']:
            doc.Delete(t.Id)
        tpl = srcv.CreateViewTemplate()
        try:
            tpl.Name = 'CK Shadows'
        except Exception:
            pass
        others = [i for i in tpl.GetTemplateParameterIds() if i != sh]
        tpl.SetNonControlledTemplateParameterIds(List[DB.ElementId](others))
        for v in targets:
            v.ApplyViewTemplateParameters(tpl)
            done.append(rvt.ename(v))
    return {'from': src, 'views': done, 'note': 'copied the Shadows setting of %s; turn them on there first' % src}


def _faces_sea(v, g):
    """True when a 3D view looks out over the sea: march from the eye along the view direction (plan) to the
    terrain grid edge and vote on the sea mask over the outer third of that ray. Views without a usable
    direction (or looking straight down) count as facing the sea when most of the grid edge is sea."""
    mask = g.get('sea') or ''
    try:
        nx, ny, dx = int(g['nx']), int(g['ny']), float(g['dx'])
        x0, y0 = float(g['x0']), float(g['y0'])
    except Exception:
        return True
    if len(mask) < nx * ny:
        return True

    def sea_at(x, y):
        i = int(round((x - x0) / dx))
        j = int(round((y - y0) / dx))
        if i < 0 or j < 0 or i >= nx or j >= ny:
            return None
        return mask[j * nx + i] == '1'
    try:
        o = v.GetOrientation()
        ex, ey = o.EyePosition.X * 0.3048, o.EyePosition.Y * 0.3048
        fx, fy = o.ForwardDirection.X, o.ForwardDirection.Y
    except Exception:
        return True
    L = math.hypot(fx, fy)
    if L < 0.2:     # near-vertical view: judge by the grid border
        edge = [mask[i] for i in range(nx)] + [mask[(ny - 1) * nx + i] for i in range(nx)] + \
               [mask[j * nx] for j in range(ny)] + [mask[j * nx + nx - 1] for j in range(ny)]
        return edge.count('1') * 2 > len(edge)
    fx, fy = fx / L, fy / L
    pts = []
    s = 0.0
    inside = False
    while s < 6 * nx * dx:
        r = sea_at(ex + fx * s, ey + fy * s)
        if r is None:
            if inside:
                break
        else:
            inside = True
            pts.append(r)
        s += dx
    if not pts:
        return True
    tail = pts[-max(3, len(pts) // 3):]
    return tail.count(True) * 2 >= len(tail)


# ------------------------------------------------------------------------------ cameras
def cameras(doc, p=None, preset='reel', aspect=None, count=None, style='realistic', budget=30, only=None,
            redo=False, shots=None, **kw):
    """Auto-compose cameras: Aerial, Low Aerial (mountain backdrop), Drone, Alley 1-3 (eye level, up the steps),
    Landmark. preset reel=9:16, film=16:9, square=1:1. Resumable (camera creation is slow in big models);
    only=['Drone'] rebuilds chosen shots, redo=True rebuilds all.
    shots=[{"name": "Hall South", "eye": [x, y, h], "at": [x, y, h], "fov": 50}] adds hand-placed cameras
    (local metres; h = metres above the terrain at that point), e.g. to match a reference photo."""
    if shots:
        return _custom_shots(doc, p, shots, aspect or {'reel': '9:16', 'film': '16:9', 'square': '1:1'}.get(
            preset, '9:16'), style)
    from . import rvt
    ctx = Ctx(doc, p=p)
    aspect = aspect or {'reel': '9:16', 'film': '16:9', 'square': '1:1'}.get(preset, '9:16')
    asp = _aspect(aspect)
    cfg = ctx.cfg
    G = ctx.grid()
    f = cfg.get('focus') or [0, 0]
    R = float(cfg.get('radius', 500))
    zf = G.z(f[0], f[1])
    sunst = ctx.state.get('sun', {})
    saz = math.radians(sunst.get('az', 240.0))
    shots = []
    up_az = _uphill_azimuth(G, f, R)
    # 1. establishing aerial, sun at ~110 deg to the side for raking light
    a1 = saz + math.radians(150)
    shots.append(('Aerial', (f[0] + math.sin(a1) * R * 1.35, f[1] + math.cos(a1) * R * 1.35, zf + R * 0.95),
                  (f[0], f[1], zf), 55))
    # 2. low aerial looking uphill (mountain backdrop)
    a2 = up_az + math.pi
    e2 = (f[0] + math.sin(a2) * R * 0.95, f[1] + math.cos(a2) * R * 0.95)
    shots.append(('Low Aerial', (e2[0], e2[1], max(G.z(*e2), zf) + R * 0.22), (f[0], f[1], zf + R * 0.05), 60))
    # 3. drone over the hero zone
    plan = ctx.load('plan.json', [])
    hr = max([r['d'] for r in plan if r['lod'] >= 3] or [150])
    a3 = saz + math.radians(200)
    shots.append(('Drone', (f[0] + math.sin(a3) * hr * 1.2, f[1] + math.cos(a3) * hr * 1.2, zf + hr * 0.75),
                  (f[0], f[1], zf + 4), 60))
    # 4-6. alleys at eye level, looking up the steps
    for i, (eye, tgt) in enumerate(_alley_shots(ctx, G, f, hr)[:3]):
        shots.append(('Alley %d' % (i + 1), eye, tgt, 68))
    # 7. landmark / plaza
    lm = _landmark_shot(ctx, G, f)
    if lm:
        shots.append(lm)
    if count:
        shots = shots[:int(count)]
    if only:
        shots = [s for s in shots if s[0] in only]
    elif not redo:
        have = set()
        for vv in rvt.collect(doc, rvt.DB.View3D):
            have.add(rvt.ename(vv))
        shots = [s for s in shots if CAM_PREFIX + s[0] not in have]
    made = []
    left = []
    t0 = time.time()
    for (nm, eye, tgt, fov) in shots:
        if made and time.time() - t0 > float(budget) * 0.5:
            left.append(nm)
            continue
        if asp < 1:
            fov = min(80.0, fov * 1.2)
        with rvt.Tx(doc, 'camera %s' % nm):
            _camera(doc, rvt, CAM_PREFIX + nm, eye, tgt, asp, style, fov)
        made.append([CAM_PREFIX + nm, [round(c, 1) for c in eye], round(fov)])
    cams = ctx.state.setdefault('cams', [])
    for m in made:
        if m[0] not in cams:
            cams.append(m[0])
    ctx.save_state()
    return {'cameras': made, 'aspect': aspect, 'done': not left, 'left': left,
            'next': 'call render.cameras again' if left else 'render.sun, then render.export'}


def _custom_shots(doc, p, shots, aspect, style):
    from . import rvt
    ctx = Ctx(doc, p=p)
    G = ctx.grid()
    asp = _aspect(aspect)
    made = []
    for s in shots:
        nm = s.get('name') or 'Custom %d' % (len(made) + 1)
        e, t = s['eye'], s['at']
        eye = (float(e[0]), float(e[1]), G.z(e[0], e[1]) + float(e[2] if len(e) > 2 else 1.7))
        tgt = (float(t[0]), float(t[1]), G.z(t[0], t[1]) + float(t[2] if len(t) > 2 else 0.0))
        with rvt.Tx(doc, 'camera %s' % nm):
            _camera(doc, rvt, CAM_PREFIX + nm, eye, tgt, asp, style, float(s.get('fov', 55)))
        made.append([CAM_PREFIX + nm, [round(c, 1) for c in eye], s.get('fov', 55)])
    cams = ctx.state.setdefault('cams', [])
    for m in made:
        if m[0] not in cams:
            cams.append(m[0])
    ctx.save_state()
    return {'cameras': made, 'aspect': aspect, 'done': True, 'left': [],
            'next': 'render.sun (sets sun + sky on the new views), then render.export'}


def _aspect(s):
    if isinstance(s, (int, float)):
        return float(s)
    a, b = str(s).split(':')
    return float(a) / float(b)


def _uphill_azimuth(G, f, R):
    best = (None, -1e9)
    for k in range(16):
        a = 2 * math.pi * k / 16
        zs = [G.z(f[0] + math.sin(a) * R * t, f[1] + math.cos(a) * R * t) for t in (0.4, 0.7, 1.0)]
        gain = max(zs) - G.z(f[0], f[1])
        if gain > best[1]:
            best = (a, gain)
    return best[0] or 0.0


def _alley_shots(ctx, G, f, hr):
    site = ctx.site()
    out = []
    cands = []
    for s in site.get('streets', []):
        if not s.get('ped'):
            continue
        pts = s['pts']
        L = geo.polyline_length(pts)
        if L < 12:
            continue
        mid = pts[len(pts) // 2]
        if geo.dist(mid, f) > hr:
            continue
        za = G.z(*pts[0])
        zb = G.z(*pts[-1])
        score = abs(zb - za) / L + (0.2 if s['kind'] == 'steps' else 0) - geo.dist(mid, f) / (hr * 4)
        cands.append((score, s))
    cands.sort(key=lambda c: -c[0])
    used = []
    for sc, s in cands:
        pts = [tuple(q) for q in s['pts']]
        if G.z(*pts[0]) > G.z(*pts[-1]):
            pts = list(reversed(pts))
        a = pts[0]
        dvec = geo.norm(geo.sub(pts[min(len(pts) - 1, 2)], a))
        if any(geo.dist(a, u) < 40 for u in used):
            continue
        eye = (a[0] + dvec[0] * 1.0, a[1] + dvec[1] * 1.0, G.zmax_tri(a[0], a[1]) + 1.65)
        far = pts[-1]
        dl = min(25.0, geo.polyline_length(pts))
        tgt2 = (a[0] + dvec[0] * dl, a[1] + dvec[1] * dl)
        tgt = (tgt2[0], tgt2[1], G.z(*tgt2) + 2.2)
        out.append((eye, tgt))
        used.append(a)
        if len(out) >= 3:
            break
    return out


def _landmark_shot(ctx, G, f):
    plan = ctx.load('plan.json', [])
    lm = [r for r in plan if r.get('lm')]
    if lm:                               # tallest landmark: frame it whole from the ground, on land
        r = max(lm, key=lambda q: q['top'] - q.get('zc', q['zg']))
        hgt = r['top'] - r.get('zc', r['zg'])
        if hgt > 30:
            c = r['c']
            sea = (ctx.load('terrain.json', {}) or {}).get('sea')
            dist = min(1.25 * hgt + 20, (G.bounds()[2] - G.bounds()[0]) * 0.45)
            best = None
            for k in range(16):
                a = 2 * math.pi * k / 16
                ex, ey = c[0] + math.cos(a) * dist, c[1] + math.sin(a) * dist
                b0, b1 = G.bounds()[0:2], G.bounds()[2:4]
                if not (b0[0] < ex < b1[0] and b0[1] < ey < b1[1]):
                    continue
                if sea:
                    i = int(round((ex - G.x0) / G.dx))
                    j = int(round((ey - G.y0) / G.dx))
                    if sea[j * G.nx + i] == '1':
                        continue
                score = geo.dist((ex, ey), f)          # stay on the city side, near the site focus
                if best is None or score < best[0]:
                    best = (score, (ex, ey))
            if best:
                ex, ey = best[1]
                eye = (ex, ey, G.z(ex, ey) + 1.7)
                return ('Landmark', eye, (c[0], c[1], r.get('zc', r['zg']) + hgt * 0.5), 58)
    mos = [r for r in plan if r['k'] == 'mosque' and r['lod'] >= 2]
    if not mos:
        return None
    r = min(mos, key=lambda q: q['d'])
    c = r['c']
    site = ctx.site()
    best = None
    for a in site.get('areas', []):
        ac = geo.centroid(a['poly'])
        d = geo.dist(ac, c)
        if d < 150 and (best is None or abs(geo.area(a['poly'])) > best[0]):
            best = (abs(geo.area(a['poly'])), ac)
    if best:
        eye = (best[1][0], best[1][1], G.z(*best[1]) + 1.7)
    else:
        d = geo.norm(geo.sub(c, f)) if geo.dist(c, f) > 1 else (1.0, 0.0)
        eye = (c[0] - d[0] * 45, c[1] - d[1] * 45, G.z(c[0] - d[0] * 45, c[1] - d[1] * 45) + 1.7)
    tgt = (c[0], c[1], r['top'] + 8)
    return ('Landmark', eye, tgt, 62)


def look(doc, p=None, view=None, w=1200, h=1200, **kw):
    """Quick PNG of a view (default: active/overview) for visual QA. Returns the file path."""
    return export(doc, p=p, views=[view] if view else None, w=w, h=h, folder='qa', active=view is None, **kw)


# ------------------------------------------------------------------------------ export
def export(doc, p=None, views=None, w=1080, h=1920, folder='renders', prefix=None, active=False, budget=30, **kw):
    """Export views to PNG (Realistic with current sun). Default: all 'CK Cam' views. Resumable via `left`."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(doc, p=p, need_project=False)
    out_dir = ensure_dir(os.path.join(ctx.dir if ctx.dir else os.path.join(os.path.expanduser('~'), 'CityKit'),
                                      folder))
    targets = []
    if active:
        try:
            targets = [rvt.uidoc_for(doc).ActiveView]
        except Exception:
            targets = []
    if not targets:
        for v in rvt.collect(doc, DB.View3D):
            try:
                nm = rvt.ename(v)
                if v.IsTemplate:
                    continue
                if views and nm not in views:
                    continue
                if not views and not nm.startswith(CAM_PREFIX):
                    continue
                targets.append(v)
            except Exception:
                pass
    if not targets:
        raise CKError('no views to export (run render.cameras or pass views=[...])')
    files = []
    left = []
    t_start = time.time()
    for v in targets:
        if files and time.time() - t_start > float(budget) * 0.45:
            left.append(rvt.ename(v))
            continue
        safe = ''.join(c if c.isalnum() else '_' for c in rvt.ename(v))
        base = os.path.join(out_dir, '%s%s' % (prefix + '_' if prefix else '', safe))
        o = DB.ImageExportOptions()
        o.ExportRange = DB.ExportRange.SetOfViews
        lst = rvt.List[DB.ElementId]()
        lst.Add(v.Id)
        o.SetViewsAndSheets(lst)
        o.FilePath = base
        o.HLRandWFViewsFileType = DB.ImageFileType.PNG
        o.ShadowViewsFileType = DB.ImageFileType.PNG
        o.ImageResolution = DB.ImageResolution.DPI_150
        o.ZoomType = DB.ZoomFitType.FitToPage
        o.PixelSize = int(max(w, h))
        o.FitDirection = DB.FitDirectionType.Vertical if h > w else DB.FitDirectionType.Horizontal
        before = set(os.listdir(out_dir))
        doc.ExportImage(o)
        new = [f2 for f2 in os.listdir(out_dir) if f2 not in before]
        if not new:
            new = [f2 for f2 in os.listdir(out_dir) if f2.startswith(os.path.basename(base))]
        for f2 in new:
            src = os.path.join(out_dir, f2)
            dst = base + os.path.splitext(f2)[1]
            if src != dst:
                if os.path.exists(dst):
                    os.remove(dst)
                os.rename(src, dst)
            files.append(dst)
    out = {'files': [os.path.basename(f2) for f2 in files], 'n': len(files), 'of': len(targets), 'dir': out_dir}
    if left:
        out['left'] = left
        out['next'] = 'call render.export again with views=left'
    return out


# ------------------------------------------------------------------------------ orbit / fly-through frames
def orbit(doc, p=None, frames=96, sweep=360.0, start=None, radius=None, elev=28.0, target=None, w=1080, h=1920,
          name='orbit', path=None, budget=30, **kw):
    """Export a frame sequence (orbit around the focus, or `path`=[[x,y,z],...] fly-through). Resumable."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(doc, p=p, budget=budget)
    G = ctx.grid()
    cfg = ctx.cfg
    f = target or cfg.get('focus') or [0, 0]
    zt = G.z(f[0], f[1]) + 5
    R = float(radius or cfg.get('radius', 400) * 0.9)
    s0 = math.radians(start if start is not None else ctx.state.get('sun', {}).get('az', 220) + 150)
    out_dir = ensure_dir(os.path.join(ctx.dir, 'frames', name))
    key = 'render.orbit.' + name
    k = ctx.cursor(key)
    vname = CAM_PREFIX + 'Orbit ' + name
    made = 0
    while k < frames:
        if ctx.budget.over(0.8):
            break
        if path:
            pts = path
            tpos = float(k) / max(1, frames - 1) * (len(pts) - 1)
            i = min(len(pts) - 2, int(tpos))
            u = tpos - i
            a, b = pts[i], pts[i + 1]
            eye = tuple(a[j] + (b[j] - a[j]) * u for j in range(3))
            nxt = pts[min(len(pts) - 1, i + 2)] if u > 0.5 else b
            tgt = (nxt[0], nxt[1], nxt[2] - 2.0)
        else:
            ang = s0 + math.radians(sweep) * k / frames
            eye = (f[0] + math.sin(ang) * R, f[1] + math.cos(ang) * R, zt + R * math.tan(math.radians(elev)))
            tgt = (f[0], f[1], zt)
        with rvt.Tx(doc, 'orbit frame'):
            v, _ = _camera(doc, rvt, vname, eye, tgt, float(w) / h, kw.get('style', 'realistic'), 55)
        fn = os.path.join(out_dir, 'f_%04d' % k)
        o = DB.ImageExportOptions()
        o.ExportRange = DB.ExportRange.SetOfViews
        lst = rvt.List[DB.ElementId]()
        lst.Add(v.Id)
        o.SetViewsAndSheets(lst)
        o.FilePath = fn
        o.ShadowViewsFileType = DB.ImageFileType.PNG
        o.HLRandWFViewsFileType = DB.ImageFileType.PNG
        o.ZoomType = DB.ZoomFitType.FitToPage
        o.PixelSize = int(max(w, h))
        o.FitDirection = DB.FitDirectionType.Vertical if h > w else DB.FitDirectionType.Horizontal
        before = set(os.listdir(out_dir))
        doc.ExportImage(o)
        for f2 in os.listdir(out_dir):
            if f2 not in before and not f2.startswith('f_%04d.' % k):
                dst = fn + os.path.splitext(f2)[1]
                if os.path.exists(dst):
                    os.remove(dst)
                os.rename(os.path.join(out_dir, f2), dst)
        k += 1
        made += 1
    ctx.set_cursor(key, k if k < frames else 0)
    ctx.save_state()
    return {'done': k >= frames, 'frames': made, 'progress': '%d/%d' % (k, frames), 'dir': out_dir,
            'ffmpeg': 'ffmpeg -framerate 24 -i f_%04d.png -c:v libx264 -pix_fmt yuv420p -crf 18 out.mp4'}


# ------------------------------------------------------------------------------ Revit renderer + FBX
def settings(doc, p=None, views=None, quality='high', w=1080, h=1920, background='sky', exposure=None, **kw):
    """Prepare Revit's photoreal renderer on CK cameras (then press Render, or Render in Cloud)."""
    from . import rvt
    DB = rvt.DB
    q = {'draft': DB.RenderingQuality.Draft, 'medium': DB.RenderingQuality.Medium, 'high': DB.RenderingQuality.High,
         'best': DB.RenderingQuality.VeryHigh}.get(quality, DB.RenderingQuality.High)
    done = []
    with rvt.Tx(doc, 'render settings'):
        for v in rvt.collect(doc, DB.View3D):
            try:
                if v.IsTemplate or not v.Name.startswith(CAM_PREFIX) or (views and v.Name not in views):
                    continue
                rs = v.GetRenderingSettings()
                rs.LightingSource = DB.LightingSource.ExteriorSun
                rs.BackgroundStyle = {'sky': DB.BackgroundStyle.SkyFewClouds, 'clear': DB.BackgroundStyle.SkyNoClouds,
                                      'cloudy': DB.BackgroundStyle.SkyCloudy}.get(background,
                                                                                  DB.BackgroundStyle.SkyFewClouds)
                rq = rs.GetRenderingQualitySettings()
                rq.RenderingQuality = q
                rs.SetRenderingQualitySettings(rq)
                rs.ResolutionTarget = DB.ResolutionTarget.Screen
                if exposure is not None:
                    ex = rs.GetRenderingImageExposureSettings()
                    ex.ExposureValue = float(exposure)
                    rs.SetRenderingImageExposureSettings(ex)
                v.SetRenderingSettings(rs)
                done.append(v.Name)
            except Exception as e:
                done.append('%s: %s' % (v.Name, str(e)[:60]))
    return {'views': done, 'how': 'Open a CK Cam view > View tab > Render (or Render in Cloud) > Render > Export'}


def fbx(doc, p=None, view='CK City', **kw):
    """Export FBX (with materials) for Twinmotion / D5 / Lumion / Blender."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(doc, p=p, need_project=False)
    v = _find_view(doc, rvt, view)
    if v is None:
        raise CKError('view %s not found (run site.view)' % view)
    folder = ensure_dir(os.path.join(ctx.dir if ctx.dir else os.path.expanduser('~'), 'export'))
    vs = DB.ViewSet()
    vs.Insert(v)
    o = DB.FBXExportOptions()
    try:
        o.WithoutBoundaryEdges = True
        o.LevelsOfDetailValue = 8
        o.UseLevelsOfDetail = True
    except Exception:
        pass
    name = (ctx.p or 'citykit') + '.fbx'
    doc.Export(folder, name, vs, o)
    return {'file': os.path.join(folder, name)}
