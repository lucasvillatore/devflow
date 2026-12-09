# devflow

A development workflow for Claude Code that turns everyday work into business knowledge, and then works from that knowledge.

## Why

The business knowledge of a system is a team's scarcest asset. In a legacy system it lives in the code and in the heads of a few people. Every task rediscovers part of it (how a rule works, why a case is different, who knows the answer), and that understanding is lost when the task ends.

devflow captures this knowledge as a by-product of the work and gives it back to the next task. Call it **knowledge-driven development**: the knowledge base grows from development, and development grows from the knowledge base.

The knowledge base describes how the product behaves: what a team delivers, in the words of the business. Every solution starts by consulting it; every change, to legacy code or new code, checks what the base already says and proposes what to add or update. devflow manages this documentation and keeps it open for the team's other tools.

## The loop

```
      ┌──────────────► Work (an Issue) ──────────────┐
      │                starts from the base          │
      │                                              ▼
 Knowledge base                                 Exploration
 (business only, with explicit                  (code, data, people)
  coverage: what is known                            │
  and what is missing)                               ▼
      ▲                                         Decisions with the user
      │                                              │
      └──── Validation by the people ◄── Proposed knowledge
            who know (a little at a time)    (with evidence)
```

## Two moments, one workflow

- **Archaeology.** Legacy code, scattered knowledge, an empty base. devflow helps with the daily work (pick an Issue, investigate, plan) and maps the domain along the way, keeping the gaps visible.
- **Steady state.** The base is the reference. Work starts from it, a rule change goes through it, changes are checked against it, and new code adds what the product now does.

The move from one to the other is gradual and happens per journey: a fully documented journey already works in steady state while another is still archaeology.

## Principles

1. **Knowledge is a by-product, not a task.** Nobody stops working to write documentation.
2. **Product before engineering.** The base says how the product behaves, not how it is built. Engineering knowledge comes later, once the product is known.
3. **Honest coverage.** The base holds what was validated, not everything that exists, and never presents incomplete knowledge as complete.
4. **The agent proposes, people decide.** With evidence, a little at a time, never a batch of documents to review; people point out improvements and approve.
5. **Open files.** Markdown in git, readable without devflow (in Obsidian, for example).
6. **Generic tool, company data outside it.** The plugin ships no company knowledge; each team's knowledge, conventions and settings live in its own Vault.

## The framework

| Piece | Role in the loop |
| :-- | :-- |
| **Areas** `issue`, `planning`, `development`, `delivery`, `investigate` | The daily work: pick an Issue, investigate, plan into Tasks, implement, open the PR. This is where knowledge is discovered. |
| **Workspace** `<vault>/issues/<id>/` | Everything one piece of work produces (context, analyses, decisions, Tasks). Components exchange files here and never call each other. |
| **Area** `knowledge` | Turns what was discovered into the base: journeys (the path a person takes to a goal), business contexts and their rules, a glossary. Researches the code, stops for the user's decisions, writes drafts, verifies and reviews. |
| **Vault** | The knowledge base plus the team's conventions, read back by the daily work. |

Influences: *Living Documentation* (Cyrille Martraire), Domain-Driven Design's knowledge crunching and ubiquitous language (Eric Evans), and Specification by Example (Gojko Adzic).

Status: early, used by a small team. Next on the list ([issues labelled `priority`](https://github.com/lucasvillatore/devflow/issues?q=is%3Aopen+label%3Apriority)): journeys with a completeness status, so a partial journey says so; reconciling knowledge when a new exploration meets an existing note; and an agent that explores journeys on its own and proposes new knowledge.

## Layers

| Layer | What | Where |
| :-- | :-- | :-- |
| Plugin | skills, agents, scripts, templates | this repo |
| Vault | `knowledge/` (the knowledge base: how the product behaves), `devflow/` (how the team works: conventions, PR format, tracker map, repository profiles), `local/` (this person and machine: AWS profiles, where each repository is cloned; git-ignored), `issues/` (workspaces; git-ignored) | configured in the setup |
| Config | active Components, template language, Vault path | `~/.config/devflow/config.json` |
| Machine | `~/.claude` (CLAUDE.md block, settings), the `devflow`, `awsq` and `dbq` launchers in `~/.local/bin` | written only by the setup; each launcher finds the installed plugin in `~/.claude/plugins/installed_plugins.json` when it runs |

Work happens in a workspace, `<vault>/issues/<ISSUE-KEY or name>/` (git-ignored), so it can be browsed in Obsidian.

A **Component** is any self-contained part of devflow (a skill, an agent, a script); an **Area** groups the Components of one phase or concern and is turned on or off in the setup. The [issues](https://github.com/lucasvillatore/devflow/issues) hold what is planned (`priority` marks what comes next).

## Design decisions

- **Plugin, Vault, machine.** devflow is generic and public-safe; everything specific to a company (AWS accounts, pipeline names, repository profiles, code conventions) lives in a Vault whose path is configured in the setup, and the setup reads it and wires the machine. A single repository with everything was rejected: the plugin must be usable by anyone, outside one company. Credentials go into neither: they stay in the machine's secret store (`pass`).
- **One plugin, Areas toggled by config.** A marketplace with one plugin per Area would give native on/off, but the Areas are re-cut often as the workflow changes, and one place to evolve matters more. Components never call each other; they exchange files in the workspace, so turning one off degrades the flow instead of breaking it.
- **Lifecycle as the product view of the aggregate; invariants carry a tolerance, never a mechanism.** The knowledge base has a Lifecycle type (states, transitions, invariants of one concept) and each invariant ends with what the business tolerates (refused at once, or corrected within a time). Product before engineering (principle 2): how an invariant is enforced (lock, index, transaction) is engineering and belongs next to the code (issue #5).
- **Invariants are data, named by document and statement.** An invariant is written once, in the workspace's registry (`invariants.yaml`), and everything else is generated from it by `scripts/invariants.py`: the review page, the base's invariants sections and invariant rules, the scenario pack. It is named by its base document and its statement, never by a number, so the base needs no IDs and a changed statement shows as a broken link. Writing it into the base by hand (several agents rewriting the same fact) was rejected: the copies drifted. The query stays in the registry next to the statement until engineering knowledge has its own home (issue #5).
- **Scripts are the only writer of Task files.** A Task moves through tracker-like statuses (ready for development to done) and every change, text included, goes through `scripts/tasks.py` with a JSON input; a hook blocks direct edits. Hand edits were rejected: statuses drifted from the real progress, and the kanban (`scripts/kanban.py`) can only show what the files say.
- **Test scenarios are data written by the script; two clean-context judges receive only a brief.** A scenario, its rounds and its verdicts live in `scenarios/scenarios.json`, written only by `scripts/scenarios.py`, which refuses what is incomplete and calculates the status. The challenger (judges the scenario) and the judge (judges the result) are subagents that receive one line, `brief: <path>`, a file the script wrote; a hook refuses any other prompt and refuses the verdict commands outside a subagent. A judge in a long-lived chat was rejected: its context accumulates across scenarios and it starts to compare them. The executor writing the judge's prompt was rejected: it carries the executor's conclusion.
- **Commands are launchers the setup writes, not the plugin's `bin/`.** `/devflow:setup` writes `devflow`, `awsq` and `dbq` in `~/.local/bin`; each finds the installed plugin version in `installed_plugins.json` at every run and holds no path of its own. The plugin's `bin/` was dropped: Claude complained about it on Linux, and a path to the plugin (with its version hash) breaks at every update. A file of the same name the setup did not write (no `devflow-launcher` line) is reported and left alone.
- **A demo is data played by a fixed engine; its state comes from the path.** `/devflow:demo` writes only a script (JSON, from a closed vocabulary of moments) and screens (HTML and CSS, no script); the engine in `templates/demo/` is the same for every demo and is tested once in the plugin. Every point of a demo is a pure function of the path (the choices), the step and the beat, computed the same way by the engine and by the Python check, so any point opens from its address and every shot can be checked. Letting the skill edit the engine per demo was rejected: the plugin's tests would stop covering what the user ships, and each demo would drift. A moment the vocabulary lacks becomes an issue on the plugin.
- **The workspace lives in the Vault, git-ignored.** A folder inside the repository (`<repo>/.scratch/<KEY>/`) breaks for Issues that touch several repositories and is invisible to agents in worktrees; a separate folder is hard to find. Inside the Vault, Issues are browsed in Obsidian next to the knowledge they produce, agents read them by absolute path, and ignoring them in git keeps drafts out of the shared knowledge.

## Areas and Components

The source of truth is [components.json](components.json): Areas, their skills, and which are required. To see what exists right now, with each skill's purpose and what is planned, run `/devflow:ask` or `python3 scripts/catalog.py`. New Components start in the `experimental` Area. Vault skeletons per language are in `templates/vault/`.

Working on devflow itself: see [AGENTS.md](AGENTS.md) (principles, where things go, the tests to run).

Skills and the user reach the scripts through one command: `devflow ctx` prints what a skill needs before it starts (`vault`, `language`, `plugin`, the `workspace` of the argument or the branch, the repository `profile`), and `devflow <script> ...` runs `scripts/<script>.py` (`devflow tasks`, `devflow kb-verify`, `devflow --help` lists them).

Requirements: `gh` authenticated and Python 3 with PyYAML (knowledge Area).

## Install

```
/plugin marketplace add lucasvillatore/devflow
/plugin install devflow@devflow
/devflow:setup
```

Then turn on auto-update: `/plugin` → Marketplaces → devflow → auto-update. Claude Code checks for new commits each session and shows "Plugin updated: devflow · Run /reload-plugins to apply". The repository is private, so git must be able to authenticate without prompting (`gh auth setup-git`).

When the plugin changes the setup's output, a session-start message asks you to run `/devflow:setup` again.

`/devflow:ask [question]` explains devflow and tells which skill fits.
