#!/usr/bin/env python3
"""Test of tasks.py in a temporary workspace with a fake HOME.

Usage: python3 test_tasks.py
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TODAY = datetime.date.today().isoformat()

try:
    import yaml
    parse_scalar = lambda text: yaml.safe_load(text)
except ImportError:
    parse_scalar = lambda text: json.loads(text) if text.startswith(("\"", "[")) else text


def frontmatter(path):
    text = open(path, encoding="utf-8", newline="").read()
    assert "\r" not in text, f"{path} has CRLF"
    head = text.split("---\n")[1]
    return {line.split(":", 1)[0]: parse_scalar(line.split(":", 1)[1].strip()) for line in head.strip().split("\n")}


def snapshot(folder):
    return {os.path.relpath(os.path.join(d, n), folder): open(os.path.join(d, n), "rb").read() for d, _, names in os.walk(folder) for n in names}


with tempfile.TemporaryDirectory() as home:
    vault = os.path.join(home, "vault")
    ws = os.path.join(vault, "issues", "ABC-1")
    folder = os.path.join(ws, "tasks")
    os.makedirs(folder)
    os.makedirs(os.path.join(home, ".config", "devflow"))
    json.dump({"vault": vault, "language": "pt-BR"}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))
    repo = os.path.join(home, "repo")
    os.makedirs(os.path.join(repo, ".git"))
    os.makedirs(os.path.join(repo, "src"))
    shutil.copy(os.path.join(ROOT, "templates", "issue", "pt-BR", "log.md"), os.path.join(ws, "log.md"))
    shutil.copy(os.path.join(ROOT, "templates", "issue", "pt-BR", "planning.md"), os.path.join(folder, "1-planejamento.md"))
    env = {**os.environ, "HOME": home, "USERPROFILE": home}

    def run(*args):
        return subprocess.run([sys.executable, os.path.join(HERE, "tasks.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", env=env)

    def create(tasks, *extra, workspace="ABC-1"):
        path = os.path.join(home, "input.json")
        open(path, "w", encoding="utf-8-sig").write(json.dumps(tasks, ensure_ascii=False))
        return run("create", "--workspace", workspace, "--input", path, *extra)

    def task(slug, **fields):
        return {"title": slug.replace("-", " "), "slug": slug, "description": "d", "depends_on": [], "paths": [repo],
                "sections": {"Contexto": "c", "O que": "o", "Criterios de aceite": "- [ ] testes verdes\n- [ ] query sem linha"}, **fields}

    planning = os.path.join(folder, "1-planejamento.md")
    log = os.path.join(ws, "log.md")

    r = create([task("primeira"), task("segunda", depends_on=["primeira"], paths=[os.path.join(repo, "src"), "/other/machine"])],
               "--finish")
    assert r.returncode == 0, r.stderr
    assert "/other/machine" in r.stderr and "warning" in r.stderr, r.stderr
    assert sorted(os.listdir(ws)) == ["log.md", "tasks"], os.listdir(ws)
    assert sorted(os.listdir(folder)) == ["1-planejamento.md", "2-primeira.md", "3-segunda.md"], os.listdir(folder)
    assert len(r.stdout.strip().split("\n")) == 4, r.stdout
    second = frontmatter(os.path.join(folder, "3-segunda.md"))
    assert second["status"] == "ready-for-development" and str(second["timestamp"]) == TODAY and second["issue"] == "[[index]]", second
    assert second["depends_on"] == ["[[2-primeira]]"], second
    body = open(os.path.join(folder, "2-primeira.md"), encoding="utf-8").read()
    assert "# O que\n\no\n" in body and "# Por que\n\n# Criterios de aceite\n\n- [ ] testes verdes\n- [ ] query sem linha\n\n# Decisões\n\n# Revisão\n\n# Histórico\n\n- " in body, body
    plan_text = open(planning, encoding="utf-8").read()
    assert "Tasks criadas:\n\n- [ ] [[2-primeira]]\n- [ ] [[3-segunda]]\n\n# Conhecimento" in plan_text, plan_text
    assert frontmatter(planning)["status"] == "done"
    log_text = open(log, encoding="utf-8").read()
    assert log_text == f"# Log\n\n## {TODAY}\n\n**Plan**: 2 Tasks criadas (machine, repo).\n", log_text

    weird = 'Rota "interna": usuário # loja'
    r = create([task("terceira", title=weird, depends_on=["2-primeira", "quarta"]), task("quarta", paths=[])],
               workspace=ws)
    assert r.returncode == 0, r.stderr
    third = frontmatter(os.path.join(folder, "4-terceira.md"))
    assert third["title"] == weird and third["depends_on"] == ["[[2-primeira]]", "[[5-quarta]]"], third
    assert frontmatter(planning)["status"] == "done"
    log_text = open(log, encoding="utf-8").read()
    assert log_text.startswith(f"# Log\n\n## {TODAY}\n\n**Replan**: 2 Tasks criadas (repo).\n\n## {TODAY}\n\n**Plan**"), log_text
    assert "- [ ] [[3-segunda]]\n- [ ] [[4-terceira]]\n- [ ] [[5-quarta]]\n" in open(planning, encoding="utf-8").read()

    before = snapshot(ws)
    r = create([task("sexta"), task("setima", depends_on=["nao-existe"])])
    assert r.returncode != 0 and "nothing was written" in r.stderr and "nao-existe" in r.stderr, r.stderr
    assert snapshot(ws) == before
    r = create([task("sexta"), task("sexta")])
    assert r.returncode != 0 and "repeated" in r.stderr and snapshot(ws) == before, r.stderr
    r = create([task("Sexta Feira")])
    assert r.returncode != 0 and "kebab-case" in r.stderr and snapshot(ws) == before, r.stderr
    r = create([task("sexta", sections={"Inexistente": "x"})])
    assert r.returncode != 0 and "script-owned sections" in r.stderr and snapshot(ws) == before, r.stderr

    def inp(data, name="in.json"):
        path = os.path.join(home, name)
        open(path, "w", encoding="utf-8").write(json.dumps(data, ensure_ascii=False))
        return path

    def step(*args):
        return run(args[0], "--workspace", "ABC-1", *args[1:])

    second_file = os.path.join(folder, "2-primeira.md")
    before = snapshot(ws)
    for refused, why in ((("close", "--task", "primeira"), "only from testing"),
                         (("status", "--task", "primeira", "--status", "code-review"), "not allowed"),
                         (("check", "--task", "primeira", "--input", inp({"criterion": 1, "evidence": "e"})), "only in testing")):
        r = step(*refused)
        assert r.returncode != 0 and why in r.stderr and snapshot(ws) == before, (refused, r.stderr)

    assert step("status", "--task", "primeira", "--status", "in-development").returncode == 0
    assert step("status", "--task", "primeira", "--status", "code-review").returncode == 0
    r = step("status", "--task", "primeira", "--status", "testing")
    assert r.returncode != 0 and "only through `tasks.py review`" in r.stderr, r.stderr
    r = step("review", "--task", "primeira", "--verdict", "changes", "--input", inp({"reviewer": "agente"}))
    assert r.returncode != 0 and "findings" in r.stderr, r.stderr
    r = step("review", "--task", "primeira", "--verdict", "changes", "--input", inp({"reviewer": "agente", "findings": ["falta trava"]}))
    assert r.returncode == 0 and "code-review → in-development" in r.stdout, r.stdout
    assert step("status", "--task", "primeira", "--status", "code-review").returncode == 0
    assert step("review", "--task", "primeira", "--verdict", "approve", "--input", inp({"reviewer": "Lucas"})).returncode == 0
    assert frontmatter(second_file)["status"] == "ready-for-test"
    r = step("review", "--task", "primeira", "--verdict", "approve", "--input", inp({"reviewer": "segundo"}))
    assert r.returncode == 0 and "stays ready-for-test" in r.stdout and frontmatter(second_file)["status"] == "ready-for-test", r.stdout
    r = step("review", "--task", "primeira", "--verdict", "changes", "--input", inp({"reviewer": "Lucas", "findings": ["país vazio"]}))
    assert r.returncode == 0 and "ready-for-test → in-development" in r.stdout, r.stdout
    assert step("status", "--task", "primeira", "--status", "code-review").returncode == 0
    assert step("review", "--task", "primeira", "--verdict", "approve", "--input", inp({"reviewer": "Lucas"})).returncode == 0
    assert step("status", "--task", "primeira", "--status", "testing").returncode == 0
    r = step("review", "--task", "primeira", "--verdict", "changes", "--input", inp({"reviewer": "Lucas", "findings": ["x"]}))
    assert r.returncode != 0 and "code-review or ready-for-test" in r.stderr, r.stderr
    r = step("close", "--task", "primeira")
    assert r.returncode != 0 and "[1, 2]" in r.stderr, r.stderr
    assert step("check", "--task", "primeira", "--input", inp({"criterion": 1, "evidence": "835 testes verdes"})).returncode == 0
    r = step("check", "--task", "primeira", "--input", inp({"criterion": 1, "evidence": "de novo"}))
    assert r.returncode != 0 and "already ticked" in r.stderr, r.stderr
    r = step("check", "--task", "primeira", "--input", inp({"criterion": 3, "evidence": "x"}))
    assert r.returncode != 0 and "from 1 to 2" in r.stderr, r.stderr
    r = step("status", "--task", "primeira", "--status", "in-development")
    assert r.returncode != 0 and "reason" in r.stderr, r.stderr
    r = step("edit", "--task", "primeira", "--input", inp({"sections": {"Criterios de aceite": "- [ ] testes verdes\n- [ ] query sem linha"}}))
    assert r.returncode != 0 and "ticked criterion" in r.stderr, r.stderr
    assert step("check", "--task", "primeira", "--input", inp({"criterion": 2, "evidence": "query sem linha"})).returncode == 0
    r = step("close", "--task", "2-primeira")
    assert r.returncode == 0 and len(r.stdout.strip().split("\n")) == 2, (r.stdout, r.stderr)
    first = frontmatter(second_file)
    assert first["status"] == "done" and str(first["timestamp"]) == TODAY, first
    text = open(second_file, encoding="utf-8").read()
    assert "- [x] testes verdes\n  - Evidência (" + TODAY + "): 835 testes verdes\n- [x] query sem linha" in text, text
    assert ": pede mudança (agente)\n\n- falta trava" in text and ": aprovada (Lucas)" in text, text
    assert ": aprovada (segundo)" in text and ": pede mudança (Lucas)\n\n- país vazio" in text, text
    history = text.split("# Histórico\n")[1]
    assert [line.split(" ", 3)[3] for line in history.strip().split("\n")] == [
        "→ ready-for-development", "ready-for-development → in-development", "in-development → code-review",
        "code-review → in-development: pede mudança", "in-development → code-review", "code-review → ready-for-test: aprovada",
        "ready-for-test → in-development: pede mudança", "in-development → code-review", "code-review → ready-for-test: aprovada",
        "ready-for-test → testing", "testing → done"], history
    assert "- [x] [[2-primeira]]\n- [ ] [[3-segunda]]" in open(planning, encoding="utf-8").read()
    log_before = open(log, "rb").read()
    r = step("close", "--task", "primeira")
    assert r.returncode == 0 and "unchanged" in r.stdout and open(log, "rb").read() == log_before, (r.returncode, r.stdout, r.stderr)
    before = snapshot(ws)
    for refused in (("decide", "--task", "primeira", "--input", inp({"title": "t", "body": "b"})),
                    ("block", "--task", "primeira", "--input", inp({"reason": "r"})),
                    ("edit", "--task", "primeira", "--input", inp({"title": "novo"}))):
        r = step(*refused)
        assert r.returncode != 0 and "is done" in r.stderr and snapshot(ws) == before, (refused, r.stderr)
    r = create([task("primeira")])
    assert r.returncode != 0 and "status done" in r.stderr and snapshot(ws) == before, r.stderr

    third_file = os.path.join(folder, "3-segunda.md")
    assert step("block", "--task", "segunda", "--input", inp({"reason": 'deploy "da" API'})).returncode == 0
    assert frontmatter(third_file)["blocked"] == 'deploy "da" API'
    assert step("unblock", "--task", "segunda").returncode == 0 and "blocked" not in frontmatter(third_file)
    assert "unchanged" in step("unblock", "--task", "segunda").stdout
    assert step("decide", "--task", "segunda", "--input", inp({"title": "Fila", "body": "Usa a fila."})).returncode == 0
    assert step("decide", "--task", "segunda", "--input", inp({"title": "Trava", "body": "Trava o parceiro."})).returncode == 0
    text = open(third_file, encoding="utf-8").read()
    assert f"# Decisões\n\n## {TODAY}: Fila\n\nUsa a fila.\n\n## {TODAY}: Trava\n\nTrava o parceiro.\n\n# Revisão" in text, text
    before = snapshot(ws)
    r = step("edit", "--task", "segunda", "--input", inp({"sections": {"Como": "novo como"}}), "--dry-run")
    assert r.returncode == 0 and "+novo como" in r.stdout and snapshot(ws) == before, r.stdout
    r = step("edit", "--task", "segunda", "--input", inp({"sections": {"Decisões": "x"}}))
    assert r.returncode != 0 and "decide" in r.stderr and snapshot(ws) == before, r.stderr
    assert step("edit", "--task", "segunda", "--input", inp({"sections": {"Como": "novo como"}})).returncode == 0
    assert "# Como\n\nnovo como\n\n# Por que" in open(third_file, encoding="utf-8").read()

    old = os.path.join(folder, "4-terceira.md")
    old_text = open(old, encoding="utf-8").read().replace("status: ready-for-development", "status: blocked")
    open(old, "w", encoding="utf-8").write(old_text)
    r = step("status", "--task", "terceira", "--status", "in-development")
    assert r.returncode != 0 and "migrate" in r.stderr, r.stderr
    before = snapshot(ws)
    r = step("migrate", "--dry-run")
    assert r.returncode == 0 and "4-terceira.md: blocked → in-development" in r.stdout and snapshot(ws) == before, r.stdout
    assert step("migrate").returncode == 0
    migrated = frontmatter(old)
    assert migrated["status"] == "in-development" and migrated["blocked"], migrated
    assert "unchanged" in step("migrate").stdout

    fresh = os.path.join(vault, "issues", "XYZ-2")
    os.makedirs(fresh)
    open(os.path.join(fresh, "index.md"), "w", encoding="utf-8").write(f"---\ntype: Issue\npaths:\n  - {repo}\n---\n")
    r = run("planning", "--workspace", "XYZ-2", "--input", inp({"context": "de onde vem"}))
    assert r.returncode == 0, r.stderr
    fresh_planning = os.path.join(fresh, "tasks", "1-planejamento.md")
    fp = frontmatter(fresh_planning)
    assert fp["status"] == "in-development" and fp["paths"] == [repo], fp
    assert "# Contexto\n\nde onde vem\n" in open(fresh_planning, encoding="utf-8").read()
    assert "unchanged" in run("planning", "--workspace", "XYZ-2").stdout
    assert run("planning", "--workspace", "ABC-1").stdout.strip().endswith("(reopened)")
    assert frontmatter(planning)["status"] == "in-development"
    assert step("edit", "--task", "1-planejamento", "--input", inp({"sections": {"Contexto": "decisões"}})).returncode == 0
    r = step("status", "--task", "1-planejamento", "--status", "code-review")
    assert r.returncode != 0 and "Planning" in r.stderr, r.stderr

    guard = os.path.join(HERE, "task_guard.py")

    def guarded(path, tool="Edit"):
        payload = json.dumps({"tool_name": tool, "tool_input": {"file_path": path}})
        return subprocess.run([sys.executable, guard], input=payload, capture_output=True, text=True, env=env).returncode

    assert guarded(third_file) == 2 and guarded(third_file, "Write") == 2
    assert guarded(os.path.join(ws, "log.md")) == 0 and guarded(os.path.join(ws, "scripts", "in.json")) == 0
    assert guarded(third_file, "Read") == 0 and guarded(os.path.join(home, "other", "tasks", "x.md")) == 0

    def shell(command, cwd=home, tool="Bash"):
        payload = json.dumps({"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd})
        return subprocess.run([sys.executable, guard], input=payload, capture_output=True, text=True, env=env).returncode

    third_name = os.path.basename(third_file)
    assert shell(f"cat >> {third_file} <<'EOF'\nnote\nEOF") == 2
    assert shell(f"cd {os.path.join(ws, 'tasks')} && cat > 9-new.md <<'EOF'\n---\nEOF") == 2
    assert shell(f"sed -i 's/a/b/' tasks/{third_name}", cwd=ws) == 2
    assert shell(f"echo x | tee tasks/{third_name}", cwd=ws) == 2 and shell("cat x > $W/tasks/1-a.md") == 2
    assert shell(f"Set-Content -Path {third_file} -Value x", tool="PowerShell") == 2
    assert shell(f"cat {third_file} 2>/dev/null; grep -n x tasks/{third_name}", cwd=ws) == 0, "reads pass"
    assert shell(f"python3 scripts/tasks.py edit --workspace {ws} --task 3-x --input in.json > out.txt") == 0
    assert shell(f"devflow tasks edit --workspace {ws} --task 3-x --input in.json > tasks/{third_name}.log", cwd=ws) == 0
    assert shell(f"cd {ws} && ~/.local/bin/devflow tasks status --task 3-x > tasks/{third_name}") == 2, "redirected"
    assert shell(f"echo x > tasks/{third_name} && devflow-tasks status", cwd=ws) == 2
    blocked = subprocess.run([sys.executable, guard], capture_output=True, text=True, env=env,
                             input=json.dumps({"tool_name": "Bash", "tool_input": {"command": f"echo x > {third_file}"}, "cwd": home}))
    assert blocked.returncode == 2 and "devflow tasks planning|create" in blocked.stderr and "python3" not in blocked.stderr, blocked.stderr
    assert shell(f"echo x > {os.path.join(home, 'other', 'tasks', 'x.md')}") == 0, "outside the Vault"
    assert shell(f"python - <<'EOF'\nprint(1) > tasks/{third_name}\nEOF", cwd=ws) == 0, "heredoc body is data"

    os.remove(planning)
    r = create([task("oitava")])
    assert r.returncode != 0 and "no Planning" in r.stderr, r.stderr

print("ok: tasks create numbers, links, ticks the Planning and logs Plan/Replan; invalid batches write nothing; planning, status, review, check, close, block, decide, edit and migrate follow the lifecycle; the guard blocks direct edits and shell writes")
