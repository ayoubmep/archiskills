# CityKit - execution context: project files, state, safety guard, materials cache
import os
from .compat import ROOT, jload, jsave, Budget, CKError, ensure_dir
from . import rvt
from .palettes import slot_info


DATA_KEYS = ('fetch', 'tiles', 'osm_try', 'api_tiles', 'prepared')


def projects_dir():
    return ensure_dir(os.path.join(ROOT, 'projects'))


def current_project():
    d = jload(os.path.join(ROOT, 'current.json'), {})
    return d.get('p')


def set_current(p):
    jsave(os.path.join(ROOT, 'current.json'), {'p': p})


class Ctx(object):
    def __init__(self, doc, p=None, budget=38.0, live=True, force=False, need_project=True):
        self.doc = doc
        self.p = p or current_project()
        if need_project and not self.p:
            raise CKError('No CityKit project yet: run op "project" first (p=..., place=... or lat/lon).')
        self.dir = os.path.join(projects_dir(), self.p) if self.p else None
        self.cfg = jload(self.path('project.json'), {}) if self.p else {}
        if need_project and not self.cfg:
            raise CKError('Project "%s" not found in %s' % (self.p, projects_dir()))
        self.state = jload(self.path('state.json'), {}) if self.p else {}
        self.budget = Budget(budget)
        self.live = live
        self.force = force
        self.uidoc = rvt.uidoc_for(doc) if doc is not None else None
        self._cache = {}
        self._mats = {}
        self.notes = []
        try:
            self.detail = max(1, min(5, int(self.cfg.get('detail', 3))))
        except Exception:
            self.detail = 3

    def knobs(self):
        """Detail-level knobs (see plan.DETAIL) for this project."""
        from .plan import detail_knobs
        return detail_knobs(self.detail)

    # ---------------------------------------------------------------- files
    def path(self, name):
        return os.path.join(self.dir, name) if self.dir else None

    def load(self, name, default=None):
        if name not in self._cache:
            self._cache[name] = jload(self.path(name), default)
        return self._cache[name]

    def save(self, name, obj):
        self._cache[name] = obj
        jsave(self.path(name), obj)

    def save_state(self):
        if self.dir:
            jsave(self.path('state.json'), self.state)

    # ---------------------------------------------------------------- safety
    def guard(self):
        doc = self.doc
        if doc is None:
            raise CKError('No active Revit document')
        if doc.IsFamilyDocument:
            raise CKError('Active document is a family. Open the city project (.rvt).')
        cloud = False
        try:
            cloud = doc.IsModelInCloud
        except Exception:
            pass
        if (doc.IsWorkshared or cloud) and not (self.force or self.cfg.get('allow_workshared')):
            raise CKError('Active document "%s" is workshared/cloud - CityKit refuses to build in it. '
                          'Create the city project with op "newdoc" (or pass force=True).' % doc.Title)
        fp = rvt.fingerprint(doc)
        if self.state.get('doc') != fp:
            keep = dict((k, v) for k, v in self.state.items() if k in DATA_KEYS)
            keep['doc'] = fp
            self.state = keep
        return fp

    # ---------------------------------------------------------------- data helpers
    def grid(self):
        if 'grid' not in self._cache:
            from .dem import Grid
            g = self.load('terrain.json')
            if not g:
                raise CKError('No terrain grid: run site.fetch then site.prepare first.')
            self._cache['grid'] = Grid(g)
        return self._cache['grid']

    def site(self):
        s = self.load('site.json')
        if not s:
            raise CKError('No site data: run site.prepare first.')
        return s

    def plan(self):
        p = self.load('plan.json')
        if not p:
            raise CKError('No building plan: run site.prepare (or struct.plan) first.')
        return p

    def style(self):
        from .plan import merged_style
        return merged_style(self.cfg.get('style', 'chefchaouen'), self.cfg.get('style_overrides'))

    # ---------------------------------------------------------------- Revit helpers
    def mat(self, key):
        """ElementId of slot material (created with massing colour if missing). A slot created after a
        palette was applied (or an OSM colour slot) gets its render appearance right away, so it never
        renders as an untextured default."""
        if key in self._mats:
            return self._mats[key]
        name, rgb = slot_info(key)
        existed = rvt.find_material(self.doc, name) is not None
        mid = rvt.material(self.doc, name, rgb)
        self._mats[key] = mid
        if not existed and (key.startswith('osmc_') or self.state.get('palette')):
            self._late_appearance(key)
        return mid

    def _late_appearance(self, key):
        try:
            from .mat_ops import apply_slot, _base_generic, spec_for
            spec = spec_for(key, self.state.get('palette') or self.style().get('palette', 'massing'))
            if spec:
                apply_slot(self.doc, rvt, key, spec, _base_generic(self.doc, rvt))
        except Exception as e:      # needs an open transaction; the next mat.palette fixes it otherwise
            self.notes.append('appearance for %s deferred (%s)' % (key, str(e)[:60]))

    def mats(self, keys):
        return dict((k, self.mat(k)) for k in keys)

    def session(self, name):
        return rvt.Session(self.doc, name, self.live, self.uidoc).start()

    def remember(self, layer, ids):
        lst = self.state.setdefault('ids', {}).setdefault(layer, [])
        for i in ids:
            lst.append(rvt.idv(i) if not isinstance(i, int) else i)

    def cursor(self, key, default=0):
        return self.state.setdefault('cur', {}).get(key, default)

    def set_cursor(self, key, v):
        self.state.setdefault('cur', {})[key] = v

    def done(self, key):
        return key in self.state.setdefault('done', [])

    def mark_done(self, key, flag=True):
        d = self.state.setdefault('done', [])
        if flag and key not in d:
            d.append(key)
        if not flag and key in d:
            d.remove(key)
