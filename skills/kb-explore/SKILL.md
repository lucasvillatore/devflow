---
name: kb-explore
description: (Experimental) Absorb the product knowledge that already exists in the code into the knowledge base by mapping a journey end to end - from a starting point and a short explanation, a breadth-first search through entry points across repositories (routes, screens, queue consumers, jobs) on the latest code of the default branch, one tracer agent per node, until the goal, a stop condition (--until, --max-depth) or the scope ends, optionally with a focus or comparing flows that update the same thing - then a review page, product first: a clickable diagram of the journey's steps with rules to tick, concepts to rename and link to the base, questions and gaps, plus the animated search where branches can be cut. kb-journey turns the review into the base.
argument-hint: "<starting point> no <repository> - <short explanation> [--until \"<condition>\"] [--max-depth N] [--stop-repo <repo>] [--skip-kind <kind>] [--focus \"<what to look for>\"] [--compare \"<flow A start>\" \"<flow B start>\" --target \"<what they update>\"] [--scoped <repo> ...] [--name <workspace>]"
---

# Explore a journey

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Write in the configured language. The script is `devflow journey-graph`. Read `<plugin>/references/exploration.md`: the files of an exploration and their formats.

**Experimental**: the user is still testing how to prune and how much to explore. End by asking what helped and what did not.

The point is to absorb the product knowledge that already exists in the code into the base. The search is breadth-first, one level at a time: a **node** is an entry point of the flow (a route, a screen, a queue consumer, a job, a command), never a file or a function; an **edge** is what leads from one to the next (an HTTP call, a message, an event, a write another system reads, a job scheduled, a screen opened). The script keeps the graph, decides what is expanded and renders the page; the `journey-tracer` agent reads the code of one node; you run the loop and write the journey for review. This skill never writes the knowledge base.

## 1. Input

Collect in one question only what is missing:

- **Starting point**: the entry point and its repository (the name in `<vault>/local/projects.json`, see `references/projects.md`).
- **Explanation**: one or two sentences of what the person is trying to do; it is also how the goal is recognized.
- **Journey title**: suggest one from the explanation.
- **Mode**: `open` (the default: explore everything reachable; you have autonomy, only systems outside the company stop the search) or `scoped` (a list of repositories, or the repositories of one business context of the base; the search stops 2 hops in a row outside it, and at 80 nodes).

Optional, only when the user gives them (never ask for them):

- **Stop conditions.** `--until "<condition>"`: a business condition; the search does not go past the node where it happens (the tracer judges it). `--max-depth N`: hops from the start. `--stop-repo <repo>`: reaching that repository ends the path there. `--skip-kind <kind>`: never enter nodes of that kind (e.g. `queue`).
- **Focus.** `--focus "<what to look for>"`: besides the business, every tracer records what each node does with it (e.g. "where X and Y are written and what can make them differ"), with evidence.
- **Compare flows.** `--compare "<start of flow A>" "<start of flow B>" ... --target "<what they update>"`: one search from several starts at once, to explain how flows that update the same thing differ. Each start is a flow (`A`, `B`... or the names the user gives).

Examples:

```
/devflow:kb-explore POST /cart no loja-api - cliente compra um produto --until "o pedido for faturado"
/devflow:kb-explore POST /cart no loja-api - cliente compra um produto --max-depth 10 --skip-kind queue
/devflow:kb-explore consumidor order.created no pedidos - pedido criado --focus "onde o status do pedido é gravado e o que pode fazer o pedido e o faturamento divergirem"
/devflow:kb-explore --compare "PUT /price no catalogo" "job import-prices no precos" --target "preço do produto" - dois fluxos atualizam o preço e um deles está errado
```

## 2. Workspace and page

Find or create the workspace (`references/workspace.md`; suggest a name like `explore-<journey slug>`). The exploration has its own folder, `<workspace>/exploration/<journey slug>/` (folder name in the configured language, e.g. `exploracao/`), so two explorations, in this session or in another one at the same time, never share files.

- `graph.json` exists there: show `devflow journey-graph status` and ask whether to resume it or start another with a different slug. Never delete it.
- Otherwise: `devflow journey-graph init <folder>/graph.json --title ... --explanation ... --label ... --repo ... --kind ... --mode open|scoped [--scope <repo> ...] [--until ...] [--max-depth N] [--stop-repo ...] [--skip-kind ...] [--focus ...] [--target ...]`. Comparing flows: `init` with `--flow A` for the first start, then `devflow journey-graph start <graph> --flow B --label ... --repo ...` for each other one.

**The page** is an Artifact (preferred) or, when the Artifact tool is not available or the user declines it, a local HTML file. No server runs.

- **Artifact.** Render it to a fixed path in this session's scratchpad directory (the Artifact tool publishes from there): `devflow journey-graph render <graph> <scratchpad>/explore-<graph id>.html`. Publish that path with the Artifact tool on the first time with `capabilities: {"db": {}}` (where the page keeps the user's cuts and review); every later publish uses the same path (same URL) and omits `capabilities`. Record the URL: `devflow journey-graph link <graph> <url>`. Its data lives in two documents of the artifact's database, collection `explore`: `cuts` (`{"ids": [...]}`, the whole set of cut nodes) and `review` (format in `references/exploration.md`), read with the `ArtifactData` tool (load it with ToolSearch the first time).
- **Local.** `devflow journey-graph render <graph> <folder>/page.html --open`: cuts and the review stay in the user's browser, and a "Copy review" button gives them to paste in the conversation.

Publish it right after `init` and tell the user the link and that they can **cut a branch** there at any time (select a node, "Cut branch"): the node and everything reachable only through it leave the search. Every node has a number (`N7`) and every step of the journey an identifier (`P3`), shown on the page, so the user can also ask in the conversation: "cut N7" (`devflow journey-graph prune <graph> N7`), "merge P3 and P4" (step 4).

Find the base (`references/kb-process.md`, "Finding the base") and check whether the journey already exists (`devflow kb-search --base <base> --text "<subject>"`); say so if it does: the exploration will point to it, not replace it.

## 3. The loop, one level at a time

Repeat until `devflow journey-graph next <graph>` returns `[]` (cut nodes never come back in it):

1. **Cuts and progress.** Artifact: read the `explore/cuts` document; when it exists, apply it with `devflow journey-graph prune <graph> <ids...> --exact` (an empty list undoes every cut). Local: apply what the user pasted. Then print `devflow journey-graph status <graph>` (one line).
2. **Repositories, on the latest code.** For each repository of the level, run `devflow journey-graph checkout <graph> <name>`: it fetches the default branch (`branch` in `<vault>/local/explore.json`, else the remote's default) and puts its latest commit in a worktree of this exploration, next to the clone; the user's clone (its branch, its uncommitted work) is never touched, and two explorations never share a worktree. Read the code only in the path it returns. Exit 3: it could not fetch: **no access** (step 4), with the reason.
   For a repository not in `local/projects.json` (exit 1), read `devflow journey-graph policy` once. It comes from `<vault>/local/explore.json` (this machine only; `{"clone": "ask|auto|never", "clone_root": "", "host": "", "org": "", "branch": ""}`, every field optional): without the file, `clone` is `ask`, `clone_root`, `host` and `org` come from the repositories already in `local/projects.json`, and `branch` is the remote's default.
   - `never`: **no access**, with the reason.
   - `ask`: ask once per level, listing all the unknown repositories together with the URL the script would use; clone the ones the user accepts.
   - `auto`: clone without asking.
   Clone with `devflow journey-graph clone <name>` (it records the folder in `local/projects.json`; exit 3 means git could not reach it: **no access**), then `checkout`. A node whose `repo` is `null` (the tracer could not tell who serves it): in `open` mode, look for it in the other repositories of `local/projects.json` with one `grep` of its label; still unknown, **no access** with the reason "repository unknown".
3. **Tracers.** Start one `devflow:journey-tracer` agent per node with a worktree, in parallel (at most 6 at a time), each with: the journey title and explanation, the stop condition, focus and target from `graph.json` (when set), the node (`id`, `label`, `kind`, `repo`, `reason`, `evidence`, and its `flows` when flows are compared), the worktree path, the repository's profile path when it exists (`<vault>/devflow/projects/<name>.md`), the base path and its language, `<plugin>`, and the output file `<folder>/results/<node id>.json`.
4. **Merge.** For each node of the level, run `devflow journey-graph add <graph> <result file>`. A node without a result (no access, or the tracer failed) gets a result written by you: `{"node": "<id>", "status": "no-access", "notes": "<why>"}`. A node the user cut while its tracer ran is ignored by `add`. Merge every node of the level before starting the next one.
5. **Page.** Render again to the same path and republish it (same URL): the Search tab shows the new level.

Do not prune on your own beyond the script's rules: pruning is the user's. If the user asks in the conversation to cut something, use `devflow journey-graph prune <graph> <id> ...`.

## 4. The journey for review

The result is **one review page for the user**, as digested as possible: a clickable diagram of the journey in product words, each step with what to review. It is a working document of the workspace, not base documentation; `/devflow:kb-journey` turns what the user approved into the journey, its rules and terms.

When the frontier is empty, write `<folder>/journey.json` (format in `references/exploration.md`) from `graph.json` and the result files of the nodes not cut, following the base's `.kb/style.md`:

- **Summary and counts** first: what the person wants, who takes part, where it starts and ends; **actors** with one line each.
- **Steps** in product words: no endpoints, queues, tables or class names in a step, a rule or a question. Merge consecutive nodes that are one thing for the person (a route and the job it schedules, when nobody sees the difference); a step is what the actor or the business does, not a hop of the graph. `next` is the main path; `detours` the steps reached only on a variant.
- **Rules** under the step that depends on them, each `new`, `in-base` (with `kb`) or `differs` (both versions in `divergence`, not resolved here), with the business context it belongs to (an existing one with its path, or a suggested name). Group repeated rules. An inference keeps `inferred: true`.
- **Technical** of each step: repository and commit (from `graph.json` `repos`), `file:line`, the edges out.
- **Identifiers.** Step ids follow the order of the path (`s1`, `s2`...): the page shows them as P1, P2... When the user asks in the conversation to merge steps ("merge P3 and P4"), add the merge to the review (Artifact: the `explore/review` document's `merges`, with `ArtifactData` `update`; local: say it to the user to do on the page), never renumber.
- **Findings** (with a focus or a target): under each step, what it does with them, from the tracers' `findings`.
- **Comparison** (flows compared): `flows` on each step, and the `comparison` block: one item per aspect of the target (a field, a rule, a moment) with what each flow does, the evidence, the difference and what the base says. Include aspects where the flows agree. Every difference that is not settled by the base becomes a question ("which flow is right: A, B or neither?") with a recommendation; never decide it.
- **Concepts**: the business things the journey handles, gathered from the tracers' `terms` (the same thing under several code names is one concept). For each, suggest a business name (the base's language and style; never a class or table name), keep the code names, and link it to the base: search by the suggested name and by every code name (`devflow kb-search --text`); an existing term or document is `same`, a close match is `similar` with a question in `questions`, nothing found is `new`. The steps and rules use the concept names.
- **Questions**: every business question in one list, each with a recommendation (`references/interview.md`) and its step; a rule that may be a defect is asked, never assumed.
- **Gaps**: every node not visited (including cut ones), with why and the step where the path stopped. Never present the journey as complete when there are gaps.

Do not invent steps or rules the results do not show.

## 5. Show it

1. Render and republish the page with `journey.json` (it opens on the Journey tab): the summary, actors and counts at the top, the diagram of steps in the middle. Clicking a step shows its rules (tick, reword), concepts (rename, link to the base), questions (answer), the technical detail collapsed, and the buttons to the previous, next and detour steps; "Merge steps" turns several boxes into one (P3+P4, with its own wording, undoable). With flows compared, the Comparison tab shows each aspect side by side for the user to say which flow is right. The Search tab keeps the animated search and the branch cuts; the conditions (until, depth, focus, target) are shown at the top. The Artifact is private; it shows service names of the company, so sharing it is the user's call.
2. Summarize in a few lines: steps found, new rules, rules in the base, divergences, concepts, gaps, the questions to decide, and the link.
3. Next step: the user reviews on the page.
4. When the user says the review is done: Artifact: read `explore/review` and `explore/cuts` with `ArtifactData`; local: take what the user pasted. Write the review to `<folder>/review.json` and apply the cuts (`prune --exact`); a cut made after the journey was written removes those steps from the review. Then `/devflow:kb-journey <journey title>` absorbs what was approved into the base.
5. Remove the worktrees: `devflow journey-graph cleanup <graph>` (the commits read stay recorded in `graph.json`).
6. Ask what helped and what did not (where the search went too far or not far enough, how pruning felt). When the answer is a lasting preference, propose recording it in this skill or in `local/explore.json`.
