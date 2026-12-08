# Impact review

How `/devflow:review-pr` reviews a pull request: what the change does to the system, not a list of defects in the diff. The reviewer checks what the author states and looks for what the author did not look at.

Two parts: **the questions** (what to look at) and **the bar** (what the review is allowed to ask for). The bar exists because a review without one always finds something: every point comes out at the same weight, the verdict never says "this can go up", and the reader is left to sort what matters.

## Sources

- **Independent.** The review uses the pull request (title, description, diff, commits, checks), the Issue it links, the code of the repositories involved, and facts read from the environment. In the first round it does not read the workspace of the change (analyses, investigations, diagnoses, plans, Tasks) nor anyone's earlier conclusions about it: another reviewer with the same pull request must be able to reach the same conclusions.
- **Read-only.** No writes to databases, queues, repositories or the pull request. Follow the user's rules for queries. A source that is out of reach is recorded as not checked; never worked around.
- **Entry points come from the code** (a search for callers), never from the description or from memory.
- To confirm a secret in a log, query whether the attribute exists, never its value.

## Where each statement comes from

Every statement says its origin, in the reader's words (translated to the configured language):

- **We saw it happen**: in production or in a test, with the proof (command, query or log, and the output).
- **It is in the code**: with `file:line`.
- **It is a deduction**: the reasoning; nobody saw it happen yet. The text says "can", never "will".
- **We could not check**: what was missing and how to check it.

One point may combine them. Name every question and section by what it is, never by a code ("step 1", "A.3").

## The questions

### Before the diff

Read only the title and body of the pull request (not the file list) and the Issue.

1. The problem, in one or two sentences.
2. For a fix: the **mechanism** (how it fails) and the **trigger** (what makes it happen in production, who fires it, how often). For a feature: the capability that is missing and who needs it.
3. How to tell, in production, that the change worked.
4. What the author declares as not confirmed, out of scope, accepted or left for later.
5. The Issue against the description: what the Issue asks and the pull request does not do, and the reverse.

### What the author states

List every checkable statement of the description (a number, "before it was like this", "no risk in X", a route, a setting) and check each against the base branch and against production. Keep what holds and what diverges.

### A large pull request

Say how you cut it and what stayed out. Give a share of the effort to every kind of change present; do not let one kind (the data path, the screen) take it all.

### Every pull request

1. **The full path.** From entry to exit, including what the diff does not touch and the neighbouring system that receives what this code produces. Read the neighbour on its production branch, not on whatever is checked out.
2. **Entry points.** For each changed function or module, climb the callers up to every route, handler, queue consumer, job, cron or screen that reaches it. Say which ones the pull request mentions.
3. **What changes for callers and consumers.** For each entry point: before and after (response, error, time, side effect). Include whoever consumes what the code produces: events, logs, files, records.
4. **One real occurrence, end to end.** When the pull request fixes something that happens in production, take one real case and follow it through every system.
5. **Proof.** Each new or changed test: would it fail without the change? Does it go through the real path or a mock, and a mock of what? In which commit was it written, and what had already changed before it? Is the "before" of the description the base of the pull request?
6. **Going back.** Can the code be reverted? Does the data written while it was live go back too?

### By kind of change

A pull request may be of more than one kind.

**A flow that writes to or calls other systems**

1. **Where it runs, and the time budget.** Inside a transaction, a lock, a loop, a batch? In parallel with what? Calls per item × timeout, against the limit of whoever calls, in the worst case seen.
2. **Failure in the middle.** If it stops here, in what state is each system? What happens on the next attempt (redelivery, another click, the next batch)? Does anything reconcile?
3. **Each dependency down.** Does the code block or let through? Do neighbouring dependencies treat failure the same way?
4. **Facts of the environment.** Versions, indexes, settings, timeouts, volume. What the pull request states and did not measure.
5. **Signal in production.** What would show the change is wrong? Does the alert that existed still see the problem?

**A screen**

1. Every action the user had on the old screen (drag, delete, change a type, view) and where it is on the new one.
2. The exact text of each error, before and after, including errors born on the screen itself.
3. What the user can do while the request is in flight.
4. Which component the tests replace with a stub.
5. Open the screen when you can. When you cannot, say so under "Not looked at": interaction regressions do not come out of reading.

**A refactor**

1. Was the characterization written before any behavior change?
2. Did the refactor come with a rule change in the same pull request? Separate them.
3. Callers that relied on an undocumented behavior.

**A business rule**

1. List the possible values of each field already stored and count each one: what does the new rule do with them?
2. Is the decision written where a reviewer can read it (the Issue, the pull request)?

### When to stop measuring

Stop measuring a point when no result would move it to another group of the page.

## The bar

### 1. What can hold a merge

Only what falls in this list, and only when the pull request causes it or makes it worse:

- it does not solve what it says it solves (or solves less than it states);
- a wrong result;
- lost data;
- a leak;
- a broken caller or consumer;
- a state nothing repairs.

A partial solution the author declared as partial does not count under the first item: it counts when the pull request states that it solves and the evidence shows otherwise. Everything outside the list is a suggestion. A problem that existed before the pull request goes to its own section.

### 2. How sure a point must be

- Seen happening or in the code, and inside the list: **Fix before merging**.
- Only a deduction, and inside the list: **Test before merging**, with the cheapest test that settles it, step by step.
- Outside the list, however sure: **Suggestions, the author decides**.
- Older than the pull request: **Already like this before this PR**.

### 3. Every point shows where it came from and how it ends

Each point under "Fix before merging" or "Test before merging" has five items, in this order:

1. **What happens**: a concrete case (who does what, and the bad result).
2. **Where this comes from**: what we saw happen, what is in the code, what is a deduction.
3. **Weak point**: what could still show we are wrong (the case is rare, an earlier validation already blocks it, nobody saw it happen).
4. **If nothing is done**: the consequence.
5. **What we ask**: the fix, or the test step by step, and what closes the point.

Without a concrete case for item 1, the point does not enter these two groups: it becomes a suggestion or is dropped.

The author has three valid answers, and any of them closes the point: **fix it**; **show it does not happen** (run the test asked, or bring a fact that defeats the reasoning); **accept the risk in writing** on the pull request. Silence closes nothing. Suggestions carry no request: the author may ignore them without answering.

Example, with invented data:

> **The screen says nothing was saved, but the shipping service already has the new weight.**
> What happens: the user changes a package from 2 kg to 5 kg and, in the same save, adds a second package with a code that already exists. The new package is refused, the screen shows the error and the order keeps 2 kg; the shipping service keeps 5 kg.
> It is in the code: existing packages are updated before new ones are created (`update-packages.ts:120`); when the creation fails, the order is not saved and nothing is queued.
> Weak point: a duplicate code is already refused by an earlier validation; this needs someone creating the same code between the validation and the save.
> If nothing is done: the two systems disagree and nothing reconciles them until someone saves again.
> What we ask: create the new packages before updating the existing ones, or say why that race is acceptable.

### 4. "Nothing to fix" is a valid result

The verdict has three values and comes from the groups, with no interpretation:

- **Can go up**: "Fix before merging" and "Test before merging" are empty.
- **Can go up after the tests**: there are points only under "Test before merging".
- **Needs fixing**: at least one point under "Fix before merging".

"Checked and fine" is mandatory: it shows that "can go up" came from work done.

### 5. What the author already decided does not come back as a request

- Decisions the author declared in the pull request or the Issue (out of scope, risk accepted, left for later) go to **"Author's decisions"**. They show on the page and are not requests.
- For each one, find the fact it rests on. While the fact stands, the decision is the author's.
- When a new fact defeats the reason, the point comes back, and the request is to revisit the decision with that fact, not "this is missing".
- Only what is written in the pull request or the Issue counts.

### 6. The second round only checks the answers

- The first round records the open points and the commit it reviewed.
- In the second round each point is marked **closed** (fixed, the test showed it does not happen, or the risk was accepted in writing) or **still open** (the answer does not settle it, and why).
- Read only what changed since the commit of the first round. Do not look for new problems in the rest of the pull request.
- Exception: when the fixes changed more than was asked, the new part gets a full review.
- Recompute the verdict from the points left.

### 7. A question to the author enters only when the answer changes something

- The test for each question: "if the author answers A, what changes? And B?". When nothing changes either way, drop it.
- A question that stays belongs to a point and goes inside it, under "What we ask". There is no "Questions to the author" section: a section that exists gets filled.
- A request dressed as a question becomes a request or is dropped.
- What the review saw in passing and is unrelated to the change goes to the short section **"Outside this PR"**, which nobody has to answer.

## Before closing

Check every sentence of the verdict and of each point against its origin: where it is a deduction the text says "can". Check each point against the list of rule 1 and the five items of rule 3; move or drop what does not hold.
