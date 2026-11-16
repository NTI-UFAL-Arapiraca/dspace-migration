# Migração

Roteiro único: preparação, piloto local, lote de produção e estatísticas.
Execute um comando por vez e pare se algum falhar. Comandos `uv run` rodam na
raiz de `dspace-migration`; comandos `docker compose`, na raiz de `dspace-bca`
(projeto irmão, ao lado deste).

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
[local](../../../dspace-bca/docs/guias/inicializacao-local.md) ou
[produção](../../../dspace-bca/docs/guias/inicializacao-producao.md) — e
confira o login na API. O pipeline não sobe o DSpace nem cria o
administrador.

## Piloto local

Destino isolado `d10dev`, vazio, com pasta SAF exclusiva.

Preparar campos e coleção Person (em `dspace-bca`):

```bash
bash scripts/prepare-academic.sh --development --project-name d10dev \
  --env-file .env.development --migration-env-file ../dspace-migration/.env
docker compose --env-file .env.development -p d10dev \
  -f docker-compose-rest.yml -f docker-compose-dev.yml restart dspace
```

Aguarde a API voltar e confira `DSPACE_PERSON_COLLECTION_UUID`. Importe cinco
trabalhos e aplique pessoas:

```bash
uv run migrate --limit 5 --docker-container d10dev-dspace \
  --skip-people --skip-stats --skip-oai --skip-sitemaps
uv run apply-people --dry-run   # revise; sem divergências:
uv run apply-people
```

Já importou o piloto? Não repita `migrate`; regenere só o manifesto com
`uv run extract-metadata --limit 5`.

Atualize índices:

```bash
# em dspace-bca
docker compose --env-file .env.development -p d10dev \
  -f docker-compose-rest.yml -f docker-compose-dev.yml \
  exec -T dspace /dspace/bin/dspace index-discovery -b
# em dspace-migration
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
uv run extract-pdfs
```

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
   [preparação acadêmica](../../../dspace-bca/docs/guias/preparacao-academica.md).
4. Suba o backend com o overlay gravável de migração:

```bash
docker compose --env-file .env -p d10 \
  -f docker-compose-dist.yml -f docker-compose-rest.yml -f docker-compose-prod.yml \
  -f docker-compose-migration.yml config --quiet

docker compose --env-file .env -p d10 \
  -f docker-compose-dist.yml -f docker-compose-rest.yml -f docker-compose-prod.yml \
  -f docker-compose-migration.yml up -d --no-build --force-recreate dspace
```

Aguarde a API e confirme que o bundle aparece em `/dspace/saf_bundle` no
container `dspace`.

### 4. Importar (servidor)

```bash
uv run setup-dspace
uv run generate-import-script
docker cp import_all.sh dspace:/dspace/import_all.sh
docker exec dspace bash /dspace/import_all.sh
```

Confira que cada coleção ganhou `mapfile.txt` e guarde uma cópia do SAF com
eles.

### 5. Embargos e pessoas (servidor)

```bash
uv run apply-embargoes
uv run apply-people --dry-run   # revise; sem divergências:
uv run apply-people
```

As permissões em `contents` mantêm os PDFs protegidos até os embargos serem
aplicados. Se quiser miniaturas e texto extraído, rode depois dos embargos:

```bash
docker exec dspace /dspace/bin/dspace filter-media
```

### 6. Índices

```bash
# em dspace-bca
docker compose --env-file .env -p d10 \
  -f docker-compose-dist.yml -f docker-compose-rest.yml -f docker-compose-prod.yml \
  exec -T dspace /dspace/bin/dspace index-discovery -b
# em dspace-migration
uv run rebuild-oai --docker-container dspace
uv run generate-sitemaps --docker-container dspace
```

Revise com a [lista de revisão](#revisão) e a
[verificação pública](operacao.md#verificação).

### 7. Restaurar a montagem somente leitura

```bash
docker compose --env-file .env -p d10 \
  -f docker-compose-dist.yml -f docker-compose-rest.yml -f docker-compose-prod.yml \
  up -d --no-build --force-recreate dspace
```

Arquive SAF, mapfiles e relatórios junto ao registro do lote.

## Revisão

- [ ] Metadados acadêmicos aparecem em Editar (`edit-items/`).
- [ ] Curso, campus e áreas CNPq corretos.
- [ ] Autor, orientador, coorientador e banca vinculados às pessoas certas,
      na ordem certa; perfis listam os trabalhos corretos.
- [ ] Resumos (pt/en), PDFs e embargos corretos.
- [ ] `routing_report.csv` e `pdf_extraction_issues.csv` revisados.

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
