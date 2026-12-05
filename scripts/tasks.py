#!/usr/bin/env python3
"""devflow Tasks: create and close the Task files of a workspace (rules in references/tasks.md).

Usage:
  python3 tasks.py create --workspace <folder or id> --input <tasks.json> [--finish]
  python3 tasks.py close --workspace <folder or id> --task <N-slug>

create reads a JSON list of Tasks (never text from arguments):
  [{"title": "...", "slug": "kebab-case", "description": "...", "depends_on": ["slug" or "N-slug"],
    "paths": ["/abs/path"], "sections": {"<heading of the template>": "markdown", ...}}]
Section names are the headings of templates/issue/<language>/task.md (e.g. "Contexto", "O que" in pt-BR).
It numbers after the highest existing Task (never 1), writes each file from the template, adds
`- [ ] [[N-slug]]` to the Planning's checklist and a **Plan** (first Tasks) or **Replan** entry on top of log.md.
--finish sets the Planning's status to done. Everything is validated before the first write: all or nothing.

close sets a Task's status to done and timestamp to today, and ticks its box in the Planning. No log entry.

The workspace is a folder, or an id under <vault>/issues/ (~/.config/devflow/config.json gives vault and language).
Every Task, the Planning included, is a file in <workspace>/tasks/; log.md stays at the workspace root.
Prints one line per file created or changed; warnings go to stderr. Standard library only.
"""
import argparse
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_FOLDER = "tasks"
TASK_FILE = re.compile(r"^(\d+)-(.+)\.md$")
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CHECKBOX = re.compile(r"^- \[[ xX]\] \[\[")
LOG_WORDS = {"pt-BR": ("Task criada", "Tasks criadas"), "en": ("Task created", "Tasks created")}


def fail(message):
    sys.exit(f"tasks: {message}")


def today():
    return datetime.date.today().isoformat()


def config():
    path = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        fail("devflow is not set up (run /devflow:setup)")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def split(text):
    """(frontmatter lines, body) of a markdown file; ([], text) without frontmatter."""
    if not text.startswith("---\n"):
        return [], text
    end = text.find("\n---\n", 3)
    if end < 0:
        return [], text
    return text[4:end].split("\n"), text[end + 5:]


def join(lines, body):
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def field(lines, name):
    """A frontmatter scalar, quoted or not."""
    for line in lines:
        if line.startswith(name + ":"):
            value = line[len(name) + 1:].strip()
            return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value
    return None


def set_field(lines, name, value):
    return [f"{name}: {value}" if line.startswith(name + ":") else line for line in lines]


def tasks_of(folder):
    """{number: (file name, frontmatter lines, body)} of every Task file (type: Task) in the tasks folder."""
    found = {}
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        match = TASK_FILE.match(name)
        if match:
            lines, body = split(read(os.path.join(folder, name)))
            if field(lines, "type") == "Task":
                found[int(match.group(1))] = (name, lines, body)
    return found


def slug_of(name):
    return TASK_FILE.match(name).group(2)


def headings(body):
    return [line[2:].strip() for line in body.split("\n") if line.startswith("# ")]


def criteria_heading(task_sections):
    """The acceptance criteria heading: the fifth section of task.md in every language (Context, What, How, Why, criteria)."""
    return task_sections[4]


def repository(path):
    """The folder holding .git above an existing path, else the path's last part."""
    folder = os.path.abspath(path)
    while os.path.exists(folder):
        if os.path.exists(os.path.join(folder, ".git")):
            return os.path.basename(folder)
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return os.path.basename(os.path.normpath(path))


def add_box(body, name, criteria):
    """The Planning body with `- [ ] [[name]]` after its last checklist item, or at the end of its criteria section."""
    lines = body.split("\n")
    item = f"- [ ] [[{name}]]"
    boxes = [i for i, line in enumerate(lines) if CHECKBOX.match(line)]
    if boxes:
        lines.insert(boxes[-1] + 1, item)
        return "\n".join(lines)
    start = next((i for i, line in enumerate(lines) if line.startswith("# ") and line[2:].strip() == criteria), None)
    if start is None:
        fail(f"the Planning has no checklist and no '# {criteria}' section")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("# ")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    gap_after = [""] if end < len(lines) and lines[end].startswith("# ") else []
    lines[end:end] = ["", item] + gap_after
    return "\n".join(lines)


def tick_box(body, name):
    box = f"- [ ] [[{name}]]"
    return "\n".join("- [x] " + line[6:] if line == box else line for line in body.split("\n"))


def find_workspace(value, cfg):
    if os.path.isdir(value):
        return value
    vault = cfg.get("vault")
    if vault and os.path.isdir(os.path.join(vault, "issues", value)):
        return os.path.join(vault, "issues", value)
    fail(f"workspace not found: {value}")


def planning_of(tasks):
    if 1 not in tasks:
        fail(f"no Planning ({TASKS_FOLDER}/1-<planning>.md): create it first from templates/issue/<language>/planning.md")
    return tasks[1]


def load_input(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except OSError as error:
        fail(f"cannot read {path}: {error}")
    except ValueError as error:
        fail(f"invalid JSON in {path}: {error}")
    if not isinstance(data, list) or not data:
        fail("the input must be a non-empty JSON list of Tasks")
    return data


def check_shape(task, where, sections):
    """Errors in one input Task that do not depend on the workspace."""
    if not isinstance(task, dict):
        return [f"{where}: not an object"]
    errors = []
    if not isinstance(task.get("slug"), str) or not SLUG.match(task["slug"]):
        errors.append(f"{where}: slug {task.get('slug')!r} is not kebab-case (a-z, 0-9, hyphens)")
    if not isinstance(task.get("title"), str) or not task["title"].strip():
        errors.append(f"{where}: title is missing")
    if not isinstance(task.get("description", ""), str):
        errors.append(f"{where}: description must be a string")
    for key in ("depends_on", "paths"):
        value = task.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            errors.append(f"{where}: {key} must be a list of strings")
    given = task.get("sections", {})
    if not isinstance(given, dict) or not all(isinstance(v, str) for v in given.values()):
        errors.append(f"{where}: sections must be an object of strings")
    elif set(given) - set(sections):
        errors.append(f"{where}: unknown sections {sorted(set(given) - set(sections))} (the template has {sections})")
    return errors


def render(task, links, template_lines, sections):
    lines = template_lines
    for key, value in (("title", json.dumps(task["title"].strip(), ensure_ascii=False)),
                       ("description", json.dumps(task.get("description", "").strip(), ensure_ascii=False)),
                       ("status", "todo"),
                       ("depends_on", json.dumps(links, ensure_ascii=False)),
                       ("paths", json.dumps(task.get("paths", []), ensure_ascii=False)),
                       ("timestamp", today())):
        lines = set_field(lines, key, value)
    given = task.get("sections", {})
    blocks = []
    for heading in sections:
        content = given.get(heading, "").replace("\r\n", "\n").strip()
        blocks.append(f"# {heading}\n\n{content}\n" if content else f"# {heading}\n")
    return join(lines, "\n" + "\n".join(blocks))


def log_entry(log, kind, count, repos, language):
    one, many = LOG_WORDS.get(language, LOG_WORDS["en"])
    where = f" ({', '.join(repos)})" if repos else ""
    entry = f"## {today()}\n\n**{kind}**: {count} {one if count == 1 else many}{where}.\n"
    head, _, rest = log.partition("\n")
    return head + "\n\n" + entry + ("\n" + rest.lstrip("\n") if rest.strip() else "")


def create(args):
    cfg = config()
    language = cfg.get("language") or "en"
    workspace = find_workspace(args.workspace, cfg)
    folder = os.path.join(workspace, TASKS_FOLDER)
    template = os.path.join(ROOT, "templates", "issue", language, "task.md")
    if not os.path.exists(template):
        fail(f"no Task template for language {language}")
    template_lines, template_body = split(read(template))
    sections = headings(template_body)
    batch = load_input(args.input)
    tasks = tasks_of(folder)
    planning_name, planning_lines, planning_body = planning_of(tasks)
    existing = {slug_of(name): (name, lines) for name, lines, _ in tasks.values()}
    existing_names = {name[:-3] for name, _ in existing.values()}

    errors, warnings, new_names = [], [], {}
    number = max(tasks)
    for i, task in enumerate(batch, 1):
        where = f"Task {i} of the input"
        shape = check_shape(task, where, sections)
        errors += shape
        if shape:
            continue
        slug = task["slug"]
        if slug in existing:
            name, lines = existing[slug]
            done = " (status done: never rewritten)" if field(lines, "status") == "done" else ""
            errors.append(f"{where}: slug {slug} already exists in {name}{done}")
        elif slug in new_names:
            errors.append(f"{where}: slug {slug} repeated in the input")
        else:
            number += 1
            new_names[slug] = f"{number}-{slug}"

    files = {}
    for task in batch:
        if check_shape(task, "", sections) or new_names.get(task["slug"]) is None:
            continue
        name = new_names[task["slug"]]
        links = []
        for dep in task.get("depends_on", []):
            target = new_names.get(dep) or (existing[dep][0][:-3] if dep in existing else None) \
                or (dep if dep in existing_names else None)
            if not target:
                errors.append(f"{name}: depends_on {dep!r} is not a Task of the workspace or of the input")
            elif target != name:
                links.append(f"[[{target}]]")
        for path in task.get("paths", []):
            if not os.path.exists(path):
                warnings.append(f"{name}: path does not exist on this machine: {path}")
        path = os.path.join(folder, name + ".md")
        if os.path.exists(path):
            errors.append(f"{name}.md already exists")
        files[path] = render(task, links, template_lines, sections)
    if errors:
        fail("nothing was written:\n  " + "\n  ".join(errors))

    for name in new_names.values():
        planning_body = add_box(planning_body, name, criteria_heading(sections))
    if args.finish:
        planning_lines = set_field(planning_lines, "status", "done")
    files[os.path.join(folder, planning_name)] = join(planning_lines, planning_body)
    log_path = os.path.join(workspace, "log.md")
    log = read(log_path) if os.path.exists(log_path) else "# Log\n"
    repos = sorted({repository(p) for task in batch for p in task.get("paths", [])})
    files[log_path] = log_entry(log, "Plan" if len(tasks) == 1 else "Replan", len(new_names), repos, language)

    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for path, text in files.items():
        verb = "updated" if os.path.exists(path) else "created"
        write(path, text)
        print(f"{verb}: {os.path.abspath(path)}")


def close(args):
    folder = os.path.join(find_workspace(args.workspace, config()), TASKS_FOLDER)
    tasks = tasks_of(folder)
    planning_name, planning_lines, planning_body = planning_of(tasks)
    wanted = args.task[:-3] if args.task.endswith(".md") else args.task
    match = [entry for entry in tasks.values() if wanted in (entry[0][:-3], slug_of(entry[0]))]
    if len(match) != 1:
        fail(f"no single Task {wanted} in {folder}")
    name, lines, body = match[0]
    if name == planning_name:
        fail("the Planning is closed with create --finish, not close")
    changed = []
    if field(lines, "status") != "done":
        lines = set_field(set_field(lines, "status", "done"), "timestamp", today())
        changed.append((os.path.join(folder, name), join(lines, body)))
    ticked = tick_box(planning_body, name[:-3])
    if ticked != planning_body:
        changed.append((os.path.join(folder, planning_name), join(planning_lines, ticked)))
    elif f"- [x] [[{name[:-3]}]]" not in planning_body:
        print(f"warning: {name[:-3]} is not in the Planning's checklist", file=sys.stderr)
    for path, text in changed:
        write(path, text)
        print(f"updated: {os.path.abspath(path)}")
    if not changed:
        print(f"unchanged: {name} was already done")


def main():
    parser = argparse.ArgumentParser(description="Create and close devflow Tasks (references/tasks.md).")
    sub = parser.add_subparsers(dest="command", required=True)
    create_parser = sub.add_parser("create", help="create Tasks from a JSON list")
    create_parser.add_argument("--workspace", required=True)
    create_parser.add_argument("--input", required=True)
    create_parser.add_argument("--finish", action="store_true", help="set the Planning's status to done")
    close_parser = sub.add_parser("close", help="close one Task")
    close_parser.add_argument("--workspace", required=True)
    close_parser.add_argument("--task", required=True)
    args = parser.parse_args()
    if args.command == "create":
        create(args)
    else:
        close(args)


if __name__ == "__main__":
    main()
