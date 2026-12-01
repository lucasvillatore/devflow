#!/usr/bin/env python3
"""Close approved knowledge base documents: draft -> active, timestamp today, and an entry in the log.md.

Each document is verified first (kb_verify) as it will be once active, with every section its type requires;
with an error, nothing changes. The log entry goes to the
log.md of the document's context: the nearest folder above it with an index.md, skipping glossary
folders (for a journey or a root term, its own folder). Newest entries go on top.

Usage: python3 kb_close.py --base <path> <document> [<document> ...]
       [--decisions <file>] [--archive-work <work folder>] [--today YYYY-MM-DD]
Documents are paths relative to the base. --decisions takes a file whose "- " lines are the decisions
to record (a work folder's decisions.md). --archive-work moves that work folder to
<base>/.kb/work/archived/<name> <date>/.
"""
import argparse
import datetime
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_base  # noqa: E402
import kb_verify  # noqa: E402

LABELS = {
    "pt-BR": {"closed": "Fechamento", "documents": "Documentos que passaram a ativo", "decisions": "Decisões"},
    "en": {"closed": "Closing", "documents": "Documents moved to active", "decisions": "Decisions"},
}


def log_folder(base, cfg, path):
    glossary = kb_base.folder_of(cfg, "glossary")
    d = os.path.dirname(path)
    while os.path.commonpath([d, base]) == base and d != base:
        if os.path.basename(d) != glossary and os.path.exists(os.path.join(d, "index.md")):
            return d
        d = os.path.dirname(d)
    return os.path.dirname(path)


def add_entry(log, entry):
    if os.path.exists(log):
        text = open(log, encoding="utf-8").read()
        rows = text.split("\n")
        if rows and rows[0].startswith("# "):
            head, rest = rows[0], "\n".join(rows[1:]).lstrip("\n")
            text = f"{head}\n\n{entry}\n{rest}"
        else:
            text = f"{entry}\n{text}"
    else:
        text = f"# Log\n\n{entry}"
    open(log, "w", encoding="utf-8").write(text if text.endswith("\n") else text + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("documents", nargs="+")
    ap.add_argument("--decisions", help="file whose '- ' lines are the decisions to record")
    ap.add_argument("--archive-work", help="work folder to move to .kb/work/archived/")
    ap.add_argument("--today", default=datetime.date.today().isoformat())
    a = ap.parse_intermixed_args()
    base = os.path.abspath(os.path.expanduser(a.base))
    cfg = kb_base.load_config(base)
    statuses = cfg.get("status") or {}
    draft, active = statuses.get("draft"), statuses.get("active")
    labels = LABELS.get(cfg.get("language"), LABELS["en"])

    # Check each document as it will be once active: the full sections of its type, not the draft minimum.
    as_active = {**cfg, "types": {t: {k: v for k, v in (d or {}).items() if k != "draft_sections"}
                                  for t, d in (cfg.get("types") or {}).items()}}
    paths, problems = [], []
    for rel in a.documents:
        path = os.path.normpath(os.path.join(base, rel))
        if not os.path.isfile(path):
            sys.exit(f"not found: {rel}")
        kb_verify.check_file(path, os.path.relpath(path, base), as_active, problems)
        paths.append(path)
    errors = [p for p in problems if p[0] == "ERROR"]
    if errors:
        for _, rel, msg in errors:
            print(f"ERROR {rel}: {msg}")
        sys.exit("nothing closed: fix the errors first")

    closed = {}
    for path in paths:
        fm = kb_base.read_frontmatter(path)
        rel = os.path.relpath(path, base)
        if fm.get("status") != draft:
            print(f"skipped (status is '{fm.get('status')}', not '{draft}'): {rel}")
            continue
        kb_base.set_fields(path, {"status": active, "timestamp": a.today})
        closed.setdefault(log_folder(base, cfg, path), []).append((path, fm.get("title") or os.path.basename(path)[:-3]))
        print(f"active: {rel}")

    decisions = []
    if a.decisions:
        decisions = [line[2:].strip() for line in open(a.decisions, encoding="utf-8") if line.startswith("- ")]
    for folder, docs in closed.items():
        names = ", ".join(f"[{title}]({kb_base.link_to(p, folder)})" for p, title in docs)
        entry = f"## {a.today}\n\n**{labels['closed']}**. {labels['documents']}: {names}.\n"
        if decisions:
            entry += f"\n{labels['decisions']}:\n" + "".join(f"- {d}\n" for d in decisions)
        log = os.path.join(folder, "log.md")
        add_entry(log, entry)
        print(f"log: {os.path.relpath(log, base)}")

    if a.archive_work:
        work = os.path.normpath(os.path.join(base, a.archive_work)) if not os.path.isabs(a.archive_work) else a.archive_work
        if os.path.isdir(work):
            dest = os.path.join(base, ".kb", "work", "archived", f"{os.path.basename(work)} {a.today}")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(work, dest)
            print(f"archived: {os.path.relpath(dest, base)}")


if __name__ == "__main__":
    main()
