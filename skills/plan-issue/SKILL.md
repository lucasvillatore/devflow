---
name: plan-issue
description: Plan an Issue - interview the user in rounds until no decision is open, recording decisions in the Issue workspace as they are made, then split the work into Task files with dependencies. Use when the user wants to plan, break down or design the solution of an Issue (Jira key like ABC-123), or to resume an unfinished planning.
argument-hint: "<ISSUE-KEY or workspace name>"
---

# Plan an Issue

Turn an Issue into Tasks through an interview. Writes only to the Issue workspace. No code, no tracker.

## Before starting

1. Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop.
2. Find the workspace (`workspace` of `devflow ctx`, or the argument) following `<plugin>/references/workspace.md`; it may be an Issue key or a name.
3. Read the workspace, finding files by frontmatter `type` (see the reference): the Issue, `log.md`, every Task, and the Diagnosis, Investigation and Analysis files when they exist. Decisions they already settle (the root cause, a confirmed fact) are not asked again; open them as context in the first round. Without a workspace: for an Issue key, suggest `/devflow:pick-issue <KEY>` first; for a name, create it (see the reference) with the context the user gives.
4. From the knowledge base (`<vault>/knowledge/`), read the glossary terms, contexts and journeys that match the Issue's subject (search it for the Issue's key words). Read only what is relevant. Task statuses are in `references/tasks.md`.

Read `references/interview.md` and the templates in `<plugin>/templates/issue/<language>/`. Write every file in the configured language.

## Files

- Every Task lives in the workspace's `tasks/` folder (`references/tasks.md`).
- `tasks/1-planning.md` (title in the configured language, e.g. `tasks/1-planejamento.md` for pt-BR) from `planning.md`. It is a Task too.
- One file per Task, named `tasks/<N>-<slug>.md`. Every Task file, the Planning included, is written only by `scripts/tasks.py` from a JSON input file (`references/tasks.md`); never by hand, with Write or Edit, or with the shell.
- Links between files are Obsidian wikilinks without extension: `[[2-adjust-query]]`.

## Steps

1. **Open or resume the planning.**
   - No planning file: run `devflow tasks planning --workspace <workspace>` (status `in-development`, `paths` from `index.md`).
   - Planning exists: its Context holds the decisions made so far. Summarize them in two or three lines and resume the interview from the open ones.

2. **Interview** following `references/interview.md`. After **each** answered round, write the settled decisions into the planning file before asking the next round, with `devflow tasks edit --workspace <workspace> --task 1 --input <file>` (`{"sections": {"<heading>": "..."}}`, the whole new text of each section):
   - **Context**: the decisions, one short line each, grouped by subject.
   - **How**: where the changes go, how the work is split, how data is read and stored.
   - **Knowledge to record**: terms, business rules or repository facts that came up and are not in the Vault, each with its origin (the journey step a rule serves, the documents that use a term). Do not write them into the knowledge base.
   An Issue that spans several repositories is planned once: decisions usually hold for all of them. Ask which repository each change belongs to.

3. **Stop** when no decision is open and wait for the user to confirm you are aligned.

4. **Write the Tasks** following `<plugin>/references/tasks.md`: write their JSON and run `devflow tasks create --workspace <workspace> --input <file> --finish`. It numbers after the Planning, fills the Planning's checklist, writes the `**Plan**` log entry and sets the Planning's `status: done`.

## Re-planning

When the planning is resumed after Tasks exist, follow the rules of `references/tasks.md` (done Tasks are never rewritten, new Tasks take the next number, changes to open Tasks are confirmed first). Reopen the Planning with `devflow tasks planning` while the interview runs; `devflow tasks create --finish` writes the new Tasks, the `**Replan**` log entry and sets it to `done`.

## Answer

In the user's language, short: the decisions in a few lines, the Tasks in order (number, title, repository, dependencies), the "knowledge to record" items if any, and which Task can start first.
