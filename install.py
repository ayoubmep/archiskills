#!/usr/bin/env python3
"""ArchiSkills installer for macOS and Linux (Windows: install.ps1).

Finds the CAD/BIM apps and AI agents on this computer, shows the skills from this
week's catalogue, asks first, then installs each skill from its author's GitHub repo
at the pinned commit after checking its fingerprint.

    python3 install.py [--all] [--update] [--uninstall] [--list] [--yes] [--dry-run]
                       [--apps blender,rhino] [--agents claude-code] [--catalog URL|PATH]
"""
import argparse
import glob
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import urllib.request

CATALOG = "https://raw.githubusercontent.com/ayoubmep/archiskills/main/catalog.json"
HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".archiskills")
MANIFEST = os.path.join(STATE, "installed.json")
SKIP_PARTS = {".git", "__pycache__", "__pypackages__"}   # same rules as tools/rank.py
SKIP_FILES = {"metadata.json"}
UA = {"User-Agent": "archiskills-installer"}

MAC = sys.platform == "darwin"
SUPPORT = os.path.join(HOME, "Library", "Application Support") if MAC else os.path.join(HOME, ".config")
AGENTS = [
    ("claude-code", "Claude Code", HOME + "/.claude", [HOME + "/.claude/skills"]),
    ("cherry", "Cherry Studio", SUPPORT + "/CherryStudio",
     [SUPPORT + "/CherryStudio/Data/Skills", SUPPORT + "/CherryStudio/Data/Agents/.claude/skills"]),
    ("codex", "Codex", HOME + "/.codex", [HOME + "/.agents/skills"]),
    ("cursor", "Cursor", HOME + "/.cursor", [HOME + "/.cursor/skills"]),
    ("gemini-cli", "Gemini CLI", HOME + "/.gemini", [HOME + "/.gemini/skills"]),
    ("copilot", "GitHub Copilot", HOME + "/.copilot", [HOME + "/.copilot/skills"]),
    ("opencode", "OpenCode", HOME + "/.config/opencode", [HOME + "/.config/opencode/skills"]),
    ("windsurf", "Windsurf", HOME + "/.codeium/windsurf", [HOME + "/.codeium/windsurf/skills"]),
]


def say(t=""):
    print(t, flush=True)


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def skill_hash(files):
    """Same algorithm as the skills CLI lock file (computedHash v2)."""
    h = hashlib.sha256()
    for path in sorted(files, key=lambda p: p.encode("utf-8")):
        data = files[path]
        if b"\0" not in data:
            data = data.replace(b"\r\n", b"\n")
        h.update(path.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0")
        h.update(data)
    return h.hexdigest()


def skill_files(tf, top, path):
    """{relative path: bytes} of one skill folder inside the archive."""
    prefix = top + "/" + path + "/" if path else top + "/"
    out = {}
    for m in tf.getmembers():
        if not m.isfile() or not m.name.startswith(prefix):
            continue
        rel = m.name[len(prefix):]
        parts = rel.split("/")
        if set(parts) & SKIP_PARTS or parts[-1] in SKIP_FILES or (not path and parts[0] == ".github"):
            continue
        if rel.startswith("/") or ".." in parts:
            continue
        out[rel] = tf.extractfile(m).read()
    return out


def read_manifest():
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            return json.load(f).get("installed", [])
    except (OSError, ValueError):
        return []


def write_manifest(items, dry):
    if dry:
        return
    os.makedirs(STATE, exist_ok=True)
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "installed": items}, f, indent=1)


def ask(q, default_yes, args):
    if args.yes or args.dry_run:
        return True
    try:
        a = input(q).strip().lower()
    except EOFError:  # no terminal (an agent's shell): never assume a yes
        print("\nNo terminal to answer from. Run again with --yes to go ahead, or --list to only look.")
        return False
    return (a == "" and default_yes) or a in ("y", "yes", "o", "oui")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", default=CATALOG)
    ap.add_argument("--apps")
    ap.add_argument("--agents")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    old = read_manifest()
    if args.uninstall:
        if not old:
            return say("Nothing installed by ArchiSkills.")
        for e in old:
            say("  " + e["dest"])
        if ask("Remove these %d folders? [y/N] " % len(old), False, args):
            for e in old:
                if not args.dry_run:
                    shutil.rmtree(e["dest"], ignore_errors=True)
            write_manifest([], args.dry_run)
        return

    cat = json.loads(fetch(args.catalog) if re.match(r"https?://", args.catalog) else open(args.catalog, "rb").read())
    say("\nArchiSkills: the best free skills for your CAD and BIM apps")
    say("Catalogue of %s, ranked from GitHub (stars, recent stars, updates, issues).\n" % cat["generated"])
    only = set(args.apps.split(",")) if args.apps else None
    plan = []
    say("Apps on this computer:")
    for aid, app in cat["apps"].items():
        if only and aid not in only:
            continue
        hits = [h for p in app["detect"].get("mac_paths" if MAC else "linux_paths", []) for h in glob.glob(os.path.expanduser(p))]
        if not MAC and not hits:
            hits = [shutil.which(aid)] if shutil.which(aid) else []
        if not hits:
            continue
        say("  %-14s %s" % (app["name"], hits[0]))
        picks = [p for p in app["picks"] if p["install"] and not p.get("bundled")]
        picks = (picks if args.all else picks[:1]) + [p for p in app["picks"] if p["install"] and p.get("bundled")]
        for p in picks:
            plan.append((aid, app["name"], p))
    if not plan:
        return say("  none of the apps in the catalogue were found.")

    agents = [a for a in AGENTS if os.path.isdir(a[2])]
    if any(a[0] == "claude-code" for a in agents):
        agents = [a for a in agents if a[0] != "cursor"]   # Cursor reads ~/.claude/skills too
    if args.agents:
        agents = [a for a in agents if a[0] in args.agents.split(",")]
    say("\nAI agents on this computer:")
    for a in agents:
        say("  " + a[1])
    if not agents:
        return say("  none found (Claude Code, Cherry Studio, Codex, Cursor, Gemini CLI...). Install one first.")

    say("\nSkills to install:")
    total = 0
    for aid, name, p in plan:
        total += len(p["skills"])
        names = [s["name"] for s in p["skills"]]
        if p.get("bundled"):
            say("  %s: %d skill(s) from %s  (bundled with ArchiSkills, %s, updated %s)" % (
                name, len(names), p["repo"], p["licence"], p["pushed"]))
        else:
            say("  %s: %d skill(s) from %s  (%s, %d stars, updated %s, score %s)" % (
                name, len(names), p["repo"], p["licence"], p["stars"], p["pushed"], p["score"]))
        say("      " + ", ".join(names[:8]) + (" and %d more" % (len(names) - 8) if len(names) > 8 else ""))
    say("\n%d skill(s) for %d agent(s). Each comes from its author's repo at a pinned commit." % (total, len(agents)))
    if args.list or not ask("Install them? [Y/n] ", True, args):
        return

    new, failed = [], 0
    mine = {e["dest"] for e in old}
    for aid, name, p in plan:
        say("\n%s @ %s" % (p["repo"], p["commit"][:12]))
        tf = tarfile.open(fileobj=io.BytesIO(fetch("https://codeload.github.com/%s/tar.gz/%s" % (p["repo"], p["commit"]))), mode="r:gz")
        top = tf.getmembers()[0].name.split("/")[0]
        for s in p["skills"]:
            files = skill_files(tf, top, s["path"])
            if skill_hash(files) != s["hash"]:
                say("  %s: fingerprint does not match the catalogue, skipped" % s["name"])
                failed += 1
                continue
            for a in agents:
                for d in a[3]:
                    dest = os.path.join(d, s["name"])
                    if os.path.exists(dest) and dest not in mine:
                        say("  %s -> %s: a folder with this name exists and was not installed by ArchiSkills; left alone" % (s["name"], a[1]))
                        continue
                    if args.dry_run:
                        continue
                    shutil.rmtree(dest, ignore_errors=True)
                    for rel, data in files.items():
                        to = os.path.join(dest, *rel.split("/"))
                        os.makedirs(os.path.dirname(to), exist_ok=True)
                        with open(to, "wb") as f:
                            f.write(data)
                    new.append({"app": aid, "repo": p["repo"], "commit": p["commit"], "skill": s["name"],
                                "hash": s["hash"], "agent": a[0], "dest": dest})
            say("  ok  " + s["name"])

    touched = {e["dest"] for e in new}
    kept = [e for e in old if e["dest"] not in touched]
    if args.update:
        picked = {(p["repo"], s["name"]) for _, _, p in plan for s in p["skills"]}
        for e in kept:
            if (e["repo"], e["skill"]) not in picked and not args.dry_run:
                shutil.rmtree(e["dest"], ignore_errors=True)
        kept = [e for e in kept if (e["repo"], e["skill"]) in picked]
    write_manifest(kept + new, args.dry_run)
    say("\n" + ("Dry run: nothing was changed." if args.dry_run else
               "Done: %d skill folder(s) installed%s. Restart your agent. Run again with --update next week." % (
                   len(new), ", %d problem(s) above" % failed if failed else "")))


if __name__ == "__main__":
    main()
