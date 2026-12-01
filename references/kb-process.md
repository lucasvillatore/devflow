# Knowledge base process

Shared reference for every `kb-*` skill and agent of devflow. Read it before any action.

## Three layers

1. **Framework (devflow):** the process, the roles and the checks. It knows nothing about a specific business.
2. **Base configuration (`<base>/.kb/`):** types, templates, names, style, diagram colors and review checklist. **Every format decision comes from here.** Never use a format that is not in the configuration.
3. **Content (`<base>/`):** journeys, business contexts, rules, terms.

Folder names, type names, section names and status values are whatever `.kb/base.yaml` says, in the base's own language (`language`). This file uses the English role names (journey, business context, business rule, process part, term, draft, active).

## Finding the base

- If the user passed `--base <path>`, use it.
- Otherwise read `vault` from `~/.config/devflow/config.json`. The base is `<vault>/knowledge/`, and it must contain `.kb/base.yaml`.
- If neither works, stop and tell the user to run `/devflow:setup`.

## Configuration files

| File | Content |
| :--- | :--- |
| `.kb/base.yaml` | Folders, types, required sections per type, status values, names, the `to_be_confirmed` marker, forbidden phrases and terms, folders to skip |
| `.kb/templates/<Type>.md` | The template of each document type, with the rules of each section and a good example |
| `.kb/style.md` | How to write |
| `.kb/diagrams.md` | How to draw the mermaid diagrams and the colors per state |
| `.kb/review-checklist.md` | What the reviewer checks |

## Work folder

Each business context under construction has a work folder. Each phase delivers a file, so the process can resume in another session:

```
<base>/.kb/work/<Context>/
├── sources.md            repositories and branches used
├── findings/<repo>.md    researcher output, one per repository
├── outline.md            synthesizer output: proposed tree, divergences, pending decisions, kb-plan block
├── plan.md               kb-plan block of a change made without research (`kb-edit`, `kb-journey`)
└── decisions.md          the user's decisions, dated
```

## What each document is

Based on DDD. The journey is the root: every other document exists because a journey needs it.

| Document | In DDD | What it is | Exists only if |
| :-- | :-- | :-- | :-- |
| Journey | close to Domain Storytelling | the path one or more actors take to a goal, in steps | it is the root; active only with actors and steps |
| Business rule | policy / invariant | a decision the business made that could have been otherwise | a journey step depends on it (a journey links to it) |
| Term | Ubiquitous Language | a word with its own sense in the business | two or more documents cite it and it does not explain itself |
| Business context | Bounded Context | the boundary where each word has one sense and the rules apply: a folder with an index | it has at least one rule |

New knowledge starts from a journey: map its steps and actors (`kb-journey`), then, per step, the decisions it depends on (rules), then the words that need a definition (terms), then the context each rule belongs to. Terms belong to the context's glossary; the root glossary holds only terms shared by several contexts. An actor that appears in two or more journeys is a term. With the `traceability` block of `base.yaml`, `kb_verify` reports every active document that breaks this chain, and `kb_plan.py` refuses an item without its origin.

## What becomes a document

Every candidate gets a **kind** before anything is written, recorded in a `kb-plan` block (format in `scripts/kb_plan.py`):

- **decision**: a business rule, in a context folder. Only decisions become rules. Its origin: `from`, the journey whose step needs it.
- **definition**: a term, in a glossary folder. Its origin: `used_by`, at least two documents that use it; with fewer, the word is explained in the text instead.
- **journey**: a journey, in the journeys folder.
- **consequence** of a broader rule: it goes into that rule (as an example or a sentence), not into a new document.
- **operational**: a repository fact; the repository profile (`references/projects.md`), not the base.
- **fix**: the expected behavior of a fix or an Issue's acceptance criteria; it stays in the Issue and the PR.

Test for a decision: if someone from the business would say "of course, that is what X means", it is not a rule.

## Scripts

Deterministic work goes through the plugin's scripts (`<plugin>/scripts/`), never by hand:

| Script | Does |
| :-- | :-- |
| `kb_verify.py` | mechanical checks: frontmatter, types, the folder of each type, sections, links, forbidden phrases, generated index sections up to date, and traceability (orphan rules, terms cited too little, contexts without rules, journeys' actors and steps) |
| `kb_index.py` | builds the generated sections of the context indexes (rules of the folder, journeys that cite them) |
| `kb_plan.py` | validates a kb-plan block (with the origin of each rule and term), records the user's approval (`approve`), adds an item (`add`, with `--from` and `--used-by`), answers whether a path is covered (`allows`) |
| `kb_close.py` | draft -> active after checking each document as active (sections and traceability), timestamp, the entry in the base's single `log.md`, archiving the work folder |
| `kb_search.py` | searches the base by type, tag, actor, status or text and shows who cites whom (links and term names); reads the base on each call, `--dump` writes the result to a file |
| `kb_guard.py` | plugin hook: blocks writing a base document that no approved kb plan covers, and every base document while `.kb/base.yaml` is missing |
| `kb_check.py` | plugin hook (after Write, Edit and Bash): runs `kb_verify.py` on the base documents just written and returns their problems to Claude; in `skip_folders` the folder error is ignored |

Downloaded code stays outside the base, in the session's temporary directory.

## Gates

The process has mandatory stops. A stop only ends with an explicit answer from the user in the chat.

1. **Research** → **Outline** → **stop: the user decides and approves the outline**. The approval is recorded with `kb_plan.py approve <outline.md>`; only then can the documents be written (`kb_guard.py`).
2. **Draft writing** → **Verification** → **Review** → **stop: the user reviews the documents**.
3. **Closing**: only documents the user approved move from the draft status to the active status.

## User corrections become configuration

When the user corrects format, naming, style, structure or a diagram:

1. Apply the correction to the document.
2. Record the convention in `.kb/`: in the type's template, `style.md`, `diagrams.md`, `review-checklist.md` or `base.yaml`. Use the most specific file.
3. Write the convention as a general rule, with the reason and a short example. Do not write the particular case.
4. If the correction contradicts an existing convention, replace the old one. Do not keep both.
5. Never record the convention only in the agent's memory. The configuration is what other users and the reviewer see.

**Business** decisions (what is a rule, what is a defect, what a term means) are not conventions. They go to the work folder's `decisions.md` and, on closing, to the base's `log.md`.

## Never

- Query a production database without an explicit request from the user.
- Present a code behavior as a business rule when nobody decided it. Use the base's `to_be_confirmed` marker from `base.yaml`.
- Move a document to the active status without the user's approval.
- Write the name of a system, service, queue, endpoint, table or class in the base.
- Write a base document outside a kb skill, or before the user approved its kind in the chat. The hook blocks it; do not work around it with shell commands.
- Turn an Issue's acceptance criteria or a fix's expected behavior into a rule (kind **fix**).
- Edit the generated sections of an index by hand: run `kb_index.py`.
