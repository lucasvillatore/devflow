# Working on devflow

This repository is the devflow plugin itself. Changes here change how every session works on the user's machines, so they go through the same discipline as any other work.

## Before proposing anything

1. Run `python3 scripts/catalog.py`: what exists, per Area, and what is planned.
2. Read the open issues of the repository (`gh issue list --state open`; the `priority` label marks what comes next): the idea may already be designed in one, with decisions taken.
3. Read the Design decisions in `README.md`: they are not re-litigated without a real reason.

Then classify the request: it **exists** (point to it), it **extends** something (which skill, reference or script changes), it is a **new Component** (which Area; new ones start in `experimental`), or it is **in an issue** (start from that design).

## Designing a change

- Interview in rounds following `references/interview.md`: every decision that can be answered now in one round, numbered, each with a recommendation; the decisions are the user's. Look up cheap facts yourself (this repository, the user's Vault); do not send agents to explore unless the user asks.
- Offer two or three ways when there is a real choice, each checked against the principles below.
- When the user uses a term in two senses, point it out; a settled term is defined where it is used (the skill, a reference, the README).
- A decision that shapes the whole plugin and came from a real trade-off goes into the Design decisions of `README.md`, one short item.
- When the design is settled and the user confirms, build it; anything deferred becomes an issue on the repository, with the decisions already taken (title, labels and body shown and confirmed before `gh issue create`; the repository is public, so no company data). Labels: `priority` for what comes next, `area:<Area>` for the Area.

## Principles

- **Components never call each other.** They exchange files in the workspace `<vault>/issues/<id>/` (`references/workspace.md`). A Component must work on its own and degrade gracefully when the files it reads are missing.
- **Code by default.** Anything that does not need critical judgment goes in code (`scripts/`, standard library only, with a test): writing, measuring, comparing, rendering, checking. Skills keep only what needs judgment: talking to the user, weighing options, judging quality.
- **Company data lives in the Vault**, never in the plugin: tracker site, AWS profiles, repository profiles, conventions, PR format. The plugin ships generic templates in `templates/vault/<lang>/`.
- **Everything in the plugin is in English.** Artifacts written for the user follow the configured language (`~/.config/devflow/config.json`).
- **Shared procedures go in `references/`**, read only when needed; skill descriptions cost context in every session, so prefer one skill with a reference over several near-identical skills.
- **External or irreversible actions** (push, PR, tracker, databases, cloud) are shown and confirmed before they run. Read-only by default.
- **New Components start in the `experimental` Area** and move to their real Area once the user has validated them.

## Where things go

| What | Where |
| :-- | :-- |
| A skill | `skills/<name>/SKILL.md` (frontmatter `name`, `description` with when to use it, optional `argument-hint`, `disable-model-invocation: true` for user-only skills); register it in `components.json` under its Area |
| Plugin files from a skill | `<plugin>/references/X.md`, one path per line, where `<plugin>` is the `plugin` field of `devflow ctx`; the skill starts with `devflow ctx` and, without the command, asks for `/devflow:setup` and stops |
| A script a skill runs | `devflow <script> ...` (runs `scripts/<script>.py`; hyphen and underscore are the same), never `python3 <path>/scripts/...`; only the `setup` skill runs the scripts directly, because it is what installs `devflow` |
| A shared procedure or catalog | `references/` |
| A script | `scripts/<name>.py`, covered by a test in `scripts/test_*.py` (its own, or a shared one like `test_scripts.py`) |
| A command on the user's PATH | a script in `scripts/` plus a launcher the setup writes in `~/.local/bin` (`LAUNCHERS` in `scripts/setup.py`, from `templates/launcher.sh`); a new Python command is usually just a `devflow <script>`. Never a `bin/` folder in the plugin |
| An external tool | an entry in `tools.json` (`devflow`, `user` or `project` kind); never install a project tool |
| Vault files | `templates/vault/pt-BR/` **and** `templates/vault/en/`; `setup.py check` flags machines missing them, `setup.py apply` adds them |
| Workspace file templates | `templates/issue/<lang>/` |
| Third-party material | prefer writing it in devflow's own words; anything adapted from a licensed source is credited in a `THIRD_PARTY_NOTICES.md` at the root |

`plugin.json` has no `version` on purpose: every commit is a new version for the users.

## Before committing

Run every test:

```bash
python3 scripts/test_setup.py && python3 scripts/test_kb_verify.py && python3 scripts/test_kb_tools.py && python3 scripts/test_guardrail.py && python3 scripts/test_refactor_tools.py && python3 scripts/test_awsq_dbq.py && python3 scripts/test_scripts.py && python3 scripts/test_invariants.py && python3 scripts/test_tasks.py && python3 scripts/test_review_memory.py && python3 scripts/test_review_watch.py && python3 scripts/test_review_prose.py && python3 scripts/test_review_check.py && python3 scripts/test_scenarios.py && python3 scripts/test_scenario_guard.py && python3 scripts/test_audit.py && python3 scripts/test_devflow.py && python3 scripts/test_demo.py && python3 scripts/test_demo_engine.py
```

Check that `python3 scripts/catalog.py` lists the change in the right Area. When a change affects the user's machine (the CLAUDE.md block from `references/flow.md`, settings, new Vault files, the launchers in `~/.local/bin`), say so: the user runs `/devflow:setup` or the setup script applies it. Commit and push only when the user asks.
