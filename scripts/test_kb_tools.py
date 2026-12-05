#!/usr/bin/env python3
"""Test of kb_index.py, kb_close.py, kb_plan.py, kb_guard.py and kb_check.py on a fake pt-BR base and a fake HOME.

Usage: python3 test_kb_tools.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def run(script, *args, home=None, stdin=None):
    env = {**os.environ, "HOME": home, "USERPROFILE": home} if home else None
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          capture_output=True, text=True, env=env, input=stdin)


def doc(type_, title, desc, status="rascunho", body=""):
    nature = "natureza: política\n" if type_ == "Regra de negócio" else ""
    return f"---\ntype: {type_}\ntitle: {title}\ndescription: {desc}\n{nature}status: {status}\ntimestamp: 2026-01-15\n---\n\n{body}"


RULE = "# Regra\nO prazo do pedido é sempre de pelo menos 1 dia.\n\n# Exemplo\nUm caso.\n"
FILES = {
    "Contextos de negócio/Pedido/index.md": "# Pedido\n\nIntrodução escrita à mão.\n\n## Regras\n\n- velho\n\n## Outra\n\nfica\n",
    "Contextos de negócio/Pedido/Prazo mínimo.md": doc("Regra de negócio", "Prazo mínimo", "Define o prazo mínimo.", body=RULE),
    "Contextos de negócio/Pedido/Análise única.md": doc("Regra de negócio", "Análise única", "Define as análises.", body=RULE),
    "Contextos de negócio/Pedido/Pedido.md": doc("Ciclo de vida", "Pedido", "Estados do pedido.", body="# Conceito\nx\n"),
    "Contextos de negócio/Pedido/Glossário/Pedido.md": doc("Termo", "Pedido", "O que é um pedido.", body="# Definição\nx\n\n# Exemplo\ny\n"),
    "Jornadas/Compra.md": doc("Jornada", "Compra", "Caminho da compra.",
                              body="# Objetivo\nx\n\n# Passos\n1. Vale o [Prazo mínimo](../Contextos%20de%20neg%C3%B3cio/Pedido/Prazo%20m%C3%ADnimo.md).\n"),
    "Jornadas/Outra.md": doc("Jornada", "Outra", "Não cita regra.", body="# Objetivo\nx\n"),
}

with tempfile.TemporaryDirectory() as vault_root:
    base = os.path.join(vault_root, "knowledge")
    shutil.copytree(os.path.join(PLUGIN, "templates", "vault", "pt-BR", "knowledge", ".kb"), os.path.join(base, ".kb"))
    for rel, content in FILES.items():
        path = os.path.join(base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(content)
    index = os.path.join(base, "Contextos de negócio/Pedido/index.md")

    # kb_index: --check flags, then builds rules (sorted by title) and journeys (only those citing a rule)
    r = run("kb_index.py", "--base", base, "--check")
    assert r.returncode == 1 and "out of date: Contextos de negócio/Pedido/index.md" in r.stdout, r.stdout + r.stderr
    r = run("kb_index.py", "--base", base)
    assert r.returncode == 0, r.stdout + r.stderr
    text = open(index, encoding="utf-8").read()
    assert "Introdução escrita à mão." in text and "## Outra\n\nfica" in text and "- velho" not in text, text
    a, p = text.index("[Análise única]"), text.index("[Prazo mínimo]")
    assert a < p, "rules not sorted by title"
    assert "[Compra](../../Jornadas/Compra.md): Caminho da compra." in text and "[Outra]" not in text, text
    assert "## Jornadas" in text, text
    sections = {part.split("\n", 1)[0]: part for part in text.split("\n## ")[1:]}
    assert "[Pedido](Pedido.md): Estados do pedido." in sections["Ciclos de vida"], text
    assert "[Pedido](Pedido.md)" not in sections["Regras"] and "[Prazo mínimo]" not in sections["Ciclos de vida"], text
    assert run("kb_index.py", "--base", base, "--check").returncode == 0
    r = run("kb_verify.py", "--base", base)
    assert r.returncode == 0, r.stdout
    print("ok kb_index: builds lifecycles, rules and journeys sections, keeps hand-written parts, --check and kb_verify agree")

    # kb_plan: validate kinds and targets; add + approve; allows
    bad = os.path.join(base, "bad.md")
    open(bad, "w").write("```kb-plan\napproved: null\nitems:\n"
                         "  - kind: decision\n    target: Glossário/X.md\n"
                         "  - kind: consequence\n"
                         "  - kind: fix\n    target: Contextos de negócio/Pedido/Y.md\n"
                         "  - kind: palpite\n"
                         "  - kind: lifecycle\n    target: Contextos de negócio/Pedido/Pedido.md\n```\n")
    r = run("kb_plan.py", "validate", "--base", base, bad)
    for msg in ("is not in a Contextos de negócio folder", "needs 'of'", "(fix): no target", "kind 'palpite'",
                "(lifecycle): needs 'from'"):
        assert msg in r.stdout, (msg, r.stdout)
    target = "Contextos de negócio/Pedido/Nova.md"
    r = run("kb_plan.py", "allows", "--base", base, target)
    assert r.returncode == 1, r.stdout
    r = run("kb_plan.py", "add", "--base", base, "--work", "sem-origem", "--kind", "decision", "--target", target)
    assert r.returncode == 1 and "needs 'from'" in r.stdout, r.stdout
    r = run("kb_plan.py", "add", "--base", base, "--work", "sem-origem", "--kind", "definition",
            "--target", "Contextos de negócio/Pedido/Glossário/Frete.md", "--used-by", "Jornadas/Compra.md")
    assert r.returncode == 1 and "at least 2 documents" in r.stdout, r.stdout
    r = run("kb_plan.py", "add", "--base", base, "--work", "sem-origem", "--kind", "decision", "--target", target,
            "--from", "Jornadas/Nao existe.md")
    assert r.returncode == 1 and "is not a journey of the base" in r.stdout, r.stdout
    shutil.rmtree(os.path.join(base, ".kb/work/sem-origem"), ignore_errors=True)
    r = run("kb_plan.py", "add", "--base", base, "--work", "nova", "--kind", "decision", "--target", target,
            "--from", "Jornadas/Compra.md")
    assert r.returncode == 0 and "not approved" in r.stdout, r.stdout + r.stderr
    assert run("kb_plan.py", "allows", "--base", base, target).returncode == 1
    plan = os.path.join(base, ".kb/work/nova/plan.md")
    r = run("kb_plan.py", "approve", "--base", base, plan, "--today", "2026-02-01")
    assert r.returncode == 0 and "approved 2026-02-01" in r.stdout, r.stdout + r.stderr
    assert run("kb_plan.py", "allows", "--base", base, target).returncode == 0
    r = run("kb_plan.py", "add", "--base", base, "--work", "nova", "--kind", "consequence",
            "--of", "Contextos de negócio/Pedido/Prazo mínimo.md")
    assert run("kb_plan.py", "allows", "--base", base, target).returncode == 1, "adding must drop the approval"
    print("ok kb_plan: rejects wrong kinds and targets and items without origin, add drops the approval, approve and allows")

    # kb_guard: blocks base documents without an approved plan, allows indexes and covered files
    with tempfile.TemporaryDirectory() as home:
        os.makedirs(os.path.join(home, ".config", "devflow"))
        json.dump({"vault": vault_root}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))

        def guard(path, tool="Write"):
            payload = {"tool_name": tool, "tool_input": {"file_path": os.path.join(base, path), "content": "x"}}
            return run("kb_guard.py", home=home, stdin=json.dumps(payload)).returncode

        assert guard("Contextos de negócio/Pedido/Prazo mínimo.md", "Edit") == 2
        assert guard("Contextos de negócio/Pedido/index.md") == 0
        assert guard("issues/ABC-1/retro.md") == 0
        payload = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(vault_root, "Jornadas", "Fora.md"), "content": "x"}}
        assert run("kb_guard.py", home=home, stdin=json.dumps(payload)).returncode == 0, "only <vault>/knowledge/ is guarded"
        assert guard(".kb/work/nova/plan.md") == 0
        run("kb_plan.py", "approve", "--base", base, plan)
        assert guard("Contextos de negócio/Pedido/Prazo mínimo.md", "Edit") == 0, "the 'of' of a consequence is covered"
        assert guard(target) == 0
        payload = {"tool_name": "Write", "tool_input": {"file_path": "/tmp/fora.md", "content": "x"}}
        assert run("kb_guard.py", home=home, stdin=json.dumps(payload)).returncode == 0
        cfg = os.path.join(base, ".kb", "base.yaml")
        os.rename(cfg, cfg + ".off")
        assert guard("Contextos de negócio/Pedido/Prazo mínimo.md", "Edit") == 2, "without its configuration the base is locked"
        assert guard(".kb/base.yaml") == 0, "restoring the configuration is allowed"
        os.rename(cfg + ".off", cfg)
    print("ok kb_guard: blocks uncovered base documents, allows plans, indexes, other folders and covered files, locks the base without its configuration")

    # kb_close: refuses with errors, activates drafts, skips others, writes the log on top, archives the work folder
    broken = "Contextos de negócio/Pedido/Quebrada.md"
    open(os.path.join(base, broken), "w").write(doc("Regra de negócio", "Q", "d", body="# Regra\nx\n"))
    r = run("kb_close.py", "--base", base, broken, "Contextos de negócio/Pedido/Prazo mínimo.md")
    assert r.returncode != 0 and "nothing closed" in r.stderr, r.stdout + r.stderr
    assert "status: rascunho" in open(os.path.join(base, "Contextos de negócio/Pedido/Prazo mínimo.md")).read()
    os.remove(os.path.join(base, broken))
    decisions = os.path.join(base, ".kb/work/nova/decisions.md")
    open(decisions, "w").write("# Decisões\n\n- O prazo mínimo vale para todo pedido.\n")
    log = os.path.join(base, "log.md")
    open(log, "w").write("# Log\n\n## 2026-01-01\n\nantiga\n")
    r = run("kb_close.py", "--base", base, "Contextos de negócio/Pedido/Prazo mínimo.md",
            "Contextos de negócio/Pedido/Glossário/Pedido.md", "--decisions", decisions,
            "--archive-work", ".kb/work/nova", "--today", "2026-03-01")
    assert r.returncode == 0, r.stdout + r.stderr
    rule = open(os.path.join(base, "Contextos de negócio/Pedido/Prazo mínimo.md")).read()
    assert "status: ativo" in rule and "timestamp: 2026-03-01" in rule and "# Regra" in rule, rule
    text = open(log).read()
    assert text.index("## 2026-03-01") < text.index("## 2026-01-01"), text
    assert "[Prazo mínimo](Contextos%20de%20neg%C3%B3cio/Pedido/Prazo%20m%C3%ADnimo.md)" in text, text
    assert "[Pedido](Contextos%20de%20neg%C3%B3cio/Pedido/Gloss%C3%A1rio/Pedido.md)" in text, text
    assert not os.path.exists(os.path.join(base, "Contextos de negócio/Pedido/log.md")), "one log for the whole base"
    assert "- O prazo mínimo vale para todo pedido." in text, text
    assert os.path.isdir(os.path.join(base, ".kb/work/archived/nova 2026-03-01"))
    r = run("kb_close.py", "--base", base, "Contextos de negócio/Pedido/Prazo mínimo.md")
    assert "skipped" in r.stdout, r.stdout
    r = run("kb_close.py", "--base", base, "Contextos de negócio/Pedido/Análise única.md")
    assert r.returncode != 0 and "orphan rule" in r.stdout, "a rule no journey links to cannot become active"
    r = run("kb_close.py", "--base", base, "Jornadas/Outra.md")
    assert r.returncode != 0 and "# Passos" in r.stdout, "a draft that has only its draft sections cannot become active"
    assert "status: rascunho" in open(os.path.join(base, "Jornadas/Outra.md")).read()
    print("ok kb_close: refuses errors, missing active sections and orphans, activates drafts, one log on top with decisions, archives, skips non-drafts")

# kb_search: filters by type, tag, actor, status and text; cites / cited_by count links and term names (plural too)
with tempfile.TemporaryDirectory() as base:
    shutil.copytree(os.path.join(PLUGIN, "templates", "vault", "pt-BR", "knowledge", ".kb"), os.path.join(base, ".kb"))
    search_files = {
        "Contextos de negócio/Loja/Prazo mínimo.md": doc("Regra de negócio", "Prazo mínimo", "Define o prazo.", "ativo",
                                                         "# Regra\nTodos os volumes têm prazo.\n\n# Exemplo\nx\n").replace("status:", "tags: [entrega]\nstatus:"),
        "Contextos de negócio/Loja/Glossário/Volume.md": doc("Termo", "Volume", "O que é um volume.", body="# Definição\nUma caixa.\n"),
        "Jornadas/Compra.md": doc("Jornada", "Compra", "Caminho da compra.", "ativo",
                                  "# Objetivo\nComprar.\n\n# Passos\n1. **Cliente:** escolhe o [Prazo mínimo](../Contextos%20de%20neg%C3%B3cio/Loja/Prazo%20m%C3%ADnimo.md) e um volume.\n"
                                  ).replace("status:", "tags: [entrega, loja]\natores: [Cliente]\nstatus:"),
    }
    for rel, content in search_files.items():
        path = os.path.join(base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(content)
    search = lambda *args: json.loads(run("kb_search.py", "--base", base, *args).stdout)  # noqa: E731
    assert [e["title"] for e in search("--actor", "cliente")] == ["Compra"]
    assert [e["title"] for e in search("--tag", "entrega", "--type", "regra de negócio")] == ["Prazo mínimo"]
    assert [e["title"] for e in search("--tag", "entrega", "--tag", "loja")] == ["Compra"]
    assert [e["title"] for e in search("--status", "rascunho")] == ["Volume"]
    assert {e["title"] for e in search("--text", "caixa")} == {"Volume"}
    rule = search("--type", "Regra de negócio")[0]
    assert rule["cited_by"] == ["Jornadas/Compra.md"], rule
    term = search("--type", "Termo")[0]
    assert sorted(term["cited_by"]) == ["Contextos de negócio/Loja/Prazo mínimo.md", "Jornadas/Compra.md"], term
    out = os.path.join(base, "dump.json")
    run("kb_search.py", "--base", base, "--dump", out)
    assert len(json.load(open(out))) == 3
print("ok kb_search: type, tag, actor, status, text filters; links and term names (with plural) as citations; dump")

with tempfile.TemporaryDirectory() as vault_root, tempfile.TemporaryDirectory() as home:
    base = os.path.join(vault_root, "knowledge")
    shutil.copytree(os.path.join(PLUGIN, "templates", "vault", "pt-BR", "knowledge", ".kb"), os.path.join(base, ".kb"))
    with open(os.path.join(base, ".kb", "base.yaml"), "a", encoding="utf-8") as cfg:
        cfg.write("\nskip_folders: [Draft]\n")
    os.makedirs(os.path.join(home, ".config", "devflow"))
    json.dump({"vault": vault_root}, open(os.path.join(home, ".config", "devflow", "config.json"), "w"))

    def write(rel, content):
        path = os.path.join(base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(content)
        return path

    def check(tool, path=None):
        payload = {"tool_name": tool, "tool_input": {"file_path": path} if path else {"command": "sed -i x"}}
        r = run("kb_check.py", home=home, stdin=json.dumps(payload))
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout) if r.stdout.strip() else None

    good = write("Jornadas/Boa.md", doc("Jornada", "Boa", "Caminho bom.", body="# Objetivo\nx\n\n# Passos\n1. y\n"))
    assert check("Write", good) is None
    broken = write("Jornadas/Quebrada.md", doc("Jornada", "Quebrada", "Confere isto: mídia e blocklist.",
                                               body="# Objetivo\nx\n"))
    out = check("Edit", broken)
    assert out and out["decision"] == "block" and "Jornadas/Quebrada.md" in out["reason"], out
    draft = write("Draft/Jornadas/Rascunho.md", doc("Jornada", "Rascunho", "Caminho em revisão.",
                                                   body="# Objetivo\nx\n"))
    assert check("Write", draft) is None, "the folder error is expected in skip_folders"
    out = check("Bash")
    assert out and "Jornadas/Quebrada.md" in out["reason"] and "Rascunho" not in out["reason"], out
    os.remove(broken)
    old = time.time() - 600
    for path in (good, draft):
        os.utime(path, (old, old))
    assert check("Bash") is None, "only files changed recently are checked after Bash"
    assert check("Write", os.path.join(vault_root, "issues", "X", "retro.md")) is None
    assert check("Write", os.path.join(base, ".kb", "work", "plan.md")) is None
print("ok kb_check: reports kb_verify problems after writes and recent shell changes, ignores the folder error in skip_folders, the rest of the Vault and .kb")
