# Checklist de revisão

O revisor confere cada item e aponta o arquivo, a linha e a correção sugerida.

## Estrutura

- [ ] O frontmatter tem todos os campos obrigatórios, e o `type` existe na configuração.
- [ ] As seções seguem o molde do tipo, na ordem.
- [ ] O documento está na pasta certa: jornada em `Jornadas/`, regra e ciclo de vida soltos na raiz do contexto, termo no `Glossário/` do contexto (na raiz só os termos comuns a vários contextos).
- [ ] O documento está listado no `index.md` da pasta, com a mesma description do frontmatter.

## Conteúdo

- [ ] Cada informação tem um único dono. Nada repete o que já está em outro documento: aponte com link.
- [ ] Nenhum comportamento sem decisão de negócio aparece como regra. Ele está em "A confirmar".
- [ ] A `natureza` da regra corresponde ao texto: invariante diz "sempre/nunca" sobre dois ou mais conceitos, condição vale no instante da ação, política diz "quando X, faça Y", cálculo deriva um valor.
- [ ] A regra é uma decisão de negócio, não o conserto de um bug nem a definição de um termo. Se alguém do negócio diria "claro, é isso que X significa", não é regra: vai para o termo, para outra regra mais geral ou para a Issue.
- [ ] Nada contradiz outro documento da base.
- [ ] Os exemplos são concretos, com valores, e mostram cenários diferentes.

## Escrita

- [ ] A política vem primeiro. Nenhuma frase "Se X, o sistema faz Y".
- [ ] Nenhum nome de sistema, serviço, fila, endpoint, tabela ou classe.
- [ ] A description não repete o conteúdo.
- [ ] Blocos Nome/Descrição só para valores e estados. Não terminais antes dos terminais.
- [ ] Sem tabelas (só a de transições do ciclo de vida), sem links com `#`, sem Citations, sem "Onde vale".

## Nomes

- [ ] O nome do arquivo é nome de negócio, com a primeira letra maiúscula, espaços e acentos.
- [ ] O nome de uma regra diz a política.
- [ ] Nenhuma pasta tem nome de sistema.

## Jornada

- [ ] Uma pessoa percorre o caminho. Um processo que o negócio executa sozinho é contexto, não jornada.
- [ ] Cada passo tem uma frase e no máximo um link.
- [ ] Todas as lacunas estão em "Em aberto".

## Ciclo de vida

- [ ] O conceito muda de estado em alguma jornada. Um conceito sem estados é termo.
- [ ] Os estados não terminais vêm antes dos terminais, em blocos Nome/Descrição.
- [ ] A tabela de transições tem as colunas De, Ação, Quem, Para, Condição, e cada estado aparece nela.
- [ ] Uma condição que só vale no instante da ação fica na tabela, não numa regra. Uma regra que vale na transição tem link na célula.
- [ ] Cada invariante vale para este conceito só e termina com a tolerância. Nenhum mecanismo (trava, índice): isso é engenharia.
