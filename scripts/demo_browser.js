class DemoMeter {
  static MAX_PER_KIND = 6;

  static sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  static $(selector, root = document) {
    return root.querySelector(selector);
  }

  static $$(selector, root = document) {
    return Array.from(root.querySelectorAll(selector));
  }

  static attempt(test) {
    try {
      return Boolean(test());
    } catch (e) {
      return false;
    }
  }

  static async waitFor(test, ms = 6000, step = 20) {
    const t0 = performance.now();
    while (performance.now() - t0 < ms) {
      if (DemoMeter.attempt(test)) return true;
      await DemoMeter.sleep(step);
    }
    return false;
  }

  static ready() {
    return DemoMeter.waitFor(() => document.body.dataset.ready === "1", 8000, 10);
  }

  static adder(fails) {
    return (kind, msg) => fails.push(kind + ": " + msg);
  }

  static canon(value) {
    if (Array.isArray(value)) return value.map((v) => DemoMeter.canon(v));
    if (value && typeof value === "object") {
      return Object.fromEntries(Object.keys(value).sort().map((k) => [k, DemoMeter.canon(value[k])]));
    }
    return value;
  }

  static same(a, b) {
    return JSON.stringify(DemoMeter.canon(a)) === JSON.stringify(DemoMeter.canon(b));
  }

  static diffKeys(a, b) {
    const keys = new Set(Object.keys(a || {}).concat(Object.keys(b || {})));
    return Array.from(keys).filter((k) => !DemoMeter.same((a || {})[k], (b || {})[k])).sort();
  }

  static ancestors(el) {
    const found = [];
    const cursor = { node: el };
    while (cursor.node && cursor.node !== document.documentElement) {
      found.push(cursor.node);
      cursor.node = cursor.node.parentElement;
    }
    return found;
  }

  static isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    return DemoMeter.ancestors(el).every((e) => {
      const s = getComputedStyle(e);
      return s.display !== "none" && s.visibility !== "hidden";
    });
  }

  static resolve(target) {
    if (!target) return null;
    if (target === "choice") return DemoMeter.$("#demo-choice");
    const dot = target.indexOf(".");
    if (dot < 0) return null;
    const scope = target.slice(0, dot);
    const name = target.slice(dot + 1);
    if (scope === "memory" || scope === "terminal" || scope === "modal") {
      return DemoMeter.$("#demo-" + scope + ' [data-line-id="' + name + '"], #demo-' + scope + ' [data-id="' + name + '"]');
    }
    return DemoMeter.$('#demo-stage [data-screen="' + scope + '"] [data-target="' + name + '"]');
  }

  static parseColor(text) {
    const rgb = String(text).match(/^rgba?\(([^)]+)\)$/);
    if (rgb) {
      const p = rgb[1].split(/[\s,/]+/).filter(Boolean).map(Number);
      return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
    }
    const srgb = String(text).match(/^color\(srgb ([^)]+)\)$/);
    if (srgb) {
      const p = srgb[1].split(/[\s/]+/).filter(Boolean).map(Number);
      return [p[0] * 255, p[1] * 255, p[2] * 255, p.length > 3 ? p[3] : 1];
    }
    return null;
  }

  static blend(fg, bg) {
    const a = fg[3];
    return [fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a), 1];
  }

  static backdrop(el) {
    const layers = [];
    const chain = DemoMeter.ancestors(el).concat([document.documentElement]);
    for (const e of chain) {
      const s = getComputedStyle(e);
      if (s.backgroundImage && s.backgroundImage !== "none") return null;
      const c = DemoMeter.parseColor(s.backgroundColor);
      if (c && c[3] > 0) {
        layers.push(c);
        if (c[3] >= 0.999) break;
      }
    }
    return layers.reduceRight((base, layer) => DemoMeter.blend(layer, base), [255, 255, 255, 1]);
  }

  static luminance(c) {
    const f = c.slice(0, 3).map((v) => {
      const n = v / 255;
      return n <= 0.03928 ? n / 12.92 : Math.pow((n + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2];
  }

  static ratio(a, b) {
    const sorted = [DemoMeter.luminance(a), DemoMeter.luminance(b)].sort((p, r) => r - p);
    return (sorted[0] + 0.05) / (sorted[1] + 0.05);
  }

  static nodes(walker) {
    const found = [];
    const cursor = { node: walker.nextNode() };
    while (cursor.node) {
      found.push(cursor.node);
      cursor.node = walker.nextNode();
    }
    return found;
  }

  static textElements(roots) {
    const seen = new Set();
    roots.filter(Boolean).forEach((root) => {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      DemoMeter.nodes(walker).forEach((node) => {
        const el = node.parentElement;
        if (el && node.nodeValue.trim() && !el.closest("svg, script, style, .demo-copy") && DemoMeter.isVisible(el)) seen.add(el);
      });
    });
    return Array.from(seen);
  }

  static opacityOf(el) {
    return DemoMeter.ancestors(el).reduce((o, e) => o * parseFloat(getComputedStyle(e).opacity), 1);
  }

  static rectOf(el) {
    const r = el.getBoundingClientRect();
    return [r.left, r.top, r.right, r.bottom].map((v) => Math.round(v * 10) / 10);
  }

  static label(el) {
    if (el.id) return "#" + el.id;
    const tag = el.tagName.toLowerCase();
    const named = el.dataset && (el.dataset.target || el.dataset.lineId || el.dataset.id);
    const mark = named ? "[" + named + "]" : "";
    const cls = typeof el.className === "string" && el.className.trim() ? "." + el.className.trim().split(/\s+/)[0] : "";
    return tag + mark + cls;
  }

  static findButton(kind) {
    const bar = DemoMeter.$("#demo-bar");
    if (!bar) return null;
    const byAttr = bar.querySelector('[data-action="' + kind + '"], #demo-' + kind);
    if (byAttr) return byAttr;
    const text = ((window.__JOB.labels || {})[kind] || "").trim();
    if (!text) return null;
    return DemoMeter.$$("button", bar).find((b) => b.textContent.trim().indexOf(text) === 0) || null;
  }

  static checkRing(st, add, narrow) {
    const rings = DemoMeter.$$("#demo-ring");
    if (rings.length !== 1) add("ring", rings.length + " nodes with #demo-ring");
    const ring = rings[0];
    if (!ring) return;
    const shown = DemoMeter.isVisible(ring);
    const want = st.ring && st.ring.target;
    if (!want && shown) add("ring", "visible but the state has no ring target");
    if (want) DemoMeter.checkRingOnTarget(ring, shown, want, add, narrow);
    const pulsing = ring.hasAttribute("data-pulse") && ring.dataset.pulse !== "false" && ring.dataset.pulse !== "0";
    const wantPulse = Boolean(st.ring && st.ring.pulse);
    if (pulsing !== wantPulse) add("pulse", "DOM pulse=" + pulsing + " but state pulse=" + wantPulse);
    if (pulsing && !(st.choice && st.choice.open)) add("pulse", "pulses outside a choice");
    if (window.__JOB.reduced && getComputedStyle(ring).animationName !== "none") add("reduced", "ring still animates with reduced motion");
  }

  static checkRingOnTarget(ring, shown, want, add, narrow) {
    const target = DemoMeter.resolve(want);
    if (!target) return add("ring", "target " + want + " not found in the page");
    if (!shown) return add("ring", "hidden but the state puts it on " + want);
    const a = ring.getBoundingClientRect();
    const b = target.getBoundingClientRect();
    const off = Math.max(Math.abs(a.left - b.left), Math.abs(a.top - b.top), Math.abs(a.right - b.right), Math.abs(a.bottom - b.bottom));
    if (off > (window.__JOB.ring_tol || 4)) add("ring", "does not cover " + want + " (off by " + Math.round(off * 10) / 10 + "px)");
    if (narrow && (a.top < 0 || a.bottom > innerHeight || a.left < -1 || a.right > innerWidth + 1)) {
      add("narrow", "ring outside the window " + JSON.stringify(DemoMeter.rectOf(ring)));
    }
    return null;
  }

  static checkScene(st, add, narrow) {
    const stage = DemoMeter.$("#demo-stage");
    const screens = DemoMeter.$$("[data-screen]", stage);
    const seen = screens.filter((s) => DemoMeter.isVisible(s)).map((s) => s.dataset.screen).sort();
    const isScreen = st.scene && st.scene !== "terminal";
    const wantScreens = isScreen && st.layout !== "memory" ? [st.scene] : [];
    if (JSON.stringify(seen) !== JSON.stringify(wantScreens)) add("scene", "visible screens " + JSON.stringify(seen) + ", expected " + JSON.stringify(wantScreens));
    const term = DemoMeter.$("#demo-terminal");
    const mem = DemoMeter.$("#demo-memory");
    const wantTerm = st.scene === "terminal" && st.layout !== "memory";
    if (!term) add("scene", "no #demo-terminal");
    else if (DemoMeter.isVisible(term) !== wantTerm) add("scene", "terminal visible=" + DemoMeter.isVisible(term) + ", expected " + wantTerm);
    const wantMem = st.layout === "split" || st.layout === "memory";
    if (!mem) add("scene", "no #demo-memory");
    else if (DemoMeter.isVisible(mem) !== wantMem) add("scene", "memory visible=" + DemoMeter.isVisible(mem) + ", expected " + wantMem + " (layout " + st.layout + ")");
    DemoMeter.checkAgent(st, add, narrow);
    DemoMeter.checkMemoryLines(st, mem, add);
    DemoMeter.checkShownHidden(st, add);
  }

  static checkAgent(st, add, narrow) {
    const agent = DemoMeter.$("#demo-agent");
    if (!agent) return add("scene", "no #demo-agent");
    if (st.scene === "terminal") return null;
    const text = agent.textContent.trim();
    if (text !== (st.agent || "")) add("agent", "line is " + JSON.stringify(text.slice(0, 40)) + ", state says " + JSON.stringify(String(st.agent || "").slice(0, 40)));
    if (narrow && st.agent && DemoMeter.isVisible(agent)) {
      const r = agent.getBoundingClientRect();
      if (r.top < 0 || r.bottom > innerHeight) add("narrow", "agent line outside the window " + JSON.stringify(DemoMeter.rectOf(agent)));
    }
    return null;
  }

  static checkMemoryLines(st, mem, add) {
    if (!mem || !st.memory) return;
    const ids = DemoMeter.$$("[data-line-id]", mem).map((e) => e.dataset.lineId);
    const want = st.memory.map((m) => m.id);
    if (want.some((id) => ids.indexOf(id) < 0)) add("memory", "lines " + JSON.stringify(want) + " but the page has " + JSON.stringify(ids) + " (expected [data-line-id] on each line)");
  }

  static checkShownHidden(st, add) {
    (st.shown || []).forEach((t) => {
      const e = DemoMeter.resolve(t);
      if (!e) add("shown", t + " not found");
      else if (!DemoMeter.isVisible(e)) add("shown", t + " is not visible");
    });
    (st.hidden || []).forEach((t) => {
      const e = DemoMeter.resolve(t);
      if (e && DemoMeter.isVisible(e)) add("hidden", t + " is visible");
    });
  }

  static overflowOf(box) {
    const found = [];
    if (box.scrollHeight > box.clientHeight + 1 || box.scrollWidth > box.clientWidth + 1) {
      found.push(DemoMeter.label(box) + " scrolls (" + box.scrollWidth + "x" + box.scrollHeight + " in " + box.clientWidth + "x" + box.clientHeight + ")");
    }
    const br = box.getBoundingClientRect();
    DemoMeter.$$("*", box).forEach((e) => {
      if ((e.closest("svg") && e.tagName.toLowerCase() !== "svg") || e.closest(".demo-copy") || !DemoMeter.isVisible(e)) return;
      const r = e.getBoundingClientRect();
      if (r.right > br.right + 1 || r.left < br.left - 1 || r.bottom > br.bottom + 1 || r.top < br.top - 1) found.push(DemoMeter.label(e) + " leaves " + DemoMeter.label(box));
      const s = getComputedStyle(e);
      const clips = s.overflowX !== "visible" || s.overflowY !== "visible";
      if (clips && (e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1)) found.push(DemoMeter.label(e) + " has inner scroll or clips its content");
    });
    return found;
  }

  static checkOverflow(add) {
    if (document.documentElement.scrollWidth > innerWidth + 1) add("overflow", "horizontal scroll (" + document.documentElement.scrollWidth + " > " + innerWidth + ")");
    const stage = DemoMeter.$("#demo-stage");
    const boxes = [DemoMeter.$("#demo-terminal"), DemoMeter.$("#demo-memory"), DemoMeter.$("#demo-modal"), DemoMeter.$("#demo-bar")]
      .concat(DemoMeter.$$("[data-screen]", stage))
      .filter((e) => e && DemoMeter.isVisible(e));
    boxes.flatMap((b) => DemoMeter.overflowOf(b)).slice(0, DemoMeter.MAX_PER_KIND).forEach((m) => add("overflow", m));
    const list = DemoMeter.$("#demo-list");
    if (list && DemoMeter.isVisible(list) && list.scrollWidth > list.clientWidth + 1) add("overflow", "#demo-list scrolls horizontally");
  }

  static judgeContrast(el, color, host, low, warn) {
    const bg = DemoMeter.backdrop(host);
    if (!bg) {
      warn("contrast", DemoMeter.label(el) + " sits on a background image or gradient: contrast not measured");
      return;
    }
    const fg = color[3] < 1 ? DemoMeter.blend(color, bg) : color;
    const r = DemoMeter.ratio(fg, bg);
    if (r < 4.5) low.push(DemoMeter.label(el) + " contrast " + Math.round(r * 100) / 100 + ":1");
  }

  static svgTexts(roots) {
    return roots.filter(Boolean).flatMap((root) => DemoMeter.$$("svg text, svg tspan", root))
      .filter((t) => t.textContent.trim() && DemoMeter.isVisible(t));
  }

  static checkText(add, warn) {
    const roots = [DemoMeter.$("#demo-stage"), DemoMeter.$("#demo-bar"), DemoMeter.$("#demo-list")];
    const faded = [];
    const low = [];
    DemoMeter.dimmedPanels().concat(DemoMeter.overlaidPanels()).forEach((m) => faded.push(m));
    DemoMeter.textElements(roots).forEach((el) => {
      const o = DemoMeter.opacityOf(el);
      if (o < 0.99) faded.push(DemoMeter.label(el) + " opacity " + Math.round(o * 100) / 100);
      const color = DemoMeter.parseColor(getComputedStyle(el).color);
      if (!color) warn("contrast", DemoMeter.label(el) + " has a text color that cannot be measured");
      else DemoMeter.judgeContrast(el, color, el, low, warn);
    });
    DemoMeter.svgTexts(roots).forEach((t) => {
      const o = DemoMeter.opacityOf(t);
      if (o < 0.99) faded.push(DemoMeter.label(t) + " opacity " + Math.round(o * 100) / 100);
      const fill = DemoMeter.parseColor(getComputedStyle(t).fill);
      if (!fill) warn("contrast", DemoMeter.label(t) + " (svg text) has a fill that cannot be measured");
      else DemoMeter.judgeContrast(t, fill, t.ownerSVGElement.parentElement || t.ownerSVGElement, low, warn);
    });
    faded.slice(0, DemoMeter.MAX_PER_KIND).forEach((m) => add("faded", m));
    low.slice(0, DemoMeter.MAX_PER_KIND).forEach((m) => add("contrast", m));
  }

  static overlaidPanels() {
    const allowed = "#demo-ring, #demo-modal, .demo-copy, #demo-links, #demo-bar, #demo-list, #demo-agent";
    const stage = DemoMeter.$("#demo-stage");
    const panels = [DemoMeter.$("#demo-terminal"), DemoMeter.$("#demo-memory")].concat(DemoMeter.$$("[data-screen]", stage)).filter((p) => p && DemoMeter.isVisible(p));
    const found = [];
    panels.forEach((p) => {
      const pr = p.getBoundingClientRect();
      DemoMeter.$$("*", stage).forEach((e) => {
        if (p.contains(e) || e.contains(p) || e.closest(allowed) || e.closest("svg") || !DemoMeter.isVisible(e)) return;
        const bg = DemoMeter.parseColor(getComputedStyle(e).backgroundColor);
        if (!bg || bg[3] <= 0) return;
        const r = e.getBoundingClientRect();
        const w = Math.max(0, Math.min(r.right, pr.right) - Math.max(r.left, pr.left));
        const h = Math.max(0, Math.min(r.bottom, pr.bottom) - Math.max(r.top, pr.top));
        if (w * h >= 0.5 * pr.width * pr.height) found.push(DemoMeter.label(p) + " is dimmed by an overlay: " + DemoMeter.label(e));
      });
    });
    return Array.from(new Set(found));
  }

  static dimmedPanels() {
    const panels = [DemoMeter.$("#demo-stage"), DemoMeter.$("#demo-terminal"), DemoMeter.$("#demo-memory")]
      .concat(DemoMeter.$$("#demo-stage [data-screen]"))
      .filter((p) => p && DemoMeter.isVisible(p));
    const found = [];
    panels.forEach((p) => {
      DemoMeter.ancestors(p).concat([p]).forEach((e) => {
        const s = getComputedStyle(e);
        if (s.filter !== "none" || (s.backdropFilter && s.backdropFilter !== "none")) found.push(DemoMeter.label(p) + " dimmed by a filter on " + DemoMeter.label(e));
      });
    });
    return Array.from(new Set(found));
  }

  static checkBar(add, narrow) {
    const bar = DemoMeter.$("#demo-bar");
    if (!bar) return add("bar", "no #demo-bar");
    const next = DemoMeter.findButton("next");
    if (!next) add("bar", 'no Next button found (data-action="next" or its label)');
    else {
      const r = next.getBoundingClientRect();
      if (r.left < 0 || r.top < 0 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1) add("bar", "Next outside the window " + JSON.stringify(DemoMeter.rectOf(next)));
    }
    const fraction = window.__JOB.bar_fraction || 0.4;
    if (narrow && bar.getBoundingClientRect().height > innerHeight * fraction) add("narrow", "bar takes " + Math.round(bar.getBoundingClientRect().height) + "px of " + innerHeight);
    if (narrow && DemoMeter.$$("#demo-links path, #demo-links line, #demo-links polyline").length) add("narrow", "links drawn on a narrow screen");
    return null;
  }

  static checkList(add) {
    const list = DemoMeter.$("#demo-list");
    if (innerWidth >= 1200 && !(list && DemoMeter.isVisible(list))) add("list", "#demo-list is not open at " + innerWidth + " px");
  }

  static measure(point, st) {
    const fails = [];
    const warns = [];
    const add = DemoMeter.adder(fails);
    const warn = DemoMeter.adder(warns);
    const narrow = innerWidth < 900;
    if (!DemoMeter.$("#demo-stage")) return { fails: ["page: no #demo-stage"], warns };
    DemoMeter.checkRing(st, add, narrow);
    DemoMeter.checkScene(st, add, narrow);
    DemoMeter.checkOverflow(add);
    DemoMeter.checkText(add, warn);
    DemoMeter.checkBar(add, narrow);
    DemoMeter.checkList(add);
    if (!DemoMeter.same(st, point.expected)) {
      const keys = DemoMeter.diffKeys(st, point.expected);
      const got = JSON.stringify(keys.map((k) => DemoMeter.canon(st)[k])).slice(0, 160);
      const want = JSON.stringify(keys.map((k) => DemoMeter.canon(point.expected)[k])).slice(0, 160);
      add("state", "demo.state() differs from states.json in " + keys.join(", ") + ": got " + got + " want " + want);
    }
    return { fails, warns };
  }

  static async goTo(step, beat, choices) {
    window.demo.go(step, beat, choices || {});
    await DemoMeter.sleep(0);
    const ok = await DemoMeter.ready();
    await DemoMeter.sleep(innerWidth < 900 ? 160 : 60);
    return ok;
  }

  static async boot(job) {
    const found = await DemoMeter.waitFor(() => window.demo, 6000);
    if (!found) throw new Error("window.demo never appeared");
    ["state", "go", "play", "finish", "paths"].forEach((m) => {
      if (typeof window.demo[m] !== "function") throw new Error("window.demo." + m + " is missing");
    });
    if (!(await DemoMeter.ready())) throw new Error('the page never set body.dataset.ready = "1"');
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (Boolean(job.reduced) !== reduced) throw new Error("reduced motion is " + reduced + ", the job asked " + Boolean(job.reduced));
    return reduced;
  }

  static probe() {
    return { paths: window.demo.paths(), has_play: typeof window.demo.play === "function" };
  }

  static async points(job) {
    const results = [];
    for (const p of job.points) {
      const r = { address: p.address, fails: [], warns: [], bar_h: null };
      try {
        const ok = await DemoMeter.goTo(p.step, p.beat === null ? undefined : p.beat, p.choices);
        if (!ok) r.fails.push("ready: the page did not settle at " + p.address);
        else {
          const measured = DemoMeter.measure(p, window.demo.state());
          r.fails = measured.fails;
          r.warns = measured.warns;
          const bar = DemoMeter.$("#demo-bar");
          r.bar_h = bar ? Math.round(bar.getBoundingClientRect().height * 10) / 10 : null;
        }
      } catch (e) {
        r.fails.push("js: " + (e && e.message ? e.message : e));
      }
      results.push(r);
    }
    return results;
  }

  static async playOne(it) {
    const r = { step: it.step, fails: [], ms: null };
    try {
      await DemoMeter.goTo(it.step, 0, it.choices);
      const limit = Math.max((it.computed_ms || 0) * 4, 30000);
      const t0 = performance.now();
      const ret = window.demo.play();
      const timeout = { hit: false };
      if (ret && typeof ret.then === "function") {
        await Promise.race([ret, DemoMeter.sleep(limit).then(() => { timeout.hit = true; })]);
      } else {
        const done = await DemoMeter.waitFor(() => document.body.dataset.playing !== "1" && performance.now() - t0 > 20, limit, 10);
        timeout.hit = !done;
      }
      r.ms = Math.round(performance.now() - t0);
      if (timeout.hit) r.fails.push("timeout: play() did not end in " + limit + " ms");
      await DemoMeter.ready();
      await DemoMeter.sleep(40);
      const live = window.demo.state();
      if (!it.has_choice && !timeout.hit && !DemoMeter.same(live, it.expected)) {
        r.fails.push("play: the state after playing differs from the final state in " + DemoMeter.diffKeys(live, it.expected).join(", "));
      }
    } catch (e) {
      r.fails.push("js: " + (e && e.message ? e.message : e));
    }
    return r;
  }

  static async play(job) {
    const results = [];
    for (const it of job.steps) results.push(await DemoMeter.playOne(it));
    return results;
  }

  static script(job) {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    const fn = new AsyncFunction("H", "J", job.code);
    return fn(DemoMeter, job);
  }

  static emit(out) {
    out.vw = innerWidth;
    out.vh = innerHeight;
    const own = window.demo && Array.isArray(window.demo.errors) ? window.demo.errors.map(String) : [];
    out.errors = (window.__errs || []).concat(own);
    const pre = document.createElement("pre");
    pre.id = "__out";
    pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
    if (window.parent !== window) window.parent.postMessage({ out: pre.textContent }, "*");
  }

  static async main() {
    const job = window.__JOB || {};
    const out = { mode: job.mode, vw: 0, vh: 0, results: [], fatal: null, errors: [], reduced: false };
    try {
      out.reduced = await DemoMeter.boot(job);
      if (job.mode === "probe") out.results = DemoMeter.probe();
      else if (job.mode === "points") {
        out.results = await DemoMeter.points(job);
        out.bar_heights = Array.from(new Set(out.results.map((r) => r.bar_h).filter((h) => h !== null)));
      } else if (job.mode === "play") out.results = await DemoMeter.play(job);
      else if (job.mode === "script") out.results = await DemoMeter.script(job);
      else throw new Error("unknown job mode " + job.mode);
    } catch (e) {
      out.fatal = String(e && e.message ? e.message : e);
    }
    DemoMeter.emit(out);
  }
}

DemoMeter.main();
