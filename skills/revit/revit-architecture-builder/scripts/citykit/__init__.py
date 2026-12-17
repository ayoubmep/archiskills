# CityKit - Revit city modeling toolkit driven by Claude skills.
# Usage inside Revit (any Python exec connector, pyRevit, RevitPythonShell):
#   import sys, os; sys.path.insert(0, os.path.join(os.path.expanduser('~'), 'CityKit'))
#   import citykit as ck; ck = ck.fresh()
#   result = ck.run(doc, 'status')
import os
import sys
import time

VERSION = '1.3.0'
_DIR = os.path.dirname(os.path.abspath(__file__))
_SUBMODS = ['compat', 'geo', 'dem', 'osm', 'palettes', 'plan', 'meshes', 'infra', 'net', 'rvt', 'core', 'proj_ops',
            'site_ops', 'infra_ops', 'struct_ops', 'arch_ops', 'landmark_kit', 'refs_ops', 'street_ops', 'mat_ops', 'render_ops',
            'ue_ops']

OPS = {
    'project': ('proj_ops', 'project'), 'newdoc': ('proj_ops', 'newdoc'), 'status': ('proj_ops', 'status'),
    'clear': ('proj_ops', 'clear'), 'info': ('proj_ops', 'info'), 'help': ('proj_ops', 'help_op'),
    'site.fetch': ('site_ops', 'fetch'), 'site.prepare': ('site_ops', 'prepare'),
    'site.build': ('site_ops', 'build'), 'site.location': ('site_ops', 'location'),
    'site.terrain': ('site_ops', 'terrain'), 'site.landcover': ('site_ops', 'landcover'),
    'site.streets': ('site_ops', 'streets'), 'site.water': ('site_ops', 'water'),
    'site.trees': ('site_ops', 'trees'), 'site.context': ('site_ops', 'context'),
    'site.view': ('site_ops', 'view'), 'site.infra': ('infra_ops', 'build'), 'site.infra_info': ('infra_ops', 'info'),
    'site.infra_fixsub': ('infra_ops', 'fix_subdivisions'), 'site.infra_recut': ('infra_ops', 'recut'),
    'struct.plan': ('struct_ops', 'plan'), 'struct.build': ('struct_ops', 'build'),
    'struct.frame': ('struct_ops', 'frame'), 'struct.redo': ('struct_ops', 'redo'),
    'arch.build': ('arch_ops', 'build'), 'arch.openings': ('arch_ops', 'openings'),
    'arch.roofs': ('arch_ops', 'roofs'), 'arch.details': ('arch_ops', 'details'),
    'arch.landmarks': ('arch_ops', 'landmarks'), 'arch.landmark': ('arch_ops', 'landmark'),
    'arch.facade': ('arch_ops', 'facade'),
    'arch.landmark_spec': ('landmark_kit', 'landmark_spec'), 'arch.landmark_info': ('landmark_kit', 'landmark_info'),
    'arch.landmark_parts': ('landmark_kit', 'landmark_parts'),
    'refs.apply': ('refs_ops', 'apply'), 'refs.status': ('refs_ops', 'status'),
    'mat.palette': ('mat_ops', 'apply_palette'), 'mat.list': ('mat_ops', 'list_palettes'),
    'mat.set': ('mat_ops', 'set_slot'), 'mat.variants': ('mat_ops', 'variants'), 'mat.ground': ('mat_ops', 'ground'),
    'render.sun': ('render_ops', 'sun'), 'render.cameras': ('render_ops', 'cameras'),
    'render.export': ('render_ops', 'export'), 'render.orbit': ('render_ops', 'orbit'),
    'render.settings': ('render_ops', 'settings'), 'render.fbx': ('render_ops', 'fbx'),
    'render.open': ('render_ops', 'open_view'), 'render.look': ('render_ops', 'look'),
    'render.shadows': ('render_ops', 'shadows'),
    'street.life': ('street_ops', 'life'), 'ue.export': ('ue_ops', 'export'),
}


def _mtime():
    m = 0.0
    for f in os.listdir(_DIR):
        if f.endswith('.py'):
            try:
                m = max(m, os.path.getmtime(os.path.join(_DIR, f)))
            except Exception:
                pass
    return m


_LOADED = _mtime()


def _reload(mod):
    try:
        import importlib
        return importlib.reload(mod)
    except Exception:
        return reload(mod)  # noqa: F821  (IronPython / py2 builtin)


def fresh(force=False):
    """Reload CityKit modules if files changed on disk (safe to call at the top of every snippet)."""
    global _LOADED
    if not force and _mtime() <= _LOADED + 0.5:
        return sys.modules[__name__]
    try:
        for name in _SUBMODS:
            full = __name__ + '.' + name
            if full in sys.modules:
                _reload(sys.modules[full])
        pkg = _reload(sys.modules[__name__])
    except Exception:
        # a new version can add names that an older module order cannot reload: start clean instead
        for k in [k for k in list(sys.modules) if k == __name__ or k.startswith(__name__ + '.')]:
            del sys.modules[k]
        import importlib
        pkg = importlib.import_module(__name__)
    pkg._LOADED = pkg._mtime()
    return pkg


def run(doc, op, **kw):
    """Run one CityKit operation. Returns a compact JSON-able dict (never large data)."""
    import importlib
    from .compat import CKError, short_tb
    t0 = time.time()
    nonce = kw.pop('n', None)
    res = {'op': op, 'ok': False}
    if nonce is not None:
        res['n'] = nonce
    try:
        if op not in OPS:
            raise CKError('unknown op "%s". Valid: %s' % (op, ', '.join(sorted(OPS))))
        modname, fname = OPS[op]
        mod = importlib.import_module(__name__ + '.' + modname)
        fn = getattr(mod, fname)
        out = fn(doc, **kw)
        if isinstance(out, dict):
            res.update(out)
        res['ok'] = True
    except CKError as e:
        res['error'] = str(e)
    except Exception:
        res['error'] = short_tb()
    res['s'] = round(time.time() - t0, 1)
    try:
        _log(op, kw, res)
    except Exception:
        pass
    return res


def _log(op, kw, res):
    from .compat import ROOT, ensure_dir
    ensure_dir(ROOT)
    line = '%s %s %s ok=%s s=%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), op,
                                        str(dict((k, v) for k, v in kw.items() if k not in ('code',)))[:200],
                                        res.get('ok'), res.get('s'), (res.get('error') or '')[:300].replace('\n', ' | '))
    with open(os.path.join(ROOT, 'citykit.log'), 'a') as f:
        f.write(line)
