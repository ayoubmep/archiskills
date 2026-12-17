# CityKit - shared helpers (pure Python, IronPython 2.7 + CPython 3 compatible, ASCII only)
import os
import sys
import json
import time
import math

PY3 = sys.version_info[0] >= 3
ROOT = os.path.join(os.path.expanduser('~'), 'CityKit')


def home():
    return ROOT


def ensure_dir(path):
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def jload(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, 'r') as f:
        txt = f.read()
    if not txt.strip():
        return default
    return loads(txt)


def _ascii_ok(s):
    try:
        s.encode('ascii')
        return True
    except Exception:
        return False


def san(obj):
    """Make every string ASCII (IronPython's json encoder breaks on non-ASCII text)."""
    if isinstance(obj, dict):
        return dict((san(k), san(v)) for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return [san(v) for v in obj]
    if isinstance(obj, str) or (not PY3 and isinstance(obj, basestring)):  # noqa: F821
        return obj if _ascii_ok(obj) else asciiize(obj)
    return obj


def loads(txt):
    """json.loads that survives non-ASCII text on IronPython."""
    try:
        return json.loads(txt)
    except Exception:
        clean = ''.join(c if ord(c) < 128 else '?' for c in txt)
        return json.loads(clean)


def jsave(path, obj):
    ensure_dir(os.path.dirname(path))
    tmp = path + '.tmp'
    try:
        txt = json.dumps(obj, separators=(',', ':'))
    except Exception:
        txt = json.dumps(san(obj), separators=(',', ':'))
    with open(tmp, 'w') as f:
        f.write(txt)
    if os.path.exists(path):
        os.remove(path)
    os.rename(tmp, path)


def r2(v, nd=2):
    return round(float(v), nd)


def clamp(v, a, b):
    return a if v < a else (b if v > b else v)


def hseed(*parts):
    """Deterministic 32-bit FNV-1a hash (identical in IronPython and CPython)."""
    h = 2166136261
    for p in parts:
        for c in str(p):
            h ^= ord(c) & 0xff
            h = (h * 16777619) & 0xffffffff
        h ^= 0x2c
        h = (h * 16777619) & 0xffffffff
    return h


class Rng(object):
    """Tiny xorshift32 PRNG - same sequence on every Python engine."""

    def __init__(self, seed):
        s = int(seed) & 0xffffffff
        self.s = s if s else 0x9E3779B9
        for _ in range(3):
            self.u32()

    def u32(self):
        x = self.s
        x ^= (x << 13) & 0xffffffff
        x ^= (x >> 17)
        x ^= (x << 5) & 0xffffffff
        self.s = x & 0xffffffff
        return self.s

    def random(self):
        return self.u32() / 4294967296.0

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def randint(self, a, b):
        v = a + int(self.random() * (b - a + 1))
        return b if v > b else v

    def chance(self, p):
        return self.random() < p

    def choice(self, seq):
        return seq[int(self.random() * len(seq)) % len(seq)]

    def weighted(self, weights):
        """weights: dict key->weight or list of (key, weight)."""
        items = list(weights.items()) if isinstance(weights, dict) else list(weights)
        items.sort(key=lambda kv: str(kv[0]))
        total = float(sum(max(0.0, float(w)) for _, w in items))
        if total <= 0:
            return items[0][0]
        r = self.random() * total
        acc = 0.0
        for k, w in items:
            acc += max(0.0, float(w))
            if r <= acc:
                return k
        return items[-1][0]

    def gauss(self, mu=0.0, sigma=1.0):
        u1 = max(1e-12, self.random())
        u2 = self.random()
        return mu + sigma * math.sqrt(-2.0 * math.log(u1)) * math.cos(2 * math.pi * u2)


class Budget(object):
    def __init__(self, seconds):
        self.t0 = time.time()
        self.sec = float(seconds)

    def used(self):
        return time.time() - self.t0

    def left(self):
        return self.sec - self.used()

    def over(self, frac=1.0):
        return self.used() > self.sec * frac


class CKError(Exception):
    pass


def short_tb(limit=4):
    import traceback
    et, ev, tb = sys.exc_info()
    lines = traceback.format_exception(et, ev, tb)
    txt = ''.join(lines[-(limit + 1):])
    return txt[-1500:]


def tag_filter(d, keys):
    out = {}
    for k in keys:
        v = d.get(k)
        if v is not None:
            out[k] = v
    return out


def to_float(v, default=None):
    if v is None:
        return default
    try:
        s = str(v).strip().lower().replace(',', '.')
        for suf in ('m', 'meters', 'metre', 'metres'):
            if s.endswith(suf):
                s = s[:-len(suf)].strip()
        if ';' in s:
            s = s.split(';')[0]
        return float(s)
    except Exception:
        return default


def asciiize(s):
    """Strip accents and non-ASCII (safe names for Revit elements and logs)."""
    if s is None:
        return ''
    try:
        import unicodedata
        if not PY3 and not isinstance(s, unicode):  # noqa: F821
            s = s.decode('utf-8', 'ignore')
        n = unicodedata.normalize('NFKD', s)
        out = ''.join(c for c in n if ord(c) < 128)
        return out
    except Exception:
        return ''.join(c for c in s if ord(c) < 128)
