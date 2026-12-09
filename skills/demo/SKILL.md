---
name: demo
description: (Experimental) Build an interactive demo of a process an agent performs - one self-contained HTML file where the viewer clicks Next and watches it like a screen recording - the request in a terminal, recognizable screens of the tools (pull request, tracker issue, code diff, log search), facts flying into a Memory panel, decisions with their reasons, choices the viewer makes, and the real result at the end. The skill writes the script and the screens; a fixed engine plays them and a check measures every path in headless Chrome. Use when the user wants to show or explain how a process or a skill works, step by step, to people who never saw it.
argument-hint: "<the process to show, in plain words> [workspace name]"
---

# Demo

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Talk to the user in the configured language.

**Experimental**: the user is still testing it.

Read `<plugin>/references/demo.md` before writing anything: it is the contract (the script format, the closed vocabulary of moments, the screen contract, the limits, the checks, the final review checklist).

**Code by default.** Everything mechanical is done by `devflow demo`: the folder, the validation, the state of every point, the build, the measurements, the shots, the reviewer's package, the check of the reviewer's answer. This skill keeps only judgment: what the process is, where it is cut into steps, what each step shows, how each screen looks, whether a sentence is clear. Never argue with the check: fix what it points at, or change a limit the user asked to change.

You never write JavaScript and never edit the engine (`templates/demo/`). A moment the demo needs and the vocabulary lacks: say so, ship the demo without it, and offer an issue on the plugin.

## Steps

1. **Workspace.** From the argument, or the one already used in this session (`<plugin>/references/workspace.md`). None: ask for a short name. The demo lives in `<workspace>/demo/` (a second demo in the same workspace: `demo-<name>/`). An existing `demo/` with a `script.json` is a new round of that demo: read `rounds.md` and go to step 7.

2. **Interview, one round.** Ask everything at once, numbered, each with your recommendation (`<plugin>/references/interview.md`):
   - **the process**: what starts it (the request typed in the terminal), what the agent does in order, and the real result at the end;
   - **the screens and tools** the agent opens, in the order it opens them. Look in `<vault>/devflow/demo/screens/` for screens already drawn and offer to reuse them;
   - **the example**: invented by default (names, numbers, files that tell the interesting case from start to end); a real one only if the user asks;
   - **where the viewer decides** ("Sua vez"): the real decision points of the process, and what each option leads to;
   - **the language** of the texts (default: the configured one).
   Then stop and wait. Write the answers to `<workspace>/demo/rounds.md` under `## Round 0`.

3. **Skeleton.** `devflow demo init --dir <workspace>/demo --lang <lang>`. It creates the folder and a skeleton `script.json`.

4. **Script and screens: a first version, fast.** The goal is something the user can see, not something perfect.
   - Cut the process into 15 to 20 steps per path, one idea each, in chapters that tell the arc from the request to the result. The first step is the terminal with the request; the last one is the result.
   - For each step, pick the layout (a screen alone, a screen with the Memory, the Memory alone) and the moments from the vocabulary: the collect when something goes from a screen to the Memory, the decide when the agent concludes, with its evidence and its "why", the classify when it sorts items.
   - Narration: one short sentence in plain words (the engine adds the place); the technical term goes in the note. Keep the source's own words in Memory lines; mark `rewritten` when they differ.
   - Put the example's facts in `values` and use `{{key}}` in screens and texts; declare `names` (one name per thing) and `technical_terms`.
   - Draw each screen as an HTML fragment that looks like the real tool (layout, density, colors of states), with the marks the contract lists (`data-target`, `data-line`, `data-secondary`, `data-initial`, `data-copy`, `data-expand`). No logo, no image. Copy reused screens from the Vault into `screens/` and adapt them.

5. **Check until clean.** `devflow demo check --dir <workspace>/demo --static` after each batch of edits, until it reports 0 errors; then `devflow demo check --dir <workspace>/demo` (builds the page and measures it in headless Chrome). Fix every failure it lists. A limit the user asked to change goes in `limits`; a single step over a limit goes in `exceptions` with its reason. Without Chrome the report says that nobody saw the demo: tell the user plainly, and from then on the user is the eyes (step 8 asks them to look at every step).

   With a real example: `devflow demo secrets --dir <workspace>/demo` (add `--domain` for the company's internal domains), show the list and change what the user marks before going on.

6. **Final review, clean context.** `devflow demo package --dir <workspace>/demo` (on the first version and before calling the demo done; in the middle rounds add `--changed`, so only the steps that changed are reviewed). Start a subagent with a clean context: give it only the path of `<workspace>/demo/check/review-package/package.md` and ask it to follow it (it looks at the screens before reading the script, answers the checklist in JSON lines into a file). Then `devflow demo review-answer --dir <workspace>/demo --input <that file>`: a refused answer goes back to the reviewer with the error. Fix every `required` and `important` finding, run step 5 again, and say how many `nice` ones were left and why.

7. **Show it.** `devflow demo build --dir <workspace>/demo --open`. Tell the user in two or three lines: the number of steps per path, the chapters, the choices, the exceptions with their reasons, and what the review fixed. Then ask what they see, naming the things only they can judge: the pace (slow, normal, fast), whether each "why" convinces, whether each screen looks like the tool they use, whether the choices are real decisions.

8. **Rounds.** Write each reaction to `rounds.md` under `## Round N`, in the user's words, with what you changed. Turn each reaction into a change of the script or the screens and go back to step 5 (the review with `--changed`). When a reaction is a general rule (it would hold for any demo, like "show the action, not only the result"), offer to propose it for `<plugin>/references/demo.md`; when it is about how this team's tools look, offer to save the screen to the Vault.

9. **Done.** When the user approves, run the full review once more (step 6 without `--changed`), then offer to save the new screens to `<vault>/devflow/demo/screens/` for the next demos (only generic content: the example's values stay in `values`, not in the screen). The file to send to the team is `<workspace>/demo/demo.html`. Publish it as an Artifact only if the user asks.
