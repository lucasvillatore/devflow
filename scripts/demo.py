#!/usr/bin/env python3
import argparse
import copy
import hashlib
import html
import json
import os
import re
import shutil
import sys
from html.parser import HTMLParser

USAGE = """Python core of /devflow:demo (contract: references/demo.md). Standard library only.

  demo.py init     --dir <demo dir> [--lang en|pt-BR]
  demo.py check    --dir <demo dir> [--static] [--changed]
  demo.py state    --dir <demo dir>
  demo.py build    --dir <demo dir> [--open]
  demo.py secrets  --dir <demo dir> [--domain <internal domain>]... [--allow <value>]...
  demo.py changed  --dir <demo dir> [--json]
  demo.py package  --dir <demo dir> [--changed]
  demo.py review-answer --dir <demo dir> --input <file of JSON lines {step, path, item, problem, fix, severity}>

check --static validates script.json and screens/ without a browser, writes check/report.json and check/states.json
(the canonical state of every point of every path, as {address: state}) and exits 1 on any error. Without --static it
builds demo.html and calls demo_browser.run (scripts/demo_browser.py) when it exists; without a browser the report
says in its first line that nobody saw the demo. A finding reads "[rule] step 'x', field: message".
state_at() is the reference of window.demo.state() in the engine (references/demo.md, "The state")."""

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TEMPLATES = os.path.join(ROOT, "templates", "demo")

DEFAULT_LIMITS = {
    "steps_min": 15, "steps_max": 20, "step_ms_max": 6000, "paths_max": 8, "narration_max": 110,
    "note_max": 160, "title_max": 30, "chapter_title_max": 20, "screen_lines_max": 12, "choices_max": 3,
    "origin_max": 16, "explain_max": 80,
}
MOMENT_TYPES = {
    "agent": ({"text"}, set()), "terminal": ({"line"}, set()), "focus": ({"target"}, set()),
    "show": ({"target"}, set()), "hide": ({"target"}, set()), "mark": ({"target", "state"}, set()),
    "text": ({"target", "text"}, set()), "collect": ({"from", "line"}, {"agent"}),
    "decide": ({"target", "evidence", "label", "why"}, set()),
    "classify": ({"item", "title", "options", "chosen", "reason"}, {"label_text"}), "wait": (set(), set()),
}
TERMINAL_KINDS = ("request", "call", "result", "refusal", "question", "done")
DECIDE_KINDS = ("confirms", "diverges", "test", "neutral")
LAYOUTS = ("screen", "split", "memory")
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-☄☇-⛿✀-✒✕✖✙-➿"
                   "⭐⭕️‍]")
TERMINAL_LINES = 12
VOID = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
FOCUSABLE_TAGS = {"button", "input", "select", "textarea"}


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def load_durations(template_dir=None):
    return read_json(os.path.join(template_dir or TEMPLATES, "durations.json"))


def load_labels(lang, template_dir=None):
    return read_json(os.path.join(template_dir or TEMPLATES, "labels.json")).get(lang)


class Report:
    def __init__(self):
        self.errors, self.warnings, self.seen = [], [], set()

    def add(self, severity, rule, step, field, message):
        key = (severity, rule, step, field, message)
        if key in self.seen:
            return
        self.seen.add(key)
        item = {"rule": rule, "step": step, "field": field, "message": message}
        (self.errors if severity == "error" else self.warnings).append(item)

    def error(self, rule, step, field, message):
        self.add("error", rule, step, field, message)

    def warn(self, rule, step, field, message):
        self.add("warning", rule, step, field, message)


def format_finding(item, severity="error"):
    where = f"step '{item['step']}'" if item["step"] else "script"
    field = f", {item['field']}" if item["field"] else ""
    return f"{severity} [{item['rule']}] {where}{field}: {item['message']}"


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip()


class ScreenParser(HTMLParser):
    def __init__(self, sid, report):
        super().__init__(convert_charrefs=True)
        self.sid, self.report = sid, report
        self.stack, self.targets, self.lines, self.visible = [], {}, 0, []
        self.in_style = self.in_script = False
        self.style_text = []

    def bad(self, rule, message):
        self.report.error(rule, None, f"screens/{self.sid}", message)

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "style":
            self.in_style = True
        if tag == "script":
            self.in_script = True
            self.bad("screen_script", "<script> is not allowed in a screen")
        if tag == "img":
            self.bad("screen_img", "<img> is not allowed: draw it with HTML, CSS or inline SVG")
        if tag == "iframe":
            self.bad("screen_iframe", "<iframe> is not allowed")
        if tag == "link":
            self.bad("screen_link", "<link> is not allowed")
        expand = "data-expand" in a
        for name, value in a.items():
            if name.startswith("on"):
                self.bad("screen_on_attr", f"event attribute '{name}' is not allowed")
            problem = external_attr_problem(name, value)
            if problem:
                self.bad("screen_external_ref", problem)
            if name != "style" and not plain_attr(name):
                for kind, message in css_reference_problems(value, False):
                    self.bad("screen_url" if kind == "url" else "screen_image_set", message)
            if name == "style":
                check_declarations(value, self.bad)
        if (tag == "a" and "href" in a) or tag in FOCUSABLE_TAGS or "tabindex" in a or "contenteditable" in a:
            if not expand:
                self.bad("screen_focusable", f"<{tag}> can take keyboard focus: only data-expand elements may")
        for token in (a.get("id", "") + " " + a.get("class", "")).split():
            if token.startswith("demo-"):
                self.bad("screen_demo_prefix", f"id or class '{token}' starts with 'demo-', reserved for the engine")
        if "data-line" in a:
            self.lines += 1
        record = None
        if "data-target" in a:
            name = a["data-target"]
            if name in self.targets:
                self.bad("screen_target_duplicate", f"data-target=\"{name}\" appears twice")
            record = {"name": name, "text": [], "copy": a.get("data-copy"), "expand": expand,
                      "initial_hidden": a.get("data-initial") == "hidden"}
            self.targets.setdefault(name, record)
        if tag not in VOID:
            self.stack.append((tag, record))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()
        if tag == "style":
            self.in_style = False
        if tag == "script":
            self.in_script = False

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False
        if tag == "script":
            self.in_script = False
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.in_style:
            self.style_text.append(data)
            return
        if self.in_script:
            return
        self.visible.append(data)
        for _, record in self.stack:
            if record is not None:
                record["text"].append(data)


def parse_screen(sid, text, report):
    parser = ScreenParser(sid, report)
    parser.feed(text)
    parser.close()
    for record in parser.targets.values():
        record["text"] = norm("".join(record["text"]))
    css = "\n".join(parser.style_text)
    scope_css(css, sid, lambda rule, msg: report.error(rule, None, f"screens/{sid}", msg))
    visible = norm(" ".join(parser.visible))
    if EMOJI.search(visible):
        report.error("emoji", None, f"screens/{sid}", "emoji in visible text")
    return {"id": sid, "targets": parser.targets, "lines": parser.lines, "visible": visible}


EXTERNAL_VALUE = re.compile(r"^\s*(?:https?:|//|data:|file:|ftp:|javascript:)", re.I)
REF_ATTRS = {"href", "src", "xlink:href", "poster", "srcset", "background", "data", "action", "formaction", "ping",
             "manifest", "longdesc", "archive", "codebase", "cite", "usemap", "icon", "profile"}
TEXT_ATTRS = {"title", "alt", "placeholder", "label", "summary", "abbr", "lang", "dir", "id", "class", "name"}


URL_CALL = re.compile(r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)\"']*))\s*\)", re.I)
QUOTED = re.compile(r"\"([^\"]*)\"|'([^']*)'")


def plain_attr(name):
    name = name.lower()
    return name.startswith(("on", "data-", "aria-", "xmlns")) or name in TEXT_ATTRS or name == "itemtype"


def target_ok(target, allow_data):
    text = target.strip().lower()
    return text.startswith("#") or (allow_data and text.startswith("data:"))


def image_set_bodies(text):
    bodies = []
    for m in re.finditer(r"image-set\(", text, re.I):
        depth, i, quote = 1, m.end(), None
        while i < len(text) and depth:
            ch = text[i]
            if quote:
                if ch == "\\":
                    i += 1
                elif ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        bodies.append(text[m.end():i - 1] if depth == 0 else text[m.end():])
    return bodies


def css_reference_problems(text, allow_data):
    flat = css_unescape(strip_css_comments(text))
    problems = []
    found = list(URL_CALL.finditer(flat))
    if len(found) != len(re.findall(r"url\s*\(", flat, re.I)):
        problems.append(("url", "an unreadable url( call"))
    for m in found:
        target = next(g for g in m.groups() if g is not None).strip()
        if not target_ok(target, allow_data):
            note = ": data: is an image through another door" if target.lower().startswith("data:") else ""
            problems.append(("url", f"url({target[:40]}) points outside the page{note}"))
    for body in image_set_bodies(flat):
        targets = [a or b for a, b in QUOTED.findall(body)]
        targets += [next(g for g in m.groups() if g is not None) for m in URL_CALL.finditer(body)]
        if not targets:
            problems.append(("image-set", "an image-set( with no readable target"))
        for target in targets:
            if not target_ok(target, allow_data):
                problems.append(("image-set", f"image-set( points at '{target.strip()[:40]}', outside the page"))
    return problems


def external_attr_problem(name, value):
    name = name.lower()
    if name == "style" or plain_attr(name):
        return None
    text = (value or "").strip()
    if name in REF_ATTRS:
        return None if not text or text.startswith("#") else f"{name}=\"{text[:40]}\" points outside the page"
    if EXTERNAL_VALUE.match(text):
        return f"{name}=\"{text[:40]}\" points outside the page"
    return None


def css_unescape(text):
    text = re.sub(r"\\([0-9a-fA-F]{1,6})\s?", lambda m: chr(min(int(m.group(1), 16), 0x10FFFF)) if int(m.group(1), 16) else "", text)
    return re.sub(r"\\(.)", r"\1", text, flags=re.S)


def strip_css_comments(css):
    out, i, quote = [], 0, None
    while i < len(css):
        ch = css[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < len(css):
                out.append(css[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif css.startswith("/*", i):
            end = css.find("*/", i + 2)
            i = len(css) if end < 0 else end + 1
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def scan_unquoted(css, i, chars):
    quote = None
    while i < len(css):
        ch = css[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch in chars:
            return i
        i += 1
    return len(css)


def split_top(text, sep):
    parts, depth, quote, current, i = [], 0, None, [], 0
    while i < len(text):
        ch = text[i]
        if quote:
            current.append(ch)
            if ch == "\\" and i + 1 < len(text):
                current.append(text[i + 1])
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            current.append(ch)
        elif ch in "([":
            depth += 1
            current.append(ch)
        elif ch in ")]":
            depth -= 1
            current.append(ch)
        elif ch == sep and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    parts.append("".join(current))
    return parts


def block_end(css, i):
    depth = 1
    while i < len(css):
        i = scan_unquoted(css, i, "{}")
        if i >= len(css):
            break
        depth += 1 if css[i] == "{" else -1
        if depth == 0:
            return i
        i += 1
    return len(css)


def check_declarations(body, bad):
    flat = re.sub(r"\s+", "", css_unescape(strip_css_comments(body)).lower())
    if "position:fixed" in flat:
        bad("screen_position_fixed", "position: fixed is not allowed in a screen")
    if re.search(r"(^|;)animation[a-z-]*:", flat):
        bad("screen_animation", "animation is not allowed in a screen")
    if re.search(r"(^|;)transition[a-z-]*:", flat):
        bad("screen_transition", "transition is not allowed in a screen")
    for kind, message in css_reference_problems(body, False):
        bad("screen_url" if kind == "url" else "screen_image_set", message)
    if "@import" in flat:
        bad("screen_import", "@import is not allowed in a screen")


def scope_css(css, sid, bad):
    css = strip_css_comments(css)
    out, i = [], 0
    prefix = f'[data-screen="{sid}"] '
    while i < len(css):
        if css[i].isspace():
            i += 1
            continue
        if css[i] == "@":
            j = scan_unquoted(css, i, "{;")
            prelude = css[i:j].strip()
            name = prelude.split()[0].lower() if prelude.split() else "@"
            if j >= len(css) or css[j] == ";":
                if name == "@import":
                    bad("screen_import", "@import is not allowed in a screen")
                else:
                    bad("screen_at_rule", f"{name} is not supported in a screen")
                i = j + 1
                continue
            end = block_end(css, j + 1)
            inner = css[j + 1:end]
            if name in ("@media", "@supports"):
                if "prefers-color-scheme" in prelude.lower():
                    bad("screen_color_scheme", "prefers-color-scheme is not allowed: the demo has a light theme only")
                out.append(f"{prelude}{{{scope_css(inner, sid, bad)}}}")
            elif "keyframes" in name:
                bad("screen_keyframes", "@keyframes is not allowed in a screen")
            else:
                bad("screen_at_rule", f"{name} is not supported in a screen")
            i = end + 1
            continue
        j = scan_unquoted(css, i, "{")
        if j >= len(css):
            break
        end = block_end(css, j + 1)
        body = css[j + 1:end]
        scoped = []
        for selector in split_top(css[i:j], ","):
            selector = selector.strip()
            if not selector:
                continue
            if selector.lower() in ("*", "html", "body", ":root"):
                bad("screen_selector_global", f"the selector '{selector}' on its own would style the whole page")
            if re.search(r"[#.]demo-", selector):
                bad("screen_demo_prefix", f"the selector '{selector}' uses an id or class starting with 'demo-'")
            scoped.append(prefix + selector)
        check_declarations(body, bad)
        out.append(f"{','.join(scoped)}{{{body.strip()}}}")
        i = end + 1
    return "".join(out)


def strings(node, path=""):
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from strings(v, f"{path}.{k}" if path else k)
    elif isinstance(node, list):
        for n, v in enumerate(node):
            yield from strings(v, f"{path}[{n}]")


def substitute(node, values, escape=False):
    if isinstance(node, str):
        def repl(m):
            if m.group(1) not in values:
                return m.group(0)
            value = str(values[m.group(1)])
            return html.escape(value, quote=True) if escape else value
        return PLACEHOLDER.sub(repl, node)
    if isinstance(node, dict):
        return {k: substitute(v, values, escape) for k, v in node.items()}
    if isinstance(node, list):
        return [substitute(v, values, escape) for v in node]
    return node


def sentence_count(text):
    return len([p for p in re.split(r"(?<=[.!?])\s+", norm(text)) if p])


def limits_of(script):
    limits = dict(DEFAULT_LIMITS)
    for key, value in (script.get("limits") or {}).items():
        if key in DEFAULT_LIMITS and isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            limits[key] = value
    return limits


def default_next(steps, index, step):
    if step.get("end"):
        return None
    if step.get("next"):
        return step["next"]
    return steps[index + 1]["id"] if index + 1 < len(steps) else None


def default_option(step):
    options = (step.get("choice") or {}).get("options", [])
    return next((o for o in options if o.get("default")), options[0] if options else None)


def option_by_id(step, option_id):
    return next((o for o in (step.get("choice") or {}).get("options", []) if o.get("id") == option_id), None)


def mem_id(ref):
    return ref[len("memory."):] if isinstance(ref, str) and ref.startswith("memory.") else ref


def mem_ref(ref):
    return "memory." + mem_id(ref)


def enumerate_paths(script, report=None, cap=500):
    steps = script["steps"]
    index = {s["id"]: n for n, s in enumerate(steps)}
    paths = []

    def walk(sid, trail, choices):
        if len(paths) > cap or sid not in index:
            return
        if sid in trail:
            if report:
                report.error("cycle", sid, "next", f"the path comes back to '{sid}': {' > '.join(trail + [sid])}")
            return
        trail = trail + [sid]
        step = steps[index[sid]]
        nxt = default_next(steps, index[sid], step)
        options = (step.get("choice") or {}).get("options") or []
        if options and not step.get("end"):
            for option in options:
                target = option.get("goto") or nxt
                picked = dict(choices, **{sid: option.get("id")})
                if target is None:
                    paths.append({"steps": trail, "choices": picked})
                else:
                    walk(target, trail, picked)
            return
        if nxt is None:
            paths.append({"steps": trail, "choices": choices})
        else:
            walk(nxt, trail, choices)

    if steps:
        walk(steps[0]["id"], [], {})
    return paths


class Beat:
    def __init__(self, kind, ring=None, do=None):
        self.kind, self.ring, self.do = kind, ring, do


def memory_entry(state, line_id):
    return next((e for e in state["memory"] if e["id"] == line_id), None)


def moment_beats(moment, shorts):
    t = moment.get("type")
    beats = []
    if t == "agent":
        beats.append(Beat("agent", do=lambda s, m=moment: s.__setitem__("agent", m["text"])))
    elif t == "terminal":
        def add_line(s, line=moment["line"]):
            entry = {"id": line["id"], "kind": line["kind"], "text": line["text"]}
            if line.get("counter") is not None:
                entry["counter"] = line["counter"]
            s["terminal"].append(entry)
        beats.append(Beat("terminal", do=add_line))
    elif t == "focus":
        beats.append(Beat("focus", ring=moment["target"]))
    elif t == "show":
        def show(s, target=moment["target"]):
            if target in s["hidden"]:
                s["hidden"].remove(target)
            if target not in s["shown"]:
                s["shown"].append(target)
        beats.append(Beat("show", do=show))
    elif t == "hide":
        def hide(s, target=moment["target"]):
            if target in s["shown"]:
                s["shown"].remove(target)
            if target not in s["hidden"]:
                s["hidden"].append(target)
        beats.append(Beat("hide", do=hide))
    elif t == "mark":
        def mark(s, m=moment):
            states = s["marks"].setdefault(m["target"], [])
            if m["state"] not in states:
                states.append(m["state"])
        beats.append(Beat("mark", do=mark))
    elif t == "text":
        beats.append(Beat("text", do=lambda s, m=moment: s["texts"].__setitem__(m["target"], m["text"])))
    elif t == "collect":
        line, source = moment["line"], moment["from"]
        origin = line.get("origin") or shorts.get(source.split(".", 1)[0], "")
        if moment.get("agent"):
            beats.append(Beat("agent", do=lambda s, m=moment: s.__setitem__("agent", m["agent"])))

        def land(s, line=line):
            s["memory"].append({"id": line["id"], "text": line["text"], "origin": None, "label": None,
                                "why": None, "reason": None})

        def stamp(s, line=line, origin=origin):
            entry = memory_entry(s, line["id"])
            if entry:
                entry["origin"] = origin
        ref = "memory." + line["id"]
        beats += [Beat("select", ring=source), Beat("fly", ring=source), Beat("land", ring=ref, do=land),
                  Beat("stamp", ring=ref, do=stamp), Beat("settle", ring=ref)]
    elif t == "decide":
        target = mem_ref(moment["target"])
        for ev in moment["evidence"]:
            beats.append(Beat("evidence", ring=ev))
            beats.append(Beat("link", ring=ev, do=lambda s, ev=ev, target=target: s["links"].append([ev, target])))

        def label(s, m=moment):
            entry = memory_entry(s, mem_id(m["target"]))
            if entry:
                entry["label"] = {"kind": m["label"]["kind"], "text": m["label"]["text"]}

        def why(s, m=moment):
            entry = memory_entry(s, mem_id(m["target"]))
            if entry:
                entry["why"] = m["why"]
        beats += [Beat("label", ring=target, do=label), Beat("why", ring=target, do=why)]
    elif t == "classify":
        item = mem_ref(moment["item"])
        beats.append(Beat("open", ring=item))
        for option in moment["options"]:
            beats.append(Beat("option", ring="modal." + option["id"]))
        beats.append(Beat("choose", ring="modal." + moment["chosen"]))
        beats.append(Beat("close", ring=item))

        def classify_label(s, m=moment):
            entry = memory_entry(s, mem_id(m["item"]))
            chosen = next((o for o in m["options"] if o["id"] == m["chosen"]), {})
            if entry:
                entry["label"] = {"kind": "class", "text": m.get("label_text") or chosen.get("label", "")}
                entry["reason"] = m["reason"]
        beats.append(Beat("label", ring=item, do=classify_label))
    elif t == "wait":
        beats.append(Beat("wait"))
    return beats


def step_beats(step, option, shorts):
    own = [b for m in step.get("moments") or [] for b in moment_beats(m, shorts)]
    extra = [b for m in (option or {}).get("moments") or [] for b in moment_beats(m, shorts)]
    return own, extra


def empty_state():
    return {"scene": None, "layout": None, "ring": {"target": None, "pulse": False}, "agent": "", "terminal": [],
            "memory": [], "shown": [], "hidden": [], "marks": {}, "texts": {}, "links": [],
            "choice": {"open": False, "picked": None}, "try": {"available": False, "open": False}}


def enter_step(state, step, own):
    scene = None if step.get("layout") == "memory" else step.get("scene")
    first = next((b.ring for b in own if b.ring), None)
    keep = (state["layout"] is not None and state["scene"] == scene and state["layout"] == step.get("layout")
            and first is not None and first == state["ring"]["target"])
    state["ring"] = {"target": state["ring"]["target"] if keep else None, "pulse": False}
    state["scene"], state["layout"] = scene, step.get("layout")
    state["agent"], state["links"] = "", []
    state["choice"] = {"open": False, "picked": None}
    state["try"] = {"available": False, "open": False}


def apply_beat(state, beat):
    if beat.ring:
        state["ring"] = {"target": beat.ring, "pulse": False}
    if beat.do:
        beat.do(state)


def make_ctx(script):
    return {"by_id": {s["id"]: s for s in script["steps"]},
            "shorts": {s["id"]: s.get("short", "") for s in script.get("screens", [])}}


def state_at(ctx, path, i, beat, choices):
    steps = ctx["by_id"]
    state = empty_state()
    out_beat = 0
    for j in range(i + 1):
        step = steps[path[j]]
        has_choice = bool(step.get("choice"))
        option = (option_by_id(step, choices.get(step["id"])) or default_option(step)) if has_choice else None
        own, extra = step_beats(step, option, ctx["shorts"])
        enter_step(state, step, own)
        total = len(own) + len(extra)
        last = j == i
        k = beat if (last and beat is not None) else total
        pending = has_choice and last and beat is not None and beat == len(own)
        picked = has_choice and not pending and k >= len(own) and (not last or beat is None or beat > len(own))
        for b in own[:k]:
            apply_beat(state, b)
        if pending:
            state["choice"] = {"open": True, "picked": None}
            state["ring"] = {"target": "choice", "pulse": True}
        if picked:
            state["choice"] = {"open": False, "picked": option["id"]}
            state["ring"] = {"target": "choice", "pulse": False}
            for b in extra[:k - len(own)]:
                apply_beat(state, b)
        if step.get("try") and last and k == total and not pending:
            state["try"] = {"available": True, "open": False}
        out_beat = k
    out = copy.deepcopy(state)
    out["terminal"] = out["terminal"][-TERMINAL_LINES:]
    if out["scene"] == "terminal":
        out["agent"] = ""
    out.update({"step": path[i], "beat": out_beat, "path": path[:i + 1], "seen": path[:i]})
    return out


def address(step_id, beat, picks):
    parts = [f"step={step_id}"]
    if beat is not None:
        parts.append(f"beat={beat}")
    if picks:
        parts.append("choice=" + ",".join(f"{k}:{v}" for k, v in picks))
    return "&".join(parts)


def compute_points(script):
    ctx = make_ctx(script)
    points, seen = [], set()
    for path in enumerate_paths(script):
        ids, choices = path["steps"], path["choices"]
        for i, sid in enumerate(ids):
            step = ctx["by_id"][sid]
            has_choice = bool(step.get("choice"))
            before = [(s, choices[s]) for s in ids[:i] if s in choices]
            option = option_by_id(step, choices.get(sid)) if has_choice else None
            own, extra = step_beats(step, option, ctx["shorts"])
            for k in list(range(len(own) + len(extra) + 1)) + [None]:
                pending = has_choice and k is not None and k <= len(own)
                picks = before + ([(sid, choices[sid])] if has_choice and not pending else [])
                addr = address(sid, k, picks)
                if addr in seen:
                    continue
                seen.add(addr)
                state = state_at(ctx, ids, i, k, dict(picks))
                points.append({"address": addr, "step": sid, "beat": k, "choices": dict(picks), "state": state})
    return points


def step_ms(step, option, shorts, table):
    own, extra = step_beats(step, option, shorts)
    reading = table.get("reading_ms_per_char", 0) * len(step.get("narration", ""))
    return table["beats_ms"]["enter"] + sum(table["beats_ms"].get(b.kind, 0) for b in own + extra) + reading


def series_ms(moment, shorts, table):
    return sum(table["beats_ms"].get(b.kind, 0) for b in moment_beats(moment, shorts))


def load_screens(demo_dir, script, report):
    screens = {}
    for n, screen in enumerate(script.get("screens") or []):
        sid = screen.get("id") if isinstance(screen, dict) else None
        field = f"screens[{n}]"
        if not isinstance(sid, str) or not KEBAB.match(sid):
            report.error("screen_id", None, field, "a screen needs a kebab-case 'id'")
            continue
        if sid in ("terminal", "memory"):
            report.error("screen_reserved_id", None, field, f"'{sid}' is reserved for an engine piece")
        if sid in screens:
            report.error("screen_id", None, field, f"screen id '{sid}' appears twice")
            continue
        for key in ("place", "short", "file"):
            if not screen.get(key):
                report.error("screen_id", None, field, f"screen '{sid}' needs '{key}'")
        screens[sid] = {"id": sid, "meta": screen, "targets": {}, "lines": 0, "visible": "", "raw": ""}
        path = os.path.join(demo_dir, screen.get("file") or "")
        if not screen.get("file") or not os.path.isfile(path):
            report.error("screen_file_missing", None, field, f"file '{screen.get('file')}' of screen '{sid}' not found")
            continue
        raw = substitute(read_text(path), script.get("values") or {}, escape=True)
        screens[sid]["raw"] = raw
        screens[sid].update(parse_screen(sid, raw, report))
        if screens[sid]["lines"] > script_limits(script)["screen_lines_max"]:
            report.error("screen_lines_max", None, f"screens/{sid}",
                         f"{screens[sid]['lines']} data-line rows, limit {script_limits(script)['screen_lines_max']}")
        if len(str(screen.get("short", ""))) > script_limits(script)["origin_max"]:
            report.error("origin_max", None, field, f"short '{screen.get('short')}' is longer than origin_max")
    return screens


def script_limits(script):
    limits = limits_of(script)
    for key, value in (script.get("limits") or {}).items():
        if key in DEFAULT_LIMITS and isinstance(value, int):
            limits[key] = value
    return limits


def check_top(script, report):
    if not isinstance(script, dict):
        report.error("script_format", None, "script.json", "the script must be a JSON object")
        return False
    ok = True
    if script.get("version") != 1:
        report.error("script_format", None, "version", "version must be 1")
    for key, kind in (("title", str), ("lang", str), ("screens", list), ("chapters", list), ("steps", list)):
        if not isinstance(script.get(key), kind) or not script.get(key):
            report.error("script_format", None, key, f"'{key}' is required")
            ok = False
    if not ok:
        return False
    if script["lang"] not in ("pt-BR", "en") and load_labels(script["lang"]) is None:
        report.error("lang", None, "lang", f"language '{script['lang']}' has no table in labels.json")
    for key, value in (script.get("limits") or {}).items():
        if key not in DEFAULT_LIMITS:
            report.error("limits_unknown", None, f"limits.{key}", f"unknown limit; known: {', '.join(DEFAULT_LIMITS)}")
        elif not isinstance(value, int) or isinstance(value, bool) or value < 0:
            report.error("limits_type", None, f"limits.{key}", "a limit is a non-negative integer")
    ids = [s.get("id") for s in script["steps"] if isinstance(s, dict)]
    if len(ids) != len(script["steps"]):
        report.error("script_format", None, "steps", "every step is an object")
        return False
    return True


def check_placeholders(script, demo_dir, report):
    values = script.get("values") or {}
    for path, text in strings({k: v for k, v in script.items() if k != "values"}):
        for m in PLACEHOLDER.finditer(text):
            if m.group(1) not in values:
                step = None
                match = re.match(r"steps\[(\d+)\]", path)
                if match and int(match.group(1)) < len(script["steps"]):
                    step = script["steps"][int(match.group(1))].get("id")
                report.error("placeholder_missing", step, path, f"{{{{{m.group(1)}}}}} has no value in 'values'")
    for screen in script.get("screens") or []:
        file = os.path.join(demo_dir, screen.get("file") or "") if isinstance(screen, dict) else ""
        if file and os.path.isfile(file):
            for m in PLACEHOLDER.finditer(read_text(file)):
                if m.group(1) not in values:
                    report.error("placeholder_missing", None, f"screens/{screen.get('id')}",
                                 f"{{{{{m.group(1)}}}}} has no value in 'values'")


def screen_target(screens, ref):
    sid, _, name = ref.partition(".")
    return screens.get(sid, {}).get("targets", {}).get(name)


def check_target(ref, step, screens, report, field, memory=None, terminal=None):
    if not isinstance(ref, str) or not ref:
        report.error("moment_field", step["id"], field, "a target is a non-empty string")
        return
    if ref == "choice":
        if not step.get("choice"):
            report.error("target_unknown", step["id"], field, "target 'choice' but the step has no choice")
        return
    prefix, _, name = ref.partition(".")
    if prefix == "memory":
        if memory is not None and name not in memory:
            report.error("memory_target_missing", step["id"], field,
                         f"'{ref}': no Memory line '{name}' exists yet on this path")
        return
    if prefix == "terminal":
        if terminal is not None and name not in terminal:
            report.error("target_unknown", step["id"], field, f"'{ref}': no terminal line '{name}' on this path yet")
        return
    if prefix == "modal":
        return
    if prefix not in screens:
        report.error("target_unknown", step["id"], field, f"'{ref}': there is no screen '{prefix}'")
        return
    if step.get("scene") != prefix or step.get("layout") == "memory":
        report.error("target_scene", step["id"], field,
                     f"'{ref}' is on screen '{prefix}', but the step shows '{step.get('scene')}'")
        return
    if name not in screens[prefix]["targets"]:
        report.error("target_unknown", step["id"], field, f"'{ref}': screen '{prefix}' has no data-target '{name}'")


def check_moment(moment, field, step, screens, report, limits, memory, terminal):
    sid = step["id"]
    if not isinstance(moment, dict) or moment.get("type") not in MOMENT_TYPES:
        kind = moment.get("type") if isinstance(moment, dict) else moment
        report.error("moment_type", sid, field, f"unknown moment type '{kind}'; known: {', '.join(MOMENT_TYPES)}")
        return False
    required, optional = MOMENT_TYPES[moment["type"]]
    missing = [k for k in required if k not in moment]
    extra = [k for k in moment if k not in required | optional | {"type"}]
    if missing:
        report.error("moment_field", sid, field, f"{moment['type']} needs {', '.join(sorted(missing))}")
        return False
    if extra:
        report.error("moment_field", sid, field, f"{moment['type']} has unknown field(s) {', '.join(sorted(extra))}")
    t, layout = moment["type"], step.get("layout")
    touches_memory = t in ("collect", "decide", "classify")
    if touches_memory and layout == "screen":
        report.error("layout_screen_memory", sid, field, f"{t} changes the Memory, which a 'screen' layout does not show")
    if t == "collect" and layout == "memory":
        report.error("layout_memory_collect", sid, field, "a collect needs a screen to copy from, and layout 'memory' has none")
    if t == "terminal":
        line = moment["line"]
        if not isinstance(line, dict) or not line.get("id") or not line.get("text"):
            report.error("moment_field", sid, f"{field}.line", "a terminal line needs id and text")
        else:
            if line.get("kind") not in TERMINAL_KINDS:
                report.error("terminal_kind", sid, f"{field}.line.kind", f"kind must be one of {', '.join(TERMINAL_KINDS)}")
            if line["id"] in terminal:
                report.error("line_id_duplicate", sid, f"{field}.line.id", f"terminal line id '{line['id']}' is used twice on a path")
            terminal.add(line["id"])
    elif t in ("focus", "show", "hide", "mark", "text"):
        check_target(moment["target"], step, screens, report, f"{field}.target", memory, terminal)
    elif t == "collect":
        check_target(moment["from"], step, screens, report, f"{field}.from", memory, terminal)
        line = moment["line"]
        if not isinstance(line, dict) or not line.get("id") or not line.get("text"):
            report.error("moment_field", sid, f"{field}.line", "a collected line needs id and text")
            return True
        if line["id"] in memory:
            report.error("line_id_duplicate", sid, f"{field}.line.id", f"Memory line id '{line['id']}' is used twice on a path")
        memory.add(line["id"])
        source = screen_target(screens, moment["from"]) if isinstance(moment["from"], str) else None
        if source is not None:
            original = norm(source["copy"] if source["copy"] is not None else source["text"])
            differs = norm(line["text"]) != original
            if differs and not line.get("rewritten"):
                report.error("collect_rewritten", sid, f"{field}.line.rewritten",
                             f"the line '{line['text']}' differs from the source '{original}': add \"rewritten\": true")
            if line.get("rewritten") and not differs:
                report.warn("collect_rewritten", sid, f"{field}.line.rewritten", "marked rewritten but identical to the source")
        origin = line.get("origin") or screens.get(moment["from"].split(".", 1)[0], {}).get("meta", {}).get("short", "")
        if not origin:
            report.error("origin_max", sid, f"{field}.line", "the line has no origin badge")
        elif len(origin) > limits["origin_max"]:
            report.error("origin_max", sid, f"{field}.line.origin", f"origin '{origin}' is longer than {limits['origin_max']}")
    elif t == "decide":
        check_target(mem_ref(moment["target"]), step, screens, report, f"{field}.target", memory, terminal)
        evidence = moment["evidence"]
        if not isinstance(evidence, list) or not evidence:
            report.error("decide_evidence", sid, f"{field}.evidence", "a decision needs at least one evidence")
        else:
            for n, ev in enumerate(evidence):
                check_target(ev, step, screens, report, f"{field}.evidence[{n}]", memory, terminal)
        if not norm(moment["why"] if isinstance(moment["why"], str) else ""):
            report.error("decide_why", sid, f"{field}.why", "a decision needs a 'why' text")
        label = moment["label"]
        if not isinstance(label, dict) or label.get("kind") not in DECIDE_KINDS or not label.get("text"):
            report.error("decide_label_kind", sid, f"{field}.label", f"label needs a text and a kind in {', '.join(DECIDE_KINDS)}")
    elif t == "classify":
        check_target(mem_ref(moment["item"]), step, screens, report, f"{field}.item", memory, terminal)
        options = moment["options"]
        if not isinstance(options, list) or len(options) < 2:
            report.error("classify_option_explain", sid, f"{field}.options", "a classification needs at least two options")
            options = []
        for n, option in enumerate(options):
            explain = option.get("explain") if isinstance(option, dict) else None
            if not option.get("id") or not option.get("label") or not norm(explain or ""):
                report.error("classify_option_explain", sid, f"{field}.options[{n}]", "every option needs id, label and a one-line explain")
            elif len(explain) > limits["explain_max"]:
                report.error("classify_option_explain", sid, f"{field}.options[{n}].explain",
                             f"explain has {len(explain)} characters, limit {limits['explain_max']}")
        if moment["chosen"] not in [o.get("id") for o in options]:
            report.error("classify_chosen", sid, f"{field}.chosen", f"'{moment['chosen']}' is not one of the options")
        if not norm(moment["reason"] if isinstance(moment["reason"], str) else ""):
            report.error("classify_reason", sid, f"{field}.reason", "every classified item needs a reason")
    return True


def check_choice_and_try(step, screens, report, limits):
    sid = step["id"]
    choice = step.get("choice")
    if choice is not None:
        options = choice.get("options") if isinstance(choice, dict) else None
        if not isinstance(options, list) or not 2 <= len(options) <= 4:
            report.error("choice_options", sid, "choice.options", "a choice has 2 to 4 options")
            options = options if isinstance(options, list) else []
        if not choice.get("prompt"):
            report.error("choice_options", sid, "choice.prompt", "a choice needs a prompt")
        keys = [o.get("key") for o in options if isinstance(o, dict)]
        if len(set(keys)) != len(keys) or not all(keys):
            report.error("choice_keys", sid, "choice.options", "every option needs a key, and keys are unique")
        ids = [o.get("id") for o in options if isinstance(o, dict)]
        if len(set(ids)) != len(ids) or not all(ids):
            report.error("choice_keys", sid, "choice.options", "every option needs a unique id")
        defaults = [o for o in options if isinstance(o, dict) and o.get("default")]
        if len(defaults) != 1:
            report.error("choice_default", sid, "choice.options", f"exactly one option is the default, found {len(defaults)}")
        if step.get("end"):
            report.error("choice_options", sid, "end", "a choice step cannot be an end")
        for option in options:
            if not option.get("label"):
                report.error("choice_options", sid, "choice.options", f"option '{option.get('id')}' needs a label")
    if step.get("try") is not None:
        target = (step["try"] or {}).get("target") if isinstance(step["try"], dict) else None
        record = screen_target(screens, target) if isinstance(target, str) else None
        if not isinstance(step["try"], dict) or not step["try"].get("text"):
            report.error("try_target", sid, "try.text", "try needs a text")
        if record is None or not record["expand"] or step.get("scene") != target.split(".", 1)[0]:
            report.error("try_target", sid, "try.target", f"'{target}' must be a data-expand element of the step's screen")


def check_step_fields(script, screens, report, limits):
    chapters = {}
    for n, chapter in enumerate(script["chapters"]):
        cid = chapter.get("id") if isinstance(chapter, dict) else None
        if not cid or cid in chapters:
            report.error("chapter_duplicate", None, f"chapters[{n}]", "a chapter needs a unique id")
            continue
        chapters[cid] = chapter
        title = chapter.get("title") or ""
        if not title:
            report.error("chapter_title_max", None, f"chapters[{n}]", "a chapter needs a title")
        elif len(title) > limits["chapter_title_max"]:
            report.error("chapter_title_max", None, f"chapters[{n}].title",
                         f"'{title}' has {len(title)} characters, limit {limits['chapter_title_max']}")
    seen_ids, seen_titles = set(), {}
    for n, step in enumerate(script["steps"]):
        sid = step.get("id")
        if not isinstance(sid, str) or not KEBAB.match(sid):
            report.error("step_id", str(sid), f"steps[{n}].id", "a step id is kebab-case")
            step["id"] = sid = f"step-{n}"
        if sid in seen_ids:
            report.error("step_id_duplicate", sid, "id", "step ids are unique")
        seen_ids.add(sid)
        if step.get("chapter") not in chapters:
            report.error("chapter_missing", sid, "chapter", f"chapter '{step.get('chapter')}' does not exist")
        title = step.get("title") or ""
        if not title:
            report.error("title_required", sid, "title", "every step has a title")
        elif len(title) > limits["title_max"]:
            report.error("title_max", sid, "title", f"{len(title)} characters, limit {limits['title_max']}")
        if title and title in seen_titles:
            report.error("title_duplicate", sid, "title", f"'{title}' is also the title of '{seen_titles[title]}'")
        seen_titles.setdefault(title, sid)
        layout = step.get("layout")
        if layout not in LAYOUTS:
            report.error("layout_invalid", sid, "layout", f"layout must be one of {', '.join(LAYOUTS)}")
        scene = step.get("scene")
        if layout == "memory":
            if scene:
                report.error("layout_memory_scene", sid, "scene", "layout 'memory' shows the Memory alone: it has no scene")
        elif not scene:
            report.error("scene_missing", sid, "scene", "every step but a 'memory' one declares its scene")
        elif scene != "terminal" and scene not in screens:
            report.error("scene_unknown", sid, "scene", f"scene '{scene}' is neither 'terminal' nor a declared screen")
        narration = step.get("narration") or ""
        if not narration:
            report.error("narration_required", sid, "narration", "every step has a narration")
        else:
            if len(narration) > limits["narration_max"]:
                report.error("narration_max", sid, "narration", f"{len(narration)} characters, limit {limits['narration_max']}")
            if sentence_count(narration) > 2:
                report.error("narration_sentences", sid, "narration", f"{sentence_count(narration)} sentences, at most 2")
        note = step.get("note") or ""
        if not note:
            report.error("note_required", sid, "note", "every step has a note")
        elif len(note) > limits["note_max"]:
            report.error("note_max", sid, "note", f"{len(note)} characters, limit {limits['note_max']}")
        if step.get("moments") is not None and not isinstance(step["moments"], list):
            report.error("moment_field", sid, "moments", "moments is a list")
            step["moments"] = []
        check_choice_and_try(step, screens, report, limits)


def check_graph(script, report, limits):
    steps = script["steps"]
    index = {s["id"]: n for n, s in enumerate(steps)}
    for n, step in enumerate(steps):
        if step.get("next") and step["next"] not in index:
            report.error("next_unknown", step["id"], "next", f"'{step['next']}' is not a step")
        for option in (step.get("choice") or {}).get("options", []):
            if isinstance(option, dict) and option.get("goto") and option["goto"] not in index:
                report.error("choice_goto", step["id"], "choice.options", f"goto '{option['goto']}' is not a step")
    main, sid, guard = [], steps[0]["id"], set()
    while sid and sid in index and sid not in guard:
        guard.add(sid)
        main.append(sid)
        sid = default_next(steps, index[sid], steps[index[sid]])
    if sid and sid in guard:
        report.error("cycle", sid, "next", f"the main path comes back to '{sid}'")
    position = {s: n for n, s in enumerate(main)}
    reached = set(main)
    visited = set()

    def follow(target, origin):
        current, run = target, []
        while current and current in index and current not in position and current not in run:
            run.append(current)
            reached.add(current)
            here = steps[index[current]]
            for option in (here.get("choice") or {}).get("options", []):
                nested = option.get("goto") if isinstance(option, dict) else None
                if nested and nested in index and (nested, origin) not in visited:
                    visited.add((nested, origin))
                    follow(nested, origin)
            current = default_next(steps, index[current], here)
        if current in run:
            report.error("cycle", current, "next", f"the branch of '{origin}' loops at '{current}'")
        elif current in position and position[current] <= position[origin]:
            report.error("branch_rejoin", origin, "choice.options",
                         f"the branch to '{target}' goes back to '{current}', which is not after the choice")

    for sid in main:
        for option in (steps[index[sid]].get("choice") or {}).get("options", []):
            target = option.get("goto") if isinstance(option, dict) else None
            if target and target in index:
                follow(target, sid)
    for step in steps:
        if step["id"] not in reached:
            report.error("unreachable", step["id"], "id", "no path reaches this step")
    first = steps[0]
    requests = [m for m in first.get("moments") or [] if isinstance(m, dict) and m.get("type") == "terminal"
                and isinstance(m.get("line"), dict) and m["line"].get("kind") == "request"]
    if first.get("scene") != "terminal" or not requests:
        report.error("first_step_terminal", first["id"], "scene", "the first step is in the terminal and has a 'request' line")
    paths = enumerate_paths(script, report)
    if not paths:
        report.error("no_end", None, "steps", "no path reaches an end")
    if len(paths) > limits["paths_max"]:
        report.error("paths_max", None, "steps", f"{len(paths)} paths, limit {limits['paths_max']}")
    for path in paths:
        ids = path["steps"]
        label = " > ".join(ids)
        if len(ids) < limits["steps_min"]:
            report.error("steps_min", ids[-1], "steps", f"path has {len(ids)} steps, minimum {limits['steps_min']}: {label}")
        if len(ids) > limits["steps_max"]:
            report.error("steps_max", ids[-1], "steps", f"path has {len(ids)} steps, maximum {limits['steps_max']}: {label}")
        runs, closed = [], set()
        for sid in ids:
            chapter = steps[index[sid]].get("chapter")
            if runs and runs[-1] == chapter:
                continue
            if chapter in closed:
                report.error("chapter_neighbors", sid, "chapter", f"chapter '{chapter}' is split in two on the path {label}")
            closed.add(chapter)
            runs.append(chapter)
        if sum(1 for s in ids if steps[index[s]].get("choice")) > limits["choices_max"]:
            report.warn("choices_max", None, "steps", f"more than {limits['choices_max']} choice steps on the path {label}")
    return paths


def check_path_moments(script, screens, report, limits, paths):
    index = {s["id"]: s for s in script["steps"]}
    shorts = {s["id"]: s.get("short", "") for s in script["screens"] if isinstance(s, dict)}
    for path in paths:
        memory, terminal = set(), set()
        for sid in path["steps"]:
            step = index[sid]
            moments = list(step.get("moments") or [])
            blocks = [("moments", moments)]
            picked = option_by_id(step, path["choices"].get(sid)) if step.get("choice") else None
            for option in (step.get("choice") or {}).get("options", []):
                if option is picked:
                    blocks.append((f"choice.options[{option['id']}].moments", list(option.get("moments") or [])))
            for name, block in blocks:
                for n, moment in enumerate(block):
                    check_moment(moment, f"{name}[{n}]", step, screens, report, limits, memory, terminal)
    for step in script["steps"]:
        for option in (step.get("choice") or {}).get("options", []):
            if isinstance(option, dict) and not isinstance(option.get("moments", []), list):
                report.error("moment_field", step["id"], "choice.options", "moments is a list")


def valid_moments(items):
    return [m for m in items or [] if isinstance(m, dict) and m.get("type") in MOMENT_TYPES]


def check_motion_only(report, sid, field, moments):
    last_text, shown = {}, {}
    for n, m in enumerate(moments):
        target = m.get("target")
        if m["type"] == "text" and isinstance(target, str):
            if target in last_text:
                report.error("motion_only", sid, f"{field}[{last_text[target]}]",
                             f"the text on '{target}' is replaced by a later moment of the same step, so it lives only in motion")
            last_text[target] = n
        if m["type"] == "show" and isinstance(target, str):
            shown[target] = n
        if m["type"] == "hide" and target in shown:
            report.error("motion_only", sid, f"{field}[{shown[target]}]",
                         f"'{target}' is shown and hidden again in the same step, so it lives only in motion")
    lines = [m for m in moments if m["type"] == "terminal"]
    if len(lines) > TERMINAL_LINES:
        report.error("motion_only", sid, field, f"{len(lines)} terminal lines in one step: the first ones scroll out of the {TERMINAL_LINES} shown")


def check_step_shape(script, screens, report, table):
    shorts = {s["id"]: s.get("short", "") for s in script["screens"] if isinstance(s, dict)}
    for step in script["steps"]:
        sid = step["id"]
        moments = [m for m in step.get("moments") or [] if isinstance(m, dict) and m.get("type") in MOMENT_TYPES]
        if step.get("layout") == "split" and not any(m["type"] in ("collect", "decide", "classify") for m in moments):
            report.error("layout_split_collect", sid, "layout", "a 'split' step shows the Memory, so it needs a collect, decide or classify moment")
        if step.get("layout") == "memory":
            for n, m in enumerate(moments):
                refs = [m.get(k) for k in ("target", "item", "from") if isinstance(m.get(k), str)]
                if m["type"] in ("focus", "show", "hide", "mark", "text", "collect") or any(not r.startswith("memory.") for r in refs):
                    report.error("layout_memory_scene", sid, f"moments[{n}]", f"a '{m['type']}' cannot touch a screen when only the Memory is shown")
        check_motion_only(report, sid, "moments", moments)
        for option in (step.get("choice") or {}).get("options", []):
            if isinstance(option, dict) and isinstance(option.get("moments", []), list):
                played = moments + valid_moments(option.get("moments"))
                check_motion_only(report, sid, f"choice.options[{option.get('id')}].moments", played)
        classifies = [m for m in moments if m["type"] == "classify"]
        durations = {series_ms(m, shorts, table) for m in classifies}
        if len(durations) > 1:
            report.error("classify_series", sid, "moments", "the classifications of one step must last the same: use the same number of options")


def check_durations(script, report, limits, table):
    shorts = {s["id"]: s.get("short", "") for s in script["screens"] if isinstance(s, dict)}
    by_id = {s["id"]: s for s in script["steps"]}
    exceptions = script.get("exceptions") or []
    used, computed = set(), {}
    for n, item in enumerate(exceptions):
        if not isinstance(item, dict) or item.get("step") not in by_id:
            report.error("exception_invalid", None, f"exceptions[{n}]", "an exception names an existing step")
        elif item.get("limit") not in DEFAULT_LIMITS or not isinstance(item.get("value"), int) or not norm(item.get("reason") or ""):
            report.error("exception_invalid", item.get("step"), f"exceptions[{n}]", "an exception needs a known limit, an integer value and a reason")
    for step in script["steps"]:
        options = (step.get("choice") or {}).get("options") or [None]
        by_option = {}
        for option in options:
            ms = step_ms(step, option, shorts, table)
            by_option[option["id"] if option else "-"] = ms
            effective = limits["step_ms_max"]
            for n, item in enumerate(exceptions):
                if isinstance(item, dict) and item.get("step") == step["id"] and item.get("limit") == "step_ms_max":
                    if isinstance(item.get("value"), int):
                        effective = item["value"]
                    if ms > limits["step_ms_max"]:
                        used.add(n)
            if ms > effective:
                report.error("step_ms_max", step["id"], "moments", f"{ms} ms at Normal speed, limit {effective}: shorten it or add an exception with its reason")
        default = default_option(step)
        computed[step["id"]] = by_option[default["id"]] if default else by_option["-"]
    for n, item in enumerate(exceptions):
        if n not in used and isinstance(item, dict) and item.get("step") in by_id and item.get("limit") == "step_ms_max":
            report.warn("exception_unused", item["step"], f"exceptions[{n}]", "this exception is not needed: the step is within the limit")
    return computed


def check_words(script, screens, report):
    spots = []
    for step in script["steps"]:
        for key in ("narration", "note", "title"):
            spots.append((step["id"], key, step.get(key) or ""))
    for sid, screen in screens.items():
        spots.append((None, f"screens/{sid}", screen.get("visible", "")))
    for item in script.get("names") or []:
        for word in item.get("avoid") or []:
            pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.I)
            for step_id, field, text in spots:
                if pattern.search(text):
                    report.error("names_avoid", step_id, field, f"'{word}' appears; the name for this is '{item.get('name')}'")
    for word in script.get("technical_terms") or []:
        pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.I)
        for step_id, field, text in spots:
            if field in ("narration", "title") and pattern.search(text):
                report.error("technical_term", step_id, field, f"the technical term '{word}' belongs in the note, not here")
    for chapter in script["chapters"]:
        if pattern_hits(script, chapter.get("title", "")):
            report.error("technical_term", None, "chapters", f"chapter title '{chapter.get('title')}' has a technical term")
    for path, text in strings(script):
        if EMOJI.search(text):
            match = re.match(r"steps\[(\d+)\]", path)
            step = script["steps"][int(match.group(1))]["id"] if match and int(match.group(1)) < len(script["steps"]) else None
            report.error("emoji", step, path, "emoji in the script")


def pattern_hits(script, text):
    return any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, re.I) for w in script.get("technical_terms") or [])


def load_script(demo_dir, report):
    path = os.path.join(demo_dir, "script.json")
    if not os.path.isfile(path):
        report.error("script_format", None, "script.json", f"{path} not found: run `demo init` first")
        return None
    try:
        return read_json(path)
    except ValueError as exc:
        report.error("script_format", None, "script.json", f"not valid JSON: {exc}")
        return None


def run_static(demo_dir, template_dir=None):
    report = Report()
    raw = load_script(demo_dir, report)
    result = {"report": report, "script": None, "screens": {}, "points": [], "computed_ms": {}, "paths": [], "limits": {}}
    if raw is None or not check_top(raw, report):
        return result
    table = load_durations(template_dir)
    check_placeholders(raw, demo_dir, report)
    script = substitute(raw, raw.get("values") or {})
    limits = script_limits(script)
    screens = load_screens(demo_dir, script, report)
    check_step_fields(script, screens, report, limits)
    paths = check_graph(script, report, limits)
    check_path_moments(script, screens, report, limits, paths)
    check_step_shape(script, screens, report, table)
    result["computed_ms"] = check_durations(script, report, limits, table)
    check_words(script, screens, report)
    result.update({"script": script, "screens": screens, "paths": paths, "limits": limits})
    if not report.errors:
        result["points"] = compute_points(script)
    return result


def write_states(demo_dir, points):
    states = {p["address"]: p["state"] for p in points}
    write_json(os.path.join(demo_dir, "check", "states.json"), states)
    return states


REQUIRED_MARKERS = ("CSS", "SCREENS", "SCRIPT", "LABELS", "DURATIONS", "JS")
MARKER = re.compile(r"@@DEMO_([A-Z]+)@@")


def json_for_html(data):
    text = json.dumps(data, ensure_ascii=False)
    return (text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def escape_embedded(text, tag):
    return re.sub(rf"</({tag})", r"<\\/\1", text, flags=re.I)


class ExternalRefs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found, self.style, self.json_script, self.in_style = [], [], False, False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "style":
            self.in_style = True
        if tag == "script":
            self.json_script = (a.get("type") or "") == "application/json"
        if tag == "link":
            self.found.append("<link> element")
        if tag == "meta" and a.get("http-equiv", "").lower() == "refresh":
            self.found.append("<meta http-equiv=refresh>")
        for name, value in a.items():
            problem = external_attr_problem(name, value)
            if problem:
                self.found.append(problem)
            if name != "style" and not plain_attr(name):
                self.found += [message for _, message in css_reference_problems(value, True)]
        if a.get("style"):
            self.style.append("x{" + a["style"] + "}")

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.style.append(data)


def external_refs(page):
    parser = ExternalRefs()
    parser.feed(page)
    parser.close()
    found = list(parser.found)
    sheet = "\n".join(parser.style)
    found += [message + " (in CSS)" for _, message in css_reference_problems(sheet, True)]
    css = re.sub(r"\s+", "", css_unescape(strip_css_comments(sheet)).lower())
    if "@import" in css:
        found.append("@import in CSS")
    return found


def build_page(demo_dir, template_dir=None):
    template_dir = template_dir or TEMPLATES
    result = run_static(demo_dir, template_dir)
    report = result["report"]
    if report.errors:
        return None, result
    parts = {}
    for name in ("shell.html", "engine.css", "engine.js"):
        path = os.path.join(template_dir, name)
        if not os.path.isfile(path):
            report.error("build", None, name, f"{path} not found")
            return None, result
        parts[name] = read_text(path)
    shell = parts["shell.html"]
    present = set(MARKER.findall(shell))
    missing = [m for m in REQUIRED_MARKERS if m not in present]
    if missing:
        report.error("build", None, "shell.html", "the shell has no marker " + ", ".join(f"@@DEMO_{m}@@" for m in missing))
        return None, result
    script = result["script"]
    styles, sections = [], []
    for screen in script["screens"]:
        raw = result["screens"][screen["id"]]["raw"]
        for css in re.findall(r"<style\b[^>]*>(.*?)</style\s*>", raw, flags=re.S | re.I):
            styles.append(scope_css(css, screen["id"], lambda rule, msg: None))
        body = re.sub(r"<style\b[^>]*>.*?</style\s*>", "", raw, flags=re.S | re.I).strip()
        sections.append(f'<section class="demo-screen" data-screen="{screen["id"]}" hidden>{body}</section>')
    values = {
        "LANG": html.escape(script["lang"], quote=True),
        "TITLE": html.escape(script["title"], quote=True),
        "CSS": escape_embedded(parts["engine.css"], "style"),
        "SCREENS": "<style>" + "".join(styles) + "</style>\n" + "\n".join(sections),
        "SCRIPT": json_for_html(script),
        "LABELS": json_for_html(load_labels(script["lang"], template_dir) or {}),
        "DURATIONS": json_for_html(load_durations(template_dir)),
        "JS": escape_embedded(parts["engine.js"], "script"),
    }
    page = MARKER.sub(lambda m: values.get(m.group(1), m.group(0)), shell)
    for ref in external_refs(page):
        report.error("external_reference", None, "demo.html", f"the built page refers to something outside itself: {ref}")
    if report.errors:
        return None, result
    write_text(os.path.join(demo_dir, "demo.html"), page)
    return page, result


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprints(result):
    script, by_step = result["script"], {}
    for point in result["points"]:
        by_step.setdefault(point["step"], []).append([point["address"], point["state"]])
    chapters = {c["id"]: c.get("title") for c in script["chapters"]}
    prints = {}
    for step in script["steps"]:
        screen = result["screens"].get(step.get("scene"), {})
        payload = {"step": step, "chapter": chapters.get(step.get("chapter")), "screen": sha(screen.get("raw", "")),
                   "states": sorted(by_step.get(step["id"], []), key=lambda p: p[0])}
        prints[step["id"]] = sha(json.dumps(payload, sort_keys=True, ensure_ascii=False))[:16]
    return prints


def manifest_path(demo_dir):
    return os.path.join(demo_dir, "check", "review-package", "manifest.json")


def changed_steps(demo_dir, prints):
    path = manifest_path(demo_dir)
    if not os.path.isfile(path):
        return list(prints), [], True
    old = read_json(path).get("steps", {})
    changed = [sid for sid, fp in prints.items() if old.get(sid) != fp]
    removed = [sid for sid in old if sid not in prints]
    return changed, removed, False


def path_key(path, by_id):
    picks = [(sid, option) for sid, option in path["choices"].items()]
    if all((default_option(by_id[sid]) or {}).get("id") == option for sid, option in picks):
        return "default"
    return ",".join(f"{sid}:{option}" for sid, option in picks)


def path_summary(result):
    table = load_durations()
    shorts = {s["id"]: s.get("short", "") for s in result["script"]["screens"]}
    by_id = {s["id"]: s for s in result["script"]["steps"]}
    out = []
    for path in result["paths"]:
        ms = 0
        for sid in path["steps"]:
            step = by_id[sid]
            option = option_by_id(step, path["choices"].get(sid)) if step.get("choice") else None
            ms += step_ms(step, option, shorts, table)
        out.append({"path": path_key(path, by_id), "steps": path["steps"], "choices": path["choices"],
                    "count": len(path["steps"]), "ms": ms})
    return out


def print_findings(report):
    for item in report.errors:
        print(format_finding(item))
    for item in report.warnings:
        print(format_finding(item, "warning"))


def cmd_check(args):
    demo_dir = args.dir
    result = run_static(demo_dir)
    report = result["report"]
    static_note = "Static check only: nobody saw this demo in a browser."
    out = {"headline": static_note, "static": {"ok": not report.errors, "errors": report.errors, "warnings": report.warnings},
           "browser": None}
    if result["script"] is not None:
        out["static"].update({"exceptions": result["script"].get("exceptions") or [], "limits": result["limits"],
                              "computed_ms": result["computed_ms"], "paths": path_summary(result) if not report.errors else [],
                              "points": len(result["points"])})
    code = 1 if report.errors else 0
    if not report.errors:
        write_states(demo_dir, result["points"])
        prints = fingerprints(result)
        changed, removed, first = changed_steps(demo_dir, prints)
        out["changed"] = {"steps": changed, "removed": removed, "first_package": first}
    if not args.static and not report.errors:
        page, result = build_page(demo_dir)
        report = result["report"]
        out["static"].update({"ok": not report.errors, "errors": report.errors})
        if report.errors:
            code = 1
        else:
            only = out["changed"]["steps"] if args.changed else None
            browser = run_browser(demo_dir, result, only)
            out["browser"] = browser
            out["headline"] = browser["first_line"] if browser.get("first_line") else out["headline"]
            if browser.get("nobody_saw"):
                out["headline"] = browser.get("first_line") or "NOBODY SAW THIS DEMO: the browser check did not run."
            if browser.get("failures") or browser.get("nobody_saw"):
                code = 1
    write_json(os.path.join(demo_dir, "check", "report.json"), out)
    print(out["headline"])
    print_findings(report)
    for failure in (out["browser"] or {}).get("failures", []):
        print(f"error [browser] {failure}")
    for warning in (out["browser"] or {}).get("warnings", []):
        print(f"warning [browser] {warning}")
    steps = len(result["script"]["steps"]) if result["script"] else 0
    print(f"{len(report.errors)} errors, {len(report.warnings)} warnings, {steps} steps, {len(result['points'])} points")
    return code


def run_browser(demo_dir, result, only_steps=None):
    sys.path.insert(0, HERE)
    try:
        import demo_browser
    except ImportError:
        return {"ran": False, "nobody_saw": True, "failures": [], "warnings": [],
                "first_line": "NOBODY SAW THIS DEMO: scripts/demo_browser.py is not available, only the static check ran."}
    states = read_json(os.path.join(demo_dir, "check", "states.json"))
    exceptions = result["script"].get("exceptions") or []
    table = load_durations()
    extra = {} if only_steps is None else {"only_steps": only_steps}
    return demo_browser.run(demo_dir, states, result["computed_ms"], result["limits"], exceptions,
                            table.get("measure_tolerance_ms", 400), **extra)


def cmd_state(args):
    result = run_static(args.dir)
    if result["report"].errors:
        print_findings(result["report"])
        return 1
    states = write_states(args.dir, result["points"])
    print(f"{len(states)} states written to {os.path.join(args.dir, 'check', 'states.json')}")
    return 0


def cmd_build(args):
    page, result = build_page(args.dir)
    if page is None:
        print_findings(result["report"])
        return 1
    out = os.path.join(args.dir, "demo.html")
    print(f"built {out} ({len(page)} bytes)")
    if args.open:
        import webbrowser
        webbrowser.open("file://" + os.path.abspath(out))
    return 0


def cmd_init(args):
    demo_dir = args.dir
    script_path = os.path.join(demo_dir, "script.json")
    if os.path.exists(script_path):
        print(f"{script_path} already exists: init never overwrites a script")
        return 1
    lang = args.lang or config_language()
    pt = lang == "pt-BR"
    script = {
        "version": 1, "title": "", "lang": lang, "limits": {}, "exceptions": [], "values": {}, "names": [],
        "technical_terms": [], "screens": [],
        "chapters": [{"id": "open", "title": "Abrir" if pt else "Open"}],
        "steps": [{"id": "request", "chapter": "open", "title": "O pedido" if pt else "The request",
                   "scene": "terminal", "layout": "screen", "narration": "", "note": "",
                   "moments": [{"type": "terminal", "line": {"id": "r1", "kind": "request", "text": ""}}]}],
    }
    os.makedirs(os.path.join(demo_dir, "screens"), exist_ok=True)
    write_json(script_path, script)
    print(f"created {script_path} and {os.path.join(demo_dir, 'screens')}")
    return 0


def config_language():
    try:
        return read_json(os.path.join(os.path.expanduser("~"), ".config", "devflow", "config.json")).get("language") or "en"
    except (OSError, ValueError):
        return "en"


SECRET_PATTERNS = [
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer-token", re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{16,}")),
    ("credential", re.compile(r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9/+_.-]{8,})")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("internal-domain", re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:internal|corp|local|lan|intranet|home)\b", re.I)),
    ("private-ip", re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
    ("cpf", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("cnpj", re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")),
]
SAFE_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "test", "invalid", "localhost")


def mask(value):
    return value[:3] + "..." + value[-2:] if len(value) > 8 else value[:2] + "..."


def secret_files(demo_dir):
    files = [os.path.join(demo_dir, "script.json")]
    screens = os.path.join(demo_dir, "screens")
    if os.path.isdir(screens):
        files += [os.path.join(screens, n) for n in sorted(os.listdir(screens)) if n.endswith(".html")]
    files.append(os.path.join(demo_dir, "demo.html"))
    return [f for f in files if os.path.isfile(f)]


def scan_secrets(demo_dir, domains=(), allow=()):
    findings = []
    custom = [re.compile(rf"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.{re.escape(d.lstrip('.'))}\b|\b{re.escape(d.lstrip('.'))}\b", re.I)
              for d in domains]
    for path in secret_files(demo_dir):
        text = read_text(path)
        if path.endswith("demo.html"):
            text = re.sub(r"<style\b.*?</style>", "", text, flags=re.S | re.I)
            text = re.sub(r"<script(?![^>]*application/json)[^>]*>.*?</script>", "", text, flags=re.S | re.I)
        for n, line in enumerate(text.splitlines(), 1):
            patterns = list(SECRET_PATTERNS) + [("internal-domain", c) for c in custom]
            for kind, pattern in patterns:
                for m in pattern.finditer(line):
                    value = m.group(0)
                    if kind == "email" and value.lower().endswith(SAFE_EMAIL_DOMAINS):
                        continue
                    if any(a and a in value for a in allow):
                        continue
                    findings.append({"file": os.path.relpath(path, demo_dir), "line": n, "kind": kind, "value": mask(value)})
    return findings


def cmd_secrets(args):
    findings = scan_secrets(args.dir, args.domain or [], args.allow or [])
    for f in findings:
        print(f"{f['file']}:{f['line']}  {f['kind']}  {f['value']}")
    print(f"{len(findings)} possible secrets. Confirm the list with the user; --allow <value> silences a confirmed one.")
    return 1 if findings else 0


def cmd_changed(args):
    result = run_static(args.dir)
    if result["report"].errors:
        print_findings(result["report"])
        return 1
    changed, removed, first = changed_steps(args.dir, fingerprints(result))
    if args.json:
        print(json.dumps({"changed": changed, "removed": removed, "first_package": first}))
        return 0
    print("no package yet: every step counts as changed" if first else f"{len(changed)} changed since the last package")
    for sid in changed:
        print(f"changed  {sid}")
    for sid in removed:
        print(f"removed  {sid}")
    return 0


CHECKLIST = [
    "For each screen, before seeing its name: which product is this? Wrong or hesitant: the screen is not recognizable.",
    "Reading only the step titles in order: does the story of the process come through?",
    "Do the chapter names tell an arc from the request to the result?",
    "Is the ring on the thing the narration talks about?",
    "Is everything the narration states visible on the screen?",
    "Is the sentence clear to someone who never saw the process? A technical term outside the note?",
    "Does the note talk about what is on the screen now, not a neighbor step?",
    "Does the step bring a new idea? Would it be missed?",
    "In transformation and classification steps: looking at the beats, is it clear what the agent did and why?",
    "In decisions: does the \"why\" tell the cause, or only repeat the conclusion?",
    "Does any screen compete with the ring? Can a screen color be mistaken for the focus or for \"Your turn\"?",
    "Does the same thing appear under two names?",
    "In rewritten lines: can the viewer link the Memory line to the source?",
    "Does any sentence present a search without findings as a deduction, or the reverse?",
    "Does any sentence make the viewer calculate or guess?",
    "Is each \"Your turn\" a real decision of the process, with plausible options?",
    "Does the consequence of each option teach something?",
    "Read whole, is each path a coherent story? Does the step after a branch make sense coming from each branch?",
    "Do the example's names, numbers and files match from one screen to the next?",
    "Does the end show the real result of the process, clearly as the end?",
    "Is each limit exception justified?",
    "On the 390 shots: does the story still come through?",
]


def rewritten_lines(result, include):
    out = []
    for step in result["script"]["steps"]:
        if step["id"] not in include:
            continue
        blocks = [step.get("moments") or []] + [o.get("moments") or [] for o in (step.get("choice") or {}).get("options", [])]
        for moments in blocks:
            for m in moments:
                if m.get("type") == "collect" and m["line"].get("rewritten"):
                    source = result["screens"].get(m["from"].split(".", 1)[0], {}).get("targets", {}).get(m["from"].split(".", 1)[1])
                    original = norm(source["copy"] if source and source["copy"] is not None else (source or {}).get("text", ""))
                    out.append({"step": step["id"], "line": m["line"]["id"], "source": original, "text": m["line"]["text"]})
    return out


def cmd_package(args):
    result = run_static(args.dir)
    if result["report"].errors:
        print_findings(result["report"])
        return 1
    demo_dir, script = args.dir, result["script"]
    write_states(demo_dir, result["points"])
    prints = fingerprints(result)
    changed, removed, first = changed_steps(demo_dir, prints)
    include = [s["id"] for s in script["steps"] if not args.changed or s["id"] in changed]
    out = os.path.join(demo_dir, "check", "review-package")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    summary = path_summary(result)
    on_paths = {}
    for p in summary:
        for sid in p["steps"]:
            on_paths.setdefault(sid, []).append(p["path"])
    steps = [{"id": s["id"], "title": s["title"], "chapter": s["chapter"], "scene": s.get("scene"), "layout": s["layout"],
              "narration": s["narration"], "note": s["note"], "paths": on_paths.get(s["id"], [])}
             for s in script["steps"] if s["id"] in include]
    write_json(os.path.join(out, "steps.json"), steps)
    write_json(os.path.join(out, "paths.json"), summary)
    write_json(os.path.join(out, "exceptions.json"), script.get("exceptions") or [])
    rewritten = rewritten_lines(result, include)
    write_json(os.path.join(out, "rewritten.json"), rewritten)
    index_path = os.path.join(demo_dir, "check", "index.json")
    browser_found = os.path.isfile(index_path)
    copied = []
    if browser_found:
        index = read_json(index_path)
        entries = index if isinstance(index, list) else index.get("shots", index)
        if isinstance(entries, list):
            entries = [e for e in entries if not isinstance(e, dict) or e.get("step") in include]
        write_json(os.path.join(out, "index.json"), entries)
    for folder in ("sheets", "shots"):
        source = os.path.join(demo_dir, "check", folder)
        if not os.path.isdir(source):
            continue
        for name in sorted(os.listdir(source)):
            owners = [s["id"] for s in script["steps"] if re.match(rf"{re.escape(s['id'])}([-_.@]|$)", name)]
            if owners and max(owners, key=len) in include:
                os.makedirs(os.path.join(out, folder), exist_ok=True)
                shutil.copy2(os.path.join(source, name), os.path.join(out, folder, name))
                copied.append(f"{folder}/{name}")
    lines = [f"# Review package: {script['title']}", "",
             "Answer with JSON lines, one finding per line, nothing else, in a file `devflow demo review-answer` will read.",
             "Fields: `step` (a step id), `path` (a path key from the list below, or `all`), `item` (a checklist number from 1 to 22),",
             "`problem`, `fix`, `severity` (`required`, `important` or `nice`). Look at the screens before reading the script.", "",
             "Example line:", "",
             "```", json.dumps({"step": script["steps"][0]["id"], "path": "default", "item": 6, "problem": "what is wrong",
                               "fix": "what to change", "severity": "important"}), "```", "",
             f"Steps in this package: {', '.join(include) or 'none'}" + (" (only the ones changed since the last package)" if args.changed else ""),
             ""]
    if not browser_found:
        lines += ["**No browser output found (`check/index.json`): nobody has seen this demo yet. Run `demo check` first.**", ""]
    lines += ["## Paths", ""] + [f"- path `{p['path']}`: {' > '.join(p['steps'])} ({p['count']} steps, about {round(p['ms'] / 1000)} s)" for p in summary]
    lines += ["", "## Steps", ""]
    for s in steps:
        lines.append(f"- `{s['id']}` ({s['title']}, paths {s['paths']}): {s['narration']} Note: {s['note']}")
    lines += ["", "## Limit exceptions", ""] + [f"- {e['step']}: {e['limit']} = {e['value']}, because {e['reason']}" for e in script.get("exceptions") or []]
    lines += ["", "## Rewritten lines", ""] + [f"- {r['step']}/{r['line']}: \"{r['source']}\" became \"{r['text']}\"" for r in rewritten]
    lines += ["", "## Checklist", ""] + [f"{n}. {item}" for n, item in enumerate(CHECKLIST, 1)]
    write_text(os.path.join(out, "package.md"), "\n".join(lines) + "\n")
    write_json(manifest_path(demo_dir), {"steps": prints, "order": [s["id"] for s in script["steps"]]})
    print(f"package in {out}: {len(include)} steps, {len(rewritten)} rewritten lines, {len(copied)} images")
    if not browser_found:
        print("warning: no browser output yet (check/index.json): the package has no images")
    return 0


SEVERITIES = ("required", "important", "nice")
ANSWER_FIELDS = ("step", "path", "item", "problem", "fix", "severity")


def validate_answer(text, step_ids, path_keys):
    findings, problems = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            problems.append(f"line {n}: not valid JSON")
            continue
        if not isinstance(item, dict):
            problems.append(f"line {n}: not a JSON object")
            continue
        missing = [k for k in ANSWER_FIELDS if k not in item or item[k] in (None, "")]
        if missing:
            problems.append(f"line {n}: missing {', '.join(missing)}")
            continue
        extra = [k for k in item if k not in ANSWER_FIELDS]
        if extra:
            problems.append(f"line {n}: unknown field(s) {', '.join(extra)}")
        if item["step"] not in step_ids:
            problems.append(f"line {n}: step '{item['step']}' does not exist")
        if item["severity"] not in SEVERITIES:
            problems.append(f"line {n}: severity '{item['severity']}' is not one of {', '.join(SEVERITIES)}")
        number = item["item"]
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= len(CHECKLIST):
            problems.append(f"line {n}: item must be a checklist number from 1 to {len(CHECKLIST)}")
        path = item["path"]
        if path != "all" and path not in path_keys:
            problems.append(f"line {n}: path '{path}' is not \"all\" or one of: {', '.join(sorted(path_keys))}")
        findings.append(item)
    return findings, problems


def cmd_review_answer(args):
    result = run_static(args.dir)
    if result["report"].errors:
        print_findings(result["report"])
        return 1
    if not os.path.isfile(args.input):
        print(f"{args.input} not found")
        return 1
    ids = {s["id"] for s in result["script"]["steps"]}
    keys = {p["path"] for p in path_summary(result)}
    findings, problems = validate_answer(read_text(args.input), ids, keys)
    if problems:
        for problem in problems:
            print(f"error {problem}")
        return 1
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES}
    write_json(os.path.join(args.dir, "check", "review.json"), {"findings": findings, "counts": counts})
    print(", ".join(f"{counts[s]} {s}" for s in SEVERITIES))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "check", "state", "build", "secrets", "changed", "package", "review-answer"):
        p = sub.add_parser(name)
        p.add_argument("--dir", required=True)
        if name == "review-answer":
            p.add_argument("--input", required=True)
        if name == "init":
            p.add_argument("--lang")
        if name == "check":
            p.add_argument("--static", action="store_true")
            p.add_argument("--changed", action="store_true")
        if name == "build":
            p.add_argument("--open", action="store_true")
        if name == "secrets":
            p.add_argument("--domain", action="append")
            p.add_argument("--allow", action="append")
        if name == "changed":
            p.add_argument("--json", action="store_true")
        if name == "package":
            p.add_argument("--changed", action="store_true")
    args = parser.parse_args(argv)
    return {"init": cmd_init, "check": cmd_check, "state": cmd_state, "build": cmd_build, "secrets": cmd_secrets,
            "changed": cmd_changed, "package": cmd_package, "review-answer": cmd_review_answer}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
