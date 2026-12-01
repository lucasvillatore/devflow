#!/usr/bin/env python3
"""Test of setup.py against a fake HOME: dry run writes nothing, apply is idempotent, keeps foreign settings and CLAUDE.md text,
the created Vault passes kb_verify, defaults are computed, and a Vault in the old layout is migrated without losing anything.

Usage: python3 test_setup.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(home, *args):
    env = {**os.environ, "HOME": home}
    return subprocess.run([sys.executable, os.path.join(HERE, "setup.py"), *args], env=env, capture_output=True, text=True)


for language in ("pt-BR", "en"):
    with tempfile.TemporaryDirectory() as home:
        claude = os.path.join(home, ".claude")
        os.makedirs(claude)
        json.dump({"theme": "auto", "permissions": {"deny": ["Bash(rm -rf *)"]}}, open(os.path.join(claude, "settings.json"), "w"))
        open(os.path.join(claude, "CLAUDE.md"), "w").write("# Mine\n\nKeep me.\n")
        vault = os.path.join(home, "vault")
        args = ["apply", "--language", language, "--vault", vault, "--areas", "issue,planning"]

        r = run(home, "check")
        assert "not set up" in r.stdout, r.stdout

        r = run(home, *args, "--dry-run")
        assert r.returncode == 0, r.stderr
        assert not os.path.exists(vault) and not os.path.exists(os.path.join(home, ".config")), "dry run wrote files"

        r = run(home, *args)
        assert r.returncode == 0, r.stderr
        settings = json.load(open(os.path.join(claude, "settings.json")))
        assert settings["theme"] == "auto" and settings["autoMemoryEnabled"] is False
        assert "Bash(rm -rf *)" in settings["permissions"]["deny"]
        md = open(os.path.join(claude, "CLAUDE.md")).read()
        assert md.startswith("# Mine\n\nKeep me.\n") and md.count("devflow:start") == 1
        assert f"@{vault}/devflow/conventions.md" in md
        config = json.load(open(os.path.join(home, ".config", "devflow", "config.json")))
        assert config["areas"] == ["base", "issue", "knowledge", "planning"], config

        r = run(home, "check")
        assert r.stdout == "", r.stdout
        open(os.path.join(claude, "CLAUDE.md"), "w").write(md.replace("**Issue**", "**Old Issue**"))
        r = run(home, "check")
        assert "out of date" in r.stdout, r.stdout
        open(os.path.join(claude, "CLAUDE.md"), "w").write(md.split("<!-- devflow:end -->")[0])
        r = run(home, "check")
        assert "broken" in r.stdout, r.stdout
        r = run(home, *args, "--dry-run")
        assert r.returncode != 0 and "only one of the devflow markers" in r.stderr, r.stderr
        open(os.path.join(claude, "CLAUDE.md"), "w").write(md)
        os.remove(os.path.join(vault, "devflow", "conventions.md"))
        r = run(home, "check")
        assert "out of date" in r.stdout, r.stdout
        r = run(home, *args)
        assert "+ devflow/conventions.md" in r.stdout, r.stdout

        r = run(home, *args)
        assert "(nothing missing)" in r.stdout and r.stdout.count("(no change)") == 3, r.stdout
        assert open(os.path.join(claude, "CLAUDE.md")).read() == md

        r = run(home, "apply", "--language", language, "--vault", vault, "--areas", "issue")
        assert r.returncode == 0, r.stderr

        status = json.loads(run(home, "status").stdout)
        assert status["up_to_date"] is True and status["config"]["language"] == language, status
        assert "lizard" in status["tools"] and "stryker" not in status["tools"], status["tools"]

        other = "en" if language == "pt-BR" else "pt-BR"
        before = sorted(os.listdir(vault))
        r = run(home, "apply", "--language", other, "--vault", vault, "--areas", "issue")
        assert r.returncode == 0 and f"knowledge base is in {language}" in r.stdout, r.stdout
        assert sorted(os.listdir(vault)) == before, "changing the language copied another skeleton into the Vault"
        assert run(home, "check").stdout == ""
        run(home, "apply", "--language", language, "--vault", vault, "--areas", "issue")

        for rel in ("knowledge/.kb/base.yaml", "local/aws.json", "devflow/projects/README.md"):
            assert os.path.exists(os.path.join(vault, rel)), rel
        assert "local/" in open(os.path.join(vault, ".gitignore")).read()
        d = json.loads(run(home, "defaults").stdout)
        assert d["vault"] == vault and d["language"] == language and d["areas"] == ["base", "issue", "knowledge"], d
        v = subprocess.run([sys.executable, os.path.join(HERE, "kb_verify.py"), "--base", os.path.join(vault, "knowledge")], capture_output=True, text=True)
        assert v.returncode == 0, v.stdout
    print(f"ok {language}: dry run, apply, idempotence, foreign settings kept, check, status, language switch, vault verifies")


# Migration: a Vault in the old layout (base at the root, investigate/, Local path lines, tracker.md, workflow.md)
import shutil  # noqa: E402
OLD = {
    "devflow/tracker.md": "# Tracker\n\n- Ferramenta: Jira\n- Site: acme.atlassian.net\n",
    "devflow/workflow.md": "# Workflow das Tasks\n",
    "devflow/investigate/README.md": "# Investigate\nnotas do time\n",
    "devflow/investigate/aws.json": '{"sso_session": "acme", "profiles": {"stg/dev": {"profile": "acme-stg"}}}\n',
    "devflow/projects/shop.md": "# shop\n\n- Caminho local: ~/code/shop\n- Branch default: main\n",
    "devflow/conventions.md": "# Convenções de código\n\nConvenções do time que valem em todos os repositórios. O devflow importa este arquivo no CLAUDE.md global.\n\n## Deploy\n\nPor branch.\n",
    "issues/ABC-12/index.md": "x\n",
    ".gitignore": "issues/\n",
}
with tempfile.TemporaryDirectory() as home:
    os.makedirs(os.path.join(home, ".claude"))
    vault = os.path.join(home, "vault")
    template = os.path.join(os.path.dirname(HERE), "templates", "vault", "pt-BR", "knowledge")
    shutil.copytree(template, vault)
    for rel, content in OLD.items():
        os.makedirs(os.path.dirname(os.path.join(vault, rel)), exist_ok=True)
        open(os.path.join(vault, rel), "w").write(content)
    args = ["apply", "--language", "pt-BR", "--vault", vault, "--areas", "issue"]
    json.dump({"language": "pt-BR", "vault": vault, "areas": ["base"]}, open(os.path.join(home, "cfg.json"), "w"))
    os.makedirs(os.path.join(home, ".config", "devflow"))
    shutil.copy(os.path.join(home, "cfg.json"), os.path.join(home, ".config", "devflow", "config.json"))
    assert "older layout" in run(home, "check").stdout
    d = json.loads(run(home, "defaults").stdout)
    assert d["tracker"] == {"site": "acme.atlassian.net", "projects": ["ABC"]} and d["repo_roots"] == ["~/code"], d

    r = run(home, *args, "--dry-run")
    assert r.returncode == 0 and ".kb → knowledge/.kb" in r.stdout and "+ knowledge/" not in r.stdout, r.stdout
    assert os.path.exists(os.path.join(vault, ".kb")), "dry run moved files"
    r = run(home, *args)
    assert r.returncode == 0, r.stderr
    assert os.path.exists(os.path.join(vault, "knowledge", ".kb", "base.yaml")) and not os.path.exists(os.path.join(vault, ".kb"))
    assert json.load(open(os.path.join(vault, "local", "aws.json")))["sso_session"] == "acme"
    assert json.load(open(os.path.join(vault, "local", "projects.json"))) == {"shop": "~/code/shop"}
    profile = open(os.path.join(vault, "devflow", "projects", "shop.md")).read()
    assert "Caminho local" not in profile and "Branch default: main" in profile, profile
    conventions = open(os.path.join(vault, "devflow", "conventions.md")).read()
    assert conventions.startswith("# Convenções do time") and "## Deploy\n\nPor branch." in conventions
    assert not os.path.exists(os.path.join(vault, "devflow", "investigate"))
    retired = [n for n in os.listdir(os.path.join(vault, "issues")) if n.startswith("devflow-migration-")]
    assert len(retired) == 1
    kept = os.path.join(vault, "issues", retired[0], "devflow")
    assert open(os.path.join(kept, "investigate", "README.md")).read().endswith("notas do time\n")
    assert os.path.exists(os.path.join(kept, "tracker.md")) and os.path.exists(os.path.join(kept, "workflow.md"))
    assert "local/" in open(os.path.join(vault, ".gitignore")).read()
    assert run(home, "check").stdout == "", "after migrating, the setup is up to date"
    r = run(home, *args)
    assert "migration" not in r.stdout and "(nothing missing)" in r.stdout, r.stdout
    v = subprocess.run([sys.executable, os.path.join(HERE, "kb_verify.py"), "--base", os.path.join(vault, "knowledge")], capture_output=True, text=True)
    assert v.returncode == 0, v.stdout
print("ok migration: old layout moved to knowledge/ and local/, profiles keep their content, retired files kept, idempotent")
