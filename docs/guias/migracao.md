# Migração

Roteiro único: preparação, piloto local, lote de produção e estatísticas.
Execute um comando por vez e pare se algum falhar. Comandos `uv run` rodam na
raiz de `dspace-migration`. Tudo que sobe, reinicia ou indexa o DSpace
(`docker compose`) pertence ao projeto irmão `dspace-bca`, ao lado deste, e
está nos seus guias, para onde este roteiro aponta.

**Modelo:** o banco legado `biblioteca` fica só na máquina local de extração.
Lá se gera o SAF completo, que é copiado para o servidor e montado no
container DSpace em `/dspace/saf_bundle`. O servidor nunca precisa do
`biblioteca`.

## Preparação

Requer Docker com Compose, `uv` e Ghostscript (`gs`).

```bash
uv sync
cp .env.example .env && chmod 600 .env   # só se ainda não existir
```

| Variável (`.env` da migração) | Valor |
| --- | --- |
| `DB_*` | PostgreSQL legado. Só na máquina de extração. |
| `SAF_BUNDLE_DIR` | Caminho absoluto do SAF **na máquina onde o comando roda**: pasta de saída na extração; cópia persistente no servidor. |
| `DSPACE_API_URL` | `http://localhost:8080/server/api` (local) ou a URL pública, ex. `https://repo.interno.example.org/dspace-server/api`. |
| `DSPACE_API_USER`, `DSPACE_API_PASSWORD` | Conta administrativa do DSpace. |
| `DSPACE_PERSON_COLLECTION_UUID` | Vazio na primeira preparação; depois, o UUID salvo pelo script. |

No servidor, `DSPACE_SAF_HOST_DIR` (`.env` de `dspace-bca`) e
`SAF_BUNDLE_DIR` apontam para a **mesma** pasta.

Regras de lote:

- Lote novo → pasta SAF exclusiva e vazia. Não misture lotes.
- Nunca reimporte o mesmo lote: o SAF é aditivo e duplica itens.
- Preserve SAF, mapfiles, `people.json`, `people-map.json`,
  `access_policies.json` e relatórios; são necessários para retomar.
- Ao trocar de destino, não reutilize `people-map.json` nem UUIDs de coleções.

**Origem (só na máquina de extração).** Se `DB_*` já aponta para um banco
acessível, pule. Para restaurar os dumps (nomes em `scripts/init-db.sh`,
arquivos em `dumps/`):

```bash
./scripts/init-db.sh
# volume já restaurado? apenas suba o banco (porta 5440):
docker compose -p biblioteca-migracao -f biblioteca-compose.yml up -d
```

**Destino.** Inicialize o DSpace em `dspace-bca` —
[local](../../../dspace-bca/docs/guias/instalacao.md#local) ou
[produção](../../../dspace-bca/docs/guias/instalacao.md#produção) — e
confira o login na API. O pipeline não sobe o DSpace nem cria o
administrador.

## Piloto local

Destino isolado `d10dev`, vazio, com pasta SAF exclusiva.

Prepare campos e coleção Person no `dspace-bca`, na variante **local** de
[Coleção Pessoas](../../../dspace-bca/docs/guias/instalacao.md#coleção-pessoas)
(inclui reiniciar o backend). Aguarde a API voltar e confira
`DSPACE_PERSON_COLLECTION_UUID` no `.env` desta migração. Importe cinco
trabalhos e aplique pessoas:

```bash
uv run migrate --limit 5 --docker-container d10dev-dspace \
  --skip-people --skip-stats --skip-oai --skip-sitemaps
uv run apply-people --dry-run   # revise; sem divergências:
uv run apply-people
```

Já importou o piloto? Não repita `migrate`; regenere só o manifesto com
`uv run extract-metadata --limit 5`.

Atualize índices: reindexe o Discovery como em
[Reindexar](../../../dspace-bca/docs/guias/operacao.md#reindexar) (com
`.env.development` e `-p d10dev`) e reconstrua OAI e sitemaps:

```bash
uv run rebuild-oai --docker-container d10dev-dspace
uv run generate-sitemaps --docker-container d10dev-dspace
```

Revise em `http://localhost:4000/` com a [lista de revisão](#revisão).

## Produção

Antes: piloto revisado; DSpace de produção inicializado; backup do banco
DSpace, do assetstore e dos SAFs/mapfiles existentes.

### 1. Gerar o SAF (máquina local)

Com `DB_*` e um `SAF_BUNDLE_DIR` exclusivo do lote:

```bash
uv run extract-metadata
uv run sync-legacy-access
uv run extract-pdfs
```

`sync-legacy-access` confere no site legado as publicações protegidas no
dump e atualiza `access_policies.json`: libera as que o site já exibe e mantém
as demais restritas. Cada consulta soma uma visualização no legado. Sem esse
passo, trabalhos liberados depois do dump entram restritos.

Sem `--limit` no lote definitivo (num teste, use o mesmo `--limit` nos dois).
**Não** use `uv run migrate` aqui: ele tenta preparar o destino e importar.

Revise `routing_report.csv`, `pdf_extraction_issues.csv` e itens
representativos. O bundle deve ter os diretórios dos itens
(`dublin_core.xml`, `metadata_local.xml` quando houver, `contents`, PDFs),
`people.json` e `access_policies.json` na raiz. Corrija antes de transferir.

### 2. Copiar para o servidor

```bash
SAF_BUNDLE_DIR="/caminho/local/lotes/lote-atual/saf_bundle"
ssh usuario@servidor 'mkdir -p /caminho/persistente/lotes/lote-atual/saf_bundle'
rsync -a --info=progress2 "$SAF_BUNDLE_DIR/" \
  usuario@servidor:/caminho/persistente/lotes/lote-atual/saf_bundle/
```

Confira no servidor que `people.json`, `access_policies.json` e os itens
chegaram.

### 3. Montar o SAF e preparar o DSpace (servidor)

1. `.env` da migração: `SAF_BUNDLE_DIR` = pasta copiada; URL e credenciais da
   API. `DB_*` não é necessário.
2. `.env` de `dspace-bca`: `DSPACE_SAF_HOST_DIR` = mesma pasta (precisa
   existir e ser gravável pelo DSpace, para os mapfiles).
3. Prepare campos, autoridades e coleção Person pela
   [preparação acadêmica](../../../dspace-bca/docs/guias/instalacao.md#coleção-pessoas).
4. Recrie o backend com o overlay gravável de migração, conforme
   [Importar um lote](../../../dspace-bca/docs/guias/operacao.md#importar-um-lote-escrita-no-saf).

Aguarde a API e confirme que o bundle aparece em `/dspace/saf_bundle` no
container `dspace`.

### 4. Importar (servidor)

```bash
uv run setup-dspace
uv run generate-import-script
docker cp import_all.sh dspace:/dspace/import_all.sh
docker exec dspace bash /dspace/import_all.sh
```

A etapa `setup-dspace` cria a comunidade raiz **Unidades Educacionais** ou
renomeia a raiz existente **Polo / Campus** no próprio DSpace, preservando
seu UUID, handle e hierarquia. Se os dois nomes já existirem no mesmo
nível, resolva o conflito antes de prosseguir.

Confira que cada coleção ganhou `mapfile.txt` e guarde uma cópia do SAF com
eles.

### 5. Embargos e pessoas (servidor)

```bash
uv run apply-embargoes
uv run apply-people --dry-run   # revise; sem divergências:
uv run apply-people
```

`apply-embargoes` também retira o acesso público de itens restritos no manifesto
que foram importados por um lote anterior. Use `--dry-run` para ver quantos são.
Para liberar um trabalho depois, dê leitura ao grupo `Anonymous` nas permissões
do arquivo, em Editar.

As permissões em `contents` mantêm os PDFs protegidos até os embargos serem
aplicados. Se quiser miniaturas e texto extraído, rode depois dos embargos:

```bash
docker exec dspace /dspace/bin/dspace filter-media
```

Confira também os [documentos administrativos](#documentos-administrativos).

### 6. Índices

Reindexe o Discovery como em
[Reindexar](../../../dspace-bca/docs/guias/operacao.md#reindexar) e
reconstrua OAI e sitemaps:

```bash
uv run rebuild-oai --docker-container dspace
uv run generate-sitemaps --docker-container dspace
```

Revise com a [lista de revisão](#revisão) e a
[verificação pública](../../../dspace-bca/docs/guias/operacao.md#verificação).

### 7. Restaurar a montagem somente leitura

Volte ao Compose normal, sem o overlay de migração, pelo mesmo passo de
[Importar um lote](../../../dspace-bca/docs/guias/operacao.md#importar-um-lote-escrita-no-saf).
Arquive SAF, mapfiles e relatórios junto ao registro do lote.

## Revisão

- [ ] Metadados acadêmicos aparecem em Editar (`edit-items/`).
- [ ] Curso, campus e áreas CNPq corretos.
- [ ] Autor, orientador, coorientador e banca vinculados às pessoas certas,
      na ordem certa; perfis listam os trabalhos corretos.
- [ ] Resumos (pt/en), PDFs e embargos corretos.
- [ ] `routing_report.csv` e `pdf_extraction_issues.csv` revisados.

## Documentos administrativos

Termos de autorização, atas e fichas entram no bundle `ADMINISTRATIVE` pela
importação SAF. Antes de importar, o backend precisa restringir esse bundle,
conforme a [RFC 0033](../../../dspace-bca/rfc/0033-documentos-administrativos-restritos.md).

Depois da importação, rode o comando abaixo. Ele confere que só administradores
leem os arquivos e envia os que faltam, inclusive em itens importados antes
desse recurso. Para esses, gere antes um SAF com `extract-metadata` e
`extract-pdfs` e copie os `mapfile.txt` da importação original para ele.

```bash
uv run apply-administrative-files --dry-run
uv run apply-administrative-files --item 6374   # um item de teste
uv run apply-administrative-files
```

O comando pode ser repetido sem duplicar arquivos. Ele não envia trabalhos do
bundle `ORIGINAL` e para na primeira exposição encontrada.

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

| Situação | Ação |
| --- | --- |
| Pessoas falharam ou mudaram | Repita `apply-people --dry-run` e `apply-people` no servidor. |
| Itens já importados, só refazer pessoas | Gere `people.json` localmente com `uv run extract-metadata` para o mesmo lote, copie **só** esse arquivo para o SAF do servidor (sem tocar pacotes nem mapfiles) e rode `apply-people`. |
| Estatísticas | Repita `inject-stats`. |
| Importação SAF | Nunca repita sobre o mesmo lote. |

Identidades e checkpoints: [referência de pessoas](../referencia/pessoas-e-vinculos.md).
