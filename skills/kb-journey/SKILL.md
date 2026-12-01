---
name: kb-journey
description: Create or evolve a journey in the knowledge base - the path actors take to a goal, with steps that point to rules - and derive from its steps the rules and terms the base still lacks. The journey is where new knowledge starts. Use when asked to create, draw, complete or reorganize a journey, or to document a flow of the product.
argument-hint: "<Journey name> [what to change] [--base <path>]"
---

# Create or evolve a journey

First read `references/kb-process.md` at the root of this plugin (two levels above this skill's directory).

1. Find the base and read the journey template in `.kb/templates/`, `.kb/style.md` and `.kb/diagrams.md`.
2. Check it is a journey: one or more **people** walk the path. If it is a process the business runs on its own, it is a business context: map the journey of the person who starts it instead.
3. Read the journeys `index.md` and, if the journey exists, its file. If a workspace of this session or the argument has an Exploration of this journey (`journey.json` with `"type": "Exploration"` and the user's `review.json` next to it; formats in `references/exploration.md` at the root of this plugin), start from it: it is the user's review of what the code does. The rules and concepts with `"ok": true` in the review, with the steps, actors and detours in the user's wording, are the proposal. A concept whose `name` differs from its `suggested` was renamed: use the new name everywhere (steps, rules, terms). A concept or rule linked to an existing document (`kb`) reuses it (the same concept is not a new term; `similar` without an answer is an open point); a rule's context says where it goes; the user's answers settle their questions. Rules and concepts not approved, unanswered questions, divergences and gaps go to the open points (never present the journey as complete while the Exploration has gaps). No `review.json` yet: when `graph.json` has an `artifact` URL, read its `explore/review` document with the `ArtifactData` tool and save it as `review.json`; without it, ask the user to review on the page first. Find what the base already has with `python3 <plugin>/scripts/kb_search.py --text "<subject>"` and `--actor "<actor>"` (`<plugin>` is two levels above this skill's directory).
4. **Actors and steps.** Name the actors (who does something) and write the steps in order, each starting with its actor (`**<actor>:**`); a step the business does on its own has no actor and cites the rule that decides. Use the rules and contexts that exist. What does not exist goes to the open points. Do not invent steps.
5. **What the steps need.** For each step, list the decisions it depends on that the base does not have yet (candidate rules, `from` this journey) and the words that need a definition, with the documents that use them (candidate terms, `used_by`; fewer than two users: explain the word in the step instead). An actor that appears in another journey too is a candidate term.
6. Show the user the actors, steps, detours, open points and the candidate rules and terms. **Stop** and wait for approval, unless the request already says exactly what to change.
7. Record the approval, one call per item: the journey (`--kind journey --target "<journey path>"`), each rule (`--kind decision --target "<rule path>" --from "<journey path>"`) and each term (`--kind definition --target "<term path>" --used-by "<path>" --used-by "<path>"`), with `python3 <plugin>/scripts/kb_plan.py add --base "<base>" --work "journey <name>" ...`, then `kb_plan.py approve --base "<base>" "<base>/.kb/work/journey <name>/plan.md"`. Without it, the plugin's hook blocks writing.
8. Write the journey with the draft status (or keep the current status of an active journey, if the change is small and the user asked). A candidate rule whose decision needs the code of a repository goes to `/devflow:kb-context <journey> <repos>`; the others are written here from their templates.
9. Update the journeys `index.md`, grouped by who walks the path, and run `python3 <plugin>/scripts/kb_index.py --base "<base>"`.
10. Run `python3 <plugin>/scripts/kb_verify.py --base "<base>"` and fix the errors.

Every format correction from the user becomes a convention in the journey template or in `.kb/style.md`.
