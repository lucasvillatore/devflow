---
name: kb-edit
description: Add, change or remove one or a few knowledge base documents (a rule, a term, an example, a journey's text) without researching repositories - classifies each candidate, stops for the user's approval, records it in a kb plan, writes from the template, verifies and rebuilds the indexes. Use when the user asks to add, fix, improve, merge or remove a specific base document, or to record a rule or term found in a session.
argument-hint: "<what to add or change> [--base <path>]"
---

# Change one base document

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Then read `<plugin>/references/kb-process.md`, in particular "What becomes a document".

For a new business context or a subject that needs the code of several repositories, use `/devflow:kb-context` instead; for a journey's steps, `/devflow:kb-journey`.

1. Find the base and read `.kb/base.yaml`, `.kb/style.md`, `.kb/diagrams.md` and the template of each type involved.
2. Read what exists: the documents named in the request, the index of their folder, and the rules and terms that could already own the fact (search the base by the key words). One owner per fact.
3. Classify each candidate with a kind (decision, lifecycle, definition, consequence of <rule>, journey, operational, fix) and say why, in one line. A decision or a lifecycle needs its origin, the journey whose step depends on it; a definition needs at least two documents that use it (`devflow kb-search --text "<word>"` lists them). Without an origin it does not become a document: a rule no journey needs waits for its journey (`/devflow:kb-journey`), a word used once is explained in that text. For a decision, apply the test of the rule template ("of course, that is what X means" is not a rule). A consequence becomes a change to the broader rule, not a new file. Operational and fix do not go into the base: say where they go.
4. Show the user, per candidate: the kind, the target file (new or existing) and what changes, with the new text when it is short. **Stop** until the user approves. Removing a document is part of this list and needs the same approval.
5. Record the approval, one call per approved item:

   `devflow kb-plan add --base "<base>" --work "<short name>" --kind <kind> --target "<path>" [--of "<rule path>"] [--from "<journey path>"] [--used-by "<path>" ...] --note "<one line>"`

   and then `devflow kb-plan approve --base "<base>" "<base>/.kb/work/<short name>/plan.md"`. Without it, the plugin's hook blocks writing.
6. Write or change the documents, following the template, the style and the diagrams. A new document gets the draft status; a small change to an active document keeps it active only when the user asked. Remove an approved document with the shell (`rm`), after the approval.
7. Run `devflow kb-index --base "<base>"` and `devflow kb-verify --base "<base>"`, and fix the errors you caused.
8. Show what changed and what is still a draft. To activate an approved document: `/devflow:kb-close <file>`.

Every format correction from the user becomes a convention in `.kb/` (see `kb-process.md`).
