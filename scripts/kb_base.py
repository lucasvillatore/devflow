#!/usr/bin/env python3
"""Shared helpers of the kb scripts: configuration, frontmatter, documents, folder roles and links.

Not a command. Imported by kb_verify.py, kb_index.py, kb_close.py, kb_plan.py and kb_guard.py.
"""
import os
import re
import sys
import urllib.parse

try:
    import yaml
except ImportError:
    sys.exit("PyYAML is not installed: pip install pyyaml")

FENCE = re.compile(r"^(```|~~~)")
LINK = re.compile(r"\]\(([^)\s]+)\)")
ROLES = ("journeys", "contexts", "glossary")


def load_config(base, config_dir=None):
    config_dir = config_dir or os.path.join(base, ".kb")
    path = os.path.join(config_dir, "base.yaml")
    if not os.path.exists(path):
        sys.exit(f"configuration not found: {path}")
    return yaml.safe_load(open(path, encoding="utf-8")) or {}


def split_frontmatter(text):
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 4)
    if end == -1:
        return None, text
    return text[4:end], text[end + 4:].lstrip("\n")


def read_frontmatter(path):
    """The frontmatter of a file as a dict, or {} when it is missing or invalid."""
    fm_text, _ = split_frontmatter(open(path, encoding="utf-8").read())
    if fm_text is None:
        return {}
    try:
        fm = yaml.safe_load(fm_text) or {}
    except yaml.YAMLError:
        return {}
    return fm if isinstance(fm, dict) else {}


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


def links(path):
    """Resolved absolute paths of the local .md links in a file's body (outside code)."""
    _, body = split_frontmatter(open(path, encoding="utf-8").read())
    found = []
    for _, line in outside_code(body):
        for target in LINK.findall(line):
            if re.match(r"^[a-z]+:", target):
                continue
            file_part = target.partition("#")[0]
            if file_part.endswith(".md"):
                found.append(os.path.normpath(os.path.join(os.path.dirname(path), urllib.parse.unquote(file_part))))
    return found


def body_text(path):
    """The body of a document, without frontmatter and without code blocks."""
    _, body = split_frontmatter(open(path, encoding="utf-8").read())
    return "\n".join(line for _, line in outside_code(body or ""))


def mentions(title, text):
    """Whether the text names the title as a whole word, singular or plural (s/es), ignoring case."""
    return re.search(r"(?<!\w)" + re.escape(title) + r"(?:s|es)?(?!\w)", text, re.I) is not None


def citations(docs, cfg):
    """{document: set of documents that cite it}: a link to it, or, for a term (glossary role), its title
    named in the other document's title or body. Built from documents(base, cfg)."""
    terms = set(types_with_role(cfg, "glossary"))
    texts = {p: body_text(p) for p in docs}
    cited = {p: set() for p in docs}
    for p in docs:
        for target in links(p):
            if target in cited and target != p:
                cited[target].add(p)
    for p, fm in docs.items():
        if fm.get("type") in terms and isinstance(fm.get("title"), str):
            for q, other in docs.items():
                if q != p and (mentions(fm["title"], texts[q]) or mentions(fm["title"], str(other.get("title") or ""))):
                    cited[p].add(q)
    return cited


def link_to(target_abs, from_dir_abs):
    """Relative, percent-encoded markdown link from a folder to a file."""
    return urllib.parse.quote(os.path.relpath(target_abs, from_dir_abs).replace(os.sep, "/"))


def folder_of(cfg, role):
    return (cfg.get("folders") or {}).get(role)


def in_role(rel, role, cfg):
    """Whether a path relative to the base lives where documents of a folder role live."""
    dirs = os.path.normpath(rel).split(os.sep)[:-1]
    glossary = folder_of(cfg, "glossary")
    if role == "journeys":
        return bool(dirs) and dirs[0] == folder_of(cfg, "journeys")
    if role == "contexts":
        return bool(dirs) and dirs[0] == folder_of(cfg, "contexts") and glossary not in dirs
    if role == "glossary":
        return glossary in dirs
    return True


def types_with_role(cfg, role):
    return [t for t, d in (cfg.get("types") or {}).items() if (d or {}).get("folder") == role]


def index_key(cfg, doc_type):
    """The `index.sections` key that lists a contexts type in its context index: its `index_section`, or rules."""
    return ((cfg.get("types") or {}).get(doc_type) or {}).get("index_section", "rules")


def walk_docs(base, cfg, start=""):
    """Every .md file under start (relative to the base), skipping dot folders and skip_folders."""
    skipped = set(cfg.get("skip_folders", []))
    target = os.path.join(base, start)
    if os.path.isfile(target):
        return [target]
    files = []
    for root, dirs, names in os.walk(target):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and os.path.relpath(os.path.join(root, d), base).replace(os.sep, "/") not in skipped)
        files += [os.path.join(root, n) for n in sorted(names) if n.endswith(".md")]
    return files


def documents(base, cfg):
    """Non-reserved documents of the base: {absolute path: frontmatter}."""
    reserved = set(cfg.get("reserved", ["index.md", "log.md"]))
    docs = {}
    for p in walk_docs(base, cfg):
        if os.path.basename(p) in reserved:
            continue
        fm = read_frontmatter(p)
        if not isinstance(fm.get("type"), str):
            fm["type"] = None
        docs[p] = fm
    return docs


def set_fields(path, values):
    """Replace (or add) top-level fields of a file's frontmatter, keeping every other line as is."""
    text = open(path, encoding="utf-8").read()
    fm_text, body = split_frontmatter(text)
    if fm_text is None:
        raise ValueError(f"{path}: no frontmatter")
    lines = fm_text.split("\n")
    for field, value in values.items():
        pattern = re.compile(rf"^{re.escape(field)}:")
        for i, line in enumerate(lines):
            if pattern.match(line):
                lines[i] = f"{field}: {value}"
                break
        else:
            lines.append(f"{field}: {value}")
    open(path, "w", encoding="utf-8").write("---\n" + "\n".join(lines) + "\n---\n" + ("\n" if body else "") + body)


KNOWLEDGE = "knowledge"


def base_path(vault=None):
    """The knowledge base of the Vault: <vault>/knowledge, or None without a Vault."""
    vault = vault or vault_path()
    return os.path.join(vault, KNOWLEDGE) if vault else None


def vault_path():
    """The Vault from ~/.config/devflow/config.json, or None."""
    import json
    config = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
    try:
        vault = json.load(open(config, encoding="utf-8")).get("vault")
    except (OSError, ValueError):
        return None
    return os.path.abspath(os.path.expanduser(vault)) if vault else None
