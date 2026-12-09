---
name: write-scenarios
description: (Experimental) Write the manual test scenarios of an Issue - collect the tracker Issue (description, comments, links) and the workspace (planning, Tasks, reviews, invariants pack) into items, classify every item, write scenarios with their expected results, data queries and evidence kinds, have a clean-context challenger judge them, then hand them to the user to review on the board or in chat. Re-running collects only what changed. Use when the user asks for test scenarios, a test plan or "what should I test" for an Issue; run-scenarios executes them.
argument-hint: "<ISSUE-KEY or workspace name>"
---

# Write scenarios

**Experimental**: the user is still testing it. End by asking what was useful.

Scenarios are data in `<workspace>/scenarios/`, written only by `devflow scenarios` (a hook blocks edits). This skill collects, classifies and writes; a clean-context challenger judges; the user approves. It never fixes code, moves a Task, or comments on the tracker or the pull request.

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (`<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Talk to the user in the configured language. Read `<plugin>/references/scenarios.md` in full: the registry, the commands, the statuses and the challenger's rules. Every command below is `devflow scenarios <command> --workspace <workspace>`; text goes as JSON on stdin (`--input -`), never in arguments. The script refuses what is incomplete and lists every error: fix them all and run again.

## Steps

1. **Workspace.** `<plugin>/references/workspace.md`, "Finding it". Without a workspace, ask once.
2. **Fetch the Issue.** With the Atlassian (Jira) connector, as pick-issue does (site in `devflow tracker`): title, description, every comment, linked issues (title and description). Write them to a file in the scratchpad as `{"key", "title", "description", "comments": [{"author", "body"}], "links": [{"key", "title", "description"}]}`. Without a key or without access, skip the file: the workspace alone is enough, and say so.
3. **Open.** `open --issue-file <file>` collects the Issue, the planning, the Tasks (criteria and decisions), the reviews and the invariants pack into numbered items. Read what it prints.
4. **Classify** every item (`classify --input -`): `testable`, `rule` (a statement the judge applies, such as "behavior equal to the legacy one is not a defect"), `context` or `out-of-scope`, each with a reason. An item with several results to check is split. The script refuses to go on while an item is unclassified. Doubt about a class is a question for the user, not a guess.
5. **Tools.** Read the repository profile in the Vault (`profile`): database name, staging URL, log application, cloud profile. Record the tools with `record` (`db` with `dbq`, `cloud` with `awsq`, `log`, `screen`), each with a `probe` when a command can check it. An evidence kind with no tool that produces it is refused.
6. **Write the scenarios** in batches, by group (a group is a theme: an entry point, a rule, a screen), with `record --input -`. Per scenario: the items it comes from, `purpose` (`goal`: one plain sentence on why the test exists; `validates`: short plain-language points, each citing the expected ids that prove it, and every expected id cited by some point), precondition, steps, `expected` results (each with the evidence kinds that prove it), queries, `kind` (`happy`, `error`, `regression`, `observe`), `effect` (it changes data), `depends_on`.
   - One concern per scenario. Expected results with different preconditions are separate scenarios.
   - Steps are things the executor can do in the browser. Anything outside the page (a native file dialog, a login) becomes something checkable: the field's attribute, the server's answer.
   - Real data: find it with light read-only queries (check `SHOW INDEX`, use `LIMIT`). In staging, without asking; in any other environment only with the user's ok.
   - A query is the full command with the parameters resolved, read-only, with `LIMIT`; `wait` says how long the effect takes to show.
   - Items that cannot be tested go in `untestable` with the reason.
   - The invariants pack gives data checks: use its queries as `db` evidence.
7. **Challenge each group.** `brief --challenger --group <G>` prints one line, `brief: <path>`. Start the `devflow:scenario-challenger` agent with exactly that line as its prompt, no other text (a hook refuses anything else). It records its verdicts itself; `rewrite` and `discard` with a recorded origin are applied, a `new-question` becomes a question for the user. Run `pending`: groups not challenged, gaps and questions come back. Answer what a gap asks (a new scenario or an `untestable`), challenge again; the script allows three passes per group.
8. **Loop until `pending` lists only the user's review.** Never answer a question that is the user's.
9. **User's review.** Run `devflow kanban --workspace <workspace> --open` to show the board, and list the questions in chat, each with your recommendation. The user may approve on the board or in chat: by group, with exceptions ("all of A except CN-03"), and may return a scenario with a note. Apply it with `review --input -`: `{"approve": {"groups": [], "ids": [], "except": []}, "return": [{"id", "note"}], "answers": [{"question", "answer"}]}`. A returned scenario goes back to step 6 (`record`, then the challenger again). Approved scenarios can be run while the rest is still under review.

## Running again

`open` again: the script compares by hash. Treat only new and changed items and the scenarios marked `stale`; removed items are shown to the user. Do not rewrite scenarios whose items did not change. A scenario that already has a round is changed only with `"revise": true`: its earlier definition is kept and its review returns to pending. A scenario that `pending` lists as `write the purpose of <ID>` gets one by `record` with the same definition plus `purpose`: that only fills it and keeps its review, challenge and rounds.

## End

One line per group: scenarios by status and what waits for the user (questions, scenarios to approve). Then the next step, `/devflow:run-scenarios`, and ask what was useful.
