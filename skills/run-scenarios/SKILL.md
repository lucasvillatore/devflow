---
name: run-scenarios
description: (Experimental) Execute the approved manual test scenarios of an Issue, one at a time, in the browser (Claude in Chrome) - the script opens each round, gathers the evidence and runs the data queries, a clean-context judge gives the verdict for each expected result - until nothing is pending, then write the test report. Resumable in a new chat. Use when the user asks to run or execute the test scenarios, or to test an Issue in staging, after write-scenarios.
argument-hint: "<ISSUE-KEY or workspace name> [scenario ID]"
---

# Run scenarios

**Experimental**: the user is still testing it. End by asking what was useful.

Claude executes the scenarios the user approved, in the browser; the script remembers, collects and calculates; a clean-context judge decides each result. This skill never fixes code, never moves a Task, never comments on the tracker or the pull request: a bug is described with its evidence in the report.

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (`<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Talk to the user in the configured language. Read `<plugin>/references/scenarios.md` in full. Every command below is `devflow scenarios <command> --workspace <workspace>`; text goes as JSON on stdin (`--input -`). Without a registry or without approved scenarios, say so and point to `/devflow:write-scenarios`.

**Resumable.** All state is in the registry. In a new chat, run `pending` and `status` and go on from there: nothing depends on this conversation.

## Steps

1. **Tools.** `tools --check` runs the probes of the database and cloud tools. For the connectors the script cannot probe (the browser, a log connector), check them yourself and record the result with `tools --input -` (`[{"tool", "ok", "detail"}]`). Load the browser tools as the Claude in Chrome instructions of the session require (one `ToolSearch` call, then a new tab). Show the user the sheet: tool, state, and the scenarios that depend on each. Without a tool, only the scenarios that depend on it stop; the others go on.
2. **Authorization, once per version.** Ask the user for: the environment, the version under test (the commit or deploy), what it covers (for example "save and publish test products in staging") and what still asks (downloads, anything outside the environment, other people's data). Record it with `authorize --input -`; `next` refuses to open a round without it. A new version makes earlier passes `previous-version`.
3. **Loop** until `pending` lists nothing for the run:
   1. `next` picks the next ready scenario, runs the precondition and "before" queries, opens the round and prints what to collect. A warning that a dependency failed is yours to read, not to skip.
   2. **Execute the steps in the browser**, as written. Collect the result; do not interpret it.
   3. `evidence --scenario <ID> --input -`: `{"add": [{"file", "kind", "expected": ["e1"], "caption"}], "declared": [], "facts": {"url", "at"}, "claims": [], "deviations": [{"step", "did", "why"}], "after": true}`. Files by kind: a screenshot (`screen`), the request and response (`network`), the page text (`page-text`), the test file used (`file`). `after: true` runs the queries again. What you saw yourself goes in `claims`: a claim to the judge, not proof. Every difference from the steps is a `deviation`.
   4. `brief --judge <ID>`. If it lists missing evidence, collect it, send it with `evidence` again and repeat this step (the judge never sees that list). Otherwise it prints one line, `brief: <path>`.
   5. Start the `devflow:scenario-judge` agent with exactly that line as its prompt: no other text, no summary of what happened (a hook refuses anything else, and your conclusion must not reach the judge). It records the verdict itself.
   6. `show --scenario <ID>` reads the result the script recorded. Do not argue with it. `failed`: keep it for the answer and go on. `invalid`: the scenario went back to `draft`; say so. `inconclusive`: `show` lists what is missing; `next --scenario <ID>` opens a new round, collect only that and go through evidence, brief and judge again (three in a row send it to the user).
4. **When a step truly cannot be done** from the browser: try another way first, then `wait --scenario <ID> --input -` with `{"tried", "blocked_by", "ask"}` (the script requires `tried` and `blocked_by`). Go on to the next scenario; do not stop to ask.
5. **Anything seen outside the scenario** is a `note --input -` (`{"by": "executor", "scenario", "text", "evidence"}`). Never follow it.
6. **What waits for the user**: when the loop ends, ask for all of it together (each `wait` and each scenario in `waiting-user`). After the user does a step, `resume --scenario <ID>` and continue the loop.
7. **Report.** `report` writes the test report in the workspace. Answer in a few lines: counts per status; each failed scenario in one line (goal, expected, observed); remarks; `observe` results the user must decide; notes; untestable items; what is still pending. Then ask what was useful.

## Executor rules

- One scenario at a time.
- Ask for objective evidence (a screenshot, the response), not what the screen "seems" to show.
- Before saving a form, keep the network log: a redirect loses the request. Record method, URL, parameters, status and body only; never cookies or tokens.
- A browser tool's upload limit, a modal that closes on Esc, a page that asks to confirm leaving: record what happened as a deviation and go on. What is specific to one product belongs in the repository profile of the Vault.
- What the authorization covers is done without asking; what it lists as "still asks" is asked before, not after.
- Never write to a database: data queries belong to the script and the judge.
