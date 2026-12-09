#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "scenario_guard.py")


def run(payload, raw=None):
    data = raw if raw is not None else json.dumps(payload)
    return subprocess.run([sys.executable, GUARD], input=data, capture_output=True, text=True)


def shell(command, tool="Bash", **extra):
    return run({"tool_name": tool, "tool_input": {"command": command}, **extra})


def agent(subagent_type, prompt, tool="Agent"):
    return run({"tool_name": tool, "tool_input": {"subagent_type": subagent_type, "prompt": prompt, "description": "x"}})


with tempfile.TemporaryDirectory() as tmp:
    briefs = os.path.join(tmp, "issues", "ABC-1", "scenarios", "briefs")
    os.makedirs(briefs)
    brief = os.path.join(briefs, "judge-CN-01.md")
    open(brief, "w").write("brief")
    elsewhere = os.path.join(tmp, "notes.md")
    open(elsewhere, "w").write("x")
    nested = os.path.join(briefs, "deeper")
    os.makedirs(nested)
    open(os.path.join(nested, "b.md"), "w").write("x")

    verdict = "devflow scenarios verdict --workspace ABC-1 --scenario CN-01 --input -"
    challenge = "devflow scenarios challenge --workspace ABC-1 --input /tmp/c.json"
    for command in (verdict, challenge, "python3 /p/scripts/scenarios.py verdict --scenario CN-01 --input x",
                    "python3 /p/scripts/devflow.py scenarios challenge --input x", "bash -c '" + verdict + "'",
                    "cd /x && " + challenge, "~/.local/bin/devflow scenarios --workspace ABC-1 verdict",
                    "devflow scenarios verdict --workspace ABC-1 --scenario CN-01 --input - <<'EOF'\n{}\nEOF"):
        r = shell(command)
        assert r.returncode == 2 and "subagent" in r.stderr, (command, r.stderr)
        assert shell(command, tool="PowerShell").returncode == 2, command
        assert shell(command, agent_id="a1").returncode == 0, command
    assert shell(verdict, agent_id="a1", agent_type="scenario-judge").returncode == 0
    assert shell(verdict, agent_id="a1", agent_type="devflow:scenario-judge").returncode == 0
    assert shell(challenge, agent_id="a1", agent_type="devflow:scenario-challenger").returncode == 0
    r = shell(verdict, agent_id="a1", agent_type="scenario-challenger")
    assert r.returncode == 2 and "scenario-judge" in r.stderr, r.stderr
    assert shell(challenge, agent_id="a1", agent_type="scenario-judge").returncode == 2
    assert shell(challenge, agent_id="a1", agent_type="general-purpose").returncode == 2

    for command in ("devflow scenarios status --workspace ABC-1", "devflow scenarios brief --judge CN-01 --workspace ABC-1",
                    "devflow scenarios brief --challenger --group A", "devflow scenarios review --input r.json",
                    "devflow scenarios evidence --scenario CN-01 --input -", "devflow scenarios record --input -",
                    "python3 /p/scripts/tasks.py status --task verdict", "echo devflow scenarios verdict",
                    "grep -n 'scenarios verdict' references/scenarios.md", "devflow scenarios --workspace verdict status",
                    "devflow scenarios record --input - <<'EOF'\ndevflow scenarios verdict\nEOF", "ls", ""):
        assert shell(command).returncode == 0, command

    good = f"brief: {brief}"
    for kind in ("scenario-judge", "scenario-challenger", "devflow:scenario-judge", "devflow:scenario-challenger"):
        for tool in ("Agent", "Task"):
            assert agent(kind, good, tool).returncode == 0, (kind, tool)
            assert agent(kind, f"\n  {good}\n", tool).returncode == 0, "stripped"
    bad = [f"Judge this. {good}", f"{good}\nand also read the registry", "brief: scenarios/briefs/judge-CN-01.md",
           f"brief: {briefs}/missing.md", f"brief: {elsewhere}", f"brief: {nested}/b.md", f"brief: {briefs}", "",
           f"Brief: {brief}", f"brief:{brief}", "brief: "]
    for prompt in bad:
        for kind in ("scenario-judge", "devflow:scenario-challenger"):
            r = agent(kind, prompt)
            assert r.returncode == 2 and "devflow scenarios brief" in r.stderr, (prompt, kind, r.stderr)
    assert agent("scenario-judge", None).returncode == 2
    assert agent("general-purpose", "anything at all").returncode == 0
    assert agent("devflow:task-reviewer", "review it").returncode == 0
    assert agent("", "x").returncode == 0

    assert run(None, raw="not json").returncode == 0
    assert run(None, raw="").returncode == 0
    assert run(None, raw="[1, 2]").returncode == 0
    assert run({"tool_name": "Bash", "tool_input": "str"}).returncode == 0
    assert run({"tool_name": "Bash", "tool_input": {"command": 5}}).returncode == 0
    assert run({"tool_name": "Read", "tool_input": {"file_path": "/x"}}).returncode == 0
    assert run({"tool_name": "Agent"}).returncode == 0

print("ok: scenario_guard blocks verdict and challenge outside the judge and the challenger, and their Agent calls without an exact brief, and lets everything else through")
