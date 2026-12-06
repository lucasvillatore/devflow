#!/usr/bin/env python3
"""devflow audit: the measured facts of the workflow, per part (skill, agent, hook), from Claude Code sessions.

Usage:
  python3 audit.py --projects <~/.claude/projects/<folder>> --out <folder>
                   [--since YYYY-MM-DD] [--workspace <Issue workspace>]
                   [--big-output-kb 50] [--min-repeats 3] [--max-sequence 3] [--top 30]

Reads every <session>.jsonl of the folder and every <session>/subagents/agent-*.jsonl with its meta.json. Read-only.
Lines repeat across files (a forked session copies its parent's history), so a line counts once by uuid and a
request once by requestId. Usage keeps four numbers: input, cache creation, cache read, output.

Parts:
  skill window   from a command the user typed (<command-name>) or a Skill call to the next one in the same session;
                 "(none)" holds what runs outside any skill. A window's cost adds the agents launched in it (by the
                 meta.json toolUseId; an agent launched by an agent follows its parent).
  agent          by meta.json agentType.
  hook           a blocked call (permissionDecision reject from a hook), keyed by tool and the start of the message.

Per part: requests and usage, human turns (turnOrigin human), interruptions ([Request interrupted), refusals
(the user rejected the tool use, or a classifier denied it), hook blocks, tool results above --big-output-kb, and
the plugin hashes (devflow/<hash12> in the paths) seen in each window.

Candidates:
  script  sequences of 2..--max-sequence consecutive shell commands (Bash, PowerShell) of one file that repeat at
          least --min-repeats times, and single commands of several steps that repeat as much, after heredoc
          bodies are dropped and arguments become <arg> (program, subcommand, flags and script names stay).
          Sequences of reads only (cat, sed -n, grep...) and a sequence inside a longer one with the same count are
          dropped.
  hook    shell commands that write a Task file (tasks/<file>.md, or a relative .md after cd into tasks/) through a
          heredoc, >, >>, tee, sed -i or Set-Content/Add-Content/Out-File without tasks.py. Reads do not count.

--workspace adds the Tasks: status, moves outside the allowed order in the History, the agents whose prompt names
tasks/<N-slug> with their usage (split evenly when a prompt names several Tasks), and whether a task-reviewer ran
for a Task at code-review or later. The Planning (Task 1) reopens legally, so it has no jumps.
skill_runs in the JSON lists each window: skill, session, start and the first plugin hash seen in it.

Writes <out>/audit.json and <out>/audit.md (in the language of ~/.config/devflow/config.json). Evidence is the
session id, the start of a command without heredoc bodies and the first 80 characters of a hook's block message:
tool output is never copied. Standard library only.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import task_guard as guard
import tasks as t

USAGE = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
NONE = "(none)"
HASH = re.compile(r"devflow[/\\]+([0-9a-f]{12})(?![0-9a-f])")
COMMAND = re.compile(r"<command-name>/?([^<]+)</command-name>")
HOOK_ERROR = re.compile(r"PreToolUse:(\S+) hook error: (.{0,80})", re.S)
USER_REJECTED = "The user doesn't want to proceed"
SCRIPT_FILE = re.compile(r"\.(py|sh|ps1|js|mjs|ts)$")
WORD = re.compile(r"^[a-z][a-z0-9-]*$")
FLAG = re.compile(r"^(--?[A-Za-z][\w-]*)")
MOVE = re.compile(r"([a-z-]+) → ([a-z-]+)")
BACK = {"code-review", "ready-for-test", "testing"}
READER = re.compile(r"^(cat|head|tail|grep|rg|ls|wc|find|tree|Get-Content|Get-ChildItem|sed -n)\b")

WORDS = {
    "pt-BR": {
        "title": "Audit do devflow", "period": "Período", "since": "desde", "all": "todas as sessões",
        "sources": "Fontes", "sessions": "sessões principais", "agents": "sessões de agente",
        "cost": "Custo em tokens", "part": "Parte", "requests": "Requisições", "input": "Entrada",
        "cache_creation": "Criação de cache", "cache_read": "Leitura de cache", "output": "Saída",
        "main": "Sessão principal", "agent_total": "Agentes", "orchestration": "Fração de orquestração",
        "skills": "Placar por skill", "skill": "Skill", "runs": "Execuções",
        "with_agents": "os tokens somam os agentes lançados na janela da skill",
        "friction": "Intervenções por skill", "human": "Turnos humanos", "interruptions": "Interrupções",
        "refusals": "Recusas", "blocks": "Bloqueios de hook", "versions": "Versões do plugin",
        "agent_types": "Custo por agente", "agent": "Agente", "none": "(sem skill)",
        "hooks": "Bloqueios de hook", "message": "Mensagem", "tool": "Ferramenta",
        "big": "Saídas acima de {kb} KB", "session": "Sessão", "size": "Tamanho (KB)",
        "plugin": "Versões do plugin por chamada", "hash": "Hash", "first": "Primeira", "last": "Última",
        "calls": "Linhas", "script_candidates": "Candidatos a script: sequências repetidas",
        "sequence": "Sequência", "repeats": "Repetições", "files": "Arquivos de sessão",
        "hook_candidates": "Candidatos a hook: escrita em tasks/ sem tasks.py", "command": "Comando",
        "tasks": "Tasks", "task": "Task", "status": "Status", "jumps": "Saltos no Histórico",
        "reviewer": "task-reviewer rodou", "linked": "Agentes ligados", "nothing": "Nada encontrado.",
        "yes": "sim", "no": "não", "missing_reviewer": "sem task-reviewer", "image": "com imagem",
        "target": "Arquivo", "shared": "dividido com outras Tasks",
    },
    "en": {
        "title": "devflow audit", "period": "Period", "since": "since", "all": "every session",
        "sources": "Sources", "sessions": "main sessions", "agents": "agent sessions",
        "cost": "Token cost", "part": "Part", "requests": "Requests", "input": "Input",
        "cache_creation": "Cache creation", "cache_read": "Cache read", "output": "Output",
        "main": "Main session", "agent_total": "Agents", "orchestration": "Orchestration share",
        "skills": "Scoreboard per skill", "skill": "Skill", "runs": "Runs",
        "with_agents": "tokens include the agents launched in the skill window",
        "friction": "Interventions per skill", "human": "Human turns", "interruptions": "Interruptions",
        "refusals": "Refusals", "blocks": "Hook blocks", "versions": "Plugin versions",
        "agent_types": "Cost per agent", "agent": "Agent", "none": "(no skill)",
        "hooks": "Hook blocks", "message": "Message", "tool": "Tool",
        "big": "Outputs above {kb} KB", "session": "Session", "size": "Size (KB)",
        "plugin": "Plugin versions per call", "hash": "Hash", "first": "First", "last": "Last",
        "calls": "Lines", "script_candidates": "Script candidates: repeated sequences",
        "sequence": "Sequence", "repeats": "Repeats", "files": "Session files",
        "hook_candidates": "Hook candidates: writes to tasks/ without tasks.py", "command": "Command",
        "tasks": "Tasks", "task": "Task", "status": "Status", "jumps": "Jumps in the History",
        "reviewer": "task-reviewer ran", "linked": "Linked agents", "nothing": "Nothing found.",
        "yes": "yes", "no": "no", "missing_reviewer": "no task-reviewer", "image": "with image",
        "target": "File", "shared": "split with other Tasks",
    },
}


def language():
    try:
        with open(os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json"), encoding="utf-8") as f:
            return json.load(f).get("language") or "en"
    except (OSError, ValueError):
        return "en"


def usage():
    return dict.fromkeys(USAGE, 0)


def add(total, part):
    for key in USAGE:
        total[key] += part.get(key) or 0


def new_part():
    return {"runs": 0, "sessions": set(), "requests": 0, "usage": usage(), "agent_requests": 0,
            "agent_usage": usage(), "agents": collections.Counter(), "human_turns": 0, "interruptions": 0,
            "refusals": 0, "hook_blocks": 0, "big_outputs": 0, "plugin_versions": set()}


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def shape(command):
    """The command with its arguments replaced by <arg>; cd and echo segments dropped; '' when nothing is left."""
    out = []
    for segment in guard.SEGMENT.split(guard.shell_text(command)):
        tokens = [x.strip("\"'") for x in segment.split()]
        while tokens and re.match(r"^\w+=", tokens[0]):
            tokens.pop(0)
        if not tokens or tokens[0] in ("cd", "echo", "Set-Location", "Write-Host"):
            continue
        words = [os.path.basename(tokens[0].replace("\\", "/")) or tokens[0]]
        for i, token in enumerate(tokens[1:], 1):
            flag = FLAG.match(token)
            if flag:
                word = flag.group(1)
            elif token.startswith("<<") or token == "-":
                word = "<<EOF" if token.startswith("<<") else "-"
            elif SCRIPT_FILE.search(token):
                word = os.path.basename(token.replace("\\", "/"))
            elif (i == 1 or SCRIPT_FILE.search(words[-1])) and WORD.match(token):
                word = token
            else:
                word = "<arg>"
            if not (word == "<arg>" and words[-1] == "<arg>"):
                words.append(word)
        out.append(" ".join(words))
    return " && ".join(out)


def task_write(command):
    """The Task file a shell command writes without tasks.py (task_guard's shell rule, without the Vault), or None."""
    for folder, target in guard.shell_writes(command):
        target = target.replace("\\", "/")
        in_tasks = folder is not None and folder.replace("\\", "/").rstrip("/").endswith("tasks")
        if target.endswith(".md") and (guard.UNRESOLVED_TASK.search(target) or (in_tasks and "/" not in target)):
            return target
    return None


def lines_of(path, since, seen):
    """The (raw, parsed) lines of a file not seen before (by uuid) and not older than since."""
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            uuid = line.get("uuid")
            if uuid:
                if uuid in seen:
                    continue
                seen.add(uuid)
            if since and (line.get("timestamp") or "9") < since:
                continue
            yield raw, line


class Window:
    """The skill window open in a main session; calling it gives that part's counters."""

    def __init__(self, store, runs):
        self.store, self.runs, self.name, self.run = store, runs, NONE, None

    def open(self, name, session, stamp):
        name = (name or "").lstrip("/") or NONE
        if name != self.name:
            self.name = name
            self.store[name]["runs"] += 1
            self.store[name]["sessions"].add(session)
            self.run = {"skill": name, "session": session, "start": stamp, "plugin": None}
            self.runs.append(self.run)

    def __call__(self):
        return self.store[self.name]


class Fixed(Window):
    """An agent file: every fact goes to its agent type."""

    def __init__(self, store, name):
        self.store, self.name, self.run = store, name, None

    def open(self, name, session, stamp):
        pass


class Audit:
    def __init__(self, big_bytes):
        self.big_bytes = big_bytes
        self.seen_lines, self.seen_requests = set(), set()
        self.totals = {"main": {"requests": 0, "usage": usage()}, "agents": {"requests": 0, "usage": usage()}}
        self.skills = collections.defaultdict(new_part)
        self.agents = collections.defaultdict(new_part)
        self.hooks = collections.defaultdict(lambda: {"main": 0, "agents": 0, "parts": collections.Counter()})
        self.big, self.writes, self.sequences = [], [], []
        self.versions = {}
        self.launches = {}
        self.agent_costs = {}
        self.runs = []
        self.sessions = self.agent_files = 0

    def scan(self, path, since, owner, where, session, launch=None):
        """One file. owner() is the part that receives each fact. Agent calls go to launches:
        tool_use id -> (skill window when launched from a main session, the launching agent's id, prompt)."""
        tools, shapes = {}, []
        for raw, line in lines_of(path, since, self.seen_lines):
            kind = line.get("type")
            for value in HASH.findall(raw.replace("\\\\", "/")):
                seen = self.versions.setdefault(value, {"first": line.get("timestamp"), "last": None, "lines": 0})
                seen["last"] = line.get("timestamp") or seen["last"]
                seen["lines"] += 1
                owner()["plugin_versions"].add(value)
                if owner.run and not owner.run["plugin"]:
                    owner.run["plugin"] = value
            decision = line.get("permissionDecision") or {}
            if decision.get("decision") == "reject":
                if decision.get("source") == "hook":
                    message = str(line.get("toolUseResult") or "")
                    match = HOOK_ERROR.search(message)
                    key = (match.group(1), " ".join(match.group(2).split())) if match else ("?", message[:80])
                    self.hooks[key][where] += 1
                    self.hooks[key]["parts"][owner.name] += 1
                    owner()["hook_blocks"] += 1
                else:
                    owner()["refusals"] += 1
            if kind == "assistant":
                self.assistant(line, owner, where, session, launch, tools, shapes)
            elif kind == "user":
                self.user(line, owner, where, session, tools)
        self.sequences.append((session, shapes))

    def assistant(self, line, owner, where, session, launch, tools, shapes):
        rid = line.get("requestId")
        if rid and rid not in self.seen_requests:
            self.seen_requests.add(rid)
            used = line["message"].get("usage") or {}
            self.totals[where]["requests"] += 1
            add(self.totals[where]["usage"], used)
            owner()["requests"] += 1
            add(owner()["usage"], used)
        for block in line["message"].get("content") or []:
            if block.get("type") != "tool_use":
                continue
            name, data = block.get("name"), block.get("input") or {}
            tools[block.get("id")] = name
            if name in ("Agent", "Task"):
                self.launches[block.get("id")] = (owner.name if where == "main" else None, launch,
                                                  data.get("prompt") or "")
            elif name in ("Bash", "PowerShell") and data.get("command"):
                form = shape(data["command"])
                if form:
                    shapes.append(form)
                target = task_write(data["command"])
                if target:
                    self.writes.append({"session": session, "part": owner.name, "target": target,
                                        "command": " ".join(guard.shell_text(data["command"]).split())[:160]})
            elif name == "Skill":
                owner.open(data.get("skill"), session, line.get("timestamp"))

    def user(self, line, owner, where, session, tools):
        content = line["message"].get("content")
        text = text_of(content)
        if text.startswith("[Request interrupted"):
            owner()["interruptions"] += 1
        elif line.get("turnOrigin") == "human" and (line.get("origin") or {}).get("kind") == "human":
            command = COMMAND.search(text)
            if command:
                owner.open(command.group(1), session, line.get("timestamp"))
            else:
                owner()["human_turns"] += 1
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            body = block.get("content")
            body = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
            if body.startswith(USER_REJECTED):
                owner()["refusals"] += 1
            size = len(body.encode("utf-8"))
            if size > self.big_bytes:
                owner()["big_outputs"] += 1
                images = isinstance(block.get("content"), list) and any(
                    isinstance(b, dict) and b.get("type") == "image" for b in block["content"])
                self.big.append({"session": session, "part": owner.name, "images": images,
                                 "tool": tools.get(block.get("tool_use_id"), "?"), "bytes": size})

    def window_of(self, launch):
        """The skill window an agent was launched in, following parent agents; (none) when unknown."""
        for _ in range(10):
            if launch not in self.launches:
                return NONE
            window, parent, _prompt = self.launches[launch]
            if window:
                return window
            launch = parent
        return NONE


def first_time(path):
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            stamp = re.search(r'"timestamp":\s*"([^"]+)"', raw)
            if stamp:
                return stamp.group(1)
    return "9"


def collect(projects, since, big_bytes):
    audit = Audit(big_bytes)
    for path in sorted(glob.glob(os.path.join(projects, "*.jsonl")), key=first_time):
        audit.sessions += 1
        audit.scan(path, since, Window(audit.skills, audit.runs), "main", os.path.basename(path)[:-6])
    for path in sorted(glob.glob(os.path.join(projects, "*", "subagents", "agent-*.jsonl")), key=first_time):
        try:
            with open(path[:-6] + ".meta.json", encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, ValueError):
            meta = {}
        kind, launch = meta.get("agentType") or "?", meta.get("toolUseId")
        session = os.path.basename(os.path.dirname(os.path.dirname(path)))
        totals = audit.totals["agents"]
        requests, before = totals["requests"], dict(totals["usage"])
        audit.agent_files += 1
        audit.agents[kind]["runs"] += 1
        audit.agents[kind]["sessions"].add(session)
        audit.scan(path, since, Fixed(audit.agents, kind), "agents", session, launch)
        spent = {k: totals["usage"][k] - before[k] for k in USAGE}
        audit.agent_costs[launch] = (kind, spent)
        skill = audit.skills[audit.window_of(launch)]
        skill["agent_requests"] += totals["requests"] - requests
        add(skill["agent_usage"], spent)
        skill["agents"][kind] += 1
    return audit


def repeated(sequences, min_repeats, max_len, top):
    counts, where = collections.Counter(), collections.defaultdict(set)
    for session, shapes in sequences:
        for size in range(1, max_len + 1):
            for i in range(len(shapes) - size + 1):
                key = tuple(shapes[i:i + size])
                if size == 1 and " && " not in key[0]:
                    continue
                counts[key] += 1
                where[key].add(session)
    kept = {k: v for k, v in counts.items() if v >= min_repeats
            and not all(READER.match(step) for shape_ in k for step in shape_.split(" && "))}
    covered = {k for k in kept for longer in kept if len(longer) > len(k) and kept[longer] == kept[k]
               and any(longer[i:i + len(k)] == k for i in range(len(longer) - len(k) + 1))}
    found = [{"sequence": list(k), "count": v, "sessions": len(where[k])} for k, v in kept.items() if k not in covered]
    return sorted(found, key=lambda x: (-x["count"] * len(x["sequence"]), -x["sessions"]))[:top]


def jumps_of(history):
    """The moves of a History section outside the order tasks.py allows."""
    found = []
    for line in history.split("\n"):
        moves = MOVE.findall(line)
        if not moves:
            continue
        old, new = moves[-1]
        allowed = new == t.FORWARD.get(old) or (new == "in-development" and old in BACK) \
            or (old == "code-review" and new == "ready-for-test") or (old == "testing" and new == "done")
        if old in t.STATUSES and new in t.STATUSES and not allowed:
            found.append(f"{old} → {new}")
    return found


def workspace_tasks(workspace, lang, audit):
    template = os.path.join(t.ROOT, "templates", "issue", lang, "task.md")
    if not os.path.exists(template):
        template = os.path.join(t.ROOT, "templates", "issue", "en", "task.md")
    history = t.headings(t.split(t.read(template))[1])[7]
    found = sorted(t.tasks_of(os.path.join(workspace, t.TASKS_FOLDER)).items())
    named = {}
    for launch, (_window, _parent, prompt) in audit.launches.items():
        prompt = prompt.replace("\\", "/")
        hits = [name[:-3] for _n, (name, _l, _b) in found
                if re.search(re.escape(f"tasks/{name[:-3]}") + r"(?![\w-])", prompt)]
        if hits and launch in audit.agent_costs:
            named[launch] = hits
    rows = []
    for number_, (name, lines, body) in found:
        status = t.field(lines, "status") or ""
        spent, kinds, shared = usage(), collections.Counter(), 0
        for launch, hits in named.items():
            if name[:-3] in hits:
                kind, cost = audit.agent_costs[launch]
                kinds[kind] += 1
                shared += len(hits) > 1
                add(spent, {k: round(v / len(hits)) for k, v in cost.items()})
        reviewed = any(k.endswith("task-reviewer") for k in kinds)
        late = status in t.STATUSES and t.STATUSES.index(status) >= t.STATUSES.index("code-review")
        jumps = [] if number_ == 1 else jumps_of(t.section_text(body, history))
        rows.append({"task": name[:-3], "status": status, "jumps": jumps, "agents": dict(kinds),
                     "shared_agents": shared, "usage": spent, "task_reviewer_ran": reviewed,
                     "missing_reviewer": late and not reviewed and number_ != 1})
    return rows


def number(value):
    return f"{value:,}".replace(",", ".")


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join([":--"] + ["--:"] * (len(head) - 1)) + " |"]
    return out + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]


def cells(used):
    return [number(used[k]) for k in USAGE]


def code(text):
    return f"`{text}`".replace("|", "\\|")


def markdown(report, w):
    tokens = [w["input"], w["cache_creation"], w["cache_read"], w["output"]]
    name = lambda n: w["none"] if n == NONE else n
    agents_of = lambda counter: ", ".join(f"{k} ×{v}" for k, v in sorted(counter.items())) or "-"
    period = f"{w['since']} {report['since']}" if report["since"] else w["all"]
    totals = report["totals"]
    out = [f"# {w['title']}", "", f"- {w['period']}: {period}",
           f"- {w['sources']}: {report['sources']['sessions']} {w['sessions']}, "
           f"{report['sources']['agent_files']} {w['agents']}", "", f"## {w['cost']}", ""]
    out += table([w["part"], w["requests"]] + tokens,
                 [[w["main"], number(totals["main"]["requests"])] + cells(totals["main"]["usage"]),
                  [w["agent_total"], number(totals["agents"]["requests"])] + cells(totals["agents"]["usage"]),
                  [w["orchestration"], ""] + [f"{report['orchestration'][k]:.0%}" for k in USAGE]])
    skills = sorted(report["skills"].items(), key=lambda kv: -(kv[1]["usage"]["output_tokens"]
                                                              + kv[1]["agent_usage"]["output_tokens"]))
    out += ["", f"## {w['skills']}", "", f"{w['with_agents'][0].upper()}{w['with_agents'][1:]}.", ""]
    out += table([w["skill"], w["runs"], w["requests"]] + tokens + [w["agent_total"]],
                 [[name(n), s["runs"], number(s["requests"] + s["agent_requests"])]
                  + cells({k: s["usage"][k] + s["agent_usage"][k] for k in USAGE}) + [agents_of(s["agents"])]
                  for n, s in skills])
    out += ["", f"## {w['friction']}", ""]
    out += table([w["skill"], w["human"], w["interruptions"], w["refusals"], w["blocks"], w["versions"]],
                 [[name(n), s["human_turns"], s["interruptions"], s["refusals"], s["hook_blocks"],
                   ", ".join(s["plugin_versions"]) or "-"] for n, s in skills])
    agents = sorted(report["agents"].items(), key=lambda kv: -kv[1]["usage"]["output_tokens"])
    out += ["", f"## {w['agent_types']}", ""]
    out += table([w["agent"], w["runs"], w["requests"]] + tokens + [w["blocks"], w["refusals"]],
                 [[n, a["runs"], number(a["requests"])] + cells(a["usage"]) + [a["hook_blocks"], a["refusals"]]
                  for n, a in agents]) if agents else [w["nothing"]]
    sections = [
        (w["hooks"], [w["tool"], w["message"], w["main"], w["agent_total"]],
         [[h["tool"], h["message"], h["main"], h["agents"]] for h in report["hook_blocks"]]),
        (w["big"].format(kb=report["thresholds"]["big_output_kb"]), [w["session"], w["part"], w["tool"], w["size"]],
         [[b["session"][:8], name(b["part"]), b["tool"] + (f" ({w['image']})" if b["images"] else ""), round(b["bytes"] / 1024)] for b in report["big_outputs"]]),
        (w["plugin"], [w["hash"], w["first"], w["last"], w["calls"]],
         [[h, v["first"], v["last"], v["lines"]] for h, v in report["plugin_versions"].items()]),
        (w["script_candidates"], [w["sequence"], w["repeats"], w["files"]],
         [["<br>".join(code(s) for s in c["sequence"]), c["count"], c["sessions"]]
          for c in report["candidates"]["script"]]),
        (w["hook_candidates"], [w["session"], w["part"], w["target"], w["command"]],
         [[c["session"][:8], name(c["part"]), code(c["target"]), code(c["command"])] for c in report["candidates"]["hook"]]),
    ]
    if "tasks" in report:
        sections.append((w["tasks"], [w["task"], w["status"], w["linked"], w["output"], w["reviewer"], w["jumps"]],
                         [[r["task"], r["status"] + (f" ({w['missing_reviewer']})" if r["missing_reviewer"] else ""),
                           agents_of(r["agents"]) + (f" ({r['shared_agents']} {w['shared']})" if r["shared_agents"] else ""),
                           number(r["usage"]["output_tokens"]),
                           w["yes"] if r["task_reviewer_ran"] else w["no"], ", ".join(r["jumps"]) or "-"]
                          for r in report["tasks"]]))
    for title, head, rows in sections:
        out += ["", f"## {title}", ""] + (table(head, rows) if rows else [w["nothing"]])
    return "\n".join(out) + "\n"


def plain(store):
    return {k: {**v, "sessions": len(v["sessions"]), "agents": dict(v["agents"]),
                "plugin_versions": sorted(v["plugin_versions"])} for k, v in store.items()}


def build(args):
    if not os.path.isdir(args.projects):
        sys.exit(f"audit: no folder {args.projects}")
    if args.workspace and not os.path.isdir(os.path.join(args.workspace, t.TASKS_FOLDER)):
        sys.exit(f"audit: no {t.TASKS_FOLDER}/ folder in {args.workspace}")
    audit = collect(args.projects, args.since, args.big_output_kb * 1024)
    totals = audit.totals
    whole = {k: totals["main"]["usage"][k] + totals["agents"]["usage"][k] for k in USAGE}
    report = {
        "projects": os.path.abspath(args.projects), "since": args.since,
        "thresholds": {"big_output_kb": args.big_output_kb, "min_repeats": args.min_repeats,
                       "max_sequence": args.max_sequence},
        "sources": {"sessions": audit.sessions, "agent_files": audit.agent_files},
        "totals": totals,
        "orchestration": {k: totals["main"]["usage"][k] / whole[k] if whole[k] else 0 for k in USAGE},
        "skills": plain(audit.skills), "skill_runs": audit.runs, "agents": plain(audit.agents),
        "hook_blocks": sorted(({"tool": k[0], "message": k[1], "main": v["main"], "agents": v["agents"],
                                "parts": dict(v["parts"])} for k, v in audit.hooks.items()),
                              key=lambda h: -(h["main"] + h["agents"])),
        "big_outputs": sorted(audit.big, key=lambda b: -b["bytes"]),
        "plugin_versions": dict(sorted(audit.versions.items(), key=lambda kv: kv[1]["first"] or "")),
        "candidates": {"script": repeated(audit.sequences, args.min_repeats, args.max_sequence, args.top),
                       "hook": audit.writes},
    }
    if args.workspace:
        report["tasks"] = workspace_tasks(args.workspace, language(), audit)
    return report


def main():
    parser = argparse.ArgumentParser(description="Measure the devflow workflow per part from Claude Code sessions.")
    parser.add_argument("--projects", required=True, help="a folder under ~/.claude/projects/")
    parser.add_argument("--out", required=True, help="the folder for audit.json and audit.md")
    parser.add_argument("--since", help="only lines from this date on (YYYY-MM-DD, UTC)")
    parser.add_argument("--workspace", help="an Issue workspace, for its Tasks")
    parser.add_argument("--big-output-kb", type=int, default=50)
    parser.add_argument("--min-repeats", type=int, default=3)
    parser.add_argument("--max-sequence", type=int, default=3)
    parser.add_argument("--top", type=int, default=30, help="how many script candidates to list")
    args = parser.parse_args()
    report = build(args)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "audit.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "audit.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(markdown(report, WORDS.get(language(), WORDS["en"])))
    blocks = [sum(h[k] for h in report["hook_blocks"]) for k in ("main", "agents")]
    print(f"{report['sources']['sessions']} sessions, {report['sources']['agent_files']} agents: "
          f"{report['totals']['main']['requests']} main requests, {report['totals']['agents']['requests']} agent "
          f"requests, hook blocks {blocks[0]} main + {blocks[1]} agents, "
          f"{len(report['candidates']['script'])} script candidates, {len(report['candidates']['hook'])} hook candidates")
    print(os.path.join(args.out, "audit.md"))


if __name__ == "__main__":
    main()
