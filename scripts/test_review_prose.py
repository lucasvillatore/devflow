#!/usr/bin/env python3
import os
import re
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import review_memory  # noqa: E402

SKILL = os.path.join(ROOT, "skills", "review-pr", "SKILL.md")
REFERENCE = os.path.join(ROOT, "references", "impact-review.md")
GUARD = os.path.join(HERE, "task_guard.py")
PAGE = os.path.join(ROOT, "templates", "review", "page.html")
SCRIPT = os.path.join(HERE, "review_memory.py")

REMOVED = ("check", "compare", "answer", "fact", "search", "reproduce", "point", "path", "before", "kinds", "split")
ONLY_COMMANDS = ("check", "compare", "answer", "fact", "search", "reproduce", "point")

SECOND_ROUND = ("The script has no command for the second round yet: the record keeps the points of the first round "
                "with their group and the commit reviewed.")
BEFORE_CLOSING = ("Before `close`, what stays with the reviewer: a sentence of a point that rests on a deduction says "
                  "\"can\", never \"will\"; each point really belongs to the list of rule 1; the links marked as the "
                  "ones the conclusion depends on are the right ones; a search that found nothing covered what its "
                  "coverage says.")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def commands():
    return ["open"] + list(review_memory.COMMANDS)


def test_every_command_appears_in_the_skill():
    text = read(SKILL)
    missing = [name for name in commands() if not re.search(rf"`[^`\n]*\b{name}\b[^`\n]*`", text)]
    assert not missing, f"commands of review_memory.py the skill does not name: {missing}"


def test_no_removed_command_in_the_prose():
    for path in (SKILL, REFERENCE):
        text = read(path)
        for name in REMOVED:
            assert not re.search(rf"review-memory\s+{name}\b", text), (path, name)
        for name in ONLY_COMMANDS:
            assert f"`{name}`" not in text, (path, name)


def test_the_guard_message_lists_the_commands_of_today():
    source = read(GUARD)
    lists = re.findall(r"devflow review-memory ([a-z_|-]+)", source)
    assert lists, "the guard message names the review commands"
    for found in lists:
        names = found.split("|")
        assert not set(names) & set(REMOVED), f"removed command in the guard message: {found}"
        assert set(names) <= set(commands()), f"unknown command in the guard message: {found}"


def test_skill_and_reference_say_the_same_about_the_second_round_and_closing():
    for path in (SKILL, REFERENCE):
        text = " ".join(read(path).split())
        assert SECOND_ROUND in text, (path, "second round")
        assert BEFORE_CLOSING in text, (path, "before closing")


def test_the_skill_exempts_subagents_only_from_the_call_limit():
    import inspect
    import review_watch
    exempting = [name for name, fn in inspect.getmembers(review_watch, inspect.isfunction)
                 if "agent_id" in inspect.getsource(fn) and name not in ("journal", "append", "fit")]
    assert exempting == ["checkpoint"], f"the gate treats subagents apart in more than the call limit: {exempting}"
    text = " ".join(read(SKILL).split())
    assert not re.search(r"[Ss]ubagents?\W+(?:\w+\W+){0,3}not (?:counted|blocked)", text), "the skill says subagents are not blocked"
    assert "do not count toward the call limit" in text and "apply to them too" in text


def test_both_files_give_the_same_rule_for_plain_words():
    rule = ("The page is read by the author and by whoever decides the merge, often without opening the code. Write for that "
            "reader: the title, what happens, if nothing is done, what we ask and `plain`")
    for path in (SKILL, REFERENCE):
        text = " ".join(read(path).split())
        assert rule in text, f"{path} lacks the rule for plain words"
        assert "the business effect first" in text and "no file name in a title" in text, path


def test_page_model_holds_only_what_the_script_uses():
    page = read(PAGE)
    assert page.count("<main>") == 1, "the script cuts the model at the first <main>: write it only once"
    head, _, body = page.partition("<main>")
    assert "{{" not in body, "the model describes a body the script does not build"
    script = read(SCRIPT)
    style = head.split("<style>")[1].split("</style>")[0]
    style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)
    classes = set(re.findall(r"\.([a-zA-Z][\w-]*)", style))
    unused = sorted(c for c in classes if not re.search(rf"[\"' ]{re.escape(c)}[\"' {{]", script))
    assert not unused, f"classes of the model the script never writes: {unused}"
    for name in ("answers", "unused"):
        assert name in classes, f"the page writes .{name} and the model has no style for it"


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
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
