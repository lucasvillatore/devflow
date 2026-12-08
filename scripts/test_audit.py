#!/usr/bin/env python3
"""Test of audit.py on synthetic sessions, agents and a workspace in a temporary folder.

Usage: python3 test_audit.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import audit

USED = {"input_tokens": 1, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 100, "output_tokens": 5}
counter = [0]


def uid():
    counter[0] += 1
    return f"u{counter[0]}"


def assistant(rid, *tools, stamp="2026-01-02T10:00:00Z"):
    content = [{"type": "tool_use", "id": tid, "name": name, "input": data} for tid, name, data in tools]
    return {"type": "assistant", "uuid": uid(), "timestamp": stamp, "requestId": rid,
            "message": {"role": "assistant", "content": content, "usage": USED}}


def human(text):
    return {"type": "user", "uuid": uid(), "timestamp": "2026-01-02T10:00:00Z", "turnOrigin": "human",
            "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}


def result(tid, text, decision=None, tool_result=None):
    line = {"type": "user", "uuid": uid(), "timestamp": "2026-01-02T10:00:00Z",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}
    if decision:
        line["permissionDecision"] = decision
        line["toolUseResult"] = tool_result or text
    return line


def write_jsonl(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("".join(json.dumps(line) + "\n" for line in lines))


def check_shell_rules():
    assert audit.task_write("cd /x/ws/tasks && cat > 20-new.md <<'EOF'\n---\ntype: Task\nEOF") == "20-new.md"
    assert audit.task_write("cat >> tasks/3-a.md <<'EOF'\n- note\nEOF") == "tasks/3-a.md"
    assert audit.task_write("sed -i 's/a/b/' C:\\ws\\tasks\\4-b.md") == "C:/ws/tasks/4-b.md"
    assert audit.task_write("echo x | tee tasks/5-c.md") == "tasks/5-c.md"
    assert audit.task_write("cat tasks/1-plan.md 2>/dev/null; head -40 tasks/2-x.md") is None, "reads do not count"
    assert audit.task_write("cat C:\\Temp\\tasks\\b1.output > /tmp/out.txt") is None
    assert audit.task_write("python3 scripts/tasks.py status --task 3-a > tasks/log.md") == "tasks/log.md", "redirected"
    assert audit.task_write("python3 scripts/tasks.py status --task 3-a > out.txt") is None
    assert audit.task_write("python - <<'EOF'\nopen('tasks/1-a.md','w') > 1\nEOF") is None, "heredoc body is data"
    assert audit.shape("cd ~/x && git status --short && sed -n '1,40p' a/b.md") == "git status --short && sed -n <arg>"
    assert audit.shape("python3 $P/scripts/tasks.py status --workspace W --task 3-a") == \
        "python3 tasks.py status --workspace <arg> --task <arg>"
    assert audit.shape("python - <<'EOF'\nimport os; print(1)\nEOF") == "python - <<EOF"
    found = audit.repeated([("s1", ["a", "b", "a", "b", "c"]), ("s2", ["a", "b", "x"])], 3, 3, 10)
    assert found == [{"sequence": ["a", "b"], "count": 3, "sessions": 2}], found
    steps, reads = "git add <arg> && git commit -m <arg>", "sed -n <arg> && cat <arg>"
    found = audit.repeated([("s1", [steps, "x", steps, reads, reads, reads]), ("s2", [steps, reads, reads])], 3, 2, 10)
    assert found == [{"sequence": [steps], "count": 3, "sessions": 2}], "one command of several steps; reads dropped"
    assert audit.jumps_of("- 2026-01-02 10:00 done → in-development\n- x testing → done") == ["done → in-development"]


def main():
    check_shell_rules()
    with tempfile.TemporaryDirectory() as root:
        projects = os.path.join(root, "projects")
        tool_id = "toolu_agent1"
        shared = assistant("req-1")
        write_jsonl(os.path.join(projects, "s1.jsonl"), [
            shared, human("hello"),
            human("<command-message>devflow:plan-issue</command-message>\n<command-name>/devflow:plan-issue</command-name>"),
            assistant("req-2", ("b1", "Bash", {"command": "git status"}),
                      ("t1", "Read", {"file_path": "/home/x/.claude/plugins/cache/devflow/devflow/abcdef012345/r.md"})),
            result("t1", "x" * 3000),
            assistant("req-2", (tool_id, "Agent", {"prompt": "Implement tasks/2-rules. Read the Task first."}),
                      ("toolu_agent2", "Agent", {"prompt": "Review tasks/2-rules and tasks/1-planning."})),
            human("not that"),
            {"type": "user", "uuid": uid(), "message": {"role": "user", "content": "[Request interrupted by user]"}},
            assistant("req-3", ("w1", "Write", {"file_path": "a.py"})),
            result("w1", "blocked", {"decision": "reject", "source": "hook"},
                   "Error: PreToolUse:Write hook error: No comments in code."),
            assistant("req-4", ("e1", "Edit", {})),
            result("e1", "The user doesn't want to proceed with this tool use."),
            assistant("req-5", ("b2", "Bash", {"command": "cd /v/ws/tasks && cat >> 2-rules.md <<'EOF'\nnote\nEOF"})),
            assistant("req-0-old", stamp="2025-12-31T10:00:00Z"),
        ])
        write_jsonl(os.path.join(projects, "s2.jsonl"), [shared, human("fork starts")])
        agent_file = os.path.join(projects, "s1", "subagents", "agent-a1.jsonl")
        write_jsonl(agent_file, [assistant("req-a1"), assistant("req-a1"), assistant("req-a2")])
        with open(agent_file[:-6] + ".meta.json", "w") as handle:
            json.dump({"agentType": "developer", "toolUseId": tool_id}, handle)
        reviewer_file = os.path.join(projects, "s1", "subagents", "agent-a2.jsonl")
        write_jsonl(reviewer_file, [assistant("req-b1")])
        with open(reviewer_file[:-6] + ".meta.json", "w") as handle:
            json.dump({"agentType": "general-purpose", "toolUseId": "toolu_agent2"}, handle)
        workspace = os.path.join(root, "ws")
        os.makedirs(os.path.join(workspace, "tasks"))
        for name, status, history in [("1-planning", "in-development", "- 2026-01-02 09:00 done → in-development"),
                                      ("2-rules", "code-review", "- 2026-01-02 10:00 ready-for-development → code-review")]:
            with open(os.path.join(workspace, "tasks", name + ".md"), "w", encoding="utf-8") as handle:
                handle.write(f"---\ntype: Task\ntitle: {name}\nstatus: {status}\n---\n\n# History\n\n{history}\n")
        out = os.path.join(root, "out")
        env = {**os.environ, "HOME": root, "USERPROFILE": root}
        run = subprocess.run([sys.executable, os.path.join(HERE, "audit.py"), "--projects", projects, "--out", out,
                              "--since", "2026-01-01", "--workspace", workspace, "--big-output-kb", "2",
                              "--min-repeats", "1"], capture_output=True, text=True, env=env)
        assert run.returncode == 0, run.stderr
        report = json.load(open(os.path.join(out, "audit.json"), encoding="utf-8"))
        totals = report["totals"]
        assert totals["main"]["requests"] == 5, "one per requestId, fork copy and old line skipped"
        assert totals["main"]["usage"]["cache_read_input_tokens"] == 500
        assert totals["agents"]["requests"] == 3
        assert report["orchestration"]["output_tokens"] == 25 / 40
        plan = report["skills"]["devflow:plan-issue"]
        none = report["skills"]["(none)"]
        assert (none["requests"], none["human_turns"]) == (1, 2), none
        assert plan["runs"] == 1 and plan["requests"] == 4, plan
        assert (plan["human_turns"], plan["interruptions"], plan["refusals"], plan["hook_blocks"]) == (1, 1, 1, 1)
        assert plan["agents"] == {"developer": 1, "general-purpose": 1} and plan["agent_requests"] == 3
        assert report["skill_runs"] == [{"skill": "devflow:plan-issue", "session": "s1", "start": "2026-01-02T10:00:00Z",
                                         "plugin": "abcdef012345"}], report["skill_runs"]
        assert plan["plugin_versions"] == ["abcdef012345"]
        assert report["agents"]["developer"]["usage"]["output_tokens"] == 10
        assert report["hook_blocks"] == [{"tool": "Write", "message": "No comments in code.", "main": 1, "agents": 0,
                                          "parts": {"devflow:plan-issue": 1}}], report["hook_blocks"]
        assert [b["tool"] for b in report["big_outputs"]] == ["Read"]
        assert [c["target"] for c in report["candidates"]["hook"]] == ["2-rules.md"]
        tasks = {r["task"]: r for r in report["tasks"]}
        assert tasks["2-rules"]["agents"] == {"developer": 1, "general-purpose": 1} and tasks["2-rules"]["missing_reviewer"]
        assert tasks["2-rules"]["usage"]["output_tokens"] == 10 + 2 and tasks["2-rules"]["shared_agents"] == 1
        assert tasks["2-rules"]["jumps"] == ["ready-for-development → code-review"]
        assert tasks["1-planning"]["agents"] == {"general-purpose": 1} and not tasks["1-planning"]["jumps"], "Planning reopens"
        page = open(os.path.join(out, "audit.md"), encoding="utf-8").read()
        assert "# devflow audit" in page and "| devflow:plan-issue | 1 | 7 |" in page, page
        assert "x" * 100 not in json.dumps(report), "tool output is never copied"
    print("audit: ok")


if __name__ == "__main__":
    main()
