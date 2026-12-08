---
name: review-pr
description: (Experimental) Review a pull request by its impact, beyond reading the diff - the full path and every entry point that reaches the change, what changes for callers and consumers, what the author states checked against production - into a page whose verdict comes from a bar (can go up, can go up after the tests, needs fixing), each point with where it came from, its weak point and what is asked. Independent, from the pull request alone. Use when the user asks to review a PR or a branch, or wants to know the impact of a change before merging. Not for the diff of a Task (the task-reviewer agent) nor to fix the code.
argument-hint: "<PR number or link, or base..head> [second round]"
---

# Review a pull request

**Experimental**: the user is still testing it. End by asking what was useful.

Review only: never change code, never publish to the pull request without the user's ok.

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (`<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Talk to the user in the configured language. Read `<plugin>/references/impact-review.md` in full before anything else: the questions, the bar, and in lines marked **Script** what the script enforces.

## Script and agent

The agent finds and judges; `scripts/review_memory.py` (`devflow review-memory <command>`) remembers, refuses what is incomplete and calculates. The review ends when `pending` lists nothing, not when the agent thinks it is done. The review's folder, `<workspace>/review-pr-<key>/`, is written only by the script and its hooks (`task_guard.py` blocks edit tools and shell writes there).

| The script | The agent |
| :-- | :-- |
| Collects the PR, splits the descriptions, the Issue and its comments into items (the titles of the PR and of the Issue are items too), locks the other reviewers' comments in `comments.locked.json` | Fetches the Issue into a file for `open`; decides what each item is |
| Refuses a `record` batch with any error, listing them all; an unknown key is an error | Writes each batch |
| Requires: every item classified; every claim checked, `holds`/`diverges` with `origin` (`code` with `file:line`, `seen` with `journal`); a diverging claim with a point or `no_point_reason`; every decision compared (both lists not empty); every question answered; `before`; `kinds` chosen with `record` after `open` (`none` with a reason); comments released when there are any | Decides whether a claim holds, what the code does, which kinds apply |
| Requires of a point: category, relation, the facts its conclusion depends on, the four written items, both exits when it cites a claim or is `not-solved`, both readings when marked; of each deduced link, a search and a reproduction attempt; of each `unverified` link, `tried`, `blocked_by` and `stopped_at`; of a `reopens`, the `new_fact` | Decides which points exist, their category, which links the conclusion depends on, whether a case is concrete |
| Accepts a fact `seen` only with `journal`, `code` only with `file:line`; a search at 0 only with `complete` or `left_out`; computes the origin of an `absence` fact | Judges whether a search covered every place |
| Holds a `drop` only with its proof (`refuted` by strong facts, `duplicate` of a point as heavy, `no-concrete-case` with what was tried); a drop that does not hold leaves the point in its group | Decides to drop |
| Calculates the group and seal of each point, the verdict and the count of what was not looked at; warns (without blocking) about facts nothing cites and a promise ("will", "vai" and the like) in a point whose seal is deduced or unverified; builds the page and the record | Reads the result, tells the user, asks what was useful |

**The hooks** (`scripts/review_watch.py`, while the session has an open review). `journal` writes each investigation call (`Bash`, `Read`, `Grep`, `Glob`, `WebFetch`, `WebSearch`, `mcp__*`, except calls of the review's own script, and `Read`/`Grep`/`Glob` inside the plugin, the review folder or the workspace's `scripts/`) to `journal.jsonl`, with credentials masked and never the response, and tells the caller `journal #N`. `gate` blocks investigation while an item is unclassified, and after 10 calls of the main session since the last `record` (it warns from 7; `classify` and `pending` do not count as a record; calls made in parallel all pass before any is counted, so the limit is approximate). It also blocks reading the workspace outside `review-pr-*/` and `scripts/`, and the other reviewers' comments before `comments` (`comments.locked.json`, `gh pr view --comments`, `gh api .../comments`). The gate sees the read tools and those `gh` forms, not every shell command (`cat`, `grep` or `python` get around it) nor PowerShell: independence is still the agent's rule.

**Subagents**: their calls are journaled but do not count toward the call limit; the other blocks of the gate (unclassified items, the workspace, the comments) apply to them too. Only they see their `journal #N`: a subagent's prompt asks it to return, with each thing it reports, the journal numbers behind it.

## Independent

The first round uses the pull request, the Issue it links, the code and the environment. Do not read the other files of the change's workspace (analyses, investigations, diagnoses, Tasks, notes), even when the pull request is the user's own: anyone with only the pull request must reach the same review.

## Steps

Every command is `devflow review-memory <command> --workspace <workspace> --pr <key>`; `--help` on each gives its input, and `record --help` has every key. Text never goes in arguments: pass JSON on stdin with `--input -` and a quoted heredoc (`<<'EOF'`), or a file in `<workspace>/scripts/`. A refused command writes nothing: fix the input and run it again. Repeat the script's output to the user in a line or two.

1. **Target and workspace.** A pull request (number or link; a link is read from its own repository) or a range `base..head` (`--range`, with `--repo <clone>`). The workspace is the Issue key, or a name (`<plugin>/references/workspace.md`; create it when missing). Do not change the branch of the clone: read with `gh pr diff`, `git show <ref>:<file>`, or a worktree in the scratchpad. If the review folder exists and is closed, this is a **second round**: step 7.

2. **Open.** Write the Issue the pull request links, from the tracker connector, as `{"key", "title", "description", "comments": [{"author", "body"}]}` to a file, and run `open --pr <n> [--issue-file <file>] [--kinds <kinds>]`. It prints the key for `--pr` and each item whole, with its section. Without `CLAUDE_CODE_SESSION_ID` no hook watches the review; after a change of chat or a restart, `resume` binds it to the current session. A session watches one review: `close` or `abandon` it before another.

3. **Classify, then before the diff.** `classify` every item as claim, decision or context (`split` inside `classify` for an item with several statements); `show --item N` prints one whole. Then answer "Before the diff" of the reference from the title, the body and the Issue only, and record it (`before`); tell the user in a few lines and go on.

4. **The loop.** Investigate and `record` every few calls, in one batch: facts, searches, reproductions, checks, compares, answers, points, `path`, `kinds`. A new fact takes a `ref` (`"f1"`) that the same batch cites. Run `pending` and repeat until it lists nothing. What to look at and how to judge are in the reference; what is required is in the table above.

5. **Other reviewers.** When every question has an answer, `comments` releases them (bots by author and size; `--bots` prints their text). What they raise goes through the same loop; never copy a point without checking it.

6. **Close.** Read the warnings of `pending`. Before `close`, what stays with the reviewer: a sentence of a point that rests on a deduction says "can", never "will"; each point really belongs to the list of rule 1; the links marked as the ones the conclusion depends on are the right ones; a search that found nothing covered what its coverage says. Record `plain` last, once the verdict is known: what the PR does and the verdict, one plain sentence each. The page is read by the author and by whoever decides the merge, often without opening the code. Write for that reader: the title, what happens, if nothing is done, what we ask and `plain` in short sentences, the business effect first (who is affected and how), the technical term only after the plain word, and no file name in a title; file:line and journal numbers go in the facts. Then `close`: it refuses while anything is pending, otherwise prints the verdict, writes the page and the record in the review folder and releases the hooks. Open the page (`xdg-open` or `open`) and tell the user the verdict, the points under fix and test in one line each, the count not looked at, and the paths. Publish it (an Artifact, a comment on the PR) only when the user asks, after showing the text.

7. **Second round** (rule 6 of the reference). The script has no command for the second round yet: the record keeps the points of the first round with their group and the commit reviewed. Read the record, the author's answers on the pull request and the diff since that commit, nothing else. Tell the user in the conversation which points are closed and which are still open and why, the verdict that results, and that the page and the record were not updated.

8. **Feedback.** Ask what was useful and which point should not have been there. A point the user rejects for a reason that will hold later is worth a line in the repository profile; offer it.
