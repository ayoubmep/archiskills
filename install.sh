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
python3 "$tmp/install.py" "$@" </dev/tty
