class Scenarios {
  static press(key, target) {
    const el = target || document.activeElement || document.body;
    el.dispatchEvent(new KeyboardEvent("keydown", { key, code: key, bubbles: true, cancelable: true }));
  }

  static async settle(H, ms = 60) {
    await H.sleep(ms);
    await H.ready();
  }

  static finished(H, promise, limit = 40000) {
    return Promise.race([promise.then(() => true), H.sleep(limit).then(() => false)]);
  }

  static stageText() {
    return document.querySelector("#demo-stage").innerText + "|" + document.querySelector("#demo-bar").innerText;
  }

  static ringGap(H) {
    const st = window.demo.state();
    const ring = H.$("#demo-ring");
    const target = H.resolve(st.ring.target);
    if (!ring || !target || !H.isVisible(ring)) return null;
    const a = ring.getBoundingClientRect();
    const b = target.getBoundingClientRect();
    return Math.max(Math.abs(a.left - b.left), Math.abs(a.top - b.top), Math.abs(a.right - b.right), Math.abs(a.bottom - b.bottom));
  }

  static async midClick(H, J) {
    const d = window.demo;
    d.go(J.step);
    await H.ready();
    const finalState = d.state();
    d.go(J.step, 0);
    await H.ready();
    const done = d.play();
    await H.sleep(J.wait_ms);
    const mid = d.state();
    H.findButton("next").click();
    await Scenarios.settle(H, 50);
    return { finalState, mid, after: d.state(), played: await Scenarios.finished(H, done) };
  }

  static async back(H, J) {
    const d = window.demo;
    d.go(J.previous);
    await H.ready();
    const ref = d.state();
    d.go(J.step);
    await H.ready();
    H.findButton("back").click();
    await H.sleep(30);
    return { ref, after: d.state(), readyNow: document.body.dataset.ready === "1" };
  }

  static async repeat(H, J) {
    const d = window.demo;
    d.go(J.step);
    await H.ready();
    const ref = d.state();
    H.findButton("repeat").click();
    await H.sleep(30);
    const during = d.state();
    const ended = await H.waitFor(() => document.body.dataset.ready === "1" && d.state().beat === ref.beat, 40000, 20);
    return { ref, during, ended, after: d.state() };
  }

  static async timeStep(H, J) {
    const d = window.demo;
    d.go(J.step, 0);
    await H.ready();
    const t0 = performance.now();
    await d.play();
    const ms = Math.round(performance.now() - t0);
    await H.ready();
    d.go(J.step);
    await H.ready();
    return { ms, state: d.state(), text: Scenarios.stageText() };
  }

  static async speeds(H, J) {
    H.findButton("next").focus();
    const out = {};
    Scenarios.press("-");
    await H.sleep(30);
    out.slow = await Scenarios.timeStep(H, J);
    Scenarios.press("+");
    Scenarios.press("+");
    await H.sleep(30);
    out.fast = await Scenarios.timeStep(H, J);
    Scenarios.press("-");
    await H.sleep(30);
    out.normal = await Scenarios.timeStep(H, J);
    return out;
  }

  static async keysOutside(H, J) {
    const d = window.demo;
    d.go(J.first);
    await H.ready();
    const input = document.createElement("input");
    input.id = "outside-input";
    document.body.appendChild(input);
    input.focus();
    ["ArrowRight", " ", "Home", "-", "+"].forEach((k) => Scenarios.press(k, input));
    await Scenarios.settle(H, 100);
    return { step: d.state().step };
  }

  static async keysInside(H, J) {
    const d = window.demo;
    d.go(J.first);
    await H.ready();
    const next = H.findButton("next");
    next.focus();
    const out = { start: d.state().step };
    Scenarios.press("ArrowRight", next);
    await Scenarios.settle(H, 100);
    out.afterRight = d.state().step;
    Scenarios.press("ArrowLeft", H.findButton("next"));
    await Scenarios.settle(H, 100);
    out.afterLeft = d.state().step;
    Scenarios.press("ArrowRight", H.findButton("next"));
    await Scenarios.settle(H, 100);
    document.activeElement.blur();
    Scenarios.press(" ", document.body);
    await Scenarios.settle(H, 100);
    out.afterSpace = d.state().step;
    Scenarios.press("Home", H.findButton("next"));
    await Scenarios.settle(H, 100);
    out.afterHome = d.state().step;
    return out;
  }

  static async optionKey(H, J) {
    const d = window.demo;
    d.go(J.step, 0, J.choices);
    await H.ready();
    document.activeElement.blur();
    d.play();
    const open = await H.waitFor(() => d.state().choice.open, 40000, 20);
    const nextButton = H.findButton("next");
    const out = { open, nextDisabled: nextButton ? nextButton.disabled : null, pulse: H.$("#demo-ring").hasAttribute("data-pulse"), focusOpen: String(document.activeElement.className) };
    Scenarios.press(J.key, document.activeElement);
    out.picked = await H.waitFor(() => d.state().choice.picked === J.option, 40000, 20);
    await H.ready();
    out.focusAfter = document.activeElement.id;
    return out;
  }

  static async ringEntry(H, J) {
    const d = window.demo;
    d.go(J.from);
    await H.ready();
    const ring = H.$("#demo-ring");
    H.findButton("next").click();
    await H.sleep(5);
    const out = { hiddenAtEntry: !H.isVisible(ring), firstVisibleGap: null };
    const stop = { value: false };
    H.waitFor(() => document.body.dataset.ready === "1", 40000, 20).then(() => { stop.value = true; });
    while (!stop.value && out.firstVisibleGap === null) {
      await H.sleep(10);
      if (H.isVisible(ring)) {
        out.firstVisibleGap = Scenarios.ringGap(H);
        out.transitionsAtFirstVisible = Scenarios.transitions(ring).length;
      }
    }
    await H.ready();
    out.step = d.state().step;
    out.endGap = Scenarios.ringGap(H);
    return out;
  }

  static async ringSlide(H, J) {
    const d = window.demo;
    d.go(J.step, 0);
    await H.ready();
    const ring = H.$("#demo-ring");
    const seen = new Set();
    const stop = { value: false, polls: 0 };
    d.play().then(() => { stop.value = true; });
    while (!stop.value && stop.polls < 2000) {
      stop.polls += 1;
      await H.sleep(10);
      Scenarios.transitions(ring).forEach((p) => seen.add(p));
    }
    return { properties: Array.from(seen).sort() };
  }

  static transitions(ring) {
    return ring.getAnimations().filter((a) => a.transitionProperty).map((a) => a.transitionProperty);
  }

  static async batch(H, J) {
    const out = {};
    for (const item of J.items) {
      try {
        out[item.name] = await Scenarios[item.name](H, Object.assign({}, J, item.args));
      } catch (e) {
        out[item.name] = { error: String(e && e.message ? e.message : e) };
      }
    }
    return out;
  }

  static async pulse(H, J) {
    const d = window.demo;
    const out = {};
    d.go(J.choice_step, 0);
    await H.ready();
    d.play();
    await H.waitFor(() => d.state().choice.open, 40000, 20);
    const ring = H.$("#demo-ring");
    out.choice = { attr: ring.hasAttribute("data-pulse"), state: d.state().ring.pulse, open: d.state().choice.open, animation: getComputedStyle(ring).animationName, border: parseFloat(getComputedStyle(ring).borderTopWidth) };
    d.go(J.plain_step);
    await H.ready();
    out.plain = { attr: ring.hasAttribute("data-pulse"), state: d.state().ring.pulse };
    return out;
  }

  static async finals(H, J) {
    const d = window.demo;
    const out = { steps: {}, copies: 0 };
    for (const step of J.steps) {
      d.go(step);
      await H.ready();
      out.steps[step] = { state: d.state(), text: Scenarios.stageText() };
      const beats = Array.from({ length: d.state().beat + 1 }, (_, k) => k);
      for (const k of beats) {
        d.go(step, k);
        await H.ready();
        out.copies += document.querySelectorAll(".demo-copy").length;
      }
    }
    return out;
  }

  static async playCopies(H, J) {
    const d = window.demo;
    const out = { most: 0, byStep: {} };
    for (const step of J.steps) {
      d.go(step, 0);
      await H.ready();
      const flag = { done: false, polls: 0, most: 0 };
      d.play().then(() => { flag.done = true; });
      while (!flag.done && flag.polls < 3000) {
        flag.polls += 1;
        await H.sleep(20);
        flag.most = Math.max(flag.most, document.querySelectorAll(".demo-copy").length);
      }
      out.byStep[step] = flag.most;
      out.most = Math.max(out.most, flag.most);
    }
    return out;
  }

  static async listToggle(H, J) {
    const d = window.demo;
    d.go(J.step);
    await H.ready();
    const list = H.$("#demo-list");
    const stage = H.$("#demo-stage");
    const out = { listVisible: H.isVisible(list), stageBefore: Math.round(stage.getBoundingClientRect().width), gapBefore: Scenarios.ringGap(H) };
    const bar = H.$("#demo-bar");
    const labels = J.labels;
    const toggle = bar.querySelector('[data-action="toggle-list"], #demo-toggle')
      || H.$$("button", bar).find((b) => [labels.show_list, labels.hide_list].some((t) => t && b.textContent.trim().indexOf(t) === 0));
    out.hasToggle = Boolean(toggle);
    if (toggle) toggle.click();
    await H.sleep(500);
    await H.ready();
    out.listVisibleAfter = H.isVisible(list);
    out.stageAfter = Math.round(stage.getBoundingClientRect().width);
    out.gapAfter = Scenarios.ringGap(H);
    return out;
  }

  static async focusChoice(H, J) {
    const d = window.demo;
    d.go(J.previous);
    await H.ready();
    H.findButton("next").focus();
    H.findButton("next").click();
    const open = await H.waitFor(() => d.state().choice.open, 40000, 20);
    await H.sleep(30);
    const out = { open, step: d.state().step, focusOpen: String(document.activeElement.className) };
    Scenarios.press(J.key, document.activeElement);
    out.picked = await H.waitFor(() => d.state().choice.picked === J.option, 40000, 20);
    await H.ready();
    await H.sleep(30);
    out.focusAfter = document.activeElement.id;
    return out;
  }

  static toggleButton(H, J) {
    const bar = H.$("#demo-bar");
    const labels = J.labels;
    return bar.querySelector('[data-action="toggle-list"], #demo-toggle')
      || H.$$("button", bar).find((b) => [labels.show_list, labels.hide_list].some((t) => t && b.textContent.trim().indexOf(t) === 0));
  }

  static liveAnimations() {
    return document.getAnimations().filter((a) => a.animationName !== "demo-pulse").map((a) => a.animationName || a.transitionProperty || "other");
  }

  static async staticAnimations(H, J) {
    const d = window.demo;
    const out = {};
    d.go(J.step);
    await Scenarios.settle(H, 30);
    out.afterGo = Scenarios.liveAnimations();
    H.findButton("back").click();
    await Scenarios.settle(H, 30);
    out.afterBack = Scenarios.liveAnimations();
    d.go(J.step, 0);
    await H.ready();
    const stop = { value: false, most: 0, polls: 0 };
    d.play().then(() => { stop.value = true; });
    while (!stop.value && stop.polls < 2000) {
      stop.polls += 1;
      await H.sleep(25);
      stop.most = Math.max(stop.most, Scenarios.liveAnimations().length);
    }
    out.during = stop.most;
    d.go(J.step, 0);
    await H.ready();
    d.play();
    await H.sleep(100);
    d.finish();
    await Scenarios.settle(H, 30);
    out.afterFinish = Scenarios.liveAnimations();
    const toggle = Scenarios.toggleButton(H, J);
    if (toggle) toggle.click();
    await Scenarios.settle(H, 30);
    out.afterList = Scenarios.liveAnimations();
    if (toggle) toggle.click();
    await Scenarios.settle(H, 30);
    d.go(J.step, 0);
    await H.ready();
    await d.play();
    await Scenarios.settle(H, 30);
    out.afterPlay = Scenarios.liveAnimations();
    return out;
  }

  static async secondary(H, J) {
    const d = window.demo;
    const out = {};
    for (const key of ["split", "screen"]) {
      d.go(J[key]);
      await H.ready();
      const screen = H.$$("#demo-stage [data-screen]").find((e) => H.isVisible(e));
      const probe = document.createElement("div");
      probe.setAttribute("data-secondary", "");
      probe.textContent = "side";
      screen.appendChild(probe);
      out[key] = getComputedStyle(probe).display;
      probe.remove();
    }
    return out;
  }

  static async ringStyle(H, J) {
    const d = window.demo;
    const ring = H.$("#demo-ring");
    const out = { solid: 0, backgrounds: [] };
    for (const step of J.steps) {
      d.go(step);
      await H.ready();
      if (ring.hasAttribute("data-solid")) out.solid += 1;
      if (H.isVisible(ring)) out.backgrounds.push(getComputedStyle(ring).backgroundColor);
    }
    return out;
  }

  static pathNumbers(path) {
    return (path.getAttribute("d").match(/-?\d*\.?\d+/g) || []).map(Number);
  }

  static async links(H, J) {
    const d = window.demo;
    d.go(J.step);
    await H.ready();
    const links = d.state().links;
    const paths = H.$$("#demo-links path");
    const origin = H.$("#demo-links").getBoundingClientRect();
    const screen = H.$$("#demo-stage [data-screen]").find((e) => H.isVisible(e));
    const out = { expected: links.length, count: paths.length, cubics: [], monotone: [], matched: [], gap: Math.round(H.$("#demo-memory").getBoundingClientRect().left - screen.getBoundingClientRect().right) };
    paths.forEach((p) => {
      const n = Scenarios.pathNumbers(p);
      out.cubics.push((p.getAttribute("d").match(/C/gi) || []).length);
      out.monotone.push(n.length === 8 && n[0] <= n[2] && n[2] <= n[4] && n[4] <= n[6]);
      out.matched.push(links.some((l) => {
        const a = H.resolve(l[0]).getBoundingClientRect();
        const b = H.resolve(l[1]).getBoundingClientRect();
        return Math.abs(n[0] - (a.right - origin.left)) < 3 && Math.abs(n[6] - (b.left - origin.left)) < 3;
      }));
    });
    return out;
  }

  static async agentLine(H, J) {
    const d = window.demo;
    const out = {};
    for (const step of J.steps) {
      d.go(step);
      await H.ready();
      const st = d.state();
      const screen = H.$$("#demo-stage [data-screen]").find((e) => H.isVisible(e));
      if (!screen || st.layout === "memory") continue;
      const agent = H.$("#demo-agent").getBoundingClientRect();
      const kind = st.agent ? "full" : "empty";
      if (out[kind]) continue;
      out[kind] = { step, below: Math.round(agent.top - screen.getBoundingClientRect().bottom), height: Math.round(agent.height), emptyAttr: H.$("#demo-agent").hasAttribute("data-empty"), background: getComputedStyle(H.$("#demo-agent")).backgroundColor };
    }
    return out;
  }

  static async narrowHash(H, J) {
    const d = window.demo;
    const out = {};
    d.go(J.first);
    await H.ready();
    location.hash = "#step=" + J.second;
    await H.sleep(400);
    await H.ready();
    out.hash = Scenarios.inWindow(H);
    out.hashStep = d.state().step;
    d.go(J.third, J.beat);
    await H.sleep(400);
    await H.ready();
    out.go = Scenarios.inWindow(H);
    return out;
  }

  static inWindow(H) {
    const scene = H.$$("#demo-stage [data-screen], #demo-terminal").find((e) => H.isVisible(e));
    const ring = H.$("#demo-ring");
    const s = scene ? scene.getBoundingClientRect() : null;
    const r = H.isVisible(ring) ? ring.getBoundingClientRect() : null;
    return { sceneInside: Boolean(s) && s.top >= -1 && s.top < innerHeight, ringInside: r === null || (r.top >= 0 && r.bottom <= innerHeight) };
  }

  static async narrowEntry(H, J) {
    const d = window.demo;
    d.go(J.from);
    await H.ready();
    H.findButton("next").click();
    await H.sleep(400);
    await H.ready();
    const scene = H.$$("#demo-stage [data-screen], #demo-terminal").find((e) => H.isVisible(e));
    const r = scene ? scene.getBoundingClientRect() : null;
    return { step: d.state().step, sceneTop: r ? Math.round(r.top) : null, vh: innerHeight, scrollY: Math.round(scrollY), docWidth: document.documentElement.scrollWidth, vw: innerWidth };
  }
}
