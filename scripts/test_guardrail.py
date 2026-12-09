#!/usr/bin/env python3
"""Test of guardrail.py against a fake HOME: the hook template, filled in, blocks only added matches; register is idempotent, keeps foreign settings and backs them up.
Also tests task_guard.py: no shell command writes a Task file or a review folder's file outside the owner script's call.

Usage: python3 test_guardrail.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "templates", "guardrail", "hook.py")


def run(home, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, "guardrail.py"), *args],
                          env={**os.environ, "HOME": home, "USERPROFILE": home}, capture_output=True, text=True)


def edit(old, new):
    return {"tool_name": "Edit", "tool_input": {"file_path": "/x/a.ts", "old_string": old, "new_string": new}}


with tempfile.TemporaryDirectory() as home:
    hooks = os.path.join(home, ".claude", "hooks")
    os.makedirs(hooks)
    hook = os.path.join(hooks, "no-console.py")
    source = open(TEMPLATE).read().replace('r"<pattern>"', r'r"console\.log\("').replace("<rule, in the user's language, saying what to do instead>", "No console.log")
    open(hook, "w").write(source)
    cases = os.path.join(hooks, "no-console.cases.json")
    json.dump([
        {"name": "new console.log", "expect": "block", "payload": edit("a()", "a()\nconsole.log(1)")},
        {"name": "existing console.log", "expect": "allow", "payload": edit("console.log(1)", "console.log(1)\nb()")},
        {"name": "other file type", "expect": "allow", "payload": {"tool_name": "Write", "tool_input": {"file_path": "/x/a.md", "content": "console.log("}}},
    ], open(cases, "w"))
    r = run(home, "test", hook, cases)
    assert r.returncode == 0, r.stdout + r.stderr

    json.dump([{"name": "wrong", "expect": "allow", "payload": edit("", "console.log(2)")}], open(cases, "w"))
    assert run(home, "test", hook, cases).returncode == 1

    settings = os.path.join(home, ".claude", "settings.json")
    json.dump({"theme": "auto"}, open(settings, "w"))
    r = run(home, "register", hook, "--dry-run")
    assert r.returncode == 0 and "PreToolUse" in r.stdout and json.load(open(settings)) == {"theme": "auto"}
    r = run(home, "register", hook)
    assert r.returncode == 0, r.stderr
    data = json.load(open(settings))
    assert data["theme"] == "auto"
    assert data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == 'python3 "$HOME/.claude/hooks/no-console.py"'
    assert os.listdir(os.path.join(home, ".claude", "backups"))
    assert "already registered" in run(home, "register", hook).stdout
    assert len(json.load(open(settings))["hooks"]["PreToolUse"][0]["hooks"]) == 1

print("ok: template blocks added matches only, test detects failures, register is idempotent and keeps settings")

GUARD = os.path.join(HERE, "task_guard.py")

with tempfile.TemporaryDirectory() as home:
    vault = os.path.join(home, "vault")
    ws = os.path.join(vault, "issues", "ABC-1")
    for folder in ("tasks", "scripts", "review-pr-7", "review-pr-8", "scenarios/briefs", "scenarios/evidence/CN-01/r1"):
        os.makedirs(os.path.join(ws, folder))
    open(os.path.join(ws, "scenarios", "scenarios.json"), "w").write("{}")
    open(os.path.join(ws, "tasks", "2-x.md"), "w").write("---\n")
    open(os.path.join(ws, "review-pr-7", "review.json"), "w").write("{}")
    os.makedirs(os.path.join(home, ".config", "devflow"))
    json.dump({"vault": vault}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))
    env = {**os.environ, "HOME": home, "USERPROFILE": home}

    def guard(tool, cwd=ws, **tool_input):
        payload = json.dumps({"tool_name": tool, "tool_input": tool_input, "cwd": cwd})
        return subprocess.run([sys.executable, GUARD], input=payload, capture_output=True, text=True, env=env)

    def bash(command, cwd=ws):
        return guard("Bash", cwd=cwd, command=command).returncode

    blocked = [
        "devflow review-memory pending --workspace ABC-1 --pr 7; echo x > tasks/2-x.md",
        "devflow review-memory pending --workspace ABC-1 --pr 7 > review-pr-7/review.json",
        "devflow tasks status --workspace ABC-1 --task 2-x > tasks/2-x.md",
        "python3 /p/scripts/review_memory.py pending --workspace ABC-1 --pr 7 && rm tasks/2-x.md",
        "python3 /p/scripts/tasks.py status --task 2-x | tee tasks/2-x.md",
        'echo x > "tasks/2-x.md"', "cat a 2> tasks/2-x.md", "cat a &> tasks/2-x.md", "echo x>tasks/2-x.md",
        "cp /tmp/a.md tasks/2-x.md", "cp /tmp/a.md tasks/", "cp -t tasks /tmp/a.md", "X=1 env Y=2 cp /tmp/a tasks/2-x.md",
        "mv tasks/2-x.md /tmp/", "mv /tmp/a.md tasks/9-new.md", "rm -f tasks/2-x.md", "rm -rf tasks", "rm -rf review-pr-7",
        "sudo rm review-pr-7/review.json", "dd if=/dev/zero of=tasks/2-x.md count=0", "truncate -s 0 tasks/2-x.md",
        "python3 -c \"import os; os.remove('tasks/2-x.md')\"", "python -c \"open('tasks/2-x.md', 'w').write('x')\"",
        "python3 -c \"open('review-pr-7/review.json', 'w')\"", "echo x > review-pr-7/notes.md",
        f"cd {ws}/tasks && truncate --size=0 2-x.md",
        "bash -c 'echo x > tasks/2-x.md'", 'sh -c "cat a > review-pr-7/review.json"', 'bash -lc "echo x >> tasks/2-x.md"',
        'eval "echo x > tasks/2-x.md"', "zsh -c 'cd tasks && rm 2-x.md'", "dash -c \"bash -c 'rm tasks/2-x.md'\"",
        "python3 -c \"open('tasks/2-x.md','w')#/tasks.py\"",
        "python3 -c \"import os; os.remove('tasks/2-x.md') #/review_memory.py\"",
        "python3 -c \"import shutil; shutil.rmtree('tasks')\"", "python3 -c \"import os; os.rename('tasks', '/tmp/t')\"",
        "python3 -c \"import shutil; shutil.rmtree('review-pr-7')\"", "echo x >| tasks/2-x.md",
        "python3 -Sc \"open('tasks/2-x.md','w')\"", "cp -rt tasks /tmp/2-x.md", "sudo -u me rm tasks/2-x.md",
        "nice -n 5 rm tasks/2-x.md", "timeout 5 rm tasks/2-x.md", "timeout -s KILL 5 rm tasks/2-x.md",
    ]
    passed = [command for command in blocked if bash(command) != 2]
    assert not passed, "should be blocked: " + " | ".join(passed)
    allowed = [
        "devflow review-memory record --workspace ABC-1 --pr 7 --input - <<'EOF'\n"
        '{"text": "a > b.md", "x": "echo > tasks/2-x.md; rm tasks/2-x.md"}\nEOF',
        "devflow review-memory pending --workspace ABC-1 --pr 7 | head -20; echo done",
        "python3 /p/scripts/devflow.py review-memory pending --workspace ABC-1 --pr 7",
        "python3 /p/scripts/tasks.py status --workspace ABC-1 --task 2-x --status code-review",
        "cat tasks/2-x.md 2>/dev/null; grep x tasks/2-x.md 2>&1 | head", "cp tasks/2-x.md /tmp/copy.md",
        'echo "a; b > tasks/2-x.md"', "rm /tmp/scratch.json", "rm scripts/in.json",
        "python3 -c \"print(open('tasks/2-x.md').read())\"",
        "python3 -c \"import json; print(json.load(open('review-pr-7/review.json'))['round'])\"",
        "echo x > review-pr-8/notes.md", "rm -rf review-pr-8", "truncate -s 0 scripts/in.json",
        "python3 -c \"import sys; sys.stdout.write(open('tasks/2-x.md').read())\"", "bash -c 'cat tasks/2-x.md | head'",
        "python3 -c \"import shutil; shutil.rmtree('review-pr-8')\"", "sudo -u me cat tasks/2-x.md",
        "bash -c 'devflow tasks status --workspace ABC-1 --task 2-x --status code-review'", "echo a | cat > /tmp/x",
    ]
    stopped = [command for command in allowed if bash(command) != 0]
    assert not stopped, "should pass: " + " | ".join(stopped)
    r = guard("Bash", command="devflow review-memory pending --workspace ABC-1 --pr 7; echo x > tasks/2-x.md")
    assert "devflow tasks" in r.stderr, r.stderr
    assert guard("Write", file_path=os.path.join(ws, "review-pr-8", "review.json")).returncode == 0, "no review.json yet"
    assert guard("Edit", file_path=os.path.join(ws, "review-pr-8", "review.html")).returncode == 0
    assert guard("Write", file_path=os.path.join(ws, "review-pr-7", "review.json")).returncode == 2
    assert guard("Write", file_path=os.path.join(ws, "review-pr-7", "review.html")).returncode == 2

    scenarios = os.path.join(ws, "scenarios")
    for name in ("scenarios.json", "scenarios.md", "report.md", "briefs/judge-CN-01.md", "scenarios.html"):
        for tool in ("Write", "Edit", "MultiEdit"):
            assert guard(tool, file_path=os.path.join(scenarios, name)).returncode == 2, (tool, name)
    r = guard("Write", file_path=os.path.join(scenarios, "scenarios.json"))
    assert "devflow scenarios" in r.stderr and "ABC-1/scenarios/scenarios.json" in r.stderr, r.stderr
    for name in ("evidence/CN-01/r1/01-screen.png", "evidence/CN-01/r1/notes.md"):
        assert guard("Write", file_path=os.path.join(scenarios, name)).returncode == 0, name
    assert guard("Read", file_path=os.path.join(scenarios, "scenarios.json")).returncode == 0
    assert guard("Write", file_path=os.path.join(vault, "issues", "ABC-2", "scenarios", "scenarios.json")).returncode == 2
    assert guard("Write", file_path=os.path.join(home, "other", "scenarios", "scenarios.json")).returncode == 0
    blocked = [
        "echo x > scenarios/scenarios.json", "cat a >> scenarios/briefs/judge-CN-01.md", "rm scenarios/report.md",
        "rm -rf scenarios", "mv /tmp/a.json scenarios/scenarios.json", "cp /tmp/a.md scenarios/", "sed -i s/a/b/ scenarios/scenarios.md",
        "echo x | tee scenarios/report.md", "echo x > $W/scenarios/scenarios.json",
        "devflow scenarios report --workspace ABC-1 > scenarios/scenarios.json",
        "python3 -c \"open('scenarios/scenarios.json', 'w').write('x')\"", f"cd {scenarios} && echo x > scenarios.html",
    ]
    passed = [command for command in blocked if bash(command) != 2]
    assert not passed, "should be blocked: " + " | ".join(passed)
    allowed = [
        "echo x > scenarios/evidence/CN-01/r1/notes.txt", "cp /tmp/a.png scenarios/evidence/CN-01/r1/01-screen.png",
        "rm scenarios/evidence/CN-01/r1/notes.txt", "mkdir -p scenarios/evidence/CN-02/r1",
        "devflow scenarios record --workspace ABC-1 --input - <<'EOF'\n{\"x\": \"> scenarios/scenarios.json\"}\nEOF",
        "python3 /p/scripts/scenarios.py next --workspace ABC-1", "python3 /p/scripts/devflow.py scenarios status --workspace ABC-1",
        "cat scenarios/scenarios.json | head", "grep x scenarios/scenarios.md", "cp scenarios/scenarios.md /tmp/copy.md",
        "echo x > src/scenarios.py", "echo x > scripts/scenarios/helper.py",
    ]
    stopped = [command for command in allowed if bash(command) != 0]
    assert not stopped, "should pass: " + " | ".join(stopped)

print("ok: task_guard lets through only the owner script's own call, and blocks cp, mv, rm, dd, truncate and python -c on Task, review and scenarios files (evidence stays writable)")
