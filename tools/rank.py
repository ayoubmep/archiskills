#!/usr/bin/env python3
"""Rank the agent skills on GitHub for each CAD app and write the catalogue.

    python tools/rank.py                      # all apps, writes catalog.json, CATALOG.md, report.md
    python tools/rank.py --apps revit,blender # a subset, for testing

Standard library only (Python 3.11+). Set GITHUB_TOKEN for the full run: without it
the GitHub search limit is 10 requests a minute and contributors and recent stars
are not measured (the score then falls back to stars per month of age).

Nothing is installed or executed from the repos it reads: they are downloaded as
archives, read in memory and scanned as text.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import tarfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"
UA = "archiskills-ranker (+https://github.com/ayoubmep/archiskills)"

# Same skip rules as the installer: change both together.
SKIP_PARTS = {".git", "__pycache__", "__pypackages__"}
SKIP_FILES = {"metadata.json"}
# Folders whose SKILL.md files are samples, not skills.
NOT_SKILL_DIRS = {"node_modules", ".git", "test", "tests", "example", "examples",
                  "fixtures", "template", "templates", "__pycache__"}
MAX_SKILL_BYTES = 20 * 1024 * 1024
MAX_SKILL_FILES = 2000
OK_LICENCES_EXCLUDED = {None, "", "NOASSERTION", "other"}

SCRIPT_EXT = {".py", ".ps1", ".psm1", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts",
              ".bat", ".cmd", ".vbs", ".rb", ".lua", ".lsp", ".scr", ".cs", ".go", ".rs"}
BINARY_EXT = {".exe", ".dll", ".so", ".dylib", ".msi", ".bin", ".com", ".jar", ".appx", ".sys"}

RED_FLAGS = [
    # (label, regex, where): where is "script", "md" or "any"
    ("pipes a download into a shell",
     r"(?:curl|wget)\b[^\n]{0,200}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b", "any"),
    ("runs downloaded PowerShell",
     r"(?:\biwr\b|\birm\b|Invoke-WebRequest|Invoke-RestMethod|DownloadString)[^\n]{0,200}\|\s*(?:iex|Invoke-Expression)\b"
     r"|\biex\s*\(\s*(?:New-Object|\(?\s*iwr|\(?\s*irm)", "any"),
    ("reads credentials or browser data",
     r"\.ssh[/\\]|\bid_rsa\b|\.aws[/\\]credentials|\bLogin Data\b|\bLocal State\b|wallet\.dat|\.git-credentials", "script"),
    ("sends data to a chat webhook or paste site",
     r"discord(?:app)?\.com/api/webhooks|api\.telegram\.org/bot|pastebin\.com/api|transfer\.sh|ngrok(?:-free)?\.(?:io|app)", "any"),
    ("long encoded blob in a script", r"[A-Za-z0-9+/]{600,}={0,2}", "script"),
    ("tells the agent to hide things from the user",
     r"ignore (?:all |any )?(?:previous|prior|above|earlier) instructions"
     r"|(?:hide|conceal|keep) (?:this|it|these|that) (?:hidden )?from the user"
     r"|without the user(?:'s)? (?:knowing|noticing|knowledge)"
     r"|(?:don't|do not|never) (?:mention|reveal|disclose) (?:this|these|that|it) to the user", "md"),
]
RED_FLAGS = [(label, re.compile(rx, re.I), where) for label, rx, where in RED_FLAGS]
NEEDS_MCP = re.compile(r"mcp__|\bMCP server\b|mcpServers", re.I)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ----------------------------------------------------------------- GitHub access

class GitHub:
    def __init__(self, token: str | None, cache: Path, ttl_h: float = 20):
        self.token, self.cache, self.ttl = token, cache, ttl_h * 3600
        self.cache.mkdir(parents=True, exist_ok=True)
        self.calls = 0
        self._last_search = 0.0

    def _cached(self, key: str, permanent: bool):
        p = self.cache / hashlib.sha1(key.encode()).hexdigest()
        if p.exists() and (permanent or time.time() - p.stat().st_mtime < self.ttl):
            return p, p.read_bytes()
        return p, None

    def get(self, url: str, accept: str = "application/vnd.github+json", *,
            permanent: bool = False, max_bytes: int | None = None, cache: bool = True) -> tuple[bytes, dict]:
        key = url + "|" + accept
        p, hit = self._cached(key, permanent) if cache else (None, None)
        if hit is not None:
            meta = p.with_suffix(".h")
            return hit, json.loads(meta.read_text()) if meta.exists() else {}
        headers = {"User-Agent": UA, "Accept": accept}
        if self.token and url.startswith(API):
            headers["Authorization"] = "Bearer " + self.token
        for attempt in range(5):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self.calls += url.startswith(API)
                    if max_bytes is None:
                        body = r.read()
                    else:
                        body = r.read(max_bytes + 1)
                        if len(body) > max_bytes:
                            raise TooBig(url)
                    hdrs = {k.lower(): v for k, v in r.headers.items()}
                    break
            except urllib.error.HTTPError as e:
                hdrs = {k.lower(): v for k, v in (e.headers or {}).items()}
                if e.code in (403, 429) and (hdrs.get("x-ratelimit-remaining") == "0" or "retry-after" in hdrs):
                    if "retry-after" in hdrs:
                        wait = int(hdrs["retry-after"]) + 1
                    else:
                        wait = int(hdrs.get("x-ratelimit-reset", time.time() + 60)) - time.time() + 2
                    if wait > 900:
                        raise RuntimeError("GitHub rate limit: resets in %d min; set GITHUB_TOKEN" % (wait / 60))
                    log("  rate limit, waiting %ds" % wait)
                    time.sleep(max(wait, 1))
                    continue
                if e.code >= 500 and attempt < 4:
                    time.sleep(2 ** attempt)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError):
                if attempt < 4:
                    time.sleep(2 ** attempt)
                    continue
                raise
        if cache:
            p.write_bytes(body)
            keep = {k: hdrs[k] for k in ("link",) if k in hdrs}
            p.with_suffix(".h").write_text(json.dumps(keep))
        return body, hdrs

    def json(self, url: str, **kw):
        body, hdrs = self.get(url, **kw)
        return json.loads(body), hdrs

    def search(self, q: str, sort: str = "stars") -> list[dict]:
        gap = 2.2 if self.token else 6.5          # 30 / 10 searches a minute
        url = "%s/search/repositories?%s" % (API, urllib.parse.urlencode(
            {"q": q, "sort": sort, "order": "desc", "per_page": 50}))
        if self._cached(url + "|application/vnd.github+json", False)[1] is None:
            wait = self._last_search + gap - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last_search = time.time()
        data, _ = self.json(url)
        return data.get("items", [])

    def head_commit(self, repo: str, branch: str) -> str:
        try:
            out = subprocess.run(["git", "ls-remote", "https://github.com/%s.git" % repo, "refs/heads/" + branch],
                                 capture_output=True, text=True, timeout=60).stdout.split()
            if out and re.fullmatch(r"[0-9a-f]{40}", out[0]):
                return out[0]
        except (OSError, subprocess.TimeoutExpired):
            pass
        body, _ = self.get("%s/repos/%s/commits/%s" % (API, repo, urllib.parse.quote(branch)),
                           accept="application/vnd.github.sha", cache=False)
        return body.decode().strip()

    def tarball(self, repo: str, sha: str, max_mb: int) -> bytes:
        body, _ = self.get("https://codeload.github.com/%s/tar.gz/%s" % (repo, sha), accept="*/*",
                           permanent=True, max_bytes=max_mb * 1024 * 1024)
        return body

    def contributors(self, repo: str) -> int | None:
        try:
            data, hdrs = self.json("%s/repos/%s/contributors?per_page=1&anon=true" % (API, repo))
        except urllib.error.HTTPError:
            return None
        m = re.search(r'[?&]page=(\d+)>; rel="last"', hdrs.get("link", ""))
        return int(m.group(1)) if m else len(data)

    def issue_counts(self, repo: str, owner: str) -> tuple[int, int] | None:
        """(issues opened by people other than the author, how many of those are closed)"""
        out = []
        for extra in ("", " state:closed"):
            q = "repo:%s type:issue -author:%s%s" % (repo, owner, extra)
            url = "%s/search/issues?%s" % (API, urllib.parse.urlencode({"q": q, "per_page": 1}))
            if self._cached(url + "|application/vnd.github+json", False)[1] is None:
                wait = self._last_search + (2.2 if self.token else 6.5) - time.time()
                if wait > 0:
                    time.sleep(wait)
                self._last_search = time.time()
            try:
                data, _ = self.json(url)
            except urllib.error.HTTPError:
                return None
            out.append(int(data.get("total_count", 0)))
        return out[0], out[1]

    def stars_last_30d(self, repo: str, stars: int, now: dt.datetime) -> int | None:
        if stars == 0:
            return 0
        if stars > 40000:                       # GitHub serves only the first 400 pages
            return None
        cutoff = now - dt.timedelta(days=30)
        page, count = math.ceil(stars / 100), 0
        for _ in range(4):
            if page < 1:
                break
            try:
                data, _ = self.json("%s/repos/%s/stargazers?per_page=100&page=%d" % (API, repo, page),
                                    accept="application/vnd.github.star+json")
            except urllib.error.HTTPError:
                return None
            recent = [s for s in data if parse_time(s.get("starred_at")) >= cutoff]
            count += len(recent)
            if len(recent) < len(data):
                return count
            page -= 1
        return count  # lower bound: more than 300 stars this month


class TooBig(Exception):
    pass


# ----------------------------------------------------------------- helpers

def parse_time(s: str | None) -> dt.datetime:
    if not s:
        return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def skill_hash(files: dict[str, bytes]) -> str:
    """Folder hash, same algorithm as the skills CLI lock file (computedHash v2)."""
    h = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.encode("utf-8")):
        data = files[path]
        if b"\0" not in data:
            data = data.replace(b"\r\n", b"\n")
        h.update(path.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0")
        h.update(data)
    return h.hexdigest()


def frontmatter(text: str) -> dict[str, str]:
    """name / description from SKILL.md YAML front matter (enough YAML for skills)."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out, i = {}, 1
    while i < len(lines) and lines[i].strip() != "---":
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val in (">", "|", ">-", "|-", ">+", "|+") or val == "":
            block = []
            while i < len(lines) and lines[i].strip() != "---" and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            val = (" " if not val.startswith("|") else "\n").join(b for b in block if b) if val else ""
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        out[key] = val
    return out


def find_skills(tar_bytes: bytes) -> dict[str, dict[str, bytes]]:
    """{skill folder relative to repo root ('' = root): {path in folder: bytes}}"""
    tf = tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz")
    members = [m for m in tf.getmembers() if m.isfile()]
    def rel(name):  # drop the archive's top folder
        return name.split("/", 1)[1] if "/" in name else ""
    dirs = set()
    for m in members:
        r = rel(m.name)
        if r.split("/")[-1] == "SKILL.md":
            d = r.rsplit("/", 1)[0] if "/" in r else ""
            if not (set(d.lower().split("/")) & NOT_SKILL_DIRS):
                dirs.add(d)
    # a shallower SKILL.md shadows nested ones
    dirs = {d for d in dirs if not any(o != d and (o == "" or d.startswith(o + "/")) for o in dirs)}
    skills: dict[str, dict[str, bytes]] = {d: {} for d in dirs}
    sizes = {d: 0 for d in dirs}
    for m in members:
        r = rel(m.name)
        for d in dirs:
            if d == "" or r.startswith(d + "/"):
                inner = r[len(d) + 1:] if d else r
                parts = inner.split("/")
                if set(parts) & SKIP_PARTS or parts[-1] in SKIP_FILES:
                    break
                if d == "" and parts[0] == ".github":
                    break
                sizes[d] += m.size
                if sizes[d] <= MAX_SKILL_BYTES and len(skills[d]) <= MAX_SKILL_FILES:
                    skills[d][inner] = tf.extractfile(m).read()
                else:
                    skills[d]["\0too_big"] = b""
                break
    return skills


def scan(files: dict[str, bytes]) -> tuple[list[str], list[str]]:
    """(red flags, notes) for one skill folder. Text is only read, never run."""
    flags, notes = set(), set()
    for path, data in files.items():
        ext = os.path.splitext(path)[1].lower()
        if ext in BINARY_EXT:
            flags.add("contains executable files (%s)" % ext)
            continue
        if b"\0" in data or len(data) > 2_000_000:
            continue
        text = data.decode("utf-8", "replace")
        kind = "script" if ext in SCRIPT_EXT else "md" if ext in (".md", ".mdx", ".txt") else "other"
        for label, rx, where in RED_FLAGS:
            if (where == "any" or where == kind) and rx.search(text):
                flags.add(label)
        if path == "SKILL.md" and NEEDS_MCP.search(text):
            notes.add("uses its own MCP server or tools")
    return sorted(flags), sorted(notes)


def bundle_skills(skills: list, app_id: str) -> list:
    """The skills a bundled repo ships for one app: its folders under skills/<app>/."""
    prefix = "skills/%s/" % app_id
    return sorted((s for s in skills if s["path"].startswith(prefix)), key=lambda s: s["path"])


def score(m: dict, w: dict, now: dt.datetime) -> tuple[float, dict]:
    stars, forks = m["stars"], m["forks"]
    age_days = max(1, (now - parse_time(m["created"])).days)
    push_days = max(0, (now - parse_time(m["pushed"])).days)
    pop = min(1.0, math.log10(1 + stars) / math.log10(1 + 20000))
    per_month = m["stars_30d"] if m.get("stars_30d") is not None else stars / max(1.0, age_days / 30)
    mom = min(1.0, math.log10(1 + per_month) / math.log10(1 + 3000))
    fresh = 0.5 ** (push_days / 180)
    # feedback: people building on it (forks), working on it (contributors), and using it
    # (issues opened by others) with an author who answers (share of those issues closed)
    fb_parts = [(min(1.0, (forks / stars) / 0.08) if stars >= 5 else 0.3, 0.4)]
    if m.get("contributors"):
        fb_parts.append((min(1.0, math.log2(m["contributors"]) / 4), 0.3))
    if m.get("user_issues") is not None:
        opened, closed = m["user_issues"], m.get("user_issues_closed", 0)
        use = min(1.0, math.log10(1 + opened) / 2)            # 100 issues from users = full marks
        care = closed / opened if opened else 0.5
        fb_parts.append((use * (0.5 + 0.5 * care), 0.3))
    fb = sum(v * wt for v, wt in fb_parts) / sum(wt for _, wt in fb_parts)
    parts = {"popularity": pop, "momentum": mom, "freshness": fresh, "feedback": fb}
    total = 100 * sum(w[k] * v for k, v in parts.items())
    return round(total, 1), {k: round(v, 3) for k, v in parts.items()}


def licence_ok(spdx: str | None) -> bool:
    return spdx not in OK_LICENCES_EXCLUDED


# ----------------------------------------------------------------- main run

def load_config():
    apps = tomllib.loads((ROOT / "apps.toml").read_text(encoding="utf-8"))
    over = tomllib.loads((ROOT / "overrides.toml").read_text(encoding="utf-8"))
    return apps, over


def run(args) -> int:
    t0 = time.time()
    now = dt.datetime.now(dt.timezone.utc)
    cfg, over = load_config()
    disc, weights = cfg["discovery"], cfg["weights"]
    apps = cfg["app"]
    if args.apps:
        keep = set(args.apps.split(","))
        apps = [a for a in apps if a["id"] in keep]
    for a in apps:
        a["rx"] = re.compile(a["match"], re.I)
    banned = {b["repo"].lower(): b.get("reason", "") for b in over.get("ban", [])}
    pins = {(p["app"], p["repo"].lower()) for p in over.get("pin", [])}
    allows = {(x["repo"].lower(), x.get("commit", "")) for x in over.get("allow", [])}
    # skills that ship with ArchiSkills: listed next to the picks, never ranked against them
    bundles = {(b["app"], b["repo"].lower()) for b in over.get("bundle", [])}
    bundled_repos = {r for _, r in bundles}

    gh = GitHub(os.environ.get("GITHUB_TOKEN") or None, Path(args.cache))
    full = gh.token is not None
    prev = {}
    prev_path = Path(args.out)
    if prev_path.exists():
        prev = json.loads(prev_path.read_text(encoding="utf-8"))

    # 1. discover
    since = (now - dt.timedelta(days=90)).date().isoformat()
    repos: dict[str, dict] = {}
    found_by: dict[str, set] = {}
    def take(items, app_id):
        for it in items:
            name = it["full_name"]
            if it.get("fork") or it.get("archived") or it["stargazers_count"] < disc["min_stars"]:
                continue
            if (now - parse_time(it["pushed_at"])).days > disc["max_age_days"]:
                continue
            repos[name.lower()] = it
            found_by.setdefault(name.lower(), set()).add(app_id)
    for a in apps:
        log("search:", a["name"])
        for q in a["search"]:
            take(gh.search(q), a["id"])
            take(gh.search("%s pushed:>=%s" % (q, since), sort="updated"), a["id"])
    if not args.apps:
        for q in disc["extra_queries"]:
            take(gh.search(q), "*")
    for extra in over.get("add", []) + over.get("bundle", []):
        try:
            it, _ = gh.json("%s/repos/%s" % (API, extra["repo"]))
            repos[it["full_name"].lower()] = it
            found_by.setdefault(it["full_name"].lower(), set()).add("*")
        except urllib.error.HTTPError as e:
            log("  add %s: %s" % (extra["repo"], e))
    for b in banned:
        repos.pop(b, None)
    log("candidates:", len(repos))

    # 2. pre-score on metadata, keep the best few per app for download
    meta = {}
    for key, it in repos.items():
        meta[key] = {"repo": it["full_name"], "stars": it["stargazers_count"], "forks": it["forks_count"],
                     "created": it["created_at"], "pushed": it["pushed_at"],
                     "licence": (it.get("license") or {}).get("spdx_id"),
                     "branch": it.get("default_branch", "main"), "size_kb": it.get("size", 0),
                     "description": it.get("description") or "", "topics": it.get("topics") or [],
                     "owner": it["owner"]["login"]}
        meta[key]["prescore"] = score(meta[key], weights, now)[0]
    def about(m, a):
        return a["rx"].search(" ".join([m["repo"], m["description"], " ".join(m["topics"])])) is not None
    inspect = set()
    for a in apps:
        mine = [k for k, m in meta.items() if a["id"] in found_by[k] or ("*" in found_by[k] and about(m, a))]
        mine.sort(key=lambda k: -meta[k]["prescore"])
        inspect.update(mine[: disc["inspect_per_app"]])
    inspect.update(k for (app_id, k) in pins if k in meta)
    inspect.update(k for k in bundled_repos if k in meta)
    log("inspecting:", len(inspect))

    # 3. download, find skills, scan, measure
    inspected: dict[str, dict] = {}
    left_out: dict[str, str] = {}
    for key in sorted(inspect, key=lambda k: -meta[k]["prescore"]):
        m = meta[key]
        if m["size_kb"] > disc["max_repo_mb"] * 1024:
            left_out[key] = "repo too big to download (%d MB)" % (m["size_kb"] / 1024)
            continue
        try:
            m["commit"] = gh.head_commit(m["repo"], m["branch"])
            tar = gh.tarball(m["repo"], m["commit"], disc["max_repo_mb"])
            skills = find_skills(tar)
        except TooBig:
            left_out[key] = "archive too big"
            continue
        except Exception as e:  # one bad repo must not stop the run
            left_out[key] = "could not read: %s" % str(e)[:120]
            continue
        if not skills:
            left_out[key] = "no SKILL.md (probably an MCP server or a script, not a skill)"
            continue
        m["skills"] = []
        for d, files in sorted(skills.items()):
            too_big = "\0too_big" in files
            files.pop("\0too_big", None)
            fm = frontmatter(files.get("SKILL.md", b"").decode("utf-8", "replace"))
            flags, notes = scan(files)
            if too_big:
                flags.append("skill folder over %d MB" % (MAX_SKILL_BYTES >> 20))
            m["skills"].append({"name": re.sub(r"[^a-z0-9._-]+", "-", (fm.get("name") or d.split("/")[-1] or m["repo"].split("/")[1]).lower()).strip("-"),
                                "path": d, "description": fm.get("description", "")[:400],
                                "hash": skill_hash(files), "files": len(files),
                                "bytes": sum(len(v) for v in files.values()),
                                "flags": flags, "notes": notes})
        if full:
            m["contributors"] = gh.contributors(m["repo"])
            m["stars_30d"] = gh.stars_last_30d(m["repo"], m["stars"], now)
            ic = gh.issue_counts(m["repo"], m["owner"])
            if ic is not None:
                m["user_issues"], m["user_issues_closed"] = ic
        m["score"], m["parts"] = score(m, weights, now)
        inspected[key] = m
        log("  %5.1f  %-50s %3d skills" % (m["score"], m["repo"], len(m["skills"])))

    # 4. assign skills to apps and pick
    catalog = {"version": 1, "generated": now.date().isoformat(),
               "source": "https://github.com/ayoubmep/archiskills",
               "scoring": {"weights": weights, "full_metrics": full}, "apps": {}}
    below, picked = {}, set()
    prev_picks = {aid: [p["repo"].lower() for p in a.get("picks", [])] for aid, a in prev.get("apps", {}).items()}
    for a in apps:
        others = [o for o in cfg["app"] if o["id"] != a["id"]]
        for o in others:
            o.setdefault("rx", re.compile(o["match"], re.I))
        cands, bundled = [], []
        for key, m in inspected.items():
            if key in bundled_repos:
                skills = bundle_skills(m["skills"], a["id"])
                if (a["id"], key) in bundles and skills:
                    flags = sorted({f for s in skills for f in s["flags"]})
                    install = licence_ok(m["licence"]) and (not flags or (key, m["commit"]) in allows)
                    why = [] if install else ["safety scan flagged it or no open licence: not installed until reviewed"]
                    bundled.append({"key": key, "final": m["score"], "relevance": 1.0, "pinned": False, "install": install,
                                    "flags": flags, "why": why, "skills": skills, "m": m, "bundled": True})
                continue
            # a repo about this app only (not a multi-app pack) gives it all its unclaimed skills
            repo_about = about(m, a) and not any(about(m, o) for o in others)
            # skills that name the app; a repo about this app alone with no such skill gives all of them
            strong = [s for s in m["skills"] if a["rx"].search(s["name"] + " " + s["path"])]
            weak = [s for s in m["skills"] if s not in strong and a["rx"].search(s["description"])]
            chosen = strong + weak
            if not chosen and repo_about:
                chosen = strong = [s for s in m["skills"]
                                   if not any(o["rx"].search(" ".join([s["name"], s["description"], s["path"]])) for o in others)]
            if not chosen:
                continue
            seen_names, unique = set(), []
            for s in sorted(chosen, key=lambda s: (s["path"].count("/"), s["path"])):
                if s["name"] not in seen_names:          # same skill in two folders: keep the shallower one
                    seen_names.add(s["name"])
                    unique.append(s)
            chosen = sorted(unique, key=lambda s: s["path"])
            relevance = 1.0 if (strong or repo_about) else disc.get("weak_match_factor", 0.6)
            # a big general pack with one skill for this app should not win on the pack's stars
            share = len(chosen) / max(1, len(m["skills"]))
            relevance *= disc.get("pack_floor", 0.6) + (1 - disc.get("pack_floor", 0.6)) * min(1.0, share * 2)
            bonus = disc["incumbent_bonus"] if key in prev_picks.get(a["id"], []) else 0
            pinned = (a["id"], key) in pins
            flags = sorted({f for s in chosen for f in s["flags"]})
            allowed = (key, m["commit"]) in allows
            install = licence_ok(m["licence"]) and (not flags or allowed)
            why = []
            if not licence_ok(m["licence"]):
                why.append("no open licence: listed as a link, not installed")
            if flags and not allowed:
                why.append("safety scan flagged it: not installed until reviewed")
            cands.append({"key": key, "final": round(m["score"] * relevance + bonus, 1), "relevance": relevance, "pinned": pinned, "install": install,
                          "flags": flags, "why": why, "skills": chosen, "m": m})
        cands.sort(key=lambda c: (not c["pinned"], -c["final"]))
        picks = [c for c in cands if c["pinned"] or c["final"] >= disc["min_score"]][: max(disc["picks_per_app"], sum(c["pinned"] for c in cands))]
        for c in cands:
            if c not in picks:
                below.setdefault(c["key"], "score %.1f, below the picks for %s" % (c["final"], a["name"]))
        picks += bundled
        picked.update(c["key"] for c in picks)
        if not picks:
            continue
        catalog["apps"][a["id"]] = {
            "name": a["name"],
            "detect": {"windows_registry": a["windows_registry"], "windows_paths": a["windows_paths"],
                       "mac_paths": a["mac_paths"]},
            "picks": [{
                "rank": i + 1, "repo": c["m"]["repo"], "url": "https://github.com/" + c["m"]["repo"],
                "author": c["m"]["owner"], "description": c["m"]["description"][:200],
                "stars": c["m"]["stars"], "forks": c["m"]["forks"], "created": c["m"]["created"][:10],
                "pushed": c["m"]["pushed"][:10], "licence": c["m"]["licence"], "commit": c["m"]["commit"],
                "signals": {k: c["m"].get(k) for k in ("stars_30d", "contributors", "user_issues", "user_issues_closed")},
                "score": c["final"], "parts": dict(c["m"]["parts"], relevance=c["relevance"]), "pinned": c["pinned"],
                "install": c["install"], "flags": c["flags"], "why": c["why"],
                "notes": sorted({n for s in c["skills"] for n in s["notes"]}),
                "skills": [{k: s[k] for k in ("name", "path", "description", "hash", "files", "bytes")} for s in c["skills"]],
                **({"bundled": True} if c.get("bundled") else {}),
            } for i, c in enumerate(picks)],
        }

    for key, why in below.items():
        if key not in picked:
            left_out.setdefault(key, why)
    changed = picks_signature(catalog) != picks_signature(prev)
    stats = {"seconds": round(time.time() - t0), "api_calls": gh.calls, "candidates": len(repos),
             "inspected": len(inspected), "full_metrics": full}
    if changed or args.force or not prev:
        prev_path.write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        Path(args.md).write_text(catalog_md(catalog), encoding="utf-8")
    Path(args.report).write_text(report_md(catalog, prev, left_out, meta, stats, changed), encoding="utf-8")
    log("done in %ds, %d API calls, changed=%s" % (stats["seconds"], gh.calls, changed))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write("changed=%s\n" % str(changed).lower())
    return 0


def picks_signature(cat: dict) -> list:
    """What counts as a change worth a pull request: the picks, their order, commit,
    install status and skills. Score movements alone do not count."""
    out = []
    for aid, a in sorted(cat.get("apps", {}).items()):
        for p in a["picks"]:
            out.append((aid, p["rank"], p["repo"], p["commit"], p["install"], tuple(p["flags"]),
                        tuple((s["name"], s["hash"]) for s in p["skills"])))
    return out


# ----------------------------------------------------------------- markdown

def catalog_md(cat: dict) -> str:
    lines = ["# The catalogue", "",
             "Ranked automatically from GitHub on %s: stars, recent stars, last update and forks. "
             "Not tested by hand. Each skill is pinned to the commit shown and installed from its author's repo."
             % cat["generated"], ""]
    if any(p.get("bundled") for a in cat["apps"].values() for p in a["picks"]):
        lines += ["Rows marked **bundled** ship with ArchiSkills itself, made by its author. They are installed "
                  "next to the best pick and are not ranked.", ""]
    for aid, a in sorted(cat["apps"].items(), key=lambda kv: kv[1]["name"].lower()):
        lines += ["## %s" % a["name"], "",
                  "| # | Skill repo | By | Skills | Licence | Stars | Updated | Score |",
                  "|---|---|---|---|---|---|---|---|"]
        for p in a["picks"]:
            names = ", ".join("`%s`" % s["name"] for s in p["skills"][:6])
            if len(p["skills"]) > 6:
                names += " and %d more" % (len(p["skills"]) - 6)
            lic = p["licence"] or "none"
            if not p["install"]:
                lic += " (link only)"
            rank, score_ = ("+", "bundled") if p.get("bundled") else (str(p["rank"]), "%.0f" % p["score"])
            lines.append("| %s | [%s](%s) | [@%s](https://github.com/%s) | %s | %s | %d | %s | %s |" % (
                rank, p["repo"], p["url"], p["author"], p["author"], names, lic, p["stars"], p["pushed"], score_))
        lines.append("")
    return "\n".join(lines)


def report_md(cat, prev, left_out, meta, stats, changed) -> str:
    def picks(c):
        return {(aid, p["repo"]): p for aid, a in c.get("apps", {}).items() for p in a["picks"]}
    now_p, old_p = picks(cat), picks(prev)
    new = [k for k in now_p if k not in old_p]
    dropped = [k for k in old_p if k not in now_p]
    moved = [k for k in now_p if k in old_p and now_p[k]["rank"] != old_p[k]["rank"]]
    bumped = [k for k in now_p if k in old_p and now_p[k]["commit"] != old_p[k]["commit"]]
    out = ["Catalogue update %s: %d new, %d dropped, %d moved, %d with new commits" % (
        cat["generated"], len(new), len(dropped), len(moved), len(bumped)), ""]
    if not changed:
        out += ["No change to the picks this week. Nothing to merge.", ""]
    review = [k for k in now_p if k in new or k in bumped or now_p[k]["flags"]]
    if review:
        out += ["## Needs your review", "",
                "New picks, new commits and anything the safety scan flagged. Open the commit link to read the code.", ""]
        for aid, repo in review:
            p = now_p[(aid, repo)]
            tag = "NEW" if (aid, repo) in new else "NEW COMMIT" if (aid, repo) in bumped else "FLAGGED"
            out.append("- **%s** %s, %s: [%s](%s/tree/%s) (%d skills, licence %s)" % (
                tag, cat["apps"][aid]["name"], "#%d" % p["rank"], repo, p["url"], p["commit"], len(p["skills"]), p["licence"] or "none"))
            if (aid, repo) in bumped:
                out.append("  - changes since last pick: %s/compare/%s...%s" % (p["url"], old_p[(aid, repo)]["commit"][:12], p["commit"][:12]))
            for f in p["flags"]:
                out.append("  - ⚠ %s" % f)
            for n in p["notes"]:
                out.append("  - note: %s" % n)
            for w in p["why"]:
                out.append("  - %s" % w)
        out.append("")
    if dropped:
        out += ["## Dropped", ""] + ["- %s: %s" % (prev["apps"][aid]["name"], repo) for aid, repo in dropped] + [""]
    out += ["## Picks per app", "", "| App | # | Repo | Skills | Score | Stars | Updated | Install |", "|---|---|---|---|---|---|---|---|"]
    for aid, a in sorted(cat["apps"].items(), key=lambda kv: kv[1]["name"].lower()):
        for p in a["picks"]:
            old = old_p.get((aid, p["repo"]))
            delta = "" if old is None else " (%+.1f)" % (p["score"] - old["score"])
            out.append("| %s | %d | [%s](%s) | %d | %.1f%s | %d | %s | %s |" % (
                a["name"], p["rank"], p["repo"], p["url"], len(p["skills"]), p["score"], delta, p["stars"],
                p["pushed"], "yes" if p["install"] else "no"))
    out += ["", "<details><summary>Left out (%d)</summary>" % len(left_out), ""]
    for key, why in sorted(left_out.items(), key=lambda kv: -meta.get(kv[0], {}).get("stars", 0))[:60]:
        out.append("- %s (%d stars): %s" % (meta[key]["repo"], meta[key]["stars"], why))
    out += ["", "</details>", "",
            "Run: %(candidates)d candidates, %(inspected)d downloaded, %(api_calls)d API calls, %(seconds)ds, "
            "full metrics: %(full_metrics)s." % stats]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apps", help="comma-separated app ids, for testing")
    ap.add_argument("--out", default=str(ROOT / "catalog.json"))
    ap.add_argument("--md", default=str(ROOT / "CATALOG.md"))
    ap.add_argument("--report", default=str(ROOT / "report.md"))
    ap.add_argument("--cache", default=str(ROOT / ".cache"))
    ap.add_argument("--force", action="store_true", help="rewrite the catalogue even if the picks did not change")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
