#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WRITE_TOOLS = {"Write", "Edit", "MultiEdit"}
RECENT = 120


def changed_recently(base, now):
    found = []
    for root, dirs, names in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            path = os.path.join(root, name)
            if name.endswith(".md") and now - os.path.getmtime(path) <= RECENT:
                found.append(path)
    return found


def targets(payload, base):
    tool = payload.get("tool_name")
    if tool in WRITE_TOOLS:
        path = (payload.get("tool_input") or {}).get("file_path")
        if not path or not path.endswith(".md"):
            return []
        path = os.path.abspath(os.path.expanduser(path))
        if os.path.commonpath([path, base]) != base or not os.path.isfile(path):
            return []
        if os.path.relpath(path, base).replace(os.sep, "/").split("/")[0].startswith("."):
            return []
        return [path]
    if tool == "Bash":
        return changed_recently(base, time.time())
    return []


def problems(base, path, skipped):
    rel = os.path.relpath(path, base).replace(os.sep, "/")
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kb_verify.py")
    out = subprocess.run([sys.executable, script, "--base", base, "--path", rel],
                         capture_output=True, text=True).stdout
    in_skipped = rel.split("/")[0] in skipped
    found = []
    for line in out.splitlines():
        if not line.startswith(("ERROR", "WARN")) or f" {rel}: " not in line:
            continue
        if in_skipped and "must live in" in line:
            continue
        found.append(line)
    return found


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return
    import kb_base
    base = kb_base.base_path()
    if not base or not os.path.isfile(os.path.join(base, ".kb", "base.yaml")):
        return
    files = targets(payload, base)
    if not files:
        return
    skipped = set(kb_base.load_config(base).get("skip_folders", []))
    found = [line for path in files for line in problems(base, path, skipped)]
    if not found:
        return
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    reason = ("kb_verify found problems in knowledge base documents just written. Fix them before saying the work "
              "is done, then check again with:\n"
              f"  python3 {plugin}/scripts/kb_verify.py --base \"{base}\" --path <file>\n\n" + "\n".join(found))
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
