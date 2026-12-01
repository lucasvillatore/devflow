# Formato de pull request

Usado pela `open-pr`. Edite à vontade: a skill segue este arquivo.

- Idioma: português. Títulos de seção, rótulos e texto do PR seguem este idioma.
- Referência: o exemplo no fim deste arquivo

## Título

`<tipo>(<CHAVE>): <o que muda, em minúsculas>`, com tipo de conventional commit (`feat`, `fix`, `refactor`, `test`, `chore`). Ex.: `feat(ABC-123): frete grátis por região no checkout`.

## Corpo

```markdown
[<CHAVE>](<link da Issue>): <1 a 3 frases: o problema e o que este PR muda, na linguagem do domínio>

## Resumo

<menor visual que deixa o ponto claro, com o texto curto que ele apoia>

## <seções extras, só quando houver>

## Evidências

- **Antes:** <saída/teste/comportamento antes>
  **Depois:** <saída/teste/comportamento depois>

<saída dos testes e demais evidências>

## Risco do merge

**Reversão:** <reversível ou sem volta>

<como voltar atrás, se reversível>

**Raio de impacto:** <uma palavra>

- <consequência do merge, um bullet cada>
```

### Resumo

Escolha a **menor vista** que mostra a mudança; uma ou duas bastam:

- árvore de arquivos com `diff` (`+`/`-`) para estrutura nova ou mudada, com um comentário curto por arquivo;
- pseudocódigo ou árvore de chamadas, em `diff` quando o fluxo já existia;
- bloco `text` com o formato de documentos ou tabelas novas;
- tabela quando há casos a comparar.

### Seções extras

Inclua quando a branch tiver: **carga/configuração manual** (o que foi gravado, onde, se já está em staging, script fora do repo), **testes em staging** (tabela `ID | Cenário | Esperado | Antes | Depois | ✅`). Omita a seção quando não houver.

### Evidências

Prefira evidência executada: teste que falhava e passa, saída de comando, tabela de staging. Liste os testes novos pelo comportamento que cobrem.

### Risco do merge

- **Reversão:** reversível quando dá para voltar atrás sem perda (revert, flag, config); sem volta quando há ação destrutiva ou difícil de desfazer (dados apagados, migração sem volta).
- **Raio de impacto:** a área afetada numa palavra. Nos bullets: passos obrigatórios antes do deploy, mudança de comportamento para quem consome, efeitos em produção.

## Exemplo

Um PR completo no formato, com dados fictícios.

**Título:** `feat(ABC-123): frete grátis por região no checkout`

**Corpo:**

````markdown
[ABC-123](https://empresa.atlassian.net/browse/ABC-123): o checkout cobrava frete de todo pedido, mesmo nas regiões em campanha. Este PR aplica frete grátis quando o CEP está numa região com campanha ativa.

## Resumo

```diff
  src/shipping/
+   free-shipping-region.ts      regra: CEP dentro de uma região com campanha ativa
~   shipping-calculator.ts       consulta a regra antes de calcular o frete
+   free-shipping-region.spec.ts casos de CEP dentro, fora e na borda da região
```

| CEP | Região em campanha | Frete antes | Frete depois |
| :-- | :-- | :-- | :-- |
| 80000-000 | sim | R$ 39,90 | R$ 0,00 |
| 01000-000 | não | R$ 29,90 | R$ 29,90 |

## Evidências

- **Antes:** pedido com CEP 80000-000 calculava R$ 39,90 de frete.
  **Depois:** o mesmo pedido calcula R$ 0,00.

```text
free-shipping-region.spec.ts
  ✓ CEP dentro da região com campanha ativa
  ✓ CEP fora da região
  ✓ campanha expirada não dá frete grátis
```

## Risco do merge

**Reversão:** reversível

Revert do PR; a regra só lê a tabela de campanhas, não grava nada.

**Raio de impacto:** checkout

- Pedidos de regiões em campanha passam a ter frete zero assim que o deploy sai.
````

