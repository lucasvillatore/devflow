#!/usr/bin/env python3
"""Test of the scripts that build pages and catalogs: overview.py, draw_view.py, catalog.py and tools.py.

Usage: python3 test_scripts.py
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def run(script, *args, home=None):
    env = {**os.environ, **({"HOME": home, "USERPROFILE": home} if home else {})}
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True, env=env, timeout=120)


def fake_gh(path, body):
    """A fake executable in Python; on Windows a .cmd next to it lets the PATH find it."""
    with open(path, "w") as handle:
        handle.write("#!/usr/bin/env python3\n" + body + "\n")
    os.chmod(path, 0o755)
    if os.name == "nt":
        with open(path + ".cmd", "w") as handle:
            handle.write(f'@"{sys.executable}" "%~dp0{os.path.basename(path)}" %*\n')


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
    fake_gh(gh, f"print({json.dumps(json.dumps(issues))})")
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
    fake_gh(gh, "raise SystemExit(1)")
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

    ws = os.path.join(vault, "issues", "ABC-9")
    tasks_dir = os.path.join(ws, "tasks")
    repo = os.path.join(home, "repo-a")
    os.makedirs(os.path.join(repo, ".git"))
    os.makedirs(os.path.join(repo, "src"))
    os.makedirs(tasks_dir)
    open(os.path.join(ws, "index.md"), "w", encoding="utf-8").write("---\ntype: Issue\ntitle: \"Board </script> test\"\ndescription: d\n---\n")
    open(os.path.join(ws, "log.md"), "w", encoding="utf-8").write("# Log\n")
    planning = open(os.path.join(PLUGIN, "templates", "issue", "pt-BR", "planning.md"), encoding="utf-8").read()
    open(os.path.join(tasks_dir, "1-planejamento.md"), "w", encoding="utf-8").write(planning)
    batch = [{"title": "A", "slug": "a", "paths": [os.path.join(repo, "src")],
              "sections": {"Como": "- [x] not a criterion", "Criterios de aceite": "- [x] one\n- [ ] two"}},
             {"title": "B", "slug": "b", "depends_on": ["a"], "paths": [repo]}]
    json.dump(batch, open(os.path.join(home, "batch.json"), "w", encoding="utf-8"))
    assert run("tasks.py", "create", "--workspace", "ABC-9", "--input", os.path.join(home, "batch.json"), "--finish", home=home).returncode == 0
    hand = ("---\ntype: Task\ntitle: C\ndescription: by hand\nstatus: in-development\nblocked: \"deploy\"\n"
            "depends_on:\n  - \"[[3-b]]\"\n  - \"[[2-a]]\"\n"
            "paths:\n  - " + repo + "\ntimestamp: 2026-01-01\n---\n\n# Contexto\n\n# Criterios de aceite\n\n- [ ] x\n\n"
            "# Decisões\n\n## 01/01: first\n\n- a\n\n## 02/01: second\n\n# Revisão\n\n## 2026-01-02 10:00: pede mudança (agente)\n\n- y\n\n"
            "# Histórico\n\n- 2026-01-01 09:00 → ready-for-development\n- 2026-01-03 11:30 code-review → in-development: pede mudança\n")
    open(os.path.join(tasks_dir, "4-c.md"), "w", encoding="utf-8").write(hand)
    assert run("tasks.py", "status", "--workspace", "ABC-9", "--task", "a", "--status", "in-development", home=home).returncode == 0
    r = run("kanban.py", "--workspace", "ABC-9", home=home)
    assert r.returncode == 0, r.stderr
    page = open(os.path.join(ws, "kanban.html"), encoding="utf-8").read()
    assert page.count("</script>") == page.count("<script"), "an unescaped </script> broke the page"
    board = data_block(page)
    by_n = {t["n"]: t for t in board["tasks"]}
    assert board["title"] == "Board </script> test" and board["labels"]["code-review"] == "Em revisão"
    assert board["statuses"] == ["ready-for-development", "in-development", "code-review", "ready-for-test", "testing", "done"]
    assert [(n, by_n[n]["status"], by_n[n]["wave"], by_n[n]["deps"]) for n in (1, 2, 3, 4)] == \
        [(1, "done", 0, []), (2, "in-development", 0, []), (3, "ready-for-development", 1, [2]), (4, "in-development", 2, [3, 2])], by_n
    assert (by_n[4]["blocked"], by_n[4]["verdict"], by_n[4]["since"]) == ("deploy", "pede mudança (agente)", "2026-01-03 11:30"), by_n[4]
    assert by_n[3]["blocked"] == "" and by_n[3]["since"].startswith(datetime.date.today().isoformat()), by_n[3]
    assert by_n[2]["ac"] == [1, 2] and by_n[4]["ac"] == [0, 1] and by_n[4]["decisions"] == 2, (by_n[2]["ac"], by_n[4])
    assert by_n[2]["repos"] == ["repo-a"] and by_n[4]["repos"] == ["repo-a"], (by_n[2]["repos"], by_n[4]["repos"])
    assert "t2 -.-> t3" in board["graph"] and "class t4 bad" in board["graph"] and "Onda 2" in board["graph"], board["graph"]
    open(os.path.join(tasks_dir, "4-c.md"), "w", encoding="utf-8").write(hand.replace("status: in-development", "status: int"))
    r = run("kanban.py", "--workspace", "ABC-9", home=home)
    assert r.returncode != 0 and "is not one of" in r.stderr, r.stderr
    open(os.path.join(tasks_dir, "4-c.md"), "w", encoding="utf-8").write(hand)
    two = open(os.path.join(tasks_dir, "2-a.md"), encoding="utf-8").read()
    open(os.path.join(tasks_dir, "2-a.md"), "w", encoding="utf-8").write(two.replace("depends_on: []", 'depends_on: ["[[4-c]]"]'))
    r = run("kanban.py", "--workspace", "ABC-9", home=home)
    assert r.returncode != 0 and "cycle" in r.stderr, r.stderr
    os.makedirs(os.path.join(vault, "issues", "empty"))
    assert "no tasks/" in run("kanban.py", "--workspace", "empty", home=home).stderr
    assert "scenarios" not in board, "no registry, no Scenarios tab"

    def scenario(sid, group, title, kind="happy", **more):
        base = {"id": sid, "group": group, "title": title, "kind": kind, "items": ["i1"],
                "precondition": {"text": "logged in", "queries": []}, "steps": ["open the page", "save"],
                "expected": [{"id": "e1", "text": "saved", "evidence": ["screen", "db"]}], "queries": [], "effect": False,
                "depends_on": [], "leaves": "", "challenge": [], "review": {"status": "pending", "at": None, "note": ""},
                "stale": False, "history": [], "rounds": []}
        base.update(more)
        return base

    passed_round = {"n": 1, "version": "abc123", "opened_at": "2026-02-01 10:00", "executor": "claude",
                    "evidence": [{"name": "01-screen.png", "kind": "screen", "sha256": "0", "size": 1, "at": "x",
                                  "source": "script", "expected": ["e1"]}],
                    "facts": {}, "claims": [], "deviations": [], "waiting": None, "received": [], "brief": None,
                    "verdict": {"at": "x", "items": [{"expected": "e1", "result": "passed", "reason": "the row is there",
                                                      "remark": "", "missing": [], "evidence": ["01-screen.png"]}],
                                "result": "passed", "queries": []}}
    registry = {"type": "Scenarios", "version": 1, "collections": [], "rules": [], "tools": [], "notes": [], "findings": [],
                "items": [{"id": "i1", "source": "jira:description", "text": "Saving shows the row </script>", "hash": "h",
                           "class": "testable", "reason": "", "state": "current", "split_from": None},
                          {"id": "i2", "source": "task:2-a.md:criterion:1", "text": "Needs a human phone", "hash": "h2",
                           "class": "testable", "reason": "", "state": "current", "split_from": None}],
                "scenarios": [scenario("CN-01", "A", "Save a row",
                                       purpose={"goal": "Ensure a saved row shows up",
                                                "validates": [{"text": "the row is listed", "expected": ["e1"]}]},
                                       review={"status": "approved", "at": "x", "note": ""},
                                       rounds=[passed_round], challenge=[{"scenario": "CN-01", "verdict": "keep", "origin": "fact", "basis": "ok"}]),
                              scenario("CN-02", "B", "Refuse empty", kind="error")],
                "untestable": [{"items": ["i2"], "reason": "needs a real phone"}],
                "questions": [{"id": "k1", "scenario": "CN-02", "text": "What is the limit?", "answer": None}],
                "authorization": None}
    scenarios_dir = os.path.join(vault, "issues", "SCN-1", "scenarios")
    os.makedirs(scenarios_dir)
    json.dump(registry, open(os.path.join(scenarios_dir, "scenarios.json"), "w", encoding="utf-8"))
    r = run("kanban.py", "--workspace", "SCN-1", home=home)
    assert r.returncode == 0 and "0 Tasks, 3 scenarios" in r.stdout, r.stdout + r.stderr
    page = open(os.path.join(vault, "issues", "SCN-1", "kanban.html"), encoding="utf-8").read()
    assert page.count("</script>") == page.count("<script"), "an unescaped </script> broke the page"
    only = data_block(page)
    assert only["tasks"] == [] and only["title"] == "SCN-1" and only["labels"]["scenarios"] == "Cenários"
    cards = {c["key"]: c for c in only["scenarios"]["cards"]}
    assert cards["CN-01"]["status"] == "passed" and cards["CN-01"]["last"] == "passed" and cards["CN-01"]["rounds"] == 1, cards["CN-01"]
    assert cards["CN-02"]["status"] == "draft" and cards["CN-02"]["questions"] == [{"text": "What is the limit?", "answer": None}]
    assert cards["CN-01"]["sources"] == ["jira:description"] and cards["CN-01"]["evidenceKinds"] == ["db", "screen"], cards["CN-01"]
    assert cards["CN-01"]["roundList"][0]["evidence"][0]["href"] == "scenarios/evidence/CN-01/r1/01-screen.png"
    assert cards["CN-01"]["expected"][0]["result"] == "passed" and cards["CN-01"]["expected"][0]["reason"] == "the row is there"
    assert cards["CN-01"]["challenge"][0]["verdict"] == "keep" and cards["CN-01"]["precondition"] == "logged in"
    assert cards["CN-01"]["purpose"] == {"goal": "Ensure a saved row shows up", "validates": [{"text": "the row is listed", "expected": ["e1"]}]}
    assert cards["CN-02"]["purpose"] == {"goal": "", "validates": []} and cards["u1"]["purpose"]["goal"] == ""
    assert only["labels"]["sGoal"] == "Objetivo" and only["labels"]["sValidates"] == "Valida"
    assert cards["u1"]["status"] == "untestable" and cards["u1"]["reason"] == "needs a real phone" and cards["u1"]["sources"] == ["task:2-a.md:criterion:1"]
    columns = only["scenarios"]["columns"]
    assert columns[0] == "draft" and columns[-1] == "untestable" and "waiting-user" not in columns and "recorded" not in columns, columns
    assert {"to-review", "ready", "running", "passed", "failed"} <= set(columns), columns
    assert only["labels"]["sc:to-review"] == "A revisar" and only["labels"]["sc:untestable"] == "Não testável"
    assert only["scenarios"]["groups"] == ["A", "B"]
    two = open(os.path.join(tasks_dir, "2-a.md"), encoding="utf-8").read()
    open(os.path.join(tasks_dir, "2-a.md"), "w", encoding="utf-8").write(two.replace('depends_on: ["[[4-c]]"]', "depends_on: []"))
    mixed = os.path.join(vault, "issues", "ABC-9", "scenarios")
    os.makedirs(mixed)
    json.dump(registry, open(os.path.join(mixed, "scenarios.json"), "w", encoding="utf-8"))
    assert run("kanban.py", "--workspace", "ABC-9", home=home).returncode == 0
    both = data_block(open(os.path.join(ws, "kanban.html"), encoding="utf-8").read())
    assert len(both["tasks"]) == 4 and len(both["scenarios"]["cards"]) == 3, "Tasks and Scenarios on one page"

print("ok: kanban builds the board from Task files and refuses bad statuses and cycles; draw_view fills and escapes; overview writes every diagram in both languages with Areas state and contracts; catalog lists Areas; tools never installs project tools")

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
    assert local["shop"] == os.path.abspath("/elsewhere/shop") and "api" in local and len(local) == 3, local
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

with tempfile.TemporaryDirectory() as tmp:
    g = os.path.join(tmp, "ws", "exploration", "j", "graph.json")
    jg = lambda *a: run("journey_graph.py", *a)
    def result(name, data):
        path = os.path.join(tmp, name + ".json")
        json.dump(data, open(path, "w"))
        return path
    def edge(label, repo, external=False):
        return {"kind": "http", "label": label, "evidence": "a.ts:1", "to": {"label": label, "repo": repo, "kind": "route", "external": external}}
    r = jg("init", g, "--title", "Buy", "--explanation", "a customer buys", "--label", "POST /cart", "--repo", "shop", "--mode", "scoped", "--max-outside", "1")
    assert r.returncode == 0, r.stderr
    start = r.stdout.strip()
    assert jg("init", g, "--title", "x", "--explanation", "x", "--label", "x", "--repo", "x").returncode != 0, "init must not overwrite"
    graph = json.load(open(g))
    assert graph["scope"] == ["shop"] and graph["nodes"][start]["status"] == "frontier"
    assert [n["id"] for n in json.loads(jg("next", g).stdout)] == [start]
    r = jg("add", g, result("r0", {"node": start, "step": {"actor": "Customer", "text": "adds to cart"}, "edges": [
        edge("GET /price", "shop"), edge("POST /stock", "stock"), edge("Gateway", None, external=True), edge("GET /price", "shop")]}))
    assert r.returncode == 0, r.stderr
    graph = json.load(open(g))
    st = {n["label"]: n["status"] for n in graph["nodes"].values()}
    assert st == {"POST /cart": "visited", "GET /price": "frontier", "POST /stock": "frontier", "Gateway": "external"}, st
    assert len(graph["edges"]) == 3, "the same edge twice is one edge"
    assert jg("add", g, result("again", {"node": start})).returncode != 0, "a visited node cannot be added again"
    level1 = {n["label"]: n["id"] for n in json.loads(jg("next", g).stdout)}
    assert set(level1) == {"GET /price", "POST /stock"}
    jg("add", g, result("r1", {"node": level1["POST /stock"], "edges": [edge("stock.reserved", "stock2")]}))
    jg("add", g, result("r2", {"node": level1["GET /price"], "status": "no-access", "edges": [edge("ignored", "shop")]}))
    graph = json.load(open(g))
    st = {n["label"]: n["status"] for n in graph["nodes"].values()}
    assert st["stock.reserved"] == "out-of-scope" and "ignored" not in st, st
    assert jg("next", g).stdout.strip() == "[]" and "done" in jg("status", g).stdout
    g2 = os.path.join(tmp, "open.json")
    s2 = jg("init", g2, "--title", "T", "--explanation", "e", "--label", "start", "--repo", "a").stdout.strip()
    jg("add", g2, result("o0", {"node": s2, "goal_reached": True, "edges": [edge("after", "b")]}))
    assert {n["label"]: n["status"] for n in json.load(open(g2))["nodes"].values()}["after"] == "after-goal"
    g3 = os.path.join(tmp, "prune", "graph.json")
    s3 = jg("init", g3, "--title", "P", "--explanation", "e", "--label", "start", "--repo", "a").stdout.strip()
    jg("add", g3, result("p0", {"node": s3, "edges": [edge("A", "a"), edge("B", "a")]}))
    ids = {n["label"]: n["id"] for n in json.load(open(g3))["nodes"].values()}
    jg("add", g3, result("p1", {"node": ids["A"], "edges": [edge("C", "a")]}))
    jg("add", g3, result("p2", {"node": ids["B"], "edges": [edge("C", "a")]}))
    ids = {n["label"]: n["id"] for n in json.load(open(g3))["nodes"].values()}
    st3 = lambda: {n["label"]: (n["status"], bool(n.get("cut"))) for n in json.load(open(g3))["nodes"].values()}
    assert jg("prune", g3, ids["A"]).returncode == 0
    assert st3()["C"] == ("frontier", False), "C is still reachable through B"
    jg("prune", g3, ids["B"])
    assert st3()["C"] == ("pruned", True) and st3()["A"] == ("visited", True) and jg("next", g3).stdout.strip() == "[]"
    assert json.loads(jg("add", g3, result("p3", {"node": ids["C"]})).stdout)["status"] == "pruned", "a cut node is ignored by add"
    jg("prune", g3, ids["B"], "--undo")
    assert st3()["C"] == ("frontier", False) and [n["label"] for n in json.loads(jg("next", g3).stdout)] == ["C"]
    assert jg("prune", g3, "nope").returncode != 0
    home = os.path.join(tmp, "home")
    os.makedirs(os.path.join(home, ".config", "devflow"))
    vault = os.path.join(tmp, "vault")
    json.dump({"language": "pt-BR", "vault": vault}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))
    g4 = os.path.join(tmp, "stops", "graph.json")
    s4 = jg("init", g4, "--title", "S", "--explanation", "e", "--label", "start", "--repo", "a", "--until", "invoiced",
            "--max-depth", "2", "--stop-repo", "billing", "--skip-kind", "queue", "--focus", "status", "--target", "price").stdout.strip()
    meta = json.load(open(g4))
    assert meta["stop"] == {"until": "invoiced", "max_depth": 2, "repos": ["billing"], "skip_kinds": ["queue"]} and meta["focus"] == "status" and meta["target"] == "price"
    assert meta["nodes"][s4]["num"] == "N1"
    q = {"kind": "queue", "label": "order.created", "evidence": "a.ts:2", "to": {"label": "order.created", "repo": "a", "kind": "queue"}}
    r = json.loads(jg("add", g4, result("s0", {"node": "N1", "findings": [{"kind": "write", "text": "x", "evidence": "a.ts:1"}],
                                               "edges": [edge("B1", "a"), edge("Bill", "billing"), q]})).stdout)
    assert r["num"] == "N1" and r["new_in_frontier"] == 2
    st4 = lambda: {n["label"]: n["status"] for n in json.load(open(g4))["nodes"].values()}
    assert st4()["order.created"] == "skipped" and json.load(open(g4))["nodes"][s4]["findings"][0]["kind"] == "write"
    num = {n["label"]: n["num"] for n in json.load(open(g4))["nodes"].values()}
    jg("add", g4, result("s1", {"node": num["Bill"], "edges": [edge("after-bill", "billing")]}))
    assert st4()["after-bill"] == "after-goal" and json.load(open(g4))["nodes"][json.loads(jg("next", g4).stdout)[0]["id"]]["label"] == "B1"
    jg("add", g4, result("s2", {"node": num["B1"], "until_met": True, "edges": [edge("after-until", "a")]}))
    assert st4()["after-until"] == "after-goal"
    g5 = os.path.join(tmp, "depth", "graph.json")
    jg("init", g5, "--title", "D", "--explanation", "e", "--label", "l0", "--repo", "a", "--max-depth", "1")
    jg("add", g5, result("d0", {"node": "N1", "edges": [edge("l1", "a")]}))
    jg("add", g5, result("d1", {"node": "N2", "edges": [edge("l2", "a")]}))
    assert {n["label"]: n["status"] for n in json.load(open(g5))["nodes"].values()}["l2"] == "depth-limit"
    assert jg("prune", g5, "N2").returncode == 0 and json.load(open(g5))["pruned"] == [json.load(open(g5))["nodes"]["a-l1"]["id"]]
    g6 = os.path.join(tmp, "compare", "graph.json")
    jg("init", g6, "--title", "C", "--explanation", "e", "--label", "PUT /price", "--repo", "cat", "--flow", "A", "--target", "price")
    assert jg("start", g6, "--flow", "B", "--label", "import", "--repo", "imp", "--kind", "job").returncode == 0
    assert jg("start", g6, "--flow", "B", "--label", "x", "--repo", "imp").returncode != 0, "a flow has one start"
    assert [n["num"] for n in json.loads(jg("next", g6).stdout)] == ["N1", "N2"]
    jg("add", g6, result("c0", {"node": "N1", "edges": [edge("save", "db")]}))
    jg("add", g6, result("c1", {"node": "N2", "edges": [edge("save", "db"), edge("only-b", "imp")]}))
    flows = {n["label"]: n.get("flows") for n in json.load(open(g6))["nodes"].values()}
    assert flows["save"] == ["A", "B"] and flows["only-b"] == ["B"] and flows["PUT /price"] == ["A"], flows
    jg("prune", g6, "N2")
    assert {n["label"]: n["status"] for n in json.load(open(g6))["nodes"].values()}["only-b"] == "pruned"
    assert {n["label"]: n.get("flows") for n in json.load(open(g6))["nodes"].values()}["save"] == ["A"]
    graph = json.load(open(g)); graph["title"] = "Buy </script>"; json.dump(graph, open(g, "w"))
    journey = {"type": "Exploration", "title": "Compra </script>", "start": "s1", "steps": [{"id": "s1", "text": "x", "next": []}]}
    json.dump(journey, open(os.path.join(os.path.dirname(g), "journey.json"), "w"))
    r = run("journey_graph.py", "render", g, os.path.join(tmp, "out", "g.html"), home=home)
    assert r.returncode == 0, r.stderr
    page = open(os.path.join(tmp, "out", "g.html")).read()
    assert page.count("</script>") == page.count("<script"), "an unescaped </script> broke the page"
    data = data_block(page)
    assert data["language"] == "pt-BR" and len(data["graph"]["nodes"]) == 5 and data["journey"] == journey
    assert data["review"] == {} and "served" not in data and "<title>Compra /script</title>" in page
    assert jg("prune", g3, ids["A"], ids["B"], "--exact").returncode == 0 and json.load(open(g3))["pruned"] == sorted([ids["A"], ids["B"]])
    assert st3()["C"] == ("pruned", True)
    assert jg("prune", g3, "--exact").returncode == 0 and json.load(open(g3))["pruned"] == [] and st3()["C"] == ("frontier", False)
    assert jg("link", g3, "https://claude.ai/code/artifact/x").returncode == 0 and json.load(open(g3))["artifact"].endswith("/x")
    upstream = os.path.join(tmp, "remote", "acme")
    os.makedirs(upstream)
    def commit(src, message):
        subprocess.run(["git", "-C", src, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", message], check=True)
    def bare(name):
        src = os.path.join(tmp, "src", name)
        os.makedirs(src)
        subprocess.run(["git", "init", "-q", "-b", "production", src], check=True)
        commit(src, "first")
        subprocess.run(["git", "clone", "-q", "--bare", src, os.path.join(upstream, name + ".git")], check=True)
        return src
    shop_src = bare("shop"); bare("stock")
    code = os.path.join(tmp, "code")
    shop = os.path.join(code, "shop")
    subprocess.run(["git", "clone", "-q", os.path.join(upstream, "shop.git"), shop], check=True)
    subprocess.run(["git", "-C", shop, "remote", "set-url", "origin", "git@github.com:acme/shop.git"], check=True)
    run("projects.py", "--vault", vault, "add", "shop", shop)
    pol = json.loads(jg("policy", "--vault", vault).stdout)
    assert pol["clone"] == "ask" and pol["clone_root"] == code and pol["org"] == "acme" and pol["host"] == "github.com" and pol["branch"] is None, pol
    subprocess.run(["git", "-C", shop, "remote", "set-url", "origin", os.path.join(upstream, "shop.git")], check=True)
    subprocess.run(["git", "-C", shop, "checkout", "-q", "-b", "my-feature"], check=True)
    open(os.path.join(shop, "wip.txt"), "w").write("uncommitted")
    commit(shop_src, "newer")
    subprocess.run(["git", "-C", shop_src, "push", "-q", os.path.join(upstream, "shop.git"), "production"], check=True)
    newest = subprocess.run(["git", "-C", shop_src, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    json.dump({"branch": "production"}, open(os.path.join(vault, "local", "explore.json"), "w"))
    r = jg("checkout", g, "shop", "--vault", vault)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert info["branch"] == "production" and info["commit"] == newest and info["path"].startswith(os.path.join(code, ".devflow-explore")), info
    assert json.load(open(g))["repos"]["shop"] == info
    assert subprocess.run(["git", "-C", shop, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip() == "my-feature"
    assert open(os.path.join(shop, "wip.txt")).read() == "uncommitted", "the user's work must stay"
    assert json.loads(jg("checkout", g, "shop", "--vault", vault).stdout) == info, "the same exploration reuses its worktree"
    assert jg("checkout", g3, "shop", "--vault", vault).returncode == 0
    assert json.load(open(g3))["repos"]["shop"]["path"] != info["path"], "two explorations never share a worktree"
    assert jg("checkout", g, "nope", "--vault", vault).returncode == 1
    json.dump({"branch": "missing"}, open(os.path.join(vault, "local", "explore.json"), "w"))
    assert jg("checkout", os.path.join(tmp, "open.json"), "shop", "--vault", vault).returncode == 3
    json.dump({}, open(os.path.join(vault, "local", "explore.json"), "w"))
    assert jg("cleanup", g).returncode == 0
    assert not os.path.exists(info["path"]) and os.path.isdir(json.load(open(g3))["repos"]["shop"]["path"])
    assert info["path"] not in subprocess.run(["git", "-C", shop, "worktree", "list"], capture_output=True, text=True).stdout
    url = "file://" + os.path.join(upstream, "stock.git")
    procs = [subprocess.Popen([sys.executable, os.path.join(HERE, "journey_graph.py"), "clone", "stock", "--url", url, "--vault", vault],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    outs = [p.communicate(timeout=60) for p in procs]
    assert all(p.returncode == 0 for p in procs), outs
    assert {o[0].strip() for o in outs} == {os.path.join(code, "stock")}, outs
    assert sorted(n for n in os.listdir(code) if not n.startswith(".")) == ["shop", "stock"], os.listdir(code)
    assert json.load(open(os.path.join(vault, "local", "projects.json")))["stock"].endswith("stock")
    assert jg("clone", "ghost", "--url", "file://" + os.path.join(upstream, "ghost.git"), "--vault", vault).returncode == 3
    assert not any(n.startswith("ghost") for n in os.listdir(code)), "a failed clone leaves nothing behind"
    json.dump({"clone": "never"}, open(os.path.join(vault, "local", "explore.json"), "w"))
    assert jg("clone", "other", "--url", url, "--vault", vault).returncode not in (0, 3)
    json.dump({"clone": "sometimes"}, open(os.path.join(vault, "local", "explore.json"), "w"))
    assert jg("policy", "--vault", vault).returncode != 0
print("ok journey_graph: stop rules, dedupe, prune and undo, render, exact cuts, link, numbers, stop conditions, findings, compared flows, policy, checkout on the latest commit without touching the clone, cleanup, concurrent clone, no access, never")
