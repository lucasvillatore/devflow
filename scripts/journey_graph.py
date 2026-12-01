#!/usr/bin/env python3

import argparse
import collections
import contextlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import projects  # noqa: E402

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(PLUGIN, "templates", "explore", "viewer.html")
USAGE = """The exploration of kb-explore: a breadth-first search through the code, one entry point per node, and the
review page where the user prunes the search and reviews the journey it found.

A node is an entry point of a flow (a route, a screen, a queue consumer, a job, a command), never a file or a
function. Everything lives in one exploration folder of the workspace: graph.json (this script), results/ (one
file per visited node, from the journey-tracer agent), journey.json (the journey for review, written by the skill)
and review.json (the user's review, written by the page through `serve`). Formats: references/exploration.md.
Standard library only.

Usage:
  journey_graph.py init     <graph.json> --title T --explanation E --label L --repo R [--kind K]
                            [--mode open|scoped] [--scope REPO ...] [--max-nodes 80] [--max-outside 2]
  journey_graph.py next     <graph.json>          JSON list of the frontier nodes of the lowest level ([] when done)
  journey_graph.py add      <graph.json> <result.json>   merge one tracer result
  journey_graph.py prune    <graph.json> <id> [<id> ...] [--undo]
                            cut a branch: the node and everything reachable only through it leave the search
  journey_graph.py status   <graph.json>          one progress line
  journey_graph.py render   <graph.json> <out.html> [--open]   a read-only page
  journey_graph.py serve    <graph.json> [--port 0] [--open]   the page on 127.0.0.1, where pruning and the
                            review are saved to the exploration folder; prints the URL; runs until stopped
  journey_graph.py policy   [--vault V]           <vault>/local/explore.json with its defaults
  journey_graph.py checkout <graph.json> <name> [--vault V]
                            fetch the repository's branch (policy `branch`, else the remote's default) and put its
                            latest commit in a worktree of this exploration, apart from the user's clone (whose branch
                            and changes are never touched); records path, branch and commit. Exit 1 when the repository
                            is not in local/projects.json, 3 when it cannot be fetched.
  journey_graph.py cleanup  <graph.json>          remove the worktrees of this exploration
  journey_graph.py clone    <name> [--url U] [--vault V]
                            clone into clone_root/<name> and record it in local/projects.json. Refused when the policy
                            is never; exit 3 when git cannot reach it (no access).

Modes:
  open    explores everything reachable; only targets marked external (outside the company) are not expanded.
  scoped  explores inside the scope (a list of repositories); a node more than --max-outside hops in a row
          outside the scope is not expanded (out-of-scope), and no node is added past --max-nodes (capped).

Node status: frontier, visited, no-access, out-of-scope, capped, external, after-goal, pruned (a frontier node
cut before its visit). A visited node inside a cut branch keeps its status and gets "cut": true.

Two sessions can explore at the same time: each exploration has its own folder (init refuses an existing graph)
and its own worktrees; writes take a lock and replace files atomically; clones and fetches lock the repository.
"""
CLONE = ("ask", "auto", "never")
WORKTREES = ".devflow-explore"


@contextlib.contextmanager
def lock(path, timeout=600):
    folder = path + ".lock"
    start = time.time()
    while True:
        try:
            os.makedirs(folder)
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(folder) > timeout:
                    os.rmdir(folder)
                    continue
            except OSError:
                continue
            if time.time() - start > timeout:
                sys.exit(f"timed out waiting for {folder}")
            time.sleep(0.2)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.rmdir(folder)


def slug(*parts):
    text = "-".join(p for p in parts if p).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-") or "node"


def load(path, default=None):
    if default is not None and not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, path)


def sibling(graph_path, name):
    return os.path.join(os.path.dirname(os.path.abspath(graph_path)), name)


def event(graph, node, status):
    graph["events"].append({"t": len(graph["events"]), "node": node, "status": status})


def in_scope(graph, repo):
    return graph["mode"] == "open" or (repo is not None and repo in graph["scope"])


def cmd_init(args):
    if os.path.exists(args.graph):
        sys.exit(f"{args.graph} already exists")
    if args.mode == "scoped" and not args.scope:
        args.scope = [args.repo]
    node_id = slug(args.repo, args.label)
    graph = {
        "id": f"{slug(args.title)[:40]}-{uuid.uuid4().hex[:6]}",
        "title": args.title, "explanation": args.explanation, "mode": args.mode, "scope": args.scope or [],
        "max_nodes": args.max_nodes, "max_outside": args.max_outside, "start": node_id, "pruned": [], "repos": {},
        "nodes": {node_id: {"id": node_id, "label": args.label, "repo": args.repo, "kind": args.kind, "level": 0,
                            "status": "frontier", "parent": None, "reason": "start", "outside": 0}},
        "edges": [], "events": [],
    }
    event(graph, node_id, "frontier")
    save(args.graph, graph)
    print(node_id)


def frontier(graph):
    nodes = [n for n in graph["nodes"].values() if n["status"] == "frontier"]
    if not nodes:
        return []
    low = min(n["level"] for n in nodes)
    return [n for n in nodes if n["level"] == low]


def cmd_next(args):
    print(json.dumps(frontier(load(args.graph)), indent=2, ensure_ascii=False))


def target_status(graph, parent, to, outside):
    if parent.get("goal"):
        return "after-goal"
    if to.get("external"):
        return "external"
    if graph["mode"] == "scoped":
        if outside > graph["max_outside"]:
            return "out-of-scope"
        if len(graph["nodes"]) >= graph["max_nodes"]:
            return "capped"
    return "frontier"


def cmd_add(args):
    with lock(args.graph):
        graph = load(args.graph)
        print(json.dumps(add(graph, load(args.result))))
        save(args.graph, graph)


def add(graph, result):
    node = graph["nodes"].get(result.get("node"))
    if node is None:
        sys.exit(f"unknown node {result.get('node')!r}")
    if node["status"] == "pruned":
        return {"node": node["id"], "status": "pruned", "new_in_frontier": 0}
    if node["status"] != "frontier":
        sys.exit(f"node {node['id']} is {node['status']}, not in the frontier")
    status = result.get("status", "visited")
    if status not in ("visited", "no-access"):
        sys.exit(f"status must be visited or no-access, not {status!r}")
    node["status"] = status
    node["order"] = sum(1 for e in graph["events"] if e["status"] in ("visited", "no-access"))
    for key in ("step", "rules", "variants", "terms", "notes"):
        if key in result:
            node[key] = result[key]
    node["goal"] = bool(result.get("goal_reached"))
    event(graph, node["id"], status)
    added = 0
    for edge in result.get("edges", []) if status == "visited" else []:
        to = edge.get("to") or {}
        if not to.get("label"):
            sys.exit("an edge without to.label")
        target_id = slug(to.get("repo") or "external", to["label"])
        if not any(e["from"] == node["id"] and e["to"] == target_id for e in graph["edges"]):
            graph["edges"].append({"from": node["id"], "to": target_id, "kind": edge.get("kind", "call"),
                                   "label": edge.get("label", ""), "evidence": edge.get("evidence", "")})
        if target_id in graph["nodes"]:
            continue
        outside = 0 if in_scope(graph, to.get("repo")) else node["outside"] + 1
        new_status = target_status(graph, node, to, outside)
        graph["nodes"][target_id] = {"id": target_id, "label": to["label"], "repo": to.get("repo"),
                                     "kind": to.get("kind", edge.get("kind", "call")), "level": node["level"] + 1,
                                     "status": new_status, "parent": node["id"], "outside": outside,
                                     "reason": f"{edge.get('kind', 'call')}: {edge.get('label', '')}".strip(": "),
                                     "evidence": edge.get("evidence", "")}
        event(graph, target_id, new_status)
        added += new_status == "frontier"
    apply_cuts(graph)
    return {"node": node["id"], "status": status, "new_in_frontier": added}


def apply_cuts(graph):
    cuts = set(graph.get("pruned", []))
    reach, todo = set(), [graph["start"]] if graph["start"] not in cuts else []
    out = collections.defaultdict(list)
    for e in graph["edges"]:
        out[e["from"]].append(e["to"])
    while todo:
        current = todo.pop()
        if current in reach:
            continue
        reach.add(current)
        todo.extend(t for t in out[current] if t not in cuts and t in graph["nodes"])
    for node in graph["nodes"].values():
        cut = node["id"] not in reach
        if cut and node["status"] == "frontier":
            node["status"] = "pruned"
            event(graph, node["id"], "pruned")
        elif not cut and node["status"] == "pruned":
            node["status"] = "frontier"
            event(graph, node["id"], "frontier")
        if cut:
            node["cut"] = True
        else:
            node.pop("cut", None)


def prune(graph, ids, undo=False):
    unknown = [i for i in ids if i not in graph["nodes"]]
    if unknown:
        raise ValueError(f"unknown node(s): {', '.join(unknown)}")
    current = set(graph.get("pruned", []))
    graph["pruned"] = sorted(current - set(ids) if undo else current | set(ids))
    apply_cuts(graph)


def cmd_prune(args):
    with lock(args.graph):
        graph = load(args.graph)
        try:
            prune(graph, args.ids, args.undo)
        except ValueError as error:
            sys.exit(str(error))
        save(args.graph, graph)
    cut = sum(1 for n in graph["nodes"].values() if n.get("cut"))
    print(json.dumps({"pruned": graph["pruned"], "cut_nodes": cut}))


def counts(graph):
    out = {}
    for n in graph["nodes"].values():
        out[n["status"]] = out.get(n["status"], 0) + 1
    return out


def cmd_status(args):
    graph = load(args.graph)
    front = frontier(graph)
    c = counts(graph)
    level = front[0]["level"] if front else max(n["level"] for n in graph["nodes"].values())
    rest = ", ".join(f"{v} {k}" for k, v in sorted(c.items()) if k not in ("visited", "frontier"))
    print(f"[level {level}] {c.get('visited', 0)} visited, {c.get('frontier', 0)} in the frontier"
          + (f", {rest}" if rest else "") + ("" if front else " - done"))


def page_data(graph_path, served):
    return {"graph": load(graph_path), "journey": load(sibling(graph_path, "journey.json"), {}),
            "review": load(sibling(graph_path, "review.json"), {}), "language": config().get("language", "en"),
            "served": served}


def page(data):
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    with open(TEMPLATE, encoding="utf-8") as handle:
        html = handle.read()
    html, count = re.subn(r'(<script type="application/json" id="data">\n).*?(\n</script>)',
                          lambda m: m.group(1) + payload + m.group(2), html, count=1, flags=re.S)
    if count != 1:
        sys.exit("data block not found in the template")
    title = re.sub(r"[<>&]", "", data["journey"].get("title") or data["graph"].get("title", "Exploration"))[:60]
    return html.replace("<title>Exploration</title>", f"<title>{title}</title>", 1)


def open_in_browser(target):
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cmd_render(args):
    html = page(page_data(args.graph, False))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(html)
    print(os.path.abspath(args.out))
    if args.open:
        open_in_browser(args.out)


def handler_for(graph_path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, code, body, kind="application/json"):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.reply(200, page(page_data(graph_path, True)), "text/html")
            elif self.path == "/api/data":
                self.reply(200, json.dumps(page_data(graph_path, True), ensure_ascii=False))
            else:
                self.reply(404, '{"error": "not found"}')

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except ValueError:
                return self.reply(400, '{"error": "invalid JSON"}')
            if self.path == "/api/prune":
                with lock(graph_path):
                    graph = load(graph_path)
                    try:
                        prune(graph, body.get("ids", []), bool(body.get("undo")))
                    except ValueError as error:
                        return self.reply(400, json.dumps({"error": str(error)}))
                    save(graph_path, graph)
                self.reply(200, json.dumps(page_data(graph_path, True), ensure_ascii=False))
            elif self.path == "/api/review":
                body["saved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                review = sibling(graph_path, "review.json")
                with lock(review):
                    save(review, body)
                self.reply(200, json.dumps({"saved_at": body["saved_at"]}))
            else:
                self.reply(404, '{"error": "not found"}')
    return Handler


def cmd_serve(args):
    load(args.graph)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(os.path.abspath(args.graph)))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)
    if args.open:
        open_in_browser(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def config():
    try:
        return load(os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json"))
    except (OSError, ValueError):
        return {}


def vault_from_config():
    vault = config().get("vault")
    return os.path.abspath(os.path.expanduser(vault)) if vault else None


def need_vault(args):
    vault = os.path.abspath(os.path.expanduser(args.vault)) if args.vault else vault_from_config()
    if not vault:
        sys.exit("devflow is not set up (run /devflow:setup)")
    return vault


def owner_from_remote(url):
    match = re.match(r"^(?:\w+://)?(?:[^@/]+@)?([^/:]+)[:/]([^/]+)/[^/]+?(?:\.git)?/?$", url.strip())
    return (match.group(1), match.group(2)) if match else None


def policy_for(vault):
    policy = {"clone": "ask", "clone_root": None, "host": None, "org": None, "branch": None}
    path = os.path.join(vault, "local", "explore.json")
    if os.path.exists(path):
        try:
            policy.update({k: v for k, v in load(path).items() if k in policy and v})
        except ValueError:
            sys.exit(f"{path} is not valid JSON")
    if policy["clone"] not in CLONE:
        sys.exit(f"clone must be one of {', '.join(CLONE)}, not {policy['clone']!r}")
    local = [os.path.expanduser(p) for p in projects.read_local(vault).values()]
    if not policy["clone_root"] and local:
        policy["clone_root"] = collections.Counter(os.path.dirname(p) for p in local).most_common(1)[0][0]
    if not policy["org"]:
        owners = [o for o in (owner_from_remote(projects.git(p, "remote", "get-url", "origin"))
                              for p in local if os.path.isdir(p)) if o]
        if owners:
            policy["host"], policy["org"] = collections.Counter(owners).most_common(1)[0][0]
    policy["host"] = policy["host"] or "github.com"
    if policy["clone_root"]:
        policy["clone_root"] = os.path.abspath(os.path.expanduser(policy["clone_root"]))
    policy["file"] = path
    return policy


def cmd_policy(args):
    print(json.dumps(policy_for(need_vault(args)), indent=2))


def run_git(folder, *args):
    return subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def default_branch(clone):
    head = projects.git(clone, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head.startswith("origin/"):
        return head[len("origin/"):]
    shown = run_git(clone, "remote", "show", "origin").stdout
    match = re.search(r"HEAD branch: (\S+)", shown)
    return match.group(1) if match and match.group(1) != "(unknown)" else None


def worktree_root(clone):
    return os.path.join(os.path.dirname(os.path.abspath(clone)), WORKTREES)


def cmd_checkout(args):
    vault = need_vault(args)
    local = projects.read_local(vault).get(args.name)
    clone = os.path.expanduser(local) if local else None
    if not clone or not os.path.isdir(clone):
        sys.exit(1)
    graph = load(args.graph)
    known = graph.get("repos", {}).get(args.name)
    if known and os.path.isdir(known.get("path", "")):
        print(json.dumps(known))
        return
    branch = policy_for(vault)["branch"] or default_branch(clone)
    if not branch:
        sys.exit(f"cannot tell the default branch of {args.name}: set branch in local/explore.json")
    target = os.path.join(worktree_root(clone), graph["id"], args.name)
    with lock(os.path.join(clone, ".git", "devflow-explore")):
        fetched = run_git(clone, "fetch", "--quiet", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        if fetched.returncode != 0:
            print(fetched.stderr.strip(), file=sys.stderr)
            sys.exit(3)
        if not os.path.isdir(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            added = run_git(clone, "worktree", "add", "--quiet", "--detach", target, f"origin/{branch}")
            if added.returncode != 0:
                sys.exit(added.stderr.strip())
    info = {"path": target, "clone": clone, "branch": branch,
            "commit": projects.git(target, "rev-parse", "--short", "HEAD")}
    with lock(args.graph):
        graph = load(args.graph)
        graph.setdefault("repos", {})[args.name] = info
        save(args.graph, graph)
    print(json.dumps(info))


def cmd_cleanup(args):
    with lock(args.graph):
        graph = load(args.graph)
        removed = []
        for name, info in graph.get("repos", {}).items():
            path, clone = info.get("path"), info.get("clone")
            if path and clone and os.path.isdir(path):
                with lock(os.path.join(clone, ".git", "devflow-explore")):
                    if run_git(clone, "worktree", "remove", "--force", path).returncode != 0:
                        shutil.rmtree(path, ignore_errors=True)
                        run_git(clone, "worktree", "prune")
                removed.append(name)
                with contextlib.suppress(OSError):
                    os.rmdir(os.path.dirname(path))
            info["removed"] = True
        save(args.graph, graph)
    print(json.dumps({"removed": removed}))


def cmd_clone(args):
    vault = need_vault(args)
    policy = policy_for(vault)
    if policy["clone"] == "never":
        sys.exit(f"cloning is off (clone: never in {policy['file']})")
    if not policy["clone_root"]:
        sys.exit(f"no clone_root: set it in {policy['file']}")
    url = args.url or (f"https://{policy['host']}/{policy['org']}/{args.name}.git" if policy["org"] else None)
    if not url:
        sys.exit(f"no org to build the URL from: pass --url or set org in {policy['file']}")
    target = os.path.join(policy["clone_root"], args.name)
    os.makedirs(policy["clone_root"], exist_ok=True)
    with lock(target):
        known = projects.read_local(vault).get(args.name)
        if known and os.path.isdir(os.path.expanduser(known)):
            print(os.path.expanduser(known))
            return
        if not os.path.isdir(os.path.join(target, ".git")):
            tmp = f"{target}.{os.getpid()}.cloning"
            result = subprocess.run(["git", "clone", "--quiet", url, tmp], capture_output=True, text=True,
                                    env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            if result.returncode != 0:
                shutil.rmtree(tmp, ignore_errors=True)
                print(result.stderr.strip(), file=sys.stderr)
                sys.exit(3)
            os.rename(tmp, target)
        with lock(projects.local_file(vault)):
            data = projects.read_local(vault)
            data.setdefault(args.name, projects.short(target))
            projects.write_local(vault, data)
    print(target)


def main():
    parser = argparse.ArgumentParser(description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("graph")
    p.add_argument("--title", required=True)
    p.add_argument("--explanation", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--kind", default="entry")
    p.add_argument("--mode", choices=("open", "scoped"), default="open")
    p.add_argument("--scope", nargs="*")
    p.add_argument("--max-nodes", type=int, default=80)
    p.add_argument("--max-outside", type=int, default=2)
    p.set_defaults(func=cmd_init)
    for name, func in (("next", cmd_next), ("status", cmd_status), ("cleanup", cmd_cleanup)):
        p = sub.add_parser(name)
        p.add_argument("graph")
        p.set_defaults(func=func)
    p = sub.add_parser("add")
    p.add_argument("graph")
    p.add_argument("result")
    p.set_defaults(func=cmd_add)
    p = sub.add_parser("prune")
    p.add_argument("graph")
    p.add_argument("ids", nargs="+")
    p.add_argument("--undo", action="store_true")
    p.set_defaults(func=cmd_prune)
    p = sub.add_parser("render")
    p.add_argument("graph")
    p.add_argument("out")
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("serve")
    p.add_argument("graph")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_serve)
    p = sub.add_parser("policy")
    p.add_argument("--vault")
    p.set_defaults(func=cmd_policy)
    p = sub.add_parser("checkout")
    p.add_argument("graph")
    p.add_argument("name")
    p.add_argument("--vault")
    p.set_defaults(func=cmd_checkout)
    p = sub.add_parser("clone")
    p.add_argument("name")
    p.add_argument("--url")
    p.add_argument("--vault")
    p.set_defaults(func=cmd_clone)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
