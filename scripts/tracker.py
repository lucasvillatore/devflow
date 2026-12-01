#!/usr/bin/env python3
"""The tracker map: per project and issue type, its statuses and which status plays each devflow role.

The map lives in <vault>/devflow/tracker.json:
  {"tool": "jira", "site": "<host>",
   "projects": {"<KEY>": {"types": {"<type>": {"id", "statuses": [{"id", "name", "category"}],
                                               "roles": {"<role>": {"id", "name", "source"} | null}}}}}}
Roles: in_development (pick-issue moves the Issue there) and in_code_review (open-pr moves it there).
A role set to null means "do not move": the skill tells the user and never guesses.

Usage:
  tracker.py build    --site S --project P [<statuses.json>|-]   merge a discovery into the map (dry run
                      [--write]                                  without --write). Input: the output of the
                                                                 Jira listJiraStatuses call (mode project).
                                                                 Roles the user set ("source": "user") survive.
  tracker.py show     [--project P]                              the map as a table
  tracker.py doubtful [--project P]                              types with a role left empty or suggested from an
                                                                 inexact name, for the user to check
  tracker.py set-role --project P --type T --role R (--status NAME | --none)
  tracker.py role     --project P --type T --role R              JSON of the status to move to; exit 3 when
                                                                 the type has no such role, 2 when unknown
Options: --vault V overrides the Vault from ~/.config/devflow/config.json. Standard library only.
"""
import argparse
import json
import os
import re
import sys

ROLES = {
    "in_development": ("indeterminate", [r"^in development$", r"develop", r"^em andamento$", r"^in progress$",
                                         r"andamento", r"progress", r"execu", r"constru", r"doing"]),
    "in_code_review": ("indeterminate", [r"^code review$", r"code review", r"^em code review$", r"^review$"]),
}
LABELS = {"in_development": "em desenvolvimento", "in_code_review": "em code review"}


def vault_from_config():
    try:
        vault = json.load(open(os.path.expanduser("~/.config/devflow/config.json"), encoding="utf-8")).get("vault")
    except (OSError, ValueError):
        return None
    return os.path.abspath(os.path.expanduser(vault)) if vault else None


def map_path(vault):
    return os.path.join(vault, "devflow", "tracker.json")


def load(vault):
    try:
        return json.load(open(map_path(vault), encoding="utf-8"))
    except OSError:
        return {"tool": "jira", "site": "", "projects": {}}
    except ValueError as error:
        sys.exit(f"tracker: invalid JSON in {map_path(vault)}: {error}")


def save(vault, data):
    os.makedirs(os.path.dirname(map_path(vault)), exist_ok=True)
    with open(map_path(vault), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def candidates(statuses, role):
    """Statuses that could play the role, best first."""
    category, patterns = ROLES[role]
    pool = [s for s in statuses if s["category"] == category]
    ranked = []
    for pattern in patterns:
        for s in pool:
            if re.search(pattern, s["name"], re.I) and s not in ranked:
                ranked.append(s)
    return ranked


def exact(name, role):
    """True when the name matches one of the role's exact patterns (^...$): a confident suggestion."""
    return any(re.search(p, name, re.I) for p in ROLES[role][1] if p.startswith("^") and p.endswith("$"))


def suggest(statuses, role):
    found = candidates(statuses, role)
    return {"id": found[0]["id"], "name": found[0]["name"], "source": "suggested"} if found else None


def parse_discovery(raw):
    data = raw.get("data", raw)
    if "statuses" not in data or "workTypes" not in data:
        sys.exit("tracker: the input has no 'statuses' and 'workTypes' (listJiraStatuses, mode project)")
    by_id = {str(s["id"]): {"id": str(s["id"]), "name": s["name"], "category": s.get("category", "")}
             for s in data["statuses"]}
    types = {}
    for work_type in data["workTypes"]:
        statuses = [by_id[str(i)] for i in work_type.get("statusIds", []) if str(i) in by_id]
        types[work_type["name"]] = {"id": str(work_type["id"]), "statuses": statuses}
    return types


def build(current, site, project, discovered):
    """The map with this project replaced by the discovery; roles the user set are kept while still valid."""
    old_types = current.get("projects", {}).get(project, {}).get("types", {})
    types = {}
    for name, found in discovered.items():
        old_roles = old_types.get(name, {}).get("roles", {})
        ids = {s["id"] for s in found["statuses"]}
        roles = {}
        for role in ROLES:
            kept = old_roles.get(role, "absent")
            user_set = kept is None or (isinstance(kept, dict) and kept.get("source") == "user")
            if role in old_roles and user_set and (kept is None or kept["id"] in ids):
                roles[role] = kept
            else:
                roles[role] = suggest(found["statuses"], role)
        types[name] = {**found, "roles": roles}
    projects = dict(current.get("projects", {}))
    projects[project] = {"types": types}
    return {"tool": current.get("tool", "jira"), "site": site, "projects": dict(sorted(projects.items()))}


def table(data, project=None):
    lines = []
    for key, proj in data.get("projects", {}).items():
        if project and key != project:
            continue
        types = proj.get("types", {})
        width = max([len(n) for n in types] + [4]) + 2
        lines.append(f"{data.get('tool', 'jira')} · {data.get('site', '')} · {key} · {len(types)} tipos")
        lines.append(f"{'tipo':<{width}}{LABELS['in_development']:<24}{LABELS['in_code_review']:<24}status")
        for name, t in types.items():
            cells = []
            for role in ROLES:
                r = t["roles"].get(role)
                cells.append(("— (não move)" if not r else r["name"] + (" *" if r.get("source") == "user" else "")))
            lines.append(f"{name:<{width}}{cells[0]:<24}{cells[1]:<24}{len(t['statuses'])}")
        lines.append("")
    lines.append("* escolhido pelo usuário")
    return "\n".join(lines)


def doubtful(data, project=None):
    out = []
    for key, proj in data.get("projects", {}).items():
        if project and key != project:
            continue
        for name, t in proj.get("types", {}).items():
            for role in ROLES:
                current = t["roles"].get(role)
                found = candidates(t["statuses"], role)
                if not current:
                    out.append({"project": key, "type": name, "role": role, "reason": "empty", "options": []})
                elif current.get("source") != "user" and not exact(current["name"], role):
                    out.append({"project": key, "type": name, "role": role, "reason": "inexact name",
                                "picked": current["name"], "options": [s["name"] for s in found]})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault")
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--site", required=True)
    b.add_argument("--project", required=True)
    b.add_argument("input", nargs="?", default="-")
    b.add_argument("--write", action="store_true")
    for name in ("show", "doubtful"):
        sub.add_parser(name).add_argument("--project")
    s = sub.add_parser("set-role")
    r = sub.add_parser("role")
    for p in (s, r):
        p.add_argument("--project", required=True)
        p.add_argument("--type", required=True)
        p.add_argument("--role", required=True, choices=sorted(ROLES))
    group = s.add_mutually_exclusive_group(required=True)
    group.add_argument("--status")
    group.add_argument("--none", action="store_true")
    a = ap.parse_args()

    vault = os.path.abspath(os.path.expanduser(a.vault)) if a.vault else vault_from_config()
    if not vault:
        sys.exit("tracker: devflow is not set up (run /devflow:setup)")
    data = load(vault)

    if a.command == "build":
        raw = json.load(sys.stdin if a.input == "-" else open(a.input, encoding="utf-8"))
        data = build(data, a.site, a.project, parse_discovery(raw))
        print(table(data, a.project))
        if a.write:
            save(vault, data)
            print(f"\nwritten: {map_path(vault)}")
        else:
            print("\n(dry run: nothing written)")
    elif a.command == "show":
        print(table(data, a.project))
    elif a.command == "doubtful":
        print(json.dumps(doubtful(data, a.project), indent=2, ensure_ascii=False))
    else:
        t = data.get("projects", {}).get(a.project, {}).get("types", {}).get(a.type)
        if t is None:
            sys.stderr.write(f"tracker: no type '{a.type}' in project '{a.project}' (run the tracker discovery in /devflow:setup)\n")
            sys.exit(2)
        if a.command == "role":
            role = t["roles"].get(a.role)
            if not role:
                sys.stderr.write(f"tracker: '{a.type}' in {a.project} has no '{LABELS[a.role]}' status: do not move it\n")
                sys.exit(3)
            print(json.dumps(role, ensure_ascii=False))
        else:
            if a.none:
                t["roles"][a.role] = None
            else:
                match = [st for st in t["statuses"] if st["name"].lower() == a.status.lower()]
                if not match:
                    sys.exit(f"tracker: '{a.status}' is not a status of '{a.type}': {', '.join(st['name'] for st in t['statuses'])}")
                t["roles"][a.role] = {"id": match[0]["id"], "name": match[0]["name"], "source": "user"}
            save(vault, data)
            print(f"{a.project} · {a.type} · {LABELS[a.role]}: {t['roles'][a.role]['name'] if t['roles'][a.role] else 'não move'}")


if __name__ == "__main__":
    main()
