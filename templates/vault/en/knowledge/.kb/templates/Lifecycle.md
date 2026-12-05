# Template: Lifecycle

## What it is

The life of a business concept (e.g. Order, Customer): the states it goes through, who moves it from one state to another and what always holds about it. It is the product view of the entity or aggregate, in DDD. It is also the map of the context: from each transition, a link leads to the rule that applies in it.

**It exists only if** some journey changes the concept's state: at least one journey links to the lifecycle. A journey step that cites the lifecycle counts as a step that cites a rule.

Not a lifecycle:
- a concept without states, that only has a meaning: it is a term;
- a decision about two or more concepts at once: it is a rule (with `nature: invariant` when it always holds).

## Where it lives

Standalone at the root of the concept's context: `Business contexts/<Context>/<Concept>.md`. Listed in the "Lifecycles" section of the context's `index.md` (`kb_index.py` writes that section).

## Name

The concept's name, singular, as in the glossary. Good: "Order". Bad: "Order status", "Order flow".

## Sections

- `# Concept`: one or two sentences. What the concept is and when it is born. If the glossary has the term, link to it.
- `# States`: Name/Description blocks, non-terminal states before terminal ones. See `style.md`.
- `# Transitions`: a table with the columns From, Action, Who, To, Condition. One row per allowed transition. The condition is what must be true at the moment of the action (the precondition); it stays here and does not become a rule. When a rule applies in the transition, the cell links to it.
- `# Forbidden transitions` (optional): a list of what never happens (e.g. "From Cancelled to any state."), when the table does not make it obvious.
- `# Invariants` (optional): a list of what always holds about the concept, in any state. Each item is a business sentence that ends with the tolerance to a violation: `Refused at once.` or `Corrected within <time>.` (e.g. "Corrected within 10 minutes."). `kb_verify` checks it.
- `# Flow` (optional): a `stateDiagram-v2` diagram of the states and transitions. See `diagrams.md`.

While `draft`, only `# Concept` is required. To become active, the lifecycle needs states and transitions (`kb_verify` checks it).

## Does not contain

- The mechanism that enforces an invariant (lock, index, queue, transaction). That is engineering, not product.
- The text of a rule. Only the link, in the transition's cell.
- Links to journeys. To see which journeys move the concept, look at the backlinks.
- System, field or status code names.

## Good example

```markdown
---
type: Lifecycle
title: Order
description: States of an order, from creation to delivery or cancellation.
tags: [order]
status: draft
timestamp: 2026-01-15
---

# Concept

An order is a customer's purchase. It is born when the customer confirms the cart.

# States

## Non-terminal states

**Name:** New
**Description:** The customer confirmed the cart and the order has not been reviewed yet.

**Name:** Under review
**Description:** The order waits for the credit review.

**Name:** Approved
**Description:** The review approved the order and it waits for delivery.

## Terminal states

**Name:** Delivered
**Description:** The customer received the product.

**Name:** Cancelled
**Description:** The order no longer goes on.

# Transitions

| From | Action | Who | To | Condition |
| :-- | :-- | :-- | :-- | :-- |
| New | asks for a review | Customer | Under review | [One review per order](One%20review%20per%20order.md) |
| Under review | approves | Analyst | Approved | the customer's credit covers the value |
| Under review | cancels | Customer | Cancelled | |
| Approved | delivers | Courier | Delivered | the customer is at the address |

# Forbidden transitions

- From Delivered or Cancelled to any state.

# Invariants

- An approved order always has a delivery address. Refused at once.
- The order's value is the sum of its items. Corrected within 10 minutes.

# Flow

(stateDiagram-v2 diagram)
```
