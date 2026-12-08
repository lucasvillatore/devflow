---
name: review-pr
description: (Experimental) Review a pull request by its impact, beyond reading the diff - the full path and every entry point that reaches the change, what changes for callers and consumers, what the author states checked against production, then a page with a verdict that comes from a bar (can go up, can go up after the tests, needs fixing) and each point showing where it came from, its weak point and what is asked. Independent, from the pull request alone; a second round only checks the author's answers. Use when the user asks to review a PR or a branch, or wants to know the impact of a change before merging.
argument-hint: "<PR number or link, or base..head> [second round]"
---

# Review a pull request

**Experimental**: the user is still testing it. End by asking what was useful.

Review only: never change code, never publish to the pull request without the user's ok.

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Write in the configured language. Read, in full, before anything else:

- `<plugin>/references/impact-review.md`
- `<plugin>/templates/review/page.html`

The reference holds the questions and the bar; this file only says the order of the work.

## Independent

The first round uses the pull request, the Issue it links, the code and the environment. Do not read the other files of the workspace of the change (`type: Analysis`, `Investigation`, `Diagnosis`, `Task`, notes), even when the pull request is the user's own: the review must be reachable by anyone who has only the pull request. The workspace is where this skill writes, and the only file it reads back is its own `type: Review`, in a second round.

## Steps

1. **Target.** A pull request (`gh pr view <n> --json title,body,baseRefName,headRefName,commits,statusCheckRollup,reviews`) or a range `base..head`. Do not change the branch of the clone; read with `gh pr diff`, `git fetch` and `git show <ref>:<file>`, or a worktree in the scratchpad. If a `type: Review` of the same pull request exists in the workspace, this is a **second round**: go to step 7.

2. **Before the diff.** Answer "Before the diff" of the reference from the title, the body and the Issue only. Show it to the user in a few lines and go on; do not wait.

3. **What the author states, and the cut.** List the checkable statements of the description. For a large pull request, say the cut and what stays out.

4. **The questions.** "Every pull request", then the kinds of change that apply. Check the author's statements along the way. Read facts from the environment with the tools the session has (logs, `dbq`, `awsq`), read-only; what is out of reach is "we could not check".

5. **The bar.** Pass every candidate point through rules 1 to 5 and 7 of the reference, in this order: is it in the list of rule 1, and caused or worsened by the pull request? How sure is it (rule 2)? Does it have a concrete case and the five items (rule 3)? Is it a declared decision (rule 5)? Each one lands in exactly one place: fix before merging, test before merging, suggestions, author's decisions, already like this, outside this PR, or dropped. The verdict comes from rule 4. Then run "Before closing".

6. **Write**, in the workspace (`<plugin>/references/workspace.md`: the Issue key of the pull request, or a name; create it when missing):
   - the page, `<vault>/issues/<id>/review-pr-<number>.html` (name in the configured language, e.g. `revisao-pr-<number>.html`): the template filled, sections in its order, no tables. It carries only what holds for anyone who reads the pull request: no mention of the Vault, the workspace or devflow;
   - the record, `<vault>/issues/<id>/review-pr-<number>.md`:

     ```markdown
     ---
     type: Review
     title: <PR title>
     pr: <repository>#<number>
     commit: <sha reviewed>
     round: 1
     verdict: <can-go-up | after-tests | needs-fixing>
     timestamp: YYYY-MM-DD
     ---

     # Points
     - [open] <fix | test>: <the point in one line> (what closes it: <...>)

     # Not looked at
     ```

   Open the page (`xdg-open` or `open`) and tell the user the verdict, the points under "fix" and "test" in one line each, and the two paths. Publishing it as an Artifact or as a comment on the pull request happens only when the user asks, after showing the text.

7. **Second round** (rule 6 of the reference). Read the record: the open points and the commit. Read the author's answers on the pull request and the diff since that commit, nothing else. Mark each point closed or still open, recompute the verdict, update the record (`round`, `commit`, the points) and the page. When the fixes changed more than was asked, say so and review the new part in full.

8. **Feedback.** Ask what was useful and which point should not have been there. A point the user rejects for a reason that will hold later is worth a line in the repository profile; offer it.
