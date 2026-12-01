#!/usr/bin/env python3
"""Test of kb_verify.py: builds a fake base with defects for each template language and checks every defect is reported.

Usage: python3 test_kb_verify.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)

CASES = {
    "pt-BR": {
        "files": {
            "Contextos de negócio/X/Yaml quebrado.md":
                "---\ntype: Regra de negócio\ntitle: A\ndescription: Regra do pedido: ruim\n"
                "status: rascunho\ntimestamp: 2026-01-15\n---\n# Regra\nx\n",
            "Contextos de negócio/X/Varios.md":
                "---\ntype: Regrinha\ntitle: B\ndescription: d\nstatus: pronto\ntimestamp: 2026-01-15\n---\n"
                "# Regra\nSe o prazo é zero, o sistema ignora. O worker manda o payload.\n"
                "Ver [x](Nao%20existe.md) e [y](Yaml%20quebrado.md#regra).\n# Citations\n",
            "Contextos de negócio/X/Sem exemplo.md":
                "---\ntype: Regra de negócio\ntitle: C\ndescription: d\nstatus: ativo\ntimestamp: 2026-01-15\n---\n# Regra\nx\n",
            "Contextos de negócio/X/index.md": "---\ntype: Termo\n---\n",
            "Contextos de negócio/X/Certo.md":
                "---\ntype: Regra de negócio\ntitle: D\ndescription: d\nstatus: ativo\ntimestamp: 2026-01-15\n---\n"
                "# Regra\nO prazo é sempre de pelo menos 1 dia.\n# Exemplo\nUm caso.\n",
            "Jornadas/Boa.md":
                "---\ntype: Jornada\ntitle: Boa\ndescription: d\natores: [Cliente]\nstatus: ativo\ntimestamp: 2026-01-15\n---\n"
                "# Objetivo\nx\n# Atores\n- **Cliente**: compra.\n# Passos\n"
                "1. **Cliente:** segue o [D](../Contextos%20de%20neg%C3%B3cio/X/Certo.md).\n",
            "Contextos de negócio/X/Jornada perdida.md":
                "---\ntype: Jornada\ntitle: J\ndescription: d\nstatus: rascunho\ntimestamp: 2026-01-15\n---\n# Objetivo\nx\n",
            "Contextos de negócio/X/Glossário/Regra no glossário.md":
                "---\ntype: Regra de negócio\ntitle: R\ndescription: d\nstatus: rascunho\ntimestamp: 2026-01-15\n---\n# Regra\nx\n# Exemplo\ny\n",
            "Contextos de negócio/X/Glossário/Termo certo.md":
                "---\ntype: Termo\ntitle: T\ndescription: d\nstatus: rascunho\ntimestamp: 2026-01-15\n---\n# Definição\nx\n# Exemplo\ny\n",
            "Glossário/Termo na raiz.md":
                "---\ntype: Termo\ntitle: T2\ndescription: d\nstatus: rascunho\ntimestamp: 2026-01-15\n---\n# Definição\nx\n# Exemplo\ny\n",
        },
        "expected": [
            "type 'Regrinha' is not in the configuration",
            "status 'pronto' is not in the configuration",
            "forbidden section: # Citations",
            "broken link: Nao%20existe.md",
            "invalid YAML frontmatter",
            "index.md cannot have frontmatter",
            "Sem exemplo.md: missing required section of template 'Regra de negócio': # Exemplo",
            "forbidden phrase",
            "system term 'worker'",
            "system term 'payload'",
            "anchor link '#regra'",
            "Jornada perdida.md: type 'Jornada' must live in 'Jornadas/'",
            "Regra no glossário.md: type 'Regra de negócio' must live in 'Contextos de negócio/', outside glossary folders",
            "Contextos de negócio/X/index.md: generated sections out of date",
        ],
        "clean": ["Certo.md", "Termo certo.md", "Termo na raiz.md", "Boa.md"],
    },
    "en": {
        "files": {
            "Business contexts/X/No example.md":
                "---\ntype: Business rule\ntitle: C\ndescription: d\nstatus: active\ntimestamp: 2026-01-15\n---\n# Rule\nx\n",
            "Journeys/Draft journey.md":
                "---\ntype: Journey\ntitle: J\ndescription: d\nstatus: draft\ntimestamp: 2026-01-15\n---\n# Goal\nx\n",
            "Business contexts/X/Bad.md":
                "---\ntype: Business rule\ntitle: B\ndescription: d\nstatus: rascunho\ntimestamp: 2026-01-15\n---\n"
                "# Rule\nIf the time is zero, the system ignores it.\n# Example\nx\n",
            "Business contexts/Y/Not a map.md": "---\njust a line\n---\n# Rule\nx\n",
            "Business contexts/Y/Empty front.md": "---\n\n---\n# Rule\nx\n",
            "Business contexts/Y/index.md": "---\na: [\n---\n",
            "Business contexts/Y/Term here.md":
                "---\ntype: Term\ntitle: T\ndescription: d\nstatus: draft\ntimestamp: 2026-01-15\n---\n# Definition\nx\n# Example\ny\n",
            "Business contexts/Y/List type.md": "---\ntype: [Term]\ntitle: L\ndescription: d\nstatus: active\ntimestamp: 2026-01-15\n---\n# Term\nx\n",
        },
        "expected": [
            "frontmatter is not a list of fields",
            "type must be a single text value",
            "Empty front.md: missing required field: type",
            "Business contexts/Y/index.md: invalid YAML frontmatter",
            "No example.md: missing required section of template 'Business rule': # Example",
            "status 'rascunho' is not in the configuration",
            "forbidden phrase",
            "Business contexts/Y/Term here.md: type 'Term' must live in a 'Glossary' folder",
        ],
        "clean": ["Draft journey.md"],
    },
}

T = "---\ntype: {}\ntitle: {}\ndescription: d\n{}status: ativo\ntimestamp: 2026-01-15\n---\n{}"
RULE_LINK = "../Contextos%20de%20neg%C3%B3cio/Loja/"
CASES["traceability"] = {
    "language": "pt-BR",
    "files": {
        "Jornadas/Boa.md": T.format("Jornada", "Boa", "atores: [Cliente, Atendente]\n",
            "# Objetivo\nx\n# Atores\n- **Cliente**: compra.\n- **Atendente**: atende.\n# Fluxo\n```mermaid\nflowchart LR\n"
            "  subgraph c[Cliente]\n    a[A]\n  end\n  subgraph t[Atendente]\n    b[B]\n  end\n  a --> b\n```\n# Passos\n"
            f"1. **Cliente:** escolhe a retirada, conforme o [Prazo]({RULE_LINK}Prazo.md).\n"
            "2. A loja confirma a entrega.\n".replace("2. A loja confirma a entrega.", f"2. A loja segue o [Prazo]({RULE_LINK}Prazo.md).")
            + "3. **Atendente:** entrega o produto.\n"),
        "Contextos de negócio/Loja/Prazo.md": T.format("Regra de negócio", "Prazo", "",
            "# Regra\nToda retirada e toda entrega têm prazo.\n# Exemplo\nx\n"),
        "Contextos de negócio/Loja/Órfã.md": T.format("Regra de negócio", "Órfã", "",
            "# Regra\nA entrega nunca passa de 10 dias.\n# Exemplo\nx\n"),
        "Contextos de negócio/Loja/Glossário/Termo bom.md": T.format("Termo", "Retirada", "", "# Definição\nx\n# Exemplo\ny\n"),
        "Contextos de negócio/Loja/Glossário/Vitrine.md": T.format("Termo", "Vitrine", "", "# Definição\nx\n# Exemplo\ny\n"),
        "Glossário/Entrega.md": T.format("Termo", "Entrega", "", "# Definição\nx\n# Exemplo\ny\n"),
        "Contextos de negócio/Vazio/index.md": "# Vazio\n",
        "Jornadas/Ruim.md": T.format("Jornada", "Ruim", "", "# Objetivo\nx\n# Passos\n1. Escolhe a vitrine.\n"),
        "Jornadas/Faixas.md": T.format("Jornada", "Faixas", "atores: [A, B]\n",
            "# Objetivo\nx\n# Atores\n- **A**: a.\n- **B**: b.\n# Fluxo\n```mermaid\nflowchart LR\n  subgraph a[A]\n    x[X]\n  end\n```\n"
            "# Passos\n1. **A:** faz.\n"),
    },
    "expected": [
        "Órfã.md: orphan rule",
        "Vitrine.md: not a term: cited by 1 document(s)",
        "Glossário/Entrega.md: used only by Contextos de negócio/Loja",
        "Vazio/index.md: context without rules",
        "Ruim.md: an active journey lists its actors",
        "Ruim.md: step 1 starts with no declared actor",
        "Ruim.md: missing required section of template 'Jornada': # Atores",
        "Faixas.md: actor 'B' appears in no step",
        "Faixas.md: the flow has 1 lane(s) for 2 actors",
    ],
    "clean": ["Boa.md", "Loja/Prazo.md", "Termo bom.md"],
}

for name, case in CASES.items():
    language = case.get("language", name)
    with tempfile.TemporaryDirectory() as base:
        shutil.copytree(os.path.join(PLUGIN, "templates", "vault", language, "knowledge", ".kb"), os.path.join(base, ".kb"))
        for rel, content in case["files"].items():
            path = os.path.join(base, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w", encoding="utf-8").write(content)
        r = subprocess.run([sys.executable, os.path.join(HERE, "kb_verify.py"), "--base", base],
                           capture_output=True, text=True)

    missing = [e for e in case["expected"] if e not in r.stdout]
    assert r.returncode == 1, f"{name}: expected exit code 1, got {r.returncode}\n{r.stdout}{r.stderr}"
    assert not missing, f"{name}: not reported: {missing}\n\n{r.stdout}"
    for clean in case["clean"]:
        assert clean not in r.stdout, f"{name}: reported a problem in {clean}:\n{r.stdout}"
    print(f"ok {name}: {len(case['expected'])} defects reported, clean files untouched")
