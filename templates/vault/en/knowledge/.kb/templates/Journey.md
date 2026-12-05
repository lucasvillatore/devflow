# Template: Journey

## What it is

The path one or more **people** (the actors) take to a business goal, from start to end. It is the root of the base: every rule exists because a journey step depends on it, and every term because documents of the journey use it. A process the business runs on its own (e.g. order approval, invoicing) is not a journey: it is a context.

## Where it lives

`Journeys/<Journey name>.md`. The name is the business goal. `Journeys/index.md` groups journeys by who walks them.

## Actors

- Listed in the frontmatter, in `actors: [...]`, and in the `# Actors` section, one line per actor: who it is and what it does in this journey.
- An actor that appears in two or more journeys becomes a term in the context's glossary, and its line links to it.
- Never a "System" actor: what the business does on its own is a step with no actor that cites the rule that decides.

## Sections

- `# Goal`: one or two sentences. What is to be achieved (the actors have their own section).
- `# Actors`: one line per actor.
- `# Flow` (optional): only when there is a real branch. One lane (`subgraph`) per actor when there are two or more; what happens with no actor stays outside the lanes. See `diagrams.md`.
- `# Steps`: numbered list, in order. Each step starts with its actor (`**Reviewer:**`) and has one sentence and at most one link, to a rule, to a lifecycle or to a context index. A step with no actor cites the rule that decides.
- `# Detours` (when there are any): one item per detour, with the link to the rule that applies.
- `# Open points` (when something is missing): every gap, one per item.

In `draft`, only `# Goal` is required. To become active, the journey needs actors and steps (`kb_verify` checks it).

## Does not contain

- The text of a rule or the content of a process. Only the link.
- System names.

## Good example

```markdown
---
type: Journey
title: Purchase with in-store pickup
description: Path of the customer from choosing the product to picking it up at a physical store.
tags: [purchase, pickup]
actors: [Customer, Clerk]
status: draft
timestamp: 2026-01-15
---

# Goal

Buy on the website and pick the product up at a physical store.

# Actors

- **Customer**: chooses the product and picks it up at the store.
- **Clerk**: hands the product over at the store.

# Steps

1. **Customer:** chooses the product and the pickup store.
2. The order goes through [Order approval](../Business%20contexts/Order%20approval/One%20analysis%20per%20order.md).
3. **Clerk:** hands the product to the customer at the store.

# Detours

- **Product out of stock at the store:** the order is transferred. [Transfer time between stores](../Business%20contexts/Stock/Transfer%20time%20between%20stores.md) applies.

# Open points

- How the customer learns that the product has arrived at the store.
```
