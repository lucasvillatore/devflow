# Tasks

How devflow skills write and close Tasks in a workspace (`references/workspace.md`). Read `~/.config/devflow/config.json` (`vault`, `language`) before writing: names and headings follow the configured language. Every skill that creates Tasks follows this, and `scripts/tasks.py` does the writing, so the Planning, the numbering and the log stay consistent.

## Where they live

Every Task, the Planning included, is one file in the workspace's `tasks/` folder (`<vault>/issues/<id>/tasks/`, the same name in every language). Skills read and write Tasks only there.

## Statuses

A Task's `status` (frontmatter) is one of these, always in English because agents filter by them. They belong to devflow's process, not to the tracker:

- `todo`: not started;
- `doing`: in progress;
- `blocked`: stopped by a dependency or a question (say which in the body);
- `done`: acceptance criteria met.

## The Planning

- The Planning is always the Task numbered 1: `tasks/1-<planning>.md` (`1-planning.md`, `1-planejamento.md` in pt-BR), from `templates/issue/<language>/planning.md`.
- When a skill creates Tasks and there is no Planning yet, it creates one first (with the Write tool; `scripts/tasks.py` needs it): Context = what the Tasks come from (decisions, or a link to the skill's record), `status: doing` until the Tasks are written, then `done`.
- Under its Acceptance criteria, every Task is listed as `- [ ] [[N-slug]]`.

## Writing Tasks

`scripts/tasks.py` (at the root of this plugin) writes every Task file, the Planning's checklist and the log entry. Never write a Task file by hand, and never with a shell heredoc or a script built in the shell: quotes break it.

1. Write the Tasks as a JSON list in a file (with the Write tool, e.g. `<workspace>/scripts/tasks.json`), one object per Task, in the order they should be numbered:
   ```json
   [{"title": "...", "slug": "short-kebab-case", "description": "one line",
     "depends_on": ["slug of a Task in this list or in the workspace"],
     "paths": ["/absolute/path/to/the/repository"],
     "sections": {"Context": "...", "What": "...", "How": "...", "Why": "...", "Acceptance criteria": "- ..."}}]
   ```
   Section names are the headings of `templates/issue/<language>/task.md` (`Contexto`, `O que`, `Como`, `Por que`, `Criterios de aceite` in pt-BR); a section left out stays empty.
2. Run `python3 <plugin>/scripts/tasks.py create --workspace <workspace> --input <file>` (`python` where `python3` does not exist; `devflow-tasks create ...` on the PATH does the same). Add `--finish` to set the Planning's `status: done` once the Tasks are written.
3. Repeat its output (the files created and changed) to the user. When it fails, nothing was written: fix the JSON and run it again.

The script does the mechanical part: it numbers after the highest existing Task (never 1), writes `status: todo`, `timestamp` today and `depends_on` as wikilinks to the real file names, adds `- [ ] [[N-slug]]` to the Planning's checklist, and adds a `log.md` entry on top (`**Plan**` for the first Tasks, `**Replan**` when Tasks are added). It refuses a slug that already exists, a dependency it cannot find, or a file that would be overwritten, and warns about paths missing on this machine.

What stays with you, the content:
- One Task is one deliverable and one commit, in one repository.
- Slug short kebab-case in the configured language.
- Context holds only what this Task needs; Why only when not obvious; Acceptance criteria are verifiable.
- `paths`: the repository or files it touches (absolute paths that exist on this machine). `depends_on`: the Tasks that must be `done` first.
- Never rewrite a Task with `status: done`, nor uncheck it. Before changing a Task that is `todo`, `doing` or `blocked`, show the change and wait for confirmation.
- **The Planning is the exception**: adding Tasks to its checklist and ticking boxes are always allowed, and a re-plan reopens it (`status: doing`), updates its Context and How, and closes it again (`--finish`).

## Closing a Task

When a Task's acceptance criteria are met (by a skill, or by hand while there is no development skill):
- run `python3 <plugin>/scripts/tasks.py close --workspace <workspace> --task <N-slug>`: it sets `status: done` and `timestamp` today and ticks its box in the Planning (`- [x]`);
- decisions taken while doing it go to its `Decisions` section;
- the commit is the user's call: offer it, never run it unasked.

No `log.md` entry: the log records changes to the Issue, not to each Task.
