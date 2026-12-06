# Tasks

How devflow skills write, move and close Tasks in a workspace (`references/workspace.md`). Read `~/.config/devflow/config.json` (`vault`, `language`) first: names and headings follow the configured language.

**Only `scripts/tasks.py` writes Task files.** Never edit a Task file by hand, with the Write or Edit tools, with a shell heredoc or with `sed`: a hook blocks Write, Edit and shell writes (heredoc, `>`, `tee`, `sed -i`) on them, and the rule covers writes from inside a script too. Every text (a reason, a decision, evidence, a review finding, a section) goes into a JSON input file written with the Write tool (e.g. `<workspace>/scripts/<name>.json`) and passed with `--input`; never as a command argument, where quotes and accents break. Run the script as `python3 <plugin>/scripts/tasks.py ...` (`python` where `python3` does not exist; `devflow-tasks ...` on the PATH does the same), and repeat its output to the user. A refused command writes nothing: fix the input and run it again.

## Where they live

Every Task, the Planning included, is one file in the workspace's `tasks/` folder (`<vault>/issues/<id>/tasks/`, the same name in every language). Skills read Tasks only there.

## Statuses

A Task's `status` (frontmatter) is one of these, in this order, always in English because agents filter by them. They belong to devflow's process, not to the tracker: no Task status changes the Issue in the tracker.

| `status` | Means | Enters with |
| :-- | :-- | :-- |
| `ready-for-development` | planned, with acceptance criteria | `create` |
| `in-development` | the code is being written | `status --status in-development` (start), a review asking for changes (in `code-review` or `ready-for-test`), or a test that failed |
| `code-review` | the code builds, the local suite passes and the Task's commit exists | `status --status code-review` |
| `ready-for-test` | the review approved | `review --verdict approve` |
| `testing` | each acceptance criterion is being verified locally (tests, local data, manual pass) | `status --status testing` |
| `done` | every acceptance criterion is ticked with its evidence | `close` |

Moves go one step forward. The only ways back lead to `in-development`: from `code-review` or `ready-for-test` when a review asks for changes, and from `testing` when a test fails (`status --status in-development --input reason.json`, `{"reason": "..."}`). `done` is final. Staging and deploy belong to the Issue and its pull request, not to the Task.

**Blocked** is a field, not a status: `block --input reason.json` (`{"reason": "..."}`) writes `blocked: "<reason>"` and the Task stays in its column; `unblock` removes it.

Every status change, block and unblock appends a dated line to the Task's History section (`- 2026-12-06 14:02 in-development → code-review`). The workspace's `log.md` records changes to the Issue, never to each Task.

Tasks written before these statuses (`todo`, `doing`, `blocked`) are converted once with `migrate --workspace <ws> --dry-run` (shows the list), then without `--dry-run`: `todo` → `ready-for-development`, `doing` → `in-development`, `blocked` → `in-development` with the `blocked` field. Every other command refuses an old status and points to `migrate`.

## The Planning

- The Planning is always the Task numbered 1 (`tasks/1-planning.md`, `1-planejamento.md` in pt-BR), from `templates/issue/<language>/planning.md`.
- `planning --workspace <ws> [--input planning.json]` creates it with `status: in-development` and the paths of `index.md` (`{"context": "markdown"}` fills its Context), or reopens a `done` Planning for a re-plan.
- Its sections change with `edit --task 1` as the interview settles decisions; it needs no confirmation.
- `create --finish` writes the Tasks and sets it to `done`. Under its Acceptance criteria every Task is listed as `- [ ] [[N-slug]]`, ticked by `close`.

## Writing Tasks

1. Write the Tasks as a JSON list in a file, one object per Task, in the order they should be numbered:
   ```json
   [{"title": "...", "slug": "short-kebab-case", "description": "one line",
     "depends_on": ["slug of a Task in this list or in the workspace"],
     "paths": ["/absolute/path/to/the/repository"],
     "sections": {"Context": "...", "What": "...", "How": "...", "Why": "...", "Acceptance criteria": "- [ ] ..."}}]
   ```
   Section names are the first five headings of `templates/issue/<language>/task.md` (`Contexto`, `O que`, `Como`, `Por que`, `Criterios de aceite` in pt-BR); a section left out stays empty. Decisions, Review and History are written only by their commands. Acceptance criteria are `- [ ] ...` lines: `check` and `close` count them.
2. Run `tasks.py create --workspace <ws> --input <file>`, with `--finish` to close the Planning.

The script numbers after the highest existing Task (never 1), writes `status: ready-for-development`, `timestamp` today and `depends_on` as wikilinks to the real file names, adds the Planning's checklist items and a `log.md` entry on top (`**Plan**` for the first Tasks, `**Replan**` after). It refuses a slug that already exists, a dependency it cannot find or a file that would be overwritten, and warns about paths missing on this machine.

What stays with you, the content:
- One Task is one deliverable and one commit, in one repository.
- Slug short kebab-case in the configured language.
- Context holds only what this Task needs; Why only when not obvious; Acceptance criteria are verifiable, one per line.
- `paths`: the repository or files it touches (absolute paths that exist on this machine). `depends_on`: the Tasks that must be `done` first.

## Working on a Task

| When | Command | Input |
| :-- | :-- | :-- |
| Development starts | `status --task <N-slug> --status in-development` | |
| The code builds, the suite passes, the commit exists | `status --status code-review` | |
| A reviewer (an agent or the user) gives the verdict in the chat | `review --verdict approve\|changes` | `{"reviewer": "agent or name", "findings": ["..."]}` (findings required for `changes`) |
| Verification starts | `status --status testing` | |
| A criterion passes | `check` | `{"criterion": 1, "evidence": "what was run and what it showed"}` |
| A test fails | `status --status in-development` | `{"reason": "..."}` |
| Every criterion is ticked | `close` | |
| A decision is taken | `decide` | `{"title": "...", "body": "markdown"}` |
| Something blocks the Task | `block` / `unblock` | `{"reason": "..."}` |
| Context, What, How, Why, criteria, title or description must change | `edit --dry-run`, then `edit` | `{"title": "...", "description": "...", "sections": {"How": "..."}}` |

- The commit comes before the review, so the reviewer reads exactly what goes into the pull request; changes asked become a new commit. Commit and push still need the user's request.
- `review` writes a dated entry in the Review section (verdict, reviewer, findings) and moves the Task to `ready-for-test` or back to `in-development`. A second review (the user after an agent, for example) runs in `ready-for-test`: `changes` sends the Task back, `approve` only adds the entry.
- `check` works only in `testing`; it ticks the criterion and writes the evidence under it (`  - Evidence (date): ...`).
- `close` works only in `testing`, refuses while any criterion is open (or when there is none), sets `done`, removes `blocked` and ticks the Task's box in the Planning.
- `edit` refuses a `done` Task, a change to Decisions, Review or History, and any change that removes or alters a ticked criterion. Except for the Planning, show the `--dry-run` diff and wait for the user's ok before running it without `--dry-run`.
- A `done` Task is never changed by any command.
