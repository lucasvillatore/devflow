#!/usr/bin/env python3
import argparse
import concurrent.futures
import hashlib
import html
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
METER = HERE / "demo_browser.js"
TEMPLATES = HERE.parent / "templates" / "demo"
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "chrome-headless-shell")
CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
)
VIEWPORTS = ((1280, 800), (1200, 800), (390, 800))
WIDE = (1280, 800)
MIN_WINDOW = 500
CHUNK = 24
DUMP_BUDGET_MS = 300000
SHOT_BUDGET_MS = 6000
JOB_TIMEOUT_S = 240
SHOT_TIMEOUT_S = 60
HEAD_GUARD = (
    "<script>window.__errs=[];"
    "addEventListener('error',function(e){window.__errs.push(String(e.message||e.type))});"
    "addEventListener('unhandledrejection',function(e){window.__errs.push(String(e.reason))});</script>"
)
FRAME = (
    '<!DOCTYPE html><html><body style="margin:0;background:#c8c8c8">'
    '<iframe id="f" src="{src}" style="border:0;display:block;background:#fff;width:{w}px;height:{h}px"></iframe>'
    '<script>addEventListener("message",function(e){{if(!e.data||!e.data.out)return;'
    'var p=document.createElement("pre");p.id="__out";p.textContent=e.data.out;document.body.appendChild(p);}});'
    "</script></body></html>"
)


def chrome_jobs():
    raw = os.environ.get("DEMO_CHROME_JOBS", "")
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return max(1, min(3, os.cpu_count() or 1))


SLOTS = threading.BoundedSemaphore(chrome_jobs())


def find_chrome():
    override = os.environ.get("DEMO_CHROME")
    if override:
        return override if shutil.which(override) or Path(override).exists() else None
    for name in CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    return None


def address(step, beat, choices):
    text = "step=" + step
    if beat is not None:
        text += "&beat=" + str(beat)
    if choices:
        text += "&choice=" + ",".join(k + ":" + v for k, v in choices.items())
    return text


def parse_choices(raw):
    if not raw:
        return {}
    if isinstance(raw, dict):
        return {str(k): str(v) for k, v in raw.items()}
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    pairs = [str(item).split(":", 1) for item in items if str(item).strip()]
    return {p[0]: p[1] for p in pairs if len(p) == 2}


def strip_beat(state):
    return {k: v for k, v in state.items() if k != "beat"}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


class Browser:
    def __init__(self, chrome, workdir):
        self.chrome = chrome
        self.workdir = Path(workdir)
        self.counter = itertools.count(1)
        self.offset = None

    def flags(self, width, height, profile, reduced=False):
        base = [
            self.chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--force-device-scale-factor=1",
            "--user-data-dir=" + str(profile), "--window-size=%d,%d" % (width, height),
        ]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            base.append("--no-sandbox")
        if reduced:
            base.append("--force-prefers-reduced-motion")
        return base

    def execute(self, command, timeout):
        with SLOTS:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
            try:
                stdout, stderr = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.communicate()
                return None, "timeout: Chrome did not finish in %d s" % timeout
            return stdout, stderr

    def profile(self):
        return Path(tempfile.mkdtemp(prefix="profile-", dir=self.workdir))

    def ui_offset(self):
        if self.offset is None:
            page = self.workdir / "offset.html"
            page.write_text('<!DOCTYPE html><body><script>document.body.innerHTML="<pre id=__out>"+innerHeight+"</pre>"</script>', encoding="utf-8")
            profile = self.profile()
            command = self.flags(1280, 800, profile) + ["--virtual-time-budget=2000", "--dump-dom", "file://" + str(page)]
            stdout, _ = self.execute(command, JOB_TIMEOUT_S)
            shutil.rmtree(profile, ignore_errors=True)
            found = re.search(r'<pre id="__out">(\d+)</pre>', stdout or "")
            self.offset = max(0, 800 - int(found.group(1))) if found else 0
        return self.offset

    def instrument(self, page_text, job):
        payload = json.dumps(job, ensure_ascii=False).replace("</", "<\\/")
        meter = METER.read_text(encoding="utf-8")
        text = re.sub(r"<head[^>]*>", lambda m: m.group(0) + HEAD_GUARD, page_text, count=1, flags=re.I)
        if HEAD_GUARD not in text:
            text = HEAD_GUARD + text
        tail = "<script>window.__JOB=" + payload + ";</script><script>" + meter.replace("</", "<\\/") + "</script>"
        cut = text.lower().rfind("</body>")
        return text + tail if cut < 0 else text[:cut] + tail + text[cut:]

    def run_job(self, page_text, job, width, height, reduced=False, budget=DUMP_BUDGET_MS):
        number = next(self.counter)
        job = dict(job, reduced=reduced)
        inner = self.workdir / ("inst-%d.html" % number)
        inner.write_text(self.instrument(page_text, job), encoding="utf-8")
        target = inner
        window = (width, height + self.ui_offset())
        if width < MIN_WINDOW:
            target = self.workdir / ("wrap-%d.html" % number)
            target.write_text(FRAME.format(src=inner.name, w=width, h=height), encoding="utf-8")
            window = (MIN_WINDOW, height + self.ui_offset())
        profile = self.profile()
        command = self.flags(window[0], window[1], profile, reduced) + ["--virtual-time-budget=%d" % budget, "--dump-dom", "file://%s?k=%d" % (target, number)]
        stdout, note = self.execute(command, JOB_TIMEOUT_S)
        shutil.rmtree(profile, ignore_errors=True)
        if stdout is None:
            return None, note
        found = re.search(r'<pre id="__out">(.*?)</pre>', stdout, re.S)
        if not found:
            return None, "no output from the page (the meter never reported; Chrome said: %s)" % (note or "")[-200:].strip()
        return json.loads(html.unescape(found.group(1))), None

    def shot(self, page_path, hash_text, out_png, width, height):
        number = next(self.counter)
        url = "file://%s?k=%d#%s" % (page_path, number, hash_text)
        window = (width, height)
        if width < MIN_WINDOW:
            wrap = self.workdir / ("shotwrap-%d.html" % number)
            wrap.write_text(FRAME.format(src=url, w=width, h=height), encoding="utf-8")
            url = "file://%s?k=%d" % (wrap, number)
            window = (MIN_WINDOW, height)
        return self.capture(url, out_png, window)

    def capture(self, url, out_png, window, budget=SHOT_BUDGET_MS):
        out_png = Path(out_png)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        if out_png.exists():
            out_png.unlink()
        profile = self.profile()
        command = self.flags(window[0], window[1], profile) + ["--virtual-time-budget=%d" % budget, "--screenshot=" + str(out_png), url]
        stdout, note = self.execute(command, SHOT_TIMEOUT_S)
        shutil.rmtree(profile, ignore_errors=True)
        if stdout is None:
            return note
        if not out_png.exists() or out_png.stat().st_size == 0:
            return "no screenshot was written"
        return None


class Check:
    def __init__(self, directory, states, computed_ms, limits, exceptions, tolerance_ms, chrome, only_steps=None, shoot=True):
        self.shoot = shoot
        self.dir = Path(directory)
        self.only = None if only_steps is None else set(only_steps)
        self.path_keys = []
        self.states = states or {}
        self.computed = computed_ms or {}
        self.limits = limits or {}
        self.exceptions = exceptions or []
        self.tolerance = tolerance_ms
        self.chrome = chrome
        self.failures = []
        self.warnings = []
        self.script = self.load_script()
        self.steps = {s.get("id"): s for s in self.script.get("steps", []) if isinstance(s, dict)}
        self.labels = self.load_labels()
        self.measured = {}
        self.points_measured = 0
        self.unique_points = 0
        self.shot_records = []

    def load_script(self):
        path = self.dir / "script.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def load_labels(self):
        table = json.loads((TEMPLATES / "labels.json").read_text(encoding="utf-8"))
        return table.get(self.script.get("lang", "pt-BR"), table.get("pt-BR", {}))

    def fail(self, text):
        if text not in self.failures:
            self.failures.append(text)

    def state_at(self, step, beat, choices):
        key = address(step, beat, choices)
        if key not in self.states:
            self.fail("states.json has no point %s (the page and the static check disagree on the points)" % key)
            return None
        return self.states[key]

    def build_points(self, paths):
        points = {}
        order = []
        for index, path in enumerate(paths):
            for entry in path:
                step = entry.get("step")
                choices = parse_choices(entry.get("choices"))
                final = address(step, None, choices)
                if final not in points:
                    state = self.state_at(step, None, choices)
                    if state is not None:
                        points[final] = {"address": final, "step": step, "beat": None, "choices": choices, "expected": state, "path": index, "paths": [index]}
                        order.append(final)
                        self.add_beats(points, order, step, choices, index)
                        pending = {k: v for k, v in choices.items() if k != step}
                        if pending != choices:
                            self.add_beats(points, order, step, pending, index)
                elif index not in points[final]["paths"]:
                    points[final]["paths"].append(index)
        self.add_remaining(points, order, paths)
        return [points[k] for k in order]

    def path_of(self, paths, step, choices):
        without = {k: v for k, v in choices.items() if k != step}
        loose = None
        for index, path in enumerate(paths):
            for entry in path:
                if entry.get("step") != step:
                    continue
                own = parse_choices(entry.get("choices"))
                if own == choices:
                    return index
                if loose is None and {k: v for k, v in own.items() if k != step} == without:
                    loose = index
        return 0 if loose is None else loose

    def add_remaining(self, points, order, paths):
        steps = {e.get("step") for p in paths for e in p}
        for key, state in self.states.items():
            if key in points:
                continue
            fields = dict(part.split("=", 1) for part in key.split("&") if "=" in part)
            step = fields.get("step")
            if step not in steps:
                continue
            beat = int(fields["beat"]) if "beat" in fields else None
            choices = parse_choices(fields.get("choice"))
            index = self.path_of(paths, step, choices)
            points[key] = {"address": key, "step": step, "beat": beat, "choices": choices, "expected": state, "path": index, "paths": [index]}
            order.append(key)

    def add_beats(self, points, order, step, choices, index):
        final = self.states.get(address(step, None, choices))
        picked = step in choices
        required = final.get("beat", 0) if final and not picked else 0
        beat = 0
        while beat < required or address(step, beat, choices) in self.states:
            key = address(step, beat, choices)
            beat += 1
            if key in points:
                continue
            state = self.state_at(step, beat - 1, choices)
            if state is None:
                continue
            points[key] = {"address": key, "step": step, "beat": beat - 1, "choices": choices, "expected": state, "path": index, "paths": [index]}
            order.append(key)

    def chunks(self, items, size):
        return [items[i:i + size] for i in range(0, len(items), size)]

    def run_points(self, browser, page_text, points, width, height, reduced, finals_only):
        chosen = [p for p in points if p["beat"] is None] if finals_only else points
        jobs = [{"mode": "points", "points": chunk, "labels": self.labels} for chunk in self.chunks(chosen, CHUNK)]
        results = self.pool_map(lambda job: browser.run_job(page_text, job, width, height, reduced), jobs)
        heights = set()
        for job, (out, note) in zip(jobs, results):
            self.absorb(job["points"], out, note, width, reduced)
            if out:
                heights.update(round(h * 2) / 2 for h in out.get("bar_heights", []))
        if len(heights) > 1:
            self.fail("bar @%d: the height of #demo-bar changes between points %s" % (width, sorted(heights)))
        self.points_measured += len(chosen)

    def absorb(self, chunk, out, note, width, reduced):
        tag = "@%d%s" % (width, " reduced-motion" if reduced else "")
        if out is None:
            self.fail("browser %s: %s" % (tag, note))
            return
        if out.get("fatal"):
            self.fail("browser %s: %s" % (tag, out["fatal"]))
            return
        for err in out.get("errors", []):
            self.fail("javascript error %s: %s" % (tag, err))
        if out.get("vw") and (out.get("vw") != width or out.get("vh") != WIDE[1]):
            self.fail("viewport %s: the page measured %sx%s, not the requested size" % (tag, out.get("vw"), out.get("vh")))
        by_address = {r.get("address"): r for r in out.get("results", [])}
        for point in chunk:
            result = by_address.get(point["address"])
            where = "%s %s%s" % (point["step"], tag, "" if point["beat"] is None else " beat " + str(point["beat"]))
            if result is None:
                self.fail("%s: the meter returned nothing for this point" % where)
                continue
            for text in result.get("fails", []):
                self.fail("%s: %s" % (where, text))
            for text in result.get("warns", []):
                warning = "%s: %s" % (where, text)
                if warning not in self.warnings:
                    self.warnings.append(warning)

    def pool_map(self, fn, items):
        with concurrent.futures.ThreadPoolExecutor(max_workers=chrome_jobs()) as pool:
            return list(pool.map(fn, items))

    def limit_for(self, step):
        for item in self.exceptions:
            if item.get("step") == step and item.get("limit") == "step_ms_max":
                return item.get("value"), True
        return self.limits.get("step_ms_max", 6000), False

    def run_play(self, browser, page_text, paths, reduced):
        seen = {}
        for path in paths:
            for entry in path:
                seen.setdefault(entry.get("step"), parse_choices(entry.get("choices")))
        items = []
        for step, choices in seen.items():
            expected = self.state_at(step, None, choices)
            if expected is not None:
                items.append({"step": step, "choices": choices, "expected": expected, "computed_ms": self.computed.get(step, 0), "has_choice": bool(self.steps.get(step, {}).get("choice"))})
        jobs = [{"mode": "play", "steps": chunk, "labels": self.labels} for chunk in self.chunks(items, 6)]
        results = self.pool_map(lambda job: browser.run_job(page_text, job, WIDE[0], WIDE[1], reduced), jobs)
        for job, (out, note) in zip(jobs, results):
            self.absorb_play(job["steps"], out, note, reduced)

    def absorb_play(self, chunk, out, note, reduced):
        tag = "reduced-motion play" if reduced else "play"
        if out is None or out.get("fatal"):
            self.fail("browser %s: %s" % (tag, note if out is None else out["fatal"]))
            return
        for err in out.get("errors", []):
            self.fail("javascript error %s: %s" % (tag, err))
        by_step = {r.get("step"): r for r in out.get("results", [])}
        for item in chunk:
            result = by_step.get(item["step"])
            if result is None:
                self.fail("%s: %s: the meter returned nothing for this step" % (item["step"], tag))
                continue
            for text in result.get("fails", []):
                self.fail("%s: %s: %s" % (item["step"], tag, text))
            if not reduced and result.get("ms") is not None:
                self.judge_duration(item["step"], result["ms"])

    def judge_duration(self, step, ms):
        self.measured[step] = ms
        limit, excepted = self.limit_for(step)
        computed = self.computed.get(step)
        if computed is None:
            self.fail("%s: no computed duration was given to compare with the measured %d ms" % (step, ms))
        elif abs(ms - computed) > self.tolerance:
            self.fail("%s: measured %d ms but computed %d ms (tolerance %d)" % (step, ms, computed, self.tolerance))
        if limit is not None and ms > limit:
            self.fail("%s: measured %d ms is above the limit %d ms" % (step, ms, limit))
        elif excepted:
            self.warnings.append("%s: runs %d ms under a declared exception (limit %d ms)" % (step, ms, limit))

    def shots(self, browser, points, paths):
        shots_dir = self.dir / "check" / "shots"
        if self.only is None:
            shutil.rmtree(shots_dir, ignore_errors=True)
        jobs = []
        used = set()
        for width, height in VIEWPORTS:
            for point in points:
                if width != WIDE[0] and point["beat"] is not None:
                    continue
                suffix = "" if point["beat"] is None else "-b%d" % point["beat"]
                name = "%02d-%s%s.png" % (point["path"], point["step"], suffix)
                if (width, name) in used:
                    name = name[:-4] + "-" + hashlib.md5(point["address"].encode("utf-8")).hexdigest()[:6] + ".png"
                used.add((width, name))
                jobs.append({"w": width, "h": height, "point": point, "file": shots_dir / str(width) / name})
        page = self.dir / "demo.html"
        notes = self.pool_map(lambda j: browser.shot(page, j["point"]["address"], j["file"], j["w"], j["h"]), jobs)
        for job, note in zip(jobs, notes):
            if note:
                self.fail("%s @%d: %s" % (job["point"]["address"], job["w"], note))
        return jobs

    def digest(self, job):
        file = job["file"]
        return hashlib.md5(file.read_bytes()).hexdigest() if file.exists() else None

    def judge_shots(self, jobs, paths, points):
        by_key = {(j["w"], j["point"]["address"]): j for j in jobs}
        for width, _ in VIEWPORTS:
            self.judge_finals(by_key, width, paths)
            if width == WIDE[0]:
                self.judge_beats(by_key, width, points)
        for width, _ in VIEWPORTS:
            hashes = {self.digest(j) for j in jobs if j["w"] == width and j["file"].exists()}
            if len(hashes) == 1 and sum(1 for j in jobs if j["w"] == width) > 1:
                self.fail("@%d: every shot is identical (a cache or a blank page)" % width)

    def judge_finals(self, by_key, width, paths):
        for index, path in enumerate(paths):
            digests = []
            for entry in path:
                key = (width, address(entry.get("step"), None, parse_choices(entry.get("choices"))))
                job = by_key.get(key)
                digest = self.digest(job) if job else None
                if digest:
                    digests.append((entry.get("step"), digest))
            first = {}
            for step, digest in digests:
                if digest in first and first[digest] != step:
                    self.fail("@%d path %d: the shots of %s and %s are identical" % (width, index, first[digest], step))
                first.setdefault(digest, step)

    def judge_beats(self, by_key, width, points):
        grouped = {}
        for point in points:
            grouped.setdefault((point["step"], canonical(point["choices"])), []).append(point)
        for group in grouped.values():
            beats = sorted([p for p in group if p["beat"] is not None], key=lambda p: p["beat"])
            final = [p for p in group if p["beat"] is None]
            for a, b in zip(beats, beats[1:] + final):
                if canonical(strip_beat(a["expected"])) == canonical(strip_beat(b["expected"])):
                    continue
                ja, jb = by_key.get((width, a["address"])), by_key.get((width, b["address"]))
                if ja and jb and self.digest(ja) and self.digest(ja) == self.digest(jb):
                    self.fail("@%d: %s and %s have different states but identical shots" % (width, a["address"], b["address"]))

    def index(self, jobs):
        records = []
        for job in jobs:
            point = job["point"]
            step = self.steps.get(point["step"], {})
            for index in point["paths"]:
                records.append({
                    "shot": str(job["file"].relative_to(self.dir / "check")),
                    "viewport": job["w"],
                    "path": self.path_keys[index],
                    "step": point["step"],
                    "beat": point["beat"],
                    "address": point["address"],
                    "title": step.get("title"),
                    "narration": step.get("narration"),
                    "note": step.get("note"),
                    "layout": step.get("layout"),
                })
        target = self.dir / "check" / "index.json"
        if self.only is not None and target.exists():
            fresh = {(r["address"], r["viewport"], r["path"]) for r in records}
            old = [r for r in json.loads(target.read_text(encoding="utf-8")) if (r.get("address"), r.get("viewport"), r.get("path")) not in fresh]
            records = old + records
        target.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
        return records

    def others(self, point):
        return {k: v for k, v in point["choices"].items() if k != point["step"]}

    def sheets(self, browser, jobs, points):
        sheets_dir = self.dir / "check" / "sheets"
        if self.only is None:
            shutil.rmtree(sheets_dir, ignore_errors=True)
        sheets_dir.mkdir(parents=True, exist_ok=True)
        wide = {j["point"]["address"]: j for j in jobs if j["w"] == WIDE[0]}
        first_choices = {}
        for point in points:
            first_choices.setdefault(point["step"], self.others(point))
        work = []
        for step, choices in first_choices.items():
            mine = [p for p in points if p["step"] == step and canonical(self.others(p)) == canonical(choices)]
            frames = sorted([wide[p["address"]] for p in mine if p["beat"] is not None], key=lambda j: j["point"]["beat"])
            frames += [wide[p["address"]] for p in mine if p["beat"] is None]
            work.append((step, [f for f in frames if f["file"].exists()]))
        notes = self.pool_map(lambda item: self.sheet(browser, sheets_dir, item[0], item[1]), work)
        for (step, _), note in zip(work, notes):
            if note:
                self.fail("%s: contact sheet: %s" % (step, note))

    def sheet(self, browser, sheets_dir, step, frames):
        if not frames:
            return "no shots to put on the sheet"
        columns = 3
        cell_w, cell_h, caption = 460, 288, 26
        cells = "".join(
            '<figure style="margin:0;width:%dpx"><div style="font:13px sans-serif;height:%dpx;color:#222">%s</div><img src="file://%s" style="width:%dpx;height:%dpx;border:1px solid #888;display:block"></figure>'
            % (cell_w, caption, "final" if f["point"]["beat"] is None else "beat %d" % f["point"]["beat"], f["file"], cell_w, cell_h)
            for f in frames
        )
        rows = -(-len(frames) // columns)
        width = columns * (cell_w + 16) + 16
        height = rows * (cell_h + caption + 16) + 16
        page = browser.workdir / ("sheet-%s.html" % step)
        page.write_text('<!DOCTYPE html><html><body style="margin:0;padding:16px;background:#fff"><div style="display:flex;flex-wrap:wrap;gap:16px">%s</div></body></html>' % cells, encoding="utf-8")
        return browser.capture("file://%s" % page, sheets_dir / (step + ".png"), (width, height), 3000)

    def run(self):
        page = self.dir / "demo.html"
        if not page.exists():
            return self.report(None, False, "Nobody saw the demo: demo.html does not exist, build it first.")
        work = Path(tempfile.mkdtemp(prefix="demo-browser-"))
        try:
            browser = Browser(self.chrome, work)
            return self.measure_all(browser, page.read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def default_option(self, step):
        options = (self.steps.get(step, {}).get("choice") or {}).get("options", [])
        return next((o.get("id") for o in options if o.get("default")), None)

    def path_key(self, path):
        picks = parse_choices(path[-1].get("choices")) if path else {}
        if all(self.default_option(step) == option for step, option in picks.items()):
            return "default"
        return ",".join(k + ":" + v for k, v in picks.items())

    def narrowed(self, path):
        if self.only is None:
            return path
        wanted = {i for i, entry in enumerate(path) if entry["step"] in self.only}
        keep = wanted | {i - 1 for i in wanted} | {i + 1 for i in wanted}
        return [entry for i, entry in enumerate(path) if i in keep]

    def measure_all(self, browser, page_text):
        out, note = browser.run_job(page_text, {"mode": "probe", "labels": self.labels}, WIDE[0], WIDE[1])
        if out is None or out.get("fatal"):
            self.fail("browser: could not start the demo: %s" % (note if out is None else out["fatal"]))
            return self.report(browser, True, None)
        for err in out.get("errors", []):
            self.fail("javascript error on load: %s" % err)
        whole = [[{"step": e.get("step"), "choices": e.get("choices")} for e in path] for path in out["results"]["paths"]]
        self.path_keys = [self.path_key(path) for path in whole]
        paths = [self.narrowed(path) for path in whole]
        points = self.build_points(paths)
        self.unique_points = len(points)
        (self.dir / "check").mkdir(exist_ok=True)
        for width, height in VIEWPORTS:
            self.run_points(browser, page_text, points, width, height, False, width != WIDE[0])
        self.run_points(browser, page_text, points, WIDE[0], WIDE[1], True, True)
        self.run_play(browser, page_text, paths, False)
        self.run_play(browser, page_text, paths, True)
        if not self.shoot:
            return self.report(browser, True, None)
        jobs = self.shots(browser, points, paths)
        self.judge_shots(jobs, paths, points)
        records = self.index(jobs)
        self.sheets(browser, jobs, points)
        self.shot_records = records
        return self.report(browser, True, None)

    def report(self, browser, ran, first):
        failures = list(self.failures)
        if first is None:
            first = "Browser check: %d points measured, %d shots taken, %d failures." % (self.points_measured, len(self.shot_records), len(failures))
        nobody = not ran
        result = {
            "ran": ran,
            "nobody_saw": nobody,
            "first_line": first,
            "failures": failures,
            "warnings": self.warnings,
            "measured_ms": self.measured,
            "points": self.points_measured,
            "unique_points": self.unique_points,
            "shots": len(self.shot_records),
            "chrome": self.chrome,
            "exit_code": 1 if (nobody or failures) else 0,
        }
        check_dir = self.dir / "check"
        if check_dir.exists():
            (check_dir / "browser.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result


def run(directory, states, computed_ms, limits, exceptions, tolerance_ms, only_steps=None, shoot=True):
    chrome = find_chrome()
    check = Check(directory, states, computed_ms, limits, exceptions, tolerance_ms, chrome, only_steps, shoot)
    if chrome is None:
        return check.report(None, False, "Nobody saw the demo: no Chrome or Chromium was found (put it on PATH or set DEMO_CHROME). Only the static check ran.")
    return check.run()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure a built demo in headless Chrome.")
    parser.add_argument("--dir", required=True)
    parser.add_argument("--only", nargs="*", help="measure only these step ids and their neighbors")
    args = parser.parse_args(argv)
    directory = Path(args.dir)
    sys.path.insert(0, str(HERE))
    import demo

    static = demo.run_static(str(directory))
    if static["report"].errors or not static["script"]:
        print("the static check failed; fix it first (devflow demo check --static)")
        return 1
    states = demo.write_states(str(directory), static["points"])
    durations = json.loads((TEMPLATES / "durations.json").read_text(encoding="utf-8"))
    result = run(directory, states, static["computed_ms"], static["limits"], static["script"].get("exceptions") or [], durations.get("measure_tolerance_ms", 400), args.only)
    print(result["first_line"])
    print(json.dumps({k: v for k, v in result.items() if k != "first_line"}, ensure_ascii=False, indent=1))
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
