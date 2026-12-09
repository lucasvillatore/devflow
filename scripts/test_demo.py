#!/usr/bin/env python3
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import demo

FIXTURE = os.path.join(HERE, "fixtures", "demo")
REAL_TEMPLATES = os.path.join(os.path.dirname(HERE), "templates", "demo")

STATE_KEYS = {"step", "beat", "path", "scene", "layout", "ring", "agent", "terminal", "memory", "shown", "hidden",
              "marks", "texts", "links", "choice", "try", "seen"}

SHELL = (
    '<!doctype html><html lang="@@DEMO_LANG@@"><head><meta charset="utf-8"><title>@@DEMO_TITLE@@</title>'
    "<style>@@DEMO_CSS@@</style></head><body><div id=\"demo-stage\">@@DEMO_SCREENS@@</div>"
    '<script type="application/json" id="demo-script">@@DEMO_SCRIPT@@</script>'
    '<script type="application/json" id="demo-labels">@@DEMO_LABELS@@</script>'
    '<script type="application/json" id="demo-durations">@@DEMO_DURATIONS@@</script>'
    "<script>@@DEMO_JS@@</script></body></html>"
)


def fixture_copy(tmp):
    target = os.path.join(tmp, "demo")
    shutil.copytree(FIXTURE, target, ignore=shutil.ignore_patterns("check", "demo.html"))
    return target


def load(path):
    with open(os.path.join(path, "script.json"), encoding="utf-8") as f:
        return json.load(f)


def save(path, script):
    with open(os.path.join(path, "script.json"), "w", encoding="utf-8") as f:
        json.dump(script, f, ensure_ascii=False, indent=2)


def step_of(script, sid):
    return next(s for s in script["steps"] if s["id"] == sid)


def append_screen(path, name, text):
    with open(os.path.join(path, "screens", name + ".html"), "a", encoding="utf-8") as f:
        f.write("\n" + text)


def run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = demo.main(argv)
    return code, out.getvalue()


def make_templates(tmp, engine_js="var ok = 1;", engine_css=".engine { color: #111; }"):
    target = os.path.join(tmp, "templates")
    os.makedirs(target)
    for name in ("durations.json", "labels.json"):
        shutil.copy(os.path.join(REAL_TEMPLATES, name), target)
    for name, text in (("shell.html", SHELL), ("engine.js", engine_js), ("engine.css", engine_css)):
        with open(os.path.join(target, name), "w", encoding="utf-8") as f:
            f.write(text)
    return target


def set_moments(script, sid, moments):
    step_of(script, sid)["moments"] = moments


def m_script_format(s, p):
    s["version"] = 2


def m_lang(s, p):
    s["lang"] = "xx"


def m_limits_unknown(s, p):
    s["limits"]["bogus"] = 1


def m_limits_type(s, p):
    s["limits"]["steps_max"] = "many"


def m_exception_invalid(s, p):
    s["exceptions"][0]["reason"] = ""


def m_placeholder(s, p):
    step_of(s, "read-pr")["narration"] += " {{nope}}"


def m_screen_id(s, p):
    s["screens"][0]["id"] = "Bad Id"


def m_screen_reserved(s, p):
    s["screens"].append({"id": "memory", "place": "x", "short": "x", "file": "screens/pr.html"})


def m_screen_file(s, p):
    s["screens"][0]["file"] = "screens/nope.html"


def screen_rule(snippet):
    return lambda s, p: append_screen(p, "pr", snippet)


def m_lines_max(s, p):
    append_screen(p, "pr", "".join(f"<div data-line>row {n}</div>" for n in range(13)))


def m_step_id(s, p):
    step_of(s, "read-pr")["id"] = "Bad Id"


def m_step_id_duplicate(s, p):
    s["steps"][1]["id"] = s["steps"][0]["id"]


def m_chapter_missing(s, p):
    step_of(s, "read-pr")["chapter"] = "nowhere"


def m_title_required(s, p):
    del step_of(s, "read-pr")["title"]


def m_title_max(s, p):
    step_of(s, "read-pr")["title"] = "T" * 31


def m_title_duplicate(s, p):
    step_of(s, "read-pr")["title"] = step_of(s, "request")["title"]


def m_chapter_title_max(s, p):
    s["chapters"][0]["title"] = "C" * 21


def m_chapter_duplicate(s, p):
    s["chapters"][1]["id"] = s["chapters"][0]["id"]


def m_layout_invalid(s, p):
    step_of(s, "read-pr")["layout"] = "wide"


def m_layout_memory_scene(s, p):
    step_of(s, "read-pr")["layout"] = "memory"


def m_scene_missing(s, p):
    del step_of(s, "read-pr")["scene"]


def m_scene_unknown(s, p):
    step_of(s, "read-pr")["scene"] = "mars"


def m_narration_required(s, p):
    step_of(s, "read-pr")["narration"] = ""


def m_narration_max(s, p):
    step_of(s, "read-pr")["narration"] = "x" * 111


def m_narration_sentences(s, p):
    step_of(s, "read-pr")["narration"] = "One. Two. Three."


def m_note_required(s, p):
    step_of(s, "read-pr")["note"] = ""


def m_note_max(s, p):
    step_of(s, "read-pr")["note"] = "n" * 161


def m_moment_type(s, p):
    step_of(s, "read-pr")["moments"].append({"type": "zoom"})


def m_moment_field(s, p):
    step_of(s, "read-pr")["moments"] = [{"type": "agent"}]


def m_target_unknown(s, p):
    step_of(s, "read-pr")["moments"][0]["target"] = "pr.nope"


def m_target_scene(s, p):
    step_of(s, "read-pr")["moments"][0]["target"] = "code.line-1"


def m_terminal_kind(s, p):
    step_of(s, "request")["moments"][0]["line"]["kind"] = "shout"


def m_collect_rewritten(s, p):
    step_of(s, "save-criteria")["moments"][0]["line"]["text"] = "Something else entirely"


def m_line_id_duplicate(s, p):
    step_of(s, "save-criteria")["moments"][1]["line"]["id"] = "m1"


def m_origin_max(s, p):
    step_of(s, "read-code")["moments"][1]["line"]["origin"] = "o" * 30


def decide_of(s):
    return next(m for m in step_of(s, "compare")["moments"] if m["type"] == "decide")


def m_memory_target(s, p):
    decide_of(s)["target"] = "memory.zzz"


def m_decide_evidence(s, p):
    decide_of(s)["evidence"] = []


def m_decide_why(s, p):
    decide_of(s)["why"] = ""


def m_decide_kind(s, p):
    decide_of(s)["label"]["kind"] = "meh"


def m_option_explain(s, p):
    step_of(s, "sort-criteria")["moments"][0]["options"][0]["explain"] = ""


def m_chosen(s, p):
    step_of(s, "sort-criteria")["moments"][0]["chosen"] = "nothing"


def m_reason(s, p):
    step_of(s, "sort-criteria")["moments"][0]["reason"] = ""


def m_series(s, p):
    step_of(s, "sort-criteria")["moments"][0]["options"].append({"id": "other", "label": "Other", "explain": "Neither"})


def m_motion_only(s, p):
    step_of(s, "read-pr")["moments"].insert(0, {"type": "text", "target": "pr.counter", "text": "first"})


def m_split_collect(s, p):
    set_moments(s, "read-code", [{"type": "focus", "target": "code.line-2"}])


def m_screen_memory(s, p):
    step_of(s, "read-pr")["moments"].append(
        {"type": "collect", "from": "pr.criterion-1", "line": {"id": "z1", "text": "Failed webhooks are retried up to 3 times"}})


def m_memory_collect(s, p):
    st = step_of(s, "sort-criteria")
    st["layout"] = "memory"
    del st["scene"]
    st["moments"].append({"type": "collect", "from": "pr.criterion-1", "line": {"id": "z1", "text": "x"}})


def m_choice_options(s, p):
    step_of(s, "your-call")["choice"]["options"].pop()


def m_choice_keys(s, p):
    step_of(s, "your-call")["choice"]["options"][1]["key"] = "1"


def m_choice_default(s, p):
    del step_of(s, "your-call")["choice"]["options"][0]["default"]


def m_choice_goto(s, p):
    step_of(s, "your-call")["choice"]["options"][1]["goto"] = "nowhere"


def m_try_target(s, p):
    step_of(s, "read-code")["try"]["target"] = "code.line-1"


def m_next_unknown(s, p):
    step_of(s, "read-pr")["next"] = "nowhere"


def m_unreachable(s, p):
    s["steps"].append({"id": "orphan", "chapter": "result", "title": "Orphan", "scene": "terminal", "layout": "screen",
                       "narration": "Nobody gets here.", "note": "Unreachable.", "moments": []})


def m_cycle(s, p):
    step_of(s, "drop-refused")["next"] = "read-pr"


def m_branch_rejoin(s, p):
    step_of(s, "drop-refused")["next"] = "compare"


def m_no_end(s, p):
    s["steps"][0]["next"] = "request"


def m_first_step(s, p):
    s["steps"][0]["scene"] = "pr"


def m_chapter_neighbors(s, p):
    step_of(s, "sort-criteria")["chapter"] = "open"


def m_steps_min(s, p):
    s["limits"]["steps_min"] = 20


def m_steps_max(s, p):
    s["limits"]["steps_max"] = 3


def m_paths_max(s, p):
    s["limits"]["paths_max"] = 1


def m_step_ms(s, p):
    s["exceptions"] = []


def m_names_avoid(s, p):
    step_of(s, "read-pr")["narration"] = "The agent keeps the context."


def m_technical_term(s, p):
    step_of(s, "read-pr")["narration"] = "The agent uses exponential backoff."


def m_emoji(s, p):
    step_of(s, "read-pr")["narration"] = "The agent reads the PR \U0001F642"


ERROR_RULES = [
    ("script_format", None, m_script_format),
    ("lang", None, m_lang),
    ("limits_unknown", None, m_limits_unknown),
    ("limits_type", None, m_limits_type),
    ("exception_invalid", None, m_exception_invalid),
    ("placeholder_missing", "read-pr", m_placeholder),
    ("screen_id", None, m_screen_id),
    ("screen_reserved_id", None, m_screen_reserved),
    ("screen_file_missing", None, m_screen_file),
    ("screen_script", None, screen_rule("<script>1</script>")),
    ("screen_on_attr", None, screen_rule('<div onclick="x()">a</div>')),
    ("screen_img", None, screen_rule("<img>")),
    ("screen_iframe", None, screen_rule("<iframe></iframe>")),
    ("screen_link", None, screen_rule("<link>")),
    ("screen_external_ref", None, screen_rule('<svg><use href="http://x.example/a.svg"></use></svg>')),
    ("screen_url", None, screen_rule("<style>.a { background: url(x.png) }</style>")),
    ("screen_import", None, screen_rule('<style>@import "x.css";</style>')),
    ("screen_position_fixed", None, screen_rule("<style>.a { position: fixed }</style>")),
    ("screen_animation", None, screen_rule("<style>.a { animation: spin 1s }</style>")),
    ("screen_transition", None, screen_rule("<style>.a { transition: all 1s }</style>")),
    ("screen_keyframes", None, screen_rule("<style>@keyframes spin { from { top: 0 } to { top: 1px } }</style>")),
    ("screen_color_scheme", None, screen_rule("<style>@media (prefers-color-scheme: dark) { .a { color: #fff } }</style>")),
    ("screen_selector_global", None, screen_rule("<style>*, .b { margin: 0 }</style>")),
    ("screen_demo_prefix", None, screen_rule('<div class="demo-x">a</div>')),
    ("screen_focusable", None, screen_rule("<button>x</button>")),
    ("screen_at_rule", None, screen_rule("<style>@font-face { font-family: x }</style>")),
    ("emoji", None, screen_rule("<p>done \U0001F642</p>")),
    ("screen_target_duplicate", None, screen_rule('<p data-target="title">again</p>')),
    ("screen_lines_max", None, m_lines_max),
    ("step_id", None, m_step_id),
    ("step_id_duplicate", "request", m_step_id_duplicate),
    ("chapter_missing", "read-pr", m_chapter_missing),
    ("title_required", "read-pr", m_title_required),
    ("title_max", "read-pr", m_title_max),
    ("title_duplicate", "read-pr", m_title_duplicate),
    ("chapter_title_max", None, m_chapter_title_max),
    ("chapter_duplicate", None, m_chapter_duplicate),
    ("layout_invalid", "read-pr", m_layout_invalid),
    ("layout_memory_scene", "read-pr", m_layout_memory_scene),
    ("scene_missing", "read-pr", m_scene_missing),
    ("scene_unknown", "read-pr", m_scene_unknown),
    ("narration_required", "read-pr", m_narration_required),
    ("narration_max", "read-pr", m_narration_max),
    ("narration_sentences", "read-pr", m_narration_sentences),
    ("note_required", "read-pr", m_note_required),
    ("note_max", "read-pr", m_note_max),
    ("moment_type", "read-pr", m_moment_type),
    ("moment_field", "read-pr", m_moment_field),
    ("target_unknown", "read-pr", m_target_unknown),
    ("target_scene", "read-pr", m_target_scene),
    ("terminal_kind", "request", m_terminal_kind),
    ("collect_rewritten", "save-criteria", m_collect_rewritten),
    ("line_id_duplicate", "save-criteria", m_line_id_duplicate),
    ("origin_max", "read-code", m_origin_max),
    ("memory_target_missing", "compare", m_memory_target),
    ("decide_evidence", "compare", m_decide_evidence),
    ("decide_why", "compare", m_decide_why),
    ("decide_label_kind", "compare", m_decide_kind),
    ("classify_option_explain", "sort-criteria", m_option_explain),
    ("classify_chosen", "sort-criteria", m_chosen),
    ("classify_reason", "sort-criteria", m_reason),
    ("classify_series", "sort-criteria", m_series),
    ("motion_only", "read-pr", m_motion_only),
    ("layout_split_collect", "read-code", m_split_collect),
    ("layout_screen_memory", "read-pr", m_screen_memory),
    ("layout_memory_collect", "sort-criteria", m_memory_collect),
    ("choice_options", "your-call", m_choice_options),
    ("choice_keys", "your-call", m_choice_keys),
    ("choice_default", "your-call", m_choice_default),
    ("choice_goto", "your-call", m_choice_goto),
    ("try_target", "read-code", m_try_target),
    ("next_unknown", "read-pr", m_next_unknown),
    ("unreachable", "orphan", m_unreachable),
    ("cycle", None, m_cycle),
    ("branch_rejoin", "your-call", m_branch_rejoin),
    ("no_end", None, m_no_end),
    ("first_step_terminal", "request", m_first_step),
    ("chapter_neighbors", None, m_chapter_neighbors),
    ("steps_min", None, m_steps_min),
    ("steps_max", None, m_steps_max),
    ("paths_max", None, m_paths_max),
    ("step_ms_max", "sort-criteria", m_step_ms),
    ("names_avoid", "read-pr", m_names_avoid),
    ("technical_term", "read-pr", m_technical_term),
    ("emoji", "read-pr", m_emoji),
]


class StaticRulesTest(unittest.TestCase):
    def test_fixture_passes(self):
        result = demo.run_static(FIXTURE)
        self.assertEqual([demo.format_finding(e) for e in result["report"].errors], [])
        self.assertEqual(result["report"].warnings, [])

    def test_every_static_rule_is_refused_with_step_and_rule(self):
        for rule, step, mutate in ERROR_RULES:
            with self.subTest(rule=rule, mutator=mutate.__name__):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    script = load(path)
                    mutate(script, path)
                    save(path, script)
                    errors = demo.run_static(path)["report"].errors
                    matches = [e for e in errors if e["rule"] == rule and (step is None or e["step"] == step)]
                    self.assertTrue(matches, f"{rule} not reported for {step}; got {[(e['rule'], e['step']) for e in errors]}")
                    text = demo.format_finding(matches[0])
                    self.assertIn(f"[{rule}]", text)
                    if step:
                        self.assertIn(f"step '{step}'", text)

    def test_choices_max_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            script["limits"]["choices_max"] = 0
            save(path, script)
            report = demo.run_static(path)["report"]
            self.assertEqual(report.errors, [])
            self.assertIn("choices_max", [w["rule"] for w in report.warnings])

    def test_unused_exception_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            script["exceptions"].append({"step": "read-pr", "limit": "step_ms_max", "value": 9000, "reason": "spare"})
            save(path, script)
            report = demo.run_static(path)["report"]
            self.assertEqual(report.errors, [])
            self.assertIn("exception_unused", [w["rule"] for w in report.warnings])

    def test_exception_lifts_the_limit_and_is_listed_in_the_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, _ = run(["check", "--dir", path, "--static"])
            self.assertEqual(code, 0)
            with open(os.path.join(path, "check", "report.json"), encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual(report["static"]["exceptions"][0]["step"], "sort-criteria")
            self.assertIn("nobody saw", report["headline"])

    def test_explain_max_is_enforced_with_its_limit_in_the_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            step_of(script, "sort-criteria")["moments"][0]["options"][0]["explain"] = "e" * 81
            save(path, script)
            errors = [e for e in demo.run_static(path)["report"].errors if e["rule"] == "classify_option_explain"]
            self.assertEqual(len(errors), 1)
            self.assertIn("limit 80", errors[0]["message"])
            script["limits"]["explain_max"] = 90
            save(path, script)
            self.assertEqual(demo.run_static(path)["report"].errors, [])

    def test_show_then_hide_in_one_step_is_motion_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            step_of(script, "read-pr")["moments"] += [{"type": "show", "target": "pr.needs-work"},
                                                      {"type": "hide", "target": "pr.needs-work"}]
            save(path, script)
            errors = [e for e in demo.run_static(path)["report"].errors if e["rule"] == "motion_only"]
            self.assertEqual([e["step"] for e in errors], ["read-pr"])
            self.assertIn("shown and hidden", errors[0]["message"])

    def test_motion_only_counts_the_moments_of_the_option_that_plays(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            option = step_of(script, "your-call")["choice"]["options"][0]
            option["moments"].append({"type": "text", "target": "code.verdict", "text": "second"})
            save(path, script)
            errors = [e for e in demo.run_static(path)["report"].errors if e["rule"] == "motion_only"]
            self.assertEqual([e["step"] for e in errors], ["your-call"])
            self.assertIn("choice.options[test]", errors[0]["field"])

    def test_text_set_before_a_choice_and_replaced_by_the_option_is_motion_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            step_of(script, "your-call")["moments"].append({"type": "text", "target": "code.verdict", "text": "before"})
            save(path, script)
            errors = [e for e in demo.run_static(path)["report"].errors if e["rule"] == "motion_only"]
            self.assertTrue(any("choice.options[test]" in e["field"] for e in errors))
            self.assertFalse(any("choice.options[drop]" in e["field"] for e in errors))

    def test_the_agent_line_belongs_to_the_step_so_changing_it_is_not_motion_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            script["limits"]["step_ms_max"] = 8000
            moments = step_of(script, "compare")["moments"]
            moments.insert(0, {"type": "agent", "text": "First thought"})
            moments.append({"type": "agent", "text": "Second thought"})
            save(path, script)
            result = demo.run_static(path)
            self.assertEqual(result["report"].errors, [])
            states = {p["address"]: p["state"] for p in result["points"]}
            self.assertEqual(states["step=compare"]["agent"], "Second thought")
            self.assertEqual(states["step=your-call&beat=0"]["agent"], "")

    def test_a_choice_inside_a_branch_is_reachable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            branch = step_of(script, "drop-refused")
            branch["choice"] = {"prompt": "Ask again or add a check?", "options": [
                {"id": "again", "key": "1", "label": "Ask again", "default": True, "moments": []},
                {"id": "extra-go", "key": "2", "label": "Add a check", "moments": [], "goto": "extra"}]}
            script["steps"].insert(script["steps"].index(branch) + 1, {
                "id": "extra", "chapter": "judge", "title": "An extra check", "scene": "terminal", "layout": "screen",
                "narration": "The agent runs one more check before it answers.",
                "note": "A choice inside a branch leads to its own step.",
                "moments": [{"type": "terminal", "line": {"id": "x2", "kind": "result", "text": "Extra check done"}}],
                "next": "verdict"})
            save(path, script)
            result = demo.run_static(path)
            self.assertEqual([demo.format_finding(e) for e in result["report"].errors], [])
            keys = [p["path"] for p in demo.path_summary(result)]
            self.assertIn("your-call:drop,drop-refused:extra-go", keys)
            self.assertIn("step=verdict&choice=your-call:drop,drop-refused:extra-go", {p["address"] for p in result["points"]})
            step_of(script, "extra")["next"] = "compare"
            save(path, script)
            rules = [e["rule"] for e in demo.run_static(path)["report"].errors]
            self.assertIn("branch_rejoin", rules)

    def test_an_orphan_next_to_a_nested_choice_is_still_unreachable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            script["steps"].insert(script["steps"].index(step_of(script, "verdict")), {
                "id": "orphan", "chapter": "judge", "title": "Orphan", "scene": "terminal", "layout": "screen",
                "narration": "Nobody gets here.", "note": "Unreachable.", "moments": [], "next": "verdict"})
            save(path, script)
            errors = demo.run_static(path)["report"].errors
            self.assertEqual([e["step"] for e in errors if e["rule"] == "unreachable"], ["orphan"])

    def test_bare_memory_id_is_accepted_for_decide_and_classify(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            decide_of(script)["target"] = "m2"
            save(path, script)
            self.assertEqual(demo.run_static(path)["report"].errors, [])

    def test_split_keeps_commas_inside_parentheses(self):
        self.assertEqual(demo.split_top("a:is(b, c), d", ","), ["a:is(b, c)", " d"])


class ScopeCssTest(unittest.TestCase):
    def test_selectors_commas_and_media_are_scoped(self):
        bad = []
        scoped = demo.scope_css(".a, .b > i { color: #111 } @media (max-width: 600px) { .c { margin: 0 } }", "pr",
                                lambda rule, msg: bad.append(rule))
        self.assertEqual(bad, [])
        self.assertIn('[data-screen="pr"] .a,[data-screen="pr"] .b > i{color: #111}', scoped)
        self.assertIn('@media (max-width: 600px){[data-screen="pr"] .c{margin: 0}}', scoped)

    def test_comments_are_dropped(self):
        scoped = demo.scope_css("/* x */ .a { color: #111 }", "pr", lambda *a: None)
        self.assertNotIn("/*", scoped)

    def test_quotes_and_comments_do_not_hide_a_rule(self):
        bad = []
        scoped = demo.scope_css('.a[title="{"]{color:red} body{display:none} #demo-bar{display:none}', "pr",
                                lambda rule, msg: bad.append(rule))
        self.assertEqual(scoped.count('[data-screen="pr"] '), 3)
        self.assertIn('[data-screen="pr"] body{display:none}', scoped)
        self.assertIn('[data-screen="pr"] #demo-bar{display:none}', scoped)
        self.assertIn("screen_selector_global", bad)
        self.assertIn("screen_demo_prefix", bad)

    def test_a_quote_inside_a_comment_and_a_comment_inside_a_quote(self):
        bad = []
        scoped = demo.scope_css('/* " { */ .a::before{content:"/*"} .b{color:red} .c[title="a,b"], .d{margin:0}', "pr",
                                lambda rule, msg: bad.append(rule))
        self.assertEqual(bad, [])
        self.assertEqual(scoped.count('[data-screen="pr"] '), 4)
        self.assertIn('[data-screen="pr"] .b{color:red}', scoped)
        self.assertIn('[data-screen="pr"] .c[title="a,b"],[data-screen="pr"] .d{margin:0}', scoped)

    def test_media_rule_with_a_quoted_brace(self):
        bad = []
        scoped = demo.scope_css('@media (min-width: 1px) { .a[title="}"]{color:red} body{margin:0} }', "pr",
                                lambda rule, msg: bad.append(rule))
        self.assertIn("screen_selector_global", bad)
        self.assertEqual(scoped.count('[data-screen="pr"] '), 2)


class StateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = demo.run_static(FIXTURE)
        cls.states = {p["address"]: p["state"] for p in cls.result["points"]}

    def test_every_point_has_the_canonical_keys(self):
        self.assertGreater(len(self.states), 50)
        for address, state in self.states.items():
            self.assertEqual(set(state), STATE_KEYS, address)

    def test_state_is_a_pure_function_of_the_script(self):
        again = {p["address"]: p["state"] for p in demo.compute_points(self.result["script"])}
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(self.states, sort_keys=True))

    def test_committed_states_json_matches(self):
        with open(os.path.join(FIXTURE, "check", "states.json"), encoding="utf-8") as f:
            committed = json.load(f)
        self.assertEqual(committed, json.loads(json.dumps(self.states)))

    def test_choices_are_in_the_address_and_seen_is_computed(self):
        drop = self.states["step=verdict&choice=your-call:drop"]
        test = self.states["step=verdict&choice=your-call:test"]
        self.assertIn("drop-refused", drop["seen"])
        self.assertNotIn("drop-refused", test["seen"])
        self.assertEqual(drop["seen"], drop["path"][:-1])
        self.assertEqual(drop["path"][-1], "verdict")
        self.assertEqual(self.states["step=request&beat=0"]["seen"], [])

    def test_choice_is_pending_then_picked(self):
        pending = self.states["step=your-call&beat=1"]
        self.assertEqual(pending["choice"], {"open": True, "picked": None})
        self.assertEqual(pending["ring"], {"target": "choice", "pulse": True})
        self.assertFalse(self.states["step=your-call&beat=0"]["choice"]["open"])
        picked = self.states["step=your-call&beat=2&choice=your-call:drop"]
        self.assertEqual(picked["choice"], {"open": False, "picked": "drop"})
        self.assertFalse(picked["ring"]["pulse"])
        final = self.states["step=your-call&choice=your-call:test"]
        self.assertEqual(final["texts"]["code.verdict"], "1 test fails: the delay stays at 1 s")
        self.assertEqual(final["marks"]["code.line-4"], ["failing"])

    def test_collect_line_appears_at_landing_and_badge_at_the_stamp(self):
        self.assertEqual(self.states["step=save-criteria&beat=2"]["memory"], [])
        landed = self.states["step=save-criteria&beat=3"]["memory"]
        self.assertEqual([m["id"] for m in landed], ["m1"])
        self.assertIsNone(landed[0]["origin"])
        self.assertEqual(self.states["step=save-criteria&beat=4"]["memory"][0]["origin"], "PR")
        self.assertEqual(self.states["step=read-code"]["memory"][2]["origin"], "code:44")

    def test_ring_follows_the_collect_and_is_kept_only_when_it_matches(self):
        self.assertEqual(self.states["step=save-criteria&beat=1"]["ring"]["target"], "pr.criterion-1")
        self.assertEqual(self.states["step=save-criteria&beat=3"]["ring"]["target"], "memory.m1")
        self.assertEqual(self.states["step=compare&beat=0"]["ring"]["target"], "memory.m3")
        self.assertIsNone(self.states["step=your-call&beat=0"]["ring"]["target"])
        self.assertIsNone(self.states["step=read-code&beat=0"]["ring"]["target"])

    def test_decide_draws_links_then_label_then_why(self):
        self.assertEqual(self.states["step=compare&beat=4"]["links"], [["code.line-2", "memory.m2"]])
        self.assertEqual(self.states["step=compare&beat=4"]["memory"][1]["label"], {"kind": "class", "text": "Quality"})
        done = self.states["step=compare"]
        self.assertEqual(done["links"], [["code.line-2", "memory.m2"], ["code.line-4", "memory.m2"]])
        self.assertEqual(done["memory"][1]["label"], {"kind": "diverges", "text": "Diverges"})
        self.assertIn("fixed 1 second", done["memory"][1]["why"])
        self.assertEqual(self.states["step=your-call&beat=0"]["links"], [])

    def test_classify_stamps_label_and_keeps_the_reason(self):
        done = self.states["step=sort-criteria"]
        self.assertEqual(done["memory"][0]["label"], {"kind": "class", "text": "Behavior"})
        self.assertEqual(done["memory"][1]["reason"], "It sets how the retries are spaced")
        self.assertEqual(self.states["step=sort-criteria&beat=3"]["ring"]["target"], "modal.quality")

    def test_try_is_available_only_at_the_end_of_its_step(self):
        self.assertEqual(self.states["step=read-code"]["try"], {"available": True, "open": False})
        self.assertFalse(self.states["step=read-code&beat=3"]["try"]["available"])

    def test_agent_line_is_empty_in_the_terminal_and_resets_each_step(self):
        self.assertEqual(self.states["step=request"]["agent"], "")
        self.assertEqual(self.states["step=compare"]["agent"], "Comparing the code with the criteria")
        self.assertEqual(self.states["step=your-call&beat=0"]["agent"], "")

    def test_marks_texts_shown_and_hidden_persist_across_steps(self):
        later = self.states["step=your-call&beat=0"]
        self.assertEqual(later["marks"]["pr.sentence-1"], ["numbered"])
        self.assertEqual(later["texts"]["pr.counter"], "2 sentences")
        self.assertEqual(later["hidden"], ["pr.draft"])

    def test_terminal_shows_the_last_twelve_lines(self):
        lines = [{"type": "terminal", "line": {"id": f"l{n}", "kind": "call", "text": f"call {n}"}} for n in range(14)]
        script = {"steps": [{"id": "a", "layout": "screen", "scene": "terminal", "moments": lines}], "screens": []}
        state = demo.state_at(demo.make_ctx(script), ["a"], 0, None, {})
        self.assertEqual(len(state["terminal"]), 12)
        self.assertEqual(state["terminal"][0]["id"], "l2")

    def test_memory_layout_has_no_scene(self):
        script = {"steps": [{"id": "a", "layout": "memory", "moments": []}], "screens": []}
        self.assertIsNone(demo.state_at(demo.make_ctx(script), ["a"], 0, None, {})["scene"])

    def test_addresses_are_unique_and_final_has_no_beat(self):
        points = self.result["points"]
        self.assertEqual(len({p["address"] for p in points}), len(points))
        self.assertIn("step=verdict&choice=your-call:test", self.states)
        self.assertTrue(all("beat=None" not in a for a in self.states))


class BuildTest(unittest.TestCase):
    def test_build_makes_one_page_with_scoped_css_and_escaped_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            step_of(script, "read-pr")["note"] = "Tricky </script><b> & @@DEMO_JS@@ text."
            save(path, script)
            templates = make_templates(tmp, engine_js='var s = "</script>";')
            page, result = demo.build_page(path, templates)
            self.assertIsNotNone(page, [demo.format_finding(e) for e in result["report"].errors])
            self.assertEqual(page.count("<script"), page.count("</script>"))
            body = re.search(r'id="demo-script">(.*?)</script>', page, re.S).group(1)
            built = json.loads(body)
            self.assertEqual(step_of(built, "read-pr")["note"], "Tricky </script><b> & @@DEMO_JS@@ text.")
            self.assertEqual(built["values"]["pr"], "#57")
            self.assertEqual(step_of(built, "request")["moments"][0]["line"]["text"], "Review #57 of shop-api and say if it can merge.")
            self.assertIn('[data-screen="pr"] .pr-page', page)
            self.assertIn('[data-screen="code"] .cd-page', page)
            self.assertNotIn("<style>\n.pr-page", page)
            self.assertIn('<section class="demo-screen" data-screen="pr" hidden>', page)
            self.assertEqual(demo.external_refs(page), [])
            self.assertTrue(os.path.isfile(os.path.join(path, "demo.html")))
            labels = json.loads(re.search(r'id="demo-labels">(.*?)</script>', page, re.S).group(1))
            self.assertEqual(labels["next"], "Next")

    def test_build_stops_on_static_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            script = load(path)
            step_of(script, "read-pr")["narration"] = "x" * 200
            save(path, script)
            page, result = demo.build_page(path, make_templates(tmp))
            self.assertIsNone(page)
            self.assertFalse(os.path.exists(os.path.join(path, "demo.html")))
            code, out = run(["build", "--dir", path])
            self.assertEqual(code, 1)
            self.assertIn("[narration_max]", out)

    def test_build_refuses_a_shell_without_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            templates = make_templates(tmp)
            with open(os.path.join(templates, "shell.html"), "w", encoding="utf-8") as f:
                f.write("<html></html>")
            page, result = demo.build_page(path, templates)
            self.assertIsNone(page)
            self.assertIn("build", [e["rule"] for e in result["report"].errors])

    def test_external_references_are_found(self):
        page = ('<html><head><link rel="stylesheet" href="x.css"><style>.a{background:url(http://x/a.png)}</style></head>'
                '<body><img src="https://x/a.png"><a href="#ok">a</a></body></html>')
        found = demo.external_refs(page)
        self.assertTrue(any("link" in f for f in found))
        self.assertTrue(any("url(" in f for f in found))
        self.assertTrue(any("src=" in f for f in found))
        clean = ('<p data-copy="see http://example.com" title="https://x">see http://example.com</p><a href="#x">a</a>'
                 '<style>.a{background:url(data:image/png;base64,AAAA)}</style>')
        self.assertEqual(demo.external_refs(clean), [])

    def test_every_way_to_reach_outside_is_found_in_the_built_page(self):
        cases = [
            '<video poster="https://x.example/a.png"></video>',
            '<picture><source srcset="https://x.example/a.png 1x"></picture>',
            '<table><tr><td background="https://x.example/a.png">x</td></tr></table>',
            '<object data="https://x.example/a.swf"></object>',
            '<form action="https://x.example/post"></form>',
            '<button formaction="//x.example/p">x</button>',
            '<svg><image xlink:href="https://x.example/a.png"></image></svg>',
            '<svg><use href="https://x.example/s.svg#a"></use></svg>',
            '<div foo="data:text/html,x">x</div>',
            '<div foo="file:///etc/hosts">x</div>',
            '<div style="background-image: image-set(\'a.png\' 1x)">x</div>',
            '<div style="background:url(a.png)">x</div>',
            '<style>.a{background:image-set("a.png" 1x)}</style>',
            '<style>.a{background:URL( a.png )}</style>',
            '<style>.a{background:u\\72l(a.png)}</style>',
            '<style>.a{background:image-set("data:image/png;base64,AAAA" 1x, "http://x.example/a.png" 2x)}</style>',
            '<style>@import "x.css";</style>',
            '<meta http-equiv="refresh" content="0;url=http://x.example">',
            '<a href="//x.example">a</a>',
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                self.assertTrue(demo.external_refs("<html><body>" + snippet + "</body></html>"), snippet)

    def test_every_way_to_reach_outside_is_refused_in_a_screen(self):
        cases = [
            '<video poster="https://x.example/a.png"></video>',
            '<picture><source srcset="https://x.example/a.png 1x"></picture>',
            '<table><tr><td background="https://x.example/a.png">x</td></tr></table>',
            '<object data="https://x.example/a.swf"></object>',
            '<form action="https://x.example/post"></form>',
            '<div formaction="//x.example/p">x</div>',
            '<svg><image xlink:href="https://x.example/a.png"></image></svg>',
            '<svg><use href="https://x.example/s.svg#a"></use></svg>',
            '<div foo="data:text/html,x">x</div>',
            '<div style="background-image: image-set(\'a.png\' 1x)">x</div>',
            '<div style="background:url(a.png)">x</div>',
            '<style>.a{background:image-set("a.png" 1x)}</style>',
            '<style>.a{background:-webkit-image-set("a.png" 1x)}</style>',
            '<style>.a{background:URL( a.png )}</style>',
            '<style>.a{background:u\\72l(a.png)}</style>',
            '<style>@import url("x.css");</style>',
        ]
        wanted = {"screen_external_ref", "screen_url", "screen_image_set", "screen_import"}
        for snippet in cases:
            with self.subTest(snippet=snippet):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", snippet)
                    rules = {e["rule"] for e in demo.run_static(path)["report"].errors}
                    self.assertTrue(rules & wanted, f"{snippet}: {rules}")

    def test_data_is_refused_in_a_screen_and_accepted_in_the_built_page(self):
        cases = ['<style>.a{background:url(data:image/png;base64,AAAA)}</style>',
                 '<svg><rect fill="url(data:image/svg+xml;base64,AAAA)"/></svg>',
                 '<style>.a{background:image-set("data:image/png;base64,AAAA" 1x)}</style>']
        for snippet in cases:
            with self.subTest(snippet=snippet):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", snippet)
                    errors = demo.run_static(path)["report"].errors
                    self.assertTrue([e for e in errors if e["rule"] in ("screen_url", "screen_image_set")], snippet)
                    self.assertTrue(any("data:" in e["message"] for e in errors), errors)
        self.assertEqual(demo.external_refs('<style>.a{background:url(data:image/png;base64,AAAA)}</style>'), [])
        self.assertEqual(demo.external_refs('<style>.a{background:image-set("data:image/png;base64,AAAA" 1x)}</style>'), [])
        self.assertEqual(demo.external_refs('<svg><rect fill="url(data:image/svg+xml;base64,AAAA)"/></svg>'), [])

    def test_hand_drawn_svg_with_namespaces_passes_and_builds(self):
        drawing = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="40" height="20" '
                   'viewBox="0 0 40 20"><defs><linearGradient id="g"><stop offset="0" stop-color="#111"/></linearGradient>'
                   '<mask id="m"><rect width="40" height="20" fill="#fff"/></mask></defs>'
                   '<rect width="40" height="20" fill="url(#g)" mask="url(#m)" filter="url(#f)" clip-path="url(#c)" '
                   'marker-start="url(#s)" marker-end="url(#e)"/><use xlink:href="#g"/></svg>'
                   '<div itemscope itemtype="https://schema.org/Thing">x</div>')
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            append_screen(path, "pr", drawing)
            self.assertEqual([demo.format_finding(e) for e in demo.run_static(path)["report"].errors], [])
            page, result = demo.build_page(path, make_templates(tmp))
            self.assertIsNotNone(page, [demo.format_finding(e) for e in result["report"].errors])
            self.assertIn('xmlns="http://www.w3.org/2000/svg"', page)
        self.assertEqual(demo.external_refs(drawing), [])

    def test_svg_presentation_attributes_follow_the_same_rule_as_css(self):
        for attribute in ("mask", "filter", "fill", "clip-path", "marker-start", "marker-mid", "marker-end", "stroke"):
            external = f'<svg><rect {attribute}="url(https://x.example/a.svg#m)"/></svg>'
            local = f'<svg><rect {attribute}="url(#m)"/></svg>'
            with self.subTest(attribute=attribute):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", external)
                    rules = {e["rule"] for e in demo.run_static(path)["report"].errors}
                    self.assertIn("screen_url", rules)
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", local)
                    self.assertEqual(demo.run_static(path)["report"].errors, [])
                self.assertTrue(demo.external_refs(external))
                self.assertEqual(demo.external_refs(local), [])

    def test_local_url_is_accepted_and_other_targets_are_refused_in_css_and_style(self):
        accepted = ['<style>.a{mask:url(#m)}</style>', '<div style="mask: url(#m)">x</div>',
                    '<style>.a{background:image-set(url(#m) 1x)}</style>', "<style>.a{fill:url('#m')}</style>"]
        refused = ['<style>.a{mask:url(https://x.example/m.svg#m)}</style>', '<div style="mask: url(m.svg#m)">x</div>',
                   '<style>.a{fill:url("//x.example/m.svg")}</style>', '<style>.a{fill:url()}</style>']
        for snippet in accepted:
            with self.subTest(accepted=snippet):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", snippet)
                    self.assertEqual([demo.format_finding(e) for e in demo.run_static(path)["report"].errors], [])
                self.assertEqual(demo.external_refs(snippet), [])
        for snippet in refused:
            with self.subTest(refused=snippet):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    append_screen(path, "pr", snippet)
                    self.assertIn("screen_url", {e["rule"] for e in demo.run_static(path)["report"].errors})
                self.assertTrue(demo.external_refs(snippet))

    def test_plain_text_in_attributes_is_not_a_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            append_screen(path, "pr", '<p title="https://example.com" data-copy="see https://example.com" lang="en">see https://example.com</p>')
            self.assertEqual(demo.run_static(path)["report"].errors, [])

    def test_real_engine_builds_when_it_exists(self):
        missing = [n for n in ("shell.html", "engine.js", "engine.css") if not os.path.isfile(os.path.join(REAL_TEMPLATES, n))]
        if missing:
            self.skipTest("engine files not written yet: " + ", ".join(missing))
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            page, result = demo.build_page(path)
            self.assertIsNotNone(page, [demo.format_finding(e) for e in result["report"].errors])
            self.assertEqual(demo.external_refs(page), [])
            self.assertNotIn("@@DEMO_", page)


class HelpersTest(unittest.TestCase):
    def test_init_creates_a_skeleton_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "demo")
            code, _ = run(["init", "--dir", path, "--lang", "pt-BR"])
            self.assertEqual(code, 0)
            script = load(path)
            self.assertEqual(script["lang"], "pt-BR")
            self.assertEqual(script["steps"][0]["moments"][0]["line"]["kind"], "request")
            self.assertTrue(os.path.isdir(os.path.join(path, "screens")))
            code, out = run(["init", "--dir", path])
            self.assertEqual(code, 1)
            self.assertIn("already exists", out)
            code, out = run(["check", "--dir", path, "--static"])
            self.assertEqual(code, 1)

    def test_secrets_finds_tokens_emails_domains_ips_and_documents(self):
        aws = "AKIA" + "ABCDEFGHIJKLMNOP"
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, _ = run(["secrets", "--dir", path])
            self.assertEqual(code, 0)
            append_screen(path, "pr", "<p>token = abcd1234efgh5678</p><p>ana@acme-corp.com and bob@example.com</p>"
                                      "<p>db.prod.internal 10.1.2.3 123.456.789-09 12.345.678/0001-95</p>"
                                      f"<p>{aws} and shop.acme.io</p>")
            findings = demo.scan_secrets(path, domains=["acme.io"])
            kinds = {f["kind"] for f in findings}
            self.assertTrue({"credential", "email", "internal-domain", "private-ip", "cpf", "cnpj", "aws-key"} <= kinds, kinds)
            self.assertEqual(len([f for f in findings if f["kind"] == "email"]), 1)
            self.assertTrue(all("abcd1234efgh5678" not in f["value"] for f in findings))
            code, out = run(["secrets", "--dir", path, "--allow", "abcd1234efgh5678"])
            self.assertEqual(code, 1)
            self.assertNotIn("credential", out)

    def test_changed_and_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, out = run(["changed", "--dir", path, "--json"])
            first = json.loads(out)
            self.assertTrue(first["first_package"])
            self.assertEqual(len(first["changed"]), 9)
            os.makedirs(os.path.join(path, "check", "sheets"))
            os.makedirs(os.path.join(path, "check", "shots"))
            for name in ("check/sheets/read-pr.png", "check/sheets/compare.png", "check/shots/read-pr-1280.png"):
                with open(os.path.join(path, name), "wb") as f:
                    f.write(b"png")
            with open(os.path.join(path, "check", "index.json"), "w", encoding="utf-8") as f:
                json.dump([{"step": "read-pr", "shot": "read-pr-1280.png"}, {"step": "compare", "shot": "x.png"}], f)
            code, out = run(["package", "--dir", path])
            self.assertEqual(code, 0, out)
            package = os.path.join(path, "check", "review-package")
            with open(os.path.join(package, "package.md"), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("22. ", text)
            self.assertIn("sort-criteria: step_ms_max = 7000, because two items", text)
            self.assertIn("\"Retries wait longer each time\"", text)
            self.assertIn("save-criteria/m2", text)
            with open(os.path.join(package, "rewritten.json"), encoding="utf-8") as f:
                self.assertEqual({r["line"] for r in json.load(f)}, {"m2", "m3"})
            self.assertTrue(os.path.isfile(os.path.join(package, "sheets", "read-pr.png")))
            self.assertTrue(os.path.isfile(os.path.join(package, "shots", "read-pr-1280.png")))
            code, out = run(["changed", "--dir", path, "--json"])
            self.assertEqual(json.loads(out)["changed"], [])
            script = load(path)
            step_of(script, "compare")["note"] = "A new note for the same step."
            save(path, script)
            code, out = run(["changed", "--dir", path, "--json"])
            self.assertEqual(json.loads(out)["changed"], ["compare"])
            code, out = run(["package", "--dir", path, "--changed"])
            self.assertEqual(code, 0, out)
            with open(os.path.join(package, "steps.json"), encoding="utf-8") as f:
                self.assertEqual([s["id"] for s in json.load(f)], ["compare"])
            self.assertFalse(os.path.exists(os.path.join(package, "sheets", "read-pr.png")))
            self.assertTrue(os.path.isfile(os.path.join(package, "sheets", "compare.png")))
            code, out = run(["changed", "--dir", path, "--json"])
            self.assertEqual(json.loads(out)["changed"], [])

    def test_changing_a_screen_changes_the_steps_that_show_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            run(["package", "--dir", path])
            append_screen(path, "code", "<style>.cd-extra { color: #111 }</style>")
            code, out = run(["changed", "--dir", path, "--json"])
            self.assertEqual(set(json.loads(out)["changed"]), {"read-code", "compare", "your-call"})

    def test_the_example_line_of_the_package_is_accepted_by_review_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, out = run(["package", "--dir", path])
            self.assertEqual(code, 0, out)
            with open(os.path.join(path, "check", "review-package", "package.md"), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("JSON lines", text)
            self.assertNotIn("what is wrong | the fix", text)
            examples = [line for line in text.splitlines() if line.startswith('{"step"')]
            self.assertEqual(len(examples), 1)
            self.assertEqual(set(json.loads(examples[0])), {"step", "path", "item", "problem", "fix", "severity"})
            source = os.path.join(tmp, "answer.jsonl")
            with open(source, "w", encoding="utf-8") as f:
                f.write(examples[0] + "\n")
            code, out = run(["review-answer", "--dir", path, "--input", source])
            self.assertEqual(code, 0, out)
            self.assertIn("0 required, 1 important, 0 nice", out)

    def test_state_command_writes_every_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, out = run(["state", "--dir", path])
            self.assertEqual(code, 0)
            with open(os.path.join(path, "check", "states.json"), encoding="utf-8") as f:
                self.assertEqual(len(json.load(f)), len(demo.run_static(path)["points"]))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            code, out = run(["check", "--dir", path, "--static"])
            self.assertEqual(code, 0)
            self.assertIn("0 errors", out)
            self.assertIn("nobody saw", out.splitlines()[0])
            script = load(path)
            step_of(script, "read-pr")["note"] = ""
            save(path, script)
            code, out = run(["check", "--dir", path, "--static"])
            self.assertEqual(code, 1)
            self.assertIn("[note_required] step 'read-pr', note", out)


class ReviewAnswerTest(unittest.TestCase):
    def answer(self, tmp, lines):
        path = os.path.join(tmp, "answer.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(line) if isinstance(line, dict) else line for line in lines) + "\n")
        return path

    def good(self, **change):
        item = {"step": "compare", "path": "default", "item": 10, "problem": "the why repeats the label", "fix": "name the cause",
                "severity": "important"}
        item.update(change)
        return item

    def test_valid_answer_is_written_with_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            source = self.answer(tmp, [self.good(), self.good(severity="nice", path="all"), self.good(severity="required", step="verdict", path="your-call:drop")])
            code, out = run(["review-answer", "--dir", path, "--input", source])
            self.assertEqual(code, 0, out)
            self.assertIn("1 required, 1 important, 1 nice", out)
            with open(os.path.join(path, "check", "review.json"), encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved["counts"], {"required": 1, "important": 1, "nice": 1})
            self.assertEqual(len(saved["findings"]), 3)

    def test_each_kind_of_mistake_is_refused_and_nothing_is_written(self):
        cases = [
            (self.good(severity="urgent"), "severity"),
            (self.good(item=23), "checklist number"),
            (self.good(item=0), "checklist number"),
            (self.good(item="10"), "checklist number"),
            (self.good(step="nowhere"), "does not exist"),
            (self.good(path=0), "is not \"all\" or one of"),
            (self.good(path="your-call:test"), "is not \"all\" or one of"),
            (self.good(fix=""), "missing fix"),
            (self.good(extra="x"), "unknown field"),
            ("not json", "not valid JSON"),
            ("[1]", "not a JSON object"),
        ]
        for line, expected in cases:
            with self.subTest(expected=expected):
                with tempfile.TemporaryDirectory() as tmp:
                    path = fixture_copy(tmp)
                    code, out = run(["review-answer", "--dir", path, "--input", self.answer(tmp, [line])])
                    self.assertEqual(code, 1)
                    self.assertIn(expected, out)
                    self.assertIn("line 1", out)
                    self.assertFalse(os.path.exists(os.path.join(path, "check", "review.json")))


class PathKeyTest(unittest.TestCase):
    def test_paths_are_named_by_their_choices_not_by_position(self):
        result = demo.run_static(FIXTURE)
        summary = demo.path_summary(result)
        self.assertEqual([p["path"] for p in summary], ["default", "your-call:drop"])
        self.assertTrue(all("index" not in p for p in summary))
        with tempfile.TemporaryDirectory() as tmp:
            path = fixture_copy(tmp)
            run(["check", "--dir", path, "--static"])
            with open(os.path.join(path, "check", "report.json"), encoding="utf-8") as f:
                report = json.load(f)
            self.assertEqual([p["path"] for p in report["static"]["paths"]], ["default", "your-call:drop"])
            run(["package", "--dir", path])
            with open(os.path.join(path, "check", "review-package", "steps.json"), encoding="utf-8") as f:
                steps = {s["id"]: s["paths"] for s in json.load(f)}
            self.assertEqual(steps["drop-refused"], ["your-call:drop"])
            self.assertEqual(steps["compare"], ["default", "your-call:drop"])

    def test_a_demo_without_choices_has_the_default_path(self):
        script = {"steps": [{"id": "a"}], "screens": []}
        self.assertEqual(demo.path_key({"steps": ["a"], "choices": {}}, {"a": {"id": "a"}}), "default")


class OnlyStepsTest(unittest.TestCase):
    def test_changed_steps_are_passed_to_the_browser_part_only_when_asked(self):
        calls = []

        class Fake:
            @staticmethod
            def run(*args, **kwargs):
                calls.append((args, kwargs))
                return {"ran": True, "nobody_saw": False, "first_line": "ok", "failures": [], "warnings": []}

        saved = sys.modules.get("demo_browser")
        sys.modules["demo_browser"] = Fake
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = fixture_copy(tmp)
                result = demo.run_static(path)
                demo.write_states(path, result["points"])
                demo.run_browser(path, result)
                demo.run_browser(path, result, ["compare"])
        finally:
            if saved is None:
                del sys.modules["demo_browser"]
            else:
                sys.modules["demo_browser"] = saved
        self.assertEqual(calls[0][1], {})
        self.assertEqual(calls[1][1], {"only_steps": ["compare"]})
        self.assertEqual(calls[0][0][5], 400)
        self.assertIn("sort-criteria", calls[0][0][2])


class SpeedTest(unittest.TestCase):
    def test_static_check_of_the_fixture_is_fast(self):
        start = time.time()
        demo.run_static(FIXTURE)
        self.assertLess(time.time() - start, 5)


STARTED = time.time()


def tearDownModule():
    elapsed = time.time() - STARTED
    if elapsed > 30:
        raise AssertionError(f"the whole suite took {elapsed:.1f}s, the limit is 30s")


if __name__ == "__main__":
    unittest.main(verbosity=1)
