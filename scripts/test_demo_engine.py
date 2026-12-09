#!/usr/bin/env python3
import concurrent.futures
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo_browser

HERE = Path(__file__).resolve().parent
HARNESS = HERE / "fixtures" / "demo-harness"
FIXTURE = HERE / "fixtures" / "demo"
ENGINE_FILES = ("shell.html", "engine.js", "engine.css")
CHROME = demo_browser.find_chrome()
NO_CHROME = "Chrome not found: nobody saw the demo, the browser tests did not run (set DEMO_CHROME)"
SCRIPT_BUDGET_MS = 1200000

STEPS = {
    "a": {"scene": "pr", "layout": "split", "seen": [], "path": ["a"], "beats": [
        {"ring": None, "agent": ""},
        {"ring": "pr.title", "agent": "Lendo o PR"},
        {"ring": "pr.body", "agent": "Lendo o PR", "memory": True},
    ]},
    "b": {"scene": "terminal", "layout": "screen", "seen": ["a"], "path": ["a", "b"], "beats": [
        {"ring": None, "agent": ""},
        {"ring": "terminal.c1", "agent": "", "term": True},
    ]},
}
BEATS_MS = {"a": [500, 500], "b": [450]}
ENTER_MS = 300
COMPUTED = {"a": 1300, "b": 750}


def make_state(step, beat):
    spec = STEPS[step]
    b = spec["beats"][beat]
    return {
        "step": step, "beat": beat, "path": spec["path"], "scene": spec["scene"], "layout": spec["layout"],
        "ring": {"target": b.get("ring"), "pulse": False}, "agent": b.get("agent", ""),
        "terminal": [{"id": "c1", "kind": "call", "text": "ls", "counter": None}] if b.get("term") else [],
        "memory": [{"id": "f1", "text": "fato", "origin": "PR", "label": None, "why": None, "reason": None}] if b.get("memory") else [],
        "shown": [], "hidden": [], "marks": {}, "texts": {}, "links": [],
        "choice": {"open": False, "picked": None}, "try": {"available": False, "open": False}, "seen": spec["seen"],
    }


def make_states():
    states = {}
    for step, spec in STEPS.items():
        last = len(spec["beats"]) - 1
        for beat in range(last + 1):
            states["step=%s&beat=%d" % (step, beat)] = make_state(step, beat)
        states["step=" + step] = make_state(step, last)
    return states


def write_fake(directory, breaks=()):
    directory = Path(directory)
    (directory / "check").mkdir(parents=True, exist_ok=True)
    states = make_states()
    page = (HARNESS / "fake.html").read_text(encoding="utf-8")
    for key, value in (("__STATES__", json.dumps(states)), ("__BREAKS__", json.dumps(list(breaks))), ("__BEATS__", json.dumps(BEATS_MS)), ("__ENTER__", str(ENTER_MS))):
        page = page.replace(key, value)
    (directory / "demo.html").write_text(page, encoding="utf-8")
    script = {"version": 1, "lang": "pt-BR", "steps": [
        {"id": "a", "title": "Passo a", "narration": "n a", "note": "t a", "layout": "split"},
        {"id": "b", "title": "Passo b", "narration": "n b", "note": "t b", "layout": "screen"},
    ]}
    (directory / "script.json").write_text(json.dumps(script), encoding="utf-8")
    (directory / "check" / "states.json").write_text(json.dumps(states), encoding="utf-8")
    return states


def run_fake(directory, breaks=(), computed=None, limits=None, exceptions=None, shoot=True):
    states = write_fake(directory, breaks)
    return demo_browser.run(directory, states, COMPUTED if computed is None else computed, limits or {"step_ms_max": 6000}, exceptions or [], 400, shoot=shoot)


def restore_env(name, saved):
    if saved is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = saved


@unittest.skipIf(CHROME is None, NO_CHROME)
class BrowserCheckTests(unittest.TestCase):
    cache = {}

    SINGLE = ("two_rings", "ring_off", "overflow", "faded", "low_contrast", "dim", "overlay", "image_bg", "svg_text", "narrow_ring", "narrow_agent", "links_narrow", "reduced_anim", "reduced_state", "play_wrong_end", "list_closed", "extra_scene", "pulse", "bar_height", "next_outside", "state_diff", "memory_missing")

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="demo-fake-"))
        cls.cache = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(cls.SINGLE) + 1) as pool:
            list(pool.map(cls.prepare, cls.SINGLE + (None,)))

    @classmethod
    def prepare(cls, name):
        breaks = () if name is None else (name,)
        shoot = name is None
        key = (breaks, shoot, "{}")
        folder = cls.root / ("run-" + (name or "good"))
        cls.cache[key] = (folder, run_fake(folder, breaks, shoot=shoot))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def result(self, *breaks, shoot=False, **kwargs):
        key = (breaks, shoot, json.dumps(kwargs, sort_keys=True, default=str))
        if key not in self.cache:
            folder = self.root / ("run-x%d" % len(self.cache))
            self.cache[key] = (folder, run_fake(folder, breaks, shoot=shoot, **kwargs))
        return self.cache[key]

    def failing(self, breaks, *needles, shoot=False, **kwargs):
        _, result = self.result(*breaks, shoot=shoot, **kwargs)
        self.assertEqual(result["exit_code"], 1, result["first_line"])
        for needle in needles:
            with self.subTest(needle=needle):
                self.assertTrue(any(needle in f for f in result["failures"]), "no failure containing %r in %s" % (needle, json.dumps(result["failures"], indent=1)[:1500]))

    def test_good_demo_passes_and_writes_everything(self):
        folder, result = self.result(shoot=True)
        self.assertEqual(result["failures"], [], json.dumps(result["failures"], indent=1))
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(result["nobody_saw"])
        index = json.loads((folder / "check" / "index.json").read_text(encoding="utf-8"))
        self.assertTrue(index)
        for record in index:
            self.assertTrue((folder / "check" / record["shot"]).exists(), record["shot"])
            for key in ("shot", "path", "step", "title", "narration", "note", "layout"):
                self.assertIn(key, record)
            self.assertEqual(record["path"], "default")
        for step in ("a", "b"):
            self.assertGreater((folder / "check" / "sheets" / (step + ".png")).stat().st_size, 0)
        self.assertEqual(set(result["measured_ms"]), {"a", "b"})
        self.assertTrue((folder / "check" / "browser.json").exists())

    def test_shots_are_distinct_files_not_cached_copies(self):
        folder, _ = self.result(shoot=True)
        shots = sorted((folder / "check" / "shots" / "1280").glob("*.png"))
        self.assertGreaterEqual(len(shots), 5)
        finals = [s for s in shots if "-b" not in s.name]
        digests = {hashlib.md5(s.read_bytes()).hexdigest() for s in finals}
        self.assertEqual(len(digests), len(finals))

    def test_the_390_shots_exist(self):
        folder, _ = self.result(shoot=True)
        self.assertTrue(list((folder / "check" / "shots" / "390").glob("*.png")))

    def test_identical_shots_where_they_should_differ_fail(self):
        self.failing(("static_render",), "identical", shoot=True)

    def test_only_steps_measures_only_those_and_keeps_the_rest(self):
        folder, _ = self.result(shoot=True)
        before = sorted((folder / "check" / "shots" / "1280").glob("*.png"))
        states = write_fake(folder)
        again = demo_browser.run(folder, states, COMPUTED, {"step_ms_max": 6000}, [], 400, only_steps=[])
        self.assertEqual(again["points"], 0)
        self.assertEqual(again["failures"], [])
        self.assertEqual(sorted((folder / "check" / "shots" / "1280").glob("*.png")), before)
        self.assertTrue(json.loads((folder / "check" / "index.json").read_text(encoding="utf-8")))

    def test_only_steps_with_a_name_measures_that_step_and_its_neighbors_and_merges_the_index(self):
        folder, full = self.result(shoot=True)
        index_before = json.loads((folder / "check" / "index.json").read_text(encoding="utf-8"))
        states = write_fake(folder)
        again = demo_browser.run(folder, states, COMPUTED, {"step_ms_max": 6000}, [], 400, only_steps=["b"])
        self.assertEqual(again["failures"], [])
        self.assertGreater(again["points"], 0)
        self.assertLess(again["points"], full["points"] + 1)
        index_after = json.loads((folder / "check" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual({r["step"] for r in index_after}, {r["step"] for r in index_before})
        unknown = demo_browser.run(folder, states, COMPUTED, {"step_ms_max": 6000}, [], 400, only_steps=["nope"])
        self.assertEqual(unknown["points"], 0)

    def test_every_point_of_states_json_is_measured(self):
        folder, result = self.result()
        states = json.loads((folder / "check" / "states.json").read_text(encoding="utf-8"))
        check = demo_browser.Check(folder, states, COMPUTED, {}, [], 400, None)
        paths = [[{"step": "a", "choices": {}}, {"step": "b", "choices": {}}]]
        self.assertEqual({p["address"] for p in check.build_points(paths)}, set(states))

    def only(self, brk, *needles):
        _, result = self.result(brk)
        self.assertEqual(result["exit_code"], 1, result["first_line"])
        self.assertTrue(result["failures"], brk)
        for failure in result["failures"]:
            with self.subTest(failure=failure[:120]):
                self.assertTrue(any(n in failure for n in needles), "%s also produced %r" % (brk, failure))

    def test_one_ring(self):
        self.only("two_rings", "ring: 2 nodes")

    def test_ring_covers_its_target(self):
        self.only("ring_off", "does not cover")

    def test_overflow(self):
        self.only("overflow", "overflow:")

    def test_faded(self):
        self.only("faded", "faded:")

    def test_low_contrast_fails_but_gray_text_that_passes_is_allowed(self):
        self.only("low_contrast", "contrast:")
        _, good = self.result(shoot=True)
        self.assertFalse(any("gray" in f for f in good["failures"]))

    def test_a_dimmed_panel_is_faded(self):
        self.only("dim", "dimmed by a filter")

    def test_an_overlay_over_a_panel_is_faded(self):
        self.only("overlay", "dimmed by an overlay")

    def test_a_background_image_is_a_warning_with_the_selector_not_a_silent_skip(self):
        _, result = self.result("image_bg")
        self.assertEqual(result["exit_code"], 0, result["failures"])
        self.assertTrue(any("contrast not measured" in w for w in result["warnings"]), result["warnings"])

    def test_svg_text_with_an_unmeasurable_fill_is_a_warning_not_a_silent_skip(self):
        _, result = self.result("svg_text")
        self.assertEqual(result["exit_code"], 0, result["failures"])
        self.assertTrue(any("svg text" in w for w in result["warnings"]), result["warnings"])

    def test_the_list_must_be_open_at_1280(self):
        self.only("list_closed", "list:")

    def test_only_the_declared_scene(self):
        self.only("extra_scene", "scene: visible screens")

    def test_pulse_only_in_a_choice(self):
        self.only("pulse", "pulse:")

    def test_bar_height_constant(self):
        self.only("bar_height", "the height of #demo-bar changes")

    def test_next_inside_the_window(self):
        self.only("next_outside", "Next outside the window")

    def test_state_equal_to_states_json(self):
        self.failing(("state_diff",), "state: demo.state() differs from states.json in agent")
        self.only("state_diff", "state: demo.state() differs from states.json in agent", "agent: line is", "play: ")

    def test_memory_lines_in_the_page(self):
        self.only("memory_missing", "memory: lines")

    def test_narrow_ring_outside_the_window(self):
        self.only("narrow_ring", "narrow: ring outside the window", "ring: does not cover", "overflow:")
        self.failing(("narrow_ring",), "narrow: ring outside the window")

    def test_narrow_agent_line_outside_the_window(self):
        self.only("narrow_agent", "narrow: agent line outside the window", "overflow:")
        self.failing(("narrow_agent",), "narrow: agent line outside the window")

    def test_links_drawn_on_a_narrow_screen(self):
        self.only("links_narrow", "narrow: links drawn")

    def test_narrow_failures_only_come_from_the_narrow_window(self):
        for brk in ("narrow_ring", "narrow_agent", "links_narrow"):
            _, result = self.result(brk)
            narrow = [f for f in result["failures"] if "narrow:" in f]
            with self.subTest(brk=brk):
                self.assertTrue(narrow)
                self.assertTrue(all("@390" in f for f in narrow))

    def test_reduced_motion_ends_in_the_same_state(self):
        self.only("reduced_state", "reduced-motion")

    def test_reduced_motion_ring_does_not_animate(self):
        self.only("reduced_anim", "reduced: ring still animates")

    def test_state_after_playing_equals_the_final_state(self):
        self.only("play_wrong_end", "play: the state after playing differs")

    def test_a_viewport_different_from_the_requested_one_fails(self):
        folder, _ = self.result()
        states = json.loads((folder / "check" / "states.json").read_text(encoding="utf-8"))
        check = demo_browser.Check(folder, states, COMPUTED, {}, [], 400, None)
        check.absorb([], {"vw": 1000, "vh": 800, "results": []}, None, 1280, False)
        check.absorb([], {"vw": 1280, "vh": 713, "results": []}, None, 1280, False)
        check.absorb([], {"vw": 1280, "vh": 800, "results": []}, None, 1280, False)
        self.assertEqual(len([f for f in check.failures if f.startswith("viewport ")]), 2, check.failures)

    def test_the_screenshots_have_the_requested_size_the_measurement_saw(self):
        folder, result = self.result(shoot=True)
        self.assertEqual(result["failures"], [])
        for width, expected in ((1280, (1280, 800)), (1200, (1200, 800)), (390, (500, 800))):
            shot = next((folder / "check" / "shots" / str(width)).glob("*.png"))
            head = shot.read_bytes()[16:24]
            with self.subTest(width=width):
                self.assertEqual((int.from_bytes(head[:4], "big"), int.from_bytes(head[4:], "big")), expected)

    def test_measured_duration_against_computed(self):
        self.failing(("slow",), "measured", "computed")

    def test_measured_duration_over_the_limit(self):
        self.failing((), "is above the limit", limits={"step_ms_max": 1000})

    def test_a_declared_exception_allows_the_limit_and_is_listed(self):
        exceptions = [{"step": s, "limit": "step_ms_max", "value": 2000, "reason": "r"} for s in ("a", "b")]
        _, result = self.result(limits={"step_ms_max": 1000}, exceptions=exceptions)
        self.assertEqual(result["failures"], [])
        self.assertTrue(any("declared exception" in w for w in result["warnings"]))

    def test_missing_computed_duration_fails(self):
        self.failing((), "no computed duration", computed={"a": 1300})

    def test_timeout_fails_never_skips(self):
        self.failing(("timeout",), "timeout:")

    def test_javascript_error_fails(self):
        self.failing(("js_error",), "javascript error", "boom in the page")

    def test_a_page_that_never_settles_fails(self):
        self.failing(("never_ready",), "browser")

    def test_a_missing_point_in_states_json_fails(self):
        folder = self.root / "missing-point"
        states = write_fake(folder)
        del states["step=a&beat=1"]
        result = demo_browser.run(folder, states, COMPUTED, {"step_ms_max": 6000}, [], 400, shoot=False)
        self.assertTrue(any("states.json has no point step=a&beat=1" in f for f in result["failures"]), result["failures"])


class NoChromeTests(unittest.TestCase):
    def test_without_chrome_nobody_saw_the_demo(self):
        folder = Path(tempfile.mkdtemp(prefix="demo-nochrome-"))
        saved = os.environ.get("DEMO_CHROME")
        os.environ["DEMO_CHROME"] = str(folder / "no-such-chrome")
        try:
            result = run_fake(folder)
        finally:
            restore_env("DEMO_CHROME", saved)
            shutil.rmtree(folder, ignore_errors=True)
        self.assertTrue(result["first_line"].startswith("Nobody saw the demo"))
        self.assertTrue(result["nobody_saw"])
        self.assertFalse(result["ran"])
        self.assertEqual(result["exit_code"], 1)

    def test_demo_chrome_overrides_the_search(self):
        saved = os.environ.get("DEMO_CHROME")
        os.environ["DEMO_CHROME"] = "/no/such/chrome"
        try:
            self.assertIsNone(demo_browser.find_chrome())
        finally:
            restore_env("DEMO_CHROME", saved)

    def test_parallel_chromes_are_capped_at_three_and_configurable(self):
        saved = os.environ.get("DEMO_CHROME_JOBS")
        try:
            os.environ.pop("DEMO_CHROME_JOBS", None)
            self.assertLessEqual(demo_browser.chrome_jobs(), 3)
            self.assertGreaterEqual(demo_browser.chrome_jobs(), 1)
            os.environ["DEMO_CHROME_JOBS"] = "2"
            self.assertEqual(demo_browser.chrome_jobs(), 2)
            os.environ["DEMO_CHROME_JOBS"] = "zero"
            self.assertLessEqual(demo_browser.chrome_jobs(), 3)
        finally:
            restore_env("DEMO_CHROME_JOBS", saved)

    def test_address_and_choices(self):
        self.assertEqual(demo_browser.address("s", 2, {"c": "x", "d": "y"}), "step=s&beat=2&choice=c:x,d:y")
        self.assertEqual(demo_browser.address("s", None, {}), "step=s")
        self.assertEqual(demo_browser.parse_choices("c:x,d:y"), {"c": "x", "d": "y"})
        self.assertEqual(demo_browser.parse_choices(None), {})


def engine_ready():
    base = HERE.parent / "templates" / "demo"
    return all((base / name).exists() for name in ENGINE_FILES) and (FIXTURE / "script.json").exists()


def build_fixture(target):
    shutil.copytree(FIXTURE, target, ignore=shutil.ignore_patterns("check", "demo.html"))
    done = demo_browser.subprocess.run([sys.executable, str(HERE / "demo.py"), "build", "--dir", str(target)], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError("demo.py build failed: " + (done.stdout + done.stderr)[-800:])
    return target / "demo.html"


@unittest.skipIf(CHROME is None, NO_CHROME)
@unittest.skipUnless(engine_ready(), "the engine (templates/demo/shell.html, engine.js, engine.css) is not assembled yet: its behavior was not tested")
class EngineBehaviorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="demo-engine-"))
        cls.page = build_fixture(cls.root / "demo").read_text(encoding="utf-8")
        cls.script = json.loads((FIXTURE / "script.json").read_text(encoding="utf-8"))
        cls.ids = [s["id"] for s in cls.script["steps"]]
        cls.labels = demo_browser.Check(FIXTURE, {}, {}, {}, [], 400, CHROME).labels
        cls.scenarios = (HARNESS / "scenarios.js").read_text(encoding="utf-8")
        cls.browser = demo_browser.Browser(CHROME, cls.root)
        cls.browser.ui_offset()
        cls.runs = {}
        cls.run_all(cls.plan())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    @classmethod
    def option_step(cls):
        return next(s for s in cls.script["steps"] if s.get("choice"))

    @classmethod
    def plan(cls):
        choice = cls.option_step()
        other = next(o for o in choice["choice"]["options"] if not o.get("default"))
        pulse = ("pulse", {"choice_step": choice["id"], "plain_step": "verdict"})
        finals = ("finals", {"steps": cls.ids})
        copies = ("playCopies", {"steps": ["read-pr", "save-criteria", "sort-criteria", "read-code", "compare"]})
        return {
            (1280, False): [
                ("midClick", {"step": "save-criteria", "wait_ms": 400}),
                ("back", {"step": "compare", "previous": "read-code"}),
                ("repeat", {"step": "save-criteria"}),
                ("speeds", {"step": "save-criteria"}),
                ("keysOutside", {"first": cls.ids[0]}),
                ("keysInside", {"first": cls.ids[0]}),
                ("optionKey", {"step": choice["id"], "choices": {}, "key": other["key"], "option": other["id"]}),
                ("ringEntry", {"from": "read-pr"}),
                ("ringSlide", {"step": "compare"}),
                pulse,
                finals,
                copies,
                ("focusChoice", {"previous": "compare", "key": other["key"], "option": other["id"]}),
                ("staticAnimations", {"step": "compare"}),
                ("secondary", {"split": "compare", "screen": "read-pr"}),
                ("ringStyle", {"steps": cls.ids}),
                ("links", {"step": "compare"}),
                ("agentLine", {"steps": cls.ids}),
                ("listToggle", {"step": "save-criteria"}),
            ],
            (1280, True): [pulse, finals, copies],
            (1100, False): [("listToggle", {"step": "save-criteria"})],
            (390, False): [
                ("narrowEntry", {"from": cls.ids[0]}),
                ("secondary", {"split": "compare", "screen": "read-pr"}),
                ("narrowHash", {"first": cls.ids[0], "second": "save-criteria", "third": "read-code", "beat": 2}),
            ],
        }

    @classmethod
    def run_batch(cls, key, items):
        width, reduced = key
        code = cls.scenarios + "\nreturn Scenarios.batch(H, J);"
        job = {"mode": "script", "code": code, "labels": cls.labels, "items": [{"name": n, "args": a} for n, a in items]}
        out, note = cls.browser.run_job(cls.page, job, width, 800, reduced, budget=SCRIPT_BUDGET_MS)
        return key, out, note

    @classmethod
    def run_all(cls, plan):
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(demo_browser.chrome_jobs(), len(plan))) as pool:
            for key, out, note in pool.map(lambda kv: cls.run_batch(*kv), plan.items()):
                cls.runs[key] = (out, note)

    def scenario(self, name, width=1280, reduced=False):
        out, note = self.runs[(width, reduced)]
        self.assertIsNotNone(out, note)
        self.assertIsNone(out.get("fatal"), out.get("fatal"))
        result = out["results"][name]
        self.assertNotIn("error", result, result)
        return result

    def test_no_javascript_errors_during_the_scenarios(self):
        for key, (out, note) in self.runs.items():
            with self.subTest(key=key):
                self.assertIsNotNone(out, note)
                self.assertEqual(out["errors"], [])

    def test_a_click_in_the_middle_jumps_to_the_final_state(self):
        r = self.scenario("midClick")
        self.assertLess(r["mid"]["beat"], r["finalState"]["beat"])
        self.assertEqual(r["after"], r["finalState"])
        self.assertTrue(r["played"])

    def test_back_shows_the_previous_final_state_without_playing(self):
        r = self.scenario("back")
        self.assertEqual(r["after"], r["ref"])
        self.assertTrue(r["readyNow"])

    def test_repeat_plays_again_and_ends_equal(self):
        r = self.scenario("repeat")
        self.assertLess(r["during"]["beat"], r["ref"]["beat"])
        self.assertTrue(r["ended"])
        self.assertEqual(r["after"], r["ref"])

    def test_speeds_change_the_time_but_not_the_final_dom(self):
        r = self.scenario("speeds")
        self.assertEqual(r["slow"]["state"], r["normal"]["state"])
        self.assertEqual(r["fast"]["state"], r["normal"]["state"])
        self.assertEqual(r["slow"]["text"], r["normal"]["text"])
        self.assertEqual(r["fast"]["text"], r["normal"]["text"])
        self.assertAlmostEqual(r["slow"]["ms"] / r["normal"]["ms"], 1 / 0.6, delta=0.35)
        self.assertAlmostEqual(r["fast"]["ms"] / r["normal"]["ms"], 1 / 1.6, delta=0.15)

    def test_keys_do_nothing_with_focus_outside_the_demo(self):
        self.assertEqual(self.scenario("keysOutside")["step"], self.ids[0])

    def test_keys_work_with_focus_inside_the_demo(self):
        r = self.scenario("keysInside")
        self.assertEqual(r["afterRight"], self.ids[1])
        self.assertEqual(r["afterLeft"], self.ids[0])
        self.assertEqual(r["afterSpace"], self.ids[2])
        self.assertEqual(r["afterHome"], self.ids[0])

    def test_option_keys_pick_the_option_and_the_choice_pulses(self):
        r = self.scenario("optionKey")
        self.assertTrue(r["open"])
        self.assertTrue(r["nextDisabled"])
        self.assertTrue(r["pulse"])
        self.assertTrue(r["picked"])

    def test_the_ring_hides_when_the_layout_changes_and_is_placed_without_transition(self):
        r = self.scenario("ringEntry")
        self.assertTrue(r["hiddenAtEntry"])
        self.assertTrue(r["firstVisibleGap"] is not None and r["firstVisibleGap"] <= 4, r)
        self.assertEqual(r["transitionsAtFirstVisible"], 0, r)
        self.assertEqual(r["step"], "save-criteria")
        self.assertTrue(r["endGap"] is None or r["endGap"] <= 4)

    def test_the_ring_slides_inside_the_same_scene(self):
        r = self.scenario("ringSlide")
        self.assertTrue({"left", "top"} & set(r["properties"]), r)

    def test_pulse_exists_only_in_a_choice_and_reduced_motion_swaps_it_for_a_border(self):
        normal = self.scenario("pulse")
        reduced = self.scenario("pulse", reduced=True)
        self.assertTrue(normal["choice"]["attr"])
        self.assertTrue(normal["choice"]["state"])
        self.assertFalse(normal["plain"]["attr"])
        self.assertNotEqual(normal["choice"]["animation"], "none")
        self.assertEqual(reduced["choice"]["animation"], "none")
        self.assertGreater(reduced["choice"]["border"], normal["choice"]["border"])

    def test_reduced_motion_ends_in_the_same_state_with_no_flying_copy(self):
        normal = self.scenario("finals")
        reduced = self.scenario("finals", reduced=True)
        self.assertEqual(reduced["copies"], 0)
        playing = self.scenario("playCopies")
        self.assertGreater(playing["most"], 0, "the test cannot fail: no copy flies in a normal play %s" % playing)
        self.assertEqual(self.scenario("playCopies", reduced=True)["most"], 0)
        for step in self.ids:
            with self.subTest(step=step):
                self.assertEqual(reduced["steps"][step]["state"], normal["steps"][step]["state"])
                self.assertEqual(reduced["steps"][step]["text"], normal["steps"][step]["text"])

    def test_collapsing_the_list_places_the_ring_again(self):
        r = self.scenario("listToggle")
        self.assertTrue(r["hasToggle"])
        self.assertTrue(r["listVisible"])
        self.assertFalse(r["listVisibleAfter"])
        self.assertGreater(r["stageAfter"], r["stageBefore"])
        self.assertTrue(r["gapBefore"] is not None and r["gapBefore"] <= 4)
        self.assertTrue(r["gapAfter"] is not None and r["gapAfter"] <= 4)

    def test_the_list_starts_collapsed_below_1200(self):
        self.assertFalse(self.scenario("listToggle", width=1100)["listVisible"])

    def test_the_full_check_of_the_fixture_exits_zero(self):
        target = self.root / "fullcheck"
        shutil.copytree(FIXTURE, target, ignore=shutil.ignore_patterns("check", "demo.html"))
        done = demo_browser.subprocess.run([sys.executable, str(HERE / "demo.py"), "check", "--dir", str(target)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-1500:])
        self.assertIn("0 failures", done.stdout)
        states = json.loads((target / "check" / "states.json").read_text(encoding="utf-8"))
        browser = json.loads((target / "check" / "browser.json").read_text(encoding="utf-8"))
        self.assertEqual(browser["unique_points"], len(states))
        records = json.loads((target / "check" / "index.json").read_text(encoding="utf-8"))
        wide = [r for r in records if r["viewport"] == 1280]
        self.assertEqual({r["address"] for r in wide}, set(states))
        self.assertEqual(len({r["shot"] for r in wide}), len(states))
        keys = {r["address"]: r["path"] for r in wide}
        drop = keys["step=your-call&beat=2&choice=your-call:drop"]
        test = keys["step=your-call&beat=2&choice=your-call:test"]
        self.assertNotEqual(drop, test)
        self.assertIn("default", (drop, test))
        part = demo_browser.subprocess.run([sys.executable, str(HERE / "demo_browser.py"), "--dir", str(target), "--only", "read-code"], capture_output=True, text=True)
        self.assertEqual(part.returncode, 0, (part.stdout + part.stderr)[-1500:])
        narrowed = json.loads((target / "check" / "browser.json").read_text(encoding="utf-8"))
        self.assertGreater(narrowed["unique_points"], 0)
        self.assertLess(narrowed["unique_points"], browser["unique_points"])
        merged = json.loads((target / "check" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual({r["address"] for r in merged if r["viewport"] == 1280}, set(states))

    def test_focus_goes_to_the_first_option_then_to_next(self):
        r = self.scenario("focusChoice")
        self.assertTrue(r["open"])
        self.assertIn("demo-opt", r["focusOpen"].split(), r)
        self.assertTrue(r["picked"])
        self.assertEqual(r["focusAfter"], "demo-next")

    def test_static_renders_start_no_css_animation(self):
        r = self.scenario("staticAnimations")
        self.assertGreater(r["during"], 0)
        for key in ("afterGo", "afterBack", "afterFinish", "afterList", "afterPlay"):
            with self.subTest(key=key):
                self.assertEqual(r[key], [], r)

    def test_secondary_parts_are_hidden_in_split_and_on_narrow_screens(self):
        wide = self.scenario("secondary")
        self.assertEqual(wide["split"], "none")
        self.assertNotEqual(wide["screen"], "none")
        self.assertEqual(self.scenario("secondary", width=390)["screen"], "none")

    def test_on_a_narrow_screen_a_hash_change_and_go_keep_the_scene_and_the_ring_in_the_window(self):
        r = self.scenario("narrowHash", width=390)
        self.assertEqual(r["hashStep"], "save-criteria")
        for key in ("hash", "go"):
            with self.subTest(key=key):
                self.assertEqual(r[key], {"sceneInside": True, "ringInside": True})

    def test_the_ring_has_no_background_and_no_solid_mode(self):
        r = self.scenario("ringStyle")
        self.assertEqual(r["solid"], 0)
        self.assertTrue(r["backgrounds"])
        self.assertTrue(all(b in ("rgba(0, 0, 0, 0)", "transparent") for b in r["backgrounds"]), r)

    def test_links_are_one_monotone_cubic_per_link_between_the_two_edges(self):
        r = self.scenario("links")
        self.assertGreater(r["expected"], 0)
        self.assertEqual(r["count"], r["expected"])
        self.assertEqual(r["cubics"], [1] * r["expected"])
        self.assertTrue(all(r["monotone"]), r)
        self.assertTrue(all(r["matched"]), r)
        self.assertAlmostEqual(r["gap"], 44, delta=2)

    def test_the_agent_line_sits_under_the_scene_and_an_empty_one_keeps_its_height(self):
        r = self.scenario("agentLine")
        self.assertIn("full", r)
        self.assertIn("empty", r)
        self.assertTrue(0 <= r["full"]["below"] <= 12, r)
        self.assertEqual(r["empty"]["below"], r["full"]["below"], r)
        self.assertTrue(r["empty"]["emptyAttr"])
        self.assertFalse(r["full"]["emptyAttr"])
        self.assertIn(r["empty"]["background"], ("rgba(0, 0, 0, 0)", "transparent"))
        self.assertEqual(r["empty"]["height"], r["full"]["height"])

    def test_on_a_narrow_screen_the_page_scrolls_to_the_scene_at_step_entry(self):
        r = self.scenario("narrowEntry", width=390)
        self.assertEqual(r["step"], self.ids[1])
        self.assertTrue(0 <= r["sceneTop"] < r["vh"])
        self.assertLessEqual(r["docWidth"], r["vw"] + 1)


if __name__ == "__main__":
    if CHROME is None:
        print("WARNING: " + NO_CHROME, file=sys.stderr)
    unittest.main(verbosity=2)
