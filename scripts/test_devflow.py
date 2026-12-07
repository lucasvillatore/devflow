#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def devflow(home, *args, cwd=None):
    env = {**os.environ, "HOME": home, "USERPROFILE": home}
    return subprocess.run([sys.executable, os.path.join(HERE, "devflow.py"), *args], capture_output=True, text=True,
                          env=env, cwd=cwd, timeout=60)


def git(folder, *args):
    subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True)


with tempfile.TemporaryDirectory() as home:
    home = os.path.realpath(home)
    r = devflow(home, "ctx")
    assert r.returncode != 0 and "/devflow:setup" in r.stderr, (r.returncode, r.stderr)

    vault = os.path.join(home, "vault")
    os.makedirs(os.path.join(home, ".config", "devflow"))
    json.dump({"vault": vault, "language": "pt-BR"}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))
    os.makedirs(os.path.join(vault, "issues", "ABC-12"))
    os.makedirs(os.path.join(vault, "issues", "sem-issue"))
    os.makedirs(os.path.join(vault, "devflow", "projects"))
    open(os.path.join(vault, "devflow", "projects", "shop.md"), "w").write("# shop\n")

    repo = os.path.join(home, "code", "shop")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "remote", "add", "origin", "git@github.com:org/shop.git")
    git(repo, "checkout", "-q", "-b", "feature/ABC-12-fix-cart")
    plain = os.path.join(home, "plain")
    os.makedirs(plain)

    r = devflow(home, "ctx", "--dir", repo)
    assert r.returncode == 0, r.stderr
    c = json.loads(r.stdout)
    assert set(c) == {"vault", "language", "plugin", "workspace", "profile"}, c
    assert c["vault"] == vault and c["language"] == "pt-BR" and c["plugin"] == PLUGIN, c
    assert c["workspace"] == os.path.join(vault, "issues", "ABC-12"), c
    assert c["profile"] == {"name": "shop", "path": os.path.join(vault, "devflow", "projects", "shop.md"), "exists": True}, c

    c = json.loads(devflow(home, "ctx", cwd=repo).stdout)
    assert c["workspace"] == os.path.join(vault, "issues", "ABC-12"), c

    c = json.loads(devflow(home, "ctx", "--dir", repo, "--workspace", "sem-issue").stdout)
    assert c["workspace"] == os.path.join(vault, "issues", "sem-issue"), c
    c = json.loads(devflow(home, "ctx", "--dir", repo, "--workspace", "XYZ-9").stdout)
    assert c["workspace"] is None, c

    git(repo, "checkout", "-q", "-b", "feature/ABC-99")
    c = json.loads(devflow(home, "ctx", "--dir", repo).stdout)
    assert c["workspace"] is None, c
    git(repo, "checkout", "-q", "-b", "no-key-here")
    c = json.loads(devflow(home, "ctx", "--dir", repo).stdout)
    assert c["workspace"] is None, c

    git(repo, "remote", "set-url", "origin", "https://github.com/org/billing.git")
    c = json.loads(devflow(home, "ctx", "--dir", repo).stdout)
    assert c["profile"]["name"] == "billing" and c["profile"]["exists"] is False, c

    c = json.loads(devflow(home, "ctx", "--dir", plain).stdout)
    assert c["profile"] is None and c["workspace"] is None, c

    for name in ("tasks", "journey-graph", "journey_graph"):
        r = devflow(home, name, "--help")
        script = name.replace("-", "_") + ".py"
        direct = subprocess.run([sys.executable, os.path.join(HERE, script), "--help"], capture_output=True, text=True)
        assert r.returncode == direct.returncode == 0 and r.stdout == direct.stdout, (name, r.returncode, r.stderr)

    r = devflow(home, "projects", "where", "nothing")
    assert r.returncode == 1, r.returncode
    r = devflow(home, "tasks", "status", "--task", "x")
    direct = subprocess.run([sys.executable, os.path.join(HERE, "tasks.py"), "status", "--task", "x"], capture_output=True, text=True)
    assert r.returncode == direct.returncode != 0, (r.returncode, direct.returncode)

    for bad in ("nope", "test_tasks", "test-tasks", "devflow"):
        r = devflow(home, bad)
        assert r.returncode == 2 and "unknown command" in r.stderr and "tasks" in r.stderr and "journey-graph" in r.stderr, (bad, r.stderr)
        assert "test-" not in r.stderr.split("Scripts:")[1], r.stderr

    r = devflow(home, "--help")
    assert r.returncode == 0 and "devflow ctx" in r.stdout and "kanban" in r.stdout, r.stdout
    assert devflow(home).returncode == 2

print("ok: ctx gives vault, language, plugin, workspace (argument, branch key, null) and profile; fails without config; "
      "passes scripts through with their output and exit code; refuses unknown names and tests with the list")
