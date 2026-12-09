class D {
  static h(tag, props, ...kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => {
      if (v == null || v === false) return;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else e.setAttribute(k, v === true ? "" : v);
    });
    kids.flat().forEach((c) => {
      if (c == null || c === false) return;
      e.append(c.nodeType ? c : document.createTextNode(c));
    });
    return e;
  }

  static esc(s) {
    return window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/"/g, '\\"');
  }

  static visible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  static reduced() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  static narrow() {
    return window.innerWidth < 900;
  }

  static sortKeys(v) {
    if (Array.isArray(v)) return v.map((x) => D.sortKeys(x));
    if (v && typeof v === "object") {
      return Object.fromEntries(Object.keys(v).sort().map((k) => [k, D.sortKeys(v[k])]));
    }
    return v;
  }
}

class Model {
  constructor(script, durations) {
    this.S = script;
    this.D = durations;
    this.steps = {};
    this.screens = {};
    script.steps.forEach((s, i) => {
      this.steps[s.id] = s;
      s._i = i;
    });
    (script.screens || []).forEach((s) => {
      this.screens[s.id] = s;
    });
  }

  static lineId(x) {
    return String(x).replace(/^memory\./, "");
  }

  arrNext(s) {
    const n = this.S.steps[s._i + 1];
    return n ? n.id : null;
  }

  defaultOpt(step) {
    return step.choice.options.find((o) => o.default) || step.choice.options[0];
  }

  optOf(step, id) {
    return step.choice.options.find((o) => o.id === id) || null;
  }

  nextId(step, optId) {
    if (step.end) return null;
    const o = step.choice && optId ? this.optOf(step, optId) : null;
    if (o && o.goto) return o.goto;
    return step.next || this.arrNext(step);
  }

  pickOf(step, choices, strict) {
    if (!step.choice) return null;
    const c = choices && choices[step.id];
    if (c && this.optOf(step, c)) return c;
    return strict ? null : this.defaultOpt(step).id;
  }

  walkPath(id, choices, out) {
    const s = this.steps[id];
    if (!s || out.length > 500) return;
    out.push(id);
    const n = this.nextId(s, this.pickOf(s, choices, false));
    if (n) this.walkPath(n, choices, out);
  }

  pathFor(choices) {
    const out = [];
    this.walkPath(this.S.steps[0].id, choices, out);
    return out;
  }

  contPaths(s, optId, picks, acc, res) {
    const n = this.nextId(s, optId);
    if (!n || !this.steps[n] || acc.length > 200) res.push({ ids: acc, picks });
    else this.walkPaths(n, picks, acc, res);
  }

  walkPaths(id, picks, acc0, res) {
    if (res.length >= 64) return;
    const s = this.steps[id];
    const acc = acc0.concat(id);
    if (!s.choice) {
      this.contPaths(s, null, picks, acc, res);
      return;
    }
    const d = this.defaultOpt(s);
    [d, ...s.choice.options.filter((o) => o !== d)].forEach((o) => {
      this.contPaths(s, o.id, { ...picks, [s.id]: o.id }, acc, res);
    });
  }

  enumeratePaths() {
    const res = [];
    this.walkPaths(this.S.steps[0].id, {}, [], res);
    return res;
  }

  resolve(stepId, choices) {
    const path = this.pathFor(choices);
    const at = path.indexOf(stepId);
    if (at >= 0) return { path: path.slice(0, at + 1), choices };
    const found = this.enumeratePaths().find((p) => p.ids.includes(stepId));
    if (!found) return { path: [this.S.steps[0].id], choices };
    return { path: found.ids.slice(0, found.ids.indexOf(stepId) + 1), choices: { ...choices, ...found.picks } };
  }

  static mk(m, idx, type, extra) {
    return { type, mi: idx, m, ...(extra || {}) };
  }

  momentBeats(m, idx) {
    switch (m.type) {
      case "collect":
        return [
          ...(m.agent ? [Model.mk(m, idx, "agent")] : []),
          ...["select", "fly", "land", "stamp", "settle"].map((t) => Model.mk(m, idx, t))
        ];
      case "decide":
        return [
          ...(m.evidence || []).flatMap((e) => [Model.mk(m, idx, "evidence", { e }), Model.mk(m, idx, "link", { e })]),
          Model.mk(m, idx, "label"),
          Model.mk(m, idx, "why")
        ];
      case "classify":
        return [
          Model.mk(m, idx, "open"),
          ...m.options.map((o) => Model.mk(m, idx, "option", { o })),
          Model.mk(m, idx, "choose"),
          Model.mk(m, idx, "close"),
          Model.mk(m, idx, "label")
        ];
      default:
        return [Model.mk(m, idx, m.type)];
    }
  }

  beatsOf(step, pick) {
    const own = (step.moments || []).flatMap((m, i) => this.momentBeats(m, i));
    const o = pick ? this.optOf(step, pick) : null;
    const extra = ((o && o.moments) || []).flatMap((m, i) => this.momentBeats(m, 100 + i));
    return [...own, ...extra];
  }

  beatMs(b) {
    return this.D.beats_ms[b.type] || 0;
  }

  ringOf(b) {
    const m = b.m;
    switch (b.type) {
      case "focus": return m.target;
      case "select": case "fly": return m.from;
      case "land": case "stamp": case "settle": return "memory." + Model.lineId(m.line.id);
      case "evidence": case "link": return b.e;
      case "label": case "why": return "memory." + Model.lineId(m.type === "decide" ? m.target : m.item);
      case "open": case "close": return "memory." + Model.lineId(m.item);
      case "option": return "modal." + b.o.id;
      case "choose": return "modal." + m.chosen;
      default: return undefined;
    }
  }

  static emptyState() {
    return {
      scene: null, layout: null, ring: { target: null, pulse: false }, agent: "",
      terminal: [], memory: [], shown: [], hidden: [], marks: {}, texts: {}, links: []
    };
  }

  static memLine(memory, id) {
    return memory.find((l) => l.id === id) || null;
  }

  static addOnce(list, v) {
    if (!list.includes(v)) list.push(v);
  }

  static dropOne(list, v) {
    const i = list.indexOf(v);
    if (i >= 0) list.splice(i, 1);
  }

  static ringAt(target) {
    return { target, pulse: false };
  }

  firstRing(step) {
    for (const b of this.beatsOf(step, null)) {
      const r = this.ringOf(b);
      if (r !== undefined) return r;
    }
    return step.choice ? "choice" : undefined;
  }

  enterStep(st, step) {
    const prev = { scene: st.scene, layout: st.layout, ring: st.ring.target };
    st.scene = step.layout === "memory" ? null : (step.scene || null);
    st.layout = step.layout;
    st.agent = "";
    st.links = [];
    const keep = prev.ring && prev.scene === st.scene && prev.layout === st.layout && this.firstRing(step) === prev.ring;
    st.ring = Model.ringAt(keep ? prev.ring : null);
  }

  applyBeat(st, b) {
    const m = b.m;
    const id = m.line ? Model.lineId(m.line.id) : null;
    switch (b.type) {
      case "agent": st.agent = m.type === "collect" ? m.agent : m.text; break;
      case "terminal":
        st.terminal.push({ id: m.line.id, kind: m.line.kind, text: m.line.text, ...(m.line.counter == null ? {} : { counter: m.line.counter }) });
        break;
      case "focus": st.ring = Model.ringAt(m.target); break;
      case "show": Model.addOnce(st.shown, m.target); Model.dropOne(st.hidden, m.target); break;
      case "hide": Model.addOnce(st.hidden, m.target); Model.dropOne(st.shown, m.target); break;
      case "mark":
        st.marks[m.target] = st.marks[m.target] || [];
        Model.addOnce(st.marks[m.target], m.state);
        break;
      case "text": st.texts[m.target] = m.text; break;
      case "select": case "fly": st.ring = Model.ringAt(m.from); break;
      case "land":
        st.memory = st.memory.filter((l) => l.id !== m.line.id);
        st.memory.push({ id: m.line.id, text: m.line.text, origin: null, label: null, why: null, reason: null });
        st.ring = Model.ringAt("memory." + id);
        break;
      case "stamp": {
        const ln = Model.memLine(st.memory, m.line.id);
        const sc = this.screens[String(m.from).split(".")[0]];
        if (ln) ln.origin = m.line.origin || (sc && sc.short) || "";
        st.ring = Model.ringAt("memory." + id);
        break;
      }
      case "settle": st.ring = Model.ringAt("memory." + id); break;
      case "evidence": st.ring = Model.ringAt(b.e); break;
      case "link":
        st.ring = Model.ringAt(b.e);
        st.links.push([b.e, "memory." + Model.lineId(m.target)]);
        break;
      case "label": this.applyLabel(st, m); break;
      case "why": {
        const ln = Model.memLine(st.memory, Model.lineId(m.target));
        if (ln) ln.why = m.why;
        st.ring = Model.ringAt("memory." + Model.lineId(m.target));
        break;
      }
      case "open": case "close": st.ring = Model.ringAt("memory." + Model.lineId(m.item)); break;
      case "option": st.ring = Model.ringAt("modal." + b.o.id); break;
      case "choose": st.ring = Model.ringAt("modal." + m.chosen); break;
      default: break;
    }
  }

  applyLabel(st, m) {
    if (m.type === "decide") {
      const ln = Model.memLine(st.memory, Model.lineId(m.target));
      if (ln) ln.label = { kind: m.label.kind, text: m.label.text };
      st.ring = Model.ringAt("memory." + Model.lineId(m.target));
      return;
    }
    const ln = Model.memLine(st.memory, Model.lineId(m.item));
    const chosen = m.options.find((o) => o.id === m.chosen);
    if (ln) {
      ln.label = { kind: "class", text: m.label_text || (chosen && chosen.label) || "" };
      ln.reason = m.reason;
    }
    st.ring = Model.ringAt("memory." + Model.lineId(m.item));
  }

  compute(stepId, K, choicesIn) {
    const { path, choices } = this.resolve(stepId, choicesIn || {});
    const st = Model.emptyState();
    path.slice(0, -1).forEach((id) => {
      const ps = this.steps[id];
      this.enterStep(st, ps);
      this.beatsOf(ps, this.pickOf(ps, choices, false)).forEach((b) => this.applyBeat(st, b));
    });
    const cur = this.steps[stepId];
    const pick = this.pickOf(cur, choices, true);
    const nM = this.beatsOf(cur, null).length;
    const beats = this.beatsOf(cur, pick);
    const total = beats.length;
    const k = K == null ? total : Math.max(0, Math.min(total, Number(K)));
    this.enterStep(st, cur);
    beats.slice(0, Math.min(k, nM)).forEach((b) => this.applyBeat(st, b));
    const choice = { open: false, picked: null };
    if (cur.choice && k >= nM) {
      if (pick) {
        choice.picked = pick;
        st.ring = Model.ringAt("choice");
      } else {
        choice.open = true;
        st.ring = { target: "choice", pulse: true };
      }
    }
    beats.slice(nM, k).forEach((b) => this.applyBeat(st, b));
    const c = {
      agent: st.scene === "terminal" ? "" : st.agent,
      beat: k,
      choice,
      hidden: st.hidden.slice(),
      layout: st.layout,
      links: st.links.map((l) => l.slice()),
      marks: st.marks,
      memory: st.memory,
      path: path.slice(),
      ring: st.ring,
      scene: st.scene,
      seen: path.slice(0, -1),
      shown: st.shown.slice(),
      step: stepId,
      terminal: st.terminal.slice(-12),
      texts: st.texts,
      try: { available: !!cur.try && k >= total, open: false }
    };
    return { c, beat: k > 0 ? beats[k - 1] : null, nM, total, beats, choices, path };
  }
}

class Engine {
  static read(id) {
    return JSON.parse(document.getElementById(id).textContent);
  }

  static load(api) {
    try {
      return { S: Engine.read("demo-script"), LABELS: Engine.read("demo-labels"), DUR: Engine.read("demo-durations") };
    } catch (e) {
      api.errors.push("load: " + e.message);
      return null;
    }
  }

  constructor(data, api) {
    this.model = new Model(data.S, data.DUR);
    this.S = data.S;
    this.LABELS = data.LABELS;
    this.DUR = data.DUR;
    this.root = document.querySelector("#demo");
    this.bodyEl = document.body;
    this.stage = document.querySelector("#demo-stage");
    this.barEl = document.querySelector("#demo-bar");
    this.listEl = document.querySelector("#demo-list");
    this.termEl = document.querySelector("#demo-terminal");
    this.termBody = this.termEl.querySelector(".demo-term-body");
    this.memEl = document.querySelector("#demo-memory");
    this.memLines = this.memEl.querySelector(".demo-mem-lines");
    this.ringEl = document.querySelector("#demo-ring");
    this.linksEl = document.querySelector("#demo-links");
    this.modalEl = document.querySelector("#demo-modal");
    this.agentEl = document.querySelector("#demo-agent");
    this.agentText = this.agentEl.querySelector(".demo-agent-text");
    this.choiceWrap = document.querySelector(".demo-choice-wrap");
    this.choiceEl = document.querySelector("#demo-choice");
    this.choiceLabel = this.choiceWrap.querySelector(".demo-choice-label");
    this.changeBtn = this.choiceWrap.querySelector(".demo-change");
    this.errors = api.errors;
    this.B = {};
    this.cur = { id: this.S.steps[0].id, K: null };
    this.choices = {};
    this.tryOpen = false;
    this.playing = false;
    this.token = 0;
    this.timer = null;
    this.timers = [];
    this.resolveRun = null;
    this.speed = this.DUR.speeds[this.DUR.default_speed] || 1;
    this.prev = null;
    this.ringShown = false;
    this.choiceStep = null;
    this.listKey = null;
    this.last = null;
    this.agentShown = "";
    this.copy = null;
    this.wide = false;
    this.targets = {};
    document.querySelectorAll(".demo-screen[data-screen]").forEach((sec) => {
      const id = sec.getAttribute("data-screen");
      sec.querySelectorAll("[data-target]").forEach((el) => {
        this.targets[id + "." + el.getAttribute("data-target")] = el;
        el._orig = el.innerHTML;
      });
    });
    this.readSpeed();
  }

  L(key, fallback) {
    return this.LABELS[key] != null ? this.LABELS[key] : (fallback != null ? fallback : key);
  }

  readSpeed() {
    try {
      const saved = parseFloat(window.localStorage.getItem("demo-speed"));
      if (Object.values(this.DUR.speeds).includes(saved)) this.speed = saved;
    } catch (e) {
      this.speed = this.DUR.speeds[this.DUR.default_speed] || 1;
    }
  }

  ms(x) {
    return Math.round(x / this.speed);
  }

  setDurations() {
    Object.entries(this.DUR.beats_ms).forEach(([k, v]) => this.root.style.setProperty("--d-" + k, this.ms(v) + "ms"));
    this.root.style.setProperty("--d-fly-switch", this.ms(this.DUR.fly_switch_ms || 150) + "ms");
  }

  resolveEl(t) {
    if (!t) return null;
    if (t === "choice") return this.choiceEl;
    const i = t.indexOf(".");
    if (i < 0) return null;
    const sc = t.slice(0, i);
    const nm = t.slice(i + 1);
    const sel = '[data-line-id="' + D.esc(nm) + '"]';
    if (sc === "memory") return this.memLines.querySelector(sel);
    if (sc === "terminal") return this.termBody.querySelector(sel);
    if (sc === "modal") return this.modalEl.querySelector('[data-option="' + D.esc(nm) + '"]');
    return this.targets[t] || null;
  }

  placeOf(step) {
    if (step.layout === "memory") return this.L("place_memory", this.L("memory"));
    if (step.scene === "terminal") return this.L("place_terminal", "Terminal");
    const sc = this.model.screens[step.scene];
    return sc ? sc.place : "";
  }

  buildBar() {
    const { B } = this;
    B.list = D.h("button", { type: "button", class: "demo-btn demo-btn-list", id: "demo-toggle-list", "data-action": "toggle-list", "aria-controls": "demo-list" });
    B.back = D.h("button", { type: "button", class: "demo-btn", id: "demo-back", "data-action": "back", text: this.L("back") });
    B.next = D.h("button", { type: "button", class: "demo-btn demo-btn-primary", id: "demo-next", "data-action": "next", text: this.L("next") });
    B.repeat = D.h("button", { type: "button", class: "demo-btn", id: "demo-repeat", "data-action": "repeat", text: this.L("repeat") });
    B.restart = D.h("button", { type: "button", class: "demo-btn", id: "demo-restart", "data-action": "restart", text: this.L("restart") });
    B.try = D.h("div", { class: "demo-try", id: "demo-try", hidden: true });
    B.speed = D.h("div", { class: "demo-speed", id: "demo-speed", role: "group", "aria-label": this.L("speed") });
    Object.entries(this.DUR.speeds).forEach(([k, v]) => {
      const b = D.h("button", { type: "button", class: "demo-btn demo-btn-small", "data-action": "speed-" + k, "data-speed": String(v), text: this.L(k), title: this.L(k) });
      b.addEventListener("click", () => this.setSpeed(v));
      B.speed.append(b);
    });
    B.count = D.h("span", { class: "demo-count", id: "demo-count" });
    B.place = D.h("span", { class: "demo-place" });
    B.narr = D.h("span", { class: "demo-narr-text" });
    B.narrBox = D.h("div", { class: "demo-narr", id: "demo-narration", "aria-live": "polite" }, B.place, B.narr);
    B.note = D.h("div", { class: "demo-note", id: "demo-note" });
    this.barEl.replaceChildren(
      D.h("div", { class: "demo-row demo-row-buttons" }, B.list, B.back, B.next, B.repeat, B.restart, B.try, B.speed, B.count),
      B.narrBox, B.note
    );
    B.list.addEventListener("click", () => this.setList(this.bodyEl.getAttribute("data-list") !== "open"));
    B.back.addEventListener("click", () => this.back());
    B.next.addEventListener("click", () => this.next());
    B.repeat.addEventListener("click", () => this.repeat());
    B.restart.addEventListener("click", () => this.restart());
    this.memEl.querySelector(".demo-mem-title").textContent = this.L("memory");
    this.memEl.querySelector(".demo-mem-json summary").textContent = this.L("memory_json");
    const json = this.memEl.querySelector(".demo-mem-json");
    json.addEventListener("toggle", () => {
      json.querySelector("pre").hidden = !json.open;
    });
    this.changeBtn.textContent = this.L("change_choice");
    this.changeBtn.addEventListener("click", () => this.reopenChoice());
    this.listEl.setAttribute("aria-label", this.L("steps"));
    this.refreshSpeed();
  }

  refreshSpeed() {
    Array.from(this.B.speed.children).forEach((b) => {
      b.setAttribute("aria-pressed", String(Number(b.getAttribute("data-speed")) === this.speed));
    });
  }

  setSpeed(v) {
    this.speed = v;
    try {
      window.localStorage.setItem("demo-speed", String(v));
    } catch (e) {
      this.speed = v;
    }
    this.setDurations();
    this.refreshSpeed();
  }

  stepSpeed(d) {
    const vals = Object.values(this.DUR.speeds).sort((a, b) => a - b);
    this.setSpeed(vals[Math.max(0, Math.min(vals.length - 1, vals.indexOf(this.speed) + d))]);
  }

  setList(open) {
    this.bodyEl.setAttribute("data-list", open ? "open" : "closed");
    this.B.list.textContent = this.L(open ? "hide_list" : "show_list");
    this.B.list.setAttribute("aria-expanded", String(open));
  }

  renderBar(info) {
    const { B, model } = this;
    const c = info.c;
    const step = model.steps[c.step];
    const pending = c.choice.open;
    const full = model.pathFor(this.choices);
    const idx = full.indexOf(c.step);
    B.place.textContent = pending ? this.L("your_turn") : this.placeOf(step);
    B.place.setAttribute("data-kind", pending ? "turn" : "place");
    B.narr.textContent = pending ? step.choice.prompt : step.narration;
    this.barEl.setAttribute("data-turn", pending ? "1" : "0");
    B.note.textContent = step.note;
    B.count.textContent = this.L("step_of").replace("{n}", String(idx + 1)).replace("{total}", String(full.length));
    B.back.disabled = idx <= 0;
    const last = model.nextId(step, model.pickOf(step, this.choices, false)) == null;
    B.next.disabled = pending || (last && !this.playing);
    B.next.textContent = pending ? this.L("choose_below") : this.L("next");
    const tryOn = c.try.available && !this.tryOpen && !this.playing;
    B.try.hidden = !tryOn;
    if (tryOn && B.try.getAttribute("data-step") !== c.step) {
      const btn = D.h("button", { type: "button", class: "demo-link", text: step.try.text });
      btn.addEventListener("click", () => this.openTry());
      B.try.replaceChildren(D.h("span", { text: this.L("try") + " " }), btn);
      B.try.setAttribute("data-step", c.step);
    }
  }

  refresh() {
    if (this.last) this.renderBar(this.last);
  }

  tryEl() {
    const st = this.model.steps[this.cur.id];
    return st && st.try ? this.targets[st.try.target] || null : null;
  }

  static isOpen(el) {
    return el.tagName === "DETAILS" ? el.open : el.hasAttribute("data-open");
  }

  static setOpen(el, v) {
    if (el.tagName === "DETAILS") el.open = v;
    else if (v) el.setAttribute("data-open", "1");
    else el.removeAttribute("data-open");
  }

  openTry() {
    const el = this.tryEl();
    if (el) Engine.setOpen(el, true);
    this.tryOpen = true;
    this.refresh();
    if (D.narrow() && el) this.scrollInto(el);
  }

  toggleExpand(el) {
    Engine.setOpen(el, !Engine.isOpen(el));
    if (this.tryEl() === el) {
      this.tryOpen = Engine.isOpen(el);
      this.refresh();
    }
  }

  wireExpand() {
    document.querySelectorAll("[data-expand]").forEach((el) => {
      el.setAttribute("tabindex", "0");
      if (el.tagName !== "DETAILS") el.setAttribute("role", "button");
      el.addEventListener("toggle", () => {
        if (this.tryEl() === el && el.open) {
          this.tryOpen = true;
          this.refresh();
        }
      });
      el.addEventListener("keydown", (ev) => {
        if (el.tagName !== "DETAILS" && (ev.key === "Enter" || ev.key === " ")) {
          ev.preventDefault();
          ev.stopPropagation();
          this.toggleExpand(el);
        }
      });
      el.addEventListener("click", () => {
        if (el.tagName !== "DETAILS") this.toggleExpand(el);
      });
    });
  }

  clearAnimations() {
    this.stage.querySelectorAll(".demo-new, .demo-appear, .demo-stamp, .demo-fade, .demo-typing").forEach((el) => {
      el.classList.remove("demo-new", "demo-appear", "demo-stamp", "demo-fade", "demo-typing");
      el.style.width = "";
    });
  }

  render(info, ctx) {
    const c = info.c;
    const step = this.model.steps[c.step];
    const prev = this.prev;
    this.last = info;
    this.clearAnimations();
    if (ctx.still) this.stage.classList.add("demo-still");
    this.stage.setAttribute("data-layout", c.layout);
    this.stage.setAttribute("data-scene", c.scene || "");
    this.stage.setAttribute("data-choice", step.choice ? "1" : "0");
    const sceneChanged = !prev || prev.c.scene !== c.scene;
    document.querySelectorAll(".demo-screen[data-screen]").forEach((sec) => {
      const on = sec.getAttribute("data-screen") === c.scene;
      sec.hidden = !on;
      sec.classList.toggle("demo-fade", Boolean(on && ctx.anim && sceneChanged));
    });
    this.termEl.hidden = c.scene !== "terminal";
    this.termEl.classList.toggle("demo-fade", Boolean(c.scene === "terminal" && ctx.anim && sceneChanged));
    if (!prev || prev.c.step !== c.step || ctx.reset) {
      document.querySelectorAll("[data-expand]").forEach((el) => Engine.setOpen(el, false));
      this.tryOpen = false;
    }
    this.renderTargets(c, prev, ctx);
    this.renderTerminal(c, ctx);
    this.renderMemory(c, info.beat, ctx);
    this.renderAgent(c, ctx);
    this.renderChoice(info);
    this.renderModal(c, info.beat);
    this.renderBar(info);
    this.renderList(info);
    if (c.choice.open && !(prev && prev.c.step === c.step && prev.c.choice.open)) this.focusFirstOption();
    if (ctx.still) void this.stage.offsetWidth;
    this.layoutOverlays(info, ctx);
    if (ctx.still) {
      void this.stage.offsetWidth;
      this.stage.classList.remove("demo-still");
    }
    this.prev = info;
  }

  renderTargets(c, prev, ctx) {
    const prevShown = prev ? prev.c.shown : [];
    Object.entries(this.targets).forEach(([key, el]) => {
      const sh = c.shown.includes(key);
      const hide = c.hidden.includes(key) || (el.getAttribute("data-initial") === "hidden" && !sh);
      el.toggleAttribute("data-demo-hidden", hide);
      el.classList.toggle("demo-appear", Boolean(ctx.anim && sh && !prevShown.includes(key)));
      const marks = c.marks[key];
      if (marks && marks.length) el.setAttribute("data-state", marks.join(" "));
      else el.removeAttribute("data-state");
      if (Object.prototype.hasOwnProperty.call(c.texts, key)) {
        if (el.textContent !== c.texts[key] || !el._texted) el.textContent = c.texts[key];
        el._texted = true;
      } else if (el._texted) {
        el.innerHTML = el._orig;
        el._texted = false;
      }
    });
  }

  renderTerminal(c, ctx) {
    const old = new Map(Array.from(this.termBody.children).map((e) => [e.getAttribute("data-line-id"), e]));
    const els = c.terminal.map((l) => old.get(l.id) || this.terminalLine(l, ctx));
    this.termBody.replaceChildren(...els);
  }

  terminalLine(l, ctx) {
    const e = D.h("div", { class: "demo-tl", "data-kind": l.kind, "data-line-id": l.id });
    const tx = D.h("span", { class: "demo-tl-text", text: l.text });
    if (ctx.anim && l.kind === "request") {
      tx.classList.add("demo-typing");
      tx.style.width = l.text.length + "ch";
      tx.style.setProperty("--ch", String(l.text.length));
    }
    e.append(tx);
    if (l.counter != null) e.append(D.h("span", { class: "demo-tl-n", text: "#" + l.counter }));
    return e;
  }

  static stamp(ctx, was) {
    return ctx.anim && !was ? " demo-stamp" : "";
  }

  fillLine(e, l, ctx) {
    const icons = { confirms: "✓", diverges: "≠", test: "◇", neutral: "•", class: "▣" };
    const before = e._line || {};
    e.replaceChildren(...[
      D.h("span", { class: "demo-line-text", text: l.text }),
      l.origin ? [" ", D.h("span", { class: "demo-origin" + Engine.stamp(ctx, before.origin), text: l.origin })] : null,
      l.label ? [" ", D.h("span", { class: "demo-label" + Engine.stamp(ctx, before.label), "data-kind": l.label.kind },
        D.h("i", { text: icons[l.label.kind] || "•" }), " " + l.label.text)] : null,
      l.why ? D.h("div", { class: "demo-why" + Engine.stamp(ctx, before.why), text: "↳ " + l.why }) : null,
      l.reason ? D.h("div", { class: "demo-reason" + Engine.stamp(ctx, before.reason), text: "↳ " + l.reason }) : null
    ].flat().filter(Boolean));
  }

  renderMemory(c, beat, ctx) {
    const old = new Map(Array.from(this.memLines.children)
      .filter((e) => e.getAttribute("data-line-id"))
      .map((e) => [e.getAttribute("data-line-id"), e]));
    const els = c.memory.map((l) => {
      const e = old.get(l.id) || D.h("div", { class: "demo-line" + (ctx.anim ? " demo-new" : ""), "data-line-id": l.id });
      const sig = JSON.stringify(l);
      if (e._sig !== sig) {
        this.fillLine(e, l, ctx);
        e._sig = sig;
        e._line = JSON.parse(sig);
      }
      return e;
    });
    if (beat && beat.type === "fly" && !D.reduced()) {
      els.push(D.h("div", { class: "demo-line demo-ghost", "data-text": beat.m.line.text, "aria-hidden": "true" }));
    }
    this.memLines.replaceChildren(...els);
    const pre = this.memEl.querySelector(".demo-mem-json pre");
    pre.hidden = !this.memEl.querySelector(".demo-mem-json").open;
    pre.textContent = JSON.stringify(c.memory.map((l) => ({
      id: l.id, text: l.text, origin: l.origin, label: l.label && l.label.text, why: l.why, reason: l.reason
    })), null, 2);
  }

  renderAgent(c, ctx) {
    const t = c.agent;
    this.agentEl.toggleAttribute("data-empty", !t);
    if (t === this.agentShown) return;
    this.agentShown = t;
    this.agentText.textContent = t;
    const typing = Boolean(ctx.anim && t && !D.narrow());
    this.agentText.classList.toggle("demo-typing", typing);
    this.agentText.style.width = typing ? t.length + "ch" : "";
    this.agentText.style.setProperty("--ch", String(t.length));
  }

  renderChoice(info) {
    const c = info.c;
    const step = this.model.steps[c.step];
    if (!step.choice) {
      this.choiceWrap.setAttribute("data-state", "none");
      this.choiceStep = null;
      this.choiceEl.replaceChildren();
      return;
    }
    if (this.choiceStep !== c.step) {
      this.choiceStep = c.step;
      this.choiceEl.replaceChildren(...step.choice.options.map((o) => {
        const b = D.h("button", { type: "button", class: "demo-opt", "data-option": o.id, "data-key": o.key },
          D.h("kbd", { text: o.key }), D.h("span", { class: "demo-opt-label", text: o.label }), D.h("span", { class: "demo-opt-ok", text: "✓" }));
        b.addEventListener("click", () => this.choose(o.id));
        return b;
      }));
    }
    const { picked, open } = c.choice;
    this.choiceWrap.setAttribute("data-state", open ? "pending" : (picked ? "picked" : "hidden"));
    this.choiceLabel.textContent = this.L("your_turn");
    Array.from(this.choiceEl.children).forEach((b) => {
      b.setAttribute("aria-pressed", String(b.getAttribute("data-option") === picked));
      b.tabIndex = open || picked ? 0 : -1;
    });
  }

  renderModal(c, beat) {
    const m = beat && beat.m;
    const on = Boolean(beat && m.type === "classify" && ["open", "option", "choose"].includes(beat.type));
    this.modalEl.hidden = !on;
    if (!on) {
      this.modalEl.replaceChildren();
      return;
    }
    const item = Model.memLine(c.memory, Model.lineId(m.item));
    const chosen = beat.type === "choose";
    this.modalEl.replaceChildren(
      D.h("div", { class: "demo-mt" }, m.title + (/[?:]$/.test(m.title) ? " " : ": "), D.h("q", { text: item ? item.text : "" })),
      ...m.options.map((o) => {
        const isC = chosen && o.id === m.chosen;
        return D.h("div", { class: "demo-mop", "data-option": o.id, "data-line-id": o.id, "data-chosen": isC ? "1" : "0" },
          D.h("b", { text: o.label }), D.h("span", { text: o.explain }),
          isC ? D.h("em", { class: "demo-mok", text: "✓ " + m.reason }) : null);
      })
    );
  }

  branchOf(opt, path) {
    const out = [];
    this.walkBranch(opt.goto, path, out);
    return out;
  }

  walkBranch(id, path, out) {
    const s = this.model.steps[id];
    if (!s || path.includes(id) || out.length > 100) return;
    out.push(s);
    const n = this.model.nextId(s, s.choice ? this.model.defaultOpt(s).id : null);
    if (n) this.walkBranch(n, path, out);
  }

  chapterTitle(id) {
    const ch = (this.S.chapters || []).find((x) => x.id === id);
    return ch ? ch.title : id;
  }

  stepBtn(s, via) {
    const b = D.h("button", { type: "button", class: "demo-list-step", "data-step": s.id, text: s.title });
    b.addEventListener("click", () => {
      if (via) this.choices[via.at] = via.opt;
      this.goTo(s.id, null);
      this.focusControl();
    });
    return b;
  }

  listItems(x, idx, full) {
    const { model } = this;
    const btn = this.stepBtn(x.s);
    if (x.i === idx) btn.setAttribute("aria-current", "step");
    const li = D.h("li", { "data-step": x.s.id, "data-seen": x.i < idx ? "1" : null }, btn);
    const chosen = model.pickOf(x.s, this.choices, false);
    const branches = !x.s.choice ? [] : x.s.choice.options
      .filter((o) => o.id !== chosen && o.goto)
      .map((o) => ({ o, br: this.branchOf(o, full) }))
      .filter((b) => b.br.length)
      .map(({ o, br }) => D.h("li", { class: "demo-branch-item" },
        D.h("details", { class: "demo-branch" },
          D.h("summary", { text: this.L("other_path") + " " + o.label }),
          D.h("ul", { class: "demo-list-steps" }, br.map((bs) => D.h("li", { "data-step": bs.id }, this.stepBtn(bs, { at: x.s.id, opt: o.id })))))));
    return [li, ...branches];
  }

  renderList(info) {
    const c = info.c;
    const full = this.model.pathFor(this.choices);
    const key = full.join(">") + "|" + c.step + "|" + JSON.stringify(this.choices);
    const idx = full.indexOf(c.step);
    if (this.listKey === key) return;
    this.listKey = key;
    const groups = full.reduce((acc, id, i) => {
      const s = this.model.steps[id];
      const last = acc[acc.length - 1];
      if (last && last.chapter === s.chapter) last.steps.push({ s, i });
      else acc.push({ chapter: s.chapter, steps: [{ s, i }] });
      return acc;
    }, []);
    const pct = Math.round(((idx + 1) / full.length) * 100);
    this.listEl.replaceChildren(
      D.h("div", { class: "demo-progress", role: "progressbar", "aria-label": this.L("progress"), "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct) },
        D.h("div", { class: "demo-progress-bar", style: "width:" + pct + "%" })),
      ...groups.map((g) => D.h("section", { class: "demo-chapter" },
        D.h("h3", { text: this.chapterTitle(g.chapter) }),
        D.h("ul", { class: "demo-list-steps" }, g.steps.flatMap((x) => this.listItems(x, idx, full)))))
    );
  }

  fitScreens() {
    document.querySelectorAll(".demo-screen").forEach((sec) => {
      sec.style.zoom = "";
      if (!D.narrow() || sec.hidden) return;
      const natural = sec.scrollWidth;
      const room = sec.clientWidth;
      if (room > 0 && natural > room + 1) sec.style.zoom = String(Math.max(0.6, room / natural));
    });
  }

  layoutOverlays(info, ctx) {
    this.fitScreens();
    this.placeModal(info);
    this.placeRing(info, ctx);
    this.drawLinks(info.c);
    this.drawCopy(info, ctx);
  }

  placeModal(info) {
    if (this.modalEl.hidden) return;
    const m = info.beat.m;
    const p = this.stage.getBoundingClientRect();
    const it = this.resolveEl("memory." + Model.lineId(m.item));
    const mem = this.memEl.getBoundingClientRect();
    this.modalEl.style.width = Math.max(220, D.narrow() ? p.width - 16 : Math.min(560, mem.width - 24)) + "px";
    const left = D.narrow() ? 8 : mem.left - p.left + 12;
    const top0 = it ? it.getBoundingClientRect().bottom - p.top + 6 : 8;
    const mh = this.modalEl.offsetHeight;
    const top = top0 + mh > p.height - 4 ? Math.max(4, p.height - mh - 4) : top0;
    this.modalEl.style.left = left + "px";
    this.modalEl.style.top = top + "px";
  }

  setRingRect(a, p) {
    const gap = 3;
    this.ringEl.style.left = a.left - p.left - gap + "px";
    this.ringEl.style.top = a.top - p.top - gap + "px";
    this.ringEl.style.width = a.width + gap * 2 + "px";
    this.ringEl.style.height = a.height + gap * 2 + "px";
  }

  placeRing(info, ctx) {
    const r = info.c.ring;
    const el = this.resolveEl(r.target);
    if (!el || !D.visible(el)) {
      this.ringEl.style.visibility = "hidden";
      this.ringEl.removeAttribute("data-pulse");
      this.ringShown = false;
      return;
    }
    const p = this.stage.getBoundingClientRect();
    const a = el.getBoundingClientRect();
    if (this.ringShown && ctx.anim && !ctx.still) {
      this.setRingRect(a, p);
    } else {
      this.ringEl.style.transition = "none";
      this.setRingRect(a, p);
      void this.ringEl.offsetWidth;
      this.ringEl.style.transition = "";
    }
    this.ringEl.style.visibility = "visible";
    if (r.pulse) this.ringEl.setAttribute("data-pulse", "1");
    else this.ringEl.removeAttribute("data-pulse");
    this.ringShown = true;
    if (D.narrow() && ctx.scroll !== false) this.scrollInto(el);
  }

  static linkPath(o, d, p, shift) {
    const y1 = o.top + o.height / 2 - p.top;
    const y2 = d.top + d.height / 2 - p.top + shift;
    const x1 = o.right - p.left;
    const x2 = Math.max(d.left - p.left, x1 + 8);
    const xm = x1 + (x2 - x1) / 2;
    return `M${x1},${y1} C${xm},${y1} ${xm},${y2} ${x2},${y2}`;
  }

  drawLinks(c) {
    this.linksEl.replaceChildren();
    if (D.narrow()) return;
    const p = this.stage.getBoundingClientRect();
    const seen = {};
    const total = {};
    c.links.forEach(([, to]) => {
      total[to] = (total[to] || 0) + 1;
    });
    c.links.forEach(([from, to]) => {
      const a = this.resolveEl(from);
      const b = this.resolveEl(to);
      const i = seen[to] || 0;
      seen[to] = i + 1;
      if (!D.visible(a) || !D.visible(b)) return;
      const el = document.createElementNS("http://www.w3.org/2000/svg", "path");
      const shift = (i - (total[to] - 1) / 2) * 6;
      el.setAttribute("d", Engine.linkPath(a.getBoundingClientRect(), b.getBoundingClientRect(), p, shift));
      this.linksEl.append(el);
    });
  }

  clearCopy() {
    if (this.copy) {
      this.copy.remove();
      this.copy = null;
    }
    this.timers.forEach((t) => clearTimeout(t));
    this.timers = [];
  }

  static copyText(el) {
    const t = el.getAttribute("data-copy");
    return String(t == null ? el.textContent : t).replace(/\s+/g, " ").trim();
  }

  drawCopy(info, ctx) {
    if (ctx.keepCopy) return;
    const beat = info.beat;
    if (!beat || beat.type !== "fly" || D.reduced()) {
      this.clearCopy();
      return;
    }
    const m = beat.m;
    const src = this.resolveEl(m.from);
    const ghost = this.memLines.querySelector(".demo-ghost");
    this.clearCopy();
    if (!src || !ghost || !D.visible(src)) return;
    const p = this.stage.getBoundingClientRect();
    const a = src.getBoundingClientRect();
    const b = ghost.getBoundingClientRect();
    const x0 = a.left - p.left;
    const y0 = a.top - p.top;
    const x1 = b.left - p.left + 8;
    const y1 = b.top - p.top;
    const cp = D.h("div", { class: "demo-copy", "aria-hidden": "true", text: Engine.copyText(src) });
    this.stage.append(cp);
    this.copy = cp;
    if (!ctx.anim) {
      cp.style.left = x0 + (x1 - x0) / 2 + "px";
      cp.style.top = y0 + (y1 - y0) / 2 + "px";
      return;
    }
    cp.style.left = x0 + "px";
    cp.style.top = y0 + "px";
    void cp.offsetWidth;
    cp.classList.add("demo-copy-fly");
    cp.style.left = x1 + "px";
    cp.style.top = y1 + "px";
    if (m.line.text !== Engine.copyText(src)) {
      const d = Math.max(0, this.ms(this.DUR.beats_ms.fly) - this.ms(this.DUR.fly_switch_ms || 150));
      this.timers.push(setTimeout(() => {
        cp.textContent = m.line.text;
      }, d));
    }
  }

  scrollInto(el) {
    const bar = this.barEl.offsetHeight;
    const ag = this.agentEl.offsetHeight;
    const r = el.getBoundingClientRect();
    if (r.top >= bar + 8 && r.bottom <= window.innerHeight - ag - 8) return;
    window.scrollBy({ top: r.top - bar - 24, behavior: "instant" });
  }

  scrollToRing(info) {
    if (!D.narrow()) return;
    const el = this.resolveEl(info.c.ring.target);
    if (el && D.visible(el)) this.scrollInto(el);
  }

  scrollToStage() {
    if (!D.narrow()) return;
    window.scrollTo({ top: Math.max(0, this.stage.getBoundingClientRect().top + window.scrollY - this.barEl.offsetHeight - 8), behavior: "instant" });
  }

  cancel() {
    clearTimeout(this.timer);
    this.timer = null;
    this.token += 1;
    this.clearCopy();
    this.playing = false;
    const r = this.resolveRun;
    this.resolveRun = null;
    if (r) r();
  }

  writeHash(info, withBeat) {
    const { model } = this;
    const picks = info.path
      .filter((id) => model.steps[id].choice && this.choices[id] && model.optOf(model.steps[id], this.choices[id]))
      .map((id) => id + ":" + this.choices[id]);
    const hash = "#step=" + info.c.step + (withBeat ? "&beat=" + this.cur.K : "") + (picks.length ? "&choice=" + picks.join(",") : "");
    try {
      history.replaceState(null, "", hash);
    } catch (e) {
      this.errors.push("hash: " + e.message);
    }
  }

  show(K, anim, opts) {
    this.cur.K = K;
    const info = this.model.compute(this.cur.id, K, this.choices);
    this.choices = info.choices;
    this.render(info, { anim, still: !anim, ...(opts || {}) });
    return info;
  }

  settled() {
    this.bodyEl.setAttribute("data-ready", "1");
  }

  goTo(stepIn, K, choices) {
    this.cancel();
    const known = Boolean(this.model.steps[stepIn]);
    const stepId = known ? stepIn : this.S.steps[0].id;
    if (!known && stepIn) this.errors.push("unknown step: " + stepIn);
    if (choices) this.choices = { ...choices };
    this.bodyEl.setAttribute("data-ready", "0");
    const changed = this.cur.id !== stepId;
    this.cur = { id: stepId, K: K == null ? null : Number(K) };
    const info = this.show(this.cur.K, false, { reset: changed });
    if (changed) this.scrollToStage();
    this.scrollToRing(info);
    this.writeHash(info, this.cur.K != null);
    this.settled();
    return info;
  }

  finish() {
    return this.goTo(this.cur.id, null);
  }

  tick(token, k, delay, run) {
    this.timer = setTimeout(() => {
      if (token !== this.token) return;
      if (k > run.total) {
        this.endRun(run);
        return;
      }
      this.show(k, true);
      this.tick(token, k + 1, this.ms(this.model.beatMs(run.beats[k - 1])), run);
    }, delay);
  }

  endRun(run) {
    this.playing = false;
    this.timer = null;
    const fin = this.show(run.total, false);
    this.cur.K = null;
    this.writeHash(fin, false);
    this.refresh();
    const r = this.resolveRun;
    this.resolveRun = null;
    this.settled();
    if (r) r();
  }

  run(stepId, startK, withEnter) {
    this.cancel();
    if (D.reduced()) {
      this.goTo(stepId, null);
      return Promise.resolve();
    }
    this.cur = { id: stepId, K: startK };
    this.playing = true;
    this.bodyEl.setAttribute("data-ready", "0");
    const token = this.token;
    const step = this.model.steps[stepId];
    const info = this.show(startK, true, { reset: startK === 0 });
    if (startK === 0) this.scrollToStage();
    return new Promise((resolve) => {
      this.resolveRun = resolve;
      const enterMs = withEnter ? this.ms(this.DUR.beats_ms.enter + (this.DUR.reading_ms_per_char || 0) * step.narration.length) : 0;
      this.tick(token, startK + 1, startK === 0 ? enterMs : 0, { beats: info.beats, total: info.total });
    });
  }

  pendingChoice() {
    return Boolean(this.last && this.last.c.choice.open);
  }

  focusFirstOption() {
    const ae = document.activeElement;
    const first = this.choiceEl.querySelector(".demo-opt");
    if (first && (ae === document.body || ae === document.documentElement || this.root.contains(ae))) first.focus({ preventScroll: true });
  }

  focusControl() {
    const first = this.pendingChoice() ? this.choiceEl.querySelector(".demo-opt") : this.B.next;
    const t = !first || first.disabled ? this.B.back : first;
    t.focus({ preventScroll: true });
  }

  next() {
    if (this.playing) {
      this.finish();
      return;
    }
    if (this.pendingChoice()) return;
    const s = this.model.steps[this.cur.id];
    const n = this.model.nextId(s, this.model.pickOf(s, this.choices, false));
    if (!n) return;
    this.run(n, 0, true);
    this.focusControl();
  }

  back() {
    const path = this.model.pathFor(this.choices);
    const i = path.indexOf(this.cur.id);
    if (i <= 0) return;
    this.goTo(path[i - 1], null);
    this.focusControl();
  }

  repeat() {
    this.tryOpen = false;
    this.run(this.cur.id, 0, true);
    this.focusControl();
  }

  restart() {
    this.choices = {};
    this.run(this.S.steps[0].id, 0, true);
    this.focusControl();
  }

  choose(optId) {
    const step = this.model.steps[this.cur.id];
    if (!step.choice || !this.model.optOf(step, optId)) return;
    this.cancel();
    this.choices[step.id] = optId;
    if (D.reduced()) this.goTo(step.id, null);
    else this.run(step.id, this.model.beatsOf(step, null).length, false);
    if (!this.B.next.disabled) this.B.next.focus({ preventScroll: true });
  }

  reopenChoice() {
    const step = this.model.steps[this.cur.id];
    if (!step.choice) return;
    this.cancel();
    delete this.choices[step.id];
    this.cur = { id: step.id, K: this.model.beatsOf(step, null).length };
    const info = this.show(this.cur.K, false);
    this.writeHash(info, false);
    this.settled();
    this.focusControl();
  }

  onKey(ev) {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const ae = document.activeElement;
    if (!(ae === document.body || ae === document.documentElement || this.root.contains(ae))) return;
    const onControl = ae && ae.closest && ae.closest("button, summary, [data-expand]");
    switch (ev.key) {
      case "ArrowRight": ev.preventDefault(); this.next(); break;
      case "ArrowLeft": ev.preventDefault(); this.back(); break;
      case "Home": ev.preventDefault(); this.restart(); break;
      case "-": this.stepSpeed(-1); break;
      case "+": case "=": this.stepSpeed(1); break;
      case " ":
        if (onControl) break;
        ev.preventDefault();
        this.next();
        break;
      default: {
        const step = this.model.steps[this.cur.id];
        const c = this.last && this.last.c.choice;
        const o = step.choice && c && (c.open || c.picked) ? step.choice.options.find((x) => x.key === ev.key) : null;
        if (o) {
          ev.preventDefault();
          this.choose(o.id);
        }
      }
    }
  }

  static parseHash() {
    const q = new URLSearchParams(location.hash.replace(/^#/, ""));
    const beat = q.get("beat");
    const choices = {};
    (q.get("choice") || "").split(",").forEach((p) => {
      const i = p.indexOf(":");
      if (i > 0) choices[p.slice(0, i)] = p.slice(i + 1);
    });
    return { step: q.get("step"), beat: beat != null && beat !== "" ? Number(beat) : null, choices };
  }

  reposition() {
    if (this.last) this.layoutOverlays(this.last, { anim: false, still: true, scroll: false, keepCopy: true });
  }

  start() {
    this.buildBar();
    this.wireExpand();
    this.setDurations();
    this.wide = window.innerWidth >= 1200;
    this.setList(this.wide);
    document.addEventListener("keydown", (ev) => this.onKey(ev));
    window.addEventListener("resize", () => {
      const wide = window.innerWidth >= 1200;
      if (wide !== this.wide) {
        this.wide = wide;
        this.setList(wide);
      }
      this.reposition();
    });
    window.addEventListener("hashchange", () => {
      const a = Engine.parseHash();
      if (a.step) this.goTo(a.step, a.beat, a.choices);
    });
    if (window.ResizeObserver) new ResizeObserver(() => this.reposition()).observe(this.stage);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => this.reposition());
    const a = Engine.parseHash();
    try {
      this.goTo(a.step, a.beat, a.choices);
    } catch (e) {
      this.errors.push("start: " + e.message);
      this.settled();
    }
  }
}

class DemoApi {
  constructor() {
    this.errors = [];
    this.engine = null;
  }

  attach(engine) {
    this.engine = engine;
  }

  state() {
    const e = this.engine;
    const info = e.model.compute(e.cur.id, e.cur.K, e.choices);
    info.c.try.open = Boolean(e.tryOpen);
    return D.sortKeys(info.c);
  }

  go(step, beat, choices) {
    this.engine.goTo(step, beat, choices || {});
  }

  play() {
    return this.engine.run(this.engine.cur.id, 0, true);
  }

  finish() {
    this.engine.finish();
  }

  paths() {
    return this.engine.model.enumeratePaths().map((p) => p.ids.map((id, i) => ({
      step: id,
      choices: Object.fromEntries(p.ids.slice(0, i + 1).filter((sid) => p.picks[sid]).map((sid) => [sid, p.picks[sid]]))
    })));
  }
}

class Boot {
  static run() {
    const api = new DemoApi();
    window.demo = api;
    window.addEventListener("error", (e) => api.errors.push(String(e.message || e)));
    window.addEventListener("unhandledrejection", (e) => {
      api.errors.push("unhandled: " + String((e.reason && e.reason.message) || e.reason));
    });
    const data = Engine.load(api);
    if (!data) return;
    const engine = new Engine(data, api);
    api.attach(engine);
    engine.start();
  }
}

Boot.run();
