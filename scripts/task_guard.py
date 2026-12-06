#!/usr/bin/env python3
"""PreToolUse hook: Task files are written only by scripts/tasks.py (references/tasks.md).

Reads the hook payload on stdin. For Write, Edit, MultiEdit and NotebookEdit on a .md file directly inside a
workspace's tasks/ folder (<vault>/issues/<id>/tasks/), it blocks (exit 2) and names the tasks.py command for
the change. Anything else passes, and so does any call when devflow is not set up.

Limits: it does not see shell writes (sed, redirects, scripts); the rule in references/tasks.md still applies there.
"""
import json
import os
import sys

TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


def vault():
    path = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("vault")
    except (OSError, ValueError):
        return None


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return
    if payload.get("tool_name") not in TOOLS:
        return
    tool_input = payload.get("tool_input") or {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path")
    root = vault()
    if not path or not root:
        return
    issues = os.path.normcase(os.path.abspath(os.path.join(os.path.expanduser(root), "issues")))
    path = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
    try:
        if os.path.commonpath([path, issues]) != issues:
            return
    except ValueError:
        return
    parts = os.path.relpath(path, issues).split(os.sep)
    if len(parts) != 3 or parts[1] != "tasks" or not parts[2].endswith(".md"):
        return
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.stderr.write(
        f"Blocked: '{parts[0]}/tasks/{parts[2]}' is a Task file, written only by scripts/tasks.py "
        "(references/tasks.md). Write the text into a JSON input file and run one of:\n"
        f"  python3 {plugin}/scripts/tasks.py planning|create|status|review|check|close|block|unblock|decide|edit "
        f"--workspace {parts[0]} ...\n"
        "edit --dry-run shows the diff of a content change; show it to the user before writing it.\n")
    sys.exit(2)


if __name__ == "__main__":
    main()
