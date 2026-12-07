#!/usr/bin/env python3
import argparse
import json
import os
import re
import subprocess
import sys

USAGE = """devflow: the one command skills and the user run; /devflow:setup installs its launcher in ~/.local/bin.

Usage:
  devflow ctx [--workspace <id>] [--dir <folder>]   JSON with what a skill needs before it starts:
      vault      the Vault folder
      language   the language of the artifacts written for the user
      plugin     the root of the installed plugin version (its references/ and templates/)
      workspace  <vault>/issues/<id>, from --workspace or the Issue key in the branch of --dir
                 (default: the current folder); null when that folder does not exist
      profile    {"name", "path", "exists"} of the repository's profile in <vault>/devflow/projects/;
                 null outside a git repository
  devflow <script> [args...]                        runs scripts/<script>.py with the same arguments,
                                                    output and exit code (hyphen and underscore are the same)

Without ~/.config/devflow/config.json, `ctx` exits 1 asking for /devflow:setup. Standard library only."""

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
CONFIG = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
ISSUE_KEY = re.compile(r"[A-Z][A-Z0-9]+-[0-9]+")

sys.path.insert(0, HERE)
import projects


def scripts():
    names = (n[:-3] for n in os.listdir(HERE) if n.endswith(".py"))
    return sorted(n.replace("_", "-") for n in names if not n.startswith("test_") and n != "devflow")


def config():
    try:
        with open(CONFIG, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict) or not data.get("vault"):
        sys.exit("devflow: devflow is not set up on this machine (run /devflow:setup)")
    return data


def workspace(vault, wanted, folder):
    if not wanted:
        match = ISSUE_KEY.search(projects.git(folder, "symbolic-ref", "--short", "HEAD"))
        wanted = match.group(0) if match else None
    if not wanted:
        return None
    path = os.path.join(vault, "issues", wanted)
    return path if os.path.isdir(path) else None


def profile(vault, folder):
    if not projects.git(folder, "rev-parse", "--show-toplevel"):
        return None
    name = projects.repo_name(folder)
    path = os.path.join(vault, "devflow", "projects", f"{name}.md")
    return {"name": name, "path": path, "exists": os.path.exists(path)}


def ctx(argv):
    ap = argparse.ArgumentParser(prog="devflow ctx", description="What a skill needs before it starts, as JSON.")
    ap.add_argument("--workspace", help="the workspace id (an Issue key or a name); default: the Issue key in the branch")
    ap.add_argument("--dir", default=".", help="the folder whose branch and repository count (default: the current one)")
    a = ap.parse_args(argv)
    data = config()
    vault = os.path.abspath(os.path.expanduser(data["vault"]))
    folder = os.path.abspath(os.path.expanduser(a.dir))
    print(json.dumps({
        "vault": vault,
        "language": data.get("language", "en"),
        "plugin": PLUGIN,
        "workspace": workspace(vault, a.workspace, folder),
        "profile": profile(vault, folder),
    }, indent=2, ensure_ascii=False))


def usage(stream):
    print(USAGE, file=stream)
    print("\nScripts: ctx, " + ", ".join(scripts()), file=stream)


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        usage(sys.stdout if argv else sys.stderr)
        sys.exit(0 if argv else 2)
    name, rest = argv[0], argv[1:]
    if name == "ctx":
        return ctx(rest)
    if name.replace("_", "-") not in scripts():
        print(f"devflow: unknown command '{name}'.\n", file=sys.stderr)
        usage(sys.stderr)
        sys.exit(2)
    target = os.path.join(HERE, name.replace("-", "_") + ".py")
    sys.exit(subprocess.run([sys.executable, target, *rest]).returncode)


if __name__ == "__main__":
    main()
