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
                "sections": {"Contexto": "c", "O que": "o", "Criterios de aceite": "- testes verdes"}, **fields}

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
    assert second["status"] == "todo" and str(second["timestamp"]) == TODAY and second["issue"] == "[[index]]", second
    assert second["depends_on"] == ["[[2-primeira]]"], second
    body = open(os.path.join(folder, "2-primeira.md"), encoding="utf-8").read()
    assert "# O que\n\no\n" in body and "# Por que\n\n# Criterios de aceite\n\n- testes verdes\n" in body, body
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
    assert r.returncode != 0 and "unknown sections" in r.stderr and snapshot(ws) == before, r.stderr

    r = run("close", "--workspace", "ABC-1", "--task", "2-primeira")
    assert r.returncode == 0 and len(r.stdout.strip().split("\n")) == 2, (r.stdout, r.stderr)
    first = frontmatter(os.path.join(folder, "2-primeira.md"))
    assert first["status"] == "done" and str(first["timestamp"]) == TODAY, first
    assert "- [x] [[2-primeira]]\n- [ ] [[3-segunda]]" in open(planning, encoding="utf-8").read()
    assert frontmatter(planning)["type"] == "Task" and frontmatter(planning)["status"] == "done"
    log_before = open(log, "rb").read()
    r = run("close", "--workspace", "ABC-1", "--task", "primeira")
    assert r.returncode == 0 and "unchanged" in r.stdout and open(log, "rb").read() == log_before, (r.returncode, r.stdout, r.stderr)

    before = snapshot(ws)
    r = create([task("primeira")])
    assert r.returncode != 0 and "status done" in r.stderr and snapshot(ws) == before, r.stderr

    os.remove(planning)
    r = create([task("oitava")])
    assert r.returncode != 0 and "no Planning" in r.stderr, r.stderr

print("ok: tasks create numbers, links, ticks the Planning and logs Plan/Replan; invalid batches write nothing; close ticks once")
