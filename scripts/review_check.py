#!/usr/bin/env python3
"""devflow review check: the mechanical facts a Task review needs, from a diff range (agents/task-reviewer.md).

Usage:
  python3 review_check.py --repo <repo> --range <base>..<head> --out <facts.json>
                          [--test-command "<command with {classes} or {files}>" --reports "<glob of JUnit XML>"]
                          [--setup "<command>"]

Without --test-command it reads only the diff. With it, it also creates a temporary worktree at <head>, restores
every production file of the range to <base> (tests stay at <head>), runs the test files the range added or changed
and reads the JUnit XML reports: a new test that passes there tests nothing the range changed. When nothing runs
(a test does not compile against the old code), it runs each touched test file alone, every other test file of the
range that declares tests back at <base> and helpers kept at <head>; a file that still does not compile marks its
tests compile-error. The user's checkout
is never touched; the worktree is removed at the end. --setup runs in the worktree first (e.g. installing packages).
  {classes}  the touched test files' names without extension, comma-separated (Maven: -Dtest={classes})
  {files}    the touched test files' paths, space-separated (vitest run {files})

Writes <facts.json>:
  production, tests       files of the range, split by path (a test file is under a test folder or named *Test,
                          *Tests, *IT, *.test.*, *.spec.*)
  changed_assertions      hunks of test files that existed at <base> where a removed line holds an assertion keyword
                          (shortcut: an expected value kept in a constant outside the assertion line is missed; the
                          reviewer still reads the diff)
  removed_tests           test names removed from a test file and not added back (deleted or repurposed)
  changed_helpers         test files without tests (helpers, fixtures, builders) that changed, and how many test
                          files use them
  new_tests               test names in added lines, with "without_change": passes | fails | error | skipped |
                          compile-error | not-run
  run                     whether any new test ran, and each command with its exit code (output tail when it fails)
Prints a summary. Standard library only.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

TEST_PATH = re.compile(r"(^|/)(src/test|test|tests|__tests__)/|(Test|Tests|IT)\.\w+$|\.(test|spec)\.\w+$")
TEST_MARKER = re.compile(r"@(Test|ParameterizedTest|RepeatedTest)\b|\b(it|test|describe)(\.\w+)?\(")
ASSERTION = re.compile(r"\b(assert\w*|expect\w*|verify\w*|should\w*|isEqualTo|toBe\w*|toEqual|toHave\w*|toMatch\w*|toThrow\w*|toContain\w*)\b")
TEST_NAME = re.compile(r"@(?:Test|ParameterizedTest|RepeatedTest)\b[\s\S]{0,400}?\bvoid\s+(\w+)\s*\(|\b(?:it|test)(?:\.\w+)?\(\s*(['\"`])(.+?)\2")


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        sys.exit(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def is_test(path):
    return bool(TEST_PATH.search(path))


def stem(path):
    return os.path.basename(path).split(".")[0]


def test_names(text):
    """Names of the tests declared in a file's text (a Java method under a test annotation, or an it/test call)."""
    return {m.group(1) or m.group(3) for m in TEST_NAME.finditer(text)}


def in_lines(name, lines):
    return any(re.search(rf"\b{re.escape(name)}\b", line) for line in lines)


def changes(repo, base, head):
    """[(status, old path, new path)] of the range, renames detected."""
    out = []
    for line in git(repo, "diff", "--name-status", "-M", base, head).splitlines():
        parts = line.split("\t")
        status = parts[0][0]
        out.append((status, parts[1], parts[-1]))
    return out


def hunks(repo, base, head, path):
    """[(old start line, removed lines, added lines)] of one file."""
    out = []
    for line in git(repo, "diff", "-U0", base, head, "--", path).splitlines():
        if line.startswith("@@"):
            out.append((int(re.match(r"@@ -(\d+)", line).group(1)), [], []))
        elif out and line.startswith("-") and not line.startswith("---"):
            out[-1][1].append(line[1:].strip())
        elif out and line.startswith("+") and not line.startswith("+++"):
            out[-1][2].append(line[1:].strip())
    return out


def diff_facts(repo, base, head, files):
    facts = {"changed_assertions": [], "removed_tests": [], "changed_helpers": [], "added_names": {}}
    head_tests = [p for p in git(repo, "ls-tree", "-r", "--name-only", head).splitlines() if is_test(p)]
    for status, old, new in files:
        if not is_test(new):
            continue
        if status == "D":
            facts["removed_tests"] += [{"file": old, "name": n} for n in sorted(test_names(git(repo, "show", f"{base}:{old}")))]
            continue
        file_hunks = hunks(repo, base, head, new)
        added = [l for _, _, a in file_hunks for l in a]
        head_names = test_names(git(repo, "show", f"{head}:{new}"))
        facts["added_names"][new] = sorted(n for n in head_names if in_lines(n, added))
        if status == "A":
            continue
        base_text = git(repo, "show", f"{base}:{old}")
        facts["removed_tests"] += [{"file": new, "name": n} for n in sorted(test_names(base_text) - head_names)]
        facts["changed_assertions"] += [{"file": new, "line": start, "removed": r, "added": a}
                                        for start, r, a in file_hunks if any(ASSERTION.search(l) for l in r)]
        if not TEST_MARKER.search(base_text):
            word = re.compile(rf"\b{re.escape(stem(new))}\b")
            users = [p for p in head_tests if p != new and word.search(git(repo, "show", f"{head}:{p}"))]
            facts["changed_helpers"].append({"file": new, "used_by": len(users)})
    return facts


def restore_production(repo, worktree, base, files):
    for status, old, new in files:
        if is_test(new):
            continue
        if status in "AR":
            os.remove(os.path.join(worktree, new))
        if status in "MDR":
            target = os.path.join(worktree, old)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(subprocess.run(["git", "-C", repo, "show", f"{base}:{old}"], capture_output=True, check=True).stdout)


def read_reports(pattern):
    """{(test name, text that names its class, file and report)}: status."""
    results = {}
    for path in glob.glob(pattern, recursive=True):
        for case in ET.parse(path).getroot().iter("testcase"):
            status = "fails" if case.find("failure") is not None else "error" if case.find("error") is not None \
                else "skipped" if case.find("skipped") is not None else "passes"
            name = re.sub(r"(\(.*\)|\[.*\])$", "", case.get("name", "")).strip()
            results[(name, f"{case.get('classname', '')} {case.get('file', '')} {path}")] = status
    return results


def put(repo, worktree, ref, path):
    """Writes <path> as it is at <ref>, or removes it when <ref> does not have it."""
    target = os.path.join(worktree, path)
    content = subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True)
    if content.returncode:
        if os.path.exists(target):
            os.remove(target)
        return
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(content.stdout)


def run_once(worktree, command, chosen, reports):
    line = command.replace("{classes}", ",".join(sorted({stem(p) for p in chosen}))).replace("{files}", " ".join(chosen))
    for report in glob.glob(os.path.join(worktree, reports), recursive=True):
        os.remove(report)
    result = subprocess.run(line, shell=True, cwd=worktree, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return line, result, read_reports(os.path.join(worktree, reports))


def run_tests(repo, base, head, files, touched, command, reports, setup):
    """Runs the touched tests together; when nothing runs (a test does not compile against the old code), runs each
    touched file alone with every other test file of the range that declares tests back at <base> (helpers and
    fixtures stay at <head>, since the touched file may need them). Returns (runs, results, broken files)."""
    worktree = tempfile.mkdtemp(prefix="review-check-")
    os.rmdir(worktree)
    git(repo, "worktree", "add", "--detach", worktree, head)
    try:
        restore_production(repo, worktree, base, files)
        if setup:
            subprocess.run(setup, shell=True, cwd=worktree, check=True)
        line, result, results = run_once(worktree, command, touched, reports)
        runs = [{"command": line, "exit": result.returncode, "output": result.stdout + result.stderr}]
        broken = []
        if results or not result.returncode:
            return runs, results, broken
        with_tests = [p for s, old, new in files if is_test(new) and s != "D"
                      and TEST_MARKER.search(open(os.path.join(worktree, new), encoding="utf-8", errors="replace").read())
                      for p in {old, new}]
        for chosen in touched:
            for path in with_tests:
                put(repo, worktree, head if path == chosen else base, path)
            line, result, alone = run_once(worktree, command, [chosen], reports)
            runs.append({"command": line, "exit": result.returncode, "output": result.stdout + result.stderr})
            results.update(alone)
            if not alone and result.returncode:
                broken.append(chosen)
        return runs, results, broken
    finally:
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", worktree], capture_output=True)
        shutil.rmtree(worktree, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Mechanical facts of a Task review.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--range", required=True, help="<base>..<head>")
    parser.add_argument("--out", required=True)
    parser.add_argument("--test-command")
    parser.add_argument("--reports", help="glob of the JUnit XML reports, relative to the repository")
    parser.add_argument("--setup")
    args = parser.parse_args()
    if ".." not in args.range:
        sys.exit("--range must be <base>..<head>")
    if args.test_command and not args.reports:
        sys.exit("--test-command needs --reports")
    base, head = (git(args.repo, "rev-parse", ref).strip() for ref in args.range.split("..", 1))
    files = changes(args.repo, base, head)
    facts = diff_facts(args.repo, base, head, files)
    added_names = facts.pop("added_names")
    run, results, broken = {"verified": False}, {}, []
    if args.test_command:
        touched = [path for path, test_names in added_names.items() if test_names]
        runs, results, broken = run_tests(args.repo, base, head, files, touched, args.test_command, args.reports, args.setup)
        run = {"verified": bool(results) or not broken and not runs[-1]["exit"], "runs": [
            {"command": r["command"], "exit": r["exit"], **({"output_tail": r["output"].splitlines()[-40:]} if r["exit"] else {})}
            for r in runs]}
    new_tests = []
    for path, test_names in added_names.items():
        for name in test_names:
            found = [status for (case, where), status in results.items() if case == name and stem(path) in where]
            status = found[0] if found else "compile-error" if path in broken else "not-run"
            new_tests.append({"file": path, "name": name, "without_change": status})
    facts = {"range": f"{base}..{head}",
             "production": [new for _, _, new in files if not is_test(new)],
             "tests": [new for _, _, new in files if is_test(new)],
             **facts, "new_tests": new_tests, "run": run}
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(facts, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"{args.out}: {len(facts['production'])} production and {len(facts['tests'])} test files, "
          f"{len(facts['changed_assertions'])} changed assertion hunks, {len(facts['removed_tests'])} removed tests, "
          f"{len(facts['changed_helpers'])} changed helpers, {len(new_tests)} new tests")
    if not run["verified"]:
        print("not verified: new tests were not run without the change" + (f" (exit {run['runs'][-1]['exit']}, no reports)" if run.get("runs") else ""))
    for status in ("compile-error", "not-run"):
        count = sum(t["without_change"] == status for t in new_tests)
        if count and run.get("runs"):
            print(f"{count} new tests {status} without the change")
    for t in new_tests:
        if t["without_change"] == "passes":
            print(f"passes without the change: {t['file']} {t['name']}")


if __name__ == "__main__":
    main()
