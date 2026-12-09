#!/usr/bin/env python3
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scenarios as S

SCRIPT = os.path.join(HERE, "scenarios.py")
FAKE = "import sys\nprint(open(sys.argv[1]).read().strip())\n"


def main():
    with tempfile.TemporaryDirectory() as base:
        base = os.path.realpath(base)
        home = os.path.join(base, "home")
        os.makedirs(os.path.join(home, ".config", "devflow"))
        config = os.path.join(home, ".config", "devflow", "config.json")
        json.dump({"vault": os.path.join(base, "vault"), "language": "en"}, open(config, "w"))
        env = {**os.environ, "HOME": home, "USERPROFILE": home}
        ws = os.path.join(base, "ws")
        folder = os.path.join(ws, "scenarios")
        fake = os.path.join(base, "fakedb.py")
        state = os.path.join(base, "state.txt")
        open(fake, "w").write(FAKE)
        open(state, "w").write("count=1\n")
        select = f'{sys.executable} {fake} {state} -e "SELECT count FROM t LIMIT 5"'

        def run(*args, data=None, ok=True):
            r = subprocess.run([sys.executable, SCRIPT, *args, "--workspace", ws], input=json.dumps(data) if data is not None else None,
                               capture_output=True, text=True, env=env, timeout=120)
            assert (r.returncode == 0) == ok, (args, r.returncode, r.stdout, r.stderr)
            return r

        def reg():
            return json.load(open(os.path.join(folder, "scenarios.json")))

        def sc_of(rg, sid):
            return next(s for s in rg["scenarios"] if s["id"] == sid)

        def status_of(sid):
            rg = reg()
            return S.status(rg, sc_of(rg, sid))

        def write(path, text):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w", encoding="utf-8").write(text)

        write(os.path.join(ws, "index.md"), "---\ntype: Issue\ntitle: Demo\n---\n\n# Context\n\nThe cart must show the total.\n")
        write(os.path.join(ws, "tasks", "1-planning.md"),
              "---\ntype: Task\ntitle: Planning\n---\n\n# Decisions\n\n## 2026-01-01: Total in cents\n\nStore cents.\n")
        write(os.path.join(ws, "tasks", "2-cart.md"),
              "---\ntype: Task\ntitle: Cart\n---\n\n# Acceptance criteria\n\n- [ ] The total is shown\n- [x] Empty cart shows zero\n\n"
              "# Decisions\n\n## 2026-01-02: Round up\n\nRound up.\n")
        write(os.path.join(ws, "review-pr-9", "review.md"), "---\ntype: Review\ntitle: r\n---\n\n# Summary\n")
        json.dump({"points": [{"id": 1, "title": "Rounding can lose a cent"}]}, open(os.path.join(ws, "review-pr-9", "review.json"), "w"))
        write(os.path.join(ws, "pack.md"), "---\ntype: InvariantsPack\ntitle: p\n---\n\n- A cart never has a negative total\n")
        issue = os.path.join(base, "issue.json")
        json.dump({"key": "ABC-1", "title": "Cart total", "description": "The total is shown.\n\n- Coupon lowers it\n- Coupon never goes below zero",
                   "comments": [{"author": "ana", "body": "Keep the old layout."}], "links": []}, open(issue, "w"))

        r = run("open", "--issue-file", issue)
        rg = reg()
        sources = {i["source"] for i in rg["items"]}
        assert {"jira:title", "jira:description", "jira:comment:1", "issue", "planning", "task:2-cart.md:criterion:1",
                "task:2-cart.md:criterion:2", "task:2-cart.md:decision:1", "review:review-pr-9:1"} <= sources, sources
        assert any(s.startswith("invariants:") for s in sources), sources
        assert os.path.exists(os.path.join(folder, "scenarios.md")) and S.find(ws) == os.path.join(folder, "scenarios.json")
        assert open(os.path.join(folder, "scenarios.md")).read().startswith("---\ntype: Scenarios\n")
        assert "open:" in r.stdout
        again = run("open", "--issue-file", issue)
        assert "0 new, 0 changed, 0 removed" in again.stdout, again.stdout
        run("pending", ok=False)
        run("classify", "--input", "-", data=[{"item": "i9999", "class": "testable"}], ok=False)
        run("classify", "--input", "-", data=[{"item": "i1", "class": "context"}], ok=False)

        ids = {i["source"] + ":" + str(n): i["id"] for n, i in enumerate(reg()["items"])}
        items = reg()["items"]
        desc = [i for i in items if i["source"] == "jira:description"]
        assert len(desc) == 3, desc
        classes = []
        for i in items:
            if i["id"] == desc[0]["id"]:
                classes.append({"item": i["id"], "class": "testable", "split": ["The total is shown on the cart", "The total is shown on the checkout"]})
            elif i["source"] == "jira:comment:1":
                classes.append({"item": i["id"], "class": "rule"})
            elif i["source"] in ("planning", "issue") or i["source"].startswith(("invariants", "review")):
                classes.append({"item": i["id"], "class": "context", "reason": "background"})
            else:
                classes.append({"item": i["id"], "class": "testable"})
        run("classify", "--input", "-", data=classes)
        rg = reg()
        children = [i for i in rg["items"] if i.get("split_from") == desc[0]["id"]]
        assert len(children) == 2 and all(c["class"] == "testable" for c in children)
        assert next(i for i in rg["items"] if i["id"] == desc[0]["id"])["state"] == "split"
        assert len(rg["rules"]) == 1 and rg["rules"][0]["origin"] == "item"
        pend = run("pending", ok=False).stdout
        assert "cover item" in pend and "classify item" not in pend, pend

        testable = [i["id"] for i in rg["items"] if i["class"] == "testable"]
        by_src = {i["source"]: i["id"] for i in rg["items"] if i["state"] != "split"}
        c1, c2 = children[0]["id"], children[1]["id"]
        crit1, crit2 = by_src["task:2-cart.md:criterion:1"], by_src["task:2-cart.md:criterion:2"]

        def purpose_of(*ids, goal="Ensure the total is right"):
            return {"goal": goal, "validates": [{"text": f"point of {i}", "expected": [i]} for i in ids]}

        def scenario(sid, item, group="A", **over):
            base_sc = {"id": sid, "group": group, "title": f"Scenario {sid}", "kind": "happy", "items": [item],
                       "purpose": purpose_of("e1"),
                       "precondition": {"text": "logged in", "queries": ["q1"]}, "steps": ["open the cart"],
                       "expected": [{"id": "e1", "text": "total is shown", "evidence": ["screen", "db"]}],
                       "queries": [{"id": "q1", "tool": "db", "command": select, "wait": {"seconds": 0, "retries": 0}}]}
            base_sc.update(over)
            return base_sc

        tools = [{"id": "db", "kind": "db", "command": "dbq p staging mysql", "probe": f"{sys.executable} {fake} {state}"},
                 {"id": "screen", "kind": "screen", "command": "claude in chrome"},
                 {"id": "bad", "kind": "db", "command": "dbq p staging broken", "probe": "exit 3"}]

        def bad_record(expect, **change):
            sc = scenario("CN-99", c1, **change)
            data = {"scenarios": [sc], "tools": tools}
            r = run("record", "--input", "-", data=data, ok=False)
            assert expect in r.stderr, (expect, r.stderr)
            assert "CN-99" not in json.dumps(reg()["scenarios"]), "a refused command wrote"

        bad_record("not testable", items=[by_src["issue"]])
        bad_record("not testable", items=[by_src["jira:comment:1"]])
        bad_record("no items", items=[])
        bad_record("unknown item", items=["i9999"])
        bad_record("no steps", steps=[])
        bad_record("no expected", expected=[])
        bad_record("no evidence kinds", expected=[{"id": "e1", "text": "x", "evidence": []}])
        bad_record("unknown dependency", depends_on=["CN-77"])
        bad_record("unknown query", precondition={"text": "", "queries": ["q9"]})
        bad_record("not read-only", queries=[{"id": "q1", "tool": "db", "command": f"{fake} {state} -e \"DELETE FROM t\""}])
        bad_record("needs a LIMIT", queries=[{"id": "q1", "tool": "db", "command": f"{fake} {state} -e \"SELECT 1\""}])
        bad_record("not read-only", queries=[{"id": "q1", "tool": "db", "command": "dbq p e mongo --eval 'db.x.deleteMany({})'"}])
        two_expected = [{"id": "e1", "text": "x", "evidence": ["screen"]}, {"id": "e2", "text": "y", "evidence": ["screen"]}]
        bad_record("purpose is required", purpose=None)
        bad_record("the goal is required", purpose={"goal": "  ", "validates": [{"text": "t", "expected": ["e1"]}]})
        bad_record("validates needs at least one point", purpose={"goal": "g", "validates": []})
        bad_record("point 1 has no text", purpose={"goal": "g", "validates": [{"text": "", "expected": ["e1"]}]})
        bad_record("point 1 cites no expected results", purpose={"goal": "g", "validates": [{"text": "t", "expected": []}]})
        bad_record("cites unknown expected e9", purpose={"goal": "g", "validates": [{"text": "t", "expected": ["e1", "e9"]}]})
        bad_record("expected e2 is not cited by any point", expected=two_expected, purpose=purpose_of("e1"))
        bad_record("purpose must be", purpose="because")
        bad_record("unknown tool", queries=[{"id": "q1", "tool": "zzz", "command": select}])
        bad_record("evidence log: no tool", expected=[{"id": "e1", "text": "x", "evidence": ["log", "db"]}])
        r = run("record", "--input", "-", data={"scenarios": [scenario("CN-98", c1, depends_on=["CN-97"]), scenario("CN-97", c2, depends_on=["CN-98"])],
                                                 "tools": tools}, ok=False)
        assert "cycle" in r.stderr
        r = run("record", "--input", "-", data={"scenarios": [scenario("CN-99", c1, items=[])], "tools": tools}, ok=False)
        multi = run("record", "--input", "-", data={"scenarios": [scenario("CN-98", "i9999", steps=[])], "tools": tools}, ok=False)
        assert multi.stderr.count("\n  - ") >= 2, multi.stderr

        good = {"tools": tools, "rules": [{"text": "Behavior equal to the legacy one is not a defect"}],
                "scenarios": [scenario("CN-01", c1), scenario("CN-02", c2, depends_on=["CN-01"]),
                              scenario("CN-03", crit1, group="B", queries=[{"id": "q1", "tool": "bad", "command": select}]),
                              scenario("CN-04", crit2, group="B", effect=True),
                              scenario("CN-05", by_src["jira:title"], group="B", kind="observe",
                                       expected=[{"id": "e1", "text": "what happens", "evidence": ["screen"]}], queries=[], precondition={"text": "", "queries": []})],
                "untestable": [{"items": [by_src["task:2-cart.md:decision:1"]], "reason": "internal"}]}
        run("record", "--input", "-", data=good)
        rg = reg()
        assert [s["id"] for s in rg["scenarios"]] == ["CN-01", "CN-02", "CN-03", "CN-04", "CN-05"]
        assert all(status_of(s["id"]) == "draft" for s in rg["scenarios"])
        assert sc_of(rg, "CN-01")["purpose"] == purpose_of("e1")
        shown_page = open(os.path.join(folder, "scenarios.md")).read()
        assert ("## CN-01 Scenario CN-01\n\n**Goal**: Ensure the total is right\n\n**Validates**\n\n- point of e1 (e1)\n\n- Status:"
                in shown_page), shown_page
        run("review", "--input", "-", data={"approve": {"ids": ["CN-01"]}}, ok=False)
        assert "still draft" in run("review", "--input", "-", data={"approve": {"ids": ["CN-01"]}}, ok=False).stderr

        data = json.load(open(issue))
        data["comments"].append({"author": "bob", "body": "Also check the mobile layout."})
        json.dump(data, open(issue, "w"))
        run("open", "--issue-file", issue)
        loose = run("brief", "--challenger", "--group", "A", ok=False)
        assert "classify item" in loose.stderr and "mobile layout" in loose.stderr
        new_item = next(i["id"] for i in reg()["items"] if i["source"] == "jira:comment:2")
        run("classify", "--input", "-", data=[{"item": new_item, "class": "out-of-scope", "reason": "not in this Issue"}])
        brief = run("brief", "--challenger", "--group", "A").stdout.strip().splitlines()[-1]
        assert "(unclassified)" not in open(brief[7:]).read() and "(testable)" in open(brief[7:]).read()
        assert "Goal: Ensure the total is right\nValidates:\n- point of e1 (e1)" in open(brief[7:]).read()
        assert brief.startswith("brief: /") and os.path.isfile(brief[7:]) and os.path.dirname(brief[7:]) == os.path.join(folder, "briefs")
        run("brief", "--challenger", "--group", "A", "--judge", "CN-01", ok=False)

        run("challenge", "--input", "-", data={"verdicts": []}, ok=False)
        run("challenge", "--input", "-", data=[{"scenario": "CN-01", "verdict": "keep"}], ok=False)
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "rewrite", "basis": "x"}]}, ok=False)
        r = run("challenge", "--input", "-", data={"verdicts": [
            {"scenario": "CN-01", "verdict": "rewrite", "origin": "fact", "basis": "code shows the total is on the page",
             "replace": {"title": "Total on the cart"}},
            {"scenario": "CN-02", "verdict": "question", "origin": "new-question", "basis": "b", "question": "Which currency?"}],
            "gaps": [{"items": [by_src["issue"]], "text": "empty cart refusal"}]})
        rg = reg()
        assert sc_of(rg, "CN-01")["title"] == "Total on the cart" and sc_of(rg, "CN-01")["challenge"][0]["applied"]
        assert status_of("CN-01") == "to-review" and status_of("CN-02") == "draft"
        assert "challenge group A" not in run("pending", ok=False).stdout.split("\n")
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "rewrite", "origin": "fact", "basis": "b",
                                                              "replace": {"items": [by_src["issue"]]}}]}, ok=False)
        assert sc_of(reg(), "CN-01")["items"] == [c1]
        run("record", "--input", "-", data={"scenarios": [scenario("CN-01", c1, title="Written again by the author")]})
        assert status_of("CN-01") == "draft"
        run("record", "--input", "-", data={"scenarios": [scenario("CN-01", c1, title="Total on the cart")]})
        assert rg["questions"][0]["answer"] is None and rg["passes"] == {"A": 1}
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "keep"}]})
        assert status_of("CN-01") == "to-review"
        run("review", "--input", "-", data={"approve": {"ids": ["CN-02"]}}, ok=False)
        run("review", "--input", "-", data={"answers": [{"question": "k1", "answer": "BRL"}]})
        assert status_of("CN-02") == "to-review"
        run("record", "--input", "-", data={"scenarios": [scenario("CN-01", c1, title="Total on the cart")]})

        for g, rewrite in (("B", None),):
            run("challenge", "--input", "-", data={"verdicts": [
                {"scenario": "CN-03", "verdict": "keep"}, {"scenario": "CN-04", "verdict": "keep"},
                {"scenario": "CN-05", "verdict": "discard", "origin": "decided", "basis": "decided in planning"}]})
        rg = reg()
        assert "CN-05" not in [s["id"] for s in rg["scenarios"]] and rg["discarded"][0]["scenario"] == "CN-05"
        assert "gap g1" in run("pending", ok=False).stdout
        run("record", "--input", "-", data={"scenarios": [
            scenario("CN-05", by_src["jira:title"], group="B", kind="observe",
                     expected=[{"id": "e1", "text": "what happens", "evidence": ["screen"]}], queries=[], precondition={"text": "", "queries": []})]})
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-05", "verdict": "keep"}]})
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "keep"}, {"scenario": "CN-02", "verdict": "keep"}]})
        assert status_of("CN-01") == "to-review"
        while reg()["passes"]["A"] < 3:
            run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "keep"}]})
        limit = run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-01", "verdict": "keep"}]}, ok=False)
        assert limit.stderr.count("passes done") == 1
        run("review", "--input", "-", data={"approve": {"groups": ["A", "B"], "except": ["CN-04"]}, "return": [{"id": "CN-04", "note": "needs the user data"}]})
        assert [status_of(s) for s in ("CN-01", "CN-02", "CN-03", "CN-05")] == ["ready"] * 4
        assert status_of("CN-04") == "draft" and sc_of(reg(), "CN-04")["review"]["status"] == "returned"
        run("review", "--input", "-", data={"approve": {"ids": ["CN-04"]}}, ok=False)
        run("record", "--input", "-", data={"scenarios": [scenario("CN-04", crit2, group="B", effect=True, title="Empty cart")]})
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-04", "verdict": "keep"}]})
        run("review", "--input", "-", data={"approve": {"ids": ["CN-04"]}})
        assert status_of("CN-04") == "ready"

        sheet = run("tools", "--check").stdout
        assert "| db |" in sheet and "ok" in sheet and "| bad |" in sheet and "failed" in sheet
        rg = reg()
        assert {x["id"]: x["check"]["ok"] for x in rg["tools"] if x["check"]} == {"db": True, "bad": False}
        run("tools", "--input", "-", data=[{"tool": "screen", "ok": True, "detail": "chrome connected"}])
        assert [x for x in reg()["tools"] if x["id"] == "screen"][0]["check"]["by"] == "agent"

        assert "authorize the version under test first" in run("next", ok=False).stderr
        assert "authorize the version under test first" in run("next", "--scenario", "CN-01", ok=False).stderr
        assert status_of("CN-01") == "ready" and not sc_of(reg(), "CN-01")["rounds"]
        run("authorize", "--input", "-", data={"environment": "staging", "version": "v1", "covers": "reads", "still_asks": ["CN-04"]})
        assert "| probe |" in run("tools").stdout and f"`{sys.executable} {fake} {state}`" in run("tools").stdout
        run("next", ok=True)
        assert status_of("CN-01") == "running"
        run("next", ok=False)
        rnd_dir = os.path.join(folder, "evidence", "CN-01", "r1")
        assert os.path.isdir(rnd_dir)
        shot = os.path.join(base, "shot.png")
        open(shot, "wb").write(b"\x89PNG fake")
        net = os.path.join(base, "net.txt")
        open(net, "w").write("POST /cart HTTP/1.1\nAuthorization: Bearer SECRETTOKEN123\nCookie: sid=SESSIONSECRET; a=b\n"
                             "Content-Type: application/json\n\n{\"token\": \"ZZZ\", \"qty\": 2}\n")
        brief_refused = run("brief", "--judge", "CN-01", ok=False)
        assert "collect screen" in brief_refused.stderr and "collect db" in brief_refused.stderr
        run("evidence", "--scenario", "CN-01", "--input", "-", data={"add": [{"file": "/nope", "kind": "screen"}]}, ok=False)
        run("evidence", "--scenario", "CN-01", "--input", "-", data={
            "add": [{"file": shot, "kind": "screen", "expected": ["e1"], "caption": "the total reads 10,00"},
                    {"file": net, "kind": "network", "expected": ["e1"]}],
            "facts": {"url": "/cart"}, "claims": ["the page loaded"], "deviations": [{"step": 1, "did": "used another browser", "why": "gone"}]})
        assert "collect db" in run("brief", "--judge", "CN-01", ok=False).stderr
        open(state, "w").write("count=2\n")
        run("evidence", "--scenario", "CN-01", "--input", "-", data={"after": True})
        rg = reg()
        rnd = sc_of(rg, "CN-01")["rounds"][0]
        assert [e["name"] for e in rnd["evidence"]] == ["01-screen.png", "02-network.txt"], rnd["evidence"]
        masked = open(os.path.join(rnd_dir, "02-network.txt")).read()
        assert "SECRETTOKEN123" not in masked and "SESSIONSECRET" not in masked and "ZZZ" not in masked and "qty" in masked, masked
        assert "the total reads 10,00" in " ".join(rnd["claims"]) and "01-screen.png" not in "the total reads"
        q = rnd["queries"]["q1"]
        assert q["before"]["output"].strip() == "count=1" and q["after"]["output"].strip() == "count=2"
        assert q["diff"] == ["-count=1", "+count=2"], q["diff"]
        assert rnd["evidence"][0]["sha256"] == hashlib.sha256(b"\x89PNG fake").hexdigest()
        with open(os.path.join(rnd_dir, "01-screen.png"), "wb") as handle:
            handle.write(b"tampered")
        assert "sha256 does not match" in run("brief", "--judge", "CN-01", ok=False).stderr
        with open(os.path.join(rnd_dir, "01-screen.png"), "wb") as handle:
            handle.write(b"\x89PNG fake")
        out = run("brief", "--judge", "CN-01").stdout.strip().splitlines()
        path = out[-1][len("brief: "):]
        assert out[-1].startswith("brief: /") and os.path.isfile(path)
        text = open(path).read()
        assert "claims, not proof" in text and "the total reads 10,00" in text and "-count=1" in text and "Authorization" not in text
        assert "devflow scenarios verdict" in text
        assert "Goal: Ensure the total is right" in text and "- point of e1 (e1)" in text

        run("verdict", "--scenario", "CN-01", "--input", "-", data={"items": []}, ok=False)
        run("verdict", "--scenario", "CN-01", "--input", "-", data={"items": [{"expected": "e1", "result": "inconclusive", "reason": "r"}]}, ok=False)
        run("verdict", "--scenario", "CN-01", "--input", "-", data={"items": [{"expected": "e1", "result": "failed", "reason": "r"}]}, ok=False)
        run("verdict", "--scenario", "CN-01", "--input", "-", data={"items": [{"expected": "e1", "result": "recorded", "reason": "r"}]}, ok=False)
        run("verdict", "--scenario", "CN-01", "--input", "-", data={"items": [{"expected": "e1", "result": "passed", "reason": "r", "evidence": ["09-x"]}]}, ok=False)
        run("verdict", "--scenario", "CN-01", "--input", "-", data={
            "items": [{"expected": "e1", "result": "passed-with-remark", "reason": "ok", "remark": "same as legacy", "evidence": ["01-screen.png"]}],
            "facts_for": [{"scenario": "CN-02", "text": "the cart already had a coupon", "evidence": ["01-screen.png"]}],
            "notes": [{"text": "a typo in the footer"}], "rule": "Typos are remarks"})
        assert status_of("CN-01") == "passed-with-remark"
        rg = reg()
        assert any(r["origin"] == "judge" and r.get("accepted") is False for r in rg["rules"])
        assert "accept or reject rule" in run("pending", ok=False).stdout
        run("review", "--input", "-", data={"rules": {"accept": ["r2"]}})
        assert S.last_result(sc_of(reg(), "CN-01")) == "passed-with-remark"

        out = run("next").stdout
        assert "next: CN-02 round 1" in out, out
        assert status_of("CN-02") == "running"
        assert sc_of(reg(), "CN-02")["rounds"][0]["version"] == "v1"
        for n in range(3):
            if n:
                run("next", "--scenario", "CN-02")
            run("evidence", "--scenario", "CN-02", "--input", "-", data={"add": [{"file": shot, "kind": "screen"}], "after": True})
            brief = run("brief", "--judge", "CN-02").stdout
            if n == 1:
                assert "Missing in the earlier round" in open(brief.strip().splitlines()[-1][7:]).read()
                assert "the cart already had a coupon" not in "" and "facts other judges" in open(brief.strip().splitlines()[-1][7:]).read().lower()
            run("verdict", "--scenario", "CN-02", "--input", "-", data={"items": [{"expected": "e1", "result": "inconclusive", "reason": "unclear", "missing": ["the total"]}]})
            assert status_of("CN-02") == ("running" if n < 2 else "waiting-user"), (n, status_of("CN-02"))
        run("next", "--scenario", "CN-02", ok=False)
        run("resume", "--scenario", "CN-02")
        assert status_of("CN-02") == "running"

        run("next", "--scenario", "CN-03", ok=False)
        assert "failed its check" in run("next", "--scenario", "CN-03", ok=False).stderr
        run("next", "--scenario", "CN-04", ok=False)
        assert "still asks" in run("next", "--scenario", "CN-04", ok=False).stderr
        out = run("next", "--scenario", "CN-02")
        run("evidence", "--scenario", "CN-02", "--input", "-", data={"add": [{"file": shot, "kind": "screen"}, {"file": net, "kind": "db"}]})
        run("brief", "--judge", "CN-02")
        run("verdict", "--scenario", "CN-02", "--input", "-", data={"items": [{"expected": "e1", "result": "invalid", "reason": "expected contradicts the item"}]})
        assert status_of("CN-02") == "draft" and sc_of(reg(), "CN-02")["review"]["status"] == "returned"

        run("authorize", "--input", "-", data={"environment": "staging", "version": "abc1", "covers": "reads and writes on test data", "still_asks": []})
        run("authorize", "--input", "-", data={"environment": "staging"}, ok=False)
        rg = reg()
        assert S.flags(rg, sc_of(rg, "CN-01")) == ["previous-version"], S.flags(rg, sc_of(rg, "CN-01"))
        out = run("next").stdout
        assert "next: CN-04 round 1 version abc1" in out, out
        run("wait", "--scenario", "CN-04", "--input", "-", data={"tried": "browser"}, ok=False)
        run("wait", "--scenario", "CN-04", "--input", "-", data={"tried": "browser", "blocked_by": "a native dialog", "ask": "pick the file"})
        assert status_of("CN-04") == "waiting-user"
        run("resume", "--scenario", "CN-04")
        assert status_of("CN-04") == "running"
        run("evidence", "--scenario", "CN-04", "--input", "-", data={"add": [{"file": shot, "kind": "screen"}, {"file": net, "kind": "db"}]})
        run("brief", "--judge", "CN-04")
        run("verdict", "--scenario", "CN-04", "--input", "-", data={"items": [{"expected": "e1", "result": "failed", "reason": "wrong",
                                                                          "observed": "total is 0", "evidence": ["01-screen.png"]}]})
        assert status_of("CN-04") == "failed" and reg()["findings"][0]["observed"] == "total is 0"

        out = run("next").stdout
        assert "next: CN-05" in out
        run("evidence", "--scenario", "CN-05", "--input", "-", data={"add": [{"file": shot, "kind": "screen"}]})
        run("brief", "--judge", "CN-05")
        run("verdict", "--scenario", "CN-05", "--input", "-", data={"items": [{"expected": "e1", "result": "passed", "reason": "r"}]}, ok=False)
        run("verdict", "--scenario", "CN-05", "--input", "-", data={"items": [{"expected": "e1", "result": "recorded", "reason": "the page shows a banner"}]})
        assert status_of("CN-05") == "recorded"

        r = run("next")
        assert "nothing to run" in r.stdout and "CN-03" in r.stderr and "failed its check" in r.stderr

        run("tools", "--input", "-", data=[{"tool": "bad", "ok": True}])
        two = {"scenarios": [scenario("CN-06", c2, group="B", depends_on=["CN-01"], title="After CN-01"),
                             scenario("CN-07", c2, group="B", depends_on=["CN-03"], title="Never executed")]}
        run("record", "--input", "-", data=two)
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-06", "verdict": "keep"}, {"scenario": "CN-07", "verdict": "keep"}]})
        run("review", "--input", "-", data={"approve": {"ids": ["CN-06", "CN-07"]}})
        r = run("next", "--scenario", "CN-06", ok=False)
        assert "depends on CN-01, not executed in this version" in r.stderr, r.stderr
        r = run("next", "--scenario", "CN-07", ok=False)
        assert "depends on CN-03" in r.stderr

        run("note", "--input", "-", data={"by": "executor", "scenario": "CN-04", "text": "slow page"})
        run("note", "--input", "-", data={"text": ""}, ok=False)
        assert status_of("CN-04") == "failed"

        run("brief", "--judge", "CN-05", ok=False)
        run("record", "--input", "-", data={"scenarios": [scenario("CN-04", crit2, group="B", effect=True, title="Changed")]}, ok=False)
        run("record", "--input", "-", data={"scenarios": [scenario("CN-04", crit2, group="B", effect=True, title="Changed", revise=True)]})
        rg = reg()
        c4 = sc_of(rg, "CN-04")
        assert len(c4["history"]) == 1 and len(c4["rounds"]) == 1 and c4["review"]["status"] == "pending" and S.status(rg, c4) == "draft"

        run("record", "--input", "-", data={"scenarios": [scenario("CN-20", c2, group="L", title="Legacy")]})
        raw = reg()
        sc_of(raw, "CN-20").pop("purpose")
        json.dump(raw, open(os.path.join(folder, "scenarios.json"), "w"))
        assert "write the purpose of CN-20" in run("pending", ok=False).stdout
        assert "write the purpose of CN-01" not in run("pending", ok=False).stdout
        run("record", "--input", "-", data={"scenarios": [{k: v for k, v in scenario("CN-20", c2, group="L", title="Legacy").items() if k != "purpose"}]})
        assert "purpose" not in sc_of(reg(), "CN-20") or sc_of(reg(), "CN-20")["purpose"] is None
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-20", "verdict": "keep"}]})
        assert "Goal:" not in open(run("brief", "--challenger", "--group", "L").stdout.strip().splitlines()[-1][7:]).read()
        run("review", "--input", "-", data={"approve": {"ids": ["CN-20"]}})
        assert status_of("CN-20") == "ready"
        assert "next: CN-20 round 1" in run("next", "--scenario", "CN-20").stdout
        run("report")
        before = sc_of(reg(), "CN-20")
        passes_before = dict(reg()["passes"])
        assert before["review"]["status"] == "approved" and len(before["rounds"]) == 1 and before["challenge"] and passes_before["L"] == 1
        filled = run("record", "--input", "-", data={"scenarios": [scenario("CN-20", c2, group="L", title="Legacy")]})
        assert "1 purposes filled" in filled.stdout, filled.stdout
        after = sc_of(reg(), "CN-20")
        assert after["purpose"] == purpose_of("e1")
        assert after["review"] == before["review"] and after["challenge"] == before["challenge"], after
        assert after["rounds"] == before["rounds"] and after["history"] == before["history"] == []
        assert after.get("base", 0) == before.get("base", 0) and after.get("reset", 0) == before.get("reset", 0)
        assert reg()["passes"] == passes_before and status_of("CN-20") == "running"
        assert "write the purpose of CN-20" not in run("pending", ok=False).stdout
        bad = run("record", "--input", "-", data={"scenarios": [scenario("CN-20", c2, group="L", title="Legacy", purpose=purpose_of("e1", goal="Another"))]}, ok=False)
        assert "already has rounds" in bad.stderr
        run("record", "--input", "-", data={"scenarios": [scenario("CN-20", c2, group="L", title="Legacy", purpose=purpose_of("e1", goal="Another"), revise=True)]})
        changed = sc_of(reg(), "CN-20")
        assert len(changed["history"]) == 1 and changed["history"][0]["purpose"] == purpose_of("e1")
        assert changed["purpose"]["goal"] == "Another" and changed["review"]["status"] == "pending" and "L" not in reg()["passes"]
        assert len(changed["rounds"]) == 1 and changed["base"] == 1

        run("record", "--input", "-", data={"scenarios": [scenario("CN-21", c2, group="M", title="No rounds")]})
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-21", "verdict": "keep"}]})
        run("review", "--input", "-", data={"approve": {"ids": ["CN-21"]}})
        assert status_of("CN-21") == "ready" and reg()["passes"]["M"] == 1
        run("record", "--input", "-", data={"scenarios": [scenario("CN-21", c2, group="M", title="No rounds", purpose=purpose_of("e1", goal="Other goal"))]})
        c21 = sc_of(reg(), "CN-21")
        assert c21["review"]["status"] == "pending" and status_of("CN-21") == "draft" and c21["challenge"] == [] and "M" not in reg()["passes"]
        run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-21", "verdict": "rewrite", "origin": "fact", "basis": "the goal was vague",
                                                              "replace": {"purpose": purpose_of("e1", goal="Sharper goal")}}]})
        assert sc_of(reg(), "CN-21")["purpose"]["goal"] == "Sharper goal" and status_of("CN-21") == "to-review"
        refused = run("challenge", "--input", "-", data={"verdicts": [{"scenario": "CN-21", "verdict": "rewrite", "origin": "fact", "basis": "b",
                                                                       "replace": {"purpose": {"goal": "g", "validates": [{"text": "t", "expected": ["e9"]}]}}}]}, ok=False)
        assert "unknown expected e9" in refused.stderr and sc_of(reg(), "CN-21")["purpose"]["goal"] == "Sharper goal"

        data = json.load(open(issue))
        data["description"] = "The total is displayed.\n\n- Coupon lowers it\n- Coupon never goes below zero"
        json.dump(data, open(issue, "w"))
        r = run("open", "--issue-file", issue)
        assert "0 new, 1 changed, 0 removed" in r.stdout, r.stdout
        rg = reg()
        stale = [s["id"] for s in rg["scenarios"] if s["stale"]]
        assert stale == ["CN-01", "CN-02", "CN-06", "CN-07"] or set(stale) >= {"CN-01", "CN-02"}, stale
        assert "stale" in S.flags(rg, sc_of(rg, stale[0]))
        assert "classify item" in run("pending", ok=False).stdout

        r = run("report")
        page = open(r.stdout.strip()).read()
        assert page.startswith("---\ntype: ScenarioReport\n") and "total is 0" in page and "same as legacy" in page
        assert "a typo in the footer" in page
        assert "CN-04 r1: Goal: Ensure the total is right; expected:" in page, page
        assert "slow page" in page and "internal" in page and "a native dialog" in page and "the page shows a banner" in page
        status_out = run("status").stdout
        assert "passed-with-remark: 1" in status_out and "recorded: 1" in status_out
        shown = json.loads(run("show", "--scenario", "CN-04").stdout)
        assert shown["status"] == "draft" and "flags" in shown

        json.dump({"vault": os.path.join(base, "vault"), "language": "pt-BR"}, open(config, "w"))
        run("report")
        assert os.path.isfile(os.path.join(folder, "relatorio.md")) and "Relatório de testes" in open(os.path.join(folder, "relatorio.md")).read()
        run("tools")
        assert os.path.isfile(os.path.join(folder, "cenarios.md")) and open(os.path.join(folder, "cenarios.md")).read().startswith("---\ntype: Scenarios\n")
        translated = open(os.path.join(folder, "relatorio.md")).read()
        assert "Cenários por status" in translated and "- aprovado com ressalva: 1" in translated and "- registrado: 1" in translated
        assert "passed-with-remark" not in translated
        assert "Status: rascunho" in open(os.path.join(folder, "cenarios.md")).read()
        assert "**Objetivo**: Ensure the total is right" in open(os.path.join(folder, "cenarios.md")).read()
        assert "**Valida**" in open(os.path.join(folder, "cenarios.md")).read()
        assert "passed-with-remark: 1" in run("status").stdout
        assert S.find(ws) == os.path.join(folder, "scenarios.json")
        assert S.find(os.path.join(base, "nothing")) is None

        assert S.readonly_errors(f"{fake} -e \"SHOW TABLES\"") == []
        assert S.readonly_errors("dbq p e mongo --eval 'db.a.find({}).limit(2)'") == []
        assert S.readonly_errors("dbq p e redis -e \"flushall\"") and S.readonly_errors("aws s3 rm s3://x")
        assert S.STATUSES[0] == "draft" and S.STATUSES[-1] == "recorded"

        os.remove(os.path.join(folder, "scenarios.json"))
        run("status", ok=False)
        os.makedirs(os.path.join(base, "empty"))
        r = subprocess.run([sys.executable, SCRIPT, "pending", "--workspace", os.path.join(base, "empty")], capture_output=True, text=True, env=env)
        assert r.returncode != 0
    print("test_scenarios: ok")


if __name__ == "__main__":
    main()
