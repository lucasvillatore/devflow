#!/usr/bin/env python3
"""The kb plan: the candidates of a knowledge base change, each with its kind, and the user's approval.

A plan is a fenced block in a markdown file (a work folder's outline.md or plan.md, or a retro.md):

    ```kb-plan
    approved: null            # set by `approve` after the user approves in the chat
    items:
      - kind: decision        # decision | lifecycle | definition | consequence | journey | operational | fix
        target: <path of the document, relative to the base>
        of: <path of the broader rule>   # consequence only
        from: <journey path>             # decision, lifecycle: the journey whose step needs it
        used_by: [<path>, <path>]        # definition: the documents that use the term
        note: one line
        evidence: <file:line or source>
    ```

Kinds: decision -> a business rule (target in a context folder); lifecycle -> the lifecycle of a concept a journey
moves (target in a context folder); definition -> a term (target in a glossary
folder); journey -> a journey (target in the journeys folder); consequence -> goes into the broader rule `of`
(no new document); operational -> repository profile or investigate notes (no target in the base); fix -> the
expected behavior of a fix or an Issue's acceptance criteria (stays in the Issue, no target).

With a `traceability` block in base.yaml, every item says why it exists: a decision or a lifecycle names the journey
that needs it (`from`), a definition the documents that use it (`used_by`, at least min_term_citations). Each origin must be
an existing document of the base or a target of the same plan.

Usage:
  kb_plan.py validate --base <path> <file>
  kb_plan.py approve  --base <path> <file> [--today YYYY-MM-DD]
  kb_plan.py add      --base <path> --work <name> --kind <kind> [--target <path>] [--of <path>]
                      [--from <journey path>] [--used-by <path> ...] [--note <text>] [--approve]
  kb_plan.py allows   --base <path> <path>      exit 0 when an approved plan in <base>/.kb/work/ covers the path
"""
import argparse
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_base  # noqa: E402

yaml = kb_base.yaml
BLOCK = re.compile(r"^```kb-plan[ \t]*\n(.*?)^```[ \t]*$", re.S | re.M)
KINDS = {"decision": "contexts", "lifecycle": "contexts", "definition": "glossary", "journey": "journeys",
         "consequence": None, "operational": None, "fix": None}
PLAN_FILES = ("outline.md", "plan.md")


def read_plan(path):
    """(plan dict, match) of the file's kb-plan block, or (None, None)."""
    text = open(path, encoding="utf-8").read()
    m = BLOCK.search(text)
    if not m:
        return None, None
    try:
        plan = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: invalid kb-plan block: {str(e).splitlines()[0]}")
    if not isinstance(plan, dict):
        raise ValueError(f"{path}: the kb-plan block is not a list of fields")
    return plan, m


def problems(plan, cfg, base=None):
    found = []
    items = plan.get("items")
    if not isinstance(items, list) or not items:
        return ["no items"]
    tr = cfg.get("traceability")
    planned = {os.path.normpath(str(it.get("target"))) for it in items if isinstance(it, dict) and it.get("target")}
    known = lambda rel: os.path.normpath(str(rel)) in planned or bool(base and os.path.exists(os.path.join(base, str(rel))))  # noqa: E731
    for n, it in enumerate(items, 1):
        if not isinstance(it, dict):
            found.append(f"item {n}: not a list of fields")
            continue
        kind, target, of = it.get("kind"), it.get("target"), it.get("of")
        if kind not in KINDS:
            found.append(f"item {n}: kind '{kind}' is not one of {', '.join(KINDS)}")
            continue
        role = KINDS[kind]
        if role:
            if not target or not str(target).endswith(".md"):
                found.append(f"item {n} ({kind}): needs a target .md path")
            elif not kb_base.in_role(os.path.normpath(str(target)), role, cfg):
                found.append(f"item {n} ({kind}): target '{target}' is not in a {kb_base.folder_of(cfg, role)} folder")
        if tr and kind in ("decision", "lifecycle"):
            origin = it.get("from")
            if not origin:
                found.append(f"item {n} ({kind}): needs 'from', the journey whose step needs this document")
            elif not kb_base.in_role(os.path.normpath(str(origin)), "journeys", cfg) or not known(origin):
                found.append(f"item {n} ({kind}): 'from' {origin} is not a journey of the base or of this plan")
        if tr and kind == "definition":
            users = it.get("used_by") or []
            users = users if isinstance(users, list) else [users]
            minimum = int(tr.get("min_term_citations", 2))
            if len(users) < minimum:
                found.append(f"item {n} (definition): needs 'used_by' with at least {minimum} documents that use the term; "
                             "otherwise explain it in the text that uses it")
            for u in users:
                if not known(u):
                    found.append(f"item {n} (definition): 'used_by' {u} is not a document of the base or of this plan")
        if role:
            continue
        if kind == "consequence":
            if not of:
                found.append(f"item {n} (consequence): needs 'of', the broader rule it goes into")
            if target:
                found.append(f"item {n} (consequence): no target; it goes into 'of'")
        elif target:
            found.append(f"item {n} ({kind}): no target in the base")
    return found


def write_plan(path, plan, match=None):
    block = "```kb-plan\n" + yaml.safe_dump(plan, allow_unicode=True, sort_keys=False) + "```\n"
    if os.path.exists(path):
        text = open(path, encoding="utf-8").read()
        if match is None:
            match = BLOCK.search(text)
        if match:
            text = text[:match.start()] + block.rstrip("\n") + text[match.end():]
        else:
            text = text.rstrip("\n") + "\n\n" + block
    else:
        text = "# Plan\n\n" + block
    open(path, "w", encoding="utf-8").write(text)


def covered(base, cfg, rel):
    """The plan file that approves writing rel (relative to the base), or None."""
    rel = os.path.normpath(rel)
    work = os.path.join(base, ".kb", "work")
    for root, dirs, names in os.walk(work):
        dirs[:] = [d for d in dirs if d != "archived"]
        for name in names:
            if name not in PLAN_FILES:
                continue
            path = os.path.join(root, name)
            try:
                plan, _ = read_plan(path)
            except ValueError:
                continue
            if not plan or not plan.get("approved") or problems(plan, cfg, base):
                continue
            for it in plan["items"]:
                for key in ("target", "of"):
                    if it.get(key) and os.path.normpath(str(it[key])) == rel:
                        return path
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["validate", "approve", "add", "allows"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--base", required=True)
    ap.add_argument("--work")
    ap.add_argument("--kind", choices=list(KINDS))
    ap.add_argument("--target")
    ap.add_argument("--of")
    ap.add_argument("--from", dest="origin")
    ap.add_argument("--used-by", action="append")
    ap.add_argument("--note")
    ap.add_argument("--approve", action="store_true")
    ap.add_argument("--today", default=datetime.date.today().isoformat())
    a = ap.parse_intermixed_args()
    base = os.path.abspath(os.path.expanduser(a.base))
    cfg = kb_base.load_config(base)

    if a.command == "allows":
        if not a.file:
            sys.exit("allows needs a path")
        rel = os.path.relpath(os.path.abspath(a.file), base).replace(os.sep, "/") if os.path.isabs(a.file) else a.file
        plan = covered(base, cfg, rel)
        if plan:
            print(f"approved by {os.path.relpath(plan, base).replace(os.sep, '/')}")
            return
        print(f"no approved plan covers {rel}")
        sys.exit(1)

    if a.command == "add":
        if not a.work or not a.kind:
            sys.exit("add needs --work and --kind")
        path = os.path.join(base, ".kb", "work", a.work, "plan.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        plan, match = read_plan(path) if os.path.exists(path) else (None, None)
        plan = plan or {"approved": None, "items": []}
        item = {"kind": a.kind}
        for key in ("target", "of"):
            if getattr(a, key):
                item[key] = getattr(a, key)
        if a.origin:
            item["from"] = a.origin
        if a.used_by:
            item["used_by"] = a.used_by
        if a.note:
            item["note"] = a.note
        plan.setdefault("items", []).append(item)
        plan["approved"] = None
    else:
        if not a.file:
            sys.exit(f"{a.command} needs a file")
        path = a.file
        plan, match = read_plan(path)
        if plan is None:
            sys.exit(f"{path}: no kb-plan block")

    found = problems(plan, cfg, base)
    if found:
        for p in found:
            print(f"ERROR {p}")
        sys.exit(1)
    if a.command in ("approve",) or (a.command == "add" and a.approve):
        plan["approved"] = a.today
    if a.command != "validate":
        write_plan(path, plan, match)
    state = f"approved {plan['approved']}" if plan.get("approved") else "not approved"
    print(f"{os.path.relpath(path, base).replace(os.sep, '/') if path.startswith(base) else path}: {len(plan['items'])} items, {state}")


if __name__ == "__main__":
    main()
