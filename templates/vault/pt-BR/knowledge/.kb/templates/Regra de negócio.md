# Molde: Regra de negócio

## O que é

Uma decisão que o negócio tomou e que poderia ter sido outra ("só", "nunca", "sempre", uma condição), e a consequência prática dela. Trata de um assunto só.

**Só existe se** algum passo de jornada depende dela: pelo menos uma jornada aponta para a regra.

Não é regra:
- o comportamento esperado de uma correção ou o critério de aceite de uma Issue: fica na Issue;
- o que decorre da definição de um termo ("reprovar não muda o publicado" é o que reprovar significa): vai para o termo;
- a consequência de uma regra mais geral: entra como exemplo dessa regra.

Teste: se alguém do negócio diria "claro, é isso que X significa", não é regra.

## Natureza

O campo `natureza` do frontmatter diz que tipo de decisão a regra é. O `kb_verify` exige o campo e confere o valor.

- `invariante`: "sempre" ou "nunca" sobre o estado de dois ou mais conceitos. A invariante de um conceito só é uma linha da seção Invariantes do ciclo de vida dele, não uma regra. O texto da seção `# Regra` termina com a tolerância a uma violação: `Recusada na hora.` ou `Corrigida em até <prazo>.` (ex.: "Corrigida em até 10 minutos.").
- `condição`: só vale no instante de uma ação. Prefira a coluna Condição da tabela de transições do ciclo de vida; vira regra só quando é uma decisão com exemplos próprios.
- `política`: "quando X acontece, faça Y".
- `cálculo`: deriva um valor (um prazo, um preço, uma nota).

A tolerância diz o que o negócio aceita, nunca o mecanismo (trava, índice): isso é engenharia.

## Onde fica

Solta na raiz do contexto que ela restringe: `Contextos de negócio/<Contexto>/<Nome da regra>.md`. Nunca dentro de uma jornada. Listada na seção "Regras" do `index.md` do contexto.

## Nome

Diz a política, não o caso nem o momento técnico. Bom: "Prazo de entrega mínimo". Ruim: "Prazo zero na atualização".

## Seções

- `# Regra`: de uma a três frases, ou uma lista curta. A política primeiro, o efeito depois. Pode ter `##` para um subgrupo (ex.: `## Gatilho`) e `## A confirmar` para comportamento sem decisão.
- `# Exemplo`: uma frase que explica como ler os diagramas e um `##` por cenário, cada um com uma frase e um diagrama. Ver `diagrams.md`.

## Não contém

- Link para jornada. Para saber onde a regra vale, veja os backlinks.
- Citations, "Onde vale", tabelas.

## Exemplo bom

```markdown
---
type: Regra de negócio
title: Uma análise por pedido
description: Define quantas análises um mesmo pedido pode ter em andamento.
tags: [pedido]
natureza: condição
status: ativo
timestamp: 2026-01-15
---

# Regra

Cada pedido é analisado individualmente e tem no máximo uma análise em andamento. Um novo pedido de análise para um pedido que ainda está sendo analisado é recusado.

# Exemplo

## Pedido durante a análise

O pedido 123 aguarda o resultado da análise de crédito. Chega um novo pedido de análise para o pedido 123. O novo pedido é recusado.

(diagrama mermaid)
```
