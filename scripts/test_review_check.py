#!/usr/bin/env python3
"""Test of review_check.py on a temporary git repository with a fake test runner that writes JUnit XML.

Usage: python3 test_review_check.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "review_check.py")

RUNNER = '''import os, sys
production = open("src/main/A.java").read()
tests = [open(os.path.join(d, n)).read() for d, _, ns in os.walk("src/test") for n in ns]
if "NEW" not in production and any("NEEDS_NEW" in text for text in tests):
    sys.exit("compilation error")
os.makedirs("target/reports", exist_ok=True)
case_a = "" if "NEW" in production else "<failure message='old code'/>"
for name in sys.argv[1].split(","):
    open(f"target/reports/TEST-{name}.xml", "w").write(
        f"<testsuite><testcase classname='x.{name}' name='newCaseA()'>{case_a}</testcase>"
        f"<testcase classname='x.{name}' name='newCaseB()'/></testsuite>")
'''


def write(repo, path, text):
    os.makedirs(os.path.dirname(os.path.join(repo, path)), exist_ok=True)
    with open(os.path.join(repo, path), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def review(repo, out, *extra):
    result = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--range", "HEAD~1..HEAD", "--out", out, *extra],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout, json.load(open(out, encoding="utf-8"))


with tempfile.TemporaryDirectory() as tmp:
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    write(repo, "src/main/A.java", "class A { String v = \"OLD\"; }\n")
    write(repo, "src/test/Fixtures.java", "class Fixtures { static String name() { return \"Ana\"; } }\n")
    write(repo, "src/test/ATest.java", "class ATest {\n  @Test void oldCase() {\n    assertEquals(\"Ana\", Fixtures.name());\n  }\n  void oldHelper() {}\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    write(repo, "src/main/A.java", "class A { String v = \"NEW\"; }\n")
    write(repo, "src/main/B.java", "class B {}\n")
    write(repo, "src/test/BTest.java", "class BTest {\n  @Test void needsNew() { NEEDS_NEW; }\n}\n")
    write(repo, "src/test/Fixtures.java", "class Fixtures { static String name() { return \"Ana Silva\"; } }\n")
    write(repo, "src/test/ATest.java", "class ATest {\n  @Test void newCaseA() {\n    assertEquals(\"Ana Silva\", Fixtures.name());\n  }\n"
                                       "  @Test void newCaseB() {}\n  void movedHelper() {}\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "head")
    runner = os.path.join(tmp, "runner.py")
    write(tmp, "runner.py", RUNNER)
    out = os.path.join(tmp, "facts.json")

    printed, facts = review(repo, out)
    assert sorted(facts["production"]) == ["src/main/A.java", "src/main/B.java"], facts["production"]
    assert sorted(facts["tests"]) == ["src/test/ATest.java", "src/test/BTest.java", "src/test/Fixtures.java"], facts["tests"]
    assert [(a["file"], a["removed"]) for a in facts["changed_assertions"]] == [("src/test/ATest.java", ["@Test void oldCase() {", "assertEquals(\"Ana\", Fixtures.name());"])], facts["changed_assertions"]
    assert facts["removed_tests"] == [{"file": "src/test/ATest.java", "name": "oldCase"}], facts["removed_tests"]
    assert facts["changed_helpers"] == [{"file": "src/test/Fixtures.java", "used_by": 1}], facts["changed_helpers"]
    assert {t["without_change"] for t in facts["new_tests"]} == {"not-run"} and not facts["run"]["verified"], facts
    assert "not verified" in printed, printed

    printed, facts = review(repo, out, "--test-command", f'"{sys.executable}" "{runner}" {{classes}}', "--reports", "target/reports/*.xml")
    assert facts["run"]["verified"] and [r["exit"] for r in facts["run"]["runs"]] == [1, 0, 1], facts["run"]
    assert {t["name"]: t["without_change"] for t in facts["new_tests"]} == {"newCaseA": "fails", "newCaseB": "passes", "needsNew": "compile-error"}, facts["new_tests"]
    assert "1 new tests compile-error without the change" in printed, printed
    assert "passes without the change: src/test/ATest.java newCaseB" in printed, printed
    assert "NEW" in open(os.path.join(repo, "src/main/A.java")).read(), "the user's checkout changed"
    assert not git(repo, "status", "--porcelain"), "the user's checkout is dirty"
    assert len(git(repo, "worktree", "list").splitlines()) == 1, "the worktree was not removed"

    printed, facts = review(repo, out, "--test-command", f'"{sys.executable}" -c "import sys; sys.exit(3)"', "--reports", "target/reports/*.xml")
    assert not facts["run"]["verified"] and {r["exit"] for r in facts["run"]["runs"]} == {3}, facts["run"]
    assert {t["without_change"] for t in facts["new_tests"]} == {"compile-error"}, facts["new_tests"]
    assert "(exit 3, no reports)" in printed, printed

print("review_check: ok")
