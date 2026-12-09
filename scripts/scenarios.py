#!/usr/bin/env python3
import argparse
import contextlib
import copy
import datetime
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import review_watch
import tasks as t

USAGE = ("devflow scenarios <command> --workspace <folder or id>: the single writer of the test scenarios registry "
         "<workspace>/scenarios/scenarios.json (contract: references/scenarios.md). Text goes as JSON on stdin with "
         "--input -, never in arguments. A refused command writes nothing and lists every error. "
         "`<command> --help` shows the input of each. Standard library only.")
STATUSES = ["draft", "to-review", "ready", "running", "waiting-user", "passed", "passed-with-remark", "failed", "recorded"]
KINDS = ("happy", "error", "regression", "observe")
EVIDENCE = ("screen", "network", "db", "log", "file", "page-text")
TOOL_KINDS = ("db", "cloud", "log", "screen")
CLASSES = ("testable", "rule", "context", "out-of-scope")
RESULTS = ("passed", "passed-with-remark", "inconclusive", "failed", "invalid", "recorded")
WORST = ("failed", "invalid", "inconclusive", "passed-with-remark", "passed")
PRODUCERS = {"screen": ("screen",), "network": ("screen",), "page-text": ("screen",), "db": ("db",),
             "log": ("log", "cloud"), "file": None}
VERDICTS = ("keep", "rewrite", "discard", "question")
ORIGINS = ("decided", "fact", "new-question")
FIELDS = ("group", "title", "purpose", "kind", "items", "precondition", "steps", "expected", "queries", "effect", "depends_on", "leaves")
MAX_PASSES, MAX_INCONCLUSIVE, LOCK_WAIT, LOCK_STALE, TIMEOUT, OUTPUT_LIMIT = 3, 3, 10.0, 30.0, 120, 20000
SQL_OK = ("select", "show", "explain", "describe", "desc")
WRITE_VERB = re.compile(r"\b(insert\w*|update\w*|delete\w*|drop\w*|remove\w*|replace\w*|truncate|alter|create|rename|"
                        r"upsert|bulkwrite|findandmodify|findoneandupdate|findoneandreplace|findoneanddelete|"
                        r"set|del|flushall|flushdb|rm)\b", re.I)
NAMES = {"page": {"en": "scenarios.md", "pt-BR": "cenarios.md"}, "report": {"en": "report.md", "pt-BR": "relatorio.md"}}
LABELS = {
    "en": {"title": "Test scenarios", "report": "Test report", "status": "Status", "group": "Group", "kind": "Kind",
           "items": "Items", "pre": "Precondition", "steps": "Steps", "expected": "Expected", "queries": "Queries",
           "depends": "Depends on", "effect": "Changes data", "counts": "Scenarios per status", "failed": "Failed",
           "remarks": "Passed with remark", "observed": "Observations to decide", "notes": "Notes",
           "untestable": "Untestable", "waited": "Waited for the user", "pending": "Still pending", "none": "none",
           "flags": "Flags", "evidence": "evidence", "observed_is": "observed", "expected_is": "expected",
           "version": "version", "goal": "Goal", "validates": "Validates"},
    "pt-BR": {"title": "Cenários de teste", "report": "Relatório de testes", "status": "Status", "group": "Grupo",
              "kind": "Tipo", "items": "Itens", "pre": "Pré-condição", "steps": "Passos", "expected": "Esperado",
              "queries": "Consultas", "depends": "Depende de", "effect": "Altera dados", "counts": "Cenários por status",
              "failed": "Reprovados", "remarks": "Aprovados com ressalva", "observed": "Observações para decidir",
              "notes": "Notas", "untestable": "Não testáveis", "waited": "Esperou o usuário", "pending": "Ainda pendente",
              "none": "nenhum", "flags": "Marcas", "evidence": "evidência", "observed_is": "observado",
              "expected_is": "esperado", "version": "versão", "goal": "Objetivo", "validates": "Valida"},
}
WORDS = {
    "en": {s: s for s in STATUSES + ["stale", "previous-version"]},
    "pt-BR": {"draft": "rascunho", "to-review": "para revisar", "ready": "pronto", "running": "em execução",
              "waiting-user": "aguardando o usuário", "passed": "aprovado", "passed-with-remark": "aprovado com ressalva",
              "failed": "reprovado", "recorded": "registrado", "stale": "desatualizado", "previous-version": "versão anterior"},
}


def fail(message):
    sys.exit(f"scenarios: {message}")


def refuse(errors):
    sys.exit("scenarios: refused, nothing written:\n" + "\n".join(f"  - {e}" for e in errors))


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def config():
    try:
        with open(os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json"), encoding="utf-8") as h:
            data = json.load(h)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def language():
    return "pt-BR" if str(config().get("language", "en")).lower().startswith("pt") else "en"


def workspace_path(value):
    if value and os.path.isdir(value):
        return os.path.abspath(value)
    vault = config().get("vault")
    if value and vault and os.path.isdir(os.path.join(vault, "issues", value)):
        return os.path.join(vault, "issues", value)
    fail(f"workspace not found: {value}")


def folder_of(ws):
    return os.path.join(ws, "scenarios")


def find(workspace):
    path = os.path.join(workspace, "scenarios", "scenarios.json")
    try:
        return path if load(path).get("type") == "Scenarios" else None
    except (OSError, ValueError):
        return None


def load(path):
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def read_input(path):
    if not path:
        fail("this command needs --input <json file> (or --input - to read stdin)")
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8-sig").read()
        return json.loads(text.lstrip("﻿"))
    except OSError as error:
        fail(f"cannot read {path}: {error}")
    except ValueError as error:
        fail(f"invalid JSON in {'stdin' if path == '-' else path}: {error}")


def empty():
    return {"type": "Scenarios", "version": 1, "collections": [], "items": [], "rules": [], "tools": [], "scenarios": [],
            "untestable": [], "questions": [], "authorization": None, "notes": [], "findings": [], "gaps": [],
            "passes": {}, "facts_for": [], "discarded": []}


def normalise(reg):
    for key, value in empty().items():
        reg.setdefault(key, value)
    return reg


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(path + ".tmp", path)


@contextlib.contextmanager
def writing(ws, create=False):
    path = os.path.join(folder_of(ws), "scenarios.json")
    if not os.path.exists(path) and not create:
        fail("no scenarios registry here: run `open` first")
    os.makedirs(folder_of(ws), exist_ok=True)
    lock, deadline = path + ".lock", time.time() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) > LOCK_STALE:
                    os.remove(lock)
                    continue
            except OSError:
                continue
            if time.time() > deadline:
                fail(f"the registry is busy: another command holds {lock}")
            time.sleep(0.02)
    try:
        reg = normalise(load(path)) if os.path.exists(path) else empty()
        yield reg
        write_text(path, json.dumps(reg, ensure_ascii=False, indent=2) + "\n")
        write_text(os.path.join(folder_of(ws), NAMES["page"][language()]), page(reg))
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def reading(ws):
    path = find(ws)
    if not path:
        fail("no scenarios registry here: run `open` first")
    return normalise(load(path))


def next_id(entries, prefix):
    used = [int(m.group(1)) for e in entries for m in [re.fullmatch(prefix + r"(\d+)", str(e.get("id", "")))] if m]
    return f"{prefix}{max(used, default=0) + 1}"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def by_id(entries, key):
    return next((e for e in entries if e.get("id") == key), None)


def last_result(scenario):
    rounds = scenario.get("rounds") or []
    verdict = rounds[-1].get("verdict") if rounds else None
    return verdict.get("result") if verdict else None


def live_rounds(scenario):
    return scenario["rounds"][scenario.get("base", 0):]


def streak(scenario):
    count = 0
    for r in reversed(scenario["rounds"][max(scenario.get("base", 0), scenario.get("reset", 0)):]):
        if (r.get("verdict") or {}).get("result") != "inconclusive":
            break
        count += 1
    return count


def open_questions(reg, scenario):
    return [q for q in reg.get("questions", []) if q.get("scenario") == scenario["id"] and q.get("answer") is None]


def challenged(reg, scenario):
    last = scenario["challenge"][-1] if scenario["challenge"] else None
    return bool(last) and last["verdict"] in ("keep", "question", "rewrite") and not open_questions(reg, scenario)


def status(reg, scenario):
    review = scenario["review"]["status"]
    if review != "approved":
        return "to-review" if review == "pending" and challenged(reg, scenario) else "draft"
    rounds = live_rounds(scenario)
    if not rounds:
        return "ready"
    last = rounds[-1]
    if last.get("waiting"):
        return "waiting-user"
    verdict = last.get("verdict")
    if not verdict:
        return "running"
    result = verdict["result"]
    if result == "inconclusive":
        return "waiting-user" if streak(scenario) >= MAX_INCONCLUSIVE else "running"
    return "draft" if result == "invalid" else result


def flags(reg, scenario):
    found = ["stale"] if scenario.get("stale") else []
    auth = reg.get("authorization")
    rounds = live_rounds(scenario)
    if auth and rounds and status(reg, scenario) in ("passed", "passed-with-remark") and rounds[-1].get("version") != auth["version"]:
        found.append("previous-version")
    return found


def open_round(scenario):
    last = scenario["rounds"][-1] if scenario["rounds"] else None
    return last if last and not last.get("verdict") else None


def readonly_errors(command):
    try:
        words = shlex.split(command)
    except ValueError:
        return ["cannot parse the command"]
    sql = None
    for at, word in enumerate(words):
        if word in ("-e", "--execute") and at + 1 < len(words):
            sql = words[at + 1]
        elif word.startswith("--execute="):
            sql = word[len("--execute="):]
    if sql is None:
        verb = WRITE_VERB.search(command)
        return [f"not read-only: '{verb.group(0)}'"] if verb else []
    errors = []
    for statement in [s.strip() for s in sql.split(";") if s.strip()]:
        first = statement.split(None, 1)[0].lower()
        if first not in SQL_OK:
            errors.append(f"not read-only: SQL starts with '{first}'")
        elif first == "select" and not re.search(r"\blimit\s+\d+", statement, re.I):
            errors.append("a SELECT needs a LIMIT")
    return errors


def purpose_view(sc):
    p = sc.get("purpose")
    if not isinstance(p, dict) or not isinstance(p.get("goal"), str):
        return None
    points = [(v.get("text", ""), list(v.get("expected") or [])) for v in p.get("validates") or [] if isinstance(v, dict)]
    return p["goal"], points


def purpose_errors(purpose, expected):
    if not isinstance(purpose, dict):
        return ["purpose must be {goal, validates: [{text, expected}]}"]
    errors = []
    if not isinstance(purpose.get("goal"), str) or not purpose["goal"].strip():
        errors.append("purpose: the goal is required (one sentence)")
    known = {e.get("id") for e in expected if isinstance(e, dict)} if isinstance(expected, list) else set()
    validates, cited = purpose.get("validates"), set()
    if not isinstance(validates, list) or not validates:
        errors.append("purpose: validates needs at least one point")
        return errors
    for n, v in enumerate(validates, 1):
        if not isinstance(v, dict) or not isinstance(v.get("text"), str) or not v["text"].strip():
            errors.append(f"purpose: point {n} has no text")
            continue
        ids = v.get("expected")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
            errors.append(f"purpose: point {n} cites no expected results")
            continue
        for i in ids:
            if i not in known:
                errors.append(f"purpose: point {n} cites unknown expected {i}")
        cited.update(ids)
    for eid in sorted(i for i in known if i and i not in cited):
        errors.append(f"purpose: expected {eid} is not cited by any point")
    return errors


def check_scenario(reg, sc, where, classes=True, need_purpose=False):
    errors = []
    items = {i["id"] for i in reg["items"]}
    untestable = {i["id"]: i["class"] for i in reg["items"] if i["class"] != "testable"}
    tools = {x["id"]: x for x in reg["tools"]}
    ids = {s["id"] for s in reg["scenarios"]}

    def need(ok, message):
        if not ok:
            errors.append(f"{where}: {message}")

    need(isinstance(sc.get("group"), str) and sc["group"], "group is required")
    need(isinstance(sc.get("title"), str) and sc["title"].strip(), "title is required")
    need(sc.get("kind") in KINDS, f"kind must be one of {', '.join(KINDS)}")
    need(isinstance(sc.get("items"), list) and sc["items"], "no items: a scenario comes from items")
    for item in sc.get("items") or []:
        need(item in items, f"unknown item {item}")
        need(not classes or item not in untestable, f"item {item} is not testable (class {untestable.get(item) or 'unclassified'})")
    need(isinstance(sc.get("steps"), list) and sc["steps"] and all(isinstance(s, str) and s.strip() for s in sc["steps"]), "no steps")
    expected = sc.get("expected")
    need(isinstance(expected, list) and expected, "no expected results")
    seen, kinds = set(), set()
    for e in expected if isinstance(expected, list) else []:
        eid = e.get("id") if isinstance(e, dict) else None
        need(eid and eid not in seen, f"expected needs a unique id ({eid})")
        seen.add(eid)
        need(isinstance(e, dict) and isinstance(e.get("text"), str) and e["text"].strip(), f"expected {eid} has no text")
        kind_list = e.get("evidence") if isinstance(e, dict) else None
        need(isinstance(kind_list, list) and kind_list, f"expected {eid} has no evidence kinds")
        for kind in kind_list or []:
            need(kind in EVIDENCE, f"expected {eid}: unknown evidence kind {kind}")
            kinds.add(kind)
    queries = sc.get("queries") or []
    qids = set()
    for q in queries:
        qid = q.get("id")
        need(qid and qid not in qids, f"query needs a unique id ({qid})")
        qids.add(qid)
        need(q.get("tool") in tools, f"query {qid}: unknown tool {q.get('tool')}")
        need(isinstance(q.get("command"), str) and q["command"].strip(), f"query {qid} has no command")
        wait = q.get("wait") or {}
        need(all(isinstance(wait.get(k, 0), int) and wait.get(k, 0) >= 0 for k in ("seconds", "retries")),
             f"query {qid}: wait.seconds and wait.retries are whole numbers")
        for problem in readonly_errors(q["command"]) if isinstance(q.get("command"), str) else []:
            need(False, f"query {qid}: {problem}")
    for qid in (sc.get("precondition") or {}).get("queries", []):
        need(qid in qids, f"precondition: unknown query {qid}")
    for kind in kinds:
        needed = PRODUCERS.get(kind)
        if needed:
            need(any(x["kind"] in needed for x in tools.values()), f"evidence {kind}: no tool of the sheet can produce it")
        if kind == "db":
            need(any(tools.get(q.get("tool"), {}).get("kind") == "db" for q in queries), "evidence db: no db query")
    for dep in sc.get("depends_on") or []:
        need(dep in ids and dep != sc.get("id"), f"unknown dependency {dep}")
    if sc.get("purpose") is not None:
        for problem in purpose_errors(sc["purpose"], expected):
            need(False, problem)
    else:
        need(not need_purpose, "purpose is required (goal and validates)")
    return errors


def cycles(scenarios):
    graph = {s["id"]: s["depends_on"] for s in scenarios}
    state = {}

    def visit(node, path):
        if state.get(node) == 1:
            return path[path.index(node):] + [node]
        if state.get(node) == 2 or node not in graph:
            return None
        state[node] = 1
        for dep in graph[node]:
            found = visit(dep, path + [node])
            if found:
                return found
        state[node] = 2
        return None

    for node in graph:
        found = visit(node, [])
        if found:
            return [f"dependency cycle: {' -> '.join(found)}"]
    return []


def definition(sc):
    full = {k: copy.deepcopy(sc.get(k)) for k in FIELDS}
    full["precondition"] = {"text": (sc.get("precondition") or {}).get("text", ""),
                            "queries": list((sc.get("precondition") or {}).get("queries", []))}
    full["queries"] = [{**q, "wait": {"seconds": (q.get("wait") or {}).get("seconds", 0),
                                      "retries": (q.get("wait") or {}).get("retries", 0)}} for q in sc.get("queries") or []]
    full["effect"] = bool(sc.get("effect"))
    full["depends_on"] = list(sc.get("depends_on") or [])
    full["leaves"] = sc.get("leaves") or ""
    return full


def new_scenario(sc):
    return {"id": sc["id"], **definition(sc), "challenge": [], "review": {"status": "pending", "at": None, "note": ""},
            "stale": False, "history": [], "rounds": []}


def split_text(text):
    out, para = [], []

    def flush():
        if para:
            out.append(" ".join(para))
            para.clear()

    for line in re.sub(r"<!--.*?-->", "", (text or "").replace("\r\n", "\n"), flags=re.S).split("\n"):
        s = line.strip()
        bullet = re.match(r"([-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.*)", s)
        if not s or s.startswith("#") or re.fullmatch(r"[-|: ]+", s):
            flush()
        elif bullet:
            flush()
            out.append(bullet.group(2))
        else:
            para.append(s)
    flush()
    return [x for x in out if x]


def task_headings(index):
    return {t.headings(t.template(lang, "task")[1])[index] for lang in ("en", "pt-BR")}


def collect(ws, issue_file):
    found = []
    if issue_file:
        data = read_input(issue_file)
        found.append(("jira:title", data.get("title", "")))
        found += [("jira:description", x) for x in split_text(data.get("description", ""))]
        found += [(f"jira:comment:{n}", c.get("body", "")) for n, c in enumerate(data.get("comments", []), 1)]
        for link in data.get("links", []):
            found += [(f"jira:link:{link.get('key')}", x) for x in [link.get("title", "")] + split_text(link.get("description", ""))]
    crit_names, dec_names = task_headings(4), task_headings(5)
    for root, dirs, files in os.walk(ws):
        depth = os.path.relpath(root, ws).count(os.sep) + (0 if root == ws else 1)
        dirs[:] = sorted(d for d in dirs if d != "scenarios" and not d.startswith(("evidence", ".")) and depth < 2)
        for name in sorted(n for n in files if n.endswith(".md")):
            try:
                lines, body = t.split(t.read(os.path.join(root, name)))
            except (OSError, UnicodeDecodeError):
                continue
            kind = t.field(lines, "type")
            if kind == "Issue":
                found += [("issue", x) for x in split_text(body)]
            elif kind == "InvariantsPack":
                found += [(f"invariants:{re.sub(r'[^a-z0-9]+', '-', x.lower())[:60].strip('-')}", x) for x in split_text(body)]
            elif kind == "Task" and t.TASK_FILE.match(name):
                body_lines = body.split("\n")
                number = int(t.TASK_FILE.match(name).group(1))
                if number != 1:
                    for heading in crit_names:
                        if t.section_range(body_lines, heading):
                            ticks = [i for i, _ in t.criteria_lines(body, heading)]
                            found += [(f"task:{name}:criterion:{n}", re.sub(r"^- \[.\] ", "", body_lines[i]).strip())
                                      for n, i in enumerate(ticks, 1)]
                for heading in dec_names:
                    rng = t.section_range(body_lines, heading)
                    if rng:
                        chunks = re.split(r"(?m)^## ", "\n".join(body_lines[rng[0]:rng[1]]))[1:]
                        found += [("planning" if number == 1 else f"task:{name}:decision:{n}", c)
                                  for n, c in enumerate(chunks, 1)]
            elif kind == "Review" and os.path.exists(os.path.join(root, "review.json")):
                try:
                    points = load(os.path.join(root, "review.json")).get("points", [])
                except (OSError, ValueError):
                    points = []
                folder = os.path.basename(root)
                found += [(f"review:{folder}:{p.get('id')}", p.get("title", "")) for p in points if p.get("title")]
    return [(s, " ".join(x.split())) for s, x in found if x and x.strip()]


def cmd_open(args, ws):
    collected = collect(ws, args.issue_file)
    with writing(ws, create=True) as reg:
        counts = {"new": 0, "changed": 0, "removed": 0}
        live = [i for i in reg["items"] if i["state"] != "removed"]
        sources = list(dict.fromkeys(s for s, _ in collected))
        for source in dict.fromkeys(sources + [i["source"] for i in live]):
            fresh = [x for s, x in collected if s == source]
            gone = []
            for item in (i for i in live if i["source"] == source and not i.get("split_from")):
                same = next((x for x in fresh if digest(x) == item["hash"]), None)
                if same is not None:
                    fresh.remove(same)
                else:
                    gone.append(item)
            for item in gone:
                if fresh:
                    item.update(text=fresh.pop(0), state="changed", reason="")
                    item["class"], item["hash"] = None, digest(item["text"])
                    counts["changed"] += 1
                else:
                    item["state"] = "removed"
                    counts["removed"] += 1
                for child in reg["items"]:
                    if child.get("split_from") == item["id"]:
                        child["state"] = "removed"
            for text in fresh:
                reg["items"].append({"id": next_id(reg["items"], "i"), "source": source, "text": text, "hash": digest(text),
                                     "class": None, "reason": "", "state": "current", "split_from": None})
                counts["new"] += 1
        changed = {i["id"] for i in reg["items"] if i["state"] in ("changed", "removed")}
        for sc in reg["scenarios"]:
            if changed.intersection(sc["items"]):
                sc["stale"] = True
        reg["collections"].append({"at": now(), "sources": sorted(set(sources)), **counts})
        for i in reg["items"]:
            if i["state"] != "split":
                print(f"{i['id']} [{i['source']}] {i['state']}/{i['class'] or '-'}: {i['text']}")
        print(f"open: {counts['new']} new, {counts['changed']} changed, {counts['removed']} removed")


def cmd_classify(args, ws):
    data = read_input(args.input)
    data = data if isinstance(data, list) else [data]
    with writing(ws) as reg:
        errors = []
        for n, entry in enumerate(data, 1):
            ok = isinstance(entry, dict) and by_id(reg["items"], entry.get("item"))
            where = f"entry {n}"
            if not ok:
                errors.append(f"{where}: unknown item")
                continue
            if entry.get("class") not in CLASSES:
                errors.append(f"{where}: class must be one of {', '.join(CLASSES)}")
            elif entry["class"] in ("context", "out-of-scope") and not str(entry.get("reason", "")).strip():
                errors.append(f"{where}: a reason is required for class {entry['class']}")
            if entry.get("split") is not None and (not isinstance(entry["split"], list) or len(entry["split"]) < 2
                                                   or not all(isinstance(x, str) and x.strip() for x in entry["split"])):
                errors.append(f"{where}: split needs at least two texts")
        if errors:
            refuse(errors)
        for entry in data:
            item = by_id(reg["items"], entry["item"])
            item["reason"], item["state"] = entry.get("reason", ""), "current"
            targets = [item]
            if entry.get("split"):
                item["class"], item["state"] = None, "split"
                targets = []
                for text in entry["split"]:
                    targets.append({"id": next_id(reg["items"], "i"), "source": item["source"], "text": text.strip(),
                                    "hash": digest(text.strip()), "class": None, "reason": "", "state": "current",
                                    "split_from": item["id"]})
                    reg["items"].append(targets[-1])
            for target in targets:
                target["class"], target["reason"] = entry["class"], entry.get("reason", "")
                if entry["class"] == "rule" and not any(r["item"] == target["id"] for r in reg["rules"]):
                    reg["rules"].append({"id": next_id(reg["rules"], "r"), "text": target["text"], "item": target["id"],
                                         "origin": "item"})
        print(f"classify: {len(data)} classified")


def cmd_record(args, ws):
    data = read_input(args.input)
    if not isinstance(data, dict):
        fail("the input must be an object {scenarios, rules, tools, untestable}")
    with writing(ws) as reg:
        errors = []
        for n, x in enumerate(data.get("tools") or [], 1):
            if not isinstance(x, dict) or not x.get("id") or x.get("kind") not in TOOL_KINDS or not str(x.get("command", "")).strip():
                errors.append(f"tool {n}: id, kind ({', '.join(TOOL_KINDS)}) and command are required")
                continue
            old = by_id(reg["tools"], x["id"])
            tool = {"id": x["id"], "kind": x["kind"], "command": x["command"], "probe": x.get("probe"), "check": None}
            if old:
                if (old["command"], old.get("probe")) == (tool["command"], tool["probe"]):
                    tool["check"] = old.get("check")
                reg["tools"].remove(old)
            reg["tools"].append(tool)
        for n, x in enumerate(data.get("rules") or [], 1):
            if not isinstance(x, dict) or not str(x.get("text", "")).strip():
                errors.append(f"rule {n}: text is required")
                continue
            rule = {"id": x.get("id") or next_id(reg["rules"], "r"), "text": x["text"], "item": x.get("item"),
                    "origin": x.get("origin", "decided")}
            reg["rules"] = [r for r in reg["rules"] if r["id"] != rule["id"]] + [rule]
        known = {i["id"] for i in reg["items"]}
        for n, x in enumerate(data.get("untestable") or [], 1):
            if not isinstance(x, dict) or not x.get("items") or not str(x.get("reason", "")).strip() or not set(x["items"]) <= known:
                errors.append(f"untestable {n}: known items and a reason are required")
            else:
                reg["untestable"].append({"items": x["items"], "reason": x["reason"]})
        incoming = {}
        for n, x in enumerate(data.get("scenarios") or [], 1):
            if not isinstance(x, dict) or not x.get("id"):
                errors.append(f"scenario {n}: id is required")
                continue
            incoming[x["id"]] = x
        touched, filled = set(), []
        for sid, sc in incoming.items():
            old = by_id(reg["scenarios"], sid)
            fresh = new_scenario(sc)
            if old:
                same = definition(old) == definition(sc)
                if not same and old.get("purpose") is None and sc.get("purpose") is not None \
                        and {**definition(old), "purpose": definition(sc)["purpose"]} == definition(sc):
                    old["purpose"] = definition(sc)["purpose"]
                    filled.append(sid)
                    continue
                if old["rounds"] and not sc.get("revise") and not same:
                    errors.append(f"{sid}: already has rounds; send \"revise\": true to change it")
                    continue
                if same:
                    continue
                fresh["rounds"], fresh["history"] = old["rounds"], old["history"]
                if old["rounds"]:
                    fresh["history"] = old["history"] + [{"at": now(), **definition(old)}]
                    fresh["base"] = fresh["reset"] = len(old["rounds"])
                reg["scenarios"][reg["scenarios"].index(old)] = fresh
            else:
                reg["scenarios"].append(fresh)
            touched.add(sid)
            reg["passes"].pop(sc.get("group"), None)
        for sc in reg["scenarios"]:
            if sc["id"] in incoming:
                errors += check_scenario(reg, sc, sc["id"], need_purpose=sc["id"] in touched)
        errors += cycles(reg["scenarios"])
        if errors:
            refuse(errors)
        fills = f" ({len(filled)} purposes filled)" if filled else ""
        print(f"record: {len(incoming)} scenarios{fills}, {len(data.get('tools') or [])} tools, {len(data.get('rules') or [])} rules")


def tool_state(tool):
    check = tool.get("check")
    return "unchecked" if not check else "ok" if check["ok"] else "failed"


def tool_needed(reg, sc, tool):
    if any(q["tool"] == tool["id"] for q in sc["queries"]):
        return True
    kinds = {k for e in sc["expected"] for k in e["evidence"]}
    return any(PRODUCERS.get(k) and tool["kind"] in PRODUCERS[k] for k in kinds)


def tools_sheet(reg):
    lines = ["| tool | kind | command | probe | state | scenarios |", "| :-- | :-- | :-- | :-- | :-- | :-- |"]
    for x in reg["tools"]:
        users = [s["id"] for s in reg["scenarios"] if tool_needed(reg, s, x)]
        probe = f"`{x['probe']}`" if x.get("probe") else ""
        lines.append(f"| {x['id']} | {x['kind']} | `{x['command']}` | {probe} | {tool_state(x)} | {', '.join(users)} |")
    return lines


def describe(reg, sc):
    lines = [f"## {sc['id']} {sc['title']} ({sc['kind']}, group {sc['group']})", ""]
    view = purpose_view(sc)
    if view:
        lines += [f"Goal: {view[0]}", "Validates:"] + [f"- {text} ({', '.join(ids)})" for text, ids in view[1]] + [""]
    texts = {i["id"]: i["text"] for i in reg["items"]}
    lines += ["Items:"] + [f"- {i}: {texts.get(i, '')}" for i in sc["items"]]
    lines += ["", f"Precondition: {sc['precondition']['text']}", "", "Steps:"] + [f"{n}. {s}" for n, s in enumerate(sc["steps"], 1)]
    lines += ["", "Expected:"] + [f"- {e['id']}: {e['text']} (evidence: {', '.join(e['evidence'])})" for e in sc["expected"]]
    lines += ["", "Queries:"] + [f"- {q['id']} ({q['tool']}): `{q['command']}`" for q in sc["queries"]]
    return lines + [""]


def rules_lines(reg):
    return [f"- {r['id']}: {r['text']}" for r in reg["rules"] if r.get("accepted", True)] or ["- none"]


def write_brief(ws, name, lines):
    folder = os.path.join(folder_of(ws), "briefs")
    stem, n = os.path.splitext(name)[0], 1
    while os.path.exists(os.path.join(folder, f"{stem}-{n}.md")):
        n += 1
    path = os.path.abspath(os.path.join(folder, f"{stem}-{n}.md"))
    write_text(path, "\n".join(lines) + "\n")
    return path


def run_command(command):
    started = time.time()
    try:
        done = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=TIMEOUT)
        return done.returncode, (done.stdout + (("\n" + done.stderr) if done.stderr.strip() else ""))[:OUTPUT_LIMIT], time.time() - started
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {TIMEOUT}s", time.time() - started


def run_query(command):
    code, output, seconds = run_command(command)
    return {"command": command, "output": output, "exit": code, "at": now(), "seconds": round(seconds, 2)}


def get_scenario(reg, sid):
    sc = by_id(reg["scenarios"], sid)
    if not sc:
        fail(f"unknown scenario {sid}")
    return sc


def evidence_dir(ws, sc, rnd):
    return os.path.abspath(os.path.join(folder_of(ws), "evidence", sc["id"], f"r{rnd['n']}"))


def missing_evidence(sc, rnd):
    errors = []
    ran = rnd.get("queries") or {}
    queried = bool(sc.get("queries")) and all("after" in (ran.get(q["id"]) or {}) for q in sc["queries"])
    for e in sc["expected"]:
        for kind in e["evidence"]:
            if kind == "db" and queried:
                continue
            if not any(x["kind"] == kind and (not x["expected"] or e["id"] in x["expected"]) for x in rnd["evidence"]):
                errors.append(f"{sc['id']} {e['id']}: collect {kind} evidence before the judge")
    return errors


def evidence_problems(ws, sc, rnd):
    errors, folder = [], evidence_dir(ws, sc, rnd)
    for e in rnd["evidence"]:
        path = os.path.join(folder, e["name"])
        if not os.path.isfile(path):
            errors.append(f"evidence {e['name']} is missing from {folder}")
        elif hashlib.sha256(open(path, "rb").read()).hexdigest() != e["sha256"]:
            errors.append(f"evidence {e['name']}: sha256 does not match the file")
    return errors


def cmd_brief(args, ws):
    if args.challenger == bool(args.judge):
        fail("use exactly one of --challenger --group <G>, or --judge <ID>")
    cmd = f"devflow scenarios {{}} --workspace {ws}"
    with writing(ws) as reg:
        if args.challenger:
            if not args.group:
                fail("--challenger needs --group <G>")
            group = [s for s in reg["scenarios"] if s["group"] == args.group]
            if not group:
                fail(f"no scenario in group {args.group}")
            loose = [i for i in reg["items"] if i["state"] in ("current", "changed") and not i["class"]]
            if loose:
                refuse([f"classify item {i['id']} before the challenger: {i['text'][:80]}" for i in loose])
            lines = [f"# Challenger brief, group {args.group}", "",
                     "You are the scenario-challenger. Judge each scenario of the group by the rules of your agent file: "
                     "purpose, faithful, can fail, observable, executable, gaps. Read nothing else of the workspace.", "", "## Items"]
            lines += [f"- {i['id']} [{i['source']}] ({i['class']}): {i['text']}"
                      for i in reg["items"] if i["state"] in ("current", "changed")]
            lines += ["", "## Scenarios", ""] + [x for s in group for x in describe(reg, s)]
            lines += ["## Rules of judgement"] + rules_lines(reg) + ["", "## Tools sheet"] + tools_sheet(reg)
            lines += ["", "## How to answer", "", "Run: " + cmd.format("challenge") + " --input -  with JSON on stdin:",
                      '{"verdicts": [{"scenario": "CN-01", "verdict": "keep|rewrite|discard|question", '
                      '"origin": "decided|fact|new-question", "basis": "...", "replace": {}, "question": "..."}], '
                      '"gaps": [{"items": ["i1"], "text": "..."}]}']
            path = write_brief(ws, f"challenger-{args.group}.md", lines)
        else:
            sc = get_scenario(reg, args.judge)
            rnd = open_round(sc)
            if not rnd:
                fail(f"{sc['id']} has no open round")
            if rnd.get("waiting"):
                fail(f"{sc['id']} waits for the user: resume it first")
            problems = missing_evidence(sc, rnd) + evidence_problems(ws, sc, rnd)
            if problems:
                refuse(problems)
            for qid, run in rnd["queries"].items():
                run["judge"] = run_query(by_id(sc["queries"], qid)["command"])
            previous = [r for r in sc["rounds"][:-1] if r.get("verdict")][-1:]
            absent = [m for r in previous for i in r["verdict"]["items"] for m in i.get("missing", [])]
            facts = [f for f in reg["facts_for"] if f["scenario"] == sc["id"]]
            rnd["received"] = [f["text"] for f in facts]
            lines = [f"# Judge brief, {sc['id']} round {rnd['n']}", "",
                     "You are the scenario-judge. Read this brief and nothing else of the workspace. Judge each expected "
                     "item from the evidence and the queries run now, never from the executor's claims.", ""]
            lines += describe(reg, sc) + ["## Rules of judgement"] + rules_lines(reg)
            lines += ["", "## Facts of the round", json.dumps(rnd["facts"], ensure_ascii=False), "", "## Evidence"]
            folder = evidence_dir(ws, sc, rnd)
            lines += [f"- {e['name']} ({e['kind']}, sha256 {e['sha256'][:12]}) for {', '.join(e['expected']) or 'all'}: "
                      f"{os.path.join(folder, e['name'])}" for e in rnd["evidence"]]
            lines += ["", "## Claims of the executor (claims, not proof)"] + [f"- {c}" for c in rnd["claims"]]
            lines += ["", "## Deviations from the steps"] + [f"- step {d.get('step')}: {d.get('did')} ({d.get('why')})"
                                                              for d in rnd["deviations"]]
            lines += ["", "## Queries (before, after, now)"]
            for qid, run in rnd["queries"].items():
                lines += [f"### {qid}: `{run['judge']['command']}`"]
                for label in ("before", "after", "judge"):
                    if run.get(label):
                        lines += [f"{label} (exit {run[label]['exit']}):", "```", run[label]["output"].rstrip(), "```"]
                if run.get("diff") is not None:
                    lines += ["difference before/after:", "```", "\n".join(run["diff"]), "```"]
            lines += ["", "## Tools sheet"] + tools_sheet(reg)
            if absent:
                lines += ["", "## Missing in the earlier round"] + [f"- {m}" for m in absent]
            lines += ["", "## Facts other judges addressed to this scenario"]
            lines += [f"- {f['text']} ({', '.join(f.get('evidence') or [])})" for f in facts]
            lines += ["", "## How to answer", "", "Run: " + cmd.format("verdict") + f" --scenario {sc['id']} --input -  with JSON on stdin:",
                      '{"items": [{"expected": "e1", "result": "passed|passed-with-remark|inconclusive|failed|invalid|recorded", '
                      '"reason": "...", "remark": "", "missing": [], "observed": "", "evidence": ["01-screen.png"]}], '
                      '"queries": [], "facts_for": [{"scenario": "", "text": "", "evidence": []}], '
                      '"notes": [{"text": "", "evidence": []}], "rule": ""}']
            path = write_brief(ws, f"judge-{sc['id']}-r{rnd['n']}.md", lines)
            rnd["brief"] = path
    print(f"brief: {path}")


def cmd_tools(args, ws):
    with writing(ws) as reg:
        if args.check:
            for tool in reg["tools"]:
                if tool.get("probe"):
                    code, output, _ = run_command(tool["probe"])
                    tool["check"] = {"at": now(), "ok": code == 0, "by": "script", "detail": "" if code == 0 else output.strip()[-300:]}
        if args.input:
            data = read_input(args.input)
            errors = []
            for entry in data if isinstance(data, list) else [data]:
                tool = by_id(reg["tools"], entry.get("tool")) if isinstance(entry, dict) else None
                if not tool or not isinstance(entry.get("ok"), bool):
                    errors.append(f"unknown tool or missing ok: {entry}")
                else:
                    tool["check"] = {"at": now(), "ok": entry["ok"], "by": "agent", "detail": entry.get("detail", "")}
            if errors:
                refuse(errors)
        print("\n".join(tools_sheet(reg)))


def cmd_authorize(args, ws):
    data = read_input(args.input)
    errors = [f"'{k}' must be a non-empty string" for k in ("environment", "version", "covers")
              if not isinstance(data.get(k), str) or not data[k].strip()]
    if not isinstance(data.get("still_asks", []), list):
        errors.append("'still_asks' must be a list")
    if errors:
        refuse(errors)
    with writing(ws) as reg:
        before = (reg["authorization"] or {}).get("version")
        reg["authorization"] = {"environment": data["environment"], "version": data["version"], "covers": data["covers"],
                                "still_asks": data.get("still_asks", []), "at": now()}
        moved = [s["id"] for s in reg["scenarios"] if "previous-version" in flags(reg, s)] if before != data["version"] else []
        print(f"authorize: {data['environment']} @ {data['version']}" + (f"; previous-version: {', '.join(moved)}" if moved else ""))


def executed_in(sc, version):
    return any(r.get("version") == version and r.get("verdict") for r in sc["rounds"])


def blocked(reg, sc, version):
    if sc.get("stale"):
        return "stale: an item of it changed"
    auth = reg["authorization"]
    if sc["effect"] and sc["id"] in auth.get("still_asks", []):
        return "changes data and the authorization still asks the user about it"
    sheet = {x["id"]: x for x in reg["tools"]}
    for q in sc["queries"]:
        if tool_state(sheet[q["tool"]]) == "failed":
            return f"tool {q['tool']} failed its check"
    for kind in {k for e in sc["expected"] for k in e["evidence"]}:
        usable = [x for x in reg["tools"] if PRODUCERS.get(kind) and x["kind"] in PRODUCERS[kind]]
        if usable and all(tool_state(x) == "failed" for x in usable):
            return f"every tool for {kind} evidence failed its check"
    for dep in sc["depends_on"]:
        if not executed_in(get_scenario(reg, dep), version):
            return f"depends on {dep}, not executed in this version"
    return None


def diff_lines(before, after):
    return [line for line in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
            if not line.startswith(("---", "+++", "@@"))]


def cmd_next(args, ws):
    with writing(ws) as reg:
        auth = reg["authorization"]
        if not auth:
            fail("authorize the version under test first (`authorize`): a round always carries the authorized version")
        version = auth["version"]
        running = [s for s in reg["scenarios"] if open_round(s) and not open_round(s).get("waiting")]
        if running and not args.scenario:
            fail(f"{running[0]['id']} is running: finish it, or name another with --scenario")
        if args.scenario:
            sc = get_scenario(reg, args.scenario)
            if open_round(sc):
                fail(f"{sc['id']} has an open round")
            if status(reg, sc) in ("draft", "to-review", "waiting-user"):
                fail(f"{sc['id']} is {status(reg, sc)}, not ready to run")
            reason = blocked(reg, sc, version)
            if reason:
                fail(f"{sc['id']}: {reason}")
        else:
            sc = None
            for candidate in reg["scenarios"]:
                if status(reg, candidate) == "ready" or (status(reg, candidate) == "running" and not open_round(candidate)):
                    reason = blocked(reg, candidate, version)
                    if reason:
                        print(f"skipped {candidate['id']}: {reason}", file=sys.stderr)
                    elif not sc:
                        sc = candidate
            if not sc:
                print("next: nothing to run")
                return
        for dep in sc["depends_on"]:
            if last_result(get_scenario(reg, dep)) == "failed":
                print(f"warning: dependency {dep} failed", file=sys.stderr)
        rnd = {"n": len(sc["rounds"]) + 1, "version": version, "opened_at": now(), "executor": "claude", "evidence": [],
               "facts": {}, "claims": [], "deviations": [], "waiting": None, "received": [], "brief": None,
               "verdict": None, "queries": {q["id"]: {"before": run_query(q["command"])} for q in sc["queries"]}}
        sc["rounds"].append(rnd)
        folder = evidence_dir(ws, sc, rnd)
        os.makedirs(folder, exist_ok=True)
        print(f"next: {sc['id']} round {rnd['n']} version {version or 'unknown'}")
        print("\n".join(describe(reg, sc)))
        for qid, run in rnd["queries"].items():
            print(f"before {qid} (exit {run['before']['exit']}):\n{run['before']['output'].rstrip()}")
        print(f"evidence folder: {folder}")
        for e in sc["expected"]:
            print(f"collect {e['id']}: {', '.join(e['evidence'])}")


def mask_text(text):
    text = re.sub(r"(?im)^(\s*(?:set-)?cookie\s*:).*$", r"\1 ***", text)
    return "\n".join(review_watch.mask(line) for line in text.split("\n"))


def cmd_evidence(args, ws):
    data = read_input(args.input)
    if not isinstance(data, dict):
        fail("the input must be an object")
    with writing(ws) as reg:
        sc = get_scenario(reg, args.scenario)
        rnd = open_round(sc)
        if not rnd:
            fail(f"{sc['id']} has no open round: run `next` first")
        if rnd.get("waiting"):
            fail(f"{sc['id']} waits for the user: resume it first")
        errors, expected_ids = [], {e["id"] for e in sc["expected"]}
        for n, entry in enumerate(data.get("add") or [], 1):
            where = f"add {n}"
            if not isinstance(entry, dict) or not os.path.isfile(str(entry.get("file"))):
                errors.append(f"{where}: file not found")
                continue
            if entry.get("kind") not in EVIDENCE:
                errors.append(f"{where}: kind must be one of {', '.join(EVIDENCE)}")
            if not set(entry.get("expected") or []) <= expected_ids:
                errors.append(f"{where}: unknown expected id")
        for n, entry in enumerate(data.get("declared") or [], 1):
            if not all(entry.get(k) for k in ("name", "kind", "sha256")) or entry.get("kind") not in EVIDENCE:
                errors.append(f"declared {n}: name, kind and sha256 are required")
        for n, d in enumerate(data.get("deviations") or [], 1):
            if not isinstance(d, dict) or not d.get("did"):
                errors.append(f"deviation {n}: 'did' is required")
        if errors:
            refuse(errors)
        folder = evidence_dir(ws, sc, rnd)
        os.makedirs(folder, exist_ok=True)
        for entry in data.get("add") or []:
            ext = os.path.splitext(entry["file"])[1].lower() or ".txt"
            name = f"{len(rnd['evidence']) + 1:02d}-{entry['kind']}{ext}"
            target = os.path.join(folder, name)
            if entry["kind"] == "network":
                try:
                    write_text(target, mask_text(open(entry["file"], encoding="utf-8").read()))
                except UnicodeDecodeError:
                    shutil.copyfile(entry["file"], target)
            else:
                shutil.copyfile(entry["file"], target)
            raw = open(target, "rb").read()
            rnd["evidence"].append({"name": name, "kind": entry["kind"], "sha256": hashlib.sha256(raw).hexdigest(),
                                    "size": len(raw), "at": now(), "source": "script", "expected": entry.get("expected") or []})
            if entry.get("caption"):
                rnd["claims"].append(f"{name}: {entry['caption']}")
        for entry in data.get("declared") or []:
            rnd["evidence"].append({"name": entry["name"], "kind": entry["kind"], "sha256": entry["sha256"],
                                    "size": entry.get("size", 0), "at": now(), "source": "declared",
                                    "expected": entry.get("expected") or []})
            if entry.get("why"):
                rnd["claims"].append(f"{entry['name']}: {entry['why']}")
        rnd["facts"].update(data.get("facts") or {})
        rnd["claims"] += [c for c in data.get("claims") or [] if isinstance(c, str)]
        rnd["deviations"] += data.get("deviations") or []
        if data.get("after"):
            for q in sc["queries"]:
                run = rnd["queries"][q["id"]]
                wait = q.get("wait") or {}
                for _ in range(wait.get("retries", 0) + 1):
                    time.sleep(wait.get("seconds", 0))
                    run["after"] = run_query(q["command"])
                    if run["after"]["exit"] == 0 and run["after"]["output"] != run["before"]["output"]:
                        break
                run["diff"] = diff_lines(run["before"]["output"], run["after"]["output"])
        print(f"evidence: {len(rnd['evidence'])} files in round {rnd['n']} of {sc['id']}")


def cmd_wait(args, ws):
    data = read_input(args.input)
    errors = [f"'{k}' is required" for k in ("tried", "blocked_by") if not isinstance(data.get(k), str) or not data[k].strip()]
    if errors:
        refuse(errors)
    with writing(ws) as reg:
        sc = get_scenario(reg, args.scenario)
        rnd = open_round(sc)
        if not rnd:
            fail(f"{sc['id']} has no open round")
        rnd["waiting"] = {"tried": data["tried"], "blocked_by": data["blocked_by"], "ask": data.get("ask", ""), "at": now()}
        print(f"wait: {sc['id']} waits for the user")


def cmd_resume(args, ws):
    with writing(ws) as reg:
        sc = get_scenario(reg, args.scenario)
        rnd = sc["rounds"][-1] if sc["rounds"] else None
        if rnd and rnd.get("waiting"):
            rnd.setdefault("waited", []).append({**rnd["waiting"], "resumed_at": now()})
            rnd["waiting"] = None
        elif status(reg, sc) == "waiting-user":
            sc["reset"] = len(sc["rounds"])
        else:
            fail(f"{sc['id']} is not waiting for the user")
        print(f"resume: {sc['id']} is {status(reg, sc)}")


def cmd_verdict(args, ws):
    data = read_input(args.input)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        fail("the input must be an object with 'items'")
    with writing(ws) as reg:
        sc = get_scenario(reg, args.scenario)
        rnd = open_round(sc)
        if not rnd or not rnd.get("brief"):
            fail(f"{sc['id']} has no round with a judge brief: run `brief --judge` first")
        allowed = ("recorded", "inconclusive") if sc["kind"] == "observe" else tuple(r for r in RESULTS if r != "recorded")
        names, errors, items = {e["id"]: e for e in sc["expected"]}, [], {}
        have = {e["name"] for e in rnd["evidence"]}
        for entry in data["items"]:
            eid = entry.get("expected") if isinstance(entry, dict) else None
            if eid not in names or eid in items:
                errors.append(f"unknown or repeated expected item {eid}")
                continue
            items[eid] = entry
            if entry.get("result") not in allowed:
                errors.append(f"{eid}: result must be one of {', '.join(allowed)}")
            if not str(entry.get("reason", "")).strip():
                errors.append(f"{eid}: a reason is required")
            if entry.get("result") == "inconclusive" and not entry.get("missing"):
                errors.append(f"{eid}: inconclusive needs 'missing' (what to collect)")
            if entry.get("result") == "passed-with-remark" and not str(entry.get("remark", "")).strip():
                errors.append(f"{eid}: passed-with-remark needs a remark")
            if entry.get("result") == "failed" and (not str(entry.get("observed", "")).strip() or not entry.get("evidence")):
                errors.append(f"{eid}: failed needs what was observed and its evidence")
            for ref in entry.get("evidence") or []:
                if ref not in have:
                    errors.append(f"{eid}: unknown evidence {ref}")
        errors += [f"{e}: no result" for e in names if e not in items]
        for key in ("facts_for", "notes"):
            for x in data.get(key) or []:
                bad = not isinstance(x, dict) or not str(x.get("text", "")).strip()
                if key == "facts_for" and (bad or not by_id(reg["scenarios"], x.get("scenario"))):
                    errors.append("facts_for: each entry needs text and a known scenario")
                elif bad:
                    errors.append("notes: each entry needs text")
        if errors:
            refuse(errors)
        results = [i["result"] for i in items.values()]
        if sc["kind"] == "observe":
            result = "inconclusive" if "inconclusive" in results else "recorded"
        else:
            result = next(r for r in WORST if r in results)
        rnd["verdict"] = {"at": now(), "items": [{"expected": k, "result": v["result"], "reason": v["reason"],
                                                  "remark": v.get("remark", ""), "missing": v.get("missing", []),
                                                  "observed": v.get("observed", ""), "evidence": v.get("evidence", [])}
                                                 for k, v in items.items()],
                          "result": result, "queries": data.get("queries") or []}
        for x in data.get("facts_for") or []:
            reg["facts_for"].append({"scenario": x["scenario"], "text": x["text"], "evidence": x.get("evidence", []),
                                     "from": sc["id"], "round": rnd["n"]})
        for x in data.get("notes") or []:
            reg["notes"].append({"by": "judge", "scenario": sc["id"], "text": x["text"], "evidence": x.get("evidence", []), "at": now()})
        if data.get("rule"):
            reg["rules"].append({"id": next_id(reg["rules"], "r"), "text": data["rule"], "item": None, "origin": "judge",
                                 "accepted": False})
        if result == "failed":
            for k, v in items.items():
                if v["result"] == "failed":
                    reg["findings"].append({"id": next_id(reg["findings"], "f"), "scenario": sc["id"], "round": rnd["n"],
                                            "expected": names[k]["text"], "observed": v["observed"], "evidence": v["evidence"],
                                            "at": now()})
            deps = [s["id"] for s in reg["scenarios"] if sc["id"] in s["depends_on"]]
            if deps:
                print(f"warning: failed; dependents: {', '.join(deps)}", file=sys.stderr)
        if result == "invalid":
            sc["review"] = {"status": "returned", "at": now(), "note": "invalid verdict: " + "; ".join(
                v["reason"] for v in items.values() if v["result"] == "invalid")}
            sc["base"] = len(sc["rounds"])
        print(f"verdict: {sc['id']} round {rnd['n']} {result}; status {status(reg, sc)}")


def cmd_note(args, ws):
    data = read_input(args.input)
    if not isinstance(data, dict) or not str(data.get("text", "")).strip():
        fail("the note needs 'text'")
    with writing(ws) as reg:
        if data.get("scenario") and not by_id(reg["scenarios"], data["scenario"]):
            fail(f"unknown scenario {data['scenario']}")
        reg["notes"].append({"by": data.get("by", "executor"), "scenario": data.get("scenario"), "text": data["text"],
                             "evidence": data.get("evidence", []), "at": now()})
        print("note: recorded")


def cmd_challenge(args, ws):
    data = read_input(args.input)
    verdicts = data.get("verdicts") if isinstance(data, dict) else None
    if not isinstance(verdicts, list) or not verdicts:
        fail("the input must be an object with 'verdicts' (a list per scenario) and optional 'gaps'")
    with writing(ws) as reg:
        errors, groups = [], set()
        for v in verdicts:
            sc = by_id(reg["scenarios"], v.get("scenario") if isinstance(v, dict) else None)
            if not sc:
                errors.append(f"unknown scenario {v.get('scenario') if isinstance(v, dict) else v}")
                continue
            groups.add(sc["group"])
            if v.get("verdict") not in VERDICTS:
                errors.append(f"{sc['id']}: verdict must be one of {', '.join(VERDICTS)}")
            elif v["verdict"] != "keep":
                if v.get("origin") not in ORIGINS:
                    errors.append(f"{sc['id']}: origin must be one of {', '.join(ORIGINS)}")
                if not str(v.get("basis", "")).strip():
                    errors.append(f"{sc['id']}: a basis is required")
                if v["verdict"] == "rewrite" and not isinstance(v.get("replace"), dict):
                    errors.append(f"{sc['id']}: rewrite needs 'replace' (the fields to change)")
                if (v["verdict"] == "question" or v.get("origin") == "new-question") and not str(v.get("question") or v.get("basis", "")).strip():
                    errors.append(f"{sc['id']}: a question needs its text")
        for g in groups:
            if reg["passes"].get(g, 0) >= MAX_PASSES:
                errors.append(f"group {g}: {MAX_PASSES} passes done; what is still open goes to the user")
        known = {i["id"] for i in reg["items"]}
        for gap in data.get("gaps") or []:
            if not isinstance(gap, dict) or not gap.get("items") or not str(gap.get("text", "")).strip() or not set(gap["items"]) <= known:
                errors.append("each gap needs known items and a text")
        if errors:
            refuse(errors)
        for v in verdicts:
            sc = by_id(reg["scenarios"], v["scenario"])
            entry = {"pass": reg["passes"].get(sc["group"], 0) + 1, "at": now(), "verdict": v["verdict"],
                     "origin": v.get("origin"), "basis": v.get("basis", ""), "applied": False}
            if v["verdict"] == "question" or (v["verdict"] != "keep" and v["origin"] == "new-question"):
                entry["verdict"] = "question"
                reg["questions"].append({"id": next_id(reg["questions"], "k"), "scenario": sc["id"],
                                         "text": v.get("question") or v["basis"], "answer": None})
            elif v["verdict"] == "rewrite":
                if sc["rounds"]:
                    sc["history"].append({"at": now(), **definition(sc)})
                    sc["base"] = len(sc["rounds"])
                sc.update(definition({**sc, **{k: v["replace"][k] for k in v["replace"] if k in FIELDS}}))
                sc["review"] = {"status": "pending", "at": None, "note": ""}
                entry["applied"] = True
            elif v["verdict"] == "discard":
                reg["scenarios"].remove(sc)
                reg["discarded"].append({"scenario": sc["id"], "basis": v["basis"], "at": now()})
                continue
            sc["challenge"].append(entry)
        for g in groups:
            reg["passes"][g] = reg["passes"].get(g, 0) + 1
        for gap in data.get("gaps") or []:
            reg["gaps"].append({"id": next_id(reg["gaps"], "g"), "items": gap["items"], "text": gap["text"], "at": now()})
        rewritten = {v["scenario"] for v in verdicts if v["verdict"] == "rewrite" and v.get("origin") != "new-question"}
        for sc in reg["scenarios"]:
            errors += check_scenario(reg, sc, sc["id"], sc["id"] in rewritten, need_purpose=sc["id"] in rewritten)
        errors += cycles(reg["scenarios"])
        if errors:
            refuse(errors)
        passes = ", ".join(f"{g}={reg['passes'][g]}" for g in sorted(groups))
        print(f"challenge: {len(verdicts)} verdicts, {len(data.get('gaps') or [])} gaps; passes {passes}")


def cmd_review(args, ws):
    data = read_input(args.input)
    if not isinstance(data, dict):
        fail("the input must be an object")
    with writing(ws) as reg:
        errors = []
        for a in data.get("answers") or []:
            q = by_id(reg["questions"], a.get("question") if isinstance(a, dict) else None)
            if not q or not str(a.get("answer", "")).strip():
                errors.append(f"answer needs a known question and a text: {a}")
            else:
                q["answer"] = a["answer"]
        for r in data.get("return") or []:
            sc = by_id(reg["scenarios"], r.get("id") if isinstance(r, dict) else None)
            if not sc:
                errors.append(f"return: unknown scenario {r}")
            else:
                sc["review"] = {"status": "returned", "at": now(), "note": r.get("note", "")}
                sc["base"] = len(sc["rounds"])
        rules = data.get("rules") or {}
        for rid in rules.get("accept", []) + rules.get("reject", []):
            if not by_id(reg["rules"], rid):
                errors.append(f"unknown rule {rid}")
        for rid in rules.get("accept", []):
            if by_id(reg["rules"], rid):
                by_id(reg["rules"], rid)["accepted"] = True
        reg["rules"] = [r for r in reg["rules"] if r["id"] not in rules.get("reject", [])]
        approve = data.get("approve") or {}
        for sid in approve.get("ids", []) + approve.get("except", []):
            if not by_id(reg["scenarios"], sid):
                errors.append(f"approve: unknown scenario {sid}")
        chosen = [s for s in reg["scenarios"] if (s["group"] in approve.get("groups", []) or s["id"] in approve.get("ids", []))
                  and s["id"] not in approve.get("except", [])]
        for sc in chosen:
            if status(reg, sc) == "draft":
                errors.append(f"{sc['id']}: still draft, it cannot be approved")
            if open_questions(reg, sc):
                errors.append(f"{sc['id']}: has an open question")
        if errors:
            refuse(errors)
        for sc in chosen:
            sc["review"] = {"status": "approved", "at": now(), "note": ""}
        print(f"review: {len(chosen)} approved")


def pending_lines(reg):
    out = []
    live = [i for i in reg["items"] if i["state"] in ("current", "changed")]
    out += [f"classify item {i['id']}: {i['text'][:80]}" for i in live if not i["class"]]
    covered = {i for s in reg["scenarios"] for i in s["items"]} | {i for u in reg["untestable"] for i in u["items"]}
    out += [f"cover item {i['id']} with a scenario or untestable: {i['text'][:80]}" for i in live
            if i["class"] == "testable" and i["id"] not in covered]
    out += [f"write the purpose of {s['id']}" for s in reg["scenarios"] if s.get("purpose") is None]
    for group in sorted({s["group"] for s in reg["scenarios"]}):
        if reg["passes"].get(group, 0) < MAX_PASSES and any(
                s["group"] == group and s["review"]["status"] == "pending" and not challenged(reg, s)
                and not open_questions(reg, s) for s in reg["scenarios"]):
            out.append(f"challenge group {group}")
    out += [f"gap {g['id']} ({', '.join(g['items'])}): {g['text']}" for g in reg["gaps"] if not set(g["items"]) <= covered]
    out += [f"question {q['id']} ({q['scenario']}): {q['text']}" for q in reg["questions"] if q["answer"] is None]
    out += [f"review {s['id']}" for s in reg["scenarios"] if status(reg, s) == "to-review"]
    out += [f"rewrite {s['id']}: sent back: {s['review']['note']}" for s in reg["scenarios"] if s["review"]["status"] == "returned"]
    out += [f"accept or reject rule {r['id']}: {r['text']}" for r in reg["rules"] if r.get("accepted") is False]
    approved = [s for s in reg["scenarios"] if s["review"]["status"] == "approved"]
    if approved and not reg["authorization"]:
        out.append("authorize the version under test")
    out += [f"check tool {x['id']}" for x in reg["tools"] if tool_state(x) == "unchecked" and any(tool_needed(reg, s, x) for s in approved)]
    for s in approved:
        st = status(reg, s)
        if st in ("ready", "running"):
            out.append(f"run {s['id']}: no final verdict ({st})")
        elif st == "waiting-user":
            out.append(f"{s['id']} waits for the user")
    return out


def cmd_pending(args, ws):
    lines = pending_lines(reading(ws))
    print("\n".join(lines) if lines else "nothing pending")
    sys.exit(1 if lines else 0)


def counts(reg):
    return {s: sum(1 for x in reg["scenarios"] if status(reg, x) == s) for s in STATUSES}


def cmd_status(args, ws):
    for name, n in counts(reading(ws)).items():
        print(f"{name}: {n}")


def cmd_show(args, ws):
    reg = reading(ws)
    sc = get_scenario(reg, args.scenario)
    print(json.dumps({**sc, "status": status(reg, sc), "flags": flags(reg, sc)}, ensure_ascii=False, indent=2))


def page(reg):
    lab, words = LABELS[language()], WORDS[language()]
    lines = ["---", "type: Scenarios", f"title: {lab['title']}", f"timestamp: {now()[:10]}", "---", "", f"# {lab['title']}", "",
             f"{lab['counts']}: " + (", ".join(f"{words[k]} {v}" for k, v in counts(reg).items() if v) or lab["none"]), ""]
    for sc in reg["scenarios"]:
        extra = [words[f] for f in flags(reg, sc)]
        lines += [f"## {sc['id']} {sc['title']}", ""]
        view = purpose_view(sc)
        if view:
            lines += [f"**{lab['goal']}**: {view[0]}", "", f"**{lab['validates']}**", ""]
            lines += [f"- {text} ({', '.join(ids)})" for text, ids in view[1]] + [""]
        lines += [f"- {lab['status']}: {words[status(reg, sc)]}" + (f" ({lab['flags']}: {', '.join(extra)})" if extra else ""),
                  f"- {lab['group']}: {sc['group']} · {lab['kind']}: {sc['kind']}" + (f" · {lab['effect']}" if sc["effect"] else ""),
                  f"- {lab['items']}: {', '.join(sc['items'])}"]
        if sc["depends_on"]:
            lines.append(f"- {lab['depends']}: {', '.join(sc['depends_on'])}")
        lines += ["", f"**{lab['pre']}**: {sc['precondition']['text']}", "", f"**{lab['steps']}**", ""]
        lines += [f"{n}. {s}" for n, s in enumerate(sc["steps"], 1)]
        lines += ["", f"**{lab['expected']}**", ""]
        lines += [f"- {e['id']}: {e['text']} ({lab['evidence']}: {', '.join(e['evidence'])})" for e in sc["expected"]]
        if sc["queries"]:
            lines += ["", f"**{lab['queries']}**", ""] + [f"- {q['id']}: `{q['command']}`" for q in sc["queries"]]
        lines.append("")
    return "\n".join(lines)


def report(reg):
    lab, words = LABELS[language()], WORDS[language()]
    out = ["---", "type: ScenarioReport", f"title: {lab['report']}", f"timestamp: {now()[:10]}", "---", "", f"# {lab['report']}", "",
           f"## {lab['counts']}", ""] + [f"- {words[k]}: {v}" for k, v in counts(reg).items()]
    auth = reg["authorization"]
    if auth:
        out += ["", f"{lab['version']}: {auth['version']} ({auth['environment']})"]

    def section(title, rows):
        out.extend(["", f"## {title}", ""] + (rows or [f"- {lab['none']}"]))

    def goal_of(sid):
        view = purpose_view(by_id(reg["scenarios"], sid) or {})
        return f"{lab['goal']}: {view[0]}; " if view else ""

    failed = [f"- {f['scenario']} r{f['round']}: {goal_of(f['scenario'])}{lab['expected_is']}: {f['expected']}; {lab['observed_is']}: {f['observed']}; "
              f"{lab['evidence']}: {', '.join(f['evidence'])}" for f in reg["findings"]]
    remarks, observed, waited = [], [], []
    for sc in reg["scenarios"]:
        rounds = live_rounds(sc)
        verdict = rounds[-1].get("verdict") if rounds else None
        for i in (verdict or {}).get("items", []):
            line = f"- {sc['id']} {i['expected']}: {i['reason']}"
            if i["result"] == "passed-with-remark":
                remarks.append(f"{line} ({i['remark']})")
            elif i["result"] == "recorded":
                observed.append(line)
        for r in sc["rounds"]:
            waited += [f"- {sc['id']} r{r['n']}: {w['tried']} / {w['blocked_by']}" for w in r.get("waited", [])]
            if r.get("waiting"):
                waited.append(f"- {sc['id']} r{r['n']}: {r['waiting']['tried']} / {r['waiting']['blocked_by']}")
    section(lab["failed"], failed)
    section(lab["remarks"], remarks)
    section(lab["observed"], observed)
    section(lab["notes"], [f"- {n['by']}{' ' + n['scenario'] if n.get('scenario') else ''}: {n['text']}" for n in reg["notes"]])
    section(lab["untestable"], [f"- {', '.join(u['items'])}: {u['reason']}" for u in reg["untestable"]])
    section(lab["waited"], waited)
    section(lab["pending"], [f"- {p}" for p in pending_lines(reg)])
    return "\n".join(out) + "\n"


def cmd_report(args, ws):
    path = os.path.join(folder_of(ws), NAMES["report"][language()])
    write_text(path, report(reading(ws)))
    print(path)


COMMANDS = {"open": cmd_open, "classify": cmd_classify, "record": cmd_record, "brief": cmd_brief, "challenge": cmd_challenge,
            "review": cmd_review, "pending": cmd_pending, "tools": cmd_tools, "authorize": cmd_authorize, "next": cmd_next,
            "evidence": cmd_evidence, "wait": cmd_wait, "resume": cmd_resume, "verdict": cmd_verdict, "note": cmd_note,
            "report": cmd_report, "show": cmd_show, "status": cmd_status}
HELP = {
    "open": "Collect the sources into items. --issue-file: {key, title, description, comments:[{author, body}], links:[{key, title, description}]}",
    "classify": '--input [{"item": "i1", "class": "testable|rule|context|out-of-scope", "reason": "", "split": ["a", "b"]}]',
    "record": '--input {"scenarios": [...], "rules": [...], "tools": [...], "untestable": [{"items": [], "reason": ""}]}; every new or changed scenario needs "purpose": {"goal": "...", "validates": [{"text": "...", "expected": ["e1"]}]}; a scenario with rounds needs "revise": true; an old scenario gets its purpose by the same definition plus purpose',
    "brief": "--challenger --group <G>, or --judge <ID>: write the brief; the last line printed is `brief: <absolute path>`",
    "challenge": '--input {"verdicts": [{"scenario", "verdict": "keep|rewrite|discard|question", "origin": "decided|fact|new-question", "basis", "replace", "question"}], "gaps": [{"items", "text"}]}',
    "review": '--input {"approve": {"groups": [], "ids": [], "except": []}, "return": [{"id", "note"}], "answers": [{"question", "answer"}], "rules": {"accept": [], "reject": []}}',
    "pending": "List what is missing, one line each; exit 0 only when nothing is pending",
    "tools": '[--check] [--input [{"tool", "ok", "detail"}]]: probe the tools, or record what the agent checked; print the sheet',
    "authorize": '--input {"environment", "version", "covers", "still_asks": []}',
    "next": "[--scenario <ID>]: open the next ready scenario, run its before queries, print what to collect",
    "evidence": '--scenario <ID> --input {"add": [{"file", "kind", "expected": [], "caption"}], "declared": [{"name", "kind", "size", "sha256", "why"}], "facts": {}, "claims": [], "deviations": [{"step", "did", "why"}], "after": true}',
    "wait": '--scenario <ID> --input {"tried", "blocked_by", "ask"}',
    "resume": "--scenario <ID>: put a waiting scenario back",
    "verdict": '--scenario <ID> --input {"items": [{"expected", "result", "reason", "remark", "missing", "observed", "evidence"}], "queries": [], "facts_for": [], "notes": [], "rule": ""}',
    "note": '--input {"by": "executor", "scenario": "CN-04", "text": "", "evidence": []}',
    "report": "Write the test report page",
    "show": "--scenario <ID>: one scenario whole, as JSON with status and flags",
    "status": "Counts per status, one `<status>: <n>` line each",
}


def main():
    parser = argparse.ArgumentParser(prog="devflow scenarios", description=USAGE)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in HELP.items():
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("--workspace", required=True, help="the workspace folder or id")
        p.add_argument("--input", help="a JSON file, or - for stdin")
        p.add_argument("--scenario")
        if name == "open":
            p.add_argument("--issue-file")
        if name == "tools":
            p.add_argument("--check", action="store_true")
        if name == "brief":
            p.add_argument("--challenger", action="store_true")
            p.add_argument("--group")
            p.add_argument("--judge", metavar="ID")
    args = parser.parse_args()
    COMMANDS[args.command](args, workspace_path(args.workspace))


if __name__ == "__main__":
    main()
