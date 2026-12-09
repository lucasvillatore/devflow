#!/usr/bin/env python3
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import task_guard as guard

SHELLS = guard.SHELLS
AGENT_TOOLS = {"Agent", "Task"}
GUARDED = {"verdict": "scenario-judge", "challenge": "scenario-challenger"}
AGENTS = tuple(GUARDED.values())
VALUED = {"--workspace", "--input", "--issue-file", "--scenario", "--group"}
BRIEF = re.compile(r"brief: (\S.*)")


def subcommand(rest):
    skip = False
    for word in rest:
        if skip:
            skip = False
        elif word in VALUED:
            skip = True
        elif not word.startswith("-"):
            return word
    return None


def scenarios_call(found):
    if not found:
        return None
    name = os.path.basename(found[0].replace("\\", "/"))
    if name == "devflow":
        return subcommand(found[2:]) if len(found) > 1 and found[1] == "scenarios" else None
    if not guard.PYTHON.match(name):
        return None
    for index, word in enumerate(found[1:], 1):
        if word.startswith("-") and word != "-":
            continue
        script, rest = os.path.basename(word.replace("\\", "/")), found[index + 1:]
        if script == "scenarios.py":
            return subcommand(rest)
        if script == "devflow.py" and rest and rest[0] == "scenarios":
            return subcommand(rest[1:])
        return None
    return None


def guarded_commands(command, escapes=True):
    for segment in guard.segments(guard.shell_text(command), escapes):
        found, _ = guard.words(segment, escapes)
        found = guard.command_words(found)
        inner = guard.inner_command(found)
        if inner:
            yield from guarded_commands(inner, escapes)
            continue
        sub = scenarios_call(found)
        if sub in GUARDED:
            yield sub


def block(message):
    sys.stderr.write("Blocked: " + message + "\n")
    sys.exit(2)


def check_shell(payload, command):
    for sub in guarded_commands(command, payload.get("tool_name") != "PowerShell"):
        wanted = GUARDED[sub]
        if not payload.get("agent_id"):
            block(f"`devflow scenarios {sub}` is run only by the `{wanted}` subagent, which receives a brief from "
                  f"`devflow scenarios brief`; it is never run from the main session.")
        agent = payload.get("agent_type")
        if agent and not str(agent).endswith(wanted):
            block(f"`devflow scenarios {sub}` is run only by the `{wanted}` subagent, not by '{agent}'.")


def check_agent(tool_input):
    kind = str(tool_input.get("subagent_type") or "")
    if not kind.endswith(AGENTS):
        return
    prompt = str(tool_input.get("prompt") or "").strip()
    match = BRIEF.fullmatch(prompt)
    path = match.group(1) if match else ""
    folder = os.path.dirname(path)
    if (match and os.path.isabs(path) and os.path.isfile(path) and os.path.basename(folder) == "briefs"
            and os.path.basename(os.path.dirname(folder)) == "scenarios"):
        return
    block(f"the prompt of `{kind}` must be exactly `brief: <absolute path>` of a file in the workspace's "
          "scenarios/briefs/ folder, nothing else. Run `devflow scenarios brief` (--challenger --group <G>, or --judge "
          "<ID>) and pass the last line it prints, unchanged.")


def main():
    try:
        payload = json.load(sys.stdin)
        tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            return
    except (ValueError, AttributeError):
        return
    if tool in SHELLS and isinstance(tool_input.get("command"), str):
        check_shell(payload, tool_input["command"])
    elif tool in AGENT_TOOLS:
        check_agent(tool_input)


if __name__ == "__main__":
    main()
