#!/usr/bin/env python3
import json
import os
import re
import sys
import time

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACTIVE_DIR = ("devflow", "active-review")
JOURNAL = "journal.jsonl"
STATE = "review.json"
POINTER_SECONDS = 24 * 3600
SESSION_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")

INVESTIGATION = {
    "tools": ("Bash", "Read", "Grep", "Glob", "WebFetch", "WebSearch"),
    "prefixes": ("mcp__",),
    "path_tools": ("Read", "Grep", "Glob"),
}

COMMANDS = {
    "script": ("review-memory", "review_memory"),
    "launcher": ("review-memory", "review_memory", "ctx"),
    "python": re.compile(r"^python(3(\.\d+)?)?$"),
    "neutral": ("cd", "echo"),
    "pipe_tail": ("head", "tail", "wc", "echo"),
    "short_option": re.compile(r"^(-[A-Za-z0-9]+|\d+)$"),
    "assignment": re.compile(r"^[A-Za-z_][A-Za-z0-9_]*="),
}

LOCKS = {
    "open_folders": ("scripts",),
    "review_prefix": "review-pr-",
    "comments_file": "comments.locked.json",
    "comment_fields": {"comments", "reviews", "latestReviews"},
    "comments_endpoint": re.compile(r"^(?:https?://[^/]+)?/?repos/[^/]+/[^/]+/(?:(?:pulls|issues|commits)/[^/?]+/"
                                    r"(?:comments|reviews)|(?:pulls|issues)/comments|comments)(?:$|[/?])"),
    "unparsed_gh": re.compile(r"\bgh\b[^;&|\n]*?(?:\s--comments\b|\s-c\b|/comments\b|"
                              r"--json[ =][^;&|\n]*\b(?:comments|reviews|latestReviews)\b)"),
}

CHECKPOINT = {
    "warn": 7,
    "block": 10,
}

JOURNAL_LIMITS = {
    "text": 2000,
    "scan": 20000,
    "entry_bytes": 8192,
    "list": 50,
    "shrink": (2000, 1000, 500, 200, 50),
}

WRITE_VERBS = ("create", "update", "delete", "add", "edit", "transition", "send", "write", "post", "put", "publish",
               "upload", "share", "trash", "append", "destructive", "reply", "batch")
READ_VERBS = ("get", "list", "read", "search", "fetch", "describe", "query", "find", "show")

SECRET_KEYS = re.compile(r"(?i)(token|passw|pwd|secret|api[_-]?key|apikey|access[_-]?key|private[_-]?key|credential|"
                         r"authorization|cookie)")
MASK = "***"
CREDENTIALS = (
    (re.compile(r"(?i)(authorization\\?[\"']?\s*:\s*\\?[\"']?)(?:(bearer|basic|token|digest)\s+)?[^\s'\"\\]+"),
     lambda m: m.group(1) + (m.group(2) + " " if m.group(2) else "") + MASK),
    (re.compile(r"(?i)\b(set-cookie|cookie)(\\?[\"']?\s*:\s*\\?[\"']?)(?:(?!\s*(?:&&|\|\||\||;\s))[^'\"\\\n])+"),
     lambda m: m.group(1) + m.group(2) + MASK),
    (re.compile(r"(?i)\b(bearer)\s+(?!\*\*\*)[^\s'\"\\]+"), lambda m: m.group(1) + " " + MASK),
    (re.compile(r"(?i)\b([\w.-]*(?:token|passw(?:or)?d|pwd|secret|api[_-]?key|apikey|access[_-]?key|private[_-]?key|"
                r"credentials?|rediscli_auth)[\w.-]*)(\\?[\"']?\s*[=:]\s*)(?!\*\*\*)"
                r"(\\\"(?:[^\"\\]|\\[^\"])*\\\"|\"[^\"]*\"|'[^']*'|[^\s&;,'\"\\]+)"),
     lambda m: m.group(1) + m.group(2) + MASK),
    (re.compile(r"(?i)\b(aws_secret_access_key|aws_session_token)\s+(?!\*\*\*)\S+"), lambda m: m.group(1) + " " + MASK),
    (re.compile(r"(?i)([?&](?:key|sig|signature)=)[^&\s'\"]+"), lambda m: m.group(1) + MASK),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}"), lambda m: "AIza" + MASK),
    (re.compile(r"(?i)\b(redis-cli\b[^|;&\n]*?\s)(-a|--pass)\s+(?!\*\*\*)(?:'[^']*'|\"[^\"]*\"|\S+)"),
     lambda m: m.group(1) + m.group(2) + " " + MASK),
    (re.compile(r"(?i)(--?[\w-]*(?:token|password|passwd|secret|api-?key)[\w-]*)\s+(?!-)(?!\*\*\*)\S+"),
     lambda m: m.group(1) + " " + MASK),
    (re.compile(r"(?<!\S)(-u|--user)\s+([^\s:'\"]+):[^\s'\"]+"), lambda m: f"{m.group(1)} {m.group(2)}:{MASK}"),
    (re.compile(r"(?<!\S)-p(?!\*\*\*)(?:'[^']*'|\"[^\"]*\"|[^\s'\"]+)"), lambda m: "-p" + MASK),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^\s/:@'\"]+):[^\s/@'\"]+@"), lambda m: f"{m.group(1)}:{MASK}@"),
    (re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"), lambda m: m.group(1) + MASK),
    (re.compile(r"\b(gh[pousr]_|github_pat_|xox[abprs]-|sk-)[A-Za-z0-9_-]{16,}"), lambda m: m.group(1) + MASK),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]+"), lambda m: MASK),
    (re.compile(r"-----BEGIN [A-Z ]*KEY-----.*?(?:-----END [A-Z ]*KEY-----|$)", re.S), lambda m: MASK),
)


def active_folder():
    return os.path.join(os.path.expanduser("~"), ".config", *ACTIVE_DIR)


def valid_session(session):
    return isinstance(session, str) and bool(SESSION_NAME.match(session))


def pointer_path(session):
    return os.path.join(active_folder(), f"{session}.json")


def activate(folder, workspace, key, session):
    if not valid_session(session):
        return False
    os.makedirs(active_folder(), exist_ok=True)
    pointer = {"folder": os.path.abspath(folder), "workspace": os.path.abspath(workspace), "key": str(key),
               "session": session, "expires": time.time() + POINTER_SECONDS}
    temporary = pointer_path(session) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(pointer, handle)
    os.replace(temporary, pointer_path(session))
    return True


def deactivate(folder):
    removed = 0
    try:
        names = os.listdir(active_folder())
    except OSError:
        return removed
    for name in names:
        path = os.path.join(active_folder(), name)
        try:
            with open(path, encoding="utf-8") as handle:
                if json.load(handle).get("folder") != os.path.abspath(folder):
                    continue
            os.remove(path)
            removed += 1
        except (OSError, ValueError, AttributeError):
            continue
    return removed


def any_pointer():
    oldest = time.time() - POINTER_SECONDS
    try:
        with os.scandir(active_folder()) as entries:
            for entry in entries:
                if not entry.name.endswith(".json") or entry.name == "any.json":
                    continue
                try:
                    if entry.stat().st_mtime >= oldest:
                        return True
                    os.remove(entry.path)
                except OSError:
                    continue
    except OSError:
        pass
    return False


def find_pointer(session):
    if not valid_session(session):
        return None
    path = pointer_path(session)
    try:
        with open(path, encoding="utf-8") as handle:
            pointer = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(pointer, dict) or float(pointer.get("expires", 0)) < time.time():
        try:
            os.remove(path)
        except OSError:
            pass
        return None
    return pointer if os.path.isdir(pointer.get("folder", "")) else None


def inside(path, root):
    path = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
    root = os.path.normcase(os.path.abspath(root))
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def shell_tokens(command):
    tokens, word, unsafe, quoted = [], None, False, False
    heredocs, expect_delimiter = [], None
    i, size = 0, len(command)

    def end_word():
        nonlocal word, unsafe, quoted, expect_delimiter
        if word is not None:
            if expect_delimiter is not None:
                heredocs.append((word, expect_delimiter, quoted))
                expect_delimiter = None
            else:
                tokens.append(("word", word, unsafe))
        word, unsafe, quoted = None, False, False

    while i < size:
        c = command[i]
        if c == "'":
            close = command.find("'", i + 1)
            close = size if close < 0 else close
            word = (word or "") + command[i + 1:close]
            quoted = True
            i = close + 1
            continue
        if c == '"':
            i += 1
            word = word or ""
            while i < size and command[i] != '"':
                if command[i] == "\\" and i + 1 < size:
                    word += command[i + 1]
                    i += 2
                    continue
                if command[i] == "`" or command.startswith("$(", i):
                    unsafe = True
                word += command[i]
                i += 1
            quoted = True
            i += 1
            continue
        if c == "\\":
            if command.startswith("\n", i + 1):
                i += 2
                continue
            word = (word or "") + command[i + 1:i + 2]
            quoted = True
            i += 2
            continue
        if c in " \t":
            end_word()
            i += 1
            continue
        if c == "#" and word is None:
            newline = command.find("\n", i)
            i = size if newline < 0 else newline
            continue
        if c == "\n":
            end_word()
            tokens.append(("op", "\n", False))
            i += 1
            for delimiter, strip, literal in heredocs:
                while i < size:
                    newline = command.find("\n", i)
                    line = command[i:size if newline < 0 else newline]
                    i = size if newline < 0 else newline + 1
                    if (line.lstrip("\t") if strip else line) == delimiter:
                        break
                    if not literal and ("`" in line or "$(" in line):
                        tokens.append(("word", "", True))
            heredocs = []
            continue
        if c == "`" or command.startswith("$(", i) or command.startswith("<(", i) or command.startswith(">(", i) \
                or c in "(){}":
            word = (word or "") + c
            unsafe = True
            i += 1
            continue
        operator = next((op for op in ("&&", "||", ";;", "|&", ";", "|", "&") if command.startswith(op, i)), None)
        if operator and not command.startswith("&>", i):
            end_word()
            tokens.append(("op", {"|&": "|", ";;": ";"}.get(operator, operator), False))
            i += len(operator)
            continue
        redirect = next((op for op in ("<<<", "<<-", "<<", ">>", ">&", "<&", ">|", "&>>", "&>", "<>", ">", "<")
                         if command.startswith(op, i)), None)
        if redirect:
            if word is not None and word.isdigit() and not quoted:
                word = None
            end_word()
            tokens.append(("redirect", redirect, False))
            if redirect in ("<<", "<<-"):
                expect_delimiter = redirect == "<<-"
            i += len(redirect)
            continue
        word = (word or "") + c
        i += 1
    end_word()
    return tokens


def shell_segments(command):
    segments, stages, words, skip, reads = [], [], [], False, False
    for kind, value, unsafe in shell_tokens(command) + [("op", "\n", False)]:
        if kind == "redirect":
            skip = value not in ("<<", "<<-")
            reads = reads or value in ("<", "<>", "<<<", "<&")
            continue
        if kind == "word":
            if unsafe:
                return None
            if skip:
                skip = False
                continue
            words.append(value)
            continue
        stages.append({"words": words, "reads": reads})
        words, reads = [], False
        if value != "|":
            if any(stage["words"] for stage in stages):
                segments.append(stages)
            stages = []
    return segments


def command_words(words):
    while words and COMMANDS["assignment"].match(words[0]):
        words = words[1:]
    if words and os.path.basename(words[0]) == "env":
        words = words[1:]
        while words and (COMMANDS["assignment"].match(words[0]) or words[0].startswith("-")):
            words = words[1:]
    return words


def is_script_call(words):
    words = command_words(words)
    if not words:
        return False
    name = os.path.basename(words[0])
    if name == "devflow":
        return len(words) > 1 and words[1] in COMMANDS["launcher"]
    if COMMANDS["python"].match(name) and len(words) > 1:
        script = os.path.basename(words[1])
        if script == "review_memory.py":
            return True
        return script == "devflow.py" and len(words) > 2 and words[2] in COMMANDS["launcher"]
    return False


def harmless_tail(stage):
    words = command_words(stage["words"])
    if stage["reads"] or not words or words[0] not in COMMANDS["pipe_tail"]:
        return False
    return words[0] == "echo" or all(COMMANDS["short_option"].match(w) for w in words[1:])


def neutral(stages):
    words = command_words(stages[0]["words"])
    return len(stages) == 1 and not stages[0]["reads"] and bool(words) and words[0] in COMMANDS["neutral"]


def free_command(command):
    segments = shell_segments(command)
    if not segments:
        return False
    calls = 0
    for stages in segments:
        if is_script_call(stages[0]["words"]):
            if not all(harmless_tail(stage) for stage in stages[1:]):
                return False
            calls += 1
        elif not neutral(stages):
            return False
    return calls > 0


def is_free(tool, tool_input, pointer):
    if tool == "Bash":
        return free_command(str(tool_input.get("command") or ""))
    if tool in INVESTIGATION["path_tools"]:
        path = tool_input.get("file_path") or tool_input.get("path")
        if not path:
            return False
        roots = (PLUGIN, pointer["folder"], os.path.join(pointer["workspace"], "scripts"))
        return any(inside(path, root) for root in roots)
    return False


def is_investigation(tool, tool_input, pointer):
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        return False
    if tool not in INVESTIGATION["tools"] and not tool.startswith(INVESTIGATION["prefixes"]):
        return False
    return not is_free(tool, tool_input, pointer)


def writes(tool):
    if not tool.startswith(INVESTIGATION["prefixes"]):
        return False
    name = tool.split("__", 2)[-1]
    words = {w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)}
    verbs = words.intersection(WRITE_VERBS)
    if verbs == {"batch"} and words.intersection(READ_VERBS):
        return False
    return bool(verbs)


def mask(text):
    text = text[:JOURNAL_LIMITS["scan"]]
    for pattern, replace in CREDENTIALS:
        text = pattern.sub(replace, text)
    return text


def compact(value, limit, key=None):
    if isinstance(key, str) and SECRET_KEYS.search(key) and isinstance(value, (str, int, float)) and value != "":
        return MASK
    if isinstance(value, str):
        value = mask(value)
        return value if len(value) <= limit else value[:limit] + "…"
    if isinstance(value, dict):
        return {k: compact(item, limit, k) for k, item in list(value.items())[:JOURNAL_LIMITS["list"]]}
    if isinstance(value, list):
        return [compact(item, limit) for item in value[:JOURNAL_LIMITS["list"]]]
    return value


def size(entry):
    return len(json.dumps(entry, ensure_ascii=False).encode("utf-8")) + 16


def fit(entry, tool_input):
    for limit in JOURNAL_LIMITS["shrink"]:
        entry["input"] = compact(tool_input, limit)
        if size(entry) <= JOURNAL_LIMITS["entry_bytes"]:
            return entry
    text = json.dumps(entry["input"], ensure_ascii=False)
    entry["input"] = {"truncated": ""}
    room = JOURNAL_LIMITS["entry_bytes"] - size(entry) - 8
    while room > 0:
        entry["input"]["truncated"] = text[:room] + "…"
        if size(entry) <= JOURNAL_LIMITS["entry_bytes"]:
            return entry
        room = room * 3 // 4
    entry["input"] = {"truncated": "…"}
    return entry


def read_journal(folder):
    path = os.path.join(folder, JOURNAL)
    entries = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    entries.append(json.loads(line))
    except (OSError, ValueError):
        pass
    return entries


def append(folder, entry):
    lock = os.path.join(folder, JOURNAL + ".lock")
    handle = None
    for _ in range(40):
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            time.sleep(0.025)
    if handle is None:
        try:
            if time.time() - os.path.getmtime(lock) > 5:
                os.remove(lock)
        except OSError:
            pass
        return None
    try:
        path = os.path.join(folder, JOURNAL)
        count = 0
        if os.path.exists(path):
            with open(path, "rb") as existing:
                count = sum(1 for _ in existing)
        entry = {"id": count + 1, **entry}
        with open(path, "a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry["id"]
    finally:
        os.close(handle)
        try:
            os.remove(lock)
        except OSError:
            pass


def read_state(pointer):
    with open(os.path.join(pointer["folder"], STATE), encoding="utf-8") as handle:
        return json.load(handle)


def calls_since_record(folder, state):
    last = state.get("last_record_journal") or 0
    return sum(1 for entry in read_journal(folder) if "agent" not in entry and entry.get("id", 0) > last)


def record_command(pointer):
    return (f"devflow review-memory record --workspace {os.path.basename(pointer['workspace'])} --pr {pointer['key']} "
            f"--input <file.json>")


def journal(payload):
    pointer = find_pointer(payload.get("session_id"))
    if not pointer:
        return None
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    if not is_investigation(tool, tool_input, pointer):
        return None
    entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": tool}
    if payload.get("agent_id"):
        entry["agent"] = str(payload["agent_id"])[:200]
    if not writes(tool):
        entry = fit(entry, tool_input)
    number = append(pointer["folder"], entry)
    if number is None:
        return "journal: not recorded"
    if "agent" in entry:
        return f"journal #{number}"
    try:
        count = calls_since_record(pointer["folder"], read_state(pointer))
    except (OSError, ValueError, AttributeError):
        return f"journal #{number}"
    context = f"journal #{number} ({count} investigation calls since the last record)"
    if count >= CHECKPOINT["warn"]:
        left = max(CHECKPOINT["block"] - count, 0)
        context += (f". Record what these calls showed now (facts, searches, reproductions with their journal ids): "
                    f"`{record_command(pointer)}`; after {left} more call(s) without a record the gate blocks "
                    f"investigation.")
    return context


def tool_path(tool_input, cwd):
    path = tool_input.get("file_path") or tool_input.get("path") or cwd
    if not isinstance(path, str) or not path:
        return None
    path = os.path.expanduser(path)
    if not os.path.isabs(path) and isinstance(cwd, str) and cwd:
        path = os.path.join(cwd, path)
    return os.path.abspath(path)


def private_workspace_read(tool, path, workspace):
    if inside(workspace, path) and (tool != "Read" or path == os.path.abspath(workspace)):
        return True
    if not inside(path, workspace):
        return False
    first = os.path.relpath(path, workspace).split(os.sep)[0]
    return not (first in LOCKS["open_folders"] or first.startswith(LOCKS["review_prefix"]))


def comments_locked(state, pointer):
    comments = state.get("comments")
    if isinstance(comments, dict) and "released" in comments:
        return not comments["released"]
    return os.path.exists(os.path.join(pointer["folder"], LOCKS["comments_file"]))


def gh_reads_comments(words):
    words = command_words(words)
    if not words or os.path.basename(words[0]) != "gh":
        return False
    if words[1:3] in (["pr", "view"], ["issue", "view"]):
        fields = [words[i + 1] for i, w in enumerate(words[:-1]) if w == "--json"]
        fields += [w.split("=", 1)[1] for w in words if w.startswith("--json=")]
        return any(w in ("-c", "--comments") for w in words) or \
            any(LOCKS["comment_fields"].intersection(f.split(",")) for f in fields)
    if words[1:2] == ["api"]:
        return any(LOCKS["comments_endpoint"].search(w) for w in words[2:] if not w.startswith("-"))
    return False


def shell_reads_comments(command):
    segments = shell_segments(command)
    if segments is None:
        return bool(LOCKS["unparsed_gh"].search(command))
    return any(gh_reads_comments(stage["words"]) for stages in segments for stage in stages)


def independence(payload, pointer, state):
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input")
    workspace = os.path.basename(pointer["workspace"])
    release = f"devflow review-memory comments --workspace {workspace} --pr {pointer['key']}"
    locked_message = (f"Blocked: the comments of other reviewers are locked until every question of the review has an "
                      f"answer, so they cannot shape the first round. Answer the questions, then `{release}` releases "
                      f"them; until then neither {LOCKS['comments_file']} nor `gh pr view --comments` or `gh api "
                      f".../comments` is read.\n")
    locked = comments_locked(state, pointer)
    if tool == "Bash":
        return locked_message if locked and shell_reads_comments(str(tool_input.get("command") or "")) else None
    if tool not in INVESTIGATION["path_tools"]:
        return None
    path = tool_path(tool_input, payload.get("cwd"))
    if not path:
        return None
    if private_workspace_read(tool, path, pointer["workspace"]):
        message = (f"Blocked: the first round of the review is independent, from the pull request alone, so the files "
                   f"of the change's workspace ({pointer['workspace']}) are not read while the review is open: only "
                   f"the review folders ({LOCKS['review_prefix']}*/) and scripts/ are. Look for the answer in the pull "
                   f"request, the code or the data; if only the author knows it, record it as a question.")
        if tool != "Read" and not (tool_input.get("path") or tool_input.get("file_path")):
            message += (f" This {tool} has no `path`, so it searches the current folder ({path}), which holds the "
                        f"workspace: pass `path` with the folder to search (the repository).")
        return message + "\n"
    if locked and tool != "Glob" and inside(os.path.join(pointer["folder"], LOCKS["comments_file"]), path):
        return locked_message
    return None


def checkpoint(payload, pointer, state):
    if payload.get("agent_id"):
        return None
    count = calls_since_record(pointer["folder"], state)
    if count < CHECKPOINT["block"]:
        return None
    return (f"Blocked: {count} investigation calls of this session since the last record (the limit is "
            f"{CHECKPOINT['block']}). The review is recorded while it is investigated, not at the end: record what "
            f"these calls showed before the next one, with `{record_command(pointer)}`: facts (with `journal`, the ids "
            f"the hook returned as `journal #N`), searches, reproductions, checks or points. A record lets "
            f"investigation go on; calls of subagents do not count.\n")


def gate(payload):
    pointer = find_pointer(payload.get("session_id"))
    if not pointer or not isinstance(payload.get("tool_name"), str) or not isinstance(payload.get("tool_input"), dict):
        return None
    state = read_state(pointer)
    if state.get("closed"):
        return None
    message = independence(payload, pointer, state)
    if message:
        return message
    if not is_investigation(payload.get("tool_name"), payload.get("tool_input"), pointer):
        return None
    waiting = [item for item in state["items"] if not item["kind"]]
    if not waiting:
        return checkpoint(payload, pointer, state)
    workspace = os.path.basename(pointer["workspace"])
    base = f"devflow review-memory %s --workspace {workspace} --pr {pointer['key']}"
    return (f"Blocked: {len(waiting)} collected item(s) of the open review are not classified yet. The review records "
            f"what the pull request says before anything is investigated, so every investigation call (shell, file "
            f"reads and searches, web, connectors) waits until each item is a claim, a decision or a context. "
            f"Classify them now: `{base % 'pending'}` lists them, `{base % 'show'}` shows them whole, and "
            f"`{base % 'classify'} --input <file.json>` records them, with a list of {{item, kind}} written to a file "
            f"first (a classification needs only the text of the pull request, which is already in the review). "
            f"If this review was left behind, `{base % 'abandon'}` releases this session.\n")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("journal", "gate") or not any_pointer():
        return
    try:
        payload = json.loads(sys.stdin.read() or "null")
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    try:
        message = journal(payload) if mode == "journal" else gate(payload)
    except Exception:
        return
    if message and mode == "journal":
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}))
    elif message:
        sys.stderr.write(message)
        sys.exit(2)


if __name__ == "__main__":
    main()
