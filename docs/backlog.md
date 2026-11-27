# Backlog

Items deferred on purpose, and the v0 Components not built yet. **Priority** is what comes next; everything else waits under **Not prioritized**, in no particular order.

## Priority

### Knowledge gaps and reconciliation (knowledge)

**Problem.** The knowledge base grows one exploration at a time, and each exploration sees only a slice of the domain. The notes are written as if they covered the whole subject, so a partial note reads as complete. Nothing in it says where it holds or what was not seen. A note can be correct and still incomplete in two directions:

- **Width (variants):** the rule holds for one case of a business dimension (seller type, system, channel...), and other cases follow another rule. The dimension itself may not exist in the base yet.
- **Length (where the piece fits):** the journey is only one stretch of a larger journey. Other steps and systems come before and after it, and the note does not say it is a stretch.

The conflict shows up later, when an exploration of a neighbouring slice writes about the same subject and the two versions do not match. **The goal now is to detect gaps, so the base never presents incomplete or wrong information as complete.** Reconciling (merging versions) comes after.

**Model under discussion.** Every statement has three parts: what happens, where it holds (scope) and where it came from (evidence). Today only the first is written. A gap is a scope wider than its evidence. The base should work as a coverage map: the stretches of a larger journey × the values of each dimension, each cell explored or a gap. The existing "To be confirmed" and "Open points" sections cover behavior with no business decision, not coverage.

**Where gaps can be detected** (brainstorm):

1. **Research, code (mechanical):** branches on a type (`if`/`switch`, enums, flags, strategies). Each branch the exploration did not follow is a width gap: "followed A; B and C exist and were not seen". The edges of the flow (who calls it; which queue, event, table or API consumes its output) are length gaps.
2. **Data:** the real values of the field that splits the cases (a `distinct`, read-only, following the database rules) show which variants exist even when the code is generic.
3. **Outline, with the user:** for each known dimension, "does this hold for every value, some, or unknown?".
4. **Writing:** each note states where it holds and what was not verified.
5. **Review:** flag universal statements whose evidence covers one path only.
6. **Use:** when `plan-issue` or `investigate-issue` find code that contradicts the base, it becomes a gap (`retro` already reports missing knowledge).

**Reconciliation, when two versions meet** (later): classify the encounter as the same, a variant (both hold, each in its slice: common trunk plus one branch per value), a contradiction (one is wrong or outdated) or a refinement (the new one details the old). Claude proposes with `file:line` evidence on both sides; the user always decides; a contradiction is never resolved alone. Possible shape: writing (`kb-context`, `kb-journey`) detects and records a pending reconciliation without resolving it, and a reconciliation skill resolves it on demand. Components exchange the pending file and never call each other.

**What the current flow does not do** (checked in `kb-context`, `kb-synthesizer`, `kb-journey`, 2026-11-26). Today it merges within the target context: the synthesizer reads that context in full, applies "one owner per fact" (points to another context instead of duplicating it) and turns divergences between the sources of the same research (code versus README, one repository versus another) into decisions. It does not consolidate with related knowledge elsewhere:

1. **Relations are found by name, not by content.** The synthesizer reads only the indexes of other contexts (title and description). A relation through the same table, event or term under another name goes unseen.
2. **No step compares an existing note with the new research** (same, variant, contradiction, refinement). When the old note is found, the outline only points to it.
3. **Nothing outside the target context is updated.** The writer writes the outline's documents; a rule in another context that should grow stays as it was.
4. **Journeys do not follow.** Rules do not link journeys (on purpose), and nothing walks the backlinks to revisit the journeys that depend on a changed rule.
5. **Knowledge learned during an Issue** (`plan-issue`, `investigate-issue`) reaches the base only when the user asks; `retro` only reports what was missing.

**Decided (2026-11-26): start from journeys.** A journey is explained end to end, and it carries a completeness status that tells the reader whether it is complete or which stretches and variants are still missing. Rules follow later.

**Leanings so far** (to confirm when designing):

- A dimension becomes a glossary term, marked as a dimension, so later explorations ask about it.
- A journey can say it is a stretch of a larger one. A skeleton of the larger journey can exist with its unexplored stretches marked as gaps. The Journey template has no way to say this today.
- Gaps live in the note (for the reader) and in a central register that points to it (the coverage map).
- Known dimensions are a list that drives the questions; the code discovers new ones.
- Variant shape decided per case: sections in one note when only a few steps or rules differ, sibling notes under a common trunk when the path differs almost entirely.

**Open questions:** the journey completeness statuses and what each one requires, the register format, how a scope is written in the frontmatter or body, and which skills change (`kb-researcher`, `kb-synthesizer`, `kb-review`, `kb-verify`, the templates) versus a new skill.

### Autonomous journey exploration (knowledge)

An agent that explores journeys on its own and proposes new knowledge: it follows a journey through the code, finds the stretches and variants not yet in the base (the gaps of the item above) and drafts the notes as proposals. Nothing becomes active without the user. This is how the gap between current system behavior and business rules closes over time: the agent maps, and the people who know the rules confirm, a few short questions at a time, never a batch of documents.

### Knowledge discovery at scale (knowledge)

Not a bottleneck yet, but it will be: with a few dozen notes the agent reads the indexes and finds what it needs; with hundreds it will not, and a skill such as `plan-issue` will use only what it happened to find. Optimize how the relevant knowledge for a task is found. Constraint: the base stays business-only (no tables, events or endpoints) for now, so discovery cannot rely on a technical index yet; the technical layer is a separate, not prioritized item.

## Not prioritized

### Code checked against the base before merge

A guardrail on pull requests that checks the change against the business rules in the base before merge (and, for critical rules, a link between the rule and the test that guarantees it). Later; depends on the base being trusted.

### Engineering knowledge next to product knowledge

The base is product (business) knowledge only, because the product is today's bottleneck: improving engineering does not help while the product is unknown. Later: how engineering knowledge (systems, tables, events, endpoints, the map from a rule to the code) lives with it, since the two are handled differently and serve different readers.

### Knowledge base shared by the team

The base moves to a git repository that the team uses and synthesizes. Decided so far: the knowledge comes as a by-product of the development tools (the more people use them correctly, the more the base knows), validation happens gradually with the people who know the rules, and the first rollout is 3 or 4 people. The user is still designing how the Vault is managed (the base, the personal Issue workspaces and the devflow conventions share it today), after the workflow is tested.

### to-spec, to-tickets and triage (new work on the tracker)

Based on Matt Pocock's skills of the same name, with Jira (from `tracker.md`) in place of his tracker setup. To explore:

- **to-spec**: turn a conversation that already happened (no new interview) into a spec (problem, solution, user stories, implementation decisions without file paths, testing decisions, out of scope) and create it in the tracker as an epic or story.
- **to-tickets**: split a spec or plan into vertical-slice tickets (each crosses every layer, is demoable alone, fits one session), with "is blocked by" links; show the breakdown and iterate on granularity and blockers before creating anything. Tickets are the team's (tracker); Tasks stay internal to an Issue. Flow for new work: conversation → to-spec → to-tickets → each ticket goes through pick-issue → plan-issue.
- **triage**: a state machine for incoming Issues (category bug/enhancement; needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix): check whether it is already built or was rejected before, reproduce the bug, grill if needed, and end with an agent brief, a "we need this from you" comment, or a close with the reason. Useful when the user triages the team's bugs.

Open questions: does the user create epics and stories in Jira, or does that go through the PO (then generate text to paste instead of publishing)? Does the user triage bugs? Mapping of states to Jira statuses or labels, and of "blocked by" to the Jira link type.

### Review fixes (maintenance, independent reviews 2026-11-26)

Two reviews by agents that did not build devflow: 24 findings, then 22. All fixed except:

- **9 of the first review** (medium): `setup.py check` flags any template file the user deleted or renamed, forever, and `apply` brings back the default folders. Leave content folders out of `check` (or record the files created and treat deleted ones as intended).

Structural notes still open: facts copied by hand drift (the workspace contract table is now the single source, read by `overview.py`; Task and log rules live in `references/tasks.md`); skills' use of tools (AskUserQuestion limits, exit codes) has no automated test.

### Visual views (beyond draw)

The user reads better with visuals: the flow, an Issue's state and explanations should have a visual form, not only text. Best format still open. Options to explore:

- **Mermaid in the Vault**: Obsidian renders it natively. Skills could add a small diagram to what they write (the Task graph with `depends_on` in the Planning, the flow in `investigation.md`, the journey in the kb, which already has `.kb/diagrams.md`).
- **Obsidian Canvas / Bases**: a board of the Issue workspace (Tasks as cards by status) or a table view over the OKF frontmatter, with no code.
- **HTML page**: a clickable simulation of the flow (a throwaway prototype was made outside the repository), or a generated page per Issue (Jira status, Tasks, commits, PRs), opened locally or published as a private claude.ai Artifact.
- **FigJam diagrams** through the Figma connector, for architecture or flows to share with the team.

Testing now: `/devflow:draw` (experimental Area) analyses a function, file or system flow, recommends a format with reasons (the user picks) and draws it; formats in `references/draw-formats.md` (Mermaid available; draw.io, Canvas, HTML, FigJam planned); `retro` points to it when understanding cost a lot of reading. `/devflow:analyze` (experimental) maps the same targets and applies improvement lenses (`references/analysis-lenses.md`: complexity, partial failures, error handling and architecture available; testability, performance, observability, security and team conventions planned); `draw` reuses its map. `investigate-issue` should reuse the map too (`references/analysis-map.md`).

Skills that could use it: `ask` (show the flow and where the user is), `pick-issue` and `plan-issue` (Issue and Task graph), `investigate-issue` (how the system works today, call flow), `retro` (the session timeline), `open-pr` (the Summary already prefers a visual), kb skills (journeys). Related existing skills: Matt Pocock's `prototype`, and the `artifact-design`, `artifact-diagramming` and `dataviz` skills.

### Evaluation cases for investigate-issue and diagnose

A test with an answer key, to know whether the investigation really works: past problems whose answer the user knows, run blind and compared. Covers both sides: a real bug must reach the right root cause; a false premise must end as "premise not confirmed", not as an invented cause.

- A table in the Vault (e.g. `devflow/evaluation/investigate.md`): case, what is asked (the original report, without later hints), the answer key, the result of each run.
- **User**: picks the case and gives the answer key; opens a fresh session (so the conversation does not leak the answer); has the final word on each result.
- **Claude**: fetches the original report from the tracker and the commit before the fix; investigates and diagnoses blind on that commit; compares with the answer key and records the run; proposes a skill change when it fails.
- When: when an interesting bug is closed ("turn it into an evaluation case"), after changing `investigate-issue` or `diagnose`, and one false premise for every 3 or 4 real bugs.
- First cases: CAT-5927 (the ignored-errors list was inverted, so a 401 from a rotated credential did not stop the job, which swept the whole bucket) and a false premise the user remembers.
- Start by hand with 2 or 3 cases; if it becomes routine, a `/devflow:eval` skill prepares, runs and compares, and the user only confirms. Check whether `claude plugin eval` can automate it.

### dev-task (development)

Not built for now: the user asks for the implementation directly ("implement Task 2 of ABC-123"). Build it if keeping statuses, validation and commits consistent by hand gets tiresome. Draft decisions:

- `/devflow:dev-task <KEY> [N]`: without `N`, the next `todo` Task whose dependencies are `done`, among the Tasks of the repository the session is in.
- Branch and commit formats in `<vault>/devflow/git.md` (defaults in the template).
- Validation commands (changed files only, build, full suite) and the default branch in the repository profile `<vault>/devflow/projects/<repo>.md`; asked once and written when missing.
- Two stops: before implementing (what changes and why) and before committing (summary and message). No push.
- Files changed outside the Task: list them and ask; never revert without confirmation.
- Questions settled during the Task go to a "Decisions" section at the end of the Task file.
- Closing: Task `done`, its box checked in the Planning; `blocked` with the reason when stopped.
- Parallel Tasks in worktrees: later (the worktree starts from the default branch, not the Task's).
- Pausing: when the session ends in the middle of a Task, write a "Where I stopped" section in the Task file (what is done, what was tried and failed and why, what is left), so a fresh session resumes from it. This replaces a separate handoff skill (Matt Pocock's `handoff`): the Issue workspace already carries everything else between sessions.

### Personal layer (`ai-setup`)

A personal git repo that travels between the user's machines: preferences in `AGENTS.md` (open format, any harness), `CLAUDE.md` with only `@AGENTS.md`, personal hooks in `hooks/`, and the devflow config (`devflow.json`) instead of `~/.config/devflow/config.json`. Until then, guardrails are written straight into the user's global `~/.claude` (a repository scope is a separate backlog item).

Decided so far:
- Name: `ai-setup`, private on the user's GitHub, cloned at `~/dev/ai-setup`.
- Hooks keep the Claude Code format; the logic is not split into a harness-neutral layer until a second harness exists.
- The setup asks only for the ai-setup path on a new machine; everything else comes from it.

Draft of the preferences `AGENTS.md` (from the user's current workflow):

```markdown
# Preferências

- Responder em português, curto e direto.
- Antes de criar ou editar arquivos, dizer o que muda e esperar confirmação. "Manda bala" ou "pode fazer" liberam.
- Ações externas ou irreversíveis (push, PR, banco, Jira, Drive) só com confirmação ou pedido explícito.
- Commitar só quando eu pedir.
- No planejamento, perguntar em vez de mandar agentes explorarem o código. Busca pontual (grep, ler um arquivo) só quando eu liberar.
- Quando eu colar um exemplo real de dado (JSON, resposta de API), tratar como fonte da verdade do contrato.
- Quando algo der errado, dizer de forma direta e corrigir.
- Preferência nova vai para este arquivo ou vira guardrail (`/devflow:add-guardrail`), nunca para memória.
```

The current personal hooks are in `~/.claude/hooks/` (`guardrails.py` plus 6 rules).

### Guardrails per repository

`add-guardrail` writes only to the user's global `~/.claude/`. Later: a repository scope, either personal (script in `~/.claude/hooks/`, registered in the repository's `.claude/settings.local.json`) or the team's (in the repository's `.claude/`, committed).

### Review stage (development)

A reviewer agent that reads only the diff and enforces judgement-call conventions from the Vault, so the implementing agent does not carry them in context.

### Staging and production

`deploy-staging` (merge, push with Trufflehog retry, pipeline watch) and `handoff-prod` (script + README package, Drive share).

### New Relic

Investigate component, once the connector authentication works.

### Issue trackers other than Jira

`pick-issue` is Jira-only; `index.md` stays tracker-agnostic so others can be added.

### Company-specific kb configuration

When a Vault is created for a company, its own kb configuration (system terms, process part folders, examples from the real base) is applied on top of the generic template, with keys in the `base.yaml` format.

### Existing knowledge bases

A knowledge base that already exists outside the Vault is not migrated automatically. The user decides later whether to bring it in.

### More than one Vault per machine

The setup is per machine and points to a single Vault, so personal and company projects on the same computer share conventions and glossary. Options when it matters: a file in the repository pointing to another Vault, or one Vault per root folder (e.g. `~/work` → Vault A, `~/dev` → Vault B).

### Semantic versioning

`plugin.json` has no `version` today, so every commit is a new version (identified by its SHA) and auto-update picks it up. Move to semantic versions with a `CHANGELOG.md` once the plugin stabilizes or other people use it. Remember: with a fixed `version`, new commits do not reach users until it changes.

### Standard issue for the devflow repository

`/devflow:ask` drafts an issue when something does not exist. Next: a standard issue template on the repository and opening it with `gh issue create` after the user confirms.

### plan-issue: explain the flow before asking (legacy code)

**What happened** (CAT-5924, smartcloud, 2026-11-26). `plan-issue` went straight to the interview and asked for decisions (how to filter deleted volumes, whether to renumber volume ids) on a flow the user had never seen. The code is legacy and nobody on the team knows its details; the user was learning it together with Claude. Quotes: "não sei o fluxo, não entendo e queria entender antes de tomar alguma decisão", "Eu não sei nada nada nada do fluxo, não só aprovação. Preciso que me explique o fluxo desde o começo para tomar as decisões", "o que é um volume?". Several rounds were lost; the decisions only became possible after a step-by-step explanation with one concrete product, a flowchart and a sequence diagram (`/devflow:draw`). Related: Claude stated facts before checking the code and had to correct them ("SmartCloud grava certo", true only for existing volumes; "the Issue says `updateVendorService` is broken", but its only caller already normalizes), and the user had to ask "tem algum lugar que está certo?".

**Why**: the skill assumes the user knows the system and only needs to decide. `references/grilling.md` asks each question with a recommended answer but no description of how the code behaves today, so a user without context cannot weigh the options. Facts and inferences are mixed in the questions.

**Proposal** (not deterministic: it is conversation behavior; layers make it less likely):

1. New step in `plan-issue`, before the first round: **understand the flow**. Reuse an analysis map (`type: Analysis`) or build one (`references/analysis-map.md`), draw it when the flow crosses systems or files (`/devflow:draw`), show it, and ask whether the user knows this flow. If not, explain it (with one concrete example from the data when there is one) before asking anything. Skip for small Issues confined to one function the user already described.
2. `references/grilling.md`: every question gets a **"Hoje"** (today) line before the question: what the code does now, with `file:line`. Facts carry evidence; anything not read is marked as an inference. No decision is asked without its context next to it.
3. Optional deterministic gate (a user guardrail, not part of the skill): a PreToolUse hook that blocks writing Task files (`<vault>/issues/<id>/<N>-*.md`, N ≥ 2) when the workspace has no `analysis-*.md`/`analise-*.md` and no `diagrams/`/`diagramas/`. Needs an escape for small Issues (e.g. `map: none` in the Planning frontmatter). It guarantees the map exists before Tasks; it does not prevent a bad question in the conversation.

**Done when**: on a legacy-code Issue, the first planning message shows the flow and asks whether the user knows it; every question has a "Hoje" line with `file:line`; (if 3 is built) Task files cannot be written without a map in the workspace, with a tested escape.

### analyze: lenses in plain language, tied to the problem

**What happened** (CAT-5924, 2026-11-26). The user asked `/devflow:analyze` to then run `draw`, `investigate-issue` and `diagnose`. At the lens stop the user did not understand what was going on: "nao entendi, vc desenhou já? investigou a issue? oq vc fez?", "como assim aplicar lentes?", "qual está relacionado a issue do CAT-5924? o item 3 que estamos tratando?", "vale a pena fazer ... em paralelo ... ou um seguido do outro?", "o draw é melhor fazer por ultimo ou agora?". Five rounds before the first finding.

**Why**: "lens" is devflow vocabulary, not the user's. The lens suggestion lists lenses by name and target code, not by the problem the user is solving. When `analyze` is the first step of a chain the user asked for, the skill does not say where in the chain it is or what comes next.

**Proposal**:

1. At the lens stop, one sentence that explains the concept ("a lens is the kind of problem I look for in the code: ...") and, for each lens, the question it answers in plain words, with an example from the map.
2. When there is an Issue, mark which lens addresses the Issue's symptom ("this one is your problem 3") and which are side improvements.
3. When the user asked for a chain (analyze → draw → investigate → diagnose), open with a short status of the chain (done / now / next, and where each output is saved) and repeat it at each stop.
4. Say upfront that applying several lenses is one pass over the same code, not one run per lens.

**Done when**: the lens stop is understandable without knowing devflow's vocabulary, points to the lens that matches the Issue, and shows the chain status.

Minor, same session: `plan-issue` says "Read `references/grilling.md` and the templates ... at the root of this plugin"; Claude looked for `skills/plan-issue/references/grilling.md` and got "No such file". The text is correct but easy to misread because one sentence covers two paths; split it into one line per path, each with the full relative location.
