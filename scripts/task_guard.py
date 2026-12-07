#!/usr/bin/env python3
"""PreToolUse hook: Task files are written only by scripts/tasks.py (references/tasks.md).

Reads the hook payload on stdin. It blocks (exit 2) and names the tasks.py command for the change when:
  - Write, Edit, MultiEdit or NotebookEdit target a .md file directly inside a workspace's tasks/ folder
    (<vault>/issues/<id>/tasks/);
  - a Bash or PowerShell command writes such a file through a heredoc, >, >>, tee, sed -i or
    Set-Content/Add-Content/Out-File. The target is resolved against the payload's cwd and the last cd of the
    command (~, $HOME and Git Bash /c/ drives expanded); a target under another variable is blocked when it ends in
    tasks/<file>.md. A command segment that runs tasks.py or `devflow tasks` passes, and so do reads.
Anything else passes, and so does any call when devflow is not set up.

Limits: it does not see writes made inside a script or an interpreter (python -c, a heredoc fed to python); the rule
in references/tasks.md still applies there.
"""
import json
import os
import re
import sys

TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
SHELLS = {"Bash", "PowerShell"}
CD = {"cd", "Set-Location", "sl", "pushd"}
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?)([^\n]*)\n.*?^\s*\2\s*$", re.S | re.M)
HERESTRING = re.compile(r"@(['\"])\n.*?\n\1@", re.S)
SEGMENT = re.compile(r"&&|\|\||;|\||\n")
WRITES = [re.compile(r"(?<![0-9&>])>>?\s*(\S+)"), re.compile(r"\btee\s+(?:-a\s+)?(\S+)"),
          re.compile(r"\bsed\s+-i\S*\s.*?(\S+)\s*$"),
          re.compile(r"\b(?:Set-Content|Add-Content|Out-File)\b.*?(\S+\.md)\b", re.I)]
UNRESOLVED_TASK = re.compile(r"(^|/)tasks/[^/]+\.md$")
DEVFLOW_TASKS = re.compile(r"(^|[\s/])devflow\s+tasks(\s|$)")


def vault():
    path = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("vault")
    except (OSError, ValueError):
        return None


def shell_text(command):
    """The command without heredoc and here-string bodies."""
    return HERESTRING.sub("@''@", HEREDOC.sub(lambda m: m.group(1) + m.group(3), command))


def shell_writes(command):
    """(folder of the last cd or None, target) for each file the command writes; segments running tasks.py skipped."""
    folder = None
    for segment in SEGMENT.split(shell_text(command)):
        tokens = segment.split()
        if len(tokens) > 1 and tokens[0] in CD:
            folder = tokens[-1].strip("\"'")
            continue
        if "tasks.py" in segment or DEVFLOW_TASKS.search(segment):
            continue
        for regex in WRITES:
            for match in regex.finditer(segment):
                yield folder, match.group(1).strip("\"'")


def absolute(path, base):
    """The path on this machine, joined to base when relative; None when it holds another shell variable."""
    path = re.sub(r"^(\$HOME|\$\{HOME\}|\$env:USERPROFILE|~)(?=/|$)", os.path.expanduser("~").replace("\\", "/"),
                  path.replace("\\", "/"))
    drive = re.match(r"^/([a-zA-Z])(/|$)", path)
    if drive and os.name == "nt":
        path = drive.group(1) + ":/" + path[3:]
    if "$" in path or "%" in path:
        return None
    return os.path.join(base, path) if base and not os.path.isabs(path) else path


def task_file(path, root):
    """(workspace id, file name) when path is a .md directly in <root>/issues/<id>/tasks/, else None."""
    issues = os.path.normcase(os.path.abspath(os.path.join(os.path.expanduser(root), "issues")))
    path = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
    try:
        if os.path.commonpath([path, issues]) != issues:
            return None
    except ValueError:
        return None
    parts = os.path.relpath(path, issues).split(os.sep)
    if len(parts) != 3 or parts[1] != "tasks" or not parts[2].endswith(".md"):
        return None
    return parts[0], parts[2]


def shell_task_file(command, cwd, root):
    for folder, target in shell_writes(command):
        base = absolute(folder, cwd) if folder else cwd
        path = absolute(target, base) if base is not None else None
        if path is not None:
            found = task_file(path, root)
            if found:
                return found
            continue
        target = target.replace("\\", "/")
        in_tasks = folder is not None and folder.replace("\\", "/").rstrip("/").endswith("/tasks")
        if UNRESOLVED_TASK.search(target) or (in_tasks and target.endswith(".md") and "/" not in target):
            return "<workspace>", os.path.basename(target)
    return None


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return
    tool, tool_input, root = payload.get("tool_name"), payload.get("tool_input") or {}, vault()
    if not root:
        return
    if tool in TOOLS:
        path = tool_input.get("file_path") or tool_input.get("notebook_path")
        found = task_file(path, root) if path else None
    elif tool in SHELLS and tool_input.get("command"):
        found = shell_task_file(tool_input["command"], payload.get("cwd") or os.getcwd(), root)
    else:
        return
    if not found:
        return
    workspace, name = found
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.stderr.write(
        f"Blocked: '{workspace}/tasks/{name}' is a Task file, written only by `devflow tasks` (scripts/tasks.py, "
        f"{plugin}/references/tasks.md), never by an edit tool or a shell write. Write the text into a JSON input file "
        "and run one of:\n"
        f"  devflow tasks planning|create|status|review|check|close|block|unblock|decide|edit "
        f"--workspace {workspace} ...\n"
        "edit --dry-run shows the diff of a content change; show it to the user before writing it.\n")
    sys.exit(2)


if __name__ == "__main__":
    main()
