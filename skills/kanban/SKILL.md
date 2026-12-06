---
name: kanban
description: (Experimental) Show the Tasks of a workspace as a kanban board, like a tracker board - one column per Task status (ready for development, in development, code review, ready for test, testing, done), cards with repository, criteria ticked, decisions, review verdict, time in the column, a red band when blocked and the dependencies still open, a dependency graph of every Task in waves, and the Task's text on click. The page is built by a script from the Task files only; moving a Task also goes through a script. Use when the user wants to see the board, the progress or the dependencies of an Issue's Tasks, or to move, block or review a Task.
argument-hint: "<ISSUE-KEY or workspace name> [<what to change in a Task, in plain words>]"
---

# Kanban

Read `~/.config/devflow/config.json` (`vault`, `language`) and talk to the user in the configured language.

**Experimental**: the user is still testing it.

The board shows only what the Task files say (`references/tasks.md` at the root of this plugin, two levels above this skill's directory). When the board looks wrong, the Task files are wrong: say which file and field. Task files change only through `scripts/tasks.py`; never edit a Task file or the page.

## Steps

1. **Workspace.** From the argument, or the one already used in this session (`references/workspace.md`). None: ask once. A workspace without a `tasks/` folder has nothing to show: say so and suggest `/devflow:plan-issue`.

2. **Change a Task, when asked.** The user says it in plain words ("start the 8", "the 4 is blocked by the deploy", "approve the 6", "the test of criterion 2 of the 3 passed"). Find the command in "Working on a Task" in `references/tasks.md`, write its JSON input with the Write tool when it takes text (a reason, findings, evidence) using the user's words, and run it. Repeat the script's output. When it refuses (a step out of order, a criterion still open, a done Task), say why in one line and change nothing. Workspaces with old statuses (`todo`, `doing`, `blocked`): show `tasks.py migrate --dry-run` and run it after the user's ok.

3. **Build.** Run `python3 <plugin>/scripts/kanban.py --workspace <workspace>` (`python` where `python3` does not exist), adding `--open` only when the user wants to see the board now (not after each move). It writes `<workspace>/kanban.html`. Repeat its output and its warnings: a cycle or a dependency on a missing Task means a Task file to fix, through `tasks.py edit`, which the user decides.

4. **Tell the user** in one or two lines: how many Tasks are in each column, which are free to start (`ready-for-development` with every dependency `done`), and which are blocked and why. The page has two tabs: **Board** (filter by repository, group by wave or repository) and **Dependencies** (the whole graph with zoom; click a box to read the Task).

Publish the page as an Artifact only if the user asks. Rebuild it after every change to the Tasks: the page is a snapshot.
