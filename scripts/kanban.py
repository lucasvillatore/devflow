#!/usr/bin/env python3
"""Build the kanban page of a workspace's Tasks (templates/kanban/board.html), read-only.

Usage: python3 kanban.py --workspace <folder or id> [--out <file.html>] [--open]

Reads only <workspace>/index.md and <workspace>/tasks/*.md (type: Task), parsed with tasks.py: nothing is written by hand.
Columns are the Task statuses of references/tasks.md (tasks.STATUSES); a blocked Task stays in its column with a red band. Waves come from depends_on:
a Task without dependencies is wave 0, otherwise one more than its deepest dependency. Criteria and decisions
are counted inside their sections, found by position in templates/issue/<language>/task.md; the last review verdict
comes from the Review section and the time in the current column from the last line of the History section.
The dependency graph uses the colors of <vault>/knowledge/.kb/diagrams.md, the same as /devflow:draw.
Writes <workspace>/kanban.html unless --out is given. Labels follow the configured language. Standard library only.
"""
import argparse
import json
import os
import re
import sys
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tasks as t

TEMPLATE = os.path.join(t.ROOT, "templates", "kanban", "board.html")
LABELS = {
    "en": {"ready-for-development": "Ready for development", "in-development": "In development",
           "code-review": "Code review", "ready-for-test": "Ready for test", "testing": "Testing", "done": "Done",
           "blockedBy": "Blocked", "verdict": "Review", "since": "in this column for", "board": "Board",
           "deps": "Dependencies", "search": "Search Task", "repo": "Repository", "all": "All", "group": "Group by",
           "none": "Nothing", "wave": "Wave", "noDeps": "no dependency", "waits": "Waits for", "empty": "Nothing here",
           "noCriteria": "no criteria", "decisions": "dec.", "tasksDone": "Tasks done", "inProgress": "in development, review or test",
           "criteria": "criteria ticked", "status": "Status", "dependsOn": "Depends on", "blocks": "Blocks",
           "updated": "Updated", "close": "Close", "zoomIn": "Zoom in", "zoomOut": "Zoom out", "fit": "Fit",
           "noMermaid": "Mermaid did not load (no access to the CDN).",
           "legend": "Columns are waves, from depends_on. An arrow goes from a dependency to the Task that needs it.",
           "lDone": "Done", "lDoing": "In development, review or test", "lBlocked": "Blocked",
           "lWaiting": "Ready for development, waiting for a dependency", "lFree": "Ready for development, free to start", "lDashed": "Dashed arrow: the dependency is not done yet.",
           "generated": "generated"},
    "pt-BR": {"ready-for-development": "Pronta para desenvolver", "in-development": "Em desenvolvimento",
              "code-review": "Em revisão", "ready-for-test": "Pronta para testar", "testing": "Em teste",
              "done": "Concluída", "blockedBy": "Bloqueada", "verdict": "Revisão", "since": "nesta coluna há",
              "board": "Board",
              "deps": "Dependências", "search": "Buscar Task", "repo": "Repo", "all": "Todos", "group": "Agrupar",
              "none": "Nada", "wave": "Onda", "noDeps": "sem dependência", "waits": "Aguarda", "empty": "Nada aqui",
              "noCriteria": "sem critério", "decisions": "dec.", "tasksDone": "Tasks concluídas",
              "inProgress": "em desenvolvimento, revisão ou teste", "criteria": "critérios marcados", "status": "Status",
              "dependsOn": "Depende de", "blocks": "Bloqueia", "updated": "Atualizada", "close": "Fechar",
              "zoomIn": "Aproximar", "zoomOut": "Afastar", "fit": "Ajustar",
              "noMermaid": "O Mermaid não carregou (sem acesso ao CDN).",
              "legend": "Colunas são ondas, calculadas pelo depends_on. A seta vai da dependência para a Task que precisa dela.",
              "lDone": "Concluída", "lDoing": "Em desenvolvimento, revisão ou teste", "lBlocked": "Bloqueada",
              "lWaiting": "Pronta para desenvolver, aguarda dependência", "lFree": "Pronta para desenvolver, livre para começar",
              "lDashed": "Seta tracejada: a dependência ainda não está concluída.", "generated": "gerado em"},
}
CLASSDEF = {
    "ok": "fill:#d9f2e3,stroke:#1d7a46,color:#14301f",
    "bad": "fill:#fbe0dd,stroke:#b3261e,color:#3d1e1b",
    "wait": "fill:#fbeedf,stroke:#b4570e,color:#3a2817,stroke-dasharray: 4 3",
    "info": "fill:#e8eefb,stroke:#2456c9,color:#14213d",
}


def fail(message):
    sys.exit(f"kanban: {message}")


def list_field(lines, name):
    """A frontmatter list, inline JSON (`paths: ["a"]`, as tasks.py writes it) or a YAML block (`  - a`)."""
    value = t.field(lines, name)
    if value is None:
        return []
    if value.startswith("["):
        try:
            return [str(v) for v in json.loads(value)]
        except ValueError:
            return re.findall(r"\[\[[^\]]+\]\]", value)
    start = next(i for i, line in enumerate(lines) if line.startswith(name + ":"))
    items = []
    for line in lines[start + 1:]:
        match = re.match(r"\s+-\s+(.*)", line)
        if not match:
            break
        items.append(match.group(1).strip().strip("\"'"))
    return items


def section(body, heading):
    """The text under `# <heading>` up to the next `# `."""
    out, inside = [], False
    for line in body.split("\n"):
        if line.startswith("# "):
            inside = line[2:].strip() == heading
        elif inside:
            out.append(line)
    return "\n".join(out)


def last_verdict(review):
    found = re.findall(r"^## \d{4}-\d\d-\d\d \d\d:\d\d: (.+)$", review, re.M)
    return found[-1].strip() if found else ""


def read_tasks(folder, criteria, decisions, review, history):
    found = []
    for number, (name, lines, body) in sorted(t.tasks_of(folder).items()):
        status = t.check_status(name, lines)
        moves = re.findall(r"^- (\d{4}-\d\d-\d\d \d\d:\d\d) .*?(?:→|->)", section(body, history), re.M)
        deps = [int(n) for link in list_field(lines, "depends_on") for n in re.findall(r"\[\[(\d+)-", link)]
        ac, dec = section(body, criteria), section(body, decisions)
        found.append({
            "n": number, "file": name, "title": t.field(lines, "title") or name[:-3],
            "desc": t.field(lines, "description") or "", "status": status, "deps": deps,
            "repos": sorted({t.repository(p) for p in list_field(lines, "paths") if p}),
            "ac": [len(re.findall(r"^\s*- \[[xX]\]", ac, re.M)), len(re.findall(r"^\s*- \[[ xX]\]", ac, re.M))],
            "decisions": len(re.findall(r"^## ", dec, re.M)) or len(re.findall(r"^- ", dec, re.M)),
            "updated": t.field(lines, "timestamp") or "", "body": body.strip(),
            "blocked": t.field(lines, "blocked") or "", "verdict": last_verdict(section(body, review)),
            "since": moves[-1] if moves else (t.field(lines, "timestamp") or ""),
        })
    return found


def add_waves(tasks):
    by_n, depth = {task["n"]: task for task in tasks}, {}
    for task in tasks:
        missing = [d for d in task["deps"] if d not in by_n]
        if missing:
            print(f"warning: {task['file']} depends on Tasks that do not exist: {missing}", file=sys.stderr)
        task["deps"] = [d for d in task["deps"] if d in by_n]

    def wave(n, path):
        if n in path:
            fail("cycle in depends_on: " + " -> ".join(f"#{x}" for x in path[path.index(n):] + [n]))
        if n not in depth:
            depth[n] = 1 + max((wave(d, path + [n]) for d in by_n[n]["deps"]), default=-1)
        return depth[n]

    for task in tasks:
        task["wave"] = wave(task["n"], [])


def graph(tasks, wave_label):
    """Mermaid flowchart LR: one box per wave, an arrow from each dependency to the Task that needs it."""
    by_n, lines, used = {task["n"]: task for task in tasks}, ["flowchart LR"], {}
    for w in sorted({task["wave"] for task in tasks}):
        lines.append(f'  subgraph w{w}["{wave_label} {w}"]')
        for task in (x for x in tasks if x["wave"] == w):
            title = re.sub(r'["<>#`]', "", task["title"])
            lines.append(f'    t{task["n"]}["#{task["n"]}<br/>{title}"]')
            waiting = task["status"] == t.STATUSES[0] and any(by_n[d]["status"] != "done" for d in task["deps"])
            cls = ("bad" if task["blocked"] else "ok" if task["status"] == "done" else "wait" if waiting
                   else None if task["status"] == t.STATUSES[0] else "info")
            if cls:
                used.setdefault(cls, []).append(f't{task["n"]}')
        lines.append("  end")
    for task in tasks:
        for d in task["deps"]:
            lines.append(f'  t{d} {"-->" if by_n[d]["status"] == "done" else "-.->"} t{task["n"]}')
    lines += [f"  classDef {c} {CLASSDEF[c]}" for c in used]
    lines += [f'  class {",".join(nodes)} {c}' for c, nodes in used.items()]
    return "\n".join(lines)


def build(workspace, language):
    folder = os.path.join(workspace, t.TASKS_FOLDER)
    if not os.path.isdir(folder):
        fail(f"no {t.TASKS_FOLDER}/ folder in {workspace}")
    template = os.path.join(t.ROOT, "templates", "issue", language, "task.md")
    if not os.path.exists(template):
        template = os.path.join(t.ROOT, "templates", "issue", "en", "task.md")
    sections = t.headings(t.split(t.read(template))[1])
    tasks = read_tasks(folder, t.criteria_heading(sections), sections[5], sections[6], sections[7])
    if not tasks:
        fail(f"no Task in {folder}")
    add_waves(tasks)
    labels = LABELS.get(language, LABELS["en"])
    name = os.path.basename(os.path.normpath(workspace))
    index = os.path.join(workspace, "index.md")
    lines = t.split(t.read(index))[0] if os.path.exists(index) else []
    return {"workspace": name, "title": t.field(lines, "title") or name,
            "description": t.field(lines, "description") or "", "generated": t.today(), "labels": labels,
            "statuses": t.STATUSES, "tasks": tasks, "graph": graph(tasks, labels["wave"])}


def main():
    parser = argparse.ArgumentParser(description="Build the kanban page of a workspace's Tasks.")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--out", help="the page to write (default: <workspace>/kanban.html)")
    parser.add_argument("--open", action="store_true", help="open the page in the browser")
    args = parser.parse_args()
    cfg = t.config()
    workspace = t.find_workspace(args.workspace, cfg)
    data = build(workspace, cfg.get("language") or "en")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page, count = re.subn(r'(<script type="application/json" id="data">\n).*?(\n</script>)',
                          lambda m: m.group(1) + payload + m.group(2), t.read(TEMPLATE), count=1, flags=re.S)
    if count != 1:
        fail("data block not found in the template")
    out = os.path.abspath(args.out or os.path.join(workspace, "kanban.html"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t.write(out, page)
    print(f"{out} ({len(data['tasks'])} Tasks)")
    if args.open:
        webbrowser.open("file:///" + out.replace("\\", "/").lstrip("/"))


if __name__ == "__main__":
    main()
