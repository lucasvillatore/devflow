#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import traceback

import review_memory

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "review_memory.py")
GUARD = os.path.join(HERE, "task_guard.py")
WATCH = os.path.join(HERE, "review_watch.py")
ROOT = os.path.dirname(HERE)

BODY = "\n".join([
    "## Summary", "",
    "The sync job retries each failed call three times.", "",
    "No credentials appear in the error log.", "",
    "- Errors lose the headers and the body",
    "- No retry for timeouts", "",
    "Reversible: revert the PR.", ""])
PR = {
    "title": "Fix retries in the sync job", "body": BODY, "url": "https://github.com/acme/shop/pull/7",
    "baseRefName": "main", "headRefName": "fix/retries", "headRefOid": "abc1234def5678", "author": {"login": "dev1"},
    "commits": [{"oid": "c1c1c1c", "messageHeadline": "retry timeouts"}],
    "statusCheckRollup": [{"name": "build", "conclusion": "SUCCESS"}, {"context": "lint", "state": "FAILURE"}],
    "reviews": [{"author": {"login": "rev1"}, "state": "APPROVED", "body": ""},
                {"author": {"login": "rev2"}, "state": "COMMENTED", "body": "SECRET-REVIEW-BODY the retry is wrong"}],
    "comments": [{"author": {"login": "rev3"}, "body": "SECRET-COMMENT why not a queue?"}],
}
INLINE = [{"user": {"login": "rev2"}, "body": "SECRET-INLINE rename this", "path": "sync.py", "line": 3}]
ISSUE = {"key": "ABC-1", "title": "Sync alert",
         "description": "The error alert fires every day.\n\nThe API token shows up in the error logs.",
         "comments": [{"author": "ana", "body": "Please keep the batch running."}]}
CLAIMS, DECISIONS = [1, 2, 5, 7], [3, 4]

FAKE_GH = "\n".join([
    "#!/usr/bin/env python3",
    "import json, os, sys",
    "if os.environ.get('FAKE_GH_LOG'):",
    "    open(os.environ['FAKE_GH_LOG'], 'a').write(json.dumps(sys.argv[1:]) + '\\n')",
    "if os.environ.get('FAKE_GH_FAIL'):",
    "    sys.stderr.write('gh: not found\\n')",
    "    sys.exit(1)",
    "args = sys.argv[3:] if sys.argv[1:2] == ['-R'] else sys.argv[1:]",
    "if args[0:2] == ['pr', 'view']:",
    "    print(open(os.environ['FAKE_GH_PR']).read())",
    "elif args[0] == 'api':",
    "    print(open(os.environ['FAKE_GH_INLINE']).read())",
    "else:",
    "    sys.exit(2)", ""])


class Box:
    def __init__(self, tmp, language="en"):
        self.home = tmp
        self.vault = os.path.join(tmp, "vault")
        self.ws = os.path.join(self.vault, "issues", "ABC-1")
        os.makedirs(os.path.join(self.ws, "scripts"))
        os.makedirs(os.path.join(tmp, ".config", "devflow"))
        json.dump({"vault": self.vault, "language": language},
                  open(os.path.join(tmp, ".config", "devflow", "config.json"), "w"))
        bin_dir = os.path.join(tmp, "bin")
        os.makedirs(bin_dir)
        gh = os.path.join(bin_dir, "gh")
        open(gh, "w").write(FAKE_GH)
        os.chmod(gh, 0o755)
        for name, data in (("pr.json", PR), ("inline.json", INLINE), ("issue.json", ISSUE)):
            json.dump(data, open(os.path.join(tmp, name), "w"))
        self.session = "sess-test"
        self.env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp, "PATH": bin_dir + os.pathsep + os.environ["PATH"],
                    "FAKE_GH_PR": os.path.join(tmp, "pr.json"), "FAKE_GH_INLINE": os.path.join(tmp, "inline.json"),
                    "CLAUDE_CODE_SESSION_ID": self.session}
        self.count = 0
        self.folder = os.path.join(self.ws, "review-pr-7")
        self.state_file = os.path.join(self.folder, "review.json")

    def raw(self, *args, env=None, stdin=None):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, encoding="utf-8",
                              env=env or self.env, cwd=self.home, input=stdin)

    def run(self, command, data=None, *extra):
        args = [command, "--workspace", "ABC-1", "--pr", "7", *extra]
        if data is not None:
            self.count += 1
            path = os.path.join(self.ws, "scripts", f"in{self.count}.json")
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            args += ["--input", path]
        return self.raw(*args)

    def ok(self, command, data=None, *extra):
        r = self.run(command, data, *extra)
        assert r.returncode == 0, f"{command} refused: {r.stderr}{r.stdout}"
        return r.stdout

    def refused(self, command, data, why):
        before = self.snapshot()
        r = self.run(command, data)
        assert r.returncode != 0 and why in r.stderr, f"{command} should refuse with {why!r}: {r.stderr}{r.stdout}"
        assert self.snapshot() == before, f"{command} wrote something while refusing"

    def rec(self, section, data):
        return self.ok("record", {section: data})

    def rec_refused(self, section, data, why):
        self.refused("record", {section: data}, why)

    def open(self, *extra):
        r = self.raw("open", "--workspace", "ABC-1", "--pr", "7", "--issue-file", os.path.join(self.home, "issue.json"), *extra)
        assert r.returncode == 0, r.stderr
        return r.stdout

    def state(self):
        return json.load(open(self.state_file, encoding="utf-8"))

    def snapshot(self):
        if not os.path.isdir(self.folder):
            return {}
        return {os.path.relpath(os.path.join(d, n), self.ws): open(os.path.join(d, n), "rb").read()
                for d, _, names in os.walk(self.folder) for n in names}

    def pending(self):
        r = self.run("pending")
        assert r.returncode == 0, r.stderr
        return r.stdout

    def question_ids(self):
        return [q["id"] for q in self.state()["questions"]]

    def settle(self, claims=CLAIMS, decisions=DECISIONS, complete=True):
        self.ok("classify", [{"item": i, "kind": "claim"} for i in claims] + [{"item": i, "kind": "decision"} for i in decisions]
                + [{"item": i, "kind": "context"} for i in range(1, 11) if i not in claims + decisions])
        data = {"checks": [{"item": i, "result": "holds", "origin": "code", "evidence": f"sync.py:{i}"} for i in claims],
                "compares": [{"item": i, "author_list": ["a"], "code_list": ["a"], "rests_on": "the PR says so"} for i in decisions],
                "answers": [{"question": q, "status": "answered", "answer": "read it"} for q in self.question_ids()]}
        state = self.state()
        if complete and not state["before"]:
            data["before"] = {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."}
        if complete and not state.get("kinds_choice"):
            data["kinds"] = {"none": "only the core questions apply"}
        if complete and not state.get("plain"):
            data["plain"] = {"pr": "The sync job stops failing the whole batch on one timeout.",
                             "verdict": "It can go up once the retry is tested."}
        self.ok("record", data)
        if complete:
            self.ok("comments")

    def hook(self, mode, tool, session=None, agent=None, raw=None, **tool_input):
        data = {"session_id": session or self.session, "cwd": self.home, "hook_event_name": "PostToolUse",
                "tool_name": tool, "tool_input": tool_input, "tool_response": {"output": "SECRET-RESPONSE"}}
        if agent:
            data["agent_id"] = agent
        return subprocess.run([sys.executable, WATCH, mode], input=raw if raw is not None else json.dumps(data),
                              capture_output=True, text=True, env=self.env)

    def journal(self):
        path = os.path.join(self.folder, "journal.jsonl")
        return [json.loads(line) for line in open(path, encoding="utf-8")] if os.path.exists(path) else []

    def look(self, tool="Bash", **tool_input):
        r = self.hook("journal", tool, **(tool_input or {"command": "grep -c x app.log"}))
        assert r.returncode == 0, r.stderr
        return self.journal()[-1]["id"]

    def fact(self, text, origin, evidence="sync.py:10", journal=None):
        data = {"text": text, "origin": origin, "evidence": evidence}
        if origin == "seen":
            data["journal"] = journal or [self.look()]
        out = self.rec("facts", data)
        return int(out.split("fact ")[1].split()[0])

    def point(self, **fields):
        out = self.rec("points", fields)
        return int(out.split("point ")[1].split()[0])

    def group_of(self, point):
        return next(line for line in self.ok("show").splitlines() if line.startswith(f"point {point} ["))


def five(**more):
    return {"case": "A user saves twice and loses the first change", "weak_point": "rare in practice",
            "if_nothing": "data is lost", "ask": "fix the order", **more}


def sandbox(test):
    def wrapper():
        with tempfile.TemporaryDirectory() as tmp:
            test(Box(tmp))
    wrapper.__name__ = test.__name__
    return wrapper


@sandbox
def test_open_collects_splits_and_locks(box):
    out = box.open("--kinds", "flow")
    state = box.state()
    texts = [i["text"] for i in state["items"]]
    assert texts == ["The sync job retries each failed call three times.", "No credentials appear in the error log.",
                     "Errors lose the headers and the body", "No retry for timeouts", "Reversible: revert the PR.",
                     "The error alert fires every day.", "The API token shows up in the error logs.",
                     "Please keep the batch running.", "Fix retries in the sync job", "Sync alert"], texts
    assert [i["source"] for i in state["items"]] == ["pr", "pr", "pr", "pr", "pr", "issue", "issue", "issue-comment", "pr", "issue"]
    assert [i["id"] for i in state["items"]] == list(range(1, 11)) and all(i["kind"] is None for i in state["items"])
    pr = state["pr"]
    assert pr["title"] == "Fix retries in the sync job" and pr["commit"] == "abc1234def5678" and pr["repository"] == "shop"
    assert pr["base"] == "main" and pr["commits"][0]["message"] == "retry timeouts"
    assert {"name": "build", "state": "SUCCESS"} in pr["checks"] and {"name": "lint", "state": "FAILURE"} in pr["checks"]
    assert pr["approvals"] == [{"author": "rev1", "state": "APPROVED"}], pr["approvals"]
    assert state["issue"]["key"] == "ABC-1" and state["round"] == 1 and not state["closed"]
    assert len(state["questions"]) == 6 + 5 and all(q["status"] is None for q in state["questions"])
    assert state["comments"]["count"] == 3 and state["comments"]["released"] is False
    pending = box.pending()
    assert pending.count("classify") == 10 and "Question 11" in pending, pending
    for text in (out, pending, box.ok("show")):
        assert "SECRET" not in text, "locked comments leaked"
    again = box.raw("open", "--workspace", "ABC-1", "--pr", "7")
    assert again.returncode != 0 and "already open" in again.stderr, again.stderr


@sandbox
def test_open_without_issue_and_with_failures(box):
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7")
    assert r.returncode == 0 and box.state()["issue"] is None and len(box.state()["items"]) == 6, r.stderr
    other = Box(os.path.join(box.home, "second"))
    r = other.raw("open", "--workspace", "ABC-1", "--pr", "7", env={**other.env, "FAKE_GH_FAIL": "1"})
    assert r.returncode != 0 and "gh" in r.stderr and not os.path.exists(other.folder), r.stderr
    r = box.raw("open", "--workspace", "NOPE-9", "--pr", "7")
    assert r.returncode != 0 and "workspace not found" in r.stderr


@sandbox
def test_open_range(box):
    repo = os.path.join(box.home, "repo")
    os.makedirs(repo)

    def git(*a):
        return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    open(os.path.join(repo, "a.txt"), "w").write("1")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    git("checkout", "-q", "-b", "work")
    open(os.path.join(repo, "a.txt"), "w").write("2")
    git("commit", "-q", "-am", "second change")
    head = git("rev-parse", "HEAD")
    r = box.raw("open", "--workspace", "ABC-1", "--range", "main..work", "--repo", repo)
    assert r.returncode == 0, r.stderr
    key = f"range-{head[:7]}"
    assert key in r.stdout and os.path.isdir(os.path.join(box.ws, f"review-pr-{key}")), r.stdout
    state = json.load(open(os.path.join(box.ws, f"review-pr-{key}", "review.json")))
    assert state["pr"]["commit"] == head and state["pr"]["commits"][0]["message"] == "second change"
    assert state["pr"]["number"] is None and state["items"] == [] and state["pr"]["checks"] == []


@sandbox
def test_every_item_must_be_classified_and_every_claim_checked(box):
    box.open()
    box.refused("classify", {"item": 1, "kind": "opinion"}, "kind")
    box.refused("classify", {"item": 99, "kind": "claim"}, "no item 99")
    box.rec_refused("checks",{"item": 1, "result": "holds", "evidence": "x"}, "not a claim")
    box.rec_refused("compares",{"item": 1, "author_list": [], "code_list": [], "rests_on": "x"}, "not a decision")
    box.ok("classify", [{"item": 1, "kind": "claim"}, {"item": 3, "kind": "decision"}])
    pending = box.pending()
    assert "Claim 1:" in pending and "check" in pending and "Decision 3:" in pending and "compare" in pending, pending
    assert pending.count("classify") == 8, pending
    box.rec_refused("checks",{"item": 1, "result": "holds"}, "evidence")
    box.rec_refused("checks",{"item": 1, "result": "maybe", "evidence": "x"}, "result")
    box.rec("checks",{"item": 1, "result": "unverifiable", "evidence": "needs production access"})
    assert "Claim 1:" not in box.pending()
    box.ok("classify", {"item": 1, "kind": "context"})
    assert box.state()["items"][0]["result"] is None


@sandbox
def test_a_claim_that_diverges_needs_a_point_or_a_reason(box):
    box.open()
    box.settle()
    box.rec("checks",{"item": 2, "result": "diverges", "origin": "code", "evidence": "log.py:9 prints the header"})
    assert "Claim 2 diverges" in box.pending()
    box.rec("checks",{"item": 2, "result": "diverges", "origin": "code", "evidence": "log.py:9 prints the header",
                     "no_point_reason": "only the staging config does it"})
    assert "Claim 2 diverges" not in box.pending()
    box.rec("checks",{"item": 5, "result": "diverges", "origin": "code", "evidence": "revert.py:12 leaves rows behind"})
    assert "Claim 5 diverges" in box.pending()
    fact = box.fact("the revert leaves rows", "code")
    box.point(title="The revert leaves rows", category="unrepaired-state", relation="causes", claim=5, links=[fact], **five(),
              exits={"code": "clean the rows", "statement": "say it is not reversible"})
    assert "Claim 5 diverges" not in box.pending()
    box.rec_refused("points",{"title": "x", "claim": 3}, "claim")


@sandbox
def test_a_declared_decision_is_compared_with_the_code(box):
    box.open()
    box.ok("classify", {"item": 3, "kind": "decision"})
    box.rec_refused("compares",{"item": 3, "author_list": ["headers"], "code_list": ["headers"]}, "rests_on")
    out = box.rec("compares",{"item": 3, "author_list": ["Headers", "the body."], "code_list": ["headers", "The body", "the stack"],
                             "rests_on": "the PR says logs stay small"})
    assert "1 candidate" in out and "the stack" in out, out
    state = box.state()
    candidate = state["points"][0]
    assert candidate["title"] == "the stack" and candidate["from_item"] == 3 and candidate["category"] is None
    assert state["items"][2]["compared"] is True and state["items"][2]["only_in_author_list"] == []
    assert "Point 1: category" in box.pending() and "Decision 3" not in box.pending()
    box.rec("compares",{"item": 3, "author_list": ["headers", "the body", "the cache"], "code_list": ["headers", "the body", "the stack"],
                       "rests_on": "the PR says logs stay small"})
    state = box.state()
    assert len(state["points"]) == 1 and state["items"][2]["only_in_author_list"] == ["the cache"]
    box.rec("points",{"point": 1, "category": "outside-list", "note": "the stack is dropped too"})
    assert box.group_of(1).startswith("point 1 [suggestion]"), box.group_of(1)
    assert "Point 1" not in box.pending()


@sandbox
def test_questions_have_three_answers_and_each_asks_for_its_part(box):
    box.open()
    q = box.question_ids()[0]
    box.rec_refused("answers",{"question": q, "status": "answered"}, "answer")
    box.rec_refused("answers",{"question": q, "status": "not-applicable"}, "reason")
    box.rec_refused("answers",{"question": q, "status": "not-looked", "tried": "grep"}, "blocked_by")
    box.rec_refused("answers",{"question": q, "status": "not-looked", "blocked_by": "no access"}, "tried")
    box.rec_refused("answers",{"question": q, "status": "done"}, "status")
    box.rec_refused("answers",{"question": 99, "status": "answered", "answer": "x"}, "no question 99")
    assert f"Question {q}:" in box.pending()
    box.rec("answers",{"question": q, "status": "not-applicable", "reason": "the PR only renames a field"})
    box.rec("answers",{"question": q + 1, "status": "not-looked", "tried": "searched the repo", "blocked_by": "the consumer lives elsewhere"})
    box.rec("answers",{"question": q + 2, "status": "answered", "answer": "one entry point, the nightly job"})
    pending = box.pending()
    assert f"Question {q}:" not in pending and f"Question {q + 1}:" not in pending and f"Question {q + 2}:" not in pending, pending
    assert pending.count("Question ") == 3, pending


@sandbox
def test_comments_of_other_reviewers_stay_locked_until_questions_are_answered(box):
    box.open()
    r = box.run("comments")
    assert r.returncode != 0 and "unanswered" in r.stderr and "SECRET" not in r.stdout + r.stderr, r.stderr
    box.settle()
    out = box.ok("comments")
    assert "SECRET-COMMENT" in out and "SECRET-REVIEW-BODY" in out and "SECRET-INLINE" in out and "rev2" in out, out
    assert box.state()["comments"]["released"] is True


@sandbox
def test_a_fact_has_an_origin_and_a_proof(box):
    box.open()
    box.rec_refused("facts",{"text": "t", "origin": "guess", "evidence": "e"}, "origin")
    box.rec_refused("facts",{"text": "t", "origin": "seen"}, "evidence")
    box.rec_refused("facts",{"origin": "seen", "evidence": "e"}, "text")
    fact = box.fact("it fails", "deduced", "same path as the other failure")
    box.rec_refused("searches",{"fact": fact, "where": "logs"}, "period")
    box.rec_refused("searches",{"fact": fact, "where": "logs", "period": "30 days"}, "result")
    box.rec_refused("searches",{"fact": 99, "where": "logs", "period": "30 days", "result": 0}, "no fact 99")
    box.rec_refused("reproductions",{"fact": fact, "result": "reproduced"}, "text")
    box.rec_refused("reproductions",{"fact": fact, "result": "maybe", "text": "x"}, "result")


def a_point_with_a_deduced_link(box):
    box.open()
    box.settle()
    seen = [box.fact("the wrapper hands the whole error to the runtime", "code", "wrapper.py:94"),
            box.fact("the runtime logs it with the headers", "seen", "seen with another error, in production"),
            box.fact("no catch on the path", "code", "worker.py:28")]
    deduced = box.fact("the other API error leaves with the token", "deduced", "same error type, same path")
    box.rec("checks", {"item": 2, "result": "diverges", "origin": "code", "evidence": "wrapper.py:94"})
    point = box.point(title="The token can still leave through the runtime log", category="leak", relation="preexisting", claim=2,
                      links=seen + [deduced], **five(), exits={"code": "catch it", "statement": "say only the job logs are clean"})
    return point, seen, deduced


@sandbox
def test_the_weakest_link_decides_the_group(box):
    point, seen, deduced = a_point_with_a_deduced_link(box)
    assert box.group_of(point).startswith(f"point {point} [test]") and "seal: deduced" in box.group_of(point), box.group_of(point)
    assert f"link fact {deduced} (deduced): look for it already happening" in box.pending(), box.pending()
    box.rec("searches",{"fact": deduced, "where": "error logs", "period": "30 days", "result": 0, "complete": True})
    pending = box.pending()
    assert box.group_of(point).startswith(f"point {point} [test]")
    assert "look for it already happening" not in pending and f"link fact {deduced} (deduced): try to reproduce" in pending, pending
    out = box.rec("searches",{"fact": deduced, "where": "the runtime error line", "period": "30 days", "result": 2, "journal": [box.look()]})
    assert "seen" in out
    assert box.group_of(point).startswith(f"point {point} [fix]") and "seal: code" in box.group_of(point), box.group_of(point)
    assert "try to reproduce" not in box.pending()
    assert box.state()["facts"][deduced - 1]["origin"] == "seen"


@sandbox
def test_reproducing_or_saying_why_not_closes_the_last_request(box):
    point, _, deduced = a_point_with_a_deduced_link(box)
    box.rec("searches",{"fact": deduced, "where": "error logs", "period": "30 days", "result": 0, "complete": True})
    box.rec("reproductions",{"fact": deduced, "result": "not-possible", "text": "it needs a failure of the other API"})
    assert f"Point {point}" not in box.pending(), box.pending()
    assert box.group_of(point).startswith(f"point {point} [test]")
    box.rec("reproductions",{"fact": deduced, "result": "reproduced", "on": "system", "text": "ran the committed code with the case",
                         "journal": [box.look()]})
    assert box.group_of(point).startswith(f"point {point} [fix]")


@sandbox
def test_an_unverified_link_sends_the_point_to_test(box):
    box.open()
    box.settle()
    fact = box.fact("the consumer reads the field", "unverified", "the consumer is in a repository we cannot open")
    p = box.point(title="A consumer may break", category="broken-consumer", relation="causes", links=[fact], **five())
    assert box.group_of(p).startswith(f"point {p} [test]") and "seal: unverified" in box.group_of(p)
    pending = box.pending()
    assert "(deduced)" not in pending and f"link fact {fact} (unverified)" in pending and "stopped_at" in pending, pending
    box.rec_refused("facts", {"fact": fact, "tried": "t", "blocked_by": "b", "stopped_at": "elsewhere"}, "stopped_at")
    code = box.fact("the field is renamed", "code", "model.py:3")
    box.rec_refused("facts", {"fact": code, "tried": "t"}, "unverified")
    box.rec("facts", {"fact": fact, "tried": "asked for read access", "blocked_by": "the repository is private"})
    assert f"link fact {fact} (unverified)" in box.pending(), "all three are needed"
    box.rec("facts", {"fact": fact, "stopped_at": "search"})
    assert f"Point {p}" not in box.pending(), box.pending()


@sandbox
def test_outside_the_list_and_older_than_the_pr(box):
    box.open()
    box.settle()
    fact = box.fact("the name is unclear", "code")
    p1 = box.point(title="Unclear name", category="outside-list", note="rename at sync.py:3")
    p2 = box.point(title="Old leak", category="leak", relation="preexisting", links=[fact], note="old")
    p3 = box.point(title="Seen in passing", category="unrelated", note="the docs are old")
    p4 = box.point(title="Not a real problem", category="leak",
                   drop={"reason": "no-concrete-case", "tried": "an input that passes the earlier validation"})
    out = box.ok("show")
    assert f"point {p1} [suggestion]" in out and f"point {p2} [already]" in out and f"point {p3} [outside]" in out, out
    assert f"point {p4} [dropped]" in out
    assert "Point " not in box.pending(), box.pending()
    box.rec_refused("points",{"point": p2, "claim": 99}, "claim")
    box.rec("checks", {"item": 2, "result": "diverges", "origin": "code", "evidence": "wrapper.py:94"})
    box.rec("points",{"point": p2, "claim": 2})
    pending = box.pending()
    assert f"Point {p2}: offer both exits" in pending and f"Point {p2}: write the missing items" in pending, pending
    assert box.group_of(p2).startswith(f"point {p2} [fix]")
    box.rec("points",{"point": p2, "two_readings": True, "exits": {"code": "catch", "statement": "reword"}, **five()})
    assert f"Point {p2}: write both readings" in box.pending()
    box.rec("points",{"point": p2, "readings": ["no log leaks anything", "the logs this code writes are clean"]})
    assert "Point " not in box.pending(), box.pending()


@sandbox
def test_a_point_needs_category_relation_links_and_its_items(box):
    box.open()
    box.settle()
    p = box.point(title="Something")
    assert f"Point {p}: category" in box.pending()
    box.rec("points",{"point": p, "category": "lost-data"})
    assert f"Point {p}: relation" in box.pending()
    box.rec("points",{"point": p, "relation": "causes"})
    assert f"Point {p}: link at least one fact" in box.pending()
    fact = box.fact("rows are overwritten", "code")
    box.rec("points",{"point": p, "links": [{"fact": fact, "depends": False}]})
    assert f"Point {p}: link at least one fact" in box.pending()
    box.rec("points",{"point": p, "links": [{"fact": fact, "depends": True}]})
    pending = box.pending()
    assert f"Point {p}: write the missing items (case, weak_point, if_nothing, ask)" in pending, pending
    box.rec("points",{"point": p, "case": "a user saves twice"})
    assert "(weak_point, if_nothing, ask)" in box.pending()
    box.rec("points",{"point": p, **five()})
    assert f"Point {p}" not in box.pending() and box.group_of(p).startswith(f"point {p} [fix]")
    box.rec_refused("points",{"point": p, "category": "nonsense"}, "category")
    box.rec_refused("points",{"point": p, "links": [99]}, "no fact 99")
    box.rec_refused("points",{"title": ""}, "title")
    box.rec_refused("points",{"point": 99, "title": "x"}, "no point 99")


@sandbox
def test_not_solved_needs_the_pr_sentence_and_both_exits(box):
    box.open()
    box.settle()
    fact = box.fact("the retry skips timeouts", "code", "sync.py:44")
    p = box.point(title="Timeouts are not retried", category="not-solved", relation="causes", links=[fact], **five())
    pending = box.pending()
    assert f"Point {p}: the claim of the PR" in pending and f"Point {p}: offer both exits" in pending, pending
    box.rec("checks", {"item": 1, "result": "diverges", "origin": "code", "evidence": "sync.py:44"})
    box.rec("points",{"point": p, "claim": 1, "exits": {"code": "retry timeouts"}})
    assert "offer both exits" in box.pending()
    box.rec("points",{"point": p, "exits": {"code": "retry timeouts", "statement": "say timeouts are not retried"}})
    assert f"Point {p}" not in box.pending()


@sandbox
def test_the_verdict_comes_from_the_groups_and_counts_what_was_not_looked_at(box):
    box.open()
    assert "verdict: not yet" in box.ok("show") and box.run("close").returncode != 0
    box.settle()
    box.rec("answers",{"question": 1, "status": "not-looked", "tried": "searched the repo", "blocked_by": "no access"})
    box.rec("answers",{"question": 2, "status": "not-applicable", "reason": "the PR changes no entry point"})
    box.rec("checks",{"item": 7, "result": "unverifiable", "evidence": "needs production access"})
    shown = box.ok("show")
    assert "verdict: can-go-up" in shown and "not-looked=1 unverifiable=1" in shown, shown
    deduced = box.fact("it breaks", "deduced")
    p = box.point(title="A test point", category="wrong-result", relation="causes", links=[deduced], **five())
    box.rec("searches",{"fact": deduced, "where": "logs", "period": "7 days", "result": 0, "complete": True})
    box.rec("reproductions",{"fact": deduced, "result": "not-possible", "text": "needs a write"})
    assert "verdict: after-tests" in box.ok("show")
    seen = box.fact("it breaks for real", "seen")
    box.point(title="A fix point", category="leak", relation="causes", links=[seen], **five())
    assert "verdict: needs-fixing" in box.ok("show")
    fix_point = len(box.state()["points"])
    box.rec("points",{"point": p, "drop": {"reason": "duplicate", "point": fix_point}})
    assert "verdict: needs-fixing" in box.ok("show")


@sandbox
def test_checked_and_fine_cannot_be_empty(box):
    box.open()
    box.ok("classify", [{"item": i, "kind": "context"} for i in range(1, 11)])
    for q in box.question_ids():
        box.rec("answers",{"question": q, "status": "not-looked", "tried": "t", "blocked_by": "b"})
    box.rec("before", {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."})
    box.rec("kinds", {"none": "only the core questions apply"})
    box.rec("plain", {"pr": "Nothing could be looked at.", "verdict": "It cannot close yet."})
    box.ok("comments")
    assert "Checked and fine is empty" in box.pending()
    r = box.run("close")
    assert r.returncode != 0 and "Checked and fine" in r.stderr
    box.rec("answers",{"question": 1, "status": "answered", "answer": "the only path is the nightly job"})
    assert "Checked and fine" not in box.pending()


@sandbox
def test_close_refuses_with_pending_and_writes_nothing(box):
    box.open()
    before = box.snapshot()
    r = box.run("close")
    assert r.returncode != 0 and "pending" in r.stderr and "Item 1" in r.stderr, r.stderr
    assert box.snapshot() == before and not box.state()["closed"]
    assert not [n for n in os.listdir(box.folder) if n.endswith((".html", ".md"))], os.listdir(box.folder)


def finished_review(box):
    box.open()
    box.settle()
    deduced = box.fact("the token <b>leaves</b> in the log", "deduced", "same path & same type")
    code = box.fact("the wrapper hands over the error", "code", "wrapper.py:94")
    box.rec("checks", {"item": 2, "result": "diverges", "origin": "code", "evidence": "wrapper.py:94"})
    p = box.point(title='The "token" can leave through the log', category="leak", relation="preexisting", claim=2,
                  links=[code, deduced], **five(case="The job fails & the log shows <script>x</script>"),
                  exits={"code": "catch it", "statement": "reword the sentence"})
    box.rec("searches",{"fact": deduced, "where": "error logs", "period": "30 days", "result": 0, "complete": True})
    box.rec("reproductions",{"fact": deduced, "result": "reproduced", "on": "imitation", "text": "a local script that mimics the runtime"})
    box.point(title="Unclear name", category="outside-list", note="rename at sync.py:3")
    box.point(title="Docs are old", category="unrelated", note="docs/readme.md is old")
    box.rec("checks",{"item": 5, "result": "unverifiable", "evidence": "we have no run of the revert"})
    box.rec("path",{"steps": [{"name": "Wrapper", "note": "wrapper.py:94", "mark": "changed"},
                              {"name": "Runtime log", "note": "where it fails", "mark": "fail"}],
                    "consumers": [{"who": "the nightly job", "what": "gets the new error", "mentioned": True}]})
    return p


@sandbox
def test_close_builds_the_page_and_the_record(box):
    finished_review(box)
    out = box.ok("close")
    assert "verdict: after-tests" in out, out
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    record = open(os.path.join(box.folder, "review.md"), encoding="utf-8").read()
    assert 'lang="en"' in page and "Fix retries in the sync job" in page and "{{" not in page
    assert 'class="card verdict test"' in page and "Can go up after the tests" in page
    assert "&lt;script&gt;" in page and "<script>x" not in page and "&lt;b&gt;leaves&lt;/b&gt;" in page
    title = page.split('<article class="card finding">')[1].split("<dl>")[0]
    assert "<h3>1. The &quot;token&quot; can leave through the log</h3>" in title, title
    assert '<span class="tag test">Test before merging</span>' in title, title
    assert title.count('class="chip') == 1 and "chip deduced" in title, title
    assert "wrapper.py:94" in page and "error logs" in page and "30 days" in page
    assert '<article class="card"><h3>2. Unclear name</h3><div>rename at sync.py:3</div></article>' in page, "one card per suggestion"
    assert '<article class="card"><h3>Docs are old</h3><div>docs/readme.md is old</div></article>' in page
    order = [page.index(mark) for mark in (
        'class="card verdict', "In a few words</h2>", "What needs action before merging</h2>", 'class="answers"',
        "Suggestions, the author decides</h2>", "Outside this PR</h2>", "Details</h2>", "<summary>Checked and fine (",
        "<summary>Proof we ask the author for (1)", "<summary>Author&#x27;s decisions (2)", "<summary>The path of the change", "<footer>")]
    assert order == sorted(order), order
    assert "<details open" not in page and '<a href="https://github.com/acme/shop/pull/7">Open the pull request</a>' in page
    assert "we have no run of the revert" in page and "Not looked at" in page and "nightly job" in page
    assert page.count("Reversible: revert the PR.") == 1, "an unchecked claim appears once"
    assert "Reproduced on an imitation" in page and "a local script that mimics the runtime" in page
    for banned in ("vault", "Vault", "workspace", "devflow", "SECRET"):
        assert banned not in page, banned
    assert record.startswith("---\ntype: Review\n") and "verdict: after-tests" in record and "commit: abc1234def5678" in record
    assert "round: 1" in record and "pr: shop#7" in record and "\n- test: " in record and "# Not looked at" in record, record
    assert "[open]" not in record and "\n- suggestion: Unclear name" in record, record
    state = box.state()
    assert state["closed"] is True and state["rounds"][0]["commit"] == "abc1234def5678" and state["rounds"][0]["verdict"] == "after-tests"
    assert state["rounds"][0]["points"][0]["group"] == "test"
    after = box.snapshot()
    for command, data in (("classify", {"item": 1, "kind": "claim"}), ("record", {"facts": [{"text": "x", "origin": "code", "evidence": "e:1"}]}),
                          ("record", {"points": [{"title": "t"}]}), ("record", {"answers": [{"question": 1, "status": "answered", "answer": "a"}]}),
                          ("close", None)):
        r = box.run(command, data)
        assert r.returncode != 0 and "closed" in r.stderr, (command, r.stderr)
    assert box.snapshot() == after


def test_pt_br_page():
    with tempfile.TemporaryDirectory() as tmp:
        box = Box(tmp, "pt-BR")
        finished_review(box)
        box.ok("close")
        names = sorted(os.listdir(box.folder))
        assert names == ["comments.locked.json", "review.json", "revisao.html", "revisao.md"], names
        page = open(os.path.join(box.folder, "revisao.html"), encoding="utf-8").read()
        record = open(os.path.join(box.folder, "revisao.md"), encoding="utf-8").read()
        assert 'lang="pt-BR"' in page and "Pode subir depois dos testes" in page and "Testar antes de subir" in page, page[:300]
        assert "Fix before merging" not in page and "Test before merging" not in page and "Not looked at" not in page
        for words in ("O que precisa de ação antes de subir", "Detalhes", "Abrir o pull request", "Conferido e certo (", "Fora deste PR"):
            assert words in page, words
        assert "verdict: after-tests" in record and "# Pontos" in record and "# Não olhamos" in record, record


@sandbox
def test_a_page_with_no_points_says_can_go_up(box):
    box.open()
    box.settle()
    out = box.ok("close")
    assert "verdict: can-go-up" in out
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    assert 'class="card verdict ok"' in page and "Fix before merging" not in page and "Checked and fine" in page
    assert "What needs action" not in page and 'class="answers"' not in page and "Nothing was left out." in page


def test_a_markdown_table_becomes_a_table():
    body = "\n".join(["Results:", "| Input | Result |", "|---|:---:|", "| `a\\|b` | **422** <b>x</b> |", "| | kept |", "", "After."])
    items = [item["text"] for item in review_memory.split_items(body)]
    assert len(items) == 2 and "\n" not in items[0], "the record keeps the table in one line"
    for text in (items[0], body):
        page = review_memory.md(text)
        assert page.startswith("Results:") and "<thead><tr><th>Input</th><th>Result</th></tr></thead>" in page, page
        assert "<tr><td><code>a|b</code></td><td><strong>422</strong> &lt;b&gt;x&lt;/b&gt;</td></tr>" in page, page
        assert "<tr><td></td><td>kept</td></tr>" in page and "---" not in page, page
    assert review_memory.md(body).endswith("</table></div>\n\nAfter.")
    two = review_memory.md("| A | |---| | 1 | then | B | C | |---|---| | 2 | 3 | see `x|y`")
    assert two.count("<table>") == 2 and "then" in two and two.endswith("see <code>x|y</code>"), two


def test_a_table_that_does_not_add_up_stays_as_text():
    for text in ("| a | b | |---|---| | 1 | | 2 | 3 |", "| a | b | |---|---| | 1 | 2 | 3 |", "| a | |---|---| | 1 | 2 |",
                 "the rule is `|---|---|`", "a | b", "```\n| a |\n|---|\n| 1 |\n```"):
        page = review_memory.md(text)
        assert "<table" not in page and page.count("|") == text.count("|"), page


@sandbox
def test_the_journal_records_inputs_and_never_responses(box):
    box.open()
    assert box.look("Bash", command="grep -c Authorization app.log") == 1
    assert box.look("mcp__logs__run_query", nrql="SELECT count(*) FROM Log WHERE message LIKE '%x%'") == 2
    for tool, inputs in (("Read", {"file_path": "/repo/src/sync.py"}), ("Grep", {"pattern": "retry", "path": "/repo"}),
                         ("WebFetch", {"url": "https://example.com/doc"})):
        box.look(tool, **inputs)
    entries = box.journal()
    assert [e["id"] for e in entries] == [1, 2, 3, 4, 5] and entries[0]["tool"] == "Bash", entries
    assert entries[0]["input"]["command"] == "grep -c Authorization app.log" and entries[1]["input"]["nrql"].startswith("SELECT")
    assert all(e["time"] for e in entries)
    raw = open(os.path.join(box.folder, "journal.jsonl"), encoding="utf-8").read()
    assert "SECRET-RESPONSE" not in raw and "tool_response" not in raw, "responses are never recorded"
    before = len(box.journal())
    for tool, inputs in (("Bash", {"command": f"devflow review-memory pending --workspace ABC-1 --pr 7"}),
                         ("Bash", {"command": "python3 /x/scripts/review_memory.py show --workspace ABC-1 --pr 7"}),
                         ("Bash", {"command": "devflow ctx"}),
                         ("Read", {"file_path": os.path.join(box.folder, "review.json")}),
                         ("Read", {"file_path": os.path.join(ROOT, "references", "impact-review.md")}),
                         ("Read", {"file_path": os.path.join(box.ws, "scripts", "in1.json")}),
                         ("Write", {"file_path": "/repo/a.py", "content": "x"}), ("Edit", {"file_path": "/repo/a.py"}),
                         ("Agent", {"prompt": "go"}), ("TodoWrite", {"todos": []})):
        assert box.hook("journal", tool, **inputs).returncode == 0
    assert len(box.journal()) == before, "only investigation calls are recorded"
    box.hook("journal", "Bash", agent="agent-1", command="ls /repo")
    assert box.journal()[-1]["agent"] == "agent-1" and box.journal()[-1]["id"] == before + 1
    assert "agent" not in box.journal()[0]


@sandbox
def test_the_journal_follows_the_session_and_never_breaks_a_call(box):
    assert box.hook("journal", "Bash", command="ls").returncode == 0
    assert not os.path.exists(os.path.join(box.folder, "journal.jsonl")), "no review open: nothing is written"
    box.open()
    box.hook("journal", "Bash", session="other-session", command="ls /elsewhere")
    assert box.journal() == [], "another session is not this review's"
    for raw in ("", "not json", "[]", json.dumps({"session_id": 5}), json.dumps({"tool_name": "Bash"})):
        r = box.hook("journal", "Bash", raw=raw)
        assert r.returncode == 0, (raw, r.stderr)
        r = box.hook("gate", "Bash", raw=raw)
        assert r.returncode == 0, (raw, r.stderr)
    assert box.journal() == []
    box.settle()
    box.ok("close")
    box.hook("journal", "Bash", command="ls /after-close")
    assert box.journal() == [], "a closed review stops recording"
    assert not os.path.exists(os.path.join(box.home, ".config", "devflow", "active-review", "sess-test.json"))


@sandbox
def test_the_gate_blocks_investigation_until_every_item_is_classified(box):
    box.open()
    r = box.hook("gate", "Bash", command="grep -c Authorization app.log")
    assert r.returncode == 2 and "classify" in r.stderr and "10" in r.stderr and "devflow review-memory" in r.stderr, r.stderr
    assert box.hook("gate", "mcp__logs__run_query", nrql="x").returncode == 2
    assert box.hook("gate", "Read", file_path="/repo/src/sync.py").returncode == 2
    assert box.hook("gate", "Grep", pattern="x", path="/repo").returncode == 2
    assert box.hook("gate", "WebFetch", url="https://example.com").returncode == 2
    assert box.hook("gate", "Bash", agent="agent-1", command="ls /repo").returncode == 2, "subagents of the session too"
    free = (("Bash", {"command": "devflow review-memory classify --workspace ABC-1 --pr 7 --input /x.json"}),
            ("Bash", {"command": "python3 scripts/review_memory.py pending --workspace ABC-1 --pr 7"}),
            ("Read", {"file_path": os.path.join(ROOT, "skills", "review-pr", "SKILL.md")}),
            ("Read", {"file_path": os.path.join(box.folder, "review.json")}),
            ("Read", {"file_path": os.path.join(box.ws, "scripts", "in1.json")}),
            ("Write", {"file_path": os.path.join(box.ws, "scripts", "in2.json")}), ("Agent", {"prompt": "x"}))
    for tool, inputs in free:
        assert box.hook("gate", tool, **inputs).returncode == 0, (tool, inputs)
    assert box.hook("gate", "Bash", session="other-session", command="grep x app.log").returncode == 0
    box.ok("classify", [{"item": i, "kind": "context"} for i in range(1, 10)])
    assert box.hook("gate", "Bash", command="grep x app.log").returncode == 2, "one item left"
    box.ok("classify", {"item": 10, "kind": "context"})
    assert box.hook("gate", "Bash", command="grep x app.log").returncode == 0


@sandbox
def test_the_gate_lets_go_when_it_cannot_tell_and_after_abandon(box):
    box.open()
    assert box.hook("gate", "Bash", command="ls").returncode == 2
    open(box.state_file, "w").write("{broken")
    assert box.hook("gate", "Bash", command="ls").returncode == 0, "a broken state never blocks the user"
    other = Box(os.path.join(box.home, "second"))
    other.open()
    assert other.hook("gate", "Bash", command="ls").returncode == 2
    r = other.run("abandon")
    assert r.returncode == 0 and "abandoned" in r.stdout, r.stderr
    assert other.hook("gate", "Bash", command="ls").returncode == 0
    assert os.path.exists(other.state_file), "abandoning keeps the review's files"


def active(box):
    folder = os.path.join(box.home, ".config", "devflow", "active-review")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


@sandbox
def test_open_without_a_session_registers_no_pointer_and_warns(box):
    env = {k: v for k, v in box.env.items() if k != "CLAUDE_CODE_SESSION_ID"}
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7", "--issue-file", os.path.join(box.home, "issue.json"), env=env)
    assert r.returncode == 0, r.stderr
    assert active(box) == [], "no session id: no pointer, for no session"
    assert "CLAUDE_CODE_SESSION_ID" in r.stdout and "resume" in r.stdout, r.stdout
    assert box.hook("gate", "Bash", session="any", command="grep x app.log").returncode == 0
    assert box.hook("gate", "Bash", command="grep x app.log").returncode == 0
    box.hook("journal", "Bash", command="ls /elsewhere")
    assert box.journal() == []
    os.makedirs(os.path.join(box.home, ".config", "devflow", "active-review"), exist_ok=True)
    json.dump({"folder": box.folder, "workspace": box.ws, "key": "7", "expires": 9e12},
              open(os.path.join(box.home, ".config", "devflow", "active-review", "any.json"), "w"))
    assert box.hook("gate", "Bash", session="other", command="grep x app.log").returncode == 0, "a left any.json is ignored"


@sandbox
def test_resume_moves_the_review_to_this_session_and_one_review_per_session(box):
    box.open()
    assert active(box) == ["sess-test.json"]
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "8", "--issue-file", os.path.join(box.home, "issue.json"))
    assert r.returncode != 0 and "review-pr-7" in r.stderr and "abandon" in r.stderr, r.stderr
    assert not os.path.exists(os.path.join(box.ws, "review-pr-8")), "the refusal writes nothing"
    new = {**box.env, "CLAUDE_CODE_SESSION_ID": "sess-new"}
    r = box.raw("resume", "--workspace", "ABC-1", "--pr", "7", env=new)
    assert r.returncode == 0 and "sess-new" in r.stdout, r.stderr
    assert active(box) == ["sess-new.json"], "the review follows the new session"
    assert box.hook("gate", "Bash", session="sess-new", command="grep x app.log").returncode == 2
    assert box.hook("gate", "Bash", command="grep x app.log").returncode == 0, "the old session is released"
    box.hook("journal", "Bash", session="sess-new", command="ls /repo")
    assert box.journal()[-1]["input"]["command"] == "ls /repo"
    r = box.raw("resume", "--workspace", "ABC-1", "--pr", "7", env=new)
    assert r.returncode == 0, r.stderr
    env = {k: v for k, v in box.env.items() if k != "CLAUDE_CODE_SESSION_ID"}
    r = box.raw("resume", "--workspace", "ABC-1", "--pr", "7", env=env)
    assert r.returncode != 0 and "CLAUDE_CODE_SESSION_ID" in r.stderr, r.stderr
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "8", "--issue-file", os.path.join(box.home, "issue.json"), env=new)
    assert r.returncode != 0 and "review-pr-7" in r.stderr
    assert box.raw("open", "--workspace", "ABC-1", "--pr", "8", "--issue-file", os.path.join(box.home, "issue.json")).returncode == 0
    r = box.raw("resume", "--workspace", "ABC-1", "--pr", "8", env=new)
    assert r.returncode != 0 and "review-pr-7" in r.stderr, "resume refuses a session that already has another review"
    assert box.raw("abandon", "--workspace", "ABC-1", "--pr", "7").returncode == 0
    assert active(box) == ["sess-test.json"]
    assert box.raw("resume", "--workspace", "ABC-1", "--pr", "7", env=new).returncode == 0
    box.settle()
    box.ok("close")
    r = box.raw("resume", "--workspace", "ABC-1", "--pr", "7", env=new)
    assert r.returncode != 0 and "closed" in r.stderr, r.stderr


@sandbox
def test_the_journal_masks_credentials_and_caps_entries(box):
    box.open()
    word, key, google = "pa55" + "w0rd", "AKIA" + "ABCDEFGHIJKLMNOP", "AI" + "za" + "Q" * 35
    secrets = ("SEKRET1", "SEKRET2", "SEKRET3", "Senha123", word, key, "SEKRET4", "SEKRET5", "SEKRET6", "SEKRET7",
               "SEKRET8", "SEK RET9", "SEKRET10", "SEKRET11", "SEKRET12", google, "SEKRET13", "SEKRET14", "RET15",
               "SEKRET16")
    commands = ("curl -H 'Authorization: Bearer SEKRET1' https://api.example.com/x",
                "curl 'https://api.example.com/x?token=SEKRET2&page=2'",
                "curl -u user https://api.example.com --header \"Authorization: Basic SEKRET3\"",
                "mysql -h db -u app -pSenha123 shop -e 'select 1'",
                "git clone https://user" + ":" + word + "@example.com/repo.git",
                "aws s3 ls --profile x # " + key,
                "PASSWORD=SEKRET4 ./query.sh && api_key: SEKRET5",
                "curl -d '{\"password\":\"SEKRET6\"}' https://api.example.com && echo '{\"token\": \"SEKRET7\"}'",
                "mysql -u app -p'SEKRET8' shop && mysql -u app -p\"SEK RET9\" shop",
                "redis-cli -h cache -a SEKRET10 get k && aws configure set aws_secret_access_key SEKRET11",
                "curl -H '{\"Authorization\":\"Basic SEKRET12\"}' 'https://maps.example.com/x?key=" + google + "&q=1'",
                "curl -H 'Cookie: session=SEKRET13; theme=dark' https://api.example.com",
                "curl -d \"{\\\"password\\\":\\\"SEKRET14\\\"}\" https://api.example.com",
                "redis-cli -h cache -a 'SEK RET15' get k && REDISCLI_AUTH=SEKRET16 redis-cli get k",
                "grep -rn cookie: src/ | head && cat a.ts")
    for command in commands:
        box.look("Bash", command=command)
    box.look("mcp__db__query", sql="select 1", password="SEKRET1")
    raw = open(os.path.join(box.folder, "journal.jsonl"), encoding="utf-8").read()
    for secret in secrets:
        assert secret not in raw, (secret, raw)
    assert "page=2" in raw and "mysql -h db -u app" in raw and "example.com/repo.git" in raw, "only the secret goes"
    assert "theme=dark" in raw and "| head && cat a.ts" in raw, "a cookie mask stops at the end of its value"
    box.look("Bash", command="grep " + "x" * 50000)
    box.look("mcp__logs__run_query", **{f"field{i}": "y" * 1900 for i in range(40)})
    for line in open(os.path.join(box.folder, "journal.jsonl"), "rb"):
        assert len(line) <= 8192, len(line)
    assert len(box.journal()[-2]["input"]["command"]) <= 2001
    for tool in ("mcp__tracker__create_issue", "mcp__x__createJiraIssue", "mcp__chat__send_message", "mcp__docs__update",
                 "mcp__drive__trash_file", "mcp__sheets__append_values", "mcp__x__executeDestructive", "mcp__docs__batch",
                 "mcp__drive__reply_comment"):
        box.hook("journal", tool, body="SEKRET-BODY", title="t")
        entry = box.journal()[-1]
        assert entry["tool"] == tool and "input" not in entry, entry
    assert "SEKRET-BODY" not in open(os.path.join(box.folder, "journal.jsonl"), encoding="utf-8").read()
    for tool in ("mcp__tracker__get_issue", "mcp__jobs__get_batch_status", "mcp__jobs__list_batch_runs"):
        box.hook("journal", tool, key="ABC-1")
        assert box.journal()[-1]["input"] == {"key": "ABC-1"}, ("a read keeps its input", tool)


@sandbox
def test_the_gate_decides_by_the_command_never_by_a_piece_of_text(box):
    box.open()
    free = ("devflow review-memory pending --workspace ABC-1 --pr 7 | head -40",
            "devflow review-memory show --workspace ABC-1 --pr 7 | tail -5 | wc -l",
            "cd /x && devflow review-memory pending --workspace ABC-1 --pr 7",
            "cd /x; devflow review-memory pending --workspace ABC-1 --pr 7; echo done",
            "LANG=C devflow review-memory pending --workspace ABC-1 --pr 7",
            "env LANG=C devflow review-memory pending --workspace ABC-1 --pr 7 2>&1",
            "~/.local/bin/devflow review-memory pending --workspace ABC-1 --pr 7",
            "devflow ctx",
            "python3 /a/devflow.py review-memory pending --workspace ABC-1 --pr 7",
            "python3 /a/review_memory.py pending --workspace ABC-1 --pr 7",
            "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<'EOF'\n"
            "{\"text\": \"review-pr-1/review.json and gh pr view --comments\"}\nsee > x.md\nEOF",
            "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<EOF\ngrep x app.log | cat\nEOF\n"
            "devflow review-memory pending --workspace ABC-1 --pr 7",
            "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<'EOF'\n$(cat /repo/a) `gh pr diff 7`\nEOF",
            "devflow review-memory pending --workspace ABC-1 --pr 7 | head -n 100 2>/dev/null")
    for command in free:
        r = box.hook("gate", "Bash", command=command)
        assert r.returncode == 0, (command, r.stderr)
    box.hook("journal", "Bash", command=free[0])
    assert box.journal() == [], "the script's own calls are not investigation"
    blocked = ("grep review_memory.py x", "cat $(echo review_memory.py)", "grep -r 'devflow review-memory' /repo",
               "echo devflow review-memory", "devflow review-memory pending --workspace ABC-1 --pr 7 | grep x",
               "devflow review-memory pending --workspace ABC-1 --pr 7 && grep x app.log",
               "devflow review-memory pending --workspace ABC-1 --pr 7 <<'EOF'\nx\nEOF\ncat /repo/a.py",
               "python3 -c 'import review_memory' review_memory.py", "devflow tasks list",
               "devflow review-memory pending `cat /repo/a`", "cd /repo", "ls",
               "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<EOF\n$(cat /repo/src/app.ts)\nEOF",
               "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<EOF\n`gh pr diff 7`\nEOF",
               "devflow review-memory pending --workspace ABC-1 --pr 7 | head -n 100 < /repo/src/app.ts",
               "devflow review-memory pending --workspace ABC-1 --pr 7 | tail -n 100 <> /repo/src/app.ts",
               "devflow review-memory pending --workspace ABC-1 --pr 7 | wc -l <<< x",
               "cd /x < /repo/a && devflow review-memory pending --workspace ABC-1 --pr 7",
               "devflow review-memory pending --workspace ABC-1 --pr 7; echo x < /repo/a",
               "devflow review-memory pending --workspace ABC-1 --pr 7 | wc --files0-from=/repo/list")
    for command in blocked:
        r = box.hook("gate", "Bash", command=command)
        assert r.returncode == 2, (command, r.stderr)
    message = box.hook("gate", "Bash", command="ls").stderr
    calls = [c for c in message.split("`")[1::2] if "review-memory" in c]
    assert len(calls) >= 3, message
    for call in calls:
        assert box.hook("gate", "Bash", command=call.replace("<file.json>", "/x.json")).returncode == 0, call


def test_without_a_pointer_the_hook_never_reads_its_input():
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp}
        folder = os.path.join(tmp, ".config", "devflow", "active-review")
        os.makedirs(folder)
        for name in ("left-behind.json", "any.json"):
            path = os.path.join(folder, name)
            json.dump({"folder": tmp, "workspace": tmp, "key": "7", "expires": 1}, open(path, "w"))
            os.utime(path, (1, 1))
        for mode in ("gate", "journal", "gate"):
            process = subprocess.Popen([sys.executable, WATCH, mode], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=env)
            try:
                assert process.wait(timeout=2) == 0, mode
            except subprocess.TimeoutExpired:
                process.kill()
                raise AssertionError(f"{mode} waited for the payload with no review open")
            finally:
                process.stdin.close()
                process.stdout.close()
                process.stderr.close()
        assert not os.path.exists(os.path.join(folder, "left-behind.json")), "an expired pointer is removed"


def test_hooks_json_runs_the_review_hooks_only_on_investigation_tools():
    hooks = json.load(open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8"))["hooks"]
    matcher = "^(Bash|Read|Grep|Glob|WebFetch|WebSearch|mcp__.*)$"
    found = {}
    for event, groups in hooks.items():
        for group in groups:
            for hook in group["hooks"]:
                if "review_watch.py" in hook["command"]:
                    found[hook["command"].split()[-1]] = (event, group["matcher"])
    assert found == {"gate": ("PreToolUse", matcher), "journal": ("PostToolUse", matcher)}, found
    import re
    rule = re.compile(matcher)
    for tool in ("Bash", "Read", "Grep", "Glob", "WebFetch", "WebSearch", "mcp__x__y"):
        assert rule.search(tool), tool
    for tool in ("Write", "Edit", "Agent", "TodoWrite", "ReadMcpResourceTool", "NotebookRead", "PowerShell"):
        assert not rule.search(tool), tool


@sandbox
def test_a_fact_seen_needs_a_journal_entry(box):
    box.open()
    box.rec_refused("facts",{"text": "t", "origin": "seen", "evidence": "e"}, "journal")
    box.rec_refused("facts",{"text": "t", "origin": "seen", "evidence": "e", "journal": []}, "journal")
    box.rec_refused("facts",{"text": "t", "origin": "seen", "evidence": "e", "journal": [99]}, "no journal entry 99")
    entry = box.look("Bash", command="grep -c x app.log")
    assert box.state()["facts"] == []
    fact = box.fact("it happened", "seen", "grep returned 2", journal=[entry])
    assert box.state()["facts"][fact - 1]["journal"] == [entry]
    box.rec("facts",{"text": "it is in the code", "origin": "code", "evidence": "sync.py:3"})
    box.rec("facts",{"text": "a deduction", "origin": "deduced", "evidence": "same path"})


@sandbox
def test_a_search_that_finds_something_needs_a_journal_entry_to_promote(box):
    box.open()
    fact = box.fact("it leaks", "deduced", "same path")
    box.rec_refused("searches",{"fact": fact, "where": "logs", "period": "30 days", "result": 2}, "journal")
    box.rec_refused("searches",{"fact": fact, "where": "logs", "period": "30 days", "result": 2, "journal": [7]}, "no journal entry 7")
    box.rec("searches",{"fact": fact, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    assert box.state()["facts"][fact - 1]["origin"] == "deduced"
    out = box.rec("searches",{"fact": fact, "where": "logs", "period": "7 days", "result": 3, "journal": [box.look()]})
    assert "now seen" in out and box.state()["facts"][fact - 1]["origin"] == "seen"


@sandbox
def test_an_imitation_supports_but_never_promotes(box):
    box.open()
    box.settle()
    fact = box.fact("the token leaves in the log", "deduced", "same path")
    p = box.point(title="Token can leave", category="leak", relation="causes", links=[fact], **five())
    box.rec("searches",{"fact": fact, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    box.rec_refused("reproductions",{"fact": fact, "result": "reproduced", "text": "ran it"}, "on")
    box.rec_refused("reproductions",{"fact": fact, "result": "reproduced", "on": "laptop", "text": "ran it"}, "on")
    box.rec("reproductions",{"fact": fact, "result": "reproduced", "on": "imitation", "text": "a script that mimics the runtime"})
    state = box.state()["facts"][fact - 1]
    assert state["origin"] == "deduced" and state["reproductions"][0]["on"] == "imitation", state
    assert box.group_of(p).startswith(f"point {p} [test]") and "seal: deduced" in box.group_of(p)
    assert f"Point {p}" not in box.pending(), "the attempt is recorded, so nothing more is asked"
    box.rec_refused("reproductions",{"fact": fact, "result": "reproduced", "on": "system", "text": "ran the real code"}, "journal")
    box.rec_refused("reproductions",{"fact": fact, "result": "reproduced", "on": "system", "text": "x", "journal": [42]}, "no journal entry 42")
    box.rec("reproductions",{"fact": fact, "result": "reproduced", "on": "system", "text": "the committed code with the case",
                         "journal": [box.look()]})
    state = box.state()["facts"][fact - 1]
    assert state["origin"] == "seen" and len(state["reproductions"]) == 2
    assert box.group_of(p).startswith(f"point {p} [fix]")


@sandbox
def test_an_answer_can_list_what_stayed_unchecked(box):
    box.open()
    box.rec_refused("answers",{"question": 1, "status": "answered", "answer": "mostly", "not_checked": "the rest"}, "not_checked")
    box.rec_refused("answers",{"question": 1, "status": "answered", "answer": "mostly", "not_checked": [""]}, "not_checked")
    box.rec_refused("answers",{"question": 1, "status": "not-applicable", "reason": "r", "not_checked": ["x"]}, "not_checked")
    box.settle()
    box.rec("answers",{"question": 1, "status": "answered", "answer": "the path is the nightly job",
                      "not_checked": ["the consumer of the events", "the retry in the old worker"]})
    shown = box.ok("show")
    assert "not-checked=2" in shown and "verdict: can-go-up" in shown, shown
    box.ok("close")
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    not_looked = page.rsplit("Not looked at", 1)[1]
    assert "the consumer of the events" in not_looked and "the retry in the old worker" in not_looked
    assert "Not looked at or not checked: 2" in page
    record = open(os.path.join(box.folder, "review.md"), encoding="utf-8").read()
    assert "the consumer of the events" in record.split("# Not looked at")[1]


@sandbox
def test_an_item_can_be_split_into_several(box):
    box.open()
    original = box.state()["items"][0]["text"]
    box.refused("classify", {"item": 1, "split": ["only one"]}, "split")
    box.refused("classify", {"item": 99, "split": ["a", "b"]}, "no item 99")
    box.refused("classify", {"item": 1, "kind": "claim", "split": ["a", "b"]}, "split")
    out = box.ok("classify", {"item": 1, "split": ["The job retries three times.", "The job logs each retry.", "The job stops after the third."]})
    items = box.state()["items"]
    assert items[0]["text"] == "The job retries three times." and items[0]["id"] == 1
    assert items[0]["original"] == original and "original" not in items[-1], items[0]
    assert [i["text"] for i in items[-2:]] == ["The job logs each retry.", "The job stops after the third."]
    assert [i["id"] for i in items[-2:]] == [11, 12] and items[-1]["split_from"] == 1 and items[-1]["source"] == "pr"
    assert "11" in out and "12" in out
    assert box.pending().count("classify") == 12
    box.ok("classify", {"item": 11, "kind": "claim"})
    box.refused("classify", {"item": 11, "split": ["a", "b"]}, "already classified")
    box.ok("classify", [{"item": i, "kind": "claim"} for i in (1, 2)])
    box.rec("checks", {"item": 1, "result": "diverges", "origin": "code", "evidence": "sync.py:1"})
    fact = box.fact("f", "code")
    box.point(title="p", category="not-solved", relation="causes", claim=1, links=[fact], **five())
    box.refused("classify", {"item": 1, "split": ["a", "b"]}, "already classified")


@sandbox
def test_the_collection_keeps_code_blocks_and_drops_footers_and_link_definitions(box):
    body = "\n".join([
        "## What changes", "",
        "The loader now reads these files:", "",
        "```",
        "src/a.py",
        "",
        "src/b.py",
        "```", "",
        "- First rule: retries stop at three.",
        "- Second rule, with a block:", "",
        "  ```python",
        "  retry(3)",
        "  ```", "",
        "A plain closing paragraph.", "",
        "[ci]: https://example.com/ci",
        "[docs]: https://example.com/docs \"Docs\"", "",
        "---", "",
        "Generated with [Some Tool](https://example.com)", ""])
    json.dump({**PR, "body": body}, open(os.path.join(box.home, "pr2.json"), "w"))
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7", env={**box.env, "FAKE_GH_PR": os.path.join(box.home, "pr2.json")})
    assert r.returncode == 0, r.stderr
    texts = [i["text"] for i in box.state()["items"]]
    assert len(texts) == 5 and texts[4] == PR["title"], texts
    assert texts[0].startswith("The loader now reads these files:") and "src/a.py" in texts[0] and "src/b.py" in texts[0], texts[0]
    assert texts[1] == "First rule: retries stop at three."
    assert texts[2].startswith("Second rule, with a block:") and "retry(3)" in texts[2], texts[2]
    assert texts[3] == "A plain closing paragraph."
    assert not any("example.com" in t or "Generated" in t or t == "---" for t in texts), texts


@sandbox
def test_comments_separate_people_from_bots(box):
    bot_body = "| Check | Result |\n" + "| a | b |\n" * 400
    pr = {**PR, "comments": [{"author": {"login": "rev3"}, "body": "SECRET-COMMENT why not a queue?"},
                             {"author": {"login": "sec-scanner[bot]"}, "body": bot_body},
                             {"author": {"login": "coverage-bot", "is_bot": True}, "body": "coverage is 0%"}]}
    json.dump(pr, open(os.path.join(box.home, "pr3.json"), "w"))
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7", env={**box.env, "FAKE_GH_PR": os.path.join(box.home, "pr3.json")})
    assert r.returncode == 0, r.stderr
    locked = json.load(open(os.path.join(box.folder, "comments.locked.json"), encoding="utf-8"))
    assert {c["author"]: c["bot"] for c in locked}["sec-scanner[bot]"] is True and {c["author"]: c["bot"] for c in locked}["rev3"] is False
    assert {c["author"]: c["bot"] for c in locked}["coverage-bot"] is True
    for q in box.question_ids():
        box.rec("answers",{"question": q, "status": "answered", "answer": "read it"})
    out = box.ok("comments")
    assert "SECRET-COMMENT" in out and "SECRET-REVIEW-BODY" in out and "| a | b |" not in out and "coverage is 0%" not in out, out
    assert "sec-scanner[bot]" in out and str(len(bot_body)) in out and "coverage-bot" in out, out
    assert len(out) < 1500, len(out)
    full = box.ok("comments", None, "--bots")
    assert "| a | b |" in full and "coverage is 0%" in full


@sandbox
def test_help_shows_the_format_of_each_command(box):
    expected = {
        "open": ["--kinds", "flow", "screen", "refactor", "rule", "--issue-file", "description", "comments"],
        "classify": ["claim", "decision", "context", "split", "original", "example"],
        "record": ["facts", "searches", "reproductions", "checks", "compares", "answers", "points", "before", "path", "kinds",
                   "holds", "diverges", "unverifiable", "evidence", "no_point_reason",
                   "author_list", "code_list", "matches", "rests_on",
                   "answered", "not-applicable", "not-looked", "not_checked", "tried", "blocked_by",
                   "seen", "code", "deduced", "unverified", "journal", "ref", "\"f1\"",
                   "where", "period", "result", "impossible",
                   "reproduced", "not-reproduced", "not-possible", "system", "imitation",
                   "not-solved", "wrong-result", "lost-data", "leak", "broken-consumer", "unrepaired-state", "outside-list", "unrelated",
                   "causes", "worsens", "preexisting", "links", "depends", "exits", "readings", "reopens", "new_fact", "drop", "note",
                   "steps", "mark", "changed", "fail", "consumers", "mentioned",
                   "problem", "mechanism", "how_to_tell", "declared", "issue_vs_pr", "add", "flow",
                   "--input - <<'EOF'", "nothing is recorded", "example", "origin", "file:line", "none", "facts"],
        "pending": ["warnings", "'will'"],
        "comments": ["--bots"],
        "abandon": ["pointer"],
    }
    for command, words in expected.items():
        r = box.raw(command, "--help")
        assert r.returncode == 0, (command, r.stderr)
        for word in words:
            assert word in r.stdout, f"{command} --help lacks {word!r}:\n{r.stdout}"


@sandbox
def test_compare_takes_explicit_matches(box):
    box.open()
    box.ok("classify", {"item": 3, "kind": "decision"})
    out = box.rec("compares",{"item": 3, "author_list": ["Logs lose the headers", "Logs lose the body"],
                             "code_list": [{"text": "the serializer drops request headers", "matches": 1},
                                           {"text": "the serializer drops the response body", "matches": 2},
                                           {"text": "the serializer drops the stack", "matches": None}],
                             "rests_on": "the PR says logs stay small"})
    assert "1 candidate" in out and "the serializer drops the stack" in out, out
    state = box.state()
    assert [p["title"] for p in state["points"]] == ["the serializer drops the stack"]
    assert state["items"][2]["only_in_author_list"] == []
    box.rec("compares",{"item": 3, "author_list": ["Logs lose the headers", "Logs lose the cache"],
                       "code_list": [{"text": "the serializer drops request headers", "matches": 1}],
                       "rests_on": "the PR says logs stay small"})
    assert box.state()["items"][2]["only_in_author_list"] == ["Logs lose the cache"]
    box.rec_refused("compares",{"item": 3, "author_list": ["a"], "code_list": [{"text": "x", "matches": 5}], "rests_on": "r"}, "matches")


@sandbox
def test_reopening_a_declared_decision_needs_the_fact_that_defeats_it(box):
    box.open()
    box.settle()
    fact = box.fact("the batch can pass the time limit", "code", "worker.py:30")
    p = box.point(title="No time limit for the batch", category="wrong-result", relation="causes", links=[fact], **five(), reopens=3)
    assert f"Point {p} reopens decision 3" in box.pending() and "new_fact" in box.pending()
    box.rec_refused("points",{"point": p, "new_fact": 99}, "no fact 99")
    box.rec_refused("points",{"point": p, "reopens": 1}, "not a decision")
    box.rec("points",{"point": p, "new_fact": fact})
    assert f"Point {p}" not in box.pending()
    box.rec("points",{"point": p, "reopens": None})
    assert box.state()["points"][p - 1]["reopens"] is None


@sandbox
def test_notes_are_required_where_there_is_no_other_item(box):
    box.open()
    box.settle()
    fact = box.fact("old behavior", "code")
    a = box.point(title="Unclear name", category="outside-list")
    b = box.point(title="Docs are old", category="unrelated")
    c = box.point(title="Old leak", category="leak", relation="preexisting", links=[fact])
    pending = box.pending()
    for number in (a, b, c):
        assert f"Point {number}: write the note" in pending, pending
    for number in (a, b, c):
        box.rec("points",{"point": number, "note": "what and where: sync.py:3"})
    assert "Point " not in box.pending()


@sandbox
def test_before_the_diff_and_a_search_that_could_not_be_made(box):
    box.open()
    box.rec_refused("before",{"problem": "p"}, "mechanism")
    box.rec("before",{"problem": "The alert fires daily.", "mechanism": "A timeout in a revalidation call fails the batch.",
                      "how_to_tell": "The alert stops opening.", "declared": "Retries left for later.", "issue_vs_pr": "The Issue also asks for a limit."})
    assert box.state()["before"]["problem"] == "The alert fires daily." and "The alert fires daily." in box.ok("show")
    fact = box.fact("the header is logged", "deduced", "same path")
    box.rec_refused("searches",{"fact": fact, "where": "logs", "period": "30 days", "impossible": ""}, "impossible")
    box.rec_refused("searches",{"fact": fact, "where": "logs", "period": "30 days", "result": 0, "impossible": "x"}, "result")
    box.rec("searches",{"fact": fact, "where": "the app log", "period": "30 days", "impossible": "the log was already rotated"})
    state = box.state()["facts"][fact - 1]
    assert state["origin"] == "deduced" and state["searches"][0]["impossible"] == "the log was already rotated"
    assert state["searches"][0]["result"] is None
    box.settle()
    p = box.point(title="Header may leak", category="leak", relation="causes", links=[fact], **five())
    assert "look for it already happening" not in box.pending() and "try to reproduce" in box.pending()
    box.rec("reproductions",{"fact": fact, "result": "not-possible", "text": "needs a failure"})
    box.ok("close")
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    assert "the log was already rotated" in page and "A timeout in a revalidation call fails the batch." in page


@sandbox
def test_the_page_renders_markdown_and_shows_what_the_data_says(box):
    box.open()
    box.settle(claims=[1, 5, 7], decisions=[3, 4])
    box.ok("classify", {"item": 2, "kind": "claim"})
    box.rec("checks",{"item": 2, "result": "diverges", "origin": "seen", "journal": [box.look()],
                     "evidence": "the alert fired 32 times, not about 20",
                     "no_point_reason": "the count moved because the window moved"})
    box.rec("compares",{"item": 4, "author_list": ["No retry for timeouts"], "code_list": ["no retry for timeouts", "also no retry for 502"],
                       "rests_on": "the PR says so"})
    box.rec("points",{"point": 1, "category": "outside-list", "note": "the code also drops **502** retries, see `worker.py:30`"})
    box.ok("classify", {"item": 6, "kind": "claim"})
    box.rec("checks",{"item": 6, "result": "holds", "origin": "seen", "journal": [box.look()], "evidence": "see:\n```\nline one <b>\nline two\n```"})
    box.ok("close")
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    assert "<strong>502</strong>" in page and "<code>worker.py:30</code>" in page, "markdown is rendered"
    assert "<pre><code>" in page and "line one &lt;b&gt;" in page and "```" not in page
    assert "the alert fired 32 times, not about 20" in page and "the count moved because the window moved" in page
    decisions = page.split("Author&#x27;s decisions")[1].split("</details>")[0]
    assert decisions.count("Matches the code") == 1, "only the decision where the code does nothing extra"
    assert "also no retry for 502" in page and "No retry for timeouts" in decisions
    suggestion = page.split("Suggestions, the author decides")[1].split("</section>")[0]
    assert "No retry for timeouts" in suggestion, "the candidate shows which decision it came from"


def guard_run(box, tool, cwd=None, **tool_input):
    payload = json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd or box.home})
    return subprocess.run([sys.executable, GUARD], input=payload, capture_output=True, text=True, env=box.env)


@sandbox
def test_the_guard_blocks_hand_edits_of_the_review_files(box):
    state = os.path.join(box.folder, "review.json")
    os.makedirs(box.folder)
    open(state, "w").write("{}")
    for tool in ("Edit", "Write", "MultiEdit"):
        r = guard_run(box, tool, file_path=state)
        assert r.returncode == 2 and "devflow review-memory" in r.stderr and "python3" not in r.stderr, (tool, r.stderr)
    for name in ("review.md", "review.html", "revisao.html"):
        assert guard_run(box, "Write", file_path=os.path.join(box.folder, name)).returncode == 2, name
    assert guard_run(box, "Write", file_path=os.path.join(box.ws, "scripts", "in.json")).returncode == 0
    assert guard_run(box, "Write", file_path=os.path.join(box.ws, "log.md")).returncode == 0
    assert guard_run(box, "Write", file_path=os.path.join(box.home, "other", "review-pr-7", "review.json")).returncode == 0
    assert guard_run(box, "Read", file_path=state).returncode == 0
    for command in (f"cat > {state} <<'EOF'\n{{}}\nEOF", f"echo x | tee {state}", "sed -i 's/a/b/' review-pr-7/review.json",
                    f"cd {box.folder} && echo x > review.md"):
        assert guard_run(box, "Bash", cwd=box.ws, command=command).returncode == 2, command
    for command in (f"cat {state}", f"grep -n x {state}", "devflow review-memory close --workspace ABC-1 --pr 7 > /tmp/close.log",
                    f"python3 scripts/review_memory.py point --workspace ABC-1 --pr 7 --input {state}.in",
                    f"python - <<'EOF'\nprint(1) > {state}\nEOF"):
        assert guard_run(box, "Bash", command=command).returncode == 0, command
    assert guard_run(box, "Edit", file_path=os.path.join(box.ws, "tasks", "2-a.md")).returncode == 2


@sandbox
def test_record_writes_a_mixed_batch_with_local_refs_in_one_call(box):
    box.open()
    box.settle()
    looked = box.look()
    out = box.ok("record", {
        "facts": [{"ref": "f1", "text": "the retry skips timeouts", "origin": "deduced", "evidence": "same path as sync.py:44"},
                  {"ref": "f2", "text": "the wrapper hands the error over", "origin": "code", "evidence": "wrapper.py:94"}],
        "searches": [{"fact": "f1", "where": "error logs", "period": "30 days", "result": 0, "complete": True}],
        "reproductions": [{"fact": "f1", "result": "not-possible", "text": "needs a timeout of the other API"}],
        "points": [{"title": "Timeouts fail the batch", "category": "wrong-result", "relation": "causes",
                    "links": ["f1", {"fact": "f2", "depends": False}], **five()}],
        "before": {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."},
        "path": {"steps": [{"name": "worker", "note": "sync.py:44", "mark": "changed"}], "consumers": []},
        "kinds": {"add": ["flow"]}})
    state = box.state()
    assert [f["id"] for f in state["facts"]] == [1, 2] and "f1 = fact 1" in out and "f2 = fact 2" in out, out
    assert "ref" not in state["facts"][0], "a ref is local to the batch, never stored"
    assert state["facts"][0]["searches"][0]["where"] == "error logs" and state["facts"][0]["reproductions"][0]["result"] == "not-possible"
    assert state["points"][0]["links"] == [{"fact": 1, "depends": True}, {"fact": 2, "depends": False}], state["points"][0]["links"]
    assert state["before"]["problem"] == "The alert fires daily." and state["path"]["steps"][0]["name"] == "worker"
    assert {q["set"] for q in state["questions"]} == {"core", "flow"}
    assert box.group_of(1).startswith("point 1 [test]") and "Point 1" not in box.pending(), box.pending()
    assert state["last_record_journal"] == looked, state.get("last_record_journal")
    box.look()
    box.ok("classify", {"item": 1, "kind": "claim"})
    assert box.state()["last_record_journal"] == looked, "classify is not a record"
    box.rec("facts", {"fact": 2, "text": "the wrapper hands the whole error over"})
    assert box.state()["last_record_journal"] == looked + 1
    box.rec_refused("facts", {"fact": 2, "ref": "f9"}, "ref")
    box.refused("record", {"searches": [{"fact": "f7", "where": "logs", "period": "1 day", "result": 0}]}, "f7")
    box.refused("record", {"facts": [{"ref": "f1", "text": "a", "origin": "code", "evidence": "a.py:1"},
                                     {"ref": "f1", "text": "b", "origin": "code", "evidence": "b.py:1"}]}, "f1")
    box.refused("record", {}, "nothing to record")


@sandbox
def test_a_batch_with_an_error_records_nothing_and_lists_every_error(box):
    box.open()
    box.settle()
    before = box.snapshot()
    r = box.run("record", {
        "facts": [{"ref": "f1", "text": "rows are overwritten", "origin": "code", "evidence": "store.py:12"}],
        "searches": [{"fact": "f1", "where": "logs", "period": "7 days", "result": 0},
                     {"fact": 99, "where": "logs", "period": "7 days", "result": 0}],
        "points": [{"title": "Lost rows", "category": "nonsense", "relation": "causes", "links": ["f1"]}],
        "answers": [{"question": 1, "status": "answered"}]})
    assert r.returncode != 0 and box.snapshot() == before, r.stderr
    for piece in ("no fact 99", "category", "answer", "nothing was recorded", "searches", "points", "answers"):
        assert piece in r.stderr, f"{piece!r} missing:\n{r.stderr}"
    assert "fact 1 recorded" not in r.stdout + r.stderr and "f1 = fact" not in r.stdout + r.stderr, "no success line for a refused batch"
    assert box.state()["facts"] == []


@sandbox
def test_record_reads_its_input_from_stdin(box):
    box.open()
    batch = json.dumps({"facts": [{"text": "it is in the code, \"quoted\" and accented: ação", "origin": "code", "evidence": "sync.py:3"}]},
                       ensure_ascii=False)
    r = box.raw("record", "--workspace", "ABC-1", "--pr", "7", "--input", "-", stdin=batch)
    assert r.returncode == 0 and "fact 1 recorded" in r.stdout, r.stderr
    assert box.state()["facts"][0]["text"].endswith("ação")
    r = box.raw("classify", "--workspace", "ABC-1", "--pr", "7", "--input", "-", stdin='{"item": 1, "kind": "context"}')
    assert r.returncode == 0 and box.state()["items"][0]["kind"] == "context", r.stderr
    r = box.raw("record", "--workspace", "ABC-1", "--pr", "7", "--input", "-", stdin="{not json")
    assert r.returncode != 0 and "invalid JSON" in r.stderr, r.stderr


@sandbox
def test_parallel_records_keep_every_record_with_unique_numbers(box):
    box.open()
    procs = []
    for n in range(12):
        path = os.path.join(box.ws, "scripts", f"par{n}.json")
        json.dump({"facts": [{"text": f"fact from writer {n}", "origin": "code", "evidence": f"a.py:{n + 1}"}]}, open(path, "w"))
        procs.append(subprocess.Popen([sys.executable, SCRIPT, "record", "--workspace", "ABC-1", "--pr", "7", "--input", path],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=box.env, cwd=box.home))
    outs = [p.communicate() for p in procs]
    assert all(p.returncode == 0 for p in procs), [e for _, e in outs]
    facts = box.state()["facts"]
    assert sorted(f["id"] for f in facts) == list(range(1, 13)), [f["id"] for f in facts]
    assert sorted(f["text"] for f in facts) == sorted(f"fact from writer {n}" for n in range(12))
    printed = sorted(int(o.split("fact ")[1].split()[0]) for o, _ in outs)
    assert printed == list(range(1, 13)), printed
    assert not os.path.exists(box.state_file + ".lock")


@sandbox
def test_a_stale_lock_is_removed(box):
    box.open()
    lock = box.state_file + ".lock"
    open(lock, "w").close()
    os.utime(lock, (1, 1))
    box.rec("facts", {"text": "after a crash", "origin": "code", "evidence": "a.py:1"})
    assert len(box.state()["facts"]) == 1 and not os.path.exists(lock)


@sandbox
def test_unknown_keys_are_refused_everywhere(box):
    box.open()
    box.ok("classify", [{"item": 1, "kind": "claim"}, {"item": 3, "kind": "decision"}])
    fact = box.fact("f", "code")
    p = box.point(title="p")
    cases = [
        ({"fact": [{"text": "t", "origin": "code", "evidence": "a.py:1"}]}, "fact"),
        ({"facts": [{"text": "t", "orign": "code", "evidence": "a.py:1"}]}, "orign"),
        ({"facts": [{"fact": fact, "txt": "t"}]}, "txt"),
        ({"searches": [{"fact": fact, "where": "w", "period": "p", "result": 0, "wehre": "x"}]}, "wehre"),
        ({"reproductions": [{"fact": fact, "result": "not-possible", "text": "t", "onn": "system"}]}, "onn"),
        ({"checks": [{"item": 1, "result": "holds", "evidence": "a.py:1", "evidenc": "x"}]}, "evidenc"),
        ({"compares": [{"item": 3, "author_list": ["a"], "code_list": [{"text": "a", "match": 1}], "rests_on": "r"}]}, "match"),
        ({"answers": [{"question": 1, "status": "answered", "answer": "a", "notes": "x"}]}, "notes"),
        ({"points": [{"point": p, "titel": "x"}]}, "titel"),
        ({"points": [{"point": p, "links": [{"fact": fact, "depend": False}]}]}, "depend"),
        ({"points": [{"point": p, "exits": {"code": "c", "statment": "s"}}]}, "statment"),
        ({"before": {"problem": "p", "mechanism": "m", "problme": "x"}}, "problme"),
        ({"path": {"steps": [{"name": "n", "note": "n", "mrak": "fail"}], "consumers": []}}, "mrak"),
        ({"path": {"steps": [], "consumers": [{"who": "w", "what": "w", "mentionned": True}]}}, "mentionned"),
        ({"path": {"steps": [], "consumers": [], "stpes": []}}, "stpes"),
        ({"kinds": {"add": ["flow"], "ad": ["rule"]}}, "ad"),
    ]
    for data, word in cases:
        box.refused("record", data, f"'{word}'")
        r = box.run("record", data)
        assert "unknown" in r.stderr, (word, r.stderr)
    box.refused("classify", {"item": 2, "kind": "claim", "kinde": "x"}, "kinde")


@sandbox
def test_amending_a_fact_follows_the_rules_of_creating_it(box):
    box.open()
    box.settle()
    fact = box.fact("the token leaves in the log", "deduced", "same path")
    p = box.point(title="Token can leave", category="leak", relation="causes", links=[fact], **five())
    box.rec("searches", {"fact": fact, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    box.rec("reproductions", {"fact": fact, "result": "not-possible", "text": "needs a failure"})
    assert box.group_of(p).startswith(f"point {p} [test]")
    box.rec_refused("facts", {"fact": fact, "origin": "seen"}, "journal")
    box.rec_refused("facts", {"fact": fact, "origin": "seen", "journal": [99]}, "no journal entry 99")
    box.rec_refused("facts", {"fact": fact, "origin": "guess"}, "origin")
    box.rec_refused("facts", {"fact": fact, "text": ""}, "text")
    box.rec_refused("facts", {"fact": 99, "text": "x"}, "no fact 99")
    out = box.rec("facts", {"fact": fact, "origin": "seen", "journal": [box.look()]})
    assert f"fact {fact}" in out and "amended" in out, out
    assert box.group_of(p).startswith(f"point {p} [fix]"), box.group_of(p)
    amended = box.state()["facts"][fact - 1]
    assert amended["text"] == "the token leaves in the log" and len(amended["searches"]) == 1, amended
    box.rec("facts", {"fact": fact, "origin": "deduced", "journal": []})
    assert box.group_of(p).startswith(f"point {p} [test]"), "a promotion can be undone"


@sandbox
def test_only_the_nine_commands_are_left(box):
    box.open()
    r = box.raw("--help")
    assert r.returncode == 0, r.stderr
    choices = r.stdout.split("{", 1)[1].split("}", 1)[0].split(",")
    assert choices == ["open", "classify", "record", "pending", "show", "comments", "close", "resume", "abandon"], choices
    for gone in ("check", "compare", "answer", "fact", "search", "reproduce", "point", "path", "before", "kinds", "split"):
        r = box.run(gone, {"item": 1})
        assert r.returncode != 0 and "invalid choice" in r.stderr, (gone, r.stderr)


def number_in(out, what):
    return int(out.split(f"{what} ")[1].split()[0])


def a_complete_test_point(box):
    deduced = box.fact("the runtime line carries the config", "deduced", "same path as the upstream error")
    p = box.point(title="The runtime logs the config", category="leak", relation="causes", links=[deduced], **five())
    box.rec("searches", {"fact": deduced, "where": "the runtime log", "period": "30 days", "result": 0, "complete": True})
    box.rec("reproductions", {"fact": deduced, "result": "not-possible", "text": "needs an upstream error"})
    return p


def page_of(box):
    return open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()


def record_of(box):
    return open(os.path.join(box.folder, "review.md"), encoding="utf-8").read()


@sandbox
def test_a_drop_without_strong_proof_keeps_the_point_in_test(box):
    box.open()
    box.settle()
    p = a_complete_test_point(box)
    seen = box.fact("only the revalidate sends headers", "seen", "98 of 290 lines")
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [seen]}})
    assert box.group_of(p).startswith(f"point {p} [test]"), box.group_of(p)
    assert "verdict: after-tests" in box.ok("show")
    absent = number_in(box.rec("facts", {"text": "no other line carries headers", "evidence": "the service key", "absence": True}), "fact")
    box.rec("searches", {"fact": absent, "where": "the runtime log, lines with the service key", "period": "30 days",
                         "result": 0, "left_out": "the 192 lines without the key"})
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [absent]}})
    assert box.group_of(p).startswith(f"point {p} [test]"), box.group_of(p)
    assert "verdict: after-tests" in box.ok("show")
    box.ok("close")
    weak = page_of(box).split("<dt>Weak point</dt>")[1].split("</dd>")[0]
    assert "Drop attempted" in weak and "no other line carries headers" in weak, weak
    assert "the 192 lines without the key" in page_of(box)


@sandbox
def test_a_refuted_drop_with_code_leaves_the_verdict_and_shows_its_proof(box):
    box.open()
    box.settle()
    seen = box.fact("the token leaves in the log", "seen")
    p = box.point(title="Token leaks", category="leak", relation="causes", links=[seen], **five())
    box.rec_refused("facts", {"text": "an earlier validation blocks it", "origin": "code", "evidence": "the validation module"},
                    "file:line")
    code = box.fact("an earlier validation blocks the token", "code", "validate.py:12")
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [code]}})
    assert box.group_of(p).startswith(f"point {p} [dropped]") and "verdict: can-go-up" in box.ok("show")
    box.rec_refused("points", {"point": p, "drop": "settled"}, "drop")
    box.rec_refused("points", {"point": p, "drop": {"reason": "gone"}}, "reason")
    box.rec_refused("points", {"point": p, "drop": {"reason": "refuted"}}, "facts")
    box.rec_refused("points", {"point": p, "drop": {"reason": "refuted", "facts": [99]}}, "no fact 99")
    box.rec_refused("points", {"point": p, "drop": {"reason": "refuted", "facts": [code], "why": "x"}}, "why")
    box.rec_refused("points", {"point": p, "drop": {"reason": "duplicate", "point": 99}}, "no point 99")
    box.rec_refused("points", {"point": p, "drop": {"reason": "duplicate", "point": p}}, "itself")
    box.rec_refused("points", {"point": p, "drop": {"reason": "no-concrete-case"}}, "tried")
    box.ok("close")
    dropped = page_of(box).split("<summary>Dropped (1)</summary>")[1].split("</details>")[0]
    assert "Token leaks" in dropped and "Refuted" in dropped and "validate.py:12" in dropped, dropped
    record = record_of(box)
    assert "# Dropped" in record and "Token leaks" in record.split("# Dropped")[1], record


@sandbox
def test_an_absence_fact_gets_its_origin_from_the_script(box):
    box.open()
    box.settle()
    looked = box.look()
    box.rec_refused("facts", {"text": "it never happens", "evidence": "e", "absence": True, "origin": "seen", "journal": [looked]}, "origin")
    contradicted = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    assert box.state()["facts"][contradicted - 1]["origin"] == "deduced"
    out = box.rec("searches", {"fact": contradicted, "where": "logs", "period": "7 days", "result": 2, "journal": [box.look()]})
    assert "now seen" not in out and box.state()["facts"][contradicted - 1]["origin"] == "deduced", out
    seen = box.fact("the header leaves", "seen")
    p = box.point(title="Header leaks", category="leak", relation="causes", links=[seen], **five())
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [contradicted]}})
    assert box.group_of(p).startswith(f"point {p} [fix]")
    assert f"fact {contradicted}" in box.pending() and "contradicts" in box.pending(), box.pending()
    searched = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    box.rec("searches", {"fact": searched, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    assert box.state()["facts"][searched - 1]["origin"] == "seen"
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [searched]}})
    assert box.group_of(p).startswith(f"point {p} [dropped]") and "contradicts" not in box.pending()
    tried = number_in(box.rec("facts", {"text": "the job never retries twice", "evidence": "e", "absence": True}), "fact")
    box.rec_refused("reproductions", {"fact": tried, "result": "not-reproduced", "on": "system", "text": "ran it"}, "journal")
    box.rec("reproductions", {"fact": tried, "result": "not-reproduced", "on": "system", "text": "ran the case", "journal": [box.look()]})
    assert box.state()["facts"][tried - 1]["origin"] == "seen"


@sandbox
def test_a_duplicate_holds_only_while_its_target_is_alive(box):
    box.open()
    box.settle()
    seen = box.fact("the token leaves in the log", "seen")
    p1 = box.point(title="Token leaks", category="leak", relation="causes", links=[seen], **five())
    p2 = box.point(title="Token leaks again", category="leak", relation="causes", links=[seen], **five(),
                   drop={"reason": "duplicate", "point": p1})
    assert box.group_of(p2).startswith(f"point {p2} [dropped]") and f"Point {p2}" not in box.pending()
    code = box.fact("an earlier validation blocks the token", "code", "validate.py:12")
    box.rec("points", {"point": p1, "drop": {"reason": "refuted", "facts": [code]}})
    assert f"Point {p2}: duplicate of point {p1}, which is dropped" in box.pending(), box.pending()
    assert box.run("close").returncode != 0


@sandbox
def test_a_diverging_claim_needs_a_point_that_is_not_dropped(box):
    box.open()
    box.settle(claims=[1, 5, 7], decisions=[3, 4])
    box.ok("classify", {"item": 2, "kind": "claim"})
    box.rec("checks", {"item": 2, "result": "diverges", "origin": "seen", "journal": [box.look()],
                       "evidence": "the token shows up in the runtime log"})
    seen = box.fact("the token leaves in the log", "seen")
    p = box.point(title="Token leaks", category="leak", relation="causes", claim=2, links=[seen], **five(),
                  exits={"code": "catch it", "statement": "reword"})
    assert "Claim 2 diverges" not in box.pending()
    code = box.fact("an earlier validation blocks the token", "code", "validate.py:12")
    box.rec("points", {"point": p, "drop": {"reason": "refuted", "facts": [code]}})
    assert "Claim 2 diverges" in box.pending(), box.pending()


@sandbox
def test_a_search_at_zero_declares_its_coverage(box):
    box.open()
    box.settle()
    fact = box.fact("the header is logged", "deduced", "same path")
    box.rec_refused("searches", {"fact": fact, "where": "logs", "period": "30 days", "result": 0}, "complete")
    box.rec_refused("searches", {"fact": fact, "where": "logs", "period": "30 days", "result": 0, "complete": True,
                                 "left_out": "x"}, "left_out")
    box.rec_refused("searches", {"fact": fact, "where": "logs", "period": "30 days", "result": 0, "complete": False}, "complete")
    box.rec("searches", {"fact": fact, "where": "the app log", "period": "30 days", "result": 0, "complete": True})
    box.rec("searches", {"fact": fact, "where": "the edge log", "period": "7 days", "result": 0, "left_out": "the CDN logs"})
    box.point(title="Header may leak", category="leak", relation="causes", links=[fact], **five())
    box.rec("reproductions", {"fact": fact, "result": "not-possible", "text": "needs a failure"})
    box.ok("close")
    page = page_of(box)
    assert "everything in that place and period was searched" in page and "left out: the CDN logs" in page, page


@sandbox
def test_a_null_drop_undoes_it(box):
    box.open()
    box.settle()
    seen = box.fact("the token leaves in the log", "seen")
    p = box.point(title="Token leaks", category="leak", relation="causes", links=[seen], **five(),
                  drop={"reason": "no-concrete-case", "tried": "every input of the form"})
    assert box.group_of(p).startswith(f"point {p} [dropped]")
    box.rec("points", {"point": p, "drop": None})
    assert box.group_of(p).startswith(f"point {p} [fix]") and box.state()["points"][p - 1]["drop"] is None


@sandbox
def test_the_verdict_line_counts_what_could_not_be_checked(box):
    box.open()
    box.settle()
    unverified = box.fact("the consumer reads the field", "unverified", "a private repository")
    box.rec("facts", {"fact": unverified, "tried": "asked for access", "blocked_by": "private", "stopped_at": "search"})
    box.point(title="A consumer may break", category="broken-consumer", relation="causes", links=[unverified], **five())
    deduced = box.fact("the header is logged", "deduced", "same path")
    box.rec("searches", {"fact": deduced, "where": "the app log", "period": "30 days", "impossible": "rotated"})
    box.rec("reproductions", {"fact": deduced, "result": "not-possible", "text": "needs a failure"})
    box.point(title="Header may leak", category="leak", relation="causes", links=[deduced], **five())
    box.point(title="Maybe a race", category="lost-data", drop={"reason": "no-concrete-case", "tried": "two saves in a row"})
    shown = box.ok("show")
    assert "no-concrete-case=1 unverified=1 search-impossible=1 not-reproducible=1" in shown, shown
    out = box.ok("close")
    assert "no-concrete-case=1" in out
    assert "Not looked at or not checked: 4." in page_of(box)
    dropped = record_of(box).split("# Dropped")[1]
    assert "Maybe a race" in dropped and "two saves in a row" in dropped, dropped


@sandbox
def test_one_record_adds_a_kind_and_answers_its_questions(box):
    box.open()
    first = len(box.state()["questions"]) + 1
    box.ok("record", {"answers": [{"question": first, "status": "not-applicable", "reason": "no batch"}], "kinds": {"add": ["flow"]}})
    assert box.state()["questions"][first - 1]["status"] == "not-applicable"


@sandbox
def test_a_promoted_fact_keeps_the_journal_that_promoted_it(box):
    box.open()
    fact = box.fact("it leaks", "deduced", "same path")
    entry = box.look()
    box.rec("searches", {"fact": fact, "where": "logs", "period": "7 days", "result": 3, "journal": [entry]})
    assert box.state()["facts"][fact - 1]["journal"] == [entry]
    box.rec("facts", {"fact": fact, "text": "it leaks the token"})
    assert box.state()["facts"][fact - 1]["text"] == "it leaks the token"


def two_fix_points(box):
    box.open()
    box.settle()
    seen = box.fact("the token leaves in the log", "seen")
    p1 = box.point(title="Token leaks", category="leak", relation="causes", links=[seen], **five())
    p2 = box.point(title="Token leaks again", category="leak", relation="causes", links=[seen], **five())
    return p1, p2


@sandbox
def test_duplicates_in_a_cycle_hold_for_neither(box):
    p1, p2 = two_fix_points(box)
    box.rec("points", {"point": p1, "drop": {"reason": "duplicate", "point": p2}})
    box.rec("points", {"point": p2, "drop": {"reason": "duplicate", "point": p1}})
    assert box.group_of(p1).startswith(f"point {p1} [fix]") and box.group_of(p2).startswith(f"point {p2} [fix]")
    pending = box.pending()
    assert f"Point {p1}: duplicate of point {p2}" in pending and f"Point {p2}: duplicate of point {p1}" in pending, pending
    assert "cycle" in pending


@sandbox
def test_an_absence_reproduced_on_the_system_is_contradicted(box):
    p1, _ = two_fix_points(box)
    absent = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    box.rec("searches", {"fact": absent, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    out = box.rec("reproductions", {"fact": absent, "result": "reproduced", "on": "system", "text": "it sent the header",
                                    "journal": [box.look()]})
    assert "contradicts" in out, out
    assert box.state()["facts"][absent - 1]["origin"] == "deduced"
    box.rec("points", {"point": p1, "drop": {"reason": "refuted", "facts": [absent]}})
    assert box.group_of(p1).startswith(f"point {p1} [fix]") and "contradicts" in box.pending(), box.pending()


@sandbox
def test_absence_cannot_be_flipped_once_searched(box):
    box.open()
    absent = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    box.rec("facts", {"fact": absent, "absence": False, "origin": "deduced"})
    box.rec("facts", {"fact": absent, "absence": True})
    box.rec("searches", {"fact": absent, "where": "logs", "period": "7 days", "result": 2, "journal": [box.look()]})
    box.rec_refused("facts", {"fact": absent, "absence": False, "origin": "code", "evidence": "x.py:1"}, "absence")
    plain_fact = box.fact("it leaks", "deduced", "same path")
    box.rec("reproductions", {"fact": plain_fact, "result": "not-possible", "text": "needs a failure"})
    box.rec_refused("facts", {"fact": plain_fact, "absence": True}, "absence")


@sandbox
def test_a_duplicate_of_a_lighter_point_does_not_hold(box):
    box.open()
    box.settle()
    seen = box.fact("the token leaves in the log", "seen")
    fix = box.point(title="Token leaks", category="leak", relation="causes", links=[seen], **five())
    hint = box.point(title="Log less", category="outside-list", note="trim the log at sync.py:3")
    box.rec("points", {"point": fix, "drop": {"reason": "duplicate", "point": hint}})
    assert box.group_of(fix).startswith(f"point {fix} [fix]"), box.group_of(fix)
    assert f"Point {fix}: duplicate of point {hint}, which is lighter" in box.pending(), box.pending()
    box.rec("points", {"point": fix, "drop": None})
    box.rec("points", {"point": hint, "drop": {"reason": "duplicate", "point": fix}})
    assert box.group_of(hint).startswith(f"point {hint} [dropped]"), "a lighter point can be a duplicate of a heavier one"


def git_repo(box):
    repo = os.path.join(box.home, "repo")
    os.makedirs(repo)

    def git(*a):
        return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    open(os.path.join(repo, "a.txt"), "w").write("1")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    git("checkout", "-q", "-b", "work")
    open(os.path.join(repo, "a.txt"), "w").write("2")
    git("commit", "-q", "-am", "second change")
    return repo, git("rev-parse", "HEAD")


def with_body(box, name, body):
    path = os.path.join(box.home, name)
    json.dump({**PR, "body": body}, open(path, "w"))
    return {**box.env, "FAKE_GH_PR": path}


@sandbox
def test_open_with_a_link_reviews_the_pr_of_the_link(box):
    log = os.path.join(box.home, "gh.log")
    env = {**box.env, "FAKE_GH_LOG": log}
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "https://github.com/acme/shop/pull/7", env=env)
    assert r.returncode == 0 and "review key: 7" in r.stdout, r.stderr
    calls = [json.loads(line) for line in open(log)]
    assert calls[0][:4] == ["-R", "acme/shop", "pr", "view"], calls
    assert any("repos/acme/shop/pulls/7/comments" in call for call in calls), calls
    other_pr = os.path.join(box.home, "other.json")
    json.dump({**PR, "title": "Other repository", "url": "https://github.com/other/thing/pull/7"}, open(other_pr, "w"))
    second = {**env, "FAKE_GH_PR": other_pr, "CLAUDE_CODE_SESSION_ID": "sess-second"}
    open(log, "w").close()
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "https://github.com/other/thing/pull/7", env=second)
    assert r.returncode == 0 and "review key: thing-7" in r.stdout, r.stderr + r.stdout
    calls = [json.loads(line) for line in open(log)]
    assert calls[0][:2] == ["-R", "other/thing"], calls
    assert any("repos/other/thing/pulls/7/comments" in call for call in calls), calls
    other = json.load(open(os.path.join(box.ws, "review-pr-thing-7", "review.json"), encoding="utf-8"))
    assert other["pr"]["repository"] == "thing" and other["pr"]["title"] == "Other repository", other["pr"]
    assert box.state()["pr"]["repository"] == "shop", "the first review stays as it was"
    third = {**second, "CLAUDE_CODE_SESSION_ID": "sess-third"}
    again = box.raw("open", "--workspace", "ABC-1", "--pr", "https://github.com/other/thing/pull/7", env=third)
    assert again.returncode != 0 and "already open" in again.stderr and "thing-7" in again.stderr, again.stderr
    again = box.raw("open", "--workspace", "ABC-1", "--pr", "7", env={**box.env, "CLAUDE_CODE_SESSION_ID": "sess-third"})
    assert again.returncode != 0 and "already open" in again.stderr and "review-pr-7" in again.stderr, again.stderr
    open(log, "w").close()
    again = box.raw("open", "--workspace", "ABC-1", "--pr", "https://www.github.com/acme/shop/pull/7",
                    env={**env, "CLAUDE_CODE_SESSION_ID": "sess-third"})
    assert again.returncode != 0 and "already open" in again.stderr and "review-pr-7" in again.stderr, again.stderr
    assert [json.loads(line) for line in open(log)][0][:2] == ["-R", "acme/shop"], "www.github.com is github.com"


@sandbox
def test_the_collection_loses_no_sentence_of_the_author(box):
    body = "\n".join([
        "#123 fixes the crash on save.", "",
        "## Breaking: the v1 endpoint is gone", "",
        "## Summary", "",
        "The limit went from 10 to",
        "20. After that the job stops.", "",
        "[Note]: the old flag stays until March.", "",
        "Generated with the new builder, the report keeps its columns.", "",
        "[ci]: https://example.com/ci", "",
        "\U0001F916 Generated with [Some Tool](https://example.com)", ""])
    env = with_body(box, "pr4.json", body)
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7", "--issue-file", os.path.join(box.home, "issue.json"), env=env)
    assert r.returncode == 0, r.stderr
    found = [(i["source"], i["section"], i["text"]) for i in box.state()["items"]]
    assert found == [
        ("pr", None, "#123 fixes the crash on save."),
        ("pr", None, "Breaking: the v1 endpoint is gone"),
        ("pr", "Summary", "The limit went from 10 to 20. After that the job stops."),
        ("pr", "Summary", "[Note]: the old flag stays until March."),
        ("pr", "Summary", "Generated with the new builder, the report keeps its columns."),
        ("issue", None, "The error alert fires every day."),
        ("issue", None, "The API token shows up in the error logs."),
        ("issue-comment", None, "Please keep the batch running."),
        ("pr", "PR title", "Fix retries in the sync job"),
        ("issue", "Issue title", "Sync alert"),
    ], found


@sandbox
def test_only_the_tool_footer_is_cut_never_a_last_sentence_of_the_author(box):
    cases = (
        ("Adds the index on orders.status.\n\nGenerated with `yarn typeorm migration:generate`, then checked on staging: 0 locks.\n",
         ["Adds the index on orders.status.", "Generated with `yarn typeorm migration:generate`, then checked on staging: 0 locks."]),
        ("Pairing session.\n\nCo-Authored-By: Ana (she ran it on production yesterday, no errors)\n",
         ["Pairing session.", "Co-Authored-By: Ana (she ran it on production yesterday, no errors)"]),
        ("Adds the index.\n\n\U0001F916 Generated with [Some Tool](https://example.com/tool)\n\n"
         "Co-Authored-By: Some Tool <noreply@example.com>\n", ["Adds the index."]),
    )
    for n, (body, expected) in enumerate(cases):
        env = {**with_body(box, f"footer{n}.json", body), "CLAUDE_CODE_SESSION_ID": f"sess-footer-{n}"}
        workspace = os.path.join(box.vault, "issues", f"F-{n}")
        os.makedirs(workspace)
        r = box.raw("open", "--workspace", f"F-{n}", "--pr", "7", env=env)
        assert r.returncode == 0, r.stderr
        state = json.load(open(os.path.join(workspace, "review-pr-7", "review.json"), encoding="utf-8"))
        texts = [i["text"] for i in state["items"] if i["section"] != "PR title"]
        assert texts == expected, (n, texts)


@sandbox
def test_open_pending_and_show_give_the_whole_item_with_its_section(box):
    long = "The sync job retries each failed call three times, " + "waiting a little longer each time, " * 6 + "and then gives up."
    env = with_body(box, "pr5.json", "## Retries\n\n" + long + "\n")
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7", env=env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.count(long) == 1 and "Retries" in r.stdout, r.stdout
    pending = box.pending()
    assert long in pending and "Retries" in pending, pending
    box.ok("classify", {"item": 1, "kind": "claim"})
    pending = box.pending()
    assert long not in pending and "Claim 1" in pending, pending
    out = box.ok("show", None, "--item", "1")
    assert long in out and "Retries" in out and "claim" in out, out
    r = box.run("show", None, "--item", "99")
    assert r.returncode != 0 and "no item 99" in r.stderr, r.stderr


@sandbox
def test_the_comment_texts_live_outside_review_json(box):
    box.open()
    assert "SECRET" not in open(box.state_file, encoding="utf-8").read(), "the comment texts must not be in review.json"
    assert box.state()["comments"]["released"] is False
    locked = json.load(open(os.path.join(box.folder, "comments.locked.json"), encoding="utf-8"))
    assert sorted(c["body"].split()[0] for c in locked) == ["SECRET-COMMENT", "SECRET-INLINE", "SECRET-REVIEW-BODY"], locked
    assert box.run("comments").returncode != 0
    box.rec("answers", [{"question": q, "status": "answered", "answer": "read it"} for q in box.question_ids()])
    out = box.ok("comments")
    assert all(text in out for text in ("SECRET-COMMENT", "SECRET-INLINE", "SECRET-REVIEW-BODY")), out
    assert box.state()["comments"]["released"] is True


@sandbox
def test_broken_inputs_are_refused_with_what_to_fix(box):
    box.open()
    open(box.state_file, "w").write("{broken")
    for command in ("pending", "show"):
        r = box.run(command)
        assert r.returncode != 0 and "Traceback" not in r.stderr and "review.json" in r.stderr and "not valid JSON" in r.stderr, r.stderr
    r = box.raw("open", "--workspace", "ABC-1", "--pr", "7")
    assert r.returncode != 0 and "Traceback" not in r.stderr and "not valid JSON" in r.stderr, r.stderr
    other = Box(os.path.join(box.home, "second"))
    issue = os.path.join(other.home, "adf.json")
    json.dump({"key": "ABC-2", "title": "t", "description": {"type": "doc", "version": 1, "content": []}}, open(issue, "w"))
    r = other.raw("open", "--workspace", "ABC-1", "--pr", "7", "--issue-file", issue)
    assert r.returncode != 0 and "Traceback" not in r.stderr, r.stderr
    assert "description" in r.stderr and "text" in r.stderr and "{key, title, description" in r.stderr, r.stderr
    assert not os.path.exists(other.folder)
    repo, _ = git_repo(other)
    for value, why in (("nope..work", "nope"), ("work..work", "no commits")):
        r = other.raw("open", "--workspace", "ABC-1", "--range", value, "--repo", repo)
        assert r.returncode != 0 and "Traceback" not in r.stderr and why in r.stderr, (value, r.stderr, r.stdout)
    assert not [n for n in os.listdir(other.ws) if n.startswith("review-pr-")], os.listdir(other.ws)


@sandbox
def test_a_conclusion_carries_its_proof(box):
    box.open()
    box.ok("classify", [{"item": 1, "kind": "claim"}, {"item": 2, "kind": "claim"}])
    box.rec_refused("checks", {"item": 1, "result": "holds", "evidence": "sync.py:3"}, "origin")
    box.rec_refused("checks", {"item": 1, "result": "diverges", "evidence": "sync.py:3"}, "origin")
    box.rec_refused("checks", {"item": 1, "result": "holds", "origin": "deduced", "evidence": "sync.py:3"}, "origin")
    box.rec_refused("checks", {"item": 1, "result": "holds", "origin": "seen", "evidence": "ran the job"}, "journal")
    box.rec_refused("checks", {"item": 1, "result": "holds", "origin": "code", "evidence": "read the retry module"}, "file:line")
    box.rec_refused("checks", {"item": 1, "result": "unverifiable", "origin": "code", "evidence": "sync.py:3"}, "origin")
    box.rec("checks", {"item": 1, "result": "holds", "origin": "code", "evidence": "sync.py:3 retries three times"})
    looked = box.look()
    box.rec("checks", {"item": 2, "result": "holds", "origin": "seen", "journal": [looked], "evidence": "no token in 30 days of logs"})
    box.rec("checks", {"item": 2, "result": "unverifiable", "evidence": "needs production access"})
    items = box.state()["items"]
    assert items[0]["origin"] == "code" and items[1]["origin"] is None and items[1]["journal"] == [], items[:2]
    box.rec_refused("facts", {"text": "a validation blocks it", "origin": "code", "evidence": "the validation module"}, "file:line")
    fact = box.fact("it fails", "deduced", "same path as the other failure")
    box.rec_refused("facts", {"fact": fact, "origin": "code"}, "file:line")
    box.rec("facts", {"fact": fact, "origin": "code", "evidence": "worker.py:28"})


@sandbox
def test_close_needs_before_kinds_and_released_comments(box):
    box.open()
    box.settle(complete=False)
    pending = box.pending()
    assert "Before the diff" in pending and "Kinds of change" in pending and "Comments of other reviewers" in pending, pending
    r = box.run("close")
    assert r.returncode != 0 and "Before the diff" in r.stderr and "Kinds of change" in r.stderr, r.stderr
    box.rec_refused("kinds", {"none": ""}, "none")
    box.rec_refused("kinds", {"add": ["flow"], "none": "x"}, "none")
    box.rec("before", {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."})
    box.rec("kinds", {"none": "a rename only, no flow, screen, refactor or rule"})
    box.rec("plain", {"pr": "Renames a field.", "verdict": "It can go up."})
    pending = box.pending()
    assert "Before the diff" not in pending and "Kinds of change" not in pending and "Comments of other reviewers" in pending, pending
    assert box.run("close").returncode != 0
    box.ok("comments")
    assert box.pending().startswith("pending: 0"), box.pending()
    box.ok("close")


@sandbox
def test_kinds_added_count_as_chosen(box):
    box.open()
    box.settle(complete=False)
    box.rec("kinds", {"add": ["flow"]})
    assert "Kinds of change" not in box.pending()
    box.rec_refused("kinds", {"none": "nothing applies"}, "none")


@sandbox
def test_a_point_cites_only_a_claim_that_diverges_or_could_not_be_checked(box):
    box.open()
    box.settle()
    fact = box.fact("the revert leaves rows", "code")
    box.rec_refused("points", {"title": "x", "claim": 1}, "holds")
    box.rec("checks", {"item": 5, "result": "unverifiable", "evidence": "we have no run of the revert"})
    box.point(title="The revert may leave rows", category="unrepaired-state", relation="causes", claim=5, links=[fact])
    box.rec("checks", {"item": 7, "result": "diverges", "origin": "code", "evidence": "sync.py:7"})
    p = box.point(title="Other", category="wrong-result", relation="causes", claim=7, links=[fact])
    box.refused("record", {"checks": [{"item": 7, "result": "holds", "origin": "code", "evidence": "sync.py:7"}]}, f"point {p}")
    box.ok("record", {"checks": [{"item": 7, "result": "holds", "origin": "code", "evidence": "sync.py:7"}],
                      "points": [{"point": p, "claim": None}]})


@sandbox
def test_reclassifying_an_item_a_point_cites_is_refused(box):
    box.open()
    box.settle()
    box.rec("checks", {"item": 2, "result": "diverges", "origin": "code", "evidence": "wrapper.py:94"})
    fact = box.fact("the wrapper hands over the error", "code", "wrapper.py:94")
    box.point(title="Token leaks", category="leak", relation="causes", claim=2, links=[fact])
    box.point(title="No time limit", category="wrong-result", relation="causes", links=[fact], reopens=4)
    box.rec("compares", {"item": 3, "author_list": ["headers"], "code_list": ["headers", "the stack"], "rests_on": "small logs"})
    for item, kind in ((2, "context"), (4, "claim"), (3, "context")):
        box.refused("classify", {"item": item, "kind": kind}, "point")
    box.ok("classify", {"item": 2, "kind": "claim"})
    assert box.state()["items"][1]["result"] == "diverges", "the same kind changes nothing"


@sandbox
def test_compare_needs_both_lists(box):
    box.open()
    box.ok("classify", {"item": 3, "kind": "decision"})
    box.rec_refused("compares", {"item": 3, "author_list": [], "code_list": ["headers"], "rests_on": "r"}, "author_list")
    box.rec_refused("compares", {"item": 3, "author_list": ["headers"], "code_list": [], "rests_on": "r"}, "code_list")


@sandbox
def test_unused_facts_and_a_promise_in_a_weak_point_are_warnings(box):
    box.open()
    box.settle()
    unused = box.fact("the cache is warmed at start", "code", "boot.py:5")
    target = box.fact("the retry runs twice", "deduced", "same loop")
    box.rec("searches", {"fact": target, "where": "logs", "period": "7 days", "result": 0, "complete": True})
    in_check = box.fact("the header is cut", "code", "log.py:3")
    box.ok("classify", {"item": 6, "kind": "claim"})
    box.rec("checks", {"item": 6, "result": "holds", "origin": "code", "evidence": "log.py:3", "facts": [in_check]})
    box.rec_refused("checks", {"item": 6, "result": "holds", "origin": "code", "evidence": "log.py:3", "facts": [99]}, "no fact 99")
    linked = box.fact("the token leaves", "deduced", "same path")
    weak = box.point(title="The token will leave", category="leak", relation="causes", links=[linked], **five(case="o job vai falhar"))
    box.rec("searches", {"fact": linked, "where": "logs", "period": "7 days", "result": 0, "complete": True})
    box.rec("reproductions", {"fact": linked, "result": "not-possible", "text": "needs a failure"})
    strong = box.fact("the wrapper drops the body", "code", "wrapper.py:9")
    defeat = box.fact("the limit is 30 s", "code", "worker.py:30")
    refuting = box.fact("a validation blocks it", "code", "validate.py:12")
    box.point(title="The body will be lost", category="lost-data", relation="causes", links=[strong], reopens=3, new_fact=defeat,
              **five())
    box.point(title="Gone", category="leak", drop={"reason": "refuted", "facts": [refuting]})
    out = box.pending()
    assert out.startswith("pending: 0"), out
    warnings = [line for line in out.splitlines() if line.startswith("warning:")]
    unused_lines = [line for line in warnings if "cited by nothing" in line]
    assert len(unused_lines) == 1 and f"fact {unused}," in unused_lines[0] and f"fact {target}" in unused_lines[0], warnings
    for other in (in_check, linked, strong, defeat, refuting):
        assert f"fact {other}," not in unused_lines[0] and not unused_lines[0].endswith(f"fact {other}"), (other, unused_lines)
    promises = [line for line in warnings if f"point {weak}" in line]
    assert len(promises) == 1 and "'will'" in promises[0] and "'vai'" in promises[0], warnings
    assert not [line for line in warnings if "point 2" in line], "a point that rests on the code may say 'will'"
    box.ok("close")
    page = page_of(box)
    assert "the cache is warmed at start" in page and "the retry runs twice" in page, "the unused facts are on the page"
    line = page.split('class="unused"')[1].split("</p>")[0]
    assert "the cache is warmed at start" in line and "the header is cut" not in line, line


@sandbox
def test_the_page_gives_the_three_answers_of_the_author(box):
    finished_review(box)
    box.ok("close")
    page = page_of(box)
    for words in ("fix it", "show it does not happen", "accept the risk in writing", "Silence closes nothing"):
        assert words in page, words


@sandbox
def test_a_contradiction_says_what_contradicted_the_fact(box):
    p1, p2 = two_fix_points(box)
    searched = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    box.rec("searches", {"fact": searched, "where": "logs", "period": "7 days", "result": 2, "journal": [box.look()]})
    run = number_in(box.rec("facts", {"text": "the job never retries twice", "evidence": "e", "absence": True}), "fact")
    box.rec("reproductions", {"fact": run, "result": "reproduced", "on": "system", "text": "it retried twice", "journal": [box.look()]})
    box.rec("points", {"point": p1, "drop": {"reason": "refuted", "facts": [searched]}})
    box.rec("points", {"point": p2, "drop": {"reason": "refuted", "facts": [run]}})
    lines = box.pending().splitlines()
    by_search = next(line for line in lines if f"fact {searched} says" in line)
    by_run = next(line for line in lines if f"fact {run} says" in line)
    assert "a search found it" in by_search and "reproduction" not in by_search, by_search
    assert "a reproduction on the system" in by_run and "search" not in by_run, by_run


@sandbox
def test_an_absence_reproduced_on_an_imitation_stays_weak(box):
    p1, _ = two_fix_points(box)
    absent = number_in(box.rec("facts", {"text": "no call sends the header", "evidence": "e", "absence": True}), "fact")
    box.rec("searches", {"fact": absent, "where": "logs", "period": "30 days", "result": 0, "complete": True})
    box.rec("reproductions", {"fact": absent, "result": "reproduced", "on": "imitation", "text": "a script sent the header"})
    assert box.state()["facts"][absent - 1]["origin"] == "deduced", box.state()["facts"][absent - 1]
    box.rec("points", {"point": p1, "drop": {"reason": "refuted", "facts": [absent]}})
    assert box.group_of(p1).startswith(f"point {p1} [fix]"), box.group_of(p1)


@sandbox
def test_the_page_opens_in_plain_words(box):
    box.open()
    box.settle(complete=False)
    box.rec("before", {"problem": "The alert fires daily.", "mechanism": "A timeout fails the batch."})
    box.rec("kinds", {"none": "a rename only"})
    box.ok("comments")
    assert "In a few words" in box.pending(), box.pending()
    r = box.run("close")
    assert r.returncode != 0 and "In a few words" in r.stderr, r.stderr
    box.rec_refused("plain", {"pr": "x"}, "verdict")
    box.rec_refused("plain", {"pr": "x", "verdict": "y", "other": "z"}, "other")
    box.rec("plain", {"pr": "Orders <b>stop</b> failing on one timeout.", "verdict": "It can go up once the retry is tested."})
    assert "In a few words" not in box.pending()
    code = box.fact("the wrapper hands over the error", "code", "wrapper.py:94")
    box.point(title="The token can leave through the log", category="leak", relation="causes",
              links=[code], **five(ask="Open one log line and look for the header"))
    box.ok("close")
    page = open(os.path.join(box.folder, "review.html"), encoding="utf-8").read()
    assert page.index('class="card verdict') < page.index('class="short"') < page.index("<summary>Before the diff"), \
        "the plain summary comes right after the verdict"
    verdict = page.split('class="card verdict')[1].split("</header>")[0]
    opening = page.split('class="short"')[1].split("</section>")[0]
    assert "It can go up once the retry is tested." in verdict, verdict
    assert "In a few words" in opening and "Orders &lt;b&gt;stop&lt;/b&gt; failing on one timeout." in opening, opening
    assert "The alert fires daily." in opening and "A timeout fails the batch." in page.split("<summary>Before the diff")[1]
    card = page.split('<article class="card finding">')[1].split("</article>")[0]
    shown, proof = card.split('<details class="proof">', 1)
    labels = [shown.index(label) for label in ("What happens", "If nothing is done", "Weak point", "What we ask")]
    assert labels == sorted(labels) and "Open one log line and look for the header" in shown, shown
    assert "wrapper.py:94" not in shown and "wrapper.py:94" in proof, proof
    record = open(os.path.join(box.folder, "review.md"), encoding="utf-8").read()
    assert "Orders <b>stop</b> failing on one timeout." in record, record


def main():
    tests =[v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = []
    for test in tests:
        try:
            test()
            print(f"ok    {test.__name__}")
        except Exception as error:
            failed.append(test.__name__)
            print(f"FAIL  {test.__name__}: {str(error)[:300]}")
            if os.environ.get("TRACE"):
                traceback.print_exc()
    print(f"\n{len(tests) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
