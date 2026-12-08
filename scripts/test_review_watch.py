#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
WATCH = os.path.join(HERE, "review_watch.py")
SESSION = "sess-watch"


class Box:
    def __init__(self, tmp):
        self.home = tmp
        self.vault = os.path.join(tmp, "vault")
        self.ws = os.path.join(self.vault, "issues", "ABC-1")
        self.folder = os.path.join(self.ws, "review-pr-7")
        self.locked = os.path.join(self.folder, "comments.locked.json")
        os.makedirs(os.path.join(self.ws, "scripts"))
        os.makedirs(os.path.join(self.ws, "tasks"))
        os.makedirs(self.folder)
        for path, text in ((os.path.join(self.ws, "index.md"), "# ABC-1\nThe plan says the retry is fine.\n"),
                           (os.path.join(self.ws, "tasks", "2-retry.md"), "# Retry\n"),
                           (os.path.join(self.ws, "scripts", "x.json"), "{}")):
            open(path, "w", encoding="utf-8").write(text)
        self.write_state(released=False)
        json.dump([{"author": "rev1", "body": "SECRET-COMMENT the retry is wrong"}],
                  open(self.locked, "w", encoding="utf-8"))
        self.env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp}
        self.activate()

    def write_state(self, released=None, closed=False, last_record=None):
        state = {"key": "7", "closed": closed, "items": [{"id": 1, "text": "x", "kind": "context"}]}
        if released is not None:
            state["comments"] = {"released": released}
        if last_record is not None:
            state["last_record_journal"] = last_record
        json.dump(state, open(os.path.join(self.folder, "review.json"), "w", encoding="utf-8"))

    def pointer(self):
        return os.path.join(self.home, ".config", "devflow", "active-review", f"{SESSION}.json")

    def activate(self):
        os.makedirs(os.path.dirname(self.pointer()), exist_ok=True)
        json.dump({"folder": self.folder, "workspace": self.ws, "key": "7", "session": SESSION,
                   "expires": time.time() + 3600}, open(self.pointer(), "w", encoding="utf-8"))

    def hook(self, mode, tool, session=SESSION, agent=None, **tool_input):
        payload = {"session_id": session, "tool_name": tool, "tool_input": tool_input, "cwd": self.home}
        if agent:
            payload.update(agent_id=agent, agent_type="general-purpose")
        return subprocess.run([sys.executable, WATCH, mode], input=json.dumps(payload), capture_output=True,
                              text=True, encoding="utf-8", env=self.env, cwd=self.home)

    def gate(self, tool, session=SESSION, agent=None, **tool_input):
        return self.hook("gate", tool, session, agent, **tool_input)

    def journal(self, agent=None, command="grep -c x app.log"):
        r = self.hook("journal", "Bash", agent=agent, command=command)
        assert r.returncode == 0 and not r.stderr, r
        if not r.stdout.strip():
            return None
        output = json.loads(r.stdout)["hookSpecificOutput"]
        assert output["hookEventName"] == "PostToolUse", output
        return output["additionalContext"]

    def blocked(self, why, tool, **tool_input):
        r = self.gate(tool, **tool_input)
        assert r.returncode == 2 and why in r.stderr, f"{tool} {tool_input} should be blocked ({why!r}): {r.returncode} {r.stderr}"
        return r.stderr

    def free(self, tool, **tool_input):
        r = self.gate(tool, **tool_input)
        assert r.returncode == 0, f"{tool} {tool_input} should be free: {r.stderr}"


def workspace_reads(box):
    return (("Read", {"file_path": os.path.join(box.ws, "index.md")}),
            ("Read", {"file_path": os.path.join(box.ws, "tasks", "2-retry.md")}),
            ("Grep", {"pattern": "retry", "path": box.ws}),
            ("Grep", {"pattern": "retry", "path": box.vault}),
            ("Glob", {"pattern": "**/*.md", "path": os.path.join(box.ws, "tasks")}),
            ("Grep", {"pattern": "retry"}))


def comment_reads(box):
    return (("Read", {"file_path": box.locked}),
            ("Grep", {"pattern": "retry", "path": box.folder}),
            ("Bash", {"command": "gh pr view 1 --comments"}),
            ("Bash", {"command": "cd /repo && gh pr view 1 -c | head -50"}),
            ("Bash", {"command": "gh pr view 1 --json title,comments"}),
            ("Bash", {"command": "gh api repos/o/r/pulls/1/comments"}),
            ("Bash", {"command": "GH_PAGER= gh api repos/o/r/issues/1/comments --paginate"}),
            ("Bash", {"command": "gh api \"repos/o/r/pulls/$(echo 1)/comments\""}))


def test_the_workspace_of_the_change_is_closed_while_the_review_is_open(box):
    for tool, inputs in workspace_reads(box):
        message = box.blocked("independen", tool, **inputs)
    assert "review-pr-" in message and "scripts/" in message, message
    for tool, inputs in (("Read", {"file_path": os.path.join(box.ws, "scripts", "x.json")}),
                         ("Read", {"file_path": os.path.join(box.folder, "review.json")}),
                         ("Glob", {"pattern": "*", "path": os.path.join(box.ws, "scripts")}),
                         ("Grep", {"pattern": "x", "path": os.path.join(box.ws, "review-pr-3")}),
                         ("Read", {"file_path": os.path.join(box.home, "repo", "sync.py")}),
                         ("Grep", {"pattern": "x", "path": os.path.join(box.home, "repo")}),
                         ("Bash", {"command": "grep -rn retry /repo"})):
        box.free(tool, **inputs)


def test_the_comments_of_other_reviewers_stay_locked_until_comments_runs(box):
    for tool, inputs in comment_reads(box):
        message = box.blocked("locked", tool, **inputs)
    assert "devflow review-memory comments --workspace ABC-1 --pr 7" in message, message
    for command in ("gh pr view 1", "gh pr view 1 --json title,body", "gh api repos/o/r/pulls/1",
                    "gh api repos/o/r/pulls/1/files", "echo --comments", "git log --grep comments"):
        box.free("Bash", command=command)
    box.write_state(released=True)
    for tool, inputs in comment_reads(box):
        box.free(tool, **inputs)
    os.remove(box.locked)
    box.write_state()
    box.free("Bash", command="gh pr view 1 --comments")


def test_a_state_without_the_comments_flag_is_locked_while_the_locked_file_exists(box):
    box.write_state()
    box.blocked("locked", "Read", file_path=box.locked)
    box.blocked("locked", "Bash", command="gh pr view 1 --comments")


def test_nothing_is_blocked_without_an_open_review(box):
    calls = workspace_reads(box) + comment_reads(box)
    box.blocked("independen", calls[0][0], **calls[0][1])
    box.blocked("locked", calls[-1][0], **calls[-1][1])
    for tool, inputs in calls:
        r = box.gate(tool, session="other-session", **inputs)
        assert r.returncode == 0, ("another session's calls are never blocked", tool, inputs, r.stderr)
    box.write_state(released=False, closed=True)
    for tool, inputs in calls:
        box.free(tool, **inputs)
    box.write_state(released=False)
    os.remove(box.pointer())
    for tool, inputs in calls:
        box.free(tool, **inputs)


def test_a_search_without_path_above_the_workspace_is_told_to_pass_path(box):
    message = box.blocked("independen", "Grep", pattern="retry")
    assert "`path`" in message, message
    message = box.blocked("independen", "Glob", pattern="**/*.md")
    assert "`path`" in message, message
    message = box.blocked("independen", "Grep", pattern="retry", path=box.ws)
    assert "`path`" not in message, "a search given a path is told about the workspace, not about `path`"


def test_only_the_comments_resource_is_locked_in_gh_api(box):
    for command in ("gh api repos/o/r/commits/abc123/comments", "gh api repos/o/r/pulls/1/reviews",
                    "gh api repos/o/r/pulls/1/reviews/9/comments", "gh api repos/o/r/pulls/comments",
                    "gh api /repos/o/r/issues/1/comments?per_page=100",
                    "gh api https://api.github.com/repos/o/r/pulls/1/comments"):
        box.blocked("locked", "Bash", command=command)
    for command in ("gh api repos/o/r/contents/src/comments/service.ts",
                    "gh api repos/o/r/contents/comments", "gh api repos/o/r/git/trees/main?recursive=1"):
        box.free("Bash", command=command)


def test_the_journal_hook_returns_the_entry_number_without_reading_the_journal(box):
    assert box.journal() == "journal #1 (1 investigation calls since the last record)"
    assert box.journal() == "journal #2 (2 investigation calls since the last record)"
    assert box.journal(agent="agent-1") == "journal #3", "a subagent gets its number, it does not count"
    assert box.journal() == "journal #4 (3 investigation calls since the last record)"
    assert box.journal(command="devflow review-memory pending --workspace ABC-1 --pr 7") is None, "not investigation"
    box.write_state(last_record=4)
    assert box.journal() == "journal #5 (1 investigation calls since the last record)", "a record starts again"


def test_the_journal_warns_from_the_seventh_call_without_record(box):
    for _ in range(6):
        context = box.journal()
    assert "record" not in context.split(")", 1)[1], context
    context = box.journal()
    assert context.startswith("journal #7 (7 investigation calls since the last record)"), context
    assert "devflow review-memory record --workspace ABC-1 --pr 7" in context and "3" in context, context
    assert box.journal(agent="agent-1") == "journal #8", "a subagent is not warned"


def test_the_gate_blocks_the_eleventh_main_call_until_a_record(box):
    for _ in range(9):
        box.journal()
    for _ in range(5):
        box.journal(agent="agent-1")
    box.free("Bash", command="grep -c x app.log")
    box.journal()
    message = box.blocked("record", "Bash", command="grep -c x app.log")
    assert "10" in message and "devflow review-memory record --workspace ABC-1 --pr 7" in message, message
    assert "facts" in message and "journal" in message, "the message says what to record"
    box.blocked("record", "Read", file_path=os.path.join(box.home, "repo", "sync.py"))
    box.free("Bash", command="devflow review-memory record --workspace ABC-1 --pr 7 --input x.json")
    box.free("Read", file_path=os.path.join(box.folder, "review.json"))
    r = box.gate("Bash", agent="agent-1", command="grep -c x app.log")
    assert r.returncode == 0, ("a subagent is never blocked by the limit", r.stderr)
    box.write_state(last_record=14)
    box.free("Bash", command="grep -c x app.log")


def test_a_journal_entry_the_lock_prevents_says_not_recorded(box):
    open(os.path.join(box.folder, "journal.jsonl.lock"), "w").close()
    assert box.journal() == "journal: not recorded"
    assert not os.path.exists(os.path.join(box.folder, "journal.jsonl"))


def main():
    tests =[(name, fn) for name, fn in globals().items() if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                fn(Box(tmp))
                print(f"ok   {name}")
            except Exception:
                failed += 1
                print(f"FAIL {name}")
                traceback.print_exc()
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
