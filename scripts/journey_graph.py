#!/usr/bin/env python3

import argparse
import collections
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import projects  # noqa: E402

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(PLUGIN, "templates", "explore", "viewer.html")
USAGE = """The exploration of kb-explore: a breadth-first search through the code, one entry point per node, and the
review page where the user cuts branches of the search and reviews the journey it found.

A node is an entry point of a flow (a route, a screen, a queue consumer, a job, a command), never a file or a
function. Everything lives in one exploration folder of the workspace: graph.json (this script), results/ (one
file per visited node, from the journey-tracer agent), journey.json (the journey for review, written by the skill)
and review.json (the user's review, copied by the skill from the page). Formats: references/exploration.md.
Standard library only.

Usage:
  journey_graph.py init     <graph.json> --title T --explanation E --label L --repo R [--kind K] [--flow A]
                            [--mode open|scoped] [--scope REPO ...] [--max-nodes 80] [--max-outside 2]
                            [--until TEXT] [--max-depth N] [--stop-repo REPO ...] [--skip-kind KIND ...]
                            [--focus TEXT] [--target TEXT]
  journey_graph.py start    <graph.json> --flow B --label L --repo R [--kind K] [--no-scope]
                            another starting point, for comparing flows that update the same target
  journey_graph.py next     <graph.json>          JSON list of the frontier nodes of the lowest level ([] when done)
  journey_graph.py add      <graph.json> <result.json>   merge one tracer result
  journey_graph.py prune    <graph.json> [<id> ...] [--undo | --exact]
                            cut a branch: the node and everything reachable only through it leave the search;
                            --exact makes the given ids the whole set of cuts (as the page keeps them)
  journey_graph.py status   <graph.json>          one progress line
  journey_graph.py render   <graph.json> <out.html> [--open]
                            the page (graph, journey.json and review.json inline): publish it as an Artifact with the
                            db capability, where cuts and the review are kept, or open it locally (kept in the browser)
  journey_graph.py link     <graph.json> <url>    record the Artifact URL of the page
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

Stop conditions: the goal of the explanation and --until (a business condition the tracer judges: "until_met")
stop the search after the node that meets them; --stop-repo does the same on reaching a repository; --max-depth
stops at a level; --skip-kind never enters nodes of a kind (e.g. queue).

Node status: frontier, visited, no-access, out-of-scope, capped, external, after-goal, depth-limit, skipped, pruned
(a frontier node cut before its visit). A visited node inside a cut branch keeps its status and gets "cut": true.
Every node has a short number (N1, N2...) that prune and add accept in place of its id; with several starts, every
node lists the flows that reach it ("flows").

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
    tmp = f"{path}.{os.getpid()}.tmp"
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


def new_node(graph, node_id, label, repo, kind, level, status, parent, reason, outside, evidence=""):
    graph["seq"] = graph.get("seq", 0) + 1
    node = {"id": node_id, "num": f"N{graph['seq']}", "label": label, "repo": repo, "kind": kind, "level": level,
            "status": status, "parent": parent, "reason": reason, "outside": outside}
    if evidence:
        node["evidence"] = evidence
    graph["nodes"][node_id] = node
    event(graph, node_id, status)
    return node


def entry_status(graph, kind):
    return "skipped" if kind in graph["stop"]["skip_kinds"] else "frontier"


def cmd_init(args):
    if os.path.exists(args.graph):
        sys.exit(f"{args.graph} already exists")
    if args.mode == "scoped" and not args.scope:
        args.scope = [args.repo]
    graph = {
        "id": f"{slug(args.title)[:40]}-{uuid.uuid4().hex[:6]}",
        "title": args.title, "explanation": args.explanation, "mode": args.mode, "scope": args.scope or [],
        "max_nodes": args.max_nodes, "max_outside": args.max_outside,
        "stop": {"until": args.until or "", "max_depth": args.max_depth, "repos": args.stop_repo or [],
                 "skip_kinds": args.skip_kind or []},
        "focus": args.focus or "", "target": args.target or "",
        "start": None, "starts": [], "pruned": [], "repos": {}, "nodes": {}, "edges": [], "events": [], "seq": 0,
    }
    node_id = add_start(graph, args.flow, args.label, args.repo, args.kind)
    save(args.graph, graph)
    print(node_id)


def add_start(graph, flow, label, repo, kind):
    if any(s["flow"] == flow for s in graph["starts"]):
        sys.exit(f"flow {flow!r} already has a start")
    node_id = slug(repo, label)
    if node_id not in graph["nodes"]:
        new_node(graph, node_id, label, repo, kind, 0, "frontier", None, "start", 0)
    graph["starts"].append({"flow": flow, "node": node_id})
    graph["start"] = graph["start"] or node_id
    recompute(graph)
    return node_id


def cmd_start(args):
    with lock(args.graph):
        graph = load(args.graph)
        node_id = add_start(graph, args.flow, args.label, args.repo, args.kind)
        if args.mode_scope and graph["mode"] == "scoped" and args.repo not in graph["scope"]:
            graph["scope"].append(args.repo)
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


def target_status(graph, parent, to, outside, kind):
    if parent.get("goal"):
        return "after-goal"
    if to.get("external"):
        return "external"
    stop = graph["stop"]
    if kind in stop["skip_kinds"]:
        return "skipped"
    if stop["max_depth"] is not None and parent["level"] + 1 > stop["max_depth"]:
        return "depth-limit"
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
    node = graph["nodes"].get(resolve(graph, result.get("node", "")))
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
    for key in ("step", "rules", "variants", "terms", "findings", "notes"):
        if key in result:
            node[key] = result[key]
    reasons = [r for r, hit in (("goal", result.get("goal_reached")), ("until", result.get("until_met")),
                                ("stop-repo", node["repo"] in graph["stop"]["repos"])) if hit]
    node["goal"] = bool(reasons)
    if reasons:
        node["stop_reason"] = reasons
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
        kind = to.get("kind", edge.get("kind", "call"))
        outside = 0 if in_scope(graph, to.get("repo")) else node["outside"] + 1
        new_status = target_status(graph, node, to, outside, kind)
        new_node(graph, target_id, to["label"], to.get("repo"), kind, node["level"] + 1, new_status, node["id"],
                 f"{edge.get('kind', 'call')}: {edge.get('label', '')}".strip(": "), outside, edge.get("evidence", ""))
        added += new_status == "frontier"
    recompute(graph)
    return {"node": node["id"], "num": node["num"], "status": status, "goal": node["goal"], "new_in_frontier": added}


def recompute(graph):
    cuts = set(graph.get("pruned", []))
    out = collections.defaultdict(list)
    for e in graph["edges"]:
        out[e["from"]].append(e["to"])
    flows = collections.defaultdict(set)
    for start in graph["starts"]:
        todo, seen = ([start["node"]] if start["node"] not in cuts else []), set()
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            flows[current].add(start["flow"])
            todo.extend(t for t in out[current] if t not in cuts and t in graph["nodes"])
    for node in graph["nodes"].values():
        cut = node["id"] not in flows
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
        if len(graph["starts"]) > 1:
            node["flows"] = sorted(flows.get(node["id"], set()))


def resolve(graph, ref):
    if ref in graph["nodes"]:
        return ref
    match = [n["id"] for n in graph["nodes"].values() if n.get("num", "").lower() == str(ref).lower()]
    return match[0] if match else ref


def prune(graph, ids, undo=False, exact=False):
    ids = [resolve(graph, i) for i in ids]
    unknown = [i for i in ids if i not in graph["nodes"]]
    if unknown:
        raise ValueError(f"unknown node(s): {', '.join(unknown)}")
    current = set(graph.get("pruned", []))
    graph["pruned"] = sorted(set(ids) if exact else current - set(ids) if undo else current | set(ids))
    recompute(graph)


def cmd_prune(args):
    with lock(args.graph):
        graph = load(args.graph)
        try:
            prune(graph, args.ids, args.undo, args.exact)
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


def cmd_link(args):
    with lock(args.graph):
        graph = load(args.graph)
        graph["artifact"] = args.url
        save(args.graph, graph)
    print(args.url)


def cmd_status(args):
    graph = load(args.graph)
    front = frontier(graph)
    c = counts(graph)
    level = front[0]["level"] if front else max(n["level"] for n in graph["nodes"].values())
    rest = ", ".join(f"{v} {k}" for k, v in sorted(c.items()) if k not in ("visited", "frontier"))
    print(f"[level {level}] {c.get('visited', 0)} visited, {c.get('frontier', 0)} in the frontier"
          + (f", {rest}" if rest else "") + ("" if front else " - done"))


def page_data(graph_path):
    return {"graph": load(graph_path), "journey": load(sibling(graph_path, "journey.json"), {}),
            "review": load(sibling(graph_path, "review.json"), {}), "language": config().get("language", "en")}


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
    html = page(page_data(args.graph))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(html)
    print(os.path.abspath(args.out))
    if args.open:
        open_in_browser(args.out)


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
    p.add_argument("--flow", default="A")
    p.add_argument("--until")
    p.add_argument("--max-depth", type=int)
    p.add_argument("--stop-repo", nargs="*")
    p.add_argument("--skip-kind", nargs="*")
    p.add_argument("--focus")
    p.add_argument("--target")
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("start")
    p.add_argument("graph")
    p.add_argument("--flow", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--kind", default="entry")
    p.add_argument("--no-scope", dest="mode_scope", action="store_false")
    p.set_defaults(func=cmd_start)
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
    p.add_argument("ids", nargs="*")
    p.add_argument("--undo", action="store_true")
    p.add_argument("--exact", action="store_true")
    p.set_defaults(func=cmd_prune)
    p = sub.add_parser("render")
    p.add_argument("graph")
    p.add_argument("out")
    p.add_argument("--open", action="store_true")
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("link")
    p.add_argument("graph")
    p.add_argument("url")
    p.set_defaults(func=cmd_link)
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
