# Molde: Ciclo de vida

## O que é

A vida de um conceito do negócio (ex.: Pedido, Cliente): os estados por que ele passa, quem o move de um estado para outro e o que vale sempre sobre ele. É a visão de produto da entidade ou do agregado, no DDD. É também o mapa do contexto: de cada transição, um link leva à regra que vale nela.

**Só existe se** alguma jornada muda o estado do conceito: pelo menos uma jornada aponta para o ciclo de vida. Um passo de jornada que cita o ciclo de vida conta como passo que cita uma regra.

Não é ciclo de vida:
- um conceito sem estados, que só tem significado: é termo;
- uma decisão sobre dois ou mais conceitos ao mesmo tempo: é regra (com `natureza: invariante` quando vale sempre).

## Onde fica

Solto na raiz do contexto do conceito: `Contextos de negócio/<Contexto>/<Conceito>.md`. Listado na seção "Ciclos de vida" do `index.md` do contexto (o `kb_index.py` escreve essa seção).

## Nome

O nome do conceito, no singular, como no glossário. Bom: "Pedido". Ruim: "Status do pedido", "Fluxo de pedido".

## Seções

- `# Conceito`: uma ou duas frases. O que o conceito é e quando nasce. Se o glossário tem o termo, aponte para ele.
- `# Estados`: blocos Nome/Descrição, com os estados não terminais antes dos terminais. Ver `style.md`.
- `# Transições`: uma tabela com as colunas De, Ação, Quem, Para, Condição. Uma linha por transição permitida. A condição é o que precisa ser verdade no instante da ação (a precondição); ela fica aqui e não vira regra. Quando uma regra vale na transição, a célula aponta para ela com um link.
- `# Transições proibidas` (opcional): uma lista do que nunca acontece (ex.: "De Cancelado para qualquer estado."), quando não é óbvio pela tabela.
- `# Invariantes` (opcional): uma lista do que vale sempre sobre o conceito, em qualquer estado. Cada item é uma frase de negócio que termina com a tolerância a uma violação: `Recusada na hora.` ou `Corrigida em até <prazo>.` (ex.: "Corrigida em até 10 minutos."). O `kb_verify` confere.
- `# Fluxo` (opcional): um diagrama `stateDiagram-v2` dos estados e das transições. Ver `diagrams.md`.

Em `rascunho`, só `# Conceito` é obrigatório. Para ficar ativo, o ciclo de vida precisa de estados e transições (o `kb_verify` confere).

## Não contém

- O mecanismo que garante uma invariante (trava, índice, fila, transação). Isso é engenharia, não produto.
- O texto de uma regra. Só o link, na célula da transição.
- Link para jornada. Para saber quais jornadas movem o conceito, veja os backlinks.
- Nome de sistema, campo ou código de status.

## Exemplo bom

```markdown
---
type: Ciclo de vida
title: Pedido
description: Estados de um pedido, da criação à entrega ou ao cancelamento.
tags: [pedido]
status: rascunho
timestamp: 2026-01-15
---

# Conceito

O pedido é a compra de um cliente. Ele nasce quando o cliente confirma o carrinho.

# Estados

## Estados não terminais

**Nome:** Novo
**Descrição:** O cliente confirmou o carrinho e o pedido ainda não foi analisado.

**Nome:** Em análise
**Descrição:** O pedido aguarda a análise de crédito.

**Nome:** Aprovado
**Descrição:** A análise aprovou o pedido e ele aguarda a entrega.

## Estados terminais

**Nome:** Entregue
**Descrição:** O cliente recebeu o produto.

**Nome:** Cancelado
**Descrição:** O pedido não segue mais.

# Transições

| De | Ação | Quem | Para | Condição |
| :-- | :-- | :-- | :-- | :-- |
| Novo | pede análise | Cliente | Em análise | [Uma análise por pedido](Uma%20an%C3%A1lise%20por%20pedido.md) |
| Em análise | aprova | Analista | Aprovado | o crédito do cliente cobre o valor |
| Em análise | cancela | Cliente | Cancelado | |
| Aprovado | entrega | Entregador | Entregue | o cliente está no endereço |

# Transições proibidas

- De Entregue ou Cancelado para qualquer estado.

# Invariantes

- Um pedido aprovado tem sempre um endereço de entrega. Recusada na hora.
- O valor do pedido é a soma dos itens. Corrigida em até 10 minutos.

# Fluxo

(diagrama stateDiagram-v2)
```
