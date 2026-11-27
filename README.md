# devflow

A development workflow for Claude Code that turns everyday work into business knowledge, and then works from that knowledge.

## Why

The business knowledge of a system is a team's scarcest asset. In a legacy system it lives in the code and in the heads of a few people. Every task rediscovers part of it (how a rule works, why a case is different, who knows the answer), and that understanding is lost when the task ends.

devflow captures this knowledge as a by-product of the work and gives it back to the next task. Call it **knowledge-driven development**: the knowledge base grows from development, and development grows from the knowledge base.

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
- **Steady state.** The base is the reference. Work starts from it, a rule change goes through it, and changes are checked against it.

The move from one to the other is gradual and happens per journey: a fully documented journey already works in steady state while another is still archaeology.

## Principles

1. **Knowledge is a by-product, not a task.** Nobody stops working to write documentation.
2. **Product before engineering.** The base holds business knowledge first; improving the engineering of a product nobody understands does not help.
3. **Honest coverage.** The base never presents incomplete knowledge as complete.
4. **The agent proposes, people decide.** With evidence, a little at a time, never a batch of documents to review.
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
| Vault | company/team knowledge: glossary, conventions, repository profiles, investigate data | configured in the setup |
| Config | active Components, template language, Vault path | `~/.config/devflow/config.json` |
| Machine | `~/.claude` (CLAUDE.md block, settings) | written only by the setup; `bin/` reaches the PATH through the plugin |

Work happens in a workspace, `<vault>/issues/<ISSUE-KEY or name>/` (git-ignored), so it can be browsed in Obsidian.

See [CONTEXT.md](CONTEXT.md) for the vocabulary, [docs/adr](docs/adr) for the structural decisions and the [issues](https://github.com/lucasvillatore/devflow/issues) for what is planned (`priority` marks what comes next).

## Areas and Components

The source of truth is [components.json](components.json): Areas, their skills, and which are required. To see what exists right now, with each skill's purpose and what is planned, run `/devflow:ask` or `python3 scripts/catalog.py`. New Components start in the `experimental` Area. Vault skeletons per language are in `templates/vault/`.

Working on devflow itself: see [CLAUDE.md](CLAUDE.md) (principles, where things go, the tests to run).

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
