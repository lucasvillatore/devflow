---
name: retro
description: Retrospective of the current session - always brings the open notes the user wrote with /devflow:notes for the Issue, then lists what went wrong or cost the user time, by severity, with the fix for each (a guardrail, a devflow change, a Vault convention), and the knowledge the session had to discover that is missing from the Vault. Writes nothing without the user's choice. Use when the user asks for a retro or retrospective of the session.
disable-model-invocation: true
argument-hint: "[ISSUE-KEY or workspace name: whose notes to read and where retro.md is saved]"
---

# Retro

`<plugin>` below is the root of this plugin (two levels above this skill's directory).

Look back at this session and turn what went wrong into lasting fixes to the environment: checks, pointers, access, conventions. The session is the evidence: quote it. Speak the user's language.

## Before starting

- Read `~/.config/devflow/config.json` (`vault`). Without it, skip the Vault parts and say so.
- The evidence is this conversation. If it was compacted and the summary is not enough, read the session transcript: the newest `.jsonl` in the folder of `~/.claude/projects/` that matches the working directory (Claude Code replaces every character that is not a letter or digit with `-`, so `/home/a_b/x` becomes `-home-a-b-x`; list the folder to find it). Read only what you need.
- The workspace (an Issue key or a name, `references/workspace.md`) comes from the argument or the conversation, when there is one.

## 0. The user's notes

With a workspace, read its `type: Notes` file (written by `/devflow:notes`; find it by `type`, see `references/workspace.md` at the root of this plugin). Each note is a `##` heading (date, time and title) with its context, its points and the original text. A note is **open** when its heading is not listed under "Notes covered" (heading in the configured language, e.g. "Notas tratadas") in a `type: Retro` file of the same workspace. Every open note goes into the list of step 2, whatever step 1 finds: the notes are what the user saw, and the session analysis may miss it. Covered notes are not shown again. No notes file or no open note: say so in one line and go on.

## 1. Find the candidates

Go through the session looking for:

- **The user stepped in**: a fix, a redo, an undone change, the same instruction given twice, or something done against their preferences, the Vault conventions or a devflow skill's steps (an edit not confirmed, a write in production, a file outside the Task).
- **Time lost**: going back and forth on something already known, a question the user could not answer, a long detour, a file, command or place the agent took long to find (a pointer in a repository profile or Vault convention would have saved it), permission prompts that kept returning.
- **A mistake nobody caught**: lint, types, tests or a hook would have stopped it. Start from what the repository has (`package.json` scripts, pre-commit, CI): a check that exists but does not run, or is broken, is the finding; no check at all is one too.
- **Out of reach**: logs, data, a service or a document the agent needed and could not see. Ask whether read-only access is possible next time.
- **Costly tool use**: huge outputs, the same search repeated, a slow command, where a narrower command or a small script would do.
- **Instructions that did not steer**: lines in `~/.claude/CLAUDE.md`, `~/.claude/rules/`, the repository's `CLAUDE.md` or the Vault conventions that were ignored, clash with each other, or change nothing. A steering file grown large is a finding on its own.
- **Visual explanation**: understanding cost a lot of reading where a diagram would have done it: a long block read to understand it (a function of hundreds of lines, several files in a row), the same structure explained more than once or the user asking to explain again, a flow between systems followed in the conversation (service → queue → job → database).
- **devflow gaps**: a skill missing a step, asking the wrong thing, or a step the user had to do by hand every time.
- **Corrections recorded in the workspace**: the Corrections section of the `type: Investigation` file (heading in the configured language, e.g. "Correções") (and facts struck out in other files; find workspace files by `type`, see `references/workspace.md` at the root of this plugin (two levels above this skill's directory)). Each one is a lesson: find why the first reading failed (a misleading field, a log in another place, the Issue's wording taken as fact) and where the fix goes so it does not happen again.
- **Missing knowledge**: facts the session had to discover that are not in the Vault. Look in particular for:
  - **diverging terms**: a term used differently from the glossary, or two names for the same thing (a candidate for a glossary entry or a flagged ambiguity);
  - **walked paths**: a flow followed end to end while investigating (e.g. cart → coupon → price calculation) that is not a journey, or is a step missing from an existing journey;
  - **decisions found in code**: a business decision the session revealed and that someone would look up by name (keep the `file:line` as evidence, the format `kb-context` uses). Not a candidate: the expected behavior of a fix or the Issue's acceptance criteria (they stay in the Issue and the PR). Test: if someone from the business would say "of course, that is what X means", it is not a rule;
  - **operational facts**: a repository's quirk, a command, how to reach some data.

Drop anything that happened once for a reason that will not repeat.

**Check the Vault** before listing a knowledge candidate: search the glossary, the business contexts and the journeys for it. With more than five candidates, send the list to one read-only search agent (Explore) with the Vault path, asking for each candidate only "exists in <file>", "partly in <file>" or "missing"; with fewer, search yourself. Drop what already exists; keep "partly" as an update to that file.

## 2. Show the list

**The user's notes come first**, every open note, before any finding: its heading and its points quoted in full (never summarized), then a severity, the evidence the session adds (if any) and a fix, in the same format as the improvements below. A finding of step 1 that says the same as a note is merged into the note, not repeated.

Then the findings, in two groups, highest severity first. Severity: **high** (wrong result, risk, or the user had to step in), **medium** (time lost), **low** (annoyance).

**Improvements**, one block each:

```
[high] <what happened, one line>
  Evidence: "<short quote or the action>"
  Fix: <what to change> → <where>
```

Where the fix goes:
- a **mechanical** rule (a fixed pattern, a banned call, a file location) → a deterministic check: **guardrail** hook, `/devflow:add-guardrail "<the rule>"`, or, when it is the team's, a lint rule or CI job in the repository (suggest it; the repository is the team's);
- a **judgement** rule about Claude's behavior → **guardrail** as a rule file (`/devflow:add-guardrail` picks it);
- a team rule that needs judgement and holds in every session and repository → **Vault convention** (`<vault>/devflow/conventions.md`; it is read in every conversation, so keep it short); a rule for one repository goes to its profile instead;
- a repository fact (command, branch, resource, environment) → **repository profile** (`references/projects.md` at the root of this plugin), in the section the template gives it;
- an instruction that is a no-op or contradicts another → **remove or merge it**, in the file where it lives;
- a structure or flow that was hard to understand → **diagram**: `/devflow:draw <function, file or flow>`, saved where it will be read again (journey or context in the knowledge base for a business flow, repository profile for a technical flow, the Issue workspace for something only this Issue needs);
- a devflow skill that should behave differently → **devflow issue** (draft in English, same format as `/devflow:ask`, on the repository shown by `python3 <plugin>/scripts/catalog.py`).

Prefer a check to an instruction: an instruction costs context in every session and can be ignored; a check costs nothing until it fires.

**Missing knowledge**, one line each: the fact, its kind, where it belongs and the evidence. Kinds: **decision** (a business rule), **definition** (a glossary term), **consequence of** <a broader rule, existing or proposed> (it goes into that rule, not into a new one), **journey step**, **operational fact** (repository profile or investigate notes). A bug fix is not on the list.

Then ask which items to act on (notes and findings).

## 3. Act on the chosen items

- **Guardrail**: give the exact `/devflow:add-guardrail "..."` command for each; the user runs it (one guardrail per run).
- **Vault convention, repository profile**: show the lines and the file, write after confirmation.
- **Knowledge base** (term, rule, journey): never write base documents here, even when the user asks; the kb skills have the research, the outline and the gate that decide what is a rule. Record the candidates in `retro.md` as a `kb-plan` block (format in `<plugin>/scripts/kb_plan.py`, `approved: null`: a retro never approves) with their kind, target, origin (`from`: the journey a rule serves; `used_by`: the documents that use a term) and evidence, and give the kb skill command (`/devflow:kb-edit` for one or a few documents, `/devflow:kb-context` for a subject that needs research, `/devflow:kb-journey` for a journey).
- **devflow issue**: show the draft; run `gh issue create` only if the user asks.

## 4. Record

When there is a workspace, write `<vault>/issues/<id>/retro.md` (frontmatter `type: Retro`, `title`, `timestamp`) with the list and what was done with each item; when the file already exists, add this retro as a new dated section and keep the earlier ones. Each retro that showed notes has a "Notes covered" section (heading in the configured language): one line per note, its heading exactly as in the notes file, then what was done with it (`→ devflow issue (draft)`, `→ guardrail`, `→ left for later`). A note shown is covered even when the user acted on nothing. Never edit the notes file. Do not add a `log.md` entry: the log only records changes to the Issue's state.

## Answer

What was acted on and where, and what was left (with the commands to run later).
