# Exploration

The files of one journey exploration, in `<workspace>/exploration/<journey slug>/` (the folder name in the configured language, e.g. `exploracao/`; the files inside keep these names in every language). Written by `kb-explore` and `scripts/journey_graph.py`, read by `kb-journey`. The user sees them only through the page (`devflow journey-graph render`), published as an Artifact or opened locally.

| File | Written by | What |
| :-- | :-- | :-- |
| `graph.json` | `devflow journey-graph` | the search: nodes (entry points), edges, events (for the animation), cuts, repositories read (branch, commit) |
| `results/<node id>.json` | `journey-tracer` | what one node does (format in `agents/journey-tracer.md`) |
| `journey.json` | `kb-explore` | the journey for review, product first (below); `"type": "Exploration"` |
| `review.json` | `kb-explore`, from the page | the user's review (below) |
| `page.html` | `devflow journey-graph render` | the page, when it is opened locally instead of published |

## journey.json

Product words everywhere except `evidence` and `technical`. Ids are short and stable (`s1`, `r1`, `c1`, `q1`, `d1`): the review points to them. A step is shown and referred to as **P** plus its number (`s3` is P3), and a graph node by its number (`N7`): the user uses them in the conversation ("merge P3 and P4", "cut N7"), so a step keeps its id when others are merged or removed.

```json
{
  "type": "Exploration",
  "title": "<journey title>",
  "summary": "<three to five lines: what the person wants, who takes part, where it starts and ends>",
  "counts": {"steps": 0, "rules_new": 0, "rules_in_base": 0, "rules_differ": 0, "concepts": 0, "gaps": 0},
  "actors": [{"name": "<actor>", "description": "<one line>"}],
  "start": "s1",
  "steps": [{
    "id": "s1", "actor": "<actor or empty>", "text": "<what happens, one product sentence>",
    "detail": "<one or two lines on what changes for the person>",
    "next": ["s2"], "detours": ["s3"], "nodes": ["<graph node ids this step comes from>"], "flows": ["A"],
    "rules": [{"id": "r1", "text": "<condition → consequence, with the concepts' names>",
               "status": "new|in-base|differs", "kb": "<base path or null>", "divergence": "<base says / code does>",
               "context": "<business context name>", "context_kb": "<base path of the context or null>",
               "inferred": false, "evidence": ["path:line"]}],
    "variants": ["<branch not followed: for whom or when the path changes>"],
    "goal": false,
    "findings": [{"kind": "read|write|transform|condition|failure|order", "target": "<...>", "text": "<...>", "evidence": "path:line"}],
    "technical": {"repo": "<name>", "commit": "<sha>", "evidence": ["path:line"], "out": ["<kind> <label> → <next>"]}
  }],
  "concepts": [{"id": "c1", "suggested": "<business name>", "meaning": "<one sentence>",
                "code_names": ["<class, enum, status, field>"], "evidence": ["path:line"],
                "kb": "<base path or null>", "relation": "new|same|similar", "steps": ["s1"]}],
  "questions": [{"id": "q1", "text": "<business question>", "recommendation": "<...>", "step": "s2"}],
  "gaps": [{"node": "<graph node id>", "label": "<what>", "status": "no-access|out-of-scope|capped|external|after-goal|depth-limit|skipped|pruned",
            "why": "<reason>", "step": "<step where the path stopped>"}],
  "comparison": {"target": "<what the flows update>", "flows": ["A", "B"],
                 "items": [{"id": "d1", "aspect": "<the field or rule compared>", "kind": "rule|data|timing",
                            "by_flow": {"A": {"text": "<what A does>", "step": "s2", "evidence": ["path:line"]},
                                        "B": {"text": "<what B does>", "step": "s7", "evidence": ["path:line"]}},
                            "difference": "<what differs and what it causes>", "kb": "<base path or null>",
                            "base_says": "<the base's rule, when there is one>", "matches_base": "A|B|none|unknown",
                            "question": "q3"}]}
}
```

`flows` (only when flows are compared) says which flows a step belongs to; `findings` (only with a focus or a target) lists what the step does with it. `comparison` exists only when flows are compared: one item per aspect where the flows can differ, including the ones where they agree (`difference` empty), so the user sees the whole picture; which flow is right is never decided here (`matches_base` only says what the base says), it is a question.

A step is what the actor or the business does, not a hop of the graph: consecutive nodes that are one thing for the person share one step (`nodes` lists them). `next` is the main path; `detours` are the steps reached only on a variant.

## The page's data

Published as an Artifact (with the `db` capability), the page keeps what the user does in two documents of the artifact's database, collection `explore`: `cuts` (`{"ids": [...]}`, the whole set of cut nodes) and `review` (the format below). `graph.json` records the Artifact URL (`artifact`). Read them with the `ArtifactData` tool. Opened locally, the page keeps them in the browser and offers a "Copy review" button.

## review.json

Copied by `kb-explore` from the page when the user says the review is done; absent until then.

```json
{
  "rules": {"r1": {"ok": true, "text": "<the user's wording, when changed>"}},
  "concepts": {"c1": {"ok": true, "name": "<final name>", "kb": "<base path the user linked, or null>"}},
  "steps": {"s1": {"text": "<the user's wording, when changed>"}},
  "answers": {"q1": "<the user's answer>"},
  "merges": [{"ids": ["s3", "s4"], "text": "<the merged step's wording>"}],
  "comparison": {"d1": {"verdict": "A|B|neither|unknown", "note": "<why>"}},
  "notes": "<free text>",
  "saved_at": "<timestamp>"
}
```

Merged steps (`merges`) become one step with the merged wording, the rules and concepts of all of them, and the identifier of the first (shown as P3+P4). A comparison verdict says which flow does it right: its rule is the proposal, and the other flow's behavior is recorded as a divergence to fix (an open point that names the flow and the evidence); `neither` and `unknown` are open points. A concept whose `name` differs from its `suggested` was renamed: the new name is used everywhere. A concept or rule with a `kb` link reuses that document. Only what has `"ok": true` is absorbed; the rest becomes open points. Cut branches (`"cut": true` nodes in `graph.json`) are out of the review.
