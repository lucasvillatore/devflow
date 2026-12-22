# Impact review

How `/devflow:review-pr` reviews a pull request: what the change does to the system, not a list of defects in the diff. The reviewer checks what the author states and looks for what the author did not look at.

Two parts: **the questions** (what to look at) and **the bar** (what the review is allowed to ask for). The bar exists because a review without one always finds something: every point comes out at the same weight, the verdict never says "this can go up", and the reader is left to sort what matters.

What the reviewer finds is recorded by `scripts/review_memory.py`, which keeps what is still missing and computes what the rules fix: the group of each point and the verdict. This file keeps the questions and the judgement; a line marked **Script** says what the script does, and the reviewer does not repeat it by hand (`skills/review-pr/SKILL.md`, "Script and agent").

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

A point is usually a chain of statements, each with its own origin; the point as a whole takes the origin of its weakest link (rule 2). **Script:** every fact is recorded with its origin and its proof ("we saw it happen" cites the journal entries of the calls that showed it; "it is in the code" carries `file:line`), and the point takes the seal of its weakest link. A fact that says something does not happen (`absence`) takes no origin from the reviewer: it is "we saw it happen" with a complete search that found nothing, or a reproduction on the system that did not reproduce it, and a deduction otherwise (also when a reproduction on an imitation reproduced it); a search that finds it, or a reproduction on the system that reproduces it, contradicts it. A claim that holds or diverges carries the same proof: `code` with `file:line`, or `seen` with journal entries. Name every question and section by what it is, never by a code ("step 1", "A.3").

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

A deduced link its conclusion depends on goes through the order of rule 2 (look for it already happening, then reproduce without writing anything). **Script:** the point stays open until each such link has a recorded search (where, over which period, how many found) and a reproduction attempt or the reason it cannot be done; a search that finds an occurrence, or a reproduction on the system (not on an imitation) that reproduces it, makes the link "we saw it happen". A search that found nothing says its coverage: everything in that place and period, or what was left out; a search that could not be made is recorded as impossible, never as zero. A link marked "we could not check" says what was tried, what stopped it and whether it stopped at the search or at the reproduction. The judgement is how far to look: stop when each link was checked as far as reading goes, or when what is left needs a write. Do not measure what would not move the point to another group of the page.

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

**Script:** each point is recorded with its category (or "outside the list") and its relation to the pull request (causes, worsens, already existed); deciding them is the reviewer's judgement. A point outside the list goes to suggestions, one unrelated to the change to "Outside this PR", and one that already existed and that the pull request does not claim to solve to "already like this"; the three need a note with what and where. A "does not solve what it says" point cites the claim it fails to deliver. The first item is the one exception to "causes or makes worse", because what a pull request left unsolved is always older than it:

- When the pull request states that it solves a problem and one case of that same problem is left, the case counts as "solves less than it states", even though it existed before. "Already like this before this PR" is only for a problem the pull request does not claim to solve.
- When the statement has two readings (a wide one the leftover case defeats, a narrow one it does not), the review does not pick. The point writes both and asks the author which one holds.
- Such a point always offers two fixes: change the code, or change the statement of the pull request so it says what the change does. **Script:** a point that cites a statement of the pull request, or whose category is "does not solve what it says", is not closed without both fixes, and, when marked with two readings, without both readings written.

### 2. How sure a point must be

- Seen happening or in the code, and inside the list: **Fix before merging**.
- Only a deduction, and inside the list: **Test before merging**, with the cheapest test that settles it, step by step.
- Outside the list, however sure: **Suggestions, the author decides**.
- Older than the pull request, and not something it claims to solve: **Already like this before this PR**.

**The weakest link decides.** Write the point as its chain of links, each with its origin. The point is as sure as the weakest link its conclusion depends on: one deduced link makes the whole point a deduction. A link that was seen but that the conclusion does not rest on (the same failure seen with another dependency) does not raise it. The title of the point carries one origin, the one that decided the group; the origin of each link stays under "Where this comes from".

**Whoever states, proves.** The author proves what the pull request states; the reviewer proves what the reviewer raises. Raising a doubt is cheap and disproving it is not, so a deduced link is the reviewer's to strengthen before it becomes a request, in this order:

1. **Look for it already happening**: logs, data, settings, read-only.
2. **Reproduce it without writing anything**: run the piece of code or a local test with the input of the case.
3. **Only then ask the author**: the point goes to "Test before merging", and says where the review looked and found nothing.

The reviewer's limit is reading. What needs a write (a deploy to a test environment, provoking a failure, changing code) and every decision (fix, or accept the risk) are the author's. The same holds the other way: a statement of the author with no proof, which reading cannot check, becomes a request for the proof; the reviewer does not investigate it for the author.

The group measures how sure the point is, not how large the fix is: a sure point that a change of wording closes is still under "Fix before merging", and says the fix may be in the text only.

**Script:** the group comes from the links the reviewer says the conclusion depends on: all "we saw it happen" or "it is in the code" is "Fix before merging"; any deduction or "we could not check" is "Test before merging". Which links the conclusion depends on is the reviewer's judgement, and it is the one that weighs most here. A statement of the author that reading could not check is listed as a request for proof. A statement that diverges from what was found needs a point that cites it and is not dropped, or the reason it is not a point (shown on the page); a point cites only a statement that diverges or could not be checked, and a statement a point cites cannot be classified again.

### 3. Every point shows where it came from and how it ends

Each point under "Fix before merging" or "Test before merging" has five items, in this order:

1. **What happens**: a concrete case (who does what, and the bad result).
2. **Where this comes from**: what we saw happen, what is in the code, what is a deduction.
3. **Weak point**: what could still show we are wrong (the case is rare, an earlier validation already blocks it, nobody saw it happen). "We did not find it" says where and over which period we looked: nothing found in a narrow search does not show it does not happen.
4. **If nothing is done**: the consequence.
5. **What we ask**: the fix, or the test step by step, and what closes the point.

The page is read by the author and by whoever decides the merge, often without opening the code. Write for that reader: the title, what happens, if nothing is done, what we ask and `plain` (what the PR does and the verdict, one sentence each) in short sentences, the business effect first (who is affected and how), the technical term only after the plain word, and no file name in a title; file:line and journal numbers go in the facts. **Script:** the page opens with the verdict (its `plain` sentence and the counts) and "In a few words" (the problem and what the PR does); then one card per point, with what happens, if nothing is done, the weak point and what we ask, and where it comes from folded under "See the proof"; one card per suggestion; and, folded under "Details", everything else ("Checked and fine", the author's decisions, the path, what was not looked at, the dropped points). A markdown table of the pull request or the Issue is shown as a table. `close` refuses without `plain`.

Without a concrete case for item 1, the point does not enter these two groups: it becomes a suggestion or is dropped. Whether the case is concrete is the reviewer's judgement. **Script:** items 1, 3, 4 and 5 are required fields of the point (`case`, `weak_point`, `if_nothing`, `ask`); item 2 is written from the point's links, each with its origin and proof.

**Dropping a point needs proof too.** **Script:** a drop has one of three reasons. *Refuted* cites facts, and holds only when each is strong: in the code with `file:line`, seen with a reproduction on the system, or a "does not happen" seen as above, never one with a partial search. *Duplicate* names another point that is not dropped, not in a cycle of duplicates with it, and in a group at least as heavy (fix, then test, then the rest). *No concrete case* says what was tried, and counts in the verdict line. A drop that does not hold leaves the point in its group, owing everything that group owes, and the page shows the attempt under "Weak point". Dropped points are listed at the end of the page and of the record. "It was already like this" and "outside this PR" are not drops: they are the relation and the category.

The author has three valid answers, and any of them closes the point: **fix it**; **show it does not happen** (run the test asked, or bring a fact that defeats the reasoning); **accept the risk in writing** on the pull request. Silence closes nothing. Suggestions carry no request: the author may ignore them without answering. **Script:** the page states these three answers after the points to fix and to test.

Example, with invented data:

> **The screen says nothing was saved, but the shipping service already has the new weight.**
> What happens: the user changes a package from 2 kg to 5 kg and, in the same save, adds a second package with a code that already exists. The new package is refused, the screen shows the error and the order keeps 2 kg; the shipping service keeps 5 kg.
> It is in the code: existing packages are updated before new ones are created (`update-packages.ts:120`); when the creation fails, the order is not saved and nothing is queued.
> Weak point: a duplicate code is already refused by an earlier validation; this needs someone creating the same code between the validation and the save.
> If nothing is done: the two systems disagree and nothing reconciles them until someone saves again.
> What we ask: create the new packages before updating the existing ones, or say why that race is acceptable.

### 4. "Nothing to fix" is a valid result

**Script:** the verdict is computed only when nothing is missing, and the line of the verdict carries the count of what was not looked at or not checked: questions not looked at, statements that could not be checked, what an answer lists as not checked, drops for lack of a concrete case, "we could not check" links a conclusion depends on, searches that could not be made and reproductions that were not possible. The verdict has three values and comes from the groups, with no interpretation:

- **Can go up**: "Fix before merging" and "Test before merging" are empty.
- **Can go up after the tests**: there are points only under "Test before merging".
- **Needs fixing**: at least one point under "Fix before merging".

"Checked and fine" is mandatory: it shows that "can go up" came from work done. **Script:** it refuses to close while that section would be empty.

### 5. What the author already decided does not come back as a request

- Decisions the author declared in the pull request or the Issue (out of scope, risk accepted, left for later) go to **"Author's decisions"**. They show on the page and are not requests.
- A declared decision is checked like any other statement before it goes there. When the author lists what changes, what is lost or what stays out, compare the list with what the code does. What matches is the author's decision. What the code does beyond the list was not declared: it goes through the bar like any other candidate. **Script:** the review does not close until each declared decision has both lists recorded, neither empty, and the fact it rests on; what only the code's list holds becomes a candidate point. A point that reopens a decision needs the fact that defeats it. Writing the code's list completely is the reviewer's judgement: the script only knows it was written.
- For each one, find the fact it rests on. While the fact stands, the decision is the author's.
- When a new fact defeats the reason, the point comes back, and the request is to revisit the decision with that fact, not "this is missing".
- Only what is written in the pull request or the Issue counts.

### 6. The second round only checks the answers

- The first round records its points and the commit it reviewed. **Script:** The script has no command for the second round yet: the record keeps the points of the first round with their group and the commit reviewed.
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

**Script:** `pending` is the check: the review closes when it lists nothing. It also warns, without blocking, about facts no conclusion cites (the page lists them) and about a promise ("will", "vai" and the like) in a point whose seal is a deduction or "we could not check".

Before `close`, what stays with the reviewer: a sentence of a point that rests on a deduction says "can", never "will"; each point really belongs to the list of rule 1; the links marked as the ones the conclusion depends on are the right ones; a search that found nothing covered what its coverage says.
