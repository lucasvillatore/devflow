# Interview

How devflow settles a design with the user before any work starts. The goal is that nothing the work depends on is left to a guess.

## Decisions and facts

- A **decision** is a choice the user owns: scope, behavior, trade-offs, naming, what to leave out. Ask it and wait for the answer.
- A **fact** is something that can be looked up. Look it up yourself only where it is cheap and local: the workspace, the Vault, a file the user pointed to. For a fact that lives in code, ask the user, or offer one targeted search (a grep, one file) and run it once they agree.
- A real data sample the user pastes (a payload, an API response) settles the contract it shows.

## Rounds

Each decision may open others: picking a queue raises its retry policy; dropping a field raises who still reads it. Ask in rounds:

1. List the open decisions that can be answered now, those that do not hinge on an answer you are still waiting for.
2. Ask all of them in one message, numbered. For each: a short title, the question with its options, and your recommendation with its reason.
3. Wait for the answers. Record them where the skill says (the Planning, for plan-issue).
4. Add the decisions the answers opened and start the next round.

A round looks like this:

```
**1. <title>**: <question, with the options when there are any>
Recommendation: <answer>, because <reason>.

**2. <title>**: ...
```

## Done

The interview ends when no decision is open and none was assumed in silence. Say so, sum up what was settled, and act only after the user confirms.
