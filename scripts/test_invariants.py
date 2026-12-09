#!/usr/bin/env python3
"""Test of invariants.py on a fake pt-BR base and a registry about orders.

Usage: python3 test_invariants.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import invariants

yaml = invariants.yaml

CONFIG = """
language: pt-BR
folders: {journeys: Jornadas, contexts: Contextos de negócio, glossary: Glossário}
reserved: [index.md, log.md]
status: {draft: rascunho, active: ativo, obsolete: obsoleto}
types:
  Regra de negócio: {folder: contexts, sections: [Regra, Exemplo], fields: {natureza: [invariante, condição, política, cálculo]}}
  Ciclo de vida: {folder: contexts, sections: [Conceito, Estados, Transições], index_section: lifecycles}
  Termo: {folder: glossary, sections: [Definição, Exemplo]}
invariants:
  section: Invariantes
  tolerance: ['Recusada na hora\\.', 'Corrigida em até [^.]+\\.']
  rule: {field: natureza, value: invariante, section: Regra}
to_be_confirmed: A confirmar
"""

LIFECYCLE = "\n".join([
    "---", "type: Ciclo de vida", "title: Pedido", "description: Estados do pedido.", "status: rascunho",
    "timestamp: 2026-01-15", "---", "",
    "# Conceito", "", "O pedido é a compra de um cliente.", "",
    "# Invariantes", "",
    "- Um pedido aprovado tem sempre um endereço de entrega. Corrigida em até 1 dia.",
    "- Linha escrita à mão. Recusada na hora.", "",
    "# Fluxo", "", "(diagrama)", ""])

RULE = "\n".join([
    "---", "type: Regra de negócio", "title: Pagamento cobre o pedido", "description: Define quanto o pagamento cobre.",
    "natureza: invariante", "status: rascunho", "timestamp: 2026-01-15", "---", "",
    "# Regra", "", "Texto antigo. Recusada na hora.", "",
    "## A confirmar", "", "Algo.", "",
    "# Exemplo", "", "Um caso.", ""])

ORDER_TOTAL = "Pagamento cobre o pedido: O pagamento aprovado cobre o valor do pedido."


def inv(document, statement, scope, **extra):
    entry = {"document": document, "statement": statement, "tolerance": "Recusada na hora.",
             "why": "O cliente vê o pedido.", "example": "A loja Acme aprova o pedido 12 sem endereço.",
             "technical": "orders.address_id não é nulo quando status = APPROVED.",
             "test": {"kind": "journey", "how": "aprovar um pedido pela tela"}, "scope": scope,
             "protection": "aggregate", "category": "estado×dados", "origin": "épico R2",
             "query": "SELECT id FROM orders\nWHERE status = 'APPROVED'\n  AND address_id IS NULL;\n",
             "expects": "0 linhas", "guarantee": "só no código", "status": "candidate"}
    entry.update(extra)
    return {k: v for k, v in entry.items() if v is not None}


def registry():
    return {"type": "Invariants", "title": "Invariantes do pedido", "workspace": "pedido-teste",
            "invariants": [
                inv("Pedido", "Um pedido aprovado tem sempre um endereço de entrega.", ["Pedido"]),
                inv("Pedido", "Dois pedidos nunca têm o mesmo número.", ["Pedido"], guarantee="constraint uq_order_number",
                    protection="database", query=None, expects=None),
                inv("Pagamento cobre o pedido", "O pagamento aprovado cobre o valor do pedido.", ["Pedido", "Pagamento"],
                    protection="transaction"),
                inv("Um item por linha", "Cada linha do pedido tem um item só.", ["Pedido", "Item"], context="Vendas",
                    doubt={"question": "E o kit?", "options": [{"title": "Kit é um item"}], "recommended": 0}),
            ],
            "holes": [{"name": "Aprovação sem trava", "path": "A aprovação lê o pagamento sem travar.",
                       "where": "ApproveOrder.java:40", "invariants": [ORDER_TOTAL],
                       "options": [{"title": "Travar o pedido", "how": "lock", "difficulty": "low"}], "recommended": 0,
                       "after": {ORDER_TOTAL: {"protection": "lock", "how": "A aprovação trava o pedido."}}}],
            "constraints": ["`CHECK (...)`: o endereço."], "questions": {"decided": ["Kit conta como item."], "open": []}}


def run(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "invariants.py"), *args], capture_output=True, text=True,
                          encoding="utf-8")


def write(path, text, newline="\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w", encoding="utf-8", newline=newline).write(text)


def check_format(base, reg, data):
    text = invariants.dump(data)
    assert "query: |" in text and invariants.dump(yaml.safe_load(text)) == text, "dump must round-trip"
    r = run("check", reg, "--base", base)
    assert r.returncode == 0 and "ok: 4 invariants, 1 holes" in r.stdout, r.stdout + r.stderr
    r = run("check", reg, "--ready", "--base", base)
    assert r.returncode == 1 and "doubt without a chosen option" in r.stdout, r.stdout
    assert "hole 'Aprovação sem trava': no decision" in r.stdout, r.stdout
    bad = registry()
    bad["invariants"][0]["test"] = {"kind": "paralelo", "how": "x"}
    bad["invariants"][0]["color"] = "x"
    bad["invariants"][1]["tolerance"] = "Quando der."
    bad["invariants"][2]["query"] = ""
    bad["holes"][0]["invariants"].append("Pedido: inexistente.")
    bad["invariants"][3]["statement"] = "Sem ponto no fim"
    found = "\n".join(invariants.problems(bad, invariants.base_config(base)["invariants"]["tolerance"]))
    for expected in ("test needs kind", "unknown field 'color'", "matches none of the base", "missing 'query'",
                     "invariant not in the registry: Pedido: inexistente.", "the statement ends with a period"):
        assert expected in found, (expected, found)


def check_page(ws, reg, data):
    out = os.path.join(ws, "p.html")
    r = run("page", reg, "--out", out, "--language", "pt-BR")
    assert r.returncode == 0, r.stderr
    page = open(out, encoding="utf-8").read()
    assert "/*DATA*/" not in page and "/*THEME*/" not in page and "<title>Invariantes do pedido</title>" in page
    payload = json.loads(re.search(r"const DATA = (\{.*?\});\n", page).group(1))
    assert [i["id"] for i in payload["invs"]] == ["i0", "i1", "i2", "i3"] and payload["furos"][0]["id"] == "h0"
    assert payload["invs"][2]["furos"] == ["h0"] and payload["invs"][2]["alvo"]["protection"] == "lock"
    assert payload["concepts"] == ["Pedido", "Pagamento", "Item"] and payload["invs"][3]["duvida"]["chave"] == "i3"
    assert ":root { --accent: red; }" in invariants.page(data, "en", ":root { --accent: red; }")


def check_apply(ws, reg, base):
    path = os.path.join(ws, "review.json")
    review = {"Aprovação sem trava": {"dec": "fix-now", "opcao": "Travar o pedido"},
              "Um item por linha: Cada linha do pedido tem um item só.": {"opcao": "Kit é um item", "ok": True},
              "Pedido: sumiu.": {"ok": True}}
    json.dump(review, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    r = run("apply", reg, path)
    assert r.returncode == 0 and "review: 2 applied" in r.stdout and "Pedido: sumiu." in r.stdout, r.stdout + r.stderr
    r = run("check", reg, "--ready", "--base", base)
    assert r.returncode == 0, r.stdout
    verdicts = [
        {"document": "Pagamento cobre o pedido", "statement": "O pagamento aprovado cobre o valor do pedido.",
         "verdict": "rewrite", "origin": "fact", "evidence": "x",
         "changes": {"statement": "O pagamento aprovado cobre sempre o valor do pedido."}},
        {"document": "Pedido", "statement": "Dois pedidos nunca têm o mesmo número.", "verdict": "question",
         "origin": "new-question", "question": "E o pedido cancelado?", "evidence": "y"},
        {"document": "Pedido", "statement": "Um pedido aprovado tem sempre um endereço de entrega.", "verdict": "keep"},
        {"document": "Pedido", "statement": "nada", "verdict": "discard", "origin": "fact"},
    ]
    json.dump(verdicts, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    r = run("apply", reg, path)
    assert r.returncode == 0 and "applied: 1 (decided or fact); kept: 1; new questions: 1" in r.stdout, r.stdout + r.stderr
    assert "skipped (unknown invariant" in r.stdout, r.stdout
    after = invariants.load(reg)
    assert after["holes"][0]["invariants"] == ["Pagamento cobre o pedido: O pagamento aprovado cobre sempre o valor do pedido."]
    assert list(after["holes"][0]["after"]) == after["holes"][0]["invariants"]
    assert after["invariants"][1]["doubt"]["question"] == "E o pedido cancelado?"
    rewritten = next(i for i in after["invariants"] if i["document"] == "Pagamento cobre o pedido")
    assert rewritten["replaces"] == ["O pagamento aprovado cobre o valor do pedido."], rewritten


def check_base(base, ctx, reg):
    r = run("base", reg, "--base", base)
    assert r.returncode == 0 and "nothing written" in r.stdout, r.stdout + r.stderr
    for line in ("+O pagamento aprovado cobre sempre o valor do pedido. Recusada na hora.",
                 "+- Um pedido aprovado tem sempre um endereço de entrega. Recusada na hora.",
                 "+- Dois pedidos nunca têm o mesmo número. Recusada na hora.",
                 "left as is: - Linha escrita à mão.", "Um item por linha.md: new rule"):
        assert line in r.stdout, (line, r.stdout)
    r = run("base", reg, "--base", base, "--write")
    assert r.returncode == 1 and r.stdout.count("no approved kb plan covers it") == 3, r.stdout
    plan = "\n".join(["```kb-plan", "approved: 2026-01-15", "items:",
                      "  - kind: lifecycle", "    target: Contextos de negócio/Vendas/Pedido.md",
                      "  - kind: decision", "    target: Contextos de negócio/Vendas/Pagamento cobre o pedido.md",
                      "  - kind: decision", "    target: Contextos de negócio/Vendas/Um item por linha.md", "```", ""])
    write(os.path.join(base, ".kb", "work", "w", "plan.md"), plan)
    r = run("base", reg, "--base", base, "--write")
    assert r.returncode == 0 and r.stdout.count("written:") == 3, r.stdout + r.stderr
    lifecycle = open(os.path.join(ctx, "Pedido.md"), encoding="utf-8").read()
    assert "- Linha escrita à mão. Recusada na hora." in lifecycle and "Corrigida em até 1 dia" not in lifecycle
    assert lifecycle.index("\n# Invariantes") < lifecycle.index("\n# Fluxo")
    rule = open(os.path.join(ctx, "Pagamento cobre o pedido.md"), encoding="utf-8").read()
    assert "Texto antigo" not in rule and "\n## A confirmar" in rule and "\n# Exemplo" in rule
    raw = open(os.path.join(ctx, "Pagamento cobre o pedido.md"), "rb").read()
    assert raw.count(b"\r\n") == raw.count(b"\n"), "a CRLF document keeps CRLF"
    assert b"\r" not in open(os.path.join(ctx, "Pedido.md"), "rb").read(), "an LF document keeps LF"
    new_rule = open(os.path.join(ctx, "Um item por linha.md"), encoding="utf-8").read()
    assert "natureza: invariante" in new_rule and "status: rascunho" in new_rule
    r = run("base", reg, "--base", base)
    assert "the base already matches the registry" in r.stdout, r.stdout
    path = os.path.join(os.path.dirname(reg), "rename.json")
    json.dump([{"document": "Pedido", "statement": "Dois pedidos nunca têm o mesmo número.", "verdict": "rewrite",
                "origin": "fact", "changes": {"statement": "Dois pedidos nunca têm o mesmo número, nem cancelados."}}],
              open(path, "w", encoding="utf-8"), ensure_ascii=False)
    assert run("apply", reg, path).returncode == 0
    r = run("base", reg, "--base", base, "--write")
    assert r.returncode == 0 and "left as is: - Dois pedidos" not in r.stdout, r.stdout + r.stderr
    lifecycle = open(os.path.join(ctx, "Pedido.md"), encoding="utf-8").read()
    assert "mesmo número. Recusada" not in lifecycle and lifecycle.count("nem cancelados. Recusada na hora.") == 1, lifecycle


def check_scenarios(ws, ctx, reg, base):
    r = run("scenarios", reg, "--base", base, "--out", os.path.join(ws, "c.md"))
    assert r.returncode == 0, r.stdout + r.stderr
    pack = open(os.path.join(ws, "c.md"), encoding="utf-8").read()
    assert pack.startswith("---\ntype: InvariantsPack\ntitle: ") and "\ntimestamp: 20" in pack.split("---")[1], pack[:200]
    assert "Pedido: Um pedido aprovado tem sempre um endereço de entrega." in pack and "```sql" in pack
    assert "- Base: `Contextos de negócio/Vendas/Pedido.md`" in pack
    write(os.path.join(ctx, "Pedido.md"), LIFECYCLE)
    r = run("scenarios", reg, "--base", base)
    assert r.returncode == 1 and "Dois pedidos nunca têm o mesmo número, nem cancelados." in r.stderr, r.stderr


def main():
    tmp = tempfile.mkdtemp()
    try:
        base = os.path.join(tmp, "knowledge")
        ctx = os.path.join(base, "Contextos de negócio", "Vendas")
        write(os.path.join(base, ".kb", "base.yaml"), CONFIG)
        write(os.path.join(ctx, "Pedido.md"), LIFECYCLE)
        write(os.path.join(ctx, "Pagamento cobre o pedido.md"), RULE, newline="\r\n")
        ws = os.path.join(tmp, "ws")
        reg = os.path.join(ws, "invariantes.yaml")
        data = registry()
        write(reg, invariants.dump(data))
        check_format(base, reg, data)
        check_page(ws, reg, data)
        check_apply(ws, reg, base)
        check_base(base, ctx, reg)
        check_scenarios(ws, ctx, reg, base)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("test_invariants: ok")


if __name__ == "__main__":
    main()
