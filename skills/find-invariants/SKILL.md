---
name: find-invariants
description: (Experimental) Find the data invariants of an epic or feature - "always" and "never" statements about the state of the database - by crossing the epic, the schema and the code, and keep them in the workspace's invariants registry with the query that finds violations; then review them on a page, apply the user's decisions and the challenger's verdicts by script, write the invariants into the knowledge base (lifecycles and invariant rules) and pack them for test scenarios. Use when the user asks to find invariants, "what can never happen in the database", or before writing test scenarios that check the database.
argument-hint: "<epic or Issue> [<repository/module>] [--name <workspace>]"
---

# Find invariants

An invariant is a statement about the **state of the data** that holds at any moment. It becomes a query that looks for violations and must come back empty. "The operator must review" is not an invariant: it is about process, not state.

Run `devflow ctx` first: its JSON gives `vault`, `language`, `plugin` (this plugin's root, `<plugin>` below), `workspace` and `profile`. Without the `devflow` command, ask the user to run `/devflow:setup` and stop. Then read `<plugin>/references/workspace.md`. Every command below is `devflow invariants ...`.

## Names, not numbers

An invariant is named by its **base document** and its **statement**: `Store: Two stores never share a code.` There is no `INV-01`. A hole (a write path without the protection) is named by a short business name: `Signature without a lock on the user`. Reviews, verdicts and holes refer to invariants by that name; the scripts check that every name resolves.

## Inputs

Ask for what is missing before starting:

1. **Epic** (file, pasted text or Issue). Without one, work from the schema and code and say so.
2. **Repository and module**. Read the repository's root CLAUDE.md first, and its `CONTEXT.md` and `PENDENCIAS.md` when they exist. When the code is on a branch, find the base (ask; default `dev`) and run `git diff --stat <base>...<branch>`; read files with `git show <branch>:<path>`. Never switch branches or touch the user's working tree. The diff sets the focus; existing code only counts as another path that writes the same tables.
3. **Schema**: migrations, DDL or ORM entities. Find it; ask only when it is not there.
4. **Workspace**: the registry is `invariants.yaml` in the workspace, named in the configured language (`invariantes.yaml` in pt-BR), with `type: Invariants`.

## Steps

### 1. Epic, section by section

| Where | Question | Example |
|---|---|---|
| States | What data does each state **require**? | Every approved partner has an approval date and approver |
| States | What data does each state **forbid**? | No draft has an approval date |
| Forbidden transitions | What trace would a forbidden transition leave? | No history row leaves Rejected |
| "Never/always" rules | How does the rule show in the database? | No approval with an inactive tax id on the approval date |
| Actors | Who can never be the author of what? | The approver is not the creator |
| Side effects | Does every action leave its trace? | Every approval has a history row |
| Touched data | Do parent and child agree? | Current state = last state of the history |

A rule of the epic that is not about data goes to the questions, not the registry.

### 2. Schema, column by column

For each table the epic or the code touches: nullability per state, every `*_id` resolves, uniqueness (partial: "only one active"), impossible values, duplicated values that must agree, totals that must close, time order (`created_at <= updated_at`). Note what the database **already guarantees** (NOT NULL, UNIQUE, CHECK, FK): it stays in the registry with `guarantee: constraint <name>` and needs no query.

### 3. Code, what it protects

- Every validation that throws protects an invariant. Say which.
- For each one, find **every path that writes** the same table: other use cases, jobs, queue consumers, scripts, admin, data migrations. A path that writes without the validation is a **hole**.
- Locks and transactions exist to protect something. Say what.
- A candidate that comes **only from the code** may copy a bug: put it in a doubt for the business.

### 4. Write each invariant into the registry

Three layers, in this order: the **business** sentence (the epic's language: no table, column, class or enum), **why** it exists and an **example** with a concrete name that shows the damage, then the **technical** sentence and the query.

```yaml
type: Invariants
title: Invariants of partner onboarding
workspace: <workspace id>
invariants:
  - document: Partner                     # the base document it lives in: the lifecycle of a concept,
                                          # or an invariant rule when it crosses concepts
    context: Onboarding                   # only when the document does not exist yet (a new rule)
    statement: Every approved partner has the approval date and the operator who approved.
    tolerance: Refused at once.           # one of the base's invariants.tolerance phrases
    why: Rule R2 records who approved and when. The audit reads both.
    example: The operator approves Silva Realty. The partner shows "approved" with no date and no author.
    technical: Every partner with status APPROVED has approved_at and approved_by not null.
    test: {kind: journey, how: approve a partner on the screen and check both columns}
    scope: [Partner]                      # concepts; two or more = between concepts
    protection: none                      # database | aggregate | transaction | lock | none
    category: state×data
    origin: epic R2; schema (nullable columns); code ApprovePartner.java:42
    query: |
      SELECT id FROM partner
      WHERE status = 'APPROVED'
        AND (approved_at IS NULL OR approved_by IS NULL);
    expects: 0 rows
    guarantee: none in the database       # or: only in the code | constraint <name>
    constraint: CHECK (status <> 'APPROVED' OR (approved_at IS NOT NULL AND approved_by IS NOT NULL))
    status: candidate                     # candidate | confirmed | violated | discarded (+ discarded_because)
    replaces: [Earlier statement.]        # written by apply when a statement is rewritten; base replaces that line in place
holes:
  - name: Approval without a lock
    path: The approval reads the payment without locking it.
    where: ApproveOrder.java:40
    invariants: ["Payment covers the order: The approved payment covers the order total."]
    risk: Two approvals at once leave the order paid twice. Rare.
    options:
      - {title: Lock the order, how: ..., difficulty: low, effort: 2 hours, pros: ..., cons: ...}
    recommended: 0
    recommendation: Lock the order; the approval already locks it elsewhere.
    difficulty: low
    test: Two approvals run in parallel; only one goes through.
    after: {"Payment covers the order: The approved payment covers the order total.": {protection: lock, how: ...}}
constraints: ["`CHECK (...)` - what it guarantees."]
questions: {decided: [...], open: [...]}
```

Writing rules:
- One statement per invariant. An "and" joining two ideas means two invariants.
- `document` is the title of a base document. One concept: its lifecycle (the statement becomes a line of its invariants section). Two or more concepts in scope: an invariant rule named after the policy (the statement becomes its rule text).
- The tolerance says what the business accepts, never the mechanism: "Refused at once." when a violation for a few seconds costs the business something; otherwise "Corrected within <time>." and the query becomes a periodic reconciliation.
- `test.kind`: `journey` (the normal screen or API gets there), `concurrency` (two actions at once), `time` (an expired deadline or a moved clock), `provider` (simulating an external system's answer), `legacy-data` (only a direct insert creates the violation: the query is a monitor, a journey test does not cover it).
- The query **looks for violations** and returns the row's identifier, in the repository's SQL dialect. Use real table and column names read in the code; write "(inferred)" when inferred.
- `protection` is what prevents the violation today. Ask "if this is false for a few seconds, does the business lose something?": yes needs database, aggregate or lock; less than that is a hole.
- A doubt (a business question the epic and the code do not answer) goes in the invariant's `doubt`: `question`, `finding`, `options`, `recommended`, `recommendation`, `user_decides: true` when only the user can choose.

Run `devflow invariants check <registry> --base <knowledge base>` until it says ok.

### 5. Adversarial review

Launch the `invariant-challenger` agent with the registry path, the epic, the repository/module and the **decision sources**: the registry's `questions.decided`, the `Decisions` of the workspace's `index.md` and the Planning, when they exist. Decision sources are the user's records, not your reasoning; do not pass your reasoning.

It writes `invariant-review.json` (named in the configured language) next to the registry: one verdict per invariant with an origin - `decided` (a recorded decision answers it, cited), `fact` (the code or schema proves it), `new-question`. Apply it with `devflow invariants apply <registry> <verdicts.json>`: rewrites and discards with origin decided or fact go in without asking; new questions become doubts. Tell the user one line with how many were applied, then only the new questions.

### 6. Review page

`devflow invariants page <registry>` writes the page next to the registry (a theme at `<vault>/devflow/invariants-theme.css` is used when present). The user marks reviewed, decides each hole, picks options and notes, then clicks "Copy review" and pastes it. Save the JSON block as it came and run `devflow invariants apply <registry> <review.json>`; regenerate the page. Never patch the page or the registry by hand for a review.

### 7. Validate (only with the user's yes)

Running the queries is optional and needs the user's yes in the chat. Read only, on a replica or the environment the user names (`devflow:dbq` when it is on). Never write, run DDL or add constraints; never read or show credentials. 0 rows → `confirmed`; rows and the rule holds → `violated` (show the count, never personal data); rows and the business accepts them → rewrite with the exception explicit.

### 8. Into the base, and the scenario pack

When the user approves the invariants:
1. `devflow invariants check <registry> --ready --base <base>` must say ok: nothing to be confirmed, no doubt without a chosen option, no hole without a decision.
2. `devflow invariants base <registry> --base <base>` shows the diff: the invariants section of each lifecycle and the rule text of each invariant rule. Lines of a section that are not in the registry stay and are listed. A missing lifecycle is written with kb-context; a new rule gets its example diagram there too.
3. The written documents need an approved kb plan (`devflow kb-plan add ... --approve` after the user approves the diff in the chat). Then `devflow invariants base <registry> --base <base> --write`, and `devflow kb-index` and `devflow kb-verify` on the base.
4. `devflow invariants scenarios <registry> --base <base>` writes the scenario pack: each invariant's base document and statement with its query and test. It fails while a statement is not in the base.

## Answer in the terminal

One statement per sentence, active voice: the registry path, the number of invariants, the worst holes (up to 5) and the questions that block. Do not propose code fixes beyond the constraints unless asked.

## Signs of a bad invariant (discard or rewrite)

- It is about process or screens, not data.
- It does not become a query.
- It says "usually" or "in general": a rule with an unwritten exception.
- It repeats a constraint the database already has without saying so.
