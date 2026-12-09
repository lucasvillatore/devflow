#!/usr/bin/env python3
"""PreToolUse hook: Task files are written only by scripts/tasks.py (references/tasks.md).

The files of a review folder are written only by scripts/review_memory.py (skills/review-pr/SKILL.md).

Every file of <vault>/issues/<id>/scenarios/ except scenarios/evidence/ is written only by scripts/scenarios.py
(references/scenarios.md), by the same rules as above (`devflow scenarios`; unresolved targets are matched by
scenarios/<file>.md|json|html).

Reads the hook payload on stdin. It blocks (exit 2) and names the owner script's command when:
  - Write, Edit, MultiEdit or NotebookEdit target a .md file directly inside a workspace's tasks/ folder
    (<vault>/issues/<id>/tasks/), or any file of a review folder (<vault>/issues/<id>/review-pr-*/) that holds a
    review.json;
  - a Bash or PowerShell command writes such a file: an output redirection (>, >>, 2>, &>), tee, sed -i, cp, mv, rm,
    dd of=, truncate, python -c whose code names the file and writes, or Set-Content/Add-Content/Out-File; rm and mv
    of a folder that holds them count too. The command is split into segments outside quotes, heredoc bodies are
    data, and targets are resolved against the payload's cwd and the last cd (~, $HOME and Git Bash /c/ drives
    expanded); a target under another variable is blocked when it ends in tasks/<file>.md or in review-pr-*/<file>
    of a review some workspace holds. The one exception is a segment that is the owner script's own call
    (`devflow tasks`, `devflow review-memory`, or python running tasks.py, review_memory.py or
    devflow.py tasks|review-memory) with no output redirection.
Anything else passes, and so does any call when devflow is not set up.

The code of bash/sh/zsh/dash/ksh -c and of eval is analysed the same way; prefixes such as env, sudo -u <user>, nice
and timeout <duration> are skipped; python with -c or -m is never the owner's call.

Limits: it does not see writes made inside a script, a heredoc fed to an interpreter, or a command it does not know
(touch, ln, install, unlink, perl -i, find -delete, rsync, git checkout, xargs); the rule in references/tasks.md still
applies there. python -c is judged by its text: a code that names a Task or review path and has a write mark (a quoted
mode such as 'a', write, os.remove...) is blocked even when it only reads.
"""
import glob
import json
import os
import re
import sys

TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
SHELLS = {"Bash", "PowerShell"}
CD = {"cd", "Set-Location", "sl", "pushd"}
PREFIXES = {"env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
            "sudo": {"-u", "-g", "-C", "-p", "-U", "-r", "-t", "-D", "-h", "--user", "--group"},
            "command": set(), "exec": {"-a"}, "nohup": set(), "time": {"-f", "-o"}, "nice": {"-n", "--adjustment"},
            "timeout": {"-s", "-k", "--signal", "--kill-after"}}
SHELL_NAMES = {"bash", "sh", "zsh", "dash", "ksh"}
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?)([^\n]*)\n.*?^\s*\2\s*$", re.S | re.M)
HERESTRING = re.compile(r"@(['\"])\n.*?\n\1@", re.S)
SEGMENT = re.compile(r"&&|\|\||;|\||\n")
POWERSHELL_WRITE = re.compile(r"\b(?:Set-Content|Add-Content|Out-File)\b.*?(\S+\.md)\b", re.I)
ESCAPED = set(" \t\n'\"\\$`;|&<>()*?[]{}!#~")
OPERATOR = re.compile(r"<<<|<<-?|<>|<|>>|>\||>&|>")
ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
PYTHON = re.compile(r"^python(\d+(\.\d+)?)?(\.exe)?$")
SED_IN_PLACE = re.compile(r"--in-place(=.*)?|-[a-zA-Z]*i\S*")
SED_SCRIPT = ("-e", "-f", "--expression", "--file")
MOVE_VALUED = ("-t", "--target-directory", "-S", "--suffix")
OWNERS = {"tasks", "review-memory", "review_memory", "scenarios"}
OWNER_SCRIPTS = {"tasks.py", "review_memory.py", "scenarios.py"}
PYTHON_REMOVES = re.compile(r"rmtree|remove|unlink|rename|replace|move|rmdir")
PYTHON_WRITES = re.compile(r"(?<!stdout\.)(?<!stderr\.)write|['\"][rbt]*[wax+][rbt+]*['\"]|os\.(?:remove|unlink|rename|replace|truncate|system)"
                           r"|\.unlink\(|\.rename\(|\.touch\(|shutil\.|subprocess|popen", re.I)
QUOTED = re.compile(r"'([^']+)'|\"([^\"]+)\"")
UNRESOLVED_TASK = re.compile(r"(^|/)tasks/[^/]+\.md$")
UNRESOLVED_REVIEW = re.compile(r"(^|/)(review-pr-[^/]+)/[^/]+$")
UNRESOLVED_SCENARIO = re.compile(r"(^|/)scenarios/(?!evidence/)[^\s]+\.(md|json|html)$")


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


def segments(text, escapes=True):
    parts, current, quote, i = [], "", None, 0
    while i < len(text):
        char = text[i]
        if escapes and char == "\\" and quote != "'" and i + 1 < len(text):
            current += text[i:i + 2]
            i += 2
            continue
        if quote:
            quote = None if char == quote else quote
        elif char in "'\"":
            quote = char
        elif (char in ";|\n()" and text[i - 1:i + 1] != ">|") or (
                char == "&" and text[i - 1:i] != ">" and text[i + 1:i + 2] != ">"):
            parts.append(current)
            current = ""
            i += 1
            continue
        current += char
        i += 1
    return [part for part in parts + [current] if part.strip()]


def words(segment, escapes=True):
    found, targets = [], []
    word, quoted, quote, pending, i = "", False, None, None, 0
    while i < len(segment):
        char = segment[i]
        if quote:
            if char == quote:
                quote = None
            elif escapes and char == "\\" and quote == '"' and i + 1 < len(segment) and segment[i + 1] in '"\\$`':
                word += segment[i + 1]
                i += 1
            else:
                word += char
        elif escapes and char == "\\" and i + 1 < len(segment) and segment[i + 1] in ESCAPED:
            word += segment[i + 1]
            i += 1
        elif char in "'\"":
            quote, quoted = char, True
        elif char.isspace() or char in "<>":
            if char == ">" and not quoted and (word == "&" or word.isdigit()):
                word = ""
            if word or quoted:
                (targets if pending == "out" else found if pending is None else []).append(word)
                word, quoted, pending = "", False, None
            if char in "<>":
                operator = OPERATOR.match(segment, i).group(0)
                i += len(operator)
                if operator == ">&":
                    rest = re.compile(r"\s*(\S+)").match(segment, i)
                    if rest and not re.fullmatch(r"\d+|-", rest.group(1)):
                        targets.append(rest.group(1).strip("'\""))
                    i = rest.end() if rest else i
                    continue
                pending = "out" if operator.startswith(">") or operator == "<>" else "in"
                continue
        else:
            word += char
        i += 1
    if word or quoted:
        (targets if pending == "out" else found if pending is None else []).append(word)
    return found, targets


def command_words(found):
    index = 0
    while index < len(found):
        word = found[index]
        if ASSIGNMENT.match(word):
            index += 1
            continue
        if word not in PREFIXES:
            break
        valued, index = PREFIXES[word], index + 1
        while index < len(found) and found[index].startswith("-") and found[index] != "-":
            index += 2 if found[index] in valued else 1
        index += 1 if word == "timeout" else 0
    return found[index:]


def short_flag(word, letters):
    return bool(re.fullmatch(r"-[a-zA-Z]*[" + letters + "]", word))


def owner_call(found):
    if not found:
        return False
    name = os.path.basename(found[0].replace("\\", "/"))
    if name == "devflow":
        return len(found) > 1 and found[1] in OWNERS
    if not PYTHON.match(name):
        return False
    for index, word in enumerate(found[1:], 1):
        if word.startswith("-") and word != "-":
            if not word.startswith("--") and re.search(r"[cm]", word[1:]):
                return False
            continue
        script, rest = os.path.basename(word.replace("\\", "/")), found[index + 1:]
        return script in OWNER_SCRIPTS or (script == "devflow.py" and bool(rest) and rest[0] in OWNERS)
    return False


def arguments(found, valued=()):
    operands, skip, ended = [], False, False
    for word in found[1:]:
        if skip:
            skip = False
        elif ended or not word.startswith("-") or word == "-":
            operands.append(word)
        elif word == "--":
            ended = True
        elif word in valued or (not word.startswith("--") and len(word) > 2 and "-" + word[-1] in valued):
            skip = True
    return operands


def copy_targets(found, folder, cwd):
    operands, directory = arguments(found, MOVE_VALUED), None
    for index, word in enumerate(found[1:], 1):
        if (word == "--target-directory" or short_flag(word, "t")) and index + 1 < len(found):
            directory = found[index + 1]
        elif word.startswith("--target-directory="):
            directory = word.split("=", 1)[1]
    if directory is None:
        if len(operands) < 2:
            return []
        directory, operands = operands[-1], operands[:-1]
        base = absolute(folder, cwd) if folder else cwd
        path = absolute(directory, base) if base is not None else None
        if not directory.endswith(("/", "\\")) and not (path and os.path.isdir(path)):
            return [directory]
    return [directory.rstrip("/\\") + "/" + os.path.basename(source.rstrip("/\\")) for source in operands]


def changed(found, folder, cwd):
    name = os.path.basename(found[0].replace("\\", "/")) if found else ""
    if name == "tee":
        return arguments(found), []
    if name == "sed" and any(SED_IN_PLACE.fullmatch(word) for word in found[1:]):
        files = arguments(found, SED_SCRIPT)
        scripted = any(word in SED_SCRIPT or short_flag(word, "ef") or word.startswith(("--expression=", "--file="))
                       for word in found[1:])
        return (files if scripted else files[1:]), []
    if name == "cp":
        return copy_targets(found, folder, cwd), []
    if name == "mv":
        return copy_targets(found, folder, cwd), arguments(found, MOVE_VALUED)
    if name == "rm":
        return [], arguments(found)
    if name == "truncate":
        return arguments(found, ("-s", "-r", "--size", "--reference")), []
    if name == "dd":
        return [word[3:] for word in found[1:] if word.startswith("of=")], []
    code = flag_value(found, "c") if PYTHON.match(name) else ""
    if code and PYTHON_WRITES.search(code):
        paths = [single or double for single, double in QUOTED.findall(code)]
        return paths, paths if PYTHON_REMOVES.search(code) else []
    return [], []


def flag_value(found, letter):
    for index, word in enumerate(found[1:-1], 1):
        if short_flag(word, letter):
            return found[index + 1]
    return ""


def inner_command(found):
    name = os.path.basename(found[0].replace("\\", "/")) if found else ""
    if name == "eval":
        return " ".join(found[1:])
    if name in SHELL_NAMES:
        for index, word in enumerate(found[1:-1], 1):
            if not word.startswith("--") and re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", word):
                return found[index + 1]
    return None


def enter(folder, path):
    if folder and not re.match(r"^([/~$]|[A-Za-z]:)", path):
        return folder.rstrip("/\\") + "/" + path
    return path


def shell_changes(command, cwd=None, powershell=False, folder=None):
    escapes = not powershell
    for segment in segments(shell_text(command), escapes):
        found, targets = words(segment, escapes)
        found = command_words(found)
        if len(found) > 1 and found[0] in CD:
            folder = enter(folder, found[-1])
            continue
        for target in targets:
            yield folder, target, False
        if owner_call(found):
            continue
        inner = inner_command(found)
        if inner:
            yield from shell_changes(inner, cwd, powershell, folder)
            continue
        written, removed = changed(found, folder, cwd)
        for target in written:
            yield folder, target, False
        for target in removed:
            yield folder, target, True
        for match in POWERSHELL_WRITE.finditer(segment):
            yield folder, match.group(1).strip("\"'"), False


def shell_writes(command, cwd=None, powershell=False):
    for folder, target, _ in shell_changes(command, cwd, powershell):
        yield folder, target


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


def issue_parts(path, root):
    issues = os.path.normcase(os.path.abspath(os.path.join(os.path.expanduser(root), "issues")))
    path = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
    try:
        if os.path.commonpath([path, issues]) != issues:
            return None
    except ValueError:
        return None
    relative = os.path.relpath(path, issues)
    return [] if relative == "." else relative.split(os.sep)


def task_file(path, root):
    """(workspace id, file name) when path is a .md directly in <root>/issues/<id>/tasks/, else None."""
    parts = issue_parts(path, root)
    if not parts or len(parts) != 3 or parts[1] != "tasks" or not parts[2].endswith(".md"):
        return None
    return parts[0], parts[2]


def review_file(path, root):
    parts = issue_parts(path, root)
    if not parts or len(parts) != 3 or not parts[1].startswith("review-pr-"):
        return None
    if not os.path.isfile(os.path.join(os.path.expanduser(root), "issues", parts[0], parts[1], "review.json")):
        return None
    return parts[0], parts[1], parts[2]


def scenario_file(path, root):
    parts = issue_parts(path, root)
    if not parts or len(parts) < 3 or parts[1] != "scenarios" or parts[2] == "evidence":
        return None
    return parts[0], "/".join(parts[2:])


def holder(path, root):
    parts = issue_parts(path, root)
    if parts is None or len(parts) > 2:
        return None
    below = [os.path.join(os.path.expanduser(root), "issues", *parts)] + ["*"] * (2 - len(parts))
    for task in sorted(glob.glob(os.path.join(*below, "*.md"))):
        if task_file(task, root):
            return "task", task_file(task, root)
    for state in sorted(glob.glob(os.path.join(*below, "review.json"))):
        if review_file(state, root):
            return "review", review_file(state, root)
    for registry in sorted(glob.glob(os.path.join(*below, "scenarios.json"))):
        if scenario_file(registry, root):
            return "scenarios", scenario_file(registry, root)
    return None


def unresolved_review(target, root):
    match = UNRESOLVED_REVIEW.search(target)
    states = sorted(glob.glob(os.path.join(os.path.expanduser(root), "issues", "*", match.group(2), "review.json"))) \
        if match else []
    if not states:
        return None
    return os.path.basename(os.path.dirname(os.path.dirname(states[0]))), match.group(2), target.split("/")[-1]


def shell_target(command, cwd, root, powershell=False):
    for folder, target, removed in shell_changes(command, cwd, powershell):
        base = absolute(folder, cwd) if folder else cwd
        path = absolute(target, base) if base is not None else None
        if path is not None:
            hit = (("task", task_file(path, root)) if task_file(path, root) else
                   ("review", review_file(path, root)) if review_file(path, root) else
                   ("scenarios", scenario_file(path, root)) if scenario_file(path, root) else
                   holder(path, root) if removed else None)
            if hit:
                return hit
            continue
        target = target.replace("\\", "/")
        in_tasks = folder is not None and folder.replace("\\", "/").rstrip("/").endswith("/tasks")
        if UNRESOLVED_TASK.search(target) or (in_tasks and target.endswith(".md") and "/" not in target):
            return "task", ("<workspace>", os.path.basename(target))
        if unresolved_review(target, root):
            return "review", unresolved_review(target, root)
        if UNRESOLVED_SCENARIO.search(target):
            return "scenarios", ("<workspace>", target.split("scenarios/", 1)[1])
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
        hit = None
        if path and task_file(path, root):
            hit = "task", task_file(path, root)
        elif path and review_file(path, root):
            hit = "review", review_file(path, root)
        elif path and scenario_file(path, root):
            hit = "scenarios", scenario_file(path, root)
    elif tool in SHELLS and tool_input.get("command"):
        hit = shell_target(tool_input["command"], payload.get("cwd") or os.getcwd(), root, tool == "PowerShell")
    else:
        return
    if not hit:
        return
    kind, found = hit
    plugin = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if kind == "scenarios":
        workspace, name = found
        sys.stderr.write(
            f"Blocked: '{workspace}/scenarios/{name}' belongs to the scenarios of the workspace, written only by "
            f"`devflow scenarios` (scripts/scenarios.py, {plugin}/references/scenarios.md), never by an edit tool or a "
            "shell write. Pass the text as JSON (a file, or stdin with `--input -` and <<'EOF') to:\n"
            f"  devflow scenarios open|classify|record|challenge|review|... --workspace {workspace} --input <file.json|->\n"
            "  (only scenarios/evidence/ may be written directly)\n")
        sys.exit(2)
    if kind == "review":
        workspace, folder, name = found
        sys.stderr.write(
            f"Blocked: '{workspace}/{folder}/{name}' belongs to a review, written only by `devflow review-memory` "
            f"(scripts/review_memory.py, {plugin}/skills/review-pr/SKILL.md), never by an edit tool or a shell write. "
            "Pass the text as JSON (a file, or stdin with `--input -` and <<'EOF') to:\n"
            "  devflow review-memory classify|record "
            f"--workspace {workspace} --pr <key> --input <file.json|->\n"
            "  (`record --help` lists every key; `close` builds the page and the record)\n")
        sys.exit(2)
    workspace, name = found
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
