# Molde: Jornada

## O que é

O caminho que uma ou mais **pessoas** (os atores) percorrem até um objetivo de negócio, do início ao fim. É a raiz da base: toda regra existe porque um passo de jornada depende dela, e todo termo porque documentos da jornada o usam. Um processo que o negócio executa sozinho (ex.: aprovação de pedido, faturamento) não é jornada: é um contexto.

## Onde fica

`Jornadas/<Nome da jornada>.md`. O nome é o objetivo de negócio. O `Jornadas/index.md` agrupa por quem percorre o caminho.

## Atores

- Listados no frontmatter, em `atores: [...]`, e na seção `# Atores`, uma linha por ator: quem é e o que faz nesta jornada.
- Ator que aparece em duas ou mais jornadas vira termo do glossário do contexto, e a linha aponta para ele.
- Nunca um ator "Sistema": o que o negócio faz sozinho é um passo sem ator que cita a regra que decide.

## Seções

- `# Objetivo`: uma ou duas frases. O que se quer conseguir (os atores ficam na seção deles).
- `# Atores`: uma linha por ator.
- `# Fluxo` (opcional): só quando há ramificação real. Uma faixa (`subgraph`) por ator quando há dois ou mais; o que acontece sem ator fica fora das faixas. Ver `diagrams.md`.
- `# Passos`: lista numerada, na ordem. Cada passo começa pelo ator (`**Revisor:**`) e tem uma frase e no máximo um link, para uma regra, para um ciclo de vida ou para o índice de um contexto. Um passo sem ator cita a regra que decide.
- `# Desvios` (quando existe): um item por desvio, com o link da regra que vale nele.
- `# Em aberto` (quando falta algo): todas as lacunas, uma por item.

Em `rascunho`, só `# Objetivo` é obrigatório. Para ficar ativa, a jornada precisa de atores e passos (o `kb_verify` confere).

## Não contém

- O texto de uma regra ou o conteúdo de um processo. Só o link.
- Nome de sistema.

## Exemplo bom

```markdown
---
type: Jornada
title: Compra com retirada na loja
description: Caminho do cliente desde a escolha do produto até a retirada na loja física.
tags: [compra, retirada]
atores: [Cliente, Atendente]
status: rascunho
timestamp: 2026-01-15
---

# Objetivo

Comprar pelo site e retirar o produto numa loja física.

# Atores

- **Cliente**: escolhe o produto e retira na loja.
- **Atendente**: entrega o produto na loja.

# Passos

1. **Cliente:** escolhe o produto e a loja de retirada.
2. O pedido passa pela [Aprovação de pedido](../Contextos%20de%20neg%C3%B3cio/Aprova%C3%A7%C3%A3o%20de%20pedido/Uma%20an%C3%A1lise%20por%20pedido.md).
3. **Atendente:** entrega o produto ao cliente na loja.

# Desvios

- **Produto sem estoque na loja:** o pedido é transferido. Vale o [Prazo de transferência entre lojas](../Contextos%20de%20neg%C3%B3cio/Estoque/Prazo%20de%20transfer%C3%AAncia%20entre%20lojas.md).

# Em aberto

- Como o cliente fica sabendo que o produto chegou na loja.
```
