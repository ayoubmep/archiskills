#!/bin/sh
# ArchiSkills for macOS and Linux:
#   curl -fsSL https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.sh | sh
# Arguments go to install.py, e.g.  ... | sh -s -- --all
set -e
if ! command -v python3 >/dev/null 2>&1; then
  echo "ArchiSkills needs python3. On a Mac, run: xcode-select --install" >&2
  exit 1
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.py -o "$tmp/install.py"
# Answer the questions from the terminal when there is one. An agent's shell (Claude Code,
# Codex...) has none: there, run with --list first, then --yes, so nothing is asked.
if [ -t 0 ]; then
  python3 "$tmp/install.py" "$@"
elif (: </dev/tty) 2>/dev/null; then
  python3 "$tmp/install.py" "$@" </dev/tty
else
  python3 "$tmp/install.py" "$@" </dev/null
fi
