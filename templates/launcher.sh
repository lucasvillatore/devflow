#!/usr/bin/env bash
# devflow-launcher: written by /devflow:setup, which overwrites it; runs {{target}} of the installed devflow plugin.
set -euo pipefail
name="{{name}}"
target="{{target}}"
registry="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/installed_plugins.json"
python=$(command -v python3 || command -v python) || { echo "$name: Python 3 is not installed" >&2; exit 1; }
root=$("$python" - "$registry" "$name" "$target" <<'PY'
import json, os, sys
registry, name, target = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    entries = json.load(open(registry, encoding="utf-8"))["plugins"]["devflow@devflow"]
    entry = next((e for e in entries if e.get("scope") == "user"), entries[0])
    root = entry["installPath"]
except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration):
    sys.exit(f"{name}: the devflow plugin is not installed ({registry} has no devflow@devflow); reinstall it, then run /devflow:setup")
if not os.path.isdir(root):
    sys.exit(f"{name}: the installed devflow plugin is missing at {root}; reinstall it, then run /devflow:setup")
if not os.path.isfile(os.path.join(root, target)):
    sys.exit(f"{name}: the installed devflow plugin ({root}) has no {target}, so it does not have this command; "
             "update the plugin (/plugin), then run /devflow:setup")
print(root)
PY
) || exit 1
case "$target" in
  *.py) exec "$python" "$root/$target" "$@" ;;
  *) exec bash "$root/$target" "$@" ;;
esac
