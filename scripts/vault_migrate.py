#!/usr/bin/env python3
"""Move a Vault from the old layout to the current one. Used by setup.py; standard library only.

Old layout: the knowledge base at the Vault root (.kb/, index.md, journeys, contexts, glossary),
devflow/investigate/aws.json, a "Local path" line in each repository profile, devflow/tracker.md and
devflow/workflow.md.
Current layout: <vault>/knowledge/ (the base, with .kb/ inside), devflow/ (what the team shares),
local/ (this person and machine: aws.json, projects.json; git-ignored) and issues/ (git-ignored).

plan(vault) returns the steps; run(vault, steps) applies them. Nothing is deleted: files that are no longer
used go to <vault>/issues/devflow-migration-<stamp>/, with their folders.
"""
import datetime
import hashlib
import json
import os
import re
import shutil

# sha256[:16] of the files as the old templates shipped them (pt-BR and en): an unchanged file is safe to replace.
OLD_TEMPLATES = {
    "devflow/projects/README.md": {"2fca16eabf408a33", "15ef2ef5d9d71f63"},
    "devflow/pull-request.md": {"ed7eadccc502cddb", "e322ab2693ef303b"},
}
# No longer used: always moved to the migration folder (their content is reported when it was edited).
OBSOLETE = {
    "devflow/workflow.md": {"ab57dd3e80421db2", "58a53fc875a7520c"},
    "devflow/tracker.md": {"4274ae9e4988f431", "45e84698d6b98188"},
    "devflow/investigate/README.md": {"3e9b3f8dcfd61668", "a6b2f111fde069c3"},
}
OLD_CONVENTIONS_HEADER = {
    "# Convenções de código\n\nConvenções do time que valem em todos os repositórios. O devflow importa este arquivo no CLAUDE.md global.\n":
        "pt-BR",
    "# Code conventions\n\nTeam conventions that apply to every repository. devflow imports this file into the global CLAUDE.md.\n":
        "en",
}
LOCAL_PATH = re.compile(r"^- (?:Caminho local|Local path):\s*(.+?)\s*$", re.M)
GITIGNORE_LINE = "local/"


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:16]


def old_layout(vault):
    return (os.path.exists(os.path.join(vault, ".kb", "base.yaml"))
            and not os.path.exists(os.path.join(vault, "knowledge", ".kb", "base.yaml")))


def base_folders(vault):
    """The journeys, contexts and glossary folder names from the old .kb/base.yaml (no YAML library needed)."""
    text = open(os.path.join(vault, ".kb", "base.yaml"), encoding="utf-8").read()
    block = re.search(r"^folders:\n((?:[ \t]+.*\n?)+)", text, re.M)
    names = []
    for role in ("journeys", "contexts", "glossary"):
        match = re.search(rf"^\s+{role}:\s*(.+?)\s*$", block.group(1) if block else "", re.M)
        if match:
            names.append(match.group(1).strip("'\""))
    return names


def new_header(language):
    return {
        "pt-BR": "# Convenções do time\n\nRegras do time que valem em qualquer sessão e em qualquer repositório. O devflow importa este arquivo no CLAUDE.md global, então ele é lido em toda conversa: mantenha curto.\n\nO que é de um repositório só (comando, branch, recurso, onde as coisas ficam) vai no perfil dele, em `projects/<repo>.md`.\n",
        "en": "# Team conventions\n\nTeam rules that apply in every session and every repository. devflow imports this file into the global CLAUDE.md, so it is read in every conversation: keep it short.\n\nAnything about a single repository (a command, a branch, a resource, where things live) goes in its profile, in `projects/<repo>.md`.\n",
    }[language]


def plan(vault):
    """Steps to bring the Vault to the current layout, each {"op", "src", "dst", "note"}; [] when nothing to do."""
    if not os.path.isdir(vault):
        return []
    steps = []
    exists = lambda rel: os.path.exists(os.path.join(vault, rel))

    if old_layout(vault):
        for rel in [".kb", "index.md", "log.md", *base_folders(vault)]:
            if exists(rel):
                if exists(os.path.join("knowledge", rel)):
                    steps.append({"op": "conflict", "src": rel, "dst": f"knowledge/{rel}",
                                  "note": "both exist; move or merge it by hand, then run the setup again"})
                else:
                    steps.append({"op": "move", "src": rel, "dst": f"knowledge/{rel}", "note": "knowledge base"})

    if exists("devflow/investigate/aws.json"):
        if exists("local/aws.json"):
            steps.append({"op": "conflict", "src": "devflow/investigate/aws.json", "dst": "local/aws.json",
                          "note": "both exist; keep one by hand"})
        else:
            steps.append({"op": "move", "src": "devflow/investigate/aws.json", "dst": "local/aws.json",
                          "note": "AWS profiles of this person"})

    projects = os.path.join(vault, "devflow", "projects")
    if os.path.isdir(projects):
        for name in sorted(os.listdir(projects)):
            if not name.endswith(".md") or name == "README.md":
                continue
            match = LOCAL_PATH.search(open(os.path.join(projects, name), encoding="utf-8").read())
            if match:
                steps.append({"op": "local-path", "src": f"devflow/projects/{name}", "dst": "local/projects.json",
                              "note": f"{name[:-3]}: {match.group(1)}"})

    for rel, known in OBSOLETE.items():
        if exists(rel):
            edited = digest(os.path.join(vault, rel)) not in known
            steps.append({"op": "retire", "src": rel, "dst": None,
                          "note": "edited by hand: its content is kept in the migration folder" if edited else "no longer used"})
    for rel, known in OLD_TEMPLATES.items():
        if exists(rel):
            if digest(os.path.join(vault, rel)) in known:
                steps.append({"op": "retire", "src": rel, "dst": None, "note": "old template; the new one replaces it"})
            elif rel == "devflow/projects/README.md" and LOCAL_PATH.search(open(os.path.join(vault, rel), encoding="utf-8").read()):
                steps.append({"op": "review", "src": rel, "dst": None,
                              "note": "edited by hand and still has the Local path line; compare with the new template"})
            elif rel == "devflow/pull-request.md" and not re.search(r"^## (Exemplo|Example)$", open(os.path.join(vault, rel), encoding="utf-8").read(), re.M):
                steps.append({"op": "review", "src": rel, "dst": None,
                              "note": "edited by hand; the new template has a generic example and section names in the file's language"})

    conventions = os.path.join(vault, "devflow", "conventions.md")
    if os.path.exists(conventions):
        text = open(conventions, encoding="utf-8").read()
        for header, language in OLD_CONVENTIONS_HEADER.items():
            if text.startswith(header):
                steps.append({"op": "header", "src": "devflow/conventions.md", "dst": language,
                              "note": "new title and the rule of what goes in it; sections kept"})

    gitignore = os.path.join(vault, ".gitignore")
    if os.path.exists(gitignore) and GITIGNORE_LINE not in open(gitignore, encoding="utf-8").read().split():
        steps.append({"op": "gitignore", "src": ".gitignore", "dst": GITIGNORE_LINE, "note": "local/ stays out of git"})
    return steps


def pending(steps):
    """Steps that change the Vault; 'review' items are only advice and never keep the setup out of date."""
    return [s for s in steps if s["op"] != "review"]


def present_after(steps):
    """Paths (relative) that exist after the steps, and paths that are gone: for the missing-files plan."""
    present, gone = set(), set()
    for step in steps:
        if step["op"] == "move":
            present.add(step["dst"])
            gone.add(step["src"])
        elif step["op"] == "local-path":
            present.add("local/projects.json")
        elif step["op"] == "retire":
            gone.add(step["src"])
    return present, gone


def describe(steps):
    marks = {"move": "→", "local-path": "→", "retire": "⤳", "header": "~", "gitignore": "+", "review": "!", "conflict": "✗"}
    lines = []
    for s in steps:
        target = s["dst"] if s["op"] in ("move", "local-path") else ("issues/devflow-migration-<data>/" if s["op"] == "retire" else "")
        lines.append(f"  {marks[s['op']]} {s['src']}{' → ' + target if target else ''}  ({s['note']})")
    return "\n".join(lines)


def run(vault, steps, stamp=None):
    """Apply the steps. Returns the migration folder when files were retired."""
    if any(s["op"] == "conflict" for s in steps):
        raise RuntimeError("the migration has conflicts; resolve them by hand first")
    stamp = stamp or datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    retired = os.path.join(vault, "issues", f"devflow-migration-{stamp}")
    used = False
    paths = {}
    for s in steps:
        src = os.path.join(vault, s["src"])
        if s["op"] == "move":
            os.makedirs(os.path.dirname(os.path.join(vault, s["dst"])), exist_ok=True)
            shutil.move(src, os.path.join(vault, s["dst"]))
        elif s["op"] == "local-path":
            text = open(src, encoding="utf-8").read()
            match = LOCAL_PATH.search(text)
            paths[os.path.basename(s["src"])[:-3]] = match.group(1)
            open(src, "w", encoding="utf-8").write(re.sub(r"^- (?:Caminho local|Local path):.*\n", "", text, count=1, flags=re.M))
        elif s["op"] == "retire":
            target = os.path.join(retired, s["src"])
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.move(src, target)
            used = True
            parent = os.path.dirname(src)
            if parent != vault and os.path.isdir(parent) and not os.listdir(parent):
                os.rmdir(parent)
        elif s["op"] == "header":
            text = open(src, encoding="utf-8").read()
            old = next(h for h, lang in OLD_CONVENTIONS_HEADER.items() if lang == s["dst"])
            open(src, "w", encoding="utf-8").write(new_header(s["dst"]) + text[len(old):])
        elif s["op"] == "gitignore":
            text = open(src, encoding="utf-8").read()
            open(src, "w", encoding="utf-8").write(text.rstrip("\n") + "\n" + GITIGNORE_LINE + "\n")
    if paths:
        target = os.path.join(vault, "local", "projects.json")
        current = json.load(open(target, encoding="utf-8")) if os.path.exists(target) else {}
        merged = {**paths, **current}
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(dict(sorted(merged.items())), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    investigate = os.path.join(vault, "devflow", "investigate")
    if os.path.isdir(investigate) and not os.listdir(investigate):
        os.rmdir(investigate)
    return retired if used else None
