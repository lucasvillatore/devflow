#!/usr/bin/env python3
"""Search the knowledge base by type, tag, actor, status or text, and see who cites whom.

Reads every document of the base on each call (no index file to go stale) and prints JSON: one entry per
matching document with its path (relative to the base), type, title, description, status, tags, actors,
the documents it cites and the documents that cite it (a link, or a term named in the text).

Usage:
  kb_search.py [--base B] [--type T] [--tag X ...] [--actor A ...] [--status S] [--text W] [--dump FILE]

Filters combine (all must match); --tag and --actor may repeat (all must be present); matching ignores case.
--text looks in the title, the description and the body. Without --base, the base is <vault>/knowledge from
~/.config/devflow/config.json. --dump writes the result to FILE instead of printing it.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import kb_base  # noqa: E402


def as_list(value):
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def entries(base):
    cfg = kb_base.load_config(base)
    docs = kb_base.documents(base, cfg)
    cited = kb_base.citations(docs, cfg)
    cites = {p: set() for p in docs}
    for target, sources in cited.items():
        for source in sources:
            cites[source].add(target)
    rel = lambda p: os.path.relpath(p, base).replace(os.sep, "/")  # noqa: E731
    out = []
    for path, fm in docs.items():
        out.append({
            "path": rel(path),
            "type": fm.get("type"),
            "title": fm.get("title"),
            "description": fm.get("description"),
            "status": fm.get("status"),
            "tags": as_list(fm.get("tags")),
            "actors": as_list(fm.get("atores", fm.get("actors"))),
            "cites": sorted(rel(p) for p in cites[path]),
            "cited_by": sorted(rel(p) for p in cited[path]),
            "_body": kb_base.body_text(path),
        })
    return sorted(out, key=lambda e: (str(e["type"]), str(e["title"])))


def matches(entry, a):
    low = lambda values: {v.lower() for v in values}  # noqa: E731
    if a.type and str(entry["type"]).lower() != a.type.lower():
        return False
    if a.status and str(entry["status"]).lower() != a.status.lower():
        return False
    if a.tag and not {t.lower() for t in a.tag} <= low(entry["tags"]):
        return False
    if a.actor and not {t.lower() for t in a.actor} <= low(entry["actors"]):
        return False
    if a.text:
        haystack = " ".join([str(entry["title"]), str(entry["description"]), entry["_body"]]).lower()
        if a.text.lower() not in haystack:
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base")
    ap.add_argument("--type")
    ap.add_argument("--tag", action="append")
    ap.add_argument("--actor", action="append")
    ap.add_argument("--status")
    ap.add_argument("--text")
    ap.add_argument("--dump")
    a = ap.parse_args()
    base = os.path.abspath(os.path.expanduser(a.base)) if a.base else kb_base.base_path()
    if not base or not os.path.exists(os.path.join(base, ".kb", "base.yaml")):
        sys.exit("kb_search: no knowledge base found (pass --base or run /devflow:setup)")
    found = [{k: v for k, v in e.items() if k != "_body"} for e in entries(base) if matches(e, a)]
    text = json.dumps(found, indent=2, ensure_ascii=False)
    if a.dump:
        with open(a.dump, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
        print(f"{len(found)} documents written to {a.dump}")
    else:
        print(text)


if __name__ == "__main__":
    main()
