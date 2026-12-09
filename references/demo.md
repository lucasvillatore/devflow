# Demo

The contract of `/devflow:demo`: an interactive demo of a process an agent performs, in one self-contained HTML file. The viewer clicks Next and watches the agent work, like a screen recording built from HTML: a terminal with the request, then recognizable screens, facts flying into the **Memory** panel, decisions with their reasons, and the real result at the end.

Four pieces share this contract and never depend on each other's internals:

| Piece | Where | Does |
| :-- | :-- | :-- |
| **Engine** | `templates/demo/` (`shell.html`, `engine.js`, `engine.css`, `durations.json`, `labels.json`) | Fixed. Renders a script, plays moments, owns the ring, the Memory, the terminal, the bar, the step list. The skill never edits it. |
| **Build** | `devflow demo build` (`scripts/demo.py`) | Script + screens + engine → one HTML file. |
| **Check** | `devflow demo check` (`scripts/demo.py`, static; `scripts/demo_browser.py`, in headless Chrome) | Refuses what breaks a rule below; measures every path and moment. |
| **Skill** | `skills/demo/SKILL.md` | Talks to the user, writes the script and the screens, judges quality. |

**Code by default.** Everything that needs no critical judgment is in the engine, the build or the check. The skill keeps only judgment: what the process is, which moment matters, how a screen looks, whether a sentence is clear.

## Files of a demo

In the workspace (`references/workspace.md`), folder `demo/` (one demo per workspace; a second one goes in `demo-<name>/`):

```
demo/
  script.json        the script (this file's format)
  screens/<id>.html  one screen per file (contract below)
  demo.html          built; the file sent to the team
  check/             report.json, shots/, sheets/, index.json, review-package/
  rounds.md          the user's reactions per round, written by the skill
```

## The script (`script.json`)

All keys in English. Texts the viewer reads follow the configured language.

```json
{
  "version": 1,
  "title": "How the PR review works",
  "lang": "pt-BR",
  "limits": {"step_ms_max": 6000},
  "exceptions": [{"step": "classify", "limit": "step_ms_max", "value": 17000, "reason": "four items, one modal each"}],
  "values": {"pr": "#57", "author": "Ana", "repo": "shop-api"},
  "names": [{"name": "Memória", "avoid": ["contexto", "estado"]}],
  "technical_terms": ["webhook", "idempotência"],
  "screens": [
    {"id": "pr", "place": "No PR", "short": "PR", "file": "screens/pr.html"},
    {"id": "code", "place": "No código", "short": "código", "file": "screens/code.html"}
  ],
  "chapters": [{"id": "open", "title": "Abrir"}, {"id": "investigate", "title": "Investigar"}],
  "steps": [ ... ]
}
```

- `limits`: overrides of the defaults (table below). Any key may change when the user asks; no reason needed.
- `exceptions`: one step above one limit, with the reason. The check lists every exception in its report.
- `values`: the example's facts in one place. Screens and texts use `{{key}}`; the build replaces it. A `{{key}}` without a value is an error.
- `names`: one name per thing; the check looks for each `avoid` word in narrations, notes, titles and screens.
- `technical_terms`: words that may appear only in notes, never in narrations or titles.
- `screens[].place`: the label the engine shows before the narration ("No PR"). `short`: the origin badge on Memory lines collected from this screen (a moment may override it, e.g. `código:44`).
- The terminal and the Memory are engine pieces, not screens: their ids `terminal` and `memory` are reserved.

### Steps

```json
{
  "id": "read-criteria",
  "chapter": "investigate",
  "title": "Os critérios da tarefa",
  "scene": "pr",
  "layout": "split",
  "narration": "O agente copia os dois critérios de aceite para a memória.",
  "note": "A memória é um arquivo JSON que o agente relê antes de decidir.",
  "moments": [ ... ],
  "next": "other-step-id",
  "end": true
}
```

| Key | Required | Means |
| :-- | :-- | :-- |
| `id` | yes | Unique, kebab-case. Used in the address. |
| `chapter` | yes | A chapter id. The steps of one chapter are neighbors on every path. |
| `title` | yes | Shown in the step list. Up to `title_max` characters; unique. |
| `scene` | unless `layout` is `memory` | A screen id or `terminal`. |
| `layout` | yes | `screen` (the scene alone, full width), `split` (the scene and the Memory side by side, 58/42), `memory` (the Memory alone). |
| `narration` | yes | Up to `narration_max` characters, at most two sentences. The engine prefixes the place label. |
| `note` | yes | One technical note, up to `note_max` characters. |
| `moments` | no | What happens when the step plays (vocabulary below). Empty: the step shows its scene. |
| `next` | no | The step that follows. Default: the next one in the array. |
| `end` | no | The last step of a path (the result). The last step of the array is an end by default. |

The **main path** is the array order, following `next`. A branch is a run of steps reached only through a choice option's `goto`; it ends by `next` back to a step **after** the choice, or by its own `end`. No cycles.

### Moments (closed vocabulary)

A moment is one of these types. Each one expands into **beats** with fixed durations (`durations.json`); the script never sets a duration. A type that a demo needs and is missing becomes an issue on the plugin: the demo ships without it.

Targets are written `<scene>.<name>`: `pr.criterion-2` is the element with `data-target="criterion-2"` in the screen `pr`. Engine targets: `memory.<line id>`, `terminal.<line id>`, `choice` (the options block of the current step).

| Type | Fields | Beats | Effect on the state |
| :-- | :-- | :-- | :-- |
| `agent` | `text` | `agent` | The agent line shows `text` (typed). Empty while the terminal is the scene. |
| `terminal` | `line: {id, kind, text, counter?}`; `kind` is `request`, `call`, `result`, `refusal`, `question`, `done` | `terminal` | Appends the line. `result` lines are indented under the call with `⎿`; `refusal` is red. `counter` writes the call's journal number. The terminal shows the last 12 lines. |
| `focus` | `target` | `focus` | The ring moves to `target`. |
| `show` / `hide` | `target` | `show` / `hide` | Shows or hides an element (`data-initial="hidden"` starts hidden). |
| `mark` | `target`, `state` | `mark` | Adds `state` to the element's `data-state` (space separated). The screen's CSS styles it (e.g. numbering a sentence when the agent splits a text). |
| `text` | `target`, `text` | `text` | Replaces the element's text (counters, values that change). |
| `collect` | `from` (screen target), `line: {id, text, origin?, rewritten?}`, `agent?` | `agent` (when `agent` is set), `select`, `fly`, `land`, `stamp`, `settle` | The ring stops on `from`; a plain-text copy flies to the Memory (its text is the element's `data-copy`, else its text, switching to `line.text` in the last 150 ms when they differ); the line appears **only at landing**; its origin badge (`origin`, else the screen's `short`) is stamped last. `rewritten: true` is required when `line.text` differs from the source text. |
| `decide` | `target` (a Memory line), `evidence` (targets), `label: {kind, text}`, `why` | `evidence` per evidence, `link` per evidence, `label`, `why` | The ring visits each evidence; a link is drawn from each evidence to the target; the label is stamped; the "why" line is written under the target. `kind`: `confirms`, `diverges`, `test`, `neutral`; each kind has its own shape, not only its color. |
| `classify` | `item` (a Memory line), `title`, `options: [{id, label, explain}]`, `chosen`, `reason`, `label_text?` | `open`, `option`, `choose`, `close`, `label` | A modal opens with the item's text in its title and every option with its one-line explanation; the ring goes down to the chosen one, which gets ✓ and the reason; the modal closes; the label is stamped on the item **with the reason kept under it** (nothing lives only in the motion). Every `classify` of a step lasts the same. |
| `wait` | | `wait` | A pause, one unit. |

Two step-level interactions are declared on the step, not as moments:

```json
"choice": {
  "prompt": "Testar o webhook ou descartar a frase?",
  "options": [
    {"id": "test", "key": "1", "label": "Testar", "default": true, "moments": [...]},
    {"id": "drop", "key": "2", "label": "Descartar", "moments": [...], "goto": "drop-refused"}
  ]
},
"try": {"text": "Ver a prova", "target": "verdict.proof"}
```

- **choice** ("Sua vez", a required click): played after the step's moments. The bar swaps the narration for a blue "Sua vez" notice; Next is disabled and reads "Escolha uma opção ↓"; the options are real buttons with key badges; the ring wraps the options block and **pulses** (the only pulse in a demo); the label sits above the block, outside the buttons; keyboard focus goes to the first option, then to Next after the choice. Picking plays the option's `moments`; `goto` sends the path into a branch, otherwise the path goes on. "Trocar a escolha" stays available. 2 to 4 options, unique keys, exactly one `default`.
- **try** ("Experimente:", an optional click): a plain line in the bar, no pulse, Next stays enabled. The target is a screen element with `data-expand`; clicking opens it; the line disappears.

## The state

The state is a pure function of the **path**, the **step** and the **beat**, never of animation callbacks. The engine (in JavaScript) and the check (in Python) compute it the same way, and the browser check compares both on every point.

- **Address**: `#step=<id>&beat=<K>&choice=<step>:<option>,<step>:<option>`. Without `beat`, the step's final state. A choice not in the address takes its `default`. Clicking a step in the list, Back, and opening an address show the **final** state without playing.
- **Replay**: start from the empty state, apply every beat of every step before the current one on the path (with their choices), then the first `K` beats of the current step. Beat 0 is the step's entry: scene, layout, place label and narration set; the ring kept only if the scene, the layout and the first target are the same as at the end of the previous step, otherwise hidden.
- **Ring target per beat**: `focus` → its target; collect `select`/`fly` → `from`, `land`/`stamp`/`settle` → `memory.<line id>`; decide `evidence`/`link` → that evidence, `label`/`why` → the Memory line; classify `open`/`close`/`label` → the item, `option`/`choose` → `modal.<option id>`; a pending choice → `choice` with pulse; after the pick the ring stays on `choice` without pulse until an option moment moves it. `decide.target` and `classify.item` are written `memory.<id>` (a bare id is accepted).
- **Labels**: a decide label is `{kind, text}`; a classify label is `{kind: "class", text}` (`label_text`, else the chosen option's label), with `reason` kept on the line.
- **`check/states.json`**: a dict from address (without `#`) to canonical state. A step's own choice is left out of the address while it is pending.
- **Transient vs kept**: the flying copy, the open modal and the pulse exist only between beats; everything else is kept. Links, the ring and the agent line belong to the current step only (the agent line is a caption of the call happening now: it resets at step entry, and changing it within a step is not motion-only text).

Canonical state (the JSON both sides produce for a point; keys sorted, lists in order):

```json
{
  "step": "read-criteria", "beat": 3, "path": ["intro", "read-pr", "read-criteria"],
  "scene": "pr", "layout": "split",
  "ring": {"target": "pr.criterion-2", "pulse": false},
  "agent": "Ler os critérios",
  "terminal": [{"id": "c1", "kind": "call", "text": "...", "counter": 3}],
  "memory": [{"id": "f1", "text": "...", "origin": "PR", "label": null, "why": null, "reason": null}],
  "shown": ["pr.sentence-2"], "hidden": [],
  "marks": {"pr.sentence-1": ["numbered"]},
  "texts": {"pr.counter": "3/10"},
  "links": [["pr.criterion-2", "memory.f2"]],
  "choice": {"open": false, "picked": null},
  "try": {"available": false, "open": false},
  "seen": ["intro", "read-pr"]
}
```

`seen` is every step before the current one on the path (computed, never remembered).

## Durations (`templates/demo/durations.json`)

One table, read by the engine and by the Python check: milliseconds per beat type at Normal speed, plus `enter` (step entry) and the reading time per narration character. Speeds: Slow ×(1/0.6), Normal ×1, Fast ×(1/1.6), keys `-` and `+`, kept in `localStorage` (inside `try`; on failure, kept in the page). Every CSS duration in the engine comes from a custom property the engine sets from this table and the speed: one clock. The browser check measures the real duration of each step and compares it with the computed one.

## Default limits

| Key | Default | Checked by |
| :-- | :-- | :-- |
| `steps_min`, `steps_max` | 15, 20 per path | static |
| `step_ms_max` | 6000 at Normal | static (computed) and browser (measured) |
| `paths_max` | 8 | static |
| `narration_max` | 110 characters, at most 2 sentences | static |
| `note_max` | 160 characters | static |
| `title_max` | 30 characters | static |
| `chapter_title_max` | 20 characters | static |
| `screen_lines_max` | 12 `data-line` rows per screen | static |
| `choices_max` | 3 choice steps per path | static (warning) |
| `origin_max` | 16 characters (origin badge) | static |
| `explain_max` | 80 characters (classify option explanation) | static |

## Screens (`screens/<id>.html`)

A screen is an HTML fragment with an optional `<style>` block, drawn by the skill to look like the real tool (a pull request page, a tracker issue, a code diff, a log search) using only HTML, CSS and inline SVG drawn by hand. No logo, no image, no internet. Reusable screens live in the Vault (`<vault>/devflow/demo/screens/`), never in the plugin.

Marks the engine and the check read:

| Attribute | Means |
| :-- | :-- |
| `data-target="<name>"` | Something the ring, a collect or a decide points to. Unique in the screen. |
| `data-line` | One visible row; at most `screen_lines_max` per screen. |
| `data-secondary` | A side part (a sidebar, a toolbar) hidden in `split` and on narrow screens. |
| `data-initial="hidden"` | Starts hidden; a `show` moment reveals it. |
| `data-copy="<text>"` | The text of the flying copy, when it differs from the element's text. |
| `data-expand` | The target of a `try`; the only element allowed to take keyboard focus. |
| `{{key}}` | A value from `values`. |

The build scopes each screen's CSS to `[data-screen="<id>"]`. The check refuses in a screen: `<script>`, `on*` attributes, `<img>`, `<iframe>`, `<link>`, `url(`, `@import`, any `href`/`src` pointing outside, `position: fixed`, `animation`, `transition`, `@keyframes`, `prefers-color-scheme`, the selectors `*`, `html`, `body`, `:root` on their own, ids or classes starting with `demo-`, focusable elements (`a[href]`, `button`, `input`, `select`, `textarea`, `[tabindex]`, `[contenteditable]`) other than `data-expand`, and emoji in visible text.

## The engine's page

Fixed DOM names, so the check can measure without knowing the engine's internals:

| Selector | What |
| :-- | :-- |
| `#demo-bar` | The fixed top bar: Back, Next, Repeat, Restart, speed, place label + narration, note, "Sua vez" notice, "Experimente" line. Its height is reserved and never changes. |
| `#demo-list` | The fixed, collapsible left list: chapters as groups, step titles, current step marked `aria-current="step"`, seen steps marked `data-seen`, progress bar, other branches collapsed under the choice. Collapsed below 1200 px; a toggle in the bar. |
| `#demo-stage` | The stage. Holds `[data-screen="<id>"]`, `#demo-terminal`, `#demo-memory`, `#demo-agent` (the agent line under the stage). |
| `#demo-ring` | The ring. Exactly one node, ever. `data-pulse` while it pulses. |
| `#demo-modal` | The classify modal, inside the stage. |
| `#demo-choice` | The options block of a choice. |
| `#demo-links` | An SVG layer with the links of the current step. |

The engine exposes `window.demo`:

- `demo.state()` → the canonical state of what is on screen now.
- `demo.go(step, beat, choices)` → shows that point without playing.
- `demo.play()` / `demo.finish()` → plays the current step / jumps to its final state.
- `demo.paths()` → every path as a list of `{step, choices}`.
- `demo.errors` → JavaScript errors caught since load.
- `document.body.dataset.ready = "1"` when the requested point is rendered and settled.

Behavior that is the engine's, tested once in the plugin (not per demo): a click during a step's animation jumps to its final state; the final DOM is the same at every speed and with reduced motion; Back shows the previous step's final state without playing; Repeat plays the step again and ends equal; the ring hides, waits, is placed without transition and shows when the scene or the layout changes, and slides only within the same scene and layout; with reduced motion only final states, no flying copy, no pulse (a thicker border instead); keys (arrows, Space, Home, `-`, `+`, option keys) work only with focus inside the demo; the stage size is observed (not only the window), so collapsing the list re-places the ring; on narrow screens (< 900 px) everything stacks, a screen wider than the stage is scaled down to fit (down to 0.6; below that the check fails and the screen must be simplified), the page scrolls to the scene at step entry and to the ring on every focus, and no links are drawn; light theme only.

## Labels

The interface texts ("Próximo", "Voltar", "Repetir", "Recomeçar", "Sua vez", "Escolha uma opção ↓", "Trocar a escolha", "Experimente:", "Memória", the speed names) come from `templates/demo/labels.json`, one table per language (`pt-BR`, `en`), picked by the script's `lang`.

## The build

`devflow demo build --dir <workspace>/demo [--open]` reads `script.json`, validates it (the static check's errors stop the build), replaces `{{key}}`, scopes each screen's CSS, and fills `shell.html` with the engine CSS, the screens, the script and labels as JSON (escaped so that `</script>` in any text cannot break the page), the durations and the engine JS. The output, `demo.html`, has no reference to anything outside it.

## The check

`devflow demo check --dir <workspace>/demo [--static] [--changed]` writes `check/report.json` and exits non-zero when anything fails.

- **Static** (no browser, always runs): layout coherence (`split` needs a collect, decide or classify; `screen` never changes the Memory; `memory` has no scene and no collect); text replaced, or shown and hidden, inside one step is motion only; the script's format; every rule in the tables above marked static; ids, references, paths (each within the limits, at most `paths_max`), chapters as neighbors, the first step in the terminal with a `request` line, a reachable `end` on every path; the screen contract; text that appears in some beat and is missing from the step's final state (except the flying copy) is an error; durations computed per step against `step_ms_max` and the exceptions; `names` and `technical_terms`; the state of every point, written to `check/states.json`.
- **Browser** (headless Chrome, found by common names or `DEMO_CHROME`): the final state of every step on every path at 1280×800 with the list open, at 1200×800, and at 390×800 (inside an iframe of that real size), plus every beat at 1280; a unique address and a fresh profile per shot, several Chromes in parallel; shots that should differ and are identical fail. It checks: one ring; the ring covering its target within 4 px; nothing overflowing, no inner or horizontal scroll; nothing faded (opacity < 1 on visible content, a filter or dim over a panel; gray secondary text is allowed when it passes contrast); only the declared scene visible; contrast 4.5:1 on every text; the pulse only during a choice; Next inside the window and the bar's height constant; on 390 the ring and the agent line inside the window; `demo.state()` equal to `states.json` on every point; the measured step duration against the computed one; reduced motion ends in the same state; a JavaScript error, a missing output or a timeout **fails** (never "skipped"). It writes `check/index.json` (shot, path, step, title, narration, note, layout) and one contact sheet per step (`check/sheets/<step>.png`, the beats in a grid).
- **Without Chrome**: the static part runs, the report says in its first line that **nobody saw the demo**, and the skill tells the user so.

Helper commands: `devflow demo init --dir <dir>` (the folder and a skeleton script), `devflow demo secrets --dir <dir>` (tokens, e-mails, internal domains, document numbers in the script, the screens and the built page; the user confirms the list), `devflow demo package --dir <dir> [--changed]` (the reviewer's package: index, sheets, final shots, exceptions, rewritten lines, the checklist below; with `--changed`, only the steps that changed since the last package), `devflow demo changed --dir <dir>` (the steps whose state or texts changed since the last package), `devflow demo review-answer --dir <dir> --input <file>` (validates the reviewer's answer: JSON lines `{step, path, item, problem, fix, severity}`, `path` being the path's choice string as in addresses, `default` or `all`, item 1 to 22, an existing step, severity `required`, `important` or `nice`; writes `check/review.json` and prints the count per severity). `check --changed` measures in the browser only the changed steps.

## Final review checklist (judgment only)

The clean-context reviewer gets the package and answers one line per finding: step id, path, checklist item, what is wrong, the fix, severity (`required`, `important`, `nice`). It looks at the screens before reading the script. Full review on the first version and before calling the demo done; in the middle rounds, only the steps that changed.

1. For each screen, before seeing its name: which product is this? Wrong or hesitant: the screen is not recognizable.
2. Reading only the step titles in order: does the story of the process come through?
3. Do the chapter names tell an arc from the request to the result?
4. Is the ring on the thing the narration talks about?
5. Is everything the narration states visible on the screen?
6. Is the sentence clear to someone who never saw the process? A technical term outside the note?
7. Does the note talk about what is on the screen now, not a neighbor step?
8. Does the step bring a new idea? Would it be missed?
9. In transformation and classification steps: looking at the beats, is it clear what the agent did and why?
10. In decisions: does the "why" tell the cause, or only repeat the conclusion?
11. Does any screen compete with the ring? Can a screen color be mistaken for the focus or for "Sua vez"?
12. Does the same thing appear under two names?
13. In rewritten lines: can the viewer link the Memory line to the source?
14. Does any sentence present a search without findings as a deduction, or the reverse?
15. Does any sentence make the viewer calculate or guess?
16. Is each "Sua vez" a real decision of the process, with plausible options?
17. Does the consequence of each option teach something?
18. Read whole, is each path a coherent story? Does the step after a branch make sense coming from each branch?
19. Do the example's names, numbers and files match from one screen to the next?
20. Does the end show the real result of the process, clearly as the end?
21. Is each limit exception justified?
22. On the 390 shots: does the story still come through?
