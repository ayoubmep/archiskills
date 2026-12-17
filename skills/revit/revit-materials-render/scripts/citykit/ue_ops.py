# CityKit - UNREAL LINK: dump the triangles of every CityKit element (grouped by material and layer) so the
# companion script (ck_city.py, CPython) can write glTF tiles at the exact same coordinates for Unreal.
# Output: ~/CityKit/unreal/import/city_raw/<doc>/chunk_NNNN.bin + chunk_NNNN.json (resumable, budgeted).
import os
import json
import array
import time
from .compat import CKError, ensure_dir, ROOT
from .core import Ctx

SKIP_LAYERS = ('site.terrain', 'site.trees', 'site.location')
LANDCOVER_KEEP = ('CK Plaza Paving', 'CK Water', 'CK Sand', 'CK Street Paving')


def _out_dir(ctx):
    return ensure_dir(os.path.join(ROOT, 'unreal', 'import', 'city_raw', ctx.p))


def export(doc, p=None, budget=30, reset=False, layers=None, **kw):
    """Dump CityKit geometry for Unreal. Call until done=true, then run ck_city.py on the PC."""
    from . import rvt
    DB = rvt.DB
    ctx = Ctx(doc, p=p, budget=budget, live=False)
    ctx.guard()
    st = ctx.state.setdefault('ue', {})
    out = _out_dir(ctx)
    if reset or not st.get('ids'):
        for f in os.listdir(out):
            if f.startswith('chunk_'):
                try:
                    os.remove(os.path.join(out, f))
                except Exception:
                    pass
        tg = rvt.tagged(doc, layers)
        ids = []
        for lay, lst in sorted(tg.items()):
            if lay in SKIP_LAYERS:
                continue
            for i in lst:
                ids.append([rvt.idv(i), lay])
        st.clear()
        st.update({'ids': ids, 'cur': 0, 'chunk': 0, 'tris': 0, 'skipped': 0, 't0': time.time()})
    ids = st['ids']
    k = st['cur']
    opts = DB.Options()
    opts.DetailLevel = DB.ViewDetailLevel.Fine
    opts.ComputeReferences = False
    mname = {}
    data = {}

    def name_of(mid):
        v = rvt.idv(mid)
        if v not in mname:
            n = 'CK Default'
            if v > 0:
                m = doc.GetElement(mid)
                if m is not None:
                    n = rvt.ename(m) or n
            mname[v] = n
        return mname[v]

    def emit(key, mesh):
        arr = data.get(key)
        if arr is None:
            arr = data[key] = array.array('f')
        nt = mesh.NumTriangles
        for i in range(nt):
            t = mesh.get_Triangle(i)
            for c in (0, 1, 2):
                q = t.get_Vertex(c)
                arr.append(q.X)
                arr.append(q.Y)
                arr.append(q.Z)
        return nt

    def walk(g, lay, keep):
        n = 0
        for o in g:
            if isinstance(o, DB.Solid):
                if o.Faces.Size == 0:
                    continue
                for f in o.Faces:
                    nm = name_of(f.MaterialElementId)
                    if keep and nm not in keep:
                        continue
                    try:
                        n += emit((nm, lay), f.Triangulate(0.25))
                    except Exception:
                        pass
            elif isinstance(o, DB.Mesh):
                nm = name_of(o.MaterialElementId)
                if keep and nm not in keep:
                    continue
                n += emit((nm, lay), o)
            elif isinstance(o, DB.GeometryInstance):
                n += walk(o.GetInstanceGeometry(), lay, keep)
        return n

    tris = 0
    while k < len(ids):
        if ctx.budget.over(0.8):
            break
        i, lay = ids[k]
        k += 1
        e = doc.GetElement(rvt.mkid(i))
        if e is None or isinstance(e, DB.Opening):
            st['skipped'] += 1
            continue
        keep = LANDCOVER_KEEP if lay == 'site.landcover' else None
        try:
            g = e.get_Geometry(opts)
        except Exception:
            g = None
        if g is None:
            st['skipped'] += 1
            continue
        tris += walk(g, lay, keep)
    if data:
        n = st['chunk']
        idx = []
        off = 0
        with open(os.path.join(out, 'chunk_%04d.bin' % n), 'wb') as fh:
            for (nm, lay), arr in sorted(data.items()):
                arr.tofile(fh)
                idx.append([nm, lay, len(arr) // 9, off])
                off += len(arr) * 4
        with open(os.path.join(out, 'chunk_%04d.json' % n), 'w') as fh:
            json.dump({'units': 'feet', 'index': idx}, fh)
        st['chunk'] = n + 1
    st['cur'] = k
    st['tris'] = st.get('tris', 0) + tris
    fin = k >= len(ids)
    if fin:
        with open(os.path.join(out, 'done.json'), 'w') as fh:
            json.dump({'chunks': st['chunk'], 'tris': st['tris'], 'elements': len(ids), 'p': ctx.p,
                       'doc': doc.Title, 's': round(time.time() - st.get('t0', time.time()), 1)}, fh)
        st['ids'] = []
    ctx.save_state()
    return {'done': fin, 'progress': '%d/%d' % (k, len(ids)), 'tris': st['tris'], 'chunks': st['chunk'],
            'folder': out, 'next': 'run ck_city.py on the PC, then import into Unreal' if fin else 'call ue.export again'}
