# CityKit - Revit API bindings (IronPython 2.7 + CPython3/pythonnet). Units in: meters.
import math
import time
import clr

try:
    clr.AddReference('RevitAPI')
    clr.AddReference('RevitAPIUI')
except Exception:
    pass
from Autodesk.Revit import DB  # noqa: E402
try:
    from Autodesk.Revit import UI  # noqa: E402
except Exception:
    UI = None
import System  # noqa: E402
from System.Collections.Generic import List  # noqa: E402

from .compat import CKError  # noqa: E402

FT = 1.0 / 0.3048
BIP = DB.BuiltInParameter
APP_ID = 'CityKit'
TAG_PREFIX = 'CK|'
LIVE_DT = 2.5


def ft(m):
    return m * FT


def xyz(x, y, z=0.0):
    return DB.XYZ(x * FT, y * FT, z * FT)


def idv(eid):
    try:
        return int(eid.Value)
    except AttributeError:
        return int(eid.IntegerValue)


def mkid(n):
    try:
        return DB.ElementId(System.Int64(int(n)))
    except Exception:
        return DB.ElementId(System.Int32(int(n)))


def ids_list(ids):
    lst = List[DB.ElementId]()
    for i in ids:
        lst.Add(i if isinstance(i, DB.ElementId) else mkid(i))
    return lst


def revit_year(doc):
    try:
        return int(doc.Application.VersionNumber)
    except Exception:
        return 2024


def fingerprint(doc):
    try:
        return '%s|%s' % (doc.Title, doc.ProjectInformation.UniqueId)
    except Exception:
        return doc.Title


# ------------------------------------------------------------------ failures & transactions
FAILS = []


def _desc(f):
    try:
        s = f.GetDescriptionText()
        try:
            s.encode('ascii')
        except Exception:
            s = ''.join(c for c in s if ord(c) < 128)
        return s[:140]
    except Exception:
        return '?'


class _Swallow(DB.IFailuresPreprocessor):
    __namespace__ = 'CityKitFailures'

    def PreprocessFailures(self, fa):
        resolved = False
        fatal = False
        try:
            msgs = list(fa.GetFailureMessages())
        except Exception:
            return DB.FailureProcessingResult.Continue
        for f in msgs:
            try:
                if f.GetSeverity() == DB.FailureSeverity.Warning:
                    fa.DeleteWarning(f)
                elif f.HasResolutions() and f.GetSeverity() != DB.FailureSeverity.DocumentCorruption:
                    FAILS.append('resolved: ' + _desc(f))
                    fa.ResolveFailure(f)
                    resolved = True
                else:
                    FAILS.append('error: ' + _desc(f))
                    fatal = True
            except Exception:
                pass
        if fatal:
            return DB.FailureProcessingResult.ProceedWithRollBack
        if resolved:
            return DB.FailureProcessingResult.ProceedWithCommit
        return DB.FailureProcessingResult.Continue


def _opts(t):
    o = t.GetFailureHandlingOptions()
    o.SetFailuresPreprocessor(_Swallow())
    o.SetClearAfterRollback(True)
    try:
        o.SetForcedModalHandling(False)
    except Exception:
        pass
    t.SetFailureHandlingOptions(o)


def _abort(t):
    try:
        if t.GetStatus() == DB.TransactionStatus.Pending or t.HasStarted() and not t.HasEnded():
            t.RollBack()
    except Exception:
        pass


class Tx(object):
    """Standalone transaction (no-op if the connector already opened one)."""

    def __init__(self, doc, name):
        self.doc = doc
        self.name = name
        self.t = None

    def __enter__(self):
        if self.doc.IsModifiable:
            return self
        self.t = DB.Transaction(self.doc, 'CityKit ' + self.name)
        _opts(self.t)
        self.t.Start()
        return self

    def __exit__(self, et, ev, tb):
        if self.t is None:
            return False
        if et is not None:
            try:
                self.t.RollBack()
            except Exception:
                pass
            return False
        st = self.t.Commit()
        if st != DB.TransactionStatus.Committed:
            _abort(self.t)
            raise CKError('Revit rolled back "%s" (%s) %s' % (self.name, st, '; '.join(FAILS[-3:])))
        return False


class Session(object):
    """Transaction group + periodic commits so the view refreshes while building (live mode)."""

    def __init__(self, doc, name, live=True, uidoc=None):
        self.doc = doc
        self.name = name
        self.live = live
        self.ext = doc.IsModifiable
        self.tg = None
        self.t = None
        self.uidoc = uidoc
        self.last = time.time()
        self.commits = 0

    def start(self):
        if self.ext:
            return self
        self.tg = DB.TransactionGroup(self.doc, 'CityKit ' + self.name)
        self.tg.Start()
        self._open()
        return self

    def _open(self):
        self.t = DB.Transaction(self.doc, 'CityKit ' + self.name)
        _opts(self.t)
        self.t.Start()

    def _commit(self):
        t = self.t
        st = t.Commit()
        self.t = None
        self.commits += 1
        if st != DB.TransactionStatus.Committed:
            _abort(t)
            raise CKError('Revit rolled back part of "%s" (%s) %s' % (self.name, st, '; '.join(FAILS[-3:])))

    def tick(self, force=False):
        if self.ext or self.t is None:
            return
        if force or (self.live and time.time() - self.last > LIVE_DT):
            self._commit()
            refresh(self.uidoc)
            self.last = time.time()
            self._open()

    def end(self, ok=True):
        if self.ext:
            return
        try:
            if self.t is not None:
                if ok:
                    self._commit()
                else:
                    self.t.RollBack()
                    self.t = None
        finally:
            if self.tg is not None:
                if ok:
                    self.tg.Assimilate()
                else:
                    self.tg.RollBack()
                self.tg = None
        refresh(self.uidoc)


def refresh(uidoc):
    if uidoc is None:
        return
    try:
        uidoc.RefreshActiveView()
    except Exception:
        pass


def uidoc_for(doc):
    """UIDocument only when `doc` is the ACTIVE document (never refresh someone else's view)."""
    if UI is None or doc is None:
        return None
    try:
        ua = UI.UIApplication(doc.Application)
        au = ua.ActiveUIDocument
        if au is not None and au.Document.Equals(doc):
            return au
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ lookup helpers
def collect(doc, cls):
    return DB.FilteredElementCollector(doc).OfClass(cls)


def ename(e):
    """Element name that works on every engine (IronPython hides .Name on some types)."""
    try:
        return DB.Element.Name.GetValue(e)
    except Exception:
        pass
    try:
        return e.Name
    except Exception:
        pass
    for bip in (BIP.SYMBOL_NAME_PARAM, BIP.ALL_MODEL_TYPE_NAME):
        try:
            p = e.get_Parameter(bip)
            if p is not None:
                return p.AsString()
        except Exception:
            pass
    return None


def by_name(doc, cls, name):
    for e in collect(doc, cls):
        if ename(e) == name:
            return e
    return None


def level0(doc):
    best = None
    for l in collect(doc, DB.Level):
        if abs(l.Elevation) < 0.01:
            return l
        if best is None or abs(l.Elevation) < abs(best.Elevation):
            best = l
    l = DB.Level.Create(doc, 0.0)
    try:
        l.Name = 'CK 0.00'
    except Exception:
        pass
    return l


def base_level(doc, name, z_m):
    """Level used as Toposolid base: must sit below the lowest terrain point."""
    for l in collect(doc, DB.Level):
        if ename(l) == name:
            if l.Elevation > ft(z_m):
                l.Elevation = ft(z_m)
            return l
    l = DB.Level.Create(doc, ft(z_m))
    try:
        l.Name = name
    except Exception:
        pass
    return l


def cat_id(bic):
    return DB.ElementId(bic)


_CAT_OK = {}


def ds_category(doc, names):
    """First valid DirectShape category among BuiltInCategory names."""
    key = tuple(names)
    if key in _CAT_OK:
        return _CAT_OK[key]
    for n in names:
        bic = getattr(DB.BuiltInCategory, n, None)
        if bic is None:
            continue
        cid = DB.ElementId(bic)
        try:
            if DB.DirectShape.IsValidCategoryId(cid, doc):
                _CAT_OK[key] = cid
                return cid
        except Exception:
            continue
    cid = DB.ElementId(DB.BuiltInCategory.OST_GenericModel)
    _CAT_OK[key] = cid
    return cid


CATS = {
    'terrain': ['OST_Topography', 'OST_Site', 'OST_GenericModel'],
    'road': ['OST_Roads', 'OST_Hardscape', 'OST_Site', 'OST_GenericModel'],
    'site': ['OST_Site', 'OST_GenericModel'],
    'planting': ['OST_Planting', 'OST_Entourage', 'OST_GenericModel'],
    'context': ['OST_GenericModel'],
    'door': ['OST_Doors', 'OST_GenericModel'],
    'window': ['OST_Windows', 'OST_GenericModel'],
    'roof': ['OST_Roofs', 'OST_GenericModel'],
    'generic': ['OST_GenericModel'],
    'wall': ['OST_Walls', 'OST_GenericModel'],
    'column': ['OST_Columns', 'OST_StructuralColumns', 'OST_GenericModel'],
    'scolumn': ['OST_StructuralColumns', 'OST_Columns', 'OST_GenericModel'],
    'framing': ['OST_StructuralFraming', 'OST_GenericModel'],
    'foundation': ['OST_StructuralFoundation', 'OST_GenericModel'],
    'stairs': ['OST_Stairs', 'OST_GenericModel'],
    'furniture': ['OST_Furniture', 'OST_GenericModel'],
    'lighting': ['OST_LightingFixtures', 'OST_GenericModel'],
    'water': ['OST_Site', 'OST_GenericModel'],
    'floor': ['OST_Floors', 'OST_GenericModel'],
}


# ------------------------------------------------------------------ tagging
def tag(e, layer, key=''):
    t = '%s%s|%s' % (TAG_PREFIX, layer, key)
    try:
        if isinstance(e, DB.DirectShape):
            e.ApplicationId = APP_ID
            e.ApplicationDataId = '%s:%s' % (layer, key)
            return
    except Exception:
        pass
    try:
        p = e.get_Parameter(BIP.ALL_MODEL_INSTANCE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set(t)
    except Exception:
        pass


def tag_of(e):
    try:
        if isinstance(e, DB.DirectShape):
            if e.ApplicationId == APP_ID:
                return (e.ApplicationDataId or '').split(':')[0]
            return None
    except Exception:
        pass
    try:
        p = e.get_Parameter(BIP.ALL_MODEL_INSTANCE_COMMENTS)
        s = p.AsString() if p is not None else None
        if s and s.startswith(TAG_PREFIX):
            return s[len(TAG_PREFIX):].split('|')[0]
    except Exception:
        pass
    return None


TAGGED_CLASSES = ['DirectShape', 'Wall', 'Floor', 'RoofBase', 'Opening', 'Toposolid', 'FamilyInstance']


def tagged(doc, layers=None):
    """Element ids of CityKit elements, optionally filtered by layer names (prefix match)."""
    out = {}
    for cn in TAGGED_CLASSES:
        cls = getattr(DB, cn, None)
        if cls is None:
            continue
        try:
            col = collect(doc, cls)
        except Exception:
            continue
        for e in col:
            lay = tag_of(e)
            if lay is None:
                continue
            if layers and not any(lay == l or lay.startswith(l + '.') for l in layers):
                continue
            out.setdefault(lay, []).append(e.Id)
    try:
        topo_cls = DB.Architecture.TopographySurface
        for e in collect(doc, topo_cls):
            lay = tag_of(e)
            if lay and (not layers or lay in layers):
                out.setdefault(lay, []).append(e.Id)
    except Exception:
        pass
    return out


def delete_ids(doc, ids):
    n = 0
    chunk = []
    for i in ids:
        chunk.append(i)
        if len(chunk) >= 500:
            n += _del(doc, chunk)
            chunk = []
    if chunk:
        n += _del(doc, chunk)
    return n


def _del(doc, chunk):
    try:
        doc.Delete(ids_list(chunk))
        return len(chunk)
    except Exception:
        k = 0
        for i in chunk:
            try:
                doc.Delete(i if isinstance(i, DB.ElementId) else mkid(i))
                k += 1
            except Exception:
                pass
        return k


# ------------------------------------------------------------------ materials
def find_material(doc, name):
    return by_name(doc, DB.Material, name)


def material(doc, name, rgb=(200, 200, 200), cache=None):
    if cache is not None and name in cache:
        return cache[name]
    m = find_material(doc, name)
    if m is None:
        mid = DB.Material.Create(doc, name)
        m = doc.GetElement(mid)
        try:
            m.Color = DB.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]))
            m.MaterialClass = 'CityKit'
        except Exception:
            pass
    if cache is not None:
        cache[name] = m.Id
    return m.Id


# ------------------------------------------------------------------ types
def _simple_cs(width_m, mat_id, func=None):
    func = func or DB.MaterialFunctionAssignment.Structure
    layer = DB.CompoundStructureLayer(ft(width_m), func, mat_id)
    lst = List[DB.CompoundStructureLayer]()
    lst.Add(layer)
    return DB.CompoundStructure.CreateSimpleCompoundStructure(lst)


def _set_cs(t, width_m, mat_id):
    """Single structural layer, keeping the type's own CompoundStructure settings (end caps etc.)."""
    cs = None
    try:
        cs = t.GetCompoundStructure()
    except Exception:
        cs = None
    if cs is None:
        t.SetCompoundStructure(_simple_cs(width_m, mat_id))
        return
    try:
        if cs.LayerCount == 1:
            lay = cs.GetLayers()[0]
            if abs(lay.Width - ft(width_m)) < 1e-6 and lay.MaterialId == mat_id:
                return
    except Exception:
        pass
    lst = List[DB.CompoundStructureLayer]()
    lst.Add(DB.CompoundStructureLayer(ft(width_m), DB.MaterialFunctionAssignment.Structure, mat_id))
    cs.SetLayers(lst)
    for side in ('Exterior', 'Interior'):
        try:
            cs.SetNumberOfShellLayers(getattr(DB.ShellLayerType, side), 0)
        except Exception:
            pass
    try:
        cs.StructuralMaterialIndex = 0
    except Exception:
        pass
    t.SetCompoundStructure(cs)


def wall_type(doc, name, width_m, mat_id):
    wt = by_name(doc, DB.WallType, name)
    if wt is None:
        base = None
        for t in collect(doc, DB.WallType):
            if t.Kind == DB.WallKind.Basic:
                base = t
                break
        if base is None:
            raise CKError('No basic wall type in this project (use a standard template)')
        wt = base.Duplicate(name)
    _set_cs(wt, width_m, mat_id)
    try:
        wt.get_Parameter(BIP.FUNCTION_PARAM).Set(1)
    except Exception:
        pass
    return wt


def floor_type(doc, name, thick_m, mat_id):
    t = by_name(doc, DB.FloorType, name)
    if t is None:
        base = None
        for f in collect(doc, DB.FloorType):
            try:
                if not f.IsFoundationSlab:
                    base = f
                    break
            except Exception:
                base = f
                break
        if base is None:
            raise CKError('No floor type in this project')
        t = base.Duplicate(name)
    _set_cs(t, thick_m, mat_id)
    return t


def roof_type(doc, name, thick_m, mat_id):
    t = by_name(doc, DB.RoofType, name)
    if t is None:
        base = None
        for r in collect(doc, DB.RoofType):
            try:
                if r.GetCompoundStructure() is not None:
                    base = r
                    break
            except Exception:
                continue
        if base is None:
            return None
        t = base.Duplicate(name)
    try:
        _set_cs(t, thick_m, mat_id)
    except Exception:
        pass
    return t


def topo_type(doc, name, thick_m, mat_id):
    cls = getattr(DB, 'ToposolidType', None)
    if cls is None:
        return None
    t = by_name(doc, cls, name)
    if t is None:
        base = None
        for r in collect(doc, cls):
            base = r
            break
        if base is None:
            return None
        t = base.Duplicate(name)
    try:
        cs0 = t.GetCompoundStructure()
        for i in range(cs0.LayerCount):
            cs0.SetMaterialId(i, mat_id)
        t.SetCompoundStructure(cs0)
    except Exception:
        pass
    try:
        cs = t.GetContourSetting()
        for it in list(cs.GetContourSettingItems()):
            try:
                cs.DisableItem(it)
            except Exception:
                pass
    except Exception:
        pass
    return t


# ------------------------------------------------------------------ geometry -> Revit
def curve_loop(ring, z=0.0):
    cl = DB.CurveLoop()
    n = len(ring)
    for i in range(n):
        a = ring[i]
        b = ring[(i + 1) % n]
        cl.Append(DB.Line.CreateBound(xyz(a[0], a[1], z), xyz(b[0], b[1], z)))
    return cl


def loops(rings, z=0.0):
    lst = List[DB.CurveLoop]()
    for r in rings:
        lst.Add(curve_loop(r, z))
    return lst


def curve_array(ring, z=0.0):
    ca = DB.CurveArray()
    n = len(ring)
    for i in range(n):
        a = ring[i]
        b = ring[(i + 1) % n]
        ca.Append(DB.Line.CreateBound(xyz(a[0], a[1], z), xyz(b[0], b[1], z)))
    return ca


def _tri_ok(a, b, c, tol=0.004):
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ac = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    bc = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
    for v in (ab, ac, bc):
        if v[0] * v[0] + v[1] * v[1] + v[2] * v[2] < tol * tol:
            return False
    cx = ab[1] * ac[2] - ab[2] * ac[1]
    cy = ab[2] * ac[0] - ab[0] * ac[2]
    cz = ab[0] * ac[1] - ab[1] * ac[0]
    return cx * cx + cy * cy + cz * cz > 1e-10


def _build_mesh(faces, mat_ids):
    """One mesh per material: a Revit Mesh carries a single material, and a mesh-target builder merges all
    its face sets into one Mesh, so every material gets its own builder. Before this, every triangle of a
    multi-material shape rendered with one material."""
    groups = {}
    order = []
    for f in faces:
        if f[0] not in groups:
            groups[f[0]] = []
            order.append(f[0])
        groups[f[0]].append(f)
    out = List[DB.GeometryObject]()
    k = 0
    for mk in order:
        mid = mat_ids.get(mk, DB.ElementId.InvalidElementId)
        b = DB.TessellatedShapeBuilder()
        b.OpenConnectedFaceSet(False)
        n = 0
        for (_, a, bb, c) in groups[mk]:
            if not _tri_ok(a, bb, c):
                continue
            pts = List[DB.XYZ]()
            pts.Add(xyz(a[0], a[1], a[2]))
            pts.Add(xyz(bb[0], bb[1], bb[2]))
            pts.Add(xyz(c[0], c[1], c[2]))
            b.AddFace(DB.TessellatedFace(pts, mid))
            n += 1
        b.CloseConnectedFaceSet()
        if n == 0:
            continue
        b.Target = DB.TessellatedShapeBuilderTarget.Mesh
        b.Fallback = DB.TessellatedShapeBuilderFallback.Salvage
        b.Build()
        for g in b.GetBuildResult().GetGeometricalObjects():
            out.Add(g)
        k += n
    if k == 0:
        return None, 0
    return out, k


def ds_from_batch(doc, batch, cat, name, layer, key, mat_ids, max_tris=6000):
    """Create DirectShape(s) from a meshes.Batch. Returns list of element ids."""
    out = []
    faces = []
    for mk, tris in batch.m.items():
        for (a, b, c) in tris:
            faces.append((mk, a, b, c))
    if not faces:
        return out
    cid = ds_category(doc, CATS.get(cat, CATS['generic']))
    part = 0
    for s in range(0, len(faces), max_tris):
        geo_objs, k = _build_mesh(faces[s:s + max_tris], mat_ids)
        if not geo_objs or k == 0:
            continue
        ds = DB.DirectShape.CreateElement(doc, cid)
        ds.SetShape(geo_objs)
        try:
            ds.SetName('%s' % name if part == 0 else '%s %d' % (name, part + 1))
        except Exception:
            pass
        tag(ds, layer, '%s.%d' % (key, part))
        out.append(ds.Id)
        part += 1
    return out


def ds_from_solids(doc, solids, cat, name, layer, key):
    lst = List[DB.GeometryObject]()
    for s in solids:
        if s is not None:
            lst.Add(s)
    if lst.Count == 0:
        return None
    ds = DB.DirectShape.CreateElement(doc, ds_category(doc, CATS.get(cat, CATS['generic'])))
    ds.SetShape(lst)
    try:
        ds.SetName(name)
    except Exception:
        pass
    tag(ds, layer, key)
    return ds.Id


def solid_opts(mat_id):
    return DB.SolidOptions(mat_id, DB.ElementId.InvalidElementId)


def extrude_ring(ring, z0, h, mat_id):
    cl = List[DB.CurveLoop]()
    cl.Add(curve_loop(ring, z0))
    return DB.GeometryCreationUtilities.CreateExtrusionGeometry(cl, DB.XYZ.BasisZ, ft(h), solid_opts(mat_id))


def revolve_profile(profile_rz, cx, cy, mat_id):
    """profile: list of (r, z) points, closed polygon in the XZ half-plane (r >= 0)."""
    o = xyz(cx, cy, 0)
    frame = DB.Frame(o, DB.XYZ.BasisX, DB.XYZ.BasisY, DB.XYZ.BasisZ)
    cl = DB.CurveLoop()
    n = len(profile_rz)
    for i in range(n):
        a = profile_rz[i]
        b = profile_rz[(i + 1) % n]
        pa = xyz(cx + a[0], cy, a[1])
        pb = xyz(cx + b[0], cy, b[1])
        if pa.DistanceTo(pb) > 1e-4:
            cl.Append(DB.Line.CreateBound(pa, pb))
    lst = List[DB.CurveLoop]()
    lst.Add(cl)
    return DB.GeometryCreationUtilities.CreateRevolvedGeometry(frame, lst, 0.0, 2 * math.pi, solid_opts(mat_id))


# ------------------------------------------------------------------ native elements
def set_comment_tag(e, layer, key):
    tag(e, layer, key)


def make_wall(doc, p0, p1, z0, h, wt_id, lvl, structural=True, ext=0.0, nojoin=False):
    """Straight wall p0->p1 (centre-line, meters). ext extends both ends (clean corners without joins)."""
    if ext:
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        L = (dx * dx + dy * dy) ** 0.5 or 1.0
        p0 = (p0[0] - dx / L * ext, p0[1] - dy / L * ext)
        p1 = (p1[0] + dx / L * ext, p1[1] + dy / L * ext)
    line = DB.Line.CreateBound(xyz(p0[0], p0[1], 0.0), xyz(p1[0], p1[1], 0.0))
    w = DB.Wall.Create(doc, line, wt_id, lvl.Id, ft(h), ft(z0 - lvl.Elevation / FT), False, structural)
    if nojoin:
        try:
            DB.WallUtils.DisallowWallJoinAtEnd(w, 0)
            DB.WallUtils.DisallowWallJoinAtEnd(w, 1)
        except Exception:
            pass
    return w


def make_floor(doc, rings, ft_id, lvl, z, structural=True):
    f = DB.Floor.Create(doc, loops(rings, 0.0), ft_id, lvl.Id)
    try:
        f.get_Parameter(BIP.FLOOR_HEIGHTABOVELEVEL_PARAM).Set(ft(z) - lvl.Elevation)
    except Exception:
        pass
    try:
        if structural:
            f.get_Parameter(BIP.FLOOR_PARAM_IS_STRUCTURAL).Set(1)
    except Exception:
        pass
    return f


def make_opening(doc, wall, p0, p1, z0, z1):
    """Rectangular cut on a wall between p0..p1 (meters along the wall line) from z0 to z1."""
    return doc.Create.NewOpening(wall, xyz(p0[0], p0[1], z0), xyz(p1[0], p1[1], z1))


def footprint_roof(doc, ring, lvl, rtype, z, slope_deg, overhang=0.3):
    ca = curve_array(ring, lvl.Elevation / FT)
    try:
        res = doc.Create.NewFootPrintRoof(ca, lvl, rtype)
    except TypeError:
        res = doc.Create.NewFootPrintRoof(ca, lvl, rtype, DB.ModelCurveArray())
    roof, mca = res[0], res[1]
    try:
        roof.get_Parameter(BIP.ROOF_LEVEL_OFFSET_PARAM).Set(ft(z) - lvl.Elevation)
    except Exception:
        pass
    sl = math.tan(math.radians(slope_deg))
    it = mca.ForwardIterator()
    it.Reset()
    while it.MoveNext():
        mc = it.Current
        try:
            roof.set_DefinesSlope(mc, True)
            roof.set_SlopeAngle(mc, sl)
            roof.set_Overhang(mc, ft(overhang))
        except Exception:
            pass
    return roof
