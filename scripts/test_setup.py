#!/usr/bin/env python3
"""Test of setup.py against a fake HOME: dry run writes nothing, apply is idempotent, keeps foreign settings and CLAUDE.md text,
the created Vault passes kb_verify, and defaults are computed.

Usage: python3 test_setup.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_ROOT = os.path.dirname(HERE)


def run(home, *args):
    env = {**os.environ, "HOME": home, "USERPROFILE": home}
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
        assert f"@{vault.replace(os.sep, '/')}/devflow/conventions.md" in md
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
        assert "(nothing missing)" in r.stdout and r.stdout.count("(no change)") == 4, r.stdout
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


with tempfile.TemporaryDirectory() as home:
    home = os.path.realpath(home)
    vault = os.path.join(home, "vault")
    local_bin = os.path.join(home, ".local", "bin")
    args = ["apply", "--language", "en", "--vault", vault, "--areas", "issue"]
    env = {**os.environ, "HOME": home, "USERPROFILE": home}
    env.pop("CLAUDE_CONFIG_DIR", None)

    def launch(name, *rest):
        return subprocess.run([os.path.join(local_bin, name), *rest], capture_output=True, text=True, env=env, timeout=60)

    r = run(home, *args, "--dry-run")
    assert "+ devflow" in r.stdout and "+ awsq" in r.stdout and "+ dbq" in r.stdout and not os.path.exists(local_bin), r.stdout

    r = run(home, *args)
    assert r.returncode == 0, r.stderr
    for name in ("devflow", "awsq", "dbq"):
        path = os.path.join(local_bin, name)
        assert os.access(path, os.X_OK), name
        text = open(path).read()
        assert "# devflow-launcher" in text and "installed_plugins.json" in text, text
        assert "/cache/" not in text and PLUGIN_ROOT not in text, "a launcher holds a plugin path"
    assert run(home, "check").stdout == ""
    status = json.loads(run(home, "status").stdout)
    assert status["launchers"] == {"devflow": "ok", "awsq": "ok", "dbq": "ok"} and status["up_to_date"] is True, status

    r = launch("devflow", "ctx")
    assert r.returncode != 0 and "not installed" in r.stderr and "devflow@devflow" in r.stderr, r.stderr
    plugins = os.path.join(home, ".claude", "plugins")
    os.makedirs(plugins, exist_ok=True)
    json.dump({"version": 2, "plugins": {"devflow@devflow": [{"scope": "user", "installPath": os.path.join(home, "gone")}]}},
              open(os.path.join(plugins, "installed_plugins.json"), "w"))
    r = launch("devflow", "ctx")
    assert r.returncode != 0 and "missing" in r.stderr, r.stderr
    json.dump({"version": 2, "plugins": {"devflow@devflow": [{"scope": "user", "installPath": PLUGIN_ROOT}]}},
              open(os.path.join(plugins, "installed_plugins.json"), "w"))
    r = launch("devflow", "ctx")
    assert r.returncode == 0 and json.loads(r.stdout)["plugin"] == PLUGIN_ROOT, (r.stdout, r.stderr)
    old_version = os.path.join(home, "cache", "devflow", "old")
    os.makedirs(os.path.join(old_version, "scripts"))
    open(os.path.join(old_version, "scripts", "tasks.py"), "w").write("")
    entry = lambda scope, path: {"scope": scope, "installPath": path}
    registry = os.path.join(plugins, "installed_plugins.json")
    json.dump({"version": 2, "plugins": {"devflow@devflow": [entry("user", old_version)]}}, open(registry, "w"))
    for name, target in (("devflow", "scripts/devflow.py"), ("awsq", "scripts/awsq.sh"), ("dbq", "scripts/dbq.sh")):
        r = launch(name, "--help")
        assert r.returncode == 1 and f"has no {target}" in r.stderr and "/plugin" in r.stderr and "/devflow:setup" in r.stderr, (name, r.returncode, r.stderr)
    json.dump({"version": 2, "plugins": {"devflow@devflow": [entry("project", old_version), entry("user", PLUGIN_ROOT)]}},
              open(registry, "w"))
    r = launch("devflow", "ctx")
    assert r.returncode == 0 and json.loads(r.stdout)["plugin"] == PLUGIN_ROOT, ("the user entry wins", r.stderr)
    json.dump({"version": 2, "plugins": {"devflow@devflow": [entry("local", PLUGIN_ROOT), entry("project", old_version)]}},
              open(registry, "w"))
    r = launch("devflow", "ctx")
    assert r.returncode == 0 and json.loads(r.stdout)["plugin"] == PLUGIN_ROOT, ("no user entry: the first", r.stderr)
    json.dump({"version": 2, "plugins": {"devflow@devflow": []}}, open(registry, "w"))
    r = launch("devflow", "ctx")
    assert r.returncode == 1 and "not installed" in r.stderr, r.stderr
    json.dump({"version": 2, "plugins": {"devflow@devflow": [entry("user", PLUGIN_ROOT)]}}, open(registry, "w"))

    r = launch("devflow", "tasks", "--help")
    assert r.returncode == 0 and "planning" in r.stdout, r.stderr
    r = launch("awsq", "--help")
    assert r.returncode == 1 and "awsq <env> <role>" in r.stdout, (r.stdout, r.stderr)
    r = launch("dbq")
    assert r.returncode == 2 and "usage: dbq" in r.stderr, r.stderr

    devflow_launcher = os.path.join(local_bin, "devflow")
    original = open(devflow_launcher).read()
    open(devflow_launcher, "w").write(original.replace("exec ", "exec  ", 1))
    r = run(home, "check")
    assert "missing or out of date" in r.stdout, r.stdout
    assert json.loads(run(home, "status").stdout)["launchers"]["devflow"] == "outdated"
    os.remove(os.path.join(local_bin, "dbq"))
    assert json.loads(run(home, "status").stdout)["launchers"]["dbq"] == "missing"
    r = run(home, *args)
    assert "~ devflow" in r.stdout and "+ dbq" in r.stdout, r.stdout
    assert open(devflow_launcher).read() == original and run(home, "check").stdout == ""

    foreign = os.path.join(local_bin, "awsq")
    open(foreign, "w").write("#!/usr/bin/env bash\nexec /opt/elsewhere/awsq \"$@\"\n")
    r = run(home, "check")
    assert "not a devflow launcher" in r.stdout and foreign in r.stdout, r.stdout
    r = run(home, *args)
    assert r.returncode == 0 and "WARNING" in r.stdout and foreign in r.stdout and "left as it is" in r.stdout, r.stdout
    commands = r.stdout.split("== commands:")[1].split("WARNING")[0]
    assert "! awsq: not a devflow launcher, left as it is" in commands and "(no change)" not in commands, commands
    assert open(foreign).read() == "#!/usr/bin/env bash\nexec /opt/elsewhere/awsq \"$@\"\n", "a foreign file was overwritten"
    assert json.loads(run(home, "status").stdout)["launchers"]["awsq"] == "foreign"
    os.remove(foreign)
    os.symlink("/opt/elsewhere/awsq", foreign)
    run(home, *args)
    assert os.path.islink(foreign), "a foreign symlink was replaced"
    print("ok launchers: dry run, install, run the plugin from installed_plugins.json, no plugin path inside, "
          "update an outdated one, reinstall a missing one, skip and report a foreign file, check and status")

