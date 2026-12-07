# Migração

Siga a sequência [gerar o SAF](#1-gerar-o-saf), [preparar o destino](#2-preparar-o-destino),
[importar](#3-criar-as-coleções-e-importar), [aplicar as permissões](#4-aplicar-as-permissões),
[vincular pessoas](#5-vincular-pessoas), [reindexar](#6-índices) e [revisar o lote](#revisão).
O mesmo roteiro serve para um lote completo local, um piloto e uma importação
em produção. Execute um comando por vez e confira o resultado antes de avançar.

Rode os comandos `uv run` na raiz de `dspace-migration`. Os comandos Compose
do destino ficam no projeto irmão `dspace-bca`. Em produção, a extração roda
na máquina com acesso ao banco legado e a importação roda no servidor DSpace.

| Configuração | Local | Produção |
| --- | --- | --- |
| Projeto Compose do destino | `d10dev` | `d10` |
| Backend para `docker cp` e `docker exec` | `d10dev-dspace` | `dspace` |
| Arquivo de ambiente em `dspace-bca` | `.env.development` | `.env` |
| `DSPACE_API_URL` no `.env` de migração | `http://localhost:8080/server/api` | `https://repo.interno.example.org/repositorio-server/api` |
| SAF no destino | Use a pasta gerada na própria máquina | Copie o lote para o servidor e confira se o DSpace consegue gravar os mapfiles |

## Preparação

Na máquina de extração, instale Docker com Compose, `uv` e Ghostscript
(`gs`). No servidor que vai importar, instale `uv` e as dependências do
projeto de migração. Use uma cópia do `.env` apropriada em cada máquina.

```bash
uv sync
cp .env.example .env && chmod 600 .env   # só se ainda não existir
```

Preencha `DB_*` na máquina de extração. Aponte `SAF_BUNDLE_DIR` para um
caminho absoluto em uma pasta nova, vazia e exclusiva do lote. Reserve
espaço para os anexos no SAF e para a cópia deles no assetstore do DSpace.

Se o banco legado já estiver acessível, siga para a extração. Caso contrário,
use um dos comandos abaixo. Os nomes dos dumps esperados ficam em
`scripts/init-db.sh`. Nesse ambiente, o banco fica na porta 5440.

```bash
./scripts/init-db.sh
# Com o volume já restaurado, apenas suba o banco:
docker compose -p biblioteca-migracao -f biblioteca-compose.yml up -d
```

O projeto `biblioteca-migracao` tem volumes próprios. Preserve-o quando
reinicializar o DSpace local.

## 1. Gerar o SAF

Confira `DB_*` e `SAF_BUNDLE_DIR` na máquina de extração e execute a sequência abaixo.

```bash
uv run extract-metadata
uv run sync-legacy-access
uv run extract-pdfs
```

`sync-legacy-access` confere no site legado as publicações com restrição sem
data e remove do manifesto as restrições dos arquivos que o site já exibe.
Cada consulta soma uma visualização no legado. Os embargos com data definida
em `data_limite_embargo` permanecem em `access_policies.json` para que
`apply-embargoes` agende a liberação após a importação. Se a consulta falhar,
resolva a falha antes de extrair os anexos.

Revise `routing_report.csv` e `pdf_extraction_issues.csv`, gravados na raiz
de `dspace-migration`. Arquive os dois com o lote antes de outra extração.
Resolva os casos em `_unmapped/` antes de importar e confira nos pacotes de
amostra se `contents` referencia arquivos presentes. Um registro pode seguir
só com metadados quando o relatório confirma que ele veio sem anexos do legado.

O bundle deve conter `people.json` e `access_policies.json` na raiz, além dos
pacotes `item_<id>/` com `dublin_core.xml`, `metadata_local.xml` quando
gerado, e `contents` com os arquivos quando houver anexos. Veja a
[referência do formato SAF](../referencia/extracao-saf.md).

### Piloto local

No piloto, passe `--limit 5` em `extract-metadata` e `extract-pdfs` e
execute `sync-legacy-access` entre eles. Use um SAF exclusivo e um destino
local vazio. Para passar do piloto ao lote completo, gere um novo SAF sem
`--limit` e reinicialize o destino local descartável. Como a importação é
aditiva, importar o lote completo sobre o piloto duplicaria os cinco itens.

## 2. Preparar o destino

### Local

No `.env.development` de `dspace-bca`, aponte `DSPACE_SAF_HOST_DIR` para o
mesmo caminho absoluto usado em `SAF_BUNDLE_DIR`. Se for refazer uma migração
em um ambiente descartável, siga a
[reinicialização local](../../../dspace-bca/docs/guias/instalacao.md#reinicializar-um-destino-local-descartável).
Siga a [instalação local](../../../dspace-bca/docs/guias/instalacao.md#local)
para subir o DSpace. Se os serviços já estiverem em execução, avance para a preparação acadêmica.
A etapa de montagem abaixo aplica a mudança de caminho ao backend.

### Produção

Antes de importar, revise o piloto, preserve os volumes do destino e faça um
[backup consistente do DSpace](../../../dspace-bca/docs/guias/operacao.md#backup).
Na máquina de extração, copie o lote para uma pasta persistente no servidor.
Adapte os caminhos e o usuário nos comandos abaixo.

```bash
ssh usuario@servidor 'mkdir -p /srv/lotes/lote-atual/saf_bundle'
rsync -a --info=progress2 /caminho/local/lote-atual/saf_bundle/ \
  usuario@servidor:/srv/lotes/lote-atual/saf_bundle/
rsync -a routing_report.csv pdf_extraction_issues.csv \
  usuario@servidor:/srv/lotes/lote-atual/
```

No servidor, confira os manifestos e a quantidade de pacotes copiados.
Aponte `SAF_BUNDLE_DIR` no `.env` de `dspace-migration` e
`DSPACE_SAF_HOST_DIR` no `.env` de `dspace-bca` para a pasta copiada.
Siga a [instalação em produção](../../../dspace-bca/docs/guias/instalacao.md#produção)
se o destino ainda precisar ser instalado.

### Preparação acadêmica e conferência do SAF

1. Com a API respondendo, registre os
   [metadados acadêmicos](../../../dspace-bca/docs/guias/instalacao.md#metadados-e-administrador)
   e, em destino novo, crie a conta administrativa nessa ordem.
2. No `.env` de migração, confira `DSPACE_API_URL`, `DSPACE_API_USER` e
   `DSPACE_API_PASSWORD` e teste o login no destino. Deixe
   `DSPACE_PERSON_COLLECTION_UUID` vazio se o destino foi recriado ou ainda
   precisa da coleção. Mantenha o UUID apenas se ele pertence à coleção Pessoas
   do próprio destino.
3. Prepare a [coleção Pessoas](../../../dspace-bca/docs/guias/instalacao.md#coleção-pessoas),
   reinicie o backend como indicado no guia e aguarde a API novamente.
4. Siga as instruções de [montagem do SAF](../../../dspace-bca/docs/guias/operacao.md#importar-um-lote-escrita-no-saf).
   Em produção, use o overlay se a montagem habitual for somente leitura.
   Confira o caminho em `/dspace/saf_bundle`, a escrita dos mapfiles e a
   proteção do bundle administrativo antes de importar.

## 3. Criar as coleções e importar

Na máquina que executa o DSpace, aponte o `.env` de migração para o destino
conferido e rode os comandos abaixo na raiz de `dspace-migration`.

```bash
uv run setup-dspace
uv run generate-import-script
```

`setup-dspace` cria a comunidade raiz **Unidades Educacionais** ou renomeia a
raiz existente **Polo / Campus**, preservando UUID, handle e hierarquia. Se
as duas comunidades existirem no mesmo nível, resolva o conflito antes de
prosseguir. O comando grava os UUIDs do destino em `collection_uuids.json`.
Use os UUIDs e o script gerados para o ambiente desta execução.

Preencha o [nível das coleções](../../../dspace-bca/docs/guias/instalacao.md#nível-das-coleções)
pelas instruções de `dspace-bca`. Os [programas de pós-graduação](#programas-de-pós-graduação-e-sucupira)
são preenchidos por `setup-dspace` quando a correspondência está configurada.

Confira se o script inclui todas as coleções com itens no relatório de
roteamento e se o lote ainda está sem mapfiles. Defina o container da sessão
pela tabela do início do guia antes de importar.

```bash
dspace_container=d10dev-dspace    # use dspace em produção
docker cp import_all.sh "$dspace_container:/dspace/import_all.sh"
docker exec "$dspace_container" bash /dspace/import_all.sh > import-dspace.log 2>&1
```

A etapa pode demorar. Acompanhe `import-dspace.log` e os `mapfile.txt` nas
pastas das coleções para distinguir progresso de erro. Ao terminar, confira
se cada `item_<id>` esperado tem uma única linha com handle na coleção
correta. Compare as contagens e os IDs com o SAF e `routing_report.csv`.
Se a CLI falhar ou faltar algum handle, consulte [Retomar](#retomar) antes de
executar qualquer comando de importação de novo.

## 4. Aplicar as permissões

```bash
uv run apply-embargoes
uv run apply-administrative-files --dry-run
```

`apply-embargoes` agenda a liberação dos embargos com data e retira políticas
de leitura anônima remanescentes de trabalhos restritos no manifesto.
Para liberar um trabalho posteriormente, conceda leitura ao grupo
`Anonymous` nas permissões do arquivo, em Editar. Se precisar de miniaturas e
texto extraído, rode `docker exec "$dspace_container" /dspace/bin/dspace filter-media`
depois de aplicar os embargos.

### Documentos administrativos

Termos, atas e fichas entram no bundle `ADMINISTRATIVE`, restrito conforme a
[RFC 0033](../../../dspace-bca/rfc/0033-documentos-administrativos-restritos.md).
Revise a simulação. Se houver documentos faltantes, teste a aplicação com
`uv run apply-administrative-files --item ID`, substituindo `ID` por um ID
legado do relatório, depois rode `uv run apply-administrative-files`.
Quando todos os arquivos já estiverem presentes e as permissões conferirem,
a simulação encerra essa conferência.

Para completar um lote anterior à inclusão desse bundle, gere o SAF do
mesmo lote em uma pasta nova e use os mapfiles da importação original no
mesmo destino. O comando pode ser repetido sem duplicar arquivos, atua no
bundle administrativo e para na primeira exposição encontrada.

## 5. Vincular pessoas

```bash
uv run apply-people --dry-run
```

Confira os totais simulados e resolva divergências de handles, identidades
e papéis. Em seguida, execute o comando que grava os perfis e os vínculos.

```bash
uv run apply-people
```

A execução grava os perfis primeiro e atualiza os trabalhos depois.
Em lotes grandes a gravação pode demorar.
Preserve `people-map.json` e os mapfiles para retomar uma interrupção.
Confira no resultado os perfis criados ou reutilizados e os trabalhos
atualizados. Veja [Retomar](#retomar) em caso de falha.

## 6. Índices

Na raiz de `dspace-bca`, execute a variante do seu ambiente em
[Reindexar](../../../dspace-bca/docs/guias/operacao.md#reindexar).
A sequência reconstrói o Discovery para refletir os vínculos, o OAI-PMH e os
sitemaps.

## 7. Revisar e encerrar

Se usou o overlay em produção,
[volte à montagem habitual](../../../dspace-bca/docs/guias/operacao.md#restaurar-a-montagem-de-produção),
aguarde o backend voltar e confira novamente a API.

### Revisão

Use a [verificação do DSpace](../../../dspace-bca/docs/guias/operacao.md#verificação)
para o seu ambiente. Confira também os itens abaixo.

- [ ] Os totais de trabalhos e handles conferem. A busca encontra itens do lote.
- [ ] Em Editar (`edit-items/`), curso, campus, áreas CNPq e resumos pt/en conferem.
- [ ] Autor, orientador, coorientador e banca apontam para as pessoas certas,
      na ordem correta. Os perfis listam seus trabalhos.
- [ ] Download anônimo funciona para PDF público. PDFs restritos e documentos
      administrativos permanecem protegidos.
- [ ] OAI lista registros conforme esperado. Em uma amostra `xoai` com documento
      administrativo, confira que a resposta lista só o bundle `ORIGINAL`.
- [ ] Os relatórios de roteamento e anexos foram revisados.

Arquive SAF, mapfiles, `people.json`, `people-map.json`,
`access_policies.json`, relatórios, logs e o mapeamento das coleções com a
identificação do destino. A
[operação da migração](operacao.md#backup) descreve os artefatos de retomada.

## Programas de pós-graduação e Sucupira

A etapa `setup-dspace` cadastra o nome e o código CAPES diretamente nas
coleções com correspondência confirmada. Os dados ficam na configuração
[`communities.json`](../../dspace-organization/communities.json).
Confira os registros de [Agricultura e Ambiente (PPGAA)](https://sucupira-legado.capes.gov.br/sucupira/public/consultas/coleta/programa/viewPrograma.jsf?cd_programa=26001012033P9&popup=true),
[Ensino e Formação de Professores (PPGEFOP)](https://sucupira-legado.capes.gov.br/sucupira/public/consultas/coleta/programa/viewPrograma.jsf?cd_programa=26001012174P1&popup=true),
[PROFMAT](https://sucupira-legado.capes.gov.br/sucupira/public/consultas/coleta/programa/viewPrograma.jsf?cd_programa=31075010001P2&popup=true)
e [PROFIAP](https://sucupira-legado.capes.gov.br/sucupira/public/consultas/coleta/programa/viewPrograma.jsf?cd_programa=53045009001P3&popup=true).
A Biblioteca pode editar os campos no formulário da coleção. Os trabalhos
exibem os dados da coleção proprietária.
Se o lote SAF ainda aguarda importação e foi gerado com os campos de programa
nos itens, rode a extração novamente antes de importar.

Para preencher coleções já existentes em separado, registre os campos no
DSpace e use as credenciais do destino no `.env`. O comando localiza cada
coleção pelo caminho na hierarquia de comunidades.

```bash
uv run apply-graduate-programs          # simula e relata
uv run apply-graduate-programs --apply # completa campos vazios
```

As coleções com dados divergentes são listadas para revisão. O comando preserva os
valores existentes e pode ser repetido. Para verificar outro destino, passe
`--api-url` com a URL REST correspondente.

## Estatísticas históricas

Etapa separada, depois da importação e com os mapfiles preservados. Rode numa
máquina que alcance o banco legado, o PostgreSQL do DSpace e o Solr pela rede
privada (ex.: a máquina de extração). Não publique portas de bancos nem do
Solr para isso.

Confira `DB_*`, `DSPACE_DB_*`, `SOLR_URL`, `SOLR_BATCH_SIZE` e
`SAF_BUNDLE_DIR` (com os mapfiles do destino correto):

```bash
uv run inject-stats --dry-run   # confira totais; resolva handles/UUIDs ausentes
uv run inject-stats
```

Guarde o resumo com o lote. Detalhes na
[referência](../referencia/estatisticas.md).

## Retomar

Antes de retomar, confirme o `DSPACE_API_URL`, o UUID da coleção Pessoas e
os mapfiles do destino. Preserve o SAF e o log da execução anterior.

| Situação | Ação |
| --- | --- |
| Falha antes de importar | Corrija a etapa que falhou. Se mudar a preparação ou o destino, gere novamente o mapeamento das coleções e o script. |
| Importação SAF incompleta | Concilie o log, os itens no DSpace e os mapfiles por coleção, inclusive o último item da coleção interrompida. O importador é aditivo. Retome apenas o que faltar após confirmar o estado gravado. |
| Falha ou interrupção em `apply-people` | Mantenha os mapfiles e `people-map.json`. Rode novamente `apply-people --dry-run`, revise o resultado e aplique os vínculos pendentes. |
| Atualizar só os vínculos de itens já importados | Gere `people.json` em outro SAF, com o mesmo recorte da extração original. Confira os IDs e copie apenas esse manifesto para o SAF do destino. Reaponte `SAF_BUNDLE_DIR` para o lote importado antes de rodar `apply-people`. |
| Estatísticas | Repita `inject-stats` com os mapfiles do mesmo destino. |

Na importação parcial, execute apenas as linhas do script das coleções
cuja importação deste lote ainda não começou. Para uma coleção interrompida,
use `-R` no comando
daquela coleção depois de confirmar que seu mapfile contém todos os handles
já gravados. Se faltarem handles de itens que já estão no DSpace, concilie-os
antes de retomar.

Para recomeçar um teste local do zero, use um destino descartável vazio e
uma nova pasta SAF. Identidades e checkpoints estão na
[referência de pessoas](../referencia/pessoas-e-vinculos.md).
