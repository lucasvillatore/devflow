#!/usr/bin/env python3
"""Mechanical checks of a knowledge base, driven by <base>/.kb/base.yaml: frontmatter, types, folders, sections,
links, forbidden phrases and terms, the allowed values of a type's `fields`, the tolerance of every invariant (an
`invariants` block), generated indexes and, with a `traceability` block, the traceability of every active document to a
journey (orphan rules and lifecycles, terms cited too little, contexts without rules or lifecycles, journeys' actors).

Usage: python3 kb_verify.py --base <path> [--config <.kb folder>] [--path <relative to the base>]
Output: ERROR and WARN lines per file. Exit code 1 when there is an error.
"""
import argparse
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_base  # noqa: E402
import kb_index  # noqa: E402

try:
    import yaml
except ImportError:
    sys.exit("PyYAML is not installed: pip install pyyaml")

FENCE = re.compile(r"^(```|~~~)")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def split_frontmatter(text):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 4)
    if end == -1:
        return None, text
    return text[4:end], text[end + 4:].lstrip("\n")


def outside_code(body):
    inside = False
    for n, line in enumerate(body.splitlines(), 1):
        if FENCE.match(line.strip()):
            inside = not inside
            continue
        if not inside:
            yield n, line


def headings(body, level=1):
    mark = "#" * level + " "
    return [line[len(mark):].strip() for _, line in outside_code(body) if line.startswith(mark)]


def check_file(path, rel, cfg, problems):
    def error(msg):
        problems.append(("ERROR", rel, msg))

    def warn(msg):
        problems.append(("WARN", rel, msg))

    text = open(path, encoding="utf-8").read()
    fm_text, body = split_frontmatter(text)
    name = os.path.basename(path)
    reserved = cfg.get("reserved", ["index.md", "log.md"])
    statuses = cfg.get("status", {})
    fm = {}

    if name in reserved:
        if fm_text is not None:
            try:
                fm = yaml.safe_load(fm_text) or {}
            except yaml.YAMLError as e:
                fm = None
                error(f"invalid YAML frontmatter (unquoted text with ': '?): {str(e).splitlines()[0]}")
            if fm is not None and not (rel == "index.md" and isinstance(fm, dict) and set(fm) <= {"okf_version"}):
                error(f"{name} cannot have frontmatter (only the root index.md, with okf_version)")
            if not isinstance(fm, dict):
                fm = {}
    else:
        parsed = False
        if fm_text is None:
            error("missing frontmatter")
        else:
            try:
                fm = yaml.safe_load(fm_text) or {}
                parsed = True
            except yaml.YAMLError as e:
                error(f"invalid YAML frontmatter (unquoted text with ': '?): {str(e).splitlines()[0]}")
        if parsed and not isinstance(fm, dict):
            error("frontmatter is not a list of fields (expected `field: value` lines)")
            fm = {}
            parsed = False
        if parsed:
            for field in cfg.get("required_fields", ["type"]):
                if not fm.get(field):
                    error(f"missing required field: {field}")
            types = cfg.get("types", {})
            valid = [t for t, d in types.items() if not (d or {}).get("template_only")]
            doc_type = fm.get("type")
            if doc_type is not None and not isinstance(doc_type, str):
                error(f"type must be a single text value, not {type(doc_type).__name__}")
                doc_type = None
            if doc_type and doc_type not in valid:
                error(f"type '{doc_type}' is not in the configuration ({', '.join(valid)})")
            role = (types.get(doc_type) or {}).get("folder") if doc_type else None
            if role and not kb_base.in_role(rel, role, cfg):
                where = kb_base.folder_of(cfg, role)
                place = f"a '{where}' folder" if role == "glossary" else (
                    f"'{where}/', outside glossary folders" if role == "contexts" else f"'{where}/'")
                error(f"type '{doc_type}' must live in {place}")
            status = fm.get("status")
            if status and status not in statuses.values():
                error(f"status '{status}' is not in the configuration")
            for field, allowed in ((types.get(doc_type) or {}).get("fields") or {}).items():
                value = fm.get(field)
                if value is None:
                    error(f"missing field of type '{doc_type}': {field} ({', '.join(map(str, allowed))})")
                elif value not in allowed:
                    error(f"{field} '{value}' is not one of: {', '.join(map(str, allowed))}")

            template = doc_type
            parts = cfg.get("folders", {}).get("process_parts", []) or []
            parts_template = next((t for t, d in types.items() if (d or {}).get("template_only")), None)
            if parts_template and any(p in rel.split("/")[:-1] for p in parts):
                template = parts_template
            rule = types.get(template) or {}
            required = rule.get("sections", [])
            if status and status == statuses.get("draft") and "draft_sections" in rule:
                required = rule["draft_sections"]
            present = headings(body) + headings(body, 2)
            for s in required:
                if s not in present:
                    error(f"missing required section of template '{template}': # {s}")

    check_invariants(body, fm, cfg, error)

    forbidden = cfg.get("forbidden", {})
    for s in headings(body):
        if s in forbidden.get("sections", []):
            error(f"forbidden section: # {s}")

    quiet = fm.get("type") in cfg.get("no_writing_warnings", [])
    phrases = [] if quiet else [re.compile(f, re.I) for f in forbidden.get("phrases", [])]
    terms = [] if quiet else [re.compile(rf"(?<![\w-]){re.escape(t)}(?![\w-])", re.I)
                              for t in forbidden.get("system_terms", [])]
    for n, line in outside_code(body):
        for f in phrases:
            if f.search(line):
                warn(f"body line {n}: forbidden phrase ({f.pattern}): {line.strip()[:80]}")
        for t in terms:
            m = t.search(line)
            if m:
                warn(f"body line {n}: system term '{m.group(0)}'")
        for target in LINK.findall(line):
            if re.match(r"^[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            if anchor and file_part.endswith(".md") and forbidden.get("anchor_links", True):
                warn(f"body line {n}: anchor link '#{anchor}', link to the file")
            if file_part.endswith(".md"):
                dest = os.path.normpath(os.path.join(os.path.dirname(path), urllib.parse.unquote(file_part)))
                if not os.path.exists(dest):
                    error(f"body line {n}: broken link: {file_part}")


def list_items(lines):
    """The top-level list items of some lines, each with its continuation lines (outside code)."""
    items, inside = [], False
    for line in lines:
        if FENCE.match(line.strip()):
            inside = not inside
            continue
        if inside or not line.strip():
            continue
        if re.match(r"([-*+]|\d+\.)\s", line):
            items.append(line.strip())
        elif items:
            items[-1] += " " + line.strip()
    return items


def check_invariants(body, fm, cfg, error):
    """The `invariants` block of base.yaml: every item of the invariants section ends with a tolerance phrase, and so
    does the text of a document whose field marks it as an invariant (the section text before its first subsection)."""
    inv = cfg.get("invariants") or {}
    tolerances = [re.compile(rf"(?:{p})\s*$") for p in inv.get("tolerance") or []]
    if not tolerances:
        return
    phrases = " or ".join(f"'{p}'" for p in inv["tolerance"])
    if inv.get("section") and inv["section"] in headings(body):
        for item in list_items(section(body, inv["section"])):
            if not any(t.search(item) for t in tolerances):
                error(f"invariant without a tolerance (end it with {phrases}): {item[:80]}")
    rule = inv.get("rule") or {}
    if rule.get("field") and fm.get(rule["field"]) == rule.get("value"):
        lines = section(body, rule.get("section", ""))
        cut = next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))
        text = " ".join(l.strip() for l in lines[:cut] if l.strip())
        if not any(t.search(text) for t in tolerances):
            error(f"{rule['field']} '{rule['value']}': the {rule.get('section')} text must end with a tolerance ({phrases})")


def section(body, name):
    """The lines of a level-1 section (code blocks included), up to the next level-1 heading outside code."""
    out, inside, taking = [], False, False
    for line in body.splitlines():
        if FENCE.match(line.strip()):
            inside = not inside
        if not inside and line.startswith("# "):
            if taking:
                break
            taking = line[2:].strip() == name
            continue
        if taking:
            out.append(line)
    return out


def check_traceability(base, cfg, scope, problems, as_active=()):
    """Every active document exists because a journey needs it (the `traceability` block of base.yaml).
    scope: absolute paths to report on; as_active: paths to check as if already active (kb_close)."""
    tr = cfg.get("traceability")
    if not tr:
        return
    docs = kb_base.documents(base, cfg)
    cited = kb_base.citations(docs, cfg)
    active = (cfg.get("status") or {}).get("active")
    journeys = set(kb_base.types_with_role(cfg, "journeys"))
    rules = set(kb_base.types_with_role(cfg, "contexts"))
    terms = set(kb_base.types_with_role(cfg, "glossary"))
    glossary = kb_base.folder_of(cfg, "glossary")
    contexts_root = os.path.join(base, kb_base.folder_of(cfg, "contexts") or "")
    minimum = int(tr.get("min_term_citations", 2))
    rel = lambda p: os.path.relpath(p, base).replace(os.sep, "/")  # noqa: E731

    def context_of(path):
        """The nearest folder above a document that has a glossary folder: where its terms belong."""
        d = os.path.dirname(path)
        while d.startswith(contexts_root + os.sep):
            if os.path.isdir(os.path.join(d, glossary)) and os.path.basename(d) != glossary:
                return d
            d = os.path.dirname(d)
        return None

    for path, fm in docs.items():
        if path not in scope or not (fm.get("status") == active or path in as_active):
            continue
        kind = fm.get("type")
        error = lambda msg: problems.append(("ERROR", rel(path), msg))  # noqa: E731
        if kind in rules and not any(docs[q].get("type") in journeys for q in cited[path]):
            what = "rule" if kb_base.index_key(cfg, kind) == "rules" else f"'{kind}'"
            error(f"orphan {what}: no journey links to it")
        elif kind in terms:
            if len(cited[path]) < minimum:
                error(f"not a term: cited by {len(cited[path])} document(s), minimum {minimum}; "
                      "explain it in the text that uses it")
            if rel(path).split("/")[0] == glossary:
                places = {context_of(q) for q in cited[path] if q.startswith(contexts_root + os.sep)}
                if len(places) == 1 and None not in places:
                    place = places.pop()
                    problems.append(("WARN", rel(path), f"used only by {rel(place)}: move it to {rel(place)}/{glossary}/"))
        elif kind in journeys:
            actors = fm.get(tr.get("actors_field", "actors")) or []
            actors = [str(a) for a in (actors if isinstance(actors, list) else [actors])]
            if not actors:
                error(f"an active journey lists its actors ({tr.get('actors_field', 'actors')} in the frontmatter)")
            _, body = split_frontmatter(open(path, encoding="utf-8").read())
            steps = [l for l in section(body, tr.get("steps_section", "Steps")) if re.match(r"\s*\d+\.", l)]
            labels = {a.lower() for a in actors}
            for a in actors:
                if not any(f"**{a.lower()}:**" in l.lower() for l in steps):
                    error(f"actor '{a}' appears in no step")
            for line in steps:
                m = re.match(r"\s*(\d+)\.\s*\*\*([^*]+?):\*\*", line)
                if m and m.group(2).strip().lower() in labels:
                    continue
                targets = {os.path.normpath(os.path.join(os.path.dirname(path), urllib.parse.unquote(t.partition("#")[0])))
                           for t in LINK.findall(line)}
                if not any(docs.get(t, {}).get("type") in rules for t in targets):
                    number = re.match(r"\s*(\d+)", line).group(1)
                    error(f"step {number} starts with no declared actor (**<actor>:**) and cites no rule")
            flow = section(body, tr.get("flow_section", "Flow"))
            lanes = sum(1 for l in flow if re.match(r"\s*subgraph\b", l))
            if flow and len(actors) > 1 and lanes < len(actors):
                error(f"the flow has {lanes} lane(s) for {len(actors)} actors: one subgraph per actor")

    if os.path.isdir(contexts_root):
        for root, dirs, names in os.walk(contexts_root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != glossary]
            index = os.path.join(root, "index.md")
            if root == contexts_root or "index.md" not in names or index not in scope:
                continue
            if not any(p.startswith(root + os.sep) and fm.get("type") in rules and glossary not in rel(p).split("/")
                       for p, fm in docs.items()):
                problems.append(("ERROR", rel(index), "context without rules or lifecycles: a context exists to group them"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True)
    ap.add_argument("--config", help="configuration folder (default: <base>/.kb)")
    ap.add_argument("--path", default="", help="file or folder relative to the base")
    a = ap.parse_args()

    base = os.path.abspath(os.path.expanduser(a.base))
    config_dir = os.path.abspath(os.path.expanduser(a.config or os.path.join(base, ".kb")))
    cfg_path = os.path.join(config_dir, "base.yaml")
    if not os.path.exists(cfg_path):
        sys.exit(f"configuration not found: {cfg_path}")
    cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) or {}
    skipped = set(cfg.get("skip_folders", []))

    target = os.path.join(base, a.path)
    if os.path.isfile(target):
        files = [target]
    else:
        files = []
        for root, dirs, names in os.walk(target):
            dirs[:] = [d for d in dirs if not d.startswith(".")
                       and os.path.relpath(os.path.join(root, d), base).replace(os.sep, "/") not in skipped]
            files += [os.path.join(root, n) for n in names if n.endswith(".md")]

    problems = []
    for f in sorted(files):
        check_file(f, os.path.relpath(f, base).replace(os.sep, "/"), cfg, problems)
    scanned = set(files)
    check_traceability(base, cfg, {os.path.normpath(f) for f in files}, problems)
    for index, (current, text) in kb_index.build(base, cfg).items():
        if index in scanned and current != text:
            problems.append(("ERROR", os.path.relpath(index, base).replace(os.sep, "/"),
                             "generated sections out of date: run kb_index.py --base <base>"))

    for level in ("ERROR", "WARN"):
        for lv, rel, msg in problems:
            if lv == level:
                print(f"{lv:5} {rel}: {msg}")
    errors = sum(1 for p in problems if p[0] == "ERROR")
    print(f"\n{len(files)} files, {errors} errors, {len(problems) - errors} warnings")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
