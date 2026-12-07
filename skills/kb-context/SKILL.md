---
name: kb-context
description: Extract from the code of one or more repositories the rules and terms a journey's steps depend on, into business contexts of the knowledge base. Researches in parallel, builds an outline per step with pending decisions, stops for the user, then writes drafts, verifies and reviews. Use when asked to document a business subject or extract the rules of a process from repositories.
argument-hint: "<Journey> <owner/repo[@branch]> ... [--base <path>]"
---

# Document a business context

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Then read `<plugin>/references/kb-process.md`. It defines the configuration, the work folder, the gates and where corrections go.

Arguments: the journey (its name, quoted if it has spaces), one or more repositories `owner/repo[@branch]` and, optionally, `--base <path>`. Without repositories, ask which ones. Without a branch, use the repository's default branch.

The journey comes first: every rule written here exists because one of its steps depends on it. If the journey does not exist yet, or has no steps, map it first with `/devflow:kb-journey` and come back. The work folder is named after the journey.

## Phase 1: preparation

1. Find the base and check that `<base>/.kb/base.yaml` exists (see `kb-process.md`).
2. Read the journey: its actors and steps. Create the work folder `<base>/.kb/work/<Journey>/` with `findings/`.
3. If the folder already has `outline.md` or `decisions.md`, this context is in progress. Show which phase it stopped at and continue from there, without redoing the research unless the user asks.
4. Download each repository into the session's temporary directory, one empty directory per repository:
   `gh api repos/<owner>/<repo>/tarball/<branch> > <tmp>/<repo>.tgz && tar xzf <tmp>/<repo>.tgz -C <tmp>/<repo> --strip-components=1`
5. Write `sources.md` in the work folder: repository, branch, date and local path.

## Phase 2: research

Run one `kb-researcher` agent per repository, **all in the same message**, so they run in parallel. In each request:

- the journey and its numbered steps: research the states of the concepts each step moves (their lifecycles) and what each step decides (the rules behind it);
- the code path and the output path `findings/<repo>.md`;
- one line about the role of the other repositories, so it can explain the link.

Wait for all of them. Do not research in parallel yourself.

## Phase 3: outline

1. Run the `kb-synthesizer` agent with the base path, the journey and the work folder.
2. Run `devflow kb-plan validate --base "<base>" "<work folder>/outline.md"`. With errors, send the synthesizer back with them.
3. Read `outline.md` and show the user: the proposed tree with the **kind** of each candidate (decision, lifecycle, definition, consequence of, journey, operational, fix), the divergences and the pending decisions, each with its suggestion. Say which candidates will not become documents (consequence, operational, fix) and where they go.
4. **Stop.** Write no base document until the user answers the decisions and approves the outline. "Go ahead" approves every suggestion.
5. Write the answers to `decisions.md`, dated, one decision per item. If the user changes the tree or a kind, update `outline.md` (the text and the `kb-plan` block).
6. Record the approval: `devflow kb-plan approve --base "<base>" "<work folder>/outline.md"`. Without it, the plugin's hook blocks writing the documents.

## Phase 4: writing

1. Split the approved documents into groups of up to five, by dependency: lifecycles and rules first, then the terms they use.
2. Run one `kb-writer` agent per group, in parallel, with the base path, the work folder and the list of documents.
3. Run `devflow kb-index --base "<base>"`: it builds the lifecycles, rules and journeys sections of the context indexes. Write by hand only the rest: the context index's introduction and "where to start", and the glossary and contexts folder indexes, in the format of `index.item` in `base.yaml`.

## Phase 5: verification and review

1. Run `devflow kb-verify --base "<base>" --path "<context folder>"` and fix every error.
2. Run the `kb-reviewer` agent on the context and fix what it points out. "Outside the checklist" items: show them to the user, do not apply them.
3. Run the verification again on the whole base.
4. Show the user the list of documents written, what is still "to be confirmed" and the "outside the checklist" items. **Stop.** The user reviews the documents.

## Afterwards

- Every format, naming or style correction from the user becomes a convention in `.kb/` (see `kb-process.md`).
- When the user approves, tell them to run `/devflow:kb-close <context>`.
- A change to one document later (a fix, a new example, one more rule) goes through `/devflow:kb-edit`, not this skill.
