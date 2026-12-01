#!/usr/bin/env python3
"""Repositories: the name that links a repository to its profile and its local folder.

The key is the repository's name in its git remote (`origin`), or the folder name when there is no remote.
The profile (how to work in it) is <vault>/devflow/projects/<name>.md; the folder on this machine (where it is)
is in <vault>/local/projects.json as {"<name>": "<path>"}.

Usage:
  projects.py name     [--dir D]                      the repository name of D (default: the current folder)
  projects.py profile  [--dir D]                      JSON: name, profile path, whether it exists, local path
  projects.py where    <name>                         the local folder of <name> (exit 1 when unknown)
  projects.py add      <name> <path>                  record where <name> lives on this machine
  projects.py discover --root R [--root R ...] [--depth 2] [--write]
                                                      find git repositories under the roots; --write merges
                                                      them into local/projects.json (existing entries win)
Options: --vault V overrides the Vault from ~/.config/devflow/config.json. Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys

HOME = os.path.expanduser("~")
SKIP = {"node_modules", "vendor", "dist", "build", "target", "venv", ".venv"}


def vault_from_config():
    try:
        vault = json.load(open(os.path.join(HOME, ".config", "devflow", "config.json"), encoding="utf-8")).get("vault")
    except (OSError, ValueError):
        return None
    return os.path.abspath(os.path.expanduser(vault)) if vault else None


def git(folder, *args):
    result = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def name_from_remote(url):
    """'git@host:org/repo.git', 'https://host/org/repo.git', 'ssh://host/org/repo' -> 'repo'."""
    url = url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    return url.replace(":", "/").rsplit("/", 1)[-1]


def repo_name(folder):
    top = git(folder, "rev-parse", "--show-toplevel") or os.path.abspath(folder)
    remote = git(top, "remote", "get-url", "origin")
    return (name_from_remote(remote) if remote else "") or os.path.basename(top)


def short(path):
    path = os.path.abspath(path)
    return "~" + path[len(HOME):] if path == HOME or path.startswith(HOME + os.sep) else path


def local_file(vault):
    return os.path.join(vault, "local", "projects.json")


def read_local(vault):
    try:
        return json.load(open(local_file(vault), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_local(vault, data):
    os.makedirs(os.path.dirname(local_file(vault)), exist_ok=True)
    tmp = f"{local_file(vault)}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(dict(sorted(data.items())), handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, local_file(vault))


def discover(roots, depth):
    """{name: short path} of the git repositories under the roots, at most `depth` levels down."""
    found = {}
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        for dirpath, dirs, _ in os.walk(root):
            if os.path.isdir(os.path.join(dirpath, ".git")):
                found.setdefault(repo_name(dirpath), short(dirpath))
                dirs[:] = []
                continue
            level = 0 if dirpath == root else os.path.relpath(dirpath, root).count(os.sep) + 1
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP) if level < depth else []
    return dict(sorted(found.items()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("name", "profile"):
        sub.add_parser(name).add_argument("--dir", default=".")
    sub.add_parser("where").add_argument("name")
    add = sub.add_parser("add")
    add.add_argument("name")
    add.add_argument("path")
    disc = sub.add_parser("discover")
    disc.add_argument("--root", action="append", required=True)
    disc.add_argument("--depth", type=int, default=2)
    disc.add_argument("--write", action="store_true")
    a = ap.parse_args()

    if a.command == "name":
        print(repo_name(a.dir))
        return
    vault = os.path.abspath(os.path.expanduser(a.vault)) if a.vault else vault_from_config()
    if not vault:
        sys.exit("projects: devflow is not set up (run /devflow:setup)")
    if a.command == "profile":
        name = repo_name(a.dir)
        profile = os.path.join(vault, "devflow", "projects", f"{name}.md")
        local = read_local(vault).get(name)
        print(json.dumps({"name": name, "profile": profile, "exists": os.path.exists(profile),
                          "local": os.path.expanduser(local) if local else None}, indent=2))
    elif a.command == "where":
        local = read_local(vault).get(a.name)
        if not local:
            sys.exit(1)
        print(os.path.expanduser(local))
    elif a.command == "add":
        data = read_local(vault)
        data[a.name] = short(os.path.expanduser(a.path))
        write_local(vault, data)
        print(f"{a.name}: {data[a.name]}")
    else:
        found = discover(a.root, a.depth)
        current = read_local(vault)
        new = {k: v for k, v in found.items() if k not in current}
        for name, path in found.items():
            mark = "+" if name in new else ("=" if current[name] == path else f"(kept {current[name]})")
            print(f"{mark} {name}: {path}")
        print(f"{len(found)} found, {len(new)} new")
        if a.write and new:
            write_local(vault, {**current, **new})
            print(f"written: {local_file(vault)}")
        elif not a.write:
            print("(dry run: nothing written)")


if __name__ == "__main__":
    main()
