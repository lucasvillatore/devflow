#!/usr/bin/env python3
"""Build the generated sections of the context indexes of a knowledge base, from <base>/.kb/base.yaml.

In each context folder (a folder of the contexts tree, outside glossary folders, holding rules or an
index.md), the `index` configuration names the sections of the index.md:
- rules: every rule document directly in the folder;
- any other key (e.g. lifecycles): the documents of the types whose `index_section` is that key;
- journeys: every journey that links to one of those documents.
Each line follows `index.item` ({title}, {link}, {description}). The rest of the index is left as is.

Usage: python3 kb_index.py --base <path> [--config <.kb folder>] [--check]
--check writes nothing and exits 1 when an index differs from the built one.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_base  # noqa: E402


def context_dirs(base, cfg, docs):
    contexts = kb_base.folder_of(cfg, "contexts")
    glossary = kb_base.folder_of(cfg, "glossary")
    root = os.path.join(base, contexts or "")
    if not contexts or not os.path.isdir(root):
        return []
    rule_types = set(kb_base.types_with_role(cfg, "contexts"))
    with_rules = {os.path.dirname(p) for p, fm in docs.items() if fm.get("type") in rule_types}
    found = []
    for d, dirs, names in os.walk(root):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x != glossary)
        if d == root:
            continue
        if d in with_rules or "index.md" in names:
            found.append(d)
    return found


def build(base, cfg):
    """{index path: (current text or None, built text)} for every context folder with rules or lifecycles."""
    index_cfg = cfg.get("index") or {}
    sections = index_cfg.get("sections") or {}
    item = index_cfg.get("item", "- [{title}]({link}): {description}")
    if not sections:
        return {}
    docs = kb_base.documents(base, cfg)
    rule_types = set(kb_base.types_with_role(cfg, "contexts"))
    journey_types = set(kb_base.types_with_role(cfg, "journeys"))
    journey_links = {p: set(kb_base.links(p)) for p, fm in docs.items() if fm.get("type") in journey_types}

    def line(path, from_dir):
        fm = docs[path]
        return item.format(title=fm.get("title") or os.path.basename(path)[:-3],
                           link=kb_base.link_to(path, from_dir), description=fm.get("description") or "")

    def by_title(paths):
        return sorted(paths, key=lambda p: str(docs[p].get("title") or p).casefold())

    result = {}
    for d in context_dirs(base, cfg, docs):
        listed = by_title(p for p, fm in docs.items() if os.path.dirname(p) == d and fm.get("type") in rule_types)
        if not listed:
            continue
        journeys = by_title(j for j, ls in journey_links.items() if ls & set(listed))
        index = os.path.join(d, "index.md")
        current = open(index, encoding="utf-8").read() if os.path.exists(index) else None
        text = current if current is not None else f"# {os.path.basename(d)}\n"
        for key, heading in sections.items():
            if key != "journeys" and heading:
                text = replace_section(text, heading, [line(p, d) for p in listed
                                                       if kb_base.index_key(cfg, docs[p]["type"]) == key])
        if sections.get("journeys"):
            text = replace_section(text, sections["journeys"], [line(p, d) for p in journeys])
        result[index] = (current, text)
    return result


def replace_section(text, heading, lines):
    """Replace the body of `## heading` with the lines; add the section at the end when it is missing and there are lines."""
    rows = text.split("\n")
    mark = f"## {heading}"
    start = next((i for i, r in enumerate(rows) if r.strip() == mark), None)
    block = [""] + lines + [""] if lines else [""]
    if start is None:
        if not lines:
            return text
        return text.rstrip("\n") + "\n\n" + mark + "\n" + "\n".join(block)
    end = next((i for i in range(start + 1, len(rows)) if rows[i].startswith("## ") or rows[i].startswith("# ")), len(rows))
    tail = rows[end:]
    new = rows[:start + 1] + block + tail
    out = "\n".join(new)
    return out if out.endswith("\n") else out + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--config", help="configuration folder (default: <base>/.kb)")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when an index is out of date")
    a = ap.parse_args()
    base = os.path.abspath(os.path.expanduser(a.base))
    cfg = kb_base.load_config(base, a.config and os.path.abspath(os.path.expanduser(a.config)))
    stale = 0
    for index, (current, text) in sorted(build(base, cfg).items()):
        rel = os.path.relpath(index, base).replace(os.sep, "/")
        if current == text:
            continue
        stale += 1
        if a.check:
            print(f"out of date: {rel}")
        else:
            open(index, "w", encoding="utf-8").write(text)
            print(f"written: {rel}")
    if a.check and stale:
        sys.exit(1)
    if not stale:
        print("indexes up to date")


if __name__ == "__main__":
    main()
