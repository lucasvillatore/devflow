#!/usr/bin/env python3
"""devflow Tasks: the only writer of a workspace's Task files (rules in references/tasks.md).

Usage:
  python3 tasks.py planning --workspace <ws> [--input <planning.json>]
  python3 tasks.py create   --workspace <ws> --input <tasks.json> [--finish]
  python3 tasks.py status   --workspace <ws> --task <N-slug> --status in-development|code-review|testing [--input <reason.json>]
  python3 tasks.py review   --workspace <ws> --task <N-slug> --verdict approve|changes --input <review.json>
  python3 tasks.py check    --workspace <ws> --task <N-slug> --input <check.json>
  python3 tasks.py close    --workspace <ws> --task <N-slug>
  python3 tasks.py block    --workspace <ws> --task <N-slug> --input <reason.json>
  python3 tasks.py unblock  --workspace <ws> --task <N-slug>
  python3 tasks.py decide   --workspace <ws> --task <N-slug> --input <decision.json>
  python3 tasks.py edit     --workspace <ws> --task <N-slug> --input <edit.json> [--dry-run]
  python3 tasks.py migrate  --workspace <ws> [--dry-run]

Statuses, in order: ready-for-development, in-development, code-review, ready-for-test, testing, done.
Moves go one step forward; going back is allowed only from code-review or ready-for-test (a review asks for
changes) and from testing (a test failed, with a reason) to in-development. code-review is left only through review, testing only
through close or back to in-development. done is final. Blocked is a field (`blocked: "<reason>"`), not a status.

Text never comes from arguments, only from a JSON input file:
  planning: {"context": "markdown"}                       (optional; written into the Planning's Context)
  create:   [{"title", "slug", "description", "depends_on": [...], "paths": [...], "sections": {"<heading>": "markdown"}}]
  status:   {"reason": "..."}                             (required when going back from testing)
  review:   {"reviewer": "...", "findings": ["..."]}
  check:    {"criterion": <number, from 1>, "evidence": "..."}
  block:    {"reason": "..."}
  decide:   {"title": "...", "body": "markdown"}
  edit:     {"title"?: "...", "description"?: "...", "sections"?: {"<heading>": "markdown"}}
Section names are the headings of templates/issue/<language>/task.md (Contexto, O que... in pt-BR).

planning creates tasks/1-<planning>.md from the template (status in-development) or reopens a done Planning.
create numbers after the highest Task, writes each file, adds `- [ ] [[N-slug]]` to the Planning's checklist and a
**Plan** or **Replan** entry on top of log.md; --finish sets the Planning to done. check ticks one acceptance
criterion and writes its evidence under it (only in testing). close needs every criterion ticked, sets done and
ticks the Task's box in the Planning. review writes a dated entry in the Review section and moves the Task; a second review in ready-for-test that approves
only adds the entry.
decide appends to the Decisions section. edit replaces sections (never Decisions, Review or History, never a ticked
criterion) and prints the diff with --dry-run. Every status change appends a line to the History section.
migrate converts the old statuses (todo, doing, blocked). A refused command writes nothing.

The workspace is a folder, or an id under <vault>/issues/ (~/.config/devflow/config.json gives vault and language).
Prints one line per file created or changed; warnings go to stderr. Standard library only.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_FOLDER = "tasks"
TASK_FILE = re.compile(r"^(\d+)-(.+)\.md$")
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CHECKBOX = re.compile(r"^- \[[ xX]\] \[\[")
CRITERION = re.compile(r"^- \[([ xX])\] ")
STATUSES = ["ready-for-development", "in-development", "code-review", "ready-for-test", "testing", "done"]
FORWARD = {"ready-for-development": "in-development", "in-development": "code-review", "ready-for-test": "testing"}
OLD_STATUSES = {"todo": "ready-for-development", "doing": "in-development", "blocked": "in-development"}
WORDS = {
    "pt-BR": {"created": ("Task criada", "Tasks criadas"), "evidence": "Evidência", "approve": "aprovada",
              "changes": "pede mudança", "blocked": "bloqueada", "unblocked": "desbloqueada",
              "migrated": "migrada de", "was_blocked": "Estava bloqueada antes da migração: veja o corpo da Task."},
    "en": {"created": ("Task created", "Tasks created"), "evidence": "Evidence", "approve": "approved",
           "changes": "changes requested", "blocked": "blocked", "unblocked": "unblocked",
           "migrated": "migrated from", "was_blocked": "Was blocked before the migration: see the Task's body."},
}


def fail(message):
    sys.exit(f"tasks: {message}")


def today():
    return datetime.date.today().isoformat()


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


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


def put_field(lines, name, value):
    """set_field, or a new line after status when the field is missing."""
    if any(line.startswith(name + ":") for line in lines):
        return set_field(lines, name, value)
    at = next((i + 1 for i, line in enumerate(lines) if line.startswith("status:")), len(lines))
    return lines[:at] + [f"{name}: {value}"] + lines[at:]


def drop_field(lines, name):
    return [line for line in lines if not line.startswith(name + ":")]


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


def section_range(lines, heading):
    """(start, end) of the lines under `# <heading>`, end excluded; None when the heading is missing."""
    start = next((i for i, line in enumerate(lines) if line.startswith("# ") and line[2:].strip() == heading), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("# ")), len(lines))
    return start + 1, end


def section_text(body, heading):
    lines = body.split("\n")
    found = section_range(lines, heading)
    return "\n".join(lines[found[0]:found[1]]) if found else ""


def replace_section(body, heading, content):
    lines = body.split("\n")
    found = section_range(lines, heading)
    if found is None:
        fail(f"no '# {heading}' section")
    start, end = found
    gap_after = [""] if end < len(lines) else []
    content = content.replace("\r\n", "\n").strip()
    lines[start:end] = ([""] + content.split("\n") if content else []) + gap_after
    return "\n".join(lines)


def append_section(body, heading, text, separate=True):
    """The body with text added at the end of `# <heading>` (after a blank line unless separate is False and the
    section has content, as for list items), the section created at the end when missing."""
    lines = body.rstrip("\n").split("\n")
    found = section_range(lines, heading)
    if found is None:
        return "\n".join(lines) + f"\n\n# {heading}\n\n{text}\n"
    start, end = found
    last = end
    while last > start and not lines[last - 1].strip():
        last -= 1
    gap_after = [""] if last < len(lines) and end < len(lines) else []
    lead = [] if not separate and last > start else [""]
    lines[last:end] = lead + text.split("\n") + gap_after
    return "\n".join(lines) + "\n"


def add_box(body, name, criteria):
    """The Planning body with `- [ ] [[name]]` after its last checklist item, or at the end of its criteria section."""
    lines = body.split("\n")
    item = f"- [ ] [[{name}]]"
    boxes = [i for i, line in enumerate(lines) if CHECKBOX.match(line)]
    if boxes:
        lines.insert(boxes[-1] + 1, item)
        return "\n".join(lines)
    found = section_range(lines, criteria)
    if found is None:
        fail(f"the Planning has no checklist and no '# {criteria}' section")
    start, end = found
    while end > start and not lines[end - 1].strip():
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
        fail(f"no Planning ({TASKS_FOLDER}/1-<planning>.md): run `tasks.py planning` first")
    return tasks[1]


def load_input(path):
    try:
        with open(path, encoding="utf-8-sig") as handle:
            return json.load(handle)
    except OSError as error:
        fail(f"cannot read {path}: {error}")
    except ValueError as error:
        fail(f"invalid JSON in {path}: {error}")


def load_object(path, required=()):
    data = load_input(path) if path else {}
    if not isinstance(data, dict):
        fail("the input must be a JSON object")
    for key in required:
        if not isinstance(data.get(key), str) or not data[key].strip():
            fail(f"the input needs a non-empty string '{key}'")
    return data


def template(language, kind):
    path = os.path.join(ROOT, "templates", "issue", language, f"{kind}.md")
    if not os.path.exists(path):
        path = os.path.join(ROOT, "templates", "issue", "en", f"{kind}.md")
    return split(read(path))


class Workspace:
    """The workspace, its language and the Task template's section names."""

    def __init__(self, value):
        cfg = config()
        self.language = cfg.get("language") or "en"
        self.words = WORDS.get(self.language, WORDS["en"])
        self.path = find_workspace(value, cfg)
        self.folder = os.path.join(self.path, TASKS_FOLDER)
        self.template_lines, template_body = template(self.language, "task")
        self.sections = headings(template_body)
        self.criteria, self.decisions, self.review, self.history = (self.sections[4], self.sections[5],
                                                                    self.sections[6], self.sections[7])

    def tasks(self):
        return tasks_of(self.folder)

    def task(self, wanted):
        """(file name, frontmatter lines, body) of one Task, by N-slug, slug or file name."""
        wanted = wanted[:-3] if wanted.endswith(".md") else wanted
        match = [entry for entry in self.tasks().values() if wanted in (entry[0][:-3], slug_of(entry[0]))]
        if len(match) != 1:
            fail(f"no single Task {wanted} in {self.folder}")
        return match[0]

    def file(self, name):
        return os.path.join(self.folder, name)


def history(ws, body, line):
    return append_section(body, ws.history, f"- {now()} {line}", separate=False)


def move(ws, lines, body, current, target, note=""):
    lines = set_field(set_field(lines, "status", target), "timestamp", today())
    return lines, history(ws, body, f"{current} → {target}" + (f": {note}" if note else ""))


def save(path, lines, body, detail=""):
    write(path, join(lines, body))
    print(f"updated: {os.path.abspath(path)}" + (f" ({detail})" if detail else ""))


def check_status(name, lines):
    status = field(lines, "status")
    if status not in STATUSES:
        hint = " (run `tasks.py migrate`)" if status in OLD_STATUSES else ""
        fail(f"{name}: status {status!r} is not one of {STATUSES}{hint}")
    return status


def open_task(ws, wanted, allow_done=False):
    name, lines, body = ws.task(wanted)
    status = check_status(name, lines)
    if status == "done" and not allow_done:
        fail(f"{name} is done: a done Task is never changed (references/tasks.md)")
    return name, lines, body, status


def criteria_lines(body, heading):
    """[(line index in the body, ticked)] of the top-level acceptance criteria."""
    lines = body.split("\n")
    found = section_range(lines, heading)
    if not found:
        return []
    return [(i, CRITERION.match(lines[i]).group(1) != " ") for i in range(*found) if CRITERION.match(lines[i])]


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
    writable = sections[:5]
    if not isinstance(given, dict) or not all(isinstance(v, str) for v in given.values()):
        errors.append(f"{where}: sections must be an object of strings")
    elif set(given) - set(writable):
        errors.append(f"{where}: unknown or script-owned sections {sorted(set(given) - set(writable))} (writable: {writable})")
    return errors


def render(task, links, template_lines, sections):
    lines = template_lines
    for key, value in (("title", json.dumps(task["title"].strip(), ensure_ascii=False)),
                       ("description", json.dumps(task.get("description", "").strip(), ensure_ascii=False)),
                       ("status", STATUSES[0]),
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


def log_entry(log, kind, count, repos, words):
    one, many = words["created"]
    where = f" ({', '.join(repos)})" if repos else ""
    entry = f"## {today()}\n\n**{kind}**: {count} {one if count == 1 else many}{where}.\n"
    head, _, rest = log.partition("\n")
    return head + "\n\n" + entry + ("\n" + rest.lstrip("\n") if rest.strip() else "")


def planning(args):
    ws = Workspace(args.workspace)
    data = load_object(args.input)
    if "context" in data and not isinstance(data["context"], str):
        fail("'context' must be a string")
    tasks = ws.tasks()
    if 1 in tasks:
        name, lines, body = tasks[1]
        status = check_status(name, lines)
        if data.get("context"):
            fail("the Planning exists: change its sections with `tasks.py edit --task 1`")
        if status != "done":
            print(f"unchanged: {name} is {status}")
            return
        lines, body = move(ws, lines, body, status, "in-development")
        save(ws.file(name), lines, body, "reopened")
        return
    lines, body = template(ws.language, "planning")
    title = field(lines, "title") or "Planning"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower().encode("ascii", "ignore").decode()).strip("-") or "planning"
    index = os.path.join(ws.path, "index.md")
    paths = []
    if os.path.exists(index):
        index_lines = split(read(index))[0]
        start = next((i for i, line in enumerate(index_lines) if line.startswith("paths:")), None)
        if start is not None:
            for line in index_lines[start + 1:]:
                match = re.match(r"\s+-\s+(.*)", line)
                if not match:
                    break
                paths.append(match.group(1).strip().strip("\"'"))
    lines = set_field(set_field(set_field(lines, "status", "in-development"), "timestamp", today()),
                      "paths", json.dumps(paths, ensure_ascii=False))
    if data.get("context"):
        body = replace_section(body, headings(body)[0], data["context"])
    body = history(ws, body, f"→ in-development")
    os.makedirs(ws.folder, exist_ok=True)
    path = ws.file(f"1-{slug}.md")
    write(path, join(lines, body))
    print(f"created: {os.path.abspath(path)}")


def create(args):
    ws = Workspace(args.workspace)
    sections = ws.sections
    batch = load_input(args.input)
    if not isinstance(batch, list) or not batch:
        fail("the input must be a non-empty JSON list of Tasks")
    tasks = ws.tasks()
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
        path = ws.file(name + ".md")
        if os.path.exists(path):
            errors.append(f"{name}.md already exists")
        files[path] = history(ws, render(task, links, ws.template_lines, sections), f"→ {STATUSES[0]}")
    if errors:
        fail("nothing was written:\n  " + "\n  ".join(errors))

    for name in new_names.values():
        planning_body = add_box(planning_body, name, ws.criteria)
    if args.finish:
        current = field(planning_lines, "status")
        if current != "done":
            planning_lines, planning_body = move(ws, planning_lines, planning_body, current, "done")
    files[ws.file(planning_name)] = join(planning_lines, planning_body)
    log_path = os.path.join(ws.path, "log.md")
    log = read(log_path) if os.path.exists(log_path) else "# Log\n"
    repos = sorted({repository(p) for task in batch for p in task.get("paths", [])})
    files[log_path] = log_entry(log, "Plan" if len(tasks) == 1 else "Replan", len(new_names), repos, ws.words)

    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    for path, text in files.items():
        verb = "updated" if os.path.exists(path) else "created"
        write(path, text)
        print(f"{verb}: {os.path.abspath(path)}")


def set_status(args):
    ws = Workspace(args.workspace)
    name, lines, body, current = open_task(ws, args.task)
    if name.startswith("1-"):
        fail("the Planning moves with `tasks.py planning` (reopen) and `create --finish` (done)")
    target, note = args.status, ""
    if current == target:
        print(f"unchanged: {name} is already {current}")
        return
    if current == "testing" and target == "in-development":
        note = load_object(args.input, ["reason"])["reason"].strip()
    elif FORWARD.get(current) != target:
        hints = {"code-review": "code-review is left only through `tasks.py review`",
                 "testing": "testing is left through `tasks.py close` or back to in-development with a reason"}
        allowed = FORWARD.get(current)
        fail(f"{name}: {current} → {target} is not allowed; " +
             (hints.get(current) or f"the next status is {allowed}"))
    lines, body = move(ws, lines, body, current, target, note)
    save(ws.file(name), lines, body, f"{current} → {target}")


def review(args):
    ws = Workspace(args.workspace)
    name, lines, body, current = open_task(ws, args.task)
    if current not in ("code-review", "ready-for-test"):
        fail(f"{name} is {current}: review needs code-review or ready-for-test (move it with `tasks.py status --status code-review`)")
    data = load_object(args.input, ["reviewer"])
    findings = data.get("findings", [])
    if not isinstance(findings, list) or not all(isinstance(f, str) and f.strip() for f in findings):
        fail("'findings' must be a list of non-empty strings")
    if args.verdict == "changes" and not findings:
        fail("a review that asks for changes lists them in 'findings'")
    label = ws.words[args.verdict]
    entry = f"## {now()}: {label} ({data['reviewer'].strip()})" + ("\n\n" + "\n".join(f"- {f.strip()}" for f in findings) if findings else "")
    body = append_section(body, ws.review, entry)
    target = "ready-for-test" if args.verdict == "approve" else "in-development"
    if target == current:
        save(ws.file(name), lines, body, f"{label}, stays {current}")
        return
    lines, body = move(ws, lines, body, current, target, label)
    save(ws.file(name), lines, body, f"{current} → {target}")


def check(args):
    ws = Workspace(args.workspace)
    name, lines, body, current = open_task(ws, args.task)
    if current != "testing":
        fail(f"{name} is {current}: criteria are ticked only in testing")
    data = load_object(args.input, ["evidence"])
    number = data.get("criterion")
    criteria = criteria_lines(body, ws.criteria)
    if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= len(criteria):
        fail(f"'criterion' must be a number from 1 to {len(criteria)} ({name} has {len(criteria)} criteria)")
    index, ticked = criteria[number - 1]
    if ticked:
        fail(f"criterion {number} of {name} is already ticked")
    body_lines = body.split("\n")
    body_lines[index] = "- [x] " + body_lines[index][6:]
    body_lines.insert(index + 1, f"  - {ws.words['evidence']} ({today()}): {data['evidence'].strip()}")
    lines = set_field(lines, "timestamp", today())
    save(ws.file(name), lines, "\n".join(body_lines), f"criterion {number} ticked")


def close(args):
    ws = Workspace(args.workspace)
    tasks = ws.tasks()
    planning_name, planning_lines, planning_body = planning_of(tasks)
    name, lines, body, current = open_task(ws, args.task, allow_done=True)
    if name == planning_name:
        fail("the Planning is closed with create --finish, not close")
    changed = []
    if current != "done":
        if current != "testing":
            fail(f"{name} is {current}: a Task is closed only from testing")
        criteria = criteria_lines(body, ws.criteria)
        open_ones = [n for n, (_, ticked) in enumerate(criteria, 1) if not ticked]
        if not criteria:
            fail(f"{name} has no acceptance criteria: add them with `tasks.py edit` before closing")
        if open_ones:
            fail(f"{name} has criteria not ticked: {open_ones} (tick them with `tasks.py check`)")
        lines, body = move(ws, drop_field(lines, "blocked"), body, current, "done")
        changed.append((ws.file(name), join(lines, body)))
    ticked = tick_box(planning_body, name[:-3])
    if ticked != planning_body:
        changed.append((ws.file(planning_name), join(planning_lines, ticked)))
    elif f"- [x] [[{name[:-3]}]]" not in planning_body:
        print(f"warning: {name[:-3]} is not in the Planning's checklist", file=sys.stderr)
    for path, text in changed:
        write(path, text)
        print(f"updated: {os.path.abspath(path)}")
    if not changed:
        print(f"unchanged: {name} was already done")


def block(args):
    ws = Workspace(args.workspace)
    name, lines, body, _ = open_task(ws, args.task)
    reason = load_object(args.input, ["reason"])["reason"].strip()
    lines = set_field(put_field(lines, "blocked", json.dumps(reason, ensure_ascii=False)), "timestamp", today())
    save(ws.file(name), lines, history(ws, body, f"{ws.words['blocked']}: {reason}"), "blocked")


def unblock(args):
    ws = Workspace(args.workspace)
    name, lines, body, _ = open_task(ws, args.task)
    if field(lines, "blocked") is None:
        print(f"unchanged: {name} is not blocked")
        return
    lines = set_field(drop_field(lines, "blocked"), "timestamp", today())
    save(ws.file(name), lines, history(ws, body, ws.words["unblocked"]), "unblocked")


def decide(args):
    ws = Workspace(args.workspace)
    name, lines, body, _ = open_task(ws, args.task)
    data = load_object(args.input, ["title", "body"])
    entry = f"## {today()}: {data['title'].strip()}\n\n{data['body'].replace(chr(13), '').strip()}"
    save(ws.file(name), set_field(lines, "timestamp", today()), append_section(body, ws.decisions, entry), "decision added")


def edit(args):
    ws = Workspace(args.workspace)
    name, lines, body, _ = open_task(ws, args.task)
    data = load_object(args.input)
    sections = data.get("sections", {})
    if not isinstance(sections, dict) or not all(isinstance(v, str) for v in sections.values()):
        fail("'sections' must be an object of strings")
    owned = {ws.decisions, ws.review, ws.history}
    if set(sections) & owned:
        fail(f"{sorted(set(sections) & owned)} are written only by decide, review and the status commands")
    missing = set(sections) - set(headings(body))
    if missing:
        fail(f"{name} has no sections {sorted(missing)} (it has {headings(body)})")
    new_lines, new_body = lines, body
    for key in ("title", "description"):
        if key in data:
            if not isinstance(data[key], str) or not data[key].strip():
                fail(f"'{key}' must be a non-empty string")
            new_lines = set_field(new_lines, key, json.dumps(data[key].strip(), ensure_ascii=False))
    for heading, content in sections.items():
        new_body = replace_section(new_body, heading, content)
    old_ticked = {body.split("\n")[i] for i, ticked in criteria_lines(body, ws.criteria) if ticked}
    new_text = set(section_text(new_body, ws.criteria).split("\n"))
    if old_ticked - new_text:
        fail(f"a ticked criterion is never changed or removed: {sorted(old_ticked - new_text)}")
    if (new_lines, new_body) == (lines, body):
        print(f"unchanged: {name}")
        return
    new_lines = set_field(new_lines, "timestamp", today())
    diff = difflib.unified_diff(join(lines, body).split("\n"), join(new_lines, new_body).split("\n"),
                                f"{name} (now)", f"{name} (after)", lineterm="")
    if args.dry_run:
        print("\n".join(diff))
        return
    save(ws.file(name), new_lines, new_body, "edited")


def migrate(args):
    ws = Workspace(args.workspace)
    changes = []
    for _, (name, lines, body) in sorted(ws.tasks().items()):
        old = field(lines, "status")
        if old in STATUSES:
            continue
        if old not in OLD_STATUSES:
            fail(f"{name}: status {old!r} is not an old status ({sorted(OLD_STATUSES)}) nor one of {STATUSES}")
        new = OLD_STATUSES[old]
        new_lines = set_field(set_field(lines, "status", new), "timestamp", today())
        if old == "blocked":
            new_lines = put_field(new_lines, "blocked", json.dumps(ws.words["was_blocked"], ensure_ascii=False))
        changes.append((name, old, new, new_lines, history(ws, body, f"{ws.words['migrated']} {old} → {new}")))
    if not changes:
        print("unchanged: every Task already uses the statuses of references/tasks.md")
        return
    for name, old, new, new_lines, new_body in changes:
        if args.dry_run:
            print(f"{name}: {old} → {new}")
        else:
            save(ws.file(name), new_lines, new_body, f"{old} → {new}")


def main():
    parser = argparse.ArgumentParser(description="Write devflow Tasks (references/tasks.md).")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text, task=True, input_required=None):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--workspace", required=True)
        if task:
            p.add_argument("--task", required=True)
        if input_required is not None:
            p.add_argument("--input", required=input_required)
        return p

    command("planning", "create the Planning, or reopen it when done", task=False, input_required=False)
    command("create", "create Tasks from a JSON list", task=False, input_required=True).add_argument(
        "--finish", action="store_true", help="set the Planning's status to done")
    command("status", "move a Task one step", input_required=False).add_argument(
        "--status", required=True, choices=["in-development", "code-review", "testing"])
    command("review", "record a review and move the Task", input_required=True).add_argument(
        "--verdict", required=True, choices=["approve", "changes"])
    command("check", "tick one acceptance criterion with its evidence", input_required=True)
    command("close", "close a Task in testing with every criterion ticked")
    command("block", "mark a Task as blocked, with the reason", input_required=True)
    command("unblock", "remove the blocked mark")
    command("decide", "append a decision", input_required=True)
    command("edit", "replace sections, title or description", input_required=True).add_argument(
        "--dry-run", action="store_true", help="print the diff, write nothing")
    command("migrate", "convert the old statuses", task=False).add_argument(
        "--dry-run", action="store_true", help="list the changes, write nothing")
    args = parser.parse_args()
    {"planning": planning, "create": create, "status": set_status, "review": review, "check": check, "close": close,
     "block": block, "unblock": unblock, "decide": decide, "edit": edit, "migrate": migrate}[args.command](args)


if __name__ == "__main__":
    main()
