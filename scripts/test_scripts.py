#!/usr/bin/env python3
"""Test of the scripts that build pages and catalogs: overview.py, draw_view.py, catalog.py and tools.py.

Usage: python3 test_scripts.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def run(script, *args, home=None):
    env = {**os.environ, **({"HOME": home} if home else {})}
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True, env=env, timeout=120)


def data_block(page):
    return json.loads(re.search(r'<script type="application/json" id="data">\n(.*?)\n</script>', page, re.S).group(1).replace("<\\/", "</"))


with tempfile.TemporaryDirectory() as home:
    vault = os.path.join(home, "vault")
    os.makedirs(os.path.join(home, ".config", "devflow"))
    areas = json.load(open(os.path.join(PLUGIN, "components.json")))["areas"]
    on = [name for name in areas if name != "experimental"]
    json.dump({"language": "pt-BR", "vault": vault, "areas": on}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))

    # draw_view: fills the template, escapes </script>, keeps pairs
    data = {"title": "T", "diagrams": [{"title": "a", "mermaid": "flowchart LR\n  x[\"</script>\"]", "pair": "p"}, {"title": "b", "mermaid": "flowchart LR\n  y", "pair": "p"}]}
    json.dump(data, open(os.path.join(home, "d.json"), "w"))
    r = run("draw_view.py", os.path.join(home, "d.json"), os.path.join(home, "out", "d.html"))
    assert r.returncode == 0, r.stderr
    page = open(os.path.join(home, "out", "d.html")).read()
    assert page.count("</script>") == page.count("<script"), "an unescaped </script> broke the page"
    assert data_block(page) == data and "<title>T</title>" in page
    json.dump({"title": "empty", "diagrams": []}, open(os.path.join(home, "e.json"), "w"))
    assert run("draw_view.py", os.path.join(home, "e.json"), os.path.join(home, "e.html")).returncode != 0

    # overview: default path in the git-ignored issues/, both languages, every diagram, Areas state, contracts
    r = run("overview.py", home=home)
    assert r.returncode == 0, r.stderr
    page = open(os.path.join(vault, "issues", "overview.html")).read()
    pt = data_block(page)
    assert pt["title"] == "devflow: visão geral" and len(pt["diagrams"]) == 7, [d["title"] for d in pt["diagrams"]]
    areas_mermaid = pt["diagrams"][0]["mermaid"]
    assert "experimental<br/>(desligada)" in areas_mermaid, "experimental must show as off when it is off"
    for skill in areas["experimental"]["skills"]:
        assert f'"{skill}"]:::skip' in areas_mermaid, skill
    files = pt["diagrams"][-1]["mermaid"]
    assert "K_analyze --> D_Analysis" in files and "D_Investigation -.-> K_diagnose" in files and "K_refactor --> D_Task" in files, files
    r = run("overview.py", "--language", "en", "--out", os.path.join(home, "en.html"), home=home)
    assert r.returncode == 0 and data_block(open(os.path.join(home, "en.html")).read())["title"] == "devflow overview"
    assert run("overview.py", "--out", home=home).returncode == 2

    # catalog: lists every Area and skill, marks off Areas; planned = open issues through gh, priority first, left out when gh fails
    fakebin = os.path.join(home, "bin")
    os.makedirs(fakebin)
    gh = os.path.join(fakebin, "gh")
    issues = [{"number": 3, "title": "Later thing", "labels": []}, {"number": 7, "title": "Next thing", "labels": [{"name": "priority"}]}]
    with open(gh, "w") as handle:
        handle.write("#!/bin/sh\n" f"cat <<'JSON'\n{json.dumps(issues)}\nJSON\n")
    os.chmod(gh, 0o755)
    env_path = os.environ["PATH"]
    os.environ["PATH"] = fakebin + os.pathsep + env_path
    r = run("catalog.py", home=home)
    assert r.returncode == 0, r.stderr
    for name, area in areas.items():
        assert f"## {name}" in r.stdout, name
        for skill in area.get("skills", []):
            assert f"/devflow:{skill}" in r.stdout, skill
    assert "## experimental (off)" in r.stdout
    assert r.stdout.index("- #7 Next thing (priority)") < r.stdout.index("- #3 Later thing"), r.stdout
    with open(gh, "w") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    r = run("catalog.py", home=home)
    os.environ["PATH"] = env_path
    assert r.returncode == 0 and "## planned" not in r.stdout and "## base" in r.stdout, r.stdout

    # tools: check reports shape and install instructions; project tools are never installed
    r = run("tools.py", "check", "stryker", home=home)
    report = json.loads(r.stdout)
    assert report["stryker"]["kind"] == "project" and "install" in report["stryker"] or report["stryker"]["installed"] is True
    r = run("tools.py", "install", "stryker", home=home)
    assert r.returncode != 0 and "does not install it" in r.stderr, r.stderr
    assert run("tools.py", "check", "nope", home=home).returncode != 0
    assert run("tools.py", "path", "stryker", home=home).returncode != 0

print("ok: draw_view fills and escapes; overview writes every diagram in both languages with Areas state and contracts; catalog lists Areas; tools never installs project tools")

# projects.py: the remote name is the key; discover finds repositories two levels down; where/add use local/projects.json
with tempfile.TemporaryDirectory() as tmp:
    vault = os.path.join(tmp, "vault")
    os.makedirs(vault)
    def repo(path, remote=None):
        os.makedirs(path)
        subprocess.run(["git", "init", "-q", path], check=True)
        if remote:
            subprocess.run(["git", "-C", path, "remote", "add", "origin", remote], check=True)
    repo(os.path.join(tmp, "code", "my-clone"), "git@github.com:acme/shop.git")
    repo(os.path.join(tmp, "code", "stack", "api"), "https://github.com/acme/api")
    repo(os.path.join(tmp, "code", "a", "b", "too-deep"))
    repo(os.path.join(tmp, "code", "no-remote"))
    assert run("projects.py", "name", "--dir", os.path.join(tmp, "code", "my-clone")).stdout.strip() == "shop"
    r = run("projects.py", "--vault", vault, "discover", "--root", os.path.join(tmp, "code"))
    assert "+ shop:" in r.stdout and "+ api:" in r.stdout and "+ no-remote:" in r.stdout and "too-deep" not in r.stdout, r.stdout
    assert not os.path.exists(os.path.join(vault, "local", "projects.json")), "discover without --write wrote"
    run("projects.py", "--vault", vault, "add", "shop", "/elsewhere/shop")
    run("projects.py", "--vault", vault, "discover", "--root", os.path.join(tmp, "code"), "--write")
    local = json.load(open(os.path.join(vault, "local", "projects.json")))
    assert local["shop"] == "/elsewhere/shop" and "api" in local and len(local) == 3, local
    assert run("projects.py", "--vault", vault, "where", "api").stdout.strip().endswith(os.path.join("code", "stack", "api"))
    assert run("projects.py", "--vault", vault, "where", "nope").returncode == 1
    prof = json.loads(run("projects.py", "--vault", vault, "profile", "--dir", os.path.join(tmp, "code", "my-clone")).stdout)
    assert prof["name"] == "shop" and prof["profile"].endswith(os.path.join("devflow", "projects", "shop.md")) and not prof["exists"]
print("ok projects: remote name, discover (depth, dry run, existing entries win), where, add, profile")

# tracker.py: build suggests roles, keeps the user's choices on rebuild, role answers or refuses, doubtful lists what to check
DISCOVERY = {"data": {"statuses": [
    {"id": "1", "name": "To do", "category": "new"}, {"id": "2", "name": "In development", "category": "indeterminate"},
    {"id": "3", "name": "Code Review", "category": "indeterminate"}, {"id": "4", "name": "Done", "category": "done"},
    {"id": "5", "name": "Execução", "category": "indeterminate"}, {"id": "6", "name": "Validação", "category": "indeterminate"}],
    "workTypes": [{"id": "10", "name": "Story", "statusIds": ["1", "2", "3", "4"]},
                  {"id": "11", "name": "Research", "statusIds": ["1", "5", "6", "4"]}]}}
with tempfile.TemporaryDirectory() as vault:
    src = os.path.join(vault, "d.json")
    json.dump(DISCOVERY, open(src, "w"))
    r = run("tracker.py", "--vault", vault, "build", "--site", "acme.atlassian.net", "--project", "ABC", src)
    assert "dry run" in r.stdout and not os.path.exists(os.path.join(vault, "devflow", "tracker.json"))
    run("tracker.py", "--vault", vault, "build", "--site", "acme.atlassian.net", "--project", "ABC", src, "--write")
    role = lambda t, rl: run("tracker.py", "--vault", vault, "role", "--project", "ABC", "--type", t, "--role", rl)
    assert json.loads(role("Story", "in_code_review").stdout)["name"] == "Code Review"
    assert role("Research", "in_code_review").returncode == 3
    assert role("Epic", "in_development").returncode == 2
    doubtful = json.loads(run("tracker.py", "--vault", vault, "doubtful").stdout)
    assert {(d["type"], d["role"], d["reason"]) for d in doubtful} == {("Research", "in_development", "inexact name"), ("Research", "in_code_review", "empty")}, doubtful
    assert run("tracker.py", "--vault", vault, "set-role", "--project", "ABC", "--type", "Research", "--role", "in_development", "--status", "Nope").returncode != 0
    run("tracker.py", "--vault", vault, "set-role", "--project", "ABC", "--type", "Research", "--role", "in_development", "--status", "validação")
    run("tracker.py", "--vault", vault, "set-role", "--project", "ABC", "--type", "Story", "--role", "in_code_review", "--none")
    run("tracker.py", "--vault", vault, "build", "--site", "acme.atlassian.net", "--project", "ABC", src, "--write")
    assert json.loads(role("Research", "in_development").stdout) == {"id": "6", "name": "Validação", "source": "user"}
    assert role("Story", "in_code_review").returncode == 3, "a 'do not move' choice survives a rebuild"
    assert "Validação *" in run("tracker.py", "--vault", vault, "show").stdout
print("ok tracker: build (dry run, suggestions), role (status, no role, unknown type), doubtful, set-role, rebuild keeps choices")
