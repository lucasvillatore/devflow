# Perfis de repositório

Um arquivo por repositório (`<repo>.md`, com o nome do repositório no remote do git). As skills do devflow leem e completam estes arquivos; quando falta um campo, perguntam e gravam. Todos os campos e seções são opcionais: use só o que o repositório tem. O caminho do repositório nesta máquina não fica aqui, fica em `local/projects.json`.

Ao lado de cada campo ou seção, quem usa.

```markdown
# <repo>

## Comandos

- Branch default: <branch>                               (open-pr)
- Testes dos arquivos alterados: <comando, com {files}>  (open-pr, refactor, investigate-issue)
- Lint dos arquivos alterados: <comando, com {files}>    (open-pr)
- Build: <comando>                                       (open-pr)
- Suíte completa: <comando>                              (refactor-plan, investigate-issue)
- Cobertura: <comando>                                   (refactor)
- Limite de complexidade: 10                             (refactor, refactor-plan)

## Ambientes

(investigate-issue, awsq, dbq) Os ambientes deste repositório, com os nomes que o time usa
(ex.: dev, hml, staging, production), e como se chega em cada um: URL, branch que faz deploy,
conta ou projeto na nuvem.

## Recursos

(investigate-issue, awsq, dbq) Onde o repositório roda e guarda coisas, em qualquer provedor
(AWS, GCP, Azure, Kubernetes, Vercel, servidor próprio): serviços, filas, buckets, bancos.
Uma coluna por ambiente declarado acima.

| Recurso | <ambiente 1> | <ambiente 2> |
| :-- | :-- | :-- |

## Deploy e configuração

Só o que for diferente das convenções do time (`devflow/conventions.md`).

## Logs

Só o que for diferente das convenções do time.

## Testes que já falham

(open-pr, refactor, investigate-issue) Testes que falham sem relação com a mudança, com a data em que foi conferido,
para não confundir com uma falha nova.

## Melhorias recusadas

(analyze) Melhorias recusadas, com data e motivo; a analyze não sugere de novo.

## Diagramas

(draw) Fonte Mermaid de fluxos técnicos do repositório.
```
