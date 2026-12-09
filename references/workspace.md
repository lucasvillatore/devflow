# Workspace

Where devflow skills exchange files: `<vault>/issues/<id>/` (`vault` of `devflow ctx`; `workspace` is this folder when the argument or the branch names one that exists). The `<id>` is either:

- an **Issue key** from the tracker (`[A-Z][A-Z0-9]+-\d+`, e.g. `CAT-5924`): the workspace of that Issue;
- a **name** for work without an Issue: lowercase words with hyphens (e.g. `vendor-service-update`, `slow-job`). A name never looks like a key.

## Terms

- **Contract**: a workspace file that one Component writes and another reads (`index.md`, a Task file, an Analysis). Components depend on Contracts, never on each other.
- **Planning**: the first Task of a workspace (`tasks/1-planning.md`, named in the configured language): the interview's decisions, what is left to record in the Vault, and a checklist linking every Task.
- **Analysis**, **Investigation**, **Diagnosis**: three views of a problem, each from its own Component. The Analysis reads the code and is neutral about the problem; the Investigation gathers facts by running things (reproduction, logs, data); the Diagnosis judges, crossing the problem with both, into a root cause (confirmed or probable) and a recommendation.

## Finding it

1. From the argument: a key, a browse link (take the key) or a name.
2. Otherwise from the conversation: a workspace already used in this session.
3. Otherwise ask once, suggesting a name from the subject ("I'll call it `vendor-service-update`, ok?"). `retro` works without a workspace and only asks when the user wants to save; `draw` always saves its page, so it asks.

## Creating it

When the folder does not exist, create it with `index.md` and `log.md` from `templates/issue/<language>/` at the root of the plugin. Without an Issue: `key:` and `link:` empty, `title` and `description` from the subject, `status:` empty; the Context section says what the work is about. `log.md` starts with only its heading: it records changes to the Issue (pick, plan, pull request), not the creation of the folder.

## Without an Issue

Every skill works the same way; only what depends on the tracker is skipped: no assignee or status changes, no Issue link, no key in titles or branch names unless the user gives one.

When the work later becomes an Issue, `/devflow:pick-issue <KEY> <name>` adopts the workspace: renames the folder to the key, fills the tracker fields of `index.md` and keeps every other file.

## Names

Files and folders that skills create in a workspace are named in the configured language (`investigacao.md`, `diagramas/`, `retro.md` stays `retro.md` when the word is the same), except `index.md`, `log.md`, `scripts/`, `tasks/`, `scenarios/` and `review-pr-<number>/` (with its `review.json`), which keep their names in every language. Names are for people; skills find files by `type`.

## Finding files inside it

Find workspace files by their frontmatter `type`, never by file name: names follow the configured language (`investigation.md` is `investigacao.md` in pt-BR) and may change. When linking one file from another, use its real file name in the wikilink.

This table is the single source of who writes and reads what (`scripts/overview.py` draws it; keep the last two columns as plain lists of skill names).

| type | What | Written by | Read by |
| :-- | :-- | :-- | :-- |
| `Issue` | `index.md`: the Issue or the work (created by pick-issue, or by whichever skill opens the workspace) | pick-issue | plan-issue, investigate-issue, diagnose, open-pr |
| `Task` | one Task, one file in `tasks/`; the **Planning** is the Task whose file name starts with `1-` (rules in `references/tasks.md`; the files are written by `scripts/tasks.py`) | plan-issue, refactor-plan, refactor | plan-issue, refactor, open-pr, kanban |
| `Analysis` | map and findings of a target | analyze | investigate-issue, diagnose, draw, plan-issue, refactor, refactor-plan |
| `Investigation` | facts, signal, premise, corrections | investigate-issue | diagnose, draw, plan-issue, open-pr, retro |
| `Diagnosis` | verdict on the problem | diagnose | draw, plan-issue, open-pr |
| `Refactor` | proof of one refactoring | refactor | open-pr |
| `Review` | record of an impact review of a pull request, in `review-pr-<number>/` (`review-pr-range-<sha>/` for a range): the commit reviewed, the round, the verdict and its points with their group; the page for people sits next to it as `.html`, `review.json` holds the whole memory of the review, `comments.locked.json` the other reviewers' comments until they are released, and `journal.jsonl` the investigation calls (written by the `review_watch.py` hook). The others are written by `scripts/review_memory.py` (`skills/review-pr/SKILL.md`, `references/impact-review.md`); a hook blocks direct edits | review-pr | review-pr |
| `Notes` | notes written during the sessions for the retro, each with its context; only appended to | notes | retro |
| `Retro` | retrospective of a session, with the notes it covered | retro | |
| `Exploration` | `exploration/<journey slug>/journey.json` (a JSON file with `"type": "Exploration"`): the journey mapped from the code, for review on its page; the user's review in `review.json` next to it (`references/exploration.md`) | kb-explore | kb-journey |
| `Invariants` | `invariants.yaml` (YAML with `type: Invariants`): the data invariants of the work, each named by its base document and statement, with its query and test, the holes and the user's review; its review page, the challenger's verdicts and the scenario pack sit next to it (`scripts/invariants.py`) | find-invariants | find-invariants |
| `InvariantsPack` | the data invariants packed for test scenarios (written by `scripts/invariants.py` from the invariants registry; its file name follows the configured language) | find-invariants | write-scenarios |
| `Scenarios` | `scenarios/scenarios.json` (JSON with `"type": "Scenarios"`): the registry of manual test scenarios, with items, rules, tools, rounds and verdicts; `scenarios.md` for people is generated next to it, and the evidence of each round in `scenarios/evidence/` (written only by `scripts/scenarios.py`; `references/scenarios.md`) | write-scenarios, run-scenarios | write-scenarios, run-scenarios, kanban |
| `ScenarioReport` | `scenarios/report.md`: the test report of the scenarios, generated by `devflow scenarios report` | run-scenarios | |
| `log.md` | dated changes to the Issue (no frontmatter) | pick-issue, plan-issue, refactor-plan, open-pr | plan-issue |
| `diagrams/` | zoomable pages and their data | draw | |
| `exploration/` | one folder per explored journey: `graph.json`, `results/`, `journey.json`, `review.json` (`references/exploration.md`) | kb-explore | |

`log.md` has no frontmatter. `tasks/` holds only Task files. `review-pr-<number>/` holds one review (its record is the typed document). Other folders (`diagrams/`, `scripts/`, `scenarios/`, `refactor/`, `refactor-plan/`, `exploration/`) hold supporting files, not typed documents; `refactor-plan/plan.md` is the refactor plan's own record.
