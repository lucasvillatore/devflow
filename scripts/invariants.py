#!/usr/bin/env python3
"""The invariants registry of a workspace: check it, render its review page, apply decisions, write the base, pack scenarios.

The registry is a YAML file in the workspace with `type: Invariants` (format in skills/find-invariants/SKILL.md).
An invariant is named by its base document and its statement ("Store: Two stores never share a code."), never by a
number. Every command reads the registry; only `apply` writes it, and only `base --write` writes the knowledge base.

Usage:
  python3 invariants.py check <registry> [--ready] [--base <path>]
  python3 invariants.py page <registry> [--out <file.html>] [--language en|pt-BR]
  python3 invariants.py apply <registry> <review.json>
  python3 invariants.py base <registry> [--base <path>] [--write]
  python3 invariants.py scenarios <registry> [--base <path>] [--out <file.md>]

check      exits 1 on a registry out of format; --ready also fails on anything still open (to be confirmed, a doubt or a
           hole without a decision); --base also checks every tolerance against the base's `invariants.tolerance`.
page       writes the review page next to the registry; the language comes from the devflow config. A theme file at
           <vault>/devflow/invariants-theme.css, when present, is added after the neutral theme.
apply      takes what "Copy review" on the page gives (an object keyed by invariant or hole) or the challenger's verdicts
           (a list): rewrites, discards and decisions go into the registry; new questions become doubts. Prints a summary.
base       shows what the registry changes in the base: the invariants section of each lifecycle and the rule text of each
           invariant rule. --write writes only the files an approved kb plan covers (kb_plan.py), and lists the others.
scenarios  joins each invariant's base document and statement with its query and test, for the scenario writer. Fails when
           a statement is not in the base yet.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb_base

yaml = kb_base.yaml

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(PLUGIN, "templates", "invariants", "review.html")
TYPE = "Invariants"
TEST_KINDS = ["journey", "concurrency", "time", "provider", "legacy-data"]
PROTECTIONS = ["database", "aggregate", "transaction", "lock", "none"]
STATUSES = ["candidate", "confirmed", "violated", "discarded"]
REQUIRED = ["document", "statement", "tolerance", "why", "example", "technical", "test", "scope", "protection",
            "category", "origin", "guarantee", "status"]
OPTIONAL = ["context", "description", "temporary", "query", "expects", "constraint", "doubt", "review", "discarded_because",
            "replaces"]
HOLE_REQUIRED = ["name", "path", "where", "invariants"]
VERDICTS = ["keep", "rewrite", "discard", "question"]
ORIGINS = ["decided", "fact", "new-question"]
OPEN_DECISIONS = {"", None}
NAMES = {"page": {"en": "invariants.html", "pt-BR": "invariantes.html"},
         "scenarios": {"en": "invariants-pack.md", "pt-BR": "pacote-de-invariantes.md"}}


def key(inv):
    """How an invariant is named everywhere: its base document and its statement."""
    return f"{inv['document']}: {inv['statement']}"


class Dumper(yaml.SafeDumper):
    """Multi-line strings (queries) as literal blocks, so a dump keeps them readable."""


def _represent_str(dumper, value):
    if "\n" in value:
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


Dumper.add_representer(str, _represent_str)


def load(path):
    try:
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        sys.exit(f"{path}: not valid YAML: {e}")
    if data.get("type") != TYPE:
        sys.exit(f"{path}: not an invariants registry (type: {TYPE} missing)")
    data.setdefault("invariants", [])
    data.setdefault("holes", [])
    return data


def dump(data):
    return yaml.dump(data, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=10_000)


def save(path, data):
    tmp = path + ".tmp"
    open(tmp, "w", encoding="utf-8", newline="\n").write(dump(data))
    os.replace(tmp, path)


def problems(data, tolerances=None, ready=False, to_confirm="A confirmar"):
    """Everything out of format (and, with ready, still open) in a registry, as a list of messages."""
    out, keys = [], []
    for n, inv in enumerate(data["invariants"], 1):
        if not isinstance(inv, dict):
            out.append(f"invariant {n}: not a mapping")
            continue
        name = f"{inv.get('document', '?')}: {str(inv.get('statement', '?'))[:60]}"
        out += [f"{name}: unknown field '{f}'" for f in inv if f not in REQUIRED + OPTIONAL]
        out += [f"{name}: missing '{f}'" for f in REQUIRED if inv.get(f) in (None, "", [])]
        if not str(inv.get("guarantee", "")).startswith("constraint"):
            out += [f"{name}: missing '{f}' (only a database constraint goes without)" for f in ("query", "expects")
                    if not inv.get(f)]
        test = inv.get("test") or {}
        if not isinstance(test, dict) or test.get("kind") not in TEST_KINDS or not test.get("how"):
            out.append(f"{name}: test needs kind (one of {TEST_KINDS}) and how")
        if inv.get("protection") and inv["protection"] not in PROTECTIONS:
            out.append(f"{name}: protection '{inv['protection']}' not in {PROTECTIONS}")
        if inv.get("status") and inv["status"] not in STATUSES:
            out.append(f"{name}: status '{inv['status']}' not in {STATUSES}")
        if inv.get("status") == "discarded" and not inv.get("discarded_because"):
            out.append(f"{name}: discarded without discarded_because")
        if inv.get("statement") and not str(inv["statement"]).rstrip().endswith((".", "?", "!")):
            out.append(f"{name}: the statement ends with a period (the tolerance follows it)")
        if not isinstance(inv.get("scope", []), list):
            out.append(f"{name}: scope is a list of concepts")
        if tolerances and inv.get("tolerance") and not any(re.fullmatch(t, inv["tolerance"]) for t in tolerances):
            out.append(f"{name}: tolerance '{inv['tolerance']}' matches none of the base's {tolerances}")
        if inv.get("document") and inv.get("statement"):
            keys.append(key(inv))
        if ready and inv.get("status") != "discarded":
            if to_confirm and to_confirm.lower() in json.dumps(inv, ensure_ascii=False).lower():
                out.append(f"{name}: still has '{to_confirm}'")
            if inv.get("doubt") and (inv.get("review") or {}).get("option") in OPEN_DECISIONS:
                out.append(f"{name}: doubt without a chosen option")
    out += [f"named twice: {k}" for k in sorted({k for k in keys if keys.count(k) > 1})]
    names = []
    for hole in data["holes"]:
        hname = hole.get("name", "?")
        names.append(hname)
        out += [f"hole '{hname}': missing '{f}'" for f in HOLE_REQUIRED if not hole.get(f)]
        out += [f"hole '{hname}': invariant not in the registry: {k}" for k in hole.get("invariants", []) if k not in keys]
        out += [f"hole '{hname}': after for an invariant not in the registry: {k}" for k in (hole.get("after") or {})
                if k not in keys]
        if ready and (hole.get("review") or {}).get("decision") in OPEN_DECISIONS:
            out.append(f"hole '{hname}': no decision")
    out += [f"hole named twice: {h}" for h in sorted({h for h in names if names.count(h) > 1})]
    return out


def base_config(base):
    return kb_base.load_config(base) if base and os.path.exists(os.path.join(base, ".kb", "base.yaml")) else {}


def resolve_base(arg):
    base = arg or kb_base.base_path()
    if not base or not os.path.isdir(base):
        sys.exit("knowledge base not found: pass --base <path>")
    return base


def config_language():
    try:
        path = os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")
        return json.load(open(path, encoding="utf-8")).get("language", "en")
    except (OSError, ValueError):
        return "en"


def page(data, language, theme=""):
    """The review page: the template with the registry as its data block and the Vault theme appended."""
    invs, holes = data["invariants"], data["holes"]
    dom = {key(i): f"i{n}" for n, i in enumerate(invs)}
    hole_dom = {h["name"]: f"h{n}" for n, h in enumerate(holes)}
    concepts = list(dict.fromkeys(c for inv in invs for c in (inv.get("scope") or [])))
    hits, target = {}, {}
    for h in holes:
        for k in h.get("invariants", []):
            hits.setdefault(k, []).append(hole_dom[h["name"]])
        target.update(h.get("after") or {})
    review, out = {}, []
    for inv in invs:
        k = key(inv)
        scope = list(dict.fromkeys(inv.get("scope") or []))
        doubt = {**_options(inv["doubt"]), "chave": dom[k]} if inv.get("doubt") else None
        out.append({
            "id": dom[k], "key": k, "document": inv["document"], "frase": inv["statement"], "tolerancia": inv["tolerance"],
            "porque": inv["why"], "exemplo": inv["example"], "frase_tecnica": inv["technical"],
            "teste": inv["test"]["kind"], "teste_como": inv["test"]["how"],
            "conceito": scope[0] if scope else inv["document"], "conceitos": scope, "entre": len(scope) > 1,
            "escopo": " × ".join(scope), "protecao": inv["protection"],
            "garantia": "database" if str(inv["guarantee"]).startswith("constraint")
            else ("none" if inv["protection"] == "none" else "code"),
            "furos": hits.get(k, []), "alvo": target.get(k), "duvida": doubt, "categoria": inv["category"],
            "temporaria": bool(inv.get("temporary")), "status": inv["status"], "Origem": inv["origin"],
            "Query": (inv.get("query") or "").rstrip(), "Espera": inv.get("expects", ""),
            "Constraint possível": inv.get("constraint", ""), "raw": dump([inv]).rstrip(),
        })
        if inv.get("review"):
            review[dom[k]] = _review_in(inv["review"])
    furos = []
    for h in holes:
        furos.append({"id": hole_dom[h["name"]], "key": h["name"], "nome": h["name"], "desc": h["path"], "onde": h["where"],
                      "invariantes": h.get("invariants", []), "correcao": _options(h) if h.get("options") else None})
        if h.get("review"):
            review[hole_dom[h["name"]]] = _review_in(h["review"])
    payload = {"invs": out, "furos": furos, "concepts": concepts, "revisao": review, "language": language,
               "title": data.get("title") or "", "workspace": data.get("workspace") or "",
               "constraints": data.get("constraints") or [], "questions": data.get("questions") or {},
               "store": "invariants-" + re.sub(r"\W+", "-", data.get("title") or "registry").lower()}
    html = open(TEMPLATE, encoding="utf-8").read()
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    for mark, value in {"/*DATA*/null": data_json, "/*THEME*/": theme.replace("</", "<\\/")}.items():
        if mark not in html:
            sys.exit(f"template without {mark}")
        html = html.replace(mark, value)
    title = re.sub(r"[<>&]", "", data.get("title") or "Invariants")[:80]
    return html.replace("<title>Invariants</title>", f"<title>{title}</title>", 1)


def _options(entry):
    """The page's shape for a fix or a doubt: options flagged with the recommended one."""
    fix = {"risco": entry.get("risk", ""), "duvida": entry.get("question", ""), "achado": entry.get("finding", ""),
           "recomendacao": entry.get("recommendation", ""), "dificuldade": entry.get("difficulty", ""),
           "teste": entry.get("test", ""), "frase_sugerida": entry.get("suggested_statement", ""),
           "query_sugerida": entry.get("suggested_query", ""), "user_decides": bool(entry.get("user_decides"))}
    rec = entry.get("recommended", -1)
    fix["opcoes"] = [{"titulo": o.get("title", ""), "como": o.get("how", ""), "dificuldade": o.get("difficulty", ""),
                      "esforco": o.get("effort", ""), "pros": o.get("pros", ""), "contras": o.get("cons", ""),
                      "recomendada": n == rec} for n, o in enumerate(entry.get("options") or [])]
    return fix


def _review_in(r):
    return {k: v for k, v in {"ok": r.get("reviewed"), "dec": r.get("decision"), "note": r.get("note"),
                              "opcao": r.get("option")}.items() if v}


def apply(data, review):
    """Apply the page's review (dict) or the challenger's verdicts (list). Returns summary lines."""
    by_key = {key(i): i for i in data["invariants"]}
    holes = {h["name"]: h for h in data["holes"]}
    lines = []
    if isinstance(review, dict):
        unknown = []
        for k, r in review.items():
            target = by_key.get(k) or holes.get(k)
            if target is None:
                unknown.append(k)
                continue
            new = {"reviewed": r.get("ok"), "decision": r.get("dec"), "note": r.get("note"), "option": r.get("opcao")}
            target["review"] = {f: v for f, v in {**(target.get("review") or {}), **new}.items() if v not in (None, "")}
        lines.append(f"review: {len(review) - len(unknown)} applied")
        return lines + [f"not in the registry (renamed or removed?): {k}" for k in unknown]
    counts, questions = {}, []
    for v in review:
        k = f"{v.get('document')}: {v.get('statement')}"
        inv = by_key.get(k)
        verdict, origin = v.get("verdict"), v.get("origin")
        if inv is None or verdict not in VERDICTS or (verdict != "keep" and origin not in ORIGINS):
            lines.append(f"skipped (unknown invariant, verdict or origin): {k[:90]}")
            continue
        if verdict == "question" or origin == "new-question":
            inv["doubt"] = {**(inv.get("doubt") or {}), "question": v.get("question") or v.get("evidence", ""),
                            "finding": v.get("evidence", "")}
            inv["doubt"].update({f: v[f] for f in ("options", "recommended", "recommendation") if v.get(f) is not None})
            questions.append(k)
        elif verdict == "rewrite":
            changes = v.get("changes") or {}
            bad = [f for f in changes if f not in REQUIRED + OPTIONAL]
            if bad:
                lines.append(f"skipped rewrite with unknown fields {bad}: {k[:90]}")
                continue
            old_statement = inv["statement"]
            inv.update(changes)
            if inv["statement"] != old_statement:
                inv["replaces"] = [*(inv.get("replaces") or []), old_statement]
            if key(inv) != k:
                _rename(data, k, key(inv))
        elif verdict == "discard":
            inv["status"], inv["discarded_because"] = "discarded", v.get("evidence", "")
        counts[(verdict, origin)] = counts.get((verdict, origin), 0) + 1
    applied = sum(n for (verdict, origin), n in counts.items() if verdict != "keep" and origin != "new-question")
    kept = sum(n for (verdict, _), n in counts.items() if verdict == "keep")
    lines.insert(0, f"applied: {applied} (decided or fact); kept: {kept}; new questions: {len(questions)}")
    return lines + [f"new question: {q}" for q in questions]


def _rename(data, old, new):
    for h in data["holes"]:
        h["invariants"] = [new if k == old else k for k in h.get("invariants", [])]
        if old in (h.get("after") or {}):
            h["after"][new] = h["after"].pop(old)


def plain(text):
    """Text without markdown links and emphasis, for matching a statement against a line of the base."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[*_`]", "", text).strip()


def find_doc(cfg, docs, title):
    glossary = kb_base.types_with_role(cfg, "glossary")
    for path, fm in docs.items():
        if fm.get("type") not in glossary and (fm.get("title") == title or os.path.basename(path)[:-3] == title):
            return path, fm
    return None, None


def plan_base(data, base, cfg):
    """{path: (old text or None, new text)} plus notes, for every document the registry touches."""
    inv_cfg = cfg.get("invariants") or {}
    section = inv_cfg.get("section", "Invariantes")
    rule = inv_cfg.get("rule") or {}
    rule_type = next((t for t, d in (cfg.get("types") or {}).items()
                      if rule.get("field") in ((d or {}).get("fields") or {})), None)
    draft = (cfg.get("status") or {}).get("draft", "draft")
    docs = kb_base.documents(base, cfg)
    by_doc, notes, changes = {}, [], {}
    for inv in data["invariants"]:
        by_doc.setdefault(inv["document"], []).append(inv)
    for title, invs in by_doc.items():
        path, fm = find_doc(cfg, docs, title)
        live = [i for i in invs if i["status"] != "discarded"]
        if path is None:
            if len(live) == 1 and len(live[0]["scope"]) > 1 and rule_type and live[0].get("context"):
                path = os.path.join(base, kb_base.folder_of(cfg, "contexts"), live[0]["context"], f"{title}.md")
                changes[path] = (None, _new_rule(live[0], rule_type, rule, draft))
                notes.append(f"{_rel(base, path)}: new rule; the example has no diagram yet (write it with kb-context)")
            else:
                notes.append(f"'{title}': no document in the base. A lifecycle is written with kb-context; a new "
                             f"invariant rule needs one invariant with two or more concepts in scope and a context")
            continue
        old = open(path, encoding="utf-8").read()
        if rule.get("field") and fm.get(rule["field"]) == rule.get("value"):
            if len(live) != 1:
                notes.append(f"{_rel(base, path)}: an invariant rule holds one statement, the registry has {len(live)}")
                continue
            new = _set_rule_text(old, rule.get("section", "Regra"), f"{live[0]['statement']} {live[0]['tolerance']}")
        else:
            new, outside = _set_invariants(old, section, invs)
            notes += [f"{_rel(base, path)}: line not in the registry, left as is: {line[:90]}" for line in outside]
        if new != old:
            changes[path] = (old, new)
    return changes, notes


def _rel(base, path):
    return os.path.relpath(path, base).replace(os.sep, "/")


def _new_rule(inv, rule_type, rule, draft):
    fm = {"type": rule_type, "title": inv["document"], "description": inv.get("description") or inv["statement"],
          "tags": [], rule["field"]: rule["value"], "status": draft, "timestamp": datetime.date.today().isoformat()}
    head = yaml.dump(fm, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=10_000)
    return (f"---\n{head}---\n\n# {rule.get('section', 'Regra')}\n\n{inv['statement']} {inv['tolerance']}\n\n"
            f"# Exemplo\n\n## {inv['document']}\n\n{inv['example']}\n")


def _section_bounds(rows, name):
    start = next((i for i, r in enumerate(rows) if r.strip() == f"# {name}"), None)
    if start is None:
        return None, None
    end = next((i for i in range(start + 1, len(rows)) if rows[i].startswith("# ")), len(rows))
    return start, end


def _set_rule_text(text, name, sentence):
    rows = text.split("\n")
    start, end = _section_bounds(rows, name)
    if start is None:
        return text
    cut = next((i for i in range(start + 1, end) if rows[i].startswith("## ")), end)
    return "\n".join(rows[:start + 1] + ["", sentence, ""] + rows[cut:])


def _set_invariants(text, name, invs):
    """Replace the registry's lines of the invariants section; keep the others; add the section when missing."""
    rows = text.split("\n")
    start, end = _section_bounds(rows, name)
    items = [r for r in rows[start + 1:end] if r.strip()] if start is not None else []
    wanted = {plain(s): n for n, i in enumerate(invs) for s in [i["statement"], *(i.get("replaces") or [])]}
    done, lines, outside = set(), [], []
    for item in items:
        body = plain(re.sub(r"^[-*+]\s+", "", item))
        hit = next((wanted[s] for s in sorted(wanted, key=len, reverse=True) if body.startswith(s)), None)
        if hit is None:
            lines.append(item)
            outside.append(item)
        elif invs[hit]["status"] != "discarded" and hit not in done:
            lines.append(f"- {invs[hit]['statement']} {invs[hit]['tolerance']}")
            done.add(hit)
    lines += [f"- {i['statement']} {i['tolerance']}" for n, i in enumerate(invs) if n not in done and i["status"] != "discarded"]
    block = ["", *lines, ""]
    if start is None:
        if not lines:
            return text, outside
        anchor = next((i for i, r in enumerate(rows) if r.strip() == "# Fluxo"), None)
        if anchor is None:
            new = rows + ([""] if rows[-1].strip() else []) + [f"# {name}", *block]
        else:
            new = rows[:anchor] + [f"# {name}", *block] + rows[anchor:]
        return "\n".join(new), outside
    return "\n".join(rows[:start + 1] + block + rows[end:]), outside


def _line_ending(path):
    """The line ending a document already uses, so writing it changes only the lines that change."""
    if os.path.exists(path) and "\r\n" in open(path, encoding="utf-8", newline="").read():
        return "\r\n"
    return "\n"


def write_base(base, cfg, changes):
    import kb_plan
    written, blocked = [], []
    for path, (_, new) in changes.items():
        if not kb_plan.covered(base, cfg, os.path.relpath(path, base).replace(os.sep, "/")):
            blocked.append(_rel(base, path))
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8", newline=_line_ending(path)).write(new)
        written.append(_rel(base, path))
    return written, blocked


def scenarios(data, base, cfg):
    """The scenario pack: each invariant's base document joined with its query and test, by statement."""
    docs = kb_base.documents(base, cfg)
    title = data.get("title") or "Invariants"
    out, missing = ["---", "type: InvariantsPack", f"title: {json.dumps(title, ensure_ascii=False)}",
                    f"timestamp: {datetime.date.today().isoformat()}", "---", "", f"# {title}", ""], []
    for inv in data["invariants"]:
        if inv["status"] == "discarded":
            continue
        path, _ = find_doc(cfg, docs, inv["document"])
        if path is None or plain(inv["statement"]) not in plain(open(path, encoding="utf-8").read()):
            missing.append(key(inv))
            continue
        out += [f"## {key(inv)}", "", f"- Base: `{_rel(base, path)}`", f"- Tolerance: {inv['tolerance']}",
                f"- Test: {inv['test']['kind']} — {inv['test']['how']}", f"- Protection: {inv['protection']}"]
        if inv.get("query"):
            out += [f"- Expects: {inv.get('expects', '')}", "", "```sql", inv["query"].rstrip(), "```"]
        out.append("")
    return "\n".join(out), missing


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("registry")
    p.add_argument("--ready", action="store_true")
    p.add_argument("--base")
    p = sub.add_parser("page")
    p.add_argument("registry")
    p.add_argument("--out")
    p.add_argument("--language")
    p = sub.add_parser("apply")
    p.add_argument("registry")
    p.add_argument("review")
    p = sub.add_parser("base")
    p.add_argument("registry")
    p.add_argument("--base")
    p.add_argument("--write", action="store_true")
    p = sub.add_parser("scenarios")
    p.add_argument("registry")
    p.add_argument("--base")
    p.add_argument("--out")
    args = parser.parse_args()
    data = load(args.registry)
    folder = os.path.dirname(os.path.abspath(args.registry))

    if args.cmd == "check":
        cfg = base_config(args.base) if args.base else {}
        found = problems(data, (cfg.get("invariants") or {}).get("tolerance"), args.ready,
                         cfg.get("to_be_confirmed", "A confirmar"))
        print("\n".join(found) or f"ok: {len(data['invariants'])} invariants, {len(data['holes'])} holes")
        sys.exit(1 if found else 0)
    found = problems(data)
    if found:
        sys.exit("registry out of format (run check):\n- " + "\n- ".join(found))
    language = getattr(args, "language", None) or config_language()
    lang = "pt-BR" if language.lower().startswith("pt") else "en"

    if args.cmd == "page":
        vault = kb_base.vault_path()
        theme_file = os.path.join(vault, "devflow", "invariants-theme.css") if vault else ""
        theme = open(theme_file, encoding="utf-8").read() if theme_file and os.path.exists(theme_file) else ""
        out = args.out or os.path.join(folder, NAMES["page"][lang])
        open(out, "w", encoding="utf-8", newline="\n").write(page(data, language, theme))
        print(f"{len(data['invariants'])} invariants, {len(data['holes'])} holes -> {out}")
    elif args.cmd == "apply":
        lines = apply(data, json.load(open(args.review, encoding="utf-8")))
        after = problems(data)
        if after:
            sys.exit("the review leaves the registry out of format; nothing written:\n- " + "\n- ".join(after))
        save(args.registry, data)
        print("\n".join(lines))
    elif args.cmd == "base":
        base = resolve_base(args.base)
        cfg = base_config(base)
        changes, notes = plan_base(data, base, cfg)
        for path, (old, new) in changes.items():
            rel = _rel(base, path)
            print("".join(difflib.unified_diff((old or "").splitlines(True), new.splitlines(True), rel, rel)))
        print("\n".join(notes))
        if not changes:
            print("the base already matches the registry")
        elif args.write:
            written, blocked = write_base(base, cfg, changes)
            print("\n".join([f"written: {w}" for w in written] + [f"no approved kb plan covers it: {b}" for b in blocked]))
            sys.exit(1 if blocked else 0)
        else:
            print(f"{len(changes)} documents change; nothing written (pass --write)")
    elif args.cmd == "scenarios":
        base = resolve_base(args.base)
        text, missing = scenarios(data, base, base_config(base))
        if missing:
            sys.exit("not in the base yet (run base --write):\n- " + "\n- ".join(missing))
        out = args.out or os.path.join(folder, NAMES["scenarios"][lang])
        open(out, "w", encoding="utf-8", newline="\n").write(text)
        print(f"-> {out}")


if __name__ == "__main__":
    main()
