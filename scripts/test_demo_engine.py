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
PAGE_BREAKS = ("two_rings", "ring_off", "overflow", "faded", "low_contrast", "extra_scene", "pulse", "bar_height", "next_outside", "state_diff", "memory_missing", "dim")
NARROW_BREAKS = ("narrow_ring", "narrow_agent", "links_narrow", "reduced_anim", "reduced_state", "play_wrong_end")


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

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="demo-fake-"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def result(self, *breaks, shoot=False, **kwargs):
        key = (breaks, shoot, json.dumps(kwargs, sort_keys=True, default=str))
        if key not in self.cache:
            folder = self.root / ("run-%d" % len(self.cache))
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

    def test_one_ring(self):
        self.failing(PAGE_BREAKS, "ring: 2 nodes")

    def test_ring_covers_its_target(self):
        self.failing(PAGE_BREAKS, "does not cover")

    def test_overflow(self):
        self.failing(PAGE_BREAKS, "overflow:")

    def test_faded(self):
        self.failing(PAGE_BREAKS, "faded:")

    def test_low_contrast_fails_but_gray_text_that_passes_is_allowed(self):
        self.failing(PAGE_BREAKS, "contrast:")
        _, good = self.result(shoot=True)
        self.assertFalse(any("gray" in f for f in good["failures"]))

    def test_a_dimmed_panel_is_faded(self):
        self.failing(PAGE_BREAKS, "dimmed by a filter")

    def test_only_the_declared_scene(self):
        self.failing(PAGE_BREAKS, "scene: visible screens")

    def test_pulse_only_in_a_choice(self):
        self.failing(PAGE_BREAKS, "pulse:")

    def test_bar_height_constant(self):
        self.failing(PAGE_BREAKS, "the height of #demo-bar changes")

    def test_next_inside_the_window(self):
        self.failing(PAGE_BREAKS, "Next outside the window")

    def test_state_equal_to_states_json(self):
        self.failing(PAGE_BREAKS, "state: demo.state() differs from states.json in agent")

    def test_memory_lines_in_the_page(self):
        self.failing(PAGE_BREAKS, "memory: lines")

    def test_narrow_ring_agent_and_links(self):
        self.failing(NARROW_BREAKS, "narrow: ring outside the window", "narrow: agent line outside the window", "narrow: links drawn")

    def test_narrow_failures_only_come_from_the_narrow_window(self):
        _, result = self.result(*NARROW_BREAKS)
        narrow = [f for f in result["failures"] if "narrow:" in f]
        self.assertTrue(narrow)
        self.assertTrue(all("@390" in f for f in narrow))

    def test_reduced_motion_ends_in_the_same_state(self):
        self.failing(NARROW_BREAKS, "reduced-motion")

    def test_reduced_motion_ring_does_not_animate(self):
        self.failing(NARROW_BREAKS, "reduced: ring still animates")

    def test_state_after_playing_equals_the_final_state(self):
        self.failing(NARROW_BREAKS, "play: the state after playing differs")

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
                ("listToggle", {"step": "save-criteria"}),
            ],
            (1280, True): [pulse, finals],
            (1100, False): [("listToggle", {"step": "save-criteria"})],
            (390, False): [("narrowEntry", {"from": cls.ids[0]})],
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

    def test_on_a_narrow_screen_the_page_scrolls_to_the_scene_at_step_entry(self):
        r = self.scenario("narrowEntry", width=390)
        self.assertEqual(r["step"], self.ids[1])
        self.assertTrue(0 <= r["sceneTop"] < r["vh"])
        self.assertLessEqual(r["docWidth"], r["vw"] + 1)


if __name__ == "__main__":
    if CHROME is None:
        print("WARNING: " + NO_CHROME, file=sys.stderr)
    unittest.main(verbosity=2)
