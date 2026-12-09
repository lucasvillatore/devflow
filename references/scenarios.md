# Test scenarios

The contract of the manual test scenarios of a workspace: what `write-scenarios` and `run-scenarios` do, what `scripts/scenarios.py` (`devflow scenarios <command>`) stores and enforces, and what the two judging agents receive. The script remembers, refuses what is incomplete and calculates; the agents decide only what needs judgement.

## Terms

- **Item**: one statement collected from a source (the Issue in the tracker, the workspace). Scenarios are written from items.
- **Scenario**: one manual test: a precondition, steps, a list of **expected** results, the queries that check the data, and the kinds of evidence each expected result needs.
- **Round**: one execution of a scenario with its evidence and its verdict. Rounds are only appended.
- **Challenger** (`scenario-challenger`): judges the scenarios when they are written. **Judge** (`scenario-judge`): judges the result of a round. Both are subagents with a clean context that receive only a **brief** the script writes.
- **Executor**: the session running `run-scenarios`. It drives the screen (Claude in Chrome by default) and never judges.
- **Rule of judgement**: a statement the judge must apply (for example "behavior equal to the legacy one is not a defect of this Issue").

## Where it lives

`<workspace>/scenarios/` (this folder name is the same in every language):

| Path | What | Written by |
| :-- | :-- | :-- |
| `scenarios.json` | the registry, `"type": "Scenarios"` | the script only (a hook blocks edits) |
| `scenarios.md` (`cenarios.md` in pt-BR) | the scenarios for people, generated | the script |
| `report.md` (`relatorio.md` in pt-BR) | the test report, generated | the script |
| `briefs/` | one file per brief handed to an agent | the script |
| `evidence/<ID>/r<N>/` | the evidence of round N of a scenario | the script copies files in; the folder itself is not guarded |

Values stored in the registry (statuses, kinds, verdicts) are in English; the generated pages follow the configured language.

## The registry

```json
{"type": "Scenarios", "version": 1,
 "collections": [{"at": "...", "sources": ["jira", "planning", "task:2-x.md"], "new": 12, "changed": 0, "removed": 0}],
 "items": [{"id": "i1", "source": "jira:description", "text": "...", "hash": "...",
            "class": null, "reason": "", "state": "current", "split_from": null}],
 "rules": [{"id": "r1", "text": "...", "item": "i3", "origin": "item"}],
 "tools": [{"id": "db", "kind": "db", "command": "dbq <project> <env> <name>", "probe": "dbq <project> <env> <name> -e \"SELECT 1\"",
            "check": {"at": "...", "ok": true, "by": "script", "detail": ""}}],
 "scenarios": [{
   "id": "CN-01", "group": "A", "title": "...", "kind": "happy",
   "purpose": {"goal": "Ensure the server refuses a file that is not an image",
               "validates": [{"text": "the refusal, with the right message", "expected": ["e1"]}]},
   "items": ["i4"], "precondition": {"text": "...", "queries": ["q1"]},
   "steps": ["..."],
   "expected": [{"id": "e1", "text": "...", "evidence": ["screen", "db"]}],
   "queries": [{"id": "q1", "tool": "db", "command": "<the full command, parameters resolved>", "wait": {"seconds": 0, "retries": 0}}],
   "effect": false, "depends_on": [], "leaves": "",
   "challenge": [], "review": {"status": "pending", "at": null, "note": ""},
   "stale": false, "history": [], "rounds": []}],
 "untestable": [{"items": ["i9"], "reason": "..."}],
 "questions": [{"id": "k1", "scenario": "CN-01", "text": "...", "answer": null}],
 "authorization": null,
 "notes": [], "findings": []}
```

- `items[].source`: `jira:title`, `jira:description`, `jira:comment:<n>`, `jira:link:<KEY>`, `issue` (index.md), `planning`, `task:<file>:criterion:<n>`, `task:<file>:decision:<n>`, `review:<folder>:<point>`, `invariants:<statement>`. `class`: `testable`, `rule`, `context`, `out-of-scope`. `state`: `current`, `changed`, `removed` (set by a later `open`).
- `scenarios[].purpose`: why the test exists, in plain language and in the configured language. `goal` is one non-empty sentence; `validates` is a non-empty list of points, each with a non-empty `text` and the `expected` ids that prove it. The script refuses a point without expected ids, a point citing an unknown id, and an expected id that no point cites; the challenger judges whether the expected results really prove the point. Only a new scenario or one whose definition changes needs a purpose: a scenario written before the field exists keeps working (`pending` asks `write the purpose of <ID>`), and when a purpose is present its links are always checked. `record` with the same definition plus a valid `purpose` on a scenario without one only fills it: review, challenges, rounds, history and the group's passes stay. Changing an existing purpose is a change of definition like any other.
- `scenarios[].kind`: `happy`, `error`, `regression`, `observe` (no agreed result: the result feeds a decision of the user).
- `expected[].evidence`: any of `screen` (a screenshot), `network` (request and response, no cookies or tokens), `db` (query output before and after), `log`, `file` (the test file used), `page-text` (text or DOM read from the page).
- `tools[].kind`: `db`, `cloud`, `log`, `screen`. A tool with a `probe` is checked by the script; a connector (a log or browser MCP) is checked by the agent and recorded with `"by": "agent"`.
- `depends_on` means "must have been executed in this version", never "must have passed".
- The script also keeps `gaps`, `passes` (per group), `facts_for` and `discarded` at the top, `base` and `reset` in a scenario (the first round that counts for the current definition; where the inconclusive count restarts), and `queries` in a round (`{"q1": {"before", "after", "judge", "diff"}}`). The `db` evidence kind is satisfied by the queries' "after" run, not by a file.
- A round: `{"n": 1, "version": "...", "opened_at": "...", "executor": "claude", "evidence": [{"name": "01-screen.png", "kind": "screen", "sha256": "...", "size": 0, "at": "...", "source": "script", "expected": ["e1"]}], "facts": {}, "claims": [], "deviations": [], "waiting": null, "received": [], "brief": null, "verdict": null}`.
- A verdict: `{"at": "...", "items": [{"expected": "e1", "result": "passed", "reason": "...", "remark": "", "missing": [], "evidence": ["01-screen.png"]}], "result": "<computed>", "queries": ["extra commands the judge ran"]}`.

### Status of a scenario (computed, never stored)

| Status | When |
| :-- | :-- |
| `draft` | written, not yet through the challenger, or sent back (by the challenger, the user or an `invalid` verdict) |
| `to-review` | the challenger has nothing open on it; waits for the user |
| `ready` | the user approved it |
| `running` | a round is open without a final verdict (includes an `inconclusive` round being collected again) |
| `waiting-user` | a step only the user can do, or three inconclusive rounds |
| `passed`, `passed-with-remark`, `failed` | the last round's verdict |
| `recorded` | an `observe` scenario whose observation is proven |

`stale` (an item of it changed) and `previous-version` (passed in an earlier version) are flags shown on top of the status.

Result of an expected item: `passed`, `passed-with-remark`, `inconclusive`, `failed`, `invalid` (the scenario is wrong, not the product), `recorded` (observe only). The result of the round is the worst of its items: `failed` > `invalid` > `inconclusive` > `passed-with-remark` > `passed`; an `observe` scenario accepts only `recorded` and `inconclusive`.

## Commands

Every command is `devflow scenarios <command> --workspace <workspace>`. Text never goes in arguments: JSON on stdin with `--input -` or a file. A refused command writes nothing and lists every error. Every write regenerates `scenarios.md`. Writes take a lock on the registry.

### Writing

| Command | What it does |
| :-- | :-- |
| `open [--issue-file <file>]` | Collects the sources and splits them into items. The workspace is read by frontmatter `type` (`Issue`, `Task` with its criteria and decisions, `Review`, `InvariantsPack`); the tracker Issue comes in a file `{"key", "title", "description", "comments": [{"author", "body"}], "links": [{"key", "title", "description"}]}` that the skill fetches. Run again, it compares by hash: new and changed items become pending, removed ones are marked, and every scenario of a changed or removed item gets `stale`. Prints the items. |
| `classify --input` | `[{"item": "i1", "class": "testable", "reason": "...", "split": ["...", "..."]}]`; `reason` is required for `context` and `out-of-scope`. `split` replaces an item with several. `rule` items become rules of judgement. |
| `record --input` | `{"scenarios": [...], "rules": [...], "tools": [...], "untestable": [...]}`, upsert by id. Refuses: a new or changed scenario without a `purpose`, or with one whose links are wrong; a scenario without items, steps, expected or evidence kinds; an unknown item, query or dependency; an evidence kind with no tool that can produce it; an item that is not `testable`; a `db` evidence kind without a query; a query that is not read-only or has no `LIMIT` (for SQL); a dependency cycle. A scenario that already has a round is changed only with `"revise": true`: the earlier definition goes to `history`, the review returns to `pending`, the rounds stay. A scenario without a `purpose` that is sent again with the same definition plus a valid `purpose` is only filled (no `revise`, nothing else changes); the summary counts the purposes filled. |
| `brief --challenger --group <G>` | Refuses while an item is unclassified. Writes the challenger's brief (the items, the scenarios of the group, the rules, the tools sheet) and prints one line, `brief: <absolute path>`: the exact prompt for the agent. |
| `challenge --input` | Run by the challenger: `{"verdicts": [...], "gaps": [{"items": [...], "text": "..."}]}`. Per scenario: `{"scenario", "verdict": "keep\|rewrite\|discard\|question", "origin": "decided\|fact\|new-question", "basis": "...", "replace": {fields}, "question": "..."}`. `rewrite` and `discard` with origin `decided` or `fact` are applied; `new-question` becomes a question for the user; a gap is pending until a scenario or an `untestable` covers it. A scenario rewritten by the challenger counts as challenged; one written again by `record` needs a new pass. At most three passes per group; `record` on a scenario of the group starts the count again. `discard` removes the scenario and its items show up again as uncovered. |
| `review --input` | The user's review: `{"approve": {"groups": [], "ids": [], "except": []}, "return": [{"id", "note"}], "answers": [{"question", "answer"}], "rules": {"accept": ["r2"], "reject": ["r3"]}}`. `rules` accepts or rejects a rule of judgement a judge proposed; until accepted it is left out of the briefs. Approving refuses a scenario still `draft` or with an open question. |
| `pending` | What is missing, in order: unclassified items, testable items without a scenario or `untestable`, scenarios without a purpose (`write the purpose of CN-01`), groups not challenged, gaps, questions, scenarios to review; then, for the run: tools not checked, scenarios without a final verdict, scenarios waiting for the user. One line per open thing and exit 1; with nothing pending, the line `nothing pending` and exit 0. |

### Running

| Command | What it does |
| :-- | :-- |
| `tools [--check] [--input]` | `--check` runs each `probe` and records ok or the error. `--input [{"tool", "ok", "detail"}]` records what the agent checked for a connector. Prints the tools sheet: tool, command, state, the scenarios that depend on it. A scenario whose tool failed is skipped by `next`; the others go on. |
| `authorize --input` | `{"environment", "version", "covers": "...", "still_asks": ["..."]}`, once per version. `version` is the commit or deploy under test. A new version flags every passed scenario `previous-version`. |
| `next [--scenario <ID>]` | Refuses without an authorization: a round always carries the authorized version. Picks the next `ready` scenario, or one whose last round was `inconclusive` (a new round is opened for it): not stale, tools ok, dependencies executed in this version, and, for an `effect` scenario, not named in what the authorization still asks. Runs the precondition queries and the "before" queries, opens the round and its evidence folder, and prints the scenario with what to collect. Warns when a dependency failed. Refuses to open a second scenario while one is running without `--scenario`; with `--scenario` it also reopens a failed or `previous-version` scenario. |
| `evidence --scenario <ID> --input` | `{"add": [{"file": "/path", "kind": "screen", "expected": ["e1"], "caption": "..."}], "declared": [{"name", "kind", "size", "sha256", "why"}], "facts": {"url", "at", ...}, "claims": ["..."], "deviations": [{"step", "did", "why"}], "after": true}`. Copies each file into the round as `NN-<kind>.<ext>`, with its sha256; masks cookies, authorization headers and tokens in `network` text; `caption` and `claims` are stored as the executor's claims; `after` runs the queries again (waiting and retrying as each query says) and stores the output and the difference. |
| `wait --scenario <ID> --input` | `{"tried": "...", "blocked_by": "...", "ask": "..."}`: a step only the user can do. Both `tried` and `blocked_by` are required. `resume --scenario <ID>` puts it back, and after three inconclusive rounds starts the count again. |
| `brief --judge <ID>` | Refuses while an evidence kind an expected item needs is missing, listing what to collect (this never reaches the judge). Otherwise checks each sha256, runs the queries again, and writes the judge's brief: the scenario, its items, the rules, the facts, the evidence list, the claims marked as claims, the deviations, the tools sheet, what was missing in the earlier round (never the earlier verdict), and the facts other judges addressed to this scenario. Prints the exact prompt for the agent. |
| `verdict --scenario <ID> --input` | Run by the judge: `{"items": [...], "queries": [...], "facts_for": [{"scenario", "text", "evidence"}], "notes": [{"text", "evidence"}], "rule": "a rule of judgement to propose"}`. Requires a round with a judge brief, a result and a reason per expected item, `missing` for `inconclusive`, `remark` for `passed-with-remark`, `observed` and evidence for `failed`. Calculates the round's result; the third `inconclusive` sets `waiting-user`; `failed` writes a finding and warns on dependents; `invalid` sends the scenario back to `draft`; a proposed rule is pending until the user accepts it in `review`. |
| `note --input` | `{"by": "executor", "scenario": "CN-04", "text": "...", "evidence": []}`: something seen outside the scenario. Never blocks; goes to the report. |
| `report` | Writes the report: counts per status, failed with expected, observed and evidence, remarks, observations to decide, notes, untestable, what waited for the user, and what is still pending. |
| `show --scenario <ID>`, `status` | One scenario whole; the counts per status. |

## Module interface

`scripts/kanban.py` imports `scenarios` and uses: `STATUSES` (the list above, in column order), `find(workspace)` (the registry path or `None`), `load(path)` (the registry), `status(registry, scenario)` (one of `STATUSES`), `flags(registry, scenario)` (a list of `stale`, `previous-version`), `last_result(scenario)`.

## What the hooks enforce

- `scripts/task_guard.py`: the files of `<workspace>/scenarios/` outside `evidence/` are written only by `devflow scenarios`.
- `scripts/scenario_guard.py` (PreToolUse):
  - a shell command that runs `scenarios verdict` or `scenarios challenge` is refused outside a subagent (no `agent_id` in the payload), and when the payload names the agent type, it must be the judge or the challenger;
  - an `Agent` call for `scenario-judge` or `scenario-challenger` is refused unless its prompt is exactly `brief: <absolute path of a file in scenarios/briefs/>`.

What no hook enforces stays a rule of the agent: the judge has a shell (it needs the query tools), so not reading the rest of the registry is its rule.

## Rules for the agents

### Challenger

For each scenario of the brief:
1. **Purpose**: does the goal follow from the items? Does each `validates` point really get proven by its expected results (the script guarantees the links exist, not that they prove it)? Is there an expected result that does not serve the goal? That asks for a split. It may rewrite `purpose` through `replace`.
2. **Faithful**: does each expected result follow from its items?
3. **Can fail**: which concrete defect would make it fail? None means it tests nothing. For `observe`, ask instead which decision of the user the observation feeds.
4. **Observable**: does the evidence asked prove the expected result without interpretation? Is every evidence kind producible with the tools of the sheet?
5. **Executable**: can the executor do every step in the browser without the user? A native file dialog, a login or anything outside the page asks for a rewrite into something checkable (the field's attribute, the server's answer).
6. **Gaps**: looking at the items, is a refusal, a limit or a regression missing, or an item classified wrong? Expected results with different preconditions ask for a split.

Every verdict other than `keep` has an origin: `decided` (a recorded decision or item answers it, cited), `fact` (the code or the data proves it), `new-question`.

### Judge

1. Read the brief and nothing else of the workspace. Run the tools sheet's probes first; when one a needed evidence depends on fails, return blocked (no verdict).
2. For each expected item, judge from the evidence and the queries run now, never from the executor's claims. A claim with no evidence behind it is `inconclusive`, with what is missing.
3. Apply the rules of judgement. Behavior equal to what existed before the change is a remark, not a failure.
4. A deviation in the steps is judged: does the evidence still prove the expected result?
5. When the expected result itself contradicts its items, the result is `invalid`. The purpose in the brief is context only: the verdict stays per expected result, and `invalid` never means the goal is wrong.
6. Something seen that belongs to another scenario goes in `facts_for`; something outside every scenario goes in `notes`.

### Executor

- Claude executes. The user is asked only when a step cannot be done from the browser, after trying another way and recording it (`wait`); what waits is left to the end, all together.
- One scenario at a time. Something seen outside it is a `note`; do not follow it.
- Ask for objective evidence (a screenshot, the response) instead of interpreting what the screen "seems" to show.
- Before saving a form, keep the network log; a redirect loses the request.
- Never store cookies or tokens. Capture requests with a hook that records method, URL, parameters, status and body only.
- A browser tool's upload limit, a modal that closes on Esc, a page that asks to confirm leaving: record what happened as a deviation and go on. What is specific to one product belongs in the repository profile of the Vault.
