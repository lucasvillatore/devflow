# Template: Business rule

## What it is

A decision the business made and that could have been otherwise ("only", "never", "always", a condition), and its practical consequence. It covers a single subject.

**It exists only if** some journey step depends on it: at least one journey links to the rule.

Not a rule:
- the expected behavior of a fix or an Issue's acceptance criteria: it stays in the Issue;
- what follows from a term's definition ("rejecting does not change the published product" is what rejecting means): it goes to the term;
- the consequence of a broader rule: it becomes an example of that rule.

Test: if someone from the business would say "of course, that is what X means", it is not a rule.

## Nature

The `nature` field of the frontmatter says what kind of decision the rule is. `kb_verify` requires the field and checks its value.

- `invariant`: "always" or "never" about the state of two or more concepts. The invariant of a single concept is a line of the Invariants section of its lifecycle, not a rule. The text of the `# Rule` section ends with the tolerance to a violation: `Refused at once.` or `Corrected within <time>.` (e.g. "Corrected within 10 minutes.").
- `condition`: holds only at the moment of an action. Prefer the Condition column of the lifecycle's transitions table; it becomes a rule only when it is a decision with examples of its own.
- `policy`: "when X happens, do Y".
- `calculation`: derives a value (a deadline, a price, a score).

The tolerance says what the business accepts, never the mechanism (lock, index): that is engineering.

## Where it lives

Standalone at the root of the context it constrains: `Business contexts/<Context>/<Rule name>.md`. Never inside a journey. Listed in the "Rules" section of the context's `index.md`.

## Name

States the policy, not the case or the technical moment. Good: "Minimum delivery time". Bad: "Zero time on update".

## Sections

- `# Rule`: one to three sentences, or a short list. Policy first, effect after. May have `##` for a subgroup (e.g. `## Trigger`) and `## To be confirmed` for undecided behavior.
- `# Example`: one sentence that explains how to read the diagrams and one `##` per scenario, each with one sentence and one diagram. See `diagrams.md`.

## Does not contain

- Links to journeys. To see where the rule applies, look at the backlinks.
- Citations, "Where it applies", tables.

## Good example

```markdown
---
type: Business rule
title: One review per order
description: Defines how many reviews the same order can have in progress.
tags: [order]
nature: condition
status: active
timestamp: 2026-01-15
---

# Rule

Each order is reviewed individually and has at most one review in progress. A new review request for an order still under review is refused.

# Example

## Request during a review

Order 123 is waiting for the credit review result. A new review request for order 123 arrives. The new request is refused.

(mermaid diagram)
```
